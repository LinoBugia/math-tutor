"""Modellausgabe von Modul B → gepruefte Loesung → `solution_md`.

Diese Datei prueft die Stelle, an der ein Sprachmodell scheitern **soll**: eine
plausibel aussehende Loesung, die trotzdem unbrauchbar waere — ein Endergebnis
ohne Weg, eine Verifikation, die `passed` meldet, ohne eine Methode durchgefuehrt
zu haben, ein Dokument, das den Kontext des Agenten sprengt.

Sie loest zwei Dateien ab, deren Gegenstand mit dem alten Modul B entfallen ist:
`test_assembly.py` (Montage ueber `build_solution()`) und den Loesungsteil von
`test_markdown.py` (`render_solution_markdown()`). Was uebernommen wurde, steht
mit Grund in `ABSCHLUSSBERICHT-29-modul-b-neu.md` §5; was entfallen ist, ebenso.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.oracle.limits import MAX_SHORT_TEXT
from app.oracle.model_output import OracleOutputError
from app.oracle.solver import (
    MAX_LOESUNG_MARKDOWN,
    LoesungModelOutput,
    Teilloesung,
    loesung_output_schema,
    pruefe_ausgabe,
    render_loesung_markdown,
)
from tests.oracle import builders

#: Der Klassenbestand, gegen den geprueft wird. Zwei Kennungen genuegen: Die
#: Frage ist nicht, welche es gibt, sondern ob Unbekanntes verworfen wird.
BEKANNT = frozenset({"gleichungen-und-ungleichungen", "mengenlehre"})


def geprueft(**overrides: Any) -> Teilloesung:
    """Eine Modellausgabe durch die Pruefung — der Weg des Betriebs."""
    ausgabe = LoesungModelOutput.model_validate(builders.solver_output(**overrides))
    return pruefe_ausgabe(ausgabe, bekannte_klassen=BEKANNT).loesung


# --- Die Ausgabepruefung ---------------------------------------------------------


class TestAusgabepruefung:
    def test_eine_gueltige_ausgabe_kommt_durch(self) -> None:
        loesung = geprueft()

        assert loesung.final_answer_markdown == "$x = 2$"
        assert len(loesung.solution_steps) == 2

    def test_eine_loesung_ohne_schritt_wird_abgewiesen(self) -> None:
        """Ein Endergebnis ohne Weg ist nichts, was ein Tutor zeigen kann.

        `OracleOutputError` und nicht `HostError`: Der Providerzugang zaehlt ihn
        als Wiederholgrund, und genau das ist hier richtig — ein zweiter Lauf
        kann eine brauchbare Ausgabe liefern.
        """
        with pytest.raises(OracleOutputError, match="kein_loesungsschritt"):
            geprueft(steps=[])

    def test_unehrliche_verifikation_wird_abgelehnt(self) -> None:
        """`passed` ohne durchgefuehrte Methode ist die bequemste Form der Luege.

        Uebernommen aus `test_assembly.py`: Die Zusicherung ist dieselbe, nur
        prueft sie jetzt das Modell des neuen Moduls.
        """
        with pytest.raises(ValueError, match="tatsaechlich durchgefuehrte Methode"):
            geprueft(
                verification_block=builders.verification("not_applicable", "passed")
            )

    def test_not_applicable_verlangt_die_passende_methode(self) -> None:
        with pytest.raises(ValueError, match="not_applicable"):
            geprueft(verification_block=builders.verification("substitution", "not_applicable"))

    def test_eine_erfundene_klasse_wird_verworfen_und_vermerkt(self) -> None:
        ausgabe = LoesungModelOutput.model_validate(
            builders.solver_output(symbol_classes=["gibt-es-nicht", "mengenlehre"])
        )

        ergebnis = pruefe_ausgabe(ausgabe, bekannte_klassen=BEKANNT)

        assert ergebnis.loesung.symbol_classes == ["mengenlehre"]
        assert any("gibt-es-nicht" in zeile for zeile in ergebnis.notizen)

    def test_keine_klasse_ist_eine_gueltige_antwort(self) -> None:
        """Anders als bei Modul A ist die **Anzahl** hier keine Bedingung.

        A entscheidet die Palette; eine falsche Anzahl heisst dort, dass das
        Modell geraten hat. B **ergaenzt** nur — „der Loesungsweg braucht nichts,
        was die Aufgabe nicht schon nannte" ist eine richtige Aussage.
        """
        ergebnis = pruefe_ausgabe(
            LoesungModelOutput.model_validate(builders.solver_output(symbol_classes=[])),
            bekannte_klassen=BEKANNT,
        )

        assert ergebnis.loesung.symbol_classes == []
        assert ergebnis.notizen == ()

    def test_eine_doppelte_klasse_erscheint_einmal(self) -> None:
        loesung = geprueft(symbol_classes=["mengenlehre", "mengenlehre"])

        assert loesung.symbol_classes == ["mengenlehre"]

    def test_ein_zu_langes_kurzfeld_faellt_der_grenze_auf(self) -> None:
        """Die Laengengrenzen greifen **nach** dem Parsen (`limits.py`).

        Das Schema fuer Structured Outputs traegt keine Laengen; ein Modell, das
        einen 4000-Zeichen-Titel liefert, ist schemakonform und trotzdem
        unbrauchbar.
        """
        with pytest.raises(ValueError, match="title"):
            geprueft(
                steps=[
                    {
                        "title": "x" * (MAX_SHORT_TEXT + 1),
                        "derivationMarkdown": "…",
                        "justificationMarkdown": "…",
                    }
                ]
            )


# --- Das Schema ------------------------------------------------------------------


class TestSchema:
    def test_das_modell_kennt_keine_kennung_und_keine_dienstangabe(self) -> None:
        """Alles, was der Dienst besitzt, fehlt im Schema — es ist nicht sagbar."""
        felder = set(loesung_output_schema()["properties"])

        for verboten in (
            "contract",
            "subexerciseId",
            "exerciseId",
            "solutionId",
            "version",
            "provider",
            "model",
            "promptVersion",
        ):
            assert verboten not in felder, verboten

    def test_die_indexraeume_des_alten_moduls_sind_fort(self) -> None:
        """`ambiguityIndexes` und `dependsOnStepIndexes` zeigten ins Leere.

        Der erste verwies in eine Unsicherheitsliste, die es nicht mehr gibt
        (Redesign §3.1: ein Feld an der Teilaufgabe, und ist es gefuellt, wird
        gar nicht geloest). Der zweite baute einen Graphen ueber Schritten, die
        ohnehin in ihrer Reihenfolge gerendert werden.
        """
        schema = loesung_output_schema()
        schritt = schema["properties"]["solutionSteps"]["items"]["properties"]

        assert "ambiguityIndexes" not in schema["properties"]
        assert "dependsOnStepIndexes" not in schritt

    def test_das_schema_ist_geschlossen(self) -> None:
        schema = loesung_output_schema()

        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == set(schema["properties"])

    def test_ein_zusaetzliches_feld_wird_abgelehnt(self) -> None:
        with pytest.raises(ValueError, match="erfunden"):
            LoesungModelOutput.model_validate(
                {**builders.solver_output(), "erfunden": True}
            )


# --- Das Rendering ---------------------------------------------------------------


class TestLoesungsdokument:
    def test_es_traegt_alle_geforderten_abschnitte(self) -> None:
        text = render_loesung_markdown(geprueft())

        for abschnitt in (
            "## Final answer",
            "## Derivation",
            "## Verification",
            "## Alternative approaches",
            "## Common mistakes",
            "## Tutor briefing",
        ):
            assert abschnitt in text, abschnitt

    def test_die_schritte_stehen_in_ihrer_reihenfolge(self) -> None:
        text = render_loesung_markdown(geprueft())

        assert text.index("### Step 1") < text.index("### Step 2")

    def test_die_verifikation_wird_beim_namen_genannt(self) -> None:
        """Ein Tutor soll `inconclusive` von `passed` unterscheiden koennen."""
        text = render_loesung_markdown(
            geprueft(
                verification_block=builders.verification(
                    "numerical_check", "inconclusive", "Keine unabhaengige Probe moeglich."
                )
            )
        )

        assert "Method `numerical_check`, result `inconclusive`." in text

    def test_leere_abschnitte_entfallen(self) -> None:
        """Eine leere Ueberschrift waere ein Versprechen ohne Inhalt."""
        roh = builders.solver_output()
        roh["alternativeApproaches"] = []
        roh["commonMistakes"] = []
        roh["topics"] = []
        roh["prerequisites"] = []
        text = render_loesung_markdown(
            pruefe_ausgabe(
                LoesungModelOutput.model_validate(roh), bekannte_klassen=BEKANNT
            ).loesung
        )

        assert "## Alternative approaches" not in text
        assert "## Common mistakes" not in text
        assert "## Context" not in text
        # Was nicht leer sein darf, steht weiterhin da.
        assert "## Derivation" in text
        assert "## Verification" in text

    def test_das_tutorbriefing_nennt_auch_das_zurueckgehaltene(self) -> None:
        text = render_loesung_markdown(geprueft())

        assert "*Do not reveal immediately:*" in text
        assert "Das Ergebnis $x = 2$." in text

    def test_es_traegt_keine_kennung(self) -> None:
        """Der Tutor liest dieses Dokument, er adressiert damit nichts.

        Eine Kennung darin waere ein Feld, das nur der Vollstaendigkeit dient —
        und Vollstaendigkeit ist hier kein Wert, sondern Kontextverbrauch
        (Redesign §7).
        """
        text = render_loesung_markdown(geprueft())

        assert "sub_" not in text
        assert "sol_" not in text

    def test_dieselbe_struktur_ergibt_zeichengleiches_dokument(self) -> None:
        """Kein Zufall, keine Uhr, kein Zustand."""
        ergebnisse = {render_loesung_markdown(geprueft()) for _ in range(5)}

        assert len(ergebnisse) == 1

    def test_ein_geaendertes_feld_aendert_das_dokument(self) -> None:
        """Die Gegenprobe: Determinismus heisst nicht Blindheit."""
        assert render_loesung_markdown(geprueft()) != render_loesung_markdown(
            geprueft(final_answer="$x = 3$")
        )

    def test_das_dokument_bleibt_unter_der_grenze_der_toolantwort(self) -> None:
        """Die Grenze existiert und der Normalfall liegt weit darunter.

        Ohne die zweite Haelfte waere die erste eine Zahl ohne Aussage: Eine
        Grenze, die auch eine entgleiste Ausgabe nicht erreicht, ist keine.
        """
        text = render_loesung_markdown(geprueft())

        assert len(text) < MAX_LOESUNG_MARKDOWN
        assert MAX_LOESUNG_MARKDOWN < 100_000
