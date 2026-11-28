"""Die Schranke aus `tests/baum.py` — geprüft, nicht zugesagt.

Eine Schranke, die nur dasteht, ist selbst wieder eine Zusage: Sie könnte am
falschen Wert vergleichen, die leere Menge durchlassen oder aus Versehen nie
erreicht werden. Diese Datei lässt sie deshalb gegen ein wirklich leeres und
gegen ein halb gefülltes Verzeichnis laufen und hält fest, dass sie abbricht,
statt eine leere Liste zu liefern (Auftrag 22a, Kriterium 4).

Dazu kommt die Eigenschaft, um die es dem Auftrag eigentlich geht: dass es im
Host **keine zweite** Sammelstelle mehr gibt und keine cwd-relative Wurzel — in
der positiven Form aus Auftrag 22a §3.3, die bei leerer Menge von selbst rot
wird.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from tests.baum import (
    BAUM,
    BODEN,
    MINDESTENS,
    UnplausibleGrundmengeError,
    empfohlene_schranke,
    python_dateien,
    sammle,
    verfallsgrenze,
)


class TestDieSchrankeGreift:
    def test_ein_leeres_verzeichnis_bricht_ab(self, tmp_path: pathlib.Path) -> None:
        """Der Kernfall: keine leere Liste, sondern ein Abbruch.

        Ohne diesen Nachweis wäre die Schranke genau das, was sie verhindern
        soll — eine Aussage über eine Menge, die niemand nachgesehen hat.
        """
        leer = tmp_path / "leer"
        leer.mkdir()

        with pytest.raises(UnplausibleGrundmengeError, match="0 Python-Dateien"):
            sammle(tmp_path, "leer", mindestens=1)

    def test_ein_fehlender_ordner_bricht_ab(self, tmp_path: pathlib.Path) -> None:
        """Die Verkleidung, in der der Fehler beim Arbeitsverzeichnis auftritt.

        `pathlib.Path("app")` aus dem Elternverzeichnis ist kein Verzeichnis —
        und `rglob` darauf wirft nicht, sondern liefert nichts.
        """
        with pytest.raises(UnplausibleGrundmengeError, match="kein Verzeichnis"):
            sammle(tmp_path, "gibtesnicht", mindestens=1)

    def test_eine_halb_weggefallene_menge_bricht_ab(self, tmp_path: pathlib.Path) -> None:
        """Nicht nur leer: auch zu klein ist stumm, nur unauffälliger."""
        ordner = tmp_path / "halb"
        ordner.mkdir()
        (ordner / "eins.py").write_text("x = 1\n", encoding="utf-8")

        with pytest.raises(UnplausibleGrundmengeError, match="mindestens 4"):
            sammle(tmp_path, "halb", mindestens=4)

    def test_eine_ausreichende_menge_kommt_durch(self, tmp_path: pathlib.Path) -> None:
        """Die Gegenrichtung — sonst bewiese der Abbruch nur, dass sie immer wirft."""
        ordner = tmp_path / "voll"
        (ordner / "tief").mkdir(parents=True)
        (ordner / "eins.py").write_text("x = 1\n", encoding="utf-8")
        (ordner / "tief" / "zwei.py").write_text("y = 2\n", encoding="utf-8")
        (ordner / "keine.txt").write_text("nicht python\n", encoding="utf-8")

        assert [pfad.name for pfad in sammle(tmp_path, "voll", mindestens=2)] == [
            "eins.py",
            "zwei.py",
        ]

    def test_ein_bereich_ohne_untergrenze_laesst_sich_nicht_sammeln(self) -> None:
        """Wer eine neue Sammelstelle baut, muss die Zahl nennen."""
        with pytest.raises(UnplausibleGrundmengeError, match="ohne Untergrenze"):
            python_dateien("app/gibtesnicht")

    def test_gar_kein_bereich_laesst_sich_erst_recht_nicht_sammeln(self) -> None:
        """Der Fall, den `python_dateien()` bis Auftrag 28a wortlos durchliess.

        `python_dateien(*CODEBEREICHE)` mit geleertem `CODEBEREICHE` lieferte
        eine leere Liste, und `test_module_boundaries.py` prueefte die
        OCR-Trennungsinvariante danach ueber **null** Dateien — bei unveraenderter
        Testzahl (Host-Review 28, W-1b). Die Schleife prueft jeden **genannten**
        Bereich; „gar keiner genannt" hat sie nie geprueft.
        """
        with pytest.raises(UnplausibleGrundmengeError, match="ohne Bereich"):
            python_dateien()

    @pytest.mark.parametrize("bereich", sorted(MINDESTENS))
    def test_jeder_bereich_erreicht_heute_seine_untergrenze(self, bereich: str) -> None:
        """Sonst wäre die Suite ab dem nächsten Umbau grün ohne Grund — oder rot
        ohne Grund. Die Zahlen in `MINDESTENS` sind damit an den Baum gebunden.
        """
        assert len(python_dateien(bereich)) >= MINDESTENS[bereich]

    def test_es_gibt_ueberhaupt_bereiche_zu_pruefen(self) -> None:
        """Die Schranke über der Parametrisierung selbst.

        `MINDESTENS` ist die Grundmenge der beiden Tests darüber und darunter.
        Geleert liefen sie über nichts — und weil `python_dateien` dann für jeden
        Aufrufer laut abbricht, fiele es hier zwar auch anderswo auf, aber nicht
        an der Stelle, an der es steht.

        Nine since the cut of modules B and C: their two packages left the tree,
        and with them their two entries.
        """
        assert len(MINDESTENS) >= 9


class TestKeineSchrankeVerfaellt:
    """Host-Review 27, W-3: Eine Schranke, die nicht mitwächst, ist auf dem Weg
    zurück zur leeren Menge.

    Am 2026-09-05 lagen sechs von zehn Bereichen unter ihrer eigenen Regel; die
    schwerste Abweichung war `app/storage` mit der Schranke 2 bei elf Dateien —
    das Paket, das Auftrag 27 gerade angelegt hatte. Die Zahlen sind dieselben
    geblieben, während der Bestand sich mehr als verdoppelte, und niemandem fiel
    es auf, weil alle Prüfungen weiterhin grün waren.

    Die Herleitung der Form — ein Viertel und nicht die Hälfte — steht im
    Modulkopf von `tests/baum.py`.
    """

    @pytest.mark.parametrize("bereich", sorted(MINDESTENS))
    def test_keine_schranke_haelt_weniger_als_ein_viertel_ihres_bereichs(
        self, bereich: str
    ) -> None:
        schranke = MINDESTENS[bereich]
        bestand = len(python_dateien(bereich))

        assert bestand <= verfallsgrenze(schranke), (
            f"{bereich}: Schranke {schranke} bei {bestand} Dateien — sie haelt "
            f"weniger als ein Viertel des Bestands und ueberlebte damit, dass die "
            f"Haelfte des Bereichs wegfaellt. Nach der Regel aus tests/baum.py "
            f"gehoert dort {empfohlene_schranke(bestand)}."
        )

    @pytest.mark.parametrize("bereich", sorted(MINDESTENS))
    def test_keine_schranke_liegt_unter_dem_boden(self, bereich: str) -> None:
        """Ein Paket ist mehr als sein `__init__.py`."""
        assert MINDESTENS[bereich] >= BODEN

    def test_die_regel_rechnet_wie_sie_es_beschreibt(self) -> None:
        """Die Wache selbst, an ihren eigenen Zahlen geprüft.

        Ohne diese Zeilen wäre die Verfallsgrenze eine Formel, die niemand
        nachgerechnet hat — und eine Wache, die aus Versehen nie greift, ist
        genau die stumme Prüfung, gegen die diese Datei steht.
        """
        assert empfohlene_schranke(60) == 30
        assert empfohlene_schranke(9) == 4
        assert empfohlene_schranke(3) == BODEN  # der Boden greift, nicht die Hälfte
        assert empfohlene_schranke(0) == BODEN

        # Der Fall aus dem Review, mit den Zahlen von damals: Schranke 2,
        # Bestand 11 — die Wache hätte ihn gemeldet.
        assert verfallsgrenze(2) < 11
        # Und der Fall, der sie nicht auslösen darf: dieselbe Schranke, ein
        # Bereich, der nach der Regel gerade erst gewachsen ist.
        assert verfallsgrenze(2) >= 4


class TestDieWurzelHaengtNichtAmArbeitsverzeichnis:
    def test_die_baumwurzel_traegt_den_host(self) -> None:
        """`BAUM` ist der Hostbaum selbst — unabhängig davon, wo `pytest` startete."""
        assert BAUM.is_absolute()
        assert (BAUM / "app" / "main.py").is_file()
        assert (BAUM / "pyproject.toml").is_file()
        assert BAUM.name == "tutor-intelligence-host"

    def test_die_sammlung_ist_vom_arbeitsverzeichnis_unabhaengig(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Die Eigenschaft dieses Auftrags, direkt geprüft.

        Vor Auftrag 22a lieferte dieselbe Sammlung aus der Hostwurzel 56 Dateien
        und aus jedem anderen Verzeichnis null.
        """
        aus_dem_host = python_dateien("app", "tools")

        monkeypatch.chdir(tmp_path)
        aus_der_fremde = python_dateien("app", "tools")

        assert aus_der_fremde == aus_dem_host
        assert len(aus_dem_host) >= MINDESTENS["app"] + MINDESTENS["tools"]


class TestEsGibtNurEineSammelstelle:
    """Die Bauform aus §3.3: eine positive Zusicherung über eine exakte Menge.

    Sie wird bei leerer Grundmenge von selbst rot und braucht deshalb keine
    zweite Schranke über sich.
    """

    def test_ueber_dateien_wird_nur_in_tests_baum_gesammelt(self) -> None:
        """`rglob`/`glob` steht im ganzen Testbaum an genau einer Stelle.

        Der Befund B-1 ist zweimal in derselben Codebasis aufgetreten, in
        unterschiedlicher Verkleidung. Eine dritte Verkleidung hätte hier keinen
        Platz mehr: Wer sammelt, sammelt über `tests/baum.py` — mit Wurzel aus
        `__file__` und mit Untergrenze.
        """
        stellen = {
            str(datei.relative_to(BAUM / "tests"))
            for datei in python_dateien("tests")
            if _attributnamen(datei) & {"rglob", "glob"}
        }

        assert stellen == {"baum.py"}

    def test_kein_test_leitet_einen_pfad_aus_dem_arbeitsverzeichnis_ab(self) -> None:
        """`pathlib.Path("app/core/middleware.py")` heißt: „was auch immer gerade
        das Arbeitsverzeichnis ist". Aus der Hostwurzel richtig, sonst nicht.
        """
        schuldige = {
            str(datei.relative_to(BAUM / "tests")): namen
            for datei in python_dateien("tests")
            if (namen := _relative_pfadliterale(datei))
        }

        assert schuldige == {}


def _attributnamen(datei: pathlib.Path) -> set[str]:
    """Alle Attributzugriffe einer Datei — `x.rglob(...)` ergibt `rglob`.

    Über den AST und nicht über den Text, damit ein Vorkommen im Fließtext eines
    Docstrings nicht mitzählt: Diese Datei selbst spricht über `rglob`, ohne es
    aufzurufen.
    """
    baum = ast.parse(datei.read_text(encoding="utf-8"), filename=str(datei))
    return {
        knoten.attr for knoten in ast.walk(baum) if isinstance(knoten, ast.Attribute)
    }


def _relative_pfadliterale(datei: pathlib.Path) -> list[str]:
    """`pathlib.Path("…")`-Aufrufe mit einem relativen Literal als Argument.

    `Path(__file__)`, `Path(tmp_path / …)` und jede berechnete Form bleiben
    draußen — sie hängen nicht am Arbeitsverzeichnis. Ein absolutes Literal
    ebenfalls: es wäre falsch, aber nicht *still* falsch.
    """
    baum = ast.parse(datei.read_text(encoding="utf-8"), filename=str(datei))
    treffer: list[str] = []
    for knoten in ast.walk(baum):
        if not isinstance(knoten, ast.Call) or not knoten.args:
            continue
        gerufen = ast.unparse(knoten.func)
        if gerufen not in ("pathlib.Path", "Path"):
            continue
        erstes = knoten.args[0]
        if (
            isinstance(erstes, ast.Constant)
            and isinstance(erstes.value, str)
            and not erstes.value.startswith("/")
        ):
            treffer.append(erstes.value)
    return treffer
