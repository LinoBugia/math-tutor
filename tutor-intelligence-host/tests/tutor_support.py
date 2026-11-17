"""Test support for the client flow of order 54 — the fake behind `TutorVoiceProvider`.

**No test calls ElevenLabs** (order 54 §3, §4). Every test that wants a token or
audio hands `FakeVoice` to `create_app(tutor_voice=…)`, exactly as the oracle
tests hand a scripted provider to the oracle module. The one test that drives
the real `httpx` shell does so against a local server of its own
(`tests/oracle/test_elevenlabs_transport.py`), and `tests/conftest.py` points
the real client's default address at a port where nothing answers.

The fake **echoes** what it was given: the audio it returns is a fixed prefix and
the text it received. That makes the text that would have gone to ElevenLabs
visible in the answer — which is what the tests of the formula preparation and
of Invariante S look at.

**Since order 56c the fake has an agent.** Voice and model of the read-aloud are
no rows any more: the host reads them from the agent's configuration, so the
fake answers `agent_configuration()` with a document of the shape ElevenLabs
answers `GET /v1/convai/agents/{id}` with (`agent_document()`). The document
carries a prompt, a first message and a tool id as well — texts that must never
reach a browser, searched for by `tests/integration/test_read_aloud_voice.py`.
"""

from __future__ import annotations

import copy
import pathlib
from collections.abc import Mapping
from typing import Any

from app.oracle.tutor_voice import VoiceProviderError
from tests.conftest import konfiguriere

#: A key of the right length and form — **never** a real one. Searched for in
#: every log line and body by `tests/integration/test_tutor_access.py`.
TEST_ELEVENLABS_KEY = "tstELEVEN54Kq8Wm3Zp6Vr1Yc9Hd2Lf5Ns7Tb4Gj0Xa"

#: The agent of the test instance, and the base voice and model **of that agent**
#: (until order 56c: of two rows).
TEST_AGENT_ID = "agent_test_54"
TEST_VOICE_ID = "voice_test_54"
TEST_MODEL_ID = "model_test_54"

#: The base language of the fake agent.
TEST_BASE_LANGUAGE = "en"

#: Texts of the fake agent's document that belong to the agent and to nobody
#: else — **never** real ones. The prompt first: it is what order 56c names.
FAKE_AGENT_PROMPT = "FAKE-AGENT-PROMPT-56C: you are a tutor and this text stays with ElevenLabs."
FAKE_AGENT_FIRST_MESSAGE = "FAKE-FIRST-MESSAGE-56C"
FAKE_AGENT_NAME = "Fake tutor agent 56c"
FAKE_AGENT_TOOL_ID = "tool_fake56c0001"

#: What the fake answers with.
FAKE_TOKEN = "FAKE-CONVERSATION-TOKEN-54"
FAKE_AUDIO_PREFIX = b"FAKE-MP3|"

#: The signature of the fake's signed URL (order 54c) — **never** a real one, of
#: the length of a token, and searched for in every log line by
#: `tests/integration/test_tutor_signed_url.py`, piece by piece.
FAKE_SIGNATURE = "cvtknFAKE54cQ8Wm3Zp6Vr1Yc9Hd2Lf5Ns7Tb4Gj0Xa"


def fake_signed_url(agent_id: str) -> str:
    """A signed URL **of the form ElevenLabs issues** — with the agent id in it.

    `wss://…/v1/convai/conversation?agent_id=…&conversation_signature=…`
    (ElevenLabs' documentation of signed URLs; the SDK builds the unsigned
    address of an agent with the same path). The fake follows that form on
    purpose: a fake URL without the agent id would make "the agent id never
    reaches the browser" look true where it is not (order 54c, Lino's decision
    of 2026-10-04).
    """
    return (
        "wss://api.elevenlabs.io/v1/convai/conversation"
        f"?agent_id={agent_id}&conversation_signature={FAKE_SIGNATURE}"
    )


def agent_document(
    *,
    agent_id: str = TEST_AGENT_ID,
    base_language: str = TEST_BASE_LANGUAGE,
    base_voice: str | None = TEST_VOICE_ID,
    base_model: str | None = TEST_MODEL_ID,
    presets: Mapping[str, Mapping[str, str | None] | None] | None = None,
) -> dict[str, Any]:
    """An agent's configuration **in the shape ElevenLabs answers with**.

    The shape is the one read from the agent of Lino's instance on 2026-10-09
    (order 56c, one GET, reading only): the members the host takes — base
    language, base voice and model, the presets — and around them what it must
    leave alone: a prompt, a first message, a tool id, settings of the voice.
    **Every text of it is one no answer of the host carries by chance** — the
    settings read `fake-…-56c` where ElevenLabs writes `high` or `turn` —, so
    that a search for the document's texts in an answer finds only a leak.

    `presets` maps a further language to the `voice_id` and `model_id` of its
    `overrides.tts`; a member left out is written as `null`, as ElevenLabs does.
    `None` for a language is a preset whose `overrides.tts` is `null` — a
    language without a voice of its own.
    """
    language_presets: dict[str, Any] = {}
    for language, override in (presets or {}).items():
        language_presets[language] = {
            "overrides": {
                "asr": None,
                "turn": None,
                "tts": None
                if override is None
                else {
                    "model_id": override.get("model_id"),
                    "voice_id": override.get("voice_id"),
                    "supported_voices": None,
                    "stability": None,
                    "speed": None,
                    "similarity_boost": None,
                    "pronunciation_dictionary_locators": None,
                },
                "conversation": None,
                "agent": None,
            },
            "first_message_translation": None,
            "soft_timeout_translation": None,
        }
    return {
        "agent_id": agent_id,
        "name": FAKE_AGENT_NAME,
        "conversation_config": {
            "asr": {"quality": "fake-quality-56c", "provider": "fake-asr-56c", "keywords": []},
            "turn": {"turn_timeout": 7.0, "mode": "fake-turn-mode-56c"},
            "tts": {
                "model_id": base_model,
                "voice_id": base_voice,
                "supported_voices": [],
                "agent_output_audio_format": "fake_pcm_56c",
                "optimize_streaming_latency": 3,
                "stability": 0.5,
                "speed": 1.0,
                "similarity_boost": 0.75,
            },
            "conversation": {"text_only": False, "max_duration_seconds": 600},
            "language_presets": language_presets,
            "agent": {
                "first_message": FAKE_AGENT_FIRST_MESSAGE,
                "language": base_language,
                "prompt": {
                    "prompt": FAKE_AGENT_PROMPT,
                    "llm": "fake-llm-56c",
                    "tool_ids": [FAKE_AGENT_TOOL_ID],
                },
            },
        },
        "metadata": {"created_at_unix_secs": 1790000000},
        "platform_settings": {"overrides": {"conversation_config_override": {}}},
        "tags": [],
    }


class FakeVoice:
    """`TutorVoiceProvider` without a network — it records every call and echoes.

    `agent` is the document `agent_configuration()` answers with — by default an
    agent with a base language, a base voice and a base model and no further
    language. Set `voice.agent = …` to change it under a running host: the next
    **read** returns the new one, which is what a change on the ElevenLabs side
    is. `fail` fails every call; `fail_agent` only the read of the agent.
    """

    def __init__(
        self,
        *,
        token: str = FAKE_TOKEN,
        signed_url: str | None = None,
        fail: VoiceProviderError | None = None,
        agent: object = None,
        fail_agent: VoiceProviderError | None = None,
    ) -> None:
        self._token = token
        #: `None`: the URL ElevenLabs would issue for the agent asked for.
        self._signed_url = signed_url
        self._fail = fail
        self.agent: object = agent_document() if agent is None else agent
        self.fail_agent = fail_agent
        #: The agent id of every token call, in order.
        self.token_calls: list[str] = []
        #: The agent id of every signed-URL call, in order.
        self.signed_url_calls: list[str] = []
        #: The agent id of every read of the agent's configuration, in order.
        self.agent_calls: list[str] = []
        #: `(text, voice_id, model_id)` of every speech call, in order.
        self.speech_calls: list[tuple[str, str, str]] = []
        self.closed = False

    async def conversation_token(self, *, agent_id: str) -> str:
        self.token_calls.append(agent_id)
        if self._fail is not None:
            raise self._fail
        return self._token

    async def signed_url(self, *, agent_id: str) -> str:
        self.signed_url_calls.append(agent_id)
        if self._fail is not None:
            raise self._fail
        return fake_signed_url(agent_id) if self._signed_url is None else self._signed_url

    async def agent_configuration(self, *, agent_id: str) -> object:
        self.agent_calls.append(agent_id)
        failure = self._fail or self.fail_agent
        if failure is not None:
            raise failure
        # A copy: what the host does with the document must not change the fake's.
        return copy.deepcopy(self.agent)

    async def speech(self, *, text: str, voice_id: str, model_id: str) -> bytes:
        self.speech_calls.append((text, voice_id, model_id))
        if self._fail is not None:
            raise self._fail
        return FAKE_AUDIO_PREFIX + text.encode("utf-8")

    async def aclose(self) -> None:
        self.closed = True


def configure_tutor(path: pathlib.Path, **rows: Any) -> None:
    """Sets the tutor's rows of a prepared database — the agent id by default.

    Voice and model are no rows since order 56c: they are the fake agent's
    (`FakeVoice.agent`). Keyword names use `__` for the dot of a key
    (`tts__max_characters=20`), as `tests.conftest.konfiguriere` does. Pass
    `elevenlabs__agent_id=""` to take the default out again.
    """
    values: dict[str, Any] = {"elevenlabs__agent_id": TEST_AGENT_ID, **rows}
    konfiguriere(path, **values)


__all__ = [
    "FAKE_AGENT_FIRST_MESSAGE",
    "FAKE_AGENT_NAME",
    "FAKE_AGENT_PROMPT",
    "FAKE_AGENT_TOOL_ID",
    "FAKE_AUDIO_PREFIX",
    "FAKE_SIGNATURE",
    "FAKE_TOKEN",
    "TEST_AGENT_ID",
    "TEST_BASE_LANGUAGE",
    "TEST_ELEVENLABS_KEY",
    "TEST_MODEL_ID",
    "TEST_VOICE_ID",
    "FakeVoice",
    "agent_document",
    "configure_tutor",
    "fake_signed_url",
]
