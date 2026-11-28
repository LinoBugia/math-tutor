"""Die Wache: keine Grundmenge im Testbaum ohne Kardinalitätsschranke.

Die Erkennungsregel, ihre Begründung und ihre bekannten Lücken stehen im Kopf von
`tests/grundmengen.py`. Diese Datei führt sie über den Baum, sichert **sich
selbst** gegen die leere Menge und prüft die Regel an erfundenem Quelltext in
beide Richtungen.

Warum eine Wache und nicht drei weitere `assert len(...)`-Zeilen: Auftrag 28a §2.2.
Dieselbe Fehlerklasse ist siebenmal aufgetreten und siebenmal einzeln behoben
worden. Die Zeilen sind trotzdem nachgetragen — sie sind das, was diese Wache
durchsetzt, und ohne sie wäre sie rot.
"""

from __future__ import annotations

import pytest

from tests.baum import BAUM, python_dateien
from tests.grundmengen import Analyse, analysiere

#: Grundmengen, die **bewusst** ohne Kardinalitätsschranke stehen dürfen.
#:
#: `(modul.punktname, NAME) -> Grund`. Jede Ausnahme trägt ihren Grund, und die
#: Liste bleibt kurz — eine wachsende Ausnahmeliste ist die nächste Verkleidung
#: desselben Fehlers (Auftrag 28a §2.2). Sie ist heute **leer**, und
#: `test_die_ausnahmeliste_ist_leer` hält das fest: Wer eine Ausnahme einträgt,
#: ändert diese Zahl sichtbar.
#:
#: Eine Abbildung und keine Liste, damit sie über `in` benutzt wird statt über
#: eine Comprehension: Eine iterierte Ausnahmeliste wäre nach der Regel dieser
#: Datei selbst eine Grundmenge und bräuchte eine Schranke — die es für sie nicht
#: geben kann, weil sie leer sein **soll**.
AUSNAHMEN: dict[tuple[str, str], str] = {}

#: Wie viele Faelle je Modul aus **Literalen** in `@pytest.mark.parametrize`
#: entstehen — die achte Erscheinung, gezaehlt statt verboten.
#:
#: Die Herleitung steht im Kopf von `tests/grundmengen.py`. Kurz: Ein Literal in
#: der Parametrisierung kann keine Schranke tragen, weil es keinen Namen hat.
#: Ein Element weniger ist dort ein Fall weniger und **kein Laut** — der Review
#: zu Auftrag 30 hat `"oracle/rueckfrage"` gestrichen und bekam 0 rot bei 1330
#: passed (B-8).
#:
#: **Diese Zahlen verbieten nichts.** Die meisten Stellen zaehlen Faelle auf und
#: keine Grundmengen; sie zu Konstanten zu machen waere Laerm. Was die Zahlen
#: erzwingen, ist die **Handlung**: Wer einen Fall hinzufuegt oder wegnimmt,
#: aendert hier eine Ziffer, und die Aenderung steht im Diff. Wer sie nicht
#: aendern will, macht aus dem Literal eine Konstante mit Schranke — dann faellt
#: die Zeile hier weg und die Regel oben uebernimmt.
#:
#: Ein Modul ohne Eintrag hat kein Literal in einer Parametrisierung. Die drei
#: Stellen aus Auftrag 30 sind deshalb hier nicht mehr zu finden: Sie sind seit
#: Auftrag 30a `BILDFREIE_PAKETE`, `BILDFREIE_BLOCKBAUER` und
#: `GELOESCHTE_DATEIEN`.
LITERALE_PARAMETRISIERUNGEN: dict[str, int] = {
    "tests.contract.test_betreiberdoku": 11,
    # Neu mit Auftrag 31: die drei Stichprobenwerte, an denen die
    # Betriebsanleitung zeigt, dass ihre Werterkennung ueberhaupt greift.
    "tests.contract.test_betriebsanleitung": 3,
    "tests.contract.test_grundmengen_tragen_schranken": 12,
    "tests.contract.test_module_boundaries": 3,
    "tests.integration.test_aufgabenrouten": 3,
    # Neu mit Auftrag 31: die zwei Doku-Pfade, die von aussen nicht erreichbar
    # sein duerfen (`/openapi.json`, `/docs`).
    "tests.integration.test_aussenweg": 2,
    "tests.integration.test_betriebsbereitschaft": 2,
    "tests.integration.test_error_paths": 3,
    "tests.integration.test_realm_grenze": 18,
    "tests.integration.test_settings_env": 5,
    "tests.oracle.test_anthropic_provider": 22,
    "tests.oracle.test_aufgabe_modul": 4,
    "tests.oracle.test_einzellauf": 4,
    # Since the cut of modules B and C: the two archived modules the command
    # line refuses.
    "tests.oracle.test_einzellauf_kostendeckel": 2,
    "tests.oracle.test_http_transport": 5,
    # New with order W1-02: the refusals of `POST /save-solution` (missing and
    # empty fields, inadmissible ids, wrong secrets, absent class lists).
    "tests.oracle.test_save_solution": 20,
    "tests.oracle.test_zeitschichten": 3,
    # New with order W1-02: what the CHECKs of migration step 12 refuse.
    "tests.storage.test_agent_origin_migration": 6,
    "tests.storage.test_datenbank_und_migration": 4,
}

#: Untergrenzen der Wache über sich selbst.
#:
#: Sie sind nach derselben Regel gewählt wie die Zahlen in `tests/baum.py`: rund
#: die Hälfte des heutigen Bestands, nach unten gerundet. Der Fehler, gegen den
#: sie stehen, ist der **Totalausfall** der Erkennung — ein umbenanntes
#: AST-Feld, ein geändertes Sammelverfahren, ein leerer Baum —, und der nimmt
#: nicht drei von vierzig weg, sondern alle.
MINDESTENS_TESTDATEIEN = 37  # 2026-09-06: 75
MINDESTENS_KONSTANTEN = 26  # 2026-09-06: 53
MINDESTENS_GRUNDMENGEN = 10  # 2026-09-06: 20

#: Konstanten, an denen die Wache beweist, dass sie **sieht**, was sie sucht.
#:
#: Eine Positivprobe je Rolle. Ohne sie hiesse „keine ungesicherte Grundmenge
#: gefunden" nur, dass die Erkennung nichts findet — dieselbe Zweideutigkeit,
#: gegen die diese Datei überhaupt geschrieben ist.
POSITIVPROBEN = (
    ("tests.contract.test_zielpolitik_ist_fort", "ZIELPOLITIK", "parametrize"),
    ("tests.contract.test_module_boundaries", "CODEBEREICHE", "star"),
    ("tests.integration.test_realm_grenze", "CORS_HEADER", "comprehension"),
    ("tests.integration.test_error_paths", "VERBOTEN", "for"),
)


def _punktname(pfad: object) -> str:
    from pathlib import Path

    rel = Path(str(pfad)).relative_to(BAUM).with_suffix("")
    teile = list(rel.parts)
    if teile[-1] == "__init__":
        teile.pop()
    return ".".join(teile)


def analyse_des_testbaums() -> Analyse:
    """Die Analyse über `tests/` — mit der Untergrenze aus `tests/baum.py`."""
    dateien = python_dateien("tests")
    return analysiere(
        {_punktname(datei): datei.read_text(encoding="utf-8") for datei in dateien}
    )


class TestDieWacheBewachtSichSelbst:
    """Ohne diese Klasse wäre die Wache über einem leeren Baum grün.

    Genau das ist der Fehler, den sie meldet — sie ihn selbst begehen zu lassen
    wäre die Pointe, auf die dieses Projekt verzichten kann (Auftrag 28a §2.2).
    """

    def test_sie_sieht_ueberhaupt_testdateien(self) -> None:
        assert len(python_dateien("tests")) >= MINDESTENS_TESTDATEIEN

    def test_sie_findet_ueberhaupt_sammlungskonstanten(self) -> None:
        assert len(analyse_des_testbaums().konstanten) >= MINDESTENS_KONSTANTEN

    def test_sie_findet_ueberhaupt_grundmengen(self) -> None:
        assert len(analyse_des_testbaums().grundmengen) >= MINDESTENS_GRUNDMENGEN

    def test_es_gibt_ueberhaupt_positivproben(self) -> None:
        assert len(POSITIVPROBEN) == 4

    @pytest.mark.parametrize(("modul", "name", "rolle"), POSITIVPROBEN)
    def test_sie_erkennt_eine_bekannte_grundmenge(
        self, modul: str, name: str, rolle: str
    ) -> None:
        """Je Rolle eine Konstante, von der bekannt ist, dass sie eine ist."""
        treffer = [
            menge
            for menge in analyse_des_testbaums().grundmengen
            if menge.modul == modul and menge.name == name
        ]

        assert treffer, f"{modul}.{name} nicht als Grundmenge erkannt"
        assert rolle in treffer[0].rollen, f"{modul}.{name}: Rolle {rolle} nicht erkannt"

    def test_die_positivproben_decken_jede_rolle_ab(self) -> None:
        from tests.grundmengen import ROLLEN

        assert {probe[2] for probe in POSITIVPROBEN} == set(ROLLEN)

    def test_die_namen_sind_baumweit_eindeutig(self) -> None:
        """Sonst könnte die Schranke der einen Konstante die andere decken.

        Die Auflösung über `from tests.x import NAME` ordnet einen Fund dem
        definierenden Modul zu; ein Name, der in zwei Dateien ohne Import
        vorkommt, würde in beiden getrennt geführt — die Schranke aber wird
        baumweit gesammelt. Solange die Namen eindeutig sind, kann das nicht
        auseinandergehen.
        """
        namen = [name for _, name in analyse_des_testbaums().konstanten]

        assert len(namen) == len(set(namen)), sorted(
            name for name in namen if namen.count(name) > 1
        )


class TestKeineGrundmengeOhneSchranke:
    def test_jede_grundmenge_traegt_eine_kardinalitaetsschranke(self) -> None:
        offen = [
            menge.ort + f" rollen={list(menge.rollen)}"
            for menge in analyse_des_testbaums().ungesichert
            if (menge.modul, menge.name) not in AUSNAHMEN
        ]

        assert not offen, (
            "Grundmenge ohne Kardinalitaetsschranke — geleert verschwaende die "
            "Zusicherung lautlos. Erwartet wird ein `assert len(NAME) == n` "
            "(n >= 1) in derselben Suite:\n  " + "\n  ".join(offen)
        )

    def test_die_ausnahmeliste_ist_leer(self) -> None:
        """Eine wachsende Ausnahmeliste heisst, dass die Regel nicht stimmt."""
        assert len(AUSNAHMEN) == 0, sorted(AUSNAHMEN.items())


class TestKeinLiteralInDerParametrisierungOhneZahl:
    """Die achte Erscheinung, geschlossen (Auftrag 30a §9, Host-Review 30 B-8).

    Die Klasse darueber deckt Grundmengen **mit** Namen. Diese hier deckt die
    Form, in der eine Grundmenge gar keinen bekommt — und damit auch keinen Ort
    fuer eine Schranke.

    Die Zahl ist die Schranke. Sie sagt nicht, dass ein Literal falsch ist; sie
    sagt, dass sein Verschwinden eine Handlung sein muss.
    """

    def test_die_zahl_der_literalfaelle_stimmt_je_modul(self) -> None:
        """Ein Fall weniger ist ab jetzt ein Laut.

        Als Gleichheit ueber der ganzen Abbildung und nicht je Modul einzeln:
        Ein Modul, das seine Literale komplett verliert, verschwindet aus der
        gemessenen Abbildung — eine Pruefung je bekanntem Modul saehe das nicht.
        """
        gemessen = analyse_des_testbaums().literalfaelle

        assert gemessen == LITERALE_PARAMETRISIERUNGEN, (
            "Die Zahl der Faelle aus Literalen in `@pytest.mark.parametrize` hat "
            "sich geaendert. Ein Fall weniger ist eine Zusicherung weniger und "
            "sonst lautlos (Host-Review 30, B-8). Trage die neue Zahl ein — oder "
            "mach aus dem Literal eine Konstante mit Kardinalitaetsschranke, dann "
            "faellt die Zeile hier weg.\n"
            f"  gemessen:  {sorted(gemessen.items())}\n"
            f"  erwartet:  {sorted(LITERALE_PARAMETRISIERUNGEN.items())}"
        )

    def test_die_zaehlung_sieht_ueberhaupt_literale(self) -> None:
        """Die Schranke gegen den Totalausfall der Zaehlung selbst.

        Ohne sie waere die Gleichheit darueber gruen, sobald beide Seiten leer
        sind — und leer werden sie, wenn jemand die Erkennung bricht. Genau
        dieselbe Wette, gegen die diese ganze Datei geschrieben ist.
        """
        assert len(LITERALE_PARAMETRISIERUNGEN) >= 10
        assert sum(LITERALE_PARAMETRISIERUNGEN.values()) >= 50

    def test_die_drei_stellen_aus_auftrag_30_sind_konstanten_geworden(self) -> None:
        """Die andere Haelfte von §9, an ihrem Ergebnis geprueft.

        `test_zielpolitik_ist_fort` hatte neun Dateipfade als Literal;
        `test_module_boundaries` hatte zwei Listen zu je zwei Elementen. Nach der
        Umstellung traegt das erste Modul gar kein Literal mehr, und das zweite
        nur noch die drei Faelle, die es vorher schon hatte.
        """
        gemessen = analyse_des_testbaums().literalfaelle

        assert "tests.contract.test_zielpolitik_ist_fort" not in gemessen
        assert gemessen["tests.contract.test_module_boundaries"] == 3

    def test_die_regel_erkennt_ein_literal_und_verwechselt_es_nicht(self) -> None:
        """Die Gegenprobe an erfundenem Quelltext — beide Richtungen.

        Oben: das Literal wird gezaehlt. Unten: eine Konstante ist keines (sie
        faellt unter die Regel mit Namen und Schranke), und eine Comprehension
        ueber einer Konstante auch nicht — ihre Quelle **hat** einen Namen.
        """
        literal = (
            "import pytest\n"
            "@pytest.mark.parametrize('x', ['a', 'b', 'c'])\n"
            "def test_x(x):\n"
            "    assert x\n"
        )
        analyse = analysiere({"tests.erfunden": literal})
        assert analyse.literalfaelle == {"tests.erfunden": 3}
        assert analyse.literalmengen[0].groesse == 3

        ueber_konstante = (
            "import pytest\n"
            "QUELLE = ('a', 'b')\n"
            "@pytest.mark.parametrize('x', QUELLE)\n"
            "def test_x(x):\n"
            "    assert x\n"
            "def test_schranke():\n"
            "    assert len(QUELLE) == 2\n"
        )
        assert analysiere({"tests.e": ueber_konstante}).literalfaelle == {}

        ueber_comprehension = (
            "import pytest\n"
            "QUELLE = ('a', 'b')\n"
            "@pytest.mark.parametrize('x', [w for w in QUELLE])\n"
            "def test_x(x):\n"
            "    assert x\n"
            "def test_schranke():\n"
            "    assert len(QUELLE) == 2\n"
        )
        assert analysiere({"tests.e": ueber_comprehension}).literalfaelle == {}


class TestDieRegelSelbst:
    """Die Gegenprobe an erfundenem Quelltext — beide Richtungen.

    An erfundenem und nicht am echten Baum: Eine Regel, die nur an dem geprüft
    wird, wogegen sie heute grün ist, ist nicht geprüft.
    """

    UNGESICHERT = (
        "import pytest\n"
        "QUELLE = ('a', 'b')\n"
        "@pytest.mark.parametrize('x', QUELLE)\n"
        "def test_x(x):\n"
        "    assert x\n"
    )

    def test_eine_neue_parametrisierungsquelle_ohne_schranke_wird_gemeldet(self) -> None:
        analyse = analysiere({"tests.erfunden": self.UNGESICHERT})

        assert [menge.name for menge in analyse.ungesichert] == ["QUELLE"]
        assert analyse.grundmengen[0].rollen == ("parametrize",)

    def test_dieselbe_quelle_mit_schranke_wird_nicht_gemeldet(self) -> None:
        gesichert = self.UNGESICHERT + "def test_grundmenge():\n    assert len(QUELLE) == 2\n"

        assert analysiere({"tests.erfunden": gesichert}).ungesichert == ()

    def test_eine_schranke_gegen_null_zaehlt_nicht(self) -> None:
        """`assert len(X) == 0` ist keine Schranke, sondern das Gegenteil."""
        untauglich = self.UNGESICHERT + "def test_leer():\n    assert len(QUELLE) == 0\n"

        assert [menge.name for menge in analysiere({"tests.e": untauglich}).ungesichert] == [
            "QUELLE"
        ]

    def test_ein_laengenvergleich_zweier_mengen_zaehlt_nicht(self) -> None:
        """Der Fall, an dem der erste Entwurf dieser Datei danebenlag.

        `assert len(a) == len(RECONSULT_FIXTURES)` (`test_evals.py:393`) ist über
        einer leeren Menge `0 == 0` und sichert nichts.
        """
        untauglich = self.UNGESICHERT + (
            "def test_gleich(andere):\n    assert len(andere) == len(QUELLE)\n"
        )

        assert [menge.name for menge in analysiere({"tests.e": untauglich}).ungesichert] == [
            "QUELLE"
        ]

    @pytest.mark.parametrize(
        ("schranke", "gilt"),
        [
            ("assert len(QUELLE) == 2", True),
            ("assert len(QUELLE) >= 1", True),
            ("assert len(QUELLE) > 0", True),
            ("assert len(QUELLE) != 0", True),
            ("assert 2 == len(QUELLE)", True),
            ("assert 1 <= len(QUELLE)", True),
            ("assert len(QUELLE) >= 0", False),
            ("assert len(QUELLE) == 0", False),
            ("assert len(QUELLE) <= 5", False),
        ],
    )
    def test_welche_vergleiche_als_schranke_gelten(self, schranke: str, gilt: bool) -> None:
        quelle = self.UNGESICHERT + f"def test_s():\n    {schranke}\n"

        assert (analysiere({"tests.e": quelle}).ungesichert == ()) is gilt

    @pytest.mark.parametrize(
        ("form", "rolle"),
        [
            ("def test_a():\n    [x for x in QUELLE]\n", "comprehension"),
            ("def test_b():\n    \n    for x in QUELLE:\n        pass\n", "for"),
            ("def test_c():\n    print(*QUELLE)\n", "star"),
        ],
    )
    def test_jede_der_vier_rollen_wird_erkannt(self, form: str, rolle: str) -> None:
        quelle = "QUELLE = ('a', 'b')\n" + form

        analyse = analysiere({"tests.e": quelle})

        assert analyse.grundmengen[0].rollen == (rolle,)
        assert analyse.ungesichert

    def test_eine_konstante_ohne_rolle_ist_keine_grundmenge(self) -> None:
        """Vergleichswerte sind keine Grundmengen — sie werden geprüft, nicht durchlaufen.

        `CANVASIMAGE_ORTE` in `test_zielpolitik_ist_fort.py` ist so eine: Sie
        steht rechts von einem `==`, und eine geleerte Menge macht diesen
        Vergleich **rot**. Sie braucht deshalb keine Schranke, und die Wache
        meldet sie nicht.
        """
        quelle = "ORTE = {'a'}\ndef test_x():\n    assert finde() == ORTE\n"

        assert analysiere({"tests.e": quelle}).grundmengen == ()

    def test_die_schranke_darf_in_einem_anderen_modul_stehen(self) -> None:
        """`MINDESTENS` steht in `tests/baum.py`, seine Schranke in `test_baum.py`."""
        quellen = {
            "tests.quelle": "QUELLE = ('a', 'b')\n",
            "tests.test_quelle": (
                "from tests.quelle import QUELLE\n"
                "def test_x():\n"
                "    for x in QUELLE:\n"
                "        assert x\n"
                "def test_grundmenge():\n"
                "    assert len(QUELLE) == 2\n"
            ),
        }

        analyse = analysiere(quellen)

        assert [menge.modul for menge in analyse.grundmengen] == ["tests.quelle"]
        assert analyse.ungesichert == ()
