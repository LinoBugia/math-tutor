"""**`POST /api/subexercises/{subexerciseId}/prepare`** — order 54 §2, driven.

> DIE EIGENSCHAFT, AN DER DIESER AUFTRAG HÄNGT: `POST
> /api/subexercises/{id}/prepare` antwortet BYTEGLEICH, egal ob keine Lösung da
> ist, ein Lauf läuft, eine Lösung (auch kuratiert) existiert oder die
> Teilaufgabe unklar ist — und zwar bevor irgendetwas nachgesehen wird. Ein Test
> fährt alle vier Zustände. Eine Aufzählung verbotener Feldnamen wäre schwächer.
>
> — the start prompt of order 54, quoted, not translated

What this file holds, in the order of the order:

1. **The four states, byte for byte** (`TestTheAnswerIsTheSameInEveryState`):
   status, every header with its value in its order, and the body — compared
   as bytes, the curated solution as a fifth case. **And the background did
   what `get-solution` would have done** in each of them; an answer that is the
   same because nothing happens behind it would pass the comparison and fail
   the order.
2. **The answer leaves before the solution is looked at** — twice. On the ASGI
   level (`TestTheAnswerComesFirst`): the last byte of the answer is handed to
   the server before the subexercise, the branch or the stock is read; before
   it stands exactly one query, and it reads the key alone. And over a **real
   socket** (`TestTheClockSaysNothing`): with a stock that takes two seconds to
   read, the answer arrives in well under one.
3. **Unknown id: 404**, like the other client routes.
4. **One run, not two**, when `prepare` and `get-solution` arrive at once — in
   both orders and all at once (`TestOneRunNotTwo`).
5. **Cost cap and rate limit unchanged**; a refused run changes nothing in the
   answer and stands in the log and in `runs`.
6. **Never on the outer way** — a client route for the start check, 404 from
   outside, and a start that stops when an agent route claims the path.
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import socket
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from typing import Any

import httpx
import pytest

from app.aussen import (
    RealmUeberschneidungError,
    aussen_app,
    aussen_erreichbare_pfade,
    innen_erreichbare_pfade,
)
from app.core.config import Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import create_app
from app.oracle import prepare
from app.oracle.composition import get_oracle_module, install_oracle_module
from app.oracle.provider import OracleProviderRequest, OracleProviderResult, ProviderUsage
from app.oracle.router_agent import ORACLE_SOLUTION_PATH
from app.oracle.router_client import EXERCISE_PATH, PREPARE_PATH
from app.oracle.solver.service import LoesungsModul
from app.storage.datenbank import Datenbank, verbinde
from app.storage.inhalte import Inhalte
from tests.admin_support import NOWHERE, comparable, every_log_line
from tests.conftest import agent_headers, konfiguriere, run_lifespan
from tests.oracle import builders
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import make_module

#: One request id for every request of a comparison: it is the one header that
#: differs per request **by design**, and the property is about the state of the
#: host, not about the request. With the same id sent, the headers must be the
#: same bytes — no header is masked.
SAME_REQUEST_ID = "req-prepare-54-same"

#: The states of order 54 §2 — and the curated solution as a case of its own
#: ("eine Lösung (auch kuratiert)"). Name → subexercise id.
STATES: dict[str, str] = {
    "no solution, a run starts": "sub_state_none",
    "a run is already going": "sub_state_running",
    "a solution is stored": "sub_state_stored",
    "a curated solution is stored": "sub_state_curated",
    "the subexercise is unclear": "sub_state_unclear",
}


def test_the_states_are_the_four_of_the_order_and_the_curated_case() -> None:
    assert len(STATES) == 5
    assert len(set(STATES.values())) == 5


class HoldingSolver:
    """Module B's provider that answers only when the test lets it — and counts.

    The tool for everything about **order** (the pattern of
    `tests/oracle/test_zwei_schreiber.py`): a test that hoped for machine speed
    would be red on a slow day and green on a fast one without a line changing.
    """

    def __init__(self) -> None:
        self.release = asyncio.Event()
        self.started = asyncio.Event()
        self.calls: list[OracleProviderRequest] = []

    @property
    def provider(self) -> str:
        return "fake-provider"

    @property
    def model(self) -> str:
        return "fake-model-1"

    @property
    def available(self) -> bool:
        return True

    async def complete(self, request: OracleProviderRequest) -> OracleProviderResult:
        self.calls.append(request)
        self.started.set()
        await self.release.wait()
        return OracleProviderResult(
            payload=builders.solver_output(),
            provider=self.provider,
            model=self.model,
            latency_ms=1.0,
            usage=ProviderUsage(input_tokens=10, output_tokens=20),
        )


def lay_down_the_states(datenbank: Datenbank) -> None:
    """One subexercise per state, each on its own sheet, each with its own text."""
    for name, subexercise_id in STATES.items():
        builders.lege_teilaufgabe_an(
            datenbank,
            teilaufgabe_id=subexercise_id,
            aufgabe_id=f"ex_{subexercise_id}",
            subexercise_md=f"State {subexercise_id}: solve $x + 1 = 3$.",
            ambiguity="the exponent is unreadable" if "unclear" in name else None,
        )
    builders.lege_loesung_an(
        datenbank, teilaufgabe_id=STATES["a solution is stored"], loesung_id="sol_stored"
    )
    builders.lege_loesung_an(
        datenbank,
        teilaufgabe_id=STATES["a curated solution is stored"],
        loesung_id="sol_curated",
        origin="curated",
    )


async def until(condition: Callable[[], bool], *, seconds: float = 5.0) -> None:
    """Gives the loop turns until `condition` holds — or fails after `seconds`.

    A background solve reaches its provider a few awaits after it was started;
    a test that checked at once would depend on the speed of the machine.
    """
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "the condition never held"
        await asyncio.sleep(0.01)


def runs_of(datenbank: Datenbank, subexercise_id: str) -> int:
    row = datenbank.eine_zeile(
        "SELECT COUNT(*) AS n FROM runs WHERE subexercise_id = ?", (subexercise_id,)
    )
    assert row is not None
    return int(row["n"])


@asynccontextmanager
async def app_with(
    settings: Settings,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    provider: Any,
) -> AsyncIterator[Any]:
    app = create_app(settings, clock=clock, id_factory=id_factory)
    install_oracle_module(
        app, make_module(settings, provider, id_factory, app.state.datenbank, clock)
    )
    async with run_lifespan(app):
        yield app


def browser(app: Any) -> httpx.AsyncClient:
    """A client **without** the agent secret — what a browser is."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://host.test")


def agent(app: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://host.test", headers=agent_headers()
    )


def path_of(subexercise_id: str) -> str:
    return PREPARE_PATH.format(subexerciseId=subexercise_id)


def as_bytes(answer: httpx.Response) -> tuple[int, list[tuple[bytes, bytes]], bytes]:
    """Status, **every** header with its value in its order, and the body — raw."""
    return answer.status_code, list(answer.headers.raw), answer.content


# --- 1. The four states, byte for byte ------------------------------------------------------


class TestTheAnswerIsTheSameInEveryState:
    async def test_status_headers_and_body_are_the_same_bytes_in_every_state(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        provider = HoldingSolver()
        async with app_with(settings, clock, id_factory, provider) as app:
            datenbank: Datenbank = app.state.datenbank
            lay_down_the_states(datenbank)
            async with browser(app) as client, agent(app) as tool:
                # "A run is already going": the agent asked, the provider holds.
                going = asyncio.create_task(
                    tool.get(
                        ORACLE_SOLUTION_PATH.format(subexerciseId=STATES["a run is already going"])
                    )
                )
                await asyncio.wait_for(provider.started.wait(), timeout=5)
                assert len(provider.calls) == 1

                answers = {
                    name: as_bytes(
                        await client.post(
                            path_of(subexercise_id), headers={"x-request-id": SAME_REQUEST_ID}
                        )
                    )
                    for name, subexercise_id in STATES.items()
                }

                # **The property.** One answer, five times.
                first = next(iter(answers.values()))
                for name, answer in answers.items():
                    assert answer == first, f"{name!r} answers differently: {answer} != {first}"
                status, headers, body = first
                assert status == prepare.ACCEPTED_STATUS == 202
                assert body == json.dumps(prepare.accepted_payload()).encode("utf-8")
                assert (b"cache-control", b"no-store") in headers
                assert (b"x-request-id", SAME_REQUEST_ID.encode()) in headers

                # **And behind the same answer, what get-solution would have done.**
                # The run of "none" started; "running" found the run that runs.
                await until(lambda: len(provider.calls) >= 2)
                await asyncio.sleep(0.05)
                assert len(provider.calls) == 2, "prepare started a run it should have found"
                provider.release.set()
                assert (await going).json()["status"] == "ready"
                started = await tool.get(
                    ORACLE_SOLUTION_PATH.format(subexerciseId=STATES["no solution, a run starts"])
                )
                assert started.json()["status"] == "ready"

            assert len(provider.calls) == 2, "a second paid run"
            assert {name: runs_of(datenbank, sub) for name, sub in STATES.items()} == {
                "no solution, a run starts": 1,
                "a run is already going": 1,
                "a solution is stored": 0,
                "a curated solution is stored": 0,
                "the subexercise is unclear": 0,
            }

    async def test_the_answer_says_nothing_after_the_solve_either(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """The same subexercise before and after its solution was written — the
        answer is the same bytes. (The four states above are four subexercises;
        this is one subexercise in two of them.)
        """
        async with app_with(settings, clock, id_factory, RoutedProvider()) as app:
            builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id="sub_before_after")
            async with browser(app) as client, agent(app) as tool:
                before = as_bytes(
                    await client.post(
                        path_of("sub_before_after"), headers={"x-request-id": SAME_REQUEST_ID}
                    )
                )
                solved = await tool.get(
                    ORACLE_SOLUTION_PATH.format(subexerciseId="sub_before_after")
                )
                assert solved.json()["status"] == "ready"
                after = as_bytes(
                    await client.post(
                        path_of("sub_before_after"), headers={"x-request-id": SAME_REQUEST_ID}
                    )
                )

        assert before == after


# --- 2. The answer comes first ------------------------------------------------------------


def asgi_scope(path: str, *, method: str = "POST") -> dict[str, Any]:
    """A scope as uvicorn builds it — no secret, no origin: a browser on this machine."""
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("latin-1"),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"127.0.0.1:8080"), (b"x-request-id", SAME_REQUEST_ID.encode())],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8080),
    }


@contextmanager
def what_happens_in_order(
    datenbank: Datenbank, monkeypatch: pytest.MonkeyPatch
) -> Iterator[list[str]]:
    """Every statement the database runs, every look at the subexercise, the
    branch and the stock — and the moment the answer's last byte is handed on —
    in one list.

    The statements come from the **connection** (`set_trace_callback`): what
    SQLite actually executes, once each, whichever helper of `Datenbank` sent it
    — the way order 46 traced "kein halbes Blatt". The three looks are installed
    on the **classes**, so that nothing can take a way around them.
    """
    events: list[str] = []

    def recording(name: str, original: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
            events.append(name)
            return original(self, *args, **kwargs)

        return wrapper

    monkeypatch.setattr(Inhalte, "teilaufgabe", recording("subexercise", Inhalte.teilaufgabe))
    monkeypatch.setattr(Inhalte, "juengste_loesung", recording("stock", Inhalte.juengste_loesung))
    monkeypatch.setattr(LoesungsModul, "branch_for", recording("branch", LoesungsModul.branch_for))
    datenbank.verbindung.set_trace_callback(lambda statement: events.append(f"sql: {statement}"))
    try:
        yield events
    finally:
        datenbank.verbindung.set_trace_callback(None)


async def drive_raw(app: Any, path: str, events: list[str]) -> list[dict[str, Any]]:
    """One request through the whole middleware chain, at the ASGI level."""
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)
        if message["type"] == "http.response.body" and not message.get("more_body", False):
            events.append("ANSWER SENT")

    await app(asgi_scope(path), receive, send)
    return sent


#: What the answer may be preceded by: the one query §2 demands for the 404 —
#: as SQLite runs it, with the id bound.
EXISTENCE_QUERY = "sql: SELECT 1 FROM subexercises WHERE id = '{subexercise_id}'"

#: What reads the state of a solution — none of it may come before the answer.
LOOKS_AT_THE_SOLUTION = ("subexercise", "branch", "stock")


class TestTheAnswerComesFirst:
    @pytest.mark.parametrize("state", sorted(STATES))
    async def test_before_the_answer_stands_one_query_and_it_reads_the_key_alone(
        self,
        settings: Settings,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        monkeypatch: pytest.MonkeyPatch,
        state: str,
    ) -> None:
        provider = HoldingSolver()
        async with app_with(settings, clock, id_factory, provider) as app, agent(app) as tool:
            lay_down_the_states(app.state.datenbank)
            going: asyncio.Task[httpx.Response] | None = None
            if state == "a run is already going":
                going = asyncio.create_task(
                    tool.get(ORACLE_SOLUTION_PATH.format(subexerciseId=STATES[state]))
                )
                await asyncio.wait_for(provider.started.wait(), timeout=5)
            # The module is composed at its first use — config rows, prompts. That
            # is not this request's work and happens the same in every state.
            get_oracle_module(app)

            with what_happens_in_order(app.state.datenbank, monkeypatch) as events:
                sent = await drive_raw(app, path_of(STATES[state]), events)

            provider.release.set()
            if going is not None:
                assert (await going).json()["status"] == "ready"

        assert sent[0]["status"] == 202
        answer = events.index("ANSWER SENT")
        assert events[:answer] == [EXISTENCE_QUERY.format(subexercise_id=STATES[state])], events[
            : answer + 1
        ]
        after = events[answer + 1 :]
        assert "branch" in after and "subexercise" in after, (
            f"the background did not look at all — the answer would be the same because "
            f"nothing happens behind it: {after}"
        )
        if "unclear" not in state:
            assert "stock" in after, after
        for name in LOOKS_AT_THE_SOLUTION:
            assert name not in events[:answer], (name, events)

    def test_the_names_that_may_not_come_first_are_three(self) -> None:
        assert len(LOOKS_AT_THE_SOLUTION) == 3


def test_the_existence_query_reads_the_key_and_no_column() -> None:
    """The one query before the answer — read off the source, not assumed."""
    import inspect

    source = inspect.getsource(Inhalte.subexercise_exists)

    assert "SELECT 1 FROM subexercises WHERE id = ?" in source
    assert "sol_counter" not in source.split('"""')[-1]
    assert "solutions" not in source.split('"""')[-1]


# --- 2b. The clock says nothing — over a real socket --------------------------------------

#: How long the stock takes to read in the timing proof, in seconds.
SLOW_STOCK_SECONDS = 2.0


class TestTheClockSaysNothing:
    def test_with_a_slow_stock_the_answer_is_still_out_at_once(
        self,
        settings: Settings,
        eingerichteter_pfad: pathlib.Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """**The time** (order 54 §2: "damit auch die Zeit nichts verrät").

        A real uvicorn on a real port of this machine, the stock of a solved
        subexercise made to take two seconds. The answer must be at the client
        in well under one — which it can only be if the stock is read **after**
        the last byte left. And the stock **was** read, after: otherwise the
        answer would be fast because nothing happens behind it.
        """
        stock_read = threading.Event()
        original = Inhalte.juengste_loesung

        def slow_stock(self: Inhalte, teilaufgabe_id: str) -> Any:
            time.sleep(SLOW_STOCK_SECONDS)
            found = original(self, teilaufgabe_id)
            stock_read.set()
            return found

        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            builders.lege_teilaufgabe_an(datenbank, teilaufgabe_id="sub_timed")
            builders.lege_loesung_an(datenbank, teilaufgabe_id="sub_timed", loesung_id="sol_t")
        monkeypatch.setattr(Inhalte, "juengste_loesung", slow_stock)

        with real_server(settings) as base:
            beginning = time.perf_counter()
            answer = httpx.post(f"{base}{path_of('sub_timed')}", timeout=10)
            elapsed = time.perf_counter() - beginning
            assert stock_read.wait(timeout=10), "the background never read the stock"

        assert answer.status_code == 202
        assert elapsed < SLOW_STOCK_SECONDS / 2, (
            f"the answer took {elapsed:.2f} s against a stock of {SLOW_STOCK_SECONDS} s — "
            f"it waited for the stock"
        )


@contextmanager
def real_server(settings: Settings) -> Iterator[str]:
    """The app on a real socket of `127.0.0.1`, served by uvicorn in a thread.

    The app is built **in** the server's thread, on its event loop — the way
    `app/server.py` builds it. The socket is bound here first, so the port is
    known before the server runs.
    """
    import uvicorn

    listening = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listening.bind(("127.0.0.1", 0))
    port = listening.getsockname()[1]
    holder: dict[str, Any] = {}

    def serve() -> None:
        try:
            app = create_app(settings, clock=FixedClock(), id_factory=SequenceIdFactory())
            install_oracle_module(
                app,
                make_module(settings, RoutedProvider(), SequenceIdFactory(), app.state.datenbank),
            )
            server = uvicorn.Server(
                uvicorn.Config(
                    app,
                    lifespan="on",
                    log_config=None,
                    access_log=False,
                    http="h11",
                    ws="none",
                )
            )
            holder["server"] = server
            asyncio.run(server.serve(sockets=[listening]))
        except BaseException as failure:  # noqa: BLE001 - reported to the test below
            holder["failure"] = failure

    thread = threading.Thread(target=serve, name="prepare-timing-server", daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not getattr(holder.get("server"), "started", False):
        assert "failure" not in holder, holder.get("failure")
        assert time.monotonic() < deadline, "the server did not start"
        time.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        holder["server"].should_exit = True
        thread.join(timeout=10)
        listening.close()
        assert "failure" not in holder, holder.get("failure")


# --- 3. Unknown id -------------------------------------------------------------------------


class TestAnUnknownIdIsNotFound:
    async def test_an_unknown_id_is_404_like_at_the_other_client_routes(self, app: Any) -> None:
        async with run_lifespan(app), browser(app) as client:
            unknown = await client.post(path_of("sub_nowhere"))
            no_sheet = await client.get(EXERCISE_PATH.format(exerciseId="ex_nowhere"))

        assert unknown.status_code == no_sheet.status_code == 404
        assert unknown.json()["error"]["code"] == no_sheet.json()["error"]["code"] == "not_found"
        assert unknown.json()["error"]["details"] == {
            "module": "oracle",
            "reason": "no_subexercise",
        }

    async def test_an_id_out_of_range_is_refused_like_at_the_other_routes(self, app: Any) -> None:
        async with run_lifespan(app), browser(app) as client:
            answer = await client.post(path_of("x" * 201))

        assert answer.status_code == 422
        assert answer.json()["error"]["code"] == "validation_failed"


# --- 4. One run, not two ------------------------------------------------------------------


class TestOneRunNotTwo:
    """> Kommen `prepare` und `get-solution` gleichzeitig an, entsteht höchstens ein
    > Lauf. Das muss ein Test belegen, der beide nebenläufig auslöst.
    > — order 54 §2, quoted
    """

    async def test_prepare_first_then_get_solution_one_run(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        provider = HoldingSolver()
        async with app_with(settings, clock, id_factory, provider) as app:
            builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id="sub_race_1")
            async with browser(app) as client, agent(app) as tool:
                assert (await client.post(path_of("sub_race_1"))).status_code == 202
                await asyncio.wait_for(provider.started.wait(), timeout=5)
                asking = asyncio.create_task(
                    tool.get(ORACLE_SOLUTION_PATH.format(subexerciseId="sub_race_1"))
                )
                await asyncio.sleep(0)
                provider.release.set()
                assert (await asking).json()["status"] == "ready"

            assert len(provider.calls) == 1
            assert runs_of(app.state.datenbank, "sub_race_1") == 1

    async def test_get_solution_first_then_prepare_one_run(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        provider = HoldingSolver()
        async with app_with(settings, clock, id_factory, provider) as app:
            builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id="sub_race_2")
            async with browser(app) as client, agent(app) as tool:
                asking = asyncio.create_task(
                    tool.get(ORACLE_SOLUTION_PATH.format(subexerciseId="sub_race_2"))
                )
                await asyncio.wait_for(provider.started.wait(), timeout=5)
                assert (await client.post(path_of("sub_race_2"))).status_code == 202
                provider.release.set()
                assert (await asking).json()["status"] == "ready"

            assert len(provider.calls) == 1
            assert runs_of(app.state.datenbank, "sub_race_2") == 1

    async def test_all_at_once_one_run(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """Five `prepare` and three `get-solution`, handed to the loop together."""
        provider = HoldingSolver()
        async with app_with(settings, clock, id_factory, provider) as app:
            builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id="sub_race_3")
            async with browser(app) as client, agent(app) as tool:
                path = ORACLE_SOLUTION_PATH.format(subexerciseId="sub_race_3")
                everything = asyncio.gather(
                    *(client.post(path_of("sub_race_3")) for _ in range(5)),
                    *(tool.get(path) for _ in range(3)),
                )
                await asyncio.wait_for(provider.started.wait(), timeout=5)
                await asyncio.sleep(0.05)
                provider.release.set()
                answers = await everything

            assert [answer.status_code for answer in answers[:5]] == [202] * 5
            assert [answer.json()["status"] for answer in answers[5:]] == ["ready"] * 3
            assert len(provider.calls) == 1
            assert runs_of(app.state.datenbank, "sub_race_3") == 1
            solutions = app.state.datenbank.abfragen(
                "SELECT version FROM solutions WHERE subexercise_id = ?", ("sub_race_3",)
            )
            assert [int(row["version"]) for row in solutions] == [1]


# --- 5. Cost cap and rate limit, unchanged --------------------------------------------------


class TestTheBrakesStillHold:
    async def test_a_run_the_cap_refuses_changes_nothing_in_the_answer(
        self,
        settings: Settings,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        """The cap allows one run; the second `prepare` starts one the cap turns
        away. The answer is the same bytes; the refusal stands in `runs` and in
        the log (order 54 §2).
        """
        konfiguriere(eingerichteter_pfad, max_provider_runs_per_user_window=1)
        with every_log_line() as lines:
            async with app_with(settings, clock, id_factory, RoutedProvider()) as app:
                datenbank: Datenbank = app.state.datenbank
                builders.lege_teilaufgabe_an(datenbank, teilaufgabe_id="sub_paid")
                builders.lege_teilaufgabe_an(
                    datenbank, teilaufgabe_id="sub_capped", aufgabe_id="ex_capped"
                )
                async with browser(app) as client, agent(app) as tool:
                    paid = as_bytes(
                        await client.post(
                            path_of("sub_paid"), headers={"x-request-id": SAME_REQUEST_ID}
                        )
                    )
                    ready = await tool.get(ORACLE_SOLUTION_PATH.format(subexerciseId="sub_paid"))
                    assert ready.json()["status"] == "ready"
                    capped = as_bytes(
                        await client.post(
                            path_of("sub_capped"), headers={"x-request-id": SAME_REQUEST_ID}
                        )
                    )
                    refused = await tool.get(
                        ORACLE_SOLUTION_PATH.format(subexerciseId="sub_capped")
                    )
                errors = [
                    str(row["error"])
                    for row in datenbank.abfragen(
                        "SELECT error FROM runs WHERE subexercise_id = ?", ("sub_capped",)
                    )
                ]

        assert capped == paid
        assert refused.json()["status"] == "failed"
        assert errors and all(
            error == "validation_failed:provider_budget_user_window_exhausted" for error in errors
        ), errors
        assert any(
            "oracle_solve" in line and "provider_budget_user_window_exhausted" in line
            for line in lines
        ), "the refusal of the run is not in the log"

    async def test_the_rate_limit_counts_prepare_like_every_client_route(
        self, eingerichteter_pfad: pathlib.Path, settings: Settings, clock: FixedClock
    ) -> None:
        konfiguriere(eingerichteter_pfad, rate_limit_user_requests=2)
        async with app_with(settings, clock, SequenceIdFactory(), RoutedProvider()) as app:
            builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id="sub_limited")
            builders.lege_loesung_an(app.state.datenbank, teilaufgabe_id="sub_limited")
            async with browser(app) as client:
                answers = [await client.post(path_of("sub_limited")) for _ in range(3)]

        assert [answer.status_code for answer in answers] == [202, 202, 503]
        assert answers[2].json()["error"]["details"] == {
            "module": "oracle",
            "reason": "rate_limited",
        }


# --- 6. Never on the outer way ---------------------------------------------------------------


class TestNeverOnTheOuterWay:
    def test_the_start_check_sees_prepare_as_a_client_route(self, app: Any) -> None:
        """Order 37 §5: the sets follow membership — and `prepare` is the client's."""
        assert PREPARE_PATH in innen_erreichbare_pfade(app)
        assert PREPARE_PATH not in aussen_erreichbare_pfade(app)

    async def test_from_outside_it_is_the_404_of_a_path_that_exists_nowhere(
        self, app: Any
    ) -> None:
        outer = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=aussen_app(app)),
            base_url="http://tunnel.test",
            headers=agent_headers(),
        )
        async with run_lifespan(app), outer:
            builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id="sub_outside")
            knocked = await outer.post(path_of("sub_outside"))
            nowhere = await outer.post(NOWHERE)

            assert runs_of(app.state.datenbank, "sub_outside") == 0

        assert knocked.status_code == 404
        assert comparable(knocked) == comparable(nowhere)

    def test_an_agent_route_on_the_prepare_path_stops_the_start(
        self,
        settings: Settings,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """**Hung on the outer way, the start stops** — standing counter-probe 5.

        An agent route with the path of `prepare` puts that path behind the
        outer gate; the client handler would then answer it from outside, with
        the secret and without anybody deciding it. The start check sees the
        client route by its membership (order 37 §5) and stops.
        """
        from fastapi import APIRouter

        from app.oracle import router_agent

        async def outer_prepare() -> dict[str, str]:  # pragma: no cover - never called
            return {}

        outer_prepare.__module__ = "app.oracle.router_agent"
        extra = APIRouter()
        extra.add_api_route(PREPARE_PATH, outer_prepare, methods=["POST"])
        monkeypatch.setattr(
            router_agent.router, "routes", [*router_agent.router.routes, *extra.routes]
        )

        with pytest.raises(
            RealmUeberschneidungError, match=r"subexercises/\{subexerciseId\}/prepare"
        ):
            create_app(settings, clock=clock, id_factory=id_factory)

    def test_without_it_the_same_build_starts(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """The positive probe — else the test above would only show that the start always stops."""
        create_app(settings, clock=clock, id_factory=id_factory)
