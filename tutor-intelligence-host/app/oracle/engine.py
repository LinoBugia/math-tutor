"""Oracle-Port — fachlich leer.

Zweck in Welle A ist eine einzige Zusicherung: Ein nicht konfigurierter Provider
liefert einen ausdrücklichen, sicheren Zustand — niemals eine vorgespielte
Lösung, keinen Platzhaltertext und keine „vorläufige" Mathematik. Ein Tutor, der
eine erfundene Lösung bekäme, würde sie einem Lernenden gegenüber vertreten.

Die Ein- und Ausgabetypen der echten Beratung (`OracleInput`,
`ExerciseManifest`, `OracleInitialResult`, `OracleReconsultRequest/Response`)
gehören Agent 4 und werden am Host-Gate festgelegt.
"""

from __future__ import annotations

from typing import Protocol

from app.core.errors import ErrorCode, HostError


class OracleEngine(Protocol):
    """Was ein Oracle-Adapter mindestens beantworten muss."""

    @property
    def provider(self) -> str | None:
        """Name des konfigurierten Providers oder `None`."""
        ...

    @property
    def available(self) -> bool:
        """Ob eine echte Beratung möglich wäre."""
        ...

    async def ensure_available(self) -> None:
        """Wirft, wenn keine Beratung möglich ist. Gibt sonst nichts zurück."""
        ...


class NotConfiguredOracleEngine:
    """Der Zustand von Welle A: kein Provider, keine Beratung, keine Erfindung."""

    def __init__(self, provider: str | None = None) -> None:
        self._provider = provider

    @property
    def provider(self) -> str | None:
        return self._provider

    @property
    def available(self) -> bool:
        return False

    async def ensure_available(self) -> None:
        raise HostError(ErrorCode.PROVIDER_NOT_CONFIGURED, {"module": "oracle"})
