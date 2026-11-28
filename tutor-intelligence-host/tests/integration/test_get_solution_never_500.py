"""**`get_solution` never answers ElevenLabs with a 500** — order 54c, part 2.

> Und `get_solution` antwortet ElevenLabs nie mit 500.
>
> — order 54c, "Die eine Zusicherung", quoted, not translated

## What was found, and how

Rule Z has held since order 21 for everything a **run** can do: module B catches
whatever happens in its background task and answers `failed`. The lines *around*
the run had no net — composing the module, reading the subexercise, reading the
stored solution, building the answer. Driven in order 54c with a real process,
three listeners, over the outer port, three stored states answered `500`:

| State of the row | What raised |
|---|---|
| a `solution_md` longer than the answer allows | `ValidationError`, building `ready` |
| an `ambiguity` longer than the answer allows | `ValidationError`, building `blocked` |
| a `symbol_classes` column that is not JSON | `JSONDecodeError`, reading the subexercise |

No write path of the host produces such a row — the texts are cut or refused
when they are written (order 29a). They are rows written **past** the host: by
hand, by a tool, by a database from another time. And on the first two the
traceback uvicorn printed quoted the first and the last 24 characters of the
stored text: solution content in the terminal.

## What is held here

1. **The three ways, through the outer gate** — the object the operation uses
   (`aussen_app`), as ElevenLabs reaches the host: `200`, `failed`, no CORS.
2. **The property behind them**: whatever is raised around the read of the
   store (the route starts no run since modules B and C were removed), the answer
   is `200` and `failed` — a `HostError` that would be a 5xx included, and a
   module that cannot be composed.
3. **What stays an error on purpose**: an unknown id is `404`, an id beyond the
   bound `422` (rule Z, "echte Transportfehler"), and a cancellation travels —
   the shutdown of order 54b depends on it.
4. **The line in the log** names the type of the exception and never its text.
5. **A real process** — `python -m app.server`, three listeners, the outer port:
   the three ways answer `200`, and nothing the process wrote carries a
   traceback or a piece of the stored text. Only a process shows that: the
   traceback was uvicorn's, and in-process there is no uvicorn.
"""

from __future__ import annotations

import asyncio
import json
import os
import pathlib
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import closing
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from app.aussen import aussen_app
from app.core.config import Settings
from app.core.errors import ErrorCode, HostError
from app.core.ids import FixedClock, SequenceIdFactory
from app.core.middleware import AGENT_SECRET_HEADER
from app.main import create_app
from app.oracle import router_agent
from app.oracle.composition import install_oracle_module
from app.oracle.limits import MAX_ID_LENGTH
from app.oracle.router_agent import ORACLE_SOLUTION_PATH
from app.storage.inhalte import MAX_AMBIGUITY, MAX_SOLUTION_MD
from app.storage.konfiguration import KonfigurationsError
from tests.admin_support import every_log_line
from tests.baum import BAUM
from tests.conftest import TEST_AGENT_SECRET, agent_headers, run_lifespan
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import make_module

#: What pydantic quotes of a string that is too long: its first and its last
#: characters. Both ends of the stored texts below are recognisable, so that a
#: search of the process output finds a quoted piece — or shows there is none.
STORED_HEAD = "HEAD-OF-A-STORED-TEXT-54C"
STORED_TAIL = "TAIL-OF-A-STORED-TEXT-54C"

SHEET = "ex_never_500"
HEALTHY = "sub_healthy_54c"
CREATED = "2026-10-04T06:00:00+00:00"


def stored_text(length: int) -> str:
    """A text of exactly `length` characters with recognisable ends."""
    filling = length - len(STORED_HEAD) - len(STORED_TAIL)
    assert filling > 0
    return STORED_HEAD + "x" * filling + STORED_TAIL


def subexercise_row(
    subexercise_id: str, ordinal: int, *, ambiguity: str | None = None, classes: str = "[]"
) -> tuple[str, tuple[Any, ...]]:
    return (
        "INSERT INTO subexercises (id, exercise_id, ordinal, label, subexercise_md, "
        "ambiguity, symbol_classes, sol_counter, created_at, symbol_classes_locked) "
        "VALUES (?, ?, ?, ?, 'Compute $1 + 1$.', ?, ?, 0, ?, 0)",
        (subexercise_id, SHEET, ordinal, f"probe {ordinal}", ambiguity, classes, CREATED),
    )


def solution_rows(subexercise_id: str, solution_md: str) -> list[tuple[str, tuple[Any, ...]]]:
    return [
        (
            "INSERT INTO solutions (id, subexercise_id, version, solution_md, solution_json, "
            "origin, created_at) VALUES (?, ?, 1, ?, NULL, 'solver', ?)",
            (f"sol_of_{subexercise_id}", subexercise_id, solution_md, CREATED),
        ),
        ("UPDATE subexercises SET sol_counter = 1 WHERE id = ?", (subexercise_id,)),
    ]


#: **The three ways of order 54c** — id of the subexercise → the statements that
#: write its row **past the host's checks**, and the type the read raises.
ROWS_THE_ANSWER_CANNOT_CARRY: dict[str, tuple[list[tuple[str, tuple[Any, ...]]], str]] = {
    "sub_solution_too_long": (
        [
            subexercise_row("sub_solution_too_long", 11),
            *solution_rows("sub_solution_too_long", stored_text(MAX_SOLUTION_MD + 1)),
        ],
        "ValidationError",
    ),
    "sub_ambiguity_too_long": (
        [subexercise_row("sub_ambiguity_too_long", 12, ambiguity=stored_text(MAX_AMBIGUITY + 1))],
        "ValidationError",
    ),
    "sub_classes_not_json": (
        [subexercise_row("sub_classes_not_json", 13, classes="{")],
        "JSONDecodeError",
    ),
}

#: The sheet, and one row that is in order — the positive control of every proof.
ROWS_IN_ORDER: list[tuple[str, tuple[Any, ...]]] = [
    (
        "INSERT INTO exercises (id, user_id, source_file, created_at, curated, origin) "
        "VALUES (?, NULL, 'never-500.png', ?, 0, 'upload')",
        (SHEET, CREATED),
    ),
    subexercise_row(HEALTHY, 1),
    *solution_rows(HEALTHY, "A stored solution of ordinary length."),
]


def every_statement() -> list[tuple[str, tuple[Any, ...]]]:
    statements = list(ROWS_IN_ORDER)
    for rows, _ in ROWS_THE_ANSWER_CANNOT_CARRY.values():
        statements.extend(rows)
    return statements


#: The text an exception of the proofs below carries — searched for in every
#: answer and every log line.
EXCEPTION_TEXT = "TEXT-OF-THE-EXCEPTION-54C-never-in-an-answer-or-a-line"

#: **What may be raised around the read** — name → the exception. Ordinary
#: exceptions, the one a closed database raises, a refused configuration row,
#: and every `HostError` whose status would be a 5xx.
FAILURES_AROUND_THE_READ: dict[str, Exception] = {
    "RuntimeError": RuntimeError(EXCEPTION_TEXT),
    "KeyError": KeyError(EXCEPTION_TEXT),
    "ProgrammingError": sqlite3.ProgrammingError(EXCEPTION_TEXT),
    "OperationalError": sqlite3.OperationalError(EXCEPTION_TEXT),
    "KonfigurationsError": KonfigurationsError(EXCEPTION_TEXT),
    "HostError internal_error": HostError(ErrorCode.INTERNAL_ERROR, {"text": EXCEPTION_TEXT}),
    "HostError service_not_ready": HostError(ErrorCode.SERVICE_NOT_READY),
    "HostError provider_unavailable": HostError(ErrorCode.PROVIDER_UNAVAILABLE),
    "HostError provider_not_configured": HostError(ErrorCode.PROVIDER_NOT_CONFIGURED),
    "HostError request_timeout": HostError(ErrorCode.REQUEST_TIMEOUT),
}

#: **What stays an error envelope** — a `HostError` below 500 raised inside → its status.
ERRORS_THAT_PASS: dict[str, tuple[HostError, int]] = {
    "not_found": (HostError(ErrorCode.NOT_FOUND, {"module": "oracle"}), 404),
    "validation_failed": (HostError(ErrorCode.VALIDATION_FAILED), 422),
    "contract_mismatch": (HostError(ErrorCode.CONTRACT_MISMATCH), 400),
}


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(ROWS_THE_ANSWER_CANNOT_CARRY) == 3
    assert len(ROWS_IN_ORDER) == 4
    assert len(FAILURES_AROUND_THE_READ) == 10
    assert len(ERRORS_THAT_PASS) == 3
    # The texts really are one character over what the answer allows — a row
    # within the bound would prove nothing.
    assert len(stored_text(MAX_SOLUTION_MD + 1)) == MAX_SOLUTION_MD + 1
    assert len(stored_text(MAX_AMBIGUITY + 1)) == MAX_AMBIGUITY + 1


def path_of(subexercise_id: str) -> str:
    return ORACLE_SOLUTION_PATH.format(subexerciseId=subexercise_id)


def failed(subexercise_id: str) -> dict[str, str]:
    """The whole body of `failed` — two members, as a failed run answers."""
    return {"subexerciseId": subexercise_id, "status": "failed"}


# --- In-process: the built app behind the outer gate ----------------------------------------


@pytest.fixture
async def built(settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory) -> Any:
    app = create_app(settings, clock=clock, id_factory=id_factory)
    install_oracle_module(
        app, make_module(settings, RoutedProvider(), id_factory, app.state.datenbank)
    )
    for statement, values in every_statement():
        app.state.datenbank.ausfuehren(statement, values)
    async with run_lifespan(app):
        yield app


@pytest.fixture
async def outside(built: Any) -> AsyncIterator[httpx.AsyncClient]:
    """The way ElevenLabs takes: through `AussenTor`, built as `app/server.py` builds it.

    `raise_app_exceptions=False` is the operation's view: a server answers 500
    where the test transport would carry the exception into the test — and hide
    exactly the answer these proofs are about.
    """
    transport = httpx.ASGITransport(app=aussen_app(built), raise_app_exceptions=False)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://outside.test", headers=agent_headers()
    ) as client:
        yield client


class TestTheThreeWaysOfOrder54c:
    @pytest.mark.parametrize("subexercise_id", sorted(ROWS_THE_ANSWER_CANNOT_CARRY))
    async def test_a_row_the_answer_cannot_carry_is_failed_and_200(
        self, outside: httpx.AsyncClient, subexercise_id: str
    ) -> None:
        with every_log_line() as lines:
            answer = await outside.get(
                path_of(subexercise_id), headers={"origin": "http://localhost:5173"}
            )

        assert answer.status_code == 200
        assert answer.json() == failed(subexercise_id)
        assert answer.headers["cache-control"] == "no-store"
        assert "access-control-allow-origin" not in answer.headers
        errors = [json.loads(line) for line in lines if '"event":"internal_error"' in line]
        assert [(error["level"], error["reason"], error["path"]) for error in errors] == [
            ("ERROR", ROWS_THE_ANSWER_CANNOT_CARRY[subexercise_id][1], path_of(subexercise_id))
        ]
        assert not [line for line in lines if STORED_HEAD in line or STORED_TAIL in line]

    async def test_the_row_in_order_is_ready_the_proofs_do_not_fail_everything(
        self, outside: httpx.AsyncClient
    ) -> None:
        answer = await outside.get(path_of(HEALTHY))

        assert answer.status_code == 200
        assert answer.json() == {
            "subexerciseId": HEALTHY,
            "status": "ready",
            "solutionMd": "A stored solution of ordinary length.",
        }


class TestWhateverIsRaisedAroundTheRead:
    @pytest.mark.parametrize("name", sorted(FAILURES_AROUND_THE_READ))
    async def test_the_answer_is_200_and_failed_and_carries_no_text(
        self,
        built: Any,
        outside: httpx.AsyncClient,
        monkeypatch: pytest.MonkeyPatch,
        name: str,
    ) -> None:
        failure = FAILURES_AROUND_THE_READ[name]

        def raising(inhalte: Any, subexercise_id: str, *, retry_after: Any) -> Any:
            raise failure

        monkeypatch.setattr(router_agent, "read_solution", raising)
        with every_log_line() as lines:
            answer = await outside.get(path_of(HEALTHY))

        assert answer.status_code == 200
        assert answer.json() == failed(HEALTHY)
        errors = [json.loads(line) for line in lines if '"event":"internal_error"' in line]
        assert [error["reason"] for error in errors] == [type(failure).__name__]
        assert len(lines) >= 8, "a search over no lines finds nothing"
        assert EXCEPTION_TEXT not in answer.text
        assert not [line for line in lines if EXCEPTION_TEXT in line]

    async def test_a_module_that_cannot_be_composed_is_failed_too(
        self, outside: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The module composes itself at the first request (`composition.py`) —
        a configuration row it reads and cannot accept raises there, for every
        id, known or not.
        """

        def refusing(app: Any) -> Any:
            raise KonfigurationsError(EXCEPTION_TEXT)

        monkeypatch.setattr(router_agent, "get_oracle_module", refusing)

        known = await outside.get(path_of(HEALTHY))
        unknown = await outside.get(path_of("sub_nobody_knows"))

        assert (known.status_code, known.json()) == (200, failed(HEALTHY))
        assert (unknown.status_code, unknown.json()) == (200, failed("sub_nobody_knows"))

    async def test_the_longest_id_the_route_takes_can_be_answered_failed(
        self, built: Any, outside: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The net builds its answer from the id of the path — which must fit."""

        def raising(inhalte: Any, subexercise_id: str, *, retry_after: Any) -> Any:
            raise RuntimeError(EXCEPTION_TEXT)

        monkeypatch.setattr(router_agent, "read_solution", raising)
        longest = "a" * MAX_ID_LENGTH

        answer = await outside.get(path_of(longest))

        assert (answer.status_code, answer.json()) == (200, failed(longest))


class TestWhatStaysAnErrorOnPurpose:
    async def test_an_unknown_id_is_404_and_an_id_beyond_the_bound_422(
        self, outside: httpx.AsyncClient
    ) -> None:
        unknown = await outside.get(path_of("sub_nobody_knows"))
        too_long = await outside.get(path_of("a" * (MAX_ID_LENGTH + 1)))
        no_secret = await outside.get(path_of(HEALTHY), headers={AGENT_SECRET_HEADER: "wrong"})

        assert unknown.status_code == 404
        assert unknown.json()["error"]["details"] == {
            "module": "oracle",
            "reason": "no_subexercise",
        }
        assert too_long.status_code == 422
        assert no_secret.status_code == 404

    @pytest.mark.parametrize("name", sorted(ERRORS_THAT_PASS))
    async def test_a_host_error_below_500_keeps_its_status(
        self,
        built: Any,
        outside: httpx.AsyncClient,
        monkeypatch: pytest.MonkeyPatch,
        name: str,
    ) -> None:
        failure, status = ERRORS_THAT_PASS[name]

        def raising(inhalte: Any, subexercise_id: str, *, retry_after: Any) -> Any:
            raise failure

        monkeypatch.setattr(router_agent, "read_solution", raising)

        answer = await outside.get(path_of(HEALTHY))

        assert answer.status_code == status
        assert answer.json()["error"]["code"] == name

    async def test_a_cancellation_travels(
        self, built: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Order 54b cancels open requests at shutdown. A net that answered
        `failed` to a cancellation would hold the request the shutdown ends.
        """

        def cancelled(inhalte: Any, subexercise_id: str, *, retry_after: Any) -> Any:
            raise asyncio.CancelledError

        monkeypatch.setattr(router_agent, "read_solution", cancelled)
        request = SimpleNamespace(app=built, url=SimpleNamespace(path=path_of(HEALTHY)))

        with pytest.raises(asyncio.CancelledError):
            await router_agent.solution(request, HEALTHY)  # type: ignore[arg-type]


# --- A real process: three listeners, the outer port ----------------------------------------


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def wait_until_up(process: subprocess.Popen[bytes], inner: int, log: pathlib.Path) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        assert process.poll() is None, log.read_text(encoding="utf-8", errors="replace")[-3000:]
        try:
            if httpx.get(f"http://127.0.0.1:{inner}/health/live", timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    raise AssertionError("the host did not come up")


@pytest.fixture
def running_host(
    _eingerichtete_vorlage: pathlib.Path, tmp_path: pathlib.Path
) -> Iterator[tuple[Callable[[str], httpx.Response], Callable[[], str]]]:
    """`python -m app.server` on three free ports, branch `replay`, over a copy of
    the prepared database with the rows of this file in it. Yields a call over the
    **outer** port and a reader of everything the process wrote.
    """
    database = tmp_path / "db" / "tih.sqlite3"
    database.parent.mkdir()
    shutil.copy(_eingerichtete_vorlage, database)
    with closing(sqlite3.connect(database)) as connection, connection:
        for statement, values in every_statement():
            connection.execute(statement, values)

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
        }
    )
    log = tmp_path / "host.log"
    with log.open("wb") as handle:
        process = subprocess.Popen(
            [sys.executable, "-B", "-m", "app.server"],
            cwd=BAUM,
            env=environment,
            stdout=handle,
            stderr=subprocess.STDOUT,
        )
    try:
        wait_until_up(process, ports["inner"], log)

        def ask(subexercise_id: str) -> httpx.Response:
            return httpx.get(
                f"http://127.0.0.1:{ports['outer']}{path_of(subexercise_id)}",
                headers=agent_headers(),
                timeout=30,
            )

        yield ask, lambda: log.read_text(encoding="utf-8", errors="replace")
    finally:
        # Never leave a host behind — stopped by its PID, never by a name.
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)


class TestARealProcessOverTheOuterPort:
    def test_the_three_ways_answer_200_and_nothing_written_quotes_a_row(
        self, running_host: tuple[Callable[[str], httpx.Response], Callable[[], str]]
    ) -> None:
        ask, written = running_host

        answers = {name: ask(name) for name in ROWS_THE_ANSWER_CANNOT_CARRY}
        healthy = ask(HEALTHY)
        unknown = ask("sub_nobody_knows")

        assert {name: answer.status_code for name, answer in answers.items()} == dict.fromkeys(
            ROWS_THE_ANSWER_CANNOT_CARRY, 200
        )
        assert {name: answer.json() for name, answer in answers.items()} == {
            name: failed(name) for name in ROWS_THE_ANSWER_CANNOT_CARRY
        }
        # The controls: this process answers, the secret fits, and it can say
        # something else than `failed`.
        assert (healthy.status_code, healthy.json()["status"]) == (200, "ready")
        assert unknown.status_code == 404

        output = written()
        lines = [line for line in output.splitlines() if line.strip()]
        assert len(lines) >= 10, "a search over no output finds nothing"
        assert "Traceback" not in output
        assert "Exception in ASGI application" not in output
        assert STORED_HEAD not in output and STORED_TAIL not in output
        reasons = sorted(
            json.loads(line)["reason"] for line in lines if '"event":"internal_error"' in line
        )
        assert reasons == sorted(reason for _, reason in ROWS_THE_ANSWER_CANNOT_CARRY.values())
