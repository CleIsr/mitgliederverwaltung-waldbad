"""Assistent für die einmalige Übernahme aus der bisherigen Access-Datenbank."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from ..core.session import Session
from ..services import access_import
from .widgets import fehler, frage, guarded


class ImportDialog(QDialog):
    def __init__(self, sess: Session, parent=None):
        super().__init__(parent)
        self.sess = sess
        self.daten: dict | None = None
        self.ergebnis: access_import.Ergebnis | None = None
        self.setWindowTitle("Daten aus Access übernehmen")
        self.resize(760, 560)

        lay = QVBoxLayout(self)
        intro = QLabel(
            "Wählen Sie die bisherige Access-Datei (.accdb) oder einen Ordner mit Excel-Exporten der "
            "Access-Tabellen. Die Access-Datei wird nur gelesen und nicht verändert. Vor der Übernahme "
            "sehen Sie eine Vorschau mit allen Auffälligkeiten."
        )
        intro.setWordWrap(True)
        lay.addWidget(intro)

        knoepfe = QHBoxLayout()
        b_datei = QPushButton("Access-Datei wählen …")
        b_datei.clicked.connect(self._datei)
        b_ordner = QPushButton("Ordner mit Excel-Exporten wählen …")
        b_ordner.clicked.connect(self._ordner)
        knoepfe.addWidget(b_datei)
        knoepfe.addWidget(b_ordner)
        knoepfe.addStretch(1)
        lay.addLayout(knoepfe)

        self.quelle = QLabel("Noch keine Quelle gewählt.")
        self.quelle.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.quelle)
        self.vorschau = QPlainTextEdit()
        self.vorschau.setReadOnly(True)
        lay.addWidget(self.vorschau, 1)

        jahr = date.today().year
        self.beitraege = QCheckBox(f"Offene Beiträge für {jahr} gleich anlegen")
        self.beitraege.setChecked(False)
        lay.addWidget(self.beitraege)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.b_ok = self.buttons.addButton("Übernehmen", QDialogButtonBox.ButtonRole.AcceptRole)
        self.b_ok.setEnabled(False)
        self.buttons.accepted.connect(self._uebernehmen)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)

    def _datei(self) -> None:
        pfad, _ = QFileDialog.getOpenFileName(self, "Access-Datei wählen", "", "Access-Datenbank (*.accdb *.mdb)")
        if pfad:
            self.lade(Path(pfad))

    def _ordner(self) -> None:
        pfad = QFileDialog.getExistingDirectory(self, "Ordner mit Excel-Exporten wählen")
        if pfad:
            self.lade(Path(pfad))

    def lade(self, pfad: Path) -> None:
        self.daten = None
        self.b_ok.setEnabled(False)
        self.quelle.setText(f"Quelle: {pfad}")
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            daten = access_import.lese_quelle(pfad)
            frist = self._loeschfrist()
            analyse = access_import.analysiere(daten, loeschfrist_monate=frist)
        except access_import.QuelleFehler as exc:
            self.vorschau.setPlainText(str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            self.vorschau.setPlainText(f"Die Quelle konnte nicht gelesen werden:\n{exc}")
            return
        finally:
            QGuiApplication.restoreOverrideCursor()
        self.daten = daten
        self.vorschau.setPlainText(self._text(analyse))
        self.b_ok.setEnabled(analyse.personen > 0)

    def _loeschfrist(self) -> int:
        from ..services import stammdaten

        return stammdaten.get_int_setting(self.sess, "loeschfrist_monate", 1)

    @staticmethod
    def _text(a: access_import.Analyse) -> str:
        zeilen = [f"Gefunden: {a.zusammenfassung()}.", ""]
        if a.familien:
            zeilen.append("Familien:")
            for f in a.familien:
                ober = f.oberhaupt or "kein Oberhaupt"
                zeilen.append(f"  {f.name}: {len(f.mitglieder)} Personen, Oberhaupt: {ober}")
            zeilen.append("")
        if a.hinweise:
            zeilen.append(f"Bitte nach der Übernahme prüfen ({len(a.hinweise)} Hinweise):")
            zeilen += [f"  • {h}" for h in a.hinweise]
        else:
            zeilen.append("Keine Auffälligkeiten gefunden.")
        return "\n".join(zeilen)

    @guarded
    def _uebernehmen(self) -> None:
        if self.daten is None:
            return
        if not frage(self, "Die Daten werden jetzt in diese Vereinsdatei übernommen und gespeichert. Fortfahren?"):
            return
        self.ergebnis = access_import.uebernehmen(self.sess, self.daten, beitraege_anlegen=self.beitraege.isChecked())
        self.accept()


def starte_import(sess: Session, parent) -> access_import.Ergebnis | None:
    if sess.conn.execute("SELECT count(*) FROM person").fetchone()[0]:
        fehler(parent, "Die Übernahme aus Access ist nur in eine neue, noch leere Vereinsdatei möglich.")
        return None
    dlg = ImportDialog(sess, parent)
    if dlg.exec() == QDialog.DialogCode.Accepted:
        return dlg.ergebnis
    return None
