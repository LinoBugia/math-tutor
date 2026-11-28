"""**A fourth origin, and the sub-conversation** — migration step 12 (order W1-02, A9).

From a database at schema 11 with rows of all three origins comes schema 12:
every row unchanged, the new column empty, `agent` taken, an unknown origin not.
A database created fresh has the same schema as a migrated one.

Step 12 rebuilds `solutions`, a table `runs.solution_id` points at — the trap of
step 7 (`tests/storage/test_solutions_rebuild.py`). So the anchors are planted
and compared one by one, and `TestTheProofCanTurnRed` runs the same statements
with foreign keys **on** to show that the comparison would see them go.
"""

from __future__ import annotations

import pathlib
import sqlite3
from typing import Any

import pytest

from app.storage.datenbank import Datenbank, verbinde
from app.storage.inhalte import HERKUENFTE
from app.storage.migrationen import (
    MIGRATIONEN,
    SCHEMA_VERSION,
    SCHRITT_12,
    DatenbankVersionError,
    lies_version,
    migriere,
    pruefe_version,
)
from tests.storage.test_curated_name_migration import every_row

#: The steps before step 12 — a database as the code before order W1-02 left it.
BEFORE_STEP_12 = tuple(step for step in MIGRATIONEN if step.version < SCHRITT_12.version)
#: Up to and including step 12 — the steps after it (13: the rows of the long
#: poll) are not this file's business.
UP_TO_STEP_12 = (*BEFORE_STEP_12, SCHRITT_12)

MOMENT = "2026-11-20T09:00:00+00:00"

#: `(id, subexercise, version, text, json, origin)` — every origin step 11 knows,
#: on two subexercises, with texts that would show a shifted column.
STEP_11_SOLUTIONS = (
    ("sol_s1", "sub_a", 1, "## Final answer\n$x = 1$", '{"steps": 1}', "solver"),
    ("sol_r2", "sub_a", 2, "Revised: $x = 1$, 'quotes' — Ünïcödé", None, "reconsult"),
    ("sol_c1", "sub_b", 1, "TEACHER: $5\\sqrt{2}$", None, "curated"),
    ("sol_r2b", "sub_b", 2, "A model's revision on a curated one", None, "reconsult"),
    ("sol_c3", "sub_b", 3, "TEACHER: $5\\sqrt{2}$", None, "curated"),
)

#: `(run id, module, subexercise, solution)` — the anchors that must survive.
STEP_11_RUNS = (
    ("run_1", "b", "sub_a", "sol_s1"),
    ("run_2", "c", "sub_a", "sol_r2"),
    ("run_3", "c", "sub_b", "sol_r2b"),
    ("run_4", "a", None, None),
)

#: Below this, the proof of the anchors has nothing to lose.
ANCHORS_AT_LEAST = 3


def lay_down_step_11(datenbank: Datenbank) -> None:
    migriere(datenbank, migrationen=BEFORE_STEP_12)
    assert lies_version(datenbank.verbindung) == 11
    datenbank.ausfuehren(
        "INSERT INTO exercises (id, user_id, source_file, created_at, curated, origin) "
        "VALUES ('ex_a', NULL, 'blatt-1.pdf', ?, 0, 'upload'), "
        "('ex_b', NULL, 'Kurs 11b', ?, 1, 'curated')",
        (MOMENT, MOMENT),
    )
    datenbank.ausfuehren(
        "INSERT INTO subexercises (id, exercise_id, ordinal, label, subexercise_md, ambiguity, "
        "symbol_classes, sol_counter, created_at, symbol_classes_locked) VALUES "
        "('sub_a', 'ex_a', 1, 'a', 'Solve $x = 1$.', NULL, '[\"analysis\"]', 2, ?, 0), "
        "('sub_b', 'ex_b', 1, 'a', 'Simplify $\\sqrt{50}$.', NULL, '[]', 3, ?, 1)",
        (MOMENT, MOMENT),
    )
    for solution_id, sub, version, text, structured, origin in STEP_11_SOLUTIONS:
        datenbank.ausfuehren(
            "INSERT INTO solutions (id, subexercise_id, version, solution_md, solution_json, "
            "origin, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (solution_id, sub, version, text, structured, origin, MOMENT),
        )
    for run_id, module, sub, solution_id in STEP_11_RUNS:
        datenbank.ausfuehren(
            "INSERT INTO runs (id, module, subexercise_id, solution_id, prompt_id, "
            "prompt_hash, model_id, request_blocks, duration_ms, created_at) "
            "VALUES (?, ?, ?, ?, 'prompt', 'hash', 'model', '[]', 1.0, ?)",
            (run_id, module, sub, solution_id, MOMENT),
        )


@pytest.fixture
def at_step_11(leere_datenbank: Datenbank) -> Datenbank:
    lay_down_step_11(leere_datenbank)
    return leere_datenbank


def anchors(datenbank: Datenbank) -> dict[str, str | None]:
    return {
        str(row["id"]): None if row["solution_id"] is None else str(row["solution_id"])
        for row in datenbank.abfragen("SELECT id, solution_id FROM runs")
    }


def schema_of(datenbank: Datenbank) -> dict[str, Any]:
    """Every object of the file with its SQL, and every column of every table."""
    objects = [
        tuple(row)
        for row in datenbank.abfragen(
            "SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name"
        )
    ]
    columns = {
        str(table[1]): [
            tuple(column)
            for column in datenbank.abfragen(f'PRAGMA table_info("{table[1]}")')
        ]
        for table in objects
        if table[0] == "table"
    }
    return {"objects": objects, "columns": columns, "version": lies_version(datenbank.verbindung)}


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert SCHRITT_12.version == 12 and SCHRITT_12 in MIGRATIONEN
    assert len(BEFORE_STEP_12) == 11 and len(UP_TO_STEP_12) == 12
    assert len(STEP_11_SOLUTIONS) == 5
    assert len(STEP_11_RUNS) == 4
    assert {solution[5] for solution in STEP_11_SOLUTIONS} == {"solver", "reconsult", "curated"}
    assert len([run for run in STEP_11_RUNS if run[3] is not None]) >= ANCHORS_AT_LEAST


class TestEveryRowStays:
    def test_every_row_every_value_every_anchor_survives_and_the_column_is_empty(
        self, at_step_11: Datenbank
    ) -> None:
        before = every_row(at_step_11)
        anchors_before = anchors(at_step_11)
        assert len(before["solutions"]) == len(STEP_11_SOLUTIONS)

        ran = migriere(at_step_11, migrationen=UP_TO_STEP_12)

        assert [step.version for step in ran] == [12]
        assert lies_version(at_step_11.verbindung) == 12 <= SCHEMA_VERSION
        after = every_row(at_step_11)
        assert set(after) == set(before), "a table came or went"
        for table, rows in before.items():
            if table != "solutions":
                assert after[table] == rows, f"{table}: a row changed"
        assert [
            {name: value for name, value in row.items() if name != "sub_conversation_id"}
            for row in after["solutions"]
        ] == before["solutions"]
        assert [row["sub_conversation_id"] for row in after["solutions"]] == [None] * len(
            STEP_11_SOLUTIONS
        )
        assert anchors(at_step_11) == anchors_before
        assert at_step_11.abfragen("PRAGMA foreign_key_check") == []
        assert int(at_step_11.eine_zeile("PRAGMA foreign_keys")[0]) == 1

    def test_the_step_is_declared_as_a_rebuild(self) -> None:
        assert SCHRITT_12.rebuilds_referenced_table


class TestTheOrigins:
    def test_agent_is_taken_with_its_sub_conversation(self, at_step_11: Datenbank) -> None:
        migriere(at_step_11)

        at_step_11.ausfuehren(
            "INSERT INTO solutions (id, subexercise_id, version, solution_md, origin, "
            "created_at, sub_conversation_id) VALUES ('sol_a3', 'sub_a', 3, 'saved', 'agent', "
            "?, 'invk_test_1')",
            (MOMENT,),
        )

        row = at_step_11.eine_zeile("SELECT origin, sub_conversation_id FROM solutions "
                                    "WHERE id = 'sol_a3'")
        assert (row["origin"], row["sub_conversation_id"]) == ("agent", "invk_test_1")
        assert "agent" in HERKUENFTE

    @pytest.mark.parametrize(
        ("origin", "conversation"),
        [
            ("agent", None),
            ("solver", "invk_test_1"),
            ("curated", "invk_test_1"),
            ("teacher", None),
            ("Agent", "invk_test_1"),
            ("", None),
        ],
    )
    def test_what_the_check_refuses(
        self, at_step_11: Datenbank, origin: str, conversation: str | None
    ) -> None:
        """An unknown origin, an agent version without its sub-conversation, and a
        sub-conversation on a version the agent did not save."""
        migriere(at_step_11)

        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            at_step_11.ausfuehren(
                "INSERT INTO solutions (id, subexercise_id, version, solution_md, origin, "
                "created_at, sub_conversation_id) VALUES ('sol_x', 'sub_a', 3, 'x', ?, ?, ?)",
                (origin, MOMENT, conversation),
            )

    def test_before_the_step_the_database_refuses_agent(self, at_step_11: Datenbank) -> None:
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            at_step_11.ausfuehren(
                "INSERT INTO solutions (id, subexercise_id, version, solution_md, origin, "
                "created_at) VALUES ('sol_x', 'sub_a', 3, 'x', 'agent', ?)",
                (MOMENT,),
            )


class TestFreshEqualsMigrated:
    def test_a_fresh_database_has_the_schema_of_a_migrated_one(
        self, at_step_11: Datenbank, tmp_path: pathlib.Path
    ) -> None:
        migriere(at_step_11)

        with verbinde(tmp_path / "fresh.sqlite3") as fresh:
            migriere(fresh)
            fresh_schema = schema_of(fresh)

        migrated = schema_of(at_step_11)
        assert fresh_schema == migrated
        assert "sub_conversation_id" in [column[1] for column in migrated["columns"]["solutions"]]
        assert len(migrated["objects"]) >= 15


class TestTheCommand:
    def test_does_not_start_until_it_is_migrated(self, at_step_11: Datenbank) -> None:
        with pytest.raises(DatenbankVersionError) as refusal:
            pruefe_version(at_step_11)

        # Every step from 12 to the code's version — since modules B and C were
        # removed that is 12 and 13.
        missing = ", ".join(str(version) for version in range(12, SCHEMA_VERSION + 1))
        assert f"Fehlende Schritte: {missing}." in str(refusal.value)
        assert "python -m tools.datenbank migrieren" in str(refusal.value)

    def test_the_command_takes_the_step_and_says_so(
        self, at_step_11: Datenbank, datenbankpfad: pathlib.Path
    ) -> None:
        from tools.datenbank.__main__ import EXIT_OK, main

        before = every_row(at_step_11)
        at_step_11.schliessen()
        lines: list[str] = []

        code = main(["--pfad", str(datenbankpfad), "migrieren"], schreiben=lines.append)

        assert code == EXIT_OK, lines
        assert f"  Migration 12: {SCHRITT_12.zweck}" in lines
        assert lines[-1] == f"Schema 11 -> {SCHEMA_VERSION}."
        with verbinde(datenbankpfad, anlegen=False) as migrated:
            after = every_row(migrated)
        assert len(after["solutions"]) == len(before["solutions"])


class TestTheProofCanTurnRed:
    def test_with_foreign_keys_on_the_same_statements_lose_every_anchor(
        self, at_step_11: Datenbank
    ) -> None:
        """The counter-probe of `TestEveryRowStays`: the step's statements, run the
        naive way — one transaction, foreign keys on. Nothing fails, the rows are
        all there — and `runs.solution_id` is `NULL` everywhere. The comparison
        above would see exactly that.
        """
        anchors_before = anchors(at_step_11)
        assert int(at_step_11.eine_zeile("PRAGMA foreign_keys")[0]) == 1

        with at_step_11.transaktion() as verbindung:
            for statement in SCHRITT_12.anweisungen:
                verbindung.execute(statement)

        lost = sorted(
            run for run, solution in anchors_before.items()
            if solution is not None and anchors(at_step_11)[run] is None
        )
        assert len(lost) >= ANCHORS_AT_LEAST, lost
        assert len(every_row(at_step_11)["solutions"]) == len(STEP_11_SOLUTIONS)
