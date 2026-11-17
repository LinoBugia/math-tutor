"""Der Fehlerumschlag als Vertrag.

Ein Client kann sich nur dann auf `code` und `retryable` verlassen, wenn beides
für jeden Fehler des Hosts definiert ist — nicht nur für die gerade
implementierten Pfade.
"""

from __future__ import annotations

import pytest

from app.core.errors import (
    ERROR_CONTRACT,
    MESSAGES,
    RETRYABLE,
    STATUS,
    ErrorCode,
    ErrorEnvelope,
    HostError,
)


def test_kennung_des_umschlags_ist_versioniert() -> None:
    assert ERROR_CONTRACT == "ai-math-tutor-error@v1"


@pytest.mark.parametrize("code", list(ErrorCode))
def test_jeder_code_hat_text_status_und_retry_aussage(code: ErrorCode) -> None:
    """Lücken hier würden erst im Fehlerfall auffallen — dem schlechtesten Moment."""
    assert code in MESSAGES
    assert code in STATUS
    assert code in RETRYABLE
    assert 400 <= STATUS[code] <= 599


@pytest.mark.parametrize("code", list(ErrorCode))
def test_kein_text_verraet_interna(code: ErrorCode) -> None:
    """Die Texte sind für Lernende und Client gedacht, nicht für Debugging."""
    text = MESSAGES[code].lower()
    for verboten in ("traceback", "exception", "/users/", "line ", "sql", "key"):
        assert verboten not in text


def test_umschlag_hat_genau_die_vereinbarten_felder() -> None:
    envelope = ErrorEnvelope.build(ErrorCode.PROVIDER_UNAVAILABLE, "req-1")
    payload = envelope.model_dump(mode="json")

    assert set(payload) == {"error"}
    assert set(payload["error"]) == {"code", "message", "request_id", "retryable", "details"}
    assert payload["error"]["code"] == "provider_unavailable"
    assert payload["error"]["retryable"] is True
    assert payload["error"]["details"] is None


def test_hosterror_kann_keinen_freien_text_transportieren() -> None:
    """Absicht: `HostError` nimmt keine Nachricht entgegen.

    Gäbe es das Feld, würde früher oder später ein Providertext oder ein
    Payload-Ausschnitt hineingereicht. Der Text kommt ausschließlich aus
    `MESSAGES` und ist damit geprüft.
    """
    fehler = HostError(ErrorCode.INTERNAL_ERROR, {"module": "oracle"})
    umschlag = fehler.envelope("req-2").model_dump(mode="json")

    assert umschlag["error"]["message"] == MESSAGES[ErrorCode.INTERNAL_ERROR]
    assert umschlag["error"]["details"] == {"module": "oracle"}
    assert fehler.status_code == 500


def test_wiederholbarkeit_ist_fachlich_gesetzt() -> None:
    """Ein Client, der blind wiederholt, muss bei diesen Codes aufhören."""
    assert RETRYABLE[ErrorCode.VALIDATION_FAILED] is False
    assert RETRYABLE[ErrorCode.CONTRACT_MISMATCH] is False
    assert RETRYABLE[ErrorCode.PAYLOAD_TOO_LARGE] is False
    assert RETRYABLE[ErrorCode.PROVIDER_NOT_CONFIGURED] is False
    assert RETRYABLE[ErrorCode.REQUEST_TIMEOUT] is True
    assert RETRYABLE[ErrorCode.PROVIDER_UNAVAILABLE] is True
