# Die Datenbank des Hosts (Auftrag 27)

**Stand:** 2026-09-04
**Grundlage:** `REDESIGN-2026-09-03-TIHS-BACKEND.md` §3, §3a, §8;
`FEATURE-MATH-SYMBOLS.md` §5; Auftrag 27

---

## 1. Was hier liegt und was nicht

SQLite, eine Datei, **ausserhalb des Quellbaums**. Die Tabellen des Datenmodells
aus Auftrag 27, und seit Auftrag 49 die des Symbolkatalogs:

| Tabelle | Inhalt |
|---|---|
| `users` | Nutzer. Vorerst leer, aber von Anfang an vorhanden. |
| `exercises` | Ein Eintrag je hochgeladener Datei. **Kein `exercise_md`.** |
| `subexercises` | Die adressierbare Einheit des Systems, mit `symbol_classes` und `sol_counter`. |
| `solutions` | Eine Zeile je erzeugter oder geaenderter Loesung, `origin ∈ {solver, reconsult, curated, agent}`; seit Schritt 12 mit `sub_conversation_id` fuer Speicherungen des Oracle-Subagenten. |
| `runs` | Je Providerlauf eine Zeile: Transkript **und Zaehler des Kostendeckels** (`user_id`, `created_at`). |
| `prompts` | Die vollstaendigen Prompttexte, versioniert, `active` je Modul. |
| `config` | Zahlen und Schalter mit `value_type`, `min`, `max`. |
| `symbol_classes`, `symbols`, `symbol_class_members`, `symbol_explanations`, `symbol_writing_order`, `symbol_class_migration`, `symbol_catalog_meta` | Der Symbolkatalog (seit Auftrag 49, Schritt 10) — siehe §4. |

**Stand seit Auftrag 30:** Die Datenbank ist der **einzige** Speicher des Hosts.
Der Systemprompt kommt in jedem Pfad aus `prompts`; Zeit-, Raten- und
Dateigrenzen aus `config`; `POST /api/exercises` schreibt `exercises` und
`subexercises`. `GET /get-solution/{subexerciseId}` **liest** `solutions` nur und
schreibt nichts.

**Wer `solutions` schreibt:** der Rueckweg des Oracle-Subagenten
(`POST /save-solution`, Herkunft `agent`, Schritt 12), die kuratierten Inhalte
der Konsole (Herkunft `curated`, Schritt 7) und die Beispieldaten
(`python -m tools.datenbank beispielaufgabe`, Herkunft `solver`). Bis Modul B und
C entfernt wurden (Stand am Git-Tag `archive/oracle-modules-b-c`), schrieben sie
`solver` beim Loesen und `reconsult` nach einer Rueckfrage; solche Zeilen bleiben
lesbar, neu geschrieben wird `reconsult` nicht mehr.

Die Kette ist versioniert statt ueberschrieben, und die Zusicherung dazu
haengt an **einer** Stelle: Der Schreiber liest `sol_counter`, schreibt die
Zeile und schreibt den Zaehler zurueck — in einer Transaktion, ohne `await`
dazwischen, abgesichert durch `UNIQUE (subexercise_id, version)`. Zwei
gleichzeitige Schreiber vergeben deshalb zwei Nummern und nicht zweimal
dieselbe (`tests/oracle/test_zwei_schreiber.py`).

Das alte In-Memory-Modell ist mit Auftrag 30 **fort**: keine Tutor-Sitzung, keine
Oracle-Sitzung, kein Payload-Repository, kein Manifest (Redesign §9.1).

**Schemastand: 13.** Die Schritte, in `app/storage/migrationen.py`:

| Schritt | Zweck |
|---|---|
| 1 | Das Datenmodell aus Redesign §3, plus Symbol-Stammdaten und `config` |
| 2 | Sprachfaehige Symboltexte: `label`/`description`/`explanation` als Sprachobjekte (Auftrag 34) |
| 3 | `runs.notes` — Beobachtungen ueber einen Lauf, getrennt von `error` (Auftrag 28) |
| 4 | `runs.user_id` — der Kostendeckel zaehlt ueber Prozessgrenzen (Auftrag 28a) |
| 5 | `runs.request_id` and `runs.exercise_id` — from the log line to the run, and costs per sheet including module A (task 38; how an existing database takes the step: §2, what the columns mean: §5) |
| 6 | `secrets` — die in der Konsole eingegebenen Schluessel (Auftrag 45; §2) |
| 7 | Kuratierte Inhalte: `solutions` neu gebaut fuer die Herkunft `curated`, `exercises.curated`, `subexercises.symbol_classes_locked` (Auftrag 46; §2) |
| 8 | `exercises.origin` — wie ein Blatt hereinkam: `upload`, `curated`, `markdown` (Auftrag 54) |
| 9 | Kuratierte Blaetter verlieren das Praefix `curated: ` im Namen (Auftrag 54a) |
| 10 | Der Symbolkatalog und das Klassenvokabular einer Teilaufgabe (Auftrag 49; §4) |
| 11 | Die Zeilen `tts.voice_id` und `tts.model_id` entfallen (Auftrag 56c) |
| 12 | Speicherungen des Oracle-Subagenten: `solutions` neu gebaut fuer die Herkunft `agent`, dazu `solutions.sub_conversation_id` (Auftrag W1-02; §2) |
| 13 | Modul B und C entfernt: die Zeilen `max_concurrent_long_polls` und `max_concurrent_long_polls_per_user` entfallen (§2) |

Ein spaeterer Schritt ist **immer** ein neuer Eintrag und niemals eine Aenderung
an einem alten: Zwei Datenbanken mit derselben `user_version` haetten sonst
verschiedene Spalten, und der Versionsstand waere eine Behauptung statt einer
Aussage.

## 2. Anlegen und pflegen

```bash
export TIH_DB_PATH=~/.tutor-intelligence-host/tih.sqlite3

python -m tools.datenbank init          # anlegen, migrieren, alles fuellen
python -m tools.datenbank stand         # Version, Zeilenzahlen, Befunde
python -m tools.datenbank konfiguration # alle Zeilen mit Wertebereich
python -m tools.datenbank konfiguration-anlegen   # nach einem Update: fehlende Zeilen, sonst nichts
python -m tools.datenbank konfiguration-setzen --key oracle.branch --wert anthropic
python -m tools.datenbank katalog       # was ist geloest: Fassungen, Herkunft, Kosten
python -m tools.datenbank transkripte --grenze 5
python -m tools.datenbank transkripte --grenze 1 --voll   # ENTHAELT DIE LOESUNG
```

**Der Host migriert nicht.** Migrieren ist eine Handlung eines Betreibers, kein
Nebeneffekt eines Starts: Ein Dienst, der beim Hochfahren migriert, tut das auch
dann, wenn zwei Instanzen gleichzeitig starten oder wenn jemand versehentlich
eine alte Fassung deployt.

Was der Host beim Start tut:

| Lage | Antwort |
|---|---|
| kein `TIH_DB_PATH` | laeuft, schreibt keine Transkripte, sagt es in der Startzeile |
| Pfad gesetzt, Datei fehlt | WARNING, laeuft weiter ohne Transkripte |
| Datei da, andere Schemaversion | **Startabbruch** |
| Pfad im Quellbaum | **Startabbruch** |

### Taking a new step on an existing database (step 5, task 38)

After an update that brings a schema step, the host refuses to start on the old
file and names the command. For step 5:

```bash
python -m tools.datenbank stand       # Schemaversion        : 4 (Code erwartet 5)
python -m tools.datenbank migrieren   #   Migration 5: runs.request_id and runs.exercise_id: ...
                                      # Schema 4 -> 5.
python -m tools.datenbank stand       # Schemaversion        : 5 (Code erwartet 5)
```

- **Nothing is rewritten.** Step 5 adds two columns and two indexes to `runs` and
  touches no other table. Every existing row keeps every value; its two new
  columns are `NULL` — also where `exercise_id` could be derived, because the
  step does not rewrite transcript data.
- **One transaction together with the version number.** A step that breaks off
  leaves neither half a column set nor a number that claims otherwise.
- **`transkripte` and `katalog` wait for the step.** On a file at step 4 they stop
  with the missing step and this command, instead of a traceback.
- Proven in `tests/storage/test_run_anchors.py` (`TestStep5IsAdditive`).

### Step 6 (order 45): `secrets` — and the file has to be private

```bash
chmod 600 "$TIH_DB_PATH"              # once, for a file created before order 45
python -m tools.datenbank migrieren   #   Migration 6: secrets: the keys entered in the console ...
                                      # Schema 5 -> 6.
```

- **One new table, no row rewritten.** `secrets (name, value, updated_at)` holds
  the keys entered in the admin console: `TIH_ORACLE_API_KEY`, `TIH_ORACLE_MODEL`,
  `TIH_AGENT_SECRET`. It starts empty and stays empty for whoever keeps the keys
  in the environment — **the environment beats this table**, per key
  (`app/storage/keystore.resolve()`), and in `production` the agent secret has to
  be exported regardless.
- **The value stands in clear** — the host has to send it. No command of
  `tools.datenbank` prints this table, and no route returns a value; what is
  shown is a fingerprint (`sha256`, twelve hex digits) and the origin.
- **A database others can read or write stops the start**
  (`app/storage/datenbank.check_file_permissions`, every environment): the file
  holds solutions in clear text, and with the agent secret in it it is a bunch of
  keys. A file this code creates is private from its first byte (`0600`); an
  older one needs the `chmod` above once. Group access is accepted.
- **Not a row of `config`**, because a `config` row is shown
  (`konfiguration` prints every value) and a key never is.

### Step 7 (order 46): curated content — `solutions` is rebuilt

```bash
cp "$TIH_DB_PATH" "$TIH_DB_PATH.before-step-7"    # a copy first: this step rebuilds a table
python -m tools.datenbank migrieren                # Migration 7: curated content ...  Schema 6 -> 7.
python -m tools.datenbank konfiguration-anlegen    # reconsult.revise_curated = off
```

- **Why a rebuild.** `solutions.origin` carried `CHECK (origin IN ('solver', 'reconsult'))`,
  and a solution typed by a teacher is neither. SQLite cannot alter a `CHECK`, so
  the table is built anew with a third value, **`curated`**: new table, copy,
  drop, rename, index, `foreign_key_check`.
- **The trap.** With `PRAGMA foreign_keys = ON`, `DROP TABLE solutions` deletes
  its rows first, and `runs.solution_id` — `ON DELETE SET NULL` — is nulled for
  every run. The rows survive, the counts are equal, `foreign_key_check` is
  empty, the command reports success — and every anchor is gone. So a step that
  rebuilds a table other tables point at declares it
  (`Migration.rebuilds_referenced_table`), and `migriere()` then switches foreign
  keys **off before the transaction** (inside one the pragma is a silent no-op,
  so the value is read back), demands an empty `PRAGMA foreign_key_check`
  **before the commit**, and switches them on again whatever happened. A step
  that drops a referenced table **without** declaring it does not run.
- **Proven row by row**, not counted: `tests/storage/test_solutions_rebuild.py`
  compares every row of every table before and after, and drives the same step
  with foreign keys on to show the comparison turn red with the number of anchors
  lost.
- **Two additive columns.** `exercises.curated` — the column, not the rule: no
  role logic reads it; it is there so a later rule can be written without a
  rebuild, like `user_id` in step 1. `subexercises.symbol_classes_locked` — the
  latch of the symbol palette, per subexercise, off. Every old row reads `0`.
- **From this step on `runs.solution_id` was written** (`link_solution()`): a
  solve and a reconsult attached their successful run to the version it
  produced. Rows from before keep `NULL` — no backfill. Since modules B and C
  were removed nothing writes it; a version saved by the oracle sub-agent has no
  run in this host.

### Schritt 12 (Auftrag W1-02): Speicherungen des Oracle-Subagenten — `solutions` wird noch einmal neu gebaut

```bash
cp "$TIH_DB_PATH" "$TIH_DB_PATH.before-step-12"    # zuerst die Kopie: der Schritt baut eine Tabelle neu
python -m tools.datenbank migrieren                # Migration 12: agent saves ...  Schema 11 -> 12.
```

- **Warum ein Neubau.** Seit Welle 1 legt der Oracle als Subagent seine Loesung
  ueber `POST /save-solution` ab. Eine solche Fassung hat weder Modul B noch
  Modul C geschrieben, und getippt hat sie auch niemand — `solutions.origin`
  bekommt deshalb einen vierten Wert, **`agent`**. Einen `CHECK` kann SQLite nicht
  aendern; also wie in Schritt 7: neue Tabelle, Kopie mit benannten Spalten in
  `rowid`-Reihenfolge, Drop, Umbenennen, Index, `foreign_key_check` — als Neubau
  erklaert (`rebuilds_referenced_table`), weil `runs.solution_id` auf die Tabelle
  zeigt.
- **Die neue Spalte.** `solutions.sub_conversation_id` haelt die ID des
  Untergespraechs, das gespeichert hat. Ein zweiter `CHECK` bindet sie an die
  Herkunft: Eine Fassung `agent` traegt sie immer, jede andere nie. Sie macht die
  Speicherung **idempotent** — dieselbe ID mit demselben Text ergibt keine
  zweite Fassung (`Inhalte.save_agent_version()`).
- **Keine Zeile aendert sich.** Jede vorhandene Fassung liest danach `NULL` in
  der neuen Spalte; alle anderen Werte und alle Anker in `runs` bleiben.
  Bewiesen Zeile fuer Zeile in `tests/storage/test_agent_origin_migration.py`,
  dort auch die Gegenprobe mit eingeschalteten Fremdschluesseln, die jeden Anker
  verliert; und in `tests/storage/test_solutions_rebuild.py`, das die ganze
  Kette ab Schritt 6 faehrt.
- **Eine frisch angelegte Datei hat dasselbe Schema wie eine migrierte** — beide
  laufen durch dieselben Schritte; die Gleichheit prueft derselbe Test.
- **Ein neuer Schreiber.** Seit diesem Schritt schreibt der Schreibweg von
  `POST /save-solution` in `solutions`: jede angenommene Speicherung eine neue
  Fassung, die juengste gilt; eine geltende kuratierte Fassung bleibt, solange
  `reconsult.revise_curated` auf `off` steht (`docs/betrieb.md` §13). Seit Modul
  B und C entfernt sind, ist er der einzige, der Loesungen eines Modells
  ablegt.

### Schritt 13: Modul B und C entfernt — zwei Zeilen von `config` entfallen

```bash
cp "$TIH_DB_PATH" "$TIH_DB_PATH.before-step-13"
python -m tools.datenbank migrieren                # Migration 13: modules B and C removed ...  Schema 12 -> 13.
```

- **Was er tut.** Genau ein `DELETE` ueber zwei Schluessel:
  `max_concurrent_long_polls` und `max_concurrent_long_polls_per_user`, die
  Grenzen gleichzeitiger Long-Polls von `get-solution`. Den Long-Poll gibt es
  nicht mehr, und eine Zeile, die niemand liest, waere ein Befund von `stand`.
  Ein von Hand geaenderter Wert geht mit.
- **Was er stehen laesst.** Kein Neubau, kein `CHECK` aendert sich. Loesungen der
  Herkuenfte `solver` und `reconsult`, Laeufe von B und C in `runs` und die
  Prompt-Fassungen der Module b und c bleiben, wie sie sind, und lesbar.
- **Frisch angelegt und migriert ergeben dieselben Zeilen** — bewiesen in
  `tests/storage/test_long_poll_rows_migration.py` auf einer Datenbank mit
  Schema 12, die die alten Daten von B und C und von Hand geaenderte Werte traegt;
  dort auch die Gegenproben.

### The symbol palette: complete unless the operator restricts it

`subexercises.symbol_classes` is the palette a learner gets for a subexercise.
Module A proposes it, the oracle sub-agent's save **adds** to it (modules B and C
did until they were removed). Order 40 shows the supply
permanently complete; order 46 adds the one exception, and it does not
contradict that:

> Der Vorrat ist **vollständig**, es sei denn, der **Betreiber** hat ihn für
> diese Aufgabe ausdrücklich beschnitten. Die Beschneidung ist sichtbar — der
> Schüler sieht, **dass** sie besteht, nicht bloß eine kürzere Liste.
>
> — order 46 §6, quoted

With `symbol_classes_locked = 1` nothing is added; what a run wanted to add is
refused and recorded in `runs.notes` (`symbol palette locked by the operator:
refused …`). The host stores and reports the restriction; showing it to the
learner is a later order.

## 3. Grundsatz K — was in der Datenbank steht statt im Code

### 3.1 Prompts

Der Text von Modul A liegt **byte-genau** als Zeile in `prompts`; seine Datei
ist `prompts/oracle-aufgabe-v1.md`, die aelteren Dateien darunter bleiben als
Herkunftsnachweis liegen. Der Hash der Zeile ist der Hash der Datei — sonst waere
er im Transkript wertlos.

**Seit Modul B und C entfernt sind, laeuft ein Modul.** Ihre Prompt-Dateien sind
aus dem Baum entfernt; eine Datenbank, die sie lief, behaelt ihre Fassungen, denn
alte `runs`-Zeilen nennen sie. Der `CHECK` auf `prompts.module` laesst weiter
`a`, `b` und `c` zu. Gelesen wird eine Fassung von b oder c weiter; geschrieben
oder wieder aktiviert wird keine (`app/storage/promptspeicher.py`,
`ACTIVE_PROMPT_MODULES`).

Zwei Grenzen, die dabei nicht fallen:

* **Eine Zeile ist der vollstaendige Text, kein Template.** Es gibt keinen
  Resolver mit `.format()` oder `{{…}}`. Gaebe es einen, waere handgeschriebener
  Text auf einem Aufgabenblatt einen Schritt davon entfernt, Teil der
  Systemanweisung zu werden.
* **Genau eine aktive Zeile je Modul.** Zwei oder keine ist ein Fehler beim
  Lesen, kein Ratespiel.

Eine neue Fassung ist ein **Insert**: Eine Datei kann ueberschrieben werden, eine
Zeile wird danebengelegt. Ein Transkript von gestern bleibt damit lesbar.

### 3.2 Konfiguration

Jede Zeile traegt `value_type`, `min` und `max`, und **drei Ebenen** pruefen
gegeneinander:

1. **Der Bestand** (`ZEILEN` in `app/storage/konfiguration.py`): welche
   Schluessel es gibt, welchen Typ sie haben und in welchem **aeusseren** Bereich
   sie liegen duerfen.
2. **Die Zeile** (`min`/`max` in der Tabelle): darf den aeusseren Bereich
   **verengen**, niemals erweitern.
3. **Der Wert**: liegt in dem, was 1 und 2 uebrig lassen.

Ohne die erste Ebene waere die Pruefung von dem mitverstellbar, den sie pruefen
soll: Wer die Zahl aendern darf, duerfte sonst auch ihre Grenzen aendern.

Ein unzulaessiger Wert fuehrt zu `KonfigurationsError` — nie zu einem stillen
Ersatzwert. Ein unbekannter Schluessel in der Tabelle ist ebenfalls ein Befund:
Er waere eine Einstellung, die niemand liest.

**Aufzaehlungen** tragen ihr Vokabular im `value_type` (`enum:replay|anthropic`)
und **kein** `min`/`max`: Der Wertebereich einer Aufzaehlung ist ihre Werteliste,
und zwei Namen haben keine Ordnung, ueber die ein Intervall etwas aussagen
koennte.

### 3.3 Die Zeitstaffel bleibt eine Ordnung

`zeitstaffel_aus_konfiguration()` in `app/oracle/zeitschichten.py` liest die
drei Zahlen der Kette von Modul A aus der Tabelle (`oracle.timeout_seconds`,
`max_provider_attempts`, `request_timeout_seconds`) und laesst dieselbe
`verstoesse()` darueber laufen wie der Start. Fuenf waren es, bis Modul B und C
entfernt wurden: `solution_wait_seconds` und `long_poll_zuschlag_seconds`
gehoerten zur Kette des Long-Polls. **Die Ordnungspruefung greift damit beim Lesen**
und nicht nur beim Start mit Vorgabewerten — eine Zeile aendert sich, ohne dass
jemand neu startet.

Zwei Ebenen, absichtlich getrennt: Der Wertebereich je Zeile gehoert der
Konfiguration, die Ordnung zwischen den Zeilen der Zeitstaffel. Eine einzelne
Zeile kann nicht ausdruecken, dass das Providerbudget unter der Routengrenze
liegen muss; eine Ordnungspruefung kann nicht ausdruecken, dass 100000 Sekunden
keine Zeitgrenze sind.

`TOOL_FENSTER_SECONDS` (300 s) steht **nicht** in der Tabelle. Der Wert gehoert
ElevenLabs; ihn verstellbar zu machen hiesse, eine Tatsache zur Meinung zu
erklaeren. Er bleibt die Obergrenze der zwei Zeitzeilen `oracle.timeout_seconds`
und `request_timeout_seconds`, und die Routengrenze muss **streng** darunter
liegen — bis Modul B und C entfernt wurden, erzwang das die Kette des Long-Polls,
seitdem eine eigene Regel der Staffel.

### 3.4 Die Zeilen im Ueberblick

**30 Zeilen**, abgelesen am Register `ZEILEN` in `app/storage/konfiguration.py`
(Stand Schema 13); `python -m tools.datenbank konfiguration` zeigt sie mit Wert
und Bereich einer Datenbank.

| Schluessel | Vorgabe | Bereich |
|---|---|---|
| `oracle.timeout_seconds` | 75 | [0.001, 300] |
| `max_provider_attempts` | 2 | [1, 5] |
| `request_timeout_seconds` | 180 | [0.001, 300] |
| `solution_wait_seconds` | 240 | [0.001, 300] |
| `long_poll_zuschlag_seconds` | 15 | [0.001, 60] |
| `solution_retry_after_seconds` | 5 | [0.1, 60] |
| `oracle.branch` | `replay` | `replay` \| `anthropic` |
| `oracle.model` | *(leer)* | Laenge [0, 100] |
| `symbols.fallback_locale` | `de` | Laenge [2, 5] |
| `symbols.base_symbols` | acht Grundzeichen (`plus`, `minus`, `gleich`, …) | Laenge [0, 800] |
| `symbols.stage_rule` | `cumulative` | `cumulative` \| `exact` |
| `max_provider_runs_per_user_window` | 40 | [1, 1000] |
| `max_provider_runs_per_window` | 200 | [1, 100000] |
| `provider_run_window_seconds` | 3600 | [60, 86400] |
| `rate_limit_window_seconds` | 60 | [1, 3600] |
| `rate_limit_global_requests` | 600 | [1, 100000] |
| `rate_limit_user_requests` | 60 | [1, 10000] |
| `upload.max_file_bytes` | 8388608 (8 MiB) | [1024, 33554432] |
| `upload.max_pdf_pages` | 20 | [1, 100] |
| `upload.media_types` | `application/pdf,image/jpeg,image/png,image/webp` | Laenge [3, 200] |
| `exercise_list.max_entries` | 50 | [1, 200] — seit Auftrag 37, Obergrenze von `GET /api/exercise-list` |
| `cli.default_user_id` | die Nutzerkennung der Einzellauf-CLI | Laenge [1, 100] |
| `instance.id` | `local` | Laenge [1, 40] |
| `instance.label` | `Local test instance` | Laenge [1, 80] |
| `reconsult.revise_curated` | `off` | `off` \| `on` |
| `markdown.max_bytes` | 65536 | [256, 1048576] |
| `elevenlabs.agent_id` | *(leer)* | Laenge [0, 100] |
| `tutor.voice_idle_seconds` | 10 | [5, 300] |
| `tts.voice_refresh_seconds` | 300 | [1, 3600] |
| `tts.max_characters` | 1500 | [1, 5000] |

**`solution_wait_seconds` und `long_poll_zuschlag_seconds`** tragen ihre Namen aus
der Zeit des Long-Polls. Seit Modul B und C entfernt sind, gehoeren sie zu keiner
Zeitstaffel; ihre Summe ist die Wartezeit des Sprachmodus auf die Antwort des
Tutors (`voiceReplyWaitSeconds` der Zugangsantwort, aufgerundet auf ganze
Sekunden), bei den Vorgaben zusammen 255 s. **Ihre Summe liegt zwischen 30 s und
300 s, beide Grenzen eingeschlossen** (`reply_wait_sum()` in
`app/oracle/tutor_voice.py`), zusaetzlich zu den eigenen Wertebereichen der
Zeilen ([0.001, 300] und [0.001, 60]). Unter 30 s legte der Client den
Sprachmodus auf, waehrend der Tutor noch zu Recht arbeitet; ueber 300 s wartet
kein einzelner Werkzeugaufruf der Plattform. Eine Summe ausserhalb bricht den
Start ab, `stand --strict` und die Pruefung der Konsole melden sie, und die
Zugangsantwort weist sie ab wie eine Zeile ausserhalb ihres Bereichs. Bis zum
Schnitt hielt die Kette des Long-Polls die Summe ueber der Routengrenze und unter
dem Tool-Fenster; die Zeitstaffel von Modul A liest die zwei Zeilen nicht.
**`reconsult.revise_curated`** heisst nach Modul C, das sie las; heute
entscheidet sie, ob eine Speicherung des Oracle-Subagenten eine kuratierte
Fassung abloest. Die zwei Long-Poll-Grenzen hat Schritt 13 geloescht.

**V-4, mit diesem Auftrag entschieden:** Der Kostendeckel zaehlt je **Nutzer und
Zeitfenster** plus global je Zeitfenster; die Oracle-Sitzung faellt mit Redesign
§9.1 weg. Die Vorgabe 40 wurde fuer A, B und C zusammen gerechnet: eine
Erfassung (A, bis zu zwei Versuche), drei bis fuenf lazy geloeste Teilaufgaben
(B, bis zu zwei Versuche je Solve) und rund 25 Rueckfragen (C) — etwa 35. Seit
Modul B und C entfernt sind, zaehlt der Deckel nur noch Modul A; die Vorgabe
bleibt 40 und laesst damit mindestens 20 Erfassungen je Stunde zu, auch
wenn jede beide Versuche braucht. Solange `users` leer
ist, greift der globale Deckel allein.

## 4. The symbol catalog (order 49, migration step 10)

**Since order 49 every symbol content is read from these tables at runtime** —
classes, symbols, cards in six forms, speech, writing order — and the operator
changes texts and assignments in the console. Until then the two tables
`symbol_classes` and `symbols` were filled by an import alone (34 classes, 320
symbols, order 27/33/34) and nothing in them was typed by anyone. That import is
gone; the first vocabulary stays in `../symbol-taxonomie` and is not read.

Source: `../symbol-taxonomie` — `klassen-v2.json`, `symbole-v2.json`,
`symbole-v3.json`, `explanation-order-v2.json`, `migration-klassen.json`, checked
against the three schemas in its `schema/` folder. How to run the import and the
export, and what a database from before order 49 needs once: `docs/betrieb.md`
§11.

### 4.1 How the tables are cut, and why

| Table | One row is | Why it is a table of its own |
|---|---|---|
| `symbol_classes` | a class: superclass, topic, notation group or stage | as before; new are the parent and the position |
| `symbols` | a symbol, **with its one stage and its form** | what a symbol has once is a column |
| `symbol_class_members` | a symbol in a topic or notation class | many to many — until step 10 a JSON column |
| `symbol_explanations` | the card of a symbol **in one language** | a change in the console is one row that moved |
| `symbol_writing_order` | the rank of a symbol | a file of the delivery with its own rule |
| `symbol_class_migration` | "class of the first vocabulary → class of the second" | read by the import, and kept: transcripts name the old classes |
| `symbol_catalog_meta` | a header of the delivery, the fingerprint of each imported file | what the export writes back, and what it compares with |

- **"Exactly one stage" is a column.** `symbols.stage_class_id` is `NOT NULL`,
  and its foreign key points at `symbol_classes(id, axis)` with an axis column
  that can only hold `stufe`. A symbol without a stage, with two, or with a
  topic entered as its stage cannot be written down. A membership can only name
  a class on the axis `fach`, by the same construction.
- **The kind of a class** is derived from three columns, at one place
  (`app/storage/symbolstammdaten.kind_of`): axis `stufe` → *stage*; `art =
  notation` → *notation group*; otherwise a class without a parent is a
  *superclass* and one with a parent a *topic*. A superclass is navigation — no
  symbol carries one, and no subexercise can name one.
- **The card per language is a row**, with four members: the composed Markdown
  the learner reads, and — together or not at all (`CHECK`) — the typed content,
  the speech and the reason for the form. A language can be delivered as a text
  alone; then it has no typed content and the console cannot change it.
- **The typed content and the speech are JSON documents**, not columns: six
  forms have six shapes. What a document may look like is decided by **one**
  function, `judge_symbol()` in `app/storage/symbol_forms.py`, at every write —
  the import and the console both pass through `judge_catalog()`, which calls it
  for every symbol.
- **`position` everywhere** — of a class, a symbol, a membership, and of the
  stage inside a symbol's class list — because the export has to give back
  files that are equal to the delivery, and an order that is not stored cannot
  be given back.

### 4.2 The import — a reconciliation, in one transaction

`import_catalog()` (`app/storage/symbol_catalog.py`) reads the five files, applies
the schemas and the form rules **before** anything is written, and then writes
the complete state: twice gives the same rows, and what the delivery no longer
holds is gone. It carries the declared `fallback_locale` into `config`
(`symbols.fallback_locale`, as since order 34).

The schema checker (`app/storage/schemapruefung.py`) is the host's own — no
dependency. It knows the keywords the three schemas use (`if`/`then`/`else`,
`oneOf`, `anyOf`, `allOf`, `not`, references into another file, among others) and
**refuses a schema that uses one it does not know**: a keyword that is skipped
would be a check that never took place.

### 4.3 The class lists of the sheets that exist

`subexercises.symbol_classes` names classes. Seventeen ids exist in both
vocabularies, and three of them (`funktionen`, `geometrie`, `stochastik`) are
superclasses in the new one — a list cannot say by its content which vocabulary
it is written in. So the row says it: `subexercises.symbol_class_vocabulary` is
`1` for every row that existed at step 10 and `2` for every row written since.

The import rewrites the rows that say `1` through the migration lines — one old
class becomes one to five new ones, the latch of order 46 stays as it is — and
sets them to `2`. **Exactly once:** a second import finds nothing to rewrite, and
a row module A wrote in the new vocabulary is never widened by a line that was
not meant for it. A class without a line is a finding; nothing is written then,
the catalog included. `solutions` and `runs` are not touched.

The list of one subexercise is bounded by `MAX_SUBEXERCISE_CLASSES` (64,
`app/storage/inhalte.py`) — at the column **and** at the answer the browser
gets, which reads the number from there. Until order 49 only the answer was
bounded (at 8), and a list the storage had accepted would have answered `500`.

### 4.4 What the console changes, and what an import does about it

The console changes one symbol at a time (`set_symbol_checked()`): labels, the
stage, the classes, the typed content and the speech per language. The card is
composed by the host from the content. The candidate — the stored catalog with
the change laid over it — is judged by `judge_catalog()`, the function the
import uses; only findings the stored catalog did not already have refuse a
change. `symbols.edited_at` is the mark: `NULL` as the import wrote the symbol,
the time of the last change otherwise.

An import over a database with marks is refused and names the symbols, unless
it is told `--overwrite-console-changes`; then it says which symbols it
overwrote and which the delivery already carried as the console left them. The
marks are taken off by an import, never by an export.

### 4.5 The two rows of the palette

| Row | Default | Range |
|---|---|---|
| `symbols.base_symbols` | `plus,minus,gleich,kleiner,groesser,klammer-rund,doppelpunkt-geteilt,unbekannte-x` | symbol ids of the catalog, each once, at most 24 (`MAX_BASE_SYMBOLS`); the row holds at most 800 characters |
| `symbols.stage_rule` | `cumulative` | `cumulative` or `exact` |

That the ids exist is a part of the range no bound of a row can express; it is
asked by one function (`symbol_catalog.base_symbols()`) wherever the row is
read — by the browser's route, by the console before it writes, by the host at
its start and by `stand`.

State on 2026-10-02, the delivery of that day: **69 classes** (10 superclasses,
51 topics, 3 notation groups, 5 stages), **388 symbols**, 1 821 class
assignments (1 433 memberships and 388 stages), 776 cards (388 in each of two
languages), 34 migration lines.

## 5. Transkripte

Je Providerlauf **eine Zeile** — je **Versuch**, nicht je Anwendungsfall: Ein
Wiederholversuch kostet genauso viel wie der erste.

Geschrieben wird in `ProviderGateway.run()` (`app/oracle/provider_runner.py`).
Das ist die Stelle, an der jeder Lauf ohnehin durchgeht — seit Modul B und C
entfernt sind, die von Modul A — und die einzige, die zugleich das
Providerergebnis **und** den Ausgang der Montage sieht.

Woher der Zugang weiss, welchen Prompt er sendet: aus dem **Hash** des
Systemprompts. Er hat den Text in der Hand, und `prompts` findet darueber
Kennung, Fassung und Modul — ohne dass sich eine Signatur im gesperrten Fachcode
aendern muesste.

**Zwei harte Grenzen:**

1. **Kein Transkript verlaesst je den Host ueber HTTP.** Eine `runs`-Zeile traegt
   die Modellausgabe im Klartext; die Zeile eines Solves von Modul B, aus der
   Zeit vor seinem Entfernen, die Loesung.
   `tests/contract/test_kein_transkript_ueber_http.py` weist das **positiv**
   nach — Routenliste als Gleichheit, jede Endpunktfunktion gelesen, mit
   Untergrenze, und einer Gegenprobe, die im Test stehen bleibt.
2. **Kein Secret in einer Zeile.** Der Schreiber bekommt weder Systemprompt noch
   Schluessel zu sehen; die Tabelle hat gar keine Spalte dafuer.

Die Einzellauf-CLI schreibt **in dieselbe Tabelle**; ein zweiter Speicher
entsteht nicht. Ihre `--out`-Datei bleibt zusaetzlich bestehen.

### `runs` ist zugleich der Zaehler des Kostendeckels (Auftrag 28a)

`max_provider_runs_per_user_window` wird **nicht** im Prozessspeicher gezaehlt,
sondern als Abfrage ueber diese Tabelle:

```sql
SELECT error, COUNT(*) FROM runs
 WHERE user_id = ? AND created_at >= ? GROUP BY error
```

Damit sehen die Einzellauf-CLI und der Endpunkt **denselben** Deckel — sie lesen
dieselbe Tabelle. Bis Auftrag 28a hielt jeder seinen Zaehler im Prozess; ein
`run-modul`-Aufruf ist ein neuer Prozess, also begann jeder bei null, und fuenf
Aufrufe bei einem Deckel von eins ergaben fuenf bezahlte Laeufe (Host-Review 28,
W-2).

Zwei Feinheiten, die dazugehoeren:

- **`subexercise_id` taugt nicht als Nutzerbezug.** Ein A-Lauf **erzeugt** die
  Teilaufgaben erst; seine Zeile entsteht im Providerzugang und traegt
  `subexercise_id = NULL`. Deshalb steht die Kennung als eigene Spalte in der
  Zeile. Sie hat ausdruecklich **keinen** Fremdschluessel auf `users`: `users`
  ist bis Stufe P leer, und `cli.default_user_id` ist eine Konfigurationszeile,
  kein angemeldeter Mensch.
- **Nicht jede Zeile ist ein bezahlter Lauf.** Ein am Deckel abgewiesener Lauf
  hinterlaesst ebenfalls eine Zeile und hat nichts gekostet. Solche Zeilen
  zaehlen nicht mit (`UNBEZAHLTE_GRUENDE` in `app/oracle/composition.py`) —
  sonst hielte sich ein erreichtes Fenster durch seine eigenen Ablehnungen am
  Leben, und die Ablehnungen **eines** Nutzers koennten die globale Notbremse
  fuer alle ausloesen.

  **Since order 45 the set stands at one place — `app/oracle/unpaid.py` — and
  three readers share it:** the cost cap, the catalog and lamp 7 of the console.
  The rule that decides membership: *a run is unpaid if and only if the
  provider's `complete()` was never called for it.* That adds one reason,
  `provider_not_configured:not_configured` (a run in the branch `replay`: there
  was no provider to call), and deliberately no more. A `401`/`403` of the
  provider used to write the same string; it now writes
  `provider_not_configured:credentials_rejected` and **counts as paid** — the
  request was there. A timeout counts as paid too: aborted is not rejected.

Uebersteuern geht, aber laut: `run-modul … --ohne-deckel` schreibt den Hinweis in
die Ausgabe **und** in die `runs`-Zeile desselben Laufs. Der uebersteuerte Lauf
ist bezahlt, traegt seine `user_id` und zaehlt gegen spaetere Laeufe mit.

### `request_id` and `exercise_id` (task 38, step 5)

**From the log line to the run, and the cost of a sheet.** Two columns — and the
point is not the columns but that every way to a row fills them. The ways are
read from the code in `tests/integration/test_run_traceability.py`, compared as
an equality with a floor, and each has a test that pins both values:

| Way a row comes into being | `request_id` | `exercise_id` |
|---|---|---|
| A via `POST /api/exercises` | that request | the sheet it created, on every attempt |
| A, ends in an error | that request | `NULL`: no sheet came out of the run |
| single-run CLI, module A | `NULL`: there was no request | the sheet it created |
| any row written before step 5 | `NULL` | `NULL` |

**Rows of modules B and C** from before their removal keep what they were written
with: a solve of B named the request that started it (also after that request
was answered `pending`, and also when a second request joined) and the sheet of
its subexercise; a follow-up of C named its request and the sheet; a single run of
B or C named neither. No way writes such a row any more.

**`request_id` can be foreign input.** The middleware adopts an incoming
`x-request-id` once `sanitize_request_id()` accepts it. The value is a
correlation aid — not necessarily unique, and chosen by the caller if the caller
wants to. Nothing may depend on it: no attribution, no accounting, no decision.
Costs are attributed through `user_id` and `exercise_id`, which the host sets
itself.

**Where it is read.** In `ProviderGateway._beginne_protokoll`, from the
`ContextVar` in `app/core/context.py`, inside the task that runs the attempt.
An empty id cannot be set, so `NULL` means "there was no request" and not "the
id got lost".

**Where `exercise_id` comes from.** A row that names a subexercise gets it from
that subexercise in the same `INSERT`, so the two anchors cannot disagree (the
rows of B and C did). For A the sheet exists only after the run: `AufgabenModul.erfasse` links every attempt of
the run once the sheet is written (`link_exercise`), touching only rows that name
no sheet yet.

**Why a row with a subexercise stores it although it can be derived.** `runs.subexercise_id` is
`ON DELETE SET NULL`; when a subexercise disappears, the row loses that anchor.
`exercise_id` stays — and for exactly that reason it has **no** foreign key.
Deleting a sheet cascades to its subexercises, and a second `SET NULL` would
erase the anchor in the one case it exists for. The same decision as for
`user_id`.

**What reads them.** `python -m tools.datenbank transkripte` shows both on every
line, `--request-id <id>` lists the runs of one request, and `katalog` shows a
sheet's own runs under the sheet. No route delivers them: like every column of
`runs` they never leave the host (`tests/contract/test_kein_transkript_ueber_http.py`).
The request id already travels in the `x-request-id` response header.

**Not an access log.** `runs` has one row per provider run, not one per request.
Requests, status codes and rejections at the gate stay log lines.
