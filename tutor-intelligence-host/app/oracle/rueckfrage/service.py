"""**Modul C.** Eine Rueckfrage, eine Antwort — und, wenn noetig, eine neue Loesung.

```text
POST /reconsult   { subexerciseId, query [, currentCanvasMarkdown] }
        │
        ├─ Unklarheit am Subexercise? ─ ja ─▶ no_solution, KEIN Lauf
        │
        ├─ Loesung vorhanden? ───────── nein ▶ no_solution, KEIN Lauf
        │
        └─ ja ─▶ ein Providerlauf
                     │
                     ├─ Loesung muss geaendert werden? ─ ja ─▶ neue solutions-Zeile,
                     │                                          origin="reconsult"
                     │                                          ──▶ response + solutionUpdate
                     │
                     └─ nein ──────────────────────────────────▶ nur response
```

Aus einem Urteil ueber einen Schuelerschritt wird damit ein Agent mit
**Schreibrecht auf die Loesung** (Redesign §6). Vier Eigenschaften machen das
Modul aus.

**Die Eingabe ist Text. Kein Bild, nie.** `solution_md` + `subexercise_md` +
Frage, dazu optional der Arbeitsstand vom Canvas als Markdown. Mit diesem Modul
ist der letzte Verbraucher des Canvasbildmodells entfallen; es gibt kein Feld, kein
Modell und keinen Blockbauer mehr, ueber den ein Bild hierher kaeme
(`tests/contract/test_module_boundaries.py`).

**Ohne Referenzloesung gibt es kein Urteil.** Ein Urteil ohne sie waere
erfundene Mathematik mit Autoritaetsanspruch — dieselbe Regel, die schon der
alte Pfad hatte, nur auf der neuen Datenform. Der Agent bekommt `no_solution`
und weiss damit, was zu tun ist: erst `get_solution`, dann erneut fragen.

**Geschrieben wird genau dann, wenn sich etwas geaendert hat.** Eine Zeile, eine
Transaktion, `version` und `sol_counter` gemeinsam hoch
(`Inhalte.schreibe_loesung`). `GET /get-solution` liefert danach automatisch die
neue Fassung; **nichts muss invalidiert werden**, weil nichts zwischengespeichert
wird.

**Es kennt Modul A nicht.** Der Uebergabepunkt ist die `subexercise_id` in der
Datenbank. Von Modul B kennt es genau eines: die **Form** einer Loesung
(`app/oracle/rueckfrage/modellausgabe.py` erklaert, warum).

## Der zweite Schreiber — was gilt, wenn zwei zugleich schreiben (Auftrag 30 §3)

Bis hierher hatte `solutions` **einen** Erzeuger. Modul C ist der zweite, und
die Zusicherung lautet: `version` und `sol_counter` bleiben in jedem Fall
widerspruchsfrei, die juengste Fassung ist eindeutig, und keine geschriebene
Fassung geht verloren.

**Sie haengt an einer Stelle, und die ist nicht hier.**
`Inhalte.schreibe_loesung()` liest `sol_counter`, schreibt die Zeile und
schreibt den Zaehler zurueck — in **einer** SQLite-Transaktion und **ohne ein
einziges `await` dazwischen**. Zwei nebenlaeufige Schreiber koennen darin nicht
verschraenken, weil die Event-Loop nur an Await-Punkten wechselt; ueber
Prozessgrenzen haelt dieselbe Transaktion samt `UNIQUE (subexercise_id,
version)`.

**Was dieses Modul dafuer tut, ist eine Unterlassung:** Es rechnet die
Fassungsnummer **nicht selbst** aus. Der naheliegende Bau — die geltende Fassung
vor dem Providerlauf lesen und danach `version + 1` schreiben — haette den Lauf
selbst zwischen Lesen und Schreiben gelegt, also 75 s Await mitten in einen
kritischen Abschnitt. Zwei gleichzeitige Rueckfragen haetten dieselbe Nummer
vergeben, und `UNIQUE` haette den zweiten verworfen: eine geschriebene Fassung
weniger. Die Gegenprobe dazu steht in
`tests/oracle/test_zwei_schreiber.py`.

## Die juengste Fassung ist die zuletzt **begonnene** (Auftrag 30a §3)

Bis dahin galt: Wer zuletzt schreibt, gilt. Der Review zu Auftrag 30 hat gezeigt,
was daran falsch ist (B-2): Ein Solve, der **vor** einer Revision begann, wird
spaeter fertig und legt sich darueber — obwohl er den Einwand nicht kennt, der
die Revision ausgeloest hat, und dieselbe Chance hat, denselben Fehler noch
einmal zu machen. Die Korrektur laege dann unter ihm.

> **Eine Fassung wird nicht die geltende, wenn nach dem Beginn ihres Laufs
> bereits eine andere Fassung derselben Teilaufgabe geschrieben wurde.**

Die Regel spricht ueber **Laeufe** und nicht ueber Module: Auch eine Rueckfrage,
deren Lauf vor einem Solve begann, ueberschreibt ihn nicht. Sie haengt an einer
Stelle, und die ist wieder nicht hier:
`Inhalte.schreibe_loesung(erwarteter_stand=...)` vergleicht in **derselben**
Transaktion, in der es den Zaehler liest und die Zeile schreibt.

Was dieses Modul dazu beitraegt, ist der Anker — `teilaufgabe.sol_counter`, der
Stand, zu dem es die Referenz gelesen hat — und die Antwort auf den Verwurf:
`answered` mit `response`, ohne `solutionUpdate`. Der Lauf ist gelungen, die
Antwort auf die Frage steht; nur die Loesung hat sich fuer den Agenten nicht
geaendert. Und der Lauf bleibt sichtbar: `runs` traegt ihn mit Kosten und Grund
(`VERWORFEN_UEBERHOLT`).

**Was ein Wartender bei `get_solution` sieht, hat sich damit geaendert.** Bis
Auftrag 30a bekam er die Fassung, die *sein* Lauf erzeugt hat — und sie war ab
da die geltende. Jetzt wird ein ueberholter Solve verworfen, und der Wartende
bekommt die Fassung, die **gilt**. Ohne zweiten Lauf, im selben Fenster: Der
Umbau kostet ihn nichts und gibt ihm die richtige Antwort.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import dataclass

from app.core.errors import ErrorCode, HostError
from app.core.ids import Clock, IdFactory
from app.core.logging import get_logger
from app.oracle.provider import OracleProviderResult
from app.oracle.provider_runner import ProviderGateway
from app.oracle.rueckfrage.contracts import (
    MAX_ANTWORT_MARKDOWN,
    Reconsultanfrage,
    Reconsultantwort,
    Reconsultstand,
)
from app.oracle.rueckfrage.modellausgabe import (
    SCHEMA_NAME,
    GepruefteRueckfrage,
    ReconsultModelOutput,
    pruefe_rueckfrage,
    reconsult_output_schema,
)
from app.oracle.solver.markdown import render_loesung_markdown
from app.oracle.solver.modellausgabe import Teilloesung
from app.oracle.user_content import build_rueckfrage_blocks
from app.storage.inhalte import (
    CURATED,
    FassungUeberholtError,
    Inhalte,
    Loesung,
    Teilaufgabe,
    latch_note,
)
from app.storage.promptspeicher import PromptError, PromptResolver, Promptzeile
from app.storage.symbolstammdaten import Symbolstammdaten

logger = get_logger("tih.oracle")

#: Praefix der dienstseitig vergebenen Loesungskennung. Dieselbe wie bei Modul B:
#: Eine Fassung ist eine Fassung, gleich wer sie geschrieben hat.
LOESUNG_PREFIX = "sol"

#: Was in `runs.notes` steht, wenn eine fertige Revision nicht geschrieben wurde,
#: weil inzwischen ein anderer geschrieben hat (Auftrag 30a §3).
#:
#: **Der Lauf ist bezahlt und bleibt es.** Seine Zeile traegt Kosten, Bloecke und
#: Rohantwort wie jede andere; dieser Nachtrag sagt nur, dass sein Ergebnis nie
#: gegolten hat. Ohne ihn waere die Zeile von einer geltenden Fassung nicht zu
#: unterscheiden, und niemand koennte spaeter zaehlen, wie oft das vorkommt.
#:
#: Wortgleich mit Modul B (`solver/service.py`): Es ist derselbe Sachverhalt,
#: und zwei Schreibweisen waeren zwei Zahlen in derselben Auswertung.
VERWORFEN_UEBERHOLT = "fassung verworfen: ueberholt (ein anderer hat inzwischen geschrieben)"

#: What stands in `runs.notes` when a run proposed a revision and it was **not
#: written** because the version in effect is curated and the switch is off
#: (order 46 §7.1). The run is paid and answered; this says why `solutions` did
#: not move.
REVISION_WITHHELD_CURATED = (
    "revision withheld: the version in effect is curated and reconsult.revise_curated is off"
)

#: Herkunft der Zeilen, die dieses Modul schreibt (`solutions.origin`).
#:
#: **Die einzige Auskunft darueber, ob eine Fassung aus dem Solve oder aus einer
#: Rueckfrage stammt** — und damit die Grundlage jeder spaeteren Auswertung.
#: Modul B schreibt unter `solver`; die Menge steht als CHECK in der Migration.
HERKUNFT = "reconsult"

#: Ein Providerzugang, gebunden an Nutzer und Teilaufgabe. Wie bei Modul B.
Zugangsbau = Callable[[str | None, str | None], ProviderGateway]


@dataclass(frozen=True)
class Rueckfragelauf:
    """Was **ein** C-Lauf hinterlaesst — fuer Bericht, CLI und Endpunkt.

    Dieselbe Bauform wie `Loesungslauf` in Modul B und `Aufgabenlauf` in Modul A:
    Was ein Lauf getan hat, soll sich sagen lassen, ohne die Datenbank zu
    befragen.
    """

    antwort_markdown: str
    #: Die gepruefte neue Loesung — oder `None`, wenn nichts zu aendern war.
    revidierte_loesung: Teilloesung | None
    #: Das gerenderte `solution_md` der Revision. `None` genau dann wie oben.
    markdown: str | None
    prompt_id: str
    prompt_version: int
    #: Die **gelieferte** Sprache des Klassenblocks, nicht die angefragte.
    klassensprache: str
    #: Was die Ausgabepruefung verworfen hat. Steht auch in `runs.notes`.
    notizen: tuple[str, ...]
    #: Die `runs`-Kennungen der Versuche dieses Laufs, in ihrer Reihenfolge.
    #:
    #: Die letzte ist die des erfolgreichen Versuchs. Leer heisst: In diesem
    #: Prozess schreibt gerade niemand Transkripte — dann gibt es auch nichts
    #: nachzutragen. Gebraucht wird sie erst **nach** dem Lauf, wenn sich
    #: entscheidet, ob seine Fassung gilt (Auftrag 30a §3).
    laufkennungen: tuple[str, ...] = ()


class RueckfrageModul:
    """Rueckfrage → Antwort, und bei Bedarf eine neue Zeile in `solutions`."""

    def __init__(
        self,
        *,
        zugang: Zugangsbau,
        prompts: PromptResolver,
        inhalte: Inhalte,
        stammdaten: Symbolstammdaten,
        ids: IdFactory,
        clock: Clock,
        sprache: str,
        may_revise_curated: Callable[[], bool] = lambda: False,
    ) -> None:
        #: Whether a revision may be written **on top of a curated version**
        #: (order 46 §7) — asked at the moment of writing, so the config row
        #: `reconsult.revise_curated` takes effect at the next request. The
        #: default is the order's: off. "Das Wort des Lehrers steht, bis er es
        #: ändert." Whoever builds the module without the row gets the side on
        #: which nothing is overwritten.
        self._may_revise_curated = may_revise_curated
        self._zugang = zugang
        self._prompts = prompts
        self._inhalte = inhalte
        self._stammdaten = stammdaten
        self._ids = ids
        self._clock = clock
        self._sprache = sprache

    # --- Der Anwendungsfall ---------------------------------------------------

    async def beantworte(self, anfrage: Reconsultanfrage) -> Reconsultantwort:
        """Beantwortet die Rueckfrage und schreibt, wenn sich die Loesung aendert.

        Der Host antwortet **selbst und innerhalb des Tool-Fensters** (Regel Z):
        `no_solution` und `failed` sind HTTP 200, weil ein 4xx/5xx bei
        ElevenLabs ein Tool-Fehler ist und den Failure-Path nimmt — obwohl die
        Auskunft korrekt war. Die einzige Ausnahme ist die unbekannte Kennung:
        Sie ist ein echter Transportfehler und bekommt den Fehlerumschlag.
        """
        beginn = time.perf_counter()
        teilaufgabe = self._inhalte.teilaufgabe(anfrage.subexercise_id)
        if teilaufgabe is None:
            raise HostError(
                ErrorCode.NOT_FOUND, {"module": "oracle", "reason": "no_subexercise"}
            )

        antwort = await self._beantworte(teilaufgabe, anfrage)
        logger.info(
            "oracle reconsult",
            extra={
                "event": "oracle_reconsult",
                "subexercise_id": teilaufgabe.id,
                "duration_ms": round((time.perf_counter() - beginn) * 1000, 1),
                "reason": antwort.status.value,
            },
        )
        return antwort

    def reference_for(self, teilaufgabe: Teilaufgabe) -> Loesung | None:
        """The reference solution a run would judge against — or `None`, and then
        **no run starts**. Decided here, taken in `_beantworte`.

        The mirror image of `LoesungsModul.branch_for()` (order 44), and the
        mirror image in its effect as well: `get_solution` is free **when** a
        solution is stored, a reconsult is free when there is **none**. The
        workshop of the admin console asks this method before it sends
        `POST /reconsult`, because a run costs money; `_beantworte` asks it too,
        so there is one truth about when this module spends it.
        """
        if teilaufgabe.ambiguity:
            return None
        return self._inhalte.juengste_loesung(teilaufgabe.id)

    def would_start_run(self, subexercise_id: str) -> bool | None:
        """Whether a reconsult for this id would start a provider run.

        `None` for an id this host does not know.
        """
        teilaufgabe = self._inhalte.teilaufgabe(subexercise_id)
        if teilaufgabe is None:
            return None
        return self.reference_for(teilaufgabe) is not None

    async def _beantworte(
        self, teilaufgabe: Teilaufgabe, anfrage: Reconsultanfrage
    ) -> Reconsultantwort:
        """Die drei Zweige — und ihre Reihenfolge ist dieselbe Entscheidung wie bei B.

        **Erst die Unklarheit, dann der Bestand, dann der Lauf.** Eine
        Teilaufgabe, die nicht verlaesslich lesbar ist, bekommt kein Urteil,
        auch nicht ueber eine frueher geschriebene Fassung: Die Unklarheit ist
        eine Aussage darueber, dass die Aufgabe nicht verlaesslich lesbar ist,
        und die gilt auch rueckwirkend.

        Beide Abweisungen kosten **nichts**: kein Providerlauf, keine Zeile in
        `runs`.
        """
        vorhanden = self.reference_for(teilaufgabe)
        if vorhanden is None:
            return self._ohne_loesung(teilaufgabe.id)

        try:
            lauf = await self.beurteile_text(
                subexercise_md=teilaufgabe.subexercise_md,
                solution_md=vorhanden.solution_md,
                query=anfrage.query,
                current_canvas_markdown=anfrage.current_canvas_markdown,
                user_id=self._nutzer_von(teilaufgabe),
                subexercise_id=teilaufgabe.id,
            )
        except HostError as fehler:
            # **Dieselbe Behandlung wie bei Modul B**, wo ein gescheiterter Solve
            # in `failed` endet und nicht in einem 5xx: Der erreichte
            # Kostendeckel, ein nicht erreichbarer Anbieter und ein fehlender
            # Prompt sind fuer den Agenten dieselbe Auskunft — es gibt jetzt
            # kein Urteil, und Warten hilft nicht. **Warum**, steht in
            # `runs.error` und im Log, nicht in der Antwort.
            return self._gescheitert(teilaufgabe.id, _grund(fehler))
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - siehe Begruendung
            # Bewusst breit und bewusst nichtssagend: Ein Ausnahmetyp koennte
            # Pfade oder Werte tragen und gehoert in kein Log dieses Hosts. Die
            # Alternative waere ein 500 — bei ElevenLabs der Failure-Path fuer
            # etwas, worueber der Host eine ehrliche Auskunft hat.
            return self._gescheitert(teilaufgabe.id, "internal_error")

        if lauf.revidierte_loesung is None or lauf.markdown is None:
            return Reconsultantwort(
                subexercise_id=teilaufgabe.id,
                status=Reconsultstand.ANSWERED,
                response=lauf.antwort_markdown,
            )

        if vorhanden.origin == CURATED and not self._revision_allowed(teilaufgabe):
            # **The teacher's word stands** (order 46 §7.1). What is delivered is
            # the youngest version; a model revision on top of a curated one
            # would replace the teacher's solution for every learner who
            # follows — silently.
            #
            # The run happened and is paid for, and its answer is what the agent
            # asked for: `answered`, without `solutionUpdate` — the same shape as
            # a discarded revision below, and for the agent the same next step.
            # That a revision was proposed and **not** written stands on the run.
            self._vermerke(teilaufgabe, lauf, REVISION_WITHHELD_CURATED)
            return Reconsultantwort(
                subexercise_id=teilaufgabe.id,
                status=Reconsultstand.ANSWERED,
                response=lauf.antwort_markdown,
            )

        try:
            zeile = self._schreibe(teilaufgabe, lauf.revidierte_loesung, lauf.markdown)
        except FassungUeberholtError as ueberholt:
            # **Die Antwort steht, die Revision nicht** (Auftrag 30a §3).
            #
            # Kein `failed`: Der Lauf ist gelungen, und die Antwort auf die
            # Rueckfrage ist genau die, die der Agent gebraucht hat — sie haengt
            # an der Frage, nicht an der Fassung. Kein neuer Zustand: `answered`
            # ohne `solutionUpdate` bedeutet bereits „an der Loesung ist nichts
            # zu aendern", und fuer den Agenten ist das hier dasselbe naechste
            # Verhalten — er unterrichtet aus dem, was er hat, und `get_solution`
            # liefert ihm beim naechsten Anlass die geltende Fassung.
            #
            # **Kein 500**, obwohl etwas nicht getan wurde: Nichts ist kaputt.
            # Die Datenbank ist widerspruchsfrei, der Verwurf ist die Regel und
            # nicht ihr Versagen — und ein 5xx waere bei ElevenLabs der
            # Failure-Path fuer eine Auskunft, die stimmt (Regel Z).
            self._vermerke_verworfen(teilaufgabe, lauf, ueberholt)
            return Reconsultantwort(
                subexercise_id=teilaufgabe.id,
                status=Reconsultstand.ANSWERED,
                response=lauf.antwort_markdown,
            )

        if lauf.laufkennungen:
            # From the version to the run that caused it (order 46 §7.2) — and
            # through `runs.request_id` to the request. Until order 46 nobody
            # wrote this anchor.
            self._zugang(self._nutzer_von(teilaufgabe), teilaufgabe.id).link_solution(
                lauf.laufkennungen[-1], zeile.id
            )
        if lauf.revidierte_loesung.symbol_classes:
            self._extend_palette(teilaufgabe, lauf)

        return Reconsultantwort(
            subexercise_id=teilaufgabe.id,
            status=Reconsultstand.ANSWERED,
            response=lauf.antwort_markdown,
            # **Die geschriebene Fassung, nicht die gerenderte.**
            # `schreibe_loesung()` kuerzt auf die Spaltengrenze; was der Agent
            # bekommt, muss zeichengleich das sein, was `get_solution` von jetzt
            # an liefert. Sonst unterrichtete er aus einem Dokument, das es
            # nirgends gibt.
            solution_update=zeile.solution_md,
        )

    def _schreibe(
        self, teilaufgabe: Teilaufgabe, revidiert: Teilloesung, markdown: str
    ) -> Loesung:
        """**Eine** neue Zeile in `solutions`, mit `origin="reconsult"`.

        Die Fassungsnummer wird hier **nicht** ausgerechnet: `sol_counter` lesen,
        hochzaehlen und die Zeile schreiben passiert in `Inhalte` in einer
        einzigen Transaktion. Das ist die ganze Gleichzeitigkeitszusicherung
        dieses Moduls (Modulkopf), und sie besteht darin, an dieser Stelle
        nichts Eigenes zu tun.

        **`erwarteter_stand` ist der Zaehler, wie er beim Lesen der Referenz
        stand** (Auftrag 30a §3). Er ist der ehrliche Anker: Genau diese Fassung
        hat das Modell beurteilt. Steht der Zaehler beim Schreiben anders, ist
        die Grundlage des Urteils nicht mehr die geltende Fassung — dann darf
        auch das Urteil nicht die geltende werden.

        Zwischen dem Lesen von `teilaufgabe` und dem Lauf liegt in diesem Prozess
        kein `await`; der Wert ist damit der Stand bei Laufbeginn und nicht ein
        aelterer.
        """
        zeile = self._inhalte.schreibe_loesung(
            loesung_id=self._ids.new_id(LOESUNG_PREFIX),
            teilaufgabe_id=teilaufgabe.id,
            solution_md=markdown,
            solution_json=json.dumps(
                revidiert.model_dump(mode="json", by_alias=True), ensure_ascii=False
            ),
            origin=HERKUNFT,
            jetzt=self._clock.now(),
            erwarteter_stand=teilaufgabe.sol_counter,
        )
        # **Ergaenzen, nicht ersetzen**, genau wie bei Modul B: Eine Klasse, die
        # A oder B gesehen hat und der neue Weg nicht braucht, bleibt stehen.
        # **Nach** dem Schreiben der Loesung: Die Loesung ist das Ergebnis, die
        # Palette ihre Nebenwirkung.
        #
        # **Und eine Nebenwirkung darf das Ergebnis nicht umstossen** (Auftrag
        # 30a §4, Host-Review 30 B-3 iv): Bis dahin lief dieser Aufruf ungefangen
        # **nach** dem Commit. Scheiterte er, war die Revision geschrieben und
        # geltend — der Agent bekam aber HTTP 500 und unterrichtete aus der
        # widerlegten Fassung weiter, bis er `get_solution` rief. Datenbank und
        # Wissen des Agenten liefen auseinander, und zwar an der Antwort, die
        # selbst der Kanal ist.
        #
        # Der andere zulaessige Weg waere dieselbe Transaktion gewesen. Er ist
        # es nicht geworden, weil er die Reihenfolge umdreht: Dann risse ein
        # Fehler an der **Palette** die **Loesung** mit, und der Lernende haette
        # keine Loesung statt einer engeren Zeichenauswahl. Modul B entscheidet
        # es gleich (`solver/service.py`).
        #
        # Since order 46 the palette step stands in `_extend_palette()`, called
        # right after this method: it needs the run ids to record what the
        # operator's latch refused, and `_schreibe` knows the revision only.
        return zeile

    def _revision_allowed(self, teilaufgabe: Teilaufgabe) -> bool:
        """Whether the switch allows a revision on top of a curated version.

        **A switch that cannot be read is off — loudly.** The checked reader
        raises on a value outside `off|on` (Grundsatz K), and that value can
        only have been written past the console. Raised further, it would be an
        HTTP 500 on an agent route: at ElevenLabs the failure path, for a run
        that has an honest answer (Regel Z). So the side is taken on which
        nothing of the teacher's is overwritten, and the log says why. The start
        check names the row at the next start.
        """
        try:
            return self._may_revise_curated()
        except Exception:  # noqa: BLE001 - see above: no 5xx on an agent route
            logger.warning(
                "reconsult switch unreadable",
                extra={
                    "event": "oracle_reconsult_switch_unreadable",
                    "subexercise_id": teilaufgabe.id,
                    "reason": "revision_withheld",
                },
            )
            return False

    def _extend_palette(self, teilaufgabe: Teilaufgabe, lauf: Rueckfragelauf) -> None:
        """Adds the revision's classes to the palette — unless the operator locked it
        (order 46 §6). What the latch refuses is recorded on the run, through the
        same `vermerke()` a discarded revision uses. Never raises (order 30a §4).
        """
        if lauf.revidierte_loesung is None:
            return
        try:
            palette = self._inhalte.extend_symbol_classes(
                teilaufgabe.id, lauf.revidierte_loesung.symbol_classes
            )
            if palette.refused:
                self._vermerke(teilaufgabe, lauf, latch_note(palette.refused))
        except Exception:  # noqa: BLE001 - a side effect must not overturn the result
            logger.warning(
                "symbolpalette nicht ergaenzt",
                extra={
                    "event": "oracle_symbolpalette_ausfall",
                    "subexercise_id": teilaufgabe.id,
                    "reason": "append_failed",
                },
            )

    def _vermerke(self, teilaufgabe: Teilaufgabe, lauf: Rueckfragelauf, notiz: str) -> None:
        """A note on the row of the successful attempt of this run."""
        if lauf.laufkennungen:
            self._zugang(self._nutzer_von(teilaufgabe), teilaufgabe.id).vermerke(
                lauf.laufkennungen[-1], notiz
            )

    def _vermerke_verworfen(
        self, teilaufgabe: Teilaufgabe, lauf: Rueckfragelauf, ueberholt: FassungUeberholtError
    ) -> None:
        """Traegt den verworfenen — und bezahlten — Lauf in `runs` nach.

        **Verwerfen heisst nicht geltend werden, nicht nie stattgefunden haben**
        (Auftrag 30a §3). Die Zeile mit Kosten steht ohnehin; hier kommt der
        Grund dazu.

        Der Zugang wird dafuer neu gebunden und nicht festgehalten: Er traegt
        keinen Zustand dieses Laufs, sondern nur den Schreiber, und der ist fuer
        jede Kopie derselbe (`ProviderGateway.vermerke`).
        """
        logger.warning(
            "oracle reconsult ueberholt",
            extra={
                "event": "oracle_reconsult_ueberholt",
                "subexercise_id": teilaufgabe.id,
                "reason": "fassung_ueberholt",
                "erwartet": ueberholt.erwartet,
                "gefunden": ueberholt.gefunden,
            },
        )
        if lauf.laufkennungen:
            self._zugang(self._nutzer_von(teilaufgabe), teilaufgabe.id).vermerke(
                lauf.laufkennungen[-1], VERWORFEN_UEBERHOLT
            )

    async def beurteile_text(
        self,
        *,
        subexercise_md: str,
        solution_md: str,
        query: str,
        current_canvas_markdown: str | None = None,
        user_id: str | None = None,
        subexercise_id: str | None = None,
    ) -> Rueckfragelauf:
        """**Ein** Providerlauf auf **einer** Rueckfrage. Schreibt nichts.

        Derselbe Schnitt wie `LoesungsModul.loese_text()` und aus demselben
        Grund: Die Einzellauf-CLI braucht denselben Prompt, dieselben Bloecke,
        dieselbe Ausgabepruefung und dasselbe Rendering — und **keinen**
        Schreibvorgang. Ein Werkzeug zum Feilen an einem Prompt, das bei jedem
        Aufruf eine neue Fassung in die Datenbank legt, waere keines.

        Die Reihenfolge ist die der Kosten: Prompt und Klassenblock kommen aus
        der Datenbank, **bevor** ein Lauf hinausgeht — ein fehlender Prompt
        bricht laut ab, ohne dass Geld ausgegeben wurde.
        """
        prompt = self._lade_prompt()
        block = self._stammdaten.klassenblock(self._sprache)
        bekannte = frozenset(eintrag.id for eintrag in block)
        geliefert = block[0].sprache if block else self._sprache

        notizen: list[str] = []
        laufkennungen: list[str] = []

        def montiere(ergebnis: OracleProviderResult) -> GepruefteRueckfrage:
            ausgabe = ReconsultModelOutput.model_validate(ergebnis.payload)
            geprueft = pruefe_rueckfrage(ausgabe, bekannte_klassen=bekannte)
            notizen.extend(geprueft.notizen)
            return geprueft.rueckfrage

        rueckfrage = await self._zugang(user_id, subexercise_id).run(
            system_prompt=prompt.text,
            user_blocks=build_rueckfrage_blocks(
                subexercise_md=subexercise_md,
                solution_md=solution_md,
                query=query,
                current_canvas_markdown=current_canvas_markdown,
                klassen=[(eintrag.id, eintrag.label) for eintrag in block],
                sprache=geliefert,
            ),
            output_schema=reconsult_output_schema(),
            schema_name=SCHEMA_NAME,
            montiere=montiere,
            notizen=notizen,
            laufkennungen=laufkennungen,
        )
        revidiert = rueckfrage.revised_solution
        return Rueckfragelauf(
            antwort_markdown=rueckfrage.response_markdown,
            revidierte_loesung=revidiert,
            markdown=None if revidiert is None else render_loesung_markdown(revidiert),
            prompt_id=prompt.prompt_id,
            prompt_version=prompt.version,
            klassensprache=geliefert,
            notizen=tuple(notizen),
            laufkennungen=tuple(laufkennungen),
        )

    def _nutzer_von(self, teilaufgabe: Teilaufgabe) -> str | None:
        """Gegen wessen Kontingent dieser Lauf zaehlt.

        Wie bei Modul B: Die Kennung steht an der **Aufgabe**, ihre Teilaufgaben
        erben sie. Solange `users` leer ist, ist sie `None` — dann traegt der
        Zugang die Vorgabekennung aus der Konfiguration.
        """
        aufgabe = self._inhalte.aufgabe(teilaufgabe.exercise_id)
        return None if aufgabe is None else aufgabe.user_id

    def _lade_prompt(self) -> Promptzeile:
        """Der aktive C-Prompt **aus der Tabelle** (Grundsatz K).

        Ein fehlender, doppelter oder in seinem Hash nicht passender Prompt ist
        ein Betriebsproblem und kein Providerfehler. Es gibt ausdruecklich
        keinen Ersatztext: Der Prompt traegt die gesamte Vertrauens- und
        Sicherheitsgrenze — hier zusaetzlich die Regel, **wann** ueberhaupt
        geschrieben werden darf.
        """
        try:
            return self._prompts.fuer_modul("c")
        except PromptError as fehler:
            raise HostError(
                ErrorCode.SERVICE_NOT_READY,
                {"module": "oracle", "reason": "prompt_unavailable"},
            ) from fehler

    # --- Die zwei Antwortformen ohne Lauf --------------------------------------

    def _ohne_loesung(self, subexercise_id: str) -> Reconsultantwort:
        return Reconsultantwort(
            subexercise_id=subexercise_id, status=Reconsultstand.NO_SOLUTION
        )

    def _gescheitert(self, subexercise_id: str, grund: str) -> Reconsultantwort:
        logger.warning(
            "oracle reconsult failed",
            extra={
                "event": "oracle_reconsult_failed",
                "subexercise_id": subexercise_id,
                "reason": grund,
            },
        )
        return Reconsultantwort(subexercise_id=subexercise_id, status=Reconsultstand.FAILED)


def _grund(fehler: HostError) -> str:
    """Kurzer, maschinenlesbarer Grund eines gescheiterten Laufs — ohne Interna."""
    details = fehler.details or {}
    grund = details.get("reason")
    return str(grund) if isinstance(grund, str) else fehler.code.value


__all__ = [
    "HERKUNFT",
    "LOESUNG_PREFIX",
    "MAX_ANTWORT_MARKDOWN",
    "VERWORFEN_UEBERHOLT",
    "RueckfrageModul",
    "Rueckfragelauf",
    "Zugangsbau",
]
