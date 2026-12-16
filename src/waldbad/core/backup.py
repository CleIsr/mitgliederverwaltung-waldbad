"""Automatische Sicherungen der (verschlüsselten) Vereinsdatei."""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

KEEP_LAST = 30
BACKUP_DIR_NAME = "Sicherungen"
_STAMP_RE = re.compile(r"_(\d{8}_\d{6})\.wbv$")


@dataclass
class BackupInfo:
    path: Path
    created: datetime

    @property
    def label(self) -> str:
        return self.created.strftime("%d.%m.%Y %H:%M:%S")


def backup_dir(data_path: Path) -> Path:
    return Path(data_path).parent / BACKUP_DIR_NAME


def create_backup(data_path: Path, now: datetime | None = None) -> Path:
    """Kopiert die aktuelle (verschlüsselte) Datei in den Sicherungsordner."""
    data_path = Path(data_path)
    now = now or datetime.now()
    target_dir = backup_dir(data_path)
    target_dir.mkdir(exist_ok=True)
    target = target_dir / f"{data_path.stem}_{now.strftime('%Y%m%d_%H%M%S')}.wbv"
    shutil.copy2(data_path, target)
    prune_backups(data_path)
    return target


def list_backups(data_path: Path) -> list[BackupInfo]:
    data_path = Path(data_path)
    d = backup_dir(data_path)
    if not d.exists():
        return []
    result = []
    for p in d.glob(f"{data_path.stem}_*.wbv"):
        m = _STAMP_RE.search(p.name)
        if not m:
            continue
        result.append(BackupInfo(p, datetime.strptime(m.group(1), "%Y%m%d_%H%M%S")))
    result.sort(key=lambda b: b.created, reverse=True)
    return result


def prune_backups(data_path: Path, keep_last: int = KEEP_LAST) -> list[Path]:
    """Behält die letzten ``keep_last`` Sicherungen und die jeweils neueste pro Monat."""
    backups = list_backups(data_path)
    keep: set[Path] = {b.path for b in backups[:keep_last]}
    seen_months: set[tuple[int, int]] = set()
    for b in backups:  # neueste zuerst
        key = (b.created.year, b.created.month)
        if key not in seen_months:
            seen_months.add(key)
            keep.add(b.path)
    removed = []
    for b in backups:
        if b.path not in keep:
            b.path.unlink()
            removed.append(b.path)
    return removed


def restore_backup(backup: Path, data_path: Path) -> None:
    """Stellt eine Sicherung wieder her. Die aktuelle Datei wird vorher gesichert."""
    data_path = Path(data_path)
    if data_path.exists():
        create_backup(data_path)
    shutil.copy2(backup, data_path)
