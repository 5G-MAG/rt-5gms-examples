# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Run the real Media Session Handler (a library for Android) on the JVM, inside the namespace of the chain, against the real Media AF.

The Media Session Handler repository holds a JUnit test class that is inert unless the environment names a Media AF
(library/src/test/java/com/fivegmag/a5gmsmediasessionhandler/conformance/AfM5ConformanceTest.kt). This module starts Gradle for that class only,
offline, with the variables set, and reads what it left: the result of the test (the JUnit XML) and the observations that the test wrote (observed.json).
The test and this program meet at named points through files in a shared directory: the test creates ready-<name> and waits for go-<name>.

Environment (README.md): MSH_DIR (the checkout of rt-5gms-media-session-handler), MSH_GRADLE_ARGS (further Gradle arguments, for example
--offline and -Dmaven.repo.local=<private copy of the Maven repository>), MSH_GRADLE_LOCK (a lock file: the Gradle run waits for it with flock, so that only
one Gradle build runs at a time on a shared machine), ANDROID_HOME (the Android SDK).
"""
import json
import os
import shlex
import signal
import subprocess
import time
import xml.etree.ElementTree as ElementTree
from typing import Dict, List, Optional

import stack

TEST_CLASS = 'com.fivegmag.a5gmsmediasessionhandler.conformance.AfM5ConformanceTest'


def msh_dir(config) -> str:
    return getattr(config, 'msh_dir', '') or os.environ.get('MSH_DIR') or os.path.join(os.environ.get('REPOS', ''), 'rt-5gms-media-session-handler')


def problems(config) -> List[str]:
    found = []
    directory = msh_dir(config)
    if not os.path.exists(os.path.join(directory, 'gradlew')):
        found.append('MSH_DIR (gradlew of the Media Session Handler) not found at %s' % directory)
    elif not os.path.exists(os.path.join(directory, 'library', 'src', 'test', 'java', 'com', 'fivegmag', 'a5gmsmediasessionhandler', 'conformance', 'AfM5ConformanceTest.kt')):
        found.append('the test class AfM5ConformanceTest is not in %s (a checkout of the Media Session Handler that has it is needed)' % directory)
    if not os.environ.get('ANDROID_HOME') and not os.environ.get('ANDROID_SDK_ROOT'):
        found.append('ANDROID_HOME is not set (the Android SDK that the Gradle build of the Media Session Handler needs)')
    return found


class JvmClient(object):
    def __init__(self, config, work: str, logs: str):
        self.config, self.work, self.logs = config, work, logs
        self.directory = msh_dir(config)
        self.sync = os.path.join(work, 'msh-sync')
        os.makedirs(self.sync, exist_ok=True)
        self.process: Optional[subprocess.Popen] = None
        self.started = 0.0
        self.command: List[str] = []

    def junit_path(self) -> str:
        return os.path.join(self.directory, 'library', 'build', 'test-results', 'testDebugUnitTest', 'TEST-%s.xml' % TEST_CLASS)

    def start(self, environment: Dict[str, str]) -> None:
        """Gradle for the test class only; the run is the process of this object, in a process group of its own (stop() ends the group)"""
        for stale in (self.junit_path(),):
            if os.path.exists(stale):
                os.remove(stale)
        for name in os.listdir(self.sync):
            os.remove(os.path.join(self.sync, name))
        gradle = ['./gradlew', ':library:testDebugUnitTest', '--tests', TEST_CLASS, '--rerun', '-q', '--no-daemon'] + shlex.split(os.environ.get('MSH_GRADLE_ARGS', ''))
        lock = os.environ.get('MSH_GRADLE_LOCK', '')
        if lock:
            gradle = ['flock', '-w', os.environ.get('MSH_GRADLE_LOCK_WAIT', '7200'), lock] + gradle
        # `unshare -Urn` of run.sh maps the user to root, for which the JVM looks for /root/.gradle: the ordinary user again, in a user namespace of its own
        self.command = ['unshare', '-U', '--map-user=%d' % self.config.real_uid, '--map-group=%d' % self.config.real_gid, 'nice', '-n', '5'] + gradle
        env = dict(os.environ, **environment)
        env['FIVEGMAG_E2E_DIR'] = self.sync
        log = open(os.path.join(self.logs, 'gradle.log'), 'wb')
        self.process = subprocess.Popen(self.command, env=env, cwd=self.directory, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        self.started = time.time()

    def ready(self, name: str) -> bool:
        return os.path.exists(os.path.join(self.sync, 'ready-' + name))

    def go(self, name: str) -> None:
        with open(os.path.join(self.sync, 'go-' + name), 'w') as handle:
            handle.write('go')

    def wait_ready(self, name: str, timeout: float) -> bool:
        """true when the test is at the point; false when the time is up or Gradle has ended without it"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.ready(name):
                return True
            if self.process is not None and self.process.poll() is not None:
                return self.ready(name)
            time.sleep(0.5)
        return False

    def wait(self, timeout: float) -> Optional[int]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            code = self.process.poll()
            if code is not None:
                return code
            time.sleep(0.5)
        return None

    def stop(self) -> None:
        """end the process group of Gradle (the build, its single-use daemon and the test worker)"""
        if self.process is None:
            return
        try:
            os.killpg(self.process.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            self.process.wait(15)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(self.process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            self.process.wait()
        self.process = None

    def leftovers(self) -> List[str]:
        """processes whose command line names the directory of the Media Session Handler (Gradle daemons, test workers) that are still alive"""
        found = []
        completed = subprocess.run(['ps', '-eo', 'pid,args'], capture_output=True, text=True, timeout=20)
        for line in completed.stdout.splitlines()[1:]:
            if self.directory in line and 'ps -eo' not in line and 'gradle' in line.lower():
                found.append(line.strip()[:160])
        return found

    # -- what the test left ---------------------------------------------------------------------------------------------------------
    def junit(self) -> Dict[str, str]:
        """test name -> passed, failed, skipped; empty when there is no result"""
        path = self.junit_path()
        if not os.path.exists(path):
            return {}
        found = {}
        for case in ElementTree.parse(path).getroot().iter('testcase'):
            status = 'passed'
            if case.find('failure') is not None or case.find('error') is not None:
                status = 'failed'
            elif case.find('skipped') is not None:
                status = 'skipped'
            found[case.get('name', '')] = status
        return found

    def junit_failure(self) -> str:
        path = self.junit_path()
        if not os.path.exists(path):
            return ''
        for case in ElementTree.parse(path).getroot().iter('testcase'):
            for kind in ('failure', 'error'):
                element = case.find(kind)
                if element is not None:
                    return (element.get('message') or element.text or '')[:400]
        return ''

    def observed(self) -> List[dict]:
        path = os.path.join(self.sync, 'observed.json')
        if not os.path.exists(path):
            return []
        with open(path) as handle:
            return json.load(handle).get('events', [])


def of_kind(events: List[dict], kind: str) -> List[dict]:
    return [e for e in events if e.get('kind') == kind]
