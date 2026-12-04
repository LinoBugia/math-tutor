"""**The exception set in its new form** — order 45, criteria 1 to 6.

> Heute ist die schwere Hälfte der Ausnahmemenge *„hat der Eintrag überhaupt
> etwas verändert?"*. Bei Wegen, die **immer** verändern, ist das trivial wahr
> — und die Prüfung damit still zahnlos.
>
> — order 45 §2, quoted from the handover of report 44

So for the routes that **set** something the other half carries, and this file
is that half:

1. **The set** — per entry route, reason, tables: `TestTheSettingRoutesAreNamed`.
2. **The tables** — a route touches what its entry names and nothing else:
   `assert_every_setting_route_is_exact`, counter-probe in `TestCounterProbes`.
3. **Exactly the expected change** — and no other row moved: the same check, an
   equality on *every* row that moved, in whatever table.
4. **A refused value changes nothing** — for every row, above and below:
   `TestARefusedValueChangesNothing`.
5. **`init` is reachable** neither as a route nor as a parameter:
   `TestInitIsNotReachable`.
6. **A new prompt version is an insert**, the way back works, and the read check
   stays the check: `TestPrompts`.

The counter-probes stand **here as tests** and do not decay with the next
rebuild: each breaks the way in the manner the order names — a second table, a
second row, write first and check afterwards — and demands that the check above
turns red. The same breaks were driven in the real source for the report.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import pathlib
import re
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Any

import pytest

from app.admin import setting
from app.admin.router import (
    CONFIGURATION_CHECK_PATH,
    CONFIGURATION_CREATE_MISSING_PATH,
    CONFIGURATION_SET_PATH,
    COURSE_PACKAGE_IMPORT_PATH,
    CURATED_CREATE_PATH,
    CURATED_ROLL_BACK_PATH,
    CURATED_SET_LATCH_PATH,
    KEY_REMOVE_PATH,
    KEY_SET_PATH,
    PROMPT_ACTIVATE_PATH,
    PROMPT_NEW_VERSION_PATH,
    PROMPTS_PATH,
    PURPOSES,
    RUNNING_ROUTES,
    SETTING_ROUTES,
    SYMBOL_SET_PATH,
    Purpose,
)
from app.core.ids import FixedClock, SequenceIdFactory
from app.storage import konfiguration as konfiguration_storage
from app.storage.konfiguration import ZEILEN, Konfiguration, Zeilenbestand, setze
from app.storage.promptspeicher import PromptError, PromptResolver, Promptspeicher
from tests.admin_support import (
    PROMPT_ID,
    SYMBOL_ID,
    admin_door,
    admin_request_plan,
    all_rows,
    built_admin_app,
    database_fingerprint,
    key_headers,
    row_changes,
    wants_a_run,
)
from tests.baum import python_dateien
from tests.catalog_support import documents, facts, symbol_record

#: The second list of the exception set, as an equality: a seventh entry is a
#: decision someone takes in this file too.
THE_SETTING_ROUTES = {
    CONFIGURATION_SET_PATH,
    CONFIGURATION_CREATE_MISSING_PATH,
    PROMPT_NEW_VERSION_PATH,
    PROMPT_ACTIVATE_PATH,
    KEY_SET_PATH,
    KEY_REMOVE_PATH,
}

#: **Order 46: four more, curated content** — still the kind *sets*, and still no
#: third kind: none of them deletes. They name up to three tables; the six above
#: name one each.
THE_CURATED_SETTING_ROUTES = {
    CURATED_CREATE_PATH,
    CURATED_ROLL_BACK_PATH,
    CURATED_SET_LATCH_PATH,
    COURSE_PACKAGE_IMPORT_PATH,
}

#: **Order 49: one more, a symbol of the catalog** — the kind *sets*, and it
#: names three tables because a symbol is cut into three (migration step 10).
THE_SYMBOL_SETTING_ROUTES = {SYMBOL_SET_PATH}

#: **The one route whose name says it plays files in** — an equality, with the
#: reason. `test_no_route_is_called_like_a_command_that_plays_files_back` forbids
#: the word in every other path. The route was not given another name to pass
#: that check: it *does* play files in, and a check on names that a synonym gets
#: past protects nothing. What takes the place of the name check for it is
#: behaviour — `test_the_package_import_adds_and_never_changes_what_is_there`.
THE_ROUTES_THAT_PLAY_FILES_IN = {COURSE_PACKAGE_IMPORT_PATH}

#: The rows the console does not set — as an equality, like the list above.
THE_ROWS_NOT_SET_HERE = {
    "oracle.branch",
    "oracle.model",
    "max_provider_attempts",
    "symbols.fallback_locale",
}

#: Floor of the configuration rows the refusal proof runs over — the exact count
#: since migration step 13 took the two rows of the long poll: 32 less 2.
ROWS_AT_LEAST = 30
#: Floor of the refusals it drives: two per settable row and more.
REFUSALS_AT_LEAST = 45

#: Values that are inside the range of their row and **break a rule over several
#: rows** — the time ladder, the frame of the upload. `(key, value)`.
#:
#: **Since order 49 also a rule over a row and a table**: the base symbols are
#: ids of the symbol catalog. Both values below are of the row's form; the first
#: names a symbol the catalog does not have, the second one symbol twice. The
#: symbol that exists is read from the delivery (`SYMBOL_ID`).
#:
#: Since modules B and C were removed the time ladder is module A's chain: the
#: route limit at the provider budget, and a provider run that makes the budget
#: of two attempts exceed the route limit. The wait of rule Z and the allowance
#: of the long poll broke the ladder until then; they break no rule any more
#: (`test_the_rows_of_the_reply_wait_are_set_like_any_row`).
COMPOSITE_BREAKERS = (
    ("request_timeout_seconds", "150"),
    ("oracle.timeout_seconds", "170"),
    ("upload.media_types", "text/html"),
    ("symbols.base_symbols", f"{SYMBOL_ID},no-such-symbol-in-any-catalog"),
    ("symbols.base_symbols", f"{SYMBOL_ID},{SYMBOL_ID}"),
)

#: Things that are no number at all, for a row that is one.
NOT_A_NUMBER = ("", "abc", "nan", "inf", "-inf", "1e999", "12 Sekunden")

#: Request fields with which someone might hope to reach `init` through another
#: route. None of them is a field of any body model.
INIT_PARAMETERS = (
    {"command": "init"},
    {"befehl": "init"},
    {"init": True},
    {"withPrompts": True},
    {"argv": ["init"]},
)

A_SECRET = "setKEYp3Rk9ZmB2sYh4Jd6Nw8Ct1Fg5UaQv7xL0eT"
ANOTHER_SECRET = "othKEYz8Wq1LmN4bVc7Xs2Dk5Fh9Gj3Pr6Ty0UiE"

NEW_PROMPT = (
    "You are the exercise reader — version of the proof.\r\n"
    "Placeholders are text here: {name} {{name}} %s $VAR.  \n"
    "\tTrailing blanks and a tab stay where they are.   \n"
)


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(THE_SETTING_ROUTES) == 6
    assert len(THE_CURATED_SETTING_ROUTES) == 4
    assert len(THE_SYMBOL_SETTING_ROUTES) == 1
    assert len(THE_ROUTES_THAT_PLAY_FILES_IN) == 1
    assert len(THE_ROWS_NOT_SET_HERE) == 4
    assert len(COMPOSITE_BREAKERS) == 5
    assert len(NOT_A_NUMBER) == 7
    assert len(INIT_PARAMETERS) == 5
    assert len(ZEILEN) >= ROWS_AT_LEAST


@pytest.fixture
async def built(
    eingerichteter_pfad: pathlib.Path,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    request: pytest.FixtureRequest,
) -> AsyncIterator[Any]:
    async with built_admin_app(
        eingerichteter_pfad, clock, id_factory, with_a_run=wants_a_run(request)
    ) as app:
        yield app


#: One value per row of `voiceReplyWaitSeconds` that keeps the sum inside
#: [30, 300] s next to the other row's default (240 + 15).
REPLY_WAIT_VALUES_SET_IN_THE_CONSOLE: dict[str, str] = {
    "solution_wait_seconds": "200",
    "long_poll_zuschlag_seconds": "20",
}


async def post(app: Any, path: str, body: dict[str, Any]) -> Any:
    async with admin_door(app) as client:
        return await client.post(path, headers=key_headers(), json=body)


# --- Criterion 1: the set ---------------------------------------------------------------------


class TestTheSettingRoutesAreNamed:
    def test_it_is_exactly_the_six_with_a_reason_and_tables_each(self) -> None:
        """Order 45: six, one table each. Order 46: four more — and an entry may
        now name up to three tables (the handover of report 45, "Dehnung 2").
        """
        assert set(SETTING_ROUTES) == (
            THE_SETTING_ROUTES | THE_CURATED_SETTING_ROUTES | THE_SYMBOL_SETTING_ROUTES
        )
        assert not THE_SETTING_ROUTES & THE_CURATED_SETTING_ROUTES
        assert not (THE_SETTING_ROUTES | THE_CURATED_SETTING_ROUTES) & THE_SYMBOL_SETTING_ROUTES
        for path, entry in SETTING_ROUTES.items():
            assert len(entry.reason) >= 120, path
            wide = 1 if path in THE_SETTING_ROUTES else 3
            assert 1 <= len(entry.tables) <= wide, (path, entry.tables)

    def test_the_symbol_route_names_the_three_tables_a_symbol_is_cut_into(self) -> None:
        """Order 49: the row of the symbol, its memberships, its cards — and no
        table of a sheet, a solution or a run.
        """
        assert set(SETTING_ROUTES[SYMBOL_SET_PATH].tables) == {
            "symbols",
            "symbol_class_members",
            "symbol_explanations",
        }

    def test_the_curated_routes_name_their_tables_and_never_runs(self) -> None:
        named = {path: set(SETTING_ROUTES[path].tables) for path in THE_CURATED_SETTING_ROUTES}

        assert named[CURATED_CREATE_PATH] == {"exercises", "subexercises", "solutions"}
        assert named[COURSE_PACKAGE_IMPORT_PATH] == {"exercises", "subexercises", "solutions"}
        assert named[CURATED_ROLL_BACK_PATH] == {"solutions", "subexercises"}
        assert named[CURATED_SET_LATCH_PATH] == {"subexercises"}
        # A curated version has no run (order 46 §3) — so no curated route may
        # ever name the table a run stands in.
        assert not [path for path, tables in named.items() if "runs" in tables]

    def test_each_kind_names_its_table_and_no_other(self) -> None:
        """Order 45 §2: configuration `config`, prompts `prompts` — and the keys
        the table they stand in. See the first finding of the report for why
        that is `secrets` and not "none".
        """
        named = {path: set(entry.tables) for path, entry in SETTING_ROUTES.items()}

        assert named[CONFIGURATION_SET_PATH] == {"config"}
        assert named[CONFIGURATION_CREATE_MISSING_PATH] == {"config"}
        assert named[PROMPT_NEW_VERSION_PATH] == {"prompts"}
        assert named[PROMPT_ACTIVATE_PATH] == {"prompts"}
        assert named[KEY_SET_PATH] == {"secrets"}
        assert named[KEY_REMOVE_PATH] == {"secrets"}

    def test_no_setting_route_asks_for_a_confirmation(self) -> None:
        """Order 45 §2: "Eine Bestätigung wäre hier Theater — bau keine." What
        protects the host is the checked range, and a field called confirmation
        would be a second, weaker guard someone starts to rely on.
        """
        from app.admin import router as admin_router

        models = [
            admin_router.ConfigurationValueBody,
            admin_router.NewPromptVersionBody,
            admin_router.ActivatePromptBody,
            admin_router.KeyValueBody,
            admin_router.KeyNameBody,
            admin_router.CuratedSheetBody,
            admin_router.CuratedPartBody,
            admin_router.RollBackBody,
            admin_router.LatchBody,
            admin_router.PackageNameBody,
            admin_router.SymbolChangeBody,
            admin_router.SymbolTextsBody,
        ]
        fields = {name for model in models for name in model.model_fields}

        assert len(fields) >= 6
        assert not [name for name in fields if "confirm" in name.lower()]

    def test_the_purposes_say_what_becomes_of_them(self) -> None:
        provisional = {path for path in SETTING_ROUTES if PURPOSES[path] is Purpose.PROVISIONAL}

        # The keys (order 45) and the package as a directory on the host's own
        # disk (order 46): both exist because there is no hosting.
        assert provisional == {KEY_SET_PATH, KEY_REMOVE_PATH, COURSE_PACKAGE_IMPORT_PATH}
        assert all(
            PURPOSES[path] is Purpose.OPERATIONS
            for path in SETTING_ROUTES
            if path not in provisional
        )

    def test_the_rows_not_set_here_are_named_with_a_reason(self) -> None:
        assert set(setting.NOT_SETTABLE) == THE_ROWS_NOT_SET_HERE
        assert all(len(reason) >= 15 for reason in setting.NOT_SETTABLE.values())
        assert set(setting.TAKES_EFFECT) == set(ZEILEN)
        setting.checked_registers()


# --- Criteria 2 and 3: the tables, and exactly the expected change ----------------------------


Rows = dict[str, dict[tuple[Any, ...], dict[str, Any]]]


@dataclass(frozen=True)
class SettingCase:
    """One drive of a setting route, and **everything** that may move through it."""

    label: str
    template: str
    body: dict[str, Any]
    #: `(before, answer) -> the complete list of row changes`
    #: (`tests.admin_support.row_changes`). **The answer is an argument since order
    #: 46** (handover of report 45, "Dehnung 1"): where the host assigns ids, the
    #: expected change cannot be written down before the call. What the answer may
    #: contribute is *ids* — every value that was typed comes from the case.
    expect: Callable[[Rows, Any], list[tuple[Any, ...]]]
    #: Something to lay down before the snapshot — not part of what is checked.
    prepare: Callable[[Any], None] | None = None


def _config_changed(key: str, value: str, now: str) -> Callable[[Rows, Any], list[tuple[Any, ...]]]:
    def expect(before: Rows, answer: Any = None) -> list[tuple[Any, ...]]:
        old = before["config"][(key,)]
        return [
            (
                "changed",
                "config",
                (key,),
                {"value": (old["value"], value), "updated_at": (old["updated_at"], now)},
            )
        ]

    return expect


def _drop_two_rows(app: Any) -> None:
    app.state.datenbank.ausfuehren(
        "DELETE FROM config WHERE key IN ('exercise_list.max_entries', 'cli.default_user_id')"
    )


def _rows_added(keys: tuple[str, ...], now: str) -> Callable[[Rows, Any], list[tuple[Any, ...]]]:
    def expect(before: Rows, answer: Any = None) -> list[tuple[Any, ...]]:
        del before
        return [
            (
                "added",
                "config",
                (key,),
                {
                    "key": key,
                    "value": ZEILEN[key].vorgabe,
                    "value_type": ZEILEN[key].value_type,
                    "min": ZEILEN[key].minimum,
                    "max": ZEILEN[key].maximum,
                    "updated_at": now,
                },
            )
            for key in sorted(keys)
        ]

    return expect


def _prompt_inserted(text: str, now: str) -> Callable[[Rows, Any], list[tuple[Any, ...]]]:
    def expect(before: Rows, answer: Any = None) -> list[tuple[Any, ...]]:
        versions = sorted(key[1] for key in before["prompts"] if key[0] == PROMPT_ID)
        active = [
            key for key, row in before["prompts"].items() if key[0] == PROMPT_ID and row["active"]
        ]
        assert len(active) == 1
        new = versions[-1] + 1
        return [
            ("changed", "prompts", active[0], {"active": (1, 0)}),
            (
                "added",
                "prompts",
                (PROMPT_ID, new),
                {
                    "id": PROMPT_ID,
                    "module": "a",
                    "version": new,
                    "text": text,
                    "hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                    "active": 1,
                    "created_at": now,
                },
            ),
        ]

    return expect


def _prompt_switched(to_version: int) -> Callable[[Rows, Any], list[tuple[Any, ...]]]:
    def expect(before: Rows, answer: Any = None) -> list[tuple[Any, ...]]:
        active = [
            key for key, row in before["prompts"].items() if key[0] == PROMPT_ID and row["active"]
        ]
        assert len(active) == 1 and active[0][1] != to_version
        return sorted(
            [
                ("changed", "prompts", active[0], {"active": (1, 0)}),
                ("changed", "prompts", (PROMPT_ID, to_version), {"active": (0, 1)}),
            ],
            key=lambda change: repr(change[2]),
        )

    return expect


# --- Order 46: the cases of the curated routes -------------------------------------------------
#
# The host assigns the ids, so each expectation is a function of the **answer**
# too. It takes ids from the answer and nothing else: every text, label, flag
# and time stamp it expects comes from the case. An answer that lied about a
# text could not make the expectation follow it.

A_CURATED_SHEET: dict[str, Any] = {
    "title": "Kurs 11b — Blatt 4, 'Wurzeln'",
    "subexercises": [
        {
            "label": "a",
            "subexerciseMd": "Solve $x^2 = 16$.\r\nGive both roots.",
            "solutionMd": "## Solution\n$x = \\pm 4$ — Ünïcödé, 'quotes'.",
            "symbolClasses": ["gleichungen-und-ungleichungen"],
            "symbolClassesLocked": True,
        },
        {
            "label": "b",
            "subexerciseMd": "Simplify $\\sqrt{50}$.",
            "solutionMd": "$5\\sqrt{2}$",
            "symbolClasses": [],
        },
    ],
}

ROLL_BACK_SUBEXERCISE = "sub_case_rb"
LATCH_SUBEXERCISE = "sub_case_latch"
CASE_PACKAGE = "case-package"
TEACHERS_TEXT = "THE TEACHER'S WORD: $x = 3$."


def _ordered(changes: list[tuple[Any, ...]]) -> list[tuple[Any, ...]]:
    """The order `row_changes` reports in: by table, then by the key's `repr`."""
    return sorted(changes, key=lambda change: (change[1], repr(change[2])))


def _sheet_rows(
    described: dict[str, Any], answered: dict[str, Any], now: str
) -> list[tuple[Any, ...]]:
    """The rows one curated sheet must have become — three tables, and no `runs`."""
    import json as _json

    exercise_id = answered["exerciseId"]
    rows: list[tuple[Any, ...]] = [
        (
            "added",
            "exercises",
            (exercise_id,),
            {
                "id": exercise_id,
                "user_id": None,
                # The bare title since order 54a — no prefix marks the sheet.
                "source_file": described["title"],
                "created_at": now,
                "curated": 1,
                # Since order 54 (migration step 8): the sheet names how it came
                # in. The curated writer says `curated` itself — the column's
                # default would read `upload` for a sheet no file went into.
                "origin": "curated",
            },
        )
    ]
    assert len(answered["subexercises"]) == len(described["subexercises"])
    pairs = zip(described["subexercises"], answered["subexercises"], strict=True)
    for ordinal, (part, ids) in enumerate(pairs, start=1):
        rows.append(
            (
                "added",
                "subexercises",
                (ids["subexerciseId"],),
                {
                    "id": ids["subexerciseId"],
                    "exercise_id": exercise_id,
                    "ordinal": ordinal,
                    "label": part["label"],
                    "subexercise_md": part["subexerciseMd"],
                    "ambiguity": None,
                    "symbol_classes": _json.dumps(part["symbolClasses"]),
                    "sol_counter": 1,
                    "created_at": now,
                    "symbol_classes_locked": int(part.get("symbolClassesLocked", False)),
                    # Since order 49 (migration step 10): a class list written
                    # now names classes of the current vocabulary. The curated
                    # writer does not say so — the column's default does.
                    "symbol_class_vocabulary": 2,
                },
            )
        )
        rows.append(
            (
                "added",
                "solutions",
                (ids["solutionId"],),
                {
                    "id": ids["solutionId"],
                    "subexercise_id": ids["subexerciseId"],
                    "version": 1,
                    "solution_md": part["solutionMd"],
                    "solution_json": None,
                    "origin": "curated",
                    "created_at": now,
                    # Migration step 12 (order W1-02): set for agent saves only.
                    "sub_conversation_id": None,
                },
            )
        )
    return rows


def _sheet_created(described: dict[str, Any], now: str) -> Callable[[Rows, Any], list[Any]]:
    def expect(before: Rows, answer: Any) -> list[tuple[Any, ...]]:
        del before
        return _ordered(_sheet_rows(described, answer, now))

    return expect


def _lay_down(app: Any, exercise_id: str, subexercise_id: str, *, revised: bool) -> None:
    """A curated subexercise — and, where asked, a model revision on top of it."""
    from app.storage.inhalte import CuratedPart, CuratedSheet, Inhalte

    inhalte = Inhalte(app.state.datenbank)
    inhalte.create_curated_exercises(
        [
            CuratedSheet(
                exercise_id=exercise_id,
                source_file=exercise_id,
                parts=(
                    CuratedPart(
                        subexercise_id=subexercise_id,
                        solution_id=f"sol_{subexercise_id}",
                        label="a",
                        subexercise_md="Solve $x - 3 = 0$.",
                        solution_md=TEACHERS_TEXT,
                        symbol_classes=("zahlen-und-rechenoperationen",),
                    ),
                ),
            )
        ],
        jetzt=app.state.clock.now(),
    )
    if revised:
        # Module C wrote such revisions until it was removed; the rows stay, and
        # the way back has to handle them.
        from tests.oracle import builders

        builders.lege_alte_loesung_an(
            app.state.datenbank,
            loesung_id=f"sol_{subexercise_id}_model",
            teilaufgabe_id=subexercise_id,
            solution_md="A MODEL'S REVISION: $x = 3$, shown differently.",
            origin="reconsult",
            jetzt=app.state.clock.now(),
        )


def _rolled_back(now: str) -> Callable[[Rows, Any], list[Any]]:
    def expect(before: Rows, answer: Any) -> list[tuple[Any, ...]]:
        chain = sorted(
            (row["version"], row["origin"])
            for row in before["solutions"].values()
            if row["subexercise_id"] == ROLL_BACK_SUBEXERCISE
        )
        assert chain == [(1, "curated"), (2, "reconsult")]
        return _ordered(
            [
                (
                    "added",
                    "solutions",
                    (answer["solutionId"],),
                    {
                        "id": answer["solutionId"],
                        "subexercise_id": ROLL_BACK_SUBEXERCISE,
                        "version": 3,
                        "solution_md": TEACHERS_TEXT,
                        "solution_json": None,
                        "origin": "curated",
                        "created_at": now,
                        "sub_conversation_id": None,
                    },
                ),
                ("changed", "subexercises", (ROLL_BACK_SUBEXERCISE,), {"sol_counter": (2, 3)}),
            ]
        )

    return expect


def _export_the_case_package(app: Any) -> None:
    """Two sheets laid down and written as files — **before** the snapshot. The
    export moves no row (`test_admin_reads_only` holds it to that).
    """
    from app.admin import curated

    curated.create_sheet(
        app.state.datenbank,
        app.state.id_factory,
        title="Paketblatt",
        parts=[
            {
                "label": "1",
                "subexercise_md": "Expand $(a+b)^2$.",
                "solution_md": "$a^2 + 2ab + b^2$",
                "symbol_classes": ("gleichungen-und-ungleichungen",),
                "symbol_classes_locked": True,
            }
        ],
        jetzt=app.state.clock.now(),
    )
    curated.export_package(app.state.datenbank, CASE_PACKAGE)


def _package_imported(now: str) -> Callable[[Rows, Any], list[Any]]:
    def expect(before: Rows, answer: Any) -> list[tuple[Any, ...]]:
        """Every curated sheet that stood there comes a second time — new ids, the
        same texts —, the oldest first, and **no row that stood there moves**.
        """
        standing = [row for row in before["exercises"].values() if row["curated"]]
        assert len(standing) >= 3 and len(answer["sheets"]) == len(standing)
        rows: list[tuple[Any, ...]] = []
        for old, new in zip(standing, answer["sheets"], strict=True):
            parts = sorted(
                (row for row in before["subexercises"].values() if row["exercise_id"] == old["id"]),
                key=lambda row: row["ordinal"],
            )
            described = {
                "title": old["source_file"],
                "subexercises": [
                    {
                        "label": part["label"],
                        "subexerciseMd": part["subexercise_md"],
                        "solutionMd": max(
                            (
                                row
                                for row in before["solutions"].values()
                                if row["subexercise_id"] == part["id"]
                                and row["origin"] == "curated"
                            ),
                            key=lambda row: row["version"],
                        )["solution_md"],
                        "symbolClasses": __import__("json").loads(part["symbol_classes"]),
                        "symbolClassesLocked": bool(part["symbol_classes_locked"]),
                    }
                    for part in parts
                ],
            }
            rows += _sheet_rows(described, new, now)
        return _ordered(rows)

    return expect


def curated_cases(now: str) -> list[SettingCase]:
    """The four curated routes — **in this order**: the import expects the sheets
    the cases before it laid down.
    """
    return [
        SettingCase(
            "a curated sheet: three tables, ids from the host",
            CURATED_CREATE_PATH,
            A_CURATED_SHEET,
            _sheet_created(A_CURATED_SHEET, now),
        ),
        SettingCase(
            "back to the teacher's version — a new row, none removed",
            CURATED_ROLL_BACK_PATH,
            {"subexerciseId": ROLL_BACK_SUBEXERCISE, "version": 1},
            _rolled_back(now),
            prepare=lambda app: _lay_down(app, "ex_case_rb", ROLL_BACK_SUBEXERCISE, revised=True),
        ),
        SettingCase(
            "the latch of one subexercise",
            CURATED_SET_LATCH_PATH,
            {"subexerciseId": LATCH_SUBEXERCISE, "locked": True},
            lambda before, answer: [
                ("changed", "subexercises", (LATCH_SUBEXERCISE,), {"symbol_classes_locked": (0, 1)})
            ],
            prepare=lambda app: _lay_down(app, "ex_case_latch", LATCH_SUBEXERCISE, revised=False),
        ),
        SettingCase(
            "a course package: every sheet, one transaction",
            COURSE_PACKAGE_IMPORT_PATH,
            {"name": CASE_PACKAGE},
            _package_imported(now),
            prepare=_export_the_case_package,
        ),
    ]


def symbol_cases(now: str) -> list[SettingCase]:
    """Order 49: one symbol changed in each of the three ways there are — a
    label, an assignment, a card. **Three different symbols**, read from the
    delivery, so that each case moves exactly what it says: the mark
    `edited_at` is set once per symbol.

    Every expected value comes from the delivery and from the case — the card
    of the third case is the delivered card with the summary exchanged, not what
    the host's composer returns.
    """
    files = documents()
    held = facts(files)
    fallback = held.fallback_locale
    relabelled, moved, rewritten = held.symbol_ids[0], held.symbol_ids[1], held.symbol_ids[2]
    assert relabelled == SYMBOL_ID

    label = dict(symbol_record(files, relabelled)["label"])
    new_label = {**label, fallback: label[fallback] + " (console)"}

    carried = list(symbol_record(files, moved)["class_ids"])
    old_stage = next(name for name in carried if name in held.stages)
    new_stage = next(name for name in held.stages if name != old_stage)
    new_topic = next(name for name in held.topics if name not in carried)
    others = [name for name in carried if name != old_stage]

    card = symbol_record(files, rewritten)
    old_content = card["explanation_content"][fallback]
    new_content = copy.deepcopy(old_content)
    new_content["summary"] = "A summary typed in the console."
    old_card = card["explanation"][fallback]
    new_card = old_card.replace(f"**{old_content['summary']}**", f"**{new_content['summary']}**")
    assert new_card != old_card and old_card.count(f"**{old_content['summary']}**") == 1

    def marked(before: Rows, symbol_id: str, more: dict[str, Any]) -> tuple[Any, ...]:
        old = before["symbols"][(symbol_id,)]
        return ("changed", "symbols", (symbol_id,), {**more, "edited_at": (old["edited_at"], now)})

    def label_changed(before: Rows, answer: Any = None) -> list[tuple[Any, ...]]:
        old = before["symbols"][(relabelled,)]["label"]
        return [
            marked(before, relabelled, {"label": (old, json.dumps(new_label, ensure_ascii=False))})
        ]

    def classes_changed(before: Rows, answer: Any = None) -> list[tuple[Any, ...]]:
        return [
            (
                "added",
                "symbol_class_members",
                (moved, new_topic),
                {
                    "symbol_id": moved,
                    "class_id": new_topic,
                    "class_axis": "fach",
                    # What is new comes last; the stage stays where it stood.
                    "position": len(carried),
                },
            ),
            marked(before, moved, {"stage_class_id": (old_stage, new_stage)}),
        ]

    def card_changed(before: Rows, answer: Any = None) -> list[tuple[Any, ...]]:
        old = before["symbol_explanations"][(rewritten, fallback)]
        return [
            (
                "changed",
                "symbol_explanations",
                (rewritten, fallback),
                {
                    "markdown": (old["markdown"], new_card),
                    "content": (old["content"], json.dumps(new_content, ensure_ascii=False)),
                },
            ),
            marked(before, rewritten, {}),
        ]

    return [
        SettingCase(
            "the label of a symbol, in one language",
            SYMBOL_SET_PATH,
            {"symbolId": relabelled, "label": new_label},
            label_changed,
        ),
        SettingCase(
            "a symbol gets another stage and a further topic",
            SYMBOL_SET_PATH,
            {"symbolId": moved, "classIds": [*others, new_topic], "stageClassId": new_stage},
            classes_changed,
        ),
        SettingCase(
            "the card of a symbol in one language — the host composes the Markdown",
            SYMBOL_SET_PATH,
            {"symbolId": rewritten, "texts": {fallback: {"content": new_content}}},
            card_changed,
        ),
        SettingCase(
            "a change that moves nothing writes nothing — not even the mark",
            SYMBOL_SET_PATH,
            {
                "symbolId": held.symbol_ids[3],
                "label": symbol_record(files, held.symbol_ids[3])["label"],
            },
            lambda before, answer: [],
        ),
    ]


def setting_cases(now: str) -> list[SettingCase]:
    """Every setting route, driven the way it is meant to be — **in this order**:
    the way back needs a version to come back from, the removal a key to remove.
    """
    return [
        SettingCase(
            "the base symbols: two of the catalog",
            CONFIGURATION_SET_PATH,
            {
                "key": "symbols.base_symbols",
                "value": ",".join(facts().symbol_ids[:2]),
            },
            _config_changed("symbols.base_symbols", ",".join(facts().symbol_ids[:2]), now),
        ),
        SettingCase(
            "a row read per request",
            CONFIGURATION_SET_PATH,
            {"key": "exercise_list.max_entries", "value": "40"},
            _config_changed("exercise_list.max_entries", "40", now),
        ),
        SettingCase(
            "a row of the time ladder, inside the ladder",
            CONFIGURATION_SET_PATH,
            {"key": "oracle.timeout_seconds", "value": "60"},
            _config_changed("oracle.timeout_seconds", "60", now),
        ),
        SettingCase(
            "a text row with a pattern",
            CONFIGURATION_SET_PATH,
            {"key": "instance.label", "value": "Kurs 11b, Analysis"},
            _config_changed("instance.label", "Kurs 11b, Analysis", now),
        ),
        SettingCase(
            "two rows are missing after an update",
            CONFIGURATION_CREATE_MISSING_PATH,
            {},
            _rows_added(("exercise_list.max_entries", "cli.default_user_id"), now),
            prepare=_drop_two_rows,
        ),
        SettingCase(
            "no row is missing",
            CONFIGURATION_CREATE_MISSING_PATH,
            {},
            lambda before, answer: [],
        ),
        SettingCase(
            "a new prompt version",
            PROMPT_NEW_VERSION_PATH,
            {"promptId": PROMPT_ID, "text": NEW_PROMPT},
            _prompt_inserted(NEW_PROMPT, now),
        ),
        SettingCase(
            "back to the version before",
            PROMPT_ACTIVATE_PATH,
            {"promptId": PROMPT_ID, "version": 1},
            _prompt_switched(1),
        ),
        SettingCase(
            "a key is entered",
            KEY_SET_PATH,
            {"name": "TIH_AGENT_SECRET", "value": A_SECRET},
            lambda before, answer: [
                (
                    "added",
                    "secrets",
                    ("TIH_AGENT_SECRET",),
                    {"name": "TIH_AGENT_SECRET", "value": A_SECRET, "updated_at": now},
                )
            ],
        ),
        SettingCase(
            "the key is taken out again",
            KEY_REMOVE_PATH,
            {"name": "TIH_AGENT_SECRET"},
            lambda before, answer: [
                (
                    "removed",
                    "secrets",
                    ("TIH_AGENT_SECRET",),
                    before["secrets"][("TIH_AGENT_SECRET",)],
                )
            ],
        ),
        *curated_cases(now),
        *symbol_cases(now),
    ]


async def assert_every_setting_route_is_exact(app: Any, clock: FixedClock) -> dict[str, int]:
    """Drives every case and demands, per case:

    * the route answers `200`;
    * **the tables** that changed are among the ones its entry names (criterion 2);
    * **every row that moved** is exactly the expected one (criterion 3) — an
      equality on the full list of row changes over *all* tables.

    And for the set: every route of `SETTING_ROUTES` has at least one case. A
    route nobody drives is a route nobody checks. Returns the cases per route.
    """
    clock.advance(90.0)  # so that a time stamp that is written is a time stamp that moves
    cases = setting_cases(clock.now().isoformat())
    driven: dict[str, int] = {}
    for case in cases:
        assert case.template in SETTING_ROUTES, case.template
        if case.prepare is not None:
            case.prepare(app)
        before = all_rows(app.state.datenbank)
        answer = await post(app, case.template, case.body)
        assert answer.status_code == 200, (case.label, answer.status_code, answer.text[:300])
        changes = row_changes(before, all_rows(app.state.datenbank))

        touched = sorted({change[1] for change in changes})
        outside = sorted(set(touched) - set(SETTING_ROUTES[case.template].tables))
        assert not outside, (
            f"{case.template} ({case.label}) changed tables its entry in SETTING_ROUTES does "
            f"not name: {outside}. Named are: {sorted(SETTING_ROUTES[case.template].tables)}."
        )
        expected = case.expect(before, answer.json())
        assert changes == expected, (
            f"{case.template} ({case.label}) did not make exactly the expected change. "
            f"Moved: {_short(changes)}. Expected: {_short(expected)}."
        )
        driven[case.template] = driven.get(case.template, 0) + 1

    undriven = sorted(set(SETTING_ROUTES) - set(driven))
    assert not undriven, (
        f"{undriven} stand in SETTING_ROUTES, and this file does not know how to drive them "
        f"(setting_cases). An entry nobody drives is an entry nobody checks."
    )
    return driven


def _short(changes: list[tuple[Any, ...]]) -> list[tuple[Any, ...]]:
    """The changes without long texts and without a key value — for a message."""
    shown: list[tuple[Any, ...]] = []
    for kind, table, key, detail in changes:
        if table == "secrets":
            detail = sorted(detail)
        elif kind != "changed":
            detail = {name: value for name, value in detail.items() if name != "text"}
        shown.append((kind, table, key, detail))
    return shown


class TestEverySettingRouteIsExact:
    async def test_the_tables_and_exactly_the_expected_change(
        self, built: Any, clock: FixedClock
    ) -> None:
        driven = await assert_every_setting_route_is_exact(built, clock)

        assert set(driven) == (
            THE_SETTING_ROUTES | THE_CURATED_SETTING_ROUTES | THE_SYMBOL_SETTING_ROUTES
        )
        # Four rows since order 49: the base symbols are a row with a rule over
        # the catalog behind it.
        assert (
            driven[CONFIGURATION_SET_PATH] == 4 and driven[CONFIGURATION_CREATE_MISSING_PATH] == 2
        )
        # A label, an assignment, a card — and a change that moves nothing.
        assert driven[SYMBOL_SET_PATH] == 4

    async def test_what_was_set_is_what_the_checked_reader_reads(self, built: Any) -> None:
        """Value X set → the row carries X — asked of the reader the host uses."""
        answer = await post(
            built, CONFIGURATION_SET_PATH, {"key": "max_provider_runs_per_window", "value": "40"}
        )

        assert answer.status_code == 200 and answer.json()["accepted"] is True
        assert Konfiguration(built.state.datenbank).ganzzahl("max_provider_runs_per_window") == 40

    async def test_the_console_and_the_command_line_leave_the_same_row(
        self, built: Any, eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        """`ADMIN-KONSOLE-UND-INSTANZEN` §9: the same action once through the
        console, once through the command line — the same row, time stamp aside.
        """
        import shutil

        from tools.datenbank.__main__ import main as datenbank_cli

        twin = tmp_path / "twin.sqlite3"
        shutil.copy(eingerichteter_pfad, twin)

        assert (
            await post(
                built, CONFIGURATION_SET_PATH, {"key": "rate_limit_user_requests", "value": "30"}
            )
        ).status_code == 200
        lines: list[str] = []
        code = datenbank_cli(
            [
                "--pfad",
                str(twin),
                "konfiguration-setzen",
                "--key",
                "rate_limit_user_requests",
                "--wert",
                "30",
            ],
            schreiben=lines.append,
        )

        from app.storage.datenbank import verbinde

        with verbinde(twin, anlegen=False) as other:
            through_cli = all_rows(other)["config"]
        through_console = all_rows(built.state.datenbank)["config"]
        assert code == 0

        def without_time(rows: dict[tuple[Any, ...], dict[str, Any]]) -> dict[Any, Any]:
            return {
                key: {name: value for name, value in row.items() if name != "updated_at"}
                for key, row in rows.items()
            }

        assert without_time(through_console) == without_time(through_cli)
        assert through_console[("rate_limit_user_requests",)]["value"] == "30"


# --- Criterion 4: a refused value changes nothing ----------------------------------------------


def values_outside(bestand: Zeilenbestand) -> list[str]:
    """One value **below** and one **above** the range of a row — derived from
    the row, for every kind of row there is.
    """
    if bestand.ist_aufzaehlung:
        return ["", "neither-" + bestand.vokabular[0]]
    assert bestand.minimum is not None and bestand.maximum is not None, bestand.key
    if bestand.value_type == "int":
        return [str(int(bestand.minimum) - 1), str(int(bestand.maximum) + 1)]
    if bestand.value_type == "float":
        return [repr(bestand.minimum / 2), repr(bestand.maximum + 1)]
    below = ["x" * (int(bestand.minimum) - 1)] if bestand.minimum >= 1 else []
    if not below and bestand.muster is not None:
        # Since order 54: a row that may be empty ("not set") has no value below
        # its length range — its second way out of its range is its **form**. A
        # blank breaks the pattern of every such row there is; the `assert` says
        # so instead of assuming it for the next one.
        broken = "x x"
        assert re.fullmatch(bestand.muster, broken) is None, bestand.key
        below = [broken]
    return [*below, "x" * (int(bestand.maximum) + 1)]


async def assert_a_refused_value_changes_nothing(app: Any, key: str, value: str) -> str:
    """The console turns the value away **loudly**, and the fingerprint of the
    database is identical afterwards. Returns the reason code of the refusal.
    """
    before, counts = database_fingerprint(app.state.datenbank)
    assert counts["config"] >= ROWS_AT_LEAST
    answer = await post(app, CONFIGURATION_SET_PATH, {"key": key, "value": value})
    after, _ = database_fingerprint(app.state.datenbank)

    assert answer.status_code == 422, (key, value, answer.status_code, answer.text[:200])
    details = answer.json()["error"]["details"]
    assert details["findings"], (key, value)
    assert before == after, (
        f"config row {key!r}: the value {value!r} was refused ({details['reason']}) and the "
        f"database changed anyway. A refused value changes nothing — not the row, not its "
        f"time stamp, not half of it."
    )
    return str(details["reason"])


class TestARefusedValueChangesNothing:
    async def test_for_every_row_a_value_above_and_one_below(self, built: Any) -> None:
        """**Every** row of the table, derived from `ZEILEN` — not a list of
        examples. For a row the console does not set, a value *inside* its range
        is driven too: it is refused for being that row.
        """
        refused: dict[str, list[str]] = {}
        for key, bestand in sorted(ZEILEN.items()):
            probes = values_outside(bestand)
            if key in setting.NOT_SETTABLE:
                probes = [*probes, bestand.vorgabe or "claude-exact-id-1"]
            for value in probes:
                reason = await assert_a_refused_value_changes_nothing(built, key, value)
                expected = (
                    "row_not_settable_here" if key in setting.NOT_SETTABLE else "value_refused"
                )
                assert reason == expected, (key, value, reason)
                refused.setdefault(key, []).append(value)

        assert set(refused) == set(ZEILEN) and len(refused) >= ROWS_AT_LEAST
        assert sum(len(values) for values in refused.values()) >= REFUSALS_AT_LEAST
        # Above AND below, for every row that has a below.
        one_sided = sorted(key for key, values in refused.items() if len(values) < 2)
        assert one_sided == [], one_sided

    @pytest.mark.parametrize("key_and_value", COMPOSITE_BREAKERS)
    async def test_a_value_inside_its_range_that_breaks_a_rule_over_several_rows(
        self, built: Any, key_and_value: tuple[str, str]
    ) -> None:
        """Order 45 §3: the time ladder is a composite, not a single value.
        Whoever sets one of its numbers learns **before** the write whether it
        still holds — in the words of the check the host starts with.
        """
        key, value = key_and_value
        assert Konfiguration(built.state.datenbank).lies(key) is not None
        konfiguration_storage.CandidateConfiguration(built.state.datenbank, key, value).lies(key)

        reason = await assert_a_refused_value_changes_nothing(built, key, value)

        assert reason == "value_refused"

    async def test_the_rows_of_the_reply_wait_are_set_like_any_row(self, built: Any) -> None:
        """Two values that broke the ladder until modules B and C were removed —
        a wait of rule Z below the route limit, an allowance that pushed the long
        poll past the tool window — are taken now: the two rows only give the
        voice mode's reply wait, held by their ranges and the order of their sum
        (100 + 15, then 100 + 60: inside 30 to 300 s).
        """
        for key, value in (("solution_wait_seconds", "100"), ("long_poll_zuschlag_seconds", "60")):
            answer = await post(built, CONFIGURATION_SET_PATH, {"key": key, "value": value})

            assert answer.status_code == 200, answer.text[:300]
            assert Konfiguration(built.state.datenbank).zahl(key) == float(value)

    @pytest.mark.parametrize("value", NOT_A_NUMBER)
    async def test_what_is_no_number_is_no_value_of_a_number_row(
        self, built: Any, value: str
    ) -> None:
        # Two number rows that exist — a float and an int. Until step 13 the int
        # was `max_concurrent_long_polls`; a row that is gone would be refused as
        # unknown, and the test would hold without its subject.
        assert {"solution_retry_after_seconds", "rate_limit_user_requests"} <= set(ZEILEN)
        await assert_a_refused_value_changes_nothing(built, "solution_retry_after_seconds", value)
        await assert_a_refused_value_changes_nothing(built, "rate_limit_user_requests", value)

    async def test_a_row_that_does_not_exist_is_refused_and_not_created(self, built: Any) -> None:
        reason = await assert_a_refused_value_changes_nothing(built, "no.such_row", "1")

        assert reason == "value_refused"

    async def test_the_preview_is_the_behaviour(self, built: Any) -> None:
        """`POST …/configuration/check` answers what `…/set` will do — for every
        row, for a value outside and for its default. One function decides both
        (`judge_candidate`); this holds that nobody gave the preview a second one.
        """
        compared = 0
        for key, bestand in sorted(ZEILEN.items()):
            for value in (*values_outside(bestand), bestand.vorgabe):
                preview = (
                    await post(built, CONFIGURATION_CHECK_PATH, {"key": key, "value": value})
                ).json()
                done = await post(built, CONFIGURATION_SET_PATH, {"key": key, "value": value})
                assert preview["accepted"] is (done.status_code == 200), (key, value, preview)
                compared += 1

        assert compared >= 3 * 20

    async def test_a_table_broken_outside_the_console_can_be_repaired_step_by_step(
        self, built: Any
    ) -> None:
        """The rule for composites is "holds now and would not hold then" — not
        "does not hold then". With the second one, a ladder the command line broke
        in two places could not be repaired through the console at all.

        Both numbers of module A's chain are wrong here: the route limit far
        below, the provider run far above. Until modules B and C were removed the
        route limit stood above the wait of rule Z instead (250 s).
        """
        from tests.conftest import JETZT

        setze(built.state.datenbank, "request_timeout_seconds", "60", jetzt=JETZT)
        setze(built.state.datenbank, "oracle.timeout_seconds", "130", jetzt=JETZT)
        assert setting.next_start(built.state.datenbank)["holds"] is False

        first = await post(
            built, CONFIGURATION_SET_PATH, {"key": "oracle.timeout_seconds", "value": "75"}
        )
        second = await post(
            built, CONFIGURATION_SET_PATH, {"key": "request_timeout_seconds", "value": "180"}
        )

        assert first.status_code == 200 and first.json()["unresolved"], first.text
        assert first.json()["nextStart"]["holds"] is False
        assert second.status_code == 200 and second.json()["unresolved"] == []
        assert second.json()["nextStart"] == {"holds": True, "findings": []}

    async def test_the_console_says_when_a_changed_row_takes_effect(self, built: Any) -> None:
        """Order 45 §3: "erst beim nächsten Start … wo das so ist" — and where it
        is not. Both halves are held against the running host, not against the
        register.
        """
        ladder_before = built.state.zeitstaffel.routengrenze_sekunden
        ladder = await post(
            built, CONFIGURATION_SET_PATH, {"key": "request_timeout_seconds", "value": "170"}
        )
        listed = await post(
            built, CONFIGURATION_SET_PATH, {"key": "exercise_list.max_entries", "value": "1"}
        )

        assert ladder.json()["takesEffect"] == "once_per_process"
        assert built.state.zeitstaffel.routengrenze_sekunden == ladder_before != 170.0
        assert listed.json()["takesEffect"] == "per_request"
        from app.oracle.composition import get_oracle_module

        assert len(get_oracle_module(built).liste().exercises) <= 1

    async def test_the_retry_hint_of_get_solution_takes_effect_at_the_next_request(
        self, built: Any
    ) -> None:
        """`solution_retry_after_seconds` is read at every request since
        `get-solution` only reads the store. The console says so, and the running
        host answers the next request with the new value — no restart."""
        from app.core.middleware import AGENT_SECRET_HEADER
        from tests.admin_support import OPEN_SUBEXERCISE, add_open_and_blocked, outer_door
        from tests.conftest import TEST_AGENT_SECRET

        add_open_and_blocked(built)
        answer = await post(
            built, CONFIGURATION_SET_PATH, {"key": "solution_retry_after_seconds", "value": "7"}
        )
        async with outer_door(built) as client:
            pending = await client.get(
                f"/get-solution/{OPEN_SUBEXERCISE}",
                headers={AGENT_SECRET_HEADER: TEST_AGENT_SECRET},
            )

        assert answer.json()["takesEffect"] == "per_request"
        assert pending.json() == {
            "subexerciseId": OPEN_SUBEXERCISE,
            "status": "pending",
            "retryAfterSeconds": 7.0,
        }

    @pytest.mark.parametrize(("key", "value"), sorted(REPLY_WAIT_VALUES_SET_IN_THE_CONSOLE.items()))
    async def test_the_two_rows_of_the_reply_wait_take_effect_at_the_next_request(
        self, built: Any, key: str, value: str
    ) -> None:
        """Since modules B and C were removed their one reader is the tutor's
        access, at every request (`app/oracle/tutor_voice.py`, `REPLY_WAIT_ROWS`;
        the running host is held in `tests/integration/test_tutor_reply_wait.py`).
        The console says so, and the manual's table of §9.6 names both rows on
        the line of the rows read at every request."""
        from app.oracle.tutor_voice import REPLY_WAIT_ROWS
        from tests.baum import BAUM

        answer = await post(built, CONFIGURATION_SET_PATH, {"key": key, "value": value})
        immediate = [
            line
            for line in (BAUM / "docs" / "betrieb.md").read_text(encoding="utf-8").splitlines()
            if line.startswith("| *wirkt sofort* |")
        ]

        assert len(REPLY_WAIT_VALUES_SET_IN_THE_CONSOLE) == 2
        assert set(REPLY_WAIT_VALUES_SET_IN_THE_CONSOLE) == set(REPLY_WAIT_ROWS)
        assert answer.status_code == 200, answer.text[:300]
        assert answer.json()["takesEffect"] == "per_request"
        assert setting.TAKES_EFFECT[key] == "per_request"
        assert len(immediate) == 1 and f"`{key}`" in immediate[0]


# --- The counter-probes, standing -----------------------------------------------------------------


class TestCounterProbes:
    """Each breaks the way in — and the check above has to turn red."""

    async def test_a_route_that_names_config_and_touches_a_second_table_is_found(
        self, built: Any, clock: FixedClock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """**Criterion 2.** `…/configuration/set` names `config` alone."""
        real = setting.set_checked

        def also_writes_users(datenbank: Any, key: str, wert: str, **more: Any) -> Any:
            datenbank.ausfuehren(
                "INSERT INTO users (id, label, created_at) VALUES ('planted', 'x', '2026-09-21')"
            )
            return real(datenbank, key, wert, **more)

        monkeypatch.setattr(setting, "set_checked", also_writes_users)

        with pytest.raises(
            AssertionError, match=r"configuration/set .* changed tables .* \['users'\]"
        ):
            await assert_every_setting_route_is_exact(built, clock)

    async def test_a_route_that_touches_a_second_row_of_its_own_table_is_found(
        self, built: Any, clock: FixedClock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """**Criterion 3.** The table is the right one — the row is one too many.
        A check on tables alone stays green here.
        """
        real = setting.set_checked

        def also_touches_a_neighbour(datenbank: Any, key: str, wert: str, **more: Any) -> Any:
            datenbank.ausfuehren(
                "UPDATE config SET updated_at = '1999-01-01' WHERE key = 'instance.id'"
            )
            return real(datenbank, key, wert, **more)

        monkeypatch.setattr(setting, "set_checked", also_touches_a_neighbour)

        with pytest.raises(AssertionError, match=r"did not make exactly the expected change"):
            await assert_every_setting_route_is_exact(built, clock)

    async def test_writing_first_and_checking_afterwards_is_found(
        self, built: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """**Criterion 4.** The order of the command line — write, then read
        back — in the console's way in: the refusal is as loud as before, and the
        refused value stands in the table.
        """

        def writes_first(datenbank: Any, key: str, wert: str, *, jetzt: Any, **more: Any) -> Any:
            setze(datenbank, key, wert, jetzt=jetzt)
            verdict = konfiguration_storage.judge_candidate(datenbank, key, wert, **more)
            if not verdict.accepted:
                raise konfiguration_storage.ConfigurationRefusedError(verdict)
            return verdict

        monkeypatch.setattr(setting, "set_checked", writes_first)

        with pytest.raises(
            AssertionError, match=r"was refused .* and the\s+database changed anyway"
        ):
            await assert_a_refused_value_changes_nothing(built, "exercise_list.max_entries", "0")

    async def test_a_setting_route_nobody_drives_is_no_silent_pass(
        self, built: Any, clock: FixedClock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.admin.router import WritingRoute

        monkeypatch.setitem(
            SETTING_ROUTES,
            PROMPTS_PATH,
            WritingRoute(reason="planted", tables=frozenset({"prompts"})),
        )

        with pytest.raises(AssertionError, match=r"does not know how to drive them"):
            await assert_every_setting_route_is_exact(built, clock)

    def test_a_route_in_both_lists_stops_the_start(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from app.admin.router import AdminRealmError, checked_writing_routes

        monkeypatch.setitem(RUNNING_ROUTES, KEY_SET_PATH, SETTING_ROUTES[KEY_SET_PATH])

        with pytest.raises(AdminRealmError, match="RUNNING_ROUTES and in SETTING_ROUTES"):
            checked_writing_routes()


# --- Criterion 5: `init` is not reachable ---------------------------------------------------


def string_constants(source: str) -> list[str]:
    """Every string constant of a source that is no docstring."""
    tree = ast.parse(source)
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    ]


def command_names() -> set[str]:
    """The commands of `python -m tools.datenbank` — read off its parser."""
    import argparse

    from tools.datenbank.__main__ import baue_parser

    actions = [
        action
        for action in baue_parser()._actions
        if isinstance(action, argparse._SubParsersAction)
    ]
    assert len(actions) == 1
    return set(actions[0].choices)


class TestInitIsNotReachable:
    def test_no_route_is_called_like_a_command_that_plays_files_back(
        self, built_paths: set[str]
    ) -> None:
        """Since order 46 one route **is** called like that, and says so:
        `THE_ROUTES_THAT_PLAY_FILES_IN`, an equality. It plays the files of a
        course package in. It was not renamed to get past this check — a synonym
        would have kept the check green over exactly the kind of route it looks
        for. What holds that route instead is what it *does*: the next test.
        """
        dangerous = {"init", "import", "migrier", "migrat"}

        assert len(built_paths) >= 36
        named_like_it = {
            path for path in built_paths if any(word in path.lower() for word in dangerous)
        }
        assert named_like_it == THE_ROUTES_THAT_PLAY_FILES_IN

    async def test_the_package_import_adds_and_never_changes_what_is_there(
        self, built: Any, clock: FixedClock
    ) -> None:
        """What made `init` dangerous is that it puts a file's version **back
        over** what was tuned in operation. The package import cannot: it lays
        new sheets down and touches no row that stood there — not a sheet of the
        same title, not a version, not a prompt, not a config row. Driven twice:
        the second import of the same package lays its sheets down *again* and
        still changes nothing that stood there.
        """
        _export_the_case_package(built)
        clock.advance(30.0)
        seen: list[int] = []
        for _ in range(2):
            before = all_rows(built.state.datenbank)
            answer = await post(built, COURSE_PACKAGE_IMPORT_PATH, {"name": CASE_PACKAGE})
            assert answer.status_code == 200, answer.text[:300]
            changes = row_changes(before, all_rows(built.state.datenbank))

            assert changes and {change[0] for change in changes} == {"added"}, _short(changes)
            assert {change[1] for change in changes} == {"exercises", "subexercises", "solutions"}
            seen.append(len(changes))
        # A package is files, written once: the second import lays the same sheets
        # down again — as many rows as the first, and none of the first's moved.
        assert seen[0] == seen[1] >= 3, seen

    def test_the_only_command_the_admin_package_can_name_is_stand(self) -> None:
        """The state view runs the command line itself — with a **fixed**
        argument list. No other file of `app/admin/` holds the name of a command
        as a value it could pass on; `init` is not among what it can say.
        """
        commands = command_names()
        assert {"init", "stand", "prompts-import", "konfiguration-anlegen"} <= commands

        files = [datei for datei in python_dateien("app") if datei.parent.name == "admin"]
        assert len(files) >= 7
        nameable = {
            constant
            for datei in files
            for constant in string_constants(datei.read_text(encoding="utf-8"))
            if constant in commands
        }

        assert nameable == {"stand"}

    def test_the_command_line_is_called_at_one_place_with_a_literal_list(self) -> None:
        """…and that place passes `["--pfad", <the path>, "stand"]`, written out."""
        calls: list[str] = []
        for datei in python_dateien("app"):
            source = datei.read_text(encoding="utf-8")
            if "tools.datenbank" not in source:
                continue
            for node in ast.walk(ast.parse(source)):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "datenbank_cli":
                    calls.append(ast.unparse(node.args[0]))

        assert calls == ["['--pfad', str(datenbank.pfad), 'stand']"]

    @pytest.mark.needs_a_run
    async def test_no_parameter_of_any_route_reaches_it(
        self, built: Any, clock: FixedClock
    ) -> None:
        """**Driven, not read off.** A version tuned in the console is active;
        then every admin route is sent every field someone might hope to reach
        `init` with. The tuned version is still the one that runs.
        """
        tuned = await post(
            built, PROMPT_NEW_VERSION_PATH, {"promptId": PROMPT_ID, "text": NEW_PROMPT}
        )
        assert tuned.status_code == 200 and tuned.json()["inserted"] is True
        prompts_before = all_rows(built.state.datenbank)["prompts"]

        driven = 0
        bodies = {case.template: case.body for case in setting_cases(clock.now().isoformat())}
        async with admin_door(built) as client:
            for request in admin_request_plan(built):
                for extra in INIT_PARAMETERS:
                    if request.method == "GET":
                        query = {name: str(value) for name, value in extra.items()}
                        answer = await client.get(request.path, headers=key_headers(), params=query)
                        assert answer.status_code == 200, (request.label, answer.status_code)
                    else:
                        body = {
                            **(bodies.get(request.template) or request.bodies[0] or {}),
                            **extra,
                        }
                        answer = await client.post(request.path, headers=key_headers(), json=body)
                        assert answer.status_code == 422, (request.label, extra, answer.status_code)
                    driven += 1

        assert driven >= 29 * len(INIT_PARAMETERS)
        assert all_rows(built.state.datenbank)["prompts"] == prompts_before
        assert PromptResolver(built.state.datenbank).fuer_modul("a").text == NEW_PROMPT

    async def test_what_init_would_have_done_is_real(self, built: Any) -> None:
        """The other direction — otherwise the test above shows that nothing
        happens where nothing could. The command line's import of the prompt
        files, the step of `init` the order names, **does** put the file's
        version back over the tuned one.
        """
        from tools.datenbank.__main__ import main as datenbank_cli

        await post(built, PROMPT_NEW_VERSION_PATH, {"promptId": PROMPT_ID, "text": NEW_PROMPT})
        assert PromptResolver(built.state.datenbank).fuer_modul("a").version == 2

        code = datenbank_cli(
            ["--pfad", str(built.state.datenbank.pfad), "prompts-import"],
            schreiben=lambda line: None,
        )

        assert code == 0
        assert PromptResolver(built.state.datenbank).fuer_modul("a").version == 1


@pytest.fixture
def built_paths() -> set[str]:
    from app.admin.router import admin_paths

    return set(admin_paths())


# --- Criterion 6: prompts -------------------------------------------------------------------


class TestPrompts:
    async def test_the_versions_are_shown_with_number_time_and_which_is_active(
        self, built: Any
    ) -> None:
        await post(built, PROMPT_NEW_VERSION_PATH, {"promptId": PROMPT_ID, "text": NEW_PROMPT})
        async with admin_door(built) as client:
            shown = (await client.get(PROMPTS_PATH, headers=key_headers())).json()

        # Module A alone since modules B and C were removed; their old versions
        # are no finding (`tests/storage/test_prompt_module_sets.py`).
        assert [module["module"] for module in shown["modules"]] == ["a"]
        reader = shown["modules"][0]
        assert [(v["version"], v["active"]) for v in reader["versions"]] == [(1, False), (2, True)]
        assert reader["readCheck"] == {"holds": True, "promptId": PROMPT_ID, "version": 2}
        assert {"createdAt", "hash", "characters"} <= set(reader["versions"][0])
        # The list carries no text; the edit field asks for one version.
        assert "text" not in reader["versions"][0] and NEW_PROMPT not in str(shown)

    async def test_a_new_version_is_an_insert_and_goes_in_byte_for_byte(self, built: Any) -> None:
        before = PromptResolver(built.state.datenbank).fassungen(PROMPT_ID)

        answer = await post(
            built, PROMPT_NEW_VERSION_PATH, {"promptId": PROMPT_ID, "text": NEW_PROMPT}
        )
        after = PromptResolver(built.state.datenbank).fassungen(PROMPT_ID)
        async with admin_door(built) as client:
            loaded = (
                await client.get(f"/admin/api/prompts/{PROMPT_ID}/2", headers=key_headers())
            ).json()

        assert answer.json()["inserted"] is True and len(after) == len(before) + 1
        # The old version is untouched — text, hash, time: a transcript of
        # yesterday still names something that exists.
        assert (after[0].text, after[0].hash, after[0].created_at) == (
            before[0].text,
            before[0].hash,
            before[0].created_at,
        )
        assert after[1].text == NEW_PROMPT == loaded["text"]
        assert after[1].hash == hashlib.sha256(NEW_PROMPT.encode("utf-8")).hexdigest()

    async def test_the_way_back_works_and_the_host_runs_what_is_active(self, built: Any) -> None:
        await post(built, PROMPT_NEW_VERSION_PATH, {"promptId": PROMPT_ID, "text": NEW_PROMPT})
        assert PromptResolver(built.state.datenbank).fuer_modul("a").version == 2

        back = await post(built, PROMPT_ACTIVATE_PATH, {"promptId": PROMPT_ID, "version": 1})
        assert back.status_code == 200
        assert PromptResolver(built.state.datenbank).fuer_modul("a").version == 1

        forth = await post(built, PROMPT_ACTIVATE_PATH, {"promptId": PROMPT_ID, "version": 2})
        assert forth.status_code == 200
        assert PromptResolver(built.state.datenbank).fuer_modul("a").text == NEW_PROMPT

    async def test_a_text_that_exists_already_creates_no_second_row(self, built: Any) -> None:
        original = PromptResolver(built.state.datenbank).fuer_modul("a").text
        await post(built, PROMPT_NEW_VERSION_PATH, {"promptId": PROMPT_ID, "text": NEW_PROMPT})

        again = await post(
            built, PROMPT_NEW_VERSION_PATH, {"promptId": PROMPT_ID, "text": original}
        )

        assert again.json()["inserted"] is False and again.json()["version"] == 1
        assert len(PromptResolver(built.state.datenbank).fassungen(PROMPT_ID)) == 2

    async def test_what_cannot_be_a_prompt_is_refused_and_changes_nothing(self, built: Any) -> None:
        before, _ = database_fingerprint(built.state.datenbank)
        refusals = [
            await post(built, PROMPT_NEW_VERSION_PATH, {"promptId": PROMPT_ID, "text": "   \n\t "}),
            await post(built, PROMPT_NEW_VERSION_PATH, {"promptId": "oracle-typo-v1", "text": "x"}),
            await post(built, PROMPT_NEW_VERSION_PATH, {"promptId": PROMPT_ID, "text": ""}),
            await post(built, PROMPT_ACTIVATE_PATH, {"promptId": PROMPT_ID, "version": 99}),
            await post(built, PROMPT_ACTIVATE_PATH, {"promptId": "oracle-typo-v1", "version": 1}),
        ]
        after, _ = database_fingerprint(built.state.datenbank)

        assert [answer.status_code for answer in refusals] == [422, 404, 422, 404, 404]
        assert before == after

    async def test_an_old_version_of_b_is_shown_and_never_written(self, built: Any) -> None:
        """A database that ran module B holds its versions; since modules B and C
        were removed the console shows such a version and refuses a write for it
        loudly, through its own doors."""
        from app.storage.promptspeicher import inhalts_hash

        old_text = "The prompt of module b before the cut.\n"
        built.state.datenbank.ausfuehren(
            "INSERT INTO prompts (id, module, version, text, hash, active, created_at) "
            "VALUES ('oracle-loesung-v1', 'b', 1, ?, ?, 1, '2026-11-27T12:00:00+00:00')",
            (old_text, inhalts_hash(old_text)),
        )
        before, _ = database_fingerprint(built.state.datenbank)

        written = await post(
            built, PROMPT_NEW_VERSION_PATH, {"promptId": "oracle-loesung-v1", "text": NEW_PROMPT}
        )
        activated = await post(
            built, PROMPT_ACTIVATE_PATH, {"promptId": "oracle-loesung-v1", "version": 1}
        )
        async with admin_door(built) as client:
            listed = (await client.get(PROMPTS_PATH, headers=key_headers())).json()
            one = await client.get("/admin/api/prompts/oracle-loesung-v1/1", headers=key_headers())
        after, _ = database_fingerprint(built.state.datenbank)

        for refused in (written, activated):
            assert refused.status_code == 422, refused.text
            assert refused.json()["error"]["details"]["reason"] == "prompt_module_not_running"
        assert before == after
        assert one.status_code == 200 and one.json()["text"] == old_text
        assert [module["module"] for module in listed["modules"]] == ["a"]
        assert "Unbekanntes Modul" not in json.dumps(listed)

    async def test_two_active_rows_are_found_by_the_read_check_and_by_nothing_before_it(
        self, built: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """**Criterion 6, the counter-probe.** The way in is broken so that it
        leaves two active rows — and **no write check stops it**: the route
        answers 200. What turns red is the check of order 27, when the prompt is
        *read* — by the host, and by the list of the console in its words.
        """

        def activates_without_clearing(
            self: Promptspeicher, *, prompt_id: str, version: int
        ) -> None:
            self._datenbank.ausfuehren(
                "UPDATE prompts SET active = 1 WHERE id = ? AND version = ?", (prompt_id, version)
            )

        monkeypatch.setattr(Promptspeicher, "aktiviere", activates_without_clearing)

        written = await post(
            built, PROMPT_NEW_VERSION_PATH, {"promptId": PROMPT_ID, "text": NEW_PROMPT}
        )

        assert written.status_code == 200, "a write check got in the way of the read check"
        with pytest.raises(PromptError, match="2 aktive Promptzeilen"):
            PromptResolver(built.state.datenbank).fuer_modul("a")
        async with admin_door(built) as client:
            shown = (await client.get(PROMPTS_PATH, headers=key_headers())).json()
        reader = shown["modules"][0]
        assert reader["readCheck"]["holds"] is False
        assert "2 aktive Promptzeilen" in reader["readCheck"]["finding"]
        assert [v["active"] for v in reader["versions"]] == [True, True]

    async def test_the_console_repairs_what_the_read_check_found(self, built: Any) -> None:
        """Two active rows, laid down with an SQLite tool: the way back is the
        same button — `aktiviere()` clears the module and sets one.
        """
        await post(built, PROMPT_NEW_VERSION_PATH, {"promptId": PROMPT_ID, "text": NEW_PROMPT})
        built.state.datenbank.ausfuehren("UPDATE prompts SET active = 1 WHERE id = ?", (PROMPT_ID,))
        with pytest.raises(PromptError):
            PromptResolver(built.state.datenbank).fuer_modul("a")

        repaired = await post(built, PROMPT_ACTIVATE_PATH, {"promptId": PROMPT_ID, "version": 2})

        assert repaired.status_code == 200
        assert PromptResolver(built.state.datenbank).fuer_modul("a").version == 2

    def test_no_index_took_the_place_of_the_read_check(self, built_schema: list[str]) -> None:
        """Order 27 §3.2, order 45 §4: a unique index on the active flag would
        prevent the state while writing and make the read check untestable.
        """
        about_prompts = [sql for sql in built_schema if "prompts" in sql.lower()]

        assert len(about_prompts) >= 2
        assert not [sql for sql in about_prompts if "unique" in sql.lower()]

    def test_only_the_admin_realm_writes_prompts(self) -> None:
        """*Personalisierung heißt auswählen, nicht schreiben*: no file of the
        client realm or the agent realm knows the class that writes.
        """
        users = sorted(
            str(datei.relative_to(datei.parents[2]))
            for datei in python_dateien("app")
            if "Promptspeicher(" in datei.read_text(encoding="utf-8")
            and datei.name != "promptspeicher.py"
        )

        assert users == ["app/admin/setting.py"]


@pytest.fixture
def built_schema(eingerichtete_datenbank: Any) -> list[str]:
    return [
        str(row["sql"])
        for row in eingerichtete_datenbank.abfragen(
            "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL"
        )
    ]


# --- The surface: three static files no route test sees -------------------------------------


class TestTheConsoleScriptSets:
    """Properties of `static/console.js` for the setting views — after the
    pattern of `TestTheConsoleScript` in `test_admin_workshop.py`, which exists
    because a route test cannot see what the page does with a route.
    """

    @staticmethod
    def script() -> str:
        from app.admin import console

        return (console.STATIC_ROOT / console.SCRIPT_FILE).read_text(encoding="utf-8")

    @staticmethod
    def document() -> str:
        from app.admin import console

        return (console.STATIC_ROOT / console.DOCUMENT_FILE).read_text(encoding="utf-8")

    def setting_views(self) -> str:
        """The source of the three views that set something."""
        script = self.script()
        start = script.index("// --- configuration (order 45")
        end = script.index("// --- catalog ---")
        assert end - start > 8_000
        return script[start:end]

    def test_the_script_knows_exactly_the_routes_of_order_45(self) -> None:
        import re

        from app.admin import router as admin_router

        in_script = set(
            re.findall(r'"(/admin/api/(?:configuration|prompts|keys)[^"]*)"', self.script())
        )

        assert in_script == {
            admin_router.CONFIGURATION_PATH,
            admin_router.CONFIGURATION_CHECK_PATH,
            admin_router.CONFIGURATION_SET_PATH,
            admin_router.CONFIGURATION_CREATE_MISSING_PATH,
            admin_router.PROMPTS_PATH,
            admin_router.PROMPT_VERSION_PATH,
            admin_router.PROMPT_NEW_VERSION_PATH,
            admin_router.PROMPT_ACTIVATE_PATH,
            admin_router.KEYS_PATH,
            admin_router.KEY_SET_PATH,
            admin_router.KEY_REMOVE_PATH,
        }

    def test_everything_that_sets_is_sent_as_a_post(self) -> None:
        import re

        script = self.script()
        names = dict(re.findall(r'^    (\w+): "(/admin/api/[^"]+)"', script, re.MULTILINE))
        setting = [name for name, path in names.items() if path in SETTING_ROUTES]

        assert (
            len(setting)
            == len(THE_SETTING_ROUTES | THE_CURATED_SETTING_ROUTES | THE_SYMBOL_SETTING_ROUTES)
            == 11
        )
        for name in setting:
            assert re.search(rf"apiPost\(API\.{name}\b", script), name
            assert not re.search(rf"\bapi\(API\.{name}\b", script), name
        assert script.count('method: "POST"') == 1

    def test_there_is_no_confirmation_dialogue_in_the_setting_views(self) -> None:
        """Order 45 §2. The workshop has one, and keeps it; these views have none —
        no typed confirmation, no `confirm(`, no button that starts disabled to be
        armed by typing something a second time.
        """
        # The code, not the comments: the comment that says there is none names it.
        code = "\n".join(
            line for line in self.setting_views().splitlines() if not line.strip().startswith("//")
        )

        assert len(code) > 8_000
        for word in ("confirm", "Bestätig", "bestätig", "scharf"):
            assert word not in code, word

    def test_init_is_not_on_the_page(self) -> None:
        """The console does not offer it (order 45 §3) — not as a button, not as
        a route name, not as a word someone could take for one.
        """
        import re

        for text in (self.script(), self.document()):
            assert len(text) > 1_000
            assert not re.search(r"\binit\b", text)
            assert "prompts-import" not in text

    def test_a_key_is_typed_into_a_password_field_and_kept_nowhere(self) -> None:
        views = self.setting_views()
        script = self.script()

        assert 'type: "password"' in views
        # Read once, emptied at once — before the request is even sent.
        assert views.index("const value = field.value;") < views.index('field.value = "";')
        assert views.index('field.value = "";') < views.index("apiPost(API.keySet")
        for storage in ("localStorage", "sessionStorage", "document.cookie", "indexedDB"):
            assert storage not in script, storage

    def test_the_field_for_a_prompt_holds_a_long_one(self) -> None:
        """Order 45 §4: "Ein Prompt darf lang sein; das Eingabefeld muss das
        aushalten." A textarea whose bound comes from the host, not a text input.
        """
        views = self.setting_views()

        assert 'el("textarea", { class: "prompttext"' in views
        assert "maxlength: data.maxCharacters" in views
        assert setting.MAX_PROMPT_CHARS >= 100_000

    def test_a_view_may_hand_in_groups_of_nodes(self) -> None:
        """Found by clicking, not by a route test: the prompts view mapped every
        module to `[heading, sentence, table]`, `render()` flattened one level,
        and the page showed the text `[object HTMLHeadingElement],…` where the
        versions should have stood. Both places that put nodes into the page
        flatten all the way down.
        """
        script = self.script()

        assert "main.replaceChildren(...nodes.flat(Infinity).filter(Boolean));" in script
        assert "children = children.flat(Infinity);" in script
        assert ".flat()" not in script

    def test_the_tabs_lead_to_the_three_views(self) -> None:
        document = self.document()

        for view in ("konfiguration", "prompts", "schluessel"):
            assert f'data-ansicht="{view}"' in document, view
            assert f"    {view}: view" in self.script(), view
