"""Konfiguration des Hosts.

Ausschliesslich Environment Variables — kein Wert steht im Code, keine Datei
ausserhalb von `.env.example` nennt einen Schluessel. `.env.example` enthaelt nur
Namen und sichere Platzhalter.

Die Providerkonfiguration steht in einem eigenen Namespace
(`OracleProviderSettings`). Sie ist optional: der Host startet vollstaendig ohne
jeden Providerschluessel.

Seit Auftrag 18 gibt es hier **keinen OCR-Namespace** mehr. `OcrProviderSettings`
und alle `TIH_OCR_*`-Variablen sind mit dem OCR-Uebersetzerdienst in den
Schwesterbaum `ocr-translator-service/` gegangen. Dass sie nicht zurueckkehren,
prueft `tests/contract/test_module_boundaries.py`.

Auftrag 22 ergaenzt drei Gruppen, alle **flach** auf `Settings` und nicht in
einem eigenen Namespace:

* das Agent-Secret des Agent-Realms (`TIH_AGENT_SECRET`),
* die Ratengrenzen und die Obergrenze gleichzeitig offener Long-Polls (die
  Zahlen stehen heute in der Tabelle; die Long-Poll-Grenze ist mit Modul B und
  C entfallen),
* den Kostendeckel der Provider-Laeufe.

Flach, weil `tests/integration/test_settings_env.py` aus `Settings.model_fields`
ableitet, welche Variablen in `.env.example` stehen muessen. Ein neuer
Unter-Namespace waere dort eine stille Luecke: `TIH_RATE` statt der Felder
darunter — und die Vorlage waere unvollstaendig, ohne dass ein Test es merkte.
"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Environment = Literal["development", "test", "production"]

#: Praefix aller Hostvariablen. Haelt sie von fremden Variablen der Maschine getrennt.
ENV_PREFIX = "TIH_"

#: Mindestlaenge des Agent-Secrets in Zeichen.
#:
#: 32 Zeichen, weil `secrets.token_urlsafe(24)` genau so lang ist und rund 192
#: Bit traegt. Der Wert ist eine **Untergrenze fuer den Startabbruch**, keine
#: Empfehlung: empfohlen ist `secrets.token_urlsafe(32)` (43 Zeichen).
#:
#: Die Laenge steht hier als Konstante und nicht als Umgebungsvariable. Waere sie
#: konfigurierbar, koennte ein Deployment die Pruefung durch Herabsetzen genau
#: dann entschaerfen, wenn sie greift — und das faellt niemandem auf.
MIN_AGENT_SECRET_LENGTH = 32

#: The one address the admin listener may bind to (order 43 §2).
#:
#: A constant and no setting, for the same reason as the length above: a
#: deployment must not be able to loosen the check exactly when it applies.
#: Literally `127.0.0.1` and not "any loopback name" — `localhost` may resolve to
#: `::1` as well, and the start line prints a URL someone clicks.
ADMIN_BIND_HOST = "127.0.0.1"


#: Die beiden Zweige, aus denen eine Oracle-Antwort kommen kann.
#:
#: `replay`     — Vorgabe. Offline, ohne Netz, ohne Schluessel, $0. Im Host
#:                entsteht damit `NotConfiguredOracleProvider`, in der
#:                Einzellauf-CLI der Replay-Provider aus Fixturedateien.
#: `anthropic`  — echter Transport gegen die Messages-API. Verlangt einen
#:                konfigurierten Schluessel und eine exakte Modell-ID.
#:
#: Ein Literal und kein freier String: Ein Tippfehler soll beim Start auffallen
#: und nicht als „unbekannter Zweig, nehmen wir halt Replay" enden. Genau dieser
#: stille Rueckfall ist der Fall, in dem jemand auf eine echte Antwort wartet,
#: die nie kommt.
OracleBranch = Literal["replay", "anthropic"]


class OracleProviderSettings(BaseSettings):
    """Providergrenze des Oracle-Moduls.

    Hier steht kein Prompt, kein Modellverhalten und keine Fachlogik — nur die
    Frage, ob ueberhaupt ein Provider konfiguriert waere.
    """

    model_config = SettingsConfigDict(env_prefix=f"{ENV_PREFIX}ORACLE_", extra="ignore")

    #: Welcher Zweig laeuft. Vorgabe ist der sichere, kostenlose.
    branch: OracleBranch = "replay"

    provider: str | None = None
    api_key: SecretStr | None = None
    model: str | None = None

    @property
    def configured(self) -> bool:
        return self.provider is not None and self.api_key is not None

    @property
    def ist_echter_zweig(self) -> bool:
        """Ob dieser Zweig einen bezahlten Providerlauf ausloesen wuerde."""
        return self.branch != "replay"

    @property
    def schluessel_vorhanden(self) -> bool:
        """Ob ein nicht leerer Providerschluessel konfiguriert ist — nie sein Wert.

        Ausdruecklich keine Laenge und kein Fragment. Die Frage, die der Host
        beantworten darf, ist „gibt es einen?" und nicht „wie sieht er aus?".
        """
        if self.api_key is None:
            return False
        return bool(self.api_key.get_secret_value().strip())


class Settings(BaseSettings):
    """Hostweite Konfiguration.

    Alle Werte haben entwicklungstaugliche Vorgaben, damit der Host lokal ohne
    jede Variable startet. Der Produktionsmodus verschaerft sie in
    `check_production_safety()` statt sie stillschweigend zu uebernehmen.
    """

    model_config = SettingsConfigDict(env_prefix=ENV_PREFIX, extra="ignore")

    environment: Environment = "development"

    host: str = "127.0.0.1"
    port: int = 8080

    # --- Der aeussere Weg (Auftrag 31 §2) ---------------------------------------
    #
    # Zwei Listener auf **einer** gebauten App: der innere bedient beide Realms,
    # der aeussere nur den Agent-Realm (`app/aussen.py`). Der Tunnel zeigt auf den
    # aeusseren; der Browser spricht mit dem inneren.
    #
    # **Warum das hier steht und nicht in der `config`-Tabelle.** Grundsatz K
    # verlangt die Datenbank fuer alles, was sich am *Verhalten* aendern lassen
    # soll. Host und Port sind keine Verhaltenszahlen, sondern
    # Starteigenschaften: Sie muessen feststehen, **bevor** eine Datenbank
    # geoeffnet werden kann. Sie stehen deshalb neben `host` und `port`, wo sie
    # hingehoeren.

    #: Adresse des aeusseren Listeners. Vorgabe Loopback, weil der Tunnel lokal
    #: anschliesst; `0.0.0.0` nur, wo wirklich direkt gebunden wird.
    public_host: str = "127.0.0.1"

    #: Port des aeusseren Listeners. `None` heisst: **kein aeusserer Weg**.
    #:
    #: Die Vorgabe ist ausdruecklich „aus". Ein Vorgabeport hiesse, dass jeder
    #: Start des Hosts eine zweite Steckdose oeffnet — auch der auf einem
    #: Entwicklungsrechner, der nie einen Tunnel sehen wird. Der aeussere Weg ist
    #: eine Handlung des Betreibers.
    public_port: int | None = Field(default=None, ge=1, le=65535)

    # --- The admin door (order 43 §2) -------------------------------------------
    #
    # A **third** listener on the same built app, behind `AdminGate`
    # (`app/admin/gate.py`). It offers the admin realm and nothing else; the
    # tunnel keeps pointing at the outer port. A port of its own instead of a
    # path prefix on the inner one is exactly what this is for: if the tunnel
    # ever points at the wrong port, the damage is the known one from the
    # operations manual — and not, in addition, the bunch of keys.
    #
    # Here and not in the `config` table for the same reason as the outer way:
    # these are start properties, fixed before a database can be opened.

    #: Address of the admin listener. **Exactly one value is accepted:**
    #: `127.0.0.1`. Anything else stops the start (`check_admin_door`). The field
    #: exists so that the binding is stated and checked instead of implied — a
    #: console that shows solutions, raw model answers and the configuration is
    #: not something a deployment may put on `0.0.0.0` by setting a variable.
    admin_host: str = "127.0.0.1"

    #: Port of the admin listener. `None` means: **no console**, and the host
    #: runs exactly as before — the same rule as `public_port`.
    admin_port: int | None = Field(default=None, ge=1, le=65535)

    #: Key of the admin realm. `SecretStr` for the same reason as `agent_secret`.
    #:
    #: Missing outside of production: `app/main.py` generates one for this
    #: process, and `app/server.py` prints it once at start together with the
    #: finished URL. Missing in production while `admin_port` is set: the start
    #: stops (`check_production_safety`).
    admin_secret: SecretStr | None = None

    #: Explizite Allowlist. Niemals implizit "*" — siehe `check_production_safety`.
    #:
    #: `NoDecode` schaltet die JSON-Dekodierung dieses Feldes ab. Ohne sie liest
    #: pydantic-settings jedes Listenfeld aus der Umgebung als JSON, BEVOR ein
    #: Validator laeuft — `TIH_CORS_ALLOW_ORIGINS=http://localhost:5173` waere ein
    #: Startabbruch. Gemessen: genau daran ist der erste Containerstart
    #: gescheitert, weil die Tests Settings bis dahin nur direkt konstruiert
    #: haben. Seitdem prueft `tests/integration/test_settings_env.py` den Weg
    #: ueber echte Umgebungsvariablen.
    cors_allow_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )
    cors_allow_credentials: bool = False

    #: Obergrenze des Request-Bodys in Bytes. Wird VOR dem JSON-Parsen geprueft.
    max_request_bytes: int = 12 * 1024 * 1024

    #: Pfad der SQLite-Datei mit Aufgaben, Loesungen, Transkripten und
    #: Konfiguration (Auftrag 27).
    #:
    #: `None` heisst **aus**: Der Host laeuft ohne Datenbank weiter und schreibt
    #: keine Transkripte. Das ist die Vorgabe, weil ein gesetzter Vorgabepfad in
    #: jedem Testprozess und in jedem fremden Werkzeug eine Datei anlegen wuerde,
    #: die niemand bestellt hat.
    #:
    #: Der Pfad muss **ausserhalb des Quellbaums** liegen; `app/storage/datenbank.py`
    #: weist alles andere ab. Eine `runs`-Zeile zu einem Solve enthaelt die Loesung
    #: im Klartext, und im Quellbaum landet sie im naechsten Commit oder Image.
    #:
    #: Der Host **legt die Datei nicht an und migriert sie nicht**. Migrieren ist
    #: eine Handlung des Betreibers (`python -m tools.datenbank migrieren`), kein
    #: Nebeneffekt eines Starts.
    db_path: str | None = None

    log_level: str = "INFO"
    #: Nur Entwicklung: menschenlesbare statt JSON-Zeilen.
    log_json: bool = True

    #: How long a first Ctrl-C (or SIGTERM) waits for open requests, in seconds,
    #: before it cuts them off — the same bound for every listener (order 54b).
    #: A second Ctrl-C does not wait at all.
    #:
    #: **Why here and not in the `config` table.** Grundsatz K wants rows for
    #: time limits, and this is one — but it acts where there is no database:
    #: before the file is opened (the listeners are bound first) and after it is
    #: closed. A row read at start would also be a row the operator changes in
    #: the console and that then does nothing until a restart, without saying
    #: so. Like `host` and `port` it is a property of the start.
    #:
    #: **Why 10 and why 1 to 60.** The requests that hold a shutdown are the
    #: ones that wait for a model: an upload in which module A runs (up to the
    #: route limit, 180 by default; until modules B and C were removed also a
    #: long poll of `get-solution` and a reconsult). Cutting them off is the
    #: purpose; a shorter request — the list, a token, a read-aloud —
    #: ends within a few seconds, and 10 leaves it that. Below 1 the grace would
    #: cut off even the answer being written (0 would be a second Ctrl-C by
    #: another name). Above 60 the bound no longer does what it is for: someone
    #: at a terminal who pressed Ctrl-C closes the window long before, and a
    #: minute is already longer than any request that is not waiting for a model.
    #: Outside the range the start stops and names the variable.
    shutdown_grace_seconds: int = Field(default=10, ge=1, le=60)

    #: Schaltet /docs, /redoc und /openapi.json. In production standardmaessig aus.
    docs_enabled: bool | None = None

    # --- Agent-Realm ------------------------------------------------------------

    #: Shared Secret des Agent-Realms (`GET /get-solution/{subexerciseId}`,
    #: `POST /reconsult`).
    #:
    #: `SecretStr`, damit der Wert weder in `repr(settings)` noch in einem
    #: Traceback erscheint — derselbe Schutz wie beim Providerschluessel.
    #:
    #: Fehlt er in production, bricht der Start ab (`check_production_safety`).
    #: Ausserhalb von production erzeugt `app/main.py` einen Ersatzwert und meldet
    #: den Realm als ungesichert. The log names only the substitute's fingerprint;
    #: `app/server.py` prints the value once at start.
    agent_secret: SecretStr | None = None

    # --- The tutor's access to ElevenLabs (order 54 §3) ----------------------------

    #: The ElevenLabs API key of this instance (`TIH_ELEVENLABS_API_KEY`).
    #:
    #: It stands behind two client-realm routes — the short-lived conversation
    #: token and the read-aloud — and **it never leaves the host**: the browser
    #: gets the token and the audio, never the key. `SecretStr` for the reason
    #: the provider key is one.
    #:
    #: Flat on `Settings` and not in a namespace of its own, for the reason the
    #: module docstring gives: `tests/integration/test_settings_env.py` derives
    #: the lines of `.env.example` from these fields. Since order 45 the console
    #: can store the key as well (`app/storage/keystore.py`); the environment
    #: still wins, and either takes effect at the next start.
    elevenlabs_api_key: SecretStr | None = None

    # --- Was seit Auftrag 28 **nicht** mehr hier steht ---------------------------
    #
    # `request_timeout_seconds`, `oracle.timeout_seconds`, die vier Ratengrenzen,
    # die beiden Long-Poll-Grenzen und die beiden Zahlen der Notbremse. Sie
    # stehen in der `config`-Tabelle und werden zur Laufzeit gelesen
    # (Grundsatz K, `app/storage/konfiguration.py`).
    #
    # **Entfernt und nicht daneben stehen gelassen.** Ein Settingsfeld, das
    # niemand mehr liest, ist die gefaehrlichere Haelfte einer doppelten
    # Wahrheit: `TIH_REQUEST_TIMEOUT_SECONDS=5` haette weiterhin ausgesehen wie
    # eine Einstellung und nichts bewirkt — und ein Test, der es setzt, waere
    # gruen geblieben, ohne etwas zu pruefen.
    #
    # `session_ttl_seconds` ist mit Auftrag 30 **gefallen**. Es gibt keine
    # Sitzung mehr, deren Lebensdauer er begrenzen koennte (Redesign §9.1);
    # `TIH_SESSION_TTL_SECONDS` haette weiterhin ausgesehen wie eine
    # Einstellung und nichts bewirkt.
    #
    # `max_provider_runs_per_session` ist mit Auftrag 29 **gefallen**. Er
    # gehoerte dem Kostendeckel je Oracle-Sitzung, und den gibt es nicht mehr:
    # Es gibt einen Deckel, er zaehlt je Nutzer und Zeitfenster, und seine
    # Zahlen stehen in der `config`-Tabelle (§7, Kriterium 10). Ein Feld, das
    # `TIH_MAX_PROVIDER_RUNS_PER_SESSION` heisst und nichts mehr begrenzt, waere
    # genau die doppelte Wahrheit, gegen die der Absatz darueber steht.

    oracle: OracleProviderSettings = Field(default_factory=OracleProviderSettings)

    @field_validator("cors_allow_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        """Nimmt `TIH_CORS_ALLOW_ORIGINS=a,b` genauso an wie eine JSON-Liste.

        Die kommagetrennte Form ist der Normalfall: JSON in einer
        Umgebungsvariablen zu quoten ist eine haeufige und stille Fehlerquelle,
        besonders in Compose-Dateien und Deployment-Oberflaechen.
        """
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                parsed: object = json.loads(stripped)
                return parsed
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return value

    @field_validator("log_level")
    @classmethod
    def _upper_log_level(cls, value: str) -> str:
        level = value.upper()
        allowed = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}
        if level not in allowed:
            raise ValueError(f"log_level muss eines von {sorted(allowed)} sein, nicht {value!r}.")
        return level

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def agent_secret_configured(self) -> bool:
        """Ob ein brauchbares Agent-Secret konfiguriert ist — nie sein Wert.

        „Brauchbar" heisst: vorhanden und lang genug. Ein zu kurzes Secret gilt
        ausdruecklich als **nicht** konfiguriert, damit `/health/ready` nicht
        „konfiguriert" meldet, wo der Start in production abbraeche.
        """
        if self.agent_secret is None:
            return False
        return len(self.agent_secret.get_secret_value().strip()) >= MIN_AGENT_SECRET_LENGTH

    @property
    def admin_secret_configured(self) -> bool:
        """Whether a usable admin key is configured — never its value.

        The same rule and the same lower bound as `agent_secret_configured`: a
        key that is too short counts as **not** configured, so that the
        readiness answer never says `configured` where a production start would
        stop.
        """
        if self.admin_secret is None:
            return False
        return len(self.admin_secret.get_secret_value().strip()) >= MIN_AGENT_SECRET_LENGTH

    @property
    def elevenlabs_key_present(self) -> bool:
        """Whether a non-empty ElevenLabs key is configured — never its value.

        The same question `OracleProviderSettings.schluessel_vorhanden` answers
        for the provider key: "is there one?", not "what does it look like?".
        """
        if self.elevenlabs_api_key is None:
            return False
        return bool(self.elevenlabs_api_key.get_secret_value().strip())

    @property
    def openapi_enabled(self) -> bool:
        """Doku ist ausserhalb von production an, in production nur auf Ansage."""
        if self.docs_enabled is not None:
            return self.docs_enabled
        return not self.is_production

    def check_aeusseren_weg(self) -> list[str]:
        """Gruende, aus denen der aeussere Weg nicht so laufen kann, wie er soll.

        Leer heisst: unbedenklich. Alles andere ist ein **Startabbruch**
        (`app/main.py`) und kein Zurechtbiegen: Faellt der aeussere Port mit dem
        inneren zusammen, bekaeme der zweite Listener „address already in use" —
        oder, schlimmer, jemand haette den Tunnel auf den **inneren** Port
        gerichtet und dabei geglaubt, er zeige nach aussen. Der Unterschied
        zwischen den zwei Zahlen **ist** die Trennung.

        ## Warum das eine Methode ist und **kein** `model_validator`

        Der erste Entwurf war einer, und er war ein **Secretleck**. Ein
        Modellvalidator, der `ValueError` wirft, laesst pydantic eine
        `ValidationError` bauen — und deren Text traegt `input_value=` mit dem
        **gesamten Eingabedict**. Darin steht `TIH_AGENT_SECRET` im Klartext,
        weil `SecretStr` erst nach der Validierung existiert. Gemessen am
        2026-09-09: Ein Start mit gleichem inneren und aeusserem Port druckte das
        Ende des Agent-Secrets auf die Konsole.

        Feldvalidatoren haben das Problem nicht — ihre Meldung nennt nur den
        Wert **ihres** Feldes. Deshalb steht die Spanne der Zahl am Feld
        (`ge=1, le=65535`) und ihre Beziehung zur anderen Zahl hier, in einer
        gewoehnlichen Methode, deren Gruende Klartext sind und keinen Wert
        nennen.
        """
        if self.public_port is not None and self.public_port == self.port:
            return [
                f"TIH_PUBLIC_PORT und TIH_PORT sind beide {self.port}. Der "
                f"aeussere Weg bietet nur den Agent-Realm an, der innere beide "
                f"Realms — auf demselben Port gibt es diesen Unterschied nicht."
            ]
        return []

    def check_admin_door(self) -> list[str]:
        """Reasons why the admin door cannot run the way it is configured.

        Empty means: fine — including "there is no admin door". Anything else is
        a **start abort** in every environment (`app/main.py`), for the same
        reason as `check_aeusseren_weg()`: the numbers and the address **are**
        the separation. A method and no `model_validator`, for the reason given
        there — a raising model validator prints the whole input, secrets
        included.

        The reasons never name a secret; they name ports and the bind address,
        which are no secrets.
        """
        if self.admin_port is None:
            return []
        problems: list[str] = []
        if self.admin_host != ADMIN_BIND_HOST:
            problems.append(
                f"TIH_ADMIN_HOST is {self.admin_host!r}. The admin door binds to "
                f"{ADMIN_BIND_HOST} and to nothing else: it shows solutions, raw "
                f"model answers and the configuration."
            )
        if self.admin_port == self.port:
            problems.append(
                f"TIH_ADMIN_PORT and TIH_PORT are both {self.port}. The admin door "
                f"offers only the admin realm, the inner one the client and the "
                f"agent realm — on one port that difference does not exist."
            )
        if self.public_port is not None and self.admin_port == self.public_port:
            problems.append(
                f"TIH_ADMIN_PORT and TIH_PUBLIC_PORT are both {self.public_port}. "
                f"The tunnel points at the outer port; the admin door must never "
                f"be what it reaches."
            )
        return problems

    def check_provider_branch(self) -> list[str]:
        """Gruende, aus denen der konfigurierte Providerzweig nicht laufen kann.

        Leer heisst: Der Zweig ist vollstaendig konfiguriert. Alles andere ist ein
        **Startabbruch** und ausdruecklich kein Rueckfall auf `replay`.

        Der Grund steht in Auftrag 25a §3.2 und ist der Kern der Sache: Ein
        stiller Rueckfall heisst, dass jemand auf eine echte Antwort wartet, die
        nie kommt. Der Host laeuft dann, meldet sich bereit, nimmt Anfragen an —
        und liefert `provider_not_configured`, waehrend der Betreiber glaubt,
        einen Schluessel gesetzt zu haben. Ein Deployment, das gar nicht erst
        hochkommt, ist in einer Minute erklaert.

        Die Gruende nennen **niemals** einen Wert: weder den Schluessel, noch
        seine Laenge, noch ein Fragment.
        """
        if not self.oracle.ist_echter_zweig:
            return []

        problems: list[str] = []
        if not self.oracle.schluessel_vorhanden:
            problems.append(
                f"TIH_ORACLE_BRANCH={self.oracle.branch} verlangt einen "
                f"TIH_ORACLE_API_KEY; es gibt keinen Rueckfall auf replay."
            )
        if not (self.oracle.model or "").strip():
            problems.append(
                f"TIH_ORACLE_BRANCH={self.oracle.branch} verlangt eine exakte "
                f"TIH_ORACLE_MODEL-Kennung; ein Vorgabemodell waere ein stiller "
                f"Modellwechsel."
            )
        return problems

    def check_production_safety(self) -> list[str]:
        """Konfigurationsprobleme, die in production nicht hinnehmbar sind.

        Rueckgabe ist eine Liste von Klartextgruenden. Leer heisst: unbedenklich.
        Wird von `/health/ready` und vom Startup benutzt — dieselbe Pruefung, damit
        ein Deployment nicht anders bewertet wird als der Healthcheck.
        """
        problems: list[str] = []
        if not self.is_production:
            return problems

        if "*" in self.cors_allow_origins:
            problems.append("cors_allow_origins enthaelt '*'.")
        if self.cors_allow_credentials and "*" in self.cors_allow_origins:
            problems.append("cors_allow_credentials mit Wildcard-Origin ist unzulaessig.")
        if not self.cors_allow_origins:
            problems.append("cors_allow_origins ist leer.")
        if self.log_level == "DEBUG":
            problems.append("log_level DEBUG ist in production unzulaessig.")
        if self.docs_enabled:
            problems.append("docs_enabled ist in production ausdruecklich eingeschaltet.")

        # Der Agent-Realm ist die einzige Stelle, an der Loesungsinhalt die
        # HTTP-Grenze ueberschreitet. Ohne Secret waere er im Betrieb offen —
        # deshalb Startabbruch und nicht Warnung. Die Begruendung nennt die
        # Mindestlaenge, aber niemals den Wert oder seine tatsaechliche Laenge.
        if self.agent_secret is None:
            problems.append("agent_secret fehlt; der Agent-Realm waere ungesichert.")
        elif not self.agent_secret_configured:
            problems.append(
                f"agent_secret ist kuerzer als {MIN_AGENT_SECRET_LENGTH} Zeichen."
            )

        # The admin realm shows what the agent realm delivers and more. Only
        # asked for when the door exists: without `admin_port` there is no
        # console, and a deployment that never opens one needs no key for it.
        if self.admin_port is not None:
            if self.admin_secret is None:
                problems.append("admin_secret is missing; the admin realm would be unsecured.")
            elif not self.admin_secret_configured:
                problems.append(
                    f"admin_secret is shorter than {MIN_AGENT_SECRET_LENGTH} characters."
                )

        return problems


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Prozessweite Settings.

    Gecacht, weil das Lesen der Umgebung pro Request unnoetig waere. Tests leeren
    den Cache ueber `get_settings.cache_clear()` oder uebergeben der App-Factory
    eigene Settings — deshalb nimmt `create_app()` Settings entgegen.
    """
    return Settings()
