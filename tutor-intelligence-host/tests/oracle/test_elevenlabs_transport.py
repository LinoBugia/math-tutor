"""**The real ElevenLabs shell against a local server** — order 54 §3, §4.

`ElevenLabsVoice` over `HttpxTransport`, the one HTTP shell of this module,
driven against `tests/oracle/httpserver.py`: a real server on a real port of
`127.0.0.1`, which never goes to the net. No key is real, no request reaches
ElevenLabs — and yet every byte the shell would send is looked at: the path, the
query, the header that carries the key, the body.

> Ein Transport, der nur gegen ein Python-Mock geprüft ist, ist nicht geprüft.
>
> — order 25a §4, quoted, not translated

The endpoint of the token is the one the client tree's token service called
(`math-tutor-poc/tutor-agent-server/convai-token-service.ts`); the endpoint of the
read-aloud is ElevenLabs' text-to-speech path for a voice. Neither was called
to write this file.

**Since order 54c a third call**: the signed URL of a text session. Its path,
its parameter and the member of its answer are read off ElevenLabs' OpenAPI
document (`app/oracle/tutor_voice.py`, `SIGNED_URL_PATH`); it was not called
either. `TestTheSignedUrl` below drives it the same way.

**Since order 56c a fourth call**: the configuration of an agent, from which the
read-aloud takes its voices. The path is the order's (`GET
/v1/convai/agents/{id}`), and the shape of the answer was read once from the
agent of Lino's instance on 2026-10-09 — the documents served here are built in
that shape by `tests/tutor_support.agent_document()`. `TestTheAgentConfiguration`
drives it; no test calls ElevenLabs for it either.
"""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import SecretStr

from app.oracle import tutor_voice
from app.oracle.agent_voices import read_agent_voices
from app.oracle.http_transport import HttpxTransport
from app.oracle.tutor_voice import (
    AGENT_PATH,
    KEY_HEADER,
    OUTPUT_FORMAT,
    SIGNED_URL_PATH,
    ElevenLabsVoice,
    VoiceProviderError,
)
from tests.oracle.httpserver import Antwortplan, LokalerMessagesServer
from tests.tutor_support import FAKE_AGENT_PROMPT, agent_document

#: Never a real key — and searched for in every error.
KEY = "tstTRANSPORT54Rk3Wq8Zm2Vy7Lc4Hd9Nf6Ts1Gb5Pj"


def voice_for(server: LokalerMessagesServer) -> ElevenLabsVoice:
    return ElevenLabsVoice(api_key=SecretStr(KEY), transport=HttpxTransport(), base_url=server.url)


class TestWhatGoesOut:
    async def test_the_token_request_is_a_get_with_the_agent_and_the_key(self) -> None:
        async with LokalerMessagesServer(Antwortplan(body=b'{"token": "tok-54"}')) as server:
            voice = voice_for(server)
            token = await voice.conversation_token(agent_id="agent_x54")
            await voice.aclose()

        (request,) = server.anfragen
        target = urlsplit(request["target"])
        assert request["method"] == "GET"
        assert target.path == "/v1/convai/conversation/token"
        assert parse_qs(target.query) == {"agent_id": ["agent_x54"]}
        assert request["headers"][KEY_HEADER] == KEY
        assert request["body"] == b""
        assert token == "tok-54"

    async def test_the_speech_request_is_a_post_with_text_model_voice_and_the_key(self) -> None:
        async with LokalerMessagesServer(
            Antwortplan(body=b"ID3-audio-bytes", headers={"content-type": "audio/mpeg"})
        ) as server:
            voice = voice_for(server)
            audio = await voice.speech(text="Pi is round.", voice_id="voice_x54", model_id="m-1")
            await voice.aclose()

        (request,) = server.anfragen
        target = urlsplit(request["target"])
        assert request["method"] == "POST"
        assert target.path == "/v1/text-to-speech/voice_x54"
        assert parse_qs(target.query) == {"output_format": [OUTPUT_FORMAT]}
        assert request["headers"][KEY_HEADER] == KEY
        assert request["headers"]["accept"] == "audio/mpeg"
        assert json.loads(request["body"]) == {"text": "Pi is round.", "model_id": "m-1"}
        assert audio == b"ID3-audio-bytes"


#: Status of the provider → the reason the shell reports.
STATUS_REASONS: dict[int, str] = {
    401: "credentials_rejected",
    403: "credentials_rejected",
    404: "upstream_error",
    422: "upstream_error",
    429: "upstream_error",
    500: "upstream_error",
    302: "upstream_error",
}


def test_the_statuses_are_seven() -> None:
    assert len(STATUS_REASONS) == 7


class TestWhatComesBack:
    @pytest.mark.parametrize("status", sorted(STATUS_REASONS))
    async def test_a_status_is_a_reason_one_request_no_retry_no_redirect(self, status: int) -> None:
        plan = Antwortplan(
            status=status,
            body=b'{"detail": "a text of the provider, never repeated"}',
            headers={"location": "http://127.0.0.1:9/elsewhere"} if status == 302 else {},
        )
        async with LokalerMessagesServer(plan) as server:
            voice = voice_for(server)
            with pytest.raises(VoiceProviderError) as token_failure:
                await voice.conversation_token(agent_id="agent_x54")
            with pytest.raises(VoiceProviderError) as speech_failure:
                await voice.speech(text="x", voice_id="v", model_id="m")
            await voice.aclose()

        for failure in (token_failure.value, speech_failure.value):
            assert (failure.reason, failure.upstream_status) == (STATUS_REASONS[status], status)
            assert KEY not in str(failure) and "a text of the provider" not in str(failure)
        # One request per call: no retry, and a redirect is not followed.
        assert server.aufrufe == 2

    async def test_a_token_answer_without_a_token_is_malformed(self) -> None:
        for body in (b"{}", b'{"token": ""}', b'{"token": 7}', b"not json", b"[1]"):
            async with LokalerMessagesServer(Antwortplan(body=body)) as server:
                voice = voice_for(server)
                with pytest.raises(VoiceProviderError) as failure:
                    await voice.conversation_token(agent_id="a")
                await voice.aclose()
            assert failure.value.reason == "upstream_malformed", body

    async def test_empty_audio_is_malformed(self) -> None:
        async with LokalerMessagesServer(Antwortplan(body=b"")) as server:
            voice = voice_for(server)
            with pytest.raises(VoiceProviderError) as failure:
                await voice.speech(text="x", voice_id="v", model_id="m")
            await voice.aclose()

        assert failure.value.reason == "upstream_malformed"

    async def test_a_provider_that_does_not_answer_in_time_is_a_timeout(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(tutor_voice, "TOKEN_TIMEOUT_SECONDS", 0.2)
        async with LokalerMessagesServer(Antwortplan(verzoegerung_sekunden=2.0)) as server:
            voice = voice_for(server)
            with pytest.raises(VoiceProviderError) as failure:
                await voice.conversation_token(agent_id="a")
            await voice.aclose()

        assert failure.value.reason == "upstream_timeout"

    async def test_a_port_where_nothing_listens_is_unreachable(self) -> None:
        voice = ElevenLabsVoice(
            api_key=SecretStr(KEY), transport=HttpxTransport(), base_url="http://127.0.0.1:9"
        )
        with pytest.raises(VoiceProviderError) as failure:
            await voice.conversation_token(agent_id="a")
        await voice.aclose()

        assert failure.value.reason == "upstream_unreachable"
        assert failure.value.upstream_status is None


#: A signed URL as ElevenLabs issues one — and never a real one.
SIGNED_URL = (
    "wss://api.elevenlabs.io/v1/convai/conversation"
    "?agent_id=agent_x54c&conversation_signature=cvtknTRANSPORT54cNeverARealOne"
)

#: Bodies of a `200` that carry no signed URL: no member, an empty one, another
#: type, the member of the **token** endpoint instead, no JSON, no object.
ANSWERS_WITHOUT_A_SIGNED_URL = (
    b"{}",
    b'{"signed_url": ""}',
    b'{"signed_url": "   "}',
    b'{"signed_url": 7}',
    b'{"signed_url": null}',
    b'{"token": "tok-54"}',
    b"not json",
    b"[1]",
)


def test_the_answers_without_a_signed_url_are_eight() -> None:
    assert len(ANSWERS_WITHOUT_A_SIGNED_URL) == 8


class TestTheSignedUrl:
    """Order 54c: the third call of the shell — one GET, one member of the answer."""

    async def test_the_request_is_a_get_with_the_agent_and_the_key(self) -> None:
        body = json.dumps({"signed_url": SIGNED_URL}).encode()
        async with LokalerMessagesServer(Antwortplan(body=body)) as server:
            voice = voice_for(server)
            url = await voice.signed_url(agent_id="agent_x54c")
            await voice.aclose()

        (request,) = server.anfragen
        target = urlsplit(request["target"])
        assert request["method"] == "GET"
        assert SIGNED_URL_PATH == "/v1/convai/conversation/get-signed-url"
        assert target.path == SIGNED_URL_PATH
        assert parse_qs(target.query) == {"agent_id": ["agent_x54c"]}
        assert request["headers"][KEY_HEADER] == KEY
        assert request["body"] == b""
        # Handed on unchanged — the browser opens the socket with exactly this.
        assert url == SIGNED_URL

    @pytest.mark.parametrize("status", sorted(STATUS_REASONS))
    async def test_a_status_is_a_reason_one_request_no_retry_no_redirect(
        self, status: int
    ) -> None:
        answer = {"signed_url": SIGNED_URL, "detail": "a text of the provider"}
        plan = Antwortplan(
            status=status,
            body=json.dumps(answer).encode(),
            headers={"location": "http://127.0.0.1:9/elsewhere"} if status == 302 else {},
        )
        async with LokalerMessagesServer(plan) as server:
            voice = voice_for(server)
            with pytest.raises(VoiceProviderError) as failure:
                await voice.signed_url(agent_id="agent_x54c")
            await voice.aclose()

        assert (failure.value.reason, failure.value.upstream_status) == (
            STATUS_REASONS[status],
            status,
        )
        # Whatever the provider wrote — a signed URL included — is not repeated.
        assert KEY not in str(failure.value)
        assert "wss://" not in str(failure.value) and "a text of" not in str(failure.value)
        assert server.aufrufe == 1

    @pytest.mark.parametrize("body", ANSWERS_WITHOUT_A_SIGNED_URL)
    async def test_an_answer_without_a_signed_url_is_malformed(self, body: bytes) -> None:
        async with LokalerMessagesServer(Antwortplan(body=body)) as server:
            voice = voice_for(server)
            with pytest.raises(VoiceProviderError) as failure:
                await voice.signed_url(agent_id="a")
            await voice.aclose()

        assert failure.value.reason == "upstream_malformed"

    async def test_too_slow_is_a_timeout_and_nothing_listening_is_unreachable(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(tutor_voice, "TOKEN_TIMEOUT_SECONDS", 0.2)
        async with LokalerMessagesServer(Antwortplan(verzoegerung_sekunden=2.0)) as server:
            voice = voice_for(server)
            with pytest.raises(VoiceProviderError) as slow:
                await voice.signed_url(agent_id="a")
            await voice.aclose()
        nobody = ElevenLabsVoice(
            api_key=SecretStr(KEY), transport=HttpxTransport(), base_url="http://127.0.0.1:9"
        )
        with pytest.raises(VoiceProviderError) as unreachable:
            await nobody.signed_url(agent_id="a")
        await nobody.aclose()

        assert slow.value.reason == "upstream_timeout"
        assert unreachable.value.reason == "upstream_unreachable"


#: Bodies of a `200` that are no agent document: no JSON, JSON that is no
#: object, bytes that are no text.
ANSWERS_THAT_ARE_NO_AGENT_DOCUMENT = (
    b"not json",
    b"",
    b"[1]",
    b'"a text"',
    b"7",
    b"null",
    b"true",
    b"\xff\xfe\x00",
    b'{"conversation_config": ',
)


def test_the_answers_that_are_no_agent_document_are_nine() -> None:
    assert len(ANSWERS_THAT_ARE_NO_AGENT_DOCUMENT) == 9


class TestTheAgentConfiguration:
    """Order 56c: the fourth call of the shell — one GET, reading only, and the
    whole document handed on for `read_agent_voices()` to take the voices from.
    """

    async def test_the_request_is_a_get_of_the_agent_with_the_key_and_nothing_else(self) -> None:
        document = agent_document(agent_id="agent_x56c", presets={"de": {"voice_id": "voice_de"}})
        async with LokalerMessagesServer(Antwortplan(body=json.dumps(document).encode())) as server:
            voice = voice_for(server)
            received = await voice.agent_configuration(agent_id="agent_x56c")
            await voice.aclose()

        (request,) = server.anfragen
        target = urlsplit(request["target"])
        assert request["method"] == "GET"
        assert AGENT_PATH == "/v1/convai/agents/{agent_id}"
        assert target.path == "/v1/convai/agents/agent_x56c"
        assert target.query == ""
        assert request["headers"][KEY_HEADER] == KEY
        assert request["headers"]["accept"] == "application/json"
        assert request["body"] == b""
        assert received == document

    async def test_what_comes_back_is_what_the_voices_are_read_from(self) -> None:
        """The shell and the rule together, over a real socket: a base language
        and a preset with a voice only, as the agent of Lino's instance had them.
        """
        document = agent_document(presets={"de": {"voice_id": "voice_de", "model_id": None}})
        async with LokalerMessagesServer(Antwortplan(body=json.dumps(document).encode())) as server:
            voice = voice_for(server)
            voices = read_agent_voices(await voice.agent_configuration(agent_id="agent_x56c"))
            await voice.aclose()

        assert [(entry.language, entry.voice_id, entry.own_voice) for entry in voices.voices] == [
            ("en", "voice_test_54", True),
            ("de", "voice_de", True),
        ]
        assert voices.voices[1].model_id == voices.voices[0].model_id == "model_test_54"

    async def test_the_agent_id_is_one_quoted_segment_of_the_path(self) -> None:
        """The row's pattern admits no `/` and no `?`; the shell does not rely on
        it. An id with both stays one segment and adds no query.
        """
        async with LokalerMessagesServer(Antwortplan(body=b"{}")) as server:
            voice = voice_for(server)
            await voice.agent_configuration(agent_id="agent/../voices?show=all#x")
            await voice.aclose()

        (request,) = server.anfragen
        assert request["target"] == "/v1/convai/agents/agent%2F..%2Fvoices%3Fshow%3Dall%23x"

    @pytest.mark.parametrize("status", sorted(STATUS_REASONS))
    async def test_a_status_is_a_reason_one_request_no_retry_no_redirect(
        self, status: int
    ) -> None:
        plan = Antwortplan(
            status=status,
            body=json.dumps(agent_document()).encode(),
            headers={"location": "http://127.0.0.1:9/elsewhere"} if status == 302 else {},
        )
        async with LokalerMessagesServer(plan) as server:
            voice = voice_for(server)
            with pytest.raises(VoiceProviderError) as failure:
                await voice.agent_configuration(agent_id="agent_x56c")
            await voice.aclose()

        assert (failure.value.reason, failure.value.upstream_status) == (
            STATUS_REASONS[status],
            status,
        )
        # Whatever the provider wrote — the agent's prompt included — is not
        # repeated, and neither is the key or the agent asked for.
        for text in (KEY, FAKE_AGENT_PROMPT, "agent_x56c"):
            assert text not in str(failure.value) and text not in repr(failure.value)
        assert server.aufrufe == 1

    @pytest.mark.parametrize("body", ANSWERS_THAT_ARE_NO_AGENT_DOCUMENT)
    async def test_an_answer_that_is_no_document_is_malformed(self, body: bytes) -> None:
        async with LokalerMessagesServer(Antwortplan(body=body)) as server:
            voice = voice_for(server)
            with pytest.raises(VoiceProviderError) as failure:
                await voice.agent_configuration(agent_id="a")
            await voice.aclose()

        assert (failure.value.reason, failure.value.upstream_status) == ("upstream_malformed", 200)

    async def test_a_document_nested_thousands_deep_is_malformed_and_not_a_crash(self) -> None:
        """The parser answers such a body with `RecursionError`, which is no
        `ValueError` — found by driving it, not by reading.
        """
        depth = 200_000
        body = b'{"a":' * depth + b"1" + b"}" * depth
        async with LokalerMessagesServer(Antwortplan(body=body)) as server:
            voice = voice_for(server)
            with pytest.raises(VoiceProviderError) as failure:
                await voice.agent_configuration(agent_id="a")
            await voice.aclose()

        assert failure.value.reason == "upstream_malformed"

    async def test_a_document_over_the_frame_is_malformed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        document = json.dumps(agent_document()).encode()
        monkeypatch.setattr(tutor_voice, "MAX_AGENT_DOCUMENT_BYTES", len(document) - 1)
        async with LokalerMessagesServer(Antwortplan(body=document)) as server:
            voice = voice_for(server)
            with pytest.raises(VoiceProviderError) as over:
                await voice.agent_configuration(agent_id="a")
            monkeypatch.setattr(tutor_voice, "MAX_AGENT_DOCUMENT_BYTES", len(document))
            at_the_frame = await voice.agent_configuration(agent_id="a")
            await voice.aclose()

        assert over.value.reason == "upstream_malformed"
        assert isinstance(at_the_frame, dict)

    async def test_too_slow_is_a_timeout_and_nothing_listening_is_unreachable(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(tutor_voice, "TOKEN_TIMEOUT_SECONDS", 0.2)
        async with LokalerMessagesServer(Antwortplan(verzoegerung_sekunden=2.0)) as server:
            voice = voice_for(server)
            with pytest.raises(VoiceProviderError) as slow:
                await voice.agent_configuration(agent_id="a")
            await voice.aclose()
        nobody = ElevenLabsVoice(
            api_key=SecretStr(KEY), transport=HttpxTransport(), base_url="http://127.0.0.1:9"
        )
        with pytest.raises(VoiceProviderError) as unreachable:
            await nobody.agent_configuration(agent_id="a")
        await nobody.aclose()

        assert slow.value.reason == "upstream_timeout"
        assert unreachable.value.reason == "upstream_unreachable"


class TestTheDefaultAddressInTests:
    async def test_a_client_built_without_an_address_points_where_nothing_answers(
        self,
    ) -> None:
        """`tests/conftest.py` moves the default address for every test — here it is
        read back from a client that was given none.
        """
        from tests.conftest import UNREACHABLE_ELEVENLABS

        voice = ElevenLabsVoice(api_key=SecretStr(KEY), transport=HttpxTransport())
        await voice.aclose()

        assert voice._base_url == UNREACHABLE_ELEVENLABS
        assert tutor_voice.DEFAULT_BASE_URL == UNREACHABLE_ELEVENLABS
