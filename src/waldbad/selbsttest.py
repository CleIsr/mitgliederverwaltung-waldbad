"""Selbsttest des fertigen Programms (Aufruf: Mitgliederverwaltung.exe --selbsttest).

Prüft ohne echte Daten, ob alle mitgelieferten Bestandteile vorhanden sind:
Verschlüsselung, Datenbank, SEPA-Prüfschema, PDF- und Excel-Ausgabe sowie die
deutsche Oberfläche. Rückgabewert 0 bedeutet: alles in Ordnung.
"""

from __future__ import annotations

import sys
import tempfile
import traceback
from pathlib import Path


def run() -> int:
    from .app import create_app
    from .core import crypto
    from .core.session import Session
    from .services import berichte, export, pdf, sepa

    schritte = []
    try:
        app = create_app([sys.argv[0]])
        schritte.append("Oberfläche")
        if not getattr(app, "_waldbad_translator", None):
            raise RuntimeError("Deutsche Qt-Übersetzung fehlt")
        sepa._load_schema()
        schritte.append("SEPA-Schema")
        with tempfile.TemporaryDirectory() as tmp:
            pfad = Path(tmp) / "selbsttest.wbv"
            sess = Session.create(
                pfad, "admin", "Selbsttest", "Selbsttest-Passwort-1", verein_name="Selbsttest",
                kdf=crypto.KdfParams(n=2**12, r=8, p=1), lock_confirm_delay=0,
            )
            sess.save()
            sess.close(make_backup=True)
            sess = Session.login(pfad, "admin", "Selbsttest-Passwort-1")
            sess.acquire_lock(confirm_delay=0)
            sess.load()
            schritte.append("Vereinsdatei")
            bericht = berichte.erzeuge(sess, "aktive")
            pdf.bericht_pdf(bericht, Path(tmp) / "test.pdf", "Selbsttest")
            export.bericht_xlsx(bericht, Path(tmp) / "test.xlsx")
            schritte.append("PDF und Excel")
            sess.close(make_backup=False)
    except Exception:  # noqa: BLE001
        text = f"Selbsttest FEHLGESCHLAGEN nach: {', '.join(schritte) or '-'}\n\n{traceback.format_exc()}"
        _melden(text, ok=False)
        return 1
    _melden(f"Selbsttest in Ordnung: {', '.join(schritte)}", ok=True)
    return 0


def _melden(text: str, ok: bool) -> None:
    """Ausgabe auf der Konsole; im Fensterbetrieb (ohne Konsole) zusätzlich als Meldung."""
    if sys.stdout is not None:
        print(text, file=sys.stdout if ok else sys.stderr)
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QMessageBox

    if QGuiApplication.instance() is not None and QGuiApplication.platformName() != "offscreen":
        box = QMessageBox.information if ok else QMessageBox.critical
        box(None, "Selbsttest", text)
