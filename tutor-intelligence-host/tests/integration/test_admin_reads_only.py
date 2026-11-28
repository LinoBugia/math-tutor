"""**It really changes nothing** — the fingerprint of the database (order 43, criterion 6).

> Bilde vor dem Lauf einen **inhaltlichen** Fingerabdruck über alle Tabellen
> (keinen Dateihash — WAL und Zeitstempel bewegen sich beim Lesen). Ruf **jede
> registrierte Admin-Route** auf. Danach ist der Fingerabdruck **identisch**.
> **Gegenprobe, und sie ist das eigentliche Kriterium:** Häng versuchsweise eine
> Route an, die eine Zeile schreibt — die Prüfung muss rot werden.
>
> — order 43 §8, criterion 6, quoted

## What makes the proof a proof

* The route set comes **from the built app** (`tests/routen.admin_routen`, with
  its lower bound) — not from a list in this file. A route added tomorrow is
  driven without anyone thinking of it.
* **Every route must answer 200.** A route that answered 404 or 500 would
  trivially write nothing, and the proof would be green about a route it never
  ran.
* The lamps run with a **real knock** at the outer way: the probe goes through
  `aussen_app(app)` — the gate the host serves —, `POST /api/exercises` included.
* The fingerprint covers every table `sqlite_master` names, and the proof shows
  the counts: nine tables and more, hundreds of rows, a `runs` row among them.
* **The counter-probe stands here as a test** — the same check function, over an
  app with a writing admin route — and does not decay with the next rebuild.

## Since order 44: a named exception, held narrow from both sides

> Die Ausnahmemenge ist eine **Liste von Routen**, nicht ein Schalter. […] Die
> Ausnahme ist **eng**: Eine Route darin, die in der Prüfung nichts verändert,
> ist ein Befund — sie steht dort, ohne es zu brauchen.
>
> — order 44 §4, quoted

Order 44 builds the routes that run something, and three of them left rows
behind. Since modules B and C were removed one is left: the single run of
module A, which writes a sheet. The check above is **not** switched off for it
and not weakened for the others:

* **Every route outside `WRITING_ROUTES` is still driven** — now with its own
  method and, for a `POST`, with the bodies of `tests/admin_support.py`: on the
  solved subexercise *and* on the unsolved one, where a careless probe could
  once start a solve. A `POST` nobody described is driven with `{}`.
* **Counter-probe A:** a route that writes and is **not** named turns the check
  red — as a `GET` (order 43) and as a `POST`, which is the form a new writing
  route would really have.
* **Counter-probe B:** `assert_the_exception_set_is_narrow()` drives every entry
  with its confirmation and demands that it **did** change something, and only
  in the tables it names. An entry that changes nothing is reported by name. If
  this stayed silent, the exception would be a licence and not a cut.
"""

from __future__ import annotations

import pathlib
from collections.abc import AsyncIterator, Mapping
from typing import Any

import pytest

from app.admin.lamps import OuterAnswer
from app.admin.router import (
    RUNNING_ROUTES,
    SETTING_ROUTES,
    SINGLE_RUN_PATH,
    WEBHOOK_PROBE_PATH,
    WRITING_ROUTES,
    WritingRoute,
)
from app.aussen import ADMIN_MODUL, aussen_app
from app.core.ids import FixedClock, SequenceIdFactory
from tests.admin_support import (
    ADMIN_ROUTES_AT_LEAST,
    SUBEXERCISE,
    add_open_and_blocked,
    admin_door,
    admin_request_plan,
    admin_requests,
    built_admin_app,
    client_for,
    confirming_bodies,
    database_fingerprint,
    drive,
    inner_door,
    key_headers,
    table_fingerprints,
    wants_a_run,
)

#: Floor of the tables the fingerprint runs over: the nine of the data model.
TABLES_AT_LEAST = 9
#: Floor of the rows: the symbol catalog, the config rows, the prompts. (The
#: number was set for the first catalog — 320 symbols, 34 classes; the catalog
#: of order 49 holds more rows, and a floor only has to exclude "nothing".)
ROWS_AT_LEAST = 350
#: Floor of the routes that stay **under** the check — the ten of order 43, the
#: six of order 44 that read and the four of order 45 that read. Without it an
#: exception set that swallowed the whole realm would leave a green check over
#: nothing.
READING_ROUTES_AT_LEAST = 20
#: The exception set of order 44, as an equality: a fourth entry is a decision
#: someone takes in this file too, not a line that slips in. **Since order 45
#: this is the first of two lists, by kind** — the routes that *run* something.
#: The routes that *set* something stand in `SETTING_ROUTES` and are held to
#: other invariants, in `tests/integration/test_admin_setting.py`; their equality
#: stands there.
#: Since modules B and C were removed it holds one route.
THE_WRITING_ROUTES = {SINGLE_RUN_PATH}
#: The routes that run something, **by name** — written out, not imported. The
#: set above is built from the router's own constants: a route taken out of the
#: router together with its constant would leave it a smaller set, and the
#: equality with `RUNNING_ROUTES` green. Here the names stand as text, so that
#: every change to what runs is an edit in this file. When modules B and C went,
#: three became one: `start-solve` and `start-reconsult` went with them.
RUNNING_ROUTE_NAMES = ("/admin/api/workshop/single-run",)
#: How many routes set something (order 45: six; order 46: four more, curated
#: content; order 49: one, a symbol of the catalog). The number here, the names
#: there.
SETTING_ROUTES_EXACTLY = 11
#: The methods counter-probe A plants its writing route with. A constant with a
#: bound (last test of this file) and no literal in the decorator: one case less
#: would be one assurance less, and silent (`tests/grundmengen.py`).
PLANTED_METHODS = ("GET", "POST")


@pytest.fixture
async def built(
    eingerichteter_pfad: pathlib.Path,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    request: pytest.FixtureRequest,
) -> AsyncIterator[Any]:
    async with built_admin_app(
        eingerichteter_pfad, clock, id_factory, with_a_run=wants_a_run(request)
    ) as app:
        # The lamps knock at the outer way **through the gate the host serves**.
        gate = aussen_app(app)

        async def probe(method: str, path: str, headers: Mapping[str, str]) -> OuterAnswer:
            async with client_for(gate, "http://outer.test") as client:
                answer = await client.request(method, path, headers=dict(headers))
            return OuterAnswer(
                status=answer.status_code,
                headers={name.lower(): value for name, value in answer.headers.items()},
                body=answer.text,
            )

        app.state.admin_outer_probe = probe
        # The three branches of `GET /get-solution/…`: the fixture solved one
        # subexercise; here come the unsolved and the blocked one. They are part
        # of the state **before** the first fingerprint.
        add_open_and_blocked(app)
        yield app


async def assert_every_admin_route_reads_only(
    app: Any, writing: Mapping[str, WritingRoute] | None = None
) -> int:
    """Fingerprint, every registered admin route **outside the exception set**,
    fingerprint. Returns the number of routes driven. Raises `AssertionError`
    naming the tables that changed.

    `writing` exists for the proof that the check depends on the set it is
    given; the suite calls it without.
    """
    writing = WRITING_ROUTES if writing is None else writing
    datenbank = app.state.datenbank
    before, counts_before = database_fingerprint(datenbank)
    tables_before = table_fingerprints(datenbank)
    assert len(counts_before) >= TABLES_AT_LEAST, sorted(counts_before)
    assert sum(counts_before.values()) >= ROWS_AT_LEAST, counts_before
    assert counts_before.get("runs", 0) >= 1, "no run to show: the views would read nothing"

    plan = admin_request_plan(app)
    assert len(plan) >= ADMIN_ROUTES_AT_LEAST
    reading = [request for request in plan if request.template not in writing]
    async with admin_door(app) as client:
        for request in reading:
            for answer in await drive(client, request):
                assert answer.status_code == 200, (
                    request.label,
                    answer.status_code,
                    answer.text[:200],
                )

    after, _ = database_fingerprint(datenbank)
    tables_after = table_fingerprints(datenbank)
    changed = sorted(
        table
        for table in set(tables_before) | set(tables_after)
        if tables_before.get(table) != tables_after.get(table)
    )
    assert before == after, (
        f"The database changed while the admin routes were read. Tables that differ: "
        f"{changed}. No admin route may create, change or delete a row — except the "
        f"ones named, with a reason, in WRITING_ROUTES of app/admin/router.py: "
        f"{sorted(writing)}."
    )
    return len(reading)


async def assert_the_exception_set_is_narrow(
    app: Any,
    writing: Mapping[str, WritingRoute] | None = None,
    bodies: Mapping[str, dict[str, Any]] | None = None,
) -> dict[str, list[str]]:
    """Drives every route of the exception set **with its confirmation** and
    returns the tables each one changed.

    Raises `AssertionError` for an entry that changes **nothing** — it stands in
    the exception without needing to — and for one that changes a table it does
    not name. Both directions, per entry, by name.

    **Over `RUNNING_ROUTES`** since order 45, not over everything that writes:
    "it changed something" is what makes *this* list narrow. For a route that
    sets something it is trivially true, and a check that is trivially true is
    silently toothless — those are held to their tables, to the exact change and
    to the refused value instead (`test_admin_setting.py`).
    """
    writing = RUNNING_ROUTES if writing is None else writing
    # Over an empty set every "changed something, and only what it names" holds.
    assert writing, (
        "the exception set is empty: the check that it is narrow would run over "
        "nothing and hold for anything."
    )
    bodies = confirming_bodies() if bodies is None else bodies
    by_template = {request.template: request for request in admin_request_plan(app)}
    changed_by: dict[str, list[str]] = {}
    async with admin_door(app) as client:
        for template in sorted(writing):
            assert template in by_template, f"{template} is no route of the built app"
            assert template in bodies, (
                f"{template} stands in WRITING_ROUTES, and tests/admin_support.py does not "
                f"know how to drive it (confirming_bodies). An entry nobody drives is an "
                f"entry nobody checks."
            )
            before = table_fingerprints(app.state.datenbank)
            answer = await client.post(
                by_template[template].path, headers=key_headers(), json=bodies[template]
            )
            assert answer.status_code == 200, (template, answer.status_code, answer.text[:300])
            after = table_fingerprints(app.state.datenbank)
            changed = sorted(table for table in after if before.get(table) != after.get(table))
            assert changed, (
                f"{template} stands in WRITING_ROUTES and changed nothing when it was "
                f"driven with its confirmation. An exception that is not needed is a "
                f"licence, not a cut: take the entry out, and the route stands under the "
                f"fingerprint check like every other."
            )
            outside = sorted(set(changed) - set(writing[template].tables))
            assert not outside, (
                f"{template} changed tables its entry in WRITING_ROUTES does not name: "
                f"{outside}. Named are: {sorted(writing[template].tables)}."
            )
            changed_by[template] = changed
    return changed_by


def assert_the_running_routes_are_the_named_ones(running: Mapping[str, WritingRoute]) -> None:
    """The routes that run, compared by their names as text."""
    assert tuple(sorted(running)) == RUNNING_ROUTE_NAMES, (
        f"The routes that run something are {sorted(running)}, and this file names "
        f"{list(RUNNING_ROUTE_NAMES)}. A route that runs is a decision taken here too."
    )


class TestTheRunningRoutesByName:
    def test_they_are_exactly_the_named_routes(self) -> None:
        assert_the_running_routes_are_the_named_ones(RUNNING_ROUTES)
        assert sorted(THE_WRITING_ROUTES) == list(RUNNING_ROUTE_NAMES)

    def test_counter_probe_a_planted_running_route_is_red(self) -> None:
        planted = {
            **RUNNING_ROUTES,
            "/admin/api/workshop/start-planted": WritingRoute(
                reason="planted by the counter-probe: it runs and is named nowhere",
                tables=frozenset({"runs"}),
            ),
        }

        with pytest.raises(AssertionError, match="start-planted"):
            assert_the_running_routes_are_the_named_ones(planted)

    def test_counter_probe_a_running_route_gone_is_red(self) -> None:
        fewer = {path: entry for path, entry in RUNNING_ROUTES.items() if path != SINGLE_RUN_PATH}
        assert fewer == {}, "the one running route is taken out"

        with pytest.raises(AssertionError, match="A route that runs is a decision"):
            assert_the_running_routes_are_the_named_ones(fewer)

    async def test_counter_probe_the_narrow_check_over_nothing_is_red(self, built: Any) -> None:
        with pytest.raises(AssertionError, match="would run over nothing"):
            await assert_the_exception_set_is_narrow(built, {})


class TestNoAdminRouteWrites:
    @pytest.mark.needs_a_run
    async def test_the_fingerprint_is_identical_after_every_route(self, built: Any) -> None:
        assert await assert_every_admin_route_reads_only(built) >= READING_ROUTES_AT_LEAST

    @pytest.mark.needs_a_run
    async def test_twice_in_a_row_as_well(self, built: Any) -> None:
        """A first read could create something a second one then finds."""
        await assert_every_admin_route_reads_only(built)
        await assert_every_admin_route_reads_only(built)

    async def test_the_lamps_really_knocked_at_the_outer_way(self, built: Any) -> None:
        """Otherwise "the lamps change nothing" would be true of lamps that did nothing."""
        async with admin_door(built) as client:
            lamps = (await client.get("/admin/api/lamps", headers=key_headers())).json()["lamps"]
        knocks = {lamp["key"]: lamp for lamp in lamps if lamp["number"] in (4, 5)}

        assert knocks["upload_closed_from_outside"]["facts"]["status"] == 404
        assert knocks["outside_learns_nothing"]["facts"]["sameAsUnknownPath"] is True

    async def test_the_knock_of_lamp_5_writes_nothing_even_where_the_gate_is_open(
        self, built: Any
    ) -> None:
        """`app/admin/lamps.py` says: should the gate ever be open, an upload
        without a body is refused before any provider run and before any row.
        Here it is sent to the **inner** door, where no gate stands.
        """
        before, _ = database_fingerprint(built.state.datenbank)
        async with inner_door(built) as client:
            answer = await client.post("/api/exercises")
        after, _ = database_fingerprint(built.state.datenbank)

        assert answer.status_code >= 400 and answer.status_code != 404
        assert before == after


class TestTheExceptionSetIsNamedAndNarrow:
    """Order 44 criterion 1 — the positive half. The counter-probes follow below."""

    def test_it_is_exactly_the_named_route_with_a_reason_and_tables(self) -> None:
        assert set(RUNNING_ROUTES) == THE_WRITING_ROUTES
        for path, entry in RUNNING_ROUTES.items():
            assert len(entry.reason) >= 80, path
            # Module A's single run writes its run and the sheet it read.
            assert entry.tables == {"exercises", "runs", "subexercises"}, path

    def test_everything_that_writes_is_the_two_lists_and_nothing_else(self) -> None:
        """`WRITING_ROUTES` is derived, not a third list — and the two are
        disjoint: the list a route stands in decides what it is held to.
        """
        assert set(WRITING_ROUTES) == set(RUNNING_ROUTES) | set(SETTING_ROUTES)
        assert not set(RUNNING_ROUTES) & set(SETTING_ROUTES)
        assert len(SETTING_ROUTES) == SETTING_ROUTES_EXACTLY
        for path, entry in WRITING_ROUTES.items():
            assert WRITING_ROUTES[path] is (RUNNING_ROUTES.get(path) or SETTING_ROUTES[path])
            assert len(entry.reason) >= 80 and entry.tables, path

    @pytest.mark.needs_a_run
    async def test_every_entry_changes_something_and_only_what_it_names(
        self, built: Any
    ) -> None:
        changed = await assert_the_exception_set_is_narrow(built)

        assert set(changed) == THE_WRITING_ROUTES
        # What the real way leaves behind, per route — not "something moved".
        assert changed[SINGLE_RUN_PATH] == ["exercises", "runs", "subexercises"]

    @pytest.mark.needs_a_run
    async def test_the_routes_under_the_check_are_all_the_others(self, built: Any) -> None:
        driven = await assert_every_admin_route_reads_only(built)

        assert driven >= READING_ROUTES_AT_LEAST
        assert driven == len(admin_request_plan(built)) - len(THE_WRITING_ROUTES) - len(
            SETTING_ROUTES
        )

    @pytest.mark.needs_a_run
    async def test_the_free_probes_stay_under_the_check_also_after_the_writing_ones_ran(
        self, built: Any
    ) -> None:
        """Order 44 §4.2: the webhook probe changes nothing — also after the
        workshop's single run has written its sheet (until modules B and C
        went, after the workshop had solved a subexercise).
        """
        sheets = "SELECT COUNT(*) AS n FROM exercises"
        before = built.state.datenbank.eine_zeile(sheets)
        await assert_the_exception_set_is_narrow(built)
        after = built.state.datenbank.eine_zeile(sheets)
        assert before is not None and after is not None and after["n"] == before["n"] + 1

        await assert_every_admin_route_reads_only(built)


class TestCounterProbeBAnEntryThatChangesNothingIsReported:
    """**Order 44 criterion 1, counter-probe B.** "Bleibt B stumm, ist die
    Ausnahme ein Freibrief und kein Schnitt."
    """

    @pytest.mark.needs_a_run
    async def test_a_reading_route_in_the_exception_set_is_named(self, built: Any) -> None:
        planted = {
            **RUNNING_ROUTES,
            WEBHOOK_PROBE_PATH: WritingRoute(
                reason="planted by counter-probe B: it reads and stands here anyway",
                tables=frozenset({"runs"}),
            ),
        }
        # Driven like the real entries — with a body that makes it answer 200.
        bodies = {**confirming_bodies(), WEBHOOK_PROBE_PATH: {"subexerciseId": SUBEXERCISE}}

        with pytest.raises(
            AssertionError,
            match=r"/workshop/webhook-probe stands in WRITING_ROUTES and changed nothing",
        ):
            await assert_the_exception_set_is_narrow(built, planted, bodies)

    @pytest.mark.needs_a_run
    async def test_an_entry_that_writes_outside_its_tables_is_named_too(self, built: Any) -> None:
        too_narrow = {
            **RUNNING_ROUTES,
            SINGLE_RUN_PATH: WritingRoute(
                reason=RUNNING_ROUTES[SINGLE_RUN_PATH].reason, tables=frozenset({"runs"})
            ),
        }
        with pytest.raises(AssertionError, match=r"single-run changed tables .* does not name"):
            await assert_the_exception_set_is_narrow(built, too_narrow)

    @pytest.mark.needs_a_run
    async def test_an_entry_nobody_can_drive_is_no_silent_pass(self, built: Any) -> None:
        unknown = {
            **RUNNING_ROUTES,
            "/admin/api/lamps": WritingRoute(reason="planted", tables=frozenset({"runs"})),
        }
        with pytest.raises(AssertionError, match=r"does not\s+know how to drive it"):
            await assert_the_exception_set_is_narrow(built, unknown)


class TestTheFingerprintSeesAWrite:
    """**The criterion proper** — order 43 criterion 6, and since order 44
    **counter-probe A** of criterion 1: a route that writes and is *not* named.
    If this stayed green, the class above would prove nothing.
    """

    @staticmethod
    def hang_writing_route(app: Any, method: str = "GET") -> str:
        path = "/admin/api/writes-a-row"
        planted = iter(range(1000))

        async def writes_a_row() -> dict[str, str]:
            app.state.datenbank.ausfuehren(
                "INSERT INTO users (id, label, created_at) VALUES (?, ?, ?)",
                (
                    f"user_planted_{next(planted)}",
                    "planted by the counter-probe",
                    "2026-09-21T00:00:00+00:00",
                ),
            )
            return {"written": "users"}

        writes_a_row.__module__ = ADMIN_MODUL
        app.add_api_route(path, writes_a_row, methods=[method])
        # Registered like a real one: covered by the key check's path set, so the
        # start check accepts it and the door offers it.
        app.state.admin_realm_paths = app.state.admin_realm_paths | {path}
        return path

    @pytest.mark.needs_a_run
    @pytest.mark.parametrize("method", PLANTED_METHODS)
    async def test_a_route_that_writes_a_row_turns_the_check_red(
        self, built: Any, method: str
    ) -> None:
        """As a `GET` (order 43) and as a `POST` — the form a new writing route
        really has since order 44, and the one nobody described a body for.
        """
        await assert_every_admin_route_reads_only(built)  # positive probe: before, it holds
        path = self.hang_writing_route(built, method)
        assert path in {concrete for _, concrete in admin_requests(built)}
        assert path not in WRITING_ROUTES

        with pytest.raises(AssertionError, match=r"The database changed.*users"):
            await assert_every_admin_route_reads_only(built)

    @pytest.mark.needs_a_run
    async def test_naming_the_route_is_what_takes_it_out_of_the_check(self, built: Any) -> None:
        """The other direction of A: the same planted route, **named** — and the
        read-only check passes. The check depends on the list, not on luck.
        """
        path = self.hang_writing_route(built, "POST")
        entry = WritingRoute(reason="planted", tables=frozenset({"users"}))
        named = {**WRITING_ROUTES, path: entry}

        await assert_every_admin_route_reads_only(built, named)

    async def test_a_value_changed_in_place_turns_it_red_too(self, built: Any) -> None:
        """Not only a row count: the fingerprint is over the content."""
        before, counts = database_fingerprint(built.state.datenbank)
        built.state.datenbank.ausfuehren(
            "UPDATE config SET updated_at = ? WHERE key = ?", ("2000-01-01", "instance.label")
        )
        after, counts_after = database_fingerprint(built.state.datenbank)

        assert counts == counts_after
        assert before != after

    async def test_reading_alone_leaves_the_fingerprint_alone(self, built: Any) -> None:
        """Counter-direction: the fingerprint is stable under what merely reads —
        otherwise its sensitivity would be noise.
        """
        first, _ = database_fingerprint(built.state.datenbank)
        built.state.datenbank.abfragen("SELECT * FROM runs")
        second, _ = database_fingerprint(built.state.datenbank)

        assert first == second


def test_the_floors_of_this_file_are_no_zeros() -> None:
    assert TABLES_AT_LEAST >= 9 and ROWS_AT_LEAST >= 350 and ADMIN_ROUTES_AT_LEAST >= 29
    assert READING_ROUTES_AT_LEAST >= 20 and len(THE_WRITING_ROUTES) == 1
    assert SETTING_ROUTES_EXACTLY == 11
    assert len(PLANTED_METHODS) == 2
