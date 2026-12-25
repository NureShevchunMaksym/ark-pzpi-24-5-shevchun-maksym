"""Хешування паролів і створення ключів доступу."""

import hashlib
import hmac
import secrets

SCRYPT_PARAMS = {"n": 2**14, "r": 8, "p": 1}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT_PARAMS)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt, expected = stored.split("$")
    digest = hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), **SCRYPT_PARAMS
    )
    return hmac.compare_digest(digest.hex(), expected)


def new_secret() -> str:
    """Випадковий токен користувача або ключ пристрою."""
    return secrets.token_urlsafe(32)


def hash_secret(secret: str) -> str:
    """У БД потрапляє лише хеш, тому витік таблиці не розкриває ключів."""
    return hashlib.sha256(secret.encode()).hexdigest()
