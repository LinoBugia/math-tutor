"""**Modul A — Aufgabe.** Blatt lesen, nicht loesen (Redesign §4).

```text
Datei (Bild oder PDF)  →  exercises + subexercises
```

Es loest Auftrag 21s `app/oracle/exercise/` ab. Der Unterschied ist nicht der
Zuschnitt, sondern der Eingang und der Ausgang: herein kommt eine **Datei**
statt eines Canvasbilds mit strukturierter Szene, hinaus gehen **Zeilen in der
Datenbank** statt eines Manifests mit einem aktiven Ziel.
"""

from app.oracle.aufgabe.contracts import (
    AUFGABE_CONTRACT,
    AUFGABENLISTE_CONTRACT,
    AufgabeAnsicht,
    AufgabenEintrag,
    AufgabenListe,
    TeilaufgabeAnsicht,
)
from app.oracle.aufgabe.datei import DateiAbgewiesenError, Dateigrenzen, Quelldatei
from app.oracle.aufgabe.service import Aufgabenlauf, AufgabenModul

__all__ = [
    "AUFGABENLISTE_CONTRACT",
    "AUFGABE_CONTRACT",
    "AufgabeAnsicht",
    "AufgabenEintrag",
    "AufgabenListe",
    "AufgabenModul",
    "Aufgabenlauf",
    "DateiAbgewiesenError",
    "Dateigrenzen",
    "Quelldatei",
    "TeilaufgabeAnsicht",
]
