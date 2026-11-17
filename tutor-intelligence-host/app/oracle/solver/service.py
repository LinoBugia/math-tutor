"""**Modul B.** Eine Teilaufgabe, ein Solve, eine Zeile in `solutions`.

```text
GET /get-solution/{subexerciseId}
        │
        ├─ Unklarheit am Subexercise? ─ ja ─▶ blocked, KEIN Lauf
        │
        ├─ Loesung vorhanden? ───────── ja ─▶ die juengste zurueck, KEIN Lauf
        │
        └─ nein ─▶ Solve starten ─▶ solutions-Zeile ─▶ zurueck
                        │
                        └─ dauert zu lange ─▶ pending + retryAfterSeconds
```

Fuenf Eigenschaften machen dieses Modul aus.

**Die Eingabe ist `subexercise_md`, sonst nichts. Kein Bild, nie.** Das ist keine
Sparsamkeit, sondern die Trennung von A und B: A liest Blaetter, B loest Text.
Geprueft und nicht zugesagt — `tests/contract/test_module_boundaries.py` laeuft
ueber jede Datei dieses Pakets und findet keinen Bildnamen.

**Lazy, nicht eager.** Geloest wird, wenn jemand fragt. Daraus folgt Regel Z als
**Normalfall**: Beim Gespraechsstart liegt nie eine Loesung vor, der erste
`get_solution`-Aufruf loest also regelmaessig einen Solve aus (Redesign §5.1).

**Zwei Fragen zur selben Teilaufgabe erzeugen einen Lauf, nicht zwei.** Siehe
`_starte_oder_finde` — der Punkt, an dem in diesem Modul Geld gespart oder
verdoppelt wird.

**Eine erfundene Loesung ist schlimmer als keine.** Traegt die Teilaufgabe eine
blockierende Unklarheit (`ambiguity`, Redesign §3.1), wird **nicht** geloest. Der
Tutor bekommt die Unklarheit im Wortlaut und fragt den Lernenden danach. Das ist
die reduzierte Form der alten Zielpolitik: nicht mehr ein Regelwerk ueber
Manifestzustaenden, sondern ein Feld an der adressierbaren Einheit.

**Es kennt Modul A nicht.** Der Uebergabepunkt ist die `subexercise_id` in der
Datenbank, sonst nichts.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from app.core.errors import ErrorCode, HostError
from app.core.ids import Clock, IdFactory
from app.core.logging import get_logger
from app.core.rate_limit import Gleichzeitigkeit
from app.oracle.model_output import OracleOutputError
from app.oracle.provider import OracleProviderResult
from app.oracle.provider_runner import ProviderGateway
from app.oracle.solver.contracts import (
    MAX_LOESUNG_MARKDOWN,
    Loesungsantwort,
    Loesungsstand,
)
from app.oracle.solver.markdown import render_loesung_markdown
from app.oracle.solver.modellausgabe import (
    SCHEMA_NAME,
    LoesungModelOutput,
    Teilloesung,
    loesung_output_schema,
    pruefe_ausgabe,
)
from app.oracle.user_content import build_solver_blocks
from app.storage.inhalte import (
    FassungUeberholtError,
    Inhalte,
    Loesung,
    Teilaufgabe,
    latch_note,
)
from app.storage.promptspeicher import PromptError, PromptResolver, Promptzeile
from app.storage.symbolstammdaten import Symbolstammdaten

logger = get_logger("tih.oracle")

#: Praefix der dienstseitig vergebenen Loesungskennung.
LOESUNG_PREFIX = "sol"

#: Herkunft der Zeilen, die dieses Modul schreibt (`solutions.origin`).
#:
#: Modul C schreibt unter `reconsult` (Auftrag 30). Der Unterschied ist die
#: einzige Auskunft darueber, ob eine Fassung aus dem Solve oder aus einer
#: Rueckfrage stammt — und damit die Grundlage jeder spaeteren Auswertung.
HERKUNFT = "solver"

#: Was in `runs.notes` steht, wenn eine fertige Loesung nicht geschrieben wurde,
#: weil inzwischen ein anderer geschrieben hat (Auftrag 30a §3).
#:
#: **Wortgleich mit Modul C** (`rueckfrage/service.py`): Die Regel spricht ueber
#: Laeufe und nicht ueber Module, und zwei Schreibweisen desselben Sachverhalts
#: waeren zwei Zahlen in derselben Auswertung.
VERWORFEN_UEBERHOLT = "fassung verworfen: ueberholt (ein anderer hat inzwischen geschrieben)"

#: Ein Providerzugang, gebunden an Nutzer und Teilaufgabe.
#:
#: Als Rueckruf und nicht als fertiges Objekt: Der Zugang traegt den
#: Kostendeckel des Nutzers **und** die `subexercise_id` fuer das Transkript.
#: Beide stehen erst fest, wenn die Teilaufgabe gelesen ist.
Zugangsbau = Callable[[str | None, str | None], ProviderGateway]


class SolutionBranch(StrEnum):
    """The three branches of the diagram in the module docstring (order 44)."""

    #: An ambiguity on the subexercise. No run.
    BLOCKED = "blocked"
    #: A solution is stored. The youngest is returned. No run.
    STORED = "stored"
    #: Neither: a solve starts now — or a running one is joined.
    RUN = "run"


@dataclass(frozen=True)
class Loesungslauf:
    """Was **ein** B-Lauf hinterlaesst — fuer Bericht, CLI und Endpunkt.

    Dieselbe Bauform wie `Aufgabenlauf` in Modul A und aus demselben Grund: Was
    ein Lauf getan hat, soll sich sagen lassen, ohne die Datenbank zu befragen.
    """

    loesung: Teilloesung
    markdown: str
    prompt_id: str
    prompt_version: int
    #: Die **gelieferte** Sprache des Klassenblocks, nicht die angefragte.
    klassensprache: str
    #: Was die Ausgabepruefung verworfen hat. Steht auch in `runs.notes`.
    notizen: tuple[str, ...]
    #: Die `runs`-Kennungen der Versuche dieses Laufs, in ihrer Reihenfolge.
    #:
    #: Wie bei Modul C: Die letzte ist die des erfolgreichen Versuchs, und
    #: gebraucht wird sie erst **nach** dem Lauf — wenn sich entscheidet, ob
    #: seine Fassung gilt (Auftrag 30a §3).
    laufkennungen: tuple[str, ...] = ()


@dataclass(frozen=True)
class Solveausgang:
    """Was ein Hintergrundlauf hinterlaesst — genau einer von zwei Faellen."""

    loesung: Loesung | None
    #: Kurzer, maschinenlesbarer Grund eines gescheiterten Laufs. Er geht ins
    #: Log und in `runs.error`, **nicht** in die Antwort (§5).
    grund: str | None = None


class LoesungsModul:
    """`subexercise_md` → gepruefte Loesung → `solutions`-Zeile → Markdown."""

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
        warte_sekunden: float,
        retry_after_seconds: float,
        long_polls: Gleichzeitigkeit,
    ) -> None:
        self._zugang = zugang
        self._prompts = prompts
        self._inhalte = inhalte
        self._stammdaten = stammdaten
        self._ids = ids
        self._clock = clock
        self._sprache = sprache
        self._warte_sekunden = warte_sekunden
        self._retry_after_seconds = retry_after_seconds
        self._long_polls = long_polls
        #: Laufende Solves je Teilaufgabe. Der Zustand lebt im Prozess und
        #: stirbt mit ihm — und das ist hier ausdruecklich genug: Was ein Lauf
        #: erzeugt, steht danach in der Datenbank, nicht in diesem Dict.
        self._laeufe: dict[str, asyncio.Task[Solveausgang]] = {}

    # --- Der Anwendungsfall ---------------------------------------------------

    async def hole(self, subexercise_id: str) -> Loesungsantwort:
        """Liefert die Loesung — vorhandene zurueck, sonst **jetzt** eine erzeugen.

        Der Host antwortet **immer selbst und immer innerhalb des Tool-Fensters**
        (Regel Z). Ein Statuscode beschreibt hier den Transport und nicht den
        fachlichen Zustand; `pending` und `failed` sind HTTP 200, weil ein 4xx
        oder 5xx bei ElevenLabs ein Tool-Fehler ist und den Failure-Path nimmt —
        obwohl die Auskunft korrekt war.

        Die einzige Ausnahme ist die unbekannte Kennung: Sie ist ein echter
        Transportfehler und bekommt den normalen Fehlerumschlag.
        """
        beginn = time.perf_counter()
        teilaufgabe = self._inhalte.teilaufgabe(subexercise_id)
        if teilaufgabe is None:
            raise HostError(
                ErrorCode.NOT_FOUND, {"module": "oracle", "reason": "no_subexercise"}
            )

        antwort = await self._beantworte(teilaufgabe)
        logger.info(
            "oracle solution read",
            extra={
                "event": "oracle_solution_read",
                "subexercise_id": teilaufgabe.id,
                "duration_ms": round((time.perf_counter() - beginn) * 1000, 1),
                "reason": antwort.status.value,
            },
        )
        return antwort

    async def _beantworte(self, teilaufgabe: Teilaufgabe) -> Loesungsantwort:
        """Die drei Zweige aus §3 — und ihre Reihenfolge ist eine Entscheidung.

        **Erst die Unklarheit, dann der Bestand, dann der Lauf.** Andersherum
        koennte eine blockierte Teilaufgabe eine frueher geschriebene Loesung
        ausliefern; die Unklarheit ist aber eine Aussage darueber, dass die
        Aufgabe nicht verlaesslich lesbar ist, und die gilt auch rueckwirkend.

        **Der Bestand vor dem Lauf ist die Stelle, an der die zweite Anfrage
        nichts kostet** (Kriterium 2). Sie ist bewusst eine Datenbankabfrage und
        keine Zwischenspeicherung im Prozess: Der Speicher ist die Datenbank, und
        ein Neustart darf keinen zweiten bezahlten Lauf ausloesen.
        """
        zweig, vorhanden = self.branch_for(teilaufgabe)
        if zweig is SolutionBranch.BLOCKED:
            return Loesungsantwort(
                subexercise_id=teilaufgabe.id,
                status=Loesungsstand.BLOCKED,
                ambiguity=teilaufgabe.ambiguity,
            )
        if vorhanden is not None:
            return self._fertig(teilaufgabe.id, vorhanden)

        return await self._loese_und_warte(teilaufgabe)

    def branch_for(self, teilaufgabe: Teilaufgabe) -> tuple[SolutionBranch, Loesung | None]:
        """Which of the three branches a call for this subexercise takes — **decided
        here, taken in `_beantworte`**.

        Order 44 needs the decision without the consequence: the workshop of the
        admin console must know whether `GET /get-solution/{subexerciseId}` would
        start a provider run *before* it sends the request, because a run costs
        money. A second copy of these three lines in `app/admin/` would be a
        second truth about when this host spends money — so `_beantworte` asks
        this method itself, and there is one.

        No `await` in here, and that is part of the assurance of
        `_starte_oder_finde`: the way from `hole()` to the run table stays free
        of suspension points.
        """
        if teilaufgabe.ambiguity:
            return SolutionBranch.BLOCKED, None
        vorhanden = self._inhalte.juengste_loesung(teilaufgabe.id)
        if vorhanden is not None:
            return SolutionBranch.STORED, vorhanden
        return SolutionBranch.RUN, None

    def would_start_run(self, subexercise_id: str) -> bool | None:
        """Whether a call for this id would start — or join — a provider run.

        `None` for an id this host does not know. `True` also while a solve for
        it is already running: the caller would wait on a run, and "this costs
        nothing" is not what a preview should say about that.
        """
        teilaufgabe = self._inhalte.teilaufgabe(subexercise_id)
        if teilaufgabe is None:
            return None
        return self.branch_for(teilaufgabe)[0] is SolutionBranch.RUN

    async def _loese_und_warte(self, teilaufgabe: Teilaufgabe) -> Loesungsantwort:
        """Startet oder findet den Lauf und wartet bis zur Grenze (Regel Z).

        **Die Zahl gleichzeitig offener Wartender ist begrenzt.** Ist kein Platz
        frei, wird nicht gewartet und auch nicht auf einen Platz gewartet: Der
        Aufrufer bekommt sofort `pending`. Das ist ausdruecklich kein Fehler und
        keine stille Verschlechterung — Regel Z verlangt eine Antwort innerhalb
        des Tool-Fensters, und genau die kommt. Eine Warteschlange vor der
        Warteschlange verlagerte die Verbindungserschoepfung nur.

        Ohne diese Grenze waere die Route ein Erschoepfungshebel: 240 s
        Haltezeit je Anfrage, und die einzige Voraussetzung ist eine gueltige
        Teilaufgabenkennung.
        """
        lauf = self._starte_oder_finde(teilaufgabe)

        with self._long_polls.platz(teilaufgabe.id) as platz_frei:
            if not platz_frei:
                logger.warning(
                    "long poll shed",
                    extra={
                        "event": "oracle_long_poll_shed",
                        "subexercise_id": teilaufgabe.id,
                        "reason": "too_many_open_long_polls",
                    },
                )
                return self._wartet_noch(teilaufgabe.id)
            try:
                # `shield`, und das ist der Kern der Gleichzeitigkeit: Laeuft
                # **diesem** Wartenden die Zeit ab, darf der gemeinsame Lauf
                # nicht mit abgebrochen werden — sonst zerstoerte der erste
                # Abbrecher die Arbeit aller anderen und der naechste Aufruf
                # zahlte sie noch einmal.
                ausgang = await asyncio.wait_for(
                    asyncio.shield(lauf), timeout=self._warte_sekunden
                )
            except TimeoutError:
                return self._wartet_noch(teilaufgabe.id)
            except asyncio.CancelledError:
                if lauf.cancelled():
                    # Der Host faehrt herunter. Ein `pending` waere hier die
                    # falsche Auskunft: Es kommt niemand mehr, der diesen Lauf
                    # beendet, und der Agent wartete auf nichts.
                    return self._gescheitert(teilaufgabe.id)
                raise

        if ausgang.loesung is None:
            return self._gescheitert(teilaufgabe.id)
        return self._fertig(teilaufgabe.id, ausgang.loesung)

    # --- Gleichzeitigkeit -----------------------------------------------------

    def _starte_oder_finde(self, teilaufgabe: Teilaufgabe) -> asyncio.Task[Solveausgang]:
        """**Ein Lauf je Teilaufgabe, auch bei gleichzeitigen Erstanfragen.**

        Diese Methode enthaelt kein `await`, und das ist die ganze Zusicherung:
        Zwischen dem Blick in `self._laeufe` und dem Eintrag kann kein anderer
        Task laufen, weil die Event-Loop nur an Await-Punkten wechselt. Auch der
        Weg hierher ist frei von Await — von `hole()` ueber `_beantworte()` bis
        hierher wird nur die Datenbank synchron gelesen. Zwei gleichzeitige
        Erstanfragen sehen deshalb entweder beide keinen Lauf und **eine** von
        ihnen legt ihn an, oder die zweite findet den Lauf der ersten.

        Ein `asyncio.Lock` waere hier nicht falsch, aber er waere eine Zusage
        ueber eine Stelle, an der ohnehin nichts passieren kann — und er
        verdeckte, dass die Eigenschaft an der Abwesenheit von `await` haengt.

        **Ein abgeschlossener Lauf wird nicht wiederverwendet.** War er
        erfolgreich, steht seine Loesung in der Datenbank und `_beantworte` ist
        gar nicht bis hierher gekommen. War er es nicht, ist ein neuer Versuch
        die richtige Antwort auf eine neue Frage — bezahlt wird er, und der
        Kostendeckel ist die Stelle, an der das begrenzt wird.
        """
        vorhanden = self._laeufe.get(teilaufgabe.id)
        if vorhanden is not None and not vorhanden.done():
            return vorhanden

        lauf = asyncio.create_task(
            self._fuehre_aus(teilaufgabe), name=f"oracle-solve:{teilaufgabe.id}"
        )
        self._laeufe[teilaufgabe.id] = lauf
        lauf.add_done_callback(lambda beendet: self._vergiss(teilaufgabe.id, beendet))
        return lauf

    def _vergiss(self, subexercise_id: str, beendet: asyncio.Task[Solveausgang]) -> None:
        """Raeumt den beendeten Lauf weg — **nur den eigenen**.

        Ohne den Vergleich koennte dieser Rueckruf den Nachfolgelauf derselben
        Teilaufgabe aus der Tabelle nehmen, und zwei Anfragen bekaemen wieder
        zwei Laeufe. Ohne das Aufraeumen ueberhaupt wuechse die Tabelle mit jeder
        je geloesten Teilaufgabe — ein stiller Speicherhebel fuer einen
        langlebigen Host.
        """
        if self._laeufe.get(subexercise_id) is beendet:
            self._laeufe.pop(subexercise_id, None)

    async def shutdown(self) -> int:
        """Bricht laufende Solves ab und meldet ihre Zahl.

        Es bleibt dabei **kein halber Zustand** zurueck: Ein abgebrochener Lauf
        hat nichts geschrieben, und die Datenbank kennt keinen Zwischenstand
        `pending`. Genau das war beim alten Pfad die Gefahr — ein `pending` im
        Prozessspeicher, das nach dem Abbruch niemand mehr auf `failed` setzte
        und auf das ein Long-Poll bis zur Grenze wartete.
        """
        offen = [lauf for lauf in self._laeufe.values() if not lauf.done()]
        for lauf in offen:
            lauf.cancel()
        if self._laeufe:
            await asyncio.gather(*self._laeufe.values(), return_exceptions=True)
        self._laeufe.clear()
        return len(offen)

    # --- Der Lauf selbst ------------------------------------------------------

    async def _fuehre_aus(self, teilaufgabe: Teilaufgabe) -> Solveausgang:
        """Der Hintergrundlauf. Endet **immer** in einem der beiden Ausgaenge."""
        beginn = time.perf_counter()
        try:
            loesung = await self._solve(teilaufgabe)
            ausgang = Solveausgang(loesung=loesung)
        except HostError as fehler:
            ausgang = Solveausgang(loesung=None, grund=_grund(fehler))
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - siehe Begruendung
            # Bewusst breit: Diese Aufgabe laeuft ohne Aufrufer. Eine Ausnahme,
            # die hier entkaeme, verschwaende in der Task-Ausnahme, und der
            # Wartende bekaeme sie als Abbruch statt als Auskunft. Der Grund ist
            # absichtlich nichtssagend — ein Ausnahmetyp koennte Pfade oder
            # Werte tragen und gehoert in kein Log dieses Hosts.
            ausgang = Solveausgang(loesung=None, grund="internal_error")

        logger.info(
            "oracle solve",
            extra={
                "event": "oracle_solve",
                "subexercise_id": teilaufgabe.id,
                "duration_ms": round((time.perf_counter() - beginn) * 1000, 1),
                "reason": "ready" if ausgang.loesung is not None else (ausgang.grund or "failed"),
            },
        )
        return ausgang

    async def _solve(self, teilaufgabe: Teilaufgabe) -> Loesung:
        """Ein Providerlauf, danach **ein** Schreibvorgang.

        Der Lauf selbst steht in `loese_text()`: Er ist dieselbe Sache, ob ihn
        die Route ausloest oder die Einzellauf-CLI, und zwei Fassungen davon
        waeren zwei Wahrheiten ueber den Prompt, an dem Lino feilt.

        Hier steht nur, was die Route zusaetzlich tut: schreiben.
        """
        lauf = await self.loese_text(
            teilaufgabe.subexercise_md,
            user_id=self._nutzer_von(teilaufgabe),
            subexercise_id=teilaufgabe.id,
        )
        try:
            zeile = self._inhalte.schreibe_loesung(
                loesung_id=self._ids.new_id(LOESUNG_PREFIX),
                teilaufgabe_id=teilaufgabe.id,
                solution_md=lauf.markdown,
                solution_json=json.dumps(
                    lauf.loesung.model_dump(mode="json", by_alias=True), ensure_ascii=False
                ),
                origin=HERKUNFT,
                jetzt=self._clock.now(),
                # Der Zaehler, wie er stand, als dieser Lauf begann (Auftrag 30a
                # §3). `teilaufgabe` ist die Zeile, mit der `_starte_oder_finde`
                # den Lauf angelegt hat — gelesen, bevor der erste `await` fiel.
                erwarteter_stand=teilaufgabe.sol_counter,
            )
        except FassungUeberholtError as ueberholt:
            # **Ein Solve, der aelter ist als eine fremde Fassung, gilt nicht.**
            # Er kennt den Einwand nicht, der sie ausgeloest hat, und haette
            # dieselbe Chance, denselben Fehler noch einmal zu machen.
            #
            # Der Wartende geht deshalb nicht leer aus: Er bekommt die Fassung,
            # die **jetzt** gilt. Das ist mehr, als er vor Auftrag 30a bekam —
            # dort bekam er seine eigene, und sie war ab da die geltende.
            self._vermerke_verworfen(teilaufgabe, lauf, ueberholt)
            geltend = self._inhalte.juengste_loesung(teilaufgabe.id)
            if geltend is None:
                # Nicht konstruierbar: Der Zaehler steht hoeher als bei
                # Laufbeginn, also **wurde** geschrieben. Trotzdem kein `assert`
                # und kein stiller Weiterlauf — wer hier landet, hat eine
                # geloeschte Zeile, und darueber soll der Lauf scheitern statt
                # eine Loesung zu erfinden.
                raise
            return geltend
        # **Ergaenzen, nicht ersetzen** (`FEATURE-MATH-SYMBOLS.md` §4): Eine
        # Klasse, die A gesehen hat und B nicht braucht, bleibt stehen. Die
        # Palette darf grosszuegiger sein als der Loesungsweg, nur nicht enger
        # als die Aufgabe.
        #
        # **Nach** dem Schreiben der Loesung: Die Loesung ist das Ergebnis, die
        # Palette ihre Nebenwirkung. Scheiterte die Ergaenzung, waere die Loesung
        # trotzdem geschrieben — andersherum haette der Lernende eine breitere
        # Palette und keine Loesung.
        #
        # **Und seit Auftrag 30a scheitert sie nicht mehr nach aussen** (§4,
        # Host-Review 30 B-3 iv): Bis dahin lief der Aufruf ungefangen; ein
        # Fehler darin machte aus einer geschriebenen Loesung einen
        # Hintergrundlauf ohne Ergebnis. Dieselbe Entscheidung gilt fuer Modul C
        # (`rueckfrage/service.py`), wo die Folge schwerer wog.
        #
        # **Since order 46 the operator can lock the palette** (§6). Then nothing
        # is added, and what this run wanted to add is *recorded on its row* —
        # through the same `vermerke()` a discarded version uses, so the latch
        # has no write path of its own.
        zugang = self._zugang(self._nutzer_von(teilaufgabe), teilaufgabe.id)
        if lauf.laufkennungen:
            # The anchor nobody wrote until order 46 (§7.2): from the version to
            # the run that produced it.
            zugang.link_solution(lauf.laufkennungen[-1], zeile.id)
        if lauf.loesung.symbol_classes:
            try:
                palette = self._inhalte.extend_symbol_classes(
                    teilaufgabe.id, lauf.loesung.symbol_classes
                )
                if palette.refused and lauf.laufkennungen:
                    zugang.vermerke(lauf.laufkennungen[-1], latch_note(palette.refused))
            except Exception:  # noqa: BLE001 - siehe Begruendung darueber
                logger.warning(
                    "symbolpalette nicht ergaenzt",
                    extra={
                        "event": "oracle_symbolpalette_ausfall",
                        "subexercise_id": teilaufgabe.id,
                        "reason": "append_failed",
                    },
                )
        return zeile

    def _vermerke_verworfen(
        self, teilaufgabe: Teilaufgabe, lauf: Loesungslauf, ueberholt: FassungUeberholtError
    ) -> None:
        """Traegt den verworfenen — und bezahlten — Lauf in `runs` nach.

        Wortgleich mit Modul C und aus demselben Grund: **Verwerfen heisst nicht
        geltend werden, nicht nie stattgefunden haben** (Auftrag 30a §3).
        """
        logger.warning(
            "oracle solve ueberholt",
            extra={
                "event": "oracle_solve_ueberholt",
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

    async def loese_text(
        self,
        subexercise_md: str,
        *,
        user_id: str | None = None,
        subexercise_id: str | None = None,
    ) -> Loesungslauf:
        """**Ein** Providerlauf auf **einem** Aufgabentext. Schreibt nichts.

        Der Schnitt liegt genau hier, weil die Einzellauf-CLI genau das braucht:
        denselben Prompt, dieselben Bloecke, dieselbe Ausgabepruefung, dasselbe
        Rendering — und **keinen** Schreibvorgang. Wuerde sie stattdessen die
        Route benutzen, bekaeme der zweite Aufruf die gespeicherte Loesung
        zurueck und nie wieder einen Lauf; ein Werkzeug zum Feilen an einem
        Prompt, das beim zweiten Versuch nicht mehr laeuft, ist keines.

        Die Reihenfolge ist die der Kosten: Prompt und Klassenblock kommen aus
        der Datenbank, **bevor** ein Lauf hinausgeht — ein fehlender Prompt
        bricht laut ab, ohne dass Geld ausgegeben wurde.

        Die Ausgabepruefung laeuft **innerhalb** des Providerzugangs. Damit zaehlt
        eine unbrauchbare Ausgabe als Wiederholgrund und nicht als Endzustand:
        Der erste Lauf ist ohnehin bezahlt, und ein zweiter kann eine brauchbare
        Loesung liefern.
        """
        prompt = self._lade_prompt()
        block = self._stammdaten.klassenblock(self._sprache)
        bekannte = frozenset(eintrag.id for eintrag in block)
        # Die **gelieferte** Sprache und nicht die angefragte (Bericht 34 §9.1).
        # Sie reist im Block mit und steht damit in `runs.request_blocks`; ohne
        # sie waere ein Auswertungsunterschied nach einer Sprachumstellung nicht
        # erklaerbar.
        geliefert = block[0].sprache if block else self._sprache

        notizen: list[str] = []

        def montiere(ergebnis: OracleProviderResult) -> tuple[Teilloesung, str]:
            ausgabe = LoesungModelOutput.model_validate(ergebnis.payload)
            geprueft = pruefe_ausgabe(ausgabe, bekannte_klassen=bekannte)
            notizen.extend(geprueft.notizen)
            markdown = render_loesung_markdown(geprueft.loesung)
            if len(markdown) > MAX_LOESUNG_MARKDOWN:
                # Innerhalb der Montage und damit ein Wiederholgrund: Eine
                # entgleiste Ausgabe soll einen zweiten Versuch bekommen, statt
                # den Lauf mit einer Antwort zu beenden, die kein Agent lesen
                # kann.
                raise OracleOutputError("loesung_zu_lang")
            return geprueft.loesung, markdown

        laufkennungen: list[str] = []
        loesung, markdown = await self._zugang(user_id, subexercise_id).run(
            system_prompt=prompt.text,
            user_blocks=build_solver_blocks(
                subexercise_md=subexercise_md,
                klassen=[(eintrag.id, eintrag.label) for eintrag in block],
                sprache=geliefert,
            ),
            output_schema=loesung_output_schema(),
            schema_name=SCHEMA_NAME,
            montiere=montiere,
            notizen=notizen,
            laufkennungen=laufkennungen,
        )
        return Loesungslauf(
            loesung=loesung,
            markdown=markdown,
            prompt_id=prompt.prompt_id,
            prompt_version=prompt.version,
            klassensprache=geliefert,
            notizen=tuple(notizen),
            laufkennungen=tuple(laufkennungen),
        )

    def _nutzer_von(self, teilaufgabe: Teilaufgabe) -> str | None:
        """Gegen wessen Kontingent dieser Lauf zaehlt.

        Die Kennung steht an der **Aufgabe** und nicht an der Teilaufgabe: Ein
        Blatt gehoert jemandem, seine Teilaufgaben erben das. Solange `users`
        leer ist und niemand angemeldet war, ist sie `None` — dann traegt der
        Zugang die Vorgabekennung aus der Konfiguration (`composition.py`), und
        alle Aufrufer teilen sich ein Kontingent. Das ist bei einem Lernenden
        exakt und bei zweien ein offener Punkt, den erst eine Anmeldung schliesst
        (Auftrag 28a §8, Stufe P).
        """
        aufgabe = self._inhalte.aufgabe(teilaufgabe.exercise_id)
        return None if aufgabe is None else aufgabe.user_id

    def _lade_prompt(self) -> Promptzeile:
        """Der aktive B-Prompt **aus der Tabelle** (Grundsatz K).

        Ein fehlender, doppelter oder in seinem Hash nicht passender Prompt ist
        ein Betriebsproblem und kein Providerfehler — der Host ist dann fuer
        diese Route schlicht nicht einsatzfaehig. Es gibt ausdruecklich keinen
        Ersatztext: Der Prompt traegt die gesamte Vertrauens- und
        Sicherheitsgrenze.
        """
        try:
            return self._prompts.fuer_modul("b")
        except PromptError as fehler:
            raise HostError(
                ErrorCode.SERVICE_NOT_READY,
                {"module": "oracle", "reason": "prompt_unavailable"},
            ) from fehler

    # --- Die drei Antwortformen -----------------------------------------------

    def _fertig(self, subexercise_id: str, loesung: Loesung) -> Loesungsantwort:
        return Loesungsantwort(
            subexercise_id=subexercise_id,
            status=Loesungsstand.READY,
            solution_md=loesung.solution_md,
        )

    def _wartet_noch(self, subexercise_id: str) -> Loesungsantwort:
        return Loesungsantwort(
            subexercise_id=subexercise_id,
            status=Loesungsstand.PENDING,
            retry_after_seconds=self._retry_after_seconds,
        )

    def _gescheitert(self, subexercise_id: str) -> Loesungsantwort:
        return Loesungsantwort(subexercise_id=subexercise_id, status=Loesungsstand.FAILED)


def _grund(fehler: HostError) -> str:
    """Kurzer, maschinenlesbarer Grund eines gescheiterten Laufs — ohne Interna."""
    details = fehler.details or {}
    grund = details.get("reason")
    return str(grund) if isinstance(grund, str) else fehler.code.value
