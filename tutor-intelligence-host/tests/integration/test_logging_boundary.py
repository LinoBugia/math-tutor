"""Die Logsgrenze: Metadaten ja, Inhalte nie.

Das ist kein Stilthema. Ein Log mit dem Canvasbild wäre eine dauerhafte Kopie
der Schülerarbeit auf der Platte des Servers — und ein Log mit Providerschlüssel
wäre ein Leck.

Der Nachweis lief bis Auftrag 18 über das OCR-Raster. Er läuft jetzt über das
Canvasbild des Oracle-Eingabevertrags: dieselbe Grenze, derselbe Beweisgang,
anderer Nutzinhalt. Der Rasterpfad wird in
`ocr-translator-service/tests/integration/test_logging_boundary.py` und
`.../tests/ocr/test_logging_safety.py` weiter geprüft.
"""

from __future__ import annotations

import io
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

from app.core.logging import SAFE_FIELDS, SafeJsonFormatter, configure_logging, get_logger
from app.oracle.composition import install_oracle_module
from app.oracle.router_client import UPLOAD_EXERCISE_PATH
from tests.conftest import make_png, run_lifespan
from tests.oracle import builders
from tests.oracle.conftest import make_module


@pytest.fixture
def log_strom() -> io.StringIO:
    """Hängt einen eigenen Handler an die Wurzel und gibt seinen Puffer zurück."""
    strom = io.StringIO()
    handler = logging.StreamHandler(strom)
    handler.setFormatter(SafeJsonFormatter())
    wurzel = logging.getLogger()
    wurzel.addHandler(handler)
    try:
        yield strom
    finally:
        wurzel.removeHandler(handler)


@pytest.fixture
async def oracle_client(
    settings: Any, clock: Any, id_factory: Any
) -> AsyncIterator[httpx.AsyncClient]:
    """Eine App mit skriptgesteuertem Provider — der Erfassungspfad läuft wirklich durch.

    Ohne echten Durchlauf gäbe es keine Fachlogzeile zu prüfen, und der Nachweis
    „Inhalt überquert die Prozessgrenze, nicht die Logzeile" wäre wertlos: er
    bewiese nur, dass nichts passiert ist.
    """
    from app.main import create_app

    app = create_app(settings, clock=clock, id_factory=id_factory)
    provider = builders.ScriptedProvider(builders.aufgaben_output())
    install_oracle_module(
        app,
        make_module(settings, provider, id_factory, app.state.datenbank),
    )
    async with run_lifespan(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://host.test") as instance:
            instance.tutor_app = app  # type: ignore[attr-defined]
            yield instance


async def _erfasse(client: httpx.AsyncClient, inhalt: bytes | None = None) -> httpx.Response:
    """Ein echter Lauf ueber die neue A-Route — Datei als Rohkoerper."""
    return await client.post(
        UPLOAD_EXERCISE_PATH,
        content=inhalt if inhalt is not None else make_png(16, 8),
        headers={"content-type": "image/png"},
        params={"filename": "blatt.png"},
    )


async def test_anfrage_hinterlaesst_kein_bild_im_log(
    oracle_client: httpx.AsyncClient, log_strom: io.StringIO
) -> None:
    """Der Pflichtnachweis: das Bild überquert die Prozessgrenze, nicht die Logzeile."""
    import base64

    rohbytes = make_png(16, 8)
    bild = base64.b64encode(rohbytes).decode("ascii")
    antwort = await _erfasse(oracle_client, rohbytes)

    assert antwort.status_code == 201  # Der Pfad ist wirklich gelaufen.
    inhalt = log_strom.getvalue()
    assert inhalt  # Es wurde ueberhaupt geloggt.
    assert bild not in inhalt
    assert bild[:32] not in inhalt
    assert "base64" not in inhalt.lower()


async def test_log_enthaelt_die_erwarteten_metadaten(
    oracle_client: httpx.AsyncClient, log_strom: io.StringIO
) -> None:
    """Ohne Route, Status, Dauer und ID wäre das Log für den Betrieb wertlos."""
    await _erfasse(oracle_client)

    zeilen = [json.loads(zeile) for zeile in log_strom.getvalue().splitlines() if zeile.strip()]
    http_zeile = next(zeile for zeile in zeilen if zeile.get("event") == "http_request")

    assert http_zeile["path"] == UPLOAD_EXERCISE_PATH
    assert http_zeile["method"] == "POST"
    assert http_zeile["status"] == 201
    assert isinstance(http_zeile["duration_ms"], float)
    assert http_zeile["request_id"]


async def test_query_string_landet_nicht_im_log(
    client: httpx.AsyncClient, log_strom: io.StringIO
) -> None:
    """Ein Query kann Fremddaten tragen; geloggt wird nur der Pfad.

    Der Test hat beim ersten Lauf ein echtes Leck gezeigt — allerdings aus
    `httpx`, das jede Anfrage samt voller URL auf INFO schreibt. Fremdlogger
    schreiben in den Meldungstext und laufen damit an der Allowlist vorbei.
    `configure_logging()` schaltet sie deshalb stumm; hier wird beides geprueft.
    """
    await client.get("/health/live?token=geheim-123&frage=was-steht-da")

    inhalt = log_strom.getvalue()
    assert "geheim-123" not in inhalt
    assert "was-steht-da" not in inhalt
    assert logging.getLogger("httpx").level >= logging.WARNING


def test_unbekannte_felder_werden_aus_dem_log_gefiltert(log_strom: io.StringIO) -> None:
    """Die Allowlist ist die eigentliche Grenze, nicht die Disziplin des Aufrufers.

    Ein versehentliches `extra={"base64": ...}` erscheint nicht im Log, weil das
    Feld unbekannt ist. Ohne diese Regel hinge die Datenschutzgrenze daran, dass
    jede künftige Logzeile in Welle B es richtig macht.
    """
    logger = get_logger("tih.test")
    logger.warning(
        "versehen",
        extra={
            "request_id": "req-1",
            "base64": "AAAABBBBCCCC",
            "prompt": "Loese die Aufgabe",
            "api_key": "sk-geheim",
        },
    )

    zeile = json.loads(log_strom.getvalue().splitlines()[-1])
    assert zeile["request_id"] == "req-1"
    assert "base64" not in zeile
    assert "prompt" not in zeile
    assert "api_key" not in zeile
    assert "sk-geheim" not in json.dumps(zeile)


def test_stacktrace_wird_auf_den_ausnahmetyp_reduziert(log_strom: io.StringIO) -> None:
    """Ein Stacktrace zitiert Variablenwerte — also auch Nutzdaten."""
    logger = get_logger("tih.test")
    try:
        raise ValueError("geheimer-wert-xyz")
    except ValueError:
        logger.exception("fehlgeschlagen", extra={"request_id": "req-2"})

    inhalt = log_strom.getvalue()
    zeile = json.loads(inhalt.splitlines()[-1])
    assert zeile["exception_type"] == "ValueError"
    assert "geheimer-wert-xyz" not in inhalt
    assert "Traceback" not in inhalt


def test_allowlist_enthaelt_keine_inhaltsfelder() -> None:
    """Eine Erweiterung der Liste um ein Inhaltsfeld soll hier auffallen."""
    verboten = {"base64", "raster", "image", "prompt", "message_text", "canvas", "api_key", "token"}

    assert not (SAFE_FIELDS & verboten)


def test_logging_konfiguration_ist_wiederholbar() -> None:
    """Die App-Factory läuft in Tests mehrfach; doppelte Handler wären doppelte Zeilen."""
    configure_logging("INFO", as_json=True)
    nach_erstem = len(logging.getLogger().handlers)
    configure_logging("INFO", as_json=True)

    assert len(logging.getLogger().handlers) == nach_erstem
