"""Basismodell und wiederverwendete Feldtypen des Oracle.

Diese Datei legt fest, worauf alle Fachmodelle aufbauen.

**`OracleModel`.** Eigene Basis mit `extra="forbid"`: Ein unbekanntes Feld im
Oracle kommt entweder aus einer Vertragsabweichung oder aus einem Modell, das
sich etwas ausgedacht hat. Beides soll auffallen und nicht stillschweigend
verschwinden.

**Untrusted data.** Jedes Feld hier traegt Material vom Blatt. Nichts davon ist
eine Anweisung. Die Modelle validieren Form und Groesse — die inhaltliche
Vertrauensgrenze zieht `app/oracle/user_content.py`, indem Quellinhalt niemals
in den Systemprompt interpoliert, sondern als getrennter, ausdruecklich
markierter Userblock uebergeben wird.

## Was Auftrag 28 hier entfernt hat

Der gesamte Eingabevertrag von Modul A: `OracleInput`, `CanvasImage` als
Pflichtfeld einer Eingabe, `OracleScene`, `SceneElement`, `BoundingBox`,
`ExerciseSelection` und die Vertragskennung `ai-math-tutor-oracle-input@v1`.
Modul A nimmt seit Redesign §4 eine **Datei** entgegen; es gibt keinen Vertrag
mehr, in dem ein Canvasbild oder eine strukturierte Szene stuende.

## Was Auftrag 30 hier entfernt hat

**`CanvasImage` und `CanvasMediaType`.** Sie standen noch fuer genau einen
Verbraucher da: das optionale Bild eines Reconsultationsturns. Redesign §6 nimmt
Modul C das Bild — sein Kontext ist `solution_md` + `subexercise_md` + Frage,
optional Canvas-**Markdown**. Damit hatte das Modell keinen Leser mehr. Kein
Modul dieses Hosts nimmt noch ein Bild entgegen ausser Modul A, und dort ist es
die hochgeladene Datei selbst.

**`LearnerContext`.** Optionaler didaktischer Kontext aus der Welle-B-Spec. Sein
einziger Leser war ein Feld im Payload-Repository des Sitzungsmodells; kein
Prompt und kein Lauf hat ihn je gesehen. Er faellt mit dem Repository. Die
Produktsprache haengt nicht an ihm: Sie steht in den Prompts und in den
Symbol-Stammdaten (Auftrag 36).
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.oracle.limits import (
    MAX_ID_LENGTH,
    MAX_MEDIUM_MARKDOWN,
    MAX_SHORT_TEXT,
)


class OracleModel(BaseModel):
    """Basis aller öffentlichen Oracle-Fachmodelle.

    camelCase auf der Leitung, snake_case im Code, keine unbekannten Felder.
    `populate_by_name=True` erlaubt beiden Schreibweisen den Zugriff im Test.
    """

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


# --- Die Markierung der loesungstragenden Felder (Auftrag 31 §5) ----------------

#: Der Schluessel, unter dem ein Feld sich als **loesungstragend** ausweist.
#:
#: Eine Zeichenkette an genau einer Stelle: Zwei Schreibweisen desselben
#: Schluessels waeren zwei Markierungen, von denen eine Wache nur eine faende.
LOESUNGSTRAGEND_SCHLUESSEL = "loesungstragend"

#: **Die Markierung selbst.** An `Field(json_schema_extra=LOESUNGSTRAGEND)`.
#:
#: ## Wogegen sie steht
#:
#: Die Client-Suite prueft seit Auftrag 32c, dass ihre Spurenliste noch
#: beschreibt, wonach im Bundle zu suchen ist. Sie erkennt ein loesungstragendes
#: Feld heute am **Wortstamm** (`solution`/`loesung`). Hiesse ein Feld eines
#: Tages `reference_body`, traefe ihre Deckungspruefung es nicht — die Luecke
#: steht in `ABNAHME-32c-2026-09-08.md` §6, und schliessen kann sie nur der Host,
#: weil nur er weiss, welches seiner Felder Loesungsinhalt traegt.
#:
#: ## Zwei Formen, eine Wahrheit
#:
#: 1. **Hier, am Feld.** `json_schema_extra` steht im JSON-Schema des Modells und
#:    ist damit maschinenlesbar fuer jeden, der Python importieren kann.
#: 2. **Als Modulkonstante** `LOESUNGSTRAGENDE_FELDER` in jedem Vertragsmodul des
#:    Agent-Realms. Sie ist die Form, die **ohne Import** lesbar ist: Die
#:    Client-Suite laeuft in Node und liest Python als Text.
#:
#: Dass beide dasselbe sagen, haelt
#: `tests/contract/test_loesungstragende_felder.py` als Gleichheit fest — und
#: dazu die Vollstaendigkeit: Ein neues Feld mit Loesungsstamm **ohne**
#: Markierung macht den Host rot. Ohne diese Richtung waere die Markierung eine
#: Liste, die veralten kann — genau die Fehlerklasse, gegen die sie antritt.
#:
#: Der Typ ist `dict[str, Any]` und nicht `dict[str, bool]`: `json_schema_extra`
#: erwartet Pydantics `JsonDict`, und `dict` ist invariant im Wertetyp.
LOESUNGSTRAGEND: dict[str, Any] = {LOESUNGSTRAGEND_SCHLUESSEL: True}


#: **Markierte Felder, deren Name den Loesungsstamm nicht traegt — mit Grund.**
#:
#: Heute leer, und das ist die Aussage. Die Liste ist die Umkehr, die Auftrag 31a
#: §6 verlangt (Host-Review 31, B-8):
#:
#: > Jedes markierte Feld traegt den Loesungsstamm — **es sei denn**, es steht
#: > hier.
#:
#: ## Warum die Markierung sonst nur in **eine** Richtung bindet
#:
#: Ein Feld mit Loesungsstamm **ohne** Markierung faellt auf; dafuer steht
#: `test_jedes_feld_mit_loesungsstamm_ist_markiert`. Eine Markierung an einem
#: Feld **ohne** Loesungsinhalt fiel bis 31a nur auf, weil ein Test mit einem
#: anderen Zweck (`test_die_prosa_der_datei_faellt_nicht_ins_ergebnis`) zufaellig
#: ein Literal trug. Wer diese eine Zeile nachzieht, hat eine Markierung, die
#: nichts mehr bedeutet — und der Client, der genau ihr folgen soll, sucht dann
#: nach einem Feld ohne Loesungsinhalt und uebersieht das mit.
#:
#: ## Die Bauform ist die von `AGENT_REALM_AUSNAHMEN`
#:
#: Schluessel ist `Modell.feld`, Wert der Grund. Ein Eintrag ohne Grund ist
#: keine Entscheidung, sondern eine Zeile; ein Eintrag auf ein Feld, das es nicht
#: gibt, ist eine tote Zeile. Beides macht
#: `tests/contract/test_loesungstragende_felder.py` rot, und dieselbe Datei haelt
#: eine **Obergrenze** dagegen: Eine Ausnahmeliste, die waechst, ist die naechste
#: Verkleidung desselben Fehlers.
MARKIERUNG_OHNE_STAMM: dict[str, str] = {}


def ist_loesungstragend(feld: object) -> bool:
    """Ob ein `FieldInfo` die Markierung traegt.

    Als Funktion und nicht als Vergleich an jeder Fundstelle: Die Frage „traegt
    dieses Feld die Markierung" soll genau eine Antwort haben, auch wenn
    `json_schema_extra` eines Tages mehr als einen Schluessel fuehrt.
    """
    zusatz = getattr(feld, "json_schema_extra", None)
    return isinstance(zusatz, dict) and bool(zusatz.get(LOESUNGSTRAGEND_SCHLUESSEL))


def markierte_felder(modell: type[BaseModel]) -> frozenset[str]:
    """Die Feldnamen eines Modells, die als loesungstragend markiert sind."""
    return frozenset(
        name for name, feld in modell.model_fields.items() if ist_loesungstragend(feld)
    )


# --- Wiederverwendete Feldtypen -------------------------------------------------

#: Opake Kennung. Nicht leer, begrenzt, ohne ableitbare Bedeutung.
OpaqueId = Annotated[str, Field(min_length=1, max_length=MAX_ID_LENGTH)]

#: Kurzer Freitext (Titel, Thema, Label).
ShortText = Annotated[str, Field(min_length=1, max_length=MAX_SHORT_TEXT)]

#: Markdownfeld mittlerer Länge. Leerer Text ist ein Fehler, kein Nullwert —
#: dafür gibt es an den Stellen, wo Abwesenheit erlaubt ist, ausdrücklich `None`.
MediumMarkdown = Annotated[str, Field(min_length=1, max_length=MAX_MEDIUM_MARKDOWN)]
