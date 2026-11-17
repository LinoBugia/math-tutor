"""The symbol catalog as the browser receives it — `GET /api/symbol-catalog` (order 49 §5).

> Nach 49 ist die **Datenbank** zur Laufzeit die Wahrheit, für Host **und**
> Client. Der Client baut keinen Katalog mehr aus Dateien ein.
>
> — decision of 2026-10-02 §4, quoted, not translated

One function, `catalog_view()`: it reads the stored catalog
(`app/storage/symbol_catalog.read_catalog`) and the two rows of the palette, and
puts both into the closed wire model (`app/contracts/common.SymbolCatalog`).
Nothing is cached: a change in the console is in the next answer, which is what
Grundsatz K promises for a row and what order 49 promises for a symbol.

## The revision is a hash of the answer

> Trägt eine **Fassungskennung**, die sich bei jeder Änderung ändert, damit der
> Client zwischenspeichern kann.
>
> — order 49 §5, quoted

A counter or a time stamp would change when *somebody remembered* to move it —
the console, the import, `konfiguration-setzen`, a hand with an SQLite tool —
and the fourth one never would. A hash of everything else in the answer changes
because the answer does: with a label, a class assignment, a base symbol, the
stage rule, the fallback language. It is the same for two hosts with the same
catalog, and it does not change when nothing does (an import of the same
delivery, a restart).

What it costs: the answer has to be built to know its revision. There is no
"has it changed?" that is cheaper than the answer itself; the route does not
answer conditional requests. Named in the report to order 49 as a limit, with
the measured size and time of the answer.

## What is not in the answer

No sheet, no subexercise, no solution — nothing that could move when one is
written. And of the catalog itself not the notes of its authors: why a form was
chosen, the sources, the mark "uncertain", the superseded one-sentence
explanation. They stay in the database and in the export.

## A catalog that cannot be read is a refusal, not an empty palette

A database without an import, a base symbol the catalog does not have, a stage
rule outside its two values: `service_not_ready`, with a reason code. Never an
empty list, and never the default in place of a row — "ein unzulässiger Wert
führt zu lautem Abbruch, nie zu stillem Ersatzverhalten" (Grundsatz K). The
host asks the same questions at its start (`symbol_catalog.demand_catalog`), so
in operation this is the answer to a row changed *while it runs*.

The same answer — `symbol_catalog_unreadable` — stands for a stored card that
is not of the shape the answer has. Every write of the host is judged, so such
a card was written past it; the route then hands out nothing, and
`python -m tools.datenbank symbol-catalog-export` names the finding in words.
A member the model does not declare ends the same way: no catalog leaves the
host with it.

## The same catalog for the read-aloud

`catalog_speech()` hands the read-aloud (`app/oracle/tutor_voice.py`) the way
the stored catalog speaks — read per call, by the same reader, and with the
same refusal when it cannot be read. It stands here and not in the composition
root because this is the file of `app/oracle` that reads the catalog; the
formulas themselves are rewritten at one place only, `app/oracle/spoken_math.py`.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError

from app.contracts.common import SymbolCatalog
from app.core.errors import ErrorCode, HostError
from app.oracle.spoken_math import SpeechRules, speech_rules
from app.storage.datenbank import Datenbank
from app.storage.konfiguration import Konfiguration, KonfigurationsError
from app.storage.symbol_catalog import (
    STAGE_RULE_ROW,
    Catalog,
    CatalogMissingError,
    base_symbols,
    class_kind,
    read_catalog,
)
from app.storage.symbolstammdaten import STAGE, LieferungError

logger = logging.getLogger("tih.oracle")

#: Reason codes of a refusal — self-made metadata, never a value of a row.
REASON_NO_CATALOG = "symbol_catalog_missing"
REASON_PALETTE_ROW = "symbol_palette_row_refused"
REASON_UNREADABLE = "symbol_catalog_unreadable"



def _examples(speech: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The examples of a speech form, in one shape for the four modes.

    The catalog writes one example under `test` (name, pattern, silent) and
    several under `tests` (contextual). On the wire it is one list.
    """
    stored = speech["tests"] if "tests" in speech else [speech["test"]]
    return [
        {
            "latex": example["latex"],
            "spoken": example["spoken"],
            "values": dict(example.get("values", {})),
            "readingIndex": example.get("reading_index"),
        }
        for example in stored
    ]


def _speech(speech: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "mode": speech["mode"],
        "primary": speech.get("primary"),
        "alternatives": list(speech.get("alternatives", [])),
        "roles": dict(speech.get("roles", {})),
        "readings": [
            {
                "when": reading["when"],
                "primary": reading["primary"],
                "alternatives": list(reading["alternatives"]),
                "roles": dict(reading["roles"]),
            }
            for reading in speech.get("readings", [])
        ],
        "examples": _examples(speech),
    }


def _camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(part.capitalize() for part in rest)


def _block(block: Any) -> Any:
    """A typed block with its members in wire spelling — lists and objects alike."""
    if isinstance(block, dict):
        return {_camel(str(name)): _block(value) for name, value in block.items()}
    if isinstance(block, list):
        return [_block(item) for item in block]
    return block


def _content(kind: str, content: Mapping[str, Any]) -> dict[str, Any]:
    block = dict(content[kind])
    if kind == "greek_letter":
        # The statement stands on the card instead of the heading when there is
        # no canonical notation; with notations the catalog carries no such
        # member, and the wire says `null`.
        block.setdefault("no_canonical_use", None)
    return {
        "summary": content["summary"],
        "exampleLatex": content["example_latex"],
        _camel(kind): _block(block),
        # A list, in the stored order: the order of the notes is content.
        "notes": [
            {"kind": name, "text": text} for name, text in content.get("notes", {}).items()
        ],
    }


def _symbol(record: Mapping[str, Any], stages: frozenset[str]) -> dict[str, Any]:
    kind = str(record["explanation_kind"])
    typed = record["explanation_content"]
    class_ids = [str(name) for name in record["class_ids"]]
    return {
        "id": record["id"],
        "latex": record["latex"],
        "unicode": record["unicode"],
        "insert": record.get("insert"),
        "label": dict(record["label"]),
        "stageClassId": next(name for name in class_ids if name in stages),
        "classIds": [name for name in class_ids if name not in stages],
        "explanationKind": kind,
        "explanations": {
            locale: {
                "markdown": markdown,
                "content": _content(kind, typed[locale]) if locale in typed else None,
                "speech": _speech(record["speech"][locale]) if locale in typed else None,
            }
            for locale, markdown in record["explanation"].items()
        },
    }


def _body(catalog: Catalog, base: list[str], stage_rule: str) -> dict[str, Any]:
    """The answer without its revision — in wire spelling, in the catalog's order."""
    classes = [
        {
            "id": record["id"],
            "kind": class_kind(record),
            "parentId": record.get("parent_id"),
            "label": dict(record["label"]),
            "description": dict(record["description"]),
        }
        for record in catalog.class_records
    ]
    stage_order = [entry["id"] for entry in classes if entry["kind"] == STAGE]
    stages = frozenset(stage_order)
    return {
        "contract": SymbolCatalog.model_fields["contract"].default,
        "fallbackLocale": catalog.fallback_locale,
        "stageRule": stage_rule,
        "stageOrder": stage_order,
        "baseSymbols": base,
        "classes": classes,
        "symbols": [_symbol(record, stages) for record in catalog.symbol_records],
        "writingOrder": [
            {
                "rank": entry["rank"],
                "symbolId": entry["symbol_id"],
                "priorityTopic": entry["priority_topic"],
                "notationClass": entry.get("notation_class"),
            }
            for entry in catalog.order_entries
        ],
    }


def revision_of(body: Mapping[str, Any]) -> str:
    """The hash of an answer without its member `revision` — see the module head.

    Canonical: keys sorted, no blanks, characters as written. The order of
    lists stays, because it is content (the classes, the stages, the notes).
    """
    canonical = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _refused(reason: str, module: str = "oracle") -> HostError:
    logger.error(
        "symbol catalog refused", extra={"event": "symbol_catalog_refused", "reason": reason}
    )
    return HostError(ErrorCode.SERVICE_NOT_READY, {"module": module, "reason": reason})


def catalog_view(datenbank: Datenbank, konfiguration: Konfiguration) -> SymbolCatalog:
    """The catalog of this instance as the closed answer of the client realm.

    Raises `HostError(service_not_ready)` with a reason code when the catalog
    or one of the two rows of the palette cannot be read — never an answer with
    something left out.
    """
    try:
        catalog = read_catalog(datenbank, konfiguration=konfiguration)
    except CatalogMissingError as fehler:
        raise _refused(REASON_NO_CATALOG) from fehler
    except (KonfigurationsError, LieferungError, ValueError) as fehler:
        # `ValueError`: a stored document that is no JSON — a row written past the host.
        raise _refused(REASON_UNREADABLE) from fehler
    try:
        base = base_symbols(konfiguration, (record["id"] for record in catalog.symbol_records))
        stage_rule = konfiguration.auswahl(STAGE_RULE_ROW)
    except KonfigurationsError as fehler:
        raise _refused(REASON_PALETTE_ROW) from fehler

    # Validated into the closed model: a member the model does not declare is
    # refused here, whatever put it into the body. So is a stored card that is
    # not of the shape the model has — every write is judged, so that is a row
    # written past the host. Either way the answer is the refusal this module
    # promises, not a 500: `python -m tools.datenbank symbol-catalog-export`
    # says what is wrong, in words.
    try:
        unnumbered = SymbolCatalog.model_validate(
            {**_body(catalog, base, stage_rule), "revision": ""}
        )
    except (ValidationError, KeyError, TypeError, AttributeError) as fehler:
        raise _refused(REASON_UNREADABLE) from fehler
    # The hash runs over **what leaves the host** — the answer as the model
    # writes it, every `null` included —, so that a client can recompute it from
    # the body it received.
    answer = unnumbered.model_dump(mode="json", by_alias=True, exclude={"revision"})
    return unnumbered.model_copy(update={"revision": revision_of(answer)})


def catalog_speech(datenbank: Datenbank, konfiguration: Konfiguration) -> SpeechRules:
    """How the stored catalog speaks — what the read-aloud prepares its
    formulas with (order 49 §4). Read per call, like the catalog itself.

    A catalog that cannot be read is the same refusal as on the catalog's own
    route, not a read-aloud that silently falls back to spelling LaTeX: the
    operator would hear a worse tutor and see nothing.
    """
    try:
        return speech_rules(read_catalog(datenbank, konfiguration=konfiguration).symbol_records)
    except CatalogMissingError as fehler:
        raise _refused(REASON_NO_CATALOG, module="tutor") from fehler
    except (
        KonfigurationsError,
        LieferungError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ) as fehler:
        # Beyond the two storage errors: speech of a shape no write of the host
        # leaves — a row written past it.
        raise _refused(REASON_UNREADABLE, module="tutor") from fehler


__all__ = [
    "REASON_NO_CATALOG",
    "REASON_PALETTE_ROW",
    "REASON_UNREADABLE",
    "catalog_speech",
    "catalog_view",
    "revision_of",
]
