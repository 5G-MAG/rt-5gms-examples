# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Start the real components of the delivery chain without Docker, in one private network namespace.

The namespace is made by run.sh (`unshare -Urn`), so that the loopback addresses and the ports of this chain cannot clash with anything
else on the machine. Everything in this module runs inside it:

  Media AF (open5gs-mafd)         M1 at 127.0.0.23, M3 client towards the Media AS
  Media AS (rt_5gms_as, OpenResty) M3 at 127.0.0.50, M4 at 127.0.0.50 (the Media AF reaches M3 through the passive recorder at 127.0.0.52)
  rt-media-origin (node, ffmpeg)  M2 pull ingest at 127.0.0.51

No component is replaced by a stand-in. The Provider is started per command by the feature (lib/m1_cli.py), the client at M4 is curl.
"""
import ctypes
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from typing import Dict, List, Optional

import m3tap

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

AF_M1 = '127.0.0.23'
AS_HOST = '127.0.0.50'
TAP_HOST = '127.0.0.52'
AS2_HOST = '127.0.0.53'                 # the second Media AS of the features that need two (its own recorder is at TAP2_HOST)
AS2_HTTP_PORT = 8081                    # nginx of the Media AS listens on every address, so the second one has its own ports at M4
AS2_HTTPS_PORT = 8444
TAP2_HOST = '127.0.0.54'
ORIGIN_HOST = '127.0.0.51'
AF_PORT = 17781
AS_M3_PORT = 17782
TAP_PORT = 17783
AS_HTTP_PORT = 8080
AS_HTTPS_PORT = 8443
ORIGIN_PORT = 3344
ORIGIN_CHANNEL = 'chan'


def _die_with_parent():
    """a child gets SIGTERM when this process dies, so that nothing is left behind after a crash"""
    ctypes.CDLL('libc.so.6').prctl(1, signal.SIGTERM)


class Config(object):
    """Where the other repositories and tools are; every value comes from the environment (see README.md)"""

    def __init__(self, env=None):
        env = os.environ if env is None else env
        repos = env.get('REPOS') or os.path.dirname(os.path.dirname(ROOT))
        self.af_build = env.get('AF_BUILD') or os.path.join(repos, 'rt-5gms-application-function', 'build')
        self.af_ld_library_path = env.get('AF_LD_LIBRARY_PATH', '')
        self.as_dir = env.get('AS_DIR') or os.path.join(repos, 'rt-5gms-application-server')
        self.provider_dir = env.get('PROVIDER_DIR') or os.path.join(repos, 'rt-5gms-application-provider', 'python')
        self.origin_dir = env.get('ORIGIN_DIR') or os.path.join(repos, 'rt-media-origin')
        self.origin_node_modules = env.get('ORIGIN_NODE_MODULES', '')
        openresty = env.get('OPENRESTY') or ''
        if not openresty and shutil.which('openresty'):
            openresty = os.path.dirname(os.path.dirname(os.path.realpath(shutil.which('openresty'))))
        self.openresty = openresty
        self.python = sys.executable
        self.spec_dir = env.get('SPEC_DIR') or os.path.expanduser('~/.local/share/standards/3gpp/Rel-19')
        self.work = env.get('E2E_WORK') or ''
        self.real_uid = int(env.get('E2E_REAL_UID', os.getuid()))
        self.real_gid = int(env.get('E2E_REAL_GID', os.getgid()))
        self.pydeps = env.get('E2E_PYDEPS', '')
        self.mongod = env.get('MONGOD') or shutil.which('mongod') or ''        # only the features that need a 5G core use it
        self.af_edit = None          # a mutation check may change the configuration text of the Media AF (see mutations.py)
        self.af_env = {}             # a mutation check may add environment variables to the Media AF (for example LD_PRELOAD, see mutations.py)
        self.mosquitto_root = env.get('MOSQUITTO_ROOT', '')      # an unpacked mosquitto package (usr/sbin/mosquitto, usr/bin/mosquitto_passwd), only the features that need a broker use it
        self.mqtt_pydeps = env.get('MQTT_PYDEPS', '')            # a directory with paho-mqtt (the MQTT 5 client that reads what a broker delivers)
        self.broker_edit = None      # a mutation check may change the configuration text of a broker (see broker.py and mutations.py)
        self.pcf_edit = None         # a mutation check may change the Background Data Transfer configuration text of the PCF (see mutations.py)

    @property
    def nginx(self) -> str:
        return os.path.join(self.openresty, 'nginx', 'sbin', 'nginx')

    def problems(self) -> List[str]:
        found = []
        for what, path in (('AF_BUILD (open5gs-mafd)', os.path.join(self.af_build, 'src', 'mediaaf', 'open5gs-mafd')),
                           ('AF_BUILD (self-signed-certmgr)', os.path.join(self.af_build, 'tools', 'self-signed-certmgr')),
                           ('AF_BUILD (maf.yaml)', os.path.join(self.af_build, 'src', 'mediaaf', 'maf.yaml')),
                           ('AS_DIR (rt_5gms_as)', os.path.join(self.as_dir, 'src', 'rt_5gms_as', 'app.py')),
                           ('PROVIDER_DIR (m1_client.py)', os.path.join(self.provider_dir, 'src', 'rt_m1_apps', 'm1_client.py')),
                           ('ORIGIN_DIR (bin/www)', os.path.join(self.origin_dir, 'bin', 'www')),
                           ('OPENRESTY (nginx)', self.nginx)):
            if not os.path.exists(path):
                found.append('%s not found at %s' % (what, path))
        for tool in ('ffmpeg', 'node', 'curl', 'unshare', 'openssl'):
            if not shutil.which(tool):
                found.append('%s is not on the PATH' % tool)
        return found


def git_head(path: str) -> str:
    """branch and abbreviated commit of the repository that holds the path, for the header of the results"""
    try:
        top = subprocess.run(['git', '-C', path, 'rev-parse', '--show-toplevel'], capture_output=True, text=True, timeout=20).stdout.strip()
        if not top:
            return 'not a git checkout'          # a copy of a build (see AF_COMMIT in README.md)
        sha = subprocess.run(['git', '-C', top, 'rev-parse', '--short=12', 'HEAD'], capture_output=True, text=True, timeout=20).stdout.strip()
        branch = subprocess.run(['git', '-C', top, 'rev-parse', '--abbrev-ref', 'HEAD'], capture_output=True, text=True, timeout=20).stdout.strip()
        dirty = subprocess.run(['git', '-C', top, 'status', '--porcelain', '--untracked-files=no', '--', '.', ':(exclude)5gms-conformance/results'], capture_output=True, text=True, timeout=30).stdout.strip()
        return '%s %s%s' % (branch, sha, ' (uncommitted changes)' if dirty else '')
    except (OSError, subprocess.SubprocessError):
        return 'unknown'


def wait_port(host: str, port: int, timeout: float, process: Optional[subprocess.Popen] = None) -> bool:
    # E2E_WAIT_FACTOR stretches every wait for a component to listen (default 1): a machine under a heavy load starts a Media AS or an Origin slowly
    deadline = time.time() + timeout * float(os.environ.get('E2E_WAIT_FACTOR', '1'))
    while time.time() < deadline:
        if process is not None and process.poll() is not None:
            return False
        try:
            socket.create_connection((host, port), timeout=0.5).close()
            return True
        except OSError:
            time.sleep(0.1)
    return False


class Stack(object):
    """The Media AF, the Media AS and the Origin, started inside the namespace and stopped by pid"""

    def __init__(self, config: Config, work: str):
        self.config = config
        self.work = work
        self.logs = os.path.join(work, 'logs')
        self.processes: Dict[str, subprocess.Popen] = {}
        self.tap: Optional[m3tap.M3Tap] = None
        self.extra_taps: Dict[str, m3tap.M3Tap] = {}          # the recorders in front of further Media ASs, by the name of the Media AS
        self.origin_out = os.path.join(work, 'origin', 'out')
        self.as_root = os.path.join(work, 'as')
        os.makedirs(self.logs, exist_ok=True)

    # -- network ------------------------------------------------------------------------------------------------------------------------
    def network(self) -> None:
        """loopback up, the addresses 127.0.0.2 to 127.0.0.60 (the Media AF listens on several of them)"""
        subprocess.run(['ip', 'link', 'set', 'lo', 'up'], check=True, timeout=20)
        for last in range(2, 61):
            subprocess.run(['ip', 'addr', 'add', '127.0.0.%d/8' % last, 'dev', 'lo'], capture_output=True, timeout=20)

    # -- processes ----------------------------------------------------------------------------------------------------------------------
    def _start(self, name: str, argv: List[str], env: Dict[str, str], cwd: Optional[str] = None) -> subprocess.Popen:
        log = open(os.path.join(self.logs, name + '.log'), 'wb')
        process = subprocess.Popen(argv, env=env, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, preexec_fn=_die_with_parent)
        self.processes[name] = process
        return process

    def stop(self) -> None:
        """stop what this object started, by pid: SIGTERM, ten seconds, then SIGKILL"""
        for name, process in list(self.processes.items()):
            if process.poll() is None:
                process.terminate()
        deadline = time.time() + 10
        for name, process in list(self.processes.items()):
            try:
                process.wait(max(0.1, deadline - time.time()))
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        self.processes.clear()
        for name, extra in list(self.extra_taps.items()):
            with open(os.path.join(self.logs, 'm3-connections-%s.log' % name), 'w') as handle:
                first = extra.journal[0][0] if extra.journal else 0
                for when, connection, what in extra.journal:
                    handle.write('%s.%03d (+%7.2f s)  connection %d: %s\n' % (time.strftime('%H:%M:%S', time.localtime(when)), int((when % 1) * 1000), when - first, connection, what))
            extra.close()
        self.extra_taps.clear()
        if self.tap is not None:
            with open(os.path.join(self.logs, 'm3-connections.log'), 'w') as handle:
                first = self.tap.journal[0][0] if self.tap.journal else 0
                for when, connection, what in self.tap.journal:
                    handle.write('%s.%03d (+%7.2f s)  connection %d: %s\n' % (time.strftime('%H:%M:%S', time.localtime(when)), int((when % 1) * 1000), when - first, connection, what))
            self.tap.close()
            self.tap = None

    # -- the Origin ---------------------------------------------------------------------------------------------------------------------
    def make_media(self) -> str:
        """a few seconds of generated test media (ffmpeg lavfi sources), nothing is read from or committed to a repository"""
        directory = os.path.join(self.work, 'origin')
        os.makedirs(directory, exist_ok=True)
        source = os.path.join(directory, 'source.mp4')
        subprocess.run(['nice', 'ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=25', '-f', 'lavfi', '-i',
                        'sine=frequency=440:sample_rate=48000', '-t', '4', '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-g', '50',
                        '-keyint_min', '50', '-sc_threshold', '0', '-c:a', 'aac', '-b:a', '64k', '-shortest', source], check=True, timeout=120)
        return source

    def start_origin(self) -> None:
        source = self.make_media()
        directory = os.path.dirname(source)
        configuration = os.path.join(directory, 'origin.yaml')
        with open(configuration, 'w') as handle:
            handle.write('''server: { port: %d, host: %s }
channels:
  - id: %s
    mode: vod
    source: %s
    output: { dir: %s, format: dash, segDuration: 2 }
    ladder: [ { width: 320, height: 180, videoBitrate: 300k, label: "180p" } ]
    audio: { bitrate: 64k, sampleRate: 48000 }
    transport: http
''' % (ORIGIN_PORT, ORIGIN_HOST, ORIGIN_CHANNEL, source, self.origin_out))
        env = dict(os.environ, RT_MEDIA_SERVER_CONFIG=configuration)
        if self.config.origin_node_modules:
            env['NODE_PATH'] = self.config.origin_node_modules
        process = self._start('origin', ['nice', 'node', os.path.join(self.config.origin_dir, 'bin', 'www')], env, cwd=directory)
        if not wait_port(ORIGIN_HOST, ORIGIN_PORT, 30, process):
            raise RuntimeError('the Origin did not listen; see %s' % os.path.join(self.logs, 'origin.log'))
        manifest = os.path.join(self.origin_out, 'manifest.mpd')
        log = os.path.join(self.logs, 'origin.log')
        deadline = time.time() + 90
        while time.time() < deadline:
            with open(log, errors='replace') as handle:
                if 'ffmpeg exited (code=0' in handle.read() and os.path.exists(manifest):
                    return
            time.sleep(0.3)
        raise RuntimeError('the Origin did not finish packaging the test media; see %s' % log)

    # -- the Media AS -------------------------------------------------------------------------------------------------------------------
    def start_as(self, name: str = 'as', host: str = AS_HOST, http_port: int = AS_HTTP_PORT, https_port: int = AS_HTTPS_PORT) -> None:
        """start a Media AS (the default one, or a further one at its own loopback address: its own directory, the same ports)"""
        root = self.as_root if name == 'as' else os.path.join(self.work, name)
        for sub in ('log', 'run', 'temp'):
            os.makedirs(os.path.join(root, sub), exist_ok=True)
        configuration = os.path.join(root, 'as.conf')
        with open(configuration, 'w') as handle:
            handle.write('''[DEFAULT]
log_dir = {d}/log
run_dir = {d}/run
[5gms_as]
cache_dir = {d}/cache
docroot = {d}/docroots
certificates_cache = {d}/certificates
m3_listen = {host}
m3_port = {m3}
listen_address = {host}
http_port = {http}
https_port = {https}
[5gms_as.nginx]
config_file = {d}/nginx.conf
root_temp = {d}/temp
resolvers = 127.0.0.1
'''.format(d=root, host=host, m3=AS_M3_PORT, http=http_port, https=https_port))
        env = dict(os.environ)
        env['PATH'] = os.path.dirname(self.config.nginx) + os.pathsep + os.path.join(self.config.openresty, 'bin') + os.pathsep + env.get('PATH', '')
        env['OPENRESTY_NGINX'] = self.config.nginx
        env['PYTHONPATH'] = os.path.join(self.config.as_dir, 'src')
        # The namespace of run.sh maps the user to root. nginx would then switch its workers to "nobody", which the namespace does not have, so the
        # AS runs as the ordinary user again in a user namespace of its own (the same files, no extra privileges).
        argv = ['unshare', '-U', '--map-user=%d' % self.config.real_uid, '--map-group=%d' % self.config.real_gid, 'nice', self.config.python, '-m',
                'rt_5gms_as.app', '-c', configuration]
        process = self._start(name, argv, env, cwd=self.config.as_dir)
        if not (wait_port(host, AS_M3_PORT, 60, process) and wait_port(host, http_port, 60, process)):
            raise RuntimeError('the Media AS did not listen; see %s' % os.path.join(self.logs, name + '.log'))

    # -- the Media AF -------------------------------------------------------------------------------------------------------------------
    def stop_process(self, name: str) -> None:
        """stop one process that this object started (by its pid): SIGTERM, ten seconds, then SIGKILL"""
        process = self.processes.pop(name, None)
        if process is None:
            return
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

    def start_af(self, servers: Optional[List[tuple]] = None, integration: bool = False, extra: str = '', settings: Optional[Dict[str, str]] = None,
                 name: str = 'af', wait: bool = True) -> None:
        """start the Media AF from a copy of its maf.yaml. servers: the Media ASs as (host, M3 port); the default is the Media AS of this stack, reached through
        the recorder. integration: the Open5GS integration (the Media AF finds the PCF and the BSF through the NRF at 127.0.0.10). extra: text added to the
        maf section (for example `policyTemplateValidation: operator`). settings: keys that maf.yaml has already, with the value to give them (for example dataCollectionDir).
        name: the name of the process and of its log (a feature that runs a short-lived second Media AF gives it another one), wait: whether to wait for the M1 port."""
        build = self.config.af_build
        store = os.path.join(self.work, 'af-store')
        certmgr = os.path.join(self.work, 'self-signed-certmgr')
        with open(os.path.join(build, 'tools', 'self-signed-certmgr')) as handle:
            script = handle.read()
        with open(certmgr, 'w') as handle:
            handle.write(re.sub(r'^cert_store=.*$', 'cert_store="%s"' % store, script, flags=re.M))
        os.chmod(certmgr, 0o755)
        with open(os.path.join(build, 'src', 'mediaaf', 'maf.yaml')) as handle:
            text = handle.read()
        text = re.sub(r'certificateManager:.*', 'certificateManager: ' + certmgr, text, count=1)
        if servers is None:
            servers = [(AS_HOST, AS_M3_PORT) if os.environ.get('E2E_NO_TAP') else (TAP_HOST, TAP_PORT)]     # E2E_NO_TAP=1: a diagnostic run in which the Media AF talks to the Media AS directly
        block = ''.join('      - canonicalHostname: %s\n        urlPathPrefixFormat: /m4d/provisioning-session-{provisioningSessionId}/\n        m3Port: %d\n' % (host, port) for host, port in servers)
        text, count = re.subn(r'(applicationServers:\n)\s+- canonicalHostname: localhost\n\s+urlPathPrefixFormat:[^\n]*\n\s+m3Port: \d+\n', lambda m: m.group(1) + block, text, count=1)
        if count != 1:
            raise RuntimeError('the applicationServers block of maf.yaml has another shape than this script expects')
        if integration:
            text = text.replace('open5gsIntegration: false', 'open5gsIntegration: true', 1)
            # the Media AF finds the other network functions through the NRF of the core: its own SBI server, and the NRF as a client; the section of its own NRF goes
            text, count = re.subn(r'    sbi:\n      - addr: 127.0.0.22\n        port: 7777\n',
                                  '    sbi:\n      server:\n        - address: 127.0.0.22\n          port: 7777\n      client:\n        nrf:\n          - uri: http://127.0.0.10:7777\n', text, count=1)
            text, count2 = re.subn(r'\nnrf:\n    sbi:\n      server:\n        - address: 127.0.0.10\n          port: 7777\n', '\n', text, count=1)
            if count != 1 or count2 != 1:
                raise RuntimeError('the sbi or nrf block of maf.yaml has another shape than this script expects')
        for key, value in (settings or {}).items():
            text, count = re.subn(r'^(\s+%s:).*$' % re.escape(key), lambda m: '%s %s' % (m.group(1), value), text, count=1, flags=re.M)
            if count != 1:
                raise RuntimeError('maf.yaml has no %s to set' % key)
        text = text.replace('port: 7777', 'port: %d' % AF_PORT)
        if extra:
            text = text.replace('\nmaf:\n', '\nmaf:\n' + ''.join('    %s\n' % line for line in extra.strip().splitlines()), 1)
        if self.config.af_edit is not None:
            text = self.config.af_edit(text)
        configuration = os.path.join(self.work, 'maf.yaml' if name == 'af' else 'maf-%s.yaml' % name)
        with open(configuration, 'w') as handle:
            handle.write(text)
        libraries = [os.path.dirname(p) for p in subprocess.run(['find', build, '-name', '*.so*'], capture_output=True, text=True, timeout=60).stdout.split()]
        env = dict(os.environ)
        env['LD_LIBRARY_PATH'] = ':'.join(sorted(set(libraries)) + ([self.config.af_ld_library_path] if self.config.af_ld_library_path else []))
        env.update(self.config.af_env)
        process = self._start(name, ['nice', os.path.join(build, 'src', 'mediaaf', 'open5gs-mafd'), '-c', configuration], env, cwd=build)
        if wait and not wait_port(AF_M1, AF_PORT, 60, process):
            raise RuntimeError('the Media AF did not listen at M1; see %s' % os.path.join(self.logs, name + '.log'))

    def start(self) -> None:
        self.network()
        self.start_origin()
        self.start_as()
        # the Media AF reaches the Media AS at M3 through a passive recorder (m3tap.py), which copies the bytes and changes none of them
        self.tap = m3tap.M3Tap(TAP_HOST, TAP_PORT, AS_HOST, AS_M3_PORT)
        self.start_af()
