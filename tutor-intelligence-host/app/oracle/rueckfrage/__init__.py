"""**Modul C — Rueckfrage.** Ein Urteil, das die Loesung aendern darf.

```text
subexercises.subexercise_md + solutions.solution_md + Frage
        →  response  [+ neue Zeile in solutions, origin="reconsult"]
```

Es loest das Reconsult-Modul aus Auftrag 21 ab. Der Unterschied ist nicht der
Zuschnitt, sondern die Befugnis: Das alte haengte einen unveraenderlichen
Beratungsturn an eine Sitzung und durfte die Loesung ausdruecklich **nicht**
anfassen. Dieses schreibt sie neu, wenn sie falsch ist (Redesign §6) — und dann
in genau einer Zeile, mit `origin="reconsult"`, in einer Transaktion mit dem
Fassungszaehler.

**Modul C kennt kein Bild.** Kein Import, kein Feld, kein Blockbauer. Mit ihm
ist der letzte Verbraucher des Canvasbildmodells entfallen; der Arbeitsstand des
Lernenden reist als Canvas-**Markdown**, so wie er auch beim Tutor ankommt.

**Modul C kennt Modul A nicht.** Von Modul B kennt es genau eines: die **Form**
einer Loesung, damit beide dieselbe Zeile schreiben und der Tutor nach einer
Korrektur dasselbe Dokument liest wie vorher (`modellausgabe.py`).

**Der Inhalt dieses Moduls verlaesst den Host nur ueber den Agent-Realm.**
`solutionUpdate` ist die Musterloesung; Invariante S verbietet sie im Browser.
"""

from app.oracle.rueckfrage.contracts import (
    MAX_ANTWORT_MARKDOWN,
    MAX_CANVAS_MARKDOWN,
    MAX_QUERY,
    Reconsultanfrage,
    Reconsultantwort,
    Reconsultstand,
)
from app.oracle.rueckfrage.modellausgabe import (
    SCHEMA_NAME,
    GepruefteRueckfrage,
    ReconsultModelOutput,
    pruefe_rueckfrage,
    reconsult_output_schema,
)
from app.oracle.rueckfrage.service import (
    HERKUNFT,
    Rueckfragelauf,
    RueckfrageModul,
)

__all__ = [
    "HERKUNFT",
    "MAX_ANTWORT_MARKDOWN",
    "MAX_CANVAS_MARKDOWN",
    "MAX_QUERY",
    "SCHEMA_NAME",
    "GepruefteRueckfrage",
    "ReconsultModelOutput",
    "Reconsultanfrage",
    "Reconsultantwort",
    "Reconsultstand",
    "RueckfrageModul",
    "Rueckfragelauf",
    "pruefe_rueckfrage",
    "reconsult_output_schema",
]
