"""Die gemeinsame Serialisierung beider Realm-Router.

Getrennt von den Routern, damit sie sich **eine** Antwortform teilen, ohne sich
gegenseitig zu importieren: Ein Realm, der den anderen importiert, wäre der
erste Schritt zurück zum gemeinsamen Handler.

Antworten werden bewusst selbst serialisiert statt über `response_model`: So
tragen sie `cache-control: no-store`. Ein Aufgabenmanifest gehört in keinen
Zwischenspeicher — und eine Musterlösung erst recht nicht.
"""

from __future__ import annotations

import json

from fastapi import Response
from starlette.background import BackgroundTask

from app.core.context import get_request_id


def antwort(
    nutzlast: object, status_code: int = 200, *, background: BackgroundTask | None = None
) -> Response:
    """Serialisiert eine Fachantwort ohne Zwischenspeicherung.

    `background` (since order 54): work that runs **after** the answer has been
    sent — Starlette sends start and body first and only then awaits it. One
    route uses it, `POST /api/subexercises/{subexerciseId}/prepare`, so that
    nothing about a solution is read before its answer is out
    (`app/oracle/prepare.py`).
    """
    return Response(
        content=json.dumps(nutzlast, ensure_ascii=False),
        media_type="application/json",
        status_code=status_code,
        headers={"x-request-id": get_request_id(), "cache-control": "no-store"},
        background=background,
    )
