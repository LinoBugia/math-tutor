"""**The second limit of the voice mode** — `voiceReplyWaitSeconds` (order 56b §1).

> `GET /api/tutor/token` (beide Formen: `TutorToken` und `TutorSignedUrl`) bekommt
> das Feld […]. Wert: `solution_wait_seconds + long_poll_zuschlag_seconds`. Das
> ist die längste Zeit, die der Agent berechtigt auf ein Werkzeug wartet;
> dieselbe Summe nennt die Konsole schon als Mindestwert für den
> Werkzeug-Timeout. **Keine neue `config`-Zeile**, keine Konstante.
>
> — order 56b §1, quoted, not translated

The order names the field `voiceAnswerWaitSeconds`. It is `voiceReplyWaitSeconds`
on the wire: the stem of the order's name is one of the names that sound like a
solution (`LOESUNGSNAMEN`, `tests/oracle/test_invariante_s_routen.py`), and
Lino's decision of 2026-10-05 was to rename the field and leave the guard alone.

**No test here calls ElevenLabs.** Every app is built with `FakeVoice`
(`tests/tutor_support.py`).

## What is held

1. **Both answers carry it** — the same whole number of seconds for a voice and
   a text session, and no other member came with it.
2. **It follows the console.** For every ladder of `REPLY_WAIT_LADDERS` the field
   is the number written down there, the `responseTimeoutSecs.atLeast` of the
   console's ElevenLabs sheet, and the long-poll route limit of the ladder the
   start's own reader builds from the same table. A row changed while the host
   runs is in the next answer — the sheet says "restart pending", and the field
   shows what the sheet shows as the rows' number.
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

from app.admin import views
from app.admin.router import ENTRY_SHEET_PATH
from app.contracts.common import TutorSignedUrl, TutorToken
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import create_app
from app.oracle.composition import install_oracle_module
from app.oracle.router_client import TUTOR_MODE_PARAM, TUTOR_TOKEN_PATH
from app.oracle.tutor_voice import REPLY_WAIT_ROWS
from app.oracle.zeitschichten import zeitstaffel_aus_konfiguration
from app.storage.datenbank import verbinde
from app.storage.konfiguration import CLIENT_FLOW_ROWS, ZEILEN, Konfiguration
from tests.admin_support import admin_door, admin_settings, key_headers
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
#: Each is a ladder the host starts with: all five rows, so that the start's own
#: order check passes and the comparison with `zeitstaffel_aus_konfiguration()`
#: means something. The second and the third are the two recommendations of
#: `docs/betrieb.md` §3, row for row; the fourth is the example of the console's
#: own test of the sheet (135.5, rounded **up**).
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
    "the wait of rule Z is far outside its range": ("solution_wait_seconds", "100000"),
    "the allowance is no number": ("long_poll_zuschlag_seconds", "soon"),
    "the wait of rule Z is gone": ("solution_wait_seconds", None),
    "the allowance is gone": ("long_poll_zuschlag_seconds", None),
}


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(REPLY_WAIT_MODES) == 2
    assert len(REPLY_WAIT_LADDERS) == 7
    assert len(REPLY_WAIT_REFUSED) == 6
    assert len(UNREADABLE_ROWS) == 4
    assert len(REPLY_WAIT_ROWS) == 2
    # The ladders are whole ladders — the five rows of the time ladder, each.
    for rows, _ in REPLY_WAIT_LADDERS.values():
        assert set(rows) == set(views.LADDER_KEYS)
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


async def sheet_of(app: Any) -> dict[str, Any]:
    """`responseTimeoutSecs` of the console's ElevenLabs sheet, through the admin door."""
    async with admin_door(app) as door:
        answer = await door.get(ENTRY_SHEET_PATH, headers=key_headers())
    assert answer.status_code == 200, (answer.status_code, answer.text[:300])
    numbers: dict[str, Any] = answer.json()["responseTimeoutSecs"]
    return numbers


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


# --- 2. It follows the console ----------------------------------------------------------------


class TestItFollowsTheConsole:
    @pytest.mark.parametrize("case", sorted(REPLY_WAIT_LADDERS))
    async def test_a_host_started_with_a_ladder_names_its_long_poll_limit(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        case: str,
    ) -> None:
        """At start four numbers are one: the field, the written-down seconds, the
        sheet's least `response_timeout_secs`, and the limit the running process
        gives its long-poll route.
        """
        rows, seconds = REPLY_WAIT_LADDERS[case]
        set_rows(eingerichteter_pfad, rows)

        async for app, client in built(eingerichteter_pfad, clock, id_factory, FakeVoice()):
            answers = await both_answers(client)
            sheet = await sheet_of(app)
            running = app.state.zeitstaffel.long_poll_routengrenze_sekunden

        assert [whole_seconds(answers[mode][FIELD]) for mode in REPLY_WAIT_MODES] == [
            seconds,
            seconds,
        ]
        assert sheet["atLeast"] == seconds
        assert sheet["runningProcess"] == seconds and sheet["restartPending"] is False
        assert math.ceil(running) == seconds
        # The sheet says which rows its number is made of — the rows of the field.
        assert tuple(sheet["from"]) == REPLY_WAIT_ROWS

    async def test_a_row_changed_while_the_host_runs_is_in_the_next_answer(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """"Zeile ändern → Feld ändert sich" (order 56b §1, quoted) — without a
        restart, ladder after ladder, in one running host.

        At every step the field is the number the sheet computes from the rows
        **now**, and the number of the ladder the start's reader builds from the
        table as it stands. The running process still waits as it was started
        to; the sheet says so (`restartPending`), and the field follows the
        rows, as the sheet's own number does.
        """
        seen: list[int] = []
        async for app, client in built(eingerichteter_pfad, clock, id_factory, FakeVoice()):
            started_with = (await sheet_of(app))["runningProcess"]
            for case in sorted(REPLY_WAIT_LADDERS):
                rows, seconds = REPLY_WAIT_LADDERS[case]
                set_rows(eingerichteter_pfad, rows)

                answers = await both_answers(client)
                sheet = await sheet_of(app)
                ladder = zeitstaffel_aus_konfiguration(Konfiguration(app.state.datenbank))

                named = [whole_seconds(answers[mode][FIELD]) for mode in REPLY_WAIT_MODES]
                assert named == [seconds, seconds], case
                assert sheet["atLeast"] == seconds, case
                assert math.ceil(ladder.long_poll_routengrenze_sekunden) == seconds, case
                assert sheet["runningProcess"] == started_with, case
                assert sheet["restartPending"] is (seconds != started_with), case
                seen.append(named[0])

        assert started_with == 255
        assert len(seen) == 7 and len(set(seen)) == 7

    async def test_property_over_random_rows_the_field_is_the_sheets_number(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """Rows with up to three decimals, drawn so that the ladder of the
        fixture keeps holding (the wait above the route limit of 180 s, the sum
        under the tool window). For each: both answers name the sheet's number,
        and that number is the sum of the two rows, rounded up.
        """
        draw = random.Random(562)  # noqa: S311 - reproducible rows, not a secret
        seen: set[int] = set()
        fractions = 0
        async for app, client in built(eingerichteter_pfad, clock, id_factory, FakeVoice()):
            for _ in range(RANDOM_ROWS):
                wait = round(draw.uniform(181, 279), draw.choice((0, 1, 3)))
                allowance = round(draw.uniform(0.001, 20), draw.choice((0, 1, 3))) or 0.001
                rows = {
                    "solution_wait_seconds": f"{wait:g}",
                    "long_poll_zuschlag_seconds": f"{allowance:g}",
                }
                set_rows(eingerichteter_pfad, rows)

                answers = await both_answers(client)
                sheet = await sheet_of(app)

                where = f"rows {rows}"
                named = {whole_seconds(answers[mode][FIELD]) for mode in REPLY_WAIT_MODES}
                assert named == {sheet["atLeast"]}, where
                total = float(rows["solution_wait_seconds"]) + float(
                    rows["long_poll_zuschlag_seconds"]
                )
                assert named == {math.ceil(total)}, where
                assert total <= sheet["atLeast"] < total + 1, where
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
        substitute. The sheet of the console, asked in the same state, gives no
        number either — it says why instead.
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
            sheet = await sheet_of(app)

        assert [whole_seconds(before[mode][FIELD]) for mode in REPLY_WAIT_MODES] == [255, 255]
        for answer in refused:
            assert answer.status_code == 500
            assert answer.json()["error"]["code"] == "internal_error"
            assert FIELD not in answer.text and FAKE_TOKEN not in answer.text
            assert "wss://" not in answer.text
        # The rows are read before the provider is asked: a refusal costs no call.
        assert (voice.token_calls, voice.signed_url_calls) == asked_before
        assert sheet["atLeast"] is None


# --- 5. No row of its own, a number and nothing else -------------------------------------------


class TestItHasNoRowOfItsOwn:
    def test_it_is_made_of_the_two_rows_the_sheet_is_made_of(self) -> None:
        """The same two rows, in the same order — the order the sheet adds them in."""
        assert REPLY_WAIT_ROWS == views.RESPONSE_TIMEOUT_KEYS
        assert REPLY_WAIT_ROWS == ("solution_wait_seconds", "long_poll_zuschlag_seconds")
        assert set(REPLY_WAIT_ROWS) <= set(views.LADDER_KEYS)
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
        assert len(ZEILEN) >= 30, "a search over no rows finds nothing"
        assert [key for key in ZEILEN if any(word in key for word in words)] == []
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            stored = [str(row["key"]) for row in datenbank.abfragen("SELECT key FROM config")]
        assert len(stored) >= 30, "a search over no rows finds nothing"
        assert sorted(stored) == sorted(ZEILEN)
        assert [key for key in stored if any(word in key for word in words)] == []
