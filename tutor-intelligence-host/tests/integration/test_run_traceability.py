"""Every way a `runs` row comes into being — and what it says about request and sheet.

Task 38 adds `runs.request_id` and `runs.exercise_id` (migration step 5). The
columns are not the subject of this file. This is:

> „Auf jedem Weg, auf dem eine `runs`-Zeile entsteht, ist nachgewiesen, was in
> den beiden Spalten steht — ein Wert oder begründet `NULL`." (Auftrag 38 §3)

Two columns that are always `NULL` would look like a guarantee and be none —
the error family of this project. Hence three parts:

1. **The ways, read from the code.** `RUN_ORIGINS` names every call site in
   `app/` and `tools/` from which a provider run can start.
   `TestEveryWayIsEnumerated` finds them in the syntax tree and fails when one
   is added, removed or renamed, and when the set falls below its floor.
2. **One test class per way**, each pinning both values — including the run
   that ends in an error.
3. **The measurement of criterion 3.** The background solve carries the id of
   the request that started it, also after that request has been answered, and
   a second waiter does not change it.

| Way | `request_id` | `exercise_id` |
|---|---|---|
| A, `POST /api/exercises` | the request | the sheet it created |
| A, retried after an invalid first attempt | the request, on both rows | the sheet, on both rows |
| A, ends in an error | the request | `NULL` — no sheet came out of it |
| B, `get-solution`, the starter waits | the request | the subexercise's sheet |
| B, the starter was answered `pending` first | the **starting** request | the subexercise's sheet |
| B, a second request joins the solve | still the **starting** request | the subexercise's sheet |
| B, ends in an error | the request | the subexercise's sheet |
| C, `POST /reconsult`, success and error | the request | the subexercise's sheet |
| CLI A | `NULL` — there was no request | the sheet it created |
| CLI B and C | `NULL` — there was no request | `NULL` — free text, no subexercise |
| CLI, ends in an error | `NULL` | `NULL` |

**Why the outcome of a run changes neither value.** Both are fixed before the
outcome is known: `request_id` when the gateway starts the attempt, and for B
and C `exercise_id` in the statement that writes the row. The one exception is
A, whose sheet exists only after a successful run — which is why A has a test
for each of success, retry and error.

## Why every request is sent from a task of its own

`httpx.ASGITransport` runs the app inside the calling task, so the request id
the middleware sets lands in the caller's context. A server gives every request
a task of its own. Two requests sent one after the other from the test task
would share one context, and the test would measure itself instead of the host.
"""

from __future__ import annotations

import ast
import asyncio
import contextvars
import pathlib
from collections.abc import AsyncIterator, Coroutine, Iterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.core.context import REQUEST_ID_HEADER, current_request_id, set_request_id
from app.core.ids import FixedClock, RandomIdFactory, SequenceIdFactory, SystemClock
from app.main import create_app
from app.oracle.composition import get_oracle_module, install_oracle_module
from app.oracle.provider import (
    OracleProviderError,
    OracleProviderRequest,
    OracleProviderResult,
    ProviderErrorCode,
)
from app.oracle.router_agent import ORACLE_RECONSULT_PATH, ORACLE_SOLUTION_PATH
from app.oracle.router_client import UPLOAD_EXERCISE_PATH
from app.oracle.rueckfrage.contracts import Reconsultstand
from app.oracle.solver import Loesungsstand
from app.storage.datenbank import Datenbank, verbinde
from app.storage.inhalte import Inhalte
from app.storage.transkript import REGISTER, Laufzeile, Transkripte, oeffne_schreiber
from tests.baum import BAUM, python_dateien
from tests.conftest import agent_headers, konfiguriere, make_png, run_lifespan
from tests.integration.test_transkripte_im_lebenszyklus import Mitschnitt
from tests.integration.test_transkripte_im_lebenszyklus import zeilen as log_entries
from tests.oracle import builders
from tests.oracle.builders import RoutedProvider, ScriptedProvider
from tests.oracle.conftest import make_module
from tools.oracle_dev.__main__ import EXIT_OK
from tools.oracle_dev.__main__ import main as oracle_dev_main
from tools.oracle_dev.einzellauf import BEISPIELEINGABE, fuehre_einzellauf_aus, lies_quelldatei

# --- The ways, read from the code ---------------------------------------------------

#: The methods from which a provider run of module A, B or C can start.
#:
#: `erfasse`, `loese_text` and `beurteile_text` are the only functions that call
#: the gateway (`test_only_the_three_modules_call_the_gateway`); `hole` and
#: `beantworte` are the use cases through which a route reaches two of them.
ENTRY_METHODS: frozenset[str] = frozenset(
    {"erfasse", "hole", "loese_text", "beantworte", "beurteile_text"}
)

#: Every call site of an entry method in `app/` and `tools/` — file, enclosing
#: function, method — and the test class that pins both columns on that way.
#:
#: Compared with the syntax tree as an **equality**: a way that is added,
#: removed or renamed turns `TestEveryWayIsEnumerated` red, and with it the
#: question of what the two columns say on the new way.
RUN_ORIGINS: dict[tuple[str, str, str], str] = {
    ("app/oracle/router_client.py", "upload_exercise", "erfasse"): "TestModuleAOverTheRoute",
    ("app/oracle/router_agent.py", "solution", "hole"): "TestModuleBOverGetSolution",
    ("app/oracle/solver/service.py", "_solve", "loese_text"): "TestModuleBOverGetSolution",
    ("app/oracle/router_agent.py", "reconsult", "beantworte"): "TestModuleCOverReconsult",
    (
        "app/oracle/rueckfrage/service.py",
        "_beantworte",
        "beurteile_text",
    ): "TestModuleCOverReconsult",
    ("tools/oracle_dev/einzellauf.py", "_lauf_a", "erfasse"): "TestSingleRunCli",
    ("tools/oracle_dev/einzellauf.py", "_lauf_b", "loese_text"): "TestSingleRunCli",
    ("tools/oracle_dev/einzellauf.py", "_lauf_c", "beurteile_text"): "TestSingleRunCli",
}

#: The functions that hand a run to the gateway — `.run(..., schema_name=...)`.
GATEWAY_CALLERS: frozenset[tuple[str, str]] = frozenset(
    {
        ("app/oracle/aufgabe/service.py", "erfasse"),
        ("app/oracle/solver/service.py", "loese_text"),
        ("app/oracle/rueckfrage/service.py", "beurteile_text"),
    }
)

#: The functions whose SQL writes to `runs`. All in the one writer.
RUNS_WRITERS: frozenset[tuple[str, str]] = frozenset(
    {
        ("app/storage/transkript.py", "_schreibe"),
        ("app/storage/transkript.py", "ergaenze_notiz"),
        ("app/storage/transkript.py", "link_exercise"),
        # Order 46 §7.2: the anchor from a run to the version it produced —
        # `runs.solution_id`, a column nobody wrote until then.
        ("app/storage/transkript.py", "link_solution"),
    }
)

_RUNS_WRITE_PREFIXES = ("INSERT INTO RUNS", "UPDATE RUNS", "DELETE FROM RUNS")


def _scopes(tree: ast.Module) -> Iterator[tuple[str, list[ast.AST]]]:
    """Each function with the nodes that belong to it — not to a nested function.

    A call is attributed to the innermost named function around it; a lambda has
    no name and counts for the function it stands in. Module level is a scope of
    its own, so a call outside any function is not overlooked.
    """
    def own(node: ast.AST) -> list[ast.AST]:
        collected: list[ast.AST] = []
        stack = list(ast.iter_child_nodes(node))
        while stack:
            child = stack.pop()
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            collected.append(child)
            stack.extend(ast.iter_child_nodes(child))
        return collected

    yield "<module>", own(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            yield node.name, own(node)


def entry_call_sites(relative: str, source: str) -> set[tuple[str, str, str]]:
    found: set[tuple[str, str, str]] = set()
    for scope, nodes in _scopes(ast.parse(source)):
        for node in nodes:
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in ENTRY_METHODS
            ):
                found.add((relative, scope, node.func.attr))
    return found


def gateway_call_sites(relative: str, source: str) -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for scope, nodes in _scopes(ast.parse(source)):
        for node in nodes:
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "run"
                and any(keyword.arg == "schema_name" for keyword in node.keywords)
            ):
                found.add((relative, scope))
    return found


def protocol_constructions(relative: str, source: str) -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for scope, nodes in _scopes(ast.parse(source)):
        for node in nodes:
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "Laufprotokoll"
            ):
                found.add((relative, scope))
    return found


def runs_write_sites(relative: str, source: str) -> set[tuple[str, str]]:
    """SQL literals passed to a call that write to `runs` — docstrings do not count."""
    found: set[tuple[str, str]] = set()
    for scope, nodes in _scopes(ast.parse(source)):
        for node in nodes:
            if not isinstance(node, ast.Call):
                continue
            for argument in node.args:
                if (
                    isinstance(argument, ast.Constant)
                    and isinstance(argument.value, str)
                    and " ".join(argument.value.split()).upper().startswith(_RUNS_WRITE_PREFIXES)
                ):
                    found.add((relative, scope))
    return found


def across_the_code(scan: Any) -> set[Any]:
    """Runs a scanner over every Python file of `app/` and `tools/`.

    The file set comes from `tests/baum.py` and carries its own floor there; an
    empty tree would stop the scan before it could report "nothing found".
    """
    found: set[Any] = set()
    for path in python_dateien("app", "tools"):
        found |= scan(path.relative_to(BAUM).as_posix(), path.read_text(encoding="utf-8"))
    return found


class TestEveryWayIsEnumerated:
    """The enumeration of task 38 §3, from the code and not from memory."""

    def test_the_ways_in_the_code_are_exactly_the_declared_ones(self) -> None:
        found = across_the_code(entry_call_sites)

        # The floor against the empty set: an enumeration that finds no ways is
        # broken, not finished (task 38 §3).
        assert len(RUN_ORIGINS) >= 8
        assert len(found) >= 8
        assert found == set(RUN_ORIGINS), (
            "The call sites from which a provider run can start have changed.\n"
            f"  new, without a test of both columns: {sorted(found - set(RUN_ORIGINS))}\n"
            f"  declared, no longer in the code:     {sorted(set(RUN_ORIGINS) - found)}\n"
            "Add the way to RUN_ORIGINS together with a test that pins request_id "
            "and exercise_id on it."
        )

    def test_every_way_names_a_test_class_that_exists(self) -> None:
        named = {RUN_ORIGINS[origin] for origin in sorted(RUN_ORIGINS)}

        missing = sorted(
            name
            for name in named
            if not isinstance(globals().get(name), type)
            or not any(attribute.startswith("test_") for attribute in vars(globals()[name]))
        )
        assert len(named) >= 4
        assert not missing, f"RUN_ORIGINS names test classes that do not exist: {missing}"

    def test_only_the_three_modules_call_the_gateway(self) -> None:
        """There is no way to a row that avoids the three entry methods."""
        assert len(GATEWAY_CALLERS) == 3
        assert across_the_code(gateway_call_sites) == set(GATEWAY_CALLERS)

    def test_only_the_gateway_builds_a_run_protocol(self) -> None:
        """`request_id` is read in exactly the place every protocol is created."""
        assert across_the_code(protocol_constructions) == {
            ("app/oracle/provider_runner.py", "_beginne_protokoll")
        }

    def test_only_the_writer_writes_to_runs(self) -> None:
        """`exercise_id` is set in the one INSERT and the one link — nowhere else."""
        assert len(RUNS_WRITERS) == 4
        assert across_the_code(runs_write_sites) == set(RUNS_WRITERS)

    def test_the_scanners_see_what_they_should(self) -> None:
        """A counter-probe for the scanners themselves: a planted way is found.

        Without it, a scanner that finds nothing would still agree with a
        declaration that happened to be empty — the floor above guards the
        count, this guards the recognition.
        """
        planted = (
            "async def tuning_loop(modul):\n"
            "    await modul.loese_text('Loese $x$.')\n"
            "    handler = lambda: modul.erfasse(datei)\n"
            "async def elsewhere(gateway):\n"
            "    await gateway.run(system_prompt='', schema_name='x', montiere=None)\n"
            "def writer(db):\n"
            "    db.ausfuehren('UPDATE runs SET notes = ? WHERE id = ?', ())\n"
            "    Laufprotokoll(modul='a')\n"
            "    '''INSERT INTO runs in a docstring is no write'''\n"
        )

        assert entry_call_sites("x.py", planted) == {
            ("x.py", "tuning_loop", "loese_text"),
            ("x.py", "tuning_loop", "erfasse"),
        }
        assert gateway_call_sites("x.py", planted) == {("x.py", "elsewhere")}
        assert runs_write_sites("x.py", planted) == {("x.py", "writer")}
        assert protocol_constructions("x.py", planted) == {("x.py", "writer")}


# --- Helpers for the ways over HTTP ---------------------------------------------------


@asynccontextmanager
async def running_host(
    settings: Settings,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    provider: Any,
) -> AsyncIterator[tuple[httpx.AsyncClient, Any]]:
    """The real app with a provider under test control — the whole request path runs."""
    app = create_app(settings, clock=clock, id_factory=id_factory)
    install_oracle_module(
        app, make_module(settings, provider, id_factory, app.state.datenbank, clock=clock)
    )
    async with run_lifespan(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://host.test") as client:
            yield client, app


async def send(request: Coroutine[Any, Any, httpx.Response]) -> httpx.Response:
    """Sends a request from a task of its own, as a server would (module docstring)."""
    return await asyncio.create_task(request)


def upload(
    client: httpx.AsyncClient, request_id: str | None
) -> Coroutine[Any, Any, httpx.Response]:
    headers = {"content-type": "image/png"}
    if request_id is not None:
        headers[REQUEST_ID_HEADER] = request_id
    return client.post(
        UPLOAD_EXERCISE_PATH,
        content=make_png(16, 8),
        headers=headers,
        params={"filename": "blatt.png"},
    )


def get_solution(
    client: httpx.AsyncClient, subexercise_id: str, request_id: str
) -> Coroutine[Any, Any, httpx.Response]:
    return client.get(
        ORACLE_SOLUTION_PATH.format(subexerciseId=subexercise_id),
        headers={**agent_headers(), REQUEST_ID_HEADER: request_id},
    )


def reconsult(
    client: httpx.AsyncClient, subexercise_id: str, request_id: str
) -> Coroutine[Any, Any, httpx.Response]:
    return client.post(
        ORACLE_RECONSULT_PATH,
        json=builders.rueckfrage_request_payload(subexerciseId=subexercise_id),
        headers={**agent_headers(), REQUEST_ID_HEADER: request_id},
    )


def runs_of(app: Any) -> list[Laufzeile]:
    return Transkripte(app.state.datenbank).letzte(100)


def trace(row: Laufzeile) -> tuple[str, str | None, str | None, str | None]:
    """The four values this file is about: module, request, subexercise, sheet."""
    return (row.module, row.request_id, row.subexercise_id, row.exercise_id)


# --- Module A -------------------------------------------------------------------------


class TestModuleAOverTheRoute:
    """`POST /api/exercises` — `router_client.upload_exercise` → `AufgabenModul.erfasse`."""

    async def test_the_row_names_the_request_and_the_sheet_it_created(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        async with running_host(settings, clock, id_factory, RoutedProvider()) as (client, app):
            response = await send(upload(client, "trace-a-upload"))
            rows = runs_of(app)

        assert response.status_code == 201, response.text
        assert [trace(row) for row in rows] == [
            ("a", "trace-a-upload", None, response.json()["exerciseId"])
        ]

    async def test_a_generated_id_is_the_one_in_the_header_and_in_the_log_line(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """The bridge the column exists for: from the log line to the run.

        No incoming header, so the host generates the id — and the same value
        stands in the response header, in the `http_request` log line and in
        the row.
        """
        async with running_host(settings, clock, id_factory, RoutedProvider()) as (client, app):
            with Mitschnitt() as capture:
                response = await send(upload(client, None))
            rows = runs_of(app)

        generated = response.headers[REQUEST_ID_HEADER]
        request_lines = [
            entry
            for entry in log_entries(capture.strom)
            if entry.get("event") == "http_request" and entry.get("path") == UPLOAD_EXERCISE_PATH
        ]
        assert generated.startswith("req")
        assert [entry["request_id"] for entry in request_lines] == [generated]
        assert [row.request_id for row in rows] == [generated]

    async def test_a_retried_run_links_both_attempts_to_the_sheet(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """A failed first attempt was paid for — it belongs to what the sheet cost."""
        provider = ScriptedProvider({"kaputt": True}, builders.aufgaben_output())
        async with running_host(settings, clock, id_factory, provider) as (client, app):
            response = await send(upload(client, "trace-a-retry"))
            rows = runs_of(app)

        assert response.status_code == 201, response.text
        sheet = response.json()["exerciseId"]
        assert sorted((row.error or "-", trace(row)) for row in rows) == [
            ("-", ("a", "trace-a-retry", None, sheet)),
            ("schema_invalid", ("a", "trace-a-retry", None, sheet)),
        ]

    async def test_a_run_that_ends_in_an_error_names_the_request_and_no_sheet(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """`NULL` with a reason: no sheet came out of this run, so none can be named.

        And the error response carries the same id as both rows — the failed
        call a caller sees leads straight to the attempts it cost.
        """
        provider = ScriptedProvider(OracleProviderError(ProviderErrorCode.UNAVAILABLE))
        async with running_host(settings, clock, id_factory, provider) as (client, app):
            response = await send(upload(client, "trace-a-error"))
            rows = runs_of(app)
            sheets = Inhalte(app.state.datenbank).juengste_aufgaben(10)

        assert response.status_code >= 500
        assert response.json()["error"]["request_id"] == "trace-a-error"
        assert sheets == []
        assert len(rows) == 2
        assert all(row.error is not None for row in rows)
        assert {trace(row) for row in rows} == {("a", "trace-a-error", None, None)}


# --- Module B -------------------------------------------------------------------------


class TestModuleBOverGetSolution:
    """`GET /get-solution/{id}`: `router_agent.solution` → `_solve` → `loese_text`."""

    async def test_the_starting_request_waits_and_the_row_names_it(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        async with running_host(settings, clock, id_factory, RoutedProvider()) as (client, app):
            builders.lege_teilaufgabe_an(
                app.state.datenbank, teilaufgabe_id="sub_fg", aufgabe_id="ex_fg"
            )
            response = await send(get_solution(client, "sub_fg", "trace-b-foreground"))
            rows = runs_of(app)

        assert response.json()["status"] == Loesungsstand.READY.value
        assert [trace(row) for row in rows] == [("b", "trace-b-foreground", "sub_fg", "ex_fg")]

    async def test_a_solve_that_ends_in_an_error_keeps_both_values(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        provider = RoutedProvider(solver={"kaputt": True})
        async with running_host(settings, clock, id_factory, provider) as (client, app):
            builders.lege_teilaufgabe_an(
                app.state.datenbank, teilaufgabe_id="sub_err", aufgabe_id="ex_err"
            )
            response = await send(get_solution(client, "sub_err", "trace-b-error"))
            rows = runs_of(app)

        assert response.json()["status"] == Loesungsstand.FAILED.value
        assert len(rows) == 2
        assert all(row.error == "schema_invalid" for row in rows)
        assert {trace(row) for row in rows} == {("b", "trace-b-error", "sub_err", "ex_err")}


class GatedSolverProvider(RoutedProvider):
    """Holds module B at a gate — and fails every held attempt once the gate opens.

    **Why the held attempt fails.** The gateway reads the request id when it
    *starts* an attempt (`_beginne_protokoll`), not when it writes the row. A
    first attempt starts right after the request that created the solve, so its
    row carries the right id under any plausible implementation — also under one
    that took "the latest request in the process" instead of the task's own
    context. Counter-probe G5 of task 38 showed exactly that: such an
    implementation stayed green on these tests.

    A held attempt that fails makes the gateway retry at once, and the retry
    reads the request id **after** the test has sent further requests. By then
    only the task's own context still names the request that started the solve.

    The tests wait on **states** — a solve has arrived, a request has reached
    the module — never on a guessed number of seconds.
    """

    def __init__(self) -> None:
        super().__init__()
        self.gate = asyncio.Event()
        self._arrived = 0
        self._changed = asyncio.Condition()

    @property
    def solver_attempts(self) -> int:
        """Every attempt of module B that reached the provider, held ones included."""
        return self._arrived

    async def complete(self, request: OracleProviderRequest) -> OracleProviderResult:
        if request.schema_name == RoutedProvider.SOLVER_SCHEMA:
            held = not self.gate.is_set()
            async with self._changed:
                self._arrived += 1
                self._changed.notify_all()
            await self.gate.wait()
            if held:
                raise OracleProviderError(ProviderErrorCode.UNAVAILABLE)
        return await super().complete(request)

    async def wait_for_solves(self, count: int) -> None:
        async def arrived() -> None:
            async with self._changed:
                await self._changed.wait_for(lambda: self._arrived >= count)

        await asyncio.wait_for(arrived(), timeout=5)


@asynccontextmanager
async def gated_host(
    settings: Settings,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    *,
    long_poll_places: int,
) -> AsyncIterator[tuple[httpx.AsyncClient, Any, GatedSolverProvider]]:
    """A host whose solves wait at a gate, with a given number of long-poll places.

    The number is set in `config`, where the host reads it — not on a private
    field of the module.
    """
    konfiguriere(
        pathlib.Path(str(settings.db_path)),
        max_concurrent_long_polls=long_poll_places,
        max_concurrent_long_polls_per_user=long_poll_places,
    )
    provider = GatedSolverProvider()
    async with running_host(settings, clock, id_factory, provider) as (client, app):
        try:
            yield client, app, provider
        finally:
            provider.gate.set()


async def until_rows_for(datenbank: Datenbank, subexercise_id: str, count: int) -> None:
    """Waits for the rows of a solve that no request is waiting for any more.

    A state, polled: nothing else signals the end of such a solve. The five
    seconds are a bound against hanging, not an assumption about timing.
    """

    async def rows_exist() -> None:
        while len(Transkripte(datenbank).fuer_teilaufgabe(subexercise_id)) < count:
            await asyncio.sleep(0.01)

    await asyncio.wait_for(rows_exist(), timeout=5)


class TestTheBackgroundSolveKeepsTheStartingRequest:
    """Criterion 3 — measured over the real route, not assumed.

    `asyncio.create_task` copies the context when the solve task is created. The
    two tests below check what that means for the row, in the two situations in
    which "the request of the solve" could be understood differently.
    """

    async def test_the_solve_outlives_its_request_and_keeps_its_id(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """The request that started the solve has been answered before the row exists.

        One long-poll place. The first request takes it and holds its own solve
        at the gate. The second request starts a solve for another subexercise,
        finds no place and is answered `pending` at once — while the solve it
        started is still running. Only after that is anything written.

        Then an unrelated request passes through the host with an id of its own,
        and only then does the gate open. The held attempts fail and are retried
        (`GatedSolverProvider`), so the retry reads the request id after the
        unrelated request: an implementation that took "the latest request"
        instead of the task's own context would write that id on the second row.
        """
        async with gated_host(settings, clock, id_factory, long_poll_places=1) as (
            client,
            app,
            provider,
        ):
            datenbank = app.state.datenbank
            builders.lege_teilaufgabe_an(datenbank, teilaufgabe_id="sub_hold", aufgabe_id="ex_hold")
            builders.lege_teilaufgabe_an(datenbank, teilaufgabe_id="sub_bg", aufgabe_id="ex_bg")

            holder = asyncio.create_task(
                get_solution(client, "sub_hold", "trace-b-holds-the-place")
            )
            await provider.wait_for_solves(1)

            starter = await send(get_solution(client, "sub_bg", "trace-b-started-the-solve"))
            await provider.wait_for_solves(2)
            rows_when_answered = Transkripte(datenbank).fuer_teilaufgabe("sub_bg")

            unrelated = await send(
                client.get("/health/live", headers={REQUEST_ID_HEADER: "trace-unrelated-later"})
            )

            provider.gate.set()
            held = await holder
            await until_rows_for(datenbank, "sub_bg", 2)
            rows = runs_of(app)

        assert starter.json()["status"] == Loesungsstand.PENDING.value
        assert starter.headers[REQUEST_ID_HEADER] == "trace-b-started-the-solve"
        assert rows_when_answered == []
        assert unrelated.headers[REQUEST_ID_HEADER] == "trace-unrelated-later"
        assert held.json()["status"] == Loesungsstand.READY.value
        assert sorted((trace(row), row.error or "-") for row in rows) == [
            (("b", "trace-b-holds-the-place", "sub_hold", "ex_hold"), "-"),
            (("b", "trace-b-holds-the-place", "sub_hold", "ex_hold"), "unavailable"),
            (("b", "trace-b-started-the-solve", "sub_bg", "ex_bg"), "-"),
            (("b", "trace-b-started-the-solve", "sub_bg", "ex_bg"), "unavailable"),
        ]

    async def test_a_second_waiter_does_not_change_the_id(
        self,
        settings: Settings,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Two requests for the same subexercise, both with a place to wait.

        The second one reaches the module while the first one's solve is held at
        the gate, so it can only join that solve (`_starte_oder_finde` finds a
        task that is not done). When the gate opens, the held attempt fails and
        the gateway retries — and the retry reads the request id after the second
        request came in. One solve, two attempts, two rows, and both name the
        first request.

        The spy on `hole` changes nothing. It records the request id each call
        ran with, so the test knows that the second request really ran with its
        own id, and that it had joined before the gate opened.
        """
        async with gated_host(settings, clock, id_factory, long_poll_places=2) as (
            client,
            app,
            provider,
        ):
            builders.lege_teilaufgabe_an(
                app.state.datenbank, teilaufgabe_id="sub_join", aufgabe_id="ex_join"
            )
            loesungen = get_oracle_module(app).loesungen
            original = loesungen.hole
            seen: list[str | None] = []
            both_arrived = asyncio.Event()

            async def recording_hole(subexercise_id: str) -> Any:
                seen.append(current_request_id())
                if len(seen) == 2:
                    both_arrived.set()
                return await original(subexercise_id)

            monkeypatch.setattr(loesungen, "hole", recording_hole)

            first = asyncio.create_task(get_solution(client, "sub_join", "trace-b-first"))
            await provider.wait_for_solves(1)
            second = asyncio.create_task(get_solution(client, "sub_join", "trace-b-second"))
            await asyncio.wait_for(both_arrived.wait(), timeout=5)

            provider.gate.set()
            answers = [await first, await second]
            rows = runs_of(app)
            solver_attempts = provider.solver_attempts

        assert seen == ["trace-b-first", "trace-b-second"]
        assert [answer.headers[REQUEST_ID_HEADER] for answer in answers] == [
            "trace-b-first",
            "trace-b-second",
        ]
        assert [answer.json()["status"] for answer in answers] == [
            Loesungsstand.READY.value,
            Loesungsstand.READY.value,
        ]
        # Two attempts of one solve. A second solve for the second request would
        # have reached the provider at least once more.
        assert solver_attempts == 2
        assert sorted((trace(row), row.error or "-") for row in rows) == [
            (("b", "trace-b-first", "sub_join", "ex_join"), "-"),
            (("b", "trace-b-first", "sub_join", "ex_join"), "unavailable"),
        ]


# --- Module C -------------------------------------------------------------------------


class TestModuleCOverReconsult:
    """`POST /reconsult`: `router_agent.reconsult` → `_beantworte` → `beurteile_text`."""

    async def test_the_row_names_the_request_and_the_sheet(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        async with running_host(settings, clock, id_factory, RoutedProvider()) as (client, app):
            datenbank = app.state.datenbank
            builders.lege_teilaufgabe_an(datenbank, teilaufgabe_id="sub_c", aufgabe_id="ex_c")
            builders.lege_loesung_an(datenbank, teilaufgabe_id="sub_c")
            response = await send(reconsult(client, "sub_c", "trace-c"))
            rows = runs_of(app)

        assert response.json()["status"] == Reconsultstand.ANSWERED.value
        assert [trace(row) for row in rows] == [("c", "trace-c", "sub_c", "ex_c")]

    async def test_a_reconsult_that_ends_in_an_error_keeps_both_values(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        provider = RoutedProvider(
            reconsult=OracleProviderError(ProviderErrorCode.INVALID_REQUEST)
        )
        async with running_host(settings, clock, id_factory, provider) as (client, app):
            datenbank = app.state.datenbank
            builders.lege_teilaufgabe_an(
                datenbank, teilaufgabe_id="sub_c_err", aufgabe_id="ex_c_err"
            )
            builders.lege_loesung_an(datenbank, teilaufgabe_id="sub_c_err")
            response = await send(reconsult(client, "sub_c_err", "trace-c-error"))
            rows = runs_of(app)

        assert response.json()["status"] == Reconsultstand.FAILED.value
        assert [(trace(row), row.error) for row in rows] == [
            (("c", "trace-c-error", "sub_c_err", "ex_c_err"), "internal_error:invalid_request")
        ]


# --- The single-run CLI ---------------------------------------------------------------


def run_cli(*argv: str) -> tuple[int, str]:
    lines: list[str] = []
    code = oracle_dev_main(["run-modul", *argv], schreiben=lines.append)
    return code, "\n".join(lines)


@pytest.fixture
def cli_database(
    eingerichteter_pfad: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> pathlib.Path:
    monkeypatch.setenv("TIH_DB_PATH", str(eingerichteter_pfad))
    return eingerichteter_pfad


@pytest.fixture
def sheet_file(tmp_path: pathlib.Path) -> pathlib.Path:
    target = tmp_path / "blatt.png"
    target.write_bytes(make_png(16, 8))
    return target


class TestSingleRunCli:
    """`python -m tools.oracle_dev run-modul` — `_lauf_a`, `_lauf_b`, `_lauf_c`.

    There is no request, so `request_id` is `NULL` on every row. That is the
    meaning `current_request_id()` gives it — no request handler ran in this
    process — and not a value that got lost.
    """

    def test_module_a_names_the_sheet_it_created_and_no_request(
        self, cli_database: pathlib.Path, sheet_file: pathlib.Path
    ) -> None:
        code, output = run_cli("--modul", "a", "--datei", str(sheet_file))

        assert code == EXIT_OK, output
        with verbinde(cli_database, anlegen=False) as datenbank:
            rows = Transkripte(datenbank).letzte(10)
            sheets = [entry.aufgabe.id for entry in Inhalte(datenbank).juengste_aufgaben(10)]
        assert len(sheets) == 1
        assert [trace(row) for row in rows] == [("a", None, None, sheets[0])]

    def test_module_b_on_free_text_names_neither(self, cli_database: pathlib.Path) -> None:
        """No request, and no subexercise: the input is text from a file."""
        code, output = run_cli("--modul", "b", "--eingabe", str(BEISPIELEINGABE["b"]))

        assert code == EXIT_OK, output
        with verbinde(cli_database, anlegen=False) as datenbank:
            rows = Transkripte(datenbank).letzte(10)
        assert [trace(row) for row in rows] == [("b", None, None, None)]

    def test_module_c_on_free_text_names_neither(self, cli_database: pathlib.Path) -> None:
        code, output = run_cli("--modul", "c", "--eingabe", str(BEISPIELEINGABE["c"]))

        assert code == EXIT_OK, output
        with verbinde(cli_database, anlegen=False) as datenbank:
            rows = Transkripte(datenbank).letzte(10)
        assert [trace(row) for row in rows] == [("c", None, None, None)]

    def test_a_single_run_that_ends_in_an_error_names_neither(
        self, cli_database: pathlib.Path, sheet_file: pathlib.Path
    ) -> None:
        """Module A through the function `main()` calls, with a provider that refuses.

        `main()` takes one replay answer, and the replay provider reports an
        exhausted script with its own exception rather than a provider error.
        The error case therefore goes through `fuehre_einzellauf_aus`, with the
        transcript writer registered as `_oeffne_datenbank` registers it.
        """
        with verbinde(cli_database, anlegen=False) as datenbank:
            REGISTER.setze(
                oeffne_schreiber(datenbank, ids=RandomIdFactory(), clock=SystemClock())
            )
            lauf = asyncio.run(
                fuehre_einzellauf_aus(
                    modul="a",
                    provider=ScriptedProvider(
                        OracleProviderError(ProviderErrorCode.INVALID_REQUEST)
                    ),
                    zweig="replay",
                    datenbank=datenbank,
                    datei=lies_quelldatei(sheet_file),
                )
            )
            rows = Transkripte(datenbank).letzte(10)
            sheets = Inhalte(datenbank).juengste_aufgaben(10)

        assert lauf.fehler is not None
        assert sheets == []
        assert [(trace(row), row.error) for row in rows] == [
            (("a", None, None, None), "internal_error:invalid_request")
        ]


# --- The anchor that survives a deletion ----------------------------------------------


class TestTheSecondAnchorSurvivesDeletion:
    """Why `exercise_id` is stored for B and C although it can be derived (criterion 4)."""

    async def test_deleting_the_sheet_keeps_the_cost_attributable(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """`runs.subexercise_id` is `ON DELETE SET NULL`; `exercise_id` has no foreign key.

        Deleting a sheet cascades to its subexercises, and the row loses its
        first anchor. The second one stays — which is the whole reason it is
        there, and the reason it must not be a foreign key with the same rule.
        """
        async with running_host(settings, clock, id_factory, RoutedProvider()) as (client, app):
            datenbank = app.state.datenbank
            builders.lege_teilaufgabe_an(datenbank, teilaufgabe_id="sub_del", aufgabe_id="ex_del")
            await send(get_solution(client, "sub_del", "trace-b-deleted-later"))
            before = [trace(row) for row in runs_of(app)]
            datenbank.ausfuehren("DELETE FROM exercises WHERE id = 'ex_del'")
            after = [trace(row) for row in runs_of(app)]

        assert before == [("b", "trace-b-deleted-later", "sub_del", "ex_del")]
        assert after == [("b", "trace-b-deleted-later", None, "ex_del")]


# --- The mechanism the ways rely on ---------------------------------------------------


class TestRequestIdIsReadFromTheContext:
    """`app/core/context.py` — why `NULL` means "no request" and what a task keeps."""

    def test_a_context_in_which_no_request_ran_has_none(self) -> None:
        assert contextvars.Context().run(current_request_id) is None

    def test_an_empty_id_cannot_be_set(self) -> None:
        """Empty is reserved for "no request" — otherwise `NULL` would be ambiguous."""
        with pytest.raises(ValueError, match="empty"):
            contextvars.Context().run(set_request_id, "")

    async def test_a_task_keeps_the_id_of_the_context_it_was_created_in(self) -> None:
        """The language mechanism behind the background solve, on its own."""
        observed: list[str | None] = []
        release = asyncio.Event()

        async def solve() -> None:
            await release.wait()
            observed.append(current_request_id())

        async def request() -> None:
            set_request_id("trace-starting-request")
            task = asyncio.create_task(solve())
            set_request_id("trace-set-after-the-task-was-created")
            release.set()
            await task

        await asyncio.create_task(request())

        assert observed == ["trace-starting-request"]
