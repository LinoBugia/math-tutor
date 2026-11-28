"""Modules B and C and the client's trigger are gone — and nothing points at them.

Module B (`app/oracle/solver/`) solved a subexercise, module C
(`app/oracle/rueckfrage/`) answered a follow-up question, and
`app/oracle/prepare.py` let the browser start module B's solve. The oracle runs
as a sub-agent on the agent platform now; the state before the cut is kept at
the git tag `archive/oracle-modules-b-c`.

Three statements, each with a counter-probe that shows the search can find what
it looks for:

1. the paths do not exist in the tree;
2. no Python file under `app/` and `tools/` imports one of them, in any form
   Python offers — collected through `tests/baum.py`, so that an empty
   collection cannot pass for an absence;
3. the four prompt files of modules B and C are gone, and the mapping the
   prompt import reads names none of them.
"""

from __future__ import annotations

import ast
import pathlib

from tests.baum import BAUM, python_dateien

#: The paths the cut removed, relative to the host tree.
REMOVED_PATHS: tuple[str, ...] = (
    "app/oracle/solver",
    "app/oracle/rueckfrage",
    "app/oracle/prepare.py",
)

#: The module names of those paths. A module below one of them counts too.
REMOVED_MODULES: tuple[str, ...] = (
    "app.oracle.solver",
    "app.oracle.rueckfrage",
    "app.oracle.prepare",
)

#: Where the code lives that could import them.
CODE_AREAS: tuple[str, ...] = ("app", "tools")

#: The prompt files of modules B and C: the solver and the follow-up question,
#: each in its first and its later form.
REMOVED_PROMPT_FILES: tuple[str, ...] = (
    "prompts/oracle-solver-v1.md",
    "prompts/oracle-loesung-v1.md",
    "prompts/oracle-reconsult-v1.md",
    "prompts/oracle-rueckfrage-v1.md",
)


def removed_imports(source: str) -> set[str]:
    """Every import of a removed module in a source — `import x`, `import x as y`,
    `from x import y`, and `from app.oracle import solver`."""
    found: set[str] = set()
    for knoten in ast.walk(ast.parse(source)):
        names: list[str] = []
        if isinstance(knoten, ast.Import):
            names = [alias.name for alias in knoten.names]
        elif isinstance(knoten, ast.ImportFrom) and knoten.level == 0 and knoten.module:
            names = [knoten.module] + [f"{knoten.module}.{alias.name}" for alias in knoten.names]
        for name in names:
            for removed in REMOVED_MODULES:
                if name == removed or name.startswith(removed + "."):
                    found.add(removed)
    return found


class TestTheGroundSetsHold:
    def test_the_sets_have_their_sizes(self) -> None:
        """Emptied, every search below would pass over nothing."""
        assert len(REMOVED_PATHS) == 3
        assert len(REMOVED_MODULES) == 3
        assert len(CODE_AREAS) == 2
        assert len(REMOVED_PROMPT_FILES) == 4


class TestTheRemovedPathsAreGone:
    def test_no_removed_path_exists(self) -> None:
        assert [path for path in REMOVED_PATHS if (BAUM / path).exists()] == []

    def test_counter_probe_the_check_sees_a_path_that_exists(self) -> None:
        """The same check over paths that are there must find them all."""
        present = ("app/oracle/read_solution.py", "app/oracle/aufgabe")

        assert [path for path in present if (BAUM / path).exists()] == list(present)

    def test_the_paths_and_the_modules_name_the_same_three(self) -> None:
        as_modules = tuple(
            path.removesuffix(".py").replace("/", ".") for path in REMOVED_PATHS
        )

        assert as_modules == REMOVED_MODULES


class TestNothingImportsThem:
    def test_no_file_under_app_or_tools_imports_a_removed_module(self) -> None:
        dateien = python_dateien(*CODE_AREAS)
        found = {
            str(datei.relative_to(BAUM)): imports
            for datei in dateien
            if (imports := removed_imports(datei.read_text(encoding="utf-8")))
        }

        assert found == {}

    def test_the_search_covers_both_areas(self) -> None:
        """Not over nothing: both areas are collected, each above its floor."""
        dateien = python_dateien(*CODE_AREAS)
        areas = {pathlib.PurePosixPath(datei.relative_to(BAUM)).parts[0] for datei in dateien}

        assert areas == set(CODE_AREAS)

    def test_counter_probe_every_form_of_import_is_found(self) -> None:
        planted = {
            "import app.oracle.solver\n": {"app.oracle.solver"},
            "import app.oracle.rueckfrage.service as c\n": {"app.oracle.rueckfrage"},
            "from app.oracle.solver import LoesungsModul\n": {"app.oracle.solver"},
            "from app.oracle import prepare\n": {"app.oracle.prepare"},
            "from app.oracle import rueckfrage as c\n": {"app.oracle.rueckfrage"},
        }

        assert {source: removed_imports(source) for source in planted} == planted

    def test_counter_probe_a_module_that_stays_is_no_finding(self) -> None:
        source = (
            "from app.oracle import read_solution\n"
            "from app.oracle.save_solution import AgentSaves\n"
            "import app.oracle.solver_notes\n"
        )

        assert removed_imports(source) == set()


class TestThePromptFilesOfBAndCAreGone:
    def test_no_removed_prompt_file_exists(self) -> None:
        assert [path for path in REMOVED_PROMPT_FILES if (BAUM / path).exists()] == []

    def test_the_mapping_of_the_prompt_import_names_none_of_them(self) -> None:
        from app.oracle.prompts import MODUL_JE_PROMPT

        named = {f"prompts/{prompt_id}.md" for prompt_id in MODUL_JE_PROMPT}

        assert named
        assert named & set(REMOVED_PROMPT_FILES) == set()

    def test_counter_probe_the_files_of_the_mapping_exist(self) -> None:
        """The same existence check over the file that stays must find it."""
        from app.oracle.prompts import MODUL_JE_PROMPT

        named = [f"prompts/{prompt_id}.md" for prompt_id in MODUL_JE_PROMPT]

        assert named == ["prompts/oracle-aufgabe-v1.md"]
        assert [path for path in named if (BAUM / path).exists()] == named
