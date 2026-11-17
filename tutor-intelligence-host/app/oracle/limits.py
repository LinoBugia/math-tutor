"""Mengen-, Längen- und Größengrenzen des Oracle-Moduls (ORACLE-V1-SPEC §9).

Bewusst modul-eigen und nicht in `app/core/config.py`: Die Werte sind fachliche
Eigenschaften des Oracle-Vertrags, keine Betriebsparameter des Hosts. Sie hier zu
halten heißt, dass Welle B sie ohne Änderung an einer gesperrten Datei begründen
und nachziehen kann.

**Warum überhaupt Obergrenzen.** Ohne sie kann eine einzige Modellausgabe
unbeschränkt wachsen — 900 Lösungsschritte, ein 4-MB-Markdownfeld — und der Host
gäbe das ungeprüft an den Client weiter. Eine Grenze macht aus einem
Ausreißerergebnis einen sauberen Validierungsfehler statt einer Antwort, die
niemand mehr verarbeiten kann.

**Was Auftrag 30 hier entfernt hat.** `MAX_CANVAS_IMAGE_BYTES` (mit
`CanvasImage`), `MAX_RECONSULT_TURNS`, `MAX_CORRECTIONS`, `MAX_AMBIGUITIES`,
`MAX_CANDIDATE_INTERPRETATIONS`, `MAX_SOURCE_REGION_IDS` (mit dem alten
Reconsult-Vertrag), `MAX_EXERCISES`, `MAX_SUBTASKS_PER_EXERCISE` (mit dem
Manifest) und `MAX_SCENE_ELEMENTS` (mit der Canvas-Szene, schon seit Auftrag 28
ohne Leser). Eine Grenze ohne Feld, das sie begrenzt, ist eine Zahl, die
aussieht wie eine Zusage.

**Herkunft der Zeichenlimits.** Die Mengengrenzen sind aus der Spezifikation
übernommen. Die Zeichenlimits sind an den Fixtures unter `tests/oracle/fixtures/`
kalibriert: das längste dort vorkommende `derivationMarkdown` misst rund 400
Zeichen, das längste `statementMarkdown` rund 300. Die Grenzen liegen etwa eine
Größenordnung darüber — hoch genug, dass eine ausführliche Hochschulaufgabe
hineinpasst, niedrig genug, dass ein entgleistes Modell auffällt.
"""

from __future__ import annotations

# --- Mengen (ORACLE-V1-SPEC §9) -------------------------------------------------

#: Schritte je Lösung.
MAX_SOLUTION_STEPS = 30

#: Alternative Lösungswege. Drei ist eine fachliche Grenze, keine technische:
#: darüber hinaus entstehen erfahrungsgemäß kosmetische Varianten.
MAX_ALTERNATIVE_APPROACHES = 3

#: Typische Fehler je Lösung.
MAX_COMMON_MISTAKES = 8

#: Einträge in den Listenfeldern des Tutorbriefings und in `topics`/`prerequisites`.
MAX_BRIEFING_ITEMS = 12


# --- Zeichenlängen --------------------------------------------------------------

#: Kurze Freitextfelder: Titel, Themen, Voraussetzungen, Labels.
MAX_SHORT_TEXT = 200

#: Mittlere Markdownfelder: Aufgabenstellungen, Begründungen, Hinweise.
MAX_MEDIUM_MARKDOWN = 4_000

#: Lange Markdownfelder: Herleitungen, fachliche Details, Gesamtbewertungen.
MAX_LONG_MARKDOWN = 20_000

#: Opake Kennungen (Session, Dokument, Element, Region).
MAX_ID_LENGTH = 200


#: Obergrenze der Modellausgabe in Tokens.
#:
#: Nicht per Umgebungsvariable steuerbar, weil `app/core/config.py` gesperrt ist.
#: Eine Aufnahme als `TIH_ORACLE_MAX_OUTPUT_TOKENS` gehört in den seriellen
#: Integrationsauftrag (siehe `docs/oracle-modul.md`).
DEFAULT_MAX_OUTPUT_TOKENS = 16_000
