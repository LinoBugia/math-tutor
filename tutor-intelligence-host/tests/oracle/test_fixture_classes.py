"""**Every class a fixture names is a class of the catalog** (order 49 §1).

> `subexercises.symbol_classes` aller vorhandenen Aufgaben werden über
> `migration-klassen.json` auf die neuen Klassen umgeschrieben […] jede Zeile,
> die sich nicht eindeutig umschreiben lässt, ist ein **Befund** und wird nicht
> geraten.
>
> — order 49 §1, quoted, not translated

The stored rows are moved by the import. The class lists **written into this
tree** are not rows: the model answers of the Oracle fixtures
(`tests/oracle/fixtures.py`, `tests/oracle/builders.py`) and the replay answers
of the single-run tool (`tools/oracle_dev/fixtures/antworten-01/`). They were
written with the first vocabulary, and order 49 moved them by hand.

A fixture that names a class the catalog does not have fails **nothing** by
itself: modules A, B and C drop an unknown class and note it (order 28 §5.1) —
the fixture keeps passing with a shorter list, and what it was written to show
about the class block is no longer shown. This file is what notices: every
class id found is held against the delivery, and the one invented id of the
tree is the one a fixture **declares** invented.
"""

from __future__ import annotations

import json
from typing import Any

from tests.baum import BAUM, files_below
from tests.catalog_support import facts
from tests.oracle import builders
from tests.oracle.fixtures import AUFGABEN_FIXTURES, RECONSULT_FIXTURES, SOLVER_FIXTURES

#: The replay answers of `python -m tools.oracle_dev` — one per module call.
REPLAY_ANSWERS = BAUM / "tools" / "oracle_dev" / "fixtures" / "antworten-01"

#: The member a model answer carries its classes in.
CLASS_MEMBER = "symbolClasses"


def named_classes(value: Any) -> list[str]:
    """Every class id under a `symbolClasses` member, at any depth."""
    if isinstance(value, dict):
        found = [str(name) for name in value.get(CLASS_MEMBER) or []]
        return found + [name for member in value.values() for name in named_classes(member)]
    if isinstance(value, list):
        return [name for member in value for name in named_classes(member)]
    return []


def fixture_answers() -> dict[str, Any]:
    """Every model answer the Oracle fixtures are written with, by where it stands."""
    answers: dict[str, Any] = {
        "builders.modell_teilaufgabe": builders.modell_teilaufgabe("1", "x"),
        "builders.aufgaben_output": builders.aufgaben_output(),
        "builders.solution": builders.solution(),
        "builders.solver_output": builders.solver_output(),
        "builders.rueckfrage_output": builders.rueckfrage_output(),
    }
    for task in AUFGABEN_FIXTURES:
        answers[f"fixtures.{task.name}"] = task.ausgabe
    for solve in SOLVER_FIXTURES:
        answers[f"fixtures.{solve.name}"] = solve.loesung
    for reconsult in RECONSULT_FIXTURES:
        answers[f"fixtures.{reconsult.name}"] = [reconsult.ausgabe, reconsult.initial.loesung]
    return answers


def declared_invented() -> set[str]:
    """The ids a fixture names **because** the catalog does not have them."""
    return {name for task in AUFGABEN_FIXTURES for name in task.erwartung.verworfene_klassen}


class TestTheFixturesNameClassesOfTheCatalog:
    def test_the_oracle_fixtures(self) -> None:
        namable = facts().namable
        invented = declared_invented()
        named = {where: named_classes(answer) for where, answer in fixture_answers().items()}

        assert len(AUFGABEN_FIXTURES) >= 3 and len(SOLVER_FIXTURES) >= 3
        assert len(RECONSULT_FIXTURES) >= 3
        assert sum(len(found) for found in named.values()) >= 20, "a search over nothing"
        assert {
            where: sorted(set(found) - namable - invented)
            for where, found in named.items()
            if set(found) - namable - invented
        } == {}

    def test_the_one_invented_class_is_not_in_the_catalog(self) -> None:
        """Counter-probe: the fixture that shows a class being dropped does name
        one the catalog does not have — or it would show nothing.
        """
        invented = declared_invented()

        assert invented
        assert not invented & set(facts().class_ids)

    def test_the_replay_answers_of_the_single_run_tool(self) -> None:
        namable = facts().namable
        named = {
            path.name: named_classes(json.loads(path.read_text(encoding="utf-8")))
            for path in files_below(REPLAY_ANSWERS, at_least=4)
        }

        assert sum(len(found) for found in named.values()) >= 6, "a search over nothing"
        assert {
            name: sorted(set(found) - namable)
            for name, found in named.items()
            if set(found) - namable
        } == {}

    def test_a_class_of_the_first_vocabulary_would_be_found(self) -> None:
        """Counter-probe to both searches: an id the delivery retired is seen,
        wherever it stands in an answer.
        """
        retired = facts().retired_classes
        assert retired
        answer = {"solution": {"steps": [{CLASS_MEMBER: [retired[0]]}]}, CLASS_MEMBER: None}

        assert named_classes(answer) == [retired[0]]
        assert retired[0] not in facts().namable
