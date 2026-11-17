"""Das Betreiberwerkzeug `python -m tools.datenbank` (Auftrag 27 §3.2, §3.4).

Es ist der **einzige** Ort, der die Datenbank schreibend anfasst — ausser dem
Transkriptschreiber. Deshalb wird es hier so geprueft, wie Lino es benutzt: ueber
`main()` mit echten Argumenten und einem Schreiber, der die Ausgabe sammelt.

Zwei Dinge, die diese Datei ausdruecklich nachweist:

* **`init` ist wiederholbar.** Zweimal laufen ergibt denselben Stand — bei
  Konfiguration, Prompts und Stammdaten gleichermassen.
* **Kein Prompttext und kein Schluessel steht je in der Ausgabe.** Von den
  Prompts erscheinen Kennung, Fassung, Hash und Laenge; der Text nicht.
"""

from __future__ import annotations

import pathlib

import pytest

from app.core.ids import SequenceIdFactory
from app.oracle.prompts import MODUL_JE_PROMPT, PROMPT_ROOT
from app.storage.datenbank import verbinde
from app.storage.inhalte import Inhalte
from app.storage.konfiguration import ZEILEN, Konfiguration
from app.storage.migrationen import SCHEMA_VERSION
from app.storage.promptspeicher import PromptResolver
from app.storage.symbolstammdaten import Symbolstammdaten
from tests.catalog_support import facts
from tests.conftest import TAXONOMIE
from tools.datenbank.__main__ import EXIT_BEDIENFEHLER, EXIT_OK, STAND_TABLES, main
from tools.datenbank.beispiel import (
    BEISPIEL_AUFGABE,
    BEISPIEL_MARKE,
    BEISPIEL_QUELLE,
    BEISPIEL_TEILAUFGABE,
)


class Ausgabe:
    """Sammelt, was das Werkzeug schreiben wuerde."""

    def __init__(self) -> None:
        self.zeilen: list[str] = []

    def __call__(self, zeile: str) -> None:
        self.zeilen.append(zeile)

    @property
    def text(self) -> str:
        return "\n".join(self.zeilen)


def rufe(*argumente: str, pfad: pathlib.Path) -> Ausgabe:
    ausgabe = Ausgabe()
    code = main(["--pfad", str(pfad), *argumente], schreiben=ausgabe)
    assert code == EXIT_OK, ausgabe.text
    return ausgabe


class TestInit:
    def test_ein_lauf_legt_alles_an(self, datenbankpfad: pathlib.Path) -> None:
        ausgabe = rufe("init", pfad=datenbankpfad)

        assert f"Schema 0 -> {SCHEMA_VERSION}." in ausgabe.text
        assert f"{len(ZEILEN)} Zeile(n) angelegt" in ausgabe.text
        with verbinde(datenbankpfad, anlegen=False) as datenbank:
            assert Konfiguration(datenbank).verstoesse() == []
            assert len(PromptResolver(datenbank).alle_aktiven()) == 3
            # Derived from the delivery since order 49 — the literals 34 and 320
            # stood here, and with the catalog of order 47 they were wrong.
            expected = facts()
            assert len(Symbolstammdaten(datenbank).klassen()) == len(expected.class_ids)
            assert len(Symbolstammdaten(datenbank).symbole()) == len(expected.symbol_ids)

    def test_zweimal_init_ergibt_denselben_stand(self, datenbankpfad: pathlib.Path) -> None:
        rufe("init", pfad=datenbankpfad)
        with verbinde(datenbankpfad, anlegen=False) as datenbank:
            erster = _abzug(datenbank)

        zweite = rufe("init", pfad=datenbankpfad)

        with verbinde(datenbankpfad, anlegen=False) as datenbank:
            assert _abzug(datenbank) == erster
        assert f"Schema bereits auf Version {SCHEMA_VERSION}." in zweite.text
        assert "0 Zeile(n) angelegt" in zweite.text

    def test_die_prompttexte_erscheinen_nicht_in_der_ausgabe(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        """Kennung, Fassung, Hash und Laenge — nie der Text."""
        ausgabe = rufe("init", pfad=datenbankpfad)

        for prompt_id in MODUL_JE_PROMPT:
            text = (PROMPT_ROOT / f"{prompt_id}.md").read_text(encoding="utf-8")
            erste_zeile = next(zeile for zeile in text.splitlines() if zeile.strip())
            assert erste_zeile not in ausgabe.text
            assert prompt_id in ausgabe.text


class TestStandUndKonfiguration:
    def test_der_stand_nennt_version_zeilen_und_klassenblock(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        rufe("init", pfad=datenbankpfad)

        ausgabe = rufe("stand", pfad=datenbankpfad)

        assert f"Schemaversion        : {SCHEMA_VERSION} (Code erwartet {SCHEMA_VERSION})" in (
            ausgabe.text
        )
        expected = facts()
        assert f"  {'symbol_classes':<16} {len(expected.class_ids):>6}" in ausgabe.text
        assert f"  {'symbols':<16} {len(expected.symbol_ids):>6}" in ausgabe.text
        assert (
            f"  {'symbol_explanations':<16} "
            f"{len(expected.symbol_ids) * len(expected.locales):>6}"
        ) in ausgabe.text
        assert "Symbol catalog       : in order" in ausgabe.text
        # Die Sprache wird genannt, angefragte wie gelieferte: Ein Rueckfall,
        # den niemand sieht, ist genau das stille Ersatzverhalten aus
        # Grundsatz K (Auftrag 34 §4.3).
        #
        # Die erwartete Sprache steht hier **gelesen und nicht gewusst**
        # (Auftrag 35 §3.1): Bis zum 2026-09-06 stand an dieser Stelle das
        # Literal `de`, und die Umstellung auf `en` machte die Zusicherung rot,
        # obwohl das Werkzeug genau das Richtige tat.
        with verbinde(datenbankpfad) as verbindung:
            deklariert = Symbolstammdaten(verbindung).fallback_locale
        assert deklariert, "ohne deklarierte Sprache prueft die Zeile darunter nichts"
        # Topics and stages (order 49 §3) — counted from the delivery.
        assert (
            f"Klassenblock Modul A : {len(expected.offered_to_the_model)} Klassen "
            f"(stage + topic), angefragt {deklariert}, geliefert {deklariert}"
        ) in ausgabe.text
        assert "Konfiguration        : in Ordnung" in ausgabe.text

    def test_die_konfiguration_zeigt_jeden_wertebereich(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        rufe("init", pfad=datenbankpfad)

        ausgabe = rufe("konfiguration", pfad=datenbankpfad)

        for schluessel in ZEILEN:
            assert schluessel in ausgabe.text
        assert "Alle Zeilen liegen in ihrem Wertebereich." in ausgabe.text

    def test_ein_gesetzter_wert_wird_sofort_zurueckgelesen(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        rufe("init", pfad=datenbankpfad)

        gut = rufe(
            "konfiguration-setzen",
            "--key",
            "max_provider_runs_per_user_window",
            "--wert",
            "12",
            pfad=datenbankpfad,
        )

        assert "Wert liegt in seinem Bereich." in gut.text

    def test_ein_unzulaessiger_wert_wird_beim_setzen_gemeldet(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        """Gesetzt wird ungeprueft; die Zusicherung gilt beim Lesen — sofort."""
        rufe("init", pfad=datenbankpfad)

        ausgabe = rufe(
            "konfiguration-setzen",
            "--key",
            "max_provider_runs_per_user_window",
            "--wert",
            "99999",
            pfad=datenbankpfad,
        )

        assert "ausserhalb des zulaessigen Bereichs" in ausgabe.text
        assert "Konfiguration        : 1 Befund(e)" in rufe("stand", pfad=datenbankpfad).text

    def test_die_grenzen_lassen_sich_auf_den_code_nachziehen(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        """Host-Review 27, W-4: der fehlende Reparaturweg, jetzt im Werkzeug.

        Simuliert wird die Lage nach einer Verengung im Code, hier ueber die
        Datenbankseite: Die Zeile traegt eine Grenze weiter als die Zusicherung
        des Codes, jeder Lesevorgang scheitert laut, und bis 27a konnte kein
        mitgelieferter Befehl sie anfassen.
        """
        rufe("init", pfad=datenbankpfad)
        with verbinde(datenbankpfad, anlegen=False) as datenbank:
            datenbank.ausfuehren(
                "UPDATE config SET max = 100000 WHERE key = 'oracle.timeout_seconds'"
            )
            assert Konfiguration(datenbank).verstoesse() != []

        ausgabe = rufe("konfiguration-grenzen-nachziehen", pfad=datenbankpfad)

        assert "1 Zeile(n) nachgezogen" in ausgabe.text
        assert "oracle.timeout_seconds: [0.001, 100000] -> [0.001, 300]" in ausgabe.text
        assert "Alle Zeilen liegen in ihrem Wertebereich." in ausgabe.text
        with verbinde(datenbankpfad, anlegen=False) as datenbank:
            assert Konfiguration(datenbank).verstoesse() == []

    def test_nachziehen_ohne_grund_aendert_nichts(self, datenbankpfad: pathlib.Path) -> None:
        """Ein Reparaturbefehl, der immer etwas tut, ist keiner."""
        rufe("init", pfad=datenbankpfad)

        ausgabe = rufe("konfiguration-grenzen-nachziehen", pfad=datenbankpfad)

        assert "nichts geaendert" in ausgabe.text

    def test_nachziehen_repariert_den_bereich_und_nicht_den_wert(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        """Der verbleibende Befund bleibt sichtbar statt still weggeraeumt."""
        rufe("init", pfad=datenbankpfad)
        rufe(
            "konfiguration-setzen",
            "--key",
            "max_provider_runs_per_user_window",
            "--wert",
            "99999",
            pfad=datenbankpfad,
        )

        ausgabe = rufe("konfiguration-grenzen-nachziehen", pfad=datenbankpfad)

        assert "1 verbleibende(r) BEFUND(E)" in ausgabe.text
        assert "max_provider_runs_per_user_window" in ausgabe.text

    def test_ein_unbekannter_schluessel_ist_ein_bedienfehler(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        rufe("init", pfad=datenbankpfad)
        ausgabe = Ausgabe()

        code = main(
            ["--pfad", str(datenbankpfad), "konfiguration-setzen", "--key", "x", "--wert", "1"],
            schreiben=ausgabe,
        )

        assert code == EXIT_BEDIENFEHLER
        assert "gibt es nicht" in ausgabe.text


class TestEinzelbefehle:
    def test_migrieren_allein_legt_nur_das_schema_an(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        rufe("migrieren", pfad=datenbankpfad)

        with verbinde(datenbankpfad, anlegen=False) as datenbank:
            assert Konfiguration(datenbank).alle_zeilen() == []
            assert Symbolstammdaten(datenbank).klassen() == []

    def test_symbol_catalog_import_alone(self, datenbankpfad: pathlib.Path) -> None:
        """The command of order 49 in place of `symbole-import` — and every number
        it prints is one the delivery holds.
        """
        rufe("migrieren", pfad=datenbankpfad)

        ausgabe = rufe(
            "symbol-catalog-import", "--source", str(TAXONOMIE), pfad=datenbankpfad
        )

        expected = facts()
        assert (
            f"classes      : {len(expected.class_ids)} (notation {len(expected.notation)}, "
            f"stage {len(expected.stages)}, superclass {len(expected.superclasses)}, "
            f"topic {len(expected.topics)})"
        ) in ausgabe.text
        assert (
            f"symbols      : {len(expected.symbol_ids)}, {expected.assignments} class assignments"
        ) in ausgabe.text
        assert f"writing order: {expected.order_ranks} ranks" in ausgabe.text
        assert f"fallback_locale {expected.fallback_locale} carried into config" in ausgabe.text
        assert "subexercises : 0 class list(s) carried into the new vocabulary" in ausgabe.text

    def test_the_old_import_command_is_gone_and_says_so_loudly(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        """Order 49: the first vocabulary "wird … nicht mehr importiert". A command
        that kept the old name and did something else would be the quiet kind of
        change; an unknown command is refused by the parser.
        """
        rufe("migrieren", pfad=datenbankpfad)

        with pytest.raises(SystemExit) as stopped:
            main(["--pfad", str(datenbankpfad), "symbole-import"], schreiben=Ausgabe())

        assert stopped.value.code == EXIT_BEDIENFEHLER

    def test_prompts_import_allein(self, datenbankpfad: pathlib.Path) -> None:
        rufe("migrieren", pfad=datenbankpfad)

        rufe("prompts-import", "--quelle", str(PROMPT_ROOT), pfad=datenbankpfad)

        with verbinde(datenbankpfad, anlegen=False) as datenbank:
            assert set(PromptResolver(datenbank).alle_aktiven()) == {"a", "b", "c"}

    def test_transkripte_ohne_laeufe_sagen_das(self, datenbankpfad: pathlib.Path) -> None:
        rufe("init", pfad=datenbankpfad)

        assert "Keine Laeufe protokolliert." in rufe("transkripte", pfad=datenbankpfad).text


class TestKonfigurationAnlegen:
    """Der Weg einer **neuen** Zeile in eine **gepflegte** Datenbank (Auftrag 37).

    Die Ausgangslage ist eine Datenbank von vor Auftrag 37: `exercise_list.
    max_entries` fehlt, ein Prompt ist in der Tabelle nachgezogen worden, ein Wert
    ist verstellt. Nach dem Befehl ist genau die fehlende Zeile da — und sonst ist
    alles, wie es war.
    """

    @staticmethod
    def gepflegt(pfad: pathlib.Path) -> tuple[int, str]:
        """Die Ausgangslage. Liefert die aktive Fassung von Modul B und den Wert."""
        from datetime import UTC, datetime

        from app.storage.konfiguration import setze
        from app.storage.promptspeicher import Promptspeicher

        rufe("init", pfad=pfad)
        with verbinde(pfad, anlegen=False) as datenbank:
            datenbank.ausfuehren("DELETE FROM config WHERE key = 'exercise_list.max_entries'")
            aktiv = PromptResolver(datenbank).fuer_modul("b")
            getunt = Promptspeicher(datenbank).schreibe_fassung(
                prompt_id=aktiv.prompt_id,
                modul="b",
                text=aktiv.text + "\nIm Testbetrieb nachgezogen.\n",
                jetzt=datetime(2026, 9, 11, tzinfo=UTC),
            )
            setze(datenbank, "max_provider_runs_per_user_window", "7", jetzt=datetime.now(UTC))
            return getunt.version, "7"

    def test_die_fehlende_zeile_kommt_und_sonst_bleibt_alles(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        fassung, wert = self.gepflegt(datenbankpfad)
        with verbinde(datenbankpfad, anlegen=False) as datenbank:
            vorher = {z.key: z.value for z in Konfiguration(datenbank).alle_zeilen()}
        assert "exercise_list.max_entries" not in vorher

        ausgabe = rufe("konfiguration-anlegen", pfad=datenbankpfad)

        assert "1 Zeile(n) angelegt: exercise_list.max_entries" in ausgabe.text
        assert "Alle Zeilen liegen in ihrem Wertebereich." in ausgabe.text
        with verbinde(datenbankpfad, anlegen=False) as datenbank:
            nachher = {z.key: z.value for z in Konfiguration(datenbank).alle_zeilen()}
            assert nachher == {**vorher, "exercise_list.max_entries": "50"}
            assert nachher["max_provider_runs_per_user_window"] == wert
            assert PromptResolver(datenbank).fuer_modul("b").version == fassung

    def test_zweimal_aufgerufen_legt_er_nichts_an(self, datenbankpfad: pathlib.Path) -> None:
        self.gepflegt(datenbankpfad)
        rufe("konfiguration-anlegen", pfad=datenbankpfad)

        ausgabe = rufe("konfiguration-anlegen", pfad=datenbankpfad)

        assert "Keine Zeile fehlte; nichts angelegt." in ausgabe.text

    def test_die_meldung_einer_fehlenden_zeile_nennt_einen_befehl_den_es_gibt(self) -> None:
        """Sie nannte ihn seit Auftrag 27 — und es gab ihn nicht."""
        from app.storage import konfiguration as modul
        from tests.contract.test_betriebsanleitung import echte_befehle

        quelle = pathlib.Path(modul.__file__).read_text(encoding="utf-8")

        assert "python -m tools.datenbank konfiguration-anlegen" in quelle
        assert "konfiguration-anlegen" in echte_befehle("datenbank")


class TestBeispielaufgabe:
    """Der Saatbefehl aus Auftrag 31a §4 (Host-Review 31, B-5).

    Er macht den **positiven** Nachweis der Betriebsanleitung zu $0
    abarbeitbar: Vor dem ersten bezahlten Lauf gibt es sonst keine
    Teilaufgabenkennung, und Schritt 4.3 endet in `404`.
    """

    def test_er_legt_eine_teilaufgabe_mit_loesung_an(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        rufe("init", pfad=datenbankpfad)

        ausgabe = rufe("beispielaufgabe", pfad=datenbankpfad)

        assert f"TEILAUFGABE={BEISPIEL_TEILAUFGABE}" in ausgabe.text
        with verbinde(datenbankpfad, anlegen=False) as datenbank:
            inhalte = Inhalte(datenbank)
            teilaufgabe = inhalte.teilaufgabe(BEISPIEL_TEILAUFGABE)
            loesung = inhalte.juengste_loesung(BEISPIEL_TEILAUFGABE)

        assert teilaufgabe is not None
        # Ohne Loesung traegt der Nachweis nicht: `GET /get-solution/…` soll
        # `ready` liefern und keinen Solve ausloesen.
        assert loesung is not None and loesung.version == 1
        assert teilaufgabe.sol_counter == 1
        # Und keine blockierende Unklarheit — die haette `blocked` ergeben.
        assert teilaufgabe.ambiguity is None

    def test_aufgabe_und_loesung_sind_als_beispiel_erkennbar(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        """In der Kennung **und** im Text — sonst haelt sie jemand fuer ein Blatt."""
        rufe("init", pfad=datenbankpfad)
        rufe("beispielaufgabe", pfad=datenbankpfad)

        with verbinde(datenbankpfad, anlegen=False) as datenbank:
            inhalte = Inhalte(datenbank)
            aufgabe = inhalte.aufgabe(BEISPIEL_AUFGABE)
            teilaufgabe = inhalte.teilaufgabe(BEISPIEL_TEILAUFGABE)
            loesung = inhalte.juengste_loesung(BEISPIEL_TEILAUFGABE)

        assert aufgabe is not None and teilaufgabe is not None and loesung is not None
        assert "beispiel" in teilaufgabe.id
        assert BEISPIEL_MARKE in teilaufgabe.subexercise_md
        assert BEISPIEL_MARKE in loesung.solution_md
        # `source_file` nennt den Befehl und keine Datei: es gibt keine.
        assert aufgabe.source_file == BEISPIEL_QUELLE

    def test_er_schreibt_keine_runs_zeile(self, datenbankpfad: pathlib.Path) -> None:
        """**Die Bedingung, die den Kostennachweis traegt.**

        Schritt 6.7 der Anleitung verlangt vor dem Zweigwechsel „leer oder nur
        Replay-Laeufe". Eine erfundene `runs`-Zeile saehe dort aus wie ein
        bezahlter Lauf und machte genau diese Kontrolle wertlos.
        """
        rufe("init", pfad=datenbankpfad)
        rufe("beispielaufgabe", pfad=datenbankpfad)

        ausgabe = rufe("transkripte", "--grenze", "5", pfad=datenbankpfad)

        assert "Keine Laeufe protokolliert." in ausgabe.text
        with verbinde(datenbankpfad, anlegen=False) as datenbank:
            zeile = datenbank.eine_zeile("SELECT COUNT(*) AS anzahl FROM runs")
        assert zeile is not None and int(zeile["anzahl"]) == 0

    def test_zweimal_aufgerufen_aendert_nichts(self, datenbankpfad: pathlib.Path) -> None:
        """Wiederholbar und folgenlos — die Entscheidung aus 31a §4.

        Eine zweite Fassung waere schlimmer als ein Abbruch: `sol_counter`
        stuende auf 2, ohne dass je ein Lauf stattgefunden haette.
        """
        rufe("init", pfad=datenbankpfad)
        rufe("beispielaufgabe", pfad=datenbankpfad)
        with verbinde(datenbankpfad, anlegen=False) as datenbank:
            erster = _abzug(datenbank)

        zweite = rufe("beispielaufgabe", pfad=datenbankpfad)

        with verbinde(datenbankpfad, anlegen=False) as datenbank:
            inhalte = Inhalte(datenbank)
            assert _abzug(datenbank) == erster
            teilaufgabe = inhalte.teilaufgabe(BEISPIEL_TEILAUFGABE)
            fassungen = datenbank.abfragen(
                "SELECT id FROM solutions WHERE subexercise_id = ?",
                (BEISPIEL_TEILAUFGABE,),
            )
        assert teilaufgabe is not None and teilaufgabe.sol_counter == 1
        assert len(fassungen) == 1
        assert "Nichts angelegt" in zweite.text
        # Auch der zweite Aufruf sagt, dass es Beispieldaten sind.
        assert BEISPIEL_MARKE in zweite.text

    async def test_die_route_liefert_damit_ready_ohne_einen_solve(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        """**Der Zweck des Befehls, an der Route nachgefahren.**

        Nicht ueber die Datenbank behauptet, sondern ueber `LoesungsModul.hole()`
        — dieselbe Stelle, die `GET /get-solution/{subexerciseId}` ruft.

        Der Provider hat **kein Skript**: Wird er gerufen, wirft er. Damit ist
        `ready` nicht nur der erwartete Zustand, sondern der Beleg, dass kein
        Lauf stattgefunden hat. Und `provider.call_count` sagt es noch einmal in
        einer Zahl.
        """
        from app.oracle.solver.contracts import Loesungsstand
        from tests.oracle import builders
        from tests.oracle.conftest import make_module

        rufe("init", pfad=datenbankpfad)
        rufe("beispielaufgabe", pfad=datenbankpfad)
        provider = builders.ScriptedProvider()

        with verbinde(datenbankpfad, anlegen=False) as datenbank:
            modul = make_module(
                _settings_fuer(datenbankpfad),
                provider,
                SequenceIdFactory(),
                datenbank,
            )
            antwort = await modul.loesungen.hole(BEISPIEL_TEILAUFGABE)

        assert antwort.status is Loesungsstand.READY, antwort
        assert antwort.solution_md is not None and BEISPIEL_MARKE in antwort.solution_md
        assert provider.call_count == 0, "Der Abruf hat einen Providerlauf ausgeloest."


def _settings_fuer(pfad: pathlib.Path) -> object:
    from app.core.config import Settings

    return Settings(environment="test", db_path=str(pfad), agent_secret="x" * 40)


class TestBedienfehler:
    def test_ohne_pfad_und_ohne_umgebung_bricht_es_ab(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("TIH_DB_PATH", raising=False)
        ausgabe = Ausgabe()

        code = main(["stand"], schreiben=ausgabe)

        assert code == EXIT_BEDIENFEHLER
        assert "Kein Datenbankpfad" in ausgabe.text

    def test_ein_pfad_im_quellbaum_bricht_ab(self) -> None:
        from app.storage.datenbank import QUELLBAUM

        ausgabe = Ausgabe()

        code = main(["--pfad", str(QUELLBAUM / "x.sqlite3"), "init"], schreiben=ausgabe)

        assert code == EXIT_BEDIENFEHLER
        assert "Quellbaum" in ausgabe.text

    def test_ein_befehl_gegen_eine_nicht_migrierte_datei_bricht_ab(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        rufe("migrieren", pfad=datenbankpfad)
        ausgabe = Ausgabe()

        code = main(
            ["--pfad", str(datenbankpfad), "prompts-import", "--quelle", "/gibt/es/nicht"],
            schreiben=ausgabe,
        )

        assert code == EXIT_BEDIENFEHLER
        assert "nicht lesbar" in ausgabe.text

    def test_stand_stuerzt_gegen_eine_fremde_datei_nicht_ab(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        """Host-Review 27, W-1: Hier stand ein unbehandelter `OperationalError`.

        Ein Traceback ist an dieser Stelle die schlechteste Antwort — er sieht
        nach einem Fehler des Werkzeugs aus, obwohl er eine Aussage ueber die
        Datei ist. `stand` zeigt jetzt erst, was in der Datei steht, und sagt
        dann, was zu tun ist.
        """
        with verbinde(datenbankpfad) as datenbank:
            datenbank.ausfuehren("CREATE TABLE irgendwas_fremdes (id INTEGER PRIMARY KEY)")
            datenbank.ausfuehren(f"PRAGMA user_version = {SCHEMA_VERSION}")
        ausgabe = Ausgabe()

        code = main(["--pfad", str(datenbankpfad), "stand"], schreiben=ausgabe)

        assert code == EXIT_BEDIENFEHLER
        assert f"Schemaversion        : {SCHEMA_VERSION}" in ausgabe.text
        # One line per table `stand` counts — read from the tool. (Nine until
        # order 49 added the cards of the symbols to that list.)
        assert len(STAND_TABLES) >= 9
        assert ausgabe.text.count("FEHLT") == len(STAND_TABLES)
        assert "Migrieren hilft nicht" in ausgabe.text
        assert "Traceback" not in ausgabe.text

    def test_ein_lesender_befehl_gegen_eine_fremde_datei_meldet_statt_zu_stuerzen(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        """Die Auffanglinie in `main()`: kein Befehl endet mit einem Traceback."""
        with verbinde(datenbankpfad) as datenbank:
            datenbank.ausfuehren("CREATE TABLE irgendwas_fremdes (id INTEGER PRIMARY KEY)")
            datenbank.ausfuehren(f"PRAGMA user_version = {SCHEMA_VERSION}")
        ausgabe = Ausgabe()

        code = main(["--pfad", str(datenbankpfad), "konfiguration"], schreiben=ausgabe)

        assert code == EXIT_BEDIENFEHLER
        assert "antwortet nicht wie erwartet" in ausgabe.text
        assert "tools.datenbank stand" in ausgabe.text

    def test_migrieren_gegen_eine_fremde_datei_ist_keine_sackgasse(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        """Vorher: „Schema bereits auf Version 1." und der Betreiber stand da."""
        with verbinde(datenbankpfad) as datenbank:
            datenbank.ausfuehren("CREATE TABLE irgendwas_fremdes (id INTEGER PRIMARY KEY)")
            datenbank.ausfuehren(f"PRAGMA user_version = {SCHEMA_VERSION}")
        ausgabe = Ausgabe()

        code = main(["--pfad", str(datenbankpfad), "migrieren"], schreiben=ausgabe)

        assert code == EXIT_BEDIENFEHLER
        assert "Schema bereits auf Version" not in ausgabe.text
        assert "tools.datenbank init" in ausgabe.text

    def test_eine_kaputte_taxonomie_wird_nicht_geschrieben(
        self, datenbankpfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        rufe("init", pfad=datenbankpfad)
        leer = tmp_path / "kaputt"
        leer.mkdir()
        ausgabe = Ausgabe()

        code = main(
            ["--pfad", str(datenbankpfad), "symbol-catalog-import", "--source", str(leer)],
            schreiben=ausgabe,
        )

        assert code == EXIT_BEDIENFEHLER
        assert "File not readable" in ausgabe.text
        with verbinde(datenbankpfad, anlegen=False) as datenbank:
            assert len(Symbolstammdaten(datenbank).klassen()) == len(facts().class_ids)


def _abzug(datenbank: object) -> list[tuple[str, ...]]:
    """Konfiguration, Prompts und Stammdaten als vergleichbarer Abzug."""
    from app.storage.datenbank import Datenbank

    assert isinstance(datenbank, Datenbank)
    zeilen: list[tuple[str, ...]] = []
    for tabelle in (
        "config",
        "prompts",
        "symbol_classes",
        "symbols",
        "symbol_class_members",
        "symbol_explanations",
        "symbol_writing_order",
        "symbol_class_migration",
        "symbol_catalog_meta",
    ):
        for zeile in datenbank.abfragen(f"SELECT * FROM {tabelle} ORDER BY 1"):  # noqa: S608
            zeilen.append((tabelle, *(str(wert) for wert in zeile)))
    return zeilen
