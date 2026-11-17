"""**`GET /api/symbol-catalog`** — order 49 §5, driven.

> Liefert den ganzen Katalog: Klassen, Symbole, Erklärungen in allen Sprachen,
> Reihenfolge, Grundzeichen, Stufenregel, Fallback-Sprache. Trägt eine
> **Fassungskennung**, die sich bei jeder Änderung ändert, damit der Client
> zwischenspeichern kann. Ein geschlossenes Antwortmodell in `ANTWORTMODELLE`.
> Invariante S gilt wie überall. Nur `127.0.0.1`, von außen `404` wie die
> anderen Client-Routen.
>
> — order 49 §5, quoted, not translated

What this file holds, in that order:

1. **The answer is the catalog** — every class, every symbol, every card, the
   writing order, the base symbols, the stage rule, the fallback language. Every
   number is asked of `tests/catalog_support.facts()`, which reads the delivery
   with `json` alone; none is written down here.
2. **The answer is the model** — validated against the closed model, and a
   member the model does not declare never leaves the host.
3. **The revision** is a hash of everything else: the same for the same
   catalog, another one after every kind of change, and the old one again when
   the change is taken back.
4. **Nothing about tasks** — a sheet and a solution written between two
   requests change no byte of the answer.
5. **What cannot be read is a refusal**, never an answer with something left out.
6. **Never on the outer way.**
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.aussen import aussen_app
from app.contracts.common import SYMBOL_CATALOG_CONTRACT, SymbolCatalog
from app.oracle import symbol_catalog_view
from app.oracle.router_client import SYMBOL_CATALOG_PATH
from app.storage.datenbank import Datenbank
from app.storage.konfiguration import BASE_SYMBOLS_DEFAULT, setze
from app.storage.symbol_catalog import (
    BASE_SYMBOLS_ROW,
    STAGE_RULE_ROW,
    LocaleTexts,
    SymbolChange,
    import_catalog,
    set_symbol_checked,
)
from app.storage.symbolstammdaten import FALLBACK_SCHLUESSEL
from tests.catalog_support import (
    CLASS_DOCUMENT,
    ORDER_DOCUMENT,
    SYMBOL_DOCUMENT,
    documents,
    facts,
    kind_of_class,
    symbol_record,
)
from tests.conftest import JETZT, TAXONOMIE, run_lifespan
from tests.oracle import builders
from tests.oracle.test_invariante_s_routen import CATALOG_FIELDS

#: A path that exists in no realm — what the outer door answers is compared with it.
NOWHERE = "/there-is-no-such-path"

#: The kinds of change the revision has to follow — each a function that changes
#: the stored catalog or one of the two rows, and returns the function that
#: takes the change back.
CATALOG_CHANGES = (
    "a label",
    "a class assignment",
    "the stage",
    "a card",
    "the speech",
    "the base symbols",
    "the stage rule",
    "the fallback language",
)


async def answer_of(client: httpx.AsyncClient) -> httpx.Response:
    answer = await client.get(SYMBOL_CATALOG_PATH)
    assert answer.status_code == 200, answer.text[:300]
    return answer


async def catalog_of(client: httpx.AsyncClient) -> dict[str, Any]:
    body: dict[str, Any] = (await answer_of(client)).json()
    return body


#: A stored card as no write of the host would leave it: `(what, the column)`.
DAMAGED_CARDS = (
    ("no JSON at all", "{"),
    ("a JSON value that is no object", "[1, 2]"),
    ("an object without the members of a card", '{"summary": "Only this."}'),
    ("a member of the wrong type", '{"summary": 5, "example_latex": "x", "notes": {}}'),
)


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(CATALOG_CHANGES) == 8
    assert len(DAMAGED_CARDS) == 4


class TestTheAnswerIsTheCatalog:
    async def test_every_class_in_the_order_and_of_the_kind_of_the_delivery(
        self, client: httpx.AsyncClient
    ) -> None:
        body = await catalog_of(client)
        delivered = documents()[CLASS_DOCUMENT]["klassen"]

        assert [entry["id"] for entry in body["classes"]] == [entry["id"] for entry in delivered]
        for entry, record in zip(body["classes"], delivered, strict=True):
            assert entry["kind"] == kind_of_class(record), entry["id"]
            assert entry["parentId"] == record.get("parent_id"), entry["id"]
            assert entry["label"] == record["label"], entry["id"]
            assert entry["description"] == record["description"], entry["id"]

    async def test_the_kinds_are_as_many_as_the_delivery_holds(
        self, client: httpx.AsyncClient
    ) -> None:
        """ "69 Klassen, davon 10 Ober-, 51 Themen-, 3 Notations- und 5
        Stufenklassen" — counted in the delivery, not written down.
        """
        body = await catalog_of(client)
        expected = facts()

        by_kind: dict[str, list[str]] = {}
        for entry in body["classes"]:
            by_kind.setdefault(entry["kind"], []).append(entry["id"])

        assert by_kind == {
            "superclass": list(expected.superclasses),
            "topic": list(expected.topics),
            "notation": list(expected.notation),
            "stage": list(expected.stages),
        }
        assert len(body["classes"]) == len(expected.class_ids)

    async def test_every_symbol_with_its_one_stage_and_its_classes(
        self, client: httpx.AsyncClient
    ) -> None:
        body = await catalog_of(client)
        files = documents()
        expected = facts(files)
        stages = set(expected.stages)

        assert [entry["id"] for entry in body["symbols"]] == list(expected.symbol_ids)
        for entry in body["symbols"]:
            record = symbol_record(files, entry["id"])
            assert entry["latex"] == record["latex"]
            assert entry["unicode"] == record["unicode"]
            assert entry["insert"] == record.get("insert")
            assert entry["label"] == record["label"]
            # Exactly one stage, named apart — and the other classes in their order.
            assert entry["stageClassId"] in stages
            assert [entry["stageClassId"]] == [n for n in record["class_ids"] if n in stages]
            assert entry["classIds"] == [n for n in record["class_ids"] if n not in stages]
            assert not set(entry["classIds"]) & (stages | set(expected.superclasses))
        with_insert = [entry["id"] for entry in body["symbols"] if entry["insert"] is not None]
        assert with_insert == list(expected.with_insert)

    async def test_no_topic_class_is_empty(self, client: httpx.AsyncClient) -> None:
        """ "51 Themenklassen ohne leere" — the number from the delivery, the
        emptiness from the answer.
        """
        body = await catalog_of(client)
        expected = facts()

        members: dict[str, int] = {}
        for entry in body["symbols"]:
            for name in (*entry["classIds"], entry["stageClassId"]):
                members[name] = members.get(name, 0) + 1

        topics = [entry["id"] for entry in body["classes"] if entry["kind"] == "topic"]
        assert len(topics) == len(expected.topics)
        for topic in topics:
            assert members.get(topic, 0) == expected.members[topic] >= 1, topic

    async def test_one_card_per_symbol_and_language_and_it_is_the_delivered_one(
        self, client: httpx.AsyncClient
    ) -> None:
        """ "388 Erklärungen" — one per symbol, in every language the delivery
        has, each with the Markdown that was delivered and the typed content it
        was composed from.
        """
        body = await catalog_of(client)
        files = documents()
        expected = facts(files)

        cards = 0
        forms: dict[str, int] = {}
        for entry in body["symbols"]:
            record = symbol_record(files, entry["id"])
            kind = record["explanation_kind"]
            assert entry["explanationKind"] == kind
            forms[kind] = forms.get(kind, 0) + 1
            assert set(entry["explanations"]) == set(record["explanation"]) == expected.locales
            for locale, card in entry["explanations"].items():
                cards += 1
                delivered = record["explanation_content"][locale]
                assert card["markdown"] == record["explanation"][locale]
                assert card["content"]["summary"] == delivered["summary"]
                assert card["content"]["exampleLatex"] == delivered["example_latex"]
                # Exactly the block of the form is set; the other five are null.
                blocks = {
                    name: card["content"][name]
                    for name in (
                        "operator",
                        "relation",
                        "structure",
                        "modifier",
                        "namedSymbol",
                        "greekLetter",
                    )
                }
                assert [name for name, block in blocks.items() if block is not None] == [
                    symbol_catalog_view._camel(kind)
                ]

        assert forms == expected.forms
        assert len(body["symbols"]) == len(expected.symbol_ids)
        assert cards == len(expected.symbol_ids) * len(expected.locales)

    async def test_a_card_without_notations_carries_the_statement_instead(
        self, client: httpx.AsyncClient
    ) -> None:
        """ "7 Karten ohne Notationen" — which ones, the delivery says; the
        statement is there exactly for them, and for no card with notations.
        """
        body = await catalog_of(client)
        expected = facts()

        without: dict[str, list[str]] = {}
        most = 0
        for entry in body["symbols"]:
            if entry["explanationKind"] != "greek_letter":
                continue
            for locale, card in entry["explanations"].items():
                block = card["content"]["greekLetter"]
                most = max(most, len(block["canonicalNotations"]))
                if block["canonicalNotations"]:
                    assert block["noCanonicalUse"] is None, entry["id"]
                else:
                    assert block["noCanonicalUse"], entry["id"]
                    without.setdefault(locale, []).append(entry["id"])

        assert {locale: tuple(ids) for locale, ids in without.items()} == dict(
            expected.cards_without_notations
        )
        assert len(without[expected.fallback_locale]) >= 1
        assert most == expected.most_notations

    async def test_the_notes_keep_the_order_of_the_card(self, client: httpx.AsyncClient) -> None:
        """The order of the notes is content — a list on the wire, not an object."""
        body = await catalog_of(client)
        files = documents()

        with_notes = 0
        orders: set[tuple[str, ...]] = set()
        for entry in body["symbols"]:
            record = symbol_record(files, entry["id"])
            for locale, card in entry["explanations"].items():
                delivered = record["explanation_content"][locale].get("notes", {})
                notes = card["content"]["notes"]
                assert [note["kind"] for note in notes] == list(delivered)
                assert [note["text"] for note in notes] == list(delivered.values())
                with_notes += bool(delivered)
                orders.add(tuple(delivered))

        assert with_notes >= 1
        # The delivery really uses more than one order — or this proved nothing.
        assert len({order for order in orders if len(order) >= 2}) >= 2

    async def test_the_speech_comes_in_one_shape_for_the_four_modes(
        self, client: httpx.AsyncClient
    ) -> None:
        body = await catalog_of(client)
        files = documents()

        modes: dict[str, int] = {}
        for entry in body["symbols"]:
            record = symbol_record(files, entry["id"])
            for locale, card in entry["explanations"].items():
                delivered = record["speech"][locale]
                speech = card["speech"]
                modes[speech["mode"]] = modes.get(speech["mode"], 0) + 1
                assert speech["mode"] == delivered["mode"]
                assert speech["primary"] == delivered.get("primary")
                assert speech["roles"] == delivered.get("roles", {})
                examples = delivered["tests"] if "tests" in delivered else [delivered["test"]]
                assert [example["latex"] for example in speech["examples"]] == [
                    example["latex"] for example in examples
                ]
                assert [example["spoken"] for example in speech["examples"]] == [
                    example["spoken"] for example in examples
                ]
                assert len(speech["readings"]) == len(delivered.get("readings", []))

        assert set(modes) == {"name", "pattern", "contextual", "silent"}
        assert sum(modes.values()) == len(body["symbols"]) * len(facts().locales)

    async def test_the_writing_order_names_every_symbol_once_by_rank(
        self, client: httpx.AsyncClient
    ) -> None:
        body = await catalog_of(client)
        delivered = documents()[ORDER_DOCUMENT]["symbols"]

        order = body["writingOrder"]
        assert [entry["rank"] for entry in order] == list(range(1, len(delivered) + 1))
        assert [entry["symbolId"] for entry in order] == [entry["symbol_id"] for entry in delivered]
        assert sorted(entry["symbolId"] for entry in order) == sorted(facts().symbol_ids)
        for entry, record in zip(order, delivered, strict=True):
            assert entry["priorityTopic"] == record["priority_topic"]
            assert entry["notationClass"] == record.get("notation_class")
            assert (entry["priorityTopic"] is None) != (entry["notationClass"] is None)

    async def test_the_stage_order_and_the_rule_and_the_fallback_language(
        self, client: httpx.AsyncClient
    ) -> None:
        """ "Die Reihenfolge der fünf Stufen kommt aus den Daten" (order 49 §2)."""
        body = await catalog_of(client)
        expected = facts()

        assert body["stageOrder"] == list(expected.stages)
        # The default of the row — the decision of 2026-10-02 §1.
        assert body["stageRule"] == "cumulative"
        assert body["fallbackLocale"] == expected.fallback_locale
        assert body["contract"] == SYMBOL_CATALOG_CONTRACT

    async def test_the_base_symbols_are_the_start_stock_of_the_decision(
        self, client: httpx.AsyncClient
    ) -> None:
        """ "Startbestand sind genau die acht IDs der 52e-Entscheidung" — the row's
        default, word for word; that each is a symbol of the catalog is asked of
        the delivery.
        """
        body = await catalog_of(client)

        assert body["baseSymbols"] == BASE_SYMBOLS_DEFAULT.split(",")
        assert len(body["baseSymbols"]) == len(set(body["baseSymbols"])) == 8
        assert set(body["baseSymbols"]) <= set(facts().symbol_ids)

    async def test_the_notes_of_the_authors_stay_in_the_database(
        self, client: httpx.AsyncClient
    ) -> None:
        """Why a form was chosen, the sources and the mark "uncertain" are not for
        a learner's browser — and the delivery does carry them.
        """
        text = (await answer_of(client)).text
        files = documents()
        record = files[SYMBOL_DOCUMENT]["symbole"][0]
        uncertain = [entry for entry in files[SYMBOL_DOCUMENT]["symbole"] if "unsicher" in entry]

        assert len(uncertain) >= 1
        assert record["format_reason"][facts(files).fallback_locale] not in text
        assert record["quelle"][0] not in text
        assert uncertain[0]["unsicher_grund"] not in text
        for name in ("formatReason", "format_reason", "quelle", "sources", "unsicher"):
            assert f'"{name}"' not in text, name


class TestTheAnswerIsTheModel:
    async def test_it_validates_against_the_closed_model_and_belongs_in_no_cache(
        self, client: httpx.AsyncClient
    ) -> None:
        answer = await answer_of(client)

        assert answer.headers["cache-control"] == "no-store"
        assert answer.headers["content-type"].startswith("application/json")
        SymbolCatalog.model_validate(answer.json())

    async def test_every_member_of_the_body_is_a_field_of_the_model(
        self, client: httpx.AsyncClient
    ) -> None:
        """Walked, not trusted: every key of the body that is not a key of data —
        a language, a role — is one of the fields the browser may receive.
        """
        body = await catalog_of(client)
        expected = facts()
        seen: set[str] = set()
        #: Under these members the keys are data: languages, roles, values.
        data_keys = {"label", "description", "explanations", "roles", "values"}

        def walk(node: Any, under: str | None) -> None:
            if isinstance(node, list):
                for item in node:
                    walk(item, under)
            elif isinstance(node, dict):
                for key, value in node.items():
                    if under in data_keys:
                        walk(value, None)
                    else:
                        seen.add(key)
                        walk(value, key)

        walk(body, None)

        assert seen == set(CATALOG_FIELDS)
        assert expected.locales <= set(body["symbols"][0]["explanations"])

    async def test_a_member_outside_the_model_never_leaves_the_host(
        self, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """**Counter-probe 6 of order 49, standing**: "die Katalogroute trägt ein
        Feld außerhalb des Modells → rot". The view is made to put a member into
        every symbol that the model does not declare; the answer is not a
        catalog with that member in it — it is no catalog at all.
        """
        original = symbol_catalog_view._symbol

        def with_a_foreign_member(*args: Any, **kwargs: Any) -> dict[str, Any]:
            return {**original(*args, **kwargs), "solutionMd": "x = 3"}

        monkeypatch.setattr(symbol_catalog_view, "_symbol", with_a_foreign_member)

        answer = await client.get(SYMBOL_CATALOG_PATH)

        assert answer.status_code == 503
        assert answer.json()["error"]["details"] == {
            "module": "oracle",
            "reason": symbol_catalog_view.REASON_UNREADABLE,
        }
        assert set(answer.json()) == {"error"}
        assert "solutionMd" not in answer.text and "x = 3" not in answer.text


class TestTheRevision:
    async def test_it_is_a_hash_of_everything_else_in_the_answer(
        self, client: httpx.AsyncClient
    ) -> None:
        body = await catalog_of(client)
        rest = {name: value for name, value in body.items() if name != "revision"}
        canonical = json.dumps(rest, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

        assert body["revision"] == hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    async def test_the_same_catalog_has_the_same_revision(
        self, client: httpx.AsyncClient, app: Any
    ) -> None:
        """Two requests, and an import of the same delivery in between: nothing
        changed, and the revision says so — a client keeps what it holds.
        """
        first = await answer_of(client)
        again = await answer_of(client)
        import_catalog(app.state.datenbank, TAXONOMIE, now=JETZT)
        after_import = await answer_of(client)

        assert first.content == again.content == after_import.content

    @pytest.mark.parametrize("what", CATALOG_CHANGES)
    async def test_it_changes_with_every_change_and_comes_back_with_it(
        self, client: httpx.AsyncClient, app: Any, what: str
    ) -> None:
        """ "…die sich bei jeder Änderung ändert" — a label, an assignment, a card,
        the speech, a base symbol, the stage rule, the fallback language. And
        taken back, the old revision is back: it is a property of the content,
        not a counter somebody has to remember to move.
        """
        before = await catalog_of(client)

        take_back = change(app.state.datenbank, what)
        changed = await catalog_of(client)
        take_back()
        restored = await catalog_of(client)

        assert changed["revision"] != before["revision"], what
        assert changed != before, what
        assert restored["revision"] == before["revision"], what
        assert restored == before, what


def change(datenbank: Datenbank, what: str) -> Callable[[], None]:
    """Makes one change of the kind named and returns how to take it back."""
    files = documents()
    held = facts(files)
    fallback = held.fallback_locale
    other = next(locale for locale in sorted(held.locales) if locale != fallback)
    symbol_id = held.symbol_ids[0]
    record = symbol_record(files, symbol_id)

    def set_symbol(**members: Any) -> None:
        set_symbol_checked(datenbank, SymbolChange(symbol_id=symbol_id, **members), now=JETZT)

    def set_row(key: str, value: str) -> None:
        setze(datenbank, key, value, jetzt=JETZT)

    if what == "a label":
        set_symbol(label={**record["label"], fallback: record["label"][fallback] + " (changed)"})
        return lambda: set_symbol(label=record["label"])
    if what == "a class assignment":
        carried = [name for name in record["class_ids"] if name not in held.stages]
        added = next(name for name in held.topics if name not in carried)
        set_symbol(class_ids=[*carried, added])
        return lambda: set_symbol(class_ids=carried)
    if what == "the stage":
        stage = next(name for name in record["class_ids"] if name in held.stages)
        set_symbol(stage_class_id=next(name for name in held.stages if name != stage))
        return lambda: set_symbol(stage_class_id=stage)
    if what == "a card":
        content = record["explanation_content"][fallback]
        set_symbol(
            texts={fallback: LocaleTexts(content={**content, "summary": "Changed for a probe."})}
        )
        return lambda: set_symbol(texts={fallback: LocaleTexts(content=content)})
    if what == "the speech":
        patterned = next(
            entry
            for entry in files[SYMBOL_DOCUMENT]["symbole"]
            if entry["speech"][fallback]["mode"] == "pattern"
        )
        speech = patterned["speech"][fallback]

        def set_speech(value: dict[str, Any]) -> None:
            set_symbol_checked(
                datenbank,
                SymbolChange(
                    symbol_id=patterned["id"], texts={fallback: LocaleTexts(speech=value)}
                ),
                now=JETZT,
            )

        set_speech(
            {**speech, "alternatives": [*speech["alternatives"], speech["primary"] + " then"]}
        )
        return lambda: set_speech(speech)
    if what == "the base symbols":
        set_row(BASE_SYMBOLS_ROW, ",".join(held.symbol_ids[:3]))
        return lambda: set_row(BASE_SYMBOLS_ROW, BASE_SYMBOLS_DEFAULT)
    if what == "the stage rule":
        set_row(STAGE_RULE_ROW, "exact")
        return lambda: set_row(STAGE_RULE_ROW, "cumulative")
    if what == "the fallback language":
        set_row(FALLBACK_SCHLUESSEL, other)
        return lambda: set_row(FALLBACK_SCHLUESSEL, fallback)
    raise AssertionError(f"no change known as {what!r}")


class TestItSaysNothingAboutTasks:
    """Invariante S: master data and two settings — nothing a solution can move."""

    async def test_a_sheet_and_a_solution_change_no_byte_of_the_answer(
        self, client: httpx.AsyncClient, app: Any
    ) -> None:
        before = await answer_of(client)

        builders.lege_teilaufgabe_an(
            app.state.datenbank, teilaufgabe_id="sub_catalog", aufgabe_id="ex_catalog"
        )
        with_sheet = await answer_of(client)
        builders.lege_loesung_an(app.state.datenbank, teilaufgabe_id="sub_catalog")
        with_solution = await answer_of(client)

        solved = app.state.datenbank.abfragen("SELECT id FROM solutions")
        assert len(solved) >= 1, "the probe wrote no solution"
        assert before.content == with_sheet.content == with_solution.content
        assert before.headers.keys() == with_solution.headers.keys()


class TestWhatCannotBeReadIsARefusal:
    """Never an answer with something left out, never the default in place of a row."""

    @staticmethod
    async def refused(client: httpx.AsyncClient) -> str:
        answer = await client.get(SYMBOL_CATALOG_PATH)
        body = answer.json()

        assert answer.status_code == 503, answer.text[:300]
        assert body["error"]["code"] == "service_not_ready"
        assert set(body) == {"error"}
        return str(body["error"]["details"]["reason"])

    async def test_a_base_symbol_the_catalog_does_not_have(
        self, client: httpx.AsyncClient, app: Any
    ) -> None:
        """The command line writes a row unchecked, on purpose; the reader says
        so — with a reason code, and without the value.
        """
        setze(app.state.datenbank, BASE_SYMBOLS_ROW, "no-such-symbol", jetzt=JETZT)

        assert await self.refused(client) == symbol_catalog_view.REASON_PALETTE_ROW
        assert "no-such-symbol" not in (await client.get(SYMBOL_CATALOG_PATH)).text

    async def test_a_base_symbol_named_twice(self, client: httpx.AsyncClient, app: Any) -> None:
        first = facts().symbol_ids[0]
        setze(app.state.datenbank, BASE_SYMBOLS_ROW, f"{first},{first}", jetzt=JETZT)

        assert await self.refused(client) == symbol_catalog_view.REASON_PALETTE_ROW

    async def test_a_stage_rule_outside_its_two_values(
        self, client: httpx.AsyncClient, app: Any
    ) -> None:
        setze(app.state.datenbank, STAGE_RULE_ROW, "kumulativ", jetzt=JETZT)

        assert await self.refused(client) == symbol_catalog_view.REASON_PALETTE_ROW

    async def test_no_base_symbols_at_all_is_a_choice_and_not_a_refusal(
        self, client: httpx.AsyncClient, app: Any
    ) -> None:
        """Counter-probe: an empty row is inside its range."""
        setze(app.state.datenbank, BASE_SYMBOLS_ROW, "", jetzt=JETZT)

        assert (await catalog_of(client))["baseSymbols"] == []

    async def test_a_database_whose_catalog_went_missing(
        self, client: httpx.AsyncClient, app: Any
    ) -> None:
        app.state.datenbank.ausfuehren("DELETE FROM symbol_catalog_meta")

        assert await self.refused(client) == symbol_catalog_view.REASON_NO_CATALOG


    @pytest.mark.parametrize(
        "damaged",
        DAMAGED_CARDS,
        ids=[name for name, _ in DAMAGED_CARDS],
    )
    async def test_a_card_written_past_the_host_is_a_refusal_and_not_a_500(
        self, damaged: tuple[str, str], client: httpx.AsyncClient, app: Any
    ) -> None:
        """Every write is judged — the import and the console pass the same
        function. A row changed with an SQLite tool is not; the route then says
        `symbol_catalog_unreadable` and hands out nothing, least of all a
        catalog without that card.
        """
        _, content = damaged
        symbol_id = facts().symbol_ids[0]
        app.state.datenbank.ausfuehren(
            "UPDATE symbol_explanations SET content = ? WHERE symbol_id = ? AND locale = ?",
            (content, symbol_id, facts().fallback_locale),
        )

        assert await self.refused(client) == symbol_catalog_view.REASON_UNREADABLE


class TestNeverOnTheOuterWay:
    async def test_from_outside_it_is_the_404_of_a_path_that_does_not_exist(self, app: Any) -> None:
        outer = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=aussen_app(app)), base_url="http://outer.test"
        )
        async with run_lifespan(app), outer:
            knocked = await outer.get(SYMBOL_CATALOG_PATH)
            nowhere = await outer.get(NOWHERE)

        assert knocked.status_code == nowhere.status_code == 404

        def without_id(answer: httpx.Response) -> str:
            return answer.text.replace(answer.headers.get("x-request-id", "-"), "<id>")

        assert without_id(knocked) == without_id(nowhere)
        assert "symbols" not in knocked.text
