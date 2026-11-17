"""`runs` — je Providerlauf eine Zeile. Der eine Verbraucher, der schon schreibt.

## Warum es das gibt

Bis hierher schrieb kein Codepfad Anfrage, Antwort, Tokenverbrauch oder Dauer
irgendwohin; nach einem Neustart war alles weg (Redesign §8). Ohne Transkripte
gibt es kein Prompt-Feintuning — und Linos Tuning-Sessions liegen unmittelbar
hinter den Auftraegen 28 und 29.

## Zwei harte Grenzen

**Kein Transkript verlaesst je den Host ueber HTTP.** Eine `runs`-Zeile zu einem
Solve enthaelt die Loesung im Klartext. Es gibt keine Route, die sie ausliefert,
und `tests/contract/test_kein_transkript_ueber_http.py` weist das **positiv**
nach — ueber die tatsaechliche Routenliste der gebauten App, mit einer
Gegenprobe, die eine solche Route baut und dabei rot wird.

**Kein Secret in einer Zeile.** Kein Providerschluessel, kein Bearer, auch nicht
gekuerzt, auch nicht als Laenge. Diese Datei bekommt beides gar nicht erst zu
sehen: Sie nimmt Modul, Prompt-Hash, Modellkennung, die **gerenderten** Bloecke,
die Rohantwort, Zahlen und einen Fehlergrund entgegen. Der Systemprompt ist
nicht darunter — er steht in `prompts`, und die Zeile nennt ihn ueber Kennung,
Fassung und Hash.

## Warum synchron geschrieben wird

Ein `INSERT` von wenigen Kilobyte in eine lokale SQLite-Datei liegt im
Mikrosekundenbereich; der Providerlauf davor hat Sekunden gedauert. Eine
Warteschlange mit Hintergrundschreiber waere schneller messbar und schlechter:
Sie verliert beim Shutdown genau die Zeilen, deren Lauf gerade interessant war.

## Warum ein Fehlschlag beim Schreiben den Lauf nicht beendet

Ein bezahlter Providerlauf ist wertvoller als sein Protokoll. Faellt das
Schreiben aus — volle Platte, gesperrte Datei —, wird das laut geloggt und der
Lauf laeuft zu Ende. Andersherum waere die Nachvollziehbarkeit eine neue
Fehlerquelle im Betrieb.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.core.ids import Clock, IdFactory
from app.core.logging import get_logger
from app.storage.datenbank import Datenbank
from app.storage.promptspeicher import PromptResolver

logger = get_logger("tih.transkript")

#: Praefix der Laufkennung.
RUN_ID_PREFIX = "run"

#: Was in `prompt_id` steht, wenn der gesendete Systemprompt in `prompts` nicht
#: vorkommt — etwa bei einem Lauf gegen eine Fassung, die nur als Datei
#: existiert. Ein Platzhalter und keine Auslassung: Die Zeile bleibt vollstaendig
#: und der Hash daneben sagt trotzdem genau, was lief.
UNBEKANNTER_PROMPT = "unbekannt"


@dataclass
class Laufprotokoll:
    """Alles, was ein Providerlauf hinterlaesst.

    Dieselben Felder wie `Lauf` in der Einzellauf-CLI (Bericht 25a §14.2) — die
    CLI hat das Protokoll vorweggenommen, hier bekommt es seinen Ort.

    Ein `dataclass` und kein Vertragsmodell: Es ueberquert keine HTTP-Grenze.
    """

    modul: str
    model_id: str
    prompt_hash: str
    request_blocks: list[str] = field(default_factory=list)
    raw_response: dict[str, Any] | None = None
    parsed_ok: bool | None = None
    usage: Mapping[str, int | None] | None = None
    duration_ms: float = 0.0
    error: str | None = None
    subexercise_id: str | None = None
    solution_id: str | None = None
    #: Wer den Lauf bezahlt hat (Auftrag 28a §3). `None` heisst „ohne benannten
    #: Nutzer" — die Zeile zaehlt dann gegen die globale Notbremse, aber gegen
    #: kein Nutzerkontingent.
    user_id: str | None = None
    #: Beobachtungen ueber den Lauf, die kein Fehler sind (Auftrag 28 §5.1):
    #: verworfene Symbolklassen, die gelieferte Sprache des Klassenblocks.
    #: Eine Liste, weil der Aufrufer sie waehrend des Laufs fuellt.
    notes: list[str] = field(default_factory=list)
    #: The request during which this attempt ran (migration step 5) — read from
    #: the context by the gateway, `None` when there was no request. A
    #: correlation aid, never an identity: see `current_request_id`.
    #:
    #: There is deliberately no `exercise_id` here. For B and C the writer takes
    #: it from the subexercise in the same statement, so the two anchors cannot
    #: disagree; for A it does not exist yet when the row is written
    #: (`Transkriptschreiber.link_exercise`).
    request_id: str | None = None


@dataclass(frozen=True)
class Laufzeile:
    """Eine `runs`-Zeile beim Lesen. Fuer Werkzeuge und Berichte, nie fuer HTTP."""

    id: str
    module: str
    subexercise_id: str | None
    solution_id: str | None
    user_id: str | None
    prompt_id: str
    prompt_version: int | None
    prompt_hash: str
    model_id: str
    request_blocks: tuple[str, ...]
    raw_response: dict[str, Any] | None
    parsed_ok: bool | None
    usage: dict[str, Any] | None
    duration_ms: float
    error: str | None
    notes: tuple[str, ...]
    created_at: str
    #: Since migration step 5. `None` for a run without a request (single-run
    #: CLI) and for every row older than the step. Foreign input — nothing may
    #: depend on it.
    request_id: str | None = None
    #: Since migration step 5. `None` when the run produced no sheet and belongs
    #: to no subexercise, or when the row is older than the step.
    exercise_id: str | None = None


class Transkriptschreiber:
    """Schreibt `runs`. Die einzige Klasse, die diese Tabelle fuellt."""

    def __init__(
        self, datenbank: Datenbank, *, ids: IdFactory, clock: Clock
    ) -> None:
        self._datenbank = datenbank
        self._ids = ids
        self._clock = clock
        self._prompts = PromptResolver(datenbank)

    def schreibe(self, protokoll: Laufprotokoll) -> str | None:
        """Legt eine Zeile an und liefert ihre Kennung — oder `None` bei Ausfall.

        Wirft nie. Ein Providerlauf ist bezahlt, sein Protokoll ist es nicht.
        """
        try:
            return self._schreibe(protokoll)
        except Exception:  # noqa: BLE001 - ein Protokollausfall darf keinen Lauf beenden
            logger.warning(
                "Transkript nicht geschrieben",
                extra={"event": "transkript_ausfall", "reason": "write_failed"},
            )
            return None

    def ergaenze_notiz(self, lauf_id: str, notiz: str) -> None:
        """Traegt eine Beobachtung an einer **schon geschriebenen** Zeile nach.

        Es gibt genau einen Grund dafuer, und er ist kein Nachtraeglichkeits-
        komfort: **Was mit dem Ergebnis eines Laufs geschieht, entscheidet sich
        nach seiner Zeile.** Die Zeile entsteht, wenn der Providerlauf fertig
        ist — der Schreibversuch auf `solutions` kommt danach. Wird die Fassung
        dabei verworfen, weil ein anderer inzwischen geschrieben hat (Auftrag
        30a §3), waere die Zeile ohne diesen Nachtrag ein bezahlter Lauf ohne
        Grund: `runs` traegt seine Kosten, aber nicht, dass sein Ergebnis nie
        gegolten hat.

        **Angehaengt und nicht ersetzt**, damit ein Nachtrag die Beobachtungen
        der Ausgabepruefung nicht ueberschreibt.

        **Keine zweite Zeile**, sondern ein Nachtrag an der ersten: Jede
        `runs`-Zeile ist fuer den Kostendeckel ein bezahlter Lauf
        (`Laufzaehler`). Eine Zeile fuer den Verwurf hiesse, dass ein einziger
        Lauf zweimal gegen das Kontingent zaehlt.

        Wirft nie, aus demselben Grund wie `schreibe()`: Ein Protokollausfall
        darf keinen Anwendungsfall beenden.
        """
        try:
            with self._datenbank.transaktion() as verbindung:
                zeile = verbindung.execute(
                    "SELECT notes FROM runs WHERE id = ?", (lauf_id,)
                ).fetchone()
                if zeile is None:
                    raise LookupError(lauf_id)
                roh = zeile["notes"]
                vorhanden: list[str] = [] if roh is None else list(json.loads(str(roh)))
                vorhanden.append(notiz)
                verbindung.execute(
                    "UPDATE runs SET notes = ? WHERE id = ?",
                    (json.dumps(vorhanden, ensure_ascii=False), lauf_id),
                )
        except Exception:  # noqa: BLE001 - ein Protokollausfall darf keinen Lauf beenden
            logger.warning(
                "Transkriptnotiz nicht geschrieben",
                extra={"event": "transkript_ausfall", "reason": "note_failed"},
            )

    def link_exercise(self, run_ids: Sequence[str], exercise_id: str) -> None:
        """Attaches the rows of a run to the sheet it created — module A.

        An A run creates the exercise, so its rows are written before there is
        an exercise to name (migration step 5). This is the moment the id
        becomes known. The caller passes **every** attempt of the run: a failed
        first attempt was paid for, and what a sheet cost has to include it.

        Only a row without an exercise is touched (`exercise_id IS NULL`): an
        anchor, once set, does not move.

        One transaction, and it never raises, for the same reason as
        `schreibe()`: a lost link is a transcript failure, logged loudly, and must
        not undo a sheet that has already been written.
        """
        if not run_ids:
            return
        try:
            with self._datenbank.transaktion() as verbindung:
                verbindung.executemany(
                    "UPDATE runs SET exercise_id = ? WHERE id = ? AND exercise_id IS NULL",
                    [(exercise_id, run_id) for run_id in run_ids],
                )
        except Exception:  # noqa: BLE001 - a transcript failure must not end a use case
            logger.warning(
                "transcript not linked to its exercise",
                extra={"event": "transkript_ausfall", "reason": "exercise_link_failed"},
            )

    def link_solution(self, run_id: str, solution_id: str) -> None:
        """Attaches a run to the version it produced — modules B and C (order 46 §7.2).

        The column has existed since step 1 and **nobody wrote it**: the row of a
        run is written when the provider run ends, the version afterwards, so at
        the moment of writing there is no solution id to name. This is the
        moment it becomes known — the same shape as `link_exercise()`.

        It is what lets the console say *which run caused this model revision*
        (and through `request_id` which request). Only the successful attempt is
        linked: a failed first attempt produced no version.

        An anchor, once set, does not move (`solution_id IS NULL`). Never raises,
        for the reason `schreibe()` gives: a lost link is a transcript failure
        and must not undo a version that has been written.
        """
        try:
            with self._datenbank.transaktion() as verbindung:
                verbindung.execute(
                    "UPDATE runs SET solution_id = ? WHERE id = ? AND solution_id IS NULL",
                    (solution_id, run_id),
                )
        except Exception:  # noqa: BLE001 - a transcript failure must not end a use case
            logger.warning(
                "transcript not linked to its solution",
                extra={"event": "transkript_ausfall", "reason": "solution_link_failed"},
            )

    def _schreibe(self, protokoll: Laufprotokoll) -> str:
        zeile = self._prompts.nach_hash(protokoll.prompt_hash)
        lauf_id = self._ids.new_id(RUN_ID_PREFIX)
        # `exercise_id` is read from the subexercise **in the same statement**
        # (migration step 5): the row stores both anchors, and they cannot
        # disagree. No subexercise, no exercise — module A gets its exercise
        # afterwards, from `link_exercise()`.
        self._datenbank.ausfuehren(
            "INSERT INTO runs (id, module, subexercise_id, solution_id, user_id, "
            "prompt_id, prompt_version, prompt_hash, model_id, request_blocks, "
            "raw_response, parsed_ok, usage, duration_ms, error, notes, created_at, "
            "request_id, exercise_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
            "(SELECT exercise_id FROM subexercises WHERE id = ?))",
            (
                lauf_id,
                protokoll.modul,
                protokoll.subexercise_id,
                protokoll.solution_id,
                protokoll.user_id,
                zeile.prompt_id if zeile is not None else UNBEKANNTER_PROMPT,
                zeile.version if zeile is not None else None,
                protokoll.prompt_hash,
                protokoll.model_id,
                json.dumps(protokoll.request_blocks, ensure_ascii=False),
                None
                if protokoll.raw_response is None
                else json.dumps(protokoll.raw_response, ensure_ascii=False, sort_keys=True),
                None if protokoll.parsed_ok is None else int(protokoll.parsed_ok),
                None
                if protokoll.usage is None
                else json.dumps(dict(protokoll.usage), ensure_ascii=False, sort_keys=True),
                protokoll.duration_ms,
                protokoll.error,
                None
                if not protokoll.notes
                else json.dumps(list(protokoll.notes), ensure_ascii=False),
                self._clock.now().isoformat(),
                protokoll.request_id,
                protokoll.subexercise_id,
            ),
        )
        return lauf_id


class Transkripte:
    """Lesezugriff — fuer `tools/datenbank` und fuer Tests. Nie fuer eine Route."""

    def __init__(self, datenbank: Datenbank) -> None:
        self._datenbank = datenbank

    def letzte(self, grenze: int = 20, *, modul: str | None = None) -> list[Laufzeile]:
        if modul is None:
            zeilen = self._datenbank.abfragen(
                "SELECT * FROM runs ORDER BY created_at DESC, id DESC LIMIT ?",
                (grenze,),
            )
        else:
            zeilen = self._datenbank.abfragen(
                "SELECT * FROM runs WHERE module = ? ORDER BY created_at DESC, id DESC LIMIT ?",
                (modul, grenze),
            )
        return [_zu_laufzeile(zeile) for zeile in zeilen]

    def eine(self, lauf_id: str) -> Laufzeile | None:
        zeile = self._datenbank.eine_zeile("SELECT * FROM runs WHERE id = ?", (lauf_id,))
        return None if zeile is None else _zu_laufzeile(zeile)

    def anzahl(self) -> int:
        zeile = self._datenbank.eine_zeile("SELECT COUNT(*) AS anzahl FROM runs")
        return 0 if zeile is None else int(zeile["anzahl"])

    def fuer_teilaufgabe(self, subexercise_id: str) -> list[Laufzeile]:
        """Jeder Lauf, der an **dieser** Teilaufgabe haengt — Modul B und C.

        Fuer den Katalog (`python -m tools.datenbank katalog`, Auftrag 37 §3):
        Er sagt dem Betreiber, was eine Teilaufgabe gekostet hat. Nie fuer eine
        Route — dieselbe Grenze wie fuer alles in dieser Klasse.
        """
        return [
            _zu_laufzeile(zeile)
            for zeile in self._datenbank.abfragen(
                "SELECT * FROM runs WHERE subexercise_id = ? ORDER BY created_at, id",
                (subexercise_id,),
            )
        ]

    def ohne_teilaufgabe(self) -> list[Laufzeile]:
        """Jeder Lauf ohne Teilaufgabe.

        Until task 38 these were the runs no sheet could be named for — every A
        run among them — and the catalog listed them collected. Since migration
        step 5 an A run carries `exercise_id`, and the catalog reads
        `exercise_level()` and `unattributed()` instead. Kept, because task 38
        deletes nothing.
        """
        return [
            _zu_laufzeile(zeile)
            for zeile in self._datenbank.abfragen(
                "SELECT * FROM runs WHERE subexercise_id IS NULL ORDER BY created_at, id"
            )
        ]

    def for_request(self, request_id: str) -> list[Laufzeile]:
        """Every run started during the request with this id — newest first.

        The question `runs.request_id` exists for: a log line names a request,
        and this finds its transcript rows (task 38 §4). Several rows are
        normal — one per attempt.

        **The id can be foreign input** (migration step 5). Rows of different
        requests can carry the same one; `created_at` and `module` tell them
        apart. The result is a lead to follow, never a decision — and, like
        everything in this class, never for a route.
        """
        return [
            _zu_laufzeile(zeile)
            for zeile in self._datenbank.abfragen(
                "SELECT * FROM runs WHERE request_id = ? ORDER BY created_at DESC, id DESC",
                (request_id,),
            )
        ]

    def exercise_level(self, exercise_id: str) -> list[Laufzeile]:
        """Runs on this sheet that belong to none of its subexercises.

        That is the module A run which created the sheet — and any B or C run
        whose subexercise has since been deleted, the case the second anchor
        exists for (migration step 5). A B or C run whose subexercise still
        exists is counted under it (`fuer_teilaufgabe`); requiring
        `subexercise_id IS NULL` keeps it from being counted twice.
        """
        return [
            _zu_laufzeile(zeile)
            for zeile in self._datenbank.abfragen(
                "SELECT * FROM runs WHERE exercise_id = ? AND subexercise_id IS NULL "
                "ORDER BY created_at, id",
                (exercise_id,),
            )
        ]

    def unattributed(self) -> list[Laufzeile]:
        """Runs attached to no sheet and to no subexercise.

        An A run that ended in an error (it produced no sheet), a single run of
        B or C on free text, and every row written before migration step 5.
        """
        return [
            _zu_laufzeile(zeile)
            for zeile in self._datenbank.abfragen(
                "SELECT * FROM runs WHERE subexercise_id IS NULL AND exercise_id IS NULL "
                "ORDER BY created_at, id"
            )
        ]


class Laufzaehler:
    """Wie viele Providerlaeufe seit einem Zeitpunkt **bezahlt** wurden.

    ## Warum der Kostendeckel hier zaehlt und nicht im Prozessspeicher

    Bis Auftrag 28a hielt der Nutzerdeckel seine Zaehler als Objekte im Prozess.
    Ein CLI-Aufruf ist ein **neuer Prozess**: Deckel auf 1, fuenf Aufrufe, fuenf
    bezahlte Laeufe, kein Fehler (Host-Review 28, W-2). Das war kein
    Umsetzungsfehler, sondern der falsche Ort fuer den Zaehler.

    Der richtige Ort ist die Tabelle, die ohnehin fuehrt, was Geld gekostet hat:
    **jede `runs`-Zeile ist ein Providerlauf.** Sie traegt `created_at` und seit
    Schritt 4 `user_id`. Ein Fenster darueber ist damit eine Abfrage — keine
    zweite Datenhaltung, kein Dienst, keine Abhaengigkeit.

    ## Was diese Klasse ausdruecklich **nicht** kann

    Sie zaehlt **abgeschlossene** Laeufe. Die Zeile eines Laufs entsteht, nachdem
    er hinausgegangen ist; zwei wirklich gleichzeitige Anfragen im selben Prozess
    koennen deshalb beide noch null sehen. Genau dafuer behaelt `Nutzerdeckel`
    seinen Prozesszaehler daneben: Der eine schliesst die Luecke zwischen
    Aufrufen, der andere die zwischen gleichzeitigen Anfragen. Sie werden als
    **zwei Bedingungen** geprueft und nicht addiert — sonst zaehlte derselbe Lauf
    zweimal, sobald seine Zeile geschrieben ist.

    ## Nicht jede `runs`-Zeile ist ein bezahlter Lauf

    Auftrag 28a §3.2 nimmt an, jede Zeile sei einer. Fast: Auch ein Lauf, der am
    **Deckel selbst** abgewiesen wurde, hinterlaesst eine Zeile — er ist nie
    hinausgegangen und hat nichts gekostet. Wuerden diese Zeilen mitzaehlen,
    hielte sich ein einmal erreichtes Fenster durch die eigenen Ablehnungen am
    Leben, und die Ablehnungen eines einzelnen Nutzers koennten die **globale**
    Notbremse fuer alle ausloesen.

    Deshalb nimmt `seit()` die Fehlergruende entgegen, die einen Lauf als „nie
    hinausgegangen" ausweisen. Sie kommen vom Aufrufer und stehen nicht hier:
    `app/storage/` kennt den Kostendeckel nicht und soll ihn nicht kennen.

    Ein Zaehlfehler beim Lesen wird **nicht** verschluckt: Wer nicht weiss, wie
    viel schon bezahlt wurde, darf nicht weiterzahlen.
    """

    def __init__(self, datenbank: Datenbank) -> None:
        self._datenbank = datenbank

    def seit(
        self,
        zeitpunkt: datetime,
        *,
        user_id: str | None = None,
        ohne_gruende: Sequence[str] = (),
    ) -> int:
        """Laeufe ab `zeitpunkt` — je Nutzer, oder alle, wenn keiner genannt ist.

        Verglichen wird auf der **Zeichenkette** `created_at`, wie sie
        `Transkriptschreiber` schreibt: ISO-8601 in UTC. Fuer aware
        UTC-Zeitstempel ist die lexikografische Ordnung dieselbe wie die
        zeitliche — deshalb genuegt `>=` ohne Datumsfunktion, und SQLite kann
        den Index benutzen.

        `ohne_gruende` nennt Werte von `runs.error`, die nicht mitzaehlen. Der
        Vergleich ist eine Gleichheit auf ganzen Werten und kein `LIKE`: Ein
        Grund, der einen anderen als Teilzeichenkette enthaelt, soll ihn nicht
        mit herausnehmen.
        """
        grenze = zeitpunkt.astimezone(UTC).isoformat()
        if user_id is None:
            zeilen = self._datenbank.abfragen(
                "SELECT error, COUNT(*) AS anzahl FROM runs "
                "WHERE created_at >= ? GROUP BY error",
                (grenze,),
            )
        else:
            zeilen = self._datenbank.abfragen(
                "SELECT error, COUNT(*) AS anzahl FROM runs "
                "WHERE user_id = ? AND created_at >= ? GROUP BY error",
                (user_id, grenze),
            )
        # Zwei feste Abfragen und die Auswahl danach in Python — ausdruecklich
        # keine zusammengesetzte `WHERE`-Klausel mit variabel vielen
        # Platzhaltern. Der Modulkopf sagt zu, dass hier keine per Zeichenkette
        # gebaute Abfrage entsteht, und eine Gruppierung nach `error` liefert
        # ohnehin nur so viele Zeilen, wie es verschiedene Gruende gibt.
        ausgeschlossen = frozenset(ohne_gruende)
        return sum(
            int(zeile["anzahl"])
            for zeile in zeilen
            if zeile["error"] not in ausgeschlossen
        )


class Transkriptregister:
    """Der prozessweit aktive Schreiber — oder keiner.

    ## Warum ein Register und keine Uebergabe durch die Aufrufkette

    `ProviderGateway` entsteht in `OracleService.__init__`, und
    `app/oracle/service.py` ist in diesem Auftrag **gesperrt**. Ein Schreiber,
    der durch die Kette gereicht wuerde, muesste dort durch — und damit waere
    genau die Grenze verletzt, die den Auftrag zusammenhaelt.

    Der Zustand ist ausserdem wirklich prozessweit: Es gibt **eine** Datenbank je
    Prozess. Ein Register bildet das ab, statt es zu verstecken.

    **Die Vorgabe ist „kein Schreiber".** Wer nichts setzt, schreibt nichts —
    kein Test legt versehentlich eine Datenbank an, und ein Host ohne
    konfigurierten Pfad laeuft wie bisher.
    """

    def __init__(self) -> None:
        self._schreiber: Transkriptschreiber | None = None

    def setze(self, schreiber: Transkriptschreiber) -> None:
        self._schreiber = schreiber

    def loesche(self) -> None:
        self._schreiber = None

    def aktiv(self) -> Transkriptschreiber | None:
        return self._schreiber

    @property
    def eingeschaltet(self) -> bool:
        return self._schreiber is not None


#: Das Register des Prozesses.
REGISTER = Transkriptregister()


#: `SELECT *` und keine aufgezaehlte Spaltenliste: `sqlite3.Row` greift ueber
#: **Namen** zu, und `_zu_laufzeile` nennt jede Spalte, die es liest. Eine
#: fehlende Spalte faellt damit sofort auf, eine zusaetzliche stoert nicht — und
#: eine per f-string zusammengesetzte Abfrage entsteht gar nicht erst.


def _zu_laufzeile(zeile: sqlite3.Row) -> Laufzeile:
    return Laufzeile(
        id=str(zeile["id"]),
        module=str(zeile["module"]),
        subexercise_id=None if zeile["subexercise_id"] is None else str(zeile["subexercise_id"]),
        solution_id=None if zeile["solution_id"] is None else str(zeile["solution_id"]),
        user_id=None if zeile["user_id"] is None else str(zeile["user_id"]),
        prompt_id=str(zeile["prompt_id"]),
        prompt_version=None if zeile["prompt_version"] is None else int(zeile["prompt_version"]),
        prompt_hash=str(zeile["prompt_hash"]),
        model_id=str(zeile["model_id"]),
        request_blocks=tuple(json.loads(str(zeile["request_blocks"]))),
        raw_response=(
            None if zeile["raw_response"] is None else json.loads(str(zeile["raw_response"]))
        ),
        parsed_ok=None if zeile["parsed_ok"] is None else bool(zeile["parsed_ok"]),
        usage=None if zeile["usage"] is None else json.loads(str(zeile["usage"])),
        duration_ms=float(zeile["duration_ms"]),
        error=None if zeile["error"] is None else str(zeile["error"]),
        notes=() if zeile["notes"] is None else tuple(json.loads(str(zeile["notes"]))),
        created_at=str(zeile["created_at"]),
        request_id=None if zeile["request_id"] is None else str(zeile["request_id"]),
        exercise_id=None if zeile["exercise_id"] is None else str(zeile["exercise_id"]),
    )


def oeffne_schreiber(
    datenbank: Datenbank, *, ids: IdFactory, clock: Clock
) -> Transkriptschreiber:
    """Baut den Schreiber. Eine Funktion, damit Aufrufer die Klasse nicht kennen."""
    return Transkriptschreiber(datenbank, ids=ids, clock=clock)


__all__ = [
    "REGISTER",
    "RUN_ID_PREFIX",
    "UNBEKANNTER_PROMPT",
    "Laufprotokoll",
    "Laufzaehler",
    "Laufzeile",
    "Transkripte",
    "Transkriptregister",
    "Transkriptschreiber",
    "oeffne_schreiber",
]
