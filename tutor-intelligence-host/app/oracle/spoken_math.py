"""**Formulas for the ear — the one place** (order 54 §4, replaced by order 49 §4).

> `app/oracle/spoken_math.py` (54 §4) ersetzt die benannte Grenze: Formelstellen
> werden über die Sprechweise des Katalogs vorbereitet, wo ein Symbol passt. Die
> Ersetzung bleibt an **genau einer** Stelle.
>
> — order 49 §4, quoted, not translated

This file is that place. `prepare_spoken_text()` is the only function of the
host that rewrites a formula for speech, and `app/oracle/tutor_voice.py` is the
only caller; `tests/integration/test_tutor_access.py` holds both over the source
of `app/`.

Until order 49 a formula was spoken as a symbol's label when it **was** that
symbol, and as its LaTeX without backslashes otherwise — `$\\frac{1}{2}$` became
`frac{1}{2}`. Order 54 named that as a limit. Since order 49 every symbol of the
catalog carries how it is spoken (`speech`, one of four modes), and this file
uses it: **a literal reading, in the catalog's words**.

## What is spoken how — the rules, exactly

A formula is `$$…$$` or `$…$`; `$$` is tried first, so a display formula is not
read as two empty inline ones. A `\\$` is an escaped dollar and opens nothing. A
`$` without its partner stays as it is. Inside a formula, from left to right:

1. **A name.** A run of tokens that is exactly the LaTeX of a symbol spoken by
   `name` becomes that name: `\\pi` → "pi", `\\mathbb{R}` → "R". The longest
   run wins.
2. **A sign.** A single token whose symbol is spoken by a `pattern` is replaced
   by the words of the pattern, where it stands: `a \\leq b` → "a is less than
   or equal to b" (from "{left} is less than or equal to {right}"), `5\\%` →
   "5 percent". A `contextual` symbol takes its first reading that fits the
   place — behind an operand the first with a role on both sides, else the
   first with a role only behind it. A token that is no symbol of its own is a
   sign too where a symbol is written as that token between or behind its
   operands: `n!` is "{number} factorial", so `!` → "factorial".
3. **A structure with slots.** A symbol that is a command and its arguments —
   `\\frac{#?}{#?}`, `\\dot{x}` — or a script, `{#?}^{#?}`, is matched with
   its arguments; each argument is spoken by these same rules and the pattern
   is filled in: `\\frac{3}{4}` → "3 over 4". A script with a **fixed** argument
   has its own words where the catalog has them: `x^{2}` → "x squared",
   `90^\\circ` → "90 degrees". A letter in a font the catalog speaks is filled
   in the same way: `\\mathbf{v}` → "vector v".
4. **A head.** The command a structure begins with is spoken as the words its
   pattern begins with: `\\sin(x)` is "sine of {argument}", so `\\sin` → "sine
   of". Limits written at the command are part of it: `\\int_a^b` is "integral
   from {lower_limit} to {upper_limit} of …", so `\\int_0^1 x` → "integral
   from 0 to 1 of x". The words between **further** roles of the pattern are not
   spoken — the command is read, not the formula behind it. A closing sign that
   belongs to a spoken head is not spoken: `\\lfloor x\\rfloor` → "floor of x".
5. **Not spoken — layout.** The spacing of the `silent` symbols (`\\,`,
   `\\quad`) and LaTeX's other spacing; the braces of a group; the sizing of a
   delimiter (`\\left`, `\\right`); a font command; the frame of an environment
   (`\\begin{…}`, `\\end{…}`) and its cell separator `&`. A row break `\\\\`
   becomes a comma.
6. **Everything else** is spoken as it stands, a command without its backslash,
   the content of `\\text{…}` as text — the fallback of order 54, now for the
   single token instead of the whole formula.

Digits stay digits: a speech engine reads "3" as the catalog writes "three".

Spellings LaTeX itself treats as one are read as one: `'` is `\\prime`, and
`\\ge`, `\\le`, `\\ne` are `\\geq`, `\\leq`, `\\neq`.

## Every rule is held against the catalog's own examples

Every symbol carries an example — a formula, the value of each role, and how it
is spoken. A rule read off a symbol is **armed** only if no example of the
catalog that has the rule's shape speaks against it:

- **a name, a structure with slots, a fixed script, a font, a derived sign**
  when this file, with the rule, speaks the symbol's own example as the catalog
  does;
- **a sign that is a symbol of its own** likewise — or when its example is
  longer than the sign and its two operands, and so says nothing about the sign
  alone;
- **a head** when the symbol's example begins with the command, and its speech
  with the words — the limits spoken as the values of the example say;

and only when the symbols of the **same shape** agree. Several symbols that are the
same command on plain operands (`\\overline{AB}` is a segment, `\\overline{z}` a
conjugate, `\\overline{A}` a complement), the same fixed script (`f^{-1}` is "f
inverse", `x^{-1}` is "x to the power of minus one"), or that begin with the
same command (`\\lvert x\\rvert` is an absolute value, a cardinality and a
modulus) must be spoken alike, or the rule is nobody's. A derived sign must be
in the speech of every example in which the token stands that way: `a\\mid b`
is "a divides b", but `P(A\\mid B)` is "P of A given B" — so `\\mid` is not
"divides".

Compared are the words: case, brackets, and "three" against "3" do not count.
So nothing about a rule is assumed that an example could show to be otherwise —
not that the slots of a template stand in the order of its roles, not that a
sign means the same everywhere.

What is not armed falls to rule 6. `SpeechRules.unarmed` names every such
symbol with its reason, and `tests/oracle/test_spoken_math.py` holds the
numbers against the delivery: how many symbols speak, by kind of rule, and how
many of the catalog's own examples come out as the catalog says.

## What it is not

Not a reader of mathematics: it knows no precedence and no meaning. `\\frac
{\\mathrm{d}y}{\\mathrm{d}x}` is "d y over d x", not "d y d x" as the catalog
says for the derivative; `f(x)` is "f (x)", not "f of x" — whether a letter in
front of a bracket is a function or a factor is not written in the formula. The
idioms of the catalog are symbols of their own, and this file reads the signs
they are written with.
Not a Markdown remover: `**`, `#` and lists reach the TTS provider as they are.
Not a guard: the text comes from the browser and is untrusted; this function
only prepares it for the one place it goes to — the TTS provider, never a prompt.

**English**, the product language since order 36 — the language the tutor
speaks. A symbol without English speech is spoken by rule 6.

Deterministic by construction: no model, no network, no randomness — the same
text and the same catalog give the same words.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Final

#: `$$…$$` first, then `$…$` — neither opened by an escaped dollar.
_FORMULA: Final = re.compile(
    r"(?<!\\)\$\$(?P<display>.+?)(?<!\\)\$\$|(?<!\\)\$(?P<inline>.+?)(?<!\\)\$",
    re.DOTALL,
)

#: The language the catalog's speech is taken in — the product language since order 36.
SPOKEN_LANGUAGE: Final = "en"

# --- LaTeX as this file reads it ---------------------------------------------------

#: Commands whose argument is text, not a formula.
_TEXT_COMMANDS: Final = ("text", "textrm", "textit", "textbf", "textnormal", "operatorname")
#: Commands that set their argument in a font.
_FONT_COMMANDS: Final = (
    "mathrm",
    "mathbf",
    "mathit",
    "mathsf",
    "mathtt",
    "mathcal",
    "mathbb",
    "mathfrak",
    "boldsymbol",
)
_WITH_ARGUMENT: Final = "|".join((*_TEXT_COMMANDS, *_FONT_COMMANDS)).replace(
    "operatorname", r"operatorname\*?"
)
#: With their argument these are **one** token: `\\mathbb{R}` is a letter, not a
#: command and a group; `\\begin{pmatrix}` is the frame of an environment.
_TOKEN: Final = re.compile(
    r"\\begin\{array\}\{[^{}]*\}"  # an array with its column specification
    r"|\\(?:begin|end)\{[A-Za-z]+\*?\}"
    r"|\\(?:" + _WITH_ARGUMENT + r")\{[^{}]*\}"
    r"|\\[A-Za-z]+"  # a control word
    r"|\\."  # a control symbol
    r"|\d+(?:(?:\.|\{,\})\d+)?"  # a number, with a decimal point or the German `{,}`
    r"|\S",
    re.DOTALL,
)
_ARGUMENT_TOKEN: Final = re.compile(r"\\(" + _WITH_ARGUMENT + r")\{([^{}]*)\}", re.DOTALL)
_ENVIRONMENT: Final = re.compile(r"\\(?:begin|end)\{.*", re.DOTALL)
_ROW_BREAK: Final = "\\\\"
#: Rule 5, as far as LaTeX itself says it: sizing, style, spacing, the cell
#: separator, and a font command that stands without a plain argument. The
#: spacing the **catalog** calls silent is in `SpeechRules.silent`.
_LAYOUT: Final = frozenset(
    {
        *("\\" + size for size in ("left", "right", "middle", "big", "Big", "bigg", "Bigg")),
        *("\\" + size + side for size in ("big", "Big", "bigg", "Bigg") for side in "lr"),
        *("\\" + style for style in ("displaystyle", "textstyle", "scriptstyle")),
        "\\limits",
        "\\nolimits",
        "\\!",
        "\\;",
        "\\:",
        "\\ ",
        "~",
        "&",
        *("\\" + font for font in _FONT_COMMANDS),
    }
)
#: Spellings LaTeX treats as one. Read as the right-hand one **when the
#: left-hand one has no rule of its own**.
_ALIASES: Final[Mapping[str, str]] = {
    "'": "\\prime",
    "\\ge": "\\geq",
    "\\le": "\\leq",
    "\\ne": "\\neq",
}
_SCRIPTS: Final = ("_", "^")
#: What a sign does not stand "behind": an opening bracket and a separator.
_NO_OPERAND: Final = frozenset({"(", "[", "{", "\\{", ",", ";"})

#: A role placeholder in a speech pattern.
_PLACEHOLDER: Final = re.compile(r"\{([a-z][a-z0-9_]*)\}")
#: The placeholder of an insert template.
_SLOT: Final = "#?"
_SLOT_MARK: Final = "\x00"
#: The most tokens an example may have to say something about a sign alone:
#: the sign and an operand on each side.
_SIGN_AND_TWO_OPERANDS: Final = 3
#: How deep groups may nest. The text comes from the browser: a few thousand
#: opening braces would otherwise end in a `RecursionError` — and the route in a
#: 500. No formula a tutor writes comes near it; what lies deeper is spoken flat.
_MAX_DEPTH: Final = 40

_SMALL: Final = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
)
_TENS: Final = ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_FIRST_TEN: Final = 20
_HUNDRED: Final = 100
_THOUSAND: Final = 1000


@dataclass(frozen=True)
class _Node:
    """One piece of a formula: a token, a group `{…}`, or words already found."""

    kind: str  # "token" | "group" | "spoken"
    text: str = ""
    children: tuple[_Node, ...] = ()
    #: For words already found: the tokens they stand for.
    tokens: tuple[str, ...] = ()


def _tokens(formula: str) -> list[str]:
    """The tokens of a formula, without its layout."""
    return [
        token if token.startswith("\\") else token.replace("{,}", ".")
        for token in _TOKEN.findall(formula)
        if token not in _LAYOUT
    ]


def _parse(tokens: Sequence[str | _Node]) -> tuple[_Node, ...]:
    """Tokens to nodes, braces to groups. A brace without its partner stays a
    token — an unbalanced formula is spoken as far as it goes, not refused. So
    does a brace deeper than `_MAX_DEPTH`, with the brace that closes it.
    """
    stack: list[list[_Node]] = [[]]
    too_deep = 0
    for piece in tokens:
        if isinstance(piece, _Node):
            stack[-1].append(piece)
        elif piece == "{" and len(stack) > _MAX_DEPTH:
            too_deep += 1
            stack[-1].append(_Node("token", piece))
        elif piece == "}" and too_deep:
            too_deep -= 1
            stack[-1].append(_Node("token", piece))
        elif piece == "{":
            stack.append([])
        elif piece == "}" and len(stack) > 1:
            children = tuple(stack.pop())
            stack[-1].append(_Node("group", children=children))
        else:
            stack[-1].append(_Node("token", piece))
    while len(stack) > 1:  # a group that was never closed: its content, flat
        unclosed = stack.pop()
        stack[-1].extend([_Node("token", "{"), *unclosed])
    return tuple(stack[0])


def _flat(nodes: Iterable[_Node]) -> tuple[str, ...]:
    """The tokens of nodes, groups opened — what a fixed argument is compared by."""
    found: list[str] = []
    for node in nodes:
        if node.kind == "group":
            found.extend(_flat(node.children))
        elif node.kind == "spoken":
            found.extend(node.tokens)
        else:
            found.append(node.text)
    return tuple(found)


def _is_command(token: str) -> bool:
    return len(token) > 1 and token.startswith("\\") and token != _ROW_BREAK


def _is_environment(token: str) -> bool:
    return _ENVIRONMENT.fullmatch(token) is not None


def _is_sign_like(token: str) -> bool:
    """Whether a token can be a sign between or behind operands: a command
    without an argument of its own, or a character that is no letter, digit,
    bracket or separator.
    """
    if _is_command(token):
        return not _is_environment(token) and _ARGUMENT_TOKEN.fullmatch(token) is None
    return len(token) == 1 and not token.isalnum() and token not in "_^()[]{},." + _SLOT_MARK


# --- The rules -----------------------------------------------------------------------


@dataclass(frozen=True)
class _TokenWords:
    """What a single sign is replaced by, by where it stands."""

    #: Between two operands — "{left} plus {right}" gives "plus".
    between: str | None = None
    #: In front of its operand — "minus {number}" gives "minus".
    before: str | None = None
    #: Behind its operand — "{number} percent" gives "percent".
    behind: str | None = None

    def at(self, *, behind_an_operand: bool) -> str | None:
        if behind_an_operand:
            return self.between or self.behind or self.before
        return self.before or self.between


@dataclass(frozen=True)
class _Template:
    """A command with its arguments, or a script — and the pattern it fills."""

    symbol_id: str
    #: `"["` for an optional argument in brackets, `"{"` for one in braces.
    arguments: tuple[str, ...]
    #: The roles of the pattern in the order of the template's slots.
    roles: tuple[str, ...]
    pattern: str


@dataclass(frozen=True)
class _Frame:
    """The words of a head: in front of its limits, between them, behind them."""

    #: One more than the command has limits.
    words: tuple[str, ...]
    #: The sign that closes what the head opened; not spoken.
    closer: str | None = None


@dataclass(frozen=True)
class SpeechRules:
    """How the catalog speaks — everything `prepare_spoken_text()` needs.

    Built per call from the catalog as it stands (`speech_rules()`); no copy is
    held anywhere, so a change in the console applies to the next read-aloud.
    """

    #: Exact token runs and what they are called.
    names: Mapping[tuple[str, ...], str] = field(default_factory=dict)
    #: A sign and its words.
    words: Mapping[str, _TokenWords] = field(default_factory=dict)
    #: Command → its templates, the one with the most arguments first.
    commands: Mapping[str, tuple[_Template, ...]] = field(default_factory=dict)
    #: Font command → the pattern a letter in it fills.
    fonts: Mapping[str, str] = field(default_factory=dict)
    #: `"^"` and `"_"` → the template of a script.
    scripts: Mapping[str, _Template] = field(default_factory=dict)
    #: `(sign, the tokens of a fixed argument)` → the words behind the base.
    fixed_scripts: Mapping[tuple[str, tuple[str, ...]], str] = field(default_factory=dict)
    #: `(command, its limits: "", "_", "^" or "_^")` → the words of the head.
    frames: Mapping[tuple[str, str], _Frame] = field(default_factory=dict)
    silent: frozenset[str] = frozenset()
    #: Kind of rule → the symbols whose speech is used.
    armed: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    #: Symbol id → why its speech is not used. Spoken by rule 6.
    unarmed: Mapping[str, str] = field(default_factory=dict)

    @property
    def longest_name(self) -> int:
        return max((len(run) for run in self.names), default=0)

    def has_rule(self, token: str) -> bool:
        """Whether a token is spoken by a rule of its own."""
        return (
            token in self.words
            or (token,) in self.names
            or token in self.commands
            or token in self.silent
            or any(command == token for command, _ in self.frames)
        )


def _fill(pattern: str, values: Mapping[str, str]) -> str:
    return _PLACEHOLDER.sub(lambda match: values[match.group(1)], pattern)


def _segments(pattern: str) -> tuple[list[str], list[str]]:
    """`(texts around the placeholders, roles)` — "{a} plus {b}" → (["", "plus", ""], [a, b])."""
    roles = _PLACEHOLDER.findall(pattern)
    return [part.strip() for part in _PLACEHOLDER.split(pattern)[0::2]], roles


def _shape(pattern: str) -> str:
    """A pattern without the names of its roles — what two symbols agree in."""
    return _PLACEHOLDER.sub("{}", pattern)


def _words_of(pattern: str) -> _TokenWords | None:
    """The words a single sign stands for, read off its pattern — or `None` when
    the pattern has a shape a sign in place cannot carry.
    """
    texts, roles = _segments(pattern)
    if len(roles) == 2 and not texts[0] and not texts[2] and texts[1]:
        return _TokenWords(between=texts[1])
    if roles and texts[0]:
        return _TokenWords(before=texts[0])
    if len(roles) == 1 and texts[1]:
        return _TokenWords(behind=texts[1])
    if not roles and texts[0]:
        return _TokenWords(before=texts[0], between=texts[0])
    return None


def _template_shape(written: str) -> tuple[str, tuple[str, ...]] | None:
    """`(command or script sign, the kinds of its arguments)` for something
    written as a command and its slots, or as a script — `\\frac{#?}{#?}`,
    `\\sqrt[#?]{#?}`, `{#?}^{#?}` — else `None`.
    """
    tokens = _tokens(written.replace(_SLOT, _SLOT_MARK))
    slot = ["{", _SLOT_MARK, "}"]
    script = 7  # {#?} ^ {#?}
    is_script = len(tokens) == script and tokens[3] in _SCRIPTS
    if is_script and tokens[:3] == slot and tokens[4:] == slot:
        return tokens[3], ("{", "{")
    if not tokens or not re.fullmatch(r"\\[A-Za-z]+", tokens[0]):
        return None
    arguments: list[str] = []
    rest = tokens[1:]
    while rest:
        if rest[:3] == slot:
            arguments.append("{")
        elif rest[:3] == ["[", _SLOT_MARK, "]"]:
            arguments.append("[")
        else:
            return None
        rest = rest[3:]
    return (tokens[0], tuple(arguments)) if arguments else None


def _written_with_slots(record: Mapping[str, Any]) -> str:
    """The insert template of a symbol — or, where it has none, its LaTeX with
    every single letter in braces read as a slot: `\\dot{x}` is `\\dot{#?}`.
    """
    if "insert" in record:
        return str(record["insert"])
    return re.sub(r"\{[A-Za-z]\}", "{" + _SLOT + "}", str(record["latex"]))


def _number_in_words(number: str) -> str:
    """A number the way the catalog's examples write it: "one hundred
    twenty-six", "three point one four". For comparing, never for speaking.
    """
    whole, _, fraction = number.partition(".")
    value = int(whole)

    def below_thousand(count: int) -> str:
        parts: list[str] = []
        if count >= _HUNDRED:
            parts.append(f"{_SMALL[count // _HUNDRED]} hundred")
            count %= _HUNDRED
        if count >= _FIRST_TEN:
            tens = _TENS[count // 10 - 2]
            parts.append(tens if count % 10 == 0 else f"{tens}-{_SMALL[count % 10]}")
        elif count or not parts:
            parts.append(_SMALL[count])
        return " ".join(parts)

    words = (
        below_thousand(value)
        if value < _THOUSAND
        else f"{below_thousand(value // _THOUSAND)} thousand"
        + (f" {below_thousand(value % _THOUSAND)}" if value % _THOUSAND else "")
    )
    if fraction:
        words += " point " + " ".join(_SMALL[int(digit)] for digit in fraction)
    return words


def _comparable(spoken: str) -> str:
    """Speech for comparison: lower case, digits as number words, no brackets,
    blanks evened out. The catalog writes "sine of alpha" where this file says
    "sine of (alpha)", and "three" where it says "3".
    """
    text = re.sub(r"\d+(?:\.\d+)?", lambda match: _number_in_words(match.group(0)), spoken)
    text = re.sub(r"[()\[\]{}]", " ", text.lower())
    return re.sub(r"\s+([,.;:!?])", r"\1", " ".join(text.split()))


def _has_words(speech: str, words: str) -> bool:
    return f" {_comparable(words)} " in f" {_comparable(speech)} "


def _begins_with(speech: str, words: str) -> bool:
    return f"{_comparable(speech)} ".startswith(f"{_comparable(words)} ")


# --- Speaking ------------------------------------------------------------------------


def _with_names(tokens: Sequence[str], rules: SpeechRules) -> list[str | _Node]:
    """Rule 1: the longest run of tokens that is the LaTeX of a named symbol."""
    result: list[str | _Node] = []
    position = 0
    longest = rules.longest_name
    while position < len(tokens):
        for length in range(min(longest, len(tokens) - position), 0, -1):
            run = tuple(tokens[position : position + length])
            if run in rules.names:
                result.append(_Node("spoken", rules.names[run], tokens=run))
                position += length
                break
        else:
            result.append(tokens[position])
            position += 1
    return result


def _nodes(formula: str, rules: SpeechRules) -> tuple[_Node, ...]:
    return _parse(_with_names(_tokens(formula), rules))


def _argument(
    nodes: Sequence[_Node], position: int, kind: str
) -> tuple[Sequence[_Node], int] | None:
    """The argument of the kind asked for at `position`: `(its nodes, the
    position behind it)`, or `None` when there is none.
    """
    if position >= len(nodes):
        return None
    node = nodes[position]
    if kind == "{":
        if node.kind == "group":
            return node.children, position + 1
        if node.kind == "token" and node.text in ("^", "_", "[", "]"):
            return None
        return (node,), position + 1  # TeX takes the next single token
    if node.kind != "token" or node.text != "[":
        return None
    for end in range(position + 1, len(nodes)):
        if nodes[end].kind == "token" and nodes[end].text == "]":
            return nodes[position + 1 : end], end + 1
    return None


def _limits(nodes: Sequence[_Node], position: int) -> tuple[dict[str, Sequence[_Node]], int]:
    """The scripts written at `position`, each once: `(sign → its argument, the
    position behind them)`.
    """
    found: dict[str, Sequence[_Node]] = {}
    while position < len(nodes) and nodes[position].kind == "token":
        sign = nodes[position].text
        if sign not in _SCRIPTS or sign in found:
            break
        argument = _argument(nodes, position + 1, "{")
        if argument is None:
            break
        found[sign], position = argument
    return found, position


def _signature(limits: Mapping[str, object]) -> str:
    return "".join(sign for sign in _SCRIPTS if sign in limits)


def _as_it_stands(token: str, rules: SpeechRules) -> str:
    """Rule 6: a token nobody has words for."""
    with_argument = _ARGUMENT_TOKEN.fullmatch(token)
    if with_argument is None:
        return token.removeprefix("\\")
    command, content = with_argument.group(1).rstrip("*"), with_argument.group(2)
    if command in _TEXT_COMMANDS or "\\" not in content:
        return " ".join(re.sub(r"\\[A-Za-z]+|\\.", " ", content).split())
    return _speak_formula(content, rules)  # a symbol in a font: `\\boldsymbol{\\alpha}`


def _in_its_font(token: str, rules: SpeechRules) -> str:
    """Rule 3 for a letter in a font the catalog speaks; else rule 6."""
    value = _as_it_stands(token, rules)
    with_argument = _ARGUMENT_TOKEN.fullmatch(token)
    pattern = rules.fonts.get("\\" + with_argument.group(1)) if with_argument else None
    return value if pattern is None else _PLACEHOLDER.sub(lambda _: value, pattern)


def _speak_token(
    token: str,
    nodes: Sequence[_Node],
    position: int,
    rules: SpeechRules,
    closers: list[str],
    *,
    behind_an_operand: bool,
) -> tuple[list[str], int, bool | None]:
    """One token: `(its words, the position behind what it took, whether they
    are an operand)`. `None` for the last: decided by the caller, who binds the
    scripts that follow.
    """
    if closers and token == closers[-1]:
        closers.pop()
        return [], position, True
    if token == _ROW_BREAK:
        return [","], position, False
    if token in rules.silent:
        return [], position, behind_an_operand
    for template in rules.commands.get(token, ()):
        filled = _fill_template(template, nodes, position, rules)
        if filled is not None:
            return [filled[0]], filled[1], None
    limits, behind = _limits(nodes, position)
    frame = rules.frames.get((token, _signature(limits)))
    if frame is not None:
        said = [frame.words[0]]
        for sign, following in zip(_signature(limits), frame.words[1:], strict=True):
            said.extend([*_speak(limits[sign], rules), following])
        if frame.closer is not None:
            closers.append(frame.closer)
        return [word for word in said if word], behind, False
    sign_words = rules.words.get(token)
    words = sign_words.at(behind_an_operand=behind_an_operand) if sign_words else None
    if sign_words is not None and words is not None:
        return [words], position, words == sign_words.behind
    if _is_environment(token):
        return [], position, behind_an_operand
    return [_in_its_font(token, rules)], position, None


def _speak(nodes: Sequence[_Node], rules: SpeechRules) -> list[str]:
    """The words of a run of nodes — rules 2 to 6 of the module head."""
    spoken: list[str] = []
    #: Closing signs of heads that were spoken, the innermost last.
    closers: list[str] = []
    #: Whether the last thing spoken was an operand — what a sign stands behind.
    operand = False
    position = 0
    while position < len(nodes):
        node = nodes[position]
        position += 1
        if node.kind == "spoken":
            atom = [node.text]
        elif node.kind == "group":
            atom = _speak(node.children, rules)
        elif node.text in _SCRIPTS:
            position -= 1  # a script with nothing in front of it
            atom = []
        else:
            token = node.text if rules.has_rule(node.text) else _ALIASES.get(node.text, node.text)
            atom, position, decided = _speak_token(
                token, nodes, position, rules, closers, behind_an_operand=operand
            )
            if decided is not None:
                spoken.extend(atom)
                operand = decided
                continue

        # A script binds to what stands in front of it.
        while position < len(nodes) and nodes[position].kind == "token":
            script = nodes[position].text
            if script not in _SCRIPTS:
                break
            raised = _argument(nodes, position + 1, "{")
            if raised is None:
                if not atom:
                    atom = [script]  # a script sign and nothing it could raise
                    position += 1
                break
            fixed = rules.fixed_scripts.get((script, _flat(raised[0])))
            template = rules.scripts.get(script)
            if fixed is not None:
                atom = [*atom, fixed]
            elif template is not None:
                argument = " ".join(_speak(raised[0], rules))
                values = dict(zip(template.roles, (" ".join(atom), argument), strict=True))
                atom = [_fill(template.pattern, values).strip()]
            else:
                atom = [*atom, script, *_speak(raised[0], rules)]
            position = raised[1]
        spoken.extend(word for word in atom if word)
        operand = bool(atom) and not (node.kind == "token" and node.text in _NO_OPERAND)
    return spoken


def _fill_template(
    template: _Template, nodes: Sequence[_Node], position: int, rules: SpeechRules
) -> tuple[str, int] | None:
    """Rule 3 for a command: its arguments, spoken, put into its pattern."""
    values: dict[str, str] = {}
    for kind, role in zip(template.arguments, template.roles, strict=True):
        found = _argument(nodes, position, kind)
        if found is None:
            return None
        values[role] = " ".join(_speak(found[0], rules))
        position = found[1]
    return _fill(template.pattern, values), position


def _speak_formula(formula: str, rules: SpeechRules) -> str:
    text = " ".join(" ".join(_speak(_nodes(formula, rules), rules)).split())
    # A comma stands at the word in front of it; a bracket at what it encloses.
    text = re.sub(r"\s+([,.;:)\]!?])", r"\1", text)
    return re.sub(r"([(\[])\s+", r"\1", text)


def prepare_spoken_text(text: str, rules: SpeechRules) -> str:
    """The text as it is sent to the TTS provider — **the one place a formula is
    rewritten for speech** (order 54 §4, order 49 §4).

    `rules` is how the catalog speaks (`speech_rules()`); with no rules at all
    every formula is spoken by rules 5 and 6, the fallback of order 54.
    """

    def spoken(match: re.Match[str]) -> str:
        content = (match.group("display") or match.group("inline") or "").strip()
        return _speak_formula(content, rules)

    return _FORMULA.sub(spoken, text)


# --- Reading the rules off the catalog -------------------------------------------------


@dataclass(frozen=True)
class _Read:
    """One rule as it was read off one symbol."""

    symbol_id: str
    #: "name", "sign", "template", "script", "fixed script", "font" or "silent".
    kind: str
    #: What the rule is looked up by.
    key: Any
    value: Any = None


@dataclass(frozen=True)
class _Derived:
    """A symbol written as a token between or behind its operands."""

    symbol_id: str
    token: str
    #: "between" or "behind".
    where: str
    words: str


@dataclass(frozen=True)
class _Claim:
    """A symbol whose formula begins with a command."""

    symbol_id: str
    pattern: str
    #: The last token of its formula, where that is a command of its own.
    closer: str | None


@dataclass
class _Catalog:
    """What the symbols say, before their examples were asked."""

    read: list[_Read] = field(default_factory=list)
    derived: list[_Derived] = field(default_factory=list)
    #: `(command, its limits)` → the symbols whose formula begins that way.
    claims: dict[tuple[str, str], list[_Claim]] = field(default_factory=dict)
    examples: dict[str, list[Mapping[str, Any]]] = field(default_factory=dict)
    unarmed: dict[str, str] = field(default_factory=dict)

    def drop(self, refused: Mapping[str, str]) -> None:
        """Takes the rules of the refused symbols out — and with them every
        symbol that shares such a rule: a rule is armed for all or for none.
        """
        keys = {(rule.kind, rule.key) for rule in self.read if rule.symbol_id in refused}
        tokens = {found.token for found in self.derived if found.symbol_id in refused}
        shared = "a symbol of the same shape is not spoken as the catalog says"
        for rule in self.read:
            if (rule.kind, rule.key) in keys:
                self.unarmed[rule.symbol_id] = refused.get(rule.symbol_id, shared)
        for found in self.derived:
            if found.token in tokens:
                self.unarmed[found.symbol_id] = refused.get(found.symbol_id, shared)
        self.read = [rule for rule in self.read if (rule.kind, rule.key) not in keys]
        self.derived = [found for found in self.derived if found.token not in tokens]


def _examples(speech: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    stored = speech["tests"] if "tests" in speech else [speech["test"]]
    return [example for example in stored if isinstance(example, Mapping)]


def _fixed_script(
    latex: Sequence[str], texts: Sequence[str], roles: Sequence[str]
) -> tuple[tuple[str, tuple[str, ...]], str] | None:
    """`((sign, its fixed argument), the words behind the base)` for a symbol
    written as a base and a script and spoken as "{base} words" — else `None`.
    """
    position = next((index for index, token in enumerate(latex) if token in _SCRIPTS), None)
    if position is None or position > 1 or len(roles) != 1 or texts[0] or not texts[1]:
        return None
    argument = tuple(token for token in latex[position + 1 :] if token not in ("{", "}"))
    return ((latex[position], argument), texts[1]) if argument else None


def _derived_sign(
    record: Mapping[str, Any], nodes: Sequence[_Node], texts: Sequence[str], roles: Sequence[str]
) -> tuple[str, str, str] | None:
    """`(token, where it stands, its words)` for a symbol that is written as a
    token between two operands and spoken "{a} words {b}", or behind one and
    spoken "{a} words" — else `None`.
    """
    plain = all(node.kind == "token" for node in nodes)
    if len(roles) == 2 and not texts[0] and not texts[2] and texts[1]:
        written = _tokens(str(record.get("insert", "")).replace(_SLOT, _SLOT_MARK))
        if (
            len(written) == 3
            and written[0] == written[2] == _SLOT_MARK
            and _is_sign_like(written[1])
        ):
            return written[1], "between", texts[1]
        if (
            len(nodes) == 3
            and plain
            and _is_sign_like(nodes[1].text)
            and not _is_sign_like(nodes[0].text)
            and not _is_sign_like(nodes[2].text)
        ):
            return nodes[1].text, "between", texts[1]
    if (
        len(roles) == 1
        and not texts[0]
        and texts[1]
        and len(nodes) == 2
        and plain
        and _is_sign_like(nodes[1].text)
        and not _is_sign_like(nodes[0].text)
    ):
        return nodes[1].text, "behind", texts[1]
    return None


def _read_symbol(record: Mapping[str, Any], catalog: _Catalog) -> None:
    """One symbol's speech as a rule to be asked about — or the reason there is none."""
    identifier = str(record["id"])
    speech = (record.get("speech") or {}).get(SPOKEN_LANGUAGE)
    if not isinstance(speech, Mapping):
        catalog.examples[identifier] = []
        catalog.unarmed[identifier] = f"no speech in {SPOKEN_LANGUAGE!r}"
        return
    examples = catalog.examples[identifier] = _examples(speech)
    latex = _tokens(str(record["latex"]))
    mode = speech.get("mode")

    def rule(kind: str, key: Any, value: Any = None) -> None:
        catalog.read.append(_Read(identifier, kind, key, value))

    if mode == "name":
        rule("name", tuple(latex), str(speech["primary"]))
        return
    if mode == "silent":
        # The symbol is written with operands (`a\\,b`); silent is the command
        # between them. The frame of an environment is layout anyway.
        quiet = [token for token in latex if _is_command(token) and not _is_environment(token)]
        for token in quiet or [""]:
            rule("silent", token)
        return
    if mode not in ("pattern", "contextual"):
        catalog.unarmed[identifier] = f"unknown speech mode {mode!r}"
        return

    patterns = (
        [str(speech["primary"])]
        if mode == "pattern"
        else [str(reading["primary"]) for reading in speech["readings"]]
    )
    texts, roles = _segments(patterns[0])
    if mode == "pattern":
        shape = _template_shape(_written_with_slots(record))
        if shape is not None and len(shape[1]) == len(roles):
            template = _Template(identifier, shape[1], tuple(roles), patterns[0])
            if shape[0] in _SCRIPTS:
                rule("script", shape[0], template)
            else:
                rule("template", shape, template)
            return
    if len(latex) == 1:
        in_font = _ARGUMENT_TOKEN.fullmatch(latex[0])
        if (
            in_font is not None
            and mode == "pattern"
            and len(roles) == 1
            and all(_is_in_font(example, in_font.group(1)) for example in examples)
        ):
            rule("font", "\\" + in_font.group(1), patterns[0])
            return
        signs = [found for found in map(_words_of, patterns) if found is not None]
        if not signs:
            catalog.unarmed[identifier] = "its pattern is no sign in front of, between or behind"
            return
        rule(
            "sign",
            latex[0],
            _TokenWords(
                between=next((found.between for found in signs if found.between), None),
                before=next((found.before for found in signs if found.before), None),
                behind=next((found.behind for found in signs if found.behind), None),
            ),
        )
        return
    if mode == "pattern":
        fixed = _fixed_script(latex, texts, roles)
        if fixed is not None:
            rule("fixed script", *fixed)
            return
        nodes = _parse(latex)
        derived = _derived_sign(record, nodes, texts, roles)
        if derived is not None:
            catalog.derived.append(_Derived(identifier, *derived))
            return
        if nodes and nodes[0].kind == "token" and _is_command(nodes[0].text):
            limits, _ = _limits(nodes, 1)
            closes = (
                _is_command(latex[-1])
                and latex[-1] != latex[0]
                and _ARGUMENT_TOKEN.fullmatch(latex[-1]) is None
            )
            catalog.claims.setdefault((nodes[0].text, _signature(limits)), []).append(
                _Claim(identifier, patterns[0], latex[-1] if closes else None)
            )
            return
    catalog.unarmed[identifier] = "a structure this file has no rule for"


def _is_in_font(example: Mapping[str, Any], command: str) -> bool:
    """Whether an example is one argument in the font — and nothing else."""
    tokens = _tokens(str(example["latex"]))
    found = _ARGUMENT_TOKEN.fullmatch(tokens[0]) if len(tokens) == 1 else None
    return found is not None and found.group(1) == command


def _agreeing(read: Sequence[_Read], unarmed: dict[str, str]) -> list[_Read]:
    """Symbols of the same shape must be spoken alike, or the rule is nobody's."""
    said: dict[tuple[str, Any], set[Any]] = {}
    for rule in read:
        value = _shape(rule.value.pattern) if isinstance(rule.value, _Template) else rule.value
        said.setdefault((rule.kind, rule.key), set()).add(value)
    kept: list[_Read] = []
    for rule in read:
        if len(said[(rule.kind, rule.key)]) > 1:
            unarmed[rule.symbol_id] = "several symbols of this shape are spoken differently"
        else:
            kept.append(rule)
    return kept


def _rules(read: Sequence[_Read]) -> SpeechRules:
    """The rules as they stand — signs derived and heads not yet among them."""
    names: dict[tuple[str, ...], str] = {}
    words: dict[str, _TokenWords] = {}
    commands: dict[str, list[_Template]] = {}
    fonts: dict[str, str] = {}
    scripts: dict[str, _Template] = {}
    fixed_scripts: dict[tuple[str, tuple[str, ...]], str] = {}
    silent: set[str] = set()
    for rule in read:
        if rule.kind == "name":
            names[rule.key] = rule.value
        elif rule.kind == "sign":
            words[rule.key] = rule.value
        elif rule.kind == "template":
            commands.setdefault(rule.key[0], []).append(rule.value)
        elif rule.kind == "font":
            fonts[rule.key] = rule.value
        elif rule.kind == "script":
            scripts[rule.key] = rule.value
        elif rule.kind == "fixed script":
            fixed_scripts[rule.key] = rule.value
        elif rule.kind == "silent" and rule.key:
            silent.add(rule.key)
    return SpeechRules(
        names=names,
        words=words,
        commands={
            command: tuple(sorted(found, key=lambda template: -len(template.arguments)))
            for command, found in commands.items()
        },
        fonts=fonts,
        scripts=scripts,
        fixed_scripts=fixed_scripts,
        silent=frozenset(silent),
    )


def _stands(nodes: Sequence[_Node], token: str, where: str) -> bool:
    """Whether a token stands between operands, or behind one, anywhere in a formula."""
    for index, node in enumerate(nodes):
        if node.kind == "group" and _stands(node.children, token, where):
            return True
        stands_behind = node.kind == "token" and node.text == token and index > 0
        if stands_behind and (where == "behind" or index + 1 < len(nodes)):
            return True
    return False


def _settle_derived(
    catalog: _Catalog, rules: SpeechRules
) -> tuple[dict[str, _TokenWords], list[str], dict[str, str]]:
    """Rule 2, second half: `(the derived signs, the symbols they come from,
    why the others are not used)`.
    """
    words: dict[str, _TokenWords] = {}
    armed: list[str] = []
    reasons: dict[str, str] = {}
    by_token: dict[str, list[_Derived]] = {}
    for found in catalog.derived:
        by_token.setdefault(found.token, []).append(found)
    for token, claims in by_token.items():
        reason = None
        where, said = claims[0].where, claims[0].words
        if rules.has_rule(token):
            reason = "an idiom of a sign that is a symbol of its own"
        elif len({(claim.where, claim.words) for claim in claims}) > 1:
            reason = "several symbols of this shape are spoken differently"
        else:
            against = next(
                (
                    identifier
                    for identifier, examples in catalog.examples.items()
                    for example in examples
                    if _stands(_parse(_tokens(str(example["latex"]))), token, where)
                    and not _has_words(str(example["spoken"]), said)
                ),
                None,
            )
            if against is not None:
                reason = f"{against} speaks the same sign differently"
        for claim in claims:
            if reason is None:
                armed.append(claim.symbol_id)
            else:
                reasons[claim.symbol_id] = reason
        if reason is None:
            words[token] = _TokenWords(**{where: said})
    return words, armed, reasons


def _begins(example: Mapping[str, Any], head: tuple[str, str], rules: SpeechRules) -> bool:
    """Whether an example begins with a command and exactly these limits."""
    nodes = _nodes(str(example["latex"]), rules)
    return (
        bool(nodes)
        and nodes[0].kind == "token"
        and nodes[0].text == head[0]
        and _signature(_limits(nodes, 1)[0]) == head[1]
    )


def _said_limits(example: Mapping[str, Any], rules: SpeechRules) -> dict[str, str]:
    """The limits of an example that begins with a command, as this file speaks them."""
    limits, _ = _limits(_nodes(str(example["latex"]), rules), 1)
    return {sign: " ".join(_speak(argument, rules)) for sign, argument in limits.items()}


def _frame_words(
    claim: _Claim, example: Mapping[str, Any], signature: str, rules: SpeechRules
) -> tuple[str, ...] | None:
    """The words of a head, read off a pattern with the values of its example:
    in front of the limits, between them, behind them — or `None` where the
    pattern does not follow the formula from the command on.
    """
    texts, roles = _segments(claim.pattern)
    if not texts[0] or not roles:
        return None
    values = example.get("values")
    said = _said_limits(example, rules)
    words = [texts[0]]
    taken = 0
    for sign in signature:
        # The limit is the next role, or the next few with the words between them.
        for count in range(1, len(roles) - taken + 1):
            parts: list[str] = []
            for index in range(taken, taken + count):
                parts.extend([texts[index]] if index > taken else [])
                parts.append(str(values.get(roles[index])) if isinstance(values, Mapping) else "")
            if _comparable(" ".join(parts)) == _comparable(said[sign]):
                words.append(texts[taken + count])
                taken += count
                break
        else:
            return None
    return tuple(words)


def _filled(words: Sequence[str], example: Mapping[str, Any], rules: SpeechRules) -> str:
    """The words of a head with the limits of an example between them."""
    said = _said_limits(example, rules)
    parts = [words[0]]
    for sign, following in zip(_signature(said), words[1:], strict=True):
        parts.extend([said[sign], following])
    return " ".join(part for part in parts if part)


def _settle_frames(
    catalog: _Catalog, rules: SpeechRules
) -> tuple[dict[tuple[str, str], _Frame], list[str], dict[str, str]]:
    """Rule 4: `(the heads, the symbols they come from, why the others are not used)`."""
    frames: dict[tuple[str, str], _Frame] = {}
    armed: list[str] = []
    reasons: dict[str, str] = {}
    for head, claims in catalog.claims.items():
        if rules.has_rule(head[0]):
            for claim in claims:
                reasons[claim.symbol_id] = "an idiom of a command that has a rule of its own"
            continue
        heard: list[tuple[_Claim, Mapping[str, Any], tuple[str, ...] | None]] = []
        for claim in claims:
            own = catalog.examples[claim.symbol_id]
            example = next((found for found in own if _begins(found, head, rules)), None)
            if example is None:
                reasons[claim.symbol_id] = "its own example does not begin with its command"
            else:
                heard.append((claim, example, _frame_words(claim, example, head[1], rules)))
        said = {words for _, _, words in heard if words is not None}
        reason = None
        if not said:
            reason = "its pattern does not follow its formula from the command on"
        elif len(said) > 1:
            reason = "several symbols begin with this command differently"
        else:
            words = next(iter(said))
            against = next(
                (
                    claim.symbol_id
                    for claim, example, _ in heard
                    if not _begins_with(str(example["spoken"]), _filled(words, example, rules))
                ),
                None,
            )
            if against is not None:
                reason = f"{against} begins with the same command and is spoken differently"
        if reason is not None:
            for claim, _, _ in heard:
                reasons[claim.symbol_id] = reason
            continue
        closers = {claim.closer for claim, _, found in heard if found is not None}
        frames[head] = _Frame(words, next(iter(closers)) if len(closers) == 1 else None)
        for claim, _, found in heard:
            if found is not None:
                armed.append(claim.symbol_id)
            else:
                reasons[claim.symbol_id] = "a formula of its own; its command is another symbol's"
    return frames, armed, reasons


def _spoken_as_the_catalog_says(example: Mapping[str, Any], rules: SpeechRules) -> bool:
    return _comparable(_speak_formula(str(example["latex"]), rules)) == _comparable(
        str(example["spoken"])
    )


def _shape_of(nodes: Sequence[_Node], rules: SpeechRules) -> tuple[str, Any] | None:
    """The rule a formula has the shape of: a template's command on plain
    operands, or a base with a fixed script — `(kind, key)`, else `None`.
    """
    if nodes and nodes[0].kind == "token":
        for template in rules.commands.get(nodes[0].text, ()):
            if (
                len(nodes) == 1 + len(template.arguments)
                and all(kind == "{" for kind in template.arguments)
                and all(len(node.children) <= 1 for node in nodes[1:])
            ):
                return "template", (nodes[0].text, template.arguments)
    if len(nodes) == 3 and nodes[1].kind == "token" and nodes[1].text in _SCRIPTS:
        argument = nodes[2].children if nodes[2].kind == "group" else (nodes[2],)
        key = (nodes[1].text, _flat(argument))
        if key in rules.fixed_scripts:
            return "fixed script", key
    return None


def _refused(catalog: _Catalog, rules: SpeechRules, derived: Sequence[str]) -> dict[str, str]:
    """The symbols whose rule an example of the catalog speaks against."""

    def as_the_catalog_says(identifier: str) -> bool:
        return any(
            _spoken_as_the_catalog_says(example, rules) for example in catalog.examples[identifier]
        )

    refused: dict[str, str] = {}
    own = "its own example is not spoken as the catalog says"
    for rule in catalog.read:
        if rule.kind == "silent" or as_the_catalog_says(rule.symbol_id):
            continue
        if rule.kind == "sign" and all(
            len(_tokens(str(example["latex"]))) > _SIGN_AND_TWO_OPERANDS
            for example in catalog.examples[rule.symbol_id]
        ):
            continue  # the example is about more than the sign
        refused[rule.symbol_id] = own
    for identifier in derived:
        if not as_the_catalog_says(identifier):
            refused[identifier] = own
    for identifier, examples in catalog.examples.items():
        for example in examples:
            shape = _shape_of(_parse(_tokens(str(example["latex"]))), rules)
            if shape is None or _spoken_as_the_catalog_says(example, rules):
                continue
            for rule in catalog.read:
                if (rule.kind, rule.key) == shape and rule.symbol_id != identifier:
                    refused.setdefault(
                        rule.symbol_id, f"{identifier} has the same shape and is spoken differently"
                    )
    return refused


def speech_rules(records: Iterable[Mapping[str, Any]]) -> SpeechRules:
    """The rules of a catalog — its symbol records in the shape of the delivery.

    Every symbol's speech is read into a rule, and then the examples of the
    catalog are asked whether one of them speaks against it (module head) —
    until nothing moves, because a rule that goes changes how another example
    is spoken. What is not used is named in `unarmed`, with the reason.
    """
    catalog = _Catalog()
    for record in records:
        _read_symbol(record, catalog)
    catalog.read = _agreeing(catalog.read, catalog.unarmed)
    while True:
        own = _rules(catalog.read)
        signs, from_signs, sign_reasons = _settle_derived(catalog, own)
        with_signs = replace(own, words={**own.words, **signs})
        frames, from_frames, frame_reasons = _settle_frames(catalog, with_signs)
        rules = replace(with_signs, frames=frames)
        refused = _refused(catalog, rules, from_signs)
        if not refused:
            break
        catalog.drop(refused)

    armed: dict[str, list[str]] = {"derived sign": from_signs, "head": from_frames}
    for rule in catalog.read:
        if rule.symbol_id not in armed.setdefault(rule.kind, []):
            armed[rule.kind].append(rule.symbol_id)
    return replace(
        rules,
        armed={kind: tuple(found) for kind, found in sorted(armed.items()) if found},
        unarmed={**catalog.unarmed, **sign_reasons, **frame_reasons},
    )


__all__ = ["SPOKEN_LANGUAGE", "SpeechRules", "prepare_spoken_text", "speech_rules"]
