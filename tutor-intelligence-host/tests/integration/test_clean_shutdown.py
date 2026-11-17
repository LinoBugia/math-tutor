"""**One Ctrl-C ends the host in bounded time, and every port is free after it** — order 54b.

> Ein Ctrl-C beendet den Host in begrenzter Zeit vollständig, und danach sind
> alle seine Ports frei. Ein zweites Ctrl-C beendet ihn sofort.
>
> — order 54b, quoted, not translated

## Real processes, no stand-in

Every test here starts `python -m app.server` as a **subprocess**, with all three
listeners, and sends it real signals. The provider is a fake whose run takes
600 s; it is put in without touching the tree: a `sitecustomize.py` in a
directory of the test, on `PYTHONPATH`, replaces the provider factory before the
host is imported. The command stays exactly `python -m app.server`.

## What holds a shutdown — measured before 54b, and what the proofs rest on

Before 54b a second Ctrl-C did nothing, and a request that waited for a model
held the process as long as it waited (report 54b §1). Since 54b the first
signal cancels module B's running solves at once, so a **long poll** of
`get-solution` answers `failed` immediately — on the inner port as on the outer.
What still waits for a model is a request in which the model runs: an **upload**
(module A) or a reconsult (module C). That is what the bound is for, so the
proofs of the bound and of the second signal stand on a running upload:

| Proof | Scenario |
|---|---|
| (a) ends within bound + tolerance | `prepare`, long poll (inner port), upload; SIGINT |
| (b) every port free afterwards | a second start on the same three ports, `prepare` again |
| (c) a second SIGINT stops at once | an upload, SIGINT, SIGINT |
| (d) the interrupted run in `runs` | both above: `cancelled:host_shutdown` per run, no solution |

And three ways a start fails, each with **one line, the last one**: a taken port,
a database the host refuses, a setting out of its range.
"""

from __future__ import annotations

import os
import pathlib
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest

from app.core.middleware import AGENT_SECRET_HEADER
from app.oracle.router_agent import ORACLE_SOLUTION_PATH
from app.oracle.router_client import PREPARE_PATH, UPLOAD_EXERCISE_PATH
from app.oracle.unpaid import CANCELLED_AT_SHUTDOWN_REASON
from app.server import Door, port_taken_line
from app.storage.migrationen import SCHEMA_VERSION
from tests.baum import BAUM
from tests.conftest import TEST_AGENT_SECRET, make_png

#: The bound the host is started with in these tests (`TIH_SHUTDOWN_GRACE_SECONDS`).
GRACE = 3

#: What a shutdown may take on top of the bound: cancelling, the lifespan, the
#: interpreter's exit. Measured below 0.5 s; the rest is room for a slow machine.
TOLERANCE = 3.0

#: "At once" after a second signal.
AT_ONCE = 1.5

#: The bound of the test of the second signal — far enough from `AT_ONCE` that a
#: host which waited for it could not pass for one that stopped at once.
GRACE_FOR_THE_SECOND_SIGNAL = 5

#: Values of `TIH_SHUTDOWN_GRACE_SECONDS` a start refuses: under, over, no number.
REFUSED_GRACE_VALUES = ("0", "61", "ten")

SUBEXERCISE = "sub_shutdown"
ADMIN_SECRET = "tstADMIN7Qv3xLp0Rk9ZmB2sYh4Jd6Nw8Ct1Fg5Uxyz"
STARTED = "SLOW PROVIDER STARTED"
SOLVER_SCHEMA = "oracle_teilaufgabenloesung"
VISION_SCHEMA = "oracle_aufgabenerfassung"

#: The fake provider — written into `sitecustomize.py` of the test's directory.
SLOW_PROVIDER = f'''
import asyncio, os, sys
sys.path.insert(0, os.environ["SHUTDOWN_TEST_TREE"])
import app.oracle.composition as composition

class SlowProvider:
    provider = "slow-fake"
    model = "slow-fake-model"
    available = True

    async def complete(self, request):
        print("{STARTED} " + request.schema_name, file=sys.stderr, flush=True)
        await asyncio.sleep(600)
        raise RuntimeError("the slow fake never answers")

composition.build_oracle_provider = lambda settings: SlowProvider()
'''


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert GRACE >= 1 and GRACE_FOR_THE_SECOND_SIGNAL - AT_ONCE >= 3
    assert TOLERANCE > 0 and AT_ONCE > 0
    assert len(REFUSED_GRACE_VALUES) == 3


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def listening(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


@dataclass
class Host:
    """One `python -m app.server` process and what it wrote."""

    process: subprocess.Popen[bytes]
    log: pathlib.Path
    ports: dict[str, int]
    signals: list[float] = field(default_factory=list)

    @property
    def inner(self) -> str:
        return f"http://127.0.0.1:{self.ports['inner']}"

    def text(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")

    def lines(self) -> list[str]:
        return [line for line in self.text().splitlines() if line.strip()]

    def wait_until_up(self) -> None:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            assert self.process.poll() is None, self.text()[-3000:]
            try:
                if httpx.get(f"{self.inner}/health/live", timeout=1).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        raise AssertionError("the host did not come up:\n" + self.text()[-3000:])

    def wait_for(self, what: str, count: int = 1, seconds: float = 10) -> None:
        deadline = time.monotonic() + seconds
        while self.text().count(what) < count:
            assert time.monotonic() < deadline, f"never saw {what!r}:\n{self.text()[-3000:]}"
            time.sleep(0.05)

    def interrupt(self) -> None:
        self.signals.append(time.monotonic())
        self.process.send_signal(signal.SIGINT)

    def exited_after(self, seconds: float) -> float | None:
        """Seconds from the first signal to the end of the process, or `None`."""
        try:
            self.process.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            return None
        return time.monotonic() - self.signals[0]


@dataclass
class Setup:
    database: pathlib.Path
    environment: dict[str, str]
    ports: dict[str, int]
    folder: pathlib.Path
    launched: list[Host] = field(default_factory=list)

    def start(self, name: str, **extra: str) -> Host:
        log = self.folder / f"{name}.log"
        environment = {**self.environment, **extra}
        with log.open("wb") as handle:
            process = subprocess.Popen(
                [sys.executable, "-B", "-m", "app.server"],
                cwd=BAUM,
                env=environment,
                stdout=handle,
                stderr=subprocess.STDOUT,
            )
        host = Host(process, log, self.ports)
        self.launched.append(host)
        return host

    def runs(self) -> list[tuple[Any, ...]]:
        with closing(sqlite3.connect(self.database)) as connection:
            return connection.execute(
                "SELECT module, subexercise_id, error FROM runs ORDER BY created_at, rowid"
            ).fetchall()

    def solutions(self) -> list[tuple[Any, ...]]:
        with closing(sqlite3.connect(self.database)) as connection:
            return connection.execute("SELECT id FROM solutions").fetchall()


@pytest.fixture
def setup(_eingerichtete_vorlage: pathlib.Path, tmp_path: pathlib.Path) -> Iterator[Setup]:
    database = tmp_path / "db" / "tih.sqlite3"
    database.parent.mkdir()
    shutil.copy(_eingerichtete_vorlage, database)
    # `closing`, and the connection as a second context for the commit: a bare
    # connect-as-context commits but leaves the connection open — and its
    # `-wal` and `-shm` files next to the database.
    with closing(sqlite3.connect(database)) as connection, connection:
        now = "2026-09-30T10:00:00+00:00"
        connection.execute(
            "INSERT INTO exercises (id, user_id, source_file, created_at, curated, origin) "
            "VALUES ('ex_shutdown', NULL, 'shutdown.png', ?, 0, 'upload')",
            (now,),
        )
        connection.execute(
            "INSERT INTO subexercises (id, exercise_id, ordinal, label, subexercise_md, "
            "ambiguity, symbol_classes, sol_counter, created_at, symbol_classes_locked) "
            "VALUES (?, 'ex_shutdown', 1, 'a', 'Solve $x + 1 = 3$.', NULL, "
            "'[\"zahlen-und-rechenoperationen\"]', 0, ?, 0)",
            (SUBEXERCISE, now),
        )
    inject = tmp_path / "inject"
    inject.mkdir()
    (inject / "sitecustomize.py").write_text(SLOW_PROVIDER, encoding="utf-8")
    ports = {"inner": free_port(), "outer": free_port(), "admin": free_port()}
    environment = {name: value for name, value in os.environ.items() if not name.startswith("TIH_")}
    environment.update(
        {
            "TIH_ENVIRONMENT": "development",
            "TIH_DB_PATH": str(database),
            "TIH_PORT": str(ports["inner"]),
            "TIH_PUBLIC_PORT": str(ports["outer"]),
            "TIH_ADMIN_PORT": str(ports["admin"]),
            "TIH_AGENT_SECRET": TEST_AGENT_SECRET,
            "TIH_ADMIN_SECRET": ADMIN_SECRET,
            "TIH_SHUTDOWN_GRACE_SECONDS": str(GRACE),
            "PYTHONPATH": str(inject),
            "SHUTDOWN_TEST_TREE": str(BAUM),
        }
    )
    prepared = Setup(database, environment, ports, tmp_path)
    try:
        yield prepared
    finally:
        # Never leave a host behind — stopped by its PID, never by a name.
        for host in prepared.launched:
            if host.process.poll() is None:
                host.process.kill()
                host.process.wait(timeout=10)


def in_background(call: Callable[[], httpx.Response]) -> dict[str, Any]:
    """Runs one request in a thread; the dict fills when it has ended."""
    outcome: dict[str, Any] = {}

    def run() -> None:
        try:
            answer = call()
            outcome.update(status=answer.status_code, body=answer.text)
        except httpx.HTTPError as failure:
            outcome.update(error=type(failure).__name__)
        outcome["ended"] = time.monotonic()

    threading.Thread(target=run, daemon=True).start()
    return outcome


def upload(host: Host) -> dict[str, Any]:
    return in_background(
        lambda: httpx.post(
            f"{host.inner}{UPLOAD_EXERCISE_PATH}",
            params={"filename": "held.png"},
            content=make_png(16, 8),
            headers={"content-type": "image/png"},
            timeout=120,
        )
    )


def long_poll(host: Host) -> dict[str, Any]:
    return in_background(
        lambda: httpx.get(
            f"{host.inner}{ORACLE_SOLUTION_PATH.format(subexerciseId=SUBEXERCISE)}",
            headers={AGENT_SECRET_HEADER: TEST_AGENT_SECRET},
            timeout=120,
        )
    )


def prepare(host: Host) -> None:
    answer = httpx.post(f"{host.inner}{PREPARE_PATH.format(subexerciseId=SUBEXERCISE)}", timeout=5)
    assert answer.status_code == 202


# --- (a), (b), (d) -------------------------------------------------------------------------


class TestOneCtrlCEndsItWithinTheBound:
    def test_prepare_long_poll_and_upload_then_sigint(self, setup: Setup) -> None:
        host = setup.start("first")
        host.wait_until_up()
        # The ports are bound by the host itself (order 54b), so uvicorn says
        # nothing about them — the host says it, in uvicorn's words.
        for port in setup.ports.values():
            host.wait_for(f"Uvicorn running on http://127.0.0.1:{port} (Press CTRL+C to quit)")
        prepare(host)
        host.wait_for(f"{STARTED} {SOLVER_SCHEMA}")
        polled = long_poll(host)
        upload(host)
        host.wait_for(f"{STARTED} {VISION_SCHEMA}")
        time.sleep(0.3)  # both requests are open now

        host.interrupt()
        took = host.exited_after(GRACE + TOLERANCE + 5)

        # (a) — within the bound plus tolerance, and not long before it: the
        # upload is what held the process, so the bound is what ended it.
        assert took is not None, "the host did not end:\n" + host.text()[-3000:]
        assert GRACE * 0.8 <= took <= GRACE + TOLERANCE, took
        assert host.process.returncode == 0
        # The long poll did not wait for the bound: its solve was cancelled at
        # the first signal, and it answered what rule Z asks for.
        assert polled.get("status") == 200 and '"status": "failed"' in polled["body"], polled
        assert polled["ended"] - host.signals[0] < AT_ONCE, "the long poll waited"
        # One line after the first signal, in numbers: two open requests (the
        # long poll and the upload), one running solve.
        assert (
            f"Waiting at most {GRACE} s for 2 open request(s); 1 running solve(s) are "
            f"cancelled now." in host.text()
        )
        assert "Traceback" not in host.text(), host.text()[-3000:]

        # (d) — every interrupted run stands in `runs`, as what it is, and no
        # solution came of it.
        assert setup.runs() == [
            ("b", SUBEXERCISE, CANCELLED_AT_SHUTDOWN_REASON),
            ("a", None, CANCELLED_AT_SHUTDOWN_REASON),
        ]
        assert setup.solutions() == []

        # (b) — every port is free: a second start on the same three succeeds,
        # and the next `prepare` starts the run again (and costs one).
        second = setup.start("second")
        second.wait_until_up()
        assert all(listening(port) for port in setup.ports.values()), setup.ports
        prepare(second)
        second.wait_for(f"{STARTED} {SOLVER_SCHEMA}")
        second.interrupt()
        again = second.exited_after(TOLERANCE)
        assert again is not None and again < AT_ONCE, again
        assert [row for row in setup.runs() if row[0] == "b"] == [
            ("b", SUBEXERCISE, CANCELLED_AT_SHUTDOWN_REASON)
        ] * 2
        assert not any(listening(port) for port in setup.ports.values())


# --- (c), (d) -----------------------------------------------------------------------------


class TestASecondCtrlCStopsAtOnce:
    def test_upload_then_two_sigints(self, setup: Setup) -> None:
        host = setup.start(
            "impatient", TIH_SHUTDOWN_GRACE_SECONDS=str(GRACE_FOR_THE_SECOND_SIGNAL)
        )
        host.wait_until_up()
        uploaded = upload(host)
        host.wait_for(f"{STARTED} {VISION_SCHEMA}")
        time.sleep(0.3)

        host.interrupt()
        time.sleep(0.5)
        host.interrupt()
        took = host.exited_after(GRACE_FOR_THE_SECOND_SIGNAL + TOLERANCE)

        assert took is not None, "the host did not end:\n" + host.text()[-3000:]
        after_the_second = time.monotonic() - host.signals[1]
        assert after_the_second <= AT_ONCE, (
            f"{after_the_second:.2f} s after the second signal — it waited "
            f"(bound {GRACE_FOR_THE_SECOND_SIGNAL} s)"
        )
        assert "Stopping now: 1 open request(s) cut off" in host.text()
        assert uploaded.get("ended") is not None
        # (d) on the forced way too: the lifespan is skipped by uvicorn under
        # `force_exit`, and the row still lands.
        assert setup.runs() == [("a", None, CANCELLED_AT_SHUTDOWN_REASON)]
        assert not any(listening(port) for port in setup.ports.values())


# --- A start that fails: one line, the last one -------------------------------------------


def last_line(host: Host) -> str:
    return host.lines()[-1]


class TestAFailedStartEndsWithOneReadableLine:
    def test_a_taken_port_is_named_last_and_the_database_is_not_opened(
        self, setup: Setup
    ) -> None:
        before = setup.database.read_bytes()
        with socket.socket() as squatter:
            squatter.bind(("127.0.0.1", setup.ports["admin"]))
            squatter.listen()
            host = setup.start("taken")
            host.process.wait(timeout=20)

        assert host.process.returncode == 3
        assert last_line(host) == port_taken_line(
            Door("TIH_ADMIN_PORT", "127.0.0.1", setup.ports["admin"])
        )
        assert f"lsof -nP -iTCP:{setup.ports['admin']} -sTCP:LISTEN" in last_line(host)
        assert setup.database.read_bytes() == before
        assert sorted(path.name for path in setup.database.parent.iterdir()) == ["tih.sqlite3"]
        for noise in ("Traceback", "Task exception was never retrieved", "Uvicorn running"):
            assert noise not in host.text(), noise

    def test_a_database_the_host_refuses_is_named_last(self, setup: Setup) -> None:
        # One step behind the code — read from the code, not written down: the
        # line stood on "8 … 9" until order 49 added a step, and it would have
        # needed a hand at every step after.
        behind = SCHEMA_VERSION - 1
        with closing(sqlite3.connect(setup.database)) as connection:
            connection.execute(f"PRAGMA user_version = {behind}")
        host = setup.start("refused")
        host.process.wait(timeout=20)

        assert host.process.returncode == 3
        assert last_line(host).startswith(
            f"The host did not start: Die Datenbank steht auf Version {behind}, "
            f"erwartet ist {SCHEMA_VERSION}."
        ), last_line(host)
        assert "python -m tools.datenbank migrieren" in last_line(host)
        for noise in ("Traceback", "Task exception was never retrieved", "SystemExit"):
            assert noise not in host.text(), noise
        assert not any(listening(port) for port in setup.ports.values())

    @pytest.mark.parametrize("value", REFUSED_GRACE_VALUES)
    def test_a_bound_out_of_its_range_stops_the_start_and_names_the_variable(
        self, setup: Setup, value: str
    ) -> None:
        host = setup.start(f"grace-{value}", TIH_SHUTDOWN_GRACE_SECONDS=value)
        host.process.wait(timeout=20)

        assert host.process.returncode == 3
        assert last_line(host).startswith(
            "The host did not start: TIH_SHUTDOWN_GRACE_SECONDS: "
        ), last_line(host)
        assert "Traceback" not in host.text()


# --- start.sh -----------------------------------------------------------------------------

START_SCRIPT = BAUM / "start.sh"
BASH = shutil.which("bash") or "/bin/bash"


def a_home(tmp_path: pathlib.Path, *, secrets: str | None) -> pathlib.Path:
    """A `$HOME` of its own, holding — if given — the one file outside the tree
    the script reads. The Python comes from the tree: the environment of
    docs/betrieb.md §0 is `.venv` next to the script, the one the suite runs in.
    """
    assert pathlib.Path(sys.prefix).resolve() == (BAUM / ".venv").resolve(), (
        f"The suite runs in {sys.prefix}, start.sh takes {BAUM / '.venv'}; "
        "run `uv sync --frozen --all-groups --python 3.12` in the tree."
    )
    home = tmp_path / "home"
    home.mkdir()
    if secrets is not None:
        folder = home / ".tutor-intelligence-host"
        folder.mkdir()
        (folder / "secrets").write_text(secrets, encoding="utf-8")
        (folder / "secrets").chmod(0o600)
    return home


def run_script(setup: Setup, home: pathlib.Path, name: str, **extra: str) -> Host:
    """`start.sh`, with the ports and the database **exported** — the script's
    defaults must give way to them."""
    environment = {
        name_: value
        for name_, value in setup.environment.items()
        if name_ not in {"TIH_AGENT_SECRET", "PYTHONPATH", "TIH_SHUTDOWN_GRACE_SECONDS"}
    }
    environment.update({"HOME": str(home), **extra})
    log = setup.folder / f"{name}.log"
    with log.open("wb") as handle:
        process = subprocess.Popen(  # noqa: S603 - the script of this tree, no input
            [BASH, str(START_SCRIPT)],
            cwd=setup.folder,
            env=environment,
            stdout=handle,
            stderr=subprocess.STDOUT,
        )
    host = Host(process, log, setup.ports)
    setup.launched.append(host)
    return host


class TestTheStartScript:
    def test_it_holds_no_secret_and_reads_only_the_one_file(self) -> None:
        script = START_SCRIPT.read_text(encoding="utf-8")
        code = [line for line in script.splitlines() if line.strip() and not line.startswith("#")]

        assert len(code) >= 20
        assert START_SCRIPT.stat().st_mode & 0o111, "start.sh is not executable"
        assert not [line for line in code if "SECRET" in line or "API_KEY" in line]
        # The one path outside the tree it reads, and the Python of the tree it runs.
        assert 'secrets="$HOME/.tutor-intelligence-host/secrets"' in code
        assert 'python="$PWD/.venv/bin/python"' in code
        # Defaults that give way to an exported environment — `:=`, never `=`.
        for variable in ("TIH_DB_PATH", "TIH_PORT", "TIH_PUBLIC_HOST", "TIH_PUBLIC_PORT",
                         "TIH_ADMIN_PORT"):
            assert any(line.startswith(f': "${{{variable}:=') for line in code), variable
        assert 'if ! check="$("$python" -m tools.datenbank stand --strict 2>&1)"; then' in code
        assert code[-1] == 'exec "$python" -m app.server'

    def test_a_database_behind_the_code_stops_it_and_the_last_line_names_the_command(
        self, setup: Setup, tmp_path: pathlib.Path
    ) -> None:
        with closing(sqlite3.connect(setup.database)) as connection:
            connection.execute("PRAGMA user_version = 8")
        before = setup.database.read_bytes()
        host = run_script(setup, a_home(tmp_path, secrets=None), "script-behind")
        host.process.wait(timeout=30)

        assert host.process.returncode == 1
        assert last_line(host) == (
            "Next: python -m tools.datenbank migrieren   — then run stand again."
        )
        assert "Not started — the database is not ready." in host.text()
        assert setup.database.read_bytes() == before
        assert not any(listening(port) for port in setup.ports.values())

    def test_it_starts_the_host_with_the_exported_ports_and_the_keys_of_the_file(
        self, setup: Setup, tmp_path: pathlib.Path
    ) -> None:
        home = a_home(tmp_path, secrets=f"TIH_AGENT_SECRET={TEST_AGENT_SECRET}\n")
        host = run_script(setup, home, "script-good")
        host.wait_until_up()

        ready = httpx.get(f"{host.inner}/health/ready", timeout=5).json()
        assert ready["agentRealm"] == "configured", ready
        assert all(listening(port) for port in setup.ports.values()), setup.ports

        host.interrupt()
        took = host.exited_after(TOLERANCE)
        assert took is not None and took < AT_ONCE, took
        assert host.process.returncode == 0
        assert not any(listening(port) for port in setup.ports.values())
