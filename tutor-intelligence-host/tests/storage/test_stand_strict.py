"""**`stand --strict`** — a finding ends with a code other than 0 (order 54b, addendum 3).

> Weil `tools.datenbank stand` auch mit Befunden rc 0 liefert, bekommt `stand`
> einen Schalter […], der bei einem Befund mit rc ≠ 0 endet. Das bisherige
> Verhalten ohne Schalter bleibt. `start.sh` verwendet den Schalter, statt die
> Ausgabe zu parsen.
>
> — order 54b, addendum 3, quoted, not translated

Measured before 54b: `stand` on a database with 31 findings ended with rc 0
(report 54a §6.4). Held here:

1. **Without the switch nothing changes** — the same lines and rc 0, whatever
   the database holds.
2. **With it every kind of finding ends in `EXIT_FINDING`**, and the last line
   names the command that deals with it — the **first** in the order the
   commands have to run.
3. **A database without finding** ends in 0 with the switch, too.

The switch is named `--strict`, not `--streng` as the addendum proposed: the
language convention of 2026-09-11 puts CLI commands in English, and the
addendum marked the name a proposal.
"""

from __future__ import annotations

import pathlib
import sqlite3
from collections.abc import Callable
from contextlib import closing

import pytest

from tools.datenbank.__main__ import (
    EXIT_FINDING,
    EXIT_OK,
    NEXT_CREATE_ROWS,
    NEXT_IMPORT_PROMPTS,
    NEXT_LOOK_AT_ROWS,
    NEXT_MIGRATE,
    main,
    strict_verdict,
)

#: A database made unready in one way each: `(what, SQL, next command)`.
FINDINGS: tuple[tuple[str, str, str], ...] = (
    ("schema behind the code", "PRAGMA user_version = 8", NEXT_MIGRATE),
    ("a row missing", "DELETE FROM config WHERE key = 'markdown.max_bytes'", NEXT_CREATE_ROWS),
    (
        "a value out of its range",
        # The range of the row ends at 1048576.
        "UPDATE config SET value = '99999999' WHERE key = 'markdown.max_bytes'",
        NEXT_LOOK_AT_ROWS,
    ),
    ("no active prompt", "UPDATE prompts SET active = 0 WHERE module = 'b'", NEXT_IMPORT_PROMPTS),
)


FINDING_NAMES = [what for what, _, _ in FINDINGS]


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(FINDINGS) == 4
    assert len({command for _, _, command in FINDINGS}) == 4


def run(pfad: pathlib.Path, *extra: str) -> tuple[int, list[str]]:
    lines: list[str] = []
    code = main(["--pfad", str(pfad), "stand", *extra], schreiben=lines.append)
    return code, lines


def change(pfad: pathlib.Path, *statements: str) -> None:
    with closing(sqlite3.connect(pfad)) as connection, connection:
        for statement in statements:
            connection.execute(statement)


@pytest.fixture
def unready(eingerichteter_pfad: pathlib.Path) -> Callable[..., pathlib.Path]:
    def make(*statements: str) -> pathlib.Path:
        change(eingerichteter_pfad, *statements)
        return eingerichteter_pfad

    return make


class TestWithoutTheSwitchNothingChanges:
    @pytest.mark.parametrize(("what", "statement", "command"), FINDINGS, ids=FINDING_NAMES)
    def test_a_finding_still_ends_in_0(
        self, unready: Callable[..., pathlib.Path], what: str, statement: str, command: str
    ) -> None:
        code, lines = run(unready(statement))

        assert code == EXIT_OK, what
        assert not [line for line in lines if line.startswith(("stand --strict", "Next:"))]

    def test_the_lines_are_the_ones_the_switch_prints_before_its_verdict(
        self, unready: Callable[..., pathlib.Path]
    ) -> None:
        pfad = unready(FINDINGS[0][1])

        _, plain = run(pfad)
        _, strict = run(pfad, "--strict")

        # The same lines, then the verdict: a blank line, the count, the command.
        assert strict[: len(plain)] == plain
        assert len(strict) == len(plain) + 3 and strict[len(plain)] == ""


class TestWithTheSwitchAFindingIsAnExitCode:
    @pytest.mark.parametrize(("what", "statement", "command"), FINDINGS, ids=FINDING_NAMES)
    def test_each_kind_ends_in_the_finding_code_and_names_its_command(
        self, unready: Callable[..., pathlib.Path], what: str, statement: str, command: str
    ) -> None:
        code, lines = run(unready(statement), "--strict")

        assert code == EXIT_FINDING, what
        assert lines[-2].startswith("stand --strict: ") and "finding(s)" in lines[-2]
        assert lines[-1] == f"Next: {command}   — then run stand again.", lines[-1]

    def test_the_first_command_is_the_one_that_has_to_run_first(
        self, unready: Callable[..., pathlib.Path]
    ) -> None:
        """A schema behind the code and a missing prompt: `migrieren` first — the
        other checks read tables the migration may change."""
        code, lines = run(unready(FINDINGS[3][1], FINDINGS[0][1]), "--strict")

        assert code == EXIT_FINDING
        assert lines[-1] == f"Next: {NEXT_MIGRATE}   — then run stand again."

    def test_a_ready_database_ends_in_0_with_the_switch_too(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        code, lines = run(eingerichteter_pfad, "--strict")

        assert code == EXIT_OK
        assert not [line for line in lines if line.startswith(("stand --strict", "Next:"))]
        assert any(line.startswith("Konfiguration        : in Ordnung") for line in lines)

    def test_counter_probe_the_verdict_is_empty_only_without_findings(self) -> None:
        assert strict_verdict([]) == []
        assert strict_verdict([("newer schema", None)])[-1] == "Next: newer schema."
