"""Stammdaten: Vereinsdaten, Einstellungen, Mitgliedsarten, Beitragssätze,
Kategorien, Anreden und Geschlechter."""

from __future__ import annotations

from dataclasses import dataclass

from ..core.session import Session, SessionError
from . import util


def _require_master(sess: Session) -> None:
    sess.require_writable()
    if not sess.role.manages_master_data:
        raise SessionError("Nur der Administrator kann Stammdaten ändern")


# ----------------------------------------------------------------- Einstellungen


def get_setting(sess: Session, key: str, default: str = "") -> str:
    row = sess.conn.execute("SELECT value FROM einstellung WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def get_int_setting(sess: Session, key: str, default: int = 0) -> int:
    try:
        return int(get_setting(sess, key, str(default)))
    except ValueError:
        return default


def set_setting(sess: Session, key: str, value: str) -> None:
    _require_master(sess)
    sess.conn.execute("INSERT OR REPLACE INTO einstellung (key, value) VALUES (?, ?)", (key, str(value)))
    sess.log("Einstellung geändert", "einstellung", details=f"{key}={value}")


# ----------------------------------------------------------------- Vereinsdaten


@dataclass
class Verein:
    name: str = ""
    anschrift: str = ""
    plz: str = ""
    ort: str = ""
    glaeubiger_id: str = ""
    kontoinhaber: str = ""
    iban: str | None = None
    bic: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_pass: str | None = None
    smtp_absender: str = ""
    smtp_tls: bool = True


def get_verein(sess: Session) -> Verein:
    r = sess.conn.execute("SELECT * FROM verein WHERE id=1").fetchone()
    return Verein(
        name=r["name"],
        anschrift=r["anschrift"],
        plz=r["plz"],
        ort=r["ort"],
        glaeubiger_id=r["glaeubiger_id"],
        kontoinhaber=r["kontoinhaber"],
        iban=sess.dec(r["iban_enc"], "verein_iban"),
        bic=r["bic"],
        smtp_host=r["smtp_host"],
        smtp_port=r["smtp_port"],
        smtp_user=r["smtp_user"],
        smtp_pass=sess.dec(r["smtp_pass_enc"], "smtp_pass"),
        smtp_absender=r["smtp_absender"],
        smtp_tls=bool(r["smtp_tls"]),
    )


def save_verein(sess: Session, v: Verein) -> None:
    _require_master(sess)
    errors = []
    if v.glaeubiger_id and not util.creditor_id_valid(v.glaeubiger_id):
        errors.append("Die Gläubiger-ID ist ungültig.")
    if v.iban and not util.iban_valid(v.iban):
        errors.append("Die IBAN des Vereinskontos ist ungültig.")
    if v.bic and not util.bic_valid(v.bic):
        errors.append("Die BIC des Vereinskontos ist ungültig.")
    if v.smtp_absender and not util.email_valid(v.smtp_absender):
        errors.append("Die Absender-E-Mail-Adresse ist ungültig.")
    if errors:
        raise ValueError("\n".join(errors))
    sess.conn.execute(
        """UPDATE verein SET name=?, anschrift=?, plz=?, ort=?, glaeubiger_id=?, kontoinhaber=?,
           iban_enc=?, bic=?, smtp_host=?, smtp_port=?, smtp_user=?, smtp_pass_enc=?,
           smtp_absender=?, smtp_tls=? WHERE id=1""",
        (
            v.name.strip(), v.anschrift.strip(), v.plz.strip(), v.ort.strip(),
            v.glaeubiger_id.replace(" ", "").upper(), v.kontoinhaber.strip(),
            sess.enc(util.normalize_iban(v.iban), "verein_iban"),
            v.bic.replace(" ", "").upper(), v.smtp_host.strip(), int(v.smtp_port),
            v.smtp_user.strip(), sess.enc(v.smtp_pass, "smtp_pass"),
            v.smtp_absender.strip(), int(v.smtp_tls),
        ),
    )
    sess.log("Vereinsdaten geändert", "verein", 1)


# ----------------------------------------------------------------- Auswahllisten


def anreden(sess: Session) -> list[tuple[int, str]]:
    return [(r["id"], r["text"]) for r in sess.conn.execute("SELECT id, text FROM anrede ORDER BY id")]


def geschlechter(sess: Session) -> list[tuple[int, str]]:
    return [(r["id"], r["text"]) for r in sess.conn.execute("SELECT id, text FROM geschlecht ORDER BY id")]


def save_lookup(sess: Session, table: str, rows: list[tuple[int | None, str]]) -> None:
    """Speichert Anreden oder Geschlechter (id None = neu)."""
    if table not in ("anrede", "geschlecht"):
        raise ValueError("Unbekannte Tabelle")
    _require_master(sess)
    for rid, text in rows:
        text = text.strip()
        if not text:
            continue
        if rid is None:
            sess.conn.execute(f"INSERT INTO {table} (text) VALUES (?)", (text,))
        else:
            sess.conn.execute(f"UPDATE {table} SET text=? WHERE id=?", (text, rid))
    sess.log("Auswahlliste geändert", table)


# ----------------------------------------------------------------- Mitgliedsarten


@dataclass
class Mitgliedsart:
    id: int | None
    bezeichnung: str
    ist_familie: bool = False
    aktiv: bool = True


def mitgliedsarten(sess: Session, nur_aktive: bool = False) -> list[Mitgliedsart]:
    sql = "SELECT * FROM mitgliedsart"
    if nur_aktive:
        sql += " WHERE aktiv=1"
    sql += " ORDER BY id"
    return [
        Mitgliedsart(r["id"], r["bezeichnung"], bool(r["ist_familie"]), bool(r["aktiv"]))
        for r in sess.conn.execute(sql)
    ]


def save_mitgliedsart(sess: Session, m: Mitgliedsart) -> int:
    _require_master(sess)
    if not m.bezeichnung.strip():
        raise ValueError("Bezeichnung fehlt")
    if m.id is None:
        cur = sess.conn.execute(
            "INSERT INTO mitgliedsart (bezeichnung, ist_familie, aktiv) VALUES (?, ?, ?)",
            (m.bezeichnung.strip(), int(m.ist_familie), int(m.aktiv)),
        )
        m.id = cur.lastrowid
        sess.log("Mitgliedsart angelegt", "mitgliedsart", m.id, m.bezeichnung)
    else:
        sess.conn.execute(
            "UPDATE mitgliedsart SET bezeichnung=?, ist_familie=?, aktiv=? WHERE id=?",
            (m.bezeichnung.strip(), int(m.ist_familie), int(m.aktiv), m.id),
        )
        sess.log("Mitgliedsart geändert", "mitgliedsart", m.id, m.bezeichnung)
    return m.id


@dataclass
class Beitragssatz:
    id: int | None
    mitgliedsart_id: int
    gueltig_ab_jahr: int
    betrag_cent: int


def beitragssaetze(sess: Session, mitgliedsart_id: int | None = None) -> list[Beitragssatz]:
    sql = "SELECT * FROM beitragssatz"
    args: tuple = ()
    if mitgliedsart_id is not None:
        sql += " WHERE mitgliedsart_id=?"
        args = (mitgliedsart_id,)
    sql += " ORDER BY mitgliedsart_id, gueltig_ab_jahr"
    return [
        Beitragssatz(r["id"], r["mitgliedsart_id"], r["gueltig_ab_jahr"], r["betrag_cent"])
        for r in sess.conn.execute(sql, args)
    ]


def set_beitragssatz(sess: Session, mitgliedsart_id: int, ab_jahr: int, betrag_cent: int) -> None:
    _require_master(sess)
    if betrag_cent < 0:
        raise ValueError("Der Beitrag darf nicht negativ sein")
    sess.conn.execute(
        """INSERT INTO beitragssatz (mitgliedsart_id, gueltig_ab_jahr, betrag_cent) VALUES (?, ?, ?)
           ON CONFLICT (mitgliedsart_id, gueltig_ab_jahr) DO UPDATE SET betrag_cent=excluded.betrag_cent""",
        (mitgliedsart_id, ab_jahr, betrag_cent),
    )
    sess.log("Beitragssatz gesetzt", "beitragssatz", mitgliedsart_id, f"ab {ab_jahr}: {util.cent_to_str(betrag_cent)}")


def delete_beitragssatz(sess: Session, satz_id: int) -> None:
    _require_master(sess)
    sess.conn.execute("DELETE FROM beitragssatz WHERE id=?", (satz_id,))
    sess.log("Beitragssatz gelöscht", "beitragssatz", satz_id)


def beitrag_fuer(sess: Session, mitgliedsart_id: int, jahr: int) -> int | None:
    """Gültiger Beitrag (Cent) für eine Mitgliedsart in einem Jahr."""
    row = sess.conn.execute(
        """SELECT betrag_cent FROM beitragssatz WHERE mitgliedsart_id=? AND gueltig_ab_jahr<=?
           ORDER BY gueltig_ab_jahr DESC LIMIT 1""",
        (mitgliedsart_id, jahr),
    ).fetchone()
    return row[0] if row else None


# ----------------------------------------------------------------- Kategorien


@dataclass
class Kategorie:
    id: int | None
    bezeichnung: str
    aktiv: bool = True
    zaehlt_freikarte: bool = True


def kategorien(sess: Session, nur_aktive: bool = False) -> list[Kategorie]:
    sql = "SELECT * FROM kategorie"
    if nur_aktive:
        sql += " WHERE aktiv=1"
    sql += " ORDER BY bezeichnung"
    return [
        Kategorie(r["id"], r["bezeichnung"], bool(r["aktiv"]), bool(r["zaehlt_freikarte"]))
        for r in sess.conn.execute(sql)
    ]


def save_kategorie(sess: Session, k: Kategorie) -> int:
    _require_master(sess)
    if not k.bezeichnung.strip():
        raise ValueError("Bezeichnung fehlt")
    if k.id is None:
        cur = sess.conn.execute(
            "INSERT INTO kategorie (bezeichnung, aktiv, zaehlt_freikarte) VALUES (?, ?, ?)",
            (k.bezeichnung.strip(), int(k.aktiv), int(k.zaehlt_freikarte)),
        )
        k.id = cur.lastrowid
        sess.log("Kategorie angelegt", "kategorie", k.id, k.bezeichnung)
    else:
        sess.conn.execute(
            "UPDATE kategorie SET bezeichnung=?, aktiv=?, zaehlt_freikarte=? WHERE id=?",
            (k.bezeichnung.strip(), int(k.aktiv), int(k.zaehlt_freikarte), k.id),
        )
        sess.log("Kategorie geändert", "kategorie", k.id, k.bezeichnung)
    return k.id
