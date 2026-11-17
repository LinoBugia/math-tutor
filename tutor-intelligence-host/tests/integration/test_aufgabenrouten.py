"""Die beiden Client-Routen von Modul A über den echten HTTP-Weg (Redesign §9).

```text
POST /api/exercises          Datei rein, die entstandenen Eintraege raus
GET  /api/exercises/{id}     Aufgabe samt Teilaufgaben, ohne Loesungen
```

Was hier geprüft wird, prüft `tests/oracle/test_routes.py` teilweise mit — der
Unterschied ist die Ebene: Dort geht es um Vertragsform und Statuscodes, hier um
den **Durchstich**: Eine echte Datei geht hinein, und danach stehen Zeilen in
der Datenbank, die man über die zweite Route wiederfindet.

Die dritte Aussage ist die Kostenaussage: Eine abgewiesene Datei kostet **keinen**
Providerlauf und hinterlässt **keine** `runs`-Zeile (Gegenprobe 12.1).
"""

from __future__ import annotations

import pathlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest

from app.core.config import Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import create_app
from app.oracle.composition import install_oracle_module
from app.oracle.router_client import EXERCISE_PATH, UPLOAD_EXERCISE_PATH
from app.storage.inhalte import Inhalte
from app.storage.transkript import Transkripte
from tests.conftest import konfiguriere, make_png, run_lifespan
from tests.oracle import builders
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import make_module


@pytest.fixture
async def klient(
    settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
) -> AsyncIterator[httpx.AsyncClient]:
    """Eine App mit skriptgesteuertem Provider — der Erfassungspfad laeuft echt."""
    app = create_app(settings, clock=clock, id_factory=id_factory)
    provider = RoutedProvider(
        aufgabe=builders.aufgaben_output(
            [
                builders.modell_teilaufgabe("1a", "Berechne $2 + 3$."),
                builders.modell_teilaufgabe("1b", "Berechne $7 \\cdot 6$."),
            ]
        )
    )
    install_oracle_module(
        app,
        make_module(
            settings,
            provider,
            id_factory,
            app.state.datenbank,
            clock=clock,
        ),
    )
    async with run_lifespan(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://host.test"
        ) as instance:
            instance.app = app  # type: ignore[attr-defined]
            instance.provider = provider  # type: ignore[attr-defined]
            yield instance


async def lade_hoch(klient: httpx.AsyncClient, **overrides: object) -> httpx.Response:
    argumente: dict[str, object] = {
        "content": make_png(16, 8),
        "headers": {"content-type": "image/png"},
        "params": {"filename": "blatt.png"},
    }
    argumente.update(overrides)
    return await klient.post(UPLOAD_EXERCISE_PATH, **argumente)  # type: ignore[arg-type]


class TestDerDurchstich:
    async def test_eine_datei_wird_zu_zeilen_in_der_datenbank(
        self, klient: httpx.AsyncClient
    ) -> None:
        """Kriterium 1, ueber `POST /api/exercises`."""
        antwort = await lade_hoch(klient)

        assert antwort.status_code == 201, antwort.text
        koerper = antwort.json()
        inhalte = Inhalte(klient.app.state.datenbank)  # type: ignore[attr-defined]
        aufgabe = inhalte.aufgabe(koerper["exerciseId"])
        assert aufgabe is not None
        assert aufgabe.source_file == "blatt.png"
        assert [teil.ordinal for teil in inhalte.teilaufgaben(aufgabe.id)] == [1, 2]

    async def test_genau_ein_providerlauf(self, klient: httpx.AsyncClient) -> None:
        """Ein Lauf, kein Ketten-Aufruf (Redesign §4)."""
        await lade_hoch(klient)

        provider = klient.provider  # type: ignore[attr-defined]
        assert len(provider.calls) == 1

    async def test_der_lauf_hinterlaesst_eine_runs_zeile(
        self, klient: httpx.AsyncClient
    ) -> None:
        await lade_hoch(klient)

        zeilen = Transkripte(klient.app.state.datenbank).letzte()  # type: ignore[attr-defined]
        assert [zeile.module for zeile in zeilen] == ["a"]
        assert zeilen[0].parsed_ok is True

    async def test_die_angelegte_aufgabe_ist_ueber_die_zweite_route_abrufbar(
        self, klient: httpx.AsyncClient
    ) -> None:
        angelegt = (await lade_hoch(klient)).json()

        antwort = await klient.get(
            EXERCISE_PATH.format(exerciseId=angelegt["exerciseId"])
        )

        assert antwort.status_code == 200
        assert antwort.json() == angelegt

    async def test_zwei_uploads_ergeben_zwei_aufgaben(
        self, klient: httpx.AsyncClient
    ) -> None:
        """Es gibt keine Idempotenz ueber einen Snapshot mehr — und das ist richtig.

        Zwei Uploads desselben Blatts sind zwei Aufgaben mit eigenen Kennungen:
        Eine Aufgabe ist seit Redesign §3 ein **Eintrag in der Datenbank** und
        keine Ableitung aus einer Sitzung.
        """
        erste = (await lade_hoch(klient)).json()
        zweite = (await lade_hoch(klient)).json()

        assert erste["exerciseId"] != zweite["exerciseId"]


class TestEineAbgewieseneDateiKostetNichts:
    """Gegenprobe 12.1 — ueber den echten HTTP-Weg."""

    @pytest.mark.parametrize(
        ("inhalt", "medientyp", "grund"),
        [
            (b"", "image/png", "datei_leer"),
            (b"GIF89a", "image/gif", "medientyp_nicht_zugelassen"),
            (b"%PDF-1.4", "image/png", "inhalt_passt_nicht_zum_medientyp"),
        ],
        ids=["leer", "falscher-typ", "inhalt-passt-nicht"],
    )
    async def test_kein_lauf_und_keine_zeile(
        self,
        klient: httpx.AsyncClient,
        inhalt: bytes,
        medientyp: str,
        grund: str,
    ) -> None:
        vorher = Transkripte(klient.app.state.datenbank).anzahl()  # type: ignore[attr-defined]

        antwort = await lade_hoch(
            klient, content=inhalt, headers={"content-type": medientyp}
        )

        assert antwort.status_code == 422
        assert antwort.json()["error"]["details"]["reason"] == grund
        provider = klient.provider  # type: ignore[attr-defined]
        assert provider.calls == []
        assert Transkripte(klient.app.state.datenbank).anzahl() == vorher  # type: ignore[attr-defined]

    async def test_auch_keine_aufgabe_in_der_datenbank(
        self, klient: httpx.AsyncClient
    ) -> None:
        """Ein halb angelegter Eintrag waere schlimmer als gar keiner."""
        datenbank = klient.app.state.datenbank  # type: ignore[attr-defined]
        vorher = datenbank.eine_zeile("SELECT COUNT(*) AS n FROM exercises")["n"]

        await lade_hoch(klient, content=b"", headers={"content-type": "image/png"})

        assert datenbank.eine_zeile("SELECT COUNT(*) AS n FROM exercises")["n"] == vorher


async def _cli(blatt: pathlib.Path) -> int:
    """Die Einzellauf-CLI aus einem laufenden Eventloop heraus.

    Im Thread und nicht direkt: `main()` ruft `asyncio.run()`, und das ist
    innerhalb einer laufenden Schleife ein `RuntimeError`. Der Thread ist damit
    zugleich der ehrlichere Nachweis — die CLI baut dort ihren eigenen Zugang,
    ihren eigenen Deckel und ihre eigene Datenbankverbindung, so wie ein eigener
    Prozess es taete.
    """
    import asyncio

    from tools.oracle_dev.__main__ import main

    return await asyncio.to_thread(
        main, ["run-modul", "--modul", "a", "--datei", str(blatt)], schreiben=lambda _: None
    )


@asynccontextmanager
async def echtzeit_app(
    settings: Settings, id_factory: SequenceIdFactory
) -> AsyncIterator[httpx.AsyncClient]:
    """Eine App mit der **echten** Uhr, gebaut wann der Test es will.

    Keine Fixture: Der Kostendeckel liest seine Zahl beim **Bau** des Moduls aus
    `config`. Eine Fixture liefe vor `konfiguriere()` und baute den Zugang mit
    dem Vorgabewert — der Test waere dann gruen, ohne den gesetzten Deckel je
    gesehen zu haben.

    Und die echte Uhr statt der `FixedClock` der uebrigen Routentests: Die CLI
    schreibt ihre `runs`-Zeilen mit `SystemClock`, und ein Fenster ueber zwei
    verschiedene Uhren waere kein Fenster.
    """
    from app.core.ids import SystemClock

    uhr = SystemClock()
    app = create_app(settings, clock=uhr, id_factory=id_factory)
    provider = RoutedProvider(
        aufgabe=builders.aufgaben_output(
            [builders.modell_teilaufgabe("1a", "Berechne $2 + 3$.")]
        )
    )
    install_oracle_module(
        app,
        make_module(
            settings,
            provider,
            id_factory,
            app.state.datenbank,
            clock=uhr,
        ),
    )
    async with run_lifespan(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://host.test"
        ) as instance:
            instance.app = app  # type: ignore[attr-defined]
            yield instance


class TestCliUndRouteSehenDenselbenDeckel:
    """Auftrag 28a §3, Akzeptanzkriterium 4 — der Durchstich ueber beide Wege.

    Bis Auftrag 28a hatte jeder seinen eigenen Zaehler im Prozessspeicher: Die
    CLI konnte ihr Kontingent beliebig oft neu beginnen, und was sie ausgab, sah
    der Endpunkt nie. Der gemeinsame Zaehler ist die `runs`-Tabelle — und der
    Nachweis dafuer ist, dass **Laeufe der einen Seite die andere aufhalten**,
    in beide Richtungen.
    """

    @pytest.fixture(autouse=True)
    def _cli_findet_dieselbe_datei(
        self, eingerichteter_pfad: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("TIH_DB_PATH", str(eingerichteter_pfad))

    @pytest.fixture
    def blatt(self, tmp_path: pathlib.Path) -> pathlib.Path:
        ziel = tmp_path / "blatt.png"
        ziel.write_bytes(make_png(16, 8))
        return ziel

    async def test_ein_routenlauf_verbraucht_das_kontingent_der_cli(
        self,
        eingerichteter_pfad: pathlib.Path,
        blatt: pathlib.Path,
        settings: Settings,
        id_factory: SequenceIdFactory,
    ) -> None:
        from tools.oracle_dev.__main__ import EXIT_OK

        konfiguriere(eingerichteter_pfad, max_provider_runs_per_user_window=1)
        async with echtzeit_app(settings, id_factory) as klient:
            assert (await lade_hoch(klient)).status_code == 201

        assert await _cli(blatt) != EXIT_OK

    async def test_ein_cli_lauf_verbraucht_das_kontingent_der_route(
        self,
        eingerichteter_pfad: pathlib.Path,
        blatt: pathlib.Path,
        settings: Settings,
        id_factory: SequenceIdFactory,
    ) -> None:
        """Die Gegenrichtung — sonst waere nur eine Haelfte belegt."""
        from tools.oracle_dev.__main__ import EXIT_OK

        konfiguriere(eingerichteter_pfad, max_provider_runs_per_user_window=1)
        assert await _cli(blatt) == EXIT_OK

        async with echtzeit_app(settings, id_factory) as klient:
            antwort = await lade_hoch(klient)

        assert antwort.status_code == 422, antwort.text
        assert (
            antwort.json()["error"]["details"]["reason"]
            == "provider_budget_user_window_exhausted"
        )

    async def test_bei_ausreichendem_deckel_gehen_beide_durch(
        self,
        eingerichteter_pfad: pathlib.Path,
        blatt: pathlib.Path,
        settings: Settings,
        id_factory: SequenceIdFactory,
    ) -> None:
        """Gegenrichtung zur Gegenrichtung: Ein Deckel, der immer greift, sagt nichts."""
        from tools.oracle_dev.__main__ import EXIT_OK

        konfiguriere(eingerichteter_pfad, max_provider_runs_per_user_window=5)
        assert await _cli(blatt) == EXIT_OK

        async with echtzeit_app(settings, id_factory) as klient:
            assert (await lade_hoch(klient)).status_code == 201
