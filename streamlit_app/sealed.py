"""Locks and unlocks the results file. The code and the file are both on public GitHub, so the file is only as
safe as its password: publish.bat makes a long random one. Used by the main app (lock) and the online page (unlock)."""
import gzip
import hashlib
import json
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"SA1\n"
MIN_LENGTH = 12


class WrongPassword(Exception):
    pass


class BadFile(Exception):
    pass


def _key(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.strip().encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26, dklen=32)


def lock(data: dict, password: str) -> bytes:
    if len(password.strip()) < MIN_LENGTH:
        raise ValueError(f"The password must have at least {MIN_LENGTH} characters")
    salt, nonce = os.urandom(16), os.urandom(12)
    plain = gzip.compress(json.dumps(data, separators=(",", ":"), allow_nan=False).encode(), 9)
    return MAGIC + salt + nonce + AESGCM(_key(password, salt)).encrypt(nonce, plain, MAGIC)


def unlock(blob: bytes, password: str) -> dict:
    if not blob.startswith(MAGIC) or len(blob) < 60:
        raise BadFile("This is not a results file")
    salt, nonce, body = blob[4:20], blob[20:32], blob[32:]
    try:
        plain = AESGCM(_key(password, salt)).decrypt(nonce, body, MAGIC)
    except InvalidTag:
        raise WrongPassword from None
    return json.loads(gzip.decompress(plain))
