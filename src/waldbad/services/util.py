"""Hilfsfunktionen für Datum, Geld und Prüfungen."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# ----------------------------------------------------------------- Datum


def parse_date(value: str | date | None) -> date | None:
    """Akzeptiert ISO (2024-03-01) und deutsches Format (01.03.2024)."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    value = value.strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Ungültiges Datum: {value}")


def iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def de(d: str | date | None) -> str:
    d = parse_date(d) if not isinstance(d, date) else d
    return d.strftime("%d.%m.%Y") if d else ""


def parse_time(value: str | time) -> time:
    if isinstance(value, time):
        return value
    value = value.strip()
    for fmt in ("%H:%M", "%H:%M:%S", "%H.%M"):
        try:
            return datetime.strptime(value, fmt).time()
        except ValueError:
            continue
    raise ValueError(f"Ungültige Uhrzeit: {value}")


def age_on(birth: date | None, stichtag: date) -> int | None:
    """Alter in vollen Jahren am Stichtag (taggenau)."""
    if birth is None:
        return None
    years = stichtag.year - birth.year
    if (stichtag.month, stichtag.day) < (birth.month, birth.day):
        years -= 1
    return years


def full_years_between(start: date | None, end: date) -> int | None:
    return age_on(start, end)


def add_months(d: date, months: int) -> date:
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    # letzter gültiger Tag im Zielmonat
    for day in (d.day, 30, 29, 28):
        try:
            return date(year, month, min(d.day, day))
        except ValueError:
            continue
    raise ValueError("Datum nicht berechenbar")  # pragma: no cover


def ostersonntag(jahr: int) -> date:
    """Ostersonntag nach der Gaußschen Osterformel (Anonymer Gregorianischer Algorithmus)."""
    a = jahr % 19
    b, c = divmod(jahr, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741
    m = (a + 11 * h + 22 * l) // 451
    monat, tag = divmod(h + l - 7 * m + 114, 31)
    return date(jahr, monat, tag + 1)


def target_bankarbeitstag(d: date) -> bool:
    """TARGET2-Geschäftstag: kein Wochenende, nicht Neujahr, Karfreitag, Ostermontag,
    1. Mai, 25. und 26. Dezember."""
    if d.weekday() >= 5:
        return False
    ostern = ostersonntag(d.year)
    feiertage = {
        date(d.year, 1, 1), ostern - timedelta(days=2), ostern + timedelta(days=1), date(d.year, 5, 1),
        date(d.year, 12, 25), date(d.year, 12, 26),
    }
    return d not in feiertage


# ----------------------------------------------------------------- Geld


def cent_to_str(cent: int | None, with_symbol: bool = True) -> str:
    if cent is None:
        return ""
    sign = "-" if cent < 0 else ""
    cent = abs(cent)
    euros, rest = divmod(cent, 100)
    euro_str = f"{euros:,}".replace(",", ".")
    s = f"{sign}{euro_str},{rest:02d}"
    return f"{s} €" if with_symbol else s


def str_to_cent(text: str) -> int:
    t = text.strip().replace("€", "").replace(" ", "")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        value = Decimal(t)
    except InvalidOperation as exc:
        raise ValueError(f"Ungültiger Betrag: {text}") from exc
    return int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def cent_to_decimal_str(cent: int) -> str:
    """Betrag für SEPA-XML (Punkt als Dezimaltrenner, zwei Nachkommastellen)."""
    return f"{cent // 100}.{cent % 100:02d}"


# ----------------------------------------------------------------- Prüfungen

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_BIC_RE = re.compile(r"^[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?$")
_IBAN_LENGTHS = {
    "AT": 20, "BE": 16, "CH": 21, "CZ": 24, "DE": 22, "DK": 18, "ES": 24, "FI": 18,
    "FR": 27, "GB": 22, "IE": 22, "IT": 27, "LI": 21, "LU": 20, "NL": 18, "NO": 15,
    "PL": 28, "PT": 25, "SE": 24, "SK": 24, "SI": 19, "HU": 28, "HR": 21, "GR": 27,
}


def normalize_iban(iban: str | None) -> str:
    return re.sub(r"\s+", "", iban or "").upper()


def format_iban(iban: str | None) -> str:
    n = normalize_iban(iban)
    return " ".join(n[i : i + 4] for i in range(0, len(n), 4))


def mask_iban(iban: str | None) -> str:
    n = normalize_iban(iban)
    if len(n) < 8:
        return n
    return f"{n[:4]} **** **** {n[-4:]}"


def iban_valid(iban: str | None) -> bool:
    n = normalize_iban(iban)
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", n):
        return False
    expected = _IBAN_LENGTHS.get(n[:2])
    if expected is not None and len(n) != expected:
        return False
    rearranged = n[4:] + n[:4]
    digits = "".join(str(int(ch, 36)) for ch in rearranged)
    return int(digits) % 97 == 1


def bic_valid(bic: str | None) -> bool:
    return bool(_BIC_RE.fullmatch((bic or "").replace(" ", "").upper()))


def email_valid(email: str | None) -> bool:
    return bool(_EMAIL_RE.fullmatch((email or "").strip()))


def creditor_id_valid(cid: str | None) -> bool:
    """Prüft eine SEPA-Gläubiger-Identifikationsnummer (z. B. DE98ZZZ09999999999)."""
    n = re.sub(r"\s+", "", cid or "").upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{3}[A-Z0-9]{1,28}", n):
        return False
    national = n[7:]
    rearranged = national + n[:2] + n[2:4]
    digits = "".join(str(int(ch, 36)) for ch in rearranged)
    return int(digits) % 97 == 1


# SEPA erlaubt nur einen eingeschränkten Zeichensatz (DK-Zeichensatz, inkl. Umlaute)
_SEPA_REPLACE = {"&": "+", "´": "'", "`": "'", "\n": " ", "\r": " ", "\t": " "}
_SEPA_ALLOWED = re.compile(r"[^A-Za-z0-9/\-?:().,'+ ÄÖÜäöüß]")


def sepa_text(text: str, max_len: int) -> str:
    for k, v in _SEPA_REPLACE.items():
        text = text.replace(k, v)
    text = _SEPA_ALLOWED.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_len]
