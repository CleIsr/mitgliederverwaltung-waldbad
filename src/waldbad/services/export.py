"""Excel-Exporte (Berichte, Serienbrief-Datei)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from ..core.session import Session
from . import personen, stammdaten, util
from .berichte import Bericht

_KOPF_FONT = Font(bold=True)
_KOPF_FILL = PatternFill("solid", fgColor="EEF3F8")


def _write_sheet(ws, header: list[str], rows: list[list]) -> None:
    ws.append(header)
    for c in ws[1]:
        c.font = _KOPF_FONT
        c.fill = _KOPF_FILL
    for r in rows:
        ws.append(r)
    for i, h in enumerate(header, 1):
        width = max([len(str(h))] + [len(str(r[i - 1])) for r in rows if i - 1 < len(r)] + [6])
        ws.column_dimensions[get_column_letter(i)].width = min(width + 2, 60)
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = ws.dimensions


def bericht_xlsx(bericht: Bericht, path: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = bericht.titel[:31].replace("/", "-")
    mit_gruppe = any(g.titel for g in bericht.gruppen)
    header = (["Gruppe"] if mit_gruppe else []) + [s.titel for s in bericht.spalten]
    rows = [([g.titel] if mit_gruppe else []) + z for g in bericht.gruppen for z in g.zeilen]
    _write_sheet(ws, header, rows)
    wb.save(path)
    return Path(path)


SERIENBRIEF_SPALTEN = [
    "Anrede Brief", "Nachname", "Vorname", "Organisation", "Anschrift", "PLZ", "Ort", "Ortsteil",
    "E-Mail", "Oberhaupt Mitgliedschaft ja/nein", "Mitgliedschaft Art", "Familie",
]


def serienbrief_xlsx(sess: Session, person_ids: list[int], path: Path, nur_oberhaupt: bool = False) -> Path:
    """Datei für den Seriendruck in Word (wie die Access-Tabelle „Serienbrief“).

    Mit ``nur_oberhaupt`` wird pro Familie nur das Oberhaupt aufgenommen.
    """
    anreden = dict(stammdaten.anreden(sess))
    arten = {m.id: m.bezeichnung for m in stammdaten.mitgliedsarten(sess)}
    fam = {f.id: f.name for f in personen.familien(sess)}
    rows = []
    for pid in person_ids:
        p = personen.get_person(sess, pid)
        if nur_oberhaupt and p.familie_id is not None and not p.oberhaupt:
            continue
        rows.append([
            anreden.get(p.anrede_id, ""), p.nachname, p.vorname, p.organisation, p.anschrift, p.plz, p.ort,
            p.ortsteil, p.email, "ja" if p.oberhaupt else "nein", arten.get(p.mitgliedsart_id, ""),
            fam.get(p.familie_id, ""),
        ])
    wb = Workbook()
    ws = wb.active
    ws.title = "Serienbrief"
    _write_sheet(ws, SERIENBRIEF_SPALTEN, rows)
    wb.save(path)
    return Path(path)


def tabelle_xlsx(header: list[str], rows: list[list], path: Path, titel: str = "Daten") -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = titel[:31]
    _write_sheet(ws, header, rows)
    wb.save(path)
    return Path(path)


def datensicherung_xlsx(sess: Session, path: Path) -> Path:
    """Lesbare Gesamtausgabe aller Personen (ohne Bankdaten) als Notfall-Export."""
    zeilen = personen.list_personen(sess, "alle")
    header = ["Nachname", "Vorname", "Organisation", "Ort", "Telefon", "E-Mail", "Geburtsdatum", "Eintritt",
              "Austritt", "Mitgliedsart", "Familie", "Status"]
    heute = date.today()
    rows = [
        [z.nachname, z.vorname, "", z.ort, z.telefon, z.email, util.de(z.geburtsdatum), util.de(z.eintrittsdatum),
         util.de(z.austrittsdatum), z.mitgliedsart, z.familie, z.status(heute)]
        for z in zeilen
    ]
    return tabelle_xlsx(header, rows, path, "Personen")
