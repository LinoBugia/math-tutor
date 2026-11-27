"""**The agent's way back** — `POST /save-solution` and `GET /symbol-classes` (order W1-02).

```text
GET  /symbol-classes    the class list the oracle may name, one line per class
POST /save-solution     the oracle's solution, with the classes it needs
```

Since wave 1 the oracle runs as a sub-agent on the agent platform. It reads
the subexercise from a bound variable, solves it, and hands the solution back
to this host — which decides which solution is in effect and keeps
the id of the sub-conversation. `GET /get-solution/{subexerciseId}` then delivers
what was saved; its code is not touched by this order.

Both routes live in `app/oracle/router_agent.py` and are therefore agent realm:
behind the shared secret, without CORS, under the same rate limit, and on the
outer listener. This file holds what they say on the wire and the write path
behind them.

## What the platform sends, and why the contract is strict anyway

The platform sends exactly the fields of the tool's schema, as strings, in the
order of the schema (measured in spike W0-03). An unknown field is refused with 422, as
at every route of this host: a tool configured differently from this contract is
a finding, not something to guess around.

**A refusal reaches nobody.** The sub-agent ends with "success" whatever the tool
answered, and the parent conversation learns nothing (spike W0-03). The one
record of a save is the log line this file writes (`_log`); the one proof that it
worked is that `get-solution` answers `ready` afterwards.

## The symbol classes

The oracle takes over what modules B and C did, including the palette: it reads
the class list (`GET /symbol-classes`, the same classes and labels module B gets
in its class block) and names the classes its solution needs when it saves. The
host checks them against the known ones as module B does — unknown ones are
thrown away and counted, at most `MAX_SAVED_CLASSES` are kept — and adds what is
left through `Inhalte.extend_symbol_classes()`, where the operator's latch holds.

**After the version, not before** — the solution is the result, the palette its
side effect (the same order as in module B). A failure while extending the
palette leaves the version written and the answer `saved`; the log line says
what failed, by the type of the exception.

## Nothing of the text in a log

The log line carries lengths, counts, codes and two ids. The text itself never:
not on success, not on a refused request (the validation handler names location
and type of a defect, never the value), and not on a failure in the write path —
that one is answered with the plain error envelope, and the exception is named by
its type only. A message could quote what it failed on.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pydantic import Field, field_validator

from app.core.context import get_request_id
from app.core.errors import ErrorCode, HostError
from app.core.ids import Clock, IdFactory
from app.core.logging import get_logger
from app.oracle.limits import MAX_ID_LENGTH
from app.oracle.models import LOESUNGSTRAGEND, OpaqueId, OracleModel
from app.storage.inhalte import (
    MAX_SOLUTION_MD,
    MAX_SUBEXERCISE_CLASSES,
    AgentSave,
    AgentSaveOutcome,
    Inhalte,
    InhaltNichtGefundenError,
)
from app.storage.symbolstammdaten import Symbolstammdaten

logger = get_logger("tih.oracle")

#: The prefix of the id a saved version gets — the same as for every version.
VERSION_ID_PREFIX = "sol"

#: The event of the one log line per save.
SAVE_EVENT = "oracle_save_solution"

#: Most classes one save may add to a palette — **module B's number**
#: (`MAX_SYMBOLKLASSEN` in `app/oracle/solver/modellausgabe.py`, "what one model
#: run may add"). The oracle takes over module B's abilities, and
#: this is one of them. Written out here and not imported: module B is archived
#: in order W1-04, and this path must not go with it.
#: `tests/oracle/test_save_solution.py` holds the two numbers equal while both
#: exist.
MAX_SAVED_CLASSES = 8

#: The pattern of a sub-conversation id: letters, digits, `_` and `-`.
#:
#: The platform's ids look like `invk_…` (spike W0-03). The pattern is wider
#: than that on purpose — the host keeps the id, it does not parse it — and
#: narrow enough that nothing but an id fits: no space, no line break, no markup.
#: The length is the bound of every opaque id of this host.
SUB_CONVERSATION_ID_PATTERN = rf"^[A-Za-z0-9_-]{{1,{MAX_ID_LENGTH}}}$"

#: The fields of this module that carry solution content (order 31 §5), readable
#: without an import. `solution_md` is the field of the **request**: what the
#: oracle hands in is the solution, and the client must never name it.
LOESUNGSTRAGENDE_FELDER: frozenset[str] = frozenset({"solution_md"})


class SaveSolutionRequest(OracleModel):
    """The body of `POST /save-solution` — flat, camelCase, no unknown field."""

    #: Which subexercise this solution is for — the same bound as the path
    #: parameter of `get-solution`.
    subexercise_id: OpaqueId

    #: The solution as Markdown. Not empty and not blank; over `MAX_SOLUTION_MD`
    #: characters it is cut with a visible mark, like module B's output — a cut
    #: solution is still the solution, a refused one would be lost.
    solution_md: str = Field(min_length=1, json_schema_extra=LOESUNGSTRAGEND)

    #: The id of the sub-conversation that saves (`system__conversation_id` in
    #: the sub-agent). It makes a repeated request recognizable.
    sub_conversation_id: str = Field(pattern=SUB_CONVERSATION_ID_PATTERN)

    #: The classes the solution needs, by id. Optional: absent or empty leaves
    #: the palette as it is. Bounded in count and length; what is not known is
    #: thrown away, not refused.
    symbol_classes: list[OpaqueId] | None = Field(
        default=None, max_length=MAX_SUBEXERCISE_CLASSES
    )

    @field_validator("solution_md")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        """Blank is empty: a solution of spaces and line breaks teaches nothing."""
        if not value.strip():
            raise ValueError("solutionMd is blank.")
        return value


class SaveStatus(StrEnum):
    """The two answers of a save."""

    #: The solution stands as a version — just written, or written by the same
    #: request before (a repetition).
    SAVED = "saved"
    #: A curated version is in effect and stays; nothing was written.
    KEPT = "kept"


class SaveSolutionResponse(OracleModel):
    """The answer of `POST /save-solution`. **Never any text of the solution.**"""

    #: Which subexercise the answer is about.
    subexercise_id: OpaqueId
    #: What became of the save.
    status: SaveStatus


class SymbolClassList(OracleModel):
    """The answer of `GET /symbol-classes` — **one flat field**.

    A string and not a list of objects: the platform assigns a field of the
    answer to a dynamic variable, and a variable holds a string. One line per
    class, `<id>: <label>`, in the language and the order of module B's class
    block.
    """

    #: The class list as lines of Markdown.
    symbol_classes_md: str = Field(min_length=1)


@dataclass(frozen=True)
class ClassCheck:
    """What the check made of the classes of one save."""

    #: Known, without repetition, at most `MAX_SAVED_CLASSES` — in the order sent.
    accepted: tuple[str, ...]
    #: Thrown away: unknown, or over the cap.
    dropped: int


def check_classes(wanted: Sequence[str], known: frozenset[str]) -> ClassCheck:
    """Module B's check of a class list, for a list the oracle sent.

    A repeated id counts once; an unknown id is dropped; past the cap the rest
    is dropped. Nothing is refused here — a class the oracle invented must not
    cost the solution it came with.
    """
    accepted: list[str] = []
    dropped = 0
    for klasse in dict.fromkeys(wanted):
        if klasse in known and len(accepted) < MAX_SAVED_CLASSES:
            accepted.append(klasse)
        else:
            dropped += 1
    return ClassCheck(accepted=tuple(accepted), dropped=dropped)


def class_lines(stammdaten: Symbolstammdaten, sprache: str) -> str:
    """The class block of module B as lines: `<id>: <label>`, in its order."""
    return "\n".join(f"{entry.id}: {entry.label}" for entry in stammdaten.klassenblock(sprache))


class AgentSaves:
    """The write path behind `POST /save-solution`, and the class list beside it."""

    def __init__(
        self,
        *,
        inhalte: Inhalte,
        stammdaten: Symbolstammdaten,
        ids: IdFactory,
        clock: Clock,
        sprache: str,
        may_revise_curated: Callable[[], bool],
    ) -> None:
        self._inhalte = inhalte
        self._stammdaten = stammdaten
        self._ids = ids
        self._clock = clock
        self._sprache = sprache
        self._may_revise_curated = may_revise_curated

    def symbol_classes(self) -> SymbolClassList:
        """The classes module B gets in its class block, as one string."""
        return SymbolClassList(symbol_classes_md=class_lines(self._stammdaten, self._sprache))

    def save(self, anfrage: SaveSolutionRequest) -> SaveSolutionResponse:
        """One save: the version by the rule of §6.2, then the palette, then one log line.

        `HostError(NOT_FOUND)` for an unknown subexercise, `HostError(INTERNAL_ERROR)`
        for anything else that breaks the write — both without a word of the
        text, and both after the log line.
        """
        line: dict[str, Any] = {
            "subexercise_id": anfrage.subexercise_id,
            "sub_conversation_id": anfrage.sub_conversation_id,
            "char_count": len(anfrage.solution_md),
            "truncated": len(anfrage.solution_md) > MAX_SOLUTION_MD,
        }
        try:
            written = self._inhalte.save_agent_version(
                loesung_id=self._ids.new_id(VERSION_ID_PREFIX),
                teilaufgabe_id=anfrage.subexercise_id,
                solution_md=anfrage.solution_md,
                sub_conversation_id=anfrage.sub_conversation_id,
                jetzt=self._clock.now(),
                may_revise_curated=self._may_revise_curated,
            )
        except InhaltNichtGefundenError:
            _log(logging.INFO, line, outcome="not_found")
            raise HostError(
                ErrorCode.NOT_FOUND, {"module": "oracle", "reason": "no_subexercise"}
            ) from None
        except Exception as failure:  # noqa: BLE001 - answered below, by type only
            _log(
                logging.ERROR,
                line,
                outcome="failed",
                reason=type(failure).__name__,
                error_code=ErrorCode.INTERNAL_ERROR.value,
            )
            raise HostError(ErrorCode.INTERNAL_ERROR) from None

        line.update(self._palette(anfrage, written))
        _log(logging.INFO, line, outcome=written.outcome.value, version=written.version)
        return SaveSolutionResponse(
            subexercise_id=anfrage.subexercise_id,
            status=SaveStatus.KEPT
            if written.outcome is AgentSaveOutcome.CURATED_KEPT
            else SaveStatus.SAVED,
        )

    def _palette(self, anfrage: SaveSolutionRequest, written: AgentSave) -> dict[str, Any]:
        """Checks the classes, and adds them to the palette **only** for a new version.

        A repetition changes nothing, a kept curated version keeps its palette
        too (§6.2). The counts are reported for every outcome: what the oracle
        sent, and what the check made of it.
        """
        counts: dict[str, Any] = {
            "accepted_class_count": 0,
            "dropped_class_count": 0,
            "refused_class_count": 0,
        }
        if not anfrage.symbol_classes:
            return counts
        try:
            known = frozenset(entry.id for entry in self._stammdaten.klassenblock(self._sprache))
            geprueft = check_classes(anfrage.symbol_classes, known)
            counts["accepted_class_count"] = len(geprueft.accepted)
            counts["dropped_class_count"] = geprueft.dropped
            if written.outcome is AgentSaveOutcome.SAVED and geprueft.accepted:
                palette = self._inhalte.extend_symbol_classes(
                    anfrage.subexercise_id, geprueft.accepted
                )
                counts["refused_class_count"] = len(palette.refused)
        except Exception as failure:  # noqa: BLE001 - the version stands; see the module head
            counts["reason"] = f"palette_failed:{type(failure).__name__}"
        return counts


def _log(level: int, line: dict[str, Any], **fields: Any) -> None:
    """The one line per save — fields of `SAFE_FIELDS` only, never the text."""
    logger.log(
        level,
        "save-solution",
        extra={"event": SAVE_EVENT, "request_id": get_request_id(), **line, **fields},
    )
