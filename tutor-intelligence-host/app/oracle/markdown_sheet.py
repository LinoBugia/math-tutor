"""**A sheet from Markdown** — `POST /api/exercises/markdown` (order 54 §1).

The third way in, next to the upload (module A, one paid vision run) and the
curated sheet of the console (order 46). It exists for testing: Markdown with
LaTeX, typed or from a `.md` file, lands in `exercises` and `subexercises` like
any sheet — **without a vision run, without a provider run, without a
solution.** It costs nothing and it lays down rows.

## The format, and it is binding

> Jede Zeile `## <Kennung>` beginnt eine Teilaufgabe, zum Beispiel `## a)` oder
> `## 1`. Der Text bis zur nächsten solchen Zeile ist `subexercise_md`. Hat die
> Datei keine solche Zeile, wird sie eine einzige Teilaufgabe mit Kennung `1`.
> Text vor der ersten `##`-Zeile ist kein Teil einer Teilaufgabe und wird
> abgewiesen, weil es kein `exercise_md` gibt (Redesign §3).
>
> — order 54 §1, quoted, not translated

Read exactly:

* **A heading line** is a line that begins with `##`, followed by at least one
  blank or tab and a label. `###` is not one (a third `#` is not a blank), and
  neither is `##a)` without the blank — both are text. The label is the rest of
  the line without its surrounding blanks.
* **Line ends** `\\r\\n` and `\\r` become `\\n`, and a byte order mark at the very
  start is dropped: a file saved on another system must not become a different
  sheet.
* **The text of a subexercise** runs to the next heading line. Blank lines at its
  start and its end are not part of it; everything in between is kept byte for
  byte, blank lines and indentation included.
* **A fenced code block is not special.** A line `## x` inside ``` is a heading
  here. Named, not handled: a math sheet with a Markdown heading inside a code
  fence is not what this entry is for.

## What is refused — and nothing is written then

Before anything is written, against the numbers of the **reading** side — a
sheet written past them would be clean in the table and answer `500` at
`GET /api/exercises/{exerciseId}` for ever after (the error class of order 29a,
B-5; order 46 checks curated sheets the same way):

| finding | why |
|---|---|
| `text_before_first_subexercise` | there is no `exercise_md` to hold it (Redesign §3) |
| `empty_subexercise` | a subexercise without a task |
| `label_missing` | a heading line without a label |
| `label_out_of_range` | 1 to 200 characters, no control characters (`TeilaufgabeAnsicht`) |
| `label_repeated` | the learner picks a subexercise by its label (order 46's rule) |
| `subexercise_too_long` | more than 4 000 characters — `MediumMarkdown` of the view |
| `too_many_subexercises` | more than 50 — the bound order 46 set for a curated sheet |

Each finding names a **position** (the ordinal of the subexercise), never a
label or a line of the text: what the caller typed does not come back in an
error body (`app/core/errors.py`). Three refusals come before the text is read
at all: `markdown_too_large` (the `config` row `markdown.max_bytes`),
`markdown_not_utf8` and `markdown_empty`.

## What the sheet carries

* `origin = markdown` — the honest mark of order 54 §1. The console's catalog
  shows it, and where the costs of module A stand for other sheets it says why
  there are none. **The client realm does not see it**: the list and the view
  are what order 37 made them.
* `symbol_classes = []` — no model read the task, so nothing recommends a
  palette; the client shows the whole stock. Modules B and C may add classes
  later, as on any sheet (B-4).
* **No `runs` row.** Nobody ran anything.

The answer has the form of the answer to an upload — `AufgabeAnsicht` —, so the
client treats both ways alike.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from app.core.errors import ErrorCode, HostError
from app.core.ids import IdFactory
from app.oracle.aufgabe.contracts import AufgabeAnsicht, TeilaufgabeAnsicht
from app.oracle.aufgabe.service import AUFGABE_PREFIX, TEILAUFGABE_PREFIX
from app.oracle.limits import MAX_MEDIUM_MARKDOWN, MAX_SHORT_TEXT
from app.storage.inhalte import Inhalte, MarkdownPart, MarkdownSheet
from app.storage.konfiguration import Konfiguration

#: The `config` row that bounds the body, in bytes (Grundsatz K).
MAX_BYTES_ROW: Final = "markdown.max_bytes"

#: The label of the one subexercise of a text without any heading line.
LABEL_WITHOUT_HEADING: Final = "1"

#: Most subexercises of one markdown sheet — **the number order 46 set** for a
#: curated sheet (`app/admin/curated.MAX_PARTS`). Not imported from there: the
#: client realm does not import the admin realm
#: (`tests/contract/test_kein_transkript_ueber_http.py`). That the two agree is
#: held by `tests/integration/test_markdown_sheet.py`.
MAX_SUBEXERCISES: Final = 50

#: A heading line: `##`, at least one blank or tab, the label. The label begins
#: with a character that is not a blank — a line of `##` and blanks alone is the
#: pattern below and never both.
_HEADING: Final = re.compile(r"^##[ \t]+(?P<label>\S.*?)[ \t]*$")

#: `##` with nothing after it but blanks — a heading without a label.
_BARE_HEADING: Final = re.compile(r"^##[ \t]*$")

#: No control characters in a label — the rule of the curated sheet and of
#: `instance.label`: a label ends in lists, and a control character there is a
#: control character in every one of them.
_NO_CONTROL: Final = re.compile(r"^[^\x00-\x1f\x7f]+$")

#: The byte order mark an editor may put in front of a UTF-8 file.
_BOM: Final = "﻿"


@dataclass(frozen=True)
class ParsedPart:
    """One subexercise as the text gives it — no id yet."""

    label: str
    subexercise_md: str


@dataclass(frozen=True)
class Finding:
    """Why a text is not a sheet. `position` is the ordinal of a subexercise, or `None`."""

    code: str
    position: int | None = None

    def as_json(self) -> dict[str, Any]:
        return {"code": self.code, "position": self.position}


@dataclass(frozen=True)
class ParsedSheet:
    """What the format rules made of a text — parts **or** findings."""

    parts: tuple[ParsedPart, ...]
    findings: tuple[Finding, ...]


def _normalized(text: str) -> str:
    """One line end, no byte order mark — see the module docstring."""
    if text.startswith(_BOM):
        text = text[len(_BOM) :]
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _without_surrounding_blank_lines(lines: list[str]) -> str:
    """The text of a subexercise: blank lines at both ends dropped, the rest kept."""
    start, end = 0, len(lines)
    while start < end and not lines[start].strip():
        start += 1
    while end > start and not lines[end - 1].strip():
        end -= 1
    return "\n".join(lines[start:end])


def parse_markdown_sheet(text: str) -> ParsedSheet:
    """**The format rules, and nothing else** — no database, no limit from a row.

    Returns the parts when the text is a sheet and the findings when it is not;
    never both. The checks against the reading side's numbers are part of it,
    because a text that passes here is written as it is.
    """
    lines = _normalized(text).split("\n")
    headings = [
        (index, match.group("label"))
        for index, line in enumerate(lines)
        if (match := _HEADING.match(line)) is not None
    ]
    bare = [index for index, line in enumerate(lines) if _BARE_HEADING.match(line)]
    findings: list[Finding] = []

    if not headings and not bare:
        body = _without_surrounding_blank_lines(lines)
        if not body:
            return ParsedSheet(parts=(), findings=(Finding("markdown_empty"),))
        candidate = (ParsedPart(label=LABEL_WITHOUT_HEADING, subexercise_md=body),)
        return _checked(candidate)

    starts = sorted([*(index for index, _ in headings), *bare])
    if any(line.strip() for line in lines[: starts[0]]):
        findings.append(Finding("text_before_first_subexercise"))

    labels = dict(headings)
    parts: list[ParsedPart] = []
    for position, start in enumerate(starts, start=1):
        end = starts[position] if position < len(starts) else len(lines)
        if start not in labels:
            findings.append(Finding("label_missing", position))
        parts.append(
            ParsedPart(
                label=labels.get(start, ""),
                subexercise_md=_without_surrounding_blank_lines(lines[start + 1 : end]),
            )
        )
    checked = _checked(tuple(parts))
    return ParsedSheet(
        parts=() if findings or checked.findings else checked.parts,
        findings=(*findings, *checked.findings),
    )


def _checked(parts: tuple[ParsedPart, ...]) -> ParsedSheet:
    """The reading side's numbers, per part — every finding, not the first."""
    findings: list[Finding] = []
    if len(parts) > MAX_SUBEXERCISES:
        findings.append(Finding("too_many_subexercises"))
    seen: set[str] = set()
    for position, part in enumerate(parts, start=1):
        if part.label and (len(part.label) > MAX_SHORT_TEXT or not _NO_CONTROL.match(part.label)):
            findings.append(Finding("label_out_of_range", position))
        if part.label and part.label in seen:
            findings.append(Finding("label_repeated", position))
        seen.add(part.label)
        if not part.subexercise_md.strip():
            findings.append(Finding("empty_subexercise", position))
        elif len(part.subexercise_md) > MAX_MEDIUM_MARKDOWN:
            findings.append(Finding("subexercise_too_long", position))
    return ParsedSheet(parts=() if findings else parts, findings=tuple(findings))


def _refused(reason: str, extra: Mapping[str, Any] | None = None) -> HostError:
    """A refusal in the host's envelope: a code, never the text that came in."""
    return HostError(
        ErrorCode.VALIDATION_FAILED, {"module": "oracle", "reason": reason, **(extra or {})}
    )


def decode_markdown(body: bytes, *, max_bytes: int) -> str:
    """The three refusals that come before the text is read — size, encoding, content.

    The size is judged on the **bytes**, before decoding: a body over the row is
    refused without being turned into a string first.
    """
    if len(body) > max_bytes:
        raise _refused("markdown_too_large", {"limit": max_bytes})
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        raise _refused("markdown_not_utf8") from None
    if not _normalized(text).strip():
        raise _refused("markdown_empty")
    return text


class MarkdownSheets:
    """Reads the body, checks it, writes the sheet — **one transaction or nothing**."""

    def __init__(self, *, inhalte: Inhalte, konfiguration: Konfiguration, ids: IdFactory) -> None:
        self._inhalte = inhalte
        self._konfiguration = konfiguration
        self._ids = ids

    def create(self, body: bytes, *, source_file: str, jetzt: datetime) -> AufgabeAnsicht:
        """The route's one call. Refuses with `validation_failed` before writing anything.

        The limit is read **per request** (Grundsatz K: no cache): a changed row
        applies at the next request.
        """
        text = decode_markdown(body, max_bytes=self._konfiguration.ganzzahl(MAX_BYTES_ROW))
        parsed = parse_markdown_sheet(text)
        if parsed.findings:
            raise _refused(
                "markdown_refused",
                {"findings": [finding.as_json() for finding in parsed.findings]},
            )
        sheet = MarkdownSheet(
            exercise_id=self._ids.new_id(AUFGABE_PREFIX),
            source_file=source_file,
            parts=tuple(
                MarkdownPart(
                    subexercise_id=self._ids.new_id(TEILAUFGABE_PREFIX),
                    label=part.label,
                    subexercise_md=part.subexercise_md,
                )
                for part in parsed.parts
            ),
        )
        aufgabe = self._inhalte.create_markdown_exercise(sheet, jetzt=jetzt)
        # Built from what was written, field by field — the same shape and the
        # same hand-written translation as `OracleModule.ansicht()`: a view that
        # took the rows over automatically would take every later column with it.
        return AufgabeAnsicht(
            exercise_id=aufgabe.id,
            source_file=aufgabe.source_file,
            created_at=aufgabe.created_at,
            subexercises=[
                TeilaufgabeAnsicht(
                    subexercise_id=part.subexercise_id,
                    ordinal=ordinal,
                    label=part.label,
                    subexercise_md=part.subexercise_md,
                    ambiguity=None,
                    symbol_classes=[],
                )
                for ordinal, part in enumerate(sheet.parts, start=1)
            ],
        )


__all__ = [
    "LABEL_WITHOUT_HEADING",
    "MAX_BYTES_ROW",
    "MAX_SUBEXERCISES",
    "Finding",
    "MarkdownSheets",
    "ParsedPart",
    "ParsedSheet",
    "decode_markdown",
    "parse_markdown_sheet",
]
