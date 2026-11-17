"""The parts of `app/server.py` that order 54b added — held without a process.

`tests/integration/test_clean_shutdown.py` drives the whole thing with real
processes and signals. What stands here is what those tests only see from the
outside: the range of the bound, the lines (numbers, never content), the filter
that keeps a cut-off request from reading like a crash, the flag the lifespan
sets and clears, and the binding of the ports — all or nothing.
"""

from __future__ import annotations

import asyncio
import logging
import socket
import sys
from typing import Any

import pytest
from pydantic import ValidationError

from app.core import shutdown
from app.core.config import Settings
from app.server import (
    Door,
    PortTakenError,
    _CutOffIsNoCrash,
    bind_listener,
    bind_listeners,
    doors_of,
    settings_reason,
    stopping_line,
    waiting_line,
)
from tests.conftest import run_lifespan

#: Values the bound refuses, and values it takes.
REFUSED_BOUNDS = ("0", "61", "-1", "ten", "2.5")
TAKEN_BOUNDS = ("1", "10", "60")


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(REFUSED_BOUNDS) == 5
    assert len(TAKEN_BOUNDS) == 3


class TestTheBoundHasARange:
    def test_the_default_is_ten(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("TIH_SHUTDOWN_GRACE_SECONDS", raising=False)

        assert Settings().shutdown_grace_seconds == 10

    @pytest.mark.parametrize("value", TAKEN_BOUNDS)
    def test_inside_it_is_taken(self, monkeypatch: pytest.MonkeyPatch, value: str) -> None:
        monkeypatch.setenv("TIH_SHUTDOWN_GRACE_SECONDS", value)

        assert Settings().shutdown_grace_seconds == int(value)

    @pytest.mark.parametrize("value", REFUSED_BOUNDS)
    def test_outside_it_the_reason_names_the_variable_never_the_value(
        self, monkeypatch: pytest.MonkeyPatch, value: str
    ) -> None:
        monkeypatch.setenv("TIH_SHUTDOWN_GRACE_SECONDS", value)

        with pytest.raises(ValidationError) as refused:
            Settings()
        reason = settings_reason(refused.value)

        assert reason.startswith("TIH_SHUTDOWN_GRACE_SECONDS: "), reason
        assert "input_value" not in reason and f"'{value}'" not in reason, reason

    def test_counter_probe_the_raw_message_would_carry_the_value(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Why `settings_reason` exists: pydantic's own text quotes the input."""
        monkeypatch.setenv("TIH_SHUTDOWN_GRACE_SECONDS", "ten")

        with pytest.raises(ValidationError) as refused:
            Settings()

        assert "input_value='ten'" in str(refused.value)


class TestTheLinesSayNumbers:
    def test_the_line_of_the_first_signal(self) -> None:
        line = waiting_line(2, 1, 10)

        assert "\n" not in line
        assert "Waiting at most 10 s for 2 open request(s); 1 running solve(s) are " in line
        assert "Ctrl-C again stops at once" in line
        assert "cancelled:host_shutdown" in line

    def test_the_line_of_the_second_signal(self) -> None:
        assert stopping_line(3, 0) == (
            "Stopping now: 3 open request(s) cut off, 0 running solve(s) cancelled."
        )


def record_with(exception: BaseException | None) -> logging.LogRecord:
    exc_info: Any = None if exception is None else (type(exception), exception, None)
    return logging.LogRecord(
        "uvicorn.error", logging.ERROR, __file__, 1, "Exception in ASGI application", (), exc_info
    )


class TestACutOffIsNoCrash:
    def test_a_cancelled_request_is_not_printed_once_the_shutdown_began(self) -> None:
        shutdown.begin()
        try:
            assert _CutOffIsNoCrash().filter(record_with(asyncio.CancelledError())) is False
        finally:
            shutdown.clear()

    def test_before_the_shutdown_it_is_printed_as_before(self) -> None:
        shutdown.clear()

        assert _CutOffIsNoCrash().filter(record_with(asyncio.CancelledError())) is True

    def test_any_other_exception_is_printed_during_the_shutdown_too(self) -> None:
        shutdown.begin()
        try:
            assert _CutOffIsNoCrash().filter(record_with(RuntimeError("defect"))) is True
            assert _CutOffIsNoCrash().filter(record_with(None)) is True
        finally:
            shutdown.clear()


class TestTheLifespanSaysWhenTheShutdownBegan:
    async def test_cleared_at_start_and_set_at_the_end(self, app: Any) -> None:
        shutdown.begin()  # what an earlier app of this process left

        async with run_lifespan(app):
            assert shutdown.has_begun() is False
        assert shutdown.has_begun() is True

        shutdown.clear()


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


class TestThePortsAreBoundAllOrNothing:
    def test_the_doors_of_a_configuration(self) -> None:
        inner_only = Settings(port=8080)
        all_three = Settings(port=8080, public_port=8081, admin_port=8082)

        assert [door.variable for door in doors_of(inner_only)] == ["TIH_PORT"]
        assert doors_of(all_three) == [
            Door("TIH_PORT", "127.0.0.1", 8080),
            Door("TIH_PUBLIC_PORT", "127.0.0.1", 8081),
            Door("TIH_ADMIN_PORT", "127.0.0.1", 8082),
        ]

    def test_a_taken_port_is_named_with_its_door(self) -> None:
        with socket.socket() as squatter:
            squatter.bind(("127.0.0.1", 0))
            squatter.listen()
            door = Door("TIH_PUBLIC_PORT", "127.0.0.1", squatter.getsockname()[1])

            with pytest.raises(PortTakenError) as taken:
                bind_listener(door)

        assert taken.value.door == door

    def test_the_ports_bound_before_a_taken_one_are_given_back(self) -> None:
        first = Door("TIH_PORT", "127.0.0.1", free_port())
        with socket.socket() as squatter:
            squatter.bind(("127.0.0.1", 0))
            squatter.listen()
            second = Door("TIH_ADMIN_PORT", "127.0.0.1", squatter.getsockname()[1])

            with pytest.raises(PortTakenError):
                bind_listeners([first, second])

        # The first port is free again: nothing of the failed start holds it.
        again = bind_listener(first)
        again.close()

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX socket options")
    def test_bound_like_uvicorn_binds_its_own(self) -> None:
        bound = bind_listener(Door("TIH_PORT", "127.0.0.1", free_port()))
        try:
            assert bound.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) != 0
        finally:
            bound.close()
