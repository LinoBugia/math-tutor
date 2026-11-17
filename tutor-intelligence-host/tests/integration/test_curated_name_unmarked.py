"""**No answer of the client realm tells a curated sheet apart** — order 54a.

> Kein Feld einer Client-Realm-Antwort verrät, ob ein Blatt kuratiert ist, auch
> nicht der Name.
>
> — order 54a, quoted, not translated

## The property, and why it is not a list of names

`tests/integration/test_admin_curated.py` already held that no **key** of a
client realm answer says "curated". The name did — as a value: the browser run of
order 55 showed `curated: Quadratic equations` in the exercise list. A check of
keys cannot see a value, and a check of one value ("does not begin with
`curated:`") sees only the mark somebody thought of.

So this file checks what order 54a states: a curated sheet shows **no difference
a sheet of another origin with the same title would not show as well.** Per
title and per other origin — uploaded (module A, one fake vision run) and from
Markdown — one fresh host lays down that sheet, and a second fresh host lays down
its **curated twin** through the console route: the same title, and per
subexercise exactly the label, the task and the symbol classes the client realm
shows for the first sheet. The twin is built from what the host answers, not from
what the test meant to send: module A adds symbol classes, Markdown has none, and
a comparison against a hand-made twin would compare the test with itself.

Then the **serialized** answers of `GET /api/exercise-list` and
`GET /api/exercises/{exerciseId}` are compared: status, every header but the
request id, and the body byte for byte. The only thing replaced before the
comparison is what the host assigns per sheet — the exercise id and the
subexercise ids — and even those keep their prefix, so a curated id of another
shape would still turn the comparison red.

The titles include one at the bound of the column the client realm reads: a
name longer than a curated title may be would say "not curated" all by itself.

## The counter-probes

`TestTheComparisonCanTurnRed` puts the mark back into the curated writer and
demands that the property fails — for every title. The same break was driven in
the real source for the report.
"""

from __future__ import annotations

import pathlib
import shutil
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.admin import curated
from app.admin.router import CURATED_CREATE_PATH
from app.core.ids import FixedClock, SequenceIdFactory
from app.oracle.limits import MAX_SHORT_TEXT
from app.oracle.router_client import (
    EXERCISE_LIST_PATH,
    EXERCISE_PATH,
    MARKDOWN_EXERCISE_PATH,
    UPLOAD_EXERCISE_PATH,
)
from app.storage.datenbank import verbinde
from app.storage.inhalte import CuratedSheet, Inhalte
from tests.admin_support import admin_door, built_admin_app, inner_door, key_headers
from tests.conftest import JETZT, make_png
from tests.oracle import builders

#: The titles the property is checked for — each one a sheet of every origin.
TITLES: tuple[str, ...] = (
    # The name of the browser run of order 55.
    "Quadratic equations",
    # Not ASCII, quotes, a comma — what a name loses first.
    "Kurs 11b — Blatt 5, 'Gleichungen'",
    # A title that itself begins like the old mark: every origin shows it alike,
    # because it is the caller's name, not the host's mark.
    "curated: Algebra",
    # At the bound of the column the client realm reads (`AufgabeAnsicht`).
    "t" * MAX_SHORT_TEXT,
    # The shortest.
    "x",
)

#: The subexercises every sheet of this file has: `(label, task)`. Two, so that
#: an ordinal or a count would show.
PARTS: tuple[tuple[str, str], ...] = (
    ("a", "Solve $x^2 = 4$."),
    ("b", "State both roots of $x^2 - 4 = 0$."),
)

#: The two origins a curated twin is compared against (`exercises.origin`).
OTHER_ORIGINS: tuple[str, ...] = ("upload", "markdown")


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(TITLES) == 5 and len(set(TITLES)) == 5
    assert max(len(title) for title in TITLES) == MAX_SHORT_TEXT == curated.MAX_TITLE
    assert any(title.startswith("curated: ") for title in TITLES)
    assert len(PARTS) == 2
    assert len(OTHER_ORIGINS) == 2 and OTHER_ORIGINS == ("upload", "markdown")


def module_a_output() -> dict[str, Any]:
    """What the fake vision run reads off the image: `PARTS`, no ambiguity, and
    the symbol classes module A recommends (it demands at least one).
    """
    return builders.aufgaben_output(
        [builders.modell_teilaufgabe(label=label, subexercise_md=task) for label, task in PARTS]
    )


def markdown_body() -> bytes:
    return "".join(f"## {label}\n{task}\n\n" for label, task in PARTS).encode("utf-8")


def curated_twin(title: str, view: dict[str, Any]) -> dict[str, Any]:
    """The console's body for a curated sheet that is **what the client realm
    showed** of another one: the same title, and per subexercise its label, task
    and symbol classes — plus a solution, which a curated sheet always has.
    """
    return {
        "title": title,
        "subexercises": [
            {
                "label": part["label"],
                "subexerciseMd": part["subexerciseMd"],
                "solutionMd": f"The solution of {part['label']}.",
                "symbolClasses": part["symbolClasses"],
            }
            for part in view["subexercises"]
        ],
    }


async def lay_down(
    app: Any, origin: str, title: str, twin_of: dict[str, Any] | None = None
) -> tuple[str, list[str]]:
    """One sheet of `origin` named `title`, through the route a caller uses —
    for `curated`, the twin of the view `twin_of`.

    Returns the ids the host assigned: `(exerciseId, [subexerciseId, …])`.
    """
    if origin == "curated":
        assert twin_of is not None
        async with admin_door(app) as client:
            answer = await client.post(
                CURATED_CREATE_PATH, headers=key_headers(), json=curated_twin(title, twin_of)
            )
        assert answer.status_code == 200, answer.text[:300]
    else:
        async with inner_door(app) as client:
            if origin == "upload":
                answer = await client.post(
                    UPLOAD_EXERCISE_PATH,
                    params={"filename": title},
                    content=make_png(16, 8),
                    headers={"content-type": "image/png"},
                )
            else:
                answer = await client.post(
                    MARKDOWN_EXERCISE_PATH,
                    params={"filename": title},
                    content=markdown_body(),
                    headers={"content-type": "text/markdown; charset=utf-8"},
                )
        assert answer.status_code == 201, answer.text[:300]
    body = answer.json()
    return body["exerciseId"], [part["subexerciseId"] for part in body["subexercises"]]


def serialized(answer: httpx.Response, ids: dict[str, str]) -> tuple[Any, ...]:
    """What a browser receives — status, headers, body bytes — with the ids this
    host assigned to the sheet replaced by their **role**. The prefix stays.
    """
    body = answer.text
    for assigned, role in ids.items():
        body = body.replace(assigned, role)
    headers = tuple(
        sorted(
            (name.lower(), value)
            for name, value in answer.headers.items()
            if name.lower() != "x-request-id"
        )
    )
    return answer.status_code, headers, body


def roles(exercise_id: str, subexercise_ids: list[str]) -> dict[str, str]:
    assigned = {exercise_id: exercise_id.split("_")[0] + "_<exercise>"}
    for ordinal, subexercise_id in enumerate(subexercise_ids, start=1):
        assigned[subexercise_id] = subexercise_id.split("_")[0] + f"_<subexercise-{ordinal}>"
    assert len(assigned) == 1 + len(PARTS), "the host assigned an id twice"
    return assigned


@pytest.fixture
def fresh_database(
    _eingerichtete_vorlage: pathlib.Path, tmp_path: pathlib.Path
) -> Callable[[str], pathlib.Path]:
    """A database of its own per host — copied from the suite's template, with
    its permission bits (`tests/conftest.py`, `eingerichteter_pfad`).
    """

    made: list[pathlib.Path] = []

    def copy(name: str) -> pathlib.Path:
        # Numbered: one test starts several hosts of the same kind.
        target = tmp_path / f"{len(made) + 1:02d}-{name}" / "tih.sqlite3"
        target.parent.mkdir()
        made.append(target)
        shutil.copy(_eingerichtete_vorlage, target)
        return target

    return copy


async def client_realm_answers(
    fresh_database: Callable[[str], pathlib.Path],
    origin: str,
    title: str,
    twin_of: dict[str, Any] | None = None,
) -> tuple[dict[str, tuple[Any, ...]], dict[str, Any]]:
    """A fresh host with exactly one sheet of `origin` more than its fixture —
    what the client realm answers about it, serialized, and the view as JSON.

    The client answers a server error with a `500`, as a browser sees it, instead
    of raising it into the test: a curated name the client realm cannot read is
    a difference too, and it must reach the comparison.
    """
    async with built_admin_app(
        fresh_database(f"{origin}-host-{'twin' if twin_of else 'first'}"),
        FixedClock(JETZT),
        SequenceIdFactory(),
        solve_with=None,
        provider=builders.RoutedProvider(aufgabe=module_a_output()),
    ) as app:
        exercise_id, subexercise_ids = await lay_down(app, origin, title, twin_of)
        stored = Inhalte(app.state.datenbank).aufgabe(exercise_id)
        # The comparison is about curation only if the sheet is of that origin.
        # What its name is, the answers say — nothing else is asked here.
        assert stored is not None and stored.origin == origin, "the sheet is not of that origin"
        ids = roles(exercise_id, subexercise_ids)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://inner.test",
        ) as client:
            listed = await client.get(EXERCISE_LIST_PATH)
            viewed = await client.get(EXERCISE_PATH.format(exerciseId=exercise_id))
    view = viewed.json() if viewed.status_code == 200 else {}
    return {"list": serialized(listed, ids), "view": serialized(viewed, ids)}, view


async def assert_curated_shows_nothing_the_others_would_not(
    fresh_database: Callable[[str], pathlib.Path], title: str
) -> None:
    for other in OTHER_ORIGINS:
        first, view = await client_realm_answers(fresh_database, other, title)
        # Not an empty comparison: the other sheet answers, stands in the list,
        # has its subexercises, and module A's classes reached its view (a
        # Markdown sheet has none, by order 54 §1).
        assert first["list"][0] == first["view"][0] == 200, f"the {other} sheet does not answer"
        assert "_<exercise>" in first["list"][2], f"the {other} sheet is not in the list"
        assert [part["label"] for part in view["subexercises"]] == [label for label, _ in PARTS]
        assert all(
            bool(part["symbolClasses"]) == (other == "upload") for part in view["subexercises"]
        )
        twin, _ = await client_realm_answers(fresh_database, "curated", title, twin_of=view)
        for route in ("list", "view"):
            assert twin[route] == first[route], (
                f"{route}: a curated sheet answers differently from a sheet from "
                f"{other} with the same title and the same subexercises"
            )


class TestNoAnswerTellsACuratedSheetApart:
    @pytest.mark.parametrize("title", TITLES, ids=lambda title: title[:24])
    async def test_list_and_view_are_the_same_bytes_as_for_an_uploaded_or_markdown_twin(
        self, fresh_database: Callable[[str], pathlib.Path], title: str
    ) -> None:
        await assert_curated_shows_nothing_the_others_would_not(fresh_database, title)


class TestTheComparisonCanTurnRed:
    @pytest.mark.parametrize("title", TITLES, ids=lambda title: title[:24])
    async def test_counter_probe_the_mark_back_in_the_curated_writer_is_red(
        self,
        fresh_database: Callable[[str], pathlib.Path],
        title: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The writer of before order 54a: `curated: <title>`. Where the title is
        at the bound, the marked name no longer fits the column the client realm
        reads, and list and view answer `500` — a difference just the same.
        """
        original = curated._with_ids

        def marked(title: str, parts: Any, ids: Any) -> CuratedSheet:
            sheet = original(title, parts, ids)
            return CuratedSheet(
                exercise_id=sheet.exercise_id,
                source_file="curated: " + sheet.source_file,
                parts=sheet.parts,
            )

        monkeypatch.setattr(curated, "_with_ids", marked)

        with pytest.raises(AssertionError, match="a curated sheet answers differently"):
            await assert_curated_shows_nothing_the_others_would_not(fresh_database, title)


class TestTheCoursePackageKeepsTheTitle:
    def test_a_title_that_begins_like_the_old_mark_survives_the_round_trip(
        self, eingerichteter_pfad: pathlib.Path, fresh_database: Callable[[str], pathlib.Path]
    ) -> None:
        """Order 54a §3: the course package stays exact in the round trip. The
        export used to strip the prefix off the name to get the title; kept, it
        would strip it off a title that begins with it, too.
        """
        title = "curated: Algebra"
        with verbinde(eingerichteter_pfad, anlegen=False) as first:
            curated.create_sheet(
                first,
                SequenceIdFactory(),
                title=title,
                parts=[
                    {
                        "label": label,
                        "subexercise_md": task,
                        "solution_md": f"The solution of {label}.",
                        "symbol_classes": (),
                        "symbol_classes_locked": False,
                    }
                    for label, task in PARTS
                ],
                jetzt=JETZT,
            )
            exported = curated.export_package(first, "kurs")
            sheet_file = pathlib.Path(exported["directory"]) / "01-curated-algebra" / "sheet.json"
            assert '"title": "curated: Algebra"' in sheet_file.read_text(encoding="utf-8")

            second_path = fresh_database("second")
            with verbinde(second_path, anlegen=False) as second:
                shutil.copytree(exported["directory"], curated.package_root(second) / "kurs")
                curated.import_package(second, SequenceIdFactory(), name="kurs", jetzt=JETZT)
                names = [sheet.source_file for sheet in Inhalte(second).curated_exercises()]

        assert names == [title]
