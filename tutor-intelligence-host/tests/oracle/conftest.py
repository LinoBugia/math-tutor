"""Gemeinsame Fixtures der Oracle-Tests.

Modul-eigen und ergänzend zu `tests/conftest.py`. Hier steht nur, was
ausschließlich das Oracle braucht: die drei Fachmodule, gebaut mit einem
Provider unter Testkontrolle.

Seit Auftrag 30 steht hier **keine Sitzungsumgebung** mehr. `sessions`,
`tutor_session` und `payloads` sind mit dem Sitzungsmodell entfallen
(Redesign §9.1); die Ausgangslage eines Oracle-Tests ist eine Zeile in
`subexercises` und gegebenenfalls eine in `solutions`
(`tests/oracle/builders.py`).
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable

from app.core.config import Settings
from app.core.ids import Clock, SequenceIdFactory, SystemClock
from app.core.rate_limit import Gleichzeitigkeit
from app.oracle.composition import OracleModule, build_oracle_module
from app.oracle.cost_guard import Nutzerdeckel
from app.oracle.provider_runner import ProviderGateway
from app.oracle.rueckfrage import RueckfrageModul
from app.oracle.solver import LoesungsModul
from app.storage.datenbank import Datenbank
from app.storage.inhalte import Inhalte
from app.storage.promptspeicher import PromptResolver
from app.storage.symbolstammdaten import Symbolstammdaten
from tests.oracle.builders import ScriptedProvider

#: Nutzerkennung, unter der die Testlaeufe zaehlen.
#:
#: Ein fester Wert statt `cli.default_user_id`: Ein Test soll nicht davon
#: abhaengen, was in der `config`-Zeile steht — und wer den Deckel prueft, will
#: den Schluessel kennen, unter dem gezaehlt wurde.
TEST_NUTZER = "test-nutzer"

#: Wartegrenze des Long-Polls im Test.
#:
#: Zwei Sekunden statt 240: Kein Test darf auf die echte Grenze warten, aber der
#: Wert muss weit genug über der Dauer eines skriptgesteuerten Solves liegen,
#: damit ein grüner Lauf nichts über die Maschinengeschwindigkeit aussagt. Die
#: Tests der Regel Z ziehen ihn ausdrücklich auf Millisekunden.
TEST_SOLUTION_WAIT_SECONDS = 2.0


#: Zeitgrenze eines Providerlaufs im Test — 60 s, also praktisch „greift nie".
#:
#: Wer sie **meint**, setzt sie klein und sagt das im Aufruf; das tun die Tests
#: zum prozessinternen Timeout (`test_provider_timeout.py`). Alle anderen sollen
#: nicht an ihr scheitern.
TEST_PROVIDER_TIMEOUT_SECONDS = 60.0


def grosszuegiger_deckel(laeufe: int = 10_000) -> Nutzerdeckel:
    """Ein Deckel, der in diesem Test nicht greifen soll.

    Ausdruecklich **kein** „unbegrenzt": Einen Zugang ohne Deckel gibt es nicht,
    auch nicht im Test. Wer den Deckel selbst prueft, setzt ihn klein.
    """
    return Nutzerdeckel(je_nutzer=laeufe, je_fenster=laeufe, fenster_sekunden=3600.0)


def make_loesungsmodul(
    provider: ScriptedProvider,
    datenbank: Datenbank,
    *,
    id_factory: SequenceIdFactory | None = None,
    prompts: PromptResolver | None = None,
    deckel: Nutzerdeckel | None = None,
    clock: Clock | None = None,
    warte_sekunden: float = TEST_SOLUTION_WAIT_SECONDS,
    retry_after_seconds: float = 5.0,
    long_polls: Gleichzeitigkeit | None = None,
    timeout_seconds: float = TEST_PROVIDER_TIMEOUT_SECONDS,
    request_budget_seconds: float | None = None,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[None]] | None = None,
) -> LoesungsModul:
    """Modul B mit skriptgesteuertem Provider — **dieselbe Bauform wie im Betrieb**.

    Der Zugang wird hier gebaut und nicht im Modul: `LoesungsModul` kennt keinen
    Nutzer und keine Konfiguration, es bekommt einen Rueckruf, der ihm einen
    fertigen Zugang liefert. Genau so macht es `composition.py`.
    """
    genommen = deckel if deckel is not None else grosszuegiger_deckel()
    basis = ProviderGateway(
        provider=provider,
        timeout_seconds=timeout_seconds,
        request_budget_seconds=request_budget_seconds,
        monotonic=monotonic,
        # Ohne Attrappe gilt die Vorgabe des Zugangs. Wer die Wiederholregel
        # prueft, setzt beide — sonst verstriche in einem Test echte Zeit.
        **({} if sleep is None else {"sleep": sleep}),
    )

    def zugang(user_id: str | None, subexercise_id: str | None) -> ProviderGateway:
        nutzer = user_id or TEST_NUTZER
        return basis.gebunden_an(
            lambda: genommen.verbrauche(nutzer),
            user_id=nutzer,
            subexercise_id=subexercise_id,
        )

    return LoesungsModul(
        zugang=zugang,
        prompts=prompts or PromptResolver(datenbank),
        inhalte=Inhalte(datenbank),
        stammdaten=Symbolstammdaten(datenbank),
        ids=id_factory or SequenceIdFactory(),
        clock=clock or SystemClock(),
        sprache="en",
        warte_sekunden=warte_sekunden,
        retry_after_seconds=retry_after_seconds,
        long_polls=long_polls
        if long_polls is not None
        else Gleichzeitigkeit(global_grenze=64, je_schluessel=4),
    )


def make_module(
    settings: Settings,
    provider: ScriptedProvider,
    id_factory: SequenceIdFactory,
    datenbank: Datenbank,
    clock: Clock | None = None,
) -> OracleModule:
    """Baut ein vollständiges Modul für die Routentests.

    `clock` wird durchgereicht, weil der Kostendeckel seit Auftrag 28a ein
    **Zeitfenster über `runs`** liest. Ohne sie rechnete er mit der echten Uhr
    gegen Zeitstempel, die eine `FixedClock` auf 2026-01-01 geschrieben hat —
    das Fenster läge dann immer hinter allen Zeilen, der Zähler zählte immer
    null, und ein Test über den Deckel wäre grün, ohne ihn zu prüfen.
    """
    return build_oracle_module(
        settings=settings,
        id_factory=id_factory,
        datenbank=datenbank,
        provider=provider,
        clock=clock,
    )


def make_rueckfragemodul(
    provider: ScriptedProvider,
    datenbank: Datenbank,
    *,
    id_factory: SequenceIdFactory | None = None,
    prompts: PromptResolver | None = None,
    deckel: Nutzerdeckel | None = None,
    clock: Clock | None = None,
    timeout_seconds: float = TEST_PROVIDER_TIMEOUT_SECONDS,
    request_budget_seconds: float | None = None,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[None]] | None = None,
) -> RueckfrageModul:
    """Modul C mit skriptgesteuertem Provider — **dieselbe Bauform wie im Betrieb**.

    Wie `make_loesungsmodul`: Der Zugang wird hier gebaut und nicht im Modul, und
    er traegt denselben Kostendeckel. Ein Modul, das seinen Zugang selbst baute,
    haette einen eigenen Zaehler — also ein zweites Kontingent.
    """
    genommen = deckel if deckel is not None else grosszuegiger_deckel()
    basis = ProviderGateway(
        provider=provider,
        timeout_seconds=timeout_seconds,
        request_budget_seconds=request_budget_seconds,
        monotonic=monotonic,
        **({} if sleep is None else {"sleep": sleep}),
    )

    def zugang(user_id: str | None, subexercise_id: str | None) -> ProviderGateway:
        nutzer = user_id or TEST_NUTZER
        return basis.gebunden_an(
            lambda: genommen.verbrauche(nutzer),
            user_id=nutzer,
            subexercise_id=subexercise_id,
        )

    return RueckfrageModul(
        zugang=zugang,
        prompts=prompts or PromptResolver(datenbank),
        inhalte=Inhalte(datenbank),
        stammdaten=Symbolstammdaten(datenbank),
        ids=id_factory or SequenceIdFactory(),
        clock=clock or SystemClock(),
        sprache="en",
    )
