"""**The read-aloud voice comes from the agent** — one voice per language (order 56c).

> Der Agent wird **nur auf der ElevenLabs-Seite** eingerichtet, der Host zieht
> alles von dort. **Eine Stimme je Sprache** (Linos Architekturentscheidung
> 2026-10-05): Der Vorleseknopf spricht in der Sitzungssprache mit genau der
> Stimme und dem Modell, die der Agent für diese Sprache hat. In der Konsole
> wird keine Stimme getippt. Eine neue Sprache entsteht, indem Lino beim Agenten
> eine Sprachvorgabe mit Stimme anlegt; im Host ändert sich dafür kein Code.
>
> — order 56c, "Die eine Zusicherung", quoted, not translated

Until order 56c the read-aloud took voice and model from two `config` rows,
`tts.voice_id` and `tts.model_id`. One value for all languages does not fit "one
voice per language", and the agent has both already. The rows are gone
(migration step 11); this file is what stands in their place.

## Two parts, and neither knows HTTP or a table

1. **`read_agent_voices()`** — a pure function over the document ElevenLabs
   answers `GET /v1/convai/agents/{agent_id}` with. It takes four places of it
   and nothing else:

   ```text
   conversation_config.agent.language                          the base language
   conversation_config.tts.voice_id / .model_id                the base voice and its model
   conversation_config.language_presets.<lang>.overrides.tts
       .voice_id                                               the voice of a further language
       .model_id                                               its model, where one stands there
   ```

   Read on 2026-10-09 from the agent of Lino's instance, once and reading only:
   the base language `en` with a voice and a model, one preset `de` whose
   `overrides.tts` carries a `voice_id` and `"model_id": null`. Every other
   member of `overrides` was `null` there, so every level below a preset is
   read as "may be missing".

2. **`VoiceMemory`** — what the host remembers of one read, and for how long.

## The languages are the agent's — there is no list here

The base language plus every key of `language_presets`, in the document's
order. No constant of this file, of the host or of the client tree names a
language: a third language that stands only in the agent's document is spoken
without a change of code (`tests/oracle/test_agent_voices.py` drives one).

## The rule, field by field

A further language takes from its preset what stands there and from the base
voice what does not — the way an override works:

| The preset carries | Voice | Model | `source` | `own_voice` |
|---|---|---|---|---|
| a voice and a model | the preset's | the preset's | `language_preset` | yes |
| a voice only | the preset's | the base model | `language_preset` | yes |
| no voice | the base voice | the preset's, else the base model | `base_voice` | **no** |

**A language without a voice of its own is spoken by the base voice, and that
is not an error** — the route answers, and the console says it as a hint
("de: keine eigene Stimme beim Agenten", order 56c §1).

**The base language is the base voice.** A preset filed under the base
language's own key is not applied: the order names the base voice for the base
language, and what ElevenLabs does with such a preset was not measured. Lino's
agent has none.

## What is checked, because it now comes from outside

Until order 56c voice and model were rows with a checked range (Grundsatz K).
They come from a document of a provider now, and the frame came along: a voice
id is letters, digits, `_` and `-`, a model id the same and `.`, each at most
`MAX_ID_LENGTH` characters — character classes and not a vendor format, for the
reason the rows gave. A document without a base language, a base voice or a
base model, or with an id outside its frame, is **refused as a whole**
(`AgentDocumentError`, a code and never a value): the host does not make up a
voice, and it does not send a string it cannot vouch for into a URL.

## What never leaves this file

The document carries the agent's prompt, its first message, its tools. None of
it is taken: `read_agent_voices()` returns the languages with voice and model,
and the document is dropped when the function returns. What is remembered is
that result — never the document.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Final, Literal

from app.core.ids import Clock

#: Where the voice of a language comes from — the two values the console shows.
VoiceSource = Literal["base_voice", "language_preset"]
BASE_VOICE: Final = "base_voice"
LANGUAGE_PRESET: Final = "language_preset"

#: Longest voice or model id taken from the document — the bound the two rows
#: had (`tts.voice_id`, `tts.model_id`: 100 characters).
MAX_ID_LENGTH: Final = 100

#: What a voice id and a model id look like — the patterns of the two rows this
#: file replaces, without their "empty is allowed".
_VOICE_ID: Final = re.compile(r"[A-Za-z0-9_-]+")
_MODEL_ID: Final = re.compile(r"[A-Za-z0-9_.-]+")

#: Why a document was refused — codes, never a member's value.
NO_OBJECT: Final = "document_is_no_object"
NO_BASE_LANGUAGE: Final = "base_language_missing"
NO_BASE_VOICE: Final = "base_voice_missing"
NO_BASE_MODEL: Final = "base_model_missing"
PRESETS_UNREADABLE: Final = "language_presets_unreadable"
ID_OUT_OF_FRAME: Final = "id_out_of_frame"


class AgentDocumentError(Exception):
    """The agent's document does not carry what the read-aloud needs.

    `finding` is one of the codes above. **Never a text of the document** — it
    holds the agent's prompt, and an exception travels into logs.
    """

    def __init__(self, finding: str) -> None:
        super().__init__(finding)
        self.finding = finding


@dataclass(frozen=True)
class LanguageVoice:
    """The voice and the model the read-aloud speaks one language with."""

    language: str
    voice_id: str
    model_id: str
    source: VoiceSource
    #: Whether the agent names a voice for this language itself. `False` only
    #: for a further language that is spoken by the base voice — the hint of
    #: the console.
    own_voice: bool


@dataclass(frozen=True)
class AgentVoices:
    """Every language of the agent with its voice — the base language first."""

    base_language: str
    voices: tuple[LanguageVoice, ...]

    def for_language(self, language: str | None) -> LanguageVoice | None:
        """The voice of a language — the base language where none is named.

        `None` for a language the agent does not have. Compared as written: the
        agent's keys are what a session's language is set to.
        """
        wanted = self.base_language if language is None else language
        return next((voice for voice in self.voices if voice.language == wanted), None)


def _member(value: object, name: str) -> object:
    """A member of an object of the document — `None` where there is none."""
    return value.get(name) if isinstance(value, Mapping) else None


def _id(value: object, form: re.Pattern[str]) -> str | None:
    """An id of the document inside its frame, or `None` where none stands there.

    `null`, a missing member and the empty string all mean "not set" — the
    document writes `"model_id": null` for a preset without a model.
    """
    if value is None or value == "":
        return None
    if not isinstance(value, str) or len(value) > MAX_ID_LENGTH or not form.fullmatch(value):
        raise AgentDocumentError(ID_OUT_OF_FRAME)
    return value


def read_agent_voices(document: object) -> AgentVoices:
    """The languages of an agent with voice and model — from its document, and
    nothing else of it. Raises `AgentDocumentError` instead of making up a voice.
    """
    if not isinstance(document, Mapping):
        raise AgentDocumentError(NO_OBJECT)
    configuration = _member(document, "conversation_config")
    base_language = _member(_member(configuration, "agent"), "language")
    if not isinstance(base_language, str) or not base_language.strip():
        raise AgentDocumentError(NO_BASE_LANGUAGE)
    base = _member(configuration, "tts")
    base_voice = _id(_member(base, "voice_id"), _VOICE_ID)
    if base_voice is None:
        raise AgentDocumentError(NO_BASE_VOICE)
    base_model = _id(_member(base, "model_id"), _MODEL_ID)
    if base_model is None:
        raise AgentDocumentError(NO_BASE_MODEL)

    voices = [
        LanguageVoice(
            language=base_language,
            voice_id=base_voice,
            model_id=base_model,
            source=BASE_VOICE,
            own_voice=True,
        )
    ]
    presets = _member(configuration, "language_presets")
    if presets is not None and not isinstance(presets, Mapping):
        raise AgentDocumentError(PRESETS_UNREADABLE)
    for language, preset in (presets or {}).items():
        if not isinstance(language, str) or not language.strip():
            raise AgentDocumentError(PRESETS_UNREADABLE)
        if language == base_language:
            continue
        override = _member(_member(preset, "overrides"), "tts")
        voice = _id(_member(override, "voice_id"), _VOICE_ID)
        model = _id(_member(override, "model_id"), _MODEL_ID)
        voices.append(
            LanguageVoice(
                language=language,
                voice_id=voice or base_voice,
                model_id=model or base_model,
                source=LANGUAGE_PRESET if voice else BASE_VOICE,
                own_voice=voice is not None,
            )
        )
    return AgentVoices(base_language=base_language, voices=tuple(voices))


@dataclass(frozen=True)
class VoiceReading:
    """What one read of the agent gave, and when."""

    voices: AgentVoices
    #: The time of the read on the host's clock — what the console shows, and
    #: what the age of the reading is counted from.
    read_at: datetime


class VoiceMemory:
    """What the host remembers of the agent's voices — **one read, for a while**.

    > Zwischengespeichert; neu gelesen, wenn sich `elevenlabs.agent_id` ändert,
    > und nach einer Frist aus einer **`config`-Zeile** (Grundsatz K, geprüfter
    > Bereich). So greift eine Änderung auf der ElevenLabs-Seite ohne Neustart.
    >
    > — order 56c §1, quoted, not translated

    Three things end what is remembered, and each is asked **at every call**:

    * **another agent** — the row `elevenlabs.agent_id` reads differently;
    * **the age** — `refresh_seconds` have passed since the read. The number is
      the caller's, read from its row per request: a lowered row applies to
      what is remembered already;
    * **a failed read** — nothing older is served in its place. The caller gets
      the failure, and the next call reads again.

    The age is counted on the host's `Clock`, the one the reading is stamped
    with — so a test moves it instead of waiting. A clock that was **set back**
    makes the age negative, and a negative age is not fresh: the agent is read
    again, where a plain `age < refresh` would have kept a voice until the clock
    caught up.

    One read at a time: callers that arrive during a read wait for it and take
    what it gave, instead of asking the provider once each.
    """

    def __init__(self, *, clock: Clock) -> None:
        self._clock = clock
        self._lock = asyncio.Lock()
        self._agent_id: str | None = None
        self._held: VoiceReading | None = None

    async def reading(
        self,
        *,
        agent_id: str,
        refresh_seconds: float,
        read: Callable[[], Awaitable[AgentVoices]],
    ) -> VoiceReading:
        """The voices of this agent — remembered, or read now through `read`."""
        async with self._lock:
            held = self._held
            if held is not None and self._agent_id == agent_id:
                age = (self._clock.now() - held.read_at).total_seconds()
                if 0 <= age < refresh_seconds:
                    return held
            # Dropped before the read: whatever `read` raises, nothing that is
            # too old or of another agent is left to be served.
            self._held = None
            voices = await read()
            self._agent_id = agent_id
            self._held = VoiceReading(voices=voices, read_at=self._clock.now())
            return self._held


__all__ = [
    "BASE_VOICE",
    "ID_OUT_OF_FRAME",
    "LANGUAGE_PRESET",
    "MAX_ID_LENGTH",
    "NO_BASE_LANGUAGE",
    "NO_BASE_MODEL",
    "NO_BASE_VOICE",
    "NO_OBJECT",
    "PRESETS_UNREADABLE",
    "AgentDocumentError",
    "AgentVoices",
    "LanguageVoice",
    "VoiceMemory",
    "VoiceReading",
    "VoiceSource",
    "read_agent_voices",
]
