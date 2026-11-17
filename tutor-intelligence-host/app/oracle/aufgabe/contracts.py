"""Antwortvertraege der drei Client-Routen (Redesign §9, Auftrag 28 §7, Auftrag 37).

```text
POST /api/exercises          Datei rein, die entstandenen Eintraege raus
GET  /api/exercises/{id}     Aufgabe samt Teilaufgaben, OHNE Loesungen
GET  /api/exercise-list      die vorhandenen Aufgaben, genug zum Waehlen
```

## Invariante S ist hier baulich, nicht zugesagt

Diese Datei ist der Ort, an dem „der Browser sieht Aufgaben, nie Loesungen" eine
**Eigenschaft** wird. Drei Bauteile tragen sie:

1. **Es gibt kein Feld dafuer.** Die Modelle unten nennen ihre Felder
   abschliessend, und `OracleModel` setzt `extra="forbid"`. Ein Wert, fuer den
   es kein Feld gibt, kann nicht mitreisen.
2. **Kein Feld traegt etwas Abgeleitetes.** Kein `sol_counter`, kein
   `has_solution`, kein Fortschritt, keine Laenge, kein Hash. Aus „diese
   Teilaufgabe hat drei Loesungsfassungen" laesst sich zwar keine Loesung lesen,
   aber es ist eine Aussage ueber Loesungsinhalt, und Invariante S kennt keine
   kleine Menge davon.
3. **Die Feldmengen sind eingefroren.** `tests/oracle/test_invariante_s_routen.py`
   vergleicht die Felder dieser Modelle — rekursiv, ueber die Modellklassen und
   nicht ueber Beispielantworten — mit einer Liste. Ein Feld, das jemand spaeter
   hinzufuegt, macht diesen Test rot, **ohne dass jemand daran denken muss**.
   Genau das verlangt §7: Der Nachweis laeuft ueber die Antwortmodelle.

Warum ueber die Modelle und nicht ueber eine Beispielantwort: Eine
Beispielantwort belegt, dass **dieser eine** Fall nichts durchliess. Ein
spaeteres Feld, das nur bei gesetztem Wert erscheint, saehe sie nie.
"""

from __future__ import annotations

from pydantic import Field, field_validator

from app.oracle.limits import MAX_MEDIUM_MARKDOWN, MAX_SHORT_TEXT
from app.oracle.models import MediumMarkdown, OpaqueId, OracleModel, ShortText
from app.storage.inhalte import MAX_AMBIGUITY, MAX_SUBEXERCISE_CLASSES
from app.storage.konfiguration import MAX_AUFGABENLISTE

#: Vertragskennung der Aufgabenansicht.
AUFGABE_CONTRACT = "ai-math-tutor-exercise@v1"

#: Vertragskennung der Aufgabenliste (Auftrag 37).
AUFGABENLISTE_CONTRACT = "ai-math-tutor-exercise-list@v1"

#: Obergrenze der Klassenliste je Teilaufgabe.
#:
#: **Since order 49 the number of the column, read from where the column is**
#: (`app/storage/inhalte.MAX_SUBEXERCISE_CLASSES`) — the pattern of
#: `MAX_AMBIGUITY` above, for the same reason: a bound that holds at the answer
#: only turns a list the storage accepted into HTTP 500 when it is read. Until
#: then it was 8 here ("Vier Fach plus eine Stufe ergeben fuenf; die Grenze
#: laesst Luft"), while nothing bounded what modules B and C append — and the
#: class migration of order 49 names up to five new classes for one old one.
MAX_SYMBOLKLASSEN = MAX_SUBEXERCISE_CLASSES


class TeilaufgabeAnsicht(OracleModel):
    """Eine Teilaufgabe, wie der Browser sie sieht.

    **Kein Loesungsfeld und kein abgeleitetes.** `solCounter` steht ausdruecklich
    nicht darin, obwohl die Spalte existiert: Er sagt, wie oft geloest wurde, und
    das ist eine Aussage ueber Loesungen.
    """

    subexercise_id: OpaqueId
    ordinal: int = Field(ge=1)
    label: ShortText
    subexercise_md: MediumMarkdown
    #: Eine blockierende Unklarheit, sonst `null`.
    #:
    #: Dieselbe Zahl wie an der Spalte und wie an der Antwort des Agent-Realms
    #: (`app/storage/inhalte.py`): Modul A schreibt sie, beide Realms lesen sie,
    #: und eine Grenze, die nur an einem der drei Orte gilt, ist keine.
    ambiguity: str | None = Field(default=None, max_length=MAX_AMBIGUITY)
    symbol_classes: list[OpaqueId] = Field(
        default_factory=list, max_length=MAX_SYMBOLKLASSEN
    )


class AufgabeAnsicht(OracleModel):
    """Eine hochgeladene Datei samt ihren Teilaufgaben — **Client-Realm**."""

    contract: str = AUFGABE_CONTRACT
    exercise_id: OpaqueId
    #: Der Dateiname, den der Aufrufer geschickt hat. Er hilft beim Wiederfinden
    #: und geht niemals an ein Modell.
    source_file: str = Field(max_length=MAX_SHORT_TEXT)
    created_at: str = Field(max_length=64)
    subexercises: list[TeilaufgabeAnsicht] = Field(
        default_factory=list, max_length=MAX_MEDIUM_MARKDOWN
    )

    @field_validator("contract")
    @classmethod
    def _pruefe_vertrag(cls, wert: str) -> str:
        if wert != AUFGABE_CONTRACT:
            raise ValueError(f"contract muss {AUFGABE_CONTRACT} sein.")
        return wert


class AufgabenEintrag(OracleModel):
    """Eine vorhandene Aufgabe, **genug zum Waehlen** — Auftrag 37 §2.2.

    Vier Felder: Kennung, Name, wann entstanden, wie viele Teilaufgaben. Die
    Einzelheiten holt der Client danach ueber `GET /api/exercises/{exerciseId}`,
    denselben Weg wie nach einem Upload.

    ## Die Eigenschaft, die jedes Feld aushalten muss (§2.1)

    > **Kein Feld dieser Antwort aendert sich, wenn eine Loesung geschrieben wird.**

    Alle vier stammen aus `exercises` oder aus der **Zahl** der Zeilen in
    `subexercises`. Eine Loesung schreibt nach `solutions`, zaehlt
    `sol_counter` hoch und ergaenzt `symbol_classes` — keine dieser Spalten
    kommt hier vor. `tests/integration/test_aufgabenliste.py` haelt das nicht
    als Namensliste fest, sondern als Gleichheit zweier Antworten mit einem
    Schreibvorgang dazwischen.

    **Ausdruecklich keine `symbolClasses`.** Sie wachsen, wenn B oder C
    geschrieben hat — die benannte Ausnahme B-4 (`ABNAHME-30-2026-09-08.md`
    §4). Sie bleibt, wo sie ist, und breitet sich nicht ueber eine neue Route
    aus. Aus demselben Grund kein `updatedAt`, kein „zuletzt bearbeitet": Ein
    Zeitstempel, der mit einer Loesung wandert, sagt, **dass** geloest wurde.

    **Warum nicht mehr.** Ein Textauszug der ersten Teilaufgabe waere beim
    Waehlen bequem, aber der Dateiname und die Zahl der Teilaufgaben
    unterscheiden Blaetter bereits, und die Ansicht danach zeigt den ganzen Text.
    Ein fuenftes Feld haette die Eigenschaft ausgehalten; noetig war es nicht.
    """

    exercise_id: OpaqueId
    #: Der Dateiname aus dem Upload — dasselbe Feld wie in der Aufgabenansicht.
    source_file: str = Field(max_length=MAX_SHORT_TEXT)
    created_at: str = Field(max_length=64)
    #: Wie viele Teilaufgaben das Blatt hat. Eine Loesung legt keine an.
    subexercise_count: int = Field(ge=0)


class AufgabenListe(OracleModel):
    """Die vorhandenen Aufgaben, die juengste zuerst — **Client-Realm**."""

    contract: str = AUFGABENLISTE_CONTRACT
    #: Hoechstens so viele, wie der **aeussere Rahmen** der `config`-Zeile
    #: `exercise_list.max_entries` zulaesst — dieselbe Zahl, nicht eine zweite.
    #: Die Zeile darf verengen; ueber den Rahmen kommt sie nicht.
    exercises: list[AufgabenEintrag] = Field(
        default_factory=list, max_length=MAX_AUFGABENLISTE
    )

    @field_validator("contract")
    @classmethod
    def _pruefe_vertrag(cls, wert: str) -> str:
        if wert != AUFGABENLISTE_CONTRACT:
            raise ValueError(f"contract muss {AUFGABENLISTE_CONTRACT} sein.")
        return wert
