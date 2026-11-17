"""Ein echter HTTP-Server auf einem echten Port — für den Providertransport.

## Warum kein Mock

Auftrag 25a §4 sagt es in einem Satz: *Ein Transport, der nur gegen ein
Python-Mock geprüft ist, ist nicht geprüft.* Ein Mock hat keinen Socket, keine
Zeitüberschreitung und keine Verbindung, die mitten im Körper abreißen kann. Er
kann `TransportTimeoutError` zurückgeben — aber nur, weil der Test es ihm gesagt
hat. Die Frage, ob `httpx` in genau diesem Fall genau diese Ausnahme wirft und
ob unsere Hülle sie richtig übersetzt, beantwortet er nicht.

Dieser Server beantwortet sie. Er bindet auf `127.0.0.1` mit Port `0` — der
Kernel vergibt einen freien Port —, spricht HTTP/1.1 von Hand und **geht nie ins
Netz**. $0, kein Anbieter, kein Schlüssel.

## Warum von Hand und nicht `http.server`

Drei der acht Ausgänge aus §4 lassen sich mit einem fertigen Server nicht
herstellen:

* **Körper mitten drin abgerissen** — dazu muss man einen `content-length`
  ankündigen, weniger Bytes senden und die Verbindung schließen. Jede
  Serverbibliothek verhindert genau das.
* **Server antwortet nie** — die Verbindung wird angenommen, die Anfrage
  gelesen, und dann passiert nichts mehr.
* **Antwort langsamer als das Providerbudget** — verzögert wird vor dem ersten
  Byte, nicht zwischen zwei Zeilen.

Das sind zusammen 60 Zeilen Protokoll, und sie sind vollständig unter Kontrolle.
Eine Bibliothek dafür zu beugen wäre mehr Code und weniger Aussage.

## Wie ein Test ihn benutzt

```python
async with LokalerMessagesServer(Antwortplan(status=429, headers={"retry-after": "0"})) as srv:
    transport = HttpxTransport()
    antwort = await transport.post_json(f"{srv.url}/v1/messages", {}, {}, 1.0)
```

Der Plan ist eine **Folge**: Der erste Eintrag beantwortet die erste Anfrage, der
zweite die zweite. Ist die Folge erschöpft, wiederholt der letzte Eintrag sich —
so bleibt ein Test kurz, der den Server nur einmal interessiert, und ein Test
über Wiederholungen kann trotzdem zwei verschiedene Antworten vorgeben.

`server.anfragen` hält fest, was wirklich ankam. Darauf hängt der Nachweis, dass
die Hülle nicht von sich aus nachfasst: Zwei Einträge heißen zwei Läufe,
gleichgültig was der Aufrufer glaubt.

**Kein Schlüssel wird hier gespeichert.** `anfragen` trägt die Kopfzeilen, weil
ein Test prüfen muss, dass `anthropic-version` gesetzt ist — und derselbe Test
prüft dann, dass ein `x-api-key` mit Platzhalterwert nirgends sonst auftaucht.
Der Server lebt im Testprozess und stirbt mit ihm.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any

#: Wie lange ein schweigender Server die Verbindung offen hält, in Sekunden.
#:
#: Deutlich über jeder Zeitgrenze, die ein Test setzt, und trotzdem endlich: Eine
#: Aufgabe, die wirklich nie zurückkehrt, hinge am Ende des Testlaufs.
SCHWEIGEDAUER_SECONDS = 30.0


@dataclass(frozen=True)
class Antwortplan:
    """Was der Server auf **eine** Anfrage tut."""

    status: int = 200
    #: Der Körper. Roh, damit auch „kein JSON" darstellbar ist.
    body: bytes = b"{}"
    headers: dict[str, str] = field(default_factory=dict)
    #: Wartezeit vor dem ersten Byte der Antwort.
    verzoegerung_sekunden: float = 0.0
    #: Nach so vielen Körperbytes wird die Verbindung geschlossen.
    #: `content-length` kündigt trotzdem den vollen Körper an — genau so sieht
    #: eine abgerissene Antwort auf der Leitung aus.
    abbruch_nach_bytes: int | None = None
    #: Anfrage annehmen, lesen, nie antworten.
    schweigen: bool = False


def messages_body(
    nutzlast: dict[str, Any] | str,
    *,
    stop_reason: str = "end_turn",
    model: str = "lokal-testmodell-1",
    input_tokens: int = 1234,
    output_tokens: int = 567,
) -> bytes:
    """Baut einen Antwortkörper in der Form der Messages-API.

    Der eigentliche Inhalt reist als JSON-Text **in** einem Textblock — genauso
    wie bei der echten API mit strukturierter Ausgabe. Ein Fixture, das die
    Nutzlast direkt auf oberster Ebene ablegte, würde `_erster_textblock` nie
    durchlaufen und den Adapter nur zur Hälfte prüfen.
    """
    text = nutzlast if isinstance(nutzlast, str) else json.dumps(nutzlast)
    return json.dumps(
        {
            "model": model,
            "stop_reason": stop_reason,
            "content": [{"type": "text", "text": text}],
            "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
        }
    ).encode("utf-8")


class LokalerMessagesServer:
    """HTTP/1.1 auf `127.0.0.1`, Port vom Kernel, Antworten nach Plan."""

    def __init__(self, *plan: Antwortplan) -> None:
        self._plan: list[Antwortplan] = list(plan) or [Antwortplan()]
        self._server: asyncio.Server | None = None
        self._port = 0
        #: Was wirklich ankam: `method`, `target`, `headers`, `body`.
        self.anfragen: list[dict[str, Any]] = []
        #: Laufende Verbindungsaufgaben, damit `__aexit__` sie abräumen kann.
        self._offen: set[asyncio.Task[None]] = set()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._port}"

    @property
    def aufrufe(self) -> int:
        return len(self.anfragen)

    async def __aenter__(self) -> LokalerMessagesServer:
        self._server = await asyncio.start_server(self._bediene, host="127.0.0.1", port=0)
        self._port = self._server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        for aufgabe in list(self._offen):
            aufgabe.cancel()
        if self._offen:
            await asyncio.gather(*self._offen, return_exceptions=True)
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()

    async def _bediene(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        aufgabe = asyncio.current_task()
        if aufgabe is not None:
            self._offen.add(aufgabe)
        try:
            await self._verarbeite(reader, writer)
        except (asyncio.CancelledError, ConnectionError):
            # Abbruch beim Herunterfahren oder ein Aufrufer, der die Verbindung
            # als Erster schliesst (Zeitgrenze). Beides ist hier kein Fehler.
            pass
        finally:
            if aufgabe is not None:
                self._offen.discard(aufgabe)
            writer.close()

    async def _verarbeite(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        kopf = await reader.readuntil(b"\r\n\r\n")
        zeilen = kopf.decode("latin-1").split("\r\n")
        methode, _, rest = zeilen[0].partition(" ")
        ziel = rest.partition(" ")[0]

        headers: dict[str, str] = {}
        for zeile in zeilen[1:]:
            name, trenner, wert = zeile.partition(":")
            if trenner:
                headers[name.strip().lower()] = wert.strip()

        laenge = int(headers.get("content-length", "0") or "0")
        koerper = await reader.readexactly(laenge) if laenge else b""

        plan = self._naechster_plan()
        self.anfragen.append(
            {"method": methode, "target": ziel, "headers": headers, "body": koerper}
        )

        if plan.schweigen:
            # Angenommen, gelesen, und dann nichts. Der Aufrufer muss von sich aus
            # aufgeben — das ist der Ausgang „Server antwortet nie".
            await asyncio.sleep(SCHWEIGEDAUER_SECONDS)
            return

        if plan.verzoegerung_sekunden:
            await asyncio.sleep(plan.verzoegerung_sekunden)

        await self._sende(writer, plan)

    def _naechster_plan(self) -> Antwortplan:
        """Der Plan für diese Anfrage; der letzte wiederholt sich."""
        index = min(len(self.anfragen), len(self._plan) - 1)
        return self._plan[index]

    async def _sende(self, writer: asyncio.StreamWriter, plan: Antwortplan) -> None:
        kopfzeilen = {
            "content-type": "application/json",
            # Immer schliessen: Keep-alive brächte für keinen der acht Ausgänge
            # etwas und für den abgerissenen Körper eine zweite Fehlerquelle.
            "connection": "close",
            **{name.lower(): wert for name, wert in plan.headers.items()},
        }
        # `content-length` kündigt den **vollen** Körper an, auch wenn gleich
        # weniger gesendet wird. Genau daran erkennt ein Client den Abriss.
        kopfzeilen.setdefault("content-length", str(len(plan.body)))

        kopf = f"HTTP/1.1 {plan.status} X\r\n" + "".join(
            f"{name}: {wert}\r\n" for name, wert in kopfzeilen.items()
        )
        writer.write(kopf.encode("latin-1") + b"\r\n")

        if plan.abbruch_nach_bytes is None:
            writer.write(plan.body)
            await writer.drain()
            return

        writer.write(plan.body[: plan.abbruch_nach_bytes])
        await writer.drain()
        # Hart schliessen, ohne den Rest zu senden. `close()` ohne `drain()`
        # danach: Der Aufrufer soll den Abriss sehen, nicht ein sauberes Ende.
        writer.close()
