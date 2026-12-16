from __future__ import annotations

from datetime import date
from email.message import EmailMessage

import pytest
from openpyxl import load_workbook

from waldbad.services import beitraege, berichte, export, pdf, sepa, stammdaten, vorab

from .testdaten import standard_bestand


def test_all_reports_render(session, tmp_path):
    standard_bestand(session)
    beitraege.erzeuge_beitragsliste(session, 2025)
    for info in berichte.KATALOG:
        b = berichte.erzeuge(session, info.key, stichtag=date(2025, 7, 1), jahr=2025)
        assert b.titel
        out = pdf.bericht_pdf(b, tmp_path / f"{info.key}.pdf", "Testverein")
        assert out.read_bytes()[:4] == b"%PDF"
        x = export.bericht_xlsx(b, tmp_path / f"{info.key}.xlsx")
        ws = load_workbook(x).active
        assert ws.max_row == b.anzahl + 1


def test_freikarten_rules(session):
    ids = standard_bestand(session)
    fk = {f.person_id: f for f in berichte.freikarten(session, date(2025, 7, 1))}
    # Paul (11) und Nina (8) sind Kinder, Otto (85) Senior, Max hat 4 h in zählenden
    # Kategorien, Ulla nur 2,5 h -> keine Freikarte
    assert set(fk) == {ids["kind"], ids["neu"], ids["ehren"], ids["max"]}
    assert fk[ids["max"]].stunden == 4
    stammdaten.set_setting(session, "freikarte_min_stunden", "2")
    assert ids["ueberweiser"] in {f.person_id for f in berichte.freikarten(session, date(2025, 7, 1))}


def test_age_groups_and_birthdays(session):
    standard_bestand(session)
    b = berichte.erzeuge(session, "altersgruppen", stichtag=date(2025, 7, 1))
    titel = [g.titel for g in b.gruppen]
    assert titel == ["0 bis 20 Jahre (2)", "21 bis 60 Jahre (4)", "ab 61 Jahre (1)"]
    g = berichte.erzeuge(session, "geburtstage", jahr=2025)
    assert g.anzahl == 7  # Walter ist zum 31.12.2024 ausgetreten
    naechste = berichte.naechste_geburtstage(session, date(2025, 5, 10), 30)
    assert [n for _, n, _ in naechste] == ["Mustermann, Max"]


def test_bank_reports_need_permission(session, data_path):
    from waldbad.core.roles import Role
    from waldbad.core.session import SessionError

    from .conftest import open_session

    standard_bestand(session)
    session.add_user("vorstand", "Vera Vorstand", Role.VORSTAND, "Vorstand-Pass-1")
    session.close(make_backup=False)
    v = open_session(data_path, "vorstand", "Vorstand-Pass-1")
    with pytest.raises(SessionError):
        berichte.erzeuge(v, "mandate")
    with pytest.raises(SessionError):
        berichte.erzeuge(v, "beitraege")
    berichte.erzeuge(v, "aktive")
    v.close(make_backup=False)


def test_serienbrief_and_abfragebogen(session, tmp_path):
    ids = standard_bestand(session)
    alle = list(ids.values())
    p = export.serienbrief_xlsx(session, alle, tmp_path / "s.xlsx", nur_oberhaupt=True)
    ws = load_workbook(p).active
    namen = [r[2].value for r in ws.iter_rows(min_row=2)]
    assert "Erika" in namen and "Paul" not in namen
    daten = berichte.abfragebogen_daten(session, [ids["max"]])
    felder = dict(daten[0][1])
    assert felder["IBAN (gekürzt)"].startswith("DE89") and "0532" not in felder["IBAN (gekürzt)"]
    assert pdf.abfragebogen_pdf(daten, tmp_path / "a.pdf", "Testverein").exists()


class FakeSMTP:
    def __init__(self):
        self.sent: list[EmailMessage] = []
        self.logged_in = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def login(self, user, pw):
        self.logged_in = (user, pw)

    def send_message(self, msg):
        self.sent.append(msg)


def test_vorabankuendigung(session, tmp_path):
    ids = standard_bestand(session)
    v = stammdaten.get_verein(session)
    v.smtp_host, v.smtp_absender, v.smtp_user, v.smtp_pass = "smtp.example.org", "kasse@example.org", "kasse", "geheim"
    stammdaten.save_verein(session, v)
    beitraege.erzeuge_beitragsliste(session, 2025)
    vs = sepa.vorschau(session, date(2025, 3, 15), 2025, heute=date(2025, 2, 20))
    fake = FakeSMTP()
    erg = vorab.emails_senden(session, vs, smtp_factory=lambda: fake)
    assert erg.gesendet == ["Max Mustermann"]
    assert set(erg.ohne_email) == {"Erika Beispiel", "Nina Neu"}
    body = fake.sent[0].get_content()
    assert "30,00 €" in body and "15.03.2025" in body and "WBV-00001" in body
    assert "DE98ZZZ09999999999" in body and "0532" not in body
    assert fake.logged_in == ("kasse", "geheim")
    out = vorab.briefe_pdf(session, vs, tmp_path / "briefe.pdf")
    assert out.read_bytes()[:4] == b"%PDF"
    assert vorab.briefanrede(vs.posten[0]) == "Sehr geehrte Familie Beispiel,"
