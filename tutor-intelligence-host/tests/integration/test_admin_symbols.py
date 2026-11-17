"""**The view "Symbole" of the admin console** — order 49 §6, driven.

> **Schreiben** wie seit 45: erst prüfen, dann setzen. Die Prüfung ist
> **dieselbe Funktion** wie beim Import: die Formregeln der sechs Formen, 0–6
> Notationen mit `no_canonical_use` genau bei null, Klartextregeln,
> KaTeX-Renderbarkeit soweit im Host prüfbar. Jede Änderung steht im Protokoll
> wie die Konfigurationsänderungen. Neue Symbole oder neue Klassen in der
> Konsole gehören **nicht** dazu: Struktur entsteht in der Taxonomie.
>
> — order 49 §6, quoted, not translated

What this file holds:

1. **What the view shows** is the catalog — counted against the delivery.
2. **A refused change changes nothing** — the fingerprint of the whole database
   is identical after every refusal, for every kind of refusal there is. Among
   them the two counter-probes the order names: a card with seven notations, and
   `no_canonical_use` next to a filled list.
3. **The check is the import's check** — in behaviour (what the console refuses
   with, the form function says about the same record, word for word) and in
   structure (the form function is called at one place, and both ways pass it).
4. **The question is the behaviour** — `…/check` says what `…/set` does.
5. **What is set, is set, and nothing else** — the card is composed by the
   host; the change is in the next answer of the client's route; the mark at
   the row and the line in the log are there.
6. **No structure** — no member for a formula, a form or a new language; no
   symbol that is not there.
7. **The base symbols** — a row with a rule over the catalog behind it.
8. **The page** — three properties of `static/console.js` no route test sees.

"Exactly the expected change", row by row, is held with the other setting
routes in `tests/integration/test_admin_setting.py` (`symbol_cases`).
"""  # noqa: RUF002 - an order is quoted, with its dash

from __future__ import annotations

import ast
import copy
import json
import pathlib
import re
from collections.abc import AsyncIterator
from typing import Any

import pytest

from app.admin import console
from app.admin.router import (
    CONFIGURATION_CHECK_PATH,
    CONFIGURATION_SET_PATH,
    SETTING_ROUTES,
    SYMBOL_CHECK_PATH,
    SYMBOL_ENTRY_PATH,
    SYMBOL_SET_PATH,
    SYMBOLS_PATH,
)
from app.core.ids import FixedClock, SequenceIdFactory
from app.oracle.router_client import SYMBOL_CATALOG_PATH
from app.storage.konfiguration import BASE_SYMBOLS_DEFAULT, MAX_BASE_SYMBOLS
from app.storage.symbol_catalog import (
    BASE_SYMBOLS_ROW,
    delivered_vocabulary,
    edited_symbols,
    judge_catalog,
    read_catalog,
)
from app.storage.symbol_forms import (
    CARD_LABELS,
    MAX_CANONICAL_NOTATIONS,
    MAX_LABEL,
    MAX_TEXT,
)
from tests.admin_support import (
    admin_door,
    built_admin_app,
    concrete,
    database_fingerprint,
    every_log_line,
    inner_door,
    key_headers,
)
from tests.baum import BAUM, python_dateien
from tests.catalog_support import (
    SYMBOL_DOCUMENT,
    documents,
    facts,
    first_symbol_of_form,
    greek_card,
)

#: Floor of the rows the fingerprint runs over — a catalog, not an empty file.
ROWS_AT_LEAST = 1000


@pytest.fixture
async def built(
    eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
) -> AsyncIterator[Any]:
    async with built_admin_app(eingerichteter_pfad, clock, id_factory) as app:
        yield app


async def post(app: Any, path: str, body: dict[str, Any]) -> Any:
    async with admin_door(app) as client:
        return await client.post(path, headers=key_headers(), json=body)


async def get(app: Any, path: str) -> Any:
    async with admin_door(app) as client:
        return await client.get(path, headers=key_headers())


def entry_path(symbol_id: str) -> str:
    return concrete(SYMBOL_ENTRY_PATH, symbolId=symbol_id)


# --- The changes that are refused — built from the delivery ---------------------------------


def _texts(record: dict[str, Any], mutate: Any, *, member: str = "content") -> dict[str, Any]:
    """The typed content (or the speech) of a record in **every** language it
    has, each with the same mutation — so that a refusal is the mutation's and
    not a difference between two languages.
    """
    source = "explanation_content" if member == "content" else "speech"
    texts: dict[str, Any] = {}
    for locale, value in record[source].items():
        changed = copy.deepcopy(value)
        mutate(changed, locale)
        texts[locale] = {member: changed}
    return texts


def refused_changes() -> list[tuple[str, dict[str, Any], str]]:
    """`(what, body, a piece of the finding)` — every kind of refusal there is.

    Each is built from the delivery: the symbol, its form, its classes are read,
    not written down. The piece of the finding is what the form function says;
    a refusal for another reason is a failed test.
    """
    files = documents()
    held = facts(files)
    fallback = held.fallback_locale
    with_notations = greek_card(files, notations=True)
    without_notations = greek_card(files, notations=False)
    operator = first_symbol_of_form(files, "operator")
    structure = first_symbol_of_form(files, "structure")
    patterned = next(
        record
        for record in files[SYMBOL_DOCUMENT]["symbole"]
        if record["speech"][fallback]["mode"] == "pattern"
    )
    plain = files[SYMBOL_DOCUMENT]["symbole"][0]
    stage = next(name for name in plain["class_ids"] if name in held.stages)
    others = [name for name in plain["class_ids"] if name not in held.stages]

    def seven(content: dict[str, Any], locale: str) -> None:
        first = content["greek_letter"]["canonical_notations"][0]
        content["greek_letter"]["canonical_notations"] = [
            dict(first) for _ in range(MAX_CANONICAL_NOTATIONS + 1)
        ]

    def statement_next_to_notations(content: dict[str, Any], locale: str) -> None:
        content["greek_letter"]["no_canonical_use"] = "There is no canonical use at school."

    def no_statement_without_notations(content: dict[str, Any], locale: str) -> None:
        del content["greek_letter"]["no_canonical_use"]

    def markdown_in_a_text(content: dict[str, Any], locale: str) -> None:
        content["summary"] = "A **bold** summary."

    def text_too_long(content: dict[str, Any], locale: str) -> None:
        content["operator"]["operation"] = "x" * (MAX_TEXT + 1)

    def member_of_another_form(content: dict[str, Any], locale: str) -> None:
        content["operator"]["claim"] = "A claim has no place in an operator."

    def unknown_command(content: dict[str, Any], locale: str) -> None:
        content["example_latex"] = "\\commandnobodyrendered{x}"

    def open_brace(content: dict[str, Any], locale: str) -> None:
        content["example_latex"] = "\\frac{1}{2"

    def currency_sign(content: dict[str, Any], locale: str) -> None:
        content["example_latex"] = "3 \\text{€}"

    def one_part_only(content: dict[str, Any], locale: str) -> None:
        content["structure"]["parts"] = content["structure"]["parts"][:1]

    def example_not_of_the_pattern(speech: dict[str, Any], locale: str) -> None:
        speech["test"]["spoken"] = "something the pattern does not say"

    def unknown_mode(speech: dict[str, Any], locale: str) -> None:
        speech["mode"] = "sung"

    label = dict(plain["label"])
    return [
        (
            "a card with seven notations (counter-probe 1 of the order)",
            {"symbolId": with_notations["id"], "texts": _texts(with_notations, seven)},
            f"canonical_notations: must be a list of 0..{MAX_CANONICAL_NOTATIONS} entries",
        ),
        (
            "no_canonical_use next to a filled list (counter-probe 2 of the order)",
            {
                "symbolId": with_notations["id"],
                "texts": _texts(with_notations, statement_next_to_notations),
            },
            "unexpected member no_canonical_use (allowed only when canonical_notations is empty)",
        ),
        (
            "a card without notations and without the statement",
            {
                "symbolId": without_notations["id"],
                "texts": _texts(without_notations, no_statement_without_notations),
            },
            "missing member no_canonical_use (required when canonical_notations is empty)",
        ),
        (
            "Markdown in a plain text",
            {"symbolId": operator["id"], "texts": _texts(operator, markdown_in_a_text)},
            "summary: must be plain text",
        ),
        (
            "a text over its length",
            {"symbolId": operator["id"], "texts": _texts(operator, text_too_long)},
            f"operation: exceeds {MAX_TEXT} characters",
        ),
        (
            "a member of another form in the block",
            {"symbolId": operator["id"], "texts": _texts(operator, member_of_another_form)},
            "operator: unexpected member claim",
        ),
        (
            "a formula with a command no delivered formula uses",
            {"symbolId": operator["id"], "texts": _texts(operator, unknown_command)},
            "the command \\commandnobodyrendered occurs in no formula of the catalog",
        ),
        (
            "a formula with a brace left open",
            {"symbolId": operator["id"], "texts": _texts(operator, open_brace)},
            "example_latex: 1 brace(s) left open",
        ),
        (
            "a currency sign in a formula (decision of 2026-10-02 §3)",
            {"symbolId": operator["id"], "texts": _texts(operator, currency_sign)},
            "inside \\text{…} is no letter",
        ),
        (
            "a structure with one part",
            {"symbolId": structure["id"], "texts": _texts(structure, one_part_only)},
            "parts: must contain 2..8 parts",
        ),
        (
            "a speech example that is not its pattern",
            {
                "symbolId": patterned["id"],
                "texts": _texts(patterned, example_not_of_the_pattern, member="speech"),
            },
            "test.spoken: does not instantiate the primary pattern",
        ),
        (
            "a speech mode there is none of",
            {
                "symbolId": patterned["id"],
                "texts": _texts(patterned, unknown_mode, member="speech"),
            },
            "unknown speech mode 'sung'",
        ),
        (
            "a label with a line break",
            {"symbolId": plain["id"], "label": {**label, fallback: "two\nlines"}},
            f"label.{fallback}: must be one trimmed line",
        ),
        (
            "a label over its length",
            {"symbolId": plain["id"], "label": {**label, fallback: "x" * (MAX_LABEL + 1)}},
            f"label.{fallback}: must have 2..{MAX_LABEL} characters",
        ),
        (
            "a label in a language the symbol does not have",
            {"symbolId": plain["id"], "label": {**label, "zz": "Zz label"}},
            "it adds and removes no language",
        ),
        (
            "a card in a language the symbol does not have",
            {
                "symbolId": plain["id"],
                "texts": {"zz": {"content": plain["explanation_content"][fallback]}},
            },
            "carries no typed content in 'zz'",
        ),
        (
            "a class the catalog does not have",
            {"symbolId": plain["id"], "classIds": [*others, "no-such-class"]},
            "class_ids: unknown classes ['no-such-class']",
        ),
        (
            "a superclass as a class of the symbol",
            {"symbolId": plain["id"], "classIds": [*others, held.superclasses[0]]},
            "are superclasses",
        ),
        (
            "a second stage among the classes",
            {
                "symbolId": plain["id"],
                "classIds": [*others, next(name for name in held.stages if name != stage)],
            },
            "must carry exactly one stage, carries 2",
        ),
        (
            "a topic in the place of the stage",
            {"symbolId": plain["id"], "stageClassId": held.topics[0]},
            "must carry exactly one stage, carries 0",
        ),
        (
            "no class but the stage",
            {"symbolId": plain["id"], "classIds": []},
            "must carry at least one topic or notation class",
        ),
        (
            "a class named twice",
            {"symbolId": plain["id"], "classIds": [*others, others[0]]},
            "names a class twice",
        ),
    ]


REFUSED_CHANGES = refused_changes()
#: The two cases the order names as counter-probes — they must be among the cases.
THE_ORDERS_OWN_PROBES = 2


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(REFUSED_CHANGES) == 22
    named = [what for what, _, _ in REFUSED_CHANGES if "of the order" in what]
    assert len(named) == THE_ORDERS_OWN_PROBES
    assert len({what for what, _, _ in REFUSED_CHANGES}) == len(REFUSED_CHANGES)


# --- 1. What the view shows ---------------------------------------------------------------------


class TestWhatTheViewShows:
    async def test_the_list_is_the_catalog(self, built: Any) -> None:
        answer = await get(built, SYMBOLS_PATH)
        body = answer.json()
        held = facts()

        assert answer.status_code == 200
        assert [entry["id"] for entry in body["symbols"]] == list(held.symbol_ids)
        assert [entry["id"] for entry in body["classes"]] == list(held.class_ids)
        assert body["fallbackLocale"] == held.fallback_locale
        assert body["editedSinceImport"] == []
        assert body["baseSymbols"] == {
            "row": BASE_SYMBOLS_ROW,
            "value": BASE_SYMBOLS_DEFAULT,
            "ids": BASE_SYMBOLS_DEFAULT.split(","),
            "maximum": MAX_BASE_SYMBOLS,
            "finding": None,
        }
        assert body["stageRule"]["value"] == "cumulative" and body["stageRule"]["finding"] is None
        # What a search needs — and none of the cards: those are loaded per symbol.
        assert set(body["symbols"][0]) == {
            "id",
            "latex",
            "label",
            "explanationKind",
            "stageClassId",
            "classIds",
            "editedAt",
        }

    async def test_one_symbol_comes_with_everything_the_editor_needs(self, built: Any) -> None:
        files = documents()
        held = facts(files)
        record = files[SYMBOL_DOCUMENT]["symbole"][0]

        body = (await get(built, entry_path(record["id"]))).json()

        assert body["symbolId"] == record["id"]
        assert body["label"] == record["label"]
        assert body["latex"] == record["latex"]
        assert body["explanationKind"] == record["explanation_kind"]
        assert [body["stageClassId"], *body["classIds"]] == sorted(
            record["class_ids"], key=lambda name: name not in held.stages
        )
        assert set(body["texts"]) == held.locales
        for locale, text in body["texts"].items():
            # In the shape of the catalog — the shape the routes take back.
            assert text["typed"] is True
            assert text["content"] == record["explanation_content"][locale]
            assert text["speech"] == record["speech"][locale]
            assert text["markdown"] == record["explanation"][locale]
        assert body["editedAt"] is None
        # The numbers the page shows are the numbers the check holds.
        assert body["limits"]["canonicalNotations"] == MAX_CANONICAL_NOTATIONS
        assert body["limits"]["label"] == MAX_LABEL

    async def test_a_symbol_that_is_not_there_is_a_404_with_a_reason(self, built: Any) -> None:
        answer = await get(built, entry_path("no-such-symbol"))

        assert answer.status_code == 404
        assert answer.json()["error"]["details"]["reason"] == "no_symbol"

    async def test_the_view_is_not_there_through_the_inner_door(self, built: Any) -> None:
        """The admin realm has its own door — the catalog of the *client* realm
        is another route, with another model.
        """
        async with inner_door(built) as client:
            answers = [
                await client.get(SYMBOLS_PATH, headers=key_headers()),
                await client.post(SYMBOL_SET_PATH, headers=key_headers(), json={}),
            ]

        assert [answer.status_code for answer in answers] == [404, 404]


# --- 2. A refused change changes nothing ---------------------------------------------------------


async def assert_a_refused_change_changes_nothing(app: Any, body: dict[str, Any]) -> list[str]:
    """The console turns the change away **loudly**, and the fingerprint of the
    database is identical afterwards. Returns the findings of the refusal.
    """
    before, counts = database_fingerprint(app.state.datenbank)
    assert sum(counts.values()) >= ROWS_AT_LEAST, counts
    answer = await post(app, SYMBOL_SET_PATH, body)
    after, _ = database_fingerprint(app.state.datenbank)

    assert answer.status_code == 422, (answer.status_code, answer.text[:300])
    details = answer.json()["error"]["details"]
    assert details["reason"] == "symbol_change_refused"
    assert details["findings"], body["symbolId"]
    assert before == after, (
        f"the change of {body['symbolId']!r} was refused and the database changed anyway. "
        f"A refused change changes nothing — not the row, not its mark, not half of it."
    )
    return [str(finding) for finding in details["findings"]]


class TestARefusedChangeChangesNothing:
    @pytest.mark.parametrize(
        ("what", "body", "finding"), REFUSED_CHANGES, ids=[what for what, _, _ in REFUSED_CHANGES]
    )
    async def test_it_is_refused_for_its_reason_and_nothing_moved(
        self, built: Any, what: str, body: dict[str, Any], finding: str
    ) -> None:
        findings = await assert_a_refused_change_changes_nothing(built, body)

        assert any(finding in line for line in findings), (what, findings)
        # The finding names the symbol — whoever reads it knows where to look.
        assert all(body["symbolId"] in line for line in findings), findings
        assert edited_symbols(built.state.datenbank) == []

    async def test_six_notations_are_accepted(self, built: Any) -> None:
        """Counter-probe to counter-probe 1: the bound is six, not "fewer than it
        has". A card is brought to exactly six notations and accepted.
        """
        files = documents()
        record = greek_card(files, notations=True)

        def six(content: dict[str, Any], locale: str) -> None:
            first = content["greek_letter"]["canonical_notations"][0]
            content["greek_letter"]["canonical_notations"] = [
                dict(first) for _ in range(MAX_CANONICAL_NOTATIONS)
            ]

        answer = await post(
            built, SYMBOL_SET_PATH, {"symbolId": record["id"], "texts": _texts(record, six)}
        )

        assert answer.status_code == 200, answer.text[:300]
        assert answer.json()["accepted"] is True

    async def test_a_card_may_lose_its_notations_when_the_statement_comes(self, built: Any) -> None:
        """Counter-probe to counter-probe 2, the other direction: zero notations
        **with** the statement is the form of a card without a canonical use.
        """
        record = greek_card(documents(), notations=True)

        def none_and_the_statement(content: dict[str, Any], locale: str) -> None:
            content["greek_letter"]["canonical_notations"] = []
            content["greek_letter"]["no_canonical_use"] = "It has no fixed use at school."

        body = {"symbolId": record["id"], "texts": _texts(record, none_and_the_statement)}
        answer = await post(built, SYMBOL_SET_PATH, body)

        assert answer.status_code == 200, answer.text[:300]
        stored = (await get(built, entry_path(record["id"]))).json()
        fallback = facts().fallback_locale
        # The statement stands on the card **instead** of the heading.
        assert "It has no fixed use at school." in stored["texts"][fallback]["markdown"]
        assert CARD_LABELS[fallback].greek_heading not in stored["texts"][fallback]["markdown"]


# --- 3. The check is the import's check ---------------------------------------------------------


class TestTheCheckIsTheImportsCheck:
    @pytest.mark.parametrize(
        ("what", "body", "finding"), REFUSED_CHANGES, ids=[what for what, _, _ in REFUSED_CHANGES]
    )
    async def test_the_console_says_what_the_form_function_says(
        self, built: Any, what: str, body: dict[str, Any], finding: str
    ) -> None:
        """**Behaviour.** The record as it would read with the change is handed to
        `judge_catalog()` — the function `read_delivery()` asks before an import
        writes — and what it finds is what the console answered, line for line.
        """
        from app.admin.symbols import _change
        from app.storage.symbol_catalog import _with_symbol, apply_change, class_kinds

        datenbank = built.state.datenbank
        said = (await post(built, SYMBOL_CHECK_PATH, body)).json()["findings"]

        catalog = read_catalog(datenbank)
        change = _change(
            {
                "symbol_id": body["symbolId"],
                "label": body.get("label"),
                "class_ids": body.get("classIds"),
                "stage_class_id": body.get("stageClassId"),
                "texts": body.get("texts"),
            }
        )
        record = catalog.symbol(change.symbol_id)
        assert record is not None
        candidate, overlay = apply_change(record, change, class_kinds(catalog.class_records).stages)
        judged = judge_catalog(
            _with_symbol(catalog, candidate), vocabulary=delivered_vocabulary(datenbank)
        )

        assert said == [*overlay, *judged], what
        assert said, what

    def test_the_form_function_is_called_at_one_place_and_both_ways_pass_it(self) -> None:
        """**Structure.** `judge_symbol()` is called in exactly one function,
        `judge_catalog()`; the import and the console's check both call that
        one; and no file of the console judges anything itself.
        """
        calls: dict[str, list[str]] = {"judge_symbol": [], "judge_catalog": []}
        files = python_dateien("app")
        for path in files:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for function in ast.walk(tree):
                if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
                    continue
                for node in ast.walk(function):
                    named = isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    if named and node.func.id in calls:
                        calls[node.func.id].append(
                            f"{path.relative_to(BAUM)}::{function.name}"
                        )

        storage = "app/storage/symbol_catalog.py"
        assert calls["judge_symbol"] == [f"{storage}::judge_catalog"]
        assert sorted(set(calls["judge_catalog"])) == [
            f"{storage}::_judge_change",
            f"{storage}::export_catalog",
            f"{storage}::read_delivery",
        ]
        # The console's own file names no rule: it imports numbers for hints.
        console_file = (BAUM / "app" / "admin" / "symbols.py").read_text(encoding="utf-8")
        for name in ("judge_symbol", "judge_catalog", "text_findings", "latex_findings"):
            assert name not in console_file.replace("`judge_catalog()`", ""), name


# --- 4. The question is the behaviour ------------------------------------------------------------


class TestTheQuestionIsTheBehaviour:
    async def test_check_answers_what_set_will_do(self, built: Any) -> None:
        """One function decides both (`symbol_catalog._judge_change`); this holds
        that nobody gave the preview a second one — for every refused change of
        this file and for changes that are accepted.
        """
        files = documents()
        held = facts(files)
        fallback = held.fallback_locale
        plain = files[SYMBOL_DOCUMENT]["symbole"][1]
        accepted = [
            {
                "symbolId": plain["id"],
                "label": {**plain["label"], fallback: plain["label"][fallback] + " (2)"},
            },
            {"symbolId": plain["id"]},
        ]
        compared = 0
        for body in [*(body for _, body, _ in REFUSED_CHANGES), *accepted]:
            before, _ = database_fingerprint(built.state.datenbank)
            preview = (await post(built, SYMBOL_CHECK_PATH, body)).json()
            unchanged, _ = database_fingerprint(built.state.datenbank)
            done = await post(built, SYMBOL_SET_PATH, body)

            assert before == unchanged, "the question wrote something"
            assert preview["accepted"] is (done.status_code == 200), (body["symbolId"], preview)
            if done.status_code == 200:
                assert preview["changed"] == done.json()["changed"]
            else:
                assert preview["findings"] == done.json()["error"]["details"]["findings"]
                assert preview["refusal"] == "symbol_change_refused"
            compared += 1

        assert compared == len(REFUSED_CHANGES) + 2


# --- 5. What is set, is set ----------------------------------------------------------------------


class TestWhatIsSetIsSet:
    async def test_the_card_is_composed_by_the_host_and_is_in_the_next_answer(
        self, built: Any, clock: FixedClock
    ) -> None:
        files = documents()
        held = facts(files)
        fallback = held.fallback_locale
        record = first_symbol_of_form(files, "operator")
        content = copy.deepcopy(record["explanation_content"][fallback])
        content["operator"]["output"] = "What comes out, said in the console."

        async with inner_door(built) as client:
            before = (await client.get(SYMBOL_CATALOG_PATH)).json()
        with every_log_line() as lines:
            done = await post(
                built,
                SYMBOL_SET_PATH,
                {"symbolId": record["id"], "texts": {fallback: {"content": content}}},
            )
        async with inner_door(built) as client:
            after = (await client.get(SYMBOL_CATALOG_PATH)).json()

        assert done.status_code == 200, done.text[:300]
        assert done.json()["changed"] == [
            f"explanation_content.{fallback}",
            f"explanation.{fallback}",
        ]
        assert done.json()["takesEffect"] == "per_request"
        # The mark at the row — the time of the host's clock, shown in the view.
        assert done.json()["editedAt"] == clock.now().isoformat()
        stored = (await get(built, entry_path(record["id"]))).json()
        assert stored["editedAt"] == clock.now().isoformat()
        assert stored["texts"][fallback]["content"] == content
        # The host composed the card: the new sentence stands in it, under the
        # fixed word of the form — and nobody sent Markdown.
        output_word = CARD_LABELS[fallback].operator[2]
        assert (
            f"**{output_word}:** What comes out, said in the console."
            in stored["texts"][fallback]["markdown"]
        )
        # The client's route says it at the next request, with another revision.
        card = next(entry for entry in after["symbols"] if entry["id"] == record["id"])
        assert card["explanations"][fallback]["content"]["operator"]["output"] == (
            "What comes out, said in the console."
        )
        assert after["revision"] != before["revision"]
        # The list names the symbol as changed since the import.
        assert (await get(built, SYMBOLS_PATH)).json()["editedSinceImport"] == [record["id"]]
        # The line of its own in the log: the id, and none of the text.
        changed = [json.loads(line) for line in lines if '"symbol_changed"' in line]
        assert len(changed) == 1
        assert changed[0]["symbol_id"] == record["id"]
        assert not [line for line in lines if "said in the console" in line]

    async def test_a_change_that_moves_nothing_leaves_no_mark(self, built: Any) -> None:
        record = documents()[SYMBOL_DOCUMENT]["symbole"][0]
        before, _ = database_fingerprint(built.state.datenbank)

        done = await post(
            built, SYMBOL_SET_PATH, {"symbolId": record["id"], "label": record["label"]}
        )
        after, _ = database_fingerprint(built.state.datenbank)

        assert done.status_code == 200 and done.json()["changed"] == []
        assert done.json()["editedAt"] is None
        assert before == after

    async def test_a_changed_symbol_can_be_changed_back_and_a_card_keeps_its_notes_order(
        self, built: Any
    ) -> None:
        """The order of the notes is content: what the console sends back in
        another order is another card.
        """
        files = documents()
        fallback = facts(files).fallback_locale
        record = next(
            entry
            for entry in files[SYMBOL_DOCUMENT]["symbole"]
            if len(entry["explanation_content"][fallback].get("notes", {})) >= 2
        )
        content = copy.deepcopy(record["explanation_content"][fallback])
        content["notes"] = dict(reversed(list(content["notes"].items())))

        done = await post(
            built,
            SYMBOL_SET_PATH,
            {"symbolId": record["id"], "texts": {fallback: {"content": content}}},
        )
        stored = (await get(built, entry_path(record["id"]))).json()

        assert done.status_code == 200, done.text[:300]
        assert list(stored["texts"][fallback]["content"]["notes"]) == list(content["notes"])
        assert stored["texts"][fallback]["markdown"] != record["explanation"][fallback]

        back = await post(
            built,
            SYMBOL_SET_PATH,
            {
                "symbolId": record["id"],
                "texts": {fallback: {"content": record["explanation_content"][fallback]}},
            },
        )
        restored = (await get(built, entry_path(record["id"]))).json()
        assert back.status_code == 200
        assert restored["texts"][fallback]["markdown"] == record["explanation"][fallback]


# --- 6. No structure -----------------------------------------------------------------------------


class TestNoStructure:
    async def test_no_member_for_what_is_structure(self, built: Any) -> None:
        """A formula, a form, an insert template, the card itself: the request
        model has no place for them, and an unknown member is refused — not
        ignored (`_Body`, `extra="forbid"`).
        """
        record = documents()[SYMBOL_DOCUMENT]["symbole"][0]
        fallback = facts().fallback_locale
        before, _ = database_fingerprint(built.state.datenbank)

        attempts = [
            {"symbolId": record["id"], "latex": "\\oplus"},
            {"symbolId": record["id"], "explanationKind": "relation"},
            {"symbolId": record["id"], "insert": "#?+#?"},
            {"symbolId": record["id"], "unicode": "⊕"},
            {"symbolId": record["id"], "texts": {fallback: {"markdown": "**typed card**"}}},
            {"symbolId": record["id"], "texts": {fallback: {"formatReason": "because"}}},
        ]
        statuses = [(await post(built, SYMBOL_SET_PATH, body)).status_code for body in attempts]
        after, _ = database_fingerprint(built.state.datenbank)

        assert statuses == [422] * len(attempts)
        assert before == after

    async def test_no_symbol_comes_into_being(self, built: Any) -> None:
        """ "Neue Symbole … in der Konsole gehören nicht dazu.\""""
        before, _ = database_fingerprint(built.state.datenbank)

        answers = [
            await post(built, path, {"symbolId": "a-new-symbol", "label": {"en": "New"}})
            for path in (SYMBOL_CHECK_PATH, SYMBOL_SET_PATH)
        ]
        after, _ = database_fingerprint(built.state.datenbank)

        assert [answer.status_code for answer in answers] == [404, 404]
        assert {answer.json()["error"]["details"]["reason"] for answer in answers} == {"no_symbol"}
        assert before == after

    def test_exactly_one_admin_route_writes_the_catalog(self) -> None:
        """No route for a new class, none that deletes — one route that sets."""
        naming = [path for path, entry in SETTING_ROUTES.items() if "symbols" in entry.tables]

        assert naming == [SYMBOL_SET_PATH]
        assert not [
            path
            for path, entry in SETTING_ROUTES.items()
            if "symbol_classes" in entry.tables or "symbol_writing_order" in entry.tables
        ]


# --- 7. The base symbols -------------------------------------------------------------------------


class TestTheBaseSymbols:
    """Order 49 §2: "nur vorhandene Symbol-IDs, keine doppelten, höchstens eine
    Obergrenze" — a row, set where rows are set, with the rule over the catalog.
    """

    async def test_a_further_base_symbol_is_a_changed_row(self, built: Any) -> None:
        """ "Lino kann Zeichen ergänzen, zum Beispiel `mal-punkt` oder `bruch`,
        ohne Code" (decision of 2026-10-02 §2) — the id is read from the delivery.
        """
        further = next(
            name for name in facts().symbol_ids if name not in BASE_SYMBOLS_DEFAULT.split(",")
        )
        value = f"{BASE_SYMBOLS_DEFAULT},{further}"

        done = await post(built, CONFIGURATION_SET_PATH, {"key": BASE_SYMBOLS_ROW, "value": value})
        async with inner_door(built) as client:
            catalog = (await client.get(SYMBOL_CATALOG_PATH)).json()

        assert done.status_code == 200, done.text[:300]
        assert done.json()["takesEffect"] == "per_request"
        assert catalog["baseSymbols"] == [*BASE_SYMBOLS_DEFAULT.split(","), further]

    async def test_the_three_ways_out_of_the_range_are_refused(self, built: Any) -> None:
        held = facts()
        too_many = ",".join(held.symbol_ids[: MAX_BASE_SYMBOLS + 1])
        cases = {
            f"{held.symbol_ids[0]},no-such-symbol": "names symbols the catalog does not have",
            f"{held.symbol_ids[0]},{held.symbol_ids[0]}": "names symbols twice",
            too_many: f"at most {MAX_BASE_SYMBOLS} are base symbols",
        }
        assert len(too_many.split(",")) == MAX_BASE_SYMBOLS + 1

        for value, finding in cases.items():
            before, _ = database_fingerprint(built.state.datenbank)
            preview = (
                await post(
                    built, CONFIGURATION_CHECK_PATH, {"key": BASE_SYMBOLS_ROW, "value": value}
                )
            ).json()
            done = await post(
                built, CONFIGURATION_SET_PATH, {"key": BASE_SYMBOLS_ROW, "value": value}
            )
            after, _ = database_fingerprint(built.state.datenbank)

            assert preview["accepted"] is False, value
            assert done.status_code == 422, value
            assert any(finding in line for line in done.json()["error"]["details"]["findings"])
            assert before == after, value

    async def test_exactly_the_frame_is_accepted(self, built: Any) -> None:
        """Counter-probe: twenty-four are base symbols, twenty-five are not."""
        value = ",".join(facts().symbol_ids[:MAX_BASE_SYMBOLS])

        done = await post(built, CONFIGURATION_SET_PATH, {"key": BASE_SYMBOLS_ROW, "value": value})

        assert done.status_code == 200, done.text[:300]

    async def test_the_stage_rule_has_two_values(self, built: Any) -> None:
        exact = await post(
            built, CONFIGURATION_SET_PATH, {"key": "symbols.stage_rule", "value": "exact"}
        )
        german = await post(
            built, CONFIGURATION_SET_PATH, {"key": "symbols.stage_rule", "value": "exakt"}
        )
        async with inner_door(built) as client:
            catalog = (await client.get(SYMBOL_CATALOG_PATH)).json()

        assert exact.status_code == 200 and german.status_code == 422
        assert catalog["stageRule"] == "exact"


# --- 8. The page ---------------------------------------------------------------------------------


class TestTheConsoleScriptShowsTheCatalog:
    """Properties of `static/console.js` for the two symbol views — a route test
    cannot see what the page does with a route.
    """

    @staticmethod
    def script() -> str:
        return (console.STATIC_ROOT / console.SCRIPT_FILE).read_text(encoding="utf-8")

    def symbol_views(self) -> str:
        script = self.script()
        start = script.index("// --- the symbol catalog (order 49)")
        end = script.index("const VIEWS = {")
        assert end - start > 8_000
        return script[start:end]

    def test_the_script_knows_exactly_the_four_routes(self) -> None:
        in_script = set(re.findall(r'"(/admin/api/symbols[^"]*)"', self.script()))

        assert in_script == {SYMBOLS_PATH, SYMBOL_ENTRY_PATH, SYMBOL_CHECK_PATH, SYMBOL_SET_PATH}

    def test_asking_and_setting_are_posts_and_the_views_are_linked(self) -> None:
        views = self.symbol_views()
        document = (console.STATIC_ROOT / console.DOCUMENT_FILE).read_text(encoding="utf-8")

        assert "apiPost(API.symbolSet, read())" in views
        assert "apiPost(API.symbolCheck," in views
        assert not re.search(r"\bapi\(API\.symbol(Set|Check)\b", self.script())
        assert 'data-ansicht="symbole"' in document
        for view in ("symbole: viewSymbols", "symbol: viewSymbol"):
            assert f"    {view}," in self.script(), view

    def test_there_is_no_confirmation_dialogue_and_no_typed_card(self) -> None:
        """What protects the catalog is the form check. And the card a learner
        reads is shown, never typed: the views have no field for it.
        """
        code = "\n".join(
            line for line in self.symbol_views().splitlines() if not line.strip().startswith("//")
        )

        assert len(code) > 8_000
        for word in ("confirm", "Bestätig", "bestätig", "scharf", "innerHTML"):
            assert word not in code, word
        # The stored card appears in a `pre`, as text — three times: the list of
        # a card delivered as text, and the editor's read-only copy.
        assert code.count('el("pre", { class: "roh" }, text.markdown)') == 2
        assert "markdown:" not in code
