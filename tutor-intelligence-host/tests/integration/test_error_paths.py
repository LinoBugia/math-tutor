"""Fehlerpfade über die echte HTTP-Grenze.

Jeder Test prüft zwei Dinge: den vereinbarten Code **und** dass nichts
durchsickert, was nicht in eine Antwort gehört.

Die Beispielroute war bis Auftrag 18 `/api/ocr/detect`. Sie ist mit dem
OCR-Übersetzerdienst gegangen; geprüft wird unverändert die **Fehlergrenze des
Hosts**, jetzt an den Oracle-Routen. Seit Auftrag 21 ist das durchgehend
`POST /api/oracle/exercise` — die Welle-A-Platzhalterroute `/api/oracle/consult`
ist zurückgebaut, und `provider_not_configured` entsteht jetzt dort, wo ein
echter Providerlauf beginnen würde.

Zwei Codes hatten nur dort einen erzeugenden Pfad, weil die OCR-Route ihren Body
selbst las und ihren Medientyp selbst prüfte: `malformed_body` (400) und
`unsupported_media_type` (415). Im Host lehnt stattdessen FastAPIs Bindung ab —
mit `validation_failed` (422) und derselben Zusicherung, dass kein Ausschnitt des
Bodys zurückkommt. Beide Codes bleiben Teil des geschlossenen Fehlervertrags
(`tests/contract/test_error_envelope.py`); ihr HTTP-Nachweis liegt jetzt in
`ocr-translator-service/tests/integration/test_error_paths.py`.
"""

from __future__ import annotations

import pathlib
from collections.abc import AsyncIterator

import httpx
import pytest

from app.core.config import Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import create_app
from app.oracle.router_client import UPLOAD_EXERCISE_PATH
from tests.conftest import konfiguriere, make_png, run_lifespan

#: Was in keiner Fehlerantwort stehen darf.
VERBOTEN = ("Traceback", "File \"", "app/oracle", "site-packages", "geheim")


def test_die_verbotsliste_hat_genau_ihre_fuenf_eintraege() -> None:
    """Geleert liefe jede Leckpruefung unten ueber nichts und bliebe gruen."""
    assert len(VERBOTEN) == 5


def pruefe_umschlag(payload: dict, code: str) -> None:
    """Gemeinsame Zusicherung für jede Fehlerantwort."""
    assert set(payload) == {"error"}
    assert payload["error"]["code"] == code
    assert payload["error"]["request_id"]
    assert isinstance(payload["error"]["retryable"], bool)


async def test_unbekannte_route(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/gibt-es-nicht")

    assert response.status_code == 404
    pruefe_umschlag(response.json(), "not_found")


async def test_falsche_methode(client: httpx.AsyncClient) -> None:
    response = await client.get(UPLOAD_EXERCISE_PATH)

    assert response.status_code == 405
    pruefe_umschlag(response.json(), "method_not_allowed")


async def test_falscher_medientyp(client: httpx.AsyncClient) -> None:
    """Ein Medientyp ausserhalb der Allowlist wird abgewiesen — und nicht zitiert.

    Bis Auftrag 28 prueften die beiden Tests davor einen JSON-Vertragskoerper.
    Der Eingang ist jetzt der **rohe Koerper** einer Datei
    (`app/oracle/router_client.py`): Es gibt kein JSON mehr, das kaputt sein
    koennte, und die Ablehnung haengt am `content-type` und an der Signatur des
    Inhalts.
    """
    response = await client.post(
        UPLOAD_EXERCISE_PATH,
        content=b"contract=ai-math-tutor-oracle-input",
        headers={"content-type": "application/x-www-form-urlencoded"},
    )

    assert response.status_code == 422
    pruefe_umschlag(response.json(), "validation_failed")
    assert "ai-math-tutor-oracle-input" not in response.text


async def test_der_inhalt_wird_in_der_fehlerantwort_nicht_zitiert(
    client: httpx.AsyncClient,
) -> None:
    """Ein Aufgabenblatt gehoert nicht in eine Fehlermeldung."""
    inhalt = b"%PDF-1.4 GEHEIMER-AUFGABENTEXT-XYZ"
    response = await client.post(
        UPLOAD_EXERCISE_PATH,
        content=inhalt,
        headers={"content-type": "application/pdf"},
    )

    assert response.status_code == 422
    pruefe_umschlag(response.json(), "validation_failed")
    assert "GEHEIMER-AUFGABENTEXT-XYZ" not in response.text


async def test_zu_grosser_body_mit_angekuendigter_groesse(client: httpx.AsyncClient) -> None:
    """Die Grenze greift vor dem Parsen — nicht danach."""
    response = await client.post(
        UPLOAD_EXERCISE_PATH,
        content=b"%PDF-" + b"A" * (70 * 1024),
        headers={"content-type": "application/pdf"},
    )

    assert response.status_code == 413
    pruefe_umschlag(response.json(), "payload_too_large")
    assert response.json()["error"]["retryable"] is False


async def test_zu_grosser_body_ohne_angekuendigte_groesse(client: httpx.AsyncClient) -> None:
    """Chunked Upload: ohne `content-length` zählt die Middleware selbst mit.

    Ohne diesen zweiten Weg könnte ein Aufrufer die Grenze umgehen, indem er den
    Header einfach wegläßt.
    """

    async def strom() -> AsyncIterator[bytes]:
        yield b"%PDF-1.4"
        for _ in range(10):
            yield b"A" * 16 * 1024

    response = await client.post(
        UPLOAD_EXERCISE_PATH,
        content=strom(),
        headers={"content-type": "application/pdf"},
    )

    assert response.status_code == 413
    pruefe_umschlag(response.json(), "payload_too_large")


async def test_nicht_konfigurierter_provider_liefert_einen_ehrlichen_fehler(
    settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
) -> None:
    """Fehlender Provider → ehrlicher Fehler, keine leere Erfolgsantwort.

    Eine erfundene oder leere Erfolgsantwort wäre schlimmer als ein Fehler: der
    Aufrufer hielte die Anfrage für beantwortet und stellte sie nie erneut.
    `retryable` ist hier bewusst `False` — ein Wiederholen hilft nicht, solange
    kein Provider konfiguriert ist.
    """
    app = create_app(settings, clock=clock, id_factory=id_factory)
    async with run_lifespan(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://host.test") as client:
            response = await client.post(
                UPLOAD_EXERCISE_PATH,
                content=make_png(8, 4),
                headers={"content-type": "image/png"},
            )

    assert response.status_code == 503
    pruefe_umschlag(response.json(), "provider_not_configured")
    assert response.json()["error"]["retryable"] is False


async def test_zeitlimit_liefert_504_ohne_haengende_verbindung(
    settings: Settings,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    eingerichteter_pfad: pathlib.Path,
) -> None:
    """Der Host wartet niemals unbegrenzt (TASK.md §5D)."""
    import asyncio

    # Beide Schichten massstabsgetreu: Seit Auftrag 25a prueft der Start die
    # Ordnung Providerbudget < Routengrenze. Eine Routengrenze von 0,05 s gegen
    # ein Providerbudget von 2 s waere genau der Zustand aus Befund B-3.
    #
    # Die Zahlen kommen seit Auftrag 28 aus der `config`-Tabelle und nicht mehr
    # aus `Settings` — `settings.model_copy()` erreicht sie nicht mehr. The two
    # wait rows were set here to sit above the route limit, as the long poll's
    # chain demanded; since modules B and C were removed the ladder does not read
    # them, and their sum has an order of its own (30 to 300 s), which the
    # defaults keep.
    konfiguriere(
        eingerichteter_pfad,
        request_timeout_seconds=0.05,
        oracle__timeout_seconds=0.01,
    )
    app = create_app(settings, clock=clock, id_factory=id_factory)

    @app.get("/test/haengt")
    async def haengt() -> dict[str, str]:
        await asyncio.sleep(5)
        return {"nie": "erreicht"}

    async with run_lifespan(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://host.test") as client:
            response = await client.get("/test/haengt")

    assert response.status_code == 504
    pruefe_umschlag(response.json(), "request_timeout")
    assert response.json()["error"]["retryable"] is True


async def test_interner_fehler_zeigt_weder_stacktrace_noch_nutzdaten(
    settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
) -> None:
    """Der Pflichtnachweis aus TASK.md §10.9."""
    app = create_app(settings, clock=clock, id_factory=id_factory)
    home = str(pathlib.Path.home())

    @app.get("/test/kaputt")
    async def kaputt() -> dict[str, str]:
        raise ValueError(f"geheimer-schluessel-abc123 und {home}/pfad")

    async with run_lifespan(app):
        # `raise_app_exceptions=False` bildet den Betrieb ab: Starlettes
        # ServerErrorMiddleware sendet die 500-Antwort und wirft die Ausnahme
        # danach weiter, damit der Server sie protokollieren kann. Uvicorn faengt
        # sie dort ab; der Testtransport wuerde sie sonst in den Test tragen und
        # genau die Antwort verdecken, die hier geprueft wird.
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://host.test"
        ) as client:
            response = await client.get("/test/kaputt")

    assert response.status_code == 500
    pruefe_umschlag(response.json(), "internal_error")
    assert "geheimer-schluessel-abc123" not in response.text
    assert home not in response.text
    for verboten in VERBOTEN:
        assert verboten not in response.text


@pytest.mark.parametrize(
    ("pfad", "methode"),
    [(UPLOAD_EXERCISE_PATH, "POST"), ("/health/ready", "GET"), ("/api/gibt-es-nicht", "GET")],
)
async def test_jede_antwort_traegt_die_request_id_im_header(
    client: httpx.AsyncClient, pfad: str, methode: str
) -> None:
    response = await client.request(methode, pfad, content=b"" if methode == "POST" else None)

    assert response.headers.get("x-request-id")
