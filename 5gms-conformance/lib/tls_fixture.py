# License: 5G-MAG Public License (v1.0)
# Author: Jordi J. Gimenez (5G-MAG)
# Copyright: (C) 2026 5G-MAG Association
"""A certificate authority for the tests, made at run time: the Media Application Provider's CA that signs the Certificate Signing Request of a Server
Certificate, and the CA that issues the TLS certificate of a Media AF. The CA is a test fixture, not a component under test; nothing here is committed.
"""
import datetime
import os
from typing import Iterable, Tuple

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID


class Authority(object):
    def __init__(self, common_name: str = 'Conformance test CA'):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])
        self.now = datetime.datetime.now(datetime.timezone.utc)
        self.certificate = (x509.CertificateBuilder().subject_name(self.name).issuer_name(self.name).public_key(self.key.public_key())
                            .serial_number(x509.random_serial_number()).not_valid_before(self.now - datetime.timedelta(days=1))
                            .not_valid_after(self.now + datetime.timedelta(days=30))
                            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True).sign(self.key, hashes.SHA256()))

    def write_certificate(self, path: str) -> str:
        with open(path, 'wb') as handle:
            handle.write(self.certificate.public_bytes(serialization.Encoding.PEM))
        return path

    def sign_request(self, request: x509.CertificateSigningRequest) -> x509.Certificate:
        """the certificate for a Certificate Signing Request: its subject and public key, and its Subject Alternative Names"""
        return (x509.CertificateBuilder().subject_name(request.subject).issuer_name(self.name).public_key(request.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(self.now - datetime.timedelta(days=1))
                .not_valid_after(self.now + datetime.timedelta(days=30))
                .add_extension(request.extensions.get_extension_for_class(x509.SubjectAlternativeName).value, critical=False)
                .sign(self.key, hashes.SHA256()))

    def issue(self, common_name: str, names: Iterable[str] = (), addresses: Iterable[str] = (), days: int = 30) -> Tuple[bytes, bytes]:
        """a key and a certificate for a server (for the host names and IP addresses given): (private key PEM, certificate PEM)"""
        import ipaddress
        key = ec.generate_private_key(ec.SECP256R1())
        alternatives = [x509.DNSName(n) for n in names] + [x509.IPAddress(ipaddress.ip_address(a)) for a in addresses]
        builder = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])).issuer_name(self.name)
                   .public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(self.now - datetime.timedelta(days=1))
                   .not_valid_after(self.now + datetime.timedelta(days=days)))
        if alternatives:
            builder = builder.add_extension(x509.SubjectAlternativeName(alternatives), critical=False)
        certificate = builder.sign(self.key, hashes.SHA256())
        return (key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
                certificate.public_bytes(serialization.Encoding.PEM))


def write_pair(directory: str, name: str, key_pem: bytes, certificate_pem: bytes) -> Tuple[str, str]:
    os.makedirs(directory, exist_ok=True)
    key_path, pem_path = os.path.join(directory, name + '.key'), os.path.join(directory, name + '.pem')
    with open(key_path, 'wb') as handle:
        handle.write(key_pem)
    os.chmod(key_path, 0o600)
    with open(pem_path, 'wb') as handle:
        handle.write(certificate_pem)
    return key_path, pem_path
