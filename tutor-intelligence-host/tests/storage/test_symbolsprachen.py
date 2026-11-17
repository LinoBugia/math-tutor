"""A new language is a data delivery — order 34 §8.2 and §8.3, on the catalog of order 49.

**A standing test, not a one-time demonstration.** A property shown once is open
again at the next order; so the test language `zz` runs through the whole host
chain at every `pytest`.

## What is held here

* **§8.2** — A further language passes the import, the class block and the
  resolution of symbol texts **without a schema file or a line of code being
  changed**.
* **§4.3** — The fallback goes **per field** and is **never silent**: every
  reading form says which language it really delivered.
* **§8.3** — The fallback language can be **switched** without touching code.

## What order 49 changed about it — and what it did not

The texts of a symbol are no longer one sentence per language but a card: typed
content, a speech form, and the Markdown composed from the content. The schema
of the delivery demands the typed part in `de` and `en`
(`symbole-v3.schema.json`, `$defs/locales`). A **further** language is delivered
the way order 34 made possible: as text — a label and a card per language,
without typed content. The fallback language has to be complete in exactly
that: label and card (`app/storage/symbol_forms.py`, module head).

What a further language cannot be without code is *typed*: the fixed words of a
composed card ("Inputs", "Action", …) stand in `symbol_forms.CARD_LABELS`, as
they stand in the checkers of the symbol tree. `test_typed_content_in_a_
language_without_card_words_is_refused` holds that boundary, so that nobody
reads more into "a data delivery" than is true since order 48a.

## The condition everything turns on

For the `zz` run **no schema file and no line of code** is changed. The copy of
the delivery differs from the stock **only** in data files
(`test_only_data_files_differ`), and the schemas it is judged by are the real
ones, read from the symbol tree (`SCHEMA_ROOT`). No test of this file sets a
monkeypatch, and none calls a function with a special way for languages.

## Why `zz` and why with gaps

`zz` is not assigned in ISO 639-1. It comes into being in a **copy** and never
stands in the stock. The copy has gaps on purpose: one symbol without a `zz`
label, one without a `zz` card, one class without a `zz` label. Complete test
material would never trigger the fallback, and so would not check the thing in
question.
"""

from __future__ import annotations

import inspect
import pathlib
from typing import Any

import pytest

from app.storage.datenbank import Datenbank
from app.storage.konfiguration import Konfiguration
from app.storage.symbol_catalog import CatalogError, import_catalog, read_delivery
from app.storage.symbolstammdaten import (
    FALLBACK_SCHLUESSEL,
    Symbolstammdaten,
    loese_auf,
)
from tests.catalog_support import (
    BASE_DOCUMENT,
    CATALOG_FILES,
    CLASS_DOCUMENT,
    MIN_CLASSES,
    MIN_SYMBOLS,
    SCHEMA_ROOT,
    SYMBOL_DOCUMENT,
    ZZ,
    documents,
    facts,
    write_delivery,
)
from tests.conftest import TAXONOMIE

#: The three files a further language may touch: the classes and both symbol files.
DATA_FILES_OF_A_LANGUAGE = (CLASS_DOCUMENT, BASE_DOCUMENT, SYMBOL_DOCUMENT)


def _gaps(files: dict[str, Any]) -> dict[str, str]:
    """The three deliberate gaps — chosen from the data, not wired in."""
    symbols = files[SYMBOL_DOCUMENT]["symbole"]
    offered = facts(files).offered_to_the_model
    return {
        "symbol_without_label": symbols[0]["id"],
        "symbol_without_card": symbols[1]["id"],
        # A class module A is offered — its label is what the class block shows.
        "class_without_label": offered[0],
    }


def _add_zz(files: dict[str, Any], *, complete: bool) -> None:
    """Extends the documents by `zz` — as text, with or without the three gaps."""
    gaps = {} if complete else _gaps(files)
    for record in files[CLASS_DOCUMENT]["klassen"]:
        if record["id"] != gaps.get("class_without_label"):
            record["label"][ZZ] = f"zz-Label {record['id']}"[:40]
        record["description"][ZZ] = f"zz description of {record['id']}, long enough."
    for document in (BASE_DOCUMENT, SYMBOL_DOCUMENT):
        for record in files[document]["symbole"]:
            if record["id"] != gaps.get("symbol_without_label"):
                record["label"][ZZ] = f"zz-Label {record['id']}"[:60]
            if record["id"] != gaps.get("symbol_without_card"):
                record["explanation"][ZZ] = (
                    f"zz explanation of {record['id']}, delivered as text and long enough."
                )


@pytest.fixture
def zz_delivery(tmp_path: pathlib.Path) -> pathlib.Path:
    """A copy of the real delivery, extended by `zz` — with gaps."""
    files = documents()
    assert len(files[CLASS_DOCUMENT]["klassen"]) >= MIN_CLASSES
    assert len(files[SYMBOL_DOCUMENT]["symbole"]) >= MIN_SYMBOLS
    _add_zz(files, complete=False)
    return write_delivery(tmp_path / "delivery", files)


@pytest.fixture
def gaps() -> dict[str, str]:
    return _gaps(documents())


def _switched(
    target: pathlib.Path, *, complete: bool, gap_in_declared: bool = False
) -> pathlib.Path:
    """§8.3: the fallback language switched to `zz` — **data lines**, no code."""
    files = documents()
    declared = facts(files).fallback_locale
    _add_zz(files, complete=complete)
    if gap_in_declared:
        # The declared language of the stock becomes the one with a gap. Only a
        # label can go: the schema demands the cards in `de` and `en`.
        identifier = files[SYMBOL_DOCUMENT]["symbole"][0]["id"]
        for document in (BASE_DOCUMENT, SYMBOL_DOCUMENT):
            for record in files[document]["symbole"]:
                if record["id"] == identifier:
                    del record["label"][declared]
    for document in DATA_FILES_OF_A_LANGUAGE:
        files[document]["fallback_locale"] = ZZ
    return write_delivery(target, files)


class TestTheCondition:
    """No schema file and no line of code — data files only."""

    def test_the_copy_is_the_whole_delivery(self, zz_delivery: pathlib.Path) -> None:
        """Otherwise the comparison below only proved that little was compared."""
        for name in CATALOG_FILES:
            assert (zz_delivery / name).is_file(), name
        assert len(DATA_FILES_OF_A_LANGUAGE) == 3

    def test_only_data_files_differ(self, zz_delivery: pathlib.Path) -> None:
        """The listing without which the claim is not shown."""
        changed = tuple(
            name
            for name in CATALOG_FILES
            if (zz_delivery / name).read_bytes() != (TAXONOMIE / name).read_bytes()
        )

        assert changed == DATA_FILES_OF_A_LANGUAGE

    def test_the_class_block_has_no_default_for_the_language(self) -> None:
        """A silent default `"de"` would be the wiring itself (order 34 §5.2). The
        block goes into an English prompt, the info field shows the learner's
        language. Whoever asks for the block says in which language.
        """
        parameter = inspect.signature(Symbolstammdaten.klassenblock).parameters["sprache"]

        assert parameter.default is inspect.Parameter.empty


class TestANewLanguageRunsThrough:
    """§8.2 — through import, class block and the resolution of symbol texts."""

    def test_the_delivery_passes_the_import_contract(self, zz_delivery: pathlib.Path) -> None:
        delivery = read_delivery(zz_delivery, schemas=SCHEMA_ROOT)
        expected = facts()

        assert delivery.catalog.fallback_locale == expected.fallback_locale
        assert len(delivery.catalog.class_records) == len(expected.class_ids)
        assert len(delivery.catalog.symbol_records) == len(expected.symbol_ids)

    def test_the_import_reports_every_language(
        self, datenbank: Datenbank, zz_delivery: pathlib.Path
    ) -> None:
        report = import_catalog(datenbank, zz_delivery, schemas=SCHEMA_ROOT)
        expected = facts()

        assert frozenset(report.locales) == expected.locales | {ZZ}
        assert report.fallback_locale == expected.fallback_locale
        assert Konfiguration(datenbank).text(FALLBACK_SCHLUESSEL) == expected.fallback_locale

    def test_the_class_block_delivers_zz_and_reports_the_fallback(
        self, datenbank: Datenbank, zz_delivery: pathlib.Path, gaps: dict[str, str]
    ) -> None:
        """The core of §4.3: the fallback is never silent."""
        import_catalog(datenbank, zz_delivery, schemas=SCHEMA_ROOT)
        declared = facts().fallback_locale

        block = Symbolstammdaten(datenbank).klassenblock(ZZ)
        assert len(block) >= MIN_CLASSES

        by_id = {entry.id: entry for entry in block}
        in_zz = [entry for entry in block if entry.sprache == ZZ]
        in_declared = [entry for entry in block if entry.sprache == declared]

        assert len(in_zz) == len(block) - 1
        assert len(in_declared) == 1
        for entry in in_zz:
            assert entry.label.startswith("zz-Label")
        # The one class without a zz label comes back in the declared language —
        # AND SAYS SO.
        gap = by_id[gaps["class_without_label"]]
        assert gap.sprache == declared
        assert not gap.label.startswith("zz-Label")

    def test_the_fallback_goes_per_field_and_not_per_entry(
        self, datenbank: Datenbank, zz_delivery: pathlib.Path, gaps: dict[str, str]
    ) -> None:
        """A half translated symbol shows each of its texts in its own language."""
        import_catalog(datenbank, zz_delivery, schemas=SCHEMA_ROOT)
        declared = facts().fallback_locale
        stammdaten = Symbolstammdaten(datenbank)
        symbols = {symbol.id: symbol for symbol in stammdaten.symbole()}
        assert len(symbols) >= MIN_SYMBOLS

        # The symbol without a zz label: label in the declared language, card in zz.
        without_label = symbols[gaps["symbol_without_label"]]
        label = stammdaten.text_von(without_label.label, ZZ)
        card = stammdaten.text_von(without_label.explanation, ZZ)
        assert label is not None and label.sprache == declared
        assert card is not None and card.sprache == ZZ

        # The symbol without a zz card: exactly the other way round.
        without_card = symbols[gaps["symbol_without_card"]]
        label2 = stammdaten.text_von(without_card.label, ZZ)
        card2 = stammdaten.text_von(without_card.explanation, ZZ)
        assert label2 is not None and label2.sprache == ZZ
        assert card2 is not None and card2.sprache == declared

    def test_a_completely_translated_symbol_falls_back_nowhere(
        self, datenbank: Datenbank, zz_delivery: pathlib.Path, gaps: dict[str, str]
    ) -> None:
        """Counter-probe: otherwise the test above only proved that it always falls back."""
        import_catalog(datenbank, zz_delivery, schemas=SCHEMA_ROOT)
        stammdaten = Symbolstammdaten(datenbank)

        complete = [
            symbol for symbol in stammdaten.symbole() if symbol.id not in gaps.values()
        ]
        assert len(complete) >= MIN_SYMBOLS - 2

        for symbol in complete:
            for texts in (symbol.label, symbol.explanation):
                resolved = stammdaten.text_von(texts, ZZ)
                assert resolved is not None and resolved.sprache == ZZ, symbol.id

    def test_an_unknown_language_falls_back_completely(
        self, datenbank: Datenbank, zz_delivery: pathlib.Path
    ) -> None:
        """And says so — a language that does not exist is no error."""
        import_catalog(datenbank, zz_delivery, schemas=SCHEMA_ROOT)
        declared = facts().fallback_locale

        block = Symbolstammdaten(datenbank).klassenblock("qq")

        assert len(block) >= MIN_CLASSES
        assert {entry.sprache for entry in block} == {declared}

    def test_the_card_of_a_further_language_is_stored_as_text_without_typed_content(
        self, datenbank: Datenbank, zz_delivery: pathlib.Path
    ) -> None:
        """What "delivered as text" means in the tables: a card row whose typed
        columns are empty — and the typed languages keep theirs.
        """
        import_catalog(datenbank, zz_delivery, schemas=SCHEMA_ROOT)
        expected = facts()

        def count(where: str) -> int:
            row = datenbank.eine_zeile(
                f"SELECT COUNT(*) FROM symbol_explanations WHERE {where}"  # noqa: S608
            )
            assert row is not None
            return int(row[0])

        assert count(f"locale = '{ZZ}' AND content IS NULL") == len(expected.symbol_ids) - 1
        assert count(f"locale = '{ZZ}' AND content IS NOT NULL") == 0
        assert count(f"locale != '{ZZ}' AND content IS NOT NULL") == len(
            expected.symbol_ids
        ) * len(expected.locales)

    def test_typed_content_in_a_language_without_card_words_is_refused(
        self, tmp_path: pathlib.Path
    ) -> None:
        """The boundary of "a data delivery" since order 48a — said, not hidden.

        Typed content needs the fixed words of the card in its language. A
        delivery that brings typed `zz` content is refused and told the way that
        works: the card as text.
        """
        files = documents()
        declared = facts(files).fallback_locale
        _add_zz(files, complete=True)
        record = files[SYMBOL_DOCUMENT]["symbole"][0]
        for member in ("format_reason", "explanation_content", "speech"):
            record[member][ZZ] = record[member][declared]

        with pytest.raises(CatalogError) as caught:
            read_delivery(write_delivery(tmp_path, files), schemas=SCHEMA_ROOT)

        message = str(caught.value)
        assert f"{record['id']}.explanation_content.{ZZ}" in message
        assert "no card labels" in message


class TestTheFallbackLanguageCanBeSwitched:
    """§8.3 — without code; the one line stands in the delivery."""

    def test_zz_as_fallback_is_demanded_and_taken_over(
        self, datenbank: Datenbank, tmp_path: pathlib.Path
    ) -> None:
        """`fallback_locale` on zz, zz complete, the former language with a gap."""
        source = _switched(tmp_path, complete=True, gap_in_declared=True)
        gapped = documents()[SYMBOL_DOCUMENT]["symbole"][0]["id"]

        report = import_catalog(datenbank, source, schemas=SCHEMA_ROOT)

        assert report.fallback_locale == ZZ
        assert Konfiguration(datenbank).text(FALLBACK_SCHLUESSEL) == ZZ
        stammdaten = Symbolstammdaten(datenbank)
        assert stammdaten.fallback_locale == ZZ
        # The fallback goes to zz now — also for the entry that lacks the former
        # language.
        block = stammdaten.klassenblock("qq")
        assert len(block) >= MIN_CLASSES
        assert {entry.sprache for entry in block} == {ZZ}
        symbols = {symbol.id: symbol for symbol in stammdaten.symbole()}
        resolved = stammdaten.text_von(symbols[gapped].label, "qq")
        assert resolved is not None and resolved.sprache == ZZ

    def test_a_gap_in_the_declared_language_is_refused(
        self, datenbank: Datenbank, tmp_path: pathlib.Path, gaps: dict[str, str]
    ) -> None:
        """The counter-probe to §8.3 — with a message that names the symbol.

        Without it the test above only proved that a check runs, not that it
        finds something.
        """
        source = _switched(tmp_path, complete=False)

        with pytest.raises(CatalogError) as caught:
            import_catalog(datenbank, source, schemas=SCHEMA_ROOT)

        message = "; ".join(caught.value.findings)
        assert repr(ZZ) in message
        assert f"{gaps['symbol_without_label']}.label" in message
        assert f"{gaps['symbol_without_card']}.explanation" in message
        assert f"classes/{gaps['class_without_label']}.label" in message
        assert datenbank.abfragen("SELECT id FROM symbols") == []


class TestTheResolutionItself:
    """`loese_auf()` without a database — the one place a text falls back."""

    def test_the_language_asked_for_wins(self) -> None:
        result = loese_auf({"de": "deutsch", "en": "english"}, "en", "de")

        assert result is not None
        assert (result.text, result.sprache) == ("english", "en")

    def test_the_fallback_names_the_language_delivered(self) -> None:
        result = loese_auf({"de": "deutsch"}, "en", "de")

        assert result is not None
        assert (result.text, result.sprache) == ("deutsch", "de")

    def test_without_both_there_is_no_substitute_text(self) -> None:
        """An empty text would be a translation nobody wrote."""
        assert loese_auf({"fr": "francais"}, "en", "de") is None
        assert loese_auf({}, "en", "de") is None
