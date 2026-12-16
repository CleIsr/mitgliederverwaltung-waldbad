"""Oberflächentests ohne Bildschirm (Qt "offscreen"). Meldungsfenster werden abgefangen."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from datetime import date

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from waldbad.app import create_app  # noqa: E402
from waldbad.services import arbeitseinsaetze as ae  # noqa: E402
from waldbad.services import beitraege, personen, sepa  # noqa: E402
from waldbad.ui import import_dialog, main_window, pages_kasse, pages_personen, pages_verwaltung, widgets  # noqa: E402

from .testdaten import standard_bestand  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return create_app([])


@pytest.fixture
def meldungen(monkeypatch):
    log: list[str] = []
    for mod in (widgets, main_window, pages_kasse, pages_personen, pages_verwaltung, import_dialog):
        for name in ("info", "warn", "fehler"):
            if hasattr(mod, name):
                monkeypatch.setattr(mod, name, lambda _p, text, *a, _n=name, **k: log.append(f"{_n}: {text}"))
        if hasattr(mod, "frage"):
            monkeypatch.setattr(mod, "frage", lambda *a, **k: True)
    return log


def test_all_pages_load(app, session, meldungen):
    standard_bestand(session)
    win = main_window.MainWindow(session)
    for i in range(len(win.pages)):
        win.nav.setCurrentRow(i)
        app.processEvents()
    assert not [m for m in meldungen if m.startswith("fehler")]
    assert [p.titel for p in win.pages][:4] == ["Übersicht", "Personen", "Familien", "Arbeitseinsätze"]
    win._closing = True


def test_person_dialog_saves(app, session, meldungen):
    from waldbad.ui.person_dialog import PersonDialog

    standard_bestand(session)
    dlg = PersonDialog(session, None)
    dlg.nachname.setText("Neumann")
    dlg.vorname.setText("Nora")
    dlg.geburtsdatum.setText("02.03.1999")
    dlg.mitgliedsart.set_current_id(1)
    dlg.eintritt.setText("01.04.2025")
    dlg.iban.setText("DE02 3002 0900 0106 5310 65")
    dlg.mandat.setChecked(True)
    dlg._ref_vergeben()
    dlg._save()
    assert not [m for m in meldungen if m.startswith("warn")], meldungen
    p = [z for z in personen.list_personen(session, "alle", suche="Neumann")][0]
    gespeichert = personen.get_person(session, p.id)
    assert gespeichert.iban == "DE02300209000106531065"
    assert gespeichert.mandatsreferenz == "WBV-00005"
    assert gespeichert.sepa_mandat_datum == date.today()


def test_person_dialog_shows_validation(app, session, meldungen):
    from waldbad.ui.person_dialog import PersonDialog

    dlg = PersonDialog(session, None)
    dlg.vorname.setText("Ohne Nachname")
    dlg._save()
    assert any("Nachname" in m for m in meldungen)


def test_group_entry_dialog(app, session, meldungen):
    ids = standard_bestand(session)
    dlg = pages_kasse.EinsatzDialog(session, None, gruppe=True)
    for i in range(dlg.helfer.count()):
        it = dlg.helfer.item(i)
        if it.data(256) in (ids["max"], ids["erika"]):
            it.setCheckState(widgets.Qt.CheckState.Checked)
    dlg.datum.setText("01.09.2025")
    dlg._save()
    assert not meldungen, meldungen
    assert len(ae.list_einsaetze(session, 2025)) == 5


def test_beitraege_and_sepa_pages(app, session, meldungen):
    standard_bestand(session)
    page = pages_kasse.BeitraegePage(session)
    page.jahr.setValue(2025)
    page._erzeugen()
    assert any("4 Beiträge neu angelegt" in m for m in meldungen)
    assert page.table.model_.rowCount() == 4

    sp = pages_kasse.SepaPage(session)
    sp.refresh()
    sp.faellig.setText("17.03.2025")
    sp.jahr.setCurrentIndex(sp.jahr.findData(2025))
    sp._vorschau_zeigen()
    assert sp.table.model_.rowCount() == 3
    assert sp.b_xml.isEnabled()
    assert isinstance(sp._vorschau, sepa.Vorschau)


def test_readonly_session_disables_buttons(app, session, data_path, meldungen):
    from .conftest import open_session

    session.close(make_backup=False)
    first = open_session(data_path, "admin", "Admin-Passwort-123")
    second = open_session(data_path, "admin", "Admin-Passwort-123")
    assert second.readonly
    page = pages_personen.PersonenPage(second)
    assert not page.btn_neu.isEnabled()
    second.close()
    first.close(make_backup=False)


def test_beitragsstatus_buttons(app, session, meldungen, monkeypatch):
    ids = standard_bestand(session)
    beitraege.erzeuge_beitragsliste(session, 2025)
    page = pages_kasse.BeitraegePage(session)
    page.jahr.setValue(2025)
    page.refresh()
    page.table.selectRow(0)
    page._status("erlassen")
    assert beitraege.summen(session, 2025)["erlassen"] > 0


@pytest.mark.skipif(shutil.which("mdb-json") is None, reason="mdbtools nicht installiert")
def test_access_import_dialog(app, session, meldungen):
    """Nur mit der erfundenen Access-Testdatei."""
    fixture = Path(__file__).parent / "fixtures" / "testvorlage.accdb"
    dlg = import_dialog.ImportDialog(session)
    dlg.lade(fixture)
    text = dlg.vorschau.toPlainText()
    assert text.startswith("Gefunden: 6 Personen") and "Familie Beispiel" in text and "Kaputt, Karla" in text
    assert dlg.b_ok.isEnabled()
    dlg._uebernehmen()
    assert dlg.ergebnis.personen == 6
    assert len(personen.list_personen(session, "alle")) == 6
    import_dialog.starte_import(session, None)
    assert any("nur in eine neue" in m for m in meldungen)


def test_access_import_dialog_bad_source(app, session, tmp_path, meldungen):
    dlg = import_dialog.ImportDialog(session)
    dlg.lade(tmp_path)
    assert "tbl_Personen" in dlg.vorschau.toPlainText() and not dlg.b_ok.isEnabled()


def test_selbsttest(app):
    from waldbad import selbsttest

    assert selbsttest.run() == 0
