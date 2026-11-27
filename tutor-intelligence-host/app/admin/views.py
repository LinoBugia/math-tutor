"""What the console shows — read with **the same functions as the command line**.

## The rule this file is built on (order 43 §9)

> `tools/` bleibt, wie es ist. Die Konsole ruft **dieselben** Funktionen wie die
> Kommandozeile — ein Leseweg, der nur in der Konsole existiert, ist verboten.
> Zwei Wahrheiten darüber, was ein Deckel ist, sind eine zu viel.
>
> — order 43 §9, quoted, not translated

So nothing here asks the database a question of its own. Every view is a
**re-shaping** of what an existing reader returns:

| View | The command line | What is called here |
|---|---|---|
| state | `… stand` | `tools.datenbank.__main__.main()` — the command itself, verbatim |
| configuration | `… konfiguration` | `Konfiguration.alle_zeilen()`, `.verstoesse()`, `ZEILEN` |
| prompts, keys (order 45) | — | `setting.py`: `PromptResolver.all_versions()`, `KeyStore` |
| catalog | `… katalog` | `tools.datenbank.katalog.baue_katalog()` |
| runs | `… transkripte`, `--request-id`, `--modul` | `Transkripte.letzte()`, `.for_request()` |
| one transcript | `… transkripte --voll` | `Transkripte.eine()` |
| runs of a subexercise, a sheet | (inside `katalog`) | `.fuer_teilaufgabe()`, `.exercise_level()` |

There is no SQL in this file, and `tests/integration/test_admin_console.py`
holds that as a property of the source.

## `tools/` is not part of the container image

The image ships `app/` and `prompts/` (`Dockerfile`); `tools/` exists where an
operator works, which is where Gate L runs. Two views need it — the state
report and the catalog — because that is where their one reader lives, and
order 43 forbids both a second reader and a change to `tools/`. They import it
**lazily**, and where it is missing they say so (`OperatorToolsMissingError`)
instead of answering with less. The report to order 43 hands this over as an
open point: whoever ships the console in an image decides whether `tools/`
ships with it or the reader moves.

## What never appears here

No provider key, no agent secret, no admin key — since order 45 the console
*stores* the first two and still never shows them (`app/storage/keystore.py`).
No prompt text in any view of **this file** (id, version and hash only); the one
place of the console that delivers a prompt text is the edit field of order 45
(`setting.prompt_version()`), because a tuning surface that cannot show what it
is tuning is not one. **Solution text does appear** — in `transcript()`, exactly as in
`transkripte --voll`: Invariante S protects the learner's browser, not the
operator's console, and this realm is not reachable from the other two.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Final

from app.admin import curated, setting
from app.oracle.tutor_voice import AGENT_ID_ROW
from app.oracle.zeitschichten import TOOL_FENSTER_SECONDS
from app.storage.datenbank import Datenbank
from app.storage.inhalte import AGENT, SHEET_FROM_MARKDOWN
from app.storage.konfiguration import ZEILEN, Konfiguration, KonfigurationsError
from app.storage.transkript import Laufzeile, Transkripte

if TYPE_CHECKING:
    from tools.datenbank.katalog import Kosten

#: The three rows that **are** the cost cap — the ones `docs/betrieb.md` §3 sets
#: before the first paid run and §6 point 6 looks at.
CAP_KEYS: tuple[str, ...] = (
    "max_provider_runs_per_user_window",
    "max_provider_runs_per_window",
    "provider_run_window_seconds",
)

#: How many runs the "clean start" lamp looks at — the number in
#: `docs/betrieb.md` §6 point 7 (`transkripte --grenze 5`).
CLEAN_START_RUNS = 5

#: Bounds of `?limit=` on the list views. The upper one is the outer frame of
#: the exercise list (`MAX_AUFGABENLISTE`): a console page with more rows than
#: that is not read by anyone.
MIN_LIMIT = 1
MAX_LIMIT = 200


class OperatorToolsMissingError(RuntimeError):
    """`tools/` is not installed next to this host — see the module docstring.

    Raised instead of answering with less: a catalog that silently showed
    nothing would look like a host without sheets.
    """


def _operator_tools_missing() -> OperatorToolsMissingError:
    return OperatorToolsMissingError(
        "The operator tools (`tools/`) are not installed next to this host, so "
        "this view has no reader: it calls the same function as "
        "`python -m tools.datenbank`. The container image ships `app/` and "
        "`prompts/` only."
    )


# --- State ------------------------------------------------------------------------


def state_report(datenbank: Datenbank) -> dict[str, Any]:
    """What `python -m tools.datenbank stand` reports — by running exactly that.

    The command's own entry point takes the argument list and a writer; the
    lines come back verbatim, findings included, and so does its exit code. The
    argument list is **fixed** here: no caller-supplied string ever reaches it,
    because the same entry point also knows commands that write.

    It opens a connection of its own, like every call of the tool next to a
    running host (`docs/betrieb.md` §8: measured, 201 calls, 0 errors), and
    closes it again.
    """
    try:
        from tools.datenbank.__main__ import EXIT_OK
        from tools.datenbank.__main__ import main as datenbank_cli
    except ImportError as fehler:
        raise _operator_tools_missing() from fehler

    lines: list[str] = []
    exit_code = datenbank_cli(["--pfad", str(datenbank.pfad), "stand"], schreiben=lines.append)
    return {
        "command": "python -m tools.datenbank stand",
        "lines": lines,
        "exitCode": exit_code,
        # A finding is what the command itself marks as one: a line it starts
        # with `!`, a table it reports as missing, or an abort.
        "findings": [
            line.strip()
            for line in lines
            if line.lstrip().startswith("!")
            or line.rstrip().endswith("FEHLT")
            or line.startswith("Abbruch:")
        ],
        "clean": exit_code == EXIT_OK
        and not any(
            line.lstrip().startswith("!") or line.rstrip().endswith("FEHLT") for line in lines
        ),
    }


# --- Configuration ----------------------------------------------------------------


def configuration(datenbank: Datenbank) -> dict[str, Any]:
    """Every row with value, range and default; deviating values recognizable.

    **This view reads.** Since order 45 the rows can be set — through
    `app/admin/setting.py`, on routes of their own; what this view adds for that
    is per row whether the console sets it, why not where it does not, and when
    a changed value takes effect (`setting.row_facts()`), and for the table
    whether the host would start with it (`setting.next_start()`).

    The rows are the raw ones (`alle_zeilen()`), so a row that would fail its
    check is still **shown**; that it fails stands in `findings`, from the same
    `verstoesse()` the command line prints.
    """
    konfiguration = Konfiguration(datenbank)
    rows: list[dict[str, Any]] = []
    for zeile in konfiguration.alle_zeilen():
        bestand = ZEILEN.get(zeile.key)
        rows.append(
            {
                "key": zeile.key,
                "value": zeile.value,
                "valueType": zeile.value_type,
                "min": zeile.minimum,
                "max": zeile.maximum,
                "updatedAt": zeile.updated_at,
                # `None` where the code does not know the row — `findings` names
                # it as unknown, and the console must not invent a default.
                "default": None if bestand is None else bestand.vorgabe,
                "outerMin": None if bestand is None else bestand.minimum,
                "outerMax": None if bestand is None else bestand.maximum,
                "purpose": None if bestand is None else bestand.zweck,
                "deviates": bestand is not None and zeile.value != bestand.vorgabe,
                **setting.row_facts(zeile.key),
            }
        )
    return {
        "rows": rows,
        "findings": konfiguration.verstoesse(),
        "nextStart": setting.next_start(datenbank),
    }


def cap_rows(datenbank: Datenbank) -> tuple[dict[str, float | int | str], list[str]]:
    """The cost cap as the host itself reads it: `(values, findings)`.

    `Konfiguration.lies()` — the checked reader the cost guard is built from.
    A row that is missing or out of range is a finding with the reader's own
    words, never a substitute value.
    """
    konfiguration = Konfiguration(datenbank)
    values: dict[str, float | int | str] = {}
    findings: list[str] = []
    for key in CAP_KEYS:
        try:
            values[key] = konfiguration.lies(key)
        except KonfigurationsError as fehler:
            findings.append(str(fehler))
    return values, findings


# --- Catalog ----------------------------------------------------------------------


def _costs(kosten: dict[str, Kosten]) -> dict[str, dict[str, Any]]:
    """Costs per module — the numbers, and the command line's own sentence."""
    return {
        modul: {
            "paidRuns": eintrag.bezahlt,
            "failedRuns": eintrag.fehlgeschlagen,
            "unpaidRuns": eintrag.unbezahlt,
            "inputTokens": eintrag.eingabe_tokens,
            "outputTokens": eintrag.ausgabe_tokens,
            "runsWithoutUsage": eintrag.ohne_angabe,
            "summary": str(eintrag),
        }
        for modul, eintrag in kosten.items()
    }


#: Why a markdown sheet has no module A costs (order 54 §1): no file was read.
#:
#: > Wo heute A-Kosten je Blatt stehen (Auftrag 38), steht für ein Markdown-Blatt
#: > ein ehrlicher Wert, keine erfundene Null und kein Fehler.
#: >
#: > — order 54 §1, quoted, not translated
#:
#: A code like `curated.HAND_MAINTAINED`; `static/console.js` holds the sentence.
FROM_MARKDOWN: Final = "from_markdown_no_run"


def _cost_note(
    *,
    has_costs: bool,
    hand_made: bool,
    from_markdown: bool = False,
    saved_by_agent: bool = False,
) -> str | None:
    """Why a cost column is empty — **said, where the reason is that nobody ran**.

    `None` where there are costs to show, and where there are none for another
    reason (an open subexercise: no run *yet*). A subexercise that is hand-made
    **and** has runs — a reconsult on a curated solution — shows its costs; the
    versions next to them say which of them a person wrote.

    Since order 54 a second reason nobody ran: the sheet came in as Markdown,
    and module A never read it. Only for the **sheet** — its subexercises are
    solved by module B like any other, so theirs is the ordinary "no run yet".

    Since order W1-02 a third, for a **subexercise**: every version of it was
    saved by the oracle sub-agent. Its run took place on the agent platform,
    so there is none in this host — said with `curated.SAVED_BY_AGENT`, not
    left to read like a subexercise nobody solved yet.
    """
    if has_costs:
        return None
    if hand_made:
        return curated.HAND_MAINTAINED
    if saved_by_agent:
        return curated.SAVED_BY_AGENT
    return FROM_MARKDOWN if from_markdown else None


def catalog(datenbank: Datenbank, *, limit: int) -> dict[str, Any]:
    """Sheets, the youngest first — `baue_katalog()`, re-shaped and nothing else.

    Per subexercise its state (`GELOEST`, `offen`, `blockiert`), per version its
    number, origin and time, and what the runs cost, per module, as tokens.
    **No solution text**, for the reason the catalog itself gives: the question
    "what is solved" does not need it.

    ## Curated content is recognizable here (order 46 §3, criterion 4)

    A curated version has **no `runs` row** — nobody ran. Left as it was, this
    view would show it with an empty cost column: a typed solution looking like a
    model run that cost nothing. So where there is no run *because there never
    was one to have*, `costNote` says so (`curated.HAND_MAINTAINED`; the page
    words it "handgepflegt, kein Lauf"), per sheet and per subexercise; and every
    version says whether a person or a model wrote it, and which run caused it.

    That is `curated.version_facts()` and `_cost_note()` — shaped from the same
    readers the catalog sums up (`Inhalte.loesungen`, `Transkripte.fuer_teilaufgabe`),
    not from a query of their own.
    """
    try:
        from tools.datenbank.beispiel import BEISPIEL_QUELLE
        from tools.datenbank.katalog import baue_katalog
    except ImportError as fehler:
        raise _operator_tools_missing() from fehler

    katalog = baue_katalog(datenbank, grenze=limit)
    return {
        "limit": limit,
        "sheets": [
            {
                "exerciseId": stand.aufgabe.id,
                "createdAt": stand.aufgabe.created_at,
                "sourceFile": stand.aufgabe.source_file,
                "userId": stand.aufgabe.user_id,
                "isSample": stand.aufgabe.source_file == BEISPIEL_QUELLE,
                "curated": stand.aufgabe.curated,
                # How the sheet came in (order 54 §1): `upload`, `curated` or
                # `markdown` — the column of migration step 8, read by the same
                # reader as everything else here (`Inhalte.juengste_aufgaben`).
                "origin": stand.aufgabe.origin,
                "costs": _costs(stand.kosten),
                # A curated sheet has no module A run either: nobody read an image.
                # Neither has a markdown sheet: nobody read a file (order 54 §1).
                "costNote": _cost_note(
                    has_costs=bool(stand.kosten),
                    hand_made=stand.aufgabe.curated,
                    from_markdown=stand.aufgabe.origin == SHEET_FROM_MARKDOWN,
                ),
                "subexercises": [
                    {
                        "subexerciseId": teil.teilaufgabe.id,
                        "ordinal": teil.teilaufgabe.ordinal,
                        "label": teil.teilaufgabe.label,
                        "state": teil.zustand,
                        "versions": curated.version_facts(datenbank, teil.teilaufgabe.id),
                        "costs": _costs(teil.kosten),
                        "costNote": _cost_note(
                            has_costs=bool(teil.kosten),
                            hand_made=bool(teil.fassungen)
                            and all(
                                fassung.origin == curated.CURATED for fassung in teil.fassungen
                            ),
                            saved_by_agent=bool(teil.fassungen)
                            and all(fassung.origin == AGENT for fassung in teil.fassungen),
                        ),
                        "symbolClassesLocked": teil.teilaufgabe.symbol_classes_locked,
                        "refusedByLatch": curated.latch_refusals(datenbank, teil.teilaufgabe.id),
                    }
                    for teil in stand.teilaufgaben
                ],
            }
            for stand in katalog.aufgaben
        ],
        "unattributed": _costs(katalog.unattributed),
    }


# --- Runs and transcripts -----------------------------------------------------------


def _run_summary(zeile: Laufzeile) -> dict[str, Any]:
    """One line of the run list: the anchors, the numbers, no content."""
    verbrauch = zeile.usage or {}
    return {
        "runId": zeile.id,
        "createdAt": zeile.created_at,
        "module": zeile.module,
        "modelId": zeile.model_id,
        "promptId": zeile.prompt_id,
        "promptVersion": zeile.prompt_version,
        "promptHash": zeile.prompt_hash,
        "requestId": zeile.request_id,
        "exerciseId": zeile.exercise_id,
        "subexerciseId": zeile.subexercise_id,
        "solutionId": zeile.solution_id,
        "userId": zeile.user_id,
        "parsedOk": zeile.parsed_ok,
        "durationMs": zeile.duration_ms,
        "error": zeile.error,
        "inputTokens": verbrauch.get("input_tokens"),
        "outputTokens": verbrauch.get("output_tokens"),
        "noteCount": len(zeile.notes),
    }


def runs(
    datenbank: Datenbank, *, limit: int, module: str | None, request_id: str | None
) -> dict[str, Any]:
    """The latest runs — or the runs of one request. The same two readers, the
    same two filters and the same order of applying them as `transkripte`.
    """
    transkripte = Transkripte(datenbank)
    if request_id is None:
        zeilen = transkripte.letzte(limit, modul=module)
    else:
        zeilen = [
            zeile
            for zeile in transkripte.for_request(request_id)
            if module is None or zeile.module == module
        ][:limit]
    return {
        "limit": limit,
        "module": module,
        "requestId": request_id,
        "runs": [_run_summary(zeile) for zeile in zeilen],
    }


def runs_of_subexercise(datenbank: Datenbank, subexercise_id: str) -> dict[str, Any]:
    """Every run attached to this subexercise — the reader the catalog sums up."""
    zeilen = Transkripte(datenbank).fuer_teilaufgabe(subexercise_id)
    return {"subexerciseId": subexercise_id, "runs": [_run_summary(zeile) for zeile in zeilen]}


def runs_of_sheet(datenbank: Datenbank, exercise_id: str) -> dict[str, Any]:
    """The runs on the sheet itself: its module A run (`exercise_level()`)."""
    zeilen = Transkripte(datenbank).exercise_level(exercise_id)
    return {"exerciseId": exercise_id, "runs": [_run_summary(zeile) for zeile in zeilen]}


def transcript(datenbank: Datenbank, run_id: str) -> dict[str, Any] | None:
    """One provider run in full — what `transkripte --voll` prints. **Contains the solution.**"""
    zeile = Transkripte(datenbank).eine(run_id)
    if zeile is None:
        return None
    return {
        **_run_summary(zeile),
        "usage": zeile.usage,
        "notes": list(zeile.notes),
        "requestBlocks": list(zeile.request_blocks),
        "rawResponse": zeile.raw_response,
    }


def recent_runs(datenbank: Datenbank) -> list[dict[str, Any]]:
    """The runs the "clean start" lamp looks at — `transkripte --grenze 5`."""
    return [_run_summary(zeile) for zeile in Transkripte(datenbank).letzte(CLEAN_START_RUNS)]


def runs_of_request(datenbank: Datenbank, request_id: str) -> list[dict[str, Any]]:
    """The runs one request left behind — `transkripte --request-id`, the reader
    the search field uses. The workshop (order 44) asks it after a call that
    started a run: what the call cost, and whether the cap turned it away, stands
    in these rows.
    """
    return [_run_summary(zeile) for zeile in Transkripte(datenbank).for_request(request_id)]


# --- The numbers of the ElevenLabs entry sheet (order 44) ---------------------------

#: The two rows `response_timeout_secs` is computed from — `docs/betrieb.md` §5:
#: "mindestens `solution_wait_seconds + long_poll_zuschlag_seconds`".
RESPONSE_TIMEOUT_KEYS: tuple[str, ...] = ("solution_wait_seconds", "long_poll_zuschlag_seconds")

#: The five rows of the time ladder, in the order of `docs/betrieb.md` §3.
LADDER_KEYS: tuple[str, ...] = (
    "oracle.timeout_seconds",
    "max_provider_attempts",
    "request_timeout_seconds",
    "solution_wait_seconds",
    "long_poll_zuschlag_seconds",
)


def _rows_now(datenbank: Datenbank, keys: tuple[str, ...]) -> tuple[dict[str, float], list[str]]:
    """The rows as they stand **now**, through the checked reader: `(values, findings)`.

    A row that is missing or out of range is a finding in the reader's own
    words, never a substitute value — the same rule as `cap_rows()`.
    """
    konfiguration = Konfiguration(datenbank)
    values: dict[str, float] = {}
    findings: list[str] = []
    for key in keys:
        try:
            values[key] = konfiguration.zahl(key)
        except KonfigurationsError as fehler:
            findings.append(str(fehler))
    return values, findings


def entry_sheet_numbers(datenbank: Datenbank) -> dict[str, Any]:
    """`response_timeout_secs` — **computed from the rows of this host, not copied.**

    At least the limit of the long-poll route (the two rows, added), never above
    the tool window of the platform. ElevenLabs takes whole seconds, so the
    lower bound is rounded **up**: a timeout one fraction below the route limit
    would cut off the one answer rule Z exists for.

    `atLeast` is `None` when a row cannot be read; the reason is in `findings`.
    """
    values, findings = _rows_now(datenbank, RESPONSE_TIMEOUT_KEYS)
    complete = len(values) == len(RESPONSE_TIMEOUT_KEYS)
    return {
        "responseTimeoutSecs": {
            "atLeast": math.ceil(sum(values.values())) if complete else None,
            "neverAbove": int(TOOL_FENSTER_SECONDS),
            "from": values,
        },
        "findings": findings,
    }


def ladder_rows_now(datenbank: Datenbank) -> tuple[dict[str, float], list[str]]:
    """The five rows of the time ladder as they stand now — to tell the operator
    that a changed row waits for a restart. **Shown, not checked:** their order
    is checked at start (`zeitstaffel_aus_konfiguration()`), and nowhere else.
    """
    return _rows_now(datenbank, LADDER_KEYS)


def agent_of_this_instance(datenbank: Datenbank) -> dict[str, Any]:
    """The `config` row `elevenlabs.agent_id` — its value, or why there is none (order 54 §3).

    For the ElevenLabs entry sheet of the workshop: "Das ElevenLabs-Eintragsblatt
    aus 44 nennt die Agent-ID." Read with the checked reader, like every row
    here; a value outside its range is said, not hidden. Not a secret — an agent
    id stands in every widget snippet ElevenLabs hands out.
    """
    try:
        value = Konfiguration(datenbank).text(AGENT_ID_ROW)
        finding = None
    except KonfigurationsError as fehler:
        value, finding = "", str(fehler)
    return {"row": AGENT_ID_ROW, "set": bool(value), "agentId": value or None, "finding": finding}


def replay_model_name() -> str:
    """The model id a replay run carries — from where the replay provider defines it."""
    try:
        from tools.oracle_dev.providers import MODEL_NAME
    except ImportError as fehler:
        raise _operator_tools_missing() from fehler
    return MODEL_NAME


__all__ = [
    "CAP_KEYS",
    "CLEAN_START_RUNS",
    "FROM_MARKDOWN",
    "LADDER_KEYS",
    "MAX_LIMIT",
    "MIN_LIMIT",
    "RESPONSE_TIMEOUT_KEYS",
    "OperatorToolsMissingError",
    "agent_of_this_instance",
    "cap_rows",
    "catalog",
    "configuration",
    "entry_sheet_numbers",
    "ladder_rows_now",
    "recent_runs",
    "replay_model_name",
    "runs",
    "runs_of_request",
    "runs_of_sheet",
    "runs_of_subexercise",
    "state_report",
    "transcript",
]
