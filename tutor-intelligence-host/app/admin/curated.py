"""**Curated content** — sheets no model produced (order 46).

> Eine kuratierte Fassung ist an jeder Stelle als kuratiert erkennbar, und keine
> Modellfassung überschreibt sie unbemerkt.
>
> — order 46 §1, quoted

## What stands here

| Function | Kind | Tables |
|---|---|---|
| `create_sheet()` | *sets* | `exercises`, `subexercises`, `solutions` — one transaction |
| `roll_back()` | *sets* | `solutions`, `subexercises` (the version counter) |
| `set_latch()` | *sets* | `subexercises` |
| `import_package()` | *sets* | `exercises`, `subexercises`, `solutions` — one transaction |
| `export_package()` | reads the database, writes **files** | none |
| `versions()` | reads | none |

**Nothing here deletes** (order 46 §11). Taking a model revision back is a new
version; there is no route that removes a sheet, a subexercise or a version.
Deleting would reach, through cascades, tables an entry of the exception set
does not name — and would need a third kind of entry. There are two.

## Checked before anything is written

Everything a caller hands in is judged **first**, against the numbers of the
side that *reads*: the client realm answers `GET /api/exercises/{exerciseId}`
through a model with bounds (`TeilaufgabeAnsicht`), and a sheet beyond them would
be written fine and answer `500` for ever after — the failure of order 29a, B-5.
So the bounds are imported from there, not repeated.

## The course package is files, not a database export (order 46 §8)

Several courses are several **instances** — a process and a database each. What
moves between instances therefore lives in files: they can be versioned, handed
on, written by someone else. A package carries **no id and no time stamp**; the
host assigns both on import. That is what makes the round trip exact: export →
import into an empty database → export is identical, character for character.

Packages live next to the database file (`course-packages/<name>/`), outside
the source tree like the database itself, and are addressed by a **name**, never
by a path: no string a caller sends is ever joined into a file system path
unchecked.
"""

from __future__ import annotations

import json
import pathlib
import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any, Final

from app.admin.setting import SettingRefusedError
from app.core.ids import IdFactory
from app.oracle.aufgabe.contracts import MAX_SYMBOLKLASSEN
from app.oracle.limits import MAX_MEDIUM_MARKDOWN, MAX_SHORT_TEXT
from app.storage.datenbank import Datenbank
from app.storage.inhalte import (
    AGENT,
    CURATED,
    MAX_SOLUTION_MD,
    CuratedContentError,
    CuratedPart,
    CuratedSheet,
    Inhalte,
    InhaltNichtGefundenError,
    refused_by_latch,
)
from app.storage.symbolstammdaten import Symbolstammdaten
from app.storage.transkript import Transkripte

#: The id prefixes of the three tables — the ones modules A and B use, so a
#: curated id cannot be told from a model-made one by its shape. It is told by
#: the column.
EXERCISE_PREFIX: Final = "ex"
SUBEXERCISE_PREFIX: Final = "sub"
SOLUTION_PREFIX: Final = "sol"

#: What `exercises.source_file` says for a curated sheet: **the title the operator
#: gave, and nothing else** (order 54a).
#:
#: Until order 54a the value was `curated: <title>`. The column is `NOT NULL`
#: and means the uploaded file; a curated sheet has none, and the prefix was
#: meant to say so honestly. But `source_file` is the one name the client realm
#: hands to the browser (`GET /api/exercise-list`, `GET /api/exercises/{id}`),
#: and a curated sheet always has a solution — the prefix told the browser
#: exactly what order 37 §2.1 keeps from it. Since order 54 the origin stands in
#: `exercises.origin`, which only the console reads. Migration step 9 took the
#: prefix off the rows written before.
#:
#: A title is therefore bounded by the column the client realm reads
#: (`AufgabeAnsicht.source_file`), with no room reserved for a prefix: a name
#: longer than a curated title may be would itself say "not curated".
MAX_TITLE: Final = MAX_SHORT_TEXT
MAX_PARTS: Final = 50
MAX_SHEETS_PER_PACKAGE: Final = 200

#: No control characters in a title or a label: both end in lists and log-free
#: status lines, and a line break there is a line break in every one of them.
_NO_CONTROL = re.compile(r"^[^\x00-\x1f\x7f]+$")

#: A package name: a slug. It becomes a directory name.
PACKAGE_NAME = re.compile(r"^[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?$")

PACKAGE_DIRECTORY: Final = "course-packages"
PACKAGE_FORMAT: Final = "tih-course-package@1"
PACKAGE_INDEX: Final = "course-package.json"
SHEET_FILE: Final = "sheet.json"

#: What the console says where a run would stand (order 46 §3) — the **code**;
#: the German sentence "handgepflegt, kein Lauf" is the page's.
HAND_MAINTAINED: Final = "hand_maintained_no_run"

#: What the console says where a run would stand for a version the oracle
#: sub-agent saved (order W1-02) — the **code**; the sentence is the page's. That
#: run happened on the agent platform, not in this host: there is no `runs` row,
#: and without this code the page would call the version a row from before
#: order 46 whose run was never recorded.
SAVED_BY_AGENT: Final = "saved_by_agent_no_run"


def _refuse(reason: str, *findings: str, missing: bool = False) -> SettingRefusedError:
    return SettingRefusedError(reason, tuple(findings), missing=missing)


# --- Judging what was handed in ------------------------------------------------------------


def _checked_title(title: str) -> str:
    title = title.strip()
    if not title or len(title) > MAX_TITLE or not _NO_CONTROL.match(title):
        raise _refuse(
            "title_out_of_range",
            f"A title has 1 to {MAX_TITLE} characters and no control characters.",
        )
    return title


def _checked_parts(
    parts: Sequence[Mapping[str, Any]], known_classes: frozenset[str], *, where: str
) -> list[dict[str, Any]]:
    """Every part judged against the bounds of the side that reads. Names the
    **place** of a finding (`where`, the number of the part), never its content.
    """
    if not 1 <= len(parts) <= MAX_PARTS:
        raise _refuse(
            "subexercise_count_out_of_range", f"{where}: a sheet has 1 to {MAX_PARTS} subexercises."
        )
    findings: list[str] = []
    checked: list[dict[str, Any]] = []
    labels: set[str] = set()
    for number, part in enumerate(parts, start=1):
        at = f"{where}, subexercise {number}"
        label = str(part["label"]).strip()
        task = str(part["subexercise_md"])
        solution = str(part["solution_md"])
        classes = [str(name) for name in part["symbol_classes"]]
        if not label or len(label) > MAX_SHORT_TEXT or not _NO_CONTROL.match(label):
            findings.append(f"{at}: the label has 1 to {MAX_SHORT_TEXT} characters.")
        if label in labels:
            findings.append(f"{at}: the label stands twice on this sheet.")
        labels.add(label)
        if not task.strip() or len(task) > MAX_MEDIUM_MARKDOWN:
            findings.append(f"{at}: the task has 1 to {MAX_MEDIUM_MARKDOWN} characters.")
        if not solution.strip() or len(solution) > MAX_SOLUTION_MD:
            findings.append(f"{at}: the solution has 1 to {MAX_SOLUTION_MD} characters.")
        if len(classes) > MAX_SYMBOLKLASSEN or len(set(classes)) != len(classes):
            findings.append(f"{at}: at most {MAX_SYMBOLKLASSEN} symbol classes, each named once.")
        unknown = [
            position for position, name in enumerate(classes, start=1) if name not in known_classes
        ]
        if unknown:
            # The **position**, never the name: an unknown class id is whatever
            # the caller typed, and an answer of this host never carries that
            # back (`app/core/errors.py`).
            findings.append(
                f"{at}: this host does not know the symbol class(es) at position {unknown}."
            )
        checked.append(
            {
                "label": label,
                "subexercise_md": task,
                "solution_md": solution,
                "symbol_classes": tuple(classes),
                "symbol_classes_locked": bool(part["symbol_classes_locked"]),
            }
        )
    if findings:
        raise _refuse("sheet_refused", *findings)
    return checked


def _known_classes(datenbank: Datenbank) -> frozenset[str]:
    """The classes a typed sheet may name: topics, notation groups, stages.

    Not a superclass (order 49): no symbol carries one, so a palette built from
    one would be empty, and nobody would see why. The same set a class list of
    module A or of the class migration can hold.
    """
    return Symbolstammdaten(datenbank).namable_class_ids()


def _with_ids(title: str, parts: Sequence[Mapping[str, Any]], ids: IdFactory) -> CuratedSheet:
    return CuratedSheet(
        exercise_id=ids.new_id(EXERCISE_PREFIX),
        source_file=title,
        parts=tuple(
            CuratedPart(
                subexercise_id=ids.new_id(SUBEXERCISE_PREFIX),
                solution_id=ids.new_id(SOLUTION_PREFIX),
                **part,
            )
            for part in parts
        ),
    )


def _write(datenbank: Datenbank, sheets: Sequence[CuratedSheet], jetzt: datetime) -> None:
    try:
        Inhalte(datenbank).create_curated_exercises(sheets, jetzt=jetzt)
    except CuratedContentError as fehler:
        raise _refuse(fehler.reason, str(fehler)) from fehler


def _sheet_answer(sheet: CuratedSheet) -> dict[str, Any]:
    return {
        "exerciseId": sheet.exercise_id,
        "sourceFile": sheet.source_file,
        "curated": True,
        "subexercises": [
            {
                "subexerciseId": part.subexercise_id,
                "label": part.label,
                "solutionId": part.solution_id,
                "version": 1,
                "origin": CURATED,
                "symbolClassesLocked": part.symbol_classes_locked,
            }
            for part in sheet.parts
        ],
    }


# --- Setting -------------------------------------------------------------------------------


def create_sheet(
    datenbank: Datenbank,
    ids: IdFactory,
    *,
    title: str,
    parts: Sequence[Mapping[str, Any]],
    jetzt: datetime,
) -> dict[str, Any]:
    """One curated sheet: judged, then written in one transaction — or nothing.

    The answer carries the ids the host assigned and **no solution text**: the
    caller typed it a moment ago, and an answer that repeats it is one more place
    a solution stands.
    """
    checked = _checked_parts(parts, _known_classes(datenbank), where="sheet")
    sheet = _with_ids(_checked_title(title), checked, ids)
    _write(datenbank, [sheet], jetzt)
    return {**_sheet_answer(sheet), "runs": HAND_MAINTAINED, "takesEffect": "per_request"}


def roll_back(
    datenbank: Datenbank, ids: IdFactory, *, subexercise_id: str, version: int, jetzt: datetime
) -> dict[str, Any]:
    """Back to a curated version — as a **new** version. Nothing is deleted."""
    try:
        written = Inhalte(datenbank).roll_back_to_curated(
            teilaufgabe_id=subexercise_id,
            version=version,
            loesung_id=ids.new_id(SOLUTION_PREFIX),
            jetzt=jetzt,
        )
    except InhaltNichtGefundenError as fehler:
        raise _refuse("no_such_version", missing=True) from fehler
    except CuratedContentError as fehler:
        raise _refuse(fehler.reason, str(fehler)) from fehler
    return {
        "subexerciseId": subexercise_id,
        "rolledBackTo": version,
        "version": written.version,
        "solutionId": written.id,
        "origin": written.origin,
        "deleted": 0,
        "takesEffect": "per_request",
    }


def set_latch(datenbank: Datenbank, *, subexercise_id: str, locked: bool) -> dict[str, Any]:
    try:
        teilaufgabe = Inhalte(datenbank).set_symbol_latch(subexercise_id, locked=locked)
    except InhaltNichtGefundenError as fehler:
        raise _refuse("no_subexercise", missing=True) from fehler
    return {
        "subexerciseId": teilaufgabe.id,
        "symbolClassesLocked": teilaufgabe.symbol_classes_locked,
        "symbolClasses": list(teilaufgabe.symbol_classes),
        "takesEffect": "per_request",
    }


# --- Seeing --------------------------------------------------------------------------------


def version_facts(datenbank: Datenbank, subexercise_id: str) -> list[dict[str, Any]]:
    """Per version: origin, time — and **the run that caused it**, or that there is none.

    A curated version has no run, and the answer says so with a code
    (`HAND_MAINTAINED`) instead of leaving the place empty: an empty cost column
    would make a typed solution look like a model run that cost nothing
    (order 46 §3). A model version names its run and, through it, the request
    (`runs.request_id`, order 38). A model version **without** a known run is a
    row older than order 46 — nobody wrote that anchor before — and says that.

    Since order W1-02 a fourth case: a version the oracle sub-agent saved
    (`origin = agent`). Its run took place on the agent platform; it says so with
    its own code (`SAVED_BY_AGENT`) instead of passing for an old row.
    """
    runs = {
        run.solution_id: run
        for run in Transkripte(datenbank).fuer_teilaufgabe(subexercise_id)
        if run.solution_id is not None
    }
    facts: list[dict[str, Any]] = []
    for version in Inhalte(datenbank).loesungen(subexercise_id):
        run = runs.get(version.id)
        curated = version.origin == CURATED
        facts.append(
            {
                "version": version.version,
                "solutionId": version.id,
                "origin": version.origin,
                "curated": curated,
                "createdAt": version.created_at,
                "run": HAND_MAINTAINED
                if curated
                else SAVED_BY_AGENT
                if version.origin == AGENT
                else ("run_not_recorded" if run is None else "run"),
                "runId": None if run is None else run.id,
                "requestId": None if run is None else run.request_id,
            }
        )
    return facts


def versions(datenbank: Datenbank, subexercise_id: str) -> dict[str, Any] | None:
    """The version chain of one subexercise **with its texts** — the curated view.

    Solution text, in the admin realm and only there: the operator has to see
    what he typed and what a model made of it, side by side, to decide whether
    to roll back. The same standing as a transcript (`views.transcript`).
    """
    inhalte = Inhalte(datenbank)
    teilaufgabe = inhalte.teilaufgabe(subexercise_id)
    if teilaufgabe is None:
        return None
    aufgabe = inhalte.aufgabe(teilaufgabe.exercise_id)
    texts = {version.version: version.solution_md for version in inhalte.loesungen(subexercise_id)}
    facts = version_facts(datenbank, subexercise_id)
    in_effect = facts[-1] if facts else None
    return {
        "subexerciseId": teilaufgabe.id,
        "exerciseId": teilaufgabe.exercise_id,
        "sheetCurated": bool(aufgabe is not None and aufgabe.curated),
        "label": teilaufgabe.label,
        "subexerciseMd": teilaufgabe.subexercise_md,
        "symbolClasses": list(teilaufgabe.symbol_classes),
        "symbolClassesLocked": teilaufgabe.symbol_classes_locked,
        "refusedByLatch": latch_refusals(datenbank, subexercise_id),
        "inEffect": None if in_effect is None else in_effect["version"],
        "inEffectIsCurated": bool(in_effect is not None and in_effect["curated"]),
        "versions": [{**fact, "solutionMd": texts[fact["version"]]} for fact in facts],
    }


def latch_refusals(datenbank: Datenbank, subexercise_id: str) -> list[dict[str, Any]]:
    """What the latch turned away, per run — **the record, queried** (order 46 §6)."""
    return [
        {
            "runId": run.id,
            "module": run.module,
            "createdAt": run.created_at,
            "requestId": run.request_id,
            "refused": list(refused),
        }
        for run in Transkripte(datenbank).fuer_teilaufgabe(subexercise_id)
        if (refused := refused_by_latch(run.notes))
    ]


# --- The course package --------------------------------------------------------------------


def package_root(datenbank: Datenbank) -> pathlib.Path:
    """Next to the database file — outside the source tree because the database is."""
    return datenbank.pfad.parent / PACKAGE_DIRECTORY


def _package_directory(datenbank: Datenbank, name: str) -> pathlib.Path:
    if not PACKAGE_NAME.match(name):
        raise _refuse(
            "package_name_refused",
            "A package name is a slug: lower-case letters, digits and hyphens, at most 40.",
        )
    return package_root(datenbank) / name


def _slug(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].strip("-")
    return slug or "sheet"


def _dump(payload: object) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def _write_text(path: pathlib.Path, text: str) -> None:
    # `newline=""`: what is written is what was stored, a CRLF included. A text
    # mode that translated line ends would break the round trip silently.
    with path.open("x", encoding="utf-8", newline="") as handle:
        handle.write(text)


def _read_text(path: pathlib.Path, limit: int) -> str:
    # One character is at most four bytes; a file beyond that cannot fit.
    if path.stat().st_size > limit * 4:
        raise _refuse("package_file_too_large", f"{path.name} is larger than its field allows.")
    with path.open("r", encoding="utf-8", newline="") as handle:
        return handle.read()


def list_packages(datenbank: Datenbank) -> dict[str, Any]:
    root = package_root(datenbank)
    found = (
        sorted(
            entry.name
            for entry in root.iterdir()
            if entry.is_dir()
            and PACKAGE_NAME.match(entry.name)
            and (entry / PACKAGE_INDEX).is_file()
        )
        if root.is_dir()
        else []
    )
    return {"directory": str(root), "packages": found}


def export_package(datenbank: Datenbank, name: str) -> dict[str, Any]:
    """Writes every curated sheet of this instance as files. **Reads the database,
    changes nothing in it.**

    Per subexercise the youngest version **a person wrote**: a model revision on
    top of it belongs to this instance and its runs, not to the course.

    An existing package of that name is refused, not overwritten: overwriting
    would have to remove files the new export no longer has, and this order
    removes nothing.
    """
    directory = _package_directory(datenbank, name)
    if directory.exists():
        raise _refuse("package_exists", "A package of that name exists. Choose another name.")
    inhalte = Inhalte(datenbank)
    sheets = inhalte.curated_exercises()
    if not sheets:
        raise _refuse("nothing_to_export", "This instance has no curated sheet.")

    directory.mkdir(parents=True, mode=0o700)
    names: list[str] = []
    files = 0
    for index, sheet in enumerate(sheets, start=1):
        # The name is the title, unchanged (order 54a). Nothing is stripped: a
        # title that itself begins with "curated: " must come back as typed, or
        # the round trip loses it.
        title = sheet.source_file
        sheet_name = f"{index:02d}-{_slug(title)}"
        sheet_directory = directory / sheet_name
        sheet_directory.mkdir(mode=0o700)
        entries: list[dict[str, Any]] = []
        for teilaufgabe in inhalte.teilaufgaben(sheet.id):
            version = inhalte.latest_curated_version(teilaufgabe.id)
            if version is None:  # pragma: no cover - a curated sheet is created with one
                continue
            task_file = f"{teilaufgabe.ordinal:02d}.task.md"
            solution_file = f"{teilaufgabe.ordinal:02d}.solution.md"
            _write_text(sheet_directory / task_file, teilaufgabe.subexercise_md)
            _write_text(sheet_directory / solution_file, version.solution_md)
            files += 2
            entries.append(
                {
                    "label": teilaufgabe.label,
                    "task": task_file,
                    "solution": solution_file,
                    "symbolClasses": list(teilaufgabe.symbol_classes),
                    "symbolClassesLocked": teilaufgabe.symbol_classes_locked,
                }
            )
        _write_text(sheet_directory / SHEET_FILE, _dump({"title": title, "subexercises": entries}))
        files += 1
        names.append(sheet_name)
    _write_text(directory / PACKAGE_INDEX, _dump({"format": PACKAGE_FORMAT, "sheets": names}))
    return {"name": name, "directory": str(directory), "sheets": len(names), "files": files + 1}


def _plain_name(value: object, *, at: str) -> str:
    """A file name inside a sheet directory — a name, never a path."""
    name = str(value)
    if not name or name != pathlib.PurePosixPath(name).name or name in {".", ".."} or "\\" in name:
        raise _refuse("package_refused", f"{at}: a file is named by its name, not by a path.")
    return name


def read_package(datenbank: Datenbank, name: str) -> list[tuple[str, list[dict[str, Any]]]]:
    """The sheets of a package as `(title, parts)` — read and **shaped**, not yet judged."""
    directory = _package_directory(datenbank, name)
    index_file = directory / PACKAGE_INDEX
    if not index_file.is_file():
        raise _refuse("no_such_package", missing=True)
    try:
        index = json.loads(_read_text(index_file, 100_000))
        if index.get("format") != PACKAGE_FORMAT:
            raise _refuse("package_refused", f"The package is not of format {PACKAGE_FORMAT}.")
        sheet_names = list(index["sheets"])
        if not 1 <= len(sheet_names) <= MAX_SHEETS_PER_PACKAGE:
            raise _refuse("package_refused", "The package names no sheet, or too many.")
        sheets: list[tuple[str, list[dict[str, Any]]]] = []
        for sheet_name in sheet_names:
            sheet_directory = directory / _plain_name(sheet_name, at="the index")
            described = json.loads(_read_text(sheet_directory / SHEET_FILE, 1_000_000))
            parts = [
                {
                    "label": entry["label"],
                    "subexercise_md": _read_text(
                        sheet_directory / _plain_name(entry["task"], at=sheet_name),
                        MAX_MEDIUM_MARKDOWN,
                    ),
                    "solution_md": _read_text(
                        sheet_directory / _plain_name(entry["solution"], at=sheet_name),
                        MAX_SOLUTION_MD,
                    ),
                    "symbol_classes": list(entry.get("symbolClasses", [])),
                    "symbol_classes_locked": bool(entry.get("symbolClassesLocked", False)),
                }
                for entry in described["subexercises"]
            ]
            sheets.append((str(described["title"]), parts))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as fehler:
        # The kind of the failure, never a path beyond the package or a content.
        raise _refuse(
            "package_refused", f"The package cannot be read: {type(fehler).__name__}."
        ) from fehler
    return sheets


def import_package(
    datenbank: Datenbank, ids: IdFactory, *, name: str, jetzt: datetime
) -> dict[str, Any]:
    """Every sheet of a package — **all of them in one transaction, or none**.

    Judged first, all sheets, so a finding in the last sheet is reported before
    the first is written; and written together, so a failure in the last insert
    leaves no half package behind.
    """
    known = _known_classes(datenbank)
    findings: list[str] = []
    judged: list[tuple[str, list[dict[str, Any]]]] = []
    for number, (title, parts) in enumerate(read_package(datenbank, name), start=1):
        try:
            judged.append(
                (_checked_title(title), _checked_parts(parts, known, where=f"sheet {number}"))
            )
        except SettingRefusedError as fehler:
            findings.extend(fehler.findings or (f"sheet {number}: {fehler.reason}",))
    if findings:
        raise _refuse("package_refused", *findings)
    sheets = [_with_ids(title, parts, ids) for title, parts in judged]
    _write(datenbank, sheets, jetzt)
    return {
        "name": name,
        "sheets": [_sheet_answer(sheet) for sheet in sheets],
        "runs": HAND_MAINTAINED,
        "takesEffect": "per_request",
    }


__all__ = [
    "CURATED",
    "HAND_MAINTAINED",
    "MAX_PARTS",
    "MAX_TITLE",
    "PACKAGE_DIRECTORY",
    "PACKAGE_FORMAT",
    "PACKAGE_INDEX",
    "SAVED_BY_AGENT",
    "create_sheet",
    "export_package",
    "import_package",
    "latch_refusals",
    "list_packages",
    "package_root",
    "read_package",
    "roll_back",
    "set_latch",
    "version_facts",
    "versions",
]
