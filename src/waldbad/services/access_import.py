"""Übernahme der Daten aus der bisherigen Access-Datenbank.

Quellen:
- die .accdb-Datei direkt über den Microsoft-Access-ODBC-Treiber (Windows,
  wird mit Microsoft Office/Access installiert), immer nur lesend;
- alternativ ein Ordner mit Excel-Dateien, die in Access über
  „Externe Daten → Exportieren → Excel“ erzeugt wurden (je Tabelle eine Datei);
- unter Linux (nur Entwicklung/Tests) über ``mdb-export`` aus mdbtools.

Der Ablauf ist zweistufig: ``analysiere`` erstellt eine Vorschau mit allen
Hinweisen, ohne etwas zu verändern. ``uebernehmen`` schreibt die Daten in
eine noch leere Vereinsdatei. Die Access-Datei wird nie verändert.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path

from ..core.session import Session, SessionError
from . import beitraege, stammdaten, util

TABELLEN = ("tbl_Personen", "tbl_Erfassung_Arbeitseinsatz", "tbl_Kategorie", "tbl_Mitgliedschaft",
            "tbl_Anrede", "tbl_Geschlecht")
PFLICHT = ("tbl_Personen",)


class QuelleFehler(Exception):
    pass


# ------------------------------------------------------------------ Quellen lesen


def lese_quelle(pfad: Path) -> dict[str, list[dict]]:
    pfad = Path(pfad)
    if pfad.is_dir():
        daten = _lese_excel_ordner(pfad)
    elif pfad.suffix.lower() in (".accdb", ".mdb"):
        daten = _lese_access(pfad)
    else:
        raise QuelleFehler("Bitte die Access-Datei (.accdb) oder einen Ordner mit Excel-Exporten wählen.")
    fehlend = [t for t in PFLICHT if t not in daten]
    if fehlend:
        raise QuelleFehler(f"In der Quelle fehlt die Tabelle {', '.join(fehlend)}.")
    return daten


def _lese_access(pfad: Path) -> dict[str, list[dict]]:
    try:
        import pyodbc  # type: ignore[import-not-found]
    except ImportError:
        pyodbc = None
    if pyodbc is not None:
        treiber = [d for d in pyodbc.drivers() if "Microsoft Access Driver" in d]
        if treiber:
            return _lese_odbc(pyodbc, treiber[0], pfad)
    if shutil.which("mdb-json"):
        return _lese_mdbtools(pfad)
    raise QuelleFehler(
        "Der Microsoft-Access-Treiber wurde auf diesem PC nicht gefunden.\n\n"
        "Möglichkeit 1: Die kostenlose „Microsoft Access Database Engine 2016 Redistributable“ (64 Bit) "
        "von der Microsoft-Website installieren und den Import wiederholen.\n\n"
        "Möglichkeit 2: In Access die Tabellen tbl_Personen, tbl_Erfassung_Arbeitseinsatz, tbl_Kategorie und "
        "tbl_Mitgliedschaft jeweils über „Externe Daten → Exportieren → Excel“ in einen gemeinsamen Ordner "
        "exportieren und dann diesen Ordner für den Import auswählen."
    )


def _lese_odbc(pyodbc, treiber: str, pfad: Path) -> dict[str, list[dict]]:
    conn = pyodbc.connect(f"DRIVER={{{treiber}}};DBQ={pfad};ReadOnly=1;", autocommit=True, readonly=True)
    try:
        cur = conn.cursor()
        vorhanden = {row.table_name for row in cur.tables(tableType="TABLE")}
        daten = {}
        for t in TABELLEN:
            if t not in vorhanden:
                continue
            cur.execute(f"SELECT * FROM [{t}]")
            spalten = [c[0] for c in cur.description]
            daten[t] = [dict(zip(spalten, row)) for row in cur.fetchall()]
        return daten
    finally:
        conn.close()


def _lese_mdbtools(pfad: Path) -> dict[str, list[dict]]:
    """Nur für Entwicklung und Tests unter Linux (mdbtools)."""
    tabellen = subprocess.run(["mdb-tables", "-1", str(pfad)], capture_output=True, text=True, check=True)
    vorhanden = set(tabellen.stdout.splitlines())
    daten = {}
    for t in TABELLEN:
        if t not in vorhanden:
            continue
        out = subprocess.run(
            ["mdb-json", "-D", "%Y-%m-%d %H:%M:%S", "-T", "%Y-%m-%d %H:%M:%S", str(pfad), t],
            capture_output=True, text=True, check=True,
        ).stdout
        daten[t] = [json.loads(z) for z in out.splitlines() if z.strip()]
    return daten


def _lese_excel_ordner(ordner: Path) -> dict[str, list[dict]]:
    from openpyxl import load_workbook

    daten = {}
    for t in TABELLEN:
        datei = next((p for p in ordner.glob("*.xlsx") if p.stem.lower() == t.lower()), None)
        if datei is None:
            continue
        ws = load_workbook(datei, read_only=True, data_only=True).worksheets[0]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            daten[t] = []
            continue
        kopf = [str(h) if h is not None else "" for h in rows[0]]
        daten[t] = [dict(zip(kopf, r)) for r in rows[1:] if any(v not in (None, "") for v in r)]
    return daten


# ------------------------------------------------------------------ Werte umwandeln


def _s(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _i(v) -> int | None:
    if v in (None, ""):
        return None
    try:
        return int(float(str(v).replace(",", ".")))
    except ValueError:
        return None


def _b(v) -> bool:
    if isinstance(v, bool):
        return v
    if v in (None, ""):
        return False
    s = str(v).strip().lower()
    return s in ("1", "-1", "true", "wahr", "ja", "yes", "x")


def _d(v) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d.%m.%Y %H:%M:%S", "%d.%m.%Y", "%m/%d/%y %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _t(v) -> time | None:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.time().replace(second=0, microsecond=0)
    if isinstance(v, time):
        return v.replace(second=0, microsecond=0)
    s = str(v).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%H:%M:%S", "%H:%M", "%d.%m.%Y %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).time().replace(second=0)
        except ValueError:
            continue
    return None


def _cent(v) -> int | None:
    if v in (None, ""):
        return None
    try:
        return int((Decimal(str(v).replace(",", ".")) * 100).quantize(Decimal("1")))
    except ArithmeticError:
        return None


# ------------------------------------------------------------------ Analyse


@dataclass
class FamilienVorschlag:
    name: str
    mitglieder: list[str]
    oberhaupt: str | None


@dataclass
class Analyse:
    personen: int = 0
    mitglieder: int = 0
    sonstige: int = 0
    einsaetze: int = 0
    einsaetze_uebersprungen: int = 0
    familien: list[FamilienVorschlag] = field(default_factory=list)
    hinweise: list[str] = field(default_factory=list)
    loeschkandidaten: int = 0

    def zusammenfassung(self) -> str:
        return (
            f"{self.personen} Personen ({self.mitglieder} Vereinsmitglieder, {self.sonstige} sonstige), "
            f"{self.einsaetze} Arbeitseinsätze, {len(self.familien)} "
            + ("Familie" if len(self.familien) == 1 else "Familien")
        )


def _name(r: dict) -> str:
    nn, vn = _s(r.get("Nachname")), _s(r.get("Vorname"))
    if nn and vn:
        return f"{nn}, {vn}"
    return nn or vn or _s(r.get("Organisation")) or f"(ID {_s(r.get('ID'))})"


def _familien_schluessel(text: str) -> str:
    return " ".join(text.lower().split())


def _familien_name(text: str) -> str:
    t = " ".join(text.split())
    return t if t.lower().startswith("familie") else f"Familie {t}"


def analysiere(daten: dict[str, list[dict]], heute: date | None = None, loeschfrist_monate: int = 1) -> Analyse:
    heute = heute or date.today()
    a = Analyse()
    personen = daten.get("tbl_Personen", [])
    a.personen = len(personen)
    ids = set()
    familien: dict[str, FamilienVorschlag] = {}
    refs: dict[str, str] = {}
    for r in personen:
        name = _name(r)
        pid = _i(r.get("ID"))
        if pid is None:
            a.hinweise.append(f"{name}: Datensatz ohne ID wird übersprungen.")
            continue
        ids.add(pid)
        mitglied = _b(r.get("Vereinsmitglied ja/nein"))
        a.mitglieder += mitglied
        a.sonstige += not mitglied
        if not (_s(r.get("Nachname")) or _s(r.get("Organisation"))):
            a.hinweise.append(f"{name}: Weder Nachname noch Organisation angegeben.")
        for feld in ("E-Mail privat", "E-Mail geschäftlich"):
            mail = _s(r.get(feld))
            if mail and not util.email_valid(mail):
                a.hinweise.append(f"{name}: {feld} „{mail}“ ist ungültig.")
        iban = util.normalize_iban(_s(r.get("IBAN")))
        if iban and not util.iban_valid(iban):
            a.hinweise.append(f"{name}: IBAN ist ungültig und muss korrigiert werden.")
        if _b(r.get("SEPA Mandat erteilt")):
            if not iban:
                a.hinweise.append(f"{name}: SEPA-Mandat erteilt, aber keine IBAN.")
            if not _s(r.get("Mandatsreferenz")):
                a.hinweise.append(f"{name}: SEPA-Mandat erteilt, aber keine Mandatsreferenz.")
            if _d(r.get("SEPA Mandat Datum")) is None:
                a.hinweise.append(f"{name}: SEPA-Mandat erteilt, aber kein Mandatsdatum.")
        ref = _s(r.get("Mandatsreferenz"))
        if ref:
            if ref in refs:
                a.hinweise.append(f"{name}: Mandatsreferenz {ref} ist auch bei {refs[ref]} eingetragen.")
            refs[ref] = name
        austritt = _d(r.get("Austrittsdatum"))
        if _b(r.get("Ausgetreten")) and austritt is None:
            a.hinweise.append(
                f"{name}: als ausgetreten markiert, aber ohne Austrittsdatum. Es wird das Importdatum "
                "eingetragen, bitte korrigieren."
            )
            austritt = heute
        if mitglied and _i(r.get("Mitgliedsart")) is None:
            a.hinweise.append(f"{name}: Vereinsmitglied ohne Mitgliedsart.")
        if austritt and util.add_months(austritt, loeschfrist_monate) <= heute:
            a.loeschkandidaten += 1
        fam = _s(r.get("Zuordnung Familie"))
        if fam:
            key = _familien_schluessel(fam)
            v = familien.setdefault(key, FamilienVorschlag(_familien_name(fam), [], None))
            v.mitglieder.append(name)
            if _b(r.get("Mitgliedschaftoberhaupt")):
                if v.oberhaupt:
                    a.hinweise.append(f"{v.name}: mehrere Oberhäupter ({v.oberhaupt}, {name}); "
                                      f"{v.oberhaupt} wird übernommen.")
                else:
                    v.oberhaupt = name
        elif _b(r.get("Mitgliedschaftoberhaupt")):
            a.hinweise.append(f"{name}: als Oberhaupt markiert, aber keiner Familie zugeordnet.")
    a.familien = sorted(familien.values(), key=lambda f: f.name.lower())
    for f in a.familien:
        if f.oberhaupt is None:
            a.hinweise.append(f"{f.name}: kein Oberhaupt markiert, bitte nach dem Import festlegen.")

    for r in daten.get("tbl_Erfassung_Arbeitseinsatz", []):
        b, e, d = _t(r.get("Beginn")), _t(r.get("Ende")), _d(r.get("Datum"))
        if _i(r.get("ID_Mitglied")) not in ids or b is None or e is None or d is None or e <= b:
            a.einsaetze_uebersprungen += 1
        else:
            a.einsaetze += 1
    if a.einsaetze_uebersprungen:
        a.hinweise.append(
            f"{a.einsaetze_uebersprungen} Arbeitseinsätze werden übersprungen (unbekannte Person, fehlende Zeit "
            "oder Ende nicht nach Beginn)."
        )
    if a.loeschkandidaten:
        a.hinweise.append(
            f"Bei {a.loeschkandidaten} ausgetretenen "
            + ("Person" if a.loeschkandidaten == 1 else "Personen")
            + " ist die Löschfrist bereits abgelaufen. Das Programm "
            "schlägt nach dem Import die Löschung vor."
        )
    return a


# ------------------------------------------------------------------ Übernahme


@dataclass
class Ergebnis:
    personen: int
    einsaetze: int
    familien: int
    beitraege: int


def uebernehmen(
    sess: Session,
    daten: dict[str, list[dict]],
    heute: date | None = None,
    beitraege_anlegen: bool = False,
) -> Ergebnis:
    """Schreibt die Access-Daten in eine leere Vereinsdatei."""
    sess.require_writable()
    if not (sess.role.manages_master_data and sess.keys.bank_key is not None):
        raise SessionError("Den Import kann nur der Administrator durchführen")
    if sess.conn.execute("SELECT count(*) FROM person").fetchone()[0]:
        raise SessionError("Der Import ist nur in eine neue, noch leere Vereinsdatei möglich")
    heute = heute or date.today()
    conn = sess.conn

    # Auswahllisten über den Text zuordnen
    def lookup_map(tabelle_access: str, spalte: str, tabelle: str) -> dict[int, int]:
        neu = {t.lower(): i for i, t in conn.execute(f"SELECT id, text FROM {tabelle}")}
        m = {}
        for r in daten.get(tabelle_access, []):
            text = _s(r.get(spalte))
            if not text:
                continue
            if text.lower() not in neu:
                neu[text.lower()] = conn.execute(f"INSERT INTO {tabelle} (text) VALUES (?)", (text,)).lastrowid
            m[_i(r.get("ID"))] = neu[text.lower()]
        return m

    anrede_map = lookup_map("tbl_Anrede", "Anrede Brief", "anrede")
    geschl_map = lookup_map("tbl_Geschlecht", "Geschlecht", "geschlecht")
    if not daten.get("tbl_Anrede"):
        anrede_map = {i: i for (i,) in conn.execute("SELECT id FROM anrede")}
    if not daten.get("tbl_Geschlecht"):
        geschl_map = {i: i for (i,) in conn.execute("SELECT id FROM geschlecht")}

    # Mitgliedsarten und Beiträge
    arten = {m.bezeichnung.lower(): m.id for m in stammdaten.mitgliedsarten(sess)}
    art_map: dict[int, int] = {}
    for r in daten.get("tbl_Mitgliedschaft", []):
        name = _s(r.get("Mitgliedschaft Art"))
        if not name:
            continue
        mid = arten.get(name.lower())
        if mid is None:
            mid = stammdaten.save_mitgliedsart(
                sess, stammdaten.Mitgliedsart(None, name, ist_familie="familie" in name.lower())
            )
            arten[name.lower()] = mid
        cent = _cent(r.get("Beitrag"))
        if cent is not None:
            conn.execute("DELETE FROM beitragssatz WHERE mitgliedsart_id=?", (mid,))
            conn.execute(
                "INSERT INTO beitragssatz (mitgliedsart_id, gueltig_ab_jahr, betrag_cent) VALUES (?, 2000, ?)",
                (mid, cent),
            )
        art_map[_i(r.get("ID_Mitgliedsart"))] = mid
    if not daten.get("tbl_Mitgliedschaft"):
        art_map = {m.id: m.id for m in stammdaten.mitgliedsarten(sess)}

    # Kategorien
    kats = {k.bezeichnung.lower(): k.id for k in stammdaten.kategorien(sess)}
    kat_map: dict[int, int] = {}
    for r in daten.get("tbl_Kategorie", []):
        name = _s(r.get("Kategorie Tätigkeit"))
        if not name:
            continue
        aktiv, zf = int(_b(r.get("Auswahl"))), int(_b(r.get("Relefanz Eintirttskarten")))
        if name.lower() in kats:
            kid = kats[name.lower()]
            conn.execute("UPDATE kategorie SET aktiv=?, zaehlt_freikarte=? WHERE id=?", (aktiv, zf, kid))
        else:
            kid = conn.execute(
                "INSERT INTO kategorie (bezeichnung, aktiv, zaehlt_freikarte) VALUES (?, ?, ?)", (name, aktiv, zf)
            ).lastrowid
            kats[name.lower()] = kid
        kat_map[_i(r.get("ID"))] = kid

    # Familien
    fam_ids: dict[str, int] = {}
    oberhaupt_gesetzt: set[int] = set()
    for r in daten["tbl_Personen"]:
        fam = _s(r.get("Zuordnung Familie"))
        if fam and _familien_schluessel(fam) not in fam_ids:
            fam_ids[_familien_schluessel(fam)] = conn.execute(
                "INSERT INTO familie (name) VALUES (?)", (_familien_name(fam),)
            ).lastrowid

    # Personen
    person_map: dict[int, int] = {}
    for r in daten["tbl_Personen"]:
        alt_id = _i(r.get("ID"))
        if alt_id is None:
            continue
        mitglied = _b(r.get("Vereinsmitglied ja/nein"))
        austritt = _d(r.get("Austrittsdatum"))
        bemerkung = _s(r.get("Bemerkung"))
        if _b(r.get("Ausgetreten")) and austritt is None:
            austritt = heute
            bemerkung = (bemerkung + " [Import: Austrittsdatum unbekannt, bitte prüfen]").strip()
        fam = _s(r.get("Zuordnung Familie"))
        fam_id = fam_ids.get(_familien_schluessel(fam)) if fam else None
        oberhaupt = bool(fam_id and _b(r.get("Mitgliedschaftoberhaupt")) and fam_id not in oberhaupt_gesetzt)
        if oberhaupt:
            oberhaupt_gesetzt.add(fam_id)
        iban = util.normalize_iban(_s(r.get("IBAN")))
        values = {
            "nachname": _s(r.get("Nachname")),
            "vorname": _s(r.get("Vorname")),
            "organisation": _s(r.get("Organisation")),
            "geschlecht_id": geschl_map.get(_i(r.get("Geschlecht m/w/d"))),
            "anrede_id": anrede_map.get(_i(r.get("Anrede Brief"))),
            "anschrift": _s(r.get("Anschrift")),
            "plz": _s(r.get("PLZ")),
            "ort": _s(r.get("Ort")),
            "ortsteil": _s(r.get("Ortsteil")),
            "festnetz": _s(r.get("Festnetz")),
            "mobil": _s(r.get("Mobil")),
            "whatsapp": int(_b(r.get("WhatsApp"))),
            "email_privat": _s(r.get("E-Mail privat")),
            "email_geschaeftlich": _s(r.get("E-Mail geschäftlich")),
            "geburtsdatum": util.iso(_d(r.get("Geburtsdatum"))),
            "ist_mitglied": int(mitglied),
            "eintrittsdatum": util.iso(_d(r.get("Eintrittsdatum"))),
            "austrittsdatum": util.iso(austritt),
            "mitgliedsart_id": art_map.get(_i(r.get("Mitgliedsart"))),
            "familie_id": fam_id,
            "oberhaupt": int(oberhaupt),
            "bemerkung": bemerkung,
            "iban_enc": sess.enc(iban, "iban"),
            "bic_enc": sess.enc(_s(r.get("SWIFT-Code")).replace(" ", "").upper(), "bic"),
            "mandatsreferenz_enc": sess.enc(_s(r.get("Mandatsreferenz")), "mandatsreferenz"),
            "sepa_mandat": int(_b(r.get("SEPA Mandat erteilt"))),
            "sepa_mandat_datum": util.iso(_d(r.get("SEPA Mandat Datum"))),
        }
        cols = list(values)
        person_map[alt_id] = conn.execute(
            f"INSERT INTO person ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
            [values[c] for c in cols],
        ).lastrowid

    # Arbeitseinsätze
    n_ae = 0
    for r in daten.get("tbl_Erfassung_Arbeitseinsatz", []):
        pid = person_map.get(_i(r.get("ID_Mitglied")))
        b, e, d = _t(r.get("Beginn")), _t(r.get("Ende")), _d(r.get("Datum"))
        if pid is None or b is None or e is None or d is None or e <= b:
            continue
        conn.execute(
            "INSERT INTO arbeitseinsatz (person_id, datum, beginn, ende, kategorie_id, taetigkeit, anzahl) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (pid, d.isoformat(), b.strftime("%H:%M"), e.strftime("%H:%M"), kat_map.get(_i(r.get("ID_Kategorie"))),
             _s(r.get("Beschreibung Tätigkeit")), max(_i(r.get("Anzahl")) or 1, 1)),
        )
        n_ae += 1

    n_b = 0
    if beitraege_anlegen:
        n_b = beitraege.erzeuge_beitragsliste(sess, heute.year).angelegt
    sess.log("Daten aus Access übernommen", "person", None,
             f"{len(person_map)} Personen, {n_ae} Arbeitseinsätze, {len(fam_ids)} Familien")
    return Ergebnis(len(person_map), n_ae, len(fam_ids), n_b)
