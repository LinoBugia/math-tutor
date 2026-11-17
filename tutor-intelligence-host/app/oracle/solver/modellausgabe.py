"""Ausgabeschema von Modul B und die Pruefung, die es erzwingt (Auftrag 29 §3).

## Zwei Stufen, und warum es zwei sind

`LoesungModelOutput` ist, was das Modell liefern **darf**: fachliche Felder,
sonst nichts. `Teilloesung` ist, was davon uebrig bleibt, nachdem die
Laengengrenzen aus `app/oracle/limits.py` gegriffen haben.

Die zweite Stufe ist keine Doppelung. Das JSON-Schema fuer Structured Outputs
traegt Typen, Enums und Pflichtfelder — **keine** Laengen- und Mengengrenzen
(`app/oracle/model_output.py`). Ein Modell, das 900 Schritte oder ein
4-MB-Markdownfeld liefert, ist schema-valide und trotzdem unbrauchbar: Die
gerenderte Loesung landet als Toolantwort im Kontext des Gespraechsagenten, und
dort ist Platz eine harte Ressource. Die Grenze macht daraus einen sauberen
Wiederholgrund statt einer Antwort, die niemand mehr verarbeiten kann.

## Was gegenueber dem alten Modul B entfaellt

**Die Zielkennungen.** Das alte Schema montierte `exerciseId` und `subtaskId` in
das Ergebnis; adressiert wird jetzt ueber die `subexercise_id` der Route, und die
gehoert dem Dienst.

**Die Ambiguitaetsindizes.** Sie zeigten in eine Liste von Unsicherheiten, die
das Manifest mitreichte. Nach Redesign §3.1 traegt die Teilaufgabe **ein** Feld
`ambiguity`, und ist es gefuellt, wird gar nicht erst geloest — es gibt dann
nichts, worauf ein Index zeigen koennte.

**Die Schrittabhaengigkeiten.** `dependsOnStepIndexes` baute einen gerichteten
Graphen ueber den Schritten. Er hat nie eine Ausgabe verbessert: Gerendert wurde
die Liste ohnehin in ihrer Reihenfolge, und der Tutor liest sie so. Was bleibt,
ist die Reihenfolge selbst.

## Was hinzukommt

**`symbol_classes`.** Modul B **ergaenzt** die Palette, es ersetzt sie nicht
(`FEATURE-MATH-SYMBOLS.md` §4): Modul A schaetzt sie aus der Aufgabenstellung,
Modul B verfeinert sie am Loesungsweg. Erfundene Kennungen werden verworfen und
im Transkript vermerkt — dieselbe Behandlung wie bei Modul A.

**Anders als bei Modul A ist die Anzahl hier keine Bedingung.** A entscheidet die
Palette; eine falsche Anzahl heisst dort, dass das Modell geraten hat. B
ergaenzt nur — eine leere Liste ist die voellig richtige Aussage „der Loesungsweg
braucht nichts, was die Aufgabe nicht schon nannte".
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Any

from pydantic import Field, model_validator

from app.oracle.limits import (
    MAX_ALTERNATIVE_APPROACHES,
    MAX_BRIEFING_ITEMS,
    MAX_COMMON_MISTAKES,
    MAX_LONG_MARKDOWN,
    MAX_SOLUTION_STEPS,
)
from app.oracle.model_output import (
    ModelOutput,
    OracleOutputError,
    structured_output_schema,
)
from app.oracle.models import MediumMarkdown, OpaqueId, OracleModel, ShortText

#: Schemaname des Laufs. Er entscheidet in `provider_runner.py`, welches Modul
#: in der `runs`-Zeile steht.
SCHEMA_NAME = "oracle_teilaufgabenloesung"

#: Obergrenze der Klassenliste, die Modul B **je Lauf** ergaenzen darf.
#:
#: Die Palette eines Lernenden bleibt eine Palette und wird keine Liste aller
#: Symbole. Until order 49 the answer to the browser carried the same number;
#: since then that one is the frame of the column
#: (`app/storage/inhalte.MAX_SUBEXERCISE_CLASSES`), and this one stays what it
#: always bounded: what one model run may add.
MAX_SYMBOLKLASSEN = 8

#: Langes Markdownfeld fuer Herleitungen und Verifikationsdetails.
LongMarkdown = Annotated[str, Field(min_length=1, max_length=MAX_LONG_MARKDOWN)]


# --- Die Verifikation: Methode und Ergebnis ------------------------------------
#
# **Seit Auftrag 30 stehen sie hier.** Bis dahin lagen sie in
# `app/oracle/solution.py`, zusammen mit `ActiveExerciseResult` — dem
# Loesungsschema des alten Pfads. Das ist mit Modul C entfallen; die beiden
# Aufzaehlungen sind geblieben, weil sie **die** fachliche Zusage von Modul B
# tragen: Jede Loesung fuehrt eine Nachpruefung, und sie darf ehrlich scheitern.
#
# Sie sind damit dort, wo sie hingehoeren — bei dem Modul, dessen Ausgabe sie
# beschreiben. Modul C benutzt sie ueber `Teilloesung`, weil eine Revision
# dieselbe Form hat wie das, was sie ersetzt; einen zweiten Satz Werte gibt es
# nicht.


class VerificationMethod(StrEnum):
    """Wie unabhaengig nachgeprueft wurde (Auftrag 29 §3)."""

    SUBSTITUTION = "substitution"
    INDEPENDENT_DERIVATION = "independent_derivation"
    PROOF_CHECK = "proof_check"
    NUMERICAL_CHECK = "numerical_check"
    LOGICAL_CHECK = "logical_check"
    NOT_APPLICABLE = "not_applicable"


class VerificationResult(StrEnum):
    """Ergebnis der Nachpruefung. Es gibt bewusst kein `failed`.

    Eine gescheiterte Pruefung ist kein Ergebnis, das ausgeliefert wird: Der
    Prompt verlangt, die Loesung dann zu korrigieren oder sie gar nicht erst als
    fertig zu melden.
    """

    PASSED = "passed"
    INCONCLUSIVE = "inconclusive"
    NOT_APPLICABLE = "not_applicable"


# --- Stufe 1: was das Modell liefern darf ---------------------------------------


class ModellSchritt(ModelOutput):
    """Ein Schritt der Herleitung."""

    title: str
    derivation_markdown: str
    justification_markdown: str


class ModellVerifikation(ModelOutput):
    """Die unabhaengige Nachpruefung. Pflicht, und sie darf ehrlich scheitern."""

    method: VerificationMethod
    result: VerificationResult
    details_markdown: str


class ModellAlternative(ModelOutput):
    """Ein fachlich eigenstaendiger anderer Weg."""

    title: str
    outline_markdown: str
    tradeoffs_markdown: str


class ModellFehler(ModelOutput):
    """Ein typischer Fehler samt Diagnosehinweis."""

    mistake_markdown: str
    why_it_fails_markdown: str
    diagnostic_hint_markdown: str


class ModellBriefing(ModelOutput):
    """Beratung fuer den Tutor, keine fertige Schuelerantwort."""

    learning_objective_markdown: str
    recommended_scaffolding: list[str]
    questions_to_ask: list[str]
    do_not_reveal_immediately: list[str]


class LoesungModelOutput(ModelOutput):
    """Vollstaendige Modellausgabe von **Modul B**.

    Kein Feld fuer eine Kennung, keines fuer einen Vertragsstring, keines fuer
    Provider oder Promptfassung: Alles, was der Dienst besitzt, fehlt hier
    absichtlich. Ein Modell, das eine Sitzung oder eine Vertragsversion
    behaupten wollte, koennte es nicht.
    """

    final_answer_markdown: str
    solution_steps: list[ModellSchritt]
    alternative_approaches: list[ModellAlternative]
    verification: ModellVerifikation
    topics: list[str]
    prerequisites: list[str]
    common_mistakes: list[ModellFehler]
    tutor_briefing: ModellBriefing
    symbol_classes: list[str]


def loesung_output_schema() -> dict[str, Any]:
    """Schema von Modul B fuer Structured Outputs."""
    return structured_output_schema(LoesungModelOutput)


# --- Stufe 2: was davon uebrig bleibt -------------------------------------------


class Schritt(OracleModel):
    """Ein Herleitungsschritt innerhalb der Laengengrenzen."""

    title: ShortText
    derivation_markdown: LongMarkdown
    justification_markdown: MediumMarkdown


class Verifikation(OracleModel):
    """Die Nachpruefung — Methode und Ergebnis muessen zueinander passen."""

    method: VerificationMethod
    result: VerificationResult
    details_markdown: LongMarkdown

    @model_validator(mode="after")
    def _pruefe_methode(self) -> Verifikation:
        """`passed` mit der Methode `not_applicable` waere die bequemste Luege.

        Eine bestandene Pruefung, die nie stattgefunden hat, ist schlimmer als
        eine ausgebliebene: Der Tutor vertritt sie gegenueber einem Lernenden.
        """
        if (
            self.result is VerificationResult.PASSED
            and self.method is VerificationMethod.NOT_APPLICABLE
        ):
            raise ValueError("passed verlangt eine tatsaechlich durchgefuehrte Methode.")
        if (
            self.result is VerificationResult.NOT_APPLICABLE
            and self.method is not VerificationMethod.NOT_APPLICABLE
        ):
            raise ValueError("not_applicable verlangt method='not_applicable'.")
        return self


class Alternative(OracleModel):
    """Ein anderer Weg innerhalb der Laengengrenzen."""

    title: ShortText
    outline_markdown: MediumMarkdown
    tradeoffs_markdown: MediumMarkdown


class Fehlerbild(OracleModel):
    """Ein typischer Fehler innerhalb der Laengengrenzen."""

    mistake_markdown: MediumMarkdown
    why_it_fails_markdown: MediumMarkdown
    diagnostic_hint_markdown: MediumMarkdown


class Briefing(OracleModel):
    """Das Tutorbriefing innerhalb der Mengengrenzen."""

    learning_objective_markdown: MediumMarkdown
    recommended_scaffolding: list[MediumMarkdown] = Field(
        default_factory=list, max_length=MAX_BRIEFING_ITEMS
    )
    questions_to_ask: list[MediumMarkdown] = Field(
        default_factory=list, max_length=MAX_BRIEFING_ITEMS
    )
    do_not_reveal_immediately: list[MediumMarkdown] = Field(
        default_factory=list, max_length=MAX_BRIEFING_ITEMS
    )


class Teilloesung(OracleModel):
    """Die gepruefte Loesung **einer** Teilaufgabe.

    Sie ist das, was als `solution_json` in der Datenbank landet, und die Quelle
    des gerenderten `solution_md`. Sie verlaesst den Host **nicht** in dieser
    Form (Redesign §7): Der Agent bekommt Markdown, weil er unterrichtet und
    nicht rechnet.
    """

    final_answer_markdown: MediumMarkdown
    solution_steps: list[Schritt] = Field(max_length=MAX_SOLUTION_STEPS)
    alternative_approaches: list[Alternative] = Field(
        default_factory=list, max_length=MAX_ALTERNATIVE_APPROACHES
    )
    verification: Verifikation
    topics: list[ShortText] = Field(default_factory=list, max_length=MAX_BRIEFING_ITEMS)
    prerequisites: list[ShortText] = Field(default_factory=list, max_length=MAX_BRIEFING_ITEMS)
    common_mistakes: list[Fehlerbild] = Field(
        default_factory=list, max_length=MAX_COMMON_MISTAKES
    )
    tutor_briefing: Briefing
    symbol_classes: list[OpaqueId] = Field(default_factory=list, max_length=MAX_SYMBOLKLASSEN)


@dataclass(frozen=True)
class Pruefergebnis:
    """Was die Pruefung uebrig laesst und was sie dabei bemerkt hat."""

    loesung: Teilloesung
    #: Zeilen fuer `runs.notes`. Leer heisst: nichts zu vermerken.
    notizen: tuple[str, ...]


def pruefe_ausgabe(
    ausgabe: LoesungModelOutput, *, bekannte_klassen: frozenset[str]
) -> Pruefergebnis:
    """Verwirft erfundene Klassen, erzwingt die Grenzen, meldet beides.

    `OracleOutputError` und `ValidationError` sind beide **Wiederholgruende**
    (`provider_runner.py`): Ein zweiter Lauf auf derselben Teilaufgabe kann eine
    brauchbare Ausgabe liefern, und der erste ist ohnehin bezahlt.

    Eine Loesung **ohne einen einzigen Schritt** ist keine. Sie wird abgewiesen
    und nicht durchgereicht — ein Endergebnis ohne Weg ist genau das, was ein
    Tutor einem Lernenden nicht zeigen soll.
    """
    if not ausgabe.solution_steps:
        raise OracleOutputError("kein_loesungsschritt")

    notizen: list[str] = []
    gesehen: list[str] = []
    for klasse in ausgabe.symbol_classes:
        if klasse in bekannte_klassen:
            if klasse not in gesehen:
                gesehen.append(klasse)
        else:
            # Kein Fehler, kein Durchreichen: verworfen und benannt. Die Kennung
            # stammt vom Modell und nicht vom Blatt — sie ist Ausgabe des Hosts
            # an sich selbst und darf deshalb zitiert werden.
            notizen.append(f"symbolklasse {klasse!r} verworfen (nicht im Bestand)")

    daten = ausgabe.model_dump(by_alias=False)
    daten["symbol_classes"] = gesehen[:MAX_SYMBOLKLASSEN]
    if len(gesehen) > MAX_SYMBOLKLASSEN:
        notizen.append(
            f"symbolklassen gekuerzt: {len(gesehen)} geliefert, {MAX_SYMBOLKLASSEN} uebernommen"
        )
    return Pruefergebnis(loesung=Teilloesung.model_validate(daten), notizen=tuple(notizen))
