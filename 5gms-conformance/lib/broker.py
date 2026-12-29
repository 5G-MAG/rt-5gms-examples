# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""A real MQTT broker for the notification channel of the Media AF: Eclipse Mosquitto, started from a package that was unpacked without root rights.

The broker is not written here and not replaced by anything: its own binary runs with a configuration that this module writes (a TLS listener, no anonymous
clients, a password file). What the broker saw is read from its own log (`log_type all`). The MQTT 5 client that reads what the broker delivers is paho-mqtt.
"""
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from typing import Dict, List, Optional, Tuple

import stack


class Broker(object):
    """one Mosquitto broker with one TLS listener"""

    def __init__(self, chain: stack.Stack, name: str, host: str, port: int, key: str, pem: str, users: Dict[str, str], allow_anonymous: bool = False):
        self.chain, self.name, self.host, self.port = chain, name, host, port
        self.key, self.pem, self.users, self.allow_anonymous = key, pem, users, allow_anonymous
        self.directory = os.path.join(chain.work, 'broker-' + name)
        self.log_path = os.path.join(self.directory, 'mosquitto.log')

    @staticmethod
    def root(config: stack.Config) -> str:
        """the directory that holds usr/sbin/mosquitto and usr/bin/mosquitto_passwd (MOSQUITTO_ROOT), or '' when mosquitto is on the PATH"""
        return config.mosquitto_root

    @staticmethod
    def problems(config: stack.Config) -> List[str]:
        found = []
        if config.mosquitto_root:
            for tool in ('usr/sbin/mosquitto', 'usr/bin/mosquitto_passwd'):
                if not os.path.exists(os.path.join(config.mosquitto_root, tool)):
                    found.append('MOSQUITTO_ROOT has no %s' % tool)
        elif not (shutil.which('mosquitto') and shutil.which('mosquitto_passwd')):
            found.append('no mosquitto broker: set MOSQUITTO_ROOT to a directory with an unpacked mosquitto package, or put mosquitto and mosquitto_passwd on the PATH')
        if not config.mqtt_pydeps or not os.path.isdir(os.path.join(config.mqtt_pydeps, 'paho')):
            try:
                import paho.mqtt.client  # noqa: F401
            except ImportError:
                found.append('paho-mqtt is not installed: set MQTT_PYDEPS to a directory made with `pip install --target <dir> paho-mqtt`')
        return found

    def _command(self, tool: str) -> str:
        root = self.chain.config.mosquitto_root
        return os.path.join(root, 'usr', 'sbin' if tool == 'mosquitto' else 'bin', tool) if root else tool

    def _environment(self) -> Dict[str, str]:
        env = dict(os.environ)
        root = self.chain.config.mosquitto_root
        if root:
            env['LD_LIBRARY_PATH'] = os.path.join(root, 'usr', 'lib', 'x86_64-linux-gnu') + (os.pathsep + env['LD_LIBRARY_PATH'] if env.get('LD_LIBRARY_PATH') else '')
        return env

    def start(self) -> None:
        os.makedirs(self.directory, exist_ok=True)
        passwords = os.path.join(self.directory, 'passwords')
        if os.path.exists(passwords):
            os.remove(passwords)
        first = True
        for user, secret in self.users.items():
            subprocess.run([self._command('mosquitto_passwd'), '-b'] + (['-c'] if first else []) + [passwords, user, secret], env=self._environment(), check=True,
                           capture_output=True, timeout=30)
            first = False
        os.chmod(passwords, 0o600)
        configuration = os.path.join(self.directory, 'mosquitto.conf')
        text = '''per_listener_settings true
listener %d %s
protocol mqtt
certfile %s
keyfile %s
tls_version tlsv1.3
allow_anonymous %s
%s
log_dest file %s
log_type all
connection_messages true
persistence false
''' % (self.port, self.host, self.pem, self.key, 'true' if self.allow_anonymous else 'false', ('password_file ' + passwords) if self.users else '', self.log_path)
        if self.chain.config.broker_edit is not None and self.name == 'a':          # a mutation check: the main broker is made wrong
            text = self.chain.config.broker_edit(text)
        with open(configuration, 'w') as handle:
            handle.write(text)
        # an ordinary user in a user namespace of its own, as the Media AS runs: the namespace of run.sh maps the user to root and the broker would try to drop its privileges
        argv = ['unshare', '-U', '--map-user=%d' % self.chain.config.real_uid, '--map-group=%d' % self.chain.config.real_gid, 'nice', self._command('mosquitto'), '-c', configuration]
        self.chain._start('broker-' + self.name, argv, self._environment(), cwd=self.directory)
        process = self.chain.processes['broker-' + self.name]
        if not stack.wait_port(self.host, self.port, 30, process):
            raise RuntimeError('the broker did not listen at %s:%d; see %s' % (self.host, self.port, os.path.join(self.chain.logs, 'broker-%s.log' % self.name)))

    def log(self) -> str:
        """what the broker wrote to its log so far"""
        if not os.path.exists(self.log_path):
            return ''
        with open(self.log_path, errors='replace') as handle:
            return handle.read()

    def stop(self) -> None:
        self.chain.stop_process('broker-' + self.name)

    def save_log(self) -> None:
        """copy the log of the broker next to the logs of the other components"""
        if os.path.exists(self.log_path):
            shutil.copy(self.log_path, os.path.join(self.chain.logs, 'broker-%s-mosquitto.log' % self.name))


class Message(object):
    def __init__(self, topic: str, payload: bytes, qos: int, retain: bool, payload_format: Optional[int], received: float):
        self.topic, self.payload, self.qos, self.retain, self.payload_format, self.received = topic, payload, qos, retain, payload_format, received


class Subscriber(object):
    """an MQTT 5 client over TLS (paho-mqtt) that connects to a broker the way a Media Session Handler would, subscribes, and keeps what the broker delivers with the
    properties of each PUBLISH packet"""

    def __init__(self, config: stack.Config, host: str, port: int, ca: str, username: Optional[str], password: Optional[str]):
        if config.mqtt_pydeps and config.mqtt_pydeps not in sys.path:
            sys.path.insert(0, config.mqtt_pydeps)
        import paho.mqtt.client as mqtt
        self.mqtt = mqtt
        self.host, self.port = host, port
        self.messages: List[Message] = []
        self.connect_code: Optional[int] = None          # the reason code of the CONNACK: 0 is success; None when no CONNACK came (for example a failed TLS handshake)
        self.connect_error = ''
        self.subscribed = threading.Event()
        self.connected = threading.Event()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='conformance-handler-%d' % (int(time.time() * 1000) % 100000), protocol=mqtt.MQTTv5)
        self.client.tls_set(ca_certs=ca)
        if username is not None:
            self.client.username_pw_set(username, password)
        self.client.on_connect = self._on_connect
        self.client.on_subscribe = lambda client, userdata, mid, reasons, properties: self.subscribed.set()
        self.client.on_message = self._on_message

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        self.connect_code = reason_code.value
        self.connected.set()

    def _on_message(self, client, userdata, message):
        properties = getattr(message, 'properties', None)
        indicator = getattr(properties, 'PayloadFormatIndicator', None) if properties is not None else None
        self.messages.append(Message(message.topic, bytes(message.payload), message.qos, bool(message.retain), indicator, time.time()))

    def connect(self, timeout: float = 10.0) -> bool:
        """connect and wait for the CONNACK; True when the broker accepted the connection"""
        try:
            self.client.connect(self.host, self.port, keepalive=30)
        except (OSError, ValueError) as err:
            self.connect_error = str(err)
            return False
        self.client.loop_start()
        self.connected.wait(timeout)
        return self.connect_code == 0

    def subscribe(self, topic: str, timeout: float = 10.0) -> bool:
        self.client.subscribe(topic, qos=1)
        return self.subscribed.wait(timeout)

    def wait_for(self, count: int, timeout: float = 20.0) -> List[Message]:
        deadline = time.time() + timeout
        while len(self.messages) < count and time.time() < deadline:
            time.sleep(0.1)
        return list(self.messages)

    def close(self) -> None:
        try:
            self.client.disconnect()
        except Exception:
            pass
        self.client.loop_stop()


def attempt(config: stack.Config, host: str, port: int, ca: str, username: Optional[str], password: Optional[str]) -> Tuple[Optional[int], str]:
    """one connection attempt: the CONNACK reason code (None when no CONNACK came) and the error text if the attempt failed before it"""
    client = Subscriber(config, host, port, ca, username, password)
    try:
        client.connect(10.0)
        return client.connect_code, client.connect_error
    finally:
        client.close()
