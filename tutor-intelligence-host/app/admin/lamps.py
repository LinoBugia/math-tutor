"""The seven lamps — `docs/betrieb.md` §6, live (order 43 §6a).

§6 of the operations manual already is a surface: seven checks, in order, *the
first one that does not hold ends the list*. This file is that list, computed at
the moment someone looks:

```text
1 ready?                     2 agent realm configured?    3 which branch — free or paid?
4 does an unauthorised request from outside learn anything?
5 does POST /api/exercises from outside answer 404?
6 is the cap in place?       7 is the starting point clean?
```

## The order is part of the matter

**The first red lamp ends the list.** The lamps after it are not shown as green,
not shown as red and **not evaluated** (`NOT_REACHED`) — seven findings at once
are what §6 is written against. In particular no probe goes to the outer
listener once something before it is red.

## Every lamp reads what the manual reads

| Lamp | The manual | Here |
|---|---|---|
| 1-3 | `curl …/health/ready` | `app.core.health.readiness()`, the function behind it |
| 4, 5 | `curl` against the outer way | a real request to the outer listener (`OuterProbe`) |
| 6 | `… konfiguration`, the `max_provider_runs` rows | `views.cap_rows()` — the checked reader |
| 7 | `… transkripte --grenze 5` | `views.recent_runs()`; paid or not: `app.oracle.unpaid` |

## What lamps 4 and 5 check — and what they cannot

They knock at the **outer listener** of this process (`TIH_PUBLIC_PORT`), from
the inside of the machine. That proves the gate. It does **not** prove that the
tunnel points at that listener: the host does not know the public address, and a
probe through the tunnel is order 44. The manual keeps its `curl` lines against
the public address for exactly that (`docs/betrieb.md` §4.4, §6).

Without `TIH_PUBLIC_PORT` both say `UNCHECKED` — "not checked", never green.

**They read, they change nothing.** The knock of lamp 4 carries no secret and is
turned away before any counter; the `POST` of lamp 5 carries no body and is
turned away by the gate before it reaches the app. Should the gate ever be open,
an upload without a body is refused by the file check before any provider run
and before any row — the same request §6 point 5 of the manual sends.

## No German in this file

The console is German because a person reads it (order 43); this file is code.
It returns a `key`, a `state` and `facts`; the sentences live in
`static/console.js`. What is passed through verbatim are findings that an
existing reader already worded (`Konfiguration.verstoesse()` and friends).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import httpx

from app.admin import views
from app.core.health import readiness
from app.oracle.unpaid import counts_as_paid

#: Seconds a knock at the outer listener may take. It is a loopback request to a
#: gate that answers before any work; five seconds is "the listener is not there".
PROBE_TIMEOUT_SECONDS = 5.0

#: What lamp 4 asks for without a secret, and the path that exists nowhere.
KNOCK_PATH = "/get-solution/x"
NOWHERE_PATH = "/es-gibt-mich-nicht"
#: What lamp 5 asks for: the one route that spends money on request.
UPLOAD_PATH = "/api/exercises"

#: Fragments that must not stand in a rejection: a path, a module name, a trace.
#: The same list `tests/integration/test_aussenweg.py` holds against the gate.
LEAK_FRAGMENTS: tuple[str, ...] = (
    "get-solution",
    "exercises",
    "agent",
    "realm",
    "aussen",
    "app/",
    "Traceback",
)


class LampState(StrEnum):
    GREEN = "green"
    RED = "red"
    #: Not wrong, but it must be read: the next run costs money.
    ATTENTION = "attention"
    #: Could not be checked from here. Never shown as green.
    UNCHECKED = "unchecked"
    #: A red lamp before this one ended the list; this one was not evaluated.
    NOT_REACHED = "not_reached"


@dataclass(frozen=True)
class Lamp:
    number: int
    key: str
    state: LampState
    facts: Mapping[str, Any] = field(default_factory=dict)

    def as_json(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "key": self.key,
            "state": self.state.value,
            "facts": dict(self.facts),
        }


@dataclass(frozen=True)
class OuterAnswer:
    """What came back from the outer listener: enough to compare two rejections."""

    status: int
    #: Header names in lower case.
    headers: Mapping[str, str]
    body: str

    def comparable(self) -> tuple[int, str, tuple[str, ...]]:
        """The answer without what differs per request: the request id."""
        request_id = self.headers.get("x-request-id", "")
        body = self.body.replace(request_id, "<id>") if request_id else self.body
        return self.status, body, tuple(sorted(self.headers))


#: `(method, path, headers) -> answer`. Raises when the listener cannot be reached.
OuterProbe = Callable[[str, str, Mapping[str, str]], Awaitable[OuterAnswer]]


def http_outer_probe(host: str, port: int) -> OuterProbe:
    """The probe of the running host: a real HTTP request to its own outer listener.

    `0.0.0.0` is where a listener binds, not where one connects; the knock goes
    to the loopback address of the same machine.
    """
    target = "127.0.0.1" if host in {"0.0.0.0", ""} else host
    base_url = f"http://{target}:{port}"

    async def probe(method: str, path: str, headers: Mapping[str, str]) -> OuterAnswer:
        async with httpx.AsyncClient(base_url=base_url, timeout=PROBE_TIMEOUT_SECONDS) as client:
            answer = await client.request(method, path, headers=dict(headers))
        return OuterAnswer(
            status=answer.status_code,
            headers={name.lower(): value for name, value in answer.headers.items()},
            body=answer.text,
        )

    return probe


# --- The seven ---------------------------------------------------------------------

LampCheck = Callable[[Any], Awaitable[Lamp]]


async def _ready(app: Any) -> Lamp:
    answer = readiness(app)
    return Lamp(
        1,
        "ready",
        LampState.GREEN if answer.status == "ready" else LampState.RED,
        {"status": answer.status, "reasons": list(answer.reasons)},
    )


async def _agent_realm(app: Any) -> Lamp:
    answer = readiness(app)
    return Lamp(
        2,
        "agent_realm",
        LampState.GREEN if answer.agent_realm == "configured" else LampState.RED,
        {"agentRealm": answer.agent_realm},
    )


async def _branch(app: Any) -> Lamp:
    answer = readiness(app)
    paid = answer.oracle_branch != "replay"
    return Lamp(
        3,
        "branch",
        LampState.ATTENTION if paid else LampState.GREEN,
        {"oracleBranch": answer.oracle_branch, "costsMoney": paid},
    )


def _probe_of(app: Any) -> tuple[OuterProbe | None, Mapping[str, str], str | None]:
    """The probe, the headers it sends, and the listener it knocks at."""
    probe: OuterProbe | None = getattr(app.state, "admin_outer_probe", None)
    settings = app.state.settings
    listener = (
        None
        if settings.public_port is None
        else f"{settings.public_host}:{settings.public_port}"
    )
    # With an `Origin` the browser would send: a CORS leak at the outer way only
    # shows when one is sent. The first allowed origin is the one a learner's
    # browser really has.
    origins = [origin for origin in settings.cors_allow_origins if origin != "*"]
    headers = {"origin": origins[0]} if origins else {}
    return probe, headers, listener


async def _outside_learns_nothing(app: Any) -> Lamp:
    probe, headers, listener = _probe_of(app)
    if probe is None:
        return Lamp(4, "outside_learns_nothing", LampState.UNCHECKED, {"listener": None})
    try:
        knock = await probe("GET", KNOCK_PATH, headers)
        nowhere = await probe("GET", NOWHERE_PATH, headers)
    except httpx.HTTPError as fehler:
        return Lamp(
            4,
            "outside_learns_nothing",
            LampState.RED,
            {"listener": listener, "unreachable": type(fehler).__name__},
        )
    # Without the request id: it is random per request and says nothing, but a
    # random id may spell anything.
    body = knock.comparable()[1]
    leaks = [fragment for fragment in LEAK_FRAGMENTS if fragment in body]
    cors = "access-control-allow-origin" in knock.headers
    not_found = knock.status == 404 and '"not_found"' in body
    same = knock.comparable() == nowhere.comparable()
    holds = not_found and not cors and not leaks and same
    return Lamp(
        4,
        "outside_learns_nothing",
        LampState.GREEN if holds else LampState.RED,
        {
            "listener": listener,
            "path": KNOCK_PATH,
            "status": knock.status,
            "notFoundEnvelope": not_found,
            "corsHeader": cors,
            "leaks": leaks,
            "sameAsUnknownPath": same,
            "unknownPath": NOWHERE_PATH,
        },
    )


async def _upload_closed_from_outside(app: Any) -> Lamp:
    probe, headers, listener = _probe_of(app)
    if probe is None:
        return Lamp(5, "upload_closed_from_outside", LampState.UNCHECKED, {"listener": None})
    try:
        answer = await probe("POST", UPLOAD_PATH, headers)
    except httpx.HTTPError as fehler:
        return Lamp(
            5,
            "upload_closed_from_outside",
            LampState.RED,
            {"listener": listener, "unreachable": type(fehler).__name__},
        )
    return Lamp(
        5,
        "upload_closed_from_outside",
        LampState.GREEN if answer.status == 404 else LampState.RED,
        {"listener": listener, "path": UPLOAD_PATH, "status": answer.status},
    )


async def _cap(app: Any) -> Lamp:
    values, findings = views.cap_rows(app.state.datenbank)
    return Lamp(
        6,
        "cap",
        LampState.RED if findings else LampState.GREEN,
        {"values": values, "findings": findings},
    )


async def _clean_start(app: Any) -> Lamp:
    """Empty, or nothing but runs that cost nothing — what §6 point 7 asks a
    person to read off.

    **What counts as paid is not decided here** (order 45 §6). Until then this
    lamp had a rule of its own — "not a replay model id" — and a run that was
    refused because no provider is configured turned it red after a walk
    through the manual that had not cost a cent. `counts_as_paid()` is the one
    definition; the cost cap and the catalog read the same set.

    The replay model id stays the lamp's own second clause, because the manual
    words it that way ("leer oder nur Replay-Läufe") and the set cannot express
    it: a replay run carries no error (`app/oracle/unpaid.py`, last section).
    """
    latest = views.recent_runs(app.state.datenbank)
    never_sent = [run for run in latest if not counts_as_paid(run["error"])]
    try:
        replay = views.replay_model_name()
    except views.OperatorToolsMissingError:
        # Which model id a replay run carries is defined in `tools/`. Without it
        # the lamp cannot tell a replay run from a paid one — and says so. Runs
        # that never reached a provider need no model id to be recognised.
        undecided = [run for run in latest if counts_as_paid(run["error"])]
        return Lamp(
            7,
            "clean_start",
            LampState.UNCHECKED if undecided else LampState.GREEN,
            {"runs": latest, "replayModel": None, "neverSentRuns": len(never_sent)},
        )
    paid = [
        run for run in latest if run["modelId"] != replay and counts_as_paid(run["error"])
    ]
    return Lamp(
        7,
        "clean_start",
        LampState.RED if paid else LampState.GREEN,
        {
            "runs": latest,
            "replayModel": replay,
            "paidRuns": len(paid),
            "neverSentRuns": len(never_sent),
        },
    )


#: The seven, **in the order of the manual**. The order is part of the matter.
LAMPS: tuple[tuple[int, str, LampCheck], ...] = (
    (1, "ready", _ready),
    (2, "agent_realm", _agent_realm),
    (3, "branch", _branch),
    (4, "outside_learns_nothing", _outside_learns_nothing),
    (5, "upload_closed_from_outside", _upload_closed_from_outside),
    (6, "cap", _cap),
    (7, "clean_start", _clean_start),
)


async def evaluate(app: Any) -> dict[str, Any]:
    """The list, top to bottom. The first red lamp ends it."""
    lamps: list[Lamp] = []
    first_red: int | None = None
    for number, key, check in LAMPS:
        if first_red is not None:
            lamps.append(Lamp(number, key, LampState.NOT_REACHED))
            continue
        lamp = await check(app)
        lamps.append(lamp)
        if lamp.state is LampState.RED:
            first_red = number
    return {"lamps": [lamp.as_json() for lamp in lamps], "firstRed": first_red}


__all__ = [
    "KNOCK_PATH",
    "LAMPS",
    "LEAK_FRAGMENTS",
    "NOWHERE_PATH",
    "UPLOAD_PATH",
    "Lamp",
    "LampState",
    "OuterAnswer",
    "OuterProbe",
    "evaluate",
    "http_outer_probe",
]
