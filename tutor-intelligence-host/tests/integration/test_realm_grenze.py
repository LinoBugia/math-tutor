"""**Die Realm-Grenze.** Der wichtigste Negativnachweis des ganzen Umbaus.

> Eine Anfrage mit Browser-`Origin` gegen `/get-solution/{id}` muss scheitern,
> und zwar auch dann, wenn sie ein gültiges Bearer-Secret trägt. Eine
> CORS-Fehlkonfiguration an dieser Stelle liefert dem Schüler seine eigene
> Lösung — der einzige Fehler in diesem Umbau, der das Produkt inhaltlich
> zerstört, statt es nur zu stören.
> (`REDESIGN-2026-08-28-ORACLE-PIPELINE.md` §7.1)

## Warum das gültige Secret Teil des Tests ist

Ohne Secret scheitert die Anfrage ohnehin, und ein Test, der nur das prüft,
belegt gar nichts über CORS. Der gefährliche Fall ist der andere: Jemand kopiert
das Secret aus einer Konfiguration in den Browser, und die Antwort trägt einen
`access-control-allow-origin`. Dann liest JavaScript die Lösung. Deshalb trägt
**jede** Anfrage in diesem Modul ein gültiges Secret.

## Warum auch die Fehlerantwort geprüft wird

CORS-Header entstehen in einer Middleware und nicht im Handler. Sie hängen
deshalb nicht daran, ob der Handler erfolgreich war. Ein Realm, dessen
200er-Antwort sauber ist und dessen 404 die Freigabe trägt, wäre genauso offen —
der Browser bekäme die Antwort zu sehen, und der nächste Versuch wäre der mit
der echten Lösung.

## Was hier ausdrücklich mitgeprüft wird

Der Client-Realm funktioniert **ohne** das Agent-Secret. Ein Client, der es
bräuchte, hätte es im Browser — das wäre derselbe Fehler in neuer Verkleidung.
"""

from __future__ import annotations

import ast
import re
from typing import Any

import httpx
import pytest

from app.core.middleware import AGENT_SECRET_HEADER
from app.oracle.router_agent import (
    ORACLE_SAVE_SOLUTION_PATH,
    ORACLE_SOLUTION_PATH,
    ORACLE_SYMBOL_CLASSES_PATH,
)
from app.oracle.router_client import EXERCISE_PATH, UPLOAD_EXERCISE_PATH
from tests.baum import BAUM, python_dateien
from tests.conftest import TEST_AGENT_SECRET, agent_headers, make_png, run_lifespan
from tests.routen import agent_routen

#: Die Kennung der Teilaufgabe, an der dieses Modul arbeitet.
TEILAUFGABE = "sub_realm"


def loesungspfad(subexercise_id: str = TEILAUFGABE) -> str:
    """Der konkrete Pfad zu einer Teilaufgabe.

    **Er ist nicht die Routenschablone.** `ORACLE_SOLUTION_PATH` lautet
    `/get-solution/{subexerciseId}`; was auf der Leitung steht, ist
    `/get-solution/sub_realm`. Genau dieser Unterschied ist seit Auftrag 29 die
    gefaehrlichste Stelle des Agent-Realms: Ein Mengenvergleich der Middleware
    haette die Route nicht wiedergefunden — und sie ohne Secret, ohne
    Ratengrenze und mit CORS bedient.
    """
    return ORACLE_SOLUTION_PATH.format(subexerciseId=subexercise_id)


#: Eine Herkunft, die in der Allowlist des Tests steht. Genau darin liegt die
#: Gefahr: Sie ist im Client-Realm ausdrücklich erlaubt.
ERLAUBT = "http://localhost:5173"

#: Jede Freigabe, die einer Antwort des Agent-Realms anhaften könnte.
CORS_HEADER = (
    "access-control-allow-origin",
    "access-control-allow-methods",
    "access-control-allow-headers",
    "access-control-allow-credentials",
    "access-control-expose-headers",
    "access-control-max-age",
)


def ohne_jede_freigabe(antwort: httpx.Response, wo: str) -> None:
    """Keine einzige CORS-Zusage — nicht nur kein `allow-origin`."""
    vorhanden = [name for name in CORS_HEADER if name in antwort.headers]
    assert not vorhanden, f"{wo}: Agent-Realm traegt CORS-Header {vorhanden}"


def test_die_kopfzeilenliste_hat_genau_ihre_sechs_eintraege() -> None:
    """Geleert waere `ohne_jede_freigabe()` gegenstandslos und immer gruen.

    Betroffen waere die CORS-Freiheit des Agent-Realms aus Auftrag 22
    (Host-Review 28, W-1b).
    """
    assert len(CORS_HEADER) == 6


# --- Umgebung: eine App mit echtem Oracle, aber ohne voreingestelltes Secret -----


@pytest.fixture
async def agent_client(
    settings: Any, clock: Any, id_factory: Any
) -> Any:
    """Ein Client, der das Secret **nicht** von selbst mitschickt.

    Der gemeinsame `client` aus `tests/conftest.py` trägt es als Vorgabe, damit
    die übrigen Testdateien den Agent-Realm unverändert benutzen können. Genau
    das wäre hier aber der Fehler: Ein Test, der das Secret unsichtbar
    mitschickt, könnte die Ablehnung nie sehen.
    """
    from app.core.ids import FixedClock, SequenceIdFactory
    from app.main import create_app
    from app.oracle.composition import install_oracle_module
    from tests.oracle import builders
    from tests.oracle.conftest import make_module

    assert isinstance(clock, FixedClock) and isinstance(id_factory, SequenceIdFactory)
    app = create_app(settings, clock=clock, id_factory=id_factory)
    provider = builders.RoutedProvider()
    modul = make_module(settings, provider, id_factory, app.state.datenbank)
    install_oracle_module(app, modul)
    async with run_lifespan(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://host.test") as instance:
            instance.app = app  # type: ignore[attr-defined]
            yield instance


@pytest.fixture
async def geloeste_teilaufgabe(agent_client: httpx.AsyncClient) -> str:
    """Eine Teilaufgabe mit **fertiger** Loesung.

    Fertig und nicht nur angelegt: Der entscheidende Test braucht eine Antwort,
    die wirklich Loesungsinhalt traegt. Eine leere Antwort waere auch ohne CORS
    harmlos und bewiese nichts.
    """
    from tests.oracle import builders

    app: Any = agent_client.app  # type: ignore[attr-defined]
    builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id=TEILAUFGABE)
    # Stored the way the oracle agent's save leaves it: the read route only
    # reads the store since modules B and C were removed.
    builders.lege_loesung_an(
        app.state.datenbank, teilaufgabe_id=TEILAUFGABE, loesung_id=f"sol_{TEILAUFGABE}"
    )

    fertig = await agent_client.get(loesungspfad(), headers=agent_headers())
    assert fertig.status_code == 200, fertig.text
    assert fertig.json()["status"] == "ready", fertig.text
    return TEILAUFGABE


# --- Der entscheidende Nachweis -------------------------------------------------


class TestKeinCorsImAgentRealm:
    """Gültiges Secret **und** Browser-Origin — und trotzdem keine Freigabe."""

    async def test_die_fertige_loesung_traegt_keine_freigabe(
        self, agent_client: httpx.AsyncClient, geloeste_teilaufgabe: str
    ) -> None:
        """Der Ernstfall: eine echte 200-Antwort **mit** Lösungsinhalt.

        Das ist die Antwort, um die es geht. Trüge sie eine Freigabe, könnte
        JavaScript im Browser die Musterlösung lesen.
        """
        antwort = await agent_client.get(
            loesungspfad(),
            headers={**agent_headers(), "origin": ERLAUBT},
        )

        assert antwort.status_code == 200
        # Gegenprobe in derselben Zusicherung: Der Körper trägt hier wirklich
        # die Lösung. Ohne sie könnte der Test auch an einer leeren Antwort
        # grün sein und nichts belegen.
        assert antwort.json()["solutionMd"]
        ohne_jede_freigabe(antwort, "GET /solution (200, mit Loesung)")

    @pytest.mark.parametrize(
        ("methode", "pfad", "kwargs"),
        [
            ("GET", "/get-solution/sub_gibt-es-nicht", {}),
            ("POST", ORACLE_SAVE_SOLUTION_PATH, {"json": {}}),
        ],
    )
    async def test_auch_die_fehlerantwort_traegt_keine_freigabe(
        self,
        agent_client: httpx.AsyncClient,
        methode: str,
        pfad: str,
        kwargs: dict[str, Any],
    ) -> None:
        """CORS-Header entstehen in der Middleware, nicht im Handler."""
        antwort = await agent_client.request(
            methode, pfad, headers={**agent_headers(), "origin": ERLAUBT}, **kwargs
        )

        assert antwort.status_code >= 400
        ohne_jede_freigabe(antwort, f"{methode} {pfad} ({antwort.status_code})")

    @pytest.mark.parametrize("pfad", [loesungspfad(), ORACLE_SAVE_SOLUTION_PATH])
    @pytest.mark.parametrize("methode", ["GET", "POST"])
    async def test_der_preflight_bekommt_keine_freigabe(
        self, agent_client: httpx.AsyncClient, pfad: str, methode: str
    ) -> None:
        """Ohne Preflight-Freigabe stellt der Browser die echte Anfrage nie.

        Der Preflight trägt bewusst **kein** Secret: Ein Browser sendet bei
        einem Preflight keine eigenen Header mit. Genau deshalb muss er auch
        ohne Secret abgewiesen werden, statt in eine Auskunft zu laufen.
        """
        antwort = await agent_client.request(
            "OPTIONS",
            pfad,
            headers={
                "origin": ERLAUBT,
                "access-control-request-method": methode,
                "access-control-request-headers": f"content-type,{AGENT_SECRET_HEADER}",
            },
        )

        ohne_jede_freigabe(antwort, f"OPTIONS {pfad}")

    async def test_der_client_realm_bekommt_seine_freigabe_weiterhin(
        self, agent_client: httpx.AsyncClient
    ) -> None:
        """Gegenprobe: Ohne sie wäre „kein CORS" auch durch eine kaputte
        CORS-Schicht erfüllt — und der Test bewiese nichts über die Trennung.
        """
        antwort = await agent_client.post(
            UPLOAD_EXERCISE_PATH,
            content=b"",
            headers={"origin": ERLAUBT, "content-type": "image/png"},
        )

        assert antwort.status_code == 422
        assert antwort.headers["access-control-allow-origin"] == ERLAUBT

    async def test_die_geschuetzte_pfadliste_ist_genau_der_agent_router(
        self, app: Any
    ) -> None:
        """Eine neue Agent-Route ist automatisch geschützt, nicht auf Zuruf.

        Die Liste wird in `create_app()` aus dem Router selbst abgeleitet.
        Dieser Test hält fest, dass sie es wirklich tut — sonst wäre die
        Ableitung eine Absicht und keine Eigenschaft.

        **VERSCHÄRFT IN AUFTRAG 30.** Die zweite Zusicherung stand hier bis dahin
        über den **Konstanten** `ORACLE_SOLUTION_PATH` und
        `ORACLE_RECONSULT_PATH`. Damit war sie gegen ein Hinzufügen scharf und
        gegen ein **Umbenennen** blind: Auftrag 30 hat
        `POST /api/oracle/reconsult` zu `POST /reconsult` gemacht, und dieser
        Test blieb grün, ohne dass jemand die geführte Liste angesehen hätte.

        Er hält deshalb jetzt die **Zeichenketten** dagegen. Wer einen Pfad
        ändert, ändert hier eine Zeile — und das ist der Punkt: Der Pfad einer
        Agent-Route steht im ElevenLabs-Dashboard, in `.env.example` und im
        README. Eine Umbenennung ist eine Betriebsänderung, keine Umbenennung.
        """
        from app.oracle.router_agent import router as agent_router

        aus_dem_router = {getattr(route, "path", "") for route in agent_router.routes}

        assert app.state.agent_realm_paths == aus_dem_router
        # Since order W1-02 the oracle sub-agent saves its solution and reads
        # the class list — two more paths to enter in the agent platform's
        # tools, which is why they are spelled out here as well. `/reconsult`
        # went with module C: three paths are left.
        assert app.state.agent_realm_paths == {
            "/get-solution/{subexerciseId}",
            "/save-solution",
            "/symbol-classes",
        }
        # Und die Konstanten sagen dasselbe: Ohne diese zwei Zeilen wäre der
        # Test über die Zeichenketten von den Namen entkoppelt, mit denen die
        # übrigen Tests dieser Datei arbeiten.
        assert ORACLE_SOLUTION_PATH == "/get-solution/{subexerciseId}"
        assert ORACLE_SAVE_SOLUTION_PATH == "/save-solution"
        assert ORACLE_SYMBOL_CLASSES_PATH == "/symbol-classes"

    @pytest.mark.parametrize("pfad", [UPLOAD_EXERCISE_PATH, EXERCISE_PATH])
    def test_keine_client_route_liegt_in_der_geschuetzten_liste(
        self, app: Any, pfad: str
    ) -> None:
        """Dieser Test prueft die **Liste**.

        Dass auch das *Vergleichsverfahren* stimmt, pruefen die Tests darunter —
        die beiden sind nicht dasselbe, und eine Gegenprobe hat genau das
        gezeigt: Ein auf Praefix umgestellter Vergleich liess diese Zusicherung
        unberuehrt gruen.
        """
        assert pfad not in app.state.agent_realm_paths

    async def test_die_route_mit_pfadparameter_verlangt_trotzdem_das_secret(
        self, agent_client: httpx.AsyncClient, geloeste_teilaufgabe: str
    ) -> None:
        """**Die gefaehrlichste Stelle von Auftrag 29.**

        In der geschuetzten Liste steht die Schablone
        `/get-solution/{subexerciseId}`; auf der Leitung steht
        `/get-solution/sub_realm`. Ein Mengenvergleich findet die Route damit
        nicht — und der Host lieferte die Musterloesung an jeden, der die
        Kennung kennt.

        Deshalb steht dieser Test hier und nicht nur die Listenpruefung
        darueber: Er faehrt den echten Pfad, ohne Secret, mit Browser-Origin.
        """
        antwort = await agent_client.get(loesungspfad(), headers={"origin": ERLAUBT})

        assert antwort.status_code == 404
        assert antwort.json()["error"]["code"] == "not_found"
        assert "solutionMd" not in antwort.text
        ohne_jede_freigabe(antwort, "GET /get-solution/<id> ohne Secret")

    @pytest.mark.parametrize(
        "pfad",
        ["/get-solution", "/get-solution/", "/get-solution/sub_realm/extra"],
    )
    async def test_der_parameter_frisst_genau_ein_segment(
        self, agent_client: httpx.AsyncClient, pfad: str
    ) -> None:
        """Die Gegenrichtung: Das Muster darf nicht mehr fangen als eine Kennung.

        Ein Ausdruck, der `/` mitfraesse, zoege jeden laengeren Pfad in den
        Agent-Realm; einer ohne Laengenbedingung auch den leeren. Beides waere
        dieselbe Art Fehler wie ein Praefixvergleich, nur in die andere
        Richtung.
        """
        antwort = await agent_client.get(pfad, headers=agent_headers())

        assert antwort.status_code == 404
        assert antwort.json()["error"]["code"] in {"not_found", "method_not_allowed"}

    async def test_die_client_route_mit_parameter_bleibt_im_client_realm(
        self, agent_client: httpx.AsyncClient
    ) -> None:
        """`GET /api/exercises/{exerciseId}` traegt ebenfalls einen Parameter.

        Sie muss **ohne** Agent-Secret erreichbar bleiben und ihre CORS-Freigabe
        behalten. Ohne diesen Test waere „Muster werden verglichen" auch dann
        gruen, wenn die Middleware jeden parametrisierten Pfad in den
        Agent-Realm zoege — und der Browser kaeme an seine eigene Route nicht
        mehr heran.
        """
        antwort = await agent_client.get(
            EXERCISE_PATH.format(exerciseId="ex_gibt-es-nicht"),
            headers={"origin": ERLAUBT},
        )

        assert antwort.headers.get("access-control-allow-origin") == ERLAUBT
        assert antwort.json()["error"]["details"]["reason"] == "no_exercise"


# --- Der Agent-Realm verlangt das Secret ----------------------------------------


class TestAgentSecret:
    """Fehlend, falsch, leer — dieselbe Ablehnung, ohne Auskunft."""

    @pytest.mark.parametrize(
        ("name", "kopfzeilen"),
        [
            ("fehlend", {}),
            ("leer", {AGENT_SECRET_HEADER: ""}),
            ("nur Leerzeichen", {AGENT_SECRET_HEADER: "   "}),
            ("falsch", {AGENT_SECRET_HEADER: "x" * len(TEST_AGENT_SECRET)}),
            ("zu kurz", {AGENT_SECRET_HEADER: "x"}),
            ("richtiger Wert im falschen Header", {"authorization": TEST_AGENT_SECRET}),
            (
                "Praefix eines gueltigen Secrets",
                {AGENT_SECRET_HEADER: TEST_AGENT_SECRET[:-1]},
            ),
        ],
    )
    async def test_ohne_gueltiges_secret_gibt_es_keine_auskunft(
        self,
        agent_client: httpx.AsyncClient,
        geloeste_teilaufgabe: str,
        name: str,
        kopfzeilen: dict[str, str],
    ) -> None:
        antwort = await agent_client.get(
            loesungspfad(),
            headers=kopfzeilen,
        )

        assert antwort.status_code == 404, name
        assert antwort.json()["error"]["code"] == "not_found", name
        assert "solutionMd" not in antwort.text, name

    async def test_alle_ablehnungen_sind_zeichengleich(
        self, agent_client: httpx.AsyncClient, geloeste_teilaufgabe: str
    ) -> None:
        """Kein Unterschied zwischen „Header fehlt" und „Header falsch".

        Verglichen wird der Körper ohne die Request-ID — sie ist je Anfrage
        verschieden und trägt keine Auskunft über das Secret.
        """
        koerper: list[str] = []
        for kopfzeilen in ({}, {AGENT_SECRET_HEADER: ""}, {AGENT_SECRET_HEADER: "falsch"}):
            antwort = await agent_client.get(
                loesungspfad(),
                headers=kopfzeilen,
            )
            inhalt = antwort.json()
            inhalt["error"]["request_id"] = "<vereinheitlicht>"
            koerper.append(repr(inhalt))

        assert len(set(koerper)) == 1, koerper

    async def test_die_ablehnung_unterscheidet_bekannte_von_unbekannten_sitzungen_nicht(
        self, agent_client: httpx.AsyncClient, geloeste_teilaufgabe: str
    ) -> None:
        """Ohne Secret ist der Agent-Realm kein Orakel über Sitzungskennungen."""
        echt = await agent_client.get(
            loesungspfad()
        )
        erfunden = await agent_client.get(
            loesungspfad("sub_gibt-es-nicht")
        )

        assert echt.status_code == erfunden.status_code
        assert echt.json()["error"]["code"] == erfunden.json()["error"]["code"]

    async def test_die_ablehnung_kommt_vor_der_koerperpruefung(
        self, agent_client: httpx.AsyncClient
    ) -> None:
        """Ein kaputter Körper darf die Ablehnung nicht überholen.

        Sonst verriete schon die Fehlerform, dass es die Route gibt und welchen
        Vertrag sie erwartet — und die Ablehnung wäre nicht mehr einheitlich.
        """
        antwort = await agent_client.post(
            ORACLE_SAVE_SOLUTION_PATH,
            content=b"{kein gueltiges json",
            headers={"content-type": "application/json"},
        )

        assert antwort.status_code == 404
        assert antwort.json()["error"]["code"] == "not_found"

    async def test_mit_gueltigem_secret_antwortet_die_route_fachlich(
        self, agent_client: httpx.AsyncClient, geloeste_teilaufgabe: str
    ) -> None:
        """Gegenprobe: Die Ablehnung oben liegt am Secret und nicht daran, dass
        die Route grundsätzlich 404 sagt."""
        antwort = await agent_client.get(
            loesungspfad(),
            headers=agent_headers(),
        )

        assert antwort.status_code == 200
        assert antwort.json()["status"] == "ready"

    async def test_der_client_realm_braucht_das_agent_secret_nicht(
        self, agent_client: httpx.AsyncClient
    ) -> None:
        """Ein Client, der das Agent-Secret bräuchte, hätte es im Browser."""
        antwort = await agent_client.post(
            UPLOAD_EXERCISE_PATH,
            content=make_png(8, 4),
            headers={"content-type": "image/png"},
        )

        assert antwort.status_code == 201, antwort.text


# --- Kein Secret in einer Fehlerantwort, kein `==` im Vergleich ------------------


class TestKeinSecretNachAussen:
    async def test_die_fehlerantwort_traegt_kein_secretfragment(
        self, agent_client: httpx.AsyncClient, geloeste_teilaufgabe: str
    ) -> None:
        """Auch kein Teilstück und auch nicht die Länge.

        Geprüft wird gegen jedes Teilstück ab vier Zeichen: Ein Fehlerpfad, der
        „erwartet: abcd…" meldete, wäre ein Steinbruch für den nächsten Versuch.
        """
        antwort = await agent_client.get(
            loesungspfad(),
            headers={AGENT_SECRET_HEADER: "falsch"},
        )

        text = antwort.text + repr(dict(antwort.headers))
        for laenge in range(4, len(TEST_AGENT_SECRET) + 1):
            for start in range(0, len(TEST_AGENT_SECRET) - laenge + 1):
                assert TEST_AGENT_SECRET[start : start + laenge] not in text
        assert str(len(TEST_AGENT_SECRET)) not in antwort.json()["error"]["message"]

    def test_der_vergleich_benutzt_compare_digest_und_nicht_gleich(self) -> None:
        """Als Codeeigenschaft geprüft, nicht als Zeitmessung.

        Ein Zeitvergleich wäre auf einer geteilten Maschine gelegentlich rot und
        beliebig oft grün, ohne etwas zu belegen. Der AST dagegen sagt genau,
        was dasteht: `secrets.compare_digest` — und **kein** `==` auf dem
        Secret.
        """
        quelle = (BAUM / "app" / "core" / "middleware.py").read_text(encoding="utf-8")
        baum = ast.parse(quelle)

        pruefer = next(
            knoten
            for knoten in ast.walk(baum)
            if isinstance(knoten, ast.FunctionDef) and knoten.name == "secret_stimmt"
        )
        aufrufe = {
            ast.unparse(knoten.func)
            for knoten in ast.walk(pruefer)
            if isinstance(knoten, ast.Call)
        }

        assert "secrets.compare_digest" in aufrufe
        vergleiche = [
            knoten
            for knoten in ast.walk(pruefer)
            if isinstance(knoten, ast.Compare)
            and any(isinstance(op, ast.Eq | ast.NotEq) for op in knoten.ops)
        ]
        assert not vergleiche, [ast.unparse(knoten) for knoten in vergleiche]

    def test_kein_secret_im_hostcode(self) -> None:
        """Das Testsecret steht in `tests/`, nirgends in `app/` oder `tools/`.

        Die Grundmenge kommt seit Auftrag 22a aus `tests/baum.py`. Vorher stand
        hier `pathlib.Path(wurzel)` — aus der Hostwurzel 56 Dateien, aus jedem
        anderen Arbeitsverzeichnis null, und dieser Test grün ohne zu prüfen
        (Host-Review 21+22 §5.1).
        """
        for datei in python_dateien("app", "tools"):
            assert TEST_AGENT_SECRET not in datei.read_text(encoding="utf-8"), datei


# --- Jede Agent-Route, ueber die registrierten Routen der App (Auftrag 29a §2.2) --


#: Die Kennung, die in jeden Pfadparameter einer Agent-Route eingesetzt wird.
#:
#: Sie ist absichtlich `TEILAUFGABE`: Damit zeigt der konkretisierte Pfad von
#: `GET /get-solution/{subexerciseId}` auf eine Teilaufgabe, die **wirklich eine
#: Loesung hat**. Eine erfundene Kennung liefe in `not_found`, und der Test waere
#: aus dem falschen Grund gruen — 404 sagt dann nichts ueber den Realm.
PARAMETERWERT = TEILAUFGABE

#: Untergrenze der Agent-Routenmenge.
#:
#: **Sie bleibt bei zwei — und das ist eine Feststellung, keine Unterlassung.**
#:
#: Der Kommentar aus Auftrag 29a sagte „die Zahl steigt mit Auftrag 30". Sie
#: steigt nicht, und der Grund ist nachrechenbar: Auftrag 30 hat
#: `POST /api/oracle/reconsult` **abgeloest**, nicht ergaenzt. Der Bestand ist
#: `GET /get-solution/{subexerciseId}` und `POST /reconsult` — genau die zwei
#: Agent-Routen aus Redesign §9, und mehr sieht das Zielbild dort nicht vor.
#:
#: Die Regel gilt unveraendert: Die Zahl darf nur sinken, wenn eine Agent-Route
#: wirklich verschwindet. Sie steigt, wenn eine dazukommt — hier ist keine
#: dazugekommen, eine ist umgezogen. Dass der Umzug bewusst geschah, haelt
#: `test_die_geschuetzte_pfadliste_ist_genau_der_agent_router` an den
#: Zeichenketten fest.
#:
#: Ohne die Schranke waere jede Zusicherung darunter still gruen, sobald der
#: Routenabstieg nichts mehr findet (`tests/routen.py`).
#:
#: **Since order W1-02: four.** Two agent routes **came**, they did not move:
#: `POST /save-solution` and `GET /symbol-classes`, the oracle sub-agent's way
#: back. The rule above holds as written — the number
#: rises when a route joins.
#:
#: **Three since modules B and C were removed:** `POST /reconsult` went with
#: module C — a route that really disappeared, so the number falls. Three is
#: the exact count; the names are held by
#: `test_die_geschuetzte_pfadliste_ist_genau_der_agent_router`.
MINDESTENS_AGENT_ROUTEN = 3

#: Methoden, die eine eigene Anfrage wert sind.
#:
#: `HEAD` und `OPTIONS` haengen an derselben Pruefung, tragen aber keinen Koerper
#: und keine Auskunft; `OPTIONS` ist ausserdem oben schon als Preflight geprueft.
GEPRUEFTE_METHODEN = ("GET", "POST", "PUT", "PATCH", "DELETE")


def konkret(schablone: str) -> str:
    """Aus einer Routenschablone einen Pfad, den Starlette wirklich routet.

    Jeder `{…}`-Abschnitt wird durch eine Kennung ersetzt — gleich ob er ein
    ganzes Segment ist (`/get-solution/{subexerciseId}`), einen Konverter traegt
    (`{x:path}`) oder mitten im Segment steht (`/solution-{x}`). Genau diese drei
    Formen sind der Gegenstand von Befund B-1: Die ersten beiden bildete die
    frühere, eigene Musteruebersetzung ab, die dritte nicht.
    """
    return re.sub(r"\{[^{}]+\}", PARAMETERWERT, schablone)


def anzufahrende_agent_routen(app: Any) -> list[tuple[str, str]]:
    """`(Methode, konkreter Pfad)` je Route des Agent-Realms — **aus der App**.

    **Die Zugehoerigkeit wird nicht aus einer Liste gelesen**, sondern aus der
    gebauten App (`tests/routen.py`): Eine Route gehoert dem Agent-Realm, wenn
    ihre Endpunktfunktion in `app/oracle/router_agent.py` definiert ist. Das ist
    dieselbe Zugehoerigkeitsregel, die `geschuetzte_pfade()` benutzt — „was in
    dieser Datei steht, ist Agent-Realm" —, nur von der anderen Seite gelesen.

    Eine Liste im Testmodul waere hier genau der Fehler, den Auftrag 29a §2.2
    ausschliesst: Sie pruefte, dass zwei Listen uebereinstimmen, und wuchse nicht
    mit dem, was sie prueft. Wer in Auftrag 30 `POST /reconsult` anlegt, bekommt
    ihn hier ohne eine Zeile Testarbeit mitgeprueft.
    """
    return [
        (methode, konkret(eintrag.pfad))
        for eintrag in agent_routen(app, mindestens=MINDESTENS_AGENT_ROUTEN)
        for methode in eintrag.methoden
        if methode in GEPRUEFTE_METHODEN
    ]


class TestJedeAgentRouteVerlangtDasSecret:
    """**Der Test, den es bis Auftrag 29a nicht gab** (Host-Review 29, B-1).

    Was es gab, prueft Nebendinge: dass kein Secret in Fehlern steht, dass eine
    Anfrage ohne Secret nicht gegen die Ressource zaehlt, und dass zwei Listen
    uebereinstimmen. Keiner dieser Tests sagte „diese Route ist ungeschuetzt" —
    und genau deshalb konnte eine Agent-Route ohne Secret, mit CORS-Freigabe und
    mit Loesung bedient werden, waehrend die Suite gruen blieb.

    Dieser hier faehrt **jede registrierte Agent-Route** ohne Secret an, mit
    Browser-`Origin`, und verlangt dreierlei: 404, keine einzige CORS-Zusage,
    kein Loesungsinhalt im Koerper.
    """

    async def test_es_gibt_ueberhaupt_agent_routen_zu_pruefen(
        self, agent_client: httpx.AsyncClient
    ) -> None:
        """Die Untergrenze. Ohne sie waere alles darunter ueber der leeren Menge gruen.

        Zwei ist der Bestand aus Redesign §9 — `get-solution` und `reconsult` —,
        und er hat sich mit Auftrag 30 nicht geaendert: Die zweite Route ist
        umgezogen, nicht dazugekommen (siehe `MINDESTENS_AGENT_ROUTEN`).

        **Four since order W1-02** — `save-solution` and `symbol-classes` joined.
        **Three since modules B and C were removed** — `reconsult` went.
        """
        gefunden = anzufahrende_agent_routen(agent_client.app)  # type: ignore[attr-defined]

        assert len(gefunden) >= MINDESTENS_AGENT_ROUTEN, f"nur {gefunden} gefunden"

    async def test_jede_agent_route_ohne_secret_endet_in_404(
        self, agent_client: httpx.AsyncClient, geloeste_teilaufgabe: str
    ) -> None:
        """Die Zusicherung selbst — ueber alle Routen in einer Schleife.

        Bewusst **eine** Zusicherung ueber alle statt einer Parametrisierung:
        Eine Parametrisierung braucht die Routenliste beim Sammeln, also vor dem
        Bau der App, und muesste sie deshalb aus einer Konstanten nehmen. Genau
        das soll hier nicht sein.
        """
        loesung = (
            await agent_client.get(loesungspfad(), headers=agent_headers())
        ).json()["solutionMd"]
        assert loesung, "die Probe braucht echten Loesungsinhalt"

        for methode, pfad in anzufahrende_agent_routen(  # type: ignore[attr-defined]
            agent_client.app
        ):
            antwort = await agent_client.request(
                methode, pfad, headers={"origin": ERLAUBT}, json={}
            )

            wo = f"{methode} {pfad} ohne Secret"
            assert antwort.status_code == 404, f"{wo}: {antwort.status_code} {antwort.text}"
            assert antwort.json()["error"]["code"] == "not_found", wo
            assert loesung not in antwort.text, f"{wo}: Loesungsinhalt im Koerper"
            assert "solutionMd" not in antwort.text, wo
            ohne_jede_freigabe(antwort, wo)

    async def test_dieselben_routen_mit_secret_antworten_fachlich(
        self, agent_client: httpx.AsyncClient, geloeste_teilaufgabe: str
    ) -> None:
        """Die Gegenrichtung — ohne sie waere „404 fuer alle" auch durch eine
        kaputte Route erfuellt, und der Test bewiese nichts ueber den Realm.

        `404` ist hier kein zulaessiger Ausgang mehr: Mit gueltigem Secret
        antwortet jede Agent-Route entweder fachlich (200) oder mit einem
        Vertragsfehler zum leeren Koerper (422) — aber nicht mehr mit „gibt es
        nicht".
        """
        for methode, pfad in anzufahrende_agent_routen(  # type: ignore[attr-defined]
            agent_client.app
        ):
            antwort = await agent_client.request(
                methode, pfad, headers=agent_headers(), json={}
            )

            assert antwort.status_code in {200, 422}, (
                f"{methode} {pfad} mit Secret: {antwort.status_code} {antwort.text}"
            )

    def test_die_ausnahmeliste_bleibt_kurz(self) -> None:
        """Eine Ausnahmeliste, die waechst, ist die naechste Verkleidung des Fehlers.

        Heute ist sie leer. Die Obergrenze steht hier und nicht als Vorsatz im
        Bericht: Wer den dritten Eintrag hinzufuegt, soll diesen Test lesen und
        die Stop-Regel aus Auftrag 29a §11 finden — „waere die Liste laenger als
        eine Handvoll, stimmt die Erkennungsregel nicht".
        """
        from app.oracle.router_agent import AGENT_REALM_AUSNAHMEN

        assert len(AGENT_REALM_AUSNAHMEN) <= 2, AGENT_REALM_AUSNAHMEN

    def test_eine_ausnahme_ohne_grund_bricht_den_start_ab(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Eine Ausnahme ist eine **Handlung mit Grund**, kein Nebeneffekt.

        Geprueft an der Regel selbst und nicht an der heutigen (leeren) Liste:
        Sonst bewiese der Test nur, dass eine leere Liste keine Fehler enthaelt.
        """
        from app.oracle import router_agent

        monkeypatch.setattr(
            router_agent, "AGENT_REALM_AUSNAHMEN", {ORACLE_SOLUTION_PATH: "  "}
        )

        with pytest.raises(router_agent.AgentRealmError, match="ohne Grund"):
            router_agent.geschuetzte_pfade()

    def test_eine_ausnahme_auf_eine_unbekannte_route_bricht_den_start_ab(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Ein Eintrag, der auf nichts zeigt, ist eine tote Zeile.

        Beim naechsten Umbenennen einer Route wuerde aus ihr stillschweigend
        entweder eine Route ohne Ausnahme oder eine Ausnahme ohne Route — und
        beides faellt niemandem auf, solange es nur eine Zeile ist.
        """
        from app.oracle import router_agent

        monkeypatch.setattr(router_agent, "AGENT_REALM_AUSNAHMEN", {"/gibt-es-nicht": "Grund"})

        with pytest.raises(router_agent.AgentRealmError, match="nicht hat"):
            router_agent.geschuetzte_pfade()

    def test_eine_eingetragene_ausnahme_faellt_wirklich_aus_dem_schutz(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Die Gegenrichtung zu den beiden darueber: Die Liste **wirkt** auch.

        Ohne diese Zeile waere `AGENT_REALM_AUSNAHMEN` nur ein Feld, das zwei
        Fehlermeldungen ausloest — und der Beleg fehlte, dass ein Eintrag mit
        Grund die Route tatsaechlich aus `geschuetzte_pfade()` nimmt.
        """
        from app.oracle import router_agent

        vorher = router_agent.geschuetzte_pfade()
        assert ORACLE_SAVE_SOLUTION_PATH in vorher

        monkeypatch.setattr(
            router_agent, "AGENT_REALM_AUSNAHMEN", {ORACLE_SAVE_SOLUTION_PATH: "nur zum Nachweis"}
        )
        nachher = router_agent.geschuetzte_pfade()

        assert nachher == vorher - {ORACLE_SAVE_SOLUTION_PATH}
        assert router_agent.alle_pfade() == vorher, "die Ratengrenze verliert nichts"


class TestDieMusteruebersetzungIstStarlettesEigene:
    """**Die Gegenprobe zu B-1, als Test statt als Handgriff im Bericht.**

    Der Review hat zwei Routen in `router_agent.py` gebaut, die die frühere,
    eigene Musteruebersetzung nicht abbildete, und gemessen: `/solution-sub_realm`
    antwortete **200 mit Loesung und CORS-Freigabe**, ohne Secret. Rot wurden nur
    Listen-Gleichheiten.

    Diese Klasse haelt denselben Sachverhalt fest, ohne den Produktionsrouter
    anzufassen: Sie prueft die drei Pfadformen gegen `Pfadmuster` und gegen die
    beiden Middlewares, die daran haengen. Eine Gegenprobe, die nur im Bericht
    steht, verfaellt mit dem naechsten Umbau; diese laeuft bei jedem `pytest` mit.
    """

    #: Die drei Formen, die Starlettes Routengrammatik zulaesst.
    #:
    #: Die erste bildete die frühere Uebersetzung ab, die zweite zufaellig
    #: (`{…:path}` ist ein ganzes Segment), die dritte **nicht** — und das war
    #: die offene.
    FORMEN = (
        ("/get-solution/{subexerciseId}", "/get-solution/sub_realm"),
        ("/get-solution-raw/{subexerciseId:path}", "/get-solution-raw/sub_realm"),
        ("/solution-{subexerciseId}", "/solution-sub_realm"),
    )

    def test_es_gibt_drei_formen_zu_pruefen(self) -> None:
        """Geleert waeren beide Zusicherungen darunter gegenstandslos."""
        assert len(self.FORMEN) == 3

    def test_jede_form_wird_von_ihrem_eigenen_pfad_getroffen(self) -> None:
        from app.core.middleware import Pfadmuster

        for schablone, pfad in self.FORMEN:
            assert pfad in Pfadmuster([schablone]), schablone

    def test_der_parameter_wird_aus_jeder_form_gelesen(self) -> None:
        """Er ist der Zaehlschluessel der Ratengrenze.

        Ohne ihn faellt eine Route stillschweigend auf die globale Grenze zurueck
        — kein Loch, aber eine schwaechere Grenze, als die Doku behauptet.
        """
        from app.core.middleware import Pfadmuster

        for schablone, pfad in self.FORMEN:
            assert Pfadmuster([schablone]).parameter(pfad) == "sub_realm", schablone

    def test_der_parameter_frisst_weiterhin_genau_ein_segment(self) -> None:
        """Die Gegenrichtung: Die Umstellung darf nicht mehr fangen als vorher.

        Ein `{x}` ohne Konverter bleibt segmentgenau — sonst zoege jeder laengere
        Pfad in den Agent-Realm, und `GET /api/exercises/x/y` waere plotzlich
        secretpflichtig.
        """
        from app.core.middleware import Pfadmuster

        muster = Pfadmuster(["/get-solution/{subexerciseId}"])

        assert "/get-solution/a/b" not in muster
        assert "/get-solution/" not in muster
        assert "/get-solution" not in muster

    def test_konkret_trifft_jede_form(self) -> None:
        """Der Helfer des Tests darueber — sonst prueft er Pfade, die es nicht gibt."""
        for schablone, pfad in self.FORMEN:
            assert konkret(schablone) == pfad
