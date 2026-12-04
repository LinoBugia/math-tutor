"""**The second limit of the voice mode** — `voiceReplyWaitSeconds` (order 56b §1).

> `GET /api/tutor/token` (beide Formen: `TutorToken` und `TutorSignedUrl`) bekommt
> das Feld […]. Wert: `solution_wait_seconds + long_poll_zuschlag_seconds`. Das
> ist die längste Zeit, die der Agent berechtigt auf ein Werkzeug wartet;
> dieselbe Summe nennt die Konsole schon als Mindestwert für den
> Werkzeug-Timeout. **Keine neue `config`-Zeile**, keine Konstante.
>
> — order 56b §1, quoted, not translated

The console no longer names that sum: its ElevenLabs sheet lost the tool timeout
when `get-solution` stopped waiting (modules B and C were removed, and the host
answers the read at once). The field kept its two rows and its value; what the
rows mean now is how long the client waits for the tutor's reply in the voice
mode.

The order names the field `voiceAnswerWaitSeconds`. It is `voiceReplyWaitSeconds`
on the wire: the stem of the order's name is one of the names that sound like a
solution (`LOESUNGSNAMEN`, `tests/oracle/test_invariante_s_routen.py`), and
Lino's decision of 2026-10-05 was to rename the field and leave the guard alone.

**No test here calls ElevenLabs.** Every app is built with `FakeVoice`
(`tests/tutor_support.py`).

## What is held

1. **Both answers carry it** — the same whole number of seconds for a voice and
   a text session, and no other member came with it.
2. **It follows the rows.** For every ladder of `REPLY_WAIT_LADDERS` the field
   is the number written down there. A row changed while the host runs is in
   the next answer, and over random rows the field is their sum, rounded up.
3. **It is not a constant.** The ladders differ in the number, and so do the
   random rows of the property; a derivation that answered one number for all of
   them would be red in every one of these tests but the first ladder's.
4. **A row that cannot be read gives no number** — and nobody is asked for a
   token: the same loudness as for every row of this route.
5. **It has no row of its own**, and it is a number and nothing else.
"""

from __future__ import annotations

import math
import pathlib
import random
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from app.admin import setting
from app.contracts.common import TutorSignedUrl, TutorToken
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import create_app
from app.oracle import tutor_voice
from app.oracle.composition import install_oracle_module
from app.oracle.router_client import TUTOR_MODE_PARAM, TUTOR_TOKEN_PATH
from app.oracle.tutor_voice import (
    REPLY_WAIT_MAX_SECONDS,
    REPLY_WAIT_MIN_SECONDS,
    REPLY_WAIT_ROWS,
    reply_wait_sum,
)
from app.storage.datenbank import verbinde
from app.storage.konfiguration import CLIENT_FLOW_ROWS, ZEILEN, Konfiguration, KonfigurationsError
from tests.admin_support import admin_settings
from tests.conftest import konfiguriere, run_lifespan
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import make_module
from tests.tutor_support import (
    FAKE_TOKEN,
    TEST_AGENT_ID,
    FakeVoice,
    configure_tutor,
    fake_signed_url,
)

#: The member, as it stands on the wire in both answers.
FIELD = "voiceReplyWaitSeconds"

#: The two ways the route is asked — the two values of `?mode=`.
REPLY_WAIT_MODES = ("voice", "text")

#: **Whole ladders, as an operator could set them, and the whole seconds both
#: answers must then name** — written down, not computed.
#:
#: Each sets the two rows of the field and the three rows of module A's chain,
#: which the start checks: a host starts with every one of them. The second and
#: the third were the two recommendations of the operating manual for the time
#: ladder; the fourth is half a second on top (135.5, rounded **up**).
REPLY_WAIT_LADDERS: dict[str, tuple[dict[str, str], int]] = {
    "the defaults": (
        {
            "oracle.timeout_seconds": "75",
            "max_provider_attempts": "2",
            "request_timeout_seconds": "180",
            "solution_wait_seconds": "240",
            "long_poll_zuschlag_seconds": "15",
        },
        255,
    ),
    "the manual's ladder for Gate L": (
        {
            "oracle.timeout_seconds": "45",
            "max_provider_attempts": "2",
            "request_timeout_seconds": "100",
            "solution_wait_seconds": "120",
            "long_poll_zuschlag_seconds": "15",
        },
        135,
    ),
    "the manual's ladder for a tunnel of 100 s": (
        {
            "oracle.timeout_seconds": "18",
            "max_provider_attempts": "2",
            "request_timeout_seconds": "40",
            "solution_wait_seconds": "50",
            "long_poll_zuschlag_seconds": "15",
        },
        65,
    ),
    "half a second on top is a whole second more": (
        {
            "oracle.timeout_seconds": "45",
            "max_provider_attempts": "2",
            "request_timeout_seconds": "100",
            "solution_wait_seconds": "120",
            "long_poll_zuschlag_seconds": "15.5",
        },
        136,
    ),
    "two fractions that add up to a whole number": (
        {
            "oracle.timeout_seconds": "75",
            "max_provider_attempts": "2",
            "request_timeout_seconds": "180",
            "solution_wait_seconds": "200.25",
            "long_poll_zuschlag_seconds": "10.75",
        },
        211,
    ),
    "a thousandth over a whole number": (
        {
            "oracle.timeout_seconds": "75",
            "max_provider_attempts": "2",
            "request_timeout_seconds": "180",
            "solution_wait_seconds": "239",
            "long_poll_zuschlag_seconds": "0.001",
        },
        240,
    ),
    "just under the tool window": (
        {
            "oracle.timeout_seconds": "75",
            "max_provider_attempts": "2",
            "request_timeout_seconds": "180",
            "solution_wait_seconds": "280",
            "long_poll_zuschlag_seconds": "19.5",
        },
        300,
    ),
}

#: What the models refuse as the field, by what it is. `None` stands for a
#: member that is missing altogether.
REPLY_WAIT_REFUSED: dict[str, Any] = {
    "missing": None,
    "zero": 0,
    "negative": -5,
    "a fraction": 135.5,
    "a word": "soon",
    "a key by mistake": "tstELEVEN54Kq8Wm3Zp6Vr1Yc9Hd2Lf5Ns7Tb4Gj0Xa",
}

#: How many random rows the property draws, and how many different numbers it
#: must have seen for "it follows the rows" to mean more than one number.
RANDOM_ROWS = 60
RANDOM_ROWS_DISTINCT_AT_LEAST = 30

#: Rows the reader refuses — a value outside the range of the row, and a row
#: that is gone. Both rows of the sum, each once.
UNREADABLE_ROWS: dict[str, tuple[str, str | None]] = {
    "the first row is far outside its range": ("solution_wait_seconds", "100000"),
    "the allowance is no number": ("long_poll_zuschlag_seconds", "soon"),
    "the first row is gone": ("solution_wait_seconds", None),
    "the allowance is gone": ("long_poll_zuschlag_seconds", None),
}


#: The order of the sum at its two edges: one second outside, a thousandth
#: outside — a sum rounded up before the check would take 29.999 s —, the edge
#: itself. Each case: the two rows and whether the host takes them.
REPLY_WAIT_SUM_EDGES: dict[str, tuple[dict[str, str], bool]] = {
    "29 s, below": ({"solution_wait_seconds": "14", "long_poll_zuschlag_seconds": "15"}, False),
    "29.999 s, just below": (
        {"solution_wait_seconds": "14.999", "long_poll_zuschlag_seconds": "15"},
        False,
    ),
    "30 s, the lower edge": (
        {"solution_wait_seconds": "15", "long_poll_zuschlag_seconds": "15"},
        True,
    ),
    "300 s, the upper edge": (
        {"solution_wait_seconds": "240", "long_poll_zuschlag_seconds": "60"},
        True,
    ),
    "300.001 s, just above": (
        {"solution_wait_seconds": "240.001", "long_poll_zuschlag_seconds": "60"},
        False,
    ),
    "301 s, above": ({"solution_wait_seconds": "241", "long_poll_zuschlag_seconds": "60"}, False),
}


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(REPLY_WAIT_SUM_EDGES) == 6
    assert len(REPLY_WAIT_MODES) == 2
    assert len(REPLY_WAIT_LADDERS) == 7
    assert len(REPLY_WAIT_REFUSED) == 6
    assert len(UNREADABLE_ROWS) == 4
    assert len(REPLY_WAIT_ROWS) == 2
    # Every ladder sets both rows of the field, and only rows the host knows.
    for rows, _ in REPLY_WAIT_LADDERS.values():
        assert set(REPLY_WAIT_ROWS) <= set(rows) <= set(ZEILEN)
        assert len(rows) == 5
    # Not a constant in disguise: the ladders differ in the number they expect.
    assert len({seconds for _, seconds in REPLY_WAIT_LADDERS.values()}) == 7


def set_rows(path: pathlib.Path, rows: dict[str, str]) -> None:
    """Writes rows the way an operator's command line does — unchecked, by key."""
    konfiguriere(path, **{key.replace(".", "__"): value for key, value in rows.items()})


async def built(
    path: pathlib.Path,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    voice: FakeVoice,
) -> AsyncIterator[tuple[Any, httpx.AsyncClient]]:
    """The host with all three doors, the tutor's rows set and the fake behind the port.

    `raise_app_exceptions=False` is the operation's view: a server answers an
    unexpected exception with the `500` envelope, it does not hand the
    exception to the caller (`tests/integration/test_error_paths.py`).
    """
    configure_tutor(path)
    settings = admin_settings(path)
    app = create_app(settings, clock=clock, id_factory=id_factory, tutor_voice=voice)
    install_oracle_module(
        app, make_module(settings, RoutedProvider(), id_factory, app.state.datenbank)
    )
    async with run_lifespan(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://host.test",
    ) as client:
        yield app, client


async def both_answers(client: httpx.AsyncClient) -> dict[str, dict[str, Any]]:
    """The route asked for a voice and for a text session — both bodies, by mode."""
    answers: dict[str, dict[str, Any]] = {}
    for mode in REPLY_WAIT_MODES:
        answer = await client.get(TUTOR_TOKEN_PATH, params={TUTOR_MODE_PARAM: mode})
        assert answer.status_code == 200, (mode, answer.status_code, answer.text[:300])
        answers[mode] = answer.json()
    return answers


def whole_seconds(value: Any) -> int:
    """The value, if it is a JSON integer — a `bool` and a `float` are not."""
    assert type(value) is int, f"{value!r} is {type(value).__name__}, not a whole number"
    return value


# --- 1. Both answers carry it ---------------------------------------------------------------


class TestBothAnswersCarryIt:
    async def test_the_same_whole_number_for_voice_and_text_and_nothing_else_came_with_it(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        voice = FakeVoice()
        async for _, client in built(eingerichteter_pfad, clock, id_factory, voice):
            answers = await both_answers(client)

        assert answers == {
            "voice": {"token": FAKE_TOKEN, "voiceIdleSeconds": 10, FIELD: 255},
            "text": {
                "signedUrl": fake_signed_url(TEST_AGENT_ID),
                "voiceIdleSeconds": 10,
                FIELD: 255,
            },
        }
        assert [whole_seconds(answers[mode][FIELD]) for mode in REPLY_WAIT_MODES] == [255, 255]
        # Each answer was bought once, and for the transport it belongs to.
        assert (voice.token_calls, voice.signed_url_calls) == ([TEST_AGENT_ID], [TEST_AGENT_ID])

    @pytest.mark.parametrize("case", sorted(REPLY_WAIT_REFUSED))
    def test_the_models_take_a_whole_number_of_seconds_from_one_on_and_nothing_else(
        self, case: str
    ) -> None:
        """What a host could put there by mistake never reaches a browser as this
        field — and each refusal has exactly one finding, the field's own.
        """
        value = REPLY_WAIT_REFUSED[case]
        member = {} if value is None else {FIELD: value}
        address = "wss://api.elevenlabs.io/v1/convai/conversation?agent_id=a"
        complete: dict[type[TutorToken] | type[TutorSignedUrl], dict[str, Any]] = {
            TutorToken: {"token": "t", "voiceIdleSeconds": 10},
            TutorSignedUrl: {"signedUrl": address, "voiceIdleSeconds": 10},
        }

        for model, rest in complete.items():
            # The positive control: with a whole number the same answer is taken.
            assert model.model_validate({**rest, FIELD: 1}).voice_reply_wait_seconds == 1
            with pytest.raises(ValidationError) as refused:
                model.model_validate({**rest, **member})
            assert [finding["loc"] for finding in refused.value.errors()] == [(FIELD,)]


# --- 2. It follows the rows -------------------------------------------------------------------


class TestItFollowsTheRows:
    @pytest.mark.parametrize("case", sorted(REPLY_WAIT_LADDERS))
    async def test_a_host_started_with_a_ladder_names_its_number(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        case: str,
    ) -> None:
        """At start the field is the written-down seconds: the two rows, added
        and rounded up.
        """
        rows, seconds = REPLY_WAIT_LADDERS[case]
        set_rows(eingerichteter_pfad, rows)

        async for _, client in built(eingerichteter_pfad, clock, id_factory, FakeVoice()):
            answers = await both_answers(client)

        assert [whole_seconds(answers[mode][FIELD]) for mode in REPLY_WAIT_MODES] == [
            seconds,
            seconds,
        ]
        total = sum(float(rows[row]) for row in REPLY_WAIT_ROWS)
        assert math.ceil(total) == seconds

    async def test_a_row_changed_while_the_host_runs_is_in_the_next_answer(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """"Zeile ändern → Feld ändert sich" (order 56b §1, quoted) — without a
        restart, ladder after ladder, in one running host.

        At every step the field is the number of the rows **now**: the rows are
        read per request, not at the start.
        """
        seen: list[int] = []
        async for _, client in built(eingerichteter_pfad, clock, id_factory, FakeVoice()):
            started_with = [
                whole_seconds(answer[FIELD]) for answer in (await both_answers(client)).values()
            ]
            for case in sorted(REPLY_WAIT_LADDERS):
                rows, seconds = REPLY_WAIT_LADDERS[case]
                set_rows(eingerichteter_pfad, rows)

                answers = await both_answers(client)

                named = [whole_seconds(answers[mode][FIELD]) for mode in REPLY_WAIT_MODES]
                assert named == [seconds, seconds], case
                seen.append(named[0])

        assert started_with == [255, 255]
        assert len(seen) == 7 and len(set(seen)) == 7

    async def test_property_over_random_rows_the_field_is_the_rounded_sum(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """Rows with up to three decimals, drawn inside their ranges. For each:
        both answers name the sum of the two rows, rounded up.
        """
        draw = random.Random(562)  # noqa: S311 - reproducible rows, not a secret
        seen: set[int] = set()
        fractions = 0
        async for _, client in built(eingerichteter_pfad, clock, id_factory, FakeVoice()):
            for _ in range(RANDOM_ROWS):
                wait = round(draw.uniform(181, 279), draw.choice((0, 1, 3)))
                allowance = round(draw.uniform(0.001, 20), draw.choice((0, 1, 3))) or 0.001
                rows = {
                    "solution_wait_seconds": f"{wait:g}",
                    "long_poll_zuschlag_seconds": f"{allowance:g}",
                }
                set_rows(eingerichteter_pfad, rows)

                answers = await both_answers(client)

                where = f"rows {rows}"
                named = {whole_seconds(answers[mode][FIELD]) for mode in REPLY_WAIT_MODES}
                total = float(rows["solution_wait_seconds"]) + float(
                    rows["long_poll_zuschlag_seconds"]
                )
                assert named == {math.ceil(total)}, where
                (number,) = named
                assert total <= number < total + 1, where
                seen |= named
                fractions += total != int(total)

        # Floors: the rows really differed, and rounding really happened.
        assert len(seen) >= RANDOM_ROWS_DISTINCT_AT_LEAST, f"only {len(seen)} different numbers"
        assert fractions >= RANDOM_ROWS // 2, f"only {fractions} sums with a fraction"


# --- 3./4. A row that cannot be read gives no number -------------------------------------------


class TestARowThatCannotBeReadGivesNoNumber:
    @pytest.mark.parametrize("case", sorted(UNREADABLE_ROWS))
    async def test_no_number_is_made_up_and_nobody_is_asked_for_a_token(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        case: str,
    ) -> None:
        """Grundsatz K: a value that is not allowed ends loudly, never in a
        substitute.
        """
        key, value = UNREADABLE_ROWS[case]
        voice = FakeVoice()
        async for app, client in built(eingerichteter_pfad, clock, id_factory, voice):
            before = await both_answers(client)
            asked_before = (list(voice.token_calls), list(voice.signed_url_calls))
            if value is None:
                app.state.datenbank.ausfuehren("DELETE FROM config WHERE key = ?", (key,))
            else:
                app.state.datenbank.ausfuehren(
                    "UPDATE config SET value = ? WHERE key = ?", (value, key)
                )

            refused = [
                await client.get(TUTOR_TOKEN_PATH, params={TUTOR_MODE_PARAM: mode})
                for mode in REPLY_WAIT_MODES
            ]

        assert [whole_seconds(before[mode][FIELD]) for mode in REPLY_WAIT_MODES] == [255, 255]
        for answer in refused:
            assert answer.status_code == 500
            assert answer.json()["error"]["code"] == "internal_error"
            assert FIELD not in answer.text and FAKE_TOKEN not in answer.text
            assert "wss://" not in answer.text
        # The rows are read before the provider is asked: a refusal costs no call.
        assert (voice.token_calls, voice.signed_url_calls) == asked_before


# --- 5. No row of its own, a number and nothing else -------------------------------------------


class TestItHasNoRowOfItsOwn:
    def test_it_is_made_of_its_two_rows(self) -> None:
        """The same two rows as since the field came, in the same order."""
        assert REPLY_WAIT_ROWS == ("solution_wait_seconds", "long_poll_zuschlag_seconds")
        assert set(REPLY_WAIT_ROWS) <= set(ZEILEN)

    def test_no_row_was_added_for_it(self, eingerichteter_pfad: pathlib.Path) -> None:
        """"Keine neue `config`-Zeile" (order 56b §1, quoted): no known row is
        about a reply or an answer, and the table of a set-up database has none
        either. The rows of the client flow were the six of order 54 when this
        was written; since order 56c they are five — two rows of the read-aloud
        voice went and one came, none of them about a reply.
        """
        assert len(CLIENT_FLOW_ROWS) == 5
        words = ("reply", "answer", "antwort")
        assert len(ZEILEN) == 30, "the rows since migration step 13; over no rows nothing is found"
        assert [key for key in ZEILEN if any(word in key for word in words)] == []
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            stored = [str(row["key"]) for row in datenbank.abfragen("SELECT key FROM config")]
        assert len(stored) == 30, "the rows since migration step 13; over no rows nothing is found"
        assert sorted(stored) == sorted(ZEILEN)
        assert [key for key in stored if any(word in key for word in words)] == []


# --- 6. The sum has its order: 30 to 300 s, both included --------------------------------------


def edge_sum(rows: dict[str, str]) -> float:
    return sum(float(rows[row]) for row in REPLY_WAIT_ROWS)


class TestTheSumHasItsOrder:
    """Since modules B and C were removed no ladder holds the two rows; the sum
    has an order of its own, asked at the start, by `stand --strict`, by the
    console before it writes and by the access route at every request."""

    def test_the_bounds_are_these(self) -> None:
        assert (REPLY_WAIT_MIN_SECONDS, REPLY_WAIT_MAX_SECONDS) == (30.0, 300.0)
        assert [edge_sum(rows) for rows, _ in REPLY_WAIT_SUM_EDGES.values()] == pytest.approx(
            [29.0, 29.999, 30.0, 300.0, 300.001, 301.0]
        )

    @pytest.mark.parametrize("case", sorted(REPLY_WAIT_SUM_EDGES))
    def test_the_start_takes_the_edges_and_stops_outside(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        case: str,
    ) -> None:
        rows, taken = REPLY_WAIT_SUM_EDGES[case]
        configure_tutor(eingerichteter_pfad)
        set_rows(eingerichteter_pfad, rows)
        settings = admin_settings(eingerichteter_pfad)

        if taken:
            create_app(settings, clock=clock, id_factory=id_factory, tutor_voice=FakeVoice())
        else:
            with pytest.raises(KonfigurationsError, match=r"lies outside \[30, 300\] s"):
                create_app(settings, clock=clock, id_factory=id_factory, tutor_voice=FakeVoice())

    @pytest.mark.parametrize("case", sorted(REPLY_WAIT_SUM_EDGES))
    async def test_the_access_route_reads_the_order_at_every_request(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        case: str,
    ) -> None:
        """Changed while the host runs: inside, the field is the sum; outside,
        the same loud refusal as a row outside its range, and no provider call."""
        rows, taken = REPLY_WAIT_SUM_EDGES[case]
        voice = FakeVoice()
        async for _, client in built(eingerichteter_pfad, clock, id_factory, voice):
            asked_before = (list(voice.token_calls), list(voice.signed_url_calls))
            set_rows(eingerichteter_pfad, rows)
            answers = [
                await client.get(TUTOR_TOKEN_PATH, params={TUTOR_MODE_PARAM: mode})
                for mode in REPLY_WAIT_MODES
            ]

        for answer in answers:
            if taken:
                assert answer.status_code == 200, answer.text[:300]
                assert whole_seconds(answer.json()[FIELD]) == math.ceil(edge_sum(rows))
            else:
                assert answer.status_code == 500
                assert answer.json()["error"]["code"] == "internal_error"
                assert FIELD not in answer.text and FAKE_TOKEN not in answer.text
        if not taken:
            assert (voice.token_calls, voice.signed_url_calls) == asked_before

    @pytest.mark.parametrize("case", sorted(REPLY_WAIT_SUM_EDGES))
    def test_stand_strict_reports_a_sum_outside(
        self, eingerichteter_pfad: pathlib.Path, case: str
    ) -> None:
        from tools.datenbank import __main__ as werkzeug

        rows, taken = REPLY_WAIT_SUM_EDGES[case]
        set_rows(eingerichteter_pfad, rows)
        lines: list[str] = []

        code = werkzeug.main(
            ["--pfad", str(eingerichteter_pfad), "stand", "--strict"], schreiben=lines.append
        )

        named = [line for line in lines if "voiceReplyWaitSeconds" in line]
        if taken:
            assert code == werkzeug.EXIT_OK and named == [], lines
        else:
            assert code != werkzeug.EXIT_OK
            assert len(named) == 1 and f"= {edge_sum(rows):g} s" in named[0], lines

    @pytest.mark.parametrize("case", sorted(REPLY_WAIT_SUM_EDGES))
    def test_the_console_refuses_a_value_that_puts_the_sum_outside(
        self, eingerichteter_pfad: pathlib.Path, case: str
    ) -> None:
        """The allowance first, then the wait — each through the console's own
        check, the function that also decides its write."""
        rows, taken = REPLY_WAIT_SUM_EDGES[case]
        set_rows(eingerichteter_pfad, {"solution_wait_seconds": "100"})

        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            allowance = setting.check_configuration(
                datenbank, "long_poll_zuschlag_seconds", rows["long_poll_zuschlag_seconds"]
            )
            set_rows(eingerichteter_pfad, {
                "long_poll_zuschlag_seconds": rows["long_poll_zuschlag_seconds"]
            })
            wait = setting.check_configuration(
                datenbank, "solution_wait_seconds", rows["solution_wait_seconds"]
            )

        assert allowance["accepted"] is True
        assert wait["accepted"] is taken, wait
        if not taken:
            assert any("voiceReplyWaitSeconds" in reason for reason in wait["reasons"]), wait

    def test_counter_probe_with_the_order_switched_off_the_edges_outside_pass(
        self, konfigurierte_datenbank: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The refusals above come from the two bounds, not from the ranges of
        the rows: with the bounds set wide, 29, 29.999, 300.001 and 301 s are read as sums."""
        from app.storage.konfiguration import setze
        from tests.conftest import JETZT

        monkeypatch.setattr(tutor_voice, "REPLY_WAIT_MIN_SECONDS", 0.0)
        monkeypatch.setattr(tutor_voice, "REPLY_WAIT_MAX_SECONDS", 1000.0)
        sums = []
        for rows, _taken in REPLY_WAIT_SUM_EDGES.values():
            for key, value in rows.items():
                setze(konfigurierte_datenbank, key, value, jetzt=JETZT)
            sums.append(reply_wait_sum(Konfiguration(konfigurierte_datenbank)))

        assert sums == pytest.approx([29.0, 29.999, 30.0, 300.0, 300.001, 301.0])
