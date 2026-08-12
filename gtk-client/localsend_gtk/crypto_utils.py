"""Self-signed TLS certificate handling for HTTPS mode.

LocalSend devices identify themselves by the SHA-256 fingerprint of a
self-signed certificate generated once per install (see
packages/core/src/crypto/cert.rs for the reference implementation). We
generate an equivalent RSA certificate with the `cryptography` library and
cache it on disk so the fingerprint stays stable across runs.
"""
from __future__ import annotations

import datetime
import hashlib
import os
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def fingerprint_of_der(der_bytes: bytes) -> str:
    """SHA-256 fingerprint of a DER-encoded certificate, uppercase hex."""
    return hashlib.sha256(der_bytes).hexdigest().upper()


class DeviceCertificate:
    """A self-signed certificate + private key, persisted on disk."""

    def __init__(self, cert_path: Path, key_path: Path):
        self.cert_path = cert_path
        self.key_path = key_path
        self._der: bytes
        self._cert_pem: bytes
        self._key_pem: bytes
        self._load_or_create()

    @property
    def fingerprint(self) -> str:
        return fingerprint_of_der(self._der)

    @property
    def cert_pem_path(self) -> Path:
        return self.cert_path

    @property
    def key_pem_path(self) -> Path:
        return self.key_path

    def _load_or_create(self) -> None:
        if self.cert_path.exists() and self.key_path.exists():
            try:
                self._cert_pem = self.cert_path.read_bytes()
                self._key_pem = self.key_path.read_bytes()
                cert = x509.load_pem_x509_certificate(self._cert_pem)
                self._der = cert.public_bytes(serialization.Encoding.DER)
                return
            except Exception:
                pass  # fall through to regeneration on any corruption
        self._generate()

    def _generate(self) -> None:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = issuer = x509.Name(
            [x509.NameAttribute(NameOID.COMMON_NAME, "LocalSend GTK")]
        )
        now = datetime.datetime.now(datetime.timezone.utc)
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=3650))
            .add_extension(
                x509.SubjectAlternativeName([x509.DNSName("localsend")]),
                critical=False,
            )
            .sign(key, hashes.SHA256())
        )

        self._der = cert.public_bytes(serialization.Encoding.DER)
        self._cert_pem = cert.public_bytes(serialization.Encoding.PEM)
        self._key_pem = key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )

        self.cert_path.parent.mkdir(parents=True, exist_ok=True)
        self.cert_path.write_bytes(self._cert_pem)
        self.key_path.write_bytes(self._key_pem)
        os.chmod(self.key_path, 0o600)
