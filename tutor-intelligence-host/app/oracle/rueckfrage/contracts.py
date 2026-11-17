"""Anfrage und Antwort von `POST /reconsult` — **Agent-Realm**.

> **Dies ist der zweite und letzte Antwortkoerper des Hosts, der Loesungsinhalt
> tragen kann.** Der erste ist `GET /get-solution/{subexerciseId}`. Beide liegen
> hinter dem Bearer-Secret, ohne CORS, in einem Router, den kein Browser
> ansprechen kann (Invariante S).

## Die Minimalregel, angewendet — und mit Modul B abgeglichen

Jede Toolantwort landet im Kontext des Gespraechsagenten, und dieser Kontext ist
ein Budget. Die Prueffrage ist deshalb dieselbe wie bei Modul B:

> **Was wuerde der Tutor ohne dieses Feld schlechter machen?**

Vier Felder bestehen sie; die Begruendung steht an jedem einzelnen. **Was Modul B
nicht mitsendet, sendet Modul C auch nicht** — `solutionJson`, `version`,
`solCounter`, `provider`, `model`, `promptVersion`, `contract`. Die Begruendungen
gelten hier wortgleich (`app/oracle/solver/contracts.py`), und wo es doch einen
eigenen Grund gibt, steht er unten.

**`solutionJson` verlaesst den Host auch hier nicht** (Redesign §7). Modul C
*schreibt* die strukturierte Fassung — es ist der zweite Erzeuger von
`solutions.solution_json` — aber es liefert sie so wenig aus wie Modul B.
Niemand konnte zeigen, wofuer der Agent sie braucht.

**`version` und `solCounter` gehen auch hier nicht mit.** Der Gedanke liegt bei
Modul C naeher als bei B, weil hier wirklich eine neue Fassung entsteht — aber
kein Tutorverhalten haengt an ihrer Nummer. Der Agent bekommt **den Text** der
neuen Fassung; welche Nummer sie in der Datenbank traegt, entscheidet der Host,
und beim naechsten `get_solution` bekommt er ohnehin die juengste.

## Drei Zustaende, drei Verhaltensweisen

```text
answered     Antwort liegt bei, evtl. mit neuer Loesung  → unterrichten
no_solution  Es gibt keine Referenzloesung               → erst get_solution, dann erneut fragen
failed       Kein Ergebnis                               → ohne Urteil weitermachen und das sagen
```

Modul B hat vier. Die zwei Unterschiede sind Absicht:

**Kein `pending`.** Modul C laeuft **im** Request; es gibt keinen
Hintergrundlauf, an den ein zweiter Aufruf andocken koennte. Seine Obergrenze
ist die Routengrenze (Vorgabe 180 s) und damit weit unter dem Tool-Fenster.

**Kein `blocked`.** Eine Teilaufgabe mit blockierender Unklarheit hat keine
Loesung — Modul B loest sie ausdruecklich nicht (Redesign §3.1). Sie kommt hier
also als `no_solution` heraus, und der naechste Schritt des Agenten ist
derselbe: `get_solution` fragen. **Dort** steht die Unklarheit im Wortlaut, an
genau einer Stelle. Sie hier zu wiederholen spart dem Tutor einen Aufruf und
kostet eine zweite Stelle, an der eine Unklarheit formuliert wird — die
Prueffrage besteht das nicht.

## Warum HTTP 200 auch bei `no_solution` und `failed` (Regel Z, wie bei B)

Der Statuscode beschreibt den Transport, nicht den fachlichen Zustand. Ein
4xx/5xx gilt bei ElevenLabs als Tool-Fehler und nimmt den Failure-Path — obwohl
die Auskunft korrekt ist. Fuer echte Transportfehler — eine unbekannte Kennung,
ein kaputter Koerper — bleibt der normale Fehlerumschlag; das ist derselbe
Schnitt, den `app/oracle/solver/contracts.py` beschreibt.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field, model_validator

from app.oracle.limits import MAX_MEDIUM_MARKDOWN
from app.oracle.models import LOESUNGSTRAGEND, OpaqueId, OracleModel
from app.storage.inhalte import MAX_SOLUTION_MD

#: Groesse, die die Rueckfrage des Tutors nicht ueberschreiten darf.
#:
#: Ein mittleres Markdownfeld. Die Frage ist eine Frage und kein Dokument; was
#: darueber hinausginge, waere ein Aufgabenblatt im Umweg — und dafuer gibt es
#: Modul A.
MAX_QUERY = MAX_MEDIUM_MARKDOWN

#: Groesse des mitgeschickten Arbeitsstands vom Canvas.
#:
#: Vier mittlere Markdownfelder. Dieselbe Zahl, die der alte
#: `currentCanvasMarkdown` trug: Ein Canvas mit einer halben Seite Rechnung
#: passt hinein, ein Klebeband aus zwanzig Seiten nicht.
MAX_CANVAS_MARKDOWN = MAX_MEDIUM_MARKDOWN * 4

#: Groesse der Antwort an den Tutor.
#:
#: **Bewusst so gross wie die Frage und nicht so gross wie eine Loesung.** Die
#: Antwort wird in ein laufendes Gespraech gelesen; ein Feld in Loesungsgroesse
#: waere die bequeme Art, die Volllloesung ein zweites Mal in den Agentenkontext
#: zu schieben, ohne sie `solutionUpdate` zu nennen.
MAX_ANTWORT_MARKDOWN = MAX_MEDIUM_MARKDOWN

#: **Die loesungstragenden Felder dieses Moduls, ohne Import lesbar** (Auftrag 31 §5).
#:
#: Dieselbe Form und derselbe Grund wie in `app/oracle/solver/contracts.py`: Die
#: Client-Suite laeuft in Node und liest die Vertragsmodule des Hosts als
#: **Text**. Ein Literal traegt die Namen, ein berechneter Ausdruck traege sie
#: nicht.
#:
#: **`response` steht hier nicht**, und das ist eine Entscheidung. Es traegt das
#: Urteil ueber einen Schuelerschritt, nicht die Loesung: Seine Groesse ist
#: `MAX_MEDIUM_MARKDOWN` und ausdruecklich nicht Loesungsgroesse — „ein Feld in
#: Loesungsgroesse waere die bequeme Art, die Volllloesung ein zweites Mal in den
#: Agentenkontext zu schieben, ohne sie `solutionUpdate` zu nennen" (unten am
#: Feld). Wer diese Entscheidung eines Tages umdreht, aendert **beide** Stellen.
LOESUNGSTRAGENDE_FELDER: frozenset[str] = frozenset({"solution_update"})


class Reconsultstand(StrEnum):
    """Was der Host zu dieser Rueckfrage sagen kann."""

    #: Eine Antwort liegt vor. `response` ist gesetzt, `solutionUpdate` womoeglich.
    ANSWERED = "answered"
    #: Zu dieser Teilaufgabe gibt es keine Referenzloesung. Kein Lauf, keine Kosten.
    NO_SOLUTION = "no_solution"
    #: Der Lauf ist gescheitert. Es gibt kein Urteil, auch kein halbes.
    FAILED = "failed"


class Reconsultanfrage(OracleModel):
    """Die Rueckfrage, wie das Webhook-Tool `reconsult_oracle` sie stellt.

    Drei Felder, und keines davon traegt Referenzzustand: `subexercise_md` und
    `solution_md` holt der Dienst aus der Datenbank. Der Aufrufer kann sie damit
    **nicht** ueberschreiben — es gibt schlicht kein Feld dafuer. Das ist
    dieselbe Eigenschaft, die der alte Vertrag hatte, und sie ist der Grund,
    warum ein Urteil nicht auf untergeschobenem Referenzmaterial ergehen kann.

    **Kein `reason`-Aufzaehlungsfeld mehr.** Der alte Vertrag liess den Tutor
    zwischen acht Eskalationsgruenden waehlen; sie steuerten im Host nichts und
    standen im Prompt neben der Frage, die dasselbe schon sagte. Ein Feld, das
    der Agent fuellen muss und das niemand liest, ist Kontextverbrauch auf dem
    Hinweg statt auf dem Rueckweg.

    **Kein `contract`.** Dieselbe bewusste Abweichung von der
    Vertragskonvention wie bei Modul B: Der einzige Aufrufer ist ein von Hand
    konfiguriertes Webhook-Tool.
    """

    #: **Welche** Teilaufgabe. Die Kennung, unter der auch `get_solution` fragt.
    subexercise_id: OpaqueId

    #: Die Rueckfrage im Wortlaut — „Wo brauchst du Hilfe?", „Was soll geaendert
    #: werden?", oder freier Text (Redesign §6).
    query: str = Field(min_length=1, max_length=MAX_QUERY)

    #: Der Arbeitsstand des Lernenden, wie ihn der Client als Canvas-Markdown
    #: fuehrt. Optional: Eine Frage nach einem Beweis braucht ihn nicht, eine
    #: Frage nach „stimmt mein dritter Schritt?" ohne ihn ist unbeantwortbar.
    #:
    #: **Kein Bild, nie.** Es gibt kein Feld dafuer, und mit Modul C ist der
    #: letzte Verbraucher des Canvasbildmodells entfallen (Auftrag 30 §2).
    current_canvas_markdown: str | None = Field(default=None, max_length=MAX_CANVAS_MARKDOWN)


class Reconsultantwort(OracleModel):
    """Die Minimalantwort des Webhook-Tools `reconsult_oracle`."""

    #: **Welche** Teilaufgabe hier beantwortet wird.
    #:
    #: Derselbe Grund wie bei Modul B: Ein Gespraech, das zwischen zwei
    #: Teilaufgaben eines Blattes wechselt, koennte die Antwort der einen der
    #: anderen zuordnen — und der Tutor erklaerte die falsche Aufgabe.
    subexercise_id: OpaqueId

    #: Der Zustand. Ohne ihn koennte der Tutor „es gibt noch keine Loesung"
    #: nicht von „der Lauf ist gescheitert" unterscheiden — und im ersten Fall
    #: fuehrt genau ein naechster Schritt weiter (`get_solution`), im zweiten
    #: nicht.
    status: Reconsultstand

    #: Die Antwort auf die Rueckfrage, fuer den Tutor.
    #:
    #: **Der Grund, warum es diese Route gibt.** Ohne sie bliebe dem Tutor bei
    #: einem Schuelerschritt nur die Musterloesung — und die sagt, wie es geht,
    #: nicht, wo *dieser* Weg stehenbleibt.
    response: str | None = Field(default=None, max_length=MAX_ANTWORT_MARKDOWN)

    #: Die **neue** Musterloesung, vollstaendig, als Markdown — und **nur**, wenn
    #: sich die Loesung tatsaechlich geaendert hat (Redesign §6, §7).
    #:
    #: Ohne sie unterrichtete der Tutor nach einer Korrektur weiter aus der
    #: Fassung, die gerade widerlegt wurde: Er hat die alte im Kontext, und der
    #: naechste `get_solution`-Aufruf kaeme fruehestens beim naechsten Anlass.
    #:
    #: **Vollstaendig und nicht als Unterschied.** Ein Diff muesste der Agent
    #: anwenden, und ein halb angewandter Diff ist eine Musterloesung, die es
    #: nirgends gibt. Was hier steht, ist zeichengleich das, was in
    #: `solutions.solution_md` geschrieben wurde und was `get_solution` von nun
    #: an liefert.
    #:
    #: **Ihr Fehlen ist die Aussage „nichts geaendert".** Es gibt bewusst kein
    #: zweites Feld `solutionChanged`: Zwei Felder fuer eine Tatsache sind zwei
    #: Felder, die sich widersprechen koennen.
    #:
    #: **Markiert** (Auftrag 31 §5): Dieses Feld traegt Loesungsinhalt — und zwar
    #: die vollstaendige, neue Musterloesung.
    solution_update: str | None = Field(
        default=None,
        max_length=MAX_SOLUTION_MD,
        json_schema_extra=LOESUNGSTRAGEND,
    )

    @model_validator(mode="after")
    def _pruefe_invarianten(self) -> Reconsultantwort:
        """Zustand und Inhalt muessen zueinander passen.

        Dieselbe Bauform wie bei Modul B, und aus demselben Grund: Ein `failed`
        mit gefuellter Antwort oder ein `no_solution` mit einer Loesung im
        Koerper waeren Unstimmigkeiten, die der Tutor nicht aufloesen kann. Die
        Zuordnung ist deshalb eine **Bedingung** und keine Absprache im
        Servicecode.
        """
        if self.status is Reconsultstand.ANSWERED and not self.response:
            raise ValueError("answered verlangt eine response.")
        if self.status is not Reconsultstand.ANSWERED and self.response is not None:
            raise ValueError(f"{self.status.value} vertraegt keine response.")
        if self.status is not Reconsultstand.ANSWERED and self.solution_update is not None:
            raise ValueError(
                f"{self.status.value} vertraegt kein solutionUpdate: Ohne Urteil "
                f"gibt es keine geaenderte Loesung."
            )
        return self
