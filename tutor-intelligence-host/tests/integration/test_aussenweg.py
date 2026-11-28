"""**Der aeussere Weg.** Zwei Nachweise, und der negative ist der wichtigere.

> **Von aussen ist genau der Agent-Realm erreichbar. Der Client-Realm ist von
> aussen nicht ungeschuetzt, sondern nicht vorhanden.**
> (Auftrag 31 §2.2)

## Warum der negative Nachweis der wichtigere ist

Der positive sagt: die zwei Agent-Routen antworten. Faende jemand einen Weg,
`POST /api/exercises` von aussen zu erreichen, bliebe er trotzdem gruen — der
positive Nachweis prueft, was **da** ist, und ein Leck ist etwas, das nicht da
sein darf.

`POST /api/exercises` startet einen Vision-Lauf. `user_id` ist auf diesem Weg
`None`, der Kostendeckel je Nutzer greift dort also nicht, und der
Zaehlschluessel der Ratengrenze ist die adressierte Ressource, nicht der
Aufrufer. Hinter einer oeffentlichen Adresse ist das eine unauthentifizierte
Route, die auf Zuruf Geld ausgibt.

## Die Menge kommt aus der **gebauten App**, nicht aus einer Liste hier

Nach der Bauform von `anzufahrende_agent_routen()` in
`tests/integration/test_realm_grenze.py`: `client_realm_routen()` liest die
Routen der gebauten App und liefert alles, was nicht Agent-Realm ist. Eine
Client-Route, die morgen jemand hinzufuegt, faellt damit **von selbst** unter
den negativen Nachweis — ohne dass hier eine Zeile gepflegt wird.

Dass das wirklich so ist und nicht nur so aussieht, zeigt
`TestEineNeueClientRouteFaelltVonSelbstDarunter`: Der Test haengt zur Laufzeit
eine zusaetzliche Client-Route in eine gebaute App und verlangt, dass die
geprueft Menge **waechst** und die neue Route mit abgewiesen wird.

## Die zwei Richtungen, in denen eine Pfadpruefung brechen kann

`AussenTor` entscheidet vor dem Routing und sieht nur den Pfad. Deshalb steht
neben den beiden Nachweisen die Startpruefung `pruefe_realmgrenze()` — und
deshalb wird sie hier in **beide** Richtungen falsifiziert:
`TestDieRealmsDuerfenSichNichtUeberschneiden`.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Any

import httpx
import pytest

from app.aussen import (
    AGENT_MODUL,
    AeussererWegError,
    AussenTor,
    LeererAussenwegError,
    RealmUeberschneidungError,
    aussen_app,
    aussen_erreichbare_pfade,
    innen_erreichbare_pfade,
    pruefe_realmgrenze,
    routeneintraege,
)
from app.oracle.router_agent import (
    ORACLE_SAVE_SOLUTION_PATH,
    ORACLE_SOLUTION_PATH,
    ORACLE_SYMBOL_CLASSES_PATH,
)
from app.oracle.router_client import EXERCISE_PATH, UPLOAD_EXERCISE_PATH
from tests.baum import BAUM, python_dateien
from tests.conftest import agent_headers, run_lifespan
from tests.integration.test_realm_grenze import (
    CORS_HEADER,
    ERLAUBT,
    MINDESTENS_AGENT_ROUTEN,
    TEILAUFGABE,
    anzufahrende_agent_routen,
    konkret,
    loesungspfad,
    ohne_jede_freigabe,
)
from tests.routen import client_realm_routen, registrierte_routen

#: Untergrenze der Routen, die **nicht** nach aussen gehoeren.
#:
#: Heute sind es sechs: `POST /api/exercises`, `GET /api/exercises/{exerciseId}`,
#: `GET /health/live`, `GET /health/ready` — und die zwei zusaetzlichen
#: Methodeneintraege, die FastAPI fuer dieselben Pfade nicht anlegt. Gezaehlt
#: werden Routen, nicht Pfade; die Zahl vier ist der Bestand, sechs waere zu
#: hoch. Dieselbe Zahl fuehrt `tests/oracle/test_invariante_s_routen.py` als
#: `MINDESTENS_CLIENT_ROUTEN`.
#:
#: Ohne diese Schranke waere der negative Nachweis eine Aussage ueber die leere
#: Menge — und damit die achte Erscheinung desselben Fehlers.
MINDESTENS_INNEN_ROUTEN = 4

#: Untergrenze der Probepfade der Eigenschaftspruefung (`TestTorUndStartpruefung…`).
#:
#: Heute sind es 8 eigene Routen x 6 Probeformen x 2 Methoden = 96; die Schranke
#: liegt nach der Regel aus `tests/baum.py` bei rund der Haelfte. Sie faellt,
#: sobald der Routenabstieg, die Formen oder die Methoden wegbrechen — und ohne
#: sie waere die Allaussage darunter ueber der leeren Menge wahr.
MINDESTENS_PROBEPFADE = 48

#: Die Pfadmenge, mit der die Rueckrichtung ein Tor baut, das **nichts** abweist.
#:
#: `{alles:path}` frisst jeden Pfad. Dieses Tor steht in genau einem Test und
#: dient dort nur dazu, das Routing ueberhaupt zu erreichen — der Betrieb baut
#: seines mit `aussen_erreichbare_pfade()`.
INNEN_PROBE = frozenset({"/{alles:path}"})

#: Pfade, die es im Host **nicht** gibt. Fuer den Vergleich der Ablehnungen.
#:
#: Absichtlich zwei Formen: einer, der wie eine Agent-Route aussieht, und einer,
#: der wie gar nichts aussieht. Von aussen muessen beide dasselbe liefern wie
#: eine echte Route ohne Secret.
UNBEKANNTE_PFADE = ("/get-solution", "/es-gibt-mich-nicht")

#: Kopfzeilen, die eine Ablehnung tragen darf. Alles darueber hinaus waere eine
#: Auskunft.
ERLAUBTE_ABLEHNUNGSKOPFZEILEN = frozenset(
    {"content-type", "content-length", "x-request-id", "cache-control"}
)


def test_die_untergrenzen_dieser_datei_sind_keine_null() -> None:
    """Jede Zahl dieser Datei, an einer Stelle nachgerechnet.

    `tests/grundmengen.py` verlangt fuer jede Modulkonstante, ueber die
    parametrisiert oder iteriert wird, eine Kardinalitaetsschranke. Die drei hier
    sind Grundmengen genau in diesem Sinn.
    """
    assert MINDESTENS_INNEN_ROUTEN >= 4
    assert MINDESTENS_AGENT_ROUTEN == 3
    assert MINDESTENS_PROBEPFADE >= 48
    assert len(UNBEKANNTE_PFADE) == 2
    assert len(ERLAUBTE_ABLEHNUNGSKOPFZEILEN) == 4


# --- Umgebung: eine gebaute App, dazu ihr innerer und ihr aeusserer Zugang ------


@pytest.fixture
async def gebaute_app(settings: Any, clock: Any, id_factory: Any) -> Any:
    """Dieselbe App, die `app/server.py` baut — mit echtem Oracle-Modul.

    Echt und nicht `NotConfiguredOracleEngine`, weil der positive Nachweis eine
    Antwort mit **wirklichem** Loesungsinhalt braucht: Ein leerer Koerper waere
    auch dann harmlos, wenn das Tor offenstuende.
    """
    from app.core.ids import FixedClock, SequenceIdFactory
    from app.main import create_app
    from app.oracle.composition import install_oracle_module
    from tests.oracle import builders
    from tests.oracle.conftest import make_module

    assert isinstance(clock, FixedClock) and isinstance(id_factory, SequenceIdFactory)
    app = create_app(settings, clock=clock, id_factory=id_factory)
    modul = make_module(settings, builders.RoutedProvider(), id_factory, app.state.datenbank)
    install_oracle_module(app, modul)
    builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id=TEILAUFGABE)
    # The solution is stored as the oracle agent's save leaves it: the read
    # route only reads the store since modules B and C were removed.
    builders.lege_loesung_an(
        app.state.datenbank, teilaufgabe_id=TEILAUFGABE, loesung_id=f"sol_{TEILAUFGABE}"
    )
    async with run_lifespan(app):
        yield app


@pytest.fixture
async def aussen_client(gebaute_app: Any) -> Any:
    """Der Weg von aussen: **durch** `AussenTor`, gebaut wie im Betrieb.

    `aussen_app()` und nicht ein von Hand zusammengesetztes Tor — ein Nachweis,
    der eine andere Huelle pruefte als `app/server.py` benutzt, waere keiner.

    Ohne Vorgabe-Secret: Wer es unsichtbar mitschickte, koennte die Ablehnung
    nie sehen.
    """
    tor = aussen_app(gebaute_app)
    transport = httpx.ASGITransport(app=tor)
    async with httpx.AsyncClient(transport=transport, base_url="http://aussen.test") as instance:
        instance.app = gebaute_app  # type: ignore[attr-defined]
        instance.tor = tor  # type: ignore[attr-defined]
        yield instance


@pytest.fixture
async def innen_client(gebaute_app: Any) -> Any:
    """Der Weg von innen: dieselbe App, ohne Tor. Die Kontrolle zu jedem Verwurf."""
    transport = httpx.ASGITransport(app=gebaute_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://innen.test") as instance:
        instance.app = gebaute_app  # type: ignore[attr-defined]
        yield instance


def innen_routen(app: Any) -> list[tuple[str, str]]:
    """`(Methode, konkreter Pfad)` je Route, die **nicht** nach aussen gehoert.

    Aus der gebauten App, nach der Bauform von `anzufahrende_agent_routen()`.
    `client_realm_routen()` liefert jede eigene Nicht-Agent-Route —
    `/health/*` eingeschlossen, weil auch sie von aussen nicht erreichbar sein
    soll (§2.3, Entscheidung zu `/health`).
    """
    return [
        (methode, konkret(eintrag.pfad))
        for eintrag in client_realm_routen(app, mindestens=MINDESTENS_INNEN_ROUTEN)
        for methode in eintrag.methoden
        if methode in {"GET", "POST", "PUT", "PATCH", "DELETE"}
    ]


# --- Nachweis 1, positiv: genau die Agent-Routen, und sie verlangen das Secret ---


class TestPositivGenauDerAgentRealm:
    """Was von aussen antwortet — und dass es weiterhin das Secret verlangt."""

    def test_die_menge_ist_genau_der_geschuetzte_agent_realm(self, gebaute_app: Any) -> None:
        """Die Aussage in einer Zeile, gegen die gebaute App gerechnet.

        Nicht gegen eine Liste hier: Die eine Seite kommt aus
        `aussen_erreichbare_pfade()` (Host), die andere aus `agent_routen()`
        (`tests/routen.py`). Zwei unabhaengige Ableitungen aus **derselben**
        gebauten App muessen dasselbe ergeben.
        """
        aus_dem_host = aussen_erreichbare_pfade(gebaute_app)
        aus_dem_test = {
            eintrag.pfad
            for eintrag in registrierte_routen(gebaute_app, mindestens=MINDESTENS_INNEN_ROUTEN)
            if eintrag.ist_agent_realm
        }

        assert aus_dem_host == aus_dem_test
        # Since order W1-02 the oracle sub-agent's way back joined; `/reconsult`
        # went with module C. Three paths are left.
        assert aus_dem_host == {
            ORACLE_SOLUTION_PATH,
            ORACLE_SAVE_SOLUTION_PATH,
            ORACLE_SYMBOL_CLASSES_PATH,
        }

    async def test_jede_agent_route_antwortet_von_aussen_mit_secret(
        self, aussen_client: httpx.AsyncClient
    ) -> None:
        """Die Gegenrichtung zum Verwurf: mit Secret ist keine 404 mehr zulaessig.

        Ohne sie waere „404 fuer alles ausser dem Agent-Realm" auch dadurch
        erfuellt, dass der aeussere Weg gar nichts bedient.
        """
        for methode, pfad in anzufahrende_agent_routen(  # type: ignore[attr-defined]
            aussen_client.app
        ):
            antwort = await aussen_client.request(
                methode, pfad, headers=agent_headers(), json={}
            )

            assert antwort.status_code in {200, 422}, (
                f"{methode} {pfad} von aussen mit Secret: "
                f"{antwort.status_code} {antwort.text}"
            )

    async def test_die_loesung_geht_wirklich_hinaus_und_ohne_jede_freigabe(
        self, aussen_client: httpx.AsyncClient
    ) -> None:
        """Der Ernstfall: eine echte Loesung ueber den aeusseren Weg.

        Zwei Zusicherungen in einer, und beide sind noetig. **Dass** die Loesung
        hinausgeht, ist der Zweck des aeusseren Wegs — ohne sie kann ElevenLabs
        nicht unterrichten. **Dass sie keine CORS-Zusage traegt**, ist Invariante
        S auf der Transportebene: Eine Freigabe hier liefert dem Schueler seine
        eigene Loesung.
        """
        antwort = await aussen_client.get(
            loesungspfad(), headers={**agent_headers(), "origin": ERLAUBT}
        )

        assert antwort.status_code == 200, antwort.text
        assert antwort.json()["status"] == "ready", antwort.text
        assert antwort.json()["solutionMd"]
        ohne_jede_freigabe(antwort, "aussen GET /get-solution (200, mit Loesung)")

    async def test_ohne_secret_bleibt_auch_von_aussen_alles_zu(
        self, aussen_client: httpx.AsyncClient
    ) -> None:
        """Das Tor ersetzt die Secret-Pflicht nicht, es steht davor."""
        for methode, pfad in anzufahrende_agent_routen(  # type: ignore[attr-defined]
            aussen_client.app
        ):
            antwort = await aussen_client.request(
                methode, pfad, headers={"origin": ERLAUBT}, json={}
            )

            wo = f"aussen {methode} {pfad} ohne Secret"
            assert antwort.status_code == 404, f"{wo}: {antwort.status_code}"
            assert antwort.json()["error"]["code"] == "not_found", wo
            assert "solutionMd" not in antwort.text, wo
            ohne_jede_freigabe(antwort, wo)


# --- Nachweis 2, negativ: nichts sonst, und die Menge kommt aus der App ----------


class TestNegativKeineEinzigeClientRoute:
    """**Der wichtigere Nachweis.** Er zaehlt, was nicht da sein darf."""

    def test_es_gibt_ueberhaupt_routen_zu_verwerfen(self, gebaute_app: Any) -> None:
        """Die Untergrenze. Ohne sie waere alles darunter ueber der leeren Menge gruen."""
        gefunden = innen_routen(gebaute_app)

        assert len(gefunden) >= MINDESTENS_INNEN_ROUTEN, gefunden
        pfade = {pfad for _, pfad in gefunden}
        # Die zwei, um die es dem Auftrag geht, namentlich — damit ein Umbau der
        # Ableitung nicht unbemerkt genau sie herausfallen laesst.
        assert konkret(UPLOAD_EXERCISE_PATH) in pfade
        assert konkret(EXERCISE_PATH) in pfade

    async def test_keine_davon_ist_von_aussen_erreichbar(
        self, aussen_client: httpx.AsyncClient
    ) -> None:
        """Die Zusicherung selbst — ueber alle Nicht-Agent-Routen in einer Schleife.

        Mit gueltigem Secret **und** erlaubter Herkunft: Der gefaehrliche Fall
        ist nicht der Fremde ohne alles, sondern der, der das Secret aus einer
        Konfiguration hat und damit die billige Route anfaehrt.
        """
        for methode, pfad in innen_routen(aussen_client.app):  # type: ignore[attr-defined]
            antwort = await aussen_client.request(
                methode,
                pfad,
                headers={**agent_headers(), "origin": ERLAUBT, "content-type": "image/png"},
                content=b"\x89PNG\r\n\x1a\n",
            )

            wo = f"aussen {methode} {pfad}"
            assert antwort.status_code == 404, f"{wo}: {antwort.status_code} {antwort.text}"
            assert antwort.json()["error"]["code"] == "not_found", wo
            ohne_jede_freigabe(antwort, wo)

    async def test_dieselben_routen_antworten_von_innen_sehr_wohl(
        self, innen_client: httpx.AsyncClient
    ) -> None:
        """Die Kontrolle. **Ohne sie bewiese der Verwurf nichts.**

        Ein kaputter Host antwortet auf alles mit 404, und der Test darueber
        waere gruen.

        Unterschieden wird an den `details` des Umschlags, nicht am Statuscode:
        Eine Kennung, die es nicht gibt, ist auch von innen 404 — aber ein
        **fachliches**, mit `{"module": "oracle", "reason": …}`. Die Ablehnung
        des Tors und die 404 aus dem Routing tragen `details: null`. Genau
        dieser Unterschied trennt „die Route gibt es nicht" von „die Route hat
        geantwortet".

        Der Weg ueber die `details` und nicht ueber eine Kennung je Pfad ist
        Absicht: Eine Zuordnung Pfad → Beispielkennung waere eine gepflegte
        Liste, und dann waechse dieser Nachweis nicht mehr von selbst mit.
        """
        for methode, pfad in innen_routen(innen_client.app):  # type: ignore[attr-defined]
            antwort = await innen_client.request(
                methode,
                pfad,
                headers={"origin": ERLAUBT, "content-type": "image/png"},
                content=b"\x89PNG\r\n\x1a\n",
            )

            unerreicht = (
                antwort.status_code == 404 and antwort.json()["error"]["details"] is None
            )
            assert not unerreicht, (
                f"innen {methode} {pfad}: 404 ohne fachliche `details` — die "
                f"Route wurde gar nicht erreicht. Dann ist der Verwurf von "
                f"aussen keine Aussage ueber den aeusseren Weg, sondern ueber "
                f"einen kaputten Host."
            )

    async def test_auch_die_gesundheitsauskunft_bleibt_drinnen(
        self, aussen_client: httpx.AsyncClient, innen_client: httpx.AsyncClient
    ) -> None:
        """`/health` ist von aussen nicht sichtbar — die Entscheidung aus §2.3.

        `/health/ready` nennt `agentRealm`, `oracleBranch`, `environment` und die
        Gruende einer fehlenden Bereitschaft. `"agentRealm": "generated"` sagt
        einem Fremden, dass das Secret erzeugt und nicht konfiguriert ist — also
        dass es geraten werden kann statt gebrochen werden zu muessen. Das ist
        eine Aussage ueber die Sicherheit dieses Hosts und gehoert dem Betreiber.

        Die ElevenLabs-Infrastruktur braucht sie nicht: Sie ruft zwei Werkzeuge.
        """
        for pfad in ("/health/live", "/health/ready"):
            von_aussen = await aussen_client.get(pfad)
            von_innen = await innen_client.get(pfad)

            assert von_aussen.status_code == 404, f"{pfad}: {von_aussen.text}"
            assert "agentRealm" not in von_aussen.text
            assert "oracleBranch" not in von_aussen.text
            assert von_innen.status_code == 200, f"{pfad} innen: {von_innen.text}"

    @pytest.mark.parametrize("pfad", ["/openapi.json", "/docs"])
    async def test_das_schemadokument_bleibt_drinnen(
        self, aussen_client: httpx.AsyncClient, innen_client: httpx.AsyncClient, pfad: str
    ) -> None:
        """Ein Schemadokument beschreibt **jede** Route, die es gibt.

        In dieser Testumgebung ist die Doku eingeschaltet (`environment=test`).
        Von aussen darf sie trotzdem nicht zu holen sein — sonst waere die
        Auskunft, die die Ablehnung verweigert, einen Pfad weiter zu haben.
        """
        assert (await aussen_client.get(pfad)).status_code == 404
        assert (await innen_client.get(pfad)).status_code == 200


class TestEineNeueClientRouteFaelltVonSelbstDarunter:
    """Die Menge waechst mit der App — **ohne** dass hier jemand etwas pflegt.

    Der Test haengt zur Laufzeit eine zusaetzliche Client-Route in die gebaute
    App. Das ist genau die Handlung, die morgen jemand im Quelltext vornimmt.
    Verlangt wird zweierlei: dass der negative Nachweis sie **anfaehrt** (die
    Menge waechst), und dass sie von aussen abgewiesen wird.

    Waere die Menge hier eine Liste, bliebe der Test gruen und pruefte die neue
    Route nicht — genau der Fehler, den Auftrag 29a §2.2 fuer den Agent-Realm
    ausgeschlossen hat.
    """

    NEUE_ROUTE = "/api/frisch-dazugekommen"

    @staticmethod
    async def _handler() -> dict[str, str]:
        return {"ok": "ja"}

    async def test_die_geprueft_menge_waechst_und_die_route_wird_abgewiesen(
        self, gebaute_app: Any
    ) -> None:
        vorher = innen_routen(gebaute_app)
        gebaute_app.add_api_route(self.NEUE_ROUTE, self._handler, methods=["GET"])
        nachher = innen_routen(gebaute_app)

        assert len(nachher) == len(vorher) + 1, (
            "Die neue Client-Route faellt nicht von selbst unter den negativen "
            "Nachweis. Dann kommt die Menge nicht aus der gebauten App."
        )
        assert (("GET", self.NEUE_ROUTE)) in nachher

        # Und sie ist von aussen wirklich zu. `aussen_app()` wird **nach** dem
        # Hinzufuegen gebaut, wie es der Betrieb taete.
        tor = aussen_app(gebaute_app)
        transport = httpx.ASGITransport(app=tor)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://aussen.test"
        ) as client:
            antwort = await client.get(self.NEUE_ROUTE, headers=agent_headers())

        assert antwort.status_code == 404, antwort.text
        assert self.NEUE_ROUTE not in aussen_erreichbare_pfade(gebaute_app)


# --- Die Ablehnung sagt nichts (§2.3) -------------------------------------------


def _vergleichbar(antwort: httpx.Response) -> tuple[int, str, frozenset[str]]:
    """Was an einer Ablehnung von aussen sichtbar ist — ohne die Request-ID.

    Die Kennung ist je Anfrage verschieden und **soll** es sein; alles andere
    muss gleich sein.
    """
    koerper = antwort.text.replace(antwort.headers.get("x-request-id", ""), "<id>")
    return antwort.status_code, koerper, frozenset(antwort.headers)


class TestKeinUnterschiedZwischenFalschUndNichtVorhanden:
    """„Falsches Secret" und „gibt es nicht" enden in derselben Antwort.

    **Gemessen am 2026-09-09, vor Auftrag 31:** Sie unterschieden sich. Die
    Ablehnung des Agent-Realms trug **kein** `cache-control`, die 404 aus dem
    Routing trug `cache-control: no-store`. Der Koerper war zeichengleich, die
    Kopfzeilen waren es nicht — und wer von aussen klopfte, konnte daran
    ablesen, welche Routen es gibt. Die Zeile steht seit Auftrag 31 in
    `error_response()`.
    """

    async def test_alle_vier_ablehnungen_sehen_gleich_aus(
        self, aussen_client: httpx.AsyncClient
    ) -> None:
        """Vier Wege in dieselbe 404 — und keiner davon ist unterscheidbar.

        1. eine Agent-Route ohne Secret;
        2. dieselbe mit **falschem** Secret;
        3. eine Client-Route, die es gibt, vom Tor verworfen;
        4. ein Pfad, den es nirgends gibt.
        """
        ohne = await aussen_client.get(loesungspfad())
        falsch = await aussen_client.get(
            loesungspfad(), headers={"x-oracle-agent-secret": "falsch-und-lang-genug-xxxxxxxx"}
        )
        verworfen = await aussen_client.get(
            konkret(EXERCISE_PATH), headers=agent_headers()
        )
        unbekannt = [
            await aussen_client.get(pfad, headers=agent_headers()) for pfad in UNBEKANNTE_PFADE
        ]

        gesehen = {_vergleichbar(antwort) for antwort in [ohne, falsch, verworfen, *unbekannt]}

        assert len(gesehen) == 1, (
            "Die Ablehnungen unterscheiden sich. Wer von aussen klopft, lernt "
            f"daraus, welche Routen es gibt: {sorted(gesehen)}"
        )

    async def test_auch_von_innen_sehen_die_beiden_404_gleich_aus(
        self, innen_client: httpx.AsyncClient
    ) -> None:
        """**Die Stelle, an der der Unterschied wirklich stand.**

        Von aussen laufen alle Ablehnungen durch dasselbe Tor und sind schon
        deshalb gleich. Der Unterschied lag **innen**, zwischen zwei Wegen, die
        beide 404 liefern:

        * die Ablehnung des Agent-Realms (`error_response`, in der Middleware);
        * die 404 aus dem Routing (`_envelope_response`, in `app/main.py`).

        Die erste trug bis Auftrag 31 **kein** `cache-control`, die zweite
        `cache-control: no-store`. Der Koerper war zeichengleich, die Kopfzeilen
        waren es nicht.

        Diese Zusicherung steht hier und nicht nur am aeusseren Weg, weil sie
        sonst gruen bliebe, wenn jemand die Zeile wieder entfernt: Das Tor
        gliche den Unterschied aus, ohne dass er verschwunden waere. Gemessen
        am 2026-09-09 mit genau dieser Gegenprobe.
        """
        ohne_secret = await innen_client.get(loesungspfad())
        gibt_es_nicht = await innen_client.get("/es-gibt-mich-nicht")

        assert ohne_secret.status_code == gibt_es_nicht.status_code == 404
        assert _vergleichbar(ohne_secret) == _vergleichbar(gibt_es_nicht), (
            "Die Ablehnung des Agent-Realms und die 404 aus dem Routing sehen "
            "verschieden aus. Wer klopft, lernt daraus, welche Routen es gibt."
        )

    async def test_die_ablehnung_traegt_keine_kopfzeile_zuviel(
        self, aussen_client: httpx.AsyncClient
    ) -> None:
        """Auch kein `allow`, kein `server`, kein `vary` — und schon gar kein CORS."""
        antwort = await aussen_client.post(konkret(UPLOAD_EXERCISE_PATH), content=b"x")

        zuviel = sorted(set(antwort.headers) - ERLAUBTE_ABLEHNUNGSKOPFZEILEN)
        assert not zuviel, f"Ablehnung traegt {zuviel}"
        assert not any(name in antwort.headers for name in CORS_HEADER)

    async def test_kein_pfad_und_kein_grund_im_koerper(
        self, aussen_client: httpx.AsyncClient
    ) -> None:
        """Der Umschlag nennt weder den Pfad noch, warum abgelehnt wurde.

        Ein Modulname, ein Pfadfragment oder ein „nicht im Agent-Realm" waere
        dieselbe Auskunft in freundlicherer Form.
        """
        antwort = await aussen_client.post(konkret(UPLOAD_EXERCISE_PATH), content=b"x")

        for verboten in ("exercises", "agent", "realm", "aussen", "app/", "Traceback"):
            assert verboten not in antwort.text, f"{verboten!r} steht in der Ablehnung"


# --- Die Startpruefung: die Realms duerfen sich im Pfad nicht ueberschneiden -----


class _StubApp:
    """Eine App-Attrappe fuer die Regel selbst — Routen und Zustand, mehr nicht.

    Die Regel wird an erfundenen Routen geprueft und nicht an den heutigen: Sonst
    bewiese der Test nur, dass zwei Routen, die sich nicht ueberschneiden, sich
    nicht ueberschneiden.
    """

    class _Route:
        def __init__(self, pfad: str, modul: str) -> None:
            self.path = pfad

            def endpunkt() -> None:  # pragma: no cover - wird nie gerufen
                return None

            endpunkt.__module__ = modul
            self.endpoint = endpunkt

    class _State:
        agent_realm_paths: frozenset[str] = frozenset()

    def __init__(self, routen: list[tuple[str, str]], agent_pfade: frozenset[str]) -> None:
        self.routes = [self._Route(pfad, modul) for pfad, modul in routen]
        self.state = self._State()
        self.state.agent_realm_paths = agent_pfade


AGENT = "app.oracle.router_agent"
CLIENT = "app.oracle.router_client"


class TestDieRealmsDuerfenSichNichtUeberschneiden:
    """`AussenTor` sieht nur den Pfad. Beruehren sich die Mengen, faellt die Zusage.

    Und zwar **still**: Keine Antwort saehe anders aus, kein Handler wuerde
    anders gebaut. Genau deshalb ist es ein Startabbruch.
    """

    def test_der_heutige_bestand_ueberschneidet_sich_nicht(self, gebaute_app: Any) -> None:
        """Die Positivprobe zur Regel — sonst bewiese sie nur, dass sie meckert."""
        pruefe_realmgrenze(gebaute_app)

    def test_eine_client_route_im_agent_muster_bricht_den_start_ab(self) -> None:
        """Hinrichtung: `/get-solution/{exerciseId}` im **Client**-Router.

        Sie traefe das Agent-Muster, kaeme durch das Tor — und Starlette
        routete sie an den Client-Handler, weil der Client-Router zuerst
        eingebunden wird. Eine Client-Route von aussen erreichbar, ohne dass
        eine Zeile danach aussieht.
        """
        app = _StubApp(
            [
                (ORACLE_SOLUTION_PATH, AGENT),
                (ORACLE_SAVE_SOLUTION_PATH, AGENT),
                ("/get-solution/{exerciseId}", CLIENT),
            ],
            frozenset({ORACLE_SOLUTION_PATH, ORACLE_SAVE_SOLUTION_PATH}),
        )

        with pytest.raises(RealmUeberschneidungError, match="hinein"):
            pruefe_realmgrenze(app)

    def test_eine_auffangroute_im_client_bricht_den_start_ab(self) -> None:
        """Rueckrichtung: `/{alles:path}` faengt jeden Agent-Pfad ab.

        Das Tor liesse ihn durch — und beantwortet wuerde er vom Client-Realm,
        mit CORS und ohne Secret. Diese Richtung faellt einer Pruefung, die nur
        „liegt der Client-Pfad im Agent-Muster" fragt, vollstaendig durch.
        """
        app = _StubApp(
            [
                (ORACLE_SOLUTION_PATH, AGENT),
                (ORACLE_SAVE_SOLUTION_PATH, AGENT),
                ("/{alles:path}", CLIENT),
            ],
            frozenset({ORACLE_SOLUTION_PATH, ORACLE_SAVE_SOLUTION_PATH}),
        )

        with pytest.raises(RealmUeberschneidungError, match="heraus"):
            pruefe_realmgrenze(app)

    def test_eine_exakte_dublette_eines_agentpfads_bricht_den_start_ab(self) -> None:
        """**Die Auflage aus 31a** (`ABNAHME-31a-2026-09-10.md` §3; Auftrag 37 §5).

        Derselbe Pfad in beiden Realms — die offensichtlichste Ueberschneidung.
        Bis Auftrag 37 war sie die einzige, die die Pruefung nicht sehen konnte:
        `innen_erreichbare_pfade()` bildete die Innenmenge als „jeder Pfad, der
        **nicht** aussen steht", und zog damit genau den Pfad ab, um den es
        ging. Die Menge folgt jetzt der **Zugehoerigkeit** der Route.

        Die Meldung wird woertlich geprueft und nicht nur auf das Wort „hinein":
        Das steht in jeder Meldung dieser Ausnahme, auch mit leerer Liste.
        """
        app = _StubApp(
            [
                (ORACLE_SOLUTION_PATH, AGENT),
                (ORACLE_SAVE_SOLUTION_PATH, AGENT),
                (ORACLE_SAVE_SOLUTION_PATH, CLIENT),
            ],
            frozenset({ORACLE_SOLUTION_PATH, ORACLE_SAVE_SOLUTION_PATH}),
        )

        assert ORACLE_SAVE_SOLUTION_PATH in innen_erreichbare_pfade(app)
        with pytest.raises(RealmUeberschneidungError, match=r"hinein: \['/save-solution'\]"):
            pruefe_realmgrenze(app)

    def test_ein_leerer_aeusserer_weg_bricht_den_start_ab(self) -> None:
        """Ein Tor, das nichts durchlaesst, ist sicher und nutzlos.

        Es faellt erst auf, wenn ein Werkzeug in ElevenLabs 404 meldet — und
        dann sucht jemand am Tunnel, nicht hier.
        """
        app = _StubApp([(UPLOAD_EXERCISE_PATH, CLIENT)], frozenset())

        with pytest.raises(LeererAussenwegError):
            pruefe_realmgrenze(app)

    def test_eine_ausnahme_vom_secret_oeffnet_nichts_nach_aussen(self) -> None:
        """Eine Route in `AGENT_REALM_AUSNAHMEN` bleibt auf `127.0.0.1`.

        Die erlaubte Menge ist die **Schnittmenge** aus „steht im Agent-Router"
        und „verlangt das Secret". Damit gilt die schaerfere Aussage: Alles, was
        von aussen erreichbar ist, verlangt das Secret. Wer eine Ausnahme
        eintraegt, oeffnet damit nichts nach aussen — er macht eine Route innen
        frei.
        """
        app = _StubApp(
            [(ORACLE_SOLUTION_PATH, AGENT), (ORACLE_SAVE_SOLUTION_PATH, AGENT)],
            frozenset({ORACLE_SOLUTION_PATH}),
        )

        assert aussen_erreichbare_pfade(app) == {ORACLE_SOLUTION_PATH}
        assert ORACLE_SAVE_SOLUTION_PATH in innen_erreichbare_pfade(app)


class TestDerStartSiehtDieExakteDublette:
    """**Auftrag 37 §5, am Start selbst** — nicht an einer Attrappe, nicht nachgerufen.

    Die Klassen darueber rufen `pruefe_realmgrenze()` an einer gebauten App oder
    an einer `_StubApp`. Die Zusage des Auftrags ist aber, dass der **Start**
    abbricht. Deshalb steht die Route hier dort, wo sie morgen jemand hinschreibt
    — im Client-Router selbst —, und gerufen wird `create_app()`.

    Der Router wird ueber `monkeypatch` erweitert und danach von selbst
    zurueckgesetzt: Er ist ein Modulobjekt, und eine Route, die dort
    stehenbliebe, braeche jeden spaeteren Test dieser Suite.
    """

    def test_eine_client_route_auf_post_save_solution_bricht_den_start_ab(
        self,
        settings: Any,
        clock: Any,
        id_factory: Any,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from fastapi import APIRouter

        from app.main import create_app
        from app.oracle import router_client

        async def leck() -> dict[str, str]:  # pragma: no cover - wird nie gerufen
            return {"leck": "client-handler"}

        leck.__module__ = CLIENT
        hilfsrouter = APIRouter()
        hilfsrouter.add_api_route(ORACLE_SAVE_SOLUTION_PATH, leck, methods=["POST"])
        monkeypatch.setattr(
            router_client.router, "routes", [*router_client.router.routes, *hilfsrouter.routes]
        )

        with pytest.raises(RealmUeberschneidungError, match=r"hinein: \['/save-solution'\]"):
            create_app(settings, clock=clock, id_factory=id_factory)

    def test_ohne_die_dublette_startet_derselbe_aufbau(
        self, settings: Any, clock: Any, id_factory: Any
    ) -> None:
        """Die Positivprobe — sonst bewiese der Test oben nur, dass der Start immer bricht."""
        from app.main import create_app

        create_app(settings, clock=clock, id_factory=id_factory)


# --- Die Startpruefung der zwei Ports — und warum sie kein Validator ist ---------


class TestDerAeussereWegBrichtBeiGleichemPortAb:
    """Zwei gleiche Ports heben den Unterschied auf, den sie tragen sollen.

    Und der Weg, auf dem der Abbruch gemeldet wird, ist selbst eine
    Sicherheitsfrage — siehe unten.
    """

    def test_gleiche_ports_brechen_den_start_ab(
        self, settings: Any, clock: Any, id_factory: Any
    ) -> None:
        from app.main import create_app

        gleich = settings.model_copy(update={"public_port": settings.port})

        with pytest.raises(AeussererWegError, match="beide"):
            create_app(gleich, clock=clock, id_factory=id_factory)

    def test_verschiedene_ports_gehen_durch(
        self, settings: Any, clock: Any, id_factory: Any
    ) -> None:
        """Die Positivprobe — sonst bewiese die Regel nur, dass sie meckert."""
        from app.main import create_app

        app = create_app(
            settings.model_copy(update={"public_port": settings.port + 1}),
            clock=clock,
            id_factory=id_factory,
        )

        assert app.state.settings.public_port == settings.port + 1

    def test_die_meldung_traegt_kein_secret(self, settings: Any) -> None:
        """**Der eigentliche Grund, warum diese Pruefung eine Methode ist.**

        Der erste Entwurf war ein `model_validator(mode="after")`, der
        `ValueError` warf. pydantic baut daraus eine `ValidationError`, und
        deren Text traegt `input_value=` mit dem **gesamten Eingabedict** —
        darin `TIH_AGENT_SECRET` im Klartext, weil `SecretStr` erst nach der
        Validierung existiert. Gemessen am 2026-09-09: Ein Start mit gleichem
        innerem und aeusserem Port druckte das Ende des Agent-Secrets auf die
        Konsole.

        Diese Zusicherung haelt fest, dass die Meldung wieder nur Zahlen nennt.
        Sie faellt, sobald jemand die Pruefung zurueck in einen Modellvalidator
        verschiebt.
        """
        gleich = settings.model_copy(update={"public_port": settings.port})
        gruende = gleich.check_aeusseren_weg()

        assert gruende, "die Regel meldet gar nichts"
        geheim = settings.agent_secret.get_secret_value()
        for grund in gruende:
            assert geheim not in grund
            # Auch kein Fragment: die letzten acht Zeichen genuegten einem
            # Angreifer nicht, aber sie waeren ein Secret an einem zweiten Ort.
            assert geheim[-8:] not in grund

    def test_auch_ein_startabbruch_druckt_kein_secret(
        self, settings: Any, clock: Any, id_factory: Any
    ) -> None:
        """Dieselbe Frage eine Ebene hoeher: der ganze Text der Ausnahme."""
        from app.main import create_app

        gleich = settings.model_copy(update={"public_port": settings.port})
        geheim = settings.agent_secret.get_secret_value()

        with pytest.raises(AeussererWegError) as fehler:
            create_app(gleich, clock=clock, id_factory=id_factory)

        assert geheim not in str(fehler.value)
        assert geheim[-8:] not in str(fehler.value)


# --- Zwei Abstiege, eine Wahrheit ------------------------------------------------


def test_host_und_test_finden_dieselben_routen(gebaute_app: Any) -> None:
    """`app/aussen.routeneintraege()` und `tests/routen.registrierte_routen()`.

    Zwei Abstiege ueber `routes`/`original_router` — einer im Host, weil er die
    Startpruefung tragen muss, einer im Testbaum, weil er zusaetzlich Methoden
    und Antwortmodelle sammelt. Liefen sie auseinander, gaebe es zwei Wahrheiten
    darueber, welche Routen dieser Host hat.
    """
    aus_dem_host = {pfad for pfad, _ in routeneintraege(gebaute_app)}
    aus_dem_test = {
        eintrag.pfad
        for eintrag in registrierte_routen(gebaute_app, mindestens=MINDESTENS_INNEN_ROUTEN)
    }

    assert aus_dem_host == aus_dem_test


# --- Der Lebenszyklus laeuft genau einmal ----------------------------------------


async def test_das_tor_reicht_den_lebenszyklus_nicht_durch(gebaute_app: Any) -> None:
    """Beide Listener bedienen dieselbe App; ihr Lebenszyklus laeuft **einmal**.

    Liefe er zweimal, wuerde die Datenbank zweimal geschlossen und der Shutdown
    der Fachmodule zweimal ausgeloest. Der innere Listener faehrt die App hoch
    und herunter, das Tor beantwortet die vier Nachrichten selbst.

    Geprueft an der Wirkung und nicht am Wort: Nach einem vollstaendigen
    Lebenszyklus **durch das Tor** ist die Datenbank der App noch offen.
    """
    tor = AussenTor(gebaute_app, erlaubte_pfade=aussen_erreichbare_pfade(gebaute_app))

    async with run_lifespan(tor) as ereignisse:
        pass

    assert ereignisse == ["lifespan.startup.complete", "lifespan.shutdown.complete"]
    # Die App lebt weiter: Wer den Lebenszyklus durchgereicht haette, haette hier
    # eine geschlossene Verbindung.
    assert gebaute_app.state.datenbank.eine_zeile("SELECT 1") is not None


# --- Tor und Startpruefung sagen dasselbe (Auftrag 31a §3) -----------------------
#
# Der Host-Review 31 nennt die Ueberschneidungspruefung den **duennsten Punkt**
# seiner Liste: Sie wird von den `_StubApp`-Tests oben getragen, also von
# erfundenen Routen. Der Befund B-2 stand genau in der Luecke dazwischen — an
# der gebauten App, wo niemand hinsah.


#: Die Formen, in denen ein Probepfad aus einer Routenschablone entsteht.
#:
#: Jede ist eine Zeichenkettenveraenderung, die frueher **das Tor** und
#: **Starlettes Routing** verschieden gelesen haben koennten. Der abschliessende
#: Schraegstrich ist die, an der es wirklich auseinanderlief (B-2); die anderen
#: stehen daneben, weil der Befund ausdruecklich nicht der Schraegstrich war,
#: sondern die zweite Vorstellung davon, was ein Pfad ist.
PROBEFORMEN: dict[str, Any] = {
    "unveraendert": lambda pfad: pfad,
    "abschliessender Schraegstrich": lambda pfad: pfad + "/",
    "zwei abschliessende Schraegstriche": lambda pfad: pfad + "//",
    "Grossschreibung": lambda pfad: pfad.upper(),
    "doppelter Schraegstrich vorn": lambda pfad: "/" + pfad,
    "Punktsegment": lambda pfad: pfad + "/.",
}

#: Methoden, mit denen jeder Probepfad angefahren wird.
#:
#: Beide und nicht nur die passende: Ein Client-Handler, der auf `GET` antwortet,
#: waere von aussen genauso ein Leck wie einer, der auf `POST` antwortet — und
#: eine Route, deren Pfad passt und deren Methode nicht, antwortet mit `405` und
#: verraet damit ebenfalls, dass es sie gibt.
PROBEMETHODEN = ("GET", "POST")

#: Die Ueberschneidungen, die den Start abbrechen muessen — an der **gebauten App**.
#:
#: Die ersten zwei sind die Faelle, die der Review reproduziert hat (B(iv), B(v)),
#: der dritte ist der selbstgewaehlte aus derselben Klasse: dieselbe Auffangroute
#: wie in `test_eine_auffangroute_im_client_bricht_den_start_ab`, nur mit dem
#: Schraegstrich, den das Tor wegnimmt. Er trifft die **Rueckrichtung** und faellt
#: damit einer Berichtigung durch, die nur die Hinrichtung normalisiert.
#:
#: **Der vierte ist die Auflage aus 31a** (`ABNAHME-31a-2026-09-10.md` §3, F5;
#: Auftrag 37 §5): die **exakte Dublette** eines Agentpfads im Client-Realm. Sie
#: war die offensichtlichste Ueberschneidung und die einzige, die die
#: Startpruefung nicht sehen **konnte** — `innen_erreichbare_pfade()` zog genau
#: die Pfade ab, die auch aussen standen. Von aussen antwortete dann mit gueltigem
#: Secret der Client-Handler mit 200.
#:
#: **The fifth is REVIEW-37 C-1** (order 37a §4): crossed parameters. Neither
#: template lies in the other's language — `{bereich}` stands where the agent
#: route has `get-solution`, `sub_` where it has `{subexerciseId}` — and the real
#: path `/get-solution/sub_beispiel` lies in both. Reproduced by the review and by
#: the architect: `create_app()` did not stop, and from outside the client handler
#: answered with 200.
#:
#: **The sixth was found while building order 37a**: a trailing newline.
#: Starlette routes with `regex.match` and `$`, which also matches right before a
#: final `\n`; the gate uses `fullmatch`. A client route `/get-solution/` takes
#: `/get-solution/\n`, and the gate lets it through with `subexerciseId = "\n"`
#: (from outside: `GET /get-solution/%0A`). Neither template, read as a string,
#: lies in the other's language.
#:
#: Both are what the old check could not see by construction. Since 37a the
#: check intersects the languages (`app/core/path_overlap.py`).
#:
#: The second, third and fourth case were found on `POST /reconsult`. That route
#: went with module C, and an overlap with a route that is gone proves nothing:
#: they stand on `POST /save-solution` now, the agent route of the same form.
UEBERSCHNEIDUNGSFAELLE: dict[str, tuple[str, str, str]] = {
    "B(iv) Client-Route mit Schraegstrich": (
        "/get-solution/{exerciseId}/",
        "GET",
        "/get-solution/sub_1/",
    ),
    "B(v) POST /save-solution/": ("/save-solution/", "POST", "/save-solution/"),
    "selbstgewaehlt: Auffangroute mit Schraegstrich": (
        "/{alles:path}/",
        "GET",
        "/save-solution/",
    ),
    "31a F5: exakte Dublette POST /save-solution": ("/save-solution", "POST", "/save-solution"),
    "REVIEW-37 C-1: crossed parameters": (
        "/{bereich}/sub_{nummer}",
        "GET",
        "/get-solution/sub_beispiel",
    ),
    "37a: trailing newline, Starlette's $": ("/get-solution/", "GET", "/get-solution/\n"),
}


def probepfade(schablone: str) -> list[str]:
    """Konkrete Pfade zu einer Routenschablone, in allen Formen aus `PROBEFORMEN`."""
    grund = konkret(schablone)
    return [form(grund) for form in PROBEFORMEN.values()]


def _scope(methode: str, pfad: str) -> dict[str, Any]:
    """Ein ASGI-Scope, wie ihn uvicorn baut — mit dem Secret im Kopf.

    Mit Secret, weil der gefaehrliche Fall nicht der Fremde ohne alles ist,
    sondern der, der es aus einer Konfiguration hat und damit die billige Route
    anfaehrt.
    """
    kopf = [
        (name.lower().encode("latin-1"), wert.encode("latin-1"))
        for name, wert in agent_headers().items()
    ]
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "scheme": "http",
        "method": methode,
        "path": pfad,
        "raw_path": pfad.encode("utf-8"),
        "root_path": "",
        "query_string": b"",
        "headers": kopf,
        "client": ("127.0.0.1", 51234),
        "server": ("127.0.0.1", 8081),
    }


class _Durchlass:
    """Haelt fest, dass das Tor eine Anfrage **weitergereicht** hat.

    Sie sitzt zwischen `AussenTor` und der gebauten App — dort, wo im Betrieb
    nichts sitzt. Ohne sie waere „durchgelassen" nur aus der Antwort zu raten,
    und eine 404 aus dem Routing saehe aus wie eine Ablehnung des Tors: genau die
    Ununterscheidbarkeit, die Auftrag 31 nach aussen ausdruecklich herstellt.
    """

    def __init__(self, app: Any) -> None:
        self.app = app
        self.gerufen = False

    async def __call__(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        self.gerufen = True
        await self.app(scope, receive, send)


@dataclass(frozen=True)
class Probe:
    """Was eine Anfrage ueber den aeusseren Weg ueber sich selbst verraet."""

    #: Hat das Tor sie weitergereicht?
    durchgelassen: bool
    #: Die Schablone der Route, die sie beantwortet hat — `None`, wenn keine.
    schablone: str | None
    #: Das Modul, in dem ihre Endpunktfunktion steht.
    modul: str | None
    status: int


async def fahre_an(app: Any, aussen: frozenset[str], methode: str, pfad: str) -> Probe:
    """Faehrt einen Pfad ueber das **echte** Tor an und liest beide Entscheidungen.

    **Die antwortende Route wird nicht ausgerechnet, sondern abgelesen.** Sie
    steht nach dem Routing in `scope["route"]` — dorthin schreibt FastAPI sie
    selbst. Ein nachgebauter Musterabgleich waere die zweite Uebersetzung, die
    Auftrag 29a aus `Pfadmuster` gerade entfernt hat; er koennte von Starlettes
    eigener abweichen, und dann pruefte diese Datei ihre eigene Meinung.
    """
    durchlass = _Durchlass(app)
    tor = AussenTor(durchlass, erlaubte_pfade=aussen)
    scope = _scope(methode, pfad)
    antworten: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(nachricht: dict[str, Any]) -> None:
        antworten.append(nachricht)

    await tor(scope, receive, send)

    route = scope.get("route")
    endpunkt = getattr(route, "endpoint", None) or scope.get("endpoint")
    status = next(
        (n["status"] for n in antworten if n["type"] == "http.response.start"), 0
    )
    return Probe(
        durchgelassen=durchlass.gerufen,
        schablone=None if route is None else str(getattr(route, "path", "")),
        modul=None if endpunkt is None else str(getattr(endpunkt, "__module__", "")),
        status=status,
    )


class TestTorUndStartpruefungSagenDasselbe:
    """**Die Eigenschaft, die Auftrag 31a sichert** — ueber die gebaute App.

    > Ueber jede Route der gebauten App sagen das Tor und die Startpruefung
    > dasselbe. Was das Tor durchlaesst, hat die Startpruefung gesehen; was sie
    > nicht gesehen hat, laesst das Tor nicht durch.

    Bis Auftrag 31a war das nicht so. Das Tor normalisierte einen
    abschliessenden Schraegstrich, `pruefe_realmgrenze()` nicht — und eine
    Client-Route `GET /get-solution/{exerciseId}/` antwortete von aussen mit
    **200**, waehrend der Start schwieg (Host-Review 31, B-2, reproduziert).

    **Warum diese Klasse neben den `_StubApp`-Tests steht.** Der Review nennt die
    Ueberschneidungspruefung den *duennsten Punkt* seiner Liste: Sie wird von
    erfundenen Routen getragen. Der Befund stand in der Luecke dazwischen — an
    der gebauten App, wo niemand hinsah.
    """

    def test_es_gibt_ueberhaupt_probepfade(self, gebaute_app: Any) -> None:
        """Die Untergrenze. Ohne sie liefe die Eigenschaft ueber die leere Menge.

        Genau dieser Fehler ist in diesem Projekt achtmal aufgetreten — und die
        Eigenschaft unten ist eine **Allaussage**: Sie ist ueber nichts wahr.
        """
        assert len(PROBEFORMEN) == 6
        assert len(PROBEMETHODEN) == 2
        assert len(UEBERSCHNEIDUNGSFAELLE) == 6

        pfade = [
            pfad
            for eintrag in registrierte_routen(gebaute_app, mindestens=MINDESTENS_INNEN_ROUTEN)
            for pfad in probepfade(eintrag.pfad)
            for _ in PROBEMETHODEN
        ]
        assert len(pfade) >= MINDESTENS_PROBEPFADE, len(pfade)

    def test_das_tor_dieser_pruefung_ist_das_des_betriebs(self, gebaute_app: Any) -> None:
        """Sonst pruefte alles unten eine Huelle, die niemand benutzt."""
        aus_dem_betrieb = aussen_app(gebaute_app)
        eigenes = AussenTor(
            gebaute_app, erlaubte_pfade=aussen_erreichbare_pfade(gebaute_app)
        )

        assert eigenes.pfade == aus_dem_betrieb.pfade
        assert len(eigenes.pfade) >= MINDESTENS_AGENT_ROUTEN

    async def test_die_sonde_liest_wirklich_eine_route(self, gebaute_app: Any) -> None:
        """Gegenprobe zur Sonde selbst — sonst bewiese sie nur, dass sie nichts sieht.

        Zwei Faelle, an denen bekannt ist, was herauskommen muss: die Agent-Route
        (durchgelassen, beantwortet) und eine Client-Route (abgewiesen, von
        niemandem beantwortet).
        """
        aussen = aussen_erreichbare_pfade(gebaute_app)

        agent = await fahre_an(gebaute_app, aussen, "GET", loesungspfad())
        client = await fahre_an(gebaute_app, aussen, "POST", konkret(UPLOAD_EXERCISE_PATH))

        assert agent.durchgelassen and agent.schablone == ORACLE_SOLUTION_PATH
        assert agent.modul == AGENT_MODUL and agent.status == 200
        assert not client.durchgelassen
        assert client.schablone is None and client.status == 404

    async def test_was_das_tor_durchlaesst_beantwortet_nur_der_agent_realm(
        self, gebaute_app: Any
    ) -> None:
        """**Die Hinrichtung der Eigenschaft**, ueber jede Route der gebauten App.

        Fuer jeden Probepfad einmal angefahren, und zwei Auskuenfte aus einer
        Anfrage: ob das Tor sie weitergereicht hat und welche Route sie
        beantwortet hat. Laesst das Tor durch, muss die antwortende Route eine
        sein, die die Startpruefung als von aussen erreichbar gefuehrt hat — oder
        es antwortet gar keine.
        """
        aussen = aussen_erreichbare_pfade(gebaute_app)
        geprueft = 0

        for eintrag in registrierte_routen(gebaute_app, mindestens=MINDESTENS_INNEN_ROUTEN):
            for pfad in probepfade(eintrag.pfad):
                for methode in PROBEMETHODEN:
                    geprueft += 1
                    probe = await fahre_an(gebaute_app, aussen, methode, pfad)
                    if not probe.durchgelassen:
                        continue
                    # Pfad **und** Modul: Seit Auftrag 37 §5 fuehrt die
                    # Startpruefung Routen nach ihrer Zugehoerigkeit. Ein
                    # Client-Handler auf einem Agentpfad bestuende die reine
                    # Pfadfrage — genau das war der Befund F5 aus 31a.
                    assert probe.schablone is None or (
                        probe.schablone in aussen and probe.modul == AGENT_MODUL
                    ), (
                        f"Das Tor laesst {methode} {pfad} durch, beantwortet hat "
                        f"sie {probe.schablone} aus {probe.modul} (HTTP "
                        f"{probe.status}). Die Startpruefung fuehrt diese Route "
                        f"nicht als von aussen erreichbar — Tor und Startpruefung "
                        f"sagen ueber denselben Pfad Verschiedenes."
                    )

        assert geprueft >= MINDESTENS_PROBEPFADE, geprueft

    async def test_was_der_agent_realm_beantwortet_laesst_das_tor_auch_durch(
        self, gebaute_app: Any
    ) -> None:
        """**Die Rueckrichtung** — sonst waere ein Tor, das alles abweist, gruen.

        Ein Pfad, den die App auf eine Route des aeusseren Wegs routet, muss
        durch das Tor kommen. Sonst waere die Route zwar gefuehrt und von aussen
        trotzdem tot — und der Betreiber suchte am Tunnel.

        Geprueft wird ueber den **inneren** Weg: Was das Tor abweist, erreicht das
        Routing nie, und die Frage waere nicht zu stellen.
        """
        aussen = aussen_erreichbare_pfade(gebaute_app)
        offen = AussenTor(gebaute_app, erlaubte_pfade=frozenset(aussen | INNEN_PROBE))
        erreicht = 0

        for eintrag in registrierte_routen(gebaute_app, mindestens=MINDESTENS_INNEN_ROUTEN):
            for pfad in probepfade(eintrag.pfad):
                for methode in PROBEMETHODEN:
                    innen = await _routet_auf(offen, gebaute_app, methode, pfad)
                    if innen is None or innen not in aussen:
                        continue
                    erreicht += 1
                    probe = await fahre_an(gebaute_app, aussen, methode, pfad)
                    assert probe.durchgelassen, (
                        f"{methode} {pfad} wird auf {innen} geroutet — eine Route "
                        f"des aeusseren Wegs —, aber das Tor weist sie ab. Dann "
                        f"ist die Route von aussen tot."
                    )

        assert erreicht >= MINDESTENS_AGENT_ROUTEN, erreicht

    @pytest.mark.parametrize("fall", sorted(UEBERSCHNEIDUNGSFAELLE))
    def test_die_ueberschneidung_bricht_den_start_ab(
        self, gebaute_app: Any, fall: str
    ) -> None:
        """Drei Client-Routen, drei Startabbrueche — an der **gebauten App**.

        Die Route wird zur Laufzeit eingehaengt; das ist genau die Handlung, die
        morgen jemand im Quelltext vornimmt. Die Zugehoerigkeit zum Client-Realm
        entsteht wie im Betrieb ueber das **Modul** der Endpunktfunktion.

        Der dritte Fall ist der selbstgewaehlte. Er trifft die
        **Rueckrichtung** — und faellt damit jeder Berichtigung durch, die nur
        die Hinrichtung normalisiert.
        """
        schablone, _, _ = UEBERSCHNEIDUNGSFAELLE[fall]
        pruefe_realmgrenze(gebaute_app)  # Positivprobe: vorher haelt sie
        _haenge_client_route_ein(gebaute_app, schablone)

        with pytest.raises(RealmUeberschneidungError):
            pruefe_realmgrenze(gebaute_app)

    @pytest.mark.parametrize("fall", sorted(UEBERSCHNEIDUNGSFAELLE))
    async def test_ohne_den_abbruch_antwortete_wirklich_ein_client_handler(
        self, gebaute_app: Any, fall: str
    ) -> None:
        """**Der Abbruch ist keine Zierde.** Was er verhindert, hier nachgefahren.

        Die Startpruefung wird bewusst uebergangen und das Tor von Hand gebaut —
        also genau das, was der Host bis Auftrag 31a **stillschweigend** tat.
        Dann laesst das Tor den Pfad durch, und die App routet ihn an den
        Client-Handler: das Leck aus Host-Review 31 B(iv)/(v), Zeile fuer Zeile.
        """
        schablone, methode, pfad = UEBERSCHNEIDUNGSFAELLE[fall]
        _haenge_client_route_ein(gebaute_app, schablone)
        aussen = aussen_erreichbare_pfade(gebaute_app)

        probe = await fahre_an(gebaute_app, aussen, methode, pfad)

        assert probe.durchgelassen, (
            f"{methode} {pfad} kommt nicht einmal durch das Tor — dann belegt "
            f"dieser Fall nichts."
        )
        assert probe.schablone == schablone and probe.modul == CLIENT, (
            f"{methode} {pfad} wurde von {probe.schablone} aus {probe.modul} "
            f"beantwortet; erwartet war der eingehaengte Client-Handler."
        )
        # **Die Route, nicht ihr Pfad** (Auftrag 37 §5). Bis hierher stand
        # `probe.schablone not in aussen` — eine Pfadfrage. Bei der exakten
        # Dublette ist der Pfad des Client-Handlers derselbe wie der des
        # Agent-Handlers, und die Zeile war dort nicht falsch, sondern
        # unbeantwortbar: dieselbe Grundmenge, die in `innen_erreichbare_pfade()`
        # den Fall verlor. Gefragt wird deshalb, ob die **antwortende Route** zu
        # denen gehoert, die die Startpruefung nach aussen fuehrt.
        assert (probe.schablone, probe.modul) not in {(p, AGENT_MODUL) for p in aussen}


async def _routet_auf(tor: AussenTor, app: Any, methode: str, pfad: str) -> str | None:
    """Auf welche Schablone die **App** diesen Pfad routet — ohne das Tor zu fragen.

    Das Tor wird dafuer mit einer erweiterten Menge gebaut, damit es nichts
    abweist: Was es abweist, erreicht das Routing nie, und dann waere „welche
    Route antwortet" gar nicht zu beantworten.
    """
    scope = _scope(methode, pfad)

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(nachricht: dict[str, Any]) -> None:
        return None

    await tor(scope, receive, send)
    route = scope.get("route")
    return None if route is None else str(getattr(route, "path", ""))


def _haenge_client_route_ein(app: Any, schablone: str) -> None:
    """Haengt eine Route ein, die zum **Client**-Realm gehoert.

    Die Zugehoerigkeit ist die Datei (`app/aussen.AGENT_MODUL`); im Test ist sie
    das `__module__` der Endpunktfunktion — dieselbe Regel, dieselbe Wirkung.

    **Vorn und nicht hinten** (Auftrag 37 §5). `app/main.py` bindet den
    Client-Router **vor** dem Agent-Router ein; eine Route, die jemand in
    `router_client.py` schreibt, steht deshalb vor jeder Agent-Route. Bei den
    ersten drei Faellen ist die Stelle gleichgueltig — ihr Probepfad trifft keine
    Agent-Route. Bei der exakten Dublette nicht: Hinten angehaengt beantwortete
    der **Agent**-Handler `POST /save-solution` (gefunden an `POST /reconsult`,
    der mit Modul C entfernt ist), und der Fall belegte das Leck aus
    31a F5 gar nicht, sondern das Gegenteil.
    """

    async def handler() -> dict[str, str]:
        return {"leck": "client-handler"}

    handler.__module__ = CLIENT
    app.add_api_route(schablone, handler, methods=["GET", "POST"])
    app.router.routes.insert(0, app.router.routes.pop())


# --- Es bleibt bei EINER Normalisierung (Auftrag 31a §3, Bedingung) --------------

#: Wo `normalform()` im Hostcode gerufen werden darf — **mit Grund**.
#:
#: Bauform und Begruendung wie bei `AGENT_REALM_AUSNAHMEN`: Ein Eintrag ohne
#: Grund ist keine Entscheidung, sondern eine Zeile, und eine Liste, die waechst,
#: ist die naechste Verkleidung des Befunds B-2.
#:
#: Die Bedingung des Auftrags lautet: *Es darf keine zweite Stelle geben, an der
#: jemand „auch noch normalisieren" muss, damit die Zusage gilt.* Jede
#: **Entscheidung** faellt deshalb in `Pfadmuster` — die drei Eintraege dort sind
#: die eine Stelle. Die zwei Logzeilen entscheiden nichts; sie nennen den Pfad
#: so, wie das Tor ihn verstanden hat.
NORMALISIERUNGSSTELLEN: dict[str, str] = {
    "app/core/middleware.py::Pfadmuster.__init__": (
        "Die Schablonen, beim Uebersetzen. Eine Seite der einen Normalform."
    ),
    "app/core/middleware.py::Pfadmuster.treffer": (
        "Der gefragte Pfad, beim Vergleichen. Die andere Seite derselben Normalform."
    ),
    "app/core/middleware.py::Pfadmuster.parameter": (
        "Derselbe Vergleich fuer den Zaehlschluessel der Ratengrenze."
    ),
    "app/core/middleware.py::AgentRealmMiddleware._weise_ab": (
        "Ausgabe, keine Entscheidung: das Ablehnungslog des Agent-Realms."
    ),
    "app/core/middleware.py::AgentRealmMiddleware._weise_rate_ab": (
        "Ausgabe, keine Entscheidung: das Ablehnungslog der Ratengrenze."
    ),
    "app/aussen.py::AussenTor._weise_ab": (
        "Ausgabe, keine Entscheidung: das Ablehnungslog des Tors."
    ),
}


def normalisierungsstellen() -> dict[str, int]:
    """`datei::Klasse.funktion` → Zahl der `normalform()`-Aufrufe darin.

    Ueber den AST und nicht ueber den Text: Ein Vorkommen im Fliesstext eines
    Docstrings — und davon gibt es in `app/core/middleware.py` einige — ist kein
    Aufruf.
    """
    gefunden: dict[str, int] = {}
    for datei in python_dateien("app"):
        baum = ast.parse(datei.read_text(encoding="utf-8"), filename=str(datei))
        # Erst Funktion → Klasse, dann die Aufrufe: `ast.walk` steigt in Klassen
        # hinab, und ein zweiter Durchlauf ueber das Modul saehe dieselbe Methode
        # noch einmal ohne ihre Klasse.
        zugehoerig: dict[int, str] = {
            id(knoten): klasse.name
            for klasse in ast.walk(baum)
            if isinstance(klasse, ast.ClassDef)
            for knoten in ast.walk(klasse)
            if isinstance(knoten, ast.FunctionDef | ast.AsyncFunctionDef)
        }
        for funktion in ast.walk(baum):
            if not isinstance(funktion, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            aufrufe = sum(
                1
                for knoten in ast.walk(funktion)
                if isinstance(knoten, ast.Call)
                and isinstance(knoten.func, ast.Name)
                and knoten.func.id == "normalform"
            )
            if not aufrufe:
                continue
            klasse = zugehoerig.get(id(funktion))
            name = funktion.name if klasse is None else f"{klasse}.{funktion.name}"
            gefunden[f"{datei.relative_to(BAUM)}::{name}"] = aufrufe
    return gefunden


class TestEsBleibtBeiEinerNormalisierung:
    """**Die Bedingung aus Auftrag 31a §3**, als Bauform statt als Absprache.

    Der Befund B-2 war nicht der Schraegstrich, sondern dass das Tor und die
    Startpruefung zwei Vorstellungen davon hatten, was ein Pfad ist. Eine
    zweite Stelle, die von Hand normalisiert, waere derselbe Riss neu — an
    einer Stelle, die niemand ansieht.
    """

    def test_die_erkennung_findet_ueberhaupt_stellen(self) -> None:
        """Ohne diese Zeile waere die Gleichheit unten `{} == {}`."""
        gefunden = normalisierungsstellen()

        assert len(gefunden) >= 3, gefunden
        assert "app/core/middleware.py::Pfadmuster.treffer" in gefunden

    def test_es_gibt_keine_stelle_ausserhalb_der_liste(self) -> None:
        unerlaubt = sorted(set(normalisierungsstellen()) - set(NORMALISIERUNGSSTELLEN))

        assert not unerlaubt, (
            f"Diese Stellen normalisieren einen Pfad von Hand: {unerlaubt}. Seit "
            f"Auftrag 31a faellt jede Realm-Entscheidung in `Pfadmuster`, und das "
            f"normalisiert beide Seiten selbst. Eine zweite Stelle ist der Riss "
            f"aus Befund B-2 in neuer Verkleidung — wer eine braucht, traegt sie "
            f"mit Grund in `NORMALISIERUNGSSTELLEN` ein."
        )

    def test_keine_eingetragene_stelle_ist_verschwunden(self) -> None:
        """Die Gegenrichtung: ein Eintrag, der auf nichts zeigt, ist eine tote Zeile."""
        geister = sorted(set(NORMALISIERUNGSSTELLEN) - set(normalisierungsstellen()))

        assert not geister, f"{geister} normalisieren nichts mehr."

    def test_jede_stelle_traegt_einen_grund(self) -> None:
        ohne = sorted(ort for ort, grund in NORMALISIERUNGSSTELLEN.items() if not grund.strip())

        assert not ohne, ohne

    def test_die_liste_bleibt_kurz(self) -> None:
        """Als **Gleichheit** und nicht als Obergrenze: Die Liste ist abgeschlossen.

        Wer sie erweitert, aendert hier eine Ziffer, und die Aenderung steht im
        Diff — dieselbe Bauform wie `GESPERRT` in
        `tests/contract/test_schnitt_27.py`. Und `tests/grundmengen.py` verlangt
        die Zahl ohnehin: `NORMALISIERUNGSSTELLEN` wird iteriert, und eine
        geleerte Liste machte jede Gleichheit darueber zu `set() == set()`.

        Sechs Stellen, davon **drei entscheidende** — und die liegen alle in
        `Pfadmuster`. Der Rest sind Ablehnungs-Logzeilen.
        """
        assert len(NORMALISIERUNGSSTELLEN) == 6
        entscheidend = [ort for ort in NORMALISIERUNGSSTELLEN if "::Pfadmuster." in ort]
        assert len(entscheidend) == 3, entscheidend

    def test_die_entscheidenden_stellen_liegen_alle_in_pfadmuster(self) -> None:
        """**Der eigentliche Satz.** Alles ausserhalb von `Pfadmuster` ist Ausgabe.

        Geprueft an der Form der Eintraege und nicht an ihrer Zahl: Wer eine
        Entscheidungsstelle ausserhalb von `Pfadmuster` eintruege, muesste dafuer
        diese Zusicherung anfassen.
        """
        ausserhalb = sorted(
            ort for ort in NORMALISIERUNGSSTELLEN if "::Pfadmuster." not in ort
        )

        for ort in ausserhalb:
            assert "_weise" in ort and "Ausgabe" in NORMALISIERUNGSSTELLEN[ort], (
                f"{ort} normalisiert ausserhalb von `Pfadmuster` und ist keine "
                f"Ablehnungs-Logzeile. Dann faellt dort eine Entscheidung, und "
                f"es gibt wieder zwei Vorstellungen davon, was ein Pfad ist."
            )


# --- Order 37a, C-1: the start check intersects languages -----------------------

#: Client routes that overlap the gate through a **convertor** — one per kind.
#:
#: Each is a real overlap: `test_the_reported_witness_really_leaks` drives the
#: witness through the real gate and sees the client handler answer. They are
#: not in `UEBERSCHNEIDUNGSFAELLE`, which remembers reproduced findings; they
#: test the intersection itself, where the old sample check had to be lucky.
CONVERTOR_OVERLAPS = (
    "/get-solution/{nummer:int}",
    "/get-solution/{wert:float}",
    "/{bereich}/{kennung:uuid}",
    "/get-solution{rest:path}",
)

#: Client routes that come close to an agent route and share **no** path with it.
#:
#: The positive probe for the intersection: a check that stopped the start on
#: all of these would be loud, not exact. Every one is one segment, one
#: character or one literal away from `/get-solution/{subexerciseId}`,
#: `/save-solution` or `/symbol-classes` — including under both end rules
#: (`/save-solution/{x}` takes `/save-solution/\n`, the gate does not).
#:
#: Two entries were near misses of `/reconsult` until module C and its route
#: were removed. A near miss of a route that is gone tests nothing, so they
#: became near misses of the two routes that joined with the oracle agent.
#:
#: **Changed by order 43, and on purpose.** The seventh entry was `/{a}/{b}/{c}`:
#: three free segments, one more than any agent template has. With three realms
#: that is no near miss any more but a real overlap — it takes
#: `/admin/api/overview` — and the start check said so the moment the admin
#: router was included. It now stands where it belongs, among the overlaps in
#: `tests/integration/test_admin_realm.py`. Its place here is taken by the same
#: form with six segments: all parameters, and a segment count that no template
#: of either keyed realm has.
NEAR_MISSES = (
    "/get-solution",
    "/get-solution/{a}/{b}",
    "/get-solution-{x}",
    "/api/get-solution/{x}",
    "/save-solution/{x}",
    "/symbol-classe",
    "/{a}/{b}/{c}/{d}/{e}/{f}",
    "/sub_{nummer}",
)

#: Templates on which the automaton is held against Starlette's own regexes.
#:
#: Every convertor, parameters inside a segment, a trailing slash, the root.
SAMPLE_TEMPLATES = (
    "/get-solution/{subexerciseId}",
    "/reconsult",
    "/{bereich}/sub_{nummer}",
    "/get-solution/",
    "/n/{i:int}",
    "/f/{v:float}",
    "/u/{k:uuid}",
    "/p/{rest:path}",
    "/pre-{a}-post/{b}",
    "/",
)

#: Pieces the generated sample paths are made of — every character class the
#: templates above tell apart, the two end-rule characters and their literals.
SAMPLE_PIECES = (
    "/", "\n", "get-solution", "reconsult", "sub_", "n", "f", "u", "p", "pre-",
    "-post", "0", "7", "1.5", ".", "-", "a", "F", "g", "0f3a2b1c", "0000", "x",
)

#: Hand-written paths that the random ones would rarely hit.
SAMPLE_PATHS = (
    "/u/0f3a2b1c-0000-0000-0000-000000000000",
    "/u/0f3a2b1c000000000000000000000000",
    "/u/0f3a2b1c-0000-0000-0000-00000000000",
    "/f/1.5", "/f/7", "/f/1.", "/f/.5", "/n/70", "/n/7a",
    "/p/", "/p", "/p/a/b", "/p/a\n", "/pre-x-post/y", "/pre--post/y",
    "/get-solution/\n", "/get-solution/x/", "/get-solution/x\n", "/get-solution//",
    "/reconsult/", "/reconsult\n", "/reconsult/\n", "/sub_/sub_x", "/get-solution/sub_x",
    "/", "//", "/\n", "",
)

#: How many random sample paths are generated, from a fixed seed.
SAMPLE_RANDOM_PATHS = 3000


def test_the_ground_sets_of_c1_are_not_empty() -> None:
    assert len(CONVERTOR_OVERLAPS) == 4
    assert len(NEAR_MISSES) == 8
    assert len(SAMPLE_TEMPLATES) == 10
    assert len(SAMPLE_PIECES) >= 20
    assert len(SAMPLE_PATHS) >= 25
    assert SAMPLE_RANDOM_PATHS >= 1000


def sample_paths() -> list[str]:
    """The hand-written paths, every overlap probe path, and seeded random ones."""
    import random

    generator = random.Random(37)  # noqa: S311 - reproducible sample paths, not a secret
    paths = [*SAMPLE_PATHS, *(pfad for _, _, pfad in UEBERSCHNEIDUNGSFAELLE.values())]
    for _ in range(SAMPLE_RANDOM_PATHS):
        pieces = generator.choices(SAMPLE_PIECES, k=generator.randint(1, 7))
        paths.append("/" + "".join(pieces) if generator.random() < 0.8 else "".join(pieces))
    return paths


class TestTheStartCheckIntersectsLanguages:
    """**Order 37a, C-1** — the check is as strong as its docstring, and here is how that is shown.

    `pruefe_realmgrenze()` promises that the gate and the router say the same
    about every route. The mechanism is an exact intersection
    (`app/core/path_overlap.py`). What can go wrong with it, and what holds it:

    * it could report an overlap that is not one — impossible by construction,
      every witness is confirmed by the gate and the route regex, and
      `test_the_reported_witness_really_leaks` drives it through the real gate;
    * it could miss one because its automaton drifts from Starlette — the
      sample comparison below holds all three readings against Starlette's own
      regex and `Pfadmuster` on thousands of paths;
    * it could meet a convertor it does not know — then it stops the start.
    """

    def test_every_starlette_convertor_has_a_shape_and_no_shape_is_a_ghost(self) -> None:
        from starlette.convertors import CONVERTOR_TYPES

        from app.core.path_overlap import CONVERTOR_SHAPES

        assert {convertor.regex for convertor in CONVERTOR_TYPES.values()} == set(
            CONVERTOR_SHAPES
        )
        assert len(CONVERTOR_SHAPES) >= 5

    @pytest.mark.parametrize("schablone", SAMPLE_TEMPLATES)
    def test_the_automaton_reads_like_starlette(self, schablone: str) -> None:
        """Three readings, each against the object that decides it in the running host.

        The language against `compile_path(...).fullmatch`; the router's reading
        against `compile_path(...).match` (the `$` before a final newline); the
        gate's reading against `Pfadmuster.treffer` (the one normal form).
        """
        from starlette.routing import compile_path

        from app.core import path_overlap
        from app.core.middleware import Pfadmuster, normalform

        regex = compile_path(schablone)[0]
        gate = Pfadmuster([schablone])
        seen = {"language": set(), "route": set(), "gate": set()}
        disagreements: list[str] = []
        for pfad in sample_paths():
            readings = {
                "language": (path_overlap.in_language(schablone, pfad), regex.fullmatch(pfad)),
                "route": (path_overlap.route_takes(schablone, pfad), regex.match(pfad)),
                "gate": (
                    path_overlap.gate_takes(normalform(schablone), pfad),
                    gate.treffer(pfad),
                ),
            }
            for reading, (ours, theirs) in readings.items():
                seen[reading].add(ours)
                if ours != (theirs is not None):
                    disagreements.append(f"{reading} {pfad!r}: ours {ours}")

        assert disagreements == [], disagreements[:10]
        # Not degenerate: every reading accepted some paths and rejected others.
        assert all(values == {True, False} for values in seen.values()), seen

    @pytest.mark.parametrize("fall", sorted(UEBERSCHNEIDUNGSFAELLE))
    async def test_the_reported_witness_really_leaks(self, gebaute_app: Any, fall: str) -> None:
        """What the check names is not a guess: through the real gate, a client handler answers."""
        from app.core.middleware import Pfadmuster

        schablone, _, _ = UEBERSCHNEIDUNGSFAELLE[fall]
        _haenge_client_route_ein(gebaute_app, schablone)
        aussen = aussen_erreichbare_pfade(gebaute_app)

        shared = Pfadmuster(aussen).shared_paths(schablone)

        assert shared, f"{schablone}: the intersection is empty — then the check would not stop"
        for _, witness in shared:
            probe = await fahre_an(gebaute_app, aussen, "GET", witness)
            assert probe.durchgelassen and probe.modul == CLIENT and probe.status == 200, (
                f"{witness!r}: {probe}"
            )

    @pytest.mark.parametrize("schablone", CONVERTOR_OVERLAPS)
    async def test_an_overlap_through_a_convertor_stops_the_start_and_is_real(
        self, gebaute_app: Any, schablone: str
    ) -> None:
        from app.core.middleware import Pfadmuster

        _haenge_client_route_ein(gebaute_app, schablone)
        aussen = aussen_erreichbare_pfade(gebaute_app)

        with pytest.raises(RealmUeberschneidungError, match="Witnesses: "):
            pruefe_realmgrenze(gebaute_app)
        for _, witness in Pfadmuster(aussen).shared_paths(schablone):
            probe = await fahre_an(gebaute_app, aussen, "GET", witness)
            assert probe.durchgelassen and probe.modul == CLIENT, f"{witness!r}: {probe}"

    @pytest.mark.parametrize("schablone", NEAR_MISSES)
    def test_a_near_miss_does_not_stop_the_start(self, gebaute_app: Any, schablone: str) -> None:
        _haenge_client_route_ein(gebaute_app, schablone)

        pruefe_realmgrenze(gebaute_app)

    def test_the_message_names_the_witness(self, gebaute_app: Any) -> None:
        """A start abort that says *which* path leaks — the review needed a server for that."""
        _haenge_client_route_ein(gebaute_app, "/{bereich}/sub_{nummer}")

        with pytest.raises(RealmUeberschneidungError) as abbruch:
            pruefe_realmgrenze(gebaute_app)

        meldung = str(abbruch.value)
        assert "hinein: ['/{bereich}/sub_{nummer}']" in meldung
        # A prefix, not the whole list: a further agent route would be crossed too.
        assert "heraus: ['/get-solution/{subexerciseId}'" in meldung
        assert "passes the gate as /get-solution/{subexerciseId}" in meldung
        assert "'/get-solution/sub_" in meldung

    def test_an_unknown_convertor_stops_the_start(
        self, gebaute_app: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Not skipped: a route the check cannot judge is a route it would be green over."""
        from starlette.convertors import CONVERTOR_TYPES, Convertor

        from app.core.path_overlap import UncheckablePathShapeError

        class Slug(Convertor[str]):
            regex = "[a-z-]+"

            def convert(self, value: str) -> str:  # pragma: no cover - never routed
                return value

            def to_string(self, value: str) -> str:  # pragma: no cover - never routed
                return value

        monkeypatch.setitem(CONVERTOR_TYPES, "slug", Slug())
        _haenge_client_route_ein(gebaute_app, "/blatt/{name:slug}")

        with pytest.raises(UncheckablePathShapeError, match="slug"):
            pruefe_realmgrenze(gebaute_app)


class TestTheStartSeesCrossedParameters:
    """**REVIEW-37 C-1 at the start itself** — the route where somebody would write it.

    Same construction as `TestDerStartSiehtDieExakteDublette`: the route goes
    into the client router, and `create_app()` is called.
    """

    def test_crossed_parameters_in_the_client_router_stop_the_start(
        self,
        settings: Any,
        clock: Any,
        id_factory: Any,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from fastapi import APIRouter

        from app.main import create_app
        from app.oracle import router_client

        async def leck(bereich: str, nummer: str) -> dict[str, str]:  # pragma: no cover
            return {"leck": "client-handler", "bereich": bereich, "nummer": nummer}

        leck.__module__ = CLIENT
        hilfsrouter = APIRouter()
        hilfsrouter.add_api_route("/{bereich}/sub_{nummer}", leck, methods=["GET"])
        monkeypatch.setattr(
            router_client.router, "routes", [*router_client.router.routes, *hilfsrouter.routes]
        )

        with pytest.raises(
            RealmUeberschneidungError, match=r"hinein: \['/\{bereich\}/sub_\{nummer\}'\]"
        ):
            create_app(settings, clock=clock, id_factory=id_factory)
