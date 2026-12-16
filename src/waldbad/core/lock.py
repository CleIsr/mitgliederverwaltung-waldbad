"""Sperrdatei, damit immer nur eine Person die Vereinsdatei bearbeitet.

Die Sperre liegt als kleine JSON-Datei neben der Vereinsdatei
(``<datei>.lock``). Sie enthält keine personenbezogenen Mitgliederdaten,
nur den Anzeigenamen des Bearbeiters, den PC-Namen und Zeitstempel.

Weil Cloud-Ordner wie OneDrive Dateien erst nach einigen Sekunden
abgleichen, ist die Sperre nur die erste Schutzstufe. Die zweite ist die
Revisionsprüfung beim Speichern (siehe ``session.py``).
"""

from __future__ import annotations

import json
import os
import socket
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

STALE_AFTER = timedelta(hours=12)


@dataclass
class LockInfo:
    user: str
    display_name: str
    host: str
    since: datetime
    heartbeat: datetime
    token: str

    @property
    def is_stale(self) -> bool:
        return datetime.now() - self.heartbeat > STALE_AFTER

    def describe(self) -> str:
        return (
            f"{self.display_name} (PC {self.host}) seit "
            f"{self.since.strftime('%d.%m.%Y %H:%M')} Uhr"
        )


def lock_path(data_path: Path) -> Path:
    data_path = Path(data_path)
    return data_path.with_name(data_path.name + ".lock")


def read_lock(data_path: Path) -> LockInfo | None:
    p = lock_path(data_path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return LockInfo(
            user=data["user"],
            display_name=data.get("display_name", data["user"]),
            host=data.get("host", "?"),
            since=datetime.fromisoformat(data["since"]),
            heartbeat=datetime.fromisoformat(data.get("heartbeat", data["since"])),
            token=data["token"],
        )
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError):
        # Unlesbare Sperre (z. B. halb synchronisiert): als "gesperrt von unbekannt" werten
        now = datetime.now()
        return LockInfo("?", "unbekannt", "?", now, now, "")


class FileLock:
    """Hält die Sperre für eine Vereinsdatei."""

    def __init__(self, data_path: Path, user: str, display_name: str, confirm_delay: float = 1.5):
        self.data_path = Path(data_path)
        self.user = user
        self.display_name = display_name
        self.host = socket.gethostname()
        self.token = uuid.uuid4().hex
        self.since = datetime.now()
        self.confirm_delay = confirm_delay
        self.held = False

    def _write(self) -> None:
        data = {
            "user": self.user,
            "display_name": self.display_name,
            "host": self.host,
            "since": self.since.isoformat(timespec="seconds"),
            "heartbeat": datetime.now().isoformat(timespec="seconds"),
            "token": self.token,
        }
        p = lock_path(self.data_path)
        tmp = p.with_name(p.name + f".{self.token[:8]}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)

    def try_acquire(self, force: bool = False) -> LockInfo | None:
        """Versucht die Sperre zu setzen.

        Gibt ``None`` zurück, wenn die Sperre gehalten wird, sonst die
        Sperrinformation des anderen Bearbeiters.
        """
        other = read_lock(self.data_path)
        if other is not None and other.token != self.token and not force:
            return other
        self._write()
        if self.confirm_delay:
            time.sleep(self.confirm_delay)
        current = read_lock(self.data_path)
        if current is None or current.token != self.token:
            return current or other
        self.held = True
        return None

    def heartbeat(self) -> None:
        if self.held:
            current = read_lock(self.data_path)
            if current is not None and current.token != self.token:
                # Jemand hat die Sperre übernommen (z. B. Administrator nach 12 h)
                self.held = False
                return
            self._write()

    def still_held(self) -> bool:
        current = read_lock(self.data_path)
        return current is not None and current.token == self.token

    def release(self) -> None:
        if not self.held:
            return
        current = read_lock(self.data_path)
        if current is not None and current.token == self.token:
            try:
                lock_path(self.data_path).unlink()
            except FileNotFoundError:
                pass
        self.held = False


def break_lock(data_path: Path) -> None:
    try:
        lock_path(data_path).unlink()
    except FileNotFoundError:
        pass
