"""Eingabemaske für eine Person."""

from __future__ import annotations

from datetime import date

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.session import Session
from ..services import arbeitseinsaetze as ae
from ..services import beitraege, personen, stammdaten, util
from .widgets import Cell, DataTable, DateEdit, IdCombo, date_cell, guarded, info, money_cell, num_cell


class PersonDialog(QDialog):
    def __init__(self, sess: Session, person_id: int | None = None, parent=None, als_mitglied: bool = True):
        super().__init__(parent)
        self.sess = sess
        self.person = personen.get_person(sess, person_id) if person_id else personen.Person(ist_mitglied=als_mitglied)
        if person_id is None:
            self.person.bank_lesbar = sess.keys.bank_key is not None
        self.setWindowTitle(self.person.anzeigename if person_id else "Neue Person")
        self.resize(760, 620)

        lay = QVBoxLayout(self)
        if self.person.geloescht_am:
            hinweis = QLabel(
                f"Die persönlichen Daten dieser Person wurden am {util.de(self.person.geloescht_am)} gelöscht. "
                "Name und Mitgliedszeit bleiben für Auswertungen erhalten."
            )
            hinweis.setWordWrap(True)
            hinweis.setStyleSheet("color:#8a4b00")
            lay.addWidget(hinweis)
        tabs = QTabWidget()
        lay.addWidget(tabs)
        tabs.addTab(self._tab_person(), "Person und Kontakt")
        tabs.addTab(self._tab_mitgliedschaft(), "Mitgliedschaft")
        bank_tab = self._tab_bank()
        idx = tabs.addTab(bank_tab, "Bank und SEPA")
        if not self.person.bank_lesbar:
            tabs.setTabEnabled(idx, False)
            tabs.setTabToolTip(idx, "Bankdaten sind nur für Kassierer und Administrator sichtbar")
        if person_id:
            if sess.role.manages_contributions:
                tabs.addTab(self._tab_beitraege(), "Beiträge")
            tabs.addTab(self._tab_einsaetze(), "Arbeitseinsätze")

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Save).setText("Speichern")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Abbrechen")
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        if sess.readonly or self.person.geloescht_am:
            bb.button(QDialogButtonBox.StandardButton.Save).setEnabled(False)
        lay.addWidget(bb)

    # ------------------------------------------------------------- Tabs
    def _tab_person(self) -> QWidget:
        p = self.person
        w = QWidget()
        grid = QGridLayout(w)
        self.nachname = QLineEdit(p.nachname)
        self.vorname = QLineEdit(p.vorname)
        self.organisation = QLineEdit(p.organisation)
        self.geschlecht = IdCombo(stammdaten.geschlechter(self.sess))
        self.geschlecht.set_current_id(p.geschlecht_id)
        self.anrede = IdCombo(stammdaten.anreden(self.sess))
        self.anrede.set_current_id(p.anrede_id)
        self.geburtsdatum = DateEdit(value=p.geburtsdatum)
        self.anschrift = QLineEdit(p.anschrift)
        self.plz = QLineEdit(p.plz)
        self.plz.setMaximumWidth(80)
        self.ort = QLineEdit(p.ort)
        self.ortsteil = QLineEdit(p.ortsteil)
        self.festnetz = QLineEdit(p.festnetz)
        self.mobil = QLineEdit(p.mobil)
        self.whatsapp = QCheckBox("in der WhatsApp-Gruppe")
        self.whatsapp.setChecked(p.whatsapp)
        self.email_privat = QLineEdit(p.email_privat)
        self.email_geschaeftlich = QLineEdit(p.email_geschaeftlich)
        self.bemerkung = QPlainTextEdit(p.bemerkung)
        self.bemerkung.setMaximumHeight(70)

        rows = [
            ("Nachname:", self.nachname, "Vorname:", self.vorname),
            ("Organisation:", self.organisation, "Geburtsdatum:", self.geburtsdatum),
            ("Geschlecht:", self.geschlecht, "Briefanrede:", self.anrede),
            ("Anschrift:", self.anschrift, "Ortsteil:", self.ortsteil),
        ]
        for i, (l1, w1, l2, w2) in enumerate(rows):
            grid.addWidget(QLabel(l1), i, 0)
            grid.addWidget(w1, i, 1)
            grid.addWidget(QLabel(l2), i, 2)
            grid.addWidget(w2, i, 3)
        r = len(rows)
        plz_ort = QHBoxLayout()
        plz_ort.addWidget(self.plz)
        plz_ort.addWidget(self.ort)
        grid.addWidget(QLabel("PLZ, Ort:"), r, 0)
        grid.addLayout(plz_ort, r, 1, 1, 3)
        grid.addWidget(QLabel("Festnetz:"), r + 1, 0)
        grid.addWidget(self.festnetz, r + 1, 1)
        grid.addWidget(QLabel("Mobil:"), r + 1, 2)
        grid.addWidget(self.mobil, r + 1, 3)
        grid.addWidget(self.whatsapp, r + 2, 3)
        grid.addWidget(QLabel("E-Mail privat:"), r + 3, 0)
        grid.addWidget(self.email_privat, r + 3, 1)
        grid.addWidget(QLabel("E-Mail geschäftlich:"), r + 3, 2)
        grid.addWidget(self.email_geschaeftlich, r + 3, 3)
        grid.addWidget(QLabel("Bemerkung:"), r + 4, 0)
        grid.addWidget(self.bemerkung, r + 4, 1, 1, 3)
        grid.setRowStretch(r + 5, 1)
        return w

    def _tab_mitgliedschaft(self) -> QWidget:
        p = self.person
        w = QWidget()
        form = QFormLayout(w)
        self.ist_mitglied = QCheckBox("Vereinsmitglied (sonst: sonstige Person, z. B. Sponsor oder Firma)")
        self.ist_mitglied.setChecked(p.ist_mitglied)
        self.mitgliedsart = IdCombo([(m.id, m.bezeichnung) for m in stammdaten.mitgliedsarten(self.sess)])
        self.mitgliedsart.set_current_id(p.mitgliedsart_id)
        self.eintritt = DateEdit(value=p.eintrittsdatum)
        self.austritt = DateEdit(value=p.austrittsdatum)
        self.familie = IdCombo([(f.id, f.name) for f in personen.familien(self.sess)], leer="(keine Familie)")
        self.familie.set_current_id(p.familie_id)
        fam_row = QHBoxLayout()
        fam_row.addWidget(self.familie, 1)
        btn_fam = QPushButton("Neue Familie …")
        btn_fam.clicked.connect(self._neue_familie)
        fam_row.addWidget(btn_fam)
        self.oberhaupt = QCheckBox("Oberhaupt der Familie (zahlt den Familienbeitrag)")
        self.oberhaupt.setChecked(p.oberhaupt)
        form.addRow(self.ist_mitglied)
        form.addRow("Mitgliedsart:", self.mitgliedsart)
        form.addRow("Eintrittsdatum:", self.eintritt)
        form.addRow("Austrittsdatum:", self.austritt)
        form.addRow("Familie:", fam_row)
        form.addRow("", self.oberhaupt)
        if p.id:
            alter = util.age_on(p.geburtsdatum, date.today())
            jahre = util.full_years_between(p.eintrittsdatum, date.today()) if p.eintrittsdatum else None
            txt = []
            if alter is not None:
                txt.append(f"Alter: {alter} Jahre")
            if jahre is not None and p.ist_aktiv():
                txt.append(f"Mitglied seit {jahre} Jahren")
            if txt:
                form.addRow("", QLabel(" · ".join(txt)))
        return w

    def _tab_bank(self) -> QWidget:
        p = self.person
        w = QWidget()
        form = QFormLayout(w)
        self.iban = QLineEdit(util.format_iban(p.iban) if p.iban else "")
        self.iban.setPlaceholderText("DE.. .... .... .... .... ..")
        self.bic = QLineEdit(p.bic or "")
        self.mandat = QCheckBox("SEPA-Lastschriftmandat liegt unterschrieben vor")
        self.mandat.setChecked(p.sepa_mandat)
        ref_row = QHBoxLayout()
        self.mandatsreferenz = QLineEdit(p.mandatsreferenz or "")
        btn_ref = QPushButton("Vergeben")
        btn_ref.setToolTip("Nächste freie Mandatsreferenz eintragen")
        btn_ref.clicked.connect(self._ref_vergeben)
        ref_row.addWidget(self.mandatsreferenz, 1)
        ref_row.addWidget(btn_ref)
        self.mandatsdatum = DateEdit(value=p.sepa_mandat_datum)
        form.addRow("IBAN:", self.iban)
        form.addRow("BIC (optional):", self.bic)
        form.addRow("", self.mandat)
        form.addRow("Mandatsreferenz:", ref_row)
        form.addRow("Datum der Unterschrift:", self.mandatsdatum)
        hinweis = QLabel("Bankdaten werden zusätzlich verschlüsselt und sind für die Rolle Vorstand nicht lesbar.")
        hinweis.setStyleSheet("color:#666")
        hinweis.setWordWrap(True)
        form.addRow(hinweis)
        return w

    def _tab_beitraege(self) -> QWidget:
        t = DataTable(["Jahr", "Betrag", "Status", "Zahlart", "bezahlt am"])
        t.set_rows([
            (z.beitrag.id, [num_cell(z.beitrag.jahr, str(z.beitrag.jahr)), money_cell(z.beitrag.betrag_cent),
                            beitraege.STATUS[z.beitrag.status], beitraege.ZAHLART[z.beitrag.zahlart],
                            date_cell(z.beitrag.zahlungsdatum)])
            for z in beitraege.list_beitraege(self.sess, person_id=self.person.id)
        ])
        return t

    def _tab_einsaetze(self) -> QWidget:
        t = DataTable(["Datum", "Zeit", "Kategorie", "Tätigkeit", "Anzahl", "Stunden"])
        t.set_rows([
            (z.einsatz.id, [date_cell(z.einsatz.datum), f"{z.einsatz.beginn:%H:%M}–{z.einsatz.ende:%H:%M}",
                            z.kategorie, z.einsatz.taetigkeit, num_cell(z.einsatz.anzahl), num_cell(z.einsatz.stunden)])
            for z in ae.list_einsaetze(self.sess, person_id=self.person.id)
        ])
        return t

    # ------------------------------------------------------------- Aktionen
    @guarded
    def _neue_familie(self) -> None:
        name = self.nachname.text().strip()
        from PySide6.QtWidgets import QInputDialog

        text, ok = QInputDialog.getText(self, "Neue Familie", "Name der Familie:", text=f"Familie {name}".strip())
        if ok and text.strip():
            fid = personen.save_familie(self.sess, personen.Familie(None, text.strip()))
            self.familie.set_items([(f.id, f.name) for f in personen.familien(self.sess)])
            self.familie.set_current_id(fid)

    @guarded
    def _ref_vergeben(self) -> None:
        if not self.mandatsreferenz.text().strip():
            self.mandatsreferenz.setText(personen.naechste_mandatsreferenz(self.sess))
        if not self.mandatsdatum.text():
            self.mandatsdatum.set_date(date.today())

    def _collect(self) -> personen.Person:
        p = self.person
        p.nachname = self.nachname.text()
        p.vorname = self.vorname.text()
        p.organisation = self.organisation.text()
        p.geschlecht_id = self.geschlecht.current_id()
        p.anrede_id = self.anrede.current_id()
        p.geburtsdatum = self.geburtsdatum.date()
        p.anschrift = self.anschrift.text()
        p.plz = self.plz.text()
        p.ort = self.ort.text()
        p.ortsteil = self.ortsteil.text()
        p.festnetz = self.festnetz.text()
        p.mobil = self.mobil.text()
        p.whatsapp = self.whatsapp.isChecked()
        p.email_privat = self.email_privat.text()
        p.email_geschaeftlich = self.email_geschaeftlich.text()
        p.bemerkung = self.bemerkung.toPlainText()
        p.ist_mitglied = self.ist_mitglied.isChecked()
        p.mitgliedsart_id = self.mitgliedsart.current_id()
        p.eintrittsdatum = self.eintritt.date()
        p.austrittsdatum = self.austritt.date()
        p.familie_id = self.familie.current_id()
        p.oberhaupt = self.oberhaupt.isChecked()
        if p.bank_lesbar:
            p.iban = util.normalize_iban(self.iban.text()) or None
            p.bic = self.bic.text().strip().upper() or None
            p.sepa_mandat = self.mandat.isChecked()
            p.mandatsreferenz = self.mandatsreferenz.text().strip() or None
            p.sepa_mandat_datum = self.mandatsdatum.date()
        return p

    @guarded
    def _save(self) -> None:
        p = self._collect()
        neu = p.id is None
        personen.save_person(self.sess, p)
        if neu and p.ist_mitglied and p.mitgliedsart_id and self.sess.role.manages_contributions:
            jahr = date.today().year
            if p.eintrittsdatum and p.eintrittsdatum.year == jahr and beitraege.list_beitraege(self.sess, jahr):
                info(self, f"Hinweis: Für {jahr} gibt es bereits eine Beitragsliste. Über „Beiträge → "
                           "Beitragsliste erzeugen“ wird der Beitrag für dieses neue Mitglied ergänzt.")
        self.accept()
