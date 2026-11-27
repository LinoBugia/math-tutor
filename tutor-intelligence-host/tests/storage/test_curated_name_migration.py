"""**Curated names lose their mark** — migration step 9 (order 54a).

> **Bestehende Zeilen:** Eine Migration entfernt das Präfix bei allen Zeilen mit
> `origin = 'curated'`, deren Name damit beginnt. Zeilen anderer Herkunft bleiben
> unberührt, auch wenn ihr Name zufällig so beginnt.
>
> — order 54a, Umsetzung 2, quoted, not translated

Held here:

1. **Exactly the rows of order 54a lose the prefix** — curated, and beginning
   with `curated: ` byte for byte. One prefix, not every one.
2. **Nothing else moves.** Every other row of `exercises`, every other column of
   the rewritten rows, and every row of every other table stay as they were —
   compared row by row, table by table, the tables asked of the file.
3. **A name of another origin stays**, even when it begins like the mark: a
   file uploaded as `curated: photo.png` is the caller's name.
4. **A database at step 8 does not start** until it is migrated, and
   `python -m tools.datenbank migrieren` takes the step and says so.

`TestTheCheckCanTurnRed` drives a wrong step 9 — one that takes uploaded rows
along — against the same check and demands that it fails. The same break was
driven in the real step for the report.
"""

from __future__ import annotations

import pathlib
from typing import Any

import pytest

from app.storage.datenbank import Datenbank, verbinde
from app.storage.migrationen import (
    MIGRATIONEN,
    SCHRITT_9,
    DatenbankVersionError,
    Migration,
    lies_version,
    migriere,
    pruefe_version,
)

NOW = "2026-09-29T10:00:00+00:00"

#: The steps before step 9, and up to and including it.
BEFORE_STEP_9 = tuple(step for step in MIGRATIONEN if step.version < SCHRITT_9.version)
UP_TO_STEP_9 = (*BEFORE_STEP_9, SCHRITT_9)

#: Sheets of a database at step 8: `(id, source_file, origin, name after step 9)`.
SHEETS_AT_STEP_8: tuple[tuple[str, str, str, str], ...] = (
    # What the curated writer of order 46 stored — the rows order 54a is about.
    ("ex_cur", "curated: Quadratic equations", "curated", "Quadratic equations"),
    ("ex_cur_unicode", "curated: Kurs 11b — Blatt 5, 'Gleichungen'", "curated",
     "Kurs 11b — Blatt 5, 'Gleichungen'"),
    # A title the operator typed as "curated: Algebra": one prefix goes, the
    # typed one stays.
    ("ex_cur_twice", "curated: curated: Algebra", "curated", "curated: Algebra"),
    # Curated, but the name does not begin with the mark byte for byte.
    ("ex_cur_plain", "Already plain", "curated", "Already plain"),
    ("ex_cur_upper", "CURATED: shouted", "curated", "CURATED: shouted"),
    ("ex_cur_no_blank", "curated:no blank", "curated", "curated:no blank"),
    ("ex_cur_inside", "Sheet curated: later", "curated", "Sheet curated: later"),
    # Another origin, and the name begins like the mark: the caller's name.
    ("ex_up_marked", "curated: photo.png", "upload", "curated: photo.png"),
    ("ex_md_marked", "curated: notes", "markdown", "curated: notes"),
    # Another origin, an ordinary name.
    ("ex_up", "blatt-1.pdf", "upload", "blatt-1.pdf"),
)


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert SCHRITT_9.version == 9 and SCHRITT_9 in MIGRATIONEN
    assert len(BEFORE_STEP_9) == 8 and BEFORE_STEP_9[-1].version == 8
    assert len(SHEETS_AT_STEP_8) == 10
    stripped = [row for row in SHEETS_AT_STEP_8 if row[1] != row[3]]
    kept_curated = [row for row in SHEETS_AT_STEP_8 if row[1] == row[3] and row[2] == "curated"]
    kept_marked_other = [
        row for row in SHEETS_AT_STEP_8 if row[2] != "curated" and row[1].startswith("curated: ")
    ]
    assert len(stripped) == 3 and len(kept_curated) == 4 and len(kept_marked_other) == 2


@pytest.fixture
def at_step_8(leere_datenbank: Datenbank) -> Datenbank:
    """A database at step 8 with sheets of every kind, each with a subexercise,
    and a version for every curated one — so that "the other tables stay" is not
    a comparison of empty tables.
    """
    migriere(leere_datenbank, migrationen=BEFORE_STEP_9)
    for sheet_id, source_file, origin, _ in SHEETS_AT_STEP_8:
        leere_datenbank.ausfuehren(
            "INSERT INTO exercises (id, user_id, source_file, created_at, curated, origin) "
            "VALUES (?, NULL, ?, ?, ?, ?)",
            (sheet_id, source_file, NOW, int(origin == "curated"), origin),
        )
        leere_datenbank.ausfuehren(
            "INSERT INTO subexercises (id, exercise_id, ordinal, label, subexercise_md, "
            "ambiguity, symbol_classes, sol_counter, created_at) "
            "VALUES (?, ?, 1, 'a', 'Solve $x = 1$.', NULL, '[]', 0, ?)",
            (f"sub_{sheet_id}", sheet_id, NOW),
        )
        if origin == "curated":
            leere_datenbank.ausfuehren(
                "INSERT INTO solutions (id, subexercise_id, version, solution_md, "
                "solution_json, origin, created_at) VALUES (?, ?, 1, '$x = 1$', NULL, "
                "'curated', ?)",
                (f"sol_{sheet_id}", f"sub_{sheet_id}", NOW),
            )
    return leere_datenbank


def every_row(datenbank: Datenbank) -> dict[str, list[dict[str, Any]]]:
    """Every row of every table of the file, in storage order — the tables asked
    of `sqlite_master`, not listed here.
    """
    tables = [
        str(row["name"])
        for row in datenbank.abfragen(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        )
    ]
    return {
        table: [
            dict(row)
            for row in datenbank.abfragen(f'SELECT * FROM "{table}" ORDER BY rowid')  # noqa: S608 - names from the file
        ]
        for table in tables
    }


def assert_exactly_the_curated_marks_went(
    before: dict[str, list[dict[str, Any]]], after: dict[str, list[dict[str, Any]]]
) -> None:
    assert set(after) == set(before), "a table came or went"
    assert len(before["subexercises"]) == len(SHEETS_AT_STEP_8)
    assert len(before["solutions"]) == sum(row[2] == "curated" for row in SHEETS_AT_STEP_8) == 7
    for table, rows in before.items():
        if table != "exercises":
            assert after[table] == rows, f"{table}: a row changed"
    expected = {sheet_id: name for sheet_id, _, _, name in SHEETS_AT_STEP_8}
    assert [row["id"] for row in after["exercises"]] == [row["id"] for row in before["exercises"]]
    for old, new in zip(before["exercises"], after["exercises"], strict=True):
        assert new["source_file"] == expected[old["id"]], (
            f"{old['id']} ({old['origin']}): {old['source_file']!r} became "
            f"{new['source_file']!r}, expected {expected[old['id']]!r}"
        )
        assert {**new, "source_file": None} == {**old, "source_file": None}, (
            f"{old['id']}: a column other than the name changed"
        )


#: What the steps behind step 9 add to a row of `subexercises`, and what a row
#: that was there reads. Order 49, step 10: its class list is of the first
#: vocabulary.
ADDED_AFTER_STEP_9 = {"symbol_class_vocabulary": 1}

#: What the steps behind step 9 add to a row of `solutions`. Order W1-02, step
#: 12: the sub-conversation of an agent save — none of these rows is one.
ADDED_TO_SOLUTIONS_AFTER_STEP_9 = {"sub_conversation_id": None}


def as_step_9_left_it(
    before: dict[str, list[dict[str, Any]]], after: dict[str, list[dict[str, Any]]]
) -> dict[str, list[dict[str, Any]]]:
    """`after` without what later steps added — each removal asserted, none silent."""
    assert len(ADDED_AFTER_STEP_9) == 1
    assert len(ADDED_TO_SOLUTIONS_AFTER_STEP_9) == 1
    came = set(after) - set(before)
    assert all(after[table] == [] for table in came), sorted(came)
    for row in after["subexercises"]:
        assert {name: row[name] for name in ADDED_AFTER_STEP_9} == ADDED_AFTER_STEP_9, row["id"]
    for row in after["solutions"]:
        added = {name: row[name] for name in ADDED_TO_SOLUTIONS_AFTER_STEP_9}
        assert added == ADDED_TO_SOLUTIONS_AFTER_STEP_9, row["id"]
    reduced = {table: rows for table, rows in after.items() if table not in came}
    reduced["subexercises"] = [
        {name: value for name, value in row.items() if name not in ADDED_AFTER_STEP_9}
        for row in after["subexercises"]
    ]
    reduced["solutions"] = [
        {name: value for name, value in row.items() if name not in ADDED_TO_SOLUTIONS_AFTER_STEP_9}
        for row in after["solutions"]
    ]
    return reduced


class TestExactlyTheCuratedMarksGo:
    def test_the_step_rewrites_the_curated_names_and_nothing_else(
        self, at_step_8: Datenbank
    ) -> None:
        before = every_row(at_step_8)

        ran = migriere(at_step_8, migrationen=UP_TO_STEP_9)

        assert [step.version for step in ran] == [9]
        assert pruefe_version(at_step_8, erwartet=9, migrationen=UP_TO_STEP_9) == 9
        assert_exactly_the_curated_marks_went(before, every_row(at_step_8))
        assert at_step_8.abfragen("PRAGMA foreign_key_check") == []

    def test_no_curated_name_begins_with_the_mark_afterwards_unless_it_was_typed(
        self, at_step_8: Datenbank
    ) -> None:
        migriere(at_step_8, migrationen=UP_TO_STEP_9)

        marked = [
            (str(row["id"]), str(row["source_file"]))
            for row in at_step_8.abfragen(
                "SELECT id, source_file FROM exercises "
                "WHERE origin = 'curated' AND substr(source_file, 1, 9) = 'curated: ' "
                "ORDER BY id"
            )
        ]
        # The one left is the title the operator typed, not the host's mark.
        assert marked == [("ex_cur_twice", "curated: Algebra")]


class TestADatabaseAtStep8:
    def test_does_not_start_until_it_is_migrated(self, at_step_8: Datenbank) -> None:
        with pytest.raises(DatenbankVersionError) as refusal:
            pruefe_version(at_step_8, erwartet=9, migrationen=UP_TO_STEP_9)

        assert "Fehlende Schritte: 9." in str(refusal.value)
        assert "python -m tools.datenbank migrieren" in str(refusal.value)
        assert lies_version(at_step_8.verbindung) == 8

    def test_the_command_takes_the_step_and_says_so(
        self, at_step_8: Datenbank, datenbankpfad: pathlib.Path
    ) -> None:
        from tools.datenbank.__main__ import EXIT_OK, main

        before = every_row(at_step_8)
        at_step_8.schliessen()
        lines: list[str] = []

        code = main(["--pfad", str(datenbankpfad), "migrieren"], schreiben=lines.append)

        assert code == EXIT_OK, lines
        assert f"  Migration 9: {SCHRITT_9.zweck}" in lines
        assert lines[-1].startswith("Schema 8 -> ")
        with verbinde(datenbankpfad, anlegen=False) as migrated:
            after = every_row(migrated)
        # The command runs every step this code knows. On the rows of this file
        # step 9 rewrites names; what the steps behind it add is taken out here
        # **and said**: tables that are empty, and columns of `subexercises` with
        # the one value every old row reads.
        assert_exactly_the_curated_marks_went(before, as_step_9_left_it(before, after))


class TestTheCheckCanTurnRed:
    def test_counter_probe_a_step_that_takes_uploaded_rows_along_is_red(
        self, at_step_8: Datenbank
    ) -> None:
        wrong = Migration(
            version=SCHRITT_9.version,
            zweck=SCHRITT_9.zweck,
            anweisungen=(
                "UPDATE exercises SET source_file = substr(source_file, 10) "
                "WHERE origin IN ('curated', 'upload') AND substr(source_file, 1, 9) = 'curated: '",
            ),
        )
        before = every_row(at_step_8)
        migriere(at_step_8, migrationen=(*BEFORE_STEP_9, wrong))

        with pytest.raises(AssertionError, match=r"ex_up_marked \(upload\)"):
            assert_exactly_the_curated_marks_went(before, every_row(at_step_8))

    def test_counter_probe_a_step_that_reads_the_mark_with_like_is_red(
        self, at_step_8: Datenbank
    ) -> None:
        """`LIKE` ignores ASCII case — the shouted name would lose its first nine
        characters. The reason the step compares with `=`.
        """
        wrong = Migration(
            version=SCHRITT_9.version,
            zweck=SCHRITT_9.zweck,
            anweisungen=(
                "UPDATE exercises SET source_file = substr(source_file, 10) "
                "WHERE origin = 'curated' AND source_file LIKE 'curated: %'",
            ),
        )
        before = every_row(at_step_8)
        migriere(at_step_8, migrationen=(*BEFORE_STEP_9, wrong))

        with pytest.raises(AssertionError, match=r"ex_cur_upper"):
            assert_exactly_the_curated_marks_went(before, every_row(at_step_8))
