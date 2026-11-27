"""An empty parameter list stops the collection — it does not pass as skipped.

Several tests of this suite run once per entry of a tuple from the code: per
module of the single run, per route, per origin. When such a tuple becomes
empty, pytest by default marks the test as skipped, and a skipped test looks
like a passed one in the summary. With `empty_parameter_set_mark =
"fail_at_collect"` the collection breaks off instead and names the test.

The setting is proved on a planted file, collected by a pytest of its own with
this tree's configuration: once with an empty list, once with one entry.
"""

from __future__ import annotations

import pathlib
import subprocess
import sys
import tomllib

from tests.baum import BAUM

PYPROJECT = BAUM / "pyproject.toml"

PLANTED = '''import pytest


@pytest.mark.parametrize("entry", {entries})
def test_once_per_entry(entry):
    assert entry
'''


def collect(folder: pathlib.Path, entries: str) -> subprocess.CompletedProcess[str]:
    """Collects one planted test file with the configuration of this tree."""
    planted = folder / "test_planted.py"
    planted.write_text(PLANTED.format(entries=entries), encoding="utf-8")
    return subprocess.run(  # noqa: S603 - the interpreter of this suite, fixed arguments
        [
            sys.executable,
            "-B",
            "-m",
            "pytest",
            "--collect-only",
            "-p",
            "no:cacheprovider",
            "-c",
            str(PYPROJECT),
            "--rootdir",
            str(folder),
            str(planted),
        ],
        cwd=folder,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_the_setting_stands_in_the_configuration() -> None:
    options = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["tool"]["pytest"][
        "ini_options"
    ]

    assert options["empty_parameter_set_mark"] == "fail_at_collect"


def test_a_planted_empty_parameter_list_breaks_the_collection(tmp_path: pathlib.Path) -> None:
    result = collect(tmp_path, "[]")

    assert result.returncode != 0, result.stdout
    assert "Empty parameter set in 'test_once_per_entry'" in result.stdout + result.stderr


def test_the_same_file_with_one_entry_collects(tmp_path: pathlib.Path) -> None:
    """The control: the planted file is collectable at all, with this configuration."""
    result = collect(tmp_path, '["one"]')

    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 test collected" in result.stdout
