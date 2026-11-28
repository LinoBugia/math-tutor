"""**Invariante S — Solution Secrecy.**

> `solution_md` erreicht den Browser nie. Nicht als Dynamic Variable, nicht als
> Antwortfeld, nicht als Logzeile, nicht über einen CORS-freigegebenen Endpunkt.
> (`REDESIGN-2026-08-28-ORACLE-PIPELINE.md` §2)

Der einzige Fehler in diesem Umbau, der das Produkt **inhaltlich zerstört**,
statt es nur zu stören: Ein Schüler bekäme seine eigene Lösung.

## Warum diese Datei nicht Feldnamen prüft

Eine Prüfung auf `"solutionMarkdown" not in body` fiele auf jedes Feld herein,
das die Lösung unter einem anderen Namen transportiert — ein
`activeExerciseResult`, ein `debug`, ein versehentlich durchgereichtes
`payload`. Deshalb tragen hier **alle** Textfelder der Goldlösung eindeutige
Kennzeichen, und geprüft wird der **serialisierte Antwortkörper**: Taucht auch
nur eines dieser Kennzeichen im Client-Realm auf, ist die Lösung ausgetreten —
gleichgültig, wie das Feld heißt.

## Gegenprobe

Die Wirksamkeit ist belegt, nicht behauptet. `TestGegenprobe` fügt der
Client-Realm-Antwort ein Lösungsfeld hinzu und zeigt, dass genau diese Prüfung
darauf anspringt.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any, ClassVar

import httpx
import pytest

from app.admin import router as admin_router
from app.core.config import Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import create_app
from app.oracle.composition import install_oracle_module
from app.oracle.router_agent import (
    ORACLE_SAVE_SOLUTION_PATH,
    ORACLE_SOLUTION_PATH,
    ORACLE_SYMBOL_CLASSES_PATH,
)
from app.oracle.router_client import (
    EXERCISE_LIST_PATH,
    EXERCISE_PATH,
    INSTANCE_PATH,
    MARKDOWN_EXERCISE_PATH,
    SYMBOL_CATALOG_PATH,
    TUTOR_TOKEN_PATH,
    TUTOR_TTS_PATH,
    UPLOAD_EXERCISE_PATH,
)
from tests.conftest import agent_headers, make_png, run_lifespan
from tests.oracle import builders
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import make_module
from tests.routen import registrierte_routen

#: Kennzeichen, die **ausschließlich** in der Lösung vorkommen.
#:
#: Eines je Feldgruppe, damit ein Leck nicht nur an einer Stelle auffällt: das
#: Endergebnis, ein Herleitungsschritt, die Verifikation, ein typischer Fehler
#: und das Tutorbriefing.
GEHEIM = {
    "endergebnis": "GEHEIM-ENDERGEBNIS-7Q",
    "schritt": "GEHEIM-SCHRITT-7Q",
    "begruendung": "GEHEIM-BEGRUENDUNG-7Q",
    "verifikation": "GEHEIM-VERIFIKATION-7Q",
    "alternative": "GEHEIM-ALTERNATIVE-7Q",
    "fehler": "GEHEIM-FEHLER-7Q",
    "briefing": "GEHEIM-BRIEFING-7Q",
    "frage": "GEHEIM-FRAGE-7Q",
    "geheimnis": "GEHEIM-NICHTVERRATEN-7Q",
    "thema": "GEHEIM-THEMA-7Q",
}


def markierte_loesung() -> str:
    """Eine Goldlösung als Markdown, deren jede Zeile ein Kennzeichen trägt.

    Until the cut of modules B and C this was the structured output of module B,
    whose fields carried the markers into the Markdown it rendered. The solution
    comes in as Markdown now (`POST /save-solution`), so the markers stand in it
    directly — one per field group of the old structure, so that a leak of any
    part shows.
    """
    return "\n\n".join(
        [
            "## Final answer",
            f"$x = 2$ {GEHEIM['endergebnis']}",
            "## Steps",
            f"1. Isolieren: $x = 3 - 1$ {GEHEIM['schritt']} — {GEHEIM['begruendung']}",
            f"Verification: {GEHEIM['verifikation']}",
            f"Alternative: {GEHEIM['alternative']}",
            f"Common mistake: {GEHEIM['fehler']}",
            f"Tutor briefing: {GEHEIM['briefing']} {GEHEIM['frage']} {GEHEIM['geheimnis']}",
            f"Topic: {GEHEIM['thema']}",
        ]
    )


async def save_marked_solution(client: httpx.AsyncClient, teilaufgabe_id: str) -> None:
    """The marked solution, saved the one way a solution comes in: through the
    agent realm, `POST /save-solution`."""
    gespeichert = await client.post(
        ORACLE_SAVE_SOLUTION_PATH,
        json={
            "subexerciseId": teilaufgabe_id,
            "solutionMd": markierte_loesung(),
            "subConversationId": "invk_invariant_s",
        },
        headers=agent_headers(),
    )
    assert gespeichert.json()["status"] == "saved", gespeichert.text


def pruefe_frei_von_loesung(koerper: str, wo: str) -> None:
    """Der eigentliche Nachweis: über den serialisierten Körper, nicht über Namen."""
    for name, kennzeichen in GEHEIM.items():
        assert kennzeichen not in koerper, f"{wo} traegt Loesungsinhalt ({name})"


@pytest.fixture
def provider() -> RoutedProvider:
    return RoutedProvider()


@pytest.fixture
async def oracle_client(
    settings: Settings,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    provider: RoutedProvider,
) -> AsyncIterator[httpx.AsyncClient]:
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


#: Die Teilaufgabe, an der dieses Modul arbeitet.
TEILAUFGABE = "sub_invariante"


async def teilaufgabe_mit_fertiger_loesung(client: httpx.AsyncClient) -> str:
    """Eine Teilaufgabe, deren Loesung tatsaechlich vorliegt.

    Sie kommt ueber den **Agent-Realm** herein, also auf dem einzigen Weg, auf
    dem eine Loesung entsteht (`POST /save-solution`). Danach steht sie in
    `solutions` — und genau dann ist die Frage interessant, ob der Client-Realm
    etwas davon durchlaesst.
    """
    app: Any = client.tutor_app  # type: ignore[attr-defined]
    builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id=TEILAUFGABE)
    await save_marked_solution(client, TEILAUFGABE)

    abholung = await client.get(
        ORACLE_SOLUTION_PATH.format(subexerciseId=TEILAUFGABE)
    )
    assert abholung.json()["status"] == "ready", abholung.text
    return TEILAUFGABE


class TestClientRealmTraegtKeineLoesung:
    """Jede Antwort des Client-Realms, in jedem Zustand."""

    async def test_der_upload_traegt_keine_loesung(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        antwort = await oracle_client.post(
            UPLOAD_EXERCISE_PATH,
            content=make_png(16, 8),
            headers={"content-type": "image/png"},
        )

        assert antwort.status_code == 201
        pruefe_frei_von_loesung(antwort.text, "POST /api/exercises")

    async def test_die_ansicht_traegt_keine_loesung(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """Der gefaehrlichere Fall: Die Loesung liegt bereits fertig im Speicher."""
        await teilaufgabe_mit_fertiger_loesung(oracle_client)
        angelegt = await oracle_client.post(
            UPLOAD_EXERCISE_PATH,
            content=make_png(16, 8),
            headers={"content-type": "image/png"},
        )
        kennung = angelegt.json()["exerciseId"]

        antwort = await oracle_client.get(EXERCISE_PATH.format(exerciseId=kennung))

        assert antwort.status_code == 200
        pruefe_frei_von_loesung(antwort.text, "GET /api/exercises/{id} (nach dem Solve)")

    async def test_die_aufgabenliste_traegt_keine_loesung(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """Auftrag 37: die Liste, **nachdem** die Loesung fertig im Speicher liegt.

        Dieselbe Pruefung ueber den serialisierten Koerper wie darueber. Dass
        die Liste darueber hinaus **zeichengleich** bleibt, wenn geschrieben
        wird, haelt `tests/integration/test_aufgabenliste.py` fest.
        """
        await teilaufgabe_mit_fertiger_loesung(oracle_client)

        antwort = await oracle_client.get(EXERCISE_LIST_PATH)

        assert antwort.status_code == 200
        assert antwort.json()["exercises"], "die Liste ist leer — dann prueft diese Zeile nichts"
        pruefe_frei_von_loesung(antwort.text, "GET /api/exercise-list (nach dem Solve)")

    async def test_kein_client_realm_fehler_traegt_loesung(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """Auch der Fehlerpfad nicht — er ist der leiseste Weg nach draussen."""
        await teilaufgabe_mit_fertiger_loesung(oracle_client)

        antworten = [
            await oracle_client.post(
                UPLOAD_EXERCISE_PATH,
                content=b"",
                headers={"content-type": "image/png"},
            ),
            await oracle_client.get(EXERCISE_PATH.format(exerciseId="ex_nicht-da")),
            await oracle_client.get(EXERCISE_PATH.format(exerciseId="x" * 500)),
        ]

        for antwort in antworten:
            assert antwort.status_code >= 400
            pruefe_frei_von_loesung(antwort.text, f"Fehlerpfad {antwort.url}")


#: Values for the path parameters of the client realm — **by parameter name**,
#: not by route. A route with a parameter of another name makes the drive below
#: red instead of skipping it. One since the cut of modules B and C: the client's
#: trigger of module B's solve was the one route with a `subexerciseId`.
PATH_VALUES: dict[str, str] = {"exerciseId": "ex_1"}

#: The raw bodies the client realm knows — tried in turn on a `POST` that binds
#: no JSON model. Each route must answer at least one of them with a success;
#: a raw-body route that accepts neither is red, not skipped.
RAW_BODIES: tuple[tuple[str, bytes], ...] = (
    ("image/png", make_png(16, 8)),
    ("text/markdown; charset=utf-8", b"## a)\nSolve $x + 1 = 3$.\n"),
)

#: What a string field of a JSON request body is filled with.
SAMPLE_TEXT = "Read this aloud: $\\pi$ and $x + 1 = 3$."


def test_the_ground_sets_of_the_drive_are_not_empty() -> None:
    assert len(PATH_VALUES) == 1
    assert len(RAW_BODIES) == 2


def json_body_for(body_model: Any | None, where: str) -> dict[str, Any] | None:
    """A body for a route that binds a JSON model — built from the model's schema.

    Only string fields are known how to fill; anything else fails loudly, so a
    new model forces a line here instead of an empty body nobody looks at.
    """
    if body_model is None:
        return None
    schema = body_model.model_json_schema(by_alias=True)
    body: dict[str, Any] = {}
    for name in schema.get("required", []):
        kind = schema["properties"][name].get("type")
        assert kind == "string", f"{where}: no sample for the field {name!r} of type {kind}"
        body[name] = SAMPLE_TEXT
    return body


def decoded_forms(text: str) -> list[str]:
    """The body, and every string value in it that is base64 — decoded.

    A solution inside base64 would not show its markers in the serialized body.
    `TutorSpeech.audio` is such a value; it is found by its form, not its name.
    """
    import base64
    import binascii

    forms = [text]
    try:
        value: Any = json.loads(text)
    except ValueError:
        return forms
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, str) and len(item) >= 8:
            try:
                forms.append(base64.b64decode(item, validate=True).decode("utf-8", "replace"))
            except (binascii.Error, ValueError):
                continue
    return forms


@pytest.fixture
async def flow_client(
    settings: Settings,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    provider: RoutedProvider,
    eingerichteter_pfad: Any,
) -> AsyncIterator[httpx.AsyncClient]:
    """The client realm with the tutor's access configured and a fake behind it —
    and a browser: **no** agent secret.
    """
    from tests.tutor_support import FakeVoice, configure_tutor

    configure_tutor(eingerichteter_pfad)
    app = create_app(settings, clock=clock, id_factory=id_factory, tutor_voice=FakeVoice())
    install_oracle_module(app, make_module(settings, provider, id_factory, app.state.datenbank))
    async with run_lifespan(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://host.test"
    ) as client:
        client.tutor_app = app  # type: ignore[attr-defined]
        yield client


async def solved_by_the_agent(client: httpx.AsyncClient) -> str:
    """`teilaufgabe_mit_fertiger_loesung`, for a client that is a browser: the
    one request of the agent carries the secret itself.
    """
    app: Any = client.tutor_app  # type: ignore[attr-defined]
    builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id=TEILAUFGABE)
    await save_marked_solution(client, TEILAUFGABE)
    abholung = await client.get(
        ORACLE_SOLUTION_PATH.format(subexerciseId=TEILAUFGABE), headers=agent_headers()
    )
    assert abholung.json()["status"] == "ready", abholung.text
    return TEILAUFGABE


class TestEveryClientBodyAfterTheSolve:
    """**Order 54: every body of the client realm, with the solution in the store.**

    > Invariante S: `tests/oracle/test_invariante_s.py` erfasst alle vier neuen
    > Körper, ohne Literal-Liste der Routen (achte Erscheinung des
    > Leere-Mengen-Musters).
    >
    > — order 54, "Nachweis", quoted

    The routes come from the **built app** (`tests.routen.client_realm_routen`,
    with its floor) — the four of order 54 among them, and whatever comes next.
    How a route is driven is read off the route itself: path parameters by
    name, a JSON body from the model it binds, a raw body by trying the forms
    the realm knows. Every route must give at least one success — a body that
    was only ever an error would be checked over nothing. Every body is
    searched for the markers of the solution, and every base64 value in it
    decoded and searched too.
    """

    async def test_no_body_of_the_client_realm_carries_the_solution(
        self, flow_client: httpx.AsyncClient
    ) -> None:
        from app.oracle.router_client import (
            MARKDOWN_EXERCISE_PATH,
            TUTOR_TOKEN_PATH,
            TUTOR_TTS_PATH,
        )
        from tests.oracle.test_invariante_s_routen import (
            CLIENT_ROUTE_VARIANTS,
            MINDESTENS_CLIENT_ROUTEN,
        )
        from tests.routen import answer_variants, client_realm_routen

        await solved_by_the_agent(flow_client)
        app: Any = flow_client.tutor_app  # type: ignore[attr-defined]
        driven = client_realm_routen(app, mindestens=MINDESTENS_CLIENT_ROUTEN)
        assert {MARKDOWN_EXERCISE_PATH, TUTOR_TOKEN_PATH, TUTOR_TTS_PATH} <= {
            eintrag.pfad for eintrag in driven
        }

        bodies = 0
        variants_driven: set[str] = set()
        for eintrag in driven:
            # Since order 54c a route may answer with a second model, chosen by
            # a query (`tests.routen.answer_variants`): it is driven like the
            # route itself, so its body is searched too.
            for target in (eintrag.pfad, *sorted(answer_variants(eintrag))):
                path = target.format(**PATH_VALUES)
                for method in eintrag.methoden:
                    answers = await self._drive(
                        flow_client, method, path, json_body_for(eintrag.body_model, eintrag.pfad)
                    )
                    assert any(answer.status_code < 300 for answer in answers), (
                        f"{method} {target} gave no success — its body was never checked: "
                        f"{[answer.status_code for answer in answers]}"
                    )
                    if target != eintrag.pfad:
                        variants_driven.add(target)
                    for answer in answers:
                        bodies += 1
                        for form in decoded_forms(answer.text):
                            pruefe_frei_von_loesung(form, f"{method} {target}")

        assert bodies >= MINDESTENS_CLIENT_ROUTEN + len(CLIENT_ROUTE_VARIANTS)
        assert variants_driven == CLIENT_ROUTE_VARIANTS

    @staticmethod
    async def _drive(
        client: httpx.AsyncClient, method: str, path: str, body: dict[str, Any] | None
    ) -> list[httpx.Response]:
        if method == "GET":
            return [await client.get(path)]
        if body is not None:
            return [await client.request(method, path, json=body)]
        return [
            await client.request(method, path, content=content, headers={"content-type": kind})
            for kind, content in RAW_BODIES
        ]

    async def test_the_drive_finds_a_solution_where_there_is_one(
        self, flow_client: httpx.AsyncClient
    ) -> None:
        """The counter-probe of the drive itself: the same search over the agent's
        answer finds the markers — also inside base64.
        """
        import base64

        teil = await solved_by_the_agent(flow_client)
        agent_answer = await flow_client.get(
            ORACLE_SOLUTION_PATH.format(subexerciseId=teil), headers=agent_headers()
        )
        hidden = json.dumps({"audio": base64.b64encode(agent_answer.text.encode()).decode()})

        for text in (agent_answer.text, hidden):
            with pytest.raises(AssertionError, match="traegt Loesungsinhalt"):
                for form in decoded_forms(text):
                    pruefe_frei_von_loesung(form, "counter-probe")


class TestAgentRealmDarfDieLoesungTragen:
    async def test_der_agent_realm_liefert_sie_vollstaendig(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """Die Gegenrichtung: Waere sie hier auch fort, waere der Tutor nutzlos."""
        teil = await teilaufgabe_mit_fertiger_loesung(oracle_client)

        antwort = await oracle_client.get(
            ORACLE_SOLUTION_PATH.format(subexerciseId=teil)
        )

        assert antwort.status_code == 200
        for kennzeichen in GEHEIM.values():
            assert kennzeichen in antwort.text

    async def test_die_loesung_steht_im_einen_feld(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """`solutionMd` ist das Feld, das der Agent liest — und das einzige."""
        teil = await teilaufgabe_mit_fertiger_loesung(oracle_client)

        koerper = (
            await oracle_client.get(ORACLE_SOLUTION_PATH.format(subexerciseId=teil))
        ).json()

        for kennzeichen in GEHEIM.values():
            assert kennzeichen in koerper["solutionMd"]


class TestRealmZuordnung:
    """Die vollständige Routenliste beider Realms — als Vertrag, nicht als Absicht."""

    #: Welcher Realm welche Route hält und ob dort Lösungsinhalt fließen darf.
    ZUORDNUNG: ClassVar[dict[tuple[str, str], tuple[str, bool]]] = {
        ("POST", UPLOAD_EXERCISE_PATH): ("client", False),
        ("GET", EXERCISE_PATH): ("client", False),
        ("GET", EXERCISE_LIST_PATH): ("client", False),
        # Order 43 §5: the name of this instance, two fields, for the learner.
        ("GET", INSTANCE_PATH): ("client", False),
        # **Order 54: the client flow** — four routes, and **none** may carry
        # solution content: a sheet from Markdown (the view of an upload), the
        # trigger of the solve (a constant), the tutor's token and the audio of
        # a text the browser itself sent. That their bodies carry none is not
        # assumed here but driven: `TestEveryClientBodyAfterTheSolve` below.
        ("POST", MARKDOWN_EXERCISE_PATH): ("client", False),
        ("GET", TUTOR_TOKEN_PATH): ("client", False),
        ("POST", TUTOR_TTS_PATH): ("client", False),
        # **Order 49: the symbol catalog.** Master data and two settings of the
        # palette; no field of it is about a sheet or a solution. Its body is
        # driven with the others in `TestEveryClientBodyAfterTheSolve`, and that
        # it does not move when a solution is written is held in
        # `tests/integration/test_symbol_catalog_route.py`.
        ("GET", SYMBOL_CATALOG_PATH): ("client", False),
        ("GET", ORACLE_SOLUTION_PATH): ("agent", True),
        # **Order W1-02: the oracle sub-agent's way back.** `save-solution`
        # carries solution content — **into** the host, in its body; its answer
        # is a status. `symbol-classes` carries master data only: the ids and
        # labels of the class block. Both stand behind the secret.
        ("POST", ORACLE_SAVE_SOLUTION_PATH): ("agent", True),
        ("GET", ORACLE_SYMBOL_CLASSES_PATH): ("agent", False),
        # **The third realm** (order 43 §2): its own door, its own key, its own
        # listener — reachable from neither of the two above. Solution content
        # flows at exactly one of its routes: the transcript, which is
        # `transkripte --voll` with a door in front of it. The catalog says what
        # is solved and deliberately not how.
        ("GET", admin_router.CONSOLE_PATH): ("admin", False),
        ("GET", admin_router.OVERVIEW_PATH): ("admin", False),
        ("GET", admin_router.STATE_PATH): ("admin", False),
        ("GET", admin_router.CONFIGURATION_PATH): ("admin", False),
        ("GET", admin_router.LAMPS_PATH): ("admin", False),
        ("GET", admin_router.CATALOG_PATH): ("admin", False),
        ("GET", admin_router.RUNS_PATH): ("admin", False),
        ("GET", admin_router.TRANSCRIPT_PATH): ("admin", True),
        ("GET", admin_router.SUBEXERCISE_RUNS_PATH): ("admin", False),
        ("GET", admin_router.SHEET_RUNS_PATH): ("admin", False),
        # **Order 44: the workshop.** Six of its routes show the raw answer of an
        # agent route or of a module run — "Zeichen für Zeichen, was ElevenLabs
        # sieht" (order 44 §5c) — and that answer **is** the solution. They stand
        # behind the same door as the transcript. The sheet, the ladder and the
        # negative proof carry none: they show numbers and rejections.
        ("GET", admin_router.ENTRY_SHEET_PATH): ("admin", False),
        ("GET", admin_router.TIME_LADDER_PATH): ("admin", False),
        ("POST", admin_router.PROOF_CLIENT_REALM_ABSENT_PATH): ("admin", False),
        ("POST", admin_router.PROOF_AGENT_ROUTES_PATH): ("admin", True),
        ("POST", admin_router.TUNNEL_PROBE_PATH): ("admin", True),
        ("POST", admin_router.WEBHOOK_PROBE_PATH): ("admin", True),
        ("POST", admin_router.SINGLE_RUN_PATH): ("admin", True),
        # **Order 45: the setting.** Configuration rows, prompt versions, keys —
        # **none of the ten carries solution content.** A prompt text is the
        # operator's own text, not a learner's solution; a key route answers
        # with a fingerprint. The set of admin routes that may carry a solution
        # stays the seven of orders 43 and 44, and the equality below holds it.
        ("POST", admin_router.CONFIGURATION_CHECK_PATH): ("admin", False),
        ("POST", admin_router.CONFIGURATION_SET_PATH): ("admin", False),
        ("POST", admin_router.CONFIGURATION_CREATE_MISSING_PATH): ("admin", False),
        ("GET", admin_router.PROMPTS_PATH): ("admin", False),
        ("GET", admin_router.PROMPT_VERSION_PATH): ("admin", False),
        ("POST", admin_router.PROMPT_NEW_VERSION_PATH): ("admin", False),
        ("POST", admin_router.PROMPT_ACTIVATE_PATH): ("admin", False),
        ("GET", admin_router.KEYS_PATH): ("admin", False),
        ("POST", admin_router.KEY_SET_PATH): ("admin", False),
        ("POST", admin_router.KEY_REMOVE_PATH): ("admin", False),
        # **Order 46: curated content.** Seven routes, and **one** of them carries
        # solution content: the version chain with its texts — the operator has
        # to see what he typed next to what a model made of it, to decide whether
        # to roll back. The route that *creates* a sheet answers with the ids the
        # host assigned and deliberately **not** with the solution it was handed;
        # the roll-back answers with a version number; the package routes with
        # names and counts. The client realm gains nothing: the equality below
        # still says `set()`.
        ("POST", admin_router.CURATED_CREATE_PATH): ("admin", False),
        ("POST", admin_router.CURATED_ROLL_BACK_PATH): ("admin", False),
        ("POST", admin_router.CURATED_SET_LATCH_PATH): ("admin", False),
        ("GET", admin_router.CURATED_VERSIONS_PATH): ("admin", True),
        ("GET", admin_router.COURSE_PACKAGES_PATH): ("admin", False),
        ("POST", admin_router.COURSE_PACKAGE_EXPORT_PATH): ("admin", False),
        ("POST", admin_router.COURSE_PACKAGE_IMPORT_PATH): ("admin", False),
        # **Order 49: the view "Symbole".** Four routes over the symbol catalog —
        # labels, cards, speech, class assignments. **None carries solution
        # content**: the catalog knows no sheet. The set of admin routes that may
        # carry a solution stays what it was, and the equality below holds it.
        ("GET", admin_router.SYMBOLS_PATH): ("admin", False),
        ("GET", admin_router.SYMBOL_ENTRY_PATH): ("admin", False),
        ("POST", admin_router.SYMBOL_CHECK_PATH): ("admin", False),
        ("POST", admin_router.SYMBOL_SET_PATH): ("admin", False),
    }

    #: Own routes that belong to **no** oracle realm — each with its reason.
    #:
    #: Exact method and path, not a prefix (order 37a, D-1): a prefix is the
    #: filter this class lost its cases to twice. A new health route has to be
    #: entered here, and until then it makes the class red.
    WITHOUT_ORACLE_REALM: ClassVar[dict[tuple[str, str], str]] = {
        ("GET", "/health/live"): (
            "liveness of the process; carries no content and is not an oracle route "
            "(app/core/health.py)"
        ),
        ("GET", "/health/ready"): (
            "readiness for the operator on 127.0.0.1; names configuration state, "
            "never content, and is not an oracle route (app/core/health.py)"
        ),
    }

    def test_die_app_kennt_genau_diese_oracle_routen(self, app: Any) -> None:
        """**Every** route of the built app is assigned — or the class is red.

        Until order 37a the set was read from the OpenAPI document and then
        filtered by path prefix, `("/api/", "/get-solution", "/reconsult")`. The
        filter had already lost a case once — order 37 found `/api/exercise-list`
        missing and fixed it by **extending the prefix list**. REVIEW-37 D-1
        showed the same gap again at once: two invented routes outside the three
        prefixes, and this class stayed 3/3 green. Extending a filter never fixes
        a filter finding (`37a-auflagen-aus-dem-review-37.md` §3).

        Now the set comes from the built app (`tests.routen.registrierte_routen`,
        which also sees routes the schema hides), and nothing is filtered away
        except the framework's own routes — by module, the rule of
        `tests/routen.py`. What is neither assigned nor listed without a realm is
        reported by name.
        """
        assert unassigned_routes(app) == []

    async def test_das_schema_zeigt_keine_route_ausserhalb_der_app(
        self, client: httpx.AsyncClient, app: Any
    ) -> None:
        """The schema a client reads names no route the built app does not have."""
        dokument = (await client.get("/openapi.json")).json()
        im_schema = {
            (methode.upper(), pfad)
            for pfad, operationen in dokument["paths"].items()
            for methode in operationen
        }
        in_der_app = set(self.ZUORDNUNG) | set(self.WITHOUT_ORACLE_REALM)

        assert len(im_schema) >= OWN_ROUTES_AT_LEAST
        assert im_schema <= in_der_app, sorted(im_schema - in_der_app)

    def test_jede_route_liegt_im_router_ihres_realms(self) -> None:
        """Zwei Router, zwei Realms — Auftrag 22 haengt die Pruefung je Router davor.

        Since order 37a in both directions: every table entry lies in its
        router, **and every route of both routers** has an entry with the
        router's realm. Before, only the table was iterated — a route added to a
        router without an entry was never looked at (REVIEW-37 D-1).
        """
        from app.oracle import router_agent, router_client

        pfade = {
            "client": {getattr(route, "path", "") for route in router_client.router.routes},
            "agent": {getattr(route, "path", "") for route in router_agent.router.routes},
            # Since order 43 three routers, three realms.
            "admin": {getattr(route, "path", "") for route in admin_router.router.routes},
        }

        for (_, pfad), (realm, _) in self.ZUORDNUNG.items():
            assert pfad in pfade[realm], pfad
            for anderer in set(pfade) - {realm}:
                assert pfad not in pfade[anderer], (pfad, anderer)

        assert router_routes_without_entry() == []

    def test_nur_der_agent_realm_darf_loesungsinhalt_tragen(self) -> None:
        """Die Aussage der Tabelle, ausdruecklich festgehalten.

        **Since order 43 it names two realms, and the one it is about none:**
        the client realm carries no solution content at any route. The agent
        realm carries it at its two routes, the admin realm at its transcript —
        and both are closed to the learner's browser.
        """
        traegt: dict[str, set[str]] = {"client": set(), "agent": set(), "admin": set()}
        for (_, pfad), (realm, darf) in self.ZUORDNUNG.items():
            if darf:
                traegt[realm].add(pfad)

        assert traegt["client"] == set()
        # Since order W1-02 also the route the oracle hands its solution in at.
        # Since the cut of modules B and C without `POST /reconsult`.
        assert traegt["agent"] == {
            ORACLE_SOLUTION_PATH,
            ORACLE_SAVE_SOLUTION_PATH,
        }
        # Since order 44 the workshop routes that show a raw answer — four since
        # the cut of modules B and C took the two starting routes.
        assert traegt["admin"] == {
            admin_router.TRANSCRIPT_PATH,
            admin_router.PROOF_AGENT_ROUTES_PATH,
            admin_router.TUNNEL_PROBE_PATH,
            admin_router.WEBHOOK_PROBE_PATH,
            admin_router.SINGLE_RUN_PATH,
            # Since order 46 the version chain of the curated view, with texts.
            admin_router.CURATED_VERSIONS_PATH,
        }

    async def test_das_schema_nennt_keine_admin_route(
        self, client: httpx.AsyncClient
    ) -> None:
        """The schema document is answered on the inner listener and describes
        every route it knows. Described there, the admin realm would be announced
        to exactly the realm it must not be reachable from (order 43 §3).
        """
        dokument = (await client.get("/openapi.json")).json()
        admin_pfade = admin_router.admin_paths()

        assert len(admin_pfade) >= 38
        assert not set(dokument["paths"]) & admin_pfade
        assert "/admin" not in json.dumps(dokument)


#: Floor for the own routes of the built app that the **schema** shows: six
#: oracle routes (order 43 added `/api/instance`) and two health routes. The
#: built app has ten more — the admin realm, which the schema never names.
#: **Twelve since order 54**: the four routes of the client flow. **Thirteen
#: since order 49**: the symbol catalog. **Fifteen since order W1-02**: the two
#: agent routes of the oracle sub-agent. **Thirteen since the cut of modules B
#: and C**: `POST /reconsult` and the client's `prepare` went.
#:
#: A literal and not `len(ZUORDNUNG) + …`: a floor computed from the table it
#: guards would shrink with the table.
OWN_ROUTES_AT_LEAST = 13

#: Floor for the (method, path) pairs of the realm routers together — since
#: order 43 three of them: four client, two agent, ten admin — and since order
#: 44 nineteen admin. **Since order 54 eight client**: 8 + 2 + 36 = 46.
#: **Since order 49 nine client and forty admin**: 9 + 2 + 40 = 51.
#: **Since order W1-02 four agent**: 9 + 4 + 40 = 53. **Since the cut of
#: modules B and C** eight client, three agent and thirty-eight admin:
#: 8 + 3 + 38 = 49 today.
ORACLE_ROUTES_AT_LEAST = 49

#: Routes nobody thought of — for the standing counter-probe of order 37a, D-1.
#:
#: The first two are REVIEW-37's, outside the three former prefixes, one per
#: realm. The third belongs to no router at all.
INVENTED_ROUTES = (
    ("/blaetter", "app.oracle.router_client"),
    ("/tutor-hinweis/{subexerciseId}", "app.oracle.router_agent"),
    ("/v2/sheets-nobody-thought-of", __name__),
)


def unassigned_routes(app: Any) -> list[str]:
    """What the built app serves without a realm assignment — and the reverse.

    The set comes from the app, not from a filter: every own route and method
    (`tests.routen.registrierte_routen`, framework routes excluded by module).
    Three kinds of finding:

    * a route with no entry in `ZUORDNUNG` and none in `WITHOUT_ORACLE_REALM`;
    * an entry whose realm disagrees with the router the route is served from
      (the realm is the module — the rule of `app/aussen.AGENT_MODUL`);
    * an entry the app does not serve — a ghost row in the table.
    """
    from app.oracle import router_agent, router_client

    module_of_realm = {
        "client": router_client.__name__,
        "agent": router_agent.__name__,
        "admin": admin_router.__name__,
    }
    table = TestRealmZuordnung.ZUORDNUNG
    without = TestRealmZuordnung.WITHOUT_ORACLE_REALM
    served: set[tuple[str, str]] = set()
    findings: list[str] = []
    for eintrag in registrierte_routen(app, mindestens=OWN_ROUTES_AT_LEAST):
        if eintrag.ist_rahmenwerk:
            continue
        for method in eintrag.methoden:
            key = (method, eintrag.pfad)
            served.add(key)
            if key in table:
                realm = table[key][0]
                if eintrag.modul != module_of_realm[realm]:
                    findings.append(
                        f"{key} is assigned to the {realm} realm but served from {eintrag.ort}"
                    )
            elif key not in without:
                findings.append(f"{key} from {eintrag.ort} has no realm assignment")
    for key in sorted((set(table) | set(without)) - served):
        findings.append(f"{key} is listed, but the built app does not serve it")
    return findings


def router_routes_without_entry() -> list[str]:
    """Every route of **every realm router** must have an entry with that router's realm."""
    from app.oracle import router_agent, router_client

    routers = {
        "client": router_client.router,
        "agent": router_agent.router,
        "admin": admin_router.router,
    }
    table = TestRealmZuordnung.ZUORDNUNG
    seen = 0
    findings: list[str] = []
    for realm, router in routers.items():
        for route in router.routes:
            for method in sorted(getattr(route, "methods", set()) or set()):
                seen += 1
                key = (method, str(getattr(route, "path", "")))
                if key not in table:
                    findings.append(f"the {realm} router serves {key} without an entry")
                elif table[key][0] != realm:
                    findings.append(f"the {realm} router serves {key}, entered as {table[key][0]}")
    assert seen >= ORACLE_ROUTES_AT_LEAST, f"only {seen} routes in both routers"
    return findings


class TestTheAssignmentSeesRoutesNobodyThoughtOf:
    """**Order 37a, D-1 — the counter-probe, standing.**

    REVIEW-37 added `GET /blaetter` to the client router and
    `GET /tutor-hinweis/{subexerciseId}` to the agent router: `TestRealmZuordnung`
    stayed 3/3 green. Here the same routes — and one from no router at all —
    are hung into a built app, and the check must name each of them.
    """

    def test_the_invented_routes_are_three(self) -> None:
        assert len(INVENTED_ROUTES) == 3

    @pytest.mark.parametrize(("path", "module"), INVENTED_ROUTES)
    def test_an_invented_route_is_reported(self, app: Any, path: str, module: str) -> None:
        assert unassigned_routes(app) == []  # positive probe: before, it holds

        async def handler() -> dict[str, str]:  # pragma: no cover - never called
            return {}

        handler.__module__ = module
        app.add_api_route(path, handler, methods=["GET"])

        findings = unassigned_routes(app)
        assert any(f"'{path}'" in finding for finding in findings), findings

    def test_a_ghost_entry_is_reported(
        self, app: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The reverse: a row for a route the app does not serve."""
        monkeypatch.setitem(
            TestRealmZuordnung.ZUORDNUNG, ("GET", "/api/gibt-es-nicht"), ("client", False)
        )

        findings = unassigned_routes(app)
        assert any("does not serve it" in finding for finding in findings), findings

    def test_a_router_route_without_entry_is_reported(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The router side: a route written into `router_client.py` without a table row."""
        from fastapi import APIRouter

        from app.oracle import router_client

        async def handler() -> dict[str, str]:  # pragma: no cover - never called
            return {}

        extra = APIRouter()
        extra.add_api_route("/blaetter", handler, methods=["GET"])
        monkeypatch.setattr(
            router_client.router, "routes", [*router_client.router.routes, *extra.routes]
        )

        assert router_routes_without_entry() == [
            "the client router serves ('GET', '/blaetter') without an entry"
        ]


class TestGegenprobe:
    """Ein Invariantentest, der nur grün ist, beweist nichts.

    Hier wird ausdrücklich gezeigt, dass die Prüfung anspringt: Derselbe
    Körper, um genau ein Lösungsfeld erweitert, fällt durch — und zwar auch
    dann, wenn das Feld einen völlig unverdächtigen Namen trägt.
    """

    async def test_ein_zusaetzliches_loesungsfeld_wird_erkannt(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        teil = await teilaufgabe_mit_fertiger_loesung(oracle_client)
        echt = await oracle_client.get(EXERCISE_PATH.format(exerciseId="ex_1"))
        pruefe_frei_von_loesung(echt.text, "Ausgangslage")

        loesung = (
            await oracle_client.get(ORACLE_SOLUTION_PATH.format(subexerciseId=teil))
        ).json()
        manipuliert = json.dumps({**echt.json(), "hinweis": loesung["solutionMd"]})

        with pytest.raises(AssertionError, match="traegt Loesungsinhalt"):
            pruefe_frei_von_loesung(manipuliert, "manipulierte Antwort")

    async def test_auch_ein_einzelnes_feld_reicht_zum_auffallen(
        self, oracle_client: httpx.AsyncClient
    ) -> None:
        """Nicht nur das ganze Markdown — schon das Endergebnis allein genuegt."""
        await teilaufgabe_mit_fertiger_loesung(oracle_client)
        echt = (await oracle_client.get(EXERCISE_PATH.format(exerciseId="ex_1"))).json()
        manipuliert = json.dumps({**echt, "vorschau": f"$x = 2$ {GEHEIM['endergebnis']}"})

        with pytest.raises(AssertionError, match="endergebnis"):
            pruefe_frei_von_loesung(manipuliert, "manipulierte Ansicht")
