"""Kennungen der Promptdateien und ihre Zuordnung zu den drei Modulen.

## Was hier seit Auftrag 28 **nicht** mehr steht

`PromptLoader`, `KNOWN_PROMPT_IDS`, `LoadedPrompt` und
`PromptNotAvailableError`. Der Weg zum Prompttext geht ausschliesslich ueber
`PromptResolver(datenbank).fuer_modul(...)` (Grundsatz K, Redesign §3a): Ein
Promptwechsel ist ein Insert in `prompts` und kein Commit.

`KNOWN_PROMPT_IDS` war eine Allowlist gegen Directory Traversal und noetig,
solange eine Prompt-ID zu einem **Dateipfad** wurde. Ein Primaerschluessel ist
kein Pfad: Ein unbekannter Schluessel findet in der Tabelle keine Zeile und kann
kein Verzeichnis verlassen. Sie faellt damit **mit** dem Lader und nicht vor
ihm — genau die Reihenfolge, die Bericht 27 §16.2 verlangt hat.

## Wozu die Dateien dann noch da sind

Als **Herkunftsnachweis und Saatgut**. `python -m tools.datenbank prompts-import`
liest sie byte-genau in die Tabelle; danach gehoert der Text der Tabelle. Eine
Datei, die kein Modul mehr nennt, wird von keinem Codepfad geladen —
`oracle-initial-v1.md` liegt seit Auftrag 21 so da, `oracle-exercise-v1.md` seit
Auftrag 28.
"""

from __future__ import annotations

import pathlib
from typing import Final, Protocol


class Prompttext(Protocol):
    """Was ein Fachmodul von einem Prompt braucht — und sonst nichts.

    Ein **strukturelles** Protokoll und kein Import von
    `app.storage.promptspeicher`: `app/oracle/aufgabe/` soll nicht davon
    abhaengen, **woher** der Text kommt (module B's solver did not either, until
    it was removed). `Promptzeile` aus
    der Tabelle erfuellt es, und ein Test kann eine dreizeilige Attrappe
    uebergeben, ohne eine Datenbank zu bauen.

    Bis Auftrag 28 stand hier die Klasse `LoadedPrompt` des Dateiladers. Sie
    hatte dieselben drei Felder — der Unterschied ist, dass diese Fassung keine
    Herkunft mehr behauptet.
    """

    @property
    def prompt_id(self) -> str: ...

    @property
    def text(self) -> str: ...

    @property
    def short_hash(self) -> str: ...

#: Die Kennung des Moduls, das laeuft: A Aufgabe.
#:
#: `oracle-aufgabe-v1` ist die **erste Fassung des neuen Modul A** (Auftrag 28).
#: Sie loest `oracle-exercise-v1` ab: Der alte Text beschrieb zu zwei Dritteln
#: Dinge, die es nicht mehr gibt — Canvas, Szene, Quellenautoritaet,
#: Zielpolitik. Die alte Datei bleibt als Herkunftsnachweis liegen und wird von
#: keinem Codepfad mehr gelesen.
#:
#: Since modules B and C were removed their prompt ids and files are gone from
#: this tree: `oracle-loesung-v1` and `oracle-solver-v1` (module B),
#: `oracle-rueckfrage-v1` and `oracle-reconsult-v1` (module C). Their rows stay
#: in `prompts`, because old runs name them; the files are at the git tag
#: `archive/oracle-modules-b-c`. What the ids were, as it stood before:
#:
#: `oracle-loesung-v1` ist dasselbe fuer **Modul B** (Auftrag 29). Der alte
#: `oracle-solver-v1` sprach von einem Aufgabendokument, einem autorisierten
#: Ziel, nummerierten Unsicherheiten und einem Lernkontext — vier Dinge, die es
#: im neuen Eingang nicht gibt. Eine neue **Kennung** und nicht eine zweite
#: Fassung derselben: Eine Fassung setzt fort, was vorher galt; hier hat sich
#: der Gegenstand geaendert. Die alte Datei bleibt liegen, wird aber von keinem
#: Codepfad mehr geladen — `MODUL_JE_PROMPT` nennt sie nicht mehr.
#:
#: `oracle-rueckfrage-v1` ist dasselbe fuer **Modul C** (Auftrag 30), und hier
#: ist der Gegenstandswechsel der groesste: Der alte `oracle-reconsult-v1`
#: beschrieb ein unveraenderliches Manifest, eine unveraenderliche Referenz,
#: fruehere Turns, fuenf Urteilsklassen und drei Kontextklassen — und schrieb
#: ausdruecklich vor, die gespeicherte Loesung **nicht** zu aendern. Der neue
#: Text erlaubt genau das, unter der Bedingung, dass sie falsch ist
#: (Redesign §6). Eine „zweite Fassung" desselben Prompts waere hier eine
#: Fortsetzung dessen, was gerade widerrufen wurde.
AUFGABE_PROMPT_ID: Final = "oracle-aufgabe-v1"

#: Welches Modul zu welcher Prompt-ID gehoert — one entry per running module,
#: the same set as `ACTIVE_PROMPT_MODULES` (`tests/storage/test_prompt_module_sets.py`).
#:
#: Steht hier und nicht in `app/storage/`, weil `app/storage/**` den gemeinsamen
#: Kern bildet und nichts ueber die Fachmodule wissen darf
#: (`tests/contract/test_module_boundaries.py`). Der Import in `tools/datenbank`
#: liest sie von hier — die Zuordnung existiert damit genau einmal.
MODUL_JE_PROMPT: Final[dict[str, str]] = {
    AUFGABE_PROMPT_ID: "a",
}

#: Wurzel des Promptordners: `<repo>/prompts/`.
PROMPT_ROOT: Final = pathlib.Path(__file__).resolve().parent.parent.parent / "prompts"
