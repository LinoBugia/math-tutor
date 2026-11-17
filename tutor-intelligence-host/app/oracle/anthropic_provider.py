"""Anthropic-Adapter über einen injizierten Transport (Auftrag 14 §10).

**Warum kein SDK.** Das offizielle `anthropic`-Paket wäre der Normalweg. Zwei
eingefrorene Grenzen verhindern es in Welle B: `pyproject.toml` und `uv.lock`
sind gesperrt, und `tests/contract/test_module_boundaries.py` verbietet den
Import jedes Provider-SDK irgendwo im Host. Auftrag 14 §10 nennt das
ausdrücklich als bekannte Integrationsblockade und verlangt genau das, was hier
steht: die fachliche Implementierung vollständig, der Transport injiziert.

Der Adapter spricht deshalb die Messages-API roh und kennt keine
HTTP-Bibliothek. Er bekommt einen `AsyncHttpTransport` — im Test ein Fake, nach
der Freigabe eine dünne `httpx`-Hülle von etwa fünfzehn Zeilen. Der serielle
Integrationsauftrag in `docs/oracle-modul.md` empfiehlt, an dieser Stelle auf das
offizielle SDK zu wechseln, sobald eine Runtime-Dependency freigegeben ist.

**Was der Adapter nicht tut.** Er loggt nichts, er wiederholt nichts und er
interpretiert keine Mathematik. Wiederholung und Fehlerabbildung entscheidet
`app/oracle/service.py`; ein Adapter, der still nachfasst, verdoppelt Kosten
ohne dass es jemand sieht.
"""

from __future__ import annotations

import json
import math
import time
from typing import Any, Protocol

from pydantic import SecretStr

from app.oracle.provider import (
    ContentBlock,
    DocumentBlock,
    ImageBlock,
    OracleProviderError,
    OracleProviderRequest,
    OracleProviderResult,
    ProviderErrorCode,
    ProviderUsage,
    TextBlock,
)

#: Öffentlicher Endpunkt der Messages-API. Über `base_url` überschreibbar.
DEFAULT_BASE_URL = "https://api.anthropic.com"

#: Versionsheader der Messages-API.
ANTHROPIC_VERSION = "2023-06-01"

#: Anbietername in den Dienstmetadaten.
PROVIDER_NAME = "anthropic"

#: Headername des verbindlichen Wartehinweises bei 429.
RETRY_AFTER_HEADER = "retry-after"

#: Die eine maschinenlesbare Fehlerkennung, die den Adapter verlassen darf.
SPEND_LIMIT_ERROR_CODE = "enforced_spend_limit_reached"

#: Allowlist der auslesbaren Fehlerkennungen. Eine Allowlist und keine
#: Durchreiche: Was hier nicht steht, wird verworfen — insbesondere jeder
#: Anbietertext und jeder Antwortkoerper.
ALLOWED_ERROR_CODES: frozenset[str] = frozenset({SPEND_LIMIT_ERROR_CODE})

#: Die beiden Stellen, an denen die Kennung im Fehlerkoerper stehen kann.
#:
#: Die Dokumentation nennt `details.error_code`; die uebliche Fehlerhuelle der
#: Messages-API schachtelt Fehler zusaetzlich unter `error`. Welche Form real
#: ankommt, ist ohne Provideraufruf nicht feststellbar (Entscheidung L2) —
#: deshalb sind beide Pfade ausdruecklich benannt statt frei gesucht. Ein
#: rekursives Durchsuchen des Koerpers waere genau die Durchreiche, die hier
#: nicht entstehen darf.
_ERROR_CODE_PATHS: tuple[tuple[str, ...], ...] = (
    ("details", "error_code"),
    ("error", "details", "error_code"),
)


class TransportError(Exception):
    """Der Transport kam nicht bis zu einer HTTP-Antwort."""


class TransportTimeoutError(TransportError):
    """Zeitgrenze überschritten."""


class TransportConnectionError(TransportError):
    """Verbindung nicht zustande gekommen oder abgebrochen."""


class TransportResponse:
    """Eine HTTP-Antwort, reduziert auf das, was der Adapter braucht.

    Header sind seit der `retry-after`-Auswertung Teil davon. Sie werden auf
    Kleinschreibung normalisiert, weil HTTP-Headernamen ohne Rücksicht auf
    Groß- und Kleinschreibung gelten, ein einfaches `dict` aus einem Transport
    aber nicht.
    """

    def __init__(
        self,
        status_code: int,
        body: bytes,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.body = body
        self.headers: dict[str, str] = {
            name.lower(): wert for name, wert in (headers or {}).items()
        }

    def json(self) -> Any:
        """Parst den Körper. Wirft `ValueError`, wenn es kein JSON ist."""
        return json.loads(self.body)


class AsyncHttpTransport(Protocol):
    """Minimaler HTTP-Port.

    Absichtlich eine einzige Methode: Alles, was der Adapter braucht, ist ein
    POST mit JSON-Körper und Zeitgrenze. Eine größere Schnittstelle wäre eine
    Vorwegnahme der HTTP-Bibliothek, die später gewählt wird.
    """

    async def post_json(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        timeout_seconds: float,
    ) -> TransportResponse: ...


class AnthropicOracleProvider:
    """Erfüllt `OracleProvider` gegen die Anthropic Messages-API."""

    def __init__(
        self,
        *,
        api_key: SecretStr,
        model: str,
        transport: AsyncHttpTransport,
        base_url: str = DEFAULT_BASE_URL,
        effort: str | None = None,
    ) -> None:
        if not model:
            # Ohne exakte Modell-ID gibt es keinen Aufruf. Ein Vorgabemodell hier
            # wäre genau der stille `latest`-Wechsel, den Spec §8 verbietet.
            raise ValueError("Eine exakte Modell-ID ist erforderlich.")
        self._api_key = api_key
        self._model = model
        self._transport = transport
        self._base_url = base_url.rstrip("/")
        self._effort = effort

    @property
    def provider(self) -> str:
        return PROVIDER_NAME

    @property
    def model(self) -> str:
        return self._model

    @property
    def available(self) -> bool:
        return bool(self._api_key.get_secret_value())

    async def aclose(self) -> None:
        """Gibt die Verbindungen des Transports frei, wenn er welche hält.

        Der Host braucht das nicht: Sein Prozess lebt genauso lange wie der
        Provider, und beim Herunterfahren räumt das Betriebssystem auf. Ein
        **Einzellauf** braucht es — er baut den echten Zweig, macht einen Lauf
        und endet; ein offen gelassener Verbindungspool erzeugt dann eine
        Warnung an einer Stelle, an der niemand sie erwartet.

        `getattr` statt einer Erweiterung des Ports: `AsyncHttpTransport` ist
        bewusst eine einzige Methode (siehe dort). Ein zweiter Pflichteintrag
        wäre eine Vorwegnahme der HTTP-Bibliothek, und ein Test-Fake müsste ihn
        mitschleppen, ohne etwas zu schliessen.
        """
        schliessen = getattr(self._transport, "aclose", None)
        if callable(schliessen):
            await schliessen()

    async def complete(self, request: OracleProviderRequest) -> OracleProviderResult:
        """Führt genau einen Lauf aus und gibt die geparste Nutzlast zurück."""
        if not self.available:
            raise OracleProviderError(ProviderErrorCode.NOT_CONFIGURED)

        payload = self._baue_koerper(request)
        beginn = time.perf_counter()
        try:
            antwort = await self._transport.post_json(
                url=f"{self._base_url}/v1/messages",
                headers=self._baue_header(),
                payload=payload,
                timeout_seconds=request.timeout_seconds,
            )
        except TransportTimeoutError as fehler:
            raise OracleProviderError(ProviderErrorCode.TIMEOUT) from fehler
        except TransportError as fehler:
            raise OracleProviderError(ProviderErrorCode.UNAVAILABLE) from fehler
        dauer_ms = (time.perf_counter() - beginn) * 1000

        if antwort.status_code != 200:
            raise _fehler_fuer(antwort)

        return self._lies_antwort(antwort, dauer_ms)

    # --- Anfrage ----------------------------------------------------------------

    def _baue_header(self) -> dict[str, str]:
        return {
            "content-type": "application/json",
            "x-api-key": self._api_key.get_secret_value(),
            "anthropic-version": ANTHROPIC_VERSION,
        }

    def _baue_koerper(self, request: OracleProviderRequest) -> dict[str, Any]:
        """Baut den Anfragekörper der Messages-API.

        `system` und `messages` bleiben getrennt: Der Systemprompt kommt aus der
        Promptdatei, die Quelldaten stehen ausschließlich im Userturn. Diese
        Trennung ist die technische Seite der Vertrauensgrenze.

        `thinking` wird bewusst **nicht** gesetzt. Das Modell kommt aus
        `TIH_ORACLE_MODEL` und ist damit frei wählbar; die zulässige
        Thinking-Konfiguration unterscheidet sich zwischen Modellgenerationen,
        und ein fest gesetzter Wert würde bei der falschen Wahl die ganze Route
        mit einem 400 lahmlegen. Ohne das Feld gilt jeweils die Vorgabe des
        Modells.
        """
        # `format` trägt ausschließlich `type` und `schema`. Ein zusätzliches
        # `name` steht nicht in der offiziellen Parameterreferenz; ob es
        # ignoriert oder mit 400 abgewiesen wird, ist nicht dokumentiert. Ein
        # 400 käme im Host als `internal_error` an und wäre als Schemaproblem
        # nicht erkennbar — deshalb wird das Feld nicht gesendet (Entscheidung
        # L6). `request.schema_name` bleibt als Dienstmetadatum bestehen; es
        # benennt das erwartete Ausgabeschema für Logs und Evals.
        output_config: dict[str, Any] = {
            "format": {
                "type": "json_schema",
                "schema": request.output_schema,
            }
        }
        if self._effort is not None:
            output_config["effort"] = self._effort

        return {
            "model": self._model,
            "max_tokens": request.max_output_tokens,
            "system": [{"type": "text", "text": request.system_prompt}],
            "messages": [
                {
                    "role": "user",
                    "content": [_block_als_json(block) for block in request.user_blocks],
                }
            ],
            "output_config": output_config,
        }

    # --- Antwort ----------------------------------------------------------------

    def _lies_antwort(self, antwort: TransportResponse, dauer_ms: float) -> OracleProviderResult:
        """Liest die strukturierte Ausgabe aus der Antwort.

        Jeder Fehlgriff endet in `INVALID_OUTPUT` und niemals in einer
        Teilinterpretation: Ein halb geparster Lösungsblock wäre schlimmer als
        gar keiner.
        """
        try:
            koerper = antwort.json()
        except ValueError as fehler:
            raise OracleProviderError(ProviderErrorCode.INVALID_OUTPUT) from fehler
        if not isinstance(koerper, dict):
            raise OracleProviderError(ProviderErrorCode.INVALID_OUTPUT)

        stop_grund = koerper.get("stop_reason")
        if stop_grund == "refusal":
            raise OracleProviderError(ProviderErrorCode.REFUSED)
        if stop_grund == "max_tokens":
            # Die JSON-Ausgabe ist dann abgeschnitten. Ausdrücklich melden, statt
            # am unvollständigen Text zu scheitern und `invalid_output` zu raten.
            raise OracleProviderError(ProviderErrorCode.INVALID_OUTPUT)

        text = _erster_textblock(koerper.get("content"))
        if text is None:
            raise OracleProviderError(ProviderErrorCode.INVALID_OUTPUT)

        try:
            nutzlast = json.loads(text)
        except ValueError as fehler:
            raise OracleProviderError(ProviderErrorCode.INVALID_OUTPUT) from fehler
        if not isinstance(nutzlast, dict):
            raise OracleProviderError(ProviderErrorCode.INVALID_OUTPUT)

        return OracleProviderResult(
            payload=nutzlast,
            provider=PROVIDER_NAME,
            # Das Modell der Antwort, nicht das angefragte: Beide sind
            # normalerweise gleich, und wenn nicht, soll im Evalprotokoll stehen,
            # was tatsächlich geantwortet hat.
            model=str(koerper.get("model") or self._model),
            latency_ms=dauer_ms,
            usage=_lies_verbrauch(koerper.get("usage")),
        )


# --- Hilfsfunktionen ------------------------------------------------------------


def _block_als_json(block: ContentBlock) -> dict[str, Any]:
    """Übersetzt einen Inhaltsblock in die Form der Messages-API."""
    if isinstance(block, ImageBlock):
        return {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": block.media_type,
                "data": block.data_base64,
            },
        }
    if isinstance(block, DocumentBlock):
        # Eigener Blocktyp `document`, nicht `image`. Primaerquelle 2026-09-06:
        # `https://platform.claude.com/docs/en/build-with-claude/pdf-support`.
        return {
            "type": "document",
            "source": {
                "type": "base64",
                "media_type": block.media_type,
                "data": block.data_base64,
            },
        }
    if isinstance(block, TextBlock):
        return {"type": "text", "text": block.text}
    raise TypeError(f"Unbekannter Inhaltsblock: {type(block).__name__}")


def _erster_textblock(content: Any) -> str | None:
    """Findet den ersten Textblock der Antwort.

    Der erste Block ist nicht zwingend Text: Denkende Modelle stellen
    `thinking`-Blöcke voran. Deshalb wird gesucht und nicht indiziert.
    """
    if not isinstance(content, list):
        return None
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text":
            text = block.get("text")
            if isinstance(text, str):
                return text
    return None


def _lies_verbrauch(usage: Any) -> ProviderUsage:
    """Liest Tokenzähler, wenn sie vorhanden und plausibel sind."""
    if not isinstance(usage, dict):
        return ProviderUsage()
    return ProviderUsage(
        input_tokens=_als_int(usage.get("input_tokens")),
        output_tokens=_als_int(usage.get("output_tokens")),
    )


def _als_int(wert: Any) -> int | None:
    return wert if isinstance(wert, int) and not isinstance(wert, bool) else None


def _fehler_fuer(antwort: TransportResponse) -> OracleProviderError:
    """Baut den Providerfehler zu einer Nicht-200-Antwort.

    Genau zwei Angaben werden der Antwort entnommen, beide maschinenlesbar und
    beide eng begrenzt: der Wartehinweis aus `retry-after` und die Frage, ob die
    Ausgabenobergrenze des Kontos erreicht ist. Weder Anbietertext noch
    Antwortkoerper verlassen diese Funktion.
    """
    code = _fehlercode_fuer(antwort.status_code)
    return OracleProviderError(
        code,
        antwort.status_code,
        retry_after_seconds=_lies_retry_after(antwort.headers),
        spend_limit_reached=(
            code is ProviderErrorCode.RATE_LIMITED and _ist_ausgabengrenze(antwort.body)
        ),
    )


def _lies_retry_after(headers: dict[str, str]) -> float | None:
    """Liest `retry-after` als Sekundenzahl.

    Nur die Delta-Sekunden-Form wird angenommen. Die ebenfalls zulaessige
    HTTP-Datumsform wird bewusst ignoriert statt geraten: Sie verlangte eine
    Annahme ueber die Uhr des Anbieters, und ein falsch geparstes Datum waere
    eine Wartezeit von Stunden. Kein Hinweis ist besser als ein erfundener.
    """
    roh = headers.get(RETRY_AFTER_HEADER)
    if roh is None:
        return None
    try:
        sekunden = float(roh.strip())
    except (TypeError, ValueError):
        return None
    if not math.isfinite(sekunden) or sekunden < 0:
        return None
    return sekunden


def _ist_ausgabengrenze(body: bytes) -> bool:
    """Ob der Fehlerkoerper die Kennung der Ausgabenobergrenze traegt.

    Gelesen wird ausschliesslich an zwei benannten Pfaden, und der gefundene
    Wert muss in der Allowlist stehen. Der Rueckgabewert ist ein `bool` — der
    gelesene String selbst wird nirgends gespeichert, weitergereicht oder
    geloggt.
    """
    try:
        geparst = json.loads(body)
    except (ValueError, TypeError):
        return False

    for pfad in _ERROR_CODE_PATHS:
        knoten: Any = geparst
        for schluessel in pfad:
            if not isinstance(knoten, dict):
                knoten = None
                break
            knoten = knoten.get(schluessel)
        if isinstance(knoten, str) and knoten in ALLOWED_ERROR_CODES:
            return True
    return False


def _fehlercode_fuer(status_code: int) -> ProviderErrorCode:
    """Bildet den HTTP-Status auf einen Providerfehlercode ab.

    Die Trennung zwischen `INVALID_REQUEST` und `UNAVAILABLE` ist die
    entscheidende: Ein 400 wegen eines abgelehnten Schemas wiederholt sich
    identisch, ein 529 nicht. Ein Wiederholungsversuch auf einen 400 wäre
    verdoppelter Aufwand ohne jede Aussicht.
    """
    if status_code in {401, 403}:
        return ProviderErrorCode.NOT_CONFIGURED
    if status_code == 408:
        return ProviderErrorCode.TIMEOUT
    if status_code == 429:
        return ProviderErrorCode.RATE_LIMITED
    if status_code >= 500:
        return ProviderErrorCode.UNAVAILABLE
    return ProviderErrorCode.INVALID_REQUEST
