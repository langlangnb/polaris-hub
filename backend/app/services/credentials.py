import base64

from app.core.config import settings


class CredentialCipher:
    @staticmethod
    def encrypt(value: str) -> str:
        raw = f"{settings.encryption_key}:{value}".encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("utf-8")

    @staticmethod
    def decrypt(value: str) -> str:
        decoded = base64.urlsafe_b64decode(value.encode("utf-8")).decode("utf-8")
        prefix = f"{settings.encryption_key}:"
        if not decoded.startswith(prefix):
            raise ValueError("解密失败")
        return decoded[len(prefix) :]
