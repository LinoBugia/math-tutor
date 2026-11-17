"""`solution_md` — das Rendering der gepruefte Loesung (Auftrag 29 §5).

## Warum das Markdown hier entsteht und nicht im Modell

`solution_md` ist ein **Rendering einer validierten Struktur**, keine freie
Modellausgabe. Ein Modell, das direkt „das Dokument fuer den Tutor" schriebe,
umginge jede Pruefung dieses Pakets: Laengengrenzen, Pflichtverifikation,
Mengengrenzen. Der Umweg ueber die Struktur ist der Grund, warum man dem Inhalt
trauen kann.

Diese Funktion ist rein: kein Zufall, keine Uhr, kein Zustand. Dieselbe Struktur
ergibt zeichengleiches Markdown — zwei Laeufe sind damit vergleichbar, und
`solution_json` und `solution_md` derselben Zeile sagen dasselbe.

## Warum englisch

**Produktsprache ist Englisch** (Entscheidung S-3, Auftrag 36). Der B-Prompt ist
englisch, das Modell schreibt englisch, und der Gespraechsagent unterrichtet
englisch. Deutsche Ueberschriften ueber englischem Inhalt waeren ein Sprachbruch
mitten in einem Dokument, das ein Tutor vorliest. Entwicklungssprache bleibt
Deutsch — dieser Docstring ist der Beleg.

## Dieses Dokument verlaesst den Host ausschliesslich ueber den Agent-Realm

Es ist die Musterloesung. Invariante S verbietet sie im Browser; sie geht
server-zu-server an das Webhook-Tool `get_solution` und sonst nirgendwohin.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.oracle.solver.modellausgabe import Teilloesung


def render_loesung_markdown(loesung: Teilloesung) -> str:
    """Setzt `solution_md` aus der validierten Teilloesung zusammen.

    Die Reihenfolge der Abschnitte ist die Reihenfolge, in der ein Tutor sie
    braucht: erst das Ergebnis (er muss wissen, wohin es geht), dann der Weg,
    dann die Nachpruefung, dann alles, was das Gespraech traegt.

    **Keine Kennung im Dokument.** Weder Teilaufgaben- noch Loesungskennung: Der
    Tutor liest dieses Dokument, er adressiert damit nichts. Eine Kennung darin
    waere ein Feld, das nur der Vollstaendigkeit dient — und Vollstaendigkeit ist
    hier kein Wert, sondern Kontextverbrauch (Redesign §7).
    """
    zeilen: list[str] = [
        "## Final answer",
        "",
        loesung.final_answer_markdown.strip(),
        "",
        "## Derivation",
    ]

    for nummer, schritt in enumerate(loesung.solution_steps, start=1):
        zeilen += [
            "",
            f"### Step {nummer} — {schritt.title.strip()}",
            "",
            schritt.derivation_markdown.strip(),
            "",
            f"*Why this is allowed:* {schritt.justification_markdown.strip()}",
        ]

    zeilen += [
        "",
        "## Verification",
        "",
        f"Method `{loesung.verification.method.value}`, "
        f"result `{loesung.verification.result.value}`.",
        "",
        loesung.verification.details_markdown.strip(),
    ]

    if loesung.alternative_approaches:
        zeilen += ["", "## Alternative approaches"]
        for weg in loesung.alternative_approaches:
            zeilen += [
                "",
                f"### {weg.title.strip()}",
                "",
                weg.outline_markdown.strip(),
                "",
                f"*Trade-offs:* {weg.tradeoffs_markdown.strip()}",
            ]

    if loesung.common_mistakes:
        zeilen += ["", "## Common mistakes"]
        for nummer, fehler in enumerate(loesung.common_mistakes, start=1):
            zeilen += [
                "",
                f"{nummer}. {fehler.mistake_markdown.strip()}",
                f"   - Why it fails: {fehler.why_it_fails_markdown.strip()}",
                f"   - Diagnostic hint: {fehler.diagnostic_hint_markdown.strip()}",
            ]

    zeilen += [
        "",
        "## Tutor briefing",
        "",
        f"*Learning objective:* {loesung.tutor_briefing.learning_objective_markdown.strip()}",
    ]
    zeilen += _liste("Scaffolding", loesung.tutor_briefing.recommended_scaffolding)
    zeilen += _liste("Questions to ask", loesung.tutor_briefing.questions_to_ask)
    zeilen += _liste("Do not reveal immediately", loesung.tutor_briefing.do_not_reveal_immediately)

    if loesung.topics or loesung.prerequisites:
        zeilen += ["", "## Context"]
        if loesung.topics:
            zeilen += ["", f"*Topics:* {', '.join(loesung.topics)}"]
        if loesung.prerequisites:
            zeilen += ["", f"*Prerequisites:* {', '.join(loesung.prerequisites)}"]

    return "\n".join(zeilen) + "\n"


def _liste(titel: str, eintraege: Sequence[str]) -> list[str]:
    """Ein Briefingblock — oder gar nichts.

    Eine leere Ueberschrift waere eine Zeile, die dem Tutor sagt, dass hier
    nichts steht. Sie faellt weg.
    """
    if not eintraege:
        return []
    return ["", f"*{titel}:*", "", *[f"- {eintrag.strip()}" for eintrag in eintraege]]
