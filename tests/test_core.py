from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from waldbad.core import backup, container, crypto
from waldbad.core.lock import FileLock, lock_path, read_lock
from waldbad.core.roles import Role
from waldbad.core.session import Session, SessionError

from .conftest import ADMIN_PW, open_session


def test_file_is_encrypted(session, data_path: Path):
    session.conn.execute("INSERT INTO familie (name) VALUES ('Familie Mustermann')")
    session.save()
    raw = data_path.read_bytes()
    assert b"Mustermann" not in raw
    assert b"Testverein" not in raw


def test_reopen_with_password(session, data_path: Path):
    session.conn.execute("INSERT INTO familie (name) VALUES ('Familie Beispiel')")
    session.close(make_backup=False)
    sess = open_session(data_path, "admin", ADMIN_PW)
    assert not sess.readonly
    assert sess.conn.execute("SELECT name FROM familie").fetchone()[0] == "Familie Beispiel"
    sess.close(make_backup=False)


def test_wrong_password(session, data_path: Path):
    session.close(make_backup=False)
    with pytest.raises(container.WrongPasswordError):
        Session.login(data_path, "admin", "falsches-passwort")
    with pytest.raises(container.WrongPasswordError):
        Session.login(data_path, "niemand", ADMIN_PW)


def test_tampered_header_is_rejected(session, data_path: Path):
    session.close(make_backup=False)
    raw = bytearray(data_path.read_bytes())
    idx = raw.find(b'"saved_by"')
    raw[idx + 14] ^= 0x01
    data_path.write_bytes(bytes(raw))
    sess = Session.login(data_path, "admin", ADMIN_PW)
    with pytest.raises(container.ContainerError):
        sess.load()


def test_second_user_gets_readonly(session, data_path: Path):
    session.add_user("kasse", "Karl Kasse", Role.KASSIERER, "Kasse-Passwort-1")
    session.save()
    other = Session.login(data_path, "kasse", "Kasse-Passwort-1")
    info = other.acquire_lock(confirm_delay=0)
    assert info is not None and info.display_name == "Anna Admin"
    other.load()
    other.readonly = True
    assert other.save().saved is False
    other.close()


def test_revision_conflict_creates_copy(session, data_path: Path):
    session.add_user("vorstand", "Vera Vorstand", Role.VORSTAND, "Vorstand-Pass-1")
    session.save()
    # Simuliert: Sperre war wegen Synchronisation noch nicht sichtbar, beide arbeiten
    second = Session.login(data_path, "vorstand", "Vorstand-Pass-1")
    second.lock = None
    second.readonly = False
    second.load()
    second.conn.execute("INSERT INTO familie (name) VALUES ('Zweiter')")
    assert second.save().saved

    session.conn.execute("INSERT INTO familie (name) VALUES ('Erster')")
    result = session.save()
    assert not result.saved
    assert result.conflict_path is not None and result.conflict_path.exists()
    assert "KONFLIKT" in result.conflict_path.name
    assert session.readonly


def test_bank_key_only_for_kassierer_and_admin(session, data_path: Path):
    session.add_user("kasse", "Karl Kasse", Role.KASSIERER, "Kasse-Passwort-1")
    session.add_user("vorstand", "Vera Vorstand", Role.VORSTAND, "Vorstand-Pass-1")
    enc = session.enc("DE02120300000000202051", "iban")
    session.conn.execute("INSERT INTO person (nachname, iban_enc) VALUES ('Test', ?)", (enc,))
    session.close(make_backup=False)

    kasse = Session.login(data_path, "kasse", "Kasse-Passwort-1")
    assert kasse.keys.bank_key is not None
    kasse.load()
    stored = kasse.conn.execute("SELECT iban_enc FROM person").fetchone()[0]
    assert kasse.dec(stored, "iban") == "DE02120300000000202051"
    kasse.close()

    vorstand = Session.login(data_path, "vorstand", "Vorstand-Pass-1")
    assert vorstand.keys.bank_key is None
    vorstand.load()
    assert vorstand.dec(stored, "iban") is None
    with pytest.raises(SessionError):
        vorstand.enc("DE02120300000000202051", "iban")
    vorstand.close()


def test_user_management(session, data_path: Path):
    session.add_user("vorstand", "Vera Vorstand", Role.VORSTAND, "Vorstand-Pass-1")
    with pytest.raises(SessionError):
        session.add_user("VORSTAND", "Doppelt", Role.VORSTAND, "Vorstand-Pass-1")
    with pytest.raises(SessionError):
        session.add_user("kurz", "Kurz", Role.VORSTAND, "kurz")
    with pytest.raises(SessionError):
        session.remove_user("admin")
    session.reset_password("vorstand", "Neues-Passwort-9")
    session.change_role("vorstand", Role.KASSIERER, "Neues-Passwort-0")
    session.close(make_backup=False)
    s = Session.login(data_path, "vorstand", "Neues-Passwort-0")
    assert s.role is Role.KASSIERER
    assert s.slot.must_change_password
    assert s.keys.bank_key is not None


def test_change_own_password(session, data_path: Path):
    session.change_own_password(ADMIN_PW, "Ganz-neues-Pw-1")
    session.close(make_backup=False)
    with pytest.raises(container.WrongPasswordError):
        Session.login(data_path, "admin", ADMIN_PW)
    Session.login(data_path, "admin", "Ganz-neues-Pw-1")


def test_lock_stale(data_path: Path):
    data_path.write_bytes(b"x")
    a = FileLock(data_path, "a", "A", confirm_delay=0)
    assert a.try_acquire() is None
    b = FileLock(data_path, "b", "B", confirm_delay=0)
    info = b.try_acquire()
    assert info is not None and info.display_name == "A" and not info.is_stale
    a.release()
    assert not lock_path(data_path).exists()
    assert b.try_acquire() is None
    info = read_lock(data_path)
    info.heartbeat = datetime.now() - timedelta(hours=13)
    assert info.is_stale


def test_backups_and_pruning(session, data_path: Path):
    session.save()
    start = datetime(2025, 1, 1, 12, 0, 0)
    for i in range(45):
        backup.create_backup(data_path, now=start + timedelta(days=3 * i))
    backups = backup.list_backups(data_path)
    # 30 neueste + je eine pro älterem Monat
    assert 30 <= len(backups) <= 36
    months = {(b.created.year, b.created.month) for b in backups}
    assert (2025, 1) in months


def test_close_creates_backup(session, data_path: Path):
    session.conn.execute("INSERT INTO familie (name) VALUES ('X')")
    session.close()
    assert len(backup.list_backups(data_path)) == 1
    assert not lock_path(data_path).exists()


def test_field_crypto_roundtrip():
    key = crypto.new_key()
    stored = crypto.encrypt_field(key, "DE89370400440532013000", "iban")
    assert stored.startswith(crypto.FIELD_PREFIX)
    assert crypto.decrypt_field(key, stored, "iban") == "DE89370400440532013000"
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt_field(key, stored, "bic")
    assert crypto.encrypt_field(key, "", "iban") is None
