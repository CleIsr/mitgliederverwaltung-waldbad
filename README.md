# Mitgliederverwaltung Waldbad

Eigenständiges Windows-Programm zur Verwaltung der Mitglieder, Familien,
Arbeitseinsätze und Beiträge des Waldbadvereins, mit SEPA-Lastschrift als XML
(pain.008.001.08), Berichten als PDF und Excel sowie Vorabankündigung per Brief
und E-Mail. Es löst die bisherige Access-Datenbank ab.

## Für Anwender

Das fertige Programm `Mitgliederverwaltung.exe` braucht keine Installation.
Die Vereinsdaten liegen verschlüsselt in einer `.wbv`-Datei im gemeinsamen
OneDrive-Ordner. Es kann immer nur eine Person gleichzeitig ändern; alle
anderen öffnen die Datei dann schreibgeschützt. Bei jedem Speichern legt das
Programm eine Sicherung im Ordner `Sicherungen` neben der Vereinsdatei an.

Rollen: **Administrator** (alles, Benutzer verwalten), **Kassierer** (Personen,
Beiträge, SEPA, Bankdaten), **Vorstand** (Personen und Berichte, keine Bankdaten).

### Übernahme aus Access (einmalig)

1. Neue, leere Vereinsdatei anlegen und als Administrator anmelden.
2. Menü **Datei → Aus Access übernehmen …** und die bisherige `.accdb` wählen.
   Dafür muss auf dem PC Microsoft Access oder die kostenlose „Microsoft Access
   Database Engine 2016 Redistributable“ (64 Bit) installiert sein.
   Alternativ die Access-Tabellen nach Excel exportieren und den Ordner wählen.
3. Vorschau prüfen, übernehmen, danach die angezeigten Hinweise abarbeiten.

Die Access-Datei wird dabei nur gelesen.

## Für Entwickler

```
python -m venv .venv
.venv\Scripts\pip install -e ".[dev]"      # Linux: .venv/bin/pip …
.venv\Scripts\python -m waldbad             # Programm starten
.venv\Scripts\pytest -q                     # Tests
.venv\Scripts\pyinstaller packaging/mitgliederverwaltung.spec   # .exe bauen
dist\Mitgliederverwaltung.exe --selbsttest
```

GitHub Actions führt bei jedem Push die Tests unter Linux und Windows aus und
baut die `.exe` (Download unter *Actions → Lauf → Artifacts*). Ein Tag `v*`
veröffentlicht sie zusätzlich als Release.

Aufbau: `src/waldbad/core` (Datei, Verschlüsselung, Sperre, Sicherungen,
Rollen), `src/waldbad/services` (Fachlogik ohne Oberfläche),
`src/waldbad/ui` (Qt-Oberfläche), `tests/`.

### Datenschutz

- In diesem Repository liegen **keine echten Mitgliederdaten**. `*.wbv`,
  `*.accdb` und `Sicherungen/` sind über `.gitignore` ausgeschlossen.
- Alle Tests verwenden ausschließlich erfundene Daten. Die Access-Testdatei
  `tests/fixtures/testvorlage.accdb` wird von `tools/ErzeugeTestAccess.java`
  erzeugt und enthält nur erfundene Personen.
- Echte Vereinsdaten dürfen weder zum Testen noch zum Ausprobieren verwendet
  oder an Dritte weitergegeben werden.
