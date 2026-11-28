"""**The tutor's access** — conversation token, signed URL and read-aloud, behind the
host (order 54 §3, §4; order 54c).

> Der Browser bekommt vier neue Dinge vom Host: […] ein kurzlebiges
> Gesprächstoken und gesprochene Audiodaten zu einem Text. Keines davon verrät
> etwas über eine Lösung. **Die ElevenLabs-Schlüssel verlassen den Host nie.**
>
> — order 54, "Die eine Zusicherung", quoted, not translated

Until order 54 the token came from a separate service in the client tree
(`math-tutor-poc/tutor-agent-server/convai-token-service.ts`, with an `.env` of
its own). It moves here because an instance and its agent belong together one
to one: the key is a key of this instance (`TIH_ELEVENLABS_API_KEY`, order 45's
pattern — writable, never readable, the environment wins, at the next start),
the agent id a `config` row of this instance's table.

## Three parts

1. **`TutorVoiceProvider`** — the port. Four calls, nothing else: a
   conversation token for an agent, a signed URL for an agent (since order 54c),
   the configuration of an agent (since order 56c) and audio for a text. A fake
   stands behind it in every test (`tests/tutor_support.py`), exactly as a
   scripted provider stands behind `OracleProvider`. **No test calls
   ElevenLabs.**
2. **`ElevenLabsVoice`** — the real one. It speaks HTTP only through the one
   shell of this module, `app/oracle/http_transport.HttpxTransport` — injected,
   as the Anthropic adapter's is: no retry, no redirect followed (the key would
   travel with it), a hard time limit, and no exception that quotes a URL, a
   header or a body. `tests/oracle/test_not_configured.py` holds that `httpx`
   stands in that file and in no other.
3. **`TutorAccess`** — what the two routes call. It reads the rows **per
   request** (Grundsatz K), says by **name** what is missing, and turns every
   failure of the provider into the host's frozen error envelope.

## Two ways into a conversation — since order 54c

> Der Browser bekommt für eine **Textsitzung** eine Signed URL (WebSocket) und
> für eine **Sprachsitzung** ein Gesprächstoken (WebRTC), beide vom Host, beide
> kurzlebig.
>
> — order 54c, "Die eine Zusicherung", quoted, not translated

Measured in order 56, step 1: a text session over the WebRTC token died after
10 s without a message arriving (3 of 3), while voice worked (3 of 3). The SDK
itself takes the WebSocket for text. So the token route answers a text session
with a signed URL and a voice session with the token it always gave.

## What never leaves the host

The key: it is a header of the outgoing request and stands in nothing that
comes back — not in an answer, not in an error body, not in a log line
(`tests/integration/test_tutor_access.py` searches all of them). A refusal
names what is missing and never what is there: `TIH_ELEVENLABS_API_KEY`,
`elevenlabs.agent_id` — names, as the old token service did.

**The agent id** has no field in any answer and stands in no log line: the host
asks for a token or a signed URL of **its** agent, and the browser has no say in
which one. Since order 54c one thing has to be said more exactly than order 54
said it. The signed URL names the agent in its own query — ElevenLabs issues it
as `wss://…/v1/convai/conversation?agent_id=…&conversation_signature=…` — and
the browser must get it unchanged. Lino's decision of 2026-10-04, quoted:

> Der Schlüssel verlässt den Host nie. Die Agent-ID steht in keinem eigenen Feld
> und keiner Logzeile, der Browser wählt den Agenten nicht; die Signed URL trägt
> sie, weil ElevenLabs sie so ausstellt.

**The signed URL stands in no log line.** For 15 minutes it is an access to a
conversation billed to this instance (`tests/integration/test_tutor_signed_url.py`
searches every line of a run for it, for its signature and for every piece of
the signature).

## What the text of the read-aloud is, and where it goes

It comes from the browser and is untrusted. It is prepared for speech
(`app/oracle/spoken_math.py` — the one place, with the catalog's own way of
speaking since order 49 §4) and sent to the TTS provider — **and to nothing
else**: no prompt, no `runs` row, no log line.

## Which voice reads — since order 56c the agent's, one per language

> Der Vorleseknopf spricht in der Sitzungssprache mit genau der Stimme und dem
> Modell, die der Agent für diese Sprache hat. In der Konsole wird keine Stimme
> getippt.
>
> — order 56c, "Die eine Zusicherung", quoted, not translated

Until order 56c voice and model were two rows of this instance, `tts.voice_id`
and `tts.model_id`. They are gone (migration step 11). The read-aloud asks
ElevenLabs for the configuration of **this instance's agent** — with the key
the host has, for the row `elevenlabs.agent_id` — and takes from it the voice
and the model of the session's language (`app/oracle/agent_voices.py`: the
rule, and what is remembered for how long). The request names the language;
without one the base language of the agent is spoken. A language the agent does
not have is refused by name, a read that fails is answered with the failure,
and **no voice is made up** in either case.

**The agent's configuration does not reach the browser.** It holds the prompt.
The read-aloud answers with the audio and nothing else — no voice id, no model
id, no language list, also not in a refusal
(`tests/integration/test_read_aloud_voice.py` searches every answer of the
client realm for every text of the document). The console of the operator
shows voice and model per language; that is the admin realm, behind its own
door.
"""

from __future__ import annotations

import base64
import math
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final, Literal, Protocol
from urllib.parse import quote, urlencode

from pydantic import SecretStr, ValidationError

from app.contracts.common import TutorSignedUrl, TutorSpeech, TutorToken
from app.core.errors import ErrorCode, HostError
from app.core.ids import Clock
from app.core.logging import get_logger
from app.oracle.agent_voices import (
    AgentDocumentError,
    AgentVoices,
    LanguageVoice,
    VoiceMemory,
    VoiceReading,
    read_agent_voices,
)
from app.oracle.anthropic_provider import (
    TransportConnectionError,
    TransportResponse,
    TransportTimeoutError,
)
from app.oracle.spoken_math import SpeechRules, prepare_spoken_text
from app.oracle.zeitschichten import TOOL_FENSTER_SECONDS
from app.storage.keystore import ELEVENLABS_API_KEY
from app.storage.konfiguration import Konfiguration, KonfigurationsError

logger = get_logger("tih.tutor")

#: Where ElevenLabs answers. A module constant and read **when a client is
#: built**, not bound as a default argument: `tests/conftest.py` points it at an
#: address that answers nothing, so that a real client built by mistake in a test
#: cannot reach the provider.
DEFAULT_BASE_URL = "https://api.elevenlabs.io"

#: The token of a WebRTC conversation — the endpoint the client tree's token
#: service called (`convai-token-service.ts`, `UPSTREAM`), taken over unchanged.
TOKEN_PATH: Final = "/v1/convai/conversation/token"  # noqa: S105 - a path, not a secret

#: The signed URL of a WebSocket conversation (order 54c). Path, parameter and
#: the member of the answer are read off ElevenLabs' own OpenAPI document
#: (`https://api.elevenlabs.io/openapi.json`, fetched 2026-10-04 without a key):
#: `GET /v1/convai/conversation/get-signed-url`, query `agent_id` (required),
#: answer `ConversationSignedUrlResponseModel` = `{ "signed_url": string }`. The
#: same document lists `…/get_signed_url` as a second spelling of the same call.
#: The endpoint was not called to write this file.
SIGNED_URL_PATH: Final = "/v1/convai/conversation/get-signed-url"

#: The member of ElevenLabs' answer that carries the signed URL.
SIGNED_URL_MEMBER: Final = "signed_url"

#: The configuration of one agent (order 56c); the agent id is the last segment.
#: Read off the order — "`GET /v1/convai/agents/{id}`" — and off the agent of
#: Lino's instance on 2026-10-09: one GET, answered with one JSON object.
AGENT_PATH: Final = "/v1/convai/agents/{agent_id}"

#: Largest agent document accepted, in bytes. A frame against a runaway answer:
#: the document of Lino's agent had 29 874 bytes, prompt and workflow included.
MAX_AGENT_DOCUMENT_BYTES: Final = 4 * 1024 * 1024

#: Text to speech for one voice; the voice id is the last segment.
SPEECH_PATH: Final = "/v1/text-to-speech/{voice_id}"

#: The audio format asked for. `mp3_44100_128`: MP3, which every browser plays,
#: at the quality ElevenLabs lists first. A constant and not a row — order 54
#: names voice and model as rows, not the format.
OUTPUT_FORMAT: Final = "mp3_44100_128"

#: The header that carries the key — ElevenLabs' own name for it.
KEY_HEADER: Final = "xi-api-key"

#: Hard time limits of the calls, in seconds. Constants and not rows: order 54
#: names the rows it wants, and these are not among them. Both lie below the
#: host-wide route limit (`request_timeout_seconds`), so the host answers itself.
#: The signed URL (order 54c) is asked for under the limit of the token: it is
#: the same kind of call, one small GET before a conversation. So is the agent's
#: configuration (order 56c) — one small GET before a read-aloud, and only when
#: nothing is remembered.
TOKEN_TIMEOUT_SECONDS: Final = 10.0
SPEECH_TIMEOUT_SECONDS: Final = 60.0

#: Largest audio accepted from the provider, in bytes. A frame against a
#: runaway answer — 1 500 characters of speech are well under a megabyte.
MAX_AUDIO_BYTES: Final = 16 * 1024 * 1024

#: The `config` rows this file reads, per request.
AGENT_ID_ROW: Final = "elevenlabs.agent_id"
VOICE_IDLE_ROW: Final = "tutor.voice_idle_seconds"
MAX_CHARACTERS_ROW: Final = "tts.max_characters"
#: For how many seconds the voices read from the agent are remembered (order
#: 56c). After that the next read-aloud reads the agent again — a change on the
#: ElevenLabs side applies without a restart.
VOICE_REFRESH_ROW: Final = "tts.voice_refresh_seconds"

#: The log event of a read of the agent's configuration.
AGENT_VOICES_EVENT: Final = "tutor_agent_voices"

#: The reason of the one refusal order 56c adds: the request names a language
#: the agent does not have.
LANGUAGE_NOT_AVAILABLE: Final = "language_not_available"

#: The two rows `voiceReplyWaitSeconds` is the sum of (order 56b). Until modules
#: B and C were removed they were how long rule Z waited before the host
#: answered `pending`, and the allowance of the long-poll route on top of it —
#: the longest the agent legitimately waited for a tool of this host. The long
#: poll went; the rows keep their names, and what they mean now is how long the
#: client waits in the voice mode for the tutor's reply.
#:
#: > Wert: `solution_wait_seconds + long_poll_zuschlag_seconds`. […] **Keine neue
#: > `config`-Zeile**, keine Konstante.
#: >
#: > — order 56b §1, quoted, not translated
#:
#: The names of two rows and no number: read at every request, each within its
#: checked range. They belong to no time ladder any more, and the console's
#: sheet no longer names their sum (`tests/integration/test_tutor_reply_wait.py`).
REPLY_WAIT_ROWS: Final = ("solution_wait_seconds", "long_poll_zuschlag_seconds")

#: The order of the reply wait: the sum of `REPLY_WAIT_ROWS` lies between these
#: two bounds, both included. Until modules B and C were removed the long poll's
#: chain held the sum above the route limit and below the tool window; since then
#: this rule does, decided apart from the ladder of module A.
#:
#: Below 30 s the client would hang up the voice mode while the tutor still
#: rightly works: the silence timer rests at most this long after a contribution
#: of the learner, and one run of the oracle sub-agent took 17 s when measured.
REPLY_WAIT_MIN_SECONDS: Final = 30.0
#: Above the tool window of the platform no single tool call waits; resting
#: longer would only keep a dead voice session open.
REPLY_WAIT_MAX_SECONDS: Final = TOOL_FENSTER_SECONDS


def reply_wait_sum(konfiguration: Konfiguration) -> float:
    """The sum of the two rows, read with the checked reader — or a loud refusal.

    One function for every place that asks: the start, `stand --strict`, the
    console before it writes, and the access route at every request. A row that
    is missing or outside its range raises from the reader; a sum outside
    `[REPLY_WAIT_MIN_SECONDS, REPLY_WAIT_MAX_SECONDS]` raises here, with the same
    kind of error, so it is handled like a row outside its range.
    """
    values = {row: konfiguration.zahl(row) for row in REPLY_WAIT_ROWS}
    total = sum(values.values())
    if not REPLY_WAIT_MIN_SECONDS <= total <= REPLY_WAIT_MAX_SECONDS:
        terms = " + ".join(f"{row}={value:g}" for row, value in values.items())
        raise KonfigurationsError(
            f"{terms} = {total:g} s lies outside [{REPLY_WAIT_MIN_SECONDS:g}, "
            f"{REPLY_WAIT_MAX_SECONDS:g}] s: the voice mode's wait for the tutor's reply "
            f"(voiceReplyWaitSeconds) would hang up on a tutor still at work or keep a "
            f"dead session open."
        )
    return total


def reply_wait_findings(konfiguration: Konfiguration) -> list[str]:
    """`reply_wait_sum()` as findings — for `stand --strict` and the console."""
    try:
        reply_wait_sum(konfiguration)
    except KonfigurationsError as fehler:
        return [str(fehler)]
    return []


@dataclass(frozen=True)
class VoiceLimits:
    """The two limits of the voice mode a browser gets with its access, in seconds."""

    #: The row `tutor.voice_idle_seconds`: silence of the learner that ends voice.
    idle_seconds: int
    #: Derived from `REPLY_WAIT_ROWS`: the longest that silence limit rests
    #: while the learner waits for the tutor to reply.
    reply_wait_seconds: int


class VoiceProviderError(Exception):
    """The provider did not give what was asked for. Carries a reason, **never a text**.

    `reason` is one of `credentials_rejected`, `upstream_error`,
    `upstream_unreachable`, `upstream_timeout`, `upstream_malformed`.
    `upstream_status` is the status code the provider sent, where there was one.
    `finding` (order 56c) says what an agent's configuration lacked — a code of
    `app/oracle/agent_voices.py`, never a value of the document. It is shown to
    the operator in the console and stands in no answer of the client realm.
    """

    def __init__(
        self,
        reason: str,
        *,
        upstream_status: int | None = None,
        finding: str | None = None,
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.upstream_status = upstream_status
        self.finding = finding


class TutorVoiceProvider(Protocol):
    """The port — four calls. The real one is `ElevenLabsVoice`; tests use a fake."""

    async def conversation_token(self, *, agent_id: str) -> str:
        """A short-lived token for a conversation with this agent (WebRTC, voice)."""
        ...

    async def signed_url(self, *, agent_id: str) -> str:
        """A short-lived signed URL for a conversation with this agent (WebSocket, text)."""
        ...

    async def agent_configuration(self, *, agent_id: str) -> object:
        """The configuration of this agent, as the provider's document (order 56c).

        The whole document — the caller takes the voices from it and drops the
        rest (`app/oracle/agent_voices.read_agent_voices`).
        """
        ...

    async def speech(self, *, text: str, voice_id: str, model_id: str) -> bytes:
        """The audio of this text, in `OUTPUT_FORMAT`."""
        ...

    async def aclose(self) -> None:
        """Releases what the provider holds."""
        ...


class VoiceTransport(Protocol):
    """What `ElevenLabsVoice` needs of HTTP — a GET and a POST with a JSON body.

    `app/oracle/http_transport.HttpxTransport` satisfies it; a test hands in the
    same class pointed at a local server, or anything else with these two calls.
    """

    async def get(
        self,
        url: str,
        headers: dict[str, str],
        params: dict[str, str],
        timeout_seconds: float,
    ) -> TransportResponse: ...

    async def post_json(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        timeout_seconds: float,
    ) -> TransportResponse: ...

    async def aclose(self) -> None: ...


class ElevenLabsVoice:
    """`TutorVoiceProvider` over the host's one HTTP shell — the calls, nothing more.

    The key is held as `SecretStr` and leaves this object only as the value of
    `KEY_HEADER` on an outgoing request. The transport is injected, as the
    Anthropic adapter's is: this file knows no HTTP library.
    """

    def __init__(
        self,
        *,
        api_key: SecretStr,
        transport: VoiceTransport,
        base_url: str | None = None,
    ) -> None:
        self._api_key = api_key
        self._transport = transport
        self._base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")

    async def conversation_token(self, *, agent_id: str) -> str:
        answer = await self._checked(
            self._transport.get(
                f"{self._base_url}{TOKEN_PATH}",
                self._headers("application/json"),
                {"agent_id": agent_id},
                TOKEN_TIMEOUT_SECONDS,
            )
        )
        try:
            token = answer.json().get("token")
        except (ValueError, AttributeError):
            raise VoiceProviderError("upstream_malformed", upstream_status=200) from None
        if not isinstance(token, str) or not token.strip():
            raise VoiceProviderError("upstream_malformed", upstream_status=200)
        return token

    async def signed_url(self, *, agent_id: str) -> str:
        """One GET, like the token — and nothing of the answer but the one member."""
        answer = await self._checked(
            self._transport.get(
                f"{self._base_url}{SIGNED_URL_PATH}",
                self._headers("application/json"),
                {"agent_id": agent_id},
                TOKEN_TIMEOUT_SECONDS,
            )
        )
        try:
            url = answer.json().get(SIGNED_URL_MEMBER)
        except (ValueError, AttributeError):
            raise VoiceProviderError("upstream_malformed", upstream_status=200) from None
        if not isinstance(url, str) or not url.strip():
            raise VoiceProviderError("upstream_malformed", upstream_status=200)
        return url

    async def agent_configuration(self, *, agent_id: str) -> object:
        """One GET, reading only — the JSON object ElevenLabs describes the agent with.

        The agent id is a segment of the path here, not a query: quoted, so that
        a row with a `/` in it (the row's pattern has none) could not address
        another resource. What comes back is parsed and handed on; this method
        takes nothing from it and logs nothing of it.
        """
        path = AGENT_PATH.format(agent_id=quote(agent_id, safe=""))
        answer = await self._checked(
            self._transport.get(
                f"{self._base_url}{path}",
                self._headers("application/json"),
                {},
                TOKEN_TIMEOUT_SECONDS,
            )
        )
        if len(answer.body) > MAX_AGENT_DOCUMENT_BYTES:
            raise VoiceProviderError("upstream_malformed", upstream_status=200)
        try:
            document: object = answer.json()
        except (ValueError, RecursionError):
            # `RecursionError`: the parser's answer to a body nested thousands
            # deep — a malformed answer like any other, never a 500.
            raise VoiceProviderError("upstream_malformed", upstream_status=200) from None
        if not isinstance(document, dict):
            raise VoiceProviderError("upstream_malformed", upstream_status=200)
        return document

    async def speech(self, *, text: str, voice_id: str, model_id: str) -> bytes:
        path = SPEECH_PATH.format(voice_id=quote(voice_id, safe=""))
        query = urlencode({"output_format": OUTPUT_FORMAT})
        answer = await self._checked(
            self._transport.post_json(
                f"{self._base_url}{path}?{query}",
                self._headers("audio/mpeg"),
                {"text": text, "model_id": model_id},
                SPEECH_TIMEOUT_SECONDS,
            )
        )
        audio = answer.body
        if not audio or len(audio) > MAX_AUDIO_BYTES:
            raise VoiceProviderError("upstream_malformed", upstream_status=200)
        return audio

    async def aclose(self) -> None:
        await self._transport.aclose()

    def _headers(self, accept: str) -> dict[str, str]:
        return {KEY_HEADER: self._api_key.get_secret_value(), "accept": accept}

    @staticmethod
    async def _checked(call: Awaitable[TransportResponse]) -> TransportResponse:
        """One request, one answer, no retry. Errors carry a reason and a status only."""
        try:
            answer = await call
        except TransportTimeoutError:
            raise VoiceProviderError("upstream_timeout") from None
        except TransportConnectionError:
            raise VoiceProviderError("upstream_unreachable") from None
        if answer.status_code in (401, 403):
            raise VoiceProviderError("credentials_rejected", upstream_status=answer.status_code)
        if answer.status_code != 200:
            raise VoiceProviderError("upstream_error", upstream_status=answer.status_code)
        return answer


def build_tutor_voice(api_key: SecretStr | None) -> ElevenLabsVoice | None:
    """The provider this process runs with — **or none**, where there is no key.

    Built once, at start, from the **resolved** settings (`keystore.resolve()`):
    a key stored in the console applies at the next start, like every key of
    order 45. Building touches no network; the first request does.

    The transport is imported here and not at the top, for the reason
    `app/oracle/composition.build_oracle_provider()` gives: a host without a key
    loads no transport code.
    """
    if api_key is None or not api_key.get_secret_value().strip():
        return None
    from app.oracle.http_transport import HttpxTransport

    return ElevenLabsVoice(api_key=api_key, transport=HttpxTransport())


#: Which host error a provider failure becomes. `credentials_rejected` is a
#: configuration fault — retrying with the same key does not help — and says so
#: with `provider_not_configured`; everything else is `provider_unavailable`.
_FAILURE_CODE: Final[Mapping[str, ErrorCode]] = {
    "credentials_rejected": ErrorCode.PROVIDER_NOT_CONFIGURED,
    "upstream_error": ErrorCode.PROVIDER_UNAVAILABLE,
    "upstream_unreachable": ErrorCode.PROVIDER_UNAVAILABLE,
    "upstream_timeout": ErrorCode.PROVIDER_UNAVAILABLE,
    "upstream_malformed": ErrorCode.PROVIDER_UNAVAILABLE,
}


@dataclass(frozen=True)
class VoiceReport:
    """Which voice reads which language — or why that cannot be said (order 56c).

    For the console of the operator, **never for an answer of the client
    realm**: it names voice and model. `state` says which of the other members
    carry something:

    | `state` | Meaning | Carries |
    |---|---|---|
    | `read` | the agent's voices, remembered or read just now | `reading` |
    | `not_configured` | key or agent id is missing | `missing` — names |
    | `failed` | the agent could not be read | `reason`, `upstream_status`, `finding` |
    | `row_unreadable` | a row of this instance is out of its range | `finding`, a sentence |
    """

    state: Literal["read", "not_configured", "failed", "row_unreadable"]
    reading: VoiceReading | None = None
    #: The row `tts.voice_refresh_seconds` as it reads now; `None` where it does not.
    refresh_seconds: int | None = None
    missing: tuple[str, ...] = ()
    reason: str | None = None
    upstream_status: int | None = None
    finding: str | None = None


class TutorAccess:
    """What `GET /api/tutor/token` (both modes) and `POST /api/tutor/tts` call.

    `provider` is `None` when this process has no key. `speech` returns how the
    catalog speaks, read per call — the catalog changes with an import and with
    every change in the console, and a copy held here would be a second state.

    `clock` (order 56c) stamps a read of the agent's voices with the time the
    console shows, and the age of what is remembered is counted on it. How long
    that may be is the row `tts.voice_refresh_seconds`, read per request.
    """

    def __init__(
        self,
        *,
        provider: TutorVoiceProvider | None,
        konfiguration: Konfiguration,
        speech: Callable[[], SpeechRules],
        clock: Clock,
    ) -> None:
        self._provider = provider
        self._konfiguration = konfiguration
        self._speech = speech
        self._voices = VoiceMemory(clock=clock)

    @property
    def has_key(self) -> bool:
        """Whether this process holds a key — never which."""
        return self._provider is not None

    async def token(self) -> TutorToken:
        """`{ token, voiceIdleSeconds, voiceReplyWaitSeconds }` — or a refusal
        that names what is missing.

        The way of a **voice** session (WebRTC). The rows are read first, and
        loudly: a row outside its range is a finding, not a reason to ask
        ElevenLabs anyway.
        """
        provider, agent_id, limits = self._agent("tutor_token")
        beginning = time.perf_counter()
        try:
            token = await provider.conversation_token(agent_id=agent_id)
            answer = TutorToken(
                token=token,
                voice_idle_seconds=limits.idle_seconds,
                voice_reply_wait_seconds=limits.reply_wait_seconds,
            )
        except VoiceProviderError as fehler:
            raise self._failed("tutor_token", fehler, beginning) from None
        except ValidationError:
            # A "token" outside the frame of the model never reaches a browser.
            malformed = VoiceProviderError("upstream_malformed", upstream_status=200)
            raise self._failed("tutor_token", malformed, beginning) from None
        _log("tutor_token", "ok", beginning)
        return answer

    async def signed_url(self) -> TutorSignedUrl:
        """`{ signedUrl, voiceIdleSeconds, voiceReplyWaitSeconds }` — or the same
        refusals as `token()`.

        The way of a **text** session (WebSocket), since order 54c. The same two
        things can be missing, named the same way; the same failures of the
        provider become the same envelope. What differs is the call and what
        comes back — an address, not a token: `TutorSignedUrl` takes nothing
        that is not a `wss://` address, so a token handed in here by mistake
        ends as `upstream_malformed` and never as a `signedUrl`.

        **The URL goes into the answer and nowhere else**: the log line of this
        call carries the event, a reason and a duration, like the token's.
        """
        provider, agent_id, limits = self._agent("tutor_signed_url")
        beginning = time.perf_counter()
        try:
            url = await provider.signed_url(agent_id=agent_id)
            answer = TutorSignedUrl(
                signed_url=url,
                voice_idle_seconds=limits.idle_seconds,
                voice_reply_wait_seconds=limits.reply_wait_seconds,
            )
        except VoiceProviderError as fehler:
            raise self._failed("tutor_signed_url", fehler, beginning) from None
        except ValidationError:
            # `from None` and no text: pydantic's message quotes the value it
            # refused — the beginning and the end of what could be an access.
            malformed = VoiceProviderError("upstream_malformed", upstream_status=200)
            raise self._failed("tutor_signed_url", malformed, beginning) from None
        _log("tutor_signed_url", "ok", beginning)
        return answer

    def _agent(self, event: str) -> tuple[TutorVoiceProvider, str, VoiceLimits]:
        """The provider, the agent id and the two limits of the voice mode — what
        both ways into a conversation need, read per request, or the refusal that
        names what is missing.
        """
        agent_id = self._konfiguration.text(AGENT_ID_ROW)
        limits = VoiceLimits(
            idle_seconds=self._konfiguration.ganzzahl(VOICE_IDLE_ROW),
            reply_wait_seconds=self._reply_wait_seconds(),
        )
        missing = [
            *([] if self._provider is not None else [ELEVENLABS_API_KEY]),
            *([] if agent_id else [AGENT_ID_ROW]),
        ]
        return self._ready(missing, event), agent_id, limits

    def _reply_wait_seconds(self) -> int:
        """The longest the agent legitimately waits for a tool of this host, in
        whole seconds — **the sum of two rows, read now** (order 56b §1).

        Through the checked reader, like every row: a row that is missing or
        outside its range raises, and no number is made up in its place. Rounded
        **up**, as the console's ElevenLabs sheet rounds the same sum for
        `response_timeout_secs`: a bound a fraction below the route's own limit
        would let the client count silence while the agent still rightly waits.

        Read per request and not taken from the ladder bound at start
        (`app.state.zeitstaffel`): the sheet shows the rows as they stand now,
        and this is the number that sheet shows.
        """
        return math.ceil(reply_wait_sum(self._konfiguration))

    async def speak(self, text: str, language: str | None = None) -> TutorSpeech:
        """The audio of one text, prepared for speech, in the voice the agent has
        for `language` — or a refusal.

        Order: what is missing (by name), then the text — empty after the
        preparation, or longer than `tts.max_characters` — then the agent's
        voices, and only then the provider's speech. A refused text costs
        nothing and asks ElevenLabs nothing.

        `language` is the language of the session, as the browser set it when it
        connected; `None` — the request names none — is the agent's base
        language. A language the agent does not have is refused by name
        (`language_not_available`), never spoken by another voice. **The text is
        not translated**: which voice reads it is all the language decides.
        """
        agent_id = self._konfiguration.text(AGENT_ID_ROW)
        limit = self._konfiguration.ganzzahl(MAX_CHARACTERS_ROW)
        refresh_seconds = self._konfiguration.ganzzahl(VOICE_REFRESH_ROW)
        missing = [
            *([] if self._provider is not None else [ELEVENLABS_API_KEY]),
            *([] if agent_id else [AGENT_ID_ROW]),
        ]
        provider = self._ready(missing, "tutor_speech")
        spoken = prepare_spoken_text(text, self._speech())
        if not spoken.strip():
            raise HostError(
                ErrorCode.VALIDATION_FAILED, {"module": "tutor", "reason": "text_empty"}
            )
        if len(spoken) > limit:
            raise HostError(
                ErrorCode.VALIDATION_FAILED,
                {
                    "module": "tutor",
                    "reason": "text_too_long",
                    "limit": limit,
                    "characters": len(spoken),
                },
            )
        voice = await self._voice_of(provider, agent_id, refresh_seconds, language)
        beginning = time.perf_counter()
        try:
            audio = await provider.speech(
                text=spoken, voice_id=voice.voice_id, model_id=voice.model_id
            )
        except VoiceProviderError as fehler:
            raise self._failed("tutor_speech", fehler, beginning) from None
        answer = TutorSpeech(audio=base64.b64encode(audio).decode("ascii"))
        _log("tutor_speech", "ok", beginning, byte_count=len(audio))
        return answer

    async def _voice_of(
        self,
        provider: TutorVoiceProvider,
        agent_id: str,
        refresh_seconds: int,
        language: str | None,
    ) -> LanguageVoice:
        """The voice the agent has for this language — or the refusal.

        A read that fails is the failure of the route, in the frozen envelope:
        nothing older is served and no voice is made up. The envelope carries the
        reason and a status — not the finding, which is the operator's.
        """
        try:
            reading = await self._reading(provider, agent_id, refresh_seconds)
        except VoiceProviderError as fehler:
            raise self._envelope(fehler) from None
        voice = reading.voices.for_language(language)
        if voice is None:
            _log("tutor_speech", LANGUAGE_NOT_AVAILABLE, None)
            # The reason and nothing else: which languages the agent has is the
            # agent's configuration, and that does not reach the browser.
            raise HostError(
                ErrorCode.VALIDATION_FAILED,
                {"module": "tutor", "reason": LANGUAGE_NOT_AVAILABLE},
            )
        return voice

    async def _reading(
        self, provider: TutorVoiceProvider, agent_id: str, refresh_seconds: int
    ) -> VoiceReading:
        """The agent's voices — remembered, or read now. Raises `VoiceProviderError`.

        One log line per **read**, none for what is remembered: the line says
        that ElevenLabs was asked, with the event, a reason and a duration —
        never the agent id, which is a segment of the address asked.
        """

        async def read() -> AgentVoices:
            beginning = time.perf_counter()
            try:
                voices = read_agent_voices(await provider.agent_configuration(agent_id=agent_id))
            except AgentDocumentError as fehler:
                _log(AGENT_VOICES_EVENT, "upstream_malformed", beginning, status=200)
                raise VoiceProviderError(
                    "upstream_malformed", upstream_status=200, finding=fehler.finding
                ) from None
            except VoiceProviderError as fehler:
                _log(AGENT_VOICES_EVENT, fehler.reason, beginning, status=fehler.upstream_status)
                raise
            _log(AGENT_VOICES_EVENT, "ok", beginning)
            return voices

        return await self._voices.reading(
            agent_id=agent_id, refresh_seconds=refresh_seconds, read=read
        )

    async def read_aloud_voices(self) -> VoiceReport:
        """Which voice reads which language — for the console, **reading only**.

        > Die Konsole zeigt stattdessen **lesend** je Sprache: Stimme, Modell,
        > Quelle (Grundstimme oder Sprachvorgabe), Zeitpunkt des letzten Lesens.
        >
        > — order 56c §1, quoted, not translated

        Through the same memory as the read-aloud: the console shows what the
        next `POST /api/tutor/tts` would speak with, and when the host read it.
        Where nothing is remembered the agent is read now — one GET, reading
        only, like the knocks of the lamps. It never raises: what stands in the
        way is the report.
        """
        try:
            agent_id = self._konfiguration.text(AGENT_ID_ROW)
            refresh_seconds = self._konfiguration.ganzzahl(VOICE_REFRESH_ROW)
        except KonfigurationsError as fehler:
            return VoiceReport(state="row_unreadable", finding=str(fehler))
        missing = (
            *(() if self._provider is not None else (ELEVENLABS_API_KEY,)),
            *(() if agent_id else (AGENT_ID_ROW,)),
        )
        if self._provider is None or missing:
            return VoiceReport(
                state="not_configured", missing=missing, refresh_seconds=refresh_seconds
            )
        try:
            reading = await self._reading(self._provider, agent_id, refresh_seconds)
        except VoiceProviderError as fehler:
            return VoiceReport(
                state="failed",
                refresh_seconds=refresh_seconds,
                reason=fehler.reason,
                upstream_status=fehler.upstream_status,
                finding=fehler.finding,
            )
        return VoiceReport(state="read", reading=reading, refresh_seconds=refresh_seconds)

    def _ready(self, missing: list[str], event: str) -> TutorVoiceProvider:
        """The provider — or `provider_not_configured`, naming what is missing."""
        if missing or self._provider is None:
            _log(event, "not_configured", None)
            raise HostError(
                ErrorCode.PROVIDER_NOT_CONFIGURED,
                {"module": "tutor", "reason": "not_configured", "missing": missing},
            )
        return self._provider

    def _failed(self, event: str, fehler: VoiceProviderError, beginning: float) -> HostError:
        """A provider failure in the frozen envelope — a reason and a status, no text."""
        _log(event, fehler.reason, beginning, status=fehler.upstream_status)
        return self._envelope(fehler)

    @staticmethod
    def _envelope(fehler: VoiceProviderError) -> HostError:
        """The frozen envelope of a provider failure, without a log line of its own."""
        details: dict[str, Any] = {"module": "tutor", "reason": fehler.reason}
        if fehler.upstream_status is not None:
            details["upstreamStatus"] = fehler.upstream_status
        return HostError(_FAILURE_CODE.get(fehler.reason, ErrorCode.PROVIDER_UNAVAILABLE), details)


def _log(
    event: str,
    reason: str,
    beginning: float | None,
    *,
    status: int | None = None,
    byte_count: int | None = None,
) -> None:
    """One line per call — fields of `SAFE_FIELDS` only; never a key, a token, a
    signed URL, an agent id or a text. The signature admits none of them: an
    event, a reason, a duration, a status, a byte count.
    """
    extra: dict[str, Any] = {"event": event, "reason": reason}
    if beginning is not None:
        extra["duration_ms"] = round((time.perf_counter() - beginning) * 1000, 1)
    if status is not None:
        extra["status"] = status
    if byte_count is not None:
        extra["byte_count"] = byte_count
    (logger.info if reason == "ok" else logger.warning)(event.replace("_", " "), extra=extra)


__all__ = [
    "AGENT_ID_ROW",
    "AGENT_PATH",
    "AGENT_VOICES_EVENT",
    "DEFAULT_BASE_URL",
    "KEY_HEADER",
    "LANGUAGE_NOT_AVAILABLE",
    "MAX_AGENT_DOCUMENT_BYTES",
    "MAX_CHARACTERS_ROW",
    "OUTPUT_FORMAT",
    "REPLY_WAIT_MAX_SECONDS",
    "REPLY_WAIT_MIN_SECONDS",
    "REPLY_WAIT_ROWS",
    "SIGNED_URL_MEMBER",
    "SIGNED_URL_PATH",
    "SPEECH_PATH",
    "TOKEN_PATH",
    "VOICE_IDLE_ROW",
    "VOICE_REFRESH_ROW",
    "ElevenLabsVoice",
    "TutorAccess",
    "TutorVoiceProvider",
    "VoiceLimits",
    "VoiceProviderError",
    "VoiceReport",
    "VoiceTransport",
    "build_tutor_voice",
]
