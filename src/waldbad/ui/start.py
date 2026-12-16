"""Anmeldung: Vereinsdatei wählen oder anlegen, Benutzer anmelden, Sperre setzen."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from .. import APP_NAME, __version__
from ..core import container
from ..core.lock import LockInfo
from ..core.session import Session, SessionError, validate_password
from .widgets import fehler, warn

SETTINGS_ORG = "Waldbadverein"
SETTINGS_APP = "Mitgliederverwaltung"


def settings() -> QSettings:
    return QSettings(SETTINGS_ORG, SETTINGS_APP)


class PasswordChangeDialog(QDialog):
    def __init__(self, parent=None, erzwungen: bool = False, alt_noetig: bool = True):
        super().__init__(parent)
        self.setWindowTitle("Passwort ändern")
        lay = QVBoxLayout(self)
        if erzwungen:
            lbl = QLabel("Bitte legen Sie jetzt ein eigenes Passwort fest (mindestens 10 Zeichen).")
            lbl.setWordWrap(True)
            lay.addWidget(lbl)
        form = QFormLayout()
        self.alt = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.neu = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.neu2 = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        if alt_noetig:
            form.addRow("Bisheriges Passwort:", self.alt)
        form.addRow("Neues Passwort:", self.neu)
        form.addRow("Neues Passwort wiederholen:", self.neu2)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _ok(self) -> None:
        if self.neu.text() != self.neu2.text():
            warn(self, "Die beiden neuen Passwörter stimmen nicht überein.")
            return
        try:
            validate_password(self.neu.text())
        except SessionError as exc:
            warn(self, str(exc))
            return
        self.accept()


class NewFileDialog(QDialog):
    """Neue, leere Vereinsdatei mit erstem Administrator anlegen."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Neue Vereinsdatei anlegen")
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        hinweis = QLabel(
            "Legen Sie die Datei in den gemeinsamen OneDrive-Ordner, damit alle Vorstandsmitglieder "
            "darauf zugreifen können. Sie werden der erste Administrator."
        )
        hinweis.setWordWrap(True)
        lay.addWidget(hinweis)
        form = QFormLayout()
        row = QHBoxLayout()
        self.pfad = QLineEdit()
        btn = QPushButton("Durchsuchen …")
        btn.clicked.connect(self._choose)
        row.addWidget(self.pfad)
        row.addWidget(btn)
        form.addRow("Speicherort:", row)
        self.verein = QLineEdit()
        self.benutzer = QLineEdit()
        self.name = QLineEdit()
        self.pw = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        self.pw2 = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        form.addRow("Name des Vereins:", self.verein)
        form.addRow("Ihr Benutzername:", self.benutzer)
        form.addRow("Ihr Name (Anzeige):", self.name)
        form.addRow("Passwort (mind. 10 Zeichen):", self.pw)
        form.addRow("Passwort wiederholen:", self.pw2)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.session: Session | None = None

    def _choose(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Vereinsdatei anlegen", str(Path.home() / "Mitgliederverwaltung.wbv"),
            "Vereinsdatei (*.wbv)",
        )
        if path:
            if not path.lower().endswith(".wbv"):
                path += ".wbv"
            self.pfad.setText(path)

    def _ok(self) -> None:
        if not self.pfad.text().strip():
            warn(self, "Bitte einen Speicherort wählen.")
            return
        if not self.benutzer.text().strip():
            warn(self, "Bitte einen Benutzernamen eingeben.")
            return
        if self.pw.text() != self.pw2.text():
            warn(self, "Die beiden Passwörter stimmen nicht überein.")
            return
        try:
            self.session = Session.create(
                Path(self.pfad.text().strip()),
                self.benutzer.text().strip(),
                self.name.text().strip() or self.benutzer.text().strip(),
                self.pw.text(),
                verein_name=self.verein.text().strip(),
            )
        except (SessionError, OSError) as exc:
            warn(self, str(exc))
            return
        self.accept()


class LoginDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} – Anmeldung")
        self.setMinimumWidth(520)
        self.session: Session | None = None
        s = settings()

        lay = QVBoxLayout(self)
        titel = QLabel(f"<h2>{APP_NAME}</h2><span style='color:#666'>Version {__version__}</span>")
        lay.addWidget(titel)

        form = QFormLayout()
        row = QHBoxLayout()
        self.pfad = QLineEdit(s.value("letzte_datei", "", str))
        self.pfad.setPlaceholderText("Vereinsdatei (*.wbv) im OneDrive-Ordner")
        btn = QPushButton("Durchsuchen …")
        btn.clicked.connect(self._choose)
        row.addWidget(self.pfad)
        row.addWidget(btn)
        form.addRow("Vereinsdatei:", row)
        self.benutzer = QLineEdit(s.value("letzter_benutzer", "", str))
        self.pw = QLineEdit(echoMode=QLineEdit.EchoMode.Password)
        form.addRow("Benutzername:", self.benutzer)
        form.addRow("Passwort:", self.pw)
        lay.addLayout(form)

        bb = QDialogButtonBox()
        self.btn_login = bb.addButton("Anmelden", QDialogButtonBox.ButtonRole.AcceptRole)
        btn_neu = bb.addButton("Neue Vereinsdatei …", QDialogButtonBox.ButtonRole.ActionRole)
        bb.addButton("Beenden", QDialogButtonBox.ButtonRole.RejectRole)
        self.btn_login.clicked.connect(self._login)
        btn_neu.clicked.connect(self._new)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        (self.pw if self.benutzer.text() else self.benutzer).setFocus()

    def _choose(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Vereinsdatei öffnen", self.pfad.text(), "Vereinsdatei (*.wbv)")
        if path:
            self.pfad.setText(path)

    def _new(self) -> None:
        dlg = NewFileDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.session is not None:
            self.session = dlg.session
            self._remember()
            self.accept()

    def _remember(self) -> None:
        s = settings()
        s.setValue("letzte_datei", str(self.session.path))
        s.setValue("letzter_benutzer", self.session.user)

    def _login(self) -> None:
        path = Path(self.pfad.text().strip())
        if not path.is_file():
            warn(self, "Die Vereinsdatei wurde nicht gefunden. Bitte den Speicherort prüfen.")
            return
        self.setCursor(Qt.CursorShape.WaitCursor)
        try:
            sess = Session.login(path, self.benutzer.text(), self.pw.text())
            other = sess.acquire_lock()
            if other is not None and not self._handle_lock(sess, other):
                return
            sess.load()
        except container.WrongPasswordError as exc:
            warn(self, str(exc))
            self.pw.clear()
            self.pw.setFocus()
            return
        except (container.ContainerError, SessionError, OSError, RuntimeError) as exc:
            fehler(self, str(exc))
            return
        finally:
            self.unsetCursor()

        if sess.slot.must_change_password and not sess.readonly:
            dlg = PasswordChangeDialog(self, erzwungen=True, alt_noetig=False)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                sess.close(make_backup=False)
                return
            try:
                sess.change_own_password(self.pw.text(), dlg.neu.text())
                sess.save()
            except (SessionError, container.WrongPasswordError) as exc:
                warn(self, str(exc))
                sess.close(make_backup=False)
                return
        self.session = sess
        self._remember()
        self.accept()

    def _handle_lock(self, sess: Session, other: LockInfo) -> bool:
        """Fragt nach, wie mit einer fremden Sperre umgegangen wird. True = weiter."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Datei wird gerade bearbeitet")
        text = f"Die Vereinsdatei ist geöffnet von {other.describe()}."
        eigene = other.user.lower() == sess.user.lower()
        if other.is_stale:
            text += "\n\nDie Sperre ist älter als 12 Stunden (z. B. nach einem Absturz)."
        elif eigene:
            text += (
                "\n\nDas ist Ihr eigener Benutzer. Wenn das Programm zuvor abgestürzt ist und die Datei "
                "an keinem anderen PC geöffnet ist, können Sie die Sperre aufheben."
            )
        box.setText(text + "\n\nSie können die Daten nur lesen, bis die Datei wieder frei ist.")
        btn_lesen = box.addButton("Nur lesen", QMessageBox.ButtonRole.AcceptRole)
        btn_brechen = None
        if (other.is_stale and sess.role.manages_users) or eigene:
            btn_brechen = box.addButton("Sperre aufheben", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is btn_lesen:
            sess.readonly = True
            return True
        if btn_brechen is not None and clicked is btn_brechen:
            again = sess.acquire_lock(force=True)
            if again is not None:
                warn(self, "Die Sperre konnte nicht übernommen werden. Bitte später erneut versuchen.")
                return False
            return True
        return False
