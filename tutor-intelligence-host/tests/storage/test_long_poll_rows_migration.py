"""**The two rows of the long poll go** — migration step 13 (the removal of modules B and C).

`GET /get-solution/{subexerciseId}` held a request open while module B solved,
and two configuration rows bounded how many such requests were open at once.
The route reads the store now; the rows bound nothing, and step 13 deletes them.

Held here:

1. **Exactly the two rows go** — set by hand or at their defaults.
2. **Nothing else moves.** Every other row of `config` — the two rows of the
   voice mode's reply wait among them —, and every row of every other table:
   the runs of modules B and C, their versions with the origins `solver` and
   `reconsult`, the prompt versions of modules b and c they point at.
3. **A database at step 12 does not start** until it is migrated;
   `python -m tools.datenbank migrieren` takes the step and says so, and
   `stand --strict` holds afterwards.
4. **Old data stays readable.** The console's catalog, run list and run view
   show the runs, versions and prompts of modules B and C without an error.
5. **Fresh and migrated carry the same rows.**

**How a database at step 12 is built.** Step 13 is one `DELETE`; a database at
step 12 differs from one at 13 by the two rows and by `user_version`. The suite's
set-up database (`eingerichteter_pfad`, at the code's version) with the two rows
put back and `user_version = 12` is therefore one — and it carries everything
else a real one carries: the symbol catalog, module A's prompt, every row.

`TestTheCheckCanTurnRed` drives wrong steps against the same comparison and
demands that each fails.
"""

from __future__ import annotations

import pathlib
from collections.abc import Iterator
from typing import Any

import pytest

from app.storage.datenbank import Datenbank, verbinde
from app.storage.konfiguration import ZEILEN, Konfiguration, Zeilenbestand, lege_vorgaben_an
from app.storage.migrationen import (
    MIGRATIONEN,
    SCHEMA_VERSION,
    SCHRITT_13,
    DatenbankVersionError,
    Migration,
    lies_version,
    migriere,
    pruefe_version,
)
from tests.conftest import JETZT
from tests.storage.test_curated_name_migration import every_row

MOMENT = "2026-11-20T12:00:00+00:00"

#: The steps before step 13.
BEFORE_STEP_13 = tuple(step for step in MIGRATIONEN if step.version < SCHRITT_13.version)

#: The two rows as `app/storage/konfiguration.py` declared them until modules B
#: and C were removed — written out here, because the code that declared them is
#: gone — and a value an operator could have set by hand.
LONG_POLL_ROWS_OF_STEP_12: tuple[tuple[Zeilenbestand, str], ...] = (
    (
        Zeilenbestand(
            key="max_concurrent_long_polls",
            value_type="int",
            vorgabe="64",
            minimum=1,
            maximum=4096,
            zweck="Gleichzeitig offene Long-Polls insgesamt.",
        ),
        "128",
    ),
    (
        Zeilenbestand(
            key="max_concurrent_long_polls_per_user",
            value_type="int",
            vorgabe="4",
            minimum=1,
            maximum=64,
            zweck="Gleichzeitig offene Long-Polls je Nutzer.",
        ),
        "8",
    ),
)

#: The two rows that keep the words of the long poll in their names and stay:
#: the parts of `voiceReplyWaitSeconds`.
ROWS_THAT_STAY = ("solution_wait_seconds", "long_poll_zuschlag_seconds")

#: Rows no code ever declared, each **next to** one of the two by name — or by
#: what `LIKE` reads into a name. The step compares the key with `=`: none of
#: them is its business, and each stays.
LONG_POLL_NEIGHBOURS = (
    "max_concurrent_long_polls.before",
    "max_concurrent_long_polls_per_user_old",
    "MAX_CONCURRENT_LONG_POLLS",
    "maxXconcurrent_long_polls",
)

#: The data of modules B and C a database from before their removal holds: one
#: sheet, one subexercise, a version of each old origin, a run of each module,
#: and the prompt version each run points at.
OLD_SHEET = "ex_before_the_cut"
OLD_SUBEXERCISE = "sub_before_the_cut"
OLD_PROMPTS = (
    ("oracle-loesung-v1", "b", "OLD PROMPT OF MODULE B, as it stood before the cut."),
    ("oracle-rueckfrage-v1", "c", "OLD PROMPT OF MODULE C, as it stood before the cut."),
)
OLD_VERSIONS = (("sol_old_1", 1, "solver"), ("sol_old_2", 2, "reconsult"))
OLD_RUNS = (
    ("run_old_b", "b", "sol_old_1", "oracle-loesung-v1", "req-old-b"),
    ("run_old_c", "c", "sol_old_2", "oracle-rueckfrage-v1", "req-old-c"),
)


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert SCHRITT_13.version == 13 and SCHRITT_13 in MIGRATIONEN
    assert len(BEFORE_STEP_13) == 12 and BEFORE_STEP_13[-1].version == 12
    assert len(LONG_POLL_ROWS_OF_STEP_12) == 2
    assert len(ROWS_THAT_STAY) == 2 and set(ROWS_THAT_STAY) <= set(ZEILEN)
    assert len(LONG_POLL_NEIGHBOURS) == 4
    assert len(OLD_PROMPTS) == 2
    assert len(OLD_VERSIONS) == 2
    assert len(OLD_RUNS) == 2
    assert not {row.key for row, _ in LONG_POLL_ROWS_OF_STEP_12} & set(ZEILEN)


def put_back_step_12(datenbank: Datenbank, *, set_by_hand: bool, neighbours: bool) -> None:
    """A set-up database turned into one at step 12, with the data of B and C."""
    assert lies_version(datenbank.verbindung) == SCHEMA_VERSION == 13
    created = lege_vorgaben_an(
        datenbank,
        jetzt=JETZT,
        bestand={row.key: row for row, _ in LONG_POLL_ROWS_OF_STEP_12},
    )
    assert sorted(created) == sorted(row.key for row, _ in LONG_POLL_ROWS_OF_STEP_12)
    if set_by_hand:
        for row, value in LONG_POLL_ROWS_OF_STEP_12:
            datenbank.ausfuehren(
                "UPDATE config SET value = ?, updated_at = ? WHERE key = ?",
                (value, MOMENT, row.key),
            )
    if neighbours:
        for key in LONG_POLL_NEIGHBOURS:
            datenbank.ausfuehren(
                "INSERT INTO config (key, value, value_type, min, max, updated_at) "
                "VALUES (?, '1', 'int', 1, 10, ?)",
                (key, MOMENT),
            )
    lay_down_the_data_of_b_and_c(datenbank)
    datenbank.verbindung.execute("PRAGMA user_version = 12")


def lay_down_the_data_of_b_and_c(datenbank: Datenbank) -> None:
    """Rows as modules B and C left them — written with SQL, as a database from
    another time holds them; no write path of today's host is asked."""
    import hashlib

    datenbank.ausfuehren(
        "INSERT INTO exercises (id, user_id, source_file, created_at, curated, origin) "
        "VALUES (?, NULL, 'blatt-vor-dem-schnitt.png', ?, 0, 'upload')",
        (OLD_SHEET, MOMENT),
    )
    datenbank.ausfuehren(
        "INSERT INTO subexercises (id, exercise_id, ordinal, label, subexercise_md, "
        "ambiguity, symbol_classes, sol_counter, created_at) "
        "VALUES (?, ?, 1, 'a', 'Solve $x + 1 = 3$.', NULL, "
        "'[\"zahlen-und-rechenoperationen\"]', 2, ?)",
        (OLD_SUBEXERCISE, OLD_SHEET, MOMENT),
    )
    datenbank.ausfuehren("DELETE FROM prompts WHERE module IN ('b', 'c')")
    for prompt_id, module, text in OLD_PROMPTS:
        datenbank.ausfuehren(
            "INSERT INTO prompts (id, module, version, text, hash, active, created_at) "
            "VALUES (?, ?, 1, ?, ?, 1, ?)",
            (prompt_id, module, text, hashlib.sha256(text.encode()).hexdigest(), MOMENT),
        )
    for solution_id, version, origin in OLD_VERSIONS:
        datenbank.ausfuehren(
            "INSERT INTO solutions (id, subexercise_id, version, solution_md, solution_json, "
            "origin, created_at, sub_conversation_id) VALUES (?, ?, ?, ?, NULL, ?, ?, NULL)",
            (solution_id, OLD_SUBEXERCISE, version, f"$x = 2$ ({origin})", origin, MOMENT),
        )
    hashes = {
        prompt_id: hashlib.sha256(text.encode()).hexdigest() for prompt_id, _, text in OLD_PROMPTS
    }
    for run_id, module, solution_id, prompt_id, request_id in OLD_RUNS:
        datenbank.ausfuehren(
            "INSERT INTO runs (id, module, subexercise_id, solution_id, prompt_id, "
            "prompt_version, prompt_hash, model_id, request_blocks, raw_response, parsed_ok, "
            "usage, duration_ms, error, created_at, notes, user_id, request_id, exercise_id) "
            "VALUES (?, ?, ?, ?, ?, 1, ?, 'model-before-the-cut', '[]', '{}', 1, "
            "'{\"input_tokens\": 1200, \"output_tokens\": 800}', 1500.0, NULL, ?, NULL, NULL, "
            "?, ?)",
            (
                run_id,
                module,
                OLD_SUBEXERCISE,
                solution_id,
                prompt_id,
                hashes[prompt_id],
                MOMENT,
                request_id,
                OLD_SHEET,
            ),
        )


@pytest.fixture
def at_step_12(eingerichteter_pfad: pathlib.Path) -> Iterator[Datenbank]:
    """A database at step 12: the two rows set by hand, neighbours by name, and
    the data of modules B and C."""
    with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
        put_back_step_12(datenbank, set_by_hand=True, neighbours=True)
        yield datenbank


def assert_exactly_the_two_rows_went(
    before: dict[str, list[dict[str, Any]]], after: dict[str, list[dict[str, Any]]]
) -> None:
    assert set(after) == set(before), "a table came or went"
    assert len(before["config"]) >= len(ZEILEN) + 2
    assert len(before["runs"]) >= len(OLD_RUNS) and len(before["prompts"]) >= len(OLD_PROMPTS)
    for table, rows in before.items():
        if table != "config":
            assert after[table] == rows, f"{table}: a row changed"
    gone = {row.key for row, _ in LONG_POLL_ROWS_OF_STEP_12}
    assert gone <= {row["key"] for row in before["config"]}, "the rows were never there"
    expected = [row for row in before["config"] if row["key"] not in gone]
    missing = sorted({row["key"] for row in expected} - {row["key"] for row in after["config"]})
    assert not missing, f"rows that should have stayed went: {missing}"
    left = sorted(gone & {row["key"] for row in after["config"]})
    assert not left, f"rows that should have gone stayed: {left}"
    assert after["config"] == expected, "a row of config that stayed was changed"


class TestExactlyTheTwoRowsGo:
    def test_the_step_takes_the_two_rows_and_nothing_else(self, at_step_12: Datenbank) -> None:
        before = every_row(at_step_12)

        ran = migriere(at_step_12)

        assert [step.version for step in ran] == [13]
        assert pruefe_version(at_step_12) == 13
        assert_exactly_the_two_rows_went(before, every_row(at_step_12))
        assert at_step_12.abfragen("PRAGMA foreign_key_check") == []

    def test_the_rows_of_the_reply_wait_and_the_old_data_stay(
        self, at_step_12: Datenbank
    ) -> None:
        """Named once more, so that "nothing else moves" is not only an equality."""
        migriere(at_step_12)

        keys = {str(row["key"]) for row in at_step_12.abfragen("SELECT key FROM config")}
        assert set(ROWS_THAT_STAY) <= keys
        origins = [
            str(row["origin"])
            for row in at_step_12.abfragen(
                "SELECT origin FROM solutions WHERE subexercise_id = ? ORDER BY version",
                (OLD_SUBEXERCISE,),
            )
        ]
        assert origins == ["solver", "reconsult"]
        modules = {
            str(row["module"]) for row in at_step_12.abfragen("SELECT module FROM prompts")
        }
        assert {"b", "c"} <= modules
        assert {
            str(row["id"]) for row in at_step_12.abfragen("SELECT id FROM runs")
        } >= {run_id for run_id, *_ in OLD_RUNS}

    def test_rows_at_their_defaults_go_the_same_way(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            put_back_step_12(datenbank, set_by_hand=False, neighbours=False)
            before = every_row(datenbank)

            migriere(datenbank)

            assert_exactly_the_two_rows_went(before, every_row(datenbank))

    def test_a_table_without_the_two_rows_is_migrated_without_a_word(
        self, leere_datenbank: Datenbank
    ) -> None:
        """Somebody took them out by hand, or the table was never filled: the
        step finds nothing to delete, and that is not an error.
        """
        migriere(leere_datenbank, migrationen=BEFORE_STEP_13)
        before = every_row(leere_datenbank)

        ran = migriere(leere_datenbank)

        assert [step.version for step in ran] == [13]
        assert every_row(leere_datenbank) == before


class TestFreshAndMigratedAreTheSame:
    def test_a_fresh_database_never_has_the_rows(self, leere_datenbank: Datenbank) -> None:
        migriere(leere_datenbank)
        created = lege_vorgaben_an(leere_datenbank, jetzt=JETZT)

        assert sorted(created) == sorted(ZEILEN)
        assert not {row.key for row, _ in LONG_POLL_ROWS_OF_STEP_12} & set(created)
        assert Konfiguration(leere_datenbank).verstoesse() == []

    def test_fresh_and_migrated_carry_the_same_configuration_rows(
        self, eingerichteter_pfad: pathlib.Path, leere_datenbank: Datenbank
    ) -> None:
        """Row for row — key, value, type and range —, apart from the time a
        row was written."""
        migriere(leere_datenbank)
        lege_vorgaben_an(leere_datenbank, jetzt=JETZT)
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            put_back_step_12(datenbank, set_by_hand=True, neighbours=False)
            migriere(datenbank)
            migrated = configuration_of(datenbank)

        fresh = configuration_of(leere_datenbank)
        assert len(fresh) == len(ZEILEN)
        assert migrated == fresh


def configuration_of(datenbank: Datenbank) -> list[tuple[Any, ...]]:
    return [
        (row["key"], row["value"], row["value_type"], row["min"], row["max"])
        for row in datenbank.abfragen(
            "SELECT key, value, value_type, min, max FROM config ORDER BY key"
        )
    ]


class TestWhyItIsAStep:
    def test_left_in_the_table_the_two_rows_are_a_finding(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """What the host's own check says about a table from before the cut —
        the reason the rows cannot simply be left where they are.
        """
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            put_back_step_12(datenbank, set_by_hand=True, neighbours=False)
            findings = Konfiguration(datenbank).verstoesse()

        assert len(findings) == 2
        assert all("ist dem Code unbekannt" in finding for finding in findings)
        assert any("'max_concurrent_long_polls'" in finding for finding in findings)
        assert any("'max_concurrent_long_polls_per_user'" in finding for finding in findings)


class TestADatabaseAtStep12:
    @pytest.fixture
    def path_at_step_12(self, eingerichteter_pfad: pathlib.Path) -> pathlib.Path:
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            put_back_step_12(datenbank, set_by_hand=True, neighbours=False)
        return eingerichteter_pfad

    def test_does_not_start_until_it_is_migrated(self, path_at_step_12: pathlib.Path) -> None:
        with (
            verbinde(path_at_step_12, anlegen=False) as datenbank,
            pytest.raises(DatenbankVersionError) as refusal,
        ):
            pruefe_version(datenbank)

        assert "Fehlende Schritte: 13." in str(refusal.value)
        assert "python -m tools.datenbank migrieren" in str(refusal.value)

    def test_the_command_takes_the_step_and_stand_strict_holds(
        self, path_at_step_12: pathlib.Path
    ) -> None:
        """`start.sh` runs exactly these: `migrieren`, then `stand --strict`."""
        from tools.datenbank.__main__ import EXIT_OK, main

        lines: list[str] = []
        code = main(["--pfad", str(path_at_step_12), "migrieren"], schreiben=lines.append)
        assert code == EXIT_OK, lines
        assert f"  Migration 13: {SCHRITT_13.zweck}" in lines
        assert lines[-1] == "Schema 12 -> 13."

        stand: list[str] = []
        code = main(["--pfad", str(path_at_step_12), "stand", "--strict"], schreiben=stand.append)
        assert code == EXIT_OK, stand

    async def test_the_console_shows_the_old_data_without_an_error(
        self, path_at_step_12: pathlib.Path
    ) -> None:
        """Catalog, run list and run view — the three places a run of module B
        or C and its version are read."""
        from app.main import create_app
        from tests.admin_support import admin_door, admin_settings, key_headers
        from tests.conftest import run_lifespan

        with verbinde(path_at_step_12, anlegen=False) as datenbank:
            migriere(datenbank)
        app = create_app(admin_settings(path_at_step_12))
        async with run_lifespan(app), admin_door(app) as door:
            catalog = await door.get("/admin/api/catalog?limit=200", headers=key_headers())
            runs = await door.get("/admin/api/runs", headers=key_headers())
            views = {
                run_id: await door.get(f"/admin/api/runs/{run_id}", headers=key_headers())
                for run_id, *_ in OLD_RUNS
            }

        assert catalog.status_code == runs.status_code == 200
        [sheet] = [entry for entry in catalog.json()["sheets"] if entry["exerciseId"] == OLD_SHEET]
        [part] = sheet["subexercises"]
        assert [(version["version"], version["origin"]) for version in part["versions"]] == [
            (1, "solver"),
            (2, "reconsult"),
        ]
        assert set(part["costs"]) == {"b", "c"}
        listed = {entry["runId"]: entry for entry in runs.json()["runs"]}
        assert {run_id for run_id, *_ in OLD_RUNS} <= set(listed)
        for run_id, module, _, prompt_id, request_id in OLD_RUNS:
            view = views[run_id]
            assert view.status_code == 200, view.text[:300]
            assert (view.json()["module"], view.json()["promptId"]) == (module, prompt_id)
            assert view.json()["requestId"] == request_id


class TestTheCheckCanTurnRed:
    def test_counter_probe_a_step_that_takes_every_name_that_begins_alike_is_red(
        self, at_step_12: Datenbank
    ) -> None:
        wrong = Migration(
            version=SCHRITT_13.version,
            zweck=SCHRITT_13.zweck,
            anweisungen=("DELETE FROM config WHERE key LIKE 'max_concurrent_long_polls%'",),
        )
        before = every_row(at_step_12)
        migriere(at_step_12, migrationen=(*BEFORE_STEP_13, wrong))

        with pytest.raises(AssertionError, match=r"max_concurrent_long_polls\.before"):
            assert_exactly_the_two_rows_went(before, every_row(at_step_12))

    def test_counter_probe_a_step_that_reads_the_keys_with_like_is_red(
        self, at_step_12: Datenbank
    ) -> None:
        """`LIKE` ignores ASCII case and reads `_` as "any character" — the
        reason the step compares with `=`.
        """
        wrong = Migration(
            version=SCHRITT_13.version,
            zweck=SCHRITT_13.zweck,
            anweisungen=(
                "DELETE FROM config WHERE key LIKE 'max_concurrent_long_polls' "
                "OR key LIKE 'max_concurrent_long_polls_per_user'",
            ),
        )
        before = every_row(at_step_12)
        migriere(at_step_12, migrationen=(*BEFORE_STEP_13, wrong))

        with pytest.raises(AssertionError, match=r"MAX_CONCURRENT_LONG_POLLS"):
            assert_exactly_the_two_rows_went(before, every_row(at_step_12))

    def test_counter_probe_a_step_that_takes_the_rows_of_the_reply_wait_is_red(
        self, at_step_12: Datenbank
    ) -> None:
        wrong = Migration(
            version=SCHRITT_13.version,
            zweck=SCHRITT_13.zweck,
            anweisungen=("DELETE FROM config WHERE key LIKE '%long_poll%'",),
        )
        before = every_row(at_step_12)
        migriere(at_step_12, migrationen=(*BEFORE_STEP_13, wrong))

        with pytest.raises(AssertionError, match=r"long_poll_zuschlag_seconds"):
            assert_exactly_the_two_rows_went(before, every_row(at_step_12))

    def test_counter_probe_a_step_that_deletes_nothing_is_red(self, at_step_12: Datenbank) -> None:
        wrong = Migration(version=SCHRITT_13.version, zweck=SCHRITT_13.zweck, anweisungen=())
        before = every_row(at_step_12)
        migriere(at_step_12, migrationen=(*BEFORE_STEP_13, wrong))

        with pytest.raises(AssertionError, match=r"should have gone stayed"):
            assert_exactly_the_two_rows_went(before, every_row(at_step_12))

    def test_counter_probe_a_step_that_touches_an_old_run_is_red(
        self, at_step_12: Datenbank
    ) -> None:
        wrong = Migration(
            version=SCHRITT_13.version,
            zweck=SCHRITT_13.zweck,
            anweisungen=(
                *SCHRITT_13.anweisungen,
                "DELETE FROM runs WHERE module IN ('b', 'c')",
            ),
        )
        before = every_row(at_step_12)
        migriere(at_step_12, migrationen=(*BEFORE_STEP_13, wrong))

        with pytest.raises(AssertionError, match=r"runs: a row changed"):
            assert_exactly_the_two_rows_went(before, every_row(at_step_12))
