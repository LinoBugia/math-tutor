"""**`POST /api/exercises/markdown`** — a sheet without a vision run (order 54 §1), driven.

What is held here:

1. **The format**, rule by rule, on the pure parser — the headings, the one
   subexercise of a text without any, the refusals with their positions.
2. **The route**: `201` with the view of an upload; the sheet in the list and in
   the view like any other; **no provider run and no `runs` row**; `symbolClasses`
   empty; the size limit a `config` row read per request.
3. **A refusal changes nothing** and never repeats the text that came in.
4. **One transaction** — no half sheet.
5. **The origin, honestly**: `markdown` in the table, shown by the console's
   catalog with a sentence where module A's costs stand — and **invisible to the
   client realm**.
"""

from __future__ import annotations

import pathlib
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from app.admin import curated as curated_module
from app.admin import views
from app.core.config import Settings
from app.core.ids import FixedClock, IdFactory, SequenceIdFactory
from app.main import create_app
from app.oracle.composition import install_oracle_module
from app.oracle.markdown_sheet import (
    LABEL_WITHOUT_HEADING,
    MAX_SUBEXERCISES,
    MarkdownSheets,
    parse_markdown_sheet,
)
from app.oracle.router_client import (
    EXERCISE_LIST_PATH,
    EXERCISE_PATH,
    MARKDOWN_DEFAULT_NAME,
    MARKDOWN_EXERCISE_PATH,
    UPLOAD_EXERCISE_PATH,
)
from app.storage.datenbank import Datenbank
from app.storage.inhalte import Inhalte, InhaltNichtGefundenError
from app.storage.konfiguration import Konfiguration
from tests.admin_support import database_fingerprint
from tests.conftest import konfiguriere, make_png, run_lifespan
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import make_module

#: A sheet with two subexercises, LaTeX, a blank line inside and blank lines around.
TWO_PARTS = (
    "## a)\n"
    "Solve $x^2 - 5x + 6 = 0$.\n"
    "\n"
    "Give both roots.\n"
    "\n"
    "## b)\n"
    "\n"
    "Compute $\\int_0^1 x\\,dx$.\n"
)

#: A marker that must never come back in an error body.
TYPED_MARKER = "TYPED-BY-THE-USER-54"


@pytest.fixture
def provider() -> RoutedProvider:
    return RoutedProvider()


@pytest.fixture
async def client(
    settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory, provider: RoutedProvider
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings, clock=clock, id_factory=id_factory)
    install_oracle_module(app, make_module(settings, provider, id_factory, app.state.datenbank))
    async with run_lifespan(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://host.test"
    ) as instance:
        instance.tutor_app = app  # type: ignore[attr-defined]
        yield instance


def datenbank_of(client: httpx.AsyncClient) -> Datenbank:
    datenbank: Datenbank = client.tutor_app.state.datenbank  # type: ignore[attr-defined]
    return datenbank


def count(datenbank: Datenbank, table: str) -> int:
    row = datenbank.eine_zeile(f"SELECT COUNT(*) AS n FROM {table}")  # noqa: S608 - a name of this file
    assert row is not None
    return int(row["n"])


def keys_of(value: Any) -> set[str]:
    """Every key of a JSON value, recursively — what a browser can see the names of."""
    if isinstance(value, dict):
        return set(value) | {key for inner in value.values() for key in keys_of(inner)}
    if isinstance(value, list):
        return {key for inner in value for key in keys_of(inner)}
    return set()


# --- 1. The format ---------------------------------------------------------------------------


class TestTheFormat:
    def test_every_heading_line_begins_a_subexercise(self) -> None:
        parsed = parse_markdown_sheet(TWO_PARTS)

        assert parsed.findings == ()
        assert [(part.label, part.subexercise_md) for part in parsed.parts] == [
            ("a)", "Solve $x^2 - 5x + 6 = 0$.\n\nGive both roots."),
            ("b)", "Compute $\\int_0^1 x\\,dx$."),
        ]

    def test_a_text_without_heading_is_one_subexercise_labelled_1(self) -> None:
        parsed = parse_markdown_sheet("\n\nSolve $x + 1 = 3$.\n\n")

        assert LABEL_WITHOUT_HEADING == "1"
        assert [(part.label, part.subexercise_md) for part in parsed.parts] == [
            ("1", "Solve $x + 1 = 3$.")
        ]

    def test_three_hashes_and_a_missing_blank_are_text_not_headings(self) -> None:
        parsed = parse_markdown_sheet("### a)\n##b)\nx")

        assert [(part.label, part.subexercise_md) for part in parsed.parts] == [
            ("1", "### a)\n##b)\nx")
        ]

    def test_line_ends_and_a_byte_order_mark_do_not_make_another_sheet(self) -> None:
        unix = parse_markdown_sheet("## a)\nx\n## b)\ny\n")
        windows = parse_markdown_sheet("﻿## a)\r\nx\r\n## b)\r\ny\r\n")
        old_mac = parse_markdown_sheet("## a)\rx\r## b)\ry\r")

        assert unix == windows == old_mac
        assert unix.findings == ()

    def test_inside_a_subexercise_every_byte_is_kept(self) -> None:
        text = "## 1\n    indented\n\ttabbed\n\n\nthree blank lines above? two.\n"
        (part,) = parse_markdown_sheet(text).parts

        assert part.subexercise_md == "    indented\n\ttabbed\n\n\nthree blank lines above? two."

    def test_text_before_the_first_heading_is_refused(self) -> None:
        parsed = parse_markdown_sheet("Sheet 3\n\n## a)\nx\n")

        assert parsed.parts == ()
        assert [finding.as_json() for finding in parsed.findings] == [
            {"code": "text_before_first_subexercise", "position": None}
        ]

    def test_an_empty_subexercise_is_refused_with_its_position(self) -> None:
        parsed = parse_markdown_sheet("## a)\nx\n## b)\n\n   \n## c)\ny")

        assert parsed.parts == ()
        assert [finding.as_json() for finding in parsed.findings] == [
            {"code": "empty_subexercise", "position": 2}
        ]

    def test_a_heading_without_a_label_is_refused(self) -> None:
        parsed = parse_markdown_sheet("## a)\nx\n##   \ny")

        assert [finding.as_json() for finding in parsed.findings] == [
            {"code": "label_missing", "position": 2}
        ]

    def test_a_label_twice_is_refused_at_its_second_place(self) -> None:
        parsed = parse_markdown_sheet("## a)\nx\n## b)\ny\n## a)\nz")

        assert [finding.as_json() for finding in parsed.findings] == [
            {"code": "label_repeated", "position": 3}
        ]

    def test_a_label_out_of_range_is_refused(self) -> None:
        too_long = "## " + "L" * 201 + "\nx"
        control = "## a\x07\nx"

        assert [f.code for f in parse_markdown_sheet(too_long).findings] == ["label_out_of_range"]
        assert [f.code for f in parse_markdown_sheet(control).findings] == ["label_out_of_range"]

    def test_the_reading_sides_numbers_hold_at_their_edge(self) -> None:
        """Exactly at the bounds of `TeilaufgabeAnsicht` it is a sheet; one over, it is not."""
        at_the_edge = parse_markdown_sheet("## " + "L" * 200 + "\n" + "t" * 4000)
        over = parse_markdown_sheet("## a\n" + "t" * 4001)

        assert at_the_edge.findings == ()
        assert [f.as_json() for f in over.findings] == [
            {"code": "subexercise_too_long", "position": 1}
        ]

    def test_more_than_fifty_subexercises_are_refused(self) -> None:
        fifty = "".join(f"## {n}\ntask {n}\n" for n in range(1, 51))
        fifty_one = fifty + "## 51\ntask 51\n"

        assert len(parse_markdown_sheet(fifty).parts) == 50
        assert [f.code for f in parse_markdown_sheet(fifty_one).findings] == [
            "too_many_subexercises"
        ]

    def test_every_finding_is_named_not_only_the_first(self) -> None:
        parsed = parse_markdown_sheet("intro\n## a)\n\n## a)\ny")

        assert [f.as_json() for f in parsed.findings] == [
            {"code": "text_before_first_subexercise", "position": None},
            {"code": "empty_subexercise", "position": 1},
            {"code": "label_repeated", "position": 2},
        ]

    def test_the_bound_is_the_one_of_the_curated_sheet(self) -> None:
        """One number for two ways in; not imported, because the client realm does
        not import the admin realm — so held here.
        """
        assert MAX_SUBEXERCISES == curated_module.MAX_PARTS == 50


# --- 2. The route ----------------------------------------------------------------------------


class TestTheRoute:
    async def test_a_sheet_lands_like_an_upload_and_costs_nothing(
        self, client: httpx.AsyncClient, provider: RoutedProvider
    ) -> None:
        datenbank = datenbank_of(client)
        runs_before = count(datenbank, "runs")

        answer = await client.post(
            MARKDOWN_EXERCISE_PATH,
            content=TWO_PARTS.encode("utf-8"),
            params={"filename": "sheet-3.md"},
            headers={"content-type": "text/markdown; charset=utf-8"},
        )

        assert answer.status_code == 201, answer.text
        view = answer.json()
        assert view["contract"] == "ai-math-tutor-exercise@v1"
        assert view["sourceFile"] == "sheet-3.md"
        assert [
            (part["ordinal"], part["label"], part["subexerciseMd"], part["symbolClasses"])
            for part in view["subexercises"]
        ] == [
            (1, "a)", "Solve $x^2 - 5x + 6 = 0$.\n\nGive both roots.", []),
            (2, "b)", "Compute $\\int_0^1 x\\,dx$.", []),
        ]
        assert all(part["ambiguity"] is None for part in view["subexercises"])
        # No vision run, no provider run, no `runs` row, no solution.
        assert provider.call_count == 0
        assert count(datenbank, "runs") == runs_before
        assert count(datenbank, "solutions") == 0

        # The same view on the way every sheet is read again, and in the list.
        again = await client.get(EXERCISE_PATH.format(exerciseId=view["exerciseId"]))
        assert again.status_code == 200
        assert again.json() == view
        listed = (await client.get(EXERCISE_LIST_PATH)).json()["exercises"]
        assert listed[0] == {
            "exerciseId": view["exerciseId"],
            "sourceFile": "sheet-3.md",
            "createdAt": view["createdAt"],
            "subexerciseCount": 2,
        }

    async def test_the_answer_has_the_form_of_an_upload(
        self, client: httpx.AsyncClient
    ) -> None:
        """"Antwort: dieselbe Form wie nach einem Upload" — the key set of both answers."""
        uploaded = await client.post(
            UPLOAD_EXERCISE_PATH, content=make_png(16, 8), headers={"content-type": "image/png"}
        )
        typed = await client.post(MARKDOWN_EXERCISE_PATH, content=b"## a)\nSolve $x = 1$.")

        assert uploaded.status_code == typed.status_code == 201
        assert keys_of(uploaded.json()) == keys_of(typed.json())

    async def test_a_text_without_a_filename_gets_a_name_that_is_no_file(
        self, client: httpx.AsyncClient
    ) -> None:
        answer = await client.post(MARKDOWN_EXERCISE_PATH, content=b"Solve $x = 1$.")

        assert answer.status_code == 201
        assert answer.json()["sourceFile"] == MARKDOWN_DEFAULT_NAME == "markdown input"
        assert [part["label"] for part in answer.json()["subexercises"]] == ["1"]

    async def test_the_origin_is_markdown_in_the_table_and_nowhere_in_the_client_realm(
        self, client: httpx.AsyncClient
    ) -> None:
        typed = (await client.post(MARKDOWN_EXERCISE_PATH, content=TWO_PARTS.encode())).json()
        uploaded = (
            await client.post(
                UPLOAD_EXERCISE_PATH,
                content=make_png(16, 8),
                headers={"content-type": "image/png"},
            )
        ).json()
        inhalte = Inhalte(datenbank_of(client))

        typed_row = inhalte.aufgabe(typed["exerciseId"])
        uploaded_row = inhalte.aufgabe(uploaded["exerciseId"])
        assert typed_row is not None and uploaded_row is not None
        assert (typed_row.origin, typed_row.curated) == ("markdown", False)
        assert (uploaded_row.origin, uploaded_row.curated) == ("upload", False)

        # The client realm: the same names for both sheets, and no origin.
        views_ = [
            (await client.get(EXERCISE_PATH.format(exerciseId=sheet["exerciseId"]))).json()
            for sheet in (typed, uploaded)
        ]
        listed = (await client.get(EXERCISE_LIST_PATH)).json()
        assert keys_of(views_[0]) == keys_of(views_[1])
        for seen in (*views_, listed):
            assert "origin" not in keys_of(seen)
            assert not {"markdown", "upload", "curated"} & {
                value for value in _all_values(seen) if isinstance(value, str)
            }

    async def test_the_size_limit_is_the_row_and_it_is_read_per_request(
        self, client: httpx.AsyncClient
    ) -> None:
        datenbank = datenbank_of(client)
        body = ("## a)\n" + "x" * 294).encode("utf-8")
        assert len(body) == 300
        konfiguriere(datenbank.pfad, markdown__max_bytes=300)

        at_the_limit = await client.post(MARKDOWN_EXERCISE_PATH, content=body)
        over = await client.post(MARKDOWN_EXERCISE_PATH, content=body + b"x")
        konfiguriere(datenbank.pfad, markdown__max_bytes=301)
        after_the_row_moved = await client.post(MARKDOWN_EXERCISE_PATH, content=body + b"x")

        assert at_the_limit.status_code == 201
        assert over.status_code == 422
        assert over.json()["error"]["details"] == {
            "module": "oracle",
            "reason": "markdown_too_large",
            "limit": 300,
        }
        assert after_the_row_moved.status_code == 201
        assert Konfiguration(datenbank).ganzzahl("markdown.max_bytes") == 301


# --- 3. A refusal changes nothing ------------------------------------------------------------

#: Bodies the route refuses, with the reason it gives. Bytes, because two of the
#: refusals are about bytes.
REFUSED_BODIES: dict[str, tuple[bytes, str]] = {
    "not utf-8": (b"## a)\n\xff\xfe" + TYPED_MARKER.encode(), "markdown_not_utf8"),
    "empty": (b"\n  \n\t\n", "markdown_empty"),
    "a byte order mark alone": ("﻿".encode(), "markdown_empty"),
    "text before the first heading": (
        f"{TYPED_MARKER}\n## a)\nx".encode(),
        "markdown_refused",
    ),
    "an empty subexercise": (f"## a)\n{TYPED_MARKER}\n## b)\n".encode(), "markdown_refused"),
    "a label twice": (f"## {TYPED_MARKER}\nx\n## {TYPED_MARKER}\ny".encode(), "markdown_refused"),
}


def test_the_refused_bodies_are_six() -> None:
    assert len(REFUSED_BODIES) == 6


def _all_values(value: Any) -> list[Any]:
    if isinstance(value, dict):
        return [inner for item in value.values() for inner in _all_values(item)]
    if isinstance(value, list):
        return [inner for item in value for inner in _all_values(item)]
    return [value]


class TestARefusalChangesNothing:
    @pytest.mark.parametrize("case", sorted(REFUSED_BODIES))
    async def test_refused_loudly_nothing_written_nothing_repeated(
        self, client: httpx.AsyncClient, case: str
    ) -> None:
        body, reason = REFUSED_BODIES[case]
        datenbank = datenbank_of(client)
        before, counts = database_fingerprint(datenbank)
        assert counts["config"] > 0

        answer = await client.post(MARKDOWN_EXERCISE_PATH, content=body)

        assert answer.status_code == 422
        assert answer.json()["error"]["code"] == "validation_failed"
        assert answer.json()["error"]["details"]["reason"] == reason
        assert database_fingerprint(datenbank)[0] == before, "a refused sheet left rows behind"
        assert TYPED_MARKER not in answer.text, "the error body repeats what was typed"

    async def test_the_findings_carry_codes_and_positions(self, client: httpx.AsyncClient) -> None:
        answer = await client.post(MARKDOWN_EXERCISE_PATH, content=b"## a)\nx\n## b)\n")

        assert answer.json()["error"]["details"] == {
            "module": "oracle",
            "reason": "markdown_refused",
            "findings": [{"code": "empty_subexercise", "position": 2}],
        }


# --- 4. One transaction ----------------------------------------------------------------------


class _CollidingIds:
    """An id factory whose second subexercise id is the first one again."""

    def __init__(self) -> None:
        self._inner = SequenceIdFactory()
        self._first_sub: str | None = None

    def new_id(self, prefix: str) -> str:
        made = self._inner.new_id(prefix)
        if prefix == "sub":
            if self._first_sub is None:
                self._first_sub = made
            else:
                return self._first_sub
        return made


def test_a_row_the_database_refuses_leaves_no_half_sheet(
    eingerichtete_datenbank: Datenbank,
) -> None:
    """The second subexercise cannot be written — so the exercise is not kept either."""
    before, _ = database_fingerprint(eingerichtete_datenbank)
    ids: IdFactory = _CollidingIds()  # type: ignore[assignment]
    sheets = MarkdownSheets(
        inhalte=Inhalte(eingerichtete_datenbank),
        konfiguration=Konfiguration(eingerichtete_datenbank),
        ids=ids,
    )

    with pytest.raises(InhaltNichtGefundenError, match="Nothing was kept"):
        sheets.create(
            b"## a)\nx\n## b)\ny",
            source_file="half.md",
            jetzt=datetime(2026, 9, 26, 12, 0, tzinfo=UTC),
        )

    assert database_fingerprint(eingerichtete_datenbank)[0] == before
    assert eingerichtete_datenbank.eine_zeile(
        "SELECT id FROM exercises WHERE source_file = 'half.md'"
    ) is None


# --- 5. The console's catalog --------------------------------------------------------------


class TestTheCatalogSaysWhereASheetCameFrom:
    async def test_markdown_upload_and_curated_each_named(
        self, client: httpx.AsyncClient, eingerichteter_pfad: pathlib.Path
    ) -> None:
        typed = (await client.post(MARKDOWN_EXERCISE_PATH, content=TWO_PARTS.encode())).json()
        uploaded = (
            await client.post(
                UPLOAD_EXERCISE_PATH,
                content=make_png(16, 8),
                headers={"content-type": "image/png"},
            )
        ).json()
        datenbank = datenbank_of(client)
        curated_module.create_sheet(
            datenbank,
            SequenceIdFactory(),
            title="Blatt 1",
            parts=[
                {
                    "label": "a",
                    "subexercise_md": "x",
                    "solution_md": "y",
                    "symbol_classes": [],
                    "symbol_classes_locked": False,
                }
            ],
            jetzt=datetime(2026, 9, 26, 12, 0, tzinfo=UTC),
        )

        catalog = views.catalog(datenbank, limit=50)
        sheets = {sheet["exerciseId"]: sheet for sheet in catalog["sheets"]}
        curated_sheets = [sheet for sheet in sheets.values() if sheet["curated"]]

        assert sheets[typed["exerciseId"]]["origin"] == "markdown"
        assert sheets[typed["exerciseId"]]["costNote"] == views.FROM_MARKDOWN
        assert sheets[uploaded["exerciseId"]]["origin"] == "upload"
        assert sheets[uploaded["exerciseId"]]["costNote"] is None  # module A ran: costs stand
        assert [sheet["origin"] for sheet in curated_sheets] == ["curated"]
        assert [sheet["costNote"] for sheet in curated_sheets] == ["hand_maintained_no_run"]
        # The subexercises of a markdown sheet are solved like any other: "no run yet".
        assert [sub["costNote"] for sub in sheets[typed["exerciseId"]]["subexercises"]] == [
            None,
            None,
        ]

    def test_the_page_says_it_in_words(self) -> None:
        from tests.baum import BAUM

        page = (BAUM / "app" / "admin" / "static" / "console.js").read_text(encoding="utf-8")

        assert f'const FROM_MARKDOWN = "{views.FROM_MARKDOWN}";' in page
        assert '"aus Markdown angelegt, kein Lauf"' in page
        assert 'markdown: "Markdown"' in page and 'upload: "hochgeladen"' in page
