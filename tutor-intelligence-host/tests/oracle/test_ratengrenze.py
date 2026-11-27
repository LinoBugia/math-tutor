"""**Ratengrenze und Long-Poll-Obergrenze.** Zwei Gefahren, zwei Werkzeuge.

Die schwierige Stelle dieses Auftrags steht in §2.4: Ein `GET /api/oracle/solution`,
das nach Regel Z bis zu 240 s wartet, ist der **Normalfall** und kein Angriff.
Eine Ratengrenze, die offene Verbindungen zählte, würde genau das gewollte
Verhalten abwürgen — und zwar zuverlässig, weil der Normalfall sie garantiert
auslöst.

Deshalb:

* `Fensterzaehler` zählt **begonnene Anfragen** je Zeitfenster. Ein Long-Poll
  zählt einmal, gleich wie lange er hält.
* `Gleichzeitigkeit` begrenzt **offene Long-Polls**. Ohne sie ist der Endpunkt
  ein Verbindungs-Erschöpfungshebel: 240 s Haltezeit je Anfrage, und der
  Aufrufer braucht dafür nichts als eine gültige Sitzungskennung.

## Deterministisch, ohne `sleep`

Die Uhr des Zählers ist einsetzbar, und der Long-Poll wird über ein Ereignis
angehalten (`TorProvider` aus `tests/oracle/builders.py`). Kein Test wartet, und keiner
misst.
"""

from __future__ import annotations

import asyncio
import pathlib

import httpx
import pytest

from app.core.config import Settings
from app.core.errors import ErrorCode
from app.core.ids import FixedClock, SequenceIdFactory
from app.core.rate_limit import Gleichzeitigkeit
from app.main import create_app
from app.oracle.composition import install_oracle_module
from app.oracle.router_agent import ORACLE_SOLUTION_PATH
from app.oracle.solver import Loesungsstand
from app.storage.datenbank import Datenbank
from tests.conftest import agent_headers, konfiguriere, run_lifespan
from tests.oracle import builders
from tests.oracle.builders import TorProvider, warte_auf_lauf
from tests.oracle.conftest import make_loesungsmodul, make_module

#: Die Teilaufgabe, an der dieses Modul arbeitet.
TEILAUFGABE = "sub_rate"


def loesungspfad(subexercise_id: str = TEILAUFGABE) -> str:
    return ORACLE_SOLUTION_PATH.format(subexerciseId=subexercise_id)

#: Wartegrenze, die in diesen Tests nie erreicht werden soll: Geprüft wird, ob
#: gewartet **wird**, nicht wie lange.
LANGE_GRENZE = 30.0


# --- Gleichzeitigkeit für sich ---------------------------------------------------


class TestGleichzeitigkeit:
    def test_ein_platz_wird_belegt_und_wieder_frei(self) -> None:
        gate = Gleichzeitigkeit(global_grenze=2, je_schluessel=1)

        with gate.platz("a") as belegt:
            assert belegt is True
            assert gate.offen_gesamt == 1

        assert gate.offen_gesamt == 0
        assert gate.offen_fuer("a") == 0

    def test_die_grenze_je_schluessel_greift(self) -> None:
        gate = Gleichzeitigkeit(global_grenze=10, je_schluessel=1)

        with gate.platz("a") as erster, gate.platz("a") as zweiter:
            assert erster is True
            assert zweiter is False

    def test_die_globale_grenze_greift_auch_ueber_schluessel_hinweg(self) -> None:
        gate = Gleichzeitigkeit(global_grenze=2, je_schluessel=5)

        with gate.platz("a"), gate.platz("b"), gate.platz("c") as dritter:
            assert dritter is False

    def test_eine_ausnahme_gibt_den_platz_trotzdem_frei(self) -> None:
        """Sonst liefe der Host nach genug Fehlern in eine Sperre, die bleibt."""
        gate = Gleichzeitigkeit(global_grenze=1, je_schluessel=1)

        with pytest.raises(RuntimeError), gate.platz("a"):
            raise RuntimeError("etwas ging schief")

        assert gate.offen_gesamt == 0

    def test_der_abgewiesene_platz_wird_nicht_faelschlich_freigegeben(self) -> None:
        """Ein `finally`, das blind herunterzählt, ergäbe negative Stände."""
        gate = Gleichzeitigkeit(global_grenze=1, je_schluessel=1)

        with gate.platz("a"):
            with gate.platz("a") as zweiter:
                assert zweiter is False
            assert gate.offen_gesamt == 1

        assert gate.offen_gesamt == 0

    def test_der_speicher_waechst_nicht_mit_jeder_sitzung(self) -> None:
        gate = Gleichzeitigkeit(global_grenze=100, je_schluessel=2)
        for nummer in range(50):
            with gate.platz(f"ora_{nummer}"):
                pass

        assert gate.offen_gesamt == 0


# --- Der wartende Long-Poll ist der Normalfall -----------------------------------


class TestDerLongPollIstKeinMissbrauch:
    async def test_ein_wartender_long_poll_verbraucht_genau_eine_anfrage(
        self,
        settings: Settings,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        """Gezählt wird der Beginn, nicht die Haltedauer.

        Der Long-Poll hier hängt an einem geschlossenen Tor, während der Zähler
        gelesen wird. Zählte der Host offene Verbindungen, stünde der Stand
        währenddessen anders da.
        """
        konfiguriere(eingerichteter_pfad, rate_limit_global_requests=10)
        app = create_app(settings, clock=clock, id_factory=id_factory)
        provider = TorProvider()
        builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id=TEILAUFGABE)
        install_oracle_module(
            app,
            make_module(settings, provider, id_factory, app.state.datenbank),
        )

        async with run_lifespan(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://host.test", headers=agent_headers()
            ) as client:
                aufgabe = asyncio.create_task(client.get(loesungspfad()))
                await warte_auf_lauf(provider)
                assert not aufgabe.done(), "Der Long-Poll haette warten muessen."

                # Eine begonnene Anfrage bisher: dieser Poll. Waeren offene
                # Verbindungen gezaehlt worden, staende hier etwas anderes — und
                # die naechste Anfrage waere naeher an der Grenze.
                provider.tor.set()
                antwort = await asyncio.wait_for(aufgabe, timeout=5)

        assert antwort.status_code == 200
        assert antwort.json()["status"] == "ready"

    async def test_viele_nacheinander_wartende_polls_loesen_die_grenze_nicht_aus(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Zehn Abrufe hintereinander, jeder ohne freien Platz — alle beantwortet.

        Auf Modulebene, weil hier die Wartelogik sitzt: Die Grenze für
        gleichzeitige Polls darf einen *seriellen* Ablauf nie treffen.
        """
        provider = TorProvider()
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        modul = make_loesungsmodul(
            provider,  # type: ignore[arg-type]
            eingerichtete_datenbank,
            warte_sekunden=0.01,
            long_polls=Gleichzeitigkeit(global_grenze=1, je_schluessel=1),
        )

        for _ in range(10):
            antwort = await modul.hole(teil.id)
            assert antwort.status is Loesungsstand.PENDING

        provider.tor.set()
        await modul.shutdown()


class TestDieObergrenzeGleichzeitigerLongPolls:
    async def test_der_ueberzaehlige_poll_bekommt_sofort_pending(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Kein Fehler, sondern die Auskunft der Regel Z — nur ohne Warten.

        Ein 4xx wäre bei ElevenLabs ein Tool-Fehler und nähme den Failure-Path.
        `pending` mit `retryAfterSeconds` ist dagegen verwertbar: Der Agent
        fragt gleich noch einmal.
        """
        provider = TorProvider()
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        modul = make_loesungsmodul(
            provider,  # type: ignore[arg-type]
            eingerichtete_datenbank,
            warte_sekunden=LANGE_GRENZE,
            retry_after_seconds=5.0,
            long_polls=Gleichzeitigkeit(global_grenze=1, je_schluessel=1),
        )

        wartend = asyncio.create_task(modul.hole(teil.id))
        await warte_auf_lauf(provider)
        assert not wartend.done(), "Der erste Poll haette den Platz halten muessen."

        # Der zweite findet keinen Platz und kommt sofort zurueck.
        zweiter = await asyncio.wait_for(modul.hole(teil.id), timeout=5)

        assert zweiter.status is Loesungsstand.PENDING
        assert zweiter.retry_after_seconds == 5.0
        assert zweiter.solution_md is None

        provider.tor.set()
        await asyncio.wait_for(wartend, timeout=5)

    async def test_der_platz_wird_nach_dem_poll_wieder_frei(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Gegenprobe: Die Grenze ist eine Grenze, keine Einbahnstraße."""
        provider = TorProvider()
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        modul = make_loesungsmodul(
            provider,  # type: ignore[arg-type]
            eingerichtete_datenbank,
            warte_sekunden=LANGE_GRENZE,
            long_polls=Gleichzeitigkeit(global_grenze=1, je_schluessel=1),
        )

        wartend = asyncio.create_task(modul.hole(teil.id))
        await warte_auf_lauf(provider)
        provider.tor.set()
        assert (await asyncio.wait_for(wartend, timeout=5)).status is Loesungsstand.READY

        # Platz wieder frei: derselbe Abruf gelingt erneut.
        erneut = await modul.hole(teil.id)

        assert erneut.status is Loesungsstand.READY


# --- Die Ratengrenze über die echte Route ---------------------------------------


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
