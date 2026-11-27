"""Die Einzellauf-CLI: ein Befehl, ein Modul, ein Lauf (Auftrag 25a §3.5).

Geprüft werden vier Dinge, in dieser Reihenfolge der Wichtigkeit:

1. **Niemand gibt versehentlich Geld aus.** Vorgabe ist Replay; ein echter Lauf
   verlangt das Flag **und** einen konfigurierten Schlüssel, und ohne beides
   bricht der Aufruf ab, statt still offline zu laufen.
2. **Die Ausgabe ist vollständig.** Zweig, Modell, Prompt-ID und -Hash, die
   gesendeten Blöcke, die Rohantwort, das geparste Ergebnis, die Dauer.
3. **Kein Secret, kein Systemprompt, kein base64.** Drei Dinge, die eine
   Konsolenausgabe nie tragen darf, und drei getrennte Tests dafür.
4. **Alle drei Module laufen.** Nicht nur A — der Nutzen entsteht gerade bei B
   und C, wo es keinen zweiten Weg gibt, einen Lauf einzeln anzusehen.

**In dieser Datei findet kein Providerlauf statt.** Jeder Lauf geht über den
Replay-Zweig aus Fixturedateien; die `--echt`-Tests prüfen ausschließlich die
Ablehnung und bauen dabei nie einen Transport.
"""

from __future__ import annotations

import json
import pathlib
from typing import Any

import pytest

from tests.baum import BAUM
from tools.oracle_dev.__main__ import (
    EXIT_BEDIENFEHLER,
    EXIT_LAUF_GESCHEITERT,
    EXIT_OK,
    main,
)
from tools.oracle_dev.einzellauf import (
    BEISPIELEINGABE,
    JSON_MODULE,
    MODULE,
    QUELLBAUM,
    STANDARDANTWORT,
    EinzellaufError,
    fuehre_einzellauf_aus,
    lies_eingabedatei,
    lies_quelldatei,
    protokollzeilen,
    pruefe_ausgabepfad,
    schreibe_datei,
)
from tools.oracle_dev.providers import ReplayProvider, lies_eine_antwort

#: Eine schema-valide, aber fuer Modul B falsche Modellausgabe: die von Modul A.
FALSCHES_SCHEMA = BAUM / "tools/oracle_dev/fixtures/antworten-01/01-aufgabe.json"

#: Der Systemprompt darf nie in der Ausgabe stehen — nur Kennung und Hash. Diese
#: Zeichenkette steht in jeder der drei Promptdateien und ist damit ein
#: brauchbarer Kanarienvogel.
PROMPTPROBE = "worksheet"


@pytest.fixture(autouse=True)
def _datenbank_in_der_umgebung(
    eingerichteter_pfad: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> pathlib.Path:
    """Seit Auftrag 28 laeuft die CLI nur mit Datenbank — der Prompt steht darin.

    Als `autouse`, weil **jeder** Aufruf in dieser Datei sie braucht. Die Tests,
    die den Abbruch **ohne** Datenbank pruefen, stehen in
    `tests/oracle/test_einzellauf_transkript.py`.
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


def cli(*argv: str) -> tuple[int, str]:
    """Ruft die CLI wie ein Benutzer und fängt ihre Ausgabe ein."""
    zeilen: list[str] = []
    code = main(list(argv), schreiben=zeilen.append)
    return code, "\n".join(zeilen)


def eingabe_von(modul: str) -> dict[str, Any]:
    return lies_eingabedatei(BEISPIELEINGABE[modul])


def argumente_fuer(modul: str, blatt: pathlib.Path) -> list[str]:
    """Die Eingabeform je Modul: A nimmt eine Datei, B und C eine JSON-Eingabe."""
    if modul == "a":
        return ["--datei", str(blatt)]
    return ["--eingabe", str(BEISPIELEINGABE[modul])]


async def lauf_von(
    modul: str,
    pfad: pathlib.Path,
    eingabe: dict[str, Any] | None = None,
    datei: pathlib.Path | None = None,
) -> Any:
    from app.storage.datenbank import verbinde

    with verbinde(pfad, anlegen=False) as datenbank:
        return await fuehre_einzellauf_aus(
            modul=modul,
            provider=ReplayProvider(lies_eine_antwort(STANDARDANTWORT[modul])),
            zweig="replay",
            datenbank=datenbank,
            eingabe=(
                eingabe
                if eingabe is not None
                else (None if modul == "a" else eingabe_von(modul))
            ),
            datei=lies_quelldatei(datei) if datei is not None else None,
        )


class TestNiemandGibtVersehentlichGeldAus:
    def test_die_vorgabe_ist_replay(self) -> None:
        """Ohne `--echt` läuft nichts hinaus — das ist die wichtigste Zusage."""
        code, text = cli("run-modul", "--modul", "b", "--eingabe", str(BEISPIELEINGABE["b"]))

        assert code == EXIT_OK
        assert "Zweig                : replay" in text
        assert "keine Kosten" in text

    def test_echt_ohne_schluessel_bricht_ab(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Das Flag allein reicht nicht. Zwei Bedingungen, nicht eine.

        Und ausdrücklich **kein** stiller Rückfall auf Replay: Wer `--echt`
        tippt, will einen echten Lauf. Bekäme er stattdessen kommentarlos eine
        Fixtureantwort, verglichen er anschließend zwei Promptfassungen an einer
        Ausgabe, die von keinem der beiden Prompts stammt.
        """
        monkeypatch.delenv("TIH_ORACLE_API_KEY", raising=False)
        monkeypatch.delenv("TIH_ORACLE_MODEL", raising=False)

        code, text = cli(
            "run-modul", "--modul", "b", "--eingabe", str(BEISPIELEINGABE["b"]), "--echt"
        )

        assert code == EXIT_BEDIENFEHLER
        assert "TIH_ORACLE_API_KEY" in text
        assert "TIH_ORACLE_MODEL" in text
        # Es ist nichts gelaufen: kein Protokoll, keine Rohantwort.
        assert "Rohantwort" not in text

    def test_echt_mit_schluessel_aber_ohne_modell_bricht_ab(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Ein Vorgabemodell wäre ein stiller Modellwechsel — Spec §8."""
        monkeypatch.setenv("TIH_ORACLE_API_KEY", "platzhalter-nicht-echt")
        monkeypatch.delenv("TIH_ORACLE_MODEL", raising=False)

        code, text = cli(
            "run-modul", "--modul", "c", "--eingabe", str(BEISPIELEINGABE["c"]), "--echt"
        )

        assert code == EXIT_BEDIENFEHLER
        assert "TIH_ORACLE_MODEL" in text
        assert "Rohantwort" not in text

    def test_ein_schluessel_allein_schaltet_nichts_scharf(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Gegenrichtung: konfiguriert, aber ohne Flag — bleibt Replay.

        Sonst würde eine `.env`, die für einen anderen Zweck im Ordner liegt,
        jeden Aufruf dieses Werkzeugs zu einem bezahlten machen.
        """
        monkeypatch.setenv("TIH_ORACLE_API_KEY", "platzhalter-nicht-echt")
        monkeypatch.setenv("TIH_ORACLE_MODEL", "erfundenes-testmodell-1")

        code, text = cli("run-modul", "--modul", "b", "--eingabe", str(BEISPIELEINGABE["b"]))

        assert code == EXIT_OK
        assert "Zweig                : replay" in text
        assert "ECHT" not in text


class TestDieAusgabeIstVollstaendig:
    @pytest.mark.parametrize("modul", MODULE)
    async def test_jedes_modul_liefert_ein_vollstaendiges_protokoll(
        self, modul: str, eingerichteter_pfad: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        """Die Liste aus §3.5, Punkt für Punkt, für alle drei Module."""
        lauf = await lauf_von(
            modul, eingerichteter_pfad, datei=blatt if modul == "a" else None
        )
        text = "\n".join(protokollzeilen(lauf))

        assert lauf.fehler is None, lauf.fehler
        assert lauf.gelungen
        for erwartet in (
            "Zweig",
            "Provider / Modell",
            "Prompt",
            "Dauer Providerlauf",
            "Tokens",
            "Kostendeckel",
            "Gesendete Bloecke",
            "Rohantwort",
            "Geparstes Ergebnis",
        ):
            assert erwartet in text, f"{modul}: {erwartet} fehlt"
        assert lauf.bloecke, f"{modul}: keine gesendeten Bloecke im Protokoll"
        assert lauf.rohantwort is not None

    async def test_prompt_id_und_hash_stehen_da(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Ohne beides ist ein Vergleich zweier Läufe wertlos.

        Die Kennung sagt, **welcher** Prompt lief; der Hash sagt, **welche
        Fassung**. Seit Auftrag 28 steht die **Fassungsnummer** dabei: Eine
        Zeile wird nicht ueberschrieben, sondern danebengelegt, und
        `oracle-loesung-v1@3` sagt mehr als `oracle-loesung-v1`.
        """
        lauf = await lauf_von("b", eingerichteter_pfad)

        assert lauf.prompt_id == "oracle-loesung-v1@1"
        assert len(lauf.prompt_hash) == 12
        assert lauf.prompt_hash != "-"

    async def test_zwei_promptfassungen_sind_am_hash_unterscheidbar(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Der eigentliche Arbeitsablauf von Lino, als Test.

        Dieselbe Eingabe, zwei Promptfassungen, zwei Läufe: Wenn sich der Hash
        nicht unterschiede, wüsste hinterher niemand, welche Fassung welches
        Ergebnis erzeugt hat.

        **Seit Auftrag 28 ist eine neue Fassung ein Insert** und kein zweiter
        Promptordner: `Promptspeicher.schreibe_fassung()` legt sie daneben,
        `aktiviere()` schaltet sie scharf. Genau so wird Lino feilen.
        """
        from app.storage.datenbank import verbinde
        from app.storage.promptspeicher import PromptResolver, Promptspeicher
        from tests.conftest import JETZT

        erster = await lauf_von("b", eingerichteter_pfad)

        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            alt = PromptResolver(datenbank).fuer_modul("b")
            Promptspeicher(datenbank).schreibe_fassung(
                prompt_id=alt.prompt_id,
                modul="b",
                text=alt.text + "\n\nZusatzregel der zweiten Fassung.\n",
                jetzt=JETZT,
            )

        zweiter = await lauf_von("b", eingerichteter_pfad)

        assert erster.prompt_id == "oracle-loesung-v1@1"
        assert zweiter.prompt_id == "oracle-loesung-v1@2"
        assert erster.prompt_hash != zweiter.prompt_hash

    async def test_das_bild_erscheint_als_referenz_und_nicht_als_base64(
        self, eingerichteter_pfad: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        """Modul A schickt ein Bild — die Konsole bekommt einen Fingerabdruck.

        Ein abgeschnittenes base64 („die ersten 40 Zeichen") sähe hilfreich aus
        und beantwortete die einzige Frage nicht, die man hat: ist es dasselbe
        Bild wie beim letzten Lauf?
        """
        base64_daten = lies_quelldatei(blatt).base64
        lauf = await lauf_von("a", eingerichteter_pfad, datei=blatt)
        text = "\n".join(protokollzeilen(lauf))

        assert "[BILD]" in text
        assert "mediaType=image/png" in text
        assert "sha256=" in text
        assert base64_daten not in text
        # Auch nicht in Bruchstuecken: 24 Zeichen sind schon ein Zitat.
        assert base64_daten[:24] not in text

    async def test_ein_gescheiterter_lauf_wird_lesbar_gemeldet(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Genau ihn zu sehen ist beim Feilen an einem Prompt der halbe Zweck.

        Eine Modellausgabe, die das Schema verletzt, ist die häufigste Folge
        einer Promptänderung. Sie darf nicht als Traceback erscheinen.
        """
        from app.storage.datenbank import verbinde

        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            lauf = await fuehre_einzellauf_aus(
                modul="b",
                eingabe=eingabe_von("b"),
                # Die Antwort von Modul A auf den Solverlauf: schema-valides
                # JSON, aber das falsche Schema. Zweimal, weil der Zugang einmal
                # wiederholt — ein Schemafehler ist ein Wiederholgrund.
                provider=ReplayProvider(*[lies_eine_antwort(FALSCHES_SCHEMA)] * 2),
                zweig="replay",
                datenbank=datenbank,
            )
        text = "\n".join(protokollzeilen(lauf))

        assert lauf.fehler is not None
        assert lauf.gelungen is False
        assert "ABBRUCH" in text
        assert "kein Ersatzergebnis" in text

    def test_der_exitcode_folgt_dem_ergebnis(self, tmp_path: pathlib.Path) -> None:
        """Ein Skript muss den Unterschied sehen, ohne die Ausgabe zu lesen."""
        kaputt = tmp_path / "kaputt.json"
        kaputt.write_text(json.dumps({"exerciseId": "ex-1"}), encoding="utf-8")
        # `exerciseId` ist seit Auftrag 29 kein Feld der B-Eingabe mehr; die
        # Datei ist damit genau das, was sie sein soll — unbrauchbar.

        gut, _ = cli("run-modul", "--modul", "b", "--eingabe", str(BEISPIELEINGABE["b"]))
        fehlend, text = cli("run-modul", "--modul", "b", "--eingabe", str(kaputt))

        assert gut == EXIT_OK
        assert fehlend == EXIT_BEDIENFEHLER
        assert "subexerciseMd" in text

    def test_ein_schemafehler_ergibt_den_lauf_exitcode(self, tmp_path: pathlib.Path) -> None:
        """Ein gescheiterter **Lauf** ist etwas anderes als ein Bedienfehler."""
        antwort = tmp_path / "unbrauchbar.json"
        antwort.write_text(json.dumps({"finalAnswerMarkdown": "$x = 5$"}), encoding="utf-8")

        code, text = cli(
            "run-modul",
            "--modul",
            "b",
            "--eingabe",
            str(BEISPIELEINGABE["b"]),
            "--antwort",
            str(antwort),
        )

        assert code == EXIT_LAUF_GESCHEITERT
        assert "ABBRUCH" in text


class TestDieDateiFuerDenVergleich:
    def test_out_schreibt_dasselbe_protokoll(self, tmp_path: pathlib.Path) -> None:
        ziel = tmp_path / "unterordner" / "lauf.txt"

        code, text = cli(
            "run-modul", "--modul", "b", "--eingabe", str(BEISPIELEINGABE["b"]), "--out", str(ziel)
        )

        assert code == EXIT_OK
        assert ziel.is_file()
        inhalt = ziel.read_text(encoding="utf-8")
        assert "== Oracle Einzellauf ==" in inhalt
        assert "oracle-loesung-v1" in inhalt
        assert inhalt.rstrip("\n") in text

    def test_zwei_laeufe_derselben_eingabe_sind_zeilenweise_vergleichbar(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Der Zweck der Datei ist `diff`, und dafür muss sie stabil sein.

        Zweimal derselbe Lauf muss zwei identische Dateien ergeben — bis auf die
        gemessene Dauer. Wäre irgendwo eine Zufallskennung oder eine unsortierte
        Schlüsselreihenfolge, ginge jeder Vergleich im Rauschen unter.
        """
        erste = tmp_path / "a.txt"
        zweite = tmp_path / "b.txt"
        for ziel in (erste, zweite):
            cli(
                "run-modul",
                "--modul",
                "c",
                "--eingabe",
                str(BEISPIELEINGABE["c"]),
                "--out",
                str(ziel),
            )

        def ohne_dauer(pfad: pathlib.Path) -> list[str]:
            return [
                zeile
                for zeile in pfad.read_text(encoding="utf-8").splitlines()
                if not zeile.startswith("Dauer Providerlauf")
            ]

        assert ohne_dauer(erste) == ohne_dauer(zweite)


class TestDieAusgabedateiHatEinePfadsperre:
    """Host-Review 27, H-1: dieselbe Inhaltsklasse, dieselbe Sperre.

    Die Datenbank hat seit Auftrag 27 eine **erzwungene** Sperre mit der
    Begruendung „im Quellbaum landet sie im naechsten Commit oder Image". Die
    `--out`-Datei traegt denselben Loesungsklartext und hatte bis 27a nur einen
    Docstring: Der Review hat damit eine Datei mit sieben Loesungstreffern nach
    `app/storage/` geschrieben, und `git check-ignore` sagte „nicht ignoriert".

    Eine `.gitignore`-Zeile faengt den Commit — nicht das Image, nicht den
    Screenshot, nicht den Ordner, den jemand in einen Bericht kopiert.
    """

    def test_die_wurzel_ist_dieselbe_wie_die_der_datenbanksperre(self) -> None:
        """Der Brueckentest ueber die doppelt gefuehrte Wurzel.

        `tools/oracle_dev/einzellauf.py` darf `app.storage.datenbank` nicht
        importieren — die Verbraucherliste in `tests/contract/test_schnitt_27.py`
        friert genau das ein. Die Wurzel wird dort deshalb aus `__file__` neu
        abgeleitet, und diese Zeile haelt fest, dass die Wiederholung keine
        zweite Wahrheit ist: Zeigten die beiden Wurzeln je woanders hin, waere
        eine der beiden Sperren eine Zufallsentscheidung.
        """
        from app.storage.datenbank import QUELLBAUM as DATENBANK_QUELLBAUM
        from tools.datenbank.__main__ import HOSTWURZEL

        assert QUELLBAUM == DATENBANK_QUELLBAUM == HOSTWURZEL == BAUM

    @pytest.mark.parametrize(
        "innen",
        ["lauf.txt", "app/storage/LECKPROBE.txt", "tests/lauf.txt", "prompts/x.md"],
    )
    def test_ein_pfad_im_quellbaum_wird_abgewiesen(self, innen: str) -> None:
        with pytest.raises(EinzellaufError, match="Quellbaum"):
            pruefe_ausgabepfad(BAUM / innen)

    def test_der_quellbaum_selbst_wird_abgewiesen(self) -> None:
        with pytest.raises(EinzellaufError, match="Quellbaum"):
            pruefe_ausgabepfad(BAUM)

    def test_ausserhalb_des_baums_geht(self, tmp_path: pathlib.Path) -> None:
        """Die Gegenrichtung — sonst bewiese die Sperre nur, dass sie alles frisst."""
        ziel = pruefe_ausgabepfad(tmp_path / "unterordner" / "lauf.txt")

        assert ziel == (tmp_path / "unterordner" / "lauf.txt").resolve()

    def test_die_sperre_sitzt_am_schreibweg_und_nicht_beim_aufrufer(self) -> None:
        """Sonst gaelte sie nur fuer den einen Weg, den heute jemand kennt."""
        with pytest.raises(EinzellaufError, match="Quellbaum"):
            schreibe_datei(BAUM / "app" / "storage" / "LECKPROBE.txt", ["etwas"])

        assert not (BAUM / "app" / "storage" / "LECKPROBE.txt").exists()

    def test_die_cli_weist_den_lauf_als_bedienfehler_ab(self) -> None:
        """Die Gegenprobe aus dem Auftrag, ueber den Weg, den der Review ging."""
        ziel = BAUM / "app" / "storage" / "LECKPROBE.txt"

        code, text = cli(
            "run-modul",
            "--modul",
            "b",
            "--eingabe",
            str(BEISPIELEINGABE["b"]),
            "--out",
            str(ziel),
        )

        assert code == EXIT_BEDIENFEHLER
        assert "Quellbaum" in text
        assert not ziel.exists()


class TestWasNiemalsInDerAusgabeSteht:
    @pytest.mark.parametrize("modul", MODULE)
    async def test_kein_systemprompt(
        self, modul: str, eingerichteter_pfad: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        """Nur Kennung und Hash. Der Prompt trägt die ganze Vertrauensgrenze."""
        lauf = await lauf_von(
            modul, eingerichteter_pfad, datei=blatt if modul == "a" else None
        )
        text = "\n".join(protokollzeilen(lauf))

        assert PROMPTPROBE not in text.replace(
            # Der Untrusted-Block-Rahmen von `user_content.py` nennt das Wort
            # ebenfalls und gehoert zu den **gesendeten** Bloecken. Er ist
            # gewollt sichtbar; herausgerechnet wird nur er.
            "transcribed from a learner's worksheet",
            "",
        )

    def test_kein_providerschluessel(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Auch nicht gekürzt, auch nicht als Länge.

        Der Zweig bleibt Replay — der Schlüssel ist trotzdem konfiguriert, und
        genau das ist der Fall, in dem er versehentlich in eine Statuszeile
        rutschen würde.
        """
        geheim = "platzhalter-sk-nicht-echt-0123456789"
        monkeypatch.setenv("TIH_ORACLE_API_KEY", geheim)
        monkeypatch.setenv("TIH_ORACLE_MODEL", "erfundenes-testmodell-1")

        code, text = cli("run-modul", "--modul", "b", "--eingabe", str(BEISPIELEINGABE["b"]))

        assert code == EXIT_OK
        assert geheim not in text
        assert geheim[:8] not in text
        # Gesucht wird ab der Ueberschrift und nicht ab Zeile eins: Davor steht
        # der **Pfad der Datenbank**, und in einem Testlauf ist das ein
        # tmp-Verzeichnis mit einer laufenden Nummer. Faellt sie mit der
        # Schluessellaenge zusammen (`--basetemp=…/pytest-36`), war dieser Test
        # rot, ohne dass irgendwo eine Laenge ausgegeben wurde — ein Fehlschlag
        # alle paar Laeufe, der nichts ueber Secrets sagte (Auftrag 28a, §9).
        kopf = text.split("== Oracle Einzellauf ==")[1].split("Gesendete Bloecke")[0]
        assert str(len(geheim)) not in kopf

    def test_kein_secret_in_der_abbruchmeldung(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Der Pfad, auf dem ein Schlüssel am ehesten herausrutschte."""
        geheim = "platzhalter-sk-nicht-echt-0123456789"
        monkeypatch.setenv("TIH_ORACLE_API_KEY", geheim)
        monkeypatch.delenv("TIH_ORACLE_MODEL", raising=False)

        code, text = cli(
            "run-modul", "--modul", "b", "--eingabe", str(BEISPIELEINGABE["b"]), "--echt"
        )

        assert code == EXIT_BEDIENFEHLER
        assert geheim not in text
        assert geheim[:8] not in text


class TestDerSchnittStimmt:
    """Die Grenzen des Auftrags, als Test statt als Zusage."""

    def test_der_einzellauf_baut_keine_app_und_keine_route(self) -> None:
        """*Wenn du einen Endpunkt brauchst, ist der Schnitt falsch* (§7).

        Geprüft auf AST-Ebene: Die Datei nennt weder `create_app` noch einen
        Routenpfad. Sie ruft die Fachmodule unmittelbar auf.
        """
        import ast

        quelle = (BAUM / "tools/oracle_dev/einzellauf.py").read_text(encoding="utf-8")
        ohne_docstring = quelle.split('"""', 2)[-1]

        assert "create_app" not in ohne_docstring
        assert "/api/oracle" not in ohne_docstring
        assert "ASGITransport" not in ohne_docstring

        baum = ast.parse(quelle)
        aufrufe = {
            knoten.func.id
            for knoten in ast.walk(baum)
            if isinstance(knoten, ast.Call) and isinstance(knoten.func, ast.Name)
        }
        assert "AufgabenModul" in aufrufe
        assert "LoesungsModul" in aufrufe

    def test_es_entsteht_kein_zweiter_transkriptspeicher(self) -> None:
        """Dauerhafte Läufe sind die `runs`-Tabelle aus Auftrag 27.

        Diese CLI schreibt genau dann eine Datei, wenn man sie darum bittet
        (`--out`) — und sonst nichts. Gäbe es daneben einen eigenen Speicher,
        würde später der falsche gepflegt.
        """
        import ast

        baum = ast.parse((BAUM / "tools/oracle_dev/einzellauf.py").read_text(encoding="utf-8"))
        schreibaufrufe = {
            knoten.func.attr
            for knoten in ast.walk(baum)
            if isinstance(knoten, ast.Call) and isinstance(knoten.func, ast.Attribute)
        }

        # Genau ein Schreibweg, und der heisst `write_text` in `schreibe_datei`.
        assert schreibaufrufe & {"write_text", "write_bytes", "open"} == {"write_text"}

    def test_die_beispieleingaben_liegen_wirklich_da(self) -> None:
        """Sonst wäre die Hilfe ein Versprechen auf nicht vorhandene Dateien.

        Modul A hat seit Auftrag 28 **keine** Beispieleingabe mehr: Seine
        Eingabe ist ein echtes Aufgabenblatt, und eines mitzuliefern hiesse, ein
        Blatt in den Quellbaum zu legen, das niemand bestellt hat.

        The two loops below run over sets that shrink when module B and C go —
        `JSON_MODULE` to nothing. Over an empty set they would pass without
        looking at a file, so each set must hold something first.
        """
        assert JSON_MODULE, "no module with a JSON input: the loop below would check nothing"
        assert MODULE, "no module at all: the loop below would check nothing"
        for modul in JSON_MODULE:
            assert BEISPIELEINGABE[modul].is_file(), modul
        for modul in MODULE:
            assert STANDARDANTWORT[modul].is_file(), modul


class TestTheModulesOfTheSingleRunByValue:
    """The modules the single run knows, held as equalities over their values.

    Several tests here run once per module (`MODULE`, `JSON_MODULE`). A
    parametrization over a shrinking tuple shrinks with it and stays green; when
    module B and C go, `MODULE` becomes one module and `JSON_MODULE` none. These
    equalities make that a change someone makes here, on purpose.
    """

    def test_the_modules_are_these(self) -> None:
        assert MODULE == ("a", "b", "c")

    def test_the_modules_with_a_json_input_are_these(self) -> None:
        assert JSON_MODULE == ("b", "c")
        assert set(JSON_MODULE) <= set(MODULE)
