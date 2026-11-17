"""CORS-Allowlist.

Der Host ist der einzige Ort, an dem entschieden wird, welche Herkunft ihn im
Browser aufrufen darf. Eine zu weite Regel fällt im Betrieb nicht auf — sie
funktioniert ja. Deshalb wird hier ausdrücklich auch die **Ablehnung** geprüft.

Die Beispielroute war bis Auftrag 18 `/api/ocr/detect`; sie ist mit dem
OCR-Übersetzerdienst gegangen, und seit Auftrag 21 ist auch der
Welle-A-Platzhalter `/api/oracle/consult` zurückgebaut. Geprüft wird unverändert
die CORS-Grenze des Hosts, jetzt an der Client-Realm-Route. Dass die Antwort
dort `422` ist (der leere Körper erfüllt den Eingabevertrag nicht), ändert daran
nichts — im Gegenteil: es zeigt zusätzlich, dass auch eine Fehlerantwort die
Freigabeheader trägt.

**Was hier ausdrücklich noch nicht geprüft wird:** dass der *Agent-Realm* keine
CORS-Freigabe bekommt. Heute teilen sich beide Router dieselbe
CORS-Middleware — die Trennung ist in Auftrag 21 strukturell (zwei Router),
nicht durchgesetzt. Der Negativnachweis aus Redesign §7.1 gehört zu Auftrag 22.
"""

from __future__ import annotations

import httpx

ERLAUBT = "http://localhost:5173"
FREMD = "https://boeser-nachbar.example"

#: Beispielroute für die Grenze: die Client-Realm-Route von Modul A.
ORACLE_ROUTE = "/api/exercises"


async def test_erlaubte_herkunft_bekommt_die_freigabe(client: httpx.AsyncClient) -> None:
    response = await client.post(
        ORACLE_ROUTE,
        content=b"",
        headers={"origin": ERLAUBT, "content-type": "image/png"},
    )

    assert response.status_code == 422  # validation_failed, die leere Datei
    assert response.headers["access-control-allow-origin"] == ERLAUBT


async def test_fremde_herkunft_bekommt_keine_freigabe(client: httpx.AsyncClient) -> None:
    """Der Browser blockiert die Antwort, weil der Header fehlt.

    Wichtig: Der Request wird serverseitig trotzdem ausgeführt — CORS ist eine
    Browsergrenze, kein Zugangsschutz. Genau deshalb steht in
    `docs/host-gate.md`, dass vor der Link-Demo eine echte Sessionprüfung dazu
    kommen muss.
    """
    response = await client.post(
        ORACLE_ROUTE, json={}, headers={"origin": FREMD}
    )

    assert "access-control-allow-origin" not in response.headers


async def test_preflight_einer_erlaubten_herkunft(client: httpx.AsyncClient) -> None:
    response = await client.request(
        "OPTIONS",
        ORACLE_ROUTE,
        headers={
            "origin": ERLAUBT,
            "access-control-request-method": "POST",
            "access-control-request-headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ERLAUBT
    assert "POST" in response.headers["access-control-allow-methods"]


async def test_preflight_einer_fremden_herkunft(client: httpx.AsyncClient) -> None:
    response = await client.request(
        "OPTIONS",
        ORACLE_ROUTE,
        headers={"origin": FREMD, "access-control-request-method": "POST"},
    )

    assert "access-control-allow-origin" not in response.headers


async def test_request_id_header_ist_fuer_den_browser_lesbar(client: httpx.AsyncClient) -> None:
    """Ohne `expose-headers` könnte der Client seine eigene Request-ID nicht lesen."""
    response = await client.get("/health/live", headers={"origin": ERLAUBT})

    assert "x-request-id" in response.headers["access-control-expose-headers"].lower()


async def test_keine_credentials_ohne_ausdrueckliche_konfiguration(
    client: httpx.AsyncClient,
) -> None:
    """Der Vorgabewert erlaubt keine Cookies — der Host kennt keine Anmeldung."""
    response = await client.get("/health/live", headers={"origin": ERLAUBT})

    assert "access-control-allow-credentials" not in response.headers
