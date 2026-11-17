"""Das reduzierte Ausgabeschema für Structured Outputs.

Zwei Fragen entscheidet diese Datei.

**Ist das Schema für einen Anbieter benutzbar?** Geschlossene Objekte, alle
Felder als Pflichtfelder, keine `$ref`. Ein Schema, das der Anbieter ablehnt,
legt die ganze Route lahm — und zwar erst im Betrieb.

**Kann das Modell etwas erfinden, das ihm nicht zusteht?** Kennungen,
Vertragsstrings, Provider, Promptversion und Statusangaben dürfen im Schema
schlicht nicht vorkommen.

Seit Auftrag 21 sind es drei Schemata statt zwei. Die Formaussagen gelten für
alle drei; zusätzlich prüft `TestModulgrenzeImSchema`, dass die Modulgrenze
zwischen A und B im Schema selbst steht.

Seit Auftrag 30 liegt das dritte Schema bei Modul C
(`app/oracle/rueckfrage/modellausgabe.py`) und trägt zwei Felder:
`responseMarkdown` und ein optionales `revisedSolution`. Das zweite ist
**dieselbe Struktur, die Modul B liefert** — deshalb steht in
`TestModulgrenzeImSchema` jetzt auch, was daraus folgt und was nicht.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.oracle.aufgabe.modellausgabe import (
    AufgabenModelOutput,
    aufgaben_output_schema,
)
from app.oracle.rueckfrage import ReconsultModelOutput, reconsult_output_schema
from app.oracle.solver import LoesungModelOutput, loesung_output_schema
from tests.oracle import builders


def alle_knoten(knoten: Any) -> list[dict[str, Any]]:
    """Sammelt jeden **Schemaknoten** — und nur die.

    Die `properties`-Abbildung ist selbst kein Schema: Ihre Schlüssel sind
    Feldnamen. Sie mitzuzählen führte zu Aussagen wie „kein Knoten darf `title`
    heißen" — was ein legitimes Feld namens `title` verböte.
    """
    gefunden: list[dict[str, Any]] = []
    if isinstance(knoten, dict):
        gefunden.append(knoten)
        for schluessel, wert in knoten.items():
            if schluessel == "properties" and isinstance(wert, dict):
                for feldschema in wert.values():
                    gefunden.extend(alle_knoten(feldschema))
            else:
                gefunden.extend(alle_knoten(wert))
    elif isinstance(knoten, list):
        for eintrag in knoten:
            gefunden.extend(alle_knoten(eintrag))
    return gefunden


#: Die drei Schemata der drei Module. Jede Formaussage gilt fuer alle drei.
SCHEMATA = {
    "aufgabe": aufgaben_output_schema,
    "solver": loesung_output_schema,
    "reconsult": reconsult_output_schema,
}


@pytest.fixture(params=sorted(SCHEMATA))
def schema(request: pytest.FixtureRequest) -> dict[str, Any]:
    return SCHEMATA[request.param]()


class TestSchemaform:
    def test_wurzel_ist_ein_geschlossenes_objekt(self, schema: dict[str, Any]) -> None:
        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False

    def test_keine_referenzen_bleiben_uebrig(self, schema: dict[str, Any]) -> None:
        """`$ref`/`$defs` sind eingesetzt — der unterstuetzte Umfang ist anbieterabhaengig."""
        assert "$defs" not in schema
        for knoten in alle_knoten(schema):
            assert "$ref" not in knoten

    def test_jedes_objekt_ist_geschlossen(self, schema: dict[str, Any]) -> None:
        for knoten in alle_knoten(schema):
            if knoten.get("type") == "object" and "properties" in knoten:
                assert knoten["additionalProperties"] is False

    def test_jedes_feld_ist_pflicht(self, schema: dict[str, Any]) -> None:
        """Semantische Abwesenheit steht als `null`, nicht als fehlendes Feld."""
        for knoten in alle_knoten(schema):
            if knoten.get("type") == "object" and "properties" in knoten:
                assert set(knoten["required"]) == set(knoten["properties"])

    def test_schematitel_werden_entfernt(self, schema: dict[str, Any]) -> None:
        """Reines Gewicht im Prompt — die Feldnamen tragen die Bedeutung.

        Gemeint ist das Schemaschlüsselwort `title`, nicht ein gleichnamiges
        Feld: `ModelSolutionStep.title` bleibt selbstverständlich erhalten.
        """
        for knoten in alle_knoten(schema):
            if "type" in knoten or "enum" in knoten or "anyOf" in knoten:
                assert "title" not in knoten or isinstance(knoten.get("title"), dict)

    def test_ein_feld_namens_title_ueberlebt(self) -> None:
        """Regression: Der Titelfilter hat dieses Feld einmal geloescht.

        Es sitzt seit dem Split von Auftrag 21 im Schema von Modul B, nicht mehr
        unter `activeExerciseResult` im Schema der Initialanalyse.
        """
        schritt = loesung_output_schema()["properties"]["solutionSteps"]["items"]

        assert "title" in schritt["properties"]
        assert "title" in schritt["required"]

    def test_keine_mengengrenzen_im_schema(self, schema: dict[str, Any]) -> None:
        """Grenzen erzwingen die oeffentlichen Modelle — nicht das Anbieterschema."""
        for knoten in alle_knoten(schema):
            assert "maxItems" not in knoten
            assert "maxLength" not in knoten

    def test_feldnamen_sind_camelcase(self, schema: dict[str, Any]) -> None:
        for knoten in alle_knoten(schema):
            for name in knoten.get("properties", {}):
                assert "_" not in name


class TestDienstmetadatenFehlen:
    def test_das_modell_kennt_keine_kennungen(self) -> None:
        namen = _alle_feldnamen(aufgaben_output_schema()) | _alle_feldnamen(
            loesung_output_schema()
        )

        for verboten in (
            "exerciseId",
            "subtaskId",
            "ambiguityId",
            "stepId",
            "oracleSessionId",
            "tutorSessionId",
        ):
            assert verboten not in namen

    def test_das_modell_kennt_keine_dienstmetadaten(self) -> None:
        namen = _alle_feldnamen(aufgaben_output_schema()) | _alle_feldnamen(
            loesung_output_schema()
        )

        for verboten in ("contract", "provider", "model", "promptVersion", "analysisStatus"):
            assert verboten not in namen

    def test_reconsultschema_kennt_keine_kennung_und_keine_fassungsnummer(self) -> None:
        """**Die Fassungsnummer ist neu in dieser Liste** (Auftrag 30).

        Modul C schreibt seit diesem Auftrag eine neue `solutions`-Zeile. Welche
        `version` sie bekommt, entscheidet `Inhalte.schreibe_loesung()` in einer
        Transaktion mit `sol_counter` — und genau daran haengt die Zusicherung,
        dass zwei gleichzeitige Schreiber sich nicht ueberschreiben. Ein Modell,
        das eine Nummer vorschlagen duerfte, waere der erste Schritt zurueck zu
        einer selbst gerechneten Fassungsnummer.
        """
        namen = _alle_feldnamen(reconsult_output_schema())

        for verboten in (
            "turnId",
            "oracleSessionId",
            "subexerciseId",
            "solutionId",
            "version",
            "solCounter",
            "origin",
            "promptVersion",
            "contract",
        ):
            assert verboten not in namen

    def test_kein_modul_verweist_noch_ueber_indizes(self) -> None:
        """Bis Auftrag 29 stand hier das Gegenteil — fuer Modul B.

        Seine Ausgabe trug `ambiguityIndexes` und `dependsOnStepIndexes`, und
        `assembly.py` uebersetzte sie in Manifestkennungen zurueck. Beide
        Indexraeume sind mit ihren Strukturen entfallen: Die Unsicherheitsliste
        ist ein Feld an der Teilaufgabe geworden (Redesign §3.1), der
        Schrittgraph ist die Reihenfolge der Liste.

        **Seit Auftrag 30 gilt der Satz fuer alle drei.** Modul C hatte als
        letztes noch Indizes (`sourceRegionIds` in seine Ambiguitaetsliste); mit
        seinem neuen Ausgabevertrag sind sie fort — es gibt kein Manifest mehr,
        in das sie zeigen koennten.
        """
        namen = (
            _alle_feldnamen(loesung_output_schema())
            | _alle_feldnamen(aufgaben_output_schema())
            | _alle_feldnamen(reconsult_output_schema())
        )

        assert "ambiguityIndexes" not in namen
        assert "dependsOnStepIndexes" not in namen
        assert "sourceRegionIds" not in namen

    def test_modul_a_vergibt_selbst_keine_kennung(self) -> None:
        """Die Kennungen von `exercises` und `subexercises` setzt der Dienst."""
        namen = _alle_feldnamen(aufgaben_output_schema())

        for verboten in ("exerciseId", "subexerciseId", "ordinal", "id"):
            assert verboten not in namen


class TestEnums:
    def test_enums_sind_als_zeichenketten_beschrieben(self) -> None:
        schema = loesung_output_schema()

        ergebnis = schema["properties"]["verification"]["properties"]["result"]
        assert ergebnis["type"] == "string"
        assert set(ergebnis["enum"]) == {"passed", "inconclusive", "not_applicable"}

    def test_die_revision_von_modul_c_traegt_dieselben_enums(self) -> None:
        """Eine Revision ist eine Loesung — also mit derselben Verifikation.

        Bis Auftrag 30 stand hier `test_verdictenum_ist_vollstaendig` und
        prüfte die fuenf Werte von `ReconsultVerdict`. Es gibt kein `verdict`
        mehr: Der Ausgabevertrag von Modul C ist `response` plus optional die
        neue Loesung (Redesign §6). Was an seine Stelle tritt, ist die Frage, ob
        eine **Revision** dieselben Zusagen traegt wie das, was sie ersetzt — und
        das tut sie, weil es dieselbe Struktur ist.
        """
        revision = reconsult_output_schema()["properties"]["revisedSolution"]
        varianten = [
            eintrag
            for eintrag in revision["anyOf"]
            if eintrag.get("type") == "object"
        ]
        assert len(varianten) == 1, revision

        ergebnis = varianten[0]["properties"]["verification"]["properties"]["result"]
        assert set(ergebnis["enum"]) == {"passed", "inconclusive", "not_applicable"}


class TestModulgrenzeImSchema:
    """Der Split ist im Schema ablesbar — das ist seine schaerfste Form."""

    def test_modul_a_hat_kein_loesungsfeld(self) -> None:
        namen = _alle_feldnamen(aufgaben_output_schema())

        for verboten in (
            "activeExerciseResult",
            "finalAnswerMarkdown",
            "solutionSteps",
            "tutorBriefing",
            "verification",
        ):
            assert verboten not in namen

    def test_modul_a_hat_kein_feld_der_zielpolitik(self) -> None:
        """Redesign §4.1: Es gibt kein aktives Ziel und keine Auswahl mehr."""
        namen = _alle_feldnamen(aufgaben_output_schema())

        for verboten in (
            "activeExercise",
            "requiresCombinedTreatment",
            "documentType",
            "readingOrder",
        ):
            assert verboten not in namen

    def test_modul_b_hat_kein_aufgabenfeld(self) -> None:
        namen = _alle_feldnamen(loesung_output_schema())

        for verboten in ("exercises", "subexercises", "documentType", "statementMarkdown"):
            assert verboten not in namen


class TestParsen:
    def test_gueltige_a_ausgabe_wird_angenommen(self) -> None:
        ausgabe = AufgabenModelOutput.model_validate(builders.aufgaben_output())

        assert ausgabe.subexercises[0].label == "1a"
        assert ausgabe.subexercises[0].ambiguity is None

    def test_gueltige_b_ausgabe_wird_angenommen(self) -> None:
        ausgabe = LoesungModelOutput.model_validate(builders.solver_output())

        assert ausgabe.final_answer_markdown == "$x = 2$"
        assert ausgabe.verification.result.value == "passed"

    def test_zusaetzliches_feld_wird_abgelehnt(self) -> None:
        """Ein erfundenes Feld heisst: Das Schema wurde nicht eingehalten."""
        roh = builders.aufgaben_output()
        roh["confidence"] = 0.91

        with pytest.raises(ValueError, match="confidence"):
            AufgabenModelOutput.model_validate(roh)

    def test_fehlendes_pflichtfeld_wird_abgelehnt(self) -> None:
        roh = builders.aufgaben_output()
        del roh["subexercises"][0]["ambiguity"]

        with pytest.raises(ValueError, match="ambiguity"):
            AufgabenModelOutput.model_validate(roh)

    def test_c_ausgabe_ohne_aenderung_wird_angenommen(self) -> None:
        ausgabe = ReconsultModelOutput.model_validate(builders.rueckfrage_output())

        assert ausgabe.response_markdown
        assert ausgabe.revised_solution is None

    def test_c_ausgabe_mit_revision_wird_angenommen(self) -> None:
        """Die Revision ist eine vollstaendige Loesung, kein Unterschied."""
        ausgabe = ReconsultModelOutput.model_validate(
            builders.rueckfrage_output(revised_solution=builders.solution())
        )

        assert ausgabe.revised_solution is not None
        assert ausgabe.revised_solution.final_answer_markdown == "$x = 2$"


def _alle_feldnamen(schema: dict[str, Any]) -> set[str]:
    namen: set[str] = set()
    for knoten in alle_knoten(schema):
        namen.update(knoten.get("properties", {}))
    return namen
