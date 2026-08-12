"""This device's identity: alias/model/type from Settings, plus the
fingerprint used on the wire (certificate hash in HTTPS mode, a persisted
random token in HTTP mode)."""
from __future__ import annotations

from .constants import PROTOCOL_HTTPS
from .crypto_utils import DeviceCertificate
from .net.discovery import SelfInfo
from .storage.paths import config_dir
from .storage.settings import Settings


class Identity:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.certificate = DeviceCertificate(
            config_dir() / "cert.pem", config_dir() / "key.pem"
        )

    @property
    def fingerprint(self) -> str:
        if self.settings.protocol == PROTOCOL_HTTPS:
            return self.certificate.fingerprint
        return self.settings.device_id.replace("-", "").upper()

    def to_self_info(self) -> SelfInfo:
        return SelfInfo(
            alias=self.settings.alias,
            device_model=self.settings.device_model,
            device_type=self.settings.device_type,
            fingerprint=self.fingerprint,
            port=self.settings.port,
            protocol=self.settings.protocol,
            download=False,
        )

    def to_register_dto(self) -> dict:
        info = self.to_self_info()
        return {
            "alias": info.alias,
            "version": "2.1",
            "deviceModel": info.device_model,
            "deviceType": info.device_type,
            "fingerprint": info.fingerprint,
            "port": info.port,
            "protocol": info.protocol,
            "download": info.download,
        }

    def to_identity_dto(self) -> dict:
        """Body used for GET /info and as the register/prepare-upload response."""
        info = self.to_self_info()
        return {
            "alias": info.alias,
            "deviceModel": info.device_model,
            "deviceType": info.device_type,
            "fingerprint": info.fingerprint,
            "download": info.download,
        }
