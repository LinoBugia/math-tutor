"""Zaehlwerke fuer Ratengrenzen und Kostendeckel.

Ein kleiner, reiner Baustein ohne HTTP-, Oracle- oder FastAPI-Bezug.

Bis Auftrag 29 waren es drei: `Verbrauchszaehler` zaehlte **ohne Fenster** gegen
ein Kontingent und trug damit den Kostendeckel je Oracle-Sitzung. Die
Oracle-Sitzung ist mit dem Sitzungsmodell entfallen (Redesign §9.1), und ein
Kontingent ohne Fenster passt zu einem Nutzer nicht: Seine erste Stunde waere
sein ganzes Kontingent. Der Zaehler ist mit seinem einzigen Verbraucher
gegangen. Sie liegen
in `app/core`, weil `tests/contract/test_module_boundaries.py` verlangt, dass der
gemeinsame Kern an keinem Fachmodul haengt — und weil sowohl die Middleware
(Transport) als auch der Kostendeckel (Fachpfad) dieselbe Mechanik brauchen.

## Warum begonnene Anfragen und nicht offene Verbindungen

`Fensterzaehler` zaehlt **Eintritte** — jede begonnene Anfrage einmal,
unabhaengig davon, wie lange sie dauert. Until the cut of modules B and C
`GET /get-solution/{subexerciseId}` held its connection open for up to 240 s
(rule Z), and a limit that counted open connections would have throttled exactly
that; a second counter, `Gleichzeitigkeit`, bounded those long polls. The route
reads the store now and answers at once, and the second counter went with the
long poll.

## Warum die Uhr eingesetzt wird

Dieselbe Entscheidung wie in `app/core/ids.py`: Ein Test, der eine Ratengrenze
mit `sleep` pruefen muesste, waere langsam und trotzdem ungenau. Hier wird die
Zeitquelle uebergeben, und ein Test stellt sie weiter.

## Ausdrueckliche Grenze: der Zustand lebt im Prozess

Der Zaehler ist prozesslokal. Bei mehreren Prozessen oder Repliken zaehlt
jeder fuer sich, die tatsaechliche Obergrenze ist also die Zahl der Repliken mal
dem Wert. Fuer die Demo mit einem Prozess ist das exakt; `app/server.py` startet
ausdruecklich ohne `workers`, weil schon die In-Memory-Sitzungen nicht mehr als
einen Prozess vertragen. Ein geteilter Zaehler waere ein eigener Auftrag mit
eigener Abhaengigkeit (Redis o. ae.) — hier wird die Grenze benannt, nicht
heimlich ueberschritten.
"""

from __future__ import annotations

import time
from collections.abc import Callable


class Fensterzaehler:
    """Zaehlt Eintritte je Schluessel in einem festen Zeitfenster.

    Festes Fenster und kein gleitendes: Ein gleitendes Fenster muesste je
    Schluessel alle Zeitstempel des Fensters halten — bei 600 Anfragen je Minute
    und vielen Sitzungen ist das genau der unbegrenzt wachsende Zustand, den
    eine Schutzmassnahme nicht selbst mitbringen sollte. Der Preis des festen
    Fensters ist bekannt: an einer Fenstergrenze koennen kurzzeitig bis zu zwei
    Kontingente durchgehen. Als Schutz gegen Schleifen und Kostenausreisser
    genuegt das; als Abrechnungsgrundlage waere es zu grob, und dafuer ist es
    auch nicht gedacht.
    """

    def __init__(
        self,
        *,
        grenze: int,
        fenster_sekunden: float,
        jetzt: Callable[[], float] = time.monotonic,
    ) -> None:
        self._grenze = grenze
        self._fenster = fenster_sekunden
        self._jetzt = jetzt
        #: Schluessel → (Beginn des laufenden Fensters, Anzahl darin).
        self._staende: dict[str, tuple[float, int]] = {}

    @property
    def grenze(self) -> int:
        return self._grenze

    def erlaubt(self, schluessel: str) -> bool:
        """Zaehlt einen Eintritt und meldet, ob er noch im Kontingent lag.

        Bewusst zaehlend **und** pruefend in einem Schritt: Zwei getrennte
        Aufrufe waeren zwei Gelegenheiten, das Zaehlen zu vergessen.

        Ein ueberzaehliger Eintritt wird nicht mitgezaehlt. Sonst haette ein
        Aufrufer, der stur weiterfragt, sein Fenster dauerhaft verlaengert — die
        Sperre haette sich selbst am Leben gehalten.
        """
        if self._grenze <= 0:
            return False

        jetzt = self._jetzt()
        beginn, anzahl = self._staende.get(schluessel, (jetzt, 0))
        if jetzt - beginn >= self._fenster:
            beginn, anzahl = jetzt, 0

        if anzahl >= self._grenze:
            self._staende[schluessel] = (beginn, anzahl)
            return False

        self._staende[schluessel] = (beginn, anzahl + 1)
        return True

    def aufraeumen(self) -> int:
        """Vergisst abgelaufene Fenster und meldet ihre Zahl.

        Ohne dieses Aufraeumen waechst das Dict mit jeder je gesehenen
        Sitzungskennung — ein stiller Speicherhebel fuer einen langlebigen Host,
        und zwar genau in dem Bauteil, das Missbrauch verhindern soll.
        """
        jetzt = self._jetzt()
        abgelaufen = [
            schluessel
            for schluessel, (beginn, _) in self._staende.items()
            if jetzt - beginn >= self._fenster
        ]
        for schluessel in abgelaufen:
            del self._staende[schluessel]
        return len(abgelaufen)

    def __len__(self) -> int:
        """Zahl der beobachteten Schluessel — fuer Speichertests."""
        return len(self._staende)
