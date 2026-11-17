"""Der Anthropic-Adapter über einen injizierten Fake-Transport.

Kein Netz, keine Kosten, kein Schlüssel. Geprüft wird, was der Adapter
**sendet** und wie er auf das reagiert, was zurückkommt — einschließlich der
Fälle, die im Betrieb wehtun: 429, 529, eine Ablehnung, ein abgeschnittener
JSON-Block.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic import SecretStr

from app.oracle.anthropic_provider import (
    ANTHROPIC_VERSION,
    SPEND_LIMIT_ERROR_CODE,
    AnthropicOracleProvider,
    TransportConnectionError,
    TransportResponse,
    TransportTimeoutError,
)
from app.oracle.provider import (
    ImageBlock,
    OracleProviderError,
    OracleProviderRequest,
    ProviderErrorCode,
    TextBlock,
)

SCHLUESSEL = SecretStr("test-nur-lokal")


class FakeTransport:
    """Nimmt einen POST entgegen und gibt eine vorbereitete Antwort zurück."""

    def __init__(self, antwort: TransportResponse | Exception) -> None:
        self._antwort = antwort
        self.calls: list[dict[str, Any]] = []

    async def post_json(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        timeout_seconds: float,
    ) -> TransportResponse:
        self.calls.append(
            {
                "url": url,
                "headers": headers,
                "payload": payload,
                "timeout_seconds": timeout_seconds,
            }
        )
        if isinstance(self._antwort, Exception):
            raise self._antwort
        return self._antwort


def messages_antwort(
    nutzlast: dict[str, Any] | str,
    *,
    status: int = 200,
    stop_reason: str = "end_turn",
    thinking_voran: bool = False,
    model: str = "fake-model-1",
) -> TransportResponse:
    """Baut eine Antwort in der Form der Messages-API."""
    text = nutzlast if isinstance(nutzlast, str) else json.dumps(nutzlast)
    inhalt: list[dict[str, Any]] = []
    if thinking_voran:
        inhalt.append({"type": "thinking", "thinking": "…"})
    inhalt.append({"type": "text", "text": text})
    koerper = {
        "model": model,
        "stop_reason": stop_reason,
        "content": inhalt,
        "usage": {"input_tokens": 1234, "output_tokens": 567},
    }
    return TransportResponse(status, json.dumps(koerper).encode("utf-8"))


def anfrage() -> OracleProviderRequest:
    return OracleProviderRequest(
        system_prompt="Du bist ein Testprompt.",
        user_blocks=[
            ImageBlock(media_type="image/png", data_base64="AAAA"),
            TextBlock(text="untrusted scene"),
        ],
        output_schema={"type": "object", "properties": {}, "additionalProperties": False},
        schema_name="test_schema",
        max_output_tokens=16000,
        timeout_seconds=60.0,
    )


def provider(transport: FakeTransport, **overrides: Any) -> AnthropicOracleProvider:
    felder: dict[str, Any] = {
        "api_key": SCHLUESSEL,
        "model": "fake-model-1",
        "transport": transport,
    }
    felder.update(overrides)
    return AnthropicOracleProvider(**felder)


class TestAnfrageaufbau:
    async def test_endpunkt_und_header(self) -> None:
        transport = FakeTransport(messages_antwort({"ok": True}))

        await provider(transport).complete(anfrage())

        aufruf = transport.calls[0]
        assert aufruf["url"] == "https://api.anthropic.com/v1/messages"
        assert aufruf["headers"]["anthropic-version"] == ANTHROPIC_VERSION
        assert aufruf["headers"]["x-api-key"] == "test-nur-lokal"
        assert aufruf["headers"]["content-type"] == "application/json"

    async def test_systemprompt_und_quelldaten_bleiben_getrennt(self) -> None:
        """Die technische Seite der Vertrauensgrenze."""
        transport = FakeTransport(messages_antwort({"ok": True}))

        await provider(transport).complete(anfrage())

        koerper = transport.calls[0]["payload"]
        assert koerper["system"] == [{"type": "text", "text": "Du bist ein Testprompt."}]
        assert "untrusted scene" not in json.dumps(koerper["system"])
        assert koerper["messages"][0]["role"] == "user"

    async def test_bild_wird_als_base64_quelle_gesendet(self) -> None:
        transport = FakeTransport(messages_antwort({"ok": True}))

        await provider(transport).complete(anfrage())

        bloecke = transport.calls[0]["payload"]["messages"][0]["content"]
        assert bloecke[0] == {
            "type": "image",
            "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"},
        }
        assert bloecke[1] == {"type": "text", "text": "untrusted scene"}

    async def test_structured_output_wird_erzwungen(self) -> None:
        transport = FakeTransport(messages_antwort({"ok": True}))

        await provider(transport).complete(anfrage())

        format_block = transport.calls[0]["payload"]["output_config"]["format"]
        assert format_block["type"] == "json_schema"
        assert format_block["schema"]["additionalProperties"] is False

    async def test_format_traegt_kein_name_feld(self) -> None:
        """Entscheidung L6: `name` steht nicht in der Parameterreferenz.

        Ein unbekanntes Feld im Anfragekoerper waere der einzige belastbare
        400-Kandidat — und ein 400 erschiene im Host als `internal_error`, also
        nicht als Schemaproblem erkennbar.
        """
        transport = FakeTransport(messages_antwort({"ok": True}))

        await provider(transport).complete(anfrage())

        format_block = transport.calls[0]["payload"]["output_config"]["format"]
        assert set(format_block) == {"type", "schema"}
        assert "test_schema" not in json.dumps(transport.calls[0]["payload"])

    async def test_kein_thinking_feld(self) -> None:
        """Das Modell ist konfigurierbar; ein fester Wert waere bei falscher Wahl ein 400."""
        transport = FakeTransport(messages_antwort({"ok": True}))

        await provider(transport).complete(anfrage())

        assert "thinking" not in transport.calls[0]["payload"]

    async def test_effort_nur_wenn_konfiguriert(self) -> None:
        ohne = FakeTransport(messages_antwort({"ok": True}))
        await provider(ohne).complete(anfrage())
        assert "effort" not in ohne.calls[0]["payload"]["output_config"]

        mit = FakeTransport(messages_antwort({"ok": True}))
        await provider(mit, effort="high").complete(anfrage())
        assert mit.calls[0]["payload"]["output_config"]["effort"] == "high"

    async def test_zeitgrenze_wird_durchgereicht(self) -> None:
        transport = FakeTransport(messages_antwort({"ok": True}))

        await provider(transport).complete(anfrage())

        assert transport.calls[0]["timeout_seconds"] == 60.0

    async def test_ohne_modell_gibt_es_keinen_adapter(self) -> None:
        """Kein stiller `latest`-Wechsel: die Modell-ID ist Pflicht (Spec §8)."""
        with pytest.raises(ValueError, match="Modell-ID"):
            provider(FakeTransport(messages_antwort({"ok": True})), model="")

    async def test_eigene_basis_url_wird_benutzt(self) -> None:
        transport = FakeTransport(messages_antwort({"ok": True}))

        await provider(transport, base_url="https://gateway.test/").complete(anfrage())

        assert transport.calls[0]["url"] == "https://gateway.test/v1/messages"


class TestAntwortverarbeitung:
    async def test_nutzlast_wird_geparst(self) -> None:
        transport = FakeTransport(messages_antwort({"documentType": "worksheet"}))

        ergebnis = await provider(transport).complete(anfrage())

        assert ergebnis.payload == {"documentType": "worksheet"}
        assert ergebnis.provider == "anthropic"
        assert ergebnis.latency_ms >= 0

    async def test_thinkingblock_wird_uebersprungen(self) -> None:
        """Der erste Block ist nicht zwingend Text."""
        transport = FakeTransport(messages_antwort({"ok": True}, thinking_voran=True))

        ergebnis = await provider(transport).complete(anfrage())

        assert ergebnis.payload == {"ok": True}

    async def test_modell_der_antwort_gewinnt(self) -> None:
        """Im Evalprotokoll soll stehen, was tatsaechlich geantwortet hat."""
        transport = FakeTransport(messages_antwort({"ok": True}, model="fake-model-2"))

        ergebnis = await provider(transport).complete(anfrage())

        assert ergebnis.model == "fake-model-2"

    async def test_verbrauchszahlen_werden_uebernommen(self) -> None:
        transport = FakeTransport(messages_antwort({"ok": True}))

        ergebnis = await provider(transport).complete(anfrage())

        assert ergebnis.usage.input_tokens == 1234
        assert ergebnis.usage.output_tokens == 567

    async def test_fehlende_verbrauchszahlen_sind_kein_fehler(self) -> None:
        koerper = {
            "model": "m",
            "stop_reason": "end_turn",
            "content": [{"type": "text", "text": "{}"}],
        }
        transport = FakeTransport(TransportResponse(200, json.dumps(koerper).encode()))

        ergebnis = await provider(transport).complete(anfrage())

        assert ergebnis.usage.input_tokens is None


class TestFehlerpfade:
    @pytest.mark.parametrize(
        ("status", "erwartet"),
        [
            (401, ProviderErrorCode.NOT_CONFIGURED),
            (403, ProviderErrorCode.NOT_CONFIGURED),
            (408, ProviderErrorCode.TIMEOUT),
            (429, ProviderErrorCode.RATE_LIMITED),
            (500, ProviderErrorCode.UNAVAILABLE),
            (529, ProviderErrorCode.UNAVAILABLE),
            (400, ProviderErrorCode.INVALID_REQUEST),
            (404, ProviderErrorCode.INVALID_REQUEST),
        ],
    )
    async def test_httpstatus_wird_abgebildet(
        self, status: int, erwartet: ProviderErrorCode
    ) -> None:
        transport = FakeTransport(TransportResponse(status, b'{"type":"error"}'))

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.code is erwartet
        assert fehler.value.status_code == status

    async def test_ein_400_ist_nicht_wiederholbar(self) -> None:
        """Ein identischer zweiter Versuch scheitert genauso."""
        transport = FakeTransport(TransportResponse(400, b"{}"))

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.retryable is False

    async def test_ein_429_ist_wiederholbar(self) -> None:
        transport = FakeTransport(TransportResponse(429, b"{}"))

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.retryable is True

    async def test_timeout_des_transports(self) -> None:
        transport = FakeTransport(TransportTimeoutError())

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.code is ProviderErrorCode.TIMEOUT

    async def test_verbindungsfehler_des_transports(self) -> None:
        transport = FakeTransport(TransportConnectionError())

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.code is ProviderErrorCode.UNAVAILABLE

    async def test_ablehnung_wird_gemeldet(self) -> None:
        transport = FakeTransport(messages_antwort({"ok": True}, stop_reason="refusal"))

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.code is ProviderErrorCode.REFUSED

    async def test_abgeschnittene_ausgabe_wird_gemeldet(self) -> None:
        """`max_tokens` heisst: Der JSON-Block ist unvollstaendig."""
        transport = FakeTransport(messages_antwort('{"unvollstaendig":', stop_reason="max_tokens"))

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.code is ProviderErrorCode.INVALID_OUTPUT

    async def test_kein_json_im_textblock(self) -> None:
        transport = FakeTransport(messages_antwort("Hier ist Ihre Loesung!"))

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.code is ProviderErrorCode.INVALID_OUTPUT

    async def test_json_ist_kein_objekt(self) -> None:
        transport = FakeTransport(messages_antwort("[1, 2, 3]"))

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.code is ProviderErrorCode.INVALID_OUTPUT

    async def test_antwort_ohne_textblock(self) -> None:
        koerper = {"model": "m", "stop_reason": "end_turn", "content": []}
        transport = FakeTransport(TransportResponse(200, json.dumps(koerper).encode()))

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.code is ProviderErrorCode.INVALID_OUTPUT

    async def test_kaputter_antwortkoerper(self) -> None:
        transport = FakeTransport(TransportResponse(200, b"<html>Gateway</html>"))

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.code is ProviderErrorCode.INVALID_OUTPUT

    async def test_der_adapter_wiederholt_nicht_selbst(self) -> None:
        """Wiederholung entscheidet der Service — sonst saehe niemand, wie oft."""
        transport = FakeTransport(TransportResponse(429, b"{}"))

        with pytest.raises(OracleProviderError):
            await provider(transport).complete(anfrage())

        assert len(transport.calls) == 1


class TestWartehinweisUndAusgabengrenze:
    """Entscheidung L7: `retry-after` durchreichen, Ausgabengrenze nicht wiederholen.

    Der Adapter **liest** hier nur; ob und wie lange tatsaechlich gewartet wird,
    entscheidet der Service anhand seines Zeitbudgets
    (`tests/oracle/test_retry_budget.py`).
    """

    async def test_retry_after_wird_als_sekundenzahl_durchgereicht(self) -> None:
        transport = FakeTransport(
            TransportResponse(429, b"{}", {"retry-after": "12"})
        )

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.retry_after_seconds == 12.0
        assert fehler.value.retryable is True

    async def test_headername_ist_schreibungsunabhaengig(self) -> None:
        transport = FakeTransport(
            TransportResponse(429, b"{}", {"Retry-After": "3.5"})
        )

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.retry_after_seconds == 3.5

    async def test_ohne_header_gibt_es_keinen_wartehinweis(self) -> None:
        transport = FakeTransport(TransportResponse(429, b"{}"))

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.retry_after_seconds is None

    @pytest.mark.parametrize(
        "wert",
        ["Wed, 21 Oct 2026 07:28:00 GMT", "bald", "", "-5", "NaN", "Infinity"],
    )
    async def test_unlesbarer_wartehinweis_wird_verworfen(self, wert: str) -> None:
        """Kein Hinweis ist besser als ein geratener.

        Die HTTP-Datumsform waere nur mit einer Annahme ueber die Uhr des
        Anbieters zu deuten; eine falsch gedeutete Wartezeit waere Stunden lang.
        """
        transport = FakeTransport(TransportResponse(429, b"{}", {"retry-after": wert}))

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.retry_after_seconds is None

    @pytest.mark.parametrize(
        "koerper",
        [
            {"details": {"error_code": SPEND_LIMIT_ERROR_CODE}},
            {"error": {"details": {"error_code": SPEND_LIMIT_ERROR_CODE}}},
        ],
    )
    async def test_ausgabengrenze_ist_nicht_wiederholbar(
        self, koerper: dict[str, Any]
    ) -> None:
        """Die Obergrenze gilt fuer den Kalendermonat — ein zweiter Versuch ist wertlos."""
        transport = FakeTransport(
            TransportResponse(429, json.dumps(koerper).encode("utf-8"))
        )

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.code is ProviderErrorCode.RATE_LIMITED
        assert fehler.value.spend_limit_reached is True
        assert fehler.value.retryable is False

    async def test_gewoehnliche_ratenbegrenzung_bleibt_wiederholbar(self) -> None:
        koerper = {"error": {"type": "rate_limit_error", "message": "slow down"}}
        transport = FakeTransport(
            TransportResponse(429, json.dumps(koerper).encode("utf-8"))
        )

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.spend_limit_reached is False
        assert fehler.value.retryable is True

    @pytest.mark.parametrize(
        "koerper",
        [
            b"<html>Gateway</html>",
            b"[]",
            b'{"details": {"error_code": "irgendein_anderer_code"}}',
            b'{"details": {"error_code": 42}}',
            b'{"error_code": "enforced_spend_limit_reached"}',
            b'{"message": "enforced_spend_limit_reached"}',
        ],
    )
    async def test_nur_die_allowlist_zaehlt(self, koerper: bytes) -> None:
        """Weder ein fremder Code noch ein Vorkommen an einer anderen Stelle zaehlt.

        Ein rekursives Durchsuchen des Koerpers waere genau die Durchreiche, die
        der Adapter nicht haben darf.
        """
        transport = FakeTransport(TransportResponse(429, koerper))

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.spend_limit_reached is False

    async def test_nur_ein_429_wird_auf_die_ausgabengrenze_geprueft(self) -> None:
        """Ein 400 mit derselben Kennung bleibt ein nicht wiederholbarer 400."""
        koerper = json.dumps({"details": {"error_code": SPEND_LIMIT_ERROR_CODE}})
        transport = FakeTransport(TransportResponse(400, koerper.encode("utf-8")))

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert fehler.value.code is ProviderErrorCode.INVALID_REQUEST
        assert fehler.value.spend_limit_reached is False

    async def test_der_fehler_traegt_die_kennung_nicht_als_text(self) -> None:
        """Ausgelesen wird ein `bool`, nicht der gefundene String."""
        koerper = json.dumps(
            {
                "details": {"error_code": SPEND_LIMIT_ERROR_CODE},
                "message": "Your organization has hit its spend limit for AAAA.",
            }
        )
        transport = FakeTransport(TransportResponse(429, koerper.encode("utf-8")))

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert str(fehler.value) == "rate_limited"
        assert SPEND_LIMIT_ERROR_CODE not in str(fehler.value)
        assert "AAAA" not in str(fehler.value)


class TestSchluesselschutz:
    def test_schluessel_erscheint_nicht_in_der_darstellung(self) -> None:
        """`SecretStr` statt `str`: Ein Repr in einem Log waere sonst der Schluessel."""
        adapter = provider(FakeTransport(messages_antwort({"ok": True})))

        assert "test-nur-lokal" not in repr(adapter.__dict__)

    async def test_leerer_schluessel_heisst_nicht_konfiguriert(self) -> None:
        adapter = provider(
            FakeTransport(messages_antwort({"ok": True})), api_key=SecretStr("")
        )

        assert adapter.available is False
        with pytest.raises(OracleProviderError) as fehler:
            await adapter.complete(anfrage())
        assert fehler.value.code is ProviderErrorCode.NOT_CONFIGURED

    async def test_ohne_schluessel_wird_nichts_gesendet(self) -> None:
        transport = FakeTransport(messages_antwort({"ok": True}))
        adapter = provider(transport, api_key=SecretStr(""))

        with pytest.raises(OracleProviderError):
            await adapter.complete(anfrage())

        assert transport.calls == []

    async def test_fehler_traegt_keinen_anbietertext(self) -> None:
        """Ein Anbieter darf zitieren, was er empfangen hat — das waere unser Bild."""
        transport = FakeTransport(
            TransportResponse(400, b'{"error":{"message":"invalid image data AAAA"}}')
        )

        with pytest.raises(OracleProviderError) as fehler:
            await provider(transport).complete(anfrage())

        assert "AAAA" not in str(fehler.value)
        assert str(fehler.value) == "invalid_request"
