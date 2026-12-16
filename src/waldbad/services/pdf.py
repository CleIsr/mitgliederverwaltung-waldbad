"""PDF-Ausgabe von Berichten, Abfragebögen und Briefen (ReportLab)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .berichte import Bericht

_styles = getSampleStyleSheet()
TITEL = ParagraphStyle("Titel", parent=_styles["Title"], fontSize=16, leading=20, spaceAfter=2, alignment=0)
UNTER = ParagraphStyle("Unter", parent=_styles["Normal"], fontSize=9, textColor=colors.HexColor("#555555"))
GRUPPE = ParagraphStyle("Gruppe", parent=_styles["Heading3"], fontSize=11, spaceBefore=8, spaceAfter=3)
ZELLE = ParagraphStyle("Zelle", parent=_styles["Normal"], fontSize=8.5, leading=10.5)
ZELLE_R = ParagraphStyle("ZelleR", parent=ZELLE, alignment=TA_RIGHT)
KOPF = ParagraphStyle("Kopf", parent=ZELLE, fontName="Helvetica-Bold")
KOPF_R = ParagraphStyle("KopfR", parent=KOPF, alignment=TA_RIGHT)
TEXT = ParagraphStyle("Text", parent=_styles["Normal"], fontSize=10.5, leading=14)
KLEIN = ParagraphStyle("Klein", parent=_styles["Normal"], fontSize=8, leading=10)

LINIE = colors.HexColor("#BBBBBB")
HINTERGRUND = colors.HexColor("#EEF3F8")


def _p(text: str, style=ZELLE) -> Paragraph:
    return Paragraph(escape(text or ""), style)


def _footer(verein: str):
    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#666666"))
        w, _ = doc.pagesize
        canvas.drawString(doc.leftMargin, 10 * mm, f"{verein} · erstellt am {date.today():%d.%m.%Y}")
        canvas.drawRightString(w - doc.rightMargin, 10 * mm, f"Seite {doc.page}")
        canvas.restoreState()

    return draw


def bericht_pdf(bericht: Bericht, path: Path, verein: str = "") -> Path:
    pagesize = landscape(A4) if bericht.querformat else A4
    doc = SimpleDocTemplate(
        str(path), pagesize=pagesize, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
        bottomMargin=18 * mm, title=bericht.titel, author=verein,
    )
    breite = pagesize[0] - doc.leftMargin - doc.rightMargin
    summe = sum(s.breite for s in bericht.spalten)
    widths = [breite * s.breite / summe for s in bericht.spalten]
    story: list = [Paragraph(escape(bericht.titel), TITEL)]
    if bericht.untertitel:
        story.append(Paragraph(escape(bericht.untertitel), UNTER))
    story.append(Spacer(1, 5 * mm))

    kopf = [_p(s.titel, KOPF_R if s.rechts else KOPF) for s in bericht.spalten]
    if bericht.anzahl == 0:
        story.append(Paragraph("Keine Einträge.", TEXT))
    for g in bericht.gruppen:
        if not g.zeilen:
            continue
        data = [kopf] + [
            [_p(v, ZELLE_R if s.rechts else ZELLE) for v, s in zip(z, bericht.spalten)] for z in g.zeilen
        ]
        t = Table(data, colWidths=widths, repeatRows=1)
        style = [
            ("BACKGROUND", (0, 0), (-1, 0), HINTERGRUND),
            ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor("#7A8CA0")),
            ("LINEBELOW", (0, 1), (-1, -1), 0.25, LINIE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ]
        if any(s.titel == "Unterschrift" for s in bericht.spalten):
            style += [("TOPPADDING", (0, 1), (-1, -1), 7), ("BOTTOMPADDING", (0, 1), (-1, -1), 7)]
        t.setStyle(TableStyle(style))
        if g.titel:
            story.append(KeepTogether([Paragraph(escape(g.titel), GRUPPE), t]) if len(g.zeilen) < 8 else
                         Paragraph(escape(g.titel), GRUPPE))
            if len(g.zeilen) >= 8:
                story.append(t)
        else:
            story.append(t)
    if bericht.fusszeile:
        story += [Spacer(1, 4 * mm), Paragraph(escape(bericht.fusszeile), UNTER)]
    doc.build(story, onFirstPage=_footer(verein), onLaterPages=_footer(verein))
    return Path(path)


# ------------------------------------------------------------------ Abfragebogen


def abfragebogen_pdf(daten: list[tuple[str, list[tuple[str, str]]]], path: Path, verein: str = "") -> Path:
    """Ein Blatt pro Mitglied mit den gespeicherten Daten und Platz für Korrekturen.

    ``daten`` = Liste aus (Name, [(Feld, Wert), ...]).
    """
    doc = SimpleDocTemplate(
        str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
        title="Mitgliedsdaten-Abfragebogen", author=verein,
    )
    breite = A4[0] - doc.leftMargin - doc.rightMargin
    story: list = []
    for i, (name, felder) in enumerate(daten):
        if i:
            story.append(PageBreak())
        story += [
            Paragraph("Mitgliedsdaten prüfen", TITEL),
            Paragraph(escape(f"{verein} · {name}"), UNTER),
            Spacer(1, 4 * mm),
            Paragraph(
                "Bitte prüfen Sie Ihre gespeicherten Daten und tragen Sie Änderungen in der rechten Spalte ein.",
                TEXT,
            ),
            Spacer(1, 4 * mm),
        ]
        data = [[_p("Angabe", KOPF), _p("gespeichert", KOPF), _p("Korrektur", KOPF)]]
        data += [[_p(f), _p(v), ""] for f, v in felder]
        t = Table(data, colWidths=[breite * 0.25, breite * 0.4, breite * 0.35])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), HINTERGRUND),
            ("GRID", (0, 0), (-1, -1), 0.25, LINIE),
            ("TOPPADDING", (0, 1), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 1), (-1, -1), 5),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story += [t, Spacer(1, 14 * mm), Paragraph("Datum, Unterschrift: ______________________________", TEXT)]
    if not daten:
        story.append(Paragraph("Keine Personen ausgewählt.", TEXT))
    doc.build(story, onFirstPage=_footer(verein), onLaterPages=_footer(verein))
    return Path(path)


# ------------------------------------------------------------------ Briefe


def briefe_pdf(
    briefe: list[tuple[list[str], str, str]], absender: list[str], path: Path, ort: str = "", titel: str = "Briefe"
) -> Path:
    """Serienbriefe: je Brief (Empfängeradresse, Betreff, Text mit Absätzen ``\\n\\n``)."""
    doc = SimpleDocTemplate(
        str(path), pagesize=A4, leftMargin=25 * mm, rightMargin=20 * mm, topMargin=20 * mm, bottomMargin=20 * mm,
        title=titel, author=absender[0] if absender else "",
    )
    story: list = []
    for i, (adresse, betreff, text) in enumerate(briefe):
        if i:
            story.append(PageBreak())
        story.append(Paragraph(escape(" · ".join(a for a in absender if a)), KLEIN))
        story.append(Spacer(1, 22 * mm))
        for zeile in adresse:
            story.append(Paragraph(escape(zeile), TEXT))
        story.append(Spacer(1, 20 * mm))
        datum = f"{ort + ', ' if ort else ''}{date.today():%d.%m.%Y}"
        story.append(Paragraph(escape(datum), ParagraphStyle("Datum", parent=TEXT, alignment=TA_RIGHT)))
        story.append(Spacer(1, 8 * mm))
        story.append(Paragraph(f"<b>{escape(betreff)}</b>", TEXT))
        story.append(Spacer(1, 6 * mm))
        for absatz in text.split("\n\n"):
            story.append(Paragraph(escape(absatz).replace("\n", "<br/>"), TEXT))
            story.append(Spacer(1, 3 * mm))
    if not briefe:
        story.append(Paragraph("Keine Briefe.", TEXT))
    doc.build(story)
    return Path(path)
