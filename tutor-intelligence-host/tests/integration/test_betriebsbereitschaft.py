"""Betriebsseite von Auftrag 22: Long-Poll-Zeitgrenze, Readiness, Container.

Drei Dinge, die alle dieselbe Eigenschaft haben: Sie fallen **im Testlauf nicht
auf**, weil die Tests sie kleinrechnen oder gar nicht erreichen — und im Betrieb
kosten sie den ganzen Pfad.

## 1. Die Requestzeitgrenze gegen Regel Z

Gefunden in diesem Auftrag: `TIH_REQUEST_TIMEOUT_SECONDS` steht auf 30 s,
die Wartegrenze auf 240 s. Ein wartender Long-Poll lief damit nach
30 s in `504 request_timeout` statt nach 240 s in ein `200 pending`.

Warum das keine Testsuite gemerkt hat: Alle Regel-Z-Tests ziehen die Wartegrenze
auf Millisekunden herunter, damit kein Test wartet. Genau richtig — und genau
deshalb konnte die Grenze *darüber* nie zuschlagen. Der Fehler wäre erst im
ersten echten Gespräch aufgefallen, als Tool-Fehler im Failure-Path.

## 2. `/health/ready` meldet **ob**, nie womit

## 3. Die Prompts liegen im Image

Bericht 21 §10.6: `Dockerfile` kopierte `app`, aber nicht `prompts/`. Im
Container scheiterte damit jeder Modullauf mit `prompt_unavailable`.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import pathlib
import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import MIN_AGENT_SECRET_LENGTH, Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.core.logging import SafeJsonFormatter
from app.core.middleware import TimeoutMiddleware
from app.main import create_app
from app.oracle.prompts import MODUL_JE_PROMPT, PROMPT_ROOT
from app.oracle.router_agent import ORACLE_SOLUTION_PATH
from app.oracle.zeitschichten import (
    LONG_POLL_ZUSCHLAG_SECONDS,
    TOOL_FENSTER_SECONDS,
)
from app.storage.konfiguration import ZEILEN
from tests.baum import BAUM
from tests.conftest import TEST_AGENT_SECRET, agent_headers, konfiguriere, run_lifespan

DOCKERFILE = BAUM / "Dockerfile"

#: Tool-Fenster von ElevenLabs für Webhook-Tools
#: (`ELEVENLABS-TOOL-LIMITS-VERIFIED.md` §2).
#:
#: Seit Auftrag 25a steht die Zahl im Hostcode (`app/oracle/zeitschichten.py`)
#: und wird von dort geholt statt hier ein zweites Mal geschrieben: Zwei Kopien
#: derselben Plattformgrenze driften, und die stillere gewinnt.
TOOL_FENSTER_SEKUNDEN = TOOL_FENSTER_SECONDS


@contextmanager
def beobachte_log() -> Iterator[io.StringIO]:
    """Haengt einen eigenen Handler an die Wurzel und gibt seinen Puffer zurueck.

    **Als Kontextmanager und nicht als Fixture, weil die Reihenfolge hier zaehlt.**
    `configure_logging()` raeumt die Wurzel leer und setzt genau einen eigenen
    Handler — und `create_app()` ruft es. Ein vor `create_app()` angehaengter
    Handler ist danach also weg. Wer Bau- und Startphase getrennt beobachten
    will, muss zweimal anhaengen, und genau das macht dieser Kontextmanager
    moeglich.
    """
    strom = io.StringIO()
    handler = logging.StreamHandler(strom)
    handler.setFormatter(SafeJsonFormatter())
    wurzel = logging.getLogger()
    wurzel.addHandler(handler)
    try:
        yield strom
    finally:
        wurzel.removeHandler(handler)


def _zeilen(strom: io.StringIO, ereignis: str) -> list[dict[str, Any]]:
    """Alle Logzeilen eines Ereignisses aus dem Puffer."""
    gefunden = []
    for zeile in strom.getvalue().splitlines():
        if not zeile.strip():
            continue
        eintrag = json.loads(zeile)
        if eintrag.get("event") == ereignis:
            gefunden.append(eintrag)
    return gefunden


# --- 1. Der Long-Poll darf nicht von der Zeitgrenze abgeschnitten werden ---------


#: The paths the host-wide time limit makes an exception for, **by name** — the
#: long poll of rule Z and the two workshop routes that wait on it. Written out
#: as text: when module B and C go, all three go, and the set becomes empty.
#: That is a change someone makes here, not one that passes unseen.
TIME_LIMIT_EXCEPTIONS = frozenset(
    {
        "/get-solution/{subexerciseId}",
        "/admin/api/workshop/start-reconsult",
        "/admin/api/workshop/start-solve",
    }
)


def path_limits_of(app: Any) -> dict[str, float]:
    """The `pfadgrenzen` the built app hands its `TimeoutMiddleware` — read from
    the app's own middleware list, not rebuilt here."""
    found = [
        middleware.kwargs["pfadgrenzen"]
        for middleware in app.user_middleware
        if middleware.cls is TimeoutMiddleware
    ]
    assert len(found) == 1, f"{len(found)} TimeoutMiddleware in the app"
    limits: dict[str, float] = found[0]
    return limits


def assert_the_exceptions_are_the_named_ones(limits: dict[str, float]) -> None:
    assert frozenset(limits) == TIME_LIMIT_EXCEPTIONS, (
        f"The time limit makes exceptions for {sorted(limits)}, and this file names "
        f"{sorted(TIME_LIMIT_EXCEPTIONS)}."
    )


class TestTheExceptionsOfTheTimeLimitByName:
    def test_they_are_exactly_the_named_paths_and_each_one_raises_the_limit(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        app = create_app(settings, clock=clock, id_factory=id_factory)
        limits = path_limits_of(app)

        assert_the_exceptions_are_the_named_ones(limits)
        assert ORACLE_SOLUTION_PATH in limits
        assert all(
            limit > app.state.zeitstaffel.routengrenze_sekunden for limit in limits.values()
        )

    def test_counter_probe_a_planted_and_a_missing_exception_are_red(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        limits = path_limits_of(create_app(settings, clock=clock, id_factory=id_factory))
        planted = {**limits, "/api/exercises": 999.0}
        missing = {path: limit for path, limit in limits.items() if path != ORACLE_SOLUTION_PATH}

        with pytest.raises(AssertionError, match="/api/exercises"):
            assert_the_exceptions_are_the_named_ones(planted)
        with pytest.raises(AssertionError, match="get-solution"):
            assert_the_exceptions_are_the_named_ones(missing)


class TestDieZeitgrenzeSchneidetRegelZNichtAb:
    def test_die_ausnahme_gilt_genau_fuer_die_long_poll_route(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """Die Pfadgrenzen kommen aus der geprueften Staffel — jetzt aus der Tabelle.

        Frueher standen hier zwei handgeschriebene 30,0 — einmal fuer die App und
        einmal fuer die nachgebaute Schicht. Genau so entsteht ein Test, der eine
        Zahl prueft, die im Betrieb gar nicht gilt.

        Seit Auftrag 28 ist die Staffel ein Attribut der **gebauten App**
        (`app.state.zeitstaffel`) statt einer Funktion ueber `Settings`. Damit
        prueft dieser Test dieselbe Staffel, die die Middleware wirklich
        bekommen hat, und nicht eine nachgebaute.
        """
        app = create_app(settings, clock=clock, id_factory=id_factory)
        staffel = app.state.zeitstaffel
        schicht = TimeoutMiddleware(
            app,
            timeout_seconds=staffel.routengrenze_sekunden,
            pfadgrenzen={ORACLE_SOLUTION_PATH: staffel.long_poll_routengrenze_sekunden},
        )

        assert schicht.grenze_fuer(ORACLE_SOLUTION_PATH) > float(
            ZEILEN["solution_wait_seconds"].vorgabe
        )
        assert schicht.grenze_fuer("/api/exercises") == staffel.routengrenze_sekunden
        assert schicht.grenze_fuer("/health/ready") == staffel.routengrenze_sekunden

    def test_die_ausnahme_bleibt_unter_dem_toolfenster(self) -> None:
        """Sonst wäre der Fehler nur verschoben: Dann liefe ElevenLabs ins Timeout."""
        grenze = float(ZEILEN["solution_wait_seconds"].vorgabe) + LONG_POLL_ZUSCHLAG_SECONDS

        assert grenze < TOOL_FENSTER_SEKUNDEN
        assert TOOL_FENSTER_SEKUNDEN - grenze >= 30.0

    def test_eine_ausnahme_kann_die_grenze_nur_anheben_nie_senken(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """Sonst würde eine falsch gesetzte Ausnahme still zur Verschärfung."""
        app = create_app(settings, clock=clock, id_factory=id_factory)
        schicht = TimeoutMiddleware(app, timeout_seconds=30.0, pfadgrenzen={"/eng": 1.0})

        assert schicht.grenze_fuer("/eng") == 30.0

    def test_die_ausnahme_findet_die_route_mit_ihrem_pfadparameter(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """**Was Auftrag 29 hier gefaehrlich gemacht hat.**

        In der Ausnahmeliste steht die Routen*schablone*
        `/get-solution/{subexerciseId}`; auf der Leitung steht
        `/get-solution/sub_7`. Ein Mengenvergleich haette die Ausnahme nicht
        gefunden — und der Long-Poll waere nach der hostweiten Grenze mit
        `504 request_timeout` abgeschnitten worden, also mit genau dem
        Tool-Fehler, den Regel Z verhindert.

        Der Test faehrt deshalb den **konkreten** Pfad und nicht die Schablone.
        """
        app = create_app(settings, clock=clock, id_factory=id_factory)
        staffel = app.state.zeitstaffel
        schicht = TimeoutMiddleware(
            app,
            timeout_seconds=staffel.routengrenze_sekunden,
            pfadgrenzen={ORACLE_SOLUTION_PATH: staffel.long_poll_routengrenze_sekunden},
        )

        assert (
            schicht.grenze_fuer("/get-solution/sub_7")
            == staffel.long_poll_routengrenze_sekunden
        )
        # Und ein Pfad, der nur so **aussieht**, faellt nicht darunter.
        assert schicht.grenze_fuer("/get-solution/sub_7/extra") == (
            staffel.routengrenze_sekunden
        )

    def test_die_ordnung_macht_den_abschnitt_unmoeglich(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """Bis Auftrag 29 stand hier ein Ende-zu-Ende-Test mit echter Wartezeit.

        Er hielt den Fund fest, dass ein wartender Long-Poll von der
        Requestzeitgrenze abgeschnitten wurde. Er laesst sich nicht mehr bauen,
        und der Grund ist eine **Verbesserung**: Die Zeitstaffel erzwingt seit
        Auftrag 25a `Providerbudget < Routengrenze`, und ein Abruf wartet
        hoechstens auf einen Providerlauf. Eine Anfrage, die die Routengrenze
        ueberschreitet, ist damit gar nicht mehr konstruierbar — ausser man baut
        eine Konfiguration, die der Start ablehnt.

        Was bleibt, ist die Aussage darueber, **warum** es nicht passieren kann.
        Sie steht hier als Test und nicht nur im Bericht, weil eine spaeter
        gelockerte Ordnung sie wieder zur offenen Frage machen wuerde.
        """
        app = create_app(settings, clock=clock, id_factory=id_factory)
        staffel = app.state.zeitstaffel

        assert staffel.providerbudget_sekunden < staffel.routengrenze_sekunden
        assert staffel.routengrenze_sekunden <= staffel.long_poll_routengrenze_sekunden

    async def test_die_gewoehnliche_route_behaelt_ihre_kurze_grenze(
        self,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        """Gegenprobe: Die Ausnahme hebt nicht heimlich die Grenze für alle an.

        Ohne diesen Nachweis wäre „der Long-Poll darf länger" ununterscheidbar
        von „niemand hat mehr eine Zeitgrenze".

        **Was Auftrag 25a an diesem Test geändert hat und warum.** Bis dahin hing
        hier der *Provider*: ein `complete()`, das nie zurückkam, und die
        Middleware schnitt bei 0,05 s. Genau diese Konfiguration ist seit der
        Zeitstaffel nicht mehr baubar — sie ist Befund B-3 in Reinform, denn ein
        Providerbudget über der Routengrenze heißt, dass die Grenze **immer**
        zuerst schneidet und der Aufrufer nie den Providerzustand sieht.

        Der Nachweis bleibt derselbe, die Ursache des Hängens ist eine andere:
        Das Payload-Repository blockiert. Das ist ein Aufenthalt der Route
        **vor** jedem Providerlauf (`service._erfasse_unter_lock` fragt zuerst
        `find_by_snapshot`), hat also mit dem Providerbudget nichts zu tun — und
        die hostweite Grenze muss ihn trotzdem abschneiden.
        """
        konfiguriere(
            eingerichteter_pfad,
            request_timeout_seconds=0.05,
            oracle__timeout_seconds=0.01,
            solution_wait_seconds=0.06,
            long_poll_zuschlag_seconds=0.01,
        )
        eng = Settings(
            environment="test",
            db_path=str(eingerichteter_pfad),
            cors_allow_origins=["http://localhost:5173"],
            session_ttl_seconds=600.0,
            agent_secret=SecretStr(TEST_AGENT_SECRET),
        )
        app = create_app(eng, clock=clock, id_factory=id_factory)

        # Eine gewoehnliche Route, die haengt. **Nicht** ueber den Provider: Seit
        # der Zeitstaffel ist ein Providerbudget ueber der Routengrenze nicht
        # mehr baubar — das waere Befund B-3 in Reinform. Was hier geprueft
        # wird, ist die hostweite Grenze selbst, und die haengt an keinem Modul.
        tor = asyncio.Event()

        @app.get("/api/oracle/haengt-testweise")
        async def haengt() -> dict[str, str]:
            await tor.wait()
            return {"nie": "erreicht"}

        async with run_lifespan(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://host.test", headers=agent_headers()
            ) as client:
                antwort = await client.get("/api/oracle/haengt-testweise")
                tor.set()

        assert antwort.status_code == 504
        assert antwort.json()["error"]["code"] == "request_timeout"


# --- 2. Readiness meldet die Konfiguriertheit, nie den Wert ----------------------


class TestReadinessMeldetDenAgentRealm:
    async def test_mit_konfiguriertem_secret_steht_configured(
        self, client: httpx.AsyncClient
    ) -> None:
        antwort = await client.get("/health/ready")

        assert antwort.status_code == 200
        assert antwort.json()["agentRealm"] == "configured"

    async def test_ohne_secret_steht_generated(
        self,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        """Ungesichert heißt hier ungesichert — nicht „ok"."""
        offen = Settings(
            environment="development",
            db_path=str(eingerichteter_pfad),
            cors_allow_origins=["http://localhost:5173"],
            session_ttl_seconds=600.0,
        )
        app = create_app(offen, clock=clock, id_factory=id_factory)

        async with run_lifespan(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://host.test"
            ) as client:
                antwort = await client.get("/health/ready")

        assert antwort.json()["agentRealm"] == "generated"

    async def test_ein_zu_kurzes_secret_gilt_nicht_als_konfiguriert(
        self,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        """Sonst meldete `/health/ready` „konfiguriert", wo production abbräche."""
        kurz = Settings(
            environment="development",
            db_path=str(eingerichteter_pfad),
            cors_allow_origins=["http://localhost:5173"],
            agent_secret=SecretStr("x" * (MIN_AGENT_SECRET_LENGTH - 1)),
        )
        app = create_app(kurz, clock=clock, id_factory=id_factory)

        async with run_lifespan(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://host.test"
            ) as client:
                antwort = await client.get("/health/ready")

        assert antwort.json()["agentRealm"] == "generated"

    async def test_die_antwort_traegt_kein_secretfragment(
        self, client: httpx.AsyncClient
    ) -> None:
        """Auch nicht die Länge — sie ist selbst eine Auskunft."""
        antwort = await client.get("/health/ready")
        text = antwort.text

        for laenge in range(6, len(TEST_AGENT_SECRET) + 1):
            for start in range(0, len(TEST_AGENT_SECRET) - laenge + 1):
                assert TEST_AGENT_SECRET[start : start + laenge] not in text
        assert str(len(TEST_AGENT_SECRET)) not in text

    async def test_der_ungesicherte_realm_wird_beim_start_laut_geloggt(
        self,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        """Ein ungesicherter Agent-Realm fällt im Betrieb nicht auf — er
        funktioniert ja. Also muss er beim Start auffallen.

        Geprüft wird auch, dass die Zeile **beim Start** entsteht und nicht beim
        Bauen der App: `create_app()` läuft bei jedem Import von `app.main`
        einmal für das Modulattribut `app`. Stünde die Warnung dort, erzeugte
        jeder Import einen Ersatzwert, der nie benutzt wird — und die echte
        Warnung ginge im Rauschen unter.

        Zweimal beobachtet, weil `create_app()` die Wurzel neu einrichtet: einmal
        um die Bauphase, einmal um die Startphase.
        """
        offen = Settings(
            environment="development",
            db_path=str(eingerichteter_pfad),
            cors_allow_origins=["http://localhost:5173"],
        )

        with beobachte_log() as bauphase:
            app = create_app(offen, clock=clock, id_factory=id_factory)
        beim_bauen = _zeilen(bauphase, "agent_realm_unsecured")

        with beobachte_log() as startphase:
            async with run_lifespan(app):
                pass
        beim_start = _zeilen(startphase, "agent_realm_unsecured")

        assert not beim_bauen, "Die Warnung gehoert in den Lifespan, nicht in die Factory."
        assert len(beim_start) == 1
        assert beim_start[0]["level"] == "WARNING"
        assert "UNGESICHERT" in beim_start[0]["message"]

    async def test_ein_gesicherter_realm_warnt_nicht(
        self,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        """Gegenprobe: Eine Warnung, die immer kommt, sagt nichts."""
        gesichert = Settings(
            environment="development",
            db_path=str(eingerichteter_pfad),
            cors_allow_origins=["http://localhost:5173"],
            agent_secret=SecretStr(TEST_AGENT_SECRET),
        )
        app = create_app(gesichert, clock=clock, id_factory=id_factory)

        with beobachte_log() as strom:
            async with run_lifespan(app):
                pass

        assert not _zeilen(strom, "agent_realm_unsecured")

    @pytest.mark.parametrize("wert", ["configured", "generated"])
    def test_das_feld_ist_eine_geschlossene_menge(self, wert: str) -> None:
        """Ein Freitextfeld wäre die Stelle, an der eines Tages „letzte 4
        Zeichen" stünde."""
        from app.core.health import ReadyResponse

        schema = ReadyResponse.model_json_schema(by_alias=True)
        feld = schema["properties"]["agentRealm"]

        assert set(feld["enum"]) == {"configured", "generated"}
        assert wert in feld["enum"]


# --- 3. Die Prompts liegen im Image ---------------------------------------------


class TestPromptsImContainer:
    """Bericht 21 §10.6, behoben nach Auftrag 22 §2.6.

    Ein Dockerfile lässt sich hier nicht bauen (kein Daemon in dieser Umgebung).
    Geprüft wird deshalb die Eigenschaft, an der es hing — und zwar so, dass
    eine Rückkehr des Fehlers auffällt.
    """

    def test_beide_stufen_kopieren_die_prompts(self) -> None:
        inhalt = DOCKERFILE.read_text(encoding="utf-8")
        anweisungen = [
            zeile.strip()
            for zeile in inhalt.splitlines()
            if zeile.strip().startswith("COPY")
        ]

        builder = [z for z in anweisungen if re.fullmatch(r"COPY prompts \./prompts", z)]
        laufzeit = [
            z
            for z in anweisungen
            if "--from=builder" in z and z.endswith("/srv/prompts ./prompts")
        ]

        assert builder, anweisungen
        assert laufzeit, anweisungen

    def test_der_suchpfad_findet_die_anwendungswurzel(self) -> None:
        """Die zweite Hälfte der Behebung — und die weniger offensichtliche.

        Das Projekt wird mit `--no-editable` installiert. Ohne `/srv` auf dem
        Suchpfad käme `import app` aus `site-packages`, und `PROMPT_ROOT` zeigte
        auf `<venv>/lib/pythonX.Y/site-packages/prompts` — ein Ordner, den
        niemand füllt. Die Prompts lägen dann in `/srv/prompts` und würden
        trotzdem nicht gefunden.
        """
        inhalt = DOCKERFILE.read_text(encoding="utf-8")

        assert re.search(r'PYTHONPATH="?/srv"?', inhalt), (
            "Ohne /srv auf dem Suchpfad findet PROMPT_ROOT die Prompts nicht."
        )

    def test_die_prompts_sind_nicht_vom_build_ausgeschlossen(self) -> None:
        """Ein `.dockerignore`-Eintrag würde die COPY-Zeilen leerlaufen lassen."""
        ignoriert = (BAUM / ".dockerignore").read_text(encoding="utf-8").splitlines()

        assert not [
            zeile
            for zeile in ignoriert
            if zeile.strip() and zeile.strip().rstrip("/") == "prompts"
        ]

    def test_prompt_root_liegt_neben_dem_paket_und_nicht_darin(self) -> None:
        """Die Annahme, auf der die COPY-Zeilen beruhen — hier festgehalten.

        Änderte jemand `PROMPT_ROOT` nach `app/prompts`, wären die
        Dockerfile-Zeilen still falsch und der Container wieder ohne Prompts.
        """
        wurzel = (BAUM / "app" / "oracle" / "prompts.py").resolve().parent.parent.parent

        assert wurzel / "prompts" == PROMPT_ROOT
        assert PROMPT_ROOT.name == "prompts"

    def test_jeder_bekannte_prompt_liegt_wirklich_als_datei_vor(self) -> None:
        """Sonst kopierte der Container einen Ordner ohne den Prompt, der fehlt."""
        for prompt_id in MODUL_JE_PROMPT:
            assert (PROMPT_ROOT / f"{prompt_id}.md").is_file(), prompt_id
