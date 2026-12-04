"""**The workshop runs what the manual runs — and nothing unasked** (order 44).

Criterion 1, the exception set, stands in
`tests/integration/test_admin_reads_only.py`, next to the check it is an
exception from. This file holds the rest:

| Criterion | Class |
|---|---|
| 2 running is `POST` | `TestRunningIsPost`, `TestTheStartCheckOfTheExceptionSet` |
| 3 the probes run nothing | `TestTheProbesRunNothing`, `TestAnAmbiguityWinsOverTheStore` |
| 4 the verdict follows the raw answer | `TestTheVerdictFollowsTheRawAnswer` |
| 5 the tunnel probe tells the ports apart | `TestTheTunnelProbeTellsThePortsApart` |
| 6 the entry sheet computes | `TestTheEntrySheetComputes`, `TestTheTimeLadderIsShown` |
| 7 the secret stands nowhere | `TestTheAgentSecretStandsNowhere` |
| 8 every route carries its purpose | `TestPurposes` |
| §2.1 the probes are the manual's | `TestTheProbesAreTheManuals` |
| §4.5 the same counters | `TestTheSameCounters` |
| what only a browser found | `TestTheConsoleScript` |

Every probe goes **through the objects the host serves** (`workshop_clients()`):
the outer gate for the right port, the bare app for the wrong one. A proof that
drove a different shell than the host uses would be no proof.
"""

from __future__ import annotations

import copy
import json
import pathlib
import re
from collections.abc import AsyncIterator
from typing import Any

import pytest

from app.admin import workshop
from app.admin.router import (
    ENTRY_SHEET_PATH,
    PROOF_AGENT_ROUTES_PATH,
    PROOF_CLIENT_REALM_ABSENT_PATH,
    PURPOSES,
    RUNNING_ROUTES,
    SINGLE_RUN_PATH,
    TIME_LADDER_PATH,
    TUNNEL_PROBE_PATH,
    WEBHOOK_PROBE_PATH,
    WRITING_ROUTES,
    AdminRealmError,
    Purpose,
    WritingRoute,
    checked_writing_routes,
    route_methods,
)
from app.core.ids import FixedClock, SequenceIdFactory
from app.core.middleware import AGENT_SECRET_HEADER
from app.oracle.composition import get_oracle_module, install_oracle_module
from tests.admin_support import (
    BLOCKED_SUBEXERCISE,
    OPEN_SUBEXERCISE,
    SUBEXERCISE,
    TUNNEL_ADMIN_PORT,
    TUNNEL_DEAD,
    TUNNEL_PARKED,
    TUNNEL_RIGHT_PORT,
    TUNNEL_WRONG_PORT,
    add_open_and_blocked,
    admin_door,
    built_admin_app,
    database_fingerprint,
    every_log_line,
    key_headers,
    places_that_carry,
    workshop_clients,
)
from tests.baum import BAUM, python_dateien
from tests.conftest import TEST_AGENT_SECRET, agent_headers

#: The workshop routes that send a request or start a run — every one a `POST`.
EXECUTING_ROUTES = (
    PROOF_AGENT_ROUTES_PATH,
    PROOF_CLIENT_REALM_ABSENT_PATH,
    TUNNEL_PROBE_PATH,
    WEBHOOK_PROBE_PATH,
    SINGLE_RUN_PATH,
)

#: The three states a subexercise of the fixture can be in — solved, open,
#: blocked. Proof 1 is complete and free on each of them.
PROOF_SUBEXERCISES = (SUBEXERCISE, OPEN_SUBEXERCISE, BLOCKED_SUBEXERCISE)

#: The modules whose single run went with them.
GONE_SINGLE_RUN_MODULES = ("b", "c")

#: Public addresses that must **never** turn the tunnel probe green, with the
#: diagnosis the operator needs.
BAD_TUNNELS = (
    (TUNNEL_WRONG_PORT, "points_at_client_realm"),
    (TUNNEL_ADMIN_PORT, "agent_routes_do_not_answer"),
    (TUNNEL_PARKED, "no_host_behind_the_address"),
    (TUNNEL_DEAD, "unreachable"),
)

#: Addresses the workshop refuses before anything is sent, with the reason.
REFUSED_ADDRESSES = (
    ("http://example.org", "public_address_not_https"),
    ("ftp://example.org", "public_address_not_https"),
    ("https://user:pw@example.org", "public_address_with_credentials"),
    ("https://example.org/get-solution", "public_address_with_path"),
    ("https://example.org?x=1", "public_address_with_path"),
    ("https://", "public_address_without_host"),
)

#: What a forger can do to one shown exchange — and the verdict must follow.
FORGERIES = ("status", "echo", "state")

MANUAL = BAUM / "docs" / "betrieb.md"


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    # Five since modules B and C were removed: `start-solve` and
    # `start-reconsult` went with them.
    assert len(EXECUTING_ROUTES) == 5
    assert len(PROOF_SUBEXERCISES) == 3
    assert len(GONE_SINGLE_RUN_MODULES) == 2
    assert len(BAD_TUNNELS) == 4
    assert len(REFUSED_ADDRESSES) == 6
    assert len(FORGERIES) == 3
    # Order 45 split the exception set by kind. This file is about the routes that
    # *run* something; the ones that *set* something have a file of their own
    # (`test_admin_setting.py`).
    assert len(RUNNING_ROUTES) == 1
    # Ten since order 54: the four routes of the client flow joined §4.4. Nine
    # since modules B and C were removed: `prepare` went with module B.
    assert len(workshop.CLIENT_REALM_PROBE_PATHS) == 9


@pytest.fixture
async def built(
    eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
) -> AsyncIterator[Any]:
    async with built_admin_app(eingerichteter_pfad, clock, id_factory) as app:
        add_open_and_blocked(app)
        app.state.sent = []
        app.state.admin_workshop_client_factory = workshop_clients(app, app.state.sent)
        yield app


async def post(app: Any, path: str, body: dict[str, Any], *, expect: int = 200) -> Any:
    async with admin_door(app) as client:
        answer = await client.post(path, headers=key_headers(), json=body)
    assert answer.status_code == expect, (path, answer.status_code, answer.text[:300])
    return answer.json()


async def get(app: Any, path: str) -> Any:
    async with admin_door(app) as client:
        answer = await client.get(path, headers=key_headers())
    assert answer.status_code == 200, (path, answer.status_code, answer.text[:300])
    return answer.json()


def run_count(app: Any) -> int:
    return int(app.state.datenbank.eine_zeile("SELECT COUNT(*) AS n FROM runs")["n"])


def provider_calls(app: Any) -> int:
    return len(get_oracle_module(app).provider.calls)


def reason_of(body: Any) -> str:
    return str(body["error"]["details"]["reason"])


# --- Criterion 2: running is POST ------------------------------------------------------


async def assert_no_get_runs_anything(app: Any) -> int:
    """`GET` on every executing route, with the key and with what a body would
    carry as query parameters. Nothing may run, nothing may be sent, nothing may
    change. Returns the number of routes driven.
    """
    query = {
        "subexerciseId": OPEN_SUBEXERCISE,
        "confirmation": OPEN_SUBEXERCISE,
        "module": "a",
        "publicAddress": TUNNEL_RIGHT_PORT,
    }
    before, _ = database_fingerprint(app.state.datenbank)
    calls, sent = provider_calls(app), len(app.state.sent)
    async with admin_door(app) as client:
        for path in EXECUTING_ROUTES:
            answer = await client.get(path, params=query, headers=key_headers())
            assert answer.status_code == 405, (
                f"GET {path} answered {answer.status_code}. Running is never a GET: a "
                f"prefetcher or a history entry must not start a run."
            )
    after, _ = database_fingerprint(app.state.datenbank)
    assert before == after, "a GET changed the database"
    assert provider_calls(app) == calls, "a GET reached the provider"
    assert len(app.state.sent) == sent, "a GET sent a request outward"
    return len(EXECUTING_ROUTES)


class TestRunningIsPost:
    def test_every_executing_route_answers_to_post_and_to_nothing_else(self) -> None:
        methods = route_methods()

        assert set(RUNNING_ROUTES) <= set(EXECUTING_ROUTES)
        # And everything that writes — the setting routes of order 45 too — is a
        # POST and nothing else: a prefetcher must not set a configuration row either.
        assert len(WRITING_ROUTES) >= 9
        for path in WRITING_ROUTES:
            assert methods[path] == {"POST"}, path
        for path in EXECUTING_ROUTES:
            assert methods[path] == {"POST"}, path

    async def test_a_get_runs_nothing(self, built: Any) -> None:
        assert await assert_no_get_runs_anything(built) == len(EXECUTING_ROUTES)

    async def test_gegenprobe_a_writing_route_reachable_by_get_turns_it_red(
        self, built: Any
    ) -> None:
        """The counter-probe of criterion 2, standing in the suite: the single
        run made reachable by `GET` — the check above must not stay green.
        """

        async def single_run_by_get() -> dict[str, Any]:
            return await workshop.single_run(
                workshop.Workshop(app=built, request_id="req-planted-get"), "a"
            )

        single_run_by_get.__module__ = "app.admin.router"
        built.add_api_route(SINGLE_RUN_PATH, single_run_by_get, methods=["GET"])

        with pytest.raises(AssertionError, match=r"single-run answered 200.*never a GET"):
            await assert_no_get_runs_anything(built)


class TestTheStartCheckOfTheExceptionSet:
    def test_todays_set_passes(self) -> None:
        assert set(checked_writing_routes()) == set(WRITING_ROUTES)

    def test_a_writing_route_that_also_answers_to_get_stops_the_start(self) -> None:
        methods = {**route_methods(), SINGLE_RUN_PATH: frozenset({"GET", "POST"})}

        with pytest.raises(AdminRealmError, match=r"single-run.*Running is never a\s+GET"):
            checked_writing_routes(methods)

    def test_an_entry_without_a_route_and_one_without_a_reason_stop_it_too(self) -> None:
        ghost = {**WRITING_ROUTES, "/admin/api/gone": WRITING_ROUTES[SINGLE_RUN_PATH]}
        with pytest.raises(AdminRealmError, match=r"does not have.*'/admin/api/gone'"):
            checked_writing_routes(writing=ghost)

        silent = {**WRITING_ROUTES, SINGLE_RUN_PATH: WritingRoute("  ", frozenset({"runs"}))}
        with pytest.raises(AdminRealmError, match=r"without a reason"):
            checked_writing_routes(writing=silent)

        nowhere = {**WRITING_ROUTES, SINGLE_RUN_PATH: WritingRoute("a reason", frozenset())}
        with pytest.raises(AdminRealmError, match=r"without a reason or without tables"):
            checked_writing_routes(writing=nowhere)


# --- Criterion 3: the probes run nothing ----------------------------------------------------


class TestTheProbesRunNothing:
    """Until modules B and C were removed this was criterion 3, "the paid way is
    locked": a probe that would have started a solve or a reconsult was not
    sent, and two confirmed routes started them. Those routes went with the
    modules; `get-solution` only reads the store. Every probe is sent now, on
    every subexercise, and none of them runs or writes anything.
    """

    async def test_a_solved_one_is_one_click_and_costs_nothing(self, built: Any) -> None:
        runs, calls = run_count(built), provider_calls(built)
        answer = await post(built, WEBHOOK_PROBE_PATH, {"subexerciseId": SUBEXERCISE})

        assert answer["verdict"]["state"] == "green"
        assert run_count(built) == runs and provider_calls(built) == calls

    async def test_an_open_one_is_sent_answers_pending_and_runs_nothing(
        self, built: Any
    ) -> None:
        """The case that once had to be locked: a subexercise without a
        solution. The probe is sent, the host answers `pending` with the time to
        wait, and nothing runs, nothing is written.
        """
        before, _ = database_fingerprint(built.state.datenbank)
        runs, calls = run_count(built), provider_calls(built)
        answer = await post(built, WEBHOOK_PROBE_PATH, {"subexerciseId": OPEN_SUBEXERCISE})
        exchange = answer["exchanges"][0]
        after, _ = database_fingerprint(built.state.datenbank)

        assert exchange["state"] == "sent"
        body = json.loads(exchange["response"]["body"])
        assert body["status"] == "pending" and body["retryAfterSeconds"] > 0
        assert answer["verdict"]["state"] == "green"
        assert run_count(built) == runs and provider_calls(built) == calls
        assert before == after
        assert [entry[1] for entry in built.state.sent] == [
            f"/get-solution/{OPEN_SUBEXERCISE}"
        ]

    @pytest.mark.parametrize("subexercise", PROOF_SUBEXERCISES)
    async def test_proof_1_is_complete_and_free_on_every_subexercise(
        self, built: Any, subexercise: str
    ) -> None:
        """Solved, open, blocked: the three agent routes and the wrong secret
        are all sent, and nothing runs or is written — `save-solution` is
        refused at its contract.
        """
        before, _ = database_fingerprint(built.state.datenbank)
        runs = run_count(built)
        answer = await post(built, PROOF_AGENT_ROUTES_PATH, {"subexerciseId": subexercise})
        after, _ = database_fingerprint(built.state.datenbank)

        assert {exchange["label"]: exchange["state"] for exchange in answer["exchanges"]} == {
            "get_solution": "sent",
            "symbol_classes": "sent",
            "save_solution": "sent",
            "wrong_secret": "sent",
        }
        assert answer["verdict"]["state"] == "green"
        assert run_count(built) == runs and before == after

    async def test_an_unknown_subexercise_is_a_404_with_a_reason(self, built: Any) -> None:
        for path in (WEBHOOK_PROBE_PATH, PROOF_AGENT_ROUTES_PATH):
            answer = await post(built, path, {"subexerciseId": "sub_nobody"}, expect=404)
            assert reason_of(answer) == "no_subexercise"
        assert built.state.sent == []


class TestAnAmbiguityWinsOverTheStore:
    async def test_an_ambiguity_wins_over_a_stored_solution(self, built: Any) -> None:
        """**The one case that tells the two orders apart** — blocked *and* solved.

        An ambiguity says the sheet is not reliably legible, and that holds for
        a version stored before it too. Found while writing the report to order
        44: with the two checks swapped, the whole suite stayed green — no test
        had a subexercise in both states.
        """
        from tests.admin_support import inner_door
        from tests.oracle import builders

        both = "sub_blocked_and_solved"
        builders.lege_teilaufgabe_an(
            built.state.datenbank,
            teilaufgabe_id=both,
            aufgabe_id="ex_both",
            ambiguity="The exponent is not legible.",
        )
        builders.lege_loesung_an(
            built.state.datenbank, teilaufgabe_id=both, loesung_id="sol_both"
        )

        runs, calls = run_count(built), provider_calls(built)
        async with inner_door(built) as client:
            solution = await client.get(f"/get-solution/{both}", headers=agent_headers())

        assert solution.json()["status"] == "blocked"
        assert "solutionMd" not in solution.json()  # the stored one is NOT handed out
        assert run_count(built) == runs and provider_calls(built) == calls


# --- Criterion 4: the verdict follows the raw answer ------------------------------------


async def every_probe(app: Any) -> dict[str, Any]:
    """One answer of every probe that judges exchanges — all green here."""
    return {
        "client_realm_absent": await post(app, PROOF_CLIENT_REALM_ABSENT_PATH, {}),
        "agent_routes": await post(
            app, PROOF_AGENT_ROUTES_PATH, {"subexerciseId": BLOCKED_SUBEXERCISE}
        ),
        "webhook": await post(app, WEBHOOK_PROBE_PATH, {"subexerciseId": SUBEXERCISE}),
        "webhook_open": await post(app, WEBHOOK_PROBE_PATH, {"subexerciseId": OPEN_SUBEXERCISE}),
    }


def forge(exchange: dict[str, Any], how: str) -> None:
    if how == "status":
        exchange["response"]["status"] = 200 if exchange["response"]["status"] != 200 else 404
    elif how == "echo":
        exchange["response"]["headers"]["x-request-id"] = "req-somebody-else"
    else:
        exchange["state"] = "skipped"


class TestTheVerdictFollowsTheRawAnswer:
    async def test_the_verdict_is_recomputable_from_what_is_shown(self, built: Any) -> None:
        """Through JSON and back: `judge()` sees exactly what the page shows."""
        probes = await every_probe(built)
        assert len(probes) >= 4
        for name, answer in probes.items():
            shown = json.loads(json.dumps(answer["exchanges"]))
            assert workshop.judge(shown) == answer["verdict"], name
            assert answer["verdict"]["state"] == "green", (name, answer["verdict"])

    @pytest.mark.parametrize("how", FORGERIES)
    async def test_forging_any_single_exchange_moves_the_verdict(
        self, built: Any, how: str
    ) -> None:
        """**Every** exchange of every probe, one at a time: no exchange is
        decoration, and no verdict is green independently of what stands next
        to it.
        """
        forged = 0
        for name, answer in (await every_probe(built)).items():
            for index in range(len(answer["exchanges"])):
                shown = copy.deepcopy(answer["exchanges"])
                forge(shown[index], how)
                verdict = workshop.judge(shown)
                assert verdict["state"] != "green", (name, shown[index]["label"], how)
                assert verdict != answer["verdict"]
                forged += 1
        # 8 + 3 + 1 + 1 exchanges of the four probes.
        assert forged >= 13

    async def test_a_forged_body_moves_it_too(self, built: Any) -> None:
        answer = await post(built, WEBHOOK_PROBE_PATH, {"subexerciseId": SUBEXERCISE})
        shown = copy.deepcopy(answer["exchanges"])
        shown[0]["response"]["body"] = shown[0]["response"]["body"].replace('"ready"', '"rdy"')

        verdict = workshop.judge(shown)
        assert verdict["state"] == "red"
        assert {"exchange": "get_solution", "code": "unexpected_answer_state"} in verdict[
            "findings"
        ]

    async def test_a_rejection_that_differs_from_the_unknown_path_is_found(
        self, built: Any
    ) -> None:
        answer = await post(built, PROOF_CLIENT_REALM_ABSENT_PATH, {})
        shown = copy.deepcopy(answer["exchanges"])
        shown[1]["response"]["body"] = shown[1]["response"]["body"].replace(
            "existiert nicht", "existiert nicht: /api/exercises"
        )

        codes = {finding["code"] for finding in workshop.judge(shown)["findings"]}
        assert {"differs_from_unknown_path", "rejection_leaks"} <= codes

    def test_no_exchanges_is_red_and_never_green(self) -> None:
        assert workshop.judge([])["state"] == "red"
        assert workshop.judge_stages([])["state"] == "red"

    async def test_the_single_run_shows_its_raw_answer_and_the_verdict_follows(
        self, built: Any
    ) -> None:
        answer = await post(built, SINGLE_RUN_PATH, {"module": "a"})

        assert answer["verdict"]["state"] == "green"
        assert answer["rawResponse"] and answer["parsed"]["exercise"]["subexercises"]
        assert workshop.judge_single_run(json.loads(json.dumps(answer))) == answer["verdict"]
        assert workshop.judge_single_run({**answer, "error": "HostError: x"})["state"] == "red"
        assert workshop.judge_single_run({**answer, "parsed": None})["state"] == "red"

    @pytest.mark.parametrize("module", GONE_SINGLE_RUN_MODULES)
    async def test_a_module_that_is_gone_is_refused_and_runs_nothing(
        self, built: Any, module: str
    ) -> None:
        """Modules B and C had a single run here until they were removed; the body
        of the route accepts module A alone, and a refused body writes no row."""
        before = built.state.datenbank.eine_zeile("SELECT COUNT(*) AS n FROM runs")

        answer = await post(built, SINGLE_RUN_PATH, {"module": module}, expect=422)

        after = built.state.datenbank.eine_zeile("SELECT COUNT(*) AS n FROM runs")
        assert answer["error"]["code"] == "validation_failed"
        assert before is not None and after is not None and after["n"] == before["n"]

    def test_the_modules_of_the_single_run_are_module_a(self) -> None:
        """The workshop's set and the command line's are the same one module."""
        from tools.oracle_dev.einzellauf import MODULE, MODULNAMEN, STANDARDANTWORT

        assert workshop.SINGLE_RUN_MODULES == ("a",)
        assert MODULE == workshop.SINGLE_RUN_MODULES
        assert set(MODULNAMEN) == set(MODULE)
        assert set(STANDARDANTWORT) == set(MODULE)


# --- Criterion 5: the tunnel probe tells the ports apart -----------------------------------


class TestTheTunnelProbeTellsThePortsApart:
    async def test_the_right_port_is_green_only_with_the_positive_proof(
        self, built: Any
    ) -> None:
        complete = await post(
            built,
            TUNNEL_PROBE_PATH,
            {"publicAddress": TUNNEL_RIGHT_PORT, "subexerciseId": BLOCKED_SUBEXERCISE},
        )
        assert [stage["verdict"]["state"] for stage in complete["stages"]] == ["green"] * 3
        assert complete["verdict"] == {"state": "green", "firstRed": None, "diagnosis": None}

        without = await post(built, TUNNEL_PROBE_PATH, {"publicAddress": TUNNEL_RIGHT_PORT})
        assert without["verdict"]["state"] == "incomplete"

        # On the solved subexercise as well: nothing is locked since the paid
        # ways went with modules B and C, so no stage stays unchecked.
        solved = await post(
            built,
            TUNNEL_PROBE_PATH,
            {"publicAddress": TUNNEL_RIGHT_PORT, "subexerciseId": SUBEXERCISE},
        )
        assert solved["verdict"]["state"] == "green"

    async def test_the_wrong_port_is_red_and_says_so(self, built: Any) -> None:
        """**The worst possible error of this order would be green here.**
        `docs/betrieb.md` §6 point 5: "Hier abbrechen, den Tunnel umstellen, von
        vorn."
        """
        answer = await post(
            built,
            TUNNEL_PROBE_PATH,
            {"publicAddress": TUNNEL_WRONG_PORT, "subexerciseId": BLOCKED_SUBEXERCISE},
        )

        assert answer["verdict"] == {
            "state": "red",
            "firstRed": "outside_learns_nothing",
            "diagnosis": "points_at_client_realm",
        }
        first = answer["stages"][0]
        upload = next(item for item in first["exchanges"] if item["label"] == "upload")
        assert upload["response"]["status"] != 404
        # The first red stage ends the list: nothing after it was sent …
        later = [item for stage in answer["stages"][1:] for item in stage["exchanges"]]
        assert len(later) >= 8
        assert {item["state"] for item in later} == {"skipped"}
        # … and the secret did not travel to an address that failed the guard.
        assert len(built.state.sent) >= 3
        assert not [entry for entry in built.state.sent if entry[2]]

    async def test_the_manuals_own_negative_proof_sees_the_wrong_port_as_well(
        self, built: Any
    ) -> None:
        answer = await post(
            built,
            PROOF_CLIENT_REALM_ABSENT_PATH,
            {"target": "public", "publicAddress": TUNNEL_WRONG_PORT},
        )

        assert answer["verdict"]["state"] == "red"
        assert answer["verdict"]["diagnosis"] == "points_at_client_realm"

    @pytest.mark.parametrize(("address", "diagnosis"), BAD_TUNNELS)
    async def test_no_bad_address_is_ever_green(
        self, built: Any, address: str, diagnosis: str
    ) -> None:
        answer = await post(
            built,
            TUNNEL_PROBE_PATH,
            {"publicAddress": address, "subexerciseId": BLOCKED_SUBEXERCISE},
        )

        assert answer["verdict"]["state"] == "red"
        assert answer["verdict"]["diagnosis"] == diagnosis

    async def test_the_verdict_over_the_stages_is_derived_from_the_stages_shown(
        self, built: Any
    ) -> None:
        answer = await post(
            built,
            TUNNEL_PROBE_PATH,
            {"publicAddress": TUNNEL_RIGHT_PORT, "subexerciseId": BLOCKED_SUBEXERCISE},
        )
        shown = json.loads(json.dumps(answer["stages"]))
        assert workshop.judge_stages(shown) == answer["verdict"]

        forge(shown[1]["exchanges"][2], "status")
        shown[1]["verdict"] = workshop.judge(shown[1]["exchanges"])
        assert workshop.judge_stages(shown)["state"] == "red"

    @pytest.mark.parametrize(("address", "reason"), REFUSED_ADDRESSES)
    async def test_an_address_the_secret_must_not_travel_to_is_refused(
        self, built: Any, address: str, reason: str
    ) -> None:
        answer = await post(built, TUNNEL_PROBE_PATH, {"publicAddress": address}, expect=422)

        assert reason_of(answer) == reason
        assert address not in json.dumps(answer)
        assert built.state.sent == []

    def test_loopback_may_be_http(self) -> None:
        assert workshop.public_target("http://127.0.0.1:8081").base_url == "http://127.0.0.1:8081"
        assert workshop.public_target(" https://Tunnel.Example.org/ ").base_url == (
            "https://tunnel.example.org"
        )

    async def test_without_an_outer_listener_the_listener_probes_refuse(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        async with built_admin_app(
            eingerichteter_pfad, clock, id_factory, public_port=None
        ) as app:
            answer = await post(app, PROOF_CLIENT_REALM_ABSENT_PATH, {}, expect=422)
        assert reason_of(answer) == "no_outer_listener"


# --- Criterion 6: the entry sheet computes ------------------------------------------------


def set_row(app: Any, key: str, value: str) -> None:
    app.state.datenbank.ausfuehren("UPDATE config SET value = ? WHERE key = ?", (value, key))


class TestTheEntrySheetComputes:
    async def test_it_is_the_table_of_the_manual_with_this_hosts_values(self, built: Any) -> None:
        sheet = await get(built, ENTRY_SHEET_PATH)
        tools = {tool["name"]: tool for tool in sheet["tools"]}

        # The three agent routes there are since modules B and C were removed.
        assert {name: (tool["method"], tool["path"]) for name, tool in tools.items()} == {
            "get_solution": ("GET", "/get-solution/{subexerciseId}"),
            "save_solution": ("POST", "/save-solution"),
            "get_symbol_classes": ("GET", "/symbol-classes"),
        }
        assert {(field["name"], field["required"]) for field in tools["save_solution"][
            "parameters"
        ]} == {
            ("subexerciseId", True),
            ("solutionMd", True),
            ("subConversationId", True),
            ("symbolClasses", False),
        }
        # No number for the tool's timeout: it was derived from the host's wait
        # on `get-solution`, and the host waits no more. Held as an equality over
        # the key names of the sheet, of every tool and of every parameter, so a
        # timeout under any name and at any level of the sheet turns this red —
        # the two objects `secretHeader` and `agent` included.
        assert set(sheet) == {"manual", "tools", "secretHeader", "agent"}
        assert set(sheet["secretHeader"]) == {
            "name", "source", "configured", "fingerprint", "fingerprintCommand"
        }
        assert set(sheet["agent"]) == {"row", "set", "agentId", "finding"}
        for tool in tools.values():
            assert set(tool) == {"name", "method", "path", "parameters"}, tool["name"]
            for field in tool["parameters"]:
                assert set(field) == {"name", "in", "required"}, (tool["name"], field)
        assert "responseTimeoutSecs" not in sheet
        manual = MANUAL.read_text(encoding="utf-8")
        for tool in tools.values():
            assert f"`{tool['name']}`" in manual and tool["path"] in manual
        assert sheet["secretHeader"]["name"].lower() == AGENT_SECRET_HEADER
        assert sheet["secretHeader"]["name"] in manual

    async def test_it_shows_where_the_secret_comes_from_and_its_fingerprint_only(
        self, built: Any
    ) -> None:
        import hashlib

        sheet = await get(built, ENTRY_SHEET_PATH)
        header = sheet["secretHeader"]

        assert header["source"] == "TIH_AGENT_SECRET" and header["configured"] is True
        assert header["fingerprint"] == hashlib.sha256(TEST_AGENT_SECRET.encode()).hexdigest()[:12]
        assert places_that_carry(TEST_AGENT_SECRET, [json.dumps(sheet)]) == []

    async def test_a_generated_secret_is_flagged(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        from app.main import create_app
        from tests.admin_support import admin_settings
        from tests.conftest import run_lifespan

        del clock, id_factory
        app = create_app(admin_settings(eingerichteter_pfad, agent_secret=None))
        async with run_lifespan(app):
            header = (await get(app, ENTRY_SHEET_PATH))["secretHeader"]

        assert header["source"] == "generated" and header["configured"] is False


class TestTheTimeLadderIsShown:
    async def test_the_numbers_are_those_the_process_was_started_with(self, built: Any) -> None:
        ladder = await get(built, TIME_LADDER_PATH)
        staffel = built.state.zeitstaffel
        seconds = {layer["key"]: layer["seconds"] for layer in ladder["layers"]}

        assert ladder["checkedAt"] == "start"
        # Module A's chain — the wait of rule Z, the long poll and the tool
        # window left the ladder with modules B and C.
        assert list(seconds) == ["provider_run", "provider_budget", "route_limit"]
        assert seconds["route_limit"] == staffel.routengrenze_sekunden
        assert seconds["provider_budget"] == (
            staffel.provider_versuche * staffel.provider_lauf_sekunden
        )
        assert list(seconds.values()) == sorted(seconds.values())

    async def test_a_changed_row_is_shown_as_waiting_for_a_restart(self, built: Any) -> None:
        set_row(built, "request_timeout_seconds", "99")
        rows = {row["key"]: row for row in (await get(built, TIME_LADDER_PATH))["rows"]}

        assert rows["request_timeout_seconds"]["now"] == 99
        assert rows["request_timeout_seconds"]["restartPending"] is True
        assert rows["max_provider_attempts"]["restartPending"] is False
        assert "solution_wait_seconds" not in rows

    def test_the_console_does_not_check_the_order_a_second_time(self) -> None:
        """Order 44 §5f, §7: shown, not checked. Held as a property of the
        source: the files that **show** the ladder import neither the checking
        reader nor the ladder class and never ask it for its violations.

        **Since order 45 one file of the package does import the reader, and it
        is named here.** Order 45 §3: whoever sets one of the ladder's numbers
        must learn *before* the write whether the ladder still holds. That is not
        a second check — two checks of one thing drift apart, which is what this
        test is against —, it is **the start's own check, asked earlier**:
        `app/admin/setting.py` hands the candidate table to
        `zeitstaffel_aus_konfiguration()` and takes its words. It compares no two
        numbers itself, and this test holds that too: no file of `app/admin/`
        builds a `Zeitstaffel` or reads one of its order properties to compare.
        """
        import ast

        # Collected where every file set of this tree is collected — with the
        # lower bound of `tests/baum.py`, and one of its own for the package.
        files = [datei for datei in python_dateien("app") if datei.parent.name == "admin"]
        assert len(files) >= 7
        imported: dict[str, set[str]] = {}
        for file in files:
            for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom) and node.module == "app.oracle.zeitschichten":
                    imported.setdefault(file.name, set()).update(alias.name for alias in node.names)
        # `views.py` read the tool window for the sheet's number until the host
        # stopped waiting on `get-solution`; the sheet names no number since.
        assert imported == {
            # The gate in front of a configuration write (order 45 §3): the
            # reader the host starts with, and the error it raises. Not the class.
            "setting.py": {"zeitstaffel_aus_konfiguration", "ZeitstaffelError"},
        }
        for name in ("workshop.py", "router.py"):
            assert "verstoesse" not in (BAUM / "app" / "admin" / name).read_text(encoding="utf-8")
        # Nobody in the package rebuilds the order: no `Zeitstaffel(` is constructed,
        # and the one file that asks the check only ever *calls* it.
        for file in files:
            source = file.read_text(encoding="utf-8")
            assert "Zeitstaffel(" not in source, file.name
        setting_source = (BAUM / "app" / "admin" / "setting.py").read_text(encoding="utf-8")
        assert setting_source.count("zeitstaffel_aus_konfiguration(") == 1


# --- Criterion 7: the secret stands nowhere ---------------------------------------------


async def drive_everything(app: Any) -> list[str]:
    """Every new way, the refused ones included. Returns every body that came back."""
    requests: list[tuple[str, dict[str, Any]]] = [
        (PROOF_CLIENT_REALM_ABSENT_PATH, {}),
        (PROOF_CLIENT_REALM_ABSENT_PATH, {"target": "public", "publicAddress": TUNNEL_WRONG_PORT}),
        (PROOF_AGENT_ROUTES_PATH, {"subexerciseId": SUBEXERCISE}),
        (PROOF_AGENT_ROUTES_PATH, {"subexerciseId": BLOCKED_SUBEXERCISE}),
        (PROOF_AGENT_ROUTES_PATH, {"subexerciseId": "sub_nobody"}),
        (WEBHOOK_PROBE_PATH, {"subexerciseId": SUBEXERCISE}),
        (WEBHOOK_PROBE_PATH, {"subexerciseId": OPEN_SUBEXERCISE}),
        (PROOF_AGENT_ROUTES_PATH, {"subexerciseId": OPEN_SUBEXERCISE}),
        (SINGLE_RUN_PATH, {"module": "a"}),
        # A module that is gone, and the secret typed where a module goes: a
        # validation error quotes no input.
        (SINGLE_RUN_PATH, {"module": "b"}),
        (SINGLE_RUN_PATH, {"module": TEST_AGENT_SECRET}),
        (TUNNEL_PROBE_PATH, {"publicAddress": TUNNEL_RIGHT_PORT, "subexerciseId": SUBEXERCISE}),
        (TUNNEL_PROBE_PATH, {"publicAddress": f"https://{TEST_AGENT_SECRET}@example.org"}),
        *(
            (TUNNEL_PROBE_PATH, {"publicAddress": address, "subexerciseId": BLOCKED_SUBEXERCISE})
            for address in (TUNNEL_RIGHT_PORT, *(bad for bad, _ in BAD_TUNNELS))
        ),
    ]
    bodies: list[str] = []
    async with admin_door(app) as client:
        for path in (ENTRY_SHEET_PATH, TIME_LADDER_PATH):
            bodies.append((await client.get(path, headers=key_headers())).text)
        for path, body in requests:
            bodies.append((await client.post(path, headers=key_headers(), json=body)).text)
    return bodies


class TestTheAgentSecretStandsNowhere:
    async def test_no_log_line_and_no_body_carries_it(self, built: Any) -> None:
        with every_log_line() as lines:
            bodies = await drive_everything(built)

        # The proof is about something: the secret really travelled …
        assert len([entry for entry in built.state.sent if entry[2]]) >= 20
        # … and what came back and what was logged is a lot of text.
        assert len(bodies) >= 20 and sum(len(body) for body in bodies) >= 20_000
        assert len(lines) >= 300
        # The secret typed into the module field comes back in no body: a
        # validation error quotes no input.
        assert places_that_carry(TEST_AGENT_SECRET, bodies) == []
        assert places_that_carry(TEST_AGENT_SECRET, lines) == []

    async def test_the_shown_request_names_the_header_and_redacts_the_value(
        self, built: Any
    ) -> None:
        answer = await post(built, WEBHOOK_PROBE_PATH, {"subexerciseId": SUBEXERCISE})
        shown = answer["exchanges"][0]["request"]["headers"][AGENT_SECRET_HEADER]

        assert shown.startswith("<TIH_AGENT_SECRET · sha256:") and len(shown) < 45

    def test_the_credential_gives_the_value_to_nobody_who_looks(self) -> None:
        credential = workshop.AgentCredential(TEST_AGENT_SECRET, configured=True)
        looks = [repr(credential), str(credential), credential.redacted(), credential.source]

        assert places_that_carry(TEST_AGENT_SECRET, looks) == []
        assert not hasattr(credential, "__dict__")
        assert [name for name in dir(credential) if name in {"value", "secret", "_value"}] == []
        assert credential.headers() == {AGENT_SECRET_HEADER: TEST_AGENT_SECRET}

    async def test_gegenprobe_a_credential_that_shows_itself_is_found(
        self, built: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The search can turn red — full value and a shortened one."""
        monkeypatch.setattr(
            workshop.AgentCredential, "redacted", lambda self: f"<{TEST_AGENT_SECRET[:10]}…>"
        )
        answer = await post(built, WEBHOOK_PROBE_PATH, {"subexerciseId": SUBEXERCISE})

        assert len(places_that_carry(TEST_AGENT_SECRET, [json.dumps(answer)])) == 1


# --- Criterion 8 and §2.1 -------------------------------------------------------------


class TestPurposes:
    def test_the_sheet_is_betrieb_and_the_probes_are_werkstatt(self) -> None:
        assert PURPOSES[ENTRY_SHEET_PATH] is Purpose.OPERATIONS
        assert PURPOSES[TIME_LADDER_PATH] is Purpose.OPERATIONS
        # `ABNAHME-44` §8.2, carried out with order 46 §9: the tunnel probe is
        # `provisorisch` — it exists only because there is no hosting and falls
        # away with stage W. Every other executing route stays `werkstatt`.
        assert PURPOSES[TUNNEL_PROBE_PATH] is Purpose.PROVISIONAL
        assert len(EXECUTING_ROUTES) >= 5
        for path in EXECUTING_ROUTES:
            if path != TUNNEL_PROBE_PATH:
                assert PURPOSES[path] is Purpose.WORKSHOP, path


class TestTheProbesAreTheManuals:
    def test_the_probe_paths_are_the_loop_of_section_4_4(self) -> None:
        """Six until order 54, ten since — the name says neither, the tuple says it."""
        manual = MANUAL.read_text(encoding="utf-8")
        loop = re.search(r"^for PFAD in (.+); do$", manual, flags=re.MULTILINE)

        assert loop is not None
        assert tuple(re.findall(r'"([^"]+)"', loop.group(1))) == workshop.CLIENT_REALM_PROBE_PATHS

    def test_the_empty_save_the_wrong_secret_and_the_knocks_are_the_manuals(self) -> None:
        manual = MANUAL.read_text(encoding="utf-8")

        assert workshop.MANUAL_EMPTY_SAVE_BODY == {}
        assert "  -d '{}' \\\n  \"$OEFFENTLICH/save-solution\"" in manual
        assert f'"X-Oracle-Agent-Secret: {workshop.MANUAL_WRONG_SECRET}"' in manual
        assert '"$OEFFENTLICH/get-solution/x"' in manual
        assert '"$OEFFENTLICH/es-gibt-mich-nicht"' in manual
        assert '-X POST "$OEFFENTLICH/api/exercises"' in manual
        assert workshop.SECRET_HEADER_AS_WRITTEN.lower() == AGENT_SECRET_HEADER

    async def test_the_negative_proof_sends_exactly_those_with_the_secret(
        self, built: Any
    ) -> None:
        await post(built, PROOF_CLIENT_REALM_ABSENT_PATH, {})
        outward = [(path, carried) for base, path, carried in built.state.sent if ":8081" in base]

        assert outward == [
            ("/es-gibt-mich-nicht", True),
            *((path, True) for path in workshop.CLIENT_REALM_PROBE_PATHS),
        ]
        # The counter-probe from the inside carries no secret.
        assert [entry for entry in built.state.sent if ":8080" in entry[0]] == [
            (entry[0], "/health/ready", False) for entry in built.state.sent if ":8080" in entry[0]
        ]

    async def test_the_single_run_is_the_command_of_the_manual_and_always_replay(
        self, built: Any
    ) -> None:
        manual = MANUAL.read_text(encoding="utf-8")
        answer = await post(built, SINGLE_RUN_PATH, {"module": "a"})

        assert " ".join(answer["command"].split()) in " ".join(manual.replace("\\\n", " ").split())
        assert answer["runBranch"] == "replay" and answer["costsMoney"] is False
        assert "replay (offline, keine Kosten" in "\n".join(answer["lines"])

    async def test_the_single_run_leaves_the_hosts_transcript_writer_alone(
        self, built: Any
    ) -> None:
        """Why it is not `main()`: that clears the process-wide register, and the
        host would silently stop writing `runs` rows.
        """
        from app.storage.transkript import REGISTER

        writer = REGISTER.aktiv()
        assert writer is not None
        runs = run_count(built)
        await post(built, SINGLE_RUN_PATH, {"module": "a"})

        assert REGISTER.aktiv() is writer
        assert run_count(built) == runs + 1


# --- The console script: what driving it in a browser found ---------------------------------


class TestTheConsoleScript:
    """Properties of the three static files that no route test sees.

    The first one was found by **driving the console in a real browser**
    (report to order 44): the bars of the time ladder carried their width in a
    `style` attribute, the policy of the document (`style-src` with a nonce, no
    `unsafe-inline`) refused all seven, and every route test was green.
    """

    SCRIPT = BAUM / "app" / "admin" / "static" / "console.js"
    DOCUMENT = BAUM / "app" / "admin" / "static" / "console.html"

    def test_nothing_sets_a_style_attribute(self) -> None:
        script = self.SCRIPT.read_text(encoding="utf-8")
        document = self.DOCUMENT.read_text(encoding="utf-8")

        assert len(script) > 20_000 and len(document) > 500
        assert "style=" not in document
        # `el(tag, { style: … })` becomes `setAttribute("style", …)` — refused.
        # The CSSOM (`node.style.width = …`) is what the policy allows.
        assert re.findall(r"""\bstyle\s*:""", script) == []
        assert re.findall(r"""setAttribute\(\s*["']style""", script) == []
        assert "node.style.width" in script

    def test_the_script_knows_exactly_the_workshop_routes_of_the_router(self) -> None:
        script = self.SCRIPT.read_text(encoding="utf-8")
        in_script = set(re.findall(r'"(/admin/api/workshop/[^"]+)"', script))

        assert in_script == {ENTRY_SHEET_PATH, TIME_LADDER_PATH, *EXECUTING_ROUTES}

    def test_everything_that_runs_is_sent_as_a_post(self) -> None:
        """The `GET` helper of the script is never pointed at an executing route."""
        script = self.SCRIPT.read_text(encoding="utf-8")
        executing = r'^    (\w+): "/admin/api/workshop/(?!entry-sheet|time-ladder)'
        names = re.findall(executing, script, re.MULTILINE)

        assert len(names) == len(EXECUTING_ROUTES)
        for name in names:
            assert not re.search(rf"\bapi\(API\.{name}\b", script), name
        assert script.count('method: "POST"') == 1

# --- §4.5: the same counters as real traffic --------------------------------------------


class TestTheSameCounters:
    async def test_a_reached_cap_is_said_in_the_words_of_the_log(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        import app.oracle.composition as composition
        from app.oracle.cost_guard import NUTZER_REASON
        from tests.oracle import builders
        from tests.oracle.conftest import make_module

        # The single run builds its access the way the command line does — with
        # the wall clock. The rows of this fixture carry the fixed clock's time,
        # so the window is read with that clock here; nothing else is changed.
        monkeypatch.setattr(composition, "SystemClock", lambda: clock)

        async with built_admin_app(
            eingerichteter_pfad, clock, id_factory, with_a_run=True
        ) as app:
            add_open_and_blocked(app)
            # One paid run stands in `runs` (the fixture ran module A once). A
            # cap of one is therefore reached — for the workshop as for the
            # upload of the client.
            set_row(app, "max_provider_runs_per_user_window", "1")
            install_oracle_module(
                app,
                make_module(
                    app.state.settings,
                    builders.RoutedProvider(),
                    id_factory,
                    app.state.datenbank,
                    clock,
                ),
            )
            single = await post(app, SINGLE_RUN_PATH, {"module": "a"})

        # The single run counts against the same cap, through the same table,
        # and says so in the words the run row and the log use.
        assert single["verdict"]["state"] == "red" and NUTZER_REASON in single["error"]
        assert single["capHit"] == NUTZER_REASON
        assert single["runs"][0]["error"].endswith(f":{NUTZER_REASON}")

    async def test_the_probe_goes_through_the_rate_limit_of_real_traffic(
        self, built: Any
    ) -> None:
        before = built.state.rate_limit_global
        counted = before.stand("*") if hasattr(before, "stand") else None
        await post(built, WEBHOOK_PROBE_PATH, {"subexerciseId": SUBEXERCISE})

        # The call arrived at the agent route through the outer gate — the one
        # place the rate limit sits in front of.
        assert [entry for entry in built.state.sent if entry[1].startswith("/get-solution/")]
        if counted is not None:
            assert before.stand("*") == counted + 1
