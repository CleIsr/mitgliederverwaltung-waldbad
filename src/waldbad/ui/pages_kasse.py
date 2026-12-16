"""Seiten Arbeitseinsätze, Beiträge und SEPA-Lastschrift."""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import QTime, Qt

from ..services import arbeitseinsaetze as ae
from ..services import beitraege, personen, sepa, stammdaten, util, vorab
from .pages_personen import Page
from .widgets import (
    DataTable,
    DateEdit,
    IdCombo,
    MoneyEdit,
    button_row,
    date_cell,
    frage,
    guarded,
    heading,
    info,
    money_cell,
    num_cell,
    warn,
)


def _personen_items(sess, nur_mitglieder: bool = False) -> list[tuple[int, str]]:
    zeilen = personen.list_personen(sess, "alle")
    return [(z.id, z.name) for z in zeilen if not z.geloescht and (z.ist_mitglied or not nur_mitglieder)]


def _qtime(t) -> QTime:
    return QTime(t.hour, t.minute)


def _pytime(q: QTime):
    from datetime import time

    return time(q.hour(), q.minute())


# ------------------------------------------------------------------ Arbeitseinsätze


class EinsatzDialog(QDialog):
    def __init__(self, sess, einsatz: ae.Einsatz | None = None, parent=None, gruppe: bool = False):
        super().__init__(parent)
        self.sess = sess
        self.einsatz = einsatz
        self.gruppe = gruppe
        self.setWindowTitle("Gruppeneinsatz erfassen" if gruppe else "Arbeitseinsatz")
        self.resize(520, 560 if gruppe else 320)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        items = _personen_items(sess)
        if gruppe:
            self.helfer = QListWidget()
            for pid, name in items:
                it = QListWidgetItem(name)
                it.setData(Qt.ItemDataRole.UserRole, pid)
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(Qt.CheckState.Unchecked)
                self.helfer.addItem(it)
            form.addRow("Helfer:", self.helfer)
        else:
            self.person = IdCombo(items, leer=None)
            self.person.setEditable(False)
            form.addRow("Person:", self.person)
        e = einsatz or ae.Einsatz(None, 0, date.today(), _pytime(QTime(9, 0)), _pytime(QTime(12, 0)))
        self.datum = DateEdit(value=e.datum)
        self.beginn = QTimeEdit(_qtime(e.beginn))
        self.ende = QTimeEdit(_qtime(e.ende))
        for t in (self.beginn, self.ende):
            t.setDisplayFormat("HH:mm")
        self.kategorie = IdCombo([(k.id, k.bezeichnung) for k in stammdaten.kategorien(sess, nur_aktive=True)
                                  or stammdaten.kategorien(sess)])
        self.kategorie.set_current_id(e.kategorie_id)
        self.taetigkeit = QLineEdit(e.taetigkeit)
        self.anzahl = QSpinBox()
        self.anzahl.setRange(1, 200)
        self.anzahl.setValue(e.anzahl)
        self.anzahl.setToolTip("Anzahl der beteiligten Personen, wenn der Eintrag für eine Gruppe steht")
        form.addRow("Datum:", self.datum)
        zeit = QHBoxLayout()
        zeit.addWidget(self.beginn)
        zeit.addWidget(QLabel("bis"))
        zeit.addWidget(self.ende)
        zeit.addStretch(1)
        form.addRow("Zeit:", zeit)
        form.addRow("Kategorie:", self.kategorie)
        form.addRow("Tätigkeit:", self.taetigkeit)
        if not gruppe:
            form.addRow("Anzahl Personen:", self.anzahl)
            if einsatz:
                self.person.set_current_id(einsatz.person_id)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        bb.button(QDialogButtonBox.StandardButton.Save).setEnabled(not sess.readonly)
        lay.addWidget(bb)

    @guarded
    def _save(self) -> None:
        datum = self.datum.date()
        if datum is None:
            raise ValueError("Bitte ein Datum eingeben.")
        if self.gruppe:
            ids = [self.helfer.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.helfer.count())
                   if self.helfer.item(i).checkState() == Qt.CheckState.Checked]
            if not ids:
                raise ValueError("Bitte mindestens einen Helfer ankreuzen.")
            ae.save_gruppeneinsatz(self.sess, ids, datum, _pytime(self.beginn.time()), _pytime(self.ende.time()),
                                   self.kategorie.current_id(), self.taetigkeit.text())
        else:
            e = self.einsatz or ae.Einsatz(None, 0, datum, _pytime(self.beginn.time()), _pytime(self.ende.time()))
            e.person_id = self.person.current_id()
            e.datum = datum
            e.beginn = _pytime(self.beginn.time())
            e.ende = _pytime(self.ende.time())
            e.kategorie_id = self.kategorie.current_id()
            e.taetigkeit = self.taetigkeit.text()
            e.anzahl = self.anzahl.value()
            ae.save_einsatz(self.sess, e)
        self.accept()


class EinsaetzePage(Page):
    titel = "Arbeitseinsätze"

    def __init__(self, sess, parent=None):
        super().__init__(sess, parent)
        lay = QVBoxLayout(self)
        lay.addWidget(heading("Arbeitseinsätze"))
        top = QHBoxLayout()
        self.jahr = QComboBox()
        top.addWidget(QLabel("Jahr:"))
        top.addWidget(self.jahr)
        top.addStretch(1)
        self.summe = QLabel()
        top.addWidget(self.summe)
        lay.addLayout(top)
        self.table = DataTable(["Datum", "Name", "Zeit", "Kategorie", "Tätigkeit", "Anzahl", "Stunden",
                                "zählt für Freikarte"])
        self.table.activated_key.connect(self._edit)
        lay.addWidget(self.table, 1)
        b_neu = QPushButton("Neuer Einsatz …")
        b_gruppe = QPushButton("Gruppeneinsatz …")
        b_edit = QPushButton("Bearbeiten …")
        b_del = QPushButton("Löschen")
        b_neu.clicked.connect(self._new)
        b_gruppe.clicked.connect(self._group)
        b_edit.clicked.connect(lambda: self._edit(self.table.selected_key()))
        b_del.clicked.connect(self._delete)
        for b in (b_neu, b_gruppe, b_del):
            b.setEnabled(self.schreibbar)
        lay.addLayout(button_row(b_neu, b_gruppe, b_edit, b_del))
        self.jahr.currentIndexChanged.connect(self._fill)

    def refresh(self) -> None:
        current = self.jahr.currentData()
        jahre = sorted(set(ae.jahre_mit_einsaetzen(self.sess)) | {date.today().year}, reverse=True)
        self.jahr.blockSignals(True)
        self.jahr.clear()
        for j in jahre:
            self.jahr.addItem(str(j), j)
        idx = self.jahr.findData(current if current else date.today().year)
        self.jahr.setCurrentIndex(max(idx, 0))
        self.jahr.blockSignals(False)
        self._fill()

    def _fill(self) -> None:
        jahr = self.jahr.currentData() or date.today().year
        zeilen = ae.list_einsaetze(self.sess, jahr)
        self.table.set_rows([
            (z.einsatz.id, [date_cell(z.einsatz.datum), z.person,
                            f"{z.einsatz.beginn:%H:%M}–{z.einsatz.ende:%H:%M}", z.kategorie, z.einsatz.taetigkeit,
                            num_cell(z.einsatz.anzahl), num_cell(z.einsatz.stunden),
                            "ja" if z.zaehlt_freikarte else "nein"])
            for z in zeilen
        ])
        gesamt = sum(z.einsatz.stunden for z in zeilen)
        self.summe.setText(f"{len(zeilen)} Einsätze, {gesamt:.2f} Stunden".replace(".", ","))

    @guarded
    def _new(self) -> None:
        if EinsatzDialog(self.sess, None, self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.notify()

    @guarded
    def _group(self) -> None:
        if EinsatzDialog(self.sess, None, self, gruppe=True).exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.notify()

    @guarded
    def _edit(self, eid) -> None:
        if eid is None:
            return
        if EinsatzDialog(self.sess, ae.get_einsatz(self.sess, eid), self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.notify()

    @guarded
    def _delete(self) -> None:
        eid = self.table.selected_key()
        if eid is not None and frage(self, "Diesen Arbeitseinsatz löschen?"):
            ae.delete_einsatz(self.sess, eid)
            self.refresh()
            self.notify()


# ------------------------------------------------------------------ Beiträge


class BeitragDialog(QDialog):
    def __init__(self, sess, beitrag: beitraege.Beitrag | None, parent=None):
        super().__init__(parent)
        self.sess = sess
        self.beitrag = beitrag
        self.setWindowTitle("Beitrag")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.person = IdCombo(_personen_items(sess, nur_mitglieder=True), leer=None)
        self.jahr = QSpinBox()
        self.jahr.setRange(1990, 2100)
        self.betrag = MoneyEdit()
        self.status = QComboBox()
        for k, v in beitraege.STATUS.items():
            self.status.addItem(v, k)
        self.zahlart = QComboBox()
        for k, v in beitraege.ZAHLART.items():
            self.zahlart.addItem(v, k)
        self.datum = DateEdit()
        self.bemerkung = QLineEdit()
        b = beitrag or beitraege.Beitrag(None, 0, date.today().year, 0)
        self.person.set_current_id(b.person_id)
        self.person.setEnabled(beitrag is None)
        self.jahr.setValue(b.jahr)
        self.betrag.set_cent(b.betrag_cent)
        self.status.setCurrentIndex(self.status.findData(b.status))
        self.zahlart.setCurrentIndex(self.zahlart.findData(b.zahlart))
        self.datum.set_date(b.zahlungsdatum)
        self.bemerkung.setText(b.bemerkung)
        form.addRow("Person:", self.person)
        form.addRow("Jahr:", self.jahr)
        form.addRow("Betrag (€):", self.betrag)
        form.addRow("Status:", self.status)
        form.addRow("Zahlart:", self.zahlart)
        form.addRow("bezahlt am:", self.datum)
        form.addRow("Bemerkung:", self.bemerkung)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    @guarded
    def _save(self) -> None:
        b = self.beitrag or beitraege.Beitrag(None, self.person.current_id(), self.jahr.value(), 0)
        b.jahr = self.jahr.value()
        b.betrag_cent = self.betrag.cent()
        b.status = self.status.currentData()
        b.zahlart = self.zahlart.currentData()
        b.zahlungsdatum = self.datum.date()
        b.bemerkung = self.bemerkung.text()
        beitraege.save_beitrag(self.sess, b)
        self.accept()


class BeitraegePage(Page):
    titel = "Beiträge"

    def __init__(self, sess, parent=None):
        super().__init__(sess, parent)
        lay = QVBoxLayout(self)
        lay.addWidget(heading("Beiträge"))
        top = QHBoxLayout()
        self.jahr = QSpinBox()
        self.jahr.setRange(1990, 2100)
        self.jahr.setValue(date.today().year)
        self.status = QComboBox()
        self.status.addItem("Alle", None)
        self.status.addItem("offen (inkl. zurückgebucht)", "offen_alle")
        for k, v in beitraege.STATUS.items():
            self.status.addItem(v, k)
        top.addWidget(QLabel("Jahr:"))
        top.addWidget(self.jahr)
        top.addWidget(QLabel("Status:"))
        top.addWidget(self.status)
        top.addStretch(1)
        self.summen = QLabel()
        top.addWidget(self.summen)
        lay.addLayout(top)
        self.table = DataTable(["Name", "Mitgliedsart", "Betrag", "Status", "Zahlart", "bezahlt am", "Mandat",
                                "Bemerkung"], multi=True)
        self.table.activated_key.connect(self._edit)
        lay.addWidget(self.table, 1)
        b_erzeugen = QPushButton("Beitragsliste erzeugen")
        b_erzeugen.setToolTip("Legt für alle beitragspflichtigen Mitglieder des Jahres einen offenen Beitrag an")
        b_bezahlt = QPushButton("Als bezahlt markieren")
        b_offen = QPushButton("Wieder offen")
        b_erlassen = QPushButton("Erlassen")
        b_rueck = QPushButton("Rücklastschrift")
        b_neu = QPushButton("Neu …")
        b_edit = QPushButton("Bearbeiten …")
        b_del = QPushButton("Löschen")
        b_erzeugen.clicked.connect(self._erzeugen)
        b_bezahlt.clicked.connect(lambda: self._status("bezahlt"))
        b_offen.clicked.connect(lambda: self._status("offen"))
        b_erlassen.clicked.connect(lambda: self._status("erlassen"))
        b_rueck.clicked.connect(lambda: self._status("zurueckgebucht"))
        b_neu.clicked.connect(lambda: self._edit(None, neu=True))
        b_edit.clicked.connect(lambda: self._edit(self.table.selected_key()))
        b_del.clicked.connect(self._delete)
        for b in (b_erzeugen, b_bezahlt, b_offen, b_erlassen, b_rueck, b_neu, b_edit, b_del):
            b.setEnabled(self.schreibbar)
        lay.addLayout(button_row(b_erzeugen, b_bezahlt, b_offen, b_erlassen, b_rueck, b_neu, b_edit, b_del))
        self.jahr.valueChanged.connect(self.refresh)
        self.status.currentIndexChanged.connect(self.refresh)

    def refresh(self) -> None:
        jahr = self.jahr.value()
        zeilen = beitraege.list_beitraege(self.sess, jahr, self.status.currentData())
        self.table.set_rows([
            (z.beitrag.id, [z.name, z.mitgliedsart, money_cell(z.beitrag.betrag_cent),
                            beitraege.STATUS[z.beitrag.status], beitraege.ZAHLART[z.beitrag.zahlart],
                            date_cell(z.beitrag.zahlungsdatum), "ja" if z.sepa_mandat else "",
                            z.beitrag.bemerkung])
            for z in zeilen
        ])
        s = beitraege.summen(self.sess, jahr)
        self.summen.setText(
            f"bezahlt {util.cent_to_str(s['bezahlt'])} · offen {util.cent_to_str(s['offen'] + s['zurueckgebucht'])}"
        )

    @guarded
    def _erzeugen(self) -> None:
        jahr = self.jahr.value()
        if not frage(self, f"Beitragsliste {jahr} erzeugen? Bereits vorhandene Einträge bleiben unverändert."):
            return
        erg = beitraege.erzeuge_beitragsliste(self.sess, jahr)
        text = f"{erg.angelegt} Beiträge neu angelegt, {erg.vorhanden} waren schon vorhanden."
        if erg.hinweise:
            text += "\n\nHinweise:\n" + "\n".join(f"• {h}" for h in erg.hinweise)
        info(self, text)
        self.refresh()
        self.notify()

    @guarded
    def _status(self, status: str) -> None:
        ids = self.table.selected_keys()
        if not ids:
            warn(self, "Bitte zuerst Beiträge in der Liste markieren.")
            return
        datum = None
        if status == "bezahlt":
            from PySide6.QtWidgets import QInputDialog

            text, ok = QInputDialog.getText(self, "Zahlungsdatum", "Bezahlt am (TT.MM.JJJJ):",
                                            text=util.de(date.today()))
            if not ok:
                return
            datum = util.parse_date(text)
        beitraege.set_status(self.sess, ids, status, datum)
        self.refresh()
        self.notify()

    @guarded
    def _edit(self, bid, neu: bool = False) -> None:
        if bid is None and not neu:
            return
        b = beitraege.get_beitrag(self.sess, bid) if bid else None
        if BeitragDialog(self.sess, b, self).exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.notify()

    @guarded
    def _delete(self) -> None:
        bid = self.table.selected_key()
        if bid is not None and frage(self, "Diesen Beitrag löschen?"):
            beitraege.delete_beitrag(self.sess, bid)
            self.refresh()
            self.notify()


# ------------------------------------------------------------------ SEPA


def _naechster_werktag_plus(tage: int) -> date:
    d = date.today() + timedelta(days=tage)
    while not util.target_bankarbeitstag(d):
        d += timedelta(days=1)
    return d


class SepaPage(Page):
    titel = "SEPA-Lastschrift"

    def __init__(self, sess, parent=None):
        super().__init__(sess, parent)
        self._vorschau: sepa.Vorschau | None = None
        lay = QVBoxLayout(self)
        lay.addWidget(heading("SEPA-Lastschrift"))

        box = QGroupBox("1. Lastschrift vorbereiten")
        form = QFormLayout(box)
        self.faellig = DateEdit(value=_naechster_werktag_plus(16))
        self.jahr = QComboBox()
        self.zweck = QLineEdit(sepa.STANDARD_ZWECK)
        self.zweck.setToolTip("Platzhalter: {jahr}, {name}, {mandat}")
        b_vorschau = QPushButton("Vorschau anzeigen")
        b_vorschau.clicked.connect(self._vorschau_zeigen)
        form.addRow("Fälligkeitsdatum:", self.faellig)
        form.addRow("Beitragsjahr:", self.jahr)
        form.addRow("Verwendungszweck:", self.zweck)
        form.addRow("", button_row(b_vorschau))
        lay.addWidget(box)

        split = QSplitter(Qt.Orientation.Vertical)
        self.table = DataTable(["Name", "Jahr", "Betrag", "IBAN", "Mandatsreferenz", "E-Mail"])
        self.meldungen = QPlainTextEdit()
        self.meldungen.setReadOnly(True)
        self.meldungen.setMaximumHeight(120)
        split.addWidget(self.table)
        split.addWidget(self.meldungen)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        lay.addWidget(split, 3)
        self.summe = QLabel()
        lay.addWidget(self.summe)

        box2 = QGroupBox("2. Vorabankündigung versenden   3. XML-Datei erzeugen und bei der Bank hochladen")
        self.b_briefe = QPushButton("Briefe (PDF) …")
        self.b_mail = QPushButton("Per E-Mail senden …")
        self.b_serien = QPushButton("Serienbrief-Datei …")
        self.b_xml = QPushButton("SEPA-XML-Datei erzeugen …")
        self.b_xml.setObjectName("primary")
        self.b_briefe.clicked.connect(self._briefe)
        self.b_mail.clicked.connect(self._mail)
        self.b_serien.clicked.connect(self._serien)
        self.b_xml.clicked.connect(self._xml)
        box2.setLayout(button_row(self.b_briefe, self.b_mail, self.b_serien, self.b_xml))
        lay.addWidget(box2)

        box3 = QGroupBox("Bisherige Lastschriften")
        l3 = QVBoxLayout(box3)
        self.laeufe = DataTable(["erstellt am", "von", "fällig am", "Anzahl", "Summe", "Nachrichten-ID"])
        self.laeufe.setMaximumHeight(130)
        box3.setMaximumHeight(210)
        b_erneut = QPushButton("XML-Datei erneut speichern …")
        b_erneut.clicked.connect(self._erneut)
        l3.addWidget(self.laeufe)
        l3.addLayout(button_row(b_erneut))
        lay.addWidget(box3)
        self._buttons_aktiv(False)

    def _buttons_aktiv(self, an: bool) -> None:
        for b in (self.b_briefe, self.b_mail, self.b_serien):
            b.setEnabled(an)
        self.b_xml.setEnabled(an and self.schreibbar)

    def refresh(self) -> None:
        current = self.jahr.currentData()
        self.jahr.clear()
        self.jahr.addItem("alle offenen", None)
        for j in sorted(set(beitraege.jahre(self.sess)) | {date.today().year}, reverse=True):
            self.jahr.addItem(str(j), j)
        idx = self.jahr.findData(current if current is not None else date.today().year)
        self.jahr.setCurrentIndex(max(idx, 0))
        self.laeufe.set_rows([
            (l.id, [l.erstellt_am.replace("T", " "), l.erstellt_von, date_cell(l.faelligkeit), num_cell(l.anzahl),
                    money_cell(l.summe_cent), l.msg_id])
            for l in sepa.laeufe(self.sess)
        ])

    @guarded
    def _vorschau_zeigen(self) -> None:
        faellig = self.faellig.date()
        if faellig is None:
            raise ValueError("Bitte ein Fälligkeitsdatum eingeben.")
        v = sepa.vorschau(self.sess, faellig, self.jahr.currentData(), self.zweck.text())
        self._vorschau = v
        self.table.set_rows([
            (p.beitrag_id, [p.name, num_cell(p.jahr, str(p.jahr)), money_cell(p.betrag_cent),
                            util.mask_iban(p.iban), p.mandatsreferenz, p.email])
            for p in v.posten
        ])
        text = []
        if v.warnungen:
            text.append("Warnungen:")
            text += [f"  • {w}" for w in v.warnungen]
        if v.ausgelassen:
            text.append(f"Nicht enthalten ({len(v.ausgelassen)}):")
            text += [f"  • {a}" for a in v.ausgelassen]
        self.meldungen.setPlainText("\n".join(text) or "Keine Hinweise.")
        self.summe.setText(f"<b>{len(v.posten)} Lastschriften, Summe {util.cent_to_str(v.summe_cent)}</b>")
        self._buttons_aktiv(bool(v.posten))

    def _need(self) -> sepa.Vorschau:
        if not self._vorschau or not self._vorschau.posten:
            raise ValueError("Bitte zuerst die Vorschau anzeigen.")
        return self._vorschau

    @guarded
    def _briefe(self) -> None:
        v = self._need()
        path, _ = QFileDialog.getSaveFileName(self, "Briefe speichern", "Vorabankuendigung.pdf", "PDF (*.pdf)")
        if path:
            vorab.briefe_pdf(self.sess, v, path)
            from .berichte_page import open_file

            open_file(path)

    @guarded
    def _mail(self) -> None:
        v = self._need()
        n = sum(1 for p in v.posten if p.email)
        if not frage(self, f"Vorabankündigung an {n} Mitglieder per E-Mail senden?"):
            return
        self.setCursor(Qt.CursorShape.WaitCursor)
        try:
            erg = vorab.emails_senden(self.sess, v)
        finally:
            self.unsetCursor()
        text = f"{len(erg.gesendet)} E-Mails gesendet."
        if erg.fehler:
            text += "\n\nFehler:\n" + "\n".join(erg.fehler)
        if erg.ohne_email:
            text += "\n\nOhne E-Mail-Adresse (bitte per Brief):\n" + "\n".join(erg.ohne_email)
        info(self, text)
        self.notify()

    @guarded
    def _serien(self) -> None:
        v = self._need()
        path, _ = QFileDialog.getSaveFileName(self, "Serienbrief-Datei", "Vorabankuendigung.xlsx",
                                              "Excel-Datei (*.xlsx)")
        if not path:
            return
        from ..services import export

        verein = stammdaten.get_verein(self.sess)
        rows = [[p.anrede, p.name, p.anschrift, p.plz, p.ort, p.email, util.cent_to_str(p.betrag_cent),
                 util.de(v.faelligkeit), p.mandatsreferenz, verein.glaeubiger_id, util.mask_iban(p.iban),
                 p.verwendungszweck] for p in v.posten]
        export.tabelle_xlsx(["Anrede Brief", "Name", "Anschrift", "PLZ", "Ort", "E-Mail", "Betrag", "Fälligkeit",
                             "Mandatsreferenz", "Gläubiger-ID", "IBAN gekürzt", "Verwendungszweck"], rows, path,
                            "Vorabankündigung")
        info(self, "Die Datei wurde gespeichert.")

    @guarded
    def _xml(self) -> None:
        v = self._need()
        if v.warnungen and not frage(self, "Es gibt Warnungen:\n\n" + "\n".join(v.warnungen) + "\n\nTrotzdem fortfahren?"):
            return
        if not frage(self, f"{len(v.posten)} Lastschriften über {util.cent_to_str(v.summe_cent)} zum "
                           f"{util.de(v.faelligkeit)} erzeugen?\n\nDie Beiträge werden danach als bezahlt markiert. "
                           "Haben Sie die Vorabankündigung bereits versendet?"):
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "SEPA-Datei speichern", f"Lastschrift_{v.faelligkeit:%Y-%m-%d}.xml", "SEPA-XML (*.xml)"
        )
        if not path:
            return
        lauf, xml = sepa.erzeuge_lauf(self.sess, v, self.zweck.text())
        sepa.save_xml(xml, path)
        info(self, f"Die Datei wurde gespeichert ({lauf.anzahl} Lastschriften, {util.cent_to_str(lauf.summe_cent)}).\n\n"
                   "Laden Sie sie im Online-Banking des Vereinskontos unter „SEPA-Lastschrift / Datei hochladen“ hoch.")
        self._vorschau = None
        self.table.set_rows([])
        self._buttons_aktiv(False)
        self.refresh()
        self.notify()

    @guarded
    def _erneut(self) -> None:
        lid = self.laeufe.selected_key()
        if lid is None:
            return
        lauf = sepa.get_lauf(self.sess, lid)
        path, _ = QFileDialog.getSaveFileName(
            self, "SEPA-Datei speichern", f"Lastschrift_{lauf.faelligkeit:%Y-%m-%d}.xml", "SEPA-XML (*.xml)"
        )
        if path:
            sepa.save_xml(sepa.lauf_xml(self.sess, lid), path)
            warn(self, "Achtung: Laden Sie diese Datei nur hoch, wenn sie bei der Bank noch nicht eingereicht wurde. "
                       "Sonst wird doppelt abgebucht.")
