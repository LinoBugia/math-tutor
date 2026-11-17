"""Die HTTP-Grenze beider Realms.

Geprüft wird der Weg über echtes ASGI: Bindung, Fehlerumschlag, Header, Status
und die Zustände von Regel Z. Der Provider bleibt skriptgesteuert — es geht hier
um Transport, nicht um Mathematik.

Die Invariante S hat eine eigene Datei (`test_invariante_s.py`), weil sie nicht
über Feldnamen, sondern über den serialisierten Antwortkörper geprüft wird.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import create_app
from app.oracle.composition import ORACLE_STATE_KEY, install_oracle_module
from app.oracle.router_agent import ORACLE_RECONSULT_PATH, ORACLE_SOLUTION_PATH
from app.oracle.router_client import EXERCISE_PATH, UPLOAD_EXERCISE_PATH
from tests.conftest import agent_headers, make_png, run_lifespan
from tests.oracle import builders
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import make_module


@pytest.fixture
def provider() -> RoutedProvider:
    """Antwortet je Modul, weil in diesen Tests alle drei über denselben Port laufen."""
    return RoutedProvider()


@pytest.fixture
async def oracle_client(
    settings: Settings,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    provider: RoutedProvider,
) -> AsyncIterator[httpx.AsyncClient]:
    """Eine App, deren Oracle-Modul einen skriptgesteuerten Provider benutzt."""
    app = create_app(settings, clock=clock, id_factory=id_factory)
    install_oracle_module(
        app,
        make_module(settings, provider, id_factory, app.state.datenbank),
    )
    async with run_lifespan(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://host.test", headers=agent_headers()
        ) as client:
            client.tutor_app = app  # type: ignore[attr-defined]
            yield client


async def lade_hoch(client: httpx.AsyncClient, **overrides: Any) -> dict[str, Any]:
    """Ein A-Lauf ueber die neue Route. Datei als Rohkoerper, kein JSON."""
    argumente: dict[str, Any] = {
        "content": make_png(16, 8),
        "headers": {"content-type": "image/png"},
        "params": {"filename": "blatt.png"},
    }
    argumente.update(overrides)
    antwort = await client.post(UPLOAD_EXERCISE_PATH, **argumente)
    assert antwort.status_code == 201, antwort.text
    koerper: dict[str, Any] = antwort.json()
    return koerper


def lege_teilaufgabe_an(client: httpx.AsyncClient, **overrides: Any) -> str:
    """Eine Teilaufgabe in der Datenbank der laufenden App — die Lage von Modul B."""
    app: Any = client.tutor_app  # type: ignore[attr-defined]
    teil = builders.lege_teilaufgabe_an(app.state.datenbank, **overrides)
    kennung: str = teil.id
    return kennung


def loesungspfad(subexercise_id: str) -> str:
    return ORACLE_SOLUTION_PATH.format(subexerciseId=subexercise_id)


def lege_loesung_an(client: httpx.AsyncClient, **overrides: Any) -> Any:
    """Eine fertige Referenzloesung — die Ausgangslage von Modul C.

    Bis Auftrag 30 lag sie im Payload-Repository einer Oracle-Sitzung; seit
    Auftrag 30 ist sie eine Zeile in `solutions`, und Modul C liest genau die,
    die auch `GET /get-solution` liefert. Ein zweiter Speicher fuer dieselbe
    Sache gibt es nicht mehr.
    """
    app: Any = client.tutor_app  # type: ignore[attr-defined]
    return builders.lege_loesung_an(app.state.datenbank, **overrides)


class TestUploadRoute:
    """Modul A, Client-Realm: `POST /api/exercises`."""

    async def test_erfolgreiche_erfassung(self, oracle_client: httpx.AsyncClient) -> None:
        koerper = await lade_hoch(oracle_client)

        assert koerper["contract"] == "ai-math-tutor-exercise@v1"
        assert koerper["exerciseId"].startswith("ex_")
        assert koerper["sourceFile"] == "blatt.png"
        assert len(koerper["subexercises"]) == 1
        assert koerper["subexercises"][0]["ordinal"] == 1

    async def test_die_teilaufgabe_traegt_ihren_text_und_ihre_klassen(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """Das ist die Einheit, die Auftrag 29 spaeter adressiert."""
        koerper = await lade_hoch(oracle_client)
        teil = koerper["subexercises"][0]

        assert teil["subexerciseId"].startswith("sub_")
        assert teil["label"] == "1a"
        assert "Loese" in teil["subexerciseMd"]
        assert "stufe-mittelstufe" in teil["symbolClasses"]

    async def test_antwort_wird_nicht_zwischengespeichert(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """Eine Aufgabe gehoert in keinen Cache."""
        antwort = await oracle_client.post(
            UPLOAD_EXERCISE_PATH,
            content=make_png(16, 8),
            headers={"content-type": "image/png"},
        )

        assert antwort.status_code == 201
        assert antwort.headers["cache-control"] == "no-store"
        assert antwort.headers["x-request-id"]

    async def test_camelcase_auf_der_leitung(self, oracle_client: httpx.AsyncClient) -> None:
        koerper = await lade_hoch(oracle_client)

        assert "exerciseId" in koerper
        assert "sourceFile" in koerper
        assert "subexercises" in koerper
        assert "exercise_id" not in koerper
        assert "subexercise_md" not in koerper["subexercises"][0]

    async def test_ein_unbekannter_medientyp_ergibt_422(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        antwort = await oracle_client.post(
            UPLOAD_EXERCISE_PATH,
            content=b"GIF89a",
            headers={"content-type": "image/gif"},
        )

        assert antwort.status_code == 422
        assert antwort.json()["error"]["details"]["reason"] == "medientyp_nicht_zugelassen"

    async def test_ein_inhalt_der_nicht_zum_medientyp_passt_ergibt_422(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """Ein PDF unter `image/png` waere sonst ein 400 des Anbieters."""
        antwort = await oracle_client.post(
            UPLOAD_EXERCISE_PATH,
            content=b"%PDF-1.4",
            headers={"content-type": "image/png"},
        )

        assert antwort.status_code == 422
        reason = antwort.json()["error"]["details"]["reason"]
        assert reason == "inhalt_passt_nicht_zum_medientyp"

    async def test_ein_leerer_koerper_ergibt_422(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        antwort = await oracle_client.post(
            UPLOAD_EXERCISE_PATH,
            content=b"",
            headers={"content-type": "image/png"},
        )

        assert antwort.status_code == 422
        assert antwort.json()["error"]["details"]["reason"] == "datei_leer"


class TestExerciseAnsichtRoute:
    """`GET /api/exercises/{id}` — Aufgabe samt Teilaufgaben, nie eine Loesung."""

    async def test_die_angelegte_aufgabe_ist_abrufbar(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        angelegt = await lade_hoch(oracle_client)

        antwort = await oracle_client.get(
            EXERCISE_PATH.format(exerciseId=angelegt["exerciseId"])
        )

        assert antwort.status_code == 200
        assert antwort.json() == angelegt
        assert antwort.headers["cache-control"] == "no-store"

    async def test_eine_unbekannte_kennung_ergibt_404(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        antwort = await oracle_client.get(EXERCISE_PATH.format(exerciseId="ex_gibt-es-nicht"))

        assert antwort.status_code == 404
        assert antwort.json()["error"]["code"] == "not_found"


class TestSolutionRoute:
    """Modul B, die eine Stelle mit Loesungsinhalt — Agent-Realm.

    Bis Auftrag 29 standen hier zwei weitere Klassen: `TestSolveStartRoute` und
    `TestStatusRoute` fuer die beiden Client-Routen von Modul B. Beide sind mit
    dem Sitzungsmodell entfallen (§7); der Solve entsteht aus der Frage des
    Agenten, und einen Fortschritt ueber einer Loesung gibt es nicht.
    """

    async def test_loesung_wird_geliefert(self, oracle_client: httpx.AsyncClient) -> None:
        teil = lege_teilaufgabe_an(oracle_client)

        antwort = await oracle_client.get(loesungspfad(teil))

        assert antwort.status_code == 200
        koerper = antwort.json()
        assert koerper["status"] == "ready"
        assert koerper["subexerciseId"] == teil
        assert koerper["solutionMd"].startswith("## Final answer")
        assert antwort.headers["cache-control"] == "no-store"

    async def test_die_antwort_traegt_genau_die_minimalfelder(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """Die Minimalregel, als Gleichheit festgehalten (§5).

        Kein `contract`, kein `provider`, kein `model`, keine `promptVersion`,
        kein `solutionJson`, keine `version`. Jedes zusaetzliche Feld landet im
        Kontext des Gespraechsagenten und verdraengt dort Didaktik.

        **Gleichheit und nicht Teilmenge:** Ein spaeter hinzugefuegtes Feld faellt
        hier auf, ohne dass jemand daran denken muss.
        """
        teil = lege_teilaufgabe_an(oracle_client)

        koerper = (await oracle_client.get(loesungspfad(teil))).json()

        assert set(koerper) == {"subexerciseId", "status", "solutionMd"}

    async def test_camelcase_auf_der_leitung(self, oracle_client: httpx.AsyncClient) -> None:
        teil = lege_teilaufgabe_an(oracle_client)

        koerper = (await oracle_client.get(loesungspfad(teil))).json()

        assert "solutionMd" in koerper
        assert "solution_md" not in koerper
        assert "subexerciseId" in koerper

    async def test_eine_unbekannte_teilaufgabe_bleibt_ein_transportfehler(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """Regel Z gilt für fachliche Zustände, nicht für kaputte Anfragen."""
        antwort = await oracle_client.get(loesungspfad("sub_gibt-es-nicht"))

        assert antwort.status_code == 404
        assert antwort.json()["error"]["details"]["reason"] == "no_subexercise"

    async def test_eine_zu_lange_kennung_ergibt_422(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """Die Grenze steht im Vertrag, nicht erst im Dienst."""
        antwort = await oracle_client.get(loesungspfad("s" * 500))

        assert antwort.status_code == 422
        assert antwort.json()["error"]["code"] == "validation_failed"

    async def test_die_blockierte_teilaufgabe_meldet_ihre_unklarheit(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """Der dritte Zustand, ueber die echte Route."""
        teil = lege_teilaufgabe_an(
            oracle_client,
            teilaufgabe_id="sub_unklar",
            aufgabe_id="ex_unklar",
            ambiguity="Der Exponent ist nicht lesbar.",
        )

        koerper = (await oracle_client.get(loesungspfad(teil))).json()

        assert set(koerper) == {"subexerciseId", "status", "ambiguity"}
        assert koerper["status"] == "blocked"
        assert koerper["ambiguity"] == "Der Exponent ist nicht lesbar."


class TestReconsultRoute:
    """Modul C, Agent-Realm: `POST /reconsult`."""

    async def test_eine_rueckfrage_ohne_aenderung_traegt_nur_die_antwort(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """**Der haeufige Fall** — und der Nachweis der Minimalregel.

        Ohne Aenderung **fehlt** `solutionUpdate` im Koerper. Nicht `null`,
        nicht leer: Es ist nicht da (Redesign §7).
        """
        lege_teilaufgabe_an(oracle_client)
        lege_loesung_an(oracle_client)

        antwort = await oracle_client.post(
            ORACLE_RECONSULT_PATH, json=builders.rueckfrage_request_payload()
        )

        assert antwort.status_code == 200, antwort.text
        koerper = antwort.json()
        assert koerper["status"] == "answered"
        assert koerper["response"]
        assert "solutionUpdate" not in koerper
        assert set(koerper) == {"subexerciseId", "status", "response"}

    async def test_eine_rueckfrage_mit_aenderung_traegt_die_neue_loesung(
        self, oracle_client: httpx.AsyncClient, provider: RoutedProvider
    ) -> None:
        lege_teilaufgabe_an(oracle_client)
        lege_loesung_an(oracle_client)
        provider.setze(
            RoutedProvider.RECONSULT_SCHEMA,
            builders.rueckfrage_output(
                revised_solution=builders.solution(final_answer="$x = 2$, eindeutig")
            ),
        )

        antwort = await oracle_client.post(
            ORACLE_RECONSULT_PATH, json=builders.rueckfrage_request_payload()
        )

        assert antwort.status_code == 200, antwort.text
        koerper = antwort.json()
        assert koerper["status"] == "answered"
        assert "$x = 2$, eindeutig" in koerper["solutionUpdate"]

    async def test_camelcase_auf_der_leitung(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        lege_teilaufgabe_an(oracle_client)
        lege_loesung_an(oracle_client)

        koerper = (
            await oracle_client.post(
                ORACLE_RECONSULT_PATH, json=builders.rueckfrage_request_payload()
            )
        ).json()

        assert "subexerciseId" in koerper
        assert "subexercise_id" not in koerper

    async def test_ohne_loesung_gibt_es_kein_urteil(
        self, oracle_client: httpx.AsyncClient, provider: RoutedProvider
    ) -> None:
        """Ein Urteil ohne Referenzloesung waere erfundene Mathematik.

        HTTP 200 und `no_solution`, kein 404: Die Auskunft ist korrekt, und ein
        4xx nimmt bei ElevenLabs den Failure-Path (Regel Z). **Und es kostet
        nichts** — kein Providerlauf.
        """
        lege_teilaufgabe_an(oracle_client)

        antwort = await oracle_client.post(
            ORACLE_RECONSULT_PATH, json=builders.rueckfrage_request_payload()
        )

        assert antwort.status_code == 200, antwort.text
        assert antwort.json() == {"subexerciseId": "sub_1", "status": "no_solution"}
        assert provider.calls_for(RoutedProvider.RECONSULT_SCHEMA) == []

    async def test_eine_unbekannte_teilaufgabe_bleibt_ein_transportfehler(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """Dieselbe Grenze wie bei Modul B: Eine erfundene Kennung ist 404."""
        antwort = await oracle_client.post(
            ORACLE_RECONSULT_PATH,
            json=builders.rueckfrage_request_payload(subexerciseId="sub_gibt-es-nicht"),
        )

        assert antwort.status_code == 404
        assert antwort.json()["error"]["details"]["reason"] == "no_subexercise"

    async def test_referenzzustand_laesst_sich_nicht_mitschicken(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """Es gibt kein Feld dafuer, und `extra="forbid"` macht daraus ein 422.

        Sonst koennte der Aufrufer die Loesung unterschieben, ueber die geurteilt
        wird — und der Host schriebe eine „Korrektur" an einer Aufgabe, die er
        nie gesehen hat.
        """
        antwort = await oracle_client.post(
            ORACLE_RECONSULT_PATH,
            json=builders.rueckfrage_request_payload(solutionMd="# Meine Loesung"),
        )

        assert antwort.status_code == 422

    async def test_ein_bild_laesst_sich_nicht_mitschicken(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """Kriterium 4: Kein Bild erreicht Modul C — auch nicht auf Ansage."""
        antwort = await oracle_client.post(
            ORACLE_RECONSULT_PATH,
            json=builders.rueckfrage_request_payload(
                canvasImage={"mediaType": "image/png", "dataBase64": "x"},
            ),
        )

        assert antwort.status_code == 422


class TestNichtKonfiguriert:
    """Ohne eingesetztes Modul gilt der Vorgabezustand: kein Provider."""

    async def test_erfassung_meldet_provider_not_configured(
        self, client: httpx.AsyncClient
    ) -> None:
        antwort = await client.post(
            UPLOAD_EXERCISE_PATH,
            content=make_png(8, 4),
            headers={"content-type": "image/png"},
        )

        assert antwort.status_code == 503
        assert antwort.json()["error"]["code"] == "provider_not_configured"

    async def test_keine_vorgespielte_loesung(self, client: httpx.AsyncClient) -> None:
        antwort = await client.post(
            UPLOAD_EXERCISE_PATH,
            content=make_png(8, 4),
            headers={"content-type": "image/png"},
        )

        assert set(antwort.json()) == {"error"}
        for verboten in ("solution", "manifest", "finalanswer"):
            assert verboten not in antwort.text.lower()

    async def test_modul_wird_beim_ersten_zugriff_gebaut(
        self, client: httpx.AsyncClient
    ) -> None:
        app: Any = getattr(client, "_transport").app  # noqa: B009
        assert getattr(app.state, ORACLE_STATE_KEY, None) is None

        await client.post(
            UPLOAD_EXERCISE_PATH,
            content=make_png(8, 4),
            headers={"content-type": "image/png"},
        )

        modul = getattr(app.state, ORACLE_STATE_KEY)
        assert modul is not None
        assert modul.provider.available is False

    async def test_dasselbe_modul_bleibt_erhalten(self, client: httpx.AsyncClient) -> None:
        """Zwei Repositories haetten getrennte Sitzungszustaende."""
        app: Any = getattr(client, "_transport").app  # noqa: B009

        for _ in range(2):
            await client.post(
                UPLOAD_EXERCISE_PATH,
                content=make_png(8, 4),
                headers={"content-type": "image/png"},
            )

        from app.oracle.composition import get_oracle_module

        assert get_oracle_module(app) is getattr(app.state, ORACLE_STATE_KEY)


class TestVertragsflaeche:
    async def test_die_zurueckgebauten_routen_gibt_es_nicht_mehr(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """`analyze` und `consult` mit Auftrag 21, der Anstoss mit Auftrag 29."""
        for pfad in (
            "/api/oracle/analyze",
            "/api/oracle/consult",
            "/api/oracle/solution/start",
            # Mit Auftrag 30: Modul C liegt jetzt auf `POST /reconsult`.
            "/api/oracle/reconsult",
        ):
            antwort = await oracle_client.post(pfad, json={})
            assert antwort.status_code == 404, pfad

    async def test_die_echten_routen_stehen_im_schema(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """Der Grund für `include_in_schema=False` ist mit dem Rückbau entfallen."""
        dokument = (await oracle_client.get("/openapi.json")).json()

        assert UPLOAD_EXERCISE_PATH in dokument["paths"]
        assert EXERCISE_PATH in dokument["paths"]
        assert ORACLE_SOLUTION_PATH in dokument["paths"]
        assert ORACLE_RECONSULT_PATH in dokument["paths"]
        assert "/api/oracle/analyze" not in dokument["paths"]
        assert "/api/oracle/consult" not in dokument["paths"]
        # Und die beiden Client-Routen von Modul B sind mit Auftrag 29 fort.
        assert "/api/oracle/solution/start" not in dokument["paths"]
        assert "/api/oracle/session/{oracleSessionId}/status" not in dokument["paths"]

    async def test_health_meldet_das_oracle_unveraendert(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """`build_oracle_engine()` liegt in `app/main.py` und ist unberuehrt."""
        koerper = (await oracle_client.get("/health/ready")).json()

        assert koerper["modules"]["oracle"] == {
            "ready": False,
            "engine": "not_configured",
            "mock": False,
        }
