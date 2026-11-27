"""`runs.request_id` and `runs.exercise_id` in storage and in the operator tool (task 38).

`tests/integration/test_run_traceability.py` walks every way a row comes into
being. This file pins what those ways rely on, one layer down:

* **Migration step 5 is additive** (criterion 1): a database at step 4 keeps
  every row and every value, the new columns start empty, nothing is
  backfilled — and `exercise_id` has no foreign key (criterion 4).
* **The writer** takes `exercise_id` from the subexercise in the same statement,
  and links an A run to its sheet only where no sheet is named yet.
* **`python -m tools.datenbank transkripte`** shows both values and goes from a
  request id to its runs (criterion 6), and refuses a database that has not been
  migrated with the command that fixes it.
"""

from __future__ import annotations

import logging
import pathlib
from typing import Any

import pytest

from app.core.ids import Clock, IdFactory
from app.storage.datenbank import Datenbank, verbinde
from app.storage.migrationen import (
    SCHEMA_VERSION,
    SCHRITT_1,
    SCHRITT_2,
    SCHRITT_3,
    SCHRITT_4,
    SCHRITT_5,
    DatenbankVersionError,
    lies_version,
    migriere,
    pruefe_version,
)
from app.storage.transkript import Laufprotokoll, Transkripte, oeffne_schreiber
from tests.oracle import builders
from tests.storage.test_datenbank_werkzeug import Ausgabe, rufe
from tools.datenbank.__main__ import EXIT_BEDIENFEHLER, NO_VALUE, main

#: The steps before this task — a database as it stood on the day before 38.
BEFORE_STEP_5 = (SCHRITT_1, SCHRITT_2, SCHRITT_3, SCHRITT_4)

#: Two rows in the column set of step 4, written by hand: the writer of this code
#: already names the new columns and could not write into such a table.
STEP_4_ROWS = (
    (
        "run_old_a", "a", None, None, "oracle-aufgabe-v1", 1, "a" * 64, "m",
        '["[BILD] mediaType=image/png"]', '{"subexercises": []}', 1,
        '{"input_tokens": 5000, "output_tokens": 300}', 12.5, None,
        "2026-09-10T10:00:00+00:00", '["klassenblock: angefragt=en geliefert=en"]',
        "lino-cli",
    ),
    (
        "run_old_b", "b", "sub_1", None, "oracle-loesung-v1", 1, "b" * 64, "m",
        '["Loese $x + 1 = 3$."]', None, 0, None, 3.0, "schema_invalid",
        "2026-09-10T10:05:00+00:00", None, "lino-cli",
    ),
)

STEP_4_COLUMNS = (
    "id, module, subexercise_id, solution_id, prompt_id, prompt_version, prompt_hash, "
    "model_id, request_blocks, raw_response, parsed_ok, usage, duration_ms, error, "
    "created_at, notes, user_id"
)


def all_rows(datenbank: Datenbank, table: str) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in datenbank.abfragen(f"SELECT * FROM {table} ORDER BY id")  # noqa: S608
    ]


@pytest.fixture
def at_step_4(leere_datenbank: Datenbank) -> Datenbank:
    """A database as the code before task 38 left it — with content in every table."""
    migriere(leere_datenbank, migrationen=BEFORE_STEP_5)
    builders.lege_teilaufgabe_an(leere_datenbank, teilaufgabe_id="sub_1", aufgabe_id="ex_1")
    builders.lege_loesung_an(leere_datenbank, teilaufgabe_id="sub_1")
    assert len(STEP_4_ROWS) == 2
    for row in STEP_4_ROWS:
        leere_datenbank.ausfuehren(
            f"INSERT INTO runs ({STEP_4_COLUMNS}) VALUES ({', '.join('?' * len(row))})",  # noqa: S608
            row,
        )
    return leere_datenbank


class TestStep5IsAdditive:
    def test_a_database_at_step_4_keeps_every_row_and_value(self, at_step_4: Datenbank) -> None:
        before = {
            table: all_rows(at_step_4, table)
            for table in ("exercises", "subexercises", "solutions", "runs")
        }
        assert len(before["runs"]) == 2

        ran = migriere(at_step_4)

        # Step 5 and everything after it (order 45 added step 6, a new table):
        # what this test is about is that the rows of step 4 survive **all** of
        # it, and that step 5 is the first one that runs.
        assert [step.version for step in ran] == list(
            range(SCHRITT_5.version, SCHEMA_VERSION + 1)
        )
        assert pruefe_version(at_step_4) == SCHEMA_VERSION
        after = {
            table: all_rows(at_step_4, table)
            for table in ("exercises", "subexercises", "solutions", "runs")
        }
        # Order 46 added step 7: `solutions` is rebuilt, and `exercises` and
        # `subexercises` gain a column each. The values of step 4 survive that
        # too; the new columns read their default. Order 54 added step 8:
        # `exercises.origin`, which every sheet of step 4 reads as `upload`.
        # Order 49 added step 10: a subexercise that was there before it names
        # symbol classes of the first vocabulary, and the step says so (`1`).
        # Order W1-02 added step 12: `solutions` is rebuilt again and gains the
        # sub-conversation of an agent save — `NULL` for every row of step 4.
        added = {
            "exercises": {"curated": 0, "origin": "upload"},
            "subexercises": {"symbol_classes_locked": 0, "symbol_class_vocabulary": 1},
            "solutions": {"sub_conversation_id": None},
        }
        for table in ("exercises", "subexercises", "solutions"):
            new_columns = added.get(table, {})
            assert [
                {key: value for key, value in row.items() if key not in new_columns}
                for row in after[table]
            ] == before[table]
            assert all(
                {key: row[key] for key in new_columns} == new_columns for row in after[table]
            )
        # Every old value unchanged, both new columns empty — for the B row as
        # well, although its exercise could be derived: no backfill, because the
        # step rewrites no data.
        assert [
            {key: value for key, value in row.items() if key not in {"request_id", "exercise_id"}}
            for row in after["runs"]
        ] == before["runs"]
        assert [(row["request_id"], row["exercise_id"]) for row in after["runs"]] == [
            (None, None),
            (None, None),
        ]

    def test_a_database_at_step_4_is_refused_until_it_is_migrated(
        self, at_step_4: Datenbank
    ) -> None:
        with pytest.raises(DatenbankVersionError) as refusal:
            pruefe_version(at_step_4)

        assert "Fehlende Schritte: 5" in str(refusal.value)
        assert "python -m tools.datenbank migrieren" in str(refusal.value)
        assert lies_version(at_step_4.verbindung) == 4

    def test_exercise_id_has_no_foreign_key(self, datenbank: Datenbank) -> None:
        """A foreign key with `ON DELETE SET NULL` would erase the anchor it exists as."""
        referencing = {
            str(row["from"]) for row in datenbank.abfragen("PRAGMA foreign_key_list(runs)")
        }

        assert referencing == {"subexercise_id", "solution_id"}

    def test_the_step_touches_runs_and_nothing_else(self) -> None:
        words = {
            word.split("(")[0]
            for statement in SCHRITT_5.anweisungen
            for word in statement.split()
        }

        assert len(SCHRITT_5.anweisungen) == 4
        assert "runs" in words
        assert not words & {"exercises", "subexercises", "solutions", "prompts", "config"}
        assert not any("DROP" in statement for statement in SCHRITT_5.anweisungen)


# --- The writer -----------------------------------------------------------------------


@pytest.fixture
def writer(datenbank: Datenbank, kennungen: IdFactory, uhr: Clock) -> Any:
    builders.lege_teilaufgabe_an(datenbank, teilaufgabe_id="sub_1", aufgabe_id="ex_1")
    return oeffne_schreiber(datenbank, ids=kennungen, clock=uhr)


def protocol(module: str, **values: Any) -> Laufprotokoll:
    return Laufprotokoll(modul=module, model_id="m", prompt_hash="h", **values)


class TestTheWriterSetsBothAnchors:
    def test_a_b_or_c_row_takes_its_sheet_from_the_subexercise(
        self, writer: Any, datenbank: Datenbank
    ) -> None:
        run_id = writer.schreibe(protocol("b", subexercise_id="sub_1", request_id="trace-x"))

        row = Transkripte(datenbank).eine(run_id)
        assert row is not None
        assert (row.request_id, row.subexercise_id, row.exercise_id) == ("trace-x", "sub_1", "ex_1")

    def test_an_a_row_names_no_sheet_until_it_is_linked(
        self, writer: Any, datenbank: Datenbank
    ) -> None:
        first = writer.schreibe(protocol("a"))
        second = writer.schreibe(protocol("a"))
        assert Transkripte(datenbank).eine(first).exercise_id is None  # type: ignore[union-attr]

        writer.link_exercise([first, second], "ex_1")

        assert [
            Transkripte(datenbank).eine(run_id).exercise_id  # type: ignore[union-attr]
            for run_id in (first, second)
        ] == ["ex_1", "ex_1"]

    def test_a_named_sheet_is_not_moved(self, writer: Any, datenbank: Datenbank) -> None:
        run_id = writer.schreibe(protocol("b", subexercise_id="sub_1"))

        writer.link_exercise([run_id], "ex_somewhere_else")

        assert Transkripte(datenbank).eine(run_id).exercise_id == "ex_1"  # type: ignore[union-attr]

    def test_a_failed_link_is_logged_and_does_not_raise(
        self,
        datenbankpfad: pathlib.Path,
        kennungen: IdFactory,
        uhr: Clock,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A lost link is a transcript failure — it must not undo a written sheet."""
        closed = verbinde(datenbankpfad)
        migriere(closed)
        broken = oeffne_schreiber(closed, ids=kennungen, clock=uhr)
        closed.schliessen()

        with caplog.at_level(logging.WARNING):
            broken.link_exercise(["run_1"], "ex_1")

        assert [getattr(record, "reason", None) for record in caplog.records] == [
            "exercise_link_failed"
        ]


class TestTheReaders:
    def test_for_request_finds_every_row_that_carries_the_id(
        self, writer: Any, datenbank: Datenbank
    ) -> None:
        """Several attempts of one request — and a caller who chose the same id.

        The id can be foreign input; the reader does not pretend it is unique.
        """
        writer.schreibe(protocol("b", subexercise_id="sub_1", request_id="trace-shared"))
        writer.schreibe(protocol("b", subexercise_id="sub_1", request_id="trace-shared"))
        writer.schreibe(protocol("c", subexercise_id="sub_1", request_id="trace-shared"))
        writer.schreibe(protocol("a", request_id="trace-other"))

        found = Transkripte(datenbank).for_request("trace-shared")

        assert sorted(row.module for row in found) == ["b", "b", "c"]
        assert Transkripte(datenbank).for_request("trace-missing") == []

    def test_sheet_level_and_unattributed_runs_do_not_overlap(
        self, writer: Any, datenbank: Datenbank
    ) -> None:
        linked = writer.schreibe(protocol("a"))
        writer.link_exercise([linked], "ex_1")
        with_subexercise = writer.schreibe(protocol("b", subexercise_id="sub_1"))
        without_anchor = writer.schreibe(protocol("a"))

        transkripte = Transkripte(datenbank)

        assert [row.id for row in transkripte.exercise_level("ex_1")] == [linked]
        assert [row.id for row in transkripte.fuer_teilaufgabe("sub_1")] == [with_subexercise]
        assert [row.id for row in transkripte.unattributed()] == [without_anchor]


# --- The operator tool ----------------------------------------------------------------


@pytest.fixture
def stock(datenbankpfad: pathlib.Path) -> pathlib.Path:
    """Two attempts of one request, a run of another, and a run without a request."""
    from app.core.ids import FixedClock, RandomIdFactory
    from tests.conftest import JETZT

    rufe("init", pfad=datenbankpfad)
    with verbinde(datenbankpfad, anlegen=False) as datenbank:
        builders.lege_teilaufgabe_an(datenbank, teilaufgabe_id="sub_t", aufgabe_id="ex_t")
        schreiber = oeffne_schreiber(datenbank, ids=RandomIdFactory(), clock=FixedClock(JETZT))
        schreiber.schreibe(
            protocol("b", subexercise_id="sub_t", request_id="trace-tool", error="schema_invalid")
        )
        schreiber.schreibe(protocol("b", subexercise_id="sub_t", request_id="trace-tool"))
        schreiber.schreibe(protocol("c", subexercise_id="sub_t", request_id="trace-else"))
        schreiber.schreibe(protocol("a"))
    return datenbankpfad


#: The two commands that read `runs` rows and therefore need step 5.
RUNS_READING_COMMANDS = ("transkripte", "katalog")


def run_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if " request_id=" in line]


class TestTheToolShowsBothValues:
    def test_every_line_shows_both_values(self, stock: pathlib.Path) -> None:
        lines = run_lines(rufe("transkripte", "--grenze", "10", pfad=stock).text)

        assert len(lines) == 4
        assert sum("request_id=trace-tool  exercise_id=ex_t" in line for line in lines) == 2
        assert sum("request_id=trace-else  exercise_id=ex_t" in line for line in lines) == 1
        assert sum(
            f"request_id={NO_VALUE}  exercise_id={NO_VALUE}" in line for line in lines
        ) == 1

    def test_voll_shows_them_as_well(self, stock: pathlib.Path) -> None:
        text = rufe("transkripte", "--grenze", "10", "--voll", pfad=stock).text

        assert len(run_lines(text)) == 4
        assert "Rohantwort" in text

    def test_from_a_request_id_to_its_runs(self, stock: pathlib.Path) -> None:
        """The question the column exists for (task 38 §4)."""
        lines = run_lines(rufe("transkripte", "--request-id", "trace-tool", pfad=stock).text)

        assert len(lines) == 2
        assert all("request_id=trace-tool" in line for line in lines)
        assert sum("FEHLER schema_invalid" in line for line in lines) == 1

    def test_modul_and_grenze_still_apply_to_the_filter(self, stock: pathlib.Path) -> None:
        one = rufe("transkripte", "--request-id", "trace-tool", "--grenze", "1", pfad=stock)
        other_module = rufe(
            "transkripte", "--request-id", "trace-tool", "--modul", "c", pfad=stock
        )

        assert len(run_lines(one.text)) == 1
        assert run_lines(other_module.text) == []

    def test_an_id_nobody_carries_says_so(self, stock: pathlib.Path) -> None:
        text = rufe("transkripte", "--request-id", "trace-missing", pfad=stock).text

        assert "No run carries request_id trace-missing." in text
        assert "single-run CLI carry none" in text

    def test_no_value_cannot_be_an_incoming_id(self) -> None:
        """`(none)` must not be something a caller can send as `x-request-id`."""
        from app.core.context import sanitize_request_id

        assert sanitize_request_id(NO_VALUE) is None
        assert sanitize_request_id("none") == "none"

    def test_an_unmigrated_database_is_refused_with_the_command_that_fixes_it(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        """Both readers of `runs` stop with the missing step — not with a traceback."""
        with verbinde(datenbankpfad) as datenbank:
            migriere(datenbank, migrationen=BEFORE_STEP_5)

        assert len(RUNS_READING_COMMANDS) == 2
        for command in RUNS_READING_COMMANDS:
            output = Ausgabe()

            code = main(["--pfad", str(datenbankpfad), command], schreiben=output)

            assert code == EXIT_BEDIENFEHLER, command
            assert "Fehlende Schritte: 5" in output.text, command
            assert "python -m tools.datenbank migrieren" in output.text, command
