"""Seiten Stammdaten, Benutzer, Sicherungen und Änderungsprotokoll; Dialog Löschfristen."""

from __future__ import annotations

import shutil
from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core import backup
from ..core.roles import Role
from ..services import export, personen, stammdaten, util
from .pages_personen import Page
from .widgets import (
    DataTable,
    IdCombo,
    MoneyEdit,
    button_row,
    frage,
    guarded,
    heading,
    info,
    warn,
)


# ------------------------------------------------------------------ Stammdaten


class StammdatenPage(Page):
    titel = "Stammdaten"

    def __init__(self, sess, parent=None):
        super().__init__(sess, parent)
        self.darf = self.schreibbar and sess.role.manages_master_data
        lay = QVBoxLayout(self)
        lay.addWidget(heading("Stammdaten"))
        if not sess.role.manages_master_data:
            lbl = QLabel("Stammdaten kann nur der Administrator ändern.")
            lbl.setStyleSheet("color:#666")
            lay.addWidget(lbl)
        tabs = QTabWidget()
        lay.addWidget(tabs, 1)
        tabs.addTab(self._tab_verein(), "Verein")
        tabs.addTab(self._tab_arten(), "Mitgliedsarten und Beiträge")
        tabs.addTab(self._tab_kategorien(), "Tätigkeitskategorien")
        tabs.addTab(self._tab_listen(), "Anreden und Geschlechter")
        tabs.addTab(self._tab_regeln(), "Regeln")

    # Verein ---------------------------------------------------------------
    def _tab_verein(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        g1 = QGroupBox("Verein und Bankverbindung")
        f1 = QFormLayout(g1)
        self.v_name = QLineEdit()
        self.v_anschrift = QLineEdit()
        self.v_plz = QLineEdit()
        self.v_ort = QLineEdit()
        self.v_inhaber = QLineEdit()
        self.v_glaeubiger = QLineEdit()
        self.v_glaeubiger.setPlaceholderText("z. B. DE98ZZZ09999999999")
        self.v_iban = QLineEdit()
        self.v_bic = QLineEdit()
        for lbl, wdg in (("Name:", self.v_name), ("Anschrift:", self.v_anschrift), ("PLZ:", self.v_plz),
                         ("Ort:", self.v_ort), ("Kontoinhaber:", self.v_inhaber),
                         ("Gläubiger-ID:", self.v_glaeubiger), ("IBAN:", self.v_iban), ("BIC:", self.v_bic)):
            f1.addRow(lbl, wdg)
        lay.addWidget(g1)
        g2 = QGroupBox("E-Mail-Konto für den Versand (SMTP)")
        f2 = QFormLayout(g2)
        self.v_host = QLineEdit()
        self.v_host.setPlaceholderText("z. B. smtp.example.org")
        self.v_port = QSpinBox()
        self.v_port.setRange(1, 65535)
        self.v_tls = QCheckBox("STARTTLS verwenden (Port 587); Port 465 nutzt immer SSL")
        self.v_user = QLineEdit()
        self.v_pass = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.v_abs = QLineEdit()
        for lbl, wdg in (("Server:", self.v_host), ("Port:", self.v_port), ("", self.v_tls),
                         ("Benutzername:", self.v_user), ("Passwort:", self.v_pass), ("Absender-Adresse:", self.v_abs)):
            f2.addRow(lbl, wdg)
        lay.addWidget(g2)
        b = QPushButton("Vereinsdaten speichern")
        b.clicked.connect(self._save_verein)
        b.setEnabled(self.darf)
        lay.addLayout(button_row(b))
        lay.addStretch(1)
        return w

    def _load_verein(self) -> None:
        v = stammdaten.get_verein(self.sess)
        self.v_name.setText(v.name)
        self.v_anschrift.setText(v.anschrift)
        self.v_plz.setText(v.plz)
        self.v_ort.setText(v.ort)
        self.v_inhaber.setText(v.kontoinhaber)
        self.v_glaeubiger.setText(v.glaeubiger_id)
        self.v_iban.setText(util.format_iban(v.iban) if v.iban else "")
        self.v_bic.setText(v.bic)
        self.v_host.setText(v.smtp_host)
        self.v_port.setValue(v.smtp_port)
        self.v_tls.setChecked(v.smtp_tls)
        self.v_user.setText(v.smtp_user)
        self.v_pass.setText(v.smtp_pass or "")
        self.v_abs.setText(v.smtp_absender)
        bank = self.sess.keys.bank_key is not None
        for wdg in (self.v_iban, self.v_pass):
            wdg.setEnabled(bank and self.darf)

    @guarded
    def _save_verein(self) -> None:
        v = stammdaten.Verein(
            name=self.v_name.text(), anschrift=self.v_anschrift.text(), plz=self.v_plz.text(), ort=self.v_ort.text(),
            glaeubiger_id=self.v_glaeubiger.text(), kontoinhaber=self.v_inhaber.text(),
            iban=util.normalize_iban(self.v_iban.text()) or None, bic=self.v_bic.text(),
            smtp_host=self.v_host.text(), smtp_port=self.v_port.value(), smtp_user=self.v_user.text(),
            smtp_pass=self.v_pass.text() or None, smtp_absender=self.v_abs.text(), smtp_tls=self.v_tls.isChecked(),
        )
        stammdaten.save_verein(self.sess, v)
        info(self, "Die Vereinsdaten wurden gespeichert.")
        self.notify()

    # Mitgliedsarten -------------------------------------------------------
    def _tab_arten(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.arten = DataTable(["Mitgliedsart", "Familie", "aktiv", "aktueller Beitrag"])
        self.saetze = DataTable(["Mitgliedsart", "gültig ab Jahr", "Betrag"])
        lay.addWidget(QLabel("Mitgliedsarten"))
        lay.addWidget(self.arten, 1)
        b1 = QPushButton("Neue Mitgliedsart …")
        b2 = QPushButton("Bearbeiten …")
        b1.clicked.connect(lambda: self._edit_art(None))
        b2.clicked.connect(lambda: self._edit_art(self.arten.selected_key()))
        self.arten.activated_key.connect(self._edit_art)
        lay.addLayout(button_row(b1, b2))
        lay.addWidget(QLabel("Beitragssätze (eine Erhöhung gilt ab dem angegebenen Jahr, frühere Jahre bleiben)"))
        lay.addWidget(self.saetze, 1)
        b3 = QPushButton("Beitragssatz festlegen …")
        b4 = QPushButton("Beitragssatz löschen")
        b3.clicked.connect(self._satz)
        b4.clicked.connect(self._satz_del)
        lay.addLayout(button_row(b3, b4))
        for b in (b1, b2, b3, b4):
            b.setEnabled(self.darf)
        return w

    def _load_arten(self) -> None:
        jahr = date.today().year
        arten = stammdaten.mitgliedsarten(self.sess)
        self.arten.set_rows([
            (m.id, [m.bezeichnung, "ja" if m.ist_familie else "", "ja" if m.aktiv else "nein",
                    util.cent_to_str(stammdaten.beitrag_fuer(self.sess, m.id, jahr))])
            for m in arten
        ])
        namen = {m.id: m.bezeichnung for m in arten}
        self.saetze.set_rows([
            (s.id, [namen.get(s.mitgliedsart_id, "?"), str(s.gueltig_ab_jahr), util.cent_to_str(s.betrag_cent)])
            for s in stammdaten.beitragssaetze(self.sess)
        ])

    @guarded
    def _edit_art(self, mid) -> None:
        if not self.darf:
            return
        m = next((m for m in stammdaten.mitgliedsarten(self.sess) if m.id == mid), None) or \
            stammdaten.Mitgliedsart(None, "")
        dlg = QDialog(self)
        dlg.setWindowTitle("Mitgliedsart")
        form = QFormLayout(dlg)
        name = QLineEdit(m.bezeichnung)
        fam = QCheckBox("Familienmitgliedschaft (nur das Oberhaupt zahlt)")
        fam.setChecked(m.ist_familie)
        aktiv = QCheckBox("in der Auswahl anzeigen")
        aktiv.setChecked(m.aktiv)
        form.addRow("Bezeichnung:", name)
        form.addRow("", fam)
        form.addRow("", aktiv)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            m.bezeichnung, m.ist_familie, m.aktiv = name.text(), fam.isChecked(), aktiv.isChecked()
            stammdaten.save_mitgliedsart(self.sess, m)
            self._load_arten()
            self.notify()

    @guarded
    def _satz(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Beitragssatz festlegen")
        form = QFormLayout(dlg)
        art = IdCombo([(m.id, m.bezeichnung) for m in stammdaten.mitgliedsarten(self.sess)], leer=None)
        art.set_current_id(self.arten.selected_key())
        jahr = QSpinBox()
        jahr.setRange(1990, 2100)
        jahr.setValue(date.today().year + 1)
        betrag = MoneyEdit()
        form.addRow("Mitgliedsart:", art)
        form.addRow("gültig ab Jahr:", jahr)
        form.addRow("Betrag (€):", betrag)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            stammdaten.set_beitragssatz(self.sess, art.current_id(), jahr.value(), betrag.cent())
            self._load_arten()
            self.notify()

    @guarded
    def _satz_del(self) -> None:
        sid = self.saetze.selected_key()
        if sid is not None and frage(self, "Diesen Beitragssatz löschen?"):
            stammdaten.delete_beitragssatz(self.sess, sid)
            self._load_arten()
            self.notify()

    # Kategorien -----------------------------------------------------------
    def _tab_kategorien(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.kat = DataTable(["Kategorie", "in Auswahl", "zählt für Freikarte"])
        self.kat.activated_key.connect(self._edit_kat)
        lay.addWidget(self.kat, 1)
        b1 = QPushButton("Neue Kategorie …")
        b2 = QPushButton("Bearbeiten …")
        b1.clicked.connect(lambda: self._edit_kat(None))
        b2.clicked.connect(lambda: self._edit_kat(self.kat.selected_key()))
        for b in (b1, b2):
            b.setEnabled(self.darf)
        lay.addLayout(button_row(b1, b2))
        return w

    def _load_kat(self) -> None:
        self.kat.set_rows([
            (k.id, [k.bezeichnung, "ja" if k.aktiv else "nein", "ja" if k.zaehlt_freikarte else "nein"])
            for k in stammdaten.kategorien(self.sess)
        ])

    @guarded
    def _edit_kat(self, kid) -> None:
        if not self.darf:
            return
        k = next((k for k in stammdaten.kategorien(self.sess) if k.id == kid), None) or stammdaten.Kategorie(None, "")
        dlg = QDialog(self)
        dlg.setWindowTitle("Tätigkeitskategorie")
        form = QFormLayout(dlg)
        name = QLineEdit(k.bezeichnung)
        aktiv = QCheckBox("in der Auswahl anzeigen")
        aktiv.setChecked(k.aktiv)
        zf = QCheckBox("Stunden zählen für die Freikarte")
        zf.setChecked(k.zaehlt_freikarte)
        form.addRow("Bezeichnung:", name)
        form.addRow("", aktiv)
        form.addRow("", zf)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            k.bezeichnung, k.aktiv, k.zaehlt_freikarte = name.text(), aktiv.isChecked(), zf.isChecked()
            stammdaten.save_kategorie(self.sess, k)
            self._load_kat()
            self.notify()

    # Anreden / Geschlechter ------------------------------------------------
    def _tab_listen(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        self.anreden = DataTable(["Briefanrede"])
        self.geschl = DataTable(["Geschlecht"])
        for table, tab, titel in ((self.anreden, "anrede", "Briefanrede"), (self.geschl, "geschlecht", "Geschlecht")):
            col = QVBoxLayout()
            col.addWidget(table, 1)
            b1 = QPushButton("Neu …")
            b2 = QPushButton("Ändern …")
            b1.clicked.connect(lambda _=False, t=tab, ti=titel: self._lookup(t, ti, None))
            b2.clicked.connect(lambda _=False, t=tab, ti=titel, tb=table: self._lookup(t, ti, tb.selected_key()))
            for b in (b1, b2):
                b.setEnabled(self.darf)
            col.addLayout(button_row(b1, b2))
            lay.addLayout(col)
        return w

    def _load_listen(self) -> None:
        self.anreden.set_rows([(i, [t]) for i, t in stammdaten.anreden(self.sess)])
        self.geschl.set_rows([(i, [t]) for i, t in stammdaten.geschlechter(self.sess)])

    @guarded
    def _lookup(self, table: str, titel: str, rid) -> None:
        current = dict(stammdaten.anreden(self.sess) if table == "anrede" else stammdaten.geschlechter(self.sess))
        text, ok = QInputDialog.getText(self, titel, f"{titel}:", text=current.get(rid, ""))
        if ok and text.strip():
            stammdaten.save_lookup(self.sess, table, [(rid, text)])
            self._load_listen()
            self.notify()

    # Regeln ------------------------------------------------------------------
    def _tab_regeln(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        g = QGroupBox("Freikarten")
        f = QFormLayout(g)
        self.r_kind_ab = QSpinBox()
        self.r_kind_bis = QSpinBox()
        self.r_senior = QSpinBox()
        self.r_std = QLineEdit()
        for s in (self.r_kind_ab, self.r_kind_bis, self.r_senior):
            s.setRange(0, 120)
        f.addRow("Kinder ab Alter:", self.r_kind_ab)
        f.addRow("Kinder bis Alter:", self.r_kind_bis)
        f.addRow("Senioren ab Alter:", self.r_senior)
        f.addRow("Mindest-Arbeitsstunden im Jahr:", self.r_std)
        lay.addWidget(g)
        g2 = QGroupBox("Weitere Regeln")
        f2 = QFormLayout(g2)
        self.r_fam = QSpinBox()
        self.r_fam.setRange(0, 120)
        self.r_loesch = QSpinBox()
        self.r_loesch.setRange(0, 120)
        self.r_praefix = QLineEdit()
        f2.addRow("Familienmitgliedschaft: Kinder höchstens bis Alter:", self.r_fam)
        f2.addRow("Löschfrist nach Austritt (Monate):", self.r_loesch)
        f2.addRow("Präfix für Mandatsreferenzen:", self.r_praefix)
        lay.addWidget(g2)
        b = QPushButton("Regeln speichern")
        b.clicked.connect(self._save_regeln)
        b.setEnabled(self.darf)
        lay.addLayout(button_row(b))
        lay.addStretch(1)
        return w

    def _load_regeln(self) -> None:
        gi = lambda k, d: stammdaten.get_int_setting(self.sess, k, d)  # noqa: E731
        self.r_kind_ab.setValue(gi("freikarte_kind_ab", 7))
        self.r_kind_bis.setValue(gi("freikarte_kind_bis", 13))
        self.r_senior.setValue(gi("freikarte_senior_ab", 76))
        self.r_std.setText(stammdaten.get_setting(self.sess, "freikarte_min_stunden", "3"))
        self.r_fam.setValue(gi("familie_max_alter", 18))
        self.r_loesch.setValue(gi("loeschfrist_monate", 1))
        self.r_praefix.setText(stammdaten.get_setting(self.sess, "mandatsreferenz_praefix", "WBV"))

    @guarded
    def _save_regeln(self) -> None:
        try:
            std = float(self.r_std.text().replace(",", "."))
        except ValueError as exc:
            raise ValueError("Die Mindest-Arbeitsstunden müssen eine Zahl sein.") from exc
        praefix = self.r_praefix.text().strip()
        if not praefix or util.sepa_text(praefix, 20) != praefix or " " in praefix:
            raise ValueError("Das Präfix darf nur Buchstaben, Ziffern und Bindestriche enthalten.")
        for key, value in (("freikarte_kind_ab", self.r_kind_ab.value()), ("freikarte_kind_bis", self.r_kind_bis.value()),
                           ("freikarte_senior_ab", self.r_senior.value()), ("freikarte_min_stunden", f"{std:g}"),
                           ("familie_max_alter", self.r_fam.value()), ("loeschfrist_monate", self.r_loesch.value()),
                           ("mandatsreferenz_praefix", praefix)):
            stammdaten.set_setting(self.sess, key, str(value))
        info(self, "Die Regeln wurden gespeichert.")
        self.notify()

    def refresh(self) -> None:
        self._load_verein()
        self._load_arten()
        self._load_kat()
        self._load_listen()
        self._load_regeln()


# ------------------------------------------------------------------ Benutzer


class BenutzerPage(Page):
    titel = "Benutzer"

    def __init__(self, sess, parent=None):
        super().__init__(sess, parent)
        lay = QVBoxLayout(self)
        lay.addWidget(heading("Benutzer"))
        hinweis = QLabel(
            "Neue Benutzer und zurückgesetzte Passwörter müssen beim ersten Anmelden ein eigenes Passwort "
            "festlegen. Die Rolle Vorstand sieht keine Bankdaten und keine Beiträge."
        )
        hinweis.setWordWrap(True)
        lay.addWidget(hinweis)
        self.table = DataTable(["Benutzername", "Name", "Rolle", "muss Passwort ändern"])
        lay.addWidget(self.table, 1)
        b1 = QPushButton("Neuer Benutzer …")
        b2 = QPushButton("Passwort zurücksetzen …")
        b3 = QPushButton("Rolle ändern …")
        b4 = QPushButton("Entfernen")
        b1.clicked.connect(self._new)
        b2.clicked.connect(self._reset)
        b3.clicked.connect(self._role)
        b4.clicked.connect(self._remove)
        for b in (b1, b2, b3, b4):
            b.setEnabled(self.schreibbar)
        lay.addLayout(button_row(b1, b2, b3, b4))

    def refresh(self) -> None:
        self.table.set_rows([
            (s.user, [s.user, s.display_name, s.role.label, "ja" if s.must_change_password else ""])
            for s in self.sess.list_users()
        ])

    def _start_pw(self, titel: str) -> str | None:
        pw, ok = QInputDialog.getText(self, titel, "Startpasswort (mind. 10 Zeichen, bitte persönlich mitteilen):",
                                      QLineEdit.EchoMode.Password)
        return pw if ok else None

    @guarded
    def _new(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Neuer Benutzer")
        form = QFormLayout(dlg)
        user = QLineEdit()
        name = QLineEdit()
        rolle = QComboBox()
        for r in Role:
            rolle.addItem(r.label, r)
        rolle.setCurrentIndex(rolle.findData(Role.VORSTAND))
        pw = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        form.addRow("Benutzername:", user)
        form.addRow("Name:", name)
        form.addRow("Rolle:", rolle)
        form.addRow("Startpasswort:", pw)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.sess.add_user(user.text(), name.text(), rolle.currentData(), pw.text())
            self.refresh()
            self.notify()

    @guarded
    def _reset(self) -> None:
        u = self.table.selected_key()
        if u is None:
            return
        pw = self._start_pw("Passwort zurücksetzen")
        if pw is not None:
            self.sess.reset_password(u, pw)
            self.refresh()
            self.notify()

    @guarded
    def _role(self) -> None:
        u = self.table.selected_key()
        if u is None:
            return
        rollen = [r.label for r in Role]
        label, ok = QInputDialog.getItem(self, "Rolle ändern", "Neue Rolle:", rollen, editable=False)
        if not ok:
            return
        pw = self._start_pw("Neues Startpasswort")
        if pw is not None:
            self.sess.change_role(u, next(r for r in Role if r.label == label), pw)
            self.refresh()
            self.notify()

    @guarded
    def _remove(self) -> None:
        u = self.table.selected_key()
        if u is not None and frage(self, f"Benutzer {u} entfernen?"):
            self.sess.remove_user(u)
            self.refresh()
            self.notify()


# ------------------------------------------------------------------ Sicherungen


class SicherungenPage(Page):
    titel = "Sicherungen"
    restore_requested = Signal(object)

    def __init__(self, sess, parent=None):
        super().__init__(sess, parent)
        lay = QVBoxLayout(self)
        lay.addWidget(heading("Sicherungen"))
        lbl = QLabel(
            f"Bei jedem Schließen wird eine verschlüsselte Sicherung im Ordner „{backup.BACKUP_DIR_NAME}“ neben der "
            "Vereinsdatei angelegt. Aufbewahrt werden die letzten 30 Sicherungen und je eine pro Monat."
        )
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        self.table = DataTable(["Sicherung vom", "Datei", "Größe"])
        lay.addWidget(self.table, 1)
        b1 = QPushButton("Wiederherstellen …")
        b2 = QPushButton("Sicherung kopieren nach …")
        b3 = QPushButton("Jetzt sichern")
        b4 = QPushButton("Personenliste als Excel (ohne Bankdaten) …")
        b1.clicked.connect(self._restore)
        b2.clicked.connect(self._copy)
        b3.clicked.connect(self._now)
        b4.clicked.connect(self._excel)
        b1.setEnabled(self.schreibbar and sess.role.manages_users)
        b3.setEnabled(self.schreibbar)
        lay.addLayout(button_row(b3, b2, b1, b4))

    def refresh(self) -> None:
        self.table.set_rows([
            (str(b.path), [b.label, b.path.name, f"{b.path.stat().st_size / 1024:.0f} KB"])
            for b in backup.list_backups(self.sess.path)
        ])

    @guarded
    def _now(self) -> None:
        res = self.sess.save()
        if not res.saved and res.conflict_path:
            warn(self, res.message)
            return
        backup.create_backup(self.sess.path)
        self.refresh()

    @guarded
    def _copy(self) -> None:
        src = self.table.selected_key()
        if src is None:
            return
        target = QFileDialog.getExistingDirectory(self, "Zielordner (z. B. USB-Stick)")
        if target:
            shutil.copy2(src, target)
            info(self, "Die verschlüsselte Sicherung wurde kopiert. Sie lässt sich nur mit einem Benutzerkonto öffnen.")

    def _restore(self) -> None:
        src = self.table.selected_key()
        if src is None:
            return
        if frage(self, "Die Vereinsdatei wird durch diese Sicherung ersetzt. Der aktuelle Stand wird vorher selbst "
                       "gesichert. Danach wird das Programm beendet und muss neu gestartet werden.\n\nFortfahren?"):
            self.restore_requested.emit(src)

    @guarded
    def _excel(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Personenliste speichern", "Personen.xlsx", "Excel-Datei (*.xlsx)")
        if path:
            export.datensicherung_xlsx(self.sess, path)
            warn(self, "Diese Excel-Datei ist nicht verschlüsselt. Bitte sicher aufbewahren und nicht weitergeben.")


# ------------------------------------------------------------------ Protokoll


class ProtokollPage(Page):
    titel = "Änderungsprotokoll"

    def __init__(self, sess, parent=None):
        super().__init__(sess, parent)
        lay = QVBoxLayout(self)
        lay.addWidget(heading("Änderungsprotokoll"))
        self.suche = QLineEdit()
        self.suche.setPlaceholderText("Filtern nach Benutzer, Aktion, Details …")
        self.suche.textChanged.connect(self.refresh)
        lay.addWidget(self.suche)
        self.table = DataTable(["Zeit", "Benutzer", "Aktion", "Bereich", "Details"])
        lay.addWidget(self.table, 1)

    def refresh(self) -> None:
        like = f"%{self.suche.text().strip().lower()}%"
        rows = self.sess.conn.execute(
            "SELECT * FROM protokoll WHERE lower(benutzer||' '||aktion||' '||details||' '||tabelle) LIKE ? "
            "ORDER BY id DESC LIMIT 2000",
            (like,),
        )
        from .widgets import Cell

        self.table.set_rows([
            (r["id"], [Cell(r["zeit"], r["zeit"]), r["benutzer"], r["aktion"], r["tabelle"], r["details"]])
            for r in rows
        ])


# ------------------------------------------------------------------ Löschfristen


class LoeschDialog(QDialog):
    def __init__(self, sess, parent=None):
        super().__init__(parent)
        self.sess = sess
        self.setWindowTitle("Löschfristen")
        self.resize(640, 420)
        lay = QVBoxLayout(self)
        monate = stammdaten.get_int_setting(sess, "loeschfrist_monate", 1)
        lbl = QLabel(
            f"Bei diesen ausgetretenen Mitgliedern ist die Löschfrist ({monate} Monat(e) nach Austritt) abgelaufen. "
            "Beim Löschen werden Kontaktdaten, Geburtsdatum, Bankdaten und Bemerkungen entfernt. Name, "
            "Mitgliedsart, Eintritts- und Austrittsdatum sowie Beiträge und Arbeitseinsätze bleiben erhalten."
        )
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        self.table = DataTable(["Name", "Austritt"], multi=True)
        lay.addWidget(self.table, 1)
        bb = QDialogButtonBox()
        b_del = bb.addButton("Markierte löschen", QDialogButtonBox.ButtonRole.ActionRole)
        b_all = bb.addButton("Alle löschen", QDialogButtonBox.ButtonRole.ActionRole)
        bb.addButton("Schließen", QDialogButtonBox.ButtonRole.RejectRole)
        b_del.clicked.connect(lambda: self._delete(self.table.selected_keys()))
        b_all.clicked.connect(lambda: self._delete(self.table.all_keys()))
        bb.rejected.connect(self.accept)
        lay.addWidget(bb)
        self._fill()

    def _fill(self) -> None:
        from .widgets import date_cell

        self.table.set_rows([(p.id, [p.anzeigename, date_cell(p.austrittsdatum)])
                             for p in personen.loeschkandidaten(self.sess)])

    @guarded
    def _delete(self, ids) -> None:
        if not ids:
            return
        if not frage(self, f"Persönliche Daten von {len(ids)} Person(en) endgültig löschen?"):
            return
        for pid in ids:
            personen.persoenliche_daten_loeschen(self.sess, pid)
        self._fill()
