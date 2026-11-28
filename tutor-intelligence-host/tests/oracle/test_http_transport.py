"""Die acht Ausgänge des Providertransports — gegen einen echten Port.

Auftrag 25a §4 nennt acht Fälle und verlangt für jeden einen Test **gegen einen
echten lokalen HTTP-Server**, nicht gegen ein Mock-Objekt. Der Server steht in
`tests/oracle/httpserver.py` und begründet dort, warum er von Hand geschrieben
ist. Kein Netz nach außen, kein Anbieter, kein Schlüssel, $0.

Geprüft wird auf drei Höhen, weil die Ausgänge auf drei Höhen sichtbar werden:

| Höhe | Klasse | Was dort entsteht |
|---|---|---|
| Transport | `TestDieHuelleAmDraht` | `TransportResponse` oder `TransportError` |
| Adapter + Zugang | `TestDieKetteBisZumHostfehler` | `HostError`, Wiederholungen, Kosten |
| Fachzustand | `TestDerZustandDesSolves` | `ready` / `failed`, nie ewiges `pending` |

**Die Zeitfälle sind maßstabsgetreu verkleinert.** Eine Zeitgrenze lässt sich
ohne verstrichene Zeit nicht prüfen — dieselbe Ausnahme, die schon Bericht 22 §8
genommen hat. Statt 75 s Providerlauf steht hier 0,3 s, statt 150 s Budget 0,6 s.
Das Verhältnis zwischen „Grenze" und „was der Server tut" bleibt dasselbe, und
zwischen beiden liegt jeweils mindestens der Faktor drei, damit eine langsame
Maschine kein Ergebnis umkippt.

**Zum Schlüssel:** Der Adapter bekommt hier einen Platzhalter, weil
`AnthropicOracleProvider.available` sonst `False` meldet und gar nicht erst
sendet. Er geht an `127.0.0.1` und an keinen Anbieter. Ein eigener Test unten
belegt, dass er in keiner Ausnahme und keiner Fehlermeldung auftaucht.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from pydantic import SecretStr

from app.core.errors import ErrorCode, HostError
from app.oracle.anthropic_provider import (
    ANTHROPIC_VERSION,
    AnthropicOracleProvider,
    TransportConnectionError,
    TransportTimeoutError,
)
from app.oracle.http_transport import HttpxTransport
from app.oracle.provider import (
    OracleProviderError,
    OracleProviderRequest,
    ProviderErrorCode,
    TextBlock,
)
from app.oracle.provider_runner import MAX_PROVIDER_ATTEMPTS, ProviderGateway
from tests.oracle.httpserver import Antwortplan, LokalerMessagesServer, messages_body

#: Platzhalterschlüssel dieses Testlaufs. Kein echter Wert, keine Anbieter-URL.
TESTSCHLUESSEL = SecretStr("platzhalter-nur-fuer-127-0-0-1")

#: Verkleinerter Providerlauf. 0,3 s statt 75 s.
LAUF_SEKUNDEN = 0.3

#: Was ein „langsamer" Server tut: deutlich über einem Lauf, damit die Grenze
#: sicher greift, und deutlich unter der Geduld des Tests.
LANGSAM_SEKUNDEN = 1.5

#: Die Nutzlast, die ein gültiger Lauf zurückbringt. Bewusst erkennbar, damit
#: ein Test zeigen kann, dass sie bei einem Abriss **nicht** ankommt.
NUTZLAST: dict[str, Any] = {"ergebnis": "vollstaendig-gelesen", "schritte": [1, 2, 3]}


def anfrage(timeout_seconds: float = LAUF_SEKUNDEN) -> OracleProviderRequest:
    return OracleProviderRequest(
        system_prompt="Du bist ein Testprompt.",
        user_blocks=[TextBlock(text="2 + 2")],
        output_schema={"type": "object"},
        schema_name="oracle_teilaufgabenloesung",
        max_output_tokens=256,
        timeout_seconds=timeout_seconds,
    )


def provider_gegen(server: LokalerMessagesServer) -> AnthropicOracleProvider:
    """Der echte Adapter über die echte Hülle gegen den lokalen Port."""
    return AnthropicOracleProvider(
        api_key=TESTSCHLUESSEL,
        model="lokal-testmodell-1",
        transport=HttpxTransport(),
        base_url=server.url,
    )


def gateway_gegen(
    server: LokalerMessagesServer, zaehler: list[int] | None = None
) -> ProviderGateway:
    """Der Zugang mit echtem Adapter, echter Hülle und echtem Port.

    `zaehler` ist die Kostenzählung: derselbe Rückruf, den `OracleService` je
    Sitzung einhängt. Er feuert vor **jedem einzelnen** Lauf, also auch vor einer
    Wiederholung — genau das ist die Frage bei Ausgang 4.
    """

    def zaehle() -> None:
        if zaehler is not None:
            zaehler.append(1)

    return ProviderGateway(
        provider=provider_gegen(server),
        timeout_seconds=LAUF_SEKUNDEN,
        request_budget_seconds=MAX_PROVIDER_ATTEMPTS * LAUF_SEKUNDEN + 1.0,
        zaehle_lauf=zaehle,
        # Kein echtes Schlafen bei `retry-after`: Die Wartepflicht selbst ist in
        # `test_retry_budget.py` geprüft, hier geht es um den Draht.
        sleep=_kein_schlaf,
    )


async def _kein_schlaf(sekunden: float) -> None:
    return None


async def durchlauf(gateway: ProviderGateway) -> dict[str, Any]:
    """Ein vollständiger Lauf samt Montage. Die Montage reicht durch."""

    def montiere(ergebnis: Any) -> dict[str, Any]:
        nutzlast: dict[str, Any] = ergebnis.payload
        return nutzlast

    ergebnis: dict[str, Any] = await gateway.run(
        system_prompt="Du bist ein Testprompt.",
        user_blocks=[TextBlock(text="2 + 2")],
        output_schema={"type": "object"},
        schema_name="oracle_teilaufgabenloesung",
        montiere=montiere,
    )
    return ergebnis


# --- Höhe 1: die Hülle am Draht -------------------------------------------------


class TestDieHuelleAmDraht:
    """Was `HttpxTransport` aus einem echten Socket macht."""

    async def test_ausgang_1_gueltige_antwort(self) -> None:
        """Statuscode, Körper und Header kommen unverändert oben an."""
        async with LokalerMessagesServer(
            Antwortplan(status=200, body=b'{"a": 1}', headers={"X-Test": "ja"})
        ) as server:
            async with HttpxTransport() as transport:
                antwort = await transport.post_json(
                    f"{server.url}/v1/messages", {}, {"frage": "2+2"}, LAUF_SEKUNDEN
                )

            assert antwort.status_code == 200
            assert antwort.json() == {"a": 1}
            # Header kleingeschrieben — HTTP kennt keine Gross-/Kleinschreibung,
            # ein rohes `dict` aus einem Transport schon.
            assert antwort.headers["x-test"] == "ja"
            assert server.aufrufe == 1

    async def test_der_koerper_geht_wirklich_ueber_den_draht(self) -> None:
        """Gegenprobe zu allem Folgenden: Es wird tatsächlich gesendet.

        Ohne diesen Nachweis könnten die Fehlerfälle unten auch dann grün sein,
        wenn die Hülle gar nichts schickte.
        """
        async with LokalerMessagesServer() as server:
            async with HttpxTransport() as transport:
                await transport.post_json(
                    f"{server.url}/v1/messages",
                    {"anthropic-version": ANTHROPIC_VERSION},
                    {"frage": "2+2"},
                    LAUF_SEKUNDEN,
                )

            angekommen = server.anfragen[0]
            assert angekommen["method"] == "POST"
            assert angekommen["target"] == "/v1/messages"
            assert angekommen["headers"]["anthropic-version"] == ANTHROPIC_VERSION
            assert json.loads(angekommen["body"]) == {"frage": "2+2"}

    async def test_ausgang_2_langsame_antwort_reisst_die_zeitgrenze(self) -> None:
        """Die Hülle bricht selbst ab — nicht irgendeine Schicht darüber."""
        async with LokalerMessagesServer(
            Antwortplan(verzoegerung_sekunden=LANGSAM_SEKUNDEN)
        ) as server, HttpxTransport() as transport:
            with pytest.raises(TransportTimeoutError):
                await transport.post_json(
                    f"{server.url}/v1/messages", {}, {}, LAUF_SEKUNDEN
                )

    async def test_ausgang_3_abgerissener_koerper_ist_ein_verbindungsfehler(self) -> None:
        """`content-length` verspricht mehr, als kommt — und das muss auffallen.

        Der teure Fehler wäre nicht die Ausnahme, sondern ihr Ausbleiben: ein
        halb gelesener Körper, der als gültiges JSON durchginge.
        """
        voll = messages_body(NUTZLAST)
        async with LokalerMessagesServer(
            Antwortplan(body=voll, abbruch_nach_bytes=len(voll) // 3)
        ) as server, HttpxTransport() as transport:
            with pytest.raises(TransportConnectionError):
                await transport.post_json(
                    f"{server.url}/v1/messages", {}, {}, LAUF_SEKUNDEN
                )

    async def test_ausgang_8_schweigender_server(self) -> None:
        """Verbindung steht, Anfrage ist gelesen, Antwort kommt nie."""
        async with LokalerMessagesServer(Antwortplan(schweigen=True)) as server:
            async with HttpxTransport() as transport:
                with pytest.raises(TransportTimeoutError):
                    await transport.post_json(
                        f"{server.url}/v1/messages", {}, {}, LAUF_SEKUNDEN
                    )

            # Die Anfrage ist wirklich angekommen. Ohne diese Zeile wäre der Test
            # auch dann grün, wenn schon der Verbindungsaufbau gescheitert wäre.
            assert server.aufrufe == 1

    async def test_ein_geschlossener_port_ist_ein_verbindungsfehler(self) -> None:
        """Der Nachbarfall zu Ausgang 8: Es nimmt gar niemand ab."""
        async with LokalerMessagesServer() as server:
            adresse = server.url
        # Der Server ist hier bereits zu; die Adresse zeigt auf einen freien Port.

        async with HttpxTransport() as transport:
            with pytest.raises(TransportConnectionError):
                await transport.post_json(f"{adresse}/v1/messages", {}, {}, LAUF_SEKUNDEN)

    async def test_die_huelle_fasst_von_sich_aus_nicht_nach(self) -> None:
        """Ein Transport, der still wiederholt, verdoppelt Kosten unsichtbar.

        Gemessen am Server und nicht am Quelltext: Ein `retries=0` im Code ist
        eine Absicht, zwei Einträge in `server.anfragen` wären eine Tatsache.
        """
        async with LokalerMessagesServer(Antwortplan(status=503, body=b"{}")) as server:
            async with HttpxTransport() as transport:
                antwort = await transport.post_json(
                    f"{server.url}/v1/messages", {}, {}, LAUF_SEKUNDEN
                )

            assert antwort.status_code == 503
            assert server.aufrufe == 1


# --- Höhe 2: Adapter und Zugang -------------------------------------------------


class TestDieKetteBisZumHostfehler:
    """Adapter plus Wiederholregel plus Kostenzählung, über denselben Draht."""

    async def test_ausgang_1_ein_gueltiger_lauf_liefert_die_nutzlast(self) -> None:
        async with LokalerMessagesServer(
            Antwortplan(body=messages_body(NUTZLAST))
        ) as server:
            ergebnis = await provider_gegen(server).complete(anfrage())

        assert ergebnis.payload == NUTZLAST
        assert ergebnis.model == "lokal-testmodell-1"
        assert ergebnis.usage.input_tokens == 1234
        assert ergebnis.usage.output_tokens == 567
        assert ergebnis.latency_ms > 0

    async def test_ausgang_3_kein_halb_geparster_inhalt(self) -> None:
        """Der Abriss endet in `unavailable` — und die Nutzlast ist nirgends.

        Ein abgeschnittener Körper enthält den Anfang der echten Antwort. Würde
        er trotzdem geparst, käme eine *plausible* Teillösung heraus, und
        genau die wäre in Mathematik schlimmer als gar keine.
        """
        voll = messages_body(NUTZLAST)
        async with LokalerMessagesServer(
            Antwortplan(body=voll, abbruch_nach_bytes=len(voll) // 3)
        ) as server:
            with pytest.raises(OracleProviderError) as fehler:
                await provider_gegen(server).complete(anfrage())

        assert fehler.value.code is ProviderErrorCode.UNAVAILABLE
        assert "vollstaendig-gelesen" not in str(fehler.value)

    async def test_ausgang_4_429_wird_einmal_wiederholt_und_beide_laeufe_zaehlen(
        self,
    ) -> None:
        """Der Wartehinweis wird befolgt — und die Wiederholung kostet Geld.

        Der Kostendeckel zählt **vor** jedem Lauf. Ein Zähler, der erst den
        Erfolg buchte, ließe beliebig viele bezahlte Fehlversuche durch.
        """
        zaehler: list[int] = []
        async with LokalerMessagesServer(
            Antwortplan(status=429, headers={"retry-after": "0.01"}, body=b"{}"),
            Antwortplan(body=messages_body(NUTZLAST)),
        ) as server:
            ergebnis = await durchlauf(gateway_gegen(server, zaehler))

        assert ergebnis == NUTZLAST
        assert server.aufrufe == 2
        assert len(zaehler) == 2, "die Wiederholung wurde nicht gegen den Deckel gezaehlt"

    async def test_ausgang_5_serverfehler_wird_bis_zur_versuchsgrenze_wiederholt(
        self,
    ) -> None:
        """500 und 503 sind wiederholbar — aber nicht unbegrenzt."""
        zaehler: list[int] = []
        async with LokalerMessagesServer(
            Antwortplan(status=500, body=b'{"error": "kaputt"}'),
            Antwortplan(status=503, body=b'{"error": "ueberlastet"}'),
            Antwortplan(status=503, body=b'{"error": "ueberlastet"}'),
        ) as server:
            with pytest.raises(HostError) as fehler:
                await durchlauf(gateway_gegen(server, zaehler))

        assert fehler.value.code is ErrorCode.PROVIDER_UNAVAILABLE
        assert server.aufrufe == MAX_PROVIDER_ATTEMPTS
        assert len(zaehler) == MAX_PROVIDER_ATTEMPTS

    async def test_ausgang_6_400_wird_nicht_wiederholt(self) -> None:
        """Ein fehlerhafter Aufruf wird durch Wiederholen nicht richtig.

        Er kostet aber trotzdem. Deshalb bleibt es bei **einem** Lauf, und der
        Hostfehler ist `internal_error`: Ein 400 heißt, dass *unsere* Anfrage
        unbrauchbar war, nicht dass der Anbieter gestört ist.
        """
        zaehler: list[int] = []
        async with LokalerMessagesServer(
            Antwortplan(status=400, body=b'{"error": {"message": "schema abgelehnt"}}')
        ) as server:
            with pytest.raises(HostError) as fehler:
                await durchlauf(gateway_gegen(server, zaehler))

        assert fehler.value.code is ErrorCode.INTERNAL_ERROR
        assert server.aufrufe == 1
        assert len(zaehler) == 1

    async def test_der_anbietertext_verlaesst_den_adapter_nicht(self) -> None:
        """Gegenprobe zu Ausgang 6: Der Fehlerkörper wird nicht durchgereicht.

        Ein Anbieter darf in seiner Fehlermeldung zitieren, was er empfangen hat
        — und das wäre unser Bild und unser Prompt.
        """
        geheim = "ZITAT-AUS-UNSERER-ANFRAGE"
        async with LokalerMessagesServer(
            Antwortplan(status=400, body=json.dumps({"error": {"message": geheim}}).encode())
        ) as server:
            with pytest.raises(HostError) as fehler:
                await durchlauf(gateway_gegen(server))

        umschlag = json.dumps(fehler.value.details or {}, ensure_ascii=False)
        assert geheim not in umschlag
        assert geheim not in str(fehler.value)

    @pytest.mark.parametrize(
        ("name", "koerper"),
        [
            ("kein_json", b"<html>502 Bad Gateway</html>"),
            ("kein_objekt", b"[1, 2, 3]"),
            ("ohne_content", b'{"model": "x", "stop_reason": "end_turn"}'),
            ("ohne_textblock", b'{"content": [{"type": "thinking", "thinking": "..."}]}'),
            ("textblock_kein_json", b'{"content": [{"type": "text", "text": "nicht json"}]}'),
        ],
    )
    async def test_ausgang_7_unbrauchbarer_koerper_endet_ehrlich(
        self, name: str, koerper: bytes
    ) -> None:
        """Jeder Fehlgriff endet in `invalid_output` — nie in einer Ausnahme.

        `200` mit Müll darin ist der Fall, in dem ein Adapter am ehesten mit
        einem `KeyError` oder `IndexError` nach oben durchschlägt. Dort wäre er
        `internal_error` und als Modellproblem nicht mehr erkennbar.
        """
        async with LokalerMessagesServer(Antwortplan(status=200, body=koerper)) as server:
            with pytest.raises(OracleProviderError) as fehler:
                await provider_gegen(server).complete(anfrage())

        assert fehler.value.code is ProviderErrorCode.INVALID_OUTPUT, name

    async def test_kein_schluessel_in_fehlern_und_ausnahmen(self) -> None:
        """Der Schlüssel geht über den Draht — und sonst nirgendwohin.

        Geprüft an drei Ausgängen zugleich, weil ein Leck typischerweise an
        genau einem entsteht: im Ausnahmetext, in den Fehlerdetails oder in der
        Zeichenkettendarstellung des Providers.
        """
        wert = TESTSCHLUESSEL.get_secret_value()
        async with LokalerMessagesServer(
            Antwortplan(status=401, body=b'{"error": "nope"}')
        ) as server:
            adapter = provider_gegen(server)
            with pytest.raises(OracleProviderError) as roh:
                await adapter.complete(anfrage())
            with pytest.raises(HostError) as host:
                await durchlauf(gateway_gegen(server))

            # Der Schluessel steht in der Kopfzeile — sonst waere der Test
            # gegenstandslos, weil gar keiner unterwegs waere.
            assert server.anfragen[0]["headers"]["x-api-key"] == wert

        for text in (
            str(roh.value),
            repr(roh.value),
            str(host.value),
            json.dumps(host.value.details or {}),
            repr(adapter),
        ):
            assert wert not in text


# --- Höhe 3: der Fachzustand ----------------------------------------------------


class TestDerZustandDesSolves:
    """Was am Ende in `result_status` steht — die Frage aus Befund B-4."""

    async def test_ausgang_2_ein_haengender_provider_endet_in_failed(self) -> None:
        """Der Kern von B-4: kein `pending`, das bis zum Shutdown steht.

        Der Lauf hier geht durch den **Hintergrundpfad** von Modul B, also durch
        den einen Pfad ohne Middleware über sich. Vor Auftrag 25a wartete
        `_rufe_provider` unbegrenzt; ein Provider, der die Verbindung hält, ließ
        `result_status` auf `pending` stehen, und jeder Abruf des Agenten bekam
        dieselbe Auskunft.
        """
        zustaende: list[str] = []
        async with LokalerMessagesServer(
            Antwortplan(verzoegerung_sekunden=LANGSAM_SEKUNDEN)
        ) as server:
            with pytest.raises(HostError) as fehler:
                await durchlauf(gateway_gegen(server))
            zustaende.append(fehler.value.code.value)

        # `request_timeout` ist die Abbildung von `ProviderErrorCode.TIMEOUT`.
        # An upload that gets it answers `504 request_timeout`; until modules B
        # and C were removed a solve that got it ended in `failed`.
        assert zustaende == [ErrorCode.REQUEST_TIMEOUT.value]
        # Beide Versuche haben stattgefunden und wurden beide abgeschnitten.
        assert server.aufrufe == MAX_PROVIDER_ATTEMPTS

    async def test_ausgang_8_schweigen_endet_ebenfalls_in_einem_endzustand(self) -> None:
        """Ein Server, der nie antwortet, ist derselbe Ausgang wie ein langsamer."""
        async with LokalerMessagesServer(Antwortplan(schweigen=True)) as server:
            with pytest.raises(HostError) as fehler:
                await durchlauf(gateway_gegen(server))

        assert fehler.value.code is ErrorCode.REQUEST_TIMEOUT
        assert server.aufrufe == MAX_PROVIDER_ATTEMPTS

    async def test_die_zeitgrenze_wird_wirklich_eingehalten(self) -> None:
        """Kein Timingtest — eine Obergrenze mit einer Größenordnung Luft.

        Zugesichert wird nur: Zwei abgeschnittene Läufe zu je 0,3 s brauchen
        zusammen weniger als die 1,5 s, die der Server hätte warten lassen. Ohne
        die Grenze wären es mindestens 1,5 s.
        """
        async with LokalerMessagesServer(
            Antwortplan(verzoegerung_sekunden=LANGSAM_SEKUNDEN)
        ) as server:
            beginn = asyncio.get_running_loop().time()
            with pytest.raises(HostError):
                await durchlauf(gateway_gegen(server))
            dauer = asyncio.get_running_loop().time() - beginn

        assert dauer < LANGSAM_SEKUNDEN, f"Der Lauf dauerte {dauer:.2f} s"
