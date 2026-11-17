"""**`exercises.origin`** — migration step 8 (order 54 §1).

> Führe eine Herkunftsangabe des Blattes ein (hochgeladen / kuratiert /
> Markdown), die der Konsolenkatalog anzeigt.
>
> — order 54 §1, quoted, not translated

Held here:

1. **The `CHECK` holds in both directions** — the three origins are accepted and
   a fourth is refused **by the database**, not by Python; and the code's set is
   asked of the database instead of being compared with a second literal.
2. **The step loses nothing.** A database at step 7 — curated and uploaded
   sheets, subexercises, versions — is migrated: every row and every value stays,
   the curated sheets read `curated`, every other `upload`.
3. **`curated` and `origin` agree on every row**, after the migration and after
   each of the three writers.
4. **A database at step 7 does not start** until it is migrated.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import Any

import pytest

from app.storage.datenbank import Datenbank
from app.storage.inhalte import (
    SHEET_FROM_MARKDOWN,
    SHEET_ORIGINS,
    CuratedPart,
    CuratedSheet,
    Inhalte,
    MarkdownPart,
    MarkdownSheet,
)
from app.storage.migrationen import (
    MIGRATIONEN,
    SCHEMA_VERSION,
    SCHRITT_8,
    DatenbankVersionError,
    lies_version,
    migriere,
    pruefe_version,
)

NOW = "2026-09-26T10:00:00+00:00"
JETZT = datetime(2026, 9, 26, 10, 0, tzinfo=UTC)

#: The steps before step 8.
BEFORE_STEP_8 = tuple(step for step in MIGRATIONEN if step.version < SCHRITT_8.version)

#: The steps up to and including step 8 — so that the proof of step 8 stays a
#: proof of step 8. Step 9 (order 54a) rewrites the curated names on top of it;
#: `tests/storage/test_curated_name_migration.py` holds that step.
UP_TO_STEP_8 = tuple(step for step in MIGRATIONEN if step.version <= SCHRITT_8.version)

#: Sheets of a database at step 7: `(id, source_file, curated)`.
SHEETS_AT_STEP_7 = (
    ("ex_up", "blatt-1.pdf", 0),
    ("ex_cur", "curated: Kurs 11b", 1),
    ("ex_up2", "sheet 'two'.png", 0),
)

#: Values that are not an origin — each must be refused by the database.
NOT_AN_ORIGIN = ("hochgeladen", "Markdown", "curated ", "", "vision")


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(BEFORE_STEP_8) == 7 and BEFORE_STEP_8[-1].version == 7
    assert len(SHEETS_AT_STEP_7) == 3
    assert len(NOT_AN_ORIGIN) == 5
    assert len(SHEET_ORIGINS) == 3
    assert len(UP_TO_STEP_8) == 8 and UP_TO_STEP_8[-1] is SCHRITT_8
    assert SCHRITT_8.version == 8 and SCHRITT_8.version <= SCHEMA_VERSION


def insert_sheet(datenbank: Datenbank, sheet_id: str, origin: str, curated: int = 0) -> None:
    datenbank.ausfuehren(
        "INSERT INTO exercises (id, user_id, source_file, created_at, curated, origin) "
        "VALUES (?, NULL, 'x', ?, ?, ?)",
        (sheet_id, NOW, curated, origin),
    )


class TestTheCheckHolds:
    def test_the_three_origins_are_accepted(self, datenbank: Datenbank) -> None:
        for index, origin in enumerate(SHEET_ORIGINS):
            insert_sheet(datenbank, f"ex_ok_{index}", origin, int(origin == "curated"))

        stored = {str(row["origin"]) for row in datenbank.abfragen("SELECT origin FROM exercises")}
        assert stored == set(SHEET_ORIGINS)

    @pytest.mark.parametrize("value", NOT_AN_ORIGIN)
    def test_a_fourth_value_is_refused_by_the_database(
        self, datenbank: Datenbank, value: str
    ) -> None:
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            insert_sheet(datenbank, "ex_no", value)

    def test_the_code_names_exactly_what_the_database_accepts(self, datenbank: Datenbank) -> None:
        """Asked of the database, not read off a second literal (the rule of order 46)."""
        candidates = (*SHEET_ORIGINS, *NOT_AN_ORIGIN)
        accepted: set[str] = set()
        for index, value in enumerate(candidates):
            try:
                insert_sheet(datenbank, f"ex_probe_{index}", value)
            except sqlite3.IntegrityError:
                continue
            accepted.add(value)

        assert accepted == set(SHEET_ORIGINS)

    def test_a_row_written_without_an_origin_reads_upload(self, datenbank: Datenbank) -> None:
        """The column's default — what module A's writer relies on."""
        datenbank.ausfuehren(
            "INSERT INTO exercises (id, user_id, source_file, created_at) "
            "VALUES ('ex_plain', NULL, 'blatt.png', ?)",
            (NOW,),
        )

        row = datenbank.eine_zeile("SELECT origin FROM exercises WHERE id = 'ex_plain'")
        assert row is not None and row["origin"] == "upload"


def all_rows(datenbank: Datenbank, table: str) -> dict[str, dict[str, Any]]:
    return {
        str(row["id"]): dict(row)
        for row in datenbank.abfragen(f"SELECT * FROM {table} ORDER BY id")  # noqa: S608 - names of this file
    }


@pytest.fixture
def at_step_7(leere_datenbank: Datenbank) -> Datenbank:
    """A database migrated to step 7, with curated and uploaded sheets on it."""
    migriere(leere_datenbank, migrationen=BEFORE_STEP_8)
    for sheet_id, source_file, curated in SHEETS_AT_STEP_7:
        leere_datenbank.ausfuehren(
            "INSERT INTO exercises (id, user_id, source_file, created_at, curated) "
            "VALUES (?, NULL, ?, ?, ?)",
            (sheet_id, source_file, NOW, curated),
        )
        leere_datenbank.ausfuehren(
            "INSERT INTO subexercises (id, exercise_id, ordinal, label, subexercise_md, "
            "ambiguity, symbol_classes, sol_counter, created_at) "
            "VALUES (?, ?, 1, 'a', 'Solve $x = 1$.', NULL, '[]', 0, ?)",
            (f"sub_{sheet_id}", sheet_id, NOW),
        )
    return leere_datenbank


class TestTheStepLosesNothing:
    def test_every_row_and_value_stays_and_the_origin_is_carried_over(
        self, at_step_7: Datenbank
    ) -> None:
        before = {table: all_rows(at_step_7, table) for table in ("exercises", "subexercises")}
        assert len(before["exercises"]) == len(SHEETS_AT_STEP_7)

        ran = migriere(at_step_7, migrationen=UP_TO_STEP_8)

        assert [step.version for step in ran] == [8]
        assert pruefe_version(at_step_7, erwartet=8, migrationen=UP_TO_STEP_8) == 8
        after = {table: all_rows(at_step_7, table) for table in ("exercises", "subexercises")}
        assert after["subexercises"] == before["subexercises"]
        assert set(after["exercises"]) == set(before["exercises"])
        for sheet_id, row in before["exercises"].items():
            kept = dict(after["exercises"][sheet_id])
            origin = kept.pop("origin")
            assert kept == row, f"{sheet_id}: a value changed"
            assert origin == ("curated" if row["curated"] else "upload"), sheet_id
        assert at_step_7.abfragen("PRAGMA foreign_key_check") == []

    def test_a_database_at_step_7_does_not_start_until_it_is_migrated(
        self, at_step_7: Datenbank
    ) -> None:
        with pytest.raises(DatenbankVersionError) as refusal:
            pruefe_version(at_step_7)

        assert "Fehlende Schritte: 8" in str(refusal.value)
        assert "python -m tools.datenbank migrieren" in str(refusal.value)
        assert lies_version(at_step_7.verbindung) == 7


def disagreements(datenbank: Datenbank) -> list[str]:
    return [
        str(row["id"])
        for row in datenbank.abfragen(
            "SELECT id FROM exercises WHERE (origin = 'curated') != (curated = 1)"
        )
    ]


class TestCuratedAndOriginAgree:
    def test_after_the_migration_and_after_every_writer(self, at_step_7: Datenbank) -> None:
        migriere(at_step_7)
        inhalte = Inhalte(at_step_7)

        inhalte.lege_aufgabe_an(aufgabe_id="ex_new_upload", source_file="b.png", jetzt=JETZT)
        inhalte.create_curated_exercises(
            [
                CuratedSheet(
                    exercise_id="ex_new_curated",
                    source_file="curated: new",
                    parts=(
                        CuratedPart(
                            subexercise_id="sub_new_curated",
                            solution_id="sol_new_curated",
                            label="a",
                            subexercise_md="x",
                            solution_md="y",
                        ),
                    ),
                )
            ],
            jetzt=JETZT,
        )
        inhalte.create_markdown_exercise(
            MarkdownSheet(
                exercise_id="ex_new_markdown",
                source_file="markdown input",
                parts=(MarkdownPart(subexercise_id="sub_new_md", label="1", subexercise_md="z"),),
            ),
            jetzt=JETZT,
        )

        origins = {
            sheet_id: (aufgabe.origin, aufgabe.curated)
            for sheet_id in ("ex_new_upload", "ex_new_curated", "ex_new_markdown")
            if (aufgabe := inhalte.aufgabe(sheet_id)) is not None
        }
        assert origins == {
            "ex_new_upload": ("upload", False),
            "ex_new_curated": ("curated", True),
            "ex_new_markdown": (SHEET_FROM_MARKDOWN, False),
        }
        assert disagreements(at_step_7) == []

    def test_the_agreement_check_can_turn_red(self, datenbank: Datenbank) -> None:
        """Its counter-probe: a row where the two say different things is named."""
        insert_sheet(datenbank, "ex_liar", "upload", curated=1)

        assert disagreements(datenbank) == ["ex_liar"]
