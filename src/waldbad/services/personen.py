"""Personen (Vereinsmitglieder und sonstige Personen) und Familien."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from datetime import date

from ..core.session import Session, SessionError
from . import stammdaten, util

BANK_FIELDS = ("iban", "bic", "mandatsreferenz")


@dataclass
class Person:
    id: int | None = None
    nachname: str = ""
    vorname: str = ""
    organisation: str = ""
    geschlecht_id: int | None = None
    anrede_id: int | None = None
    anschrift: str = ""
    plz: str = ""
    ort: str = ""
    ortsteil: str = ""
    festnetz: str = ""
    mobil: str = ""
    whatsapp: bool = False
    email_privat: str = ""
    email_geschaeftlich: str = ""
    geburtsdatum: date | None = None
    ist_mitglied: bool = True
    eintrittsdatum: date | None = None
    austrittsdatum: date | None = None
    mitgliedsart_id: int | None = None
    familie_id: int | None = None
    oberhaupt: bool = False
    bemerkung: str = ""
    iban: str | None = None
    bic: str | None = None
    mandatsreferenz: str | None = None
    sepa_mandat: bool = False
    sepa_mandat_datum: date | None = None
    geloescht_am: date | None = None
    bank_lesbar: bool = field(default=True, compare=False)

    @property
    def anzeigename(self) -> str:
        return anzeigename(self.nachname, self.vorname, self.organisation)

    def ist_aktiv(self, stichtag: date | None = None) -> bool:
        stichtag = stichtag or date.today()
        if not self.ist_mitglied:
            return False
        if self.eintrittsdatum and self.eintrittsdatum > stichtag:
            return False
        return self.austrittsdatum is None or self.austrittsdatum > stichtag

    @property
    def email(self) -> str:
        return self.email_privat or self.email_geschaeftlich


def anzeigename(nachname: str, vorname: str, organisation: str = "") -> str:
    if nachname and vorname:
        return f"{nachname}, {vorname}"
    return nachname or vorname or organisation or "(ohne Namen)"


_DATE_FIELDS = {"geburtsdatum", "eintrittsdatum", "austrittsdatum", "sepa_mandat_datum", "geloescht_am"}
_BOOL_FIELDS = {"whatsapp", "ist_mitglied", "oberhaupt", "sepa_mandat"}


def _from_row(sess: Session, r) -> Person:
    p = Person()
    for f in fields(Person):
        name = f.name
        if name in BANK_FIELDS or name == "bank_lesbar":
            continue
        value = r[name]
        if name in _DATE_FIELDS:
            value = util.parse_date(value)
        elif name in _BOOL_FIELDS:
            value = bool(value)
        elif value is None and f.type == "str":
            value = ""
        setattr(p, name, value)
    p.bank_lesbar = sess.keys.bank_key is not None
    if p.bank_lesbar:
        p.iban = sess.dec(r["iban_enc"], "iban")
        p.bic = sess.dec(r["bic_enc"], "bic")
        p.mandatsreferenz = sess.dec(r["mandatsreferenz_enc"], "mandatsreferenz")
    return p


def get_person(sess: Session, person_id: int) -> Person:
    r = sess.conn.execute("SELECT * FROM person WHERE id=?", (person_id,)).fetchone()
    if r is None:
        raise KeyError(f"Person {person_id} nicht gefunden")
    return _from_row(sess, r)


@dataclass
class PersonZeile:
    id: int
    name: str
    vorname: str
    nachname: str
    ort: str
    telefon: str
    email: str
    geburtsdatum: date | None
    eintrittsdatum: date | None
    austrittsdatum: date | None
    mitgliedsart: str
    familie: str
    ist_mitglied: bool
    sepa_mandat: bool
    geloescht: bool

    def status(self, stichtag: date) -> str:
        if self.geloescht:
            return "gelöscht"
        if not self.ist_mitglied:
            return "sonstige Person"
        if self.eintrittsdatum and self.eintrittsdatum > stichtag:
            return "künftig"
        if self.austrittsdatum and self.austrittsdatum <= stichtag:
            return "ausgetreten"
        return "aktiv"


FILTER = ("aktiv", "ausgetreten", "sonstige", "alle")


def list_personen(
    sess: Session,
    filter: str = "aktiv",
    suche: str = "",
    stichtag: date | None = None,
    mitgliedsart_id: int | None = None,
    familie_id: int | None = None,
) -> list[PersonZeile]:
    stichtag = stichtag or date.today()
    s = stichtag.isoformat()
    where = []
    args: list = []
    if filter == "aktiv":
        where.append(
            "p.ist_mitglied=1 AND p.geloescht_am IS NULL AND (p.eintrittsdatum IS NULL OR p.eintrittsdatum<=?) "
            "AND (p.austrittsdatum IS NULL OR p.austrittsdatum>?)"
        )
        args += [s, s]
    elif filter == "ausgetreten":
        where.append("p.ist_mitglied=1 AND p.austrittsdatum IS NOT NULL AND p.austrittsdatum<=?")
        args.append(s)
    elif filter == "sonstige":
        where.append("p.ist_mitglied=0")
    if suche.strip():
        like = f"%{suche.strip().lower()}%"
        where.append(
            "(lower(p.nachname) LIKE ? OR lower(p.vorname) LIKE ? OR lower(p.organisation) LIKE ? "
            "OR lower(p.ort) LIKE ? OR lower(p.email_privat) LIKE ? OR lower(p.email_geschaeftlich) LIKE ? "
            "OR lower(coalesce(f.name,'')) LIKE ?)"
        )
        args += [like] * 7
    if mitgliedsart_id is not None:
        where.append("p.mitgliedsart_id=?")
        args.append(mitgliedsart_id)
    if familie_id is not None:
        where.append("p.familie_id=?")
        args.append(familie_id)
    sql = (
        "SELECT p.*, coalesce(m.bezeichnung,'') AS art, coalesce(f.name,'') AS fam FROM person p "
        "LEFT JOIN mitgliedsart m ON m.id=p.mitgliedsart_id LEFT JOIN familie f ON f.id=p.familie_id"
    )
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY lower(p.nachname), lower(p.vorname), lower(p.organisation)"
    result = []
    for r in sess.conn.execute(sql, args):
        result.append(
            PersonZeile(
                id=r["id"],
                name=anzeigename(r["nachname"], r["vorname"], r["organisation"]),
                vorname=r["vorname"],
                nachname=r["nachname"],
                ort=r["ort"],
                telefon=r["mobil"] or r["festnetz"],
                email=r["email_privat"] or r["email_geschaeftlich"],
                geburtsdatum=util.parse_date(r["geburtsdatum"]),
                eintrittsdatum=util.parse_date(r["eintrittsdatum"]),
                austrittsdatum=util.parse_date(r["austrittsdatum"]),
                mitgliedsart=r["art"],
                familie=r["fam"],
                ist_mitglied=bool(r["ist_mitglied"]),
                sepa_mandat=bool(r["sepa_mandat"]),
                geloescht=r["geloescht_am"] is not None,
            )
        )
    return result


def validate(sess: Session, p: Person) -> list[str]:
    errors = []
    if not (p.nachname.strip() or p.organisation.strip()):
        errors.append("Nachname oder Organisation muss angegeben werden.")
    for label, mail in (("private", p.email_privat), ("geschäftliche", p.email_geschaeftlich)):
        if mail.strip() and not util.email_valid(mail):
            errors.append(f"Die {label} E-Mail-Adresse ist ungültig.")
    if p.eintrittsdatum and p.austrittsdatum and p.austrittsdatum < p.eintrittsdatum:
        errors.append("Das Austrittsdatum liegt vor dem Eintrittsdatum.")
    if p.geburtsdatum and p.geburtsdatum > date.today():
        errors.append("Das Geburtsdatum liegt in der Zukunft.")
    if p.ist_mitglied and p.mitgliedsart_id is None:
        errors.append("Für Vereinsmitglieder muss eine Mitgliedsart gewählt werden.")
    if p.oberhaupt and p.familie_id is None:
        errors.append("Ein Familienoberhaupt muss einer Familie zugeordnet sein.")
    if p.bank_lesbar:
        if p.iban and not util.iban_valid(p.iban):
            errors.append("Die IBAN ist ungültig (Prüfziffer oder Länge stimmt nicht).")
        if p.bic and not util.bic_valid(p.bic):
            errors.append("Die BIC ist ungültig.")
        if p.sepa_mandat:
            if not p.iban:
                errors.append("Für ein SEPA-Mandat wird eine IBAN benötigt.")
            if not p.mandatsreferenz:
                errors.append("Für ein SEPA-Mandat wird eine Mandatsreferenz benötigt.")
            if not p.sepa_mandat_datum:
                errors.append("Für ein SEPA-Mandat wird das Datum der Unterschrift benötigt.")
        if p.mandatsreferenz:
            ref = p.mandatsreferenz.strip()
            if len(ref) > 35 or util.sepa_text(ref, 35) != ref or " " in ref:
                errors.append("Die Mandatsreferenz darf höchstens 35 Zeichen ohne Leer- und Sonderzeichen haben.")
            elif _mandatsreferenz_vergeben(sess, ref, p.id):
                errors.append("Diese Mandatsreferenz ist bereits vergeben.")
    return errors


def _mandatsreferenz_vergeben(sess: Session, ref: str, own_id: int | None) -> bool:
    for r in sess.conn.execute("SELECT id, mandatsreferenz_enc FROM person WHERE mandatsreferenz_enc IS NOT NULL"):
        if r["id"] != own_id and sess.dec(r["mandatsreferenz_enc"], "mandatsreferenz") == ref:
            return True
    return False


def naechste_mandatsreferenz(sess: Session) -> str:
    praefix = stammdaten.get_setting(sess, "mandatsreferenz_praefix", "WBV") or "WBV"
    hoechste = 0
    for r in sess.conn.execute("SELECT mandatsreferenz_enc FROM person WHERE mandatsreferenz_enc IS NOT NULL"):
        ref = sess.dec(r[0], "mandatsreferenz") or ""
        if ref.startswith(praefix + "-"):
            try:
                hoechste = max(hoechste, int(ref[len(praefix) + 1 :]))
            except ValueError:
                pass
    return f"{praefix}-{hoechste + 1:05d}"


def save_person(sess: Session, p: Person) -> int:
    sess.require_writable()
    if p.geloescht_am is not None:
        raise SessionError("Gelöschte Personen können nicht mehr bearbeitet werden")
    errors = validate(sess, p)
    if errors:
        raise ValueError("\n".join(errors))
    values = {
        "nachname": p.nachname.strip(),
        "vorname": p.vorname.strip(),
        "organisation": p.organisation.strip(),
        "geschlecht_id": p.geschlecht_id,
        "anrede_id": p.anrede_id,
        "anschrift": p.anschrift.strip(),
        "plz": p.plz.strip(),
        "ort": p.ort.strip(),
        "ortsteil": p.ortsteil.strip(),
        "festnetz": p.festnetz.strip(),
        "mobil": p.mobil.strip(),
        "whatsapp": int(p.whatsapp),
        "email_privat": p.email_privat.strip(),
        "email_geschaeftlich": p.email_geschaeftlich.strip(),
        "geburtsdatum": util.iso(p.geburtsdatum),
        "ist_mitglied": int(p.ist_mitglied),
        "eintrittsdatum": util.iso(p.eintrittsdatum),
        "austrittsdatum": util.iso(p.austrittsdatum),
        "mitgliedsart_id": p.mitgliedsart_id,
        "familie_id": p.familie_id,
        "oberhaupt": int(p.oberhaupt and p.familie_id is not None),
        "bemerkung": p.bemerkung.strip(),
    }
    if p.bank_lesbar and sess.keys.bank_key is not None:
        values.update(
            {
                "iban_enc": sess.enc(util.normalize_iban(p.iban), "iban"),
                "bic_enc": sess.enc((p.bic or "").replace(" ", "").upper(), "bic"),
                "mandatsreferenz_enc": sess.enc((p.mandatsreferenz or "").strip(), "mandatsreferenz"),
                "sepa_mandat": int(p.sepa_mandat),
                "sepa_mandat_datum": util.iso(p.sepa_mandat_datum),
            }
        )
    cols = list(values)
    if p.id is None:
        cur = sess.conn.execute(
            f"INSERT INTO person ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
            [values[c] for c in cols],
        )
        p.id = cur.lastrowid
        sess.log("Person angelegt", "person", p.id, p.anzeigename)
    else:
        sets = ", ".join(f"{c}=?" for c in cols)
        sess.conn.execute(
            f"UPDATE person SET {sets}, geaendert_am=datetime('now','localtime') WHERE id=?",
            [values[c] for c in cols] + [p.id],
        )
        sess.log("Person geändert", "person", p.id, p.anzeigename)
    if p.oberhaupt and p.familie_id is not None:
        sess.conn.execute(
            "UPDATE person SET oberhaupt=0 WHERE familie_id=? AND id<>?", (p.familie_id, p.id)
        )
    return p.id


def delete_person(sess: Session, person_id: int) -> None:
    """Löscht eine Person vollständig. Nur ohne Beitragseinträge möglich."""
    sess.require_writable()
    if not sess.role.may_delete_persons:
        raise SessionError("Keine Berechtigung zum Löschen")
    n = sess.conn.execute("SELECT count(*) FROM beitrag WHERE person_id=?", (person_id,)).fetchone()[0]
    if n:
        raise SessionError(
            "Für diese Person gibt es Beitragseinträge. Sie kann nur über die Löschfrist "
            "(persönliche Daten entfernen) gelöscht werden."
        )
    name = get_person(sess, person_id).anzeigename
    sess.conn.execute("DELETE FROM person WHERE id=?", (person_id,))
    sess.log("Person gelöscht", "person", person_id, name)


# ----------------------------------------------------------------- Löschfristen


def loeschkandidaten(sess: Session, heute: date | None = None) -> list[Person]:
    """Ausgetretene Mitglieder, deren Löschfrist abgelaufen ist."""
    heute = heute or date.today()
    monate = stammdaten.get_int_setting(sess, "loeschfrist_monate", 1)
    result = []
    for r in sess.conn.execute(
        "SELECT * FROM person WHERE geloescht_am IS NULL AND austrittsdatum IS NOT NULL ORDER BY austrittsdatum"
    ):
        austritt = util.parse_date(r["austrittsdatum"])
        if util.add_months(austritt, monate) <= heute:
            result.append(_from_row(sess, r))
    return result


def persoenliche_daten_loeschen(sess: Session, person_id: int) -> None:
    """Entfernt alle persönlichen Daten. Erhalten bleiben Name, Vorname, Mitgliedsart,
    Eintritts- und Austrittsdatum sowie Beitragseinträge und Arbeitseinsätze."""
    sess.require_writable()
    if not sess.role.may_delete_persons:
        raise SessionError("Keine Berechtigung zum Löschen")
    p = get_person(sess, person_id)
    sess.conn.execute(
        """UPDATE person SET organisation='', geschlecht_id=NULL, anrede_id=NULL, anschrift='', plz='',
           ort='', ortsteil='', festnetz='', mobil='', whatsapp=0, email_privat='', email_geschaeftlich='',
           geburtsdatum=NULL, familie_id=NULL, oberhaupt=0, bemerkung='', iban_enc=NULL, bic_enc=NULL,
           mandatsreferenz_enc=NULL, sepa_mandat=0, sepa_mandat_datum=NULL,
           geloescht_am=date('now','localtime'), geaendert_am=datetime('now','localtime') WHERE id=?""",
        (person_id,),
    )
    sess.log("Persönliche Daten gelöscht (Löschfrist)", "person", person_id, p.anzeigename)


# ----------------------------------------------------------------- Familien


@dataclass
class Familie:
    id: int | None
    name: str
    bemerkung: str = ""


def familien(sess: Session) -> list[Familie]:
    return [
        Familie(r["id"], r["name"], r["bemerkung"])
        for r in sess.conn.execute("SELECT * FROM familie ORDER BY lower(name)")
    ]


def save_familie(sess: Session, f: Familie) -> int:
    sess.require_writable()
    if not f.name.strip():
        raise ValueError("Der Name der Familie fehlt")
    if f.id is None:
        f.id = sess.conn.execute(
            "INSERT INTO familie (name, bemerkung) VALUES (?, ?)", (f.name.strip(), f.bemerkung)
        ).lastrowid
        sess.log("Familie angelegt", "familie", f.id, f.name)
    else:
        sess.conn.execute("UPDATE familie SET name=?, bemerkung=? WHERE id=?", (f.name.strip(), f.bemerkung, f.id))
        sess.log("Familie geändert", "familie", f.id, f.name)
    return f.id


def delete_familie(sess: Session, familie_id: int) -> None:
    sess.require_writable()
    n = sess.conn.execute("SELECT count(*) FROM person WHERE familie_id=?", (familie_id,)).fetchone()[0]
    if n:
        raise SessionError("Die Familie hat noch Mitglieder und kann nicht gelöscht werden")
    sess.conn.execute("DELETE FROM familie WHERE id=?", (familie_id,))
    sess.log("Familie gelöscht", "familie", familie_id)


@dataclass
class FamilienHinweis:
    person_id: int
    name: str
    familie: str
    alter: int


def familien_pruefung(sess: Session, stichtag: date | None = None) -> list[FamilienHinweis]:
    """Familienmitglieder (nicht Oberhaupt), die am Stichtag älter als die Altersgrenze sind."""
    stichtag = stichtag or date.today()
    grenze = stammdaten.get_int_setting(sess, "familie_max_alter", 18)
    result = []
    rows =sess.conn.execute(
        """SELECT p.id, p.nachname, p.vorname, p.organisation, p.geburtsdatum, f.name AS fam
           FROM person p JOIN familie f ON f.id=p.familie_id
           JOIN mitgliedsart m ON m.id=p.mitgliedsart_id
           WHERE m.ist_familie=1 AND p.oberhaupt=0 AND p.ist_mitglied=1 AND p.geloescht_am IS NULL
             AND p.geburtsdatum IS NOT NULL
             AND (p.austrittsdatum IS NULL OR p.austrittsdatum>?)
           ORDER BY lower(f.name), lower(p.vorname)""",
        (stichtag.isoformat(),),
    )
    for r in rows:
        alter = util.age_on(util.parse_date(r["geburtsdatum"]), stichtag)
        if alter is not None and alter > grenze:
            result.append(
                FamilienHinweis(r["id"], anzeigename(r["nachname"], r["vorname"], r["organisation"]), r["fam"], alter)
            )
    return result
