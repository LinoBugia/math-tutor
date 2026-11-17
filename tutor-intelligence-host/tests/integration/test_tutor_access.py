"""**The tutor's access** — `GET /api/tutor/token` and `POST /api/tutor/tts` (order 54 §3, §4).

> Der Browser bekommt vier neue Dinge vom Host: […] ein kurzlebiges
> Gesprächstoken und gesprochene Audiodaten zu einem Text. Keines davon verrät
> etwas über eine Lösung. **Die ElevenLabs-Schlüssel verlassen den Host nie.**
>
> — order 54, quoted, not translated

**No test here calls ElevenLabs.** Every app is built with `FakeVoice`
(`tests/tutor_support.py`), or with no provider at all; the one test that
builds the real client proves that its request cannot leave this machine
(`tests/conftest.py`, `_no_test_reaches_elevenlabs`).

What is held:

1. **The token**: `{ token, voiceIdleSeconds, voiceReplyWaitSeconds }` and
   nothing else; the agent id is this instance's row, read per request — the
   browser has no say in it. The third field is order 56b's, and what it is
   derived from is held in `tests/integration/test_tutor_reply_wait.py`.
2. **A missing key or agent id**: `provider_not_configured`, naming **names**.
3. **A failing provider**: the frozen envelope, a reason and a status, no text.
4. **The key after order 45's pattern**: env beats database, resolved at start;
   the console shows where it comes from and never what it is; it stands in no
   answer and no log line.
5. **The read-aloud**: the limit is a row; the formulas are prepared at one
   place, with the catalog's own way of speaking (order 49 §4, which replaced
   the named limit of order 54 §4); the text goes to the TTS provider and
   nowhere else. The rules themselves are held in
   `tests/oracle/test_spoken_math.py`. **Voice and model are the agent's since
   order 56c** — here stands that the base voice of the fake agent reads; one
   voice per language, the memory and the refusals are held in
   `tests/integration/test_read_aloud_voice.py`.
6. **The console**: whether key and agent id are set and where they come from;
   the entry sheet names the agent id; the rows take effect per request; a
   database without them does not start.
"""

from __future__ import annotations

import ast
import base64
import copy
import pathlib
import re
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.admin import setting
from app.admin.router import ENTRY_SHEET_PATH, KEYS_PATH
from app.core.config import Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import create_app
from app.oracle.composition import install_oracle_module
from app.oracle.router_client import TUTOR_TOKEN_PATH, TUTOR_TTS_PATH
from app.oracle.spoken_math import SPOKEN_LANGUAGE
from app.oracle.tutor_voice import ElevenLabsVoice, VoiceProviderError
from app.storage.datenbank import verbinde
from app.storage.keystore import ELEVENLABS_API_KEY, KeyStore, fingerprint
from app.storage.konfiguration import CLIENT_FLOW_ROWS, KonfigurationsError
from app.storage.symbol_catalog import LocaleTexts, SymbolChange, set_symbol_checked
from tests.admin_support import (
    admin_door,
    admin_settings,
    every_log_line,
    key_headers,
    places_that_carry,
)
from tests.baum import python_dateien
from tests.catalog_support import SYMBOL_DOCUMENT, documents, symbol_record
from tests.conftest import JETZT, konfiguriere, run_lifespan
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import make_module
from tests.tutor_support import (
    FAKE_AUDIO_PREFIX,
    FAKE_TOKEN,
    TEST_AGENT_ID,
    TEST_ELEVENLABS_KEY,
    TEST_MODEL_ID,
    TEST_VOICE_ID,
    FakeVoice,
    configure_tutor,
)

#: The names a refusal may carry — and nothing else of the access.
KEY_NAME = "TIH_ELEVENLABS_API_KEY"
AGENT_ROW = "elevenlabs.agent_id"


def catalog_words(symbol_id: str, *values: str) -> str:
    """How the **delivery** speaks a symbol, its roles filled in order — the
    words are the taxonomy's, and no test of the route writes them down.
    """
    speech = symbol_record(documents(), symbol_id)["speech"][SPOKEN_LANGUAGE]
    filled = iter(values)
    return re.sub(r"\{[a-z][a-z0-9_]*\}", lambda _: next(filled), str(speech["primary"]))


async def built(
    settings: Settings,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    voice: FakeVoice | None,
    provider: RoutedProvider | None = None,
) -> AsyncIterator[tuple[Any, httpx.AsyncClient]]:
    app = create_app(settings, clock=clock, id_factory=id_factory, tutor_voice=voice)
    install_oracle_module(
        app,
        make_module(settings, provider or RoutedProvider(), id_factory, app.state.datenbank),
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
    """An instance with its agent id set, and the fake behind the port — the fake
    agent has a base voice and a base model (order 56c).
    """
    configure_tutor(eingerichteter_pfad)
    async for pair in built(settings, clock, id_factory, voice):
        yield pair


# --- 1. The token ------------------------------------------------------------------------------


class TestTheToken:
    async def test_the_answer_is_token_and_silence_limit_and_nothing_else(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice
    ) -> None:
        _, client = tutor

        answer = await client.get(TUTOR_TOKEN_PATH)

        assert answer.status_code == 200
        assert answer.json() == {
            "token": FAKE_TOKEN,
            "voiceIdleSeconds": 10,
            # Since order 56b: the rows of the fixture, 240 s + 15 s.
            "voiceReplyWaitSeconds": 255,
        }
        assert answer.headers["cache-control"] == "no-store"
        assert voice.token_calls == [TEST_AGENT_ID]

    async def test_the_silence_limit_and_the_agent_are_rows_read_per_request(
        self,
        tutor: tuple[Any, httpx.AsyncClient],
        voice: FakeVoice,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        _, client = tutor
        first = (await client.get(TUTOR_TOKEN_PATH)).json()
        konfiguriere(
            eingerichteter_pfad,
            tutor__voice_idle_seconds=25,
            elevenlabs__agent_id="agent_second",
        )
        second = (await client.get(TUTOR_TOKEN_PATH)).json()

        assert (first["voiceIdleSeconds"], second["voiceIdleSeconds"]) == (10, 25)
        assert voice.token_calls == [TEST_AGENT_ID, "agent_second"]

    async def test_the_browser_has_no_say_in_which_agent(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice
    ) -> None:
        """The old token service took `?agentId=` from the browser. This one does not."""
        _, client = tutor

        answer = await client.get(TUTOR_TOKEN_PATH, params={"agentId": "agent_of_someone_else"})

        assert answer.status_code == 200
        assert voice.token_calls == [TEST_AGENT_ID]


# --- 2. Missing: names, never values -------------------------------------------------------


class TestAMissingPieceIsNamed:
    async def test_without_a_key_the_refusal_names_the_key(
        self,
        settings: Settings,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        configure_tutor(eingerichteter_pfad)
        async for app, client in built(settings, clock, id_factory, None):
            assert app.state.tutor_access.has_key is False
            answer = await client.get(TUTOR_TOKEN_PATH)

        assert answer.status_code == 503
        assert answer.json()["error"]["code"] == "provider_not_configured"
        assert answer.json()["error"]["details"] == {
            "module": "tutor",
            "reason": "not_configured",
            "missing": [KEY_NAME],
        }
        assert TEST_AGENT_ID not in answer.text

    async def test_without_an_agent_id_the_refusal_names_the_row(
        self,
        settings: Settings,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        voice = FakeVoice()
        async for _, client in built(settings, clock, id_factory, voice):
            answer = await client.get(TUTOR_TOKEN_PATH)

        assert answer.status_code == 503
        assert answer.json()["error"]["details"]["missing"] == [AGENT_ROW]
        assert voice.token_calls == [], "a refused request still asked the provider"

    async def test_with_neither_both_names_stand_in_the_refusal(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        async for _, client in built(settings, clock, id_factory, None):
            answer = await client.get(TUTOR_TOKEN_PATH)

        assert answer.json()["error"]["details"]["missing"] == [KEY_NAME, AGENT_ROW]


# --- 3. A failing provider --------------------------------------------------------------------

#: How a failure of the provider reaches the browser — code and details.
PROVIDER_FAILURES: dict[str, tuple[VoiceProviderError, str, dict[str, Any]]] = {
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


def test_the_provider_failures_are_four() -> None:
    assert len(PROVIDER_FAILURES) == 4


class TestAFailingProvider:
    @pytest.mark.parametrize("case", sorted(PROVIDER_FAILURES))
    async def test_the_frozen_envelope_a_reason_and_a_status(
        self,
        settings: Settings,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        case: str,
    ) -> None:
        failure, code, details = PROVIDER_FAILURES[case]
        configure_tutor(eingerichteter_pfad)
        async for _, client in built(settings, clock, id_factory, FakeVoice(fail=failure)):
            token = await client.get(TUTOR_TOKEN_PATH)
            speech = await client.post(TUTOR_TTS_PATH, json={"text": "Hello."})

        for answer in (token, speech):
            assert answer.status_code == 503
            assert answer.json()["error"]["code"] == code
            assert answer.json()["error"]["details"] == details

    async def test_a_token_outside_the_frame_never_reaches_the_browser(
        self,
        settings: Settings,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        configure_tutor(eingerichteter_pfad)
        runaway = "T" * 9000
        async for _, client in built(settings, clock, id_factory, FakeVoice(token=runaway)):
            answer = await client.get(TUTOR_TOKEN_PATH)

        assert answer.status_code == 503
        assert answer.json()["error"]["details"]["reason"] == "upstream_malformed"
        assert runaway not in answer.text


# --- 4. The key, after order 45's pattern ----------------------------------------------------


class TestTheKeyAfterThePatternOf45:
    def test_the_environment_beats_the_database_in_both_directions(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock
    ) -> None:
        stored = "dbELEVEN54Xk2Wq7Zr4Vm9Yc1Hd6Lf3Ns8Tb5Gj0Pa"
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            KeyStore(datenbank).put(ELEVENLABS_API_KEY, stored, jetzt=JETZT)

        from_database = create_app(admin_settings(eingerichteter_pfad), clock=clock)
        from_environment = create_app(
            admin_settings(
                eingerichteter_pfad, elevenlabs_api_key=SecretStr(TEST_ELEVENLABS_KEY)
            ),
            clock=clock,
        )

        database_key = from_database.state.keys_in_effect[ELEVENLABS_API_KEY]
        environment_key = from_environment.state.keys_in_effect[ELEVENLABS_API_KEY]
        assert (database_key.origin, database_key.fingerprint) == ("database", fingerprint(stored))
        assert (environment_key.origin, environment_key.fingerprint) == (
            "environment",
            fingerprint(TEST_ELEVENLABS_KEY),
        )
        assert from_database.state.tutor_access.has_key
        assert from_environment.state.tutor_access.has_key

    async def test_a_real_client_built_in_a_test_cannot_reach_elevenlabs(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        """The safety net of `tests/conftest.py`, proven: with a key and no fake, the
        real client is built — and its request is refused by this machine.
        """
        configure_tutor(eingerichteter_pfad)
        settings = admin_settings(
            eingerichteter_pfad, elevenlabs_api_key=SecretStr(TEST_ELEVENLABS_KEY)
        )
        async for app, client in built(settings, clock, id_factory, None):
            assert isinstance(app.state.tutor_access._provider, ElevenLabsVoice)
            answer = await client.get(TUTOR_TOKEN_PATH)

        assert answer.status_code == 503
        assert answer.json()["error"]["details"] == {
            "module": "tutor",
            "reason": "upstream_unreachable",
        }

    async def test_the_key_stands_in_no_answer_and_no_log_line(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        """The capture of orders 43 and 45 over the new ways: every log line of the
        run — the start included — and every body, searched for the key and every
        piece of it of eight characters and more.
        """
        configure_tutor(eingerichteter_pfad)
        bodies: list[str] = []
        with every_log_line() as lines:
            settings = admin_settings(
                eingerichteter_pfad, elevenlabs_api_key=SecretStr(TEST_ELEVENLABS_KEY)
            )
            for voice in (
                FakeVoice(),
                FakeVoice(fail=VoiceProviderError("credentials_rejected", upstream_status=401)),
            ):
                async for app, client in built(settings, clock, SequenceIdFactory(), voice):
                    bodies.append((await client.get(TUTOR_TOKEN_PATH)).text)
                    bodies.append(
                        (await client.post(TUTOR_TTS_PATH, json={"text": "Read $\\pi$."})).text
                    )
                    bodies.append((await client.post(TUTOR_TTS_PATH, json={"text": " "})).text)
                    async with admin_door(app) as door:
                        bodies.append((await door.get(KEYS_PATH, headers=key_headers())).text)
                        bodies.append(
                            (await door.get(ENTRY_SHEET_PATH, headers=key_headers())).text
                        )

        assert len(bodies) == 10 and len(lines) >= 20, "a search over nothing finds nothing"
        assert places_that_carry(TEST_ELEVENLABS_KEY, [*lines, *bodies]) == []
        # The positive probe: the search finds what it looks for.
        assert places_that_carry(TEST_ELEVENLABS_KEY, [f"x{TEST_ELEVENLABS_KEY[3:15]}x"])


# --- 5. The read-aloud -----------------------------------------------------------------------


class TestTheReadAloud:
    async def test_the_audio_of_the_prepared_text_with_this_instances_voice(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice
    ) -> None:
        _, client = tutor

        answer = await client.post(TUTOR_TTS_PATH, json={"text": "The area is $\\pi r^2$."})

        assert answer.status_code == 200
        body = answer.json()
        assert set(body) == {"mediaType", "audio"}
        assert body["mediaType"] == "audio/mpeg"
        # Until order 49: "The area is pi r^2." — the named limit of order 54 §4.
        spoken = f"The area is {catalog_words('pi-kreiszahl')} {catalog_words('quadrat', 'r')}."
        assert "^" not in spoken
        assert base64.b64decode(body["audio"]) == FAKE_AUDIO_PREFIX + spoken.encode()
        assert voice.speech_calls == [(spoken, TEST_VOICE_ID, TEST_MODEL_ID)]

    async def test_without_an_agent_id_the_row_is_named_and_nobody_is_asked(
        self,
        settings: Settings,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        """Until order 56c this named `tts.voice_id` and `tts.model_id`. The rows
        are gone: what the read-aloud needs of this instance is its agent.
        """
        voice = FakeVoice()
        async for _, client in built(settings, clock, id_factory, voice):
            answer = await client.post(TUTOR_TTS_PATH, json={"text": "Hello."})

        assert answer.status_code == 503
        assert answer.json()["error"]["details"] == {
            "module": "tutor",
            "reason": "not_configured",
            "missing": [AGENT_ROW],
        }
        assert (voice.agent_calls, voice.speech_calls) == ([], [])

    async def test_a_text_over_the_row_is_refused_before_anything_is_sent(
        self,
        tutor: tuple[Any, httpx.AsyncClient],
        voice: FakeVoice,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        _, client = tutor
        konfiguriere(eingerichteter_pfad, tts__max_characters=20)

        at_the_limit = await client.post(TUTOR_TTS_PATH, json={"text": "x" * 20})
        over = await client.post(TUTOR_TTS_PATH, json={"text": "x" * 21})

        assert at_the_limit.status_code == 200
        assert over.status_code == 422
        assert over.json()["error"]["details"] == {
            "module": "tutor",
            "reason": "text_too_long",
            "limit": 20,
            "characters": 21,
        }
        assert [call[0] for call in voice.speech_calls] == ["x" * 20]

    async def test_the_limit_counts_the_text_that_is_sent_not_the_one_that_came(
        self,
        tutor: tuple[Any, httpx.AsyncClient],
        voice: FakeVoice,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        """`$\\pm$` is five characters in and the catalog's words for it are more
        out — the billed text counts.
        """
        _, client = tutor
        words = catalog_words("plusminus", "", "").strip()
        assert len(words) > len("$\\pm$")
        konfiguriere(eingerichteter_pfad, tts__max_characters=len("$\\pm$"))

        answer = await client.post(TUTOR_TTS_PATH, json={"text": "$\\pm$"})

        assert answer.status_code == 422
        assert answer.json()["error"]["details"]["characters"] == len(words)
        assert voice.speech_calls == []

    async def test_a_text_that_is_nothing_once_prepared_is_refused(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice
    ) -> None:
        _, client = tutor

        blank = await client.post(TUTOR_TTS_PATH, json={"text": "  \n "})
        empty_formula = await client.post(TUTOR_TTS_PATH, json={"text": "$ $"})

        for answer in (blank, empty_formula):
            assert answer.status_code == 422
            assert answer.json()["error"]["details"] == {"module": "tutor", "reason": "text_empty"}
        assert voice.speech_calls == []

    async def test_the_browser_chooses_neither_voice_nor_model(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice
    ) -> None:
        _, client = tutor

        with_voice = await client.post(TUTOR_TTS_PATH, json={"text": "Hi.", "voiceId": "x"})
        without_text = await client.post(TUTOR_TTS_PATH, json={})
        overlong = await client.post(TUTOR_TTS_PATH, json={"text": "x" * 20_001})

        assert [answer.status_code for answer in (with_voice, without_text, overlong)] == [422] * 3
        assert voice.speech_calls == []

    async def test_the_text_goes_to_the_tts_provider_and_nowhere_else(
        self,
        settings: Settings,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        """Not into a prompt, not into `runs`, not into a log line (order 54 §4)."""
        configure_tutor(eingerichteter_pfad)
        voice = FakeVoice()
        oracle = RoutedProvider()
        marker = "UNTRUSTED-TEXT-OF-THE-BROWSER-54"
        with every_log_line() as lines:
            async for app, client in built(settings, clock, id_factory, voice, oracle):
                runs_before = app.state.datenbank.eine_zeile("SELECT COUNT(*) AS n FROM runs")["n"]
                answer = await client.post(TUTOR_TTS_PATH, json={"text": f"Say {marker}."})
                runs_after = app.state.datenbank.eine_zeile("SELECT COUNT(*) AS n FROM runs")["n"]

        assert answer.status_code == 200
        assert [call[0] for call in voice.speech_calls] == [f"Say {marker}."]
        assert oracle.call_count == 0
        assert runs_after == runs_before
        assert lines and not [line for line in lines if marker in line]


class TestTheFormulasOfOnePlace:
    """Order 49 §4: the catalog's way of speaking, read per call, at one place.

    What a formula becomes is held rule by rule in
    `tests/oracle/test_spoken_math.py`; here stands what only the built host can
    show — that the route speaks with the catalog **as it is stored now**, and
    that the rewriting has one definition and one caller.
    """

    async def test_the_provider_receives_the_catalogs_words(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice
    ) -> None:
        _, client = tutor

        answer = await client.post(TUTOR_TTS_PATH, json={"text": "Half: $\\frac{1}{2}$."})

        assert answer.status_code == 200
        assert [call[0] for call in voice.speech_calls] == [
            f"Half: {catalog_words('bruch', '1', '2')}."
        ]

    async def test_a_change_in_the_console_is_in_the_next_read_aloud(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice
    ) -> None:
        """No copy of the rules is held: what the operator sets is spoken by the
        next call, without a restart.
        """
        app, client = tutor
        record = next(
            record
            for record in documents()[SYMBOL_DOCUMENT]["symbole"]
            if record["speech"][SPOKEN_LANGUAGE]["mode"] == "name"
            and re.fullmatch(r"\\[A-Za-z]+", record["latex"])
        )
        renamed = copy.deepcopy(record["speech"][SPOKEN_LANGUAGE])
        renamed["primary"] = renamed["test"]["spoken"] = "a name set in the console"
        text = f"${record['latex']}$"

        await client.post(TUTOR_TTS_PATH, json={"text": text})
        verdict = set_symbol_checked(
            app.state.datenbank,
            SymbolChange(
                symbol_id=record["id"], texts={SPOKEN_LANGUAGE: LocaleTexts(speech=renamed)}
            ),
            now=JETZT,
        )
        await client.post(TUTOR_TTS_PATH, json={"text": text})

        assert verdict.accepted and verdict.changed
        assert [call[0] for call in voice.speech_calls] == [
            record["speech"][SPOKEN_LANGUAGE]["primary"],
            "a name set in the console",
        ]

    async def test_a_formula_no_one_would_write_is_a_refusal_and_never_a_500(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice
    ) -> None:
        """The text is the browser's. Thousands of nested braces fit into the
        body the route accepts; they are prepared without an error, and what
        comes out is longer than `tts.max_characters` — refused before the
        provider, like every text that is too long.
        """
        _, client = tutor
        text = "$" + "{" * 4000 + "x" + "}" * 4000 + "$"

        answer = await client.post(TUTOR_TTS_PATH, json={"text": text})

        assert answer.status_code == 422
        assert answer.json()["error"]["details"]["reason"] == "text_too_long"
        assert voice.speech_calls == []

    async def test_a_catalog_that_cannot_be_read_is_a_refusal_and_not_a_worse_voice(
        self, tutor: tuple[Any, httpx.AsyncClient], voice: FakeVoice
    ) -> None:
        """A speech column written past the host: the read-aloud does not fall
        back to spelling LaTeX without a word, and it is not a 500 — it is the
        refusal the catalog's own route gives, before the provider is asked.
        """
        app, client = tutor
        app.state.datenbank.ausfuehren(
            "UPDATE symbol_explanations SET speech = ? WHERE locale = ?", ("{", SPOKEN_LANGUAGE)
        )

        answer = await client.post(TUTOR_TTS_PATH, json={"text": "Half: $\\frac{1}{2}$."})

        assert answer.status_code == 503
        assert answer.json()["error"]["code"] == "service_not_ready"
        assert answer.json()["error"]["details"] == {
            "module": "tutor",
            "reason": "symbol_catalog_unreadable",
        }
        assert voice.speech_calls == []

    def test_the_preparation_is_defined_once_and_called_from_one_file(self) -> None:
        """"Die Ersetzung bleibt an genau einer Stelle" (order 49 §4) — read off
        every file of `app/`: the rewriting and the rules it works with are each
        defined in the one module, the rewriting is called by the read-aloud and
        the rules are built by the one file of `app/oracle` that reads the catalog.
        """
        defined: dict[str, list[str]] = {"prepare_spoken_text": [], "speech_rules": []}
        called: dict[str, list[str]] = {"prepare_spoken_text": [], "speech_rules": []}
        files = python_dateien("app")
        for path in files:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name in defined:
                    defined[node.name].append(path.name)
                if isinstance(node, ast.Call) and getattr(node.func, "id", None) in called:
                    called[node.func.id].append(path.name)

        assert defined == {
            "prepare_spoken_text": ["spoken_math.py"],
            "speech_rules": ["spoken_math.py"],
        }
        assert called == {
            "prepare_spoken_text": ["tutor_voice.py"],
            "speech_rules": ["symbol_catalog_view.py"],
        }


# --- 6. The console ----------------------------------------------------------------------------


class TestTheConsoleShowsTheAccess:
    async def test_whether_key_and_agent_id_are_set_and_where_they_come_from(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
    ) -> None:
        configure_tutor(eingerichteter_pfad)
        settings = admin_settings(
            eingerichteter_pfad, elevenlabs_api_key=SecretStr(TEST_ELEVENLABS_KEY)
        )
        async for app, _ in built(settings, clock, id_factory, FakeVoice()):
            async with admin_door(app) as door:
                keys = (await door.get(KEYS_PATH, headers=key_headers())).json()
                sheet = (await door.get(ENTRY_SHEET_PATH, headers=key_headers())).json()

        card = next(key for key in keys["keys"] if key["name"] == KEY_NAME)
        assert card["running"] == {
            "origin": "environment",
            "fingerprint": fingerprint(TEST_ELEVENLABS_KEY),
        }
        # Since order 56c a third member: which voice reads which language —
        # held in `tests/integration/test_read_aloud_voice.py`.
        assert sorted(keys["tutorAccess"]) == ["agentId", "key", "voices"]
        assert keys["tutorAccess"]["key"] == {
            "name": KEY_NAME,
            "set": True,
            "origin": "environment",
            "afterRestart": "environment",
            "takesEffect": "once_per_process",
        }
        assert keys["tutorAccess"]["agentId"] == {
            "row": AGENT_ROW,
            "set": True,
            "value": TEST_AGENT_ID,
            "origin": "config",
            "takesEffect": "per_request",
            "finding": None,
        }
        assert sheet["agent"] == {
            "row": AGENT_ROW,
            "set": True,
            "agentId": TEST_AGENT_ID,
            "finding": None,
        }

    async def test_unset_says_unset(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        async for app, _ in built(admin_settings(eingerichteter_pfad), clock, id_factory, None):
            async with admin_door(app) as door:
                keys = (await door.get(KEYS_PATH, headers=key_headers())).json()
                sheet = (await door.get(ENTRY_SHEET_PATH, headers=key_headers())).json()

        assert keys["tutorAccess"]["key"]["set"] is False
        assert keys["tutorAccess"]["key"]["origin"] == "none"
        assert keys["tutorAccess"]["agentId"]["set"] is False
        assert keys["tutorAccess"]["agentId"]["value"] is None
        assert sheet["agent"]["set"] is False

    def test_the_rows_of_the_client_flow_take_effect_per_request(self) -> None:
        # Six from order 54 to order 56c; then the voice and the model went and
        # the row that says how long the agent's voices are remembered came.
        assert len(CLIENT_FLOW_ROWS) == 5
        assert {setting.TAKES_EFFECT[key] for key in CLIENT_FLOW_ROWS} == {"per_request"}
        assert not set(CLIENT_FLOW_ROWS) & set(setting.NOT_SETTABLE)

    def test_the_page_says_it_in_words(self) -> None:
        from tests.baum import BAUM

        page = (BAUM / "app" / "admin" / "static" / "console.js").read_text(encoding="utf-8")

        assert "Tutor-Zugang (ElevenLabs)" in page
        assert "TIH_ELEVENLABS_API_KEY:" in page
        assert "Der Agent dieser Instanz" in page


class TestTheRowsAreDemandedAtStart:
    @pytest.mark.parametrize("key", CLIENT_FLOW_ROWS)
    def test_a_database_without_the_row_does_not_start(
        self, settings: Settings, eingerichteter_pfad: pathlib.Path, key: str
    ) -> None:
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            datenbank.ausfuehren("DELETE FROM config WHERE key = ?", (key,))

        with pytest.raises(KonfigurationsError, match="konfiguration-anlegen"):
            create_app(settings)

    def test_a_row_outside_its_range_does_not_start(
        self, settings: Settings, eingerichteter_pfad: pathlib.Path
    ) -> None:
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            datenbank.ausfuehren(
                "UPDATE config SET value = ? WHERE key = ?", ("agent id with blanks", AGENT_ROW)
            )

        with pytest.raises(KonfigurationsError, match=AGENT_ROW):
            create_app(settings)
