# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""Start a real 5G core around the Media AF without Docker, in the private network namespace of run.sh.

What runs (all of them are the daemons of the Open5GS tree that is built with the Media AF, AF_BUILD/subprojects/open5gs):
  MongoDB (subscriber database)   127.0.0.1:27017
  NRF 127.0.0.10, SCP 127.0.0.200, UDR 127.0.0.20, UDM 127.0.0.12, AUSF 127.0.0.11, NSSF 127.0.0.14, BSF 127.0.0.15, PCF 127.0.0.13,
  SMF 127.0.0.4, UPF 127.0.0.7, AMF 127.0.0.5
  the "hold" program of the Open5GS test suite: a gNB and a UE that register and set up one PDU session on the DNN internet, and then wait
  (it is not a stand-in for any component under test: the PCF, BSF, SMF and UPF answer it as they answer a real gNB and UE)

The configuration of every daemon is the vonr.yaml of the Open5GS tree with the 4G and Diameter parts switched off; the PCF section of that
file holds the Background Data Transfer transfer policies that the PCF offers (rating group, bit rates, time window of the day).
"""
import os
import re
import subprocess
import time
from typing import Dict, List, Optional

import stack

NETWORK_FUNCTIONS = ['nrf', 'scp', 'udr', 'udm', 'ausf', 'nssf', 'bsf', 'pcf', 'smf', 'upf', 'amf']
NRF_URI = 'http://127.0.0.10:7777'
PCF_ADDRESS = '127.0.0.13'
BSF_ADDRESS = '127.0.0.15'
PCF_PORT = 7777
BDT_RATING_GROUP_LIMITS = {10: (10000000, 2000000, '01:00', '05:00')}      # as in vonr.yaml; read back from the configuration copy by the feature


def open5gs_dir(config) -> str:
    return os.path.join(config.af_build, 'subprojects', 'open5gs')


def core_problems(config) -> List[str]:
    found = []
    base = open5gs_dir(config)
    for nf in NETWORK_FUNCTIONS:
        path = os.path.join(base, 'src', nf, 'open5gs-%sd' % nf)
        if not os.path.exists(path):
            found.append('AF_BUILD (open5gs-%sd) not found at %s' % (nf, path))
    for what, path in (('AF_BUILD (tests/hold/hold)', os.path.join(base, 'tests', 'hold', 'hold')),
                       ('AF_BUILD (vonr.yaml)', os.path.join(base, 'configs', 'vonr.yaml')),
                       ('MONGOD', config.mongod)):
        if not os.path.exists(path):
            found.append('%s not found at %s' % (what, path))
    return found


def network(config=None) -> None:
    """what the core needs on top of the loopback addresses of Stack.network(): the address of the SCP and the TUN device of the UPF"""
    subprocess.run(['ip', 'addr', 'add', '127.0.0.200/8', 'dev', 'lo'], capture_output=True, timeout=20)
    subprocess.run(['ip', 'tuntap', 'add', 'name', 'ogstun', 'mode', 'tun'], check=True, timeout=20)
    subprocess.run(['ip', 'addr', 'add', '10.45.0.1/16', 'dev', 'ogstun'], check=True, timeout=20)
    subprocess.run(['ip', 'addr', 'add', '2001:db8:cafe::1/48', 'dev', 'ogstun'], capture_output=True, timeout=20)
    subprocess.run(['ip', 'link', 'set', 'ogstun', 'up'], check=True, timeout=20)


def make_configurations(config, work: str, bdt: Optional[str] = None) -> Dict[str, str]:
    """core.yaml for the daemons and hold.yaml for the hold program (which must not start the daemons itself), from the vonr.yaml of the tree"""
    import yaml
    base = open5gs_dir(config)
    with open(os.path.join(base, 'configs', 'vonr.yaml')) as handle:
        document = yaml.safe_load(handle)
    parameter = document.setdefault('global', {}).setdefault('parameter', {})
    for epc in ('sepp', 'mme', 'sgwc', 'sgwu', 'pcrf', 'hss'):
        parameter['no_' + epc] = True
    document['db_uri'] = 'mongodb://127.0.0.1:27017/open5gs'
    for section in ('smf', 'amf'):
        if isinstance(document.get(section), dict):
            document[section].pop('freeDiameter', None)
    if bdt is not None:
        document['pcf']['bdt'] = yaml.safe_load(bdt)
    document.setdefault('logger', {})
    document['logger'] = {'level': 'info'}
    core = os.path.join(work, 'core.yaml')
    with open(core, 'w') as handle:
        yaml.safe_dump(document, handle, default_flow_style=False)
    for nf in NETWORK_FUNCTIONS:
        parameter['no_' + nf] = True       # hold starts nothing itself
    hold = os.path.join(work, 'hold.yaml')
    with open(hold, 'w') as handle:
        yaml.safe_dump(document, handle, default_flow_style=False)
    return {'core': core, 'hold': hold, 'pcf_section': document['pcf']}


class Core(object):
    """The core daemons and the held UE, started inside the namespace by pid and stopped by pid"""

    def __init__(self, chain: 'stack.Stack'):
        self.chain = chain
        self.config = chain.config
        self.work = chain.work
        self.files: Dict[str, str] = {}
        self.ue_address = ''
        self.hold_file = os.path.join(self.work, 'hold')
        for suffix in ('.ready', '.release', '.n2'):            # a work directory that is used again must not show the answers of the earlier run
            if os.path.exists(self.hold_file + suffix):
                os.remove(self.hold_file + suffix)

    def environment(self) -> Dict[str, str]:
        env = dict(os.environ)
        if self.config.af_ld_library_path:
            env['LD_LIBRARY_PATH'] = self.config.af_ld_library_path + (os.pathsep + env['LD_LIBRARY_PATH'] if env.get('LD_LIBRARY_PATH') else '')
        return env

    def start_mongo(self) -> None:
        db = os.path.join(self.work, 'mongo-db')
        os.makedirs(db, exist_ok=True)
        self.chain._start('mongod', ['nice', self.config.mongod, '--dbpath', db, '--bind_ip', '127.0.0.1', '--port', '27017', '--nounixsocket'], dict(os.environ))
        if not stack.wait_port('127.0.0.1', 27017, 60, self.chain.processes['mongod']):
            raise RuntimeError('MongoDB did not listen; see %s' % os.path.join(self.chain.logs, 'mongod.log'))

    def start_daemon(self, nf: str, wait_address: str, wait_port: int = 7777) -> None:
        base = open5gs_dir(self.config)
        env = self.environment()
        process = self.chain._start(nf, ['nice', os.path.join(base, 'src', nf, 'open5gs-%sd' % nf), '-c', self.files['core']], env, cwd=self.work)
        if wait_address and not stack.wait_port(wait_address, wait_port, 40, process):
            raise RuntimeError('open5gs-%sd did not listen; see %s' % (nf, os.path.join(self.chain.logs, nf + '.log')))

    def start(self, bdt: Optional[str] = None) -> None:
        network(self.config)
        self.files = make_configurations(self.config, self.work, bdt)
        self.start_mongo()
        self.start_daemon('nrf', '127.0.0.10')
        self.start_daemon('scp', '127.0.0.200')
        for nf, address in (('udr', '127.0.0.20'), ('udm', '127.0.0.12'), ('ausf', '127.0.0.11'), ('nssf', '127.0.0.14'), ('bsf', BSF_ADDRESS), ('pcf', PCF_ADDRESS),
                            ('smf', '127.0.0.4'), ('amf', '127.0.0.5')):
            self.start_daemon(nf, address, 7777 if nf != 'amf' else 7777)
        self.start_daemon('upf', '')
        time.sleep(1.0)

    def start_ue(self, subscriber: str = 'ims', timeout: float = 60.0) -> str:
        """the gNB and UE of the hold program register and set up a PDU session; returns the IPv4 address of the UE.
        subscriber 'ims': a subscription with the DNN ims and PCC rules for the QoS indices 1 and 2 (the PCF can install a policy for them);
        'simple': a subscription on the DNN internet without PCC rules (the PCF refuses a policy that needs one)"""
        base = open5gs_dir(self.config)
        env = dict(self.environment(), OGS_TEST_HOLD_FILE=self.hold_file, OGS_TEST_HOLD_SUBSCRIBER=subscriber, OGS_TEST_HOLD_SECONDS='900')
        process = self.chain._start('ue', ['nice', os.path.join(base, 'tests', 'hold', 'hold'), '-c', self.files['hold']], env, cwd=self.work)
        ready = self.hold_file + '.ready'
        deadline = time.time() + timeout
        while time.time() < deadline:
            if os.path.exists(ready):
                with open(ready) as handle:
                    self.ue_address = handle.read().strip()
                if self.ue_address:
                    return self.ue_address
            if process.poll() is not None:
                break
            time.sleep(0.3)
        raise RuntimeError('the gNB and UE of the hold program did not get a PDU session; see %s' % os.path.join(self.chain.logs, 'ue.log'))

    def release_ue(self) -> None:
        with open(self.hold_file + '.release', 'w') as handle:
            handle.write('go\n')
