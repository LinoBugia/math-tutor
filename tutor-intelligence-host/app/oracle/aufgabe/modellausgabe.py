"""Ausgabeschema von Modul A und die Pruefung, die es erzwingt.

## Was das Modell liefert und was es nicht liefern kann

Eine **flache Liste von Teilaufgaben**. Keine Kennungen, keine Reihenfolgezahl,
kein Vertragsstring, kein Modellname — alles, was der Dienst besitzt, fehlt im
Schema. Die Kennungen vergibt `Inhalte.lege_teilaufgabe_an()` in der Reihenfolge
der Liste; `ordinal` zaehlt ab 1 (Bericht 27 §17.2).

Flach und nicht geschachtelt, weil das Datenmodell flach ist: `exercises` traegt
**eine** Zeile je hochgeladener Datei und hat kein `exercise_md` (Redesign §3),
`subexercises` traegt die adressierbare Einheit. Eine Schachtelung
Aufgabe→Teilaufgabe im Modelloutput haette in der Datenbank keinen Ort und
muesste beim Schreiben wieder flachgeklopft werden.

## Die Ausgabepruefung (Auftrag 28 §5.1)

Drei Regeln, und sie behandeln zwei verschiedene Lagen verschieden:

| Lage | Antwort |
|---|---|
| Eine Klassenkennung steht nicht im Bestand | **verworfen**, im Transkript vermerkt |
| Weniger als 2 oder mehr als 4 Fachklassen | **Lauf abgewiesen** (`OracleOutputError`) |
| Nicht genau eine Stufe | **Lauf abgewiesen** |

Der Unterschied ist Absicht. Eine erfundene Kennung ist ein **normaler Vorgang**:
Das Modell hat sich vertan, die uebrigen Klassen sind brauchbar, und der Lauf ist
bezahlt. Sie fallenzulassen kostet nichts. Eine falsche **Anzahl** ist dagegen
eine Aussage ueber die Aufgabe, die nicht stimmt — sechs Fachgebiete auf einer
Teilaufgabe heisst, dass das Modell geraten hat, und eine geratene Palette ist
eine falsche Palette.

Die Reihenfolge zaehlt: Erst wird verworfen, **dann** gezaehlt. Andersherum
haette eine erfundene Kennung die Anzahl aufgefuellt und der Lauf waere
durchgegangen — die Pruefung waere dann genau bei dem Fehler blind, gegen den
sie steht.

Der bekannte Bestand ist `{eintrag.id for eintrag in block}` — **eine** Quelle,
dieselbe, die in den Prompt ging. Eine zweite, von Hand gefuehrte Liste stimmte
nur bis zur ersten Aenderung.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.oracle.model_output import ModelOutput, OracleOutputError, structured_output_schema

#: Wie viele Fachklassen eine Teilaufgabe tragen muss (Entscheidung 2026-09-04 §4).
MIN_FACHKLASSEN = 2
MAX_FACHKLASSEN = 4

#: Wie viele Stufen eine Teilaufgabe tragen muss. Genau eine.
STUFEN_JE_TEILAUFGABE = 1

#: Schemaname des Laufs. Er landet in `runs.module` (`provider_runner.py`).
SCHEMA_NAME = "oracle_aufgabenerfassung"


class ModellTeilaufgabe(ModelOutput):
    """Eine Teilaufgabe, wie das Modell sie vom Blatt liest."""

    #: Die Kennung, die ein Lernender aussprechen wuerde: `1a`, `2`, `3 (ii)`.
    label: str
    #: Die vollstaendige Aufgabenstellung als Markdown mit KaTeX-LaTeX.
    subexercise_md: str
    #: Eine blockierende Unklarheit, sonst `null` (Redesign §3.1).
    ambiguity: str | None
    #: Zwei bis vier Fachklassen und genau eine Stufe, aus dem gelieferten Block.
    symbol_classes: list[str]


class AufgabenModelOutput(ModelOutput):
    """Vollstaendige Modellausgabe von **Modul A**.

    Ein einziges Feld. Es gibt im Schema keinen Platz fuer eine Loesung, keinen
    fuer eine Zielwahl und keinen fuer eine Dokumentstruktur — ein Modell, das
    hier etwas davon unterbringen wollte, koennte es nicht.
    """

    subexercises: list[ModellTeilaufgabe]


def aufgaben_output_schema() -> dict[str, Any]:
    """Schema von Modul A fuer Structured Outputs."""
    return structured_output_schema(AufgabenModelOutput)


@dataclass(frozen=True)
class GepruefteTeilaufgabe:
    """Eine Teilaufgabe nach der Ausgabepruefung — schreibfertig."""

    label: str
    subexercise_md: str
    ambiguity: str | None
    symbol_classes: tuple[str, ...]


@dataclass(frozen=True)
class Pruefergebnis:
    """Was die Pruefung uebrig laesst und was sie dabei bemerkt hat."""

    teilaufgaben: tuple[GepruefteTeilaufgabe, ...]
    #: Zeilen fuer `runs.notes`. Leer heisst: nichts zu vermerken.
    notizen: tuple[str, ...]


def pruefe_ausgabe(
    ausgabe: AufgabenModelOutput,
    *,
    bekannte_klassen: frozenset[str],
    stufenklassen: frozenset[str],
) -> Pruefergebnis:
    """Verwirft erfundene Klassen, erzwingt die Anzahlen, meldet beides.

    `OracleOutputError` und kein `HostError`: Der Providerzugang zaehlt ihn als
    Wiederholgrund (`provider_runner.py`), und genau das ist hier richtig — ein
    zweiter Lauf auf demselben Blatt kann eine brauchbare Klassenwahl liefern.
    """
    if not ausgabe.subexercises:
        raise OracleOutputError("keine_teilaufgabe")

    geprueft: list[GepruefteTeilaufgabe] = []
    notizen: list[str] = []

    for nummer, roh in enumerate(ausgabe.subexercises, start=1):
        gesehen: list[str] = []
        for klasse in roh.symbol_classes:
            if klasse in bekannte_klassen:
                if klasse not in gesehen:
                    gesehen.append(klasse)
            else:
                # Kein Fehler, kein Durchreichen: verworfen und benannt. Die
                # Kennung wird zitiert, weil sie vom Modell stammt und nicht vom
                # Blatt — sie ist Ausgabe des Hosts an sich selbst.
                notizen.append(
                    f"teilaufgabe {nummer}: symbolklasse {klasse!r} verworfen "
                    f"(nicht im Bestand)"
                )

        fach = [klasse for klasse in gesehen if klasse not in stufenklassen]
        stufen = [klasse for klasse in gesehen if klasse in stufenklassen]

        if not MIN_FACHKLASSEN <= len(fach) <= MAX_FACHKLASSEN:
            raise OracleOutputError("fachklassen_anzahl")
        if len(stufen) != STUFEN_JE_TEILAUFGABE:
            raise OracleOutputError("stufenklasse_anzahl")

        geprueft.append(
            GepruefteTeilaufgabe(
                label=roh.label,
                subexercise_md=roh.subexercise_md,
                # Ein leerer Text waere eine Unklarheit, die niemand benannt hat.
                ambiguity=roh.ambiguity if (roh.ambiguity or "").strip() else None,
                symbol_classes=tuple(fach + stufen),
            )
        )

    return Pruefergebnis(teilaufgaben=tuple(geprueft), notizen=tuple(notizen))
