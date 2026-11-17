"""Ausgabeschema von Modul C und die Pruefung, die es erzwingt (Auftrag 30 §2).

## Zwei Felder, und das zweite ist das ganze Schreibrecht

```python
response_markdown            # immer
revised_solution | None      # nur, wenn sich die Loesung wirklich aendert
```

Es gibt ausdruecklich **kein** drittes Feld `solution_changed`. Die Anwesenheit
der revidierten Loesung *ist* die Aussage; ein Merker daneben waere eine zweite
Wahrheit ueber dieselbe Tatsache, und die beiden koennten sich widersprechen —
ein `solution_changed=true` ohne Loesung waere ein Schreibvorgang ohne Inhalt,
ein `false` mit Loesung eine verworfene Korrektur.

## Warum eine Revision **dieselbe Form** hat wie eine Loesung von Modul B

`revised_solution` ist `LoesungModelOutput` — dasselbe Schema, das Modul B
liefert, dieselbe Pruefung (`pruefe_ausgabe`), derselbe Renderer
(`render_loesung_markdown`). Das ist die einzige Stelle, an der Modul C auf
Modul B zugreift, und sie ist bewusst:

**Beide schreiben in dieselbe Zeile.** `solutions` hat eine Spalte
`solution_md` und eine Spalte `solution_json`; wer sie liest, unterscheidet
nicht nach `origin`. Zwei Formen fuer dieselbe Spalte hiessen, dass jeder
spaetere Leser — der Scheiben-Ausbau aus Redesign §3.1 zuerst — nach Herkunft
verzweigen muesste. Und `solution_json` einer Reconsult-Zeile leer zu lassen
waere dasselbe Problem in still.

**Der Tutor liest nach einer Korrektur dasselbe Dokument wie vorher.** Gleiche
Ueberschriften, gleiche Reihenfolge, gleiches Briefing. Eine Revision, die
anders aussieht als das, was sie ersetzt, ist mitten in einer Stunde eine
zweite Umstellung.

Die Richtung der Abhaengigkeit ist damit **C → B** und nur diese. B kennt C
nicht, und A kennt beide nicht
(`tests/contract/test_module_boundaries.py`).

## Was gegenueber dem alten Modul C entfaellt

**`verdict`, `corrections`, `context_status`, `requires_fresh_initial_analysis`,
`ambiguities`.** Fuenf Felder eines Urteils ueber einen Schuelerschritt. Redesign
§6 macht aus dem Urteil einen Agenten mit Schreibrecht, und sein Ausgabevertrag
ist `response` plus optional `solution_update` — mehr nicht.

Der Grund ist nicht Sparsamkeit, sondern die Minimalregel: Jedes dieser Felder
landete im Kontext des Gespraechsagenten, und keines trug ein Verhalten, das
`response` nicht schon trug. `context_status` und
`requires_fresh_initial_analysis` waren ausserdem Aussagen ueber eine
**Sitzung** — sie sagten, ob die gespeicherte Analyse noch zum Blatt passt. Es
gibt keine Sitzung mehr; eine Teilaufgabe ist eine Zeile mit einer Kennung, und
wenn sich das Blatt aendert, wird es neu hochgeladen.

**Die Ambiguitaeten** sind mit derselben Bewegung entfallen wie bei Modul B: Die
Teilaufgabe traegt **ein** Feld `ambiguity`, und ist es gefuellt, gibt es gar
keine Loesung, ueber die man rueckfragen koennte.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.oracle.model_output import ModelOutput, OracleOutputError, structured_output_schema
from app.oracle.models import MediumMarkdown, OracleModel
from app.oracle.solver.modellausgabe import (
    LoesungModelOutput,
    Teilloesung,
    pruefe_ausgabe,
)

#: Schemaname des Laufs. Er entscheidet in `provider_runner.py`, welches Modul
#: in der `runs`-Zeile steht — hier `c`.
#:
#: **Unveraendert aus dem alten Modul C uebernommen.** Der Gegenstand ist ein
#: anderer, die Zuordnung Schema → Modul ist dieselbe; ein neuer Name haette
#: `MODUL_JE_SCHEMA` in einer gesperrten Datei geaendert, ohne dass eine
#: Auswertung davon etwas haette.
SCHEMA_NAME = "oracle_reconsultation"


# --- Stufe 1: was das Modell liefern darf ---------------------------------------


class ReconsultModelOutput(ModelOutput):
    """Vollstaendige Modellausgabe von **Modul C**.

    Kein Feld fuer eine Kennung, keines fuer einen Vertragsstring, keines fuer
    Provider oder Promptfassung, keines fuer eine Fassungsnummer: Alles, was der
    Dienst besitzt, fehlt hier absichtlich. Ein Modell, das eine `version` oder
    eine Loesungskennung behaupten wollte, koennte es nicht.
    """

    response_markdown: str
    revised_solution: LoesungModelOutput | None


def reconsult_output_schema() -> dict[str, Any]:
    """Schema von Modul C fuer Structured Outputs."""
    return structured_output_schema(ReconsultModelOutput)


# --- Stufe 2: was davon uebrig bleibt -------------------------------------------


class GepruefteRueckfrage(OracleModel):
    """Die Antwort innerhalb der Laengengrenzen, samt gepruefter Revision.

    Zwei Stufen aus demselben Grund wie bei Modul B: Das JSON-Schema fuer
    Structured Outputs traegt Typen, Enums und Pflichtfelder — **keine** Laengen-
    und Mengengrenzen. Ein Modell, das ein 4-MB-Antwortfeld liefert, ist
    schema-valide und trotzdem unbrauchbar.
    """

    response_markdown: MediumMarkdown
    revised_solution: Teilloesung | None = None


@dataclass(frozen=True)
class Pruefergebnis:
    """Was die Pruefung uebrig laesst und was sie dabei bemerkt hat."""

    rueckfrage: GepruefteRueckfrage
    #: Zeilen fuer `runs.notes`. Leer heisst: nichts zu vermerken.
    notizen: tuple[str, ...]


def pruefe_rueckfrage(
    ausgabe: ReconsultModelOutput, *, bekannte_klassen: frozenset[str]
) -> Pruefergebnis:
    """Erzwingt die Grenzen beider Felder und meldet, was dabei wegfiel.

    `ValidationError` ist wie bei Modul B ein **Wiederholgrund**
    (`provider_runner.py`): Ein zweiter Lauf kann eine brauchbare Ausgabe
    liefern, und der erste ist ohnehin bezahlt.

    **Die Revision geht durch dieselbe Pruefung wie eine Loesung von Modul B.**
    Erfundene Symbolklassen werden verworfen und vermerkt, eine Loesung ohne
    einen einzigen Schritt wird abgewiesen. Eine Revision, die schwaecher
    geprueft waere als das, was sie ersetzt, waere ein Weg, die Pruefung von
    Modul B zu umgehen — und zwar an genau der Zeile, die danach gilt.

    **Gehalt statt Anwesenheit** (Auftrag 30a §5, Host-Review 30 B-5): Eine
    Antwort aus lauter Leerraum ist schemakonform — `MediumMarkdown` zaehlt
    `min_length` ueber Zeichen, und `"   \n\t "` hat fuenf davon. Sie kam bis
    hierher als gueltiges `answered` durch, weil die Bedingung am Antwortmodell
    den Wahrheitswert prueft und eine nichtleere Zeichenkette wahr ist. Das
    Ergebnis war ein `answered` **ohne Antwort**, fuer einen bezahlten Lauf.

    Deshalb ist sie hier ein **Wiederholgrund** und kein Endzustand — dieselbe
    Bauform wie `loesung_zu_lang` bei Modul B: Der erste Lauf ist ohnehin
    bezahlt, und ein zweiter kann eine brauchbare Antwort liefern. Geprueft wird
    vor der Revision, weil eine Rueckfrage ohne Antwort auch dann unbrauchbar
    ist, wenn die Loesung daneben stimmt.

    **Fuer `revised_solution` gilt es nicht, und das ist eine Entscheidung.**
    Was dort auf die Leitung geht, ist nicht das Modellfeld, sondern das von
    `render_loesung_markdown` **gerenderte** Dokument — es traegt immer die
    dienstseitigen Ueberschriften und kann deshalb nicht aus Leerraum bestehen.
    Eine `strip()`-Pruefung darauf waere toter Code. Die tiefere Frage — ein
    Loesungs*schritt* aus Leerraum — sitzt eine Ebene darunter in
    `pruefe_ausgabe()` und gehoerte damit **Modul B**; sie dort zu beantworten
    hiesse, Modul B in einem Auftrag zu aendern, der es nicht verlangt. Sie
    steht als offener Punkt im Bericht zu 30a.
    """
    if not ausgabe.response_markdown.strip():
        raise OracleOutputError("leere_antwort")

    notizen: list[str] = []
    revidiert: Teilloesung | None = None
    if ausgabe.revised_solution is not None:
        geprueft = pruefe_ausgabe(ausgabe.revised_solution, bekannte_klassen=bekannte_klassen)
        revidiert = geprueft.loesung
        notizen.extend(geprueft.notizen)

    return Pruefergebnis(
        rueckfrage=GepruefteRueckfrage(
            response_markdown=ausgabe.response_markdown,
            revised_solution=revidiert,
        ),
        notizen=tuple(notizen),
    )
