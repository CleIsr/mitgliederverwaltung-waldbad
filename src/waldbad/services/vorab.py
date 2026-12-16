"""Vorabankündigung (Pre-Notification) der SEPA-Lastschrift per Brief oder E-Mail."""

from __future__ import annotations

import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

from ..core.session import Session
from . import pdf, stammdaten, util
from .sepa import Posten, Vorschau

BETREFF = "Vorabankündigung SEPA-Lastschrift Mitgliedsbeitrag {jahr}"


def briefanrede(p: Posten, nachname: str | None = None) -> str:
    if p.anrede:
        name = nachname if nachname is not None else p.name.split(" ")[-1]
        return f"{p.anrede} {name},"
    return f"Guten Tag {p.name},"


def text(p: Posten, v: Vorschau, verein: stammdaten.Verein) -> str:
    absatz = [
        briefanrede(p),
        (
            f"wir ziehen den Mitgliedsbeitrag {p.jahr} in Höhe von {util.cent_to_str(p.betrag_cent)} "
            f"am {util.de(v.faelligkeit)} per SEPA-Lastschrift von Ihrem Konto "
            f"{util.mask_iban(p.iban)} ein. Bitte sorgen Sie für ausreichende Deckung."
        ),
        (
            f"Mandatsreferenz: {p.mandatsreferenz}\n"
            f"Gläubiger-Identifikationsnummer: {verein.glaeubiger_id}\n"
            f"Verwendungszweck: {p.verwendungszweck}"
        ),
        "Vielen Dank für Ihre Unterstützung!",
        f"Mit freundlichen Grüßen\n{verein.name}",
    ]
    return "\n\n".join(absatz)


def briefe_pdf(sess: Session, v: Vorschau, path: Path) -> Path:
    verein = stammdaten.get_verein(sess)
    absender = [verein.name, verein.anschrift, f"{verein.plz} {verein.ort}".strip()]
    briefe = []
    for p in v.posten:
        adresse = [p.name, p.anschrift, f"{p.plz} {p.ort}".strip()]
        briefe.append(([a for a in adresse if a], BETREFF.format(jahr=p.jahr), text(p, v, verein)))
    return pdf.briefe_pdf(briefe, absender, path, ort=verein.ort, titel="Vorabankündigung SEPA-Lastschrift")


@dataclass
class Versandergebnis:
    gesendet: list[str]
    fehler: list[str]
    ohne_email: list[str]


def emails_senden(sess: Session, v: Vorschau, smtp_factory=None) -> Versandergebnis:
    """Sendet die Vorabankündigung an alle Posten mit E-Mail-Adresse.

    ``smtp_factory`` ist nur für Tests gedacht; normalerweise wird der in
    den Vereinsdaten hinterlegte SMTP-Server verwendet.
    """
    verein = stammdaten.get_verein(sess)
    if not (verein.smtp_host and verein.smtp_absender):
        raise ValueError("In den Vereinsdaten ist kein E-Mail-Konto (SMTP) hinterlegt")
    ergebnis = Versandergebnis([], [], [])
    mit_mail = [p for p in v.posten if p.email]
    ergebnis.ohne_email = [p.name for p in v.posten if not p.email]
    if not mit_mail:
        return ergebnis

    if smtp_factory is None:
        def smtp_factory():
            if verein.smtp_port == 465:
                return smtplib.SMTP_SSL(verein.smtp_host, verein.smtp_port, context=ssl.create_default_context(),
                                        timeout=30)
            s = smtplib.SMTP(verein.smtp_host, verein.smtp_port, timeout=30)
            if verein.smtp_tls:
                s.starttls(context=ssl.create_default_context())
            return s

    with smtp_factory() as smtp:
        if verein.smtp_user:
            smtp.login(verein.smtp_user, verein.smtp_pass or "")
        for p in mit_mail:
            msg = EmailMessage()
            msg["From"] = f"{verein.name} <{verein.smtp_absender}>" if verein.name else verein.smtp_absender
            msg["To"] = p.email
            msg["Subject"] = BETREFF.format(jahr=p.jahr)
            msg["Date"] = formatdate(localtime=True)
            msg["Message-ID"] = make_msgid()
            msg.set_content(text(p, v, verein))
            try:
                smtp.send_message(msg)
                ergebnis.gesendet.append(p.name)
            except smtplib.SMTPException as exc:
                ergebnis.fehler.append(f"{p.name}: {exc}")
    sess.log("Vorabankündigung per E-Mail", "sepa", None,
             f"{len(ergebnis.gesendet)} gesendet, {len(ergebnis.fehler)} Fehler")
    return ergebnis
