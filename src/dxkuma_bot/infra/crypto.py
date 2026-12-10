from __future__ import annotations

from cryptography.fernet import Fernet

from dxkuma_bot.config import settings


def _fernet() -> Fernet:
    return Fernet(settings.fernet_key.encode())


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()
