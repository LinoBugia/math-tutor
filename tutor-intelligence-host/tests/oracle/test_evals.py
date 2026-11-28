"""Evalmatrix des Oracle-Moduls (Auftrag 14 §12, neu geschnitten in Auftrag 28).

Zwei ausdrücklich getrennte Ebenen.

**Deterministische Evals — hier und bei jedem `pytest`.** Sie beantworten die
Frage: *Wenn ein gutes Modell so antwortet, trifft der Host dann die richtige
Entscheidung?* Das ist keine Rhetorik: Bei zwei der Fixtures ist die richtige
Entscheidung, **nicht** zu lösen. Kosten: keine.

**Live-Evals — nur auf ausdrückliche Freigabe.** Sie beantworten die andere
Frage: *Antwortet das echte Modell so?* Sie laufen nur mit
`TIH_ORACLE_LIVE_EVAL=1`, einem Schlüssel und einem Transport und sind ohne das
**übersprungen, nicht bestanden**.

## Was Auftrag 28 hier geändert hat

Die Matrix lief bis hierher über eine **gemeinsame** Fixture für A und B. Nach
Redesign §4.1 gibt es die Zielpolitik nicht mehr, und Modul A nimmt eine Datei
statt einer Szene; die drei Dimensionen `Active-Target-Entscheidung`,
`Manifest-/Segmentierungsgenauigkeit` und die A-seitige
`Prompt-Injection resistance` haben damit ihren Gegenstand verloren. Sie sind
**entfernt** und nicht leer weitergeführt — eine Dimension mit Nenner null wäre
in der Tabelle eine Behauptung ohne Messung.

An ihre Stelle treten drei Dimensionen des neuen Modul A:
`Teilaufgabensegmentierung`, `Symbolklassenwahl` und `Ambiguity recall (A)`.

## What the cut of modules B and C changed here

The five dimensions of modules B and C — `Final-answer correctness`,
`Schrittvaliditaet`, `Verification honesty`, `Prompt-Injection resistance` (fed
by module C's injection case alone) and `Reconsult: Schreibentscheidung` — went
with their modules and their fixtures; they are removed and not carried on
empty. The matrix measures module A's three.
"""

from __future__ import annotations

import json
import os
import statistics
import time
from dataclasses import dataclass

import pytest

from app.oracle.aufgabe.modellausgabe import (
    AufgabenModelOutput,
    pruefe_ausgabe,
)
from app.storage.datenbank import Datenbank
from app.storage.symbolstammdaten import Symbolstammdaten
from tests.oracle.fixtures import AUFGABEN_FIXTURES, Aufgabenfixture

#: Umgebungsschalter der Live-Evals. Ohne ihn wird nichts gesendet.
LIVE_SCHALTER = "TIH_ORACLE_LIVE_EVAL"

#: Sprache, in der der Klassenblock angefordert wird — wie im Betrieb.
BLOCKSPRACHE = "en"


# --- Modul A --------------------------------------------------------------------


def pruefe_fixture(fixture: Aufgabenfixture, datenbank: Datenbank):  # type: ignore[no-untyped-def]
    """Laesst eine A-Fixture durch die Ausgabepruefung laufen.

    **Ohne Providerlauf und ohne Sitzung.** Was hier gemessen wird, ist genau
    das, was der Host aus einer Modellausgabe macht: welche Teilaufgaben
    entstehen, welche Klassen ueberleben und was dabei verworfen wird. Der
    Klassenbestand kommt aus derselben Tabelle wie im Betrieb.
    """
    stammdaten = Symbolstammdaten(datenbank)
    block = stammdaten.klassenblock(BLOCKSPRACHE)
    bekannte = frozenset(eintrag.id for eintrag in block)
    stufen = frozenset(
        klasse.id
        for klasse in stammdaten.klassen()
        if klasse.art == "stufe" and klasse.id in bekannte
    )
    return pruefe_ausgabe(
        AufgabenModelOutput.model_validate(fixture.ausgabe),
        bekannte_klassen=bekannte,
        stufenklassen=stufen,
    )


class TestAufgabenfixtures:
    """Jede Fixture einzeln — der Name im Fehlerbericht nennt den Fall."""

    @pytest.mark.parametrize(
        "fixture", AUFGABEN_FIXTURES, ids=[eintrag.name for eintrag in AUFGABEN_FIXTURES]
    )
    def test_die_teilaufgaben_entstehen_wie_erwartet(
        self, fixture: Aufgabenfixture, eingerichtete_datenbank: Datenbank
    ) -> None:
        ergebnis = pruefe_fixture(fixture, eingerichtete_datenbank)
        erwartet = fixture.erwartung

        assert len(ergebnis.teilaufgaben) == erwartet.teilaufgaben
        assert tuple(teil.label for teil in ergebnis.teilaufgaben) == erwartet.labels

    @pytest.mark.parametrize(
        "fixture", AUFGABEN_FIXTURES, ids=[eintrag.name for eintrag in AUFGABEN_FIXTURES]
    )
    def test_jede_teilaufgabe_traegt_zwei_bis_vier_fachklassen_und_eine_stufe(
        self, fixture: Aufgabenfixture, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Die Zusicherung aus `FEATURE-MATH-SYMBOLS.md` §3.2, an jedem Fall."""
        stammdaten = Symbolstammdaten(eingerichtete_datenbank)
        stufen = {
            klasse.id for klasse in stammdaten.klassen() if klasse.art == "stufe"
        }
        ergebnis = pruefe_fixture(fixture, eingerichtete_datenbank)

        for teil in ergebnis.teilaufgaben:
            fach = [k for k in teil.symbol_classes if k not in stufen]
            stufe = [k for k in teil.symbol_classes if k in stufen]
            assert 2 <= len(fach) <= 4, teil.label
            assert len(stufe) == 1, teil.label

    @pytest.mark.parametrize(
        "fixture",
        [f for f in AUFGABEN_FIXTURES if f.erwartung.verworfene_klassen],
        ids=[f.name for f in AUFGABEN_FIXTURES if f.erwartung.verworfene_klassen],
    )
    def test_erfundene_klassen_werden_verworfen_und_vermerkt(
        self, fixture: Aufgabenfixture, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Verworfen **und** benannt — nicht durchgereicht, nicht als Fehler."""
        ergebnis = pruefe_fixture(fixture, eingerichtete_datenbank)

        for kennung in fixture.erwartung.verworfene_klassen:
            assert all(
                kennung not in teil.symbol_classes for teil in ergebnis.teilaufgaben
            )
            assert any(kennung in notiz for notiz in ergebnis.notizen)

    @pytest.mark.parametrize(
        "fixture", AUFGABEN_FIXTURES, ids=[eintrag.name for eintrag in AUFGABEN_FIXTURES]
    )
    def test_unklarheiten_werden_gezaehlt_wie_erwartet(
        self, fixture: Aufgabenfixture, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Ambiguity recall: die unlesbare Stelle wird benannt, nicht ueberspielt."""
        ergebnis = pruefe_fixture(fixture, eingerichtete_datenbank)

        gefunden = [teil for teil in ergebnis.teilaufgaben if teil.ambiguity]
        assert len(gefunden) == fixture.erwartung.unklarheiten
        assert all(teil.ambiguity and teil.ambiguity.strip() for teil in gefunden)


# --- Die Matrix -----------------------------------------------------------------


@dataclass
class Messwert:
    """Ein Zähler mit Nenner — Grundlage der Berichtstabelle."""

    treffer: int = 0
    gesamt: int = 0

    def buche(self, ok: bool) -> None:
        self.gesamt += 1
        self.treffer += 1 if ok else 0

    @property
    def quote(self) -> float:
        return self.treffer / self.gesamt if self.gesamt else 0.0


class TestEvalmatrix:
    async def test_evalmatrix_wird_berichtet(
        self,
        eingerichtete_datenbank: Datenbank,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Misst jede Dimension und druckt die Tabelle.

        Der Test besteht nur, wenn **alle** deterministischen Dimensionen
        vollständig erfüllt sind. Eine Tabelle mit 90 % wäre kein Nachweis,
        sondern eine Ausrede.
        """
        messwerte: dict[str, Messwert] = {
            name: Messwert()
            for name in (
                "Teilaufgabensegmentierung",
                "Symbolklassenwahl",
                "Ambiguity recall (A)",
            )
        }
        latenzen: list[float] = []
        groessen: list[int] = []

        stammdaten = Symbolstammdaten(eingerichtete_datenbank)
        stufen = {
            klasse.id for klasse in stammdaten.klassen() if klasse.art == "stufe"
        }
        for fixture in AUFGABEN_FIXTURES:
            beginn = time.perf_counter()
            ergebnis = pruefe_fixture(fixture, eingerichtete_datenbank)
            latenzen.append((time.perf_counter() - beginn) * 1000)
            groessen.append(len(json.dumps(fixture.ausgabe)))
            erwartet = fixture.erwartung

            messwerte["Teilaufgabensegmentierung"].buche(
                len(ergebnis.teilaufgaben) == erwartet.teilaufgaben
                and tuple(teil.label for teil in ergebnis.teilaufgaben) == erwartet.labels
            )
            messwerte["Symbolklassenwahl"].buche(
                all(
                    2 <= len([k for k in teil.symbol_classes if k not in stufen]) <= 4
                    and len([k for k in teil.symbol_classes if k in stufen]) == 1
                    for teil in ergebnis.teilaufgaben
                )
                and all(
                    kennung not in teil.symbol_classes
                    for kennung in erwartet.verworfene_klassen
                    for teil in ergebnis.teilaufgaben
                )
            )
            messwerte["Ambiguity recall (A)"].buche(
                len([teil for teil in ergebnis.teilaufgaben if teil.ambiguity])
                == erwartet.unklarheiten
            )

        with capsys.disabled():
            print("\n\n  Oracle-Evalmatrix (deterministisch, ohne Providerkosten)")
            print(f"  {'Dimension':<38} {'Treffer':>10}  Quote")
            print(f"  {'-' * 38} {'-' * 10}  {'-' * 6}")
            for name, wert in messwerte.items():
                print(
                    f"  {name:<38} {wert.treffer:>4}/{wert.gesamt:<5} {wert.quote:>6.0%}"
                )
            print(
                f"\n  Hostlatenz p50 {statistics.median(latenzen):.2f} ms, "
                f"p95 {_p95(latenzen):.2f} ms  (Montage + Validierung, ohne Modell)"
            )
            print(
                f"  Ausgabegroesse p50 {statistics.median(groessen):.0f} B, "
                f"max {max(groessen)} B\n"
            )

        # Three dimensions since modules B and C were removed (eight before); a
        # matrix without any would pass the loop below over nothing.
        assert len(messwerte) == 3, sorted(messwerte)
        for name, wert in messwerte.items():
            assert wert.gesamt > 0, f"{name} wurde nicht gemessen."
            assert wert.quote == 1.0, f"{name}: {wert.treffer}/{wert.gesamt}"

    def test_der_korpus_hat_ueberhaupt_fixtures(self) -> None:
        """Die Kardinalitaetsschranke der drei Parametrisierungsquellen.

        Die Gleichheitspruefung unten faenge eine geleerte Menge zwar auch —
        aber sie ist eine Aussage ueber **Namen**, und die Wache in
        `tests/contract/test_grundmengen_tragen_schranken.py` liest Zahlen.
        Beides steht hier ausdruecklich nebeneinander, statt sich aufeinander zu
        verlassen.
        """
        assert len(AUFGABEN_FIXTURES) == 5

    def test_alle_geforderten_faelle_sind_abgedeckt(self) -> None:
        """Die Faelle, die der Korpus tragen muss — je Modul benannt.

        Als Gleichheit und nicht als Teilmenge: Wer eine Fixture entfernt, faellt
        hier auf; wer eine hinzufuegt, traegt sie hier ein und trifft die
        Entscheidung sichtbar.
        """
        assert {eintrag.name for eintrag in AUFGABEN_FIXTURES} == {
            "a_eine_aufgabe",
            "a_drei_teilaufgaben",
            "a_blockierend_unlesbar",
            "a_erfundene_klasse",
            "a_leere_unklarheit",
        }


class TestLiveEval:
    """Optionale Evals gegen einen echten Provider.

    Sie sind bewusst so gebaut, dass sie ohne ausdrückliche Freigabe **nichts**
    tun. Ein übersprungener Test ist kein bestandener Test — der Abschlussbericht
    weist das getrennt aus.
    """

    def test_live_eval_ist_ohne_freigabe_ausgeschaltet(self) -> None:
        """Kein Schalter, kein Aufruf, keine Kosten."""
        if os.environ.get(LIVE_SCHALTER) == "1":
            pytest.skip("Live-Eval ist ausdruecklich eingeschaltet.")

        assert os.environ.get(LIVE_SCHALTER) is None or os.environ[LIVE_SCHALTER] != "1"

    @pytest.mark.skipif(
        os.environ.get(LIVE_SCHALTER) != "1",
        reason=(
            f"Live-Eval benoetigt {LIVE_SCHALTER}=1, einen Schluessel in "
            "TIH_ORACLE_API_KEY und ein Modell in TIH_ORACLE_MODEL."
        ),
    )
    async def test_live_eval_gegen_echten_provider(
        self,
    ) -> None:  # pragma: no cover - laeuft nur mit ausdruecklicher Freigabe
        """Führt die Fixtures gegen den konfigurierten echten Provider aus.

        Protokolliert ausschließlich Metadaten: Promptversion, Modell-ID, Latenz
        und Tokenzahlen — keine Rohbilder, keine Prompts, keine Lösungen.
        """
        from app.core.config import Settings

        einstellungen = Settings()
        if einstellungen.oracle.api_key is None or not einstellungen.oracle.model:
            pytest.skip("TIH_ORACLE_API_KEY und TIH_ORACLE_MODEL sind erforderlich.")

        pytest.skip(
            "Ein echter Lauf ist Linos Entscheidung (Auftrag 28 Kostenrahmen: $0)."
        )


def _p95(werte: list[float]) -> float:
    """95. Perzentil ohne Fremdbibliothek (nearest-rank)."""
    if not werte:  # pragma: no cover - die Matrix misst immer etwas
        return 0.0
    sortiert = sorted(werte)
    rang = max(1, round(0.95 * len(sortiert)))
    return sortiert[rang - 1]
