"""Zaehlwerke fuer Ratengrenzen, Gleichzeitigkeit und Kostendeckel.

Zwei kleine, reine Bausteine ohne HTTP-, Oracle- oder FastAPI-Bezug.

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

`GET /get-solution/{subexerciseId}` haelt seine Verbindung nach Regel Z bis zu 240 s
offen. Das ist der **Normalfall** und kein Missbrauch. Eine Ratengrenze, die
offene Verbindungen zaehlte, wuerde genau das gewollte Verhalten abwuergen.
`Fensterzaehler` zaehlt deshalb **Eintritte** — jede begonnene Anfrage einmal,
unabhaengig davon, wie lange sie dauert.

Die Erschoepfung durch lange Verbindungen ist ein eigenes Problem und bekommt
mit `Gleichzeitigkeit` ein eigenes, ausdrueckliches Werkzeug. Zwei Gefahren,
zwei Zaehler — ein gemeinsamer waere fuer beide falsch eingestellt.

## Warum die Uhr eingesetzt wird

Dieselbe Entscheidung wie in `app/core/ids.py`: Ein Test, der eine Ratengrenze
mit `sleep` pruefen muesste, waere langsam und trotzdem ungenau. Hier wird die
Zeitquelle uebergeben, und ein Test stellt sie weiter.

## Ausdrueckliche Grenze: der Zustand lebt im Prozess

Beide Zaehler sind prozesslokal. Bei mehreren Prozessen oder Repliken zaehlt
jeder fuer sich, die tatsaechliche Obergrenze ist also die Zahl der Repliken mal
dem Wert. Fuer die Demo mit einem Prozess ist das exakt; `app/server.py` startet
ausdruecklich ohne `workers`, weil schon die In-Memory-Sitzungen nicht mehr als
einen Prozess vertragen. Ein geteilter Zaehler waere ein eigener Auftrag mit
eigener Abhaengigkeit (Redis o. ae.) — hier wird die Grenze benannt, nicht
heimlich ueberschritten.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager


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


class Gleichzeitigkeit:
    """Begrenzt gleichzeitig offene Vorgaenge, global und je Schluessel.

    Fuer die Long-Polls aus Regel Z. Ohne diese Grenze ist
    `GET /get-solution/{subexerciseId}` ein Verbindungs-Erschoepfungshebel: 240 s
    Haltezeit je Anfrage, und der Aufrufer braucht nichts als eine gueltige
    Sitzungskennung.

    Kein `asyncio.Semaphore`: Ein Semaphor **wartet**, wenn kein Platz frei ist.
    Hier soll nichts warten — ein abgewiesener Long-Poll bekommt sofort eine
    ehrliche `pending`-Antwort mit `retryAfterSeconds` zurueck. Warten wuerde die
    Erschoepfung nur verlagern.
    """

    def __init__(self, *, global_grenze: int, je_schluessel: int) -> None:
        self._global_grenze = global_grenze
        self._je_schluessel = je_schluessel
        self._offen: dict[str, int] = {}
        self._gesamt = 0

    @property
    def offen_gesamt(self) -> int:
        return self._gesamt

    def offen_fuer(self, schluessel: str) -> int:
        return self._offen.get(schluessel, 0)

    @contextmanager
    def platz(self, schluessel: str) -> Iterator[bool]:
        """Belegt einen Platz, falls einer frei ist.

        Der Kontextmanager tritt **immer** ein und meldet ueber seinen Wert, ob
        es geklappt hat. Damit gibt es keinen Pfad, auf dem ein belegter Platz
        nicht wieder freigegeben wuerde — auch nicht bei einer Ausnahme und auch
        nicht beim Abbruch der Aufgabe.
        """
        belegt = False
        if self._gesamt < self._global_grenze and self.offen_fuer(schluessel) < self._je_schluessel:
            self._gesamt += 1
            self._offen[schluessel] = self.offen_fuer(schluessel) + 1
            belegt = True
        try:
            yield belegt
        finally:
            if belegt:
                self._gesamt -= 1
                verbleibend = self._offen[schluessel] - 1
                if verbleibend <= 0:
                    # Loeschen statt auf 0 stehen lassen: sonst waechst das Dict
                    # mit jeder je gesehenen Sitzung.
                    del self._offen[schluessel]
                else:
                    self._offen[schluessel] = verbleibend
