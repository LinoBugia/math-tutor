"""Module B's view of the answer of `GET /get-solution/{subexerciseId}`.

The contract itself — `Loesungsstand`, `Loesungsantwort` and the literal
`LOESUNGSTRAGENDE_FELDER` — lives in `app/oracle/read_solution.py`, next to the
read path, because it stays when module B goes. The two names are offered here
as well, so that module B and its tests keep their imports until the cut. No
module under `app/` outside this package takes them from here.

What stays here is module B's own bound for the Markdown it renders.
"""

from __future__ import annotations

from app.oracle.read_solution import Loesungsantwort, Loesungsstand
from app.storage.inhalte import MAX_SOLUTION_MD

__all__ = ["MAX_LOESUNG_MARKDOWN", "Loesungsantwort", "Loesungsstand"]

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
