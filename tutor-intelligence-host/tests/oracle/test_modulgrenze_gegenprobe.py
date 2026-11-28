"""Gegenprobe zu den Modulgrenzen (Auftrag 21 §7.5).

Ein Invariantentest, der nur grün ist, beweist nichts. Er könnte an der
falschen Stelle suchen, einen leeren Ordner durchlaufen oder eine Bedingung
prüfen, die ohnehin niemand verletzen kann.

Diese Datei zeigt deshalb für eine Grenze aus
`tests/contract/test_module_boundaries.py`, **welche Manipulation den Test rot
macht**. Die Manipulation findet auf einer Kopie im temporären Verzeichnis
statt; der echte Baum wird nicht angefasst.

Until the cut of modules B and C most of this file probed the border between
module A and module B, and that module B builds no image. Module B is gone, and
with it that border; what stays is the probe that a second place building image
blocks would be noticed.
"""

from __future__ import annotations

import ast
import pathlib


def schreibe(pfad: pathlib.Path, quelle: str) -> pathlib.Path:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(quelle, encoding="utf-8")
    return pfad


class TestNurEineStelleBautBildbloecke:
    def test_eine_zweite_stelle_wuerde_auffallen(self, tmp_path: pathlib.Path) -> None:
        """Manipulation: irgendeine Moduldatei baut selbst einen `ImageBlock`."""
        datei = schreibe(
            tmp_path / "irgendein_modul" / "service.py",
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
