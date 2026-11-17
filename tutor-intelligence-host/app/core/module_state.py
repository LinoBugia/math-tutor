"""Zustandsangabe eines Fachmoduls im Readiness-Bericht.

Eigene Datei, weil `health.py` sie braucht und ein Import aus `health.py` heraus
einen Zirkel ergaebe.

Die Datei hiess bis Auftrag 18 `ocr_state.py` — ein Name aus der Zeit, in der
das erste gemeldete Modul OCR war. Der Inhalt war schon immer modulneutral; mit
der Trennung traegt der Dateiname das jetzt auch.
"""

from __future__ import annotations

from app.contracts.common import CamelModel


class ModuleState(CamelModel):
    """Ob ein Modul arbeiten könnte — ohne Konfigurationswerte preiszugeben."""

    ready: bool
    engine: str
    mock: bool
