"""Versionierte Migrationen — nicht „Tabelle wird beim Start angelegt".

## Der Unterschied, um den es geht

Ein `CREATE TABLE IF NOT EXISTS` beim Start ist bequem und sagt genau dann
nichts, wenn es darauf ankommt: Eine Datenbank, die eine Spalte weniger hat als
der Code erwartet, laeuft damit weiter und faellt erst beim ersten Zugriff auf
diese Spalte um — im Betrieb, an einer zufaelligen Stelle.

Deshalb gibt es hier einen **Versionsstand** in `PRAGMA user_version` und drei
klar getrennte Faelle:

| Lage | Antwort |
|---|---|
| Datenbank ist aelter als der Code | `migriere()` zieht hoch, `pruefe_version()` bricht ab |
| Datenbank ist auf Stand **und traegt das Schema** | weiter |
| Datenbank ist **neuer** als der Code | immer Abbruch, nie Migration |
| Datenbank behauptet den Stand **ohne das Schema** | immer Abbruch, Migration hilft nicht |

Der dritte Fall ist der wichtigste. Eine neuere Datenbank kann Spalten und
Zusicherungen tragen, von denen dieser Code nichts weiss; sie „nach unten"
zu migrieren hiesse, Daten wegzuwerfen, die jemand anders gerade braucht.

## Warum die Zahl allein nicht genuegt (Host-Review 27, W-1)

`PRAGMA user_version` ist ein **freies Feld**. SQLite selbst benutzt es nie;
jedes Werkzeug und jedes fremde Projekt darf seine eigene Schemaversion darin
fuehren, und `1` ist darunter der wahrscheinlichste Wert. Eine fremde Datei mit
`user_version = 1` bestand deshalb den Startcheck: Der Host fuhr hoch, meldete
`transkripte: ein` und verlor danach **jede** Zeile still, weil jeder
`INSERT INTO runs` an einer nicht vorhandenen Tabelle scheiterte und der
Schreiber den Fehler bewusst schluckt.

Genau das ist das stille Ersatzverhalten, das Grundsatz K ausschliesst — und es
trifft die Eigenschaft, wegen der es diese Tabellen ueberhaupt gibt. Deshalb
prueft `pruefe_version()` die **Existenz** der Tabellen mit, und zwar gegen die
Namen, die im SQL der Schritte selbst stehen: eine zweite, von Hand gefuehrte
Liste stimmte nur bis zur ersten Aenderung.

## Warum der Host selbst nicht migriert

Migrieren ist eine **Handlung eines Betreibers**, kein Nebeneffekt eines Starts.
Ein Dienst, der beim Hochfahren migriert, tut das auch dann, wenn zwei Instanzen
gleichzeitig starten oder wenn jemand versehentlich eine alte Fassung deployt.
`tools/datenbank` ist deshalb der einzige Ort, der schreibt; `app/main.py`
prueft nur und bricht ab.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from app.storage.datenbank import Datenbank


class DatenbankVersionError(RuntimeError):
    """Der Versionsstand der Datei passt nicht zum Code.

    Ausdruecklich `RuntimeError` und kein stiller Rueckfall: Ein Host, der auf
    einer halb passenden Datenbank weiterlaeuft, schreibt Transkripte, die
    spaeter niemand lesen kann — und merkt es erst, wenn er sie braucht.
    """


@dataclass(frozen=True)
class Migration:
    """Ein Schritt von `version - 1` nach `version`."""

    version: int
    zweck: str
    anweisungen: tuple[str, ...]
    #: The step **drops and rebuilds a table other tables point at** (order 46 §2).
    #:
    #: `migriere()` then runs it with `PRAGMA foreign_keys = OFF` and demands an
    #: empty `PRAGMA foreign_key_check` before it commits. With foreign keys on,
    #: `DROP TABLE` is an implicit `DELETE FROM`, and every `ON DELETE SET NULL`
    #: that points at the table fires: the rows survive, their anchors do not,
    #: and nothing turns red. A field of the step and not a guess from its SQL —
    #: whoever writes a rebuild says so, and `rebuilt_tables()` holds him to it.
    rebuilds_referenced_table: bool = False


#: Das Datenmodell aus Redesign §3, ergaenzt um Symbol-Stammdaten und Grundsatz K.
#:
#: Ein einziger Schritt, weil es vorher nichts gab. Jede spaetere Aenderung ist
#: ein **neuer** Eintrag in dieser Liste und niemals eine Aenderung an diesem —
#: sonst haetten zwei Datenbanken mit derselben `user_version` verschiedene
#: Spalten, und der Versionsstand waere eine Behauptung statt einer Aussage.
SCHRITT_1 = Migration(
    version=1,
    zweck="Datenmodell T.I.H.S.-Backend: Aufgaben, Loesungen, Transkripte, Konfiguration",
    anweisungen=(
        # --- Nutzer -------------------------------------------------------------
        #
        # `user_id` ist von Anfang an da, auch wenn sie vorerst leer bleibt: Der
        # Unterschied zwischen spaeter migrieren und spaeter umbauen ist genau
        # diese Spalte (Redesign §3).
        """
        CREATE TABLE users (
            id          TEXT PRIMARY KEY,
            label       TEXT,
            created_at  TEXT NOT NULL
        )
        """,
        # --- Aufgaben -----------------------------------------------------------
        #
        # Kein `exercise_md`: von Lino ausdruecklich gestrichen (Redesign §3).
        # Die Datei und ihre Subexercises genuegen.
        """
        CREATE TABLE exercises (
            id          TEXT PRIMARY KEY,
            user_id     TEXT REFERENCES users(id) ON DELETE SET NULL,
            source_file TEXT NOT NULL,
            created_at  TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE subexercises (
            id             TEXT PRIMARY KEY,
            exercise_id    TEXT NOT NULL REFERENCES exercises(id) ON DELETE CASCADE,
            ordinal        INTEGER NOT NULL,
            label          TEXT NOT NULL,
            subexercise_md TEXT NOT NULL,
            ambiguity      TEXT,
            symbol_classes TEXT NOT NULL DEFAULT '[]',
            sol_counter    INTEGER NOT NULL DEFAULT 0,
            created_at     TEXT NOT NULL,
            UNIQUE (exercise_id, ordinal)
        )
        """,
        "CREATE INDEX idx_subexercises_exercise ON subexercises(exercise_id)",
        # --- Loesungen ----------------------------------------------------------
        #
        # `version` zaehlt je Subexercise; `origin` sagt, wer geschrieben hat.
        # `solution_json` liegt neben `solution_md`, verlaesst den Host aber nie
        # in Richtung Agent (Redesign §3.1, §7).
        """
        CREATE TABLE solutions (
            id             TEXT PRIMARY KEY,
            subexercise_id TEXT NOT NULL REFERENCES subexercises(id) ON DELETE CASCADE,
            version        INTEGER NOT NULL,
            solution_md    TEXT NOT NULL,
            solution_json  TEXT,
            origin         TEXT NOT NULL CHECK (origin IN ('solver', 'reconsult')),
            created_at     TEXT NOT NULL,
            UNIQUE (subexercise_id, version)
        )
        """,
        "CREATE INDEX idx_solutions_subexercise ON solutions(subexercise_id)",
        # --- Transkripte --------------------------------------------------------
        #
        # Je Providerlauf eine Zeile (Redesign §8). `request_blocks` traegt das
        # Bild als Referenz und nie als base64; `raw_response` die Rohantwort.
        # Beide Fremdschluessel sind optional: Bis Auftrag 28 gibt es noch kein
        # adressierbares Subexercise, an dem ein Lauf haengen koennte.
        """
        CREATE TABLE runs (
            id             TEXT PRIMARY KEY,
            module         TEXT NOT NULL,
            subexercise_id TEXT REFERENCES subexercises(id) ON DELETE SET NULL,
            solution_id    TEXT REFERENCES solutions(id) ON DELETE SET NULL,
            prompt_id      TEXT NOT NULL,
            prompt_version INTEGER,
            prompt_hash    TEXT NOT NULL,
            model_id       TEXT NOT NULL,
            request_blocks TEXT NOT NULL,
            raw_response   TEXT,
            parsed_ok      INTEGER,
            usage          TEXT,
            duration_ms    REAL NOT NULL,
            error          TEXT,
            created_at     TEXT NOT NULL
        )
        """,
        "CREATE INDEX idx_runs_created ON runs(created_at)",
        "CREATE INDEX idx_runs_module ON runs(module, created_at)",
        # --- Grundsatz K: Prompts ------------------------------------------------
        #
        # Eine Zeile ist der VOLLSTAENDIGE Prompttext, kein Template. `active`
        # bestimmt, welche Fassung laeuft; eine neue Fassung ist ein Insert.
        # Kein partieller Unique-Index auf `active`: Die Zusicherung „genau eine
        # aktive Zeile je Modul" muss beim **Lesen** greifen (Auftrag 27 §3.2),
        # und ein Index, der den Fehler beim Schreiben verhindert, macht die
        # Lesepruefung untestbar statt ueberfluessig.
        """
        CREATE TABLE prompts (
            id         TEXT NOT NULL,
            module     TEXT NOT NULL CHECK (module IN ('a', 'b', 'c')),
            version    INTEGER NOT NULL,
            text       TEXT NOT NULL,
            hash       TEXT NOT NULL,
            active     INTEGER NOT NULL DEFAULT 0 CHECK (active IN (0, 1)),
            created_at TEXT NOT NULL,
            PRIMARY KEY (id, version)
        )
        """,
        "CREATE INDEX idx_prompts_module ON prompts(module, active)",
        # --- Grundsatz K: Konfiguration ------------------------------------------
        #
        # `value_type` traegt den Typ und bei einer Aufzaehlung ihr Vokabular
        # (`enum:replay|anthropic`). Der Wertebereich einer Aufzaehlung ist ihre
        # Werteliste und kein Intervall — zwei Namen haben keine Ordnung, also
        # stuende in `min`/`max` nichts Pruefbares.
        """
        CREATE TABLE config (
            key        TEXT PRIMARY KEY,
            value      TEXT NOT NULL,
            value_type TEXT NOT NULL,
            min        REAL,
            max        REAL,
            updated_at TEXT NOT NULL
        )
        """,
        # --- Symbol-Stammdaten ----------------------------------------------------
        #
        # `axis` ist die Sortierachse aus FEATURE-MATH-SYMBOLS.md §5, `art` das
        # Merkmal aus V-5: Zeichenvorrat und Notation sind kein Gebiet und
        # duerfen deshalb nicht als Fachklasse gewaehlt werden.
        """
        CREATE TABLE symbol_classes (
            id          TEXT PRIMARY KEY,
            name        TEXT NOT NULL,
            axis        TEXT NOT NULL CHECK (axis IN ('fach', 'stufe')),
            art         TEXT NOT NULL CHECK (art IN ('fach', 'stufe', 'notation')),
            label_de    TEXT NOT NULL,
            description TEXT NOT NULL
        )
        """,
        # `class_ids` als JSON-Liste und nicht als Verknuepfungstabelle: Der
        # Bestand ist mit 320 Symbolen klein, jede Abfrage laeuft ihn ohnehin
        # ganz durch, und zwei Orte fuer dieselbe Zuordnung waeren zwei
        # Wahrheiten. Die referenzielle Pruefung uebernimmt der Importer.
        """
        CREATE TABLE symbols (
            id             TEXT PRIMARY KEY,
            latex          TEXT NOT NULL,
            unicode        TEXT,
            label_de       TEXT NOT NULL,
            explanation_de TEXT NOT NULL,
            "insert"       TEXT,
            class_ids      TEXT NOT NULL
        )
        """,
    ),
)

#: Sprachfaehige Symboltexte — Auftrag 34 §5.1.
#:
#: **Ein neuer Schritt und keine Aenderung an SCHRITT_1.** Das ist genau die
#: Regel, die oben an SCHRITT_1 steht: Zwei Datenbanken mit derselben
#: `user_version` haetten sonst verschiedene Spalten, und der Versionsstand waere
#: eine Behauptung statt einer Aussage.
#:
#: | Tabelle | vorher | nachher |
#: |---|---|---|
#: | `symbol_classes` | `label_de`, `description` | `label`, `description` — je ein JSON-Objekt |
#: | `symbols` | `label_de`, `explanation_de` | `label`, `explanation` — je ein JSON-Objekt |
#:
#: Die Spalte traegt JSON, so wie `symbols.class_ids` es schon tut — dasselbe
#: Muster, keine neue Idee. Eine eigene Texttabelle waere die andere saubere
#: Form; sie ist hier die teurere, weil jeder Lesezugriff ein Join wuerde und die
#: Stammdaten ohnehin immer vollstaendig geladen werden.
#:
#: **Warum neu aufgebaut und nicht Spalte fuer Spalte umbenannt.** Die beiden
#: Tabellen werden allein vom Import gefuellt und sind vollstaendig
#: wiederherstellbar: `importiere()` (since order 49:
#: `symbol_catalog.import_catalog()`) schreibt den kompletten Stand aus
#: `symbol-taxonomie/`. Ein `ALTER TABLE ... RENAME COLUMN` liesse dagegen den
#: alten Textinhalt unter einem Namen stehen, der jetzt ein JSON-Objekt
#: verspricht — eine Zeile, die eine Form behauptet, die sie nicht hat.
#:
#: **Keine andere Tabelle wird angefasst.** `runs`, `solutions`, `prompts` und
#: `config` sind nicht wiederherstellbar; sie kommen in diesem Schritt nicht vor.
#: Die eine `config`-Zeile, die zur Sprachfaehigkeit gehoert
#: (`symbols.fallback_locale`), legt der Import an — sie ist Konfiguration und
#: kein Schema.
SCHRITT_2 = Migration(
    version=2,
    zweck="Sprachfaehige Symboltexte: label/description/explanation als Sprachobjekte",
    anweisungen=(
        "DROP TABLE symbols",
        "DROP TABLE symbol_classes",
        # `label` und `description` tragen ein JSON-Objekt `{"<locale>": "<text>"}`.
        # Welche Sprache vollstaendig sein muss, steht NICHT hier: Es ist die
        # deklarierte Fallback-Sprache aus der Lieferung, und der Import schreibt
        # sie nach `config`. Ein `NOT NULL` auf einer deutschen Spalte waere die
        # Sprache im Schema — genau das, was Auftrag 34 abschafft.
        """
        CREATE TABLE symbol_classes (
            id          TEXT PRIMARY KEY,
            name        TEXT NOT NULL,
            axis        TEXT NOT NULL CHECK (axis IN ('fach', 'stufe')),
            art         TEXT NOT NULL CHECK (art IN ('fach', 'stufe', 'notation')),
            label       TEXT NOT NULL,
            description TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE symbols (
            id             TEXT PRIMARY KEY,
            latex          TEXT NOT NULL,
            unicode        TEXT,
            label          TEXT NOT NULL,
            explanation    TEXT NOT NULL,
            "insert"       TEXT,
            class_ids      TEXT NOT NULL
        )
        """,
    ),
)

#: `runs.notes` — Beobachtungen ueber einen Lauf (Auftrag 28 §5.1, §6).
#:
#: **Warum eine eigene Spalte und nicht `error`.** Eine erfundene Symbolklasse
#: ist nach Auftrag 28 §5.1 ausdruecklich **kein Ausfall**: Sie wird verworfen,
#: der Lauf gilt, und im Transkript soll stehen, was verworfen wurde. In `error`
#: geschrieben waere jeder solche Lauf in jeder Auswertung ein Fehlversuch —
#: und die Fehlerquote des Prompts waere eine Zahl, die etwas anderes zaehlt,
#: als sie behauptet.
#:
#: **Warum nicht in `raw_response` gelesen.** Dort steht, was das Modell
#: geliefert hat. Was der Host **damit gemacht** hat, steht nicht darin; man
#: koennte es nachrechnen, wenn man den Klassenbestand von damals noch haette.
#: Genau den hat man nicht.
#:
#: Die Spalte traegt eine JSON-Liste kurzer, dienstseitig erzeugter Zeilen —
#: dasselbe Muster wie `request_blocks`. `NULL` heisst „nichts zu vermerken";
#: eine leere Liste und `NULL` bedeuten dasselbe und werden beide geschrieben,
#: je nachdem ob der Aufrufer eine Liste mitgegeben hat.
SCHRITT_3 = Migration(
    version=3,
    zweck="runs.notes: Beobachtungen ueber einen Lauf, getrennt von error",
    anweisungen=("ALTER TABLE runs ADD COLUMN notes TEXT",),
)

#: `runs.user_id` — wer den Lauf bezahlt hat (Auftrag 28a §3, Host-Review 28 W-2).
#:
#: **Warum diese Spalte gebraucht wird.** Der Kostendeckel je Nutzer hielt seine
#: Zaehler im Prozessspeicher. Ein CLI-Aufruf ist ein neuer Prozess, also begann
#: jeder Aufruf bei null: Deckel auf 1, fuenf Aufrufe, fuenf bezahlte Laeufe.
#: Der Deckel muss zaehlen, was **bezahlt** wurde, und das steht in `runs` — jede
#: Zeile ist ein Providerlauf und traegt `created_at`. Ein Fenster darueber ist
#: eine Abfrage und kein neues Datenmodell.
#:
#: **Warum `subexercise_id` dafuer nicht genuegt.** Auftrag 28a §3.2 nennt sie als
#: Bezug zum Nutzer. Fuer die Laeufe, um die es geht, gibt es diesen Bezug nicht:
#: Ein A-Lauf **erzeugt** die Teilaufgaben erst, seine `runs`-Zeile entsteht im
#: Providerzugang und traegt `subexercise_id = NULL`. Und `exercises.user_id`
#: bleibt heute leer, weil `users` leer ist (`einzellauf.py`, `_lauf_a`). Der
#: Join `runs -> subexercises -> exercises` lieferte fuer jeden A-Lauf nichts.
#:
#: Deshalb steht die Kennung **in der Zeile selbst**: dieselbe Tabelle, keine
#: neue, kein neuer Dienst — dasselbe Muster wie `notes` in Schritt 3. `NULL`
#: heisst „ohne benannten Nutzer gelaufen"; solche Zeilen zaehlen gegen die
#: globale Notbremse, aber gegen kein Nutzerkontingent.
#:
#: **Ausdruecklich ohne Fremdschluessel auf `users`.** `exercises.user_id` hat
#: einen, und genau deshalb schreibt die CLI dort heute `NULL`: `users` ist bis
#: Stufe P leer, und ein `REFERENCES users(id)` wies jede Zeile mit einer
#: Deckel-Kennung ab (`FOREIGN KEY constraint failed`). Diese Spalte ist der
#: **Zaehlschluessel des Kostendeckels** und keine Beziehung zu einem
#: Nutzerdatensatz — `cli.default_user_id` ist eine Konfigurationszeile, kein
#: angemeldeter Mensch. Wenn es Anmeldungen gibt, ist die Verknuepfung ein
#: eigener Schritt und eine eigene Entscheidung.
SCHRITT_4 = Migration(
    version=4,
    zweck="runs.user_id: der Kostendeckel zaehlt ueber Prozessgrenzen",
    anweisungen=(
        "ALTER TABLE runs ADD COLUMN user_id TEXT",
        # Der Index ist genau die Abfrage des Deckels: ein Nutzer, ein Fenster.
        "CREATE INDEX idx_runs_user_created ON runs(user_id, created_at)",
    ),
)

#: `runs.request_id` and `runs.exercise_id` — from the log line to the run, and
#: the cost of a sheet including its module A run (task 38).
#:
#: **Additive, like steps 3 and 4.** Two columns and two indexes; no table is
#: rebuilt and no row is rewritten. Rows written before this step keep `NULL`
#: in both columns — a backfill would be a rewrite of transcript data, and task
#: 38 excludes that.
#:
#: ## `request_id` — a correlation aid, not an identity
#:
#: The id of the HTTP request during which the run was started: the value in
#: the `http_request` log line and in the `x-request-id` response header.
#: Without it, the only bridge between a failed tool call in the log and its
#: transcript row was the timestamp.
#:
#: **The value can be foreign input.** `RequestContextMiddleware` adopts an
#: incoming `x-request-id` header once `sanitize_request_id()` accepts it. It is
#: therefore not necessarily unique and can be chosen by the caller. **Nothing
#: may ever depend on it** — no attribution, no accounting, no decision. It
#: exists to find log lines. Costs are attributed via `user_id` and
#: `exercise_id`, which the host sets itself.
#:
#: | Way a row comes into being | `request_id` |
#: |---|---|
#: | module A via `POST /api/exercises` | that request |
#: | module C via `POST /reconsult` | that request |
#: | module B via `get-solution` | the request that **started** the solve, even if it outlives it |
#: | a second request joining that solve | changes nothing: still the starting request |
#: | single-run CLI (`tools.oracle_dev`) | `NULL` — there was no request |
#:
#: **The background solve carries the starting request** because the id lives in
#: a `ContextVar` and `asyncio.create_task()` copies the context at creation.
#: Whoever looks for the log line of a solve looks for the request that started
#: it, not for the one that happened to be waiting when it finished.
#:
#: **`NULL` means "no request", not "lost"** — see `current_request_id()`: an
#: empty id cannot be set, so the empty default is only seen outside a request.
#: The other `NULL` is a row older than this step.
#:
#: ## `exercise_id` — a second anchor, on purpose
#:
#: For module A it is the **only** anchor. An A run creates the subexercises, so
#: its row has no `subexercise_id`, and "what did this sheet cost" had no
#: answer. The id is set once the sheet exists, on every attempt of that run.
#:
#: For B and C it can be derived from `subexercise_id` — and is stored anyway,
#: in the same statement that writes the row. The reason is in step 1 above:
#: `runs.subexercise_id` is `ON DELETE SET NULL`. When a subexercise disappears,
#: the cost attribution loses its only anchor.
#:
#: > Zwei Anker sind hier kein Duplikat, sondern der Unterschied zwischen
#: > „nachvollziehbar" und „nachvollziehbar, solange nichts gelöscht wird".
#: > (Auftrag 38 §2.2)
#:
#: **Deliberately without a foreign key.** Deleting an exercise cascades to its
#: subexercises, and those set `runs.subexercise_id` to `NULL`. An
#: `ON DELETE SET NULL` here would erase the second anchor in exactly the case it
#: exists for. The same decision as for `runs.user_id` in step 4.
#:
#: `NULL` means: the run produced no sheet and belongs to no subexercise — an A
#: run that ended in an error, a single run of B or C on free text — or the row
#: is older than this step.
#:
#: The two indexes are the two lookups that exist: from a request id to its runs
#: (`tools.datenbank transkripte --request-id`), and from a sheet to its runs
#: (`tools.datenbank katalog`).
SCHRITT_5 = Migration(
    version=5,
    zweck="runs.request_id and runs.exercise_id: from the log line to the run, costs per sheet",
    anweisungen=(
        "ALTER TABLE runs ADD COLUMN request_id TEXT",
        "ALTER TABLE runs ADD COLUMN exercise_id TEXT",
        "CREATE INDEX idx_runs_request ON runs(request_id)",
        "CREATE INDEX idx_runs_exercise ON runs(exercise_id, created_at)",
    ),
)

#: `secrets` — the three keys the operator may enter in the console (order 45 §5).
#:
#: **Why a table of its own and not rows of `config`.** A `config` row is
#: *shown*: `python -m tools.datenbank konfiguration` prints every value, and so
#: does the configuration view of the console. A key is the opposite — writable,
#: never readable (order 45 §5). Rows of `config` would have needed an exception
#: in every reader of that table, in a tree order 45 does not touch (`tools/`).
#: A table nobody prints needs none.
#:
#: **Additive, like steps 3 to 5.** One table, no row of any other table is
#: rewritten. It starts empty and stays empty for whoever keeps his keys in the
#: environment — which still wins (`app/storage/keystore.py`).
#:
#: **No `CHECK` on `name`.** Which names exist is decided in the code that reads
#: them (`KEY_RULES`), exactly as for `config`: a name the code does not know is
#: a finding when it is read, not a constraint a fourth key would need a
#: migration for.
#:
#: **The value stands here in clear.** It has to: the host sends it as a header.
#: That is why the start refuses a database file others can read
#: (`app/storage/datenbank.check_file_permissions`) — with the agent secret in it the
#: file is a bunch of keys (`ADMIN-KONSOLE-UND-INSTANZEN-2026-09-21.md` §4).
SCHRITT_6 = Migration(
    version=6,
    zweck="secrets: the keys entered in the console — writable, never readable",
    anweisungen=(
        """
        CREATE TABLE secrets (
            name       TEXT PRIMARY KEY,
            value      TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
    ),
)

#: Curated content — a third origin, and two columns that cannot be retrofitted
#: (order 46 §2 to §6).
#:
#: ## Why `solutions` is rebuilt
#:
#: `solutions.origin` carries `CHECK (origin IN ('solver', 'reconsult'))`, and a
#: solution typed by a teacher is neither. The database refuses it — the good
#: kind of obstacle: it forces a third origin instead of a quiet lie. SQLite
#: cannot alter a `CHECK`, so the table is built anew, after the procedure of
#: the SQLite documentation ("Making Other Kinds Of Table Schema Changes"):
#: new table, copy, drop, rename, indexes again, `foreign_key_check`.
#:
#: ## The trap, and it is this step — not any route
#:
#: > Mit `PRAGMA foreign_keys = ON` setzt das `DROP` der alten Tabelle
#: > `runs.solution_id` über `ON DELETE SET NULL` **still auf NULL**. Jeder Lauf
#: > verlöre seinen Anker — **und nichts würde rot.**
#: >
#: > — order 46 §2, quoted from the handover of report 45
#:
#: Hence `rebuilds_referenced_table=True`: `migriere()` switches foreign keys off
#: **before** the transaction begins (inside one the pragma is a no-op, and
#: SQLite does not say so), checks that the switch took, demands an empty
#: `foreign_key_check` before the commit, and switches them on again whatever
#: happened. `tests/storage/test_solutions_rebuild.py` compares every row of
#: every table before and after, and drives the same step with foreign keys
#: **on** to show that the comparison can turn red.
#:
#: **The copy names its columns and keeps the row order** (`ORDER BY rowid`): a
#: `SELECT *` would copy by position, and a column added to one side later
#: would shift every value by one without an error.
#:
#: ## The two columns
#:
#: `exercises.curated` — the column, not the rule (order 46 §4). No role logic
#: reads it today; it is there so that a later rule ("this role sees curated
#: sheets only") can be written without a rebuild. The precedent is `user_id`
#: in step 1.
#:
#: `subexercises.symbol_classes_locked` — the latch of order 46 §6, **per
#: subexercise and off**. On: the operator's palette is final, and what a solver
#: wanted to add is refused and recorded (`Inhalte.ergaenze_symbolklassen`).
#:
#: Both are additive (`ADD COLUMN` with a default), like steps 3 to 5: no row
#: is rewritten, and every old row reads `0`.
SCHRITT_7 = Migration(
    version=7,
    zweck=(
        "curated content: solutions.origin accepts 'curated' (table rebuilt), "
        "exercises.curated, subexercises.symbol_classes_locked"
    ),
    rebuilds_referenced_table=True,
    anweisungen=(
        """
        CREATE TABLE solutions_rebuilt (
            id             TEXT PRIMARY KEY,
            subexercise_id TEXT NOT NULL REFERENCES subexercises(id) ON DELETE CASCADE,
            version        INTEGER NOT NULL,
            solution_md    TEXT NOT NULL,
            solution_json  TEXT,
            origin         TEXT NOT NULL CHECK (origin IN ('solver', 'reconsult', 'curated')),
            created_at     TEXT NOT NULL,
            UNIQUE (subexercise_id, version)
        )
        """,
        """
        INSERT INTO solutions_rebuilt
            (id, subexercise_id, version, solution_md, solution_json, origin, created_at)
        SELECT id, subexercise_id, version, solution_md, solution_json, origin, created_at
        FROM solutions ORDER BY rowid
        """,
        "DROP TABLE solutions",
        "ALTER TABLE solutions_rebuilt RENAME TO solutions",
        "CREATE INDEX idx_solutions_subexercise ON solutions(subexercise_id)",
        "ALTER TABLE exercises ADD COLUMN curated INTEGER NOT NULL DEFAULT 0 "
        "CHECK (curated IN (0, 1))",
        "ALTER TABLE subexercises ADD COLUMN symbol_classes_locked INTEGER NOT NULL DEFAULT 0 "
        "CHECK (symbol_classes_locked IN (0, 1))",
    ),
)

#: How a sheet came in — `exercises.origin` (order 54 §1).
#:
#: > Führe eine Herkunftsangabe des Blattes ein (hochgeladen / kuratiert /
#: > Markdown), die der Konsolenkatalog anzeigt.
#: >
#: > — order 54 §1, quoted, not translated
#:
#: Three values, and the database refuses a fourth — the same kind of `CHECK` as
#: `solutions.origin` (step 7): an origin nobody declared is a quiet lie, and the
#: good kind of obstacle is the one the file raises itself.
#:
#: * `upload` — a file went through module A, one vision run. The default,
#:   because it is what every sheet before this step was, with one named
#:   exception below.
#: * `curated` — the operator typed it (order 46). The one `UPDATE` of this step
#:   carries the existing `curated = 1` rows over; from here on the curated
#:   writer names the origin itself (`app/storage/inhalte.py`).
#: * `markdown` — Markdown sent to `POST /api/exercises/markdown`: no vision
#:   run, no provider run, no solution.
#:
#: **`exercises.curated` stays.** It is order 46's column for a later rule
#: ("this role sees curated sheets only"), and nothing here deletes. The two
#: say the same thing about a curated sheet; `tests/storage/test_sheet_origin.py`
#: holds that they agree on every row.
#:
#: **The one sheet this default is wrong for** is the sample of
#: `python -m tools.datenbank beispielaufgabe` — no file, no run. It reads
#: `upload`, because `tools/` is not touched by order 54 and the task names three
#: values, not four. The console keeps recognizing it by its `source_file`
#: (`isSample`), as it has since order 43.
#:
#: **Additive, like steps 3 to 6:** `ADD COLUMN` with a default. The `CHECK` is
#: tested against every existing row when the column is added (SQLite ≥ 3.37);
#: every existing row reads `upload` at that moment, so it holds.
SCHRITT_8 = Migration(
    version=8,
    zweck="exercises.origin: how a sheet came in — upload, curated or markdown (order 54)",
    anweisungen=(
        "ALTER TABLE exercises ADD COLUMN origin TEXT NOT NULL DEFAULT 'upload' "
        "CHECK (origin IN ('upload', 'curated', 'markdown'))",
        "UPDATE exercises SET origin = 'curated' WHERE curated = 1",
    ),
)

#: Curated sheets lose the mark in their name (order 54a).
#:
#: > Kein Feld einer Client-Realm-Antwort verrät, ob ein Blatt kuratiert ist,
#: > auch nicht der Name.
#: >
#: > — order 54a, quoted, not translated
#:
#: Until order 54a the curated writer stored `source_file = "curated: <title>"`
#: (order 46 §3), and `GET /api/exercise-list` hands that name to the browser
#: unchanged. A curated sheet always has a solution, so the name said what order
#: 37 §2.1 keeps from the learner. The writer now stores the title alone
#: (`app/admin/curated.py`); this step takes the prefix off the rows written
#: before.
#:
#: **Exactly the rows of order 54a, and no other.** The condition is the origin
#: *and* the prefix:
#:
#: * `origin = 'curated'` — a file somebody uploaded as `curated: notes.png`, or
#:   Markdown sent under that name, keeps its name. It is not the host's mark,
#:   it is the caller's file name.
#: * `substr(source_file, 1, 9) = 'curated: '` — compared with `=`, which is
#:   case-sensitive and byte-exact. `LIKE` would not be: it ignores ASCII case and
#:   reads `_` and `%` as wildcards. Nine is `len("curated: ")`, the prefix of
#:   order 46, written out here because a step's SQL never changes and must not
#:   depend on a constant that may.
#: * **One** prefix, not every one: a title the operator typed as
#:   `curated: Algebra` was stored as `curated: curated: Algebra` and becomes
#:   exactly what was typed.
#:
#: The literal stands in the SQL, not in a constant of `app/admin`: storage does
#: not import the admin realm, and the constant is gone.
#:
#: **Rewrites rows, like step 8** — the procedure is the same: a copy of the file
#: first (`docs/betrieb.md` §10.6), then `python -m tools.datenbank migrieren`.
#: One statement, in one transaction with `user_version`: a break-off leaves the
#: file at step 8 with every name as it was. No other column and no other table is
#: touched; `tests/storage/test_curated_name_migration.py` compares every row
#: before and after.
SCHRITT_9 = Migration(
    version=9,
    zweck="curated sheets: the name is the title, without the prefix 'curated: ' (order 54a)",
    anweisungen=(
        "UPDATE exercises SET source_file = substr(source_file, 10) "
        "WHERE origin = 'curated' AND substr(source_file, 1, 9) = 'curated: '",
    ),
)

#: The symbol catalog of orders 47 to 53, and the class vocabulary of a subexercise
#: (order 49 §1).
#:
#: > Schema der Datenbank: neue Migration. Klassen mit Art, Achse und Oberklasse.
#: > Symbole mit LaTeX, Einfügevorlage, **genau einer** Stufe, Labels je Sprache.
#: > Klassenzugehörigkeit als eigene Tabelle (viele zu viele) statt als
#: > JSON-Spalte. Erklärung mit `explanation_kind`, `format_reason`, typisiertem
#: > Inhalt je Sprache, getrennter Sprechweise und dem zusammengesetzten Markdown.
#: > Rang in der Schreibreihenfolge. Wie du die Tabellen schneidest, begründest du.
#: >
#: > — order 49 §1, quoted, not translated
#:
#: ## How the tables are cut, and why
#:
#: | Table | One row is | Why a table of its own |
#: |---|---|---|
#: | `symbol_classes` | a class of one of four kinds | as before; new: parent, position |
#: | `symbols` | a symbol, **with its one stage and its form** | once per symbol: a column |
#: | `symbol_class_members` | a symbol in a topic or notation class | many to many |
#: | `symbol_explanations` | the card of a symbol **in one language** | one change, one row |
#: | `symbol_writing_order` | the rank of a symbol | a delivery file with its own rule |
#: | `symbol_class_migration` | "old class → new class" | read by the import, kept |
#: | `symbol_catalog_meta` | a header of the delivery | what the export writes back |
#:
#: The four kinds of a class are superclass, topic, notation group and stage
#: (`app/storage/symbolstammdaten.kind_of`). The class migration is kept after
#: the import, because transcripts written before it name the old classes.
#:
#: **"Exactly one stage" is a column, not a rule somebody has to keep.**
#: `symbols.stage_class_id` is `NOT NULL`: a symbol without a stage or with two
#: cannot be written down. That it names a *stage* — and that a membership never
#: does — is held by the database too: both foreign keys point at
#: `symbol_classes(id, axis)`, and the axis they carry is a column that can hold
#: one value only (`stage_axis = 'stufe'`, `class_axis = 'fach'`). A topic entered
#: as a stage is refused by SQLite, not first by Python — the kind of obstacle
#: step 7 names. What the database cannot say is "not a superclass" (a
#: superclass is on the axis `fach` like a topic); that is `judge_symbol()` in
#: `app/storage/symbol_forms.py`, at every write.
#:
#: **The card per language is a row, not a JSON object by language** — the other
#: way round than step 2 decided for the labels, and for a reason that did not
#: exist then: since order 49 these texts are *edited*. A change to the German
#: card is then one row that moved, and "exactly the expected change"
#: (`tests/integration/test_admin_setting.py`) can say so. The typed content, the
#: speech contract and the reason stand together or not at all (the `CHECK`): a
#: language can be delivered as a composed text alone, never as half a form.
#:
#: **The typed content is a JSON document, not columns.** Six forms have six
#: shapes; columns for all of them would be six tables of mostly `NULL`. What the
#: document may look like is decided by one function, at every write
#: (`judge_symbol()`), and the database keeps it as written — key order included,
#: because the order of the notes is content.
#:
#: **No `CHECK` on `explanation_kind`.** A closed set in a `CHECK` cannot be
#: altered (step 7 had to rebuild `solutions` for that), and since order 49 these
#: tables hold what the operator typed — they can no longer simply be dropped and
#: imported again. Which forms exist is decided by the code that composes them.
#:
#: **`position` everywhere** — of a class, of a symbol, of a membership, of the
#: stage inside the class list. The delivery is ordered (the five stages from low
#: to high, the topics by superclass, a symbol's classes as its package wrote
#: them), and the export (`python -m tools.datenbank symbol-catalog-export`) has to
#: write files that are equal to the delivery. An order that is not stored cannot
#: be given back.
#:
#: ## The two symbol tables are dropped, like in step 2 — for the last time
#:
#: Until this step they were filled by the import alone and could be restored
#: from `symbol-taxonomie/`; nothing in them was typed by anyone. The delivery of
#: order 53 has another shape (69 classes with a hierarchy, explanations in six
#: forms), so there is nothing to carry over: the catalog comes in with the
#: import (`python -m tools.datenbank symbol-catalog-import`), which is the next
#: command after this step. **A host on this step without that import does not
#: start** (`app/storage/symbol_catalog.demand_catalog()`), because module A
#: would pay for a vision run with an empty class list.
#:
#: Nothing else points at the two tables at this step, so the drop takes nothing
#: along; `_refuse_an_undeclared_rebuild()` asks the file itself.
#:
#: ## `subexercises.symbol_class_vocabulary` — which vocabulary a class list is in
#:
#: > **Besonders gefährlich:** `funktionen`, `geometrie` und `stochastik`
#: > existieren nun als Oberklassen weiter, obwohl ihre alten direkten
#: > Symbolzuordnungen abgelöst sind; eine Prüfung nur auf „ID existiert" würde
#: > die Migration überspringen.
#: >
#: > — `symbol-taxonomie/BERICHT-47.md`, handover to order 49, quoted
#:
#: Seventeen ids exist in both vocabularies, and five of them mean less in the
#: new one (`integralrechnung` lost the multiple integrals to another class). A
#: list cannot say by its content which vocabulary it is written in — so the row
#: says it. Every row that exists at this step is `1` (the 34 classes of order
#: 33); every row written afterwards gets the default, `2`. The import rewrites
#: the rows that say `1` through `migration-klassen.json` and sets them to `2`,
#: **exactly once**: a second import finds nothing to rewrite, and a row module A
#: wrote in the new vocabulary is never widened by a migration line that was not
#: meant for it.
#:
#: The step does not rewrite the lists itself: the lines are data of the
#: delivery, and a step's SQL never changes. `solutions` is not touched, and
#: neither is `runs` — a transcript says what was sent, in the vocabulary of its
#: day; the lines stay readable in `symbol_class_migration`.
#:
#: **Rewrites rows, like steps 8 and 9** — the same procedure: a copy of the file
#: first (`docs/betrieb.md` §11.1), then `python -m tools.datenbank migrieren`.
SCHRITT_10 = Migration(
    version=10,
    zweck=(
        "symbol catalog (order 49): classes with a hierarchy, memberships, explanations in "
        "six forms, writing order, class migration; the class vocabulary of a subexercise"
    ),
    anweisungen=(
        "DROP TABLE symbols",
        "DROP TABLE symbol_classes",
        # `art` is derived at the import, as since order 27: `stufe` from the axis,
        # else what the delivery says (`fach` or `notation`). A superclass is a
        # class of art `fach` without a parent; a topic is one with a parent.
        """
        CREATE TABLE symbol_classes (
            id          TEXT PRIMARY KEY,
            position    INTEGER NOT NULL UNIQUE,
            name        TEXT NOT NULL,
            axis        TEXT NOT NULL CHECK (axis IN ('fach', 'stufe')),
            art         TEXT NOT NULL CHECK (art IN ('fach', 'stufe', 'notation')),
            parent_id   TEXT REFERENCES symbol_classes(id),
            label       TEXT NOT NULL,
            description TEXT NOT NULL,
            CHECK ((axis = 'stufe') = (art = 'stufe')),
            CHECK (parent_id IS NULL OR art = 'fach'),
            UNIQUE (id, axis)
        )
        """,
        # `short_explanation` is the `explanation` of `symbole-v2.json`: the one or
        # two sentences the palette showed until order 49. The card supersedes it;
        # it stands here so that the export gives that file back as it came.
        # `edited_at` is `NULL` for a symbol as the import wrote it, and the time of
        # the last change in the console otherwise — what an import asks before it
        # overwrites anything.
        """
        CREATE TABLE symbols (
            id                 TEXT PRIMARY KEY,
            position           INTEGER NOT NULL UNIQUE,
            latex              TEXT NOT NULL,
            unicode            TEXT,
            "insert"           TEXT,
            stage_class_id     TEXT NOT NULL,
            stage_axis         TEXT NOT NULL DEFAULT 'stufe' CHECK (stage_axis = 'stufe'),
            stage_position     INTEGER NOT NULL,
            label              TEXT NOT NULL,
            short_explanation  TEXT NOT NULL,
            explanation_format TEXT NOT NULL,
            explanation_kind   TEXT NOT NULL,
            sources            TEXT NOT NULL,
            uncertain          INTEGER CHECK (uncertain IN (0, 1)),
            uncertain_reason   TEXT,
            edited_at          TEXT,
            FOREIGN KEY (stage_class_id, stage_axis) REFERENCES symbol_classes(id, axis)
        )
        """,
        """
        CREATE TABLE symbol_class_members (
            symbol_id  TEXT NOT NULL REFERENCES symbols(id),
            class_id   TEXT NOT NULL,
            class_axis TEXT NOT NULL DEFAULT 'fach' CHECK (class_axis = 'fach'),
            position   INTEGER NOT NULL,
            PRIMARY KEY (symbol_id, class_id),
            UNIQUE (symbol_id, position),
            FOREIGN KEY (class_id, class_axis) REFERENCES symbol_classes(id, axis)
        )
        """,
        "CREATE INDEX idx_symbol_class_members_class ON symbol_class_members(class_id)",
        """
        CREATE TABLE symbol_explanations (
            symbol_id     TEXT NOT NULL REFERENCES symbols(id),
            locale        TEXT NOT NULL,
            markdown      TEXT NOT NULL,
            format_reason TEXT,
            content       TEXT,
            speech        TEXT,
            PRIMARY KEY (symbol_id, locale),
            CHECK ((format_reason IS NULL) = (content IS NULL)
                   AND (content IS NULL) = (speech IS NULL))
        )
        """,
        """
        CREATE TABLE symbol_writing_order (
            symbol_id      TEXT PRIMARY KEY REFERENCES symbols(id),
            rank           INTEGER NOT NULL UNIQUE,
            priority_topic TEXT REFERENCES symbol_classes(id),
            notation_class TEXT REFERENCES symbol_classes(id),
            evidence_count INTEGER NOT NULL,
            CHECK ((priority_topic IS NULL) != (notation_class IS NULL))
        )
        """,
        """
        CREATE TABLE symbol_class_migration (
            old_class_id TEXT NOT NULL,
            old_position INTEGER NOT NULL,
            position     INTEGER NOT NULL,
            new_class_id TEXT NOT NULL REFERENCES symbol_classes(id),
            PRIMARY KEY (old_class_id, position),
            UNIQUE (old_class_id, new_class_id)
        )
        """,
        """
        CREATE TABLE symbol_catalog_meta (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """,
        # No closed set in the CHECK: a third vocabulary must not need a rebuild of
        # `subexercises`. Which numbers exist is decided by the import that reads them.
        "ALTER TABLE subexercises ADD COLUMN symbol_class_vocabulary INTEGER NOT NULL DEFAULT 2 "
        "CHECK (symbol_class_vocabulary >= 1)",
        "UPDATE subexercises SET symbol_class_vocabulary = 1",
    ),
)

#: The read-aloud voice comes from the agent — the two rows that held it go
#: (order 56c).
#:
#: > **Die Zeilen `tts.voice_id` und `tts.model_id` entfallen** (Migration, mit
#: > Sicherung vorher; ein einzelner Wert für alle Sprachen passt nicht zu „eine
#: > Stimme je Sprache“).
#: >
#: > — order 56c §1, quoted, not translated
#:
#: **Why a step, when `config` is configuration and not schema.** Every row so
#: far came into being through `konfiguration-anlegen`, and none ever left. A
#: row the code no longer knows cannot simply stay: `Konfiguration.verstoesse()`
#: reports it as "eine Einstellung, die niemand liest", and `python -m
#: tools.datenbank stand --strict` — the check `start.sh` runs — stops on that
#: finding. Taking a row out is a change to data the operator typed, so it
#: happens where such changes happen: in a numbered step, once, by the
#: operator's hand, and not as a side effect of a start.
#:
#: **Exactly these two keys, compared with `=`.** No pattern: `tts.max_characters`
#: stays, and so does every row an operator's table may carry besides. The
#: literals stand in the SQL and not in a constant, like the prefix of step 9 —
#: a step's SQL never changes, and the constants are gone.
#:
#: **What is lost, and the copy that keeps it.** The two values, if somebody set
#: them (`OPEN-LOOPS.md` names them as the way for Gate L). They are deleted,
#: not carried over: there is nowhere to carry one voice for all languages to.
#: Hence the same procedure as for steps 8 to 10 — **a copy of the file first**
#: (`docs/betrieb.md` §12.1), then `python -m tools.datenbank migrieren`; the
#: copy is what "mit Sicherung vorher" means. One statement, in one transaction
#: with `user_version`: a break-off leaves the file at step 10 with both rows.
#: No other row and no other table is touched;
#: `tests/storage/test_voice_rows_migration.py` compares every row before and
#: after.
#:
#: **The row that comes in their place is not written here.**
#: `tts.voice_refresh_seconds` comes into being the way every row does: through
#: `python -m tools.datenbank konfiguration-anlegen`, with the default of the
#: code — the next command after this step, and the host does not start without
#: it (`CLIENT_FLOW_ROWS`).
SCHRITT_11 = Migration(
    version=11,
    zweck=(
        "read-aloud voice from the agent (order 56c): the config rows tts.voice_id and "
        "tts.model_id go"
    ),
    anweisungen=("DELETE FROM config WHERE key = 'tts.voice_id' OR key = 'tts.model_id'",),
)

#: A fourth origin and the id of the sub-conversation (wave 1, order W1-02).
#:
#: ## Why `solutions` is rebuilt again
#:
#: The oracle runs as a sub-agent on the agent platform and hands its solution
#: back through `POST /save-solution`. Such a version was written neither by
#: module B (`solver`) nor by module C (`reconsult`), and no person typed it
#: (`curated`). `solutions.origin` carries a `CHECK` with exactly those three
#: values, and SQLite cannot alter a `CHECK` — so the table is built anew, by the
#: procedure step 7 introduced and for the same reason: a fourth origin instead
#: of a quiet lie.
#:
#: ## The new column
#:
#: `solutions.sub_conversation_id` — the id of the sub-conversation that saved
#: this version (the platform's own id of the oracle's run). It is what makes a
#: save **idempotent**: the platform repeats a request it got a 503 for, and a
#: second request with the same id and the same text must not become a second
#: version. It is also the one handle on the oracle's run the host can keep: the
#: platform does not show the sub-conversation itself.
#:
#: **It is there exactly when the origin is `agent`.** The `CHECK` says so in
#: both directions: an agent version without the id could not be told apart from
#: its own repetition, and an id on a version module B wrote would claim a
#: sub-conversation that never wrote it. Every row of this step is `solver`,
#: `reconsult` or `curated` and reads `NULL` — the condition holds for all of them
#: when the copy runs.
#:
#: ## Nothing else changes
#:
#: Same columns, same order of the copy (`ORDER BY rowid`), the copy names its
#: columns, the one index again. `rebuilds_referenced_table=True`, because
#: `runs.solution_id` points at this table: `migriere()` switches foreign keys off
#: before the transaction, demands an empty `foreign_key_check` before the commit
#: and switches them on again. `tests/storage/test_agent_origin_migration.py`
#: compares every row of every table before and after.
SCHRITT_12 = Migration(
    version=12,
    zweck=(
        "agent saves (order W1-02): solutions.origin accepts 'agent' and "
        "solutions.sub_conversation_id holds the id of the saving sub-conversation "
        "(table rebuilt)"
    ),
    rebuilds_referenced_table=True,
    anweisungen=(
        """
        CREATE TABLE solutions_rebuilt (
            id                  TEXT PRIMARY KEY,
            subexercise_id      TEXT NOT NULL REFERENCES subexercises(id) ON DELETE CASCADE,
            version             INTEGER NOT NULL,
            solution_md         TEXT NOT NULL,
            solution_json       TEXT,
            origin              TEXT NOT NULL
                                CHECK (origin IN ('solver', 'reconsult', 'curated', 'agent')),
            created_at          TEXT NOT NULL,
            sub_conversation_id TEXT,
            CHECK ((origin = 'agent') = (sub_conversation_id IS NOT NULL)),
            UNIQUE (subexercise_id, version)
        )
        """,
        """
        INSERT INTO solutions_rebuilt
            (id, subexercise_id, version, solution_md, solution_json, origin, created_at)
        SELECT id, subexercise_id, version, solution_md, solution_json, origin, created_at
        FROM solutions ORDER BY rowid
        """,
        "DROP TABLE solutions",
        "ALTER TABLE solutions_rebuilt RENAME TO solutions",
        "CREATE INDEX idx_solutions_subexercise ON solutions(subexercise_id)",
    ),
)

#: The two rows of the long poll go (the removal of modules B and C).
#:
#: `GET /get-solution/{subexerciseId}` held a request open while module B
#: solved, and `max_concurrent_long_polls` and
#: `max_concurrent_long_polls_per_user` bounded how many such requests were open
#: at once. The route reads the store now and answers at once; nothing reads the
#: two rows, and a row nobody reads is a finding of `stand`.
#:
#: **Exactly these two rows, nothing else.** No `CHECK` changes, no table is
#: built anew, no other row moves — an operator's value of any other row stays,
#: and so do the rows of modules B and C in `runs`, `solutions` and `prompts`:
#: old runs, their versions and the prompt versions they point at stay readable.
#: `solution_wait_seconds` and `long_poll_zuschlag_seconds` stay too: they are
#: the two parts of `voiceReplyWaitSeconds` (`app/storage/konfiguration.py`).
#: What is lost is the two values, if somebody set them; they bounded something
#: that is gone. One statement, in one transaction with `user_version`, like
#: step 11; `tests/storage/test_long_poll_rows_migration.py` compares every row
#: before and after.
SCHRITT_13 = Migration(
    version=13,
    zweck=(
        "modules B and C removed: the config rows max_concurrent_long_polls and "
        "max_concurrent_long_polls_per_user go"
    ),
    anweisungen=(
        "DELETE FROM config WHERE key = 'max_concurrent_long_polls' "
        "OR key = 'max_concurrent_long_polls_per_user'",
    ),
)

#: Alle Schritte in aufsteigender Reihenfolge.
MIGRATIONEN: tuple[Migration, ...] = (
    SCHRITT_1,
    SCHRITT_2,
    SCHRITT_3,
    SCHRITT_4,
    SCHRITT_5,
    SCHRITT_6,
    SCHRITT_7,
    SCHRITT_8,
    SCHRITT_9,
    SCHRITT_10,
    SCHRITT_11,
    SCHRITT_12,
    SCHRITT_13,
)

#: Der Stand, den dieser Code erwartet.
SCHEMA_VERSION: int = MIGRATIONEN[-1].version


#: Der Tabellenname am Anfang einer `CREATE TABLE`-Anweisung.
#:
#: Absichtlich streng: Nur der Kopf der Anweisung wird gelesen, und ein `CREATE
#: INDEX` faellt von selbst heraus. Was hier nicht passt, gilt als „legt keine
#: Tabelle an" — eine Migration, die eine Tabelle auf einem exotischen Weg
#: anlegte, waere damit ungeprueft, aber niemals falsch geprueft.
_CREATE_TABLE = re.compile(
    r"^\s*CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[\"\'`\[]?(?P<name>\w+)",
    re.IGNORECASE,
)

#: `DROP TABLE x` and `ALTER TABLE x RENAME TO y` — as strict as the pattern
#: above, and for the same reason: what does not match is left unread, never
#: read wrongly. `RENAME COLUMN` does not match: after `RENAME` comes `TO`.
_DROP_TABLE = re.compile(
    r"^\s*DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?[\"\'`\[]?(?P<name>\w+)", re.IGNORECASE
)
_RENAME_TABLE = re.compile(
    r"^\s*ALTER\s+TABLE\s+[\"\'`\[]?(?P<old>\w+)[\"\'`\]]?\s+RENAME\s+TO\s+"
    r"[\"\'`\[]?(?P<new>\w+)",
    re.IGNORECASE,
)


def tabellen_der_schritte(migrationen: Sequence[Migration]) -> tuple[str, ...]:
    """Die Tabellen, die die genannten Schritte anlegen — **aus ihrem SQL gelesen**.

    Abgelesen und nicht danebengeschrieben: Eine zweite, von Hand gefuehrte
    Namensliste waere dieselbe doppelte Wahrheit, gegen die dieses Modul
    ueberhaupt gebaut ist. Sie stimmte bis zur ersten Aenderung, und danach
    pruefte der Startcheck gegen ein Schema, das es nicht mehr gibt.
    """
    namen: list[str] = []
    for schritt in migrationen:
        for anweisung in schritt.anweisungen:
            treffer = _CREATE_TABLE.match(anweisung)
            if treffer is not None:
                namen.append(treffer.group("name"))
                continue
            # Since step 7 a table can be built under one name and end under
            # another. Read as written, `solutions_rebuilt` would be a table the
            # start check expects — and misses on every migrated database.
            umbenannt = _RENAME_TABLE.match(anweisung)
            if umbenannt is not None:
                namen = [
                    umbenannt.group("new") if name == umbenannt.group("old") else name
                    for name in namen
                ]
                continue
            entfernt = _DROP_TABLE.match(anweisung)
            if entfernt is not None and entfernt.group("name") in namen:
                namen.remove(entfernt.group("name"))
    return tuple(namen)


def dropped_tables(schritt: Migration) -> tuple[str, ...]:
    """The tables a step drops — read from its SQL, like the names above."""
    return tuple(
        treffer.group("name")
        for treffer in (_DROP_TABLE.match(anweisung) for anweisung in schritt.anweisungen)
        if treffer is not None
    )


def referenced_tables(verbindung: sqlite3.Connection) -> dict[str, list[str]]:
    """`parent table -> the tables whose foreign keys point at it`, from the file.

    Asked of the database and not of the migration list: what a `DROP` would
    take along is decided by the foreign keys that **stand in this file**.
    """
    found: dict[str, list[str]] = {}
    tables = [
        str(zeile[0])
        for zeile in verbindung.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        )
    ]
    for table in tables:
        # A pragma takes no parameter binding; the name comes from sqlite_master.
        for key in verbindung.execute(f'PRAGMA foreign_key_list("{table}")'):
            # Column 2 is the parent table — by position, so that the function
            # does not depend on the row factory of whoever opened the file.
            found.setdefault(str(key[2]), []).append(table)
    return found


class ForeignKeyViolationError(DatenbankVersionError):
    """`PRAGMA foreign_key_check` reported rows after a rebuild. Nothing was kept."""


def lies_version(verbindung: sqlite3.Connection) -> int:
    zeile = verbindung.execute("PRAGMA user_version").fetchone()
    return int(zeile[0])


def fehlende_tabellen(
    verbindung: sqlite3.Connection,
    *,
    stand: int,
    migrationen: Sequence[Migration] = MIGRATIONEN,
) -> list[str]:
    """Welche der bis `stand` angelegten Tabellen in der Datei fehlen.

    Die Gegenfrage zu `lies_version()`: Die Zahl sagt, was die Datei
    **behauptet**; diese Liste sagt, was sie **hat**. Leer heisst, dass beides
    zusammenpasst.
    """
    erwartet = tabellen_der_schritte(
        [schritt for schritt in migrationen if schritt.version <= stand]
    )
    if not erwartet:
        return []
    vorhanden = {
        str(zeile[0])
        for zeile in verbindung.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    return [name for name in erwartet if name not in vorhanden]


def fremde_datei_meldung(stand: int, fehlend: Sequence[str]) -> str:
    """Die eine Meldung fuer die Lage aus W-1 — und sie sagt, was zu tun ist.

    Als Text und nicht als Ausnahme, weil `tools/datenbank stand` denselben
    Wortlaut **meldet**, ohne zu werfen: Zwei Formulierungen fuer dieselbe Lage
    waeren zwei Erklaerungen, von denen eine irgendwann veraltet.
    """
    return (
        f"Die Datenbank meldet Version {stand}, traegt das zugehoerige Schema aber "
        f"nicht: {len(fehlend)} erwartete Tabelle(n) fehlen ({', '.join(fehlend)}). "
        f"PRAGMA user_version ist ein freies Feld, das viele Werkzeuge fuer ihre "
        f"eigene Zaehlung benutzen — die Datei stammt vermutlich aus einem anderen "
        f"Projekt. Migrieren hilft nicht, denn die Nummer sagt bereits 'fertig'. "
        f"Entweder TIH_DB_PATH auf eine andere Datei richten oder diese entfernen "
        f"und neu anlegen mit: python -m tools.datenbank init"
    )


def pruefe_version(
    datenbank: Datenbank,
    *,
    erwartet: int = SCHEMA_VERSION,
    migrationen: Sequence[Migration] = MIGRATIONEN,
) -> int:
    """Liefert den Stand oder bricht laut ab. Migriert **nicht**.

    Das ist die Pruefung, die der Host beim Start benutzt: Er faehrt auf einer
    passenden Datenbank hoch und sonst gar nicht. „Passend" heisst seit dem
    Host-Review 27 zweierlei — die **Zahl** stimmt und die **Tabellen** stehen
    da. Ein Host, der meldet zu schreiben und nichts schreibt, ist schlimmer als
    einer, der gar nicht startet.
    """
    stand = lies_version(datenbank.verbindung)
    if stand == erwartet:
        fehlend = fehlende_tabellen(
            datenbank.verbindung, stand=stand, migrationen=migrationen
        )
        if fehlend:
            raise DatenbankVersionError(fremde_datei_meldung(stand, fehlend))
        return stand
    if stand > erwartet:
        raise DatenbankVersionError(
            f"Die Datenbank steht auf Version {stand}, dieser Code kennt "
            f"{erwartet}. Sie stammt aus einer neueren Fassung; ein Rueckbau "
            f"wuerde Daten verwerfen. Es wird nicht migriert."
        )
    raise DatenbankVersionError(
        f"Die Datenbank steht auf Version {stand}, erwartet ist {erwartet}. "
        f"Fehlende Schritte: "
        f"{', '.join(str(schritt.version) for schritt in offene_schritte(stand, erwartet))}. "
        f"Migrieren mit: python -m tools.datenbank migrieren"
    )


def offene_schritte(
    stand: int, ziel: int = SCHEMA_VERSION, migrationen: Sequence[Migration] = MIGRATIONEN
) -> list[Migration]:
    """Alle Schritte, die zwischen `stand` und `ziel` liegen."""
    return [schritt for schritt in migrationen if stand < schritt.version <= ziel]


def migriere(
    datenbank: Datenbank, *, migrationen: Sequence[Migration] = MIGRATIONEN
) -> list[Migration]:
    """Zieht die Datenbank auf den Stand des Codes und meldet, was lief.

    Jeder Schritt laeuft in **einer** Transaktion zusammen mit dem Hochsetzen von
    `user_version`. Ein Abbruch mitten in einem Schritt hinterlaesst deshalb
    keine halb angelegte Tabelle mit einer Versionsnummer, die etwas anderes
    behauptet.
    """
    if not migrationen:
        raise DatenbankVersionError("Es gibt keine Migrationen; das kann nicht stimmen.")

    ziel = migrationen[-1].version
    stand = lies_version(datenbank.verbindung)
    if stand > ziel:
        raise DatenbankVersionError(
            f"Die Datenbank steht auf Version {stand}, hoechste bekannte Migration "
            f"ist {ziel}. Ein Rueckbau wuerde Daten verwerfen."
        )

    # Dieselbe Pruefung wie beim Start, und aus demselben Grund: Ohne sie ist
    # dieser Befehl gegen eine fremde Datei mit passender Nummer eine Sackgasse.
    # Er meldete "Schema bereits auf Version 1" und liesse den Betreiber mit
    # einer Datei zurueck, die der Host gleich darauf annimmt und nie fuellt.
    fehlend = fehlende_tabellen(datenbank.verbindung, stand=stand, migrationen=migrationen)
    if fehlend:
        raise DatenbankVersionError(fremde_datei_meldung(stand, fehlend))

    gelaufen: list[Migration] = []
    for schritt in offene_schritte(stand, ziel, migrationen):
        _refuse_an_undeclared_rebuild(datenbank.verbindung, schritt)
        if schritt.rebuilds_referenced_table:
            _run_rebuild(datenbank, schritt)
        else:
            with datenbank.transaktion() as verbindung:
                _run_statements(verbindung, schritt)
        gelaufen.append(schritt)
    return gelaufen


def _run_statements(verbindung: sqlite3.Connection, schritt: Migration) -> None:
    for anweisung in schritt.anweisungen:
        verbindung.execute(anweisung)
    # `user_version` nimmt keine Parameterbindung entgegen — es ist ein
    # Pragma und kein Ausdruck. Die Zahl kommt aus dieser Datei und nie
    # von aussen, deshalb ist die Formatierung hier unbedenklich.
    verbindung.execute(f"PRAGMA user_version = {int(schritt.version)}")


def _refuse_an_undeclared_rebuild(verbindung: sqlite3.Connection, schritt: Migration) -> None:
    """**The guard of the migration path** (order 46 §2.4).

    The migration runs through `migrieren`, not through the console — outside
    the exception set of the admin realm, so nothing there watches it. What
    watches it is this: a step that drops a table **other tables point at** and
    does not declare it (`rebuilds_referenced_table`) does not run. Undeclared,
    it would run with foreign keys on, and the `DROP` would null or cascade
    every row that points at the table — silently.

    Asked of the file before every step, because an earlier step of the same
    call may have created the reference.
    """
    if schritt.rebuilds_referenced_table:
        return
    pointed_at = referenced_tables(verbindung)
    undeclared = {
        table: pointed_at[table] for table in dropped_tables(schritt) if table in pointed_at
    }
    if undeclared:
        raise DatenbankVersionError(
            f"Migration {schritt.version} drops tables other tables point at: {undeclared}. "
            f"With foreign keys on, DROP TABLE deletes its rows first and every ON DELETE "
            f"action fires — anchors are nulled, rows cascade away, and nothing fails. "
            f"Declare the step with rebuilds_referenced_table=True."
        )


def _set_foreign_keys(verbindung: sqlite3.Connection, *, on: bool) -> None:
    """Switches foreign key enforcement — **and checks that the switch took**.

    Inside a transaction the pragma is a no-op, and SQLite does not report it.
    An unchecked `OFF` that did nothing is the exact failure this exists
    against, so the value is read back.
    """
    verbindung.execute(f"PRAGMA foreign_keys = {'ON' if on else 'OFF'}")
    took = int(verbindung.execute("PRAGMA foreign_keys").fetchone()[0])
    if took != int(on):
        raise DatenbankVersionError(
            f"PRAGMA foreign_keys = {'ON' if on else 'OFF'} had no effect (it reads {took}). "
            f"The pragma is a no-op inside a transaction; nothing was migrated."
        )


def _run_rebuild(datenbank: Datenbank, schritt: Migration) -> None:
    """One step that rebuilds a referenced table — foreign keys off, check, on.

    The order is the one of the SQLite documentation, and each part carries:

    1. **off, before the transaction** — and read back (`_set_foreign_keys`);
    2. the statements and `user_version`, in **one** transaction;
    3. **`foreign_key_check` inside it**: a row is a broken reference, and the
       step is rolled back as a whole. Enforced here and not recommended in a
       manual (order 46, criterion 2);
    4. **on again, whatever happened** — a connection left with foreign keys off
       would let every later writer of this process plant orphans.
    """
    verbindung = datenbank.verbindung
    _set_foreign_keys(verbindung, on=False)
    try:
        with datenbank.transaktion() as innen:
            _run_statements(innen, schritt)
            _demand_clean_foreign_keys(innen, schritt)
    finally:
        _set_foreign_keys(verbindung, on=True)


def _demand_clean_foreign_keys(verbindung: sqlite3.Connection, schritt: Migration) -> None:
    """`PRAGMA foreign_key_check` must be empty — raised **inside** the transaction,
    so that the rollback takes the rebuild with it.

    It names tables and a count, never a row: a `solutions` row is a solution.
    """
    broken = verbindung.execute("PRAGMA foreign_key_check").fetchall()
    if broken:
        tables = sorted({str(zeile[0]) for zeile in broken})
        raise ForeignKeyViolationError(
            f"Migration {schritt.version}: PRAGMA foreign_key_check reports {len(broken)} "
            f"broken reference(s) in {tables}. The step was rolled back; the database "
            f"stands where it stood. Inspect with: PRAGMA foreign_key_check"
        )
