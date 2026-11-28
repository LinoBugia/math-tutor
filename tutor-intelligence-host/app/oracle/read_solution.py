"""**Agent realm.** The answer of `GET /get-solution/{subexerciseId}` and the way
it is read from the store.

The counterpart of `app/oracle/save_solution.py`: that file is the way a
solution comes **in** — the oracle sub-agent saves it through
`POST /save-solution` —, this one the way it goes **out** to the agent. The
route reads the store and answers at once. It starts no provider run, writes
no row into `runs` and waits for nothing: the host no longer solves a
subexercise itself. Modules B and C, which did, are archived at the git tag
`archive/oracle-modules-b-c`.

What lives here:

- the contract: `Loesungsstand`, `Loesungsantwort` and the literal
  `LOESUNGSTRAGENDE_FELDER`, which the client suite reads as text
  (`math-tutor-poc/scripts/spuren.ts`, both lists of contract modules);
- the decision "ambiguity first, then the store" (`stored_state()`);
- the read path with its log line `oracle_solution_read` (`read_solution()`).

**This is the only answer body of the whole host that carries solution
content.** Invariant S says: `solution_md` never reaches the browser. It crosses
the HTTP border here and nowhere else — behind the bearer secret, without CORS,
in a router no browser can address.

## The minimal rule

Every tool answer lands in the context of the conversational agent, and that
context is a budget. The question for each field is: what would the tutor do
worse without it? Five fields pass it, and the reason stands at each of them.
What deliberately does not go along: `solution_json` (the structured version
stays in the database; the tutor teaches, it does not compute on the
structure), `version` and `solCounter` (which version holds is the host's
decision), `provider`, `model` and `promptVersion` (they belong in `runs`), a
`reason` for `failed` (there is no fifth tutor behaviour), and `contract` (the
only caller is a hand-configured webhook tool that checks no contract id).

## Four states, four behaviours

```text
ready    a solution is stored                  → teach
pending  the store holds nothing yet           → ask again after retryAfterSeconds
blocked  the sheet is not legible at one place → ask the learner about that place
failed   the host could not answer             → go on without a reference solution
```

There are no more states because there are no more behaviours. `pending` means
the store holds nothing for this subexercise; its `retryAfterSeconds` comes from
the row `solution_retry_after_seconds`. A solution arrives only when the oracle
saves one, so the answer stays `pending` until then. `failed` comes only from a
request the host could not answer internally (`_failed_internally()` in
`app/oracle/router_agent.py`). Asking again after either costs nothing: every
answer of this route is a read.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from enum import StrEnum
from typing import Final

from pydantic import Field, model_validator

from app.core.errors import ErrorCode, HostError
from app.core.logging import get_logger
from app.oracle.models import LOESUNGSTRAGEND, OpaqueId, OracleModel
from app.storage.inhalte import MAX_AMBIGUITY, MAX_SOLUTION_MD, Inhalte, Loesung, Teilaufgabe

logger = get_logger("tih.oracle")

#: **Die loesungstragenden Felder dieses Moduls, ohne Import lesbar** (Auftrag 31 §5).
#:
#: Ein Literal und kein berechneter Ausdruck, und das ist der ganze Zweck: Die
#: Client-Suite laeuft in Node und liest die Vertragsmodule des Hosts als
#: **Text** (`math-tutor-poc/scripts/spuren.ts`). Ein `frozenset(markierte_felder(
#: Loesungsantwort))` waere fuer sie eine Zeile ohne Namen darin.
#:
#: Die zweite, maschinelle Form steht am Feld selbst
#: (`Field(json_schema_extra=LOESUNGSTRAGEND)`). Dass beide dasselbe sagen, ist
#: keine Disziplin, sondern eine Gleichheit in
#: `tests/contract/test_loesungstragende_felder.py`: Wer hier eine Zeile
#: vergisst, macht den Host rot — und wer ein Feld mit Loesungsstamm anlegt, ohne
#: es zu markieren, ebenfalls.
#:
#: **Es sind die Feldnamen im Code, nicht die auf der Leitung.** `solution_md`
#: heisst dort `solutionMd`; die Uebersetzung ist `alias_generator=to_camel` in
#: `app/contracts/common.py`, und die Client-Suite leitet sie selbst ab.
LOESUNGSTRAGENDE_FELDER: frozenset[str] = frozenset({"solution_md"})


class Loesungsstand(StrEnum):
    """Was der Host ueber die Loesung dieser Teilaufgabe sagen kann."""

    #: Eine Loesung liegt vor. `solutionMd` ist gesetzt.
    READY = "ready"
    #: The store holds nothing for this subexercise yet. `retryAfterSeconds` is set.
    PENDING = "pending"
    #: Die Aufgabe traegt eine blockierende Unklarheit. `ambiguity` ist gesetzt.
    BLOCKED = "blocked"
    #: The host could not answer the request internally. Waiting does not help.
    FAILED = "failed"


class Loesungsantwort(OracleModel):
    """Die Minimalantwort des Webhook-Tools `get_solution`."""

    #: **Welche** Teilaufgabe hier beantwortet wird.
    #:
    #: Ohne sie koennte ein Gespraech, das zwischen zwei Teilaufgaben eines
    #: Blattes wechselt, die Antwort der einen der anderen zuordnen — besonders
    #: leicht nach einem `pending`, wenn die Antwort erst beim zweiten Anlauf
    #: kommt. Der Tutor wuerde dann die falsche Aufgabe erklaeren.
    subexercise_id: OpaqueId

    #: Der Zustand. Ohne ihn koennte der Tutor eine ausbleibende Loesung nicht
    #: von einer verweigerten unterscheiden und wuerde entweder schweigen oder
    #: raten.
    status: Loesungsstand

    #: Die Musterloesung als Markdown. **Der Grund, warum es diese Route gibt.**
    #: Ohne sie unterrichtet der Tutor ohne Referenz und bestaetigt einen
    #: falschen Rechenweg genauso ueberzeugt wie einen richtigen.
    #:
    #: **Markiert** (Auftrag 31 §5): Dieses Feld traegt Loesungsinhalt. Die
    #: Markierung steht im JSON-Schema und deshalb auch fuer Leser, die den
    #: Feldnamen nicht kennen — heute erkennt die Client-Suite ihn am Wortstamm,
    #: und ein `reference_body` traefe sie nicht mehr.
    #:
    #: The bound is the column's own (`MAX_SOLUTION_MD`): one
    #: number for the write side and the read side.
    solution_md: str | None = Field(
        default=None,
        max_length=MAX_SOLUTION_MD,
        json_schema_extra=LOESUNGSTRAGEND,
    )

    #: Nach wie vielen Sekunden ein erneuter Abruf sinnvoll ist.
    #:
    #: Ohne diese Zahl muesste der Agent raten, wie lange er den Lernenden
    #: hinhaelt: zu kurz erzeugt eine Aufrufschleife und Kosten, zu lang eine
    #: Pause, in der ein Gespraech kippt. Sie ist die Zahl, nach der Lino den
    #: Stalling-Zweig konfiguriert (Auftrag 24).
    retry_after_seconds: float | None = Field(default=None, ge=0)

    #: Die blockierende Unklarheit im Wortlaut, den Modul A notiert hat.
    #:
    #: Ohne sie koennte der Tutor nur sagen „irgendetwas ist unklar" — und genau
    #: die eine Rueckfrage nicht stellen, die den Lernenden weiterbringt
    #: („Steht dort x hoch 2 oder x hoch 3?").
    ambiguity: str | None = Field(default=None, max_length=MAX_AMBIGUITY)

    @model_validator(mode="after")
    def _pruefe_invarianten(self) -> Loesungsantwort:
        """Zustand und Inhalt muessen zueinander passen.

        Ein `pending` mit gefuellter Loesung waere die gefaehrlichste Form der
        Unstimmigkeit: Der Tutor wartete weiter, obwohl er die Loesung schon
        haette — oder er laese eine halbe vor. Deshalb ist die Zuordnung hier
        eine **Bedingung** und nicht eine Absprache im Servicecode.
        """
        if self.status is Loesungsstand.READY and self.solution_md is None:
            raise ValueError("ready verlangt solutionMd.")
        if self.status is not Loesungsstand.READY and self.solution_md is not None:
            raise ValueError(f"{self.status.value} vertraegt keine Loesung im Koerper.")
        if self.status is Loesungsstand.PENDING and self.retry_after_seconds is None:
            raise ValueError("pending verlangt retryAfterSeconds.")
        if self.status is not Loesungsstand.PENDING and self.retry_after_seconds is not None:
            raise ValueError("retryAfterSeconds gilt nur fuer pending.")
        if self.status is Loesungsstand.BLOCKED and not self.ambiguity:
            raise ValueError("blocked verlangt die Unklarheit im Wortlaut.")
        if self.status is not Loesungsstand.BLOCKED and self.ambiguity is not None:
            raise ValueError("ambiguity gilt nur fuer blocked.")
        return self


# --- The read path ------------------------------------------------------------------


class StoredState(StrEnum):
    """What the store says about a subexercise."""

    #: The subexercise carries a blocking ambiguity. Nothing is handed out, also
    #: not a version stored earlier: the ambiguity says the sheet is not reliably
    #: legible, and that holds for an earlier version too.
    BLOCKED = "blocked"
    #: A version is stored. The youngest one holds.
    STORED = "stored"
    #: The store holds nothing for this subexercise. The answer is `pending`.
    ABSENT = "absent"


#: The row the answer `pending` takes its `retryAfterSeconds` from.
RETRY_AFTER_ROW: Final = "solution_retry_after_seconds"

#: How the read path gets the number of `retryAfterSeconds`: a call, so that the
#: row is read at the request that needs it and not at a start (Grundsatz K: a
#: changed row takes effect at the next request).
RetryAfter = Callable[[], float]


#: What the store says, and the version it holds when it holds one.
#:
#: The signatures of this file keep their parameters on the `def` line: the
#: client suite reads every `    name:` at four spaces as a field of the agent
#: contract (`fieldsOfClass`, `feldnamenAus` in `scripts/spuren.ts`), and a
#: wrapped parameter list would add parameter names to that set.
StoredLookup = tuple[StoredState, Loesung | None]


def stored_state(inhalte: Inhalte, teilaufgabe: Teilaufgabe) -> StoredLookup:
    """**Ambiguity first, then the store** — the order is a decision.

    The other way round a blocked subexercise could hand out a solution written
    earlier. The stored version comes with `STORED` only.
    """
    if teilaufgabe.ambiguity:
        return StoredState.BLOCKED, None
    vorhanden = inhalte.juengste_loesung(teilaufgabe.id)
    if vorhanden is not None:
        return StoredState.STORED, vorhanden
    return StoredState.ABSENT, None


def answer_from_store(inhalte: Inhalte, teilaufgabe: Teilaufgabe, retry_after: RetryAfter) -> (
    Loesungsantwort
):
    """The answer the store gives: `blocked`, `ready`, or `pending` when it holds nothing."""
    zustand, vorhanden = stored_state(inhalte, teilaufgabe)
    if zustand is StoredState.BLOCKED:
        return Loesungsantwort(
            subexercise_id=teilaufgabe.id,
            status=Loesungsstand.BLOCKED,
            ambiguity=teilaufgabe.ambiguity,
        )
    if vorhanden is not None:
        return Loesungsantwort(
            subexercise_id=teilaufgabe.id,
            status=Loesungsstand.READY,
            solution_md=vorhanden.solution_md,
        )
    return Loesungsantwort(
        subexercise_id=teilaufgabe.id,
        status=Loesungsstand.PENDING,
        retry_after_seconds=retry_after(),
    )


def read_solution(inhalte: Inhalte, subexercise_id: str, *, retry_after: RetryAfter) -> (
    Loesungsantwort
):
    """The answer of `GET /get-solution/{subexerciseId}`, and its one log line.

    A read and nothing else: no provider run, no row in `runs`, no waiting. An
    unknown id is a real transport error and gets the normal error envelope
    (`404`, reason `no_subexercise`). Everything else is HTTP 200: a status code
    here describes the transport, not the state of the solution.

    The line `oracle_solution_read` names the subexercise, the time taken and
    the state of the answer — never a word of the solution.
    """
    beginn = time.perf_counter()
    teilaufgabe = inhalte.teilaufgabe(subexercise_id)
    if teilaufgabe is None:
        raise HostError(ErrorCode.NOT_FOUND, {"module": "oracle", "reason": "no_subexercise"})

    antwort = answer_from_store(inhalte, teilaufgabe, retry_after)
    logger.info(
        "oracle solution read",
        extra={
            "event": "oracle_solution_read",
            "subexercise_id": teilaufgabe.id,
            "duration_ms": round((time.perf_counter() - beginn) * 1000, 1),
            "reason": antwort.status.value,
        },
    )
    return antwort
