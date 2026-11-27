"""The prompt modules, split into two sets: readable and active.

`MODULE` is every module a stored prompt version may belong to — the set of the
`CHECK` of `prompts.module`. `ACTIVE_PROMPT_MODULES` is the modules that run
and need exactly one active prompt: it feeds `fuer_modul()`, `alle_aktiven()`,
the prompt import and the prompt lines of the state report. Today both hold the
same value; a module can stop running while its versions stay readable.
"""

from __future__ import annotations

import pathlib
import sqlite3

import pytest

from app.oracle.prompts import MODUL_JE_PROMPT, PROMPT_ROOT
from app.storage import promptspeicher
from app.storage.datenbank import Datenbank, verbinde
from app.storage.promptspeicher import (
    ACTIVE_PROMPT_MODULES,
    MODULE,
    PromptError,
    PromptResolver,
)
from tools.datenbank import __main__ as werkzeug

NOW = "2026-11-27T12:00:00+00:00"

#: Offered to the database next to the readable modules — it must refuse them.
REFUSED_MODULE_CANDIDATES = ("d", "A", "")


def accepted_by_the_check(datenbank: Datenbank) -> tuple[str, ...]:
    """The modules the `CHECK` of `prompts.module` accepts, asked row by row."""
    accepted = []
    for number, module in enumerate((*MODULE, *REFUSED_MODULE_CANDIDATES), start=1):
        try:
            datenbank.ausfuehren(
                "INSERT INTO prompts (id, module, version, text, hash, active, created_at) "
                "VALUES (?, ?, 1, 'probe', 'probe', 0, ?)",
                (f"probe-{number}", module, NOW),
            )
        except sqlite3.IntegrityError:
            continue
        accepted.append(module)
    return tuple(accepted)


class TestReadableAndActive:
    def test_readable_is_exactly_what_the_database_accepts(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        assert accepted_by_the_check(eingerichtete_datenbank) == MODULE

    def test_the_database_is_offered_values_it_must_refuse(self) -> None:
        """Without them "exactly what it accepts" would not tell a check from none."""
        assert len(REFUSED_MODULE_CANDIDATES) == 3

    def test_active_is_a_non_empty_subset_of_readable(self) -> None:
        assert ACTIVE_PROMPT_MODULES
        assert set(ACTIVE_PROMPT_MODULES) <= set(MODULE)
        assert len(set(ACTIVE_PROMPT_MODULES)) == len(ACTIVE_PROMPT_MODULES)

    def test_the_values_are_these(self) -> None:
        assert MODULE == ("a", "b", "c")
        assert ACTIVE_PROMPT_MODULES == ("a", "b", "c")

    def test_every_active_module_has_a_prompt_file_to_import(self) -> None:
        """Otherwise the import would give an active module no prompt at all."""
        assert set(ACTIVE_PROMPT_MODULES) <= set(MODUL_JE_PROMPT.values())

    def test_today_every_active_module_has_its_active_prompt(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        assert set(PromptResolver(eingerichtete_datenbank).alle_aktiven()) == set(
            ACTIVE_PROMPT_MODULES
        )


class TestTheActiveSetFeedsItsReaders:
    """Standing counter-probes: with one module taken out of the active set, each
    reader of the set leaves it out — while its versions stay in the table."""

    def test_fuer_modul_and_alle_aktiven(
        self, eingerichtete_datenbank: Datenbank, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(promptspeicher, "ACTIVE_PROMPT_MODULES", ("a", "c"))
        resolver = PromptResolver(eingerichtete_datenbank)

        with pytest.raises(PromptError, match="Unbekanntes Modul 'b'; bekannt sind a, c"):
            resolver.fuer_modul("b")
        assert set(resolver.alle_aktiven()) == {"a", "c"}
        # Readable still: the versions of module b are where they were.
        assert [zeile.module for zeile in resolver.all_versions()].count("b") >= 1

    def test_the_state_report_names_only_active_modules(
        self, eingerichteter_pfad: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(werkzeug, "ACTIVE_PROMPT_MODULES", ("a", "c"))
        lines: list[str] = []

        werkzeug.main(["--pfad", str(eingerichteter_pfad), "stand"], schreiben=lines.append)

        prompt_lines = [line.strip() for line in lines if line.strip().startswith("Prompt ")]
        assert [line.split(":")[0] for line in prompt_lines] == ["Prompt a", "Prompt c"]

    def test_the_prompt_import_writes_only_active_modules(
        self, eingerichteter_pfad: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(werkzeug, "ACTIVE_PROMPT_MODULES", ("a", "c"))
        lines: list[str] = []

        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            werkzeug._prompts_import(datenbank, PROMPT_ROOT, lines.append)

        assert sorted(line.split()[0] for line in lines) == ["a", "c"]

    def test_without_a_change_the_import_and_the_report_name_all_three(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """The positive control: today nothing is left out."""
        imported: list[str] = []
        reported: list[str] = []

        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            werkzeug._prompts_import(datenbank, PROMPT_ROOT, imported.append)
        werkzeug.main(["--pfad", str(eingerichteter_pfad), "stand"], schreiben=reported.append)

        assert sorted(line.split()[0] for line in imported) == ["a", "b", "c"]
        assert [
            line.strip().split(":")[0] for line in reported if line.strip().startswith("Prompt ")
        ] == ["Prompt a", "Prompt b", "Prompt c"]
