"""Request-ID: erzeugen, übernehmen und im Zweifel verwerfen."""

from __future__ import annotations

import httpx

from app.core.context import MAX_REQUEST_ID_LENGTH, sanitize_request_id


async def test_host_erzeugt_eine_id_wenn_keine_kommt(client: httpx.AsyncClient) -> None:
    response = await client.get("/health/live")

    assert response.headers["x-request-id"].startswith("req_")


async def test_fremde_id_wird_uebernommen(client: httpx.AsyncClient) -> None:
    """Damit sich ein Vorgang über Client, Host und Log hinweg zuordnen lässt."""
    response = await client.get("/health/live", headers={"x-request-id": "client-abc-123"})

    assert response.headers["x-request-id"] == "client-abc-123"


async def test_id_steht_auch_in_der_fehlerantwort(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/gibt-es-nicht", headers={"x-request-id": "client-xyz"})

    assert response.headers["x-request-id"] == "client-xyz"
    assert response.json()["error"]["request_id"] == "client-xyz"


async def test_zwei_anfragen_bekommen_verschiedene_ids(client: httpx.AsyncClient) -> None:
    erste = await client.get("/health/live")
    zweite = await client.get("/health/live")

    assert erste.headers["x-request-id"] != zweite.headers["x-request-id"]


async def test_vergiftete_id_wird_ersetzt(client: httpx.AsyncClient) -> None:
    """Eine übernommene ID ist Fremdeingabe und landet in jeder Logzeile.

    Ohne Prüfung könnte ein Aufrufer mit einem Zeilenumbruch eigene Logzeilen
    erfinden (Log-Injection) — hier über einen gefälschten Fehlereintrag.
    """
    boese = "abc\ndef"
    response = await client.get("/health/live", headers={"x-request-id": boese})

    assert response.headers["x-request-id"].startswith("req_")
    assert "\n" not in response.headers["x-request-id"]


def test_pruefung_der_id_im_einzelnen() -> None:
    assert sanitize_request_id("client-abc.123:xy_Z") == "client-abc.123:xy_Z"
    assert sanitize_request_id("  getrimmt  ") == "getrimmt"
    assert sanitize_request_id(None) is None
    assert sanitize_request_id("") is None
    assert sanitize_request_id("mit leerzeichen") is None
    assert sanitize_request_id("semikolon;wert") is None
    assert sanitize_request_id("a" * (MAX_REQUEST_ID_LENGTH + 1)) is None
    assert sanitize_request_id("a" * MAX_REQUEST_ID_LENGTH) is not None
