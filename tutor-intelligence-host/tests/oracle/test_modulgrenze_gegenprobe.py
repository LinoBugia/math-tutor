"""Gegenprobe zu den Modulgrenzen (Auftrag 21 §7.5).

Ein Invariantentest, der nur grün ist, beweist nichts. Er könnte an der
falschen Stelle suchen, einen leeren Ordner durchlaufen oder eine Bedingung
prüfen, die ohnehin niemand verletzen kann.

Diese Datei zeigt deshalb für jede Grenze aus
`tests/contract/test_module_boundaries.py`, **welche Manipulation welchen Test
rot macht**. Die Manipulation findet auf einer Kopie im temporären
Verzeichnis statt; der echte Baum wird nicht angefasst.

Gearbeitet wird gegen dieselben Prüffunktionen, die auch im Contracttest
laufen — nicht gegen nachgebaute. Eine nachgebaute Prüfung bewiese nur, dass
die Kopie funktioniert.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from tests.baum import BAUM, python_dateien
from tests.contract.test_module_boundaries import (
    BILDNAMEN,
    importierte_module,
    modulnamen,
)

WURZEL = BAUM / "app" / "oracle"


def schreibe(pfad: pathlib.Path, quelle: str) -> pathlib.Path:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(quelle, encoding="utf-8")
    return pfad


class TestDieGrenzeAB:
    """A importiert B nicht, B importiert A nicht."""

    def test_die_echte_lage_ist_sauber(self) -> None:
        for datei in python_dateien("app/oracle/solver"):
            assert not [
                name
                for name in importierte_module(datei)
                if name.startswith("app.oracle.exercise")
            ]

    def test_ein_import_von_a_nach_b_wird_erkannt(self, tmp_path: pathlib.Path) -> None:
        """Manipulation: `solver/service.py` importiert Modul A."""
        datei = schreibe(
            tmp_path / "solver" / "service.py",
            "from app.oracle.exercise import ExerciseModule\n",
        )

        treffer = {
            name
            for name in importierte_module(datei)
            if name.startswith("app.oracle.exercise")
        }

        assert treffer == {"app.oracle.exercise"}

    def test_ein_import_von_b_nach_a_wird_erkannt(self, tmp_path: pathlib.Path) -> None:
        """Manipulation: `exercise/service.py` importiert Modul B."""
        datei = schreibe(
            tmp_path / "exercise" / "service.py",
            "from app.oracle.solver import SolverModule\n",
        )

        treffer = {
            name
            for name in importierte_module(datei)
            if name.startswith("app.oracle.solver")
        }

        assert treffer == {"app.oracle.solver"}


class TestModulBKenntKeinBild:
    """Die Eigenschaft, die B billig und ohne Vision wiederholbar macht."""

    def test_die_echte_lage_ist_sauber(self) -> None:
        for datei in python_dateien("app/oracle/solver"):
            assert not modulnamen(datei) & BILDNAMEN

    @pytest.mark.parametrize(
        ("beschreibung", "quelle", "erwartet"),
        [
            (
                "ein Import des Bildvertrags",
                "from app.oracle.models import CanvasImage\n",
                "CanvasImage",
            ),
            (
                "ein Import des Bildblocks",
                "from app.oracle.provider import ImageBlock\n",
                "ImageBlock",
            ),
            (
                "der gesamte Eingabevertrag, der das Bild als Pflichtfeld traegt",
                "from app.oracle.models import OracleInput\n",
                "OracleInput",
            ),
            (
                "ein Feld namens canvas_image",
                "def solve(canvas_image):\n    return canvas_image\n",
                "canvas_image",
            ),
            (
                "ein durchgereichtes base64 unter anderem Namen",
                "def solve(daten):\n    return daten.data_base64\n",
                "data_base64",
            ),
            (
                "ein Wire-Name als Zeichenkette",
                'FELD = "dataBase64"\n',
                "dataBase64",
            ),
            (
                "der Blockbauer von Modul A",
                "from app.oracle.user_content import build_exercise_blocks\n",
                "build_exercise_blocks",
            ),
        ],
    )
    def test_jede_manipulation_wird_erkannt(
        self, tmp_path: pathlib.Path, beschreibung: str, quelle: str, erwartet: str
    ) -> None:
        datei = schreibe(tmp_path / "solver" / "service.py", quelle)

        treffer = modulnamen(datei) & BILDNAMEN

        assert erwartet in treffer, f"{beschreibung} blieb unbemerkt"


class TestDerBlockbauerVonB:
    """Der eine Pfad, über den ein Bild in Modul B gelangen könnte."""

    def test_die_echte_funktion_ist_bildfrei(self) -> None:
        quelle = _funktionsrumpf(WURZEL / "user_content.py", "build_solver_blocks")

        for verboten in ("ImageBlock", "CanvasImage", "OracleInput", "data_base64"):
            assert verboten not in quelle

    def test_ein_bildblock_im_rumpf_wird_erkannt(self, tmp_path: pathlib.Path) -> None:
        """Manipulation: `build_solver_blocks` haengt einen `ImageBlock` an."""
        datei = schreibe(
            tmp_path / "user_content.py",
            "def build_solver_blocks(*, exercise_markdown, bild):\n"
            "    return [ImageBlock(media_type='image/png', data_base64=bild)]\n",
        )

        quelle = _funktionsrumpf(datei, "build_solver_blocks")

        assert "ImageBlock" in quelle

    def test_ein_bild_in_der_signatur_wird_erkannt(self, tmp_path: pathlib.Path) -> None:
        """Manipulation: Das Bild kommt als Parameter herein."""
        datei = schreibe(
            tmp_path / "user_content.py",
            "def build_solver_blocks(*, exercise_markdown, canvas_image: CanvasImage):\n"
            "    return []\n",
        )

        quelle = _funktionsrumpf(datei, "build_solver_blocks")

        assert "CanvasImage" in quelle


class TestNurEineStelleBautBildbloecke:
    def test_eine_zweite_stelle_wuerde_auffallen(self, tmp_path: pathlib.Path) -> None:
        """Manipulation: irgendeine Moduldatei baut selbst einen `ImageBlock`."""
        datei = schreibe(
            tmp_path / "solver" / "service.py",
            "def solve():\n    return ImageBlock(media_type='image/png', data_base64='x')\n",
        )

        baum = ast.parse(datei.read_text(encoding="utf-8"))
        gefunden = any(
            isinstance(knoten, ast.Call)
            and isinstance(knoten.func, ast.Name)
            and knoten.func.id == "ImageBlock"
            for knoten in ast.walk(baum)
        )

        assert gefunden


def _funktionsrumpf(datei: pathlib.Path, name: str) -> str:
    """Signatur und Rumpf einer Funktion, ohne ihren Docstring."""
    baum = ast.parse(datei.read_text(encoding="utf-8"), filename=str(datei))
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.FunctionDef) and knoten.name == name:
            rumpf = [
                eintrag
                for eintrag in knoten.body
                if not (
                    isinstance(eintrag, ast.Expr) and isinstance(eintrag.value, ast.Constant)
                )
            ]
            return ast.unparse(knoten.args) + "\n" + "\n".join(
                ast.unparse(eintrag) for eintrag in rumpf
            )
    raise AssertionError(f"{name} nicht gefunden")
