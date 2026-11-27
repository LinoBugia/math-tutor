"""Aufgaben, Teilaufgaben, Loesungen, Nutzer — die vier Tabellen aus Redesign §3.

## Der Schnitt dieses Auftrags

Diese Repositories sind **angelegt und geprueft, aber noch nicht verdrahtet**
(Auftrag 27 §2). Die alten Routen laufen unveraendert auf dem In-Memory-Modell,
bis Auftrag 28 sie ersetzt. Wer sie jetzt anschloesse, baute den Umbau zweimal.

Der eine Verbraucher, der in diesem Auftrag schon schreibt, ist der
Transkriptschreiber (`app/storage/transkript.py`).

## Zwei Eigenschaften, die nicht nachtraeglich einzubauen waeren

**`user_id` von Anfang an.** Auch wenn sie vorerst leer bleibt: Der Unterschied
zwischen spaeter migrieren und spaeter umbauen ist genau diese Spalte
(Redesign §3).

**`sol_counter` ist die Versionskette.** Eine Loesung entsteht nie ohne
Fortschreibung des Zaehlers am Subexercise, und beides passiert in **einer**
Transaktion. Zwei gleichzeitige Solves koennten sonst dieselbe `version`
vergeben — und `UNIQUE (subexercise_id, version)` waere der Ort, an dem der
zweite scheitert, statt eine Kette zu bilden.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Final

from app.core.logging import get_logger
from app.storage.datenbank import Datenbank

logger = get_logger("tih.inhalte")

#: Wer eine Loesung geschrieben hat. Dieselbe Menge wie der CHECK der Migration.
#:
#: Since order 46 there are three: `curated` is a version **typed by the
#: operator** — no model produced it and no `runs` row belongs to it. That the
#: two places agree is asked of the database, not read off two literals
#: (`tests/storage/test_solutions_rebuild.py`).
#:
#: This is the **readable** set: every origin a stored version may carry, and so
#: every origin a reader has to understand. An origin stays here as long as old
#: versions carry it, also when nothing writes it any more. Who writes through
#: `schreibe_loesung()` is `WRITABLE_ORIGINS` below; both sets are held in
#: `tests/storage/test_origin_sets.py`.
READABLE_ORIGINS: Final = ("solver", "reconsult", "curated", "agent")

#: The name of the readable set from before it was split from the writable one.
HERKUENFTE: Final = READABLE_ORIGINS

#: The origins `schreibe_loesung()` writes — a subset of `READABLE_ORIGINS`.
#:
#: `agent` is not among them: a version of the oracle sub-agent carries its
#: sub-conversation and follows the rules of `save_agent_version()` (repetition,
#: curated versions), so it has a write path of its own. Each origin here has a
#: writer behind it; one whose writer goes leaves this set and stays readable.
WRITABLE_ORIGINS: Final = ("solver", "reconsult", "curated")

#: The origin of a version no model wrote (order 46 §3).
CURATED: Final = "curated"

#: The origin of a version the oracle sub-agent saved through `POST /save-solution`
#: (order W1-02, migration step 12). Such a version always carries the id of the
#: sub-conversation that saved it; the database holds that in a `CHECK`.
AGENT: Final = "agent"

#: How a **sheet** came in — `exercises.origin` (order 54 §1). The same set as
#: the `CHECK` of migration step 8; `tests/storage/test_sheet_origin.py` asks
#: the database whether the two agree instead of comparing two literals.
#:
#: Not to be confused with `HERKUENFTE` above, which says who wrote a
#: **solution**. A markdown sheet has no solution at all until module B or C
#: writes one — and then its version says `solver` or `reconsult`, like any other.
SHEET_ORIGINS: Final = ("upload", "curated", "markdown")

#: A file went through module A — the default of the column.
SHEET_FROM_UPLOAD: Final = "upload"

#: The operator typed the sheet (order 46).
SHEET_CURATED: Final = "curated"

#: Markdown sent to `POST /api/exercises/markdown` (order 54 §1).
SHEET_FROM_MARKDOWN: Final = "markdown"

#: How a refusal of the latch begins in `runs.notes` (order 46 §6).
#:
#: **One wording for modules B and C, and the one the console searches for** —
#: the same reason `VERWORFEN_UEBERHOLT` is word-identical in both modules: two
#: spellings of one fact are two numbers in the same evaluation. It stands here
#: because the latch does: `app/storage` may not import `app/oracle`.
LATCH_NOTE_PREFIX: Final = "symbol palette locked by the operator: refused "


def latch_note(refused: Sequence[str]) -> str:
    """The note for a run whose additions to the palette the latch turned away."""
    return LATCH_NOTE_PREFIX + ", ".join(refused)


def refused_by_latch(notes: Sequence[str]) -> tuple[str, ...]:
    """The classes the latch refused, read back from the notes of a run."""
    found: list[str] = []
    for note in notes:
        if note.startswith(LATCH_NOTE_PREFIX):
            found.extend(
                name for name in note.removeprefix(LATCH_NOTE_PREFIX).split(", ") if name
            )
    return tuple(found)


# --- Laengengrenzen: **eine** Zahl je Feld (Auftrag 29a §3) ---------------------
#
# Bis Auftrag 29a standen die Grenzen nur an den **Antwortmodellen**, und die
# Schreibseite kannte keine. Die Folge war ein Fehler, der weit weg von seiner
# Ursache erschien: Ein `ambiguity` ueber 800 Zeichen — geschrieben von Modul A —
# ergab beim spaeteren Lesen **HTTP 500 statt `blocked`**, ein `solution_md`
# ueber 80 000 — geschrieben von Modul B oder C — **500 statt `ready`**. Und zwar
# dauerhaft fuer diese Teilaufgabe, an der einzigen Route, die Loesungsinhalt
# fuehrt, wo ein 500 bei ElevenLabs den Failure-Path nimmt (Host-Review 29, B-5).
#
# **Die Zahlen stehen deshalb hier und nicht am Vertrag.** `app/storage` darf
# `app/oracle` nicht importieren (`tests/contract/test_module_boundaries.py`) —
# also muss die Abhaengigkeit andersherum laufen, und das ist auch die richtige
# Richtung: Was in der Spalte stehen darf, entscheidet die Spalte. Die
# Antwortmodelle in `app/oracle/read_solution.py` und
# `app/oracle/aufgabe/contracts.py` lesen dieselbe Zahl von hier, so dass
# Schreib- und Leseseite **eine** Grenze haben und nicht zwei, die auseinander
# laufen koennen.
#
# Die fachliche Herleitung (`MAX_SHORT_TEXT * 4`, `MAX_LONG_MARKDOWN * 4`) haelt
# `tests/storage/test_inhalte.py` fest, damit sie beim Umzug nicht verlorengeht.

#: Groesste blockierende Unklarheit einer Teilaufgabe, in Zeichen.
MAX_AMBIGUITY: Final = 800

#: Groesstes gerendertes `solution_md` einer Fassung, in Zeichen.
MAX_SOLUTION_MD: Final = 80_000

#: Most symbol classes one subexercise can carry — **the frame of the column and
#: of the answer to the browser alike** (order 49).
#:
#: Until order 49 the number stood at the answer model only (8), and nothing
#: bounded the column: module A writes up to five classes, modules B and C add
#: to them run after run (`extend_symbol_classes`), and a list that had grown
#: past eight made `GET /api/exercises/{exerciseId}` answer 500 for good. Order
#: 49 turns the latent case into the normal one: a line of
#: `migration-klassen.json` names up to five new classes for one old class, so
#: an ordinary old list reads sixteen classes after the move.
#:
#: **The frame is therefore "every class a subexercise can name"**, not "what a
#: tidy palette holds": a list holds each class at most once and only classes of
#: the catalog, so a catalog whose namable classes fit the frame cannot produce
#: a list that does not. The import holds the catalog to that
#: (`symbol_catalog.judge_catalog`); 64 leaves room above the topics, notation
#: groups and stages the delivery of 2026-09-26 holds. How many classes make a
#: *good* palette is a question for module A's output check (two to four topics,
#: one stage), and stays there.
MAX_SUBEXERCISE_CLASSES: Final = 64


def kuerze(text: str, grenze: int, *, feld: str) -> str:
    """Kuerzt auf die Grenze und **sagt im Text selbst, dass gekuerzt wurde**.

    ## Warum gekuerzt und nicht abgewiesen (Auftrag 29a §3.2, Entscheidung)

    Zwei Wege waren zulaessig; dieser ist gewaehlt, und die Begruendung ist der
    Betrieb:

    Ein Abweisen an dieser Stelle verwuerfe **die ganze Zeile**. Bei `ambiguity`
    hiesse das: Ein einziges entgleistes Nebenfeld laesst das Anlegen einer
    Teilaufgabe scheitern — und damit ein Aufgabenblatt, dessen Vision-Lauf
    bereits bezahlt ist. Bei `solution_md` hiesse es: ein bezahlter Solve ohne
    Ergebnis. In beiden Faellen bekaeme der Tutor wieder keine der vier
    Auskuenfte, fuer die Auftrag 29 die Zustaende gebaut hat — nur frueher.

    Gekuerzt bekommt er sie: `blocked` mit der Unklarheit, `ready` mit der
    Loesung. Was danach kaeme, ist die Entgleisung — die ersten 800 Zeichen einer
    Unklarheit sagen, was unklar ist, die ersten 80 000 einer Loesung sind die
    Loesung.

    **Und der Tutor erfaehrt es.** Der Vermerk steht im Feld selbst und nicht nur
    in einem Log: Ein abgeschnittener Rechenweg, den niemand als abgeschnitten
    erkennt, ist gefaehrlicher als ein fehlender — der Tutor unterrichtete den
    Rest, als waere er das Ende. Deshalb ist die Marke Klartext in der
    Produktsprache und keine Kennung.

    **Fuer Modul B ist das die letzte Instanz, nicht die erste.**
    `LoesungsModul.loese_text()` weist eine zu lange Modellausgabe schon
    **innerhalb** des Providerzugangs ab (`OracleOutputError("loesung_zu_lang")`)
    und bekommt dafuer einen zweiten Versuch. Erst was auch dann noch zu lang
    ist, kommt hier an.
    """
    if len(text) <= grenze:
        return text
    marke = f"\n\n[truncated by the host: {len(text)} characters exceeded the limit of {grenze}]"
    logger.warning(
        "content truncated",
        extra={
            "event": "inhalt_gekuerzt",
            "reason": feld,
            # Nur Laengen, nie Inhalt: Diese Zeile beschreibt eine Loesung oder
            # eine Aufgabenstelle, und beides gehoert in kein Log.
            "laenge": len(text),
            "grenze": grenze,
        },
    )
    platz = grenze - len(marke)
    if platz <= 0:  # pragma: no cover - nur bei einer Grenze unter Markenlaenge
        return text[:grenze]
    return text[:platz] + marke


class InhaltNichtGefundenError(RuntimeError):
    """Eine Kennung zeigt auf nichts.

    Eine eigene Ausnahme und kein `None`: Wer eine Loesung zu einer Teilaufgabe
    schreibt, die es nicht gibt, hat einen Fehler und keine leere Menge.
    """


class FassungUeberholtError(RuntimeError):
    """Der Lauf, der diese Fassung erzeugt hat, ist ueberholt worden.

    Zwischen dem Beginn des Laufs und seinem Schreibversuch hat ein anderer eine
    Fassung derselben Teilaufgabe geschrieben (Host-Review 30, B-2; Auftrag 30a
    §3). Die Fassung wird **nicht** geschrieben, denn sie wuerde sonst die
    geltende: Ein Lauf, der vor der anderen Fassung begann, kennt den Einwand
    nicht, der sie ausgeloest hat, und haette dieselbe Chance, denselben Fehler
    noch einmal zu machen — die Korrektur laege dann unter ihm.

    **Ein Fehler und kein Rueckgabewert**, weil der Aufrufer sonst pruefen
    *koennte* statt zu muessen. Wer schreibt und den Fall nicht behandelt, soll
    ihn sehen; die zwei Aufrufer, die ihn kennen, fangen ihn und vermerken den
    bezahlten Lauf in `runs`.

    Sie traegt beide Zahlen, weil ein Log ohne sie nicht sagt, **wie weit**
    danebengegriffen wurde — eins ist ein Wettlauf, fuenf ist ein Betriebsproblem.
    """

    def __init__(self, *, teilaufgabe_id: str, erwartet: int, gefunden: int) -> None:
        super().__init__(
            f"Teilaufgabe {teilaufgabe_id!r}: Lauf begann bei sol_counter={erwartet}, "
            f"inzwischen steht er auf {gefunden}."
        )
        self.teilaufgabe_id = teilaufgabe_id
        self.erwartet = erwartet
        self.gefunden = gefunden


@dataclass(frozen=True)
class Aufgabe:
    """Ein Eintrag je hochgeladener Datei. **Kein `exercise_md`** (Redesign §3)."""

    id: str
    user_id: str | None
    source_file: str
    created_at: str
    #: The operator prepared this sheet; no model read it (order 46 §4). **The
    #: column, not the rule**: nothing in this host decides anything by it yet.
    curated: bool = False
    #: How the sheet came in: `upload`, `curated` or `markdown` (order 54 §1).
    #: The console's catalog shows it; **the client realm never does** — the
    #: views of `app/oracle/composition.py` name their fields one by one, and
    #: this is not one of them.
    origin: str = SHEET_FROM_UPLOAD


@dataclass(frozen=True)
class Aufgabeneintrag:
    """Eine Aufgabe, wie die Aufgabenliste sie braucht (Auftrag 37 §2.2).

    Die Aufgabe und die **Zahl** ihrer Teilaufgaben — und nichts, was aus
    `solutions` stammt oder mit einer Loesung wandert. Beides aendert sich nicht,
    wenn Modul B oder C schreibt: Eine Loesung legt keine Teilaufgabe an und
    fasst `exercises` nicht an.
    """

    aufgabe: Aufgabe
    teilaufgaben: int


@dataclass(frozen=True)
class Teilaufgabe:
    """Die adressierbare Einheit des ganzen Systems."""

    id: str
    exercise_id: str
    ordinal: int
    label: str
    subexercise_md: str
    ambiguity: str | None
    symbol_classes: tuple[str, ...]
    sol_counter: int
    created_at: str
    #: The latch of order 46 §6 — per subexercise, and off. On: the palette is
    #: the operator's and final (`Inhalte.extend_symbol_classes`).
    symbol_classes_locked: bool = False


@dataclass(frozen=True)
class CuratedPart:
    """One subexercise of a curated sheet, **with its ids** — the host assigns them,
    and the caller of `create_curated_exercise()` is the one who holds the factory.
    """

    subexercise_id: str
    solution_id: str
    label: str
    subexercise_md: str
    solution_md: str
    symbol_classes: tuple[str, ...] = ()
    symbol_classes_locked: bool = False


@dataclass(frozen=True)
class CuratedSheet:
    """One curated sheet, **with its ids**: what `create_curated_exercises()` writes."""

    exercise_id: str
    source_file: str
    parts: tuple[CuratedPart, ...]


@dataclass(frozen=True)
class MarkdownPart:
    """One subexercise of a markdown sheet, **with its id** — the host assigns it."""

    subexercise_id: str
    label: str
    subexercise_md: str


@dataclass(frozen=True)
class MarkdownSheet:
    """One markdown sheet, **with its ids**: what `create_markdown_exercise()` writes.

    No symbol classes and no ambiguity: no model has read the text, so nothing
    recommends a palette (order 54 §1) and nobody judged it unclear. Modules B
    and C may add classes later, like on any sheet (B-4).
    """

    exercise_id: str
    source_file: str
    parts: tuple[MarkdownPart, ...]


@dataclass(frozen=True)
class PaletteOutcome:
    """What became of the classes a run wanted to add to a palette."""

    classes: tuple[str, ...]
    #: Classes the latch turned away. Empty when it is off — and when the run
    #: wanted nothing the palette did not already have.
    refused: tuple[str, ...] = ()


class CuratedContentError(RuntimeError):
    """A curated sheet or a roll-back was turned away **before** anything was written.

    `reason` is a code; what the caller typed is never part of it.
    """

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class Loesung:
    """Eine Fassung. `solution_json` verlaesst den Host nie Richtung Agent (§7)."""

    id: str
    subexercise_id: str
    version: int
    solution_md: str
    solution_json: str | None
    origin: str
    created_at: str
    #: The sub-conversation that saved this version — set exactly when `origin`
    #: is `agent` (migration step 12), `None` for every other origin.
    sub_conversation_id: str | None = None


class AgentSaveOutcome(StrEnum):
    """What became of one save of the oracle sub-agent (order W1-02 §6.2)."""

    #: A new version was written; it is the one in effect.
    SAVED = "saved"
    #: A version with the same sub-conversation and the same text exists already.
    #: Nothing was written — the platform repeats a request after a 503.
    REPEAT = "repeat"
    #: A curated version is in effect and `reconsult.revise_curated` is off.
    #: Nothing was written; the curated version stays in effect.
    CURATED_KEPT = "curated_kept"


@dataclass(frozen=True)
class AgentSave:
    """The answer of `Inhalte.save_agent_version()`: the outcome and its version.

    `version` is the number of the version the outcome is about: the one just
    written (`SAVED`), the one that already held this text (`REPEAT`), or the
    curated one that stays in effect (`CURATED_KEPT`).
    """

    outcome: AgentSaveOutcome
    version: int


class Inhalte:
    """Schreib- und Lesezugriff auf die vier Tabellen."""

    def __init__(self, datenbank: Datenbank) -> None:
        self._datenbank = datenbank

    # --- Nutzer ---------------------------------------------------------------

    def lege_nutzer_an(self, *, user_id: str, jetzt: datetime, label: str | None = None) -> str:
        self._datenbank.ausfuehren(
            "INSERT INTO users (id, label, created_at) VALUES (?, ?, ?)",
            (user_id, label, jetzt.isoformat()),
        )
        return user_id

    def nutzer(self, user_id: str) -> tuple[str, str | None] | None:
        zeile = self._datenbank.eine_zeile(
            "SELECT id, label FROM users WHERE id = ?", (user_id,)
        )
        return None if zeile is None else (str(zeile["id"]), _text_oder_none(zeile["label"]))

    # --- Aufgaben -------------------------------------------------------------

    def lege_aufgabe_an(
        self, *, aufgabe_id: str, source_file: str, jetzt: datetime, user_id: str | None = None
    ) -> Aufgabe:
        self._datenbank.ausfuehren(
            "INSERT INTO exercises (id, user_id, source_file, created_at) VALUES (?, ?, ?, ?)",
            (aufgabe_id, user_id, source_file, jetzt.isoformat()),
        )
        return Aufgabe(
            id=aufgabe_id,
            user_id=user_id,
            source_file=source_file,
            created_at=jetzt.isoformat(),
        )

    def aufgabe(self, aufgabe_id: str) -> Aufgabe | None:
        zeile = self._datenbank.eine_zeile(
            "SELECT id, user_id, source_file, created_at, curated, origin "
            "FROM exercises WHERE id = ?",
            (aufgabe_id,),
        )
        return None if zeile is None else _zu_aufgabe(zeile)

    def create_markdown_exercise(self, sheet: MarkdownSheet, *, jetzt: datetime) -> Aufgabe:
        """A sheet from Markdown: the exercise and its subexercises — **one
        transaction, and nothing else** (order 54 §1).

        No vision run, no provider run, no solution, **no `runs` row**: nobody
        ran anything, and a row here would make a pasted text look like a model
        run that cost nothing (the reason order 46 §3 gives for curated sheets,
        and it holds here word for word). The origin says what happened:
        `markdown`.

        One transaction for the reason order 46 §5 gives: a refused row leaves
        no half sheet behind — no exercise without its subexercises.

        The texts are checked **before** this is called
        (`app/oracle/markdown_sheet.py`), against the numbers of the reading side;
        the constraints of the table are the last line, not the first.
        """
        if not sheet.parts:
            raise InhaltNichtGefundenError("A markdown sheet needs a subexercise.")
        created_at = jetzt.isoformat()
        try:
            with self._datenbank.transaktion() as verbindung:
                verbindung.execute(
                    "INSERT INTO exercises (id, user_id, source_file, created_at, curated, origin) "
                    "VALUES (?, NULL, ?, ?, 0, ?)",
                    (sheet.exercise_id, sheet.source_file, created_at, SHEET_FROM_MARKDOWN),
                )
                for ordinal, part in enumerate(sheet.parts, start=1):
                    verbindung.execute(
                        "INSERT INTO subexercises (id, exercise_id, ordinal, label, "
                        "subexercise_md, ambiguity, symbol_classes, sol_counter, created_at) "
                        "VALUES (?, ?, ?, ?, ?, NULL, '[]', 0, ?)",
                        (
                            part.subexercise_id,
                            sheet.exercise_id,
                            ordinal,
                            part.label,
                            part.subexercise_md,
                            created_at,
                        ),
                    )
        except sqlite3.IntegrityError as fehler:
            raise InhaltNichtGefundenError(
                f"The markdown sheet was not written: {fehler}. Nothing was kept."
            ) from fehler
        return Aufgabe(
            id=sheet.exercise_id,
            user_id=None,
            source_file=sheet.source_file,
            created_at=created_at,
            origin=SHEET_FROM_MARKDOWN,
        )

    def juengste_aufgaben(self, grenze: int) -> list[Aufgabeneintrag]:
        """Hoechstens `grenze` Aufgaben, die juengste zuerst (Auftrag 37 §2.3).

        **Die Abfrage liest zwei Tabellen und nicht drei.** `exercises` und die
        Zahl der Zeilen in `subexercises` — weder `solutions` noch
        `sol_counter` noch `symbol_classes`. Die Zusicherung der Liste lautet:
        *Kein Feld aendert sich, wenn eine Loesung geschrieben wird.* Sie haelt
        hier nicht, weil jemand daran denkt, sondern weil nichts von dem, was
        eine Loesung schreibt, in dieser Abfrage vorkommt.

        **Die Reihenfolge ist `created_at`, dann die Einfuegereihenfolge.**
        `created_at` ist ISO-8601 in UTC (`SystemClock`), und dort ist die
        lexikografische Ordnung die zeitliche. Zwei Aufgaben mit demselben
        Zeitstempel — im Test die Regel, im Betrieb selten — ordnet `rowid`: Die
        zuletzt angelegte steht vorn. Nach der Kennung zu ordnen hiesse, nach
        einer Zufallszahl zu ordnen.

        **Keine Nutzerzuordnung.** Die Abfrage kennt `user_id` nicht, und das
        ist der Stand fuer Gate L — siehe den Modulkopf von
        `app/oracle/router_client.py` und die Pruefung, die rot wird, sobald
        `user_id` auf dem Client-Weg ankommt.
        """
        return [
            Aufgabeneintrag(aufgabe=_zu_aufgabe(zeile), teilaufgaben=int(zeile["anzahl"]))
            for zeile in self._datenbank.abfragen(
                "SELECT e.id, e.user_id, e.source_file, e.created_at, e.curated, e.origin, "
                "(SELECT COUNT(*) FROM subexercises AS s WHERE s.exercise_id = e.id) "
                "AS anzahl FROM exercises AS e "
                "ORDER BY e.created_at DESC, e.rowid DESC LIMIT ?",
                (grenze,),
            )
        ]

    # --- Teilaufgaben ---------------------------------------------------------

    def lege_teilaufgabe_an(
        self,
        *,
        teilaufgabe_id: str,
        aufgabe_id: str,
        ordinal: int,
        label: str,
        subexercise_md: str,
        jetzt: datetime,
        ambiguity: str | None = None,
        symbol_classes: Sequence[str] = (),
    ) -> Teilaufgabe:
        # **Die Grenze der Spalte, an der Stelle, an der geschrieben wird.**
        # Ohne sie ergibt eine zu lange Unklarheit von Modul A beim spaeteren
        # Lesen HTTP 500 statt `blocked` (Auftrag 29a §3).
        ambiguity = None if ambiguity is None else kuerze(
            ambiguity, MAX_AMBIGUITY, feld="ambiguity"
        )
        try:
            self._datenbank.ausfuehren(
                "INSERT INTO subexercises (id, exercise_id, ordinal, label, subexercise_md, "
                "ambiguity, symbol_classes, sol_counter, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)",
                (
                    teilaufgabe_id,
                    aufgabe_id,
                    ordinal,
                    label,
                    subexercise_md,
                    ambiguity,
                    json.dumps(list(symbol_classes), ensure_ascii=False),
                    jetzt.isoformat(),
                ),
            )
        except sqlite3.IntegrityError as fehler:
            raise InhaltNichtGefundenError(
                f"Teilaufgabe {teilaufgabe_id!r} liess sich nicht anlegen: {fehler}"
            ) from fehler
        return Teilaufgabe(
            id=teilaufgabe_id,
            exercise_id=aufgabe_id,
            ordinal=ordinal,
            label=label,
            subexercise_md=subexercise_md,
            ambiguity=ambiguity,
            symbol_classes=tuple(symbol_classes),
            sol_counter=0,
            created_at=jetzt.isoformat(),
        )

    def subexercise_exists(self, teilaufgabe_id: str) -> bool:
        """Whether this id names a subexercise — **and nothing else** (order 54 §2).

        The one question `POST /api/subexercises/{subexerciseId}/prepare` asks
        before it answers: an unknown id is `404`, like at every client route.
        It reads the key and no column — not `ambiguity`, not `sol_counter`, not
        `solutions`. The query is the same whether a solution exists, a run is
        going, the subexercise is unclear or none of that; what differs between
        those four states is decided **after** the answer has left.
        """
        return (
            self._datenbank.eine_zeile(
                "SELECT 1 FROM subexercises WHERE id = ?", (teilaufgabe_id,)
            )
            is not None
        )

    def teilaufgabe(self, teilaufgabe_id: str) -> Teilaufgabe | None:
        zeile = self._datenbank.eine_zeile(
            "SELECT id, exercise_id, ordinal, label, subexercise_md, ambiguity, "
            "symbol_classes, sol_counter, created_at, symbol_classes_locked "
            "FROM subexercises WHERE id = ?",
            (teilaufgabe_id,),
        )
        return None if zeile is None else _zu_teilaufgabe(zeile)

    def teilaufgaben(self, aufgabe_id: str) -> list[Teilaufgabe]:
        return [
            _zu_teilaufgabe(zeile)
            for zeile in self._datenbank.abfragen(
                "SELECT id, exercise_id, ordinal, label, subexercise_md, ambiguity, "
                "symbol_classes, sol_counter, created_at, symbol_classes_locked "
                "FROM subexercises WHERE exercise_id = ? ORDER BY ordinal",
                (aufgabe_id,),
            )
        ]

    def ergaenze_symbolklassen(
        self, teilaufgabe_id: str, klassen: Sequence[str]
    ) -> tuple[str, ...]:
        """Modul B **ergaenzt**, es ersetzt nicht (`FEATURE-MATH-SYMBOLS.md` §4).

        Eine Klasse, die A gesehen hat und B nicht braucht, bleibt: Die Palette
        darf grosszuegiger sein als der Loesungsweg, nur nicht enger als die
        Aufgabe. Die Reihenfolge bleibt stabil, damit zwei Laeufe vergleichbar
        sind.

        Since order 46 this is `extend_symbol_classes()` without its second
        answer — one way of writing, not two. Whoever has a run to record the
        refusal on calls that one.
        """
        return self.extend_symbol_classes(teilaufgabe_id, klassen).classes

    def extend_symbol_classes(
        self, teilaufgabe_id: str, klassen: Sequence[str]
    ) -> PaletteOutcome:
        """Adds to the palette — **unless the operator has locked it** (order 46 §6).

        Latch off: as ever, append what is new. Latch on: the operator's palette
        is **final**; nothing is added, and what the run wanted to add comes back
        as `refused`, so that the caller can record it on the run
        (`runs.notes`). Refused and recorded, not dropped:

        > Eine Einschränkung, die man sieht, ist eine didaktische Entscheidung.
        > Eine, die man nicht sieht, ist ein Fehler, den niemand findet.
        >
        > — order 46 §6, quoted

        The latch is read **in the transaction that would write**: a latch set
        between a separate read and the write would otherwise be overrun.
        """
        with self._datenbank.transaktion() as verbindung:
            zeile = verbindung.execute(
                "SELECT symbol_classes, symbol_classes_locked FROM subexercises WHERE id = ?",
                (teilaufgabe_id,),
            ).fetchone()
            if zeile is None:
                raise InhaltNichtGefundenError(f"Teilaufgabe {teilaufgabe_id!r} gibt es nicht.")
            vorhanden: list[str] = list(json.loads(str(zeile["symbol_classes"])))
            wanted = [klasse for klasse in dict.fromkeys(klassen) if klasse not in vorhanden]
            if bool(zeile["symbol_classes_locked"]):
                return PaletteOutcome(classes=tuple(vorhanden), refused=tuple(wanted))
            vorhanden.extend(wanted)
            verbindung.execute(
                "UPDATE subexercises SET symbol_classes = ? WHERE id = ?",
                (json.dumps(vorhanden, ensure_ascii=False), teilaufgabe_id),
            )
        return PaletteOutcome(classes=tuple(vorhanden))

    def set_symbol_latch(self, teilaufgabe_id: str, *, locked: bool) -> Teilaufgabe:
        """Sets the latch of **one** subexercise. One column of one row."""
        with self._datenbank.transaktion() as verbindung:
            geaendert = verbindung.execute(
                "UPDATE subexercises SET symbol_classes_locked = ? WHERE id = ?",
                (int(locked), teilaufgabe_id),
            ).rowcount
            if geaendert != 1:
                raise InhaltNichtGefundenError(f"Teilaufgabe {teilaufgabe_id!r} gibt es nicht.")
        gelesen = self.teilaufgabe(teilaufgabe_id)
        if gelesen is None:  # pragma: no cover - the row was updated a line above
            raise InhaltNichtGefundenError(f"Teilaufgabe {teilaufgabe_id!r} gibt es nicht.")
        return gelesen

    # --- Curated content (order 46) ---------------------------------------------

    def create_curated_exercises(
        self, sheets: Sequence[CuratedSheet], *, jetzt: datetime
    ) -> list[Aufgabe]:
        """Sheets the operator prepared: per sheet the exercise, its subexercises,
        and per subexercise **one version with `origin = curated`** — three
        tables, **one transaction for everything handed in**.

        > Aus *„ein abgewiesener Wert verändert nichts"* wird *„eine abgewiesene
        > Aufgabe hinterlässt kein halbes Blatt"*. Eine Transaktion je Route.
        >
        > — order 46 §5, quoted

        If the last insert of the last part of the last sheet fails, **nothing**
        stays: no exercise without subexercises, no subexercise without its
        solution — and, for a course package, no half package.

        **No `runs` row, and that is the point** (order 46 §3): no model ran. A
        row here would make a typed solution look like a model run that cost
        nothing.

        **A text over the limit is refused, not cut** — unlike a model's output
        (`kuerze`): there a paid run would be lost; here a person is at the
        keyboard and can be told. A teacher's solution cut in silence would be
        taught to the end of the cut.
        """
        if not sheets:
            raise CuratedContentError("no_sheet", "There is no sheet to create.")
        for sheet in sheets:
            if not sheet.parts:
                raise CuratedContentError(
                    "no_subexercise", "A curated sheet needs a subexercise."
                )
            for part in sheet.parts:
                if len(part.solution_md) > MAX_SOLUTION_MD:
                    raise CuratedContentError(
                        "solution_too_long",
                        f"A solution exceeds the limit of {MAX_SOLUTION_MD} characters.",
                    )
        created_at = jetzt.isoformat()
        try:
            self._write_curated(sheets, created_at)
        except sqlite3.IntegrityError as fehler:
            # The transaction is rolled back **before** this line is reached
            # (`Datenbank.transaktion`): whatever insert failed, nothing of any
            # sheet stays. Said as a refusal, not raised as a 500 — the database
            # is consistent, and the caller can be told to try again. The
            # constraint's name is self-made metadata (a table and a column),
            # never a text somebody typed.
            raise CuratedContentError(
                "sheet_not_written", f"The database refused a row: {fehler}. Nothing was kept."
            ) from fehler
        return [
            Aufgabe(
                id=sheet.exercise_id,
                user_id=None,
                source_file=sheet.source_file,
                created_at=created_at,
                curated=True,
                origin=SHEET_CURATED,
            )
            for sheet in sheets
        ]

    def _write_curated(self, sheets: Sequence[CuratedSheet], created_at: str) -> None:
        """Every row of every sheet, in **one** transaction. See the caller."""
        with self._datenbank.transaktion() as verbindung:
            for sheet in sheets:
                # Since order 54 the sheet names its origin as well: the column
                # of step 8 would otherwise read its default, `upload`, for a
                # sheet no file went into.
                verbindung.execute(
                    "INSERT INTO exercises (id, user_id, source_file, created_at, curated, origin) "
                    "VALUES (?, NULL, ?, ?, 1, ?)",
                    (sheet.exercise_id, sheet.source_file, created_at, SHEET_CURATED),
                )
                for ordinal, part in enumerate(sheet.parts, start=1):
                    verbindung.execute(
                        "INSERT INTO subexercises (id, exercise_id, ordinal, label, "
                        "subexercise_md, ambiguity, symbol_classes, sol_counter, created_at, "
                        "symbol_classes_locked) VALUES (?, ?, ?, ?, ?, NULL, ?, 0, ?, ?)",
                        (
                            part.subexercise_id,
                            sheet.exercise_id,
                            ordinal,
                            part.label,
                            part.subexercise_md,
                            json.dumps(list(part.symbol_classes), ensure_ascii=False),
                            created_at,
                            int(part.symbol_classes_locked),
                        ),
                    )
                    _insert_version(
                        verbindung,
                        loesung_id=part.solution_id,
                        teilaufgabe_id=part.subexercise_id,
                        version=1,
                        solution_md=part.solution_md,
                        solution_json=None,
                        origin=CURATED,
                        created_at=created_at,
                    )

    def curated_exercises(self) -> list[Aufgabe]:
        """Every curated sheet, **the oldest first** — the order a course package
        is written in, so that importing it lays the sheets down in the same
        order again. `rowid` settles equal time stamps, as in `juengste_aufgaben`.
        """
        return [
            _zu_aufgabe(zeile)
            for zeile in self._datenbank.abfragen(
                "SELECT id, user_id, source_file, created_at, curated, origin FROM exercises "
                "WHERE curated = 1 ORDER BY created_at, rowid"
            )
        ]

    def latest_curated_version(self, teilaufgabe_id: str) -> Loesung | None:
        """The youngest version **a person wrote** — not the youngest version.

        What a course package carries is the teacher's content. A model revision
        on top of it belongs to this instance and its runs, not to the course.
        """
        zeile = self._datenbank.eine_zeile(
            "SELECT id, subexercise_id, version, solution_md, solution_json, origin, "
            "created_at, sub_conversation_id FROM solutions WHERE subexercise_id = ? "
            "AND origin = ? ORDER BY version DESC LIMIT 1",
            (teilaufgabe_id, CURATED),
        )
        return None if zeile is None else _zu_loesung(zeile)

    def roll_back_to_curated(
        self, *, teilaufgabe_id: str, version: int, loesung_id: str, jetzt: datetime
    ) -> Loesung:
        """Takes a model revision back — as a **new version** with the old text and
        `origin = curated`. **Nothing is deleted** (order 46 §7.3, §11).

        > Wer löscht, fasst über Kaskaden Tabellen an, die sein Eintrag nicht
        > nennt, und braucht eine dritte Art. Es bleibt bei zwei.
        >
        > — order 46 §7.3, quoted

        The revision stays in the chain, visible with the run that caused it;
        the youngest version is delivered, and that is the teacher's again.

        Only a **curated** version can be rolled back to: the new row says
        `curated`, and with the text of a model it would be the quiet lie the
        third origin exists against. A version that is already the youngest is
        refused too — the row would change nothing and look like an event.
        """
        with self._datenbank.transaktion() as verbindung:
            ziel = verbindung.execute(
                "SELECT solution_md, solution_json, origin FROM solutions "
                "WHERE subexercise_id = ? AND version = ?",
                (teilaufgabe_id, version),
            ).fetchone()
            if ziel is None:
                raise InhaltNichtGefundenError(
                    f"Teilaufgabe {teilaufgabe_id!r} hat keine Fassung {version}."
                )
            if str(ziel["origin"]) != CURATED:
                raise CuratedContentError(
                    "version_not_curated", "Only a curated version can be rolled back to."
                )
            stand = int(
                verbindung.execute(
                    "SELECT sol_counter FROM subexercises WHERE id = ?", (teilaufgabe_id,)
                ).fetchone()["sol_counter"]
            )
            if version == stand:
                raise CuratedContentError(
                    "version_already_in_effect", "This version is the one in effect."
                )
            _insert_version(
                verbindung,
                loesung_id=loesung_id,
                teilaufgabe_id=teilaufgabe_id,
                version=stand + 1,
                solution_md=str(ziel["solution_md"]),
                solution_json=_text_oder_none(ziel["solution_json"]),
                origin=CURATED,
                created_at=jetzt.isoformat(),
            )
        geschrieben = self.juengste_loesung(teilaufgabe_id)
        if geschrieben is None:  # pragma: no cover - the version was written a line above
            raise InhaltNichtGefundenError(f"Teilaufgabe {teilaufgabe_id!r} hat keine Fassung.")
        return geschrieben

    # --- Loesungen ------------------------------------------------------------

    def schreibe_loesung(
        self,
        *,
        loesung_id: str,
        teilaufgabe_id: str,
        solution_md: str,
        origin: str,
        jetzt: datetime,
        solution_json: str | None = None,
        erwarteter_stand: int | None = None,
    ) -> Loesung:
        """Legt die naechste Fassung an und zaehlt `sol_counter` in einem Zug hoch.

        `solution_md` wird auf `MAX_SOLUTION_MD` gekuerzt — dieselbe Zahl, die das
        Antwortmodell bindet. Fuer Modul B ist das die letzte Instanz (sein
        Providerzugang weist eine zu lange Ausgabe schon als Wiederholgrund ab);
        fuer Modul C, das ab Auftrag 30 eigene Fassungen schreibt, ist es die
        einzige.

        ## `erwarteter_stand` — die juengste Fassung ist die zuletzt **begonnene**

        Wer ihn angibt, sagt: *So stand `sol_counter`, als mein Lauf begann.*
        Steht er beim Schreiben anders, hat inzwischen ein anderer geschrieben,
        und diese Fassung wird **nicht** angelegt — `FassungUeberholtError`
        (Auftrag 30a §3). Ohne Angabe wird nicht geprueft; jeder Aufrufer, der
        keinen Lauf hinter sich hat (Werkzeuge, Testaufbauten), schreibt wie
        bisher.

        **Der Vergleich steht hier und nicht beim Aufrufer**, und das ist die
        ganze Zusicherung: Lesen, Vergleichen, Schreiben und Hochzaehlen liegen
        in **einer** Transaktion, die seit Auftrag 30a `IMMEDIATE` beginnt. Ein
        Aufrufer, der `juengste_loesung()` liest und danach schreibt, haette
        zwischen beidem eine Luecke — und genau die soll geschlossen werden.

        **Die Regel spricht ueber Laeufe, nicht ueber Module.** Sie kennt weder
        `origin` noch den Aufrufer: Auch eine Rueckfrage, deren Lauf vor einem
        Solve begann, ueberschreibt ihn nicht.
        """
        solution_md = kuerze(solution_md, MAX_SOLUTION_MD, feld="solution_md")
        if origin not in READABLE_ORIGINS:
            raise InhaltNichtGefundenError(
                f"origin {origin!r} ist unbekannt; zulaessig sind {', '.join(READABLE_ORIGINS)}."
            )
        if origin not in WRITABLE_ORIGINS:
            if origin == AGENT:
                # An agent version carries its sub-conversation, and the rule of
                # order W1-02 §6.2 (repetition, curated) — `save_agent_version()`.
                raise InhaltNichtGefundenError(
                    "origin 'agent' is written by save_agent_version() only."
                )
            # Readable, because old versions carry it — but nothing writes it
            # any more. Today no origin takes this branch.
            raise InhaltNichtGefundenError(
                f"origin {origin!r} is readable only; nothing writes it through "
                f"schreibe_loesung()."
            )
        with self._datenbank.transaktion() as verbindung:
            zeile = verbindung.execute(
                "SELECT sol_counter FROM subexercises WHERE id = ?", (teilaufgabe_id,)
            ).fetchone()
            if zeile is None:
                raise InhaltNichtGefundenError(f"Teilaufgabe {teilaufgabe_id!r} gibt es nicht.")
            stand = int(zeile["sol_counter"])
            if erwarteter_stand is not None and stand != erwarteter_stand:
                raise FassungUeberholtError(
                    teilaufgabe_id=teilaufgabe_id,
                    erwartet=erwarteter_stand,
                    gefunden=stand,
                )
            naechste = stand + 1
            _insert_version(
                verbindung,
                loesung_id=loesung_id,
                teilaufgabe_id=teilaufgabe_id,
                version=naechste,
                solution_md=solution_md,
                solution_json=solution_json,
                origin=origin,
                created_at=jetzt.isoformat(),
            )
        return Loesung(
            id=loesung_id,
            subexercise_id=teilaufgabe_id,
            version=naechste,
            solution_md=solution_md,
            solution_json=solution_json,
            origin=origin,
            created_at=jetzt.isoformat(),
        )

    def save_agent_version(
        self,
        *,
        loesung_id: str,
        teilaufgabe_id: str,
        solution_md: str,
        sub_conversation_id: str,
        jetzt: datetime,
        may_revise_curated: Callable[[], bool],
    ) -> AgentSave:
        """**The write path of `POST /save-solution`** — the rule of order W1-02 §6.2.

        Every accepted save becomes a new version, and the youngest is in effect.
        Two cases write nothing, and both are decided **here, in the transaction
        that would write** — not by a caller that reads first and writes later:

        1. **A repetition.** A version with the same `sub_conversation_id` and
           the same text exists — any version, not only the youngest. The
           platform repeats a request it got a 503 for (spike W0-03); the
           repetition must not count twice, and a late repetition must not put an
           older text back in front of a correction that came after it. A
           different text from the same sub-conversation is a new version (a
           correction, a reconsult).
        2. **A curated version in effect.** The youngest version is `curated`
           and `may_revise_curated()` says no — the configuration row
           `reconsult.revise_curated`, the same one module C reads. It is asked
           only in that case, inside the transaction, so a value outside its
           range ends the save loudly and leaves nothing behind.

        The repetition is decided first: the answer to a repeated request is the
        answer the first one got.

        **Concurrent saves** of one subexercise are serialized by the
        transaction (`BEGIN IMMEDIATE`, `Datenbank.transaktion`): each reads the
        counter after the previous one committed, so versions are numbered
        without a gap and without a double. There is no `erwarteter_stand`: an
        agent save is not a run that began earlier — it **is** the newest word.

        The text is cut to `MAX_SOLUTION_MD` first, like every model output
        (`kuerze`), and compared after the cut: a repeated over-long text meets
        the cut text it left the first time.

        `InhaltNichtGefundenError` for an unknown subexercise; nothing is written.
        """
        solution_md = kuerze(solution_md, MAX_SOLUTION_MD, feld="solution_md")
        with self._datenbank.transaktion() as verbindung:
            zeile = verbindung.execute(
                "SELECT sol_counter FROM subexercises WHERE id = ?", (teilaufgabe_id,)
            ).fetchone()
            if zeile is None:
                raise InhaltNichtGefundenError(f"Teilaufgabe {teilaufgabe_id!r} gibt es nicht.")
            stand = int(zeile["sol_counter"])
            same = verbindung.execute(
                "SELECT version FROM solutions WHERE subexercise_id = ? "
                "AND sub_conversation_id = ? AND solution_md = ? "
                "ORDER BY version DESC LIMIT 1",
                (teilaufgabe_id, sub_conversation_id, solution_md),
            ).fetchone()
            if same is not None:
                return AgentSave(outcome=AgentSaveOutcome.REPEAT, version=int(same["version"]))
            in_effect = verbindung.execute(
                "SELECT origin FROM solutions WHERE subexercise_id = ? AND version = ?",
                (teilaufgabe_id, stand),
            ).fetchone()
            if (
                in_effect is not None
                and str(in_effect["origin"]) == CURATED
                and not may_revise_curated()
            ):
                return AgentSave(outcome=AgentSaveOutcome.CURATED_KEPT, version=stand)
            _insert_version(
                verbindung,
                loesung_id=loesung_id,
                teilaufgabe_id=teilaufgabe_id,
                version=stand + 1,
                solution_md=solution_md,
                solution_json=None,
                origin=AGENT,
                created_at=jetzt.isoformat(),
                sub_conversation_id=sub_conversation_id,
            )
        return AgentSave(outcome=AgentSaveOutcome.SAVED, version=stand + 1)

    def juengste_loesung(self, teilaufgabe_id: str) -> Loesung | None:
        """Die geltende Fassung. Mehrere sind vorgesehen; die juengste gilt (§5)."""
        zeile = self._datenbank.eine_zeile(
            "SELECT id, subexercise_id, version, solution_md, solution_json, origin, "
            "created_at, sub_conversation_id FROM solutions WHERE subexercise_id = ? "
            "ORDER BY version DESC LIMIT 1",
            (teilaufgabe_id,),
        )
        return None if zeile is None else _zu_loesung(zeile)

    def loesungen(self, teilaufgabe_id: str) -> list[Loesung]:
        return [
            _zu_loesung(zeile)
            for zeile in self._datenbank.abfragen(
                "SELECT id, subexercise_id, version, solution_md, solution_json, origin, "
                "created_at, sub_conversation_id FROM solutions WHERE subexercise_id = ? "
                "ORDER BY version",
                (teilaufgabe_id,),
            )
        ]


def _insert_version(
    verbindung: sqlite3.Connection,
    *,
    loesung_id: str,
    teilaufgabe_id: str,
    version: int,
    solution_md: str,
    solution_json: str | None,
    origin: str,
    created_at: str,
    sub_conversation_id: str | None = None,
) -> None:
    """**The one place a version comes into being** — the row and the counter.

    Inside the caller's transaction, never one of its own: a solve, a reconsult,
    a curated sheet and a roll-back all write a version, and each of them has
    something else that must stand or fall with it. Since order 46 there are four
    callers; two statements copied four times would be four chances for the
    counter and the chain to disagree. Since order W1-02 a fifth, the agent save,
    and the only one that passes `sub_conversation_id`.

    The column of step 12 is named only when it is set: every other writer
    inserts the columns it inserted before that step, so an older schema a
    proof builds by hand takes their rows as it did (the column reads `NULL`,
    which is what the `CHECK` of step 12 demands for them anyway).
    """
    if sub_conversation_id is None:
        verbindung.execute(
            "INSERT INTO solutions (id, subexercise_id, version, solution_md, "
            "solution_json, origin, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (loesung_id, teilaufgabe_id, version, solution_md, solution_json, origin, created_at),
        )
    else:
        verbindung.execute(
            "INSERT INTO solutions (id, subexercise_id, version, solution_md, "
            "solution_json, origin, created_at, sub_conversation_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                loesung_id,
                teilaufgabe_id,
                version,
                solution_md,
                solution_json,
                origin,
                created_at,
                sub_conversation_id,
            ),
        )
    verbindung.execute(
        "UPDATE subexercises SET sol_counter = ? WHERE id = ?", (version, teilaufgabe_id)
    )


def _zu_aufgabe(zeile: sqlite3.Row) -> Aufgabe:
    return Aufgabe(
        id=str(zeile["id"]),
        user_id=_text_oder_none(zeile["user_id"]),
        source_file=str(zeile["source_file"]),
        created_at=str(zeile["created_at"]),
        curated=bool(zeile["curated"]),
        origin=str(zeile["origin"]),
    )


def _zu_teilaufgabe(zeile: sqlite3.Row) -> Teilaufgabe:
    return Teilaufgabe(
        id=str(zeile["id"]),
        exercise_id=str(zeile["exercise_id"]),
        ordinal=int(zeile["ordinal"]),
        label=str(zeile["label"]),
        subexercise_md=str(zeile["subexercise_md"]),
        ambiguity=_text_oder_none(zeile["ambiguity"]),
        symbol_classes=tuple(json.loads(str(zeile["symbol_classes"]))),
        sol_counter=int(zeile["sol_counter"]),
        created_at=str(zeile["created_at"]),
        symbol_classes_locked=bool(zeile["symbol_classes_locked"]),
    )


def _zu_loesung(zeile: sqlite3.Row) -> Loesung:
    return Loesung(
        id=str(zeile["id"]),
        subexercise_id=str(zeile["subexercise_id"]),
        version=int(zeile["version"]),
        solution_md=str(zeile["solution_md"]),
        solution_json=_text_oder_none(zeile["solution_json"]),
        origin=str(zeile["origin"]),
        created_at=str(zeile["created_at"]),
        sub_conversation_id=_text_oder_none(zeile["sub_conversation_id"]),
    )


def _text_oder_none(wert: object) -> str | None:
    return None if wert is None else str(wert)
