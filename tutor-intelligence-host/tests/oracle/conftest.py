"""Gemeinsame Fixtures der Oracle-Tests.

Modul-eigen und ergänzend zu `tests/conftest.py`. Hier steht nur, was
ausschließlich das Oracle braucht: das Modul, gebaut mit einem Provider unter
Testkontrolle. The makers of modules B and C went with the cut of the two
modules.

Seit Auftrag 30 steht hier **keine Sitzungsumgebung** mehr. `sessions`,
`tutor_session` und `payloads` sind mit dem Sitzungsmodell entfallen
(Redesign §9.1); die Ausgangslage eines Oracle-Tests ist eine Zeile in
`subexercises` und gegebenenfalls eine in `solutions`
(`tests/oracle/builders.py`).
"""

from __future__ import annotations

from app.core.config import Settings
from app.core.ids import Clock, SequenceIdFactory
from app.oracle.composition import OracleModule, build_oracle_module
from app.storage.datenbank import Datenbank
from tests.oracle.builders import ScriptedProvider

#: Nutzerkennung, unter der die Testlaeufe zaehlen.
#:
#: Ein fester Wert statt `cli.default_user_id`: Ein Test soll nicht davon
#: abhaengen, was in der `config`-Zeile steht — und wer den Deckel prueft, will
#: den Schluessel kennen, unter dem gezaehlt wurde.
TEST_NUTZER = "test-nutzer"

#: Zeitgrenze eines Providerlaufs im Test — 60 s, also praktisch „greift nie".
#:
#: Wer sie **meint**, setzt sie klein und sagt das im Aufruf; das tun die Tests
#: zum prozessinternen Timeout (`test_provider_timeout.py`). Alle anderen sollen
#: nicht an ihr scheitern.
TEST_PROVIDER_TIMEOUT_SECONDS = 60.0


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
