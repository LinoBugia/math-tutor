"""Die echte HTTP-Hülle des Providertransports (Auftrag 25a §3.1).

`app/oracle/anthropic_provider.py` beschreibt sie seit Auftrag 14 als „eine dünne
`httpx`-Hülle von etwa fünfzehn Zeilen". Das hier ist sie.

## Was sie tut — und was ausdrücklich nicht

Header setzen, JSON senden, harte Zeitgrenze, Statuscode und Körper
zurückgeben. Mehr nicht. Insbesondere:

**Sie wiederholt nichts.** `httpx` fasst auf Verbindungsebene von sich aus nach,
wenn man es lässt; deshalb steht `retries=0` ausdrücklich im Transport. Ein
Transport, der still nachfasst, verdoppelt Kosten, ohne dass es jemand sieht —
und die Wiederholregel des Hosts (`provider_runner.py`, genau ein zusätzlicher
Versuch) wäre damit eine Behauptung.

**Sie folgt keiner Umleitung.** Ein 3xx auf die Messages-API wäre kein Zustand,
den man weiterreichen möchte: Der Schlüssel im `x-api-key`-Header ginge dabei an
das Umleitungsziel. `follow_redirects` bleibt aus, ein 3xx kommt als Statuscode
oben an und wird dort als `INVALID_REQUEST` behandelt.

**Sie kennt keine Fachlogik.** Sie liest den Körper nicht, parst kein JSON und
entscheidet nichts. Fehlerabbildung, `retry-after` und Kostenzählung bleiben in
`anthropic_provider.py`, `provider_runner.py` und `service.py`.

## Die Zeitgrenze liegt zweimal

Die Hülle setzt sie hart (`httpx.Timeout`), und `ProviderGateway._rufe_provider`
legt zusätzlich ein `asyncio.timeout` um den ganzen Aufruf (Befund B-4). Doppelt
mit Absicht: Die Hülle deckt den Fall ab, dass die Gegenseite die Verbindung
hält; die prozessinterne Grenze deckt den Fall ab, dass ein *anderer* Transport
eingesetzt wird oder eine Bibliotheksschicht die eigene Grenze verschluckt. Ein
Hintergrundlauf hat keine Middleware über sich — dort ist ein `pending`, das nie
endet, der teuerste Ausgang.

## Zum Schlüssel

Er kommt als fertiger Header von `AnthropicOracleProvider` und wird hier nur
weitergereicht. Diese Datei liest kein Settingfeld, loggt nichts und baut keine
Ausnahme, die Header oder Körper zitiert — `_als_transportfehler` gibt
ausschließlich den Ausnahmetyp der Bibliothek weiter, nie ihren Text.
"""

from __future__ import annotations

from types import TracebackType
from typing import Any, Final

import httpx

from app.oracle.anthropic_provider import (
    TransportConnectionError,
    TransportResponse,
    TransportTimeoutError,
)

#: Obergrenze gleichzeitiger Verbindungen zum Anbieter.
#:
#: Der Host ist der einzige Dienst, der Geld ausgibt; der Kostendeckel begrenzt
#: die Läufe. Diese Zahl begrenzt etwas anderes — wie viele davon gleichzeitig
#: offen sein dürfen —, damit ein Lastspitze nicht in hunderte offene Sockets
#: läuft. Sie ist bewusst großzügiger als `TIH_MAX_CONCURRENT_LONG_POLLS`.
MAX_VERBINDUNGEN: Final = 32

#: Wie lange eine ungenutzte Verbindung offen bleibt, in Sekunden.
KEEPALIVE_SECONDS: Final = 30.0


class HttpxTransport:
    """Erfüllt `AsyncHttpTransport` über einen echten `httpx.AsyncClient`.

    Der Client wird **einmal** gebaut und wiederverwendet: Ein Client je Aufruf
    wirft den TLS-Handshake bei jedem Providerlauf weg, und das sind bei einem
    Vision-Lauf leicht 100 ms, die niemand sieht und alle bezahlen.

    Er ist einsetzbar (`client=`), damit ein Test gegen einen echten lokalen
    Server auf einem echten Port laufen kann, ohne dass diese Datei eine
    Testschalter-Verzweigung bekommt.
    """

    def __init__(self, *, client: httpx.AsyncClient | None = None) -> None:
        self._eigener_client = client is None
        self._client = client or httpx.AsyncClient(
            # `retries=0` ausdrücklich: Die Vorgabe von `httpx` ist zwar
            # ebenfalls 0, aber diese Null ist eine Zusage des Hosts und keine
            # geerbte Vorgabe. Stünde sie nicht hier, wäre eine Änderung der
            # Bibliotheksvorgabe eine stille Kostenverdopplung.
            transport=httpx.AsyncHTTPTransport(retries=0),
            limits=httpx.Limits(
                max_connections=MAX_VERBINDUNGEN,
                max_keepalive_connections=MAX_VERBINDUNGEN,
                keepalive_expiry=KEEPALIVE_SECONDS,
            ),
            follow_redirects=False,
        )

    async def post_json(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        timeout_seconds: float,
    ) -> TransportResponse:
        """Ein POST mit JSON-Körper und harter Zeitgrenze.

        Die Grenze gilt für **alles**: Verbindungsaufbau, Senden, Warten auf die
        ersten Bytes und das Lesen des Körpers. Eine Grenze, die nur bis zum
        Antwortkopf gälte, wäre gegen den teuersten Fall wirkungslos — eine
        Gegenseite, die den Kopf sofort schickt und den Körper nie beendet.
        """
        try:
            antwort = await self._client.post(
                url,
                headers=headers,
                json=payload,
                timeout=httpx.Timeout(timeout_seconds),
            )
            # `antwort.content` ist bei einer nicht gestreamten Antwort bereits
            # gelesen. Der Zugriff steht trotzdem **innerhalb** des `try`: Reisst
            # die Verbindung mitten im Koerper, wirft `httpx` genau hier — und
            # das muss ein Transportfehler werden und kein halb gelesener Koerper.
            koerper = antwort.content
        except httpx.TimeoutException as fehler:
            raise TransportTimeoutError(type(fehler).__name__) from None
        except httpx.HTTPError as fehler:
            # Jeder andere Fehler der Bibliothek: Verbindung nicht zustande
            # gekommen, abgerissen, Protokollfehler. Weitergegeben wird der
            # **Typname**, nie der Text: Eine `httpx`-Meldung zitiert die URL und
            # kann damit in einem Log landen, in dem sie nichts zu suchen hat.
            raise TransportConnectionError(type(fehler).__name__) from None

        return TransportResponse(
            status_code=antwort.status_code,
            body=koerper,
            headers=dict(antwort.headers),
        )

    async def get(
        self,
        url: str,
        headers: dict[str, str],
        params: dict[str, str],
        timeout_seconds: float,
    ) -> TransportResponse:
        """A GET with a query and the same hard time limit — since order 54.

        The one caller is the tutor's conversation token
        (`app/oracle/tutor_voice.py`, ElevenLabs). It goes through this shell and
        through no other, for the reason this file exists: **one** place that
        speaks HTTP, with no retry and no redirect followed — the key of a
        redirected request would travel to the redirect's target.
        `tests/oracle/test_not_configured.py` holds that `httpx` stands here and
        nowhere else in the module.

        The errors are the ones of `post_json()`, translated the same way: the
        type of the library's exception never goes further, and its text never
        does — with a query string it would carry the agent id.
        """
        try:
            antwort = await self._client.get(
                url,
                headers=headers,
                params=params,
                timeout=httpx.Timeout(timeout_seconds),
            )
            koerper = antwort.content
        except httpx.TimeoutException as fehler:
            raise TransportTimeoutError(type(fehler).__name__) from None
        except httpx.HTTPError as fehler:
            raise TransportConnectionError(type(fehler).__name__) from None

        return TransportResponse(
            status_code=antwort.status_code,
            body=koerper,
            headers=dict(antwort.headers),
        )

    async def aclose(self) -> None:
        """Schliesst den Client, wenn er hier entstanden ist.

        Ein eingesetzter Client gehört dem Aufrufer; ihn hier zu schliessen wäre
        eine Fernwirkung auf fremden Zustand.
        """
        if self._eigener_client:
            await self._client.aclose()

    async def __aenter__(self) -> HttpxTransport:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()
