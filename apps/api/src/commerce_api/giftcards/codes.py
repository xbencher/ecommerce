"""Gift card codes: 16 characters of Crockford base32 (80 random bits), shown in groups of four.

Only the SHA-256 of the normalised code is stored, with its last four characters for staff to
recognise a card. 80 bits cannot be guessed online behind the redemption rate limit, nor
reversed from a leaked hash.
"""

import hashlib
import secrets
from typing import Final

ALPHABET: Final = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
LENGTH: Final = 16
_GROUP: Final = 4
# Crockford decoding: letters easily misread as digits are accepted as those digits.
_READ_AS: Final = str.maketrans({"O": "0", "I": "1", "L": "1"})
_IGNORED: Final = str.maketrans("", "", " -")


def new_code() -> str:
    """A fresh code, normalised (no separators)."""
    return "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))


def display(code: str) -> str:
    """`ABCD-EFGH-JKMN-PQRS`, as printed on the card and in the email."""
    return "-".join(code[i : i + _GROUP] for i in range(0, len(code), _GROUP))


def normalise(raw: str) -> str | None:
    """What a shopper typed, as a code; None if it cannot be one."""
    code = raw.upper().translate(_IGNORED).translate(_READ_AS)
    if len(code) != LENGTH or any(char not in ALPHABET for char in code):
        return None
    return code


def code_hash(code: str) -> bytes:
    return hashlib.sha256(code.encode("ascii")).digest()


def last4(code: str) -> str:
    return code[-_GROUP:]
