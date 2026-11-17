"""What the console shows and sets of the symbol catalog — the view "Symbole" (order 49 §6).

> **Lino ändert Texte, Kartenaussagen, Klassenzuordnungen und die Grundzeichen
> in der Konsole**, geprüft nur auf ihre Form. Ein späterer Import überschreibt
> das nie still.
>
> — order 49, "Die eine Zusicherung", quoted, not translated

## The check is the import's check

> Die Prüfung ist **dieselbe Funktion** wie beim Import […].
>
> — order 49 §6, quoted

Nothing in this file judges a symbol. `check_symbol()` and `set_symbol()` hand
the change to `app/storage/symbol_catalog`, which lays it over the stored record
and asks `judge_catalog()` — the function the import asks before it writes. A
finding comes back in that function's own words; this file adds a reason code
and the German lives in `static/console.js`.

**First check, then set**, as since order 45: `check_symbol()` reads and says
what `set_symbol()` would do; the same function decides both, so the question
and the write cannot disagree. A refused change changes nothing.

## What the console may change — and what it may not

| May | May not |
|---|---|
| the labels, per language the symbol has | a new symbol, a new class |
| the typed content of a card, per language | the form of a card |
| the canonical notations of a letter card, `no_canonical_use` | the LaTeX, the insert template |
| the speech form, per language | a new language |
| the topic and notation classes, and the stage | the writing order |

"Typed content" is the summary, the example, the block of the form and the
notes; "the form" is `explanation_kind`.

> Neue Symbole oder neue Klassen in der Konsole gehören **nicht** dazu:
> Struktur entsteht in der Taxonomie.
>
> — order 49 §6, quoted

The card itself — the Markdown a learner reads — is **never sent**: the host
composes it from the content it accepted, so a card cannot say something else
than its content.

The base symbols are a configuration row and are set where rows are set
(`app/admin/setting.py`, with the rule over the catalog as a composite). The
view shows them next to the symbols; this file reads them for that.

## The record of a change

> Jede Änderung steht im Protokoll wie die Konfigurationsänderungen.
>
> — order 49 §6, quoted

A configuration change leaves two traces in this host, and a symbol change
leaves the same two: the **time at the row** (`config.updated_at` there,
`symbols.edited_at` here — shown in the view, and the mark the import refuses
on), and the **request line of the log** with path, status and request id. On
top of that a symbol change writes one line of its own, `symbol_changed`, with
the id of the symbol — an id of the master data, never a text somebody typed.
There is no table of changes for either; the report to order 49 says so.

## No SQL and no German in this file

Like every file of this package (`tests/integration/test_admin_console.py`).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from app.admin.setting import SettingRefusedError
from app.storage.datenbank import Datenbank
from app.storage.konfiguration import (
    MAX_BASE_SYMBOLS,
    Konfiguration,
    KonfigurationsError,
)
from app.storage.symbol_catalog import (
    BASE_SYMBOLS_ROW,
    STAGE_RULE_ROW,
    CatalogMissingError,
    ChangeVerdict,
    LocaleTexts,
    NoSuchSymbolError,
    SymbolChange,
    SymbolChangeRefusedError,
    base_symbol_findings,
    class_kind,
    delivery_files,
    edited_symbols,
    judge_change,
    read_catalog,
    set_symbol_checked,
    split_base_symbols,
)
from app.storage.symbol_forms import (
    KIND_FIELDS,
    MAX_CANONICAL_NOTATIONS,
    MAX_CONTEXTS,
    MAX_LABEL,
    MAX_LATEX,
    MAX_NO_CANONICAL_USE,
    MAX_SPEECH_TEXT,
    MAX_STRUCTURE_PARTS,
    MAX_SUMMARY,
    MAX_TEXT,
    MIN_CONTEXTS,
    MIN_STRUCTURE_PARTS,
    NOTE_FIELDS,
    SPEECH_MODES,
    typed_locales,
)
from app.storage.symbolstammdaten import STAGE, LieferungError

logger = logging.getLogger("tih.admin")

#: When a changed symbol takes effect — the catalog is read at every request.
TAKES_EFFECT = "per_request"

#: Reason codes of this file. The sentences are in `static/console.js`.
REASON_NO_CATALOG = "symbol_catalog_missing"
REASON_NO_SYMBOL = "no_symbol"
REASON_REFUSED = "symbol_change_refused"


def _catalog_missing(fehler: Exception) -> SettingRefusedError:
    # The sentence names the import command; it is a sentence of the host, about
    # the host, and stands in the answer like a refused configuration value does.
    return SettingRefusedError(REASON_NO_CATALOG, (str(fehler),), missing=True)


def _row(konfiguration: Konfiguration, key: str) -> tuple[str | None, str | None]:
    """`(value, finding)` of a row — read with the checked reader, never guessed."""
    try:
        return str(konfiguration.lies(key)), None
    except KonfigurationsError as fehler:
        return None, str(fehler)


def overview(datenbank: Datenbank) -> dict[str, Any]:
    """**Reads.** The list the search runs over, the classes, and the palette's rows.

    Per symbol what a search needs — id, formula, labels, classes, stage, form,
    and whether the console changed it — and nothing of the cards: those are
    loaded per symbol (`entry()`).
    """
    try:
        catalog = read_catalog(datenbank)
    except CatalogMissingError as fehler:
        raise _catalog_missing(fehler) from fehler
    konfiguration = Konfiguration(datenbank)
    edited = dict(edited_symbols(datenbank))
    stages = {
        str(record["id"]) for record in catalog.class_records if class_kind(record) == STAGE
    }
    symbols = [
        {
            "id": record["id"],
            "latex": record["latex"],
            "label": record["label"],
            "explanationKind": record["explanation_kind"],
            "stageClassId": next(name for name in record["class_ids"] if name in stages),
            "classIds": [name for name in record["class_ids"] if name not in stages],
            "editedAt": edited.get(str(record["id"])),
        }
        for record in catalog.symbol_records
    ]
    base_value, base_finding = _row(konfiguration, BASE_SYMBOLS_ROW)
    if base_value is not None and base_finding is None:
        # The range of the row beyond its pattern: ids of the catalog, each once.
        beyond = base_symbol_findings(base_value, (symbol["id"] for symbol in symbols))
        base_finding = " ".join(beyond) or None
    rule_value, rule_finding = _row(konfiguration, STAGE_RULE_ROW)
    return {
        "fallbackLocale": catalog.fallback_locale,
        "classes": [
            {
                "id": record["id"],
                "kind": class_kind(record),
                "parentId": record.get("parent_id"),
                "label": record["label"],
            }
            for record in catalog.class_records
        ],
        "symbols": symbols,
        "editedSinceImport": sorted(edited),
        "baseSymbols": {
            "row": BASE_SYMBOLS_ROW,
            "value": base_value,
            "ids": [] if base_value is None else split_base_symbols(base_value),
            "maximum": MAX_BASE_SYMBOLS,
            "finding": base_finding,
        },
        "stageRule": {"row": STAGE_RULE_ROW, "value": rule_value, "finding": rule_finding},
        "delivery": {"files": delivery_files(datenbank)},
        "takesEffect": TAKES_EFFECT,
    }


def _limits() -> dict[str, Any]:
    """The numbers of the form, for the hints of the editor — read from the form
    function's module, so that the page cannot name another number than the check.
    """
    return {
        "label": MAX_LABEL,
        "summary": MAX_SUMMARY,
        "text": MAX_TEXT,
        "latex": MAX_LATEX,
        "speechText": MAX_SPEECH_TEXT,
        "noCanonicalUse": MAX_NO_CANONICAL_USE,
        "canonicalNotations": MAX_CANONICAL_NOTATIONS,
        "structureParts": [MIN_STRUCTURE_PARTS, MAX_STRUCTURE_PARTS],
        "contexts": [MIN_CONTEXTS, MAX_CONTEXTS],
        "blockFields": {kind: list(fields) for kind, fields in KIND_FIELDS.items()},
        "noteFields": list(NOTE_FIELDS),
        "speechModes": list(SPEECH_MODES),
    }


def entry(datenbank: Datenbank, symbol_id: str) -> dict[str, Any] | None:
    """**Reads.** One symbol with everything the editor is loaded with.

    The typed content and the speech come **in the shape of the catalog** — the
    shape `check_symbol()` and `set_symbol()` take back, and the one the form
    function judges. `None`: there is no such symbol.
    """
    try:
        catalog = read_catalog(datenbank)
    except CatalogMissingError as fehler:
        raise _catalog_missing(fehler) from fehler
    record = catalog.symbol(symbol_id)
    if record is None:
        return None
    stages = {
        str(item["id"]) for item in catalog.class_records if class_kind(item) == STAGE
    }
    typed = typed_locales(record)
    return {
        "symbolId": record["id"],
        "latex": record["latex"],
        "unicode": record["unicode"],
        "insert": record.get("insert"),
        "explanationKind": record["explanation_kind"],
        "label": record["label"],
        "stageClassId": next(name for name in record["class_ids"] if name in stages),
        "classIds": [name for name in record["class_ids"] if name not in stages],
        "texts": {
            locale: {
                "markdown": markdown,
                "typed": locale in typed,
                "content": record["explanation_content"].get(locale),
                "speech": record["speech"].get(locale),
                # Why this form was chosen — shown, not set: the form of a card
                # is structure, and structure comes from the symbol tree.
                "formatReason": record["format_reason"].get(locale),
            }
            for locale, markdown in record["explanation"].items()
        },
        "sources": record["quelle"],
        "uncertain": record.get("unsicher"),
        "uncertainReason": record.get("unsicher_grund"),
        "editedAt": dict(edited_symbols(datenbank)).get(str(record["id"])),
        "fallbackLocale": catalog.fallback_locale,
        "limits": _limits(),
        "takesEffect": TAKES_EFFECT,
    }


def _change(payload: Mapping[str, Any]) -> SymbolChange:
    """The request as the storage layer takes it. `None` stays "unchanged"."""
    texts = {
        str(locale): LocaleTexts(content=part.get("content"), speech=part.get("speech"))
        for locale, part in (payload.get("texts") or {}).items()
    }
    return SymbolChange(
        symbol_id=str(payload["symbol_id"]),
        label=payload.get("label"),
        class_ids=payload.get("class_ids"),
        stage_class_id=payload.get("stage_class_id"),
        texts=texts,
    )


def _verdict_json(verdict: ChangeVerdict) -> dict[str, Any]:
    return {
        "symbolId": verdict.symbol_id,
        "accepted": verdict.accepted,
        "findings": list(verdict.findings),
        "unresolved": list(verdict.unresolved),
        "changed": list(verdict.fields),
        "takesEffect": TAKES_EFFECT,
    }


def check_symbol(datenbank: Datenbank, payload: Mapping[str, Any]) -> dict[str, Any]:
    """**Reads.** Would `set_symbol()` accept this change? The same function
    decides both (`symbol_catalog.judge_change` and `.set_symbol_checked` share
    one judgement), and a test holds this answer against the behaviour of the
    other.
    """
    try:
        verdict = judge_change(datenbank, _change(payload))
    except NoSuchSymbolError as fehler:
        raise SettingRefusedError(REASON_NO_SYMBOL, missing=True) from fehler
    except CatalogMissingError as fehler:
        raise _catalog_missing(fehler) from fehler
    return {**_verdict_json(verdict), "refusal": None if verdict.accepted else REASON_REFUSED}


def set_symbol(
    datenbank: Datenbank, payload: Mapping[str, Any], *, jetzt: datetime
) -> dict[str, Any]:
    """**Writes `symbols`, `symbol_class_members` and `symbol_explanations` — the
    rows of one symbol, and nothing else.** Check, then write, in one
    transaction; a refused change never reaches a row.

    A change that moves nothing writes nothing and leaves no mark: a symbol
    nobody changed must not stand in the way of the next import.
    """
    try:
        verdict = set_symbol_checked(datenbank, _change(payload), now=jetzt)
    except SymbolChangeRefusedError as fehler:
        raise SettingRefusedError(REASON_REFUSED, fehler.verdict.findings) from fehler
    except NoSuchSymbolError as fehler:
        raise SettingRefusedError(REASON_NO_SYMBOL, missing=True) from fehler
    except CatalogMissingError as fehler:
        raise _catalog_missing(fehler) from fehler
    except LieferungError as fehler:
        # A stored catalog that cannot be read as one (a column that is no JSON
        # object): said as a refusal of this change, in the reader's words.
        raise SettingRefusedError(REASON_REFUSED, (str(fehler),)) from fehler
    if verdict.changed:
        logger.info(
            "symbol changed in the console",
            extra={"event": "symbol_changed", "symbol_id": verdict.symbol_id},
        )
    edited = dict(edited_symbols(datenbank))
    return {**_verdict_json(verdict), "editedAt": edited.get(verdict.symbol_id)}


__all__ = [
    "REASON_NO_CATALOG",
    "REASON_NO_SYMBOL",
    "REASON_REFUSED",
    "TAKES_EFFECT",
    "check_symbol",
    "entry",
    "overview",
    "set_symbol",
]
