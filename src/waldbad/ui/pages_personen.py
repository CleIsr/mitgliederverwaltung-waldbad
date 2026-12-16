"""Seiten Übersicht, Personen und Familien."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..core.session import Session
from ..services import beitraege, berichte, export, pdf, personen, stammdaten, util
from .person_dialog import PersonDialog
from .widgets import DataTable, DateEdit, IdCombo, button_row, date_cell, frage, guarded, heading, info


class Page(QWidget):
    changed = Signal()
    titel = ""

    def __init__(self, sess: Session, parent=None):
        super().__init__(parent)
        self.sess = sess

    def refresh(self) -> None:  # pragma: no cover - wird überschrieben
        pass

    def notify(self) -> None:
        self.changed.emit()

    @property
    def schreibbar(self) -> bool:
        return not self.sess.readonly


# ------------------------------------------------------------------ Übersicht


class UebersichtPage(Page):
    titel = "Übersicht"
    loeschen_anfordern = Signal()

    def __init__(self, sess, parent=None):
        super().__init__(sess, parent)
        lay = QVBoxLayout(self)
        self.kopf = heading("Übersicht")
        lay.addWidget(self.kopf)
        grid = QGridLayout()
        lay.addLayout(grid)
        self.kennzahlen = QLabel()
        self.kennzahlen.setObjectName("card")
        self.geburtstage = QLabel()
        self.geburtstage.setObjectName("card")
        self.hinweise = QLabel()
        self.hinweise.setObjectName("card")
        for lbl in (self.kennzahlen, self.geburtstage, self.hinweise):
            lbl.setWordWrap(True)
            lbl.setTextFormat(Qt.TextFormat.RichText)
            lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            lbl.setMinimumWidth(260)
        grid.addWidget(self.kennzahlen, 0, 0)
        grid.addWidget(self.geburtstage, 0, 1)
        grid.addWidget(self.hinweise, 1, 0, 1, 2)
        self.btn_loeschen = QPushButton("Löschfristen bearbeiten …")
        self.btn_loeschen.clicked.connect(self.loeschen_anfordern.emit)
        lay.addLayout(button_row(self.btn_loeschen))
        lay.addStretch(1)

    def refresh(self) -> None:
        heute = date.today()
        verein = stammdaten.get_verein(self.sess)
        self.kopf.setText(verein.name or "Übersicht")
        aktive = personen.list_personen(self.sess, "aktiv", stichtag=heute)
        arten: dict[str, int] = {}
        for z in aktive:
            arten[z.mitgliedsart or "(ohne)"] = arten.get(z.mitgliedsart or "(ohne)", 0) + 1
        zeilen = "".join(f"<tr><td>{k}</td><td align='right'>{v}</td></tr>" for k, v in sorted(arten.items()))
        html = f"<h3>{len(aktive)} aktive Mitglieder</h3><table cellspacing='4'>{zeilen}</table>"
        if self.sess.role.manages_contributions:
            offen = beitraege.list_beitraege(self.sess, status="offen_alle")
            html += (f"<p><b>Offene Beiträge:</b> {len(offen)} "
                     f"({util.cent_to_str(sum(z.beitrag.betrag_cent for z in offen))})</p>")
        self.kennzahlen.setText(html)

        gb = berichte.naechste_geburtstage(self.sess, heute, 30)
        if gb:
            items = "".join(f"<li>{util.de(d)}: {n} ({a})</li>" for d, n, a in gb[:12])
            self.geburtstage.setText(f"<h3>Geburtstage in den nächsten 30 Tagen</h3><ul>{items}</ul>")
        else:
            self.geburtstage.setText("<h3>Geburtstage in den nächsten 30 Tagen</h3><p>keine</p>")

        hinweise = []
        fam = personen.familien_pruefung(self.sess, heute)
        if fam:
            hinweise.append(f"{len(fam)} Familienmitglieder sind älter als die eingestellte Altersgrenze "
                            "(Bericht „Prüfliste Familienmitgliedschaften“).")
        kand = personen.loeschkandidaten(self.sess, heute) if self.sess.role.may_delete_persons else []
        if kand:
            hinweise.append(f"Bei {len(kand)} ausgetretenen Mitgliedern ist die Löschfrist abgelaufen.")
        if self.sess.readonly:
            hinweise.insert(0, "<b>Die Datei ist schreibgeschützt geöffnet.</b> Änderungen sind nicht möglich.")
        self.btn_loeschen.setVisible(bool(kand) and self.schreibbar)
        self.hinweise.setText(
            "<h3>Hinweise</h3>" + ("<ul>" + "".join(f"<li>{h}</li>" for h in hinweise) + "</ul>" if hinweise
                                   else "<p>Keine offenen Hinweise.</p>")
        )


# ------------------------------------------------------------------ Personen


class PersonenPage(Page):
    titel = "Personen"

    def __init__(self, sess, parent=None):
        super().__init__(sess, parent)
        lay = QVBoxLayout(self)
        lay.addWidget(heading("Personen"))
        filt = QHBoxLayout()
        self.filter = QComboBox()
        for key, text in (("aktiv", "Aktive Mitglieder"), ("ausgetreten", "Ausgetretene Mitglieder"),
                          ("sonstige", "Sonstige Personen"), ("alle", "Alle")):
            self.filter.addItem(text, key)
        self.art = IdCombo(leer="Alle Mitgliedsarten")
        self.suche = QLineEdit()
        self.suche.setPlaceholderText("Suchen nach Name, Ort, E-Mail, Familie …")
        self.suche.setClearButtonEnabled(True)
        self.stichtag = DateEdit(value=date.today())
        self.stichtag.setToolTip("Stichtag für aktiv/ausgetreten")
        filt.addWidget(self.filter)
        filt.addWidget(self.art)
        filt.addWidget(QLabel("Stichtag:"))
        filt.addWidget(self.stichtag)
        filt.addWidget(self.suche, 1)
        lay.addLayout(filt)

        self.table = DataTable(
            ["Name", "Ort", "Telefon", "E-Mail", "Geburtsdatum", "Eintritt", "Austritt", "Mitgliedsart", "Familie",
             "Status"],
            multi=True,
        )
        self.table.activated_key.connect(self._edit)
        lay.addWidget(self.table, 1)
        self.anzahl = QLabel()

        self.btn_neu = QPushButton("Neue Person …")
        self.btn_bearbeiten = QPushButton("Bearbeiten …")
        self.btn_loeschen = QPushButton("Löschen")
        btn_mail = QPushButton("E-Mail-Adressen kopieren")
        btn_serie = QPushButton("Serienbrief-Datei …")
        btn_bogen = QPushButton("Abfragebogen (PDF) …")
        self.btn_neu.clicked.connect(self._new)
        self.btn_bearbeiten.clicked.connect(lambda: self._edit(self.table.selected_key()))
        self.btn_loeschen.clicked.connect(self._delete)
        btn_mail.clicked.connect(self._copy_mails)
        btn_serie.clicked.connect(self._serienbrief)
        btn_bogen.clicked.connect(self._abfragebogen)
        row = button_row(self.btn_neu, self.btn_bearbeiten, self.btn_loeschen, btn_mail, btn_serie, btn_bogen)
        row.addWidget(self.anzahl)
        lay.addLayout(row)

        self.filter.currentIndexChanged.connect(self.refresh)
        self.art.currentIndexChanged.connect(self.refresh)
        self.suche.textChanged.connect(self.refresh)
        self.stichtag.editingFinished.connect(self.refresh)
        self.btn_neu.setEnabled(self.schreibbar)
        self.btn_loeschen.setEnabled(self.schreibbar and sess.role.may_delete_persons)

    def refresh(self) -> None:
        self.art.set_items([(m.id, m.bezeichnung) for m in stammdaten.mitgliedsarten(self.sess)])
        try:
            stichtag = self.stichtag.date() or date.today()
        except ValueError:
            stichtag = date.today()
        zeilen = personen.list_personen(
            self.sess, self.filter.currentData(), self.suche.text(), stichtag, mitgliedsart_id=self.art.current_id()
        )
        self.table.set_rows([
            (z.id, [z.name, z.ort, z.telefon, z.email, date_cell(z.geburtsdatum), date_cell(z.eintrittsdatum),
                    date_cell(z.austrittsdatum), z.mitgliedsart, z.familie, z.status(stichtag)])
            for z in zeilen
        ])
        self.anzahl.setText(f"{len(zeilen)} Einträge")

    @guarded
    def _new(self) -> None:
        dlg = PersonDialog(self.sess, None, self, als_mitglied=self.filter.currentData() != "sonstige")
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.notify()

    @guarded
    def _edit(self, pid) -> None:
        if pid is None:
            return
        dlg = PersonDialog(self.sess, pid, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.notify()

    @guarded
    def _delete(self) -> None:
        pid = self.table.selected_key()
        if pid is None:
            return
        p = personen.get_person(self.sess, pid)
        if not frage(self, f"{p.anzeigename} endgültig löschen? Arbeitseinsätze werden mit gelöscht.\n\n"
                           "Ausgetretene Mitglieder mit Beiträgen löschen Sie über „Löschfristen“."):
            return
        personen.delete_person(self.sess, pid)
        self.refresh()
        self.notify()

    def _ids(self) -> list[int]:
        return self.table.selected_keys() or self.table.all_keys()

    @guarded
    def _copy_mails(self) -> None:
        mails = []
        for pid in self._ids():
            p = personen.get_person(self.sess, pid)
            if p.email and p.email not in mails:
                mails.append(p.email)
        QGuiApplication.clipboard().setText("; ".join(mails))
        info(self, f"{len(mails)} E-Mail-Adressen wurden in die Zwischenablage kopiert. Fügen Sie sie im "
                   "E-Mail-Programm am besten in das Feld „BCC“ ein, damit die Adressen nicht für alle sichtbar sind.")

    @guarded
    def _serienbrief(self) -> None:
        nur_ob = frage(self, "Pro Familie nur das Oberhaupt aufnehmen?")
        path, _ = QFileDialog.getSaveFileName(self, "Serienbrief-Datei speichern", "Serienbrief.xlsx",
                                              "Excel-Datei (*.xlsx)")
        if path:
            export.serienbrief_xlsx(self.sess, self._ids(), path, nur_oberhaupt=nur_ob)
            info(self, "Die Datei wurde gespeichert. In Word: Sendungen → Empfänger auswählen → "
                       "Vorhandene Liste verwenden.")

    @guarded
    def _abfragebogen(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Abfragebogen speichern", "Abfragebogen.pdf", "PDF (*.pdf)")
        if path:
            daten = berichte.abfragebogen_daten(self.sess, self._ids())
            pdf.abfragebogen_pdf(daten, path, stammdaten.get_verein(self.sess).name)
            from .berichte_page import open_file

            open_file(path)


# ------------------------------------------------------------------ Familien


class FamilienPage(Page):
    titel = "Familien"

    def __init__(self, sess, parent=None):
        super().__init__(sess, parent)
        lay = QVBoxLayout(self)
        lay.addWidget(heading("Familien"))
        split = QSplitter()
        self.liste = QListWidget()
        self.liste.currentRowChanged.connect(self._show_members)
        self.mitglieder = DataTable(["Name", "Geburtsdatum", "Mitgliedsart", "Oberhaupt", "Status"])
        self.mitglieder.activated_key.connect(self._edit_person)
        split.addWidget(self.liste)
        split.addWidget(self.mitglieder)
        split.setSizes([260, 600])
        lay.addWidget(split, 1)
        b_neu = QPushButton("Neue Familie …")
        b_ren = QPushButton("Umbenennen …")
        b_del = QPushButton("Löschen")
        b_neu.clicked.connect(self._new)
        b_ren.clicked.connect(self._rename)
        b_del.clicked.connect(self._delete)
        for b in (b_neu, b_ren, b_del):
            b.setEnabled(self.schreibbar)
        lay.addLayout(button_row(b_neu, b_ren, b_del))
        self._familien: list[personen.Familie] = []

    def refresh(self) -> None:
        row = self.liste.currentRow()
        self._familien = personen.familien(self.sess)
        self.liste.clear()
        for f in self._familien:
            n = len(personen.list_personen(self.sess, "alle", familie_id=f.id))
            self.liste.addItem(f"{f.name} ({n})")
        if self._familien:
            self.liste.setCurrentRow(min(max(row, 0), len(self._familien) - 1))
        else:
            self.mitglieder.set_rows([])

    def _current(self) -> personen.Familie | None:
        r = self.liste.currentRow()
        return self._familien[r] if 0 <= r < len(self._familien) else None

    def _show_members(self) -> None:
        f = self._current()
        if f is None:
            return
        heute = date.today()
        rows = []
        for z in personen.list_personen(self.sess, "alle", familie_id=f.id):
            p = personen.get_person(self.sess, z.id)
            rows.append((z.id, [z.name, date_cell(z.geburtsdatum), z.mitgliedsart, "ja" if p.oberhaupt else "",
                                z.status(heute)]))
        self.mitglieder.set_rows(rows)

    @guarded
    def _edit_person(self, pid) -> None:
        if pid and PersonDialog(self.sess, pid, self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.notify()

    @guarded
    def _new(self) -> None:
        name, ok = QInputDialog.getText(self, "Neue Familie", "Name der Familie:", text="Familie ")
        if ok and name.strip():
            personen.save_familie(self.sess, personen.Familie(None, name.strip()))
            self.refresh()
            self.notify()

    @guarded
    def _rename(self) -> None:
        f = self._current()
        if f is None:
            return
        name, ok = QInputDialog.getText(self, "Familie umbenennen", "Name der Familie:", text=f.name)
        if ok and name.strip():
            f.name = name.strip()
            personen.save_familie(self.sess, f)
            self.refresh()
            self.notify()

    @guarded
    def _delete(self) -> None:
        f = self._current()
        if f is not None and frage(self, f"Familie „{f.name}“ löschen?"):
            personen.delete_familie(self.sess, f.id)
            self.refresh()
            self.notify()
