// Erzeugt eine Access-Testdatei mit dem Aufbau der bisherigen Vereinsdatenbank
// und ausschließlich ERFUNDENEN Daten. Benötigt Jackcess 4 (Apache-2.0-Lizenz).
//
//   javac -cp jackcess.jar:commons-lang3.jar:commons-logging.jar ErzeugeTestAccess.java
//   java  -cp .:jackcess.jar:commons-lang3.jar:commons-logging.jar ErzeugeTestAccess ziel.accdb
import com.healthmarketscience.jackcess.*;
import java.io.File;
import java.math.BigDecimal;
import java.time.LocalDateTime;

public class ErzeugeTestAccess {
    static LocalDateTime d(int y, int m, int t) { return LocalDateTime.of(y, m, t, 0, 0); }
    static LocalDateTime z(int h, int min) { return LocalDateTime.of(1899, 12, 30, h, min); }

    public static void main(String[] args) throws Exception {
        File f = new File(args[0]);
        f.delete();
        Database db = DatabaseBuilder.create(Database.FileFormat.V2010, f);

        Table anrede = new TableBuilder("tbl_Anrede")
            .addColumn(new ColumnBuilder("ID", DataType.LONG))
            .addColumn(new ColumnBuilder("Anrede Brief", DataType.TEXT)).toTable(db);
        anrede.addRow(1, "Sehr geehrter Herr");
        anrede.addRow(2, "Sehr geehrte Frau");
        anrede.addRow(3, "Sehr geehrte Familie");

        Table geschl = new TableBuilder("tbl_Geschlecht")
            .addColumn(new ColumnBuilder("ID", DataType.LONG))
            .addColumn(new ColumnBuilder("Geschlecht", DataType.TEXT)).toTable(db);
        geschl.addRow(1, "männlich");
        geschl.addRow(2, "weiblich");
        geschl.addRow(3, "divers");

        Table kat = new TableBuilder("tbl_Kategorie")
            .addColumn(new ColumnBuilder("ID", DataType.LONG))
            .addColumn(new ColumnBuilder("Kategorie Tätigkeit", DataType.TEXT))
            .addColumn(new ColumnBuilder("Auswahl", DataType.BOOLEAN))
            .addColumn(new ColumnBuilder("Relefanz Eintirttskarten", DataType.BOOLEAN)).toTable(db);
        kat.addRow(1, "Grundstückpflege", true, true);
        kat.addRow(2, "Erhaltungsmaßnahmen", true, true);
        kat.addRow(6, "Veranstaltung Sonstige", true, false);
        kat.addRow(8, "Veranstaltung Badfest", false, false);

        Table art = new TableBuilder("tbl_Mitgliedschaft")
            .addColumn(new ColumnBuilder("ID_Mitgliedsart", DataType.LONG))
            .addColumn(new ColumnBuilder("Mitgliedschaft Art", DataType.TEXT))
            .addColumn(new ColumnBuilder("Beitrag", DataType.MONEY)).toTable(db);
        art.addRow(1, "Einzelmitgliedschaft Erwachsener", new BigDecimal("30.00"));
        art.addRow(2, "Familienmitgliedschaft", new BigDecimal("72.00"));
        art.addRow(3, "Ehrenmitgliedschaft", new BigDecimal("0.00"));
        art.addRow(4, "Einzelmitgliedschaft Kind", new BigDecimal("15.00"));

        Table p = new TableBuilder("tbl_Personen")
            .addColumn(new ColumnBuilder("ID", DataType.LONG))
            .addColumn(new ColumnBuilder("Nachname", DataType.TEXT))
            .addColumn(new ColumnBuilder("Vorname", DataType.TEXT))
            .addColumn(new ColumnBuilder("Name, Vorname", DataType.TEXT))
            .addColumn(new ColumnBuilder("Geschlecht m/w/d", DataType.LONG))
            .addColumn(new ColumnBuilder("Anrede Brief", DataType.LONG))
            .addColumn(new ColumnBuilder("Anschrift", DataType.TEXT))
            .addColumn(new ColumnBuilder("PLZ", DataType.TEXT))
            .addColumn(new ColumnBuilder("Ort", DataType.TEXT))
            .addColumn(new ColumnBuilder("Ortsteil", DataType.TEXT))
            .addColumn(new ColumnBuilder("Festnetz", DataType.TEXT))
            .addColumn(new ColumnBuilder("Mobil", DataType.TEXT))
            .addColumn(new ColumnBuilder("WhatsApp", DataType.BOOLEAN))
            .addColumn(new ColumnBuilder("E-Mail geschäftlich", DataType.TEXT))
            .addColumn(new ColumnBuilder("E-Mail privat", DataType.TEXT))
            .addColumn(new ColumnBuilder("Geburtsdatum", DataType.SHORT_DATE_TIME))
            .addColumn(new ColumnBuilder("Eintrittsdatum", DataType.SHORT_DATE_TIME))
            .addColumn(new ColumnBuilder("Austrittsdatum", DataType.SHORT_DATE_TIME))
            .addColumn(new ColumnBuilder("Ausgetreten", DataType.BOOLEAN))
            .addColumn(new ColumnBuilder("Mitgliedsart", DataType.LONG))
            .addColumn(new ColumnBuilder("Zuordnung Familie", DataType.TEXT))
            .addColumn(new ColumnBuilder("Mitgliedschaftoberhaupt", DataType.BOOLEAN))
            .addColumn(new ColumnBuilder("Bemerkung", DataType.TEXT))
            .addColumn(new ColumnBuilder("SWIFT-Code", DataType.TEXT))
            .addColumn(new ColumnBuilder("IBAN", DataType.TEXT))
            .addColumn(new ColumnBuilder("Mandatsreferenz", DataType.TEXT))
            .addColumn(new ColumnBuilder("SEPA Mandat erteilt", DataType.BOOLEAN))
            .addColumn(new ColumnBuilder("SEPA Mandat Datum", DataType.SHORT_DATE_TIME))
            .addColumn(new ColumnBuilder("Vereinsmitglied ja/nein", DataType.BOOLEAN))
            .addColumn(new ColumnBuilder("Organisation", DataType.TEXT))
            .addColumn(new ColumnBuilder("Auswahl", DataType.BOOLEAN)).toTable(db);
        // Erfundene Personen
        p.addRow(1, "Mustermann", "Max", "Mustermann, Max", 1, 1, "Hauptstraße 1", "12345", "Musterstadt", "",
                 "01234 5678", "0170 1234567", true, "", "max@example.org", d(1980, 5, 17), d(2010, 4, 1), null,
                 false, 1, "", false, "Kassenprüfer", "COBADEFFXXX", "DE89 3704 0044 0532 0130 00", "M-0001", true,
                 d(2015, 3, 1), true, "", false);
        p.addRow(2, "Beispiel", "Erika", "Beispiel, Erika", 2, 3, "Lindenweg 5", "12345", "Musterstadt", "Nord",
                 "", "", false, "erika@firma.example", "", d(1975, 8, 3), d(2012, 1, 1), null, false, 2,
                 "Beispiel", true, "", "", "DE02120300000000202051", "M-0002", true, d(2016, 6, 1), true, "", false);
        p.addRow(3, "Beispiel", "Paul", "Beispiel, Paul", 1, 1, "Lindenweg 5", "12345", "Musterstadt", "Nord",
                 "", "", false, "", "", d(2014, 2, 20), d(2014, 3, 1), null, false, 2, "Beispiel", false, "", "",
                 "", "", false, null, true, "", false);
        p.addRow(4, "Weg", "Walter", "Weg, Walter", 1, 1, "Am Bach 2", "12345", "Musterstadt", "", "", "", false,
                 "", "walter@example.org", d(1960, 1, 1), d(2000, 1, 1), d(2024, 12, 31), true, 1, "", false, "",
                 "", "DE02500105170137075030", "M-0003", true, d(2010, 1, 1), true, "", false);
        p.addRow(5, "", "", "", null, null, "Marktplatz 3", "12345", "Musterstadt", "", "", "", false,
                 "info@baeckerei.example", "", null, null, null, false, null, "", false, "Sponsor", "", "", "",
                 false, null, false, "Bäckerei Sonnenschein", false);
        p.addRow(6, "Kaputt", "Karla", "Kaputt, Karla", 2, 2, "", "", "", "", "", "", false, "", "keine-mail",
                 d(1990, 1, 1), d(2020, 1, 1), null, false, 1, "", false, "", "", "DE00 1234", "M-0004", true,
                 null, true, "", false);

        Table ae = new TableBuilder("tbl_Erfassung_Arbeitseinsatz")
            .addColumn(new ColumnBuilder("ID", DataType.LONG))
            .addColumn(new ColumnBuilder("ID_Mitglied", DataType.LONG))
            .addColumn(new ColumnBuilder("Datum", DataType.SHORT_DATE_TIME))
            .addColumn(new ColumnBuilder("Beginn", DataType.SHORT_DATE_TIME))
            .addColumn(new ColumnBuilder("Ende", DataType.SHORT_DATE_TIME))
            .addColumn(new ColumnBuilder("Beschreibung Tätigkeit", DataType.TEXT))
            .addColumn(new ColumnBuilder("ID_Kategorie", DataType.LONG))
            .addColumn(new ColumnBuilder("Anzahl", DataType.LONG)).toTable(db);
        ae.addRow(1, 1, d(2025, 5, 3), z(10, 0), z(11, 30), "Becken reinigen", 1, 4);
        ae.addRow(2, 2, d(2025, 6, 14), z(9, 0), z(12, 0), "Hecke schneiden", 2, null);
        ae.addRow(3, 1, d(2025, 7, 1), z(14, 0), z(18, 0), "Kuchenstand", 8, 1);

        Table sb = new TableBuilder("tbl_Tabelle Serienbrief")
            .addColumn(new ColumnBuilder("Anrede Brief", DataType.TEXT))
            .addColumn(new ColumnBuilder("Nachname", DataType.TEXT)).toTable(db);
        sb.addRow("Sehr geehrter Herr", "Mustermann");

        Table jahre = new TableBuilder("htbl_Jahre")
            .addColumn(new ColumnBuilder("ID", DataType.LONG))
            .addColumn(new ColumnBuilder("Jahr", DataType.LONG)).toTable(db);
        jahre.addRow(1, 2025);
        db.close();
    }
}
