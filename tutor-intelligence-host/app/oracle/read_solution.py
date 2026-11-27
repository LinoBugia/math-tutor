"""**Agent realm.** The answer of `GET /get-solution/{subexerciseId}` and the way
it is read from the store.

The counterpart of `app/oracle/save_solution.py`: that file is the way a
solution comes **in**, this one the way it goes **out** to the agent. Both lie
outside module B, so that the read contract and the read path stay when module
B goes. Until then module B calls the read path below and adds the one thing
only it does: a run, when the store holds nothing (`when_absent`).

What lives here:

- the contract: `Loesungsstand`, `Loesungsantwort` and the literal
  `LOESUNGSTRAGENDE_FELDER`, which the client suite reads as text
  (`math-tutor-poc/scripts/spuren.ts`, both lists of contract modules);
- the decision "ambiguity first, then the store" (`stored_state()`), which
  module B's preview for the admin workshop asks as well;
- the read path with its log line `oracle_solution_read` (`read_solution()`).

What follows is the description of the contract as it stood in
`app/oracle/solver/contracts.py`, moved with it unchanged:

---

Die Antwort von `GET /get-solution/{subexerciseId}` — **Agent-Realm**.

> **Dies ist der einzige Antwortkoerper des ganzen Hosts, der Loesungsinhalt
> traegt.** Invariante S sagt: `solution_md` erreicht den Browser nie. Diese
> Datei ist die eine Stelle, an der er die HTTP-Grenze ueberschreitet — und sie
> liegt hinter dem Bearer-Secret, ohne CORS, in einem Router, den kein Browser
> ansprechen kann.

## Die Minimalregel, angewendet (Redesign §7, Auftrag 29 §5)

Jede Toolantwort landet im Kontext des Gespraechsagenten, und dieser Kontext ist
ein Budget: Jede unnoetige Zeile darin verdraengt Didaktik. Die Prueffrage lautet
deshalb nicht „koennte das nuetzlich sein", sondern:

> **Was wuerde der Tutor ohne dieses Feld schlechter machen?**

Fuenf Felder bestehen sie, und die Begruendung steht an jedem einzelnen. Was
ausdruecklich **nicht** mitgeht:

**`solution_json`** — die strukturierte Fassung liegt in der Datenbank und dient
dem spaeteren Scheiben-Ausbau. Der Tutor unterrichtet, er rechnet nicht auf der
Struktur (Redesign §3.1, §7).

**`version`, `solCounter`** — kein Tutorverhalten haengt daran. Welche Fassung
gilt, entscheidet der Host; Modul C reicht eine neue Fassung in **seiner**
eigenen Antwort durch (Auftrag 30).

**`provider`, `model`, `promptVersion`** — womit gelaufen wurde, gehoert in
`runs`; dort wird es ausgewertet. Ein Tutor unterrichtet nicht anders, weil ein
anderes Modell geantwortet hat.

**`reason` bei `failed`** — es gibt kein fuenftes Tutorverhalten. `failed` heisst
„keine Referenzloesung, und Warten hilft nicht"; **warum** steht in `runs.error`.

**`contract`** — bewusste Abweichung von der Vertragskonvention des Projekts. Der
einzige Aufrufer ist ein von Hand konfiguriertes Webhook-Tool; es prueft keine
Vertragskennung und koennte auf sie auch nicht reagieren. Sie bestuende die
Prueffrage nicht.

## Vier Zustaende, vier Verhaltensweisen

```text
ready    Loesung liegt bei          → unterrichten
pending  Solve laeuft noch          → hinhalten, nach retryAfterSeconds erneut fragen
blocked  Aufgabe ist nicht lesbar   → den Lernenden nach genau dieser Stelle fragen
failed   kein Ergebnis, kein Warten → ohne Referenzloesung weitermachen
```

Mehr Zustaende gibt es nicht, weil es mehr Verhaltensweisen nicht gibt. Jeder
weitere waere ein Wort, das der Agent lesen, aber nicht befolgen koennte.

## `failed` kostet beim naechsten Mal Geld (Auftrag 29a §6)

**Eine erneute Frage nach einem `failed` startet einen neuen, bezahlten
Providerlauf.** Das ist Absicht — ein Fehlschlag muss wiederholbar sein, sonst
waere eine Teilaufgabe nach einem Netzfehler dauerhaft verloren. Aber es
unterscheidet `failed` von `pending`, wo die Wiederholung an denselben Lauf
andockt und **nichts** kostet.

Fuer den Workflow in ElevenLabs (Auftrag 24) heisst das: Der Failure-Zweig darf
auf `failed` **nicht** automatisch noch einmal fragen. Jeder Umlauf ist ein
bezahlter Lauf mit bis zu zwei Versuchen, bis der Kostendeckel greift (Vorgabe
40 Laeufe je Nutzer und Stunde, also 20 solcher Umlaeufe). Eine Wiederholung
gehoert an eine Entscheidung des Lernenden oder an einen Abstand, nicht in eine
Schleife.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from enum import StrEnum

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
    #: Ein Solve laeuft, die Wartegrenze ist erreicht. `retryAfterSeconds` ist gesetzt.
    PENDING = "pending"
    #: Die Aufgabe traegt eine blockierende Unklarheit. `ambiguity` ist gesetzt.
    BLOCKED = "blocked"
    #: Der Solve ist gescheitert. Erneutes Warten hilft nicht.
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
    #: number for the write side and the read side. Module B checks its rendered
    #: Markdown against the same number (`MAX_LOESUNG_MARKDOWN`).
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
    """What the store alone says about a subexercise — before anyone runs anything."""

    #: The subexercise carries a blocking ambiguity. Nothing is handed out, also
    #: not a version stored earlier: the ambiguity says the sheet is not reliably
    #: legible, and that holds for an earlier version too.
    BLOCKED = "blocked"
    #: A version is stored. The youngest one holds.
    STORED = "stored"
    #: The store holds nothing for this subexercise. What then happens is the
    #: caller's (`when_absent` of `read_solution()`).
    ABSENT = "absent"


#: What the read path does when the store holds nothing: it gets the subexercise
#: and returns the answer. Module B passes its run here.
WhenAbsent = Callable[[Teilaufgabe], Awaitable[Loesungsantwort]]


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

    One place for the decision: the read path below asks it, and so does module
    B's preview for the admin workshop (`LoesungsModul.branch_for()`). Two
    copies of these lines would be two truths about when a run starts.

    No `await` in here, and none on the way to it: module B's guarantee "one run
    per subexercise" rests on the path from the request to its run table being
    free of suspension points (`LoesungsModul._starte_oder_finde`).
    """
    if teilaufgabe.ambiguity:
        return StoredState.BLOCKED, None
    vorhanden = inhalte.juengste_loesung(teilaufgabe.id)
    if vorhanden is not None:
        return StoredState.STORED, vorhanden
    return StoredState.ABSENT, None


def answer_from_store(inhalte: Inhalte, teilaufgabe: Teilaufgabe) -> Loesungsantwort | None:
    """The answer the store alone can give — `blocked` or `ready` — or `None`."""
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
    return None


async def read_solution(inhalte: Inhalte, subexercise_id: str, *, when_absent: WhenAbsent) -> (
    Loesungsantwort
):
    """The answer of `GET /get-solution/{subexerciseId}`, and its one log line.

    An unknown id is a real transport error and gets the normal error envelope
    (`404`, reason `no_subexercise`). Everything else is HTTP 200 (rule Z): a
    status code here describes the transport, not the state of the solution.

    The line `oracle_solution_read` names the subexercise, the time taken and
    the state of the answer — never a word of the solution.
    """
    beginn = time.perf_counter()
    teilaufgabe = inhalte.teilaufgabe(subexercise_id)
    if teilaufgabe is None:
        raise HostError(ErrorCode.NOT_FOUND, {"module": "oracle", "reason": "no_subexercise"})

    antwort = answer_from_store(inhalte, teilaufgabe)
    if antwort is None:
        antwort = await when_absent(teilaufgabe)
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
