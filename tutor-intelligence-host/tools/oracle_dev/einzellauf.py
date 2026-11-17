"""Ein Lauf, ein Modul, eine vollständige Ausgabe (Auftrag 25a §3.5, 28 §8.1).

## Wofür das da ist

Lino soll an einem Prompt feilen können, ohne einen Agenten zu beauftragen. Dazu
braucht er genau eines: **einen** Lauf eines **einzelnen** Moduls auf **einer**
Eingabe, und danach alles zu sehen, was dabei passiert ist — welcher Zweig lief,
welches Modell, welche Promptfassung, was gesendet wurde, was roh zurückkam, was
daraus wurde und wie lange es gedauert hat.

## Was Auftrag 28 hier geändert hat

**Modul A nimmt eine Datei.** `--datei blatt.pdf` statt einer JSON-Datei mit
base64-Canvasbild und strukturierter Szene; den Vertrag dahinter gibt es nicht
mehr. Der Lauf schreibt danach in `exercises` und `subexercises` — ein
Einzellauf von A ist damit ein **vollständiger** A-Lauf und nicht mehr eine
Vorschau davon.

**Die Prompts kommen aus der Datenbank.** `PromptResolver.fuer_modul()` statt
Dateilader (Grundsatz K). Ohne Datenbank läuft deshalb kein Einzellauf mehr —
es gibt dann keinen Systemprompt, und einen Ersatztext gibt es nicht.

**Der Kostendeckel gilt auch hier (H-6).** Ein Werkzeug, das die einzige
Kostenbremse des Systems umgeht, ist genau dann gefährlich, wenn es am meisten
benutzt wird — und das ist ab jetzt. Der Lauf zählt unter einer benannten
`user_id` gegen `max_provider_runs_per_user_window`. Übersteuern darf man, aber
**laut**: `--ohne-deckel` erscheint in der Ausgabe **und** im
`runs`-Transkript.

## Was Auftrag 30 hier geändert hat

**Modul C nimmt vier Textfelder.** `subexerciseMd`, `solutionMd`, `query` und
optional `canvasMarkdown` — kein Sitzungsvertrag, keine Zielkennung, **kein
Bild**. Der Lauf schreibt weiterhin nichts, und das ist hier wichtiger als bei
Modul B: Ein C-Lauf, der die Lösung ändert, legte im Betrieb eine neue Fassung
an; zehn Tuning-Läufe ergäben zehn Fassungen, von denen niemand eine wollte.

## Was niemals ausgegeben wird

Der **Systemprompt** (nur Kennung und Hash), der **Providerschlüssel** und das
**base64 der Datei** (nur Medientyp, Größe und Inhalts-Hash).

Die **Lösung** erscheint dagegen vollständig — bei Modul B die erzeugte, bei
Modul C die revidierte samt gerendertem Markdown. Das ist eine bewusste Abkehr
von der Zurückhaltung der Client-Routen: Ein Werkzeug zum Feilen an einem
Solver-Prompt, das die Lösung verschweigt, ist kein Werkzeug. Invariante S
schützt den **Browser** vor Lösungsinhalt, nicht die Konsole des Betreibers.

## Warum `--out` eine Pfadsperre hat (Host-Review 27, H-1)

Wer `--out` benutzt, erzeugt eine Datei mit **Lösungsklartext**. Für dieselbe
Inhaltsklasse hat die Datenbank seit Auftrag 27 eine *erzwungene* Sperre, mit
der Begründung: „im Quellbaum landet sie im nächsten Commit oder Image."
`schreibe_datei()` prüft den Zielpfad deshalb mit derselben Regel wie
`app/storage/datenbank.py`: **nicht im Quellbaum.**
"""

from __future__ import annotations

import json
import pathlib
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.core.errors import HostError
from app.core.ids import IdFactory, RandomIdFactory, SystemClock
from app.core.rate_limit import Gleichzeitigkeit
from app.oracle.aufgabe import AufgabenModul, Dateigrenzen, Quelldatei
from app.oracle.composition import KLASSENBLOCK_SPRACHE, baue_zugang
from app.oracle.prompts import Prompttext
from app.oracle.provider import (
    OracleProvider,
    OracleProviderRequest,
    OracleProviderResult,
)
from app.oracle.provider_runner import ProviderGateway, block_referenz
from app.oracle.rueckfrage import RueckfrageModul
from app.oracle.solver import LoesungsModul
from app.oracle.zeitschichten import Zeitstaffel, zeitstaffel_aus_konfiguration
from app.storage.datenbank import Datenbank
from app.storage.inhalte import Inhalte
from app.storage.konfiguration import Konfiguration
from app.storage.promptspeicher import PromptResolver
from app.storage.symbolstammdaten import Symbolstammdaten

#: Die drei Module, in der Reihenfolge, in der sie im Betrieb laufen.
MODULE = ("a", "b", "c")

#: Klarnamen für die Ausgabe.
MODULNAMEN = {"a": "A — Aufgabe (Vision)", "b": "B — Solver", "c": "C — Reconsult"}

#: Module, deren Eingabe eine JSON-Datei ist. Modul A nimmt eine echte Datei.
JSON_MODULE = ("b", "c")

#: Wurzel des Hostbaums, aus `__file__` und nicht aus dem Arbeitsverzeichnis.
#:
#: Dieselbe Zahl wie `app.storage.datenbank.QUELLBAUM` und
#: `tools.datenbank.__main__.HOSTWURZEL`, hier aber **ohne Import** neu
#: abgeleitet. Damit aus der Wiederholung keine zweite Wahrheit wird, hält
#: `tests/oracle/test_einzellauf.py` die Gleichheit der Wurzeln ausdrücklich
#: fest — derselbe Brückentest wie bei den doppelt geführten Zahlen aus H-2.
QUELLBAUM = pathlib.Path(__file__).resolve().parent.parent.parent

#: Ordner der mitgelieferten Beispieleingaben.
BEISPIELE = pathlib.Path(__file__).resolve().parent / "fixtures" / "einzellauf"

#: Beispieleingabe je Modul. Kein Vorgabewert der CLI — die Eingabe ist Pflicht,
#: damit niemand versehentlich ein Fixture für sein eigenes Blatt hält.
BEISPIELEINGABE = {modul: BEISPIELE / f"modul-{modul}.json" for modul in JSON_MODULE}

#: Vorbereitete Modellausgabe je Modul für den Replay-Zweig.
STANDARDANTWORT = {
    "a": pathlib.Path(__file__).resolve().parent / "fixtures/antworten-01/01-aufgabe.json",
    "b": pathlib.Path(__file__).resolve().parent / "fixtures/antworten-01/02-solution.json",
    "c": pathlib.Path(__file__).resolve().parent
    / "fixtures/antworten-01/03-reconsult-ohne-aenderung.json",
}

#: Medientyp je Dateiendung. Eine kleine, geschlossene Tabelle und kein
#: `mimetypes.guess_type`: Die Zuordnung soll dieselbe sein wie die Allowlist in
#: `app/oracle/aufgabe/datei.py` und nicht die des jeweiligen Betriebssystems.
MEDIENTYP_JE_ENDUNG = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

#: Was im Transkript und in der Ausgabe steht, wenn der Deckel übersteuert wurde.
UEBERSTEUERT_HINWEIS = "kostendeckel uebersteuert: --ohne-deckel"


class EinzellaufError(Exception):
    """Die Eingabe passt nicht zum Modul — ein Bedienfehler."""


@dataclass
class Lauf:
    """Alles, was ein Einzellauf hinterlässt.

    Ein `dataclass` und ausdrücklich **kein** Pydantic-Modell: Diese Datei darf
    keine Eingabeklasse definieren (`tests/oracle/test_einzellauf.py`), und ein
    Protokoll ist ohnehin keine Eingabe. Es wird gerendert und weggeworfen.
    """

    modul: str
    zweig: str
    provider: str = "-"
    modell: str = "-"
    prompt_id: str = "-"
    prompt_hash: str = "-"
    bloecke: list[str] = field(default_factory=list)
    rohantwort: dict[str, Any] | None = None
    geparst: dict[str, Any] | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    dauer_ms: float = 0.0
    fehler: str | None = None
    #: Nutzerkennung, gegen deren Kontingent dieser Lauf gezählt hat.
    nutzer: str = "-"
    #: Ob der Kostendeckel ausdrücklich übersteuert wurde.
    ohne_deckel: bool = False
    #: Beobachtungen des Laufs — dieselben Zeilen wie in `runs.notes`.
    notizen: list[str] = field(default_factory=list)

    @property
    def gelungen(self) -> bool:
        return self.fehler is None and self.geparst is not None


class Mitschnitt:
    """Eine Providerhülle, die einen Lauf mitschreibt.

    Sie liegt **zwischen** Zugang und Provider, damit sie genau das sieht, was
    wirklich gesendet und empfangen wurde — nicht das, was der Aufrufer zu senden
    glaubte. Ein Protokoll aus den Absichten des Aufrufers wäre beim Feilen an
    einem Prompt wertlos: Die interessante Frage ist gerade, was `user_content.py`
    daraus gemacht hat.

    Sie speichert den Systemprompt **nicht**. Er steht in der Tabelle, er ist
    lang, und ein Protokoll, das ihn mitführt, hat ihn irgendwann in einer Datei.
    """

    def __init__(self, inner: OracleProvider, lauf: Lauf) -> None:
        self._inner = inner
        self._lauf = lauf

    @property
    def provider(self) -> str:
        return self._inner.provider

    @property
    def model(self) -> str:
        return self._inner.model

    @property
    def available(self) -> bool:
        return self._inner.available

    async def complete(self, request: OracleProviderRequest) -> OracleProviderResult:
        self._lauf.bloecke = [block_referenz(block) for block in request.user_blocks]
        beginn = time.perf_counter()
        ergebnis = await self._inner.complete(request)
        self._lauf.dauer_ms = (time.perf_counter() - beginn) * 1000
        self._lauf.rohantwort = ergebnis.payload
        self._lauf.provider = ergebnis.provider
        self._lauf.modell = ergebnis.model
        self._lauf.input_tokens = ergebnis.usage.input_tokens
        self._lauf.output_tokens = ergebnis.usage.output_tokens
        return ergebnis


# --- Eingabe lesen --------------------------------------------------------------


def lies_eingabedatei(pfad: pathlib.Path) -> dict[str, Any]:
    """Liest die JSON-Eingabe von Modul B oder C.

    Der Inhalt wird bei einem Fehler **nicht** zitiert: Für Modul C trägt die
    Datei die Referenzlösung im Klartext.
    """
    try:
        roh = json.loads(pfad.read_text(encoding="utf-8"))
    except OSError as fehler:
        raise EinzellaufError(f"Datei nicht lesbar: {pfad}") from fehler
    except ValueError as fehler:
        raise EinzellaufError(f"Datei ist kein gueltiges JSON: {pfad}") from fehler
    if not isinstance(roh, dict):
        raise EinzellaufError(f"Eingabedatei enthaelt kein JSON-Objekt: {pfad}")
    return roh


def lies_quelldatei(pfad: pathlib.Path) -> Quelldatei:
    """Liest das Aufgabenblatt für Modul A und leitet seinen Medientyp ab.

    Aus der **Endung** und nicht aus dem Inhalt: Der Inhalt wird gleich darauf
    ohnehin gegen seine Signatur gehalten (`pruefe_datei`), und eine Endung, die
    nicht zum Inhalt passt, soll genau dort auffallen — mit dem Grund
    `inhalt_passt_nicht_zum_medientyp` und nicht mit einem stillen Erraten.
    """
    medientyp = MEDIENTYP_JE_ENDUNG.get(pfad.suffix.lower())
    if medientyp is None:
        bekannt = ", ".join(sorted(MEDIENTYP_JE_ENDUNG))
        raise EinzellaufError(
            f"Unbekannte Dateiendung {pfad.suffix!r}. Bekannt sind: {bekannt}"
        )
    try:
        inhalt = pfad.read_bytes()
    except OSError as fehler:
        raise EinzellaufError(f"Datei nicht lesbar: {pfad}") from fehler
    return Quelldatei(name=pfad.name, media_type=medientyp, inhalt=inhalt)


def _pflichtfeld(eingabe: dict[str, Any], name: str, modul: str) -> Any:
    if name not in eingabe:
        beispiel = BEISPIELEINGABE.get(modul, "—")
        raise EinzellaufError(
            f"Der Eingabedatei fuer Modul {modul.upper()} fehlt das Feld {name!r}. "
            f"Beispiel: {beispiel}"
        )
    return eingabe[name]


# --- Die drei Läufe -------------------------------------------------------------


async def fuehre_einzellauf_aus(
    *,
    modul: str,
    provider: OracleProvider,
    zweig: str,
    datenbank: Datenbank,
    eingabe: dict[str, Any] | None = None,
    datei: Quelldatei | None = None,
    user_id: str | None = None,
    ohne_deckel: bool = False,
    ids: IdFactory | None = None,
    jetzt: datetime | None = None,
) -> Lauf:
    """Genau ein Providerlauf des genannten Moduls.

    Ein Fehler beendet das Programm nicht: Er landet im Protokoll und wird
    ausgegeben. Genau ihn zu sehen ist beim Feilen an einem Prompt der halbe
    Zweck — ein Schemafehler sagt mehr über die Fassung als eine Ausnahme.
    """
    if modul not in MODULE:  # pragma: no cover - argparse schliesst das aus
        raise EinzellaufError(f"Unbekanntes Modul: {modul}")

    konfiguration = Konfiguration(datenbank)
    staffel = zeitstaffel_aus_konfiguration(konfiguration)
    resolver = PromptResolver(datenbank)
    nutzer = user_id or konfiguration.text("cli.default_user_id")

    lauf = Lauf(modul=modul, zweig=zweig, nutzer=nutzer, ohne_deckel=ohne_deckel)
    if ohne_deckel:
        # Laut, an beiden Orten: in der Ausgabe (`protokollzeilen`) und in
        # `runs.notes`. Ein stilles Umgehen der einzigen Kostenbremse gibt es
        # nicht (Auftrag 28 §8.1).
        lauf.notizen.append(UEBERSTEUERT_HINWEIS)

    prompt = resolver.fuer_modul(modul)
    lauf.prompt_id = f"{prompt.prompt_id}@{prompt.version}"
    lauf.prompt_hash = prompt.short_hash

    mitschnitt = Mitschnitt(provider, lauf)
    gateway = _baue_gateway(
        mitschnitt,
        staffel=staffel,
        konfiguration=konfiguration,
        datenbank=datenbank,
        nutzer=nutzer,
        ohne_deckel=ohne_deckel,
    )

    try:
        if modul == "a":
            if datei is None:
                raise EinzellaufError("Modul A braucht eine Datei (--datei).")
            lauf.geparst = await _lauf_a(
                gateway,
                datei=datei,
                datenbank=datenbank,
                konfiguration=konfiguration,
                resolver=resolver,
                nutzer=nutzer,
                notizen=lauf.notizen,
                ids=ids or RandomIdFactory(),
                jetzt=jetzt or datetime.now(UTC),
            )
        else:
            if eingabe is None:
                raise EinzellaufError(
                    f"Modul {modul.upper()} braucht eine JSON-Eingabe (--eingabe)."
                )
            if modul == "b":
                lauf.geparst = await _lauf_b(
                    gateway,
                    prompt,
                    eingabe,
                    datenbank=datenbank,
                    konfiguration=konfiguration,
                    resolver=resolver,
                    staffel=staffel,
                )
            else:
                lauf.geparst = await _lauf_c(
                    gateway,
                    prompt,
                    eingabe,
                    datenbank=datenbank,
                    konfiguration=konfiguration,
                    resolver=resolver,
                )
    except EinzellaufError:
        raise
    except Exception as fehler:  # noqa: BLE001 - jeder Fehlgriff gehoert ins Protokoll
        # Nur Typ, Meldung und **Grund** des Hostfehlers. Ein Anbietertext kann
        # hier nicht stehen: `app/oracle/anthropic_provider.py` laesst ihn nicht
        # heraus, und `HostError` traegt ausschliesslich selbst erzeugte Angaben.
        #
        # **Der Grund kam mit Auftrag 28a dazu (Host-Review 28, H-4).** Ueber
        # HTTP steht `reason=datei_zu_gross` in der Antwort; die CLI meldete nur
        # `HostError: validation_failed`. Beim Feilen an einem Blatt ist der
        # Unterschied zwischen „zu gross" und „falscher Typ" die ganze Auskunft —
        # und seit A-2 endet auch der erreichte Kostendeckel hier, dessen Grund
        # sonst als blankes `validation_failed` erschiene.
        lauf.fehler = f"{type(fehler).__name__}: {fehler}{_grund_von(fehler)}"
    return lauf


def _grund_von(fehler: BaseException) -> str:
    """` (reason)` eines `HostError` — sonst nichts.

    Gelesen wird ausschliesslich das selbst erzeugte Feld `details['reason']`.
    Es enthaelt eine dienstseitige Kennung aus einer festen Menge und nie einen
    fremden Text; `str(fehler)` waere die Stelle, an der irgendwann etwas
    anderes stuende.
    """
    if not isinstance(fehler, HostError) or not isinstance(fehler.details, dict):
        return ""
    grund = fehler.details.get("reason")
    return f" ({grund})" if isinstance(grund, str) and grund else ""


def _baue_gateway(
    provider: OracleProvider,
    *,
    staffel: Zeitstaffel,
    konfiguration: Konfiguration,
    datenbank: Datenbank,
    nutzer: str,
    ohne_deckel: bool,
) -> ProviderGateway:
    """Derselbe Zugang wie im Betrieb — mit denselben Zeitzahlen und **mit Deckel**.

    Bis Auftrag 28 stand hier „ohne Kostenrückruf: Die Grenze ist hier der
    Mensch, der den Befehl tippt." Der Host-Review 27 hat das als H-6 gemeldet,
    und Auftrag 28 §8.1 hat entschieden: Die CLI bekommt denselben Deckel. Ein
    Werkzeug, das die einzige Kostenbremse umgeht, ist genau dann gefährlich,
    wenn es am meisten benutzt wird.

    `--ohne-deckel` baut den Zugang **ohne** Rückruf. Das ist derselbe Zustand
    wie vorher — aber er entsteht jetzt nur auf ausdrückliche Anweisung und
    steht in der Ausgabe und im Transkript.

    **Die Datenbank wird durchgereicht (Auftrag 28a §3).** Erst damit greift der
    Deckel über Aufrufgrenzen hinweg: Er zählt dann nicht die Läufe *dieses*
    Prozesses, sondern die `runs`-Zeilen im Zeitfenster — dieselbe Tabelle, in
    die der Endpunkt schreibt. Vorher begann jeder `run-modul`-Aufruf bei null,
    und fünf Aufrufe bei einem Deckel von eins ergaben fünf bezahlte Läufe
    (Host-Review 28, W-2).

    Auch der übersteuerte Zugang trägt die Nutzerkennung: Sein Lauf ist bezahlt
    und steht in `runs`, also zählt er gegen **spätere** Läufe. Übersteuern heißt
    „diesmal nicht abweisen", nicht „nicht mitschreiben".
    """
    if ohne_deckel:
        return ProviderGateway(
            provider=provider,
            timeout_seconds=staffel.provider_lauf_sekunden,
            request_budget_seconds=staffel.routengrenze_sekunden,
            user_id=nutzer,
        )
    return baue_zugang(
        provider=provider,
        staffel=staffel,
        konfiguration=konfiguration,
        datenbank=datenbank,
        user_id=nutzer,
    )


async def _lauf_a(
    gateway: ProviderGateway,
    *,
    datei: Quelldatei,
    datenbank: Datenbank,
    konfiguration: Konfiguration,
    resolver: PromptResolver,
    nutzer: str,
    notizen: list[str],
    ids: IdFactory,
    jetzt: datetime,
) -> dict[str, Any]:
    """Modul A: Datei → `exercises` + `subexercises`.

    **Derselbe Dienst wie im Betrieb**, nicht eine zweite Fassung davon: Wer an
    diesem Prompt feilt, soll sehen, was der Endpunkt sähe — samt Dateiprüfung,
    Ausgabeprüfung und Schreibvorgang.
    """
    modul = AufgabenModul(
        gateway=gateway,
        prompts=resolver,
        stammdaten=Symbolstammdaten(datenbank, konfiguration=konfiguration),
        inhalte=Inhalte(datenbank),
        grenzen=Dateigrenzen.aus_konfiguration(konfiguration),
        ids=ids,
        sprache=KLASSENBLOCK_SPRACHE,
    )
    ergebnis = await modul.erfasse(datei, jetzt=jetzt, user_id=None, notizen=notizen)
    # Der Nutzer zählt gegen den Deckel; in `exercises.user_id` steht er noch
    # nicht, solange `users` leer ist und niemand angemeldet war.
    del nutzer
    return {
        "exercise": ergebnis.ansicht.model_dump(mode="json", by_alias=True),
        "klassenSprache": ergebnis.klassensprache,
    }


async def _lauf_b(
    gateway: ProviderGateway,
    prompt: Prompttext,
    eingabe: dict[str, Any],
    *,
    datenbank: Datenbank,
    konfiguration: Konfiguration,
    resolver: PromptResolver,
    staffel: Zeitstaffel,
) -> dict[str, Any]:
    """Modul B: **eine** Teilaufgabenstellung → Loesung. Kein Bild, nie.

    **Derselbe Lauf wie im Betrieb, ohne den Schreibvorgang** — genau der
    Schnitt, den `LoesungsModul.loese_text()` benennt. Aus der Datei kommt der
    Aufgabentext, damit Lino ihn zwischen zwei Laeufen aendern kann; die Route
    naehme ihn aus `subexercises` und gaebe beim zweiten Aufruf die gespeicherte
    Loesung zurueck, ohne noch einmal zu laufen (das ist ihr Sinn und hier ihr
    Hindernis).

    `prompt` wird nicht benutzt und trotzdem entgegengenommen: Das Modul liest
    seine Fassung selbst aus der Tabelle, und die Signatur ist die gemeinsame
    aller JSON-Module. Die Protokollzeile nennt dieselbe Fassung.
    """
    del prompt
    modul = LoesungsModul(
        zugang=lambda _nutzer, _teilaufgabe: gateway,
        prompts=resolver,
        inhalte=Inhalte(datenbank),
        stammdaten=Symbolstammdaten(datenbank, konfiguration=konfiguration),
        ids=RandomIdFactory(),
        clock=SystemClock(),
        sprache=KLASSENBLOCK_SPRACHE,
        warte_sekunden=staffel.long_poll_warten_sekunden,
        retry_after_seconds=konfiguration.zahl("solution_retry_after_seconds"),
        long_polls=Gleichzeitigkeit(global_grenze=1, je_schluessel=1),
    )
    lauf = await modul.loese_text(str(_pflichtfeld(eingabe, "subexerciseMd", "b")))
    return {
        "solution": lauf.loesung.model_dump(mode="json", by_alias=True),
        "solutionMd": lauf.markdown,
        "klassenSprache": lauf.klassensprache,
    }


async def _lauf_c(
    gateway: ProviderGateway,
    prompt: Prompttext,
    eingabe: dict[str, Any],
    *,
    datenbank: Datenbank,
    konfiguration: Konfiguration,
    resolver: PromptResolver,
) -> dict[str, Any]:
    """Modul C: eine Rueckfrage zu einer Loesung. Kein Bild, nie.

    **Derselbe Lauf wie im Betrieb, ohne den Schreibvorgang** — genau der
    Schnitt, den `RueckfrageModul.beurteile_text()` benennt. Aufgabentext,
    Referenzloesung und Frage stehen deshalb in der Eingabedatei und nicht in der
    Datenbank: Lino soll alle drei zwischen zwei Laeufen aendern koennen, und die
    Route naehme sie aus `subexercises` und `solutions`.

    Ohne Schreibvorgang aus demselben Grund wie bei Modul B, hier aber noch
    schaerfer: Jeder Lauf, der die Loesung aendert, legte sonst eine **neue
    Fassung** an — nach zehn Tuning-Laeufen haette die Teilaufgabe zehn
    Fassungen, und keine davon waere gewollt.

    `prompt` wird nicht benutzt und trotzdem entgegengenommen: Das Modul liest
    seine Fassung selbst aus der Tabelle, und die Signatur ist die gemeinsame
    aller JSON-Module.
    """
    del prompt
    modul = RueckfrageModul(
        zugang=lambda _nutzer, _teilaufgabe: gateway,
        prompts=resolver,
        inhalte=Inhalte(datenbank),
        stammdaten=Symbolstammdaten(datenbank, konfiguration=konfiguration),
        ids=RandomIdFactory(),
        clock=SystemClock(),
        sprache=KLASSENBLOCK_SPRACHE,
    )
    lauf = await modul.beurteile_text(
        subexercise_md=str(_pflichtfeld(eingabe, "subexerciseMd", "c")),
        solution_md=str(_pflichtfeld(eingabe, "solutionMd", "c")),
        query=str(_pflichtfeld(eingabe, "query", "c")),
        current_canvas_markdown=_optional(eingabe, "currentCanvasMarkdown"),
    )
    revidiert = lauf.revidierte_loesung
    return {
        "response": lauf.antwort_markdown,
        # **Die Aussage des Laufs, nicht ein Merker daneben.** Im Betrieb ist
        # das Fehlen von `solutionUpdate` die Antwort „nichts geaendert"; im
        # Protokoll steht die Frage ausdruecklich da, weil man beim Feilen an
        # diesem Prompt genau sie stellt.
        "solutionChanged": revidiert is not None,
        "revisedSolution": (
            None if revidiert is None else revidiert.model_dump(mode="json", by_alias=True)
        ),
        "revisedSolutionMd": lauf.markdown,
        "klassenSprache": lauf.klassensprache,
    }


def _optional(eingabe: dict[str, Any], name: str) -> str | None:
    """Ein Feld, das fehlen darf — und dann wirklich fehlt statt leer zu sein."""
    wert = eingabe.get(name)
    return None if wert is None else str(wert)


# --- Ausgabe --------------------------------------------------------------------


def protokollzeilen(lauf: Lauf) -> list[str]:
    """Das Protokoll eines Laufs, in der Reihenfolge, in der man es liest.

    Erst **womit** gelaufen wurde (Zweig, Modell, Promptfassung, Deckel), dann
    **was** gesendet wurde, dann **was** zurückkam — roh und montiert. Diese
    Reihenfolge ist die Reihenfolge der Fragen beim Feilen an einem Prompt.
    """
    deckel = (
        f"UEBERSTEUERT (--ohne-deckel), Nutzer {lauf.nutzer}"
        if lauf.ohne_deckel
        else f"aktiv, Nutzer {lauf.nutzer}"
    )
    zeilen = [
        "== Oracle Einzellauf ==",
        f"Modul                : {MODULNAMEN[lauf.modul]}",
        f"Zweig                : {lauf.zweig}",
        f"Provider / Modell    : {lauf.provider} / {lauf.modell}",
        f"Prompt               : {lauf.prompt_id} ({lauf.prompt_hash})",
        f"Kostendeckel         : {deckel}",
        f"Dauer Providerlauf   : {lauf.dauer_ms:.1f} ms",
        f"Tokens               : ein={_zahl(lauf.input_tokens)} "
        f"aus={_zahl(lauf.output_tokens)}",
    ]
    if lauf.notizen:
        zeilen.append("")
        zeilen.append(f"-- Notizen ({len(lauf.notizen)}) " + "-" * 47)
        zeilen.extend(f"  {zeile}" for zeile in lauf.notizen)

    zeilen.append("")
    zeilen.append(f"-- Gesendete Bloecke ({len(lauf.bloecke)}) " + "-" * 40)
    for nummer, block in enumerate(lauf.bloecke, start=1):
        zeilen.append(f"[{nummer}]")
        zeilen.extend(f"  {zeile}" for zeile in block.splitlines() or [""])

    zeilen.append("")
    zeilen.append("-- Rohantwort (Modellausgabe vor der Montage) " + "-" * 20)
    zeilen.extend(_json_zeilen(lauf.rohantwort))

    zeilen.append("")
    if lauf.fehler is not None:
        zeilen.append("-- ABBRUCH " + "-" * 55)
        zeilen.append(f"  {lauf.fehler}")
        zeilen.append("  Es wird ausdruecklich kein Ersatzergebnis erzeugt.")
        return zeilen

    zeilen.append("-- Geparstes Ergebnis " + "-" * 44)
    zeilen.extend(_json_zeilen(lauf.geparst))
    return zeilen


def _json_zeilen(wert: dict[str, Any] | None) -> list[str]:
    if wert is None:
        return ["  (keine)"]
    text = json.dumps(wert, indent=2, ensure_ascii=False, sort_keys=True)
    return [f"  {zeile}" for zeile in text.splitlines()]


def _zahl(wert: int | None) -> str:
    """Ein fehlender Tokenzähler ist ein Strich, keine Null.

    Der Replay-Zweig meldet keinen Verbrauch. Eine Null stünde dort wie eine
    Messung und wäre in einem Vergleich zweier Läufe irreführend.
    """
    return "-" if wert is None else str(wert)


def pruefe_ausgabepfad(pfad: pathlib.Path) -> pathlib.Path:
    """Macht aus `--out` einen geprüften absoluten Pfad: **nicht im Quellbaum.**

    Eine Prüfung und keine Bitte — dieselbe Bauform wie `aufloesen()` in
    `app/storage/datenbank.py`, und aus demselben Grund: Der Inhalt ist derselbe.
    Ein Protokoll eines B-Laufs trägt die Lösung im Klartext, und im Quellbaum
    landet es im nächsten Commit oder Image.
    """
    ziel = pathlib.Path(str(pfad)).expanduser()
    if not str(ziel).strip():
        raise EinzellaufError("Der Ausgabepfad ist leer.")
    # `resolve()` ohne `strict`: Die Datei entsteht erst gleich, der Elternordner
    # darf noch fehlen. Geprüft wird die Lage, nicht die Existenz.
    ziel = ziel.resolve()

    if ziel == QUELLBAUM or QUELLBAUM in ziel.parents:
        raise EinzellaufError(
            f"Die Protokolldatei darf nicht im Quellbaum liegen ({QUELLBAUM}). "
            f"Ein Protokoll eines B-Laufs enthaelt die Loesung im Klartext; im "
            f"Quellbaum landet sie im naechsten Commit oder Image. "
            f"Gewaehlt war: {ziel}"
        )
    return ziel


def schreibe_datei(pfad: pathlib.Path, zeilen: Sequence[str]) -> pathlib.Path:
    """Schreibt das Protokoll, damit zwei Läufe vergleichbar werden.

    Der eigentliche Zweck ist `diff`: zwei Läufe derselben Eingabe mit zwei
    Promptfassungen, und der Unterschied steht Zeile für Zeile da.

    **Diese Datei kann Lösungsklartext enthalten.** Deshalb steht die Pfadsperre
    hier und nicht beim Aufrufer: Sie gilt dann für jeden Weg in diese Funktion
    und nicht nur für den einen, den heute jemand kennt.
    """
    ziel = pruefe_ausgabepfad(pfad)
    try:
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    except OSError as fehler:
        raise EinzellaufError(f"Ausgabedatei nicht schreibbar: {ziel}") from fehler
    return ziel
