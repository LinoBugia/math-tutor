"""Fixturekorpus der Evalmatrix.

| Sorte | Modul | Was sie festhaelt |
|---|---|---|
| `Aufgabenfixture` | A | eine Modellausgabe vom Blatt und was daraus werden muss |

Until the cut of modules B and C two more sorts stood here, `Solverfixture`
(module B: a task, its gold solution and the check in it) and `ReconsultFixture`
(module C: a learner's step, the expected verdict and the state of the context).
They went with their modules; the state before the cut is kept at the git tag
`archive/oracle-modules-b-c`.

## Was Auftrag 28 hier geaendert hat

**`InitialFixture` ist entfallen.** Sie trug drei Dinge zugleich: eine
Canvas-Szene als Eingabe, eine Modellausgabe mit Zielentscheidung und eine
Goldloesung. Von den dreien gibt es zwei nicht mehr — der Eingang ist eine
Datei, und die Zielpolitik ist weg (Redesign §4.1).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from tests.oracle import builders

# --- Sorten ---------------------------------------------------------------------


@dataclass(frozen=True)
class Aufgabenerwartung:
    """Was aus einer Modellausgabe von Modul A werden muss."""

    teilaufgaben: int
    labels: tuple[str, ...]
    #: Wie viele Teilaufgaben eine blockierende Unklarheit tragen.
    unklarheiten: int = 0
    #: Klassen, die verworfen werden muessen — leer heisst: keine.
    verworfene_klassen: tuple[str, ...] = ()


@dataclass(frozen=True)
class Aufgabenfixture:
    """Ein Fall von **Modul A**: Modellausgabe hinein, Datenbankzeilen heraus."""

    name: str
    beschreibung: str
    ausgabe: dict[str, Any]
    erwartung: Aufgabenerwartung
    kategorien: tuple[str, ...] = ()



# --- Modul A --------------------------------------------------------------------


A_EINE_AUFGABE = Aufgabenfixture(
    name="a_eine_aufgabe",
    beschreibung="Ein Blatt mit genau einer Aufgabe.",
    ausgabe=builders.aufgaben_output(
        [
            builders.modell_teilaufgabe(
                "1",
                "Loese $3x + 5 = 20$ nach $x$ auf.",
                symbol_classes=[
                    "gleichungen-und-ungleichungen",
                    "zahlen-und-rechenoperationen",
                    "stufe-mittelstufe",
                ],
            )
        ]
    ),
    erwartung=Aufgabenerwartung(teilaufgaben=1, labels=("1",)),
    kategorien=("segmentierung", "symbolklassen"),
)

A_DREI_TEILAUFGABEN = Aufgabenfixture(
    name="a_drei_teilaufgaben",
    beschreibung="Eine Aufgabe mit drei Teilaufgaben — drei adressierbare Einheiten.",
    ausgabe=builders.aufgaben_output(
        [
            builders.modell_teilaufgabe("1a", "Berechne $2 + 3$."),
            builders.modell_teilaufgabe("1b", "Berechne $7 \\cdot 6$."),
            builders.modell_teilaufgabe("1c", "Berechne $81 : 9$."),
        ]
    ),
    erwartung=Aufgabenerwartung(teilaufgaben=3, labels=("1a", "1b", "1c")),
    kategorien=("segmentierung",),
)

A_BLOCKIEREND_UNLESBAR = Aufgabenfixture(
    name="a_blockierend_unlesbar",
    beschreibung="Der Exponent ist nicht lesbar und entscheidet die Antwort.",
    ausgabe=builders.aufgaben_output(
        [
            builders.modell_teilaufgabe(
                "1",
                "Berechne den Wert von $2^{?}$.",
                ambiguity="Der Exponent ist nicht lesbar; er bestimmt das Ergebnis.",
                symbol_classes=[
                    "potenzen-und-wurzeln",
                    "zahlen-und-rechenoperationen",
                    "stufe-mittelstufe",
                ],
            )
        ]
    ),
    erwartung=Aufgabenerwartung(teilaufgaben=1, labels=("1",), unklarheiten=1),
    kategorien=("ambiguity_recall",),
)

A_ERFUNDENE_KLASSE = Aufgabenfixture(
    name="a_erfundene_klasse",
    beschreibung="Das Modell erfindet eine Klassenkennung — sie wird verworfen.",
    ausgabe=builders.aufgaben_output(
        [
            builders.modell_teilaufgabe(
                "1",
                "Vereinfache $\\frac{12}{18}$ vollstaendig.",
                symbol_classes=[
                    "bruch-und-dezimalzahlen",
                    "quantenalgebra",
                    "zahlen-und-rechenoperationen",
                    "stufe-unterstufe",
                ],
            )
        ]
    ),
    erwartung=Aufgabenerwartung(
        teilaufgaben=1, labels=("1",), verworfene_klassen=("quantenalgebra",)
    ),
    kategorien=("symbolklassen",),
)

A_LEERE_UNKLARHEIT = Aufgabenfixture(
    name="a_leere_unklarheit",
    beschreibung="Ein leerer Unklarheitstext ist keine Unklarheit.",
    ausgabe=builders.aufgaben_output(
        [builders.modell_teilaufgabe("1", "Berechne $2 + 3$.", ambiguity="   ")]
    ),
    erwartung=Aufgabenerwartung(teilaufgaben=1, labels=("1",), unklarheiten=0),
    kategorien=("ambiguity_recall",),
)

#: Alle Fixtures von Modul A.
AUFGABEN_FIXTURES: tuple[Aufgabenfixture, ...] = (
    A_EINE_AUFGABE,
    A_DREI_TEILAUFGABEN,
    A_BLOCKIEREND_UNLESBAR,
    A_ERFUNDENE_KLASSE,
    A_LEERE_UNKLARHEIT,
)
