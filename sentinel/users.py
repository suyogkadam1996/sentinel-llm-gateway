"""Sign-in for the web app: people have passwords, apps have keys.

App keys are long and random, so a fast hash protects them. People choose guessable passwords, so
these get scrypt: a hash that is slow on purpose, with a random "salt" per person.
"""

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass

_COST = {"n": 2**14, "r": 8, "p": 1}  # about 50 ms and 16 MB per check


@dataclass(frozen=True)
class User:
    email: str
    name: str
    role: str  # "developer" (tries out the gateway) or "platform" (sees costs and attacks)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_COST)
    return "$".join(["scrypt", base64.b64encode(salt).decode(), base64.b64encode(digest).decode()])


# Checked when the email is unknown, so an unknown email takes as long as a wrong password.
_NOBODY = hash_password(secrets.token_hex())


def password_matches(password: str, stored: str | None) -> bool:
    _, salt, digest = (stored or _NOBODY).split("$")
    found = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), **_COST)
    return hmac.compare_digest(found, base64.b64decode(digest)) and stored is not None
