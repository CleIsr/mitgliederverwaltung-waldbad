"""Gemeinsame Test-Hilfen. Alle Testdaten sind frei erfunden."""

from __future__ import annotations

from pathlib import Path

import pytest

from waldbad.core import crypto
from waldbad.core.session import Session

FAST_KDF = crypto.KdfParams(n=2**10, r=8, p=1)
ADMIN_PW = "Admin-Passwort-123"


@pytest.fixture
def data_path(tmp_path: Path) -> Path:
    return tmp_path / "verein.wbv"


@pytest.fixture
def session(data_path: Path):
    sess = Session.create(
        data_path,
        "admin",
        "Anna Admin",
        ADMIN_PW,
        verein_name="Testverein Waldbad e. V.",
        kdf=FAST_KDF,
        lock_confirm_delay=0,
    )
    yield sess
    if sess.conn is not None:
        sess.close(make_backup=False)


def open_session(path: Path, user: str, password: str) -> Session:
    sess = Session.login(path, user, password)
    other = sess.acquire_lock(confirm_delay=0)
    sess.load()
    if other is not None:
        sess.readonly = True
    return sess
