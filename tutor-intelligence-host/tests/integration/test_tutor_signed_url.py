"""**Two ways into a conversation at the token route** — order 54c, part 1.

> Der Browser bekommt für eine **Textsitzung** eine Signed URL (WebSocket) und
> für eine **Sprachsitzung** ein Gesprächstoken (WebRTC), beide vom Host, beide
> kurzlebig.
>
> — order 54c, "Die eine Zusicherung", quoted, not translated

```text
GET /api/tutor/token?mode=text    { signedUrl, voiceIdleSeconds, … }   WebSocket
GET /api/tutor/token?mode=voice   { token, voiceIdleSeconds, … }       WebRTC
GET /api/tutor/token              the same as ?mode=voice — as before order 54c
```

**Since order 56b both answers carry a third field**, `voiceReplyWaitSeconds`
(the `…` above): the same number in both modes, derived from two rows of the
time ladder. It is entered in the answers written down here; what it is derived
from is held in `tests/integration/test_tutor_reply_wait.py`.

**No test here calls ElevenLabs.** Every app is built with `FakeVoice`
(`tests/tutor_support.py`); the real shell is driven against a local server in
`tests/oracle/test_elevenlabs_transport.py`.

## The assurance about the agent id, as Lino set it on 2026-10-04

The order's sentence was "Der ElevenLabs-Schlüssel und die Agent-ID verlassen
den Host nie". A signed URL names the agent in its own query — ElevenLabs issues
it as `wss://…/v1/convai/conversation?agent_id=…&conversation_signature=…` — and
the browser must get it unchanged. The sentence that holds, quoted:

> Der Schlüssel verlässt den Host nie. Die Agent-ID steht in keinem eigenen Feld
> und keiner Logzeile, der Browser wählt den Agenten nicht; die Signed URL trägt
> sie, weil ElevenLabs sie so ausstellt.

The fake's signed URL has that form on purpose, agent id included
(`tests.tutor_support.fake_signed_url`): a fake without it would make the
order's first sentence look true here.

## What is held

1. **Each mode gets its own thing**: text a signed URL and no token, voice a
   token and no signed URL — and the provider is asked for exactly that.
2. **Without the parameter nothing changed**: the bytes and the headers of the
   answer are the ones of `?mode=voice`, and the ones written down here.
3. **An unknown mode is refused**, not answered as voice.
4. **What is no address never becomes a `signedUrl`.**
5. **Missing pieces and failures of the provider** read the same in both modes.
6. **The signed URL stands in no log line** — nor its signature, nor a piece of
   it, nor the agent id. The capture of orders 43, 45 and 54, over this way.
"""

from __future__ import annotations

import pathlib
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.admin.router import ENTRY_SHEET_PATH, KEYS_PATH
from app.core.config import Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import create_app
from app.oracle.composition import install_oracle_module
from app.oracle.router_client import (
    TUTOR_MODE_DEFAULT,
    TUTOR_MODE_PARAM,
    TUTOR_TOKEN_PATH,
    TUTOR_TOKEN_TEXT_KEY,
)
from app.oracle.tutor_voice import VoiceProviderError
from tests.admin_support import (
    admin_door,
    admin_settings,
    every_log_line,
    key_headers,
    places_that_carry,
)
from tests.conftest import konfiguriere, run_lifespan
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import make_module
from tests.tutor_support import (
    FAKE_SIGNATURE,
    FAKE_TOKEN,
    TEST_AGENT_ID,
    TEST_ELEVENLABS_KEY,
    FakeVoice,
    configure_tutor,
    fake_signed_url,
)

TEXT = {TUTOR_MODE_PARAM: "text"}
VOICE = {TUTOR_MODE_PARAM: "voice"}

#: **The answer of the route asked without a parameter, as it was before order
#: 54c** — the bytes, written down. The client of order 55 asks this way.
#:
#: **One member longer since order 56b**, and that is the whole difference: the
#: token and the silence limit stand where they stood, `voiceReplyWaitSeconds`
#: follows them (240 s + 15 s, the rows of the fixture). What order 54c promised
#: about this answer still holds and is still what the two tests below hold —
#: asked without a parameter, the route answers as it does for `?mode=voice`.
ANSWER_WITHOUT_A_PARAMETER = (
    b'{"token": "FAKE-CONVERSATION-TOKEN-54", "voiceIdleSeconds": 10, '
    b'"voiceReplyWaitSeconds": 255}'
)

#: The headers that answer carries — and no other.
HEADERS_WITHOUT_A_PARAMETER = {
    "content-type": "application/json",
    "cache-control": "no-store",
    "content-length": str(len(ANSWER_WITHOUT_A_PARAMETER)),
}

#: Values of `mode` the route refuses: another word, another case, nothing,
#: and the two words it knows written together.
MODES_THE_ROUTE_REFUSES = ("video", "TEXT", "Voice", "", "text,voice", "websocket")

#: What a provider could hand in as a "signed URL" that is none. The first is the
#: mix-up the order names: a conversation token.
NOT_AN_ADDRESS: dict[str, str] = {
    "a conversation token": FAKE_TOKEN,
    "an https address": "https://api.elevenlabs.io/v1/convai/conversation?agent_id=a",
    "an unencrypted socket": "ws://api.elevenlabs.io/v1/convai/conversation?agent_id=a",
    "an address with a blank": "wss://api.elevenlabs.io/v1/convai/conversation?agent_id=a b",
    "an address with a line break": "wss://api.elevenlabs.io/v1/convai\n/conversation",
    "the scheme alone": "wss://",
    "a runaway answer": "wss://" + "x" * 9000,
}

#: How a failure of the provider reaches the browser in text mode — the same
#: code and details as in voice mode (`tests/integration/test_tutor_access.py`).
SIGNED_URL_FAILURES: dict[str, tuple[VoiceProviderError, str, dict[str, Any]]] = {
    "the key is refused": (
        VoiceProviderError("credentials_rejected", upstream_status=401),
        "provider_not_configured",
        {"module": "tutor", "reason": "credentials_rejected", "upstreamStatus": 401},
    ),
    "the provider errs": (
        VoiceProviderError("upstream_error", upstream_status=500),
        "provider_unavailable",
        {"module": "tutor", "reason": "upstream_error", "upstreamStatus": 500},
    ),
    "the provider is too slow": (
        VoiceProviderError("upstream_timeout"),
        "provider_unavailable",
        {"module": "tutor", "reason": "upstream_timeout"},
    ),
    "the provider is unreachable": (
        VoiceProviderError("upstream_unreachable"),
        "provider_unavailable",
        {"module": "tutor", "reason": "upstream_unreachable"},
    ),
}


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(MODES_THE_ROUTE_REFUSES) == 6
    assert len(NOT_AN_ADDRESS) == 7
    assert len(SIGNED_URL_FAILURES) == 4
    assert len(HEADERS_WITHOUT_A_PARAMETER) == 3
    # The fake's address has the form ElevenLabs issues: the agent and a signature.
    assert fake_signed_url(TEST_AGENT_ID) == (
        "wss://api.elevenlabs.io/v1/convai/conversation"
        f"?agent_id={TEST_AGENT_ID}&conversation_signature={FAKE_SIGNATURE}"
    )
    assert f"{TUTOR_TOKEN_PATH}?{TUTOR_MODE_PARAM}=text" == TUTOR_TOKEN_TEXT_KEY


async def built(
    settings: Settings,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    voice: FakeVoice | None,
) -> AsyncIterator[tuple[Any, httpx.AsyncClient]]:
    app = create_app(settings, clock=clock, id_factory=id_factory, tutor_voice=voice)
    install_oracle_module(
        app, make_module(settings, RoutedProvider(), id_factory, app.state.datenbank)
    )
    async with run_lifespan(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://host.test"
    ) as client:
        yield app, client


@pytest.fixture
def voice() -> FakeVoice:
    return FakeVoice()


@pytest.fixture
async def tutor(
    settings: Settings,
    eingerichteter_pfad: pathlib.Path,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    voice: FakeVoice,
) -> AsyncIterator[tuple[Any, httpx.AsyncClient]]:
    """An instance with its agent set and the fake behind the port."""
    configure_tutor(eingerichteter_pfad)
    async for pair in built(settings, clock, id_factory, voice):
        yield pair


# --- 1. Each mode gets its own thing --------------------------------------------------------


class TestEachModeGetsItsOwn:
    async def test_text_gets_a_signed_url_and_no_token(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice
    ) -> None:
        _, client = tutor

        answer = await client.get(TUTOR_TOKEN_PATH, params=TEXT)

        assert answer.status_code == 200
        assert answer.json() == {
            "signedUrl": fake_signed_url(TEST_AGENT_ID),
            "voiceIdleSeconds": 10,
            "voiceReplyWaitSeconds": 255,
        }
        assert answer.headers["cache-control"] == "no-store"
        assert FAKE_TOKEN not in answer.text
        # The provider was asked for a signed URL — and not for a token it then
        # would have had to pass off as one.
        assert voice.signed_url_calls == [TEST_AGENT_ID]
        assert voice.token_calls == []

    async def test_voice_gets_a_token_and_no_signed_url(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice
    ) -> None:
        _, client = tutor

        answer = await client.get(TUTOR_TOKEN_PATH, params=VOICE)

        assert answer.status_code == 200
        assert answer.json() == {
            "token": FAKE_TOKEN,
            "voiceIdleSeconds": 10,
            "voiceReplyWaitSeconds": 255,
        }
        assert FAKE_SIGNATURE not in answer.text and "wss://" not in answer.text
        assert voice.token_calls == [TEST_AGENT_ID]
        assert voice.signed_url_calls == []

    async def test_the_agent_id_has_no_field_and_the_browser_no_say(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice
    ) -> None:
        """The narrower assurance, both halves. The signed URL carries the agent
        id — and that is the only place: three members (two until order 56b),
        none is the id. And `?agentId=` chooses nothing, in text as in voice.
        """
        _, client = tutor

        other = "agent_of_another"
        text = await client.get(TUTOR_TOKEN_PATH, params={**TEXT, "agentId": other})
        spoken = await client.get(TUTOR_TOKEN_PATH, params={**VOICE, "agent_id": other})

        assert set(text.json()) == {"signedUrl", "voiceIdleSeconds", "voiceReplyWaitSeconds"}
        assert text.text.count(TEST_AGENT_ID) == 1 and TEST_AGENT_ID in text.json()["signedUrl"]
        assert TEST_AGENT_ID not in spoken.text
        assert other not in text.text + spoken.text
        assert (voice.signed_url_calls, voice.token_calls) == ([TEST_AGENT_ID], [TEST_AGENT_ID])

    async def test_the_agent_and_the_silence_limit_are_rows_read_per_request(
        self,
        tutor: tuple[Any, httpx.AsyncClient],
        voice: FakeVoice,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        _, client = tutor
        first = (await client.get(TUTOR_TOKEN_PATH, params=TEXT)).json()
        konfiguriere(
            eingerichteter_pfad, tutor__voice_idle_seconds=25, elevenlabs__agent_id="agent_second"
        )
        second = (await client.get(TUTOR_TOKEN_PATH, params=TEXT)).json()

        assert (first["voiceIdleSeconds"], second["voiceIdleSeconds"]) == (10, 25)
        assert second["signedUrl"] == fake_signed_url("agent_second")
        assert voice.signed_url_calls == [TEST_AGENT_ID, "agent_second"]


# --- 2. Without the parameter nothing changed ------------------------------------------------


class TestWithoutTheParameterNothingChanged:
    async def test_the_answer_is_the_one_of_before_order_54c_byte_for_byte(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice
    ) -> None:
        """"Ohne Parameter verhält sich die Route wie heute (`voice`), damit der
        Client aus 55 nicht bricht" (order 54c, quoted). Status, body and headers
        — the request id aside, which is new with every request.
        """
        _, client = tutor

        answer = await client.get(TUTOR_TOKEN_PATH)

        assert answer.status_code == 200
        assert answer.content == ANSWER_WITHOUT_A_PARAMETER
        headers = {name: value for name, value in answer.headers.items() if name != "x-request-id"}
        assert headers == HEADERS_WITHOUT_A_PARAMETER
        assert voice.token_calls == [TEST_AGENT_ID]
        assert voice.signed_url_calls == []

    async def test_it_is_the_answer_of_mode_voice(
        self, tutor: tuple[Any, httpx.AsyncClient]
    ) -> None:
        _, client = tutor

        plain = await client.get(TUTOR_TOKEN_PATH)
        named = await client.get(TUTOR_TOKEN_PATH, params=VOICE)

        assert TUTOR_MODE_DEFAULT == "voice"
        assert (plain.status_code, plain.content) == (named.status_code, named.content)


# --- 3. An unknown mode is refused ------------------------------------------------------------


class TestAnUnknownModeIsRefused:
    @pytest.mark.parametrize("mode", MODES_THE_ROUTE_REFUSES)
    async def test_it_is_422_and_nobody_is_asked(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice, mode: str
    ) -> None:
        """Not answered as voice: a client that asks for a way this host does not
        know would otherwise get a token and open the wrong transport with it.
        """
        _, client = tutor

        answer = await client.get(TUTOR_TOKEN_PATH, params={TUTOR_MODE_PARAM: mode})

        assert answer.status_code == 422
        assert answer.json()["error"]["code"] == "validation_failed"
        assert [field["location"] for field in answer.json()["error"]["details"]["fields"]] == [
            f"query.{TUTOR_MODE_PARAM}"
        ]
        assert (voice.token_calls, voice.signed_url_calls) == ([], [])


# --- 4. What is no address never becomes a signedUrl ------------------------------------------


class TestWhatIsNoAddressIsNoSignedUrl:
    @pytest.mark.parametrize("case", sorted(NOT_AN_ADDRESS))
    async def test_it_is_upstream_malformed_and_the_value_reaches_nobody(
        self,
        settings: Settings,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        case: str,
    ) -> None:
        value = NOT_AN_ADDRESS[case]
        configure_tutor(eingerichteter_pfad)
        with every_log_line() as lines:
            async for _, client in built(settings, clock, id_factory, FakeVoice(signed_url=value)):
                answer = await client.get(TUTOR_TOKEN_PATH, params=TEXT)

        assert answer.status_code == 503
        assert answer.json()["error"]["code"] == "provider_unavailable"
        assert answer.json()["error"]["details"] == {
            "module": "tutor",
            "reason": "upstream_malformed",
            "upstreamStatus": 200,
        }
        assert value not in answer.text
        # pydantic's own message quotes the value it refused. It is not logged.
        assert len(lines) >= 8, "a search over no lines finds nothing"
        assert not [line for line in lines if value[:40] in line]


# --- 5. Missing pieces and failures read the same in both modes --------------------------------


class TestMissingAndFailingReadTheSame:
    async def test_without_a_key_and_without_an_agent_both_are_named(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        async for _, client in built(settings, clock, id_factory, None):
            text = await client.get(TUTOR_TOKEN_PATH, params=TEXT)
            spoken = await client.get(TUTOR_TOKEN_PATH, params=VOICE)

        assert text.status_code == 503
        assert text.json()["error"]["details"] == {
            "module": "tutor",
            "reason": "not_configured",
            "missing": ["TIH_ELEVENLABS_API_KEY", "elevenlabs.agent_id"],
        }
        assert text.json()["error"]["details"] == spoken.json()["error"]["details"]

    async def test_without_an_agent_id_the_provider_is_not_asked(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        voice = FakeVoice()
        async for _, client in built(settings, clock, id_factory, voice):
            answer = await client.get(TUTOR_TOKEN_PATH, params=TEXT)

        assert answer.status_code == 503
        assert answer.json()["error"]["details"]["missing"] == ["elevenlabs.agent_id"]
        assert voice.signed_url_calls == []

    @pytest.mark.parametrize("case", sorted(SIGNED_URL_FAILURES))
    async def test_a_failing_provider_is_the_frozen_envelope(
        self,
        settings: Settings,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        case: str,
    ) -> None:
        failure, code, details = SIGNED_URL_FAILURES[case]
        configure_tutor(eingerichteter_pfad)
        async for _, client in built(settings, clock, id_factory, FakeVoice(fail=failure)):
            text = await client.get(TUTOR_TOKEN_PATH, params=TEXT)
            spoken = await client.get(TUTOR_TOKEN_PATH, params=VOICE)

        for answer in (text, spoken):
            assert answer.status_code == 503
            assert answer.json()["error"]["code"] == code
            assert answer.json()["error"]["details"] == details


# --- 6. The signed URL stands in no log line ---------------------------------------------------


class TestTheSignedUrlStandsInNoLogLine:
    async def test_nor_its_signature_nor_a_piece_of_it_nor_the_agent_id(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
    ) -> None:
        """"Die Signed URL steht in **keiner** Logzeile, denn sie ist 15 Minuten
        lang ein Zugang. Ein Mitschnitttest wie für den Schlüssel in 54 belegt
        das." (order 54c, quoted)

        Every log record of the run — the start of each app included — in every
        form the host can write it: a provider that answers, one that fails, one
        whose answer is refused as no address, and the console's two views of
        the access. Searched for the URL, for its signature and every piece of
        the signature of eight characters and more, and for the agent id.

        The bodies are searched too, except the one the URL belongs in: no other
        answer — not the voice token's, not an error's, not the console's — may
        carry the signature.
        """
        configure_tutor(eingerichteter_pfad)
        url = fake_signed_url(TEST_AGENT_ID)
        text_answers: list[str] = []
        other_bodies: list[str] = []
        with every_log_line() as lines:
            settings = admin_settings(
                eingerichteter_pfad, elevenlabs_api_key=SecretStr(TEST_ELEVENLABS_KEY)
            )
            for voice in (
                FakeVoice(),
                FakeVoice(fail=VoiceProviderError("upstream_error", upstream_status=500)),
                FakeVoice(signed_url="https://not-an-address.example/" + FAKE_SIGNATURE),
            ):
                async for app, client in built(settings, clock, SequenceIdFactory(), voice):
                    text_answers.append((await client.get(TUTOR_TOKEN_PATH, params=TEXT)).text)
                    text_answers.append((await client.get(TUTOR_TOKEN_PATH, params=TEXT)).text)
                    other_bodies.append((await client.get(TUTOR_TOKEN_PATH, params=VOICE)).text)
                    other_bodies.append((await client.get(TUTOR_TOKEN_PATH)).text)
                    other_bodies.append(
                        (await client.get(TUTOR_TOKEN_PATH, params={TUTOR_MODE_PARAM: "x"})).text
                    )
                    async with admin_door(app) as door:
                        other_bodies.append((await door.get(KEYS_PATH, headers=key_headers())).text)
                        other_bodies.append(
                            (await door.get(ENTRY_SHEET_PATH, headers=key_headers())).text
                        )

        # The run did what it claims: two signed URLs went out, in the one place.
        assert [answer for answer in text_answers if url in answer] == text_answers[:2]
        assert len(text_answers) == 6 and len(other_bodies) == 15
        assert len(lines) >= 60, "a search over no lines finds nothing"

        assert not [line for line in lines if url in line]
        assert places_that_carry(FAKE_SIGNATURE, lines) == []
        assert not [line for line in lines if TEST_AGENT_ID in line]
        # No body but the text answer carries the signature — the refused
        # "address" of the third provider included.
        assert places_that_carry(FAKE_SIGNATURE, [*other_bodies, *text_answers[2:]]) == []
        # The positive probes: the searches find what they look for.
        assert places_that_carry(FAKE_SIGNATURE, [f"x{FAKE_SIGNATURE[5:17]}x"])
        assert places_that_carry(FAKE_SIGNATURE, text_answers[:1])
