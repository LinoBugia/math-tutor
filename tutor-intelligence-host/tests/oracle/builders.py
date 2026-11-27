"""Bausteine für die Oracle-Tests.

Zwei Gestaltungsentscheidungen prägen alles hier.

**Gültig als Vorgabe, ungültig auf Ansage.** Jeder Builder liefert eine
vollständig gültige Struktur; `overrides` verletzt gezielt ein einzelnes Feld.
Ein Test, der eine Ablehnung prüft, zeigt damit in einer Zeile, *was* falsch war
— und nicht in dreißig Zeilen Aufbau, in denen es sich versteckt.

**Kein echter Provider, keine Kosten.** `ScriptedProvider` gibt vorbereitete
Nutzlasten zurück oder wirft vorbereitete Fehler. Die gesamte Fachlogik ist damit
ohne Modellaufruf prüfbar; genau dafür ist `OracleProvider` ein Port.

## Was Auftrag 30 hier entfernt hat

`canvas_image()`, `learner_context()`, `teilaufgabe()`, `aufgabe()`,
`unsicherheit()`, `manifest()`, `lege_payload_an()`, `reconsult_output()`,
`reconsult_ambiguity()` und `reconsult_request_payload()`. Alle zehn bauten
Strukturen des alten Pfads — Canvasbild, Lernkontext, Manifest,
Payload-Repository, Reconsultationsturn —, und keine davon gibt es noch.

An ihre Stelle treten `rueckfrage_output()` und `lege_loesung_an()`, beide auf
der Datenbank: Die Ausgangslage von Modul C ist eine Teilaufgabe mit einer
Loesung, und mehr braucht es nicht.

## Was Auftrag 28 hier geändert hat

Die Bausteine des alten Eingabevertrags von Modul A sind entfallen;
`aufgaben_output()` baut die Modellausgabe des **neuen** Modul A.
"""

from __future__ import annotations

import asyncio
from collections import deque
from typing import Any

from app.oracle.provider import (
    OracleProviderError,
    OracleProviderRequest,
    OracleProviderResult,
    ProviderUsage,
)

# --- Modellausgabe von Modul A -------------------------------------------------


def modell_teilaufgabe(
    label: str = "1a",
    subexercise_md: str = "Loese $x + 1 = 3$.",
    ambiguity: str | None = None,
    symbol_classes: list[str] | None = None,
) -> dict[str, Any]:
    """Eine Teilaufgabe in der **Modellausgabe** von Modul A."""
    return {
        "label": label,
        "subexerciseMd": subexercise_md,
        "ambiguity": ambiguity,
        "symbolClasses": symbol_classes
        if symbol_classes is not None
        else ["gleichungen-und-ungleichungen", "zahlen-und-rechenoperationen", "stufe-mittelstufe"],
    }


def aufgaben_output(subexercises: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Eine vollstaendige, gueltige Modellausgabe von **Modul A** (Auftrag 28).

    `subexercises=[]` ist eine ausdrueckliche Angabe und wird nicht durch die
    Vorgabe ersetzt. Ein Loesungsfeld gibt es hier nicht — das Schema hat keines,
    und genau das ist der Punkt.
    """
    return {
        "subexercises": [modell_teilaufgabe()]
        if subexercises is None
        else subexercises
    }


def verification(
    method: str = "substitution",
    result: str = "passed",
    details: str = "Einsetzen von $x = 2$ ergibt $2 + 1 = 3$.",
) -> dict[str, Any]:
    return {"method": method, "result": result, "detailsMarkdown": details}


def solution(
    *,
    final_answer: str = "$x = 2$",
    steps: list[dict[str, Any]] | None = None,
    verification_block: dict[str, Any] | None = None,
    alternatives: list[dict[str, Any]] | None = None,
    mistakes: list[dict[str, Any]] | None = None,
    topics: list[str] | None = None,
    symbol_classes: list[str] | None = None,
) -> dict[str, Any]:
    """Eine vollstaendige, gueltige Modellausgabe von **Modul B** (Auftrag 29).

    Gegenueber der Fassung bis Auftrag 28 fehlen `ambiguityIndexes` und
    `dependsOnStepIndexes`: Beide zeigten in Strukturen, die es nicht mehr gibt
    (Unsicherheitsliste, Schrittgraph). Neu ist `symbolClasses` — Modul B
    **ergaenzt** die Palette (`FEATURE-MATH-SYMBOLS.md` §4).
    """
    return {
        "finalAnswerMarkdown": final_answer,
        # `steps is None` und nicht `steps or …`: Eine ausdrueckliche leere Liste
        # ist ein eigener Testfall (eine Loesung ohne Weg), und ein Vorgabewert,
        # der bei `[]` einspringt, machte ihn unausdrueckbar.
        "solutionSteps": [
            {
                "title": "Isolieren",
                "derivationMarkdown": "$x + 1 = 3 \\Rightarrow x = 3 - 1$",
                "justificationMarkdown": "Subtraktion derselben Zahl auf beiden Seiten.",
            },
            {
                "title": "Auswerten",
                "derivationMarkdown": "$x = 2$",
                "justificationMarkdown": "Ausrechnen der Differenz.",
            },
        ]
        if steps is None
        else steps,
        "alternativeApproaches": alternatives
        or [
            {
                "title": "Probieren",
                "outlineMarkdown": "Ganze Zahlen einsetzen, bis die Gleichung stimmt.",
                "tradeoffsMarkdown": "Anschaulich, aber nicht verallgemeinerbar.",
            }
        ],
        "verification": verification_block or verification(),
        "topics": topics or ["Lineare Gleichungen"],
        "prerequisites": ["Aequivalenzumformung"],
        "commonMistakes": mistakes
        or [
            {
                "mistakeMarkdown": "$x = 3 + 1$",
                "whyItFailsMarkdown": "Die Umkehroperation von $+1$ ist $-1$.",
                "diagnosticHintMarkdown": "Probe machen lassen.",
            }
        ],
        "tutorBriefing": {
            "learningObjectiveMarkdown": "Aequivalenzumformung verstehen.",
            "recommendedScaffolding": ["Nach der Umkehroperation fragen."],
            "questionsToAsk": ["Was macht die $+1$ auf der linken Seite?"],
            "doNotRevealImmediately": ["Das Ergebnis $x = 2$."],
        },
        "symbolClasses": (
            ["gleichungen-und-ungleichungen"] if symbol_classes is None else symbol_classes
        ),
    }


def solver_output(**overrides: Any) -> dict[str, Any]:
    """Eine vollstaendige, gueltige Modellausgabe von **Modul B**.

    Strukturgleich mit `solution()`: Modul B liefert genau eine Loesung und
    sonst nichts.
    """
    return solution(**overrides)


def rueckfrage_output(
    *,
    response: str = (
        "Die Substitution ist zulaessig; die Ruecksubstitution fehlt. Frage nach, was $u$ war."
    ),
    revised_solution: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Eine vollstaendige, gueltige Modellausgabe von **Modul C** (Auftrag 30).

    Zwei Felder, und die Vorgabe ist der haeufigere Fall: eine Antwort **ohne**
    Aenderung an der Loesung. Wer die Aenderung meint, uebergibt
    `revised_solution=solution(...)` — dieselbe Struktur, die Modul B liefert,
    weil beide in dieselbe Zeile schreiben.
    """
    return {"responseMarkdown": response, "revisedSolution": revised_solution}


def rueckfrage_request_payload(**overrides: Any) -> dict[str, Any]:
    """Der Koerper von `POST /reconsult`.

    Drei Felder, keines davon Referenzzustand: `subexerciseMd` und `solutionMd`
    holt der Dienst aus der Datenbank, und der Aufrufer kann sie deshalb nicht
    unterschieben.
    """
    payload: dict[str, Any] = {
        "subexerciseId": "sub_1",
        "query": "Ist dieser Weg korrekt?",
        "currentCanvasMarkdown": "$u = 4$",
    }
    payload.update(overrides)
    return payload


# --- Provider -------------------------------------------------------------------


class ScriptedProvider:
    """Ein `OracleProvider`, der vorbereitete Antworten abspielt.

    Jedes Element der Skriptliste ist entweder eine Nutzlast (dict) oder ein
    `OracleProviderError`. Ist die Liste leer, wird die letzte Nutzlast
    wiederholt — das hält Tests kurz, die den Provider nur einmal interessieren.
    """

    def __init__(
        self,
        *script: dict[str, Any] | OracleProviderError,
        provider: str = "fake-provider",
        model: str = "fake-model-1",
        available: bool = True,
    ) -> None:
        self._script: deque[dict[str, Any] | OracleProviderError] = deque(script)
        self._letzte: dict[str, Any] | OracleProviderError | None = None
        self._provider = provider
        self._model = model
        self._available = available
        #: Jeder Aufruf wird mitgeschrieben — Grundlage der Sicherheitstests.
        self.calls: list[OracleProviderRequest] = []

    @property
    def provider(self) -> str:
        return self._provider

    @property
    def model(self) -> str:
        return self._model

    @property
    def available(self) -> bool:
        return self._available

    @property
    def call_count(self) -> int:
        return len(self.calls)

    async def complete(self, request: OracleProviderRequest) -> OracleProviderResult:
        self.calls.append(request)
        if self._script:
            naechstes = self._script.popleft()
            self._letzte = naechstes
        elif self._letzte is not None:
            naechstes = self._letzte
        else:  # pragma: no cover - ein Test ohne Skript ist ein Testfehler
            raise AssertionError("ScriptedProvider ohne Skript aufgerufen.")

        if isinstance(naechstes, OracleProviderError):
            raise naechstes
        return OracleProviderResult(
            payload=naechstes,
            provider=self._provider,
            model=self._model,
            latency_ms=1.5,
            usage=ProviderUsage(input_tokens=1200, output_tokens=800),
        )


class RoutedProvider:
    """Ein `OracleProvider`, der nach **Ausgabeschema** antwortet statt nach Reihenfolge.

    Nach dem Split von Auftrag 21 laufen in einem Szenario drei verschiedene
    Module über denselben Providerport, und zwar in einer Reihenfolge, die der
    Test nicht immer festlegt: Modul B läuft im Hintergrund, und der Abruf des
    Agenten kann ihn selbst anstoßen. Ein rein positionsgebundenes Skript wäre
    dann kein Prüfmittel mehr, sondern eine Wette auf die Ablaufreihenfolge.

    Dieser Provider antwortet deshalb anhand von `schema_name` — genau der
    Angabe, die das aufrufende Modul selbst gesetzt hat. Wo die *Reihenfolge*
    der Läufe geprüft werden soll (Wiederholungen, Fehlerskripte), bleibt
    `ScriptedProvider` das richtige Werkzeug.
    """

    #: Schemaname je Modul. Er kommt aus `app/oracle/*/service.py`.
    AUFGABE_SCHEMA = "oracle_aufgabenerfassung"
    SOLVER_SCHEMA = "oracle_teilaufgabenloesung"
    RECONSULT_SCHEMA = "oracle_reconsultation"

    def __init__(
        self,
        *,
        aufgabe: dict[str, Any] | OracleProviderError | None = None,
        solver: dict[str, Any] | OracleProviderError | None = None,
        reconsult: dict[str, Any] | OracleProviderError | None = None,
        provider: str = "fake-provider",
        model: str = "fake-model-1",
        available: bool = True,
    ) -> None:
        self._antworten: dict[str, dict[str, Any] | OracleProviderError] = {
            self.AUFGABE_SCHEMA: aufgabe if aufgabe is not None else aufgaben_output(),
            self.SOLVER_SCHEMA: solver if solver is not None else solver_output(),
            self.RECONSULT_SCHEMA: (
                reconsult if reconsult is not None else rueckfrage_output()
            ),
        }
        self._provider = provider
        self._model = model
        self._available = available
        #: Jeder Aufruf wird mitgeschrieben — Grundlage der Sicherheitstests.
        self.calls: list[OracleProviderRequest] = []

    @property
    def provider(self) -> str:
        return self._provider

    @property
    def model(self) -> str:
        return self._model

    @property
    def available(self) -> bool:
        return self._available

    @property
    def call_count(self) -> int:
        return len(self.calls)

    def setze(self, schema_name: str, antwort: dict[str, Any] | OracleProviderError) -> None:
        """Tauscht die Antwort **eines** Moduls aus.

        Als Methode und nicht ueber das private Feld: Ein Test, der in die
        Innereien eines Testbausteins greift, macht dessen Bauform zur
        Schnittstelle — und die naechste Aenderung daran ist dann ein Umbau von
        zwanzig Testdateien.
        """
        self._antworten[schema_name] = antwort

    def calls_for(self, schema_name: str) -> list[OracleProviderRequest]:
        """Alle Läufe eines Moduls — die Grundlage der Modulgrenzentests."""
        return [aufruf for aufruf in self.calls if aufruf.schema_name == schema_name]

    async def complete(self, request: OracleProviderRequest) -> OracleProviderResult:
        self.calls.append(request)
        naechstes = self._antworten.get(request.schema_name)
        if naechstes is None:  # pragma: no cover - ein unbekanntes Schema ist ein Testfehler
            raise AssertionError(f"RoutedProvider kennt {request.schema_name} nicht.")
        if isinstance(naechstes, OracleProviderError):
            raise naechstes
        return OracleProviderResult(
            payload=naechstes,
            provider=self._provider,
            model=self._model,
            latency_ms=1.5,
            usage=ProviderUsage(input_tokens=1200, output_tokens=800),
        )


# --- A provider that holds the solve until the test lets it go -------------------
#
# Moved here from `tests/oracle/test_regel_z.py`, so that no test module takes
# a helper from another test module.


class TorProvider(RoutedProvider):
    """Ein Provider, dessen Solverlauf erst auf ein Signal hin antwortet.

    Damit lässt sich der Zustand `pending` beliebig lange halten, ohne dass ein
    Test auf eine Uhr angewiesen wäre.
    """

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)  # type: ignore[arg-type]
        self.tor = asyncio.Event()
        #: Wird gesetzt, sobald der Solverlauf wirklich am Tor steht.
        #:
        #: Nicht `calls` abfragen: Die Liste fuellt `RoutedProvider.complete()`,
        #: und die laeuft erst **nach** dem Tor. Ein Test, der darauf wartete,
        #: wartete auf etwas, das genau dann nicht passiert.
        self.angefangen = asyncio.Event()

    async def complete(self, request: OracleProviderRequest) -> OracleProviderResult:
        if request.schema_name == RoutedProvider.SOLVER_SCHEMA:
            self.angefangen.set()
            await self.tor.wait()
        return await super().complete(request)


async def warte_auf_lauf(provider: TorProvider) -> None:
    """Gibt der Event-Loop so lange nach, bis der Solverlauf wirklich haengt.

    Kein `sleep` mit einer geratenen Zahl: Der Test wartet auf einen
    **Zustand** — den ersten Aufruf des Providers — und nicht auf eine Zeit.
    """
    await asyncio.wait_for(provider.angefangen.wait(), timeout=5)


# --- Ausgangslage von Modul B ---------------------------------------------------


def lege_teilaufgabe_an(
    datenbank: Any,
    *,
    subexercise_md: str = "Loese $x + 1 = 3$.",
    ambiguity: str | None = None,
    teilaufgabe_id: str = "sub_1",
    aufgabe_id: str = "ex_1",
    user_id: str | None = None,
    symbol_classes: tuple[str, ...] = ("zahlen-und-rechenoperationen",),
    jetzt: Any = None,
) -> Any:
    """Eine Aufgabe samt **einer** Teilaufgabe in der Datenbank.

    Die Ausgangslage von Modul B, ausdruecklich hingeschrieben statt durch einen
    A-Lauf erzeugt: Ein Test ueber den Solver soll zeigen, worauf er laeuft, und
    nicht ein anderes Modul dafuer starten (dieselbe Entscheidung wie bei
    `lege_payload_an` in Auftrag 28).
    """
    from datetime import UTC, datetime

    from app.storage.inhalte import Inhalte

    zeitpunkt = jetzt or datetime(2026, 9, 7, 12, 0, tzinfo=UTC)
    inhalte = Inhalte(datenbank)
    if user_id is not None and inhalte.nutzer(user_id) is None:
        # `exercises.user_id` ist ein Fremdschluessel. Ein Test, der eine
        # Nutzerkennung meint, meint auch den Nutzer.
        inhalte.lege_nutzer_an(user_id=user_id, jetzt=zeitpunkt)
    inhalte.lege_aufgabe_an(
        aufgabe_id=aufgabe_id,
        source_file="blatt.png",
        jetzt=zeitpunkt,
        user_id=user_id,
    )
    return inhalte.lege_teilaufgabe_an(
        teilaufgabe_id=teilaufgabe_id,
        aufgabe_id=aufgabe_id,
        ordinal=1,
        label="1a",
        subexercise_md=subexercise_md,
        ambiguity=ambiguity,
        symbol_classes=symbol_classes,
        jetzt=zeitpunkt,
    )


def lege_loesung_an(
    datenbank: Any,
    *,
    teilaufgabe_id: str = "sub_1",
    solution_md: str = "## Final answer\n\n$x = 2$\n",
    origin: str = "solver",
    loesung_id: str = "sol_1",
    solution_json: str | None = None,
    jetzt: Any = None,
) -> Any:
    """Eine **fertige** Referenzloesung in `solutions` — die Ausgangslage von Modul C.

    Ausdruecklich hingeschrieben und nicht durch einen B-Lauf erzeugt: Ein Test
    ueber Modul C soll zeigen, worauf er laeuft (dieselbe Entscheidung wie bei
    `lege_teilaufgabe_an`). Der Weg geht ueber `Inhalte.schreibe_loesung()` und
    nicht ueber ein `INSERT` von Hand — sonst liefe `sol_counter` an der
    Ausgangslage vorbei, und der erste echte Schreibvorgang bekaeme eine
    Fassungsnummer, die es schon gibt.
    """
    from datetime import UTC, datetime

    from app.storage.inhalte import Inhalte

    return Inhalte(datenbank).schreibe_loesung(
        loesung_id=loesung_id,
        teilaufgabe_id=teilaufgabe_id,
        solution_md=solution_md,
        solution_json=solution_json,
        origin=origin,
        jetzt=jetzt or datetime(2026, 9, 8, 12, 0, tzinfo=UTC),
    )
