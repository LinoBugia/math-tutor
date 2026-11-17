"""Die Wache über die Grundmengen des Testbaums — sie sucht die Stellen selbst.

## Warum es diese Datei gibt

Siebenmal ist in diesem Projekt derselbe Fehler aufgetreten: Eine Zusicherung
läuft über eine Menge, die Menge wird leer, der Test bleibt **grün**. Falscher
Unterpfad, cwd-relative Wurzel, absolute Wurzel ohne Schranke, OCR-Schwesterbaum,
`GESPERRT` (Review 27, W-2), verfallene Schranken in `tests/baum.py` (27a, W-3) —
und zuletzt `ZIELPOLITIK`/`EINGABEVERTRAG`/`CODEBEREICHE` (Review 28, W-1),
ausgerechnet in der Datei, die gegen genau diesen Fehler geschrieben wurde.

**Jedes Mal wurde die einzelne Stelle behoben. Jedes Mal kam die nächste.** Eine
achte Einzelbehebung wäre die achte Wette darauf, dass jemand beim nächsten Mal
daran denkt.

`tests/baum.py` schützt die **Dateimengen**: Jede Sammlung von Python-Dateien hat
eine Untergrenze. Diese Datei schützt die **Kennungsmengen**: Jede Modulkonstante
im Testbaum, über die parametrisiert oder iteriert wird, muss eine
Kardinalitätsschranke tragen.

## Die Erkennungsregel

Eine Modulkonstante ist eine **Grundmenge**, wenn beides gilt:

1. Sie ist ein `ALL_CAPS`-Name, der auf Modulebene an eine **Sammlung** gebunden
   wird — ein Literal (Tupel, Liste, Menge, Dict, Comprehension) oder ein Aufruf
   von `frozenset`, `set`, `tuple`, `list`, `dict`, `sorted`.
2. Sie **dient** irgendwo im Testbaum als Grundmenge, in genau einer von vier
   Formen, die der AST sicher erkennt:

   | Rolle | Form | Beispiel |
   |---|---|---|
   | `parametrize` | Argument von `@pytest.mark.parametrize` | `parametrize("k", ZIELPOLITIK)` |
   | `for` | Iterable einer `for`-Schleife | `for name in LOESUNGSNAMEN:` |
   | `comprehension` | Iterable einer Comprehension | `[n for n in CORS_HEADER if …]` |
   | `star` | entpacktes Argument | `python_dateien(*CODEBEREICHE)` |

   `parametrize` ist der Kern: Leert man dort die Quelle, verschwinden die Fälle
   **lautlos** und die Suite meldet nicht einmal ein `skipped`. Die drei anderen
   Formen sind derselbe Sachverhalt eine Ebene tiefer — `CODEBEREICHE` (W-1b) ist
   `star`, `CORS_HEADER` (W-1b) ist `comprehension`.

Eine **Kardinalitätsschranke** ist ein `assert` im Testbaum, dessen Vergleich
`len(NAME)` gegen eine ganzzahlige Konstante hält **und dabei die Null
ausschliesst**: `== n` und `>= n` mit `n >= 1`, `> n` mit `n >= 0`, `!= 0`, jeweils
auch in umgekehrter Leserichtung.

**Warum die Null ausdrücklich ausgeschlossen wird.** Ohne diese Bedingung galte
`assert len(nachher.turns) == len(RECONSULT_FIXTURES)` (`test_evals.py:393`) als
Schranke — ein Vergleich zweier Längen, der über einer leeren Menge `0 == 0`
ergibt und damit genau nichts sichert. Der erste Entwurf dieser Datei hat
`RECONSULT_FIXTURES` deshalb fälschlich als gesichert geführt.

## Wie über Moduln hinweg aufgelöst wird

Konstante und Schranke stehen nicht immer im selben Modul: `MINDESTENS` steht in
`tests/baum.py`, seine Schranke in `tests/test_baum.py`; die drei
`*_FIXTURES` stehen in `tests/oracle/fixtures.py` und werden in
`tests/oracle/test_evals.py` benutzt. Rollen und Schranken werden deshalb
baumweit gesammelt und über `from tests.x import NAME` dem **definierenden** Modul
zugerechnet. Zwei gleichnamige Konstanten in zwei Dateien könnten einander sonst
Deckung geben; heute gibt es keine (`test_die_namen_sind_baumweit_eindeutig`).

## Bekannte Lücken — ausdrücklich benannt, nicht verschwiegen

Eine Wache, deren Lücken niemand kennt, ist eine Zusage. Diese hier findet
**nicht**:

- **Weitergabe an eine Funktion.** `fundstellen()` iteriert `hostdateien()`, eine
  Funktion; eine Menge, die als gewöhnliches Argument in einen Helfer wandert und
  erst dort iteriert wird, sieht diese Datei nicht. Dafür gibt es `tests/baum.py`:
  Dateimengen entstehen nur an einer Stelle und tragen dort ihre Untergrenze.
- **Nicht-`ALL_CAPS`-Namen, Klassenattribute, lokale Variablen.** Die Regel gilt
  Modulkonstanten; alles andere wäre eine Datenflussanalyse.
- **Sammlungen aus einem Funktionsaufruf**, etwa `X = lade_fixtures()`. Sie sind
  nicht als Sammlung erkennbar, ohne den Code auszuführen.
- **Attributzugriff über den Modulnamen** (`import tests.x as m; m.NAME`). Im Baum
  kommt er nicht vor; käme er, wäre die Konstante ungesichert und die Wache
  stumm.
- **Schranken in übersprungenen Tests.** Ein `assert` in einem `skipif`-Test zählt
  hier als Schranke, läuft aber nie.

Für alles, was die Regel nicht sieht, bleibt `AUSNAHMEN` — und die Liste ist
heute **leer**. Wächst sie, stimmt die Regel nicht mehr (Auftrag 28a §11).

## Die achte Erscheinung — und warum die Wache jetzt auch Literale zählt

Die Regel oben gilt **Modulkonstanten**. Damit ließ sie sich umgehen, ohne dass
jemand es merkte: Wer die Menge gar nicht erst benennt, sondern direkt in die
Parametrisierung schreibt, hat keine Konstante — und keine Schranke.

Genau das ist in den neuen Tests von Auftrag 30 dreimal passiert. Der Review hat
`"oracle/rueckfrage"` aus `["oracle/solver", "oracle/rueckfrage"]` gestrichen:
**0 rot, 1330 passed.** Modul C war ab da ungeprüft, und die Suite meldete
dieselbe Zahl wie vorher (Host-Review 30, B-8).

Die drei Stellen sind seit Auftrag 30a Konstanten mit Schranke. Die **Regel**
dagegen ist `literalmengen()`: Sie zählt jede Sammlung, die als Literal in einem
`@pytest.mark.parametrize` steht, und `test_grundmengen_tragen_schranken.py`
hält ihre Zahl je Modul fest.

**Warum eine Zahl und keine Verbotsregel.** Ein Literal in `parametrize` ist
nicht an sich falsch: Die meisten der Stellen im Baum zählen *Fälle* auf —
Kopfvarianten, Fehlerpfade, Vergleichsoperatoren —, keine *Grundmengen*. Sie
alle zu Konstanten zu machen wäre Lärm, und eine Heuristik, die „Grundmenge"
von „Fallliste" unterscheiden wollte, wäre genau die Art Erkennungsregel, die
beim nächsten Mal danebenliegt. Die Zahl trifft die Entscheidung nicht — sie
erzwingt, dass jemand sie **trifft**: Wer einen Fall hinzufügt oder wegnimmt,
ändert eine Zahl, und die Änderung steht im Diff.

Was auch diese Regel nicht sieht: ein Literal, das erst über eine lokale
Variable in die Parametrisierung wandert (`quelle = [...]`, dann
`parametrize("x", quelle)`). Lokale Variablen bleiben außerhalb — siehe oben.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping
from dataclasses import dataclass

#: Wie eine Sammlung geschrieben sein darf, damit sie als solche erkannt wird.
_SAMMLUNGSLITERALE = (
    ast.Tuple,
    ast.List,
    ast.Set,
    ast.Dict,
    ast.SetComp,
    ast.ListComp,
    ast.DictComp,
)

#: Aufrufe, deren Ergebnis unstrittig eine Sammlung ist.
_SAMMLUNGSBAUER = frozenset({"frozenset", "set", "tuple", "list", "dict", "sorted"})

#: Die vier Rollen, in denen eine Konstante Grundmenge einer Zusicherung ist.
ROLLEN = ("parametrize", "for", "comprehension", "star")


@dataclass(frozen=True)
class Grundmenge:
    """Eine Modulkonstante, die als Grundmenge dient."""

    #: Punktname des **definierenden** Moduls, z. B. `tests.contract.test_x`.
    modul: str
    name: str
    #: Zeile der Zuweisung — damit ein Befund kopierfertig adressierbar ist.
    zeile: int
    rollen: tuple[str, ...]
    gesichert: bool

    @property
    def ort(self) -> str:
        return f"{self.modul}.{self.name} (Zeile {self.zeile})"


@dataclass(frozen=True)
class Literalmenge:
    """Eine Sammlung, die als **Literal** in einer Parametrisierung steht.

    Keine Konstante, also auch kein Ort für eine Schranke — und damit die eine
    Form, in der eine Grundmenge der Regel oben entgeht (Modulkopf, achte
    Erscheinung).
    """

    modul: str
    #: Zeile des Literals — damit ein Befund kopierfertig adressierbar ist.
    zeile: int
    #: Wie viele Fälle daraus entstehen.
    groesse: int


@dataclass(frozen=True)
class Analyse:
    """Was die Wache im Testbaum gesehen hat."""

    #: Alle Modulkonstanten, die an eine Sammlung gebunden sind.
    konstanten: tuple[tuple[str, str], ...]
    #: Davon die, die als Grundmenge dienen.
    grundmengen: tuple[Grundmenge, ...]
    #: Sammlungen, die als Literal parametrisieren — ohne Namen, ohne Schranke.
    literalmengen: tuple[Literalmenge, ...] = ()

    @property
    def ungesichert(self) -> tuple[Grundmenge, ...]:
        return tuple(menge for menge in self.grundmengen if not menge.gesichert)

    @property
    def literalfaelle(self) -> dict[str, int]:
        """Modul → Zahl der Fälle, die aus Literalen in `parametrize` entstehen.

        Je Modul und nicht als eine Gesamtzahl: Eine Summe bliebe gleich, wenn
        jemand an einer Stelle einen Fall wegnimmt und an einer anderen einen
        hinzufügt — und genau das Wegnehmen soll auffallen.
        """
        gezaehlt: dict[str, int] = {}
        for menge in self.literalmengen:
            gezaehlt[menge.modul] = gezaehlt.get(menge.modul, 0) + menge.groesse
        return gezaehlt


def _sammlungskonstanten(baum: ast.Module) -> dict[str, int]:
    """`ALL_CAPS`-Zuweisungen auf Modulebene, die eine Sammlung binden."""
    gefunden: dict[str, int] = {}
    for knoten in baum.body:
        if isinstance(knoten, ast.Assign):
            ziele = [z for z in knoten.targets if isinstance(z, ast.Name)]
            wert: ast.expr | None = knoten.value
        elif isinstance(knoten, ast.AnnAssign) and isinstance(knoten.target, ast.Name):
            ziele = [knoten.target]
            wert = knoten.value
        else:
            continue
        if wert is None or not _ist_sammlung(wert):
            continue
        for ziel in ziele:
            if ziel.id.isupper():
                gefunden[ziel.id] = ziel.lineno
    return gefunden


def _ist_sammlung(wert: ast.expr) -> bool:
    if isinstance(wert, _SAMMLUNGSLITERALE):
        return True
    return (
        isinstance(wert, ast.Call)
        and isinstance(wert.func, ast.Name)
        and wert.func.id in _SAMMLUNGSBAUER
    )


def _herkunft(
    modul: str, baum: ast.Module, konstanten: Mapping[tuple[str, str], int]
) -> dict[str, tuple[str, str]]:
    """Name → (definierendes Modul, dortiger Name), soweit auflösbar.

    Berücksichtigt werden eigene Konstanten und `from tests.x import NAME`. Ein
    Import unter anderem Namen (`as`) wird mitgeführt.
    """
    raum: dict[str, tuple[str, str]] = {}
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.ImportFrom) and knoten.module:
            if not knoten.module.startswith("tests"):
                continue
            for alias in knoten.names:
                raum[alias.asname or alias.name] = (knoten.module, alias.name)
    for definierendes_modul, name in konstanten:
        if definierendes_modul == modul:
            raum[name] = (modul, name)
    return raum


def _ist_echte_schranke(vergleich: ast.Compare) -> tuple[str, ...]:
    """Die Namen, deren Länge hier gegen eine Zahl **ohne die Null** gehalten wird."""
    if len(vergleich.ops) != 1:
        return ()
    links, operator, rechts = vergleich.left, vergleich.ops[0], vergleich.comparators[0]

    def laenge_von(ausdruck: ast.expr) -> str | None:
        if (
            isinstance(ausdruck, ast.Call)
            and isinstance(ausdruck.func, ast.Name)
            and ausdruck.func.id == "len"
            and len(ausdruck.args) == 1
            and isinstance(ausdruck.args[0], ast.Name)
        ):
            return ausdruck.args[0].id
        return None

    def ganzzahl(ausdruck: ast.expr) -> int | None:
        if isinstance(ausdruck, ast.Constant) and isinstance(ausdruck.value, int):
            if isinstance(ausdruck.value, bool):
                return None
            return ausdruck.value
        return None

    name = laenge_von(links)
    if name is not None and (zahl := ganzzahl(rechts)) is not None:
        schliesst_null_aus = (
            (isinstance(operator, ast.Eq | ast.GtE) and zahl >= 1)
            or (isinstance(operator, ast.Gt) and zahl >= 0)
            or (isinstance(operator, ast.NotEq) and zahl == 0)
        )
        return (name,) if schliesst_null_aus else ()

    name = laenge_von(rechts)
    if name is not None and (zahl := ganzzahl(links)) is not None:
        schliesst_null_aus = (
            (isinstance(operator, ast.Eq | ast.LtE) and zahl >= 1)
            or (isinstance(operator, ast.Lt) and zahl >= 0)
            or (isinstance(operator, ast.NotEq) and zahl == 0)
        )
        return (name,) if schliesst_null_aus else ()
    return ()


def analysiere(quellen: Mapping[str, str]) -> Analyse:
    """Liest den Testbaum und meldet jede Grundmenge ohne Kardinalitätsschranke.

    `quellen` bildet den Punktnamen eines Moduls auf seinen Quelltext ab. Als
    Abbildung und nicht als Pfadliste, damit die Regel selbst gegen erfundene
    Moduln prüfbar ist, ohne dafür eine Datei in den Baum zu legen.
    """
    baeume = {modul: ast.parse(quelle, filename=modul) for modul, quelle in quellen.items()}

    konstanten: dict[tuple[str, str], int] = {}
    for modul, baum in baeume.items():
        for name, zeile in _sammlungskonstanten(baum).items():
            konstanten[(modul, name)] = zeile

    rollen: dict[tuple[str, str], set[str]] = {}
    gesichert: set[tuple[str, str]] = set()
    literale: list[Literalmenge] = []

    for modul, baum in baeume.items():
        raum = _herkunft(modul, baum, konstanten)

        def merke(name: str, rolle: str, raum: dict[str, tuple[str, str]] = raum) -> None:
            schluessel = raum.get(name)
            if schluessel is not None:
                rollen.setdefault(schluessel, set()).add(rolle)

        for knoten in ast.walk(baum):
            if isinstance(knoten, ast.Call) and _ist_parametrize(knoten.func):
                # Das erste Argument benennt die Parameter, ab dem zweiten steht
                # die Quelle — auch verpackt in `[f for f in QUELLE if …]`.
                for argument in knoten.args[1:]:
                    for teil in ast.walk(argument):
                        if isinstance(teil, ast.Name):
                            merke(teil.id, "parametrize")
                    # Und die Quelle, die **keinen** Namen hat: das Literal
                    # selbst. Es kann keine Schranke tragen, also wird es
                    # gezaehlt (Modulkopf, achte Erscheinung). Eine Comprehension
                    # steht hier bewusst nicht: Ihre Quelle ist der Name darin,
                    # und den erfasst die Schleife darueber.
                    if isinstance(argument, ast.List | ast.Tuple | ast.Set):
                        literale.append(
                            Literalmenge(
                                modul=modul,
                                zeile=argument.lineno,
                                groesse=len(argument.elts),
                            )
                        )
            elif isinstance(knoten, ast.For | ast.AsyncFor) and isinstance(knoten.iter, ast.Name):
                merke(knoten.iter.id, "for")
            elif isinstance(knoten, ast.comprehension) and isinstance(knoten.iter, ast.Name):
                merke(knoten.iter.id, "comprehension")
            elif isinstance(knoten, ast.Starred) and isinstance(knoten.value, ast.Name):
                merke(knoten.value.id, "star")
            elif isinstance(knoten, ast.Assert):
                for teil in ast.walk(knoten.test):
                    if isinstance(teil, ast.Compare):
                        for name in _ist_echte_schranke(teil):
                            if (schluessel := raum.get(name)) is not None:
                                gesichert.add(schluessel)

    grundmengen = tuple(
        Grundmenge(
            modul=modul,
            name=name,
            zeile=konstanten[(modul, name)],
            rollen=tuple(sorted(rollen[(modul, name)])),
            gesichert=(modul, name) in gesichert,
        )
        for (modul, name) in sorted(konstanten)
        if rollen.get((modul, name))
    )
    return Analyse(
        konstanten=tuple(sorted(konstanten)),
        grundmengen=grundmengen,
        literalmengen=tuple(sorted(literale, key=lambda menge: (menge.modul, menge.zeile))),
    )


def _ist_parametrize(funktion: ast.expr) -> bool:
    """`pytest.mark.parametrize`, `mark.parametrize` oder `parametrize`."""
    if isinstance(funktion, ast.Attribute):
        return funktion.attr == "parametrize"
    return isinstance(funktion, ast.Name) and funktion.id == "parametrize"


__all__ = ["ROLLEN", "Analyse", "Grundmenge", "Literalmenge", "analysiere"]
