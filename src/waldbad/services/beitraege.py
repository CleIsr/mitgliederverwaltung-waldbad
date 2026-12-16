"""Mitgliedsbeiträge und Beitragsstatus."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from ..core.session import Session, SessionError
from . import stammdaten, util
from .personen import anzeigename

STATUS = {
    "offen": "offen",
    "bezahlt": "bezahlt",
    "erlassen": "erlassen",
    "zurueckgebucht": "zurückgebucht",
}
ZAHLART = {"lastschrift": "Lastschrift", "ueberweisung": "Überweisung", "bar": "bar"}
OFFENE_STATUS = ("offen", "zurueckgebucht")


def _require(sess: Session) -> None:
    sess.require_writable()
    if not sess.role.manages_contributions:
        raise SessionError("Nur Kassierer und Administrator können Beiträge bearbeiten")


@dataclass
class Beitrag:
    id: int | None
    person_id: int
    jahr: int
    betrag_cent: int
    status: str = "offen"
    zahlart: str = "lastschrift"
    zahlungsdatum: date | None = None
    sepa_lauf_id: int | None = None
    bemerkung: str = ""

    @property
    def ist_offen(self) -> bool:
        return self.status in OFFENE_STATUS


@dataclass
class BeitragZeile:
    beitrag: Beitrag
    name: str
    mitgliedsart: str
    sepa_mandat: bool
    geloescht: bool


def _row(r) -> Beitrag:
    return Beitrag(
        id=r["id"],
        person_id=r["person_id"],
        jahr=r["jahr"],
        betrag_cent=r["betrag_cent"],
        status=r["status"],
        zahlart=r["zahlart"],
        zahlungsdatum=util.parse_date(r["zahlungsdatum"]),
        sepa_lauf_id=r["sepa_lauf_id"],
        bemerkung=r["bemerkung"],
    )


def ist_beitragspflichtig(
    sess: Session, person_row, jahr: int
) -> tuple[bool, str]:
    """Prüft, ob eine Person im Jahr beitragspflichtig ist. Liefert (ja/nein, Grund)."""
    if not person_row["ist_mitglied"] or person_row["geloescht_am"]:
        return False, "kein Mitglied"
    eintritt = util.parse_date(person_row["eintrittsdatum"])
    austritt = util.parse_date(person_row["austrittsdatum"])
    if eintritt and eintritt > date(jahr, 12, 31):
        return False, "Eintritt nach dem Jahr"
    if austritt and austritt <= date(jahr, 1, 1):
        return False, "vor dem Jahr ausgetreten"
    if person_row["mitgliedsart_id"] is None:
        return False, "keine Mitgliedsart"
    if person_row["ist_familie"] and not person_row["oberhaupt"]:
        return False, "Familienmitglied (zahlt über das Oberhaupt)"
    return True, ""


@dataclass
class ErzeugungsErgebnis:
    angelegt: int
    vorhanden: int
    hinweise: list[str]


def erzeuge_beitragsliste(sess: Session, jahr: int) -> ErzeugungsErgebnis:
    """Legt für alle beitragspflichtigen Mitglieder einen offenen Beitrag an.

    Bereits vorhandene Einträge bleiben unverändert. Bei Eintritt im
    laufenden Jahr wird der volle Jahresbeitrag berechnet.
    """
    _require(sess)
    rows = sess.conn.execute(
        """SELECT p.*, coalesce(m.ist_familie,0) AS ist_familie, coalesce(m.bezeichnung,'') AS art
           FROM person p LEFT JOIN mitgliedsart m ON m.id=p.mitgliedsart_id"""
    ).fetchall()
    vorhanden_ids = {
        r[0] for r in sess.conn.execute("SELECT person_id FROM beitrag WHERE jahr=?", (jahr,))
    }
    angelegt = vorhanden = 0
    hinweise: list[str] = []
    for r in rows:
        pflichtig, _ = ist_beitragspflichtig(sess, r, jahr)
        if not pflichtig:
            continue
        name = anzeigename(r["nachname"], r["vorname"], r["organisation"])
        if r["id"] in vorhanden_ids:
            vorhanden += 1
            continue
        betrag = stammdaten.beitrag_fuer(sess, r["mitgliedsart_id"], jahr)
        if betrag is None:
            hinweise.append(f"{name}: Für die Mitgliedsart „{r['art']}“ gibt es {jahr} keinen Beitragssatz.")
            continue
        if betrag == 0:
            continue
        sess.conn.execute(
            "INSERT INTO beitrag (person_id, jahr, betrag_cent, zahlart) VALUES (?, ?, ?, ?)",
            (r["id"], jahr, betrag, "lastschrift" if r["sepa_mandat"] else "ueberweisung"),
        )
        angelegt += 1
    # Familien ohne Oberhaupt melden
    for fam in sess.conn.execute(
        """SELECT f.name FROM familie f WHERE EXISTS (
               SELECT 1 FROM person p JOIN mitgliedsart m ON m.id=p.mitgliedsart_id
               WHERE p.familie_id=f.id AND m.ist_familie=1 AND p.geloescht_am IS NULL
                 AND (p.austrittsdatum IS NULL OR p.austrittsdatum>?))
           AND NOT EXISTS (SELECT 1 FROM person p WHERE p.familie_id=f.id AND p.oberhaupt=1)""",
        (date(jahr, 1, 1).isoformat(),),
    ):
        hinweise.append(f"Familie „{fam[0]}“ hat kein Oberhaupt, daher wurde kein Familienbeitrag angelegt.")
    for r in rows:
        if r["ist_familie"] and r["familie_id"] is None and r["ist_mitglied"] and not r["geloescht_am"]:
            pflichtig_ohne_familie = util.parse_date(r["austrittsdatum"]) is None
            if pflichtig_ohne_familie:
                hinweise.append(
                    f"{anzeigename(r['nachname'], r['vorname'], r['organisation'])}: "
                    "Familienmitgliedschaft ohne zugeordnete Familie."
                )
    sess.log("Beitragsliste erzeugt", "beitrag", None, f"{jahr}: {angelegt} neu")
    return ErzeugungsErgebnis(angelegt, vorhanden, hinweise)


def list_beitraege(
    sess: Session, jahr: int | None = None, status: str | None = None, person_id: int | None = None
) -> list[BeitragZeile]:
    sql = (
        "SELECT b.*, p.nachname, p.vorname, p.organisation, p.sepa_mandat, p.geloescht_am, "
        "coalesce(m.bezeichnung,'') AS art FROM beitrag b JOIN person p ON p.id=b.person_id "
        "LEFT JOIN mitgliedsart m ON m.id=p.mitgliedsart_id"
    )
    where, args = [], []
    if jahr is not None:
        where.append("b.jahr=?")
        args.append(jahr)
    if status == "offen_alle":
        where.append("b.status IN ('offen','zurueckgebucht')")
    elif status:
        where.append("b.status=?")
        args.append(status)
    if person_id is not None:
        where.append("b.person_id=?")
        args.append(person_id)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY b.jahr DESC, lower(p.nachname), lower(p.vorname)"
    return [
        BeitragZeile(
            _row(r),
            anzeigename(r["nachname"], r["vorname"], r["organisation"]),
            r["art"],
            bool(r["sepa_mandat"]),
            r["geloescht_am"] is not None,
        )
        for r in sess.conn.execute(sql, args)
    ]


def get_beitrag(sess: Session, beitrag_id: int) -> Beitrag:
    r = sess.conn.execute("SELECT * FROM beitrag WHERE id=?", (beitrag_id,)).fetchone()
    if r is None:
        raise KeyError(beitrag_id)
    return _row(r)


def save_beitrag(sess: Session, b: Beitrag) -> int:
    _require(sess)
    if b.status not in STATUS:
        raise ValueError("Unbekannter Status")
    if b.zahlart not in ZAHLART:
        raise ValueError("Unbekannte Zahlart")
    if b.betrag_cent < 0:
        raise ValueError("Der Betrag darf nicht negativ sein")
    if b.status == "bezahlt" and b.zahlungsdatum is None:
        b.zahlungsdatum = date.today()
    vals = (b.person_id, b.jahr, b.betrag_cent, b.status, b.zahlart, util.iso(b.zahlungsdatum), b.bemerkung.strip())
    if b.id is None:
        exists = sess.conn.execute(
            "SELECT 1 FROM beitrag WHERE person_id=? AND jahr=?", (b.person_id, b.jahr)
        ).fetchone()
        if exists:
            raise ValueError(f"Für {b.jahr} gibt es für diese Person bereits einen Beitrag")
        b.id = sess.conn.execute(
            "INSERT INTO beitrag (person_id, jahr, betrag_cent, status, zahlart, zahlungsdatum, bemerkung) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            vals,
        ).lastrowid
        sess.log("Beitrag angelegt", "beitrag", b.id, f"{b.jahr}: {util.cent_to_str(b.betrag_cent)}")
    else:
        sess.conn.execute(
            "UPDATE beitrag SET person_id=?, jahr=?, betrag_cent=?, status=?, zahlart=?, zahlungsdatum=?, "
            "bemerkung=? WHERE id=?",
            vals + (b.id,),
        )
        sess.log("Beitrag geändert", "beitrag", b.id, f"{b.jahr}: {STATUS[b.status]}")
    return b.id


def set_status(
    sess: Session, beitrag_ids: list[int], status: str, zahlungsdatum: date | None = None, zahlart: str | None = None
) -> None:
    _require(sess)
    if status not in STATUS:
        raise ValueError("Unbekannter Status")
    if status == "bezahlt" and zahlungsdatum is None:
        zahlungsdatum = date.today()
    if status in OFFENE_STATUS:
        zahlungsdatum = None
    for bid in beitrag_ids:
        if zahlart:
            sess.conn.execute(
                "UPDATE beitrag SET status=?, zahlungsdatum=?, zahlart=? WHERE id=?",
                (status, util.iso(zahlungsdatum), zahlart, bid),
            )
        else:
            sess.conn.execute(
                "UPDATE beitrag SET status=?, zahlungsdatum=? WHERE id=?", (status, util.iso(zahlungsdatum), bid)
            )
        sess.log("Beitragsstatus geändert", "beitrag", bid, STATUS[status])


def delete_beitrag(sess: Session, beitrag_id: int) -> None:
    _require(sess)
    b = get_beitrag(sess, beitrag_id)
    if b.status == "bezahlt" or b.sepa_lauf_id is not None:
        raise SessionError("Bezahlte oder per Lastschrift eingezogene Beiträge können nicht gelöscht werden")
    sess.conn.execute("DELETE FROM beitrag WHERE id=?", (beitrag_id,))
    sess.log("Beitrag gelöscht", "beitrag", beitrag_id)


def summen(sess: Session, jahr: int) -> dict[str, int]:
    """Summe in Cent je Status für ein Jahr."""
    result = {k: 0 for k in STATUS}
    for r in sess.conn.execute(
        "SELECT status, sum(betrag_cent) FROM beitrag WHERE jahr=? GROUP BY status", (jahr,)
    ):
        result[r[0]] = r[1] or 0
    return result


def jahre(sess: Session) -> list[int]:
    return [r[0] for r in sess.conn.execute("SELECT DISTINCT jahr FROM beitrag ORDER BY jahr DESC")]
