"""The form rules of a symbol — `app/storage/symbol_forms.py` (order 49 §6).

> Die Prüfung ist **dieselbe Funktion** wie beim Import: die Formregeln der sechs
> Formen, 0–6 Notationen mit `no_canonical_use` genau bei null, Klartextregeln,
> KaTeX-Renderbarkeit soweit im Host prüfbar.
>
> — order 49 §6, quoted, not translated

What this file holds:

1. **The numbers of the form function are the numbers of the delivered
   schema.** Every bound in `symbol_forms.py` is read out of
   `symbole-v3.schema.json` (and the V1 schema it refers into) and held against
   its constant: a schema that moves turns this file red, and so does a
   constant somebody "tidied up".
2. **The delivery passes** — every symbol, no finding — and every delivered card
   is the composition of its content.
3. **The six forms**: per form, every member is demanded and a foreign one is
   refused. Driven on a symbol of that form **from the delivery**.
4. **The letter card**: zero to six notations, and `no_canonical_use` exactly
   when there are none — in both directions.
5. **Plain text**, **LaTeX as far as the host can tell**, **speech**, and the
   **classes**: exactly one stage, a topic or notation class, never a superclass.

`judge_symbol()` is called directly here — with the context the import builds.
That the console calls the same function is held in
`tests/integration/test_admin_symbols.py`.
"""  # noqa: RUF002 - an order is quoted, with its dash

from __future__ import annotations

import contextlib
import copy
import json
from typing import Any

import pytest

from app.storage import symbol_forms as forms
from app.storage.symbol_catalog import Catalog, class_kinds, judge_catalog
from app.storage.symbol_forms import (
    CARD_LABELS,
    KIND_FIELDS,
    KINDS,
    FormContext,
    LatexVocabulary,
    compose_markdown,
    judge_symbol,
    latex_findings,
    latex_vocabulary,
    sentence_count,
    text_findings,
)
from tests.catalog_support import (
    BASE_DOCUMENT,
    CLASS_DOCUMENT,
    MIGRATION_DOCUMENT,
    ORDER_DOCUMENT,
    SCHEMA_ROOT,
    SYMBOL_DOCUMENT,
    documents,
    facts,
    first_symbol_of_form,
    greek_card,
)

#: The members every typed block has to carry, per form — spelled out here a
#: second time on purpose and held against the schema *and* against the form
#: function below. Three places that have to agree.
MEMBERS_OF_A_FORM = {
    "operator": ("inputs", "operation", "output"),
    "relation": ("left_role", "right_role", "claim", "truth_condition"),
    "structure": ("layout", "parts", "composition"),
    "modifier": ("position", "base", "effect"),
    "named_symbol": ("identity", "meaning_rule", "contexts"),
    "greek_letter": (
        "alphabet_position",
        "lowercase_glyph",
        "uppercase_glyph",
        "heading",
        "canonical_notations",
    ),
}

#: Texts that are no plain text: Markdown, LaTeX, HTML, a line break, a blank edge.
NOT_PLAIN = (
    "with **bold** in it",
    "with `code` in it",
    "with $x$ in it",
    "with a \\command",
    "with [a link]",
    "with <b>markup</b>",
    "two\nlines",
    " a leading blank",
    "a trailing blank ",
    "a trailing line break\n",
    "",
)

#: Formulas the host can tell are not well-formed, and what it says.
BROKEN_FORMULAS = (
    ("\\frac{1}{2", "brace(s) left open"),
    ("\\frac{1}}{2}", "a closing brace without an opening one"),
    ("\\left( x", "\\left against"),
    ("\\begin{pmatrix} 1", "is never closed"),
    ("a\\end{pmatrix}", "closes nothing that is open"),
    ("x\\", "ends with a backslash"),
    ("$x$", "a formula carries no $"),
    ("x #? y", "# stands only in the placeholder"),
    ("x ∈ M", "stands outside \\text"),
    (" x", "must be non-empty and trimmed"),
    ("x\ny", "must be one line"),
)


def schema(name: str = "symbole-v3.schema.json") -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((SCHEMA_ROOT / name).read_text(encoding="utf-8"))
    return loaded


def context_of(files: dict[str, Any]) -> FormContext:
    """The context the import builds for a delivery — built here by hand."""
    return FormContext(
        classes=class_kinds(files[CLASS_DOCUMENT]["klassen"]),
        vocabulary=latex_vocabulary(files[SYMBOL_DOCUMENT]["symbole"]),
        fallback_locale=files[SYMBOL_DOCUMENT]["fallback_locale"],
    )


def findings_of(record: dict[str, Any], files: dict[str, Any] | None = None) -> list[str]:
    return judge_symbol(record, context_of(documents() if files is None else files))


def recomposed(record: dict[str, Any]) -> dict[str, Any]:
    """The record with its cards composed anew — what the console does after a
    change of the content, so that a finding is the content's and not the card's.
    """
    for locale, content in record["explanation_content"].items():
        with contextlib.suppress(forms.CardCompositionError):
            record["explanation"][locale] = compose_markdown(
                record["explanation_kind"], content, locale
            )
    return record


def in_every_language(record: dict[str, Any], change: Any) -> dict[str, Any]:
    changed = copy.deepcopy(record)
    for locale in changed["explanation_content"]:
        change(changed["explanation_content"][locale], changed["speech"][locale])
    return recomposed(changed)


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(MEMBERS_OF_A_FORM) == 6
    assert len(NOT_PLAIN) == 11
    assert len(BROKEN_FORMULAS) == 11
    assert len(KINDS) == 6


class TestTheNumbersAreTheSchemas:
    """A bound that stands in two places stands in two places — unless a test
    reads one of them from the other.
    """

    def test_the_text_bounds(self) -> None:
        defs = schema()["$defs"]

        def bound(name: str) -> int:
            return int(defs[name]["allOf"][1]["maxLength"])

        assert bound("text80") == forms.MAX_MARKER
        assert bound("text180") == forms.MAX_SUMMARY
        assert bound("text200") == forms.MAX_NO_CANONICAL_USE
        assert bound("text240") == forms.MAX_SPEECH_TEXT
        assert bound("text320") == forms.MAX_TEXT
        assert bound("text360") == forms.MAX_FORMAT_REASON
        assert defs["latex"]["maxLength"] == forms.MAX_LATEX
        # Which bound a member has is the schema's reference, read off it.
        assert defs["content"]["properties"]["summary"]["$ref"].endswith("/text180")
        assert defs["greek_letter"]["properties"]["no_canonical_use"]["$ref"].endswith("/text200")
        symbol = defs["symbol"]["properties"]
        assert symbol["format_reason"]["additionalProperties"]["$ref"].endswith("/text360")
        assert symbol["explanation"]["additionalProperties"]["maxLength"] == forms.MAX_MARKDOWN

    def test_the_bounds_of_the_lists(self) -> None:
        defs = schema()["$defs"]
        parts = defs["structure"]["properties"]["parts"]
        contexts = defs["named_symbol"]["properties"]["contexts"]
        greek = defs["greek_letter"]["properties"]
        contextual = next(
            mode
            for mode in defs["speech"]["oneOf"]
            if mode["properties"]["mode"]["const"] == "contextual"
        )

        assert (parts["minItems"], parts["maxItems"]) == (
            forms.MIN_STRUCTURE_PARTS,
            forms.MAX_STRUCTURE_PARTS,
        )
        assert parts["items"]["properties"]["slot"]["maxLength"] == forms.MAX_SLOT
        assert (contexts["minItems"], contexts["maxItems"]) == (
            forms.MIN_CONTEXTS,
            forms.MAX_CONTEXTS,
        )
        assert greek["canonical_notations"]["maxItems"] == forms.MAX_CANONICAL_NOTATIONS
        assert greek["canonical_notations"]["minItems"] == 0
        assert greek["alphabet_position"]["maximum"] == forms.ALPHABET_POSITIONS
        readings = contextual["properties"]["readings"]
        assert (readings["minItems"], readings["maxItems"]) == (
            forms.MIN_READINGS,
            forms.MAX_READINGS,
        )

    def test_the_bounds_of_a_symbol_record(self) -> None:
        """They stand in the V1 schema the V3 schema refers into."""
        v1 = schema("symbole.schema.json")["$defs"]
        symbol = v1["symbol"]["properties"]

        assert symbol["id"]["maxLength"] == forms.MAX_ID
        assert symbol["unicode"]["maxLength"] == forms.MAX_UNICODE
        assert symbol["quelle"]["items"]["minLength"] == forms.MIN_SOURCE
        assert symbol["unsicher_grund"]["minLength"] == forms.MIN_UNCERTAIN_REASON
        label = v1["lokalisiertesLabel"]["additionalProperties"]
        assert (label["minLength"], label["maxLength"]) == (forms.MIN_LABEL, forms.MAX_LABEL)
        assert forms.SLUG.pattern == symbol["id"]["pattern"].strip("^$")
        assert forms.LOCALE.pattern == v1["sprachschluessel"]["pattern"].strip("^$")

    def test_the_forms_the_modes_and_the_members(self) -> None:
        defs = schema()["$defs"]
        symbol = defs["symbol"]

        assert tuple(symbol["properties"]["explanation_kind"]["enum"]) == KINDS
        assert symbol["properties"]["explanation_format"]["const"] == forms.EXPLANATION_FORMAT
        assert tuple(mode["properties"]["mode"]["const"] for mode in defs["speech"]["oneOf"]) == (
            forms.SPEECH_MODES
        )
        assert tuple(defs["notes"]["properties"]) == forms.NOTE_FIELDS
        assert tuple(symbol["required"]) == forms.RECORD_FIELDS
        assert tuple(sorted(set(symbol["properties"]) - set(symbol["required"]))) == tuple(
            sorted(forms.OPTIONAL_RECORD_FIELDS)
        )
        for form, members in MEMBERS_OF_A_FORM.items():
            assert tuple(defs[form]["required"]) == members, form
        for form, members in KIND_FIELDS.items():
            assert members == MEMBERS_OF_A_FORM[form], form
        assert MEMBERS_OF_A_FORM["greek_letter"] == forms.GREEK_FIELDS
        # The heading above the notations is one of two fixed sentences.
        assert sorted(defs["greek_letter"]["properties"]["heading"]["enum"]) == sorted(
            labels.greek_heading for labels in CARD_LABELS.values()
        )
        # The schema demands typed content in exactly the languages the composer
        # has words for — the boundary `test_symbolsprachen.py` names.
        assert sorted(defs["locales"]["required"]) == sorted(CARD_LABELS)


class TestTheDeliveryPasses:
    def test_every_symbol_holds_and_every_form_is_among_them(self) -> None:
        files = documents()
        context = context_of(files)
        held = facts(files)

        judged: dict[str, int] = {}
        for record in files[SYMBOL_DOCUMENT]["symbole"]:
            assert judge_symbol(record, context) == [], record["id"]
            judged[record["explanation_kind"]] = judged.get(record["explanation_kind"], 0) + 1

        assert judged == held.forms
        assert set(judged) == set(KINDS)
        assert sum(judged.values()) == len(held.symbol_ids)

    def test_every_delivered_card_is_the_composition_of_its_content(self) -> None:
        """776 cards at the delivery of 2026-09-26 — counted, not written: one
        per symbol and language. A composer that drifted from the builder of the
        symbol tree would be found on the first card.
        """
        files = documents()
        held = facts(files)

        composed = 0
        for record in files[SYMBOL_DOCUMENT]["symbole"]:
            for locale, content in record["explanation_content"].items():
                assert (
                    compose_markdown(record["explanation_kind"], content, locale)
                    == record["explanation"][locale]
                ), (record["id"], locale)
                composed += 1

        assert composed == len(held.symbol_ids) * len(held.locales)

    def test_the_whole_catalog_holds(self) -> None:
        files = documents()

        assert (
            judge_catalog(
                Catalog(
                    classes=files[CLASS_DOCUMENT],
                    symbols_base=files[BASE_DOCUMENT],
                    symbols=files[SYMBOL_DOCUMENT],
                    order=files[ORDER_DOCUMENT],
                    migration=files[MIGRATION_DOCUMENT],
                )
            )
            == []
        )


class TestTheSixForms:
    @pytest.mark.parametrize("form", sorted(MEMBERS_OF_A_FORM))
    def test_every_member_of_the_block_is_demanded(self, form: str) -> None:
        record = first_symbol_of_form(documents(), form)

        for member in MEMBERS_OF_A_FORM[form]:

            def drop(content: dict[str, Any], speech: dict[str, Any], member: str = member) -> None:
                del content[form][member]

            findings = findings_of(in_every_language(record, drop))

            assert any(f"{form}: missing member {member}" in line for line in findings) or any(
                f"{form}.{member}" in line for line in findings
            ), (form, member, findings)

    @pytest.mark.parametrize("form", sorted(MEMBERS_OF_A_FORM))
    def test_a_member_the_form_does_not_have_is_refused(self, form: str) -> None:
        record = first_symbol_of_form(documents(), form)

        def add(content: dict[str, Any], speech: dict[str, Any]) -> None:
            content[form]["a_seventh_thing"] = "This is no member of the form."

        findings = findings_of(in_every_language(record, add))

        assert any(f"{form}: unexpected member a_seventh_thing" in line for line in findings)

    @pytest.mark.parametrize("form", sorted(MEMBERS_OF_A_FORM))
    def test_exactly_the_block_of_its_form(self, form: str) -> None:
        """A second block next to the first, or the block of another form in its
        place: the content of a card has exactly one.
        """
        files = documents()
        record = first_symbol_of_form(files, form)
        other_form = next(name for name in sorted(MEMBERS_OF_A_FORM) if name != form)
        other = first_symbol_of_form(files, other_form)

        def second(content: dict[str, Any], speech: dict[str, Any]) -> None:
            locale = next(
                code
                for code, value in record["explanation_content"].items()
                if value["summary"] == content["summary"]
            )
            content[other_form] = copy.deepcopy(other["explanation_content"][locale][other_form])

        findings = findings_of(in_every_language(record, second))

        assert any(f"unexpected member {other_form}" in line for line in findings), findings

    def test_a_form_there_is_none_of(self) -> None:
        record = copy.deepcopy(documents()[SYMBOL_DOCUMENT]["symbole"][0])
        record["explanation_kind"] = "seventh_form"

        assert any("unknown form 'seventh_form'" in line for line in findings_of(record))

    def test_the_summary_and_the_example_belong_to_every_form(self) -> None:
        record = documents()[SYMBOL_DOCUMENT]["symbole"][0]
        for member in ("summary", "example_latex"):

            def drop(content: dict[str, Any], speech: dict[str, Any], member: str = member) -> None:
                del content[member]

            findings = findings_of(in_every_language(record, drop))
            assert any(f"missing member {member}" in line for line in findings), member


class TestTheLetterCard:
    """Order 49 §6, zero to six notations, "mit `no_canonical_use` genau bei
    null" — both directions.
    """

    def test_the_delivery_holds_cards_of_both_kinds(self) -> None:
        """Without both the four tests below would run over one of them twice."""
        held = facts()

        assert len(held.cards_without_notations[held.fallback_locale]) >= 1
        assert held.most_notations >= 1
        assert held.most_notations <= forms.MAX_CANONICAL_NOTATIONS

    def test_seven_notations_are_refused_and_six_are_not(self) -> None:
        record = greek_card(documents(), notations=True)

        def notations(count: int) -> Any:
            def change(content: dict[str, Any], speech: dict[str, Any]) -> None:
                first = content["greek_letter"]["canonical_notations"][0]
                content["greek_letter"]["canonical_notations"] = [dict(first) for _ in range(count)]

            return change

        seven = findings_of(in_every_language(record, notations(forms.MAX_CANONICAL_NOTATIONS + 1)))
        six = findings_of(in_every_language(record, notations(forms.MAX_CANONICAL_NOTATIONS)))

        assert any("must be a list of 0..6 entries" in line for line in seven)
        assert six == []

    def test_the_statement_next_to_notations_is_refused(self) -> None:
        record = greek_card(documents(), notations=True)

        def add(content: dict[str, Any], speech: dict[str, Any]) -> None:
            content["greek_letter"]["no_canonical_use"] = "It has no canonical use."

        findings = findings_of(in_every_language(record, add))

        assert any(
            "unexpected member no_canonical_use (allowed only when canonical_notations is empty)"
            in line
            for line in findings
        )

    def test_no_notations_without_the_statement_is_refused(self) -> None:
        record = greek_card(documents(), notations=False)

        def drop(content: dict[str, Any], speech: dict[str, Any]) -> None:
            del content["greek_letter"]["no_canonical_use"]

        findings = findings_of(in_every_language(record, drop))

        assert any(
            "missing member no_canonical_use (required when canonical_notations is empty)" in line
            for line in findings
        )

    def test_the_statement_is_one_or_two_sentences(self) -> None:
        record = greek_card(documents(), notations=False)

        def three(content: dict[str, Any], speech: dict[str, Any]) -> None:
            content["greek_letter"]["no_canonical_use"] = "One. Two. Three."

        def none(content: dict[str, Any], speech: dict[str, Any]) -> None:
            content["greek_letter"]["no_canonical_use"] = "No sentence ends here"

        for change in (three, none):
            findings = findings_of(in_every_language(record, change))
            assert any(
                "no_canonical_use: must be one or two sentences" in line for line in findings
            )
        assert sentence_count("One. Two!") == 2

    def test_the_card_without_notations_shows_the_statement_instead_of_the_heading(self) -> None:
        files = documents()
        fallback = facts(files).fallback_locale
        with_them = greek_card(files, notations=True)
        without = greek_card(files, notations=False)
        heading = CARD_LABELS[fallback].greek_heading

        assert f"**{heading}**" in with_them["explanation"][fallback]
        assert heading not in without["explanation"][fallback]
        statement = without["explanation_content"][fallback]["greek_letter"]["no_canonical_use"]
        assert statement in without["explanation"][fallback]

    def test_the_notations_are_the_same_in_every_language(self) -> None:
        """What a letter stands for does not depend on the reader's language;
        only the decimal separator does.
        """
        record = copy.deepcopy(greek_card(documents(), notations=True))
        fallback = facts().fallback_locale
        block = record["explanation_content"][fallback]["greek_letter"]
        block["canonical_notations"] = block["canonical_notations"][:-1] or [
            {"notation_latex": "x", "meaning": "Another notation."}
        ]

        findings = findings_of(recomposed(record))

        assert any("the canonical notations differ between" in line for line in findings)


class TestPlainText:
    @pytest.mark.parametrize("text", NOT_PLAIN)
    def test_what_is_no_plain_text_is_refused(self, text: str) -> None:
        assert text_findings(text, "probe") != []

    def test_what_is_plain_text_passes(self) -> None:
        for text in ("One line.", "Ünïcödé — and a dash.", "x"):
            assert text_findings(text, "probe") == []

    def test_the_bound_is_the_one_handed_in(self) -> None:
        assert text_findings("x" * forms.MAX_TEXT, "probe") == []
        assert text_findings("x" * (forms.MAX_TEXT + 1), "probe") == [
            f"probe: exceeds {forms.MAX_TEXT} characters"
        ]

    def test_a_card_text_is_held_to_it(self) -> None:
        record = first_symbol_of_form(documents(), "operator")

        def markdown(content: dict[str, Any], speech: dict[str, Any]) -> None:
            content["operator"]["inputs"] = "Two **numbers**."

        findings = findings_of(in_every_language(record, markdown))

        assert any("operator.inputs: must be plain text" in line for line in findings)


class TestLatexAsFarAsTheHostCanTell:
    """ "KaTeX-Renderbarkeit soweit im Host prüfbar" — shape, vocabulary, text.
    The host has no renderer; what it says is named as what it is.
    """

    @staticmethod
    def vocabulary() -> LatexVocabulary:
        return latex_vocabulary(documents()[SYMBOL_DOCUMENT]["symbole"])

    def test_the_vocabulary_is_derived_from_the_catalog(self) -> None:
        vocabulary = self.vocabulary()

        assert len(vocabulary.commands) >= 100
        assert len(vocabulary.environments) >= 1
        assert {"\\frac", "\\text", "\\left", "\\right"} <= vocabulary.commands

    @pytest.mark.parametrize(("formula", "finding"), BROKEN_FORMULAS)
    def test_what_is_not_well_formed_is_refused(self, formula: str, finding: str) -> None:
        findings = latex_findings(formula, "probe", self.vocabulary())

        assert any(finding in line for line in findings), (formula, findings)

    def test_a_command_no_formula_of_the_catalog_uses(self) -> None:
        findings = latex_findings("\\nobodyrenderedthis{x}", "probe", self.vocabulary())

        assert findings == [
            "probe: the command \\nobodyrenderedthis occurs in no formula of the catalog; "
            "the host cannot render and cannot vouch for it"
        ]

    def test_an_environment_no_formula_of_the_catalog_uses(self) -> None:
        findings = latex_findings(
            "\\begin{tikzpicture}\\end{tikzpicture}", "probe", self.vocabulary()
        )

        assert any(
            "the environment 'tikzpicture' occurs in no formula" in line for line in findings
        )

    def test_text_inside_text_is_letters_and_a_currency_sign_is_none(self) -> None:
        """Decision of 2026-10-02 §3: `\\text{€}` does not pass strict KaTeX."""
        vocabulary = self.vocabulary()

        assert latex_findings("3 \\text{für} x", "probe", vocabulary) == []
        assert any(
            "inside \\text{…} is no letter" in line
            for line in latex_findings("3 \\text{€}", "probe", vocabulary)
        )

    def test_the_placeholder_belongs_to_an_insert_template_only(self) -> None:
        vocabulary = self.vocabulary()

        assert latex_findings("\\frac{#?}{#?}", "probe", vocabulary, slots=True) == []
        assert latex_findings("\\frac{#?}{#?}", "probe", vocabulary) != []

    def test_every_formula_of_the_delivery_passes(self) -> None:
        """Counter-probe to the eleven refusals above: the rules do not refuse
        what the symbol tree rendered.
        """
        files = documents()
        vocabulary = self.vocabulary()

        checked = 0
        for record in files[SYMBOL_DOCUMENT]["symbole"]:
            for formula in forms.latex_fields(record):
                slots = formula == record.get("insert")
                assert (
                    latex_findings(formula, record["id"], vocabulary, maximum=None, slots=slots)
                    == []
                ), (record["id"], formula)
                checked += 1

        assert checked >= len(files[SYMBOL_DOCUMENT]["symbole"]) * 3


class TestTheSpeech:
    def test_the_four_modes_are_in_the_delivery(self) -> None:
        files = documents()
        fallback = facts(files).fallback_locale

        modes = {record["speech"][fallback]["mode"] for record in files[SYMBOL_DOCUMENT]["symbole"]}

        assert modes == set(forms.SPEECH_MODES)

    def test_the_example_of_a_pattern_has_to_be_the_pattern(self) -> None:
        files = documents()
        fallback = facts(files).fallback_locale
        record = next(
            entry
            for entry in files[SYMBOL_DOCUMENT]["symbole"]
            if entry["speech"][fallback]["mode"] == "pattern"
        )

        def break_it(content: dict[str, Any], speech: dict[str, Any]) -> None:
            speech["test"]["spoken"] = "not what the pattern says"

        findings = findings_of(in_every_language(record, break_it))

        assert any(
            "test.spoken: does not instantiate the primary pattern" in line for line in findings
        )

    def test_a_pattern_names_exactly_its_roles(self) -> None:
        files = documents()
        fallback = facts(files).fallback_locale
        record = next(
            entry
            for entry in files[SYMBOL_DOCUMENT]["symbole"]
            if entry["speech"][fallback]["mode"] == "pattern"
        )

        def another_role(content: dict[str, Any], speech: dict[str, Any]) -> None:
            speech["primary"] = speech["primary"] + " {nobody}"

        findings = findings_of(in_every_language(record, another_role))

        assert any(
            "the placeholders must be exactly the declared roles" in line for line in findings
        )

    def test_a_silent_sign_says_nothing(self) -> None:
        files = documents()
        fallback = facts(files).fallback_locale
        record = next(
            entry
            for entry in files[SYMBOL_DOCUMENT]["symbole"]
            if entry["speech"][fallback]["mode"] == "silent"
        )

        def speak(content: dict[str, Any], speech: dict[str, Any]) -> None:
            speech["primary"] = "something"

        findings = findings_of(in_every_language(record, speak))

        assert any("silent speech has no primary" in line for line in findings)

    def test_content_and_speech_stand_together_per_language(self) -> None:
        record = copy.deepcopy(documents()[SYMBOL_DOCUMENT]["symbole"][0])
        fallback = facts().fallback_locale
        del record["speech"][fallback]

        findings = findings_of(record)

        assert any("reason, content and speech stand together" in line for line in findings)


class TestTheClassesOfASymbol:
    """ "Symbole mit … **genau einer** Stufe" — and never a superclass."""

    @staticmethod
    def with_classes(change: Any) -> list[str]:
        files = documents()
        record = copy.deepcopy(files[SYMBOL_DOCUMENT]["symbole"][0])
        record["class_ids"] = change(list(record["class_ids"]), facts(files))
        return findings_of(record, files)

    def test_no_stage(self) -> None:
        findings = self.with_classes(
            lambda classes, held: [name for name in classes if name not in held.stages]
        )

        assert any("must carry exactly one stage, carries 0" in line for line in findings)

    def test_two_stages(self) -> None:
        findings = self.with_classes(
            lambda classes, held: [
                *classes,
                next(name for name in held.stages if name not in classes),
            ]
        )

        assert any("must carry exactly one stage, carries 2" in line for line in findings)

    def test_only_a_stage(self) -> None:
        findings = self.with_classes(
            lambda classes, held: [name for name in classes if name in held.stages]
        )

        assert any("must carry at least one topic or notation class" in line for line in findings)

    def test_a_superclass(self) -> None:
        findings = self.with_classes(lambda classes, held: [*classes, held.superclasses[0]])

        assert any("are superclasses — navigation" in line for line in findings)

    def test_a_notation_group_alone_is_enough(self) -> None:
        """Counter-probe: 27 symbols of the delivery of 2026-09-26 belong to a
        notation group and to no topic — the count is the delivery's, read here.
        """
        files = documents()
        held = facts(files)
        only_notation = [
            record["id"]
            for record in files[SYMBOL_DOCUMENT]["symbole"]
            if not set(record["class_ids"]) & set(held.topics)
        ]
        priority = [
            entry for entry in files[ORDER_DOCUMENT]["symbols"] if entry["priority_topic"] is None
        ]

        assert len(only_notation) >= 1
        assert len(only_notation) == len(priority)
        findings = self.with_classes(
            lambda classes, held: [
                held.notation[0],
                next(name for name in classes if name in held.stages),
            ]
        )
        assert findings == []


class TestTheFallbackLanguage:
    def test_it_has_to_be_complete_in_label_and_card(self) -> None:
        files = documents()
        fallback = facts(files).fallback_locale
        record = copy.deepcopy(files[SYMBOL_DOCUMENT]["symbole"][0])
        del record["label"][fallback]

        findings = findings_of(record, files)

        assert findings == [f"{record['id']}.label: the fallback language {fallback!r} is missing"]

    def test_a_further_language_may_be_delivered_as_text(self) -> None:
        """Order 34 §8.2 on the catalog of order 49: a label and a card, no typed
        content — and no finding.
        """
        record = copy.deepcopy(documents()[SYMBOL_DOCUMENT]["symbole"][0])
        record["label"]["zz"] = "Zz label"
        record["explanation"]["zz"] = "A card delivered as text."

        assert findings_of(record) == []
