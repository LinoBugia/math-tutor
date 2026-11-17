"""Lebenszyklus, Health und Readiness.

Seit Auftrag 18 meldet `modules` genau ein Modul: `oracle`. Der Nachweis, dass
`ready` einen echten Mangel **nicht beschönigt**, hing bis dahin an der
OCR-Engine. Er hängt jetzt am Sessionspeicher — der einzigen Abhängigkeit, die
`/health/ready` wirklich anfasst.
"""

from __future__ import annotations

import pathlib

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import ProductionConfigError, create_app
from tests.conftest import TEST_AGENT_SECRET, run_lifespan


async def test_live_meldet_nur_dass_der_prozess_lebt(client: httpx.AsyncClient) -> None:
    """Kein Storage, kein Provider — sonst würde ein Fremdfehler Neustarts auslösen."""
    response = await client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "live", "version": "0.1.0"}


async def test_ready_meldet_konfiguration_und_module(client: httpx.AsyncClient) -> None:
    response = await client.get("/health/ready")
    body = response.json()

    assert response.status_code == 200
    assert body["status"] == "ready"
    assert body["environment"] == "test"
    assert set(body["modules"]) == {"oracle"}
    assert body["modules"]["oracle"] == {
        "ready": False,
        "engine": "not_configured",
        "mock": False,
    }
    assert body["reasons"] == []


async def test_ready_verschweigt_kein_nicht_konfiguriertes_oracle(
    client: httpx.AsyncClient,
) -> None:
    """Das Oracle ist ohne Provider nicht konfiguriert — und sagt das auch.

    Es blockiert die Betriebsbereitschaft aber nicht: Sessions, Zustand und
    Transport arbeiten unabhängig davon, und ein Host, der sich deswegen
    `not_ready` meldete, würde in einem Orchestrator endlos neu gestartet.
    """
    body = (await client.get("/health/ready")).json()

    assert body["status"] == "ready"
    assert body["modules"]["oracle"] == {
        "ready": False,
        "engine": "not_configured",
        "mock": False,
    }


async def test_ready_meldet_503_wenn_die_datenbank_fehlt(
    settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
) -> None:
    """Eine ausgefallene Abhängigkeit darf nicht beschönigt werden.

    Bis Auftrag 18 stand hier die nicht verfügbare OCR-Engine, danach der
    Sessionspeicher. **Seit Auftrag 30 ist es die Datenbank** — der Speicher,
    den es wirklich gibt: Prompts, Zeitgrenzen, Kostendeckel und Aufgaben stehen
    dort (Grundsatz K), und ohne sie hat der Host nichts, was er tun könnte. Das
    Sitzungsmodell ist mit Redesign §9.1 entfallen.

    Die Prüfung ist damit auch eine geworden: Der Sessionspeicher lag im Prozess
    und konnte gar nicht ausfallen; eine Datei kann es.

    `ready` **fasst sie an**, statt ihre Existenz anzunehmen: Eine geschlossene
    Verbindung fällt erst bei einer Anweisung auf.
    """
    app = create_app(settings, clock=clock, id_factory=id_factory)

    class KaputteDatenbank:
        """Nur die Abfrage fällt aus — der geordnete Shutdown muss trotzdem laufen."""

        def eine_zeile(self, sql: str, parameter: object = ()) -> object:
            raise RuntimeError("Speicher nicht erreichbar")

        def schliessen(self) -> None:
            return None

    app.state.datenbank = KaputteDatenbank()

    async with run_lifespan(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://host.test") as client:
            response = await client.get("/health/ready")
            live = await client.get("/health/live")

    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"
    assert "Datenbank ist nicht erreichbar." in response.json()["reasons"]
    # Der Grund selbst bleibt draußen: er könnte Interna zitieren.
    assert "Speicher nicht erreichbar" not in response.text
    # Der Prozess lebt trotzdem: `live` und `ready` sind getrennte Aussagen.
    assert live.status_code == 200


async def test_startup_und_shutdown_laufen_geordnet(
    settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
) -> None:
    """Beide Phasen des ASGI-Lebenszyklus werden wirklich durchlaufen."""
    app = create_app(settings, clock=clock, id_factory=id_factory)

    async with run_lifespan(app) as ereignisse:
        assert ereignisse == ["lifespan.startup.complete"]

    assert ereignisse == ["lifespan.startup.complete", "lifespan.shutdown.complete"]


def test_produktionsmodus_lehnt_wildcard_cors_ab() -> None:
    """Startabbruch statt Warnung: eine offene CORS-Regel fällt im Log nicht auf."""
    with pytest.raises(ProductionConfigError, match="cors_allow_origins"):
        create_app(Settings(environment="production", cors_allow_origins=["*"]))


def test_produktionsmodus_lehnt_debug_logging_ab() -> None:
    with pytest.raises(ProductionConfigError, match="DEBUG"):
        create_app(
            Settings(
                environment="production",
                cors_allow_origins=["https://tutor.example"],
                log_level="DEBUG",
            )
        )


def test_produktionsmodus_lehnt_eingeschaltete_doku_ab() -> None:
    with pytest.raises(ProductionConfigError, match="docs_enabled"):
        create_app(
            Settings(
                environment="production",
                cors_allow_origins=["https://tutor.example"],
                docs_enabled=True,
            )
        )


def test_wildcard_mit_credentials_ist_immer_unzulaessig() -> None:
    """Auch in der Entwicklung: der Browser lehnt die Kombination ohnehin ab."""
    with pytest.raises(ProductionConfigError, match="credentials"):
        create_app(
            Settings(
                environment="development",
                cors_allow_origins=["*"],
                cors_allow_credentials=True,
            )
        )


def test_gueltige_produktionskonfiguration_startet(
    eingerichteter_pfad: pathlib.Path,
) -> None:
    app = create_app(
        Settings(
            environment="production",
            db_path=str(eingerichteter_pfad),
            cors_allow_origins=["https://tutor.example"],
            log_level="INFO",
            agent_secret=SecretStr(TEST_AGENT_SECRET),
        )
    )
    assert app.state.settings.is_production is True
    # Mit konfiguriertem Secret gilt der Agent-Realm als gesichert. Ohne waere
    # der Start abgebrochen — siehe die Tests weiter unten.
    assert app.state.agent_realm_secured is True


def test_produktionsmodus_lehnt_fehlendes_agent_secret_ab() -> None:
    """Startabbruch statt Warnung — der Agent-Realm traegt die Loesung.

    Ein ungesicherter Agent-Realm faellt im Log nicht auf: Er funktioniert ja.
    Auffallen soll er in einem gescheiterten Deployment.
    """
    with pytest.raises(ProductionConfigError, match="agent_secret"):
        create_app(
            Settings(
                environment="production",
                cors_allow_origins=["https://tutor.example"],
                log_level="INFO",
            )
        )


def test_produktionsmodus_lehnt_ein_zu_kurzes_agent_secret_ab() -> None:
    """Ein kurzes Secret ist ratbar und damit kein Secret.

    Die Begruendung nennt die geforderte Mindestlaenge — nie den Wert und nie
    seine tatsaechliche Laenge.
    """
    with pytest.raises(ProductionConfigError, match="agent_secret") as fehler:
        create_app(
            Settings(
                environment="production",
                cors_allow_origins=["https://tutor.example"],
                log_level="INFO",
                agent_secret=SecretStr("zu-kurz"),
            )
        )

    assert "zu-kurz" not in str(fehler.value)


def test_ausserhalb_von_production_laeuft_der_realm_mit_ersatzwert(
    eingerichteter_pfad: pathlib.Path,
) -> None:
    """Entwicklung startet — aber ausdruecklich als ungesichert erkennbar."""
    app = create_app(
        Settings(
            environment="development",
            db_path=str(eingerichteter_pfad),
            cors_allow_origins=["http://localhost:5173"],
        )
    )

    assert app.state.agent_realm_secured is False
