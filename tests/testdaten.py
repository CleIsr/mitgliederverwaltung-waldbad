"""Erfundene Testdaten. Namen, Adressen und Bankverbindungen sind fiktiv;
die IBANs sind öffentlich bekannte Beispiel-IBANs mit gültiger Prüfziffer."""

from __future__ import annotations

from datetime import date, time

from waldbad.services import arbeitseinsaetze as ae
from waldbad.services import personen, stammdaten

TEST_IBANS = [
    "DE89370400440532013000",
    "DE02120300000000202051",
    "DE02500105170137075030",
    "DE02100500000054540402",
    "DE02300209000106531065",
]
GLAEUBIGER_ID = "DE98ZZZ09999999999"


def fuelle_verein(sess) -> None:
    v = stammdaten.get_verein(sess)
    v.name = "Testverein Waldbad e. V."
    v.kontoinhaber = "Testverein Waldbad e. V."
    v.anschrift = "Am Waldbad 1"
    v.plz = "12345"
    v.ort = "Musterstadt"
    v.glaeubiger_id = GLAEUBIGER_ID
    v.iban = "DE02100500000054540402"
    v.bic = "BELADEBEXXX"
    stammdaten.save_verein(sess, v)


def person(sess, nachname, vorname, art=1, **kw) -> int:
    p = personen.Person(nachname=nachname, vorname=vorname, mitgliedsart_id=art, **kw)
    return personen.save_person(sess, p)


def standard_bestand(sess) -> dict[str, int]:
    """Ein kleiner fiktiver Bestand für Tests."""
    fuelle_verein(sess)
    fam = personen.save_familie(sess, personen.Familie(None, "Familie Beispiel"))
    ids = {}
    ids["max"] = person(
        sess, "Mustermann", "Max", 1, geburtsdatum=date(1980, 5, 17), eintrittsdatum=date(2010, 4, 1),
        email_privat="max@example.org", iban=TEST_IBANS[0], mandatsreferenz="WBV-00001",
        sepa_mandat=True, sepa_mandat_datum=date(2015, 3, 1), anrede_id=1, anschrift="Hauptstraße 1",
        plz="12345", ort="Musterstadt",
    )
    ids["erika"] = person(
        sess, "Beispiel", "Erika", 2, geburtsdatum=date(1975, 8, 3), eintrittsdatum=date(2012, 1, 1),
        familie_id=fam, oberhaupt=True, iban=TEST_IBANS[1], mandatsreferenz="WBV-00002",
        sepa_mandat=True, sepa_mandat_datum=date(2016, 6, 1), anrede_id=3,
    )
    ids["kind"] = person(
        sess, "Beispiel", "Paul", 2, geburtsdatum=date(2014, 2, 20), eintrittsdatum=date(2014, 3, 1),
        familie_id=fam,
    )
    ids["grosskind"] = person(
        sess, "Beispiel", "Lena", 2, geburtsdatum=date(2003, 12, 24), eintrittsdatum=date(2005, 1, 1),
        familie_id=fam,
    )
    ids["ehren"] = person(sess, "Ehrenwert", "Otto", 3, geburtsdatum=date(1940, 1, 1), eintrittsdatum=date(1970, 1, 1))
    ids["ueberweiser"] = person(
        sess, "Zahler", "Ulla", 1, geburtsdatum=date(1990, 1, 1), eintrittsdatum=date(2020, 1, 1)
    )
    ids["ausgetreten"] = person(
        sess, "Weg", "Walter", 1, geburtsdatum=date(1960, 1, 1), eintrittsdatum=date(2000, 1, 1),
        austrittsdatum=date(2024, 12, 31), iban=TEST_IBANS[2], mandatsreferenz="WBV-00003",
        sepa_mandat=True, sepa_mandat_datum=date(2010, 1, 1),
    )
    ids["neu"] = person(
        sess, "Neu", "Nina", 4, geburtsdatum=date(2016, 7, 7), eintrittsdatum=date(2025, 6, 15),
        iban=TEST_IBANS[3], mandatsreferenz="WBV-00004", sepa_mandat=True, sepa_mandat_datum=date(2025, 6, 15),
    )
    ids["firma"] = personen.save_person(
        sess, personen.Person(organisation="Bäckerei Sonnenschein", ist_mitglied=False, ort="Musterstadt")
    )
    kat = {k.bezeichnung: k.id for k in stammdaten.kategorien(sess)}
    ae.save_einsatz(sess, ae.Einsatz(None, ids["ueberweiser"], date(2025, 4, 12), time(9), time(11, 30),
                                     kat["Grundstückpflege"], "Laub harken"))
    ae.save_einsatz(sess, ae.Einsatz(None, ids["max"], date(2025, 5, 3), time(10), time(11),
                                     kat["Saisonvorbereitung"], "Becken reinigen", anzahl=4))
    ae.save_einsatz(sess, ae.Einsatz(None, ids["max"], date(2025, 7, 1), time(14), time(18),
                                     kat["Veranstaltung Badfest"], "Kuchenstand"))
    return ids
