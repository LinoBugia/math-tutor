"""The import of the symbol catalog (order 49 §1; before it: order 27 §3.4).

What is held here:

* The real delivery passes its own import contract, and **what is written is
  what was delivered** — every number asked of `tests/catalog_support.facts()`,
  which reads the files with `json` alone. No number of the delivery is written
  down in this file.
* The three schemas are the **import contract**: a delivery that breaks one is
  refused before a row is written.
* What a schema cannot say is asked too: classes of the right kind, exactly one
  stage, no empty class, a complete fallback language, two symbol files that
  agree.
* The import is **one transaction** and repeatable.

## Why the real delivery is demanded and never skipped

`symbol-taxonomie/` is the sister tree. A `skip` when it is missing would be the
silent empty set of finding B-1: green without having checked anything. If it
is missing, these tests are red and say so.
"""

from __future__ import annotations

import dataclasses
import json
import pathlib
from typing import Any

import pytest

from app.storage.datenbank import Datenbank
from app.storage.konfiguration import Konfiguration
from app.storage.schemapruefung import LieferungUngueltigError
from app.storage.symbol_catalog import (
    SCHEMA_OF,
    CatalogError,
    import_catalog,
    read_catalog,
    read_delivery,
)
from app.storage.symbolstammdaten import (
    FALLBACK_SCHLUESSEL,
    NOTATION,
    STAGE,
    SUPERCLASS,
    TOPIC,
    LieferungError,
    Symbolstammdaten,
    kind_of,
)
from tests.catalog_support import (
    BASE_DOCUMENT,
    CATALOG_FILES,
    CATALOG_SCHEMAS,
    CLASS_DOCUMENT,
    MIGRATION_DOCUMENT,
    ORDER_DOCUMENT,
    SCHEMA_ROOT,
    SYMBOL_DOCUMENT,
    ZZ,
    base_record,
    documents,
    facts,
    mutated,
    symbol_record,
)
from tests.conftest import TAXONOMIE

#: The tables the import owns. A dump of all of them is "the state of the catalog".
CATALOG_TABLES = (
    "symbol_classes",
    "symbols",
    "symbol_class_members",
    "symbol_explanations",
    "symbol_writing_order",
    "symbol_class_migration",
    "symbol_catalog_meta",
)


def dump(datenbank: Datenbank) -> dict[str, list[tuple[Any, ...]]]:
    """Every row of every catalog table — comparable, and not through the reader."""
    state: dict[str, list[tuple[Any, ...]]] = {}
    for table in CATALOG_TABLES:
        rows = datenbank.abfragen(f"SELECT * FROM {table}")  # noqa: S608 - names from the tuple
        # `repr` as the key: a column holds `None` in one row and a text in the next.
        state[table] = sorted((tuple(row) for row in rows), key=repr)
    return state


def refused(source: pathlib.Path) -> str:
    """The message with which a delivery is refused — a delivery that passes is a
    failed test, and so is one refused for a reason nobody can read.
    """
    with pytest.raises((CatalogError, LieferungUngueltigError)) as caught:
        read_delivery(source, schemas=SCHEMA_ROOT)
    return str(caught.value)


class TestTheGroundSetsHold:
    def test_the_file_lists_are_what_a_delivery_consists_of(self) -> None:
        """Bounds of the two lists every test below iterates."""
        assert len(CATALOG_FILES) == 5
        assert len(CATALOG_SCHEMAS) == 4
        assert len(CATALOG_TABLES) == 7

    def test_the_delivery_lies_there(self) -> None:
        """Without it everything below would be a test over nothing.

        The sister tree is derived from `tests/baum.py`, not from the working
        directory — otherwise this test meant something else per start folder.
        """
        assert TAXONOMIE.is_dir(), f"the symbol tree is missing: {TAXONOMIE}"
        for name in CATALOG_FILES:
            assert (TAXONOMIE / name).is_file(), name
        for name in CATALOG_SCHEMAS:
            assert (SCHEMA_ROOT / name).is_file(), name

    def test_the_host_and_the_tests_name_the_same_files(self) -> None:
        """The list of the tests is a second spelling on purpose — and must not
        drift from the one the import reads.
        """
        from app.storage.symbol_catalog import DELIVERY_FILES, REFERENCED_SCHEMAS, SCHEMA_OF

        assert tuple(DELIVERY_FILES) == CATALOG_FILES
        assert {*SCHEMA_OF.values(), *REFERENCED_SCHEMAS} == set(CATALOG_SCHEMAS)


class TestTheRealDelivery:
    """Order 49 §1 on the data orders 47 to 53 delivered."""

    def test_the_delivery_passes_its_own_import_contract(self) -> None:
        delivery = read_delivery(TAXONOMIE)
        expected = facts()

        assert len(delivery.catalog.class_records) == len(expected.class_ids)
        assert len(delivery.catalog.symbol_records) == len(expected.symbol_ids)
        assert delivery.catalog.fallback_locale == expected.fallback_locale
        assert sorted(delivery.files) == sorted(CATALOG_FILES)

    def test_the_import_reports_what_the_delivery_holds(self, datenbank: Datenbank) -> None:
        report = import_catalog(datenbank, TAXONOMIE)
        expected = facts()

        assert report.classes == len(expected.class_ids)
        assert report.classes_by_kind == {
            SUPERCLASS: len(expected.superclasses),
            TOPIC: len(expected.topics),
            NOTATION: len(expected.notation),
            STAGE: len(expected.stages),
        }
        assert report.symbols == len(expected.symbol_ids)
        assert report.explanations_by_kind == expected.forms
        assert sum(report.explanations_by_kind.values()) == len(expected.symbol_ids)
        assert report.memberships == expected.assignments
        assert report.order_entries == expected.order_ranks
        assert report.migration_lines == expected.migration_lines
        assert report.fallback_locale == expected.fallback_locale
        assert frozenset(report.locales) == expected.locales
        assert report.overwritten == ()

    def test_the_numbers_stand_in_the_database_too(self, datenbank: Datenbank) -> None:
        """The report could count without having written — so the rows are counted."""
        import_catalog(datenbank, TAXONOMIE)
        expected = facts()

        def count(sql: str) -> int:
            row = datenbank.eine_zeile(sql)
            assert row is not None
            return int(row[0])

        assert count("SELECT COUNT(*) FROM symbol_classes") == len(expected.class_ids)
        assert count("SELECT COUNT(*) FROM symbols") == len(expected.symbol_ids)
        # One stage per symbol is a column; every other class is a membership row.
        assert count("SELECT COUNT(*) FROM symbol_class_members") == (
            expected.assignments - len(expected.symbol_ids)
        )
        # One card per symbol and language.
        assert count("SELECT COUNT(*) FROM symbol_explanations") == (
            len(expected.symbol_ids) * len(expected.locales)
        )
        assert count("SELECT COUNT(*) FROM symbol_explanations WHERE content IS NOT NULL") == len(
            expected.symbol_ids
        ) * len(expected.locales)
        assert count("SELECT COUNT(*) FROM symbol_writing_order") == expected.order_ranks
        assert (
            count("SELECT COUNT(DISTINCT old_class_id) FROM symbol_class_migration")
            == expected.migration_lines
        )

    def test_every_symbol_has_exactly_one_stage_and_it_is_a_stage(
        self, datenbank: Datenbank
    ) -> None:
        """ "Symbole mit … **genau einer** Stufe" (order 49 §1) — a column, and the
        database holds it to the axis.
        """
        import_catalog(datenbank, TAXONOMIE)
        expected = facts()

        stages = {
            str(row["stage_class_id"])
            for row in datenbank.abfragen("SELECT stage_class_id FROM symbols")
        }
        assert stages == set(expected.stages)
        members = {
            str(row["class_id"])
            for row in datenbank.abfragen("SELECT DISTINCT class_id FROM symbol_class_members")
        }
        assert members <= set(expected.topics) | set(expected.notation)
        assert not members & set(expected.stages)

    def test_no_topic_class_is_empty(self, datenbank: Datenbank) -> None:
        """ "51 Themenklassen ohne leere" — the count from the delivery, the
        emptiness from the rows.
        """
        import_catalog(datenbank, TAXONOMIE)
        expected = facts()

        stammdaten = Symbolstammdaten(datenbank)
        for topic in expected.topics:
            assert len(stammdaten.symbole_der_klasse(topic)) == expected.members[topic], topic
            assert expected.members[topic] >= 1, topic
        # A superclass is navigation: no symbol carries one.
        for superclass in expected.superclasses:
            assert stammdaten.symbole_der_klasse(superclass) == [], superclass

    def test_the_declared_fallback_language_goes_into_config(self, datenbank: Datenbank) -> None:
        """One source, one copy with a named owner (order 34 §4.3). The reader takes
        its fallback from there — so the import must write the row, also on a
        database nobody has called `konfiguration-anlegen` on.
        """
        import_catalog(datenbank, TAXONOMIE)
        expected = facts()

        assert Konfiguration(datenbank).text(FALLBACK_SCHLUESSEL) == expected.fallback_locale
        assert Symbolstammdaten(datenbank).fallback_locale == expected.fallback_locale

    def test_the_fallback_language_is_really_complete(self) -> None:
        """Declared is not complete — so it is looked at, in the files."""
        files = documents()
        fallback = facts(files).fallback_locale

        for record in files[CLASS_DOCUMENT]["klassen"]:
            assert record["label"][fallback].strip() and record["description"][fallback].strip()
        for record in files[SYMBOL_DOCUMENT]["symbole"]:
            assert record["label"][fallback].strip() and record["explanation"][fallback].strip()

    def test_running_twice_gives_the_same_state(self, datenbank: Datenbank) -> None:
        import_catalog(datenbank, TAXONOMIE)
        first = dump(datenbank)

        second = import_catalog(datenbank, TAXONOMIE)

        assert dump(datenbank) == first
        assert second.symbols == len(facts().symbol_ids)

    def test_what_is_read_back_is_what_was_delivered(self, datenbank: Datenbank) -> None:
        """The five documents, equal member for member — the ground of the round trip."""
        import_catalog(datenbank, TAXONOMIE)

        stored = read_catalog(datenbank).documents()
        delivered = documents()

        for name in CATALOG_FILES:
            assert stored[name] == delivered[name], name


class TestWhatAClassIs:
    """One axis, four kinds — and the delivery says which (order 49 §1)."""

    def test_the_kind_is_derived_at_exactly_one_place(self) -> None:
        assert kind_of("stufe", None, None) == STAGE
        assert kind_of("fach", "notation", None) == NOTATION
        assert kind_of("fach", "fach", "some-superclass") == TOPIC
        assert kind_of("fach", "fach", None) == SUPERCLASS

    def test_the_stored_classes_have_the_kinds_of_the_delivery(self, datenbank: Datenbank) -> None:
        import_catalog(datenbank, TAXONOMIE)
        expected = facts()

        by_kind: dict[str, list[str]] = {}
        for klasse in Symbolstammdaten(datenbank).klassen():
            by_kind.setdefault(klasse.kind, []).append(klasse.id)

        assert by_kind[SUPERCLASS] == list(expected.superclasses)
        assert by_kind[TOPIC] == list(expected.topics)
        assert by_kind[NOTATION] == list(expected.notation)
        assert by_kind[STAGE] == list(expected.stages)

    def test_the_classes_come_in_the_order_of_the_delivery(self, datenbank: Datenbank) -> None:
        """ "Die Reihenfolge der fünf Stufen kommt aus den Daten" (order 49 §2)."""
        import_catalog(datenbank, TAXONOMIE)

        stored = [klasse.id for klasse in Symbolstammdaten(datenbank).klassen()]

        assert stored == list(facts().class_ids)

    def test_a_topic_names_its_superclass(self, datenbank: Datenbank) -> None:
        import_catalog(datenbank, TAXONOMIE)
        expected = facts()

        parents = {
            klasse.id: klasse.parent_id
            for klasse in Symbolstammdaten(datenbank).klassen()
            if klasse.kind == TOPIC
        }

        assert len(parents) == len(expected.topics)
        assert set(parents.values()) == set(expected.superclasses)

    def test_the_axis_of_a_notation_group_stays_fach(self, datenbank: Datenbank) -> None:
        """No third axis — a mark at the class (decision V-5, kept by order 47)."""
        import_catalog(datenbank, TAXONOMIE)
        expected = facts()
        classes = {klasse.id: klasse for klasse in Symbolstammdaten(datenbank).klassen()}

        assert len(expected.notation) >= 1
        for name in expected.notation:
            assert classes[name].axis == "fach"
            assert classes[name].art == "notation"


class TestTheClassBlockOfModuleA:
    """Order 49 §3: topics and stages — and the reason the notation groups stay out."""

    def test_the_block_holds_exactly_the_topics_and_the_stages(self, datenbank: Datenbank) -> None:
        import_catalog(datenbank, TAXONOMIE)
        expected = facts()

        block = Symbolstammdaten(datenbank).klassenblock(expected.fallback_locale)

        assert [entry.id for entry in block] == list(expected.offered_to_the_model)
        assert len(block) == len(expected.topics) + len(expected.stages)
        named = {entry.id for entry in block}
        assert not named & set(expected.notation)
        assert not named & set(expected.superclasses)

    def test_an_entry_carries_exactly_one_text(self, datenbank: Datenbank) -> None:
        """The block travels with every module A run; a description per class would
        be a multiple of tokens for something the model does not need to choose.
        `sprache` is no prompt text but the report of what was delivered.
        """
        import_catalog(datenbank, TAXONOMIE)
        expected = facts()
        stammdaten = Symbolstammdaten(datenbank)

        block = stammdaten.klassenblock(expected.fallback_locale)

        assert {feld.name for feld in dataclasses.fields(block[0])} == {"id", "label", "sprache"}
        descriptions = {
            klasse.description[expected.fallback_locale] for klasse in stammdaten.klassen()
        }
        for entry in block:
            assert entry.label not in descriptions

    def test_the_symbols_of_a_notation_group_are_there_all_the_same(
        self, datenbank: Datenbank
    ) -> None:
        """Not offered to the model is not gone: the client shows them itself."""
        import_catalog(datenbank, TAXONOMIE)
        expected = facts()
        stammdaten = Symbolstammdaten(datenbank)

        for name in expected.notation:
            assert len(stammdaten.symbole_der_klasse(name)) == expected.members[name]
            assert expected.members[name] >= 1

    def test_a_subexercise_can_name_topics_notation_groups_and_stages(
        self, datenbank: Datenbank
    ) -> None:
        import_catalog(datenbank, TAXONOMIE)
        expected = facts()

        namable = Symbolstammdaten(datenbank).namable_class_ids()

        assert namable == expected.namable
        assert not namable & set(expected.superclasses)

    def test_an_empty_catalog_gives_no_block_but_a_refusal(self, datenbank: Datenbank) -> None:
        """A migrated database without an import: module A must not get an empty
        block — it would pay for a run whose every class is thrown away.
        """
        from app.storage.konfiguration import lege_vorgaben_an
        from tests.conftest import JETZT

        lege_vorgaben_an(datenbank, jetzt=JETZT)

        with pytest.raises(LieferungError, match="symbol-catalog-import"):
            Symbolstammdaten(datenbank).klassenblock("en")


class TestTheSchemasAreTheImportContract:
    """A broken delivery is found instead of written — by the three schemas."""

    def test_a_required_member_is_missing(self, tmp_path: pathlib.Path) -> None:
        def change(files: dict[str, Any]) -> None:
            del files[CLASS_DOCUMENT]["klassen"][0]["label"]

        assert "label" in refused(mutated(tmp_path, change))

    def test_a_foreign_member_is_found(self, tmp_path: pathlib.Path) -> None:
        def change(files: dict[str, Any]) -> None:
            files[SYMBOL_DOCUMENT]["symbole"][0]["heimlich"] = "ja"

        assert "heimlich" in refused(mutated(tmp_path, change))

    def test_a_foreign_member_in_the_superseded_file_is_found_too(
        self, tmp_path: pathlib.Path
    ) -> None:
        """`symbole-v2.schema.json` is part of the contract the order names."""

        def change(files: dict[str, Any]) -> None:
            files[BASE_DOCUMENT]["symbole"][0]["heimlich"] = "ja"

        assert "heimlich" in refused(mutated(tmp_path, change))

    def test_an_explanation_shorter_than_the_schema_allows_is_found(
        self, tmp_path: pathlib.Path
    ) -> None:
        """The bound is the schema's own (`lokalisierteErklaerung`), read here —
        the successor of the test that held it for the first vocabulary.
        """
        schema = json.loads((SCHEMA_ROOT / "symbole.schema.json").read_text(encoding="utf-8"))
        shortest = schema["$defs"]["lokalisierteErklaerung"]["additionalProperties"]["minLength"]
        assert shortest >= 2
        fallback = facts().fallback_locale

        def change(files: dict[str, Any]) -> None:
            files[BASE_DOCUMENT]["symbole"][0]["explanation"][fallback] = "x" * (shortest - 1)

        assert "kuerzer als" in refused(mutated(tmp_path, change))

    def test_a_broken_pattern_is_found(self, tmp_path: pathlib.Path) -> None:
        def change(files: dict[str, Any]) -> None:
            files[CLASS_DOCUMENT]["klassen"][0]["id"] = "Gross Geschrieben"

        assert "passt nicht auf" in refused(mutated(tmp_path, change))

    def test_an_unusable_locale_is_found(self, tmp_path: pathlib.Path) -> None:
        """The locale pattern of order 34 §4.2 — a PATTERN, no list of languages."""
        for number, broken in enumerate(("DE", "deutsch", "de_AT", "d")):

            def change(files: dict[str, Any], locale: str = broken) -> None:
                for document in (BASE_DOCUMENT, SYMBOL_DOCUMENT):
                    files[document]["symbole"][0]["label"][locale] = "Etwas"

            assert "passt nicht auf" in refused(mutated(tmp_path / str(number), change)), broken

    def test_a_valid_further_language_passes(self, tmp_path: pathlib.Path) -> None:
        """Counter-probe: otherwise the test above only proved that everything is
        refused. `pt-BR` and `zz` stand nowhere in a schema.
        """
        for locale in ("pt-BR", ZZ):

            def change(files: dict[str, Any], locale: str = locale) -> None:
                for document in (BASE_DOCUMENT, SYMBOL_DOCUMENT):
                    files[document]["symbole"][0]["label"][locale] = "Etwas"

            delivery = read_delivery(mutated(tmp_path / locale, change), schemas=SCHEMA_ROOT)

            assert delivery.catalog.symbol_records[0]["label"][locale] == "Etwas"

    def test_an_empty_language_object_is_found(self, tmp_path: pathlib.Path) -> None:
        """A symbol without any label would be a key without a caption."""

        def change(files: dict[str, Any]) -> None:
            for document in (BASE_DOCUMENT, SYMBOL_DOCUMENT):
                files[document]["symbole"][0]["label"] = {}

        assert "mindestens 1" in refused(mutated(tmp_path, change))

    def test_a_typed_block_of_another_form_is_found(self, tmp_path: pathlib.Path) -> None:
        """The conditional part of the V3 schema (`allOf` over `if`/`then`): the
        block must be the one of `explanation_kind`.
        """

        files = documents()
        declared = files[SYMBOL_DOCUMENT]["symbole"][0]["explanation_kind"]
        other = next(form for form in sorted(facts(files).forms) if form != declared)

        def change(changed: dict[str, Any]) -> None:
            changed[SYMBOL_DOCUMENT]["symbole"][0]["explanation_kind"] = other

        message = refused(mutated(tmp_path, change))

        # Both halves of the condition: the block of the new form is demanded,
        # and the block that is there is not allowed.
        assert f"Pflichtfeld '{other}' fehlt" in message
        assert f"{declared}: must not be there" in message

    def test_a_schema_keyword_the_checker_does_not_know_stops_the_import(
        self, tmp_path: pathlib.Path, datenbank: Datenbank
    ) -> None:
        """Counter-probe 3 of the order, at the import: "ein Schlüsselwort im
        Schema, das der Prüfer nicht kennt → laut abgewiesen, nicht
        übersprungen". The delivery itself is in order — only the contract asks
        for something this host cannot check, at a member no delivery has: a
        checker that looked at keywords only where data arrive would pass it.
        """
        schemas = tmp_path / "schemas"
        schemas.mkdir()
        for name in CATALOG_SCHEMAS:
            schema = json.loads((SCHEMA_ROOT / name).read_text(encoding="utf-8"))
            if name == SCHEMA_OF[SYMBOL_DOCUMENT]:
                assert "never_delivered" not in documents()[SYMBOL_DOCUMENT]
                schema["properties"]["never_delivered"] = {"unevaluatedItems": False}
            (schemas / name).write_text(json.dumps(schema), encoding="utf-8")
        before = dump(datenbank)

        with pytest.raises(CatalogError) as refused_import:
            import_catalog(datenbank, TAXONOMIE, schemas=schemas)

        message = str(refused_import.value)
        assert f"{SCHEMA_OF[SYMBOL_DOCUMENT]} cannot be applied by this host" in message
        assert "unevaluatedItems" in message
        assert dump(datenbank) == before
        # The same schemas without the keyword pass: it was the keyword.
        import_catalog(datenbank, TAXONOMIE, schemas=SCHEMA_ROOT)

    def test_a_schema_that_is_missing_is_a_refusal_not_a_pass(self, tmp_path: pathlib.Path) -> None:
        """Without `schemas=` the schemas are expected next to the files: no
        directory there is said with the option that names another one, and a
        directory that lacks one of the schemas is as much a refusal.
        """
        source = mutated(tmp_path, lambda files: None)

        with pytest.raises(CatalogError, match=r"No schemas at .*name theirs with --schemas"):
            read_delivery(source)

        (source / "schema").mkdir()
        with pytest.raises(CatalogError, match="File not readable"):
            read_delivery(source)


class TestWhatASchemaCannotSay:
    """The questions `judge_catalog()` asks around the schemas."""

    def test_an_unknown_class_at_a_symbol_is_found(self, tmp_path: pathlib.Path) -> None:
        def change(files: dict[str, Any]) -> None:
            identifier = files[SYMBOL_DOCUMENT]["symbole"][0]["id"]
            for record in (symbol_record(files, identifier), base_record(files, identifier)):
                record["class_ids"].append("gibt-es-nicht")

        assert "unknown classes ['gibt-es-nicht']" in refused(mutated(tmp_path, change))

    def test_a_superclass_at_a_symbol_is_found(self, tmp_path: pathlib.Path) -> None:
        """A superclass is navigation. The schema lets it through: it is a class id."""

        def change(files: dict[str, Any]) -> None:
            identifier = files[SYMBOL_DOCUMENT]["symbole"][0]["id"]
            superclass = facts(files).superclasses[0]
            for record in (symbol_record(files, identifier), base_record(files, identifier)):
                record["class_ids"].append(superclass)

        assert "superclasses" in refused(mutated(tmp_path, change))

    def test_a_second_stage_at_a_symbol_is_found(self, tmp_path: pathlib.Path) -> None:
        def change(files: dict[str, Any]) -> None:
            identifier = files[SYMBOL_DOCUMENT]["symbole"][0]["id"]
            carried = symbol_record(files, identifier)["class_ids"]
            other = next(stage for stage in facts(files).stages if stage not in carried)
            for record in (symbol_record(files, identifier), base_record(files, identifier)):
                record["class_ids"].append(other)

        assert "exactly one stage, carries 2" in refused(mutated(tmp_path, change))

    def test_a_symbol_without_a_stage_is_found(self, tmp_path: pathlib.Path) -> None:
        def change(files: dict[str, Any]) -> None:
            identifier = files[SYMBOL_DOCUMENT]["symbole"][0]["id"]
            stages = set(facts(files).stages)
            for record in (symbol_record(files, identifier), base_record(files, identifier)):
                record["class_ids"] = [name for name in record["class_ids"] if name not in stages]

        assert "exactly one stage, carries 0" in refused(mutated(tmp_path, change))

    def test_a_class_without_a_symbol_is_found(self, tmp_path: pathlib.Path) -> None:
        """It would stand in the class block of every module A run and show nothing."""

        def change(files: dict[str, Any]) -> None:
            classes = files[CLASS_DOCUMENT]["klassen"]
            template = next(record for record in classes if record.get("parent_id"))
            # In front of the first class that is no topic: the schema knows no
            # order, the file has one, and the probe keeps it.
            place = next(
                index for index, record in enumerate(classes) if record.get("art") == "notation"
            )
            classes.insert(place, {**template, "id": "leere-klasse", "name": "leere-klasse"})

        message = refused(mutated(tmp_path, change))

        assert "classes without a single symbol: ['leere-klasse']" in message

    def test_a_gap_in_the_declared_language_is_found(self, tmp_path: pathlib.Path) -> None:
        """Named with the symbol — and **not** checked in a schema as a literal
        language: the fallback language is data (order 34 §4.3).
        """
        files = documents()
        fallback = facts(files).fallback_locale
        identifier = files[SYMBOL_DOCUMENT]["symbole"][0]["id"]

        def change(changed: dict[str, Any]) -> None:
            for record in (symbol_record(changed, identifier), base_record(changed, identifier)):
                del record["label"][fallback]

        message = refused(mutated(tmp_path, change))

        assert f"{identifier}.label" in message
        assert repr(fallback) in message

    def test_two_declared_fallback_languages_are_an_error(self, tmp_path: pathlib.Path) -> None:
        """The host writes ONE config row; two statements would be two truths."""

        def change(files: dict[str, Any]) -> None:
            files[CLASS_DOCUMENT]["fallback_locale"] = ZZ

        assert "one fallback language" in refused(mutated(tmp_path, change))

    def test_the_two_symbol_files_must_agree(self, tmp_path: pathlib.Path) -> None:
        """A label that reads differently in the superseded file would be a second
        truth about it.
        """
        files = documents()
        fallback = facts(files).fallback_locale
        identifier = files[SYMBOL_DOCUMENT]["symbole"][0]["id"]

        def change(changed: dict[str, Any]) -> None:
            base_record(changed, identifier)["label"][fallback] = "Another label"

        message = refused(mutated(tmp_path, change))

        assert identifier in message
        assert "differs from" in message

    def test_a_card_that_is_not_its_content_is_found(self, tmp_path: pathlib.Path) -> None:
        """The visible card is derived from the typed content — a delivered card
        that says something else is refused, with the symbol and the language.
        """
        files = documents()
        fallback = facts(files).fallback_locale
        identifier = files[SYMBOL_DOCUMENT]["symbole"][0]["id"]

        def change(changed: dict[str, Any]) -> None:
            symbol_record(changed, identifier)["explanation"][fallback] += " And one more word."

        message = refused(mutated(tmp_path, change))

        assert f"{identifier}.explanation.{fallback}" in message
        assert "not the composition" in message

    def test_a_symbol_missing_in_the_writing_order_is_found(self, tmp_path: pathlib.Path) -> None:
        def change(files: dict[str, Any]) -> None:
            files[ORDER_DOCUMENT]["symbols"].pop()

        assert "every symbol exactly once" in refused(mutated(tmp_path, change))

    def test_a_migration_line_that_names_nothing_is_found(self, tmp_path: pathlib.Path) -> None:
        """ "Eine Migrationszeile, die nicht eindeutig ist" — the stop rule of the
        order, held as a refusal of the delivery.
        """
        files = documents()
        line = next(iter(files[MIGRATION_DOCUMENT]))

        def change(changed: dict[str, Any]) -> None:
            changed[MIGRATION_DOCUMENT][line] = []

        message = refused(mutated(tmp_path, change))

        assert line in message
        assert "names no class" in message

    def test_a_migration_line_onto_a_superclass_is_found(self, tmp_path: pathlib.Path) -> None:
        files = documents()
        line = next(iter(files[MIGRATION_DOCUMENT]))
        superclass = facts(files).superclasses[0]

        def change(changed: dict[str, Any]) -> None:
            changed[MIGRATION_DOCUMENT][line] = [superclass]

        message = refused(mutated(tmp_path, change))

        assert line in message
        assert "no classes a subexercise can name" in message

    def test_a_migration_line_that_stands_twice_is_found(self, tmp_path: pathlib.Path) -> None:
        """`json` keeps the last of two equal keys and says nothing — the import does."""
        source = mutated(tmp_path, lambda files: None)
        path = source / MIGRATION_DOCUMENT
        text = path.read_text(encoding="utf-8")
        line = next(iter(documents()[MIGRATION_DOCUMENT]))
        doubled = text.replace("{", "{\n  " + f'"{line}": ["{facts().topics[0]}"],', 1)
        path.write_text(doubled, encoding="utf-8")

        with pytest.raises(CatalogError, match="duplicate member"):
            read_delivery(source, schemas=SCHEMA_ROOT)


class TestTheImportIsOneTransaction:
    def test_a_broken_delivery_is_not_written_by_half(
        self, datenbank: Datenbank, tmp_path: pathlib.Path
    ) -> None:
        import_catalog(datenbank, TAXONOMIE)
        before = dump(datenbank)

        def change(files: dict[str, Any]) -> None:
            files[SYMBOL_DOCUMENT]["symbole"][-1]["heimlich"] = "ja"

        with pytest.raises((CatalogError, LieferungUngueltigError)):
            import_catalog(datenbank, mutated(tmp_path, change), schemas=SCHEMA_ROOT)

        assert dump(datenbank) == before

    def test_a_failure_while_writing_leaves_the_state_it_found(
        self, datenbank: Datenbank, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The catalog is written before the class lists are moved; a failure in
        the second half must take the first half with it.
        """
        from app.storage import symbol_catalog

        import_catalog(datenbank, TAXONOMIE)
        before = dump(datenbank)

        def fail(*args: object, **kwargs: object) -> None:
            raise CatalogError("probe: the second half fails")

        monkeypatch.setattr(symbol_catalog, "_move_class_vocabulary", fail)
        changed = mutated(
            tmp_path,
            lambda files: files[CLASS_DOCUMENT]["klassen"][0]["label"].update({ZZ: "Probe"}),
        )
        with pytest.raises(CatalogError, match="second half"):
            import_catalog(datenbank, changed, schemas=SCHEMA_ROOT)

        assert dump(datenbank) == before


class TestTheImportWritesTheCompleteState:
    """What a delivery no longer holds is gone with it — otherwise a class stayed
    that module A can offer and the client cannot resolve.
    """

    def test_a_changed_label_is_taken_over(
        self, datenbank: Datenbank, tmp_path: pathlib.Path
    ) -> None:
        import_catalog(datenbank, TAXONOMIE)
        expected = facts()
        topic = expected.topics[0]

        def change(files: dict[str, Any]) -> None:
            for record in files[CLASS_DOCUMENT]["klassen"]:
                if record["id"] == topic:
                    record["label"][expected.fallback_locale] = "A new label"

        import_catalog(datenbank, mutated(tmp_path, change), schemas=SCHEMA_ROOT)

        classes = {klasse.id: klasse for klasse in Symbolstammdaten(datenbank).klassen()}
        assert classes[topic].label[expected.fallback_locale] == "A new label"

    def test_a_class_the_delivery_dropped_is_gone(
        self, datenbank: Datenbank, tmp_path: pathlib.Path
    ) -> None:
        """A delivery without one of its topics — taken out of the class file,
        of every symbol, of the migration lines and of the writing order, so
        that it is a delivery that holds. The class is gone from the database
        with it, and so is every membership in it.
        """
        import_catalog(datenbank, TAXONOMIE)
        expected = facts()
        files = documents()
        topics = set(expected.topics)
        # A topic every symbol of which has another topic, and that no migration
        # line names alone — the first one in the order of the file.
        dropped = next(
            topic
            for topic in expected.topics
            if all(
                topics & (set(record["class_ids"]) - {topic})
                for record in files[SYMBOL_DOCUMENT]["symbole"]
                if topic in record["class_ids"]
            )
            and [topic] not in files[MIGRATION_DOCUMENT].values()
        )

        def change(files: dict[str, Any]) -> None:
            files[CLASS_DOCUMENT]["klassen"] = [
                record for record in files[CLASS_DOCUMENT]["klassen"] if record["id"] != dropped
            ]
            for document in (BASE_DOCUMENT, SYMBOL_DOCUMENT):
                for record in files[document]["symbole"]:
                    record["class_ids"] = [name for name in record["class_ids"] if name != dropped]
            for old, targets in files[MIGRATION_DOCUMENT].items():
                files[MIGRATION_DOCUMENT][old] = [name for name in targets if name != dropped]
            classes_of = {
                record["id"]: record["class_ids"] for record in files[SYMBOL_DOCUMENT]["symbole"]
            }
            for entry in files[ORDER_DOCUMENT]["symbols"]:
                if entry.get("priority_topic") == dropped:
                    entry["priority_topic"] = next(
                        name for name in classes_of[entry["symbol_id"]] if name in topics
                    )

        report = import_catalog(datenbank, mutated(tmp_path, change), schemas=SCHEMA_ROOT)

        assert report.classes == len(expected.class_ids) - 1
        assert dropped not in {klasse.id for klasse in Symbolstammdaten(datenbank).klassen()}
        left = datenbank.eine_zeile(
            "SELECT COUNT(*) AS n FROM symbol_class_members WHERE class_id = ?", (dropped,)
        )
        assert left is not None and left["n"] == 0
        # Counter-probe to the count: the class was there, with members.
        assert expected.members[dropped] >= 1

    def test_a_symbol_the_delivery_dropped_is_gone(
        self, datenbank: Datenbank, tmp_path: pathlib.Path
    ) -> None:
        import_catalog(datenbank, TAXONOMIE)
        expected = facts()
        # The last symbol of the file that is not the only member of a class.
        dropped = next(
            identifier
            for identifier in reversed(expected.symbol_ids)
            if all(
                expected.members[name] > 1
                for name in symbol_record(documents(), identifier)["class_ids"]
            )
        )

        def change(files: dict[str, Any]) -> None:
            for document in (BASE_DOCUMENT, SYMBOL_DOCUMENT):
                files[document]["symbole"] = [
                    record for record in files[document]["symbole"] if record["id"] != dropped
                ]
            kept = [
                entry for entry in files[ORDER_DOCUMENT]["symbols"] if entry["symbol_id"] != dropped
            ]
            files[ORDER_DOCUMENT]["symbols"] = [
                {**entry, "rank": rank} for rank, entry in enumerate(kept, start=1)
            ]

        report = import_catalog(datenbank, mutated(tmp_path, change), schemas=SCHEMA_ROOT)

        stored = {symbol.id for symbol in Symbolstammdaten(datenbank).symbole()}
        assert report.symbols == len(expected.symbol_ids) - 1
        assert dropped not in stored
        assert len(stored) == len(expected.symbol_ids) - 1
        for table in ("symbol_class_members", "symbol_explanations", "symbol_writing_order"):
            query = f"SELECT 1 FROM {table} WHERE symbol_id = ?"  # noqa: S608 - names from the tuple
            rows = datenbank.abfragen(query, (dropped,))
            assert rows == [], table
