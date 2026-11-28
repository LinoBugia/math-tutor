"""Grundsatz K, zweiter Teil: Zahlen als Zeilen, mit geprueftem Wertebereich.

## Der Preis und wie er bezahlt wird

Eine Zahl in der Datenbank ist nicht mehr durch einen Test gedeckt, der beim
Commit laeuft (Redesign §3a.1). Bezahlt wird das mit einer Pruefung **beim
Lesen**: Jede Zeile traegt `value_type`, `min` und `max`, und ein Wert ausserhalb
fuehrt zu `KonfigurationsError` — nie zu einem stillen Ersatzwert.

## Drei Ebenen, damit die Pruefung nicht mitverstellbar ist

Die naheliegende Fassung — „`min` und `max` stehen in der Zeile, fertig" — hat
ein Loch: Wer die Zahl verstellen darf, darf auch ihre Grenzen verstellen. Ein
`max` von 100000 auf `oracle.timeout_seconds` ist dann eine Zeile Arbeit, und
die Zusicherung ist weg.

Deshalb pruefen drei Ebenen gegeneinander:

1. **Der Bestand** (`ZEILEN`, hier im Code): welche Schluessel es gibt, welchen
   Typ sie haben und in welchem **aeusseren** Bereich sie ueberhaupt liegen
   duerfen. Das ist die Zusicherung, die ein Commit deckt.
2. **Die Zeile** (`min`/`max` in der Tabelle): darf den aeusseren Bereich
   **verengen**, niemals erweitern. So kann ein Betrieb strenger sein als der
   Code, ohne dass jemand ihn lockerer machen kann.
3. **Der Wert**: liegt in dem, was 1 und 2 uebrig lassen.

Ein unbekannter Schluessel in der Tabelle ist ebenfalls ein Fehler und keine
Freiheit: Er waere eine Einstellung, die niemand liest, und damit eine
Erwartung, die niemand erfuellt.

## Was hier ausdruecklich **nicht** steht

`TOOL_FENSTER_SECONDS` (300 s). Der Wert gehoert ElevenLabs; ihn verstellbar zu
machen hiesse, eine Tatsache zur Meinung zu erklaeren (Bericht 25a §14.1).

`max_provider_runs_per_session`. Die Oracle-Sitzung faellt mit Redesign §9.1
weg; eine Zeile fuer einen Deckel, der gerade abgeschafft wird, waere Pflege
ohne Zweck. An ihre Stelle treten `max_provider_runs_per_user_window` und die
unveraenderte globale Notbremse (V-4, siehe unten).
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from types import MappingProxyType
from typing import Final

from app.storage.datenbank import Datenbank


class KonfigurationsError(RuntimeError):
    """Eine Konfigurationszeile ist unbrauchbar.

    Laut und ohne Ersatzverhalten: Konfigurierbarkeit ohne Validierung ist nur
    eine bequemere Art, das System kaputtzumachen (Redesign §3a.1).
    """


@dataclass(frozen=True)
class Zeilenbestand:
    """Was der Code ueber eine Konfigurationszeile zusichert.

    `minimum`/`maximum` sind der **aeussere** Bereich. Bei `value_type = "str"`
    sind es Laengen in Zeichen — bei einer Aufzaehlung gibt es sie nicht, weil
    zwei Namen keine Ordnung haben und in einem Intervall nichts Pruefbares
    stuende.
    """

    key: str
    value_type: str
    vorgabe: str
    minimum: float | None
    maximum: float | None
    zweck: str
    #: Zusaetzliches Formmuster fuer `str`-Zeilen, geprueft beim Lesen.
    #:
    #: Es gibt Werte, deren Wertebereich weder eine Laenge noch eine Aufzaehlung
    #: ist. Die Fallback-Sprache ist der Fall, wegen dem das hier steht: Eine
    #: Aufzaehlung `enum:de|en` waere eine **Sprachliste im Code** und damit
    #: genau die Codeaenderung, die Auftrag 34 abschafft; eine blosse Laenge
    #: liesse `xx-YY-ZZ` durch. Ein Muster ist der Mittelweg — es sagt, wie eine
    #: Sprachkennung **aussieht**, ohne zu sagen, welche es gibt.
    muster: str | None = None

    @property
    def ist_aufzaehlung(self) -> bool:
        return self.value_type.startswith("enum:")

    @property
    def vokabular(self) -> tuple[str, ...]:
        if not self.ist_aufzaehlung:
            return ()
        return tuple(self.value_type.removeprefix("enum:").split("|"))


#: Zeitschichten. Die Zahlen stehen in einer **Ordnung**; sie wird beim Lesen
#: geprueft (`app/oracle/zeitschichten.py`), nicht nur beim Start mit Vorgaben.
_ZEIT: Final = (
    Zeilenbestand(
        key="oracle.timeout_seconds",
        value_type="float",
        vorgabe="75",
        minimum=0.001,
        maximum=300.0,
        zweck="Zeitgrenze EINES Providerlaufs.",
    ),
    Zeilenbestand(
        key="max_provider_attempts",
        value_type="int",
        vorgabe="2",
        minimum=1,
        maximum=5,
        zweck=(
            "Versuche je Anwendungsfall. Geht unmittelbar in die Kosten: "
            "jeder Versuch wird bezahlt."
        ),
    ),
    Zeilenbestand(
        key="request_timeout_seconds",
        value_type="float",
        vorgabe="180",
        minimum=0.001,
        maximum=300.0,
        zweck="Hostweite Zeitgrenze je Request.",
    ),
    # The two rows of `voiceReplyWaitSeconds`. Until modules B and C were
    # removed they were the wait of rule Z — how long `get-solution` held a
    # request open for module B's solve — and the allowance of that long poll,
    # and the field of the token answer was their sum. The long poll went; the
    # sum stays the field's value, and the rows keep their names and defaults:
    # they stand in every database, and a new key would need a migration that
    # carries the old value. The purpose says what they mean now.
    Zeilenbestand(
        key="solution_wait_seconds",
        value_type="float",
        vorgabe="240",
        minimum=0.001,
        maximum=300.0,
        zweck=(
            "How long the client waits in the voice mode for the tutor's reply: the "
            "first part of voiceReplyWaitSeconds."
        ),
    ),
    Zeilenbestand(
        key="long_poll_zuschlag_seconds",
        value_type="float",
        vorgabe="15",
        minimum=0.001,
        maximum=60.0,
        zweck=(
            "How long the client waits in the voice mode for the tutor's reply: the "
            "second part of voiceReplyWaitSeconds, added to solution_wait_seconds."
        ),
    ),
    # Auftrag 29: die Zahl, nach der Lino den Stalling-Zweig konfiguriert.
    #
    # Sie steht in der Tabelle und nicht im Code, weil genau sie sich am Verhalten
    # des Gespraechs bemerkbar macht (Grundsatz K): Zu klein erzeugt eine
    # Aufrufschleife und Kosten, zu gross eine Pause, in der ein Gespraech kippt.
    # Wer sie tunt, tunt den Tutor — und soll dafuer keinen Code anfassen muessen.
    #
    # Since modules B and C were removed `pending` means that nothing is
    # stored yet; the number tells the agent when asking again makes sense. The
    # route reads the row at every request that answers `pending`.
    Zeilenbestand(
        key="solution_retry_after_seconds",
        value_type="float",
        vorgabe="5",
        minimum=0.1,
        maximum=60.0,
        zweck=(
            "How long the agent waits after a pending answer (nothing stored yet) "
            "before it calls get_solution again."
        ),
    ),
)

#: Providerzweig und Modell. Der eine Schalter, der Geld kostet.
_PROVIDER: Final = (
    Zeilenbestand(
        key="oracle.branch",
        value_type="enum:replay|anthropic",
        vorgabe="replay",
        minimum=None,
        maximum=None,
        zweck=(
            "replay = offline, $0. anthropic = echter Transport, KOSTET GELD. "
            "Der einzige Schalter dieser Tabelle, der Ausgaben ausloest."
        ),
    ),
    Zeilenbestand(
        key="oracle.model",
        value_type="str",
        vorgabe="",
        minimum=0,
        maximum=100,
        zweck=(
            "Exakte Modell-ID, niemals ein latest-Alias. Leer ist nur zulaessig, "
            "solange oracle.branch = replay ist."
        ),
    ),
)

#: Symbol-Stammdaten. Die eine Zeile, die Auftrag 34 hinzufuegt.
#:
#: **Der Wert wird nicht hier gepflegt, sondern vom Import geschrieben.** Die
#: Lieferung in `symbol-taxonomie/` deklariert im Kopf beider Dateien
#: `fallback_locale`; der Import (since order 49: `symbol_catalog.import_catalog()`)
#: uebernimmt genau diese Angabe. Damit gibt es
#: **eine** Quelle (die Lieferung) und **eine** Kopie mit benanntem Besitzer (der
#: Import) — und der Leser nimmt seinen Rueckfall von hier statt aus einer
#: Konstante im Modul (Auftrag 34 §4.3).
#:
#: Der Vorgabewert `de` steht hier als Anfangswert einer frischen Datenbank, die
#: noch keinen Import gesehen hat. Er ist **keine** Zusicherung ueber die
#: Produktsprache: Sobald ein Import laeuft, gilt, was die Lieferung deklariert.
#:
#: **Two rows more since order 49 §2 — the palette's own settings.**
#:
#: `symbols.base_symbols` is the category that is visible in every task,
#: whatever its classes and stage (decision of 2026-10-02 §2). Its default is
#: the start stock that decision names, word for word; after that it is data,
#: and Lino adds `mal-punkt` or `bruch` without anyone touching code. A list
#: with commas like `upload.media_types`; **empty is allowed** and means "no
#: such category". The pattern says what an id looks like. What it cannot say —
#: that every id is a symbol of the catalog, that none stands twice, that there
#: are at most `MAX_BASE_SYMBOLS` — is asked wherever the row is read
#: (`app/storage/symbol_catalog.base_symbols`), and before the console writes
#: it. The length frame of 800 characters holds 24 ids of the longest kind the
#: catalog has (30 characters) with their commas, and it stays **below** the
#: transport's bound for a configuration value (`app/admin/router.py`, 1 000):
#: a value over the frame is refused by the row's own check, in its words, and
#: not by the request model in front of it.
#:
#: `symbols.stage_rule` says how the stage of a task selects among the symbols
#: of its classes: `cumulative` — the stage and every lower one (the decision's
#: choice: 361 of 421 measured tasks are covered completely, against 37) — or
#: `exact`. The client reads it from `GET /api/symbol-catalog` instead of
#: building it in. English values, like every value on the wire; the order's
#: text says `kumulativ` and `exakt`.
BASE_SYMBOLS_DEFAULT: Final = (
    "plus,minus,gleich,kleiner,groesser,klammer-rund,doppelpunkt-geteilt,unbekannte-x"
)

#: The most base symbols the row may name — the outer frame, in the code.
#:
#: > höchstens eine Obergrenze (Vorschlag 24)  — order 49 §2, quoted
#:
#: A category that is visible in *every* task stops being a category of basic
#: signs when it holds a large part of the palette. Twenty-four is three rows
#: of eight. It stands here and not in `app/storage/symbol_catalog.py`, which
#: checks it, because the row's own description names it — one number, one place.
MAX_BASE_SYMBOLS: Final = 24

_SYMBOLE: Final = (
    Zeilenbestand(
        key="symbols.fallback_locale",
        value_type="str",
        vorgabe="de",
        minimum=2,
        maximum=5,
        muster=r"^[a-z]{2}(-[A-Z]{2})?$",
        zweck=(
            "Sprache, in die die Symboltexte zurueckfallen und die vollstaendig "
            "sein muss. Wird vom Symbolimport aus der Lieferung uebernommen."
        ),
    ),
    Zeilenbestand(
        key="symbols.base_symbols",
        value_type="str",
        vorgabe=BASE_SYMBOLS_DEFAULT,
        minimum=0,
        maximum=800,
        muster=r"^([a-z0-9]+(-[a-z0-9]+)*(,[a-z0-9]+(-[a-z0-9]+)*)*)?$",
        zweck=(
            "The symbols shown in every task, whatever its classes and stage: symbol "
            "ids, separated by commas. Only ids of the catalog, each once, at most "
            f"{MAX_BASE_SYMBOLS}."
        ),
    ),
    Zeilenbestand(
        key="symbols.stage_rule",
        value_type="enum:cumulative|exact",
        vorgabe="cumulative",
        minimum=None,
        maximum=None,
        zweck=(
            "cumulative = a task highlights the symbols of its stage and of every lower "
            "one. exact = only those of its own stage. The order of the stages is the "
            "catalog's."
        ),
    ),
)

#: The rows of the symbol palette (order 49 §2) — **read per request, demanded at
#: start**, for the reason `CLIENT_FLOW_ROWS` gives below: a row read only per
#: request lets a database without `konfiguration-anlegen` start, and the first
#: request fails instead of the start.
PALETTE_ROWS: Final[tuple[str, ...]] = ("symbols.base_symbols", "symbols.stage_rule")

#: Kostendeckel — **V-4, mit Auftrag 27 entschieden**.
#:
#: Bis hierher zaehlte der Deckel je Oracle-Sitzung. Die gibt es nach Redesign
#: §9.1 nicht mehr, also zaehlt er je **Nutzer und Zeitfenster** plus global je
#: Zeitfenster. Solange `users` leer ist, greift der globale Deckel allein.
#:
#: **40 runs per user and hour.** The number was reckoned for modules A, B and
#: C together: one capture (A, up to 2 attempts), three to five subexercises
#: solved lazily (B, up to 2 attempts per solve, so 6 to 10) and about 25
#: follow-up questions (C), about 35 in all. Since modules B and C were removed
#: the cap counts module A alone. The default stays 40 by decision: it leaves room
#: for about 20 captures of up to two attempts in one hour, and a mechanism that
#: kept its number is one less thing to re-check after the cut.
#:
#: **200 Laeufe je Stunde global**, unveraendert. Der Wert hat seine Bedeutung
#: nicht gewechselt: Er ist die Notbremse gegen ein entgleistes Ganzes, nicht die
#: Kapazitaetsplanung. Mit 40 je Nutzer saettigen ihn fuenf gleichzeitige
#: Vielnutzer — beabsichtigt, denn dieser Host bedient vorerst einen Lernenden.
#: Steigt die Nutzerzahl, ist es eine Zeile.
#:
#: **3600 s Fenster**, unveraendert. Eine Stunde entspricht einer Lerneinheit und
#: rollt oft genug, dass ein erreichter Deckel keine Tagessperre ist.
_KOSTEN: Final = (
    Zeilenbestand(
        key="max_provider_runs_per_user_window",
        value_type="int",
        vorgabe="40",
        minimum=1,
        maximum=1000,
        zweck="Paid provider runs of module A per user and time window (V-4).",
    ),
    Zeilenbestand(
        key="max_provider_runs_per_window",
        value_type="int",
        vorgabe="200",
        minimum=1,
        maximum=100000,
        zweck="Emergency brake over all users: paid provider runs of module A per time window.",
    ),
    Zeilenbestand(
        key="provider_run_window_seconds",
        value_type="float",
        vorgabe="3600",
        minimum=60.0,
        maximum=86400.0,
        zweck="Laenge des Zeitfensters beider Kostendeckel.",
    ),
)

#: Ratengrenzen. Redesign §3a nennt sie ausdruecklich als `config`-Zeilen.
_RATE: Final = (
    Zeilenbestand(
        key="rate_limit_window_seconds",
        value_type="float",
        vorgabe="60",
        minimum=1.0,
        maximum=3600.0,
        zweck="Laenge des Zaehlfensters der Ratengrenze.",
    ),
    Zeilenbestand(
        key="rate_limit_global_requests",
        value_type="int",
        vorgabe="600",
        minimum=1,
        maximum=100000,
        zweck="Begonnene Anfragen je Fenster ueber alle Oracle-Routen.",
    ),
    Zeilenbestand(
        key="rate_limit_user_requests",
        value_type="int",
        vorgabe="60",
        minimum=1,
        maximum=10000,
        # Der Name sagt „Nutzer", der Zaehler schluesselt seit Auftrag 29 auf den
        # **Pfadparameter** — die Teilaufgabe bei `GET /get-solution/{…}`, das
        # Blatt bei `GET /api/exercises/{…}` (`middleware.py:Pfadmuster`). Bis
        # dahin war es `?oracleSessionId=`, und den Parameter schickte seit
        # Auftrag 28 niemand mehr: Der Zaehler zaehlte nichts.
        #
        # **Warum der Name trotzdem steht.** Ihn zu aendern ist eine Aenderung an
        # Daten, die Lino verwaltet (Grundsatz K): Die Zeile liegt in jeder
        # bestehenden Datenbank, und ein neuer Schluessel braucht eine Migration,
        # die den alten Wert mitnimmt. Der `zweck` sagt deshalb, was wirklich
        # passiert; ein Betreiber, der `tools.datenbank konfiguration` liest,
        # soll nicht den Namen glauben muessen.
        zweck=(
            "Begonnene Anfragen je Fenster und adressierter Ressource "
            "(Schluessel: der Pfadparameter, trotz des Namens der Zeile)."
        ),
    ),
    # `max_concurrent_long_polls` and `max_concurrent_long_polls_per_user`
    # stood here until modules B and C were removed: they bounded the open long
    # polls of `get-solution`. Migration step 13 deletes them from a database.
)

#: Der Eingang von Modul A — eine Datei (Auftrag 28 §3).
#:
#: **Die Zahlen im Code sind der aeussere Rahmen, die Zeile darf nur verengen.**
#: Der Rahmen ist keine Meinung: Er steht in der Primaerquelle der Messages API,
#: nachgeprueft am 2026-09-06
#: (`https://platform.claude.com/docs/en/build-with-claude/pdf-support`):
#:
#: | Grenze | Quelle |
#: |---|---|
#: | 32 MB Anfragegroesse | „Maximum request size 32 MB" |
#: | 100 Seiten | „Maximum pages per request 600 (100 when the request's |
#: |  | context window is under 1M tokens)" |
#:
#: Der Host nimmt die **100**, nicht die 600: Das 1M-Kontextfenster ist kein
#: Zustand, den dieser Host kennt oder anfordert, und eine Grenze, die von einer
#: nicht gepruefen Annahme abhaengt, ist keine.
#:
#: **32 MB gelten fuer die ganze Anfrage, nicht fuer die Datei** („Both limits
#: are on the entire request payload"). Deshalb ist der Vorgabewert der Zeile
#: deutlich kleiner: Systemprompt, Klassenblock und die base64-Kodierung (rund
#: ein Drittel Aufschlag) liegen zusaetzlich in derselben Anfrage. 8 MB Datei
#: ergeben rund 11 MB base64 und lassen reichlich Luft; wer mehr braucht, hebt
#: die Zeile an — bis zum Rahmen und nicht darueber.
_EINGANG: Final = (
    Zeilenbestand(
        key="upload.max_file_bytes",
        value_type="int",
        vorgabe=str(8 * 1024 * 1024),
        minimum=1024,
        maximum=32 * 1024 * 1024,
        zweck=(
            "Groesste angenommene Datei in Bytes. Aeusserer Rahmen: 32 MB "
            "Anfragegroesse der Messages API — und die Anfrage traegt mehr als "
            "die Datei."
        ),
    ),
    Zeilenbestand(
        key="upload.max_pdf_pages",
        value_type="int",
        vorgabe="20",
        minimum=1,
        maximum=100,
        zweck=(
            "Groesste angenommene Seitenzahl eines PDF. Aeusserer Rahmen: 100 "
            "Seiten je Anfrage unterhalb des 1M-Kontextfensters."
        ),
    ),
    Zeilenbestand(
        key="upload.media_types",
        value_type="str",
        vorgabe="application/pdf,image/jpeg,image/png,image/webp",
        minimum=3,
        maximum=200,
        muster=r"^[a-z]+/[a-z0-9.+-]+(,[a-z]+/[a-z0-9.+-]+)*$",
        zweck=(
            "Zugelassene Medientypen, mit Komma getrennt. Nur eine Teilmenge "
            "des Rahmens in app/oracle/aufgabe/datei.py ist zulaessig; die "
            "Zeile darf verengen, nie erweitern."
        ),
    ),
)

#: Die Aufgabenliste des Client-Realms — `GET /api/exercise-list` (Auftrag 37 §2.3).
#:
#: **Eine unbegrenzte Liste ist ein Erschoepfungshebel**, und sie wird mit der
#: Zeit von selbst gross: Jedes hochgeladene Blatt bleibt eine Zeile. Die
#: Obergrenze ist deshalb keine Bequemlichkeit, sondern Teil der Route — und sie
#: steht hier und nicht im Code, weil sie am Verhalten spuerbar ist (Grundsatz K).
#:
#: **50 als Vorgabe.** Beim Testen will man das Blatt, an dem man gerade war;
#: das steht oben, weil die Liste die juengste Aufgabe zuerst nennt. Fuenfzig
#: Eintraege sind mehr, als ein Mensch in einer Testrunde anlegt, und wenig
#: genug, dass die Antwort klein bleibt.
#:
#: **200 als aeusserer Rahmen** (`MAX_AUFGABENLISTE`). Ein Eintrag traegt
#: Kennung, Dateiname (bis 200 Zeichen), Zeitstempel und eine Zahl — rund 300
#: Bytes. 200 Eintraege sind damit rund 60 KB, und eine Auswahlliste mit mehr
#: Eintraegen waehlt niemand mehr durch.
#:
#: Dieselbe Zahl bindet das Antwortmodell in `app/oracle/aufgabe/contracts.py`,
#: und sie steht **hier** und nicht dort, aus demselben Grund wie
#: `MAX_AMBIGUITY` in `app/storage/inhalte.py` (Auftrag 29a §3): `app/storage`
#: darf `app/oracle` nicht importieren, also laeuft die Abhaengigkeit von hier
#: nach dort — und der Vertrag holt sich eine **Zahl**, nicht den Bestand.
MAX_AUFGABENLISTE: Final = 200

_LISTE: Final = (
    Zeilenbestand(
        key="exercise_list.max_entries",
        value_type="int",
        vorgabe="50",
        minimum=1,
        maximum=MAX_AUFGABENLISTE,
        zweck=(
            "Hoechstens so viele Aufgaben nennt GET /api/exercise-list, die "
            "juengste zuerst."
        ),
    ),
)

#: Wer laeuft, wenn niemand angemeldet ist (Auftrag 28 §8.1).
#:
#: Die Einzellauf-CLI zaehlt gegen denselben Kostendeckel wie der Betrieb, und
#: ein Deckel je Nutzer braucht einen Nutzer. Eine Kennung im Code waere genau
#: die Verdrahtung, die Grundsatz K abschafft: Lino soll zwei Tuning-Sessions
#: auseinanderhalten koennen, ohne eine Konstante zu aendern.
_NUTZER: Final = (
    Zeilenbestand(
        key="cli.default_user_id",
        value_type="str",
        vorgabe="lino-cli",
        minimum=1,
        maximum=100,
        zweck=(
            "Nutzerkennung, unter der die Einzellauf-CLI zaehlt, wenn keine "
            "genannt wird."
        ),
    ),
)

#: The name of this instance (order 43 §5).
#:
#: An instance is **one process and one database**. Several courses mean several
#: instances, not tenants inside one database — and what cannot be retrofitted
#: without touching everything is the name. It appears in the console header, in
#: every log line, in the readiness answer and, for the learner, in
#: `GET /api/instance`.
#:
#: **The defaults are what `konfiguration-anlegen` writes, not a fallback for
#: readers.** A reader that finds the row missing stops loudly
#: (`app/core/instance.py`); it never substitutes a value so that the finding
#: disappears.
#:
#: `instance.id` is a slug because it lands in every log line and in file names
#: an operator may derive from it. `instance.label` is free text for people; the
#: pattern only keeps control characters out — a line break in a label would be
#: a line break in every log line that carries it.
_INSTANCE: Final = (
    Zeilenbestand(
        key="instance.id",
        value_type="str",
        vorgabe="local",
        minimum=1,
        maximum=40,
        muster=r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$",
        zweck=(
            "Short technical name of this instance: one process, one database. "
            "Lower-case letters, digits and hyphens."
        ),
    ),
    Zeilenbestand(
        key="instance.label",
        value_type="str",
        vorgabe="Local test instance",
        minimum=1,
        maximum=80,
        muster=r"^[^\x00-\x1f\x7f]+$",
        zweck=(
            "Name of this instance as people read it — in the console header and, "
            "for the learner, in GET /api/instance. No control characters."
        ),
    ),
)

#: Whether a model's solution may be written **on top of a curated version** (order 46 §7).
#:
#: Off by default, and that is the order's decision: "Das Wort des Lehrers steht,
#: bis er es ändert." What is delivered is the youngest version — a model
#: revision over a teacher's solution would replace it for every learner who
#: follows, silently. Module C read this row until the cut of modules B and C;
#: since order W1-02 the oracle sub-agent's save reads it
#: (`Inhalte.save_agent_version`): with `off` the save answers `kept` and writes
#: no row. The key keeps its name: it is a row in every database.
#:
#: An enumeration and not `0|1`: the value is read by people in the console and
#: in `konfiguration`, and `on` cannot be mistaken for a count.
_CURATED: Final = (
    Zeilenbestand(
        key="reconsult.revise_curated",
        value_type="enum:off|on",
        vorgabe="off",
        minimum=None,
        maximum=None,
        zweck=(
            "off = a save of the oracle never writes a new version on top of a curated "
            "one; the teacher's solution stands until the operator changes it. on = it "
            "may, and the curated version stays visible in the chain."
        ),
    ),
)

#: The Markdown entry of the client realm — `POST /api/exercises/markdown` (order 54 §1).
#:
#: > Leere Teilaufgaben werden abgewiesen, ebenso Dateien über einer Obergrenze.
#: > Die Obergrenze ist eine Konfigurationszeile mit Wertebereich (Grundsatz K).
#: >
#: > — order 54 §1, quoted, not translated
#:
#: **Bytes of the request body**, not characters: the body is what arrives, and
#: it is refused before it is decoded. **64 KiB as the default** — a sheet of
#: fifty subexercises at the reading side's 4 000 characters each would be about
#: 200 KB, and nobody types that for a test; 64 KiB is more than any real sheet
#: and small enough that a paste of the wrong clipboard is refused. **1 MiB as
#: the outer frame**: the route costs no money, but it lays down rows, and a
#: frame is what keeps a row from being widened into a store for anything.
_MARKDOWN: Final = (
    Zeilenbestand(
        key="markdown.max_bytes",
        value_type="int",
        vorgabe=str(64 * 1024),
        minimum=256,
        maximum=1024 * 1024,
        zweck=(
            "Largest Markdown body POST /api/exercises/markdown accepts, in bytes. "
            "A larger one is refused before it is read as text."
        ),
    ),
)

#: The tutor's access to ElevenLabs — **per instance** (order 54 §3, §4).
#:
#: An instance and its agent belong together one to one (target picture of
#: 2026-09-26), so the agent id is a row of this instance's table and not a
#: value the browser sends. The **key** is not here: it is a secret and lives in
#: the key store after the pattern of order 45 (`app/storage/keystore.py`,
#: `TIH_ELEVENLABS_API_KEY`) — writable, never readable. Everything below is
#: shown in the console, and none of it is secret: an agent id stands in every
#: widget snippet ElevenLabs hands out.
#:
#: **Empty means "not set", and the routes say so by name.** The agent id
#: defaults to the empty string, like `oracle.model`: a guessed agent would be a
#: choice nobody made. The pattern is a character class and not a vendor format,
#: for the reason `KeyRule` gives: a provider may change how its ids look.
#:
#: **No row for the voice and none for the model — since order 56c.**
#:
#: > **Die Zeilen `tts.voice_id` und `tts.model_id` entfallen** (Migration, mit
#: > Sicherung vorher; ein einzelner Wert für alle Sprachen passt nicht zu „eine
#: > Stimme je Sprache“).
#: >
#: > — order 56c §1, quoted, not translated
#:
#: From order 54 to order 56c they stood here, both empty by default. The
#: read-aloud now speaks with the voice the **agent** has for the session's
#: language (`app/oracle/agent_voices.py`), and migration step 11 takes the two
#: rows out of an existing table — left there, each would be "a setting nobody
#: reads", which `verstoesse()` reports.
#:
#: **`tts.voice_refresh_seconds`** is what stands in their place as a row: for
#: how long the host remembers the voices it read from the agent. After that
#: the next read-aloud reads the agent again, so a voice changed on the
#: ElevenLabs side is spoken without a restart. 300 s: a change is heard within
#: five minutes, and a learner who has several replies read aloud causes one
#: read of the agent and not one per click. At least 1 s — there is no value
#: that means "never read again" — and at most an hour: above that "without a
#: restart" no longer means anything.
#:
#: **`tutor.voice_idle_seconds`** is the number the client reads instead of a
#: constant (Grundsatz K): after that many seconds without a transcript the
#: voice switches itself off and the chat goes back to text (target picture,
#: "Automatisch aus"). Below 5 s a normal pause to think would end the voice
#: session; above 300 s "automatically off" no longer means anything. 10 is the
#: target picture's number.
#:
#: **`tts.max_characters`** bounds what one read-aloud request sends to
#: ElevenLabs — the text **after** the formulas were prepared for speech, which
#: is what is billed. 1 500 is longer than a tutor answer in the chat; the frame
#: of 5 000 is this host's cost frame and **not** a statement about the limit a
#: given ElevenLabs model has — that limit was not looked up, because looking it
#: up is not what order 54 allows (no call to ElevenLabs, no account).
_TUTOR: Final = (
    Zeilenbestand(
        key="elevenlabs.agent_id",
        value_type="str",
        vorgabe="",
        minimum=0,
        maximum=100,
        muster=r"^[A-Za-z0-9_-]*$",
        zweck=(
            "The ElevenLabs agent of this instance — one instance, one agent. "
            "Empty: not set, and GET /api/tutor/token says so by name."
        ),
    ),
    Zeilenbestand(
        key="tutor.voice_idle_seconds",
        value_type="int",
        vorgabe="10",
        minimum=5,
        maximum=300,
        zweck=(
            "Seconds of silence after which the voice switches itself off and the "
            "chat goes back to text. The client reads it from GET /api/tutor/token."
        ),
    ),
    Zeilenbestand(
        key="tts.voice_refresh_seconds",
        value_type="int",
        vorgabe="300",
        minimum=1,
        maximum=3600,
        zweck=(
            "Seconds the host remembers the read-aloud voices it read from the "
            "ElevenLabs agent — one voice per language. After that the next "
            "read-aloud reads the agent again."
        ),
    ),
    Zeilenbestand(
        key="tts.max_characters",
        value_type="int",
        vorgabe="1500",
        minimum=1,
        maximum=5000,
        zweck=(
            "Most characters one read-aloud request sends to ElevenLabs, counted "
            "after the formulas were prepared for speech — the text that is billed."
        ),
    ),
)

#: Der vollstaendige Bestand, nach Schluessel.
#:
#: `MappingProxyType` und nicht nur `Final[Mapping[...]]` (Host-Review 27, H-4):
#: Die Annotation ist eine Zusage an mypy, keine an die Laufzeit — `ZEILEN[k] = …`
#: gelang. Im Bedrohungsmodell dieses Auftrags ist das kein Loch (wer Python im
#: Prozess ausfuehrt, hat ohnehin gewonnen); es ist die aeussere Ebene der
#: dreistufigen Pruefung, und eine Ebene, die sich zur Laufzeit umschreiben
#: laesst, ist keine.
ZEILEN: Final[Mapping[str, Zeilenbestand]] = MappingProxyType(
    {
        bestand.key: bestand
        for bestand in (
            *_ZEIT,
            *_PROVIDER,
            *_SYMBOLE,
            *_KOSTEN,
            *_RATE,
            *_EINGANG,
            *_LISTE,
            *_NUTZER,
            *_INSTANCE,
            *_CURATED,
            *_MARKDOWN,
            *_TUTOR,
        )
    }
)

#: The rows of the client flow (order 54) — **read per request, demanded at
#: start** (`app/main.py`).
#:
#: A name and not a copy of the keys: the start check reads exactly these, and
#: a row added to `_MARKDOWN` or `_TUTOR` is demanded without anyone thinking of
#: it. The reason for the demand is order 46's finding (report 46 §0.5): a row
#: read only per request lets a database without `konfiguration-anlegen` start,
#: and the first request fails instead of the start.
CLIENT_FLOW_ROWS: Final[tuple[str, ...]] = tuple(
    bestand.key for bestand in (*_MARKDOWN, *_TUTOR)
)

#: Typen, die der Leser kennt. Alles andere ist ein Fehler und kein Freitext.
BEKANNTE_TYPEN: Final = frozenset({"int", "float", "str"})


@dataclass(frozen=True)
class Konfigurationszeile:
    """Eine Zeile, wie sie in der Tabelle steht."""

    key: str
    value: str
    value_type: str
    minimum: float | None
    maximum: float | None
    updated_at: str


class Konfiguration:
    """Liest `config` und prueft dabei jede Zeile gegen ihren Wertebereich.

    Ohne Cache. Grundsatz K verspricht, dass eine geaenderte Zeile wirkt, ohne
    dass jemand Code anfasst — ein prozessweiter Cache waere ein zweiter
    Zustand, der genau dieses Versprechen still bricht. Die Tabelle hat 15
    Zeilen; ein Lesevorgang ist billiger als die Ueberlegung, wann er sich
    lohnt.
    """

    def __init__(self, datenbank: Datenbank, *, bestand: Mapping[str, Zeilenbestand] = ZEILEN):
        self._datenbank = datenbank
        self._bestand = bestand

    @property
    def datenbank(self) -> Datenbank:
        """The database this table is read from.

        For a rule over the table that needs a second table to judge a row: the
        base symbols are ids of `symbols` (`symbol_catalog.base_symbols_composite`).
        A candidate (`CandidateConfiguration`) hands out the same database — the
        value under test is the row's, everything else is what is stored.
        """
        return self._datenbank

    # --- Lesen ---------------------------------------------------------------

    def zeile(self, key: str) -> Konfigurationszeile:
        """Die rohe Zeile, ohne Wertpruefung. Fuer Werkzeuge und Berichte."""
        roh = self._datenbank.eine_zeile(
            "SELECT key, value, value_type, min, max, updated_at FROM config WHERE key = ?",
            (key,),
        )
        if roh is None:
            raise KonfigurationsError(
                f"config-Zeile {key!r} fehlt. Anlegen mit: "
                f"python -m tools.datenbank konfiguration-anlegen"
            )
        return Konfigurationszeile(
            key=str(roh["key"]),
            value=str(roh["value"]),
            value_type=str(roh["value_type"]),
            minimum=None if roh["min"] is None else float(roh["min"]),
            maximum=None if roh["max"] is None else float(roh["max"]),
            updated_at=str(roh["updated_at"]),
        )

    def alle_zeilen(self) -> list[Konfigurationszeile]:
        keys = [str(roh["key"]) for roh in self._datenbank.abfragen("SELECT key FROM config")]
        return [self.zeile(key) for key in sorted(keys)]

    def zahl(self, key: str) -> float:
        wert = self._geprueft(key, {"float", "int"})
        return float(wert)

    def ganzzahl(self, key: str) -> int:
        wert = self._geprueft(key, {"int"})
        return int(wert)

    def text(self, key: str) -> str:
        bestand, zeile = self._bestand_und_zeile(key, {"str"})
        self._pruefe_laenge(bestand, zeile)
        self._pruefe_muster(bestand, zeile)
        return zeile.value

    def auswahl(self, key: str) -> str:
        bestand, zeile = self._bestand_und_zeile(key, set())
        if not bestand.ist_aufzaehlung:
            raise KonfigurationsError(f"config-Zeile {key!r} ist keine Aufzaehlung.")
        if zeile.value not in bestand.vokabular:
            raise KonfigurationsError(
                f"config-Zeile {key!r} traegt {zeile.value!r}; zulaessig sind "
                f"{', '.join(bestand.vokabular)}."
            )
        return zeile.value

    # --- Pruefen -------------------------------------------------------------

    def verstoesse(self) -> list[str]:
        """Alle unbrauchbaren Zeilen als Klartext. Leer heisst: die Tabelle traegt.

        Deckt drei Lagen ab: unbekannte Schluessel in der Tabelle, fehlende
        Schluessel des Bestands und Zeilen, deren Wert oder Grenzen nicht
        stimmen.
        """
        gruende: list[str] = []
        vorhanden = {
            str(roh["key"]) for roh in self._datenbank.abfragen("SELECT key FROM config")
        }

        for unbekannt in sorted(vorhanden - set(self._bestand)):
            gruende.append(
                f"config-Zeile {unbekannt!r} ist dem Code unbekannt. Sie waere eine "
                f"Einstellung, die niemand liest."
            )
        for fehlend in sorted(set(self._bestand) - vorhanden):
            gruende.append(f"config-Zeile {fehlend!r} fehlt.")

        for key in sorted(vorhanden & set(self._bestand)):
            try:
                self.lies(key)
            except KonfigurationsError as fehler:
                gruende.append(str(fehler))

        gruende.extend(self._querbezuege(vorhanden))
        return gruende

    def lies(self, key: str) -> float | int | str:
        """Liest eine Zeile in ihrem eigenen Typ — die Sammelform der Getter."""
        bestand = self._erwarteter_bestand(key)
        if bestand.ist_aufzaehlung:
            return self.auswahl(key)
        if bestand.value_type == "int":
            return self.ganzzahl(key)
        if bestand.value_type == "float":
            return self.zahl(key)
        return self.text(key)

    def _querbezuege(self, vorhanden: Iterable[str]) -> list[str]:
        """Regeln, die zwei Zeilen zugleich betreffen.

        Der Wertebereich einer einzelnen Zeile kann sie nicht ausdruecken: Dass
        `oracle.model` gesetzt sein muss, haengt an `oracle.branch`. Dieselbe
        Sorte Aussage wie die Zeitstaffel-Ordnung — nur dass die dort geprueft
        wird, wo die Staffel gebaut wird.
        """
        gruende: list[str] = []
        vorrat = set(vorhanden)
        if not {"oracle.branch", "oracle.model"} <= vorrat:
            return gruende
        try:
            zweig = self.auswahl("oracle.branch")
            modell = self.text("oracle.model")
        except KonfigurationsError:
            return gruende  # schon oben gemeldet

        if zweig != "replay" and not modell.strip():
            gruende.append(
                f"oracle.branch={zweig} verlangt eine exakte oracle.model-Kennung; "
                f"ein Vorgabemodell waere ein stiller Modellwechsel."
            )
        if "latest" in modell.lower():
            gruende.append(
                "oracle.model traegt einen latest-Alias. Eine Modell-ID muss exakt "
                "sein, sonst wechselt das Modell ohne dass jemand etwas aendert."
            )
        return gruende

    # --- Innereien -----------------------------------------------------------

    def _erwarteter_bestand(self, key: str) -> Zeilenbestand:
        bestand = self._bestand.get(key)
        if bestand is None:
            raise KonfigurationsError(
                f"config-Zeile {key!r} ist dem Code unbekannt; es gibt keinen "
                f"gepruefen Wertebereich fuer sie."
            )
        return bestand

    def _bestand_und_zeile(
        self, key: str, erlaubte_typen: set[str]
    ) -> tuple[Zeilenbestand, Konfigurationszeile]:
        bestand = self._erwarteter_bestand(key)
        zeile = self.zeile(key)

        if zeile.value_type != bestand.value_type:
            raise KonfigurationsError(
                f"config-Zeile {key!r} traegt value_type {zeile.value_type!r}, "
                f"der Code erwartet {bestand.value_type!r}."
            )
        if erlaubte_typen and bestand.value_type not in erlaubte_typen:
            raise KonfigurationsError(
                f"config-Zeile {key!r} ist vom Typ {bestand.value_type!r} und wird "
                f"hier als {'/'.join(sorted(erlaubte_typen))} gelesen."
            )
        if not bestand.ist_aufzaehlung and bestand.value_type not in BEKANNTE_TYPEN:
            raise KonfigurationsError(
                f"config-Zeile {key!r} hat den unbekannten Typ {bestand.value_type!r}."
            )
        self._pruefe_grenzen_der_zeile(bestand, zeile)
        return bestand, zeile

    def _pruefe_grenzen_der_zeile(
        self, bestand: Zeilenbestand, zeile: Konfigurationszeile
    ) -> None:
        """Die Zeile darf den aeusseren Bereich verengen, nie erweitern."""
        if bestand.ist_aufzaehlung:
            if zeile.minimum is not None or zeile.maximum is not None:
                raise KonfigurationsError(
                    f"config-Zeile {bestand.key!r} ist eine Aufzaehlung und darf kein "
                    f"min/max tragen; ihr Wertebereich ist ihr Vokabular."
                )
            return

        if zeile.minimum is None or zeile.maximum is None:
            raise KonfigurationsError(
                f"config-Zeile {bestand.key!r} hat keinen vollstaendigen Wertebereich "
                f"(min={zeile.minimum}, max={zeile.maximum}). Eine Zeile ohne Bereich "
                f"ist eine Zeile ohne Pruefung."
            )
        if zeile.minimum > zeile.maximum:
            raise KonfigurationsError(
                f"config-Zeile {bestand.key!r} hat min={zeile.minimum:g} ueber "
                f"max={zeile.maximum:g}; damit ist kein Wert zulaessig."
            )
        aussen_unten = bestand.minimum
        aussen_oben = bestand.maximum
        if aussen_unten is not None and zeile.minimum < aussen_unten:
            raise KonfigurationsError(
                f"config-Zeile {bestand.key!r} setzt min={zeile.minimum:g} unter die "
                f"Zusicherung des Codes ({aussen_unten:g}). Eine Zeile darf den "
                f"Bereich verengen, nicht erweitern."
            )
        if aussen_oben is not None and zeile.maximum > aussen_oben:
            raise KonfigurationsError(
                f"config-Zeile {bestand.key!r} setzt max={zeile.maximum:g} ueber die "
                f"Zusicherung des Codes ({aussen_oben:g}). Eine Zeile darf den Bereich "
                f"verengen, nicht erweitern."
            )

    def _geprueft(self, key: str, erlaubte_typen: set[str]) -> float:
        bestand, zeile = self._bestand_und_zeile(key, erlaubte_typen)
        try:
            wert = int(zeile.value) if bestand.value_type == "int" else float(zeile.value)
        except ValueError:
            raise KonfigurationsError(
                f"config-Zeile {key!r} traegt {zeile.value!r} und ist kein "
                f"{bestand.value_type}."
            ) from None

        unten = zeile.minimum
        oben = zeile.maximum
        assert unten is not None and oben is not None  # noqa: S101 - oben geprueft
        if not (unten <= wert <= oben):
            raise KonfigurationsError(
                f"config-Zeile {key!r} traegt {wert:g} ausserhalb des zulaessigen "
                f"Bereichs [{unten:g}, {oben:g}]."
            )
        return float(wert)

    def _pruefe_muster(self, bestand: Zeilenbestand, zeile: Konfigurationszeile) -> None:
        """Die Form des Wertes, wo eine Laenge zu wenig sagt.

        Teil der **aeusseren** Ebene der dreistufigen Pruefung: Das Muster steht
        im Code und laesst sich von der Tabelle nicht lockern. Was es zulaesst,
        ist trotzdem offen — es beschreibt eine Form, keine Liste.
        """
        if bestand.muster is None:
            return
        if re.fullmatch(bestand.muster, zeile.value) is None:
            raise KonfigurationsError(
                f"config-Zeile {bestand.key!r} traegt {zeile.value!r} und passt nicht "
                f"auf {bestand.muster}."
            )

    def _pruefe_laenge(self, bestand: Zeilenbestand, zeile: Konfigurationszeile) -> None:
        laenge = len(zeile.value)
        unten = zeile.minimum
        oben = zeile.maximum
        assert unten is not None and oben is not None  # noqa: S101 - oben geprueft
        if not (unten <= laenge <= oben):
            raise KonfigurationsError(
                f"config-Zeile {bestand.key!r} ist {laenge} Zeichen lang; zulaessig "
                f"sind [{unten:g}, {oben:g}]. Der Wert selbst steht hier "
                f"ausdruecklich nicht."
            )


def lege_vorgaben_an(
    datenbank: Datenbank,
    *,
    jetzt: datetime,
    bestand: Mapping[str, Zeilenbestand] = ZEILEN,
) -> list[str]:
    """Legt fehlende Zeilen mit ihrer Vorgabe an und meldet, welche.

    **Eine vorhandene Zeile wird vollstaendig uebersprungen** — ihr Wert und
    ihre Grenzen bleiben, wie sie sind. Ein zweiter Lauf ist deshalb folgenlos,
    und ein Betreiber, der eine Zahl verstellt hat, verliert sie nicht beim
    naechsten Update.

    **Was das ausdruecklich nicht tut** (Host-Review 27, W-4): `min`/`max` einer
    bestehenden Zeile nachziehen. Verengt eine spaetere Fassung des Codes den
    aeusseren Bereich, dann steht die alte, weitere Grenze weiter in der Tabelle
    und **jeder** Lesevorgang dieses Schluessels scheitert laut — richtig so, aber
    ohne Ausweg, solange nichts die Grenze anfasst. Der Weg dorthin ist
    `ziehe_grenzen_nach()`, im Werkzeug als
    `python -m tools.datenbank konfiguration-grenzen-nachziehen`.

    Die Trennung ist Absicht: `init` laeuft bei jedem Deployment, und eine
    Grenze, die sich dabei von selbst verschoebe, waere eine Aenderung am
    Wertebereich, die niemand angeordnet hat.
    """
    zeitpunkt = jetzt.isoformat()
    angelegt: list[str] = []
    with datenbank.transaktion() as verbindung:
        for schluessel, eintrag in sorted(bestand.items()):
            vorhanden = verbindung.execute(
                "SELECT key FROM config WHERE key = ?", (schluessel,)
            ).fetchone()
            if vorhanden is not None:
                continue
            verbindung.execute(
                "INSERT INTO config (key, value, value_type, min, max, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    eintrag.key,
                    eintrag.vorgabe,
                    eintrag.value_type,
                    eintrag.minimum,
                    eintrag.maximum,
                    zeitpunkt,
                ),
            )
            angelegt.append(eintrag.key)
    return angelegt


@dataclass(frozen=True)
class Grenzenanpassung:
    """Was `ziehe_grenzen_nach()` an einer Zeile geaendert hat."""

    key: str
    alt: tuple[float | None, float | None]
    neu: tuple[float | None, float | None]
    verengung_verworfen: bool = False

    def __str__(self) -> str:
        def zeig(grenzen: tuple[float | None, float | None]) -> str:
            unten, oben = grenzen
            return f"[{'-' if unten is None else f'{unten:g}'}, " \
                   f"{'-' if oben is None else f'{oben:g}'}]"

        nachsatz = " (Verengung der Zeile verworfen)" if self.verengung_verworfen else ""
        return f"{self.key}: {zeig(self.alt)} -> {zeig(self.neu)}{nachsatz}"


def ziehe_grenzen_nach(
    datenbank: Datenbank,
    *,
    jetzt: datetime,
    bestand: Mapping[str, Zeilenbestand] = ZEILEN,
) -> list[Grenzenanpassung]:
    """Der Reparaturweg nach einer Verengung im Code (Host-Review 27, W-4).

    Die Lage, gegen die das steht: Eine spaetere Fassung verengt den aeusseren
    Bereich eines Schluessels — etwa `max_provider_attempts` von `[1, 5]` auf
    `[1, 3]`. Die Zeile in der Tabelle traegt weiterhin `max = 5`, der Lesecheck
    weist sie laut ab, und **kein** mitgeliefertes Werkzeug konnte sie anfassen:
    `konfiguration-setzen` kennt nur den Wert. Die Datenbank stand damit in einem
    Zustand, aus dem nur ein externes SQLite-Werkzeug herausfuehrte.

    Was hier passiert, ist ausschliesslich das **Schneiden** der Zeile auf den
    Bereich des Codes:

    * `min` wandert nach oben, `max` nach unten — nie umgekehrt. Eine Verengung,
      die der Betreiber selbst gesetzt hat, bleibt also erhalten;
    * eine Zeile ohne Bereich (`NULL`) bekommt den aeusseren Bereich, weil eine
      Zeile ohne Bereich eine Zeile ohne Pruefung ist;
    * eine Aufzaehlung bekommt `NULL`, weil ihr Wertebereich ihr Vokabular ist.

    Der eine Fall, in dem geschnitten nicht genuegt: Die alte Verengung liegt
    **vollstaendig ausserhalb** des neuen Bereichs (`min = 200` gegen ein neues
    `max = 5`). Dann bliebe ein verdrehtes Intervall stehen, in dem kein Wert
    zulaessig ist. Diese Zeile bekommt den aeusseren Bereich, und die Rueckgabe
    sagt ausdruecklich, dass eine Verengung dabei verworfen wurde — laut statt
    still, wie ueberall in dieser Datei.

    **Der Wert wird nicht angefasst.** Bleibt er nach dem Schnitt ausserhalb, ist
    das ein Befund von `verstoesse()` und eine Entscheidung des Betreibers.
    """
    zeitpunkt = jetzt.isoformat()
    angepasst: list[Grenzenanpassung] = []
    with datenbank.transaktion() as verbindung:
        for schluessel, eintrag in sorted(bestand.items()):
            zeile = verbindung.execute(
                "SELECT min, max FROM config WHERE key = ?", (schluessel,)
            ).fetchone()
            if zeile is None:
                continue
            alt = (
                None if zeile["min"] is None else float(zeile["min"]),
                None if zeile["max"] is None else float(zeile["max"]),
            )
            neu, verworfen = _geschnittene_grenzen(eintrag, alt)
            if neu == alt:
                continue
            verbindung.execute(
                "UPDATE config SET min = ?, max = ?, updated_at = ? WHERE key = ?",
                (neu[0], neu[1], zeitpunkt, schluessel),
            )
            angepasst.append(
                Grenzenanpassung(
                    key=schluessel, alt=alt, neu=neu, verengung_verworfen=verworfen
                )
            )
    return angepasst


def _geschnittene_grenzen(
    eintrag: Zeilenbestand, alt: tuple[float | None, float | None]
) -> tuple[tuple[float | None, float | None], bool]:
    """Die Grenzen, die die Zeile nach dem Schnitt tragen soll."""
    if eintrag.ist_aufzaehlung:
        return (None, None), False

    aussen_unten, aussen_oben = eintrag.minimum, eintrag.maximum
    unten = aussen_unten if alt[0] is None else alt[0]
    oben = aussen_oben if alt[1] is None else alt[1]
    if aussen_unten is not None and unten is not None:
        unten = max(unten, aussen_unten)
    if aussen_oben is not None and oben is not None:
        oben = min(oben, aussen_oben)

    if unten is not None and oben is not None and unten > oben:
        # Die alte Verengung liegt ganz ausserhalb des neuen Bereichs. Stehen
        # bliebe ein Intervall, in dem kein Wert zulaessig ist.
        return (aussen_unten, aussen_oben), True
    return (unten, oben), False


def schreibe_in_transaktion(
    verbindung: sqlite3.Connection,
    key: str,
    wert: str,
    *,
    jetzt: datetime,
    bestand: Mapping[str, Zeilenbestand] = ZEILEN,
) -> str:
    """Setzt eine Zeile innerhalb einer **fremden** Transaktion; legt sie an, wenn noetig.

    Gebraucht wird das an genau einer Stelle: Der Symbolimport uebernimmt die in
    der Lieferung **deklarierte** Fallback-Sprache nach `config` (Auftrag 34
    §4.3), und zwar in derselben Transaktion, in der er die Stammdaten schreibt.
    Zwei Transaktionen koennten auseinanderlaufen — Stammdaten in der neuen
    Sprache, Konfiguration noch in der alten —, und der Rueckfall zeigte auf eine
    Sprache, die es im Bestand nicht gibt.

    Anders als `setze()` darf diese Form die Zeile **anlegen**. Der Grund ist
    derselbe wie oben: Auf einer frischen Datenbank laeuft der Import, bevor
    jemand `konfiguration-anlegen` aufgerufen hat, und ein Import, der an einer
    fehlenden Konfigurationszeile scheitert, waere eine Reihenfolgefalle. Typ und
    Wertebereich kommen dabei aus dem **Bestand im Code** und nicht vom Aufrufer:
    Die aeussere Ebene der dreistufigen Pruefung bleibt, wo sie ist.

    **Ein unveraenderter Wert wird nicht geschrieben.** Sonst bekaeme die Zeile
    bei jedem Import einen neuen `updated_at`, und „zweimal laufen lassen ergibt
    denselben Stand" (Auftrag 27 §3.4) waere nicht mehr wahr — nicht im Wert,
    aber im Abzug, und der Unterschied faellt genau dann auf, wenn jemand ihn
    braucht.

    Rueckgabe: `"angelegt"`, `"geaendert"` oder `"unveraendert"`.
    """
    eintrag = bestand.get(key)
    if eintrag is None:
        raise KonfigurationsError(
            f"config-Zeile {key!r} ist dem Code unbekannt; es gibt keinen "
            f"gepruefen Wertebereich fuer sie."
        )
    zeitpunkt = jetzt.isoformat()
    vorhanden = verbindung.execute(
        "SELECT value FROM config WHERE key = ?", (key,)
    ).fetchone()
    if vorhanden is not None:
        if str(vorhanden["value"]) == wert:
            return "unveraendert"
        verbindung.execute(
            "UPDATE config SET value = ?, updated_at = ? WHERE key = ?",
            (wert, zeitpunkt, key),
        )
        return "geaendert"
    verbindung.execute(
        "INSERT INTO config (key, value, value_type, min, max, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            eintrag.key,
            wert,
            eintrag.value_type,
            None if eintrag.ist_aufzaehlung else eintrag.minimum,
            None if eintrag.ist_aufzaehlung else eintrag.maximum,
            zeitpunkt,
        ),
    )
    return "angelegt"


# --- Checking a value before it is written (order 45 §2, §3) ----------------------------
#
# `setze()` below writes unchecked, and that stays: the assurance holds when a
# row is **read**, also for a row written with an SQLite tool, and a write check
# in its place would make the read check untestable instead of unnecessary. What
# the console needs on top is the other half of Grundsatz K as a property of
# *its* way in:
#
# > Ein abgewiesener Wert verändert nichts.  — order 45 §2
#
# So the console's way is: judge the **candidate** — the table as it would read
# with the one value replaced — with the very readers the host uses, and only
# then call `setze()`, the function the command line calls. Both inside one
# transaction, so that no other process changes a row of the same composite in
# between.

#: A rule over several rows at once: `(name, findings of the given table)`.
#:
#: The function gets a `Konfiguration` — the real one or a candidate — and
#: returns the reader's own sentences; empty means the composite holds. It comes
#: from the caller because the readers live in `app/oracle/`, which this package
#: must not import (`tests/contract/test_module_boundaries.py`).
Composite = tuple[str, Callable[["Konfiguration"], list[str]]]


class CandidateConfiguration(Konfiguration):
    """The table **as it would read** if one row carried another value.

    Nothing is written. `zeile()` is the one place every getter of
    `Konfiguration` reads through, so replacing the value there puts the
    candidate in front of *every* check the host has — type, range of the row,
    outer range of the code, pattern, vocabulary — and in front of every reader
    that takes a `Konfiguration` (`zeitstaffel_aus_konfiguration()`,
    `Dateigrenzen.aus_konfiguration()`). There is no second implementation of a
    range check here, and that is the point.
    """

    def __init__(
        self,
        datenbank: Datenbank,
        key: str,
        value: str,
        *,
        bestand: Mapping[str, Zeilenbestand] = ZEILEN,
    ) -> None:
        super().__init__(datenbank, bestand=bestand)
        self._candidate_key = key
        self._candidate_value = value

    def zeile(self, key: str) -> Konfigurationszeile:
        row = super().zeile(key)
        if key != self._candidate_key:
            return row
        return replace(row, value=self._candidate_value)


@dataclass(frozen=True)
class CandidateVerdict:
    """What the checks say about one candidate value — before anything is written."""

    key: str
    accepted: bool
    #: Why it is refused, in the readers' own words. Empty when accepted.
    reasons: tuple[str, ...] = ()
    #: Composites that do not hold with this value **and did not hold without
    #: it**: the value is accepted, and the finding is said loudly. See
    #: `judge_candidate()` for why this is not a refusal.
    unresolved: tuple[str, ...] = ()


class ConfigurationRefusedError(KonfigurationsError):
    """The console's way in turned a value away. **Nothing was written.**"""

    def __init__(self, verdict: CandidateVerdict) -> None:
        super().__init__(" ".join(verdict.reasons))
        self.verdict = verdict


def judge_candidate(
    datenbank: Datenbank,
    key: str,
    wert: str,
    *,
    composites: Sequence[Composite] = (),
    bestand: Mapping[str, Zeilenbestand] = ZEILEN,
) -> CandidateVerdict:
    """Would the host still read this table if `key` carried `wert`? Writes nothing.

    Two questions, in this order:

    1. **The row itself.** `CandidateConfiguration.lies(key)` — the read check,
       on the candidate. A row that does not exist, a value outside the range of
       the row or of the code, a wrong type, a pattern that does not match: the
       reader's own message is the reason.
    2. **Every composite the row belongs to.** The time ladder is a rule over
       five rows; whoever sets one of them has to learn **before** writing
       whether the ladder still holds (order 45 §3).

    **The rule for composites: a value is refused if a composite holds now and
    would not hold with it.** Not: "if it does not hold afterwards". The
    difference is the repair of a table somebody broke outside the console (the
    command line writes unchecked, on purpose): if two rows have to change to
    make a ladder hold again, a rule that demanded a holding ladder after
    *every* step would refuse both steps, and the console would be the one tool
    that cannot repair what it shows. From a holding table the console reaches
    only holding tables; from a broken one it lets the operator move and says,
    every time, what still does not hold (`unresolved`).
    """
    candidate = CandidateConfiguration(datenbank, key, wert, bestand=bestand)
    try:
        candidate.lies(key)
    except KonfigurationsError as fehler:
        return CandidateVerdict(key=key, accepted=False, reasons=(str(fehler),))

    now = Konfiguration(datenbank, bestand=bestand)
    reasons: list[str] = []
    unresolved: list[str] = []
    for name, findings_of in composites:
        after = findings_of(candidate)
        if not after:
            continue
        if findings_of(now):
            unresolved.extend(f"{name}: {finding}" for finding in after)
        else:
            reasons.extend(f"{name}: {finding}" for finding in after)
    return CandidateVerdict(
        key=key, accepted=not reasons, reasons=tuple(reasons), unresolved=tuple(unresolved)
    )


def set_checked(
    datenbank: Datenbank,
    key: str,
    wert: str,
    *,
    jetzt: datetime,
    composites: Sequence[Composite] = (),
    bestand: Mapping[str, Zeilenbestand] = ZEILEN,
) -> CandidateVerdict:
    """**Check, then write** — the console's way to a configuration row (order 45).

    The write is `setze()`, the function `python -m tools.datenbank
    konfiguration-setzen` calls: there is one way to the row, and this is a gate
    in front of it, not a second one next to it. A refused value raises
    `ConfigurationRefusedError` **before** `setze()` is reached, so there is
    nothing to take back and no half row to leave behind.

    One `BEGIN IMMEDIATE` spans the check and the write: another process — the
    command line next to a running host — cannot change a second row of the same
    composite between the two.
    """
    with datenbank.transaktion():
        verdict = judge_candidate(datenbank, key, wert, composites=composites, bestand=bestand)
        if not verdict.accepted:
            raise ConfigurationRefusedError(verdict)
        setze(datenbank, key, wert, jetzt=jetzt)
    return verdict


def setze(
    datenbank: Datenbank, key: str, wert: str, *, jetzt: datetime
) -> None:
    """Aendert den Wert einer vorhandenen Zeile.

    Legt nichts an: Ein Tippfehler im Schluessel soll eine Fehlermeldung sein und
    keine neue, von niemandem gelesene Zeile. Der Wert wird **nicht** hier
    geprueft, sondern beim Lesen — das ist die Stelle, an der die Zusicherung
    gilt, und sie gilt auch fuer Zeilen, die jemand mit einem SQLite-Werkzeug
    geschrieben hat.
    """
    cursor = datenbank.ausfuehren(
        "UPDATE config SET value = ?, updated_at = ? WHERE key = ?",
        (wert, jetzt.isoformat(), key),
    )
    if cursor.rowcount == 0:
        raise KonfigurationsError(f"config-Zeile {key!r} gibt es nicht.")
