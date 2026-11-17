"""Symbol master data: read access for the class block and for texts by language.

## Where the data come from — and where this file's old half went (order 49)

Until order 49 this file also **imported**: `klassen.json` and `symbole.json` of
`symbol-taxonomie/`, the first vocabulary (34 classes, 320 symbols). Order 49
replaces that delivery ("V1 … bleibt im Ordner, wird aber nicht mehr
importiert"), and migration step 10 replaces the two tables it wrote. The
import, the form rules and the export of the new catalog live in
`app/storage/symbol_catalog.py`; what stays here is what the three oracle
modules read at every run:

* the **class block** of module A (`klassenblock()`),
* the classes with what they are (`klassen()`),
* the one place a text is resolved to a language (`loese_auf()`).

`symbol_catalog.py` imports this file, never the other way round.

## Sprachfaehige Texte (Auftrag 34)

`label`, `description` und `explanation` tragen seit Auftrag 34 ein **Objekt mit
Sprachschluesseln** statt eines `_de`-Suffixes:

```jsonc
"label": { "de": "Integralzeichen" }
```

Drei Regeln haengen daran, und alle drei stehen in diesem Modul an genau einer
Stelle:

1. **Die Datenschicht loest nicht auf.** `Symbolklasse` und `Symbol` tragen die
   Sprachabbildung, nicht einen ausgewaehlten Text. Wer aufloest, entscheidet
   die Sprache — und das ist nicht die Datenschicht: Der Klassenblock geht in
   einen **englischen** Prompt, das i-Feld zeigt die Sprache des **Lernenden**.
2. **Die Fallback-Sprache kommt aus `config`**, nicht aus einer Konstante hier.
   Der Import schreibt sie dorthin; er nimmt sie aus dem Kopf der Lieferung.
   Stuende sie im Code, waere die Umstellung der Produktsprache wieder eine
   Codeaenderung (Auftrag 34 §4.3).
3. **Der Rueckfall ist nie still.** `loese_auf()` gibt Text **und** gelieferte
   Sprache zurueck, und jede Leseform dieses Moduls reicht beides weiter. Ein
   Aufrufer, der Deutsch anzeigt und Englisch behauptet, ist genau das stille
   Ersatzverhalten, das Grundsatz K ausschliesst.

Der Rueckfall geht **je Feld**: Ein halb uebersetztes Symbol zeigt sein
englisches Label und seine deutsche Erklaerung — nicht wieder alles in der
Fallback-Sprache, nur weil ein Satz fehlt.

## What a class is (order 49) — one axis, four kinds

`FEATURE-MATH-SYMBOLS.md` §5 knows **one** axis (`fach` | `stufe`) and keeps it.
On it the catalog of order 47/53 has four kinds of classes, and `kind_of()`
below is the one place that tells them apart:

```text
axis == "stufe"                         -> stage       exactly one per symbol and per task
art == "notation"                       -> notation    stock of signs, not a subject area
art == "fach" and parent_id is set      -> topic       what a task is about
art == "fach" and parent_id is null     -> superclass  navigation only, never assigned
```

Before order 49 the notation classes were two ids listed in this file
(`NOTATIONSKLASSEN`, decision V-5). The delivery now says it itself, with
`art: notation` — the list is gone, and with it the place where a third class
would have had to be remembered.

## Which classes module A is offered — and why not the notation groups

**Topics and stages. No superclass, no notation group.**

* A *superclass* is navigation: no symbol carries one
  (`symbol_forms.judge_symbol`), so a task that named one would highlight
  nothing.
* A *notation group* is a stock of signs, not a subject area, and the reason it
  is not offered is its **kind, not its size**. Module A names two to four
  classes that say what a task is *about* (`aufgabe/modellausgabe.py` counts
  everything that is no stage against that frame), and the client forms
  `union(classes) ∩ stage`. A notation group would take one of at most four
  places from a topic, and what it adds is not selected by the task: every
  Greek letter of the stage, whatever the task uses.

  Decision V-5 (acceptance of 2026-09-04 §4) argued with size — 44 and 51
  symbols against the small classes of the first vocabulary. Measured on the
  delivery of 2026-09-26 that argument no longer carries alone: the three
  groups hold 52, 44 and 18 symbols, the topics between 9 and 53 with a median
  of 26. What still carries is where the symbols are: a symbol a topic needs is
  a member of that topic, the signs every task needs are the base symbols
  (`symbols.base_symbols`), and the 27 symbols that belong to a notation group
  only stay reachable in the full stock below the recommendation (decision of
  2026-10-02 §1: "Es fehlt also nie ein Symbol").

  Stored class lists **may** name a notation group — `migration-klassen.json`
  maps old classes onto them, and the console may assign them. What is not
  offered is the choice by a model.

Order 49 §3 asks for the reason; this is it. The numbers are measurements of one
delivery and are named as such; no check hangs on them.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from app.storage.datenbank import Datenbank
from app.storage.konfiguration import Konfiguration

#: Der `config`-Schluessel, aus dem der Leser seinen Rueckfall nimmt.
FALLBACK_SCHLUESSEL: Final = "symbols.fallback_locale"

#: The four kinds of classes. Derived by `kind_of()`, never stored.
SUPERCLASS: Final = "superclass"
TOPIC: Final = "topic"
NOTATION: Final = "notation"
STAGE: Final = "stage"
CLASS_KINDS: Final = (SUPERCLASS, TOPIC, NOTATION, STAGE)

#: The kinds module A is offered — see the module head.
OFFERED_TO_THE_MODEL: Final = frozenset({TOPIC, STAGE})

#: The kinds a subexercise — and a symbol — can name at all.
NAMABLE: Final = frozenset({TOPIC, NOTATION, STAGE})


def kind_of(axis: object, art: object, parent_id: object) -> str:
    """What a class is — **at exactly one place**, for a delivered record and for
    a stored row alike.

    The delivery says it with three members: a stage is on the axis `stufe`; a
    notation group says `art: notation`; a class of art `fach` is a topic when
    it has a parent and a superclass when its parent is `null`.
    """
    if axis == "stufe":
        return STAGE
    if art == "notation":
        return NOTATION
    return TOPIC if parent_id else SUPERCLASS


class LieferungError(RuntimeError):
    """Die Lieferung laesst sich nicht schreiben, oder der Bestand nicht lesen.

    Nicht `ImportError`: Der ist eingebaut und bedeutet etwas anderes. Ein
    ueberschriebener Builtin waere genau die Art Falle, die man erst bei einem
    ganz anderen Fehler bemerkt.
    """


#: Eine Sprachabbildung, wie sie in der Lieferung und in der Spalte steht.
Sprachtexte = Mapping[str, str]


@dataclass(frozen=True)
class AufgeloesterText:
    """Ein Text **und** die Sprache, in der er tatsaechlich geliefert wurde.

    Der Rueckgabewert ist ausdruecklich ein Paar und kein blosser `str`: Der
    Rueckfall darf nicht still sein (Auftrag 34 §4.3). Wer nur den Text
    weiterreicht, kann die Angabe verlieren; wer dieses Objekt weiterreicht,
    kann es nicht.
    """

    text: str
    #: Die Sprache, die wirklich im Text steht — nicht die angefragte.
    sprache: str


def loese_auf(texte: Sprachtexte, sprache: str, rueckfall: str) -> AufgeloesterText | None:
    """Der Rueckfall, an genau einer Stelle — je Feld und nie still.

    * Gibt es die angefragte Sprache, kommt sie zurueck.
    * Sonst die Fallback-Sprache, **und die Rueckgabe sagt das**.
    * Gibt es auch die nicht, ist die Antwort `None`. Ein leerer Text waere eine
      Uebersetzung, die niemand geschrieben hat.

    Der Fall `None` ist im Bestand ausgeschlossen — die deklarierte
    Fallback-Sprache muss vollstaendig sein, geprueft in der Sachpruefung der
    Taxonomie und noch einmal beim Import (`symbol_catalog.judge_catalog`). Er
    bleibt trotzdem ausdruecklich moeglich, weil diese Funktion auch ueber
    Daten laeuft, die gerade erst geschrieben werden.
    """
    text = texte.get(sprache)
    if text is not None:
        return AufgeloesterText(text=text, sprache=sprache)
    ersatz = texte.get(rueckfall)
    if ersatz is not None:
        return AufgeloesterText(text=ersatz, sprache=rueckfall)
    return None


@dataclass(frozen=True)
class Symbolklasse:
    id: str
    name: str
    axis: str
    #: `fach`, `notation` or `stufe` — as stored. What the class **is** says `kind`.
    art: str
    #: Sprachabbildung, nicht ein aufgeloester Text — siehe Modulkopf, Regel 1.
    label: Sprachtexte
    description: Sprachtexte
    #: The superclass of a topic; `None` for every other kind.
    parent_id: str | None = None

    @property
    def kind(self) -> str:
        return kind_of(self.axis, self.art, self.parent_id)


@dataclass(frozen=True)
class Symbol:
    id: str
    latex: str
    unicode: str | None
    label: Sprachtexte
    #: The composed card per language — Markdown since order 49.
    explanation: Sprachtexte
    insert: str | None
    #: Every class of the symbol, the stage among them, in the catalog's order.
    class_ids: tuple[str, ...]


@dataclass(frozen=True)
class Klassenblockeintrag:
    """Ein Eintrag des Blocks, den Modul A bekommt.

    **Genau ein Anzeigetext.** `description` steht ausdruecklich nicht darin: Der
    Block reist bei jedem A-Lauf mit, und eine Beschreibung je Klasse waere ein
    Vielfaches an Tokens fuer eine Angabe, die das Modell nicht braucht, um zu
    waehlen (`FEATURE-MATH-SYMBOLS.md` §3.2).

    `sprache` ist kein zusaetzlicher Prompttext, sondern die Auskunft an den
    Aufrufer, in welcher Sprache `label` tatsaechlich dasteht.
    """

    id: str
    label: str
    sprache: str


class Symbolstammdaten:
    """Lesezugriff. Der Klassenblock fuer Modul A entsteht hier und nirgends sonst."""

    def __init__(self, datenbank: Datenbank, *, konfiguration: Konfiguration | None = None) -> None:
        self._datenbank = datenbank
        self._konfiguration = Konfiguration(datenbank) if konfiguration is None else konfiguration

    @property
    def fallback_locale(self) -> str:
        """Die Sprache des Rueckfalls — aus `config`, nicht aus einer Konstante.

        Ohne Cache, wie die Konfiguration selbst: Grundsatz K verspricht, dass
        eine geaenderte Zeile wirkt, ohne dass jemand Code anfasst.
        """
        return self._konfiguration.text(FALLBACK_SCHLUESSEL)

    def klassen(self) -> list[Symbolklasse]:
        """Every class, **in the order of the catalog** (`position`).

        The order is data since order 49: the five stages stand in it from the
        lowest to the highest, and the cumulative stage rule reads exactly that
        (order 49 §2: "Die Reihenfolge der fünf Stufen kommt aus den Daten").
        """
        return [
            Symbolklasse(
                id=str(zeile["id"]),
                name=str(zeile["name"]),
                axis=str(zeile["axis"]),
                art=str(zeile["art"]),
                label=_aus_json(zeile["label"]),
                description=_aus_json(zeile["description"]),
                parent_id=None if zeile["parent_id"] is None else str(zeile["parent_id"]),
            )
            for zeile in self._datenbank.abfragen(
                "SELECT id, name, axis, art, parent_id, label, description "
                "FROM symbol_classes ORDER BY position"
            )
        ]

    def namable_class_ids(self) -> frozenset[str]:
        """The classes a subexercise can name: topics, notation groups, stages.

        Never a superclass — no symbol carries one, so a palette built from one
        would be empty, and nobody would see why.
        """
        return frozenset(klasse.id for klasse in self.klassen() if klasse.kind in NAMABLE)

    def klassenblock(self, sprache: str) -> list[Klassenblockeintrag]:
        """Der Block fuer den A-Prompt: `id`, `label` und die **gelieferte** Sprache.

        **Ohne Vorgabewert.** Der Block geht in einen englischen Prompt, das
        i-Feld zeigt die Sprache des Lernenden — ein stiller Vorgabewert `"de"`
        waere genau die Verdrahtung, die Auftrag 34 beseitigt. Wer den Block
        anfordert, sagt, in welcher Sprache.

        **Topics and stages, in the order of the catalog** — no superclass, no
        notation group; the module head says why. An empty block is refused
        here: it would be a paid vision run whose every class the output check
        throws away.
        """
        rueckfall = self.fallback_locale
        eintraege: list[Klassenblockeintrag] = []
        for klasse in self.klassen():
            if klasse.kind not in OFFERED_TO_THE_MODEL:
                continue
            aufgeloest = loese_auf(klasse.label, sprache, rueckfall)
            if aufgeloest is None:
                raise LieferungError(
                    f"Klasse {klasse.id!r} hat weder einen Text in {sprache!r} noch in der "
                    f"Fallback-Sprache {rueckfall!r}. Die Fallback-Sprache muss "
                    f"vollstaendig sein; hier ist sie es nicht."
                )
            eintraege.append(
                Klassenblockeintrag(
                    id=klasse.id, label=aufgeloest.text, sprache=aufgeloest.sprache
                )
            )
        if not eintraege:
            raise LieferungError(
                "The symbol catalog holds no topic and no stage class — there is nothing "
                "module A could choose from. Bring the catalog in with: "
                "python -m tools.datenbank symbol-catalog-import"
            )
        return eintraege

    def text_von(self, texte: Sprachtexte, sprache: str) -> AufgeloesterText | None:
        """Die Auflosung eines einzelnen Feldes, mit dem Rueckfall aus `config`.

        Damit ein Aufrufer, der `symbole()` oder `klassen()` gelesen hat, nicht
        selbst wissen muss, welche Sprache der Rueckfall ist — und ihn schon gar
        nicht selbst hinschreibt.
        """
        return loese_auf(texte, sprache, self.fallback_locale)

    def symbole_der_klasse(self, klassen_id: str) -> list[Symbol]:
        """Alle Symbole einer Klasse — the stage counts as a class of the symbol."""
        return [symbol for symbol in self.symbole() if klassen_id in symbol.class_ids]

    def symbole(self) -> list[Symbol]:
        """Every symbol, in the order of the catalog.

        The classes come from two places since migration step 10: the
        memberships are rows of `symbol_class_members`, the stage is a column
        of the symbol. `position` puts them back into one list.
        """
        mitglied: dict[str, list[tuple[int, str]]] = {}
        for zeile in self._datenbank.abfragen(
            "SELECT symbol_id, class_id, position FROM symbol_class_members"
        ):
            mitglied.setdefault(str(zeile["symbol_id"]), []).append(
                (int(zeile["position"]), str(zeile["class_id"]))
            )
        karten: dict[str, dict[str, str]] = {}
        for zeile in self._datenbank.abfragen(
            "SELECT symbol_id, locale, markdown FROM symbol_explanations "
            "ORDER BY symbol_id, locale"
        ):
            karten.setdefault(str(zeile["symbol_id"]), {})[str(zeile["locale"])] = str(
                zeile["markdown"]
            )
        symbole: list[Symbol] = []
        for zeile in self._datenbank.abfragen(
            'SELECT id, latex, unicode, label, "insert", stage_class_id, stage_position '
            "FROM symbols ORDER BY position"
        ):
            kennung = str(zeile["id"])
            platziert = [
                *mitglied.get(kennung, []),
                (int(zeile["stage_position"]), str(zeile["stage_class_id"])),
            ]
            symbole.append(
                Symbol(
                    id=kennung,
                    latex=str(zeile["latex"]),
                    unicode=None if zeile["unicode"] is None else str(zeile["unicode"]),
                    label=_aus_json(zeile["label"]),
                    explanation=karten.get(kennung, {}),
                    insert=None if zeile["insert"] is None else str(zeile["insert"]),
                    class_ids=tuple(name for _, name in sorted(platziert)),
                )
            )
        return symbole


def _aus_json(wert: Any) -> dict[str, str]:
    """Der Spaltenwert zurueck als Sprachabbildung.

    Eine Spalte, die kein Objekt traegt, ist ein Fehler und kein leerer Text:
    Sie waere ein Symbol ohne jede Bezeichnung, und der Client zeigte eine
    Taste ohne Beschriftung.
    """
    geladen = json.loads(str(wert))
    if not isinstance(geladen, dict):
        raise LieferungError(f"Sprachspalte traegt kein Objekt: {wert!r}")
    return {str(locale): str(text) for locale, text in geladen.items()}


__all__ = [
    "CLASS_KINDS",
    "FALLBACK_SCHLUESSEL",
    "NAMABLE",
    "NOTATION",
    "OFFERED_TO_THE_MODEL",
    "STAGE",
    "SUPERCLASS",
    "TOPIC",
    "AufgeloesterText",
    "Klassenblockeintrag",
    "LieferungError",
    "Sprachtexte",
    "Symbol",
    "Symbolklasse",
    "Symbolstammdaten",
    "kind_of",
    "loese_auf",
]
