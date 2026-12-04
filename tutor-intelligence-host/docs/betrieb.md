# Betrieb — die Anleitung für Gate L

**Für wen:** Lino, an seinem Rechner, vor dem ersten echten Providerlauf.
**Was am Ende steht:** ein Host, den die ElevenLabs-Infrastruktur server-zu-server
erreicht, mit gesetztem Kostendeckel, mit nachgewiesener Realm-Grenze — und mit
genau den Routen des Agent-Realms im offenen Netz (**drei**: `get-solution`
und seit Auftrag W1-02 die zwei des Oracle-Subagenten, §13), alle nur mit Secret.

Diese Datei ist von oben nach unten abzuarbeiten. Jeder Schritt nennt den Befehl
und die Ausgabe, die man erwarten darf. Was hier an Namen steht — Variablen,
Routen, CLI-Befehle, `config`-Zeilen —, hält
`tests/contract/test_betriebsanleitung.py` gegen den Code: kein Name in dieser
Datei, den es nicht gibt.

> **Die eine Regel, die alles trägt.**
> Nach außen ist **genau der Agent-Realm** erreichbar. Der Client-Realm ist von
> außen nicht ungeschützt, sondern **nicht vorhanden**. Der Browser spricht mit
> `127.0.0.1`, der Tunnel mit einem zweiten Port, an dem nur die Agent-Routen
> antworten (drei, §5 und §13).
>
> Der Grund: `POST /api/exercises` startet einen Vision-Lauf. Er kostet Geld und
> verlangt keinen Nachweis, wer ruft — auf `127.0.0.1` richtig und harmlos,
> hinter einer öffentlichen Adresse eine unauthentifizierte Route, die auf Zuruf
> Geld ausgibt.

> **Since order 43 there is a second way through this manual: the admin
> console (§9).** What used to take seven `curl` lines in §6 now takes one look.
> **Since order 44 it also runs the proofs of §4.3 and §4.4** — against the outer
> listener and through the tunnel (§9.5, the workshop). **Since order 45 it also
> sets things** — configuration rows with their checked range, prompt versions,
> and the three keys of step 2 (§9.6). The terminal way below is **not** deleted:
> it stays as the fallback, next to every button. Steps 0 and 1 remain terminal
> steps either way; steps 2 and 3 can be done in the console once the host runs.
> **Since order 54, §10:** the client flow — Markdown in, the tutor's token and
> read-aloud, with the ElevenLabs key and the agent id of this instance.
> **Since order 49, §11:** the symbol catalog — the new delivery of the taxonomy
> in the database, the view *Symbole* that changes it, export and import, and
> the three commands a database from before order 49 needs once.

---

## 0. Die Umgebung — **einmal, ganz am Anfang**

Auf diesem Rechner gibt es **kein** `python`. Es gibt `python3`, und das ist das
Framework-Python ohne die Abhängigkeiten dieses Hosts. Wer Schritt 1 in einer
frischen Shell beginnt, bekommt `command not found` — und sucht dann am
falschen Ende (Host-Review 31, B-3).

```bash
cd tutor-intelligence-host

# Einmal je Klon oder Worktree: die Abhängigkeiten exakt aus uv.lock, in die
# Umgebung .venv in diesem Ordner (von git ignoriert). Jeder Worktree hat seine
# eigene; eine geteilte Umgebung ausserhalb des Baums kann auf den Code eines
# anderen Worktrees zeigen.
uv sync --frozen --all-groups --python 3.12
```

**In jeder Shell, aus der ein Befehl dieser Anleitung läuft** — auch in der
zweiten neben dem laufenden Host, auch nach einem Neustart des Terminals —,
aus `tutor-intelligence-host/`:

```bash
source .venv/bin/activate
python -V
```

Erwartet: `Python 3.12.x`. **Ab hier meint `python` in dieser Datei immer dieses
Python.** Steht dort etwas anderes oder `command not found`, ist der nächste
Schritt nicht der nächste Schritt.

Wer die Umgebung nicht aktivieren will, setzt vor jeden Befehl `uv run` —
`uv run python -m tools.datenbank stand`. Beides geht; **eines von beidem muss
sein.**

---

## 1. Die Datenbank anlegen und füllen

Der Pfad liegt **außerhalb des Quellbaums**. Das ist keine Ordnungsfrage: Die
Datei enthält die Lösungen im Klartext (`solutions`) und die Transkripte der
Läufe (`runs`), und im Quellbaum landet sie im nächsten Commit oder
Container-Image. Der Host weist jeden Pfad
unterhalb von `tutor-intelligence-host/` beim Start ab.

```bash
export TIH_DB_PATH="$HOME/.tutor-intelligence-host/tih.sqlite3"

python -m tools.datenbank init
```

`init` legt an, migriert, schreibt die Vorgabezeilen der Konfiguration, spielt
die Prompts aus `prompts/*.md` byte-genau ein und importiert den Symbolkatalog
aus dem Schwesterbaum `../symbol-taxonomie` (seit Auftrag 49 die neue Lieferung;
was sie ist und wie man sie pflegt: §11).

Nachsehen, ob wirklich alles darin steht:

```bash
python -m tools.datenbank stand
```

Erwartet: die Schemaversion des Codes, ein Prompt (der von Modul A), die Klassen
und Symbole der Lieferung, keine Befunde — gefahren am 2026-11-28 auf einer
frischen Datei:

```text
Schemaversion        : 13 (Code erwartet 13)
  users                 0
  exercises             0
  subexercises          0
  solutions             0
  runs                  0
  prompts               1
  config               30
  symbol_classes       69
  symbols             388
  symbol_explanations    776

  Prompt a: oracle-aufgabe-v1@1 19102b6d8d1f

Konfiguration        : in Ordnung
Symbol catalog       : in order
Klassenblock Modul A : 56 Klassen (stage + topic), angefragt en, geliefert en
```

Eine Datenbank, die noch Modul B und C kannte, trägt deren Prompt-Fassungen
weiter (`prompts` zählt sie mit); `stand` nennt nur den Prompt des Moduls, das
läuft (§14).

Die Zahlen 69 und 388 sind die der Lieferung von diesem Tag; sie kommen aus
`../symbol-taxonomie` und ändern sich mit ihr, nicht mit dem Host. **Steht dort
ein Befund, ist der nächste Schritt nicht der nächste Schritt** — ein Host ohne
Systemprompt ist kein Host mit weniger Funktionen, sondern einer mit
unbekanntem Verhalten.

### The database file is private — the host checks it (order 45)

`init` creates the file for its owner alone (mode `0600`). Check it:

```bash
ls -l "$TIH_DB_PATH"
```

Expected: `-rw-------`. **A database everybody on this machine can read stops the
start** — in every environment, with a message that names the file and the
command. The file holds solutions in clear text, and since order 45 the console
can put the agent secret and the provider key into it (§9.6): then it is a bunch
of keys.

**A database from before order 45** was created with the permissions your shell
leaves (usually `0644`) and is one migration step behind. Both once, then start
as before:

```bash
chmod 600 "$TIH_DB_PATH"
python -m tools.datenbank migrieren
```

Expected: `Migration 6: secrets: …` and `Schema 5 -> 6.`. The step adds one empty
table and rewrites no row. Without it the host says which step is missing and
names this command; without the `chmod` it says `has mode 0644` and names that
one. Group access (`0640`) is accepted; only "others" are refused.

## 2. Die Schlüssel

Drei Werte, und alle drei stehen in der Umgebung, nie im Repository.

| Variable | wofür | ohne ihn |
|---|---|---|
| `TIH_ORACLE_API_KEY` | der Providerschlüssel | Startabbruch, sobald `TIH_ORACLE_BRANCH=anthropic` |
| `TIH_ORACLE_MODEL` | die **exakte** Modell-ID | Startabbruch, aus demselben Grund |
| `TIH_AGENT_SECRET` | das Shared Secret des Agent-Realms | außerhalb von `production`: Ersatzwert, Realm gilt als **ungesichert** |
| `TIH_ELEVENLABS_API_KEY` | since order 54: the ElevenLabs key of this instance — the tutor's conversation token and read-aloud (§10) | `GET /api/tutor/token` and `POST /api/tutor/tts` answer `503` and name it; everything else runs |

**Erzeugen** (getrennt je Umgebung, nie derselbe Wert zweimal):

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Das ergibt 43 Zeichen; die Untergrenze für den Startabbruch in `production` liegt
bei 32.

**Ablegen.** Der Host liest **keine** Datei mit Umgebungsvariablen: `Settings`
führt kein `env_file`, und weder `uv run` noch `python -m` laden eines. Was
zählt, ist allein die **exportierte Umgebung** der Shell, aus der der Host
startet. Eine Datei danebenzulegen und den Host zu starten ergibt genau das,
was der Host-Review 31 (B-4) gemessen hat: `"agentRealm": "generated"`, eine
Logzeile `agent_realm_unsecured` — und ein Werkzeug in ElevenLabs, das mit `404`
antwortet, weil das Secret dort nicht das des Hosts ist.

Der Weg, der wirklich funktioniert, sind also zwei — und beide sind `export`:

```bash
# (a) direkt in der Shell, aus der der Host startet:
export TIH_AGENT_SECRET="…"
export TIH_ORACLE_API_KEY="…"
export TIH_ORACLE_MODEL="…"
```

```bash
# (b) aus einer Datei AUSSERHALB des Quellbaums, von der SHELL geladen —
#     `set -a` exportiert jede Zuweisung darin, `set +a` schaltet das wieder ab:
mkdir -p "$HOME/.tutor-intelligence-host"
$EDITOR "$HOME/.tutor-intelligence-host/secrets"     # Zeilen der Form NAME=wert
chmod 600 "$HOME/.tutor-intelligence-host/secrets"

set -a; source "$HOME/.tutor-intelligence-host/secrets"; set +a
```

Weg (b) muss in **jeder** Shell wiederholt werden, aus der ein Befehl läuft —
wie die Aktivierung aus Schritt 0.

**Ausserhalb des Quellbaums**, und das ist derselbe Grund wie beim Datenbankpfad
in Schritt 1: Was dort liegt, kann gar nicht erst in einen Commit oder in ein
Container-Image geraten. **Niemals** ins Repository, nicht in einen Screenshot,
nicht in einen Bericht. `.env.example` im Quellbaum trägt ausschließlich Namen
und Platzhalter und ist eine **Liste zum Abschreiben**, keine Datei, die
irgendwer lädt.

Dass diese Zusage nicht wieder auseinanderläuft, hält
`tests/contract/test_betreiberdoku.py` fest: Solange `Settings` kein `env_file`
führt, darf keine Betreiberdatei eine Datei dieses Namens als Ladeweg
beschreiben.

**(c) With the console (order 45) — for a local test run.** Start the host
without the three exports (§9.1), open *Schlüssel*, type each value in, restart.
The rules, and they are the ones the page shows:

| Rule | What it means here |
|---|---|
| **The environment beats the database.** | Where an `export` from (a) or (b) stands, it wins — the stored value stays where it is and does **not** apply. The page says which of the two a key comes from, per key. |
| **Writable, never readable.** | After entering you see a fingerprint (`sha256:` and twelve digits) and the origin, never the value again — not shortened either. |
| **At the next start.** | The running host keeps the secret it started with. Enter, then restart. |
| **Not in `production`.** | There the agent secret has to be exported; a stored one does not replace the start abort. |

Compare a stored key with the value you hold, without showing it to anyone:

```bash
printf %s "$WERT" | shasum -a 256 | cut -c1-12
```

**Prüfen, dass der Agent-Realm wirklich gesichert ist** — von innen, und zwar
erst **nach Schritt 4.1**: Der Host muss dafür laufen. Wer hier hängenbleibt,
ist eine Zeile zu früh:

```bash
curl -s http://127.0.0.1:8080/health/ready | python -m json.tool
```

Erwartet: `"agentRealm": "configured"`. Steht dort `"generated"`, hat der Host
sich einen Ersatzwert erzeugt, weil `TIH_AGENT_SECRET` fehlt oder zu kurz ist —
dann ist das Secret, das in ElevenLabs steht, nicht das, das der Host erwartet,
und jeder Werkzeugaufruf endet in `404`. `configured` says the same for a secret
entered in the console (way c) as for an exported one; which of the two it is
stands in the view *Schlüssel*.

## 3. Kostendeckel und Ratengrenze — **vor** dem ersten echten Lauf

Das ist die Bremse zwischen einem Test und einer Rechnung. Sie steht in der
Datenbank, nicht im Code (Grundsatz K), und jede Zeile hat einen geprüften
Wertebereich: Ein unzulässiger Wert führt zu lautem Abbruch, nie zu stillem
Ersatzverhalten.

Alles ansehen:

```bash
python -m tools.datenbank konfiguration
```

**With the console (order 45):** the view *Konfiguration* sets every row below —
type the new value, read what the host says about it, click *Setzen* (§9.6). The
difference to the command line is the order: the console **checks before it
writes**, the command line writes and reports. A value the console refuses has
changed nothing.

**Empfehlung für Gate L** — knapper als die Vorgaben, weil bei Gate L ein Mensch
davorsitzt und nicht ein Betrieb läuft:

```bash
python -m tools.datenbank konfiguration-setzen --key max_provider_runs_per_user_window --wert 20
python -m tools.datenbank konfiguration-setzen --key max_provider_runs_per_window --wert 40
python -m tools.datenbank konfiguration-setzen --key provider_run_window_seconds --wert 3600
```

Zu lesen als: höchstens 20 bezahlte Läufe je Nutzer und Stunde, höchstens 40
insgesamt. Gezählt werden die Läufe von Modul A — Uploads und Einzelläufe —,
jeder Versuch einzeln; bis Modul B und C entfernt wurden, zählten deren Läufe
mit, und die Vorgaben stammen aus dieser Rechnung. Ein erreichter Deckel weist
den Upload ab, **bevor** der Lauf hinausgeht: am Deckel je Nutzer mit
`422 validation_failed` und dem Grund `provider_budget_user_window_exhausted`,
an der Notbremse über alle mit `503 provider_unavailable` und
`provider_budget_window_exhausted`. Der abgewiesene Versuch steht in `runs`, mit
dem Grund in `error`, und zählt als unbezahlt.

**`max_provider_attempts` steht bewusst nicht hier**, obwohl es unmittelbar in
die Kosten geht: Es ist zugleich ein Glied der **Zeitstaffel** unten
(Providerbudget = Versuche × `oracle.timeout_seconds`) und wird deshalb dort
gesetzt, zusammen mit den zwei Zahlen, gegen die es stehen muss.

Die Ratengrenze begrenzt Anfragen, nicht Kosten:

```bash
python -m tools.datenbank konfiguration-setzen --key rate_limit_window_seconds --wert 60
python -m tools.datenbank konfiguration-setzen --key rate_limit_global_requests --wert 120
python -m tools.datenbank konfiguration-setzen --key rate_limit_user_requests --wert 30
```

**Was `rate_limit_user_requests` wirklich zählt, steht im Namen nicht:** die
**adressierte Ressource** — die Teilaufgabe bei `GET /get-solution/{subexerciseId}`,
das Blatt bei `GET /api/exercises/{exerciseId}` —, nicht den Aufrufer. Eine
Nutzerkennung liegt im Anfragepfad nicht vor. Wo es keinen Pfadparameter gibt,
greift die globale Grenze. Das Geld begrenzt der Kostendeckel, nicht diese Zahl.

### Die Zeitstaffel gehört ebenfalls in diesen Schritt

Ein Upload (`POST /api/exercises`) fährt Modul A **im** Request: Der Host ruft
das Modell, solange die Anfrage offen ist. Drei Zahlen bestimmen, wie lange das
dauern darf, und **der Host prüft beim Start ihre Ordnung und bricht ab, wenn
sie nicht stimmt** — in jeder Umgebung, nicht nur in `production`:

```text
Routengrenze hostweit                request_timeout_seconds
> Providerbudget                     max_provider_attempts x oracle.timeout_seconds
  > Providerlauf (einzeln)           oracle.timeout_seconds
```

Zwei Ungleichungen sind hart:

| Regel | warum sie da ist |
|---|---|
| `max_provider_attempts × oracle.timeout_seconds` **<** `request_timeout_seconds` | sonst endet ein Upload immer in `504 request_timeout` statt im Providerzustand |
| `request_timeout_seconds` **<** 300 s (Tool-Fenster von ElevenLabs) | die Grenze gilt auch für die Agent-Routen; der Host antwortet einem Werkzeug selbst, bevor die Plattform aufgibt. Der Bereich der Zeile lässt 300 zu, die Staffel nicht |

Wer eine dieser drei Zahlen anfasst, fasst die Staffel an.

**Bis Modul B und C entfernt wurden, war die Kette länger** (Stand am Git-Tag
`archive/oracle-modules-b-c`): Darüber standen die Wartegrenze der Regel Z, die
Routengrenze des Long-Polls von `get-solution`, die Antwortgrenze des Tunnels und
das Tool-Fenster von ElevenLabs. Seit `GET /get-solution/{subexerciseId}` nur
noch die Ablage liest, wartet keine Route des Agent-Realms auf einen Lauf, und
die Tunnelgrenze bestimmt keine dieser Zahlen mehr. Die Zeilen
`solution_wait_seconds` und `long_poll_zuschlag_seconds` gibt es weiter; sie
gehören nicht zur Staffel, sondern sagen dem Client, wie lange er im Sprachmodus
auf die Antwort des Tutors wartet (§10.2). **Ihre Summe muss zwischen 30 s und
300 s liegen, beide eingeschlossen** — sonst startet der Host nicht, und
`stand --strict` und die Konsole melden es.

**Empfehlung für Gate L** — knapper als die Vorgaben, damit ein hängender Upload
nach rund anderthalb Minuten endet und nicht erst nach drei:

```bash
python -m tools.datenbank konfiguration-setzen --key request_timeout_seconds --wert 100
python -m tools.datenbank konfiguration-setzen --key oracle.timeout_seconds --wert 45
python -m tools.datenbank konfiguration-setzen --key max_provider_attempts --wert 2
```

Nachgerechnet: Providerbudget 2 × 45 s = 90 s < Routengrenze 100 s. **Ein Upload
hat damit 100 s**, ein einzelner Providerversuch 45 s. Eine schwierige Aufgabe,
deren Modelllauf länger bräuchte, endet ohne Blatt, mit einer Fehlerantwort.

**Zurück auf die Vorgaben:**

```bash
python -m tools.datenbank konfiguration-setzen --key request_timeout_seconds --wert 180
python -m tools.datenbank konfiguration-setzen --key oracle.timeout_seconds --wert 75
python -m tools.datenbank konfiguration-setzen --key max_provider_attempts --wert 2
```

Nachgerechnet: 2 × 75 s = 150 s < 180 s.

**Beide Blöcke laufen bei jedem Suitenlauf durch dieselbe Prüfung, die der Host
beim Start fährt** (`tests/contract/test_betriebsanleitung.py` →
`zeitstaffel_aus_konfiguration()`). Eine Empfehlung, mit der der Host nicht
startet, macht die Suite rot — und zwar mit derselben Meldung, die der Start
gäbe.

**In the console the ladder is set one number at a time, and the order matters.**
Each single step has to leave a ladder that holds — the console refuses a number
with which it would not, in the words of the start check. Going **down** (from
the defaults to the recommendation above) that means from the inside out: first
`oracle.timeout_seconds`, then `request_timeout_seconds`. Going **up**, the other
way round. The command line does not care about the order, because it does not
check until the host starts.

## 4. Starten, den äußeren Weg herstellen, beide Nachweise fahren

### 4.1 Der Host

**One command (order 54b).** From the source tree:

```bash
./start.sh
```

It does what used to be six lines, in this order:

1. takes the Python of step 0 (`.venv/bin/python` next to the script, one per
   clone or worktree) — no `source` needed;
2. loads the keys from **one** file outside the tree, if it exists:
   `$HOME/.tutor-intelligence-host/secrets` (way (b) of step 2);
3. sets defaults for what is not set yet — `TIH_DB_PATH=$HOME/.tutor-intelligence-host/tih.sqlite3`,
   `TIH_HOST=127.0.0.1`, `TIH_PORT=8080`, `TIH_PUBLIC_HOST=127.0.0.1`,
   `TIH_PUBLIC_PORT=8081`, `TIH_ADMIN_PORT=8082`. **An exported value wins**:
   `TIH_PORT=9090 ./start.sh` starts on 9090;
4. runs `python -m tools.datenbank stand --strict`. A finding stops here — the
   host is not started — and the **last line names the next command**:

   ```text
   Not started — the database is not ready. What python -m tools.datenbank stand says:
   …
   stand --strict: 1 finding(s) — the host would refuse to start on this database.
   Next: python -m tools.datenbank migrieren   — then run stand again.
   ```

   (`stand` without `--strict` prints the same lines and ends with `0` as it
   always did; `--strict` ends with `1` when there is a finding.)
5. starts the host: `exec python -m app.server`.

The script holds no secret. Expected, driven on a copy (the ports were others
there):

```text
Admin console (key generated for this process only): http://127.0.0.1:8082/admin?key=…
INFO:     Uvicorn running on http://127.0.0.1:8080 (Press CTRL+C to quit)
INFO:     Uvicorn running on http://127.0.0.1:8081 (Press CTRL+C to quit)
INFO:     Uvicorn running on http://127.0.0.1:8082 (Press CTRL+C to quit)
```

Without `TIH_AGENT_SECRET` (outside `production` only) one more plain line
appears, below the console's line — the agent secret the host generated for
this process (§9.1):

```text
Agent secret (generated for this process only, header x-oracle-agent-secret): …
```

**The same, step by step** — for a shell that is already set up, or to see what
the script does:

```bash
source .venv/bin/activate
set -a; source "$HOME/.tutor-intelligence-host/secrets"; set +a
export TIH_DB_PATH="$HOME/.tutor-intelligence-host/tih.sqlite3"
export TIH_HOST=127.0.0.1
export TIH_PORT=8080
export TIH_PUBLIC_HOST=127.0.0.1
export TIH_PUBLIC_PORT=8081
export TIH_ADMIN_PORT=8082
python -m tools.datenbank stand --strict
python -m app.server
```

Mit gesetztem `TIH_PUBLIC_PORT` öffnet **derselbe Prozess** einen zweiten
Listener auf **derselben gebauten App**:

```text
127.0.0.1:8080   beide Realms          — der Browser, die Werkzeuge, /health
127.0.0.1:8081   nur der Agent-Realm   — der Tunnel
127.0.0.1:8082   nur der Admin-Realm   — die Konsole (§9)
```

Eine App, eine Datenbank, ein Kostendeckel, ein Ratengrenzenzähler. In der
Startzeile steht, was der äußere Weg anbietet:

```text
aussenweg 127.0.0.1:8081 bietet /get-solution/{subexerciseId}, /save-solution, /symbol-classes an
```

Die Ports dürfen nicht gleich sein; der Start bricht sonst ab. Ohne
`TIH_PUBLIC_PORT` gibt es keinen äußeren Weg (dann zeigen die Lampen 4 und 5
der Konsole **„nicht geprüft"** — deshalb setzt `start.sh` ihn als Vorgabe).

#### Stopping — Ctrl-C once is enough (order 54b)

**Once.** Every listener stops taking requests, and one line says what is waited
for — numbers, never content:

```text
Shutting down — Ctrl-C again stops at once. Waiting at most 10 s for 1 open request(s). A cancelled run stands in runs as cancelled:host_shutdown and leaves no sheet; the upload can be sent again.
```

- **Open requests get at most `TIH_SHUTDOWN_GRACE_SECONDS` (10 s)** to finish.
  What is still open then is cut off; uvicorn says `Cancel 1 running task(s),
  timeout graceful shutdown exceeded`. In practice that is an upload whose vision
  run (module A) is still waiting: the one request in which a model runs. The
  three agent routes answer at once and hold nothing.
- Then the host ends, and **every port is free**. Measured with a run that would
  have taken 600 s: an upload in module A → 10.3 s. Before order 54b it did not
  end at all.

**Twice.** The second Ctrl-C does not wait: every open request is cut off, and
the host ends at once (measured: 0.1 s after the second Ctrl-C).

```text
Stopping now: 1 open request(s) cut off.
```

**What an interrupted run costs — honestly.** A provider run that is cut off
stands in `runs` with `error = cancelled:host_shutdown`: no answer, no usage, no
solution. It **counts as paid** — the request had reached the provider — in the
cost cap, in *Katalog* and at lamp 7 alike. Nothing half is left: no solution, no
row that stays "running". An upload cut off in its vision run leaves no sheet;
uploading again is another vision run, **and that costs a run**.

`TIH_SHUTDOWN_GRACE_SECONDS` is read at start, range 1 to 60. Outside the range
the start stops with `The host did not start: TIH_SHUTDOWN_GRACE_SECONDS: …`.

#### A port is taken

Then the start stops **before the database is opened**, and the last line —
the only one — says which port and how to find the process:

```text
Port 8081 is taken (TIH_PUBLIC_PORT on 127.0.0.1) — another process listens on it, most likely a host that is still running. Find it with: lsof -nP -iTCP:8081 -sTCP:LISTEN — The host did not start and did not open the database.
```

Run the `lsof` command it names. It shows the process and its PID. Most likely
it is a host started earlier, in another terminal or tab: go there and press
Ctrl-C, or end it with `kill <PID>`. Then start again.

#### Any other start that fails

Ends with one readable line, the last one, naming what the host found — for
example:

```text
The host did not start: Die Datenbank steht auf Version 8, erwartet ist 9. Fehlende Schritte: 9. Migrieren mit: python -m tools.datenbank migrieren
```

### 4.2 Der Tunnel — erst ein Schnelltunnel, dann eine feste Adresse

**Warum es zwei Wege gibt.** Die öffentliche Adresse steht **fest** in
ElevenLabs: drei Werkzeuge, je eine URL (Schritt 5), vom Dashboard gespeichert.
Ein Schnelltunnel bekommt bei **jedem Start** eine neue Adresse. Mit ihm heißt
jeder Neustart des Tunnels: beide Werkzeug-URLs im Dashboard nachziehen — und
ein vergessener Neustart sieht im Gespräch aus wie ein Tool-Fehler, obwohl der
Host tadellos läuft. Für den Betrieb ist das der falsche Weg. Für den **ersten**
Versuch ist er der richtige.

**Der Port ist in beiden Fällen `8081`, nicht `8080`.** Das ist die eine Zeile
dieser Datei, die man nicht falsch abschreiben darf: Ein Tunnel auf `8080`
stellt den ganzen Client-Realm ins offene Netz — `POST /api/exercises` mit
seinen bezahlten Vision-Läufen und die Aufgabenliste mit den Dateinamen aller
Blätter. Schritt 4.4 und Schritt 6 prüfen genau das, bevor Geld fließt.

Welche Werkzeuge in ElevenLabs die Adresse tragen und wie die Plattform
eingerichtet wird, steht in `docs/elevenlabs-setup.md`.

#### 4.2.1 Der Schnelltunnel — für den ersten Rauchtest

Ohne Konto, ohne Zugangsdaten, in einer Minute:

```bash
brew install cloudflared
cloudflared tunnel --url http://127.0.0.1:8081
```

`cloudflared` gibt eine `https://…trycloudflare.com`-Adresse aus. Sie gilt bis
zum Beenden des Befehls und ist beim nächsten Start eine andere. Das genügt, um
4.3 und 4.4 einmal zu fahren und in ElevenLabs einen ersten Aufruf zu sehen.
Wer danach weiter testet, wechselt auf 4.2.2.

#### 4.2.2 Die feste Adresse — der Normalfall

Eine Adresse, die über Neustarts von Host, Tunnel und Rechner **gleich bleibt**.
Welcher Anbieter sie liefert, ist eine Entscheidung des Betreibers; der Host
verlangt nur, dass sie diese vier Bedingungen erfüllt:

1. **HTTPS nach außen.** ElevenLabs ruft server-zu-server; ein `http://`-Ziel
   ist keine Option.
2. **Sie zeigt auf den äußeren Port und auf keinen anderen** — `127.0.0.1:8081`
   (`TIH_PUBLIC_PORT`). Nicht `8080`, und auch nicht „beide, falls es mal
   gebraucht wird".
3. **Sie reicht den Header `X-Oracle-Agent-Secret` unverändert durch.** Ein
   Proxy, der unbekannte Header entfernt, macht jeden Werkzeugaufruf zu einer
   `404` — und die `404` sagt absichtlich nicht, woran es lag.
4. **Sie verändert den Anfragekörper nicht** — `POST /save-solution` nimmt JSON.
   Und sie hält sich an `cache-control: no-store`, das der Host auf jede
   Antwort setzt, die von außen kommen kann (Fachantwort wie Ablehnung): Eine
   zwischengespeicherte Lösung wäre eine Lösung, die ein zweiter Aufrufer ohne
   Secret bekommt.

**Die Familien, die so etwas liefern** — jede mit einem Beispiel, keines davon
eine Empfehlung:

| Familie | was es braucht | Beispiel |
|---|---|---|
| **Benannter Tunnel auf eine eigene Domain** | ein Konto beim Tunnelanbieter und eine Domain, deren DNS er verwaltet; die Adresse ist ein Name dieser Domain | ein benannter Cloudflare-Tunnel (`cloudflared` mit Konto statt `--url`) |
| **Tunnelanbieter mit reservierter Adresse** | ein Konto; der Anbieter reserviert dem Konto eine feste Subdomain seiner eigenen Domain | Tunneldienste, die „reserved" oder „static" Domains anbieten |
| **Fester Name aus dem eigenen Netz** | ein Dienst, der dem Rechner einen festen Namen gibt und einen Port öffentlich freigeben kann | Tailscale Funnel (`https://<rechner>.<netz>.ts.net`) |

Wie die Einrichtung beim jeweiligen Anbieter geht, steht in dessen
Dokumentation. **Diese Anleitung prüft nicht die Einrichtung, sondern ihr
Ergebnis** — und dafür gibt es 4.2.3.

**Hier wird nichts gebucht und kein Konto angelegt.** Welcher Weg es wird,
entscheidet Lino; Zugangsdaten des Anbieters gehören wie alle Schlüssel in die
Umgebung oder die Konfiguration des Anbieters, nie in diesen Baum.

#### 4.2.3 Was nach dem Wechsel neu zu prüfen ist

Eine feste Adresse ist eine **neue Tür**. Dass sie auf denselben Port zeigt wie
der Schnelltunnel, ist eine Behauptung, bis man sie geprüft hat. Deshalb, in
dieser Reihenfolge, gegen die **neue** Adresse:

1. `OEFFENTLICH` auf die neue Adresse setzen.
2. **Schritt 4.4 noch einmal — zuerst.** Der negative Nachweis ist der
   wichtigere: Jede Zeile `404`, auch mit gültigem Secret. Steht dort bei
   `/api/exercises` etwas anderes, zeigt die neue Adresse auf den falschen Port.
   **Hier abbrechen**, die Adresse umstellen, von vorn.
3. **Schritt 4.3 noch einmal** — die Agent-Routen antworten mit Secret, `404`
   ohne.
4. **Schritt 5:** die Werkzeug-URLs in ElevenLabs auf die neue Adresse
   ändern — **einmal**, danach nicht mehr.
5. **Schritt 6** vor dem nächsten bezahlten Lauf, wie immer.

**With the console (order 44):** *Werkstatt → Tunnelprobe* runs points 2 and 3 of
this list against the address you type in — in an order in which **the secret
travels last**: first §6 points 4 and 5 without it, then 4.4, then 4.3. The
first red stage ends the list, and nothing after it is sent (§9.5).

**Ein Satz zur Schlüsselhygiene.** Eine feste Adresse ist dauerhaft im Netz
auffindbar. An der Sicherheit ändert sie nichts — von außen antworten genau
die Agent-Routen, alle nur mit Secret —, aber sie macht ein **schwaches** Secret
dauerhaft angreifbar statt nur bis zum nächsten Neustart. Das Secret aus
Schritt 2 hat 43 Zeichen aus `secrets.token_urlsafe(32)`; mit einer festen
Adresse ist ein kürzeres oder von Hand ausgedachtes keine Option mehr.

### 4.3 Nachweis 1 (positiv): die Agent-Routen antworten

**Zuerst braucht dieser Nachweis eine Teilaufgabenkennung — und vor dem ersten
bezahlten Lauf gibt es keine.** `init` legt keine an, ein Upload von außen geht
nicht (der Client-Realm ist dort nicht vorhanden), und ein Upload von innen
liefert im Replay-Zweig `503`. Ohne Kennung endet dieser Schritt in `404`, und
zwar genau in der Prüfung, die **vor** dem Geldausgeben steht (Host-Review 31,
B-5).

Deshalb legt ein Werkzeug die Ausgangslage hin — **ohne Providerlauf, ohne
`runs`-Zeile, ohne einen Cent:**

```bash
python -m tools.datenbank beispielaufgabe
export TEILAUFGABE=sub_beispiel
```

Erwartet: eine Zeile `TEILAUFGABE=sub_beispiel` und der Hinweis, dass es
Beispieldaten sind. Aufgabe und Lösung tragen das in ihrem Text; niemand hält
sie später für ein echtes Blatt. Ein zweiter Aufruf ändert nichts.

`$OEFFENTLICH` ist die öffentliche Adresse aus 4.2 — der Schnelltunnel beim
ersten Mal, danach die feste Adresse —, `$SECRET` der Wert von
`TIH_AGENT_SECRET`, `$TEILAUFGABE` die Kennung von eben — später eine aus einem
echten Upload.

```bash
curl -s -o /dev/null -w '%{http_code}\n' \
  -H "X-Oracle-Agent-Secret: $SECRET" \
  "$OEFFENTLICH/get-solution/$TEILAUFGABE"
```

Erwartet: **`200`**. Der Körper trägt `status` und — sobald eine Lösung abgelegt
ist — `solutionMd`. Mit der Beispielaufgabe steht dort sofort `"status": "ready"`:
Sie **hat** eine Lösung. Die Route liest nur die Ablage; sie startet keinen Lauf
und kostet nichts, auch auf einer Teilaufgabe ohne Lösung — dort antwortet sie
sofort `"status": "pending"` mit `retryAfterSeconds`. Ein 4xx/5xx wäre bei
ElevenLabs ein Tool-Fehler; der Host liefert jeden Zustand deshalb mit `200`.

**Die zwei Routen des Oracle-Subagenten** (§13) — beide kostenlos, und die zweite
schreibt dabei nichts:

```bash
curl -s -o /dev/null -w '%{http_code}\n' \
  -H "X-Oracle-Agent-Secret: $SECRET" \
  "$OEFFENTLICH/symbol-classes"

curl -s -o /dev/null -w '%{http_code}\n' \
  -X POST -H 'content-type: application/json' \
  -H "X-Oracle-Agent-Secret: $SECRET" \
  -d '{}' \
  "$OEFFENTLICH/save-solution"
```

Erwartet: **`200`**, dann **`422`**. Die `422` ist hier der Nachweis: Die Anfrage
ist am Secret vorbei bis zur Route gekommen, und ihr leerer Körper verletzt den
Vertrag — gespeichert wird nichts. Eine echte Speicherung legte auf der
Beispielaufgabe eine neue, geltende Fassung ab; das gehört zu §13.2, nicht hierher.

**Und ohne Secret dieselbe Route:**

```bash
curl -s -i -H "X-Oracle-Agent-Secret: falsch" \
  "$OEFFENTLICH/get-solution/$TEILAUFGABE" | head -1
```

Erwartet: **`404`**. Nicht `401` — wer ohne gültiges Secret klopft, soll nicht
einmal erfahren, dass es die Route gibt.

**With the console (order 44):** *Werkstatt → Nachweis 1 (§4.3)* sends these
four requests — `get-solution`, `symbol-classes` and `save-solution` with the
secret, `get-solution` with a wrong one — to the outer listener, or to the public
address, and shows each raw answer next to the verdict. None of them starts a
provider run or writes (§9.5).

### 4.4 Nachweis 2 (negativ): der Client-Realm ist von außen **nicht vorhanden**

Der wichtigere der beiden. Jede dieser Anfragen muss `404` liefern — **auch mit
gültigem Secret**:

```bash
for PFAD in "/api/exercises" "/api/exercises/ex_1" "/api/exercise-list" "/api/exercises/markdown" "/api/tutor/token" "/api/tutor/tts" "/health/live" "/health/ready" "/openapi.json"; do
  printf '%-34s %s\n' "$PFAD" \
    "$(curl -s -o /dev/null -w '%{http_code}' -H "X-Oracle-Agent-Secret: $SECRET" "$OEFFENTLICH$PFAD")"
done
```

Erwartet, Zeile für Zeile:

```text
/api/exercises                     404
/api/exercises/ex_1                404
/api/exercise-list                 404
/api/exercises/markdown            404
/api/tutor/token                   404
/api/tutor/tts                     404
/health/live                       404
/health/ready                      404
/openapi.json                      404
```

`/api/exercise-list` ist die Aufgabenliste des Clients (seit Auftrag 37). Sie
nennt die Dateinamen **aller** Blätter dieses Hosts und kennt keine
Nutzerzuordnung — von außen darf es sie so wenig geben wie den Upload.

**The routes of order 54 (§10) belong in this list for the same reason.** The
token route hands out a conversation token for this instance's agent — a
conversation costs minutes; the read-aloud costs characters; the Markdown entry
lays down rows. From outside, all three are `404` like a path that exists
nowhere.

**Und die Gegenprobe von innen** — sonst belegt die Liste oben nur, dass der Host
kaputt ist:

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/health/ready
```

Erwartet: **`200`**. Dieselbe Route, derselbe Prozess, ein anderer Port.

**With the console (order 44):** *Werkstatt → Nachweis 2 (§4.4)* sends the same
nine requests with the secret, compares each with a path that exists nowhere, and
adds the counter-probe from the inside. Against the public address it answers the
one question this section is for: if the tunnel points at the inner port, the
verdict is red and says *hier abbrechen* (§9.5).

**Warum `/health` nicht nach außen geht.** `/health/ready` nennt `agentRealm`,
`oracleBranch`, `environment` und die Gründe einer fehlenden Bereitschaft. Wer
von außen `"agentRealm": "generated"` liest, weiß, dass das Secret erzeugt und
nicht konfiguriert ist — also dass es geraten werden kann statt gebrochen werden
zu müssen. Das ist eine Aussage über die Sicherheit dieses Hosts und gehört dem
Betreiber. ElevenLabs braucht sie nicht; es ruft drei Werkzeuge.

Dieselben zwei Nachweise fährt die Suite bei jedem Lauf
(`tests/integration/test_aussenweg.py`), und die geprüfte Menge kommt dort aus
der **gebauten App**: Eine Client-Route, die morgen jemand hinzufügt, fällt von
selbst darunter.

## 5. Was der Host den Werkzeugen in ElevenLabs anbietet

Drei Agent-Routen, alle hinter demselben Header. Wie Werkzeuge, Workflow und
Prompts auf der Agentenplattform eingerichtet werden, steht nicht in dieser
Anleitung; hier steht, was der Host anbietet und was er verlangt. Die Namen
sind die, unter denen die Konsole die Routen führt.

Wie Werkzeuge, Subagent und Workflow in ElevenLabs eingerichtet werden, steht
in `docs/elevenlabs-setup.md`.

| | `get_solution` | `save_solution` | `get_symbol_classes` |
|---|---|---|---|
| Methode | `GET` | `POST` | `GET` |
| URL | `$OEFFENTLICH/get-solution/{subexerciseId}` | `$OEFFENTLICH/save-solution` | `$OEFFENTLICH/symbol-classes` |
| Parameter | `subexerciseId` im Pfad | Körper: `subexerciseId`, `solutionMd`, `subConversationId`, optional `symbolClasses` (§13) | keine |
| Header | `X-Oracle-Agent-Secret: <Workspace-Secret>` | dasselbe | dasselbe |

**Keine Zahl für den Tool-Timeout.** Jede der drei Routen antwortet sofort: Der
Host wartet auf nichts. Bis Modul B und C entfernt wurden (Stand am Git-Tag
`archive/oracle-modules-b-c`), hielt `get-solution` die Anfrage offen, bis ein
Solve fertig war, und die Untergrenze des Tool-Timeouts folgte aus dieser
Wartezeit.

**With the console (order 44):** the view *ElevenLabs-Blatt* is this table,
filled with the values of **this** host. It names the header and shows the
**fingerprint** of the secret, never its value (§9.5).

**Die URL wird mit der festen Adresse aus 4.2.2 einmal eingetragen** und
bleibt. Mit dem Schnelltunnel aus 4.2.1 ist sie nach jedem Tunnelstart eine
andere und muss in **allen drei** Werkzeugen nachgezogen werden.

**Das Secret liegt in ElevenLabs als Workspace-Secret** und wird dem Werkzeug als
eigener Header mitgegeben — nicht als Query-Parameter, nicht im Körper. Ein
vorangestelltes `Bearer ` im Wert wird toleriert.

**Was `get_solution` antwortet** — immer mit `200`, der Zustand steht in
`status`:

| `status` | heißt | was der Aufrufer tun kann |
|---|---|---|
| `ready` | die Ablage hält eine Lösung; sie steht in `solutionMd` | sie verwenden |
| `blocked` | das Blatt ist an dieser Stelle nicht sicher lesbar (`ambiguity`); eine abgelegte Lösung wird dann nicht ausgegeben | die Unklarheit klären lassen |
| `pending` | die Ablage hält noch keine Lösung | nach `retryAfterSeconds` (Zeile `solution_retry_after_seconds`) erneut fragen — das kostet nichts |
| `failed` | der Host konnte die Anfrage intern nicht beantworten; die Logzeile `internal_error` nennt die Art des Fehlers | später erneut fragen — auch das kostet nichts |

Eine unbekannte Kennung ist `404`, eine Kennung über der Längengrenze `422`.
Körper, Antworten und Regeln von `save_solution` und `get_symbol_classes`
stehen in §13.

## 6. Was man prüft, **bevor** man Geld ausgibt

Die Liste in dieser Reihenfolge. Der erste Punkt, der nicht stimmt, beendet die
Liste.

> **With the console (§9) this list is the start page:** seven lamps, in this
> order, and the first red one ends the list. The lines below remain the
> fallback. For points 4 and 5 the lamps are **not enough**: they knock at the
> outer *listener* of the host, not at the public *address*, and only the second
> proves that the tunnel points at the right port. That second proof is the
> `curl` lines here — or, since order 44, the *Tunnelprobe* of the workshop
> (§9.5), which sends exactly them.

1. **Bereit?**
   `curl -s http://127.0.0.1:8080/health/ready` → `"status": "ready"`.
2. **Agent-Realm gesichert?**
   Dieselbe Antwort → `"agentRealm": "configured"`. Nicht `"generated"`.
3. **Welcher Zweig?**
   Dieselbe Antwort → `"oracleBranch"`. `replay` heißt: kostenlos, keine echten
   Läufe. `anthropic` heißt: **der nächste Lauf kostet Geld.**
4. **Verrät eine unautorisierte Anfrage von außen etwas?**
   `curl -s -i "$OEFFENTLICH/get-solution/x" | head -20` → `404`, Körper
   `not_found`, keine Kopfzeile `access-control-allow-origin`, kein Pfad, kein
   Modulname, kein Stacktrace. Und dieselbe Antwort wie auf einen Pfad, den es
   nirgends gibt — probeweise `"$OEFFENTLICH/es-gibt-mich-nicht"`.
5. **Geht `POST /api/exercises` von außen?**
   `curl -s -o /dev/null -w '%{http_code}\n' -X POST "$OEFFENTLICH/api/exercises"`
   → **`404`**. Steht dort `201`, `413`, `422` oder `503`, zeigt der Tunnel auf
   den falschen Port. **Hier abbrechen**, den Tunnel umstellen, von vorn.
6. **Steht der Deckel?**
   `python -m tools.datenbank konfiguration | grep max_provider_runs`
7. **Ist die Ausgangslage sauber?**
   `python -m tools.datenbank transkripte --grenze 5` — vor dem ersten echten
   Lauf leer oder nur Replay-Läufe.

Erst danach `TIH_ORACLE_BRANCH=anthropic` setzen und den Host neu starten.

## 7. Wenn etwas schiefgeht — und nachsehen, was da ist

### `get_solution` fails in a conversation — what the code says, and the check (order 54c)

In ElevenLabs the result of the tool then reads `Error code: <n>. Details: HTTP <n>`.
**The number is the status ElevenLabs really received** — it is not a general
"something failed": on 2026-09-22 a tunnel address that no longer existed showed
up as `530`, the same tool minutes later as a solution.

**What this host answers on that route, and nothing else:**

| Status | Means |
|---|---|
| `200` | the host answered: `ready`, `pending`, `blocked` or `failed` (§5) |
| `404` | the secret is missing or wrong — or the host does not know this subexercise id. On purpose the same answer |
| `422` | the id is longer than 200 characters |
| `503` | the rate limit (`rate_limited`): more than `rate_limit_user_requests` calls for one subexercise per window |

**Since order 54c the route does not answer `500`.** Until then an exception
around the read — a row in the database that the answer cannot carry — became
`500 internal_error`. Now such a request is answered `200` with `status: failed`,
and the terminal says why in one line: `event: internal_error`, the path, and as
`reason` the **type** of the exception (`ValidationError`, `JSONDecodeError`, …),
never its text. Three such rows were driven: a stored solution of more than
80 000 characters, an ambiguity of more than 800, a `symbol_classes` column that
is not JSON. No write path of this host produces them.

So a `500` — or any other code that is not in the table — did **not** come from
this route of a host of this version. Find out who answered, in this order:

1. **Which process holds the outer port?**

   ```bash
   lsof -nP -iTCP:8081 -sTCP:LISTEN
   ps -o pid,stat,lstart,command -p <PID>
   ```

   One process, started when you think you started it. A `T` in `STAT` is a host
   paused with Ctrl-Z: it holds the port and answers **nothing** — a request
   waits until the caller gives up (driven: no answer in 5 s, `200` at once
   after it was continued). Bring it back with `fg` and end it with Ctrl-C, or
   `kill <PID>`.
2. **Konsole → Werkstatt → Tunnelprobe**, with the address that stands **in the
   ElevenLabs tool** (not the one you believe is current). It says whether that
   address reaches this host, and its outer port. The four things it can say
   instead of green, in the console's words:
   - *Die Adresse ist nicht erreichbar. Läuft der Tunnel?* — the tunnel is gone
     (a quick tunnel has a new address after every start; both tool URLs have to
     follow, §5);
   - *Hinter dieser Adresse antwortet kein Host wie dieser* — something answers
     there, and it is not this host: an error page of a proxy, a tunnel without
     a host behind it;
   - *Die Adresse erreicht einen Host, aber die Agent-Routen antworten dort nicht
     mit 200* — another port of the host, or another secret;
   - *Der Tunnel zeigt auf den Client-Realm* — it points at `8080`; stop and move
     it (§4.2).

   Driven on a scratch host: against its outer port the first two stages are
   green and `get_solution` answers `200`; against its inner port the verdict is
   red at the first stage (*Client-Realm*); against a port where nothing listens
   red, *nicht erreichbar*.
3. **Konsole → Werkstatt → Webhook-Probe**, with the subexercise id of the
   conversation (it stands in the tool call, `path_params`). It sends what
   ElevenLabs sends, to the outer listener or through the public address, and
   shows status and body. `200` with `failed` here and a line `internal_error`
   in the terminal: the row of that subexercise is the finding — its `reason`
   names what could not be read. `200` with `pending`: nothing is stored for
   that subexercise yet — the oracle agent has not saved a solution (§13).

Both probes start no run and cost nothing (§9.5).

**What the six `500` of 2026-09-30, 10-02 and 10-04 were is not established.**
Known: they were real `500`s (ElevenLabs reports the status it received), each
came back within about a second, and one of them was for the id `123`, which a
host in order answers with `404`. The answer came from whatever stood behind
the tunnel address at that moment; the steps above are how to see it the next
time.

### Was schon gelöst ist — der Katalog

```bash
python -m tools.datenbank katalog
python -m tools.datenbank katalog --grenze 50
```

Je Aufgabe, die jüngste zuerst: jede Teilaufgabe mit ihrem Zustand (`GELOEST`,
`offen`, `blockiert` bei einer Unklarheit auf dem Blatt), jede Fassung mit
Nummer, Herkunft und Zeitpunkt, und was die Läufe gekostet haben — je Modul,
als Tokens aus `runs`. Die Herkunft ist `agent` (vom Oracle-Agenten abgelegt,
§13) oder `curated` (von Hand, §9.7); `solver` und `reconsult` stehen an
Fassungen von Modul B und C aus der Zeit vor ihrem Entfernen. Einen Preis führt der Host
nicht. Einen Lösungstext gibt der Katalog nicht aus.

**Since task 38 the vision run belongs to its sheet.** Directly under each sheet,
a `sheet` line shows the runs on the sheet itself: its module A run, and any run
of modules B or C from before their removal whose subexercise has been deleted
since. What is collected at the end belongs to no sheet — an A run that ended in
an error, an old single run of B or C on free text, and every row written before
migration step 5.

**Wozu:** Vor einem Testlauf nachsehen, welches Blatt schon bezahlt ist — und es
dann im Client über **„Open a previous sheet"** wählen, statt es neu
hochzuladen. Ein neuer Upload wäre ein neuer Vision-Lauf und neue Kennungen, für
die noch keine Lösung abgelegt ist; der Wiedereinstieg kostet nichts, und
`get_solution` gibt die vorhandene Fassung heraus. Die Reihenfolge ist dieselbe wie
in der Liste des Clients.

**Warum der Browser das nicht sieht.** Die Liste im Client nennt Kennung, Name,
Zeitpunkt und Zahl der Teilaufgaben — und ändert sich **nicht**, wenn gelöst
wird. „Was ist schon gelöst" ist eine Aussage über Lösungen, und die gehört der
Konsole des Betreibers, nicht dem Browser (Invariante S).

### Die Transkripte

Jeder Providerlauf steht in `runs`, mit Kosten, Dauer, Fehlergrund und
Beobachtungen der Ausgabeprüfung:

```bash
python -m tools.datenbank transkripte --grenze 20
python -m tools.datenbank transkripte --modul a --grenze 5
python -m tools.datenbank transkripte --grenze 1 --voll
```

**`--voll` gibt die Lösung im Klartext aus.** Das ist Absicht und kein Leck:
Invariante S schützt den **Browser** vor Lösungsinhalt, nicht die Konsole des
Betreibers. Ohne `--voll` steht dort nur die Zeilenform. Kein Prompttext, kein
Schlüssel, kein base64 eines Bildes erscheint in beiden Fällen.

`runs.notes` trägt Beobachtungen der Ausgabeprüfung. Zeilen von Modul B und C
aus der Zeit vor ihrem Entfernen können zwei weitere Sorten tragen: den Grund,
wenn eine Fassung **verworfen** wurde, weil ein anderer Lauf inzwischen
geschrieben hatte, und was der Riegel einer Palette abwies (§9.7). Ein
verworfener Lauf ist bezahlt und bleibt sichtbar.

### From a log line to its run (task 38)

Every `runs` row carries `request_id` and `exercise_id`, and every line of
`transkripte` shows both (`(none)` where there is no value). When a tool call went
wrong, take the `request_id` of its log line — or the `x-request-id` header, or
`error.request_id` in an error response; all three are the same value — and:

```bash
python -m tools.datenbank transkripte --request-id <request_id>
```

What you see, and what it means:

- **One row per attempt.** A retried run has two rows under one id.
- **`get_solution` causes no run.** It reads the store; its log line
  (`oracle_solution_read`) has no row in `runs`. Rows of module B from before
  its removal name the call that started their solve.
- **`request_id=(none)`** means there was no request — a run of
  `python -m tools.oracle_dev run-modul` — or a row written before migration
  step 5.
- **The id is a correlation aid, not an identity.** A caller can send its own
  `x-request-id`, so an id is not guaranteed to be unique, and the list can hold
  runs of different requests; `created_at` tells them apart. Nothing in the host
  depends on this value.
- **`exercise_id` names the sheet.** For module A it is the sheet the run created
  — an A run that ended in an error created none. On rows of modules B and C
  from before their removal it is the sheet of the subexercise, and it stays even
  if that subexercise is deleted later.

### Die Logzeilen

Eine Zeile je Anfrage (`event: http_request`) mit Pfad, Status und Dauer —
niemals mit Query-String, Körper oder Secret. Dazu die, nach denen man wirklich
sucht:

| `event` | heißt |
|---|---|
| `startup` | Zweig, Providerbudget, Routengrenze — die erste Frage nach einem überraschenden Ergebnis |
| `aussenweg_start` | welche Routen der äußere Weg anbietet |
| `agent_realm_unsecured` | **kein `TIH_AGENT_SECRET`** — nur der Fingerabdruck des Ersatzwerts steht dabei; den Wert gibt `python -m app.server` einmal beim Start aus, in keiner Logzeile |
| `agent_realm_rejected` | ein Aufruf ohne gültiges Secret auf einer Agent-Route |
| `aussenweg_rejected` | ein Aufruf von außen auf etwas, das dort nicht existiert |
| `rate_limited` | die Ratengrenze hat abgewiesen |
| `internal_error` | a request ended in an exception the host did not expect; `reason` is the **type** of the exception, `path` the request. On `GET /get-solution/{subexerciseId}` the answer is then `200` with `failed` (since order 54c, see the top of this section); on every other route `500` |
| `tutor_token` / `tutor_signed_url` | one line per call of `GET /api/tutor/token` — voice or text —: `reason` is `ok` or why not, with the duration. **Never** the token, the signed URL or the agent id |
| `oracle_solution_read` | ein Abruf von `get_solution`: Teilaufgabe, Dauer und der Zustand der Antwort als `reason` — **nie der Text** |
| `oracle_save_solution` | eine Speicherung des Oracle-Subagenten (seit Auftrag W1-02, §13.4): Teilaufgabe, `sub_conversation_id`, Länge, `outcome`, Fassung, Zahl der Klassen — **nie der Text** |

### Die Konfiguration

```bash
python -m tools.datenbank konfiguration
python -m tools.datenbank stand
```

`stand` meldet auch Befunde — unbekannte Zeilen, fehlende Zeilen, Werte außerhalb
ihres Bereichs. Wurde ein Wertebereich im Code enger, ist der Reparaturweg:

```bash
python -m tools.datenbank konfiguration-grenzen-nachziehen
```

**Nach einem Update, das eine neue Zeile mitbringt** — Auftrag 37 bringt
`exercise_list.max_entries` —, meldet `stand` sie als fehlend, und die Route,
die sie liest, antwortet mit `500`, statt einen Ersatzwert zu erfinden. Der
Weg, der **nur** die fehlende Zeile anlegt:

```bash
python -m tools.datenbank konfiguration-anlegen
```

**Nicht `init`.** `init` spielt zusätzlich `prompts/*.md` ein und aktiviert dabei
die Fassung aus der Datei — ein Prompt, der im Testbetrieb in der Tabelle
nachgezogen wurde, stünde danach still wieder auf dem Stand der Datei.
`konfiguration-anlegen` fasst weder Prompts noch Stammdaten noch vorhandene
Zeilen an.

**With the console (order 45):** *Konfiguration → Fehlende Zeilen anlegen* is this
command and nothing around it. `init` is **not** offered there — not as a button,
not as a route, not as a parameter of another route — for the reason above: since
order 45 prompts *are* tuned in the table (§9.6), and `init` would undo that
without a word. (If the host does not start because a row is missing, the console
is not there either; then this command line is the way.)

**Order 43 brings two such rows: `instance.id` and `instance.label`** — the name
of this instance (§9.4). On a database from before order 43 `stand` reports both
as missing, **and the host does not start**: it reads its name once at start and
invents none. The message names the command above; run it once, then start
again. Expected output: `2 Zeile(n) angelegt: instance.id, instance.label`.

### Ein einzelner Modullauf, ohne Gespräch und ohne Browser

```bash
python -m tools.oracle_dev run-modul --modul a \
    --datei tools/oracle_dev/fixtures/einzellauf/modul-a.png
```

**So, wie er hier steht, ist er immer ein Replay-Lauf** — kein Netz, keine
Kosten, die Antwort kommt aus einer mitgelieferten Datei. Er hinterlässt trotzdem
eine `runs`-Zeile, legt das gelesene Blatt mit seinen Teilaufgaben an und zählt
gegen den Kostendeckel. Das mitgelieferte Blatt ist ein leeres Bild; was Modul A
darauf „erkennt", steht in der Replay-Antwort. Modul A ist das einzige Modul des
Einzellaufs; die Läufe von Modul B und C sind mit den Modulen entfernt.

**BERICHTIGT IN AUFTRAG 44.** Hier stand: „Er läuft gegen denselben Zweig wie
der Host. Mit `TIH_ORACLE_BRANCH=anthropic` kostet er Geld; mit `replay` nicht."
Beides stimmt nicht, und gemessen ist es in beide Richtungen: Die Kommandozeile
liest `TIH_ORACLE_BRANCH` **nicht**. Echt — und bezahlt — wird der Lauf allein
durch den Schalter `--echt`, der zusätzlich `TIH_ORACLE_API_KEY` und
`TIH_ORACLE_MODEL` verlangt; ohne ihn ist er auch neben einem Host im Zweig
`anthropic` kostenlos, und **mit** ihm kostet er auch dann Geld, wenn
`TIH_ORACLE_BRANCH=replay` gesetzt ist.

**With the console (order 44):** *Werkstatt → Einzellauf* runs exactly the
command above and shows the same protocol. It never adds `--echt`: the console
does not switch a branch (§9.5).

## 8. Der Prozessmodus für Gate L: **ein Worker**

Ein Prozess, zwei Listener. Ausdrücklich **nicht** `uvicorn --workers 2`.

**Der Grund ist gemessen und nicht vermutet** (Bericht zu Auftrag 31 §5):

* Zwei echte Prozesse serialisieren unter `BEGIN IMMEDIATE` — 0 von 2000
  Transaktionen scheiterten. Mit dem alten `BEGIN` waren es 328 von 2000. Die
  Datenbank ist also **nicht** der Grund für einen Worker.
* Der Grund ist ein **prozesslokaler Zustand**, den ein zweiter Worker
  verdoppeln würde: die **Ratengrenze** (`rate_limit_global_requests`,
  `rate_limit_user_requests`) — sie zählt in einem Fensterzähler im
  Arbeitsspeicher. Zwei Worker heißen zwei Zähler und damit die doppelte
  zugelassene Last. Bis Modul B und C entfernt wurden, kamen zwei weitere dazu:
  der Zähler der offenen Long-Polls und der Speicher laufender Solves, an die ein
  zweiter `get-solution` andockte.
* Der **Kostendeckel** ist davon nicht betroffen: Er zählt seit Auftrag 28a über
  die `runs`-Tabelle und damit über Prozessgrenzen hinweg. Er bliebe auch mit
  zwei Workern richtig.

Ein Worker verkraftet Gate L mühelos: Der Host wartet in dieser Zeit auf ein
Modell, nicht auf eine CPU.

**Zwei Prozesse auf derselben Datei gibt es trotzdem** — sobald `python -m
tools.datenbank` neben dem laufenden Host aufgerufen wird. Auch das ist gemessen:
201 Werkzeugaufrufe neben einem schreibenden Dienst, 0 Fehler. Die Datei verträgt
es; die Prozesszahl des **Servers** ist eine andere Frage.

## 9. The admin console — the same checks, one look (order 43)

**What it is:** a page this host serves itself, on a **third listener** that only
this machine reaches. It shows what the terminal steps of this manual show —
the seven checks of §6, the state, the configuration, the catalog, the runs and
their transcripts — and the way from a log line to its run is a click instead of
a `grep`.

**What it is not:** it switches no branch, offers no `init` and shows no secret.
Steps 0, 1 and 4.2 of this manual are still done as written. **Since order 44 it
runs the proofs** (§9.5), and one of its buttons — the single run of module A —
leaves rows behind; it says so before it does (three did until modules B and C
were removed). **Since order 45 it sets** configuration rows,
prompt versions and the three keys (§9.6) — without a confirmation dialogue, on
purpose: what protects the host there is the checked range, and a refused value
changes nothing.

```text
127.0.0.1:8080   client and agent realm   — the browser, the tools, /health
127.0.0.1:8081   agent realm only         — the tunnel
127.0.0.1:8082   admin realm only         — the console
```

One process, one app, one database, one cost cap, one rate counter — §8 applies
unchanged. **The tunnel keeps pointing at `8081`.** The console has a port of its
own and not a path on `8080` for exactly that reason: if the tunnel ever points
at the wrong port, the damage is the known one from §4.2 — and not, in addition,
the bunch of keys.

### 9.1 Start it — the one terminal moment that remains

`./start.sh` (§4.1) opens the console on 8082 by itself — `TIH_ADMIN_PORT=8082`
is one of its defaults. Step by step instead, in the shell of step 4.1, with the
environment of steps 0 to 2:

```bash
export TIH_HOST=127.0.0.1
export TIH_PORT=8080
export TIH_PUBLIC_HOST=127.0.0.1
export TIH_PUBLIC_PORT=8081
export TIH_ADMIN_PORT=8082

python -m app.server
```

**Stopping:** Ctrl-C once in that terminal — all three listeners end together,
in at most `TIH_SHUTDOWN_GRACE_SECONDS` (10 s); a second Ctrl-C ends it at once
(§4.1, *Stopping*). **If 8082 is taken**, the start names the port and the
command that finds the old process, as its last line (§4.1, *A port is taken*):

```text
Port 8082 is taken (TIH_ADMIN_PORT on 127.0.0.1) — another process listens on it, most likely a host that is still running. Find it with: lsof -nP -iTCP:8082 -sTCP:LISTEN — The host did not start and did not open the database.
```

Among the start lines there is **one plain line** (not JSON) — read it, click it
(without `TIH_AGENT_SECRET` there is a second one, below):

```text
Admin console (key generated for this process only): http://127.0.0.1:8082/admin?key=…
```

That is all. The key in the line was generated for this process, is valid until
the host stops, and appears **nowhere else** — in no log line and in no error
message. After a restart the line carries a new key; open the new link.

**Without `TIH_AGENT_SECRET`** (outside `production` only) the host generates a
substitute for the agent realm, and a second plain line carries it:

```text
Agent secret (generated for this process only, header x-oracle-agent-secret): …
```

It is valid until the host stops and is there so that the agent realm can be
addressed at all while setting up — a probe with `curl`, a tool test. No log
line carries it: the warning `agent_realm_unsecured` just above it names only
its fingerprint (`sha256:…`, the one the console shows). Both plain lines go to
stdout, the stream of the JSON log lines — whoever redirects stdout into a file
has the value in that file. A configured `TIH_AGENT_SECRET` is never printed,
and then the line is missing.

**If you want a key that survives restarts** (so that a bookmark keeps working),
generate one as in step 2 and export it next to the others:

```bash
export TIH_ADMIN_SECRET="…"
```

Then the start line does **not** print the key — a terminal is something people
share their screen with:

```text
Admin console: http://127.0.0.1:8082/admin?key=<the value of TIH_ADMIN_SECRET>
```

Rules the host enforces at start, each with a clear message:

| What | Rule |
|---|---|
| `TIH_ADMIN_HOST` | exactly `127.0.0.1`. Anything else stops the start — also `0.0.0.0`, also `localhost` |
| `TIH_ADMIN_PORT` | neither `TIH_PORT` nor `TIH_PUBLIC_PORT` |
| `TIH_ADMIN_SECRET` | at least 32 characters. In `production`: missing or too short stops the start (only while `TIH_ADMIN_PORT` is set) |
| no `TIH_ADMIN_PORT` | no console, no third listener — the host runs exactly as before order 43 |

Without `TIH_PUBLIC_PORT` the console works too: lamps 4 and 5 then say **"nicht
geprüft"** — not green.

### 9.2 What the page shows

| View | What used to be | Purpose |
|---|---|---|
| **Lampen** (start page) | the seven points of §6 | `provisorisch` |
| **Stand** | `python -m tools.datenbank stand` — the same lines, verbatim | `betrieb` |
| **Konfiguration** | `python -m tools.datenbank konfiguration` — plus default and deviation per row; since order 45 also `konfiguration-setzen` and `konfiguration-anlegen` (§9.6) | `betrieb` |
| **Prompts** | — (the command line only imports the files) — versions per module, which one is active, a new version, the way back (§9.6) | `betrieb` |
| **Schlüssel** | the three `export` lines of step 2 — origin and fingerprint per key, never a value (§9.6); since order 56c also which voice reads which language, read from the agent (§12.4) | `provisorisch` |
| **Katalog** | `python -m tools.datenbank katalog` | `werkstatt` |
| **Symbole** (order 49) | — (the command line imports and exports the whole catalog; it changes no single symbol) — the catalog to search, one symbol to change, the base symbols and the stage rule (§11.3, §11.4) | `betrieb` |
| **Läufe** and the search field | `python -m tools.datenbank transkripte`, `--modul`, `--request-id` | `werkstatt` |
| a **transcript** | `python -m tools.datenbank transkripte --voll` — **contains the solution** | `werkstatt` |
| **Werkstatt** | the `curl` lines of §4.3, §4.4 and §6 points 4 and 5; `run-modul` of §7 — see §9.5 | `werkstatt` |
| **ElevenLabs-Blatt** | the table of §5, with this host's values | `betrieb` |
| **Zeitstaffel** | the ladder of §3 as this process runs it — shown, not checked again | `betrieb` |

The header always shows the name of the instance (§9.4) and, in the size one does
not overlook, **KOSTENLOS** (`replay`) or **KOSTET GELD** (`anthropic`).

**On a fresh database the catalog and the run list are empty** — that is correct
and not a fault: `init` creates no sheet. The sample sheet of step 4.3
(`python -m tools.datenbank beispielaufgabe`) is the first thing the catalog
shows, marked *Beispieldaten*; it has a solution and therefore no run.

**The seven lamps.** Same order as §6; the first red lamp ends the list, and what
comes after it is *not checked*, not green. Lamp 2 is red while the agent realm
says `generated` — set `TIH_AGENT_SECRET` (step 2) and restart. Lamp 3 is never
red: `anthropic` is a decision, not a fault — it is shown as **KOSTET GELD** and
must be read. Lamp 7 is red as soon as one of the last five runs **reached a
provider**; that is information before a *first* paid run and the normal state
after it. A run that never went out — refused because no provider is configured,
or turned away by the cost cap — leaves a `runs` row and does **not** turn it
red: since order 45 "paid" means the same at this lamp, in the catalog and at the
cost cap. Walking through §4.3 in the branch `replay` therefore leaves lamp 7
green, as it should after a walk that cost nothing.

**Lamps 4 and 5 knock at the outer listener, not at the tunnel.** The host does
not know the public address. Green there means: *the gate of this host* turns an
unauthorised request away without saying anything and does not offer
`POST /api/exercises`. Whether the *tunnel* points at that gate is still proven
by §4.4 and by points 4 and 5 of §6, with the public address — once per tunnel
change (§4.2.3).

**From a log line to its run.** Paste the `request_id` of a log line (or the
`x-request-id` header, or `error.request_id` — the same value) into the search
field. From the run: click to its sheet, its subexercise, its transcript with
duration and tokens — and from the transcript back to the sheet and to the
request. What §7 "From a log line to its run" says about the id still holds: a
correlation aid, not an identity.

**The stripe** *„Nur Testbetrieb — verschwindet bei Stufe W."* marks every
surface whose purpose is `provisorisch`: it exists only because there is no
hosting and no accounts yet.

### 9.3 What the console never does — and how to tell that it is closed

- It never shows the agent secret — not in the sheet, not in a shown request, not
  in an error. It *uses* it: the probes of the workshop run inside the host, and
  the host attaches the secret itself.
- It sends the key only to the listener it came from, as a request header. It
  sets **no cookie** — cookies ignore ports and would travel to `8080` and `8081`.
- It loads nothing from the net: three static files, no build step, works offline.
- No answer of the admin realm carries a CORS header — not on success, not on an
  error, not on `OPTIONS`.
- Over `8080` and over `8081` the console **does not exist**, even with the right
  key. The fallback check, from a second shell while the host runs:

```bash
for PORT in 8080 8081; do
  printf '%s  /admin                %s\n' "$PORT" \
    "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/admin")"
  printf '%s  /es-gibt-mich-nicht   %s\n' "$PORT" \
    "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/es-gibt-mich-nicht")"
done
curl -s -o /dev/null -w '8082  /admin without key    %{http_code}\n' http://127.0.0.1:8082/admin
```

Expected: five times **`404`**. A wrong key, a missing key and a path that exists
nowhere are the same answer, character for character.

- The readiness answer names the state, never the key — on the **inner**
  listener, as before, and never outside:

```bash
curl -s http://127.0.0.1:8080/health/ready | python -m json.tool
```

Expected among the fields: `"adminRealm": "generated"` (or `"configured"` with
`TIH_ADMIN_SECRET`, or `"off"` without `TIH_ADMIN_PORT`) and
`"instance": {"id": "local", "label": "Local test instance"}`.

### 9.4 The instance has a name

An instance is **one process and one database**; several courses are several
instances. Two configuration rows name it — they appear in the console header,
in every log line (`instance_id`, `instance_label`), in the readiness answer and,
for the learner, in `GET /api/instance` (exactly two fields: `id`, `label`).

```bash
python -m tools.datenbank konfiguration-setzen --key instance.id --wert kurs-7b
python -m tools.datenbank konfiguration-setzen --key instance.label --wert "Kurs 7b"
```

`instance.id` is a slug — lower-case letters, digits, hyphens, at most 40
characters; `instance.label` is free text up to 80 characters without control
characters. **The name is read once at start**: restart the host after changing
it. A value outside its range stops the start and says why.

```bash
curl -s http://127.0.0.1:8080/api/instance
```

Expected: `{"id": "kurs-7b", "label": "Kurs 7b"}`.

**On a database from before order 43** the two rows are missing and the host
does not start — §7 "Die Konfiguration" has the one command that adds exactly
them.

### 9.5 The workshop — the proofs of this manual, as buttons (order 44)

**The rule:** the workshop runs what this manual runs, and invents nothing. Every
button has its `curl` lines above; it sends the same requests to the same place.
Every probe shows its **raw answers** — request, status, headers, body, duration —
and the verdict stands **next to** them, derived from them and from nothing else.
*Nicht geprüft* is never green.

**Where a probe goes.** Either to the outer listener of this host
(`TIH_PUBLIC_PORT`) — that proves *the gate of this host holds* — or to the
public address you type in — that proves *the tunnel points at the right port*.
The address is `https://…` (plain `http://` only for `127.0.0.1`): the probe
carries the agent secret, and it does not travel in clear over a network. It is
kept for as long as the page is open and stored nowhere.

| Button | Sends | Changes the database |
|---|---|---|
| **Nachweis 2 (§4.4)** | the nine paths with the secret, a path that exists nowhere, `/health/ready` from the inside | no |
| **Nachweis 1 (§4.3)** | the three agent routes with the secret — `save-solution` with an empty body, which its contract refuses —, `get-solution` with a wrong one | no |
| **Webhook-Probe** | `GET /get-solution/{subexerciseId}` with the secret — what ElevenLabs sees, character for character | no |
| **Tunnelprobe (§4.2.3)** | §6 points 4 and 5 **without** the secret, then §4.4, then §4.3 — through the public address | no |
| **Einzellauf** | `python -m tools.oracle_dev run-modul` for module A on the shipped sample sheet — always replay | **yes** — `runs`, `exercises`, `subexercises` |

**No probe costs money.** `GET /get-solution/{subexerciseId}` only reads the
store — on a subexercise without a solution it answers `pending` —, and the
probes send every request on every subexercise: none of them starts a run or
writes. Until modules B and C were removed, a `get_solution` on an unsolved
subexercise was a paid solve and a reconsult on a solved one a paid module C
run; the probes held such a call back as *nicht geprüft*, and two
buttons (**Solve starten**, **Reconsult starten**) sent it after a confirmation.
Both went with the modules. Everything that runs is still a `POST`: a click on
a link starts nothing.

**The single run writes, and costs nothing.** It is the command of §7, always in
the branch `replay`, and leaves a `runs` row and the sheet it read. The console
does not switch the branch — it stands in the environment (`TIH_ORACLE_BRANCH`),
and the restart is the brake.

**The same counters as real traffic.** The single run counts against the same
cost cap as an upload of the client. When the cap turns it away, the workshop
shows the `runs` row below it with the reason — the same words that stand in
`runs.error` (field `reason` of the log).

**The tunnel probe, stage by stage.**

1. **Without the secret** — §6 points 4 and 5. If the address offers the client
   realm, it shows here, and the verdict says: *Der Tunnel zeigt auf den
   Client-Realm. Hier abbrechen, den Tunnel umstellen, von vorn.* The secret has
   not left the host.
2. **With the secret** — §4.4: every client-realm path `404`.
3. **With the secret** — §4.3: the agent routes answer. **Without this stage the
   verdict is never green**: an address that turns everything away is also what a
   tunnel on the admin port looks like, or a parked domain.

**On a fresh database stage 3 is green with the sample sheet.** Its one
subexercise is solved; every request of §4.3 is free on it and sent. Without a
subexercise chosen, stage 3 ends *UNVOLLSTÄNDIG*: the agent routes were not
asked.

Every answer of this host carries the `x-request-id` the probe sent. An answer
without it did not come from a host like this one; the workshop says so
(*hinter dieser Adresse antwortet kein Host*).

**The ElevenLabs sheet** is the table of §5 with this host's values: the three
agent routes with method, path and parameters, and the secret header. It names
no tool timeout — every agent route answers at once. The secret appears as its
source (`TIH_AGENT_SECRET`) and its fingerprint. To compare it with the value
you hold, without showing it to anyone:

```bash
printf %s "$TIH_AGENT_SECRET" | shasum -a 256 | cut -c1-12
```

**The fallback** for every button is the section it names. If the workshop and
the `curl` lines ever disagree, the raw answers on the page say which request got
which answer — that is what they are shown for.

### 9.6 Setting — configuration, prompts, keys (order 45)

**The rule:** what the operator sets, he sets in the console — and **a refused
value changes nothing**. There is no confirmation dialogue on these three views:
the checked range protects against a broken host, and a dialogue in front of it
would be theatre.

Every button ends in the function the command line ends in. There is no second
way to a row:

| In the console | The command line | Changes |
|---|---|---|
| *Konfiguration* → new value → **Setzen** | `python -m tools.datenbank konfiguration-setzen --key … --wert …` | one row of `config` |
| *Konfiguration* → **Fehlende Zeilen anlegen** | `python -m tools.datenbank konfiguration-anlegen` | the missing rows of `config` |
| *Prompts* → **Als neue Fassung speichern und aktivieren** | `python -m tools.datenbank prompts-import` (from the files only) | one new row of `prompts`, one flag |
| *Prompts* → **Aktivieren** | — | the active flag of two rows of `prompts` |
| *Schlüssel* → **Eintragen** / **Aus der Datenbank entfernen** | — (the terminal way is `export`, step 2) | one row of `secrets` |

#### Configuration

Type the new value into the row. **The host answers before you click** — *Würde
angenommen* or *Würde abgewiesen*, with the reason — and *Setzen* writes only
what was accepted. What is checked is what the host checks when it reads the row:
type, range of the row, outer range of the code, pattern, vocabulary. **And the
rules over several rows:** the five numbers of the time ladder (step 3) are one
composite. A number that is inside its own range and breaks the ladder is refused
in the words of the start check — before it is written, not at the next start.
The same holds for `upload.media_types`, which may only narrow the frame of the
code.

Next to every row stands **when a changed value takes effect**:

| The page says | Rows |
|---|---|
| *wirkt sofort* | `exercise_list.max_entries`, `solution_retry_after_seconds` (the hint of a `pending` answer of `get-solution`), `solution_wait_seconds` and `long_poll_zuschlag_seconds` (the sum `voiceReplyWaitSeconds` of the tutor's access) and every other row the page marks so — read at every request |
| *wirkt nach dem Neustart* | every other row: the time ladder, the rate limits, the cost cap, the upload limits, the name of the instance. The running process has bound the old value; *Zeitstaffel* and *ElevenLabs-Blatt* show both until then |

Above the table stands whether the host **would start** with the rows as they are
now — the check of the next start, asked today.

**Four rows the console does not set**, each with its reason on the page:
`oracle.branch` (the console switches no branch; it stands in
`TIH_ORACLE_BRANCH`), `oracle.model` (the model id is a key, see below),
`max_provider_attempts` (the number of attempts is fixed in the code; both
recommendations of step 3 leave it at its default 2) and
`symbols.fallback_locale` (written by the symbol import).

**If a table was broken outside the console** — the command line writes
unchecked — the console still lets you repair it row by row: it refuses a value
that *breaks* a rule that holds, not one that leaves a broken rule broken, and it
says after every step what still does not hold.

#### Prompts

A prompt row is the **complete text**, never a template: `{name}` in it is text.
A new version is a **new row**; no old one is overwritten, so that a transcript
of yesterday still names what ran. *In das Feld laden* puts a version into the
edit field — it holds a long prompt —, *Als neue Fassung speichern und
aktivieren* writes it as the next version of the same prompt and makes it the
active one. **The next run uses it; no restart.** A text that equals an existing
version creates no second row: that version becomes the active one, and the page
says so.

**The way back is one click:** *Aktivieren* next to an earlier version.

Which version runs is decided when a prompt is **read**: exactly one active row
per module, or the run stops. The page shows that check per module, in its own
words. Should it ever fail (two active rows, laid down with an SQLite tool),
*Aktivieren* on the version you want repairs it.

**Module A is the one module that runs** since modules B and C were removed, and
the page lists its prompt. A database that ran B and C keeps their versions; one
of them opens with its text where a run names it, and a new or reactivated
version for b or c is refused with `prompt_module_not_running` — nothing is
written (§14).

**Do not run `python -m tools.datenbank init` on a database you tune prompts
in.** It puts the versions of `prompts/*.md` back as the active ones, without a
word. The console does not offer it.

#### Schlüssel

The values of step 2 — since order 54 four, with the ElevenLabs key of §10 —, per
key: what the **running process** uses (from the
environment, from the database, or — for the agent secret — generated), what the
environment holds, what the database holds, and **which of the two applies after
the next start**. Fingerprints, never values.

Type the value into the field, click *Eintragen*, **restart the host**. The
field is emptied the moment you click; the page keeps nothing. A value outside
its range is refused and nothing is stored: the agent secret needs at least 32
characters, the model id has to be exact (no `latest` alias), and none may
contain a blank or a line break — a value pasted with its line end is the usual
cause.

*Aus der Datenbank entfernen* takes a stored key out again: one that moved into
the environment, or one entered by mistake. There is no "show".

**These three routes are `provisorisch`** and carry the stripe: keys in the
database exist only because there is no hosting that injects secrets.

#### The fallback

```bash
python -m tools.datenbank konfiguration
python -m tools.datenbank konfiguration-setzen --key exercise_list.max_entries --wert 40
python -m tools.datenbank stand
```

For keys the fallback is step 2 (`export`), and it always wins over what the
console stored. For prompts there is no command line that writes a single
version; the files in `prompts/` and `prompts-import` are the way from a file —
with the warning above.

### 9.7 Curated content — sheets no model produced (order 46)

**Why this comes before Gate L:** with one curated sheet in the database the
whole way of the agent can be checked **for $0**. `GET /get-solution/{subexerciseId}`
hands out a solution that is there without calling a model, so no paid vision
run is needed for the first pass. The paid branch comes after.

#### Once, on a database from before order 46

```bash
python -m tools.datenbank migrieren               # Migration 7: curated content ...  Schema 6 -> 7.
python -m tools.datenbank konfiguration-anlegen   # the new row reconsult.revise_curated = off
python -m tools.datenbank stand
```

Until both have run the host does not start: the first refusal names
`migrieren`, the second names the missing row. **Make a copy of the file first**
— step 7 rebuilds the `solutions` table (`docs/datenbank.md`, step 7). The step
runs with foreign keys off and refuses to commit unless `PRAGMA foreign_key_check`
is empty; if it refuses, the database stands where it stood.

#### Laying a sheet down

*Kuratiert* → title, per subexercise a label, the task, the solution, the symbol
classes → **Blatt anlegen**. The exercise, its subexercises and one version per
subexercise come into being **in one transaction or not at all**; a refused
sheet leaves nothing behind. The host assigns the ids and answers with them —
the `subexerciseId` is what the workshop (9.5) and ElevenLabs take.

What the sheet is, it says everywhere:

| Where | What it says |
|---|---|
| *Katalog*, the sheet | the mark **kuratiert**; the cost line reads **handgepflegt, kein Lauf** |
| *Katalog*, the versions | **kuratiert (v1)** — a model's version reads *Modelllösung* or *Modellrevision*, with the `request_id` that caused it |
| `python -m tools.datenbank katalog` | `[curated]` on the sheet line, `v1 curated …` and `keine Laeufe` |
| `exercises.origin` | `curated` (order 54) |
| `exercises.source_file` | the title, **and nothing else** (order 54a) — see below |

A curated version has **no `runs` row**: nobody ran. It is never shown with an
empty cost column — that would make a typed solution look like a model run that
cost nothing.

**The sheet appears in the learner's exercise list by itself.**
`GET /api/exercise-list` names every sheet of this host, without an assignment
to a user. The client realm shows the task and never the solution, and it gains
no field through curated content: neither `curated` nor the latch is visible to
the learner today.

**Nor does the name say it (order 54a).** The list shows `exercises.source_file`,
and a curated sheet always has a solution — so the name is the bare title. Until
order 54a it read `curated: <title>`, and the learner's list showed exactly that
(`curated: Quadratic equations` in the browser run of order 55). A title may use
the whole column the list reads, 200 characters: a name longer than a curated
title could be would say "not curated" by itself. On a database from before order
54a, §10.6 takes the prefix off the existing rows.

#### The symbol palette and the latch

The symbol classes typed with a subexercise are its palette. **Since order 49
they are classes of the new catalog** (§11): a topic, a notation group or a
stage can be named, a superclass such as `geometrie` cannot — it has no symbols
of its own, and the sheet is refused with the names it does not know. Sheets
laid down before order 49 were carried over by the import (§11.1). A save of the
oracle agent (§13) **adds** to a palette. With the **Riegel** set — per
subexercise, off by default — the operator's palette is final: what a save
wanted to add is **refused**, and the log line of the save counts it
(`refused_class_count`, §13.4). The solution itself is written as ever. A save
is no provider run and leaves no `runs` row; *Fassungen* and *Katalog* show what
the latch refused only for runs of modules B and C from before their removal,
which recorded it in `runs.notes`.

> Der Vorrat ist **vollständig**, es sei denn, der **Betreiber** hat ihn für
> diese Aufgabe ausdrücklich beschnitten. Die Beschneidung ist sichtbar — der
> Schüler sieht, **dass** sie besteht, nicht bloß eine kürzere Liste.
>
> — order 46 §6, quoted

The host stores the restriction and reports it in the console. Showing it to the
learner is a later order; the client is untouched.

#### A save on a curated solution

What `GET /get-solution/{subexerciseId}` hands out is the **youngest** version. A model revision
on top of a teacher's solution would replace it for every learner who follows.
So the row `reconsult.revise_curated` is **`off`** by default: a save of the
oracle agent writes **no** new version while the version in effect is curated,
and answers `"status": "kept"` (§13.3). Set the row to `on` in *Konfiguration*
(it takes effect at the next request) and the save is written; *Fassungen* then
shows **kuratiert (v1)** and the agent's version (v2), marked as saved by the
agent, with no run. The row kept its name from module C, which read it until it
was removed.

**Zurückrollen** in *Fassungen* writes a **new** version with the old text and
origin `curated`. Nothing is deleted — not the revision, not a run. There is no
route in this console that removes a sheet, a subexercise or a version.

#### The course package

*Kurspaket* → a name → **Alle kuratierten Blätter exportieren** writes files
into `course-packages/<name>/` next to the database file:

```text
course-packages/kurs-11b/
  course-package.json          the format and the sheets, in order
  01-<title>/sheet.json        title; per subexercise label, files, symbol classes, latch
  01-<title>/01.task.md        the task, exactly as stored
  01-<title>/01.solution.md    the youngest version A PERSON wrote — never a model revision
```

A package carries **no id and no time stamp**; the host assigns both on import.
Copy the folder next to another instance's database and click **Importieren**
there: every sheet of the package is laid down in one transaction, or none.
Export → import into an empty database → export again is identical, character
for character. An existing package name is refused, never overwritten; importing
a package twice lays its sheets down twice.

The package directory holds solutions in clear text. It is created for its owner
alone (`0700`), like the database file.

**The three package routes are `provisorisch`** and carry the stripe: a click
that writes files onto the host's own disk works because operator and host share
a machine. With hosting it becomes an upload and a download. The **format** stays.

#### For $0, from a sheet to the agent

1. *Kuratiert* → lay one sheet down → note the `subexerciseId` from the answer.
2. *Katalog* → the sheet reads **kuratiert** and **handgepflegt, kein Lauf**.
3. *Werkstatt* → **Webhook-Probe** with that id → `ready`, the typed solution,
   and the line that no run was started.
4. *Läufe* → still no run for that subexercise.
5. *ElevenLabs-Blatt* → enter the values; start a conversation on that sheet in
   the client. `get_solution` reaches the typed solution; `TIH_ORACLE_BRANCH`
   stays `replay` throughout.

## 10. The client flow — Markdown, the tutor's token, read-aloud (order 54)

**Why:** the target picture of 2026-09-26. The client opens as a canvas, connects
to this host, takes a sheet — curated (§9.7), a file (module A) or **Markdown** —,
and its *Connect* starts the tutor. For that the client realm has three more
routes, all on `127.0.0.1`. (Until modules B and C were removed there was a
fourth, `prepare`, with which *Connect* started module B's solve; the solution
comes from the oracle agent now, §13.)

| Route | What it does | Costs |
|---|---|---|
| `POST /api/exercises/markdown` | lays down a sheet from Markdown — **no** vision run, **no** provider run, **no** solution | nothing |
| `GET /api/tutor/token` | a short-lived way into a conversation with **this instance's** agent, and the two limits of the voice mode (the silence limit; since order 56b the longest wait for the tutor's reply). Since order 54c two modes: `?mode=voice` (or no parameter) — a conversation token, WebRTC; `?mode=text` — a signed URL, WebSocket | nothing by itself; a conversation costs minutes |
| `POST /api/tutor/tts` | the audio of one text — since order 56c read with the voice this instance's **agent** has for the session's language (§12) | ElevenLabs characters |

**None of them says anything about a solution, and the ElevenLabs key never
leaves the host.** From outside all three are `404` (§4.4 lists them).

### 10.1 Once, on a database from before order 54

```bash
cp "$TIH_DB_PATH" "$TIH_DB_PATH.before-step-8"
python -m tools.datenbank migrieren
python -m tools.datenbank konfiguration-anlegen
python -m tools.datenbank stand
```

Expected, in this order:

```text
  Migration 8: exercises.origin: how a sheet came in — upload, curated or markdown (order 54)
Schema 7 -> 8.
6 Zeile(n) angelegt: elevenlabs.agent_id, markdown.max_bytes, tts.max_characters, tts.model_id, tts.voice_id, tutor.voice_idle_seconds
Schemaversion        : 8 (Code erwartet 8)
```

(As measured in order 54. Two of these six rows, `tts.model_id` and
`tts.voice_id`, are no longer laid down since order 56c, and one came in their
place — §12.1.)

**Until both have run the host does not start** — measured: the first refusal
says `Die Datenbank steht auf Version 7, erwartet ist 8. Fehlende Schritte: 8.
Migrieren mit: python -m tools.datenbank migrieren`, the second `config-Zeile
'markdown.max_bytes' fehlt. Anlegen mit: python -m tools.datenbank
konfiguration-anlegen`. Step 8 adds one column (`exercises.origin`) and rewrites
only the curated sheets, which read `curated` afterwards; every other sheet reads
`upload`.

### 10.2 The two settings of this instance — the key and the agent id

An instance and its agent belong together, one to one. Both halves are set in
the console:

| What | Where | Takes effect | Missing |
|---|---|---|---|
| the ElevenLabs key `TIH_ELEVENLABS_API_KEY` | *Schlüssel* → **Eintragen** — or `export`, step 2 | **at the next start** | both tutor routes answer `503 provider_not_configured` and name `TIH_ELEVENLABS_API_KEY` |
| the agent id, row `elevenlabs.agent_id` | *Konfiguration* → **Setzen** | **at the next request** | the token route names `elevenlabs.agent_id` |

The key follows the four rules of §9.6: writable, never readable (fingerprint and
origin only), the environment beats the database, nowhere in a log or an answer.
The agent id is no secret — it stands in every widget snippet ElevenLabs hands
out — and is shown with its value. On the command line:

```bash
export AGENT_ID="…"      # the id of your agent, from the ElevenLabs dashboard
python -m tools.datenbank konfiguration-setzen --key elevenlabs.agent_id --wert "$AGENT_ID"
```

**What the console shows:** *Schlüssel* opens with **Tutor-Zugang (ElevenLabs)** —
whether the key is set and where it comes from (environment, database, none;
and which applies after the next start), whether the agent id is set, its value
and the row it comes from. The *ElevenLabs-Blatt* of the workshop (§9.5) names
the agent id next to the two tools: the tools belong to exactly this agent.

The other rows of the client flow, each with its checked range, each read at
every request:

| Row | Default | Range | What for |
|---|---|---|---|
| `tutor.voice_idle_seconds` | `10` | 5 to 300 | seconds of silence after which the voice switches itself off; the client reads it from the token route |
| `tts.voice_refresh_seconds` | `300` | 1 to 3600 | seconds the host remembers the read-aloud voices it read from the agent (order 56c, §12.4) |
| `tts.max_characters` | `1500` | 1 to 5000 | most characters per read-aloud, counted **after** the formulas were prepared — the text that is billed |
| `markdown.max_bytes` | `65536` | 256 to 1048576 | the largest Markdown body the Markdown route accepts |

```bash
python -m tools.datenbank konfiguration-setzen --key tutor.voice_idle_seconds --wert 10
python -m tools.datenbank konfiguration-setzen --key tts.max_characters --wert 1500
```

**There is no row for the voice of the read-aloud and none for its model (order
56c).** From order 54 to order 56c there were two, `tts.voice_id` and
`tts.model_id`. The read-aloud now speaks with the voice the **agent** has for
the session's language, read from ElevenLabs — §12.

**The second limit of the voice mode has no row (order 56b).** While a learner
waits for the tutor's reply — the tutor thinks, or calls one of its tools — the
client does not count that time as silence. For how long at most, the token
route tells it as `voiceReplyWaitSeconds`: the sum of `solution_wait_seconds`
and `long_poll_zuschlag_seconds`, in whole seconds, rounded up. The two rows
keep their names from the time when `get-solution` waited for module B's solve
and the sum was that wait plus an allowance; since modules B and C were removed
they mean only this: how long the client waits in the voice mode for the
tutor's reply. They are read at every request: after a change of one of the two
rows the next token answer carries the new sum. To change it, set the two rows;
there is nothing else to set. **The sum lies between 30 and 300 s, both
included:** below, the client would hang up the voice mode while the tutor still
rightly works; above, no single tool call of the platform waits. A sum outside
stops the start, `stand --strict` and the console report it, and a token answer
refuses it like a row outside its range.

### 10.3 The three routes, driven on `127.0.0.1`

**A sheet from Markdown.** Every line `## <label>` begins a subexercise; the text
up to the next such line is its task. A text without any such line is **one**
subexercise, labelled `1`. Text before the first `##` line is refused — a sheet
has no text of its own (Redesign §3).

```bash
printf '## a)\nSolve $x^2 - 5x + 6 = 0$.\n\n## b)\nCompute $\\int_0^1 x\\,dx$.\n' > blatt-3.md
curl -s -X POST "http://127.0.0.1:8080/api/exercises/markdown?filename=blatt-3.md" \
  -H 'content-type: text/markdown; charset=utf-8' --data-binary @blatt-3.md
```

Expected: `201` and the view an upload answers with — `exerciseId`,
`sourceFile: "blatt-3.md"`, two subexercises `a)` and `b)` with their tasks,
`symbolClasses: []` (no model read the task, so the client shows the whole
stock). No run is started and no `runs` row is written. A refused text answers
`422 validation_failed` with `reason` and, where the format is the problem,
`findings` — each a `code` and the **position** of the subexercise
(`text_before_first_subexercise`, `empty_subexercise`, `label_missing`,
`label_out_of_range`, `label_repeated`, `subexercise_too_long`,
`too_many_subexercises`); never the text that came in.

**The tutor's token** — once key and agent id are set:

```bash
curl -s http://127.0.0.1:8080/api/tutor/token
```

Expected: `{"token": "…", "voiceIdleSeconds": 10, "voiceReplyWaitSeconds": 255}` —
and nothing else (`255` with the default rows, 240 s + 15 s). Without key
or agent id: `503 provider_not_configured` with `"missing": ["TIH_ELEVENLABS_API_KEY",
"elevenlabs.agent_id"]` (only what is missing is named, and only by name). A
key ElevenLabs refuses answers `503 provider_not_configured` with `reason`
`credentials_rejected` and the status ElevenLabs sent.

**Two ways into a conversation (order 54c).** A text session runs over a
WebSocket and is opened with a **signed URL**; a voice session runs over WebRTC
and is opened with the **token** above. Measured in order 56: a text session
over the WebRTC token ended after 10 s without a message arriving. The browser
says which of the two it is about to open:

```bash
curl -s "http://127.0.0.1:8080/api/tutor/token?mode=voice"
curl -s "http://127.0.0.1:8080/api/tutor/token?mode=text"
```

Expected:

```text
?mode=voice   {"token": "…", "voiceIdleSeconds": 10, "voiceReplyWaitSeconds": 255}   — the same as without a parameter
?mode=text    {"signedUrl": "wss://…", "voiceIdleSeconds": 10, "voiceReplyWaitSeconds": 255}
```

- **Without the parameter the route answers as it did before order 54c** — the
  token. The client of order 55 asks that way.
- **Any other value of `mode` is `422`** (`validation_failed`, `query.mode`); it
  is not answered as voice. Driven on a scratch host: `?mode=video` and `?mode=`
  both `422`.
- **The refusals are the same in both modes**: without key or agent id `503
  provider_not_configured` and the names of what is missing.
- **The client passes `signedUrl` on as it is.** The member has the name the SDK
  takes it under (`signedUrl`, `@elevenlabs/client`), together with
  `textOnly: true`.
- **The signed URL is valid for 15 minutes and stands in no log line.** Whoever
  holds it can open a conversation billed to this instance; treat a copied one
  like a key. `curl` prints it into your terminal — do not paste it anywhere.
- **The agent id.** Neither answer has a field for it, no log line carries it,
  and the browser does not choose the agent: `?agentId=…` changes nothing. The
  signed URL itself names the agent in its query
  (`…/conversation?agent_id=…&conversation_signature=…`) — ElevenLabs issues it
  that way. The agent id is not a secret; the key is, and it never leaves the
  host.

The first call with `?mode=text` and a real key is **your** first call of
ElevenLabs' signed-URL endpoint: no test and no proof of order 54c made one. If
it answers `503 provider_unavailable` with `reason: upstream_error`, the status
ElevenLabs sent stands next to it (`upstreamStatus`).

**Read-aloud** — once key and agent id are set, and the key may speak (§12.5).
Voice and model are the agent's (§12). **This call costs ElevenLabs characters.**

```bash
curl -s -X POST http://127.0.0.1:8080/api/tutor/tts \
  -H 'content-type: application/json' -d '{"text": "The area is $\\pi r^2$."}'
```

Expected: `{"mediaType": "audio/mpeg", "audio": "…"}` — the MP3, base64-encoded.
The text reaches ElevenLabs and nothing else — no prompt, no `runs` row, no log
line. **Formulas (order 49):** a `$…$` or `$$…$$` is prepared with the way the
catalog speaks its symbols — `$\pi r^2$` is sent as "pi r squared", `$\frac{1}{2}$`
as "1 over 2". What is spoken how, and where the catalog's words are **not**
used, stands in §11.6. Until order 49 this was a named limit: a formula was its
LaTeX without the backslashes. **The session's language (order 56c):** the body
may also carry `"language": "de"` — which voice then reads, and what is refused,
stands in §12.3.

### 10.4 What the catalog says about where a sheet came from

*Katalog* names the origin of every sheet: **hochgeladen**, **kuratiert** or
**Markdown**. Where the costs of module A stand, a Markdown sheet reads **aus
Markdown angelegt, kein Lauf** — no invented zero, no error. Its subexercises
get their solution from the oracle agent like any other (§13). The sample
sheet of `beispielaufgabe` reads *hochgeladen* (it predates the column) and keeps
its mark **Beispieldaten**. **The learner's browser does not see the origin**:
the exercise list and the view carry the fields they carried before — and since
order 54a not in the name either (§10.6). `python -m tools.datenbank katalog`
names the origin at the end of every sheet line: `[upload]`, `[curated]` or
`[markdown]`.

### 10.5 The old token service

The separate token service of the client tree (`math-tutor-poc/tutor-agent-server/`,
with a key file of its own) is removed; the client takes the way into a
conversation from `GET /api/tutor/token` of this host. The key has one place:
this host.

### 10.6 Once, on a database from before order 54a — curated names lose their mark

Until order 54a a curated sheet was stored as `curated: <title>`, and the learner's
exercise list showed that name. Migration step 9 takes the prefix off:

```bash
cp "$TIH_DB_PATH" "$TIH_DB_PATH.before-step-9"
python -m tools.datenbank migrieren
python -m tools.datenbank stand
python -m tools.datenbank katalog
```

Expected (measured on a copy at step 8 with one curated and one uploaded sheet):

```text
  Migration 9: curated sheets: the name is the title, without the prefix 'curated: ' (order 54a)
Schema 8 -> 9.
Schemaversion        : 9 (Code erwartet 9)
ex_a  2026-09-27T10:00:00+00:00  Quadratic equations  0/0 Teilaufgabe(n) geloest  [curated]
ex_b  2026-09-27T09:00:00+00:00  blatt-1.png  0/0 Teilaufgabe(n) geloest  [upload]
```

**Until it has run the host does not start**: the refusal says `Die Datenbank
steht auf Version 8, erwartet ist 9. Fehlende Schritte: 9. Migrieren mit: python
-m tools.datenbank migrieren`. No new `config` row comes with this step.

**What the step rewrites — and what it leaves alone:**

- Only rows with `origin = 'curated'` whose name begins with `curated: ` **byte
  for byte**. `CURATED: …` or `curated:…` without the blank stay as they are.
- **One** prefix: a title typed as `curated: Algebra` was stored as
  `curated: curated: Algebra` and reads `curated: Algebra` afterwards.
- A sheet of another origin keeps its name even if it begins with `curated: `:
  a file uploaded under that name is the caller's name, not the host's mark.
- No other column, no other table. One transaction together with the version
  number: a break-off leaves the file at step 8 with every name as it was.

**The copy first**, as for step 8: the step rewrites names, and the copy is the
way back. The course package (§9.7) is unaffected: it has always carried the
title without the prefix, and export → import → export stays identical.

## 11. The symbol catalog — delivered by the taxonomy, kept by the operator (order 49)

Since order 49 **every symbol content comes from the database at runtime**: the
classes, the symbols, their explanation cards in six forms, how each symbol is
spoken, the order symbols are offered in, and the base symbols. The browser gets
all of it from one route (§11.5); the tutor's read-aloud takes the speech from
it (§11.6); module A is handed the classes (§11.7).

The catalog is **delivered** by the sister tree `../symbol-taxonomie` — five
files, checked by the three schemas in its `schema/` folder — and **kept** by
you: texts, card statements, class assignments and the base symbols are changed
in the console (§11.3, §11.4). Structure is not: a new symbol, a new class, a
formula or the form of a card come into being in the taxonomy and arrive with an
import.

| File of the delivery | What it carries |
|---|---|
| `klassen-v2.json` | the classes: superclasses, topics, notation groups, stages |
| `symbole-v2.json` | the symbols with one explanation sentence each |
| `symbole-v3.json` | the same symbols with the typed card, the speech and the composed card |
| `explanation-order-v2.json` | the rank each symbol has in the writing order |
| `migration-klassen.json` | for every class of the **first** vocabulary the classes it becomes |

The first vocabulary (`klassen.json`, `symbole.json`) stays in that folder and
is **no longer imported**.

### 11.1 Once, on a database from before order 49

```bash
cp "$TIH_DB_PATH" "$TIH_DB_PATH.before-step-10"
python -m tools.datenbank migrieren
python -m tools.datenbank konfiguration-anlegen
python -m tools.datenbank symbol-catalog-import
python -m tools.datenbank stand --strict
```

Expected — driven on 2026-10-02 on a database at step 9 with the first
vocabulary and three subexercises, one of them with the latch of §9.7 set:

```text
  Migration 10: symbol catalog (order 49): classes with a hierarchy, memberships, explanations in six forms, writing order, class migration; the class vocabulary of a subexercise
Schema 9 -> 10.

2 Zeile(n) angelegt: symbols.base_symbols, symbols.stage_rule
31 Zeile(n) unveraendert.

  classes      : 69 (notation 3, stage 5, superclass 10, topic 51)
  symbols      : 388, 1821 class assignments
  explanations : 388 (greek_letter 42, modifier 52, named_symbol 51, operator 112, relation 54, structure 77)
  writing order: 388 ranks
  languages    : de, en — fallback_locale en carried into config
  subexercises : 3 class list(s) carried into the new vocabulary through 34 migration lines, 3 of them changed

Konfiguration        : in Ordnung
Symbol catalog       : in order
Klassenblock Modul A : 56 Klassen (stage + topic), angefragt en, geliefert en
```

**Until all three have run the host does not start**, and each refusal names the
next command — `stand --strict` says the same before you try:

```text
The host did not start: Die Datenbank steht auf Version 9, erwartet ist 10. Fehlende Schritte: 10. Migrieren mit: python -m tools.datenbank migrieren
The host did not start: This database holds no symbol catalog yet. Bring it in with: python -m tools.datenbank symbol-catalog-import
```

A start without the two new rows names `python -m tools.datenbank
konfiguration-anlegen` in the same way. The order between that command and the
import does not matter — the host asks for the catalog first, `stand --strict`
for the rows first, and either way the last line names what is still missing.

**Step 10 empties the two old tables.** The first vocabulary is taken out with
the migration — it would be offered to module A under names the new catalog
reads differently — and the import fills the new ones. Between `migrieren` and
the import the database has no catalog; that is why the host refuses to start
there.

**What the import does to the sheets you already have.** Every
`subexercises.symbol_classes` is rewritten through `migration-klassen.json`, the
ones with the latch set included; the latch stays as it is. One class of the
first vocabulary becomes one to five of the new one. Measured on the driven
database:

```text
before  ["algebra-und-gleichungen", "grundrechenarten", "stufe-mittelstufe"]
after   ["terme-und-umformungen", "gleichungen-und-ungleichungen", "zahlen-und-rechenoperationen", "stufe-mittelstufe"]

before  ["geometrie", "stufe-unterstufe"]
after   ["figuren-koerper-und-lagebeziehungen", "umfang-flaeche-und-volumen", "kongruenz-aehnlichkeit-und-abbildungen", "koordinatengeometrie", "trigonometrie-und-dreiecksberechnung", "stufe-unterstufe"]
```

The solutions in `solutions` are **not touched**, and neither are the
transcripts: a `runs` row from before keeps the class names its model was
shown — it is history. Each row is marked with the vocabulary it is written in
(`subexercises.symbol_class_vocabulary`), so a second import rewrites nothing:
`0 class list(s) carried …, 0 of them changed`.

**A class without a migration line is a finding, not a guess.** Nothing is
written then, the catalog included, and the refusal names the subexercise and
the class:

```text
Abbruch: The class lists of the subexercises cannot be carried into the new vocabulary. Nothing was written, the catalog included. Nothing is guessed either: give the class a line in migration-klassen.json of the delivery, or correct the row, and import again: subexercise sub_old_1: class '…' of the old vocabulary has no line in migration-klassen.json
```

Every class the old host could store has a line; this refusal means a row was
written past the host. It is the one place of this section where a row of
`subexercises` has to be corrected by hand.

**On a fresh database** `python -m tools.datenbank init` does all of it (§1).

### 11.2 What the import checks — before anything is written

```bash
python -m tools.datenbank symbol-catalog-import                    # from ../symbol-taxonomie
python -m tools.datenbank symbol-catalog-import --source <dir>     # from another directory
```

The delivery is read whole and judged whole; then one transaction writes the
complete state — a symbol the delivery dropped is gone, running twice changes
nothing.

- **The schemas are the contract.** `symbole-v2.schema.json`,
  `symbole-v3.schema.json` and `klassen-v2.schema.json` (from `<source>/schema`,
  or `--schemas <dir>`) are applied by the host's own checker. A schema keyword
  the checker does not know **refuses the import** — it is never skipped.
- **The form of every card**, beyond what a schema can say: the members of its
  form and no others, a letter card with zero to six canonical notations and the
  statement `no_canonical_use` exactly when there are none, plain text without
  Markdown, formulas written with commands the catalog itself uses, a speech
  example that is its pattern filled in.
- **The whole**: every symbol has exactly one stage, names only classes that
  exist, no topic class is empty, the writing order ranks every symbol once.

A refused delivery leaves the database as it was and lists the findings.

### 11.3 The view *Symbole* — one symbol, checked like a delivery

*Symbole* shows the catalog of this instance: a search over id, formula, label
(every language), stage and class, and per symbol its page. Driven in a browser
on 2026-10-02: `alpha` finds 2 of 388, a class id such as
`wahrscheinlichkeitsrechnung` 21, two words narrow each other.

On the page of a symbol you change

- the **labels**, per language;
- the **stage** (exactly one) and the **classes** (topics and notation groups);
- the **card**, per language: the statement, the example, the members of its
  form — for a letter card the canonical notations and `no_canonical_use` — and
  the notes;
- the **speech**: how the symbol is read aloud, with its example.

You do **not** type the card the learner reads: the host composes it from the
content, and the page shows the stored result. The formula, the insert template
and the form are shown and cannot be changed here.

**Check, then set — as in §9.6.** While you type, the host is asked whether the
change would hold; *Setzen* opens only for a change that does. The question is
answered by **the same function that judges a delivery**, so the console cannot
store what an import would refuse. Two refusals, driven:

```text
Würde abgewiesen:
alpha.explanation_content.en.greek_letter.canonical_notations: must be a list of 0..6 entries

Würde abgewiesen:
alpha.explanation_content.en.greek_letter: unexpected member no_canonical_use (allowed only when canonical_notations is empty)
```

A change takes effect **at once** — the browser's route and the read-aloud read
the catalog at every request. A change that moves nothing writes nothing.

**What was changed stays visible.** The symbol carries *in der Konsole geändert*
with the time, the list marks the row, the head of the view names the symbols,
and so does `python -m tools.datenbank stand`:

```text
Symbol catalog       : in order
  changed in the console since the last import: 1 symbol(s): alpha
```

In the log each change is one line, `symbol_changed`, with the `symbol_id` —
never a text; the request line next to it carries the `request_id` (§7).

### 11.4 Base symbols and the stage rule — two rows

| Row | Default | Range | What it is |
|---|---|---|---|
| `symbols.base_symbols` | the eight of the decision of 2026-10-02: `plus,minus,gleich,kleiner,groesser,klammer-rund,doppelpunkt-geteilt,unbekannte-x` | symbol ids of the catalog, separated by commas, each once, at most 24; empty is allowed | the symbols every task offers, whatever its classes and stage |
| `symbols.stage_rule` | `cumulative` | `cumulative` or `exact` | whether a task also highlights the symbols of the lower stages, or only its own |

Both are set in *Symbole* (or *Konfiguration*), checked before they are
written, and read per request. Driven:

```text
Würde abgewiesen: base_symbols: symbols.base_symbols names symbols the catalog does not have: ['no-such-symbol'].
Würde abgewiesen: base_symbols: symbols.base_symbols names symbols twice: ['plus'].
config-Zeile 'symbols.stage_rule' traegt 'exakt'; zulaessig sind cumulative, exact.
```

The terminal way writes **unchecked** and says at once what it wrote — as for
every row (§7, *Die Konfiguration*):

```bash
python -m tools.datenbank konfiguration-setzen --key symbols.base_symbols --wert "plus,minus,gleich"
```

```text
symbols.base_symbols = plus,no-such-symbol
  ! symbols.base_symbols names symbols the catalog does not have: ['no-such-symbol'].
```

A row left like that stops the next start, and `stand --strict` says so. The
order of the five stages is not a row: it is the order of the stage classes in
the delivery.

### 11.5 Export — and an import over what you changed

```bash
python -m tools.datenbank symbol-catalog-export --target <dir>
```

writes the five files in the format of the taxonomy and changes no row.
Expected, with one symbol changed in the console:

```text
  written to   : <dir>
  klassen-v2.json              sha256 7e77d25f8fc31ab9  as imported
  symbole-v2.json              sha256 db617cf8931c373e  DIFFERS from the import
  symbole-v3.json              sha256 1406526b1bd9de22  DIFFERS from the import
  explanation-order-v2.json    sha256 5cb0774d99c9eaa5  as imported
  migration-klassen.json       sha256 85ffa2d835ac36c6  as imported
  changed in the console since the last import: 1 symbol(s): alpha
```

On a database nobody changed, the five files are **byte-identical** to the
delivery. A directory that already holds catalog files is not written over
unless you add `--overwrite`. The base symbols and the stage rule are rows of
`config` and are not part of the export — the taxonomy has no file for them.

**An import never overwrites a console change silently.** While symbols are
marked as changed, the import is refused and names them:

```text
Abbruch: 1 symbol(s) were changed in the console since the last import: would be OVERWRITTEN (the delivery says something else): alpha. Nothing was written. Either export first (python -m tools.datenbank symbol-catalog-export) and carry the changes into the delivery, or import with --overwrite-console-changes
```

Two ways on from there:

1. **Keep the change:** export, carry the files into `../symbol-taxonomie`, and
   import that delivery with the switch. A delivery that says what the console
   said overwrites nothing — the refusal reads *none would be overwritten;
   already in the delivery as the console left them: alpha* — and the import
   reports it and takes the marks off:

   ```text
     confirmed    : 1 symbol(s) changed in the console stand in the delivery exactly so: alpha
   ```

   The exported directory itself can be imported too; it carries no schemas, so
   name those of the tree: `--source <dir> --schemas ../symbol-taxonomie/schema`.
   Without them the import says `No schemas at <dir>/schema. … name theirs with
   --schemas <dir>`.
2. **Drop the change:** `python -m tools.datenbank symbol-catalog-import
   --overwrite-console-changes` writes the delivery over it and says so:
   `OVERWRITTEN  : 1 symbol(s) changed in the console: alpha`.

### 11.6 The route for the browser, and the read-aloud

```bash
curl -s http://127.0.0.1:8080/api/symbol-catalog | head -c 300
```

`GET /api/symbol-catalog` answers the whole catalog — classes, symbols with
their cards and speech in every language, writing order, base symbols, stage
rule, stage order, fallback language — and a `revision` that changes with every
change of what it carries. Driven: `200`, 1 545 507 bytes in 0.09 s; the same
route on the outer listener of §4.1 and on the admin listener answers `404` — it
is a route of the client realm and not there from outside.

```text
revision 448fd37c829e…   before a change in the console
revision c450e26802de…   after it
revision 448fd37c829e…   after the delivery was imported over it
```

**What cannot be read is a refusal, never a shorter catalog.** The route then
answers `503 service_not_ready` with one of three reasons, and nothing else:

| `reason` | What it means | What to do |
|---|---|---|
| `symbol_catalog_missing` | no import has run on this database | `python -m tools.datenbank symbol-catalog-import` |
| `symbol_palette_row_refused` | `symbols.base_symbols` or `symbols.stage_rule` is outside its range — set past the console | `python -m tools.datenbank stand` names the row and the finding (§11.4) |
| `symbol_catalog_unreadable` | a stored card is not of the shape the answer has — a row written past the host | `python -m tools.datenbank symbol-catalog-export --target <dir>` names the finding; an import with the switch restores the delivery |

The host asks the first two at its start, so in operation they are the answer
to a row changed while it runs. The read-aloud gives the same refusal (with
`"module": "tutor"`) rather than a voice that spells LaTeX without a word.

**The read-aloud** (`POST /api/tutor/tts`, §10.3) prepares every `$…$` with the
speech of the catalog, read at each call:

| In the text | Sent to the voice |
|---|---|
| `$\pi r^2$` | pi r squared |
| `$\frac{3}{4}$` | 3 over 4 |
| `$a \leq b$` | a is less than or equal to b |
| `$\int_0^1 x\,\mathrm{d}x$` | integral from 0 to 1 of x d x |
| `$\sin x$` | sine of x |
| `$5!$` | 5 factorial |

It reads a formula **sign by sign in the catalog's words** — it is not a reader
of mathematics. On the delivery of 2026-10-02 the speech of 286 of the 388
symbols is used; a symbol's speech is left out when the catalog's own examples
speak against the rule it would give (three symbols written `\overline{…}` are
spoken three ways, so `\overline` is spoken as it stands). What is not covered
is spoken as before order 49, token by token: a command without its backslash.
Known and measured: `f(x)` is sent as "f (x)", not "f of x"; brackets stay
brackets; `\sqrt[3]{8}` is "sqrt [3] 8". A changed speech in *Symbole* is in the
next read-aloud.

### 11.7 What module A is shown

The class block next to the prompt of module A is built from the catalog (until
modules B and C were removed, it stood next to theirs too): the **51 topic classes and the 5 stages**, in the
language `symbols.fallback_locale` names. The three notation groups are not
offered to a model — they sort a palette by kind of sign, not by subject — but
a curated sheet may name them (§9.7). Superclasses are never named: they hold no
symbols. The prompt texts themselves are unchanged.

The block grew with the vocabulary — measured through the function that builds
it: **2 062 → 4 312 characters** for module A (roughly 520 → 1 080 tokens at
four characters a token). That is on every run of module A. A class a model invents is dropped and noted on its run,
as before (`runs.notes`).

## 12. The read-aloud voice — the agent's, one per language (order 56c)

**Why:** Lino's decision of 2026-10-05. The agent is set up **on the ElevenLabs
side only**, and the host pulls everything from there: the read-aloud speaks in
the language of the session with exactly the voice and the model the agent has
for that language. **No voice is typed in the console.** A new language comes
into being when a language preset with a voice is added to the agent in
ElevenLabs; nothing changes in this host for it — no code, no row.

Until order 56c voice and model were two `config` rows, `tts.voice_id` and
`tts.model_id`. One value for all languages does not fit one voice per language.
The rows are gone; migration step 11 takes them out of an existing table.

### 12.1 Once, on a database from before order 56c

```bash
cp "$TIH_DB_PATH" "$TIH_DB_PATH.before-step-11"
python -m tools.datenbank migrieren
python -m tools.datenbank konfiguration-anlegen
python -m tools.datenbank stand
```

Expected, in this order (first measured on 2026-10-11 on a copy of the database
of Lino's instance at step 10; with today's code measured again on 2026-11-28 on
a throwaway database at step 10 — the later steps 12 and 13 run along, §13 and
§14):

```text
  Migration 11: read-aloud voice from the agent (order 56c): the config rows tts.voice_id and tts.model_id go
  Migration 12: agent saves (order W1-02): solutions.origin accepts 'agent' and solutions.sub_conversation_id holds the id of the saving sub-conversation (table rebuilt)
  Migration 13: modules B and C removed: the config rows max_concurrent_long_polls and max_concurrent_long_polls_per_user go
Schema 10 -> 13.
1 Zeile(n) angelegt: tts.voice_refresh_seconds
29 Zeile(n) unveraendert.
Schemaversion        : 13 (Code erwartet 13)
Konfiguration        : in Ordnung
```

**Until both have run the host does not start**, and `./start.sh` says at each
point what is missing and names the next command as its last line — measured:

| The database | `python -m tools.datenbank stand --strict` says | Next |
|---|---|---|
| at step 10 | `Schemaversion        : 10 (Code erwartet 13)`, and under *Konfiguration* `config-Zeile 'tts.model_id' ist dem Code unbekannt.`, the same for `'tts.voice_id'`, `'max_concurrent_long_polls'` and `'max_concurrent_long_polls_per_user'`, and `config-Zeile 'tts.voice_refresh_seconds' fehlt.` | `python -m tools.datenbank migrieren` |
| migrated, row not laid down | `Konfiguration        : 1 Befund(e)` — `config-Zeile 'tts.voice_refresh_seconds' fehlt.` | `python -m tools.datenbank konfiguration-anlegen` |
| both done | `Konfiguration        : in Ordnung` | — |

**What the step does — and what it leaves alone:**

- It deletes **exactly two rows** of `config`, compared by their key with `=`:
  `tts.voice_id` and `tts.model_id`. `tts.max_characters` stays, and so does
  every other row. Compared on that copy as a whole (`.dump` before and after):
  the two rows gone, the one row of `konfiguration-anlegen` come, **no other
  line of the file different**.
- One statement, one transaction together with the version number: a break-off
  leaves the file at step 10 with both rows.
- **The copy first.** If somebody set the two rows, their values are deleted and
  not carried over — there is nowhere to carry one voice for all languages to.
  The copy is the way back, as for steps 8 to 10. (On Lino's instance both rows
  were empty.)
- The row that comes in their place is laid down by `konfiguration-anlegen`,
  like every row: `tts.voice_refresh_seconds`, `300`.

### 12.2 Where the voice comes from

The host asks ElevenLabs for the configuration of **this instance's agent** —
with the key it has (`TIH_ELEVENLABS_API_KEY`), for the row
`elevenlabs.agent_id`, one request that only reads — and takes four places of
the answer, nothing else:

| In the agent's configuration | What it is |
|---|---|
| `conversation_config.agent.language` | the **base language** |
| `conversation_config.tts.voice_id`, `.model_id` | the **base voice** and its model |
| `conversation_config.language_presets.<language>.overrides.tts.voice_id` | the voice of a **further language** |
| `…overrides.tts.model_id` | its model, where one stands there |

The languages are the agent's: the base language plus every language under
`language_presets`. **There is no list of languages in this host.**

| A further language carries | Voice | Model | The console says |
|---|---|---|---|
| a voice and a model | the preset's | the preset's | *Sprachvorgabe* |
| a voice only | the preset's | the model of the base voice | *Sprachvorgabe* |
| no voice | the **base voice** | the preset's, else the base model | *Grundstimme*, and the hint „… keine eigene Stimme beim Agenten“ |

A language without a voice of its own is **not an error**: the read-aloud
answers, with the base voice. A preset filed under the base language's own key
is not applied — the base language is the base voice.

**What is checked.** A voice id is letters, digits, `_` and `-`, a model id the
same and `.`, each at most 100 characters — the frame the two rows had. A
configuration without a base language, a base voice or a base model, or with an
id outside that frame, is refused as a whole: the host does not make up a voice.

**What stays with the host.** The agent's configuration holds its prompt. None
of it reaches the browser: the read-aloud answers with the audio and nothing
else — no voice id, no model id, no list of languages, also not in a refusal.
The agent id stands in no log line; a read leaves one line, `tutor agent voices`
with a reason and a duration.

### 12.3 The route — the session's language

The browser names the language it set when it connected to the tutor:

```bash
curl -s -X POST http://127.0.0.1:8080/api/tutor/tts \
  -H 'content-type: application/json' -d '{"text": "Hallo.", "language": "de"}'
```

**This call costs ElevenLabs characters.** Expected: `{"mediaType": "audio/mpeg",
"audio": "…"}`, read with the voice the agent has for `de`. Without `language`
— the client of before order 56c sends none — the base language is spoken.
**The text is not translated**, and a formula in it is prepared the same way in
every language: with the catalog's English words (§11.6).

What the route refuses, each driven on a scratch host on 2026-10-11:

| Asked | Answer | ElevenLabs is asked |
|---|---|---|
| a language the agent does not have (`"language": "fr"`) | `422 validation_failed`, `"details": {"module": "tutor", "reason": "language_not_available"}` — the reason and nothing else, not which languages there are | the agent, if nothing is remembered; never the speech |
| what is no language code (`"language": "not a code"`) | `422 validation_failed`, `body.language`, `string_pattern_mismatch` | no |
| a voice named by the browser (`"voiceId": "…"`) | `422 validation_failed`, `body.voiceId`, `extra_forbidden` | no |
| a text that is empty once prepared, or too long | `422`, `text_empty` or `text_too_long` — **before** the agent is read | no |

The language is compared as the agent writes it: `de` is not `DE` and not
`de-DE`.

**When the agent cannot be read**, the read-aloud answers with that failure —
it serves no older voice in its place:

| `reason` | Status | Meaning | Usually |
|---|---|---|---|
| `credentials_rejected` | `503 provider_not_configured`, `upstreamStatus` 401 or 403 | ElevenLabs refuses the key | the key, or one of its permissions (§12.5) |
| `upstream_error` | `503 provider_unavailable`, with `upstreamStatus` | ElevenLabs answered with an error | `404`: the agent id is not an agent of this key's account |
| `upstream_unreachable`, `upstream_timeout` | `503 provider_unavailable` | no answer | the network |
| `upstream_malformed` | `503 provider_unavailable`, `upstreamStatus` 200 | the answer is no configuration with a voice | the console names what is missing (§12.4) |

### 12.4 How long the host remembers — and what the console shows

The host does not ask ElevenLabs at every read-aloud. It remembers what it read
for `tts.voice_refresh_seconds` (default `300`, range 1 to 3600) and reads again
at the next read-aloud after that — so **a voice changed on the ElevenLabs side
is spoken without a restart**, within that time. It reads at once when
`elevenlabs.agent_id` changes. A read that fails is not remembered.

```bash
python -m tools.datenbank konfiguration-setzen --key tts.voice_refresh_seconds --wert 300
```

The row is read at every request: a lowered value applies to what is remembered
already. A value outside 1 to 3600 stops the start, like every row.

**The console** — *Schlüssel*, in the box **Tutor-Zugang (ElevenLabs)** — shows
**Vorlesestimme je Sprache**, reading only: per language the voice, the model,
where the voice comes from (*Grundstimme* or *Sprachvorgabe*), and when the
host last read the agent. Opening the view reads the agent if nothing is
remembered — one request that only reads; it starts nothing and changes no row.
Measured on 2026-10-11 with the agent of Lino's instance:

```text
Sprache              Stimme                  Modell             Quelle
en (Grundsprache)    I1ejplf72DWHJzwAiw4n    eleven_v4_turbo    Grundstimme
de                   n3uUs3fII4UVkhS41QlI    eleven_v4_turbo    Sprachvorgabe
Zuletzt beim Agenten gelesen: 2026-10-11T17:37:32.245811+00:00.
```

(`de` carries a voice and no model at the agent, so it reads with the model of
the base voice.) Where the agent could not be read, the box says why — the
reason of §12.3 and, for a configuration without a voice, what it lacks
(`base_voice_missing`, `base_model_missing`, `base_language_missing`,
`id_out_of_frame`, `language_presets_unreadable`, `document_is_no_object`).
Where key or agent id is missing, it names them. There is no field for a voice:
`tts.voice_id` and `tts.model_id` cannot be set any more, in the console or on
the command line.

### 12.5 The key needs the permission to speak — found on 2026-10-11

An ElevenLabs key can be restricted to single permissions. **Reading the agent
and speaking are two of them.** The key of Lino's instance could read the agent
(§12.4 shows the table) and get a token, and ElevenLabs refused it the speech:

```text
POST /api/tutor/tts   →   503 provider_not_configured
"details": {"module": "tutor", "reason": "credentials_rejected", "upstreamStatus": 401}
```

with, in the host's log, `tutor speech` and `"reason":"credentials_rejected","status":401`
**after** a `tutor agent voices` line that reads `ok`. ElevenLabs' own answer
— which the host does not pass on — named it: the key is *missing the permission
`text_to_speech`*. A refused request is not billed.

So: a voice table in the console says that the key may **read the agent**. It
does not say that the key may speak. If the read-aloud answers
`credentials_rejected` while the table is there, give the key the permission to
speak in ElevenLabs — in the settings of that API key; ElevenLabs' answer calls
it `text_to_speech` — or enter a key that has it (§10.2); a key entered in the
console applies at the next start.

## 13. Der Rückweg des Oracle-Subagenten — `save-solution` und `symbol-classes` (Auftrag W1-02)

**Warum:** Seit Welle 1 läuft der Oracle als Subagent auf der Agentenplattform
(ElevenLabs). Er liest die Teilaufgabe aus einer gebundenen Variablen, löst sie
und gibt die Lösung **über diesen Host** zurück. Der Host entscheidet, welche
Lösung gilt, und merkt sich die ID des Untergesprächs; danach liefert
`GET /get-solution/{subexerciseId}` die abgelegte Lösung mit `ready` aus, ohne
einen Lauf zu starten. Dazu kommen zwei Routen im Agent-Realm — hinter demselben
Secret und derselben Ratengrenze wie `get-solution`, ohne CORS, auf dem
äußeren Listener und von der Konsole aus nicht vorhanden:

| Methode | Route | Zweck |
|---|---|---|
| `GET` | `/symbol-classes` | die Klassenliste, aus der der Oracle die Symbolklassen seiner Lösung wählt |
| `POST` | `/save-solution` | die Lösung ablegen, samt der Symbolklassen, die sie braucht |

Code: `app/oracle/save_solution.py` (Vertrag und Schreibweg),
`Inhalte.save_agent_version()` in `app/storage/inhalte.py` (die Regel aus §13.3).

Wie der Oracle-Subagent in ElevenLabs eingerichtet wird, mit den Werkzeugen
`get_symbol_classes` und `save_solution`, steht in `docs/elevenlabs-setup.md`.

### 13.1 Einmal, auf einer Datenbank von vor Auftrag W1-02

```bash
cp "$TIH_DB_PATH" "$TIH_DB_PATH.before-step-12"
python -m tools.datenbank migrieren
python -m tools.datenbank stand --strict
```

Erwartet, in dieser Reihenfolge (zuerst gemessen am 2026-11-27 auf einer
Wegwerf-Datenbank mit Schema 11, Beispielaufgabe darin; mit dem heutigen Code
erneut am 2026-11-28 auf einer Wegwerf-Datenbank mit Schema 11 — Schritt 13 läuft
mit, §14):

```text
  Migration 12: agent saves (order W1-02): solutions.origin accepts 'agent' and solutions.sub_conversation_id holds the id of the saving sub-conversation (table rebuilt)
  Migration 13: modules B and C removed: the config rows max_concurrent_long_polls and max_concurrent_long_polls_per_user go
Schema 11 -> 13.
Schemaversion        : 13 (Code erwartet 13)
Konfiguration        : in Ordnung
```

**Bis dahin startet der Host nicht:** `stand --strict` meldet
`Schemaversion        : 11 (Code erwartet 13)` und unter *Konfiguration* die zwei
Long-Poll-Zeilen als dem Code unbekannt, und `./start.sh` nennt
`python -m tools.datenbank migrieren` als nächsten Befehl. Eine neue
`config`-Zeile gibt es nicht; `konfiguration-anlegen` ist für diesen Schritt
nicht nötig.

**Was der Schritt tut — und was er stehen lässt:**

- Er baut `solutions` neu, wie Schritt 7: Die Herkunft `agent` kommt zu
  `solver`, `reconsult` und `curated` hinzu, und die neue Spalte
  `sub_conversation_id` hält die ID des Untergesprächs. Ein `CHECK` bindet beide
  aneinander: eine Fassung mit Herkunft `agent` trägt immer eine ID, jede andere
  nie.
- **Keine Zeile ändert sich.** Verglichen auf der Wegwerf-Datenbank, Kopie gegen
  migrierte Datei, jede Zeile jeder der 15 Tabellen: gleich, bis auf die neue
  Spalte, die bei jeder vorhandenen Fassung leer (`NULL`) ist.
- `runs.solution_id` zeigt auf diese Tabelle. Der Schritt ist deshalb als Neubau
  erklärt (`rebuilds_referenced_table`): Fremdschlüssel aus, Neubau in **einer**
  Transaktion, `PRAGMA foreign_key_check` leer vor dem Commit, Fremdschlüssel
  wieder an — dieselbe Falle und derselbe Schutz wie bei Schritt 7
  (`docs/datenbank.md`). Ein Abbruch lässt die Datei auf Schema 11 stehen.
- **Die Kopie zuerst**, wie bei jedem Schritt, der eine Tabelle neu baut.

### 13.2 Die zwei Routen, auf `127.0.0.1` gefahren

Gegen den äußeren Listener (Vorgabe `8081`), mit dem Secret aus der Umgebung und
der Beispielaufgabe aus §4.3. **Kostenlos:** keine der beiden Routen startet
einen Providerlauf.

```bash
curl -s -H "X-Oracle-Agent-Secret: $SECRET" \
  "http://127.0.0.1:8081/symbol-classes"
```

Erwartet: `200` mit **einem** Feld, `symbolClassesMd` — je Klasse eine Zeile
`<id>: <label>`, in derselben Sprache und Reihenfolge wie im Klassenblock, den
Modul A bekommt (Themen und Stufen, englische Bezeichnungen). Gemessen: 56 Zeilen, die
erste `zahlen-und-rechenoperationen: Numbers and arithmetic operations`. Ein
flaches Feld, damit die Plattform es einer Variablen zuweisen kann.

```bash
curl -s -X POST -H 'content-type: application/json' \
  -H "X-Oracle-Agent-Secret: $SECRET" \
  -d '{"subexerciseId":"'"$TEILAUFGABE"'","solutionMd":"**Final answer**\n\n$x = 2$","subConversationId":"invk_probe_1","symbolClasses":["groessen-und-einheiten"]}' \
  "http://127.0.0.1:8081/save-solution"
```

Erwartet: `{"subexerciseId": "sub_beispiel", "status": "saved"}` — und danach
liefert `GET /get-solution/{subexerciseId}` mit Secret `ready` und **genau diesen
Text**. Derselbe Aufruf ein zweites Mal antwortet wieder `saved` und schreibt
nichts. **Auf der Beispielaufgabe gilt danach die gespeicherte Fassung**, nicht
mehr die des Werkzeugs; wer das nicht will, fährt diesen Schritt auf einer
Wegwerf-Datenbank.

Der Vertrag, Feld für Feld (der Körper ist flach, camelCase; ein unbekanntes
Feld wird mit `422` abgewiesen):

| Feld | Regel |
|---|---|
| `subexerciseId` | Pflicht; 1 bis 200 Zeichen, wie der Pfadparameter von `get-solution` |
| `solutionMd` | Pflicht; weder leer noch nur Leerzeichen. Über 80 000 Zeichen wird sie gekürzt — mit sichtbarem Vermerk am Ende |
| `subConversationId` | Pflicht; nur `A–Z a–z 0–9 _ -`, 1 bis 200 Zeichen (die Plattform vergibt `invk_…`) |
| `symbolClasses` | wahlfrei; eine Liste mit höchstens 64 Kennungen zu je höchstens 200 Zeichen. Fehlt sie oder ist sie leer, bleibt die Palette unverändert |

Antworten: `200` mit `status` `saved` oder `kept`, **nie mit Lösungstext**;
`404` bei unbekannter Teilaufgabe und — nicht davon zu unterscheiden — ohne oder
mit falschem Secret; `422` bei einem Körper außerhalb des Vertrags, mit Ort und
Art des Mangels, nie mit dem Wert; `413` bei einem Körper über der Grenze, wie an
jeder Route.

### 13.3 Welche Lösung gilt

- **Jede angenommene Speicherung wird eine neue Fassung**, Herkunft `agent`,
  mit der ID des Untergesprächs. Die jüngste gilt.
- **Wiederholung:** Gibt es schon eine Fassung mit derselben
  `subConversationId` und demselben Text — irgendeine, nicht nur die jüngste —,
  wird nichts geschrieben, und die Antwort ist trotzdem `saved`. Die Plattform
  wiederholt eine Anfrage, auf die sie eine `503` bekam; eine verspätete
  Wiederholung schiebt keinen älteren Text vor eine Korrektur.
- **Anderer Text, dieselbe `subConversationId`:** eine neue Fassung (Korrektur,
  Rückfrage).
- **Kuratiert:** Gilt eine Fassung mit Herkunft `curated`, entscheidet die
  Zeile `reconsult.revise_curated` (ihr Name stammt von Modul C, das sie las,
  bis es entfernt wurde). Bei `off` (Vorgabe) wird
  nichts geschrieben, die Palette bleibt, die Antwort ist `kept`. Bei `on`
  entsteht die neue Fassung, und die kuratierte bleibt in der Kette sichtbar.
  Die Zeile wird bei jeder Speicherung gelesen, an der sie zählt:

  ```bash
  python -m tools.datenbank konfiguration-setzen --key reconsult.revise_curated --wert on
  ```

  Ein Wert außerhalb von `off|on` beendet die Speicherung laut (`500`), und
  nichts wird geschrieben.
- **Gleichzeitig:** Mehrere Speicherungen derselben Teilaufgabe zur selben Zeit
  enden nie in einem 5xx; die Fassungen sind lückenlos und ohne Doppel
  nummeriert (eine Transaktion je Speicherung, `BEGIN IMMEDIATE`).
- **Die Symbolklassen** werden geprüft: Unbekanntes wird
  verworfen, eine Kennung zählt einmal, höchstens acht ergänzen die Palette —
  über `extend_symbol_classes`, und ein gesetzter Riegel weist sie ab. Ergänzt
  wird nur bei einer neuen Fassung, nicht bei einer Wiederholung und nicht bei
  `kept`.

### 13.4 Die Logzeile

Je Speicherung **eine** Zeile, `event: oracle_save_solution` — die einzige
Spur, die der Oracle hinterlässt: Fehler seiner Werkzeuge erreichen sonst
niemanden, auch nicht das Elterngespräch. Gemessen bei der Probe aus §13.2
(Instanzfelder ausgelassen):

```text
{"level":"INFO","logger":"tih.oracle","message":"save-solution","event":"oracle_save_solution","request_id":"req_…","subexercise_id":"sub_beispiel","sub_conversation_id":"invk_runthrough_1","char_count":51,"truncated":false,"accepted_class_count":1,"dropped_class_count":1,"refused_class_count":0,"outcome":"saved","version":2}
```

| Feld | heißt |
|---|---|
| `outcome` | `saved`, `repeat`, `curated_kept` — oder `not_found` (unbekannte Teilaufgabe) und `failed` (ein Fehler im Schreibweg; `reason` nennt dann den **Typ** der Ausnahme) |
| `char_count`, `truncated` | Länge des angekommenen Texts in Zeichen; ob er gekürzt wurde |
| `version` | die Fassung, um die es geht: die geschriebene, die schon vorhandene, die kuratierte, die bleibt |
| `accepted_class_count`, `dropped_class_count`, `refused_class_count` | Klassen: angenommen, verworfen (unbekannt oder über acht), vom Riegel abgewiesen |

**Der Lösungstext steht in keiner Zeile** — auch nicht bei `422` (dort gibt es
nur die Zeile `http_request` mit Pfad und Status) und nicht bei einem Fehler im
Schreibweg.

### 13.5 In der Konsole

Eine Fassung mit Herkunft `agent` erscheint im Katalog und in der Kette der
kuratierten Ansicht als **„Oracle-Agent (vN)"** mit dem Vermerk
*saved by the oracle sub-agent, no run in this host*: Der Lauf fand auf der
Agentenplattform statt, eine `runs`-Zeile gibt es dazu nicht. Neue Funktionen hat
die Konsole damit nicht.

## 14. Modul B und C sind entfernt — Schema 13

**Warum:** Der Oracle läuft als Subagent auf der Agentenplattform und legt seine
Lösung über `POST /save-solution` ab (§13). Modul B (lösen) und Modul C
(Rückfrage) sind deshalb aus dem Host entfernt, mit ihnen die Route
`/reconsult` des Agent-Realms, der Anstoß des Lösens aus dem Client, der Long-Poll von
`get-solution` und die Zeitglieder der Regel Z. Der Stand davor steht am Git-Tag
`archive/oracle-modules-b-c`. Was bleibt: `GET /get-solution/{subexerciseId}`
liest die Ablage und antwortet sofort (§5), Modul A liest Blätter wie bisher.

### 14.1 Einmal, auf einer Datenbank von vor dem Entfernen

```bash
cp "$TIH_DB_PATH" "$TIH_DB_PATH.before-step-13"
python -m tools.datenbank migrieren
python -m tools.datenbank stand --strict
```

Erwartet, in dieser Reihenfolge (gemessen am 2026-11-28 auf einer
Wegwerf-Datenbank mit Schema 12, Beispielaufgabe darin, die zwei Long-Poll-Zeilen
von Hand auf 3 und 1 gesetzt):

```text
  Migration 13: modules B and C removed: the config rows max_concurrent_long_polls and max_concurrent_long_polls_per_user go
Schema 12 -> 13.
Schemaversion        : 13 (Code erwartet 13)
  prompts               3
  config               30
  Prompt a: oracle-aufgabe-v1@1 19102b6d8d1f
Konfiguration        : in Ordnung
```

**Bis dahin startet der Host nicht:** `stand --strict` meldet
`Schemaversion        : 12 (Code erwartet 13)` und unter *Konfiguration* die zwei
Zeilen als dem Code unbekannt, und `./start.sh` nennt
`python -m tools.datenbank migrieren` als nächsten Befehl. Eine neue
`config`-Zeile gibt es nicht; `konfiguration-anlegen` ist für diesen Schritt
nicht nötig.

**Was der Schritt tut — und was er stehen lässt:**

- Er löscht genau zwei Zeilen von `config`: `max_concurrent_long_polls` und
  `max_concurrent_long_polls_per_user` — die Grenzen gleichzeitiger Long-Polls,
  die es nicht mehr gibt. Ein von Hand geänderter Wert geht mit; der Schritt
  fragt ihn nicht ab.
- **Keine Tabelle wird neu gebaut, kein `CHECK` ändert sich.** Alles andere
  bleibt lesbar, wie es war: Lösungen der Herkünfte `solver` und `reconsult`,
  die Läufe von Modul B und C in `runs`, die Prompt-Fassungen der Module b und c.
  Katalog, Laufliste und Laufansicht der Konsole zeigen sie ohne Fehler.
- Die Zeilen `solution_wait_seconds` und `long_poll_zuschlag_seconds` bleiben
  mit Namen und Wert. Sie gehören zu keiner Zeitstaffel mehr; ihre Summe ist die
  Wartezeit des Sprachmodus auf die Antwort des Tutors (`voiceReplyWaitSeconds`,
  §10.2), bei den Vorgaben 255 s wie vorher. Die Summe muss zwischen 30 s und
  300 s liegen; wer die zwei Zeilen von Hand verstellt hatte, sieht eine Summe
  außerhalb in `stand --strict`.
- Eine frisch angelegte Datei hat danach dieselben Zeilen wie eine migrierte.

### 14.2 Was danach nicht mehr geht — und was an seine Stelle tritt

| Vorher | Danach |
|---|---|
| `/reconsult` (Modul C) | antwortet wie ein unbekannter Pfad (`404`); Rückfragen beantwortet der Oracle-Subagent |
| `/api/subexercises/{subexerciseId}/prepare` (Anstoß des Lösens) | antwortet wie ein unbekannter Pfad (`404`); der Client stößt nichts an |
| `get-solution` löst eine leere Ablage und wartet bis zu 240 s | antwortet sofort `pending` mit `retryAfterSeconds` (Zeile `solution_retry_after_seconds`) |
| Prompt-Fassungen von b und c in der Konsole bearbeiten | angezeigt, wo ein Lauf sie nennt; eine neue oder wieder aktivierte Fassung weist die Konsole ab (`prompt_module_not_running`) |
| Einzellauf `run-modul --modul b` oder `c` | nur noch `--modul a` mit einem Blatt (§7) |

**Was ein Werkzeug von früher hier bekommt:** eines auf `/reconsult` eine
`404`; `get_solution` eine sofortige Antwort — ein Tool-Timeout, der auf den
Long-Poll ausgelegt war, wird nicht mehr ausgeschöpft, und nach `pending` nennt
`retryAfterSeconds`, wann eine neue Frage lohnt. Wie die Plattform einzurichten
ist, gehört nicht in diese Anleitung.
