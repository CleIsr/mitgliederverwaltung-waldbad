"""Dateiformat der verschlüsselten Vereinsdatei (*.wbv).

Aufbau::

    MAGIC (4 Bytes) | Header-Länge (4 Bytes, big endian) | Header (JSON, UTF-8) | Body

Der Header ist unverschlüsselt, aber als "associated data" an die
Verschlüsselung des Bodys gebunden: Jede Veränderung am Header macht die
Datei unlesbar. Er enthält pro Benutzer einen "Schlüsselplatz" mit dem
Datenbankschlüssel (und für Kassierer/Administrator dem Bankschlüssel),
verschlüsselt mit einem aus dem Benutzerpasswort abgeleiteten Schlüssel.

Der Body ist die serialisierte SQLite-Datenbank, verschlüsselt mit dem
Datenbankschlüssel.
"""

from __future__ import annotations

import json
import os
import struct
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import crypto
from .roles import Role

MAGIC = b"WBV1"
FORMAT_VERSION = 1


class ContainerError(Exception):
    pass


class WrongPasswordError(ContainerError):
    pass


@dataclass
class KeySlot:
    user: str
    display_name: str
    role: Role
    salt: bytes
    db_key_wrapped: bytes
    bank_key_wrapped: bytes | None
    must_change_password: bool = False

    def to_dict(self) -> dict:
        return {
            "user": self.user,
            "display_name": self.display_name,
            "role": self.role.value,
            "salt": crypto.b64e(self.salt),
            "db_key": crypto.b64e(self.db_key_wrapped),
            "bank_key": crypto.b64e(self.bank_key_wrapped) if self.bank_key_wrapped else None,
            "must_change_password": self.must_change_password,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "KeySlot":
        return cls(
            user=d["user"],
            display_name=d.get("display_name") or d["user"],
            role=Role(d["role"]),
            salt=crypto.b64d(d["salt"]),
            db_key_wrapped=crypto.b64d(d["db_key"]),
            bank_key_wrapped=crypto.b64d(d["bank_key"]) if d.get("bank_key") else None,
            must_change_password=bool(d.get("must_change_password", False)),
        )


@dataclass
class Header:
    revision: int = 0
    saved_at: str = ""
    saved_by: str = ""
    kdf: crypto.KdfParams = field(default_factory=crypto.KdfParams)
    slots: list[KeySlot] = field(default_factory=list)

    def to_bytes(self) -> bytes:
        data = {
            "format": FORMAT_VERSION,
            "revision": self.revision,
            "saved_at": self.saved_at,
            "saved_by": self.saved_by,
            "kdf": self.kdf.to_dict(),
            "slots": [s.to_dict() for s in self.slots],
        }
        return json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")

    @classmethod
    def from_bytes(cls, raw: bytes) -> "Header":
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ContainerError("Dateikopf ist beschädigt") from exc
        if data.get("format") != FORMAT_VERSION:
            raise ContainerError(
                f"Dateiformat {data.get('format')} wird von dieser Programmversion nicht unterstützt"
            )
        return cls(
            revision=int(data["revision"]),
            saved_at=data.get("saved_at", ""),
            saved_by=data.get("saved_by", ""),
            kdf=crypto.KdfParams.from_dict(data["kdf"]),
            slots=[KeySlot.from_dict(s) for s in data["slots"]],
        )

    def slot(self, user: str) -> KeySlot | None:
        user_l = user.strip().lower()
        for s in self.slots:
            if s.user.lower() == user_l:
                return s
        return None


@dataclass
class Keys:
    db_key: bytes
    bank_key: bytes | None


def _slot_aad(user: str, purpose: str) -> bytes:
    return f"slot:{user.lower()}:{purpose}".encode()


def make_slot(
    user: str,
    display_name: str,
    role: Role,
    password: str,
    keys: Keys,
    kdf: crypto.KdfParams,
    must_change_password: bool = False,
) -> KeySlot:
    salt = crypto.new_salt()
    kek = crypto.derive_key(password, salt, kdf)
    bank_wrapped = None
    if role.sees_bank_data:
        if keys.bank_key is None:
            raise ContainerError("Für diese Rolle wird der Bankschlüssel benötigt")
        bank_wrapped = crypto.encrypt(kek, keys.bank_key, _slot_aad(user, "bank"))
    return KeySlot(
        user=user.strip(),
        display_name=display_name.strip() or user.strip(),
        role=role,
        salt=salt,
        db_key_wrapped=crypto.encrypt(kek, keys.db_key, _slot_aad(user, "db")),
        bank_key_wrapped=bank_wrapped,
        must_change_password=must_change_password,
    )


def unlock_slot(slot: KeySlot, password: str, kdf: crypto.KdfParams) -> Keys:
    kek = crypto.derive_key(password, slot.salt, kdf)
    try:
        db_key = crypto.decrypt(kek, slot.db_key_wrapped, _slot_aad(slot.user, "db"))
        bank_key = (
            crypto.decrypt(kek, slot.bank_key_wrapped, _slot_aad(slot.user, "bank"))
            if slot.bank_key_wrapped
            else None
        )
    except crypto.DecryptionError as exc:
        raise WrongPasswordError("Benutzername oder Passwort ist falsch") from exc
    return Keys(db_key=db_key, bank_key=bank_key)


def read_header(path: Path) -> Header:
    with open(path, "rb") as fh:
        magic = fh.read(4)
        if magic != MAGIC:
            raise ContainerError("Die Datei ist keine Datei der Mitgliederverwaltung")
        (hlen,) = struct.unpack(">I", fh.read(4))
        return Header.from_bytes(fh.read(hlen))


def read_container(path: Path) -> tuple[Header, bytes, bytes]:
    """Liest eine Datei und liefert (Header, Header-Rohbytes, verschlüsselter Body)."""
    raw = Path(path).read_bytes()
    if raw[:4] != MAGIC:
        raise ContainerError("Die Datei ist keine Datei der Mitgliederverwaltung")
    (hlen,) = struct.unpack(">I", raw[4:8])
    header_raw = raw[8 : 8 + hlen]
    body = raw[8 + hlen :]
    return Header.from_bytes(header_raw), header_raw, body


def decrypt_body(header_raw: bytes, body: bytes, db_key: bytes) -> bytes:
    try:
        return crypto.decrypt(db_key, body, aad=header_raw)
    except crypto.DecryptionError as exc:
        raise ContainerError("Die Datei ist beschädigt oder wurde verändert") from exc


def write_container(path: Path, header: Header, db_bytes: bytes, db_key: bytes) -> None:
    """Schreibt die Datei atomar: erst in eine temporäre Datei, dann umbenennen."""
    path = Path(path)
    header.saved_at = datetime.now().isoformat(timespec="seconds")
    header_raw = header.to_bytes()
    body = crypto.encrypt(db_key, db_bytes, aad=header_raw)
    payload = MAGIC + struct.pack(">I", len(header_raw)) + header_raw + body
    fd, tmp = tempfile.mkstemp(prefix=".~", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
