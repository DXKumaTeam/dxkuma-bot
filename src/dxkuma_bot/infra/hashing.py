from __future__ import annotations

import hashlib
import hmac

from dxkuma_bot.config import settings


def get_hash_hexdigest(input_str: str, extra_salt: str = "") -> str:
    """加盐 HMAC，截 8 位十六进制，沿用旧库列宽与去重键。"""
    message = f"{extra_salt}{input_str}"
    digest = hmac.new(
        settings.hash_salt.encode(), message.encode(), hashlib.sha256
    ).hexdigest()
    return digest[:8]
