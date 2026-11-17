"""Health- und Readiness-Endpunkte.

Die Trennung ist bewusst und folgt TASK.md §5A:

`/health/live`  — Der Prozess lebt. Keine Konfigurationsprüfung, kein Storage,
                  kein Netz. Ein Orchestrator darf daraus schließen, ob er den
                  Container neu starten muss, nicht ob er Verkehr schicken soll.

`/health/ready` — Konfiguration und lokale Ports sind initialisierbar: Settings
                  gültig, **Datenbank erreichbar**, Enginezustand bekannt.
                  Ausdrücklich **kein** Modell- oder Providernetzaufruf; der
                  wäre teuer und würde bei jedem Fremdfehler Neustarts auslösen.

Bis Auftrag 30 wurde hier statt der Datenbank der **Sessionspeicher** berührt.
Er lag im Prozess und konnte gar nicht ausfallen — die Prüfung war eine
Gewohnheit, keine Auskunft. Mit dem Sitzungsmodell (Redesign §9.1) ist er
entfallen, und an seine Stelle tritt der Speicher, den es wirklich gibt: Ohne
Datenbank hat der Host keinen Systemprompt, keine Zeitgrenzen und keine
Aufgaben.

Seit Auftrag 18 meldet `modules` genau ein Modul: `oracle`. Der frühere Eintrag
`ocr` ist mit dem OCR-Übersetzerdienst aus diesem Host gegangen.

Auftrag 22 ergänzt genau eine Angabe: `agentRealm`. Sie sagt, **ob** der
Agent-Realm mit einem konfigurierten Secret läuft — niemals seinen Wert, seine
Länge oder ein Fragment davon. Das Feld ist ein Aufzählungswert und kein
Freitext, damit dort gar kein Wert stehen *kann*.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Request, Response

from app.contracts.common import CamelModel, InstanceView
from app.core.config import OracleBranch, Settings
from app.core.errors import ErrorCode, error_responses
from app.core.instance import InstanceIdentity, view_of
from app.core.module_state import ModuleState
from app.core.version import HOST_VERSION

router = APIRouter(tags=["health"])

#: Zustand des Agent-Realms in der Readiness-Antwort.
#:
#: `configured` — ein Secret aus der Umgebung, lang genug.
#: `generated`  — Ersatzwert; der Realm ist **ungesichert** und heisst hier so.
#:
#: Zwei Werte, keine Zahl und kein Text: Ein Freitextfeld wäre die Stelle, an
#: der eines Tages „letzte 4 Zeichen" oder „Länge 43" stünde.
AgentRealmState = Literal["configured", "generated"]

#: State of the admin realm in the readiness answer (order 43 §3).
#:
#: `configured` — a key from the environment, long enough.
#: `generated`  — a key generated for this process and printed once at start.
#: `off`        — no `TIH_ADMIN_PORT`: there is no console and no door.
#:
#: The third value goes beyond the wording of the order, which names the first
#: two "as for the agent realm". The agent realm always exists; the admin realm
#: exists only with its port. Reporting `generated` for a host that generated
#: nothing, or `configured` for a door that is not there, would be the answer
#: looking better informed than the host. An enumeration and no free text, for
#: the reason given above: there *can* be no value, length or fragment in it.
AdminRealmState = Literal["off", "configured", "generated"]


class LiveResponse(CamelModel):
    status: Literal["live"]
    version: str


class ReadyResponse(CamelModel):
    status: Literal["ready", "not_ready"]
    version: str
    environment: str
    modules: dict[str, ModuleState]
    #: Ob der Agent-Realm gesichert ist — nie womit.
    agent_realm: AgentRealmState
    #: Aus welchem Zweig eine Oracle-Antwort käme (Auftrag 25a §3.2).
    #:
    #: `replay` heißt: offline, kein Schlüssel, $0. `anthropic` heißt: Der Host
    #: gäbe für den nächsten Lauf Geld aus. Das ist die Angabe, nach der man
    #: sucht, wenn ein Ergebnis überrascht — und sie steht hier, weil eine
    #: Logzeile beim Start eine Stunde später niemand mehr findet.
    #:
    #: Ein Aufzählungswert wie `agentRealm` und kein Freitext: Dort kann kein
    #: Schlüssel und kein Fragment stehen, auch nicht versehentlich.
    oracle_branch: OracleBranch
    #: Whether the admin realm is secured, generated or not there — never with what.
    admin_realm: AdminRealmState
    #: Who this process is: `instance.id` and `instance.label` (order 43 §5).
    #: The same object that every log line carries and `GET /api/instance` shows.
    instance: InstanceView
    #: Klartextgründe, wenn etwas fehlt. Enthält keine Werte aus der Konfiguration.
    reasons: list[str]


@router.get("/health/live", response_model=LiveResponse, summary="Prozess lebt.")
async def live() -> LiveResponse:
    return LiveResponse(status="live", version=HOST_VERSION)


@router.get(
    "/health/ready",
    response_model=ReadyResponse,
    summary="Konfiguration und lokale Ports sind initialisierbar.",
    responses=error_responses(ErrorCode.SERVICE_NOT_READY),
)
async def ready(request: Request, response: Response) -> ReadyResponse:
    antwort = readiness(request.app)
    if antwort.status != "ready":
        response.status_code = 503
    return antwort


def readiness(app: Any) -> ReadyResponse:
    """The readiness answer of a built app — **the one place it is computed**.

    A function next to the route since order 43: the admin console shows the
    first three of its seven lamps from exactly this answer (`app/admin/lamps.py`).
    A second computation there would be a second truth about what "ready" means;
    this way the lamp and `curl …/health/ready` cannot disagree.

    `app` is typed widely so that this file stays free of a dependency on how the
    caller got hold of it — it needs an object with `.state`.
    """
    settings: Settings = app.state.settings
    reasons: list[str] = list(settings.check_production_safety())

    oracle_engine = app.state.oracle_engine

    modules = {
        # Ein nicht konfiguriertes Oracle ist bis zur Providerfreigabe der
        # Normalzustand und darf die Betriebsbereitschaft des Hosts nicht
        # verhindern: Sessions, Zustand und Transport laufen unabhängig davon.
        # Der Zustand wird gemeldet, nicht beschönigt.
        "oracle": ModuleState(
            ready=oracle_engine.available,
            engine=oracle_engine.provider or "not_configured",
            mock=False,
        ),
    }

    try:
        # Berührt die Datenbank wirklich, statt ihre Existenz anzunehmen: Eine
        # geschlossene Verbindung oder eine entzogene Datei fällt erst bei einer
        # Anweisung auf, nicht beim Nachsehen, ob ein Attribut gesetzt ist.
        app.state.datenbank.eine_zeile("SELECT 1")
    except Exception:  # noqa: BLE001 - der Grund gehört nicht in die Antwort.
        reasons.append("Datenbank ist nicht erreichbar.")

    # `getattr` mit Vorgabe, weil `ReadyResponse` auch aus einer App gelesen
    # werden kann, die nicht durch `create_app()` gegangen ist (Tests, die nur
    # den Router einhängen). Die konservative Vorgabe ist der ungesicherte
    # Zustand: Wer nichts weiss, meldet nicht „gesichert".
    gesichert = bool(getattr(app.state, "agent_realm_secured", False))

    # Dieselbe konservative Vorgabe wie beim Agent-Realm: Wer nichts weiss,
    # meldet den kostenlosen Zweig — nie „wir geben Geld aus".
    zweig: OracleBranch = getattr(app.state, "oracle_branch", "replay")

    # The conservative default here is "there is no door": an app that knows
    # nothing about an admin realm has none (`ADMIN_DOOR` in the middleware).
    admin_realm: AdminRealmState = getattr(app.state, "admin_realm_state", "off")

    # **No default for the name.** `create_app()` binds it or stops the start;
    # an app without one is a programming error and fails loudly right here,
    # instead of answering under a name nobody gave it (`app/core/instance.py`).
    identity: InstanceIdentity = app.state.instance

    return ReadyResponse(
        status="ready" if not reasons else "not_ready",
        version=HOST_VERSION,
        environment=settings.environment,
        modules=modules,
        agent_realm="configured" if gesichert else "generated",
        oracle_branch=zweig,
        admin_realm=admin_realm,
        instance=view_of(identity),
        reasons=reasons,
    )
