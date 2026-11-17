"""**Start the solve, say nothing** — `POST /api/subexercises/{subexerciseId}/prepare`.

The browser must not call `GET /get-solution/{subexerciseId}` (Invariante S). It
may say: "this subexercise is about to be discussed" (order 54 §2). The host
then starts in the background what `get-solution` would do — first the
ambiguity, then the stock, then the run — so that the solution is often there
by the time the agent asks for it.

## The property, and it is the whole of this file

> Die Antwort ist **bytegleich**, egal ob keine Lösung existiert und ein Lauf
> startet, ein Lauf schon läuft, eine Lösung (auch kuratiert) schon da ist, die
> Teilaufgabe als unklar gilt. […] Die Antwort kommt **vor** jeder Datenbank-
> oder Providerarbeit zurück, damit auch die Zeit nichts verrät.
>
> — order 54 §2, quoted, not translated

Two halves, and each is built so that it cannot know what it must not say:

1. **The answer is a constant.** `accepted_payload()` takes no argument and
   dumps a model with a single possible value (`PrepareAccepted`); it goes out
   through `antwort()`, like every client answer. Status, headers and body are
   the same bytes in every state; no line between the request and the answer
   reads anything that differs between the four states.
2. **Everything about solutions runs after the answer has left.** The work is
   a Starlette background task: `Response.__call__` sends the start and the body
   of the answer and **only then** awaits it. So the ambiguity, the stock and
   the run are asked after the last byte of the answer was handed to the server.

**The one read before the answer** is the existence of the id — §2 demands it:
"Unbekannte ID: `404` wie bei den anderen Client-Routen." It is
`Inhalte.subexercise_exists()`: the primary key and no column, the same query in
all four states. That is how "vor jeder Datenbankarbeit" is read here — before
all work that differs between the four states; an unknown id is allowed to
differ, and it says nothing about solutions.

## Module B is not changed — it is asked (order 54 §5)

"Erst Unklarheit, dann Bestand, dann Lauf" is `LoesungsModul.branch_for()` —
module B's own decision, the one the console's workshop asks as well (order
44), so there is one truth about when this host spends money. The run is
`LoesungsModul._starte_oder_finde()` — module B's own table of running solves.
That table is what makes the concurrency hold:

> Kommen `prepare` und `get-solution` gleichzeitig an, entsteht höchstens ein
> Lauf.
>
> — order 54 §2, quoted

`_starte_oder_finde()` contains no `await`, and neither does the way to it here:
`start_like_get_solution()` reads the subexercise, asks `branch_for()` and
enters the table in one uninterrupted stretch of the event loop — exactly as
`hole()` does on its way to the same table. Whoever comes second finds the run
of whoever came first. `tests/integration/test_prepare_route.py` drives both at
once, in both orders.

**The price, named:** one call of a method module B marks as private. The
alternative was a public method in `app/oracle/solver/service.py`, which §5
excludes ("Keine Änderung an Modul A, B oder C selbst"). If module B renames or
changes it, the concurrency test above turns red — it does not pass silently.

## What does *not* happen

**No long poll.** `hole()` would hold one of the long-poll places of the
subexercise (`max_concurrent_long_polls_per_user`) for up to
`solution_wait_seconds` — and the agent's own `get_solution` could find them
taken and be answered `pending` at once. Here nothing waits: the run is started
or found, and the background task ends.

**No second truth about money.** The cost cap and the rate limit apply
unchanged: the run goes through the same provider gateway as any solve, and the
route through the same rate limit as every client route (`app/main.py`). A run
the cap turns away changes nothing in the answer — it stands in the log and in
`runs`, like every refused run (`app/oracle/unpaid.py`).

**Never on the outer way.** The route spends money like the upload does. It
stands in `app/oracle/router_client.py` and therefore on `127.0.0.1` only;
the start check of the realm border sees it as a client route
(`app/aussen.py`, order 37 §5).
"""

from __future__ import annotations

import time
from typing import Any, Final

from starlette.background import BackgroundTask

from app.contracts.common import PrepareAccepted
from app.core.logging import get_logger
from app.oracle.composition import OracleModule
from app.oracle.solver.service import SolutionBranch

logger = get_logger("tih.oracle")

#: The status of the answer. `202 Accepted`: the request was taken; what becomes
#: of it is not said — "might or might not eventually be acted upon" (RFC 9110
#: §15.3.3), which is exactly true in all four states.
ACCEPTED_STATUS: Final = 202


def accepted_payload() -> dict[str, Any]:
    """**The answer.** No argument, and a model with one possible value behind it:
    there is no code path on which a request — or a state of the host — could
    shape it.
    """
    return PrepareAccepted().model_dump(mode="json", by_alias=True)


def subexercise_exists(modul: OracleModule, subexercise_id: str) -> bool:
    """The one question before the answer — see the module docstring."""
    return modul.inhalte.subexercise_exists(subexercise_id)


async def start_like_get_solution(modul: OracleModule, subexercise_id: str) -> None:
    """What `get-solution` would start — **after** the answer, and without waiting.

    An `async def` with no `await` in it, on purpose: Starlette runs a
    synchronous background function in a thread, and there the table of running
    solves would be entered from outside the event loop — the one place its
    guarantee does not reach. Here it runs on the loop, in one stretch.

    It never raises. The answer has left; an exception here would reach no
    browser, only the server's error log — so it is caught, logged without any
    value, and the request ends as it began.
    """
    beginning = time.perf_counter()
    try:
        teilaufgabe = modul.inhalte.teilaufgabe(subexercise_id)
        if teilaufgabe is None:  # gone between the answer and now
            branch_name = "gone"
        else:
            branch, _ = modul.loesungen.branch_for(teilaufgabe)
            if branch is SolutionBranch.RUN:
                # Module B's own table: starts a run, or finds the one that runs.
                modul.loesungen._starte_oder_finde(teilaufgabe)
            branch_name = branch.value
    except Exception:  # noqa: BLE001 - see the docstring: nothing may escape after the answer
        logger.warning(
            "oracle prepare failed",
            extra={
                "event": "oracle_prepare",
                "subexercise_id": subexercise_id,
                "reason": "internal_error",
            },
        )
        return
    # The operator's log may say which branch was taken — as the log of
    # `get-solution` says `ready` or `pending`. The browser learns none of it.
    logger.info(
        "oracle prepare",
        extra={
            "event": "oracle_prepare",
            "subexercise_id": subexercise_id,
            "reason": branch_name,
            "duration_ms": round((time.perf_counter() - beginning) * 1000, 1),
        },
    )


def background_for(modul: OracleModule, subexercise_id: str) -> BackgroundTask:
    """The work that runs once the answer has been sent."""
    return BackgroundTask(start_like_get_solution, modul, subexercise_id)


__all__ = [
    "ACCEPTED_STATUS",
    "accepted_payload",
    "background_for",
    "start_like_get_solution",
    "subexercise_exists",
]
