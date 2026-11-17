"""Der Einzellauf schreibt in dieselbe `runs`-Tabelle wie der Betrieb.

Bericht 25a §14.2 gibt beides vor und beides zusammen: Die CLI soll ab Auftrag 27
in die Tabelle schreiben, **und** ein zweiter Speicher darf dabei nicht
entstehen. Ihre `--out`-Datei bleibt zusaetzlich bestehen — sie zeigt einen Lauf
sofort und vollstaendig, und genau darum geht es beim Feilen an einem Prompt.

Der Nachweis, der zaehlt, steht in `test_die_zeile_gleicht_der_des_betriebs`:
Was die Konsole zeigt und was in der Zeile steht, ist derselbe Text. Sonst
liesse sich ein Einzellauf mit einem Betriebslauf nicht vergleichen — und genau
dafuer ist die CLI da.
"""

from __future__ import annotations

import pathlib

import pytest

from app.oracle.prompts import MODUL_JE_PROMPT
from app.storage.datenbank import verbinde
from app.storage.promptspeicher import PromptResolver, inhalts_hash
from app.storage.transkript import REGISTER, Transkripte
from tools.oracle_dev.__main__ import EXIT_BEDIENFEHLER, EXIT_OK, main
from tools.oracle_dev.einzellauf import MODULE, protokollzeilen


def cli(*argv: str) -> tuple[int, str]:
    zeilen: list[str] = []
    code = main(list(argv), schreiben=zeilen.append)
    return code, "\n".join(zeilen)


@pytest.fixture
def vorbereitet(
    eingerichteter_pfad: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> pathlib.Path:
    """Die vollstaendig eingerichtete Datenbank aus `tests/conftest.py`.

    Seit Auftrag 28 braucht die CLI mehr als die drei Prompts: Zeitzahlen,
    Kostendeckel und — fuer Modul A — die Symbolklassen. Sie hier noch einmal
    von Hand aufzubauen waere eine zweite Einrichtungsroutine neben der, die
    `python -m tools.datenbank init` fuehrt.
    """
    monkeypatch.setenv("TIH_DB_PATH", str(eingerichteter_pfad))
    return eingerichteter_pfad


@pytest.fixture
def blatt(tmp_path: pathlib.Path) -> pathlib.Path:
    """Ein echtes PNG als Aufgabenblatt — die Eingabe von Modul A."""
    from tests.conftest import make_png

    ziel = tmp_path / "blatt.png"
    ziel.write_bytes(make_png(16, 8))
    return ziel


def argumente_fuer(modul: str, blatt: pathlib.Path) -> list[str]:
    """Die Eingabeform je Modul: A nimmt eine Datei, B und C eine JSON-Eingabe."""
    from tools.oracle_dev.einzellauf import BEISPIELEINGABE

    if modul == "a":
        return ["--datei", str(blatt)]
    return ["--eingabe", str(BEISPIELEINGABE[modul])]


def zeilen_in(pfad: pathlib.Path) -> list[object]:
    with verbinde(pfad, anlegen=False) as datenbank:
        return list(Transkripte(datenbank).letzte(50))


class TestDerEinzellaufSchreibtInDieTabelle:
    @pytest.mark.parametrize("modul", MODULE)
    def test_jedes_modul_hinterlaesst_eine_zeile(
        self, vorbereitet: pathlib.Path, blatt: pathlib.Path, modul: str
    ) -> None:
        code, ausgabe = cli("run-modul", "--modul", modul, *argumente_fuer(modul, blatt))

        assert code == EXIT_OK, ausgabe
        assert f"Transkript           : ein -> {vorbereitet}" in ausgabe
        with verbinde(vorbereitet, anlegen=False) as datenbank:
            gespeichert = Transkripte(datenbank).letzte()
            assert [zeile.module for zeile in gespeichert] == [modul]
            assert gespeichert[0].prompt_id in MODUL_JE_PROMPT
            assert gespeichert[0].parsed_ok is True

    def test_die_zeile_gleicht_der_des_betriebs(
        self, vorbereitet: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        """Konsole und Tabelle zeigen denselben Block — sonst waere kein Vergleich moeglich."""
        code, ausgabe = cli("run-modul", "--modul", "a", "--datei", str(blatt))

        assert code == EXIT_OK, ausgabe
        with verbinde(vorbereitet, anlegen=False) as datenbank:
            zeile = Transkripte(datenbank).letzte()[0]
            erwartet = PromptResolver(datenbank).fuer_modul("a")
        for block in zeile.request_blocks:
            assert block.splitlines()[0] in ausgabe
        assert any(block.startswith("[BILD] mediaType=") for block in zeile.request_blocks)
        assert zeile.prompt_hash == inhalts_hash(erwartet.text)

    def test_die_gelieferte_sprache_des_klassenblocks_steht_in_der_zeile(
        self, vorbereitet: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        """Auftrag 28 §5: Ohne sie ist ein Auswertungsunterschied nicht erklaerbar."""
        code, _ = cli("run-modul", "--modul", "a", "--datei", str(blatt))

        assert code == EXIT_OK
        with verbinde(vorbereitet, anlegen=False) as datenbank:
            zeile = Transkripte(datenbank).letzte()[0]

        assert any(notiz.startswith("klassenblock: angefragt=") for notiz in zeile.notes)

    def test_die_out_datei_bleibt_zusaetzlich_bestehen(
        self, vorbereitet: pathlib.Path, blatt: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        ziel = tmp_path / "protokoll.txt"
        code, _ = cli(
            "run-modul", "--modul", "a", "--datei", str(blatt), "--out", str(ziel)
        )

        assert code == EXIT_OK
        assert ziel.is_file()
        assert len(zeilen_in(vorbereitet)) == 1

    def test_nach_dem_lauf_haelt_der_prozess_keinen_schreiber_mehr(
        self, vorbereitet: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        cli("run-modul", "--modul", "a", "--datei", str(blatt))

        assert REGISTER.aktiv() is None


class TestOhneDatenbankBrichtDieCliAb:
    """Bis Auftrag 28 lief die CLI ohne Datenbank weiter. Das geht nicht mehr.

    Sie brauchte die Tabelle nur fuer das Protokoll; jetzt steht der **Prompt**
    darin. Ein Lauf ohne Systemanweisung waere keiner, und einen Ersatztext gibt
    es ausdruecklich nicht. Die drei Faelle sind dieselben geblieben — nur die
    Antwort ist eine andere, und sie ist laut.
    """

    def test_ohne_konfigurierten_pfad(
        self, blatt: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("TIH_DB_PATH", raising=False)

        code, ausgabe = cli("run-modul", "--modul", "a", "--datei", str(blatt))

        assert code == EXIT_BEDIENFEHLER
        assert "Kein TIH_DB_PATH konfiguriert" in ausgabe
        assert "python -m tools.datenbank init" in ausgabe

    def test_mit_pfad_aber_ohne_datei(
        self,
        blatt: pathlib.Path,
        tmp_path: pathlib.Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        fehlt = tmp_path / "gibt-es-nicht.sqlite3"
        monkeypatch.setenv("TIH_DB_PATH", str(fehlt))

        code, ausgabe = cli("run-modul", "--modul", "a", "--datei", str(blatt))

        assert code == EXIT_BEDIENFEHLER
        assert "Keine Datenbank unter" in ausgabe
        assert not fehlt.exists()

    def test_mit_falscher_schemaversion(
        self,
        blatt: pathlib.Path,
        datenbankpfad: pathlib.Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        verbinde(datenbankpfad).schliessen()  # nie migriert
        monkeypatch.setenv("TIH_DB_PATH", str(datenbankpfad))

        code, ausgabe = cli("run-modul", "--modul", "a", "--datei", str(blatt))

        assert code == EXIT_BEDIENFEHLER
        assert "Die Datenbank steht auf Version 0" in ausgabe


class TestKeinZweiterSpeicher:
    def test_die_bloecke_werden_an_genau_einer_stelle_gerendert(self) -> None:
        """`block_referenz` steht im Host, nicht in der CLI.

        Sonst zeigten Konsole und Tabelle mit der Zeit Verschiedenes — und der
        Vergleich zwischen Einzellauf und Betriebslauf waere wertlos.
        """
        import ast

        from tests.baum import BAUM

        quelle = (BAUM / "tools/oracle_dev/einzellauf.py").read_text(encoding="utf-8")
        baum = ast.parse(quelle)
        definiert = {
            knoten.name for knoten in ast.walk(baum) if isinstance(knoten, ast.FunctionDef)
        }

        assert "_block_lesbar" not in definiert
        assert "block_referenz" in quelle

    def test_das_protokoll_der_konsole_bleibt_vollstaendig(
        self, vorbereitet: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        """Die Tabelle ersetzt die Ausgabe nicht — sie ergaenzt sie."""
        import asyncio

        from tools.oracle_dev.einzellauf import (
            STANDARDANTWORT,
            fuehre_einzellauf_aus,
            lies_quelldatei,
        )
        from tools.oracle_dev.providers import ReplayProvider, lies_eine_antwort

        with verbinde(vorbereitet, anlegen=False) as datenbank:
            lauf = asyncio.run(
                fuehre_einzellauf_aus(
                    modul="a",
                    provider=ReplayProvider(lies_eine_antwort(STANDARDANTWORT["a"])),
                    zweig="replay",
                    datenbank=datenbank,
                    datei=lies_quelldatei(blatt),
                )
            )

        text = "\n".join(protokollzeilen(lauf))

        assert "Rohantwort" in text
        assert "Geparstes Ergebnis" in text
