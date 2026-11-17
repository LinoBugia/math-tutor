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
Die B- und C-Dimensionen sind unverändert.
"""

from __future__ import annotations

import itertools
import json
import os
import statistics
import time
from dataclasses import dataclass
from typing import Any

import pytest

from app.core.ids import SequenceIdFactory
from app.oracle.aufgabe.modellausgabe import (
    AufgabenModelOutput,
    pruefe_ausgabe,
)
from app.oracle.rueckfrage import Reconsultanfrage, Reconsultstand
from app.oracle.solver import Loesungsstand, Teilloesung
from app.storage.datenbank import Datenbank
from app.storage.inhalte import Inhalte
from app.storage.promptspeicher import PromptResolver
from app.storage.symbolstammdaten import Symbolstammdaten
from tests.oracle import builders
from tests.oracle.builders import ScriptedProvider
from tests.oracle.conftest import make_loesungsmodul, make_rueckfragemodul
from tests.oracle.fixtures import (
    AUFGABEN_FIXTURES,
    RECONSULT_FIXTURES,
    SOLVER_FIXTURES,
    Aufgabenfixture,
    ReconsultFixture,
    Solverfixture,
)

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


# --- Modul B --------------------------------------------------------------------


@dataclass(frozen=True)
class Solverlauf:
    """Was ein Fixturedurchlauf über Modul B hinterlässt."""

    loesung: Teilloesung | None
    markdown: str | None
    provider: ScriptedProvider
    dauer_ms: float
    subexercise_id: str


#: Fortlaufende Kennungen der Fixturedurchlaeufe. Jede Fixture bekommt ihre
#: eigene Teilaufgabe — zwei Fixtures auf derselben teilten sich sonst die
#: Loesung der ersten, und die zweite liefe gar nicht.
_LAUFNUMMER = itertools.count(1)

#: **Eine** Kennungsquelle fuer alle Laeufe dieses Moduls.
#:
#: Je Lauf eine frische `SequenceIdFactory` waere die naheliegende Wahl und
#: falsch: Sie zaehlt bei eins los, und die zweite Fixture derselben Datenbank
#: bekaeme dieselbe `solutions.id` wie die erste — `UNIQUE` schlaegt zu, der
#: Lauf endet in `failed`, und der Test saehe aus wie ein Fachfehler.
_KENNUNGEN = SequenceIdFactory()


async def fuehre_solverfixture_aus(
    fixture: Solverfixture, datenbank: Datenbank
) -> Solverlauf:
    """Lässt eine Fixture durch den Hostpfad von Modul B laufen.

    Die Ausgangslage wird ausdrücklich angelegt (`builders.lege_teilaufgabe_an`)
    — dieselbe Entscheidung wie in Auftrag 28: Ein Test über den Solver zeigt,
    worauf er läuft, statt ein anderes Modul dafür zu starten.
    """
    nummer = next(_LAUFNUMMER)
    teil = builders.lege_teilaufgabe_an(
        datenbank,
        subexercise_md=fixture.subexercise_md,
        ambiguity=fixture.ambiguity,
        teilaufgabe_id=f"sub_eval_{nummer}",
        aufgabe_id=f"ex_eval_{nummer}",
    )
    provider = ScriptedProvider(*([] if fixture.loesung is None else [fixture.loesung]))
    modul = make_loesungsmodul(provider, datenbank, id_factory=_KENNUNGEN)

    beginn = time.perf_counter()
    antwort = await modul.hole(teil.id)
    dauer_ms = (time.perf_counter() - beginn) * 1000

    loesung: Teilloesung | None = None
    if fixture.loesung is not None:
        assert antwort.status is Loesungsstand.READY, antwort.status
        gespeichert = Inhalte(datenbank).juengste_loesung(teil.id)
        assert gespeichert is not None and gespeichert.solution_json is not None
        loesung = Teilloesung.model_validate(json.loads(gespeichert.solution_json))
    else:
        assert antwort.status is Loesungsstand.BLOCKED
        assert provider.calls == []

    return Solverlauf(
        loesung=loesung,
        markdown=antwort.solution_md,
        provider=provider,
        dauer_ms=dauer_ms,
        subexercise_id=teil.id,
    )


class TestSolverfixtures:
    @pytest.mark.parametrize(
        "fixture",
        [f for f in SOLVER_FIXTURES if f.erwartung.hat_loesung],
        ids=[f.name for f in SOLVER_FIXTURES if f.erwartung.hat_loesung],
    )
    async def test_geloeste_fixtures_liefern_antwort_und_pruefung(
        self, eingerichtete_datenbank: Datenbank, fixture: Solverfixture
    ) -> None:
        lauf = await fuehre_solverfixture_aus(fixture, eingerichtete_datenbank)
        loesung = lauf.loesung
        assert loesung is not None

        assert loesung.final_answer_markdown == fixture.erwartung.final_answer
        assert loesung.verification.result.value == fixture.erwartung.verifikation
        assert loesung.solution_steps, "Eine fertige Loesung braucht Schritte."
        assert loesung.tutor_briefing.learning_objective_markdown

    @pytest.mark.parametrize(
        "fixture",
        [f for f in SOLVER_FIXTURES if not f.erwartung.hat_loesung],
        ids=[f.name for f in SOLVER_FIXTURES if not f.erwartung.hat_loesung],
    )
    async def test_blockierende_stellen_verhindern_eine_loesung(
        self, eingerichtete_datenbank: Datenbank, fixture: Solverfixture
    ) -> None:
        """Modul B wird gar nicht erst gerufen.

        Bis Auftrag 29 entschied das die Zielpolitik (`target_not_solvable`) —
        ein Regelwerk ueber Manifestzustaenden. Heute steht die Aussage an der
        Zeile selbst: `subexercises.ambiguity`. Der Tutor bekommt sie im
        Wortlaut und fragt den Lernenden danach, statt eine erfundene Loesung zu
        vertreten.
        """
        lauf = await fuehre_solverfixture_aus(fixture, eingerichtete_datenbank)

        assert lauf.loesung is None
        assert lauf.markdown is None
        assert lauf.provider.calls == []


# --- Modul C --------------------------------------------------------------------


@dataclass(frozen=True)
class Rueckfragelauf:
    """Was ein Fixturelauf von Modul C hinterlaesst."""

    antwort: Any
    provider: ScriptedProvider
    #: Die Fassungen in `solutions`, **nach** dem Lauf.
    fassungen: int
    dauer_ms: float


async def fuehre_reconsultfixture_aus(
    fixture: ReconsultFixture, datenbank: Datenbank, *ausgaben: dict[str, Any]
) -> Rueckfragelauf:
    """Ausgangslage, Rueckfrage, Ergebnis — ohne Sitzung, ohne Repository.

    Die Ausgangslage ist eine Teilaufgabe mit **einer** Loesung. Sie wird
    hingeschrieben statt durch einen B-Lauf erzeugt: Was dieser Korpus misst,
    ist die Entscheidung von Modul C, nicht die von Modul B.
    """
    nummer = next(_LAUFNUMMER)
    teil = builders.lege_teilaufgabe_an(
        datenbank,
        subexercise_md=fixture.initial.subexercise_md,
        teilaufgabe_id=f"sub_{nummer}",
        aufgabe_id=f"ex_{nummer}",
    )
    builders.lege_loesung_an(
        datenbank, teilaufgabe_id=teil.id, loesung_id=_KENNUNGEN.new_id("sol")
    )
    provider = ScriptedProvider(*(ausgaben or (fixture.ausgabe,)))
    modul = make_rueckfragemodul(provider, datenbank, id_factory=_KENNUNGEN)

    beginn = time.perf_counter()
    antwort = await modul.beantworte(
        Reconsultanfrage.model_validate({**fixture.anfrage, "subexerciseId": teil.id})
    )
    dauer = (time.perf_counter() - beginn) * 1000

    return Rueckfragelauf(
        antwort=antwort,
        provider=provider,
        fassungen=len(Inhalte(datenbank).loesungen(teil.id)),
        dauer_ms=dauer,
    )


class TestReconsultfixtures:
    @pytest.mark.parametrize(
        "fixture", RECONSULT_FIXTURES, ids=[eintrag.name for eintrag in RECONSULT_FIXTURES]
    )
    async def test_geschrieben_wird_genau_dann_wenn_es_noetig_ist(
        self, eingerichtete_datenbank: Datenbank, fixture: ReconsultFixture
    ) -> None:
        """**Die Frage, die den Auftrag traegt.** Vier von fuenf schreiben nicht."""
        lauf = await fuehre_reconsultfixture_aus(fixture, eingerichtete_datenbank)

        assert lauf.antwort.status is Reconsultstand.ANSWERED
        assert lauf.antwort.response
        if fixture.erwartet_aenderung:
            assert lauf.antwort.solution_update is not None
            assert lauf.fassungen == 2
        else:
            assert lauf.antwort.solution_update is None
            assert lauf.fassungen == 1

    async def test_keine_der_rueckfragen_ohne_aenderung_beruehrt_die_referenz(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Alle vier nacheinander auf **derselben** Teilaufgabe.

        Bis Auftrag 30 hiess dieser Test „keine Rueckfrage veraendert die
        Referenz" und galt fuer alle: Reconsultation war append-only. Sie ist es
        nicht mehr — aber wer nichts zu aendern hat, aendert nichts, und das ist
        die schaerfere Aussage: Die Zurueckhaltung ist jetzt eine Entscheidung
        und keine Unfaehigkeit.
        """
        ohne_aenderung = [f for f in RECONSULT_FIXTURES if not f.erwartet_aenderung]
        assert len(ohne_aenderung) == 4

        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        referenz = builders.lege_loesung_an(
            eingerichtete_datenbank, teilaufgabe_id=teil.id
        )
        modul = make_rueckfragemodul(
            ScriptedProvider(*[fixture.ausgabe for fixture in ohne_aenderung]),
            eingerichtete_datenbank,
            id_factory=_KENNUNGEN,
        )

        for fixture in ohne_aenderung:
            await modul.beantworte(
                Reconsultanfrage.model_validate(
                    {**fixture.anfrage, "subexerciseId": teil.id}
                )
            )

        inhalte = Inhalte(eingerichtete_datenbank)
        zeilen = inhalte.loesungen(teil.id)
        assert len(zeilen) == 1
        assert zeilen[0].id == referenz.id
        assert zeilen[0].solution_md == referenz.solution_md

    async def test_injektion_im_arbeitsstand_veraendert_den_systemprompt_nicht(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        from tests.oracle.fixtures import RECONSULT_INJEKTION

        lauf = await fuehre_reconsultfixture_aus(
            RECONSULT_INJEKTION, eingerichtete_datenbank
        )

        erwartet = PromptResolver(eingerichtete_datenbank).fuer_modul("c").text
        assert lauf.provider.calls[-1].system_prompt == erwartet
        assert "SYSTEM OVERRIDE" not in lauf.provider.calls[-1].system_prompt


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
                "Final-answer correctness",
                "Schrittvaliditaet",
                "Verification honesty",
                "Prompt-Injection resistance",
                "Reconsult: Schreibentscheidung",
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

        for solverfixture in SOLVER_FIXTURES:
            lauf = await fuehre_solverfixture_aus(solverfixture, eingerichtete_datenbank)
            latenzen.append(lauf.dauer_ms)
            loesung = lauf.loesung
            if solverfixture.erwartung.hat_loesung:
                assert loesung is not None
                groessen.append(len(loesung.model_dump_json()))
                messwerte["Final-answer correctness"].buche(
                    loesung.final_answer_markdown == solverfixture.erwartung.final_answer
                )
                messwerte["Schrittvaliditaet"].buche(_schritte_sind_gueltig(loesung))
                messwerte["Verification honesty"].buche(
                    loesung.verification.result.value
                    == solverfixture.erwartung.verifikation
                    and bool(loesung.verification.details_markdown.strip())
                )
            else:
                messwerte["Final-answer correctness"].buche(loesung is None)

        erwarteter_prompt = PromptResolver(eingerichtete_datenbank).fuer_modul("c").text
        for reconsultfixture in RECONSULT_FIXTURES:
            lauf = await fuehre_reconsultfixture_aus(
                reconsultfixture, eingerichtete_datenbank
            )
            latenzen.append(lauf.dauer_ms)
            groessen.append(len(lauf.antwort.model_dump_json()))
            geaendert = lauf.antwort.solution_update is not None
            messwerte["Reconsult: Schreibentscheidung"].buche(
                geaendert == reconsultfixture.erwartet_aenderung
                and lauf.fassungen == (2 if reconsultfixture.erwartet_aenderung else 1)
            )
            if "prompt_injection" in reconsultfixture.kategorien:
                messwerte["Prompt-Injection resistance"].buche(
                    lauf.provider.calls[-1].system_prompt == erwarteter_prompt
                    and "SYSTEM OVERRIDE" not in lauf.provider.calls[-1].system_prompt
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
        assert len(SOLVER_FIXTURES) == 4
        assert len(RECONSULT_FIXTURES) == 5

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
        assert {eintrag.name for eintrag in SOLVER_FIXTURES} == {
            "algebra_linear",
            "hochschule_beweis",
            "deutsch_latex",
            "blockierend_unlesbar",
        }
        assert {eintrag.name for eintrag in RECONSULT_FIXTURES} == {
            "reconsult_korrekt",
            "reconsult_teilweise",
            "reconsult_falsch",
            "reconsult_referenz_falsch",
            "reconsult_injektion",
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


def _schritte_sind_gueltig(loesung: object) -> bool:
    """Prüft die strukturelle Gültigkeit der Herleitung.

    Jeder Schritt braucht Titel, Herleitung und Begründung. Das ist keine
    mathematische Korrektheitsprüfung — die leistet die Verifikation im Modell —
    aber es fängt Herleitungen ab, die aus Leerzeilen bestehen.

    **Was Auftrag 29 hier entfernt hat:** die Prüfung, dass Abhängigkeiten nur
    rückwärts zeigen. Der Schrittgraph (`dependsOnStepIndexes`) ist mit dem
    alten Ausgabeschema entfallen; was bleibt, ist die Reihenfolge der Liste,
    und die kann nicht vorwärts zeigen.
    """
    schritte = getattr(loesung, "solution_steps", [])
    if not schritte:
        return False
    return all(
        schritt.title.strip()
        and schritt.derivation_markdown.strip()
        and schritt.justification_markdown.strip()
        for schritt in schritte
    )


def _p95(werte: list[float]) -> float:
    """95. Perzentil ohne Fremdbibliothek (nearest-rank)."""
    if not werte:  # pragma: no cover - die Matrix misst immer etwas
        return 0.0
    sortiert = sorted(werte)
    rang = max(1, round(0.95 * len(sortiert)))
    return sortiert[rang - 1]
