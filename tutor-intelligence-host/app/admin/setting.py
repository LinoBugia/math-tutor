"""What the console **sets** — configuration rows, prompt versions, keys (order 45).

> Was der Betreiber einstellt, stellt er in der Konsole ein — und ein
> abgewiesener Wert verändert nichts.
>
> — order 45 §1, quoted, not translated

Order 43 built the seeing, order 44 the running. This file builds the setting,
and the guard in front of it is a different one than in the workshop: there a
typed confirmation protects against **money**; here the checked range protects
against a **broken host**. There is no confirmation dialogue in this file, on
purpose — it would be theatre (order 45 §2).

## 1. There is no second way to the matter

Every function here ends in the function the command line ends in:

| The console | The command line | Both call |
|---|---|---|
| set a row | `… konfiguration-setzen --key … --wert …` | `konfiguration.setze()` |
| add missing rows | `… konfiguration-anlegen` | `konfiguration.lege_vorgaben_an()` |
| new prompt version | `… prompts-import` (from a file) | `Promptspeicher.schreibe_fassung()` |
| switch back to a version | — (inside `schreibe_fassung`) | `Promptspeicher.aktiviere()` |
| store or take out a key | — (the manual's way is `export`) | `KeyStore.put()` / `.remove()` |

What the console adds in front of the first one is the **check before the
write** (`konfiguration.set_checked()`): the command line writes unchecked and
reports at once, because the assurance of order 27 holds when a row is *read* —
also for a row written with an SQLite tool. That read check is untouched. A
refused value in the console never reaches `setze()`.

## 2. `init` is not here, and nothing here can become it

`python -m tools.datenbank init` plays `prompts/*.md` back into the table and
**activates** the file's version — a prompt tuned in operation would silently
stand on the state of the file again. No function of this file imports
`tools.datenbank`, none takes a command name, and the one place of `app/admin/`
that calls the command line (`views.state_report`) passes a **fixed** argument
list. `tests/integration/test_admin_setting.py` holds all three.

## 3. "Exactly one active row per module" stays a **read** check

Nothing here counts active rows before it writes. `aktiviere()` keeps the state
by construction (one transaction); whether it *is* kept is said by
`PromptResolver.fuer_modul()` — when a prompt is read, by the host and by the
list of this console alike. A write check in its place would make the read check
untestable instead of unnecessary (order 27 §3.2, order 45 §4).

## 4. Not every row of the table is set here — and each that is not says why

`NOT_SETTABLE` below. A row whose check does not protect the host is missing on
purpose: that is a finding, not a reason to make it settable unchecked
(order 45 §9, last stop rule).

## No SQL and no German in this file

It asks the database nothing itself (`tests/integration/test_admin_console.py`
holds that for every file of this package); it returns codes and the readers'
own sentences, and the German lives in `static/console.js`.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from types import MappingProxyType
from typing import Any, Final, Literal

from app.core.errors import HostError
from app.oracle.aufgabe.datei import RAHMEN_MEDIENTYPEN, Dateigrenzen
from app.oracle.tutor_voice import (
    AGENT_ID_ROW,
    VOICE_REFRESH_ROW,
    VoiceReport,
    reply_wait_findings,
)
from app.oracle.zeitschichten import ZeitstaffelError, zeitstaffel_aus_konfiguration
from app.storage.datenbank import Datenbank
from app.storage.keystore import (
    ELEVENLABS_API_KEY,
    KEY_RULES,
    KeyInEffect,
    KeyStore,
    KeyStoreError,
    environment_value,
)
from app.storage.keystore import fingerprint as fingerprint_of
from app.storage.konfiguration import (
    CLIENT_FLOW_ROWS,
    PALETTE_ROWS,
    ZEILEN,
    CandidateVerdict,
    Composite,
    ConfigurationRefusedError,
    Konfiguration,
    KonfigurationsError,
    judge_candidate,
    lege_vorgaben_an,
    set_checked,
)
from app.storage.promptspeicher import (
    ACTIVE_PROMPT_MODULES,
    PromptError,
    PromptResolver,
    Promptspeicher,
    Promptzeile,
)
from app.storage.symbol_catalog import base_symbols_composite

#: Longest prompt text the console accepts, in characters. The shipped prompts
#: are between 6 000 and 20 000; the bound is against a paste of the wrong
#: clipboard, and it stands well below the request limit of the host
#: (`TIH_MAX_REQUEST_BYTES`, 12 MB).
MAX_PROMPT_CHARS: Final = 200_000

Effect = Literal["per_request", "once_per_process"]


class SettingRefusedError(Exception):
    """The console turned something away. **Nothing was written.**

    `reason` is a code for the script; `findings` are sentences an existing
    reader worded — for a configuration row they may name the value, which the
    configuration view shows anyway. For a key they never do
    (`app/storage/keystore.py`).
    """

    def __init__(self, reason: str, findings: tuple[str, ...] = (), *, missing: bool = False):
        super().__init__(reason)
        self.reason = reason
        self.findings = findings
        #: Whether the thing addressed does not exist (404) instead of being
        #: refused (422).
        self.missing = missing


# --- Configuration ------------------------------------------------------------------------

#: **Rows the console does not set — each with its reason** (order 45 §9).
#:
#: The values are codes; `static/console.js` holds the sentences. An equality in
#: `tests/integration/test_admin_setting.py`: a fifth entry, or one less, is a
#: decision someone takes there too.
NOT_SETTABLE: Final[Mapping[str, str]] = MappingProxyType(
    {
        # Order 45 §8: "Kein Umschalten des Zweigs". And the row is not what the
        # host reads: the branch comes from `TIH_ORACLE_BRANCH`, the restart is
        # the brake. A switch here would look like one and do nothing.
        "oracle.branch": "branch_is_switched_in_the_environment",
        # No code path of the host reads this row; the model id comes from
        # `TIH_ORACLE_MODEL` or, since order 45, from the key store. Two fields
        # for one model id are how it gets entered wrongly twice (order 45 §5).
        "oracle.model": "model_id_is_a_key",
        # `ProviderGateway` runs the constant `MAX_PROVIDER_ATTEMPTS = 2`; the row
        # goes into the arithmetic of the time ladder only. With `1` here the
        # start check would pass on a budget half as long as the one the host
        # really runs — a checked range that does not protect the host.
        "max_provider_attempts": "attempts_are_a_constant_of_the_gateway",
        # Written by the symbol import from what the delivery declares
        # (`app/storage/konfiguration.py`, `_SYMBOLE`): one source, one copy with
        # a named owner. The next import would overwrite a hand-set value.
        "symbols.fallback_locale": "row_belongs_to_the_symbol_import",
    }
)

#: **When a changed row takes effect** — for every row of the table.
#:
#: `per_request`: the host reads the row at every request, the new value applies
#: at the next one. `once_per_process`: the running process has bound the old
#: value — into a middleware, the time ladder, the cost cap —, and the new one
#: applies for certain after a restart. The console has to say which (order 45
#: §3: "erst beim nächsten Start … wo das so ist").
#:
#: Read off the code (`grep 'konfiguration\\.'` over `app/`): the rows below are
#: read per request. Complete by construction — every key of `ZEILEN` —, and
#: `checked_registers()` stops the start when a new row is missing here.
_PER_REQUEST: Final[frozenset[str]] = frozenset(
    {
        "exercise_list.max_entries",
        "symbols.fallback_locale",
        # Order 46 §7: read at the moment a version would replace a curated one —
        # since modules B and C were removed by the oracle sub-agent's save
        # (`app/oracle/save_solution.py`); module C read it until then.
        "reconsult.revise_curated",
        # Read by `GET /get-solution/{subexerciseId}` at every request since the
        # route only reads the store (`app/oracle/read_solution.py`,
        # `RETRY_AFTER_ROW`); until modules B and C were removed it was bound at
        # start.
        "solution_retry_after_seconds",
        # The two rows of `voiceReplyWaitSeconds`, read by the tutor's access at
        # every request (`app/oracle/tutor_voice.py`, `REPLY_WAIT_ROWS`); at start
        # only their sum is checked. Until modules B and C were removed they were
        # part of the time ladder and bound at start.
        "solution_wait_seconds",
        "long_poll_zuschlag_seconds",
        # Order 54: the rows of the client flow, each read by its route at every
        # request — the Markdown limit (`app/oracle/markdown_sheet.py`) and the
        # tutor's access (`app/oracle/tutor_voice.py`). One name for both lists,
        # so that the start check and this register cannot drift apart.
        *CLIENT_FLOW_ROWS,
        # Order 49 §2: the base symbols and the stage rule, read by
        # `GET /api/symbol-catalog` at every request.
        *PALETTE_ROWS,
    }
)
TAKES_EFFECT: Final[Mapping[str, Effect]] = MappingProxyType(
    {key: ("per_request" if key in _PER_REQUEST else "once_per_process") for key in ZEILEN}
)


class SettingRegisterError(RuntimeError):
    """A register of this file names a row the configuration does not have."""


def checked_registers() -> None:
    """The two registers fit the table — or the start stops (after the pattern of
    `router.checked_purposes()`: a list one can forget is none).
    """
    ghosts = sorted((set(NOT_SETTABLE) | _PER_REQUEST) - set(ZEILEN))
    if ghosts:
        raise SettingRegisterError(
            f"app/admin/setting.py names configuration rows the code does not have: {ghosts}."
        )
    unexplained = sorted(key for key, reason in NOT_SETTABLE.items() if not reason.strip())
    if unexplained:
        raise SettingRegisterError(f"NOT_SETTABLE carries rows without a reason: {unexplained}.")


def _ladder_findings(konfiguration: Konfiguration) -> list[str]:
    """The start check of the time ladder — the same function, on the table given."""
    try:
        zeitstaffel_aus_konfiguration(konfiguration)
    except (KonfigurationsError, ZeitstaffelError) as fehler:
        return [str(fehler)]
    return []


def _upload_frame_findings(konfiguration: Konfiguration) -> list[str]:
    """`Dateigrenzen.aus_konfiguration()` — what module A is built from."""
    try:
        Dateigrenzen.aus_konfiguration(konfiguration)
    except KonfigurationsError as fehler:
        return [str(fehler)]
    except HostError as fehler:
        reason = (fehler.details or {}).get("reason", fehler.code.value)
        return [
            f"upload.media_types: {reason}. The row may only narrow the frame of "
            f"app/oracle/aufgabe/datei.py: {', '.join(sorted(RAHMEN_MEDIENTYPEN))}."
        ]
    return []


#: The rules over several rows — each **is** the reader the host starts with.
#: Not a second check of the ladder (order 44 §7): the same one, asked earlier.
#:
#: **Since order 49 a rule over a row and a table**: the base symbols are ids of
#: the symbol catalog. The row's pattern says what an id looks like; that each
#: one names a symbol, once, and that there are no more than the frame allows,
#: is asked by the reader the catalog route uses
#: (`symbol_catalog.base_symbols`) — here, before the write.
COMPOSITES: Final[tuple[Composite, ...]] = (
    ("time_ladder", _ladder_findings),
    ("upload_frame", _upload_frame_findings),
    ("base_symbols", base_symbols_composite),
    # The sum of the two rows of the voice mode's reply wait, between 30 and 300 s.
    ("reply_wait", reply_wait_findings),
)


def row_facts(key: str) -> dict[str, Any]:
    """What the configuration view adds to a row since order 45."""
    return {
        "settable": key in ZEILEN and key not in NOT_SETTABLE,
        "notSettableReason": NOT_SETTABLE.get(key),
        "takesEffect": TAKES_EFFECT.get(key),
    }


def next_start(datenbank: Datenbank) -> dict[str, Any]:
    """Would the host start with the table **as it stands now**?

    The composites, asked of the stored rows — what the next start will ask.
    Shown next to the rows so that whoever sets one of the five ladder numbers
    sees the ladder he is setting into.
    """
    konfiguration = Konfiguration(datenbank)
    findings = [
        f"{name}: {finding}"
        for name, findings_of in COMPOSITES
        for finding in findings_of(konfiguration)
    ]
    return {"holds": not findings, "findings": findings}


def _verdict_json(verdict: CandidateVerdict, value: str) -> dict[str, Any]:
    return {
        "key": verdict.key,
        "value": value,
        "accepted": verdict.accepted,
        "reasons": list(verdict.reasons),
        "unresolved": list(verdict.unresolved),
        "takesEffect": TAKES_EFFECT.get(verdict.key),
    }


def _settable(key: str) -> None:
    if key in NOT_SETTABLE:
        raise SettingRefusedError("row_not_settable_here", (NOT_SETTABLE[key],))


def check_configuration(datenbank: Datenbank, key: str, value: str) -> dict[str, Any]:
    """**Reads.** Would `set_configuration()` accept this value? The same
    function decides both (`judge_candidate()`), and a test holds the answer of
    this one against the behaviour of the other, row by row.
    """
    if key in NOT_SETTABLE:
        return {
            "key": key,
            "value": value,
            "accepted": False,
            "reasons": [NOT_SETTABLE[key]],
            "unresolved": [],
            "takesEffect": TAKES_EFFECT.get(key),
            "refusal": "row_not_settable_here",
        }
    verdict = judge_candidate(datenbank, key, value, composites=COMPOSITES)
    return {
        **_verdict_json(verdict, value),
        "refusal": None if verdict.accepted else "value_refused",
    }


def set_configuration(
    datenbank: Datenbank, key: str, value: str, *, jetzt: datetime
) -> dict[str, Any]:
    """**Writes `config`, and nothing else.** Check, then `setze()` — or nothing."""
    _settable(key)
    try:
        verdict = set_checked(datenbank, key, value, jetzt=jetzt, composites=COMPOSITES)
    except ConfigurationRefusedError as fehler:
        raise SettingRefusedError("value_refused", fehler.verdict.reasons) from fehler
    return {**_verdict_json(verdict, value), "nextStart": next_start(datenbank)}


def create_missing_rows(datenbank: Datenbank, *, jetzt: datetime) -> dict[str, Any]:
    """**Writes `config`, and nothing else** — `konfiguration-anlegen`, the
    function and nothing around it. Existing rows keep value and bounds; prompts
    and master data are not touched. This is **not** `init`.
    """
    created = lege_vorgaben_an(datenbank, jetzt=jetzt)
    return {
        "command": "python -m tools.datenbank konfiguration-anlegen",
        "created": created,
        "unchanged": len(ZEILEN) - len(created),
        "findings": Konfiguration(datenbank).verstoesse(),
    }


# --- Prompts ----------------------------------------------------------------------------------


def _version_facts(zeile: Promptzeile) -> dict[str, Any]:
    """One version **without its text** — number, time, which one is active."""
    return {
        "promptId": zeile.prompt_id,
        "module": zeile.module,
        "version": zeile.version,
        "createdAt": zeile.created_at,
        "active": zeile.active,
        "hash": zeile.hash,
        "shortHash": zeile.short_hash,
        "characters": len(zeile.text),
    }


def prompt_versions(datenbank: Datenbank) -> dict[str, Any]:
    """Every version, per module — and next to it **what the read check says**.

    The list is raw (`all_versions()`): it must be able to show a table with two
    active rows. Which version runs is answered by `fuer_modul()` alone; its
    finding stands per module, in the resolver's own words.

    Per **running** module (`ACTIVE_PROMPT_MODULES`): since modules B and C were
    removed their read check would only say that they do not run, and a version
    written for them would be refused. Their old versions stay readable through
    `prompt_version()`, where a run names them.
    """
    resolver = PromptResolver(datenbank)
    rows = resolver.all_versions()
    modules: list[dict[str, Any]] = []
    for module in ACTIVE_PROMPT_MODULES:
        try:
            running = resolver.fuer_modul(module)
            reading = {"holds": True, "promptId": running.prompt_id, "version": running.version}
        except PromptError as fehler:
            reading = {"holds": False, "finding": str(fehler)}
        modules.append(
            {
                "module": module,
                "readCheck": reading,
                "versions": [_version_facts(zeile) for zeile in rows if zeile.module == module],
            }
        )
    return {"modules": modules, "maxCharacters": MAX_PROMPT_CHARS}


def _refuse_a_module_that_does_not_run(module: str) -> None:
    """A version of module b or c is shown, never written or activated.

    Asked before the store is, so that the answer names the reason — the store
    refuses the same write (`Promptspeicher`), but its refusal would arrive here
    as a text refused or a version not found.
    """
    if module not in ACTIVE_PROMPT_MODULES:
        raise SettingRefusedError(
            "prompt_module_not_running",
            (
                f"Module {module!r} no longer runs; its versions stay readable, but no "
                f"version of it is written or activated.",
            ),
        )


def prompt_version(datenbank: Datenbank, prompt_id: str, version: int) -> dict[str, Any] | None:
    """One version **with its text** — what the edit field is loaded with."""
    zeile = PromptResolver(datenbank).one_version(prompt_id, version)
    if zeile is None:
        return None
    return {**_version_facts(zeile), "text": zeile.text}


def new_prompt_version(
    datenbank: Datenbank, prompt_id: str, text: str, *, jetzt: datetime
) -> dict[str, Any]:
    """**Writes `prompts`, and nothing else.** A new version is an insert.

    The text is the **complete** prompt and goes in byte for byte — no strip, no
    line-end normalisation, no placeholder (Grundsatz K; the hash of the row is
    the hash of what is sent). Only versions of a prompt id that **exists** can
    be written: the module comes from its rows, and a typo cannot found a new
    prompt nobody reads.

    A text that equals an existing version creates no row — `schreibe_fassung()`
    activates that version instead, and the answer says so.
    """
    existing = PromptResolver(datenbank).fassungen(prompt_id)
    if not existing:
        raise SettingRefusedError("no_such_prompt", missing=True)
    _refuse_a_module_that_does_not_run(existing[0].module)
    if len(text) > MAX_PROMPT_CHARS:
        raise SettingRefusedError("prompt_text_too_long")
    before = {zeile.version for zeile in existing}
    try:
        written = Promptspeicher(datenbank).schreibe_fassung(
            prompt_id=prompt_id, modul=existing[0].module, text=text, jetzt=jetzt
        )
    except PromptError as fehler:
        raise SettingRefusedError("prompt_text_refused", (str(fehler),)) from fehler
    return {
        "promptId": written.prompt_id,
        "module": written.module,
        "version": written.version,
        "hash": written.hash,
        "inserted": written.version not in before,
        "takesEffect": "per_request",
    }


def activate_prompt_version(datenbank: Datenbank, prompt_id: str, version: int) -> dict[str, Any]:
    """**Writes `prompts`, and nothing else.** The way back to an earlier version."""
    zeile = PromptResolver(datenbank).one_version(prompt_id, version)
    if zeile is not None:
        _refuse_a_module_that_does_not_run(zeile.module)
    try:
        Promptspeicher(datenbank).aktiviere(prompt_id=prompt_id, version=version)
    except PromptError as fehler:
        raise SettingRefusedError("no_such_prompt_version", missing=True) from fehler
    return {"promptId": prompt_id, "version": version, "takesEffect": "per_request"}


# --- Keys -------------------------------------------------------------------------------------


def _in_effect_json(key: KeyInEffect | None) -> dict[str, Any]:
    if key is None:
        return {"origin": "none", "fingerprint": None}
    return {"origin": key.origin, "fingerprint": key.fingerprint}


def keys_overview(app: Any, voices: VoiceReport | None = None) -> dict[str, Any]:
    """Per key: where the value of **this process** comes from, what the table
    holds **now**, and which of the two wins at the next start.

    Fingerprints and origins — never a value, never a piece of one. The
    environment is read through the settings the process started with
    (`SecretStr`), the table through `KeyStore.stored()`, which returns hashes.

    `voices` (order 56c) is what the tutor's access says about the read-aloud
    voices, asked by the route — it may read the agent, which this function,
    reading tables only, does not do.
    """
    settings = app.state.settings
    in_effect: Mapping[str, KeyInEffect] = getattr(app.state, "keys_in_effect", {})
    stored = KeyStore(app.state.datenbank).stored()
    generated = not getattr(app.state, "agent_realm_secured", True)
    keys: list[dict[str, Any]] = []
    for name, rule in KEY_RULES.items():
        environment = (
            environment_value(settings, name) if _from_environment(in_effect, name) else None
        )
        in_table = stored.get(name)
        running = _in_effect_json(in_effect.get(name))
        if name == "TIH_AGENT_SECRET" and generated:
            running = {
                "origin": "generated",
                "fingerprint": app.state.admin_agent_credential.fingerprint(),
            }
        keys.append(
            {
                "name": name,
                "purpose": rule.purpose,
                "minimumLength": rule.minimum_length,
                "maximumLength": rule.maximum_length,
                "running": running,
                "environment": {
                    "set": environment is not None,
                    "fingerprint": None if environment is None else fingerprint_of(environment),
                },
                "database": {
                    "stored": in_table is not None,
                    "fingerprint": None if in_table is None else in_table.fingerprint,
                    "updatedAt": None if in_table is None else in_table.updated_at,
                },
                # The environment beats the database (order 45 §5).
                "afterRestart": (
                    "environment"
                    if environment is not None
                    else "database"
                    if in_table is not None
                    else "none"
                ),
                "takesEffect": "once_per_process",
            }
        )
    return {
        "keys": keys,
        "environment": settings.environment,
        "tutorAccess": {**_tutor_access(app, keys), "voices": read_aloud_voices(voices)},
    }


def read_aloud_voices(report: VoiceReport | None) -> dict[str, Any] | None:
    """**Which voice reads which language** — shown, never set (order 56c).

    > Die Konsole zeigt stattdessen **lesend** je Sprache: Stimme, Modell, Quelle
    > (Grundstimme oder Sprachvorgabe), Zeitpunkt des letzten Lesens.
    >
    > — order 56c §1, quoted, not translated

    Nothing here is typed by the operator: voice and model come from the agent
    on the ElevenLabs side, and the one row of this instance that belongs to
    them is how long a read is remembered. `ownVoice: false` is the hint of the
    order — a further language of the agent without a voice of its own, spoken
    by the base voice. Codes and values; the sentences are `static/console.js`'s.

    Voice and model ids are no secrets (they stand in ElevenLabs' own widget and
    request examples), and this is the admin realm: the operator's door, not the
    learner's browser. `None` where the caller asked for no report.
    """
    if report is None:
        return None
    reading = report.reading
    return {
        "state": report.state,
        "missing": list(report.missing),
        "reason": report.reason,
        "upstreamStatus": report.upstream_status,
        "finding": report.finding,
        "refreshRow": VOICE_REFRESH_ROW,
        "refreshSeconds": report.refresh_seconds,
        "takesEffect": TAKES_EFFECT[VOICE_REFRESH_ROW],
        "readAt": None if reading is None else reading.read_at.isoformat(),
        "baseLanguage": None if reading is None else reading.voices.base_language,
        "languages": []
        if reading is None
        else [
            {
                "language": voice.language,
                "voiceId": voice.voice_id,
                "modelId": voice.model_id,
                "source": voice.source,
                "ownVoice": voice.own_voice,
                "baseLanguage": voice.language == reading.voices.base_language,
            }
            for voice in reading.voices.voices
        ],
    }


def _tutor_access(app: Any, keys: list[dict[str, Any]]) -> dict[str, Any]:
    """**Whether the tutor's access is set, and where each half comes from** (order 54 §3).

    > Die Konsole zeigt, ob Schlüssel und Agent-ID gesetzt sind und woher sie
    > kommen.
    >
    > — order 54 §3, quoted, not translated

    The key half is the key's own row of the list above — origin of the running
    process and what applies after the next start — and never a value. The
    agent id is a `config` row of this instance and no secret: it is shown, with
    the row it comes from, and read with the checked reader — a value outside
    its range is said, not hidden.
    """
    key = next(entry for entry in keys if entry["name"] == ELEVENLABS_API_KEY)
    try:
        agent_id: str | None = Konfiguration(app.state.datenbank).text(AGENT_ID_ROW)
        finding = None
    except KonfigurationsError as fehler:
        agent_id, finding = None, str(fehler)
    return {
        "key": {
            "name": ELEVENLABS_API_KEY,
            "set": key["running"]["origin"] != "none",
            "origin": key["running"]["origin"],
            "afterRestart": key["afterRestart"],
            "takesEffect": "once_per_process",
        },
        "agentId": {
            "row": AGENT_ID_ROW,
            "set": bool(agent_id),
            "value": agent_id or None,
            "origin": "config",
            "takesEffect": TAKES_EFFECT[AGENT_ID_ROW],
            "finding": finding,
        },
    }


def _from_environment(in_effect: Mapping[str, KeyInEffect], name: str) -> bool:
    """Whether the value in the process's settings is the environment's own.

    `app.state.settings` is the **resolved** copy (`keystore.resolve()`): a key
    that came from the table stands in it too. Only where the origin says
    `environment` is the value in the settings the exported one.
    """
    key = in_effect.get(name)
    return key is not None and key.origin == "environment"


def set_key(datenbank: Datenbank, name: str, value: str, *, jetzt: datetime) -> dict[str, Any]:
    """**Writes `secrets`, and nothing else.** Checks the value first; the answer
    carries the fingerprint and never the value.
    """
    try:
        stored = KeyStore(datenbank).put(name, value, jetzt=jetzt)
    except KeyStoreError as fehler:
        raise SettingRefusedError(
            fehler.reason, (str(fehler),), missing=fehler.reason == "unknown_key"
        ) from fehler
    return {
        "name": stored.name,
        "fingerprint": stored.fingerprint,
        "updatedAt": stored.updated_at,
        "takesEffect": "once_per_process",
    }


def remove_key(datenbank: Datenbank, name: str) -> dict[str, Any]:
    """**Writes `secrets`, and nothing else.** Takes a stored key out."""
    try:
        removed = KeyStore(datenbank).remove(name)
    except KeyStoreError as fehler:
        raise SettingRefusedError(fehler.reason, (str(fehler),), missing=True) from fehler
    return {"name": name, "removed": removed, "takesEffect": "once_per_process"}


__all__ = [
    "COMPOSITES",
    "MAX_PROMPT_CHARS",
    "NOT_SETTABLE",
    "TAKES_EFFECT",
    "SettingRefusedError",
    "SettingRegisterError",
    "activate_prompt_version",
    "check_configuration",
    "checked_registers",
    "create_missing_rows",
    "keys_overview",
    "new_prompt_version",
    "next_start",
    "prompt_version",
    "prompt_versions",
    "read_aloud_voices",
    "remove_key",
    "row_facts",
    "set_configuration",
    "set_key",
]
