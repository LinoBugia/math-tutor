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

## What the cut of modules B and C changed here

**Module A is the one module left.** Until the cut the tool also ran module B
(the solver) and module C (the follow-up question) on a JSON input of their
own; both modules are archived at the git tag `archive/oracle-modules-b-c`, and
with them their inputs, their prepared answers and the option `--eingabe`.
`MODULE` holds the one module, and `tests/oracle/test_einzellauf.py` holds that
as an equality.

## Was niemals ausgegeben wird

Der **Systemprompt** (nur Kennung und Hash), der **Providerschlüssel** und das
**base64 der Datei** (nur Medientyp, Größe und Inhalts-Hash).

Was das Modell vom Blatt abgeschrieben hat, erscheint dagegen vollständig: Ein
Werkzeug zum Feilen an einem Prompt, das die Ausgabe verschweigt, ist kein
Werkzeug.

## Warum `--out` eine Pfadsperre hat (Host-Review 27, H-1)

Wer `--out` benutzt, erzeugt eine Datei mit dem **Text eines Blatts** — bis zum
Schnitt der Module B und C auch mit Lösungsklartext. Für dieselbe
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
from app.core.ids import IdFactory, RandomIdFactory
from app.oracle.aufgabe import AufgabenModul, Dateigrenzen, Quelldatei
from app.oracle.composition import KLASSENBLOCK_SPRACHE, baue_zugang
from app.oracle.provider import (
    OracleProvider,
    OracleProviderRequest,
    OracleProviderResult,
)
from app.oracle.provider_runner import ProviderGateway, block_referenz
from app.oracle.zeitschichten import Zeitstaffel, zeitstaffel_aus_konfiguration
from app.storage.datenbank import Datenbank
from app.storage.inhalte import Inhalte
from app.storage.konfiguration import Konfiguration
from app.storage.promptspeicher import PromptResolver
from app.storage.symbolstammdaten import Symbolstammdaten

#: The modules this tool runs. Module A only, since the cut of modules B and C.
MODULE = ("a",)

#: Klarnamen für die Ausgabe.
MODULNAMEN = {"a": "A — Aufgabe (Vision)"}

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

#: The sample sheet for module A: a blank image of 8 x 4 pixels. The console's
#: single run reads it (`app/admin/workshop.single_run`); the command line takes
#: no default — `--datei` is required, so that nobody mistakes a fixture for
#: their own sheet. What module A makes of it in the replay branch is the
#: prepared answer below, not the image.
BEISPIELBLATT = BEISPIELE / "modul-a.png"

#: Vorbereitete Modellausgabe je Modul für den Replay-Zweig.
STANDARDANTWORT = {
    "a": pathlib.Path(__file__).resolve().parent / "fixtures/antworten-01/01-aufgabe.json",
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


# --- Der Lauf von Modul A -------------------------------------------------------------


async def fuehre_einzellauf_aus(
    *,
    modul: str,
    provider: OracleProvider,
    zweig: str,
    datenbank: Datenbank,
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
    Ein Protokoll trägt den Text eines Blatts — bis zum Schnitt der Module B und
    C auch Lösungsklartext —, und im Quellbaum landet es im nächsten Commit oder
    Image.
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
            f"Ein Protokoll enthaelt den Text eines Blatts im Klartext; im "
            f"Quellbaum landet er im naechsten Commit oder Image. "
            f"Gewaehlt war: {ziel}"
        )
    return ziel


def schreibe_datei(pfad: pathlib.Path, zeilen: Sequence[str]) -> pathlib.Path:
    """Schreibt das Protokoll, damit zwei Läufe vergleichbar werden.

    Der eigentliche Zweck ist `diff`: zwei Läufe derselben Eingabe mit zwei
    Promptfassungen, und der Unterschied steht Zeile für Zeile da.

    **Diese Datei enthält den Text eines Blatts.** Deshalb steht die Pfadsperre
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
