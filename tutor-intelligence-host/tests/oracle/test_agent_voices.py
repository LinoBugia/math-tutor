"""**One voice per language, read from the agent's document** — order 56c §1.

> - **Sprachen = die des Agenten:** die Grundsprache plus jeder Schlüssel in
>   `language_presets`. Keine eigene Sprachliste im Host für das Vorlesen.
> - **Stimme je Sprache:** Grundsprache: `conversation_config.tts.voice_id` und
>   `.model_id`. Weitere Sprache: `language_presets.<lang>.overrides.tts.voice_id`;
>   das Modell aus der Vorgabe, wenn dort eines steht, sonst das der Grundstimme.
>   **Hat eine Sprache keine eigene Stimme**, spricht die Grundstimme […].
>
> — order 56c §1, quoted, not translated

The two parts of `app/oracle/agent_voices.py`, without a host around them:

1. **`read_agent_voices()`** — what it takes from a document, field by field,
   and what it refuses. The documents are built by `tests/tutor_support
   .agent_document()` in the shape ElevenLabs answered with on 2026-10-09.
2. **`VoiceMemory`** — one read, for a while: what ends what is remembered.

How the routes use both is held in `tests/integration/test_read_aloud_voice.py`.
"""

from __future__ import annotations

import asyncio
import copy
import json
import random
import string
from datetime import timedelta
from typing import Any

import pytest

from app.core.ids import FixedClock
from app.oracle import agent_voices
from app.oracle.agent_voices import (
    BASE_VOICE,
    LANGUAGE_PRESET,
    AgentDocumentError,
    AgentVoices,
    LanguageVoice,
    VoiceMemory,
    read_agent_voices,
)
from tests.tutor_support import (
    FAKE_AGENT_FIRST_MESSAGE,
    FAKE_AGENT_PROMPT,
    FAKE_AGENT_TOOL_ID,
    TEST_MODEL_ID,
    TEST_VOICE_ID,
    agent_document,
)

#: The `overrides.tts` of a preset for a language **without a voice of its own**
#: — the ways "nothing stands there" can look in the member itself. The levels
#: above it (`overrides`, the preset) are driven in a test of their own.
PRESETS_WITHOUT_A_VOICE: dict[str, Any] = {
    "tts is null": None,
    "voice_id is null": {"voice_id": None, "model_id": None},
    "voice_id is empty": {"voice_id": "", "model_id": None},
}

#: Documents the host refuses as a whole, and the code it refuses them with.
REFUSED_DOCUMENTS: dict[str, tuple[Any, str]] = {
    "not an object": (["conversation_config"], agent_voices.NO_OBJECT),
    "a string": (FAKE_AGENT_PROMPT, agent_voices.NO_OBJECT),
    "no conversation_config": ({"agent_id": "a"}, agent_voices.NO_BASE_LANGUAGE),
    "no base language": (agent_document(base_language=""), agent_voices.NO_BASE_LANGUAGE),
    "a blank base language": (agent_document(base_language="  "), agent_voices.NO_BASE_LANGUAGE),
    "no base voice": (agent_document(base_voice=None), agent_voices.NO_BASE_VOICE),
    "an empty base voice": (agent_document(base_voice=""), agent_voices.NO_BASE_VOICE),
    "no base model": (agent_document(base_model=None), agent_voices.NO_BASE_MODEL),
    "a base voice with a slash": (
        agent_document(base_voice="voice/../other"),
        agent_voices.ID_OUT_OF_FRAME,
    ),
    "a base voice with a blank": (
        agent_document(base_voice="voice id"),
        agent_voices.ID_OUT_OF_FRAME,
    ),
    "a base model with a query": (
        agent_document(base_model="model?x=1"),
        agent_voices.ID_OUT_OF_FRAME,
    ),
    "a base voice that is too long": (
        agent_document(base_voice="v" * (agent_voices.MAX_ID_LENGTH + 1)),
        agent_voices.ID_OUT_OF_FRAME,
    ),
    "a preset voice that is a number": (
        agent_document(presets={"de": {"voice_id": 7}}),  # type: ignore[dict-item]  # a number
        agent_voices.ID_OUT_OF_FRAME,
    ),
    "a preset voice outside the frame": (
        agent_document(presets={"de": {"voice_id": "voice\nid"}}),
        agent_voices.ID_OUT_OF_FRAME,
    ),
    "a preset model outside the frame": (
        agent_document(presets={"de": {"voice_id": "voice_de", "model_id": "model id"}}),
        agent_voices.ID_OUT_OF_FRAME,
    ),
}

#: How many made-up languages the property below drives.
MADE_UP_LANGUAGES = 40


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(PRESETS_WITHOUT_A_VOICE) == 3
    assert len(REFUSED_DOCUMENTS) == 15
    assert len({code for _, code in REFUSED_DOCUMENTS.values()}) == 5


def with_presets_member(value: Any) -> dict[str, Any]:
    """A document whose `language_presets` is exactly `value`."""
    document = agent_document()
    document["conversation_config"]["language_presets"] = value
    return document


def made_up_language(rng: random.Random) -> str:
    """A language code no list of anybody's knows — letters, then `-x-` and a tail."""
    head = "".join(rng.choice(string.ascii_lowercase) for _ in range(rng.choice((2, 3))))
    tail = "".join(rng.choice(string.ascii_lowercase + string.digits) for _ in range(6))
    return f"{head}-x-{tail}"


# --- 1. What is taken from the document ----------------------------------------------------


class TestTheBaseLanguage:
    def test_it_speaks_with_the_base_voice_and_the_base_model(self) -> None:
        voices = read_agent_voices(agent_document())

        assert voices == AgentVoices(
            base_language="en",
            voices=(
                LanguageVoice(
                    language="en",
                    voice_id=TEST_VOICE_ID,
                    model_id=TEST_MODEL_ID,
                    source=BASE_VOICE,
                    own_voice=True,
                ),
            ),
        )

    def test_a_request_without_a_language_gets_it(self) -> None:
        voices = read_agent_voices(agent_document(base_language="de", presets={"en": None}))

        assert voices.for_language(None) == voices.for_language("de")
        assert voices.for_language(None) is voices.voices[0]
        assert voices.voices[0].language == "de"

    def test_a_preset_under_the_base_languages_own_key_is_not_applied(self) -> None:
        document = agent_document(
            presets={"en": {"voice_id": "voice_other", "model_id": "model_other"}}
        )

        voices = read_agent_voices(document)

        assert [voice.language for voice in voices.voices] == ["en"]
        assert voices.for_language("en") == voices.for_language(None)
        assert voices.voices[0].voice_id == TEST_VOICE_ID


class TestAFurtherLanguage:
    def test_a_preset_with_a_voice_and_a_model_speaks_with_both(self) -> None:
        voices = read_agent_voices(
            agent_document(presets={"de": {"voice_id": "voice_de", "model_id": "model_de"}})
        )

        assert voices.for_language("de") == LanguageVoice(
            language="de",
            voice_id="voice_de",
            model_id="model_de",
            source=LANGUAGE_PRESET,
            own_voice=True,
        )
        # The base language is not touched by the preset.
        assert voices.for_language("en") == voices.voices[0]
        assert (voices.voices[0].voice_id, voices.voices[0].model_id) == (
            TEST_VOICE_ID,
            TEST_MODEL_ID,
        )

    def test_a_preset_with_a_voice_only_takes_the_model_of_the_base_voice(self) -> None:
        """The shape of Lino's agent on 2026-10-09: `de` with a voice and
        `"model_id": null`.
        """
        voices = read_agent_voices(agent_document(presets={"de": {"voice_id": "voice_de"}}))

        assert voices.for_language("de") == LanguageVoice(
            language="de",
            voice_id="voice_de",
            model_id=TEST_MODEL_ID,
            source=LANGUAGE_PRESET,
            own_voice=True,
        )

    @pytest.mark.parametrize("shape", sorted(PRESETS_WITHOUT_A_VOICE))
    def test_a_language_without_a_voice_of_its_own_is_spoken_by_the_base_voice(
        self, shape: str
    ) -> None:
        voices = read_agent_voices(agent_document(presets={"de": PRESETS_WITHOUT_A_VOICE[shape]}))

        assert voices.for_language("de") == LanguageVoice(
            language="de",
            voice_id=TEST_VOICE_ID,
            model_id=TEST_MODEL_ID,
            source=BASE_VOICE,
            own_voice=False,
        )

    def test_a_preset_that_is_missing_below_the_language_is_no_voice_either(self) -> None:
        """Every level below a preset may be missing: `null`, an empty object,
        `overrides` without `tts`.
        """
        document = with_presets_member(
            {"de": None, "fr": {}, "it": {"overrides": None}, "es": {"overrides": {}}}
        )

        voices = read_agent_voices(document)

        assert [voice.language for voice in voices.voices] == ["en", "de", "fr", "it", "es"]
        assert [voice.own_voice for voice in voices.voices] == [True, False, False, False, False]
        assert {voice.voice_id for voice in voices.voices} == {TEST_VOICE_ID}

    def test_a_preset_with_a_model_only_keeps_the_base_voice_and_takes_the_model(self) -> None:
        voices = read_agent_voices(agent_document(presets={"de": {"model_id": "model_de"}}))

        assert voices.for_language("de") == LanguageVoice(
            language="de",
            voice_id=TEST_VOICE_ID,
            model_id="model_de",
            source=BASE_VOICE,
            own_voice=False,
        )

    def test_the_languages_stand_in_the_documents_order_the_base_language_first(self) -> None:
        document = agent_document(
            presets={"pt-br": {"voice_id": "voice_pt"}, "de": None, "zh": {"voice_id": "voice_zh"}}
        )

        voices = read_agent_voices(document)

        assert [voice.language for voice in voices.voices] == ["en", "pt-br", "de", "zh"]

    def test_no_presets_at_all_is_an_agent_with_one_language(self) -> None:
        for absent in (None, {}):
            voices = read_agent_voices(with_presets_member(absent))
            assert [voice.language for voice in voices.voices] == ["en"]
        without_the_member = agent_document()
        del without_the_member["conversation_config"]["language_presets"]
        assert len(read_agent_voices(without_the_member).voices) == 1


class TestTheLanguagesAreTheAgents:
    """"Keine eigene Sprachliste im Host" — a language exists because the agent
    has it, and for no other reason.
    """

    def test_a_third_language_that_stands_only_in_the_document_is_spoken(self) -> None:
        """"eine dritte Sprache, die nur in der Fake-Konfiguration steht,
        funktioniert ohne Codeänderung" (order 56c, Nachweis, quoted). Klingon:
        no code of this tree names it.
        """
        voices = read_agent_voices(
            agent_document(
                presets={"de": {"voice_id": "voice_de"}, "tlh": {"voice_id": "voice_tlh"}}
            )
        )

        assert voices.for_language("tlh") == LanguageVoice(
            language="tlh",
            voice_id="voice_tlh",
            model_id=TEST_MODEL_ID,
            source=LANGUAGE_PRESET,
            own_voice=True,
        )

    def test_every_made_up_language_of_a_document_is_a_language(self) -> None:
        """The property behind the example: whatever keys the presets carry, each
        is a language with the voice that stands there — as base language too.
        """
        rng = random.Random(56)  # noqa: S311 - made-up names, no secret
        languages = sorted({made_up_language(rng) for _ in range(MADE_UP_LANGUAGES)})
        assert len(languages) >= MADE_UP_LANGUAGES - 2
        base, further = languages[0], languages[1:]

        voices = read_agent_voices(
            agent_document(
                base_language=base,
                presets={
                    language: {"voice_id": f"voice_{index}"}
                    for index, language in enumerate(further)
                },
            )
        )

        assert voices.base_language == base
        assert [voice.language for voice in voices.voices] == [base, *further]
        for index, language in enumerate(further):
            found = voices.for_language(language)
            assert found is not None and found.voice_id == f"voice_{index}"

    def test_a_language_the_agent_does_not_have_has_no_voice(self) -> None:
        voices = read_agent_voices(agent_document(presets={"de": {"voice_id": "voice_de"}}))

        assert voices.for_language("fr") is None
        # Compared as written — the agent's keys are what a session is set to.
        assert voices.for_language("DE") is None
        assert voices.for_language("de-DE") is None
        assert voices.for_language("") is None


# --- 2. What is refused, and what is never taken ---------------------------------------------


class TestADocumentThatDoesNotCarryAVoice:
    @pytest.mark.parametrize("case", sorted(REFUSED_DOCUMENTS))
    def test_it_is_refused_as_a_whole_with_a_code(self, case: str) -> None:
        document, code = REFUSED_DOCUMENTS[case]

        with pytest.raises(AgentDocumentError) as refusal:
            read_agent_voices(document)

        assert refusal.value.finding == code
        # A code and nothing of the document: the exception travels into logs.
        assert str(refusal.value) == code
        assert FAKE_AGENT_PROMPT not in repr(refusal.value)

    def test_presets_that_are_no_object_are_refused(self) -> None:
        for broken in (["de"], "de", 7):
            with pytest.raises(AgentDocumentError) as refusal:
                read_agent_voices(with_presets_member(broken))
            assert refusal.value.finding == agent_voices.PRESETS_UNREADABLE

    def test_a_blank_language_key_is_refused(self) -> None:
        with pytest.raises(AgentDocumentError) as refusal:
            read_agent_voices(with_presets_member({" ": None}))

        assert refusal.value.finding == agent_voices.PRESETS_UNREADABLE

    def test_no_voice_is_made_up_where_the_base_voice_is_missing(self) -> None:
        """Not even for a language that has a voice of its own: a document
        without a base voice is not an agent the read-aloud speaks for.
        """
        document = agent_document(base_voice=None, presets={"de": {"voice_id": "voice_de"}})

        with pytest.raises(AgentDocumentError):
            read_agent_voices(document)


class TestNothingElseOfTheDocumentIsTaken:
    def test_the_result_carries_languages_voices_and_models_and_nothing_else(self) -> None:
        document = agent_document(
            presets={"de": {"voice_id": "voice_de", "model_id": "model_de"}, "fr": None}
        )

        voices = read_agent_voices(document)

        carried = {
            text
            for voice in voices.voices
            for text in (voice.language, voice.voice_id, voice.model_id, voice.source)
        } | {voices.base_language}
        assert carried == {
            "en", "de", "fr", TEST_VOICE_ID, TEST_MODEL_ID, "voice_de", "model_de",
            BASE_VOICE, LANGUAGE_PRESET,
        }  # fmt: skip
        for text in (FAKE_AGENT_PROMPT, FAKE_AGENT_FIRST_MESSAGE, FAKE_AGENT_TOOL_ID):
            assert text in json.dumps(document), "the document does not carry what is searched for"
            assert text not in repr(voices)

    def test_the_document_is_not_changed_by_being_read(self) -> None:
        document = agent_document(presets={"de": {"voice_id": "voice_de"}, "fr": None})
        before = copy.deepcopy(document)

        read_agent_voices(document)

        assert document == before


# --- 3. What is remembered, and for how long ---------------------------------------------------


class Agent:
    """A stand-in for the read of an agent: counts, answers, can fail and can wait."""

    def __init__(self) -> None:
        self.voice = "voice_first"
        self.reads = 0
        self.failure: Exception | None = None
        self.gate: asyncio.Event | None = None

    async def read(self) -> AgentVoices:
        self.reads += 1
        if self.gate is not None:
            await self.gate.wait()
        if self.failure is not None:
            raise self.failure
        return read_agent_voices(agent_document(base_voice=self.voice))


async def spoken_voice(
    memory: VoiceMemory, agent: Agent, *, agent_id: str = "agent_a", refresh_seconds: float = 300
) -> str:
    reading = await memory.reading(
        agent_id=agent_id, refresh_seconds=refresh_seconds, read=agent.read
    )
    return reading.voices.voices[0].voice_id


class TestWhatIsRemembered:
    async def test_a_second_call_inside_the_period_asks_nobody(self) -> None:
        clock, agent = FixedClock(), Agent()
        memory = VoiceMemory(clock=clock)

        first = await spoken_voice(memory, agent)
        clock.advance(299)
        agent.voice = "voice_changed"
        second = await spoken_voice(memory, agent)

        assert (first, second, agent.reads) == ("voice_first", "voice_first", 1)

    async def test_after_the_period_the_agent_is_read_again(self) -> None:
        """"So greift eine Änderung auf der ElevenLabs-Seite ohne Neustart."
        A memory without a period would speak `voice_first` for ever.
        """
        clock, agent = FixedClock(), Agent()
        memory = VoiceMemory(clock=clock)

        await spoken_voice(memory, agent)
        agent.voice = "voice_changed"
        clock.advance(300)
        at_the_period = await spoken_voice(memory, agent)

        assert (at_the_period, agent.reads) == ("voice_changed", 2)

    async def test_the_period_is_asked_at_every_call(self) -> None:
        """A row lowered in the console applies to what is remembered already."""
        clock, agent = FixedClock(), Agent()
        memory = VoiceMemory(clock=clock)

        await spoken_voice(memory, agent, refresh_seconds=3600)
        agent.voice = "voice_changed"
        clock.advance(20)
        still = await spoken_voice(memory, agent, refresh_seconds=3600)
        lowered = await spoken_voice(memory, agent, refresh_seconds=10)

        assert (still, lowered, agent.reads) == ("voice_first", "voice_changed", 2)

    async def test_another_agent_is_read_at_once(self) -> None:
        """"neu gelesen, wenn sich `elevenlabs.agent_id` ändert" — and what was
        remembered of the first agent is not kept for its return either.
        """
        clock, agent = FixedClock(), Agent()
        memory = VoiceMemory(clock=clock)

        await spoken_voice(memory, agent, agent_id="agent_a")
        agent.voice = "voice_of_b"
        other = await spoken_voice(memory, agent, agent_id="agent_b")
        agent.voice = "voice_of_a_again"
        back = await spoken_voice(memory, agent, agent_id="agent_a")

        assert (other, back, agent.reads) == ("voice_of_b", "voice_of_a_again", 3)

    async def test_the_reading_is_stamped_with_the_hosts_clock(self) -> None:
        clock, agent = FixedClock(), Agent()
        memory = VoiceMemory(clock=clock)
        started = clock.now()
        clock.advance(42)

        reading = await memory.reading(agent_id="agent_a", refresh_seconds=300, read=agent.read)

        assert reading.read_at == started + timedelta(seconds=42)

    async def test_a_clock_set_back_does_not_keep_a_voice_for_ever(self) -> None:
        clock, agent = FixedClock(), Agent()
        memory = VoiceMemory(clock=clock)

        await spoken_voice(memory, agent)
        agent.voice = "voice_changed"
        clock.advance(-3600)
        after = await spoken_voice(memory, agent)

        assert (after, agent.reads) == ("voice_changed", 2)


class TestAReadThatFails:
    async def test_the_caller_gets_the_failure_and_the_next_call_reads_again(self) -> None:
        clock, agent = FixedClock(), Agent()
        memory = VoiceMemory(clock=clock)
        agent.failure = RuntimeError("the read failed")

        with pytest.raises(RuntimeError):
            await spoken_voice(memory, agent)
        agent.failure = None
        recovered = await spoken_voice(memory, agent)

        assert (recovered, agent.reads) == ("voice_first", 2)

    async def test_nothing_older_is_served_in_its_place(self) -> None:
        """"Scheitert das Lesen, antwortet die Route mit einem benannten Fehler
        und erfindet keine Stimme" — a voice that is too old is not served as if
        it were read.
        """
        clock, agent = FixedClock(), Agent()
        memory = VoiceMemory(clock=clock)

        await spoken_voice(memory, agent)
        clock.advance(300)
        agent.failure = RuntimeError("the read failed")
        with pytest.raises(RuntimeError):
            await spoken_voice(memory, agent)
        # Also not at once afterwards, inside what would have been a new period.
        with pytest.raises(RuntimeError):
            await spoken_voice(memory, agent)

        assert agent.reads == 3

    async def test_a_failure_for_another_agent_does_not_leave_the_first_ones_voice(self) -> None:
        clock, agent = FixedClock(), Agent()
        memory = VoiceMemory(clock=clock)

        await spoken_voice(memory, agent, agent_id="agent_a")
        agent.failure = RuntimeError("the read failed")
        with pytest.raises(RuntimeError):
            await spoken_voice(memory, agent, agent_id="agent_b")
        agent.failure = None
        agent.voice = "voice_read_anew"
        back = await spoken_voice(memory, agent, agent_id="agent_a")

        assert (back, agent.reads) == ("voice_read_anew", 3)


class TestOneReadAtATime:
    async def test_callers_that_arrive_during_a_read_take_what_it_gave(self) -> None:
        clock, agent = FixedClock(), Agent()
        memory = VoiceMemory(clock=clock)
        agent.gate = asyncio.Event()

        waiting = [asyncio.create_task(spoken_voice(memory, agent)) for _ in range(5)]
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        agent.gate.set()
        spoken = await asyncio.gather(*waiting)

        assert spoken == ["voice_first"] * 5
        assert agent.reads == 1
