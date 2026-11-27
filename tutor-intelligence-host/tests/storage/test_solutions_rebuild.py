"""**The rebuild of `solutions` loses no row and no anchor** — order 46, criteria 1, 2 and 5.

> Mit `PRAGMA foreign_keys = ON` setzt das `DROP` der alten Tabelle
> `runs.solution_id` über `ON DELETE SET NULL` **still auf NULL**. Jeder Lauf
> verlöre seinen Anker — **und nichts würde rot.**
>
> — order 46 §2, quoted

So this file does not count. It compares **every row of every table** before and
after step 7, value by value, and it names the anchors on their own.

**The counter-probe is the criterion** (`TestTheProofCanTurnRed`): the same
rebuild with foreign keys **on**. The migration reports success, the row counts
are equal, `foreign_key_check` is empty — and every anchor is gone. The
comparison above has to turn red there, with the number of anchors lost; the
test demands that number.

**Why the anchors are planted, and why there is a floor.** Until order 46 no path
of this host set `runs.solution_id`: `Laufprotokoll.solution_id` defaults to
`None` and no caller passed it (`link_solution()` came with this order). On a
database that operation filled **before** this step, the column is `NULL`
throughout — the counter-probe would lose *nothing* there and stay green. A
proof over an empty set is the recurring failure of this project; hence
`ANCHORS_AT_LEAST`, and rows written by hand in the column set of step 6.
"""

from __future__ import annotations

import sqlite3
from typing import Any

import pytest

from app.storage import migrationen
from app.storage.datenbank import Datenbank
from app.storage.inhalte import HERKUENFTE
from app.storage.migrationen import (
    MIGRATIONEN,
    SCHEMA_VERSION,
    SCHRITT_7,
    DatenbankVersionError,
    ForeignKeyViolationError,
    Migration,
    dropped_tables,
    fehlende_tabellen,
    lies_version,
    migriere,
    pruefe_version,
    referenced_tables,
    tabellen_der_schritte,
)
from tests.admin_support import all_rows

#: The steps before order 46 — a database as the code of order 45 left it.
BEFORE_STEP_7 = tuple(step for step in MIGRATIONEN if step.version < SCHRITT_7.version)

#: Floor of the runs that point at a solution. Below it the counter-probe has
#: nothing to lose and the proof proves nothing.
ANCHORS_AT_LEAST = 4

#: What step 7 adds, per table: the column and the value every old row reads.
#:
#: **And since order 54 what step 8 adds**: `exercises.origin`. The proof runs
#: the whole chain from step 6 to the code's version, so it covers step 8 as
#: well — every row and every value of step 6 survives both; the sheets of
#: step 6 (no curated one exists before step 7) read `upload`.
#:
#: **And since order 49 what step 10 adds**: `subexercises.symbol_class_vocabulary`,
#: which reads `1` for every row that was there — its class list is written in
#: the first vocabulary. The step also adds five tables of the symbol catalog;
#: `assert_nothing_was_lost()` holds them to "created by a later step, and empty".
#:
#: **And since order W1-02 what step 12 adds**: `solutions.sub_conversation_id`,
#: which reads `NULL` for every row that was there — none of them was saved by
#: the oracle sub-agent. Step 12 rebuilds `solutions` a second time, so the
#: anchors of `runs` cross two rebuilds in this proof.
NEW_COLUMNS = {
    "exercises": {"curated": 0, "origin": "upload"},
    "subexercises": {"symbol_classes_locked": 0, "symbol_class_vocabulary": 1},
    "solutions": {"sub_conversation_id": None},
}

NOW = "2026-09-20T10:00:00+00:00"

EXERCISES = (("ex_1", None, "blatt-03.pdf", NOW), ("ex_2", None, "sheet with 'quotes'.png", NOW))

SUBEXERCISES = (
    ("sub_1", "ex_1", 1, "a", "Solve $x^2 = 4$.", None, '["algebra"]', 2, NOW),
    ("sub_2", "ex_1", 2, "b", "Ünïcödé — \\frac{1}{2}", "unclear exponent", "[]", 1, NOW),
    ("sub_3", "ex_2", 1, "1", "Line one\nline two\r\nline three", None, '["analysis"]', 2, NOW),
)

#: Both origins, a `NULL` and a filled `solution_json`, quotes, line breaks — in an
#: order that is **not** the order of the ids, so a copy that sorted would show.
SOLUTIONS = (
    ("sol_c", "sub_1", 1, "## v1\n$x = \\pm 2$", '{"steps": ["root"]}', "solver", NOW),
    ("sol_a", "sub_1", 2, "## v2 — 'revised' \"twice\"", None, "reconsult", NOW),
    ("sol_e", "sub_2", 1, "Ünïcödé ✓", None, "solver", NOW),
    ("sol_b", "sub_3", 1, "first", '{"k": null}', "solver", NOW),
    ("sol_d", "sub_3", 2, "second\r\nwith CRLF", None, "reconsult", NOW),
)

RUN_COLUMNS = (
    "id, module, subexercise_id, solution_id, prompt_id, prompt_version, prompt_hash, "
    "model_id, request_blocks, raw_response, parsed_ok, usage, duration_ms, error, "
    "created_at, notes, user_id, request_id, exercise_id"
)

RUNS = (
    (
        "run_1",
        "a",
        None,
        None,
        "oracle-aufgabe-v1",
        1,
        "a" * 64,
        "m",
        '["[BILD]"]',
        '{"sheet": 1}',
        1,
        '{"input_tokens": 5000, "output_tokens": 300}',
        12.5,
        None,
        NOW,
        None,
        "lino-cli",
        "req-a",
        "ex_1",
    ),
    (
        "run_2",
        "b",
        "sub_1",
        "sol_c",
        "oracle-loesung-v1",
        1,
        "b" * 64,
        "m",
        '["x"]',
        '{"answer": "…"}',
        1,
        '{"input_tokens": 400, "output_tokens": 250}',
        1530.0,
        None,
        NOW,
        '["symbol class discarded"]',
        "lino-cli",
        "req-b",
        "ex_1",
    ),
    (
        "run_3",
        "c",
        "sub_1",
        "sol_a",
        "oracle-rueckfrage-v1",
        2,
        "c" * 64,
        "m",
        '["q"]',
        '{"verdict": "revise"}',
        1,
        None,
        990.0,
        None,
        NOW,
        None,
        None,
        "req-c",
        "ex_1",
    ),
    (
        "run_4",
        "b",
        "sub_3",
        "sol_b",
        "oracle-loesung-v1",
        1,
        "b" * 64,
        "m",
        '["x"]',
        None,
        1,
        None,
        3.0,
        None,
        NOW,
        None,
        "lino-cli",
        None,
        "ex_2",
    ),
    (
        "run_5",
        "c",
        "sub_3",
        "sol_d",
        "oracle-rueckfrage-v1",
        2,
        "c" * 64,
        "m",
        '["q"]',
        '{"verdict": "revise"}',
        1,
        None,
        5.5,
        None,
        NOW,
        None,
        None,
        None,
        "ex_2",
    ),
    (
        "run_6",
        "b",
        "sub_2",
        None,
        "oracle-loesung-v1",
        1,
        "b" * 64,
        "m",
        '["x"]',
        None,
        0,
        None,
        75000.0,
        "request_timeout:timeout",
        NOW,
        None,
        "lino-cli",
        None,
        "ex_1",
    ),
)


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(BEFORE_STEP_7) == 6 and BEFORE_STEP_7[-1].version == 6
    assert len(EXERCISES) == 2 and len(SUBEXERCISES) == 3 and len(SOLUTIONS) == 5
    assert len(RUNS) == 6
    assert len([run for run in RUNS if run[3] is not None]) >= ANCHORS_AT_LEAST
    assert {solution[5] for solution in SOLUTIONS} == {"solver", "reconsult"}
    assert len(NEW_COLUMNS) == 3


def _insert(datenbank: Datenbank, table: str, columns: str, rows: tuple[tuple[Any, ...], ...]):
    for row in rows:
        datenbank.ausfuehren(
            f"INSERT INTO {table} ({columns}) VALUES ({', '.join('?' * len(row))})",  # noqa: S608 - table and column names of this file
            row,
        )


@pytest.fixture
def at_step_6(leere_datenbank: Datenbank) -> Datenbank:
    """A database as order 45 left it, **with content in every table that counts** —
    written by hand in the column set of step 6: the writers of this code may
    name columns a step-6 table does not have.
    """
    migriere(leere_datenbank, migrationen=BEFORE_STEP_7)
    _insert(leere_datenbank, "exercises", "id, user_id, source_file, created_at", EXERCISES)
    _insert(
        leere_datenbank,
        "subexercises",
        "id, exercise_id, ordinal, label, subexercise_md, ambiguity, symbol_classes, "
        "sol_counter, created_at",
        SUBEXERCISES,
    )
    _insert(
        leere_datenbank,
        "solutions",
        "id, subexercise_id, version, solution_md, solution_json, origin, created_at",
        SOLUTIONS,
    )
    _insert(leere_datenbank, "runs", RUN_COLUMNS, RUNS)
    leere_datenbank.ausfuehren(
        "INSERT INTO secrets (name, value, updated_at) VALUES ('TIH_ORACLE_MODEL', 'm-1', ?)",
        (NOW,),
    )
    assert lies_version(leere_datenbank.verbindung) == 6
    return leere_datenbank


def anchors(datenbank: Datenbank) -> dict[str, tuple[str | None, str | None]]:
    """`run id -> (subexercise_id, solution_id)` — the anchors, on their own."""
    return {
        str(row["id"]): (row["subexercise_id"], row["solution_id"])
        for row in datenbank.abfragen("SELECT id, subexercise_id, solution_id FROM runs")
    }


def assert_nothing_was_lost(
    before: dict[str, dict[tuple[Any, ...], dict[str, Any]]],
    anchors_before: dict[str, tuple[str | None, str | None]],
    datenbank: Datenbank,
) -> None:
    """**Row by row, value by value, anchor by anchor** — not counted.

    The anchors come first and carry their own message: they are what a rebuild
    with foreign keys on loses while every count stays equal.
    """
    pointing = [run for run, (_, solution) in anchors_before.items() if solution is not None]
    assert len(pointing) >= ANCHORS_AT_LEAST, (
        f"only {len(pointing)} run(s) point at a solution — the proof has nothing to lose"
    )
    anchors_after = anchors(datenbank)
    lost = sorted(
        run for run in pointing if anchors_after.get(run, (None, None))[1] != anchors_before[run][1]
    )
    assert not lost, (
        f"anchors lost: {len(lost)} of {len(pointing)} — runs.solution_id no longer points "
        f"at the solution it pointed at, for {lost}. A DROP TABLE with foreign keys on "
        f"fires ON DELETE SET NULL (order 46 §2)."
    )

    after = all_rows(datenbank)
    # No table went. What came is exactly what the steps of the code create that
    # the file did not have — and it is empty: a step adds a table, the import
    # fills it.
    assert set(before) <= set(after), (sorted(before), sorted(after))
    came = set(after) - set(before)
    assert came == set(tabellen_der_schritte(MIGRATIONEN)) - set(before), sorted(came)
    assert all(after[table] == {} for table in came), sorted(came)
    for table, rows in before.items():
        assert set(after[table]) == set(rows), f"{table}: rows came or went"
        added = NEW_COLUMNS.get(table, {})
        for key, row in rows.items():
            kept = {name: value for name, value in after[table][key].items() if name not in added}
            assert kept == row, f"{table} {key}: a value changed"
            new = {name: after[table][key].get(name) for name in added}
            assert new == added, f"{table} {key}: the new columns read {new}"


class TestTheRebuildLosesNothing:
    def test_every_row_every_value_every_anchor_survives(self, at_step_6: Datenbank) -> None:
        before, anchors_before = all_rows(at_step_6), anchors(at_step_6)

        ran = migriere(at_step_6)

        assert [step.version for step in ran] == list(range(7, SCHEMA_VERSION + 1))
        assert pruefe_version(at_step_6) == SCHEMA_VERSION
        assert_nothing_was_lost(before, anchors_before, at_step_6)

    def test_the_copy_keeps_the_order_the_rows_were_written_in(self, at_step_6: Datenbank) -> None:
        migriere(at_step_6)

        written = [
            str(row["id"]) for row in at_step_6.abfragen("SELECT id FROM solutions ORDER BY rowid")
        ]
        assert written == [solution[0] for solution in SOLUTIONS]
        assert written != sorted(written)

    def test_what_pointed_at_the_table_still_does_and_the_index_is_back(
        self, at_step_6: Datenbank
    ) -> None:
        migriere(at_step_6)

        assert "runs" in referenced_tables(at_step_6.verbindung)["solutions"]
        assert "solutions" in referenced_tables(at_step_6.verbindung)["subexercises"]
        indexes = {
            str(row["name"])
            for row in at_step_6.abfragen(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'solutions'"
            )
        }
        assert "idx_solutions_subexercise" in indexes
        tables = {
            str(row["name"])
            for row in at_step_6.abfragen("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert "solutions_rebuilt" not in tables

    def test_foreign_keys_are_on_again_and_still_enforce(self, at_step_6: Datenbank) -> None:
        migriere(at_step_6)

        assert at_step_6.eine_zeile("PRAGMA foreign_keys")[0] == 1  # type: ignore[index]
        with pytest.raises(sqlite3.IntegrityError):
            at_step_6.ausfuehren(
                "INSERT INTO solutions (id, subexercise_id, version, solution_md, origin, "
                "created_at) VALUES ('sol_x', 'sub_nowhere', 1, 'x', 'solver', ?)",
                (NOW,),
            )
        # And the cascade the rebuilt table declares is the one the old one had.
        at_step_6.ausfuehren("DELETE FROM solutions WHERE id = 'sol_c'")
        assert anchors(at_step_6)["run_2"] == ("sub_1", None)

    def test_the_start_check_expects_the_name_the_table_ends_under(
        self, at_step_6: Datenbank
    ) -> None:
        names = tabellen_der_schritte(MIGRATIONEN)

        assert "solutions" in names and "solutions_rebuilt" not in names
        assert names.count("solutions") == 1
        migriere(at_step_6)
        assert fehlende_tabellen(at_step_6.verbindung, stand=SCHEMA_VERSION) == []


class TestTheProofCanTurnRed:
    """**The criterion** (order 46, criterion 1): the same rebuild, foreign keys on."""

    def test_with_foreign_keys_on_the_proof_is_red_and_names_the_anchors_lost(
        self, at_step_6: Datenbank, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        before, anchors_before = all_rows(at_step_6), anchors(at_step_6)
        pointing = [run for run, (_, solution) in anchors_before.items() if solution]
        # The break: the switch does nothing, so the connection keeps the
        # `foreign_keys = ON` that `verbinde()` gave it.
        monkeypatch.setattr(migrationen, "_set_foreign_keys", lambda verbindung, *, on: None)

        ran = migriere(at_step_6)

        # **Everything that only counts stays green** — that is the trap.
        # (Step 8 of order 54 runs behind step 7; it rebuilds nothing.)
        assert [step.version for step in ran] == list(range(7, SCHEMA_VERSION + 1))
        assert pruefe_version(at_step_6) == SCHEMA_VERSION
        assert at_step_6.abfragen("PRAGMA foreign_key_check") == []
        after = all_rows(at_step_6)
        assert {table: len(after[table]) for table in before} == {
            table: len(rows) for table, rows in before.items()
        }
        # The tables a later step added (order 49: the symbol catalog) hold nothing.
        assert all(after[table] == {} for table in set(after) - set(before))
        # And the proof is red, with the number.
        with pytest.raises(AssertionError) as red:
            assert_nothing_was_lost(before, anchors_before, at_step_6)
        assert f"anchors lost: {len(pointing)} of {len(pointing)}" in str(red.value)
        assert len(pointing) >= ANCHORS_AT_LEAST

    def test_without_planted_anchors_the_proof_refuses_to_pass(self, at_step_6: Datenbank) -> None:
        """What operation leaves behind today: no run points at a solution. The
        proof must not be green over that — it has to say it proves nothing.
        """
        at_step_6.ausfuehren("UPDATE runs SET solution_id = NULL")
        before, anchors_before = all_rows(at_step_6), anchors(at_step_6)

        migriere(at_step_6)

        with pytest.raises(AssertionError, match="nothing to lose"):
            assert_nothing_was_lost(before, anchors_before, at_step_6)


# --- Criterion 2: foreign_key_check is enforced ------------------------------------------------


def plant_an_orphan(datenbank: Datenbank) -> None:
    """A solution of a subexercise that does not exist — written the way such rows
    come into being: by a tool that does not switch foreign keys on.
    """
    datenbank.ausfuehren("PRAGMA foreign_keys = OFF")
    datenbank.ausfuehren(
        "INSERT INTO solutions (id, subexercise_id, version, solution_md, origin, created_at) "
        "VALUES ('sol_orphan', 'sub_gone', 1, 'x', 'solver', ?)",
        (NOW,),
    )
    datenbank.ausfuehren("PRAGMA foreign_keys = ON")


def assert_a_broken_reference_stops_the_step(datenbank: Datenbank) -> None:
    before = all_rows(datenbank)
    try:
        migriere(datenbank)
    except ForeignKeyViolationError as refusal:
        assert "1 broken reference(s) in ['solutions']" in str(refusal)
        assert "sol_orphan" not in str(refusal) and "sub_gone" not in str(refusal)
    else:
        raise AssertionError(
            "the migration ran over a broken reference: foreign_key_check is not enforced"
        )
    # Rolled back as a whole: the version, every row, the old table.
    assert lies_version(datenbank.verbindung) == 6
    assert all_rows(datenbank) == before
    assert datenbank.eine_zeile("PRAGMA foreign_keys")[0] == 1  # type: ignore[index]


class TestForeignKeyCheckIsEnforced:
    def test_it_is_empty_after_the_migration(self, at_step_6: Datenbank) -> None:
        migriere(at_step_6)

        assert at_step_6.abfragen("PRAGMA foreign_key_check") == []

    def test_a_broken_reference_stops_the_step_and_nothing_is_kept(
        self, at_step_6: Datenbank
    ) -> None:
        plant_an_orphan(at_step_6)

        assert_a_broken_reference_stops_the_step(at_step_6)

    def test_counter_probe_without_the_check_the_orphan_passes(
        self, at_step_6: Datenbank, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plant_an_orphan(at_step_6)
        monkeypatch.setattr(
            migrationen, "_demand_clean_foreign_keys", lambda verbindung, schritt: None
        )

        with pytest.raises(AssertionError, match="foreign_key_check is not enforced"):
            assert_a_broken_reference_stops_the_step(at_step_6)

    def test_a_switch_that_does_not_take_is_an_abort(self, at_step_6: Datenbank) -> None:
        """Inside a transaction the pragma is a no-op, and SQLite does not say so."""
        with (
            at_step_6.transaktion() as verbindung,
            pytest.raises(DatenbankVersionError, match="had no effect"),
        ):
            migrationen._set_foreign_keys(verbindung, on=False)


# --- The guard of the migration path (order 46 §2.4) --------------------------------------------


class TestARebuildHasToBeDeclared:
    def test_a_step_that_drops_a_referenced_table_undeclared_does_not_run(
        self, at_step_6: Datenbank
    ) -> None:
        undeclared = Migration(
            version=7,
            zweck="the same rebuild, not declared",
            anweisungen=SCHRITT_7.anweisungen,
        )
        before = all_rows(at_step_6)

        with pytest.raises(DatenbankVersionError, match="rebuilds_referenced_table=True") as stop:
            migriere(at_step_6, migrationen=(*BEFORE_STEP_7, undeclared))

        assert "'solutions': ['runs']" in str(stop.value)
        assert lies_version(at_step_6.verbindung) == 6
        assert all_rows(at_step_6) == before

    def test_every_shipped_step_that_drops_a_referenced_table_declares_it(
        self, leere_datenbank: Datenbank
    ) -> None:
        """Driven, not read: each step runs, and before it the file is asked what
        points where. `migriere()` would have stopped — this says which steps the
        rule is about, and that there is at least one.
        """
        rebuilding: list[int] = []
        dropping: list[int] = []
        for index, step in enumerate(MIGRATIONEN):
            pointed_at = referenced_tables(leere_datenbank.verbindung)
            if dropped_tables(step):
                dropping.append(step.version)
            if set(dropped_tables(step)) & set(pointed_at):
                rebuilding.append(step.version)
                assert step.rebuilds_referenced_table, step.version
            migriere(leere_datenbank, migrationen=MIGRATIONEN[: index + 1])

        # Step 12 (order W1-02) rebuilds `solutions` once more, for the fourth
        # origin — and declares it, like step 7.
        assert rebuilding == [7, 12]
        # Steps 2 and 10 drop the two symbol tables; nothing points at them when
        # they do — the tables that point at them are created by step 10 itself.
        assert dropping == [2, 7, 10, 12]
        assert [step.version for step in MIGRATIONEN if step.rebuilds_referenced_table] == [
            7,
            12,
        ]


# --- Criterion 5: the CHECK holds, in both directions -------------------------------------------


def insert_solution(
    datenbank: Datenbank,
    solution_id: str,
    version: int,
    origin: str,
    sub_conversation_id: str | None = None,
) -> None:
    """One row by hand. `sub_conversation_id` only where given: the column comes
    with step 12, and the rows of the steps before it cannot name it."""
    if sub_conversation_id is None:
        datenbank.ausfuehren(
            "INSERT INTO solutions (id, subexercise_id, version, solution_md, origin, created_at) "
            "VALUES (?, 'sub_2', ?, 'typed by hand', ?, ?)",
            (solution_id, version, origin, NOW),
        )
        return
    datenbank.ausfuehren(
        "INSERT INTO solutions (id, subexercise_id, version, solution_md, origin, created_at, "
        "sub_conversation_id) VALUES (?, 'sub_2', ?, 'typed by hand', ?, ?, ?)",
        (solution_id, version, origin, NOW, sub_conversation_id),
    )


class TestTheCheckHolds:
    def test_before_the_step_the_database_refuses_curated(self, at_step_6: Datenbank) -> None:
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            insert_solution(at_step_6, "sol_hand", 2, "curated")

    def test_after_it_curated_is_accepted_and_a_fourth_value_is_not(
        self, at_step_6: Datenbank
    ) -> None:
        migriere(at_step_6)

        insert_solution(at_step_6, "sol_hand", 2, "curated")
        for version, fourth in enumerate(("teacher", "Curated", "", "manual"), start=3):
            with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
                insert_solution(at_step_6, f"sol_{version}", version, fourth)

        origins = {str(row["origin"]) for row in at_step_6.abfragen("SELECT origin FROM solutions")}
        assert origins == {"solver", "reconsult", "curated"}

    def test_the_set_in_python_is_the_set_of_the_check(self, at_step_6: Datenbank) -> None:
        """Two places name the origins. They are held equal by asking the
        **database** which values it takes — not by comparing two literals.
        """
        migriere(at_step_6)
        accepted = []
        for version, origin in enumerate((*HERKUENFTE, "fifth"), start=10):
            # Since step 12 an `agent` row carries its sub-conversation, and no
            # other row does: the second `CHECK` of that step. Each value is
            # offered the way its writer would offer it.
            conversation = "invk_probe" if origin == "agent" else None
            try:
                insert_solution(at_step_6, f"sol_{version}", version, origin, conversation)
            except sqlite3.IntegrityError:
                continue
            accepted.append(origin)

        assert tuple(accepted) == HERKUENFTE and len(HERKUENFTE) == 4

    def test_the_two_new_columns_take_zero_and_one_only(self, at_step_6: Datenbank) -> None:
        migriere(at_step_6)

        at_step_6.ausfuehren("UPDATE exercises SET curated = 1 WHERE id = 'ex_2'")
        at_step_6.ausfuehren("UPDATE subexercises SET symbol_classes_locked = 1 WHERE id = 'sub_3'")
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            at_step_6.ausfuehren("UPDATE exercises SET curated = 2 WHERE id = 'ex_1'")
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            at_step_6.ausfuehren(
                "UPDATE subexercises SET symbol_classes_locked = -1 WHERE id = 'sub_1'"
            )
