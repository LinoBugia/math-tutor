# Tutor Intelligence Host

Python-/FastAPI-Dienst für **Oracle, Sessions und Zustand** des AI Math Tutor.
Seit Auftrag 18 (2026-08-27) ist er ein reiner Oracle-Dienst; der
OCR-Übersetzerdienst liegt im Schwesterbaum `ocr-translator-service/`.

> **Was dieser Host heute ist und was nicht.**
> Er ist ein startbarer, getesteter und containerisierter Dienst mit Verträgen,
> einer SQLite-Datenbank als Zustand, Security- und Fehlergrenzen und drei
> HTTP-Realms (Client, Agent, Konsole). Er ruft genau ein Modell selbst: Modul A
> liest ein hochgeladenes Blatt, mit `TIH_ORACLE_BRANCH=anthropic` über den
> echten Transport (das **kostet Geld**), sonst offline im Replay. Ohne
> konfigurierten Provider antwortet er ausdrücklich mit
> `provider_not_configured`, statt Mathematik zu erfinden.
> **Gelöst wird im Host nichts:** Die Lösung bringt der Oracle-Subagent auf der
> Agentenplattform über `POST /save-solution` (§13 in `docs/betrieb.md`).
> Er enthält **kein OCR** und **keine Transkription**.

## Architektur

```text
Tutor Intelligence Host
├── app/core/        Config, HTTP, Fehler, Security, Observability
├── app/contracts/   gemeinsame Vertragsteile, camelCase-Grenze
├── app/storage/     SQLite: Schema, Konfiguration, Prompts, Inhalte, Läufe
├── app/admin/       die Konsole — eigener Listener, nur 127.0.0.1
└── app/oracle/      ein Fachmodul, Client- und Agent-Realm, Prompts
    └── aufgabe/     Modul A — Blatt lesen (Vision)
```

Modul B (lösen) und Modul C (Rückfrage) sind entfernt; der Stand davor steht am
Git-Tag `archive/oracle-modules-b-c`.

Der Kern kennt das Fachmodul nicht; nur `app/main.py` setzt beides zusammen.
Das ist keine Absprache, sondern geprüft in
`tests/contract/test_module_boundaries.py` — dort steht auch die Invariante, die
die Trennung von OCR schützt.

Den Zugang zum Gespräch gibt der Host selbst aus (`GET /api/tutor/token`, seit
Auftrag 54); der frühere getrennte Token-Dienst ist entfernt. Der Browser spricht
per WebRTC direkt mit ElevenLabs; dieser Host ist kein Audio- oder Chat-Relay.

## Lokaler Start

Voraussetzung: Python 3.12+ und [uv](https://docs.astral.sh/uv/).

```bash
uv sync --all-groups          # Abhaengigkeiten exakt aus uv.lock
uv run tutor-host             # http://127.0.0.1:8080
```

**Der Host liest keine Datei mit Umgebungsvariablen.** `Settings` führt kein
`env_file`, und weder `uv run` noch `python -m` laden eines: Was zählt, ist
allein die **exportierte Umgebung** der Shell, aus der der Host startet. Ohne
jede Variable läuft er mit entwicklungstauglichen Vorgaben; wer etwas setzen
will, exportiert es —

```bash
export TIH_AGENT_SECRET="…"                                   # direkt, oder
set -a; source "$HOME/.tutor-intelligence-host/secrets"; set +a  # aus einer Datei
```

— und legt die Datei dafür **außerhalb des Quellbaums** ab, aus demselben Grund
wie die Datenbank: Was dort liegt, kann nicht in einen Commit geraten.
[`.env.example`](.env.example) ist die vollständige Liste der Namen mit
Erläuterungen, zum Abschreiben — keine Datei, die irgendwer lädt
(Host-Review 31, B-4).

Mit Neuladen bei Codeänderungen:

```bash
uv run uvicorn app.main:app --reload --port 8080
```

Prüfen:

```bash
curl -s localhost:8080/health/live
curl -s localhost:8080/health/ready
open http://localhost:8080/docs        # nur ausserhalb von production
```

### Der äußere Weg — was von außerhalb dieser Maschine erreichbar ist

Ohne `TIH_PUBLIC_PORT` gibt es keinen: Der Host hört auf `127.0.0.1` und wird von
nirgends sonst erreicht. Mit gesetztem `TIH_PUBLIC_PORT` öffnet **derselbe
Prozess** einen zweiten Listener auf **derselben gebauten App**, hinter
`AussenTor` (`app/aussen.py`):

```bash
TIH_PUBLIC_PORT=8081 python -m app.server
```

```text
127.0.0.1:8080   beide Realms          — der Browser, die Werkzeuge, /health
127.0.0.1:8081   nur der Agent-Realm   — der Tunnel
```

> **Nach außen ist genau der Agent-Realm erreichbar. Der Client-Realm ist von
> außen nicht ungeschützt, sondern nicht vorhanden.**

Der Grund: `POST /api/exercises` startet einen Vision-Lauf, kostet Geld und
verlangt keinen Nachweis, wer ruft — auf `127.0.0.1` richtig, hinter einer
öffentlichen Adresse eine unauthentifizierte Route, die auf Zuruf Geld ausgibt.
Alles außer den Agent-Routen beantwortet der äußere Weg mit `404`, in einer
Antwort, die von „falsches Secret" nicht zu unterscheiden ist. `/health` und
`/openapi.json` bleiben ebenfalls drinnen: Sie beschreiben die Sicherheits- und
Kostenlage dieses Hosts.

Die vollständige Anleitung für Gate L — Tunnel, ElevenLabs-Werkzeuge, beide
Nachweise von Hand — steht in [`docs/betrieb.md`](docs/betrieb.md).

## Tests und Qualitätsmatrix

```bash
uv run ruff check .           # Lint
uv run mypy app tools         # Typprüfung (strict)
uv run pytest                 # Unit-, Contract- und Integrationstests
```

Nach einer **bewussten** Vertragsänderung wird der OpenAPI-Snapshot neu erzeugt:

```bash
TIH_UPDATE_SNAPSHOT=1 uv run pytest tests/contract/test_openapi_snapshot.py
```

| Ordner | Inhalt |
|---|---|
| `tests/contract/` | Fehlerumschlag, OpenAPI-Fläche, Modulgrenzen und die Trennungsinvariante |
| `tests/integration/` | Lebenszyklus, Health, Fehlerpfade, CORS, Request-ID, Logging, Sessions, Env |
| `tests/oracle/` | Aufgabe, Leseweg und Rückweg der Lösung (`get-solution`, `save-solution`), Prompts, Evals, Security, Dev-CLI |
| `tests/fixtures/` | OpenAPI-Snapshot (`tests/fixtures/README.md`) |

## Container

```bash
docker build -t tutor-intelligence-host:0.1.0 .
docker run -d --name tih -p 8080:8080 \
  -e TIH_CORS_ALLOW_ORIGINS=http://localhost:5173 \
  -e TIH_AGENT_SECRET="$(python -c 'import secrets;print(secrets.token_urlsafe(32))')" \
  tutor-intelligence-host:0.1.0

# Die Promptdatei muss im Image liegen, sonst hat `init` nichts einzuspielen:
docker exec tih python -c \
  "from app.oracle.prompts import AUFGABE_PROMPT_ID, PROMPT_ROOT; print((PROMPT_ROOT / f'{AUFGABE_PROMPT_ID}.md').is_file())"

docker inspect --format '{{.State.Health.Status}}' tih   # -> healthy
docker exec tih id                                       # -> uid=10001(tutor)
docker stop -t 10 tih                                    # geordneter Shutdown
```

Zwei Stufen: die erste baut die virtuelle Umgebung aus dem Lockfile
(`uv sync --frozen`), die zweite enthält nur Laufzeit und Code. Der Prozess läuft
als `tutor` (UID 10001) und kann seinen eigenen Anwendungscode nicht
überschreiben. Der Healthcheck fragt `/health/live` über Python ab — das
slim-Image bringt kein `curl` mit, und ein zusätzliches Paket im Laufzeitbild
wäre zusätzliche Angriffsfläche.

Im Container ist `TIH_ENVIRONMENT=production` gesetzt: `/docs`, `/redoc` und
`/openapi.json` sind dort aus, und ein Start mit Wildcard-CORS, DEBUG-Logging
oder **ohne ausreichend langes `TIH_AGENT_SECRET`** bricht ab, statt zu warnen.

**`prompts/` liegt im Image, und `PYTHONPATH=/srv` ist dafür nötig.** Das Projekt
wird mit `--no-editable` installiert; ohne `/srv` auf dem Suchpfad käme `import
app` aus `site-packages`, und `PROMPT_ROOT` zeigte auf ein Verzeichnis, das
niemand füllt. Der Modullauf scheiterte dann mit `service_not_ready` /
`prompt_unavailable` — unabhängig davon, wie gut die Auth ist. Geprüft in
`tests/integration/test_betriebsbereitschaft.py`.

## Routen

| Methode | Route | Zweck |
|---|---|---|
| `GET` | `/health/live` | Prozess lebt. Keine Konfigurations-, Storage- oder Netzprüfung. |
| `GET` | `/health/ready` | Konfiguration und lokale Ports initialisierbar; `503` mit Gründen, wenn nicht. |

### Client-Realm — vom Browser aufrufbar, **nie** mit Lösungsinhalt

| Methode | Route | Zweck |
|---|---|---|
| `POST` | `/api/exercises` | **Modul A.** Eine Datei (PNG, JPEG, PDF) hinein, ein Vision-Lauf, `exercises`- und `subexercises`-Zeilen hinaus. Löst nicht. |
| `GET` | `/api/exercises/{exerciseId}` | Die Aufgabe samt Teilaufgaben — **ohne** jedes Lösungsfeld. |
| `GET` | `/api/exercise-list` | **Seit Auftrag 37.** Die vorhandenen Aufgaben, die jüngste zuerst: Kennung, Dateiname, Zeitpunkt, Zahl der Teilaufgaben. Höchstens `exercise_list.max_entries`. **Kein Feld ändert sich, wenn eine Lösung geschrieben wird.** |
| `GET` | `/api/instance` | **Since order 43.** The name of this instance, for the learner: exactly two fields, `id` and `label` (`instance.id`, `instance.label` in the `config` table). Nothing about exercises or solutions. |
| `POST` | `/api/exercises/markdown` | **Since order 54.** A sheet from Markdown — `## <label>` begins a subexercise. **No** vision run, **no** provider run, **no** solution, no `runs` row. Answers like an upload. |
| `GET` | `/api/tutor/token` | **Since order 54.** A short-lived way into a conversation with this instance's agent; the key stays on the host. **Since order 54c two modes:** `?mode=voice` — and the route asked without a parameter, as before — answers `{ token, voiceIdleSeconds, voiceReplyWaitSeconds }` (a conversation token, WebRTC); `?mode=text` answers `{ signedUrl, voiceIdleSeconds, voiceReplyWaitSeconds }` (a signed URL, WebSocket). Any other `mode` is `422`. **Since order 56b** both carry `voiceReplyWaitSeconds`: the longest the client lets the silence limit rest while the learner waits for the tutor's reply — `solution_wait_seconds + long_poll_zuschlag_seconds`, in whole seconds, rounded up, read per request; no row of its own. The agent id has no field in either answer and the browser does not choose the agent; the signed URL names the agent in its query, because ElevenLabs issues it that way. The signed URL stands in no log line. |
| `POST` | `/api/tutor/tts` | **Since order 54.** `{"text": …}` in, `{"mediaType": "audio/mpeg", "audio": <base64>}` out. **Since order 56c** the body may name the session's `language`, and the voice and the model are the ones this instance's **agent** has for it, read from ElevenLabs — one voice per language, no voice in this host. Without `language`: the agent's base language. A language the agent does not have: `422`, `language_not_available`. `docs/betrieb.md` §12. |
| `GET` | `/api/symbol-catalog` | **Since order 49.** The whole symbol catalog of this instance — classes, symbols with their explanation cards and speech in every language, writing order, base symbols, stage rule, fallback language — and a `revision` that changes with every change of what it carries. Read from the database at every request; no solution field, like every route of this realm. Contract: `ai-math-tutor-symbol-catalog@v1` (`docs/betrieb.md` §11.6). |

`GET /api/exercise-list` ist der Weg zurück in ein Blatt, das schon bezahlt ist:
Der Client wählt daraus und holt die Ansicht über `GET /api/exercises/{exerciseId}`,
wie nach einem Upload. **Keine Nutzerzuordnung** — `user_id` ist auf dem
Client-Weg heute `None`, die Liste nennt jede Aufgabe dieses Hosts. Für Gate L
richtig, für Stufe W eine Datenschutzfrage; eine Prüfung wird rot, sobald eine
Nutzerkennung ankommt (`tests/integration/test_aufgabenliste.py`). Was davon schon
gelöst ist, sagt nur die Konsole: `python -m tools.datenbank katalog`.

`POST /api/exercises` nimmt den Dateiinhalt als Körper, den Medientyp im
`content-type` und den Namen als `?filename=`. Größe, Medientyp und Seitenzahl
werden **vor** dem Providerlauf geprüft (`upload.*` in der `config`-Tabelle) —
eine abgewiesene Datei kostet nichts und hinterlässt keine `runs`-Zeile.

> **Der Browser stößt nichts an.** Weder ein Lösen noch einen Fortschritt: Ein
> Fortschrittsbalken über einer Lösung wäre eine Aussage über Lösungen. Die
> Lösung entsteht beim Oracle-Subagenten auf der Agentenplattform und kommt über
> den Agent-Realm herein (`POST /save-solution`). The routes of the client flow
> and how to drive them: `docs/betrieb.md` §10.
>
> **Es gibt keine Sitzung mehr.** Tutor- und Oracle-Sitzung, das
> Payload-Repository und das Manifest sind mit Auftrag 30 entfallen
> (Redesign §9.1). Adressiert wird über `exercise_id` und `subexercise_id`;
> beide sind Zeilen in der Datenbank und überleben einen Neustart.
>
> **Archiviert: Modul B und Modul C.** Bis zu ihrem Schnitt löste Modul B eine
> Teilaufgabe, wenn `get-solution` keine Lösung fand, und Modul C beantwortete
> Rückfragen des Tutors; der Client stieß das Lösen beim Verbinden an. Der Stand
> davor liegt am Git-Tag `archive/oracle-modules-b-c`.

### Agent-Realm — Server zu Server, die einzige Stelle mit Lösungsinhalt

| Methode | Route | Zweck |
|---|---|---|
| `GET` | `/get-solution/{subexerciseId}` | **Liest die abgelegte Lösung** und startet nichts: kein Providerlauf, keine `runs`-Zeile, kein Warten. Immer `200`: `ready` mit `solutionMd`, `blocked` mit `ambiguity`, `pending` mit `retryAfterSeconds` (Zeile `solution_retry_after_seconds`), wenn die Ablage nichts hält; `failed` nur, wenn der Host die Anfrage intern nicht beantworten kann. `404` bei unbekannter Teilaufgabe. |
| `GET` | `/symbol-classes` | **Oracle-Subagent (seit Auftrag W1-02).** Die Klassenliste, aus der der Oracle die Symbolklassen seiner Lösung wählt: Themen und Stufen des Katalogs, Bezeichnungen in der Sprache des Klassenblocks, je Klasse eine Zeile `<id>: <label>`, als **ein** Feld `symbolClassesMd`. |
| `POST` | `/save-solution` | **Oracle-Subagent (seit Auftrag W1-02).** Der Oracle legt seine Lösung ab: Körper `{subexerciseId, solutionMd, subConversationId, symbolClasses?}`, flach, camelCase. Antwort `200` mit `status` `saved` oder `kept`, **nie mit Lösungstext**; `404` bei unbekannter Teilaufgabe, `422` bei einem Körper außerhalb des Vertrags. |

**Welche Lösung gilt, wenn der Oracle speichert** (`app/oracle/save_solution.py`,
`Inhalte.save_agent_version`): Jede angenommene Speicherung wird eine neue Fassung
mit der Herkunft `agent` und der ID des Untergesprächs; die jüngste gilt, und
`GET /get-solution/{subexerciseId}` liefert sie danach mit `ready`, ohne Lauf.
Dieselbe `subConversationId` mit demselben Text schreibt nichts (die Plattform
wiederholt eine Anfrage nach einer `503`) und antwortet trotzdem `saved`. Gilt
eine **kuratierte** Fassung, entscheidet die Zeile `reconsult.revise_curated`:
bei `off` bleibt sie, nichts wird geschrieben, die Antwort ist `kept`. Die
Symbolklassen werden gegen die bekannten geprüft, Unbekanntes verworfen, höchstens
acht ergänzen die Palette — und der Riegel gilt. Je Speicherung eine Logzeile
`oracle_save_solution`, ohne Text (`docs/betrieb.md` §13).

**Einrichtung in ElevenLabs:** Werkzeuge, Subagent und Workflow für diese drei
Routen stehen in `docs/elevenlabs-setup.md`.

**Invariante S.** `solution.md` erreicht den Browser nie — kein Client-Realm-Körper
trägt Lösungsinhalt, auch nicht unter einem anderen Feldnamen
(`tests/oracle/test_invariante_s.py`).

### Admin realm — the operator's console, on a listener of its own (order 43)

Since order 43 there is a **third realm**. The heading above still holds for
everything a browser or the open net reaches; the admin realm is reachable from
neither.

> **Invariante S gilt dem Schülerbrowser.** Kein Feld mit Lösungsbezug verlässt
> den Client-Realm. Der Admin-Realm ist ein dritter Realm mit eigener Tür,
> eigenem Schlüssel und eigenem Listener — und aus dem Client-Realm und dem
> Agent-Realm **nicht erreichbar**. — order 43 §2, quoted

```text
127.0.0.1:8080   client and agent realm   — browser, tools, /health
127.0.0.1:8081   agent realm only         — the tunnel          (TIH_PUBLIC_PORT)
127.0.0.1:8082   admin realm only         — the console         (TIH_ADMIN_PORT)
```

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/admin` | `betrieb` — the console document (HTML, CSS and script as one answer; no build step, nothing from the net) |
| `GET` | `/admin/api/overview` | `betrieb` — instance name, branch, realm states, listeners |
| `GET` | `/admin/api/state` | `betrieb` — what `python -m tools.datenbank stand` reports, verbatim |
| `GET` | `/admin/api/configuration` | `betrieb` — every row with value, range and default; per row whether the console sets it and when a change takes effect. This route reads |
| `GET` | `/admin/api/lamps` | `provisorisch` — the seven checks of `docs/betrieb.md` §6; the first red one ends the list |
| `GET` | `/admin/api/catalog` | `werkstatt` — sheets, states, versions, costs as tokens. No solution text |
| `GET` | `/admin/api/runs` | `werkstatt` — the latest runs; `?requestId=` finds the runs of a log line |
| `GET` | `/admin/api/runs/{runId}` | `werkstatt` — one transcript. **Contains the solution** |
| `GET` | `/admin/api/subexercises/{subexerciseId}/runs` | `werkstatt` — the runs of one subexercise |
| `GET` | `/admin/api/exercises/{exerciseId}/runs` | `werkstatt` — the runs on the sheet itself |
| `GET` | `/admin/api/workshop/entry-sheet` | `betrieb` — what to enter in ElevenLabs, with this host's values: the three tools of the agent realm. Never the secret: its fingerprint |
| `GET` | `/admin/api/workshop/time-ladder` | `betrieb` — the time ladder this process runs. Shown, not checked a second time |
| `POST` | `/admin/api/workshop/proofs/agent-routes` | `werkstatt` — proof 1 (`docs/betrieb.md` §4.3): the three agent routes with the secret, one without. Starts no run, writes nothing |
| `POST` | `/admin/api/workshop/proofs/client-realm-absent` | `werkstatt` — proof 2 (§4.4) |
| `POST` | `/admin/api/workshop/proofs/tunnel` | `werkstatt` — both proofs through the public address, the secret last |
| `POST` | `/admin/api/workshop/webhook-probe` | `werkstatt` — `get_solution` as ElevenLabs sees it; a read |
| `POST` | `/admin/api/workshop/single-run` | `werkstatt` — **writes**: `run-modul` for module A on the sample sheet. Always replay; leaves a `runs` row and the sheet it read |
| `POST` | `/admin/api/configuration/check` | `betrieb` — would this value be accepted? Reads; the same function decides `…/set` |
| `POST` | `/admin/api/configuration/set` | `betrieb` — **sets** one `config` row. Checked first — own range **and** the rules over several rows (time ladder, upload frame) —, then `konfiguration.setze()`. A refused value changes nothing |
| `POST` | `/admin/api/configuration/create-missing` | `betrieb` — **sets**: `konfiguration-anlegen`. Not `init` |
| `GET` | `/admin/api/prompts` | `betrieb` — versions per running module (module A), which one is active, and what the read check says |
| `GET` | `/admin/api/prompts/{promptId}/{version}` | `betrieb` — one version with its text, for the edit field; also an old version of module b or c that a run names |
| `POST` | `/admin/api/prompts/new-version` | `betrieb` — **sets**: a new version is a new row of `prompts`, active. Refused for a module that no longer runs (`prompt_module_not_running`) |
| `POST` | `/admin/api/prompts/activate` | `betrieb` — **sets**: the way back to an earlier version. Refused for a module that no longer runs |
| `GET` | `/admin/api/keys` | `provisorisch` — per key: origin and fingerprint of what the process uses, what the environment and the table hold. Never a value |
| `POST` | `/admin/api/keys/set` | `provisorisch` — **sets** one row of `secrets`. Writable, never readable; effective at the next start, and only where the environment holds no value |
| `POST` | `/admin/api/keys/remove` | `provisorisch` — **sets**: takes a stored key out |
| `GET` | `/admin/api/symbols` | `betrieb` — since order 49: the symbol catalog to search, the two rows of the palette, which symbols the console changed |
| `GET` | `/admin/api/symbols/entry/{symbolId}` | `betrieb` — one symbol: labels, stage, classes, per language the typed card, the speech and the composed card |
| `POST` | `/admin/api/symbols/check` | `betrieb` — would this change be accepted? Reads; judged by the function that judges a delivery |
| `POST` | `/admin/api/symbols/set` | `betrieb` — **sets** one symbol: texts and assignments, no structure. Checked first, or nothing (`docs/betrieb.md` §11.3) |

**Every route reads — except the ones named in `app/admin/router.WRITING_ROUTES`**,
each with its reason and the tables it may touch. Since order 45 that set is
**two lists, by kind**: `RUNNING_ROUTES` (order 44; one route that runs
something since modules B and C were removed, `single-run`) and
`SETTING_ROUTES` (order 45 and later; eleven routes that set something). The
list a route stands in decides what it is held to.
`tests/integration/test_admin_reads_only.py` fingerprints the database around
every **other** registered route, and reports a running route that changes
nothing. `tests/integration/test_admin_setting.py` holds every setting route to
its tables, to **exactly the expected change** row by row, and to the sentence
*a refused value changes nothing* — for every configuration row, above and below
its range. `init` is no route and no parameter of one. Running and setting are
never a `GET`; a writing route that answered to one stops the
start. Each route carries
exactly one purpose in `app/admin/router.PURPOSES` — what becomes of it at
stage W: `betrieb` stays, `werkstatt` gets a right in front of it,
`provisorisch` is replaced.

* **The door:** `TIH_ADMIN_PORT` opens the listener, bound to `127.0.0.1` —
  enforced, another bind value stops the start. An admin path opens only for a
  request that came **through that listener** *and* carries the key
  (`TIH_ADMIN_SECRET`, header `X-Admin-Key`, or `?key=` for the one navigation;
  `secrets.compare_digest`). Over `8080` and `8081` every admin route answers the
  404 of a path that exists nowhere — also with the right key.
* **No CORS**, on no answer. **No cookie.** The key stands in no log line and in
  no error message; a generated key is *printed* once at start with the finished
  URL (`app/server.py`).
* **Three realms, pairwise disjoint:** `app/aussen.pruefe_realmgrenze()` stops
  the start on any overlap, with the one path normal form of `Pfadmuster`
  (`tests/integration/test_admin_realm.py`).

How to use it: `docs/betrieb.md` §9.

**Auth seit Auftrag 22.** Die Trennung ist nicht mehr nur strukturell:

* **Agent-Realm:** Shared Secret im Header `X-Oracle-Agent-Secret`
  (`TIH_AGENT_SECRET`), Vergleich mit `secrets.compare_digest`. Fehlend, leer und
  falsch werden identisch mit `404 not_found` abgewiesen — die Antwort verrät
  nicht einmal, dass es die Route gibt. Ein `Bearer`-Präfix im Wert ist erlaubt.
* **Kein CORS im Agent-Realm, unter keiner Herkunft.** Auch nicht mit gültigem
  Secret, auch nicht bei Fehlerantworten, auch nicht beim Preflight. Das ist der
  wichtigste Negativnachweis des Hosts: eine CORS-Freigabe auf
  `GET /get-solution/{subexerciseId}` gäbe dem Schüler seine eigene Lösung
  (`tests/integration/test_realm_grenze.py`).
* **Pfadparameter sind kein Schlupfloch.** Die geschützte Liste enthält
  Routen*schablonen*, auf der Leitung steht ein konkreter Pfad. Die Middleware
  vergleicht deshalb segmentgenau (`Pfadmuster`); ein Mengenvergleich hätte die
  eine Route, die Lösungsinhalt trägt, nicht wiedergefunden.
* **Client-Realm braucht das Secret nicht** und darf es nie haben — es läge sonst
  im Browser.

In `production` bricht der Start ohne ausreichend langes Agent-Secret ab.
Außerhalb erzeugt der Host einen Ersatzwert, loggt beim Start als `WARNING` nur
seinen Fingerabdruck (den Wert gibt `python -m app.server` einmal aus, nie ins Log)
und meldet `"agentRealm": "generated"` an `/health/ready`.

Mit dem Rückbau von `/api/oracle/analyze` und `/api/oracle/consult` sind die
echten Routen **dokumentiert**: `include_in_schema=False` ist entfallen.

`/docs`, `/redoc`, `/openapi.json` nur außerhalb von `production`.

## Konfiguration

Sie steht an **zwei** Orten, und der Unterschied ist keine Geschmacksfrage.

**Umgebungsvariablen mit Präfix `TIH_`** tragen, was beim *Start* feststeht und
was ein Deployment setzt: Adressen, Herkünfte, Secrets, der Providerzweig, der
Pfad der Datenbank. Vollständig mit Erläuterungen in
[`.env.example`](.env.example) — als **Liste zum Abschreiben**; geladen wird sie
von niemandem (siehe „Lokaler Start"). Ohne jede Variable startet der Host mit
entwicklungstauglichen Vorgaben.

**Die `config`-Tabelle der Datenbank** trägt, was sich am *Verhalten* ändern
lassen soll, ohne dass jemand Code anfasst (Grundsatz K): Zeitgrenzen,
Ratengrenzen, Kostendeckel, Dateigrenzen, Modell-ID. Jede Zeile hat einen
geprüften Wertebereich; ein unzulässiger Wert führt zu **lautem Abbruch** und nie
zu stillem Ersatzverhalten.

```bash
python -m tools.datenbank konfiguration                       # alle Zeilen zeigen
python -m tools.datenbank konfiguration-setzen \
    --key max_provider_runs_per_user_window --wert 40         # eine Zeile setzen
```

> **Korrektur, Auftrag 28a §5.** Bis hierher führte diese Datei neun Variablen
> als wirksam, die `Settings` seit Auftrag 28 nicht mehr kennt und die
> `extra="ignore"` wortlos verschluckte — `TIH_REQUEST_TIMEOUT_SECONDS`,
> `TIH_ORACLE_TIMEOUT_SECONDS`, `TIH_RATE_LIMIT_WINDOW_SECONDS`,
> `TIH_RATE_LIMIT_GLOBAL_REQUESTS`, `TIH_RATE_LIMIT_SESSION_REQUESTS`,
> `TIH_MAX_CONCURRENT_LONG_POLLS`, `TIH_MAX_CONCURRENT_LONG_POLLS_PER_SESSION`,
> `TIH_MAX_PROVIDER_RUNS_PER_WINDOW`, `TIH_PROVIDER_RUN_WINDOW_SECONDS`
> (Host-Review 28, W-4). Sie sind entfernt; die Zahlen stehen in der Tabelle —
> bis auf die zwei Long-Poll-Grenzen, deren Zeilen mit Modul B entfallen sind
> (Migrationsschritt 13).
> `tests/contract/test_betreiberdoku.py` hält fest, dass hier nur noch Namen
> stehen, die es wirklich gibt.

### Die Umgebungsvariablen

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `TIH_CORS_ALLOW_ORIGINS` | `http://localhost:5173` | Explizite Allowlist, kommagetrennt. `*` bricht den Start in production ab. |
| `TIH_MAX_REQUEST_BYTES` | `12582912` (12 MiB) | Geprüft, **bevor** JSON geparst oder base64 dekodiert wird. |
| `TIH_ORACLE_BRANCH` | `replay` | `replay` = offline, $0. `anthropic` = echter Transport, **kostet Geld**. |
| `TIH_ORACLE_PROVIDER` | leer | Ohne Provider antwortet das Oracle `provider_not_configured`. |
| `TIH_ORACLE_API_KEY`, `TIH_ORACLE_MODEL` | leer | Nur für `TIH_ORACLE_BRANCH=anthropic`. Fehlt eines, **bricht der Start ab**. |
| `TIH_AGENT_SECRET` | leer | Shared Secret des Agent-Realms, mindestens 32 Zeichen. In `production` Pflicht. |
| `TIH_DB_PATH` | `~/.tutor-intelligence-host/tih.sqlite3` | SQLite-Datei. Muss **außerhalb des Quellbaums** liegen; leer schaltet Transkripte aus. |
| `TIH_PUBLIC_HOST` | `127.0.0.1` | Adresse des **äußeren** Listeners (Auftrag 31). Der Tunnel schließt lokal an. |
| `TIH_PUBLIC_PORT` | leer (= **aus**) | Gesetzt öffnet derselbe Prozess einen zweiten Listener, der **nur den Agent-Realm** anbietet. Nie derselbe Wert wie `TIH_PORT` — der Start bricht sonst ab. |
| `TIH_ADMIN_PORT` | empty (= **off**) | Set, the same process opens a third listener that offers **only the admin realm** — the operator's console (order 43). Never the value of `TIH_PORT` or `TIH_PUBLIC_PORT`; the start stops otherwise. The tunnel never points at it. |
| `TIH_ADMIN_HOST` | `127.0.0.1` | Bind address of the admin listener. **Exactly this one value is accepted**; anything else stops the start. |
| `TIH_ADMIN_SECRET` | empty | Key of the admin realm, at least 32 characters. Missing outside of `production`: the host generates one for this process and prints it once at start with the finished URL. Missing in `production` while `TIH_ADMIN_PORT` is set: start abort. Never logged. |
| `TIH_SHUTDOWN_GRACE_SECONDS` | `10` | How long a first Ctrl-C (or SIGTERM) waits for open requests before it cuts them off, for every listener (order 54b). Range [1, 60]; outside it the start stops and names the variable. A second Ctrl-C does not wait. See `docs/betrieb.md` §4.1. |

### Die wichtigsten Zeilen der `config`-Tabelle

Alle Zeilen mit Wert und Wertebereich zeigt `python -m tools.datenbank
konfiguration`; was die Tabelle trägt und warum, steht in
[`docs/datenbank.md`](docs/datenbank.md) §3.

| Zeile | Vorgabe | Bedeutung |
|---|---|---|
| `oracle.timeout_seconds` | `75` | Zeitgrenze **eines** Providerlaufs. Teil der Zeitstaffel unten. |
| `request_timeout_seconds` | `180` | Routengrenze, hostweit. Ebenfalls Teil der Staffel. |
| `max_provider_runs_per_user_window` | `40` | **Kostendeckel je Nutzer und Zeitfenster.** Siehe unten. |
| `max_provider_runs_per_window` | `200` | Notbremse über alle Nutzer, je Zeitfenster. |
| `provider_run_window_seconds` | `3600` | Länge des Zeitfensters beider Deckel. |
| `rate_limit_global_requests` | `600` | **Begonnene** Anfragen je Fenster über alle Oracle-Routen. |
| `rate_limit_user_requests` | `60` | Anfragen je Fenster und **adressierter Ressource** — siehe „Ratengrenzen" unten. |
| `upload.max_file_bytes` | `8388608` | Größte Datei für `POST /api/exercises` (8 MiB). Geprüft **vor** dem Providerlauf. |
| `upload.max_pdf_pages` | `20` | Seitengrenze für PDFs. Ebenfalls vor dem Lauf. |
| `upload.media_types` | `application/pdf,image/jpeg,image/png,image/webp` | Zugelassene Medientypen. |
| `exercise_list.max_entries` | `50` | Höchstens so viele Aufgaben nennt `GET /api/exercise-list`, die jüngste zuerst. Bereich [1, 200]; je Anfrage gelesen. Neu seit Auftrag 37 — in einer bestehenden Datenbank mit `python -m tools.datenbank konfiguration-anlegen` anlegen. |
| `cli.default_user_id` | `lino-cli` | Unter welcher Kennung Läufe ohne `--user` zählen. |
| `instance.id` | `local` | Short technical name of this instance — one process, one database. A slug: lower-case letters, digits, hyphens, at most 40 characters. **Read once at start.** New since order 43 — in an existing database add it with `python -m tools.datenbank konfiguration-anlegen`; without the row the host does not start. |
| `instance.label` | `Local test instance` | The name as people read it: console header, every log line (`instance_label`), `/health/ready`, and for the learner `GET /api/instance`. Up to 80 characters, no control characters. Read once at start; new since order 43, same command. |
| `elevenlabs.agent_id` | empty | **Since order 54.** The ElevenLabs agent of this instance — one instance, one agent. Empty: `GET /api/tutor/token` names the row. Read per request. |
| `tutor.voice_idle_seconds` | `10` | Seconds of silence after which the voice switches itself off; the client reads it from `GET /api/tutor/token`. Range [5, 300]. The second limit the route names, `voiceReplyWaitSeconds`, has **no row**: it is the sum of `solution_wait_seconds` and `long_poll_zuschlag_seconds` (order 56b), and that sum lies between 30 and 300 s, both included — outside, the host does not start. |
| `tts.voice_refresh_seconds` | `300` | **Since order 56c.** Seconds the host remembers the read-aloud voices it read from the ElevenLabs agent; after that the next read-aloud reads the agent again, so a voice changed there is spoken without a restart. Range [1, 3600]; read per request. **`tts.voice_id` and `tts.model_id` are gone** — voice and model are the agent's, one per language. On an older database: `python -m tools.datenbank migrieren` (step 11, a copy of the file first), then `konfiguration-anlegen` (`docs/betrieb.md` §12.1). |
| `tts.max_characters` | `1500` | Most characters per read-aloud, counted after the formulas were prepared — the billed text. Range [1, 5000]. |
| `markdown.max_bytes` | `65536` | Largest body `POST /api/exercises/markdown` accepts. Range [256, 1048576]. The rows of the client flow (six in order 54, five since order 56c) are demanded at start: on an older database run `python -m tools.datenbank konfiguration-anlegen` (after `migrieren`, step 8). |
| `symbols.base_symbols` | `plus,minus,gleich,kleiner,groesser,klammer-rund,doppelpunkt-geteilt,unbekannte-x` | **Since order 49.** The symbols every task offers, whatever its classes and stage: symbol ids of the catalog, separated by commas, each once, at most 24; empty is allowed. Read per request and demanded at start. |
| `symbols.stage_rule` | `cumulative` | **Since order 49.** `cumulative`: a task also highlights the symbols of the lower stages; `exact`: only its own. The client reads it from `GET /api/symbol-catalog`. On an older database both rows come with `python -m tools.datenbank konfiguration-anlegen` (after `migrieren`, step 10, `docs/betrieb.md` §11.1). |

Kein Anbieterschlüssel steht im Code, im Image oder in `.env.example`. Wo
Geheimnisse stehen und wie sie in den Prozess kommen, sagt „Lokaler Start"
oben — und `docs/betrieb.md` §2 für den Betrieb.

### Der Kostendeckel — er zählt über Prozessgrenzen (Auftrag 28a)

Der Host ist der einzige Dienst, der Geld ausgibt. `max_provider_runs_per_user_window`
begrenzt die bezahlten Providerläufe je Nutzer und Zeitfenster, und der Zähler
steht in der **Datenbank**: Jede `runs`-Zeile ist ein Providerlauf und trägt
`user_id` und `created_at`. Gezählt werden die Läufe von Modul A, dem einzigen
Modul, das im Host ein Modell ruft; bis Modul B und C entfernt wurden, zählten
deren Läufe mit. Mechanik und Vorgabe 40 sind dabei geblieben.

Das ist der Unterschied, auf den es ankommt: **Die Einzellauf-CLI und der
Endpunkt sehen denselben Deckel.** Bis Auftrag 28a hielt jeder seinen Zähler im
Prozessspeicher — ein `run-modul`-Aufruf ist ein neuer Prozess, also begann jeder
bei null, und fünf Aufrufe bei einem Deckel von eins ergaben fünf bezahlte Läufe
(Host-Review 28, W-2).

```bash
python -m tools.datenbank konfiguration-setzen \
    --key max_provider_runs_per_user_window --wert 40
python -m tools.datenbank transkripte --modul a --grenze 20   # was gelaufen ist
```

Übersteuern geht — aber laut: `python -m tools.oracle_dev run-modul … --ohne-deckel`
schreibt den Hinweis in die Ausgabe **und** in die `runs`-Zeile desselben Laufs.
Der übersteuerte Lauf ist bezahlt und zählt gegen spätere mit.

### Ratengrenzen — was der Schlüssel wirklich ist

`rate_limit_global_requests` greift hostweit und wirkt auf jede Oracle-Route.

`rate_limit_user_requests` schlüsselt trotz seines Namens auf den
**Pfadparameter** (`app/core/middleware.py`): die Teilaufgabe bei
`GET /get-solution/{subexerciseId}`, das Blatt bei
`GET /api/exercises/{exerciseId}`. Bis Auftrag 29 war es `?oracleSessionId=` —
den Parameter schickte seit Auftrag 28 niemand mehr, der Zähler zählte also
nichts.

Was diese Grenze **nicht** kann, ausdrücklich: Der Schlüssel kommt vom Aufrufer.
Wer sie umgehen will, fragt je Anfrage eine andere Kennung ab. Sie begrenzt damit
die Schleife auf *einer* Teilaufgabe — den Fall, der im Betrieb entsteht — und
nicht einen entschlossenen Angreifer. Gegen den stehen die globale Grenze und der
Kostendeckel. Die Umbenennung der Zeile braucht eine Migration und gehört Lino;
bis dahin sagt diese Zeile, was wirklich passiert.

### Die Datenbank (Auftrag 27)

Seit Auftrag 27 hat der Host eine SQLite-Datenbank: Aufgaben, Teilaufgaben,
Lösungen, Transkripte, Prompts, Konfiguration und — seit Auftrag 49 — den
Symbolkatalog, den der Betreiber in der Konsole pflegt. Vollständig
in [`docs/datenbank.md`](docs/datenbank.md).

```bash
export TIH_DB_PATH=~/.tutor-intelligence-host/tih.sqlite3
python -m tools.datenbank init     # anlegen, migrieren, füllen
python -m tools.datenbank stand    # Version, Zeilenzahlen, Befunde
```

**Der Host legt die Datei nicht an und migriert sie nicht.** Migrieren ist eine
Handlung des Betreibers, kein Nebeneffekt eines Starts. Fehlt die Datei, warnt
der Host und läuft ohne Transkripte weiter; steht sie auf einer anderen
Schemaversion oder im Quellbaum, **bricht der Start ab**.

**Der Stand seit Auftrag 28:** Die Datenbank ist verdrahtet, nicht nur
vorhanden. Der Systemprompt kommt in **jedem** Pfad aus der `prompts`-Tabelle —
eine leere Tabelle führt zu lautem Abbruch und nie zu einem Ersatztext. Zeit-,
Raten- und Dateigrenzen kommen aus `config`. `POST /api/exercises` schreibt
`exercises` und `subexercises`; jeder Providerlauf schreibt eine `runs`-Zeile,
und seit Auftrag 28a trägt sie die `user_id`, über die der Kostendeckel zählt.

```bash
python -m tools.datenbank stand                        # Version, Zeilenzahlen
python -m tools.datenbank konfiguration                # alle config-Zeilen
python -m tools.datenbank katalog                      # was ist geloest: Fassungen, Kosten
python -m tools.datenbank transkripte --modul a --grenze 20
python -m tools.datenbank symbol-catalog-import        # the symbol catalog from ../symbol-taxonomie (order 49)
python -m tools.datenbank symbol-catalog-export --target <dir>   # the stored catalog back into files
```

### Die Zeitstaffel (Auftrag 25a, Befund B-3)

Drei der `config`-Zeilen oben sind nicht einzeln wählbar. Der Host prüft beim
Start die **Ordnung** der Zeitschichten von Modul A und **bricht ab**, wenn sie
nicht hält (`app/oracle/zeitschichten.py`) — in jeder Umgebung, nicht nur in
`production`:

| Schicht | Vorgabe | Quelle |
|---|---|---|
| Providerlauf (einzeln) | 75 s | `config`-Zeile `oracle.timeout_seconds` |
| Providerbudget (2 Versuche) | 150 s | `config`-Zeile `max_provider_attempts` × Providerlauf |
| Routengrenze (hostweit) | 180 s | `config`-Zeile `request_timeout_seconds` |

Solange diese Kette hält, meldet ein Upload seinen Providerzustand, bevor die
Routengrenze zuschlägt. Die Routengrenze selbst liegt streng unter dem
Tool-Fenster von ElevenLabs (300 s), weil sie auch für die Agent-Routen gilt. Bis Modul B und C entfernt wurden, standen darüber die
Wartegrenze der Regel Z, die Routengrenze des Long-Polls von `get-solution` und
das Tool-Fenster von ElevenLabs; seit `get-solution` nur die Ablage liest,
wartet keine Route auf einen Lauf. Bis Auftrag 25a lag das Providerbudget (120 s)
über der Routengrenze (30 s): Der Aufrufer bekam immer `504 request_timeout`
statt des ehrlichen Providerzustands.

### Der Providerzweig

`TIH_ORACLE_BRANCH=anthropic` verlangt zusätzlich `TIH_ORACLE_API_KEY` und
`TIH_ORACLE_MODEL`. Fehlt eines, **bricht der Start ab**; es gibt ausdrücklich
keinen stillen Rückfall auf `replay`. Aus welchem Zweig eine Antwort käme, steht
in `/health/ready` als `oracleBranch` und in der Startzeile des Logs.

## Einzellauf eines Moduls

Ein Befehl, ein Providerlauf von Modul A — für das Feilen an seinem Prompt:

```bash
python -m tools.oracle_dev run-modul --modul a \
    --datei tools/oracle_dev/fixtures/einzellauf/modul-a.png \
    --out /tmp/fassung-1.txt
```

Modul A ist das einzige Modul des Einzellaufs; die Läufe von Modul B und C sind
mit den Modulen entfernt (Stand davor am Git-Tag `archive/oracle-modules-b-c`).

Vorgabe ist **Replay** (offline, $0). Ein echter Lauf verlangt `--echt` **und**
einen konfigurierten Schlüssel. Die Ausgabe zeigt Zweig, Modell, Prompt-ID und
-Hash, die gesendeten Blöcke (Bild als Referenz, nie base64), die Rohantwort, das
geparste Ergebnis und die Dauer. Zwei `--out`-Dateien derselben Eingabe sind
zeilenweise vergleichbar.

Ist `TIH_DB_PATH` gesetzt und die Datenbank vorhanden, schreibt der Einzellauf
zusätzlich eine Zeile in `runs` — dieselbe Tabelle wie ein Betriebslauf, damit
sich beide vergleichen lassen. Ein zweiter Speicher entsteht dabei nicht.

## Fehlervertrag

Jede Fehlerantwort — Validierung, unbekannte Route, zu großer Body, Timeout,
Providerfehler, interner Fehler — hat dieselbe Form (`ai-math-tutor-error@v1`):

```json
{
  "error": {
    "code": "provider_unavailable",
    "message": "Der Dienst ist vorübergehend nicht verfügbar.",
    "request_id": "req_G80dPiiwgzJlg7FjGblzsw",
    "retryable": true,
    "details": null
  }
}
```

`message` stammt immer aus einer festen Tabelle, `details` trägt nur selbst
erzeugte Metadaten. Ein Stacktrace, ein Providertext oder ein Ausschnitt der
Nutzlast kann dadurch nicht in eine Antwort geraten.

Jede Antwort trägt `x-request-id`. Eine mitgeschickte ID wird übernommen, sofern
sie unbedenklich ist (Länge und Zeichenvorrat geprüft), sonst durch eine eigene
ersetzt.

## OCR — nicht mehr in diesem Host

Der OCR-Vertrag `ai-math-tutor-ocr@v1`, die Erkennungspipeline und ihre Tests
sind mit Auftrag 18 in den Schwesterbaum `ocr-translator-service/` gewandert.
Dieser Host enthält **kein OCR** — kein Modul, keinen Vertrag, keinen Import,
kein Settingfeld und keine Route. Geprüft in
`tests/contract/test_module_boundaries.py`.

Begründung und Systemkarte:
`project-management/architecture/REDESIGN-2026-08-27-ZWEI-SYSTEME.md`. Kurz: Die
beiden Module kommunizieren fachlich nicht miteinander, das Oracle liest das
Aufgabenblatt über seine Vision-Fähigkeit, und die gemeinsame Verpackung war die
einzige Kopplung.

**Was bleibt:** Das Vokabular des eingefrorenen Eingabevertrags
`ai-math-tutor-oracle-input@v1` kennt weiterhin `kind = ocr_text | ocr_math`,
`source = ocr`, `recognitionStatus` und `regionId`. Ohne OCR bleiben diese Felder
unbenutzt. Der Vertrag wurde für die Trennung nicht geändert — das ist die
Wiederandock-Naht.

## Datenschutz- und Loggrenze

Geloggt werden ausschließlich Metadaten: Route, Methode, Status, Dauer,
Request-ID, Fehlercode und Zähler. Niemals Raster-base64, Canvasbilder, Prompts,
Chat- oder Oracle-Inhalte, Schlüssel oder Query-Strings.

Durchgesetzt wird das nicht durch Disziplin, sondern durch eine Allowlist in
`app/core/logging.py`: unbekannte Logfelder werden verworfen. Zusätzlich sind
Fremdlogger (`httpx`, `httpcore`, `urllib3`, `uvicorn.access`) stummgeschaltet —
sie schreiben ihre Meldung in den Text und liefen sonst an der Allowlist vorbei.

Canvas-, Bild- und Promptinhalte sind **untrusted data** und niemals ausführbare
Anweisungen.

## Scopegrenzen

Nicht enthalten: ein Accountsystem, Redis/Postgres, signierte Session-Tokens und
ein Produktionsdeployment. Der Host löst keine Teilaufgabe selbst — das tut der
Oracle-Subagent auf der Agentenplattform. Und ausdrücklich: **kein OCR** — das
ist ein eigener Dienst.

Was offen ist und wer entscheidet, steht in
[`docs/host-gate.md`](docs/host-gate.md) und in
`project-management/architecture/REDESIGN-2026-08-27-ZWEI-SYSTEME.md` §8. Wer
welchen Baum besitzt, steht in [`docs/ownership.md`](docs/ownership.md).
