"""**A generated agent secret stands in no log line** — only its fingerprint does.

Outside of production a host without `TIH_AGENT_SECRET` generates a substitute
for the agent realm. Until this change the warning `agent_realm_unsecured`
carried the value in clear text. Now it holds the same as the console's key:

- The warning names the **fingerprint** (`app/core/fingerprint.py`), the one the
  console shows for the agent secret in effect, and says where the value is.
- `app/server.py` **prints** the value once at start, on the stream of the
  console's line, after the pattern of `admin_generated_key`. A configured
  secret is never printed, and with it there is neither the warning nor the line.
- A start without `app/server.py` (this suite, an `app.main` loaded directly)
  shows the value nowhere.

Searched is the value and every fragment of it of eight characters and more,
over **every** log line of the start — with a lower bound on the lines searched,
so that a search over nothing cannot pass.
"""

from __future__ import annotations

import base64
import json
import os
import pathlib
import shutil
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

import httpx
import pytest

from app.admin.router import ENTRY_SHEET_PATH
from app.core.fingerprint import fingerprint
from app.core.middleware import AGENT_SECRET_HEADER
from app.main import create_app
from app.oracle.router_agent import ORACLE_SYMBOL_CLASSES_PATH
from app.server import agent_secret_line
from tests.admin_support import (
    TEST_ADMIN_KEY,
    admin_door,
    admin_settings,
    every_log_line,
    key_headers,
    places_that_carry,
)
from tests.baum import BAUM
from tests.conftest import TEST_AGENT_SECRET, run_lifespan

#: The event of the warning.
UNSECURED = "agent_realm_unsecured"

#: What the printed line starts with — taken from the function that builds it.
LINE_START = agent_secret_line("")

#: At least this many log lines does a start of the app write (`startup` and
#: `shutdown`; the warning comes on top): a search over fewer searched nothing.
LOG_LINES_AT_LEAST = 2

#: How a value could leak without standing there as itself — each form must be
#: found by the search (`tests/admin_support.py`, `places_that_carry`).
LEAKED_FORMS: dict[str, Callable[[str], str]] = {
    "the last nine characters": lambda value: value[-9:],
    "eight characters from the middle": lambda value: value[17:25],
    "lower case": str.lower,
    "upper case": str.upper,
    "reversed": lambda value: value[::-1],
    "base64": lambda value: base64.b64encode(value.encode()).decode(),
    "base64url of a piece": lambda value: base64.urlsafe_b64encode(value[5:20].encode()).decode(),
    "hex": lambda value: value.encode().hex(),
    "hex in upper case": lambda value: value.encode().hex().upper(),
}

#: The manual quotes the printed line where it shows the start output: §4.1 and §9.1.
MANUAL = BAUM / "docs" / "betrieb.md"


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert LINE_START.endswith(": ") and len(LINE_START) > 20
    assert LOG_LINES_AT_LEAST >= 2
    assert len(LEAKED_FORMS) == 9


def _json_lines(lines: list[str]) -> list[dict[str, object]]:
    """The log lines in JSON form among the captured forms of every record."""
    found = []
    for line in lines:
        if line.startswith("{"):
            try:
                found.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return found


# --- In the process: the log lines of a start --------------------------------------------


class TestTheLogCarriesTheFingerprintOnly:
    async def test_one_warning_with_the_fingerprint_and_no_piece_of_the_value(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Built **and** started inside the capture: every line of the start is
        searched, not only the warning."""
        with every_log_line() as lines:
            app = create_app(admin_settings(eingerichteter_pfad, agent_secret=None))
            async with run_lifespan(app):
                generated = app.state.agent_generated_secret
                async with admin_door(app) as door:
                    sheet = (await door.get(ENTRY_SHEET_PATH, headers=key_headers())).json()

        assert isinstance(generated, str) and len(generated) >= 32
        records = _json_lines(lines)
        warnings = [record for record in records if record.get("event") == UNSECURED]

        assert len(records) >= LOG_LINES_AT_LEAST + 1, records
        assert len(warnings) == 1, warnings
        assert warnings[0]["level"] == "WARNING"
        message = str(warnings[0]["message"])
        # The fingerprint of the value, from the one function — the same the
        # console shows for the secret in effect.
        assert f"sha256:{fingerprint(generated)}" in message
        assert sheet["secretHeader"]["fingerprint"] == fingerprint(generated)
        assert sheet["secretHeader"]["source"] == "generated"
        # Where the value is, and how to get a usable one without it.
        assert "python -m app.server" in message and "TIH_AGENT_SECRET" in message
        # Not the value, not a piece of it — in any form of any record.
        assert places_that_carry(generated, lines) == []
        assert places_that_carry(generated, [json.dumps(sheet)]) == []

    async def test_a_configured_secret_gives_no_warning_and_nothing_to_print(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        with every_log_line() as lines:
            app = create_app(admin_settings(eingerichteter_pfad))
            async with run_lifespan(app):
                pass

        records = _json_lines(lines)
        assert len(records) >= LOG_LINES_AT_LEAST
        assert [record for record in records if record.get("event") == UNSECURED] == []
        assert app.state.agent_generated_secret is None
        assert places_that_carry(TEST_AGENT_SECRET, lines) == []

    @pytest.mark.parametrize("form", sorted(LEAKED_FORMS))
    async def test_counter_probe_a_value_in_a_log_line_is_found(
        self, eingerichteter_pfad: pathlib.Path, form: str
    ) -> None:
        """The same capture and search, with one line that carries the
        fingerprint **and** the value in another form: found."""
        import logging

        with every_log_line() as lines:
            app = create_app(admin_settings(eingerichteter_pfad, agent_secret=None))
            async with run_lifespan(app):
                generated = app.state.agent_generated_secret
                logging.getLogger("tih.app").warning(
                    "leak sha256:%s %s", fingerprint(generated), LEAKED_FORMS[form](generated)
                )

        assert places_that_carry(generated, lines) != []


def test_the_manual_quotes_the_printed_line_as_the_code_builds_it() -> None:
    """§4.1 and §9.1 show the line with the value as `…`."""
    quoted = [
        line
        for line in MANUAL.read_text(encoding="utf-8").splitlines()
        if line.startswith(LINE_START.split(" (")[0])
    ]

    assert quoted == [agent_secret_line("…")] * 2


# --- A real start: `python -m app.server` ------------------------------------------------


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@dataclass
class Started:
    """One `python -m app.server` process, its two streams kept apart."""

    process: subprocess.Popen[bytes]
    stdout: pathlib.Path
    stderr: pathlib.Path
    inner: str
    outer: str

    def out(self) -> list[str]:
        return self._lines(self.stdout)

    def err(self) -> list[str]:
        return self._lines(self.stderr)

    @staticmethod
    def _lines(path: pathlib.Path) -> list[str]:
        text = path.read_text(encoding="utf-8", errors="replace")
        return [line for line in text.splitlines() if line.strip()]

    def wait_until_up(self) -> None:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            assert self.process.poll() is None, (self.out() + self.err())[-30:]
            try:
                if httpx.get(f"{self.inner}/health/live", timeout=1).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        raise AssertionError("the host did not come up:\n" + "\n".join(self.err()[-30:]))

    def stop(self) -> None:
        """By its PID, with the signal a person sends — never by a name."""
        self.process.send_signal(signal.SIGINT)
        self.process.wait(timeout=30)


@dataclass
class Launcher:
    database: pathlib.Path
    folder: pathlib.Path
    environment: dict[str, str]
    launched: list[Started] = field(default_factory=list)

    def start(self, name: str, **extra: str) -> Started:
        inner, outer, admin = _free_port(), _free_port(), _free_port()
        environment = {
            **self.environment,
            "TIH_PORT": str(inner),
            "TIH_PUBLIC_PORT": str(outer),
            "TIH_ADMIN_PORT": str(admin),
            **extra,
        }
        stdout, stderr = self.folder / f"{name}.out", self.folder / f"{name}.err"
        with stdout.open("wb") as out, stderr.open("wb") as err:
            process = subprocess.Popen(
                [sys.executable, "-B", "-m", "app.server"],
                cwd=BAUM,
                env=environment,
                stdout=out,
                stderr=err,
            )
        started = Started(
            process, stdout, stderr, f"http://127.0.0.1:{inner}", f"http://127.0.0.1:{outer}"
        )
        self.launched.append(started)
        return started


@pytest.fixture
def launcher(_eingerichtete_vorlage: pathlib.Path, tmp_path: pathlib.Path) -> Iterator[Launcher]:
    database = tmp_path / "db" / "tih.sqlite3"
    database.parent.mkdir()
    shutil.copy(_eingerichtete_vorlage, database)
    environment = {name: value for name, value in os.environ.items() if not name.startswith("TIH_")}
    environment.update(
        {
            "TIH_ENVIRONMENT": "development",
            "TIH_DB_PATH": str(database),
            "TIH_ADMIN_SECRET": TEST_ADMIN_KEY,
            "TIH_LOG_JSON": "true",
        }
    )
    prepared = Launcher(database, tmp_path, environment)
    try:
        yield prepared
    finally:
        for started in prepared.launched:
            if started.process.poll() is None:
                started.process.kill()
                started.process.wait(timeout=10)


def _secret_lines(lines: list[str]) -> list[str]:
    return [line for line in lines if line.startswith(LINE_START)]


class TestTheServerPrintsAGeneratedSecretOnce:
    def test_once_on_the_stream_of_the_console_line_and_it_opens_the_agent_realm(
        self, launcher: Launcher
    ) -> None:
        started = launcher.start("generated")
        started.wait_until_up()
        printed = _secret_lines(started.out())
        assert len(printed) == 1, started.out()[-30:]
        generated = printed[0].removeprefix(LINE_START)
        opened = httpx.get(
            f"{started.outer}{ORACLE_SYMBOL_CLASSES_PATH}",
            headers={AGENT_SECRET_HEADER: generated},
            timeout=10,
        )
        closed = httpx.get(
            f"{started.outer}{ORACLE_SYMBOL_CLASSES_PATH}",
            headers={AGENT_SECRET_HEADER: TEST_AGENT_SECRET},
            timeout=10,
        )
        started.stop()
        out, err = started.out(), started.err()

        assert len(generated) >= 32
        assert opened.status_code == 200 and closed.status_code != 200
        # Exactly once, and on the stream of the console's line — on no other.
        assert _secret_lines(out) == printed
        assert _secret_lines(err) == []
        assert len([line for line in out if line.startswith("Admin console")]) == 1, out[-30:]
        assert [line for line in err if line.startswith("Admin console")] == []
        # Every other line of both streams — the log lines among them — carries
        # no piece of it; the warning carries its fingerprint.
        others = [line for line in out + err if line not in printed]
        logged = _json_lines(others)
        warnings = [record for record in logged if record.get("event") == UNSECURED]
        assert len(logged) >= LOG_LINES_AT_LEAST
        assert len(warnings) == 1
        assert f"sha256:{fingerprint(generated)}" in str(warnings[0]["message"])
        assert places_that_carry(generated, others) == []

    def test_a_configured_secret_is_never_printed_and_nothing_warns(
        self, launcher: Launcher
    ) -> None:
        started = launcher.start("configured", TIH_AGENT_SECRET=TEST_AGENT_SECRET)
        started.wait_until_up()
        opened = httpx.get(
            f"{started.outer}{ORACLE_SYMBOL_CLASSES_PATH}",
            headers={AGENT_SECRET_HEADER: TEST_AGENT_SECRET},
            timeout=10,
        )
        started.stop()
        out, err = started.out(), started.err()
        logged = _json_lines(out + err)

        assert opened.status_code == 200
        assert len(logged) >= LOG_LINES_AT_LEAST
        assert any(line.startswith("Admin console") for line in out)
        assert _secret_lines(out + err) == []
        assert [record for record in logged if record.get("event") == UNSECURED] == []
        assert places_that_carry(TEST_AGENT_SECRET, out + err) == []

