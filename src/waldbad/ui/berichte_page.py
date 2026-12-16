"""Seite Berichte: Auswahl, Vorschau, PDF und Excel."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..services import berichte, export, pdf, stammdaten
from .pages_personen import Page
from .widgets import Cell, DataTable, DateEdit, button_row, guarded, heading


def open_file(path) -> None:
    """Öffnet eine Datei mit dem Standardprogramm (z. B. PDF-Betrachter)."""
    path = str(path)
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])  # noqa: S603, S607
    else:
        subprocess.Popen(["xdg-open", path])  # noqa: S603, S607


class BerichtePage(Page):
    titel = "Berichte"

    def __init__(self, sess, parent=None):
        super().__init__(sess, parent)
        self._bericht: berichte.Bericht | None = None
        lay = QVBoxLayout(self)
        lay.addWidget(heading("Berichte"))
        split = QSplitter()
        self.liste = QListWidget()
        for info in berichte.KATALOG:
            if info.nur_bank and sess.keys.bank_key is None:
                continue
            if info.nur_kasse and not sess.role.manages_contributions:
                continue
            it = QListWidgetItem(info.titel)
            it.setData(Qt.ItemDataRole.UserRole, info)
            self.liste.addItem(it)
        self.liste.currentItemChanged.connect(self._auswahl)
        split.addWidget(self.liste)

        rechts = QWidget()
        rl = QVBoxLayout(rechts)
        params = QHBoxLayout()
        self.lbl_stichtag = QLabel("Stichtag:")
        self.stichtag = DateEdit(value=date.today())
        self.lbl_jahr = QLabel("Jahr:")
        self.jahr = QSpinBox()
        self.jahr.setRange(1990, 2100)
        self.jahr.setValue(date.today().year)
        b_anzeigen = QPushButton("Anzeigen")
        b_anzeigen.clicked.connect(self._anzeigen)
        for w in (self.lbl_stichtag, self.stichtag, self.lbl_jahr, self.jahr, b_anzeigen):
            params.addWidget(w)
        params.addStretch(1)
        rl.addLayout(params)
        self.titel_lbl = QLabel()
        self.titel_lbl.setObjectName("subheading")
        rl.addWidget(self.titel_lbl)
        self.table = DataTable([""])
        rl.addWidget(self.table, 1)
        self.fuss = QLabel()
        rl.addWidget(self.fuss)
        b_pdf = QPushButton("PDF öffnen")
        b_pdf_save = QPushButton("PDF speichern …")
        b_xlsx = QPushButton("Excel speichern …")
        b_pdf.clicked.connect(self._pdf_open)
        b_pdf_save.clicked.connect(self._pdf_save)
        b_xlsx.clicked.connect(self._xlsx)
        rl.addLayout(button_row(b_pdf, b_pdf_save, b_xlsx))
        split.addWidget(rechts)
        split.setSizes([280, 800])
        lay.addWidget(split, 1)
        self.stichtag.editingFinished.connect(self._anzeigen)
        self.jahr.valueChanged.connect(self._anzeigen)
        if self.liste.count():
            self.liste.setCurrentRow(0)

    def refresh(self) -> None:
        self._anzeigen()

    def _info(self) -> berichte.BerichtInfo | None:
        it = self.liste.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def _auswahl(self) -> None:
        info = self._info()
        if info is None:
            return
        self.lbl_stichtag.setVisible(info.parameter == "stichtag")
        self.stichtag.setVisible(info.parameter == "stichtag")
        self.lbl_jahr.setVisible(info.parameter == "jahr")
        self.jahr.setVisible(info.parameter == "jahr")
        self._anzeigen()

    @guarded
    def _anzeigen(self) -> None:
        info = self._info()
        if info is None:
            return
        stichtag = self.stichtag.date() or date.today()
        b = berichte.erzeuge(self.sess, info.key, stichtag=stichtag, jahr=self.jahr.value())
        self._bericht = b
        mit_gruppe = any(g.titel for g in b.gruppen)
        headers = (["Gruppe"] if mit_gruppe else []) + [s.titel for s in b.spalten]
        self.table.model_.headers = headers
        rows = []
        n = 0
        for g in b.gruppen:
            for z in g.zeilen:
                cells = [Cell(v, align_right=s.rechts) for v, s in zip(z, b.spalten)]
                for c, s in zip(cells, b.spalten):
                    if s.rechts:
                        try:
                            c.sort = float(c.text.replace(".", "").replace(",", ".").replace("€", "").strip() or 0)
                        except ValueError:
                            pass
                rows.append((n, ([Cell(g.titel)] if mit_gruppe else []) + cells))
                n += 1
        self.table.set_rows(rows)
        self.titel_lbl.setText(f"<b>{b.titel}</b>  <span style='color:#666'>{b.untertitel}</span>")
        self.fuss.setText(b.fusszeile)

    def _verein(self) -> str:
        return stammdaten.get_verein(self.sess).name

    def _dateiname(self, ext: str) -> str:
        b = self._bericht
        name = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in b.titel).strip()
        return f"{name}.{ext}"

    @guarded
    def _pdf_open(self) -> None:
        if not self._bericht:
            return
        out = Path(tempfile.gettempdir()) / self._dateiname("pdf")
        pdf.bericht_pdf(self._bericht, out, self._verein())
        open_file(out)

    @guarded
    def _pdf_save(self) -> None:
        if not self._bericht:
            return
        path, _ = QFileDialog.getSaveFileName(self, "PDF speichern", self._dateiname("pdf"), "PDF (*.pdf)")
        if path:
            pdf.bericht_pdf(self._bericht, path, self._verein())
            open_file(path)

    @guarded
    def _xlsx(self) -> None:
        if not self._bericht:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Excel speichern", self._dateiname("xlsx"),
                                              "Excel-Datei (*.xlsx)")
        if path:
            export.bericht_xlsx(self._bericht, path)
