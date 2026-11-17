"""**Do two route languages share a path?** Exactly — not by sampling (order 37a, C-1).

## Why this file exists

`app/aussen.pruefe_realmgrenze()` promises that the gate and the router say the
same about every route of the built app: whatever `AussenTor` lets through is
answered by a protected agent route, or by none. Four times that promise did
not hold — trailing slash and convertor (31a), the exact duplicate (37), and
crossed parameters (REVIEW-37, C-1). Each time the start check compared route
templates *as their own concrete cases*: it found an overlap only when one
template, read as a string, lay in the language of the other.

Crossed parameters show why that cannot work. A client route
`/{bereich}/sub_{nummer}` and the agent route `/get-solution/{subexerciseId}`
each have a literal where the other has a parameter. Neither template lies in
the other's language — and `/get-solution/sub_x` lies in both.

A fifth sample would be a fifth filter. What this file computes instead is the
property: **the intersection of two languages, and a path in it if there is
one.**

## The two languages

* **The gate's.** `AussenTor` lets a path `p` through iff `normalform(p)`
  fully matches a gate pattern, `compile_path(normalform(template))`.
  `normalform` drops one trailing slash from a path longer than one character.
* **A route's.** Starlette routes `p` to a route iff
  `route.path_regex.match(p)` — the regex of the *raw* template, anchored with
  `^…$`. In Python `$` also matches right before a final newline, so a route
  takes every path of its language **and** the same path followed by `"\\n"`.

The second rule is not academic. A client route `GET /get-solution/` overlaps
no agent template as a string; from outside, `GET /get-solution/%0A` with the
secret passes the gate (`subexerciseId` is `"\\n"`) and is answered by the
client handler (found while building order 37a, reproduced at the ASGI level
and entered in `UEBERSCHNEIDUNGSFAELLE`).

Both end rules are modeled exactly: an automaton per template, and a breadth
first search over the product of both, carrying for each side whether the path
*without its last character* was accepted.

## The automaton searches — Starlette decides

Order 29a removed a second translation of route templates from `Pfadmuster`,
because a second translation can drift from Starlette's. This file is one
again, and it is kept harmless by what it is allowed to do: it only
**searches** for a witness. `Pfadmuster.shared_paths()` confirms every witness
with the gate's own patterns and with the route's own `compile_path` regex; a
witness either of them rejects stops the start (`OverlapSearchError`), it is
neither reported nor dropped.

What a drift could still cause is a **missed** overlap. Against that stand two
things. Convertors are modeled only when their regex is known character for
character — `CONVERTOR_SHAPES` is keyed by the regex string, not by the name —,
and an unknown one stops the start (`UncheckablePathShapeError`) instead of
being skipped. And `tests/integration/test_aussenweg.py` holds the automaton
against Starlette's regexes on generated sample paths, in all three readings:
the language, the gate's rule and the router's rule.

## Why a finite alphabet is exact

Every label is a union of single characters and ranges. Between two
neighbouring code points at which some label changes membership, all
characters behave alike under every label. The search therefore tries each
such code point, its neighbours, `"/"` and `"\\n"` — and finds a path whenever
one exists over the full character set.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

from starlette.convertors import CONVERTOR_TYPES
from starlette.routing import PARAM_REGEX


class UncheckablePathShapeError(RuntimeError):
    """A route template uses a convertor whose language this file does not model.

    A start abort and not a skip: a check that left the route out would be
    green over exactly the route it cannot judge.
    """


class OverlapSearchError(RuntimeError):
    """The search found a witness that the deciding patterns reject.

    Then the automaton and Starlette disagree about a language. That is a
    defect of this file, and the start stops rather than trusting either side.
    """


@dataclass(frozen=True)
class CharClass:
    """A set of characters: explicit members and inclusive ranges, optionally negated."""

    members: frozenset[str] = frozenset()
    ranges: tuple[tuple[str, str], ...] = ()
    negated: bool = False

    def __contains__(self, char: object) -> bool:
        if not isinstance(char, str):
            return False
        inside = char in self.members or any(low <= char <= high for low, high in self.ranges)
        return inside != self.negated

    def edges(self) -> set[int]:
        """The code points at which membership can change."""
        points = {ord(char) for char in self.members}
        for low, high in self.ranges:
            points.update((ord(low), ord(high)))
        return points


def single(char: str) -> CharClass:
    return CharClass(members=frozenset({char}))


#: `[^/]` — matches a newline, as Python's negated classes do.
NOT_SLASH = CharClass(members=frozenset({"/"}), negated=True)
#: `.` without `DOTALL` — `compile_path` passes no flags.
ANY_BUT_NEWLINE = CharClass(members=frozenset({"\n"}), negated=True)
#: `[0-9]` — ASCII digits only; `\d` would be all Unicode digits.
DIGIT = CharClass(ranges=(("0", "9"),))
#: `[0-9a-fA-F]`.
HEX = CharClass(ranges=(("0", "9"), ("a", "f"), ("A", "F")))


class Automaton:
    """A nondeterministic automaton with empty moves. Built once, then only read.

    Each fragment method takes the current end state and returns the new one.
    Fragments add moves only out of that end state and between fresh states,
    so a loop never sits on a state that an earlier fragment reaches.
    """

    def __init__(self) -> None:
        self.moves: list[list[tuple[CharClass | None, int]]] = [[]]
        self.start = 0

    def state(self) -> int:
        self.moves.append([])
        return len(self.moves) - 1

    def move(self, source: int, label: CharClass | None, target: int) -> None:
        self.moves[source].append((label, target))

    def char(self, end: int, label: CharClass) -> int:
        after = self.state()
        self.move(end, label, after)
        return after

    def plus(self, end: int, label: CharClass) -> int:
        after = self.char(end, label)
        self.move(after, label, after)
        return after

    def star(self, end: int, label: CharClass) -> int:
        after = self.state()
        self.move(end, None, after)
        self.move(after, label, after)
        return after

    def repeat(self, end: int, label: CharClass, times: int) -> int:
        for _ in range(times):
            end = self.char(end, label)
        return end

    def optional(self, end: int, fragment: Callable[[int], int]) -> int:
        after = fragment(end)
        self.move(end, None, after)
        return after

    def labels(self) -> list[CharClass]:
        return [label for moves in self.moves for label, _ in moves if label is not None]


def _float(automaton: Automaton, end: int) -> int:
    end = automaton.plus(end, DIGIT)
    return automaton.optional(
        end, lambda at: automaton.plus(automaton.char(at, single(".")), DIGIT)
    )


def _uuid(automaton: Automaton, end: int) -> int:
    end = automaton.repeat(end, HEX, 8)
    for times in (4, 4, 4, 12):
        end = automaton.optional(end, lambda at: automaton.char(at, single("-")))
        end = automaton.repeat(end, HEX, times)
    return end


#: Starlette's convertor regexes, as automaton fragments — keyed by the **regex**.
#:
#: Not by the convertor's name: if Starlette changed what `int` matches, the
#: lookup would fail and the start would stop, instead of this file checking a
#: language that no longer exists. `tests/integration/test_aussenweg.py` holds
#: this table against `starlette.convertors.CONVERTOR_TYPES`.
CONVERTOR_SHAPES: dict[str, Callable[[Automaton, int], int]] = {
    "[^/]+": lambda automaton, end: automaton.plus(end, NOT_SLASH),
    ".*": lambda automaton, end: automaton.star(end, ANY_BUT_NEWLINE),
    "[0-9]+": lambda automaton, end: automaton.plus(end, DIGIT),
    "[0-9]+(\\.[0-9]+)?": _float,
    (
        "[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}"
    ): _uuid,
}


@lru_cache(maxsize=1024)
def template_automaton(template: str) -> tuple[Automaton, int]:
    """The automaton of a route template and its accepting state.

    The template is split with Starlette's own `PARAM_REGEX`, in the order
    `compile_path` walks it: literal text, then a parameter, and so on.
    """
    automaton = Automaton()
    end = automaton.start
    index = 0
    for match in PARAM_REGEX.finditer(template):
        for char in template[index : match.start()]:
            end = automaton.char(end, single(char))
        convertor_type = (match.group(2) or ":str").lstrip(":")
        convertor = CONVERTOR_TYPES.get(convertor_type)
        shape = None if convertor is None else CONVERTOR_SHAPES.get(convertor.regex)
        if shape is None:
            raise UncheckablePathShapeError(
                f"The route template {template!r} uses the convertor {convertor_type!r}"
                f"{'' if convertor is None else f' with the regex {convertor.regex!r}'}, "
                f"whose language app/core/path_overlap.py does not model. The start "
                f"check cannot say whether this route overlaps the agent realm; add "
                f"its shape to CONVERTOR_SHAPES, with a sample test, instead of "
                f"skipping it."
            )
        end = shape(automaton, end)
        index = match.end()
    for char in template[index:]:
        end = automaton.char(end, single(char))
    return automaton, end


def _closure(automaton: Automaton, states: frozenset[int]) -> frozenset[int]:
    reached = set(states)
    open_states = list(states)
    while open_states:
        current = open_states.pop()
        for label, target in automaton.moves[current]:
            if label is None and target not in reached:
                reached.add(target)
                open_states.append(target)
    return frozenset(reached)


def _step(automaton: Automaton, states: frozenset[int], char: str) -> frozenset[int]:
    return _closure(
        automaton,
        frozenset(
            target
            for current in states
            for label, target in automaton.moves[current]
            if label is not None and char in label
        ),
    )


@dataclass(frozen=True)
class _Reading:
    """Where one side stands after a path.

    Its states, and whether the path without its last character was accepted —
    the one fact both end rules need.
    """

    states: frozenset[int]
    before_last: bool

    def advance(self, automaton: Automaton, end: int, char: str) -> _Reading:
        return _Reading(_step(automaton, self.states, char), end in self.states)

    def dead(self) -> bool:
        return not self.states and not self.before_last


def _gate_takes(reading: _Reading, end: int, last: str, length: int) -> bool:
    """`normalform(p)` in the language: a trailing slash on a longer path is dropped first."""
    if last == "/" and length >= 2:
        return reading.before_last
    return end in reading.states


def _route_takes(reading: _Reading, end: int, last: str) -> bool:
    """`regex.match(p)` with `^…$`: the path, or the path minus a final newline."""
    return end in reading.states or (last == "\n" and reading.before_last)


def _read(template: str, path: str) -> tuple[_Reading, int]:
    automaton, end = template_automaton(template)
    reading = _Reading(_closure(automaton, frozenset({automaton.start})), False)
    for char in path:
        reading = reading.advance(automaton, end, char)
    return reading, end


def in_language(template: str, path: str) -> bool:
    """Is `path` in the language of `template` — what `regex.fullmatch` would say."""
    reading, end = _read(template, path)
    return end in reading.states


def gate_takes(normal_template: str, path: str) -> bool:
    """Would a gate built from this (already normalized) template let `path` through?"""
    reading, end = _read(normal_template, path)
    return _gate_takes(reading, end, path[-1:], len(path))


def route_takes(template: str, path: str) -> bool:
    """Would Starlette route `path` to a route with this raw template?"""
    reading, end = _read(template, path)
    return _route_takes(reading, end, path[-1:])


def _alphabet(*automata: Automaton) -> list[str]:
    """One character for every class of characters the labels can tell apart."""
    points = {0, ord("/"), ord("\n")}
    for automaton in automata:
        for label in automaton.labels():
            points |= label.edges()
    chars = {
        chr(point + shift)
        for point in points
        for shift in (-1, 0, 1)
        if 0 <= point + shift <= 0x10FFFF
    }
    # Letters and digits first, so that a witness reads like a path.
    return sorted(chars, key=lambda char: (not char.isalnum(), char))


_State = tuple[_Reading, _Reading, str, int]


@lru_cache(maxsize=4096)
def shared_path(normal_gate_template: str, route_template: str) -> str | None:
    """The shortest path the gate lets through **and** Starlette routes to `route_template`.

    `normal_gate_template` must already be in normal form — `Pfadmuster` passes
    the one it compiled. `None` means: no such path exists, over the full
    character set.
    """
    gate, gate_end = template_automaton(normal_gate_template)
    route, route_end = template_automaton(route_template)
    alphabet = _alphabet(gate, route)

    start: _State = (
        _Reading(_closure(gate, frozenset({gate.start})), False),
        _Reading(_closure(route, frozenset({route.start})), False),
        "",
        0,
    )
    came_from: dict[_State, tuple[_State, str] | None] = {start: None}
    queue: deque[_State] = deque([start])
    while queue:
        state = queue.popleft()
        gate_reading, route_reading, last, length = state
        if _gate_takes(gate_reading, gate_end, last, length) and _route_takes(
            route_reading, route_end, last
        ):
            witness: list[str] = []
            step = came_from[state]
            while step is not None:
                state, char = step
                witness.append(char)
                step = came_from[state]
            return "".join(reversed(witness))
        for char in alphabet:
            following: _State = (
                gate_reading.advance(gate, gate_end, char),
                route_reading.advance(route, route_end, char),
                # Only the two end rules look at the last character, and they
                # only ask whether it is a slash or a newline.
                char if char in ("/", "\n") else "",
                min(length + 1, 2),
            )
            if following[0].dead() or following[1].dead() or following in came_from:
                continue
            came_from[following] = (state, char)
            queue.append(following)
    return None


__all__ = [
    "CONVERTOR_SHAPES",
    "CharClass",
    "OverlapSearchError",
    "UncheckablePathShapeError",
    "gate_takes",
    "in_language",
    "route_takes",
    "shared_path",
    "template_automaton",
]
