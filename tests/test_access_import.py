"""Tests für die Übernahme aus Access.

Grundlage ist ausschließlich tests/fixtures/testvorlage.accdb. Diese Datei
wird von tools/ErzeugeTestAccess.java erzeugt, hat denselben Aufbau wie die
Vereinsdatenbank und enthält nur erfundene Daten.
"""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import pytest
from openpyxl import Workbook

from waldbad.core.roles import Role
from waldbad.core.session import SessionError
from waldbad.services import access_import as ai
from waldbad.services import arbeitseinsaetze, beitraege, personen, stammdaten

from .conftest import open_session

FIXTURE = Path(__file__).parent / "fixtures" / "testvorlage.accdb"
HEUTE = date(2026, 12, 16)

pytestmark = pytest.mark.skipif(shutil.which("mdb-json") is None, reason="mdbtools nicht installiert")


@pytest.fixture(scope="module")
def daten():
    return ai.lese_quelle(FIXTURE)


def _by_name(sess):
    return {(z.nachname or z.name): z for z in personen.list_personen(sess, "alle")}


def test_read_all_tables(daten):
    assert {t: len(r) for t, r in daten.items()} == {
        "tbl_Personen": 6,
        "tbl_Erfassung_Arbeitseinsatz": 3,
        "tbl_Kategorie": 4,
        "tbl_Mitgliedschaft": 4,
        "tbl_Anrede": 3,
        "tbl_Geschlecht": 3,
    }


def test_preview_reports_problems(daten):
    a = ai.analysiere(daten, heute=HEUTE)
    assert (a.personen, a.mitglieder, a.sonstige, a.einsaetze) == (6, 5, 1, 3)
    assert [(f.name, f.oberhaupt, len(f.mitglieder)) for f in a.familien] == [
        ("Familie Beispiel", "Beispiel, Erika", 2)
    ]
    text = "\n".join(a.hinweise)
    assert "Kaputt, Karla: E-Mail privat „keine-mail“ ist ungültig" in text
    assert "Kaputt, Karla: IBAN ist ungültig" in text
    assert "Kaputt, Karla: SEPA-Mandat erteilt, aber kein Mandatsdatum" in text
    assert a.loeschkandidaten == 1  # Walter, ausgetreten Ende 2024
    assert "Mustermann" not in text


def test_preview_special_cases():
    daten = {
        "tbl_Personen": [
            {"ID": 1, "Nachname": "Alt", "Vorname": "Otto", "Ausgetreten": 1, "Vereinsmitglied ja/nein": 1,
             "Mitgliedsart": 1, "Zuordnung Familie": "Alt", "Mitgliedschaftoberhaupt": 1},
            {"ID": 2, "Nachname": "Alt", "Vorname": "Olga", "Vereinsmitglied ja/nein": 1, "Mitgliedsart": 1,
             "Zuordnung Familie": "alt ", "Mitgliedschaftoberhaupt": 1, "Mandatsreferenz": "M-1"},
            {"ID": 3, "Nachname": "Neu", "Vorname": "Nils", "Vereinsmitglied ja/nein": 1, "Mandatsreferenz": "M-1"},
        ],
        "tbl_Erfassung_Arbeitseinsatz": [
            {"ID_Mitglied": 1, "Datum": "2025-05-01", "Beginn": "1899-12-30 12:00:00", "Ende": "1899-12-30 10:00:00"},
            {"ID_Mitglied": 99, "Datum": "2025-05-01", "Beginn": "10:00", "Ende": "12:00"},
        ],
    }
    a = ai.analysiere(daten, heute=HEUTE)
    text = "\n".join(a.hinweise)
    assert "Alt, Otto: als ausgetreten markiert, aber ohne Austrittsdatum" in text
    assert "Familie Alt: mehrere Oberhäupter" in text
    assert "Neu, Nils: Mandatsreferenz M-1 ist auch bei Alt, Olga eingetragen" in text
    assert "Neu, Nils: Vereinsmitglied ohne Mitgliedsart" in text
    assert a.einsaetze == 0 and a.einsaetze_uebersprungen == 2
    assert len(a.familien) == 1


def test_import_into_new_file(session, data_path, daten):
    erg = ai.uebernehmen(session, daten, heute=HEUTE, beitraege_anlegen=True)
    assert (erg.personen, erg.einsaetze, erg.familien) == (6, 3, 1)
    session.save()
    session.close(make_backup=False)

    s = open_session(data_path, "admin", "Admin-Passwort-123")
    p = _by_name(s)
    maxi = personen.get_person(s, p["Mustermann"].id)
    assert maxi.iban == "DE89370400440532013000"
    assert maxi.bic == "COBADEFFXXX" and maxi.mandatsreferenz == "M-0001"
    assert maxi.geburtsdatum == date(1980, 5, 17) and maxi.whatsapp
    assert maxi.bemerkung == "Kassenprüfer"
    karla = personen.get_person(s, p["Kaputt"].id)
    assert karla.iban == "DE001234"  # ungültig, aber übernommen zum Korrigieren
    assert karla.email_privat == "keine-mail"
    walter = personen.get_person(s, p["Weg"].id)
    assert walter.austrittsdatum == date(2024, 12, 31)
    sponsor = personen.get_person(s, p["Bäckerei Sonnenschein"].id)
    assert not sponsor.ist_mitglied and sponsor.email_geschaeftlich == "info@baeckerei.example"

    erika = personen.get_person(s, p["Beispiel"].id)
    familie = [f for f in personen.familien(s) if f.name == "Familie Beispiel"]
    assert len(familie) == 1

    arten = {m.bezeichnung: m for m in stammdaten.mitgliedsarten(s)}
    assert stammdaten.beitrag_fuer(s, arten["Familienmitgliedschaft"].id, 2026) == 7200
    assert arten["Familienmitgliedschaft"].ist_familie
    assert erika.mitgliedsart_id == arten["Familienmitgliedschaft"].id

    kats = {k.bezeichnung: k for k in stammdaten.kategorien(s)}
    assert not kats["Veranstaltung Badfest"].aktiv
    assert not kats["Veranstaltung Sonstige"].zaehlt_freikarte

    einsaetze = [z.einsatz for z in arbeitseinsaetze.list_einsaetze(s)]
    assert sorted(e.anzahl for e in einsaetze) == [1, 1, 4]
    assert sum(e.stunden for e in einsaetze) == pytest.approx(1.5 * 4 + 3 + 4)

    # Beiträge 2026: Max, Erika (Familie), Karla; Walter ist ausgetreten, Paul gehört zur Familie
    assert {z.name for z in beitraege.list_beitraege(s, 2026)} == {
        "Mustermann, Max", "Beispiel, Erika", "Kaputt, Karla"
    }
    assert any("Daten aus Access übernommen" in r["aktion"] for r in s.conn.execute("SELECT aktion FROM protokoll"))
    s.close(make_backup=False)


def test_import_only_into_empty_file(session, daten):
    ai.uebernehmen(session, daten, heute=HEUTE)
    with pytest.raises(SessionError, match="leere"):
        ai.uebernehmen(session, daten, heute=HEUTE)


def test_import_needs_admin(session, data_path, daten):
    session.add_user("kasse", "Karl Kasse", Role.KASSIERER, "Kassierer-Pass-1")
    session.save()
    session.close(make_backup=False)
    k = open_session(data_path, "kasse", "Kassierer-Pass-1")
    with pytest.raises(SessionError, match="Administrator"):
        ai.uebernehmen(k, daten, heute=HEUTE)
    k.close(make_backup=False)


def test_excel_export_folder(tmp_path, daten, session):
    for tabelle, zeilen in daten.items():
        wb = Workbook()
        ws = wb.active
        kopf = list(dict.fromkeys(k for z in zeilen for k in z))
        ws.append(kopf)
        for z in zeilen:
            ws.append([z.get(k) for k in kopf])
        wb.save(tmp_path / f"{tabelle}.xlsx")
    excel = ai.lese_quelle(tmp_path)
    assert ai.analysiere(excel, heute=HEUTE).zusammenfassung() == ai.analysiere(daten, heute=HEUTE).zusammenfassung()
    assert ai.uebernehmen(session, excel, heute=HEUTE).personen == 6


def test_wrong_source(tmp_path):
    with pytest.raises(ai.QuelleFehler):
        ai.lese_quelle(tmp_path / "x.txt")
    with pytest.raises(ai.QuelleFehler, match="tbl_Personen"):
        ai.lese_quelle(tmp_path)
