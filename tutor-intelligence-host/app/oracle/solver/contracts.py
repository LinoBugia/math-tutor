"""Die Antwort von `GET /get-solution/{subexerciseId}` — **Agent-Realm**.

> **Dies ist der einzige Antwortkoerper des ganzen Hosts, der Loesungsinhalt
> traegt.** Invariante S sagt: `solution_md` erreicht den Browser nie. Diese
> Datei ist die eine Stelle, an der er die HTTP-Grenze ueberschreitet — und sie
> liegt hinter dem Bearer-Secret, ohne CORS, in einem Router, den kein Browser
> ansprechen kann.

## Die Minimalregel, angewendet (Redesign §7, Auftrag 29 §5)

Jede Toolantwort landet im Kontext des Gespraechsagenten, und dieser Kontext ist
ein Budget: Jede unnoetige Zeile darin verdraengt Didaktik. Die Prueffrage lautet
deshalb nicht „koennte das nuetzlich sein", sondern:

> **Was wuerde der Tutor ohne dieses Feld schlechter machen?**

Fuenf Felder bestehen sie, und die Begruendung steht an jedem einzelnen. Was
ausdruecklich **nicht** mitgeht:

**`solution_json`** — die strukturierte Fassung liegt in der Datenbank und dient
dem spaeteren Scheiben-Ausbau. Der Tutor unterrichtet, er rechnet nicht auf der
Struktur (Redesign §3.1, §7).

**`version`, `solCounter`** — kein Tutorverhalten haengt daran. Welche Fassung
gilt, entscheidet der Host; Modul C reicht eine neue Fassung in **seiner**
eigenen Antwort durch (Auftrag 30).

**`provider`, `model`, `promptVersion`** — womit gelaufen wurde, gehoert in
`runs`; dort wird es ausgewertet. Ein Tutor unterrichtet nicht anders, weil ein
anderes Modell geantwortet hat.

**`reason` bei `failed`** — es gibt kein fuenftes Tutorverhalten. `failed` heisst
„keine Referenzloesung, und Warten hilft nicht"; **warum** steht in `runs.error`.

**`contract`** — bewusste Abweichung von der Vertragskonvention des Projekts. Der
einzige Aufrufer ist ein von Hand konfiguriertes Webhook-Tool; es prueft keine
Vertragskennung und koennte auf sie auch nicht reagieren. Sie bestuende die
Prueffrage nicht.

## Vier Zustaende, vier Verhaltensweisen

```text
ready    Loesung liegt bei          → unterrichten
pending  Solve laeuft noch          → hinhalten, nach retryAfterSeconds erneut fragen
blocked  Aufgabe ist nicht lesbar   → den Lernenden nach genau dieser Stelle fragen
failed   kein Ergebnis, kein Warten → ohne Referenzloesung weitermachen
```

Mehr Zustaende gibt es nicht, weil es mehr Verhaltensweisen nicht gibt. Jeder
weitere waere ein Wort, das der Agent lesen, aber nicht befolgen koennte.

## `failed` kostet beim naechsten Mal Geld (Auftrag 29a §6)

**Eine erneute Frage nach einem `failed` startet einen neuen, bezahlten
Providerlauf.** Das ist Absicht — ein Fehlschlag muss wiederholbar sein, sonst
waere eine Teilaufgabe nach einem Netzfehler dauerhaft verloren. Aber es
unterscheidet `failed` von `pending`, wo die Wiederholung an denselben Lauf
andockt und **nichts** kostet.

Fuer den Workflow in ElevenLabs (Auftrag 24) heisst das: Der Failure-Zweig darf
auf `failed` **nicht** automatisch noch einmal fragen. Jeder Umlauf ist ein
bezahlter Lauf mit bis zu zwei Versuchen, bis der Kostendeckel greift (Vorgabe
40 Laeufe je Nutzer und Stunde, also 20 solcher Umlaeufe). Eine Wiederholung
gehoert an eine Entscheidung des Lernenden oder an einen Abstand, nicht in eine
Schleife.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field, model_validator

from app.oracle.models import LOESUNGSTRAGEND, OpaqueId, OracleModel
from app.storage.inhalte import MAX_AMBIGUITY, MAX_SOLUTION_MD

#: Groesse, die das gerenderte `solution_md` nicht ueberschreiten darf.
#:
#: Vier lange Markdownfelder (`MAX_LONG_MARKDOWN * 4`) — grosszuegig genug fuer
#: eine ausfuehrliche Hochschulaufgabe mit Alternativen und Briefing, und
#: trotzdem eine Grenze. Ohne sie koennte eine entgleiste Modellausgabe (30
#: Schritte zu je 20 000 Zeichen sind schemakonform) eine Toolantwort von
#: mehreren hundert Kilobyte erzeugen. Das Tool-Fenster von ElevenLabs waere
#: damit nicht das Problem — der Kontext des Agenten waere es.
#:
#: **Seit Auftrag 29a kommt die Zahl aus `app/storage/inhalte.py`**, also von der
#: Schreibseite. Vorher stand sie nur hier: Die Antwort war gebunden, die Spalte
#: nicht, und ein zu langes `solution_md` in der Datenbank ergab beim Lesen
#: HTTP 500 statt `ready` (Host-Review 29, B-5). Eine Zahl, zwei Leser — dann
#: koennen sie nicht auseinanderlaufen.
MAX_LOESUNG_MARKDOWN = MAX_SOLUTION_MD

#: **Die loesungstragenden Felder dieses Moduls, ohne Import lesbar** (Auftrag 31 §5).
#:
#: Ein Literal und kein berechneter Ausdruck, und das ist der ganze Zweck: Die
#: Client-Suite laeuft in Node und liest die Vertragsmodule des Hosts als
#: **Text** (`math-tutor-poc/scripts/spuren.ts`). Ein `frozenset(markierte_felder(
#: Loesungsantwort))` waere fuer sie eine Zeile ohne Namen darin.
#:
#: Die zweite, maschinelle Form steht am Feld selbst
#: (`Field(json_schema_extra=LOESUNGSTRAGEND)`). Dass beide dasselbe sagen, ist
#: keine Disziplin, sondern eine Gleichheit in
#: `tests/contract/test_loesungstragende_felder.py`: Wer hier eine Zeile
#: vergisst, macht den Host rot — und wer ein Feld mit Loesungsstamm anlegt, ohne
#: es zu markieren, ebenfalls.
#:
#: **Es sind die Feldnamen im Code, nicht die auf der Leitung.** `solution_md`
#: heisst dort `solutionMd`; die Uebersetzung ist `alias_generator=to_camel` in
#: `app/contracts/common.py`, und die Client-Suite leitet sie selbst ab.
LOESUNGSTRAGENDE_FELDER: frozenset[str] = frozenset({"solution_md"})


class Loesungsstand(StrEnum):
    """Was der Host ueber die Loesung dieser Teilaufgabe sagen kann."""

    #: Eine Loesung liegt vor. `solutionMd` ist gesetzt.
    READY = "ready"
    #: Ein Solve laeuft, die Wartegrenze ist erreicht. `retryAfterSeconds` ist gesetzt.
    PENDING = "pending"
    #: Die Aufgabe traegt eine blockierende Unklarheit. `ambiguity` ist gesetzt.
    BLOCKED = "blocked"
    #: Der Solve ist gescheitert. Erneutes Warten hilft nicht.
    FAILED = "failed"


class Loesungsantwort(OracleModel):
    """Die Minimalantwort des Webhook-Tools `get_solution`."""

    #: **Welche** Teilaufgabe hier beantwortet wird.
    #:
    #: Ohne sie koennte ein Gespraech, das zwischen zwei Teilaufgaben eines
    #: Blattes wechselt, die Antwort der einen der anderen zuordnen — besonders
    #: leicht nach einem `pending`, wenn die Antwort erst beim zweiten Anlauf
    #: kommt. Der Tutor wuerde dann die falsche Aufgabe erklaeren.
    subexercise_id: OpaqueId

    #: Der Zustand. Ohne ihn koennte der Tutor eine ausbleibende Loesung nicht
    #: von einer verweigerten unterscheiden und wuerde entweder schweigen oder
    #: raten.
    status: Loesungsstand

    #: Die Musterloesung als Markdown. **Der Grund, warum es diese Route gibt.**
    #: Ohne sie unterrichtet der Tutor ohne Referenz und bestaetigt einen
    #: falschen Rechenweg genauso ueberzeugt wie einen richtigen.
    #:
    #: **Markiert** (Auftrag 31 §5): Dieses Feld traegt Loesungsinhalt. Die
    #: Markierung steht im JSON-Schema und deshalb auch fuer Leser, die den
    #: Feldnamen nicht kennen — heute erkennt die Client-Suite ihn am Wortstamm,
    #: und ein `reference_body` traefe sie nicht mehr.
    solution_md: str | None = Field(
        default=None,
        max_length=MAX_LOESUNG_MARKDOWN,
        json_schema_extra=LOESUNGSTRAGEND,
    )

    #: Nach wie vielen Sekunden ein erneuter Abruf sinnvoll ist.
    #:
    #: Ohne diese Zahl muesste der Agent raten, wie lange er den Lernenden
    #: hinhaelt: zu kurz erzeugt eine Aufrufschleife und Kosten, zu lang eine
    #: Pause, in der ein Gespraech kippt. Sie ist die Zahl, nach der Lino den
    #: Stalling-Zweig konfiguriert (Auftrag 24).
    retry_after_seconds: float | None = Field(default=None, ge=0)

    #: Die blockierende Unklarheit im Wortlaut, den Modul A notiert hat.
    #:
    #: Ohne sie koennte der Tutor nur sagen „irgendetwas ist unklar" — und genau
    #: die eine Rueckfrage nicht stellen, die den Lernenden weiterbringt
    #: („Steht dort x hoch 2 oder x hoch 3?").
    ambiguity: str | None = Field(default=None, max_length=MAX_AMBIGUITY)

    @model_validator(mode="after")
    def _pruefe_invarianten(self) -> Loesungsantwort:
        """Zustand und Inhalt muessen zueinander passen.

        Ein `pending` mit gefuellter Loesung waere die gefaehrlichste Form der
        Unstimmigkeit: Der Tutor wartete weiter, obwohl er die Loesung schon
        haette — oder er laese eine halbe vor. Deshalb ist die Zuordnung hier
        eine **Bedingung** und nicht eine Absprache im Servicecode.
        """
        if self.status is Loesungsstand.READY and self.solution_md is None:
            raise ValueError("ready verlangt solutionMd.")
        if self.status is not Loesungsstand.READY and self.solution_md is not None:
            raise ValueError(f"{self.status.value} vertraegt keine Loesung im Koerper.")
        if self.status is Loesungsstand.PENDING and self.retry_after_seconds is None:
            raise ValueError("pending verlangt retryAfterSeconds.")
        if self.status is not Loesungsstand.PENDING and self.retry_after_seconds is not None:
            raise ValueError("retryAfterSeconds gilt nur fuer pending.")
        if self.status is Loesungsstand.BLOCKED and not self.ambiguity:
            raise ValueError("blocked verlangt die Unklarheit im Wortlaut.")
        if self.status is not Loesungsstand.BLOCKED and self.ambiguity is not None:
            raise ValueError("ambiguity gilt nur fuer blocked.")
        return self
