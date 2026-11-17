"""Shared material for the tests of the symbol catalog (order 49).

## Derived, not known

> **Mengen gegen die Lieferung abgeleitet**, nicht als Literal: 69 Klassen, 388
> Symbole, 388 Erklärungen, 51 Themenklassen ohne leere, 7 Karten ohne
> Notationen.
>
> — order 49, "Nachweis", quoted, not translated

The numbers in that sentence are what the delivery of 2026-09-26 holds. No test
of the catalog writes them down: every test asks `facts()` below, which reads
`symbol-taxonomie/` **with nothing but `json`** — not through the host's import,
whose result it is the measure of. A delivery that grows by a symbol moves the
expectation with it; a host that loses one does not.

## Floors

A set that is read can be read empty. Each derived set therefore carries a
floor (`MIN_*`), asserted where the set is built: far below the delivery, far
above nothing. They are numbers and not collections, and they say "this is a
catalog", not "this is that catalog".

## Mutations run on copies

`documents()` hands out a deep copy; `write_delivery()` writes a copy into a
directory of the test. The symbol tree is another agent's and is only ever
read. The schemas are **not** copied: a test names the real ones
(`SCHEMA_ROOT`), because a rebuilt contract checks what the test wishes for.
"""

from __future__ import annotations

import copy
import json
import pathlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from tests.conftest import TAXONOMIE

#: The five files of a delivery, as the symbol tree names them.
CATALOG_FILES = (
    "klassen-v2.json",
    "symbole-v2.json",
    "symbole-v3.json",
    "explanation-order-v2.json",
    "migration-klassen.json",
)

#: The three schemas the import applies, and the one they refer into.
CATALOG_SCHEMAS = (
    "klassen-v2.schema.json",
    "symbole-v2.schema.json",
    "symbole-v3.schema.json",
    "symbole.schema.json",
)

CLASS_DOCUMENT, BASE_DOCUMENT, SYMBOL_DOCUMENT, ORDER_DOCUMENT, MIGRATION_DOCUMENT = CATALOG_FILES

#: Where the real schemas lie.
SCHEMA_ROOT: pathlib.Path = TAXONOMIE / "schema"

#: Floors of the derived sets — see the module head.
MIN_CLASSES = 20
MIN_TOPICS = 10
MIN_STAGES = 2
MIN_SYMBOLS = 150
MIN_FORMS = 6
MIN_MIGRATION_LINES = 10

#: A language no delivery declares — test material, never stock.
ZZ = "zz"

_cache: dict[str, Any] = {}


def documents() -> dict[str, Any]:
    """The five documents of the real delivery — a **fresh deep copy** each time."""
    if not _cache:
        for name in CATALOG_FILES:
            _cache[name] = json.loads((TAXONOMIE / name).read_text(encoding="utf-8"))
    return copy.deepcopy(_cache)


def encode(document: Any) -> bytes:
    """A document the way the symbol tree writes a file."""
    return (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_delivery(target: pathlib.Path, files: Mapping[str, Any]) -> pathlib.Path:
    """Writes the five documents into `target`. No schema: see the module head."""
    target.mkdir(parents=True, exist_ok=True)
    for name in CATALOG_FILES:
        (target / name).write_bytes(encode(files[name]))
    return target


def mutated(target: pathlib.Path, change: Callable[[dict[str, Any]], None]) -> pathlib.Path:
    """A copy of the real delivery with one change applied."""
    files = documents()
    change(files)
    return write_delivery(target, files)


def kind_of_class(record: Mapping[str, Any]) -> str:
    """What a delivered class is — spelled out here a second time **on purpose**:
    the tests must not ask the code under test what a topic is.
    """
    if record["axis"] == "stufe":
        return "stage"
    if record.get("art") == "notation":
        return "notation"
    return "topic" if record.get("parent_id") else "superclass"


def symbol_record(files: Mapping[str, Any], symbol_id: str) -> dict[str, Any]:
    """The V3 record of one symbol — the object inside `files`, not a copy."""
    for record in files[SYMBOL_DOCUMENT]["symbole"]:
        if record["id"] == symbol_id:
            found: dict[str, Any] = record
            return found
    raise AssertionError(f"the delivery holds no symbol {symbol_id!r}")


def base_record(files: Mapping[str, Any], symbol_id: str) -> dict[str, Any]:
    """The V2 record of one symbol — the object inside `files`, not a copy."""
    for record in files[BASE_DOCUMENT]["symbole"]:
        if record["id"] == symbol_id:
            found: dict[str, Any] = record
            return found
    raise AssertionError(f"the delivery holds no symbol {symbol_id!r}")


@dataclass(frozen=True)
class Facts:
    """What the delivery holds — counted here, with `json` alone."""

    fallback_locale: str
    locales: frozenset[str]
    class_ids: tuple[str, ...]
    #: Class ids by kind, in the order of the file.
    superclasses: tuple[str, ...]
    topics: tuple[str, ...]
    notation: tuple[str, ...]
    stages: tuple[str, ...]
    symbol_ids: tuple[str, ...]
    #: Symbols per form (`explanation_kind`).
    forms: Mapping[str, int]
    #: How many class ids the symbols carry together, the stages among them.
    assignments: int
    #: Symbols per class id.
    members: Mapping[str, int]
    #: Greek letter cards without a canonical notation, per locale.
    cards_without_notations: Mapping[str, tuple[str, ...]]
    #: The most canonical notations any card carries.
    most_notations: int
    order_ranks: int
    migration_lines: int
    #: The old class ids that are no class of this delivery.
    retired_classes: tuple[str, ...]
    #: Symbols that carry an insert template.
    with_insert: tuple[str, ...]

    @property
    def namable(self) -> frozenset[str]:
        """The classes a subexercise — and a symbol — can name."""
        return frozenset(self.topics) | frozenset(self.notation) | frozenset(self.stages)

    @property
    def offered_to_the_model(self) -> tuple[str, ...]:
        """Topics and stages, in the order of the file — module A's class block."""
        offered = set(self.topics) | set(self.stages)
        return tuple(name for name in self.class_ids if name in offered)


def facts(files: Mapping[str, Any] | None = None) -> Facts:
    """The facts of a delivery — of the real one when none is handed in.

    Every floor is asserted here: a delivery that cannot be read, or reads
    empty, turns every test red that asks for a fact, instead of green over an
    empty set.
    """
    files = documents() if files is None else files
    classes = files[CLASS_DOCUMENT]["klassen"]
    symbols = files[SYMBOL_DOCUMENT]["symbole"]
    by_kind: dict[str, list[str]] = {"superclass": [], "topic": [], "notation": [], "stage": []}
    for record in classes:
        by_kind[kind_of_class(record)].append(record["id"])
    forms: dict[str, int] = {}
    members: dict[str, int] = {}
    locales: set[str] = set()
    without: dict[str, list[str]] = {}
    most = 0
    for record in symbols:
        forms[record["explanation_kind"]] = forms.get(record["explanation_kind"], 0) + 1
        for class_id in record["class_ids"]:
            members[class_id] = members.get(class_id, 0) + 1
        locales.update(record["label"], record["explanation"])
        if record["explanation_kind"] == "greek_letter":
            for locale, content in record["explanation_content"].items():
                notations = content["greek_letter"]["canonical_notations"]
                most = max(most, len(notations))
                if not notations:
                    without.setdefault(locale, []).append(record["id"])
    for record in classes:
        locales.update(record["label"], record["description"])
    migration = files[MIGRATION_DOCUMENT]
    class_ids = tuple(record["id"] for record in classes)

    assert len(classes) >= MIN_CLASSES, len(classes)
    assert len(by_kind["topic"]) >= MIN_TOPICS, len(by_kind["topic"])
    assert len(by_kind["stage"]) >= MIN_STAGES, len(by_kind["stage"])
    assert len(symbols) >= MIN_SYMBOLS, len(symbols)
    assert len(forms) >= MIN_FORMS, sorted(forms)
    assert len(migration) >= MIN_MIGRATION_LINES, len(migration)
    assert locales, "the delivery carries no language at all"

    return Facts(
        fallback_locale=str(files[SYMBOL_DOCUMENT]["fallback_locale"]),
        locales=frozenset(locales),
        class_ids=class_ids,
        superclasses=tuple(by_kind["superclass"]),
        topics=tuple(by_kind["topic"]),
        notation=tuple(by_kind["notation"]),
        stages=tuple(by_kind["stage"]),
        symbol_ids=tuple(record["id"] for record in symbols),
        forms=forms,
        assignments=sum(len(record["class_ids"]) for record in symbols),
        members=members,
        cards_without_notations={locale: tuple(ids) for locale, ids in without.items()},
        most_notations=most,
        order_ranks=len(files[ORDER_DOCUMENT]["symbols"]),
        migration_lines=len(migration),
        retired_classes=tuple(name for name in migration if name not in class_ids),
        with_insert=tuple(record["id"] for record in symbols if "insert" in record),
    )


def first_symbol_of_form(files: Mapping[str, Any], form: str) -> dict[str, Any]:
    """The first symbol whose explanation has this form — chosen from the data."""
    for record in files[SYMBOL_DOCUMENT]["symbole"]:
        if record["explanation_kind"] == form:
            found: dict[str, Any] = record
            return found
    raise AssertionError(f"the delivery holds no explanation of the form {form!r}")


def greek_card(files: Mapping[str, Any], *, notations: bool) -> dict[str, Any]:
    """A Greek letter card with canonical notations, or one without — from the data."""
    fallback = files[SYMBOL_DOCUMENT]["fallback_locale"]
    for record in files[SYMBOL_DOCUMENT]["symbole"]:
        if record["explanation_kind"] != "greek_letter":
            continue
        listed = record["explanation_content"][fallback]["greek_letter"]["canonical_notations"]
        if bool(listed) == notations:
            found: dict[str, Any] = record
            return found
    raise AssertionError(f"the delivery holds no Greek card with notations={notations}")
