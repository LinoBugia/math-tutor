"""**Formulas for the ear** — the rules of `app/oracle/spoken_math.py` (order 49 §4).

> `app/oracle/spoken_math.py` (54 §4) ersetzt die benannte Grenze: Formelstellen
> werden über die Sprechweise des Katalogs vorbereitet, wo ein Symbol passt. Die
> Ersetzung bleibt an **genau einer** Stelle.
>
> — order 49 §4, quoted, not translated

Two kinds of tests, kept apart on purpose.

**The mechanism** is held on catalogs written in this file: a handful of
symbols, each with its speech and its example, so that every expectation can be
read next to the rule it comes from — and no word of it is the taxonomy's to
change. Each rule of the module head has its test, and each way a rule is
**not** armed: its own example speaks against it, another symbol of the same
shape is spoken differently, a derived sign is spoken otherwise elsewhere.

**The delivery** is held by numbers that are derived from it (`TestTheDelivery`):
every symbol is armed or carries its reason, every name and every silent symbol
is used, every rule that was armed by its example does speak that example. The
words themselves are not written down here — they are content, changed in the
taxonomy and in the console, and a test that froze them would turn red for a
better wording. Where a reading of the delivery is asserted, the expectation is
built from the delivery's own pattern.

That the preparation stands at one place and is called from one file is held
next to the route, in `tests/integration/test_tutor_access.py`.
"""

from __future__ import annotations

import random
import re
from typing import Any

import pytest

from app.oracle.spoken_math import (
    SPOKEN_LANGUAGE,
    SpeechRules,
    prepare_spoken_text,
    speech_rules,
)
from app.storage.datenbank import Datenbank
from app.storage.symbol_catalog import read_catalog
from tests.catalog_support import MIN_SYMBOLS, SYMBOL_DOCUMENT, documents

#: The kinds of rule the module head names, as `SpeechRules.armed` calls them.
RULE_KINDS = (
    "name",
    "sign",
    "derived sign",
    "template",
    "script",
    "fixed script",
    "font",
    "head",
    "silent",
)

#: Kinds that are armed only when this file speaks the symbol's own example as
#: the catalog does — the strict half of the table in the module head.
ARMED_BY_THEIR_EXAMPLE = ("name", "derived sign", "template", "script", "fixed script", "font")

#: Formulas no reader should ever have to take: nothing here may raise.
UNREADABLE_FORMULAS = (
    "",
    " ",
    "{",
    "}",
    "}{",
    "{{{",
    "^",
    "_",
    "^^",
    "x^",
    "x_^2",
    "^2",
    "\\frac",
    "\\frac{1}",
    "\\frac{1}{",
    "\\sqrt[3",
    "\\sqrt[]{}",
    "\\left(",
    "\\right)",
    "\\begin{pmatrix}",
    "\\end{pmatrix}",
    "\\begin{array}{cc}",
    "\\\\",
    "&",
    "\\",
    "\\text{",
    "\\mathbf{}",
    "\\int_",
    "\\int_a^",
    "\\rfloor",
    "'",
    "''",
    "5!!",
    "\\operatorname*{arg\\,min}",
)


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(RULE_KINDS) == 9
    assert len(ARMED_BY_THEIR_EXAMPLE) == 6
    assert len(UNREADABLE_FORMULAS) == 34


# --- A catalog written here ---------------------------------------------------------------


def symbol(
    identifier: str,
    latex: str,
    primary: str | None,
    example: str,
    spoken: str,
    *,
    mode: str = "pattern",
    insert: str | None = None,
    values: dict[str, str] | None = None,
) -> dict[str, Any]:
    """One symbol as the delivery writes it — as far as the speech needs it."""
    test: dict[str, Any] = {"latex": example, "spoken": spoken}
    if mode == "pattern":
        test["values"] = values or {}
    record: dict[str, Any] = {
        "id": identifier,
        "latex": latex,
        "speech": {SPOKEN_LANGUAGE: {"mode": mode, "primary": primary, "test": test}},
    }
    if insert is not None:
        record["insert"] = insert
    return record


def contextual(identifier: str, latex: str, readings: list[tuple[str, str, str]]) -> dict[str, Any]:
    """A symbol with several readings: `(pattern, example, spoken)` each."""
    return {
        "id": identifier,
        "latex": latex,
        "speech": {
            SPOKEN_LANGUAGE: {
                "mode": "contextual",
                "readings": [{"primary": pattern} for pattern, _, _ in readings],
                "tests": [
                    {"latex": example, "reading_index": index, "values": {}, "spoken": spoken}
                    for index, (_, example, spoken) in enumerate(readings)
                ],
            }
        },
    }


def a_small_catalog() -> list[dict[str, Any]]:
    """One symbol for every rule of the module head."""
    return [
        symbol("pi", "\\pi", "pi", "\\pi", "pi", mode="name"),
        symbol("naturals", "\\mathbb{N}", "N", "\\mathbb{N}", "N", mode="name"),
        symbol("naturals-zero", "\\mathbb{N}_0", "N zero", "\\mathbb{N}_0", "N zero", mode="name"),
        symbol("plus", "+", "{left} plus {right}", "7+4", "seven plus four"),
        symbol("equals", "=", "{left} equals {right}", "7=7", "seven equals seven"),
        contextual(
            "minus",
            "-",
            [
                ("{left} minus {right}", "7-4", "seven minus four"),
                ("minus {number}", "-3", "minus three"),
            ],
        ),
        symbol("percent", "\\%", "{number} percent", "5\\%", "five percent"),
        symbol("factorial", "n!", "{number} factorial", "4!", "four factorial"),
        symbol(
            "fraction",
            "\\frac{a}{b}",
            "{numerator} over {denominator}",
            "\\frac{3}{4}",
            "three over four",
            insert="\\frac{#?}{#?}",
        ),
        symbol("dot", "\\dot{x}", "{base} dot", "\\dot{x}", "x dot"),
        symbol(
            "power",
            "x^{n}",
            "{base} to the power of {exponent}",
            "x^{n}",
            "x to the power of n",
            insert="{#?}^{#?}",
        ),
        symbol("square", "x^{2}", "{base} squared", "x^{2}", "x squared"),
        symbol("bold", "\\mathbf{v}", "vector {base}", "\\mathbf{v}", "vector v"),
        symbol("sine", "\\sin(x)", "sine of {argument}", "\\sin(\\pi)", "sine of pi"),
        symbol(
            "integral",
            "\\int_a^b f",
            "integral from {lower} to {upper} of {integrand}",
            "\\int_a^b f",
            "integral from a to b of f",
            values={"lower": "a", "upper": "b", "integrand": "f"},
        ),
        symbol(
            "floor", "\\lfloor x\\rfloor", "floor of {number}", "\\lfloor x\\rfloor", "floor of x"
        ),
        symbol("thin-space", "a\\,b", None, "a\\,b", "", mode="silent"),
    ]


@pytest.fixture
def rules() -> SpeechRules:
    return speech_rules(a_small_catalog())


def spoken(formula: str, rules: SpeechRules) -> str:
    """One formula through the public function."""
    return prepare_spoken_text(f"${formula}$", rules)


class TestTheSmallCatalogIsArmed:
    def test_every_symbol_of_it_speaks(self, rules: SpeechRules) -> None:
        """Counter-probe to every refusal below: a catalog in order is used whole."""
        assert rules.unarmed == {}
        assert {kind: len(found) for kind, found in rules.armed.items()} == {
            "name": 3,
            "sign": 4,
            "derived sign": 1,
            "template": 2,
            "script": 1,
            "fixed script": 1,
            "font": 1,
            "head": 3,
            "silent": 1,
        }

    def test_the_kinds_are_the_ones_this_file_names(self, rules: SpeechRules) -> None:
        assert set(rules.armed) == set(RULE_KINDS)


class TestRuleOneAName:
    def test_a_symbol_spoken_by_name_is_its_name(self, rules: SpeechRules) -> None:
        assert spoken("\\pi", rules) == "pi"
        assert spoken("2\\pi", rules) == "2 pi"

    def test_the_longest_run_wins(self, rules: SpeechRules) -> None:
        assert spoken("\\mathbb{N}", rules) == "N"
        assert spoken("\\mathbb{N}_0", rules) == "N zero"
        assert spoken("\\mathbb{N}_1", rules) == "N _ 1"


class TestRuleTwoASign:
    def test_between_its_operands(self, rules: SpeechRules) -> None:
        assert spoken("a+b", rules) == "a plus b"
        assert spoken("a + b = c", rules) == "a plus b equals c"

    def test_a_contextual_sign_takes_the_reading_of_its_place(self, rules: SpeechRules) -> None:
        assert spoken("7-4", rules) == "7 minus 4"
        assert spoken("-3", rules) == "minus 3"
        assert spoken("x = -3", rules) == "x equals minus 3"
        assert spoken("(-3)", rules) == "(minus 3)"

    def test_behind_its_operand(self, rules: SpeechRules) -> None:
        assert spoken("5\\%", rules) == "5 percent"
        assert spoken("5\\% + 1", rules) == "5 percent plus 1"

    def test_a_sign_behind_nothing_is_not_put_into_words(self, rules: SpeechRules) -> None:
        """ "percent" says something about the number in front of it; alone it is the sign."""
        assert spoken("\\%", rules) == "%"

    def test_a_token_a_symbol_is_written_with_is_a_sign_too(self, rules: SpeechRules) -> None:
        assert spoken("5!", rules) == "5 factorial"
        assert spoken("(n+1)!", rules) == "(n plus 1) factorial"

    def test_digits_stay_digits(self, rules: SpeechRules) -> None:
        assert spoken("12 + 3{,}5", rules) == "12 plus 3.5"


class TestRuleThreeAStructureWithSlots:
    def test_the_arguments_are_spoken_by_the_same_rules(self, rules: SpeechRules) -> None:
        assert spoken("\\frac{3}{4}", rules) == "3 over 4"
        assert spoken("\\frac{a+1}{\\pi}", rules) == "a plus 1 over pi"
        assert spoken("\\frac{\\frac{1}{2}}{3}", rules) == "1 over 2 over 3"

    def test_an_argument_without_braces_is_the_next_token(self, rules: SpeechRules) -> None:
        assert spoken("\\frac a b", rules) == "a over b"
        assert spoken("\\frac1 2", rules) == "1 over 2"

    def test_a_number_is_one_token_which_tex_reads_digit_by_digit(self, rules: SpeechRules) -> None:
        """A named limit: TeX takes `\\frac12` as one over two; this file reads
        "12" as a number, finds one argument, and falls to rule 6.
        """
        assert spoken("\\frac12", rules) == "frac 12"

    def test_a_symbol_without_an_insert_template_is_read_off_its_latex(
        self, rules: SpeechRules
    ) -> None:
        assert spoken("\\dot{y}", rules) == "y dot"

    def test_a_script_fills_its_pattern_and_a_fixed_one_has_its_own_words(
        self, rules: SpeechRules
    ) -> None:
        assert spoken("x^{n}", rules) == "x to the power of n"
        assert spoken("x^n", rules) == "x to the power of n"
        assert spoken("x^{2}", rules) == "x squared"
        assert spoken("x^2 + 1", rules) == "x squared plus 1"
        assert spoken("(a+b)^2", rules) == "(a plus b) squared"
        assert spoken("\\frac{1}{2}^{n}", rules) == "1 over 2 to the power of n"

    def test_a_script_without_a_rule_is_spoken_as_it_stands(self, rules: SpeechRules) -> None:
        assert spoken("x_1", rules) == "x _ 1"

    def test_a_letter_in_a_font_the_catalog_speaks(self, rules: SpeechRules) -> None:
        assert spoken("\\mathbf{a}", rules) == "vector a"
        assert spoken("\\mathbf{a} + \\mathbf{b}", rules) == "vector a plus vector b"

    def test_a_font_the_catalog_does_not_speak_is_its_letter(self, rules: SpeechRules) -> None:
        assert spoken("\\mathcal{L}", rules) == "L"
        assert spoken("\\mathrm{d}x", rules) == "d x"
        assert spoken("\\boldsymbol{\\pi}", rules) == "pi"


class TestRuleFourAHead:
    def test_the_command_is_spoken_as_the_words_its_pattern_begins_with(
        self, rules: SpeechRules
    ) -> None:
        assert spoken("\\sin(x)", rules) == "sine of (x)"
        assert spoken("\\sin x", rules) == "sine of x"
        assert spoken("2\\sin(3x)", rules) == "2 sine of (3 x)"

    def test_limits_at_the_command_are_part_of_it(self, rules: SpeechRules) -> None:
        assert spoken("\\int_0^1 x", rules) == "integral from 0 to 1 of x"
        assert (
            spoken("\\int_{a+1}^{\\pi} x^2", rules) == "integral from a plus 1 to pi of x squared"
        )
        assert spoken("\\int^1_0 x", rules) == "integral from 0 to 1 of x"

    def test_other_limits_than_the_catalog_knows_are_spoken_as_they_stand(
        self, rules: SpeechRules
    ) -> None:
        """The catalog speaks `\\int` with both limits and `\\sin` with none —
        not `\\int` alone, not `\\sin` with a power.
        """
        assert spoken("\\int x", rules) == "int x"
        assert spoken("\\sin^2 x", rules) == "sin squared x"

    def test_the_closing_sign_of_a_spoken_head_is_not_spoken(self, rules: SpeechRules) -> None:
        assert spoken("\\lfloor 2{,}5 \\rfloor + 1", rules) == "floor of 2.5 plus 1"
        assert spoken("\\lfloor \\lfloor x \\rfloor \\rfloor", rules) == "floor of floor of x"

    def test_a_closing_sign_nothing_opened_is_spoken_as_it_stands(self, rules: SpeechRules) -> None:
        assert spoken("x \\rfloor", rules) == "x rfloor"


class TestRuleFiveLayout:
    def test_the_spacing_the_catalog_calls_silent(self, rules: SpeechRules) -> None:
        assert spoken("a\\,b", rules) == "a b"

    def test_it_is_the_catalog_that_makes_it_silent(self) -> None:
        without = [record for record in a_small_catalog() if record["id"] != "thin-space"]

        assert spoken("a\\,b", speech_rules(without)) == "a, b"

    def test_sizing_fonts_and_other_spacing_are_layout(self, rules: SpeechRules) -> None:
        assert spoken("\\left( \\frac{p}{2} \\right)^2", rules) == "(p over 2) squared"
        assert spoken("\\displaystyle a\\;+\\!b", rules) == "a plus b"
        assert spoken("\\mathrm{\\frac{a}{b}}", rules) == "a over b"

    def test_the_frame_of_an_environment_is_layout_and_a_row_break_a_comma(
        self, rules: SpeechRules
    ) -> None:
        matrix = "\\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix}"
        array = "\\begin{array}{cc} a & b \\end{array}"

        assert spoken(matrix, rules) == "1 2, 3 4"
        assert spoken(array, rules) == "a b"


class TestRuleSixEverythingElse:
    def test_a_command_nobody_has_words_for_loses_its_backslash(self, rules: SpeechRules) -> None:
        assert spoken("\\alpha \\leq \\beta", rules) == "alpha leq beta"

    def test_text_is_text(self, rules: SpeechRules) -> None:
        assert spoken("\\text{remainder } 2", rules) == "remainder 2"
        assert spoken("\\operatorname{sgn}(x)", rules) == "sgn (x)"
        assert spoken("\\operatorname*{arg\\,min}", rules) == "arg min"

    def test_without_any_rule_it_is_the_fallback_of_order_54_token_by_token(self) -> None:
        nothing = SpeechRules()

        assert spoken("\\frac{1}{2} + \\pi", nothing) == "frac 1 2 + pi"
        assert spoken("x^2", nothing) == "x ^ 2"


class TestTheSpellingsLatexTreatsAsOne:
    def test_an_alias_is_read_as_its_symbol(self) -> None:
        catalog = [
            symbol("prime", "\\prime", "{base} prime", "f\\prime", "f prime"),
            symbol(
                "at-least",
                "\\geq",
                "{left} is at least {right}",
                "3\\geq 2",
                "three is at least two",
            ),
        ]
        rules = speech_rules(catalog)

        assert rules.unarmed == {}
        assert spoken("f'(x) \\ge 0", rules) == "f prime (x) is at least 0"
        assert spoken("f''", rules) == "f prime prime"

    def test_a_spelling_with_a_rule_of_its_own_keeps_it(self) -> None:
        catalog = [
            symbol(
                "at-least",
                "\\geq",
                "{left} is at least {right}",
                "3\\geq 2",
                "three is at least two",
            ),
            symbol(
                "short",
                "\\ge",
                "{left} is no less than {right}",
                "3\\ge 2",
                "three is no less than two",
            ),
        ]

        assert spoken("a \\ge b", speech_rules(catalog)) == "a is no less than b"


class TestARuleIsHeldAgainstItsOwnExample:
    def test_the_order_of_the_slots_is_not_assumed(self) -> None:
        """A template whose roles stand in another order than its slots: this
        file would fill them in the order of the slots — and the example says
        otherwise, so the rule is not used.
        """
        catalog = [
            symbol(
                "under",
                "\\under{a}{b}",
                "{denominator} under {numerator}",
                "\\under{3}{4}",
                "four under three",
                insert="\\under{#?}{#?}",
            )
        ]
        rules = speech_rules(catalog)

        assert rules.armed == {}
        assert rules.unarmed == {"under": "its own example is not spoken as the catalog says"}
        assert spoken("\\under{3}{4}", rules) == "under 3 4"

    def test_a_value_the_catalog_speaks_in_another_form_refuses_the_rule(self) -> None:
        """The delivery's n-th root: "cube root of eight" is not "3 root of 8"."""
        catalog = [
            symbol(
                "root",
                "\\sqrt[n]{x}",
                "{index} root of {radicand}",
                "\\sqrt[3]{8}",
                "cube root of eight",
                insert="\\sqrt[#?]{#?}",
            )
        ]

        assert speech_rules(catalog).unarmed == {
            "root": "its own example is not spoken as the catalog says"
        }

    def test_a_sign_is_refused_by_a_short_example_that_says_otherwise(self) -> None:
        catalog = [symbol("cross", "\\times", "{left} times {right}", "A\\times B", "A cross B")]

        assert speech_rules(catalog).unarmed == {
            "cross": "its own example is not spoken as the catalog says"
        }

    def test_a_sign_is_not_refused_by_an_example_about_more_than_the_sign(self) -> None:
        """Four tokens and more say nothing about the sign alone."""
        catalog = [
            symbol(
                "for-all",
                "\\forall",
                "for all {variable}, {property}",
                "\\forall x: x = x",
                "for all x, x is itself",
            )
        ]
        rules = speech_rules(catalog)

        assert rules.armed == {"sign": ("for-all",)}
        assert spoken("\\forall y", rules) == "for all y"

    def test_a_head_is_refused_when_its_example_does_not_begin_with_it(self) -> None:
        catalog = [
            symbol(
                "matrix",
                "\\begin{bmatrix}a\\end{bmatrix}",
                "matrix {rows}",
                "\\begin{pmatrix}a\\end{pmatrix}",
                "matrix a",
            )
        ]

        assert speech_rules(catalog).unarmed == {
            "matrix": "its own example does not begin with its command"
        }

    def test_a_head_whose_limits_are_spoken_in_another_order_is_not_used(self) -> None:
        """The delivery's product: "product of a for i from one to n" speaks the
        body before the limits; a head is read in place.
        """
        catalog = [
            symbol(
                "product",
                "\\prod_{i}^{n}a",
                "product of {factor} for {index} to {end}",
                "\\prod_{i}^{n}a",
                "product of a for i to n",
                values={"factor": "a", "index": "i", "end": "n"},
            )
        ]
        rules = speech_rules(catalog)

        assert rules.unarmed == {
            "product": "its pattern does not follow its formula from the command on"
        }
        assert spoken("\\prod_{i}^{n}a", rules) == "prod _ i ^ n a"


class TestSymbolsOfTheSameShapeMustAgree:
    def test_one_command_spoken_three_ways_is_nobodys(self) -> None:
        catalog = [
            symbol(
                "segment",
                "\\overline{AB}",
                "segment {points}",
                "\\overline{AB}",
                "segment A B",
                insert="\\overline{#?}",
            ),
            symbol("conjugate", "\\overline{z}", "{z} bar", "\\overline{z}", "z bar"),
            symbol("complement", "\\overline{A}", "not {event}", "\\overline{A}", "not A"),
        ]
        rules = speech_rules(catalog)

        assert rules.armed == {}
        assert set(rules.unarmed.values()) == {
            "several symbols of this shape are spoken differently"
        }
        assert spoken("\\overline{z}", rules) == "overline z"

    def test_two_symbols_that_say_the_same_share_the_rule(self) -> None:
        catalog = [
            symbol("hat", "\\hat{x}", "{base} hat", "\\hat{x}", "x hat", insert="\\hat{#?}"),
            symbol("estimate", "\\hat{p}", "{value} hat", "\\hat{p}", "p hat"),
        ]
        rules = speech_rules(catalog)

        assert rules.armed == {"template": ("hat", "estimate")}
        assert spoken("\\hat{y}", rules) == "y hat"

    def test_a_fixed_script_another_symbol_speaks_differently_is_nobodys(self) -> None:
        """`f^{-1}` is "f inverse", `x^{-1}` is "x to the power of minus one"."""
        catalog = [
            symbol(
                "power",
                "x^{n}",
                "{base} to the power of {exponent}",
                "x^{n}",
                "x to the power of n",
                insert="{#?}^{#?}",
            ),
            contextual(
                "minus",
                "-",
                [
                    ("{left} minus {right}", "7-4", "seven minus four"),
                    ("minus {number}", "-3", "minus three"),
                ],
            ),
            symbol("inverse", "f^{-1}", "{function} inverse", "f^{-1}", "f inverse"),
            symbol(
                "negative-power",
                "x^{-1}",
                "{base} to the power of minus {exponent}",
                "x^{-1}",
                "x to the power of minus one",
            ),
        ]
        rules = speech_rules(catalog)

        assert (
            rules.unarmed["inverse"]
            == "negative-power has the same shape and is spoken differently"
        )
        assert spoken("f^{-1}", rules) == "f to the power of minus 1"

    def test_two_heads_of_one_command_that_begin_differently_are_nobodys(self) -> None:
        catalog = [
            symbol(
                "absolute",
                "\\lvert x\\rvert",
                "absolute value of {x}",
                "\\lvert x\\rvert",
                "absolute value of x",
            ),
            symbol(
                "cardinality",
                "\\lvert M\\rvert",
                "cardinality of {set}",
                "\\lvert M\\rvert",
                "cardinality of M",
            ),
        ]
        rules = speech_rules(catalog)

        assert set(rules.unarmed.values()) == {
            "several symbols begin with this command differently"
        }
        assert spoken("\\lvert x\\rvert", rules) == "lvert x rvert"

    def test_a_derived_sign_must_be_in_every_example_it_stands_in(self) -> None:
        """`a\\mid b` is "a divides b" — but `P(A\\mid B)` is "P of A given B"."""
        divides = symbol(
            "divides", "a\\mid b", "{divisor} divides {number}", "3\\mid 12", "three divides twelve"
        )
        given = symbol(
            "given",
            "P(A\\mid B)",
            "P of {event} given {condition}",
            "P(A\\mid B)",
            "P of A given B",
        )

        alone = speech_rules([divides])
        together = speech_rules([divides, given])

        assert alone.armed == {"derived sign": ("divides",)}
        assert spoken("3 \\mid 12", alone) == "3 divides 12"
        assert together.unarmed["divides"] == "given speaks the same sign differently"
        assert spoken("3 \\mid 12", together) == "3 mid 12"

    def test_a_structure_written_with_a_sign_of_its_own_does_not_change_the_sign(self) -> None:
        catalog = [
            symbol("times", "\\times", "{left} times {right}", "3\\times 4", "three times four"),
            symbol("product-set", "A\\times B", "{left} cross {right}", "A\\times B", "A cross B"),
        ]
        rules = speech_rules(catalog)

        assert rules.unarmed == {"product-set": "an idiom of a sign that is a symbol of its own"}
        assert spoken("A \\times B", rules) == "A times B"


class TestWhatIsNoFormulaStaysAsItIs:
    def test_text_around_a_formula_is_not_touched(self, rules: SpeechRules) -> None:
        text = "The **area** is $\\pi r^2$ — see `x^2` above."

        assert prepare_spoken_text(text, rules) == "The **area** is pi r squared — see `x^2` above."

    def test_a_display_formula_is_one_formula(self, rules: SpeechRules) -> None:
        assert prepare_spoken_text("$$\\frac{a}{b}$$ and $a+b$", rules) == "a over b and a plus b"

    def test_an_escaped_or_a_lonely_dollar_opens_nothing(self, rules: SpeechRules) -> None:
        assert prepare_spoken_text("It costs \\$5, not $.", rules) == "It costs \\$5, not $."
        assert prepare_spoken_text("no formula at all", rules) == "no formula at all"

    def test_an_empty_formula_is_nothing(self, rules: SpeechRules) -> None:
        assert prepare_spoken_text("$ $", rules) == ""


class TestItNeverRaises:
    """The text comes from the browser. A formula no reader should have to take
    is spoken as far as it goes — the read-aloud is never a 500.
    """

    @pytest.mark.parametrize("formula", UNREADABLE_FORMULAS)
    def test_a_broken_formula_is_spoken_as_far_as_it_goes(
        self, formula: str, rules: SpeechRules
    ) -> None:
        assert isinstance(spoken(formula, rules), str)
        assert isinstance(spoken(formula, SpeechRules()), str)

    def test_nesting_deeper_than_any_formula_is_spoken_flat_and_not_a_recursion_error(
        self, rules: SpeechRules
    ) -> None:
        """Five thousand opening braces are a text the route accepts. Without a
        bound on the depth they ended in a `RecursionError` — measured before
        the bound was there — and the read-aloud in a 500.
        """
        braces = "{" * 5000 + "x" + "}" * 5000
        fractions = "\\frac{1}{" * 3000 + "x" + "}" * 3000
        scripts = "x" + "^{2" * 4000 + "}" * 4000

        for formula in (braces, fractions, scripts):
            said = spoken(formula, rules)
            assert "x" in said.split(), formula[:20]

    def test_within_the_bound_a_nested_formula_is_read_group_by_group(
        self, rules: SpeechRules
    ) -> None:
        """Counter-probe: the bound does not flatten what a formula really nests."""
        nested = "\\frac{" * 12 + "a" + "}{2}" * 12

        assert spoken(nested, rules) == "a" + " over 2" * 12
        assert "{" not in spoken("{" * 30 + "x" + "}" * 30, rules)

    def test_no_run_of_tokens_of_the_delivery_raises(self) -> None:
        """Two thousand formulas put together from the tokens the delivery is
        written with, in an order no one would write — a fixed seed, so a
        failure is a formula that can be named.
        """
        records = delivered()
        rules = speech_rules(records)
        alphabet = sorted(
            {
                token
                for record in records
                for token in re.findall(r"\\[A-Za-z]+\*?|\\.|\S", str(record["latex"]))
            }
        )
        assert len(alphabet) > 100
        dice = random.Random(49)  # noqa: S311 - a reproducible formula, not a secret

        for _ in range(2000):
            formula = "".join(dice.choice(alphabet) for _ in range(dice.randint(1, 12)))
            assert isinstance(prepare_spoken_text(f"${formula}$", rules), str), formula

    def test_a_symbol_without_speech_in_the_spoken_language_is_named_not_raised(self) -> None:
        record = symbol("plus", "+", "{left} plus {right}", "7+4", "seven plus four")
        record["speech"] = {"zz": record["speech"][SPOKEN_LANGUAGE]}

        rules = speech_rules([record, {"id": "bare", "latex": "x"}])

        assert rules.armed == {}
        assert rules.unarmed == {
            "plus": f"no speech in '{SPOKEN_LANGUAGE}'",
            "bare": f"no speech in '{SPOKEN_LANGUAGE}'",
        }

    def test_the_same_catalog_gives_the_same_rules_and_the_same_words(self) -> None:
        first, second = speech_rules(a_small_catalog()), speech_rules(a_small_catalog())

        assert first == second
        assert spoken("\\frac{1}{2}", first) == spoken("\\frac{1}{2}", second)


# --- The delivery ---------------------------------------------------------------------------


def delivered() -> list[dict[str, Any]]:
    """The symbols of the delivery, read with nothing but `json`."""
    records: list[dict[str, Any]] = documents()[SYMBOL_DOCUMENT]["symbole"]
    assert len(records) >= MIN_SYMBOLS
    return records


def examples_of(record: dict[str, Any]) -> list[dict[str, Any]]:
    speech = record["speech"][SPOKEN_LANGUAGE]
    return list(speech["tests"]) if "tests" in speech else [speech["test"]]


def words(text: str) -> str:
    """Speech as this file compares it — independent of the module's own helper:
    lower case, no brackets, blanks evened out. Number words are **not** evened
    out here; a comparison that needs them names the number as the catalog does.
    """
    return " ".join(re.sub(r"[()\[\]{}]", " ", text.lower()).split())


def pattern_of(records: list[dict[str, Any]], identifier: str, *values: str) -> str:
    """The delivery's own pattern of a symbol, its roles filled in order."""
    record = next(record for record in records if record["id"] == identifier)
    filled = iter(values)
    return re.sub(
        r"\{[a-z][a-z0-9_]*\}",
        lambda _: next(filled),
        str(record["speech"][SPOKEN_LANGUAGE]["primary"]),
    )


@pytest.fixture(scope="module")
def delivery_rules() -> SpeechRules:
    return speech_rules(delivered())


class TestTheDelivery:
    def test_every_symbol_is_armed_or_carries_its_reason(self, delivery_rules: SpeechRules) -> None:
        ids = [record["id"] for record in delivered()]
        armed = [identifier for found in delivery_rules.armed.values() for identifier in found]

        assert len(armed) == len(set(armed))
        assert not set(armed) & set(delivery_rules.unarmed)
        assert set(armed) | set(delivery_rules.unarmed) == set(ids)
        assert all(reason.strip() for reason in delivery_rules.unarmed.values())
        assert set(delivery_rules.armed) <= set(RULE_KINDS)

    def test_every_name_and_every_silent_symbol_is_used(self, delivery_rules: SpeechRules) -> None:
        by_mode: dict[str, list[str]] = {}
        for record in delivered():
            by_mode.setdefault(record["speech"][SPOKEN_LANGUAGE]["mode"], []).append(record["id"])

        assert len(by_mode["name"]) >= 20
        assert sorted(delivery_rules.armed["name"]) == sorted(by_mode["name"])
        assert sorted(delivery_rules.armed["silent"]) == sorted(by_mode["silent"])

    def test_every_sign_of_its_own_is_a_symbol_written_as_one_token(
        self, delivery_rules: SpeechRules
    ) -> None:
        latex = {record["id"]: str(record["latex"]) for record in delivered()}

        assert len(delivery_rules.armed["sign"]) >= 20
        for identifier in delivery_rules.armed["sign"]:
            assert re.fullmatch(r"\\[A-Za-z]+(\{[^{}]*\})?|\\.|\S", latex[identifier]), identifier

    @pytest.mark.parametrize("kind", ARMED_BY_THEIR_EXAMPLE)
    def test_a_rule_armed_by_its_example_speaks_that_example(
        self, kind: str, delivery_rules: SpeechRules
    ) -> None:
        """Asked again from the outside, through the public function — with the
        numbers of the example written as the catalog writes them.
        """
        records = {record["id"]: record for record in delivered()}
        assert delivery_rules.armed[kind]

        for identifier in delivery_rules.armed[kind]:
            said = [
                (words(spoken(example["latex"], delivery_rules)), words(example["spoken"]))
                for example in examples_of(records[identifier])
            ]
            assert any(here == there or number_words(here) == there for here, there in said), (
                identifier,
                said,
            )

    def test_more_than_half_of_the_catalog_speaks(self, delivery_rules: SpeechRules) -> None:
        """A floor, not the number — the number is in the report of order 49 and
        moves with the catalog.
        """
        records = delivered()
        armed = sum(len(found) for found in delivery_rules.armed.values())
        examples = [example for record in records for example in examples_of(record)]
        as_the_catalog = sum(
            number_words(words(spoken(example["latex"], delivery_rules)))
            == words(example["spoken"])
            for example in examples
        )

        assert armed * 2 > len(records)
        assert as_the_catalog * 2 > len(examples)

    def test_the_school_core_is_read_in_the_catalogs_words(
        self, delivery_rules: SpeechRules
    ) -> None:
        """A fraction, a power, a root, a relation, a function, an integral with
        limits — each expectation built from the delivery's own pattern.
        """
        records = delivered()

        assert spoken("\\frac{3}{4}", delivery_rules) == pattern_of(records, "bruch", "3", "4")
        assert spoken("x^{n}", delivery_rules) == pattern_of(records, "potenz", "x", "n")
        assert spoken("x^2", delivery_rules) == pattern_of(records, "quadrat", "x")
        assert spoken("\\sqrt{9}", delivery_rules) == pattern_of(records, "wurzel", "9")
        assert spoken("a \\leq b", delivery_rules) == pattern_of(
            records, "kleiner-gleich", "a", "b"
        )
        assert spoken("\\sin x", delivery_rules) == pattern_of(records, "sinus", "x")
        assert spoken("\\int_0^1 x", delivery_rules).startswith(
            pattern_of(records, "bestimmtes-integral", "0", "1", "x", "").split(" x ")[0]
        )

    def test_the_fallback_is_gone_where_a_symbol_fits(self, delivery_rules: SpeechRules) -> None:
        """The named limit of order 54 §4: `$\\frac{3}{4}$` was "frac{3}{4}"."""
        text = prepare_spoken_text("$\\frac{3}{4}$ and $\\pi$", delivery_rules)

        assert "frac" not in text
        assert "{" not in text


class TestTheStoredCatalogSpeaksAsTheDelivery:
    def test_the_rules_of_the_database_are_the_rules_of_the_files(
        self, eingerichtete_datenbank: Datenbank, delivery_rules: SpeechRules
    ) -> None:
        stored = speech_rules(read_catalog(eingerichtete_datenbank).symbol_records)

        assert stored == delivery_rules


_NUMBER_WORDS = {
    "0": "zero",
    "1": "one",
    "2": "two",
    "3": "three",
    "4": "four",
    "5": "five",
    "6": "six",
    "7": "seven",
    "8": "eight",
    "9": "nine",
    "10": "ten",
    "12": "twelve",
    "16": "sixteen",
    "17": "seventeen",
    "90": "ninety",
    "100": "one hundred",
    "200": "two hundred",
}


def number_words(text: str) -> str:
    """The digits of a spoken text as the catalog's examples write them — the
    few numbers those examples use, written down here and not taken from the
    module under test.
    """
    return " ".join(_NUMBER_WORDS.get(word, word) for word in text.split())
