"""Die Beispielaufgabe — **eine Teilaufgabe mit Loesung, ohne Providerlauf**.

## Warum es diesen Befehl gibt (Host-Review 31, B-5)

Schritt 4.3 der Betriebsanleitung ist der **positive** Nachweis des aeusseren
Wegs: `GET /get-solution/$TEILAUFGABE` muss von aussen mit `200` antworten. Vor
dem ersten bezahlten Lauf gibt es diese Kennung aber nicht — `init` legt keine
an, ein Upload von aussen geht nicht (der Client-Realm ist dort nicht vorhanden),
und ein Upload von innen liefert im Replay-Zweig `503`. Der Nachweis endete in
`404`, und zwar genau in dem Schritt, der **vor** dem Geldausgeben steht.

Die Anleitung umzustellen hiesse, den ersten Vision-Lauf **vor** die Pruefung zu
ziehen, die vor dem Geldausgeben steht. Also legt ein Werkzeug die Ausgangslage
hin — so, wie `tests/oracle/builders.lege_teilaufgabe_an()` es fuer die Tests
tut, und aus demselben Grund: Wer Modul B pruefen will, soll nicht Modul A
starten muessen.

## Was dieser Befehl ausdruecklich **nicht** tut

**Keinen Providerlauf.** Weder Modul A noch Modul B laeuft; es wird kein Modell
gefragt, kein Schluessel gebraucht, kein Cent ausgegeben.

**Keine `runs`-Zeile.** Ein Transkript beschreibt einen Providerlauf. Eine Zeile
ohne Lauf saehe in `python -m tools.datenbank transkripte` aus wie ein bezahlter
Lauf — und Schritt 6.7 der Anleitung verlangt dort ausdruecklich „leer oder nur
Replay-Laeufe", **bevor** der Zweig auf `anthropic` geht. Ein erfundener Eintrag
machte genau diese Kontrolle wertlos.

## Erkennbar als Beispiel — in der Kennung **und** im Inhalt

Die Kennungen tragen das Wort (`ex_beispiel`, `sub_beispiel`), `source_file`
nennt keine Datei, sondern diesen Befehl, und Aufgabentext wie Loesung beginnen
mit einer Zeile in Grossbuchstaben, die sagt, woher sie kommen. Wer das Blatt
spaeter in `transkripte --voll` oder in einer Antwort sieht, kann es nicht fuer
ein echtes halten.

Der Text ist **Englisch**, weil Englisch seit Auftrag 36 die Produktsprache ist:
Was hier steht, laeuft ueber dieselbe Route wie eine echte Loesung und landet im
Kontext desselben Tutors.

## Wiederholbar, und zwar folgenlos

Ein zweiter Aufruf legt **nichts** an, sondern meldet die vorhandene Kennung.
Die Entscheidung ist bewusst so herum: Wer eine Anleitung von oben nach unten
abarbeitet, faehrt einen Schritt auch mal zweimal — nach einem Neustart, nach
einem Tippfehler, nach einem Blick in ein anderes Fenster. Ein Abbruch waere
dort derselbe Zeitverlust wie der, den Befund B-1 gekostet hat. Und eine zweite
**Fassung** anzulegen waere schlimmer als beides: `sol_counter` stuende dann auf
2, ohne dass je ein Lauf stattgefunden haette.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.storage.datenbank import Datenbank
from app.storage.inhalte import Inhalte

#: Kennung der Beispielaufgabe. Traegt das Wort, damit sie es nach aussen traegt.
BEISPIEL_AUFGABE = "ex_beispiel"

#: Kennung der Beispielteilaufgabe — der Wert fuer `$TEILAUFGABE` in Schritt 4.3.
BEISPIEL_TEILAUFGABE = "sub_beispiel"

#: Kennung der Beispielloesung.
BEISPIEL_LOESUNG = "sol_beispiel"

#: Woher die Aufgabe kommt. **Keine Datei** — es gibt keine.
BEISPIEL_QUELLE = "python -m tools.datenbank beispielaufgabe"

#: Die Zeile, an der ein Mensch die Beispieldaten erkennt. In beiden Texten.
BEISPIEL_MARKE = "EXAMPLE DATA — created by `python -m tools.datenbank beispielaufgabe`"

BEISPIEL_AUFGABENTEXT = f"""**{BEISPIEL_MARKE}, without any provider run.**

Solve for $x$:

$$2x + 6 = 14$$
"""

BEISPIEL_LOESUNGSTEXT = f"""**{BEISPIEL_MARKE}, without any provider run.**

**Step 1.** Subtract $6$ from both sides.

$$2x = 8$$

**Step 2.** Divide both sides by $2$.

$$x = 4$$

**Answer:** $x = 4$.
"""

#: Herkunft der Fassung. `solver`, weil die Spalte genau zwei Werte kennt
#: (`app/storage/inhalte.HERKUENFTE`, mit einem CHECK in der Migration hinterlegt)
#: und eine dritte einzufuehren eine Schemaaenderung waere. Was diese Fassung
#: wirklich ist, sagt ihr **Text**, und der sagt es in der ersten Zeile.
BEISPIEL_HERKUNFT = "solver"


@dataclass(frozen=True)
class Saat:
    """Was der Befehl vorgefunden oder angelegt hat."""

    teilaufgabe_id: str
    #: `False`, wenn es die Beispielaufgabe schon gab.
    angelegt: bool


def saee_beispielaufgabe(datenbank: Datenbank, *, jetzt: datetime) -> Saat:
    """Legt Aufgabe, Teilaufgabe und **eine** Loesung an — oder gar nichts.

    Die Reihenfolge ist die des Datenmodells: Ohne Aufgabe keine Teilaufgabe
    (Fremdschluessel), ohne Teilaufgabe keine Loesung. `schreibe_loesung()` zaehlt
    `sol_counter` in derselben Transaktion hoch, in der sie die Fassung anlegt —
    dieselbe Zusicherung wie bei einem echten Solve.
    """
    inhalte = Inhalte(datenbank)
    if inhalte.teilaufgabe(BEISPIEL_TEILAUFGABE) is not None:
        return Saat(teilaufgabe_id=BEISPIEL_TEILAUFGABE, angelegt=False)

    if inhalte.aufgabe(BEISPIEL_AUFGABE) is None:
        inhalte.lege_aufgabe_an(
            aufgabe_id=BEISPIEL_AUFGABE,
            source_file=BEISPIEL_QUELLE,
            jetzt=jetzt,
        )
    inhalte.lege_teilaufgabe_an(
        teilaufgabe_id=BEISPIEL_TEILAUFGABE,
        aufgabe_id=BEISPIEL_AUFGABE,
        ordinal=1,
        label="example",
        subexercise_md=BEISPIEL_AUFGABENTEXT,
        jetzt=jetzt,
    )
    inhalte.schreibe_loesung(
        loesung_id=BEISPIEL_LOESUNG,
        teilaufgabe_id=BEISPIEL_TEILAUFGABE,
        solution_md=BEISPIEL_LOESUNGSTEXT,
        origin=BEISPIEL_HERKUNFT,
        jetzt=jetzt,
    )
    return Saat(teilaufgabe_id=BEISPIEL_TEILAUFGABE, angelegt=True)


__all__ = [
    "BEISPIEL_AUFGABE",
    "BEISPIEL_HERKUNFT",
    "BEISPIEL_LOESUNG",
    "BEISPIEL_LOESUNGSTEXT",
    "BEISPIEL_MARKE",
    "BEISPIEL_QUELLE",
    "BEISPIEL_TEILAUFGABE",
    "Saat",
    "saee_beispielaufgabe",
]
