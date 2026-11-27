"""**The third realm** — three sets, one normal form, one door (order 43, criteria 1 to 4).

```text
127.0.0.1:8080   client and agent realm   — the bare app
127.0.0.1:8081   agent realm only         — aussen_app(app)
127.0.0.1:8082   admin realm only         — admin_app(app)
```

Every proof here drives the three doors **as `app/server.py` builds them**, and
every set it runs over comes from the built app with a lower bound
(`tests/routen.admin_routen`). Eleven appearances of a green guard over an empty
set are enough.

| Criterion | Class |
|---|---|
| 1 three times disjoint, one normal form | `TestThreeRealmsPairwiseDisjoint`,
  `TestTheSixDivergenceCasesAgainstTheThirdSet`,
  `TestAnAdminRouteInTheClientRouterStopsTheStart` |
| 2 not there from outside | `TestNotThereFromTheOtherDoors` |
| 3 no CORS | `TestNoCorsOnAnyAnswer` |
| 4 a wrong key learns nothing | `TestAWrongKeyLearnsNothing`, `TestNoEqualityOnTheKey` |
"""

from __future__ import annotations

import ast
import pathlib
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

from app.admin.gate import AdminDoorError, admin_app
from app.admin.router import WRITING_ROUTES, admin_paths
from app.aussen import (
    ADMIN_MODUL,
    AGENT_MODUL,
    AdminRealmMismatchError,
    AussenTor,
    RealmUeberschneidungError,
    admin_erreichbare_pfade,
    aussen_erreichbare_pfade,
    innen_erreichbare_pfade,
    pruefe_realmgrenze,
)
from app.core.ids import FixedClock, SequenceIdFactory
from app.core.middleware import ADMIN_DOOR, ADMIN_DOOR_KEY, ADMIN_KEY_PARAM
from app.main import ProductionConfigError, create_app
from app.oracle.composition import install_oracle_module
from tests.admin_support import (
    ADMIN_ROUTES_AT_LEAST,
    NOWHERE,
    SUBEXERCISE,
    TEST_ADMIN_KEY,
    add_open_and_blocked,
    admin_door,
    admin_request_plan,
    admin_settings,
    comparable,
    concrete,
    inner_door,
    key_headers,
    outer_door,
    route_label,
    solve_once,
    solve_through_module_b,
    wants_module_b,
    workshop_clients,
)
from tests.admin_support import drive as drive_the_way_it_is_meant
from tests.baum import BAUM
from tests.conftest import agent_headers, run_lifespan
from tests.routen import admin_routen

CLIENT_MODUL = "app.oracle.router_client"
CORS_HEADERS = (
    "access-control-allow-origin",
    "access-control-allow-credentials",
    "access-control-allow-methods",
    "access-control-allow-headers",
    "access-control-expose-headers",
    "access-control-max-age",
)
ORIGIN = "http://localhost:5173"
#: Sent with every compared request: the same incoming id makes two rejections
#: comparable **byte for byte**, content-length included.
FIXED_ID = {"x-request-id": "probe-0001"}

#: Headers a rejection may carry. Anything beyond would be information.
REJECTION_HEADERS = frozenset({"content-type", "content-length", "x-request-id", "cache-control"})

#: The two doors the admin realm must not be reachable through.
OTHER_DOORS = ("inner", "outer")
#: The two ways a key can travel: the header of the console, the query of the link.
KEY_CARRIERS = ("header", "query")
#: Bind values the admin door refuses. Everything but the literal `127.0.0.1`.
FOREIGN_BIND_VALUES = ("0.0.0.0", "localhost", "::1", "192.168.1.5")
#: The settings fields whose port the admin port must not share.
OTHER_PORT_FIELDS = ("port", "public_port")


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert ADMIN_ROUTES_AT_LEAST >= 10
    assert len(CORS_HEADERS) == 6
    assert len(REJECTION_HEADERS) == 4
    assert len(WRONG_KEYS) == 5
    assert len(DIVERGENCE_CASES) == 6
    assert len(ADMIN_SIDE_CASES) == 2
    assert len(OTHER_DOORS) == 2
    assert len(KEY_CARRIERS) == 2
    assert len(FOREIGN_BIND_VALUES) == 4
    assert len(OTHER_PORT_FIELDS) == 2
    assert len(admin_paths()) >= ADMIN_ROUTES_AT_LEAST


@pytest.fixture
async def built(
    eingerichteter_pfad: pathlib.Path,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    request: pytest.FixtureRequest,
) -> AsyncIterator[Any]:
    """The app `app/server.py` builds with all three doors — with a real oracle
    module and one solved subexercise, so that the admin routes have something
    to show and a leak would be a leak of real content.
    """
    from tests.oracle import builders
    from tests.oracle.conftest import make_module

    settings = admin_settings(eingerichteter_pfad)
    app = create_app(settings, clock=clock, id_factory=id_factory)
    install_oracle_module(
        app, make_module(settings, builders.RoutedProvider(), id_factory, app.state.datenbank)
    )
    builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id=SUBEXERCISE)
    async with run_lifespan(app):
        if wants_module_b(request):
            await solve_through_module_b(app)
        else:
            await solve_once(app)
        # Order 44: the probes of the workshop go through the gate the host serves.
        app.state.admin_workshop_client_factory = workshop_clients(app)
        add_open_and_blocked(app)
        yield app


def admin_requests(app: Any) -> list[tuple[str, str]]:
    """`(label, concrete path)` for **every** registered admin route — from the app."""
    run_id = app.state.datenbank.eine_zeile("SELECT id FROM runs LIMIT 1")["id"]
    sheet = app.state.datenbank.eine_zeile("SELECT exercise_id FROM subexercises LIMIT 1")
    return [
        (
            route_label(eintrag),
            concrete(
                eintrag.pfad,
                runId=str(run_id),
                subexerciseId=SUBEXERCISE,
                exerciseId=str(sheet["exercise_id"]),
            ),
        )
        for eintrag in admin_routen(app, mindestens=ADMIN_ROUTES_AT_LEAST)
    ]


# --- Criterion 1: three sets, pairwise disjoint ----------------------------------------


class TestThreeRealmsPairwiseDisjoint:
    def test_the_three_sets_are_what_the_three_routers_hold(self, built: Any) -> None:
        admin = admin_erreichbare_pfade(built)
        agent = aussen_erreichbare_pfade(built)
        client = innen_erreichbare_pfade(built)

        assert admin == admin_paths() and len(admin) >= ADMIN_ROUTES_AT_LEAST
        assert len(agent) >= 2 and len(client) >= 6
        assert not admin & agent and not admin & client and not agent & client

    def test_todays_routes_do_not_overlap(self, built: Any) -> None:
        pruefe_realmgrenze(built)

    def test_each_door_offers_exactly_its_set(self, built: Any) -> None:
        assert admin_app(built).pfade == admin_paths()
        assert not admin_app(built).pfade & aussen_erreichbare_pfade(built)

    def test_the_admin_door_is_the_checked_gate_class(self, built: Any) -> None:
        """One gate class, one normal form — not a second one for the third set."""
        assert type(admin_app(built)) is AussenTor

    def test_an_admin_route_the_key_check_does_not_cover_stops_the_start(
        self, built: Any
    ) -> None:
        hang_route(built, "/admin/api/forgotten", ADMIN_MODUL)

        with pytest.raises(AdminRealmMismatchError, match="/admin/api/forgotten"):
            pruefe_realmgrenze(built)

    def test_a_declared_admin_realm_without_routes_stops_the_start(self) -> None:
        """The twelfth place the empty set could hide in: the key check covers ten
        paths, and the route descent finds none of them in the admin module.
        Shown on a stub, because the rule is the subject and not today's routes.
        """
        stub = _Stub(
            [("/get-solution/{subexerciseId}", AGENT_MODUL), ("/api/exercises", CLIENT_MODUL)],
            agent=frozenset({"/get-solution/{subexerciseId}"}),
            admin=admin_paths(),
        )

        with pytest.raises(AdminRealmMismatchError, match="none"):
            pruefe_realmgrenze(stub)

    def test_a_stub_that_declares_no_admin_realm_is_asked_nothing(self) -> None:
        """Counter-direction: the rule for two realms still stands on its own."""
        stub = _Stub(
            [("/get-solution/{subexerciseId}", AGENT_MODUL), ("/api/exercises", CLIENT_MODUL)],
            agent=frozenset({"/get-solution/{subexerciseId}"}),
            admin=frozenset(),
        )

        pruefe_realmgrenze(stub)


class _Stub:
    """Routes and state, nothing else — the form `pruefe_realmgrenze()` reads."""

    class _Route:
        def __init__(self, path: str, module: str) -> None:
            self.path = path

            def endpoint() -> None:  # pragma: no cover - never called
                return None

            endpoint.__module__ = module
            self.endpoint = endpoint

    class _State:
        agent_realm_paths: frozenset[str] = frozenset()
        admin_realm_paths: frozenset[str] = frozenset()

    def __init__(
        self, routes: list[tuple[str, str]], *, agent: frozenset[str], admin: frozenset[str]
    ) -> None:
        self.routes = [self._Route(path, module) for path, module in routes]
        self.state = self._State()
        self.state.agent_realm_paths = agent
        self.state.admin_realm_paths = admin


def hang_route(app: Any, template: str, module: str, *, first: bool = True) -> None:
    """Hangs a route into the built app that belongs to the realm of `module`.

    Membership is the file (`AGENT_MODUL`, `ADMIN_MODUL`); in a test it is the
    `__module__` of the endpoint function — the same rule, the same effect.
    **In front**, because `app/main.py` includes the client router before the
    other two: a route someone writes into `router_client.py` stands before
    every agent and admin route.
    """

    async def handler() -> dict[str, str]:
        return {"answered_by": module}

    handler.__module__ = module
    app.add_api_route(template, handler, methods=["GET", "POST"])
    if first:
        app.router.routes.insert(0, app.router.routes.pop())


#: **The six known divergence cases, against the third set** (order 43, criterion 1).
#:
#: `name -> (template hung into the CLIENT router, method, path that then leaks)`.
#: They are the forms in which the gate and the start check have run apart
#: before (`UEBERSCHNEIDUNGSFAELLE` in `tests/integration/test_aussenweg.py`),
#: rebuilt around admin templates. The fifth is "crossed parameters" from the
#: client side; its other direction stands in `ADMIN_SIDE_CASES`.
DIVERGENCE_CASES: dict[str, tuple[str, str, str]] = {
    "trailing slash": ("/admin/api/runs/{runId}/", "GET", "/admin/api/runs/run_1/"),
    "convertor {rest:path}": ("/admin/{rest:path}", "GET", "/admin/api/overview"),
    "same path": ("/admin/api/overview", "GET", "/admin/api/overview"),
    "crossed parameters, from the client side": (
        "/{area}/api/runs/run_{number}",
        "GET",
        "/admin/api/runs/run_7",
    ),
    "%0A at the end of the path": ("/admin/api/runs/", "GET", "/admin/api/runs/\n"),
    "three free segments — a near miss for two realms, an overlap for three": (
        "/{a}/{b}/{c}",
        "GET",
        "/admin/api/lamps",
    ),
}

#: The other direction: a route written into the **admin** router that reaches
#: into another realm. `name -> (template, module whose realm it reaches into)`.
ADMIN_SIDE_CASES: dict[str, tuple[str, str]] = {
    "crossed parameters, from the admin side, into the agent realm": (
        "/{area}/sub_{number}",
        AGENT_MODUL,
    ),
    "an admin catch-all over the client realm": ("/api/{rest:path}", CLIENT_MODUL),
}


def _scope(method: str, path: str, *, key: str | None) -> dict[str, Any]:
    headers = [(b"x-request-id", b"probe-0001")]
    if key is not None:
        headers.append((b"x-admin-key", key.encode("latin-1")))
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "scheme": "http",
        "method": method,
        "path": path,
        "raw_path": path.encode("utf-8"),
        "root_path": "",
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 51234),
        "server": ("127.0.0.1", 8082),
    }


async def drive(gate: Any, method: str, path: str, *, key: str | None) -> tuple[int, str | None]:
    """`(status, module of the answering endpoint)` — read from the scope, where
    the router itself writes the route. Not computed by a second pattern match.
    """
    scope = _scope(method, path, key=key)
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await gate(scope, receive, send)
    endpoint = getattr(scope.get("route"), "endpoint", None) or scope.get("endpoint")
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    return status, None if endpoint is None else str(getattr(endpoint, "__module__", ""))


class TestTheSixDivergenceCasesAgainstTheThirdSet:
    @pytest.mark.parametrize("case", sorted(DIVERGENCE_CASES))
    def test_the_overlap_stops_the_start(self, built: Any, case: str) -> None:
        template, _, _ = DIVERGENCE_CASES[case]
        pruefe_realmgrenze(built)  # positive probe: before, it holds
        hang_route(built, template, CLIENT_MODUL)

        with pytest.raises(RealmUeberschneidungError, match="admin gate"):
            pruefe_realmgrenze(built)

    @pytest.mark.parametrize("case", sorted(DIVERGENCE_CASES))
    async def test_without_the_abort_a_client_handler_answers_behind_the_admin_door(
        self, built: Any, case: str
    ) -> None:
        """**The abort is no ornament.** The start check is skipped on purpose and
        the door built by hand from the admin paths — what the host would do
        silently without the check. The gate lets the path through, the key
        check accepts it, and the app routes it to the **client** handler.
        """
        from app.admin.gate import AdminDoorMark

        template, method, path = DIVERGENCE_CASES[case]
        hang_route(built, template, CLIENT_MODUL)
        gate = AussenTor(AdminDoorMark(built), erlaubte_pfade=admin_paths())

        status, module = await drive(gate, method, path, key=TEST_ADMIN_KEY)

        assert (status, module) == (200, CLIENT_MODUL), (case, status, module)

    @pytest.mark.parametrize("case", sorted(ADMIN_SIDE_CASES))
    def test_an_admin_route_that_reaches_into_another_realm_stops_the_start(
        self, built: Any, case: str
    ) -> None:
        template, _ = ADMIN_SIDE_CASES[case]
        built.state.admin_realm_paths = built.state.admin_realm_paths | {template}
        hang_route(built, template, ADMIN_MODUL)

        with pytest.raises(RealmUeberschneidungError):
            pruefe_realmgrenze(built)

    def test_a_near_miss_does_not_stop_the_start(self, built: Any) -> None:
        """The check is exact, not loud: one character away is no overlap."""
        for template in ("/admi", "/admin-{x}", "/administration", "/admin/apis/overview"):
            hang_route(built, template, CLIENT_MODUL)

        pruefe_realmgrenze(built)


class TestAnAdminRouteInTheClientRouterStopsTheStart:
    """The counter-probe criterion 1 names, standing: *"Trag eine Admin-Route
    testweise zusätzlich in den Client-Router ein — der Start muss abbrechen."*
    """

    def test_create_app_stops(
        self, eingerichteter_pfad: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from fastapi import APIRouter

        from app.admin.router import OVERVIEW_PATH
        from app.oracle import router_client

        async def overview_again() -> dict[str, str]:  # pragma: no cover - never called
            return {}

        overview_again.__module__ = router_client.__name__
        extra = APIRouter()
        extra.add_api_route(OVERVIEW_PATH, overview_again, methods=["GET"])
        monkeypatch.setattr(
            router_client.router, "routes", [*router_client.router.routes, *extra.routes]
        )

        with pytest.raises(RealmUeberschneidungError, match=OVERVIEW_PATH):
            create_app(admin_settings(eingerichteter_pfad))

    def test_without_the_extra_route_the_same_build_starts(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        create_app(admin_settings(eingerichteter_pfad)).state.datenbank.schliessen()


# --- Criterion 2: not there from the other doors --------------------------------------


class TestNotThereFromTheOtherDoors:
    @pytest.mark.solves_through_module_b
    async def test_every_admin_route_answers_through_its_own_door(self, built: Any) -> None:
        """The control: otherwise the 404s below only show that the routes are broken."""
        # Since order 44 each route with **its** method and body: nine of them
        # are `POST`, and a `GET` there is a 405 — which is what it should be
        # (`tests/integration/test_admin_workshop.py`), not the control.
        plan = [
            request
            for request in admin_request_plan(built)
            if request.template not in WRITING_ROUTES
        ]
        assert len(plan) >= ADMIN_ROUTES_AT_LEAST - len(WRITING_ROUTES)

        async with admin_door(built) as client:
            for request in plan:
                for answer in await drive_the_way_it_is_meant(client, request):
                    assert answer.status_code == 200, (
                        request.label,
                        answer.status_code,
                        answer.text[:200],
                    )

    @pytest.mark.solves_through_module_b
    @pytest.mark.parametrize("door", OTHER_DOORS)
    async def test_every_admin_route_is_the_404_of_a_path_that_exists_nowhere(
        self, built: Any, door: str
    ) -> None:
        """**With the right key** and, at the outer door, with the agent secret
        too — the dangerous caller is the one who has both from a configuration.
        Compared character for character, not described.
        """
        requests = admin_requests(built)
        assert len(requests) >= ADMIN_ROUTES_AT_LEAST
        headers = {**key_headers(), **agent_headers(), **FIXED_ID}
        opener = inner_door if door == "inner" else outer_door

        async with opener(built) as client:
            nowhere = await client.get(NOWHERE, headers=headers)
            assert nowhere.status_code == 404
            for label, path in requests:
                for url in (path, f"{path}?{ADMIN_KEY_PARAM}={TEST_ADMIN_KEY}"):
                    answer = await client.get(url, headers=headers)
                    assert answer.status_code == 404, (door, label, answer.status_code)
                    assert answer.content == nowhere.content, (door, label)
                    assert comparable(answer) == comparable(nowhere), (door, label)

    async def test_the_admin_door_offers_nothing_but_the_admin_realm(self, built: Any) -> None:
        """Each listener offers exactly its set — also the third one."""
        async with admin_door(built) as client:
            nowhere = await client.get(NOWHERE, headers={**key_headers(), **FIXED_ID})
            for path in ("/health/ready", "/health/live", "/api/instance", "/openapi.json",
                         f"/get-solution/{SUBEXERCISE}"):
                answer = await client.get(
                    path, headers={**key_headers(), **agent_headers(), **FIXED_ID}
                )
                assert comparable(answer) == comparable(nowhere), path

    async def test_the_outer_way_still_offers_exactly_the_agent_routes(
        self, built: Any
    ) -> None:
        """No line of order 43 widens what the open net reaches.

        Since order W1-02 the agent routes are four: the oracle sub-agent's way
        back (`/save-solution`, `/symbol-classes`) joined them — agent realm,
        behind the secret, and nothing of the admin realm with them.
        """
        from app.oracle.router_agent import (
            ORACLE_RECONSULT_PATH,
            ORACLE_SAVE_SOLUTION_PATH,
            ORACLE_SOLUTION_PATH,
            ORACLE_SYMBOL_CLASSES_PATH,
        )

        assert aussen_erreichbare_pfade(built) == {
            ORACLE_SOLUTION_PATH,
            ORACLE_RECONSULT_PATH,
            ORACLE_SAVE_SOLUTION_PATH,
            ORACLE_SYMBOL_CLASSES_PATH,
        }

    async def test_the_mark_is_an_object_a_caller_cannot_send(self, built: Any) -> None:
        """A header or a query parameter named like the mark opens nothing."""
        async with inner_door(built) as client:
            answer = await client.get(
                f"/admin/api/overview?{ADMIN_DOOR_KEY}=1",
                headers={**key_headers(), ADMIN_DOOR_KEY: "1", "x-tih-admin-door": "1"},
            )
        assert answer.status_code == 404
        assert ADMIN_DOOR is not None and not isinstance(ADMIN_DOOR, str)


# --- Criterion 3: no CORS -------------------------------------------------------------


class TestNoCorsOnAnyAnswer:
    @pytest.mark.solves_through_module_b
    async def test_not_on_success_not_on_error_not_on_options(self, built: Any) -> None:
        requests = admin_requests(built)
        assert len(requests) >= ADMIN_ROUTES_AT_LEAST
        preflight = {
            "origin": ORIGIN,
            "access-control-request-method": "GET",
            "access-control-request-headers": "x-admin-key",
        }
        seen = 0
        for opener in (admin_door, inner_door):
            async with opener(built) as client:
                for _, path in requests:
                    answers = [
                        await client.get(path, headers={**key_headers(), "origin": ORIGIN}),
                        await client.get(path, headers={"origin": ORIGIN}),
                        await client.get(path, headers={**key_headers("wrong"), "origin": ORIGIN}),
                        await client.options(path, headers={**key_headers(), **preflight}),
                        await client.options(path, headers=preflight),
                        await client.post(path, headers={**key_headers(), "origin": ORIGIN}),
                    ]
                    for answer in answers:
                        seen += 1
                        found = [name for name in CORS_HEADERS if name in answer.headers]
                        assert not found, (path, answer.request.method, found)
        assert seen >= 2 * 6 * ADMIN_ROUTES_AT_LEAST

    async def test_the_client_realm_next_to_it_does_get_cors(self, built: Any) -> None:
        """Counter-direction: the probe origin **is** one that gets a release —
        otherwise the class above would prove that nothing ever does.
        """
        async with inner_door(built) as client:
            answer = await client.get("/api/instance", headers={"origin": ORIGIN})
        assert answer.headers.get("access-control-allow-origin") == ORIGIN

    async def test_a_validation_error_carries_none_either(self, built: Any) -> None:
        async with admin_door(built) as client:
            answer = await client.get(
                "/admin/api/runs?limit=0", headers={**key_headers(), "origin": ORIGIN}
            )
        assert answer.status_code == 422
        assert not [name for name in CORS_HEADERS if name in answer.headers]


# --- Criterion 4: a wrong key learns nothing --------------------------------------------

#: Missing, empty, wrong, wrong with the same length, and off by one character.
WRONG_KEYS: dict[str, str | None] = {
    "missing": None,
    "empty": "",
    "wrong": "wrong",
    "wrong, same length": "x" * len(TEST_ADMIN_KEY),
    "off by one character": TEST_ADMIN_KEY[:-1] + ("A" if TEST_ADMIN_KEY[-1] != "A" else "B"),
}


class TestAWrongKeyLearnsNothing:
    @pytest.mark.solves_through_module_b
    @pytest.mark.parametrize("kind", sorted(WRONG_KEYS))
    @pytest.mark.parametrize("carrier", KEY_CARRIERS)
    async def test_the_answer_is_that_of_an_unknown_path(
        self, built: Any, kind: str, carrier: str
    ) -> None:
        """Status, body and headers — character for character. **No timing:** a
        test that compares run times turns moody and says nothing; the
        comparison is `compare_digest`, held by `TestNoEqualityOnTheKey`.
        """
        key = WRONG_KEYS[kind]
        requests = admin_requests(built)
        assert len(requests) >= ADMIN_ROUTES_AT_LEAST

        async with admin_door(built) as client:
            nowhere = await client.get(NOWHERE, headers=FIXED_ID)
            assert nowhere.status_code == 404
            assert set(nowhere.headers) <= REJECTION_HEADERS
            for label, path in requests:
                if key is None:
                    answer = await client.get(path, headers=FIXED_ID)
                elif carrier == "header":
                    answer = await client.get(path, headers={**key_headers(key), **FIXED_ID})
                else:
                    answer = await client.get(
                        path, params={ADMIN_KEY_PARAM: key}, headers=FIXED_ID
                    )
                assert answer.status_code == 404, (label, kind)
                assert answer.content == nowhere.content, (label, kind)
                assert comparable(answer) == comparable(nowhere), (label, kind)

    async def test_the_right_key_opens_in_the_header_and_in_the_query(self, built: Any) -> None:
        """Counter-direction — otherwise the class proves that the door is stuck."""
        async with admin_door(built) as client:
            by_header = await client.get("/admin/api/overview", headers=key_headers())
            by_query = await client.get("/admin", params={ADMIN_KEY_PARAM: TEST_ADMIN_KEY})
        assert by_header.status_code == 200 and by_query.status_code == 200
        assert by_query.headers["content-type"].startswith("text/html")

    async def test_the_rejection_names_no_path_no_module_no_trace(self, built: Any) -> None:
        async with admin_door(built) as client:
            answer = await client.get("/admin/api/runs", headers=key_headers("wrong"))
        assert answer.json()["error"]["code"] == "not_found"
        for forbidden in ("admin", "runs", "realm", "key", "app/", "Traceback", "router"):
            assert forbidden not in answer.text, forbidden


class TestNoEqualityOnTheKey:
    """`compare_digest`, never `==` — held as a property of the code, with its
    counter-probe standing next to it.
    """

    @staticmethod
    def equality_comparisons(source: str) -> list[str]:
        """Every `==`/`!=`/`in` inside the key check of the admin realm: the
        middleware class and the comparison function it calls.
        """
        tree = ast.parse(source)
        checked = [
            node
            for node in ast.walk(tree)
            if (isinstance(node, ast.ClassDef) and node.name == "AdminRealmMiddleware")
            or (isinstance(node, ast.FunctionDef) and node.name == "secret_stimmt")
        ]
        assert len(checked) == 2, [getattr(node, "name", "?") for node in checked]
        found: list[str] = []
        for scope in checked:
            for node in ast.walk(scope):
                if not isinstance(node, ast.Compare):
                    continue
                touches_key = any(
                    isinstance(part, ast.Attribute | ast.Name)
                    and any(word in ast.unparse(part).lower() for word in ("key", "secret"))
                    for part in ast.walk(node)
                )
                if touches_key and any(
                    isinstance(op, ast.Eq | ast.NotEq | ast.In | ast.NotIn) for op in node.ops
                ):
                    found.append(ast.unparse(node))
        return found

    def source(self) -> str:
        return (BAUM / "app" / "core" / "middleware.py").read_text(encoding="utf-8")

    def test_the_key_is_compared_by_compare_digest_only(self) -> None:
        source = self.source()

        assert self.equality_comparisons(source) == []
        calls = {
            ast.unparse(node.func)
            for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Call)
        }
        assert "secrets.compare_digest" in calls and "secret_stimmt" in calls

    def test_the_guard_turns_red_when_someone_writes_the_equality(self) -> None:
        source = self.source()
        needle = "key_matches = secret_stimmt(self._presented_key(scope), self._key)"
        assert source.count(needle) == 1
        broken = source.replace(needle, "key_matches = self._presented_key(scope) == self._key")

        assert self.equality_comparisons(broken) == ["self._presented_key(scope) == self._key"]


# --- The door itself: settings, key, state ----------------------------------------------


class TestTheDoorIsBoundTo127001:
    @pytest.mark.parametrize("host", FOREIGN_BIND_VALUES)
    def test_any_other_bind_value_stops_the_start(
        self, eingerichteter_pfad: pathlib.Path, host: str
    ) -> None:
        with pytest.raises(AdminDoorError, match="TIH_ADMIN_HOST"):
            create_app(admin_settings(eingerichteter_pfad, admin_host=host))

    @pytest.mark.parametrize("clash", OTHER_PORT_FIELDS)
    def test_a_port_shared_with_another_door_stops_the_start(
        self, eingerichteter_pfad: pathlib.Path, clash: str
    ) -> None:
        with pytest.raises(AdminDoorError, match="TIH_ADMIN_PORT"):
            create_app(admin_settings(eingerichteter_pfad, **{clash: 8082}))

    def test_the_abort_names_no_key(self, eingerichteter_pfad: pathlib.Path) -> None:
        with pytest.raises(AdminDoorError) as caught:
            create_app(admin_settings(eingerichteter_pfad, admin_host="0.0.0.0"))
        assert TEST_ADMIN_KEY not in str(caught.value)
        assert TEST_ADMIN_KEY[:8] not in repr(caught.value)

    def test_without_the_port_there_is_no_console_and_no_abort(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        app = create_app(
            admin_settings(eingerichteter_pfad, admin_port=None, admin_host="0.0.0.0")
        )
        assert app.state.admin_realm_state == "off"
        assert app.state.admin_generated_key is None
        app.state.datenbank.schliessen()


class TestTheKeyOfTheDoor:
    def test_production_without_a_key_stops_the_start(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        with pytest.raises(ProductionConfigError, match="admin_secret"):
            create_app(
                admin_settings(eingerichteter_pfad, environment="production", admin_secret=None)
            )

    def test_production_with_a_short_key_stops_the_start(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        from pydantic import SecretStr

        with pytest.raises(ProductionConfigError, match="shorter than 32"):
            create_app(
                admin_settings(
                    eingerichteter_pfad, environment="production", admin_secret=SecretStr("short")
                )
            )

    def test_production_without_a_console_needs_no_admin_key(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        app = create_app(
            admin_settings(
                eingerichteter_pfad, environment="production", admin_secret=None, admin_port=None
            )
        )
        app.state.datenbank.schliessen()

    async def test_a_generated_key_opens_the_door_and_the_state_says_generated(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        app = create_app(admin_settings(eingerichteter_pfad, admin_secret=None))
        generated = app.state.admin_generated_key

        assert app.state.admin_realm_state == "generated"
        assert isinstance(generated, str) and len(generated) >= 32
        async with run_lifespan(app), admin_door(app) as client:
            opened = await client.get("/admin/api/overview", headers=key_headers(generated))
            closed = await client.get("/admin/api/overview", headers=key_headers())
        assert (opened.status_code, closed.status_code) == (200, 404)

    async def test_a_configured_key_is_stored_nowhere_in_the_app_state(self, built: Any) -> None:
        assert built.state.admin_realm_state == "configured"
        assert built.state.admin_generated_key is None
        assert TEST_ADMIN_KEY not in repr(vars(built.state))

    async def test_the_readiness_answer_names_the_state_and_never_the_key(
        self, built: Any
    ) -> None:
        async with inner_door(built) as client:
            answer = await client.get("/health/ready")
        assert answer.json()["adminRealm"] == "configured"
        assert TEST_ADMIN_KEY not in answer.text

    async def test_the_readiness_answer_stays_inside(self, built: Any) -> None:
        """It stays what it is: reachable on the inner listener, never outside."""
        async with outer_door(built) as client:
            assert (await client.get("/health/ready", headers=agent_headers())).status_code == 404


def test_the_console_line_prints_a_generated_key_and_never_a_configured_one(
    eingerichteter_pfad: pathlib.Path,
) -> None:
    """The one terminal moment: a line someone clicks (`app/server.console_line`)."""
    from app.server import console_line

    settings = admin_settings(eingerichteter_pfad)

    generated = console_line(settings, "generated-key-value")
    configured = console_line(settings, None)

    assert "http://127.0.0.1:8082/admin?key=generated-key-value" in generated
    assert TEST_ADMIN_KEY not in configured and "TIH_ADMIN_SECRET" in configured


async def test_all_three_doors_of_the_fixture_answer(built: Any) -> None:
    """The fixtures of this file stand: each door answers, each with its own."""
    async with admin_door(built) as admin, inner_door(built) as inner, outer_door(built) as outer:
        assert isinstance(admin, httpx.AsyncClient)
        assert (await admin.get("/admin/api/overview", headers=key_headers())).status_code == 200
        assert (await inner.get("/health/live")).status_code == 200
        assert (await outer.get(NOWHERE)).status_code == 404
