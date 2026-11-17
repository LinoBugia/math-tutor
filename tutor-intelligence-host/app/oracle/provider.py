"""Providerport des Oracle (Auftrag 14 §6, §10).

Die Trennlinie verläuft hier zwischen *fachlicher Beratung* und *Transport*.
Der Service kennt nur `OracleProvider.complete()`; ob dahinter Anthropic, ein
Mock oder ein späterer anderer Anbieter steht, ist ihm gleichgültig. Genau
deshalb ist die gesamte Fachlogik ohne Modellkosten testbar.

**Warum die Inhaltsblöcke hier definiert werden.** Der Systemprompt und die
Quelldaten dürfen nicht vermischt werden. `OracleProviderRequest` erzwingt das
strukturell: `system_prompt` ist ein einzelner String aus einer Promptdatei,
`user_blocks` ist die Liste der untrusted Datenblöcke. Es gibt keine Stelle, an
der ein Canvasinhalt in den Systemprompt geraten könnte, weil es kein Feld gibt,
das beides annimmt.

**Der leere Zustand ist ein echter Zustand.** `NotConfiguredOracleProvider` ist
der Vorgabewert, solange kein Provider konfiguriert ist. Er liefert keine
Platzhaltermathematik, sondern wirft — dieselbe Zusage, die schon Welle A
gegeben hat.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol


class ProviderErrorCode(StrEnum):
    """Warum ein Providerlauf nicht verwertbar ist.

    Bewusst getrennt von den Hostfehlercodes: Der Adapter kennt keine
    HTTP-Semantik des Hosts, und der Service entscheidet, welcher Hostzustand
    daraus folgt (`app/oracle/service.py`).
    """

    NOT_CONFIGURED = "not_configured"
    TIMEOUT = "timeout"
    RATE_LIMITED = "rate_limited"
    UNAVAILABLE = "unavailable"
    #: Der Anbieter hat **unsere** Anfrage abgelehnt (Schema, Modellname, Groesse).
    #: Ein zweiter identischer Versuch scheitert genauso — deshalb nicht retryable.
    INVALID_REQUEST = "invalid_request"
    INVALID_OUTPUT = "invalid_output"
    REFUSED = "refused"


class OracleProviderError(Exception):
    """Ein Providerlauf ist gescheitert.

    Trägt ausschließlich Code, optionalen HTTP-Status und zwei maschinenlesbare
    Zusatzangaben. Kein Providertext, kein Antwortkörper, kein Prompt: Ein
    Anbieter darf in seiner Fehlermeldung zitieren, was er empfangen hat — und
    das wäre unser Bild.

    `retry_after_seconds` ist der Wartehinweis aus dem `retry-after`-Header,
    sofern er als Sekundenzahl gelesen werden konnte. Er ist eine reine Zahl und
    kein Text; ob überhaupt gewartet wird, entscheidet der Service anhand seines
    verbleibenden Zeitbudgets (`app/oracle/service.py`).

    `spend_limit_reached` markiert die erreichte Ausgabenobergrenze des Kontos.
    Sie kommt als 429 an und sähe damit aus wie eine gewöhnliche Ratenbegrenzung
    — ein zweiter Versuch scheitert aber garantiert genauso und verdoppelt nur
    die Latenz. Gelesen wird dafür ausschließlich eine maschinenlesbare
    Fehlerkennung über eine Allowlist (`app/oracle/anthropic_provider.py`);
    dieses Flag ist das Einzige, was davon den Adapter verlässt.
    """

    def __init__(
        self,
        code: ProviderErrorCode,
        status_code: int | None = None,
        *,
        retry_after_seconds: float | None = None,
        spend_limit_reached: bool = False,
    ) -> None:
        super().__init__(code.value)
        self.code = code
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds
        self.spend_limit_reached = spend_limit_reached

    @property
    def retryable(self) -> bool:
        """Ob ein einzelner erneuter Versuch überhaupt Aussicht hat."""
        if self.spend_limit_reached:
            # Die Obergrenze gilt für den Kalendermonat. Kein zweiter Versuch
            # innerhalb eines Requests kann daran etwas ändern.
            return False
        return self.code in {
            ProviderErrorCode.TIMEOUT,
            ProviderErrorCode.RATE_LIMITED,
            ProviderErrorCode.UNAVAILABLE,
            ProviderErrorCode.INVALID_OUTPUT,
        }


@dataclass(frozen=True)
class TextBlock:
    """Ein Textblock des Userinhalts."""

    text: str


@dataclass(frozen=True)
class ImageBlock:
    """Ein Bildblock des Userinhalts."""

    media_type: str
    data_base64: str


@dataclass(frozen=True)
class DocumentBlock:
    """Ein Dokumentblock des Userinhalts — heute genau: ein PDF.

    Eigener Blocktyp und **kein** `ImageBlock` mit anderem Medientyp: Die
    Messages API nimmt ein PDF als eigenen Inhaltsblock `document` entgegen,
    nicht als Bild. Ein PDF unter `type: image` einzureichen waere ein 400 des
    Anbieters — im Host ein `internal_error`, und als Formatfehler nicht
    erkennbar.

    Belegt an der Primaerquelle am 2026-09-06:
    `https://platform.claude.com/docs/en/build-with-claude/pdf-support` —
    `{"type": "document", "source": {"type": "base64", "media_type":
    "application/pdf", "data": …}}`, Quelle wahlweise `base64`, `url` oder
    Files API. Der Host benutzt ausschliesslich `base64`: Eine URL waere ein
    Abruf, den der Anbieter taetigt und den niemand hier sieht, und die Files
    API waere ein zweiter Netzweg samt eigener Lebensdauerfrage.
    """

    media_type: str
    data_base64: str


#: Was ein Userinhalt tragen kann.
ContentBlock = TextBlock | ImageBlock | DocumentBlock


@dataclass(frozen=True)
class OracleProviderRequest:
    """Ein vollständig vorbereiteter Providerlauf."""

    system_prompt: str
    user_blocks: list[ContentBlock]
    output_schema: dict[str, Any]
    schema_name: str
    max_output_tokens: int
    timeout_seconds: float


@dataclass(frozen=True)
class ProviderUsage:
    """Verbrauchsmetadaten, soweit der Anbieter sie meldet.

    Nur Zahlen. Für Evalprotokolle ausreichend und ohne Inhaltsrisiko.
    """

    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class OracleProviderResult:
    """Rohes, aber bereits als JSON geparstes Modellergebnis."""

    payload: dict[str, Any]
    provider: str
    model: str
    latency_ms: float
    usage: ProviderUsage = field(default_factory=ProviderUsage)


class OracleProvider(Protocol):
    """Was ein Oracle-Adapter leisten muss."""

    @property
    def provider(self) -> str:
        """Anbietername. Wandert als Dienstmetadatum ins Ergebnis."""
        ...

    @property
    def model(self) -> str:
        """Exakte Modell-ID. Niemals ein `latest`-Alias."""
        ...

    @property
    def available(self) -> bool:
        """Ob ein echter Aufruf möglich wäre."""
        ...

    async def complete(self, request: OracleProviderRequest) -> OracleProviderResult:
        """Führt genau einen Providerlauf aus."""
        ...


class NotConfiguredOracleProvider:
    """Kein Provider konfiguriert — und keine erfundene Mathematik.

    Erfüllt `OracleProvider`, damit der Servicepfad auch ohne Konfiguration
    vollständig durchlaufen und getestet werden kann. Er endet dann in einem
    ausdrücklichen Fehler statt in einem Platzhalterergebnis.
    """

    def __init__(self, provider: str | None = None, model: str | None = None) -> None:
        self._provider = provider or "not_configured"
        self._model = model or "not_configured"

    @property
    def provider(self) -> str:
        return self._provider

    @property
    def model(self) -> str:
        return self._model

    @property
    def available(self) -> bool:
        return False

    async def complete(self, request: OracleProviderRequest) -> OracleProviderResult:
        raise OracleProviderError(ProviderErrorCode.NOT_CONFIGURED)
