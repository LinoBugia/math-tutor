"""Every way a `runs` row comes into being — and what it says about request and sheet.

Task 38 adds `runs.request_id` and `runs.exercise_id` (migration step 5). The
columns are not the subject of this file. This is:

> „Auf jedem Weg, auf dem eine `runs`-Zeile entsteht, ist nachgewiesen, was in
> den beiden Spalten steht — ein Wert oder begründet `NULL`." (Auftrag 38 §3)

Two columns that are always `NULL` would look like a guarantee and be none —
the error family of this project. Hence two parts:

1. **The ways, read from the code.** `RUN_ORIGINS` names every call site in
   `app/` and `tools/` from which a provider run can start.
   `TestEveryWayIsEnumerated` finds them in the syntax tree and fails when one
   is added, removed or renamed, and when the set falls below its floor.
2. **One test class per way**, each pinning both values — including the run
   that ends in an error.

Module A is the one module left that runs in the host. The ways of modules B
and C — `get-solution` with its background solve, `POST /reconsult` and their
single runs — were removed with those modules, and with them the measurement of
the background solve's request id. Their rows in a database stay readable;
`TestTheSecondAnchorSurvivesDeletion` writes one the way the writer wrote it.

| Way | `request_id` | `exercise_id` |
|---|---|---|
| A, `POST /api/exercises` | the request | the sheet it created |
| A, retried after an invalid first attempt | the request, on both rows | the sheet, on both rows |
| A, ends in an error | the request | `NULL` — no sheet came out of it |
| CLI A | `NULL` — there was no request | the sheet it created |
| CLI, ends in an error | `NULL` | `NULL` |

**Why the outcome of a run changes neither value.** `request_id` is fixed when
the gateway starts the attempt, before the outcome is known. A's sheet exists
only after a successful run — which is why A has a test for each of success,
retry and error.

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
from app.oracle.composition import install_oracle_module
from app.oracle.provider import (
    OracleProviderError,
    ProviderErrorCode,
)
from app.oracle.router_client import UPLOAD_EXERCISE_PATH
from app.storage.datenbank import verbinde
from app.storage.inhalte import Inhalte
from app.storage.transkript import (
    REGISTER,
    Laufprotokoll,
    Laufzeile,
    Transkripte,
    oeffne_schreiber,
)
from tests.baum import BAUM, python_dateien
from tests.conftest import make_png, run_lifespan
from tests.integration.test_transkripte_im_lebenszyklus import Mitschnitt
from tests.integration.test_transkripte_im_lebenszyklus import zeilen as log_entries
from tests.oracle import builders
from tests.oracle.builders import RoutedProvider, ScriptedProvider
from tests.oracle.conftest import make_module
from tools.oracle_dev.__main__ import EXIT_OK
from tools.oracle_dev.__main__ import main as oracle_dev_main
from tools.oracle_dev.einzellauf import fuehre_einzellauf_aus, lies_quelldatei

# --- The ways, read from the code ---------------------------------------------------

#: The methods from which a provider run can start — module A's `erfasse`, the
#: only function that calls the gateway (`test_only_module_a_calls_the_gateway`).
#: `hole`, `loese_text`, `beantworte` and `beurteile_text` went with modules B
#: and C.
ENTRY_METHODS: frozenset[str] = frozenset({"erfasse"})

#: Every call site of an entry method in `app/` and `tools/` — file, enclosing
#: function, method — and the test class that pins both columns on that way.
#:
#: Compared with the syntax tree as an **equality**: a way that is added,
#: removed or renamed turns `TestEveryWayIsEnumerated` red, and with it the
#: question of what the two columns say on the new way.
RUN_ORIGINS: dict[tuple[str, str, str], str] = {
    ("app/oracle/router_client.py", "upload_exercise", "erfasse"): "TestModuleAOverTheRoute",
    ("tools/oracle_dev/einzellauf.py", "_lauf_a", "erfasse"): "TestSingleRunCli",
}

#: The functions that hand a run to the gateway — `.run(..., schema_name=...)`.
GATEWAY_CALLERS: frozenset[tuple[str, str]] = frozenset(
    {("app/oracle/aufgabe/service.py", "erfasse")}
)

#: The functions whose SQL writes to `runs`. All in the one writer.
RUNS_WRITERS: frozenset[tuple[str, str]] = frozenset(
    {
        ("app/storage/transkript.py", "_schreibe"),
        ("app/storage/transkript.py", "ergaenze_notiz"),
        ("app/storage/transkript.py", "link_exercise"),
        # Order 46 §7.2: the anchor from a run to the version it produced —
        # `runs.solution_id`, a column nobody wrote until then. Its callers
        # were modules B and C; the writer keeps it with the column.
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
        # broken, not finished (task 38 §3). Two since modules B and C went.
        assert len(RUN_ORIGINS) >= 2
        assert len(found) >= 2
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
        assert named == {"TestModuleAOverTheRoute", "TestSingleRunCli"}
        assert not missing, f"RUN_ORIGINS names test classes that do not exist: {missing}"

    def test_only_module_a_calls_the_gateway(self) -> None:
        """There is no way to a row that avoids the entry method."""
        assert len(GATEWAY_CALLERS) == 1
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
            "    await modul.erfasse(blatt)\n"
            "    await modul.loese_text('Loese $x$.')\n"
            "def schedule(modul):\n"
            "    return lambda: modul.erfasse(datei)\n"
            "async def elsewhere(gateway):\n"
            "    await gateway.run(system_prompt='', schema_name='x', montiere=None)\n"
            "def writer(db):\n"
            "    db.ausfuehren('UPDATE runs SET notes = ? WHERE id = ?', ())\n"
            "    Laufprotokoll(modul='a')\n"
            "    '''INSERT INTO runs in a docstring is no write'''\n"
        )

        # `loese_text` was an entry method of module B; it is no longer one.
        assert entry_call_sites("x.py", planted) == {
            ("x.py", "tuning_loop", "erfasse"),
            ("x.py", "schedule", "erfasse"),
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
    """`python -m tools.oracle_dev run-modul` — `_lauf_a`, module A's single run.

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
    """Why `exercise_id` is stored although it can be derived (criterion 4).

    Module A's row names the sheet and no subexercise. The rows of modules B and
    C named both, and such rows stay in a database after those modules were
    removed — the second test writes one the way the writer wrote it.
    """

    async def test_deleting_the_sheet_keeps_the_cost_attributable(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """`exercise_id` has no foreign key: a run of module A keeps its sheet."""
        async with running_host(settings, clock, id_factory, RoutedProvider()) as (client, app):
            datenbank = app.state.datenbank
            response = await send(upload(client, "trace-a-deleted-later"))
            sheet = response.json()["exerciseId"]
            before = [trace(row) for row in runs_of(app)]
            datenbank.ausfuehren("DELETE FROM exercises WHERE id = ?", (sheet,))
            after = [trace(row) for row in runs_of(app)]

        assert response.status_code == 201, response.text
        assert before == [("a", "trace-a-deleted-later", None, sheet)]
        assert after == before

    async def test_an_old_row_of_a_subexercise_keeps_its_sheet(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """`runs.subexercise_id` is `ON DELETE SET NULL`; `exercise_id` has no foreign key.

        A row of module B, written by the host's writer as before the cut: the
        writer takes the sheet from the subexercise. Deleting the sheet cascades
        to its subexercises, and the row loses its first anchor. The second one
        stays — which is the whole reason it is there, and the reason it must not
        be a foreign key with the same rule.
        """
        async with running_host(settings, clock, id_factory, RoutedProvider()) as (_, app):
            datenbank = app.state.datenbank
            builders.lege_teilaufgabe_an(datenbank, teilaufgabe_id="sub_del", aufgabe_id="ex_del")
            oeffne_schreiber(datenbank, ids=RandomIdFactory(), clock=SystemClock()).schreibe(
                Laufprotokoll(
                    modul="b",
                    model_id="fake-model-1",
                    prompt_hash="0" * 64,
                    parsed_ok=True,
                    subexercise_id="sub_del",
                )
            )
            before = [trace(row) for row in runs_of(app)]
            datenbank.ausfuehren("DELETE FROM exercises WHERE id = 'ex_del'")
            after = [trace(row) for row in runs_of(app)]

        assert before == [("b", None, "sub_del", "ex_del")]
        assert after == [("b", None, None, "ex_del")]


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
        """The language mechanism a task started from a request relies on, on its own.

        The background solve of module B relied on it until that module went;
        the property belongs to the context and holds without it.
        """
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
