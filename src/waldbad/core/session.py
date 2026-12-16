"""Arbeitssitzung mit einer Vereinsdatei.

Ablauf:
1. ``Session.login`` prüft Benutzer und Passwort anhand des Dateikopfs.
2. ``acquire_lock`` setzt die Sperre. Ist die Datei gesperrt, kann die
   Sitzung schreibgeschützt geöffnet werden.
3. ``load`` entschlüsselt die Datenbank in den Arbeitsspeicher.
4. ``save`` schreibt atomar zurück, aber nur, wenn seit dem Laden niemand
   anderes gespeichert hat. Sonst entsteht eine Konfliktkopie.
5. ``close`` speichert, legt eine Sicherung an und hebt die Sperre auf.
"""

from __future__ import annotations

import socket
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import backup, container, crypto, schema
from .lock import FileLock, LockInfo, break_lock
from .roles import Role


class SessionError(Exception):
    pass


class ReadOnlyError(SessionError):
    pass


@dataclass
class SaveResult:
    saved: bool
    conflict_path: Path | None = None
    message: str = ""


def _new_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:", detect_types=0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


class Session:
    def __init__(self, path: Path, header: container.Header, slot: container.KeySlot, keys: container.Keys):
        self.path = Path(path)
        self.header = header
        self.slot = slot
        self.keys = keys
        self.conn: sqlite3.Connection | None = None
        self.lock: FileLock | None = None
        self.readonly = True
        self.base_revision = header.revision
        self._saved_changes = 0
        self._header_dirty = False

    # ------------------------------------------------------------------ Anlage
    @classmethod
    def create(
        cls,
        path: Path,
        admin_user: str,
        display_name: str,
        password: str,
        verein_name: str = "",
        kdf: crypto.KdfParams | None = None,
        lock_confirm_delay: float = 1.5,
    ) -> "Session":
        """Legt eine neue, leere Vereinsdatei mit einem Administrator an."""
        path = Path(path)
        if path.exists():
            raise SessionError(f"Die Datei {path.name} existiert bereits")
        validate_password(password)
        kdf = kdf or crypto.KdfParams()
        keys = container.Keys(db_key=crypto.new_key(), bank_key=crypto.new_key())
        slot = container.make_slot(admin_user, display_name, Role.ADMIN, password, keys, kdf)
        header = container.Header(revision=0, kdf=kdf, slots=[slot], saved_by=display_name)
        conn = _new_connection()
        schema.migrate(conn)
        schema.seed_defaults(conn)
        if verein_name:
            conn.execute("UPDATE verein SET name=? WHERE id=1", (verein_name,))
            conn.commit()
        container.write_container(path, header, conn.serialize(), keys.db_key)
        sess = cls(path, header, slot, keys)
        sess.conn = conn
        sess.lock = FileLock(path, slot.user, slot.display_name, confirm_delay=lock_confirm_delay)
        other = sess.lock.try_acquire()
        if other is not None:  # pragma: no cover - neue Datei kann niemand gesperrt haben
            raise SessionError("Neue Datei konnte nicht gesperrt werden")
        sess.readonly = False
        sess.log("Datei angelegt")
        sess._saved_changes = -1  # erzwingt Speichern
        sess.save()
        return sess

    # ------------------------------------------------------------------ Öffnen
    @classmethod
    def login(cls, path: Path, user: str, password: str) -> "Session":
        header = container.read_header(Path(path))
        slot = header.slot(user)
        if slot is None:
            raise container.WrongPasswordError("Benutzername oder Passwort ist falsch")
        keys = container.unlock_slot(slot, password, header.kdf)
        return cls(Path(path), header, slot, keys)

    def acquire_lock(self, force: bool = False, confirm_delay: float = 1.5) -> LockInfo | None:
        """Setzt die Sperre. Gibt die fremde Sperre zurück, falls die Datei belegt ist."""
        if force:
            other = self.lock_info()
            if other is not None and not (other.is_stale and self.role.manages_users):
                if other.user.lower() != self.slot.user.lower():
                    raise SessionError(
                        "Nur der Administrator kann eine Sperre aufheben, die älter als 12 Stunden ist"
                    )
            break_lock(self.path)
        self.lock = FileLock(self.path, self.slot.user, self.slot.display_name, confirm_delay=confirm_delay)
        other = self.lock.try_acquire()
        if other is None:
            self.readonly = False
        return other

    def lock_info(self) -> LockInfo | None:
        from .lock import read_lock

        return read_lock(self.path)

    def load(self) -> None:
        """Lädt die Datenbank frisch von der Platte (nach dem Sperren)."""
        header, header_raw, body = container.read_container(self.path)
        slot = header.slot(self.slot.user)
        if slot is None:
            raise SessionError("Ihr Benutzerkonto wurde zwischenzeitlich entfernt")
        db_bytes = container.decrypt_body(header_raw, body, self.keys.db_key)
        conn = _new_connection()
        conn.deserialize(db_bytes)
        conn.execute("PRAGMA foreign_keys = ON")
        old = schema.migrate(conn)
        self.header = header
        self.slot = slot
        self.base_revision = header.revision
        self.conn = conn
        self._saved_changes = conn.total_changes
        if old != schema.current_version() and not self.readonly:
            backup.create_backup(self.path)
            self._saved_changes = -1

    # ---------------------------------------------------------------- Eigenschaften
    @property
    def role(self) -> Role:
        return self.slot.role

    @property
    def user(self) -> str:
        return self.slot.user

    @property
    def display_name(self) -> str:
        return self.slot.display_name

    @property
    def is_dirty(self) -> bool:
        return self.conn is not None and (
            self.conn.total_changes != self._saved_changes or self._header_dirty
        )

    def require_writable(self) -> None:
        if self.readonly:
            raise ReadOnlyError("Die Datei ist schreibgeschützt geöffnet")

    # ---------------------------------------------------------------- Bankdaten
    def enc(self, value: str | None, field: str) -> str | None:
        if self.keys.bank_key is None:
            raise SessionError("Keine Berechtigung für Bankdaten")
        return crypto.encrypt_field(self.keys.bank_key, value, field)

    def dec(self, stored: str | None, field: str) -> str | None:
        return crypto.decrypt_field(self.keys.bank_key, stored, field)

    # ---------------------------------------------------------------- Protokoll
    def log(self, aktion: str, tabelle: str = "", datensatz_id: int | None = None, details: str = "") -> None:
        if self.conn is None or self.readonly:
            return
        self.conn.execute(
            "INSERT INTO protokoll (benutzer, aktion, tabelle, datensatz_id, details) VALUES (?, ?, ?, ?, ?)",
            (self.display_name, aktion, tabelle, datensatz_id, details),
        )

    # ---------------------------------------------------------------- Speichern
    def save(self) -> SaveResult:
        if self.readonly:
            return SaveResult(False, message="Schreibgeschützt geöffnet, nichts gespeichert")
        if self.conn is None:
            raise SessionError("Keine Daten geladen")
        if not self.is_dirty:
            return SaveResult(True, message="Keine Änderungen")
        self.conn.commit()

        conflict = None
        try:
            on_disk = container.read_header(self.path)
            if on_disk.revision != self.base_revision:
                conflict = (
                    f"{on_disk.saved_by} hat die Datei am {on_disk.saved_at.replace('T', ' ')} gespeichert, "
                    "während sie hier geöffnet war"
                )
        except FileNotFoundError:
            conflict = "Die Datei wurde verschoben oder gelöscht"
        if conflict is None and self.lock is not None and not self.lock.still_held():
            conflict = "Die Sperre wurde von jemand anderem übernommen"

        header = container.Header(
            revision=self.base_revision + 1,
            saved_by=self.display_name,
            kdf=self.header.kdf,
            slots=self.header.slots,
        )
        if conflict is not None:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            cpath = self.path.with_name(f"{self.path.stem}_KONFLIKT_{self.user}_{stamp}.wbv")
            container.write_container(cpath, header, self.conn.serialize(), self.keys.db_key)
            self.readonly = True
            if self.lock:
                self.lock.held = False
            return SaveResult(
                False,
                conflict_path=cpath,
                message=(
                    f"{conflict}. Ihre Änderungen wurden nicht in die Vereinsdatei geschrieben, "
                    f"sondern in die Konfliktkopie {cpath.name}. Die Sitzung ist jetzt schreibgeschützt."
                ),
            )

        container.write_container(self.path, header, self.conn.serialize(), self.keys.db_key)
        self.header = header
        self.base_revision = header.revision
        self._saved_changes = self.conn.total_changes
        self._header_dirty = False
        if self.lock:
            self.lock.heartbeat()
        return SaveResult(True, message="Gespeichert")

    def close(self, make_backup: bool = True) -> SaveResult | None:
        result = None
        try:
            if not self.readonly and self.conn is not None:
                result = self.save()
                if result.saved and make_backup:
                    backup.create_backup(self.path)
        finally:
            if self.lock:
                self.lock.release()
            if self.conn is not None:
                self.conn.close()
                self.conn = None
        return result

    # ---------------------------------------------------------------- Benutzer
    def list_users(self) -> list[container.KeySlot]:
        return list(self.header.slots)

    def add_user(self, user: str, display_name: str, role: Role, password: str) -> None:
        self.require_writable()
        if not self.role.manages_users:
            raise SessionError("Nur der Administrator kann Benutzer anlegen")
        user = user.strip()
        if not user:
            raise SessionError("Benutzername fehlt")
        if self.header.slot(user) is not None:
            raise SessionError(f"Benutzer {user} existiert bereits")
        validate_password(password)
        slot = container.make_slot(
            user, display_name, role, password, self.keys, self.header.kdf, must_change_password=True
        )
        self.header.slots.append(slot)
        self._header_dirty = True
        self.log("Benutzer angelegt", "benutzer", details=f"{user} ({role.label})")

    def remove_user(self, user: str) -> None:
        self.require_writable()
        if not self.role.manages_users:
            raise SessionError("Nur der Administrator kann Benutzer entfernen")
        slot = self.header.slot(user)
        if slot is None:
            raise SessionError("Unbekannter Benutzer")
        if slot.user.lower() == self.user.lower():
            raise SessionError("Sie können sich nicht selbst entfernen")
        admins = [s for s in self.header.slots if s.role is Role.ADMIN]
        if slot.role is Role.ADMIN and len(admins) <= 1:
            raise SessionError("Der letzte Administrator kann nicht entfernt werden")
        self.header.slots = [s for s in self.header.slots if s is not slot]
        self._header_dirty = True
        self.log("Benutzer entfernt", "benutzer", details=slot.user)

    def reset_password(self, user: str, new_password: str) -> None:
        """Administrator setzt ein neues Passwort; Benutzer muss es beim nächsten Anmelden ändern."""
        self.require_writable()
        if not self.role.manages_users:
            raise SessionError("Nur der Administrator kann Passwörter zurücksetzen")
        slot = self.header.slot(user)
        if slot is None:
            raise SessionError("Unbekannter Benutzer")
        self._replace_slot(slot, new_password, slot.role, slot.display_name, must_change=True)
        self.log("Passwort zurückgesetzt", "benutzer", details=slot.user)

    def change_role(self, user: str, role: Role, new_password: str) -> None:
        """Ändert die Rolle. Dafür wird ein neues Startpasswort gesetzt (Schlüsselplatz neu)."""
        self.require_writable()
        if not self.role.manages_users:
            raise SessionError("Nur der Administrator kann Rollen ändern")
        slot = self.header.slot(user)
        if slot is None:
            raise SessionError("Unbekannter Benutzer")
        if slot.role is Role.ADMIN and role is not Role.ADMIN:
            admins = [s for s in self.header.slots if s.role is Role.ADMIN]
            if len(admins) <= 1:
                raise SessionError("Der letzte Administrator kann nicht herabgestuft werden")
        self._replace_slot(slot, new_password, role, slot.display_name, must_change=True)
        self.log("Rolle geändert", "benutzer", details=f"{slot.user}: {role.label}")

    def change_own_password(self, old_password: str, new_password: str) -> None:
        self.require_writable()
        container.unlock_slot(self.slot, old_password, self.header.kdf)  # prüft altes Passwort
        self._replace_slot(self.slot, new_password, self.slot.role, self.slot.display_name, must_change=False)
        self.log("Eigenes Passwort geändert", "benutzer", details=self.user)

    def _replace_slot(self, slot, password, role, display_name, must_change) -> None:
        validate_password(password)
        new_slot = container.make_slot(
            slot.user, display_name, role, password, self.keys, self.header.kdf, must_change_password=must_change
        )
        self.header.slots = [new_slot if s is slot else s for s in self.header.slots]
        if slot is self.slot:
            self.slot = new_slot
        self._header_dirty = True


def validate_password(password: str) -> None:
    if len(password) < 10:
        raise SessionError("Das Passwort muss mindestens 10 Zeichen lang sein")


def hostname() -> str:
    return socket.gethostname()
