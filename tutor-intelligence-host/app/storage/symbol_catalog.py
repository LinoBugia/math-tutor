"""**The symbol catalog in the database** — import, read, change, export (order 49).

> Nach 49 kommt **jeder** Symbolinhalt zur Laufzeit aus der Datenbank: Klassen,
> Symbole, Erklärungen in sechs Formen, Sprechweise, Schreibreihenfolge und die
> Grundzeichen. […] **Lino ändert Texte, Kartenaussagen, Klassenzuordnungen und
> die Grundzeichen in der Konsole**, geprüft nur auf ihre Form. Ein späterer
> Import überschreibt das nie still.
>
> — order 49, "Die eine Zusicherung", quoted, not translated

## One shape in the middle

Everything here turns around **the five documents of the delivery**, as they
lie in `symbol-taxonomie/`:

```text
klassen-v2.json             the classes: superclasses, topics, notation groups, stages
symbole-v2.json             the symbols with their one or two sentences (superseded)
symbole-v3.json             the symbols with one explanation in one of six forms
explanation-order-v2.json   the rank of every symbol in the writing order
migration-klassen.json      old class -> new classes
```

`Catalog` holds exactly these five. There are four ways around it, and each is
one function:

```text
files     --read_delivery()-->   Catalog   --import_catalog()-->  database
database  --read_catalog()-->    Catalog   --write_export()-->    files
database  --read_catalog()-->    Catalog   --apply_change()-->    Catalog (the candidate)
Catalog   --judge_catalog()-->   findings
```

Because the import, the console and the export all pass through the same shape,
three things follow that would otherwise have to be promised:

* **The console is checked by the function the import is checked by.**
  `judge_catalog()` judges a delivered catalog before it is written, and the
  stored catalog *with the operator's change laid over it* before that change is
  written. There is no second set of rules (`app/storage/symbol_forms.py` holds
  the form rules, per symbol).
* **The round trip is exact.** What `read_catalog()` gives back for an imported
  delivery is the delivery — the documents are equal, and the files the export
  writes for today's delivery are byte for byte the files that came in.
* **A change in the console appears in the export**, because the export reads
  the same rows the console wrote.

## The import contract

The three schemas of the delivery are applied **before anything is written**
(`app/storage/schemapruefung.py`): `klassen-v2.schema.json`,
`symbole-v2.schema.json`, `symbole-v3.schema.json`. Then `judge_catalog()` asks
what a schema cannot: that every class id points at a class of the right kind,
that the two symbol files agree, that every delivered card is the composition of
its typed content, that no topic is empty.

`symbole-v2.json` is read for exactly two things: its schema is part of the
contract the order names, and its `explanation` is the one member of the
delivery that `symbole-v3.json` does not carry. Everything else in it must be
what the V3 file says — a second truth about a label would be refused.

## An import never overwrites a change of the console silently

A symbol the console changed carries `symbols.edited_at`. `import_catalog()`
asks for such rows **inside the transaction that would write** and refuses,
naming the symbols, unless the caller says `overwrite_console_changes=True` —
the switch of the command line. Refused means: nothing was written.

## The class vocabulary of the subexercises moves with the import

`subexercises.symbol_classes` of rows written before migration step 10 names
classes of the old vocabulary (`symbol_class_vocabulary = 1`). The import
rewrites each through the lines of `migration-klassen.json` and sets the row to
`2` — in the same transaction as the catalog, exactly once. **A class without a
line is a finding and is not guessed**: the import stops, names the subexercise
and the class, and leaves the database as it stood.

## Formulas the console may write

`judge_symbol()` holds every formula against "the commands that occur in a
formula of the catalog" (`symbol_forms.latex_findings`). For the console that
set is **the one of the last imported delivery**, kept in
`symbol_catalog_meta` — the formulas the symbol tree rendered. Derived from the
candidate itself, a new command would vouch for itself; derived from the stored
rows, taking the last integral sign out of a card would make it impossible to
put it back.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import pathlib
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final

from app.storage.datenbank import Datenbank
from app.storage.inhalte import MAX_SUBEXERCISE_CLASSES
from app.storage.konfiguration import (
    MAX_BASE_SYMBOLS,
    Konfiguration,
    KonfigurationsError,
    schreibe_in_transaktion,
)
from app.storage.schemapruefung import SchemaError, pruefe
from app.storage.symbol_forms import (
    LOCALE,
    SLUG,
    CardCompositionError,
    ClassKinds,
    FormContext,
    LatexVocabulary,
    compose_markdown,
    judge_symbol,
    latex_vocabulary,
    typed_locales,
)
from app.storage.symbolstammdaten import (
    CLASS_KINDS,
    FALLBACK_SCHLUESSEL,
    NOTATION,
    STAGE,
    SUPERCLASS,
    TOPIC,
    LieferungError,
    kind_of,
)

# --- The delivery -----------------------------------------------------------------

CLASS_FILE: Final = "klassen-v2.json"
SYMBOL_BASE_FILE: Final = "symbole-v2.json"
SYMBOL_FILE: Final = "symbole-v3.json"
ORDER_FILE: Final = "explanation-order-v2.json"
MIGRATION_FILE: Final = "migration-klassen.json"

#: The five files of a delivery, in the order they are read and written.
DELIVERY_FILES: Final = (CLASS_FILE, SYMBOL_BASE_FILE, SYMBOL_FILE, ORDER_FILE, MIGRATION_FILE)

SCHEMA_DIRECTORY: Final = "schema"
CLASS_SCHEMA: Final = "klassen-v2.schema.json"
SYMBOL_BASE_SCHEMA: Final = "symbole-v2.schema.json"
SYMBOL_SCHEMA: Final = "symbole-v3.schema.json"
#: The schema the two symbol schemas refer into (`symbole.schema.json#/$defs/…`).
REFERENCED_SCHEMAS: Final = ("symbole.schema.json",)

#: Which schema judges which file — the import contract of order 49 §1.
SCHEMA_OF: Final[Mapping[str, str]] = {
    CLASS_FILE: CLASS_SCHEMA,
    SYMBOL_BASE_FILE: SYMBOL_BASE_SCHEMA,
    SYMBOL_FILE: SYMBOL_SCHEMA,
}

#: The member of each document that holds the records. German where the
#: delivery writes it so.
CLASSES_KEY: Final = "klassen"
SYMBOLS_KEY: Final = "symbole"
ORDER_KEY: Final = "symbols"
ORDER_RULE_KEY: Final = "rule"

#: The members in which a V3 record differs from its V2 record, besides `explanation`.
V3_ONLY_FIELDS: Final = (
    "explanation_format",
    "explanation_kind",
    "format_reason",
    "explanation_content",
    "speech",
)

#: The two vocabularies a class list of a subexercise can be written in.
OLD_VOCABULARY: Final = 1
CURRENT_VOCABULARY: Final = 2

#: The rows of `symbol_catalog_meta`.
META_CLASS_HEADER: Final = "header.classes"
META_SYMBOL_BASE_HEADER: Final = "header.symbols_base"
META_SYMBOL_HEADER: Final = "header.symbols"
META_ORDER_RULE: Final = "writing_order.rule"
META_DELIVERY_FILES: Final = "delivery.files"
META_VOCABULARY: Final = "delivery.latex_vocabulary"
META_KEYS: Final = (
    META_CLASS_HEADER,
    META_SYMBOL_BASE_HEADER,
    META_SYMBOL_HEADER,
    META_ORDER_RULE,
    META_DELIVERY_FILES,
    META_VOCABULARY,
)

# --- The two configuration rows of the palette (order 49 §2) -----------------------

#: Which symbols are shown in every task, whatever its classes and stage.
BASE_SYMBOLS_ROW: Final = "symbols.base_symbols"
#: How the stage of a task selects: `cumulative` or `exact`.
STAGE_RULE_ROW: Final = "symbols.stage_rule"

#: The commands a refusal names, so that nobody has to look them up.
IMPORT_COMMAND: Final = "python -m tools.datenbank symbol-catalog-import"
EXPORT_COMMAND: Final = "python -m tools.datenbank symbol-catalog-export"
#: The switch that lets an import overwrite what the console changed.
OVERWRITE_SWITCH: Final = "--overwrite-console-changes"

#: How many findings a refusal spells out before it only counts.
_SHOWN_FINDINGS: Final = 10


class CatalogError(LieferungError):
    """The catalog — delivered, stored or changed — does not hold. **Nothing was
    written.** Carries every finding, not only the ones its message spells out.
    """

    def __init__(self, summary: str, findings: Sequence[str] = ()) -> None:
        shown = "; ".join(findings[:_SHOWN_FINDINGS])
        hidden = len(findings) - _SHOWN_FINDINGS
        more = f" (and {hidden} more)" if hidden > 0 else ""
        super().__init__(f"{summary}{': ' + shown + more if findings else ''}")
        self.summary = summary
        self.findings = tuple(findings)


class ImportRefusedError(CatalogError):
    """The database holds changes of the console, and nobody said the import may
    run over them. Nothing was written.

    The refusal says for every such symbol whether the delivery would really
    change it: one the delivery carries exactly as the console left it loses
    nothing — the decision about the switch should not need a diff by hand.
    """

    def __init__(self, would_change: Sequence[str], already_delivered: Sequence[str]) -> None:
        symbol_ids = sorted([*would_change, *already_delivered])
        lost = (
            f"would be OVERWRITTEN (the delivery says something else): {', '.join(would_change)}"
            if would_change
            else "none would be overwritten"
        )
        kept = (
            f"; already in the delivery as the console left them: {', '.join(already_delivered)}"
            if already_delivered
            else ""
        )
        super().__init__(
            f"{len(symbol_ids)} symbol(s) were changed in the console since the last import: "
            f"{lost}{kept}. Nothing was written. Either export first ({EXPORT_COMMAND}) and "
            f"carry the changes into the delivery, or import with {OVERWRITE_SWITCH}"
        )
        self.symbol_ids = tuple(symbol_ids)
        self.would_change = tuple(would_change)
        self.already_delivered = tuple(already_delivered)


class CatalogMissingError(CatalogError):
    """There is no usable catalog in this database yet — the import has not run."""


@dataclass(frozen=True)
class Catalog:
    """The catalog as **the five documents of the delivery** — see the module head."""

    classes: dict[str, Any]
    symbols_base: dict[str, Any]
    symbols: dict[str, Any]
    order: dict[str, Any]
    migration: dict[str, Any]

    @property
    def fallback_locale(self) -> str:
        return str(self.symbols.get("fallback_locale", ""))

    @property
    def class_records(self) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = self.classes[CLASSES_KEY]
        return records

    @property
    def symbol_records(self) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = self.symbols[SYMBOLS_KEY]
        return records

    @property
    def base_records(self) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = self.symbols_base[SYMBOLS_KEY]
        return records

    @property
    def order_entries(self) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = self.order[ORDER_KEY]
        return entries

    def documents(self) -> dict[str, dict[str, Any]]:
        """File name -> document, in the order of `DELIVERY_FILES`."""
        return {
            CLASS_FILE: self.classes,
            SYMBOL_BASE_FILE: self.symbols_base,
            SYMBOL_FILE: self.symbols,
            ORDER_FILE: self.order,
            MIGRATION_FILE: self.migration,
        }

    def symbol(self, symbol_id: str) -> dict[str, Any] | None:
        for record in self.symbol_records:
            if record.get("id") == symbol_id:
                return record
        return None


@dataclass(frozen=True)
class Delivery:
    """A catalog read from files, with the fingerprint of each file it came from."""

    catalog: Catalog
    #: File name -> sha256 of its bytes. Kept in the database, so that an export
    #: can say which files differ from what was imported.
    files: Mapping[str, str]


def class_kind(record: Mapping[str, Any]) -> str:
    """What a delivered class is — asked of `symbolstammdaten.kind_of()`, the one
    place that tells the four kinds apart, for a record and for a stored row.
    """
    return kind_of(record.get("axis"), record.get("art"), record.get("parent_id"))


def class_kinds(class_records: Iterable[Mapping[str, Any]]) -> ClassKinds:
    """The class ids by kind — what `judge_symbol()` holds a class list against."""
    found: dict[str, set[str]] = {kind: set() for kind in CLASS_KINDS}
    for record in class_records:
        found[class_kind(record)].add(str(record.get("id")))
    return ClassKinds(
        stages=frozenset(found[STAGE]),
        topics=frozenset(found[TOPIC]),
        notation=frozenset(found[NOTATION]),
        superclasses=frozenset(found[SUPERCLASS]),
    )


def encode(document: Any) -> bytes:
    """A document as the symbol tree writes its files: two spaces, UTF-8 as
    written, one line break at the end. The export uses it, and so the files it
    writes can be compared byte for byte.
    """
    return (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


# --- Reading a delivery ------------------------------------------------------------


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """`json.loads` keeps the last of two equal keys and says nothing. A line of
    the class migration that stands twice would be decided by its position.
    """
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate member {key!r}")
        result[key] = value
    return result


def _read_json(path: pathlib.Path) -> tuple[Any, str]:
    try:
        raw = path.read_bytes()
    except OSError as fehler:
        raise CatalogError(f"File not readable: {path}") from fehler
    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except ValueError as fehler:
        raise CatalogError(f"File is not valid JSON: {path} ({fehler})") from fehler
    return document, hashlib.sha256(raw).hexdigest()


def read_delivery(source: pathlib.Path, *, schemas: pathlib.Path | None = None) -> Delivery:
    """Reads and judges a delivery. **Writes nothing.**

    Order: the files, the three schemas, then `judge_catalog()`. A delivery that
    does not hold raises `CatalogError` (or the schema checker's
    `LieferungUngueltigError`) with every finding.

    `schemas` names the directory of the schemas when they do not lie in
    `<source>/schema` — an export carries the five documents and no schema, and
    it is read back against the schemas of the symbol tree.
    """
    documents: dict[str, Any] = {}
    files: dict[str, str] = {}
    for name in DELIVERY_FILES:
        documents[name], files[name] = _read_json(source / name)
        if not isinstance(documents[name], dict):
            raise CatalogError(f"{name} is not a JSON object.")

    schema_root = source / SCHEMA_DIRECTORY if schemas is None else schemas
    if not schema_root.is_dir():
        # The usual way here: importing an export, which carries no schemas.
        raise CatalogError(
            f"No schemas at {schema_root}. They are part of the symbol tree, not of a "
            f"delivery directory; name theirs with --schemas <dir>"
        )
    referenced = {name: _read_json(schema_root / name)[0] for name in REFERENCED_SCHEMAS}
    for data_file, schema_file in SCHEMA_OF.items():
        schema, _ = _read_json(schema_root / schema_file)
        try:
            pruefe(documents[data_file], schema, quelle=data_file, dokumente=referenced)
        except SchemaError as fehler:
            # The schema asks for something this host cannot check. Said as a
            # refusal of the delivery, in the checker's own words.
            raise CatalogError(
                f"{schema_file} cannot be applied by this host: {fehler} Nothing was read "
                f"past it; a keyword that is skipped would be a check that never took place"
            ) from fehler

    catalog = Catalog(
        classes=documents[CLASS_FILE],
        symbols_base=documents[SYMBOL_BASE_FILE],
        symbols=documents[SYMBOL_FILE],
        order=documents[ORDER_FILE],
        migration=documents[MIGRATION_FILE],
    )
    findings = judge_catalog(catalog)
    if findings:
        raise CatalogError(f"The delivery in {source} does not hold", findings)
    return Delivery(catalog=catalog, files=files)


# --- Judging a catalog -------------------------------------------------------------


def _texts_findings(record: Mapping[str, Any], fields: Sequence[str], fallback: str) -> list[str]:
    """The texts of a class: an object by locale, complete in the fallback language."""
    findings: list[str] = []
    for name in fields:
        value = record.get(name)
        where = f"classes/{record.get('id')}.{name}"
        if not isinstance(value, dict) or not value:
            findings.append(f"{where}: must be a non-empty object of texts by locale")
            continue
        if not all(isinstance(text, str) for text in value.values()):
            findings.append(f"{where}: every text must be a string")
            continue
        findings.extend(
            f"{where}: {locale!r} is no locale"
            for locale in value
            if LOCALE.fullmatch(str(locale)) is None
        )
        if not str(value.get(fallback, "")).strip():
            findings.append(f"{where}: the fallback language {fallback!r} is missing")
    return findings


def _class_findings(catalog: Catalog) -> list[str]:
    findings: list[str] = []
    records = catalog.class_records
    if not all(isinstance(record, dict) for record in records):
        return ["classes: every class must be an object"]
    ids = [str(record.get("id")) for record in records]
    doubled = sorted({identifier for identifier in ids if ids.count(identifier) > 1})
    if doubled:
        findings.append(f"classes: ids that stand twice: {doubled}")
    kinds = class_kinds(records)
    for record in records:
        identifier = str(record.get("id"))
        kind = class_kind(record)
        if SLUG.fullmatch(identifier) is None:
            findings.append(f"classes/{identifier}: the id must be a lower-case identifier")
        if not isinstance(record.get("name"), str):
            findings.append(f"classes/{identifier}: carries no name")
        if kind == STAGE:
            if "art" in record or "parent_id" in record:
                findings.append(
                    f"classes/{identifier}: a stage carries neither art nor parent_id"
                )
        elif record.get("axis") != "fach" or record.get("art") not in ("fach", "notation"):
            findings.append(
                f"classes/{identifier}: a class that is no stage stands on the axis fach "
                f"and says its art (fach or notation)"
            )
        if kind == NOTATION and record.get("parent_id") is not None:
            findings.append(f"classes/{identifier}: a notation group has no parent")
        if kind == TOPIC and record.get("parent_id") not in kinds.superclasses:
            findings.append(
                f"classes/{identifier}: parent_id {record.get('parent_id')!r} is no superclass"
            )
        findings.extend(_texts_findings(record, ("label", "description"), catalog.fallback_locale))
    parents = {record.get("parent_id") for record in records if class_kind(record) == TOPIC}
    childless = sorted(kinds.superclasses - parents)
    if childless:
        findings.append(f"classes: superclasses without a topic: {childless}")
    if not kinds.stages:
        findings.append("classes: there is no stage class")
    namable = kinds.assignable | kinds.stages
    if len(namable) > MAX_SUBEXERCISE_CLASSES:
        findings.append(
            f"classes: a subexercise can name {len(namable)} classes, and the answer to the "
            f"browser carries at most {MAX_SUBEXERCISE_CLASSES} "
            f"(app/storage/inhalte.MAX_SUBEXERCISE_CLASSES). A class list could be written "
            f"that can never be read."
        )
    return findings


def _agreement_findings(catalog: Catalog) -> list[str]:
    """The two symbol files say the same — outside the explanation."""
    findings: list[str] = []
    base, current = catalog.base_records, catalog.symbol_records
    if not all(isinstance(record, dict) for record in base):
        return [f"{SYMBOL_BASE_FILE}: every symbol must be an object"]
    if [record.get("id") for record in base] != [record.get("id") for record in current]:
        return [f"{SYMBOL_BASE_FILE} and {SYMBOL_FILE} hold different ids or another order"]
    for old, new in zip(base, current, strict=True):
        left = {key: value for key, value in old.items() if key != "explanation"}
        right = {
            key: value
            for key, value in new.items()
            if key != "explanation" and key not in V3_ONLY_FIELDS
        }
        if left != right:
            differing = sorted(
                key for key in set(left) | set(right) if left.get(key) != right.get(key)
            )
            findings.append(
                f"{new.get('id')}: {SYMBOL_FILE} differs from {SYMBOL_BASE_FILE} in {differing}"
            )
        explanation = old.get("explanation")
        if (
            not isinstance(explanation, dict)
            or not explanation
            or not all(isinstance(text, str) for text in explanation.values())
        ):
            findings.append(f"{old.get('id')}: {SYMBOL_BASE_FILE} carries no explanation texts")
    return findings


def _membership_findings(catalog: Catalog, kinds: ClassKinds) -> list[str]:
    """A class that is offered and can never show anything."""
    used: set[str] = set()
    for record in catalog.symbol_records:
        class_ids = record.get("class_ids")
        if isinstance(class_ids, list):
            used.update(str(class_id) for class_id in class_ids)
    empty = sorted((kinds.assignable | kinds.stages) - used)
    if not empty:
        return []
    return [
        f"classes without a single symbol: {empty}. They would stand in the class list "
        f"of every module A run and could never show anything."
    ]


_ORDER_REQUIRED: Final = frozenset({"rank", "symbol_id", "priority_topic", "evidence_count"})
_ORDER_ALLOWED: Final = _ORDER_REQUIRED | {"notation_class"}


def _order_findings(catalog: Catalog, kinds: ClassKinds) -> list[str]:
    """The writing order, as far as its **form** goes: every symbol once, ranks
    without a gap, a priority topic or a notation group. Whether the ranks are
    the right ones is the symbol tree's rule and is not asked here.
    """
    order = catalog.order
    entries = order.get(ORDER_KEY)
    if (
        set(order) != {ORDER_RULE_KEY, ORDER_KEY}
        or not isinstance(order.get(ORDER_RULE_KEY), str)
        or not isinstance(entries, list)
    ):
        return [
            f"{ORDER_FILE}: must carry exactly the members {ORDER_RULE_KEY!r} (a text) and "
            f"{ORDER_KEY!r} (a list)"
        ]
    findings: list[str] = []
    symbol_ids = [str(record.get("id")) for record in catalog.symbol_records]
    ranked: list[str] = []
    for index, entry in enumerate(entries):
        where = f"{ORDER_FILE}[{index}]"
        if not isinstance(entry, dict) or set(entry) - _ORDER_ALLOWED:
            findings.append(f"{where}: unexpected shape")
            continue
        missing = _ORDER_REQUIRED - set(entry)
        if missing:
            findings.append(f"{where}: missing members {sorted(missing)}")
            continue
        ranked.append(str(entry["symbol_id"]))
        if type(entry["rank"]) is not int or entry["rank"] != index + 1:
            findings.append(f"{where}: rank {entry['rank']!r} is not {index + 1}")
        if type(entry["evidence_count"]) is not int or entry["evidence_count"] < 0:
            findings.append(f"{where}: evidence_count must be a count")
        topic, notation = entry["priority_topic"], entry.get("notation_class")
        if (topic is None) == (notation is None):
            findings.append(
                f"{where}: carries a priority topic or a notation class — exactly one of them"
            )
        elif topic is not None and topic not in kinds.topics:
            findings.append(f"{where}: priority_topic {topic!r} is no topic class")
        elif notation is not None and notation not in kinds.notation:
            findings.append(f"{where}: notation_class {notation!r} is no notation group")
    if sorted(ranked) != sorted(symbol_ids):
        missing_ids = sorted(set(symbol_ids) - set(ranked))
        foreign = sorted(set(ranked) - set(symbol_ids))
        findings.append(
            f"{ORDER_FILE}: must hold every symbol exactly once ({len(ranked)} entries, "
            f"{len(symbol_ids)} symbols; missing {missing_ids[:5]}, unknown {foreign[:5]})"
        )
    return findings


def _migration_findings(catalog: Catalog, kinds: ClassKinds) -> list[str]:
    """**A line that is not unambiguous is a finding** (order 49, stop rule).

    A line names at least one class, each once, none of them a superclass, and
    all of them classes this catalog has.
    """
    findings: list[str] = []
    namable = kinds.assignable | kinds.stages
    for old, targets in catalog.migration.items():
        where = f"{MIGRATION_FILE}/{old}"
        if not isinstance(targets, list) or not targets:
            findings.append(f"{where}: names no class — an old class cannot become nothing")
            continue
        if not all(isinstance(target, str) for target in targets):
            findings.append(f"{where}: every target must be a class id")
            continue
        if len(set(targets)) != len(targets):
            findings.append(f"{where}: names a class twice")
        unknown = [target for target in targets if target not in namable]
        if unknown:
            findings.append(
                f"{where}: {unknown} are no classes a subexercise can name (unknown, or a "
                f"superclass)"
            )
    return findings


def judge_catalog(catalog: Catalog, *, vocabulary: LatexVocabulary | None = None) -> list[str]:
    """Everything that speaks against a catalog. Empty: it holds.

    **The one function of the import and of the console.** The import hands in
    what the files say; the console hands in the stored catalog with one symbol
    replaced by its candidate. Per symbol it asks `judge_symbol()`; around that
    it asks what only the whole can answer.

    `vocabulary` is what a formula is held against. The import leaves it out —
    the delivery is its own measure, every formula in it was rendered by the
    symbol tree. The console hands in the vocabulary **of the imported
    delivery** (module head, "Formulas the console may write").
    """
    findings: list[str] = []
    for name, document, key in (
        (CLASS_FILE, catalog.classes, CLASSES_KEY),
        (SYMBOL_BASE_FILE, catalog.symbols_base, SYMBOLS_KEY),
        (SYMBOL_FILE, catalog.symbols, SYMBOLS_KEY),
    ):
        if not isinstance(document.get(key), list):
            findings.append(f"{name}: carries no list {key!r}")
    if findings:
        return findings
    if not all(isinstance(record, dict) for record in catalog.symbol_records):
        return [f"{SYMBOL_FILE}: every symbol must be an object"]

    declared = {
        name: document.get("fallback_locale")
        for name, document in (
            (CLASS_FILE, catalog.classes),
            (SYMBOL_BASE_FILE, catalog.symbols_base),
            (SYMBOL_FILE, catalog.symbols),
        )
    }
    fallback = catalog.symbols.get("fallback_locale")
    if not isinstance(fallback, str) or set(declared.values()) != {fallback}:
        # The host writes ONE config row from it; two values would be two truths
        # with one place (order 34 §4.3).
        return [
            f"The three documents must declare one fallback language and declare: "
            f"{declared}. The host writes one config row from it."
        ]
    if LOCALE.fullmatch(fallback) is None:
        return [f"fallback_locale {fallback!r} is no locale"]

    findings.extend(_class_findings(catalog))
    kinds = class_kinds(catalog.class_records)
    context = FormContext(
        classes=kinds,
        vocabulary=latex_vocabulary(catalog.symbol_records) if vocabulary is None else vocabulary,
        fallback_locale=fallback,
    )
    ids = [str(record.get("id")) for record in catalog.symbol_records]
    doubled = sorted({identifier for identifier in ids if ids.count(identifier) > 1})
    if doubled:
        findings.append(f"symbols: ids that stand twice: {doubled}")
    formulas: dict[str, list[str]] = {}
    for record in catalog.symbol_records:
        findings.extend(judge_symbol(record, context))
        formulas.setdefault(str(record.get("latex")), []).append(str(record.get("id")))
    shared = {latex: owners for latex, owners in formulas.items() if len(owners) > 1}
    if shared:
        # Read-aloud finds a symbol by its LaTeX; two symbols under one formula
        # would be read as whichever comes first.
        findings.append(f"symbols: several ids share one LaTeX: {shared}")
    findings.extend(_agreement_findings(catalog))
    findings.extend(_membership_findings(catalog, kinds))
    findings.extend(_order_findings(catalog, kinds))
    findings.extend(_migration_findings(catalog, kinds))
    return findings


# --- Writing a catalog (inside the caller's transaction) ---------------------------


def _json(value: Any) -> str:
    """A document as a column value — **key order as given**, because the order of
    the notes on a card is content and the export gives it back.
    """
    return json.dumps(value, ensure_ascii=False)


def _header(document: Mapping[str, Any], records_key: str) -> dict[str, Any]:
    return {key: value for key, value in document.items() if key != records_key}


def _stage_position(class_ids: Sequence[str], kinds: ClassKinds) -> int:
    return next(index for index, name in enumerate(class_ids) if name in kinds.stages)


def _write_members(
    verbindung: sqlite3.Connection, symbol_id: str, class_ids: Sequence[str], stage_position: int
) -> None:
    """The memberships of one symbol. The stage is no membership: it is the one
    class the symbol row itself carries, and `position` keeps its place free.
    """
    for index, class_id in enumerate(class_ids):
        if index == stage_position:
            continue
        verbindung.execute(
            "INSERT INTO symbol_class_members (symbol_id, class_id, position) VALUES (?, ?, ?)",
            (symbol_id, class_id, index),
        )


def _explanation_row(record: Mapping[str, Any], locale: str) -> tuple[Any, ...]:
    """`(markdown, format_reason, content, speech)` of one language of one symbol."""
    typed = locale in typed_locales(record)
    return (
        record["explanation"][locale],
        record["format_reason"][locale] if typed else None,
        _json(record["explanation_content"][locale]) if typed else None,
        _json(record["speech"][locale]) if typed else None,
    )


def _write_symbol(
    verbindung: sqlite3.Connection,
    record: Mapping[str, Any],
    short_explanation: Mapping[str, Any],
    position: int,
    kinds: ClassKinds,
) -> None:
    """One symbol with everything that hangs on it — the rows of three tables."""
    class_ids = [str(class_id) for class_id in record["class_ids"]]
    stage_position = _stage_position(class_ids, kinds)
    uncertain = record.get("unsicher")
    verbindung.execute(
        'INSERT INTO symbols (id, position, latex, unicode, "insert", stage_class_id, '
        "stage_position, label, short_explanation, explanation_format, explanation_kind, "
        "sources, uncertain, uncertain_reason, edited_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)",
        (
            record["id"],
            position,
            record["latex"],
            record["unicode"],
            record.get("insert"),
            class_ids[stage_position],
            stage_position,
            _json(record["label"]),
            _json(short_explanation),
            record["explanation_format"],
            record["explanation_kind"],
            _json(record["quelle"]),
            None if uncertain is None else int(bool(uncertain)),
            record.get("unsicher_grund"),
        ),
    )
    _write_members(verbindung, str(record["id"]), class_ids, stage_position)
    for locale in record["explanation"]:
        verbindung.execute(
            "INSERT INTO symbol_explanations (symbol_id, locale, markdown, format_reason, "
            "content, speech) VALUES (?, ?, ?, ?, ?, ?)",
            (record["id"], locale, *_explanation_row(record, locale)),
        )


def _write_catalog(verbindung: sqlite3.Connection, delivery: Delivery) -> None:
    """The complete state of the delivery — everything that stood there goes first.

    The seven tables belong to the import alone, so "the complete state" is what
    it writes; a class or a symbol the delivery no longer has is gone with it.
    The order of the statements is the order of the foreign keys.
    """
    catalog = delivery.catalog
    for statement in (
        "DELETE FROM symbol_class_migration",
        "DELETE FROM symbol_writing_order",
        "DELETE FROM symbol_explanations",
        "DELETE FROM symbol_class_members",
        "DELETE FROM symbols",
        # A topic points at its superclass; the rows cannot go in one statement
        # while they still point at each other.
        "UPDATE symbol_classes SET parent_id = NULL",
        "DELETE FROM symbol_classes",
        "DELETE FROM symbol_catalog_meta",
    ):
        verbindung.execute(statement)

    kinds = class_kinds(catalog.class_records)
    # Parents first: a topic points at its superclass. `position` stays the
    # place in the delivered file.
    ordered = sorted(
        enumerate(catalog.class_records), key=lambda item: class_kind(item[1]) != SUPERCLASS
    )
    for position, record in ordered:
        kind = class_kind(record)
        verbindung.execute(
            "INSERT INTO symbol_classes (id, position, name, axis, art, parent_id, label, "
            "description) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                record["id"],
                position,
                record["name"],
                record["axis"],
                "stufe" if kind == STAGE else record["art"],
                record.get("parent_id"),
                _json(record["label"]),
                _json(record["description"]),
            ),
        )
    short = {str(record["id"]): record["explanation"] for record in catalog.base_records}
    for position, record in enumerate(catalog.symbol_records):
        _write_symbol(verbindung, record, short[str(record["id"])], position, kinds)
    for entry in catalog.order_entries:
        verbindung.execute(
            "INSERT INTO symbol_writing_order (symbol_id, rank, priority_topic, "
            "notation_class, evidence_count) VALUES (?, ?, ?, ?, ?)",
            (
                entry["symbol_id"],
                entry["rank"],
                entry["priority_topic"],
                entry.get("notation_class"),
                entry["evidence_count"],
            ),
        )
    for old_position, (old, targets) in enumerate(catalog.migration.items()):
        for position, target in enumerate(targets):
            verbindung.execute(
                "INSERT INTO symbol_class_migration (old_class_id, old_position, position, "
                "new_class_id) VALUES (?, ?, ?, ?)",
                (old, old_position, position, target),
            )
    vocabulary = latex_vocabulary(catalog.symbol_records)
    for key, value in (
        (META_CLASS_HEADER, _json(_header(catalog.classes, CLASSES_KEY))),
        (META_SYMBOL_BASE_HEADER, _json(_header(catalog.symbols_base, SYMBOLS_KEY))),
        (META_SYMBOL_HEADER, _json(_header(catalog.symbols, SYMBOLS_KEY))),
        (META_ORDER_RULE, str(catalog.order[ORDER_RULE_KEY])),
        (META_DELIVERY_FILES, _json(dict(sorted(delivery.files.items())))),
        (
            META_VOCABULARY,
            _json(
                {
                    "commands": sorted(vocabulary.commands),
                    "environments": sorted(vocabulary.environments),
                }
            ),
        ),
    ):
        verbindung.execute(
            "INSERT INTO symbol_catalog_meta (key, value) VALUES (?, ?)", (key, value)
        )


# --- The class vocabulary of the subexercises ----------------------------------------


@dataclass(frozen=True)
class VocabularyReport:
    """What the import did to the class lists of the subexercises."""

    #: Rows that went from the old vocabulary to the current one.
    migrated: int = 0
    #: Of those, the rows whose list reads differently now.
    changed: int = 0


def migrate_class_lists(
    class_lists: Mapping[str, Sequence[str]], migration: Mapping[str, Sequence[str]]
) -> tuple[dict[str, list[str]], list[str]]:
    """Class lists of the old vocabulary, rewritten line by line — or findings.

    Every class of a list is replaced by the classes its line names, in the
    order of the list, each class once. **A class without a line is a finding
    and is not guessed**: neither kept (it may exist in the new vocabulary with
    another meaning), nor dropped, nor mapped to something that sounds alike.
    """
    rewritten: dict[str, list[str]] = {}
    findings: list[str] = []
    for owner, classes in class_lists.items():
        new: list[str] = []
        for old in classes:
            targets = migration.get(old)
            if targets is None:
                findings.append(
                    f"subexercise {owner}: class {old!r} of the old vocabulary has no line "
                    f"in {MIGRATION_FILE}"
                )
                continue
            new.extend(target for target in targets if target not in new)
        if len(new) > MAX_SUBEXERCISE_CLASSES:
            findings.append(
                f"subexercise {owner}: {len(new)} classes after the migration, the answer to "
                f"the browser carries at most {MAX_SUBEXERCISE_CLASSES}"
            )
        rewritten[owner] = new
    return rewritten, findings


def _move_class_vocabulary(verbindung: sqlite3.Connection, catalog: Catalog) -> VocabularyReport:
    """Rewrites the rows that are still in the old vocabulary. Inside the import's
    transaction: a finding raises, and the catalog written a moment ago goes with it.

    **The solutions are not touched** (order 49 §1), and neither are the latch
    and the transcripts: one column of `subexercises`, and the mark next to it.
    A locked palette is rewritten like any other — the latch keeps modules B and
    C from adding to it, it does not keep its classes from being renamed.
    """
    kinds = class_kinds(catalog.class_records)
    namable = kinds.assignable | kinds.stages
    rows = verbindung.execute(
        "SELECT id, symbol_classes, symbol_class_vocabulary FROM subexercises ORDER BY rowid"
    ).fetchall()
    old_lists: dict[str, list[str]] = {}
    findings: list[str] = []
    for row in rows:
        identifier, vocabulary = str(row["id"]), int(row["symbol_class_vocabulary"])
        classes = [str(name) for name in json.loads(str(row["symbol_classes"]))]
        if vocabulary == OLD_VOCABULARY:
            old_lists[identifier] = classes
        elif vocabulary == CURRENT_VOCABULARY:
            gone = [name for name in classes if name not in namable]
            if gone:
                findings.append(
                    f"subexercise {identifier}: names {gone}, which this delivery does not "
                    f"have as classes a subexercise can name. A delivery that retires a "
                    f"class brings the line that says what it became."
                )
        else:
            findings.append(
                f"subexercise {identifier}: class vocabulary {vocabulary} is unknown to this "
                f"host (known: {OLD_VOCABULARY}, {CURRENT_VOCABULARY})"
            )
    rewritten, migration_findings = migrate_class_lists(old_lists, catalog.migration)
    findings.extend(migration_findings)
    if findings:
        raise CatalogError(
            "The class lists of the subexercises cannot be carried into the new "
            "vocabulary. Nothing was written, the catalog included. Nothing is guessed "
            f"either: give the class a line in {MIGRATION_FILE} of the delivery, or correct "
            "the row, and import again",
            findings,
        )
    changed = 0
    for identifier, classes in rewritten.items():
        changed += classes != old_lists[identifier]
        verbindung.execute(
            "UPDATE subexercises SET symbol_classes = ?, symbol_class_vocabulary = ? WHERE id = ?",
            (json.dumps(classes, ensure_ascii=False), CURRENT_VOCABULARY, identifier),
        )
    return VocabularyReport(migrated=len(rewritten), changed=changed)


# --- The import --------------------------------------------------------------------


@dataclass(frozen=True)
class ImportReport:
    """What an import did — every number counted from what was written."""

    classes: int
    classes_by_kind: Mapping[str, int]
    symbols: int
    explanations_by_kind: Mapping[str, int]
    memberships: int
    order_entries: int
    migration_lines: int
    fallback_locale: str
    locales: tuple[str, ...]
    vocabulary: VocabularyReport
    #: Symbols the console had changed and this import **overwrote** with
    #: something else — only ever filled when the caller asked for it.
    overwritten: tuple[str, ...] = ()
    #: Symbols the console had changed and the delivery carried exactly so: the
    #: change reached the delivery, the mark is gone, nothing was lost.
    confirmed: tuple[str, ...] = ()
    files: Mapping[str, str] = field(default_factory=dict)


def edited_symbols(datenbank: Datenbank) -> list[tuple[str, str]]:
    """`(symbol id, time)` of every symbol the console changed since the last import."""
    return [
        (str(row["id"]), str(row["edited_at"]))
        for row in datenbank.abfragen(
            "SELECT id, edited_at FROM symbols WHERE edited_at IS NOT NULL ORDER BY id"
        )
    ]


def _edited_against(datenbank: Datenbank, catalog: Catalog) -> tuple[list[str], list[str]]:
    """The symbols the console changed, sorted by what the delivery would do to
    them: `(would be changed or removed, carried exactly as the console left them)`.
    """
    edited = [identifier for identifier, _ in edited_symbols(datenbank)]
    if not edited:
        return [], []
    stored = read_catalog(datenbank)
    would_change = [name for name in edited if stored.symbol(name) != catalog.symbol(name)]
    return would_change, [name for name in edited if name not in would_change]


def _base_symbols_lost(datenbank: Datenbank, catalog: Catalog) -> list[str]:
    """The base symbols the row names that this delivery does not have.

    Asked before the import writes: a category "visible in every task" that
    names a symbol the catalog lost would be a refusal at every request after.
    """
    row = datenbank.eine_zeile("SELECT value FROM config WHERE key = ?", (BASE_SYMBOLS_ROW,))
    if row is None:
        return []
    delivered = {str(record["id"]) for record in catalog.symbol_records}
    return [name for name in split_base_symbols(str(row["value"])) if name not in delivered]


def import_catalog(
    datenbank: Datenbank,
    source: pathlib.Path,
    *,
    now: datetime | None = None,
    overwrite_console_changes: bool = False,
    schemas: pathlib.Path | None = None,
) -> ImportReport:
    """Reads the delivery, judges it, and writes the complete state — or nothing.

    One transaction: the catalog, the class lists of the subexercises that are
    still in the old vocabulary, and the declared fallback language. Repeatable:
    a second import of the same delivery leaves every row as it is.

    **Refused, with the symbols named**, when the console changed a symbol since
    the last import — unless `overwrite_console_changes` says the caller knows.
    The rule is the decision's, taken literally (2026-10-02 §4): *any* import
    over a database with console changes, also one that would change none of
    them; the refusal says which it would.
    """
    delivery = read_delivery(source, schemas=schemas)
    catalog = delivery.catalog
    moment = datetime.now(UTC) if now is None else now

    with datenbank.transaktion() as verbindung:
        would_change, already_delivered = _edited_against(datenbank, catalog)
        if (would_change or already_delivered) and not overwrite_console_changes:
            raise ImportRefusedError(would_change, already_delivered)
        lost = _base_symbols_lost(datenbank, catalog)
        if lost:
            raise CatalogError(
                f"The row {BASE_SYMBOLS_ROW} names base symbols this delivery does not "
                f"have: {lost}. Change the row first; nothing was written"
            )
        _write_catalog(verbindung, delivery)
        vocabulary = _move_class_vocabulary(verbindung, catalog)
        # In the SAME transaction (order 34 §4.3): master data in the new
        # language and a configuration that still names the old one would be a
        # fallback to a language the catalog may not have.
        schreibe_in_transaktion(
            verbindung, FALLBACK_SCHLUESSEL, catalog.fallback_locale, jetzt=moment
        )

    by_kind: dict[str, int] = {}
    locales: set[str] = set()
    for record in catalog.class_records:
        by_kind[class_kind(record)] = by_kind.get(class_kind(record), 0) + 1
        locales.update(record["label"], record["description"])
    forms: dict[str, int] = {}
    for record in catalog.symbol_records:
        forms[record["explanation_kind"]] = forms.get(record["explanation_kind"], 0) + 1
        locales.update(record["label"], record["explanation"])
    return ImportReport(
        classes=len(catalog.class_records),
        classes_by_kind=by_kind,
        symbols=len(catalog.symbol_records),
        explanations_by_kind=forms,
        memberships=sum(len(record["class_ids"]) for record in catalog.symbol_records),
        order_entries=len(catalog.order_entries),
        migration_lines=len(catalog.migration),
        fallback_locale=catalog.fallback_locale,
        locales=tuple(sorted(locales)),
        vocabulary=vocabulary,
        overwritten=tuple(would_change),
        confirmed=tuple(already_delivered),
        files=dict(delivery.files),
    )


# --- Reading the stored catalog ------------------------------------------------------


def _meta(datenbank: Datenbank) -> dict[str, str]:
    return {
        str(row["key"]): str(row["value"])
        for row in datenbank.abfragen("SELECT key, value FROM symbol_catalog_meta")
    }


def _class_record(row: sqlite3.Row) -> dict[str, Any]:
    """A class in the shape and the member order the delivery writes it in."""
    label, description = json.loads(str(row["label"])), json.loads(str(row["description"]))
    record: dict[str, Any] = {"id": row["id"], "name": row["name"], "axis": row["axis"]}
    if row["art"] == "fach":
        record.update(art="fach", parent_id=row["parent_id"], label=label, description=description)
    elif row["art"] == "notation":
        record.update(label=label, description=description, art="notation")
    else:
        record.update(label=label, description=description)
    return record


def _trailing_members(row: sqlite3.Row) -> dict[str, Any]:
    """The optional members of a symbol record, in the order the delivery ends on."""
    members: dict[str, Any] = {}
    if row["insert"] is not None:
        members["insert"] = row["insert"]
    if row["uncertain"] is not None:
        members["unsicher"] = bool(row["uncertain"])
        members["unsicher_grund"] = row["uncertain_reason"]
    return members


def _read_stored(datenbank: Datenbank, konfiguration: Konfiguration | None) -> Catalog:
    """`read_catalog()` without its last line of defence — see there."""
    meta = _meta(datenbank)
    if any(key not in meta for key in META_KEYS):
        raise CatalogMissingError(
            f"This database holds no symbol catalog yet. Bring it in with: {IMPORT_COMMAND}"
        )
    reader = Konfiguration(datenbank) if konfiguration is None else konfiguration
    fallback = reader.text(FALLBACK_SCHLUESSEL)

    def header(key: str) -> dict[str, Any]:
        loaded: dict[str, Any] = json.loads(meta[key])
        if "fallback_locale" in loaded:
            loaded["fallback_locale"] = fallback
        return loaded

    class_rows = datenbank.abfragen(
        "SELECT id, name, axis, art, parent_id, label, description FROM symbol_classes "
        "ORDER BY position"
    )
    members: dict[str, list[tuple[int, str]]] = {}
    for row in datenbank.abfragen("SELECT symbol_id, class_id, position FROM symbol_class_members"):
        members.setdefault(str(row["symbol_id"]), []).append(
            (int(row["position"]), str(row["class_id"]))
        )
    explanations: dict[str, dict[str, sqlite3.Row]] = {}
    for row in datenbank.abfragen(
        "SELECT symbol_id, locale, markdown, format_reason, content, speech "
        "FROM symbol_explanations ORDER BY symbol_id, locale"
    ):
        explanations.setdefault(str(row["symbol_id"]), {})[str(row["locale"])] = row

    symbols: list[dict[str, Any]] = []
    base: list[dict[str, Any]] = []
    for row in datenbank.abfragen(
        'SELECT id, latex, unicode, "insert", stage_class_id, stage_position, label, '
        "short_explanation, explanation_format, explanation_kind, sources, uncertain, "
        "uncertain_reason FROM symbols ORDER BY position"
    ):
        identifier = str(row["id"])
        placed = [
            *members.get(identifier, []),
            (int(row["stage_position"]), str(row["stage_class_id"])),
        ]
        class_ids = [name for _, name in sorted(placed)]
        texts = explanations.get(identifier, {})
        typed = {locale: text for locale, text in texts.items() if text["content"] is not None}
        label, sources = json.loads(str(row["label"])), json.loads(str(row["sources"]))
        common = {"id": identifier, "latex": row["latex"], "unicode": row["unicode"]}
        symbols.append(
            {
                **common,
                "label": label,
                "explanation": {locale: text["markdown"] for locale, text in texts.items()},
                "explanation_format": row["explanation_format"],
                "explanation_kind": row["explanation_kind"],
                "format_reason": {locale: text["format_reason"] for locale, text in typed.items()},
                "explanation_content": {
                    locale: json.loads(str(text["content"])) for locale, text in typed.items()
                },
                "speech": {
                    locale: json.loads(str(text["speech"])) for locale, text in typed.items()
                },
                "class_ids": class_ids,
                "quelle": sources,
                **_trailing_members(row),
            }
        )
        base.append(
            {
                **common,
                "label": label,
                "explanation": json.loads(str(row["short_explanation"])),
                "class_ids": list(class_ids),
                "quelle": list(sources),
                **_trailing_members(row),
            }
        )

    order_entries: list[dict[str, Any]] = []
    for row in datenbank.abfragen(
        "SELECT symbol_id, rank, priority_topic, notation_class, evidence_count "
        "FROM symbol_writing_order ORDER BY rank"
    ):
        entry: dict[str, Any] = {
            "rank": row["rank"],
            "symbol_id": row["symbol_id"],
            "priority_topic": row["priority_topic"],
        }
        if row["notation_class"] is not None:
            entry["notation_class"] = row["notation_class"]
        entry["evidence_count"] = row["evidence_count"]
        order_entries.append(entry)

    migration: dict[str, list[str]] = {}
    for row in datenbank.abfragen(
        "SELECT old_class_id, new_class_id FROM symbol_class_migration "
        "ORDER BY old_position, position"
    ):
        migration.setdefault(str(row["old_class_id"]), []).append(str(row["new_class_id"]))

    return Catalog(
        classes={
            **header(META_CLASS_HEADER),
            CLASSES_KEY: [_class_record(row) for row in class_rows],
        },
        symbols_base={**header(META_SYMBOL_BASE_HEADER), SYMBOLS_KEY: base},
        symbols={**header(META_SYMBOL_HEADER), SYMBOLS_KEY: symbols},
        order={ORDER_RULE_KEY: meta[META_ORDER_RULE], ORDER_KEY: order_entries},
        migration=dict(migration),
    )


def read_catalog(datenbank: Datenbank, *, konfiguration: Konfiguration | None = None) -> Catalog:
    """The stored catalog as the five documents of the delivery.

    **The fallback language comes from `config`**, not from the stored headers:
    it is the one row every reader takes it from (order 34 §4.3), and a header
    that said something else would be a second truth. The headers keep the
    *place* of the member.

    Raises `CatalogMissingError` when no import has run, and `CatalogError`
    when a column that holds a document is no JSON: every write of the host
    puts one there, so that is a row written past it. Said in words and with
    the command that restores the delivery — a `JSONDecodeError` out of the
    command line would look like a fault of the tool.
    """
    try:
        return _read_stored(datenbank, konfiguration)
    except ValueError as fehler:
        raise CatalogError(
            "The stored catalog cannot be read: a column that holds a document is not "
            "JSON — a row was written past the host. The delivery restores it: "
            f"{IMPORT_COMMAND} {OVERWRITE_SWITCH}"
        ) from fehler


def delivery_files(datenbank: Datenbank) -> dict[str, str]:
    """File name -> sha256 of the delivery this database was imported from."""
    stored = _meta(datenbank).get(META_DELIVERY_FILES)
    loaded: dict[str, str] = {} if stored is None else json.loads(stored)
    return loaded


def delivered_vocabulary(datenbank: Datenbank) -> LatexVocabulary:
    """The commands and environments of the imported delivery — what the console
    holds a formula against. Raises `CatalogMissingError` without an import.
    """
    stored = _meta(datenbank).get(META_VOCABULARY)
    if stored is None:
        raise CatalogMissingError(
            f"This database holds no symbol catalog yet. Bring it in with: {IMPORT_COMMAND}"
        )
    loaded = json.loads(stored)
    return LatexVocabulary(
        commands=frozenset(str(name) for name in loaded["commands"]),
        environments=frozenset(str(name) for name in loaded["environments"]),
    )


# --- The base symbols and the stage rule (configuration rows) ------------------------


def split_base_symbols(value: str) -> list[str]:
    """The ids the row names — the row is a list with commas, no blanks."""
    return [name for name in value.split(",") if name]


def base_symbol_findings(value: str, known_symbols: Iterable[str]) -> list[str]:
    """The checked range of the row `symbols.base_symbols` beyond its pattern:
    **only symbols that exist, each once, and at most `MAX_BASE_SYMBOLS`**.

    One function for every place that asks: the console before it writes, the
    catalog route when it reads, the start, and `stand`.
    """
    names = split_base_symbols(value)
    known = set(known_symbols)
    findings: list[str] = []
    unknown = [name for name in names if name not in known]
    if unknown:
        findings.append(f"{BASE_SYMBOLS_ROW} names symbols the catalog does not have: {unknown}.")
    doubled = sorted({name for name in names if names.count(name) > 1})
    if doubled:
        findings.append(f"{BASE_SYMBOLS_ROW} names symbols twice: {doubled}.")
    if len(names) > MAX_BASE_SYMBOLS:
        findings.append(
            f"{BASE_SYMBOLS_ROW} names {len(names)} symbols; at most {MAX_BASE_SYMBOLS} are "
            f"base symbols."
        )
    return findings


def stored_symbol_ids(datenbank: Datenbank) -> list[str]:
    """The ids of the stored symbols, in the order of the catalog."""
    return [
        str(row["id"]) for row in datenbank.abfragen("SELECT id FROM symbols ORDER BY position")
    ]


def base_symbols(konfiguration: Konfiguration, known_symbols: Iterable[str]) -> list[str]:
    """The base symbols, read with their whole range — or a loud refusal.

    `KonfigurationsError` like every row outside its range (Grundsatz K): never
    a shortened list, never the default in its place.
    """
    value = konfiguration.text(BASE_SYMBOLS_ROW)
    findings = base_symbol_findings(value, known_symbols)
    if findings:
        raise KonfigurationsError(" ".join(findings))
    return split_base_symbols(value)


def base_symbols_composite(konfiguration: Konfiguration) -> list[str]:
    """The same check as a rule over the table — for `judge_candidate()` of the
    console, which asks every such rule with the candidate value in place.
    """
    try:
        base_symbols(konfiguration, stored_symbol_ids(konfiguration.datenbank))
    except KonfigurationsError as fehler:
        return [str(fehler)]
    return []


# --- What the start asks -------------------------------------------------------------


def pending_class_lists(datenbank: Datenbank) -> int:
    """How many subexercises still name classes of the old vocabulary."""
    row = datenbank.eine_zeile(
        "SELECT COUNT(*) AS anzahl FROM subexercises WHERE symbol_class_vocabulary != ?",
        (CURRENT_VOCABULARY,),
    )
    return 0 if row is None else int(row["anzahl"])


def import_findings(datenbank: Datenbank) -> list[str]:
    """What only the import answers: is there a catalog, and are all class lists
    of the subexercises written in its vocabulary.
    """
    meta = _meta(datenbank)
    if not stored_symbol_ids(datenbank) or any(key not in meta for key in META_KEYS):
        return [f"This database holds no symbol catalog yet. Bring it in with: {IMPORT_COMMAND}"]
    pending = pending_class_lists(datenbank)
    if pending:
        return [
            f"{pending} subexercise(s) still name symbol classes of the old vocabulary. The "
            f"import carries them over: {IMPORT_COMMAND}"
        ]
    return []


def palette_findings(datenbank: Datenbank, konfiguration: Konfiguration) -> list[str]:
    """What the two rows of the palette answer: the base symbols exist, each once,
    within the frame; the stage rule is one of its two values.
    """
    findings: list[str] = []
    for read in (
        lambda: base_symbols(konfiguration, stored_symbol_ids(datenbank)),
        lambda: konfiguration.auswahl(STAGE_RULE_ROW),
    ):
        try:
            read()
        except KonfigurationsError as fehler:
            findings.append(str(fehler))
    return findings


def catalog_findings(datenbank: Datenbank, konfiguration: Konfiguration) -> list[str]:
    """What stands between this database and a host that can use its catalog.

    Three questions: is there a catalog, are all class lists in its vocabulary,
    do the two rows of the palette hold. Cheap on purpose — it runs at every
    start and in `stand`; the forms of the symbols were judged when they were
    written. Without a catalog the rows are not asked: base symbols cannot be
    held against symbols that are not there.
    """
    missing = import_findings(datenbank)
    if missing and not stored_symbol_ids(datenbank):
        return missing
    return [*missing, *palette_findings(datenbank, konfiguration)]


def demand_catalog(datenbank: Datenbank, konfiguration: Konfiguration) -> None:
    """The start check: a host without its catalog does not start.

    Module A would pay for a vision run with an empty class list and refuse its
    own output afterwards; the palette would be empty and nobody would see why.
    """
    findings = catalog_findings(datenbank, konfiguration)
    if findings:
        raise CatalogMissingError(" ".join(findings))


# --- Changing one symbol (the console) ------------------------------------------------


@dataclass(frozen=True)
class LocaleTexts:
    """What the console may change of a card in one language. `None`: unchanged."""

    #: The typed content — summary, example, the block of the form, the notes.
    content: Mapping[str, Any] | None = None
    speech: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class SymbolChange:
    """What the console may change at one symbol — **texts and assignments, no
    structure**: no new symbol, no new class, no other form, no other LaTeX, no
    new language (order 49 §6: "Struktur entsteht in der Taxonomie"). `None`
    and a missing locale mean: unchanged.
    """

    symbol_id: str
    label: Mapping[str, str] | None = None
    #: The topic and notation classes — the stage is named apart.
    class_ids: Sequence[str] | None = None
    stage_class_id: str | None = None
    texts: Mapping[str, LocaleTexts] = field(default_factory=dict)


@dataclass(frozen=True)
class ChangeVerdict:
    """What the checks say about a change — before anything is written."""

    symbol_id: str
    accepted: bool
    #: Why it is refused. Empty when accepted.
    findings: tuple[str, ...] = ()
    #: Findings that stood before the change and stand after it — said, not
    #: held against the change (the rule of `konfiguration.judge_candidate()`).
    unresolved: tuple[str, ...] = ()
    #: What the change moves: members of the record, `member.locale` for a text.
    fields: tuple[str, ...] = ()

    @property
    def changed(self) -> bool:
        return bool(self.fields)


class SymbolChangeRefusedError(CatalogError):
    """The console's way in turned a change away. **Nothing was written.**"""

    def __init__(self, verdict: ChangeVerdict) -> None:
        super().__init__("The change was refused", verdict.findings)
        self.verdict = verdict


class NoSuchSymbolError(CatalogError):
    """The console named a symbol this catalog does not have."""


def _copy(value: Any) -> Any:
    """A deep copy of a JSON value — and a refusal of anything that is none."""
    return json.loads(json.dumps(value))


def _candidate_classes(
    old: Sequence[str], stages: frozenset[str], wanted: Sequence[str] | None, stage: str | None
) -> list[str]:
    """The class list of the candidate: what stays keeps its place, what is new
    comes last, and the stage stands where the stage stood.

    So an unchanged assignment is an unchanged list — the export of a symbol
    whose label alone was changed differs in the label alone.
    """
    stage_position = next((index for index, name in enumerate(old) if name in stages), len(old))
    old_stage = old[stage_position] if stage_position < len(old) else None
    old_others = [name for name in old if name not in stages]
    if wanted is None:
        others = old_others
    else:
        kept = [name for name in old_others if name in wanted]
        others = kept + [name for name in wanted if name not in kept]
    new_stage = old_stage if stage is None else stage
    position = min(stage_position, len(others))
    middle = [] if new_stage is None else [new_stage]
    return [*others[:position], *middle, *others[position:]]


def apply_change(
    record: Mapping[str, Any], change: SymbolChange, stages: frozenset[str]
) -> tuple[dict[str, Any], list[str]]:
    """The record as it would read with the change — and what cannot even be laid
    over it. Writes nothing.

    The card is **composed here**, from the candidate content: the console never
    sends Markdown, so a card can never be something else than its content.
    """
    candidate: dict[str, Any] = _copy(record)
    findings: list[str] = []
    name = str(record["id"])

    if change.label is not None:
        if set(change.label) != set(record["label"]):
            findings.append(
                f"{name}.label: carries the languages {sorted(record['label'])}; the console "
                f"changes the texts of a symbol, it adds and removes no language"
            )
        else:
            # The order of the languages is the stored one, whatever came in.
            candidate["label"] = {locale: change.label[locale] for locale in record["label"]}

    if change.class_ids is not None or change.stage_class_id is not None:
        wanted = None if change.class_ids is None else [str(item) for item in change.class_ids]
        if wanted is not None and len(set(wanted)) != len(wanted):
            findings.append(f"{name}.class_ids: names a class twice")
        candidate["class_ids"] = _candidate_classes(
            [str(item) for item in record["class_ids"]], stages, wanted, change.stage_class_id
        )

    kind = str(record["explanation_kind"])
    typed = typed_locales(record)
    for locale, texts in change.texts.items():
        if locale not in typed:
            findings.append(
                f"{name}: carries no typed content in {locale!r}; the console changes the "
                f"languages a symbol has ({list(typed)}), it adds none"
            )
            continue
        if texts.content is not None:
            content = _copy(texts.content)
            candidate["explanation_content"][locale] = content
            # A content that is not of its form composes no card; `judge_symbol()`
            # says where it fails, and the stored card stays in a candidate that
            # is refused anyway.
            with contextlib.suppress(CardCompositionError):
                candidate["explanation"][locale] = compose_markdown(kind, content, locale)
        if texts.speech is not None:
            candidate["speech"][locale] = _copy(texts.speech)
    return candidate, findings


def _moved(record: Mapping[str, Any], candidate: Mapping[str, Any]) -> tuple[str, ...]:
    """The members in which the candidate differs from what is stored."""
    moved = [member for member in ("label", "class_ids") if record[member] != candidate[member]]
    for member in ("explanation_content", "speech", "explanation"):
        moved.extend(
            f"{member}.{locale}"
            for locale in record[member]
            if record[member][locale] != candidate[member].get(locale)
        )
    return tuple(moved)


def _with_symbol(catalog: Catalog, candidate: Mapping[str, Any]) -> Catalog:
    """The catalog with one symbol replaced — in both symbol documents, because
    the label and the classes of a symbol stand in both.
    """
    identifier = candidate["id"]
    symbols = [
        dict(candidate) if record["id"] == identifier else record
        for record in catalog.symbol_records
    ]
    base = [
        {**record, "label": candidate["label"], "class_ids": list(candidate["class_ids"])}
        if record["id"] == identifier
        else record
        for record in catalog.base_records
    ]
    return Catalog(
        classes=catalog.classes,
        symbols_base={**catalog.symbols_base, SYMBOLS_KEY: base},
        symbols={**catalog.symbols, SYMBOLS_KEY: symbols},
        order=catalog.order,
        migration=catalog.migration,
    )


def _judge_change(
    catalog: Catalog, vocabulary: LatexVocabulary, change: SymbolChange
) -> tuple[ChangeVerdict, dict[str, Any], dict[str, Any]]:
    """The verdict, the stored record and the candidate.

    **A change is refused if it brings a finding the catalog did not have.**
    Not: "if the catalog has a finding afterwards" — the rule of
    `konfiguration.judge_candidate()`, for its reason: a catalog somebody broke
    with an SQLite tool must be repairable symbol by symbol, and what still
    does not hold is said every time (`unresolved`).
    """
    record = catalog.symbol(change.symbol_id)
    if record is None:
        raise NoSuchSymbolError(f"There is no symbol {change.symbol_id!r} in the catalog.")
    stages = class_kinds(catalog.class_records).stages
    candidate, overlay = apply_change(record, change, stages)
    before = set(judge_catalog(catalog, vocabulary=vocabulary))
    after = [*overlay, *judge_catalog(_with_symbol(catalog, candidate), vocabulary=vocabulary)]
    reasons = tuple(dict.fromkeys(finding for finding in after if finding not in before))
    unresolved = tuple(dict.fromkeys(finding for finding in after if finding in before))
    verdict = ChangeVerdict(
        symbol_id=change.symbol_id,
        accepted=not reasons,
        findings=reasons,
        unresolved=unresolved,
        fields=() if reasons else _moved(record, candidate),
    )
    return verdict, record, candidate


def judge_change(datenbank: Datenbank, change: SymbolChange) -> ChangeVerdict:
    """Would `set_symbol_checked()` accept this change? **Reads, writes nothing.**

    The same function decides both; the question and the write cannot disagree.
    """
    verdict, _, _ = _judge_change(read_catalog(datenbank), delivered_vocabulary(datenbank), change)
    return verdict


def _write_change(
    verbindung: sqlite3.Connection,
    record: Mapping[str, Any],
    candidate: Mapping[str, Any],
    moved: Sequence[str],
    kinds: ClassKinds,
    moment: datetime,
) -> None:
    """Exactly the rows the change moves — and the mark that the console did it."""
    identifier = str(record["id"])
    class_ids = [str(name) for name in candidate["class_ids"]]
    stage_position = _stage_position(class_ids, kinds)
    verbindung.execute(
        "UPDATE symbols SET label = ?, stage_class_id = ?, stage_position = ?, edited_at = ? "
        "WHERE id = ?",
        (
            _json(candidate["label"]),
            class_ids[stage_position],
            stage_position,
            moment.isoformat(),
            identifier,
        ),
    )
    if "class_ids" in moved:
        verbindung.execute("DELETE FROM symbol_class_members WHERE symbol_id = ?", (identifier,))
        _write_members(verbindung, identifier, class_ids, stage_position)
    locales = {name.split(".", 1)[1] for name in moved if "." in name}
    for locale in sorted(locales):
        verbindung.execute(
            "UPDATE symbol_explanations SET markdown = ?, format_reason = ?, content = ?, "
            "speech = ? WHERE symbol_id = ? AND locale = ?",
            (*_explanation_row(candidate, locale), identifier, locale),
        )


def set_symbol_checked(
    datenbank: Datenbank, change: SymbolChange, *, now: datetime
) -> ChangeVerdict:
    """**Check, then write** — the console's way to a symbol (order 49 §6).

    One `BEGIN IMMEDIATE` spans the check and the write: an import or a second
    console cannot change the catalog between the two. A refused change raises
    `SymbolChangeRefusedError` before any row is touched.

    A change that moves nothing writes nothing — and leaves `edited_at` alone:
    a symbol nobody changed must not stand in the way of the next import.
    """
    with datenbank.transaktion() as verbindung:
        catalog = read_catalog(datenbank)
        verdict, record, candidate = _judge_change(
            catalog, delivered_vocabulary(datenbank), change
        )
        if not verdict.accepted:
            raise SymbolChangeRefusedError(verdict)
        if verdict.changed:
            _write_change(
                verbindung,
                record,
                candidate,
                verdict.fields,
                class_kinds(catalog.class_records),
                now,
            )
    return verdict


# --- The export ----------------------------------------------------------------------


@dataclass(frozen=True)
class ExportReport:
    """What an export wrote."""

    target: pathlib.Path
    #: File name -> sha256 of what was written.
    files: Mapping[str, str]
    #: The files that are byte for byte the imported delivery.
    unchanged: tuple[str, ...]
    #: The symbols the console changed since the last import.
    edited: tuple[str, ...]


def write_export(
    catalog: Catalog, target: pathlib.Path, *, overwrite: bool = False
) -> dict[str, str]:
    """The five documents as files in the format of the symbol tree.

    An existing file is **not** overwritten unless the caller says so: the
    target may be the symbol tree itself, and what stands there is somebody's
    work. Each file appears whole or not at all (written next to its place,
    then moved).
    """
    existing = [name for name in DELIVERY_FILES if (target / name).exists()]
    if existing and not overwrite:
        raise CatalogError(
            f"{target} already holds {existing}. Nothing was written; name another "
            f"directory or say --overwrite"
        )
    try:
        target.mkdir(parents=True, exist_ok=True)
        written: dict[str, str] = {}
        for name, document in catalog.documents().items():
            data = encode(document)
            temporary = target / f".{name}.writing"
            temporary.write_bytes(data)
            os.replace(temporary, target / name)
            written[name] = hashlib.sha256(data).hexdigest()
    except OSError as fehler:
        raise CatalogError(f"The export could not be written to {target}: {fehler}") from fehler
    return written


def export_catalog(
    datenbank: Datenbank, target: pathlib.Path, *, overwrite: bool = False
) -> ExportReport:
    """Writes the state of the database back into files (order 49 §6).

    The stored catalog is judged first, by the function the import judges with:
    an export the import would refuse is not "in the format of the symbol
    tree". **The database is not changed** — in particular the marks of the
    console stay: whether the changes reached the delivery is known when that
    delivery is imported.
    """
    catalog = read_catalog(datenbank)
    findings = judge_catalog(catalog, vocabulary=delivered_vocabulary(datenbank))
    if findings:
        raise CatalogError("The stored catalog does not hold; nothing was exported", findings)
    files = write_export(catalog, target, overwrite=overwrite)
    imported = delivery_files(datenbank)
    return ExportReport(
        target=target,
        files=files,
        unchanged=tuple(name for name in files if imported.get(name) == files[name]),
        edited=tuple(identifier for identifier, _ in edited_symbols(datenbank)),
    )


__all__ = [
    "BASE_SYMBOLS_ROW",
    "CLASS_FILE",
    "CLASS_KINDS",
    "CURRENT_VOCABULARY",
    "DELIVERY_FILES",
    "EXPORT_COMMAND",
    "IMPORT_COMMAND",
    "MAX_BASE_SYMBOLS",
    "MIGRATION_FILE",
    "NOTATION",
    "OLD_VOCABULARY",
    "ORDER_FILE",
    "OVERWRITE_SWITCH",
    "SCHEMA_OF",
    "STAGE",
    "STAGE_RULE_ROW",
    "SUPERCLASS",
    "SYMBOL_BASE_FILE",
    "SYMBOL_FILE",
    "TOPIC",
    "Catalog",
    "CatalogError",
    "CatalogMissingError",
    "ChangeVerdict",
    "Delivery",
    "ExportReport",
    "ImportRefusedError",
    "ImportReport",
    "LocaleTexts",
    "NoSuchSymbolError",
    "SymbolChange",
    "SymbolChangeRefusedError",
    "VocabularyReport",
    "apply_change",
    "base_symbol_findings",
    "base_symbols",
    "base_symbols_composite",
    "catalog_findings",
    "class_kind",
    "class_kinds",
    "delivered_vocabulary",
    "delivery_files",
    "demand_catalog",
    "edited_symbols",
    "encode",
    "export_catalog",
    "import_catalog",
    "import_findings",
    "judge_catalog",
    "judge_change",
    "migrate_class_lists",
    "palette_findings",
    "pending_class_lists",
    "read_catalog",
    "read_delivery",
    "set_symbol_checked",
    "split_base_symbols",
    "stored_symbol_ids",
    "write_export",
]
