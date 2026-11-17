"""**Regel Z.** Der Host läuft nie in das ElevenLabs-Timeout.

> Der Host antwortet immer selbst und immer innerhalb des Tool-Fensters. Er
> lässt ElevenLabs nie ins Timeout laufen.
> (`REDESIGN-2026-08-28-ORACLE-PIPELINE.md` §4.2)

Der Grund ist kein Komfort: Ein Timeout auf ElevenLabs-Seite ist ein
**Tool-Fehler** und landet im Failure-Path — der Agent weiß dann nicht, ob die
Lösung noch kommt. Eine saubere `pending`-Antwort mit `retryAfterSeconds` ist
dagegen eine verwertbare Auskunft, mit der der Stalling-Zweig weiterarbeiten
kann.

## Was Auftrag 29 daran ändert: aus dem Sicherheitsnetz wird der Normalfall

Weil lazy gelöst wird, liegt beim Gesprächsstart **nie** eine Lösung vor. Der
erste `get_solution`-Aufruf löst also regelmäßig einen Solve aus, und `pending`
ist keine Ausnahme mehr, sondern der wahrscheinlichste erste Zustand
(Redesign §5.1). Der Stalling-Zweig im Workflow ist damit der reguläre erste
Schritt — das ist die Produktfolge, die in Auftrag 24 gehört.

## Warum hier nichts gemessen wird

Ein Test, der 240 s wartet, wäre unbrauchbar; einer, der eine kürzere Zeit
*misst*, wäre ein Timingtest und damit auf einer langsamen Maschine gelegentlich
rot. Der Provider antwortet deshalb erst auf ein Signal hin, und geprüft wird
der Zustand, nicht die Uhr.

## Wie `pending` über die echte Route entsteht — und wie nicht

Die Wartegrenze lässt sich an der Route **nicht** kleinziehen: Die Zeitstaffel
verlangt `Providerbudget ≤ Wartegrenze` und bricht den Start ab, wenn eine
Schicht die andere frisst. Eine Konfiguration, in der die Wartegrenze vor dem
Providerbudget zuschlägt, ist also gar nicht baubar — und das ist richtig so:
Sie hieße, dass der Host regelmäßig aufhört zu warten, während sein eigener Lauf
noch läuft.

**Die ehrliche Folge, ausdrücklich benannt:** Im Betrieb endet ein Solve immer
vor der Wartegrenze — erfolgreich oder als `failed`. `pending` entsteht dort,
wo der Host **nicht warten kann**: wenn kein Long-Poll-Platz frei ist. Genau so
entsteht es auch hier. Die Wartegrenze selbst ist am Modul geprüft
(`test_loesungsmodul.py`), wo sie ohne die Ordnung der ganzen Staffel einsetzbar
ist.
"""

from __future__ import annotations

import ast
import asyncio
import pathlib
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import create_app
from app.oracle.composition import install_oracle_module
from app.oracle.provider import OracleProviderRequest, OracleProviderResult
from app.oracle.router_agent import ORACLE_SOLUTION_PATH
from app.oracle.solver import Loesungsstand
from app.oracle.zeitschichten import TOOL_FENSTER_SECONDS
from app.storage.konfiguration import ZEILEN
from tests.conftest import agent_headers, konfiguriere, run_lifespan
from tests.oracle import builders
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import make_module

#: Die Kennung der Teilaufgabe dieses Moduls.
TEILAUFGABE = "sub_regel_z"


class TorProvider(RoutedProvider):
    """Ein Provider, dessen Solverlauf erst auf ein Signal hin antwortet.

    Damit lässt sich der Zustand `pending` beliebig lange halten, ohne dass ein
    Test auf eine Uhr angewiesen wäre.
    """

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)  # type: ignore[arg-type]
        self.tor = asyncio.Event()
        #: Wird gesetzt, sobald der Solverlauf wirklich am Tor steht.
        #:
        #: Nicht `calls` abfragen: Die Liste fuellt `RoutedProvider.complete()`,
        #: und die laeuft erst **nach** dem Tor. Ein Test, der darauf wartete,
        #: wartete auf etwas, das genau dann nicht passiert.
        self.angefangen = asyncio.Event()

    async def complete(self, request: OracleProviderRequest) -> OracleProviderResult:
        if request.schema_name == RoutedProvider.SOLVER_SCHEMA:
            self.angefangen.set()
            await self.tor.wait()
        return await super().complete(request)


def loesungspfad(subexercise_id: str = TEILAUFGABE) -> str:
    return ORACLE_SOLUTION_PATH.format(subexerciseId=subexercise_id)


async def warte_auf_lauf(provider: TorProvider) -> None:
    """Gibt der Event-Loop so lange nach, bis der Solverlauf wirklich haengt.

    Kein `sleep` mit einer geratenen Zahl: Der Test wartet auf einen
    **Zustand** — den ersten Aufruf des Providers — und nicht auf eine Zeit.
    """
    await asyncio.wait_for(provider.angefangen.wait(), timeout=5)


class TestDieGrenzeSelbst:
    def test_die_wartegrenze_liegt_unter_dem_toolfenster(self) -> None:
        """300 s Tool-Fenster, 240 s Host — 60 s Sicherheitsabstand.

        Die Zahl kommt aus der **Vorgabezeile** der Konfiguration und nicht mehr
        aus einer Konstante im Code: Sie ist seit Auftrag 28 eine Zeile, die Lino
        verwaltet (Grundsatz K). Dass eine geänderte Zeile die Ordnung nicht
        zerreißen kann, hält `zeitstaffel_aus_konfiguration()` fest — hier steht
        die Aussage über den **Vorgabewert**.
        """
        wartegrenze = float(ZEILEN["solution_wait_seconds"].vorgabe)

        assert wartegrenze == 240.0
        assert wartegrenze < TOOL_FENSTER_SECONDS
        assert TOOL_FENSTER_SECONDS - wartegrenze >= 60.0

    def test_es_gibt_keinen_pollschlaf_im_wartepfad(self) -> None:
        """Ein Ereignis, keine Poll-Schleife mit `sleep`.

        240 s Poll-Schleife je gleichzeitigem Gespräch wären eine Lastquelle —
        und zwar genau dann, wenn viele Gespräche laufen. Geprüft wird auf
        AST-Ebene, damit es nicht an der Aufmerksamkeit beim nächsten Handgriff
        hängt.

        Geprüft wird seit Auftrag 29 `app/oracle/solver/service.py`: Dort liegt
        der Wartepfad. `solve_tasks.py` ist mit dem alten Modul B entfallen.
        """
        quelle = (
            pathlib.Path(__file__).parent.parent.parent
            / "app"
            / "oracle"
            / "solver"
            / "service.py"
        ).read_text(encoding="utf-8")
        baum = ast.parse(quelle)
        aufrufe = {
            ast.unparse(knoten.func)
            for knoten in ast.walk(baum)
            if isinstance(knoten, ast.Call)
        }

        assert "asyncio.sleep" not in aufrufe
        # Und der Wartepfad wartet tatsächlich auf den **gemeinsamen** Lauf.
        assert "asyncio.wait_for(\n                    asyncio.shield(lauf)" in quelle


@pytest.fixture
async def app_mit_tor(
    settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
) -> Any:
    """Eine echte App, deren Solverlauf still steht, bis der Test ihn freigibt.

    Alle Zahlen kommen aus `config` und werden **dort** gesetzt — nicht an einem
    privaten Feld des Moduls. Ein Test, der ein `_feld` setzt, prüft am Ende
    seinen eigenen Eingriff (Grundsatz K gilt auch im Test).
    """
    konfiguriere(
        settings.db_path,  # type: ignore[arg-type]
        solution_retry_after_seconds=7.5,
        # **Ein** Platz: Der zweite gleichzeitige Abruf bekommt sofort `pending`,
        # statt zu warten. Das ist der Weg, auf dem `pending` ueber die echte
        # Route entsteht (siehe Modulkopf).
        max_concurrent_long_polls=1,
        max_concurrent_long_polls_per_user=1,
    )
    provider = TorProvider()
    app = create_app(settings, clock=clock, id_factory=id_factory)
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
            yield client, app, provider
    provider.tor.set()


class TestPendingIstEineAuskunft:
    async def test_der_zweite_abruf_bekommt_pending_statt_zu_haengen(
        self, app_mit_tor: Any
    ) -> None:
        """HTTP 200, ein Zustand, ein Wartehinweis — und **keine** Teilloesung."""
        client, _app, provider = app_mit_tor

        erster = asyncio.create_task(client.get(loesungspfad()))
        await warte_auf_lauf(provider)
        zweiter = await client.get(loesungspfad())
        provider.tor.set()
        fertig = await erster

        assert zweiter.status_code == 200
        koerper = zweiter.json()
        assert koerper["status"] == Loesungsstand.PENDING.value
        assert koerper["retryAfterSeconds"] == 7.5
        # **Keine Teilloesung, kein Fehler.** Das ist der Kern der Regel.
        assert "solutionMd" not in koerper
        # Und der Lauf, auf den er nicht warten konnte, ist trotzdem fertig
        # geworden: Ein `pending` heisst „noch nicht", nicht „vergiss es".
        assert fertig.json()["status"] == Loesungsstand.READY.value

    async def test_der_hinweis_kommt_aus_der_konfiguration(self, app_mit_tor: Any) -> None:
        """Grundsatz K: Die Zahl, nach der Lino den Stalling-Zweig baut.

        Sie steht in `config` und nicht im Code — zu klein erzeugt eine
        Aufrufschleife und Kosten, zu gross eine Pause, in der ein Gespraech
        kippt. Wer sie tunt, tunt den Tutor. Der Vorgabewert steht daneben,
        damit ein geaenderter Vorgabewert nicht unbemerkt bleibt.
        """
        client, _app, provider = app_mit_tor

        erster = asyncio.create_task(client.get(loesungspfad()))
        await warte_auf_lauf(provider)
        zweiter = await client.get(loesungspfad())
        provider.tor.set()
        await erster

        assert zweiter.json()["retryAfterSeconds"] == 7.5
        assert float(ZEILEN["solution_retry_after_seconds"].vorgabe) == 5.0

    async def test_failed_ist_ebenfalls_http_200(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """Ein 4xx/5xx waere bei ElevenLabs ein Tool-Fehler.

        Der Statuscode beschreibt den Transport, nicht den fachlichen Zustand:
        Der Host hat geantwortet, und seine Auskunft ist verwertbar.
        """
        provider = RoutedProvider(solver={"kaputt": True})
        app = create_app(settings, clock=clock, id_factory=id_factory)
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
                antwort = await client.get(loesungspfad())

        assert antwort.status_code == 200
        assert antwort.json()["status"] == Loesungsstand.FAILED.value

    async def test_eine_unbekannte_kennung_bleibt_ein_echter_fehler(
        self, app_mit_tor: Any
    ) -> None:
        """Regel Z gilt fuer fachliche Zustaende, nicht fuer kaputte Anfragen.

        Ohne diese Gegenprobe waere „immer 200" auch dadurch zu erfuellen, dass
        die Route jeden Fehler verschluckt — und ein falsch konfiguriertes
        Webhook-Tool bekaeme `pending` auf eine Kennung, die es nicht gibt.
        """
        client, _app, provider = app_mit_tor

        antwort = await client.get(loesungspfad("sub_gibt-es-nicht"))

        assert antwort.status_code == 404
        assert antwort.json()["error"]["details"]["reason"] == "no_subexercise"
        provider.tor.set()
