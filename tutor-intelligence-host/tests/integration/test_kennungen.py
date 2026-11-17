"""**`oracleSessionId` ist hochentropisch und opak.**

Warum das eine eigene Testdatei rechtfertigt: Im Agent-Realm ist die
`oracleSessionId` der **Selektor der Sitzung**. Wer sie erraten kann, braucht
nur noch das Secret — und wer beides hat, bekommt die Musterlösung. Ihre
Ratbarkeit wäre also eine zweite Angriffsfläche neben dem Secret, und zwar eine,
die man einer Kennung nicht ansieht.

## Was „opak" hier heißt

Kein Zähler, kein Zeitstempel, kein ableitbarer Teil. Aus einer bekannten
Kennung darf sich keine andere errechnen lassen. Genau das prüfen die Tests
unten — nicht, dass die Kennung „zufällig aussieht", sondern dass die
naheliegenden Ableitungen **nicht** funktionieren.

## Warum nicht `SequenceIdFactory`

Die Tests des Hosts benutzen absichtlich fortlaufende Kennungen (`sol_0001`),
weil sie damit exakt prüfen können. Das ist richtig — und macht es umso
wichtiger, dass ein Test die **Betriebs**-Fabrik prüft. Sonst belegte die ganze
Suite nur die Eigenschaften der Attrappe.
"""

from __future__ import annotations

import ast
import math
import pathlib
import re
from collections import Counter
from itertools import pairwise

import pytest

from app.core.ids import RandomIdFactory, SequenceIdFactory
from app.main import create_app
from app.storage.datenbank import Datenbank
from tests.baum import python_dateien

#: So viele Kennungen werden erzeugt. Groß genug, dass eine Kollision oder ein
#: eingeschränkter Zeichenraum auffiele, klein genug für einen schnellen Lauf.
STICHPROBE = 5_000

#: Zeichenraum von `secrets.token_urlsafe`.
#: **`sol_` seit Auftrag 30.** Bis dahin stand hier `ora_` — das Praefix der
#: Oracle-Sitzung. Es gibt keine Sitzung mehr (Redesign §9.1), und ein Test, der
#: die Betriebsfabrik an einem Praefix prueft, das der Betrieb nicht mehr
#: vergibt, prueft eine Zeichenkette statt einer Eigenschaft. `sol_` ist die
#: Kennung, die **waehrend** einer Anfrage entsteht: die Fassung, die Modul B
#: oder Modul C schreibt.
URLSAFE = re.compile(r"^sol_[A-Za-z0-9_-]+$")

#: Untergrenze der Entropie in Bit.
#:
#: 128 Bit ist das übliche Sicherheitsniveau für ein nicht erratbares Token und
#: liegt weit jenseits jedes Rateangriffs — auch ohne Ratengrenze, die es
#: zusätzlich gibt.
MIN_ENTROPIE_BIT = 128


def erzeuge(anzahl: int = STICHPROBE) -> list[str]:
    """Kennungen aus der **Betriebs**-Fabrik, nicht aus der Testattrappe."""
    fabrik = RandomIdFactory()
    return [fabrik.new_id("sol") for _ in range(anzahl)]


class TestOpakUndEindeutig:
    def test_alle_kennungen_sind_verschieden(self) -> None:
        kennungen = erzeuge()

        assert len(set(kennungen)) == len(kennungen)

    def test_der_zeichenraum_ist_url_sicher_und_voll_ausgeschoepft(self) -> None:
        """Ein eingeschränkter Zeichenraum wäre weniger Entropie als behauptet."""
        kennungen = erzeuge()

        assert all(URLSAFE.match(kennung) for kennung in kennungen)

        rumpf = "".join(kennung.removeprefix("sol_") for kennung in kennungen)
        # base64url hat 64 Zeichen; `-` und `_` sind selten, deshalb wird nur
        # gefordert, dass der grosse Rest wirklich vorkommt.
        assert len(set(rumpf)) >= 60, sorted(set(rumpf))

    def test_die_laenge_ist_konstant_und_verraet_nichts(self) -> None:
        """Wäre die Länge variabel, trüge sie selbst eine Information."""
        assert len({len(kennung) for kennung in erzeuge(500)}) == 1

    def test_es_steckt_kein_zaehler_darin(self) -> None:
        """Die naheliegendste Schwäche: aufsteigende oder benachbarte Werte.

        Geprüft wird nicht „sieht nicht nach Zähler aus", sondern die
        Eigenschaft selbst: Zwei aufeinanderfolgende Kennungen haben keinen
        gemeinsamen Anfang, der über den Zufall hinausginge, und die Folge ist
        weder auf- noch absteigend sortiert.
        """
        kennungen = erzeuge(1_000)

        assert kennungen != sorted(kennungen)
        assert kennungen != sorted(kennungen, reverse=True)

        laengster_gemeinsamer_anfang = 0
        for vorher, nachher in pairwise(kennungen):
            a = vorher.removeprefix("sol_")
            b = nachher.removeprefix("sol_")
            gemeinsam = 0
            for links, rechts in zip(a, b, strict=False):
                if links != rechts:
                    break
                gemeinsam += 1
            laengster_gemeinsamer_anfang = max(laengster_gemeinsamer_anfang, gemeinsam)

        # Bei echtem Zufall ueber 64 Zeichen ist ein gemeinsamer Anfang von vier
        # Zeichen bei 1000 Paaren praktisch ausgeschlossen (~1 zu 16 Millionen je
        # Paar). Ein Zaehler oder Zeitstempel haette dagegen einen langen
        # gemeinsamen Anfang.
        assert laengster_gemeinsamer_anfang < 4, laengster_gemeinsamer_anfang

    def test_es_steckt_kein_zeitstempel_darin(self) -> None:
        """Ein Zeitstempel verriete, wann die Sitzung entstand — und grenzte
        den Suchraum eines Ratenden drastisch ein.

        Zwei Stichproben werden unmittelbar nacheinander erzeugt. Steckte die
        Zeit darin, hätten die Kennungen jeder Stichprobe untereinander mehr
        gemeinsam als mit denen der anderen.
        """
        erste = {kennung.removeprefix("sol_")[:6] for kennung in erzeuge(300)}
        zweite = {kennung.removeprefix("sol_")[:6] for kennung in erzeuge(300)}

        assert not (erste & zweite), sorted(erste & zweite)

    def test_die_entropie_reicht_wirklich(self) -> None:
        """Nicht behauptet, sondern gerechnet.

        Die Zeichenverteilung wird gegen die Gleichverteilung gehalten. Ein
        Generator, der nur einen Teil des Zeichenraums benutzt oder Zeichen
        ungleich zieht, fiele hier auf — und zwar bevor jemand die Zahl 128 im
        Docstring glaubt.
        """
        rumpf = "".join(kennung.removeprefix("sol_") for kennung in erzeuge())
        haeufigkeit = Counter(rumpf)
        gesamt = len(rumpf)

        shannon = -sum(
            (anzahl / gesamt) * math.log2(anzahl / gesamt) for anzahl in haeufigkeit.values()
        )
        laenge = len(erzeuge(1)[0].removeprefix("sol_"))

        assert shannon > 5.9, shannon  # log2(64) = 6.0
        assert shannon * laenge >= MIN_ENTROPIE_BIT, (shannon, laenge)


class TestDieFabrikKannNichtSchwachGebautWerden:
    def test_zu_wenig_entropie_wird_abgelehnt(self) -> None:
        """Eine Untergrenze im Code, nicht nur in der Vorgabe.

        Die Vorgabe zu ändern ist ein Handgriff. Ohne diese Schranke wäre
        „hochentropisch" eine Eigenschaft des Aufrufers statt der Fabrik.
        """
        with pytest.raises(ValueError, match="entropy_bytes"):
            RandomIdFactory(entropy_bytes=8)

    def test_die_vorgabe_liegt_auf_dem_ueblichen_sicherheitsniveau(self) -> None:
        assert len(RandomIdFactory().new_id("sol")) == len(RandomIdFactory(16).new_id("sol"))


class TestDerBetriebBenutztDieRichtigeFabrik:
    def test_die_app_faellt_auf_die_zufallsfabrik_zurueck(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """`SequenceIdFactory` ist für Tests. Im Betrieb wäre sie eine Katastrophe:
        `sol_0002` ist die zweite Fassung des Prozesses, und `sol_0001` die erste.
        """
        from app.core.config import Settings

        app = create_app(
            Settings(
                environment="test",
                db_path=str(eingerichteter_pfad),
                cors_allow_origins=["http://localhost:5173"],
            )
        )

        assert isinstance(app.state.id_factory, RandomIdFactory)

    def test_die_sequenzfabrik_kommt_in_app_und_tools_nicht_vor(self) -> None:
        """Sie darf ausschließlich in `tests/` benutzt werden.

        Die Grundmenge kommt seit Auftrag 22a aus `tests/baum.py`. Vorher stand
        hier `pathlib.Path(wurzel)` — aus der Hostwurzel 56 Dateien, aus jedem
        anderen Arbeitsverzeichnis null, und dieser Test grün ohne zu prüfen
        (Host-Review 21+22 §5.1).
        """
        for datei in python_dateien("app", "tools"):
            baum = ast.parse(datei.read_text(encoding="utf-8"))
            aufrufe = {
                ast.unparse(knoten.func)
                for knoten in ast.walk(baum)
                if isinstance(knoten, ast.Call)
            }
            assert SequenceIdFactory.__name__ not in aufrufe, datei

    async def test_eine_echte_loesungskennung_traegt_so_eine_kennung(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Der Weg, den der Betrieb wirklich geht — nicht nur die Fabrik allein.

        Bis Auftrag 30 stand hier die `oracleSessionId`. Es gibt keine Sitzung
        mehr (Redesign §9.1); die Kennungen, die der Betrieb erzeugt, sind die
        von `exercises`, `subexercises` und `solutions`. Geprueft wird die
        einzige davon, die **waehrend** einer Anfrage entsteht: die Fassung, die
        Modul B oder C schreibt.
        """
        from datetime import UTC, datetime

        from app.storage.inhalte import Inhalte
        from tests.oracle import builders

        fabrik = RandomIdFactory()
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        zeile = Inhalte(eingerichtete_datenbank).schreibe_loesung(
            loesung_id=fabrik.new_id("sol"),
            teilaufgabe_id=teil.id,
            solution_md="## Final answer\n\n$x = 2$\n",
            origin="reconsult",
            jetzt=datetime(2026, 9, 8, 12, 0, tzinfo=UTC),
        )

        assert URLSAFE.match(zeile.id)
        assert len(zeile.id.removeprefix("sol_")) >= 22
