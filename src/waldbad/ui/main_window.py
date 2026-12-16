"""Hauptfenster mit Navigation, automatischem Speichern und sauberem Beenden."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QStackedWidget,
    QWidget,
)

from .. import APP_NAME, __version__
from ..core import backup
from ..core.session import Session
from .berichte_page import BerichtePage
from .pages_kasse import BeitraegePage, EinsaetzePage, SepaPage
from .pages_personen import FamilienPage, Page, PersonenPage, UebersichtPage
from .pages_verwaltung import BenutzerPage, LoeschDialog, ProtokollPage, SicherungenPage, StammdatenPage
from .start import PasswordChangeDialog
from .widgets import fehler, guarded, info, warn

AUTOSAVE_MS = 5 * 60 * 1000


class MainWindow(QMainWindow):
    def __init__(self, sess: Session):
        super().__init__()
        self.sess = sess
        self._closing = False
        self.setWindowTitle(self._title())
        self.resize(1280, 800)

        central = QWidget()
        lay = QHBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setFixedWidth(210)
        self.stack = QStackedWidget()
        lay.addWidget(self.nav)
        lay.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.pages: list[Page] = []
        role = sess.role
        self.uebersicht = UebersichtPage(sess)
        self.uebersicht.loeschen_anfordern.connect(self._loeschfristen)
        self._add(self.uebersicht)
        self._add(PersonenPage(sess))
        self._add(FamilienPage(sess))
        self._add(EinsaetzePage(sess))
        if role.manages_contributions:
            self._add(BeitraegePage(sess))
            self._add(SepaPage(sess))
        self._add(BerichtePage(sess))
        self._add(StammdatenPage(sess))
        if role.manages_users:
            self._add(BenutzerPage(sess))
            sich = SicherungenPage(sess)
            sich.restore_requested.connect(self._restore)
            self._add(sich)
        self._add(ProtokollPage(sess))
        self.nav.currentRowChanged.connect(self._switch)

        self._menus()
        self.status_user = QLabel()
        self.status_save = QLabel()
        self.statusBar().addWidget(self.status_user)
        self.statusBar().addPermanentWidget(self.status_save)
        self._update_status()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._autosave)
        self.timer.start(AUTOSAVE_MS)
        self.nav.setCurrentRow(0)
        QTimer.singleShot(300, self._startup_checks)

    def _title(self) -> str:
        ro = " [nur lesen]" if self.sess.readonly else ""
        return f"{APP_NAME} – {Path(self.sess.path).name}{ro}"

    def _add(self, page: Page) -> None:
        self.pages.append(page)
        self.stack.addWidget(page)
        QListWidgetItem(page.titel, self.nav)
        page.changed.connect(self._on_changed)

    def _menus(self) -> None:
        m = self.menuBar().addMenu("&Datei")
        a_save = QAction("Speichern", self, shortcut=QKeySequence.StandardKey.Save)
        a_save.triggered.connect(self._save)
        a_save.setEnabled(not self.sess.readonly)
        a_pw = QAction("Eigenes Passwort ändern …", self)
        a_pw.triggered.connect(self._change_pw)
        a_pw.setEnabled(not self.sess.readonly)
        a_quit = QAction("Beenden", self, shortcut=QKeySequence.StandardKey.Quit)
        a_quit.triggered.connect(self.close)
        for a in (a_save, a_pw):
            m.addAction(a)
        if self.sess.role.manages_users:
            a_import = QAction("Aus Access übernehmen …", self)
            a_import.triggered.connect(self._access_import)
            a_import.setEnabled(not self.sess.readonly)
            m.addAction(a_import)
        m.addSeparator()
        m.addAction(a_quit)
        h = self.menuBar().addMenu("&Hilfe")
        a_about = QAction("Über …", self)
        a_about.triggered.connect(self._about)
        h.addAction(a_about)

    def _switch(self, row: int) -> None:
        if row < 0:
            return
        self.stack.setCurrentIndex(row)
        try:
            self.pages[row].refresh()
        except Exception as exc:  # noqa: BLE001
            fehler(self, f"Die Seite konnte nicht geladen werden: {exc}")

    def _on_changed(self) -> None:
        self._update_status()

    def _update_status(self) -> None:
        ro = "  ·  NUR LESEN" if self.sess.readonly else ""
        self.status_user.setText(f"Angemeldet: {self.sess.display_name} ({self.sess.role.label}){ro}")
        if self.sess.readonly:
            self.status_save.setText("")
        elif self.sess.is_dirty:
            self.status_save.setText("Ungespeicherte Änderungen (Strg+S)")
        else:
            self.status_save.setText(f"Gespeichert · Stand {self.sess.header.saved_at.replace('T', ' ')[:16]}")
        self.setWindowTitle(self._title())

    # ------------------------------------------------------------ Speichern
    def _save(self, quiet: bool = False) -> bool:
        if self.sess.readonly:
            return True
        try:
            res = self.sess.save()
        except OSError as exc:
            fehler(self, f"Speichern fehlgeschlagen:\n{exc}\n\nBitte prüfen, ob der OneDrive-Ordner erreichbar ist.")
            return False
        if res.conflict_path is not None:
            warn(self, res.message, "Speicherkonflikt")
            for p in self.pages:
                p.setEnabled(True)
        elif not quiet and res.saved:
            self.statusBar().showMessage("Gespeichert", 3000)
        self._update_status()
        return res.saved

    def _autosave(self) -> None:
        if self.sess.readonly:
            return
        if self.sess.is_dirty:
            self._save(quiet=True)
        elif self.sess.lock:
            self.sess.lock.heartbeat()

    # ------------------------------------------------------------ Aktionen
    def _startup_checks(self) -> None:
        if self.sess.readonly or not self.sess.role.may_delete_persons:
            return
        from ..services import personen

        kand = personen.loeschkandidaten(self.sess)
        if kand:
            info(self, f"Bei {len(kand)} ausgetretenen Mitgliedern ist die Löschfrist abgelaufen. "
                       "Bitte prüfen Sie die Löschung auf der Übersicht unter „Löschfristen bearbeiten“.")

    def _loeschfristen(self) -> None:
        LoeschDialog(self.sess, self).exec()
        self.uebersicht.refresh()
        self._update_status()

    def _access_import(self) -> None:
        from .import_dialog import starte_import

        erg = starte_import(self.sess, self)
        if erg is None:
            return
        self._save()
        self.pages[self.nav.currentRow()].refresh()
        text = f"Übernommen: {erg.personen} Personen, {erg.einsaetze} Arbeitseinsätze, {erg.familien} Familien."
        if erg.beitraege:
            text += f"\nAngelegte offene Beiträge: {erg.beitraege}."
        info(self, text + "\n\nBitte die Hinweise aus der Vorschau abarbeiten.")
        self._startup_checks()

    @guarded
    def _change_pw(self) -> None:
        dlg = PasswordChangeDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.sess.change_own_password(dlg.alt.text(), dlg.neu.text())
            self._save()
            info(self, "Ihr Passwort wurde geändert.")

    def _about(self) -> None:
        info(self, f"{APP_NAME}\nVersion {__version__}\n\nDaten: {self.sess.path}\n"
                   f"Revision {self.sess.base_revision}, zuletzt gespeichert von {self.sess.header.saved_by}",
             "Über")

    def _restore(self, src: str) -> None:
        if not self._save():
            return
        try:
            backup.restore_backup(Path(src), self.sess.path)
        except OSError as exc:
            fehler(self, f"Wiederherstellen fehlgeschlagen: {exc}")
            return
        if self.sess.lock:
            self.sess.lock.release()
        self.sess.readonly = True
        info(self, "Die Sicherung wurde wiederhergestellt. Das Programm wird jetzt beendet. Bitte neu starten.")
        self._closing = True
        self.sess.close(make_backup=False)
        QApplication.quit()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 - Qt-Name
        if self._closing:
            event.accept()
            return
        self.timer.stop()
        try:
            res = self.sess.close()
        except OSError as exc:
            fehler(self, f"Speichern beim Beenden fehlgeschlagen:\n{exc}\n\nDas Programm bleibt geöffnet.")
            self.timer.start(AUTOSAVE_MS)
            event.ignore()
            return
        if res is not None and res.conflict_path is not None:
            warn(self, res.message, "Speicherkonflikt")
        self._closing = True
        event.accept()
