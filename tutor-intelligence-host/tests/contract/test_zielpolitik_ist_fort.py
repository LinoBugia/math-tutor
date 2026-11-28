"""Kriterium 3: Die Zielpolitik ist **weg** — maschinell geprüft.

Auftrag 28 §2 löscht eine vollständige Fachlogik. Das ist die Konstellation, in
der Zusicherungen still verschwinden: nicht weil jemand sie entfernt, sondern
weil ihr Gegenstand verschwindet und der Test danach über einer leeren Menge
grün ist. Zum sechsten Mal in diesem Projekt.

Diese Datei ist die Gegenmaßnahme. Sie prüft **positiv**, dass die Kennungen
nirgends im Hostcode mehr vorkommen — und sie tut das über `tests/baum.py`, also
über eine Menge mit **Untergrenze**: Eine Abwesenheitsprüfung über einer leeren
Dateiliste wäre genau der Fehler, gegen den sie steht.

## Die eine Ausnahme ist mit Auftrag 30 gefallen

Bis dahin durfte `CanvasImage` an zwei Stellen stehen: in `app/oracle/models.py`
und bei Modul C, das ein Bild anfordern durfte. Redesign §6 nimmt Modul C das
Bild — sein Kontext ist `solution_md` + `subexercise_md` + Frage, optional
Canvas-**Markdown**. Damit hatte das Modell keinen Leser mehr und ist entfallen.

Die Kennung steht deshalb ohne Ausnahme in `ALTER_PFAD_MODUL_C` — die
Ausnahmemenge dieser Datei ist leer, und eine Wache mit leerer Ausnahmeliste ist
die stärkste Form dieser Wache. Dass von den drei Fachmodulen **nur A** ein Bild
entgegennimmt, prüft `tests/contract/test_module_boundaries.py`.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from tests.baum import BAUM, python_dateien

#: Die Kennungen aus Auftrag 28 §2 — die gesamte Zielpolitik.
#:
#: Als Zeichenketten und nicht als Importe: Ein Import, der ins Leere zeigt,
#: waere ein `ImportError` und kein Testergebnis. Gesucht wird im **Text**,
#: damit auch ein Feldname, ein Docstring-Verweis oder ein Wire-Alias auffaellt.
ZIELPOLITIK = (
    "activeTarget",
    "active_target",
    "ActiveTargetStatus",
    "ActiveExerciseDecision",
    "activeExercise",
    "active_exercise",
    "needs_user_selection",
    "NEEDS_USER_SELECTION",
    "inferred_unique",
    "INFERRED_UNIQUE",
    "requires_combined_treatment",
    "requiresCombinedTreatment",
    "combined_treatment",
    "ExerciseSelection",
    "SolvableTarget",
    "decide_active_target",
    "redecide_active_target",
    "is_solve_authorized",
    "has_incomplete_targets",
    "solvable_targets",
    "UnknownSelectionError",
)

#: Der Eingabevertrag von Modul A — ebenfalls ersatzlos entfallen (§2).
EINGABEVERTRAG = (
    "OracleInput",
    "OracleScene",
    "SceneElement",
    "SceneElementKind",
    "SceneElementSource",
    "RecognitionStatus",
    "BoundingBox",
    "structured_scene",
    "canvasMarkdown",
    "ai-math-tutor-oracle-input@v1",
    "PromptLoader",
    "KNOWN_PROMPT_IDS",
    "LoadedPrompt",
    "zeitstaffel_fuer",
    "pruefe_zeitstaffel",
    "ExerciseModelOutput",
    "exercise_output_schema",
    "build_manifest",
    "AssembledManifest",
    "OracleInitialResult",
    "AnalysisStatus",
)

#: Der alte Pfad von Modul C — mit Auftrag 30 ersatzlos entfallen (§5).
#:
#: Dieselbe Bauform wie `ZIELPOLITIK` und `EINGABEVERTRAG` daueber, und aus
#: demselben Grund: Es ist die groesste Loeschung der Kette, und genau dabei
#: verschwinden Zusicherungen still. Gesucht wird im **Code**, nicht im Text —
#: ein Modulkopf, der den Wegfall erklaert, soll das duerfen.
ALTER_PFAD_MODUL_C = (
    # Das Sitzungsmodell (Redesign §9.1).
    "OracleSession",
    "TutorSession",
    "SessionService",
    "InMemorySessionRepository",
    "SessionRepository",
    "SessionNotFoundError",
    "SessionAlreadyExistsError",
    "PayloadStatus",
    "session_ttl_seconds",
    "SESSION_NOT_FOUND",
    # Das Payload-Repository und sein Inhalt.
    "OraclePayload",
    "OraclePayloadRepository",
    "InMemoryOraclePayloadRepository",
    "SolutionRecord",
    "TurnLimitReachedError",
    "snapshot_fingerprint",
    "OracleService",
    # Manifest, Montage und das Loesungsschema des alten Pfads.
    "ExerciseManifest",
    "ExerciseManifestItem",
    "SubtaskManifestItem",
    "AmbiguityScope",
    "DocumentType",
    "ManifestItemStatus",
    "SolveTarget",
    "build_reconsult_response",
    "relevant_ambiguities",
    "render_exercise_markdown",
    "ActiveExerciseResult",
    "SolutionStep",
    "TutorBriefing",
    "CommonMistake",
    "AlternativeApproach",
    # Der alte Reconsult-Vertrag samt Bild und Lernkontext.
    "OracleReconsultRequest",
    "OracleReconsultResponse",
    "ReconsultVerdict",
    "ReconsultReason",
    "ReconsultContextStatus",
    "CanvasImage",
    "CanvasMediaType",
    "LearnerContext",
    "build_reconsult_blocks",
    "MAX_RECONSULT_TURNS",
    "MAX_CANVAS_IMAGE_BYTES",
    "ai-math-tutor-oracle-reconsult-request@v1",
    "ai-math-tutor-oracle-reconsult-response@v1",
)


#: Die neun Dateien, die Auftrag 30 §5 abgeraeumt hat.
#:
#: Als Konstante mit Schranke und nicht als Literal in der Parametrisierung
#: (Auftrag 30a §9, Host-Review 30 B-8): Ein gestrichener Pfad waere sonst eine
#: Ruecknahme der Loeschung, die kein Test meldet — an genau der Menge, die die
#: groesste Loeschung dieser Kette absichert.
GELOESCHTE_DATEIEN = (
    "app/oracle/service.py",
    "app/oracle/repository.py",
    "app/oracle/manifest.py",
    "app/oracle/assembly.py",
    "app/oracle/solution.py",
    "app/oracle/reconsult.py",
    "app/storage/memory.py",
    "app/storage/ports.py",
    "app/contracts/session.py",
)


def hostdateien() -> list[pathlib.Path]:
    """`app/` und `tools/`, ueber die Untergrenze aus `tests/baum.py`."""
    return python_dateien("app", "tools")


def _bezeichner(datei: pathlib.Path) -> set[str]:
    """Alle Bezeichner **im Code** einer Datei — ohne Kommentare und Docstrings.

    Der Unterschied ist der ganze Punkt dieser Datei. Eine Textsuche faende auch
    den Satz „`build_manifest()` ist entfallen" und koennte nicht unterscheiden,
    ob eine Kennung **benutzt** wird oder ob ein Modulkopf ihren Wegfall
    **erklaert** — und beides muss unterscheidbar sein: Das eine ist ein Rest,
    das andere ist die Begruendung, die der Bericht verlangt.

    Gelesen werden deshalb Namen, Attribute, Aliase, Parameter, Definitionen,
    Schluesselwortargumente und Zeichenketten, die **keine** Docstrings sind —
    dieselbe Technik wie in `test_kein_transkript_ueber_http.py`.
    """
    baum = ast.parse(datei.read_text(encoding="utf-8"), filename=str(datei))
    docstrings = {
        id(knoten.body[0].value)
        for knoten in ast.walk(baum)
        if isinstance(knoten, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and knoten.body
        and isinstance(knoten.body[0], ast.Expr)
        and isinstance(knoten.body[0].value, ast.Constant)
        and isinstance(knoten.body[0].value.value, str)
    }
    namen: set[str] = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Name):
            namen.add(knoten.id)
        elif isinstance(knoten, ast.Attribute):
            namen.add(knoten.attr)
        elif isinstance(knoten, ast.alias):
            namen.add(knoten.asname or knoten.name.rsplit(".", 1)[-1])
        elif isinstance(knoten, ast.arg) or (isinstance(knoten, ast.keyword) and knoten.arg):
            namen.add(knoten.arg)
        elif isinstance(knoten, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            namen.add(knoten.name)
        elif (
            isinstance(knoten, ast.Constant)
            and isinstance(knoten.value, str)
            and id(knoten) not in docstrings
        ):
            namen.add(knoten.value)
    return namen


def fundstellen(kennung: str) -> set[str]:
    """Die Dateien, in deren **Code** die Kennung vorkommt."""
    return {
        str(datei.relative_to(BAUM))
        for datei in hostdateien()
        if kennung in _bezeichner(datei)
    }


class TestDieGrundmengeTraegt:
    """Ohne diese Zeilen waere jede Pruefung unten stumm.

    **Zwei Mengen, nicht eine.** Bis Auftrag 28a stand hier nur die Untergrenze
    der *Dateimenge*; die *Kennungsmengen* darunter trugen keine. Beide geleert
    verschwanden 42 Zusicherungen lautlos, ohne ein einziges `FAILED` — in genau
    der Datei, die gegen diesen Fehler geschrieben wurde (Host-Review 28, W-1).
    Die Zahlen stehen als Gleichheit und nicht als Untergrenze: Eine Kennung, die
    entfaellt, ist eine Entscheidung und keine Nebenwirkung.
    """

    def test_es_gibt_ueberhaupt_hostdateien(self) -> None:
        assert len(hostdateien()) >= 60

    def test_die_zielpolitik_hat_genau_ihre_einundzwanzig_kennungen(self) -> None:
        assert len(ZIELPOLITIK) == 21

    def test_der_eingabevertrag_hat_genau_seine_einundzwanzig_kennungen(self) -> None:
        assert len(EINGABEVERTRAG) == 21

    def test_der_alte_pfad_von_modul_c_hat_genau_seine_fuenfundvierzig_kennungen(self) -> None:
        """Als Gleichheit: Eine Kennung, die entfaellt, ist eine Entscheidung."""
        assert len(ALTER_PFAD_MODUL_C) == 45

    def test_es_sind_genau_neun_geloeschte_dateien(self) -> None:
        """Dieselbe Regel eine Ebene hoeher: Die Dateimenge traegt ihre Zahl."""
        assert len(GELOESCHTE_DATEIEN) == 9

    def test_die_suche_findet_etwas_das_es_gibt(self) -> None:
        """Die Gegenprobe zur Suchfunktion selbst.

        Ohne sie bewiese „nichts gefunden" nur, dass die Suche nicht sucht.

        Two names that stay: module A and, since the cut of modules B and C took
        module C's `RueckfrageModul` that stood here, the write path of the
        oracle sub-agent.
        """
        assert fundstellen("AufgabenModul"), "Die Suche findet nicht einmal Modul A."
        assert fundstellen("AgentSaves"), "Die Suche findet nicht einmal den Schreibweg."


class TestDieZielpolitikIstFort:
    @pytest.mark.parametrize("kennung", ZIELPOLITIK)
    def test_die_kennung_kommt_im_hostcode_nicht_mehr_vor(self, kennung: str) -> None:
        gefunden = fundstellen(kennung)

        assert gefunden == set(), f"{kennung} steht noch in {gefunden}"

    def test_die_datei_targeting_py_gibt_es_nicht_mehr(self) -> None:
        assert not (BAUM / "app" / "oracle" / "targeting.py").exists()

    def test_das_alte_modul_a_paket_gibt_es_nicht_mehr(self) -> None:
        assert not (BAUM / "app" / "oracle" / "exercise").exists()


class TestDerEingabevertragIstFort:
    @pytest.mark.parametrize("kennung", EINGABEVERTRAG)
    def test_die_kennung_kommt_im_hostcode_nicht_mehr_vor(self, kennung: str) -> None:
        gefunden = fundstellen(kennung)

        assert gefunden == set(), f"{kennung} steht noch in {gefunden}"


class TestDerAltePfadVonModulCIstFort:
    """**Die groesste Loeschung der Kette** (Auftrag 30 §5).

    Sitzungsmodell, Payload-Repository, Manifest, Montage, Loesungsschema des
    alten Pfads, Reconsult-Vertrag, Canvasbild, Lernkontext. Alles davon war
    seit Auftrag 28 **ohne Eingang** — gebaut, geprueft und praktisch
    unerreichbar. Genau diese Lage ist die gefaehrliche: Ein Rest, den niemand
    mehr aufruft, faellt auch niemandem mehr auf.
    """

    @pytest.mark.parametrize("kennung", ALTER_PFAD_MODUL_C)
    def test_die_kennung_kommt_im_hostcode_nicht_mehr_vor(self, kennung: str) -> None:
        gefunden = fundstellen(kennung)

        assert gefunden == set(), f"{kennung} steht noch in {gefunden}"

    @pytest.mark.parametrize("pfad", GELOESCHTE_DATEIEN)
    def test_die_datei_gibt_es_nicht_mehr(self, pfad: str) -> None:
        assert not (BAUM / pfad).exists(), f"{pfad} ist zurueckgekehrt"
