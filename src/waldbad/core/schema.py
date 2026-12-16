"""Datenbankschema und Migrationen.

Die Datenbank ist eine SQLite-Datenbank, die nur im Arbeitsspeicher
entschlüsselt vorliegt. Jede Schemaänderung bekommt eine neue Migration;
``migrate`` bringt ältere Dateien beim Öffnen auf den aktuellen Stand.
"""

from __future__ import annotations

import sqlite3

MIGRATIONS: list[str] = [
    # --- Version 1 -------------------------------------------------------
    """
    CREATE TABLE meta (
        key   TEXT PRIMARY KEY,
        value TEXT
    );

    CREATE TABLE verein (
        id              INTEGER PRIMARY KEY CHECK (id = 1),
        name            TEXT NOT NULL DEFAULT '',
        anschrift       TEXT NOT NULL DEFAULT '',
        plz             TEXT NOT NULL DEFAULT '',
        ort             TEXT NOT NULL DEFAULT '',
        glaeubiger_id   TEXT NOT NULL DEFAULT '',
        kontoinhaber    TEXT NOT NULL DEFAULT '',
        iban_enc        TEXT,
        bic             TEXT NOT NULL DEFAULT '',
        smtp_host       TEXT NOT NULL DEFAULT '',
        smtp_port       INTEGER NOT NULL DEFAULT 587,
        smtp_user       TEXT NOT NULL DEFAULT '',
        smtp_pass_enc   TEXT,
        smtp_absender   TEXT NOT NULL DEFAULT '',
        smtp_tls        INTEGER NOT NULL DEFAULT 1
    );
    INSERT INTO verein (id) VALUES (1);

    CREATE TABLE einstellung (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );

    CREATE TABLE anrede (
        id    INTEGER PRIMARY KEY,
        text  TEXT NOT NULL UNIQUE
    );

    CREATE TABLE geschlecht (
        id    INTEGER PRIMARY KEY,
        text  TEXT NOT NULL UNIQUE
    );

    CREATE TABLE mitgliedsart (
        id            INTEGER PRIMARY KEY,
        bezeichnung   TEXT NOT NULL UNIQUE,
        ist_familie   INTEGER NOT NULL DEFAULT 0,
        aktiv         INTEGER NOT NULL DEFAULT 1
    );

    CREATE TABLE beitragssatz (
        id               INTEGER PRIMARY KEY,
        mitgliedsart_id  INTEGER NOT NULL REFERENCES mitgliedsart(id) ON DELETE CASCADE,
        gueltig_ab_jahr  INTEGER NOT NULL,
        betrag_cent      INTEGER NOT NULL CHECK (betrag_cent >= 0),
        UNIQUE (mitgliedsart_id, gueltig_ab_jahr)
    );

    CREATE TABLE familie (
        id         INTEGER PRIMARY KEY,
        name       TEXT NOT NULL,
        bemerkung  TEXT NOT NULL DEFAULT ''
    );

    CREATE TABLE person (
        id                   INTEGER PRIMARY KEY,
        nachname             TEXT NOT NULL DEFAULT '',
        vorname              TEXT NOT NULL DEFAULT '',
        organisation         TEXT NOT NULL DEFAULT '',
        geschlecht_id        INTEGER REFERENCES geschlecht(id),
        anrede_id            INTEGER REFERENCES anrede(id),
        anschrift            TEXT NOT NULL DEFAULT '',
        plz                  TEXT NOT NULL DEFAULT '',
        ort                  TEXT NOT NULL DEFAULT '',
        ortsteil             TEXT NOT NULL DEFAULT '',
        festnetz             TEXT NOT NULL DEFAULT '',
        mobil                TEXT NOT NULL DEFAULT '',
        whatsapp             INTEGER NOT NULL DEFAULT 0,
        email_privat         TEXT NOT NULL DEFAULT '',
        email_geschaeftlich  TEXT NOT NULL DEFAULT '',
        geburtsdatum         TEXT,
        ist_mitglied         INTEGER NOT NULL DEFAULT 1,
        eintrittsdatum       TEXT,
        austrittsdatum       TEXT,
        mitgliedsart_id      INTEGER REFERENCES mitgliedsart(id),
        familie_id           INTEGER REFERENCES familie(id) ON DELETE SET NULL,
        oberhaupt            INTEGER NOT NULL DEFAULT 0,
        bemerkung            TEXT NOT NULL DEFAULT '',
        iban_enc             TEXT,
        bic_enc              TEXT,
        mandatsreferenz_enc  TEXT,
        sepa_mandat          INTEGER NOT NULL DEFAULT 0,
        sepa_mandat_datum    TEXT,
        geloescht_am         TEXT,
        angelegt_am          TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        geaendert_am         TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );
    CREATE INDEX person_name ON person (nachname, vorname);
    CREATE INDEX person_familie ON person (familie_id);

    CREATE TABLE kategorie (
        id                INTEGER PRIMARY KEY,
        bezeichnung       TEXT NOT NULL UNIQUE,
        aktiv             INTEGER NOT NULL DEFAULT 1,
        zaehlt_freikarte  INTEGER NOT NULL DEFAULT 1
    );

    CREATE TABLE arbeitseinsatz (
        id            INTEGER PRIMARY KEY,
        person_id     INTEGER NOT NULL REFERENCES person(id) ON DELETE CASCADE,
        datum         TEXT NOT NULL,
        beginn        TEXT NOT NULL,
        ende          TEXT NOT NULL,
        kategorie_id  INTEGER REFERENCES kategorie(id),
        taetigkeit    TEXT NOT NULL DEFAULT '',
        anzahl        INTEGER NOT NULL DEFAULT 1 CHECK (anzahl >= 1)
    );
    CREATE INDEX arbeitseinsatz_person ON arbeitseinsatz (person_id, datum);

    CREATE TABLE sepa_lauf (
        id                INTEGER PRIMARY KEY,
        erstellt_am       TEXT NOT NULL,
        erstellt_von      TEXT NOT NULL,
        faelligkeit       TEXT NOT NULL,
        verwendungszweck  TEXT NOT NULL,
        msg_id            TEXT NOT NULL UNIQUE,
        anzahl            INTEGER NOT NULL,
        summe_cent        INTEGER NOT NULL,
        xml               BLOB NOT NULL
    );

    CREATE TABLE beitrag (
        id             INTEGER PRIMARY KEY,
        person_id      INTEGER NOT NULL REFERENCES person(id) ON DELETE RESTRICT,
        jahr           INTEGER NOT NULL,
        betrag_cent    INTEGER NOT NULL CHECK (betrag_cent >= 0),
        status         TEXT NOT NULL DEFAULT 'offen'
                       CHECK (status IN ('offen', 'bezahlt', 'erlassen', 'zurueckgebucht')),
        zahlart        TEXT NOT NULL DEFAULT 'lastschrift'
                       CHECK (zahlart IN ('lastschrift', 'ueberweisung', 'bar')),
        zahlungsdatum  TEXT,
        sepa_lauf_id   INTEGER REFERENCES sepa_lauf(id),
        bemerkung      TEXT NOT NULL DEFAULT '',
        UNIQUE (person_id, jahr)
    );

    CREATE TABLE protokoll (
        id           INTEGER PRIMARY KEY,
        zeit         TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        benutzer     TEXT NOT NULL,
        aktion       TEXT NOT NULL,
        tabelle      TEXT NOT NULL DEFAULT '',
        datensatz_id INTEGER,
        details      TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX protokoll_zeit ON protokoll (zeit);
    """,
]

DEFAULT_SETTINGS = {
    "freikarte_kind_ab": "7",
    "freikarte_kind_bis": "13",
    "freikarte_senior_ab": "76",
    "freikarte_min_stunden": "3",
    "familie_max_alter": "18",
    "loeschfrist_monate": "1",
    "mandatsreferenz_praefix": "WBV",
}


def current_version() -> int:
    return len(MIGRATIONS)


def get_version(conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='meta'"
    ).fetchone()
    if row is None:
        return 0
    row = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    return int(row[0]) if row else 0


def migrate(conn: sqlite3.Connection) -> int:
    """Bringt die Datenbank auf den aktuellen Stand. Liefert die alte Version."""
    old = get_version(conn)
    if old > current_version():
        raise RuntimeError(
            "Die Datei wurde mit einer neueren Programmversion gespeichert. "
            "Bitte das Programm aktualisieren."
        )
    for version in range(old + 1, current_version() + 1):
        conn.executescript(MIGRATIONS[version - 1])
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', ?)",
            (str(version),),
        )
    if old == 0:
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO einstellung (key, value) VALUES (?, ?)", (key, value))
    conn.commit()
    return old


def seed_defaults(conn: sqlite3.Connection) -> None:
    """Grunddaten für eine neue, leere Vereinsdatei (wie in der Access-Vorlage)."""
    conn.executemany(
        "INSERT INTO anrede (id, text) VALUES (?, ?)",
        [(1, "Sehr geehrter Herr"), (2, "Sehr geehrte Frau"), (3, "Sehr geehrte Familie")],
    )
    conn.executemany(
        "INSERT INTO geschlecht (id, text) VALUES (?, ?)",
        [(1, "männlich"), (2, "weiblich"), (3, "divers")],
    )
    arten = [
        (1, "Einzelmitgliedschaft Erwachsener", 0, 3000),
        (2, "Familienmitgliedschaft", 1, 7200),
        (3, "Ehrenmitgliedschaft", 0, 0),
        (4, "Einzelmitgliedschaft Kind", 0, 1500),
    ]
    for mid, name, fam, cent in arten:
        conn.execute(
            "INSERT INTO mitgliedsart (id, bezeichnung, ist_familie) VALUES (?, ?, ?)",
            (mid, name, fam),
        )
        conn.execute(
            "INSERT INTO beitragssatz (mitgliedsart_id, gueltig_ab_jahr, betrag_cent) VALUES (?, 2000, ?)",
            (mid, cent),
        )
    conn.executemany(
        "INSERT INTO kategorie (bezeichnung, aktiv, zaehlt_freikarte) VALUES (?, ?, ?)",
        [
            ("Grundstückpflege", 1, 1),
            ("Erhaltungsmaßnahmen", 1, 1),
            ("Sonstiges", 1, 1),
            ("Saisonvorbereitung", 1, 1),
            ("Saisonnachbereitung", 1, 1),
            ("Veranstaltung Sonstige", 1, 0),
            ("Blumenpflege", 1, 1),
            ("Veranstaltung Badfest", 0, 0),
            ("Veranstaltung Kindertag", 0, 0),
        ],
    )
    conn.commit()
