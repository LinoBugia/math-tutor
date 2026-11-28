"""The prompt modules, split into two sets: readable and active.

`MODULE` is every module a stored prompt version may belong to — the set of the
`CHECK` of `prompts.module`. `ACTIVE_PROMPT_MODULES` is the modules that run
and need exactly one active prompt: it feeds `fuer_modul()`, `alle_aktiven()`,
the prompt lines of the state report and the prompt view of the console, and no
version is written or activated outside it.

Since modules B and C were removed the active set is module A alone. Their
versions stay readable — a database that ran them holds them, and old `runs`
rows name them — under the unchanged `CHECK`.
"""

from __future__ import annotations

import pathlib
import sqlite3

import pytest

from app.admin import setting
from app.oracle.prompts import MODUL_JE_PROMPT, PROMPT_ROOT
from app.storage import promptspeicher
from app.storage.datenbank import Datenbank, verbinde
from app.storage.promptspeicher import (
    ACTIVE_PROMPT_MODULES,
    MODULE,
    PromptError,
    PromptResolver,
    Promptspeicher,
    inhalts_hash,
)
from tests.conftest import JETZT
from tools.datenbank import __main__ as werkzeug

NOW = "2026-11-27T12:00:00+00:00"

#: Offered to the database next to the readable modules — it must refuse them.
REFUSED_MODULE_CANDIDATES = ("d", "A", "")

#: The versions a database that ran modules B and C holds: their prompt ids and
#: modules, as the import of the state before the cut laid them down.
OLD_PROMPT_VERSIONS = (("oracle-loesung-v1", "b"), ("oracle-rueckfrage-v1", "c"))

#: The modules that stopped running with the cut.
STOPPED_MODULES = ("b", "c")


def lay_down_old_versions(datenbank: Datenbank) -> None:
    """Rows as the import before the cut wrote them: one active version each.

    By hand, because no writer of this tree writes them any more — which is the
    point of the file.
    """
    for prompt_id, module in OLD_PROMPT_VERSIONS:
        text = f"The prompt of module {module} before the cut.\n"
        datenbank.ausfuehren(
            "INSERT INTO prompts (id, module, version, text, hash, active, created_at) "
            "VALUES (?, ?, 1, ?, ?, 1, ?)",
            (prompt_id, module, text, inhalts_hash(text), NOW),
        )


def prompt_rows(datenbank: Datenbank) -> list[tuple[object, ...]]:
    return [
        tuple(row)
        for row in datenbank.abfragen(
            "SELECT id, module, version, hash, active, created_at FROM prompts ORDER BY id, version"
        )
    ]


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
        assert ACTIVE_PROMPT_MODULES == ("a",)

    def test_the_ground_sets_of_this_file_hold(self) -> None:
        assert len(OLD_PROMPT_VERSIONS) == 2
        assert len(STOPPED_MODULES) == 2
        assert set(STOPPED_MODULES) == set(MODULE) - set(ACTIVE_PROMPT_MODULES)

    def test_the_import_mapping_names_exactly_the_active_modules(self) -> None:
        """One file per running module, and none for a stopped one.

        The import reads the mapping and nothing else since the cut; a stopped
        module in it would be refused by the store (below), a running one missing
        from it would get no prompt at all.
        """
        assert sorted(MODUL_JE_PROMPT.values()) == sorted(ACTIVE_PROMPT_MODULES)

    def test_today_every_active_module_has_its_active_prompt(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        assert set(PromptResolver(eingerichtete_datenbank).alle_aktiven()) == set(
            ACTIVE_PROMPT_MODULES
        )


class TestTheActiveSetFeedsItsReaders:
    """Standing counter-probes: with a stopped module put back into the active
    set, each reader of the set takes it up — so the readers follow the set and
    not a list of their own."""

    def test_fuer_modul_and_alle_aktiven(self, eingerichtete_datenbank: Datenbank) -> None:
        resolver = PromptResolver(eingerichtete_datenbank)

        with pytest.raises(PromptError, match="Unbekanntes Modul 'b'; bekannt sind a"):
            resolver.fuer_modul("b")
        assert set(resolver.alle_aktiven()) == {"a"}

    def test_counter_probe_a_module_put_back_is_read_again(
        self, eingerichtete_datenbank: Datenbank, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        lay_down_old_versions(eingerichtete_datenbank)
        monkeypatch.setattr(promptspeicher, "ACTIVE_PROMPT_MODULES", ("a", "b"))

        resolver = PromptResolver(eingerichtete_datenbank)

        assert resolver.fuer_modul("b").prompt_id == "oracle-loesung-v1"
        assert set(resolver.alle_aktiven()) == {"a", "b"}

    def test_the_state_report_names_only_module_a(self, eingerichteter_pfad: pathlib.Path) -> None:
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            lay_down_old_versions(datenbank)
        lines: list[str] = []

        werkzeug.main(["--pfad", str(eingerichteter_pfad), "stand"], schreiben=lines.append)

        prompt_lines = [line.strip() for line in lines if line.strip().startswith("Prompt ")]
        assert [line.split(":")[0] for line in prompt_lines] == ["Prompt a"]

    def test_counter_probe_the_state_report_follows_the_set(
        self, eingerichteter_pfad: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            lay_down_old_versions(datenbank)
        monkeypatch.setattr(werkzeug, "ACTIVE_PROMPT_MODULES", ("a", "c"))
        lines: list[str] = []

        werkzeug.main(["--pfad", str(eingerichteter_pfad), "stand"], schreiben=lines.append)

        prompt_lines = [line.strip() for line in lines if line.strip().startswith("Prompt ")]
        assert [line.split(":")[0] for line in prompt_lines] == ["Prompt a", "Prompt c"]

    def test_the_prompt_import_writes_module_a(self, eingerichteter_pfad: pathlib.Path) -> None:
        lines: list[str] = []

        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            werkzeug._prompts_import(datenbank, PROMPT_ROOT, lines.append)

        assert sorted(line.split()[0] for line in lines) == ["a"]

    def test_counter_probe_a_stopped_module_in_the_mapping_is_refused_loudly(
        self, eingerichteter_pfad: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The import has no filter of its own any more: a stopped module that came
        back into the mapping meets the store's refusal, not a silent skip."""
        monkeypatch.setattr(
            werkzeug, "MODUL_JE_PROMPT", {**MODUL_JE_PROMPT, "oracle-exercise-v1": "b"}
        )

        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            before = prompt_rows(datenbank)
            with pytest.raises(PromptError, match="Module 'b' no longer runs"):
                werkzeug._prompts_import(datenbank, PROMPT_ROOT, lambda line: None)
            assert [row for row in prompt_rows(datenbank) if row[1] == "b"] == []
            assert len(prompt_rows(datenbank)) >= len(before)


class TestAStoppedModuleIsReadNeverWritten:
    """The store: old versions of b and c are read, a new or reactivated one is
    refused loudly, and the refusal comes from the active set."""

    @pytest.mark.parametrize("module", STOPPED_MODULES)
    def test_a_new_version_is_refused_and_nothing_is_written(
        self, eingerichtete_datenbank: Datenbank, module: str
    ) -> None:
        lay_down_old_versions(eingerichtete_datenbank)
        before = prompt_rows(eingerichtete_datenbank)
        prompt_id = {m: p for p, m in OLD_PROMPT_VERSIONS}[module]

        with pytest.raises(PromptError, match=f"Module '{module}' no longer runs"):
            Promptspeicher(eingerichtete_datenbank).schreibe_fassung(
                prompt_id=prompt_id, modul=module, text="A new text.\n", jetzt=JETZT
            )

        assert prompt_rows(eingerichtete_datenbank) == before

    @pytest.mark.parametrize("module", STOPPED_MODULES)
    def test_an_old_version_is_not_activated_again(
        self, eingerichtete_datenbank: Datenbank, module: str
    ) -> None:
        lay_down_old_versions(eingerichtete_datenbank)
        eingerichtete_datenbank.ausfuehren(
            "UPDATE prompts SET active = 0 WHERE module = ?", (module,)
        )
        before = prompt_rows(eingerichtete_datenbank)
        prompt_id = {m: p for p, m in OLD_PROMPT_VERSIONS}[module]

        with pytest.raises(PromptError, match=f"Module '{module}' no longer runs"):
            Promptspeicher(eingerichtete_datenbank).aktiviere(prompt_id=prompt_id, version=1)

        assert prompt_rows(eingerichtete_datenbank) == before

    def test_counter_probe_with_the_module_put_back_the_write_goes_through(
        self, eingerichtete_datenbank: Datenbank, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        lay_down_old_versions(eingerichtete_datenbank)
        monkeypatch.setattr(promptspeicher, "ACTIVE_PROMPT_MODULES", ("a", "b"))

        zeile = Promptspeicher(eingerichtete_datenbank).schreibe_fassung(
            prompt_id="oracle-loesung-v1", modul="b", text="A new text.\n", jetzt=JETZT
        )

        assert (zeile.module, zeile.version, zeile.active) == ("b", 2, True)

    def test_a_module_outside_the_check_is_still_unknown(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        with pytest.raises(PromptError, match="Unbekanntes Modul 'd'"):
            Promptspeicher(eingerichtete_datenbank).schreibe_fassung(
                prompt_id="probe", modul="d", text="A text.\n", jetzt=JETZT
            )

    def test_the_old_versions_stay_readable(self, eingerichtete_datenbank: Datenbank) -> None:
        lay_down_old_versions(eingerichtete_datenbank)
        resolver = PromptResolver(eingerichtete_datenbank)

        listed = {(zeile.prompt_id, zeile.module) for zeile in resolver.all_versions()}
        assert set(OLD_PROMPT_VERSIONS) <= listed
        for prompt_id, module in OLD_PROMPT_VERSIONS:
            one = resolver.one_version(prompt_id, 1)
            assert one is not None and one.module == module
            # The way of the transcript writer and of the run view: by hash.
            found = resolver.nach_hash(one.hash)
            assert found is not None and found.prompt_id == prompt_id


class TestTheConsoleShowsModuleA:
    """The console's prompt view: no finding for b or c, their old versions
    readable where a run names them, and a write for them refused loudly."""

    def test_the_view_lists_module_a_and_no_finding(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        lay_down_old_versions(eingerichtete_datenbank)

        shown = setting.prompt_versions(eingerichtete_datenbank)

        assert [entry["module"] for entry in shown["modules"]] == ["a"]
        assert all(entry["readCheck"]["holds"] for entry in shown["modules"])
        assert "Unbekanntes Modul" not in repr(shown)

    def test_counter_probe_the_view_follows_the_set(
        self, eingerichtete_datenbank: Datenbank, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(setting, "ACTIVE_PROMPT_MODULES", ("a", "c"))

        shown = setting.prompt_versions(eingerichtete_datenbank)

        assert [entry["module"] for entry in shown["modules"]] == ["a", "c"]

    def test_an_old_version_is_shown_with_its_text(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        lay_down_old_versions(eingerichtete_datenbank)

        shown = setting.prompt_version(eingerichtete_datenbank, "oracle-loesung-v1", 1)

        assert shown is not None
        assert (shown["module"], shown["text"]) == ("b", "The prompt of module b before the cut.\n")

    @pytest.mark.parametrize("prompt_id", [prompt_id for prompt_id, _ in OLD_PROMPT_VERSIONS])
    def test_a_new_version_for_b_or_c_is_refused_and_nothing_is_written(
        self, eingerichtete_datenbank: Datenbank, prompt_id: str
    ) -> None:
        lay_down_old_versions(eingerichtete_datenbank)
        before = prompt_rows(eingerichtete_datenbank)

        with pytest.raises(setting.SettingRefusedError) as refused:
            setting.new_prompt_version(eingerichtete_datenbank, prompt_id, "New.\n", jetzt=JETZT)

        assert refused.value.reason == "prompt_module_not_running"
        assert not refused.value.missing
        assert "no longer runs" in refused.value.findings[0]
        assert prompt_rows(eingerichtete_datenbank) == before

    @pytest.mark.parametrize("prompt_id", [prompt_id for prompt_id, _ in OLD_PROMPT_VERSIONS])
    def test_activating_an_old_version_is_refused_and_nothing_is_written(
        self, eingerichtete_datenbank: Datenbank, prompt_id: str
    ) -> None:
        lay_down_old_versions(eingerichtete_datenbank)
        before = prompt_rows(eingerichtete_datenbank)

        with pytest.raises(setting.SettingRefusedError) as refused:
            setting.activate_prompt_version(eingerichtete_datenbank, prompt_id, 1)

        assert refused.value.reason == "prompt_module_not_running"
        assert prompt_rows(eingerichtete_datenbank) == before

    def test_counter_probe_a_version_of_module_a_is_still_written(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        written = setting.new_prompt_version(
            eingerichtete_datenbank, "oracle-aufgabe-v1", "A new text of module A.\n", jetzt=JETZT
        )

        assert (written["module"], written["inserted"]) == ("a", True)
