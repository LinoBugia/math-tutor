"""Wer die Persistenz benutzen darf, auf AST-Ebene (Auftrag 27 Kriterium 15).

Diese Datei zaehlt auf, welche Dateien die Tabellen aus `app/storage/**`
benutzen duerfen, und wird rot, sobald jemand sie anderswo anschliesst.

## Was Auftrag 28 hier geaendert hat — und zwar bewusst

Auftrag 27 hat die Liste ausdruecklich als **Uebergabestelle** angelegt: „wer
dort die Endpunkte umbaut, aendert hier die Liste **bewusst** und nicht
nebenbei." Genau das ist jetzt passiert.

| Datei | vorher → jetzt | warum |
|---|---|---|
| `composition.py` | gesperrt → Verbraucher | baut Konfiguration, Prompts, Inhalte |
| `service.py` | gesperrt → Verbraucher | Prompts aus der Tabelle statt aus Dateien |
| `aufgabe/*.py` | neu → Verbraucher | Modul A schreibt die beiden Tabellen |
| `einzellauf.py` | gesperrt → Verbraucher | derselbe Weg wie im Betrieb (25a §14.2) |
| `oracle/exercise` | Paket → entfallen | ersetzt durch `app/oracle/aufgabe` |

**Gesperrt bleiben Modul B und Modul C** (`reconsult.py`, `solver/`) und die
beiden Router: Sie duerfen die Tabellen weiterhin nicht kennen. Der Router nicht,
weil er sonst auch `app.storage.transkript` erreichen koennte — und dann waere
„kein Transkript ueber HTTP" eine Frage der Aufmerksamkeit.
"""

from __future__ import annotations

import ast
import hashlib
import pathlib

import pytest

from app.oracle.prompts import MODUL_JE_PROMPT, PROMPT_ROOT
from tests.baum import BAUM, python_dateien

#: Die Module, die Auftrag 27 neu angelegt hat.
NEUE_PERSISTENZ = frozenset(
    {
        "app.storage.datenbank",
        "app.storage.migrationen",
        "app.storage.konfiguration",
        "app.storage.promptspeicher",
        "app.storage.schemapruefung",
        "app.storage.symbolstammdaten",
        "app.storage.inhalte",
        "app.storage.transkript",
        # Since order 45: the key store. Whoever reaches it reaches the table the
        # agent secret may stand in — it belongs under this guard more than any
        # of the modules above.
        "app.storage.keystore",
        # Since order 49: the symbol catalog — import, read, change, export — and
        # the form rules of a symbol. The first one writes seven tables and
        # rewrites a column of `subexercises`; it belongs under this guard.
        "app.storage.symbol_catalog",
        "app.storage.symbol_forms",
    }
)

#: Wer sie benutzen darf — je Datei mit dem Grund.
#:
#: `app/storage/**` selbst steht nicht darin: Dort **wohnen** sie, und ein Modul,
#: das seine Nachbarn nicht benutzen darf, waere kein Paket.
ERLAUBTE_VERBRAUCHER = {
    # Der Verbraucher, den Auftrag 27 §3.5 verdrahtet hat: das `runs`-Protokoll.
    "app/oracle/provider_runner.py",
    # Der Kompositionspunkt: Er oeffnet die Datenbank, prueft ihre Version und
    # traegt den Schreiber in das Register ein.
    "app/main.py",
    # Die Zeitstaffel liest die Ordnung aus der Tabelle (§3.3).
    "app/oracle/zeitschichten.py",
    # Seit Auftrag 28: Sie setzen das Modul aus Konfiguration, Prompts,
    # Stammdaten und Inhalten zusammen.
    "app/oracle/composition.py",
    # Seit Auftrag 28: Modul A selbst — Grenzen lesen, Prompt lesen,
    # Klassenblock lesen, Ergebnis schreiben.
    "app/oracle/aufgabe/datei.py",
    "app/oracle/aufgabe/service.py",
    # Seit Auftrag 29: Modul B selbst — Teilaufgabe lesen, Prompt lesen,
    # Klassenblock lesen, Loesung schreiben. Es war bis dahin ein **gesperrtes**
    # Paket (siehe `GESPERRTE_PAKETE`); Auftrag 29 ist der Auftrag, der es neu
    # baut, und damit der, der es darf.
    "app/oracle/solver/service.py",
    # Seit Auftrag 30: Modul C selbst — Teilaufgabe und Loesung lesen, Prompt
    # lesen, Klassenblock lesen, neue Fassung schreiben. Es ist der **zweite**
    # Schreiber in `solutions`, und genau deshalb steht es hier: Wer schreibt,
    # steht in dieser Liste.
    "app/oracle/rueckfrage/service.py",
    "app/oracle/rueckfrage/contracts.py",
    # Since order W1-02: the write path of the oracle sub-agent — subexercise and
    # class block read, a version written, the palette extended. The **third**
    # writer in `solutions`, and the reason it stands here is the one above: who
    # writes, stands in this list. Its contract shares the column's numbers
    # (`MAX_SOLUTION_MD`, `MAX_SUBEXERCISE_CLASSES`) from the same import.
    "app/oracle/save_solution.py",
    # Seit Auftrag 29a: die beiden Antwortvertraege. Sie lesen aus
    # `app/storage/inhalte.py` **genau zwei Zahlen** — die Laengengrenzen von
    # `ambiguity` und `solution_md` — und keine Persistenzfunktion.
    #
    # Der Grund ist §3 desselben Auftrags: Schreibseite und Leseseite hatten
    # verschiedene Grenzen, und die gebundene war die Leseseite. Ein zu langes
    # Feld in der Datenbank ergab beim Lesen HTTP 500 statt eines Fachzustands.
    # Damit es **eine** Grenze gibt, muss die Zahl von der Spalte kommen — und
    # `app/storage` darf `app/oracle` nicht importieren, also laeuft die
    # Abhaengigkeit hier herum.
    #
    # Wie eng diese Ausnahme ist, haelt `TestDieVertraegeLesenNurZahlen` fest.
    "app/oracle/solver/contracts.py",
    "app/oracle/aufgabe/contracts.py",
    # Die Werkzeuge des Betreibers.
    "tools/datenbank/__main__.py",
    # Seit Auftrag 31a: der Saatbefehl. Er schreibt in `exercises`,
    # `subexercises` und `solutions` — **ohne** Providerlauf und ohne
    # `runs`-Zeile (Host-Review 31, B-5). Er steht hier, weil er schreibt: Wer
    # schreibt, steht in dieser Liste.
    "tools/datenbank/beispiel.py",
    # Seit Auftrag 37: der Katalog. Er **liest** nur — Aufgaben, Fassungen und
    # die `runs`-Zeilen je Teilaufgabe — und beantwortet dem Betreiber die
    # Frage, die die Aufgabenliste des Browsers nicht beantworten darf: was
    # schon geloest ist und was es gekostet hat.
    "tools/datenbank/katalog.py",
    "tools/oracle_dev/__main__.py",
    "tools/oracle_dev/einzellauf.py",
    # Since order 43: the read side of the admin console. It **reads** only, and
    # only through readers that already exist — `Konfiguration`, `Transkripte`
    # and, via `tools/`, the catalog and the state report; the file holds no SQL
    # of its own (`tests/integration/test_admin_console.py`). It is the one file
    # of `app/admin/` in this list: the router, the lamps and the gate reach the
    # tables through it or not at all. That the routes above it are closed to
    # the browser and to the open net is what `tests/integration/
    # test_admin_realm.py` proves — the reason the two realm routers stay in
    # `GESPERRT` below does not apply to a realm that is reachable from neither.
    "app/admin/views.py",
    # Since order 45: the **write** side of the admin console — the second file
    # of `app/admin/` in this list (order 46 added a third, below). It sets configuration rows,
    # writes prompt versions and stores keys, each through the function the
    # command line ends in (`setze()`, `lege_vorgaben_an()`,
    # `Promptspeicher.schreibe_fassung()`/`.aktiviere()`) or through the key
    # store; it holds no SQL of its own either. What it may touch, table by
    # table and row by row, is what `tests/integration/test_admin_setting.py`
    # holds. Who writes stands in this list.
    "app/admin/setting.py",
    # Since order 46: curated content — sheets, versions and the symbol latch,
    # through `Inhalte`, and the version chain with the runs that caused it,
    # through `Transkripte`. No SQL of its own; what it may touch, table by
    # table and row by row, is held by `tests/integration/test_admin_curated.py`.
    "app/admin/curated.py",
    # Since order 54: the Markdown entry of the client realm. It **writes** —
    # an exercise with its subexercises, one transaction, through
    # `Inhalte.create_markdown_exercise()` — and reads its size limit from
    # `config`. No SQL of its own, no `runs` row. Who writes stands in this list.
    "app/oracle/markdown_sheet.py",
    # Since order 54: the tutor's access. It **reads** `config` rows per request
    # (agent id, voice, model, limits) and takes the **name** of the ElevenLabs
    # key from the key store — the one name for console, manual and refusal. It
    # never reads a key's value: that is resolved once at start by `app/main.py`.
    "app/oracle/tutor_voice.py",
    # `app/oracle/spoken_math.py` stood here from order 54 to order 49: it read
    # the V1 labels of the symbol master data itself. Since order 49 §4 it is
    # handed the symbol records of the catalog and knows no table — the reader
    # of the catalog (`app/oracle/symbol_catalog_view.py`, below) reads them per
    # read-aloud. The entry went with its reason; the equality below would not
    # have let it stay.
    #
    # Since order 49: the symbol catalog as the browser receives it. It **reads**
    # — the stored catalog and the two rows of the palette, per request — and
    # holds no SQL of its own. The client router calls it and does not import
    # the persistence itself (`GESPERRT` below still holds that). The read-aloud
    # gets the catalog's speech from the same file (`catalog_speech()`).
    "app/oracle/symbol_catalog_view.py",
    # Since order 49: the view "Symbole" of the admin console — the fourth file
    # of `app/admin/` in this list. It reads the catalog and **writes** one
    # symbol, through `symbol_catalog.set_symbol_checked()`: judged by the
    # function the import is judged by, no SQL of its own. What it may touch,
    # table by table and row by row, is held by
    # `tests/integration/test_admin_setting.py` (`symbol_cases`).
    "app/admin/symbols.py",
    # The read path of `GET /get-solution/{subexerciseId}`, moved out of module
    # B so that it stays when module B goes. It **reads** only — the subexercise
    # and its youngest version, through `Inhalte` — and takes the two length
    # bounds of its answer from the column. No SQL of its own, no write.
    "app/oracle/read_solution.py",
}

#: Die Dateien, die dieser Auftrag ausdruecklich **nicht** anfasst (§4, Sperrliste).
#: `app/oracle/reconsult.py` stand hier bis Auftrag 30. Die Datei gibt es nicht
#: mehr: Modul C ist auf `subexercise_id` umgestellt und liegt als Paket
#: `app/oracle/rueckfrage/` daneben (Redesign §6). Die Sperre ist damit nicht
#: gebrochen, sondern mit ihrem Gegenstand aufgehoben — dieselbe Bewegung wie
#: bei `app/oracle/solver` in Auftrag 29.
GESPERRT = (
    "app/oracle/router_agent.py",
    "app/oracle/router_client.py",
)
#: `app/oracle/solver` stand hier bis Auftrag 29. Modul B ist seither der Dienst,
#: der eine Teilaufgabe aus der Tabelle liest und eine Loesung hineinschreibt —
#: es **muss** die Persistenz kennen. Die Sperre ist damit nicht gebrochen,
#: sondern mit ihrem Gegenstand aufgehoben.
GESPERRTE_PAKETE = ("app/contracts",)

#: Inhalts-Hashes der drei Promptdateien am Tag der Uebernahme in die Tabelle.
#:
#: Auftrag 27 verschiebt die Texte **byte-genau**; kein Wort wird beim Umzug
#: umformuliert (§2). Diese drei Zeilen sind die Einfrierung dazu: Wer einen
#: Prompt aendert, macht das in einem Auftrag, der es darf, und faellt hier auf.
#: `oracle-exercise-v1` steht **nicht** mehr darin: Auftrag 28 hat den
#: Modul-A-Prompt ersetzt (`oracle-aufgabe-v1`), weil der alte Text zu zwei
#: Dritteln Dinge beschrieb, die es nicht mehr gibt.
#:
#: `oracle-solver-v1` ebenso wenig: Auftrag 29 hat den Modul-B-Prompt ersetzt
#: (`oracle-loesung-v1`). Der alte Text sprach von einem Aufgabendokument, einem
#: autorisierten Ziel, nummerierten Unsicherheiten und einem Lernkontext — vier
#: Dinge, die es im neuen Eingang nicht gibt. Beide alten Dateien bleiben als
#: Herkunftsnachweis liegen und werden von keinem Codepfad geladen.
PROMPT_HASHES = {
    "oracle-aufgabe-v1": "19102b6d8d1f57c2b460fb792716bf040ce7c2c91a2b7cfaf189a965074a1095",
    "oracle-loesung-v1": "d332e28ddb2e699cdb6bcee5016cd6d85f4c4133b84da62bc38eaa22cafa5e11",
    "oracle-rueckfrage-v1": "bbc4a1acf0ce139e06443caf5b0299183237afa76235c3d7176924f9f9b26759",
}


def importierte(datei: pathlib.Path) -> set[str]:
    """Alle importierten Modulnamen, auch aus lokalen Importen in Funktionen.

    Lokale Importe zaehlen mit — die Lehre aus Auftrag 25a: `composition.py`
    importiert den Transport bewusst erst im echten Zweig, und eine Pruefung,
    die nur Kopfzeilen laese, saehe genau den Import nicht, um den es geht.
    """
    baum = ast.parse(datei.read_text(encoding="utf-8"), filename=str(datei))
    namen: set[str] = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Import):
            namen.update(alias.name for alias in knoten.names)
        elif isinstance(knoten, ast.ImportFrom) and knoten.module and knoten.level == 0:
            namen.add(knoten.module)
    return namen


def hostcode() -> list[pathlib.Path]:
    return python_dateien("app", "tools")


class TestDiePersistenzHatGenauEinenVerbraucher:
    def test_es_gibt_ueberhaupt_dateien_zu_pruefen(self) -> None:
        """Sonst waere die Aufzaehlung unten ueber einer leeren Menge gruen."""
        assert len(hostcode()) >= 30

    def test_die_sperrlisten_sind_vollstaendig(self) -> None:
        """Die Schranke ueber den beiden Parametrisierungsquellen (Review 27, W-2).

        Ohne sie liess sich `GESPERRT = ()` und `GESPERRTE_PAKETE = ()` setzen:
        Sieben Zusicherungen verschwanden — darunter „`app/oracle/service.py`
        kennt die Persistenz nicht" —, die Suite blieb gruen und hinterliess zwei
        zusaetzliche Skips. Ein uebersprungener Test sieht in der Zusammenfassung
        aus wie ein bestandener.

        Als Gleichheit und nicht als Untergrenze: Die Sperrliste dieses Auftrags
        ist **abgeschlossen**. Wer sie erweitert, tut das in einem Auftrag, der
        es darf, und faellt hier auf — genauso wie bei `PROMPT_HASHES` weiter
        unten.

        **Zwei statt drei seit Auftrag 30.** `app/oracle/reconsult.py` ist mit
        dem alten Modul C entfallen (§5). Eine Sperre ueber einer Datei, die es
        nicht gibt, ist keine Zusicherung, sondern ein Eintrag, der beim
        naechsten Umbau niemandem mehr sagt, worueber er wachte.
        """
        assert len(GESPERRT) == 2
        assert len(GESPERRTE_PAKETE) == 1
        assert len(set(GESPERRT)) == len(GESPERRT)
        assert len(set(GESPERRTE_PAKETE)) == len(GESPERRTE_PAKETE)

    def test_nur_die_aufgezaehlten_dateien_benutzen_die_persistenz(self) -> None:
        gefunden = {
            str(datei.relative_to(BAUM))
            for datei in hostcode()
            if importierte(datei) & NEUE_PERSISTENZ
            and not str(datei.relative_to(BAUM)).startswith("app/storage/")
        }

        assert gefunden == ERLAUBTE_VERBRAUCHER

    def test_die_liste_ist_nicht_leer_und_nennt_den_schreiber(self) -> None:
        """Positiv: Der eine Verbraucher aus §3.5 ist wirklich verdrahtet."""
        provider_runner = BAUM / "app" / "oracle" / "provider_runner.py"

        assert "app.storage.transkript" in importierte(provider_runner)

    def test_die_zwei_vertraege_lesen_nur_zahlen_aus_der_persistenz(self) -> None:
        """Die Ausnahme aus Auftrag 29a bleibt so eng, wie sie begruendet ist.

        `app/oracle/solver/contracts.py` und `app/oracle/aufgabe/contracts.py`
        duerfen aus `app.storage.inhalte` die **Laengengrenzen** holen, damit
        Schreib- und Leseseite eine Zahl teilen — und sonst nichts. Ohne diese
        Zeile waere „nur zwei Zahlen" eine Absicht im Kommentar, und die naechste
        Zeile holte `Inhalte` gleich mit.

        **Seit Auftrag 37 drei Zahlen.** `MAX_AUFGABENLISTE` ist der aeussere
        Rahmen der `config`-Zeile `exercise_list.max_entries` und bindet die
        Aufgabenliste im Vertrag — dieselbe Bauform wie die zwei darueber. Die
        erste Fassung holte stattdessen den ganzen Bestand `ZEILEN`; genau diese
        Zeile hat das gemeldet.

        **Since order 49 four numbers.** `MAX_SUBEXERCISE_CLASSES` is the frame
        of the column `subexercises.symbol_classes` and binds the class list of
        the exercise view — the same construction as `MAX_AMBIGUITY`: until
        then the bound stood at the answer only, and a list the storage had
        accepted answered 500 when it was read.
        """
        erlaubt = {
            "MAX_AMBIGUITY",
            "MAX_SOLUTION_MD",
            "MAX_AUFGABENLISTE",
            "MAX_SUBEXERCISE_CLASSES",
        }
        for pfad in ("app/oracle/solver/contracts.py", "app/oracle/aufgabe/contracts.py"):
            baum = ast.parse((BAUM / pfad).read_text(encoding="utf-8"), filename=pfad)
            geholt = {
                alias.name
                for knoten in ast.walk(baum)
                if isinstance(knoten, ast.ImportFrom)
                and (knoten.module or "").startswith("app.storage")
                for alias in knoten.names
            }
            assert geholt, f"{pfad} holt nichts mehr aus app.storage — Ausnahme streichen"
            assert geholt <= erlaubt, f"{pfad} holt aus der Persistenz mehr als Zahlen: {geholt}"

    @pytest.mark.parametrize("pfad", GESPERRT)
    def test_die_gesperrten_dateien_kennen_die_persistenz_nicht(self, pfad: str) -> None:
        datei = BAUM / pfad
        assert datei.is_file()

        assert not importierte(datei) & NEUE_PERSISTENZ

    @pytest.mark.parametrize("paket", GESPERRTE_PAKETE)
    def test_die_gesperrten_pakete_kennen_die_persistenz_nicht(self, paket: str) -> None:
        dateien = python_dateien(paket)
        assert dateien

        for datei in dateien:
            assert not importierte(datei) & NEUE_PERSISTENZ, datei.name


class TestDiePrompttexteSindUnveraendert:
    """§2: Kein Wort wird beim Umzug umformuliert."""

    def test_es_gibt_drei_dateien_zu_pruefen(self) -> None:
        assert len(PROMPT_HASHES) == 3
        assert set(PROMPT_HASHES) == set(MODUL_JE_PROMPT)

    @pytest.mark.parametrize("prompt_id", sorted(PROMPT_HASHES), ids=sorted(PROMPT_HASHES))
    def test_der_inhalt_traegt_seinen_eingefrorenen_hash(self, prompt_id: str) -> None:
        datei = PROMPT_ROOT / f"{prompt_id}.md"
        roh = datei.read_bytes()

        assert hashlib.sha256(roh).hexdigest() == PROMPT_HASHES[prompt_id]

    def test_kein_codepfad_schreibt_in_den_promptordner(self) -> None:
        """Ein Prompt entsteht durch einen Commit, nicht durch einen Lauf."""
        for datei in hostcode():
            quelle = datei.read_text(encoding="utf-8")
            if "PROMPT_ROOT" not in quelle:
                continue
            baum = ast.parse(quelle, filename=str(datei))
            for knoten in ast.walk(baum):
                if isinstance(knoten, ast.Call) and isinstance(knoten.func, ast.Attribute):
                    assert knoten.func.attr not in {"write_text", "write_bytes", "unlink"}, (
                        f"{datei.name} schreibt im Umfeld von PROMPT_ROOT"
                    )


class TestDerHostBrauchtDieDatenbankZumLaufen:
    """Nachfolger von `TestDerHostBrauchtDieDatenbankNichtZumLaufen`.

    Auftrag 27 hielt hier fest, dass die Tabelle **gebaut, aber nicht
    verdrahtet** ist: Der Host lief ohne sie, und `zeitstaffel_fuer(settings)`
    war der Weg des Betriebs. Auftrag 28 hat sie verdrahtet — beide Aussagen
    haben damit ihren Gegenstand verloren, und ihre Nachfolger stehen hier.
    """

    def test_ohne_konfigurierten_pfad_startet_der_host_nicht(self) -> None:
        from app.core.config import Settings
        from app.main import DatenbankPflichtError, create_app

        settings = Settings(environment="test", cors_allow_origins=["http://localhost:5173"])

        assert settings.db_path is None
        with pytest.raises(DatenbankPflichtError):
            create_app(settings)

    def test_die_zeitzahlen_kommen_aus_der_tabelle(self, konfigurierte_datenbank) -> None:  # type: ignore[no-untyped-def]
        """Es gibt keinen zweiten Weg mehr: `zeitstaffel_fuer()` ist entfallen."""
        from app.oracle.zeitschichten import zeitstaffel_aus_konfiguration
        from app.storage.konfiguration import Konfiguration

        staffel = zeitstaffel_aus_konfiguration(Konfiguration(konfigurierte_datenbank))

        assert staffel.provider_lauf_sekunden == 75.0
        assert staffel.verstoesse() == []
