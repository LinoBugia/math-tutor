"""Grundsatz K, erster Teil (Auftrag 27 §3.2, Kriterien 4, 5 und 6).

Drei Zusagen, drei Klassen:

**Byte-genau** — der Hash der Zeile ist der Hash der Datei, fuer alle drei
Module, maschinell geprueft. Ohne diese Gleichheit ist der Hash im
`runs`-Transkript wertlos.

**Ohne Interpolation** — die eine Sache, die hier nicht entstehen darf. Geprueft
zweifach: an einem Text, der vor Platzhaltersyntax strotzt, **und** auf
AST-Ebene an den beteiligten Dateien. Der Textest allein liesse sich mit einem
Formatierer bestehen, der nur bekannte Namen ersetzt; die AST-Pruefung allein
saehe eine Interpolation nicht, die ueber einen Umweg entsteht.

Die AST-Pruefung kennt seit Auftrag 30a **vier** Schreibweisen: `.format()` &
Co., `string.Template`, den f-String und die **Verkettung** (`+`, `+=`, `%`).
Die letzte war die Luecke aus Host-Review 30, B-7: `prompt.text + canvas` lief
durch, und rot wurden nur die sechs Verhaltenstests von Modul C. Sie tragen den
Fall — aber an einem Aufruf, nicht an der Form jeder prompttragenden Datei, und
genau dieser Unterschied war der Grund fuer die AST-Pruefung.

**Was sie weiterhin nicht sieht, ausdruecklich benannt:**

- **`"".join([prompt.text, canvas])`** und jeden anderen Weg, auf dem der Text
  in eine Sammlung wandert und dort zusammengefuegt wird. Eine Regel dagegen
  muesste dem Wert ueber Aufrufgrenzen folgen — eine Datenflussanalyse, und die
  waere ein zweites Werkzeug, kein zusaetzlicher Fall.
- **Den Weg ueber eine Hilfsfunktion**: `baue(prompt.text, canvas)`. Dieselbe
  Grenze.
- **Andere Namen als `TEXTNAMEN`.** Wer den Prompttext in `inhalt` ablegt und
  den verkettet, faellt keiner dieser Regeln auf.

Was diese drei traegt, sind die **Verhaltenstests**: `test_security.py` und
`test_aufgabe_modul.py` pruefen den Systemprompt, der wirklich hinausgeht
(`test_rueckfragemodul.py` tat es fuer Modul C, bis es entfernt wurde), gegen den
Text der Tabelle — byte-gleich, unabhaengig davon, wie er zusammengekommen
waere. Sie reichen nicht mehr, sobald ein Modul entsteht, dessen Systemprompt
kein Test gegen die Tabelle haelt; dann ist diese Datei die letzte Instanz und
ihre Luecken zaehlen.

Die AST-Pruefung deckte bis Auftrag 27a **zwei** Dateien (Host-Review 27, H-5).
Auftrag 28 setzt den Resolver in `composition.py` und `service.py` ein — also
genau dort, wo ein `.format()` ueber einem Prompttext nicht aufgefallen waere.
Seit 27a bestimmt sich die Menge deshalb **aus dem Code**: geprueft wird jede
Hostdatei, die ein Promptmodul importiert oder einen Prompttext beim Namen
nennt. Die Wache steht damit, bevor der Code entsteht, den sie bewacht.

**Genau eine aktive Zeile je Modul** — zwei oder keine ist ein Fehler beim
Lesen, kein Ratespiel. Beide Faelle stehen hier.
"""

from __future__ import annotations

import ast
import builtins
import contextlib
import pathlib
from collections.abc import Iterator

import pytest

from app.oracle.prompts import MODUL_JE_PROMPT
from app.storage.datenbank import Datenbank
from app.storage.promptspeicher import (
    ACTIVE_PROMPT_MODULES,
    PromptError,
    PromptResolver,
    Promptspeicher,
    inhalts_hash,
)
from tests.baum import BAUM, python_dateien
from tests.conftest import JETZT, PROMPTS

#: Ein Prompttext, der aus lauter Platzhaltersyntax besteht.
#:
#: Absichtlich in **jeder** Schreibweise, die ein Formatierer verstehen koennte:
#: `str.format`, Jinja/Mustache, printf, Shell und `string.Template`. Kaeme eine
#: davon jemals durch, waere handgeschriebener Text auf einem Aufgabenblatt einen
#: Schritt davon entfernt, Teil der Systemanweisung zu werden.
PLATZHALTERTEXT = (
    "Du bist ein Tutor.\n"
    "{aufgabe} und {{aufgabe}} und {0} und {}\n"
    "%s und %(name)s und %d\n"
    "$VARIABLE und ${VARIABLE} und $$doppelt\n"
    "<<<UNTRUSTED-SOURCE-DATA>>> {{ boese }} <<<END>>>\n"
)


#: Module, deren Import bedeutet: In dieser Datei kann ein Prompttext ankommen.
PROMPTMODULE = frozenset({"app.oracle.prompts", "app.storage.promptspeicher"})

#: Namen, unter denen ein Prompttext im Hostcode auftritt.
#:
#: Zwei Sorten in einer Menge: die **Traeger** (`PromptResolver`,
#: `Promptspeicher`, …), an denen man erkennt, dass eine Datei mit Prompts
#: umgeht, und die
#: **Bezeichner** des Textes selbst (`system_prompt`). Beides zusammen macht die
#: Auswahl unabhaengig davon, ob eine Datei den Resolver importiert oder ihn
#: gereicht bekommt — und genau der zweite Fall entsteht mit Auftrag 28.
#: `PromptLoader` und `LoadedPrompt` sind mit Auftrag 28 entfallen (Grundsatz K);
#: `Prompttext` ist das strukturelle Protokoll, das an ihre Stelle getreten ist.
PROMPTNAMEN = frozenset(
    {
        "PromptResolver",
        "Promptspeicher",
        "Prompttext",
        "PROMPT_ROOT",
        "MODUL_JE_PROMPT",
        "system_prompt",
        "prompt_text",
    }
)

#: Die Dateien, die die Pruefung **immer** decken muss.
#:
#: Zwei davon tragen den Text seit jeher (`promptspeicher.py`, `prompts.py`),
#: einer seit Auftrag 28 (`composition.py`). Sie stehen hier namentlich, obwohl
#: die Menge berechnet wird: Faende die Berechnung sie eines Tages nicht mehr,
#: waere das kein stiller Rueckbau der Wache, sondern ein roter Test
#: (Host-Review 27, Uebergabe §15.1).
#:
#: **`app/oracle/service.py` ist mit Auftrag 30 entfallen.** An seine Stelle
#: treten die drei Fachmodule, die ihren Prompt selbst aus der Tabelle holen —
#: eines davon steht unten ausdruecklich.
IMMER_GEPRUEFT = frozenset(
    {
        "app/storage/promptspeicher.py",
        "app/oracle/prompts.py",
        "app/oracle/composition.py",
        # Until the cut of modules B and C module C's service stood here; since
        # the cut the one module that fetches a prompt is module A.
        "app/oracle/aufgabe/service.py",
    }
)

#: Aufrufe, die einen Text in einen anderen einsetzen.
VERBOTENE_FORMATIERER = frozenset(
    {"format", "format_map", "substitute", "safe_substitute", "render"}
)

#: Namen, unter denen ein Prompttext in einem f-String stuende.
TEXTNAMEN = frozenset({"text", "system_prompt", "prompttext", "prompt_text"})

#: Aufrufe, deren Ergebnis nachweislich **kein** Prompttext mehr ist.
#:
#: `f"{len(text)}"` ist eine Zahl und keine Interpolation; das Werkzeug meldet so
#: die Laenge eines importierten Prompts. Die Ausnahme ist bewusst genau eine —
#: jede weitere waere ein Loch, das jemand spaeter breiter macht.
UNGEFAEHRLICHE_HUELLEN = frozenset({"len"})


def traegt_prompttext(quelle: str, name: str = "<quelle>") -> bool:
    """Bekommt diese Datei Prompttext in die Hand?"""
    baum = ast.parse(quelle, filename=name)
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.ImportFrom) and knoten.module in PROMPTMODULE:
            return True
        if isinstance(knoten, ast.Import) and any(
            alias.name in PROMPTMODULE for alias in knoten.names
        ):
            return True
        if isinstance(knoten, ast.Name) and knoten.id in PROMPTNAMEN:
            return True
        if isinstance(knoten, ast.Attribute) and knoten.attr in PROMPTNAMEN:
            return True
        if isinstance(knoten, ast.arg) and knoten.arg in PROMPTNAMEN:
            return True
    return False


def prompttragende_dateien() -> list[pathlib.Path]:
    """Der geprueffte Bereich, aus dem Code berechnet statt aufgezaehlt."""
    return [
        datei
        for datei in python_dateien("app", "tools")
        if traegt_prompttext(datei.read_text(encoding="utf-8"), str(datei))
    ]


def formatierungsaufrufe(quelle: str, name: str = "<quelle>") -> list[str]:
    """Aufrufe von `.format()` & Co. im **ausgefuehrten** Code.

    Docstrings duerfen ueber `.format()` sprechen — genau das tun sie hier und in
    `app/storage/promptspeicher.py` ausfuehrlich. Deshalb ueber den AST und nicht
    ueber den Text.
    """
    baum = ast.parse(quelle, filename=name)
    return [
        knoten.func.attr
        for knoten in ast.walk(baum)
        if isinstance(knoten, ast.Call)
        and isinstance(knoten.func, ast.Attribute)
        and knoten.func.attr in VERBOTENE_FORMATIERER
    ]


def stringmodul_importe(quelle: str, name: str = "<quelle>") -> list[str]:
    """Importe des `string`-Moduls — `string.Template` waere ein Formatierer."""
    baum = ast.parse(quelle, filename=name)
    return [
        ast.unparse(knoten)
        for knoten in ast.walk(baum)
        if isinstance(knoten, ast.Import | ast.ImportFrom)
        and "string" in ast.unparse(knoten).split()
    ]


def prompttext_in_f_strings(quelle: str, name: str = "<quelle>") -> list[str]:
    """f-Strings, die einen Prompttext einsetzen — Interpolation anders geschrieben."""
    baum = ast.parse(quelle, filename=name)
    treffer: list[str] = []
    for knoten in ast.walk(baum):
        if not isinstance(knoten, ast.FormattedValue):
            continue
        if _prompttextnamen(knoten.value):
            treffer.append(ast.unparse(knoten.value))
    return treffer


def prompttext_in_verkettung(quelle: str, name: str = "<quelle>") -> list[str]:
    """Verkettungen ueber einem Prompttext — Interpolation in ihrer aeltesten Form.

    **Die Luecke, die der Review zu Auftrag 30 belegt hat** (B-7): Der
    Systemprompt liess sich mit `prompt.text + "\n\n" + canvas` aus Quelldaten
    zusammensetzen, ohne dass eine dieser Wachen anschlug. Rot wurden nur die
    sechs Verhaltenstests — sie tragen den Fall, aber sie tragen ihn an einer
    anderen Stelle: Sie pruefen **einen** Aufruf, diese Datei prueft die
    **Form** jeder prompttragenden Datei. Genau der Unterschied war der Grund,
    die AST-Pruefung ueberhaupt zu bauen.

    Erkannt werden drei Schreibweisen desselben Vorgangs, alle mit einem
    Prompttextnamen auf einer Seite:

    | Form | Beispiel |
    |---|---|
    | `+` | `prompt.text + canvas` |
    | `+=` | `system_prompt += zusatz` |
    | `%` | `text % {"aufgabe": x}` |

    `.join()` steht nicht darunter und braucht es nicht: Sein Ergebnis entsteht
    aus einer Liste, und der Prompttext darin ist dieselbe `+`-Verkettung eine
    Ebene tiefer — geprueft wird deshalb der **Ausdruck**, nicht der Aufruf.
    Ein `"".join([prompt.text, canvas])` faellt heute keiner Regel dieser Datei
    auf; das steht in den bekannten Luecken des Modulkopfs.

    Dieselbe Ausnahme wie bei den f-Strings: `len(text) + 1` ist Arithmetik ueber
    einer Zahl und keine Verkettung.
    """
    baum = ast.parse(quelle, filename=name)
    treffer: list[str] = []
    for knoten in ast.walk(baum):
        if (
            isinstance(knoten, ast.BinOp)
            and isinstance(knoten.op, ast.Add | ast.Mod)
            and (_prompttextnamen(knoten.left) or _prompttextnamen(knoten.right))
        ):
            treffer.append(ast.unparse(knoten))
        elif (
            isinstance(knoten, ast.AugAssign)
            and isinstance(knoten.op, ast.Add)
            and (_prompttextnamen(knoten.target) or _prompttextnamen(knoten.value))
        ):
            treffer.append(ast.unparse(knoten).strip())
    return treffer


def _prompttextnamen(ausdruck: ast.expr) -> set[str]:
    """Die Prompttextnamen in einem eingesetzten Ausdruck."""
    if (
        isinstance(ausdruck, ast.Call)
        and isinstance(ausdruck.func, ast.Name)
        and ausdruck.func.id in UNGEFAEHRLICHE_HUELLEN
    ):
        return set()
    gefunden: set[str] = set()
    for teil in ast.walk(ausdruck):
        if isinstance(teil, ast.Name) and teil.id in TEXTNAMEN:
            gefunden.add(teil.id)
        elif isinstance(teil, ast.Attribute) and teil.attr in TEXTNAMEN:
            gefunden.add(teil.attr)
    return gefunden


@contextlib.contextmanager
def beobachte_dateizugriffe() -> Iterator[list[str]]:
    """Zeichnet jeden Dateizugriff auf, den Python-Code in diesem Block macht.

    **Aufzeichnend und nicht blockierend.** Ein Waechter, der wirft, liefe mitten
    im Block auf, und pytest muesste den Traceback rendern, waehrend der Zugriff
    auf Quelldateien noch abgefangen ist — der Fehlerbericht waere dann selbst
    ein Fehler. Aufgezeichnet wird also, geprueft danach.

    SQLite oeffnet seine Datei auf C-Ebene und taucht hier bewusst nicht auf: Der
    Nachweis gilt dem **Python-Code** des Resolvers, und der ist es, der einen
    Pfad aus einer Kennung machen koennte.
    """
    beruehrt: list[str] = []
    echt_open = builtins.open
    echt_path_open = pathlib.Path.open
    echt_read_text = pathlib.Path.read_text
    echt_read_bytes = pathlib.Path.read_bytes

    def merke_open(datei, *args, **kwargs):  # type: ignore[no-untyped-def]
        beruehrt.append(f"open({datei})")
        return echt_open(datei, *args, **kwargs)

    def merke_path_open(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        beruehrt.append(f"Path.open({self})")
        return echt_path_open(self, *args, **kwargs)

    def merke_read_text(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        beruehrt.append(f"Path.read_text({self})")
        return echt_read_text(self, *args, **kwargs)

    def merke_read_bytes(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        beruehrt.append(f"Path.read_bytes({self})")
        return echt_read_bytes(self, *args, **kwargs)

    builtins.open = merke_open
    pathlib.Path.open = merke_path_open
    pathlib.Path.read_text = merke_read_text
    pathlib.Path.read_bytes = merke_read_bytes
    try:
        yield beruehrt
    finally:
        builtins.open = echt_open
        pathlib.Path.open = echt_path_open
        pathlib.Path.read_text = echt_read_text
        pathlib.Path.read_bytes = echt_read_bytes


def lege_die_prompts_an(datenbank: Datenbank) -> Promptspeicher:
    """One prompt per running module — three until modules B and C were removed,
    module A's alone since; a version of b or c is refused by the store."""
    speicher = Promptspeicher(datenbank)
    for modul in ACTIVE_PROMPT_MODULES:
        speicher.schreibe_fassung(
            prompt_id=f"prompt-{modul}", modul=modul, text=f"Systemtext {modul}", jetzt=JETZT
        )
    return speicher


class TestDieTexteWandernByteGenau:
    """Kriterium 4."""

    def test_there_is_one_prompt_per_running_module_to_check(self) -> None:
        """Sonst liefe die Schleife unten ueber nichts und waere trotzdem gruen.

        Three until modules B and C were removed; one since, and never none.
        """
        assert set(MODUL_JE_PROMPT.values()) == set(ACTIVE_PROMPT_MODULES)
        assert len(MODUL_JE_PROMPT) == 1

    @pytest.mark.parametrize("prompt_id", sorted(MODUL_JE_PROMPT), ids=sorted(MODUL_JE_PROMPT))
    def test_der_hash_der_zeile_ist_der_hash_der_datei(
        self, datenbank: Datenbank, prompt_id: str
    ) -> None:
        datei = PROMPTS / f"{prompt_id}.md"
        text = datei.read_text(encoding="utf-8")
        speicher = Promptspeicher(datenbank)

        speicher.schreibe_fassung(
            prompt_id=prompt_id, modul=MODUL_JE_PROMPT[prompt_id], text=text, jetzt=JETZT
        )
        zeile = PromptResolver(datenbank).fuer_modul(MODUL_JE_PROMPT[prompt_id])

        assert zeile.text == text
        assert zeile.hash == inhalts_hash(text)
        # Dieselbe Rechnung wie vor dem Umzug (sha256 ueber die UTF-8-Bytes),
        # damit sich ein Transkript von damals mit einem von heute vergleichen
        # laesst. Der dateibasierte Lader, gegen den das bis Auftrag 28 geprueft
        # wurde, gibt es nicht mehr — die Rechnung steht ausgeschrieben da.
        import hashlib

        assert zeile.hash == hashlib.sha256(text.encode("utf-8")).hexdigest()

    def test_kein_zeichen_geht_beim_umzug_verloren(self, datenbank: Datenbank) -> None:
        """Auch fuehrende und abschliessende Leerzeilen und CRLF ueberleben."""
        text = "\n\r\n  Zeile mit Rand  \n\ttab\n\nUmlaute: aeoeue Ae Oe Ue ss\n\n"
        Promptspeicher(datenbank).schreibe_fassung(
            prompt_id="rand", modul="a", text=text, jetzt=JETZT
        )

        assert PromptResolver(datenbank).fuer_modul("a").text == text


class TestDerResolverInterpoliertNicht:
    """Kriterium 5, mit Gegenprobe."""

    def test_platzhaltersyntax_bleibt_text(self, datenbank: Datenbank) -> None:
        Promptspeicher(datenbank).schreibe_fassung(
            prompt_id="platzhalter", modul="a", text=PLATZHALTERTEXT, jetzt=JETZT
        )

        gelesen = PromptResolver(datenbank).fuer_modul("a").text

        assert gelesen == PLATZHALTERTEXT
        assert "{aufgabe}" in gelesen
        assert "{{aufgabe}}" in gelesen
        assert "%s" in gelesen
        assert "$VARIABLE" in gelesen

    def test_die_gegenprobe_wuerde_auffallen(self, datenbank: Datenbank) -> None:
        """Was ein interpolierender Resolver getan haette — und dass er es nicht tut.

        Ohne diese Zeile bewiese der Test darueber nur, dass der Text irgendetwas
        enthaelt. Hier steht, wie das Ergebnis aussaehe, wenn jemand `.format()`
        einbaute: Die Platzhalter waeren weg oder der Aufruf waere geplatzt.
        """
        Promptspeicher(datenbank).schreibe_fassung(
            prompt_id="platzhalter", modul="a", text=PLATZHALTERTEXT, jetzt=JETZT
        )
        gelesen = PromptResolver(datenbank).fuer_modul("a").text

        with pytest.raises((KeyError, IndexError, ValueError)):
            gelesen.format(aufgabe="EINGESCHLEUST")
        assert "EINGESCHLEUST" not in gelesen

    def test_kein_formatierungsaufruf_im_ausgefuehrten_code(self) -> None:
        """Auf AST-Ebene: keine prompttragende Datei formatiert einen Prompttext.

        Geprueft wird der **ausgefuehrte** Code; Docstrings duerfen ueber
        `.format()` sprechen, denn genau das tun sie hier ausfuehrlich.
        """
        for datei in prompttragende_dateien():
            quelle = datei.read_text(encoding="utf-8")

            assert not formatierungsaufrufe(quelle, str(datei)), (
                f"{datei.relative_to(BAUM)} ruft "
                f"{formatierungsaufrufe(quelle, str(datei))} auf"
            )
            assert not stringmodul_importe(quelle, str(datei)), (
                f"{datei.relative_to(BAUM)}: {stringmodul_importe(quelle, str(datei))}"
            )

    def test_kein_prompttext_wird_je_in_einen_f_string_gegeben(self) -> None:
        """Ein f-String ueber dem Text waere Interpolation mit anderer Schreibweise."""
        for datei in prompttragende_dateien():
            treffer = prompttext_in_f_strings(datei.read_text(encoding="utf-8"), str(datei))

            assert not treffer, f"{datei.relative_to(BAUM)}: f-String ueber {treffer}"

    def test_kein_prompttext_wird_je_verkettet(self) -> None:
        """Auftrag 30a §8: dieselbe Interpolation, nur aelter geschrieben.

        Bis hierher deckte die AST-Wache `.format()`, `string.Template` und
        f-Strings — und liess `prompt.text + canvas` durch. Der Review zu 30 hat
        es an `rueckfrage/service.py` vorgefuehrt: sechs rote Verhaltenstests,
        aber diese Wache blieb gruen.
        """
        for datei in prompttragende_dateien():
            treffer = prompttext_in_verkettung(datei.read_text(encoding="utf-8"), str(datei))

            assert not treffer, f"{datei.relative_to(BAUM)}: Verkettung {treffer}"


class TestDieWacheDecktDenRichtigenBereich:
    """Host-Review 27, H-5 — der Punkt mit dem groessten Wert.

    Die AST-Pruefung deckte zwei Dateien. Auftrag 28 setzt den Resolver in
    `composition.py` und `service.py` ein; ein `.format()` ueber einem Prompttext
    waere dort nicht aufgefallen. Die Wache muss stehen, **bevor** der Code
    entsteht, den sie bewacht — also wird die Menge nicht aufgezaehlt, sondern
    aus dem Code berechnet.
    """

    def test_die_pruefung_laeuft_ueber_wirkliche_dateien(self) -> None:
        """Die Schranke: keine der AST-Pruefungen laeuft ueber einer leeren Menge.

        Der Name dieses Tests ist derselbe geblieben, weil Bericht 27 §16.2 sich
        darauf beruft; seine Aussage ist nur staerker geworden.
        """
        dateien = prompttragende_dateien()

        assert len(dateien) >= 12
        assert {str(datei.relative_to(BAUM)) for datei in dateien} >= IMMER_GEPRUEFT

    def test_die_einsatzstellen_der_fachmodule_sind_darunter(self) -> None:
        """Namentlich, damit ein Rueckbau der Menge auffaellt und nicht durchgeht.

        Bis Auftrag 30 stand hier `app/oracle/service.py` — die eine Stelle, an
        der Modul B und C ihren Prompt holten. Danach holte jedes Fachmodul
        seinen selbst; since the cut of modules B and C module A is the one left.
        """
        gedeckt = {str(datei.relative_to(BAUM)) for datei in prompttragende_dateien()}

        assert "app/oracle/composition.py" in gedeckt
        assert "app/oracle/aufgabe/service.py" in gedeckt

    def test_eine_datei_ohne_prompttext_faellt_heraus(self) -> None:
        """Sonst waere „prompttragend" nur ein anderes Wort fuer „alle Dateien".

        Die Aussage der Auswahl ist, dass sie **auswaehlt**: Ein Test, der eine
        Eigenschaft ueber dem ganzen Baum behauptet, sagt nichts darueber, wo sie
        gilt — und waere beim ersten `"{}".format(x)` in einer Logzeile rot.
        """
        gedeckt = {str(datei.relative_to(BAUM)) for datei in prompttragende_dateien()}
        alle = {str(datei.relative_to(BAUM)) for datei in python_dateien("app", "tools")}

        assert "app/core/config.py" not in gedeckt
        assert "app/storage/datenbank.py" not in gedeckt
        assert len(gedeckt) < len(alle)

    def test_die_erkennung_greift_am_import_und_am_namen(self) -> None:
        """Die Auswahlregel selbst, an Quelltext statt an Dateien geprueft."""
        assert traegt_prompttext("from app.oracle.prompts import Prompttext\n")
        assert traegt_prompttext("import app.storage.promptspeicher\n")
        assert traegt_prompttext("def f(system_prompt: str) -> None:\n    pass\n")
        assert traegt_prompttext("resolver = PromptResolver(db)\n")
        assert traegt_prompttext("x = zeile.system_prompt\n")

        assert not traegt_prompttext("x = 1 + 2\n")
        assert not traegt_prompttext("import json\n\nlogger.info('%s', x)\n")

    def test_die_formatierungspruefung_wuerde_wirklich_anschlagen(self) -> None:
        """Die Gegenprobe zur Wache selbst.

        Eine Pruefung, die aus Versehen nie greift, sieht von aussen genauso aus
        wie eine bestandene. Deshalb steht hier, was sie faende — mit
        Quelltextschnipseln statt mit einer Aenderung an einer echten Datei.
        """
        assert formatierungsaufrufe('vorlage.format(aufgabe="x")\n') == ["format"]
        assert formatierungsaufrufe("vorlage.format_map(werte)\n") == ["format_map"]
        assert formatierungsaufrufe("schablone.substitute(werte)\n") == ["substitute"]
        assert stringmodul_importe("import string\n") == ["import string"]
        assert stringmodul_importe("from string import Template\n")

        # Und die Gegenrichtung: ein Docstring, der ueber `.format()` spricht,
        # ist kein Aufruf. Genau davon lebt die Dokumentation dieser Dateien.
        assert formatierungsaufrufe('"""Kein .format() hier."""\n') == []
        assert stringmodul_importe('"""Wort ueber string und Template."""\n') == []

    def test_die_f_string_pruefung_trifft_den_text_und_nicht_seine_laenge(self) -> None:
        """Die eine Ausnahme, benannt und begrenzt.

        `f"{len(text)}"` ist eine Zahl — so meldet `tools/datenbank` die Laenge
        eines importierten Prompts. `f"{text}"` und jede Zerlegung davon sind
        Interpolation.
        """
        assert prompttext_in_f_strings('s = f"{text}"\n') == ["text"]
        assert prompttext_in_f_strings('s = f"{zeile.text}"\n') == ["zeile.text"]
        assert prompttext_in_f_strings('s = f"{text[:20]}"\n') == ["text[:20]"]
        assert prompttext_in_f_strings('s = f"Anweisung: {system_prompt}"\n')

        assert prompttext_in_f_strings('s = f"{len(text)} Zeichen"\n') == []
        assert prompttext_in_f_strings('s = f"{zeile.hash}"\n') == []

    def test_die_verkettungspruefung_trifft_genau_die_drei_schreibweisen(self) -> None:
        """Die Gegenprobe zur neuen Regel — in beide Richtungen.

        Ohne die untere Haelfte waere „findet keine Verkettung" auch dann wahr,
        wenn die Regel gar nichts findet. Und ohne sie waere nicht belegt, dass
        die Regel im Baum ohne Falschmeldung bleibt: Sie greift auf `text`,
        einen sehr gewoehnlichen Namen — deshalb steht `laenge = len(text) + 1`
        ausdruecklich als **kein** Treffer darunter.
        """
        assert prompttext_in_verkettung('s = prompt.text + canvas\n') == [
            "prompt.text + canvas"
        ]
        assert prompttext_in_verkettung('s = "Anweisung: " + system_prompt\n')
        assert prompttext_in_verkettung('system_prompt += zusatz\n')
        assert prompttext_in_verkettung('s = text % {"aufgabe": x}\n')

        # Kein Prompttext im Spiel, also kein Treffer.
        assert prompttext_in_verkettung('s = kopf + fuss\n') == []
        assert prompttext_in_verkettung('n = 1 + 2\n') == []
        # Arithmetik ueber der **Laenge** ist keine Verkettung — dieselbe
        # Ausnahme wie bei den f-Strings, und dieselbe Begruendung.
        assert prompttext_in_verkettung("laenge = len(text) + 1\n") == []
        # Und ein Docstring, der ueber Verkettung spricht, ist keine.
        assert prompttext_in_verkettung('"""Nie prompt.text + canvas schreiben."""\n') == []


class TestGenauEineAktiveZeileJeModul:
    """Kriterium 6, beide Faelle."""

    def test_der_normalfall(self, datenbank: Datenbank) -> None:
        lege_die_prompts_an(datenbank)
        aktive = PromptResolver(datenbank).alle_aktiven()

        assert set(aktive) == set(ACTIVE_PROMPT_MODULES)
        assert [zeile.version for zeile in aktive.values()] == [1]

    def test_keine_aktive_zeile_ist_ein_fehler(self, datenbank: Datenbank) -> None:
        lege_die_prompts_an(datenbank)
        datenbank.ausfuehren("UPDATE prompts SET active = 0 WHERE module = 'a'")

        with pytest.raises(PromptError, match="keine aktive Promptzeile"):
            PromptResolver(datenbank).fuer_modul("a")

    def test_zwei_aktive_zeilen_sind_ein_fehler(self, datenbank: Datenbank) -> None:
        """Welche laeuft, ist kein Ratespiel."""
        speicher = lege_die_prompts_an(datenbank)
        speicher.schreibe_fassung(
            prompt_id="prompt-a", modul="a", text="Zweite Fassung", jetzt=JETZT
        )
        # Von Hand am Speicher vorbei: Genau so entstuende der Zustand auch im
        # Betrieb — mit einem SQLite-Werkzeug, nicht ueber `aktiviere()`.
        datenbank.ausfuehren("UPDATE prompts SET active = 1 WHERE module = 'a'")

        with pytest.raises(PromptError, match="2 aktive Promptzeilen"):
            PromptResolver(datenbank).fuer_modul("a")

    def test_aktivieren_schaltet_die_geschwister_ab(self, datenbank: Datenbank) -> None:
        speicher = lege_die_prompts_an(datenbank)
        zweite = speicher.schreibe_fassung(
            prompt_id="prompt-a", modul="a", text="Zweite Fassung", jetzt=JETZT
        )

        aktiv = PromptResolver(datenbank).fuer_modul("a")

        assert aktiv.version == zweite.version == 2
        assert aktiv.text == "Zweite Fassung"

    def test_eine_neue_fassung_ist_ein_insert_und_kein_update(
        self, datenbank: Datenbank
    ) -> None:
        """Eine Datei wird ueberschrieben, eine Zeile wird danebengelegt."""
        speicher = lege_die_prompts_an(datenbank)
        speicher.schreibe_fassung(prompt_id="prompt-a", modul="a", text="neu", jetzt=JETZT)

        fassungen = PromptResolver(datenbank).fassungen("prompt-a")

        assert [zeile.version for zeile in fassungen] == [1, 2]
        assert fassungen[0].text == "Systemtext a"
        assert [zeile.active for zeile in fassungen] == [False, True]

    def test_derselbe_text_erzeugt_keine_zweite_fassung(self, datenbank: Datenbank) -> None:
        """Sonst waere jeder wiederholte Import eine neue Zeile ohne neuen Inhalt."""
        speicher = lege_die_prompts_an(datenbank)
        speicher.schreibe_fassung(
            prompt_id="prompt-a", modul="a", text="Systemtext a", jetzt=JETZT
        )

        assert len(PromptResolver(datenbank).fassungen("prompt-a")) == 1


class TestDieUnversehrtheit:
    def test_eine_zeile_mit_falschem_hash_wird_abgewiesen(
        self, datenbank: Datenbank
    ) -> None:
        """Sonst waere jedes Transkript, das sie nennt, eine falsche Auskunft."""
        lege_die_prompts_an(datenbank)
        datenbank.ausfuehren("UPDATE prompts SET text = 'heimlich geaendert' WHERE module = 'a'")

        with pytest.raises(PromptError, match="Hash"):
            PromptResolver(datenbank).fuer_modul("a")

    def test_ein_leerer_text_wird_abgewiesen(self, datenbank: Datenbank) -> None:
        with pytest.raises(PromptError, match="leer"):
            Promptspeicher(datenbank).schreibe_fassung(
                prompt_id="leer", modul="a", text="   \n", jetzt=JETZT
            )

    def test_ein_unbekanntes_modul_wird_abgewiesen(self, datenbank: Datenbank) -> None:
        with pytest.raises(PromptError, match="Unbekanntes Modul"):
            PromptResolver(datenbank).fuer_modul("d")


class TestDieTabelleIstDieAllowlist:
    """§3.2: Ein Primaerschluessel ist kein Pfad."""

    def test_ein_unbekannter_schluessel_findet_nichts_und_verlaesst_kein_verzeichnis(
        self, datenbank: Datenbank
    ) -> None:
        """Beide Haelften des Namens, beide wirklich geprueft (Review 27, H-3).

        Hier stand bis 27a `assert not (tmp_path / "etc").exists()` — eine Zeile,
        die nie fehlschlagen konnte, weil der Resolver dieses Verzeichnis nie
        angefasst haette. Die **Aussage** war richtig, nur trug dieser Test sie
        nicht, und ein Test, der etwas behauptet, was er nicht prueft, ist
        schlimmer als keiner: Er besetzt den Platz.

        Jetzt wird die Eigenschaft selbst gemessen — jeder Dateizugriff des
        Python-Codes waehrend der drei Aufrufe wird mitgeschrieben.
        """
        lege_die_prompts_an(datenbank)
        resolver = PromptResolver(datenbank)

        with beobachte_dateizugriffe() as beruehrt:
            # Ein Pfad als Kennung ist hier schlicht eine Kennung, die es nicht gibt.
            fassungen = resolver.fassungen("../../etc/passwd")
            nach_hash = resolver.nach_hash("nicht-vorhanden")
            aktiv = resolver.fuer_modul("a").text

        assert fassungen == []
        assert nach_hash is None
        assert aktiv == "Systemtext a"
        assert beruehrt == []

    def test_der_beobachter_wuerde_einen_zugriff_wirklich_bemerken(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Die Gegenprobe zum Beobachter — sonst ersetzte eine vakuose Zeile die andere.

        Genau der Fehler aus H-3 in neuer Verkleidung: Ein Waechter, der nichts
        sieht, weil er nicht hinsieht, liefert dieselbe gruene Zeile wie einer,
        der nichts zu sehen bekam.
        """
        datei = tmp_path / "beute.txt"
        datei.write_text("etwas", encoding="utf-8")

        with beobachte_dateizugriffe() as beruehrt:
            datei.read_text(encoding="utf-8")
            # `open` ausdruecklich und nicht `Path.read_text`: Der Beobachter
            # muss beide Wege sehen, sonst deckt er den halben Nachweis.
            with open(datei, encoding="utf-8") as offen:
                offen.read()

        # Drei Eintraege und nicht zwei: `Path.read_text` oeffnet intern
        # `Path.open`, also sieht der Beobachter beide Ebenen. Das ist die
        # gewollte Richtung — lieber einmal zu viel als einen Weg zu wenig.
        assert len(beruehrt) == 3
        assert any(eintrag.startswith("Path.read_text(") for eintrag in beruehrt)
        assert any(eintrag.startswith("Path.open(") for eintrag in beruehrt)
        assert any(eintrag.startswith("open(") for eintrag in beruehrt)
        assert all(str(datei) in eintrag for eintrag in beruehrt)

    def test_der_hash_findet_die_zeile(self, datenbank: Datenbank) -> None:
        """Der Weg des Transkriptschreibers: Er hat nur den gesendeten Text."""
        lege_die_prompts_an(datenbank)

        gefunden = PromptResolver(datenbank).nach_hash(inhalts_hash("Systemtext a"))

        assert gefunden is not None
        assert gefunden.prompt_id == "prompt-a"
        assert gefunden.module == "a"
        assert gefunden.version == 1
