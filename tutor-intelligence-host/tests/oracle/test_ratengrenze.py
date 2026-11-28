"""**Ratengrenze.** Begonnene Anfragen je Zeitfenster, global und je Ressource.

`Fensterzaehler` zählt **begonnene Anfragen** je Zeitfenster, gleich wie lange
eine dauert. Until the cut of modules B and C a second tool stood next to it:
`Gleichzeitigkeit` bounded the long polls of rule Z at
`GET /get-solution/{subexerciseId}`. The route reads the store now and answers
at once; the counter, its two rows and its tests went with the long poll.

## Deterministisch, ohne `sleep`

Die Uhr des Zählers ist einsetzbar. Kein Test wartet, und keiner misst.
"""

from __future__ import annotations

import pathlib

import httpx

from app.core.config import Settings
from app.core.errors import ErrorCode
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import create_app
from app.oracle.router_agent import ORACLE_SOLUTION_PATH
from tests.conftest import agent_headers, konfiguriere, run_lifespan

#: Die Teilaufgabe, an der dieses Modul arbeitet.
TEILAUFGABE = "sub_rate"


def loesungspfad(subexercise_id: str = TEILAUFGABE) -> str:
    return ORACLE_SOLUTION_PATH.format(subexerciseId=subexercise_id)


class TestRatengrenzeUeberDieRoute:
    async def test_zu_viele_begonnene_anfragen_werden_abgewiesen(
        self,
        settings: Settings,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        konfiguriere(eingerichteter_pfad, rate_limit_global_requests=3)
        app = create_app(settings, clock=clock, id_factory=id_factory)

        async with run_lifespan(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://host.test", headers=agent_headers()
            ) as client:
                stati = [
                    (
                        await client.get(loesungspfad("sub_x"))
                    ).status_code
                    for _ in range(4)
                ]
                letzte = await client.get(loesungspfad("sub_x"))

        # Die ersten drei laufen fachlich durch (404, die Teilaufgabe gibt es nicht),
        # ab der vierten greift die Grenze.
        assert stati == [404, 404, 404, 503]
        assert letzte.json()["error"]["code"] == ErrorCode.PROVIDER_UNAVAILABLE.value
        assert letzte.json()["error"]["details"]["reason"] == "rate_limited"
        assert letzte.json()["error"]["retryable"] is True

    async def test_die_gesundheitspruefung_bleibt_frei(
        self,
        settings: Settings,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        """Ein Orchestrator, dessen Healthcheck in eine Ratengrenze läuft,
        startet den Container neu — und macht aus einer Lastspitze einen Ausfall.
        """
        konfiguriere(eingerichteter_pfad, rate_limit_global_requests=1)
        app = create_app(settings, clock=clock, id_factory=id_factory)

        async with run_lifespan(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://host.test"
            ) as client:
                stati = [(await client.get("/health/live")).status_code for _ in range(5)]

        assert stati == [200] * 5

    async def test_die_ressourcengrenze_trifft_nur_ihre_eigene_ressource(
        self,
        settings: Settings,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        """Sonst könnte eine laute Teilaufgabe alle anderen mit abschalten.

        **Der Schluessel ist seit Auftrag 29 der Pfadparameter** und nicht mehr
        `?oracleSessionId=`. Den Parameter schickt seit Auftrag 28 niemand mehr;
        der Zaehler zaehlte damit nichts — ein Test darueber waere gruen
        geblieben, ohne etwas zu pruefen (Auftrag 28a §4 hat den Zustand
        benannt, dieser Auftrag schliesst ihn).
        """
        konfiguriere(
            eingerichteter_pfad,
            rate_limit_global_requests=1000,
            rate_limit_user_requests=2,
        )
        app = create_app(settings, clock=clock, id_factory=id_factory)

        async with run_lifespan(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://host.test", headers=agent_headers()
            ) as client:
                for _ in range(3):
                    await client.get(loesungspfad("sub_laut"))
                laut = await client.get(loesungspfad("sub_laut"))
                leise = await client.get(loesungspfad("sub_leise"))

        assert laut.status_code == 503
        assert leise.status_code == 404  # unbekannte Teilaufgabe, aber nicht gesperrt

    async def test_ohne_secret_zaehlt_die_anfrage_nicht_gegen_die_ressource(
        self,
        settings: Settings,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        """Ein Fremder soll das Kontingent eines echten Aufrufers nicht aufbrauchen.

        Deshalb steht die Secretprüfung **vor** dem Zähler. Sonst wäre die
        Ratengrenze aus der Ferne als Sperre gegen fremde Teilaufgaben benutzbar
        — und man bräuchte dafür nur die Kennung zu erraten.
        """
        konfiguriere(eingerichteter_pfad, rate_limit_user_requests=2)
        app = create_app(settings, clock=clock, id_factory=id_factory)

        async with run_lifespan(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://host.test"
            ) as client:
                for _ in range(10):
                    ohne = await client.get(loesungspfad("sub_opfer"))
                    assert ohne.status_code == 404

                mit = await client.get(
                    loesungspfad("sub_opfer"), headers=agent_headers()
                )

        # Das Kontingent der Ressource ist unberuehrt: die erste echte Anfrage
        # kommt durch und sieht den Fachzustand — `no_subexercise` und nicht
        # `rate_limited`.
        assert mit.status_code == 404
        assert mit.json()["error"]["details"]["reason"] == "no_subexercise"
