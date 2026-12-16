from __future__ import annotations

from datetime import date, datetime, time

import pytest
from lxml import etree

from waldbad.core.roles import Role
from waldbad.core.session import ReadOnlyError, Session, SessionError
from waldbad.services import arbeitseinsaetze as ae
from waldbad.services import beitraege, personen, sepa, stammdaten, util

from .conftest import open_session
from .testdaten import GLAEUBIGER_ID, TEST_IBANS, person, standard_bestand


# ------------------------------------------------------------------ util

def test_age_is_exact_to_the_day():
    birth = date(2010, 6, 15)
    assert util.age_on(birth, date(2025, 6, 14)) == 14
    assert util.age_on(birth, date(2025, 6, 15)) == 15
    assert util.age_on(date(2008, 2, 29), date(2025, 2, 28)) == 16
    assert util.age_on(date(2008, 2, 29), date(2025, 3, 1)) == 17


def test_iban_and_creditor_checks():
    for iban in TEST_IBANS:
        assert util.iban_valid(iban)
    assert util.iban_valid("DE89 3704 0044 0532 0130 00")
    assert not util.iban_valid("DE89370400440532013001")
    assert not util.iban_valid("DE8937040044053201300")
    assert util.creditor_id_valid(GLAEUBIGER_ID)
    assert not util.creditor_id_valid("DE99ZZZ09999999999")
    assert util.bic_valid("COBADEFFXXX") and util.bic_valid("COBADEFF")
    assert not util.bic_valid("COBA")


def test_money_parsing():
    assert util.str_to_cent("72,00 €") == 7200
    assert util.str_to_cent("1.234,5") == 123450
    assert util.str_to_cent("15") == 1500
    assert util.cent_to_str(123456) == "1.234,56 €"
    assert util.cent_to_decimal_str(7200) == "72.00"


def test_add_months():
    assert util.add_months(date(2025, 1, 31), 1) == date(2025, 2, 28)
    assert util.add_months(date(2025, 12, 15), 1) == date(2026, 1, 15)


def test_sepa_text():
    assert util.sepa_text("Müller & Söhne\n<GmbH>", 70) == "Müller + Söhne GmbH"


# ------------------------------------------------------------------ Personen

def test_person_validation(session):
    p = personen.Person(nachname="", vorname="Ohne")
    with pytest.raises(ValueError, match="Nachname"):
        personen.save_person(session, p)
    p = personen.Person(nachname="Test", mitgliedsart_id=1, iban="DE00123", sepa_mandat=True)
    with pytest.raises(ValueError) as exc:
        personen.save_person(session, p)
    msg = str(exc.value)
    assert "IBAN ist ungültig" in msg and "Mandatsreferenz" in msg
    p = personen.Person(
        nachname="Test", mitgliedsart_id=1, eintrittsdatum=date(2020, 1, 1), austrittsdatum=date(2019, 1, 1)
    )
    with pytest.raises(ValueError, match="Austrittsdatum"):
        personen.save_person(session, p)


def test_person_roundtrip_and_filter(session):
    ids = standard_bestand(session)
    p = personen.get_person(session, ids["max"])
    assert p.iban == TEST_IBANS[0] and p.mandatsreferenz == "WBV-00001"
    stichtag = date(2025, 7, 1)
    aktive = {z.id for z in personen.list_personen(session, "aktiv", stichtag=stichtag)}
    assert ids["max"] in aktive and ids["ausgetreten"] not in aktive and ids["firma"] not in aktive
    assert {z.id for z in personen.list_personen(session, "ausgetreten", stichtag=stichtag)} == {ids["ausgetreten"]}
    assert {z.id for z in personen.list_personen(session, "sonstige")} == {ids["firma"]}
    treffer = personen.list_personen(session, "alle", suche="beispiel")
    assert {z.id for z in treffer} == {ids["erika"], ids["kind"], ids["grosskind"]}


def test_only_one_family_head(session):
    ids = standard_bestand(session)
    p = personen.get_person(session, ids["kind"])
    p.oberhaupt = True
    personen.save_person(session, p)
    assert personen.get_person(session, ids["kind"]).oberhaupt
    assert not personen.get_person(session, ids["erika"]).oberhaupt


def test_duplicate_mandate_reference(session):
    standard_bestand(session)
    p = personen.Person(nachname="Doppelt", mitgliedsart_id=1, mandatsreferenz="WBV-00001")
    with pytest.raises(ValueError, match="bereits vergeben"):
        personen.save_person(session, p)
    assert personen.naechste_mandatsreferenz(session) == "WBV-00005"


def test_family_age_check(session):
    ids = standard_bestand(session)
    hinweise = personen.familien_pruefung(session, date(2025, 7, 1))
    assert [h.person_id for h in hinweise] == [ids["grosskind"]]
    assert hinweise[0].alter == 21
    stammdaten.set_setting(session, "familie_max_alter", "25")
    assert personen.familien_pruefung(session, date(2025, 7, 1)) == []


def test_deletion_after_one_month(session):
    ids = standard_bestand(session)
    assert [p.id for p in personen.loeschkandidaten(session, date(2025, 1, 30))] == []
    kandidaten = personen.loeschkandidaten(session, date(2025, 1, 31))
    assert [p.id for p in kandidaten] == [ids["ausgetreten"]]
    beitraege.save_beitrag(session, beitraege.Beitrag(None, ids["ausgetreten"], 2024, 3000, "bezahlt"))
    with pytest.raises(SessionError):
        personen.delete_person(session, ids["ausgetreten"])
    personen.persoenliche_daten_loeschen(session, ids["ausgetreten"])
    p = personen.get_person(session, ids["ausgetreten"])
    assert (p.nachname, p.vorname, p.mitgliedsart_id) == ("Weg", "Walter", 1)
    assert p.eintrittsdatum == date(2000, 1, 1) and p.austrittsdatum == date(2024, 12, 31)
    assert p.geburtsdatum is None and p.iban is None and p.mandatsreferenz is None and not p.sepa_mandat
    assert len(beitraege.list_beitraege(session, person_id=p.id)) == 1
    assert personen.loeschkandidaten(session, date(2026, 1, 1)) == []
    with pytest.raises(SessionError):
        personen.save_person(session, p)


def test_vorstand_cannot_touch_bank_data(session, data_path):
    ids = standard_bestand(session)
    session.add_user("vorstand", "Vera Vorstand", Role.VORSTAND, "Vorstand-Pass-1")
    session.close(make_backup=False)
    v = open_session(data_path, "vorstand", "Vorstand-Pass-1")
    p = personen.get_person(v, ids["max"])
    assert p.iban is None and not p.bank_lesbar
    p.ort = "Neustadt"
    personen.save_person(v, p)
    with pytest.raises(SessionError):
        beitraege.erzeuge_beitragsliste(v, 2025)
    with pytest.raises(SessionError):
        sepa.vorschau(v, date(2025, 3, 15))
    v.close(make_backup=False)
    a = open_session(data_path, "admin", "Admin-Passwort-123")
    p = personen.get_person(a, ids["max"])
    assert p.ort == "Neustadt" and p.iban == TEST_IBANS[0] and p.sepa_mandat
    a.close(make_backup=False)


def test_readonly_blocks_writes(session, data_path):
    session.save()
    second = Session.login(data_path, "admin", "Admin-Passwort-123")
    second.load()
    with pytest.raises(ReadOnlyError):
        personen.save_person(second, personen.Person(nachname="X", mitgliedsart_id=1))


# ------------------------------------------------------------------ Arbeitseinsätze

def test_hours_multiply_by_count(session):
    ids = standard_bestand(session)
    stunden = ae.stunden_pro_person(session, 2025)
    assert stunden[ids["ueberweiser"]] == 2.5
    assert stunden[ids["max"]] == 4 * 1 + 4  # 1 h × 4 Personen + 4 h Badfest
    nur = ae.stunden_pro_person(session, 2025, nur_freikarte=True)
    assert nur[ids["max"]] == 4
    with pytest.raises(ValueError):
        ae.save_einsatz(session, ae.Einsatz(None, ids["max"], date(2025, 1, 1), time(12), time(11)))


def test_group_entry(session):
    ids = standard_bestand(session)
    neu = ae.save_gruppeneinsatz(
        session, [ids["max"], ids["erika"], ids["max"]], date(2025, 9, 1), time(9), time(12), None, "Herbstputz"
    )
    assert len(neu) == 2
    kat = dict((k, s) for k, s, _ in ae.stunden_pro_kategorie(session, 2025))
    assert kat["(ohne Kategorie)"] == 6


# ------------------------------------------------------------------ Beiträge

def test_contribution_list(session):
    ids = standard_bestand(session)
    erg = beitraege.erzeuge_beitragsliste(session, 2025)
    zeilen = {z.beitrag.person_id: z.beitrag for z in beitraege.list_beitraege(session, 2025)}
    # Max (30 €), Erika als Oberhaupt (72 €), Ulla (30 €), Nina (Eintritt im Jahr, voller Beitrag 15 €)
    assert set(zeilen) == {ids["max"], ids["erika"], ids["ueberweiser"], ids["neu"]}
    assert zeilen[ids["erika"]].betrag_cent == 7200
    assert zeilen[ids["neu"]].betrag_cent == 1500
    assert zeilen[ids["ueberweiser"]].zahlart == "ueberweisung"
    assert erg.angelegt == 4 and not erg.hinweise
    assert beitraege.erzeuge_beitragsliste(session, 2025).angelegt == 0


def test_rate_change_is_not_retroactive(session):
    ids = standard_bestand(session)
    stammdaten.set_beitragssatz(session, 1, 2026, 3600)
    assert stammdaten.beitrag_fuer(session, 1, 2025) == 3000
    assert stammdaten.beitrag_fuer(session, 1, 2026) == 3600
    beitraege.erzeuge_beitragsliste(session, 2026)
    b = [z.beitrag for z in beitraege.list_beitraege(session, 2026) if z.beitrag.person_id == ids["max"]][0]
    assert b.betrag_cent == 3600


def test_family_without_head_is_reported(session):
    ids = standard_bestand(session)
    p = personen.get_person(session, ids["erika"])
    p.oberhaupt = False
    personen.save_person(session, p)
    erg = beitraege.erzeuge_beitragsliste(session, 2025)
    assert any("kein Oberhaupt" in h for h in erg.hinweise)


def test_status_changes(session):
    ids = standard_bestand(session)
    beitraege.erzeuge_beitragsliste(session, 2025)
    b = [z.beitrag for z in beitraege.list_beitraege(session, 2025) if z.beitrag.person_id == ids["ueberweiser"]][0]
    beitraege.set_status(session, [b.id], "bezahlt", date(2025, 3, 1))
    assert beitraege.get_beitrag(session, b.id).zahlungsdatum == date(2025, 3, 1)
    with pytest.raises(SessionError):
        beitraege.delete_beitrag(session, b.id)
    summen = beitraege.summen(session, 2025)
    assert summen["bezahlt"] == 3000 and summen["offen"] == 3000 + 7200 + 1500


# ------------------------------------------------------------------ SEPA

def test_sepa_xml(session):
    ids = standard_bestand(session)
    beitraege.erzeuge_beitragsliste(session, 2025)
    v = sepa.vorschau(session, date(2025, 3, 17), 2025, heute=date(2025, 2, 20))
    assert {p.person_id for p in v.posten} == {ids["max"], ids["erika"], ids["neu"]}
    assert v.summe_cent == 3000 + 7200 + 1500
    assert v.warnungen == []
    lauf, xml = sepa.erzeuge_lauf(session, v, jetzt=datetime(2025, 2, 20, 10, 0, 0))
    doc = etree.fromstring(xml)
    ns = {"d": sepa.NS}
    assert doc.findtext(".//d:GrpHdr/d:NbOfTxs", namespaces=ns) == "3"
    assert doc.findtext(".//d:GrpHdr/d:CtrlSum", namespaces=ns) == "117.00"
    assert doc.findtext(".//d:CdtrSchmeId/d:Id/d:PrvtId/d:Othr/d:Id", namespaces=ns) == GLAEUBIGER_ID
    assert doc.findtext(".//d:SeqTp", namespaces=ns) == "RCUR"
    assert doc.findtext(".//d:ReqdColltnDt", namespaces=ns) == "2025-03-17"
    zwecke = doc.xpath("//d:Ustrd/text()", namespaces=ns)
    assert "Mitgliedsbeitrag 2025 Max Mustermann" in zwecke
    # Beiträge sind danach bezahlt und erscheinen nicht erneut
    assert sepa.vorschau(session, date(2025, 3, 17), 2025, heute=date(2025, 2, 20)).posten == []
    assert lauf.anzahl == 3 and sepa.lauf_xml(session, lauf.id) == xml
    sepa.ruecklastschrift(session, v.posten[0].beitrag_id)
    assert beitraege.get_beitrag(session, v.posten[0].beitrag_id).status == "zurueckgebucht"


def test_sepa_warnings_and_validation(session):
    standard_bestand(session)
    v = sepa.vorschau(session, date(2025, 3, 1), heute=date(2025, 2, 25))
    assert any("14 Kalendertage" in w for w in v.warnungen)
    with pytest.raises(ValueError):
        sepa.validate_xml(b"<Document xmlns='urn:iso:std:iso:20022:tech:xsd:pain.008.001.08'/>")


def test_target_holidays():
    assert util.ostersonntag(2025) == date(2025, 4, 20)
    assert util.ostersonntag(2027) == date(2027, 3, 28)
    assert not util.target_bankarbeitstag(date(2025, 4, 18))  # Karfreitag
    assert not util.target_bankarbeitstag(date(2025, 4, 21))  # Ostermontag
    assert not util.target_bankarbeitstag(date(2027, 1, 1))
    assert not util.target_bankarbeitstag(date(2025, 3, 15))  # Samstag
    assert util.target_bankarbeitstag(date(2025, 3, 17))


def test_sepa_warns_on_bank_holiday(session):
    standard_bestand(session)
    v = sepa.vorschau(session, date(2027, 1, 1), heute=date(2026, 12, 1))
    assert any("kein Bankarbeitstag" in w for w in v.warnungen)
