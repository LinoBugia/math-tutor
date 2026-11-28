"""Das reduzierte Ausgabeschema für Structured Outputs.

Zwei Fragen entscheidet diese Datei.

**Ist das Schema für einen Anbieter benutzbar?** Geschlossene Objekte, alle
Felder als Pflichtfelder, keine `$ref`. Ein Schema, das der Anbieter ablehnt,
legt die ganze Route lahm — und zwar erst im Betrieb.

**Kann das Modell etwas erfinden, das ihm nicht zusteht?** Kennungen,
Vertragsstrings, Provider, Promptversion und Statusangaben dürfen im Schema
schlicht nicht vorkommen.

Since modules B and C were removed one schema is left, module A's; the
statements about the form hold for it, and the special case of a field named
`title`, which only module B's schema carried, is held with a schema of its own
(`TestAFieldNamedTitle`).
"""

from __future__ import annotations

from typing import Any

import pytest

from app.oracle.aufgabe.modellausgabe import (
    AufgabenModelOutput,
    aufgaben_output_schema,
)
from app.oracle.model_output import ModelOutput, structured_output_schema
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


#: The output schemas of the modules that run. Every statement about the form
#: holds for each. Module A's only, since the cut of modules B and C took the
#: schemas of the solver and the follow-up question with them.
SCHEMATA = {
    "aufgabe": aufgaben_output_schema,
}


@pytest.fixture(params=sorted(SCHEMATA))
def schema(request: pytest.FixtureRequest) -> dict[str, Any]:
    return SCHEMATA[request.param]()


def test_the_schemas_of_this_file_are_not_empty() -> None:
    """A fixture over an empty `params` list would skip the form tests instead of
    failing them; the bound turns that into a red test."""
    assert len(SCHEMATA) == 1


class _ProbeStep(ModelOutput):
    title: str
    detail: str


class _ProbeOutput(ModelOutput):
    steps: list[_ProbeStep]


class TestAFieldNamedTitle:
    """`_normalisiere()` drops the schema keyword `title` but keeps a **field**
    called so. Module B's solution steps had one until the module was removed;
    the case in the code stays, so a schema of its own holds it."""

    def test_a_field_named_title_survives(self) -> None:
        step = structured_output_schema(_ProbeOutput)["properties"]["steps"]["items"]

        assert "title" in step["properties"]
        assert "title" in step["required"]

    def test_counter_probe_the_keyword_title_is_gone(self) -> None:
        schema = structured_output_schema(_ProbeOutput)
        step = schema["properties"]["steps"]["items"]

        assert "title" not in schema
        assert "title" not in step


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
        Feld: ein Feld `title` bleibt erhalten (`TestAFieldNamedTitle`).
        """
        for knoten in alle_knoten(schema):
            if "type" in knoten or "enum" in knoten or "anyOf" in knoten:
                assert "title" not in knoten or isinstance(knoten.get("title"), dict)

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
        namen = _alle_feldnamen(aufgaben_output_schema())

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
        namen = _alle_feldnamen(aufgaben_output_schema())

        for verboten in ("contract", "provider", "model", "promptVersion", "analysisStatus"):
            assert verboten not in namen

    def test_kein_modul_verweist_noch_ueber_indizes(self) -> None:
        """Bis Auftrag 29 stand hier das Gegenteil — fuer Modul B.

        Seine Ausgabe trug `ambiguityIndexes` und `dependsOnStepIndexes`, und
        `assembly.py` uebersetzte sie in Manifestkennungen zurueck. Beide
        Indexraeume sind mit ihren Strukturen entfallen: Die Unsicherheitsliste
        ist ein Feld an der Teilaufgabe geworden (Redesign §3.1), der
        Schrittgraph ist die Reihenfolge der Liste.

        **Seit Auftrag 30 galt der Satz fuer alle drei**; since the cut of modules
        B and C module A's schema is the one left, and it holds there.
        """
        namen = _alle_feldnamen(aufgaben_output_schema())

        assert "ambiguityIndexes" not in namen
        assert "dependsOnStepIndexes" not in namen
        assert "sourceRegionIds" not in namen

    def test_modul_a_vergibt_selbst_keine_kennung(self) -> None:
        """Die Kennungen von `exercises` und `subexercises` setzt der Dienst."""
        namen = _alle_feldnamen(aufgaben_output_schema())

        for verboten in ("exerciseId", "subexerciseId", "ordinal", "id"):
            assert verboten not in namen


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

class TestParsen:
    def test_gueltige_a_ausgabe_wird_angenommen(self) -> None:
        ausgabe = AufgabenModelOutput.model_validate(builders.aufgaben_output())

        assert ausgabe.subexercises[0].label == "1a"
        assert ausgabe.subexercises[0].ambiguity is None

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

def _alle_feldnamen(schema: dict[str, Any]) -> set[str]:
    namen: set[str] = set()
    for knoten in alle_knoten(schema):
        namen.update(knoten.get("properties", {}))
    return namen
