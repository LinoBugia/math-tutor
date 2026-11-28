"""Kein Transkript verlaesst je den Host ueber HTTP (Auftrag 27 §3.5, Kriterium 11).

## Since order 43 the sentence has a second half — read this first

> **No transcript leaves the host through the client realm or the agent realm.
> The one way out is the admin realm** — a third realm with its own door, its
> own key and its own listener, reachable from neither of the other two.

Order 43 builds the operator's console, and the console shows transcripts: that
is its §6(f), and it is `transkripte --voll` with a door in front of it instead
of a terminal. The sentence in the title was written for two realms and is
ambiguous with three; what it protected is unchanged — **the learner's browser
and the open net never get a `runs` row.**

So this file keeps every check it had and points them at what they protect:

1. The route list is still held as an **equality**, the admin routes included.
   Every new route still turns this file red and forces a decision.
2. Every endpoint **outside the admin realm** is still read for transcript names
   — with the same lower bound.
3. No router file outside the admin realm imports the persistence **or anything
   from `app.admin`**. The second half is new and is the point: `app/admin/views.py`
   is now a helper that reaches the table, and a client route that imported it
   would deliver a transcript without a single forbidden name in its own source.

That the admin routes themselves are closed — 404 over the inner and the outer
listener even with the right key, 404 without the key at their own door — is not
asserted here but proven in `tests/integration/test_admin_realm.py`.

## Warum diese Datei existiert

Eine `runs`-Zeile zu einem Solve enthaelt die **Loesung im Klartext**. Invariante
S schuetzt den Browser vor Loesungsinhalt; `runs` ist die Tabelle, die ihn am
vollstaendigsten fuehrt — samt Rohantwort des Modells. Es gibt keine Route, die
sie ausliefert, und das soll nicht Gewohnheit bleiben, sondern geprueft sein.

## Warum die Pruefung **positiv** formuliert ist

Kriterium 11 verlangt das ausdruecklich, und der Grund ist Befund B-1 aus dem
Host-Review: „Es gibt keine Route, die X tut" ist ueber einer leeren Routenliste
immer wahr. Ein Test, der nur `assert not verdaechtig` sagt, bleibt gruen, wenn
die App gar nicht mehr gebaut wird, wenn der Sammler die eingebundenen Router
nicht mehr findet, oder wenn jemand `include_router` entfernt.

Deshalb steht hier dreierlei:

1. **Die Routenliste ist die bekannte** — als Gleichheit, nicht als Teilmenge.
   Jede neue Route macht diesen Test rot und zwingt zu einer Entscheidung.
2. **Jede Endpunktfunktion wird wirklich gelesen** — mit einer Untergrenze, wie
   `tests/baum.py` sie fuer Dateimengen verlangt.
3. **Eine Gegenprobe im Test selbst**: Eine App mit einer Route, die eine
   `runs`-Zeile ausliefern wuerde, wird von derselben Pruefung erkannt. Damit
   ist belegt, dass sie ueberhaupt etwas findet — und die Gegenprobe verfaellt
   nicht, weil sie hier stehen bleibt statt einmal von Hand gelaufen zu sein.
"""

from __future__ import annotations

import ast
import inspect
import pathlib
from typing import Any

from fastapi import APIRouter, FastAPI

from app.core.config import Settings
from app.main import create_app
from app.storage.transkript import Laufzeile, Transkripte
from tests.baum import BAUM, python_dateien

#: Genau die Routen, die dieser Host hat. Gleichheit, keine Teilmenge.
#:
#: **Auftrag 28 ist der erste Auftrag, der hier etwas aendert** (§9), und die
#: Aenderung ist ausdruecklich getroffen und nicht nebenbei passiert:
#:
#: | Route | was |
#: |---|---|
#: | `POST /api/exercises` | **neu** — Datei rein, Eintraege raus (Redesign §9) |
#: | `GET /api/exercises/{exerciseId}` | **neu** — Aufgabe samt Teilaufgaben |
#: | `POST /api/oracle/exercise` | **entfallen** — der Eingabevertrag dahinter gibt es nicht mehr |
#:
#: **BERICHTIGT IN AUFTRAG 29a** (Host-Review 29, B-6). Hier stand: „Die
#: Untergrenze `>= 7` unten haelt weiterhin: acht eigene Endpunkte." Beide Zahlen
#: stimmten schon bei Auftrag 29 nicht mehr — die Schranke steht auf `>= 6`, und
#: es sind **sechs** eigene Endpunkte (zwei Client, zwei Agent, zwei Health).
#: Eine Zahl in Prosa neben einer Zahl im Code ist genau die Stelle, an der
#: niemand nachrechnet; `test_die_pruefung_liest_wirklich_jeden_endpunkt` haelt
#: die wirksame Zahl gegen `len(ERWARTETE_ENDPUNKTE)`.
#:
#: **NACHGEZOGEN IN AUFTRAG 30, ohne Zahlenaenderung.** `POST /api/oracle/reconsult`
#: heisst jetzt `POST /reconsult` (Redesign §9): Modul C ist auf
#: `subexercise_id` umgestellt und traegt kein `/api`-Praefix mehr — Agent-Routen
#: haben keines. Es bleibt bei **sechs** eigenen Endpunkten, weil eine Route eine
#: andere abgeloest und keine dazugekommen ist.
#:
#: **AUFTRAG 37: sieben.** `GET /api/exercise-list` ist dazugekommen — die
#: Aufgabenliste des Client-Realms, damit ein Testlauf eine geloeste Aufgabe
#: wiederfindet statt sie neu zu bezahlen. Sie liefert kein Transkript und nichts
#: aus `solutions`; die Zeile unten ist die Entscheidung, sie hier zu fuehren.
#:
#: **ORDER 43: nineteen.** `GET /api/instance` joins the client realm — two
#: fields, `id` and `label`, nothing about exercises or solutions. And the ten
#: routes of the **admin realm** are entered here on purpose: three of them
#: (`/admin/api/runs…`) are the first routes of this host that deliver `runs`
#: rows. They are reachable from neither the client realm nor the agent realm;
#: see the module docstring for what this file still holds about them.
#:
#: **ORDER 44: twenty-eight.** The nine routes of the workshop, all in the admin
#: realm. Two of them deliver `runs` rows next to a raw answer (`start-solve`,
#: `start-reconsult`: "what this call left behind"), one delivers the protocol of
#: a single run. Same door, same key, same listener as the transcripts.
#:
#: **ORDER 45: thirty-eight.** The ten routes of the setting — configuration,
#: prompts, keys. **None of them delivers a `runs` row**, and none a solution:
#: they show configuration values, prompt texts (the operator's own) and the
#: fingerprints of keys. Entered one by one like the ones before; this equality
#: turned red ten times.
#:
#: **ORDER 46: forty-five.** The seven routes of the curated content. **One of
#: them delivers solution text** — `/admin/api/curated/versions/{subexerciseId}`,
#: the chain with its texts, because the operator has to see what he typed next
#: to what a model made of it. None delivers a `runs` row; the version chain
#: names a run id and a request id, the way the catalog does. Same door, same
#: key, same listener.
#:
#: **ORDER 54: forty-nine.** Four routes join the **client** realm — the client
#: flow of the target picture of 2026-09-26: `POST /api/exercises/markdown` (a
#: sheet from Markdown, no run), `POST /api/subexercises/{subexerciseId}/prepare`
#: (starts the solve, answers a constant), `GET /api/tutor/token` and
#: `POST /api/tutor/tts` (ElevenLabs, behind the host). **None of them delivers a
#: `runs` row**, and none reads the transcript store: their endpoints are read
#: below like every other one, and the equality turned red four times.
#:
#: **ORDER 49: fifty-four.** One route joins the client realm,
#: `GET /api/symbol-catalog` — the symbol catalog, master data and two settings,
#: read from the tables of the catalog and from `config`. Four join the admin
#: realm, the view "Symbole". **None of the five delivers a `runs` row**, none
#: reads the transcript store, and none knows a sheet or a solution.
#:
#: **ORDER W1-02: fifty-six.** Two routes join the **agent** realm, the way back
#: of the oracle sub-agent: `POST /save-solution` (the oracle hands its solution
#: in) and `GET /symbol-classes` (the class list it names classes from). **Neither
#: delivers a `runs` row** and neither reads the transcript store: the first
#: answers a status, the second master data. Their endpoints are read below like
#: every other one, and this equality turned red twice.
#:
#: **THE CUT OF MODULES B AND C: fifty-two.** Four routes go: `POST /reconsult`
#: (module C), `POST /api/subexercises/{subexerciseId}/prepare` (the client's
#: trigger of module B's solve) and the two workshop routes that started a run,
#: `start-solve` and `start-reconsult`. The equality turned red four times.
ERWARTETE_ROUTEN = {
    "/admin/api/symbols",
    "/admin/api/symbols/check",
    "/admin/api/symbols/entry/{symbolId}",
    "/admin/api/symbols/set",
    "/api/symbol-catalog",
    "/admin/api/course-packages",
    "/admin/api/course-packages/export",
    "/admin/api/course-packages/import",
    "/admin/api/curated/create",
    "/admin/api/curated/roll-back",
    "/admin/api/curated/set-latch",
    "/admin/api/curated/versions/{subexerciseId}",
    "/admin",
    "/admin/api/catalog",
    "/admin/api/configuration",
    "/admin/api/configuration/check",
    "/admin/api/configuration/create-missing",
    "/admin/api/configuration/set",
    "/admin/api/exercises/{exerciseId}/runs",
    "/admin/api/keys",
    "/admin/api/keys/remove",
    "/admin/api/keys/set",
    "/admin/api/lamps",
    "/admin/api/overview",
    "/admin/api/prompts",
    "/admin/api/prompts/activate",
    "/admin/api/prompts/new-version",
    "/admin/api/prompts/{promptId}/{version}",
    "/admin/api/runs",
    "/admin/api/runs/{runId}",
    "/admin/api/state",
    "/admin/api/subexercises/{subexerciseId}/runs",
    "/admin/api/workshop/entry-sheet",
    "/admin/api/workshop/proofs/agent-routes",
    "/admin/api/workshop/proofs/client-realm-absent",
    "/admin/api/workshop/proofs/tunnel",
    "/admin/api/workshop/single-run",
    "/admin/api/workshop/time-ladder",
    "/admin/api/workshop/webhook-probe",
    "/api/exercise-list",
    "/api/exercises",
    "/api/exercises/markdown",
    "/api/instance",
    "/api/exercises/{exerciseId}",
    "/api/tutor/token",
    "/api/tutor/tts",
    "/get-solution/{subexerciseId}",
    "/save-solution",
    "/symbol-classes",
    "/docs",
    "/docs/oauth2-redirect",
    "/health/live",
    "/health/ready",
    "/openapi.json",
    "/redoc",
}

#: Die eigenen Endpunkte des Hosts — ohne die vier, die FastAPI selbst mitbringt
#: und **ohne die des Admin-Realms** (die stehen darunter).
#:
#: This is the set the transcript check runs over: everything a browser or the
#: open net can reach.
ERWARTETE_ENDPUNKTE = {
    "app.core.health.live",
    "app.core.health.ready",
    "app.oracle.router_agent.solution",
    # Since order W1-02 — the oracle sub-agent's way back.
    "app.oracle.router_agent.save_solution",
    "app.oracle.router_agent.symbol_classes",
    "app.oracle.router_client.exercise",
    "app.oracle.router_client.exercise_list",
    "app.oracle.router_client.instance",
    "app.oracle.router_client.upload_exercise",
    # Since order 54 — the client flow.
    "app.oracle.router_client.markdown_exercise",
    "app.oracle.router_client.tutor_token",
    "app.oracle.router_client.tutor_tts",
    # Since order 49 — the symbol catalog.
    "app.oracle.router_client.symbol_catalog",
}

#: Module of the admin realm's endpoint functions — membership is the file
#: (`app/aussen.ADMIN_MODUL`, `tests/routen.ADMIN_MODUL`).
ADMIN_MODUL = "app.admin.router"

#: The endpoints of the admin realm (order 43). An equality like the set above:
#: an eleventh admin route turns this file red, too. **It did, nine times, with
#: order 44** — the workshop. **And ten times with order 45** — the setting.
ERWARTETE_ADMIN_ENDPUNKTE = {
    "app.admin.router.catalog",
    "app.admin.router.configuration",
    "app.admin.router.configuration_check",
    "app.admin.router.configuration_create_missing",
    "app.admin.router.configuration_set",
    "app.admin.router.console_document",
    "app.admin.router.course_package_export",
    "app.admin.router.course_package_import",
    "app.admin.router.course_packages",
    "app.admin.router.curated_create",
    "app.admin.router.curated_roll_back",
    "app.admin.router.curated_set_latch",
    "app.admin.router.curated_versions",
    "app.admin.router.entry_sheet",
    "app.admin.router.key_remove",
    "app.admin.router.key_set",
    "app.admin.router.keys",
    "app.admin.router.overview",
    "app.admin.router.prompt_activate",
    "app.admin.router.prompt_new_version",
    "app.admin.router.prompt_version",
    "app.admin.router.prompts",
    "app.admin.router.proof_agent_routes",
    "app.admin.router.proof_client_realm_absent",
    "app.admin.router.runs",
    "app.admin.router.seven_lamps",
    "app.admin.router.sheet_runs",
    "app.admin.router.single_run",
    "app.admin.router.state",
    "app.admin.router.subexercise_runs",
    "app.admin.router.symbol_check",
    "app.admin.router.symbol_entry",
    "app.admin.router.symbol_overview",
    "app.admin.router.symbol_set",
    "app.admin.router.time_ladder",
    "app.admin.router.transcript",
    "app.admin.router.tunnel_probe",
    "app.admin.router.webhook_probe",
}

#: Namen, an denen ein Transkript in einer Antwort erkennbar waere.
#:
#: Breiter als „`runs`": Auch der Leser, die Zeilenklasse und die Spalten, die
#: nur dort vorkommen. Wer eine Zeile ausliefern wollte, muesste mindestens
#: einen dieser Namen benutzen — sie sind der einzige Weg an die Tabelle.
TRANSKRIPTNAMEN = frozenset(
    {
        "Transkripte",
        "Transkriptschreiber",
        "Laufzeile",
        "Laufprotokoll",
        "oeffne_schreiber",
        "raw_response",
        "rawResponse",
        "request_blocks",
        "requestBlocks",
        "prompt_hash",
        "promptHash",
        "parsed_ok",
        "parsedOk",
    }
)


def baue_app(pfad: pathlib.Path) -> FastAPI:
    """Die gebaute App — seit Auftrag 28 mit Datenbank, weil es ohne keine gibt."""
    return create_app(
        Settings(
            environment="test",
            db_path=str(pfad),
            cors_allow_origins=["http://localhost:5173"],
        )
    )


def endpunkte(app: FastAPI) -> list[Any]:
    """Alle Endpunktfunktionen der gebauten App, auch aus eingebundenen Routern."""
    gefunden: list[Any] = []
    offen = list(app.routes)
    gesehen: set[int] = set()
    while offen:
        eintrag = offen.pop()
        if id(eintrag) in gesehen:
            continue
        gesehen.add(id(eintrag))
        funktion = getattr(eintrag, "endpoint", None)
        if funktion is not None and getattr(eintrag, "path", None):
            gefunden.append(funktion)
        offen.extend(getattr(eintrag, "routes", []) or [])
        original = getattr(eintrag, "original_router", None)
        if original is not None:
            offen.append(original)
    return gefunden


def verdaechtige_endpunkte(app: FastAPI) -> tuple[set[str], int]:
    """Endpunkte, die ein Transkript ausliefern koennten — plus die Zahl der geprueften.

    Die zweite Zahl ist der Grund, warum diese Funktion ein Paar liefert: Ohne
    sie waere „keine verdaechtigen" auch dann wahr, wenn nichts geprueft wurde.
    """
    verdaechtig: set[str] = set()
    geprueft = 0
    for funktion in endpunkte(app):
        modul = getattr(funktion, "__module__", "")
        if modul.startswith("fastapi"):
            continue  # /docs, /redoc, /openapi.json gehoeren dem Rahmenwerk
        if modul == ADMIN_MODUL:
            # The one realm that may deliver a transcript (order 43). Left out
            # by its **module**, never by its path — and that this module is
            # closed to the other two realms is proven in
            # `tests/integration/test_admin_realm.py`, not assumed here.
            continue
        geprueft += 1
        try:
            quelle = inspect.getsource(funktion)
        except OSError:  # pragma: no cover - nur bei Funktionen ohne Quelle
            verdaechtig.add(f"{modul}.{funktion.__name__} (Quelle nicht lesbar)")
            continue
        namen = _namen(quelle)
        if namen & TRANSKRIPTNAMEN:
            verdaechtig.add(f"{modul}.{funktion.__name__}")
    return verdaechtig, geprueft


def _namen(quelle: str) -> set[str]:
    """Bezeichner, Attribute und Zeichenketten eines Quelltextausschnitts."""
    baum = ast.parse(inspect.cleandoc(quelle))
    namen: set[str] = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Name):
            namen.add(knoten.id)
        elif isinstance(knoten, ast.Attribute):
            namen.add(knoten.attr)
        elif isinstance(knoten, ast.Constant) and isinstance(knoten.value, str):
            namen.add(knoten.value)
        elif isinstance(knoten, ast.alias):
            namen.add(knoten.asname or knoten.name.rsplit(".", 1)[-1])
    return namen


class TestDieRoutenlisteIstDieBekannte:
    def test_die_gebaute_app_hat_genau_diese_routen(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        pfade = {
            str(getattr(eintrag, "path", ""))
            for eintrag in _alle_eintraege(baue_app(eingerichteter_pfad))
            if getattr(eintrag, "path", None)
        }

        assert pfade == ERWARTETE_ROUTEN

    def test_die_endpunkte_liegen_in_den_bekannten_modulen(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        eigene = {
            f"{funktion.__module__}.{funktion.__name__}"
            for funktion in endpunkte(baue_app(eingerichteter_pfad))
            if not funktion.__module__.startswith("fastapi")
        }

        assert eigene == ERWARTETE_ENDPUNKTE | ERWARTETE_ADMIN_ENDPUNKTE

    def test_die_beiden_endpunktmengen_sind_getrennt_und_nicht_leer(self) -> None:
        """Without this line an emptied admin set would turn the equality above
        into the old one — and the exemption in `verdaechtige_endpunkte()` would
        cover a module nobody enumerates.
        """
        assert len(ERWARTETE_ADMIN_ENDPUNKTE) == 38
        # Both sets are iterated below, so both carry their number
        # (`tests/grundmengen.py` reported the second one while this was built).
        assert len(ERWARTETE_ENDPUNKTE) == 13
        assert not ERWARTETE_ENDPUNKTE & ERWARTETE_ADMIN_ENDPUNKTE
        assert all(name.startswith(f"{ADMIN_MODUL}.") for name in ERWARTETE_ADMIN_ENDPUNKTE)
        assert not any(name.startswith(f"{ADMIN_MODUL}.") for name in ERWARTETE_ENDPUNKTE)


class TestKeinEndpunktLiefertEinTranskript:
    def test_die_pruefung_liest_wirklich_jeden_endpunkt(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Die Untergrenze, ohne die der Nachweis unten stumm waere.

        **Von 7 auf 6 nachgezogen (Auftrag 29).** Zwei Endpunkte sind entfallen
        (`start_solution`, `session_status`), einer ist geblieben und hat nur
        seinen Pfad gewechselt (`solution`). Die Zahl ist die Zahl der
        Endpunkte, nicht eine Schranke ueber einer Sammlung — sie sinkt, wenn
        Routen wirklich verschwinden, und sie darf es nur zusammen mit
        `ERWARTETE_ENDPUNKTE` tun. Genau das haelt die Zeile darueber fest.

        **Von 6 auf 7 mit Auftrag 37** — die Aufgabenliste.

        **From 7 to 8 with order 43** — `GET /api/instance`. The ten admin
        endpoints are not counted: they are the realm that may.

        **From 8 to 12 with order 54** — the four routes of the client flow.

        **From 13 to 15 with order W1-02** — the two agent routes of the oracle
        sub-agent (the step from 12 to 13 was order 49's symbol catalog).

        **From 15 to 13 with the cut of modules B and C** — `reconsult` and
        `prepare_subexercise`. The same number as before order W1-02, by chance:
        the set above holds which endpoints they are.
        """
        _, geprueft = verdaechtige_endpunkte(baue_app(eingerichteter_pfad))

        assert geprueft == len(ERWARTETE_ENDPUNKTE)
        assert geprueft >= 13

    def test_keiner_der_endpunkte_kennt_die_transkripte(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        verdaechtig, _ = verdaechtige_endpunkte(baue_app(eingerichteter_pfad))

        assert verdaechtig == set()

    def test_gegenprobe_eine_route_die_es_taete_wird_erkannt(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Der Beweis, dass die Pruefung ueberhaupt etwas findet.

        Sie steht hier als Test und nicht als einmal von Hand ausgefuehrte
        Manipulation: Eine Gegenprobe, die nur im Bericht steht, verfaellt mit
        dem naechsten Umbau — diese laeuft bei jedem `pytest` mit.
        """
        undicht = FastAPI()
        router = APIRouter()

        @router.get("/api/oracle/runs")
        async def laeufe() -> list[Laufzeile]:  # pragma: no cover - wird nie aufgerufen
            speicher: Transkripte = laeufe.speicher  # type: ignore[attr-defined]
            return speicher.letzte(20)

        undicht.include_router(router)

        verdaechtig, geprueft = verdaechtige_endpunkte(undicht)

        assert geprueft == 1
        # **Nicht auf Gleichheit** (Auflage aus der Abnahme von 27a, §9): Wenn
        # `inspect.getsource` scheitert — bei verschachtelten Definitionen,
        # gepackter Auslieferung, `-OO` —, traegt die Pruefung den Endpunkt
        # korrekt als verdaechtig ein, aber unter dem Namen
        # `… (Quelle nicht lesbar)`. Der Test wurde dann rot, **obwohl er
        # funktioniert hat**. Die Zusicherung lautet „die Pruefung findet den
        # undichten Endpunkt", nicht „sie nennt ihn genau so".
        assert verdaechtig
        assert next(iter(verdaechtig)).startswith(f"{laeufe.__module__}.laeufe")

    def test_gegenprobe_auch_ein_feldname_allein_faellt_auf(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Nicht nur der Klassenname: auch eine Spalte, die es nur in `runs` gibt."""
        undicht = FastAPI()

        @undicht.get("/api/oracle/letzte")
        async def letzte() -> dict[str, str]:  # pragma: no cover - wird nie aufgerufen
            return {"raw_response": "…"}

        verdaechtig, geprueft = verdaechtige_endpunkte(undicht)

        assert geprueft == 1
        assert verdaechtig


class TestDieRouterKennenDiePersistenzNicht:
    """Auf Dateiebene, nicht nur je Funktion.

    Ein Endpunkt koennte die Tabelle ueber einen Helfer derselben Datei
    erreichen; die Funktionspruefung oben saehe das nicht.
    """

    def test_es_gibt_ueberhaupt_routerdateien(self, eingerichteter_pfad: pathlib.Path) -> None:
        assert {str(datei.relative_to(BAUM)) for datei in _routerdateien()} == {
            "app/oracle/router_agent.py",
            "app/oracle/router_client.py",
            "app/core/health.py",
            # Since order 43. The admin router is the one that may deliver a
            # transcript; the check below leaves it out **by this path**.
            ADMIN_ROUTERDATEI,
        }

    def test_die_ausnahme_zeigt_auf_eine_datei_die_es_gibt(self) -> None:
        """An exemption that points at nothing covers something else after a rename."""
        assert (BAUM / ADMIN_ROUTERDATEI).is_file()
        assert ADMIN_ROUTERDATEI.removesuffix(".py").replace("/", ".") == ADMIN_MODUL

    def test_keine_routerdatei_importiert_den_transkriptspeicher(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        geprueft = 0
        for datei in _routerdateien():
            if str(datei.relative_to(BAUM)) == ADMIN_ROUTERDATEI:
                continue
            geprueft += 1
            quelle = datei.read_text(encoding="utf-8")
            baum = ast.parse(quelle, filename=str(datei))
            module: set[str] = set()
            for knoten in ast.walk(baum):
                if isinstance(knoten, ast.Import):
                    module.update(alias.name for alias in knoten.names)
                elif isinstance(knoten, ast.ImportFrom) and knoten.module:
                    module.add(knoten.module)
            assert "app.storage.transkript" not in module, datei.name
            assert not [name for name in module if name.startswith("app.storage.inhalte")]
            # **New with order 43, and the reason this check still means
            # something:** `app/admin/views.py` is a helper that reaches `runs`.
            # A router of the client or the agent realm that imported it would
            # deliver a transcript without one forbidden name in its own source.
            assert not [name for name in module if name.startswith("app.admin")], datei.name
        assert geprueft >= 3

    def test_gegenprobe_ein_client_router_der_die_admin_sicht_importiert_faellt_auf(
        self,
    ) -> None:
        """The import check can turn red — shown on a source text, not on the tree."""
        quelle = "from app.admin import views\nfrom fastapi import APIRouter\n"
        module: set[str] = set()
        for knoten in ast.walk(ast.parse(quelle)):
            if isinstance(knoten, ast.Import):
                module.update(alias.name for alias in knoten.names)
            elif isinstance(knoten, ast.ImportFrom) and knoten.module:
                module.add(knoten.module)

        assert [name for name in module if name.startswith("app.admin")] == ["app.admin"]


#: The router file of the admin realm, relative to the host root.
ADMIN_ROUTERDATEI = "app/admin/router.py"


def _routerdateien() -> list[pathlib.Path]:
    """Die Dateien, die Routen definieren — gesammelt, nicht aufgezaehlt.

    Ueber `python_dateien` und damit ueber die Untergrenze aus `tests/baum.py`:
    Eine Sammlung, die nichts findet, ist hier genauso stumm wie ueberall sonst.
    """
    kandidaten = [
        datei
        for datei in python_dateien("app")
        if "APIRouter(" in datei.read_text(encoding="utf-8")
    ]
    assert len(kandidaten) >= 3, f"zu wenige Routerdateien gefunden: {kandidaten}"
    assert all(BAUM in datei.parents for datei in kandidaten)
    return kandidaten


def _alle_eintraege(app: FastAPI) -> list[Any]:
    gefunden: list[Any] = []
    offen = list(app.routes)
    gesehen: set[int] = set()
    while offen:
        eintrag = offen.pop()
        if id(eintrag) in gesehen:
            continue
        gesehen.add(id(eintrag))
        gefunden.append(eintrag)
        offen.extend(getattr(eintrag, "routes", []) or [])
        original = getattr(eintrag, "original_router", None)
        if original is not None:
            offen.append(original)
    return gefunden
