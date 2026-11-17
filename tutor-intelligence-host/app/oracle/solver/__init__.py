"""**Modul B — Solver.** Eine Teilaufgabe loesen, ohne das Blatt gesehen zu haben.

```text
subexercises.subexercise_md  →  solutions (solution_md + solution_json)
```

Es loest den Solver aus Auftrag 21 ab. Der Unterschied ist nicht der Zuschnitt,
sondern der Eingang und der Ausgang: herein kommt **eine Teilaufgabe aus der
Datenbank** statt eines Aufgabendokuments mit Zielkennung und Unsicherheitsliste,
hinaus geht **eine Zeile in `solutions`** statt eines Satzes im Prozessspeicher.

**Modul B kennt kein Bild.** Kein Import, kein Feld, kein Pfad, ueber den ein
Bild hierher gelangt: `build_solver_blocks` nimmt einen Text entgegen und erzeugt
keinen Bildblock, und keine Datei dieses Pakets nennt eine der einschlaegigen
Groessen. Das ist die Eigenschaft, die B billig und ohne Vision wiederholbar
macht — sie ist geprueft, nicht zugesagt
(`tests/contract/test_module_boundaries.py`).

**Modul B kennt Modul A nicht.** Die beiden sprechen ausschliesslich ueber die
`subexercise_id` in der Datenbank.

**Der Inhalt dieses Moduls verlaesst den Host nur ueber den Agent-Realm.**
`solution_md` ist die Musterloesung; Invariante S verbietet sie im Browser.
"""

from app.oracle.solver.contracts import (
    MAX_LOESUNG_MARKDOWN,
    Loesungsantwort,
    Loesungsstand,
)
from app.oracle.solver.markdown import render_loesung_markdown
from app.oracle.solver.modellausgabe import (
    SCHEMA_NAME,
    LoesungModelOutput,
    Teilloesung,
    loesung_output_schema,
    pruefe_ausgabe,
)
from app.oracle.solver.service import LoesungsModul, Solveausgang

__all__ = [
    "MAX_LOESUNG_MARKDOWN",
    "SCHEMA_NAME",
    "LoesungModelOutput",
    "LoesungsModul",
    "Loesungsantwort",
    "Loesungsstand",
    "Solveausgang",
    "Teilloesung",
    "loesung_output_schema",
    "pruefe_ausgabe",
    "render_loesung_markdown",
]
