"""**The two rows of the read-aloud voice go** — migration step 11 (order 56c).

> **Die Zeilen `tts.voice_id` und `tts.model_id` entfallen** (Migration, mit
> Sicherung vorher; ein einzelner Wert für alle Sprachen passt nicht zu „eine
> Stimme je Sprache“).
>
> — order 56c §1, quoted, not translated

Held here:

1. **Exactly the two rows go** — whatever they carried, set or empty.
2. **Nothing else moves.** Every other row of `config`, the rows next to them
   by name included, and every row of every other table stay as they were —
   compared row by row, table by table, the tables asked of the file.
3. **Why it is a step.** Left in the table, the two rows are "eine Einstellung,
   die niemand liest" — a finding of the configuration's own check, which the
   operator's start script stops on.
4. **A database at step 10 does not start** until it is migrated;
   `python -m tools.datenbank migrieren` takes the step and says so, and
   `konfiguration-anlegen` then lays down the one row that came in their place.

`TestTheCheckCanTurnRed` drives two wrong steps against the same comparison —
one that takes the rows along that begin alike, one that reads the keys with
`LIKE` — and demands that each fails.
"""

from __future__ import annotations

import pathlib
from typing import Any

import pytest

from app.oracle.tutor_voice import VOICE_REFRESH_ROW
from app.storage.datenbank import Datenbank, verbinde
from app.storage.konfiguration import (
    ZEILEN,
    Konfiguration,
    Zeilenbestand,
    lege_vorgaben_an,
)
from app.storage.migrationen import (
    MIGRATIONEN,
    SCHEMA_VERSION,
    SCHRITT_11,
    DatenbankVersionError,
    Migration,
    lies_version,
    migriere,
    pruefe_version,
)
from tests.conftest import JETZT
from tests.storage.test_curated_name_migration import every_row

MOMENT = "2026-10-05T12:00:00+00:00"

#: The steps before step 11, and up to and including it.
BEFORE_STEP_11 = tuple(step for step in MIGRATIONEN if step.version < SCHRITT_11.version)
UP_TO_STEP_11 = (*BEFORE_STEP_11, SCHRITT_11)

#: The two rows as `app/storage/konfiguration.py` declared them from order 54 to
#: order 56c — written out here, because the code that declared them is gone.
#: The values are the ones `OPEN-LOOPS.md` named as the way for Gate L.
VOICE_ROWS_OF_ORDER_54: tuple[tuple[Zeilenbestand, str], ...] = (
    (
        Zeilenbestand(
            key="tts.voice_id",
            value_type="str",
            vorgabe="",
            minimum=0,
            maximum=100,
            muster=r"^[A-Za-z0-9_-]*$",
            zweck="The ElevenLabs voice POST /api/tutor/tts reads with.",
        ),
        "n3uUs3fII4UVkhS41QlI",
    ),
    (
        Zeilenbestand(
            key="tts.model_id",
            value_type="str",
            vorgabe="",
            minimum=0,
            maximum=100,
            muster=r"^[A-Za-z0-9_.-]*$",
            zweck="The exact ElevenLabs text-to-speech model id.",
        ),
        "eleven_v4_turbo",
    ),
)

#: Rows no code ever declared, each **next to** one of the two by name. The step
#: compares the key with `=`: none of them is its business, and each stays.
NEIGHBOURS_BY_NAME = (
    "tts.voice_id.before",
    "tts.voice_idx",
    "xtts.voice_id",
    "TTS.VOICE_ID",
    "tts.model_id_old",
    "tts_model_id",
)


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert SCHRITT_11.version == 11 and SCHRITT_11 in MIGRATIONEN
    assert len(BEFORE_STEP_11) == 10 and BEFORE_STEP_11[-1].version == 10
    assert len(VOICE_ROWS_OF_ORDER_54) == 2
    assert len(NEIGHBOURS_BY_NAME) == 6
    assert not {row.key for row, _ in VOICE_ROWS_OF_ORDER_54} & set(ZEILEN)


def rows_of_order_54() -> dict[str, Zeilenbestand]:
    """The configuration as the code declared it **before** order 56c: today's
    rows without the one this order added, with the two it took out.
    """
    before = {key: row for key, row in ZEILEN.items() if key != VOICE_REFRESH_ROW}
    before.update({row.key: row for row, _ in VOICE_ROWS_OF_ORDER_54})
    return before


def lay_down_step_10(datenbank: Datenbank, *, voices_set: bool) -> None:
    migriere(datenbank, migrationen=BEFORE_STEP_11)
    assert lies_version(datenbank.verbindung) == 10
    created = lege_vorgaben_an(datenbank, jetzt=JETZT, bestand=rows_of_order_54())
    assert VOICE_REFRESH_ROW not in created and "tts.voice_id" in created
    if voices_set:
        for row, value in VOICE_ROWS_OF_ORDER_54:
            datenbank.ausfuehren(
                "UPDATE config SET value = ?, updated_at = ? WHERE key = ?",
                (value, MOMENT, row.key),
            )
    for key in NEIGHBOURS_BY_NAME:
        datenbank.ausfuehren(
            "INSERT INTO config (key, value, value_type, min, max, updated_at) "
            "VALUES (?, 'kept', 'str', 0, 100, ?)",
            (key, MOMENT),
        )
    # Rows in other tables, so that "nothing else moves" compares something.
    datenbank.ausfuehren(
        "INSERT INTO exercises (id, user_id, source_file, created_at, curated, origin) "
        "VALUES ('ex_a', NULL, 'blatt-1.pdf', ?, 0, 'upload')",
        (MOMENT,),
    )
    datenbank.ausfuehren(
        "INSERT INTO subexercises (id, exercise_id, ordinal, label, subexercise_md, "
        "ambiguity, symbol_classes, sol_counter, created_at) "
        "VALUES ('sub_a', 'ex_a', 1, 'a', 'Solve $x = 1$.', NULL, '[]', 0, ?)",
        (MOMENT,),
    )
    datenbank.ausfuehren(
        "INSERT INTO secrets (name, value, updated_at) VALUES ('TIH_ELEVENLABS_API_KEY', ?, ?)",
        ("never-a-real-key-56c", MOMENT),
    )


@pytest.fixture
def at_step_10(leere_datenbank: Datenbank) -> Datenbank:
    """A database from before order 56c, with the two rows **set**."""
    lay_down_step_10(leere_datenbank, voices_set=True)
    return leere_datenbank


def assert_exactly_the_two_voice_rows_went(
    before: dict[str, list[dict[str, Any]]], after: dict[str, list[dict[str, Any]]]
) -> None:
    assert set(after) == set(before), "a table came or went"
    assert len(before["config"]) >= 30 + len(NEIGHBOURS_BY_NAME)
    assert len(before["exercises"]) == len(before["subexercises"]) == len(before["secrets"]) == 1
    for table, rows in before.items():
        if table != "config":
            assert after[table] == rows, f"{table}: a row changed"
    gone = {row.key for row, _ in VOICE_ROWS_OF_ORDER_54}
    assert gone <= {row["key"] for row in before["config"]}, "the rows were never there"
    expected = [row for row in before["config"] if row["key"] not in gone]
    missing = sorted({row["key"] for row in expected} - {row["key"] for row in after["config"]})
    assert not missing, f"rows that should have stayed went: {missing}"
    left = sorted(gone & {row["key"] for row in after["config"]})
    assert not left, f"rows that should have gone stayed: {left}"
    assert after["config"] == expected, "a row of config that stayed was changed"


class TestExactlyTheTwoRowsGo:
    def test_the_step_takes_the_two_rows_and_nothing_else(self, at_step_10: Datenbank) -> None:
        before = every_row(at_step_10)

        ran = migriere(at_step_10, migrationen=UP_TO_STEP_11)

        assert [step.version for step in ran] == [11]
        assert pruefe_version(at_step_10, erwartet=11, migrationen=UP_TO_STEP_11) == 11
        assert_exactly_the_two_voice_rows_went(before, every_row(at_step_10))
        assert at_step_10.abfragen("PRAGMA foreign_key_check") == []

    def test_rows_that_were_never_set_go_the_same_way(self, leere_datenbank: Datenbank) -> None:
        """The state of Lino's instance on 2026-10-09: both rows there and empty."""
        lay_down_step_10(leere_datenbank, voices_set=False)
        before = every_row(leere_datenbank)
        assert {row["key"]: row["value"] for row in before["config"]}["tts.voice_id"] == ""

        migriere(leere_datenbank, migrationen=UP_TO_STEP_11)

        assert_exactly_the_two_voice_rows_went(before, every_row(leere_datenbank))

    def test_a_table_without_the_two_rows_is_migrated_without_a_word(
        self, leere_datenbank: Datenbank
    ) -> None:
        """Somebody took them out by hand, or the table was never filled: the
        step finds nothing to delete, and that is not an error.
        """
        migriere(leere_datenbank, migrationen=BEFORE_STEP_11)
        before = every_row(leere_datenbank)

        ran = migriere(leere_datenbank, migrationen=UP_TO_STEP_11)

        assert [step.version for step in ran] == [11]
        assert every_row(leere_datenbank) == before

    def test_a_fresh_database_never_has_the_rows(self, leere_datenbank: Datenbank) -> None:
        assert SCHRITT_11.version <= SCHEMA_VERSION

        migriere(leere_datenbank)
        created = lege_vorgaben_an(leere_datenbank, jetzt=JETZT)

        assert sorted(created) == sorted(ZEILEN)
        assert VOICE_REFRESH_ROW in created
        assert not {"tts.voice_id", "tts.model_id"} & set(created)
        assert Konfiguration(leere_datenbank).verstoesse() == []


class TestWhyItIsAStep:
    def test_left_in_the_table_the_two_rows_are_a_finding(self, at_step_10: Datenbank) -> None:
        """What the host's own check says about a table from before order 56c —
        the reason the rows cannot simply be left where they are.
        """
        for key in NEIGHBOURS_BY_NAME:
            at_step_10.ausfuehren("DELETE FROM config WHERE key = ?", (key,))

        findings = Konfiguration(at_step_10).verstoesse()

        assert len(findings) == 3
        assert sum("ist dem Code unbekannt" in finding for finding in findings) == 2
        assert any("'tts.voice_id'" in finding for finding in findings)
        assert any("'tts.model_id'" in finding for finding in findings)
        assert f"config-Zeile {VOICE_REFRESH_ROW!r} fehlt." in findings

    def test_after_the_step_and_konfiguration_anlegen_the_table_holds(
        self, at_step_10: Datenbank
    ) -> None:
        for key in NEIGHBOURS_BY_NAME:
            at_step_10.ausfuehren("DELETE FROM config WHERE key = ?", (key,))

        migriere(at_step_10)
        after_the_step = Konfiguration(at_step_10).verstoesse()
        created = lege_vorgaben_an(at_step_10, jetzt=JETZT)

        assert after_the_step == [f"config-Zeile {VOICE_REFRESH_ROW!r} fehlt."]
        assert created == [VOICE_REFRESH_ROW]
        assert Konfiguration(at_step_10).verstoesse() == []
        assert Konfiguration(at_step_10).ganzzahl(VOICE_REFRESH_ROW) == 300


class TestADatabaseAtStep10:
    def test_does_not_start_until_it_is_migrated(self, at_step_10: Datenbank) -> None:
        with pytest.raises(DatenbankVersionError) as refusal:
            pruefe_version(at_step_10)

        # Every step from 11 to the code's version is missing — since order
        # W1-02 that is 11 and 12, and since modules B and C were removed 13 too.
        missing = ", ".join(str(version) for version in range(11, SCHEMA_VERSION + 1))
        assert f"Fehlende Schritte: {missing}." in str(refusal.value)
        assert "python -m tools.datenbank migrieren" in str(refusal.value)
        assert lies_version(at_step_10.verbindung) == 10

    def test_the_command_takes_the_step_and_says_so(
        self, at_step_10: Datenbank, datenbankpfad: pathlib.Path
    ) -> None:
        from tools.datenbank.__main__ import EXIT_OK, main

        before = every_row(at_step_10)
        at_step_10.schliessen()
        lines: list[str] = []

        code = main(["--pfad", str(datenbankpfad), "migrieren"], schreiben=lines.append)

        assert code == EXIT_OK, lines
        assert f"  Migration 11: {SCHRITT_11.zweck}" in lines
        assert lines[-1] == f"Schema 10 -> {SCHEMA_VERSION}."
        with verbinde(datenbankpfad, anlegen=False) as migrated:
            assert_exactly_the_two_voice_rows_went(before, every_row(migrated))


class TestTheCheckCanTurnRed:
    def test_counter_probe_a_step_that_takes_every_tts_row_is_red(
        self, at_step_10: Datenbank
    ) -> None:
        wrong = Migration(
            version=SCHRITT_11.version,
            zweck=SCHRITT_11.zweck,
            anweisungen=("DELETE FROM config WHERE key LIKE 'tts.%'",),
        )
        before = every_row(at_step_10)
        migriere(at_step_10, migrationen=(*BEFORE_STEP_11, wrong))

        with pytest.raises(AssertionError, match=r"tts\.max_characters"):
            assert_exactly_the_two_voice_rows_went(before, every_row(at_step_10))

    def test_counter_probe_a_step_that_reads_the_keys_with_like_is_red(
        self, at_step_10: Datenbank
    ) -> None:
        """`LIKE` ignores ASCII case and reads `_` as "any character" — the
        reason the step compares with `=`.
        """
        wrong = Migration(
            version=SCHRITT_11.version,
            zweck=SCHRITT_11.zweck,
            anweisungen=(
                "DELETE FROM config WHERE key LIKE 'tts.voice_id' OR key LIKE 'tts.model_id'",
            ),
        )
        before = every_row(at_step_10)
        migriere(at_step_10, migrationen=(*BEFORE_STEP_11, wrong))

        with pytest.raises(AssertionError, match=r"TTS\.VOICE_ID"):
            assert_exactly_the_two_voice_rows_went(before, every_row(at_step_10))

    def test_counter_probe_a_step_that_deletes_nothing_is_red(self, at_step_10: Datenbank) -> None:
        wrong = Migration(version=SCHRITT_11.version, zweck=SCHRITT_11.zweck, anweisungen=())
        before = every_row(at_step_10)
        migriere(at_step_10, migrationen=(*BEFORE_STEP_11, wrong))

        with pytest.raises(AssertionError, match=r"should have gone stayed"):
            assert_exactly_the_two_voice_rows_went(before, every_row(at_step_10))
