"""Deterministischer Replay-Provider für den lokalen Dev-Flow.

Er erfüllt den Port `app.oracle.provider.OracleProvider` und spielt vorbereitete
Modellausgaben in fester Reihenfolge ab. Er spricht **kein Netz**, kennt
**keinen Schlüssel** und kann keinen erzeugen: Es gibt in dieser Datei weder
eine URL noch einen HTTP-Aufruf noch ein Konfigurationsfeld für Zugangsdaten.

**Warum überhaupt ein eigener Provider und nicht der `ScriptedProvider` der
Tests.** `tests/oracle/builders.py` ist Testmaterial; ein Bedienwerkzeug, das
davon abhängt, zöge den Testbaum in den Betrieb. Der Replay-Provider hier liest
sein Skript stattdessen aus Dateien — genau denselben Dateien, die später ein
Dashboard oder eine OCR-Integration benutzen würde.

**Fehlerskripte.** Eine Antwortdatei ist normalerweise eine Modellausgabe. Trägt
ihr oberstes Objekt stattdessen den Schlüssel `__providerFehler__`, beschreibt
sie einen vorbereiteten `OracleProviderError`. Das ist kein zweites
Oracle-Protokoll: Die Datei beschreibt, was der *Anbieter* getan hätte, nicht,
was auf dem Blatt steht. Der Schlüssel ist absichtlich unhandlich und kann mit
keinem Feld einer echten Modellausgabe kollidieren (`extra="forbid"` in
`app/oracle/model_output.py` würde ihn dort ohnehin abweisen).
"""

from __future__ import annotations

import json
import pathlib
from collections import deque
from dataclasses import dataclass
from typing import Any

from app.oracle.provider import (
    OracleProviderError,
    OracleProviderRequest,
    OracleProviderResult,
    ProviderErrorCode,
    ProviderUsage,
)

#: Anbietername in den Dienstmetadaten des Ergebnisses.
#:
#: Ausdrücklich nicht `anthropic`: Ein Evalprotokoll oder eine Logzeile aus
#: einem Replay-Lauf darf nicht wie ein echter Anbieterlauf aussehen.
PROVIDER_NAME = "replay"

#: Modellkennung eines Replay-Laufs. Ebenfalls ausdrücklich kein echtes Modell.
MODEL_NAME = "replay-fixture"

#: Schlüssel, der eine Antwortdatei als Fehlerskript ausweist.
ERROR_MARKER = "__providerFehler__"

#: Ordner der mitgelieferten Fixtures.
FIXTURE_ROOT = pathlib.Path(__file__).resolve().parent / "fixtures"


class ReplayError(Exception):
    """Das Replay-Skript ist unbrauchbar — ein Bedienfehler, kein Providerfehler.

    Getrennt von `OracleProviderError`, weil beides grundverschiedene Dinge
    sind: Ein Providerfehler ist ein Zustand, den der Dev-Flow *zeigen* soll;
    ein Replay-Fehler heißt, dass das Werkzeug falsch aufgerufen wurde.
    """


@dataclass(frozen=True)
class ReplayEintrag:
    """Ein Schritt des Skripts samt seiner Herkunft.

    Die Herkunft (`quelle`) wird mitgeführt, damit die CLI sagen kann, welche
    Datei gerade gespielt wurde. Ohne sie ist ein Skript mit sechs Einträgen
    beim Debuggen wertlos.
    """

    quelle: str
    nutzlast: dict[str, Any] | None
    fehler: OracleProviderError | None

    @property
    def ist_fehler(self) -> bool:
        return self.fehler is not None


class ReplayProvider:
    """Erfüllt `OracleProvider` aus vorbereiteten Dateien.

    Die Reihenfolge ist die Reihenfolge des Skripts: Der erste Eintrag beantwortet
    die Initialanalyse, jeder weitere den nächsten Providerlauf. Ein
    Wiederholungsversuch des Service verbraucht ebenfalls einen Eintrag — genau
    deshalb lassen sich Wiederholungen hier überhaupt beobachten.
    """

    def __init__(self, *eintraege: ReplayEintrag) -> None:
        self._offen: deque[ReplayEintrag] = deque(eintraege)
        #: Was tatsächlich gespielt wurde. Grundlage der CLI-Ausgabe und der Tests.
        self.gespielt: list[str] = []
        #: Anzahl der Providerläufe. Der Idempotenznachweis hängt daran.
        self.aufrufe = 0

    @property
    def provider(self) -> str:
        return PROVIDER_NAME

    @property
    def model(self) -> str:
        return MODEL_NAME

    @property
    def available(self) -> bool:
        return True

    @property
    def verbleibend(self) -> int:
        return len(self._offen)

    async def complete(self, request: OracleProviderRequest) -> OracleProviderResult:
        """Spielt den nächsten Skripteintrag ab.

        Der `request` wird bewusst **nicht** gespeichert: Er trägt den
        vollständigen Systemprompt und das base64-kodierte Canvasbild. Ein
        Werkzeug, das ihn aufhebt, hätte beides irgendwann in einer Ausgabe.
        """
        self.aufrufe += 1
        if not self._offen:
            raise ReplayError(
                "Das Replay-Skript ist erschoepft: Der Service hat mehr "
                f"Providerlaeufe angefordert ({self.aufrufe}), als Antwortdateien "
                "vorliegen. Weitere Datei anlegen oder Szenario kuerzen."
            )

        eintrag = self._offen.popleft()
        self.gespielt.append(eintrag.quelle)

        if eintrag.fehler is not None:
            raise eintrag.fehler
        if eintrag.nutzlast is None:  # pragma: no cover - von `lade_skript` ausgeschlossen
            raise ReplayError(f"Eintrag ohne Nutzlast: {eintrag.quelle}")

        return OracleProviderResult(
            payload=eintrag.nutzlast,
            provider=PROVIDER_NAME,
            model=MODEL_NAME,
            # Ausdruecklich null: Ein Replay-Lauf hat keine Modelllatenz. Eine
            # erfundene Zahl waere spaeter in einem Protokoll nicht mehr von
            # einer gemessenen zu unterscheiden.
            latency_ms=0.0,
            usage=ProviderUsage(),
        )


# --- Skript laden ---------------------------------------------------------------


def lade_skript(ordner: pathlib.Path) -> tuple[ReplayEintrag, ...]:
    """Liest alle `*.json` eines Ordners in Namensreihenfolge.

    Die Namensreihenfolge ist die Abspielreihenfolge; deshalb tragen die
    mitgelieferten Dateien eine führende Nummer. Ein Ordner ohne Dateien ist
    ein Bedienfehler und kein leeres Skript — ein leeres Skript würde beim
    ersten Providerlauf scheitern und niemand wüsste, warum.
    """
    if not ordner.is_dir():
        raise ReplayError(f"Antwortordner nicht gefunden: {ordner}")

    dateien = sorted(ordner.glob("*.json"))
    if not dateien:
        raise ReplayError(f"Antwortordner enthaelt keine *.json: {ordner}")

    return tuple(_lies_eintrag(datei) for datei in dateien)


def lies_eine_antwort(datei: pathlib.Path) -> ReplayEintrag:
    """Liest **eine** vorbereitete Modellausgabe.

    `lade_skript` liest einen ganzen Ordner in Abspielreihenfolge — das ist die
    Form, die ein Szenario über A, B und C braucht. Ein Einzellauf hat genau
    einen Providerlauf und deshalb genau eine Antwortdatei; ein Ordner wäre dort
    eine Reihenfolge, die niemand vorgibt.
    """
    if not datei.is_file():
        raise ReplayError(f"Antwortdatei nicht gefunden: {datei}")
    return _lies_eintrag(datei)


def _lies_eintrag(datei: pathlib.Path) -> ReplayEintrag:
    inhalt = _lies_json(datei)
    if ERROR_MARKER in inhalt:
        return ReplayEintrag(
            quelle=datei.name, nutzlast=None, fehler=_baue_fehler(datei, inhalt[ERROR_MARKER])
        )
    return ReplayEintrag(quelle=datei.name, nutzlast=inhalt, fehler=None)


def _lies_json(datei: pathlib.Path) -> dict[str, Any]:
    """Liest eine JSON-Datei und verlangt ein Objekt.

    Der gelesene Inhalt wird bei einem Fehler **nicht** zitiert. Für die
    Antwortdateien ist das noch harmlos; dieselbe Funktion liest aber auch die
    Eingabedatei, und die trägt das Canvasbild.
    """
    try:
        roh = json.loads(datei.read_text(encoding="utf-8"))
    except OSError as fehler:
        raise ReplayError(f"Datei nicht lesbar: {datei}") from fehler
    except ValueError as fehler:
        raise ReplayError(f"Datei ist kein gueltiges JSON: {datei}") from fehler
    if not isinstance(roh, dict):
        raise ReplayError(f"Datei enthaelt kein JSON-Objekt: {datei}")
    return roh


def _baue_fehler(datei: pathlib.Path, beschreibung: Any) -> OracleProviderError:
    """Baut einen vorbereiteten Providerfehler aus seiner Beschreibung.

    Zulässige Felder: `code` (Pflicht, aus `ProviderErrorCode`), `statusCode`,
    `retryAfterSeconds`, `spendLimitReached`. Alles andere ist ein Tippfehler
    und wird abgewiesen, statt still ignoriert zu werden.
    """
    if not isinstance(beschreibung, dict):
        raise ReplayError(f"{datei.name}: {ERROR_MARKER} muss ein Objekt sein.")

    erlaubt = {"code", "statusCode", "retryAfterSeconds", "spendLimitReached"}
    unbekannt = set(beschreibung) - erlaubt
    if unbekannt:
        raise ReplayError(f"{datei.name}: unbekannte Felder {sorted(unbekannt)}")

    roher_code = beschreibung.get("code")
    try:
        code = ProviderErrorCode(str(roher_code))
    except ValueError:
        gueltig = sorted(eintrag.value for eintrag in ProviderErrorCode)
        raise ReplayError(
            f"{datei.name}: unbekannter Providerfehlercode {roher_code!r}. "
            f"Zulaessig: {gueltig}"
        ) from None

    return OracleProviderError(
        code,
        _als_int(datei, beschreibung.get("statusCode")),
        retry_after_seconds=_als_float(datei, beschreibung.get("retryAfterSeconds")),
        spend_limit_reached=bool(beschreibung.get("spendLimitReached", False)),
    )


def _als_int(datei: pathlib.Path, wert: Any) -> int | None:
    if wert is None:
        return None
    if not isinstance(wert, int) or isinstance(wert, bool):
        raise ReplayError(f"{datei.name}: statusCode muss eine ganze Zahl sein.")
    return wert


def _als_float(datei: pathlib.Path, wert: Any) -> float | None:
    if wert is None:
        return None
    if isinstance(wert, bool) or not isinstance(wert, int | float):
        raise ReplayError(f"{datei.name}: retryAfterSeconds muss eine Zahl sein.")
    return float(wert)
