"""Uhr und ID-Erzeugung als austauschbare Ports.

Beides ist absichtlich kein direkter Aufruf von `time.time()` oder `uuid4()` im
Fachcode: Session-Ablauf und Request-IDs sind sonst nicht deterministisch
testbar. Die Tests setzen `FixedClock` und `SequenceIdFactory` ein und pruefen
Ablaufgrenzen exakt, statt mit `sleep` zu arbeiten.
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Protocol


class Clock(Protocol):
    """Zeitquelle. Liefert immer aware UTC-Zeitstempel."""

    def now(self) -> datetime: ...


class SystemClock:
    """Echte Uhr des Prozesses."""

    def now(self) -> datetime:
        return datetime.now(UTC)


class FixedClock:
    """Steuerbare Uhr fuer Tests. Bewegt sich nur, wenn `advance` gerufen wird."""

    def __init__(self, start: datetime | None = None) -> None:
        self._now = start or datetime(2026, 1, 1, tzinfo=UTC)

    def now(self) -> datetime:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now = self._now + timedelta(seconds=seconds)


class IdFactory(Protocol):
    """Erzeugt opake Kennungen."""

    def new_id(self, prefix: str) -> str: ...


#: Untergrenze der Entropie einer erzeugten Kennung, in Bytes.
#:
#: 16 Bytes sind 128 Bit — das uebliche Sicherheitsniveau fuer ein nicht
#: erratbares Token.
#:
#: Seit Auftrag 22 ist das eine **Schranke** und nicht nur eine Vorgabe: Im
#: Agent-Realm steht eine erzeugte Kennung im Pfad und waehlt aus, was
#: ausgeliefert wird. Ihre Ratbarkeit waere eine zweite Angriffsflaeche neben
#: dem Shared Secret, und man sieht einer Kennung nicht an, mit wie viel
#: Entropie sie entstanden ist. Eine Vorgabe laesst sich mit einem Handgriff
#: unterschreiten; eine Schranke nicht.
#:
#: **BERICHTIGT IN AUFTRAG 29a** (Host-Review 29, B-6). Hier stand: „Die
#: `oracleSessionId` ist im Agent-Realm der Selektor der Sitzung." Seit
#: Auftrag 28 bekommt niemand mehr eine Oracle-Sitzung, und seit Auftrag 29 ist
#: der Selektor die **Teilaufgabenkennung** (`subexerciseId`) — dieselbe Art
#: Kennung aus derselben Fabrik, weshalb die Schranke unveraendert gilt. Nur
#: ihre Begruendung nannte eine Sache, die es nicht mehr gibt.
MIN_ENTROPY_BYTES = 16


class RandomIdFactory:
    """Kryptografisch zufaellige, opake IDs.

    Opak heisst: die ID traegt keine Bedeutung, keine Zaehlerstellung, keinen
    Zeitstempel und keinen Hinweis auf den Nutzer. Sie ist ausschliesslich ein
    Schluessel im Repository.

    `secrets.token_urlsafe` und nicht `random`: Der Unterschied ist nicht
    Geschmack. `random` ist ein Mersenne-Twister; aus wenigen beobachteten
    Ausgaben laesst sich sein Zustand rekonstruieren und jede weitere Kennung
    vorhersagen. Ein Aufrufer, der ein paar eigene Sitzungen anlegt, haette
    damit die Kennungen der naechsten fremden.
    """

    def __init__(self, entropy_bytes: int = MIN_ENTROPY_BYTES) -> None:
        if entropy_bytes < MIN_ENTROPY_BYTES:
            raise ValueError(
                f"entropy_bytes muss mindestens {MIN_ENTROPY_BYTES} sein, "
                f"nicht {entropy_bytes}."
            )
        self._entropy_bytes = entropy_bytes

    def new_id(self, prefix: str) -> str:
        return f"{prefix}_{secrets.token_urlsafe(self._entropy_bytes)}"


class SequenceIdFactory:
    """Fortlaufende IDs fuer Tests. Nie im Betrieb verwenden."""

    def __init__(self) -> None:
        self._counter = 0

    def new_id(self, prefix: str) -> str:
        self._counter += 1
        return f"{prefix}_{self._counter:04d}"
