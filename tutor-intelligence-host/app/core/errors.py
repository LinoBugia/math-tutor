"""Einheitlicher, versionierter Fehlerumschlag.

Jede Fehlerantwort des Hosts — Validierung, unbekannte Route, zu grosser Body,
Timeout, Providerfehler, interner Fehler — hat exakt diese Form:

    {"error": {"code", "message", "request_id", "retryable", "details"}}

Zwei Regeln, die hier durchgesetzt werden und nicht an der Aufrufstelle:

1. `message` ist ein vorformulierter deutscher Text aus `MESSAGES`. Ein Aufrufer
   kann keinen Stacktrace, keinen Providertext und keinen Payload-Ausschnitt in
   die Antwort schreiben, weil er die Nachricht gar nicht liefert.
2. `details` traegt nur strukturierte, selbst erzeugte Metadaten (etwa welche
   Felder ungueltig waren) — niemals den Wert, der ankam. Ein Raster-base64 oder
   ein Prompt kann so nicht zurueckgespiegelt werden.

## Was Auftrag 30 entfernt hat

`session_not_found`. Er gehoerte dem Sitzungsmodell, und das ist mit Redesign
§9.1 entfallen: Es gibt keine Tutor- und keine Oracle-Sitzung mehr, deren
Abwesenheit dieser Code melden koennte. Ein Code in einer **geschlossenen**
Menge, den kein Pfad mehr erzeugt, ist keine harmlose Zeile — die Menge ist als
abschliessend dokumentiert, damit ein Client sie abbilden kann, und ein Eintrag
darin behauptet einen Zustand des Hosts.

Der Aufbau des Umschlags aendert sich dadurch nicht; `ERROR_CONTRACT` bleibt
`ai-math-tutor-error@v1`.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict

#: Version des Fehlerumschlags. Aendert sich der Aufbau, aendert sich diese Kennung.
ERROR_CONTRACT = "ai-math-tutor-error@v1"


class ErrorCode(StrEnum):
    """Alle Fehlercodes des Hosts. Geschlossene Menge, damit Clients sie abbilden koennen."""

    VALIDATION_FAILED = "validation_failed"
    CONTRACT_MISMATCH = "contract_mismatch"
    NOT_FOUND = "not_found"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    PAYLOAD_TOO_LARGE = "payload_too_large"
    UNSUPPORTED_MEDIA_TYPE = "unsupported_media_type"
    MALFORMED_BODY = "malformed_body"
    REQUEST_TIMEOUT = "request_timeout"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    PROVIDER_NOT_CONFIGURED = "provider_not_configured"
    SERVICE_NOT_READY = "service_not_ready"
    INTERNAL_ERROR = "internal_error"


#: Nutzertext je Code. Deutsch, ohne technische Innereien, ohne Payload.
MESSAGES: dict[ErrorCode, str] = {
    ErrorCode.VALIDATION_FAILED: "Die Anfrage ist ungueltig.",
    ErrorCode.CONTRACT_MISMATCH: "Die Vertragsversion der Anfrage passt nicht.",
    ErrorCode.NOT_FOUND: "Die angefragte Ressource existiert nicht.",
    ErrorCode.METHOD_NOT_ALLOWED: "Die HTTP-Methode ist fuer diese Route nicht erlaubt.",
    ErrorCode.PAYLOAD_TOO_LARGE: "Die Anfrage ist zu gross.",
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: "Der Medientyp der Anfrage wird nicht unterstuetzt.",
    ErrorCode.MALFORMED_BODY: "Der Anfragekoerper ist kein gueltiges JSON.",
    ErrorCode.REQUEST_TIMEOUT: "Die Anfrage hat das Zeitlimit ueberschritten.",
    ErrorCode.PROVIDER_UNAVAILABLE: "Der Dienst ist voruebergehend nicht verfuegbar.",
    ErrorCode.PROVIDER_NOT_CONFIGURED: "Der benoetigte Dienst ist nicht konfiguriert.",
    ErrorCode.SERVICE_NOT_READY: "Der Dienst ist nicht betriebsbereit.",
    ErrorCode.INTERNAL_ERROR: "Ein interner Fehler ist aufgetreten.",
}

#: HTTP-Status je Code.
STATUS: dict[ErrorCode, int] = {
    ErrorCode.VALIDATION_FAILED: 422,
    ErrorCode.CONTRACT_MISMATCH: 400,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.METHOD_NOT_ALLOWED: 405,
    ErrorCode.PAYLOAD_TOO_LARGE: 413,
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: 415,
    ErrorCode.MALFORMED_BODY: 400,
    ErrorCode.REQUEST_TIMEOUT: 504,
    ErrorCode.PROVIDER_UNAVAILABLE: 503,
    ErrorCode.PROVIDER_NOT_CONFIGURED: 503,
    ErrorCode.SERVICE_NOT_READY: 503,
    ErrorCode.INTERNAL_ERROR: 500,
}

#: Ob ein erneuter Versuch sinnvoll ist. Ein Client darf sich darauf verlassen.
RETRYABLE: dict[ErrorCode, bool] = {
    ErrorCode.VALIDATION_FAILED: False,
    ErrorCode.CONTRACT_MISMATCH: False,
    ErrorCode.NOT_FOUND: False,
    ErrorCode.METHOD_NOT_ALLOWED: False,
    ErrorCode.PAYLOAD_TOO_LARGE: False,
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: False,
    ErrorCode.MALFORMED_BODY: False,
    ErrorCode.REQUEST_TIMEOUT: True,
    ErrorCode.PROVIDER_UNAVAILABLE: True,
    ErrorCode.PROVIDER_NOT_CONFIGURED: False,
    ErrorCode.SERVICE_NOT_READY: True,
    ErrorCode.INTERNAL_ERROR: False,
}


class ErrorBody(BaseModel):
    """Inhalt des Fehlerumschlags."""

    model_config = ConfigDict(extra="forbid")

    code: ErrorCode
    message: str
    request_id: str
    retryable: bool
    details: dict[str, Any] | None = None


class ErrorEnvelope(BaseModel):
    """Aeussere Huelle jeder Fehlerantwort. Genau ein Feld: `error`."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorBody

    @classmethod
    def build(
        cls,
        code: ErrorCode,
        request_id: str,
        details: dict[str, Any] | None = None,
    ) -> ErrorEnvelope:
        return cls(
            error=ErrorBody(
                code=code,
                message=MESSAGES[code],
                request_id=request_id,
                retryable=RETRYABLE[code],
                details=details,
            )
        )


class HostError(Exception):
    """Fachlich gewollter Fehler.

    Traegt nur Code und selbst erzeugte `details`. Es gibt bewusst kein Feld fuer
    eine freie Nachricht: die kommt aus `MESSAGES` und kann damit nichts leaken.
    """

    def __init__(self, code: ErrorCode, details: dict[str, Any] | None = None) -> None:
        super().__init__(code.value)
        self.code = code
        self.details = details

    @property
    def status_code(self) -> int:
        return STATUS[self.code]

    def envelope(self, request_id: str) -> ErrorEnvelope:
        return ErrorEnvelope.build(self.code, request_id, self.details)


def error_responses(*codes: ErrorCode) -> dict[int | str, dict[str, Any]]:
    """OpenAPI-Beschreibung fuer die genannten Fehlercodes.

    Damit steht der Fehlervertrag im generierten Schema und ist dort pruefbar,
    statt nur in der Implementierung zu existieren.
    """
    responses: dict[int | str, dict[str, Any]] = {}
    for code in codes:
        status = STATUS[code]
        responses[status] = {
            "model": ErrorEnvelope,
            "description": MESSAGES[code],
        }
    return responses


__all__ = [
    "ERROR_CONTRACT",
    "MESSAGES",
    "RETRYABLE",
    "STATUS",
    "ErrorBody",
    "ErrorCode",
    "ErrorEnvelope",
    "HostError",
    "error_responses",
]
