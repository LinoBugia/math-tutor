"""OpenAPI als prüfbarer Bestandteil (TASK.md §9).

Der Snapshot enthält bewusst **nicht** das gesamte Dokument, sondern seine
Vertragsfläche: Routen, Komponentennamen und die vollständigen Schemata der
Verträge. Ein vollständiger Abzug würde bei jedem FastAPI-Update brechen, ohne
dass sich am Vertrag etwas geändert hätte — ein Test, der aus dem falschen Grund
rot wird, wird bald ignoriert.

Neu erzeugen nach einer bewussten Vertragsänderung:

    TIH_UPDATE_SNAPSHOT=1 uv run pytest tests/contract/test_openapi_snapshot.py

Seit Auftrag 18 prüfen die OCR-Fälle dieser Datei im Schwesterbaum weiter
(`ocr-translator-service/tests/contract/test_openapi_ocr.py`). Was hier steht,
ist die **allgemeine** Eigenschaft: die Fläche entspricht dem Snapshot, der
Fehlerumschlag ist dokumentiert, die Namen auf der Leitung sind camelCase, und
die Doku ist in production aus.

Mit Auftrag 21 sind die echten Oracle-Routen **dokumentiert**. Bis dahin trugen
sie `include_in_schema=False`, weil der Snapshot als gesperrte Fixture galt und
eine sichtbare neue Route ihn gebrochen hätte. Mit dem Rückbau von `analyze` und
`consult` fällt dieser Grund weg: Der Snapshot wurde in diesem Auftrag **genau
einmal** neu erzeugt, und der Diff steht im Abschlussbericht.
"""

from __future__ import annotations

import json
import os
import pathlib
from typing import Any

import httpx

from app.oracle.aufgabe import AufgabeAnsicht
from app.oracle.save_solution import SaveSolutionRequest, SaveSolutionResponse

SNAPSHOT = pathlib.Path(__file__).parent.parent / "fixtures" / "openapi_surface.json"

#: Schemata, deren genaue Form Teil des Vertrags ist.
#:
#: Geleert waere `vertragsflaeche()` weiterhin gruen und der Snapshot enthielte
#: unter `vertragsschemata` nur noch ein leeres Objekt — die eigentliche
#: Formzusage waere fort. `test_es_gibt_genau_zwei_vertragsschemata` haelt das.
VERTRAGSSCHEMATA = ("ErrorEnvelope", "ErrorBody")


def vertragsflaeche(dokument: dict[str, Any]) -> dict[str, Any]:
    """Reduziert das Dokument auf das, was ein Client wissen muss."""
    routen = sorted(
        f"{methode.upper()} {pfad}"
        for pfad, operationen in dokument["paths"].items()
        for methode in operationen
    )
    schemata = dokument.get("components", {}).get("schemas", {})
    return {
        "openapi": dokument["openapi"],
        "error_contract": dokument["x-error-contract"],
        "routen": routen,
        "komponenten": sorted(schemata),
        "vertragsschemata": {name: schemata[name] for name in VERTRAGSSCHEMATA if name in schemata},
    }


def test_es_gibt_genau_zwei_vertragsschemata() -> None:
    """Ohne diese Zeile waere die Formzusage ueber einer leeren Menge gruen."""
    assert len(VERTRAGSSCHEMATA) == 2


async def test_openapi_flaeche_entspricht_dem_snapshot(client: httpx.AsyncClient) -> None:
    response = await client.get("/openapi.json")
    assert response.status_code == 200

    aktuell = vertragsflaeche(response.json())

    if os.environ.get("TIH_UPDATE_SNAPSHOT"):
        SNAPSHOT.write_text(
            json.dumps(aktuell, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    erwartet = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert aktuell == erwartet


def test_feldnamen_der_vertraege_sind_camelcase() -> None:
    """Auf der Leitung stehen die camelCase-Namen, nicht die Python-Namen.

    Bis Auftrag 18 stand dieser Nachweis am OCR-Schema, danach an den beiden
    Sitzungsmodellen. **Seit Auftrag 30 gibt es keine Sitzung mehr**
    (Redesign §9.1); geprueft wird deshalb an den Vertraegen, die es gibt — je
    einer aus beiden Realms. Since the cut of modules B and C the agent realm's
    is the oracle sub-agent's save (until then module C's reconsult).

    Über die echte HTTP-Grenze ist dieselbe Regel in
    `tests/oracle/test_routes.py::test_camelcase_auf_der_leitung` belegt, und
    zwar fuer beide Realms getrennt.
    """
    ansicht = AufgabeAnsicht.model_json_schema(by_alias=True)["properties"]
    anfrage = SaveSolutionRequest.model_json_schema(by_alias=True)["properties"]
    antwort = SaveSolutionResponse.model_json_schema(by_alias=True)["properties"]

    assert {"exerciseId", "sourceFile", "createdAt"} <= set(ansicht)
    assert "exercise_id" not in ansicht
    assert {"subexerciseId", "solutionMd", "subConversationId"} <= set(anfrage)
    assert "subexercise_id" not in anfrage
    assert {"subexerciseId", "status"} <= set(antwort)
    assert "subexercise_id" not in antwort


async def test_fehlerumschlag_ist_dokumentiert(client: httpx.AsyncClient) -> None:
    """Ein Client soll die Fehlerform aus dem Schema lesen können, nicht raten.

    Bis Auftrag 18 stand der Nachweis an `/api/ocr/detect`, weil diese Route die
    meisten Fehlercodes dokumentierte. Er steht seither an der Route von Modul A
    — seit Auftrag 28 heisst die `POST /api/exercises`.
    """
    dokument = (await client.get("/openapi.json")).json()
    antworten = dokument["paths"]["/api/exercises"]["post"]["responses"]

    assert {"413", "422", "503"} <= set(antworten)
    assert antworten["503"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "ErrorEnvelope"
    )
    schema = dokument["components"]["schemas"]["ErrorBody"]
    assert set(schema["properties"]) == {"code", "message", "request_id", "retryable", "details"}


async def test_jede_422_antwort_ist_der_hostumschlag(client: httpx.AsyncClient) -> None:
    """Das Schema darf keine Antwortform behaupten, die der Host nie sendet.

    FastAPI trägt an jeder Route mit Bindung sein eigenes `HTTPValidationError`
    ein. Der Host beantwortet aber **jede** Validierungsablehnung über den
    Handler der App-Factory, also mit `ErrorEnvelope`. Ohne diese Prüfung
    stünde im Dokument eine Form, gegen die ein Client vergeblich programmiert.
    """
    dokument = (await client.get("/openapi.json")).json()

    for pfad, operationen in dokument["paths"].items():
        for methode, operation in operationen.items():
            antwort = operation.get("responses", {}).get("422")
            if antwort is None:
                continue
            schema = antwort["content"]["application/json"]["schema"]
            assert schema["$ref"].endswith("ErrorEnvelope"), f"{methode.upper()} {pfad}"

    assert "HTTPValidationError" not in dokument.get("components", {}).get("schemas", {})


async def test_doku_ist_im_produktionsmodus_aus(
    eingerichteter_pfad: pathlib.Path,
) -> None:
    """`/docs` und `/openapi.json` gehören nicht auf einen öffentlichen Host."""
    from pydantic import SecretStr

    from app.core.config import Settings
    from app.main import create_app
    from tests.conftest import TEST_AGENT_SECRET

    produktion = create_app(
        Settings(
            environment="production",
            db_path=str(eingerichteter_pfad),
            cors_allow_origins=["https://tutor.example"],
            log_level="INFO",
            # Seit Auftrag 22 bricht production ohne Agent-Secret ab. Hier geht
            # es um die Doku, nicht um die Auth — also wird sie erfuellt.
            agent_secret=SecretStr(TEST_AGENT_SECRET),
        )
    )
    pfade = {getattr(route, "path", "") for route in produktion.routes}

    assert "/docs" not in pfade
    assert "/openapi.json" not in pfade
