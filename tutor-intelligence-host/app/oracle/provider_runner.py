"""Providerzugang: ein Lauf, ein Zeitbudget, höchstens eine Wiederholung.

Bis Auftrag 21 stand diese Logik in `service.py` und wurde dort zweimal
ausgeschrieben — einmal für die Initialanalyse, einmal für die Reconsultation.
Nach dem Split braucht sie **jedes** der drei Fachmodule. Sie hier zu bündeln
ist deshalb keine Kosmetik: Drei Kopien einer Wiederholregel driften
auseinander, und die Regel entscheidet über Kosten.

Drei Eigenschaften, die unverändert aus `service.py` übernommen sind:

**Genau ein zusätzlicher Versuch.** Ein Reparaturdialog mit dem Modell würde
Kosten und Latenz verdoppeln, ohne dass jemand sähe, wie oft er läuft. Ein
einzelner Rate-Limit-Treffer oder ein einmalig verunglückter JSON-Block soll
aber nicht den ganzen Lauf kosten.

**Der Wartehinweis wird gedeckelt respektiert.** Gewartet wird nur, wenn danach
auch noch ein vollständiger Versuch in das Zeitbudget passt. Sonst scheitert der
Lauf sofort und ehrlich, statt die Wartezeit zu verbrennen und anschließend an
der äußeren Grenze zu enden.

**Montagefehler sind Wiederholgründe, Aufruferfehler nicht.** Die Montage läuft
als Rückruf *innerhalb* der Schleife. Wirft sie `ValidationError` oder
`OracleOutputError`, ist der Versuch verbraucht und die Schleife läuft weiter;
wirft sie `HostError`, ist der Fehler dem Aufrufer zuzurechnen und wandert
sofort nach oben. Ein zweiter Providerlauf könnte daran nichts ändern und würde
nur Geld kosten.

**Auftrag 22 haengt hier den Kostendeckel ein.** Der Zugang ist der einzige Weg
zum Provider und damit die einzige Stelle, an der sich Ausgaben vollstaendig
zaehlen lassen — einschliesslich der Wiederholversuche oben. Since modules B and
C were removed, module A is the only module that takes it. Der Zaehler selbst
steht in `app/oracle/cost_guard.py`; hier ist nur der Rueckruf, der vor **jedem
einzelnen** Providerlauf feuert.

Der Sitzungsbezug kommt nicht aus dem Zugang: Die Fachmodule kennen keine
Sitzung, und ihre Dateien sind gesperrt. Stattdessen bindet `OracleService` den
Zugang je Sitzung ueber `gebunden_an()` und uebergibt den Modulen die gebundene
Kopie. Keine Modulsignatur aendert sich dadurch.

**Auftrag 27 haengt hier den Transkriptschreiber ein.** Aus demselben Grund:
Dies ist die Stelle, an der die Laeufe aller drei Module ohnehin durchgehen, und
sie ist die einzige, die zugleich das Providerergebnis **und** den Ausgang der
Montage sieht. Ein Mitschnitt eine Schicht tiefer (um den Provider herum) wuesste
nicht, ob das Parsen gelang; einer eine Schicht hoeher saehe die gesendeten
Bloecke nicht, sondern nur die Absicht des Aufrufers.

Je **Versuch** eine Zeile, nicht je Anwendungsfall: Ein Wiederholversuch kostet
genauso viel wie der erste, und ein Protokoll, das ihn verschweigt, zeigt die
Haelfte der Ausgaben nicht.

Woher der Zugang weiss, welchen Prompt er gerade sendet: aus dem **Hash** des
Systemprompts. Er hat den Text in der Hand, und die `prompts`-Tabelle findet
darueber Kennung, Fassung und Modul — ohne dass sich eine einzige Signatur im
gesperrten Fachcode aendern muesste.

**Was hier niemals hineingeschrieben wird:** der Systemprompt selbst (er steht in
`prompts`, die Zeile nennt ihn ueber Kennung und Hash), der Providerschluessel
und das base64 des Bildes (nur Medientyp, Groesse und Inhalts-Hash).
"""

from __future__ import annotations

import asyncio
import hashlib
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import TypeVar

from pydantic import ValidationError

from app.core import shutdown
from app.core.context import current_request_id
from app.core.errors import ErrorCode, HostError
from app.oracle.limits import DEFAULT_MAX_OUTPUT_TOKENS
from app.oracle.model_output import OracleOutputError
from app.oracle.provider import (
    ContentBlock,
    DocumentBlock,
    ImageBlock,
    OracleProvider,
    OracleProviderError,
    OracleProviderRequest,
    OracleProviderResult,
    ProviderErrorCode,
    TextBlock,
)
from app.oracle.unpaid import (
    CANCELLED_AT_SHUTDOWN_REASON,
    CANCELLED_REQUEST_ABORTED_REASON,
    CREDENTIALS_REJECTED_REASON,
    NEVER_SENT_REASON,
)
from app.storage.promptspeicher import inhalts_hash
from app.storage.transkript import REGISTER, Laufprotokoll, Transkriptschreiber

T = TypeVar("T")

#: Ein einziger zusätzlicher Versuch bei transienten und Schemafehlern.
MAX_PROVIDER_ATTEMPTS = 2

#: Schemaname → Modulkennung, wie sie in `runs.module` steht.
#:
#: Der Schemaname ist das Einzige, was der Zugang ueber die fachliche Herkunft
#: eines Laufs weiss — die Fachmodule reichen ihn ohnehin mit, und ihre Dateien
#: sind gesperrt. Ein unbekannter Name landet **unter sich selbst** in der Zeile
#: und nicht unter „unbekannt": Eine Zeile soll sagen, was lief, und nicht, dass
#: diese Tabelle nicht nachgezogen wurde.
#:
#: Module A's schema only, since the cut of modules B and C. Their schemas
#: (`oracle_teilaufgabenloesung` → `b`, `oracle_reconsultation` → `c`) wrote the
#: rows that stay in `runs` with the module they name.
MODUL_JE_SCHEMA: dict[str, str] = {
    "oracle_aufgabenerfassung": "a",
}

#: Wie viele Hexstellen der Inhalts-Hash eines Bildes in der Blockreferenz zeigt.
BILD_HASHLAENGE = 12

#: Providerfehler → Hostfehler. Geschlossene Abbildung ohne Ausweichfall.
_ERROR_MAPPING: dict[ProviderErrorCode, ErrorCode] = {
    ProviderErrorCode.NOT_CONFIGURED: ErrorCode.PROVIDER_NOT_CONFIGURED,
    ProviderErrorCode.TIMEOUT: ErrorCode.REQUEST_TIMEOUT,
    ProviderErrorCode.RATE_LIMITED: ErrorCode.PROVIDER_UNAVAILABLE,
    ProviderErrorCode.UNAVAILABLE: ErrorCode.PROVIDER_UNAVAILABLE,
    ProviderErrorCode.INVALID_OUTPUT: ErrorCode.PROVIDER_UNAVAILABLE,
    # Ein 400 des Anbieters heißt: **unsere** Anfrage war unbrauchbar (Schema,
    # Modellname, Größe). Das ist ein Hostdefekt und keine Störung beim Anbieter.
    ProviderErrorCode.INVALID_REQUEST: ErrorCode.INTERNAL_ERROR,
    # Eine Sicherheitsablehnung des Anbieters. `provider_unavailable` ist der
    # nächstliegende Code der geschlossenen Menge; ein eigener, nicht
    # wiederholbarer `provider_refused` wäre genauer, verlangte aber eine
    # Änderung an `app/core/errors.py` (gesperrt). Siehe `docs/oracle-modul.md`.
    ProviderErrorCode.REFUSED: ErrorCode.PROVIDER_UNAVAILABLE,
}


def block_referenz(block: ContentBlock) -> str:
    """Ein Inhaltsblock in Protokollform — das Bild als Referenz, nie als base64.

    Der Hash macht zwei Laeufe vergleichbar, ohne 200 KB Protokollzeile: Gleicher
    Hash heisst gleiche Datei. Ein PDF (`DocumentBlock`) geht denselben Weg wie
    ein Bild — es ist genauso Quellinhalt und genauso gross. Ein abgeschnittenes
    base64 („die ersten 40 Zeichen") saehe hilfreich aus und beantwortete diese
    Frage nicht.

    Sie steht hier und nicht in der Einzellauf-CLI, obwohl sie dort zuerst
    entstand: `runs` und das Konsolenprotokoll muessen dasselbe zeigen, sonst
    laesst sich ein Einzellauf nicht mit einem Betriebslauf vergleichen — und
    genau dafuer ist die CLI da. Die CLI benutzt jetzt diese Funktion.
    """
    if isinstance(block, ImageBlock | DocumentBlock):
        art = "BILD" if isinstance(block, ImageBlock) else "DOKUMENT"
        rohbytes = block.data_base64.encode("ascii", errors="replace")
        inhalt = hashlib.sha256(rohbytes).hexdigest()[:BILD_HASHLAENGE]
        return (
            f"[{art}] mediaType={block.media_type} "
            f"base64Zeichen={len(block.data_base64)} sha256={inhalt}"
        )
    if isinstance(block, TextBlock):
        return block.text
    raise TypeError(f"Unbekannter Inhaltsblock: {type(block).__name__}")


async def _warte(sekunden: float) -> None:
    """Vorgabe-Schlafmittel der Wiederholschleife.

    Als benannte Funktion und nicht als `asyncio.sleep` direkt: Der Zugang nimmt
    sie als Parameter entgegen, damit ein Test das Warten durch eine Attrappe
    ersetzen kann. Ein Test, der echte Sekunden verstreichen lässt, wäre langsam
    und trotzdem ungenau.
    """
    await asyncio.sleep(sekunden)


@dataclass(frozen=True)
class Zeitbudget:
    """Wie viel Zeit ein einzelner Aufruf insgesamt noch hat.

    Der Wartehinweis eines Anbieters (`retry-after`) ist verbindlich, aber nicht
    unbegrenzt zumutbar: Wartet der Dienst 60 s und läuft dabei in die äußere
    Requestzeitgrenze, hat der Aufrufer einen `request_timeout` statt einer
    ehrlichen Fehlermeldung — und der zweite Versuch findet trotzdem nicht mehr
    statt. Deshalb wird nur gewartet, wenn danach auch noch ein vollständiger
    Versuch in das Budget passt.
    """

    beginn: float
    budget: float
    #: Was ein weiterer Providerlauf selbst noch braucht.
    reserve: float
    jetzt: Callable[[], float]

    def erlaubt_wartezeit(self, sekunden: float) -> bool:
        verbleibend = self.budget - (self.jetzt() - self.beginn)
        return sekunden <= verbleibend - self.reserve


class ProviderGateway:
    """Der einzige Weg der Fachmodule zum Provider.

    Ein Fachmodul beschreibt seinen Lauf (Systemprompt, Userblöcke,
    Ausgabeschema) und liefert eine Montagefunktion. Alles Übrige — Zeitbudget,
    Wiederholung, Fehlerabbildung — passiert hier. Since modules B and C were
    removed, module A is the only caller; until then all three ran through here.
    """

    def __init__(
        self,
        *,
        provider: OracleProvider,
        timeout_seconds: float,
        max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
        request_budget_seconds: float | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = _warte,
        zaehle_lauf: Callable[[], None] | None = None,
        transkript: Transkriptschreiber | None = None,
        user_id: str | None = None,
        subexercise_id: str | None = None,
    ) -> None:
        self._provider = provider
        self._timeout_seconds = timeout_seconds
        self._max_output_tokens = max_output_tokens
        #: Rueckruf vor jedem einzelnen Providerlauf. Wirft er `HostError`, ist
        #: der Kostendeckel erreicht und der Lauf findet **nicht** statt.
        #: Ohne Rueckruf verhaelt sich der Zugang wie vor Auftrag 22.
        self._zaehle_lauf = zaehle_lauf
        #: Der Transkriptschreiber dieses Zugangs. Ohne Angabe wird bei jedem
        #: Lauf das prozessweite Register gefragt — es ist die Vorgabe „keiner",
        #: solange `app/main.py` oder die CLI nichts eingetragen haben. Ein
        #: ausdruecklich uebergebener Schreiber gewinnt, damit ein Test nicht am
        #: Prozesszustand haengt.
        self._transkript = transkript
        #: Die äußere Zeitgrenze des Requests, soweit sie der Komposition bekannt
        #: ist. Ohne Angabe rechnet der Zugang mit dem, was er selbst
        #: verantwortet: alle Versuche zu ihrer vollen Providerzeitgrenze.
        self._request_budget_seconds = request_budget_seconds
        #: Wer diesen Zugang benutzt — steht in jeder `runs`-Zeile, die er
        #: schreibt. Sie ist der Schluessel, ueber den der Kostendeckel spaeter
        #: zaehlt, was bezahlt wurde (Auftrag 28a §3). Ohne Angabe bleibt die
        #: Spalte `NULL`: Solche Zeilen zaehlen gegen die globale Notbremse, aber
        #: gegen kein Nutzerkontingent.
        self._user_id = user_id
        #: An welcher Teilaufgabe dieser Lauf haengt. Sie steht in jeder
        #: `runs`-Zeile, die dieser Zugang schreibt (Auftrag 29 §3).
        #:
        #: Die Spalte gibt es seit Auftrag 27 und sie stand bis hierher leer:
        #: Es gab keine adressierbare Teilaufgabe. Ohne sie laesst sich nicht
        #: sagen, **wofuer** ein Lauf bezahlt wurde — und genau das ist die
        #: Frage beim Feilen an einem Prompt. Modul A laesst sie leer: Sein Lauf
        #: legt die Teilaufgaben erst an, er haengt an keiner.
        self._subexercise_id = subexercise_id
        self._monotonic = monotonic
        self._sleep = sleep

    @property
    def provider_name(self) -> str:
        return self._provider.provider

    @property
    def model(self) -> str:
        return self._provider.model

    @property
    def available(self) -> bool:
        return self._provider.available

    def gebunden_an(
        self,
        zaehle_lauf: Callable[[], None],
        *,
        user_id: str | None = None,
        subexercise_id: str | None = None,
    ) -> ProviderGateway:
        """Eine leichte Kopie dieses Zugangs mit eigenem Kostenrueckruf.

        Eine Kopie und keine Zustandsaenderung am geteilten Objekt: Der Zugang
        wird von mehreren gleichzeitigen Anfragen benutzt. Ein
        gesetzter und wieder zurueckgesetzter Rueckruf waere genau die Art
        geteilter Zustand, bei der zwei nebenlaeufige Anfragen die Buchung der
        jeweils anderen bekommen.

        Die Kopie teilt Provider und Konfiguration; sie haelt selbst keinen
        Zustand. Sie je Anwendungsfall neu zu bauen ist deshalb billig.
        """
        kopie = ProviderGateway(
            provider=self._provider,
            timeout_seconds=self._timeout_seconds,
            max_output_tokens=self._max_output_tokens,
            request_budget_seconds=self._request_budget_seconds,
            monotonic=self._monotonic,
            sleep=self._sleep,
            zaehle_lauf=zaehle_lauf,
            transkript=self._transkript,
            user_id=user_id if user_id is not None else self._user_id,
            subexercise_id=(
                subexercise_id if subexercise_id is not None else self._subexercise_id
            ),
        )
        return kopie

    async def run(
        self,
        *,
        system_prompt: str,
        user_blocks: list[ContentBlock],
        output_schema: dict[str, object],
        schema_name: str,
        montiere: Callable[[OracleProviderResult], T],
        notizen: list[str] | None = None,
        laufkennungen: list[str] | None = None,
    ) -> T:
        """Providerlauf, Parsen, Montage — mit höchstens einem Wiederholungsversuch.

        `notizen` ist eine Liste, die der **Aufrufer** haelt und die die Montage
        waehrend des Laufs fuellen darf. Sie landet in der `runs`-Zeile
        desselben Versuchs. Auftrag 28 §5.1 braucht das: Eine verworfene
        Symbolklasse ist kein Fehler und kein Ergebnis — sie ist eine
        Beobachtung ueber den Lauf, und ohne einen Ort dafuer waere „verworfen
        und im Transkript vermerkt" nicht erfuellbar, ohne die Zeile nach dem
        Schreiben noch einmal anzufassen.

        `laufkennungen` ist dieselbe Bauform fuer die **Kennungen** der Zeilen,
        die dieser Aufruf geschrieben hat — je Versuch eine, die letzte ist die
        des erfolgreichen. Sie wird gebraucht, weil sich erst **nach** dem Lauf
        entscheidet, ob sein Ergebnis gilt (Auftrag 30a §3): Wer eine verworfene
        Fassung in `runs` begruenden will, muss sagen koennen, **welche** Zeile
        er meint. Eine Liste beim Aufrufer und kein Feld an diesem Objekt: Ein
        Zugang wird von mehreren Anwendungsfaellen benutzt, und ein gemerkter
        „letzter Lauf" waere genau die Art geteilter Zustand, bei der zwei
        gleichzeitige Anfragen die Zeile der jeweils anderen nachtragen.
        """
        anfrage = OracleProviderRequest(
            system_prompt=system_prompt,
            user_blocks=user_blocks,
            output_schema=dict(output_schema),
            schema_name=schema_name,
            max_output_tokens=self._max_output_tokens,
            timeout_seconds=self._timeout_seconds,
        )

        budget = self._neues_zeitbudget()
        letzter_grund = "unknown"
        for versuch in range(MAX_PROVIDER_ATTEMPTS):
            protokoll = self._beginne_protokoll(anfrage, schema_name)
            if protokoll is not None and notizen is not None:
                # Dieselbe Liste, nicht eine Kopie: Die Montage schreibt gleich
                # hinein, und `_protokolliere` liest sie danach.
                protokoll.notes = notizen
            beginn = time.perf_counter()
            try:
                ergebnis, providerproblem = await self._rufe_provider(anfrage, versuch, budget)
            except asyncio.CancelledError:
                # **A cancelled attempt leaves its row** (order 54b). Until then it
                # left none: a run the shutdown cut off vanished from `runs`, from
                # the cost cap and from the catalog — although `complete()` had
                # been called and the request may have been billed. The row says
                # why it ended (`cancelled_reason()`); it has no answer, no usage
                # and no solution, and it is re-raised unchanged, so the caller
                # ends exactly as before.
                self._protokolliere(protokoll, beginn, laufkennungen, fehler=cancelled_reason())
                raise
            except HostError as fehler:
                # Der Lauf ist hinausgegangen und bezahlt, auch wenn er in einem
                # Hostfehler endet. Eine Zeile dazu ist genau die, nach der man
                # spaeter sucht.
                #
                # Order 45 §6: with three exceptions, and they are named — the two
                # rejections of the cost cap and the refusal of an unavailable
                # provider never called `complete()`. Their rows are written like
                # every other; that they are unpaid is said by their reason
                # (`app/oracle/unpaid.UNPAID_REASONS`), not by their absence.
                self._protokolliere(protokoll, beginn, laufkennungen, fehler=_hostgrund(fehler))
                raise
            if ergebnis is None:
                letzter_grund = providerproblem
                self._protokolliere(protokoll, beginn, laufkennungen, fehler=providerproblem)
                continue
            try:
                montiert = montiere(ergebnis)
            except ValidationError:
                letzter_grund = "schema_invalid"
                self._protokolliere(
                    protokoll,
                    beginn,
                    laufkennungen,
                    ergebnis=ergebnis,
                    parsed_ok=False,
                    fehler=letzter_grund,
                )
            except OracleOutputError as fehler:
                letzter_grund = fehler.reason
                self._protokolliere(
                    protokoll,
                    beginn,
                    laufkennungen,
                    ergebnis=ergebnis,
                    parsed_ok=False,
                    fehler=letzter_grund,
                )
            except HostError as fehler:
                # Ein Aufruferfehler beendet die Schleife sofort — auch er
                # gehoert protokolliert, sonst fehlte ausgerechnet die Zeile zu
                # dem Lauf, der etwas anderes tat als erwartet.
                self._protokolliere(
                    protokoll,
                    beginn,
                    laufkennungen,
                    ergebnis=ergebnis,
                    parsed_ok=False,
                    fehler=_hostgrund(fehler),
                )
                raise
            else:
                self._protokolliere(
                    protokoll, beginn, laufkennungen, ergebnis=ergebnis, parsed_ok=True
                )
                return montiert

        raise HostError(
            ErrorCode.PROVIDER_UNAVAILABLE,
            {"module": "oracle", "reason": letzter_grund},
        )

    # --- Transkript (Auftrag 27 §3.5) ------------------------------------------

    def vermerke(self, lauf_id: str, notiz: str) -> None:
        """Traegt an der Zeile eines gelaufenen Versuchs nach, was danach geschah.

        Der Zugang und nicht das Fachmodul, weil er der Einzige ist, der weiss,
        **welcher** Schreiber gerade fuehrt — der ausdruecklich uebergebene oder
        der des Prozesses. Ein Fachmodul, das sich den Schreiber selbst aus dem
        Register holte, schriebe in einem Test ins Leere, sobald dort ein eigener
        Schreiber injiziert ist.

        Der Nachtrag haengt an **keinem** Zustand dieses Objekts: Die Kennung
        kommt vom Aufrufer (`run(..., laufkennungen=...)`). Eine frisch gebundene
        Kopie taugt dafuer genauso wie die, die den Lauf gefahren hat.
        """
        schreiber = self._schreiber()
        if schreiber is not None:
            schreiber.ergaenze_notiz(lauf_id, notiz)

    def link_solution(self, run_id: str, solution_id: str) -> None:
        """Attaches the row of the successful attempt to the version it produced —
        modules B and C (order 46 §7.2) until their cut. The gateway for the
        reason `vermerke()` gives: it is the one that knows which writer is in
        charge.
        """
        schreiber = self._schreiber()
        if schreiber is not None:
            schreiber.link_solution(run_id, solution_id)

    def link_exercise(self, run_ids: Sequence[str], exercise_id: str) -> None:
        """Attaches the rows of a finished run to the sheet it created — module A.

        The gateway and not the module, for the same reason as `vermerke()`: it
        is the one that knows which writer is in charge. Like `vermerke()`, it
        depends on no state of this object — the ids come from the caller
        (`run(..., laufkennungen=...)`).
        """
        schreiber = self._schreiber()
        if schreiber is not None:
            schreiber.link_exercise(run_ids, exercise_id)

    def _schreiber(self) -> Transkriptschreiber | None:
        """Der ausdrueckliche Schreiber, sonst der des Prozesses, sonst keiner."""
        return self._transkript if self._transkript is not None else REGISTER.aktiv()

    def _beginne_protokoll(
        self, anfrage: OracleProviderRequest, schema_name: str
    ) -> Laufprotokoll | None:
        """Legt das Protokoll eines Versuchs an — oder `None`, wenn keiner schreibt.

        Die Bloecke werden **hier** gerendert und nicht erst beim Schreiben: Sie
        sind das, was tatsaechlich hinausgegangen ist, und ein spaeterer
        Aufrufer koennte die Anfrage nicht mehr in der Hand haben.
        """
        if self._schreiber() is None:
            return None
        return Laufprotokoll(
            modul=MODUL_JE_SCHEMA.get(schema_name, schema_name),
            model_id=self._provider.model,
            prompt_hash=inhalts_hash(anfrage.system_prompt),
            request_blocks=[block_referenz(block) for block in anfrage.user_blocks],
            user_id=self._user_id,
            subexercise_id=self._subexercise_id,
            # Read here, in the task that runs this attempt — for module B that
            # is the background solve, whose context is a copy of the request
            # that started it (migration step 5). Nothing is passed through:
            # the context is the channel, and outside a request it is empty.
            request_id=current_request_id(),
        )

    def _protokolliere(
        self,
        protokoll: Laufprotokoll | None,
        beginn: float,
        laufkennungen: list[str] | None = None,
        *,
        ergebnis: OracleProviderResult | None = None,
        parsed_ok: bool | None = None,
        fehler: str | None = None,
    ) -> None:
        """Schliesst einen Versuch ab und schreibt seine Zeile.

        `time.perf_counter` und nicht die injizierte Uhr: Die Dauer ist eine
        **Messung** und kein Budget. Eine Testuhr, die stillsteht, soll ein
        Zeitbudget exakt steuern koennen, aber nicht behaupten, ein Lauf habe
        null Millisekunden gebraucht.
        """
        schreiber = self._schreiber()
        if protokoll is None or schreiber is None:
            return
        protokoll.duration_ms = (time.perf_counter() - beginn) * 1000
        protokoll.parsed_ok = parsed_ok
        protokoll.error = fehler
        if ergebnis is not None:
            protokoll.raw_response = ergebnis.payload
            protokoll.model_id = ergebnis.model
            protokoll.usage = {
                "input_tokens": ergebnis.usage.input_tokens,
                "output_tokens": ergebnis.usage.output_tokens,
            }
        lauf_id = schreiber.schreibe(protokoll)
        if lauf_id is not None and laufkennungen is not None:
            laufkennungen.append(lauf_id)

    def _neues_zeitbudget(self) -> Zeitbudget:
        """Öffnet das Zeitbudget eines einzelnen Anwendungsfalls.

        Ohne bekannte äußere Grenze rechnet der Zugang mit dem, was er selbst
        verantwortet: alle zulässigen Versuche zu ihrer vollen
        Providerzeitgrenze. Das ist die konservative Annahme — sie erlaubt nie
        mehr Wartezeit, als die Komposition ohnehin einplanen musste.
        """
        budget = self._request_budget_seconds
        if budget is None:
            budget = MAX_PROVIDER_ATTEMPTS * self._timeout_seconds
        return Zeitbudget(
            beginn=self._monotonic(),
            budget=budget,
            reserve=self._timeout_seconds,
            jetzt=self._monotonic,
        )

    async def _rufe_provider(
        self, anfrage: OracleProviderRequest, versuch: int, budget: Zeitbudget
    ) -> tuple[OracleProviderResult | None, str]:
        """Ein Providerlauf.

        Rückgabe ist bewusst ein Paar statt einer Ausnahme: Ein *wiederholbarer*
        Fehler beim nicht letzten Versuch ist kein Abbruch, sondern ein Grund,
        die Schleife weiterlaufen zu lassen. Alles andere endet sofort in einem
        Hostfehler — dort gibt es nichts mehr zu versuchen.
        """
        # **A provider that cannot make a real call is turned away here** — before
        # the cost callback and before `complete()` (order 45 §6). Two things
        # follow, and both are the point:
        #
        # * The `runs` row of this attempt carries a reason that is produced at
        #   exactly one place, and at that place nothing has left the process.
        #   That is what makes it *provably* unpaid (`app/oracle/unpaid.py`).
        # * It books nothing against the cost cap. Until order 45 the process
        #   counter counted these attempts as begun runs: a walk through the
        #   manual in the branch `replay` used up budget for runs nobody made.
        #
        # Same host error code and same reason as before — `als_hostfehler()`
        # gave `NotConfiguredOracleProvider` exactly this pair —, so no answer of
        # the host changes and rows written before order 45 read the same.
        if not self._provider.available:
            raise HostError(
                ErrorCode.PROVIDER_NOT_CONFIGURED,
                {"module": "oracle", "reason": NEVER_SENT_REASON},
            )

        # Vor dem Lauf, nicht danach: Ein Providerlauf kostet Geld, sobald er
        # hinausgeht. Ein Zaehler, der erst den Erfolg buchte, liesse beliebig
        # viele bezahlte Fehlversuche durch, ohne sich zu bewegen. Ein `HostError`
        # von hier wandert unveraendert nach oben und beendet die Schleife —
        # ein erschoepftes Budget ist kein Wiederholgrund.
        if self._zaehle_lauf is not None:
            self._zaehle_lauf()

        try:
            # Befund B-4 (`HOST-REVIEW-21-22.md` §5.4): Bis Auftrag 25a stand hier
            # ein nacktes `await self._provider.complete(anfrage)`. Die Zeitgrenze
            # reiste als Feld in der Anfrage mit und wurde an den Transport
            # delegiert — und der Transport war nicht gebaut.
            #
            # Für Modul A und C fing die Middleware ein Hängen ab. **Für Modul B
            # nicht:** Der Hintergrundlauf hat keine Middleware über sich. Hielt
            # der Provider die Verbindung, blieb `result_status = pending` bis zum
            # Shutdown, und der Agent bekam bei jedem Abruf dieselbe Auskunft.
            #
            # Die Grenze liegt jetzt zweimal: hier prozessintern und hart in der
            # `httpx`-Hülle. Doppelt mit Absicht — diese hier gilt für **jeden**
            # Provider, auch einen, der seine eigene Grenze verschluckt.
            #
            # `TimeoutError` und nicht `asyncio.CancelledError`: `asyncio.timeout`
            # wandelt den Abbruch nur dann um, wenn die **eigene** Frist gerissen
            # ist. Ein Shutdown-Cancel wandert unverändert nach oben und wird von
            # `_fuehre_solve_aus` als solcher behandelt.
            async with asyncio.timeout(anfrage.timeout_seconds):
                return await self._provider.complete(anfrage), ""
        except TimeoutError:
            # Derselbe Weg wie eine Zeitüberschreitung des Transports: Ein
            # hängender Provider ist ein Providertimeout, kein Sonderfall. Damit
            # gilt auch dieselbe Wiederholregel — und nach dem letzten Versuch
            # endet der Lauf in einem `HostError` und der Solve in `failed`.
            return await self._behandle(
                OracleProviderError(ProviderErrorCode.TIMEOUT), versuch, budget
            )
        except OracleProviderError as fehler:
            return await self._behandle(fehler, versuch, budget)

    async def _behandle(
        self, fehler: OracleProviderError, versuch: int, budget: Zeitbudget
    ) -> tuple[OracleProviderResult | None, str]:
        """Entscheidet über Wiederholung, Wartezeit oder Abbruch.

        Als eigene Methode, seit der prozessinterne Timeout (B-4) denselben Weg
        nimmt wie ein Providerfehler. Zwei Kopien dieser Entscheidung wären genau
        die Art Drift, gegen die dieser Zugang überhaupt gebaut wurde: Sie
        entscheidet über Kosten.
        """
        ist_letzter = versuch >= MAX_PROVIDER_ATTEMPTS - 1
        if not fehler.retryable or ist_letzter:
            raise als_hostfehler(fehler) from None

        wartehinweis = fehler.retry_after_seconds
        if wartehinweis is not None:
            if not budget.erlaubt_wartezeit(wartehinweis):
                raise als_hostfehler(fehler) from None
            await self._sleep(wartehinweis)

        return None, fehler.code.value


def cancelled_reason() -> str:
    """Why an attempt was cancelled — asked of the process, not guessed (order 54b).

    Two things cancel a provider run in this host: the shutdown, and the
    host-wide request limit around a request in which module A or C runs
    (`app/core/shutdown.py` explains both). The time layers make the second rare;
    a row that called it a shutdown would still be a false statement.
    """
    return (
        CANCELLED_AT_SHUTDOWN_REASON if shutdown.has_begun() else CANCELLED_REQUEST_ABORTED_REASON
    )


def _hostgrund(fehler: HostError) -> str:
    """Ein Hostfehler als Protokollgrund — Code und Grund, nie ein fremder Text.

    `HostError` traegt ausschliesslich selbst erzeugte Angaben; ein Anbietertext
    kann hier nicht stehen, weil der Adapter ihn gar nicht herauslaesst. Trotzdem
    wird ausdruecklich nur aus zwei bekannten Feldern gelesen und nicht
    `str(fehler)` genommen: Was in einer Ausnahme steht, entscheidet spaeter
    jemand anders.
    """
    grund = fehler.details.get("reason") if isinstance(fehler.details, dict) else None
    return f"{fehler.code.value}:{grund}" if grund else fehler.code.value


def als_hostfehler(fehler: OracleProviderError) -> HostError:
    """Bildet einen Providerfehler auf den geschlossenen Hostfehlercode ab.

    **One reason is not the provider's own code** (order 45 §6). A
    `NOT_CONFIGURED` that reaches this function came **out of** `complete()` —
    the gateway refuses an unavailable provider before it calls it
    (`_rufe_provider`). For the Anthropic adapter that is a `401` or `403`: the
    request was at the provider, and the provider turned the key down. Written
    as `not_configured`, its `runs` row would be indistinguishable from a run
    that never went out — and the set of unpaid reasons would hide it from the
    cost cap. The host error code stays `provider_not_configured`; only the
    reason tells the two apart.
    """
    code = _ERROR_MAPPING.get(fehler.code, ErrorCode.PROVIDER_UNAVAILABLE)
    grund = (
        CREDENTIALS_REJECTED_REASON
        if fehler.code is ProviderErrorCode.NOT_CONFIGURED
        else fehler.code.value
    )
    return HostError(code, {"module": "oracle", "reason": grund})
