"""Der Kompositionszweig: Replay als Vorgabe, echt nur auf Ansage.

Auftrag 25a §3.2 in einem Satz: *Der echte Zweig verlangt einen konfigurierten
Schlüssel und verweigert den Start, wenn er fehlt — kein stiller Rückfall auf
Replay.*

Warum der stille Rückfall der eigentliche Fehler wäre und nicht der fehlende
Schlüssel: Ein Host, der bei fehlendem Schlüssel heimlich `replay` fährt, läuft
an, meldet sich bereit, nimmt Anfragen an — und antwortet
`provider_not_configured`, während der Betreiber überzeugt ist, einen Schlüssel
gesetzt zu haben. Jemand wartet dann auf eine echte Antwort, die nie kommt, und
sucht den Grund an der falschen Stelle. Ein Deployment, das gar nicht erst
hochkommt, ist in einer Minute erklärt.

**In dieser Datei findet kein Providerlauf statt.** Der echte Zweig wird gebaut
und danach geschlossen; gesendet wird nichts. Der Schlüssel ist ein Platzhalter
und zeigt auf keinen Anbieter.
"""

from __future__ import annotations

import io
import json
import logging
import pathlib
from typing import Any

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import OracleProviderSettings, Settings
from app.core.logging import SafeJsonFormatter
from app.main import create_app
from app.oracle.anthropic_provider import AnthropicOracleProvider
from app.oracle.composition import ProviderZweigError, build_oracle_provider
from app.oracle.http_transport import HttpxTransport
from app.oracle.provider import NotConfiguredOracleProvider
from tests.conftest import TEST_AGENT_SECRET, run_lifespan

#: Platzhalter. Kein echter Wert, keine Anbieter-URL, nirgends benutzt.
PLATZHALTERSCHLUESSEL = "platzhalter-ohne-anbieter-nur-fuer-diesen-test"

#: Eine exakte Modell-ID, wie sie der echte Zweig verlangt — ausgedacht.
TESTMODELL = "erfundenes-testmodell-1"


def zweig(
    branch: str = "replay",
    *,
    mit_schluessel: bool = False,
    mit_modell: bool = False,
    pfad: pathlib.Path | None = None,
) -> Settings:
    return Settings(
        environment="test",
        db_path=str(pfad) if pfad is not None else None,
        cors_allow_origins=["http://localhost:5173"],
        agent_secret=SecretStr(TEST_AGENT_SECRET),
        oracle=OracleProviderSettings(
            branch=branch,  # type: ignore[arg-type]
            api_key=SecretStr(PLATZHALTERSCHLUESSEL) if mit_schluessel else None,
            model=TESTMODELL if mit_modell else None,
        ),
    )


class TestDieVorgabe:
    def test_ohne_konfiguration_laeuft_der_replay_zweig(self) -> None:
        """Die Vorgabe ist der sichere, kostenlose Zustand — ohne Zutun."""
        settings = Settings(environment="test")

        assert settings.oracle.branch == "replay"
        assert settings.oracle.ist_echter_zweig is False
        assert isinstance(build_oracle_provider(settings), NotConfiguredOracleProvider)

    def test_der_replay_zweig_braucht_keinen_schluessel(self) -> None:
        """Sonst wäre die Vorgabe nicht die Vorgabe, sondern eine Hürde."""
        assert build_oracle_provider(zweig()).available is False

    def test_ein_schluessel_allein_schaltet_nichts_scharf(self) -> None:
        """Ein gesetzter `TIH_ORACLE_API_KEY` gibt noch kein Geld aus.

        Der Zweig ist die Entscheidung, nicht das Vorhandensein eines
        Schlüssels. Sonst würde eine `.env`, die von einem anderen Dienst
        stammt, hier stillschweigend Kosten auslösen.
        """
        settings = zweig("replay", mit_schluessel=True, mit_modell=True)

        assert isinstance(build_oracle_provider(settings), NotConfiguredOracleProvider)


class TestKeinStillerRueckfall:
    def test_echter_zweig_ohne_schluessel_bricht_ab(self) -> None:
        with pytest.raises(ProviderZweigError) as fehler:
            build_oracle_provider(zweig("anthropic", mit_modell=True))

        assert "TIH_ORACLE_API_KEY" in str(fehler.value)

    def test_echter_zweig_ohne_modell_bricht_ab(self) -> None:
        """Ein Vorgabemodell wäre ein stiller Modellwechsel — Spec §8."""
        with pytest.raises(ProviderZweigError) as fehler:
            build_oracle_provider(zweig("anthropic", mit_schluessel=True))

        assert "TIH_ORACLE_MODEL" in str(fehler.value)

    def test_ein_leerer_schluessel_gilt_als_keiner(self) -> None:
        """Sonst wäre `TIH_ORACLE_API_KEY=` ein scharfer Zweig ohne Zugang."""
        settings = Settings(
            environment="test",
            oracle=OracleProviderSettings(
                branch="anthropic", api_key=SecretStr("   "), model=TESTMODELL
            ),
        )

        with pytest.raises(ProviderZweigError):
            build_oracle_provider(settings)

    def test_es_wird_nicht_heimlich_replay_gebaut(self) -> None:
        """Die Kernaussage, positiv geprüft.

        Ein `return NotConfiguredOracleProvider(...)` im Fehlerzweig wäre von
        außen fast unsichtbar: Der Host liefe, und erst der erste echte Lauf
        fiele auf. Deshalb wird hier nicht nur geprüft, **dass** es kracht,
        sondern auch, dass gar nichts zurückkommt.
        """
        ergebnis: Any = None
        with pytest.raises(ProviderZweigError):
            ergebnis = build_oracle_provider(zweig("anthropic"))

        assert ergebnis is None

    def test_create_app_bricht_ab(self) -> None:
        """Der Abbruch liegt beim Start, nicht beim ersten Zugriff.

        `get_oracle_module()` baut das Modul erst beim ersten Request. Läge die
        Prüfung nur dort, käme der Host hoch, meldete sich bereit — und stürbe
        erst bei der ersten echten Anfrage.
        """
        with pytest.raises(ProviderZweigError):
            create_app(zweig("anthropic", mit_modell=True))

    def test_ein_unbekannter_zweigname_wird_abgewiesen(self) -> None:
        """Ein Tippfehler darf nicht „unbekannt, also Replay" heißen."""
        with pytest.raises(ValidationError):
            OracleProviderSettings(branch="anthorpic")  # type: ignore[arg-type]


class TestDerEchteZweig:
    async def test_er_wird_wirklich_gebaut_und_sendet_dabei_nichts(self) -> None:
        """Mit Schlüssel und Modell entsteht der Adapter über die echte Hülle.

        Gebaut heißt hier ausdrücklich **nicht** gelaufen: Ein Konstruktor
        eröffnet keine Verbindung. Es geht in dieser ganzen Datei kein Byte
        hinaus.
        """
        provider = build_oracle_provider(zweig("anthropic", mit_schluessel=True, mit_modell=True))

        assert isinstance(provider, AnthropicOracleProvider)
        assert provider.model == TESTMODELL
        assert provider.available is True
        # Zugriff auf das private Feld, damit der Client dieses Tests geschlossen
        # wird. `filterwarnings = ["error"]` macht aus einem offen gelassenen
        # Client sonst einen Fehlschlag in einem ganz anderen Test.
        transport = provider._transport
        assert isinstance(transport, HttpxTransport)
        await transport.aclose()

    async def test_der_zweig_steht_im_readiness_bild(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Aus welchem Zweig eine Antwort käme, muss man nachsehen können.

        Und zwar ohne Logsuche: `/health/ready` ist die Stelle, an die man
        schaut, wenn ein Ergebnis überrascht.
        """
        app = create_app(zweig(pfad=eingerichteter_pfad))
        async with run_lifespan(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://host.test"
            ) as client:
                antwort = await client.get("/health/ready")

        assert antwort.status_code == 200
        assert antwort.json()["oracleBranch"] == "replay"

    async def test_der_zweig_steht_in_der_startzeile(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Zweite Stelle, andere Lage: Wer ein Log liest, sieht es dort sofort.

        Zweig und Staffel stehen im **Meldungstext**, nicht in eigenen Feldern:
        `SAFE_FIELDS` (`app/core/logging.py`) ist eine Allowlist, und die Datei
        ist in Auftrag 25a gesperrt. Ein unbekanntes `extra`-Feld verschwände
        still — der Test prüft deshalb die Meldung.
        """
        strom = io.StringIO()
        handler = logging.StreamHandler(strom)
        handler.setFormatter(SafeJsonFormatter())
        wurzel = logging.getLogger()

        app = create_app(zweig(pfad=eingerichteter_pfad))
        wurzel.addHandler(handler)
        try:
            async with run_lifespan(app):
                pass
        finally:
            wurzel.removeHandler(handler)

        zeilen = [
            json.loads(zeile)
            for zeile in strom.getvalue().splitlines()
            if zeile.strip()
        ]
        startzeilen = [zeile for zeile in zeilen if zeile.get("event") == "startup"]

        assert startzeilen, "keine Startzeile im Log"
        meldung = startzeilen[0]["message"]
        assert "oracle_branch=replay" in meldung
        assert "provider_budget=150.0s" in meldung
        assert "route_timeout=180.0s" in meldung


class TestKeinSchluesselNachAussen:
    def test_die_abbruchmeldung_nennt_nur_variablennamen(self) -> None:
        """Sie sagt, was fehlt — nie, was da ist, und nie wie lang.

        Auch eine Länge ist eine Auskunft: Sie unterscheidet „gar keiner" von
        „einer, aber abgeschnitten", und beides zusammen mit einem zweiten
        Fehlversuch grenzt einen Wert ein.
        """
        settings = Settings(
            environment="test",
            oracle=OracleProviderSettings(
                branch="anthropic", api_key=SecretStr(PLATZHALTERSCHLUESSEL), model=None
            ),
        )

        gruende = " ".join(settings.check_provider_branch())

        assert "TIH_ORACLE_MODEL" in gruende
        assert PLATZHALTERSCHLUESSEL not in gruende
        assert str(len(PLATZHALTERSCHLUESSEL)) not in gruende

    async def test_das_readiness_bild_traegt_keinen_schluessel(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        app = create_app(
            zweig(
                "replay",
                mit_schluessel=True,
                mit_modell=True,
                pfad=eingerichteter_pfad,
            )
        )
        async with run_lifespan(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://host.test"
            ) as client:
                antwort = await client.get("/health/ready")

        assert PLATZHALTERSCHLUESSEL not in antwort.text

    def test_die_settings_zeigen_den_schluessel_nicht(self) -> None:
        """`SecretStr` — dieselbe Zusage wie seit Auftrag 13, jetzt mit Zweig."""
        settings = zweig("anthropic", mit_schluessel=True, mit_modell=True)

        assert PLATZHALTERSCHLUESSEL not in repr(settings)
        assert PLATZHALTERSCHLUESSEL not in str(settings.oracle)
        assert settings.oracle.schluessel_vorhanden is True
