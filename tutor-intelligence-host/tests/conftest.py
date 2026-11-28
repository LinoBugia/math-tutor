"""Gemeinsame Testbausteine.

Seit Auftrag 18 stehen hier **keine OCR-Bausteine** mehr: `load_fixture`,
`make_region` und `make_request` sind mit dem OCR-Übersetzerdienst nach
`ocr-translator-service/tests/conftest.py` gegangen. `make_png`/`png_base64`
bleiben — sie erzeugen das Canvasbild der Oracle-Builder
(`tests/oracle/builders.py`), nicht ein OCR-Raster.

Zwei Entscheidungen prägen alle Tests:

**Keine echten Ports, kein Warten.** Die App läuft über `httpx.ASGITransport`
im selben Prozess. Zeit wird nicht abgewartet, sondern über `FixedClock`
weitergestellt — ein `sleep` im Test wäre langsam und trotzdem nicht exakt.

**Jeder Test baut seine eigene App.** `create_app()` ist eine Factory; damit
kann ein Test CORS, Produktionsmodus, Timeout oder Engine ändern, ohne dass ein
anderer Test davon betroffen ist.

Seit Auftrag 27 kommen die Datenbankbausteine hinzu. Zwei Eigenschaften gelten
für sie überall:

**Jeder Test bekommt seine eigene Datei.** `tmp_path` liegt außerhalb des
Quellbaums — das ist keine Bequemlichkeit, sondern genau die Bedingung, die
`app/storage/datenbank.py` erzwingt. Ein Test, der die Datenbank im Baum anlegen
wollte, fände dort die Pfadsperre und nicht einen grünen Lauf.

**Das Transkriptregister wird nach jedem Test geleert.** Es ist prozessweit; ein
Test, der einen Schreiber setzt und ihn stehen ließe, würde jeden folgenden Test
in eine bereits geschlossene Datenbank schreiben lassen.
"""

from __future__ import annotations

import asyncio
import base64
import pathlib
import shutil
import zlib
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.core.middleware import AGENT_SECRET_HEADER
from app.main import create_app
from app.oracle.prompts import MODUL_JE_PROMPT
from app.storage.datenbank import Datenbank, verbinde
from app.storage.konfiguration import lege_vorgaben_an, schreibe_in_transaktion
from app.storage.migrationen import migriere
from app.storage.promptspeicher import Promptspeicher
from app.storage.symbol_catalog import import_catalog
from app.storage.transkript import REGISTER
from tests.baum import BAUM

FIXTURES = pathlib.Path(__file__).parent / "fixtures"

#: Die Symbol-Taxonomie liegt als Schwesterbaum neben dem Host.
#:
#: Aus `BAUM` abgeleitet und nicht aus dem Arbeitsverzeichnis. Sie ist der
#: **Importvertrag** von Auftrag 27 §3.4; ein Test, der sie nicht findet, soll
#: rot werden und nicht übersprungen: Ein `skip` wäre genau die stumme leere
#: Menge, gegen die `tests/baum.py` überhaupt gebaut wurde.
TAXONOMIE: pathlib.Path = BAUM.parent / "symbol-taxonomie"

#: Wurzel der ausgelieferten Promptdateien.
PROMPTS: pathlib.Path = BAUM / "prompts"

#: Ein fester Zeitpunkt. Zeitstempel sollen vergleichbar sein, nicht echt.
JETZT = datetime(2026, 9, 4, 12, 0, tzinfo=UTC)

#: Agent-Secret der Tests. Ein fester Wert, damit die Ablehnungstests ein
#: *gültiges* Secret gegen ein ungültiges halten können.
#:
#: Er ist ausdrücklich **kein** Betriebsgeheimnis: er steht hier im Repository,
#: gilt nur im Testprozess und wird nirgends ausgeliefert. Ein Test in
#: `tests/integration/test_realm_grenze.py` prüft, dass er in `app/` und
#: `tools/` nicht vorkommt.
#:
#: **Bewusst ohne lesbare Wörter.** Die erste Fassung hieß
#: `testsecret-nicht-echt-…` — und der Leck-Test schlug an, weil `nich` in „Die
#: angefragte Ressource existiert **nicht**." steht. Der Test hatte recht: Er
#: kann nicht zwischen einem echten Fragment und einem zufälligen Gleichklang
#: unterscheiden. Also sieht das Testsecret jetzt so aus wie ein echtes.
TEST_AGENT_SECRET = "tstAGENT7Qv3xLp0Rk9ZmB2sYh4Jd6Nw8Ct1Fg5U"


def agent_headers() -> dict[str, str]:
    """Die Kopfzeile, mit der ein Aufruf im Agent-Realm ankommt."""
    return {AGENT_SECRET_HEADER: TEST_AGENT_SECRET}


#: The marker of a test whose admin fixture runs module A once — a real upload
#: over the client route, with its row in `runs`. Every other admin fixture only
#: stores a solution, without any run (`tests/admin_support.solve_once`). The
#: marked tests are the ones that need a run row: the solve of module B gave one
#: until module B was removed, and module A is the one module left that writes it.
NEEDS_A_RUN = "needs_a_run"


def pytest_configure(config: pytest.Config) -> None:
    """Registers the one marker of this suite — `--strict-markers` refuses any other."""
    config.addinivalue_line(
        "markers",
        f"{NEEDS_A_RUN}: the admin fixture of this test runs module A once over the "
        "client route, because the test needs a row in runs.",
    )


def make_png(width: int, height: int) -> bytes:
    """Erzeugt ein echtes, minimales Graustufen-PNG.

    Echt und nicht nur „vier Signaturbytes plus Müll": der Eingabevalidator des
    Oracle dekodiert das base64 wirklich, und ein späterer Vision-Aufruf würde
    das Bild wirklich öffnen. Ein Fixture, das nur die Signatur nachahmt, würde
    an dem Tag still unbrauchbar.
    """

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            len(data).to_bytes(4, "big") + tag + data + zlib.crc32(tag + data).to_bytes(4, "big")
        )

    header = width.to_bytes(4, "big") + height.to_bytes(4, "big") + bytes([8, 0, 0, 0, 0])
    rows = b"".join(b"\x00" + b"\xff" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def png_base64(width: int = 8, height: int = 4) -> str:
    return base64.b64encode(make_png(width, height)).decode("ascii")


def konfiguriere(pfad: pathlib.Path, **werte: object) -> None:
    """Setzt `config`-Zeilen einer bereits eingerichteten Datenbank.

    Seit Auftrag 28 kommen Zeitgrenzen, Ratengrenzen und Kostendeckel aus der
    Tabelle und nicht mehr aus `Settings` (Grundsatz K). Ein Test, der eine
    dieser Zahlen **meint**, schreibt sie hier hinein — `settings.model_copy()`
    erreicht sie nicht mehr, und ein Test, der es trotzdem versuchte, waere
    gruen, ohne etwas zu pruefen.

    Der Pfad statt einer offenen Verbindung: Der Test bearbeitet die Datei,
    **bevor** `create_app()` sie oeffnet.
    """
    with verbinde(pfad, anlegen=False) as datenbank, datenbank.transaktion() as verbindung:
        for key, wert in werte.items():
            schreibe_in_transaktion(
                verbindung, key.replace("__", "."), str(wert), jetzt=JETZT
            )


@pytest.fixture(autouse=True)
def _clear_settings_cache() -> Iterator[None]:
    """Verhindert, dass ein Test die gecachten Settings eines anderen erbt."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _kein_datenbankpfad_aus_der_umgebung(monkeypatch: pytest.MonkeyPatch) -> None:
    """Die Suite haengt nicht daran, ob der Entwickler `TIH_DB_PATH` gesetzt hat.

    `.env.example` schlägt einen Pfad im Heimatverzeichnis vor. Wer ihn gesetzt
    hat und `pytest` startet, ließe sonst jeden CLI-Test in seine echte
    Datenbank schreiben — und zwei Entwickler bekämen verschiedene Ergebnisse
    aus derselben Suite. Tests, die den Pfad brauchen, setzen ihn selbst; ihr
    `monkeypatch.setenv` läuft nach diesem Fixture.
    """
    monkeypatch.delenv("TIH_DB_PATH", raising=False)


#: Where a real ElevenLabs client built inside a test would send its request: the
#: discard port of this machine, where nothing listens. A request there ends in
#: `upstream_unreachable` at once — it cannot reach the provider.
UNREACHABLE_ELEVENLABS = "http://127.0.0.1:9"


@pytest.fixture(autouse=True)
def _no_test_reaches_elevenlabs(monkeypatch: pytest.MonkeyPatch) -> None:
    """**No test calls ElevenLabs** (order 54 §3, §4) — by construction, not by care.

    Two halves. The key a developer may have exported for a real run is taken
    out of the environment, like `TIH_DB_PATH` below: with it, `Settings()` in
    any test would build the real client. And the address the real client
    uses is pointed at a port where nothing answers — so a real client that a
    test builds anyway, on purpose or by mistake, is refused by this machine
    before anything leaves it. Tests that drive the real `httpx` shell hand it
    the address of a local server of their own (`tests/oracle/httpserver.py`).
    """
    from app.oracle import tutor_voice

    monkeypatch.delenv("TIH_ELEVENLABS_API_KEY", raising=False)
    monkeypatch.setattr(tutor_voice, "DEFAULT_BASE_URL", UNREACHABLE_ELEVENLABS)


@pytest.fixture(autouse=True)
def _leere_transkriptregister() -> Iterator[None]:
    """Kein Test erbt den Transkriptschreiber eines anderen.

    Die Vorgabe des Registers ist „kein Schreiber"; wiederhergestellt wird also
    der Zustand, den ein frischer Prozess hat.
    """
    REGISTER.loesche()
    yield
    REGISTER.loesche()


@pytest.fixture(autouse=True)
def _no_inherited_instance_name() -> Iterator[None]:
    """No test inherits the instance name another test bound (order 43 §5).

    `create_app()` binds `instance.id` and `instance.label` for the process —
    rightly so, an instance **is** a process. In a suite that builds hundreds of
    apps in one process that would make a log assertion depend on which test ran
    before it. Restored is the state a fresh process has: no name bound.
    """
    from app.core.logging import unbind_instance

    unbind_instance()
    yield
    unbind_instance()


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock()


@pytest.fixture
def uhr() -> FixedClock:
    """Eine Uhr auf `JETZT` — für Zeitstempel, die im Test genannt werden."""
    return FixedClock(JETZT)


@pytest.fixture
def kennungen() -> SequenceIdFactory:
    """Wie `id_factory`, unter dem Namen, den die Persistenztests benutzen."""
    return SequenceIdFactory()


@pytest.fixture
def datenbankpfad(tmp_path: pathlib.Path) -> pathlib.Path:
    return tmp_path / "tih.sqlite3"


@pytest.fixture
def leere_datenbank(datenbankpfad: pathlib.Path) -> Iterator[Datenbank]:
    """Angelegt, aber ohne Schema — für die Migrationstests."""
    with verbinde(datenbankpfad) as datenbank:
        yield datenbank


@pytest.fixture
def datenbank(datenbankpfad: pathlib.Path) -> Iterator[Datenbank]:
    """Migriert, sonst leer."""
    with verbinde(datenbankpfad) as offene:
        migriere(offene)
        yield offene


@pytest.fixture
def konfigurierte_datenbank(datenbank: Datenbank) -> Datenbank:
    """Migriert und mit den Vorgabezeilen der Konfiguration."""
    lege_vorgaben_an(datenbank, jetzt=JETZT)
    return datenbank


@pytest.fixture(scope="session")
def _eingerichtete_vorlage(tmp_path_factory: pytest.TempPathFactory) -> pathlib.Path:
    """Eine **einmal** vollstaendig eingerichtete Datenbank als Vorlage.

    Seit Auftrag 28 verlangt `create_app()` eine Datenbank mit Schema, Prompts,
    Konfiguration und Symbolstammdaten (Grundsatz K). Sie je Test neu
    einzurichten hiesse, den ganzen Symbolkatalog zweihundertmal zu
    importieren — since order 49 the catalog of `symbol-taxonomie/` with its
    three schemas and the form check of every symbol.

    Deshalb einmal je Suite und danach **kopiert**: Jeder Test bekommt seine
    eigene Datei und kann darin schreiben, ohne einen anderen zu beeinflussen —
    dieselbe Isolation wie vorher, ohne den Preis.
    """
    ziel = tmp_path_factory.mktemp("vorlage") / "tih.sqlite3"
    with verbinde(ziel) as datenbank:
        migriere(datenbank)
        lege_vorgaben_an(datenbank, jetzt=JETZT)
        speicher = Promptspeicher(datenbank)
        for prompt_id, modul in sorted(MODUL_JE_PROMPT.items()):
            speicher.schreibe_fassung(
                prompt_id=prompt_id,
                modul=modul,
                text=(PROMPTS / f"{prompt_id}.md").read_text(encoding="utf-8"),
                jetzt=JETZT,
            )
        import_catalog(datenbank, TAXONOMIE, now=JETZT)
    return ziel


@pytest.fixture
def eingerichteter_pfad(
    _eingerichtete_vorlage: pathlib.Path, tmp_path: pathlib.Path
) -> pathlib.Path:
    """Eine frische Kopie der eingerichteten Datenbank — je Test eine eigene."""
    ziel = tmp_path / "tih.sqlite3"
    # `copy` and not `copyfile`: it carries the permission bits along. The
    # template is created private (`verbinde()` lays a new file down with 0600),
    # and since order 45 the host refuses a database everybody can read — a copy
    # with the umask's 0644 would not start.
    shutil.copy(_eingerichtete_vorlage, ziel)
    return ziel


@pytest.fixture
def eingerichtete_datenbank(eingerichteter_pfad: pathlib.Path) -> Iterator[Datenbank]:
    """Die geoeffnete Kopie. Fuer Tests, die unmittelbar an ihr arbeiten."""
    with verbinde(eingerichteter_pfad, anlegen=False) as offene:
        yield offene


@pytest.fixture
def id_factory() -> SequenceIdFactory:
    return SequenceIdFactory()


@pytest.fixture
def settings(eingerichteter_pfad: pathlib.Path) -> Settings:
    """Testkonfiguration: enge CORS-Liste, kleine Grenzen, keine Provider.

    **Mit Datenbank.** Seit Auftrag 28 gibt es keine App ohne sie: Prompts,
    Zeitgrenzen, Ratengrenzen und Kostendeckel stehen in der Tabelle
    (Grundsatz K), und ein Host ohne Systemprompt hat nichts, was er tun
    koennte. Wer das Gegenteil pruefen will — den Startabbruch ohne Pfad —,
    baut seine Settings selbst.
    """
    return Settings(
        environment="test",
        db_path=str(eingerichteter_pfad),
        cors_allow_origins=["http://localhost:5173"],
        max_request_bytes=64 * 1024,
        # **Keine Zeitzahlen mehr.** Sie stehen seit Auftrag 28 in der
        # `config`-Tabelle, und `Settings` hat `extra="ignore"`: Ein hier
        # gesetztes `request_timeout_seconds=5.0` waere stillschweigend
        # verschwunden — genau die Art Zeile, die aussieht wie eine Einstellung
        # und keine ist. Wer eine Zeitzahl meint, benutzt `konfiguriere()`.
        log_json=True,
        # Ausdrücklich gesetzt: Ohne konfiguriertes Secret erzeugt der Host
        # ausserhalb von production einen Ersatzwert. Der wäre je Testlauf ein
        # anderer, und kein Test könnte ein gültiges Secret mitschicken.
        agent_secret=SecretStr(TEST_AGENT_SECRET),
    )


@pytest.fixture
def app(settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory) -> Any:
    return create_app(settings, clock=clock, id_factory=id_factory)


@asynccontextmanager
async def run_lifespan(application: Any) -> AsyncIterator[list[str]]:
    """Fährt die App über das echte ASGI-Lifespan-Protokoll hoch und herunter.

    `httpx.ASGITransport` löst Startup und Shutdown nicht aus — ohne diesen
    Helfer würde jeder Test gegen eine nie gestartete App laufen und der
    geordnete Shutdown bliebe ungeprüft. Statt einer Fremdbibliothek werden hier
    die vier Nachrichten des Protokolls direkt ausgetauscht; sie sind Teil der
    ASGI-Spezifikation und damit stabiler als ein Interna-Zugriff.

    Zurück kommt die Liste der empfangenen Ereignisse, damit ein Test beweisen
    kann, dass beide Phasen wirklich gelaufen sind.
    """
    events: list[str] = []
    inbox: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    startup_done: asyncio.Event = asyncio.Event()
    shutdown_done: asyncio.Event = asyncio.Event()

    async def receive() -> dict[str, Any]:
        return await inbox.get()

    async def send(message: dict[str, Any]) -> None:
        events.append(message["type"])
        if message["type"].startswith("lifespan.startup"):
            startup_done.set()
        if message["type"].startswith("lifespan.shutdown"):
            shutdown_done.set()

    scope = {"type": "lifespan", "asgi": {"version": "3.0"}}
    task = asyncio.create_task(application(scope, receive, send))
    await inbox.put({"type": "lifespan.startup"})
    await asyncio.wait_for(startup_done.wait(), timeout=5)
    try:
        yield events
    finally:
        await inbox.put({"type": "lifespan.shutdown"})
        await asyncio.wait_for(shutdown_done.wait(), timeout=5)
        await asyncio.wait_for(task, timeout=5)


@pytest.fixture
async def client(app: Any) -> AsyncIterator[httpx.AsyncClient]:
    """Client mit vollständigem Lebenszyklus: Startup und Shutdown laufen mit.

    Er trägt das Agent-Secret als **Vorgabe**. Das ist eine Bequemlichkeit für
    die Testdateien, die den Agent-Realm fachlich prüfen und nicht seine
    Zugangsgrenze; im Betrieb trägt kein Browser dieses Secret. Die Grenze
    selbst wird in `tests/integration/test_realm_grenze.py` gegen einen Client
    **ohne** Vorgabe geprüft — sonst wäre sie hier unsichtbar mitgeliefert.
    """
    async with run_lifespan(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://host.test", headers=agent_headers()
        ) as instance:
            yield instance
