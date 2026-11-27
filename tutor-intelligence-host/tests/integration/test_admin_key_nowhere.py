"""**The key stands nowhere** — order 43, criterion 5.

> Ein Test fährt die Routen mit falschem und richtigem Schlüssel und durchsucht
> **alle** in diesem Lauf erzeugten Logzeilen und Fehlerkörper nach dem Wert.
> Gegenprobe: Schreib ihn in einem Zweig absichtlich hinaus — der Test muss rot
> werden.
>
> — order 43 §8, criterion 5, quoted

"This run" begins **before** the first request: the app is built and started
inside the capture, so the start lines are searched too. Searched is the value
and every fragment of it of eight characters and more ("auch nicht gekürzt").

The ground sets carry their lower bounds: the capture must have seen real lines —
the rejection line among them —, and the bodies must include error bodies. The
counter-probe stands in this file as a test and does not decay: the same search,
over a realm that was made to leak.
"""

from __future__ import annotations

import pathlib
from typing import Any

import pytest

from app.core.ids import FixedClock, SequenceIdFactory
from app.core.middleware import ADMIN_KEY_PARAM, AdminRealmMiddleware
from tests.admin_support import (
    ADMIN_ROUTES_AT_LEAST,
    NOWHERE,
    TEST_ADMIN_KEY,
    admin_door,
    admin_requests,
    built_admin_app,
    every_log_line,
    fragments,
    inner_door,
    key_headers,
    outer_door,
    places_that_carry,
)

#: A wrong key that shares all but one character with the right one: if a
#: **presented** key were written anywhere, the fragment search would find it.
ALMOST = TEST_ADMIN_KEY[:-1] + ("A" if TEST_ADMIN_KEY[-1] != "A" else "B")


async def knock_everywhere(app: Any) -> tuple[list[str], int]:
    """Every admin route, through all three doors, with the right and a wrong key,
    in the header and in the query — plus the path that exists nowhere.

    Returns every body that came back and the number of **error** bodies.
    """
    bodies: list[str] = []
    errors = 0
    requests = [*admin_requests(app), ("nowhere", NOWHERE), ("slash", "/admin/")]
    assert len(requests) >= ADMIN_ROUTES_AT_LEAST
    for door in (admin_door, inner_door, outer_door):
        async with door(app) as client:
            for _, path in requests:
                answers = [
                    await client.get(path, headers=key_headers()),
                    await client.get(path, params={ADMIN_KEY_PARAM: TEST_ADMIN_KEY}),
                    await client.get(path, headers=key_headers(ALMOST)),
                    await client.get(path, params={ADMIN_KEY_PARAM: ALMOST}),
                    await client.post(path, headers=key_headers(), content=b"{"),
                    await client.get(f"{path}?limit=0", headers=key_headers()),
                ]
                for answer in answers:
                    bodies.append(answer.text)
                    errors += answer.status_code >= 400
    return bodies, errors


class TestTheKeyStandsNowhere:
    async def test_no_log_line_and_no_body_carries_the_configured_key(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        with every_log_line() as lines:
            async with built_admin_app(
                eingerichteter_pfad, clock, id_factory, through_module_b=True
            ) as app:
                bodies, errors = await knock_everywhere(app)

        # The ground sets: real lines, the rejection among them, real error bodies.
        assert len(lines) >= 400, len(lines)
        assert any("admin_realm_rejected" in line for line in lines)
        assert any("admin_door_rejected" in line for line in lines)
        assert any("invalid_admin_key" in line for line in lines)
        assert len(bodies) >= 6 * 3 * ADMIN_ROUTES_AT_LEAST and errors >= 100

        assert places_that_carry(TEST_ADMIN_KEY, lines) == []
        assert places_that_carry(TEST_ADMIN_KEY, bodies) == []

    async def test_a_generated_key_is_in_no_log_line_either(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """Unlike the agent secret, whose substitute is logged on purpose: the
        generated admin key is *printed* once by `app/server.py`, never logged.
        """
        with every_log_line() as lines:
            async with built_admin_app(
                eingerichteter_pfad, clock, id_factory, admin_secret=None
            ) as app:
                generated = app.state.admin_generated_key
                assert isinstance(generated, str) and len(generated) >= 32
                async with admin_door(app) as client:
                    opened = await client.get("/admin/api/overview", headers=key_headers(generated))
                    closed = await client.get("/admin/api/overview", headers=key_headers("wrong"))
        assert opened.status_code == 200 and closed.status_code == 404

        assert len(lines) >= 20
        assert places_that_carry(generated, lines) == []
        assert places_that_carry(generated, [opened.text, closed.text]) == []

    def test_the_search_looks_for_fragments_too(self) -> None:
        pieces = fragments(TEST_ADMIN_KEY)

        assert TEST_ADMIN_KEY in pieces and TEST_ADMIN_KEY[:8] in pieces
        assert min(len(piece) for piece in pieces) == 8


class TestTheSearchTurnsRedWhenTheKeyIsWrittenOut:
    """The counter-probe, standing: the same run, the same search — over a realm
    in which one branch writes the key out on purpose.
    """

    async def test_a_key_in_a_log_line_is_found(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        original = AdminRealmMiddleware._reject

        async def leaking_reject(self: Any, scope: Any, receive: Any, send: Any) -> None:
            import logging

            logging.getLogger("tih.http").warning(
                "rejected, expected %s", self._key, extra={"event": "admin_realm_rejected"}
            )
            await original(self, scope, receive, send)

        monkeypatch.setattr(AdminRealmMiddleware, "_reject", leaking_reject)

        with every_log_line() as lines:
            async with built_admin_app(
                eingerichteter_pfad, clock, id_factory, through_module_b=True
            ) as app:
                await knock_everywhere(app)

        assert places_that_carry(TEST_ADMIN_KEY, lines) != []

    async def test_a_shortened_key_in_a_log_line_is_found(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        original = AdminRealmMiddleware._reject

        async def leaking_reject(self: Any, scope: Any, receive: Any, send: Any) -> None:
            import logging

            logging.getLogger("tih.http").warning("rejected, key ends in …%s", self._key[-8:])
            await original(self, scope, receive, send)

        monkeypatch.setattr(AdminRealmMiddleware, "_reject", leaking_reject)

        with every_log_line() as lines:
            async with built_admin_app(
                eingerichteter_pfad, clock, id_factory, through_module_b=True
            ) as app:
                await knock_everywhere(app)

        assert places_that_carry(TEST_ADMIN_KEY, lines) != []

    async def test_a_presented_key_echoed_in_an_error_body_is_found(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from starlette.responses import JSONResponse

        async def echoing_reject(self: Any, scope: Any, receive: Any, send: Any) -> None:
            presented = AdminRealmMiddleware._presented_key(scope)
            await JSONResponse({"error": f"key {presented} is wrong"}, 404)(scope, receive, send)

        monkeypatch.setattr(AdminRealmMiddleware, "_reject", echoing_reject)

        async with built_admin_app(
            eingerichteter_pfad, clock, id_factory, through_module_b=True
        ) as app:
            bodies, _ = await knock_everywhere(app)

        assert places_that_carry(TEST_ADMIN_KEY, bodies) != []
