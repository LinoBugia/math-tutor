"""The JSON Schema checker of the import contract — `app/storage/schemapruefung.py`.

> `app/storage/schemapruefung.py` kennt heute weder
> `if`/`then`/`else`/`oneOf`/`allOf`/`not` noch Verweise auf andere Dateien und
> lehnt Unbekanntes laut ab. Erweitere ihn um genau das Nötige, **ohne neue
> Dependency**. Eine Prüfung, die ein Schlüsselwort still überspringt, ist
> ausgeschlossen.
>
> — order 49 §1, quoted, not translated

What this file holds:

1. **Every keyword the checker knows is applied** — one case per keyword, with a
   value that passes and one that does not. The set of cases is held against the
   set of keywords in the checker: a keyword added there without a case here is
   a red test, and so is a case for a keyword it does not know.
2. **A keyword it does not know is refused, wherever it stands** — also in a
   branch no datum takes, also behind a reference, also in another document.
   That is counter-probe 3 of the order, as a standing test.
3. **Nothing is skipped quietly**: a schema that is `false`, keywords next to a
   `$ref`, `then` without `if`, a reference into a document nobody handed in.
4. **The real schemas of the delivery** use nothing the checker does not know,
   and the real delivery passes them.

The checker has no second implementation to lean on in this tree (`jsonschema`
is not a dependency, and stays none). It was held against one while it was
written — 15 000 mutated records, no disagreement; the report to order 49 has
the numbers.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.storage import schemapruefung
from app.storage.schemapruefung import (
    BESCHREIBEND,
    LieferungUngueltigError,
    SchemaError,
    pruefe,
)
from tests.catalog_support import CATALOG_SCHEMAS, SCHEMA_ROOT, documents

#: One case per keyword: `(keyword, schema, a value that passes, one that does not)`.
KEYWORD_CASES: tuple[tuple[str, dict[str, Any], Any, Any], ...] = (
    ("type", {"type": "string"}, "a", 1),
    ("enum", {"enum": ["a", "b"]}, "a", "c"),
    ("const", {"const": "forms-v2"}, "forms-v2", "forms-v1"),
    ("required", {"type": "object", "required": ["id"]}, {"id": 1}, {}),
    ("properties", {"properties": {"id": {"type": "string"}}}, {"id": "a"}, {"id": 1}),
    (
        "additionalProperties",
        {"properties": {"id": {}}, "additionalProperties": False},
        {"id": 1},
        {"id": 1, "more": 2},
    ),
    ("propertyNames", {"propertyNames": {"pattern": "^[a-z]{2}$"}}, {"de": 1}, {"DE": 1}),
    ("minProperties", {"minProperties": 1}, {"a": 1}, {}),
    ("maxProperties", {"maxProperties": 1}, {"a": 1}, {"a": 1, "b": 2}),
    ("dependentRequired", {"dependentRequired": {"a": ["b"]}}, {"a": 1, "b": 2}, {"a": 1}),
    ("items", {"items": {"type": "integer"}}, [1, 2], [1, "2"]),
    ("minItems", {"minItems": 2}, [1, 2], [1]),
    ("maxItems", {"maxItems": 1}, [1], [1, 2]),
    ("uniqueItems", {"uniqueItems": True}, [1, 2], [1, 1]),
    ("minLength", {"minLength": 2}, "ab", "a"),
    ("maxLength", {"maxLength": 2}, "ab", "abc"),
    ("pattern", {"pattern": "^[a-z]+$"}, "abc", "ABC"),
    ("minimum", {"minimum": 1}, 1, 0),
    ("maximum", {"maximum": 24}, 24, 25),
    ("allOf", {"allOf": [{"minLength": 2}, {"maxLength": 3}]}, "abc", "abcd"),
    ("anyOf", {"anyOf": [{"type": "string"}, {"type": "null"}]}, None, 1),
    ("oneOf", {"oneOf": [{"minimum": 5}, {"maximum": 2}]}, 1, 3),
    ("not", {"not": {"required": ["art"]}}, {"axis": "stufe"}, {"art": "fach"}),
    (
        "if",
        {"if": {"required": ["a"]}, "then": {"required": ["b"]}},
        {"a": 1, "b": 2},
        {"a": 1},
    ),
    (
        "then",
        {
            "if": {"properties": {"k": {"const": "x"}}, "required": ["k"]},
            "then": {"maxProperties": 1},
        },
        {"k": "x"},
        {"k": "x", "more": 1},
    ),
    (
        "else",
        {"if": {"required": ["a"]}, "then": {}, "else": {"required": ["c"]}},
        {"c": 1},
        {"b": 1},
    ),
    (
        "$ref",
        {"$ref": "#/$defs/id", "$defs": {"id": {"type": "string", "minLength": 1}}},
        "plus",
        "",
    ),
)


def passes(value: Any, schema: dict[str, Any], **more: Any) -> bool:
    try:
        pruefe(value, schema, quelle="probe", **more)
    except LieferungUngueltigError:
        return False
    return True


class TestTheGroundSetsHold:
    def test_there_is_a_case_for_every_keyword_and_no_case_for_another(self) -> None:
        """The table above and the checker's own list, held against each other in
        both directions — a keyword without a case would be a keyword nobody
        ever saw refuse anything.
        """
        assert len(KEYWORD_CASES) == 27
        named = [keyword for keyword, _, _, _ in KEYWORD_CASES]

        assert len(named) == len(set(named))
        assert set(named) == set(schemapruefung._BEKANNTE_SCHLUESSELWOERTER)

    def test_the_cases_use_the_keyword_they_are_named_after(self) -> None:
        for keyword, schema, _, _ in KEYWORD_CASES:
            assert keyword in json.dumps(schema), keyword


class TestEveryKeywordIsApplied:
    @pytest.mark.parametrize(
        ("keyword", "schema", "good", "bad"), KEYWORD_CASES, ids=[case[0] for case in KEYWORD_CASES]
    )
    def test_it_lets_the_good_value_through_and_finds_the_bad_one(
        self, keyword: str, schema: dict[str, Any], good: Any, bad: Any
    ) -> None:
        assert passes(good, schema), keyword
        assert not passes(bad, schema), keyword

    def test_every_finding_is_reported_not_only_the_first(self) -> None:
        schema = {
            "type": "object",
            "required": ["a", "b"],
            "properties": {"c": {"type": "string"}},
            "additionalProperties": False,
        }

        with pytest.raises(LieferungUngueltigError) as caught:
            pruefe({"c": 1, "d": 2}, schema, quelle="probe")

        assert len(caught.value.befunde) == 4
        assert caught.value.quelle == "probe"

    def test_a_boolean_is_no_number(self) -> None:
        """`True` is an `int` in Python; in JSON it is not."""
        assert not passes(True, {"type": "integer"})
        assert not passes(True, {"type": "number"})
        assert passes(True, {"type": "boolean"})
        assert not passes(1, {"type": "boolean"})

    def test_the_end_of_a_pattern_is_the_end_of_the_text(self) -> None:
        """ECMA 262: `$` matches at the very end. Python's `re` lets it match
        before a final line break — the place report 53 §13 names.
        """
        assert passes("abc", {"pattern": "^[a-z]+$"})
        assert not passes("abc\n", {"pattern": "^[a-z]+$"})
        # An escaped `$` is a character, not the end.
        assert passes("a$", {"pattern": "^a\\$"})


class TestAnUnknownKeywordIsRefusedLoudly:
    """**Counter-probe 3 of order 49, standing**: "ein Schlüsselwort im Schema,
    das der Prüfer nicht kennt → laut abgewiesen, nicht übersprungen".
    """

    def test_at_the_top(self) -> None:
        with pytest.raises(SchemaError, match="kennt dieser Pruefer nicht"):
            pruefe(5, {"type": "integer", "multipleOf": 2}, quelle="probe")

    def test_in_a_branch_the_data_never_reach(self) -> None:
        """The schema is judged **before** the data: the `then` of a condition
        that does not hold for this value is looked at all the same. Until order
        49 it was found only when a datum arrived there.
        """
        schema = {
            "if": {"required": ["never"]},
            "then": {"properties": {"x": {"multipleOf": 2}}},
        }

        with pytest.raises(SchemaError, match="multipleOf"):
            pruefe({"something": "else"}, schema, quelle="probe")

    def test_in_a_property_the_value_does_not_have(self) -> None:
        schema = {"properties": {"absent": {"format": "date"}}}

        with pytest.raises(SchemaError, match="format"):
            pruefe({}, schema, quelle="probe")

    def test_behind_a_reference(self) -> None:
        schema = {"$ref": "#/$defs/x", "$defs": {"x": {"contains": {"type": "string"}}}}

        with pytest.raises(SchemaError, match="contains"):
            pruefe([], schema, quelle="probe")

    def test_in_another_document(self) -> None:
        other = {"$defs": {"x": {"type": "string", "minContains": 1}}}

        with pytest.raises(SchemaError, match="minContains"):
            pruefe(
                "a",
                {"$ref": "other.json#/$defs/x"},
                quelle="probe",
                dokumente={"other.json": other},
            )

    def test_in_every_list_and_every_single_schema(self) -> None:
        """Wherever a keyword carries a schema, the walk goes in."""
        carriers: list[dict[str, Any]] = [
            {"allOf": [{"x-unknown": 1}]},
            {"anyOf": [{}, {"x-unknown": 1}]},
            {"oneOf": [{"x-unknown": 1}]},
            {"not": {"x-unknown": 1}},
            {"if": {"x-unknown": 1}},
            {"if": {}, "else": {"x-unknown": 1}},
            {"items": {"x-unknown": 1}},
            {"additionalProperties": {"x-unknown": 1}},
            {"propertyNames": {"x-unknown": 1}},
        ]
        assert len(carriers) == 9
        for schema in carriers:
            with pytest.raises(SchemaError, match="x-unknown"):
                pruefe(None, schema, quelle="probe")

    def test_a_definition_nobody_refers_to_is_not_applied_and_not_judged(self) -> None:
        """Counter-probe: `$defs` is a folder. What is never applied is no check
        that could be skipped — the delivery keeps a folder of this kind.
        """
        schema = {"type": "string", "$defs": {"folder": {"anything": {"type": "string"}}}}

        assert passes("a", schema)

    def test_the_words_that_only_describe_are_known_as_such(self) -> None:
        assert {"$schema", "$id", "title", "description", "$defs"} <= BESCHREIBEND
        assert passes(1, {"title": "t", "description": "d", "$id": "i", "$schema": "s"})


class TestNothingIsSkippedQuietly:
    def test_a_schema_that_is_false_is_applied(self) -> None:
        """`"relation": false` is how the delivery says "this member must not be
        there". Until order 49 only objects were followed, and it was passed over.
        """
        schema = {"properties": {"relation": False, "operator": True}}

        assert passes({"operator": {}}, schema)
        with pytest.raises(LieferungUngueltigError, match="relation: must not be there"):
            pruefe({"relation": {}}, schema, quelle="probe")

    def test_what_stands_next_to_a_reference_applies_too(self) -> None:
        schema = {
            "$ref": "#/$defs/text",
            "maxLength": 3,
            "$defs": {"text": {"type": "string"}},
        }

        assert passes("abc", schema)
        assert not passes("abcd", schema)
        assert not passes(1, schema)

    def test_then_without_if_is_an_error_not_a_schema_that_does_nothing(self) -> None:
        with pytest.raises(SchemaError, match="without 'if'"):
            pruefe({}, {"then": {"required": ["a"]}}, quelle="probe")

    def test_a_reference_into_a_document_nobody_handed_in(self) -> None:
        """Another file is a document the caller names — never a path that is opened."""
        with pytest.raises(SchemaError, match="was not handed in"):
            pruefe("a", {"$ref": "symbole.schema.json#/$defs/id"}, quelle="probe")

    def test_a_reference_that_points_at_nothing(self) -> None:
        with pytest.raises(SchemaError, match="zeigt ins Leere"):
            pruefe("a", {"$ref": "#/$defs/missing", "$defs": {}}, quelle="probe")

    def test_a_reference_resolves_inside_the_document_it_stands_in(self) -> None:
        """`#/$defs/x` inside another document means *that* document's `x`."""
        other = {"$defs": {"outer": {"$ref": "#/$defs/x"}, "x": {"type": "integer"}}}
        schema = {"$ref": "other.json#/$defs/outer", "$defs": {"x": {"type": "string"}}}

        assert passes(1, schema, dokumente={"other.json": other})
        assert not passes("a", schema, dokumente={"other.json": other})

    def test_a_schema_that_refers_to_itself_ends(self) -> None:
        schema = {
            "type": "object",
            "properties": {"next": {"$ref": "#"}},
            "additionalProperties": False,
        }

        assert passes({"next": {"next": {}}}, schema)
        assert not passes({"next": {"other": 1}}, schema)

    def test_an_unknown_type_name_is_an_error(self) -> None:
        with pytest.raises(SchemaError, match="Unbekannter Typ"):
            pruefe(1, {"type": "decimal"}, quelle="probe")


class TestTheSchemasOfTheDelivery:
    def test_they_use_no_keyword_the_checker_does_not_know(self) -> None:
        """Walked by the checker itself — with nothing but `null` as the datum,
        which reaches no branch. A refusal here would be a `SchemaError`.
        """
        assert len(CATALOG_SCHEMAS) == 4
        loaded = {
            name: json.loads((SCHEMA_ROOT / name).read_text(encoding="utf-8"))
            for name in CATALOG_SCHEMAS
        }
        for name, schema in loaded.items():
            others = {other: document for other, document in loaded.items() if other != name}
            with pytest.raises(LieferungUngueltigError):
                pruefe(None, schema, quelle=name, dokumente=others)

    def test_the_delivery_passes_each_of_them(self) -> None:
        from app.storage.symbol_catalog import REFERENCED_SCHEMAS, SCHEMA_OF

        files = documents()
        referenced = {
            name: json.loads((SCHEMA_ROOT / name).read_text(encoding="utf-8"))
            for name in REFERENCED_SCHEMAS
        }
        assert len(SCHEMA_OF) == 3
        for data_file, schema_file in SCHEMA_OF.items():
            schema = json.loads((SCHEMA_ROOT / schema_file).read_text(encoding="utf-8"))
            pruefe(files[data_file], schema, quelle=data_file, dokumente=referenced)

    def test_the_new_keywords_are_really_in_them(self) -> None:
        """Otherwise "genau das Nötige" would be a claim: each keyword order 49
        added is used by a schema of the delivery.
        """
        text = "".join((SCHEMA_ROOT / name).read_text(encoding="utf-8") for name in CATALOG_SCHEMAS)
        added = ("allOf", "anyOf", "oneOf", "not", "if", "then", "else", "maxProperties")

        assert len(added) == 8
        for keyword in added:
            assert f'"{keyword}"' in text, keyword
        assert '": false' in text
        assert "symbole.schema.json#/" in text
