"""Programmstart."""

from __future__ import annotations

import sys

from PySide6.QtCore import QLibraryInfo, QLocale, Qt, QTranslator
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication, QDialog

from . import APP_NAME, __version__

STYLE = """
QWidget { font-size: 10pt; }
QLabel#heading { font-size: 16pt; font-weight: 600; padding: 4px 0 8px 0; }
QLabel#subheading { font-size: 11pt; }
QLabel#card { background: #f6f8fb; border: 1px solid #dde3ea; border-radius: 6px; padding: 10px; }
QListWidget#nav { background: #22364d; color: #e8eef5; border: none; font-size: 11pt; padding-top: 8px; }
QListWidget#nav::item { padding: 9px 14px; }
QListWidget#nav::item:selected { background: #3b6ea5; color: white; }
QPushButton { padding: 5px 12px; }
QPushButton#primary { background: #3b6ea5; color: white; font-weight: 600; border-radius: 4px; padding: 6px 14px; }
QPushButton#primary:disabled { background: #a8b8c8; }
QStackedWidget > QWidget { margin: 8px; }
QTableView { gridline-color: #e3e7ec; }
QHeaderView::section { background: #eef3f8; padding: 4px; border: none; border-bottom: 1px solid #c9d3de; }
"""


def create_app(argv: list[str] | None = None) -> QApplication:
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("Waldbadverein")
    QLocale.setDefault(QLocale(QLocale.Language.German, QLocale.Country.Germany))
    # Standardknöpfe wie „Abbrechen“, „Ja“, „Nein“ auf Deutsch
    if not getattr(app, "_waldbad_translator", None):
        translator = QTranslator(app)
        if translator.load("qtbase_de", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
            app.installTranslator(translator)
            app._waldbad_translator = translator
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    try:
        from importlib import resources

        icon = resources.files("waldbad.resources").joinpath("icon.png")
        if icon.is_file():
            app.setWindowIcon(QIcon(str(icon)))
    except (ModuleNotFoundError, OSError):
        pass
    return app


def main() -> int:
    if "--selbsttest" in sys.argv:
        from .selbsttest import run

        return run()
    app = create_app()
    from .ui.main_window import MainWindow
    from .ui.start import LoginDialog

    login = LoginDialog()
    if login.exec() != QDialog.DialogCode.Accepted or login.session is None:
        return 0
    win = MainWindow(login.session)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
