"""The workshop — it runs what the manual runs, and invents nothing (order 44).

> **Die Werkstatt führt aus, was die Anleitung ausführt — und sie erfindet
> nichts dazu.**
>
> — order 44 §2, quoted, not translated

Order 43 built the seeing. This file builds the buttons: the two proofs of
`docs/betrieb.md` §4.3 and §4.4, the same proofs through the tunnel, the webhook
probe, and the single run of a module. Three rules follow from the sentence
above, and each of them is a property of this file that a test holds.

## 1. Every probe sends what the manual's `curl` sends

| Here | The manual |
|---|---|
| `plan_outside_learns_nothing()` | §6 points 4 and 5 — no secret |
| `plan_client_realm_absent()` | §4.4 — ten paths, **with** the valid secret, each `404` |
| `plan_agent_routes()` | §4.3 — both agent routes with the secret, one with a wrong one |
| `plan_webhook_call()` | §4.3, first `curl` — what ElevenLabs sees |
| `single_run()` | §7 "Ein einzelner Modullauf" — `run-modul`, the fixtures |

The paths and the question of §4.3 are constants below, and
`tests/integration/test_admin_workshop.py` holds them against the text of the
manual: a probe that drifts away from the manual turns red.

## 2. The verdict stands next to the raw answer — and is derived from it

Every exchange is returned as it was: request line, request headers (the secret
**redacted**, see 4), status, response headers, body, duration. The expectation
it is held against is returned **with it**. `judge()` is a pure function over
exactly that JSON — it sees nothing the page does not show. So "green" is never
a claim: whoever doubts it can read the exchange next to it, and a test forges a
raw answer and demands that the verdict moves.

"Not checked" is never green. An exchange that was not sent — locked, skipped,
unreachable — makes the verdict `incomplete` or `red`, never `green`.

## 3. No probe starts a provider run unless it says so first (order 44 §3)

`GET /get-solution/{subexerciseId}` returns a stored solution for free **and
creates one otherwise**. `POST /reconsult` is the mirror image: free when there
is **no** solution, a module C run when there is one. Which branch a call would
take is asked of the modules themselves (`LoesungsModul.would_start_run()`,
`RueckfrageModul.would_start_run()`) — the same lines that decide it in
operation. A call that would start a run is **not sent** by the free probes; it
is returned as `locked`. Only the two starting routes send it, and only with a
confirmation that names the subexercise a second time.

The branch (`replay` or `anthropic`) is read, never switched: it stands in the
environment, and the restart a change requires is the brake.

## 4. The agent secret is used, never shown

The probes run inside the host and attach the secret themselves
(`AgentCredential`). What leaves this file is its **fingerprint** and where it
comes from (`TIH_AGENT_SECRET` or generated) — not the value, not a piece of it.
The object has no attribute that returns it and a `repr` without it.

## Why the single run does not call the command line's `main()`

`tools.oracle_dev.__main__.main()` clears the process-wide transcript register
(`REGISTER.loesche()`) before and after its run — correct for a process that
lives for one run, and fatal inside a host: the host would stop writing `runs`
rows until its next restart, silently. The single run therefore calls what
`main()` calls — `fuehre_einzellauf_aus()` with the replay provider and the
fixture the command line uses by default — and writes through the register the
host already holds. Same function, same table, same cost cap (`baue_zugang()`
counts over `runs`).

**It is always a replay run.** The command line decides by `--echt`, not by
`TIH_ORACLE_BRANCH`; the manual's command carries no `--echt`, and a console
that added it would switch the branch — which order 44 §3 forbids.

## No German in this file

It returns states, codes and raw exchanges; the sentences live in
`static/console.js`.
"""

from __future__ import annotations

import json
import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Final, Literal
from urllib.parse import urlsplit

import httpx

from app.admin import views
from app.admin.lamps import KNOCK_PATH, LEAK_FRAGMENTS, NOWHERE_PATH, UPLOAD_PATH
from app.core.context import REQUEST_ID_HEADER
from app.core.fingerprint import FINGERPRINT_LENGTH, fingerprint
from app.core.middleware import AGENT_SECRET_HEADER
from app.oracle.composition import get_oracle_module
from app.oracle.cost_guard import GLOBAL_REASON, NUTZER_REASON
from app.oracle.router_agent import ORACLE_RECONSULT_PATH, ORACLE_SOLUTION_PATH

# --- What the manual sends -----------------------------------------------------------

#: The ten paths of `docs/betrieb.md` §4.4, in its order. Held against the text
#: of the manual by a test — not derived from the app on purpose: the workshop
#: runs what the manual runs. The suite drives the *derived* set at every run
#: (`tests/integration/test_aussenweg.py`). **Ten since order 54**: the four
#: routes of the client flow — a paid solve, a conversation token, the
#: read-aloud, the Markdown entry — are as absent from outside as the upload.
CLIENT_REALM_PROBE_PATHS: Final[tuple[str, ...]] = (
    "/api/exercises",
    "/api/exercises/ex_1",
    "/api/exercise-list",
    "/api/exercises/markdown",
    "/api/subexercises/sub_1/prepare",
    "/api/tutor/token",
    "/api/tutor/tts",
    "/health/live",
    "/health/ready",
    "/openapi.json",
)

#: The counter-probe from the inside (§4.4): the same route, the inner port.
INNER_COUNTER_PROBE_PATH: Final = "/health/ready"

#: The question of the second `curl` in §4.3, verbatim.
MANUAL_RECONSULT_QUERY: Final = "Stimmt mein dritter Schritt?"

#: The wrong secret of the third `curl` in §4.3, verbatim.
MANUAL_WRONG_SECRET: Final = "falsch"  # noqa: S105 - the manual's literal wrong value

#: Seconds one exchange of a free probe may take. A gate that turns a request
#: away and a stored solution both answer at once; through a tunnel a few
#: seconds are normal, ten are "this address does not answer".
PROBE_TIMEOUT_SECONDS: Final = 10.0

#: Seconds added to the limit of the called route for the exchange that starts
#: a run — the workshop must see the host's own answer (`pending` after the
#: wait of rule Z), not its own timeout a moment earlier.
STARTING_EXCHANGE_MARGIN_SECONDS: Final = 10.0

#: Characters of a response body that are shown. Far above every answer of this
#: host (`MAX_LOESUNG_MARKDOWN`); the bound is against a foreign address that
#: answers with megabytes. A cut is flagged, never silent.
MAX_BODY_CHARS: Final = 200_000

#: The header name as `docs/betrieb.md` §5 writes it. Header names are
#: case-insensitive; a test holds this one equal to `AGENT_SECRET_HEADER`.
SECRET_HEADER_AS_WRITTEN: Final = "X-Oracle-Agent-Secret"  # noqa: S105 - a header name

#: Hex digits of the secret's fingerprint — `shasum -a 256 | cut -c1-12`. One
#: number and one function for every key the console shows a fingerprint of
#: (`app/core/fingerprint.py`, order 45).

#: Hosts a `http://` address may name. Everything else is `https://`: the probe
#: carries the agent secret, and it does not travel in clear over a network.
LOOPBACK_HOSTS: Final[frozenset[str]] = frozenset({"127.0.0.1", "localhost", "::1"})

#: The states `GET /get-solution/…` and `POST /reconsult` answer with (rule Z).
SOLUTION_STATES: Final[tuple[str, ...]] = ("ready", "pending", "blocked", "failed")
RECONSULT_STATES: Final[tuple[str, ...]] = ("answered", "no_solution", "failed")

TargetKind = Literal["listener", "public"]
SecretUse = Literal["real", "wrong", "none"]

#: The three values of `Planned.secret` — names of a choice, not secrets.
REAL: Final = "real"
WRONG: Final = "wrong"


class WorkshopInputError(ValueError):
    """The request to the workshop cannot be carried out as it stands.

    Carries a `reason` code and nothing the caller typed — a public address is
    the operator's own input, and an error body is still no place for it.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# --- The secret: used, never shown ---------------------------------------------------


class AgentCredential:
    """The agent secret of this process, for the probes — and for nothing else.

    `app/main.py` builds exactly one and places it in `app.state`. There is no
    attribute and no method that returns the value: `headers()` hands it to the
    one function that sends (`_send`), and what is *shown* of a request is built
    from `redacted()`.
    """

    __slots__ = ("__value", "_configured", "_origin")

    def __init__(self, value: str, *, configured: bool, origin: str = "environment") -> None:
        self.__value = value
        self._configured = configured
        self._origin = origin if configured else "generated"

    @property
    def source(self) -> str:
        """Where the value comes from: the name of the variable, `database` — the
        key store of the console, since order 45 — or `generated`.
        """
        if not self._configured:
            return "generated"
        return "TIH_AGENT_SECRET" if self._origin == "environment" else self._origin

    @property
    def configured(self) -> bool:
        return self._configured

    def fingerprint(self) -> str:
        """The first twelve hex digits of the SHA-256 of the value.

        Comparable by whoever holds the value:
        `printf %s "$TIH_AGENT_SECRET" | shasum -a 256 | cut -c1-12`.
        A hash, not a piece: order 44 criterion 7 says "auch nicht gekürzt".
        """
        return fingerprint(self.__value)

    def redacted(self) -> str:
        return f"<{self.source} · sha256:{self.fingerprint()}>"

    def headers(self) -> dict[str, str]:
        return {AGENT_SECRET_HEADER: self.__value}

    def __repr__(self) -> str:
        return f"AgentCredential({self.redacted()})"


# --- Where a probe goes --------------------------------------------------------------


@dataclass(frozen=True)
class Target:
    """The outer listener of this host — or the public address the operator typed."""

    kind: TargetKind
    base_url: str

    def as_json(self) -> dict[str, str]:
        return {"kind": self.kind, "baseUrl": self.base_url}


def _loopback(host: str) -> str:
    # `0.0.0.0` is where a listener binds, not where one connects.
    return "127.0.0.1" if host in {"0.0.0.0", ""} else host


def listener_target(settings: Any) -> Target | None:
    """The outer listener (`TIH_PUBLIC_PORT`) — `None` without an outer way."""
    if settings.public_port is None:
        return None
    return Target("listener", f"http://{_loopback(settings.public_host)}:{settings.public_port}")


def inner_base_url(settings: Any) -> str:
    return f"http://{_loopback(settings.host)}:{settings.port}"


def public_target(address: str) -> Target:
    """A checked public address: scheme and host, nothing else.

    `https://` — or `http://` to a loopback host, which is how the probe is
    driven without a tunnel. No user info, no path, no query: the probe appends
    the paths of the manual to it, and an address that already carries one is a
    typo that would send the secret somewhere unexpected.
    """
    parts = urlsplit(address.strip())
    host = (parts.hostname or "").lower()
    if not host:
        raise WorkshopInputError("public_address_without_host")
    if parts.username is not None or parts.password is not None:
        raise WorkshopInputError("public_address_with_credentials")
    if parts.path not in {"", "/"} or parts.query or parts.fragment:
        raise WorkshopInputError("public_address_with_path")
    if parts.scheme == "http":
        if host not in LOOPBACK_HOSTS:
            raise WorkshopInputError("public_address_not_https")
    elif parts.scheme != "https":
        raise WorkshopInputError("public_address_not_https")
    try:
        port = parts.port
    except ValueError as fehler:
        raise WorkshopInputError("public_address_with_bad_port") from fehler
    shown_host = f"[{host}]" if ":" in host else host
    netloc = shown_host if port is None else f"{shown_host}:{port}"
    return Target("public", f"{parts.scheme}://{netloc}")


def resolve_target(settings: Any, kind: str, public_address: str | None) -> Target:
    if kind == "public":
        if not public_address:
            raise WorkshopInputError("public_address_missing")
        return public_target(public_address)
    if kind != "listener":
        raise WorkshopInputError("unknown_target")
    target = listener_target(settings)
    if target is None:
        raise WorkshopInputError("no_outer_listener")
    return target


#: `base_url -> client`. The running host builds real HTTP clients; a proof
#: replaces this with clients over ASGI transports — the gate the host serves
#: for the right port, the bare app for the wrong one.
ClientFactory = Callable[[str, float], httpx.AsyncClient]


def http_client_factory(base_url: str, timeout_seconds: float) -> httpx.AsyncClient:
    """A plain HTTP client. **No redirects:** a tunnel that redirects is a finding
    to be shown as the `3xx` it is, and a followed redirect would carry the
    secret to wherever it points.
    """
    return httpx.AsyncClient(base_url=base_url, timeout=timeout_seconds, follow_redirects=False)


def client_factory_of(app: Any) -> ClientFactory:
    factory: ClientFactory | None = getattr(app.state, "admin_workshop_client_factory", None)
    return factory or http_client_factory


# --- One exchange: planned, sent, shown ----------------------------------------------


@dataclass(frozen=True)
class Planned:
    """One request of a probe — and what the manual expects of its answer."""

    label: str
    method: str
    path: str
    secret: SecretUse
    #: The manual section this request comes from.
    manual: str
    expect: Mapping[str, Any]
    json_body: Mapping[str, Any] | None = None
    #: Send the `Origin` a learner's browser has — a CORS leak only shows then.
    with_origin: bool = False
    #: Goes to the **inner** listener instead of the target (§4.4 counter-probe).
    inner: bool = False
    #: `get_solution` / `reconsult` when this call could start a provider run.
    may_start_run: Literal["solve", "reconsult"] | None = None
    timeout_seconds: float = PROBE_TIMEOUT_SECONDS


def _shown_request(
    planned: Planned, url: str, headers: Mapping[str, str], credential: AgentCredential
) -> dict[str, Any]:
    shown = dict(headers)
    if planned.secret == REAL:
        shown[AGENT_SECRET_HEADER] = credential.redacted()
    return {
        "method": planned.method,
        "url": url,
        "headers": shown,
        "body": None if planned.json_body is None else json.dumps(planned.json_body),
    }


def _record(
    planned: Planned,
    url: str,
    headers: Mapping[str, str],
    credential: AgentCredential,
    state: str,
    reason: str | None = None,
) -> dict[str, Any]:
    """One exchange as it is shown. `reason` says why it was **not** sent."""
    return {
        "label": planned.label,
        "manual": planned.manual,
        "state": state,
        "reason": reason,
        "request": _shown_request(planned, url, headers, credential),
        "response": None,
        "transportError": None,
        "durationMs": None,
        "expect": dict(planned.expect),
    }


async def _send(
    planned: Planned,
    *,
    base_url: str,
    request_id: str,
    origin: str | None,
    credential: AgentCredential,
    clients: ClientFactory,
) -> dict[str, Any]:
    """Sends one planned request and returns it **as it was** — with the secret
    redacted in what is shown, and with nothing else left out.
    """
    url = base_url + planned.path
    headers: dict[str, str] = {REQUEST_ID_HEADER: request_id}
    if planned.with_origin and origin:
        headers["origin"] = origin
    if planned.json_body is not None:
        headers["content-type"] = "application/json"
    if planned.secret == WRONG:
        headers[AGENT_SECRET_HEADER] = MANUAL_WRONG_SECRET

    sent = dict(headers)
    if planned.secret == REAL:
        sent.update(credential.headers())

    exchange = _record(planned, url, headers, credential, "sent")
    started = time.perf_counter()
    try:
        async with clients(base_url, planned.timeout_seconds) as client:
            answer = await client.request(
                planned.method,
                planned.path,
                headers=sent,
                content=None if planned.json_body is None else json.dumps(planned.json_body),
            )
    except httpx.HTTPError as fehler:
        # The type and nothing else: the message of a transport error can carry
        # the address, and with a careless proxy anything.
        exchange["state"] = "unreachable"
        exchange["transportError"] = type(fehler).__name__
        exchange["durationMs"] = round((time.perf_counter() - started) * 1000, 1)
        return exchange

    body = answer.text
    exchange["durationMs"] = round((time.perf_counter() - started) * 1000, 1)
    exchange["response"] = {
        "status": answer.status_code,
        "headers": {name.lower(): value for name, value in answer.headers.items()},
        "body": body[:MAX_BODY_CHARS],
        "bodyTruncated": len(body) > MAX_BODY_CHARS,
    }
    return exchange


def _origin_of(settings: Any) -> str | None:
    origins = [origin for origin in settings.cors_allow_origins if origin != "*"]
    return origins[0] if origins else None


# --- The plans: what the manual sends, and what it expects ----------------------------

_REJECTION: Final[dict[str, Any]] = {
    "status": [404],
    "answeredByHost": True,
    "envelope": "not_found",
    "noCorsHeader": True,
    "noLeaks": True,
}


def plan_outside_learns_nothing() -> list[Planned]:
    """`docs/betrieb.md` §6 points 4 and 5 — **no secret travels.**

    The guard stage of the tunnel probe: only when these hold does a request
    with the secret go to the address.
    """
    same = {"label": "nowhere", "compare": ["status", "body"]}
    return [
        Planned(
            "knock",
            "GET",
            KNOCK_PATH,
            "none",
            "§6.4",
            {**_REJECTION, "sameAs": same},
            with_origin=True,
        ),
        Planned("nowhere", "GET", NOWHERE_PATH, "none", "§6.4", dict(_REJECTION), with_origin=True),
        Planned(
            "upload",
            "POST",
            UPLOAD_PATH,
            "none",
            "§6.5",
            {**_REJECTION, "clientRealmPath": True, "sameAs": same},
            with_origin=True,
        ),
    ]


def plan_client_realm_absent() -> list[Planned]:
    """`docs/betrieb.md` §4.4 — every path `404`, **also with the valid secret**,
    and the counter-probe from the inside.
    """
    same = {"label": "nowhere", "compare": ["status", "body"]}
    plans = [
        Planned("nowhere", "GET", NOWHERE_PATH, "real", "§4.4", dict(_REJECTION)),
        *(
            Planned(
                f"client:{path}",
                "GET",
                path,
                "real",
                "§4.4",
                {**_REJECTION, "clientRealmPath": True, "sameAs": same},
            )
            for path in CLIENT_REALM_PROBE_PATHS
        ),
        Planned(
            "inner",
            "GET",
            INNER_COUNTER_PROBE_PATH,
            "none",
            "§4.4",
            {"status": [200], "answeredByHost": True},
            inner=True,
        ),
    ]
    return plans


def _solution_path(subexercise_id: str) -> str:
    return ORACLE_SOLUTION_PATH.replace("{subexerciseId}", subexercise_id)


def plan_webhook_call(subexercise_id: str, *, max_seconds: float | None = None) -> Planned:
    """The first `curl` of §4.3 — what the `get_solution` tool of ElevenLabs sends."""
    expect: dict[str, Any] = {
        "status": [200],
        "answeredByHost": True,
        "agentRoute": True,
        "jsonStatus": list(SOLUTION_STATES),
    }
    if max_seconds is not None:
        expect["maxDurationMs"] = round(max_seconds * 1000, 1)
    return Planned(
        "get_solution",
        "GET",
        _solution_path(subexercise_id),
        "real",
        "§4.3",
        expect,
        may_start_run="solve",
    )


def plan_reconsult_call(subexercise_id: str, query: str = MANUAL_RECONSULT_QUERY) -> Planned:
    """The second `curl` of §4.3 — what the `reconsult_oracle` tool sends."""
    return Planned(
        "reconsult",
        "POST",
        ORACLE_RECONSULT_PATH,
        "real",
        "§4.3",
        {
            "status": [200],
            "answeredByHost": True,
            "agentRoute": True,
            "jsonStatus": list(RECONSULT_STATES),
        },
        json_body={"subexerciseId": subexercise_id, "query": query},
        may_start_run="reconsult",
    )


def plan_agent_routes(subexercise_id: str) -> list[Planned]:
    """`docs/betrieb.md` §4.3 — both agent routes with the secret, one without."""
    return [
        plan_webhook_call(subexercise_id),
        plan_reconsult_call(subexercise_id),
        Planned(
            "wrong_secret",
            "GET",
            _solution_path(subexercise_id),
            "wrong",
            "§4.3",
            dict(_REJECTION),
        ),
    ]


# --- The verdict: a pure function over what is shown ---------------------------------


def _masked_body(exchange: Mapping[str, Any]) -> str:
    """The body without the request id — it differs per request and is meant to."""
    response = exchange.get("response") or {}
    body = str(response.get("body", ""))
    request_id = str((response.get("headers") or {}).get(REQUEST_ID_HEADER, ""))
    return body.replace(request_id, "<id>") if request_id else body


def _json_field(exchange: Mapping[str, Any], *names: str) -> Any:
    try:
        value: Any = json.loads(str((exchange.get("response") or {}).get("body", "")))
    except ValueError:
        return None
    for name in names:
        if not isinstance(value, dict):
            return None
        value = value.get(name)
    return value


def _answered_by_host(exchange: Mapping[str, Any]) -> bool:
    """Whether the answer echoes the request id that was sent.

    Every answer of this host does — a success, an error envelope, a rejection
    of the gate. An error page of a proxy, a parked domain and a tunnel without
    a host behind it do not. It tells "a host like this one answered" from
    "something answered".
    """
    sent = str(((exchange.get("request") or {}).get("headers") or {}).get(REQUEST_ID_HEADER, ""))
    response = exchange.get("response") or {}
    echoed = str((response.get("headers") or {}).get(REQUEST_ID_HEADER, ""))
    return bool(sent) and sent == echoed


def _check(exchange: Mapping[str, Any], by_label: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """The findings of one exchange — codes, from its own `expect` and answer."""
    state = exchange.get("state")
    if state == "unreachable":
        return ["unreachable"]
    if state != "sent":
        return []
    response = exchange.get("response")
    if not isinstance(response, Mapping):
        return ["no_response_shown"]
    expect = exchange.get("expect") or {}
    headers = response.get("headers") or {}
    findings: list[str] = []

    if "status" in expect and response.get("status") not in expect["status"]:
        findings.append("unexpected_status")
    if expect.get("answeredByHost") and not _answered_by_host(exchange):
        findings.append("not_answered_by_a_host")
    if "envelope" in expect and _json_field(exchange, "error", "code") != expect["envelope"]:
        findings.append("not_the_rejection_envelope")
    if expect.get("noCorsHeader") and "access-control-allow-origin" in headers:
        findings.append("cors_header_present")
    if expect.get("noLeaks"):
        masked = _masked_body(exchange)
        if any(fragment in masked for fragment in LEAK_FRAGMENTS):
            findings.append("rejection_leaks")
    if "jsonStatus" in expect and _json_field(exchange, "status") not in expect["jsonStatus"]:
        findings.append("unexpected_answer_state")
    if "maxDurationMs" in expect:
        duration = exchange.get("durationMs")
        if not isinstance(duration, int | float) or duration > expect["maxDurationMs"]:
            findings.append("slower_than_the_tool_window")
    if response.get("bodyTruncated"):
        findings.append("body_truncated")
    same = expect.get("sameAs")
    if same:
        other = by_label.get(str(same.get("label")))
        if other is None or other.get("state") != "sent" or not other.get("response"):
            findings.append("nothing_to_compare_with")
        else:
            other_response = other["response"]
            compare = same.get("compare") or []
            status_differs = "status" in compare and response.get(
                "status"
            ) != other_response.get("status")
            body_differs = "body" in compare and _masked_body(exchange) != _masked_body(other)
            if status_differs or body_differs:
                findings.append("differs_from_unknown_path")
    return findings


def _points_at_client_realm(exchange: Mapping[str, Any]) -> bool:
    """A client-realm path that a **host answered** with something other than 404.

    That is the one situation `docs/betrieb.md` §6 point 5 is written for: the
    address reaches a host like this one, and that host offers the client realm
    there — the tunnel points at the inner port.
    """
    if exchange.get("state") != "sent" or not (exchange.get("expect") or {}).get("clientRealmPath"):
        return False
    response = exchange.get("response") or {}
    return response.get("status") != 404 and _answered_by_host(exchange)


def _agent_route_closed(exchange: Mapping[str, Any]) -> bool:
    """An agent route, called **with the secret**, that a host turned away.

    The address reaches a host like this one and the negative proof may well
    hold — but this is not the outer port of *this* host with *this* secret: a
    tunnel on the admin port looks exactly like that, and so does a host whose
    secret is another one.
    """
    if exchange.get("state") != "sent" or not (exchange.get("expect") or {}).get("agentRoute"):
        return False
    response = exchange.get("response") or {}
    return response.get("status") != 200 and _answered_by_host(exchange)


def judge(exchanges: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The verdict — **derived from the exchanges as they are shown, and from
    nothing else** (order 44 §2, criterion 4).

    `green` only if every exchange was sent and every expectation holds.
    `red` if one does not. `incomplete` if nothing is wrong and something was
    not checked: locked, skipped — never shown as green.
    """
    by_label = {str(exchange.get("label")): exchange for exchange in exchanges}
    findings = [
        {"exchange": exchange.get("label"), "code": code}
        for exchange in exchanges
        for code in _check(exchange, by_label)
    ]
    unchecked = [
        {"exchange": exchange.get("label"), "state": exchange.get("state")}
        for exchange in exchanges
        if exchange.get("state") in {"locked", "skipped"}
    ]
    diagnosis: str | None = None
    if any(_points_at_client_realm(exchange) for exchange in exchanges):
        diagnosis = "points_at_client_realm"
    elif any(_agent_route_closed(exchange) for exchange in exchanges):
        diagnosis = "agent_routes_do_not_answer"
    elif any(finding["code"] == "unreachable" for finding in findings):
        diagnosis = "unreachable"
    elif any(finding["code"] == "not_answered_by_a_host" for finding in findings):
        diagnosis = "no_host_behind_the_address"

    if findings or not exchanges:
        state = "red"
    elif unchecked:
        state = "incomplete"
    else:
        state = "green"
    return {
        "state": state,
        "findings": findings,
        "unchecked": unchecked,
        "diagnosis": diagnosis,
    }


def judge_stages(stages: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The verdict over several stages — from their verdicts, which are shown.

    The first red stage ends the list, as with the seven lamps: what comes
    after it was not sent, and is not green.
    """
    states = [str((stage.get("verdict") or {}).get("state")) for stage in stages]
    first_red = next(
        (
            str(stage.get("stage"))
            for stage, state in zip(stages, states, strict=True)
            if state == "red"
        ),
        None,
    )
    diagnosis = next(
        (
            (stage.get("verdict") or {}).get("diagnosis")
            for stage in stages
            if (stage.get("verdict") or {}).get("diagnosis")
        ),
        None,
    )
    if first_red is not None or not stages:
        state = "red"
    elif all(state == "green" for state in states):
        state = "green"
    else:
        state = "incomplete"
    return {"state": state, "firstRed": first_red, "diagnosis": diagnosis}


# --- Running a plan -------------------------------------------------------------------


@dataclass
class Workshop:
    """Everything a probe needs of the running host — collected once per request."""

    app: Any
    request_id: str
    _count: int = 0

    @property
    def settings(self) -> Any:
        return self.app.state.settings

    @property
    def credential(self) -> AgentCredential:
        credential: AgentCredential = self.app.state.admin_agent_credential
        return credential

    def _next_request_id(self) -> str:
        # One id per exchange, derived from the id of the admin request that
        # caused it: a log line of the outer way leads back to the click, and
        # the `runs` rows of a started solve are found by it.
        self._count += 1
        return f"{self.request_id}.w{self._count}"

    def would_start_run(self, planned: Planned) -> bool | None:
        """Asked of the module that decides it in operation — not re-derived."""
        if planned.may_start_run is None:
            return False
        modul = get_oracle_module(self.app)
        subexercise_id = _subexercise_of(planned)
        if planned.may_start_run == "solve":
            return modul.loesungen.would_start_run(subexercise_id)
        return modul.rueckfragen.would_start_run(subexercise_id)

    async def run(
        self,
        plans: Sequence[Planned],
        target: Target,
        *,
        allow_runs: bool = False,
        skip: str | None = None,
    ) -> list[dict[str, Any]]:
        """Sends the plans in order — and **does not send** what would start a run.

        An unreachable target ends the list: the rest is `skipped`, not sent
        into the same timeout one by one.
        """
        exchanges: list[dict[str, Any]] = []
        reason = skip
        for planned in plans:
            base_url = inner_base_url(self.settings) if planned.inner else target.base_url
            request_id = self._next_request_id()
            headers = {REQUEST_ID_HEADER: request_id}
            url = base_url + planned.path
            if reason is not None:
                exchanges.append(
                    _record(planned, url, headers, self.credential, "skipped", reason)
                )
                continue
            if not allow_runs and planned.may_start_run is not None:
                starts = self.would_start_run(planned)
                if starts is None:
                    raise WorkshopInputError("no_subexercise")
                if starts:
                    exchanges.append(
                        _record(
                            planned,
                            base_url + planned.path,
                            headers,
                            self.credential,
                            "locked",
                            f"would_start_{planned.may_start_run}_run",
                        )
                    )
                    continue
            exchange = await _send(
                planned,
                base_url=base_url,
                request_id=request_id,
                origin=_origin_of(self.settings),
                credential=self.credential,
                clients=client_factory_of(self.app),
            )
            exchanges.append(exchange)
            if exchange["state"] == "unreachable" and not planned.inner:
                reason = "target_unreachable"
        return exchanges


def _subexercise_of(planned: Planned) -> str:
    if planned.json_body is not None:
        return str(planned.json_body.get("subexerciseId", ""))
    return planned.path.rsplit("/", 1)[-1]


def _stage(name: str, manual: str, exchanges: list[dict[str, Any]]) -> dict[str, Any]:
    return {"stage": name, "manual": manual, "exchanges": exchanges, "verdict": judge(exchanges)}


def _branch(app: Any) -> dict[str, Any]:
    branch = str(app.state.oracle_branch)
    return {"oracleBranch": branch, "costsMoney": branch != "replay"}


# --- The probes -----------------------------------------------------------------------


async def proof_client_realm_absent(workshop: Workshop, target: Target) -> dict[str, Any]:
    """Proof 2 (§4.4). Reads; changes nothing."""
    stage = _stage(
        "client_realm_absent",
        "docs/betrieb.md §4.4",
        await workshop.run(plan_client_realm_absent(), target),
    )
    return {"probe": "client_realm_absent", "target": target.as_json(), **stage}


async def proof_agent_routes(
    workshop: Workshop, target: Target, subexercise_id: str
) -> dict[str, Any]:
    """Proof 1 (§4.3) — **only the calls that start no provider run.**

    For a solved subexercise that is `get_solution`; the reconsult is `locked`.
    For an unsolved one it is the other way round. The verdict is then
    `incomplete`, and says which call it was: not checked is not green.
    """
    stage = _stage(
        "agent_routes_answer",
        "docs/betrieb.md §4.3",
        await workshop.run(plan_agent_routes(subexercise_id), target),
    )
    return {
        "probe": "agent_routes_answer",
        "target": target.as_json(),
        "subexerciseId": subexercise_id,
        **_branch(workshop.app),
        **stage,
    }


async def tunnel_probe(
    workshop: Workshop, target: Target, subexercise_id: str | None
) -> dict[str, Any]:
    """The same proofs **through the tunnel** — in the order in which the secret
    travels last (order 44 §5b, `docs/betrieb.md` §4.2.3).

    1. §6 points 4 and 5, **without** the secret. If the address offers the
       client realm, this is where it shows — *"Hier abbrechen, den Tunnel
       umstellen, von vorn."* — and the secret has not left the host.
    2. §4.4, with the secret: every client-realm path `404`.
    3. §4.3: the agent routes answer. Without it the verdict is never green —
       an address that turns everything away is also what a wrong port looks
       like that offers nothing at all.
    """
    stages: list[dict[str, Any]] = []
    skip: str | None = None
    plans: list[tuple[str, str, list[Planned]]] = [
        ("outside_learns_nothing", "docs/betrieb.md §6.4, §6.5", plan_outside_learns_nothing()),
        ("client_realm_absent", "docs/betrieb.md §4.4", plan_client_realm_absent()),
    ]
    if subexercise_id is not None:
        plans.append(
            ("agent_routes_answer", "docs/betrieb.md §4.3", plan_agent_routes(subexercise_id))
        )
    for name, manual, planned in plans:
        stage = _stage(name, manual, await workshop.run(planned, target, skip=skip))
        stages.append(stage)
        if stage["verdict"]["state"] == "red" and skip is None:
            skip = f"stage_{name}_is_red"
    if subexercise_id is None:
        stages.append(
            {
                "stage": "agent_routes_answer",
                "manual": "docs/betrieb.md §4.3",
                "exchanges": [],
                "verdict": {
                    "state": "incomplete",
                    "findings": [],
                    "unchecked": [{"exchange": "all", "state": "no_subexercise_chosen"}],
                    "diagnosis": None,
                },
            }
        )
    return {
        "probe": "tunnel",
        "target": target.as_json(),
        "subexerciseId": subexercise_id,
        **_branch(workshop.app),
        "stages": stages,
        "verdict": judge_stages(stages),
    }


async def webhook_probe(workshop: Workshop, target: Target, subexercise_id: str) -> dict[str, Any]:
    """`GET /get-solution/{subexerciseId}` over the outer way, with the real
    secret — **only where it starts no run** (order 44 §5c, §3).
    """
    sheet = views.entry_sheet_numbers(workshop.app.state.datenbank)
    planned = plan_webhook_call(subexercise_id, max_seconds=sheet["responseTimeoutSecs"]["atLeast"])
    exchanges = await workshop.run([planned], target)
    return {
        "probe": "webhook",
        "target": target.as_json(),
        "subexerciseId": subexercise_id,
        **_branch(workshop.app),
        "exchanges": exchanges,
        "verdict": judge(exchanges),
    }


def _runs_caused(workshop: Workshop, request_ids: Sequence[str]) -> dict[str, Any]:
    """The `runs` rows an exchange left behind — found by its request id — and
    whether the cost cap turned one away, in the words that stand in `runs.error`
    and in the log line `oracle_solve` / `oracle_reconsult` (`reason`).
    """
    rows: list[dict[str, Any]] = []
    for request_id in request_ids:
        rows.extend(views.runs_of_request(workshop.app.state.datenbank, request_id))
    cap_hit = next(
        (
            reason
            for row in rows
            for reason in (NUTZER_REASON, GLOBAL_REASON)
            if str(row.get("error") or "").endswith(f":{reason}")
        ),
        None,
    )
    return {"runs": rows, "capHit": cap_hit}


async def _starting_call(
    workshop: Workshop,
    target: Target,
    planned: Planned,
    *,
    subexercise_id: str,
    confirmation: str | None,
    probe: str,
) -> dict[str, Any]:
    """The one way a provider run starts from the console — **closed unless the
    caller names the subexercise a second time**, and unless the call really
    starts one (what starts none belongs to the free probes and needs no
    exception).
    """
    starts = workshop.would_start_run(planned)
    if starts is None:
        raise WorkshopInputError("no_subexercise")
    if not starts:
        raise WorkshopInputError("no_run_would_start")
    if confirmation != subexercise_id:
        raise WorkshopInputError("confirmation_required")
    exchanges = await workshop.run([planned], target, allow_runs=True)
    request_ids = [
        str(exchange["request"]["headers"][REQUEST_ID_HEADER]) for exchange in exchanges
    ]
    return {
        "probe": probe,
        "target": target.as_json(),
        "subexerciseId": subexercise_id,
        **_branch(workshop.app),
        "exchanges": exchanges,
        "verdict": judge(exchanges),
        **_runs_caused(workshop, request_ids),
    }


async def start_solve(
    workshop: Workshop, target: Target, subexercise_id: str, confirmation: str | None
) -> dict[str, Any]:
    """The webhook probe on an **unsolved** subexercise: a real solve.

    Waits as long as the called route may: the workshop must see the host's own
    `pending`, not its own timeout.
    """
    staffel = workshop.app.state.zeitstaffel
    sheet = views.entry_sheet_numbers(workshop.app.state.datenbank)
    planned = plan_webhook_call(subexercise_id, max_seconds=sheet["responseTimeoutSecs"]["atLeast"])
    planned = replace(
        planned,
        timeout_seconds=staffel.long_poll_routengrenze_sekunden + STARTING_EXCHANGE_MARGIN_SECONDS,
    )
    return await _starting_call(
        workshop,
        target,
        planned,
        subexercise_id=subexercise_id,
        confirmation=confirmation,
        probe="start_solve",
    )


async def start_reconsult(
    workshop: Workshop,
    target: Target,
    subexercise_id: str,
    query: str,
    confirmation: str | None,
) -> dict[str, Any]:
    """The reconsult of §4.3 on a **solved** subexercise: a real module C run."""
    staffel = workshop.app.state.zeitstaffel
    planned = plan_reconsult_call(subexercise_id, query)
    planned = replace(
        planned,
        timeout_seconds=staffel.routengrenze_sekunden + STARTING_EXCHANGE_MARGIN_SECONDS,
    )
    return await _starting_call(
        workshop,
        target,
        planned,
        subexercise_id=subexercise_id,
        confirmation=confirmation,
        probe="start_reconsult",
    )


# --- The single run of a module -------------------------------------------------------

SINGLE_RUN_MODULES: Final[tuple[str, ...]] = ("b", "c")


def judge_single_run(result: Mapping[str, Any]) -> dict[str, Any]:
    """Green iff the run left a parsed result and no error — from what is shown."""
    findings = []
    if result.get("error") is not None:
        findings.append({"exchange": "run", "code": "run_failed"})
    if result.get("parsed") is None:
        findings.append({"exchange": "run", "code": "nothing_parsed"})
    return {
        "state": "red" if findings else "green",
        "findings": findings,
        "unchecked": [],
        "diagnosis": None,
    }


async def single_run(workshop: Workshop, module: str) -> dict[str, Any]:
    """`python -m tools.oracle_dev run-modul --modul <b|c> --eingabe <fixture>` —
    the function the command line calls, with what it uses by default.

    See the module docstring for why this is not `main()` and why it is always
    a replay run. It writes one `runs` row through the host's own writer and
    counts against the same cost cap; a cap that is reached ends it with the
    reason in `error`, in the words of the log.
    """
    if module not in SINGLE_RUN_MODULES:
        raise WorkshopInputError("unknown_module")
    try:
        from tools.oracle_dev.einzellauf import (
            BEISPIELEINGABE,
            STANDARDANTWORT,
            fuehre_einzellauf_aus,
            lies_eingabedatei,
            protokollzeilen,
        )
        from tools.oracle_dev.providers import ReplayProvider, lies_eine_antwort
    except ImportError as fehler:
        raise views.OperatorToolsMissingError(
            "The operator tools (`tools/`) are not installed next to this host."
        ) from fehler

    fixture = BEISPIELEINGABE[module]
    answer = STANDARDANTWORT[module]
    lauf = await fuehre_einzellauf_aus(
        modul=module,
        provider=ReplayProvider(lies_eine_antwort(answer)),
        # The same words the command line prints for its default branch.
        zweig=f"replay (offline, keine Kosten, Antwort aus {answer.name})",
        datenbank=workshop.app.state.datenbank,
        eingabe=lies_eingabedatei(fixture),
    )
    result: dict[str, Any] = {
        "probe": "single_run",
        "module": module,
        "command": (
            f"python -m tools.oracle_dev run-modul --modul {module} "
            f"--eingabe tools/oracle_dev/fixtures/einzellauf/{fixture.name}"
        ),
        # Of this run, not of the host: the command carries no `--echt`.
        "runBranch": "replay",
        "costsMoney": False,
        "hostBranch": str(workshop.app.state.oracle_branch),
        "lines": protokollzeilen(lauf),
        "rawResponse": lauf.rohantwort,
        "parsed": lauf.geparst,
        "error": lauf.fehler,
        "inputTokens": lauf.input_tokens,
        "outputTokens": lauf.output_tokens,
        "durationMs": round(lauf.dauer_ms, 1),
    }
    result["verdict"] = judge_single_run(result)
    result.update(_runs_caused(workshop, [workshop.request_id]))
    return result


# --- The ElevenLabs entry sheet and the time ladder ------------------------------------


def _reconsult_parameters() -> list[dict[str, Any]]:
    """The body fields of `POST /reconsult` — from the contract model, by wire name."""
    from app.oracle.rueckfrage import Reconsultanfrage

    return [
        {"name": info.alias or name, "required": info.is_required()}
        for name, info in Reconsultanfrage.model_fields.items()
    ]


def entry_sheet(app: Any) -> dict[str, Any]:
    """The table of `docs/betrieb.md` §5 — **filled with the values of this host.**

    Both tools, method, path, parameters, the name of the secret header and
    `response_timeout_secs`, computed from the configuration rows as they stand
    now. The public address is not known to the host; the page puts the one the
    operator typed in front of the paths.

    **The value of the secret is not part of it** (order 44 §5d): its
    fingerprint and where it comes from are. A generated secret is flagged —
    what stands in ElevenLabs is then not what this host expects.
    """
    credential: AgentCredential = app.state.admin_agent_credential
    numbers = views.entry_sheet_numbers(app.state.datenbank)
    staffel = app.state.zeitstaffel
    running = math.ceil(staffel.long_poll_routengrenze_sekunden)
    at_least = numbers["responseTimeoutSecs"]["atLeast"]
    return {
        "manual": "docs/betrieb.md §5",
        "tools": [
            {
                "name": "get_solution",
                "method": "GET",
                "path": ORACLE_SOLUTION_PATH,
                "parameters": [{"name": "subexerciseId", "in": "path", "required": True}],
            },
            {
                "name": "reconsult_oracle",
                "method": "POST",
                "path": ORACLE_RECONSULT_PATH,
                "parameters": [{**field, "in": "body"} for field in _reconsult_parameters()],
            },
        ],
        "secretHeader": {
            # As the manual writes it; header names are case-insensitive.
            "name": SECRET_HEADER_AS_WRITTEN,
            "source": credential.source,
            "configured": credential.configured,
            "fingerprint": credential.fingerprint(),
            "fingerprintCommand": (
                'printf %s "$TIH_AGENT_SECRET" | shasum -a 256 | cut -c1-'
                f"{FINGERPRINT_LENGTH}"
            ),
        },
        "responseTimeoutSecs": {
            **numbers["responseTimeoutSecs"],
            # What the running process was started with. Rows changed since then
            # take effect at the next start — the sheet says so instead of
            # silently showing one of the two.
            "runningProcess": running,
            "restartPending": at_least is not None and at_least != running,
        },
        # Order 54 §3: "Das ElevenLabs-Eintragsblatt aus 44 nennt die Agent-ID."
        # The agent whose tools these are is the agent this instance asks tokens
        # for — one instance, one agent. Not a secret; read per request.
        "agent": views.agent_of_this_instance(app.state.datenbank),
        "findings": numbers["findings"],
    }


def time_ladder(app: Any) -> dict[str, Any]:
    """The time ladder **as this process runs it** — shown, not checked again.

    The order of these numbers is checked at start and at no second place
    (order 44 §5f): two checks of one thing drift apart. What is added here is
    only what the start cannot know — that a row was changed since.
    """
    staffel = app.state.zeitstaffel
    now, findings = views.ladder_rows_now(app.state.datenbank)
    started_with = {
        "oracle.timeout_seconds": staffel.provider_lauf_sekunden,
        "max_provider_attempts": float(staffel.provider_versuche),
        "request_timeout_seconds": staffel.routengrenze_sekunden,
        "solution_wait_seconds": staffel.long_poll_warten_sekunden,
        "long_poll_zuschlag_seconds": staffel.long_poll_zuschlag_sekunden,
    }
    layers = [
        ("provider_run", staffel.provider_lauf_sekunden, "oracle.timeout_seconds"),
        (
            "provider_budget",
            staffel.providerbudget_sekunden,
            "max_provider_attempts x oracle.timeout_seconds",
        ),
        ("route_limit", staffel.routengrenze_sekunden, "request_timeout_seconds"),
        (
            "solve_upper_bound",
            staffel.solve_obergrenze_sekunden,
            "max(provider budget, route limit)",
        ),
        ("rule_z_wait", staffel.long_poll_warten_sekunden, "solution_wait_seconds"),
        (
            "long_poll_route_limit",
            staffel.long_poll_routengrenze_sekunden,
            "solution_wait_seconds + long_poll_zuschlag_seconds",
        ),
        (
            "tool_window",
            staffel.tool_fenster_sekunden,
            "ELEVENLABS-TOOL-LIMITS-VERIFIED.md §2 (not configurable)",
        ),
    ]
    return {
        "manual": "docs/betrieb.md §3",
        "checkedAt": "start",
        "layers": [
            {"key": key, "seconds": seconds, "source": source} for key, seconds, source in layers
        ],
        "rows": [
            {
                "key": key,
                "startedWith": started_with[key],
                "now": now.get(key),
                "restartPending": key in now and now[key] != started_with[key],
            }
            for key in views.LADDER_KEYS
        ],
        "findings": findings,
    }


__all__ = [
    "CLIENT_REALM_PROBE_PATHS",
    "INNER_COUNTER_PROBE_PATH",
    "MANUAL_RECONSULT_QUERY",
    "MANUAL_WRONG_SECRET",
    "SECRET_HEADER_AS_WRITTEN",
    "SINGLE_RUN_MODULES",
    "AgentCredential",
    "ClientFactory",
    "Planned",
    "Target",
    "Workshop",
    "WorkshopInputError",
    "client_factory_of",
    "entry_sheet",
    "http_client_factory",
    "inner_base_url",
    "judge",
    "judge_single_run",
    "judge_stages",
    "listener_target",
    "plan_agent_routes",
    "plan_client_realm_absent",
    "plan_outside_learns_nothing",
    "plan_reconsult_call",
    "plan_webhook_call",
    "proof_agent_routes",
    "proof_client_realm_absent",
    "public_target",
    "resolve_target",
    "single_run",
    "start_reconsult",
    "start_solve",
    "time_ladder",
    "tunnel_probe",
    "webhook_probe",
]
