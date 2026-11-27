"""Kein Routenpfad in der Doku, den es nicht gibt (Auftrag 29a §7).

## Warum es diese Datei gibt

**Zum dritten Mal dieselbe Klasse.** Host-Review 28 (W-3) fand Kommentare, die
das Gegenteil des Codes behaupteten. Auftrag 28a hat die Stellen berichtigt *und*
die Wache dagegen gebaut — aber nur für **Variablennamen**
(`tests/contract/test_betreiberdoku.py`: jeder in der Betreiberdoku genannte
`TIH_*`-Name muss ein Settings-Feld treffen). Host-Review 29 (B-6) fand die
nächste Ausprägung, diesmal mit **Routenpfaden**:

| Stelle | Was dort stand | Was galt |
|---|---|---|
| `.env.example` | „Der Agent-Realm (GET /api/oracle/solution, …)" |
| | Was galt: `GET /get-solution/{subexerciseId}` |

Berichtigen ist der leichte Teil. Ohne eine Wache steht dieselbe Zeile in einem
Jahr wieder falsch da, und zwar in der Datei, die ein Betreiber als Beschreibung
des laufenden Systems liest.

## Die Erkennungsregel — und warum sie zweiteilig ist

Die naive Regel („jeder Pfad in jedem Kommentar muss existieren") ist gemessen
worden und **falsch**: Sie fand 13 unbekannte Pfade, von denen genau einer ein
Fehler war. Die übrigen zwölf gehören drei Gruppen an, die alle **richtig** sind:

- **Historie.** `router_client.py` schreibt: „Was Auftrag 29 hier entfernt hat:
  `POST /api/oracle/solution/start` …". Der Satz ist wahr, *weil* es die Route
  nicht mehr gibt.
- **Zukunft.** `router_agent.py` schreibt: „Auftrag 30 legt `POST /reconsult` an".
- **Gegenbeispiel.** `middleware.py` schreibt: „`/get-solution/x/y` fällt nicht in
  den Realm" — ein Pfad, der gerade **nicht** treffen soll.

Eine Wache, die diese zwölf meldet, wird weggeklickt oder erzeugt eine
Ausnahmeliste, die wächst — und eine wachsende Ausnahmeliste ist die nächste
Verkleidung desselben Fehlers (Auftrag 29a §11).

Deshalb prüft diese Datei nicht jede **Erwähnung**, sondern jede **Führung** —
dieselbe Unterscheidung, die `test_betreiberdoku.py` für Variablennamen trifft,
wenn es nur die README-Tabellenzeile liest und nicht den Fließtext:

> **Regel A — Betreiberdoku.** In `.env.example` und `README.md` ist *jede*
> Nennung der Form `METHODE /pfad` eine Führung. Wer die Vorlage liest, liest sie
> als Beschreibung des laufenden Systems; ein Pfad darin, den es nicht gibt, ist
> genau die Täuschung aus 28a §5, nur mit einem Pfad statt einem Namen.
>
> **Regel B — Routenkatalog.** In `app/**` und `tools/**` gilt der
> ```` ```text ````-Block am Modulkopf, dessen erste Zeile eine Routenzeile ist.
> Genau dort führt dieser Baum seine Routen auf; der Fließtext daneben erzählt
> Historie und Zukunft und muss das dürfen.

Gemessen am 2026-09-07: Regel A prüft 9 Nennungen, Regel B 7 in 4 Dateien, und
die Ausnahmeliste ist **leer**.

## Gültig heißt: von den **registrierten** Routen getroffen

Nicht „steht in einer Liste in diesem Modul" — das prüfte wieder nur, dass zwei
Listen übereinstimmen (Auftrag 29a §2.2). Die Menge kommt aus der gebauten App,
und verglichen wird mit `Pfadmuster`, also mit Starlettes eigener Übersetzung.
Damit ist auch ein **konkreter** Beispielpfad gültig: `/get-solution/sub_7` trifft
`/get-solution/{subexerciseId}`.

## Bekannte Lücken — benannt, nicht verschwiegen

- **Eine Route ohne Methode.** „die Route `/get-solution`" im Fließtext sieht
  diese Wache nicht. Mit Methode geschrieben ist die übliche Form in diesem Baum
  (68 von 156 Pfadnennungen), und ohne diese Einschränkung wäre die Regel wieder
  die naive.
- **Ein falscher Katalog in einer Datei ohne ```` ```text ````-Block.** Wer seine
  Routen anders aufschreibt, entgeht Regel B. Dagegen steht, dass ein neuer
  Router ohnehin `tests/contract/test_kein_transkript_ueber_http.py` und
  `tests/oracle/test_invariante_s_routen.py` rot macht.
- **Prosa in `tests/**`.** Absichtlich nicht geprüft: Dort stehen Gegenbeispiele
  und historische Belege dichter als irgendwo sonst, und ein Testkommentar ist
  keine Betreiberauskunft. Die dritte Stelle aus §7 des Auftrags
  (`test_kein_transkript_ueber_http.py`) war eine **Zahl**, keine Route — sie ist
  berichtigt, aber sie fiele auch unter keine Routenwache.
- **Andere Dokumentdateien.** Der Fliesstext von `docs/**` wird hier nicht
  gelesen; die Betreiberauskunft sind `.env.example` und `README.md`.
  `docs/betrieb.md` hat eine Wache eigener Art (`tests/contract/
  test_betriebsanleitung.py`). **Tabellenzeilen** der Form `| METHOD | /path |`
  liest diese Datei dagegen auf **jeder** Betreiberseite, `docs/` eingeschlossen
  (`betreiberdateien()` aus `tests/baum.py`): Eine Routentabelle sagt, was ist,
  wo immer sie steht.
"""

from __future__ import annotations

import ast
import pathlib
import re
from typing import Any

import pytest

from app.core.middleware import Pfadmuster
from tests.baum import BAUM, betreiberdateien, python_dateien
from tests.routen import registrierte_routen

#: Die Betreiberdoku — dort ist jede Nennung eine Führung (Regel A).
BETREIBERDOKU = (".env.example", "README.md")

#: Bereiche, in denen Regel B nach Routenkatalogen sucht.
#:
#: `PROSA_*` statt schlicht `CODEBEREICHE`, weil `tests/grundmengen.py` seit
#: Auftrag 28a baumweit eindeutige Konstantennamen verlangt: Zwei gleichnamige
#: Grundmengen in zwei Dateien koennten einander Deckung geben, und dann waere
#: eine von beiden ungesichert, ohne dass es auffiele.
PROSA_CODEBEREICHE = ("app", "tools")

#: `METHODE /pfad`, wahlweise in Backticks. Der Pfad endet vor Satzzeichen.
NENNUNG = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\s+`?(/[A-Za-z0-9_.{}][A-Za-z0-9_.\-{}/]*)")

#: Eine Zeile, die einen Routenkatalog eröffnet.
KATALOGZEILE = re.compile(r"^\s*(?:GET|POST|PUT|PATCH|DELETE)\s+/\S*")

#: A row of a Markdown table whose first two cells are a method and a path — the
#: form of the route tables in `README.md` (`| \`GET\` | \`/health/live\` | … |`).
#:
#: `NENNUNG` above does not see such a row: a cell border stands between method
#: and path. Until this was added, a table row naming a route that is gone stayed
#: green — and the route tables are exactly where an operator looks a route up.
TABELLENZEILE = re.compile(
    r"^\|\s*`?(GET|POST|PUT|PATCH|DELETE)`?\s*\|\s*`?(/[A-Za-z0-9_.{}][A-Za-z0-9_.\-{}/]*)",
    re.MULTILINE,
)

#: **Nennungen, die eine Route führen, die es nicht gibt — mit Grund.**
#:
#: Heute leer, und das ist die Aussage. Eine Ausnahme hier ist eine Handlung:
#: Wer eine einträgt, sagt, warum die Doku eine Route führen soll, die der Host
#: nicht hat. Wächst die Liste über eine Handvoll, stimmt die Erkennungsregel
#: nicht mehr (Auftrag 29a §11) — dann gehört sie geändert, nicht die Liste.
PROSA_AUSNAHMEN: dict[str, str] = {}

#: Untergrenzen. Ohne sie wäre jede Prüfung unten über der leeren Menge grün —
#: der Fehler, den dieses Projekt siebenmal hatte (`tests/grundmengen.py`).
MINDESTENS_NENNUNGEN_DOKU = 6
MINDESTENS_NENNUNGEN_KATALOG = 5
MINDESTENS_KATALOGDATEIEN = 3
#: Floor of the table rows of the operator docs: 48 rows in `README.md` on
#: 2026-11-27, and still more than 40 when module B and C go.
MINDESTENS_TABELLENZEILEN_DOKU = 20
#: Floor of the table rows on the operator pages under `docs/`: 2 in
#: `docs/betrieb.md` on 2026-11-27 (`GET /symbol-classes`, `POST /save-solution`).
MINDESTENS_TABELLENZEILEN_DOCS = 2


def gueltige_pfade(app: Any) -> Pfadmuster:
    """Die registrierten Routen als Muster — nicht als Liste im Testmodul."""
    return Pfadmuster([eintrag.pfad for eintrag in registrierte_routen(app, mindestens=6)])


def nennungen(text: str) -> list[str]:
    """Jede `METHODE /pfad`-Nennung eines Textes, ohne anhängende Satzzeichen."""
    return [pfad.rstrip("./,;:)`") for _methode, pfad in NENNUNG.findall(text)]


def tabellennennungen(text: str) -> list[str]:
    """Every path in a table row of the form `| METHOD | /path | … |`."""
    return [pfad.rstrip("./,;:)`") for _methode, pfad in TABELLENZEILE.findall(text)]


def betreiberdoku_nennungen(name: str) -> list[str]:
    """What rule A reads in one operator file: the prose mentions and the table rows."""
    text = (BAUM / name).read_text(encoding="utf-8")
    return nennungen(text) + tabellennennungen(text)


def tabellenzeilen_je_betreiberseite() -> dict[str, list[str]]:
    """The route table rows of every operator page — `.env.example`, `README.md`
    and every page under `docs/`, collected with their floor by `tests/baum.py`.

    A page is found by being an operator page, not by its name: a new page under
    `docs/` falls under this rule without a line here.
    """
    return {
        str(datei.relative_to(BAUM)): tabellennennungen(datei.read_text(encoding="utf-8"))
        for datei in betreiberdateien()
    }


def docstrings(datei: pathlib.Path) -> list[str]:
    """Modul-, Klassen- und Funktionsdocstrings einer Python-Datei."""
    baum = ast.parse(datei.read_text(encoding="utf-8"), filename=str(datei))
    gefunden: list[str] = []
    for knoten in ast.walk(baum):
        if isinstance(
            knoten, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef
        ) and (text := ast.get_docstring(knoten)):
            gefunden.append(text)
    return gefunden


def routenkataloge(datei: pathlib.Path) -> list[str]:
    """Die ```text-Bloecke einer Datei, die einen Routenkatalog eroeffnen.

    Die **erste** Zeile entscheidet, nicht irgendeine: Ein Block, der mit einer
    Middleware-Kette oder einer Zeitstaffel beginnt und irgendwo unten einen
    Pfad nennt, ist kein Katalog.
    """
    gefunden: list[str] = []
    for text in docstrings(datei):
        for block in re.findall(r"```text\n(.*?)```", text, re.S):
            zeilen = [zeile for zeile in block.splitlines() if zeile.strip()]
            if zeilen and KATALOGZEILE.match(zeilen[0]):
                gefunden.append(block)
    return gefunden


def unbekannte(pfade: list[str], muster: Pfadmuster) -> list[str]:
    """Die genannten Pfade, die keine registrierte Route treffen."""
    return sorted(
        {
            pfad
            for pfad in pfade
            if pfad not in PROSA_AUSNAHMEN and muster.treffer(pfad) is None
        }
    )


class TestDieGrundmengeTraegt:
    """Ohne diese Klasse waere jede Pruefung unten ueber einer leeren Menge gruen."""

    def test_es_gibt_zwei_betreiberdateien_und_zwei_codebereiche(self) -> None:
        assert len(BETREIBERDOKU) == 2
        assert len(PROSA_CODEBEREICHE) == 2

    def test_die_betreiberdoku_nennt_ueberhaupt_routen(self) -> None:
        gefunden = [
            pfad
            for name in BETREIBERDOKU
            for pfad in nennungen((BAUM / name).read_text(encoding="utf-8"))
        ]

        assert len(gefunden) >= MINDESTENS_NENNUNGEN_DOKU, gefunden

    def test_die_seiten_unter_docs_fuehren_routen_in_tabellen(self) -> None:
        """The floor of the table rows under `docs/`: the pages are read at all."""
        je_seite = tabellenzeilen_je_betreiberseite()
        unter_docs = [
            pfad for seite, pfade in je_seite.items() if seite.startswith("docs/") for pfad in pfade
        ]

        assert any(seite.startswith("docs/") for seite in je_seite), sorted(je_seite)
        assert len(unter_docs) >= MINDESTENS_TABELLENZEILEN_DOCS, je_seite

    def test_die_betreiberdoku_fuehrt_routen_in_tabellen(self) -> None:
        """The floor of the table rows: the reading finds them at all."""
        gefunden = [
            pfad
            for name in BETREIBERDOKU
            for pfad in tabellennennungen((BAUM / name).read_text(encoding="utf-8"))
        ]

        assert len(gefunden) >= MINDESTENS_TABELLENZEILEN_DOKU, gefunden

    def test_es_gibt_ueberhaupt_routenkataloge(self) -> None:
        dateien = [
            datei for datei in python_dateien(*PROSA_CODEBEREICHE) if routenkataloge(datei)
        ]
        gefunden = [
            pfad
            for datei in dateien
            for block in routenkataloge(datei)
            for pfad in nennungen(block)
        ]

        assert len(dateien) >= MINDESTENS_KATALOGDATEIEN, [str(d) for d in dateien]
        assert len(gefunden) >= MINDESTENS_NENNUNGEN_KATALOG, gefunden

    def test_die_erkennung_findet_eine_nennung_die_es_gibt(self) -> None:
        """Gegenprobe zum Ausdruck selbst — sonst bewiese er nur, dass er nichts findet."""
        assert nennungen("Der Realm (GET /api/oracle/reconsult) …") == [
            "/api/oracle/reconsult"
        ]
        assert nennungen("`POST /api/exercises`, danach") == ["/api/exercises"]

    def test_die_erkennung_liest_tabellenzeilen(self) -> None:
        """A table row is read — and the prose expression alone would not read it."""
        zeile = "| `POST` | `/reconsult` | **Modul C.** Beantwortet eine Rueckfrage. |"

        assert tabellennennungen(zeile) == ["/reconsult"]
        assert nennungen(zeile) == []
        assert tabellennennungen("| GET | /health/live | lebt |") == ["/health/live"]
        # A row whose first cell is no method is no route row.
        assert tabellennennungen("| `subexerciseId` | `/x` |") == []

    def test_die_erkennung_liest_keinen_dateipfad_als_route(self) -> None:
        """Sonst waere `app/oracle/router_agent.py` eine Route ohne Registrierung."""
        assert nennungen("siehe app/oracle/router_agent.py") == []
        assert nennungen(f"in {pathlib.Path.home() / 'host'} liegt der Baum") == []

    def test_die_ausnahmeliste_bleibt_kurz(self) -> None:
        """Waechst sie, stimmt die Erkennungsregel nicht mehr (Auftrag 29a §11)."""
        assert len(PROSA_AUSNAHMEN) <= 3, PROSA_AUSNAHMEN
        assert all(grund.strip() for grund in PROSA_AUSNAHMEN.values()), PROSA_AUSNAHMEN


class TestKeineRouteInDerDokuDieEsNichtGibt:
    @pytest.mark.parametrize("name", BETREIBERDOKU)
    def test_regel_a_jede_nennung_der_betreiberdoku_trifft_eine_route(
        self, app: Any, name: str
    ) -> None:
        """Der Befund selbst: `.env.example` nannte `GET /api/oracle/solution`.

        Die Route heisst seit Auftrag 29 `GET /get-solution/{subexerciseId}`. Ein
        Betreiber, der die alte sucht, sucht an der falschen Stelle — und die
        Zeile daneben beschreibt die CORS-Freiheit des Agent-Realms, also genau
        die Zusicherung, die man nachschlaegt, wenn man ihr nicht traut.
        """
        gefunden = unbekannte(betreiberdoku_nennungen(name), gueltige_pfade(app))

        assert not gefunden, (
            f"{name} fuehrt Routen, die dieser Host nicht hat: {gefunden}. "
            f"Entweder ist die Route umbenannt worden, oder die Zeile beschreibt "
            f"einen Zustand von gestern."
        )

    def test_jede_tabellenzeile_jeder_betreiberseite_trifft_eine_route(self, app: Any) -> None:
        """Rule A for table rows, on every operator page — `docs/` included.

        A row with a route that is gone stood green in `docs/betrieb.md` while the
        same row in `README.md` turned red: the rule knew one file by name.
        """
        muster = gueltige_pfade(app)
        fehler = {
            seite: schlecht
            for seite, pfade in tabellenzeilen_je_betreiberseite().items()
            if (schlecht := unbekannte(pfade, muster))
        }

        assert not fehler, (
            f"Routentabellen der Betreiberdoku fuehren Routen, die dieser Host nicht hat: "
            f"{fehler}."
        )

    def test_regel_b_jeder_routenkatalog_nennt_nur_registrierte_routen(
        self, app: Any
    ) -> None:
        """Der Katalog am Modulkopf ist die Stelle, an der eine Datei ihre Routen fuehrt.

        Was daneben im Fliesstext steht, darf Historie und Zukunft nennen — der
        Katalog nicht: Er sagt, was **ist**.
        """
        muster = gueltige_pfade(app)
        fehler: dict[str, list[str]] = {}
        for datei in python_dateien(*PROSA_CODEBEREICHE):
            for block in routenkataloge(datei):
                if schlecht := unbekannte(nennungen(block), muster):
                    fehler.setdefault(str(datei.relative_to(BAUM)), []).extend(schlecht)

        assert not fehler, f"Routenkataloge nennen unbekannte Routen: {fehler}"

    def test_ein_konkreter_beispielpfad_gilt_als_gueltig(self, app: Any) -> None:
        """`/get-solution/sub_7` ist die Route, nur mit eingesetzter Kennung.

        Ohne diese Zeile muesste jede Doku ihre Beispiele in Schablonenform
        schreiben — und eine Wache, die verstaendliche Beispiele verbietet, wird
        umgangen statt befolgt.
        """
        assert unbekannte(["/get-solution/sub_7", "/api/exercises/ex_1"], gueltige_pfade(app)) == []


class TestDieGegenprobe:
    """Sie steht als Test hier und nicht nur im Bericht — sonst verfaellt sie."""

    def test_eine_erfundene_route_wird_erkannt(self, app: Any) -> None:
        """Der Befund, nachgestellt: genau der Pfad aus `.env.example`.

        **Beide** Pfade des Satzes sind heute unbekannt: `/api/oracle/solution`
        seit Auftrag 29, `/api/oracle/reconsult` seit Auftrag 30 — Modul C liegt
        jetzt auf `/reconsult` (Redesign §9). Der Satz ist damit ein noch
        besseres Gegenbeispiel als am Tag, an dem er gefunden wurde.
        """
        muster = gueltige_pfade(app)
        text = "Der Agent-Realm (GET /api/oracle/solution, POST /api/oracle/reconsult) …"

        assert unbekannte(nennungen(text), muster) == [
            "/api/oracle/reconsult",
            "/api/oracle/solution",
        ]

    def test_eine_tabellenzeile_mit_einer_entfallenen_route_wird_erkannt(
        self, app: Any
    ) -> None:
        """The case rule A did not see before: a route gone, its table row left.

        Planted in a copy of the real README text, so that the table it stands
        in is the real one: the route is found, and nothing else is.
        """
        text = (BAUM / "README.md").read_text(encoding="utf-8")
        gepflanzt = text + "\n| `POST` | `/api/oracle/reconsult` | a route that is gone |\n"

        assert unbekannte(
            nennungen(gepflanzt) + tabellennennungen(gepflanzt), gueltige_pfade(app)
        ) == ["/api/oracle/reconsult"]

    def test_eine_tabellenzeile_unter_docs_mit_einer_entfallenen_route_wird_erkannt(
        self, app: Any
    ) -> None:
        """The same planted row, in a copy of `docs/betrieb.md`: found there as well."""
        text = (BAUM / "docs" / "betrieb.md").read_text(encoding="utf-8")
        gepflanzt = text + "\n| `POST` | `/api/oracle/reconsult` | a route that is gone |\n"

        assert unbekannte(tabellennennungen(gepflanzt), gueltige_pfade(app)) == [
            "/api/oracle/reconsult"
        ]

    def test_eine_route_aus_der_zukunft_wird_ebenfalls_erkannt(self, app: Any) -> None:
        """Eine Route, die ein spaeterer Auftrag anlegen wuerde.

        Im **Katalog** waere sie ein Fehler — er sagt, was ist. Im Fliesstext ist
        sie richtig, und deshalb liest Regel B nur den Katalog.

        Bis Auftrag 30 stand hier `GET /reconsult`, die Route, die dieser
        Auftrag angelegt hat. Sie taugt nicht mehr als Gegenbeispiel: Sie gibt
        es. An ihre Stelle tritt die naechste, die es noch nicht gibt.
        """
        assert unbekannte(nennungen("GET /solutions/{solutionId}"), gueltige_pfade(app)) == [
            "/solutions/{solutionId}"
        ]

    def test_die_pruefung_ist_nicht_blind_scharf(self, app: Any) -> None:
        """Gegenrichtung: Die heutigen Routen loesen sie nicht aus.

        Ohne diese Zeile bewiese die Wache nur, dass sie alles ablehnt.
        """
        muster = gueltige_pfade(app)
        alle = [eintrag.pfad for eintrag in registrierte_routen(app, mindestens=6)]

        assert unbekannte(alle, muster) == []
