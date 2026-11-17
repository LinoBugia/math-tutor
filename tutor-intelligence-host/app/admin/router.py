"""**Admin realm.** Every route the console has — and the one purpose each carries.

```text
GET /admin                                          betrieb       the console document
GET /admin/api/overview                             betrieb       who, which branch, which doors
GET /admin/api/state                                betrieb       what `tools.datenbank stand` says
GET /admin/api/configuration                        betrieb       every row: value, range, default
GET /admin/api/lamps                                provisorisch  the seven lamps before paying
GET /admin/api/catalog                              werkstatt     sheets, states, versions, costs
GET /admin/api/runs                                 werkstatt     latest runs; search by request id
GET /admin/api/runs/{runId}                         werkstatt     one transcript, raw answer too
GET /admin/api/subexercises/{subexerciseId}/runs    werkstatt     the runs of one subexercise
GET /admin/api/exercises/{exerciseId}/runs          werkstatt     the runs on the sheet itself

GET  /admin/api/workshop/entry-sheet                betrieb       what to enter in ElevenLabs
GET  /admin/api/workshop/time-ladder                betrieb       the time ladder of this process
POST /admin/api/workshop/proofs/agent-routes        werkstatt     proof 1 (§4.3), free calls only
POST /admin/api/workshop/proofs/client-realm-absent werkstatt     proof 2 (§4.4)
POST /admin/api/workshop/proofs/tunnel              werkstatt     both, through the public address
POST /admin/api/workshop/webhook-probe              werkstatt     get_solution; starts no run
POST /admin/api/workshop/start-solve                werkstatt     WRITES: a real solve
POST /admin/api/workshop/start-reconsult            werkstatt     WRITES: a real module C run
POST /admin/api/workshop/single-run                 werkstatt     WRITES: run-modul, replay

POST /admin/api/configuration/check                 betrieb       would this value be accepted?
POST /admin/api/configuration/set                   betrieb       SETS: one config row, checked
POST /admin/api/configuration/create-missing        betrieb       SETS: konfiguration-anlegen
GET  /admin/api/prompts                             betrieb       versions per module, the active
GET  /admin/api/prompts/{promptId}/{version}        betrieb       one version with its text
POST /admin/api/prompts/new-version                 betrieb       SETS: a new version is a new row
POST /admin/api/prompts/activate                    betrieb       SETS: back to a version
GET  /admin/api/keys                                provisorisch  origin and fingerprint per key;
                                                                  the read-aloud voice per language
POST /admin/api/keys/set                            provisorisch  SETS: a key — never readable again
POST /admin/api/keys/remove                         provisorisch  SETS: takes a stored key out

POST /admin/api/curated/create                      betrieb       SETS: a sheet no model produced
POST /admin/api/curated/roll-back                   betrieb       SETS: a NEW version, the old text
POST /admin/api/curated/set-latch                   betrieb       SETS: the palette latch of one
GET  /admin/api/curated/versions/{subexerciseId}    betrieb       the chain WITH texts, and its runs
GET  /admin/api/course-packages                     provisorisch  the packages next to the database
POST /admin/api/course-packages/export              provisorisch  writes FILES; changes no row
POST /admin/api/course-packages/import              provisorisch  SETS: every sheet, one transaction

GET  /admin/api/symbols                             betrieb       the catalog to search
GET  /admin/api/symbols/entry/{symbolId}            betrieb       one symbol: cards and speech
POST /admin/api/symbols/check                       betrieb       would this change be accepted?
POST /admin/api/symbols/set                         betrieb       SETS: one symbol, checked
```

**Every route here reads — except the ones named in `WRITING_ROUTES`.** Order 43
built the realm and the seeing; order 44 builds the running, and with it the
first routes that leave something behind. They are a **list with a reason per
entry, not a switch**: `tests/integration/test_admin_reads_only.py` still drives
every other admin route and demands an identical database fingerprint, and it
reports an entry of the list that changes nothing. Curated content came with
order 46 — as four more entries of the kind *sets*, and **no third kind**: no
admin route deletes (`app/admin/curated.py`).

**Since order 45 the exception set has two lists, by kind — not a flag**
(`RUNNING_ROUTES`, `SETTING_ROUTES`). The invariants differ: a route that *runs*
something must have needed its entry (it changed something) and stay inside its
tables; a route that *sets* something always changes something, so that half
would be trivially true and the check silently toothless. For it the other half
carries: **its tables, exactly the expected change, and a refused value changes
nothing** (`tests/integration/test_admin_setting.py`). `init` is no route and no
parameter of one.

**Running is never a `GET`** (order 44 §4): every route that sends a request or
starts a run is a `POST`. A `GET` that a prefetcher or a history entry triggers
must never start anything; `checked_writing_routes()` stops the start if a
writing route answers to anything but `POST`.

## Membership is the file

What stands in this file is admin realm — the same rule as
`app/oracle/router_agent.py`, and for the same reason: not a prefix, not a naming
convention, nothing someone has to remember. That all paths begin with `/admin`
is tidiness, not the rule. `app/main.py` derives the path set from this router
(`admin_paths()`), and from it the key check, the CORS bypass and the gate of
the third listener; `app/aussen.pruefe_realmgrenze()` holds it disjoint from
the other two realms.

## Three purposes, and they stand in the code (order 43 §4)

The console is a tool **and** the template for the admin side of the later
stages. Which route stays, which gets another door and which is thrown away is
known today only to whoever writes it — and to nobody in four months. So it
stands here, in `PURPOSES`:

| Purpose | Meaning | at stage W |
|---|---|---|
| `betrieb` | operator function: what someone sets who ships the system | stays unchanged |
| `werkstatt` | diagnosis: proofs, raw answers, transcripts | stays, gets a right in front of it |
| `provisorisch` | exists only because there is no hosting and no accounts yet | is replaced |

The three **values** are the order's own words and what the German console
shows; the identifiers are English like the rest of the code.

**After the pattern that already stands here:** `router_client.ANTWORTMODELLE`
is read by a test that demands **every** route of its router in it.
`tests/integration/test_admin_purposes.py` does the same for `PURPOSES` — and
`checked_purposes()` stops the start on top of that. A list one can forget is
none.

## Not in the schema document

`include_in_schema=False`: `/openapi.json` is answered on the inner listener and
describes every route it knows. Described there, the admin realm would be
announced to exactly the realm it must not be reachable from.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal

from fastapi import APIRouter, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.admin import console, curated, lamps, setting, symbols, views, workshop
from app.core.context import get_request_id
from app.core.errors import ErrorCode, HostError
from app.core.health import readiness
from app.core.version import HOST_VERSION

router = APIRouter(tags=["admin"], include_in_schema=False)

CONSOLE_PATH = "/admin"
OVERVIEW_PATH = "/admin/api/overview"
STATE_PATH = "/admin/api/state"
CONFIGURATION_PATH = "/admin/api/configuration"
LAMPS_PATH = "/admin/api/lamps"
CATALOG_PATH = "/admin/api/catalog"
RUNS_PATH = "/admin/api/runs"
TRANSCRIPT_PATH = "/admin/api/runs/{runId}"
SUBEXERCISE_RUNS_PATH = "/admin/api/subexercises/{subexerciseId}/runs"
SHEET_RUNS_PATH = "/admin/api/exercises/{exerciseId}/runs"

ENTRY_SHEET_PATH = "/admin/api/workshop/entry-sheet"
TIME_LADDER_PATH = "/admin/api/workshop/time-ladder"
PROOF_AGENT_ROUTES_PATH = "/admin/api/workshop/proofs/agent-routes"
PROOF_CLIENT_REALM_ABSENT_PATH = "/admin/api/workshop/proofs/client-realm-absent"
TUNNEL_PROBE_PATH = "/admin/api/workshop/proofs/tunnel"
WEBHOOK_PROBE_PATH = "/admin/api/workshop/webhook-probe"
START_SOLVE_PATH = "/admin/api/workshop/start-solve"
START_RECONSULT_PATH = "/admin/api/workshop/start-reconsult"
SINGLE_RUN_PATH = "/admin/api/workshop/single-run"

CONFIGURATION_CHECK_PATH = "/admin/api/configuration/check"
CONFIGURATION_SET_PATH = "/admin/api/configuration/set"
CONFIGURATION_CREATE_MISSING_PATH = "/admin/api/configuration/create-missing"
PROMPTS_PATH = "/admin/api/prompts"
#: Five segments, like the longest templates this realm had before — not six:
#: `tests/integration/test_aussenweg.py` holds a client route of six free
#: segments as a *near miss* of every keyed realm, and the start check said at
#: once that a sixth segment here would make it a real overlap.
PROMPT_VERSION_PATH = "/admin/api/prompts/{promptId}/{version}"
PROMPT_NEW_VERSION_PATH = "/admin/api/prompts/new-version"
PROMPT_ACTIVATE_PATH = "/admin/api/prompts/activate"
KEYS_PATH = "/admin/api/keys"
KEY_SET_PATH = "/admin/api/keys/set"
KEY_REMOVE_PATH = "/admin/api/keys/remove"

CURATED_CREATE_PATH = "/admin/api/curated/create"
CURATED_ROLL_BACK_PATH = "/admin/api/curated/roll-back"
CURATED_SET_LATCH_PATH = "/admin/api/curated/set-latch"
#: Five segments, not four: `/admin/api/curated/{subexerciseId}` would answer a
#: `GET` on `/admin/api/curated/create` as "no such subexercise" — a template
#: that swallows its siblings' names.
CURATED_VERSIONS_PATH = "/admin/api/curated/versions/{subexerciseId}"
COURSE_PACKAGES_PATH = "/admin/api/course-packages"
COURSE_PACKAGE_EXPORT_PATH = "/admin/api/course-packages/export"
COURSE_PACKAGE_IMPORT_PATH = "/admin/api/course-packages/import"

SYMBOLS_PATH = "/admin/api/symbols"
#: Five segments, for the reason `CURATED_VERSIONS_PATH` gives: a template
#: `/admin/api/symbols/{symbolId}` would answer a `GET` on `…/symbols/check` as
#: "no such symbol".
SYMBOL_ENTRY_PATH = "/admin/api/symbols/entry/{symbolId}"
SYMBOL_CHECK_PATH = "/admin/api/symbols/check"
SYMBOL_SET_PATH = "/admin/api/symbols/set"

#: Longest configuration value and longest key the console accepts as a request
#: field. Bounds of the transport; the range of a row or of a key is checked by
#: its reader (`konfiguration.py`, `keystore.py`), and that check is the one
#: that speaks.
MAX_CONFIG_KEY_LENGTH = 100
MAX_CONFIG_VALUE_LENGTH = 1000
MAX_KEY_VALUE_LENGTH = 600

#: Longest public address and longest reconsult question the workshop accepts.
MAX_ADDRESS_LENGTH = 300
MAX_QUERY_LENGTH = 2000

#: Bounds of the **transport** for curated content — generous on purpose. The
#: bounds that speak are the ones of the side that reads, checked in
#: `app/admin/curated.py` with a sentence that names the place of the finding.
MAX_CURATED_TEXT = 200_000
MAX_CURATED_SHORT = 400
MAX_CURATED_LIST = 100

#: Longest id accepted in a path or a query. The same bound the other routers use.
MAX_ID_LENGTH = 200

#: Bounds of the **transport** for a symbol change — generous on purpose, like
#: the ones for curated content. The bounds that speak are the form function's
#: (`app/storage/symbol_forms.py`), with a sentence that names the place.
MAX_SYMBOL_CLASSES = 100
MAX_SYMBOL_LOCALES = 20


class Purpose(StrEnum):
    """Why a route exists — and with that, what becomes of it at stage W."""

    #: Operator function. Stays unchanged.
    OPERATIONS = "betrieb"
    #: Diagnosis: proofs, raw answers, transcripts. Stays, gets a right in front.
    WORKSHOP = "werkstatt"
    #: Exists only because there is no hosting and no accounts yet. Is replaced.
    PROVISIONAL = "provisorisch"


class AdminRealmError(RuntimeError):
    """The purpose register does not fit the routes of this router.

    A start abort and no warning, like `AgentRealmError`: a route without a
    purpose is a route nobody decided about, and an entry without a route is a
    dead line that covers something else after the next rename.
    """


def _json(payload: object, status_code: int = 200) -> Response:
    """A JSON answer that belongs in no cache — and, like every answer of this
    realm, carries no CORS header, because nobody sets one.
    """
    return Response(
        content=json.dumps(payload, ensure_ascii=False),
        media_type="application/json",
        status_code=status_code,
        headers={"x-request-id": get_request_id(), "cache-control": "no-store"},
    )


def _tools_missing() -> HostError:
    # The reason as a code. `details` carries self-made metadata only
    # (`app/core/errors.py`); the sentence stays with the exception it came from.
    return HostError(
        ErrorCode.SERVICE_NOT_READY, {"module": "admin", "reason": "operator_tools_missing"}
    )


@router.get(CONSOLE_PATH, summary="The console document: HTML with stylesheet and script in place.")
async def console_document() -> Response:
    nonce = console.new_nonce()
    return Response(
        content=console.render(nonce),
        media_type="text/html; charset=utf-8",
        headers={
            "x-request-id": get_request_id(),
            "cache-control": "no-store",
            "content-security-policy": console.content_security_policy(nonce),
            "referrer-policy": "no-referrer",
            "x-content-type-options": "nosniff",
            "x-frame-options": "DENY",
        },
    )


@router.get(OVERVIEW_PATH, summary="Who this instance is, which branch runs, which doors exist.")
async def overview(request: Request) -> Response:
    """The header of the console — from the readiness answer and the settings.

    Ports and bind addresses are no secrets; keys never appear. The routes of
    this realm come with their purpose, so the page marks a `provisorisch`
    surface from the register and not from a second list in the script.
    """
    settings = request.app.state.settings
    answer = readiness(request.app)

    def listener(host: str, port: int | None) -> str | None:
        return None if port is None else f"{host}:{port}"

    return _json(
        {
            "instance": answer.instance.model_dump(mode="json"),
            "version": HOST_VERSION,
            "environment": answer.environment,
            "oracleBranch": answer.oracle_branch,
            "costsMoney": answer.oracle_branch != "replay",
            "agentRealm": answer.agent_realm,
            "adminRealm": answer.admin_realm,
            "listeners": {
                "inner": listener(settings.host, settings.port),
                "outer": listener(settings.public_host, settings.public_port),
                "admin": listener(settings.admin_host, settings.admin_port),
            },
            "routes": [
                {"path": path, "purpose": purpose.value}
                for path, purpose in sorted(PURPOSES.items())
            ],
        }
    )


@router.get(STATE_PATH, summary="What `python -m tools.datenbank stand` reports, verbatim.")
async def state(request: Request) -> Response:
    try:
        return _json(views.state_report(request.app.state.datenbank))
    except views.OperatorToolsMissingError as fehler:
        raise _tools_missing() from fehler


@router.get(CONFIGURATION_PATH, summary="Every config row: value, range, default. Read-only.")
async def configuration(request: Request) -> Response:
    return _json(views.configuration(request.app.state.datenbank))


@router.get(LAMPS_PATH, summary="The seven lamps, live. The first red one ends the list.")
async def seven_lamps(request: Request) -> Response:
    return _json(await lamps.evaluate(request.app))


@router.get(CATALOG_PATH, summary="Sheets, youngest first: states, versions, costs. No solution.")
async def catalog(
    request: Request,
    limit: int = Query(default=20, ge=views.MIN_LIMIT, le=views.MAX_LIMIT),
) -> Response:
    try:
        return _json(views.catalog(request.app.state.datenbank, limit=limit))
    except views.OperatorToolsMissingError as fehler:
        raise _tools_missing() from fehler


@router.get(RUNS_PATH, summary="The latest provider runs — or the runs of one request id.")
async def runs(
    request: Request,
    limit: int = Query(default=20, ge=views.MIN_LIMIT, le=views.MAX_LIMIT),
    module: Literal["a", "b", "c"] | None = Query(default=None),
    request_id: str | None = Query(
        default=None, alias="requestId", min_length=1, max_length=MAX_ID_LENGTH
    ),
) -> Response:
    """From a log line to its run: `?requestId=` takes the `request_id` of the
    line, the `x-request-id` header or `error.request_id` — all three are the
    same value. A correlation aid, not an identity (`current_request_id`).
    """
    return _json(
        views.runs(
            request.app.state.datenbank, limit=limit, module=module, request_id=request_id
        )
    )


@router.get(TRANSCRIPT_PATH, summary="One provider run in full. CONTAINS THE SOLUTION.")
async def transcript(
    request: Request,
    run_id: str = Path(alias="runId", min_length=1, max_length=MAX_ID_LENGTH),
) -> Response:
    found = views.transcript(request.app.state.datenbank, run_id)
    if found is None:
        raise HostError(ErrorCode.NOT_FOUND, {"module": "admin", "reason": "no_run"})
    return _json(found)


@router.get(SUBEXERCISE_RUNS_PATH, summary="Every run attached to one subexercise.")
async def subexercise_runs(
    request: Request,
    subexercise_id: str = Path(alias="subexerciseId", min_length=1, max_length=MAX_ID_LENGTH),
) -> Response:
    return _json(views.runs_of_subexercise(request.app.state.datenbank, subexercise_id))


@router.get(SHEET_RUNS_PATH, summary="The runs on a sheet itself: its module A run.")
async def sheet_runs(
    request: Request,
    exercise_id: str = Path(alias="exerciseId", min_length=1, max_length=MAX_ID_LENGTH),
) -> Response:
    return _json(views.runs_of_sheet(request.app.state.datenbank, exercise_id))


# --- The workshop (order 44) ----------------------------------------------------------


class _Body(BaseModel):
    """camelCase on the wire like every contract of this host; nothing unknown."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class TargetBody(_Body):
    """Where a probe goes: the outer listener of this host, or a public address."""

    target: Literal["listener", "public"] = "listener"
    public_address: str | None = Field(
        default=None, alias="publicAddress", max_length=MAX_ADDRESS_LENGTH
    )


class SubexerciseBody(TargetBody):
    subexercise_id: str = Field(alias="subexerciseId", min_length=1, max_length=MAX_ID_LENGTH)


class TunnelBody(_Body):
    public_address: str = Field(alias="publicAddress", min_length=1, max_length=MAX_ADDRESS_LENGTH)
    subexercise_id: str | None = Field(
        default=None, alias="subexerciseId", min_length=1, max_length=MAX_ID_LENGTH
    )


class StartSolveBody(SubexerciseBody):
    #: The subexercise id, typed a second time. See `workshop._starting_call()`.
    confirmation: str | None = Field(default=None, max_length=MAX_ID_LENGTH)


class StartReconsultBody(StartSolveBody):
    query: str = Field(
        default=workshop.MANUAL_RECONSULT_QUERY, min_length=1, max_length=MAX_QUERY_LENGTH
    )


class SingleRunBody(_Body):
    module: Literal["b", "c"]


def _workshop(request: Request) -> workshop.Workshop:
    return workshop.Workshop(app=request.app, request_id=get_request_id())


def _refused(fehler: workshop.WorkshopInputError) -> HostError:
    # The reason as a code, never what the caller typed (`app/core/errors.py`).
    code = ErrorCode.NOT_FOUND if fehler.reason == "no_subexercise" else ErrorCode.VALIDATION_FAILED
    return HostError(code, {"module": "admin", "reason": fehler.reason})


@router.get(ENTRY_SHEET_PATH, summary="What to enter in ElevenLabs — with this host's values.")
async def entry_sheet(request: Request) -> Response:
    return _json(workshop.entry_sheet(request.app))


@router.get(TIME_LADDER_PATH, summary="The time ladder of this process. Shown, not checked.")
async def time_ladder(request: Request) -> Response:
    return _json(workshop.time_ladder(request.app))


@router.post(PROOF_AGENT_ROUTES_PATH, summary="Proof 1 (§4.3): the agent routes answer.")
async def proof_agent_routes(request: Request, body: SubexerciseBody) -> Response:
    try:
        target = workshop.resolve_target(
            request.app.state.settings, body.target, body.public_address
        )
        return _json(
            await workshop.proof_agent_routes(_workshop(request), target, body.subexercise_id)
        )
    except workshop.WorkshopInputError as fehler:
        raise _refused(fehler) from fehler


@router.post(
    PROOF_CLIENT_REALM_ABSENT_PATH, summary="Proof 2 (§4.4): the client realm is not there."
)
async def proof_client_realm_absent(request: Request, body: TargetBody) -> Response:
    try:
        target = workshop.resolve_target(
            request.app.state.settings, body.target, body.public_address
        )
        return _json(await workshop.proof_client_realm_absent(_workshop(request), target))
    except workshop.WorkshopInputError as fehler:
        raise _refused(fehler) from fehler


@router.post(TUNNEL_PROBE_PATH, summary="The same proofs through the public address.")
async def tunnel_probe(request: Request, body: TunnelBody) -> Response:
    try:
        target = workshop.public_target(body.public_address)
        return _json(await workshop.tunnel_probe(_workshop(request), target, body.subexercise_id))
    except workshop.WorkshopInputError as fehler:
        raise _refused(fehler) from fehler


@router.post(WEBHOOK_PROBE_PATH, summary="get_solution as ElevenLabs sees it. Starts no run.")
async def webhook_probe(request: Request, body: SubexerciseBody) -> Response:
    try:
        target = workshop.resolve_target(
            request.app.state.settings, body.target, body.public_address
        )
        return _json(await workshop.webhook_probe(_workshop(request), target, body.subexercise_id))
    except workshop.WorkshopInputError as fehler:
        raise _refused(fehler) from fehler


@router.post(START_SOLVE_PATH, summary="WRITES. Starts a real solve. Needs the confirmation.")
async def start_solve(request: Request, body: StartSolveBody) -> Response:
    try:
        target = workshop.resolve_target(
            request.app.state.settings, body.target, body.public_address
        )
        return _json(
            await workshop.start_solve(
                _workshop(request), target, body.subexercise_id, body.confirmation
            )
        )
    except workshop.WorkshopInputError as fehler:
        raise _refused(fehler) from fehler


@router.post(START_RECONSULT_PATH, summary="WRITES. Starts a real module C run. Needs it too.")
async def start_reconsult(request: Request, body: StartReconsultBody) -> Response:
    try:
        target = workshop.resolve_target(
            request.app.state.settings, body.target, body.public_address
        )
        return _json(
            await workshop.start_reconsult(
                _workshop(request), target, body.subexercise_id, body.query, body.confirmation
            )
        )
    except workshop.WorkshopInputError as fehler:
        raise _refused(fehler) from fehler


@router.post(SINGLE_RUN_PATH, summary="WRITES. run-modul for B or C on the fixture. Replay.")
async def single_run(request: Request, body: SingleRunBody) -> Response:
    try:
        return _json(await workshop.single_run(_workshop(request), body.module))
    except views.OperatorToolsMissingError as fehler:
        raise _tools_missing() from fehler
    except workshop.WorkshopInputError as fehler:
        raise _refused(fehler) from fehler


# --- Setting (order 45) -----------------------------------------------------------------------
#
# No confirmation field anywhere below. In the workshop a typed id protects
# against money; here the checked range protects against a broken host, and a
# dialogue in front of it would be theatre (order 45 §2).


class EmptyBody(_Body):
    """The body of a route that takes no argument — and says so: `{}`, and
    nothing unknown. Without a model FastAPI reads no body at all, and a field
    like `"command": "init"` would be accepted by being ignored. It reached
    nothing; it is refused anyway, because "ignored" is not something a caller
    can tell from "obeyed" (found by `test_no_parameter_of_any_route_reaches_it`).
    """


class ConfigurationValueBody(_Body):
    key: str = Field(min_length=1, max_length=MAX_CONFIG_KEY_LENGTH)
    value: str = Field(max_length=MAX_CONFIG_VALUE_LENGTH)


class NewPromptVersionBody(_Body):
    prompt_id: str = Field(alias="promptId", min_length=1, max_length=MAX_ID_LENGTH)
    #: The complete prompt, byte for byte. Long on purpose (order 45 §4).
    text: str = Field(min_length=1, max_length=setting.MAX_PROMPT_CHARS)


class ActivatePromptBody(_Body):
    prompt_id: str = Field(alias="promptId", min_length=1, max_length=MAX_ID_LENGTH)
    version: int = Field(ge=1, le=1_000_000)


class KeyNameBody(_Body):
    name: str = Field(min_length=1, max_length=MAX_CONFIG_KEY_LENGTH)


class KeyValueBody(KeyNameBody):
    #: `SecretStr`: the value stands in no `repr` of this model and in no
    #: validation message — the same protection the settings give the keys.
    value: SecretStr = Field(max_length=MAX_KEY_VALUE_LENGTH)


def _turned_away(fehler: setting.SettingRefusedError) -> HostError:
    """A refusal as an answer: loud (4xx), with a code and the readers' own
    sentences. For a key those never name the value (`app/storage/keystore.py`).
    """
    code = ErrorCode.NOT_FOUND if fehler.missing else ErrorCode.VALIDATION_FAILED
    return HostError(
        code, {"module": "admin", "reason": fehler.reason, "findings": list(fehler.findings)}
    )


def _now(request: Request) -> Any:
    return request.app.state.clock.now()


@router.post(CONFIGURATION_CHECK_PATH, summary="Would this value be accepted? Writes nothing.")
async def configuration_check(request: Request, body: ConfigurationValueBody) -> Response:
    return _json(setting.check_configuration(request.app.state.datenbank, body.key, body.value))


@router.post(CONFIGURATION_SET_PATH, summary="SETS one config row. Checked first, or nothing.")
async def configuration_set(request: Request, body: ConfigurationValueBody) -> Response:
    try:
        return _json(
            setting.set_configuration(
                request.app.state.datenbank, body.key, body.value, jetzt=_now(request)
            )
        )
    except setting.SettingRefusedError as fehler:
        raise _turned_away(fehler) from fehler


@router.post(
    CONFIGURATION_CREATE_MISSING_PATH,
    summary="SETS: adds config rows that are missing, with their default. Not init.",
)
async def configuration_create_missing(request: Request, body: EmptyBody) -> Response:
    del body  # nothing in it, by its model
    return _json(setting.create_missing_rows(request.app.state.datenbank, jetzt=_now(request)))


@router.get(PROMPTS_PATH, summary="Prompt versions per module: number, time, which is active.")
async def prompts(request: Request) -> Response:
    return _json(setting.prompt_versions(request.app.state.datenbank))


@router.get(PROMPT_VERSION_PATH, summary="One prompt version with its text, for the edit field.")
async def prompt_version(
    request: Request,
    prompt_id: str = Path(alias="promptId", min_length=1, max_length=MAX_ID_LENGTH),
    version: int = Path(ge=1, le=1_000_000),
) -> Response:
    found = setting.prompt_version(request.app.state.datenbank, prompt_id, version)
    if found is None:
        raise HostError(ErrorCode.NOT_FOUND, {"module": "admin", "reason": "no_prompt_version"})
    return _json(found)


@router.post(PROMPT_NEW_VERSION_PATH, summary="SETS: a new prompt version — a new row, active.")
async def prompt_new_version(request: Request, body: NewPromptVersionBody) -> Response:
    try:
        return _json(
            setting.new_prompt_version(
                request.app.state.datenbank, body.prompt_id, body.text, jetzt=_now(request)
            )
        )
    except setting.SettingRefusedError as fehler:
        raise _turned_away(fehler) from fehler


@router.post(PROMPT_ACTIVATE_PATH, summary="SETS: switches back to an earlier prompt version.")
async def prompt_activate(request: Request, body: ActivatePromptBody) -> Response:
    try:
        return _json(
            setting.activate_prompt_version(
                request.app.state.datenbank, body.prompt_id, body.version
            )
        )
    except setting.SettingRefusedError as fehler:
        raise _turned_away(fehler) from fehler


@router.get(KEYS_PATH, summary="Per key: origin and fingerprint. Never a value.")
async def keys(request: Request) -> Response:
    """The keys — and, since order 56c, which voice reads which language.

    The voices are the agent's, and the host asks ElevenLabs for them where it
    remembers none: **one GET, reading only** — it starts no run, costs nothing
    and changes no row, like the knocks of the lamps. That is why this stays a
    `GET` and stands under the fingerprint check.
    """
    voices = await request.app.state.tutor_access.read_aloud_voices()
    return _json(setting.keys_overview(request.app, voices))


@router.post(KEY_SET_PATH, summary="SETS a key. Writable, never readable.")
async def key_set(request: Request, body: KeyValueBody) -> Response:
    try:
        return _json(
            setting.set_key(
                request.app.state.datenbank,
                body.name,
                body.value.get_secret_value(),
                jetzt=_now(request),
            )
        )
    except setting.SettingRefusedError as fehler:
        raise _turned_away(fehler) from fehler


@router.post(KEY_REMOVE_PATH, summary="SETS: takes a stored key out of the table.")
async def key_remove(request: Request, body: KeyNameBody) -> Response:
    try:
        return _json(setting.remove_key(request.app.state.datenbank, body.name))
    except setting.SettingRefusedError as fehler:
        raise _turned_away(fehler) from fehler


# --- Curated content (order 46) ---------------------------------------------------------------
#
# No confirmation field here either, and **no route that deletes**: taking a
# model revision back is a new version, and there is nothing that removes a
# sheet (order 46 §11).


class CuratedPartBody(_Body):
    label: str = Field(max_length=MAX_CURATED_SHORT)
    subexercise_md: str = Field(alias="subexerciseMd", max_length=MAX_CURATED_TEXT)
    solution_md: str = Field(alias="solutionMd", max_length=MAX_CURATED_TEXT)
    symbol_classes: list[str] = Field(
        default_factory=list, alias="symbolClasses", max_length=MAX_CURATED_LIST
    )
    symbol_classes_locked: bool = Field(default=False, alias="symbolClassesLocked")


class CuratedSheetBody(_Body):
    title: str = Field(max_length=MAX_CURATED_SHORT)
    subexercises: list[CuratedPartBody] = Field(max_length=MAX_CURATED_LIST)


class RollBackBody(_Body):
    subexercise_id: str = Field(alias="subexerciseId", min_length=1, max_length=MAX_ID_LENGTH)
    version: int = Field(ge=1, le=1_000_000)


class LatchBody(_Body):
    subexercise_id: str = Field(alias="subexerciseId", min_length=1, max_length=MAX_ID_LENGTH)
    locked: bool


class PackageNameBody(_Body):
    name: str = Field(min_length=1, max_length=MAX_CONFIG_KEY_LENGTH)


@router.post(CURATED_CREATE_PATH, summary="SETS: a curated sheet — three tables, one transaction.")
async def curated_create(request: Request, body: CuratedSheetBody) -> Response:
    try:
        return _json(
            curated.create_sheet(
                request.app.state.datenbank,
                request.app.state.id_factory,
                title=body.title,
                parts=[part.model_dump() for part in body.subexercises],
                jetzt=_now(request),
            )
        )
    except setting.SettingRefusedError as fehler:
        raise _turned_away(fehler) from fehler


@router.post(CURATED_ROLL_BACK_PATH, summary="SETS: back to a curated version — as a NEW one.")
async def curated_roll_back(request: Request, body: RollBackBody) -> Response:
    try:
        return _json(
            curated.roll_back(
                request.app.state.datenbank,
                request.app.state.id_factory,
                subexercise_id=body.subexercise_id,
                version=body.version,
                jetzt=_now(request),
            )
        )
    except setting.SettingRefusedError as fehler:
        raise _turned_away(fehler) from fehler


@router.post(CURATED_SET_LATCH_PATH, summary="SETS: the symbol palette latch of one subexercise.")
async def curated_set_latch(request: Request, body: LatchBody) -> Response:
    try:
        return _json(
            curated.set_latch(
                request.app.state.datenbank,
                subexercise_id=body.subexercise_id,
                locked=body.locked,
            )
        )
    except setting.SettingRefusedError as fehler:
        raise _turned_away(fehler) from fehler


@router.get(CURATED_VERSIONS_PATH, summary="The version chain with texts. CONTAINS THE SOLUTION.")
async def curated_versions(
    request: Request,
    subexercise_id: str = Path(alias="subexerciseId", min_length=1, max_length=MAX_ID_LENGTH),
) -> Response:
    found = curated.versions(request.app.state.datenbank, subexercise_id)
    if found is None:
        raise HostError(ErrorCode.NOT_FOUND, {"module": "admin", "reason": "no_subexercise"})
    return _json(found)


@router.get(COURSE_PACKAGES_PATH, summary="The course packages next to the database file.")
async def course_packages(request: Request) -> Response:
    return _json(curated.list_packages(request.app.state.datenbank))


@router.post(
    COURSE_PACKAGE_EXPORT_PATH, summary="Writes the curated sheets as FILES. Moves no row."
)
async def course_package_export(request: Request, body: PackageNameBody) -> Response:
    try:
        return _json(curated.export_package(request.app.state.datenbank, body.name))
    except setting.SettingRefusedError as fehler:
        raise _turned_away(fehler) from fehler


@router.post(COURSE_PACKAGE_IMPORT_PATH, summary="SETS: every sheet of a package, or none.")
async def course_package_import(request: Request, body: PackageNameBody) -> Response:
    try:
        return _json(
            curated.import_package(
                request.app.state.datenbank,
                request.app.state.id_factory,
                name=body.name,
                jetzt=_now(request),
            )
        )
    except setting.SettingRefusedError as fehler:
        raise _turned_away(fehler) from fehler


# --- The symbol catalog (order 49 §6) ---------------------------------------------------------
#
# No confirmation field: what protects the catalog is the form function, the one
# the import is checked by. And **no route that creates** a symbol or a class —
# "Struktur entsteht in der Taxonomie".


class SymbolTextsBody(_Body):
    """The typed content and the speech of a card in one language — **in the
    shape of the catalog**, which is the shape the form function judges. A
    member left out stays as it is.
    """

    content: dict[str, Any] | None = None
    speech: dict[str, Any] | None = None


class SymbolChangeBody(_Body):
    symbol_id: str = Field(alias="symbolId", min_length=1, max_length=MAX_ID_LENGTH)
    label: dict[str, str] | None = None
    #: The topic and notation classes; the stage is named apart.
    class_ids: list[str] | None = Field(
        default=None, alias="classIds", max_length=MAX_SYMBOL_CLASSES
    )
    stage_class_id: str | None = Field(
        default=None, alias="stageClassId", max_length=MAX_ID_LENGTH
    )
    #: By language. The card is not in it: the host composes it.
    texts: dict[str, SymbolTextsBody] = Field(
        default_factory=dict, max_length=MAX_SYMBOL_LOCALES
    )


@router.get(SYMBOLS_PATH, summary="The symbol catalog to search: ids, labels, classes, base signs.")
async def symbol_overview(request: Request) -> Response:
    try:
        return _json(symbols.overview(request.app.state.datenbank))
    except setting.SettingRefusedError as fehler:
        raise _turned_away(fehler) from fehler


@router.get(SYMBOL_ENTRY_PATH, summary="One symbol: labels, cards, speech, classes.")
async def symbol_entry(
    request: Request,
    symbol_id: str = Path(alias="symbolId", min_length=1, max_length=MAX_ID_LENGTH),
) -> Response:
    try:
        found = symbols.entry(request.app.state.datenbank, symbol_id)
    except setting.SettingRefusedError as fehler:
        raise _turned_away(fehler) from fehler
    if found is None:
        raise HostError(
            ErrorCode.NOT_FOUND, {"module": "admin", "reason": symbols.REASON_NO_SYMBOL}
        )
    return _json(found)


@router.post(SYMBOL_CHECK_PATH, summary="Would this symbol change be accepted? Writes nothing.")
async def symbol_check(request: Request, body: SymbolChangeBody) -> Response:
    try:
        return _json(symbols.check_symbol(request.app.state.datenbank, body.model_dump()))
    except setting.SettingRefusedError as fehler:
        raise _turned_away(fehler) from fehler


@router.post(SYMBOL_SET_PATH, summary="SETS one symbol. Checked like the import first, or nothing.")
async def symbol_set(request: Request, body: SymbolChangeBody) -> Response:
    try:
        return _json(
            symbols.set_symbol(
                request.app.state.datenbank, body.model_dump(), jetzt=_now(request)
            )
        )
    except setting.SettingRefusedError as fehler:
        raise _turned_away(fehler) from fehler


#: **The one purpose of every route of this realm** (order 43 §4).
#:
#: It stands here and not in a test, because it belongs to the router: whoever
#: adds a route sees the line that has to be filled in with it — and if not,
#: `checked_purposes()` stops the start and
#: `tests/integration/test_admin_purposes.py` turns red.
#:
#: **Why the lamps are `provisorisch`.** Four of the seven ask about the tunnel
#: set-up of a local test run: a generated agent secret, a free or a paid
#: branch on someone's laptop, and two knocks at an outer listener that exists
#: because there is no hosting. With hosting they are replaced by what the
#: platform reports.
#:
#: **Why the catalog is `werkstatt` and not `betrieb`.** It lists every sheet of
#: this host, whoever uploaded it, and what it cost. Without accounts that is
#: one person's view of their own test runs; with accounts it is a view across
#: learners and needs a right in front of it.
PURPOSES: dict[str, Purpose] = {
    CONSOLE_PATH: Purpose.OPERATIONS,
    OVERVIEW_PATH: Purpose.OPERATIONS,
    STATE_PATH: Purpose.OPERATIONS,
    CONFIGURATION_PATH: Purpose.OPERATIONS,
    LAMPS_PATH: Purpose.PROVISIONAL,
    CATALOG_PATH: Purpose.WORKSHOP,
    RUNS_PATH: Purpose.WORKSHOP,
    TRANSCRIPT_PATH: Purpose.WORKSHOP,
    SUBEXERCISE_RUNS_PATH: Purpose.WORKSHOP,
    SHEET_RUNS_PATH: Purpose.WORKSHOP,
    # Order 44 criterion 8: the sheet is `betrieb`, the probes are `werkstatt`.
    # The time ladder is `betrieb` for the reason the configuration is: it is
    # what someone looks at who sets the system up, at every stage.
    ENTRY_SHEET_PATH: Purpose.OPERATIONS,
    TIME_LADDER_PATH: Purpose.OPERATIONS,
    PROOF_AGENT_ROUTES_PATH: Purpose.WORKSHOP,
    PROOF_CLIENT_REALM_ABSENT_PATH: Purpose.WORKSHOP,
    # `ABNAHME-44` §8.2, carried out with order 46 §9: the tunnel probe exists
    # only because there is no hosting — it falls away with stage W. The two
    # proofs it repeats stay `werkstatt`; the tunnel does not.
    TUNNEL_PROBE_PATH: Purpose.PROVISIONAL,
    WEBHOOK_PROBE_PATH: Purpose.WORKSHOP,
    START_SOLVE_PATH: Purpose.WORKSHOP,
    START_RECONSULT_PATH: Purpose.WORKSHOP,
    SINGLE_RUN_PATH: Purpose.WORKSHOP,
    # Order 45. Configuration and prompts are what someone sets who ships the
    # system — `betrieb`, at every stage. The keys are `provisorisch`, and that
    # is the architecture's own word for them: "Schlüssel in der Datenbank"
    # exists only because there is no hosting that injects secrets
    # (`ADMIN-KONSOLE-UND-INSTANZEN-2026-09-21.md` §3).
    CONFIGURATION_CHECK_PATH: Purpose.OPERATIONS,
    CONFIGURATION_SET_PATH: Purpose.OPERATIONS,
    CONFIGURATION_CREATE_MISSING_PATH: Purpose.OPERATIONS,
    PROMPTS_PATH: Purpose.OPERATIONS,
    PROMPT_VERSION_PATH: Purpose.OPERATIONS,
    PROMPT_NEW_VERSION_PATH: Purpose.OPERATIONS,
    PROMPT_ACTIVATE_PATH: Purpose.OPERATIONS,
    KEYS_PATH: Purpose.PROVISIONAL,
    KEY_SET_PATH: Purpose.PROVISIONAL,
    KEY_REMOVE_PATH: Purpose.PROVISIONAL,
    # Order 46. Curated content is what someone lays down who ships a course —
    # `betrieb`. The course package **as a directory next to the database** is
    # `provisorisch`: a click that writes files on the host's own disk works
    # because operator and host share a machine. With hosting it becomes an
    # upload and a download; the **format** stays, this door does not.
    CURATED_CREATE_PATH: Purpose.OPERATIONS,
    CURATED_ROLL_BACK_PATH: Purpose.OPERATIONS,
    CURATED_SET_LATCH_PATH: Purpose.OPERATIONS,
    CURATED_VERSIONS_PATH: Purpose.OPERATIONS,
    COURSE_PACKAGES_PATH: Purpose.PROVISIONAL,
    COURSE_PACKAGE_EXPORT_PATH: Purpose.PROVISIONAL,
    COURSE_PACKAGE_IMPORT_PATH: Purpose.PROVISIONAL,
    # Order 49. The catalog is what someone maintains who ships a course — the
    # texts a learner reads on a card, which classes a symbol stands in, which
    # signs every task shows. `betrieb`, at every stage: nothing about it hangs
    # on the missing hosting.
    SYMBOLS_PATH: Purpose.OPERATIONS,
    SYMBOL_ENTRY_PATH: Purpose.OPERATIONS,
    SYMBOL_CHECK_PATH: Purpose.OPERATIONS,
    SYMBOL_SET_PATH: Purpose.OPERATIONS,
}


@dataclass(frozen=True)
class WritingRoute:
    """One entry of the exception set: why the route writes, and **where**."""

    #: Why this cannot be done without leaving something behind.
    reason: str
    #: The tables it may touch. The check holds the route to them: a route that
    #: changes a table it does not name is as red as one that changes none.
    tables: frozenset[str]


#: **The admin routes that run something and thereby change the database —
#: named, with a reason each** (order 44 §4). The first of the two lists of the
#: exception set; the second, `SETTING_ROUTES`, follows below (order 45).
#: Everything named in neither reads, and
#: `tests/integration/test_admin_reads_only.py` holds it to that.
#:
#: **A list of routes, not a switch.** There is no flag that turns the
#: fingerprint check off, and no route that writes "when asked to": the webhook
#: probe on a *solved* subexercise changes nothing, so it is a route of its own
#: (`WEBHOOK_PROBE_PATH`) and stands **under** the check, not here.
#:
#: **Narrow in both directions.** The check drives every entry and reports one
#: that changes nothing — it would stand here without needing to — and one that
#: changes a table it does not name.
#:
#: **Three entries where order 44 §4 names two.** The order lists the webhook
#: probe on an unsolved subexercise and the single run. Proof 1 of the manual
#: (§4.3) also sends `POST /reconsult` — and on a *solved* subexercise, which is
#: what the manual's sample sheet is, that starts a module C run: a `runs` row
#: in every branch, money in `anthropic`. It cannot be sent without leaving that
#: behind, so it cannot be a button without an entry. Reported to the architect
#: as the first finding of the order's report.
RUNNING_ROUTES: dict[str, WritingRoute] = {
    START_SOLVE_PATH: WritingRoute(
        reason=(
            "GET /get-solution/{subexerciseId} on a subexercise without a solution IS a "
            "solve: a `runs` row per attempt, a `solutions` version, and the version "
            "counter and symbol palette of the subexercise. A way that left nothing "
            "behind would not be the way ElevenLabs takes."
        ),
        tables=frozenset({"runs", "solutions", "subexercises"}),
    ),
    START_RECONSULT_PATH: WritingRoute(
        reason=(
            "POST /reconsult on a subexercise with a solution IS a module C run: a `runs` "
            "row per attempt, and a new `solutions` version when the run revises the "
            "solution. Proof 1 of the manual (§4.3) sends exactly this."
        ),
        tables=frozenset({"runs", "solutions", "subexercises"}),
    ),
    SINGLE_RUN_PATH: WritingRoute(
        reason=(
            "`run-modul` writes its transcript into the same `runs` table as operation "
            "(report 25a §14.2), and counts against the same cost cap through it. A "
            "single run without a row would be a second, unrecorded way to the provider."
        ),
        tables=frozenset({"runs"}),
    ),
}

#: **The admin routes that set something — named, with a reason and the tables
#: each** (order 45 §2). The second list of the exception set, by **kind**:
#:
#: > Wächst die Liste über etwa sechs Einträge, teile sie nach **Art** in zwei
#: > Listen (*führt aus* / *setzt*) — **nicht** per Flag. Die Invarianten sind
#: > verschieden, und ein Flag ist genau der Schalter, den 44 nicht wollte.
#: >
#: > — order 45 §2, quoted
#:
#: What a route is held to follows from the list it stands in, not from a field
#: of its entry. For these six, `tests/integration/test_admin_setting.py` holds:
#:
#: 1. **The tables.** A route that names `config` touches `config` and nothing
#:    else — not `prompts`, not `secrets`, not `runs`.
#: 2. **Exactly the expected change.** Value X set → the row carries X, and **no
#:    other row moved** — of any table, the named one included.
#: 3. **A refused value changes nothing.** Loud refusal, identical fingerprint.
#:    Grundsatz K as a fingerprint.
#:
#: **What is not held for them: "it changed something".** That half carries the
#: list above; here it is trivially true for four of the six and legitimately
#: false for one (`create-missing` on a complete table adds no row). Holding it
#: would make the check look stricter and say nothing.
#:
#: **The key routes name a table.** Order 45 §2 expects "Eine Schlüsselroute
#: **keine**"; §5 of the same order and `ADMIN-KONSOLE-UND-INSTANZEN` §4 put the
#: keys into the database file. The fingerprint reads `sqlite_master`, so where
#: they stand **is** a table — and an entry that wrote into the file while naming
#: none would be exactly the blind spot this list exists against. Reported to
#: the architect as the first finding of the report to order 45.
SETTING_ROUTES: dict[str, WritingRoute] = {
    CONFIGURATION_SET_PATH: WritingRoute(
        reason=(
            "Setting a configuration row IS a changed row: the value and its time stamp, "
            "through konfiguration.setze() — the function of `konfiguration-setzen`. The "
            "value is judged as a candidate first; a refused one never reaches the table."
        ),
        tables=frozenset({"config"}),
    ),
    CONFIGURATION_CREATE_MISSING_PATH: WritingRoute(
        reason=(
            "`konfiguration-anlegen`: after a new release that brings a new row, the row has "
            "to come into being, with its default, through lege_vorgaben_an(). Existing "
            "rows keep value and bounds. This is not `init`, which would play the prompt "
            "files back over a version tuned in operation."
        ),
        tables=frozenset({"config"}),
    ),
    PROMPT_NEW_VERSION_PATH: WritingRoute(
        reason=(
            "A new prompt version IS a new row (Grundsatz K: the complete text, never a "
            "template), and activating it clears the flag of the version that ran before "
            "— Promptspeicher.schreibe_fassung(), the function of `prompts-import`."
        ),
        tables=frozenset({"prompts"}),
    ),
    PROMPT_ACTIVATE_PATH: WritingRoute(
        reason=(
            "Switching back to an earlier version moves the active flag between two rows "
            "of one module — Promptspeicher.aktiviere(). A tuning surface without a way "
            "back is not used (order 45 §4)."
        ),
        tables=frozenset({"prompts"}),
    ),
    KEY_SET_PATH: WritingRoute(
        reason=(
            "A key entered in the console has to stand somewhere the next start finds it: "
            "one row of `secrets` (migration step 6), written after its range was checked. "
            "Never `config`: a config row is shown, a key never is."
        ),
        tables=frozenset({"secrets"}),
    ),
    KEY_REMOVE_PATH: WritingRoute(
        reason=(
            "A store nobody can look into needs a way to take a key out again — one that "
            "moved into the environment, or one entered by mistake — or it stays in the "
            "file for ever. One row of `secrets` less."
        ),
        tables=frozenset({"secrets"}),
    ),
    # --- Order 46: curated content. Four entries of the kind *sets*; what they are
    # held to is stretched in two places, as the handover of report 45 says:
    #
    # 1. **The host assigns ids and time stamps**, so the expected change is a
    #    function `(before, answer) -> change`, not a fixed value.
    # 2. **An entry names up to three tables**, and "a refused value changes
    #    nothing" becomes "a refused sheet leaves no half sheet": one transaction
    #    per route, shown with the row changes and not with a fingerprint alone.
    #
    # **None of them deletes.** A route that took something away would reach,
    # through cascades, tables its entry does not name — a third kind. There are
    # two (order 46 §7.3).
    CURATED_CREATE_PATH: WritingRoute(
        reason=(
            "A curated sheet IS rows: the exercise, its subexercises, and per subexercise "
            "one version with origin `curated` — Inhalte.create_curated_exercises(), one "
            "transaction. No `runs` row: no model ran, and a row would make a typed "
            "solution look like a run that cost nothing."
        ),
        tables=frozenset({"exercises", "subexercises", "solutions"}),
    ),
    CURATED_ROLL_BACK_PATH: WritingRoute(
        reason=(
            "Taking a model revision back IS a new version with the old text and origin "
            "`curated` — Inhalte.roll_back_to_curated(): one `solutions` row more and the "
            "version counter of the subexercise. Nothing is deleted; the revision stays "
            "in the chain with the run that caused it."
        ),
        tables=frozenset({"solutions", "subexercises"}),
    ),
    CURATED_SET_LATCH_PATH: WritingRoute(
        reason=(
            "The latch of the symbol palette is per subexercise, so it stands at the "
            "subexercise: one column of one row — Inhalte.set_symbol_latch(). A global "
            "switch in `config` would restrict every sheet for the sake of one."
        ),
        tables=frozenset({"subexercises"}),
    ),
    COURSE_PACKAGE_IMPORT_PATH: WritingRoute(
        reason=(
            "Importing a course package IS laying its sheets down — the same function as "
            "the route for one sheet, for all sheets in ONE transaction: a package that "
            "fails in its last sheet leaves none behind. The export is not named here: it writes "
            "files and moves no row, so it stands under the fingerprint check."
        ),
        tables=frozenset({"exercises", "subexercises", "solutions"}),
    ),
    # --- Order 49: one entry of the kind *sets*. It names three tables because a
    # symbol is cut into three (migration step 10): the row of the symbol with
    # its label, its stage and the mark of the change; its memberships; its
    # cards. A change of a label moves one row of the first and nothing of the
    # other two — "exactly the expected change" is held row by row.
    SYMBOL_SET_PATH: WritingRoute(
        reason=(
            "A changed symbol IS changed rows: the label, the stage and the mark "
            "`edited_at` at the symbol, its memberships, its cards per language — "
            "symbol_catalog.set_symbol_checked(), judged by the function the import is "
            "judged by, in one transaction. A refused change never reaches a row; a change "
            "that moves nothing leaves no mark."
        ),
        tables=frozenset({"symbols", "symbol_class_members", "symbol_explanations"}),
    ),
}

#: **Everything that writes — the two lists together, derived.** What the
#: read-only check takes out of its fingerprint run, and what
#: `checked_writing_routes()` holds to `POST`. Not a third list: a route is in it
#: because it stands in one of the two above, and `checked_writing_routes()`
#: stops the start if it stands in both.
WRITING_ROUTES: dict[str, WritingRoute] = {**RUNNING_ROUTES, **SETTING_ROUTES}


def route_methods() -> dict[str, frozenset[str]]:
    """The methods every route template of this router answers to."""
    found: dict[str, set[str]] = {}
    for route in router.routes:
        found.setdefault(str(getattr(route, "path", "")), set()).update(
            getattr(route, "methods", None) or ()
        )
    return {path: frozenset(methods) for path, methods in found.items()}


def checked_writing_routes(
    methods: Mapping[str, Iterable[str]] | None = None,
    writing: Mapping[str, Any] | None = None,
) -> dict[str, WritingRoute]:
    """The exception set — or a start abort if it does not fit the routes.

    1. **Every entry names a route of this router.** A dead entry covers
       something else after the next rename.
    2. **Every entry carries a reason and its tables.** An entry without them is
       a line, not a decision.
    3. **Every entry answers to `POST` and to nothing else** (order 44 §4.4). A
       `GET` is what a prefetcher sends, and a history entry, and a crawler.

    What this cannot check is whether an entry *needs* to stand here — that
    takes a database, and `tests/integration/test_admin_reads_only.py` has one.

    The arguments exist for the proof that the checks can turn red; the host
    calls it without any.
    """
    methods = route_methods() if methods is None else methods
    if writing is None:
        both = sorted(set(RUNNING_ROUTES) & set(SETTING_ROUTES))
        if both:
            raise AdminRealmError(
                f"Routes that stand in RUNNING_ROUTES and in SETTING_ROUTES: {both}. The "
                f"list a route stands in decides what it is held to; in both it would be "
                f"held to neither."
            )
        writing = WRITING_ROUTES
    ghosts = sorted(set(writing) - set(methods))
    if ghosts:
        raise AdminRealmError(
            f"WRITING_ROUTES names paths this router does not have: {ghosts}. Known are: "
            f"{sorted(methods)}."
        )
    unexplained = sorted(
        path
        for path, entry in writing.items()
        if not isinstance(entry, WritingRoute) or not entry.reason.strip() or not entry.tables
    )
    if unexplained:
        raise AdminRealmError(
            f"WRITING_ROUTES carries entries without a reason or without tables: "
            f"{unexplained}. An exception from 'the console changes nothing' is a decision "
            f"and carries it."
        )
    not_post = sorted(path for path in writing if frozenset(methods[path]) != {"POST"})
    if not_post:
        raise AdminRealmError(
            f"Writing admin routes that answer to something other than POST: "
            f"{[(path, sorted(methods[path])) for path in not_post]}. Running is never a "
            f"GET: a prefetcher or a history entry must not start a run."
        )
    return dict(writing)


def admin_paths() -> frozenset[str]:
    """Every route template of this router — **derived, not maintained**.

    The ground set of the key check, the CORS bypass and the gate of the third
    listener. There are no exceptions: a route of this realm without the key is
    not an admin route.
    """
    return frozenset(str(getattr(route, "path", "")) for route in router.routes)


def checked_purposes(
    paths: frozenset[str] | None = None, purposes: dict[str, Purpose] | None = None
) -> dict[str, Purpose]:
    """The register — or a start abort if it does not fit the routes.

    Two checks, both in the direction that matters and in the other one:

    1. **Every route carries a purpose.** A route without one is a route nobody
       decided about.
    2. **Every entry names a route, and a purpose from the three.** An entry
       that points at nothing covers something else after the next rename.

    The arguments exist for the proof that both checks can turn red; the host
    calls it without any.
    """
    paths = admin_paths() if paths is None else paths
    purposes = PURPOSES if purposes is None else purposes
    without = sorted(paths - set(purposes))
    if without:
        raise AdminRealmError(
            f"Admin routes without a purpose: {without}. Every route of "
            f"app/admin/router.py carries exactly one of "
            f"{[purpose.value for purpose in Purpose]} in PURPOSES."
        )
    ghosts = sorted(set(purposes) - paths)
    if ghosts:
        raise AdminRealmError(
            f"PURPOSES names paths this router does not have: {ghosts}. Known are: "
            f"{sorted(paths)}."
        )
    foreign = sorted(path for path, purpose in purposes.items() if not isinstance(purpose, Purpose))
    if foreign:
        raise AdminRealmError(f"PURPOSES carries something that is no Purpose for: {foreign}.")
    return dict(purposes)


__all__ = [
    "CATALOG_PATH",
    "CONFIGURATION_CHECK_PATH",
    "CONFIGURATION_CREATE_MISSING_PATH",
    "CONFIGURATION_PATH",
    "CONFIGURATION_SET_PATH",
    "CONSOLE_PATH",
    "COURSE_PACKAGES_PATH",
    "COURSE_PACKAGE_EXPORT_PATH",
    "COURSE_PACKAGE_IMPORT_PATH",
    "CURATED_CREATE_PATH",
    "CURATED_ROLL_BACK_PATH",
    "CURATED_SET_LATCH_PATH",
    "CURATED_VERSIONS_PATH",
    "ENTRY_SHEET_PATH",
    "KEYS_PATH",
    "KEY_REMOVE_PATH",
    "KEY_SET_PATH",
    "LAMPS_PATH",
    "OVERVIEW_PATH",
    "PROMPTS_PATH",
    "PROMPT_ACTIVATE_PATH",
    "PROMPT_NEW_VERSION_PATH",
    "PROMPT_VERSION_PATH",
    "PROOF_AGENT_ROUTES_PATH",
    "PROOF_CLIENT_REALM_ABSENT_PATH",
    "PURPOSES",
    "RUNNING_ROUTES",
    "RUNS_PATH",
    "SETTING_ROUTES",
    "SHEET_RUNS_PATH",
    "SINGLE_RUN_PATH",
    "START_RECONSULT_PATH",
    "START_SOLVE_PATH",
    "STATE_PATH",
    "SUBEXERCISE_RUNS_PATH",
    "SYMBOLS_PATH",
    "SYMBOL_CHECK_PATH",
    "SYMBOL_ENTRY_PATH",
    "SYMBOL_SET_PATH",
    "TIME_LADDER_PATH",
    "TRANSCRIPT_PATH",
    "TUNNEL_PROBE_PATH",
    "WEBHOOK_PROBE_PATH",
    "WRITING_ROUTES",
    "AdminRealmError",
    "Purpose",
    "WritingRoute",
    "admin_paths",
    "checked_purposes",
    "checked_writing_routes",
    "route_methods",
    "router",
]
