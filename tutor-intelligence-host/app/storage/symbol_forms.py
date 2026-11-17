"""**The form rules of a symbol — one function for the import and for the console** (order 49).

> Die Prüfung ist **dieselbe Funktion** wie beim Import: die Formregeln der sechs
> Formen, 0–6 Notationen mit `no_canonical_use` genau bei null, Klartextregeln,
> KaTeX-Renderbarkeit soweit im Host prüfbar.
>
> — order 49 §6, quoted, not translated

`judge_symbol()` is that function. It takes **one symbol record in the shape of
the delivery** (`symbol-taxonomie/symbole-v3.json`) and returns findings; an
empty list means the record holds. Two callers, and no third:

| Caller | The record comes from |
|---|---|
| the import (`app/storage/symbol_catalog.py`) | the delivered file |
| the console (`app/admin/symbols.py`) | the stored symbol with the operator's change over it |

Because both hand in the same shape, there is no second set of rules that could
drift: what the console accepts is what the next import of an export accepts.

## Where the rules come from

They are the rules the symbol tree checks its own delivery with — taken over
rule for rule, not reinvented:

* the five typed blocks, the notes, the speech contract and the plain-text rule
  — `symbol-taxonomie/verify-explanation-formats.py` (order 48a);
* the Greek letter card — zero to six canonical notations, `no_canonical_use`
  exactly when there are none — `writing_rule.py` of the packages (order 52e)
  and `check_53.py` (order 53);
* the composed Markdown of the visible card — `compose_new_markdown()` (48a) and
  `compose_markdown()` (`build_53.py`).

The **numbers** (180 characters for a summary, 320 for a text, six notations)
stand in `symbole-v3.schema.json` as well. They are named constants here, and
`tests/storage/test_symbol_forms.py` reads the delivered schema and holds the
two against each other: a schema that moves turns that test red.

## The composed Markdown is derived, never typed

`explanation[locale]` is the visible card. For a locale that carries typed
content it must **equal** `compose_markdown()` of that content — at the import
(all cards of the delivery are held against this composer, so it cannot drift
from the builder of the symbol tree unnoticed) and after every change in the
console (the host composes; the console never sends Markdown).

A locale may carry a Markdown text **without** typed content: that is a
translation delivered as text, the form order 34 made possible ("eine neue
Sprache ist eine Datenlieferung"). What it cannot carry is typed content in a
locale the composer has no labels for — then nothing could compose the card.

**The fallback language must be complete in label and card, not in typed
content.** The schema of the delivery demands typed content in `de` and `en`
itself (`symbole-v3.schema.json`, `$defs/locales`), so for those two the
question never arises. For a third language it would: a rule "the fallback
language carries typed content" would make a language whose cards are delivered
as text unusable as fallback, and the standing property of order 34 §8.3 —
the fallback language is switched by a data row — would end at the labels in
`CARD_LABELS`. Typed content and speech are what a language has *on top*.

## KaTeX, as far as a host without KaTeX can tell

The host has no renderer; the symbol tree has (KaTeX of the client, strict).
What is checked here is what can be decided without rendering, and it is named
so that nobody reads more into it (`latex_findings()`):

1. **Shape.** One trimmed line; braces, `\\left`/`\\right` and
   `\\begin`/`\\end` balanced; no backslash at the end; no `$`.
2. **Vocabulary.** Every command and every environment occurs in a formula of
   the catalog — formulas the symbol tree *has* rendered. A command no delivered
   formula uses was never rendered by anyone, and the host cannot vouch for it.
3. **Text.** Outside `\\text{…}` only ASCII; inside it letters. That refuses a
   currency sign, which strict KaTeX refuses too (decision of 2026-10-02 §3).

A formula that passes can still fail to render; one that fails here would not
have been checked by anyone.
"""  # noqa: RUF002 - the quotation keeps the en dash of the order's text

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

# --- The numbers of the form (also in symbole-v3.schema.json) ----------------------

#: The six forms an explanation can have — `explanation_kind`.
KINDS: Final = ("operator", "relation", "structure", "modifier", "named_symbol", "greek_letter")

#: The one explanation format this host reads.
EXPLANATION_FORMAT: Final = "forms-v2"

#: The four speech modes of order 48a.
SPEECH_MODES: Final = ("name", "pattern", "contextual", "silent")

MAX_SUMMARY: Final = 180
MAX_LATEX: Final = 200
MAX_TEXT: Final = 320
MAX_FORMAT_REASON: Final = 360
MAX_MARKER: Final = 80
MAX_SLOT: Final = 80
MAX_SPEECH_TEXT: Final = 240
MAX_NO_CANONICAL_USE: Final = 200
MAX_MARKDOWN: Final = 4000
MIN_LABEL: Final = 2
MAX_LABEL: Final = 60
MAX_ID: Final = 48
MAX_UNICODE: Final = 4
MIN_SOURCE: Final = 3
MIN_UNCERTAIN_REASON: Final = 10

#: Zero to six canonical notations on a Greek letter card (decision 52e §2).
MAX_CANONICAL_NOTATIONS: Final = 6
MIN_STRUCTURE_PARTS: Final = 2
MAX_STRUCTURE_PARTS: Final = 8
MIN_CONTEXTS: Final = 1
MAX_CONTEXTS: Final = 5
MIN_READINGS: Final = 2
MAX_READINGS: Final = 6
ALPHABET_POSITIONS: Final = 24
MIN_SENTENCES: Final = 1
MAX_SENTENCES: Final = 2

#: The text members of the three forms that are a plain list of texts.
KIND_FIELDS: Final[Mapping[str, tuple[str, ...]]] = {
    "operator": ("inputs", "operation", "output"),
    "relation": ("left_role", "right_role", "claim", "truth_condition"),
    "modifier": ("position", "base", "effect"),
}

#: The optional cross-cutting notes — never a seventh form.
NOTE_FIELDS: Final = ("ambiguity", "variants", "confusion", "later_use")

#: The members of a Greek letter block that are always there.
GREEK_FIELDS: Final = (
    "alphabet_position",
    "lowercase_glyph",
    "uppercase_glyph",
    "heading",
    "canonical_notations",
)

#: The members of a symbol record: the ones every record has, and the optional ones.
RECORD_FIELDS: Final = (
    "id",
    "latex",
    "unicode",
    "label",
    "explanation",
    "explanation_format",
    "explanation_kind",
    "format_reason",
    "explanation_content",
    "speech",
    "class_ids",
    "quelle",
)
OPTIONAL_RECORD_FIELDS: Final = ("insert", "unsicher", "unsicher_grund")

#: The members that carry typed content per locale — always the same locales.
TYPED_FIELDS: Final = ("format_reason", "explanation_content", "speech")

#: A stable identifier: lower-case, digits, hyphens.
SLUG: Final = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
#: A locale: two lower-case letters, optionally a region.
LOCALE: Final = re.compile(r"[a-z]{2}(-[A-Z]{2})?")
#: A role or slot name — an English data identifier.
ROLE: Final = re.compile(r"[a-z][a-z0-9_]*")
#: A role placeholder in a speech pattern.
PLACEHOLDER: Final = re.compile(r"\{([a-z][a-z0-9_]*)\}")
#: What plain text must not contain: Markdown, LaTeX or HTML control.
_NOT_PLAIN: Final = re.compile(r"[\n\r*$`\\\[\]]|</?[a-zA-Z]")
#: The end of a sentence, as the symbol tree counts it.
_SENTENCE_END: Final = re.compile(r"[.!?](?=\s|$)")

# --- The labels the visible card is composed with ---------------------------------
#
# Word for word the labels of the symbol tree (`CONTENT_LABELS` in
# `verify-explanation-formats.py`, `GREEK_POSITION` in `build_53.py`,
# `GREEK_HEADINGS` in `writing_rule.py`). They are the one part of an explanation
# that is not data of the delivery: the delivery carries the card they produce,
# and the import holds every delivered card against `compose_markdown()`.


@dataclass(frozen=True)
class CardLabels:
    """The fixed words of a composed card in one language."""

    operator: tuple[str, str, str]
    relation: tuple[str, str, str, str]
    modifier: tuple[str, str, str]
    layout: str
    parts: str
    composition: str
    identity: str
    meaning_rule: str
    contexts: str
    notes: Mapping[str, str]
    #: The line below the example of a Greek letter card.
    greek_position: str
    #: The heading above the canonical notations — also a member of the block.
    greek_heading: str


CARD_LABELS: Final[Mapping[str, CardLabels]] = {
    "de": CardLabels(
        operator=("Eingaben", "Handlung", "Ergebnis"),
        relation=("Linke Rolle", "Rechte Rolle", "Behauptung", "Wahrheitsbedingung"),
        modifier=("Position", "Grundausdruck", "Wirkung"),
        layout="Anordnung",
        parts="Teile und Plätze",
        composition="Zusammenspiel",
        identity="Identität",
        meaning_rule="Bedeutungsregel",
        contexts="Kontexte",
        notes={
            "ambiguity": "Mehrdeutigkeit",
            "variants": "Andere Verwendung",
            "confusion": "Nicht verwechseln",
            "later_use": "Später",
        },
        greek_position=(
            "**Alphabetplatz:** {position} von 24 · **Kleinbuchstabe:** {lower} · "
            "**Großbuchstabe:** {upper}"
        ),
        greek_heading="Kanonische Notationen für:",
    ),
    "en": CardLabels(
        operator=("Inputs", "Action", "Output"),
        relation=("Left role", "Right role", "Claim", "Truth condition"),
        modifier=("Position", "Base expression", "Effect"),
        layout="Layout",
        parts="Parts and slots",
        composition="Composition",
        identity="Identity",
        meaning_rule="Meaning rule",
        contexts="Contexts",
        notes={
            "ambiguity": "Ambiguity",
            "variants": "Other use",
            "confusion": "Do not confuse",
            "later_use": "Later",
        },
        greek_position=(
            "**Alphabet position:** {position} of 24 · **Lowercase:** {lower} · "
            "**Uppercase:** {upper}"
        ),
        greek_heading="Canonical notations for:",
    ),
}


class CardCompositionError(ValueError):
    """A card cannot be composed: the content is not of its form, or there are no
    labels for its locale. Raised only for content `judge_symbol()` would refuse.
    """


def compose_markdown(kind: str, content: Mapping[str, Any], locale: str) -> str:
    """The Markdown of the visible card — the composition of the symbol tree.

    Summary, example, the typed block, then the notes **in the order they are
    stored in**: the order is content, the delivery uses both `confusion` before
    `variants` and the other way round.

    A Greek letter card shows its heading with the list of canonical notations —
    or, when there are none, the statement `no_canonical_use` **instead** of the
    heading (decision 52e §2).
    """
    labels = CARD_LABELS.get(locale)
    if labels is None:
        raise CardCompositionError(f"no card labels for locale {locale!r}")
    try:
        block = content[kind]
        sections = [f"**{content['summary']}**", f"$$\n{content['example_latex']}\n$$"]
        if kind in KIND_FIELDS:
            names: tuple[str, ...] = getattr(labels, kind)
            sections.extend(
                f"**{name}:** {block[field]}"
                for field, name in zip(KIND_FIELDS[kind], names, strict=True)
            )
        elif kind == "structure":
            parts = "\n".join(f"- **{part['marker']}:** {part['role']}" for part in block["parts"])
            sections.append(f"**{labels.layout}:** {block['layout']}")
            sections.append(f"**{labels.parts}:**\n\n{parts}")
            sections.append(f"**{labels.composition}:** {block['composition']}")
        elif kind == "named_symbol":
            contexts = "\n".join(
                f"- **{item['context']}:** {item['meaning']}" for item in block["contexts"]
            )
            sections.append(f"**{labels.identity}:** {block['identity']}")
            sections.append(f"**{labels.meaning_rule}:** {block['meaning_rule']}")
            sections.append(f"**{labels.contexts}:**\n\n{contexts}")
        elif kind == "greek_letter":
            sections.append(
                labels.greek_position.format(
                    position=block["alphabet_position"],
                    lower=block["lowercase_glyph"],
                    upper=block["uppercase_glyph"],
                )
            )
            notations = block["canonical_notations"]
            if notations:
                listed = "\n".join(
                    f"- ${item['notation_latex']}$: {item['meaning']}" for item in notations
                )
                sections.append(f"**{block['heading']}**\n\n{listed}")
            else:
                sections.append(str(block["no_canonical_use"]))
        else:
            raise CardCompositionError(f"unknown explanation_kind {kind!r}")
        sections.extend(
            f"**{labels.notes[name]}:** {value}" for name, value in content.get("notes", {}).items()
        )
    except (KeyError, TypeError, AttributeError) as fehler:
        raise CardCompositionError(
            f"the content is not of the form {kind!r}: {type(fehler).__name__}"
        ) from fehler
    return "\n\n".join(sections)


# --- What a record is judged against -----------------------------------------------


@dataclass(frozen=True)
class ClassKinds:
    """The class ids of the catalog, by what a class is.

    A symbol carries exactly one **stage**, at least one **topic** or
    **notation** class, and never a **superclass** — those are navigation
    (`klassen-v2.json`: "Superclasses have parent_id null and are navigation
    only").
    """

    stages: frozenset[str]
    topics: frozenset[str]
    notation: frozenset[str]
    superclasses: frozenset[str]

    @property
    def assignable(self) -> frozenset[str]:
        """What a symbol — and a subexercise — may name besides its stage."""
        return self.topics | self.notation

    @property
    def all(self) -> frozenset[str]:
        return self.stages | self.topics | self.notation | self.superclasses


@dataclass(frozen=True)
class LatexVocabulary:
    """The commands and environments that occur in formulas of the catalog."""

    commands: frozenset[str]
    environments: frozenset[str]


@dataclass(frozen=True)
class FormContext:
    """What `judge_symbol()` holds a record against, besides the record itself."""

    classes: ClassKinds
    vocabulary: LatexVocabulary
    #: The language that must be complete — in label and card (module head).
    fallback_locale: str


# --- LaTeX, as far as the host can tell --------------------------------------------

#: A control sequence: a backslash and letters, or a backslash and one character.
_COMMAND: Final = re.compile(r"\\(?:[A-Za-z]+|.)", re.DOTALL)
_ENVIRONMENT: Final = re.compile(r"\\(begin|end)\{([^{}]*)\}")
_TEXT_COMMAND: Final = "\\text"
#: The placeholder of an insert template (`\\frac{#?}{#?}`).
SLOT: Final = "#?"
#: The last code point of ASCII. What lies beyond is text, not mathematics.
_LAST_ASCII: Final = 127


def latex_fields(record: Mapping[str, Any]) -> Iterable[str]:
    """Every formula a symbol record carries — tolerant of a record that is not
    of its form yet: what is no text is left out, and `judge_symbol()` says so.
    """

    def texts(*values: Any) -> Iterable[str]:
        return (value for value in values if isinstance(value, str))

    yield from texts(record.get("latex"), record.get("insert"))
    contents = record.get("explanation_content")
    for content in contents.values() if isinstance(contents, dict) else ():
        if not isinstance(content, dict):
            continue
        yield from texts(content.get("example_latex"))
        block = content.get("greek_letter")
        notations = block.get("canonical_notations") if isinstance(block, dict) else None
        for item in notations if isinstance(notations, list) else ():
            if isinstance(item, dict):
                yield from texts(item.get("notation_latex"))
    speeches = record.get("speech")
    for speech in speeches.values() if isinstance(speeches, dict) else ():
        if not isinstance(speech, dict):
            continue
        tests = [speech.get("test"), *(speech.get("tests") or [])]
        for test in tests:
            if isinstance(test, dict):
                yield from texts(test.get("latex"))


def latex_vocabulary(records: Iterable[Mapping[str, Any]]) -> LatexVocabulary:
    """The commands and environments of every formula of these records.

    **Derived from the catalog, not listed here.** The symbol tree rendered
    every one of these formulas with the client's KaTeX; the set is therefore
    "what somebody has seen render".
    """
    commands: set[str] = set()
    environments: set[str] = set()
    for record in records:
        for formula in latex_fields(record):
            commands.update(match.group(0) for match in _COMMAND.finditer(formula))
            environments.update(match.group(2) for match in _ENVIRONMENT.finditer(formula))
    return LatexVocabulary(commands=frozenset(commands), environments=frozenset(environments))


def latex_findings(
    value: Any,
    where: str,
    vocabulary: LatexVocabulary,
    *,
    maximum: int | None = MAX_LATEX,
    slots: bool = False,
) -> list[str]:
    """What the host can say against a formula without rendering it.

    See the module head for what this is and what it is not. `slots` admits the
    placeholder `#?` of an insert template.
    """
    if not isinstance(value, str):
        return [f"{where}: must be text"]
    findings: list[str] = []
    if not value.strip() or value != value.strip():
        return [f"{where}: must be non-empty and trimmed"]
    if "\n" in value or "\r" in value:
        return [f"{where}: must be one line"]
    if maximum is not None and len(value) > maximum:
        findings.append(f"{where}: exceeds {maximum} characters")

    depth = 0
    in_text: list[int] = []  # the brace depths at which a \text{…} was opened
    position = 0
    pending_text = False
    while position < len(value):
        character = value[position]
        if character == "\\":
            match = _COMMAND.match(value, position)
            if match is None:
                findings.append(f"{where}: ends with a backslash")
                break
            command = match.group(0)
            if command not in vocabulary.commands:
                findings.append(
                    f"{where}: the command {command} occurs in no formula of the catalog; "
                    f"the host cannot render and cannot vouch for it"
                )
            pending_text = command == _TEXT_COMMAND
            position = match.end()
            continue
        if character == "{":
            depth += 1
            if pending_text:
                in_text.append(depth)
        elif character == "}":
            if in_text and in_text[-1] == depth:
                in_text.pop()
            depth -= 1
            if depth < 0:
                findings.append(f"{where}: a closing brace without an opening one")
                break
        elif character == "$":
            findings.append(f"{where}: a formula carries no $")
        elif character == "#":
            if not (slots and value.startswith(SLOT, position)):
                findings.append(f"{where}: # stands only in the placeholder {SLOT} of a template")
        elif ord(character) > _LAST_ASCII:
            if not in_text:
                findings.append(
                    f"{where}: the character {character!r} stands outside \\text{{…}}; "
                    f"strict KaTeX refuses text characters in math mode"
                )
            elif not unicodedata.category(character).startswith("L"):
                findings.append(
                    f"{where}: the character {character!r} inside \\text{{…}} is no letter; "
                    f"strict KaTeX has no glyph for it"
                )
        if not character.isspace():
            pending_text = False
        position += 1
    else:
        if depth != 0:
            findings.append(f"{where}: {depth} brace(s) left open")

    lefts = len(re.findall(r"\\left(?![A-Za-z])", value))
    rights = len(re.findall(r"\\right(?![A-Za-z])", value))
    if lefts != rights:
        findings.append(f"{where}: {lefts} \\left against {rights} \\right")

    opened: list[str] = []
    for match in _ENVIRONMENT.finditer(value):
        action, name = match.group(1), match.group(2)
        if name not in vocabulary.environments:
            findings.append(
                f"{where}: the environment {name!r} occurs in no formula of the catalog"
            )
        if action == "begin":
            opened.append(name)
        elif not opened or opened.pop() != name:
            findings.append(f"{where}: \\end{{{name}}} closes nothing that is open")
            break
    else:
        if opened:
            findings.append(f"{where}: \\begin{{{opened[-1]}}} is never closed")
    return findings


# --- Plain text, patterns, sentences -------------------------------------------------


def sentence_count(value: str) -> int:
    """How many sentences a text has — the count of the symbol tree."""
    return len(_SENTENCE_END.findall(value))


def text_findings(value: Any, where: str, maximum: int = MAX_TEXT) -> list[str]:
    """The plain-text rule: one trimmed line, bounded, no Markdown/LaTeX/HTML control.

    "Trimmed" is asked with `str.strip()`, so a line break at the end is found —
    the place where the pattern of the schema is lenient under Python's `re`
    (report 53 §13).
    """
    if not isinstance(value, str):
        return [f"{where}: must be text"]
    if not value.strip() or value != value.strip():
        return [f"{where}: must be non-empty and trimmed"]
    findings: list[str] = []
    if "\n" in value or "\r" in value:
        findings.append(f"{where}: must be one line")
    if len(value) > maximum:
        findings.append(f"{where}: exceeds {maximum} characters")
    if _NOT_PLAIN.search(value):
        findings.append(f"{where}: must be plain text (no Markdown, LaTeX or HTML control)")
    return findings


def _exact_keys(value: Any, expected: Iterable[str], where: str) -> list[str]:
    """Missing and unexpected members of an object — both by name."""
    if not isinstance(value, dict):
        return [f"{where}: must be an object"]
    wanted = set(expected)
    findings = [f"{where}: missing member {name}" for name in sorted(wanted - set(value))]
    findings.extend(f"{where}: unexpected member {name}" for name in sorted(set(value) - wanted))
    return findings


def _template_findings(template: Any, roles: Iterable[str], where: str) -> list[str]:
    """A speech pattern names exactly its roles, each once, and no stray brace."""
    findings = text_findings(template, where, MAX_SPEECH_TEXT)
    if findings:
        return findings
    placeholders = PLACEHOLDER.findall(template)
    if re.search(r"[{}]", PLACEHOLDER.sub("", template)):
        findings.append(f"{where}: contains malformed placeholders")
    if set(placeholders) != set(roles):
        findings.append(f"{where}: the placeholders must be exactly the declared roles")
    if len(placeholders) != len(set(placeholders)):
        findings.append(f"{where}: repeats a role placeholder")
    return findings


def expand_pattern(pattern: str, values: Mapping[str, str]) -> str:
    """A speech pattern with its roles filled in."""
    result = pattern
    for role, value in values.items():
        result = result.replace("{" + role + "}", value)
    return result


def _text_list_findings(value: Any, where: str) -> list[str]:
    if not isinstance(value, list):
        return [f"{where}: must be a list"]
    findings = [
        finding
        for index, item in enumerate(value)
        for finding in text_findings(item, f"{where}[{index}]", MAX_SPEECH_TEXT)
    ]
    if not findings and len(set(value)) != len(value):
        findings.append(f"{where}: contains duplicates")
    return findings


def _roles_findings(roles: Any, where: str, *, may_be_empty: bool) -> list[str]:
    if not isinstance(roles, dict) or (not roles and not may_be_empty):
        return [f"{where}: must be a {'' if may_be_empty else 'non-empty '}object of roles"]
    findings: list[str] = []
    for role, description in roles.items():
        if not isinstance(role, str) or ROLE.fullmatch(role) is None:
            findings.append(f"{where}: invalid role name {role!r}")
        findings.extend(text_findings(description, f"{where}.{role}", MAX_SPEECH_TEXT))
    return findings


def _pattern_test_findings(
    test: Any, roles: Mapping[str, Any], template: Any, where: str, vocabulary: LatexVocabulary
) -> list[str]:
    findings = _exact_keys(test, ("latex", "values", "spoken"), where)
    if findings:
        return findings
    findings.extend(latex_findings(test["latex"], f"{where}.latex", vocabulary))
    findings.extend(_exact_keys(test["values"], roles, f"{where}.values"))
    if isinstance(test["values"], dict):
        for role, value in test["values"].items():
            findings.extend(text_findings(value, f"{where}.values.{role}", MAX_SPEECH_TEXT))
    findings.extend(text_findings(test["spoken"], f"{where}.spoken", MAX_SPEECH_TEXT))
    if findings or not isinstance(template, str):
        return findings
    if PLACEHOLDER.search(test["spoken"]):
        findings.append(f"{where}.spoken: must be a concrete example, not a pattern")
    if expand_pattern(template, test["values"]) != test["spoken"]:
        findings.append(f"{where}.spoken: does not instantiate the primary pattern")
    return findings


def speech_findings(speech: Any, where: str, vocabulary: LatexVocabulary) -> list[str]:
    """The separate speech contract of order 48a — exactly one of four modes."""
    if not isinstance(speech, dict):
        return [f"{where}: must be an object"]
    mode = speech.get("mode")
    if mode not in SPEECH_MODES:
        return [f"{where}: unknown speech mode {mode!r}"]

    if mode == "name":
        findings = _exact_keys(speech, ("mode", "primary", "alternatives", "test"), where)
        if findings:
            return findings
        findings.extend(_template_findings(speech["primary"], (), f"{where}.primary"))
        findings.extend(_text_list_findings(speech["alternatives"], f"{where}.alternatives"))
        if isinstance(speech["alternatives"], list):
            for index, alternative in enumerate(speech["alternatives"]):
                findings.extend(
                    _template_findings(alternative, (), f"{where}.alternatives[{index}]")
                )
        test = speech["test"]
        findings.extend(_exact_keys(test, ("latex", "spoken"), f"{where}.test"))
        if isinstance(test, dict) and {"latex", "spoken"} <= set(test):
            findings.extend(latex_findings(test["latex"], f"{where}.test.latex", vocabulary))
            findings.extend(text_findings(test["spoken"], f"{where}.test.spoken", MAX_SPEECH_TEXT))
            if test["spoken"] != speech["primary"]:
                findings.append(f"{where}.test.spoken: must equal the primary name")
        return _distinct(findings)

    if mode == "pattern":
        findings = _exact_keys(speech, ("mode", "primary", "alternatives", "roles", "test"), where)
        if findings:
            return findings
        roles = speech["roles"]
        findings.extend(_roles_findings(roles, f"{where}.roles", may_be_empty=False))
        if not isinstance(roles, dict):
            return findings
        findings.extend(_template_findings(speech["primary"], roles, f"{where}.primary"))
        findings.extend(_text_list_findings(speech["alternatives"], f"{where}.alternatives"))
        if isinstance(speech["alternatives"], list):
            for index, alternative in enumerate(speech["alternatives"]):
                findings.extend(
                    _template_findings(alternative, roles, f"{where}.alternatives[{index}]")
                )
        findings.extend(
            _pattern_test_findings(
                speech["test"], roles, speech["primary"], f"{where}.test", vocabulary
            )
        )
        return _distinct(findings)

    if mode == "contextual":
        findings = _exact_keys(speech, ("mode", "readings", "tests"), where)
        if findings:
            return findings
        readings = speech["readings"]
        if not isinstance(readings, list) or not MIN_READINGS <= len(readings) <= MAX_READINGS:
            return [f"{where}.readings: must contain {MIN_READINGS}..{MAX_READINGS} contexts"]
        usable = True
        for index, reading in enumerate(readings):
            at = f"{where}.readings[{index}]"
            shape = _exact_keys(reading, ("when", "primary", "alternatives", "roles"), at)
            if shape:
                findings.extend(shape)
                usable = False
                continue
            findings.extend(text_findings(reading["when"], f"{at}.when", MAX_SPEECH_TEXT))
            findings.extend(_roles_findings(reading["roles"], f"{at}.roles", may_be_empty=True))
            if not isinstance(reading["roles"], dict):
                usable = False
                continue
            findings.extend(
                _template_findings(reading["primary"], reading["roles"], f"{at}.primary")
            )
            findings.extend(_text_list_findings(reading["alternatives"], f"{at}.alternatives"))
            if isinstance(reading["alternatives"], list):
                for number, alternative in enumerate(reading["alternatives"]):
                    findings.extend(
                        _template_findings(
                            alternative, reading["roles"], f"{at}.alternatives[{number}]"
                        )
                    )
        tests = speech["tests"]
        if not isinstance(tests, list):
            return [*findings, f"{where}.tests: must be a list"]
        covered: set[int] = set()
        for index, test in enumerate(tests):
            at = f"{where}.tests[{index}]"
            shape = _exact_keys(test, ("latex", "reading_index", "values", "spoken"), at)
            if shape:
                findings.extend(shape)
                continue
            reading_index = test["reading_index"]
            if type(reading_index) is not int or not 0 <= reading_index < len(readings):
                findings.append(f"{at}.reading_index: names no reading")
                continue
            covered.add(reading_index)
            if not usable:
                continue
            reading = readings[reading_index]
            findings.extend(
                _pattern_test_findings(
                    {key: test[key] for key in ("latex", "values", "spoken")},
                    reading["roles"],
                    reading["primary"],
                    at,
                    vocabulary,
                )
            )
        if covered != set(range(len(readings))):
            findings.append(f"{where}.tests: must cover every contextual reading")
        return _distinct(findings)

    # silent: a typographic sign is not read aloud.
    findings = _exact_keys(speech, ("mode", "primary", "alternatives", "test"), where)
    if findings:
        return findings
    if speech["primary"] is not None:
        findings.append(f"{where}.primary: silent speech has no primary")
    if speech["alternatives"] != []:
        findings.append(f"{where}.alternatives: silent speech has no alternatives")
    test = speech["test"]
    findings.extend(_exact_keys(test, ("latex", "spoken"), f"{where}.test"))
    if isinstance(test, dict) and {"latex", "spoken"} <= set(test):
        findings.extend(latex_findings(test["latex"], f"{where}.test.latex", vocabulary))
        if test["spoken"] != "":
            findings.append(f"{where}.test.spoken: silent speech is spoken as nothing")
    return _distinct(findings)


def _distinct(findings: Sequence[str]) -> list[str]:
    """Each finding once, in the order found."""
    return list(dict.fromkeys(findings))


# --- The typed content of one locale -------------------------------------------------


def _notes_findings(notes: Any, where: str) -> list[str]:
    if not isinstance(notes, dict) or not notes:
        return [f"{where}: must be a non-empty object"]
    findings = [
        f"{where}: unexpected member {name}" for name in sorted(set(notes) - set(NOTE_FIELDS))
    ]
    for name, value in notes.items():
        findings.extend(text_findings(value, f"{where}.{name}"))
    return findings


def _greek_findings(block: Any, where: str, locale: str, vocabulary: LatexVocabulary) -> list[str]:
    """The conditional structure of a Greek letter card.

    **Zero to six notations, and `no_canonical_use` exactly when there are
    none** — in both directions: a card with notations must not carry the
    statement, a card without them must.
    """
    if not isinstance(block, dict):
        return [f"{where}: must be an object"]
    notations = block.get("canonical_notations")
    if not isinstance(notations, list) or len(notations) > MAX_CANONICAL_NOTATIONS:
        return [
            f"{where}.canonical_notations: must be a list of 0..{MAX_CANONICAL_NOTATIONS} entries"
        ]
    expected = set(GREEK_FIELDS) | ({"no_canonical_use"} if not notations else set())
    findings: list[str] = []
    for name in sorted(expected - set(block)):
        reason = " (required when canonical_notations is empty)"
        findings.append(
            f"{where}: missing member {name}{reason if name == 'no_canonical_use' else ''}"
        )
    for name in sorted(set(block) - expected):
        reason = " (allowed only when canonical_notations is empty)"
        findings.append(
            f"{where}: unexpected member {name}{reason if name == 'no_canonical_use' else ''}"
        )
    if findings:
        return findings

    labels = CARD_LABELS.get(locale)
    if labels is not None and block["heading"] != labels.greek_heading:
        findings.append(f"{where}.heading: must be exactly {labels.greek_heading!r}")
    position = block["alphabet_position"]
    if type(position) is not int or not 1 <= position <= ALPHABET_POSITIONS:
        findings.append(f"{where}.alphabet_position: must be 1..{ALPHABET_POSITIONS}")
    for name in ("lowercase_glyph", "uppercase_glyph"):
        if not isinstance(block[name], str) or len(block[name]) != 1:
            findings.append(f"{where}.{name}: must be exactly one character")
    for index, item in enumerate(notations):
        at = f"{where}.canonical_notations[{index}]"
        shape = _exact_keys(item, ("notation_latex", "meaning"), at)
        if shape:
            findings.extend(shape)
            continue
        findings.extend(latex_findings(item["notation_latex"], f"{at}.notation_latex", vocabulary))
        findings.extend(text_findings(item["meaning"], f"{at}.meaning"))
    if not notations:
        statement = block["no_canonical_use"]
        own = text_findings(statement, f"{where}.no_canonical_use", MAX_NO_CANONICAL_USE)
        findings.extend(own)
        if not own and not MIN_SENTENCES <= sentence_count(statement) <= MAX_SENTENCES:
            findings.append(f"{where}.no_canonical_use: must be one or two sentences")
    return findings


def content_findings(
    kind: str, content: Any, where: str, locale: str, vocabulary: LatexVocabulary
) -> list[str]:
    """The visible content of one locale: the common core, **exactly one** typed
    block — the one of `kind` — and optional notes.
    """
    if not isinstance(content, dict):
        return [f"{where}: must be an object"]
    expected = {"summary", "example_latex", kind} | ({"notes"} if "notes" in content else set())
    findings = _exact_keys(content, expected, where)
    if findings:
        return findings
    findings.extend(text_findings(content["summary"], f"{where}.summary", MAX_SUMMARY))
    findings.extend(latex_findings(content["example_latex"], f"{where}.example_latex", vocabulary))
    block, at = content[kind], f"{where}.{kind}"

    if kind in KIND_FIELDS:
        shape = _exact_keys(block, KIND_FIELDS[kind], at)
        findings.extend(shape)
        if not shape:
            for name in KIND_FIELDS[kind]:
                findings.extend(text_findings(block[name], f"{at}.{name}"))
    elif kind == "structure":
        shape = _exact_keys(block, ("layout", "parts", "composition"), at)
        findings.extend(shape)
        if not shape:
            findings.extend(text_findings(block["layout"], f"{at}.layout"))
            findings.extend(text_findings(block["composition"], f"{at}.composition"))
            findings.extend(_parts_findings(block["parts"], f"{at}.parts"))
    elif kind == "named_symbol":
        shape = _exact_keys(block, ("identity", "meaning_rule", "contexts"), at)
        findings.extend(shape)
        if not shape:
            findings.extend(text_findings(block["identity"], f"{at}.identity"))
            findings.extend(text_findings(block["meaning_rule"], f"{at}.meaning_rule"))
            findings.extend(_contexts_findings(block["contexts"], f"{at}.contexts"))
    else:
        findings.extend(_greek_findings(block, at, locale, vocabulary))

    if "notes" in content:
        findings.extend(_notes_findings(content["notes"], f"{where}.notes"))
    return findings


def _parts_findings(parts: Any, where: str) -> list[str]:
    if not isinstance(parts, list) or not MIN_STRUCTURE_PARTS <= len(parts) <= MAX_STRUCTURE_PARTS:
        return [f"{where}: must contain {MIN_STRUCTURE_PARTS}..{MAX_STRUCTURE_PARTS} parts"]
    findings: list[str] = []
    slots: list[str] = []
    for index, part in enumerate(parts):
        at = f"{where}[{index}]"
        shape = _exact_keys(part, ("slot", "marker", "role"), at)
        if shape:
            findings.extend(shape)
            continue
        slot = part["slot"]
        if not isinstance(slot, str) or ROLE.fullmatch(slot) is None or len(slot) > MAX_SLOT:
            findings.append(f"{at}.slot: must be an English data identifier")
        else:
            slots.append(slot)
        findings.extend(text_findings(part["marker"], f"{at}.marker", MAX_MARKER))
        findings.extend(text_findings(part["role"], f"{at}.role"))
    if len(slots) != len(set(slots)):
        findings.append(f"{where}: slots must be unique")
    return findings


def _contexts_findings(contexts: Any, where: str) -> list[str]:
    if not isinstance(contexts, list) or not MIN_CONTEXTS <= len(contexts) <= MAX_CONTEXTS:
        return [f"{where}: must contain {MIN_CONTEXTS}..{MAX_CONTEXTS} contexts"]
    findings: list[str] = []
    for index, context in enumerate(contexts):
        at = f"{where}[{index}]"
        shape = _exact_keys(context, ("context", "meaning"), at)
        if shape:
            findings.extend(shape)
            continue
        findings.extend(text_findings(context["context"], f"{at}.context"))
        findings.extend(text_findings(context["meaning"], f"{at}.meaning"))
    return findings


# --- One symbol ------------------------------------------------------------------


def _localized_findings(
    value: Any, where: str, *, minimum: int, maximum: int, plain: bool
) -> list[str]:
    """A text per locale: the keys are locales, the values bounded texts."""
    if not isinstance(value, dict) or not value:
        return [f"{where}: must be a non-empty object of texts by locale"]
    findings: list[str] = []
    for locale, text in value.items():
        at = f"{where}.{locale}"
        if not isinstance(locale, str) or LOCALE.fullmatch(locale) is None:
            findings.append(f"{where}: {locale!r} is no locale")
        if not isinstance(text, str):
            findings.append(f"{at}: must be text")
            continue
        if not minimum <= len(text) <= maximum:
            findings.append(f"{at}: must have {minimum}..{maximum} characters")
        if plain:
            if text != text.strip() or "\n" in text or "\r" in text:
                findings.append(f"{at}: must be one trimmed line")
            elif _NOT_PLAIN.search(text):
                findings.append(f"{at}: must be plain text (no Markdown, LaTeX or HTML control)")
    return findings


def _class_findings(class_ids: Any, where: str, classes: ClassKinds) -> list[str]:
    """**Exactly one stage**, at least one topic or notation class, no superclass."""
    if not isinstance(class_ids, list) or not class_ids:
        return [f"{where}: must be a non-empty list of class ids"]
    if not all(isinstance(class_id, str) for class_id in class_ids):
        return [f"{where}: every entry must be a class id"]
    findings: list[str] = []
    if len(set(class_ids)) != len(class_ids):
        findings.append(f"{where}: names a class twice")
    unknown = sorted(set(class_ids) - classes.all)
    if unknown:
        findings.append(f"{where}: unknown classes {unknown}")
    navigation = sorted(set(class_ids) & classes.superclasses)
    if navigation:
        findings.append(
            f"{where}: {navigation} are superclasses — navigation, never assigned to a symbol"
        )
    stages = [class_id for class_id in class_ids if class_id in classes.stages]
    if len(stages) != 1:
        findings.append(f"{where}: must carry exactly one stage, carries {len(stages)}: {stages}")
    if not set(class_ids) & classes.assignable:
        findings.append(f"{where}: must carry at least one topic or notation class")
    return findings


def typed_locales(record: Mapping[str, Any]) -> tuple[str, ...]:
    """The locales a record carries typed content in — sorted."""
    content = record.get("explanation_content")
    return tuple(sorted(content)) if isinstance(content, dict) else ()


def judge_symbol(record: Mapping[str, Any], context: FormContext) -> list[str]:
    """Everything that speaks against one symbol record. Empty: the record holds.

    The one function of the import and of the console — see the module head.
    Findings name the symbol, the place and the rule; they may quote a value,
    because master data are our own curated content and not user data.
    """
    identifier = record.get("id")
    name = identifier if isinstance(identifier, str) and identifier else "<symbol without id>"
    vocabulary = context.vocabulary

    allowed = set(RECORD_FIELDS) | set(OPTIONAL_RECORD_FIELDS)
    findings = [f"{name}: missing member {field}" for field in RECORD_FIELDS if field not in record]
    findings.extend(f"{name}: unexpected member {field}" for field in sorted(set(record) - allowed))
    if findings:
        return findings

    if not isinstance(identifier, str) or SLUG.fullmatch(identifier) is None:
        findings.append(f"{name}.id: must be a lower-case identifier with hyphens")
    elif len(identifier) > MAX_ID:
        findings.append(f"{name}.id: exceeds {MAX_ID} characters")
    findings.extend(latex_findings(record["latex"], f"{name}.latex", vocabulary, maximum=None))
    if "insert" in record:
        findings.extend(
            latex_findings(
                record["insert"], f"{name}.insert", vocabulary, maximum=None, slots=True
            )
        )
    unicode_sign = record["unicode"]
    if unicode_sign is not None and (
        not isinstance(unicode_sign, str) or not 1 <= len(unicode_sign) <= MAX_UNICODE
    ):
        findings.append(f"{name}.unicode: must be null or 1..{MAX_UNICODE} characters")

    findings.extend(
        _localized_findings(
            record["label"], f"{name}.label", minimum=MIN_LABEL, maximum=MAX_LABEL, plain=True
        )
    )
    findings.extend(
        _localized_findings(
            record["explanation"],
            f"{name}.explanation",
            minimum=1,
            maximum=MAX_MARKDOWN,
            plain=False,
        )
    )
    for field in ("label", "explanation"):
        value = record[field]
        if isinstance(value, dict) and not str(value.get(context.fallback_locale, "")).strip():
            findings.append(
                f"{name}.{field}: the fallback language {context.fallback_locale!r} is missing"
            )

    if record["explanation_format"] != EXPLANATION_FORMAT:
        findings.append(f"{name}.explanation_format: must be {EXPLANATION_FORMAT!r}")
    kind = record["explanation_kind"]
    if kind not in KINDS:
        findings.append(f"{name}.explanation_kind: unknown form {kind!r}")

    findings.extend(_class_findings(record["class_ids"], f"{name}.class_ids", context.classes))
    findings.extend(_sources_findings(record, name))
    if kind in KINDS:
        findings.extend(_typed_findings(record, name, kind, context))
    return _distinct(findings)


def _sources_findings(record: Mapping[str, Any], name: str) -> list[str]:
    findings: list[str] = []
    sources = record["quelle"]
    if (
        not isinstance(sources, list)
        or not sources
        or not all(isinstance(source, str) and len(source) >= MIN_SOURCE for source in sources)
        or len(set(sources)) != len(sources)
    ):
        findings.append(f"{name}.quelle: must be a non-empty list of distinct sources")
    has_flag, has_reason = "unsicher" in record, "unsicher_grund" in record
    if has_flag != has_reason:
        findings.append(f"{name}: unsicher and unsicher_grund stand together or not at all")
    if has_flag and not isinstance(record["unsicher"], bool):
        findings.append(f"{name}.unsicher: must be true or false")
    if has_reason and (
        not isinstance(record["unsicher_grund"], str)
        or len(record["unsicher_grund"]) < MIN_UNCERTAIN_REASON
    ):
        findings.append(f"{name}.unsicher_grund: must be a text of at least 10 characters")
    return findings


def _typed_findings(
    record: Mapping[str, Any], name: str, kind: str, context: FormContext
) -> list[str]:
    """Reason, content and speech per locale — and the card they compose."""
    findings: list[str] = []
    for field in TYPED_FIELDS:
        if not isinstance(record[field], dict) or not record[field]:
            findings.append(f"{name}.{field}: must be a non-empty object by locale")
    if findings:
        return findings

    locales = typed_locales(record)
    for field in TYPED_FIELDS:
        if tuple(sorted(record[field])) != locales:
            findings.append(
                f"{name}.{field}: carries the locales {sorted(record[field])}, the content "
                f"carries {list(locales)} — reason, content and speech stand together"
            )
    explanation = record["explanation"] if isinstance(record["explanation"], dict) else {}
    if findings:
        return findings

    for locale in locales:
        if LOCALE.fullmatch(locale) is None:
            findings.append(f"{name}.explanation_content: {locale!r} is no locale")
            continue
        reason = record["format_reason"][locale]
        at = f"{name}.format_reason.{locale}"
        own = text_findings(reason, at, MAX_FORMAT_REASON)
        findings.extend(own)
        if not own and not MIN_SENTENCES <= sentence_count(reason) <= MAX_SENTENCES:
            findings.append(f"{at}: must be one or two sentences")

        content = record["explanation_content"][locale]
        at = f"{name}.explanation_content.{locale}"
        own = content_findings(kind, content, at, locale, context.vocabulary)
        findings.extend(own)
        findings.extend(
            speech_findings(record["speech"][locale], f"{name}.speech.{locale}", context.vocabulary)
        )

        if locale not in CARD_LABELS:
            findings.append(
                f"{at}: there are no card labels for the locale {locale!r}; typed content "
                f"can be composed in {sorted(CARD_LABELS)}. A translation without typed "
                f"content is delivered as explanation.{locale} alone."
            )
        elif locale not in explanation:
            findings.append(f"{name}.explanation.{locale}: the composed card is missing")
        elif not own and explanation[locale] != compose_markdown(kind, content, locale):
            findings.append(
                f"{name}.explanation.{locale}: is not the composition of its typed content"
            )

    findings.extend(_across_locales(record, name, kind, locales))
    return findings


def _across_locales(
    record: Mapping[str, Any], name: str, kind: str, locales: Sequence[str]
) -> list[str]:
    """What must be the same in every language: the anatomy, not the words."""
    contents = [record["explanation_content"][locale] for locale in locales]
    blocks: list[dict[str, Any]] = [
        content[kind]
        for content in contents
        if isinstance(content, dict) and isinstance(content.get(kind), dict)
    ]
    if len(blocks) != len(locales):
        # A language whose block is not of its form: said where it is judged.
        return []
    findings: list[str] = []
    if kind == "structure":
        signatures = [
            [
                (part.get("slot"), part.get("marker"))
                for part in block.get("parts", [])
                if isinstance(part, dict)
            ]
            for block in blocks
            if isinstance(block.get("parts"), list)
        ]
        if len(signatures) == len(blocks) and any(sig != signatures[0] for sig in signatures):
            findings.append(
                f"{name}.explanation_content: the slots or markers of the structure differ "
                f"between {list(locales)}"
            )
    if kind == "greek_letter":
        for field in ("alphabet_position", "lowercase_glyph", "uppercase_glyph"):
            if any(block.get(field) != blocks[0].get(field) for block in blocks):
                findings.append(
                    f"{name}.explanation_content: {field} differs between {list(locales)}"
                )
        listed: list[list[Any]] = [
            block["canonical_notations"]
            for block in blocks
            if isinstance(block.get("canonical_notations"), list)
        ]
        if len(listed) == len(blocks):
            # The same notations in the same order; only the decimal separator
            # follows the language (3{,}14 against 3.14).
            normalized = [
                [
                    str(item.get("notation_latex")).replace("{,}", ".")
                    for item in notations
                    if isinstance(item, dict)
                ]
                for notations in listed
            ]
            if any(entry != normalized[0] for entry in normalized):
                findings.append(
                    f"{name}.explanation_content: the canonical notations differ between "
                    f"{list(locales)} beyond the decimal separator"
                )
    return findings


__all__ = [
    "ALPHABET_POSITIONS",
    "CARD_LABELS",
    "EXPLANATION_FORMAT",
    "GREEK_FIELDS",
    "KINDS",
    "KIND_FIELDS",
    "LOCALE",
    "MAX_CANONICAL_NOTATIONS",
    "MAX_FORMAT_REASON",
    "MAX_LABEL",
    "MAX_LATEX",
    "MAX_MARKDOWN",
    "MAX_MARKER",
    "MAX_NO_CANONICAL_USE",
    "MAX_SPEECH_TEXT",
    "MAX_SUMMARY",
    "MAX_TEXT",
    "MIN_LABEL",
    "NOTE_FIELDS",
    "OPTIONAL_RECORD_FIELDS",
    "PLACEHOLDER",
    "RECORD_FIELDS",
    "SLOT",
    "SLUG",
    "SPEECH_MODES",
    "TYPED_FIELDS",
    "CardCompositionError",
    "CardLabels",
    "ClassKinds",
    "FormContext",
    "LatexVocabulary",
    "compose_markdown",
    "content_findings",
    "expand_pattern",
    "judge_symbol",
    "latex_fields",
    "latex_findings",
    "latex_vocabulary",
    "sentence_count",
    "speech_findings",
    "text_findings",
    "typed_locales",
]
