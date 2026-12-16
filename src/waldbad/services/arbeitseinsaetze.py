"""Arbeitseinsätze erfassen und auswerten."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time

from ..core.session import Session
from . import util


@dataclass
class Einsatz:
    id: int | None
    person_id: int
    datum: date
    beginn: time
    ende: time
    kategorie_id: int | None = None
    taetigkeit: str = ""
    anzahl: int = 1

    @property
    def dauer_stunden(self) -> float:
        return dauer_stunden(self.beginn, self.ende)

    @property
    def stunden(self) -> float:
        """Angerechnete Stunden: Dauer × Anzahl der beteiligten Personen."""
        return round(self.dauer_stunden * self.anzahl, 2)


def dauer_stunden(beginn: time, ende: time) -> float:
    minutes = (datetime.combine(date.min, ende) - datetime.combine(date.min, beginn)).total_seconds() / 60
    return round(minutes / 60, 2)


def _validate(e: Einsatz) -> None:
    errors = []
    if e.ende <= e.beginn:
        errors.append("Das Ende muss nach dem Beginn liegen.")
    if e.anzahl < 1:
        errors.append("Die Anzahl muss mindestens 1 sein.")
    if errors:
        raise ValueError("\n".join(errors))


def _row(r) -> Einsatz:
    return Einsatz(
        id=r["id"],
        person_id=r["person_id"],
        datum=util.parse_date(r["datum"]),
        beginn=util.parse_time(r["beginn"]),
        ende=util.parse_time(r["ende"]),
        kategorie_id=r["kategorie_id"],
        taetigkeit=r["taetigkeit"],
        anzahl=r["anzahl"],
    )


def save_einsatz(sess: Session, e: Einsatz) -> int:
    sess.require_writable()
    _validate(e)
    vals = (
        e.person_id,
        e.datum.isoformat(),
        e.beginn.strftime("%H:%M"),
        e.ende.strftime("%H:%M"),
        e.kategorie_id,
        e.taetigkeit.strip(),
        e.anzahl,
    )
    if e.id is None:
        e.id = sess.conn.execute(
            "INSERT INTO arbeitseinsatz (person_id, datum, beginn, ende, kategorie_id, taetigkeit, anzahl) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            vals,
        ).lastrowid
        sess.log("Arbeitseinsatz angelegt", "arbeitseinsatz", e.id)
    else:
        sess.conn.execute(
            "UPDATE arbeitseinsatz SET person_id=?, datum=?, beginn=?, ende=?, kategorie_id=?, taetigkeit=?, "
            "anzahl=? WHERE id=?",
            vals + (e.id,),
        )
        sess.log("Arbeitseinsatz geändert", "arbeitseinsatz", e.id)
    return e.id


def save_gruppeneinsatz(
    sess: Session,
    person_ids: list[int],
    datum: date,
    beginn: time,
    ende: time,
    kategorie_id: int | None,
    taetigkeit: str,
) -> list[int]:
    """Legt denselben Einsatz für mehrere Helfer an (je ein Eintrag mit Anzahl 1)."""
    ids = []
    for pid in dict.fromkeys(person_ids):
        ids.append(save_einsatz(sess, Einsatz(None, pid, datum, beginn, ende, kategorie_id, taetigkeit, 1)))
    return ids


def delete_einsatz(sess: Session, einsatz_id: int) -> None:
    sess.require_writable()
    sess.conn.execute("DELETE FROM arbeitseinsatz WHERE id=?", (einsatz_id,))
    sess.log("Arbeitseinsatz gelöscht", "arbeitseinsatz", einsatz_id)


def get_einsatz(sess: Session, einsatz_id: int) -> Einsatz:
    r = sess.conn.execute("SELECT * FROM arbeitseinsatz WHERE id=?", (einsatz_id,)).fetchone()
    if r is None:
        raise KeyError(einsatz_id)
    return _row(r)


@dataclass
class EinsatzZeile:
    einsatz: Einsatz
    person: str
    kategorie: str
    zaehlt_freikarte: bool


def list_einsaetze(sess: Session, jahr: int | None = None, person_id: int | None = None) -> list[EinsatzZeile]:
    sql = (
        "SELECT a.*, p.nachname, p.vorname, p.organisation, coalesce(k.bezeichnung,'') AS kat, "
        "coalesce(k.zaehlt_freikarte,0) AS zf FROM arbeitseinsatz a JOIN person p ON p.id=a.person_id "
        "LEFT JOIN kategorie k ON k.id=a.kategorie_id"
    )
    where, args = [], []
    if jahr is not None:
        where.append("substr(a.datum,1,4)=?")
        args.append(str(jahr))
    if person_id is not None:
        where.append("a.person_id=?")
        args.append(person_id)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY a.datum DESC, a.beginn DESC"
    from .personen import anzeigename

    return [
        EinsatzZeile(_row(r), anzeigename(r["nachname"], r["vorname"], r["organisation"]), r["kat"], bool(r["zf"]))
        for r in sess.conn.execute(sql, args)
    ]


def stunden_pro_person(sess: Session, jahr: int, nur_freikarte: bool = False) -> dict[int, float]:
    result: dict[int, float] = {}
    for z in list_einsaetze(sess, jahr):
        if nur_freikarte and not z.zaehlt_freikarte:
            continue
        result[z.einsatz.person_id] = round(result.get(z.einsatz.person_id, 0) + z.einsatz.stunden, 2)
    return result


def stunden_pro_kategorie(sess: Session, jahr: int) -> list[tuple[str, float, int]]:
    """(Kategorie, Stunden, Anzahl Einsätze) für ein Jahr, nach Stunden absteigend."""
    agg: dict[str, list] = {}
    for z in list_einsaetze(sess, jahr):
        key = z.kategorie or "(ohne Kategorie)"
        entry = agg.setdefault(key, [0.0, 0])
        entry[0] += z.einsatz.stunden
        entry[1] += 1
    return sorted(((k, round(v[0], 2), v[1]) for k, v in agg.items()), key=lambda t: -t[1])


def jahre_mit_einsaetzen(sess: Session) -> list[int]:
    return [
        int(r[0])
        for r in sess.conn.execute("SELECT DISTINCT substr(datum,1,4) FROM arbeitseinsatz ORDER BY 1 DESC")
    ]
