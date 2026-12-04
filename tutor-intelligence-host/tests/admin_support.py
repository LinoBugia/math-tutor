"""Shared tools of the admin realm proofs (order 43).

Everything here builds the realm **the way the host builds it**: the app comes
from `create_app()`, the three doors from `admin_app()`, `aussen_app()` and the
bare app — the objects `app/server.py` serves. A proof that drove a different
shell than the host uses would be no proof (the rule of
`tests/integration/test_aussenweg.py`).
"""

from __future__ import annotations

import base64
import hashlib
import itertools
import json
import logging
import pathlib
import re
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from pydantic import SecretStr

from app.admin import router as admin_router_module
from app.admin.gate import admin_app
from app.aussen import aussen_app
from app.core.config import Settings
from app.core.middleware import ADMIN_KEY_HEADER
from app.storage.datenbank import Datenbank
from tests.catalog_support import SYMBOL_DOCUMENT, documents, facts
from tests.conftest import NEEDS_A_RUN, TEST_AGENT_SECRET, make_png
from tests.routen import Routeneintrag

#: The admin key of the suite — long enough to count as configured, and spelled
#: so that it cannot occur in a log line by accident.
TEST_ADMIN_KEY = "tstADMINk9Qw3ZpL7vRx2YbN5mHs8Jd4Tg6Fc1Ue"

#: The three ports of the proofs. Nothing binds to them; they tell the three
#: doors apart in the settings, exactly as in operation.
INNER_PORT = 8080
OUTER_PORT = 8081
ADMIN_PORT = 8082

#: Floor of the admin route set — the ten routes of order 43, the nine of order
#: 44, the ten of order 45, the seven of order 46 and the four of order 49 in
#: `app/admin/router.py`, less the two workshop routes that started a solve of
#: module B or a follow-up of module C: they went with those modules. The floor
#: is the exact count, so that a route that goes as well turns the proofs red.
ADMIN_ROUTES_AT_LEAST = 38

#: A prompt of the fixture database (`tests/conftest.py` imports `prompts/*.md`)
#: — the one the routes with `{promptId}` are driven on. Module A's, the one
#: module that runs since modules B and C were removed.
PROMPT_ID = "oracle-aufgabe-v1"

#: A symbol of the fixture's catalog — the one the routes with `{symbolId}` are
#: driven on. **Read from the delivery**, not written down: the first symbol of
#: the file, whichever it is (order 49).
SYMBOL_ID = facts().symbol_ids[0]

#: A path that exists in no realm. For every "the same as a path that exists
#: nowhere" comparison.
NOWHERE = "/es-gibt-mich-nicht"

SUBEXERCISE = "sub_admin"
REQUEST_ID = "req-admin-proof-0001"

#: A second subexercise of the fixture **without** a solution and one with an
#: ambiguity — the three branches of `GET /get-solution/…` (order 44 §3).
OPEN_SUBEXERCISE = "sub_open"
BLOCKED_SUBEXERCISE = "sub_blocked"
#: A sheet no model produced (order 46): one subexercise, one version with
#: `origin = curated`, **no `runs` row**.
CURATED_EXERCISE = "ex_curated"
CURATED_SUBEXERCISE = "sub_curated"
CURATED_SOLUTION_MARK = "CURATED-SOLUTION-7f3a"

#: Public addresses of the proofs. Nothing resolves them: `workshop_clients()`
#: maps each to the ASGI object a tunnel would reach (order 44 criterion 5).
TUNNEL_RIGHT_PORT = "https://tunnel-8081.test"
TUNNEL_WRONG_PORT = "https://tunnel-8080.test"
TUNNEL_ADMIN_PORT = "https://tunnel-8082.test"
TUNNEL_PARKED = "https://parked.test"
TUNNEL_DEAD = "https://dead.test"


def admin_settings(db_path: pathlib.Path, **overrides: Any) -> Settings:
    """Settings with all three doors open and both keys configured."""
    values: dict[str, Any] = {
        "environment": "test",
        "db_path": str(db_path),
        "cors_allow_origins": ["http://localhost:5173"],
        "max_request_bytes": 64 * 1024,
        "log_json": True,
        "agent_secret": SecretStr(TEST_AGENT_SECRET),
        "port": INNER_PORT,
        "public_port": OUTER_PORT,
        "admin_port": ADMIN_PORT,
        "admin_secret": SecretStr(TEST_ADMIN_KEY),
    }
    values.update(overrides)
    return Settings(**values)


def key_headers(key: str = TEST_ADMIN_KEY) -> dict[str, str]:
    return {ADMIN_KEY_HEADER: key}


def client_for(asgi_app: Any, base_url: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=asgi_app), base_url=base_url)


def admin_door(app: Any) -> httpx.AsyncClient:
    """Through the admin gate, built like in operation. **Without** a default key:
    a client that sent it invisibly could never see a rejection.
    """
    return client_for(admin_app(app), "http://admin.test")


def inner_door(app: Any) -> httpx.AsyncClient:
    """The inner listener: the bare app, as `uvicorn app.main:app` serves it."""
    return client_for(app, "http://inner.test")


def outer_door(app: Any) -> httpx.AsyncClient:
    """The outer listener: through `AussenTor`, built like in operation."""
    return client_for(aussen_app(app), "http://outer.test")


def concrete(template: str, **ids: str) -> str:
    """A real path for a route template. Unknown parameters get a harmless value."""
    return re.sub(r"\{(\w+)(:\w+)?\}", lambda match: ids.get(match.group(1), "x_1"), template)


def comparable(answer: httpx.Response) -> tuple[int, str, tuple[tuple[str, str], ...]]:
    """What a caller can see of an answer — without the request id.

    **Status, body and every header with its value**, not only the header
    names: order 43 criterion 4 demands "zeichengleich … auch in Kopfzeilen und
    Statuscode". The request id differs per request and is meant to.
    """
    request_id = answer.headers.get("x-request-id", "")
    body = answer.text.replace(request_id, "<id>") if request_id else answer.text
    headers = tuple(
        sorted(
            (name.lower(), "<id>" if name.lower() == "x-request-id" else value)
            for name, value in answer.headers.items()
        )
    )
    return answer.status_code, body, headers


async def solve_once(app: Any, subexercise_id: str = SUBEXERCISE) -> None:
    """One stored solution for the subexercise — **without** any run.

    The version is written with `builders.lege_loesung_an()`, so the console
    has a solved subexercise to show and no provider is asked. A test that needs a
    run — its row in `runs`, its costs, its transcript — takes `run_module_a_once()`
    on top.
    """
    from tests.oracle import builders

    builders.lege_loesung_an(
        app.state.datenbank, teilaufgabe_id=subexercise_id, loesung_id=f"sol_{subexercise_id}"
    )


def wants_a_run(request: pytest.FixtureRequest) -> bool:
    """Whether the test this fixture is built for carries the marker
    `needs_a_run` — then the fixture runs module A once on top of the stored
    solution.
    """
    return request.node.get_closest_marker(NEEDS_A_RUN) is not None


async def run_module_a_once(app: Any, request_id: str = REQUEST_ID) -> str:
    """One real module A run over `POST /api/exercises` — so that `runs` holds a
    row with a request id, a sheet and a transcript for the console to show.

    The provider is the fixture's fake one, so the run costs nothing outside the
    process. Module A records the sheet it creates, not a subexercise: the row
    names `exercise_id` and leaves `subexercise_id` empty. Returns the id of the
    new sheet.
    """
    from app.oracle.router_client import UPLOAD_EXERCISE_PATH

    async with inner_door(app) as client:
        answer = await client.post(
            UPLOAD_EXERCISE_PATH,
            content=make_png(16, 8),
            headers={"content-type": "image/png", "x-request-id": request_id},
            params={"filename": "blatt.png"},
        )
    assert answer.status_code == 201, answer.text
    return str(answer.json()["exerciseId"])


# --- Where the probes of the workshop go (order 44) ---------------------------------


async def parked_domain(scope: Any, receive: Any, send: Any) -> None:
    """Something that answers `404` to everything and is **no host**: it echoes
    no request id. What a parked domain or a proxy's error page looks like.
    """
    assert scope["type"] == "http"
    await send(
        {
            "type": "http.response.start",
            "status": 404,
            "headers": [(b"content-type", b"text/html")],
        }
    )
    await send({"type": "http.response.body", "body": b"<h1>Not Found</h1>"})


class _DeadTransport(httpx.AsyncBaseTransport):
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("nobody there", request=request)


def workshop_clients(app: Any, log: list[tuple[str, str, bool]] | None = None) -> Any:
    """The client factory of the proofs: **the objects the host serves**, reached
    by the address a probe would really use.

    The outer listener and the right tunnel lead through `aussen_app(app)`, the
    inner listener and the tunnel on the wrong port to the bare app, the tunnel
    on the admin port through `admin_app(app)`. `log` records every request
    that really left — `(base URL, path, carried the agent secret)` — so that
    "nothing was sent" and "the secret did not travel there" are statements
    about a list and not about a return value.
    """
    from app.core.middleware import AGENT_SECRET_HEADER

    settings = app.state.settings
    by_port = {
        settings.port: app,
        settings.public_port: aussen_app(app),
        settings.admin_port: admin_app(app),
    }
    by_address: dict[str, Any] = {
        TUNNEL_RIGHT_PORT: aussen_app(app),
        TUNNEL_WRONG_PORT: app,
        TUNNEL_ADMIN_PORT: admin_app(app),
        TUNNEL_PARKED: parked_domain,
    }

    def factory(base_url: str, timeout_seconds: float) -> httpx.AsyncClient:
        del timeout_seconds

        async def record(request: httpx.Request) -> None:
            if log is not None:
                carried = request.headers.get(AGENT_SECRET_HEADER) == TEST_AGENT_SECRET
                log.append((base_url, request.url.path, carried))

        hooks = {"request": [record]}
        if base_url == TUNNEL_DEAD:
            return httpx.AsyncClient(
                transport=_DeadTransport(), base_url=base_url, event_hooks=hooks
            )
        target = by_address.get(base_url)
        if target is None:
            target = by_port[urlsplit(base_url).port]
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=target), base_url=base_url, event_hooks=hooks
        )

    return factory


def knock_through_the_gate(app: Any) -> None:
    """Lets lamps 4 and 5 knock at the outer way **through the gate the host
    serves** (`aussen_app(app)`) instead of at a port nothing listens on.

    Without it lamp 4 is red in every proof — the first red lamp ends the list,
    and a proof about lamp 6 or 7 would read `not_reached` and say nothing.
    """
    from app.admin.lamps import OuterAnswer

    gate = aussen_app(app)

    async def probe(method: str, path: str, headers: Any) -> OuterAnswer:
        async with client_for(gate, "http://outer.test") as client:
            answer = await client.request(method, path, headers=dict(headers))
        return OuterAnswer(
            status=answer.status_code,
            headers={name.lower(): value for name, value in answer.headers.items()},
            body=answer.text,
        )

    app.state.admin_outer_probe = probe


def route_label(eintrag: Routeneintrag) -> str:
    return f"{'/'.join(eintrag.methoden)} {eintrag.pfad}"


@asynccontextmanager
async def built_admin_app(
    db_path: pathlib.Path,
    clock: Any,
    id_factory: Any,
    *,
    solve_with: str | None = TEST_AGENT_SECRET,
    provider: Any | None = None,
    with_a_run: bool = False,
    **overrides: Any,
) -> AsyncIterator[Any]:
    """The app `app/server.py` builds with all three doors — with a real oracle
    module and one solved subexercise, so that every admin route has something to
    show and a leak would be a leak of real content.

    `solve_with` names the agent secret that would deliver the fixture's
    solution — `None` where nobody outside the process knows it (a generated
    one): then nothing is stored. The solution itself is stored without a
    request (`solve_once()`), so the value is not sent anywhere.

    `with_a_run` adds one real module A run (`run_module_a_once()`) — for the
    tests that need a row in `runs`.
    """
    from app.main import create_app
    from app.oracle.composition import install_oracle_module
    from tests.conftest import run_lifespan
    from tests.oracle import builders
    from tests.oracle.conftest import make_module

    settings = admin_settings(db_path, **overrides)
    app = create_app(settings, clock=clock, id_factory=id_factory)
    install_oracle_module(
        app,
        make_module(
            settings,
            # A provider of the caller's where the answers matter.
            provider if provider is not None else builders.RoutedProvider(),
            id_factory,
            app.state.datenbank,
        ),
    )
    builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id=SUBEXERCISE)
    async with run_lifespan(app):
        if solve_with is not None:
            await solve_once(app)
        if with_a_run:
            await run_module_a_once(app)
        # The probes of the workshop (order 44) go where a real request would
        # go — through the gate the host serves, not past it.
        app.state.admin_workshop_client_factory = workshop_clients(app)
        yield app


def add_open_and_blocked(app: Any) -> None:
    """The other two branches of `GET /get-solution/…` next to the solved one: a
    subexercise without a solution, and one with an ambiguity.
    """
    from tests.oracle import builders

    builders.lege_teilaufgabe_an(
        app.state.datenbank, teilaufgabe_id=OPEN_SUBEXERCISE, aufgabe_id="ex_open"
    )
    builders.lege_teilaufgabe_an(
        app.state.datenbank,
        teilaufgabe_id=BLOCKED_SUBEXERCISE,
        aufgabe_id="ex_blocked",
        ambiguity="The exponent is not legible.",
    )
    add_curated_sheet(app)


def add_curated_sheet(app: Any) -> None:
    """A curated sheet next to the model-made ones (order 46) — so that the views
    have one to show, the export has one to write, and a leak of its solution
    would be a leak of a recognizable text. Part of the state **before** the
    first fingerprint, like the two above.
    """
    from app.storage.inhalte import CuratedPart, CuratedSheet, Inhalte

    Inhalte(app.state.datenbank).create_curated_exercises(
        [
            CuratedSheet(
                exercise_id=CURATED_EXERCISE,
                # The bare title, as the curated writer stores it since order 54a.
                source_file="Kurs 11b, Blatt 3",
                parts=(
                    CuratedPart(
                        subexercise_id=CURATED_SUBEXERCISE,
                        solution_id="sol_curated",
                        label="a",
                        subexercise_md="Solve $x^2 = 9$.",
                        solution_md=f"{CURATED_SOLUTION_MARK}: $x = \\pm 3$.",
                        symbol_classes=(),
                    ),
                ),
            )
        ],
        jetzt=app.state.clock.now(),
    )


def admin_requests(app: Any) -> list[tuple[str, str]]:
    """`(label, concrete path)` for **every** registered admin route — from the
    built app, with the lower bound of `tests/routen.admin_routen`.
    """
    return [(request.label, request.path) for request in admin_request_plan(app)]


@dataclass(frozen=True)
class AdminRequest:
    """One admin route, ready to be driven **the way it is meant to be called**."""

    label: str
    template: str
    method: str
    path: str
    #: The JSON bodies it is driven with — one request per body. `(None,)` for a
    #: `GET`. A `POST` nobody described here is driven with `{}`: a route added
    #: tomorrow is driven without anyone thinking of it, and if it does not
    #: answer `200` to that, the proof that drives it is red and says so.
    bodies: tuple[dict[str, Any] | None, ...]


#: A fresh package name per plan: the export refuses a name that exists, and a
#: proof that drives it twice must succeed twice to prove anything.
_package_numbers = itertools.count(1)


#: The bodies of the workshop routes that **read** (order 44). Each is driven on
#: the solved subexercise *and* on the unsolved one: the second is the case in
#: which a careless probe would start a solve.
def _reading_bodies() -> dict[str, tuple[dict[str, Any], ...]]:
    routes = admin_router_module
    both = (
        {"subexerciseId": SUBEXERCISE},
        {"subexerciseId": OPEN_SUBEXERCISE},
        {"subexerciseId": SUBEXERCISE, "target": "public", "publicAddress": TUNNEL_RIGHT_PORT},
    )
    return {
        routes.PROOF_AGENT_ROUTES_PATH: both,
        routes.WEBHOOK_PROBE_PATH: both,
        routes.PROOF_CLIENT_REALM_ABSENT_PATH: (
            {},
            {"target": "public", "publicAddress": TUNNEL_WRONG_PORT},
        ),
        routes.TUNNEL_PROBE_PATH: (
            {"publicAddress": TUNNEL_RIGHT_PORT, "subexerciseId": SUBEXERCISE},
            {"publicAddress": TUNNEL_RIGHT_PORT, "subexerciseId": OPEN_SUBEXERCISE},
            {"publicAddress": TUNNEL_WRONG_PORT},
        ),
        # Order 45: the question "would this value be accepted?" — asked with a
        # value that would be, one that would not, and a row the console does not
        # set. It is the route most tempting to let write "while it is at it".
        routes.CONFIGURATION_CHECK_PATH: (
            {"key": "exercise_list.max_entries", "value": "40"},
            {"key": "exercise_list.max_entries", "value": "0"},
            {"key": "solution_wait_seconds", "value": "10"},
            {"key": "oracle.branch", "value": "anthropic"},
        ),
        # Order 46: the export of the course package writes **files** and moves
        # no row — so it stands under the fingerprint check, and it has to
        # *succeed* there: a refused export would prove nothing about a working
        # one. Needs a curated sheet (`add_curated_sheet`).
        routes.COURSE_PACKAGE_EXPORT_PATH: ({"name": f"proof-{next(_package_numbers)}"},),
        # Order 49: "would this change of a symbol be accepted?" — asked with a
        # change that would be, one that would not, and one that moves nothing.
        # Like the question about a configuration value it is the route most
        # tempting to let write "while it is at it".
        routes.SYMBOL_CHECK_PATH: symbol_check_bodies(),
    }


def symbol_label(symbol_id: str = SYMBOL_ID) -> dict[str, str]:
    """The delivered label of a symbol, by language — a copy."""
    for record in documents()[SYMBOL_DOCUMENT]["symbole"]:
        if record["id"] == symbol_id:
            return dict(record["label"])
    raise AssertionError(f"the delivery holds no symbol {symbol_id!r}")


def symbol_check_bodies() -> tuple[dict[str, Any], ...]:
    """Three questions to `POST /admin/api/symbols/check`, built from the delivery."""
    label = symbol_label()
    fallback = facts().fallback_locale
    return (
        {"symbolId": SYMBOL_ID, "label": {**label, fallback: label[fallback] + " (probe)"}},
        # A line break is no label: refused by the form check, answered with 200.
        {"symbolId": SYMBOL_ID, "label": {**label, fallback: "two\nlines"}},
        {"symbolId": SYMBOL_ID},
    )


def confirming_bodies() -> dict[str, dict[str, Any]]:
    """The body with which each route of `RUNNING_ROUTES` **really runs** —
    confirmation included. An entry without a line here cannot be driven, and
    the narrowness check says so instead of skipping it. The routes that *set*
    something are driven by `tests/integration/test_admin_setting.py`, with the
    change each case expects.
    """
    routes = admin_router_module
    return {
        routes.SINGLE_RUN_PATH: {"module": "a"},
    }


def admin_request_plan(app: Any) -> list[AdminRequest]:
    """Every registered admin route with its method and bodies — **from the built
    app**, with the lower bound of `tests/routen.admin_routen`.
    """
    from tests.routen import admin_routen

    run = app.state.datenbank.eine_zeile("SELECT id FROM runs LIMIT 1")
    sheet = app.state.datenbank.eine_zeile("SELECT exercise_id FROM subexercises LIMIT 1")
    assert run is not None and sheet is not None, "the fixture must have solved once"
    reading = _reading_bodies()
    plan: list[AdminRequest] = []
    for eintrag in admin_routen(app, mindestens=ADMIN_ROUTES_AT_LEAST):
        methods = sorted(set(eintrag.methoden) - {"HEAD", "OPTIONS"})
        assert len(methods) == 1, (eintrag.pfad, eintrag.methoden)
        method = methods[0]
        bodies: tuple[dict[str, Any] | None, ...] = (
            (None,) if method == "GET" else tuple(reading.get(eintrag.pfad, ({},)))
        )
        plan.append(
            AdminRequest(
                label=route_label(eintrag),
                template=eintrag.pfad,
                method=method,
                path=concrete(
                    eintrag.pfad,
                    runId=str(run["id"]),
                    subexerciseId=SUBEXERCISE,
                    exerciseId=str(sheet["exercise_id"]),
                    promptId=PROMPT_ID,
                    version="1",
                    symbolId=SYMBOL_ID,
                ),
                bodies=bodies,
            )
        )
    return plan


async def drive(client: httpx.AsyncClient, request: AdminRequest) -> list[httpx.Response]:
    """Sends the request once per body, with the key."""
    return [
        await client.request(request.method, request.path, headers=key_headers(), json=body)
        for body in request.bodies
    ]


# --- Everything a run wrote into the log (criterion 5) ------------------------------


def _all_forms(record: logging.LogRecord) -> list[str]:
    from app.core.logging import SafeJsonFormatter, SafeTextFormatter

    # Both line forms the host can write — and, stricter than the order asks,
    # the raw record too: a key in an `extra` field the formatter drops never
    # reaches a line, but it has no business being there.
    return [
        SafeJsonFormatter().format(record),
        SafeTextFormatter().format(record),
        record.getMessage(),
        repr({name: value for name, value in vars(record).items() if name != "exc_info"}),
    ]


@contextmanager
def every_log_line() -> Iterator[list[str]]:
    """Every log record created while the block runs — of every logger.

    **Through the record factory and not through a handler.** The first version
    of this capture hung a handler on the root logger; `create_app()` calls
    `configure_logging()`, which removes every root handler, and the capture saw
    **zero** lines while the search over them was green. The lower bound in
    `tests/integration/test_admin_key_nowhere.py` caught it. The factory sees a
    record when it is created, whatever handlers come and go afterwards.

    The list is filled when the block ends: a record gets its `extra` fields
    only after the factory returns.
    """
    records: list[logging.LogRecord] = []
    lines: list[str] = []
    previous = logging.getLogRecordFactory()

    def factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
        record = previous(*args, **kwargs)
        records.append(record)
        return record

    logging.setLogRecordFactory(factory)
    try:
        yield lines
    finally:
        logging.setLogRecordFactory(previous)
        for record in records:
            lines.extend(_all_forms(record))


def fragments(secret: str, *, at_least: int = 8) -> list[str]:
    """The value and every piece of it that is long enough to be one — "auch
    nicht gekürzt" (order 43 §3).
    """
    return [
        secret[start : start + length]
        for length in range(at_least, len(secret) + 1)
        for start in range(0, len(secret) - length + 1)
    ]


def forms_of(secret: str) -> dict[str, tuple[str, int]]:
    """The secret as it could stand in a text without standing there as itself —
    each form with the length of a piece of it that still carries eight
    characters of the value.

    Reversed, hex and Base64 (both alphabets, at the three offsets a piece of the
    value can start on within a group of three bytes). Upper and lower case are
    not forms here: `places_that_carry()` compares without regard to case.
    """
    raw = secret.encode("utf-8")
    forms: dict[str, tuple[str, int]] = {
        "as is": (secret, 8),
        "reversed": (secret[::-1], 8),
        # Two hex digits per byte.
        "hex": (raw.hex(), 16),
    }
    for offset in range(3):
        for name, encode in (
            ("base64", base64.b64encode),
            ("base64url", base64.urlsafe_b64encode),
        ):
            # Four characters per three bytes: twelve carry nine bytes.
            forms[f"{name}+{offset}"] = (encode(raw[offset:]).decode("ascii").rstrip("="), 12)
    return forms


def pieces_of(secret: str) -> set[str]:
    """Every piece of every form of the secret of its form's length, case-folded.

    The shortest pieces are enough: a longer piece in a text contains one of them.
    """
    return {
        text[start : start + length].casefold()
        for text, length in forms_of(secret).values()
        for start in range(len(text) - length + 1)
    }


def places_that_carry(secret: str, texts: list[str]) -> list[str]:
    """The texts in which the secret or a fragment of it stands — as it is, in
    upper or lower case, reversed, as hex or as Base64 (`forms_of()`)."""
    pieces = fragments(secret)
    assert len(pieces) >= 100, "a search over no fragments finds nothing"
    searched = pieces_of(secret)
    assert {piece.casefold() for piece in pieces if len(piece) == 8} <= searched
    folded = [(text, text.casefold()) for text in texts]
    return [text[:160] for text, low in folded if any(piece in low for piece in searched)]


# --- The fingerprint of the database (criterion 6) ---------------------------------


def database_fingerprint(datenbank: Datenbank) -> tuple[str, dict[str, int]]:
    """A fingerprint of the **content** — every table, every row, every column.

    No file hash: WAL and timestamps of the file move while reading. What is
    hashed is the schema as SQLite holds it, `user_version`, and for every table
    all rows in a fixed order. Returned with it: the row count per table, so a
    proof can show that it fingerprinted something and not an empty file.
    """
    digest = hashlib.sha256()
    counts: dict[str, int] = {}
    schema = datenbank.abfragen(
        "SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name"
    )
    digest.update(json.dumps([tuple(row) for row in schema], default=str).encode("utf-8"))
    version = datenbank.eine_zeile("PRAGMA user_version")
    digest.update(json.dumps(None if version is None else tuple(version)).encode("utf-8"))
    for row in schema:
        if row["type"] != "table":
            continue
        table = str(row["name"])
        rows = [
            tuple(zeile)
            for zeile in datenbank.abfragen(f'SELECT * FROM "{table}"')  # noqa: S608 - names from sqlite_master
        ]
        rows.sort(key=lambda zeile: json.dumps(zeile, default=repr, sort_keys=True))
        counts[table] = len(rows)
        digest.update(table.encode("utf-8"))
        digest.update(json.dumps(rows, default=repr).encode("utf-8"))
    return digest.hexdigest(), counts


def table_fingerprints(datenbank: Datenbank) -> dict[str, str]:
    """One fingerprint of the content **per table** — to say *which* tables a
    route changed, also where a value changed in place and no count moved.
    """
    found: dict[str, str] = {}
    tables = datenbank.abfragen("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")
    for row in tables:
        table = str(row["name"])
        rows = [
            tuple(zeile)
            for zeile in datenbank.abfragen(f'SELECT * FROM "{table}"')  # noqa: S608 - names from sqlite_master
        ]
        rows.sort(key=lambda zeile: json.dumps(zeile, default=repr, sort_keys=True))
        found[table] = hashlib.sha256(json.dumps(rows, default=repr).encode("utf-8")).hexdigest()
    return found


# --- Row by row: exactly the expected change (order 45 criterion 3) ------------------


def _primary_key(datenbank: Datenbank, table: str) -> list[str]:
    # The table name comes from `sqlite_master`, never from a caller.
    columns = datenbank.abfragen(f'PRAGMA table_info("{table}")')
    keyed = sorted((int(row["pk"]), str(row["name"])) for row in columns if int(row["pk"]) > 0)
    assert keyed, f"{table} has no primary key: its rows cannot be told apart"
    return [name for _, name in keyed]


def all_rows(datenbank: Datenbank) -> dict[str, dict[tuple[Any, ...], dict[str, Any]]]:
    """Every row of every table, keyed by table and primary key."""
    found: dict[str, dict[tuple[Any, ...], dict[str, Any]]] = {}
    tables = datenbank.abfragen("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")
    for entry in tables:
        table = str(entry["name"])
        key_columns = _primary_key(datenbank, table)
        found[table] = {
            tuple(row[column] for column in key_columns): dict(row)
            for row in datenbank.abfragen(f'SELECT * FROM "{table}"')  # noqa: S608
        }
    return found


def row_changes(
    before: dict[str, dict[tuple[Any, ...], dict[str, Any]]],
    after: dict[str, dict[tuple[Any, ...], dict[str, Any]]],
) -> list[tuple[Any, ...]]:
    """What moved between two snapshots — **every** row that did, sorted:

    ```text
    ("added",   table, key, row)
    ("removed", table, key, row)
    ("changed", table, key, {column: (old, new)})
    ```

    The check "exactly the expected change" is an equality on this list: a
    second row that moved is in it, whatever table it stands in.
    """
    changes: list[tuple[Any, ...]] = []
    for table in sorted(set(before) | set(after)):
        old_rows, new_rows = before.get(table, {}), after.get(table, {})
        for key in sorted(set(old_rows) | set(new_rows), key=repr):
            if key not in old_rows:
                changes.append(("added", table, key, new_rows[key]))
            elif key not in new_rows:
                changes.append(("removed", table, key, old_rows[key]))
            elif old_rows[key] != new_rows[key]:
                moved = {
                    column: (old_rows[key][column], new_rows[key][column])
                    for column in new_rows[key]
                    if old_rows[key][column] != new_rows[key][column]
                }
                changes.append(("changed", table, key, moved))
    return changes


__all__ = [
    "ADMIN_PORT",
    "ADMIN_ROUTES_AT_LEAST",
    "BLOCKED_SUBEXERCISE",
    "CURATED_EXERCISE",
    "CURATED_SOLUTION_MARK",
    "CURATED_SUBEXERCISE",
    "INNER_PORT",
    "NOWHERE",
    "OPEN_SUBEXERCISE",
    "OUTER_PORT",
    "PROMPT_ID",
    "REQUEST_ID",
    "SUBEXERCISE",
    "SYMBOL_ID",
    "TEST_ADMIN_KEY",
    "TUNNEL_ADMIN_PORT",
    "TUNNEL_DEAD",
    "TUNNEL_PARKED",
    "TUNNEL_RIGHT_PORT",
    "TUNNEL_WRONG_PORT",
    "AdminRequest",
    "add_curated_sheet",
    "add_open_and_blocked",
    "admin_door",
    "admin_request_plan",
    "admin_requests",
    "admin_settings",
    "all_rows",
    "built_admin_app",
    "client_for",
    "comparable",
    "concrete",
    "confirming_bodies",
    "database_fingerprint",
    "drive",
    "every_log_line",
    "fragments",
    "inner_door",
    "key_headers",
    "knock_through_the_gate",
    "outer_door",
    "parked_domain",
    "places_that_carry",
    "route_label",
    "row_changes",
    "run_module_a_once",
    "solve_once",
    "symbol_check_bodies",
    "symbol_label",
    "table_fingerprints",
    "wants_a_run",
    "workshop_clients",
]
