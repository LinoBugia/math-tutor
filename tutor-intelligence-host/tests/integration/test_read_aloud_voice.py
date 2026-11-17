"""**The read-aloud voice comes from the agent** — order 56c, at the routes.

> Der Agent wird **nur auf der ElevenLabs-Seite** eingerichtet, der Host zieht
> alles von dort. **Eine Stimme je Sprache** […]: Der Vorleseknopf spricht in der
> Sitzungssprache mit genau der Stimme und dem Modell, die der Agent für diese
> Sprache hat. In der Konsole wird keine Stimme getippt. Eine neue Sprache
> entsteht, indem Lino beim Agenten eine Sprachvorgabe mit Stimme anlegt; im
> Host ändert sich dafür kein Code.
>
> — order 56c, "Die eine Zusicherung", quoted, not translated

**No test here calls ElevenLabs.** Every app is built with `FakeVoice`
(`tests/tutor_support.py`), whose agent is a document in the shape ElevenLabs
answered with on 2026-10-09; the real shell is driven against a local server in
`tests/oracle/test_elevenlabs_transport.py`.

What is held, each with the counter-probe the report drove in the real code:

1. **The voice of the session's language** — the base language, a preset with
   a voice of its own, a preset with a voice only (the model of the base
   voice), a language without a voice of its own (the base voice), and a third
   language that stands only in the fake agent's document. *Probes: a fixed
   list of languages in the host; the preset ignored.*
2. **A language the agent does not have** is refused by name, and nobody speaks.
3. **A read of the agent that fails** is the route's failure: a named reason,
   no voice made up, nothing older served.
4. **One read for a while** — remembered; read again when the agent id changes
   and after the row `tts.voice_refresh_seconds`. *Probe: a memory without a
   period.*
5. **The agent's configuration stays with the host** — no text and no member
   name of the document in any answer of the client realm, no agent id in a log
   line. *Probe: a field of the configuration in a client answer.*
6. **The console shows it, and nothing is typed there.**

The rule itself and the memory are held without a host in
`tests/oracle/test_agent_voices.py`.
"""

from __future__ import annotations

import base64
import json
import logging
import pathlib
import random
import string
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.admin import setting
from app.admin.router import CONFIGURATION_CHECK_PATH, CONFIGURATION_SET_PATH, KEYS_PATH
from app.core.config import Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import create_app
from app.oracle.composition import install_oracle_module
from app.oracle.http_transport import HttpxTransport
from app.oracle.router_client import (
    INSTANCE_PATH,
    TUTOR_MODE_PARAM,
    TUTOR_TOKEN_PATH,
    TUTOR_TTS_PATH,
)
from app.oracle.tutor_voice import (
    AGENT_VOICES_EVENT,
    KEY_HEADER,
    LANGUAGE_NOT_AVAILABLE,
    OUTPUT_FORMAT,
    VOICE_REFRESH_ROW,
    ElevenLabsVoice,
    TutorVoiceProvider,
    VoiceProviderError,
)
from app.storage.datenbank import verbinde
from app.storage.konfiguration import CLIENT_FLOW_ROWS, ZEILEN, KonfigurationsError
from tests.admin_support import admin_door, admin_settings, every_log_line, key_headers
from tests.baum import BAUM
from tests.conftest import konfiguriere, run_lifespan
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import make_module
from tests.oracle.httpserver import Antwortplan, LokalerMessagesServer
from tests.tutor_support import (
    FAKE_AGENT_FIRST_MESSAGE,
    FAKE_AGENT_NAME,
    FAKE_AGENT_PROMPT,
    FAKE_AGENT_TOOL_ID,
    FAKE_AUDIO_PREFIX,
    TEST_AGENT_ID,
    TEST_ELEVENLABS_KEY,
    TEST_MODEL_ID,
    TEST_VOICE_ID,
    FakeVoice,
    agent_document,
    configure_tutor,
)

ELEVENLABS_KEY_NAME = "TIH_ELEVENLABS_API_KEY"
AGENT_ID_ROW_NAME = "elevenlabs.agent_id"

TEXT_TO_READ = "The sum is twelve."


def five_languages() -> dict[str, Any]:
    """The fake agent of this file: a base language and four further ones, one of
    each kind the order names — and `tlh`, which no code of this tree knows.
    """
    return agent_document(
        presets={
            "de": {"voice_id": "voice_de_56c", "model_id": "model_de_56c"},
            "fr": {"voice_id": "voice_fr_56c"},
            "it": None,
            "tlh": {"voice_id": "voice_tlh_56c"},
        }
    )


#: What a read-aloud speaks with, by the language the request names:
#: `(language, voice, model)`. `None` is a request that names no language.
SPOKEN_WITH: dict[str, tuple[str | None, str, str]] = {
    "no language named — the base language": (None, TEST_VOICE_ID, TEST_MODEL_ID),
    "the base language by name": ("en", TEST_VOICE_ID, TEST_MODEL_ID),
    "a preset with a voice and a model": ("de", "voice_de_56c", "model_de_56c"),
    "a preset with a voice only — the base model": ("fr", "voice_fr_56c", TEST_MODEL_ID),
    "a language without a voice of its own — the base voice": ("it", TEST_VOICE_ID, TEST_MODEL_ID),
    "a third language of the fake agent only": ("tlh", "voice_tlh_56c", TEST_MODEL_ID),
}

#: Languages the fake agent does not have — well-formed, and each near one it has.
LANGUAGES_THE_AGENT_LACKS = ("es", "DE", "de-DE", "en-US", "ita", "tlh-x-other")

#: What is no language code at all: refused by the frame of the request, before
#: anybody is asked.
NOT_A_LANGUAGE_CODE: tuple[Any, ...] = (
    "",
    "d",
    "de_DE",
    "de DE",
    "de/../en",
    "-de",
    "de-",
    "x" * 36,
    7,
    ["de"],
    {"de": "en"},
)

#: How a failing read of the agent reaches the browser — code and details. The
#: failure is the provider's; the envelope is the one of every tutor route.
AGENT_READ_FAILURES: dict[str, tuple[VoiceProviderError, str, dict[str, Any]]] = {
    "the key is refused": (
        VoiceProviderError("credentials_rejected", upstream_status=401),
        "provider_not_configured",
        {"module": "tutor", "reason": "credentials_rejected", "upstreamStatus": 401},
    ),
    "there is no such agent": (
        VoiceProviderError("upstream_error", upstream_status=404),
        "provider_unavailable",
        {"module": "tutor", "reason": "upstream_error", "upstreamStatus": 404},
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
    "the answer is no document": (
        VoiceProviderError("upstream_malformed", upstream_status=200),
        "provider_unavailable",
        {"module": "tutor", "reason": "upstream_malformed", "upstreamStatus": 200},
    ),
}

#: Documents that are an answer of the provider and no agent the read-aloud
#: speaks for — and the code the console names each with.
AGENTS_WITHOUT_A_VOICE: dict[str, tuple[Any, str]] = {
    "no base voice": (agent_document(base_voice=None), "base_voice_missing"),
    "no base model": (agent_document(base_model=None), "base_model_missing"),
    "no base language": (agent_document(base_language=""), "base_language_missing"),
    "a list": (["not", "an", "agent"], "document_is_no_object"),
    "a preset voice outside the frame": (
        agent_document(presets={"de": {"voice_id": "voice/../de"}}),
        "id_out_of_frame",
    ),
}

#: Values of `tts.voice_refresh_seconds` outside its range.
REFRESH_VALUES_OUTSIDE_THE_RANGE = ("0", "-1", "3601", "86400", "1.5", "soon", "")

#: The sentences of the console page that belong to order 56c.
CONSOLE_SENTENCES = (
    "Vorlesestimme je Sprache",
    "hier nicht einstellbar",
    "Grundstimme",
    "Sprachvorgabe",
    ": keine eigene Stimme beim Agenten",
    "Zuletzt beim Agenten gelesen",
    "erfindet keine Stimme",
    # Found when the proof of the order was driven with Lino's key: it read the
    # agent and was refused the speech. The table alone does not show that.
    "Berechtigung text_to_speech",
)

#: How many made-up languages the property of class 1 drives.
MADE_UP_SESSION_LANGUAGES = 12


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(SPOKEN_WITH) == 6
    assert len({language for language, _, _ in SPOKEN_WITH.values()}) == 6
    assert len(LANGUAGES_THE_AGENT_LACKS) == 6
    assert len(NOT_A_LANGUAGE_CODE) == 11
    assert len(AGENT_READ_FAILURES) == 5
    assert len(AGENTS_WITHOUT_A_VOICE) == 5
    assert len(REFRESH_VALUES_OUTSIDE_THE_RANGE) == 7
    assert len(CONSOLE_SENTENCES) == 8


async def built(
    settings: Settings,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    voice: TutorVoiceProvider | None,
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
    return FakeVoice(agent=five_languages())


@pytest.fixture
async def tutor(
    settings: Settings,
    eingerichteter_pfad: pathlib.Path,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    voice: FakeVoice,
) -> AsyncIterator[tuple[Any, httpx.AsyncClient]]:
    """An instance with its agent id set and the fake agent of five languages."""
    configure_tutor(eingerichteter_pfad)
    async for pair in built(settings, clock, id_factory, voice):
        yield pair


def read_aloud(text: str = TEXT_TO_READ, **members: Any) -> dict[str, Any]:
    return {"text": text, **members}


def spoken(voice: FakeVoice) -> list[tuple[str, str]]:
    """`(voice, model)` of every speech call — what the provider was asked to read with."""
    return [(voice_id, model_id) for _, voice_id, model_id in voice.speech_calls]


# --- 1. The voice of the session's language ----------------------------------------------------


class TestTheVoiceOfTheSessionsLanguage:
    @pytest.mark.parametrize("case", sorted(SPOKEN_WITH))
    async def test_the_read_aloud_speaks_with_what_the_agent_has_for_it(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice, case: str
    ) -> None:
        language, voice_id, model_id = SPOKEN_WITH[case]
        _, client = tutor
        body = read_aloud() if language is None else read_aloud(language=language)

        answer = await client.post(TUTOR_TTS_PATH, json=body)

        assert answer.status_code == 200, answer.text
        assert voice.speech_calls == [(TEXT_TO_READ, voice_id, model_id)]
        # Asked of this instance's agent, once.
        assert voice.agent_calls == [TEST_AGENT_ID]
        # The answer is the audio and nothing of the voice.
        assert answer.json() == {
            "mediaType": "audio/mpeg",
            "audio": base64.b64encode(FAKE_AUDIO_PREFIX + TEXT_TO_READ.encode()).decode(),
        }

    async def test_a_language_of_null_is_no_language_named(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice
    ) -> None:
        _, client = tutor

        answer = await client.post(TUTOR_TTS_PATH, json=read_aloud(language=None))

        assert answer.status_code == 200
        assert spoken(voice) == [(TEST_VOICE_ID, TEST_MODEL_ID)]

    async def test_the_text_is_not_translated_and_goes_out_the_same_in_every_language(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice
    ) -> None:
        """"Der Text wird nicht übersetzt" — the language chooses the voice and
        nothing else: the formula is prepared the same way, too.
        """
        _, client = tutor
        text = "Die Hälfte: $\\frac{1}{2}$."

        for language in ("en", "de", "fr", "it", "tlh"):
            assert (
                await client.post(TUTOR_TTS_PATH, json=read_aloud(text, language=language))
            ).status_code == 200

        texts = {call[0] for call in voice.speech_calls}
        assert len(voice.speech_calls) == 5 and len(texts) == 1
        assert next(iter(texts)).startswith("Die Hälfte: ")
        assert len(set(spoken(voice))) == 4, "it and en share the base voice, the others differ"

    async def test_every_made_up_language_of_the_agent_is_spoken_with_its_voice(
        self,
        settings: Settings,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        """The property behind "eine dritte Sprache […] funktioniert ohne
        Codeänderung": whatever languages the agent's document names — drawn
        here, known to no code — the route speaks each with the voice that
        stands there. **A list of languages anywhere in the host turns this red.**
        """
        draw = random.Random(563)  # noqa: S311 - made-up names, no secret
        languages = sorted(
            {
                "".join(draw.choice(string.ascii_lowercase) for _ in range(draw.choice((2, 3))))
                + "-x-"
                + "".join(draw.choice(string.ascii_lowercase + string.digits) for _ in range(5))
                for _ in range(MADE_UP_SESSION_LANGUAGES)
            }
        )
        assert len(languages) >= MADE_UP_SESSION_LANGUAGES - 1
        base, further = languages[0], languages[1:]
        voice = FakeVoice(
            agent=agent_document(
                base_language=base,
                presets={language: {"voice_id": f"voice_{language}"} for language in further},
            )
        )
        configure_tutor(eingerichteter_pfad)

        async for _, client in built(settings, clock, id_factory, voice):
            statuses = [
                (await client.post(TUTOR_TTS_PATH, json=read_aloud(language=language))).status_code
                for language in languages
            ]

        assert statuses == [200] * len(languages)
        assert spoken(voice) == [
            (TEST_VOICE_ID, TEST_MODEL_ID),
            *[(f"voice_{language}", TEST_MODEL_ID) for language in further],
        ]
        assert voice.agent_calls == [TEST_AGENT_ID], "one read served them all"


# --- 2. A language the agent does not have ---------------------------------------------------


class TestALanguageTheAgentDoesNotHave:
    @pytest.mark.parametrize("language", LANGUAGES_THE_AGENT_LACKS)
    async def test_it_is_refused_by_name_and_nobody_speaks(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice, language: str
    ) -> None:
        _, client = tutor

        answer = await client.post(TUTOR_TTS_PATH, json=read_aloud(language=language))

        assert answer.status_code == 422
        assert answer.json()["error"]["code"] == "validation_failed"
        # The reason and nothing else — not which languages there are.
        assert answer.json()["error"]["details"] == {
            "module": "tutor",
            "reason": LANGUAGE_NOT_AVAILABLE,
        }
        assert voice.speech_calls == []
        assert voice.agent_calls == [TEST_AGENT_ID]

    @pytest.mark.parametrize("value", NOT_A_LANGUAGE_CODE, ids=repr)
    async def test_what_is_no_language_code_is_refused_before_anybody_is_asked(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice, value: Any
    ) -> None:
        _, client = tutor

        answer = await client.post(TUTOR_TTS_PATH, json=read_aloud(language=value))

        assert answer.status_code == 422
        assert (voice.agent_calls, voice.speech_calls) == ([], [])

    async def test_a_refused_text_asks_nobody_either(
        self,
        tutor: tuple[Any, httpx.AsyncClient],
        voice: FakeVoice,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        """The text is judged first: a refusal that costs nothing does not read
        the agent to find out which voice it will not use.
        """
        _, client = tutor
        konfiguriere(eingerichteter_pfad, tts__max_characters=10)

        blank = await client.post(TUTOR_TTS_PATH, json=read_aloud("  ", language="de"))
        too_long = await client.post(TUTOR_TTS_PATH, json=read_aloud("x" * 11, language="de"))

        assert (blank.status_code, too_long.status_code) == (422, 422)
        assert blank.json()["error"]["details"]["reason"] == "text_empty"
        assert too_long.json()["error"]["details"]["reason"] == "text_too_long"
        assert (voice.agent_calls, voice.speech_calls) == ([], [])


# --- 3. A read of the agent that fails ---------------------------------------------------------


class TestAReadOfTheAgentThatFails:
    @pytest.mark.parametrize("case", sorted(AGENT_READ_FAILURES))
    async def test_the_route_answers_with_a_named_failure_and_no_voice_is_made_up(
        self,
        settings: Settings,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        case: str,
    ) -> None:
        failure, code, details = AGENT_READ_FAILURES[case]
        voice = FakeVoice(fail_agent=failure)
        configure_tutor(eingerichteter_pfad)

        async for _, client in built(settings, clock, id_factory, voice):
            answer = await client.post(TUTOR_TTS_PATH, json=read_aloud())

        assert answer.status_code == 503
        assert answer.json()["error"]["code"] == code
        assert answer.json()["error"]["details"] == details
        assert voice.agent_calls == [TEST_AGENT_ID]
        assert voice.speech_calls == [], "a voice was made up for an agent nobody could read"

    @pytest.mark.parametrize("case", sorted(AGENTS_WITHOUT_A_VOICE))
    async def test_a_document_without_a_voice_is_a_failure_too(
        self,
        settings: Settings,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        case: str,
    ) -> None:
        document, finding = AGENTS_WITHOUT_A_VOICE[case]
        voice = FakeVoice(agent=document)
        configure_tutor(eingerichteter_pfad)

        async for _, client in built(settings, clock, id_factory, voice):
            answer = await client.post(TUTOR_TTS_PATH, json=read_aloud())

        assert answer.status_code == 503
        assert answer.json()["error"]["code"] == "provider_unavailable"
        # The reason, and not the finding: what the document lacked is the
        # operator's to read, in the console.
        assert answer.json()["error"]["details"] == {
            "module": "tutor",
            "reason": "upstream_malformed",
            "upstreamStatus": 200,
        }
        assert finding not in answer.text
        assert voice.speech_calls == []

    async def test_a_failure_is_not_remembered_and_nothing_older_is_served(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice, clock: FixedClock
    ) -> None:
        _, client = tutor

        first = await client.post(TUTOR_TTS_PATH, json=read_aloud(language="de"))
        clock.advance(300)
        voice.fail_agent = VoiceProviderError("upstream_error", upstream_status=500)
        while_it_fails = [
            await client.post(TUTOR_TTS_PATH, json=read_aloud(language="de")) for _ in range(2)
        ]
        voice.fail_agent = None
        afterwards = await client.post(TUTOR_TTS_PATH, json=read_aloud(language="de"))

        assert (first.status_code, afterwards.status_code) == (200, 200)
        assert [answer.status_code for answer in while_it_fails] == [503, 503]
        # One read per request once the period is over: no failure was kept as an
        # answer, and the voice read five minutes ago was not served in its place.
        assert len(voice.agent_calls) == 4
        assert spoken(voice) == [("voice_de_56c", "model_de_56c")] * 2


# --- 4. One read for a while ---------------------------------------------------------------------


class TestOneReadForAWhile:
    async def test_inside_the_period_the_agent_is_asked_once(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice, clock: FixedClock
    ) -> None:
        _, client = tutor

        for language in ("en", "de", "fr", "de"):
            clock.advance(60)
            await client.post(TUTOR_TTS_PATH, json=read_aloud(language=language))

        assert len(voice.speech_calls) == 4
        assert voice.agent_calls == [TEST_AGENT_ID]

    async def test_after_the_period_a_change_on_the_elevenlabs_side_is_spoken(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice, clock: FixedClock
    ) -> None:
        """"So greift eine Änderung auf der ElevenLabs-Seite ohne Neustart" —
        the same process, the same app, no row touched. **A memory without a
        period turns this red.**
        """
        _, client = tutor
        assert ZEILEN[VOICE_REFRESH_ROW].vorgabe == "300"

        await client.post(TUTOR_TTS_PATH, json=read_aloud(language="de"))
        voice.agent = agent_document(presets={"de": {"voice_id": "voice_de_changed"}})
        clock.advance(299)
        await client.post(TUTOR_TTS_PATH, json=read_aloud(language="de"))
        clock.advance(1)
        await client.post(TUTOR_TTS_PATH, json=read_aloud(language="de"))

        assert spoken(voice) == [
            ("voice_de_56c", "model_de_56c"),
            ("voice_de_56c", "model_de_56c"),
            ("voice_de_changed", TEST_MODEL_ID),
        ]
        assert voice.agent_calls == [TEST_AGENT_ID, TEST_AGENT_ID]

    async def test_the_period_is_the_row_read_per_request(
        self,
        tutor: tuple[Any, httpx.AsyncClient],
        voice: FakeVoice,
        clock: FixedClock,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        """Grundsatz K: the row lowered in the console applies to the next
        read-aloud, also to what is remembered already.
        """
        _, client = tutor

        await client.post(TUTOR_TTS_PATH, json=read_aloud())
        clock.advance(30)
        await client.post(TUTOR_TTS_PATH, json=read_aloud())
        konfiguriere(eingerichteter_pfad, tts__voice_refresh_seconds=20)
        await client.post(TUTOR_TTS_PATH, json=read_aloud())

        assert len(voice.agent_calls) == 2

    async def test_another_agent_id_is_read_at_once(
        self,
        tutor: tuple[Any, httpx.AsyncClient],
        voice: FakeVoice,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        """"neu gelesen, wenn sich `elevenlabs.agent_id` ändert" (quoted)."""
        _, client = tutor

        await client.post(TUTOR_TTS_PATH, json=read_aloud(language="de"))
        konfiguriere(eingerichteter_pfad, elevenlabs__agent_id="agent_second")
        voice.agent = agent_document(presets={"de": {"voice_id": "voice_of_the_second"}})
        await client.post(TUTOR_TTS_PATH, json=read_aloud(language="de"))

        assert voice.agent_calls == [TEST_AGENT_ID, "agent_second"]
        assert spoken(voice)[1] == ("voice_of_the_second", TEST_MODEL_ID)


class TestTheRowOfThePeriod:
    def test_it_is_a_row_of_the_client_flow_with_a_checked_range(self) -> None:
        row = ZEILEN[VOICE_REFRESH_ROW]

        assert VOICE_REFRESH_ROW in CLIENT_FLOW_ROWS
        assert (row.value_type, row.vorgabe, row.minimum, row.maximum) == ("int", "300", 1, 3600)
        assert setting.TAKES_EFFECT[VOICE_REFRESH_ROW] == "per_request"
        assert VOICE_REFRESH_ROW not in setting.NOT_SETTABLE

    def test_the_two_rows_it_replaced_are_gone(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """"Die Zeilen `tts.voice_id` und `tts.model_id` entfallen" (quoted) — from
        the code and from a database set up today.
        """
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            stored = {str(row["key"]) for row in datenbank.abfragen("SELECT key FROM config")}

        assert len(stored) >= 30, "a search over no rows finds nothing"
        assert stored == set(ZEILEN)
        assert not {"tts.voice_id", "tts.model_id"} & (stored | set(ZEILEN))
        assert {"tts.max_characters", VOICE_REFRESH_ROW} <= stored

    @pytest.mark.parametrize("value", REFRESH_VALUES_OUTSIDE_THE_RANGE, ids=repr)
    def test_a_value_outside_the_range_does_not_start(
        self, settings: Settings, eingerichteter_pfad: pathlib.Path, value: str
    ) -> None:
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            datenbank.ausfuehren(
                "UPDATE config SET value = ? WHERE key = ?", (value, VOICE_REFRESH_ROW)
            )

        with pytest.raises(KonfigurationsError, match=VOICE_REFRESH_ROW):
            create_app(settings)

    async def test_set_past_the_console_under_a_running_host_it_is_loud_and_asks_nobody(
        self,
        tutor: tuple[Any, httpx.AsyncClient],
        voice: FakeVoice,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        """No substitute period: a row outside its range stops the read-aloud
        instead of remembering for ever or never.
        """
        app, _ = tutor
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            datenbank.ausfuehren(
                "UPDATE config SET value = ? WHERE key = ?", ("0", VOICE_REFRESH_ROW)
            )

        # `raise_app_exceptions=False` is the operation's view: a server answers
        # an unhandled error with 500 instead of raising it into the caller.
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://host.test",
        ) as in_operation:
            answer = await in_operation.post(TUTOR_TTS_PATH, json=read_aloud())

        assert answer.status_code == 500
        assert answer.json()["error"]["code"] == "internal_error"
        assert (voice.agent_calls, voice.speech_calls) == ([], [])


# --- 5. The agent's configuration stays with the host ------------------------------------------


def every_text_and_member_of(document: Any) -> tuple[set[str], set[str]]:
    """Every string value and every member name of a document, at every depth."""
    texts: set[str] = set()
    members: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for name, inner in value.items():
                members.add(str(name))
                walk(inner)
        elif isinstance(value, list):
            for inner in value:
                walk(inner)
        elif isinstance(value, str):
            texts.add(value)

    walk(document)
    return texts, members


def members_of_a_body(body: str) -> set[str]:
    """Every member name of a JSON answer, at every depth."""
    return every_text_and_member_of(json.loads(body))[1]


def marked_agent() -> dict[str, Any]:
    """An agent whose **languages** are texts no answer carries by chance either
    — `en` and `de` would hide in any sentence.
    """
    return agent_document(
        base_language="qaa-x-base56c",
        base_voice="voice_base_marked_56c",
        base_model="model_base_marked_56c",
        presets={
            "qab-x-own56c": {
                "voice_id": "voice_own_marked_56c",
                "model_id": "model_own_marked_56c",
            },
            "qac-x-none56c": None,
        },
    )


async def every_client_answer(
    client: httpx.AsyncClient, eingerichteter_pfad: pathlib.Path
) -> dict[str, str]:
    """The answers a browser can get from the tutor's routes around a read-aloud
    — good ones and refusals — by what was asked.
    """
    answers: dict[str, httpx.Response] = {
        "token, voice": await client.get(TUTOR_TOKEN_PATH),
        "token, text": await client.get(TUTOR_TOKEN_PATH, params={TUTOR_MODE_PARAM: "text"}),
        "read-aloud, no language": await client.post(TUTOR_TTS_PATH, json=read_aloud()),
        "read-aloud, base language": await client.post(
            TUTOR_TTS_PATH, json=read_aloud(language="qaa-x-base56c")
        ),
        "read-aloud, own voice": await client.post(
            TUTOR_TTS_PATH, json=read_aloud(language="qab-x-own56c")
        ),
        "read-aloud, no own voice": await client.post(
            TUTOR_TTS_PATH, json=read_aloud(language="qac-x-none56c")
        ),
        "refused: a language the agent lacks": await client.post(
            TUTOR_TTS_PATH, json=read_aloud(language="qzz-x-nobody")
        ),
        "refused: no language code": await client.post(
            TUTOR_TTS_PATH, json=read_aloud(language="not a code")
        ),
        "refused: a voice named by the browser": await client.post(
            TUTOR_TTS_PATH, json=read_aloud(voiceId="voice_own_marked_56c")
        ),
        "refused: an empty text": await client.post(TUTOR_TTS_PATH, json=read_aloud(" ")),
        "the instance": await client.get(INSTANCE_PATH),
    }
    konfiguriere(eingerichteter_pfad, tts__max_characters=5)
    answers["refused: a text too long"] = await client.post(TUTOR_TTS_PATH, json=read_aloud())
    konfiguriere(eingerichteter_pfad, tts__max_characters=1500)
    return {asked: answer.text for asked, answer in answers.items()}


class TestTheAgentsConfigurationStaysWithTheHost:
    """"Die Agentenkonfiguration erreicht den Browser nicht, insbesondere der
    Prompt nicht." (order 56c §1, Invarianten, quoted)

    Held as a property of the answers and not of a field name: **every** text of
    the agent's document and **every** member name of it is searched for in
    **every** answer a browser gets around a read-aloud. A voice id in the
    answer, a language list in a refusal, the prompt in an error — each turns
    this red, under whatever name.
    """

    async def test_no_text_and_no_member_of_the_document_is_in_any_client_answer(
        self,
        settings: Settings,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        document = marked_agent()
        texts, members = every_text_and_member_of(document)
        configure_tutor(eingerichteter_pfad)
        bodies: dict[str, str] = {}
        for label, voice in {
            "an agent that reads": FakeVoice(agent=document),
            "an agent that cannot be read": FakeVoice(
                agent=document,
                fail_agent=VoiceProviderError("upstream_error", upstream_status=500),
            ),
            "an agent without a voice": FakeVoice(agent=marked_agent() | {"conversation_config": {
                **document["conversation_config"],
                "tts": {**document["conversation_config"]["tts"], "voice_id": None},
            }}),
        }.items():
            async for _, client in built(settings, clock, SequenceIdFactory(), voice):
                answers = await every_client_answer(client, eingerichteter_pfad)
            bodies.update({f"{label} / {asked}": body for asked, body in answers.items()})

        # What is searched for is not nothing, and it is what the order names.
        assert len(texts) == 15 and len(members) >= 30 and len(bodies) == 36
        assert min(len(text) for text in texts) >= 6, sorted(texts, key=len)[:3]
        assert {
            FAKE_AGENT_PROMPT, FAKE_AGENT_FIRST_MESSAGE, FAKE_AGENT_NAME, FAKE_AGENT_TOOL_ID,
            "voice_base_marked_56c", "model_base_marked_56c", "voice_own_marked_56c",
            "model_own_marked_56c", "qaa-x-base56c", "qab-x-own56c", "qac-x-none56c",
        } <= texts | members  # fmt: skip
        # The run did what it claims: the read-alouds of the first agent spoke.
        assert sum('"audio"' in body for body in bodies.values()) == 4

        # The one exception, and it is Lino's decision of 2026-10-04 (order 54c):
        # the signed URL names the agent, because ElevenLabs issues it that way.
        signed = {asked for asked in bodies if asked.endswith("token, text")}
        assert len(signed) == 3
        leaked_texts = {
            asked: sorted(text for text in texts if text in body)
            for asked, body in bodies.items()
        }
        assert {asked: found for asked, found in leaked_texts.items() if found} == {
            "an agent that reads / token, text": [TEST_AGENT_ID],
            "an agent that cannot be read / token, text": [TEST_AGENT_ID],
            "an agent without a voice / token, text": [TEST_AGENT_ID],
        }
        leaked_members = {
            asked: sorted(members & members_of_a_body(body)) for asked, body in bodies.items()
        }
        assert {asked: found for asked, found in leaked_members.items() if found} == {}

    def test_the_search_finds_what_it_looks_for(self) -> None:
        """The positive probe: a voice id as a value and a member of the
        document as a name are both found where they stand.
        """
        texts, members = every_text_and_member_of(marked_agent())
        planted = json.dumps({"mediaType": "audio/mpeg", "voice_id": "voice_own_marked_56c"})

        assert [text for text in texts if text in planted] == ["voice_own_marked_56c"]
        assert members & members_of_a_body(planted) == {"voice_id"}

    async def test_no_log_line_carries_the_agent_id_or_a_text_of_the_document(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
    ) -> None:
        """"Keine Agent-ID in einer Logzeile" — every record of three hosts, the
        start included: one that reads its agent, one that cannot, one whose
        agent has no voice; each also looked at through the console.
        """
        document = marked_agent()
        texts, _ = every_text_and_member_of(document)
        configure_tutor(eingerichteter_pfad)
        statuses: list[int] = []
        with every_log_line() as lines:
            settings = admin_settings(
                eingerichteter_pfad, elevenlabs_api_key=SecretStr(TEST_ELEVENLABS_KEY)
            )
            for voice in (
                FakeVoice(agent=document),
                FakeVoice(fail_agent=VoiceProviderError("upstream_error", upstream_status=404)),
                FakeVoice(agent=agent_document(base_voice=None)),
            ):
                async for app, client in built(settings, clock, SequenceIdFactory(), voice):
                    for language in ("qab-x-own56c", "qzz-x-nobody"):
                        statuses.append(
                            (
                                await client.post(
                                    TUTOR_TTS_PATH, json=read_aloud(language=language)
                                )
                            ).status_code
                        )
                    async with admin_door(app) as door:
                        statuses.append(
                            (await door.get(KEYS_PATH, headers=key_headers())).status_code
                        )

        assert statuses == [200, 422, 200, 503, 503, 200, 503, 503, 200]
        assert len(lines) >= 40, "a search over no lines finds nothing"
        # The reads were logged — as an event with a reason, which is all a line may say.
        reads = [line for line in lines if AGENT_VOICES_EVENT in line]
        assert len(reads) >= 5
        assert not [line for line in lines if TEST_AGENT_ID in line]
        assert not [line for line in lines for text in texts if text in line]
        assert not [line for line in lines if TEXT_TO_READ in line]


class TestTheRealShellInsideTheHost:
    """The whole way once with the real `ElevenLabsVoice` over a real socket —
    against a local server, never ElevenLabs.

    Why it is here and not only in `tests/oracle/test_elevenlabs_transport.py`:
    for this call the agent id is **a segment of the address**, and `httpx`
    writes the address of every request into a log line of its own. That no
    such line exists is a property of the built host (`configure_logging()`
    quietens the library), so it is shown on a built host.
    """

    async def test_the_agent_is_asked_by_its_address_and_no_log_line_carries_it(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock
    ) -> None:
        configure_tutor(eingerichteter_pfad)
        document = json.dumps(five_languages()).encode()
        audio = b"ID3-audio-of-the-local-server"
        async with LokalerMessagesServer(
            Antwortplan(body=document),
            Antwortplan(body=audio, headers={"content-type": "audio/mpeg"}),
        ) as server:
            real = ElevenLabsVoice(
                api_key=SecretStr(TEST_ELEVENLABS_KEY),
                transport=HttpxTransport(),
                base_url=server.url,
            )
            with every_log_line() as lines:
                settings = admin_settings(eingerichteter_pfad)
                async for app, client in built(settings, clock, SequenceIdFactory(), real):
                    answer = await client.post(TUTOR_TTS_PATH, json=read_aloud(language="de"))
                    shown = await console_voices(app)
                    library_level = logging.getLogger("httpx").getEffectiveLevel()
            await real.aclose()

        assert answer.status_code == 200, answer.text
        assert base64.b64decode(answer.json()["audio"]) == audio
        # Two requests left the host: the agent, then the speech with the voice
        # and the model the agent has for `de`. The console's look asked nobody.
        assert [(request["method"], request["target"]) for request in server.anfragen] == [
            ("GET", f"/v1/convai/agents/{TEST_AGENT_ID}"),
            ("POST", f"/v1/text-to-speech/voice_de_56c?output_format={OUTPUT_FORMAT}"),
        ]
        assert json.loads(server.anfragen[1]["body"]) == {
            "text": TEXT_TO_READ,
            "model_id": "model_de_56c",
        }
        assert all(
            request["headers"][KEY_HEADER] == TEST_ELEVENLABS_KEY for request in server.anfragen
        )
        assert (shown["state"], len(shown["languages"])) == ("read", 5)

        assert len(lines) >= 10, "a search over no lines finds nothing"
        assert [line for line in lines if AGENT_VOICES_EVENT in line], "the read left no line"
        assert not [line for line in lines if TEST_AGENT_ID in line]
        assert not [line for line in lines if TEST_ELEVENLABS_KEY in line]
        assert not [line for line in lines if "voice_de_56c" in line or FAKE_AGENT_PROMPT in line]
        # The library that would have written the address is quiet in a built host.
        assert library_level >= logging.WARNING


# --- 6. The console shows it, and nothing is typed there ---------------------------------------


async def console_voices(app: Any) -> dict[str, Any]:
    async with admin_door(app) as door:
        answer = await door.get(KEYS_PATH, headers=key_headers())
    assert answer.status_code == 200, answer.text
    voices: dict[str, Any] = answer.json()["tutorAccess"]["voices"]
    return voices


class TestTheConsoleShowsTheVoices:
    async def test_per_language_voice_model_source_and_the_time_of_the_read(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        configure_tutor(eingerichteter_pfad)
        voice = FakeVoice(agent=five_languages())
        clock.advance(17)
        read_at = clock.now().isoformat()

        async for app, _ in built(admin_settings(eingerichteter_pfad), clock, id_factory, voice):
            voices = await console_voices(app)

        assert voices == {
            "state": "read",
            "missing": [],
            "reason": None,
            "upstreamStatus": None,
            "finding": None,
            "refreshRow": VOICE_REFRESH_ROW,
            "refreshSeconds": 300,
            "takesEffect": "per_request",
            "readAt": read_at,
            "baseLanguage": "en",
            "languages": [
                {
                    "language": "en",
                    "voiceId": TEST_VOICE_ID,
                    "modelId": TEST_MODEL_ID,
                    "source": "base_voice",
                    "ownVoice": True,
                    "baseLanguage": True,
                },
                {
                    "language": "de",
                    "voiceId": "voice_de_56c",
                    "modelId": "model_de_56c",
                    "source": "language_preset",
                    "ownVoice": True,
                    "baseLanguage": False,
                },
                {
                    "language": "fr",
                    "voiceId": "voice_fr_56c",
                    "modelId": TEST_MODEL_ID,
                    "source": "language_preset",
                    "ownVoice": True,
                    "baseLanguage": False,
                },
                {
                    "language": "it",
                    "voiceId": TEST_VOICE_ID,
                    "modelId": TEST_MODEL_ID,
                    "source": "base_voice",
                    "ownVoice": False,
                    "baseLanguage": False,
                },
                {
                    "language": "tlh",
                    "voiceId": "voice_tlh_56c",
                    "modelId": TEST_MODEL_ID,
                    "source": "language_preset",
                    "ownVoice": True,
                    "baseLanguage": False,
                },
            ],
        }
        assert voice.agent_calls == [TEST_AGENT_ID]

    async def test_the_hint_is_the_language_without_a_voice_of_its_own(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        """„de: keine eigene Stimme beim Agenten“ — the state of Lino's agent on
        the day the order was written: `de` as a preset without a voice.
        """
        configure_tutor(eingerichteter_pfad)
        voice = FakeVoice(agent=agent_document(presets={"de": None}))

        async for app, client in built(
            admin_settings(eingerichteter_pfad), clock, id_factory, voice
        ):
            voices = await console_voices(app)
            answer = await client.post(TUTOR_TTS_PATH, json=read_aloud(language="de"))

        assert [entry["language"] for entry in voices["languages"] if not entry["ownVoice"]] == [
            "de"
        ]
        # A hint and no refusal: "Die Route bricht dafür nicht ab."
        assert answer.status_code == 200
        assert spoken(voice) == [(TEST_VOICE_ID, TEST_MODEL_ID)]

    async def test_it_shows_what_the_read_aloud_remembers_and_when_it_was_read(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        """The same memory: looking at the console inside the period asks nobody,
        and the time it shows is the time of the read, not of the look.
        """
        configure_tutor(eingerichteter_pfad)
        voice = FakeVoice(agent=five_languages())

        async for app, client in built(
            admin_settings(eingerichteter_pfad), clock, id_factory, voice
        ):
            await client.post(TUTOR_TTS_PATH, json=read_aloud())
            read_at = clock.now().isoformat()
            clock.advance(120)
            first_look = await console_voices(app)
            clock.advance(180)
            voice.agent = agent_document()
            second_look = await console_voices(app)

        assert first_look["readAt"] == read_at
        assert len(first_look["languages"]) == 5
        # After the period the look reads the agent — reading only — and shows the change.
        assert second_look["readAt"] == clock.now().isoformat() != read_at
        assert [entry["language"] for entry in second_look["languages"]] == ["en"]
        assert voice.agent_calls == [TEST_AGENT_ID, TEST_AGENT_ID]

    async def test_what_is_missing_is_named_and_nobody_is_asked(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        voice = FakeVoice()
        settings = admin_settings(eingerichteter_pfad)

        async for app, _ in built(settings, clock, id_factory, voice):
            without_agent_id = await console_voices(app)
        configure_tutor(eingerichteter_pfad)
        async for app, _ in built(settings, clock, SequenceIdFactory(), None):
            without_key = await console_voices(app)

        assert (without_agent_id["state"], without_agent_id["missing"]) == (
            "not_configured",
            [AGENT_ID_ROW_NAME],
        )
        assert (without_key["state"], without_key["missing"]) == (
            "not_configured",
            [ELEVENLABS_KEY_NAME],
        )
        for voices in (without_agent_id, without_key):
            assert voices["languages"] == [] and voices["readAt"] is None
            assert voices["refreshSeconds"] == 300
        assert voice.agent_calls == []

    @pytest.mark.parametrize("case", sorted(AGENT_READ_FAILURES))
    async def test_a_failed_read_is_shown_with_its_reason(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        case: str,
    ) -> None:
        failure, _, details = AGENT_READ_FAILURES[case]
        configure_tutor(eingerichteter_pfad)

        async for app, _ in built(
            admin_settings(eingerichteter_pfad), clock, id_factory, FakeVoice(fail_agent=failure)
        ):
            voices = await console_voices(app)

        assert voices["state"] == "failed"
        assert voices["reason"] == details["reason"]
        assert voices["upstreamStatus"] == details.get("upstreamStatus")
        assert voices["languages"] == [] and voices["readAt"] is None

    @pytest.mark.parametrize("case", sorted(AGENTS_WITHOUT_A_VOICE))
    async def test_what_the_agents_document_lacks_is_named_to_the_operator(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        case: str,
    ) -> None:
        document, finding = AGENTS_WITHOUT_A_VOICE[case]
        configure_tutor(eingerichteter_pfad)

        async for app, _ in built(
            admin_settings(eingerichteter_pfad), clock, id_factory, FakeVoice(agent=document)
        ):
            voices = await console_voices(app)

        assert (voices["state"], voices["reason"], voices["finding"]) == (
            "failed",
            "upstream_malformed",
            finding,
        )
        assert voices["languages"] == []

    async def test_a_row_outside_its_range_is_said_and_not_hidden(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        configure_tutor(eingerichteter_pfad)
        voice = FakeVoice()

        async for app, _ in built(admin_settings(eingerichteter_pfad), clock, id_factory, voice):
            app.state.datenbank.ausfuehren(
                "UPDATE config SET value = ? WHERE key = ?", ("0", VOICE_REFRESH_ROW)
            )
            voices = await console_voices(app)

        assert voices["state"] == "row_unreadable"
        assert VOICE_REFRESH_ROW in voices["finding"]
        assert voices["languages"] == [] and voice.agent_calls == []

    async def test_the_console_gets_the_voices_and_not_the_agents_prompt(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        """Voice and model per language are what the order shows the operator.
        The rest of the document is not shown to him either: it is not kept.
        """
        configure_tutor(eingerichteter_pfad)
        voice = FakeVoice(agent=five_languages())

        async for app, _ in built(admin_settings(eingerichteter_pfad), clock, id_factory, voice):
            async with admin_door(app) as door:
                body = (await door.get(KEYS_PATH, headers=key_headers())).text

        assert "voice_de_56c" in body, "the search looks at an answer without voices"
        for text in (
            FAKE_AGENT_PROMPT,
            FAKE_AGENT_FIRST_MESSAGE,
            FAKE_AGENT_NAME,
            FAKE_AGENT_TOOL_ID,
        ):
            assert text not in body


class TestNothingIsTypedInTheConsole:
    """"In der Konsole wird keine Stimme getippt." (order 56c, quoted)"""

    async def test_the_rows_of_the_voice_cannot_be_set_any_more(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        configure_tutor(eingerichteter_pfad)
        answers: list[httpx.Response] = []

        async for app, _ in built(
            admin_settings(eingerichteter_pfad), clock, id_factory, FakeVoice()
        ):
            async with admin_door(app) as door:
                for key in ("tts.voice_id", "tts.model_id"):
                    for path in (CONFIGURATION_CHECK_PATH, CONFIGURATION_SET_PATH):
                        answers.append(
                            await door.post(
                                path,
                                json={"key": key, "value": "voice_typed"},
                                headers=key_headers(),
                            )
                        )
            stored = {
                str(row["key"])
                for row in app.state.datenbank.abfragen("SELECT key FROM config")
            }

        checks, sets = answers[0::2], answers[1::2]
        assert [answer.json()["accepted"] for answer in checks] == [False, False]
        assert [answer.status_code for answer in sets] == [422, 422]
        assert not {"tts.voice_id", "tts.model_id"} & stored
        assert "voice_typed" not in json.dumps(sorted(stored))

    async def test_the_period_is_the_one_thing_of_it_that_is_set_and_it_is_checked(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        configure_tutor(eingerichteter_pfad)
        verdicts: dict[str, bool] = {}

        async for app, _ in built(
            admin_settings(eingerichteter_pfad), clock, id_factory, FakeVoice()
        ):
            async with admin_door(app) as door:
                for value in ("0", "1", "300", "3600", "3601"):
                    answer = await door.post(
                        CONFIGURATION_CHECK_PATH,
                        json={"key": VOICE_REFRESH_ROW, "value": value},
                        headers=key_headers(),
                    )
                    verdicts[value] = answer.json()["accepted"]

        assert verdicts == {"0": False, "1": True, "300": True, "3600": True, "3601": False}

    def test_the_page_says_it_in_words(self) -> None:
        page = (BAUM / "app" / "admin" / "static" / "console.js").read_text(encoding="utf-8")

        missing = [sentence for sentence in CONSOLE_SENTENCES if sentence not in page]
        assert missing == []
        # No field for a voice: the box is built of text and a table.
        box = page[page.index("function readAloudVoices(") : page.index("function tutorAccessBox(")]
        assert len(box) > 1500
        assert "input" not in box and "apiPost" not in box and "button" not in box
