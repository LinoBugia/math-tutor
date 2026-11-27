"""App-Factory des Tutor Intelligence Host.

Eine Factory, keine globale App: Tests brauchen mehrere Instanzen mit
unterschiedlicher Konfiguration (CORS, Produktionsmodus, Timeouts, Uhr), und ein
Modulglobal ließe sich nur über Umgebungsvariablen und Importreihenfolge
beeinflussen — die Ursache schwer auffindbarer Testabhängigkeiten.

Das Modulattribut `app` am Dateiende existiert allein für `uvicorn app.main:app`
und ruft dieselbe Factory.
"""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse

from app.admin.gate import AdminDoorError
from app.admin.lamps import http_outer_probe
from app.admin.router import (
    START_RECONSULT_PATH,
    START_SOLVE_PATH,
    admin_paths,
    checked_purposes,
    checked_writing_routes,
)
from app.admin.router import router as admin_router
from app.admin.setting import checked_registers as checked_setting_registers
from app.admin.workshop import STARTING_EXCHANGE_MARGIN_SECONDS, AgentCredential
from app.aussen import AeussererWegError, pruefe_realmgrenze
from app.core import health, shutdown
from app.core.config import Settings, get_settings
from app.core.context import REQUEST_ID_HEADER, get_request_id
from app.core.errors import ERROR_CONTRACT, STATUS, ErrorCode, ErrorEnvelope, HostError
from app.core.health import AdminRealmState
from app.core.ids import Clock, IdFactory, RandomIdFactory, SystemClock
from app.core.instance import INSTANCE_ID_KEY, INSTANCE_LABEL_KEY, InstanceIdentity
from app.core.logging import bind_instance, configure_logging, get_logger
from app.core.middleware import (
    AdminRealmMiddleware,
    AgentRealmMiddleware,
    BodySizeLimitMiddleware,
    RealmScopedCorsMiddleware,
    RequestContextMiddleware,
    TimeoutMiddleware,
)
from app.core.rate_limit import Fensterzaehler
from app.core.version import HOST_VERSION
from app.oracle.composition import ProviderZweigError, shutdown_oracle_module
from app.oracle.engine import NotConfiguredOracleEngine, OracleEngine
from app.oracle.router_agent import (
    ORACLE_SAVE_SOLUTION_PATH,
    ORACLE_SOLUTION_PATH,
    alle_pfade,
    geschuetzte_pfade,
)
from app.oracle.router_agent import router as oracle_agent_router
from app.oracle.router_client import router as oracle_client_router
from app.oracle.save_solution import SAVE_EVENT
from app.oracle.symbol_catalog_view import catalog_speech
from app.oracle.tutor_voice import TutorAccess, TutorVoiceProvider, build_tutor_voice
from app.oracle.zeitschichten import Zeitstaffel, zeitstaffel_aus_konfiguration
from app.storage.datenbank import (
    DatabasePermissionError,
    Datenbank,
    aufloesen,
    check_file_permissions,
    verbinde,
)
from app.storage.keystore import AGENT_SECRET, KeyStore, resolve
from app.storage.konfiguration import CLIENT_FLOW_ROWS, Konfiguration
from app.storage.migrationen import pruefe_version
from app.storage.symbol_catalog import demand_catalog
from app.storage.transkript import REGISTER, oeffne_schreiber

logger = get_logger("tih.app")

#: The logger the oracle's lines go to — the one `app/oracle/save_solution.py`
#: writes its line per save with. A rejected save goes to the same place.
oracle_logger = get_logger("tih.oracle")

#: `LONG_POLL_ZUSCHLAG_SECONDS` stand bis Auftrag 25a hier. Er gehoert zur
#: Zeitstaffel und steht jetzt bei ihr (`app/oracle/zeitschichten.py`) — samt der
#: Ordnungspruefung, die ihn ueberhaupt erst zu einer Zusage macht.

#: Laenge des Ersatz-Secrets ausserhalb von production, in Bytes vor der
#: URL-sicheren Kodierung. 32 Bytes ergeben 43 Zeichen.
ERSATZ_SECRET_BYTES = 32


class ProductionConfigError(RuntimeError):
    """Der Produktionsmodus wurde mit unsicherer Konfiguration gestartet.

    Bewusst ein Startabbruch statt einer Warnung: eine Wildcard-CORS-Regel oder
    eingeschaltete Debug-Doku fällt im Log nicht auf, in einem gescheiterten
    Deployment sofort.
    """


def build_oracle_engine(settings: Settings) -> OracleEngine:
    """Welle A liefert immer den nicht konfigurierten Zustand."""
    return NotConfiguredOracleEngine(provider=settings.oracle.provider)


def bestimme_agent_secret(settings: Settings) -> tuple[str, bool]:
    """Liefert das geltende Agent-Secret und ob der Realm damit gesichert ist.

    In production kommt diese Funktion nur mit konfiguriertem Secret ueberhaupt
    zum Zug: `check_production_safety()` hat den Start sonst schon abgebrochen.

    Ausserhalb von production wird ein **Ersatzwert** erzeugt, wenn keiner
    konfiguriert ist. Ausdruecklich ein erzeugter und kein fester: Ein im Code
    stehender Vorgabewert waere ein Secret, das jeder kennt, der das Repository
    liest — und er wuerde eines Tages in ein Deployment wandern, das
    `TIH_ENVIRONMENT` nicht gesetzt hat.

    Der Ersatzwert wird deutlich geloggt, **einschliesslich seines Werts**. Das
    ist hier richtig und nicht ein Bruch der Secretregel: Der Wert lebt nur im
    Prozess, gilt nur bis zum naechsten Neustart und ist ohne Ausgabe fuer
    niemanden benutzbar — ein Entwickler koennte den Agent-Realm sonst gar nicht
    ansprechen. Der Realm gilt in diesem Zustand als **ungesichert** und meldet
    das an `/health/ready`.
    """
    if settings.agent_secret_configured and settings.agent_secret is not None:
        return settings.agent_secret.get_secret_value().strip(), True
    return secrets.token_urlsafe(ERSATZ_SECRET_BYTES), False


def resolve_admin_key(settings: Settings) -> tuple[str | None, AdminRealmState]:
    """The key of the admin realm and the state the readiness answer reports.

    After the pattern of `bestimme_agent_secret()`, because that pattern is
    checked (order 43 §3) — with one difference: **the admin realm exists only
    with its door.** Without `TIH_ADMIN_PORT` there is no console, no key is
    generated, and nothing can open an admin path (`AdminRealmMiddleware` holds
    a value nobody learns).

    With the door and without a configured key, outside of production, a key is
    **generated** for this process. In production this branch is unreachable:
    `check_production_safety()` has stopped the start before.

    **Unlike the agent secret, the generated key is not logged.** Order 43 §3:
    the key stands in no log line. `app/server.py` *prints* it once at start,
    together with the finished URL — the one terminal moment that remains.
    """
    if settings.admin_port is None:
        return None, "off"
    if settings.admin_secret_configured and settings.admin_secret is not None:
        return settings.admin_secret.get_secret_value().strip(), "configured"
    return secrets.token_urlsafe(ERSATZ_SECRET_BYTES), "generated"


class DatenbankPflichtError(RuntimeError):
    """Der Host wurde ohne Datenbank gestartet.

    **Bis Auftrag 27 war sie optional, seit Auftrag 28 ist sie Pflicht.** Das ist
    die unmittelbare Folge von Grundsatz K: Prompttexte, Zeitzahlen,
    Ratengrenzen, Kostendeckel, Symbolklassen und die Aufgaben selbst stehen in
    der Tabelle. Ein Host ohne Datenbank hat keinen Systemprompt — und ein
    Oracle ohne Systemprompt ist kein Oracle mit weniger Funktionen, sondern
    eines mit unbekanntem Verhalten.

    Ein Startabbruch und kein Weiterlaufen mit Vorgabewerten: Genau das waere
    das stille Ersatzverhalten, das Grundsatz K ausschliesst.
    """


def _oeffne_datenbank(
    settings: Settings, *, clock: Clock, id_factory: IdFactory
) -> Datenbank:
    """Oeffnet die Datenbank, prueft ihre Version und schaltet `runs` ein.

    Drei Lagen, drei laute Antworten:

    **Kein Pfad konfiguriert.** Startabbruch mit der Anlegeanweisung.

    **Pfad konfiguriert, Datei fehlt.** Startabbruch — ausdruecklich **kein**
    Anlegen: Eine frisch angelegte Datenbank haette eine leere
    `prompts`-Tabelle, und ein Host, der auf ihr laeuft, saehe wie ein Host mit
    Prompts aus, waere aber einer ohne.

    **Datei da, aber falsche Version.** Startabbruch (Auftrag 27 §5.3).
    """
    REGISTER.loesche()
    if settings.db_path is None:
        raise DatenbankPflichtError(
            "Kein TIH_DB_PATH konfiguriert. Seit Auftrag 28 stehen Prompts, "
            "Zeitgrenzen, Kostendeckel und Aufgaben in der Datenbank; ohne sie "
            "hat der Host keinen Systemprompt. Anlegen mit: "
            "python -m tools.datenbank init"
        )

    ziel = aufloesen(settings.db_path)
    if not ziel.exists():
        raise DatenbankPflichtError(
            f"Keine Datenbank unter dem konfigurierten Pfad ({ziel}). Sie wird "
            f"ausdruecklich nicht angelegt: eine leere Datei haette keine "
            f"Prompts. Anlegen mit: python -m tools.datenbank init"
        )

    # **Before the file is opened** (order 45 §5): a database everybody on this
    # machine can read is refused in every environment. It holds solutions in
    # clear text, and since order 45 the console can put the agent secret and
    # the provider key into it. Unconditional on purpose — a check that only
    # looked for stored keys would pass at start and miss the key entered an
    # hour later.
    rechteprobleme = check_file_permissions(ziel)
    if rechteprobleme:
        raise DatabasePermissionError(" ".join(rechteprobleme))

    datenbank = verbinde(ziel, anlegen=False)
    try:
        pruefe_version(datenbank)
    except Exception:
        datenbank.schliessen()
        raise
    REGISTER.setze(oeffne_schreiber(datenbank, ids=id_factory, clock=clock))
    return datenbank


def create_app(
    settings: Settings | None = None,
    *,
    clock: Clock | None = None,
    id_factory: IdFactory | None = None,
    oracle_engine: OracleEngine | None = None,
    tutor_voice: TutorVoiceProvider | None = None,
) -> FastAPI:
    """Baut eine vollständig konfigurierte Anwendung.

    Alle Fremdabhängigkeiten (Uhr, IDs, Engines) sind einsetzbar. Das ist der
    Grund, warum Ablauffristen und Request-IDs in Tests exakt geprüft werden
    können, ohne zu warten oder zu raten.

    `tutor_voice` (order 54): the provider behind the tutor token and the
    read-aloud. Tests put a fake in; without one the process builds the real
    ElevenLabs client — **if** a key was resolved at start, and none otherwise
    (`app/oracle/tutor_voice.build_tutor_voice`).
    """
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)

    problems = settings.check_production_safety()
    if problems:
        raise ProductionConfigError("; ".join(problems))
    if settings.cors_allow_credentials and "*" in settings.cors_allow_origins:
        # Auch außerhalb von production unzulässig: Browser lehnen die Kombination
        # ab, und sie stünde im Widerspruch zur Allowlist-Regel des Projekts.
        raise ProductionConfigError("cors_allow_credentials mit '*' ist unzulaessig.")

    # Zwei Startabbrüche aus Auftrag 25a, beide in **jeder** Umgebung und nicht
    # nur in production — anders als die CORS-Regeln oben.
    #
    # Die Zeitstaffel, weil ein Host mit verdrehter Ordnung nicht „etwas
    # ungünstig konfiguriert" ist: Er antwortet immer mit einem Transportfehler,
    # wo er einen Fachzustand kennt (Befund B-3).
    #
    # Der Providerzweig, weil ein echter Zweig ohne Schlüssel sonst still auf
    # `replay` zurückfiele — und jemand auf eine Antwort wartete, die nie kommt.
    #
    # **Since order 45 the key and the model id may also stand in the database**
    # (`app/storage/keystore.py`), so the verdict can only be final once the
    # database has been asked — further down, on the resolved settings. Where no
    # database is configured at all, nothing else could hold them, and the abort
    # comes here as before: a host without `TIH_DB_PATH` and with a real branch
    # that lacks its key should hear about the key, not only about the path.
    zweigprobleme = settings.check_provider_branch()
    if zweigprobleme and settings.db_path is None:
        raise ProviderZweigError(" ".join(zweigprobleme))

    # Der dritte Startabbruch, seit Auftrag 31: der aeussere Weg. Fielen innerer
    # und aeusserer Port zusammen, gaebe es den Unterschied nicht mehr, den sie
    # tragen — und ein Tunnel auf den falschen Port stellte den ganzen
    # Client-Realm ins offene Netz.
    #
    # **Er steht hier und nicht als `model_validator` auf `Settings`.** Ein
    # Modellvalidator, der wirft, laesst pydantic `input_value=` mit dem
    # gesamten Eingabedict in die Meldung schreiben — samt `TIH_AGENT_SECRET`
    # im Klartext (`Settings.check_aeusseren_weg`, gemessen am 2026-09-09).
    wegprobleme = settings.check_aeusseren_weg()
    if wegprobleme:
        raise AeussererWegError(" ".join(wegprobleme))

    # The fourth start abort, since order 43: the admin door. It binds to
    # 127.0.0.1 and to nothing else, and its port is neither the inner nor the
    # outer one. A method and no `model_validator`, for the reason given above.
    admin_door_problems = settings.check_admin_door()
    if admin_door_problems:
        raise AdminDoorError(" ".join(admin_door_problems))

    clock = clock or SystemClock()
    id_factory = id_factory or RandomIdFactory()

    # Die Datenbank steht **vor** der Middleware, weil die Zeitgrenzen und
    # Ratengrenzen aus ihr kommen (Grundsatz K). Sie im Lifespan zu oeffnen
    # hiesse, die Kette mit Vorgabewerten zu bauen und danach zu erfahren, dass
    # andere gelten — also mit Zahlen, die nie jemand gesetzt hat.
    datenbank = _oeffne_datenbank(settings, clock=clock, id_factory=id_factory)
    try:
        # **The environment beats the database** (order 45 §5) — decided once,
        # here, per key. From this line on `settings` is the resolved copy: what
        # the environment holds is untouched, what it lacks comes from the
        # `secrets` table. `check_production_safety()` above ran on the
        # environment alone and stays what it was: in `production` the agent
        # secret is exported, or the host does not start.
        resolution = resolve(settings, KeyStore(datenbank))
        settings = resolution.settings
        zweigprobleme = settings.check_provider_branch()
        if zweigprobleme:
            raise ProviderZweigError(
                " ".join(zweigprobleme)
                + " Neither the environment nor the key store of the console holds it."
            )
        konfiguration = Konfiguration(datenbank)
        staffel = zeitstaffel_aus_konfiguration(konfiguration)
        # Who this process is (order 43 §5) — read with the checked reader, once,
        # and bound for the lifetime of the process. On a database that predates
        # the two rows this raises `KonfigurationsError`, whose message names
        # `python -m tools.datenbank konfiguration-anlegen`, and the start stops:
        # a missing row is a finding, not an occasion for a default name.
        instance = InstanceIdentity(
            id=konfiguration.text(INSTANCE_ID_KEY),
            label=konfiguration.text(INSTANCE_LABEL_KEY),
        )
        # The switch of order 46 §7.1 is read **per request**, when module C would
        # write a revision on top of a curated version — and the oracle module
        # composes itself lazily, at the first request. Without this line a
        # database migrated to step 7 without `konfiguration-anlegen` starts, and
        # every such reconsult falls to the safe side with a warning nobody reads
        # (found when the manual was driven). Asked once here, with the checked
        # reader: the value is thrown away, the finding is not.
        konfiguration.auswahl("reconsult.revise_curated")
        # The rows of the client flow (order 54) — the Markdown limit, the agent
        # id, the silence limit, the read-aloud limit and, since order 56c, how
        # long the agent's voices are remembered (voice and model themselves are
        # no rows any more: the agent has them). All are
        # read **per request**; asked here once for the reason given above: a
        # database without `konfiguration-anlegen` stops at the start instead of
        # at the first request, and a row outside its range stops it too.
        for key in CLIENT_FLOW_ROWS:
            konfiguration.lies(key)
        # The symbol catalog (order 49). Module A reads its class block from it
        # at every run, the palette of the client comes from it, and so does
        # what the read-aloud says for a sign. A database that was migrated to
        # step 10 and not imported has **empty** symbol tables: module A would
        # pay for a vision run whose every class the output check throws away.
        # Asked here — is there a catalog, are all class lists in its
        # vocabulary, do the base symbols and the stage rule hold —, and the
        # refusal names the command (`python -m tools.datenbank
        # symbol-catalog-import`).
        demand_catalog(datenbank, konfiguration)
    except Exception:
        REGISTER.loesche()
        datenbank.schliessen()
        raise
    # From here on every log line carries the name (`app/core/logging.py`).
    bind_instance(instance.id, instance.label)

    agent_secret, realm_gesichert = bestimme_agent_secret(settings)
    admin_key, admin_realm_state = resolve_admin_key(settings)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        # Zweig und Zeitstaffel gehoeren in die Startzeile: Nach einem
        # unerwarteten Ergebnis ist die erste Frage „lief das echt oder gegen
        # Replay, und mit welchen Zeitgrenzen?". Beides ist ein Name und zwei
        # Zahlen — kein Schluessel, kein Fragment.
        #
        # Seit Auftrag 27 steht der Zweig als **Feld** daneben und nicht mehr nur
        # im Meldungstext: `SAFE_FIELDS` in `app/core/logging.py` war in 25a
        # gesperrt und hat den Eintrag jetzt (25a §12.5). Im Meldungstext bleibt
        # er trotzdem, weil eine Logansicht ohne Feldspalten sonst nichts saehe.
        logger.info(
            "startup oracle_branch=%s provider_budget=%.1fs route_timeout=%.1fs",
            settings.oracle.branch,
            staffel.providerbudget_sekunden,
            staffel.routengrenze_sekunden,
            extra={
                "event": "startup",
                "environment": settings.environment,
                "engine": application.state.oracle_engine.provider or "not_configured",
                "oracle_branch": settings.oracle.branch,
                "transkripte": "ein" if REGISTER.eingeschaltet else "aus",
            },
        )
        if not realm_gesichert:
            # WARNING und nicht INFO: Diese Zeile soll in einer Logansicht
            # auffallen, die auf Warnungen gefiltert ist. Ein ungesicherter
            # Agent-Realm ist der Zustand, in dem eine Musterloesung an jeden
            # herausgeht, der die Sitzungskennung kennt.
            #
            # Sie steht im **Lifespan** und nicht in der Factory: `create_app()`
            # laeuft bei jedem Import dieses Moduls einmal fuer das
            # Modulattribut `app` — und jede Testdatei, die `create_app`
            # importiert, haette sonst eine Warnung samt Ersatzwert erzeugt, der
            # nie benutzt wird. Der Lifespan laeuft genau fuer den Prozess, der
            # wirklich bedient.
            #
            # Der Ersatzwert steht im Klartext darin, und das ist Absicht: Ohne
            # ihn koennte ein Entwickler den Agent-Realm gar nicht ansprechen.
            # In production ist dieser Zweig unerreichbar — dort bricht der
            # Start ohne konfiguriertes Secret ab.
            logger.warning(
                "Agent-Realm UNGESICHERT: kein TIH_AGENT_SECRET konfiguriert. "
                "Ersatzwert nur fuer diesen Prozess: %s",
                agent_secret,
                extra={
                    "event": "agent_realm_unsecured",
                    "environment": settings.environment,
                    "reason": "generated_agent_secret",
                },
            )
        # A new lifespan: whatever an earlier app of this process did is over
        # (`app/core/shutdown.py` — many apps start and stop in the test suite).
        shutdown.clear()
        try:
            yield
        finally:
            # From here on a cancelled provider run was cancelled by the shutdown,
            # and its `runs` row says so (order 54b). `app/server.py` has set this
            # already at the first signal; this line is for every other way of
            # running the app.
            shutdown.begin()
            # Erst die laufende Fachaufgabe, dann die Sitzungen: Ein
            # Hintergrund-Solve, der noch schreiben will, soll das auf einem
            # Zustand tun, den es noch gibt. Ein abgebrochener Lauf endet auf
            # `failed` statt auf einem `pending`, das nie endet.
            abgebrochen = await shutdown_oracle_module(application)
            # The ElevenLabs client this process built — a provider handed in
            # belongs to whoever handed it in.
            if built_voice is not None:
                await built_voice.aclose()
            # Erst danach die Datenbank: Ein abgebrochener Hintergrundlauf
            # schreibt seine letzte `runs`-Zeile noch, und sie soll auf einer
            # offenen Verbindung landen.
            #
            # **CORRECTED IN ORDER 54b.** Until then the sentence above was not
            # true: `ProviderGateway.run()` wrote no row for a cancelled attempt,
            # and a run cut off here vanished from `runs` — measured in four
            # scenarios before 54b, zero rows each time. Since 54b the gateway
            # writes it, with the reason `cancelled:host_shutdown`
            # (`app/oracle/provider_runner.py`), and it lands here, on the open
            # connection. `app/server.py` runs this lifespan itself and ends it
            # only after every listener has finished, so a row of a request that
            # the grace period cut off lands here too.
            #
            # **Das Aufraeumen der Sitzungen steht seit Auftrag 30 nicht mehr
            # dazwischen.** Es gab hier zwei Speicher — die In-Memory-Sitzungen
            # und die Datenbank —, und nur einer von beiden hat je etwas
            # gehalten. Mit dem Sitzungsmodell (Redesign §9.1) ist der erste
            # entfallen.
            REGISTER.loesche()
            datenbank.schliessen()
            logger.info(
                "shutdown",
                extra={
                    "event": "shutdown",
                    "error_count": abgebrochen,
                },
            )

    application = FastAPI(
        title="Tutor Intelligence Host",
        version=HOST_VERSION,
        summary="Oracle, Sessions und Zustand des AI Math Tutor.",
        lifespan=lifespan,
        docs_url="/docs" if settings.openapi_enabled else None,
        redoc_url="/redoc" if settings.openapi_enabled else None,
        openapi_url="/openapi.json" if settings.openapi_enabled else None,
    )

    # Die geschuetzte Pfadliste wird aus dem Agent-Router **abgeleitet**, nicht
    # von Hand gepflegt: alle seine Routen minus der benannten Ausnahmen. Eine
    # neue Route in `router_agent.py` ist damit geschuetzt und von CORS
    # ausgenommen, ohne dass jemand daran denkt (Auftrag 29a §2).
    #
    # `geschuetzte_pfade()` prueft dabei die Ausnahmeliste und bricht den Start
    # ab, wenn sie einen Pfad nennt, den es nicht gibt, oder einen ohne Grund.
    # Der Abbruch steht hier und nicht in einer Warnung, weil eine Ausnahmeliste,
    # die auf nichts zeigt, eine Zusage ist, die niemand mehr nachpruefen kann.
    agent_realm_paths = geschuetzte_pfade()
    # The third realm, derived the same way: every route of the admin router,
    # without exceptions. `checked_purposes()` stops the start if one of them
    # carries no purpose or the register names a route that is not there.
    admin_realm_paths = admin_paths()
    checked_purposes(admin_realm_paths)
    # Since order 44 some admin routes write. They are a named list with a
    # reason each, and every one of them answers to POST alone — or the host
    # does not start (`checked_writing_routes()`).
    checked_writing_routes()
    # Since order 45 some of them set configuration rows. Which rows the console
    # does not set, and when a changed row takes effect, are registers over the
    # rows of the table — a row they name and the code does not have stops the
    # start (`app/admin/setting.py`).
    checked_setting_registers()

    application.state.settings = settings
    application.state.clock = clock
    application.state.id_factory = id_factory
    application.state.agent_realm_paths = agent_realm_paths
    application.state.agent_realm_secured = realm_gesichert
    application.state.admin_realm_paths = admin_realm_paths
    application.state.admin_realm_state = admin_realm_state
    # Only ever the **generated** key, and only so that `app/server.py` can print
    # it once with the finished URL. A configured key is held by the middleware
    # and by `Settings` (as `SecretStr`) and stands nowhere else.
    application.state.admin_generated_key = (
        admin_key if admin_realm_state == "generated" else None
    )
    application.state.instance = instance
    # How lamps 4 and 5 of the console knock at the outer listener — `None`
    # without an outer way, and then they say "not checked" (`app/admin/lamps.py`).
    application.state.admin_outer_probe = (
        None
        if settings.public_port is None
        else http_outer_probe(settings.public_host, settings.public_port)
    )
    # The agent secret for the probes of the workshop (order 44 §5): they run
    # inside the host and attach it themselves. The object **uses** the value
    # and has no way to give it out — the console shows its fingerprint and
    # where it comes from, never the value.
    application.state.admin_agent_credential = AgentCredential(
        agent_secret,
        configured=realm_gesichert,
        # `environment` or `database` — a generated secret has neither.
        origin=resolution.keys[AGENT_SECRET].origin if realm_gesichert else "generated",
    )
    # Where each of the four keys of **this process** came from, and its
    # fingerprint — never a value (order 45 §5). The console shows it next to
    # what the table holds now, which takes effect at the next start.
    application.state.keys_in_effect = resolution.keys
    # Aus welchem Zweig eine Antwort kaeme, muss am Lauf erkennbar sein
    # (Auftrag 25a §3.2): hier fuer `/health/ready`, unten in der Startzeile.
    # Der Name des Zweigs, niemals ein Schluessel.
    application.state.oracle_branch = settings.oracle.branch
    application.state.zeitstaffel = staffel
    application.state.datenbank = datenbank
    application.state.konfiguration = konfiguration
    application.state.oracle_engine = oracle_engine or build_oracle_engine(settings)
    # The tutor's access (order 54 §3, §4): built once, from the **resolved**
    # settings — a key stored in the console applies at the next start, like
    # every key of order 45. Without a key there is no provider, and both routes
    # say by name what is missing. The rows (agent id, limits) are read per
    # request; how the catalog speaks (order 49 §4) per read-aloud — a change in
    # the console applies to the next one. Voice and model of the read-aloud
    # are the agent's since order 56c, read from ElevenLabs and remembered for
    # `tts.voice_refresh_seconds`.
    built_voice = None if tutor_voice is not None else build_tutor_voice(
        settings.elevenlabs_api_key
    )
    application.state.tutor_access = TutorAccess(
        provider=tutor_voice if tutor_voice is not None else built_voice,
        konfiguration=konfiguration,
        speech=lambda: catalog_speech(datenbank, konfiguration),
        # Order 56c: the time a read of the agent's voices is stamped with.
        clock=clock,
    )

    _register_middleware(
        application,
        settings,
        id_factory,
        agent_realm_paths=agent_realm_paths,
        agent_secret=agent_secret,
        staffel=staffel,
        admin_realm_paths=admin_realm_paths,
        admin_key=admin_key,
    )
    _register_error_handlers(application)

    application.include_router(health.router)
    # Zwei Router, zwei Realms. Auftrag 22 hängt die Prüfung je Router davor:
    # Tutor-Sitzung und CORS-Allowlist im Client-Realm, Bearer-Secret ohne CORS
    # im Agent-Realm. Die Trennung entsteht hier strukturell, damit sie dort
    # keine Nachrüstung an vermischten Handlern ist.
    application.include_router(oracle_client_router)
    application.include_router(oracle_agent_router)
    # The third router, the third realm (order 43). Always included, door or no
    # door: without `TIH_ADMIN_PORT` its routes answer 404 to everybody, and the
    # start check below still holds the three path sets disjoint — an overlap is
    # a build error on the day it is written, not on the day the door opens.
    application.include_router(admin_router)

    _register_openapi(application)

    # **Nach dem Einbinden der Router, in jeder Umgebung** (Auftrag 31 §2.2).
    #
    # `AussenTor` entscheidet nach dem Pfad und **vor** dem Routing. Reichte ein
    # Client-Pfad in den Agent-Realm hinein — oder faenge eine Client-Route
    # `/{alles:path}` die Agent-Pfade ab —, waere die Zusage „von aussen ist
    # genau der Agent-Realm erreichbar" still unwahr.
    #
    # Die Pruefung steht hier und nicht in `aussen_app()`, obwohl sie den
    # aeusseren Weg betrifft: Eine Ueberschneidung ist auch dann ein Baufehler,
    # wenn heute niemand einen aeusseren Listener startet — und sie soll bei dem
    # Start auffallen, bei dem sie entsteht, nicht bei dem, bei dem sie zum
    # ersten Mal schadet.
    pruefe_realmgrenze(application)
    return application


def _register_middleware(
    application: FastAPI,
    settings: Settings,
    id_factory: IdFactory,
    *,
    agent_realm_paths: frozenset[str],
    agent_secret: str,
    staffel: Zeitstaffel,
    admin_realm_paths: frozenset[str],
    admin_key: str | None,
) -> None:
    """Baut die Kette auf.

    Starlette macht die **zuletzt** hinzugefügte Middleware zur äußersten. Die
    Reihenfolge unten ist deshalb von innen nach außen zu lesen und ergibt:

        RequestContext → BodySizeLimit → Timeout → AgentRealm → AdminRealm → RealmCORS → Routen

    Die Größenprüfung liegt außerhalb des Timeouts, damit ein übergroßer Body
    nicht erst die Zeitgrenze verbraucht; die Request-ID liegt ganz außen, damit
    auch eine abgelehnte Anfrage eine bekommt.

    **Warum die Realm-Prüfung innen liegt und die CORS-Schicht noch weiter
    innen.** Die Ablehnung des Agent-Realms soll durch keine Schicht mehr
    laufen, die ihr einen `access-control-allow-origin` anhängen könnte — also
    liegt sie außerhalb von CORS. Und die CORS-Schicht selbst sieht die
    Agent-Pfade gar nicht erst; `RealmScopedCorsMiddleware` reicht sie an ihr
    vorbei.
    """
    konfiguration: Konfiguration = application.state.konfiguration
    fenster = konfiguration.zahl("rate_limit_window_seconds")
    zaehler = Fensterzaehler(
        grenze=konfiguration.ganzzahl("rate_limit_global_requests"),
        fenster_sekunden=fenster,
    )
    # ZUM ZWEITEN MAL BERICHTIGT, IN AUFTRAG 29a. Die Fassung aus 28a beschrieb
    # den Zustand von 28 richtig und den von 29 nicht mehr: Sie nannte
    # `AgentRealmMiddleware._sitzung_aus_query()` und `?oracleSessionId=` als
    # Schluessel. Die Methode gibt es seit Auftrag 29 nicht mehr.
    #
    # Dass ausgerechnet ein Block, der mit „BERICHTIGT" beginnt, ein Jahr spaeter
    # wieder das Gegenteil des Codes behauptete, ist der Beleg fuer die Regel
    # dahinter: Ein Kommentar, der bestimmt klingt, wird nicht nachgeprueft
    # (Host-Review 28, W-3; Host-Review 29, B-6).
    #
    # **Was wirklich gilt.** `AgentRealmMiddleware._im_kontingent()` schluesselt
    # auf den **Pfadparameter** — die adressierte Ressource: die Teilaufgabe bei
    # `GET /get-solution/{subexerciseId}`, das Blatt bei
    # `GET /api/exercises/{exerciseId}`. Wo es keinen Pfadparameter gibt
    # (`POST /api/exercises`, `POST /reconsult`), greift die globale Grenze;
    # einen Koerper kann die Middleware nicht lesen, ohne ihn dem Handler
    # wegzunehmen.
    #
    # ZUM DRITTEN MAL NACHGEZOGEN, IN AUFTRAG 30: Hier stand
    # `POST /api/oracle/reconsult`. Modul C liegt seit Redesign §9 auf
    # `POST /reconsult` — Agent-Routen tragen kein `/api`-Praefix. Der Satz war
    # in der Sache richtig und im Pfad falsch, und genau diese Mischung ist die
    # Stelle, an der niemand nachprueft.
    #
    # **Warum die Ressource und nicht der Nutzer (Auftrag 28a §4, Entscheidung).**
    # Eine Nutzerkennung liegt im Anfragepfad nicht vor: keine Anmeldung, kein
    # `userId`-Parameter, bis Stufe P auch keine geplante. Ein vom Aufrufer frei
    # gewaehlter Schluessel waere schlimmer als keiner — wer die Grenze umgehen
    # will, schickt je Anfrage einen neuen Wert und haette damit auch noch die
    # ehrliche globale Grenze verdraengt.
    #
    # **Was diese Grenze nicht kann, offen benannt.** Der Schluessel kommt vom
    # Aufrufer. Sie begrenzt die Schleife auf **einer** Teilaufgabe — den Fall,
    # der im Betrieb entsteht — und nicht einen entschlossenen Angreifer. Gegen
    # den stehen die globale Grenze und der Kostendeckel je Nutzer, der seit
    # Auftrag 28a ueber `runs` zaehlt und der Ort ist, an dem das Geld wirklich
    # begrenzt wird.
    #
    # Die `config`-Zeile heisst `rate_limit_user_requests` und speist einen
    # Zaehler je Ressource. Der Name ist damit weiterhin nicht wahr; ihn zu
    # aendern ist eine Datenaenderung an einer Zeile, die Lino verwaltet
    # (Grundsatz K). Bis dahin steht die Wahrheit hier, in `README.md` und in
    # `tests/integration/test_ratengrenze_schluessel.py`.
    sitzungszaehler = Fensterzaehler(
        grenze=konfiguration.ganzzahl("rate_limit_user_requests"),
        fenster_sekunden=fenster,
    )
    # Fuer Tests und Betriebseinblick erreichbar, ohne sie durch die Kette zu
    # suchen. Die Middlewareobjekte selbst legt Starlette erst beim Bau an.
    application.state.rate_limit_global = zaehler
    application.state.rate_limit_session = sitzungszaehler

    #: Begrenzt werden die Oracle-Routen beider Realms — dort entsteht Last und
    #: dort entstehen Kosten. `/health/*` bleibt frei: Ein Orchestrator, dessen
    #: Healthcheck in eine Ratengrenze läuft, startet den Container neu.
    #:
    #: **`alle_pfade()` und nicht `agent_realm_paths`:** Eine Route, die von der
    #: Secret-Pflicht ausgenommen wäre, bliebe trotzdem begrenzt. Last und Kosten
    #: hängen nicht davon ab, wer fragen darf.
    begrenzte_pfade = alle_pfade() | {
        str(getattr(route, "path", "")) for route in oracle_client_router.routes
    }

    application.add_middleware(
        RealmScopedCorsMiddleware,
        agent_pfade=agent_realm_paths,
        allow_origins=settings.cors_allow_origins,
        allow_credentials=settings.cors_allow_credentials,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["content-type", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
        max_age=600,
        admin_paths=admin_realm_paths,
    )
    # Outside of the CORS layer, like the agent realm and for the same reason:
    # its rejection must pass through nothing that could attach an
    # `access-control-allow-origin` to it. The admin routes are **not** among the
    # rate-limited paths — reading the console must not use up the budget the
    # tutor's tools need.
    application.add_middleware(
        AdminRealmMiddleware,
        admin_paths=admin_realm_paths,
        key=admin_key,
    )
    application.add_middleware(
        AgentRealmMiddleware,
        agent_pfade=agent_realm_paths,
        secret=agent_secret,
        zaehler=zaehler,
        sitzungszaehler=sitzungszaehler,
        begrenzte_pfade=frozenset(begrenzte_pfade),
    )
    application.add_middleware(
        TimeoutMiddleware,
        # Beide Zahlen aus der geprueften Staffel und nicht aus den Settings:
        # eine Lesestelle, eine Ordnung, ein Startabbruch (Grundsatz K).
        timeout_seconds=staffel.routengrenze_sekunden,
        # Genau eine Ausnahme **im Verkehr**: der Long-Poll aus Regel Z (die zwei
        # weiteren Eintraege unten sind Werkstattrouten, die auf ihn warten — Auftrag
        # 44). Ohne sie schnitte die
        # hostweite Grenze ihn ab und lieferte `504 request_timeout` — bei
        # ElevenLabs ein Tool-Fehler und damit der Failure-Path, obwohl die
        # Auskunft `pending` korrekt gewesen waere.
        pfadgrenzen={
            ORACLE_SOLUTION_PATH: staffel.long_poll_routengrenze_sekunden,
            # The two workshop routes that **start** a run (order 44) wait on a
            # call to the route above, or to `POST /reconsult`, through the outer
            # way. Cut at the host-wide limit they would answer `504` while the
            # called route was still about to say `pending` — the console would
            # show its own timeout instead of what ElevenLabs sees. Each gets the
            # limit of the route it calls plus twice the margin of its client:
            # once for the exchange, once for reading the `runs` rows after it.
            START_SOLVE_PATH: staffel.long_poll_routengrenze_sekunden
            + 2 * STARTING_EXCHANGE_MARGIN_SECONDS,
            START_RECONSULT_PATH: staffel.routengrenze_sekunden
            + 2 * STARTING_EXCHANGE_MARGIN_SECONDS,
        },
    )
    application.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_request_bytes)
    application.add_middleware(RequestContextMiddleware, id_factory=id_factory)


def _envelope_response(code: ErrorCode, details: dict[str, Any] | None = None) -> JSONResponse:
    request_id = get_request_id()
    envelope = ErrorEnvelope.build(code, request_id, details)
    return JSONResponse(
        status_code=STATUS[code],
        content=envelope.model_dump(mode="json"),
        headers={REQUEST_ID_HEADER: request_id, "cache-control": "no-store"},
    )


def _register_error_handlers(application: FastAPI) -> None:
    """Jede Fehlerantwort des Hosts läuft durch genau diese vier Handler."""

    @application.exception_handler(HostError)
    async def _host_error(request: Request, exc: HostError) -> JSONResponse:
        return _envelope_response(exc.code, exc.details)

    @application.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        if _is_save_solution(request):
            _log_rejected_save(exc)
        # Nur Ort und Art des Mangels, nie der empfangene Wert: `exc.errors()`
        # enthält unter `input` die Eingabe — hier wäre das das Canvasbild.
        fields = [
            {
                "location": ".".join(str(part) for part in error.get("loc", ())),
                "type": str(error.get("type", "")),
            }
            for error in exc.errors()
        ][:20]
        return _envelope_response(ErrorCode.VALIDATION_FAILED, {"fields": fields})

    @application.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        mapping = {
            404: ErrorCode.NOT_FOUND,
            405: ErrorCode.METHOD_NOT_ALLOWED,
            413: ErrorCode.PAYLOAD_TOO_LARGE,
            415: ErrorCode.UNSUPPORTED_MEDIA_TYPE,
        }
        code = mapping.get(exc.status_code, ErrorCode.INTERNAL_ERROR)
        return _envelope_response(code)

    @application.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        # `exc_info` bleibt aus: der Formatter würde nur den Ausnahmetyp
        # durchlassen, aber der Weg dorthin soll gar nicht erst offenstehen.
        logger.error(
            "unhandled error",
            extra={
                "event": "internal_error",
                "request_id": get_request_id(),
                "error_code": ErrorCode.INTERNAL_ERROR.value,
                "path": request.url.path,
                "reason": type(exc).__name__,
            },
        )
        return _envelope_response(ErrorCode.INTERNAL_ERROR)


def _is_save_solution(request: Request) -> bool:
    """Whether the request was routed to `POST /save-solution`.

    Asked of the route the request matched, not of its path: only a request
    that got that far — past the agent secret, which the middleware checks
    before any route — can have its body refused there.
    """
    route = request.scope.get("route")
    return getattr(route, "path", None) == ORACLE_SAVE_SOLUTION_PATH


def _log_rejected_save(exc: RequestValidationError) -> None:
    """One line `oracle_save_solution` for a body the route refused with `422`.

    The oracle sub-agent's own errors reach no one; without this line a refused
    save would leave only `http_request` with path and status behind. The line
    says `rejected`, how many findings there were and of which kinds — the
    error types of pydantic (`missing`, `extra_forbidden`, …), a fixed
    vocabulary. **Nothing of the body:** no value, no field name, no location
    of a finding. An unknown field carries a name the sender chose, and even
    `subexerciseId` and `subConversationId` come from a body that was just
    refused.
    """
    errors = exc.errors()
    oracle_logger.warning(
        "save-solution rejected",
        extra={
            "event": SAVE_EVENT,
            "request_id": get_request_id(),
            "outcome": "rejected",
            "error_count": len(errors),
            "reason": ",".join(sorted({str(error.get("type", "")) for error in errors})),
        },
    )


def _register_openapi(application: FastAPI) -> None:
    """Erzeugt das Schema aus den Pydantic-Modellen und ergänzt eine Sache.

    Die Kennung des Fehlerumschlags steht als `x-error-contract` im Dokument,
    damit seine Version versioniert und prüfbar ist.

    Bis Auftrag 18 trug diese Funktion zusätzlich den OCR-Vertrag `DetectRequest`
    von Hand ein, weil die OCR-Route ihren Body selbst band. Die Route und der
    Handgriff sind mit dem OCR-Übersetzerdienst aus dem Host gegangen.
    """

    def custom_openapi() -> dict[str, Any]:
        if application.openapi_schema:
            return application.openapi_schema

        schema = get_openapi(
            title=application.title,
            version=application.version,
            summary=application.summary,
            routes=application.routes,
        )
        schema["x-error-contract"] = ERROR_CONTRACT
        application.openapi_schema = schema
        return schema

    application.openapi = custom_openapi  # type: ignore[method-assign]


def __getattr__(name: str) -> Any:
    """Der Einstiegspunkt `uvicorn app.main:app` — **erst beim Zugriff** gebaut.

    Bis Auftrag 28 stand hier `app = create_app()` als Modulattribut. Das ging,
    solange eine App ohne Datenbank entstehen konnte. Seit die Datenbank Pflicht
    ist (`_oeffne_datenbank`), wuerde diese Zeile bei **jedem Import** dieses
    Moduls eine Datei oeffnen — auch beim Import in einem Test, der nur
    `create_app` braucht, und auch dort, wo gar keine Datenbank steht.

    `__getattr__` auf Modulebene (PEP 562) loest das ohne eine zweite
    Einstiegsdatei: `uvicorn app.main:app` greift das Attribut ab und bekommt
    eine frisch gebaute App; wer `create_app` importiert, baut nichts.
    """
    if name == "app":
        return create_app()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
