"""Berichte als neutrale Tabellenstruktur.

Jeder Bericht liefert ein ``Bericht``-Objekt, das sowohl als PDF
(``pdf.py``) als auch als Excel-Datei (``export.py``) ausgegeben werden kann.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta

from ..core.session import Session, SessionError
from . import arbeitseinsaetze as ae
from . import beitraege, personen, stammdaten, util


@dataclass
class Spalte:
    titel: str
    breite: float = 1.0  # relative Breite
    rechts: bool = False


@dataclass
class Gruppe:
    titel: str
    zeilen: list[list[str]]


@dataclass
class Bericht:
    titel: str
    untertitel: str
    spalten: list[Spalte]
    gruppen: list[Gruppe] = field(default_factory=list)
    fusszeile: str = ""
    querformat: bool = False

    @property
    def zeilen(self) -> list[list[str]]:
        return [z for g in self.gruppen for z in g.zeilen]

    @property
    def anzahl(self) -> int:
        return sum(len(g.zeilen) for g in self.gruppen)


@dataclass
class BerichtInfo:
    key: str
    titel: str
    parameter: str  # "stichtag" | "jahr" | "keine"
    nur_bank: bool = False
    nur_kasse: bool = False


KATALOG: list[BerichtInfo] = [
    BerichtInfo("aktive", "Aktive Mitglieder", "stichtag"),
    BerichtInfo("aktive_art", "Aktive Mitglieder nach Mitgliedsart", "stichtag"),
    BerichtInfo("jhv", "Mitgliederliste Jahreshauptversammlung", "stichtag"),
    BerichtInfo("dauer", "Dauer der Mitgliedschaft", "stichtag"),
    BerichtInfo("geburtstage", "Geburtstage", "jahr"),
    BerichtInfo("altersgruppen", "Mitglieder nach Altersgruppen", "stichtag"),
    BerichtInfo("telefon", "Telefon und E-Mail", "stichtag"),
    BerichtInfo("emails", "E-Mail-Adressen", "stichtag"),
    BerichtInfo("beitraege", "Mitgliedsbeiträge", "jahr", nur_kasse=True),
    BerichtInfo("offene_beitraege", "Offene Beiträge", "keine", nur_kasse=True),
    BerichtInfo("mandate", "SEPA-Mandate", "stichtag", nur_bank=True),
    BerichtInfo("eintrittskarten", "Eintrittskarten (Freikarten)", "stichtag"),
    BerichtInfo("einsaetze_mitglied", "Arbeitseinsätze je Mitglied", "jahr"),
    BerichtInfo("einsaetze_kategorie", "Arbeitseinsätze je Kategorie", "jahr"),
    BerichtInfo("einsaetze_liste", "Arbeitseinsätze (Einzelnachweis)", "jahr"),
    BerichtInfo("ein_austritte", "Eintritte und Austritte je Jahr", "keine"),
    BerichtInfo("familien", "Prüfliste Familienmitgliedschaften", "stichtag"),
]


def erzeuge(sess: Session, key: str, stichtag: date | None = None, jahr: int | None = None) -> Bericht:
    info = next(i for i in KATALOG if i.key == key)
    if info.nur_bank and sess.keys.bank_key is None:
        raise SessionError("Dieser Bericht enthält Bankdaten und ist nur für Kassierer und Administrator")
    if info.nur_kasse and not sess.role.manages_contributions:
        raise SessionError("Dieser Bericht ist nur für Kassierer und Administrator")
    stichtag = stichtag or date.today()
    jahr = jahr or stichtag.year
    func = globals()[f"_b_{key}"]
    if info.parameter == "stichtag":
        return func(sess, stichtag)
    if info.parameter == "jahr":
        return func(sess, jahr)
    return func(sess)


def _stand(stichtag: date) -> str:
    return f"Stand: {util.de(stichtag)}"


def _aktive(sess: Session, stichtag: date) -> list[personen.Person]:
    return [personen.get_person(sess, z.id) for z in personen.list_personen(sess, "aktiv", stichtag=stichtag)]


def _arten(sess: Session) -> dict[int, str]:
    return {m.id: m.bezeichnung for m in stammdaten.mitgliedsarten(sess)}


def _b_aktive(sess: Session, stichtag: date) -> Bericht:
    arten = _arten(sess)
    zeilen = [
        [p.nachname, p.vorname, f"{p.plz} {p.ort}".strip(), util.de(p.geburtsdatum), util.de(p.eintrittsdatum),
         arten.get(p.mitgliedsart_id, "")]
        for p in _aktive(sess, stichtag)
    ]
    return Bericht(
        "Aktive Mitglieder", _stand(stichtag),
        [Spalte("Nachname", 1.2), Spalte("Vorname"), Spalte("Ort", 1.2), Spalte("Geburtsdatum", 0.8),
         Spalte("Eintritt", 0.8), Spalte("Mitgliedsart", 1.6)],
        [Gruppe("", zeilen)], f"{len(zeilen)} aktive Mitglieder", querformat=True,
    )


def _b_aktive_art(sess: Session, stichtag: date) -> Bericht:
    arten = _arten(sess)
    gruppen: dict[str, list[list[str]]] = {}
    for p in _aktive(sess, stichtag):
        gruppen.setdefault(arten.get(p.mitgliedsart_id, "(ohne)"), []).append(
            [p.nachname, p.vorname, f"{p.plz} {p.ort}".strip(), util.de(p.eintrittsdatum)]
        )
    gl = [Gruppe(f"{k} ({len(v)})", v) for k, v in sorted(gruppen.items())]
    n = sum(len(g.zeilen) for g in gl)
    return Bericht(
        "Aktive Mitglieder nach Mitgliedsart", _stand(stichtag),
        [Spalte("Nachname", 1.2), Spalte("Vorname"), Spalte("Ort", 1.2), Spalte("Eintritt", 0.8)],
        gl, f"{n} aktive Mitglieder",
    )


def _b_jhv(sess: Session, stichtag: date) -> Bericht:
    zeilen = [[str(i), p.nachname, p.vorname, ""] for i, p in enumerate(_aktive(sess, stichtag), 1)]
    return Bericht(
        "Mitgliederliste Jahreshauptversammlung", _stand(stichtag),
        [Spalte("Nr.", 0.4, True), Spalte("Nachname", 1.3), Spalte("Vorname", 1.2), Spalte("Unterschrift", 2.2)],
        [Gruppe("", zeilen)], f"{len(zeilen)} stimmberechtigte Mitglieder laut Liste",
    )


def _b_dauer(sess: Session, stichtag: date) -> Bericht:
    rows = []
    for p in _aktive(sess, stichtag):
        if p.eintrittsdatum:
            rows.append((util.full_years_between(p.eintrittsdatum, stichtag), p))
    rows.sort(key=lambda t: (-t[0], t[1].nachname.lower(), t[1].vorname.lower()))
    zeilen = [[p.nachname, p.vorname, util.de(p.eintrittsdatum), str(j)] for j, p in rows]
    return Bericht(
        "Dauer der Mitgliedschaft", _stand(stichtag),
        [Spalte("Nachname", 1.3), Spalte("Vorname", 1.2), Spalte("Eintritt"), Spalte("Jahre", 0.6, True)],
        [Gruppe("", zeilen)], f"{len(zeilen)} Mitglieder mit Eintrittsdatum",
    )


def _b_geburtstage(sess: Session, jahr: int) -> Bericht:
    uniq = []
    for z in personen.list_personen(sess, "alle"):
        if not z.ist_mitglied or z.geloescht or z.geburtsdatum is None:
            continue
        if z.eintrittsdatum and z.eintrittsdatum > date(jahr, 12, 31):
            continue
        if z.austrittsdatum and z.austrittsdatum <= date(jahr, 1, 1):
            continue
        uniq.append(personen.get_person(sess, z.id))
    uniq.sort(key=lambda p: (p.geburtsdatum.month, p.geburtsdatum.day, p.nachname.lower()))
    monate = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
              "November", "Dezember"]
    gruppen: dict[int, list[list[str]]] = {}
    for p in uniq:
        wird = jahr - p.geburtsdatum.year
        gruppen.setdefault(p.geburtsdatum.month, []).append(
            [f"{p.geburtsdatum.day:02d}.{p.geburtsdatum.month:02d}.", p.nachname, p.vorname, str(wird)]
        )
    return Bericht(
        f"Geburtstage {jahr}", "Mitglieder, die im Jahr Mitglied sind",
        [Spalte("Tag", 0.6), Spalte("Nachname", 1.3), Spalte("Vorname", 1.2), Spalte("wird", 0.5, True)],
        [Gruppe(monate[m - 1], z) for m, z in sorted(gruppen.items())], f"{len(uniq)} Geburtstage",
    )


def naechste_geburtstage(sess: Session, heute: date | None = None, tage: int = 30) -> list[tuple[date, str, int]]:
    """Für die Startseite: Geburtstage der nächsten Tage (Datum, Name, Alter)."""
    heute = heute or date.today()
    result = []
    for p in _aktive(sess, heute):
        if not p.geburtsdatum:
            continue
        for y in (heute.year, heute.year + 1):
            try:
                tag = p.geburtsdatum.replace(year=y)
            except ValueError:  # 29. Februar
                tag = date(y, 3, 1)
            if heute <= tag <= heute + timedelta(days=tage):
                result.append((tag, p.anzeigename, y - p.geburtsdatum.year))
                break
    return sorted(result)


ALTERSGRUPPEN = [("0 bis 20 Jahre", 0, 20), ("21 bis 60 Jahre", 21, 60), ("ab 61 Jahre", 61, 200)]


def _b_altersgruppen(sess: Session, stichtag: date) -> Bericht:
    gruppen: dict[str, list[list[str]]] = {g[0]: [] for g in ALTERSGRUPPEN}
    gruppen["ohne Geburtsdatum"] = []
    for p in _aktive(sess, stichtag):
        alter = util.age_on(p.geburtsdatum, stichtag)
        if alter is None:
            gruppen["ohne Geburtsdatum"].append([p.nachname, p.vorname, "", ""])
            continue
        for name, lo, hi in ALTERSGRUPPEN:
            if lo <= alter <= hi:
                gruppen[name].append([p.nachname, p.vorname, util.de(p.geburtsdatum), str(alter)])
                break
    gl = [Gruppe(f"{k} ({len(v)})", v) for k, v in gruppen.items() if v]
    zusammenfassung = ", ".join(f"{k}: {len(v)}" for k, v in gruppen.items() if v)
    return Bericht(
        "Mitglieder nach Altersgruppen", _stand(stichtag),
        [Spalte("Nachname", 1.3), Spalte("Vorname", 1.2), Spalte("Geburtsdatum"), Spalte("Alter", 0.5, True)],
        gl, zusammenfassung,
    )


def _b_telefon(sess: Session, stichtag: date) -> Bericht:
    zeilen = [
        [p.nachname, p.vorname, p.festnetz, p.mobil, "ja" if p.whatsapp else "", p.email]
        for p in _aktive(sess, stichtag)
    ]
    return Bericht(
        "Telefon und E-Mail", _stand(stichtag),
        [Spalte("Nachname", 1.1), Spalte("Vorname"), Spalte("Festnetz", 1.1), Spalte("Mobil", 1.1),
         Spalte("WhatsApp", 0.6), Spalte("E-Mail", 1.8)],
        [Gruppe("", zeilen)], f"{len(zeilen)} Mitglieder", querformat=True,
    )


def _b_emails(sess: Session, stichtag: date) -> Bericht:
    zeilen = [[p.nachname, p.vorname, p.email] for p in _aktive(sess, stichtag) if p.email]
    return Bericht(
        "E-Mail-Adressen", _stand(stichtag),
        [Spalte("Nachname", 1.2), Spalte("Vorname"), Spalte("E-Mail", 2.2)],
        [Gruppe("", zeilen)], f"{len(zeilen)} Mitglieder mit E-Mail-Adresse",
    )


def email_adressen(sess: Session, stichtag: date | None = None) -> list[str]:
    return sorted({p.email for p in _aktive(sess, stichtag or date.today()) if p.email}, key=str.lower)


def _b_beitraege(sess: Session, jahr: int) -> Bericht:
    zeilen = [
        [z.name, z.mitgliedsart, util.cent_to_str(z.beitrag.betrag_cent), beitraege.STATUS[z.beitrag.status],
         beitraege.ZAHLART[z.beitrag.zahlart], util.de(z.beitrag.zahlungsdatum)]
        for z in beitraege.list_beitraege(sess, jahr)
    ]
    s = beitraege.summen(sess, jahr)
    fuss = " · ".join(f"{beitraege.STATUS[k]}: {util.cent_to_str(v)}" for k, v in s.items() if v)
    return Bericht(
        f"Mitgliedsbeiträge {jahr}", f"Erstellt am {util.de(date.today())}",
        [Spalte("Name", 1.6), Spalte("Mitgliedsart", 1.6), Spalte("Betrag", 0.7, True), Spalte("Status", 0.8),
         Spalte("Zahlart", 0.8), Spalte("bezahlt am", 0.8)],
        [Gruppe("", zeilen)], fuss, querformat=True,
    )


def _b_offene_beitraege(sess: Session) -> Bericht:
    zeilen, summe = [], 0
    for z in beitraege.list_beitraege(sess, status="offen_alle"):
        summe += z.beitrag.betrag_cent
        zeilen.append([str(z.beitrag.jahr), z.name, util.cent_to_str(z.beitrag.betrag_cent),
                       beitraege.STATUS[z.beitrag.status], beitraege.ZAHLART[z.beitrag.zahlart]])
    return Bericht(
        "Offene Beiträge", f"Erstellt am {util.de(date.today())}",
        [Spalte("Jahr", 0.5), Spalte("Name", 1.8), Spalte("Betrag", 0.8, True), Spalte("Status", 0.9),
         Spalte("Zahlart", 0.9)],
        [Gruppe("", zeilen)], f"{len(zeilen)} offene Beiträge, Summe {util.cent_to_str(summe)}",
    )


def _b_mandate(sess: Session, stichtag: date) -> Bericht:
    zeilen = []
    for p in _aktive(sess, stichtag):
        if p.sepa_mandat:
            zeilen.append([p.nachname, p.vorname, p.mandatsreferenz or "", util.de(p.sepa_mandat_datum),
                           util.format_iban(p.iban), p.bic or ""])
    return Bericht(
        "SEPA-Mandate", _stand(stichtag),
        [Spalte("Nachname", 1.1), Spalte("Vorname"), Spalte("Mandatsreferenz", 1.0), Spalte("Datum", 0.7),
         Spalte("IBAN", 1.9), Spalte("BIC", 0.9)],
        [Gruppe("", zeilen)], f"{len(zeilen)} Mitglieder mit SEPA-Mandat", querformat=True,
    )


@dataclass
class Freikarte:
    person_id: int
    name: str
    alter: int | None
    stunden: float
    gruende: list[str]


def freikarten(sess: Session, stichtag: date) -> list[Freikarte]:
    kind_ab = stammdaten.get_int_setting(sess, "freikarte_kind_ab", 7)
    kind_bis = stammdaten.get_int_setting(sess, "freikarte_kind_bis", 13)
    senior_ab = stammdaten.get_int_setting(sess, "freikarte_senior_ab", 76)
    min_std = float(stammdaten.get_setting(sess, "freikarte_min_stunden", "3").replace(",", "."))
    stunden = ae.stunden_pro_person(sess, stichtag.year, nur_freikarte=True)
    result = []
    for p in _aktive(sess, stichtag):
        alter = util.age_on(p.geburtsdatum, stichtag)
        gruende = []
        if alter is not None and kind_ab <= alter <= kind_bis:
            gruende.append(f"Kind ({kind_ab} bis {kind_bis} Jahre)")
        if alter is not None and alter >= senior_ab:
            gruende.append(f"ab {senior_ab} Jahre")
        h = stunden.get(p.id, 0.0)
        if h >= min_std:
            gruende.append(f"mind. {min_std:g} Arbeitsstunden")
        if gruende:
            result.append(Freikarte(p.id, p.anzeigename, alter, h, gruende))
    return result


def _b_eintrittskarten(sess: Session, stichtag: date) -> Bericht:
    fk = freikarten(sess, stichtag)
    zeilen = [
        [f.name, "" if f.alter is None else str(f.alter), f"{f.stunden:g}".replace(".", ","), ", ".join(f.gruende)]
        for f in fk
    ]
    return Bericht(
        "Eintrittskarten (Freikarten)", f"{_stand(stichtag)}, Arbeitsstunden {stichtag.year}",
        [Spalte("Name", 1.6), Spalte("Alter", 0.5, True), Spalte("Stunden", 0.6, True), Spalte("Grund", 2.2)],
        [Gruppe("", zeilen)], f"{len(zeilen)} Freikarten",
    )


def _stunden_str(h: float) -> str:
    return f"{h:.2f}".replace(".", ",")


def _b_einsaetze_mitglied(sess: Session, jahr: int) -> Bericht:
    agg: dict[str, list[float]] = {}
    for z in ae.list_einsaetze(sess, jahr):
        e = agg.setdefault(z.person, [0.0, 0.0, 0])
        e[0] += z.einsatz.stunden
        if z.zaehlt_freikarte:
            e[1] += z.einsatz.stunden
        e[2] += 1
    rows = sorted(agg.items(), key=lambda t: (-t[1][0], t[0].lower()))
    zeilen = [[n, str(int(v[2])), _stunden_str(v[0]), _stunden_str(v[1])] for n, v in rows]
    gesamt = sum(v[0] for v in agg.values())
    return Bericht(
        f"Arbeitseinsätze je Mitglied {jahr}", "Stunden = Dauer × Anzahl der beteiligten Personen",
        [Spalte("Name", 2.0), Spalte("Einsätze", 0.6, True), Spalte("Stunden", 0.7, True),
         Spalte("davon für Freikarte", 0.9, True)],
        [Gruppe("", zeilen)], f"Gesamt {_stunden_str(gesamt)} Stunden",
    )


def _b_einsaetze_kategorie(sess: Session, jahr: int) -> Bericht:
    rows = ae.stunden_pro_kategorie(sess, jahr)
    zeilen = [[k, str(n), _stunden_str(s)] for k, s, n in rows]
    return Bericht(
        f"Arbeitseinsätze je Kategorie {jahr}", "Stunden = Dauer × Anzahl der beteiligten Personen",
        [Spalte("Kategorie", 2.0), Spalte("Einsätze", 0.6, True), Spalte("Stunden", 0.7, True)],
        [Gruppe("", zeilen)], f"Gesamt {_stunden_str(sum(s for _, s, _ in rows))} Stunden",
    )


def _b_einsaetze_liste(sess: Session, jahr: int) -> Bericht:
    gruppen: dict[str, list[list[str]]] = {}
    for z in sorted(ae.list_einsaetze(sess, jahr), key=lambda z: (z.person.lower(), z.einsatz.datum)):
        e = z.einsatz
        gruppen.setdefault(z.person, []).append(
            [util.de(e.datum), f"{e.beginn:%H:%M}–{e.ende:%H:%M}", z.kategorie, e.taetigkeit, str(e.anzahl),
             _stunden_str(e.stunden)]
        )
    return Bericht(
        f"Arbeitseinsätze {jahr}", "Einzelnachweis je Mitglied",
        [Spalte("Datum", 0.8), Spalte("Zeit", 0.9), Spalte("Kategorie", 1.4), Spalte("Tätigkeit", 2.0),
         Spalte("Anzahl", 0.5, True), Spalte("Stunden", 0.6, True)],
        [Gruppe(k, v) for k, v in gruppen.items()], "", querformat=True,
    )


def _b_ein_austritte(sess: Session) -> Bericht:
    ein, aus = Counter(), Counter()
    for r in sess.conn.execute("SELECT eintrittsdatum, austrittsdatum FROM person WHERE ist_mitglied=1"):
        if r[0]:
            ein[int(r[0][:4])] += 1
        if r[1]:
            aus[int(r[1][:4])] += 1
    jahre = sorted(set(ein) | set(aus), reverse=True)
    zeilen = [[str(j), str(ein[j]), str(aus[j]), f"{ein[j] - aus[j]:+d}"] for j in jahre]
    return Bericht(
        "Eintritte und Austritte je Jahr", "Mitgliederentwicklung (inkl. gelöschter ehemaliger Mitglieder)",
        [Spalte("Jahr", 0.6), Spalte("Eintritte", 0.8, True), Spalte("Austritte", 0.8, True),
         Spalte("Saldo", 0.8, True)],
        [Gruppe("", zeilen)], "",
    )


def _b_familien(sess: Session, stichtag: date) -> Bericht:
    grenze = stammdaten.get_int_setting(sess, "familie_max_alter", 18)
    zeilen = [[h.familie, h.name, str(h.alter)] for h in personen.familien_pruefung(sess, stichtag)]
    return Bericht(
        "Prüfliste Familienmitgliedschaften",
        f"{_stand(stichtag)}: Familienmitglieder älter als {grenze} Jahre",
        [Spalte("Familie", 1.4), Spalte("Name", 1.6), Spalte("Alter", 0.5, True)],
        [Gruppe("", zeilen)], f"{len(zeilen)} Hinweise",
    )


def abfragebogen_daten(sess: Session, person_ids: list[int]) -> list[tuple[str, list[tuple[str, str]]]]:
    """Daten für den Mitgliedsdaten-Abfragebogen (IBAN nur gekürzt)."""
    arten = _arten(sess)
    fam = {f.id: f.name for f in personen.familien(sess)}
    result = []
    for pid in person_ids:
        p = personen.get_person(sess, pid)
        felder = [
            ("Nachname", p.nachname),
            ("Vorname", p.vorname),
            ("Anschrift", p.anschrift),
            ("PLZ, Ort", f"{p.plz} {p.ort}".strip()),
            ("Ortsteil", p.ortsteil),
            ("Telefon (Festnetz)", p.festnetz),
            ("Mobil", p.mobil),
            ("WhatsApp-Gruppe", "ja" if p.whatsapp else "nein"),
            ("E-Mail privat", p.email_privat),
            ("E-Mail geschäftlich", p.email_geschaeftlich),
            ("Geburtsdatum", util.de(p.geburtsdatum)),
            ("Eintrittsdatum", util.de(p.eintrittsdatum)),
            ("Mitgliedsart", arten.get(p.mitgliedsart_id, "")),
            ("Familie", fam.get(p.familie_id, "")),
            ("SEPA-Lastschrift", "ja" if p.sepa_mandat else "nein"),
        ]
        if p.bank_lesbar and p.iban:
            felder.append(("IBAN (gekürzt)", util.mask_iban(p.iban)))
        result.append((p.anzeigename, felder))
    return result
