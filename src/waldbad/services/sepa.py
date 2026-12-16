"""SEPA-Basislastschrift (CORE) im Format pain.008.001.08.

Die Datei wird gegen das offizielle ISO-20022-Schema geprüft
(``resources/pain.008.001.08.xsd``). Zusätzlich werden die Regeln der
Deutschen Kreditwirtschaft beachtet: nur der SEPA-Zeichensatz, Betrag in
EUR, Mandatsreferenz höchstens 35 Zeichen, Verwendungszweck höchstens 140
Zeichen. Als Sequenztyp wird RCUR verwendet; er ist seit November 2016
auch für Erstlastschriften zulässig.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from importlib import resources
from pathlib import Path

from lxml import etree

from ..core.session import Session, SessionError
from . import beitraege, stammdaten, util
from .personen import anzeigename

NS = "urn:iso:std:iso:20022:tech:xsd:pain.008.001.08"
SEQUENZTYP = "RCUR"
STANDARD_ZWECK = "Mitgliedsbeitrag {jahr} {name}"


@dataclass
class Posten:
    beitrag_id: int
    person_id: int
    name: str
    iban: str
    bic: str
    mandatsreferenz: str
    mandatsdatum: date
    betrag_cent: int
    jahr: int
    verwendungszweck: str
    end_to_end_id: str
    email: str = ""
    anrede: str = ""
    anschrift: str = ""
    plz: str = ""
    ort: str = ""


@dataclass
class Vorschau:
    faelligkeit: date
    posten: list[Posten] = field(default_factory=list)
    ausgelassen: list[str] = field(default_factory=list)
    warnungen: list[str] = field(default_factory=list)

    @property
    def summe_cent(self) -> int:
        return sum(p.betrag_cent for p in self.posten)


def _require(sess: Session) -> None:
    if not sess.role.manages_contributions or sess.keys.bank_key is None:
        raise SessionError("Nur Kassierer und Administrator können Lastschriften erzeugen")


def vorschau(
    sess: Session,
    faelligkeit: date,
    jahr: int | None = None,
    zweck_vorlage: str = STANDARD_ZWECK,
    heute: date | None = None,
) -> Vorschau:
    """Ermittelt alle Beiträge, die per Lastschrift eingezogen werden können."""
    _require(sess)
    heute = heute or date.today()
    v = Vorschau(faelligkeit)
    verein = stammdaten.get_verein(sess)
    if not verein.glaeubiger_id:
        v.warnungen.append("In den Vereinsdaten fehlt die Gläubiger-ID.")
    if not verein.iban:
        v.warnungen.append("In den Vereinsdaten fehlt die IBAN des Vereinskontos.")
    if not (verein.kontoinhaber or verein.name):
        v.warnungen.append("In den Vereinsdaten fehlt der Name des Vereins bzw. Kontoinhabers.")
    if faelligkeit <= heute:
        v.warnungen.append("Das Fälligkeitsdatum muss in der Zukunft liegen.")
    if not util.target_bankarbeitstag(faelligkeit):
        v.warnungen.append(
            "Das Fälligkeitsdatum ist kein Bankarbeitstag (Wochenende oder Feiertag). "
            "Die Bank bucht dann erst am nächsten Bankarbeitstag ab."
        )
    if heute < faelligkeit and (faelligkeit - heute).days < 14:
        v.warnungen.append(
            "Zwischen Vorabankündigung und Fälligkeit sollen in der Regel 14 Kalendertage liegen, "
            "sofern mit den Mitgliedern nichts anderes vereinbart ist."
        )

    sql = (
        "SELECT b.*, p.nachname, p.vorname, p.organisation, p.iban_enc, p.bic_enc, p.mandatsreferenz_enc, "
        "p.sepa_mandat, p.sepa_mandat_datum, p.austrittsdatum, p.geloescht_am, p.email_privat, "
        "p.email_geschaeftlich, p.anschrift, p.plz, p.ort, coalesce(a.text,'') AS anrede "
        "FROM beitrag b JOIN person p ON p.id=b.person_id LEFT JOIN anrede a ON a.id=p.anrede_id "
        "WHERE b.status='offen' AND b.zahlart='lastschrift'"
    )
    args: list = []
    if jahr is not None:
        sql += " AND b.jahr=?"
        args.append(jahr)
    sql += " ORDER BY lower(p.nachname), lower(p.vorname), b.jahr"
    for r in sess.conn.execute(sql, args):
        name = anzeigename(r["nachname"], r["vorname"], r["organisation"])
        if r["geloescht_am"]:
            v.ausgelassen.append(f"{name}: persönliche Daten wurden gelöscht")
            continue
        austritt = util.parse_date(r["austrittsdatum"])
        if austritt and austritt <= faelligkeit:
            v.ausgelassen.append(f"{name}: zum Fälligkeitsdatum ausgetreten")
            continue
        if not r["sepa_mandat"]:
            v.ausgelassen.append(f"{name}: kein SEPA-Mandat")
            continue
        iban = sess.dec(r["iban_enc"], "iban") or ""
        ref = sess.dec(r["mandatsreferenz_enc"], "mandatsreferenz") or ""
        mdatum = util.parse_date(r["sepa_mandat_datum"])
        if not util.iban_valid(iban) or not ref or mdatum is None:
            v.ausgelassen.append(f"{name}: IBAN, Mandatsreferenz oder Mandatsdatum fehlt bzw. ist ungültig")
            continue
        if r["betrag_cent"] <= 0:
            continue
        dbtr_name = f"{r['vorname']} {r['nachname']}".strip() or r["organisation"]
        zweck = zweck_vorlage.format(jahr=r["jahr"], name=dbtr_name, mandat=ref)
        v.posten.append(
            Posten(
                beitrag_id=r["id"],
                person_id=r["person_id"],
                name=dbtr_name,
                iban=util.normalize_iban(iban),
                bic=(sess.dec(r["bic_enc"], "bic") or "").upper(),
                mandatsreferenz=ref,
                mandatsdatum=mdatum,
                betrag_cent=r["betrag_cent"],
                jahr=r["jahr"],
                verwendungszweck=util.sepa_text(zweck, 140),
                end_to_end_id=f"WBV-B{r['jahr']}-{r['id']}",
                email=r["email_privat"] or r["email_geschaeftlich"],
                anrede=r["anrede"],
                anschrift=r["anschrift"],
                plz=r["plz"],
                ort=r["ort"],
            )
        )
    return v


def _el(parent, tag: str, text: str | None = None, **attrs):
    e = etree.SubElement(parent, f"{{{NS}}}{tag}", **attrs)
    if text is not None:
        e.text = text
    return e


def build_xml(sess: Session, v: Vorschau, msg_id: str, erstellt: datetime | None = None) -> bytes:
    if not v.posten:
        raise ValueError("Es gibt keine Beiträge, die eingezogen werden können")
    verein = stammdaten.get_verein(sess)
    if not (verein.glaeubiger_id and verein.iban):
        raise ValueError("Gläubiger-ID und IBAN des Vereins müssen in den Vereinsdaten hinterlegt sein")
    erstellt = erstellt or datetime.now()
    cdtr_name = util.sepa_text(verein.kontoinhaber or verein.name, 70)
    summe = util.cent_to_decimal_str(v.summe_cent)
    anzahl = str(len(v.posten))

    root = etree.Element(f"{{{NS}}}Document", nsmap={None: NS})
    init = _el(root, "CstmrDrctDbtInitn")
    grp = _el(init, "GrpHdr")
    _el(grp, "MsgId", msg_id)
    _el(grp, "CreDtTm", erstellt.strftime("%Y-%m-%dT%H:%M:%S"))
    _el(grp, "NbOfTxs", anzahl)
    _el(grp, "CtrlSum", summe)
    _el(_el(grp, "InitgPty"), "Nm", cdtr_name)

    pmt = _el(init, "PmtInf")
    _el(pmt, "PmtInfId", f"{msg_id}-1"[:35])
    _el(pmt, "PmtMtd", "DD")
    _el(pmt, "NbOfTxs", anzahl)
    _el(pmt, "CtrlSum", summe)
    tp = _el(pmt, "PmtTpInf")
    _el(_el(tp, "SvcLvl"), "Cd", "SEPA")
    _el(_el(tp, "LclInstrm"), "Cd", "CORE")
    _el(tp, "SeqTp", SEQUENZTYP)
    _el(pmt, "ReqdColltnDt", v.faelligkeit.isoformat())
    _el(_el(pmt, "Cdtr"), "Nm", cdtr_name)
    _el(_el(_el(pmt, "CdtrAcct"), "Id"), "IBAN", util.normalize_iban(verein.iban))
    fin = _el(_el(pmt, "CdtrAgt"), "FinInstnId")
    if verein.bic:
        _el(fin, "BICFI", verein.bic)
    else:
        _el(_el(fin, "Othr"), "Id", "NOTPROVIDED")
    _el(pmt, "ChrgBr", "SLEV")
    othr = _el(_el(_el(_el(pmt, "CdtrSchmeId"), "Id"), "PrvtId"), "Othr")
    _el(othr, "Id", verein.glaeubiger_id)
    _el(_el(othr, "SchmeNm"), "Prtry", "SEPA")

    for p in v.posten:
        tx = _el(pmt, "DrctDbtTxInf")
        _el(_el(tx, "PmtId"), "EndToEndId", p.end_to_end_id[:35])
        _el(tx, "InstdAmt", util.cent_to_decimal_str(p.betrag_cent), Ccy="EUR")
        mnd = _el(_el(tx, "DrctDbtTx"), "MndtRltdInf")
        _el(mnd, "MndtId", p.mandatsreferenz)
        _el(mnd, "DtOfSgntr", p.mandatsdatum.isoformat())
        dfin = _el(_el(tx, "DbtrAgt"), "FinInstnId")
        if p.bic:
            _el(dfin, "BICFI", p.bic)
        else:
            _el(_el(dfin, "Othr"), "Id", "NOTPROVIDED")
        _el(_el(tx, "Dbtr"), "Nm", util.sepa_text(p.name, 70))
        _el(_el(_el(tx, "DbtrAcct"), "Id"), "IBAN", p.iban)
        _el(_el(tx, "RmtInf"), "Ustrd", p.verwendungszweck)

    xml = etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)
    validate_xml(xml)
    return xml


_schema: etree.XMLSchema | None = None


def _load_schema() -> etree.XMLSchema:
    global _schema
    if _schema is None:
        xsd = resources.files("waldbad.resources").joinpath("pain.008.001.08.xsd").read_bytes()
        _schema = etree.XMLSchema(etree.fromstring(xsd))
    return _schema


def validate_xml(xml: bytes) -> None:
    schema = _load_schema()
    doc = etree.fromstring(xml)
    if not schema.validate(doc):
        errors = "; ".join(str(e.message) for e in schema.error_log[:5])
        raise ValueError(f"Die SEPA-Datei entspricht nicht dem Schema: {errors}")


@dataclass
class Lauf:
    id: int
    erstellt_am: str
    erstellt_von: str
    faelligkeit: date
    verwendungszweck: str
    msg_id: str
    anzahl: int
    summe_cent: int


def erzeuge_lauf(
    sess: Session, v: Vorschau, zweck_vorlage: str = STANDARD_ZWECK, jetzt: datetime | None = None
) -> tuple[Lauf, bytes]:
    """Erzeugt die XML-Datei, speichert den Lauf und setzt die Beiträge auf „bezahlt“."""
    _require(sess)
    sess.require_writable()
    jetzt = jetzt or datetime.now()
    msg_id = f"WBV{jetzt.strftime('%Y%m%d%H%M%S')}"
    n = 1
    while sess.conn.execute("SELECT 1 FROM sepa_lauf WHERE msg_id=?", (msg_id,)).fetchone():
        n += 1
        msg_id = f"WBV{jetzt.strftime('%Y%m%d%H%M%S')}{n}"
    xml = build_xml(sess, v, msg_id, jetzt)
    lauf_id = sess.conn.execute(
        "INSERT INTO sepa_lauf (erstellt_am, erstellt_von, faelligkeit, verwendungszweck, msg_id, anzahl, "
        "summe_cent, xml) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            jetzt.isoformat(timespec="seconds"),
            sess.display_name,
            v.faelligkeit.isoformat(),
            zweck_vorlage,
            msg_id,
            len(v.posten),
            v.summe_cent,
            xml,
        ),
    ).lastrowid
    for p in v.posten:
        sess.conn.execute(
            "UPDATE beitrag SET status='bezahlt', zahlart='lastschrift', zahlungsdatum=?, sepa_lauf_id=? WHERE id=?",
            (v.faelligkeit.isoformat(), lauf_id, p.beitrag_id),
        )
    sess.log(
        "SEPA-Lastschrift erzeugt", "sepa_lauf", lauf_id,
        f"{len(v.posten)} Lastschriften, {util.cent_to_str(v.summe_cent)}, fällig {util.de(v.faelligkeit)}",
    )
    return get_lauf(sess, lauf_id), xml


def get_lauf(sess: Session, lauf_id: int) -> Lauf:
    r = sess.conn.execute("SELECT * FROM sepa_lauf WHERE id=?", (lauf_id,)).fetchone()
    return Lauf(
        r["id"], r["erstellt_am"], r["erstellt_von"], util.parse_date(r["faelligkeit"]), r["verwendungszweck"],
        r["msg_id"], r["anzahl"], r["summe_cent"],
    )


def laeufe(sess: Session) -> list[Lauf]:
    return [get_lauf(sess, r[0]) for r in sess.conn.execute("SELECT id FROM sepa_lauf ORDER BY id DESC")]


def lauf_xml(sess: Session, lauf_id: int) -> bytes:
    _require(sess)
    return sess.conn.execute("SELECT xml FROM sepa_lauf WHERE id=?", (lauf_id,)).fetchone()[0]


def ruecklastschrift(sess: Session, beitrag_id: int) -> None:
    """Markiert einen eingezogenen Beitrag als zurückgebucht (gilt wieder als offen)."""
    beitraege.set_status(sess, [beitrag_id], "zurueckgebucht")


def save_xml(xml: bytes, path: Path) -> None:
    Path(path).write_bytes(xml)
