"""**Curated content** — order 46, criteria 4 and 6 to 11.

> Eine kuratierte Fassung ist an jeder Stelle als kuratiert erkennbar, und keine
> Modellfassung überschreibt sie unbemerkt.
>
> — order 46 §1, quoted

| Criterion | Here |
|---|---|
| 4 — `curated` is recognizable everywhere | `TestCuratedIsRecognizable` |
| 6 — no half sheet | `TestNoHalfSheet` |
| 7 — the free hand-out, and the other direction | `TestTheFreeHandOut` |
| 8 — the latch works, and an old record of it stays visible | `TestTheLatch` |
| 9 — the switch `reconsult.revise_curated`, and rolling back | `TestTheReconsultSwitch` |
| 10 — the course package round trip | `TestTheCoursePackage` |
| 11 — Invariante S untouched | `TestTheClientRealmGainsNothing` |

Criteria 1, 2 and 5 (the rebuild) stand in `tests/storage/test_solutions_rebuild.py`;
criterion 12 (the exception set) in `tests/integration/test_admin_setting.py`,
where the four curated routes are driven with every row they may move.

Until modules B and C were removed, module B's solve and module C's revision
wrote the model versions here. The oracle agent's `POST /save-solution` writes
them now, under the same latch and the same switch; rows the two modules left
in a database are written here with the host's own writer, as they were then.

**The counter-probes stand here as tests.** Each breaks the way in the manner the
order names and demands that the check above it turns red; the same breaks were
driven in the real source for the report.
"""

from __future__ import annotations

import contextlib
import filecmp
import pathlib
import shutil
from collections.abc import AsyncIterator, Iterator
from typing import Any

import pytest

from app.admin import curated, views
from app.admin.router import (
    CATALOG_PATH,
    CONFIGURATION_SET_PATH,
    COURSE_PACKAGE_EXPORT_PATH,
    COURSE_PACKAGE_IMPORT_PATH,
    CURATED_CREATE_PATH,
    CURATED_ROLL_BACK_PATH,
    CURATED_SET_LATCH_PATH,
    CURATED_VERSIONS_PATH,
)
from app.core.ids import FixedClock, RandomIdFactory, SequenceIdFactory, SystemClock
from app.oracle.aufgabe.contracts import MAX_SYMBOLKLASSEN
from app.oracle.composition import get_oracle_module
from app.oracle.router_agent import ORACLE_SAVE_SOLUTION_PATH
from app.storage.datenbank import Datenbank, verbinde
from app.storage.inhalte import Inhalte, latch_note
from app.storage.transkript import Laufprotokoll, oeffne_schreiber
from tests.admin_support import (
    ADMIN_ROUTES_AT_LEAST,
    CURATED_EXERCISE,
    CURATED_SOLUTION_MARK,
    CURATED_SUBEXERCISE,
    OPEN_SUBEXERCISE,
    SUBEXERCISE,
    add_open_and_blocked,
    admin_door,
    all_rows,
    built_admin_app,
    concrete,
    database_fingerprint,
    every_log_line,
    inner_door,
    key_headers,
    row_changes,
    wants_a_run,
)
from tests.baum import files_below
from tests.catalog_support import facts
from tests.conftest import agent_headers
from tests.oracle import builders

#: What the oracle agent's save wants where it matters here: **two** symbol
#: classes (the solve of module B wanted them until it was removed).
WANTED_BY_THE_AGENT = ("gleichungen-und-ungleichungen", "koordinatengeometrie")
MODEL_REVISION_MARK = "REVISED-BY-A-MODEL-51c9"
TEACHERS_MARK = "TYPED-BY-THE-TEACHER-0d2e"

#: The sheet most tests lay down through the route: two subexercises, a CRLF, a
#: quote, a non-ASCII letter — what a round trip loses first.
THE_SHEET: dict[str, Any] = {
    "title": "Kurs 11b — Blatt 5, 'Gleichungen'",
    "subexercises": [
        {
            "label": "a",
            "subexerciseMd": "Solve $x - 3 = 0$.\r\nState the set of solutions.",
            "solutionMd": f"{TEACHERS_MARK}: $x = 3$ — Ünïcödé, 'quotes', \"double\".\r\n",
            "symbolClasses": ["zahlen-und-rechenoperationen"],
            "symbolClassesLocked": True,
        },
        {
            "label": "b",
            "subexerciseMd": "Solve $2x = 8$.",
            "solutionMd": "$x = 4$",
            "symbolClasses": [],
        },
    ],
}

#: Sheets the route must turn away — `(why, body)`. Each is judged **before**
#: anything is written.
REFUSED_SHEETS: tuple[tuple[str, dict[str, Any]], ...] = (
    ("no subexercise", {"title": "t", "subexercises": []}),
    ("an empty title", {"title": "  ", "subexercises": THE_SHEET["subexercises"]}),
    ("a line break in the title", {"title": "a\nb", "subexercises": THE_SHEET["subexercises"]}),
    (
        "a task beyond what the client realm can read",
        {
            "title": "t",
            "subexercises": [{**THE_SHEET["subexercises"][1], "subexerciseMd": "x" * 4001}],
        },
    ),
    (
        "a solution beyond the column",
        {
            "title": "t",
            "subexercises": [{**THE_SHEET["subexercises"][1], "solutionMd": "x" * 80_001}],
        },
    ),
    (
        "an empty solution",
        {"title": "t", "subexercises": [{**THE_SHEET["subexercises"][1], "solutionMd": " "}]},
    ),
    (
        "a symbol class this host does not know",
        {
            "title": "t",
            "subexercises": [
                {**THE_SHEET["subexercises"][1], "symbolClasses": ["TYPED-CLASS-NOBODY-KNOWS"]}
            ],
        },
    ),
    (
        # One more than the frame of the column — the number read from the
        # contract. Until order 49 the case said "nine symbol classes".
        "more symbol classes than a subexercise can carry",
        {
            "title": "t",
            "subexercises": [
                {
                    **THE_SHEET["subexercises"][1],
                    "symbolClasses": ["zahlen-und-rechenoperationen"] * (MAX_SYMBOLKLASSEN + 1),
                }
            ],
        },
    ),
    (
        "a symbol class named twice",
        {
            "title": "t",
            "subexercises": [
                {**THE_SHEET["subexercises"][1], "symbolClasses": ["mengenlehre", "mengenlehre"]}
            ],
        },
    ),
    (
        # Order 49: a superclass is navigation. No symbol carries one, so a
        # palette built from it would be empty — the id is read from the delivery.
        "a superclass, which no symbol carries",
        {
            "title": "t",
            "subexercises": [
                {**THE_SHEET["subexercises"][1], "symbolClasses": [facts().superclasses[0]]}
            ],
        },
    ),
    (
        "the same label twice",
        {"title": "t", "subexercises": [THE_SHEET["subexercises"][1]] * 2},
    ),
    (
        "a second sheet hidden in a good first part",
        {
            "title": "t",
            "subexercises": [
                THE_SHEET["subexercises"][0],
                {**THE_SHEET["subexercises"][1], "label": ""},
            ],
        },
    ),
)

ROUND_TRIP_FILES_AT_LEAST = 8

#: What someone might send as a package "name" to reach a path. None is a name.
PATHS_THAT_ARE_NO_NAMES = ("../kurs", "/etc", "Kurs", "a/b", "..", "kurs.", "k" * 41)


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(WANTED_BY_THE_AGENT) == 2
    assert len(THE_SHEET["subexercises"]) == 2
    assert len(REFUSED_SHEETS) == 12
    assert "\r\n" in THE_SHEET["subexercises"][0]["subexerciseMd"]
    assert ROUND_TRIP_FILES_AT_LEAST >= 8
    assert len(PATHS_THAT_ARE_NO_NAMES) == 7


@pytest.fixture
def provider() -> builders.RoutedProvider:
    """Module A's provider — so that a run that started would be seen."""
    return builders.RoutedProvider()


@pytest.fixture
async def built(
    eingerichteter_pfad: pathlib.Path,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    provider: builders.RoutedProvider,
    request: pytest.FixtureRequest,
) -> AsyncIterator[Any]:
    # The suite's settings cap a request at 64 KB; a solution at the bound of its
    # column is 80 000 characters. Operation allows 12 MB (`Settings`).
    async with built_admin_app(
        eingerichteter_pfad,
        clock,
        id_factory,
        provider=provider,
        max_request_bytes=512 * 1024,
        with_a_run=wants_a_run(request),
    ) as app:
        add_open_and_blocked(app)
        yield app


async def post(app: Any, path: str, body: dict[str, Any]) -> Any:
    async with admin_door(app) as client:
        return await client.post(path, headers=key_headers(), json=body)


async def get(app: Any, path: str) -> Any:
    async with admin_door(app) as client:
        return await client.get(path, headers=key_headers())


async def get_solution(app: Any, subexercise_id: str, request_id: str = "req-curated-1") -> Any:
    async with inner_door(app) as client:
        return await client.get(
            f"/get-solution/{subexercise_id}",
            headers={**agent_headers(), "x-request-id": request_id},
        )


async def save_solution(
    app: Any,
    subexercise_id: str,
    *,
    conversation: str = "invk_curated_1",
    classes: tuple[str, ...] = WANTED_BY_THE_AGENT,
) -> Any:
    """One save of the oracle agent, as it sends it — the text carries
    `MODEL_REVISION_MARK`, so that a model's version is found by its words."""
    async with inner_door(app) as client:
        answer = await client.post(
            ORACLE_SAVE_SOLUTION_PATH,
            headers={**agent_headers(), "x-request-id": f"req-{conversation}"},
            json={
                "subexerciseId": subexercise_id,
                "solutionMd": f"$x = 3$ {MODEL_REVISION_MARK}",
                "subConversationId": conversation,
                "symbolClasses": list(classes),
            },
        )
    assert answer.status_code == 200, answer.text[:300]
    return answer


def write_an_old_run(
    app: Any, subexercise_id: str, *, notes: list[str] | None = None
) -> str:
    """A run of module B as it stood in `runs` before modules B and C were
    removed — written by the host's own writer, which takes the sheet from the
    subexercise. Returns its id."""
    writer = oeffne_schreiber(app.state.datenbank, ids=RandomIdFactory(), clock=SystemClock())
    run_id = writer.schreibe(
        Laufprotokoll(
            modul="b",
            model_id="fake-model-1",
            prompt_hash="0" * 64,
            parsed_ok=True,
            usage={"input_tokens": 1200, "output_tokens": 800},
            subexercise_id=subexercise_id,
            notes=notes or [],
            request_id="req-before-the-cut",
        )
    )
    assert run_id is not None
    return run_id


async def lay_down_the_sheet(app: Any) -> dict[str, Any]:
    answer = await post(app, CURATED_CREATE_PATH, THE_SHEET)
    assert answer.status_code == 200, answer.text[:300]
    return answer.json()


def runs_of(app: Any, subexercise_id: str) -> list[dict[str, Any]]:
    return [
        row
        for row in all_rows(app.state.datenbank)["runs"].values()
        if row["subexercise_id"] == subexercise_id
    ]


# --- Criterion 4: recognizable everywhere ------------------------------------------------------


async def sheet_in_catalog(app: Any, exercise_id: str) -> dict[str, Any]:
    answer = await get(app, f"{CATALOG_PATH}?limit=50")
    assert answer.status_code == 200
    found = [sheet for sheet in answer.json()["sheets"] if sheet["exerciseId"] == exercise_id]
    assert len(found) == 1, exercise_id
    return found[0]


async def assert_a_curated_sheet_says_what_it_is(app: Any) -> None:
    """The catalog says *hand-maintained, no run* where a run would stand — for
    the sheet and for the subexercise — and never leaves the place empty.
    """
    sheet = await sheet_in_catalog(app, CURATED_EXERCISE)
    part = sheet["subexercises"][0]
    # The counterpart in the same catalog: the sheet the fixture's run of
    # module A created has costs. Without it "no costs" would hold for every
    # sheet and say nothing about this one.
    sheets = (await get(app, f"{CATALOG_PATH}?limit=50")).json()["sheets"]
    assert [entry for entry in sheets if entry["costs"]], (
        "no sheet has costs: 'a curated version has no run' says nothing"
    )

    # Said by the columns, not by the name: since order 54a the name is the bare
    # title, because the client realm hands it to the browser.
    assert sheet["curated"] is True and sheet["origin"] == "curated"
    assert sheet["sourceFile"] == "Kurs 11b, Blatt 3", "the name carries a mark again"
    assert sheet["costs"] == {} and part["costs"] == {}, "a curated version has no run"
    assert sheet["costNote"] == curated.HAND_MAINTAINED, (
        "the sheet shows an empty cost column: a typed solution looks like a model run "
        "that cost nothing (order 46 §3)"
    )
    assert part["costNote"] == curated.HAND_MAINTAINED, "the subexercise shows an empty cost column"
    assert [(v["version"], v["origin"], v["run"], v["runId"]) for v in part["versions"]] == [
        (1, "curated", curated.HAND_MAINTAINED, None)
    ]


class TestCuratedIsRecognizable:
    @pytest.mark.needs_a_run
    async def test_the_catalog_says_hand_maintained_no_run(self, built: Any) -> None:
        await assert_a_curated_sheet_says_what_it_is(built)

    @pytest.mark.needs_a_run
    async def test_counter_probe_without_the_note_the_check_is_red(
        self, built: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(views, "_cost_note", lambda **_: None)

        with pytest.raises(AssertionError, match="empty cost column"):
            await assert_a_curated_sheet_says_what_it_is(built)

    async def test_the_other_direction_a_model_version_names_where_it_came_from(
        self, built: Any
    ) -> None:
        """Not everything is hand-maintained. A version of module B from before
        the cut names its run, through the anchor order 46 began to write; a
        version the oracle agent saved says so and names no run. An **open**
        subexercise has no version *yet*; that is not "hand-maintained" either.
        """
        run_id = write_an_old_run(built, SUBEXERCISE)
        oeffne_schreiber(
            built.state.datenbank, ids=RandomIdFactory(), clock=SystemClock()
        ).link_solution(run_id, f"sol_{SUBEXERCISE}")

        async def parts() -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
            answer = await get(built, f"{CATALOG_PATH}?limit=50")
            return {
                part["subexerciseId"]: (sheet, part)
                for sheet in answer.json()["sheets"]
                for part in sheet["subexercises"]
            }

        sheet, solved = (await parts())[SUBEXERCISE]
        _, open_part = (await parts())[OPEN_SUBEXERCISE]
        assert sheet["curated"] is False and solved["costNote"] is None and solved["costs"]
        assert [(v["origin"], v["run"]) for v in solved["versions"]] == [("solver", "run")]
        assert solved["versions"][0]["runId"] == run_id
        assert solved["versions"][0]["requestId"] == "req-before-the-cut"
        assert open_part["versions"] == [] and open_part["costNote"] is None

        await save_solution(built, OPEN_SUBEXERCISE)
        _, saved = (await parts())[OPEN_SUBEXERCISE]
        assert [(v["origin"], v["run"], v["runId"]) for v in saved["versions"]] == [
            ("agent", curated.SAVED_BY_AGENT, None)
        ]
        # Its run took place on the agent platform: said, not left empty.
        assert saved["costNote"] == curated.SAVED_BY_AGENT

    async def test_the_curated_view_says_it_with_the_text(self, built: Any) -> None:
        answer = await get(
            built, concrete(CURATED_VERSIONS_PATH, subexerciseId=CURATED_SUBEXERCISE)
        )
        view = answer.json()

        assert answer.status_code == 200
        assert view["sheetCurated"] is True and view["inEffectIsCurated"] is True
        assert [(v["version"], v["curated"], v["run"]) for v in view["versions"]] == [
            (1, True, curated.HAND_MAINTAINED)
        ]
        assert CURATED_SOLUTION_MARK in view["versions"][0]["solutionMd"]

    async def test_the_answer_of_the_create_route_says_it_and_repeats_no_solution(
        self, built: Any
    ) -> None:
        answer = await post(built, CURATED_CREATE_PATH, THE_SHEET)

        assert answer.status_code == 200
        assert answer.json()["curated"] is True and answer.json()["runs"] == curated.HAND_MAINTAINED
        assert {part["origin"] for part in answer.json()["subexercises"]} == {"curated"}
        assert TEACHERS_MARK not in answer.text

    def test_the_command_line_catalog_shows_the_origin_and_no_empty_costs(
        self, eingerichtete_datenbank: Datenbank, clock: FixedClock
    ) -> None:
        """`tools/` is closed to this order and needs nothing: its catalog prints
        the origin of every version and "keine Laeufe" where there is none.
        """
        from tools.datenbank.__main__ import main as datenbank_cli

        curated.create_sheet(
            eingerichtete_datenbank,
            SequenceIdFactory(),
            title="Blatt",
            parts=[
                {
                    "label": "a",
                    "subexercise_md": "Solve.",
                    "solution_md": "Solved.",
                    "symbol_classes": (),
                    "symbol_classes_locked": False,
                }
            ],
            jetzt=clock.now(),
        )
        lines: list[str] = []
        code = datenbank_cli(
            ["--pfad", str(eingerichtete_datenbank.pfad), "katalog"], schreiben=lines.append
        )
        text = "\n".join(lines)

        assert code == 0
        assert "v1 curated" in text and "keine Laeufe" in text
        # The sheet line names the origin; the name is the bare title (order 54a).
        assert "  Blatt  1/1 Teilaufgabe(n) geloest  [curated]" in text
        assert "curated: Blatt" not in text


def console_script() -> str:
    from app.admin import console

    return (console.STATIC_ROOT / console.SCRIPT_FILE).read_text(encoding="utf-8")


def assert_the_page_says_hand_maintained(script: str) -> None:
    """The page words the code of the host — and uses it where a cost would stand,
    for the sheet **and** for the subexercise.
    """
    assert f'const HAND_MAINTAINED = "{curated.HAND_MAINTAINED}";' in script
    assert 'const HAND_MAINTAINED_TEXT = "handgepflegt, kein Lauf";' in script, (
        "the page does not say 'handgepflegt, kein Lauf' (order 46 §3)"
    )
    assert "costCell(sheet.costs, sheet.costNote)" in script
    assert "costCell(sub.costs, sub.costNote)" in script
    assert "costNote === HAND_MAINTAINED ? HAND_MAINTAINED_TEXT : tokens(costs)" in script


class TestThePageSaysIt:
    def test_the_catalog_of_the_page_says_handgepflegt_kein_lauf(self) -> None:
        assert_the_page_says_hand_maintained(console_script())

    def test_counter_probe_a_page_that_shows_tokens_only_is_red(self) -> None:
        broken = console_script().replace(
            "costNote === HAND_MAINTAINED ? HAND_MAINTAINED_TEXT : tokens(costs)", "tokens(costs)"
        )

        with pytest.raises(AssertionError):
            assert_the_page_says_hand_maintained(broken)

    def test_the_version_chain_names_a_person_and_a_model_apart(self) -> None:
        script = console_script()

        labels = ('curated: "kuratiert"', 'reconsult: "Modellrevision"', 'solver: "Modelllösung"')
        for label in labels:
            assert label in script, label
        # …and leads from a model version to the request that caused it (order 38).
        assert 'jump("suche/" + encodeURIComponent(version.requestId)' in script

    def test_the_curated_views_ask_for_no_confirmation_and_delete_nothing(self) -> None:
        script = console_script()
        start = script.index("// --- curated content (order 46)")
        views_code = script[start : script.index("const VIEWS = {")]

        assert len(views_code) > 6_000
        for word in ("confirm(", "alert(", "prompt(", "DELETE", "löschen"):
            assert word not in views_code, word

    def test_after_a_sheet_was_laid_down_the_form_is_empty_again(self) -> None:
        """Found in the browser: a form left filled turns a second click into a
        second, identical sheet. The view is rendered anew after a success.
        """
        script = console_script()
        start = script.index("async function viewCurated(")
        view = script[start : script.index("async function viewVersions(")]

        assert "await viewCurated(null, el(" in view
        assert "say.replaceChildren(el(" not in view

    def test_the_tabs_lead_to_the_new_views(self) -> None:
        from app.admin import console

        document = (console.STATIC_ROOT / console.DOCUMENT_FILE).read_text(encoding="utf-8")

        assert 'data-ansicht="kuratiert"' in document and 'data-ansicht="kurspaket"' in document
        views_of_46 = (
            "kuratiert: viewCurated",
            "fassungen: viewVersions",
            "kurspaket: viewCoursePackage",
        )
        for view in views_of_46:
            assert view in console_script(), view


# --- Criterion 6: no half sheet ------------------------------------------------------------------


@contextlib.contextmanager
def statements_of(datenbank: Datenbank) -> Iterator[list[str]]:
    """What the connection is asked to do, in order — to show **which** insert failed."""
    seen: list[str] = []
    datenbank.verbindung.set_trace_callback(
        lambda statement: seen.append(" ".join(statement.split()))
    )
    try:
        yield seen
    finally:
        datenbank.verbindung.set_trace_callback(None)


def occupy_the_next_solution_id(app: Any, id_factory: SequenceIdFactory) -> str:
    """The id the factory hands out for the **first solution** is taken: the third
    insert of the route fails at the primary key. The factory also numbers the
    request, so the order is: request, exercise, subexercise, solution. That this
    offset is right is not assumed — `assert_a_failed_third_insert_leaves_nothing`
    reads from the connection which insert failed.
    """
    third = f"sol_{id_factory._counter + 4:04d}"
    Inhalte(app.state.datenbank).schreibe_loesung(
        loesung_id=third,
        teilaufgabe_id=OPEN_SUBEXERCISE,
        solution_md="occupies the id",
        origin="solver",
        jetzt=app.state.clock.now(),
    )
    return third


async def assert_a_failed_third_insert_leaves_nothing(
    app: Any, id_factory: SequenceIdFactory
) -> list[str]:
    occupy_the_next_solution_id(app, id_factory)
    before = all_rows(app.state.datenbank)
    fingerprint_before, _ = database_fingerprint(app.state.datenbank)

    with statements_of(app.state.datenbank) as seen:
        answer = await post(app, CURATED_CREATE_PATH, THE_SHEET)

    inserts = [
        statement.split("(")[0].strip() for statement in seen if statement.startswith("INSERT")
    ]
    assert inserts == [
        "INSERT INTO exercises",
        "INSERT INTO subexercises",
        "INSERT INTO solutions",
    ], "the proof is about the THIRD insert: two must have run before the one that fails"
    assert answer.status_code == 422, (answer.status_code, answer.text[:300])
    assert answer.json()["error"]["details"]["reason"] == "sheet_not_written"
    left = row_changes(before, all_rows(app.state.datenbank))
    stayed = [(kind, table, key) for kind, table, key, _ in left]
    assert left == [], f"a refused sheet left a half sheet behind: {stayed}"
    assert database_fingerprint(app.state.datenbank)[0] == fingerprint_before
    return seen


class TestNoHalfSheet:
    async def test_the_third_insert_fails_and_nothing_of_the_first_two_stays(
        self, built: Any, id_factory: SequenceIdFactory
    ) -> None:
        seen = await assert_a_failed_third_insert_leaves_nothing(built, id_factory)

        assert "ROLLBACK" in [statement.upper() for statement in seen]

    async def test_counter_probe_without_the_transaction_the_half_sheet_stays(
        self, built: Any, id_factory: SequenceIdFactory, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The break the order names: every insert on its own. The exercise and
        its first subexercise stay — and the check says which rows.
        """

        @contextlib.contextmanager
        def every_statement_on_its_own(self: Datenbank) -> Iterator[Any]:
            yield self.verbindung

        monkeypatch.setattr(Datenbank, "transaktion", every_statement_on_its_own)

        with pytest.raises(AssertionError, match="half sheet") as red:
            await assert_a_failed_third_insert_leaves_nothing(built, id_factory)
        assert "'exercises'" in str(red.value) and "'subexercises'" in str(red.value)

    @pytest.mark.parametrize(
        ("why", "body"), REFUSED_SHEETS, ids=[why for why, _ in REFUSED_SHEETS]
    )
    async def test_a_refused_sheet_changes_nothing_and_echoes_nothing(
        self, built: Any, why: str, body: dict[str, Any]
    ) -> None:
        before = all_rows(built.state.datenbank)

        answer = await post(built, CURATED_CREATE_PATH, body)

        assert answer.status_code == 422, (why, answer.status_code)
        assert row_changes(before, all_rows(built.state.datenbank)) == []
        # Never what the caller typed — not a class name, not a text.
        assert "TYPED-CLASS-NOBODY-KNOWS" not in answer.text
        assert "xxxxxxxx" not in answer.text

    async def test_a_sheet_at_the_bounds_is_readable_in_the_client_realm(self, built: Any) -> None:
        """The bounds are the ones of the side that **reads** (order 29a, B-5): a
        sheet exactly at them is written *and* answers `200` afterwards.
        """
        at_the_bounds = {
            "title": "t" * curated.MAX_TITLE,
            "subexercises": [
                {
                    "label": "l" * 200,
                    "subexerciseMd": "m" * 4000,
                    "solutionMd": "s" * 80_000,
                    "symbolClasses": [],
                }
            ],
        }
        created = await post(built, CURATED_CREATE_PATH, at_the_bounds)
        assert created.status_code == 200, created.text[:300]

        async with inner_door(built) as client:
            read = await client.get(f"/api/exercises/{created.json()['exerciseId']}")
        handed_out = await get_solution(built, created.json()["subexercises"][0]["subexerciseId"])

        assert read.status_code == 200 and len(read.json()["sourceFile"]) == 200
        assert handed_out.status_code == 200 and handed_out.json()["status"] == "ready"


# --- Criterion 7: the free hand-out --------------------------------------------------------------


class TestTheFreeHandOut:
    async def test_a_curated_solution_is_handed_out_and_no_run_comes_into_being(
        self, built: Any, provider: builders.RoutedProvider
    ) -> None:
        sheet = await lay_down_the_sheet(built)
        first = sheet["subexercises"][0]["subexerciseId"]
        before = all_rows(built.state.datenbank)
        calls_before = len(provider.calls)

        answer = await get_solution(built, first)

        assert answer.status_code == 200 and answer.json()["status"] == "ready"
        assert answer.json()["solutionMd"] == THE_SHEET["subexercises"][0]["solutionMd"]
        assert row_changes(before, all_rows(built.state.datenbank)) == []
        assert len(provider.calls) == calls_before
        assert runs_of(built, first) == []

    async def test_the_other_direction_an_unsolved_one_is_pending_and_costs_nothing(
        self, built: Any, provider: builders.RoutedProvider
    ) -> None:
        """Until modules B and C were removed an unsolved subexercise cost a run
        of module B here. Now the route only reads the store: it answers
        `pending` with the time to wait, hands out no text, and nothing runs or
        is written — so "a curated solution costs nothing" is not the only thing
        the route ever answers.
        """
        before = all_rows(built.state.datenbank)
        calls_before = len(provider.calls)

        answer = await get_solution(built, OPEN_SUBEXERCISE, "req-open-1")

        assert answer.status_code == 200 and answer.json()["status"] == "pending"
        assert answer.json()["retryAfterSeconds"] > 0 and "solutionMd" not in answer.json()
        assert len(provider.calls) == calls_before
        assert row_changes(before, all_rows(built.state.datenbank)) == []


# --- Criterion 8: the latch ---------------------------------------------------------------------


async def assert_the_latch_refuses(app: Any) -> tuple[dict[str, Any], list[str]]:
    """The latch on, the agent's save wants two classes — the palette stays.

    Returns the curated view and the log lines of the save: the save writes no
    run, so its log line is where the refusal is recorded (`refused_class_count`).
    """
    locked = await post(
        app, CURATED_SET_LATCH_PATH, {"subexerciseId": OPEN_SUBEXERCISE, "locked": True}
    )
    assert locked.status_code == 200 and locked.json()["symbolClassesLocked"] is True
    palette_before = locked.json()["symbolClasses"]

    with every_log_line() as lines:
        saved = await save_solution(app, OPEN_SUBEXERCISE)
    assert saved.json()["status"] == "saved"

    teilaufgabe = Inhalte(app.state.datenbank).teilaufgabe(OPEN_SUBEXERCISE)
    assert teilaufgabe is not None
    assert list(teilaufgabe.symbol_classes) == palette_before, "the latch was overrun"
    wanted = [name for name in WANTED_BY_THE_AGENT if name not in palette_before]
    assert wanted, "the save wanted nothing new: the latch had nothing to refuse"

    view = (await get(app, concrete(CURATED_VERSIONS_PATH, subexerciseId=OPEN_SUBEXERCISE))).json()
    return view, [line for line in lines if '"oracle_save_solution"' in line]


class TestTheLatch:
    async def test_on_the_agents_addition_is_refused_and_logged(self, built: Any) -> None:
        view, lines = await assert_the_latch_refuses(built)

        assert view["symbolClassesLocked"] is True
        # The solution itself was written: the latch restricts a palette, not a save.
        assert [version["origin"] for version in view["versions"]] == ["agent"]
        assert len(lines) == 1 and '"refused_class_count":2' in lines[0], lines
        # And the catalog shows that it is locked.
        sheet = await sheet_in_catalog(built, "ex_open")
        assert sheet["subexercises"][0]["symbolClassesLocked"] is True

    async def test_off_the_agents_save_adds_as_the_solver_always_did(self, built: Any) -> None:
        palette_before = list(
            Inhalte(built.state.datenbank).teilaufgabe(OPEN_SUBEXERCISE).symbol_classes  # type: ignore[union-attr]
        )

        await save_solution(built, OPEN_SUBEXERCISE)

        teilaufgabe = Inhalte(built.state.datenbank).teilaufgabe(OPEN_SUBEXERCISE)
        assert teilaufgabe is not None and teilaufgabe.symbol_classes_locked is False
        assert list(teilaufgabe.symbol_classes) == palette_before + [
            name for name in WANTED_BY_THE_AGENT if name not in palette_before
        ]

    async def test_counter_probe_a_latch_nobody_reads_is_red(
        self, built: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        original = Inhalte.extend_symbol_classes

        def ignores_the_latch(self: Inhalte, teilaufgabe_id: str, klassen: Any) -> Any:
            Inhalte.set_symbol_latch(self, teilaufgabe_id, locked=False)
            return original(self, teilaufgabe_id, klassen)

        monkeypatch.setattr(Inhalte, "extend_symbol_classes", ignores_the_latch)

        with pytest.raises(AssertionError, match="overrun"):
            await assert_the_latch_refuses(built)

    async def test_an_old_record_of_the_latch_is_still_shown(self, built: Any) -> None:
        """Runs of modules B and C recorded what the latch refused in `runs.notes`.
        Such rows stay in a database after the cut, and the view still reads
        them — with the module that was refused.
        """
        run_id = write_an_old_run(
            built, OPEN_SUBEXERCISE, notes=[latch_note(["koordinatengeometrie"])]
        )

        path = concrete(CURATED_VERSIONS_PATH, subexerciseId=OPEN_SUBEXERCISE)
        view = (await get(built, path)).json()

        assert [
            (entry["runId"], entry["module"], entry["refused"], entry["requestId"])
            for entry in view["refusedByLatch"]
        ] == [(run_id, "b", ["koordinatengeometrie"], "req-before-the-cut")]
        sheet = await sheet_in_catalog(built, "ex_open")
        assert sheet["subexercises"][0]["refusedByLatch"] == view["refusedByLatch"]

    async def test_the_latch_of_a_subexercise_nobody_knows_is_a_404(self, built: Any) -> None:
        answer = await post(
            built, CURATED_SET_LATCH_PATH, {"subexerciseId": "sub_nowhere", "locked": True}
        )

        assert answer.status_code == 404


# --- Criterion 9: the reconsult switch, and rolling back ------------------------------------------


def chain(app: Any, subexercise_id: str) -> list[tuple[int, str]]:
    return [
        (version.version, version.origin)
        for version in Inhalte(app.state.datenbank).loesungen(subexercise_id)
    ]


async def assert_off_means_the_teachers_word_stands(app: Any, subexercise_id: str) -> None:
    before = all_rows(app.state.datenbank)

    answer = await save_solution(app, subexercise_id)

    changes = row_changes(before, all_rows(app.state.datenbank))
    moved = sorted({change[1] for change in changes})
    assert moved == [], (
        f"with the switch off a save wrote to {moved} — a model revision replaced the "
        f"teacher's solution"
    )
    assert answer.json()["status"] == "kept"
    assert chain(app, subexercise_id) == [(1, "curated")]


class TestTheReconsultSwitch:
    async def test_the_default_is_off_and_no_version_is_written(self, built: Any) -> None:
        sheet = await lay_down_the_sheet(built)
        first = sheet["subexercises"][0]["subexerciseId"]

        await assert_off_means_the_teachers_word_stands(built, first)

        # No run: the save is no provider run, and the teacher's text stays in effect.
        assert runs_of(built, first) == []
        assert (await get_solution(built, first)).json()["solutionMd"].startswith(TEACHERS_MARK)

    async def test_counter_probe_a_switch_nobody_asks_is_red(
        self, built: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sheet = await lay_down_the_sheet(built)
        monkeypatch.setattr(get_oracle_module(built).saves, "_may_revise_curated", lambda: True)

        with pytest.raises(AssertionError, match="replaced the teacher's solution"):
            await assert_off_means_the_teachers_word_stands(
                built, sheet["subexercises"][0]["subexerciseId"]
            )

    async def test_on_a_revision_is_written_v1_stays_and_rolling_back_deletes_nothing(
        self, built: Any
    ) -> None:
        sheet = await lay_down_the_sheet(built)
        first = sheet["subexercises"][0]["subexerciseId"]
        switched = await post(
            built, CONFIGURATION_SET_PATH, {"key": "reconsult.revise_curated", "value": "on"}
        )
        assert switched.status_code == 200 and switched.json()["takesEffect"] == "per_request"

        answer = await save_solution(built, first, conversation="invk_revising")

        # On: a revision is written, and v1 stays visible.
        assert answer.json()["status"] == "saved"
        assert chain(built, first) == [(1, "curated"), (2, "agent")]
        view = (await get(built, concrete(CURATED_VERSIONS_PATH, subexerciseId=first))).json()
        assert view["inEffect"] == 2 and view["inEffectIsCurated"] is False
        assert [(v["version"], v["curated"], v["run"]) for v in view["versions"]] == [
            (1, True, curated.HAND_MAINTAINED),
            (2, False, curated.SAVED_BY_AGENT),
        ]
        # The agent's save is no provider run: no run, no request of one.
        assert view["versions"][1]["runId"] is None and view["versions"][1]["requestId"] is None
        assert MODEL_REVISION_MARK in (await get_solution(built, first)).json()["solutionMd"]

        # Rolling back: a NEW version with the old text and origin `curated`.
        before = all_rows(built.state.datenbank)
        rolled = await post(built, CURATED_ROLL_BACK_PATH, {"subexerciseId": first, "version": 1})

        assert rolled.status_code == 200 and rolled.json()["deleted"] == 0
        assert (rolled.json()["version"], rolled.json()["origin"]) == (3, "curated")
        changes = row_changes(before, all_rows(built.state.datenbank))
        assert sorted(change[0] for change in changes) == ["added", "changed"], changes
        assert not [change for change in changes if change[0] == "removed"]
        assert chain(built, first) == [(1, "curated"), (2, "agent"), (3, "curated")]
        assert (await get_solution(built, first)).json()["solutionMd"] == THE_SHEET["subexercises"][
            0
        ]["solutionMd"]

    async def test_what_cannot_be_rolled_back_to_is_refused_and_changes_nothing(
        self, built: Any
    ) -> None:
        sheet = await lay_down_the_sheet(built)
        first = sheet["subexercises"][0]["subexerciseId"]
        await post(
            built, CONFIGURATION_SET_PATH, {"key": "reconsult.revise_curated", "value": "on"}
        )
        await save_solution(built, first)
        before = all_rows(built.state.datenbank)

        refusals = {
            "a model's version": (
                await post(built, CURATED_ROLL_BACK_PATH, {"subexerciseId": first, "version": 2})
            ),
            "a version there is not": (
                await post(built, CURATED_ROLL_BACK_PATH, {"subexerciseId": first, "version": 9})
            ),
            "the solver's version": (
                await post(
                    built, CURATED_ROLL_BACK_PATH, {"subexerciseId": SUBEXERCISE, "version": 1}
                )
            ),
        }
        in_effect = await post(
            built, CURATED_ROLL_BACK_PATH, {"subexerciseId": CURATED_SUBEXERCISE, "version": 1}
        )

        assert refusals["a model's version"].status_code == 422
        assert (
            refusals["a model's version"].json()["error"]["details"]["reason"]
            == "version_not_curated"
        )
        assert refusals["a version there is not"].status_code == 404
        assert refusals["the solver's version"].status_code == 422
        assert in_effect.json()["error"]["details"]["reason"] == "version_already_in_effect"
        assert row_changes(before, all_rows(built.state.datenbank)) == []

    def test_no_admin_route_and_no_curated_function_deletes(self) -> None:
        """Order 46 §11, as a property of the source: no `DELETE` statement in the
        storage functions curated content goes through, and no route of the admin
        realm that answers to `DELETE`.
        """
        import inspect

        from app.admin.router import route_methods

        functions = (
            Inhalte.create_curated_exercises,
            Inhalte._write_curated,
            Inhalte.roll_back_to_curated,
            Inhalte.set_symbol_latch,
            Inhalte.extend_symbol_classes,
        )
        sources = [inspect.getsource(function).upper() for function in functions]

        assert len(sources) == 5 and all("TRANSAKTION" in source for source in sources)
        assert not [source for source in sources if "DELETE " in source or "DROP " in source]
        assert not [path for path, methods in route_methods().items() if "DELETE" in methods]
        assert len(route_methods()) >= ADMIN_ROUTES_AT_LEAST


# --- Criterion 10: the course package ------------------------------------------------------------


def files_of(directory: pathlib.Path, *, at_least: int = 4) -> dict[str, bytes]:
    """The files of a package by relative name — collected where the suite
    collects (`tests/baum.py`), with a floor: the smallest package there can be
    has an index, a sheet file, a task and a solution.
    """
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in files_below(directory, at_least=at_least)
    }


async def assert_the_round_trip_is_exact(
    app: Any, second_path: pathlib.Path, clock: FixedClock
) -> dict[str, bytes]:
    """Export → import into an **empty** database → export again: identical,
    character for character. *And* — because a loss that repeats itself is
    identical too — what stands in the files is what stands in the database.
    """
    await lay_down_the_sheet(app)
    exported = await post(app, COURSE_PACKAGE_EXPORT_PATH, {"name": "kurs-11b"})
    assert exported.status_code == 200, exported.text[:300]
    first = pathlib.Path(exported.json()["directory"])

    with verbinde(second_path, anlegen=False) as second:
        assert Inhalte(second).curated_exercises() == [], "the second database is not empty"
        shutil.copytree(first, curated.package_root(second) / "kurs-11b")
        curated.import_package(second, SequenceIdFactory(), name="kurs-11b", jetzt=clock.now())
        again = curated.export_package(second, "kurs-11b-again")
        typed_second = typed_content(second)

    one, two = files_of(first), files_of(pathlib.Path(again["directory"]))
    assert len(one) >= ROUND_TRIP_FILES_AT_LEAST, sorted(one)
    assert sorted(one) == sorted(two)
    different = [name for name in one if one[name] != two[name]]
    assert not different, f"the round trip changed: {different}"
    comparison = filecmp.dircmp(first, again["directory"])
    assert not comparison.left_only and not comparison.right_only

    assert typed_content(app.state.datenbank) == typed_second, (
        "the round trip lost something: what the second database holds is not what the first held"
    )
    typed = [part for sheet in typed_second for part in sheet[1]]
    stored = {text.encode("utf-8") for part in typed for text in part[1:3]}
    in_files = {content for name, content in one.items() if name.endswith(".md")}
    assert stored == in_files, "the files do not hold what the database holds"
    return one


def typed_content(datenbank: Datenbank) -> list[tuple[str, list[tuple[Any, ...]]]]:
    """Everything a person typed, per curated sheet — without ids and time stamps."""
    inhalte = Inhalte(datenbank)
    found = []
    for sheet in inhalte.curated_exercises():
        parts = []
        for teilaufgabe in inhalte.teilaufgaben(sheet.id):
            version = inhalte.latest_curated_version(teilaufgabe.id)
            assert version is not None
            parts.append(
                (
                    teilaufgabe.label,
                    teilaufgabe.subexercise_md,
                    version.solution_md,
                    teilaufgabe.symbol_classes,
                    teilaufgabe.symbol_classes_locked,
                    teilaufgabe.ordinal,
                )
            )
        found.append((sheet.source_file, parts))
    return found


@pytest.fixture
def second_database(eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path) -> pathlib.Path:
    """A second instance: its own file, its own directory, **no sheet**. Copied
    before the first one is touched.
    """
    target = tmp_path / "second-instance" / "tih.sqlite3"
    target.parent.mkdir()
    shutil.copy(eingerichteter_pfad, target)
    return target


class TestTheCoursePackage:
    async def test_export_import_export_is_identical(
        self, second_database: pathlib.Path, built: Any, clock: FixedClock
    ) -> None:
        files = await assert_the_round_trip_is_exact(built, second_database, clock)

        assert b"\r\n" in files["02-kurs-11b-blatt-5-gleichungen/01.task.md"]
        assert not [
            name for name, content in files.items() if b"sol_" in content or b"ex_" in content
        ]

    async def test_counter_probe_a_loss_that_repeats_itself_is_red_too(
        self,
        second_database: pathlib.Path,
        built: Any,
        clock: FixedClock,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A writer that drops every `\\r` exports the same files twice — a
        comparison of the two exports alone would stay green.
        """
        original = curated._write_text
        monkeypatch.setattr(
            curated, "_write_text", lambda path, text: original(path, text.replace("\r", ""))
        )

        with pytest.raises(AssertionError, match=r"lost something|do not hold"):
            await assert_the_round_trip_is_exact(built, second_database, clock)

    async def test_a_model_revision_does_not_travel_with_the_course(self, built: Any) -> None:
        sheet = await lay_down_the_sheet(built)
        first = sheet["subexercises"][0]["subexerciseId"]
        await post(
            built, CONFIGURATION_SET_PATH, {"key": "reconsult.revise_curated", "value": "on"}
        )
        await save_solution(built, first)
        assert chain(built, first)[-1] == (2, "agent")

        exported = await post(built, COURSE_PACKAGE_EXPORT_PATH, {"name": "ohne-modell"})

        contents = b"".join(files_of(pathlib.Path(exported.json()["directory"])).values())
        assert TEACHERS_MARK.encode() in contents
        assert MODEL_REVISION_MARK.encode() not in contents

    async def test_the_export_moves_no_row_and_refuses_a_name_that_exists(self, built: Any) -> None:
        before = all_rows(built.state.datenbank)

        first = await post(built, COURSE_PACKAGE_EXPORT_PATH, {"name": "kurs"})
        second = await post(built, COURSE_PACKAGE_EXPORT_PATH, {"name": "kurs"})

        assert first.status_code == 200 and second.status_code == 422
        assert second.json()["error"]["details"]["reason"] == "package_exists"
        assert row_changes(before, all_rows(built.state.datenbank)) == []
        assert (
            pathlib.Path(first.json()["directory"]).parent.parent
            == built.state.datenbank.pfad.parent
        )

    @pytest.mark.parametrize("name", PATHS_THAT_ARE_NO_NAMES)
    async def test_a_package_is_named_never_addressed_by_a_path(
        self, built: Any, name: str
    ) -> None:
        for path in (COURSE_PACKAGE_EXPORT_PATH, COURSE_PACKAGE_IMPORT_PATH):
            answer = await post(built, path, {"name": name})

            assert answer.status_code == 422, (path, name, answer.status_code)
            assert answer.json()["error"]["details"]["reason"] == "package_name_refused"

    async def test_a_package_that_names_a_path_inside_is_refused_as_a_whole(
        self, built: Any
    ) -> None:
        exported = await post(built, COURSE_PACKAGE_EXPORT_PATH, {"name": "kurs"})
        directory = pathlib.Path(exported.json()["directory"])
        sheet_file = next(
            path for path in files_below(directory, at_least=4) if path.name == "sheet.json"
        )
        sheet_file.write_text(
            sheet_file.read_text(encoding="utf-8").replace('"01.task.md"', '"../../tih.sqlite3"'),
            encoding="utf-8",
        )
        before = all_rows(built.state.datenbank)

        answer = await post(built, COURSE_PACKAGE_IMPORT_PATH, {"name": "kurs"})

        assert answer.status_code == 422
        assert answer.json()["error"]["details"]["reason"] == "package_refused"
        assert row_changes(before, all_rows(built.state.datenbank)) == []

    async def test_a_finding_in_the_last_sheet_keeps_the_first_out_too(self, built: Any) -> None:
        await lay_down_the_sheet(built)
        exported = await post(built, COURSE_PACKAGE_EXPORT_PATH, {"name": "kurs"})
        last = [
            path
            for path in files_below(pathlib.Path(exported.json()["directory"]), at_least=4)
            if path.name == "01.solution.md"
        ][-1]
        last.write_text("", encoding="utf-8")
        before = all_rows(built.state.datenbank)

        answer = await post(built, COURSE_PACKAGE_IMPORT_PATH, {"name": "kurs"})

        assert answer.status_code == 422
        assert "sheet 2, subexercise 1" in " ".join(answer.json()["error"]["details"]["findings"])
        assert row_changes(before, all_rows(built.state.datenbank)) == []


class TestTheSwitchRowIsDemandedAtStart:
    """Found when the manual was driven: the switch is read per request and the
    oracle module composes itself lazily, so a database migrated to step 7
    **without** `konfiguration-anlegen` used to start.
    """

    def test_a_database_without_the_row_does_not_start(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        from app.main import create_app
        from app.storage.konfiguration import KonfigurationsError
        from tests.admin_support import admin_settings

        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            datenbank.ausfuehren("DELETE FROM config WHERE key = 'reconsult.revise_curated'")

        with pytest.raises(KonfigurationsError) as stop:
            create_app(admin_settings(eingerichteter_pfad), clock=clock, id_factory=id_factory)

        assert "'reconsult.revise_curated' fehlt" in str(stop.value)
        assert "python -m tools.datenbank konfiguration-anlegen" in str(stop.value)

    def test_a_value_outside_off_and_on_does_not_start_either(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        from app.main import create_app
        from app.storage.konfiguration import KonfigurationsError
        from tests.admin_support import admin_settings

        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            datenbank.ausfuehren(
                "UPDATE config SET value = 'maybe' WHERE key = 'reconsult.revise_curated'"
            )

        with pytest.raises(KonfigurationsError, match=r"reconsult\.revise_curated"):
            create_app(admin_settings(eingerichteter_pfad), clock=clock, id_factory=id_factory)


# --- Criterion 11: Invariante S ------------------------------------------------------------------


class TestTheClientRealmGainsNothing:
    async def test_a_curated_sheet_appears_in_the_list_without_anyone_adding_it(
        self, built: Any
    ) -> None:
        """Order 46 §4: the exercise list of order 37 names every sheet of this
        host, without an assignment to a user. A curated sheet is one.
        """
        async with inner_door(built) as client:
            listed = await client.get("/api/exercise-list")

        assert listed.status_code == 200
        assert CURATED_EXERCISE in [entry["exerciseId"] for entry in listed.json()["exercises"]]

    async def test_no_answer_of_the_client_realm_carries_the_typed_solution_or_a_new_field(
        self, built: Any
    ) -> None:
        sheet = await lay_down_the_sheet(built)
        async with inner_door(built) as client:
            answers = [
                await client.get("/api/exercise-list"),
                await client.get(f"/api/exercises/{CURATED_EXERCISE}"),
                await client.get(f"/api/exercises/{sheet['exerciseId']}"),
            ]

        assert [answer.status_code for answer in answers] == [200, 200, 200]
        for answer in answers:
            assert CURATED_SOLUTION_MARK not in answer.text and TEACHERS_MARK not in answer.text
            for word in ("curated", "solution", "locked", "origin"):
                # No key says it — and since order 54a no value either: the name is
                # the bare title (`tests/integration/test_curated_name_unmarked.py`
                # compares whole answers of all three origins).
                assert not [key for key in keys_of(answer.json()) if word in key.lower()], word

    async def test_the_agent_route_is_where_it_flows(self, built: Any) -> None:
        """The other direction: the typed solution does reach the agent."""
        answer = await get_solution(built, CURATED_SUBEXERCISE)

        assert (
            answer.json()["status"] == "ready"
            and CURATED_SOLUTION_MARK in answer.json()["solutionMd"]
        )

    async def test_the_curated_routes_are_not_there_from_the_other_doors(self, built: Any) -> None:
        async with inner_door(built) as client:
            answers = [
                await client.post(CURATED_CREATE_PATH, headers=key_headers(), json=THE_SHEET),
                await client.get(
                    concrete(CURATED_VERSIONS_PATH, subexerciseId=CURATED_SUBEXERCISE),
                    headers=key_headers(),
                ),
            ]

        assert [answer.status_code for answer in answers] == [404, 404]
        assert CURATED_SOLUTION_MARK not in "".join(answer.text for answer in answers)


def keys_of(payload: Any) -> set[str]:
    if isinstance(payload, dict):
        return set(payload) | {key for value in payload.values() for key in keys_of(value)}
    if isinstance(payload, list):
        return {key for value in payload for key in keys_of(value)}
    return set()
