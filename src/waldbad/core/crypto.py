"""Kryptografische Grundbausteine.

- Schlüsselableitung aus Passwörtern mit scrypt (Standardbibliothek).
- Authentifizierte Verschlüsselung mit AES-256-GCM (Paket ``cryptography``).

Alle Funktionen arbeiten mit ``bytes``; Base64 wird nur für die Ablage in
JSON bzw. Textfeldern verwendet.
"""

from __future__ import annotations

import base64
import hashlib
import os
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

KEY_LEN = 32
NONCE_LEN = 12
SALT_LEN = 16

# Feldwerte, die mit dem Bankschlüssel verschlüsselt sind, beginnen mit diesem Präfix.
FIELD_PREFIX = "enc1:"


class DecryptionError(Exception):
    """Entschlüsselung fehlgeschlagen (falsches Passwort oder beschädigte Daten)."""


@dataclass(frozen=True)
class KdfParams:
    n: int = 2**15
    r: int = 8
    p: int = 1

    def to_dict(self) -> dict:
        return {"n": self.n, "r": self.r, "p": self.p}

    @classmethod
    def from_dict(cls, d: dict) -> "KdfParams":
        return cls(n=int(d["n"]), r=int(d["r"]), p=int(d["p"]))


def b64e(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def b64d(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


def new_key() -> bytes:
    return AESGCM.generate_key(bit_length=256)


def new_salt() -> bytes:
    return os.urandom(SALT_LEN)


def derive_key(password: str, salt: bytes, params: KdfParams) -> bytes:
    """Leitet aus einem Passwort einen 256-Bit-Schlüssel ab."""
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=params.n,
        r=params.r,
        p=params.p,
        maxmem=256 * 1024 * 1024,
        dklen=KEY_LEN,
    )


def encrypt(key: bytes, plaintext: bytes, aad: bytes = b"") -> bytes:
    """Verschlüsselt und liefert ``nonce || ciphertext``."""
    nonce = os.urandom(NONCE_LEN)
    return nonce + AESGCM(key).encrypt(nonce, plaintext, aad or None)


def decrypt(key: bytes, blob: bytes, aad: bytes = b"") -> bytes:
    if len(blob) < NONCE_LEN + 16:
        raise DecryptionError("Daten zu kurz")
    nonce, ct = blob[:NONCE_LEN], blob[NONCE_LEN:]
    try:
        return AESGCM(key).decrypt(nonce, ct, aad or None)
    except InvalidTag as exc:  # pragma: no cover - Pfad wird in Tests über DecryptionError geprüft
        raise DecryptionError("Entschlüsselung fehlgeschlagen") from exc


def encrypt_field(key: bytes, value: str | None, field: str) -> str | None:
    """Verschlüsselt einen Textwert für die Ablage in der Datenbank."""
    if value is None or value == "":
        return None
    blob = encrypt(key, value.encode("utf-8"), aad=f"field:{field}".encode())
    return FIELD_PREFIX + b64e(blob)


def decrypt_field(key: bytes | None, stored: str | None, field: str) -> str | None:
    """Entschlüsselt einen Feldwert. Ohne Schlüssel wird ``None`` geliefert."""
    if stored is None or stored == "":
        return None
    if not stored.startswith(FIELD_PREFIX):
        # Unverschlüsselter Altbestand (sollte nicht vorkommen)
        return stored
    if key is None:
        return None
    blob = b64d(stored[len(FIELD_PREFIX):])
    return decrypt(key, blob, aad=f"field:{field}".encode()).decode("utf-8")
