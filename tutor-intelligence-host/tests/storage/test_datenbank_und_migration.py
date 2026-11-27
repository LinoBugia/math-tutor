"""Pfadsperre, Pragmas und der Versionsstand (Auftrag 27 §3.1, Kriterien 3 und 13).

Die drei Aussagen dieser Datei:

1. Die Datenbank kann nicht im Quellbaum liegen — geprueft, nicht gebeten.
2. Eine frische Datei baut sich vollstaendig auf.
3. Ein Start gegen einen anderen Stand **meldet das**, statt still weiterzulaufen —
   in beide Richtungen, und die aeltere wird nur auf ausdrueckliche Handlung
   migriert.
4. Eine Datei, die den Stand **behauptet** und das Schema nicht hat, kommt
   ebenfalls nicht durch (Host-Review 27, W-1). Das ist der Fall, in dem der
   Host bisher mit `transkripte: ein` startete und danach jede Zeile still
   verlor.
"""

from __future__ import annotations

import pathlib
import sqlite3
import threading

import pytest

from app.storage.datenbank import QUELLBAUM, Datenbank, DatenbankPfadError, verbinde
from app.storage.migrationen import (
    MIGRATIONEN,
    SCHEMA_VERSION,
    SCHRITT_1,
    SCHRITT_2,
    DatenbankVersionError,
    Migration,
    fehlende_tabellen,
    lies_version,
    migriere,
    offene_schritte,
    pruefe_version,
    tabellen_der_schritte,
)
from tests.baum import BAUM

#: Alle Tabellen, die Redesign §3 und Auftrag 27 §3.1 verlangen.
#:
#: **Order 45: ten.** `secrets` — migration step 6, the keys the console stores
#: (`app/storage/keystore.py`). Entered here on purpose: this equality turned red
#: when the step was added, and a table nobody decided about has no business in
#: a file that may hold the agent secret.
#:
#: **Order 49: fifteen.** Migration step 10 cuts the symbol catalog into seven
#: tables — the two that were there, and five new ones: memberships, cards per
#: language, writing order, class migration, and the headers of the delivery.
ERWARTETE_TABELLEN = {
    "config",
    "exercises",
    "prompts",
    "runs",
    "secrets",
    "solutions",
    "subexercises",
    "symbol_catalog_meta",
    "symbol_class_members",
    "symbol_class_migration",
    "symbol_classes",
    "symbol_explanations",
    "symbol_writing_order",
    "symbols",
    "users",
}

#: Die Felder je Tabelle, wortwoertlich aus der Tabelle in Auftrag 27 §3.1.
#:
#: Als Test und nicht als Prosa im Bericht: Eine Feldliste, die von Hand gepflegt
#: wird, stimmt genau bis zur ersten Aenderung.
ERWARTETE_FELDER = {
    # `curated`: order 46 §4 — the column, not the rule.
    # `origin`: order 54 §1 — how the sheet came in (upload, curated, markdown).
    "exercises": {"id", "user_id", "source_file", "created_at", "curated", "origin"},
    "subexercises": {
        "id",
        "exercise_id",
        "ordinal",
        "label",
        "subexercise_md",
        "ambiguity",
        "symbol_classes",
        "sol_counter",
        "created_at",
        # The latch of order 46 §6: per subexercise, and off.
        "symbol_classes_locked",
        # Migration step 10 (order 49): which vocabulary `symbol_classes` is
        # written in — 1 before the catalog of order 47, 2 since.
        "symbol_class_vocabulary",
    },
    "solutions": {
        "id",
        "subexercise_id",
        "version",
        "solution_md",
        "solution_json",
        "origin",
        "created_at",
        # Migration step 12 (order W1-02): the sub-conversation of an agent save.
        "sub_conversation_id",
    },
    "runs": {
        "id",
        "module",
        "subexercise_id",
        "solution_id",
        "prompt_id",
        "prompt_version",
        "prompt_hash",
        "model_id",
        "request_blocks",
        "raw_response",
        "parsed_ok",
        "usage",
        "duration_ms",
        "error",
        # Seit SCHRITT_3 (Auftrag 28 §5.1): Beobachtungen ueber einen Lauf, die
        # kein Fehler sind — verworfene Symbolklassen, die gelieferte Sprache
        # des Klassenblocks.
        "notes",
        # Seit SCHRITT_4 (Auftrag 28a §3): wer den Lauf bezahlt hat. Der
        # Kostendeckel zaehlt darueber ueber Prozessgrenzen hinweg — ohne diese
        # Spalte ist ein A-Lauf keinem Nutzer zuzuordnen (`subexercise_id` ist
        # bei ihm immer NULL, weil er die Teilaufgaben erst erzeugt).
        "user_id",
        # Since SCHRITT_5 (task 38): the request during which the run was
        # started — a correlation aid, not an identity — and the sheet it
        # belongs to, for module A as well.
        "request_id",
        "exercise_id",
        "created_at",
    },
    "prompts": {"id", "module", "version", "text", "hash", "active", "created_at"},
    "config": {"key", "value", "value_type", "min", "max", "updated_at"},
    # Migration step 6 (order 45): three columns, and no fourth that could carry
    # a shortened value "for display".
    "secrets": {"name", "value", "updated_at"},
    # Seit SCHRITT_2 (Auftrag 34 §5.1) tragen die drei Textspalten je ein
    # JSON-Sprachobjekt und heissen ohne Suffix. Ein Feld, das `label_de` hiesse
    # und alle Sprachen truege, waere eine Luege im Namen.
    #
    # Since SCHRITT_10 (order 49 §1): a class has a place in the catalog and, as
    # a topic, a superclass; a symbol has **exactly one stage** as a column, its
    # form, and the mark of a change in the console. Its classes are rows of
    # `symbol_class_members`, its cards rows of `symbol_explanations`.
    "symbol_classes": {
        "id",
        "position",
        "name",
        "axis",
        "art",
        "parent_id",
        "label",
        "description",
    },
    "symbols": {
        "id",
        "position",
        "latex",
        "unicode",
        "insert",
        "stage_class_id",
        "stage_axis",
        "stage_position",
        "label",
        "short_explanation",
        "explanation_format",
        "explanation_kind",
        "sources",
        "uncertain",
        "uncertain_reason",
        "edited_at",
    },
    "symbol_class_members": {"symbol_id", "class_id", "class_axis", "position"},
    "symbol_explanations": {
        "symbol_id",
        "locale",
        "markdown",
        "format_reason",
        "content",
        "speech",
    },
    "symbol_writing_order": {
        "symbol_id",
        "rank",
        "priority_topic",
        "notation_class",
        "evidence_count",
    },
    "symbol_class_migration": {"old_class_id", "old_position", "position", "new_class_id"},
    "symbol_catalog_meta": {"key", "value"},
}


def tabellen(datenbank: Datenbank) -> set[str]:
    return {
        str(zeile["name"])
        for zeile in datenbank.abfragen(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    }


def spalten(datenbank: Datenbank, tabelle: str) -> set[str]:
    return {
        str(zeile["name"])
        for zeile in datenbank.abfragen(f"PRAGMA table_info({tabelle})")
    }


class TestDiePfadsperre:
    """Kriterium 13: Die Datenbankdatei liegt ausserhalb des Quellbaums."""

    def test_die_hostwurzel_ist_wirklich_die_hostwurzel(self) -> None:
        """Gegenprobe zur Sperre: Zeigte `QUELLBAUM` woanders hin, waere sie leer.

        Dieselbe Sorge wie in `tests/baum.py`: Eine Pruefung ueber einen falschen
        Pfad ist immer gruen und sieht von aussen genauso aus wie eine bestandene.
        """
        assert QUELLBAUM == BAUM
        assert (QUELLBAUM / "app" / "storage" / "datenbank.py").is_file()

    @pytest.mark.parametrize(
        "innen",
        ["tih.sqlite3", "daten/tih.sqlite3", "app/storage/tih.sqlite3", "tests/x.db"],
    )
    def test_ein_pfad_im_quellbaum_wird_abgewiesen(self, innen: str) -> None:
        with pytest.raises(DatenbankPfadError, match="Quellbaum"):
            verbinde(BAUM / innen)

    def test_der_quellbaum_selbst_wird_abgewiesen(self) -> None:
        with pytest.raises(DatenbankPfadError, match="Quellbaum"):
            verbinde(BAUM)

    def test_ein_leerer_pfad_wird_abgewiesen(self) -> None:
        with pytest.raises(DatenbankPfadError):
            verbinde("   ")

    def test_ausserhalb_des_baums_geht(self, tmp_path: pathlib.Path) -> None:
        with verbinde(tmp_path / "unterordner" / "tih.sqlite3") as datenbank:
            assert datenbank.pfad.exists()

    def test_die_tilde_wird_aufgeloest(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`~` und `$VAR` sind in einer Umgebungsvariablen ueblich."""
        monkeypatch.setenv("HOME", str(tmp_path))
        with verbinde("~/tih.sqlite3") as datenbank:
            assert datenbank.pfad == (tmp_path / "tih.sqlite3").resolve()


class TestDieGrundmengeTraegt:
    """`ERWARTETE_FELDER` speist eine Parametrisierung — geleert waere sie stumm.

    Ohne diese Zeile verschwaende die Spaltenpruefung jeder Tabelle lautlos:
    kein `FAILED`, nur weniger Faelle (Auftrag 28a §2).
    """

    def test_es_gibt_zu_jeder_tabelle_eine_feldliste(self) -> None:
        assert len(ERWARTETE_FELDER) == 14
        assert set(ERWARTETE_FELDER) <= ERWARTETE_TABELLEN


class TestDieFrischeDatenbank:
    """Kriterium 3, erste Haelfte: Eine frische Datenbank baut sich auf."""

    def test_eine_frische_datei_steht_auf_null(self, leere_datenbank: Datenbank) -> None:
        assert lies_version(leere_datenbank.verbindung) == 0
        assert tabellen(leere_datenbank) == set()

    def test_migrieren_legt_alle_tabellen_an(self, leere_datenbank: Datenbank) -> None:
        gelaufen = migriere(leere_datenbank)

        assert [schritt.version for schritt in gelaufen] == [
            schritt.version for schritt in MIGRATIONEN
        ]
        assert tabellen(leere_datenbank) == ERWARTETE_TABELLEN
        assert lies_version(leere_datenbank.verbindung) == SCHEMA_VERSION

    @pytest.mark.parametrize("tabelle", sorted(ERWARTETE_FELDER))
    def test_jede_tabelle_traegt_die_felder_aus_dem_auftrag(
        self, datenbank: Datenbank, tabelle: str
    ) -> None:
        assert spalten(datenbank, tabelle) == ERWARTETE_FELDER[tabelle]

    def test_zweimal_migrieren_aendert_nichts(self, leere_datenbank: Datenbank) -> None:
        migriere(leere_datenbank)
        vorher = tabellen(leere_datenbank)

        assert migriere(leere_datenbank) == []
        assert tabellen(leere_datenbank) == vorher

    def test_fremdschluessel_sind_eingeschaltet(self, datenbank: Datenbank) -> None:
        """SQLite prueft sie sonst nicht, obwohl es sie speichert."""
        zeile = datenbank.eine_zeile("PRAGMA foreign_keys")
        assert zeile is not None
        assert int(zeile[0]) == 1

        with pytest.raises(sqlite3.IntegrityError):
            datenbank.ausfuehren(
                "INSERT INTO subexercises (id, exercise_id, ordinal, label, "
                "subexercise_md, created_at) VALUES ('s1', 'gibt-es-nicht', 1, 'a', 'x', 'jetzt')"
            )


class TestDerVersionsstand:
    """Kriterium 3, zweite Haelfte: Ein anderer Stand meldet sich."""

    def test_der_passende_stand_kommt_durch(self, datenbank: Datenbank) -> None:
        assert pruefe_version(datenbank) == SCHEMA_VERSION

    def test_eine_aeltere_datenbank_meldet_sich_statt_stillzuhalten(
        self, leere_datenbank: Datenbank
    ) -> None:
        """Der Fall aus Kriterium 3: Start gegen einen aelteren Stand."""
        with pytest.raises(DatenbankVersionError) as fehler:
            pruefe_version(leere_datenbank)

        text = str(fehler.value)
        assert "Version 0" in text
        assert f"erwartet ist {SCHEMA_VERSION}" in text
        # Die Meldung sagt, was zu tun ist. Ein Abbruch mit „passt nicht" kostet
        # eine halbe Stunde.
        assert "tools.datenbank migrieren" in text

    def test_eine_neuere_datenbank_wird_niemals_zurueckgebaut(
        self, datenbank: Datenbank
    ) -> None:
        datenbank.ausfuehren(f"PRAGMA user_version = {SCHEMA_VERSION + 5}")

        with pytest.raises(DatenbankVersionError, match="neueren Fassung"):
            pruefe_version(datenbank)
        with pytest.raises(DatenbankVersionError, match="Rueckbau"):
            migriere(datenbank)

    def test_die_schritte_laufen_der_reihe_nach(self, leere_datenbank: Datenbank) -> None:
        """Die Mechanik ist eine Folge, kein einmaliges `CREATE TABLE`.

        Geprueft mit einer **eigenen** Migrationsliste statt mit einer erfundenen
        zweiten Migration im Produktionscode: Eine Migration, die nur fuer einen
        Test existiert, laeuft danach fuer immer in jeder Datenbank mit.
        """
        eigene = (
            Migration(version=1, zweck="erste", anweisungen=("CREATE TABLE a (x INTEGER)",)),
            Migration(version=2, zweck="zweite", anweisungen=("CREATE TABLE b (y INTEGER)",)),
        )

        gelaufen = migriere(leere_datenbank, migrationen=eigene)

        assert [schritt.version for schritt in gelaufen] == [1, 2]
        assert lies_version(leere_datenbank.verbindung) == 2
        assert tabellen(leere_datenbank) == {"a", "b"}

        dritte = Migration(version=3, zweck="dritte", anweisungen=("CREATE TABLE c (z INTEGER)",))
        nachgetragen = migriere(leere_datenbank, migrationen=(*eigene, dritte))

        assert [schritt.version for schritt in nachgetragen] == [3]

    def test_ein_gescheiterter_schritt_hinterlaesst_keine_halbe_tabelle(
        self, leere_datenbank: Datenbank
    ) -> None:
        """Schritt und Versionsnummer liegen in **einer** Transaktion."""
        kaputt = (
            Migration(
                version=1,
                zweck="mit Fehler",
                anweisungen=("CREATE TABLE a (x INTEGER)", "DAS IST KEIN SQL"),
            ),
        )

        with pytest.raises(sqlite3.Error):
            migriere(leere_datenbank, migrationen=kaputt)

        assert lies_version(leere_datenbank.verbindung) == 0
        assert tabellen(leere_datenbank) == set()

    def test_die_offenen_schritte_werden_benannt(self) -> None:
        assert [schritt.version for schritt in offene_schritte(0)] == [
            schritt.version for schritt in MIGRATIONEN
        ]
        assert offene_schritte(SCHEMA_VERSION) == []

    def test_die_migrationsliste_ist_aufsteigend_und_lueckenlos(self) -> None:
        """Eine Luecke oder ein Sprung waere eine Datenbank, die es nie gibt."""
        assert [schritt.version for schritt in MIGRATIONEN] == list(
            range(1, len(MIGRATIONEN) + 1)
        )


class TestDieNummerAlleinGenuegtNicht:
    """Host-Review 27, W-1: `PRAGMA user_version` ist ein freies Feld.

    Der Wert `1` ist darin der wahrscheinlichste — viele Werkzeuge und viele
    fremde Projekte fuehren dort ihre eigene Zaehlung. Eine solche Datei bestand
    den Startcheck, und der Host verlor danach **jede** Transkriptzeile still:
    Der Schreiber schluckt den Fehler bewusst, weil ein bezahlter Lauf wertvoller
    ist als sein Protokoll.

    Die Zusicherung lautet deshalb seit 27a: Die Zahl sagt, was die Datei
    **behauptet**, `sqlite_master` sagt, was sie **hat**, und der Start braucht
    beides.
    """

    def test_die_erwarteten_tabellen_kommen_aus_dem_sql_der_schritte(self) -> None:
        """Positiv und gegen eine zweite Wahrheit: keine Namensliste von Hand.

        Zugleich die Schranke fuer alles Folgende — waere die Ableitung leer,
        koennte keine der Pruefungen unten je etwas vermissen.
        """
        abgelesen = tabellen_der_schritte(MIGRATIONEN)
        assert set(abgelesen) == ERWARTETE_TABELLEN
        # Kein Name, den keine Tabelle traegt. Die Zahl darf groesser sein als
        # die Menge: Seit SCHRITT_2 legt ein spaeterer Schritt zwei Tabellen
        # neu an, die schon SCHRITT_1 nennt — dieselbe Tabelle steht dann
        # zweimal in der Ableitung, und das ist richtig so.
        assert len(abgelesen) >= len(ERWARTETE_TABELLEN)
        assert set(abgelesen) <= ERWARTETE_TABELLEN

    def test_ein_create_index_zaehlt_nicht_als_tabelle(self) -> None:
        """Sonst verlangte der Startcheck Tabellen, die es nie gab."""
        eigene = (
            Migration(
                version=1,
                zweck="eine Tabelle, ein Index",
                anweisungen=(
                    "CREATE TABLE nur_diese (x INTEGER)",
                    "CREATE INDEX idx_nur_diese ON nur_diese(x)",
                ),
            ),
        )

        assert tabellen_der_schritte(eigene) == ("nur_diese",)

    def test_eine_migrierte_datenbank_vermisst_nichts(self, datenbank: Datenbank) -> None:
        """Die Gegenrichtung — sonst bewiese der Abbruch nur, dass sie immer meldet."""
        assert fehlende_tabellen(datenbank.verbindung, stand=SCHEMA_VERSION) == []

    def test_eine_fremde_datei_mit_passender_nummer_scheitert_laut(
        self, leere_datenbank: Datenbank
    ) -> None:
        """Der Fall aus W-1, unmittelbar an der Startpruefung."""
        leere_datenbank.ausfuehren("CREATE TABLE irgendwas_fremdes (id INTEGER PRIMARY KEY)")
        leere_datenbank.ausfuehren(f"PRAGMA user_version = {SCHEMA_VERSION}")

        with pytest.raises(DatenbankVersionError) as fehler:
            pruefe_version(leere_datenbank)

        text = str(fehler.value)
        assert "traegt das zugehoerige Schema aber nicht" in text
        # Die Meldung sagt, was zu tun ist — und ausdruecklich, was **nicht**
        # hilft: Migrieren ist hier die Sackgasse, die der Review gefunden hat.
        assert "Migrieren hilft nicht" in text
        assert "tools.datenbank init" in text
        for tabelle in sorted(ERWARTETE_TABELLEN):
            assert tabelle in text

    def test_migrieren_ist_gegen_eine_fremde_datei_keine_sackgasse(
        self, leere_datenbank: Datenbank
    ) -> None:
        """Vorher meldete er „Schema bereits auf Version 1" und war fertig."""
        leere_datenbank.ausfuehren("CREATE TABLE irgendwas_fremdes (id INTEGER PRIMARY KEY)")
        leere_datenbank.ausfuehren(f"PRAGMA user_version = {SCHEMA_VERSION}")

        with pytest.raises(DatenbankVersionError, match="Schema aber nicht"):
            migriere(leere_datenbank)

    def test_auch_eine_halb_zerstoerte_eigene_datenbank_faellt_auf(
        self, datenbank: Datenbank
    ) -> None:
        """Nicht nur die fremde Datei: auch die eigene, der eine Tabelle fehlt.

        Genau die Tabelle, um die es geht — ohne `runs` protokolliert der Host
        nichts, und ohne diese Pruefung saehe er trotzdem aus wie einer, der es
        tut.
        """
        datenbank.ausfuehren("DROP TABLE runs")

        assert fehlende_tabellen(datenbank.verbindung, stand=SCHEMA_VERSION) == ["runs"]
        with pytest.raises(DatenbankVersionError, match="runs"):
            pruefe_version(datenbank)


class TestSchritt2SprachfaehigeSymboltexte:
    """Auftrag 34 §5.1 und Kriterium 4.

    Vier Aussagen, und die erste ist die wichtigste:

    1. **`SCHRITT_1` ist unangetastet.** Er legt weiterhin die Spalten an, die er
       am Tag seiner Entstehung angelegt hat. Waere er nachtraeglich auf die
       neuen Namen gezogen worden, haetten zwei Datenbanken mit derselben
       `user_version` verschiedene Spalten — und der Versionsstand waere eine
       Behauptung statt einer Aussage. Genau das steht im Kopf von
       `migrationen.py` als Regel.
    2. Eine Datenbank auf Stand 1 zieht hoch.
    3. Eine auf dem aktuellen Stand laeuft.
    4. Eine auf einem hoeheren Stand bricht ab.
    """

    def test_schritt_1_traegt_weiterhin_die_alten_spaltennamen(self) -> None:
        """Die Regel des Moduls, als Test: Geschichte wird nicht umgeschrieben."""
        sql = " ".join(SCHRITT_1.anweisungen)
        assert "label_de" in sql
        assert "explanation_de" in sql
        assert SCHRITT_1.version == 1

    def test_schritt_2_stellt_um_und_faesst_nur_die_zwei_symboltabellen_an(self) -> None:
        """`runs`, `solutions`, `prompts` und `config` sind nicht wiederherstellbar."""
        angefasst = {
            wort.strip('"')
            for anweisung in SCHRITT_2.anweisungen
            for wort in anweisung.replace("(", " ").split()
        } & ERWARTETE_TABELLEN
        assert angefasst == {"symbol_classes", "symbols"}
        assert SCHRITT_2.version == 2
        sql = " ".join(SCHRITT_2.anweisungen)
        assert "label_de" not in sql
        assert "explanation_de" not in sql

    def test_eine_datenbank_auf_stand_1_zieht_hoch(self, leere_datenbank: Datenbank) -> None:
        """Der Weg, den eine bestehende Datei nimmt — mit den alten Spalten davor."""
        gelaufen = migriere(leere_datenbank, migrationen=(SCHRITT_1,))
        assert [schritt.version for schritt in gelaufen] == [1]
        assert spalten(leere_datenbank, "symbols") >= {"label_de", "explanation_de"}

        nachgezogen = migriere(leere_datenbank)

        # Alle Schritte ausser dem ersten, aus der Liste gelesen und nicht von
        # Hand gezaehlt: Sonst muesste diese Zeile bei jedem neuen Schritt
        # angefasst werden und sagte danach nur noch, dass jemand sie angefasst
        # hat.
        assert [schritt.version for schritt in nachgezogen] == [
            schritt.version for schritt in MIGRATIONEN if schritt.version > 1
        ]
        assert lies_version(leere_datenbank.verbindung) == SCHEMA_VERSION
        assert spalten(leere_datenbank, "symbols") == ERWARTETE_FELDER["symbols"]
        assert spalten(leere_datenbank, "symbol_classes") == ERWARTETE_FELDER["symbol_classes"]

    def test_eine_datenbank_auf_stand_1_meldet_sich_beim_start(
        self, leere_datenbank: Datenbank
    ) -> None:
        """Sie laeuft nicht einfach weiter — sie sagt, was fehlt."""
        migriere(leere_datenbank, migrationen=(SCHRITT_1,))

        with pytest.raises(DatenbankVersionError) as fehler:
            pruefe_version(leere_datenbank)

        assert "Version 1" in str(fehler.value)
        assert "Fehlende Schritte: 2" in str(fehler.value)

    def test_eine_datenbank_auf_dem_aktuellen_stand_laeuft(
        self, datenbank: Datenbank
    ) -> None:
        assert pruefe_version(datenbank) == SCHEMA_VERSION
        assert migriere(datenbank) == []

    def test_eine_datenbank_auf_einem_hoeheren_stand_bricht_ab(
        self, datenbank: Datenbank
    ) -> None:
        datenbank.ausfuehren(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")

        with pytest.raises(DatenbankVersionError, match="neueren Fassung"):
            pruefe_version(datenbank)
        with pytest.raises(DatenbankVersionError, match="Rueckbau"):
            migriere(datenbank)

    def test_die_umstellung_verliert_keine_andere_tabelle(
        self, leere_datenbank: Datenbank
    ) -> None:
        """Gegenprobe zu „nur die zwei Symboltabellen": Zeilen anderer Tabellen bleiben.

        Ohne sie bewiese der Test oben nur, dass im SQL kein anderer Name steht —
        nicht, dass beim Hochziehen keine Zeile verlorengeht.
        """
        migriere(leere_datenbank, migrationen=(SCHRITT_1,))
        leere_datenbank.ausfuehren(
            "INSERT INTO users (id, label, created_at) VALUES ('u1', 'Lino', 'jetzt')"
        )
        leere_datenbank.ausfuehren(
            "INSERT INTO config (key, value, value_type, min, max, updated_at) "
            "VALUES ('probe', '1', 'int', 0, 2, 'jetzt')"
        )
        leere_datenbank.ausfuehren(
            "INSERT INTO symbols (id, latex, unicode, label_de, explanation_de, class_ids) "
            "VALUES ('plus', '+', '+', 'Plus', 'Erklaerung', '[]')"
        )

        migriere(leere_datenbank)

        assert [str(zeile["id"]) for zeile in leere_datenbank.abfragen("SELECT id FROM users")] == [
            "u1"
        ]
        assert [
            str(zeile["key"]) for zeile in leere_datenbank.abfragen("SELECT key FROM config")
        ] == ["probe"]
        # Die Stammdaten sind fort — richtig so: sie sind aus der Lieferung
        # vollstaendig wiederherstellbar, ihr alter Inhalt ist kein JSON-Objekt,
        # und `python -m tools.datenbank symbol-catalog-import` stellt sie her.
        assert leere_datenbank.abfragen("SELECT id FROM symbols") == []


class TestZweiSchreiberAufDerselbenDatei:
    """**Die stehende Probe zu `BEGIN IMMEDIATE`** (Host-Review 30 B-1, Auftrag 30a §2).

    Sie prueft das **Verhalten** und nicht die Zeichenkette `IMMEDIATE`: zwei
    Verbindungen auf dieselbe Datei, beide lesen erst und schreiben dann. Eine
    Suche nach dem Wort waere gruen, sobald jemand es irgendwo hinschreibt, und
    rot, sobald jemand die Zeile anders formuliert — sie sagte nichts darueber,
    ob der zweite Schreiber wartet oder scheitert.

    **Der Unterschied, den sie sichtbar macht.** In einer deferred Transaktion,
    die schon gelesen hat, bekommt der Schreibversuch `SQLITE_BUSY` **ohne**
    Busy-Handler, sobald ein anderer seit diesem Lesestand geschrieben hat:
    nicht nach `busy_timeout`, sondern sofort. Der zweite Schreibvorgang findet
    dann nie statt — und in Modul C haengt ein bezahlter Providerlauf daran.
    Mit `IMMEDIATE` wartet die zweite Verbindung an ihrem `BEGIN` (dort haelt
    sie noch keine Transaktion, dort **gilt** der Handler), liest danach frisch
    und schreibt.

    **Zwei Verbindungen in einem Prozess genuegen.** SQLite unterscheidet an
    dieser Stelle keine Prozesse: Die Sperren liegen in der Datei und im
    WAL-Index, nicht im Adressraum. Zwei `Datenbank`-Objekte sind zwei
    Verbindungen mit zwei eigenen `RLock`s — der prozessinterne Riegel schuetzt
    hier also nichts, und genau das soll die Probe zeigen.

    Dreht jemand `IMMEDIATE` zurueck, wird sie rot: Der Verlierer meldet dann
    `database is locked`, und der Zaehler steht auf 1 statt auf 2 — eine
    **verlorene** Schreiboperation.
    """

    #: Wie lange der erste Schreiber die Sperre haelt, nachdem er gelesen hat.
    #:
    #: Kurz genug, um die Suite nicht zu bremsen, und weit unter dem
    #: `busy_timeout` von fuenf Sekunden: Der zweite Schreiber muss warten
    #: **koennen**, nicht in die Zeitgrenze laufen.
    HALTEZEIT_SEKUNDEN = 0.3

    @staticmethod
    def _lege_zaehler_an(pfad: pathlib.Path) -> None:
        with verbinde(pfad) as vorbereitung:
            vorbereitung.ausfuehren("CREATE TABLE zaehler (id INTEGER PRIMARY KEY, wert INTEGER)")
            vorbereitung.ausfuehren("INSERT INTO zaehler (id, wert) VALUES (1, 0)")

    @classmethod
    def _erhoehe(
        cls,
        pfad: pathlib.Path,
        ergebnisse: dict[str, str],
        name: str,
        gelesen: threading.Event,
        anderer_fertig: threading.Event,
        wartet_auf_anderen: bool,
    ) -> None:
        """Lesen, kurz halten, schreiben — genau die Form der sechs Aufrufer."""
        datenbank = verbinde(pfad)
        try:
            with datenbank.transaktion() as verbindung:
                zeile = verbindung.execute("SELECT wert FROM zaehler WHERE id = 1").fetchone()
                wert = int(zeile[0])
                gelesen.set()
                if wartet_auf_anderen:
                    # Mit einer Zeitgrenze, sonst haengt die Probe unter
                    # `IMMEDIATE`: Dort kommt der zweite Schreiber gar nicht
                    # erst bis zu seinem `SELECT`, weil er schon am `BEGIN`
                    # wartet — auf ein Ereignis, das er selbst setzen muesste.
                    anderer_fertig.wait(timeout=cls.HALTEZEIT_SEKUNDEN)
                verbindung.execute("UPDATE zaehler SET wert = ? WHERE id = 1", (wert + 1,))
            ergebnisse[name] = "ok"
        except sqlite3.OperationalError as fehler:
            ergebnisse[name] = f"OperationalError: {fehler}"
        finally:
            datenbank.schliessen()

    def test_der_zweite_schreiber_wartet_und_schreibt_statt_sofort_zu_scheitern(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Beide Schreibvorgaenge kommen an, und keiner geht verloren.

        Der Ablauf ist **festgelegt und nicht erhofft**: `a` liest zuerst und
        haelt, `b` beginnt erst danach. Ohne diese Festlegung koennten beide
        zufaellig nacheinander laufen, und die Probe waere auch deferred gruen —
        also ein Test, der von der Maschinengeschwindigkeit abhaengt.
        """
        pfad = tmp_path / "zwei_schreiber.sqlite3"
        self._lege_zaehler_an(pfad)
        ergebnisse: dict[str, str] = {}
        a_hat_gelesen = threading.Event()
        b_ist_fertig = threading.Event()

        def lauf_a() -> None:
            self._erhoehe(pfad, ergebnisse, "a", a_hat_gelesen, b_ist_fertig, True)

        def lauf_b() -> None:
            a_hat_gelesen.wait(timeout=5)
            self._erhoehe(pfad, ergebnisse, "b", threading.Event(), b_ist_fertig, False)
            b_ist_fertig.set()

        faeden = [threading.Thread(target=lauf_a), threading.Thread(target=lauf_b)]
        for faden in faeden:
            faden.start()
        for faden in faeden:
            faden.join(timeout=15)

        assert ergebnisse == {"a": "ok", "b": "ok"}, ergebnisse

        with verbinde(pfad) as nachher:
            zeile = nachher.eine_zeile("SELECT wert FROM zaehler WHERE id = 1")
        assert zeile is not None
        # Zwei und nicht eins: Unter deferred haette einer der beiden auf einem
        # veralteten Lesestand `1` geschrieben oder gar nicht geschrieben.
        assert int(zeile["wert"]) == 2, "eine Erhoehung ist verlorengegangen"

    def test_die_probe_haengt_nicht_am_prozessinternen_riegel(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Zwei Verbindungen sind zwei `RLock`s — der Riegel deckt hier nichts.

        Ohne diese Zeile koennte jemand die Probe oben fuer erfuellt halten,
        weil `Datenbank._lock` schon serialisiert. Er tut es nicht: Er ist je
        Objekt, und die Probe baut ausdruecklich zwei.
        """
        pfad = tmp_path / "zwei_riegel.sqlite3"
        self._lege_zaehler_an(pfad)

        with verbinde(pfad) as eine, verbinde(pfad) as andere:
            assert eine.verbindung is not andere.verbindung
            assert eine._lock is not andere._lock
