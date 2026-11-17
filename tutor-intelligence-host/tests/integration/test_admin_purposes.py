"""**The register is complete** — every admin route carries one purpose (order 43, criterion 7).

> Ein Test findet jede Route des Admin-Routers und verlangt für jede einen Zweck
> aus §4. Gegenprobe: eine Route ohne Eintrag → rot.
>
> — order 43 §8, criterion 7, quoted

After the pattern of `router_client.ANTWORTMODELLE` and the test that demands
**every** route of that router in it — not two named by hand. The route set
comes from the router **and** from the built app; both carry a lower bound, and
they must agree.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.admin import router as admin_router
from app.admin.router import PURPOSES, AdminRealmError, Purpose, admin_paths, checked_purposes
from tests.admin_support import ADMIN_ROUTES_AT_LEAST, admin_door, admin_settings, key_headers
from tests.routen import admin_routen

#: The three purposes of order 43 §4 — the order's own words, shown in the console.
THE_THREE = {"betrieb", "werkstatt", "provisorisch"}


def routes_without_purpose(paths: set[str], purposes: dict[str, Any]) -> list[str]:
    """The check of this file, as a function — so that its counter-probe runs the
    same lines and not a copy of them.
    """
    assert len(paths) >= ADMIN_ROUTES_AT_LEAST, f"only {len(paths)} admin routes found"
    findings = [f"{path} carries no purpose" for path in sorted(paths - set(purposes))]
    findings += [
        f"{path} is no route of the admin router" for path in sorted(set(purposes) - paths)
    ]
    findings += [
        f"{path} carries {purpose!r}, which is none of the three"
        for path, purpose in sorted(purposes.items())
        if not isinstance(purpose, Purpose)
    ]
    return findings


class TestEveryRouteCarriesExactlyOnePurpose:
    def test_the_three_purposes_are_the_three_of_the_order(self) -> None:
        assert len(THE_THREE) == 3
        assert {purpose.value for purpose in Purpose} == THE_THREE

    def test_every_route_of_the_router_has_a_purpose(self) -> None:
        paths = {str(getattr(route, "path", "")) for route in admin_router.router.routes}

        assert routes_without_purpose(paths, dict(PURPOSES)) == []

    def test_every_admin_route_of_the_built_app_has_a_purpose(self, app: Any) -> None:
        """From the app, not from the router object: what is served is what counts."""
        served = {eintrag.pfad for eintrag in admin_routen(app, mindestens=ADMIN_ROUTES_AT_LEAST)}

        assert served == admin_paths()
        assert routes_without_purpose(served, dict(PURPOSES)) == []

    def test_each_path_is_served_once_so_one_purpose_is_exactly_one(self, app: Any) -> None:
        """The register is keyed by path. Two routes on one path would share a
        line — and "exactly one purpose per route" would be a matter of luck.
        """
        served = [eintrag.pfad for eintrag in admin_routen(app, mindestens=ADMIN_ROUTES_AT_LEAST)]

        assert len(served) == len(set(served))

    def test_all_three_purposes_are_in_use(self) -> None:
        """A register in which everything is `betrieb` would be complete and say nothing."""
        assert {purpose.value for purpose in PURPOSES.values()} == THE_THREE

    def test_the_transcripts_are_werkstatt_and_the_lamps_provisorisch(self) -> None:
        """The two assignments the order itself names (§6f, §4)."""
        assert PURPOSES[admin_router.TRANSCRIPT_PATH] is Purpose.WORKSHOP
        assert PURPOSES[admin_router.LAMPS_PATH] is Purpose.PROVISIONAL

    async def test_the_console_learns_the_purposes_from_the_register(
        self, eingerichteter_pfad: Any
    ) -> None:
        """The stripe on a `provisorisch` surface comes from this register — not
        from a second list in the script.
        """
        from app.main import create_app
        from tests.conftest import run_lifespan

        app = create_app(admin_settings(eingerichteter_pfad))
        async with run_lifespan(app), admin_door(app) as client:
            answer = await client.get("/admin/api/overview", headers=key_headers())
        listed = answer.json()["routes"]

        assert {entry["path"]: entry["purpose"] for entry in listed} == {
            path: purpose.value for path, purpose in PURPOSES.items()
        }


class TestARouteWithoutAnEntryTurnsRed:
    """The counter-probe, standing — at the check of this file, at the start
    check of the host, and at the built app.
    """

    def test_the_check_of_this_file_names_the_route(self) -> None:
        paths = set(admin_paths()) | {"/admin/api/nobody-decided"}

        assert routes_without_purpose(paths, dict(PURPOSES)) == [
            "/admin/api/nobody-decided carries no purpose"
        ]

    def test_a_ghost_entry_is_named_too(self) -> None:
        purposes = {**PURPOSES, "/admin/api/renamed-away": Purpose.OPERATIONS}

        assert routes_without_purpose(set(admin_paths()), purposes) == [
            "/admin/api/renamed-away is no route of the admin router"
        ]

    def test_a_purpose_that_is_none_of_the_three_is_named(self) -> None:
        purposes: dict[str, Any] = {**PURPOSES, admin_router.CATALOG_PATH: "spaeter"}

        assert routes_without_purpose(set(admin_paths()), purposes) == [
            f"{admin_router.CATALOG_PATH} carries 'spaeter', which is none of the three"
        ]

    def test_the_host_does_not_start_with_a_route_nobody_decided_about(
        self, eingerichteter_pfad: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from fastapi import APIRouter

        from app.main import create_app

        async def undecided() -> dict[str, str]:  # pragma: no cover - never called
            return {}

        undecided.__module__ = admin_router.__name__
        extra = APIRouter()
        extra.add_api_route("/admin/api/nobody-decided", undecided, methods=["GET"])
        monkeypatch.setattr(
            admin_router.router, "routes", [*admin_router.router.routes, *extra.routes]
        )

        with pytest.raises(AdminRealmError, match="/admin/api/nobody-decided"):
            create_app(admin_settings(eingerichteter_pfad))

    def test_the_start_check_names_a_ghost_and_a_foreign_value(self) -> None:
        with pytest.raises(AdminRealmError, match="/admin/api/gone"):
            checked_purposes(admin_paths(), {**PURPOSES, "/admin/api/gone": Purpose.WORKSHOP})
        with pytest.raises(AdminRealmError, match="no Purpose"):
            checked_purposes(admin_paths(), {**PURPOSES, admin_router.RUNS_PATH: "x"})  # type: ignore[dict-item]

    def test_todays_register_passes_the_start_check(self) -> None:
        assert checked_purposes() == dict(PURPOSES)
