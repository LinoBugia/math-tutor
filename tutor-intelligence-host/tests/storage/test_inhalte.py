"""Aufgaben, Teilaufgaben, Loesungen, Nutzer (Redesign §3, Auftrag 27 §3.1).

Diese Repositories haben in diesem Auftrag **keinen** Verbraucher — die alten
Routen laufen unveraendert weiter (§2). Geprueft werden sie trotzdem
vollstaendig: Angelegt und ungeprueft waere derselbe Zustand wie nicht angelegt,
nur mit dem Anschein von Fortschritt.
"""

from __future__ import annotations

import sqlite3

import pytest

from app.storage.datenbank import Datenbank
from app.storage.inhalte import (
    MAX_AMBIGUITY,
    MAX_SOLUTION_MD,
    Inhalte,
    InhaltNichtGefundenError,
    kuerze,
)
from tests.conftest import JETZT


@pytest.fixture
def inhalte(datenbank: Datenbank) -> Inhalte:
    return Inhalte(datenbank)


def lege_teilaufgabe_an(inhalte: Inhalte, *, klassen: tuple[str, ...] = ()) -> str:
    inhalte.lege_aufgabe_an(aufgabe_id="ex1", source_file="blatt-01.pdf", jetzt=JETZT)
    inhalte.lege_teilaufgabe_an(
        teilaufgabe_id="sub1",
        aufgabe_id="ex1",
        ordinal=1,
        label="1a",
        subexercise_md="Loese $3x + 7 = 22$.",
        jetzt=JETZT,
        symbol_classes=klassen,
    )
    return "sub1"


class TestAufgabenUndTeilaufgaben:
    def test_eine_aufgabe_traegt_kein_exercise_md(self, datenbank: Datenbank) -> None:
        """Von Lino ausdruecklich gestrichen (Redesign §3).

        Die Datei und ihre Subexercises genuegen; ein zusaetzliches Markdown der
        ganzen Aufgabe waere ein zweiter Stand desselben Inhalts.
        """
        spalten = {
            str(zeile["name"]) for zeile in datenbank.abfragen("PRAGMA table_info(exercises)")
        }

        assert "exercise_md" not in spalten

    def test_die_nutzerspalte_ist_von_anfang_an_da_und_darf_leer_sein(
        self, inhalte: Inhalte
    ) -> None:
        """Der Unterschied zwischen spaeter migrieren und spaeter umbauen."""
        ohne = inhalte.lege_aufgabe_an(aufgabe_id="ex1", source_file="a.pdf", jetzt=JETZT)
        inhalte.lege_nutzer_an(user_id="u1", jetzt=JETZT, label="Lino")
        mit = inhalte.lege_aufgabe_an(
            aufgabe_id="ex2", source_file="b.pdf", jetzt=JETZT, user_id="u1"
        )

        assert ohne.user_id is None
        assert mit.user_id == "u1"
        assert inhalte.nutzer("u1") == ("u1", "Lino")

    def test_eine_teilaufgabe_ist_adressierbar(self, inhalte: Inhalte) -> None:
        kennung = lege_teilaufgabe_an(inhalte)

        geladen = inhalte.teilaufgabe(kennung)

        assert geladen is not None
        assert geladen.label == "1a"
        assert geladen.sol_counter == 0
        assert geladen.ambiguity is None

    def test_teilaufgaben_kommen_in_ihrer_reihenfolge(self, inhalte: Inhalte) -> None:
        inhalte.lege_aufgabe_an(aufgabe_id="ex1", source_file="a.pdf", jetzt=JETZT)
        for ordnungszahl, label in ((2, "1b"), (1, "1a"), (3, "1c")):
            inhalte.lege_teilaufgabe_an(
                teilaufgabe_id=f"sub{ordnungszahl}",
                aufgabe_id="ex1",
                ordinal=ordnungszahl,
                label=label,
                subexercise_md="…",
                jetzt=JETZT,
            )

        assert [teil.label for teil in inhalte.teilaufgaben("ex1")] == ["1a", "1b", "1c"]

    def test_zwei_teilaufgaben_mit_derselben_ordnungszahl_gehen_nicht(
        self, inhalte: Inhalte
    ) -> None:
        lege_teilaufgabe_an(inhalte)

        with pytest.raises(InhaltNichtGefundenError):
            inhalte.lege_teilaufgabe_an(
                teilaufgabe_id="sub2",
                aufgabe_id="ex1",
                ordinal=1,
                label="1a nochmal",
                subexercise_md="…",
                jetzt=JETZT,
            )

    def test_eine_blockierende_unklarheit_hat_ihren_platz(self, inhalte: Inhalte) -> None:
        """Bei Mathematik ist eine erfundene Loesung schlimmer als keine (§3.1)."""
        inhalte.lege_aufgabe_an(aufgabe_id="ex1", source_file="a.pdf", jetzt=JETZT)
        inhalte.lege_teilaufgabe_an(
            teilaufgabe_id="sub1",
            aufgabe_id="ex1",
            ordinal=1,
            label="1a",
            subexercise_md="…",
            jetzt=JETZT,
            ambiguity="Der Exponent ist nicht lesbar.",
        )

        geladen = inhalte.teilaufgabe("sub1")

        assert geladen is not None
        assert geladen.ambiguity == "Der Exponent ist nicht lesbar."

    def test_eine_geloeschte_aufgabe_nimmt_ihre_teilaufgaben_mit(
        self, inhalte: Inhalte, datenbank: Datenbank
    ) -> None:
        lege_teilaufgabe_an(inhalte)

        datenbank.ausfuehren("DELETE FROM exercises WHERE id = 'ex1'")

        assert inhalte.teilaufgaben("ex1") == []


class TestDieSymbolklassenAmSubexercise:
    """`FEATURE-MATH-SYMBOLS.md` §4: A setzt, B ergaenzt."""

    def test_modul_a_setzt(self, inhalte: Inhalte) -> None:
        kennung = lege_teilaufgabe_an(inhalte, klassen=("gleichungen-und-ungleichungen",))
        geladen = inhalte.teilaufgabe(kennung)

        assert geladen is not None
        assert geladen.symbol_classes == ("gleichungen-und-ungleichungen",)

    def test_modul_b_ergaenzt_und_ersetzt_nicht(self, inhalte: Inhalte) -> None:
        """Die Palette darf grosszuegiger sein als der Loesungsweg."""
        kennung = lege_teilaufgabe_an(inhalte, klassen=("gleichungen-und-ungleichungen",))

        danach = inhalte.ergaenze_symbolklassen(
            kennung, ("bruch-und-dezimalzahlen", "stufe-mittelstufe")
        )

        assert danach == (
            "gleichungen-und-ungleichungen",
            "bruch-und-dezimalzahlen",
            "stufe-mittelstufe",
        )

    def test_eine_doppelte_klasse_kommt_nicht_zweimal_hinein(self, inhalte: Inhalte) -> None:
        kennung = lege_teilaufgabe_an(inhalte, klassen=("gleichungen-und-ungleichungen",))

        danach = inhalte.ergaenze_symbolklassen(kennung, ("gleichungen-und-ungleichungen",))

        assert danach == ("gleichungen-und-ungleichungen",)

    def test_eine_unbekannte_teilaufgabe_ist_ein_fehler(self, inhalte: Inhalte) -> None:
        with pytest.raises(InhaltNichtGefundenError):
            inhalte.ergaenze_symbolklassen("gibt-es-nicht", ("algebra",))


class TestDieVersionskette:
    """`sol_counter` ist von Haus aus eine Versionskette (Redesign §2)."""

    def test_die_erste_loesung_ist_fassung_eins(self, inhalte: Inhalte) -> None:
        kennung = lege_teilaufgabe_an(inhalte)

        loesung = inhalte.schreibe_loesung(
            loesung_id="sol1",
            teilaufgabe_id=kennung,
            solution_md="x = 5",
            origin="solver",
            jetzt=JETZT,
        )

        assert loesung.version == 1
        teil = inhalte.teilaufgabe(kennung)
        assert teil is not None
        assert teil.sol_counter == 1

    def test_a_second_version_follows_the_first(self, inhalte: Inhalte) -> None:
        """The chain over two writes of two origins.

        Until module C was removed this test let a follow-up question write the
        second version (`reconsult`, Redesign §6); since then a curated version
        on top of a stored one is the case that remains.
        """
        kennung = lege_teilaufgabe_an(inhalte)
        inhalte.schreibe_loesung(
            loesung_id="sol1",
            teilaufgabe_id=kennung,
            solution_md="x = 5",
            origin="solver",
            jetzt=JETZT,
        )

        zweite = inhalte.schreibe_loesung(
            loesung_id="sol2",
            teilaufgabe_id=kennung,
            solution_md="x = 5, ausfuehrlicher",
            origin="curated",
            jetzt=JETZT,
        )

        assert zweite.version == 2
        juengste = inhalte.juengste_loesung(kennung)
        assert juengste is not None
        assert juengste.id == "sol2"
        assert juengste.origin == "curated"
        assert [loesung.version for loesung in inhalte.loesungen(kennung)] == [1, 2]

    def test_eine_fremde_herkunft_wird_abgewiesen(self, inhalte: Inhalte) -> None:
        kennung = lege_teilaufgabe_an(inhalte)

        with pytest.raises(InhaltNichtGefundenError, match="origin"):
            inhalte.schreibe_loesung(
                loesung_id="sol1",
                teilaufgabe_id=kennung,
                solution_md="x = 5",
                origin="erfunden",
                jetzt=JETZT,
            )

    def test_die_datenbank_laesst_eine_fremde_herkunft_auch_nicht_zu(
        self, inhalte: Inhalte, datenbank: Datenbank
    ) -> None:
        """Zweiter Riegel: auch an den Repositories vorbei geht es nicht."""
        lege_teilaufgabe_an(inhalte)

        with pytest.raises(sqlite3.IntegrityError):
            datenbank.ausfuehren(
                "INSERT INTO solutions (id, subexercise_id, version, solution_md, origin, "
                "created_at) VALUES ('x', 'sub1', 1, 'md', 'erfunden', 'jetzt')"
            )

    def test_zwei_fassungen_mit_derselben_nummer_gehen_nicht(
        self, inhalte: Inhalte, datenbank: Datenbank
    ) -> None:
        kennung = lege_teilaufgabe_an(inhalte)
        inhalte.schreibe_loesung(
            loesung_id="sol1",
            teilaufgabe_id=kennung,
            solution_md="x = 5",
            origin="solver",
            jetzt=JETZT,
        )

        with pytest.raises(sqlite3.IntegrityError):
            datenbank.ausfuehren(
                "INSERT INTO solutions (id, subexercise_id, version, solution_md, origin, "
                "created_at) VALUES ('sol9', 'sub1', 1, 'md', 'solver', 'jetzt')"
            )

    def test_eine_loesung_ohne_teilaufgabe_ist_ein_fehler(self, inhalte: Inhalte) -> None:
        with pytest.raises(InhaltNichtGefundenError):
            inhalte.schreibe_loesung(
                loesung_id="sol1",
                teilaufgabe_id="gibt-es-nicht",
                solution_md="x = 5",
                origin="solver",
                jetzt=JETZT,
            )

    def test_das_strukturierte_json_liegt_neben_dem_markdown(self, inhalte: Inhalte) -> None:
        """Es dient der Datenbank und dem spaeteren Scheiben-Ausbau (§3.1)."""
        kennung = lege_teilaufgabe_an(inhalte)

        loesung = inhalte.schreibe_loesung(
            loesung_id="sol1",
            teilaufgabe_id=kennung,
            solution_md="x = 5",
            solution_json='{"steps": []}',
            origin="solver",
            jetzt=JETZT,
        )

        assert loesung.solution_json == '{"steps": []}'
        gelesen = inhalte.juengste_loesung(kennung)
        assert gelesen is not None
        assert gelesen.solution_json == '{"steps": []}'


class TestDieLaengengrenzenGeltenBeimSchreiben:
    """**Auftrag 29a §3.** Die Spalte entscheidet, was in ihr stehen darf.

    Bis dahin standen die Grenzen nur an den Antwortmodellen. Ein zu langes Feld
    landete ungeprueft in der Tabelle und sprengte erst **beim Lesen** die
    Antwort — HTTP 500 statt `blocked` bzw. `ready`, an der einzigen Route, die
    Loesungsinhalt fuehrt (Host-Review 29, B-5).
    """

    def test_die_zahlen_sind_die_der_fachlichen_herleitung(self) -> None:
        """Sie sind beim Umzug in diese Datei **nicht** neu gewaehlt worden.

        `MAX_AMBIGUITY` war `MAX_SHORT_TEXT * 4`, `MAX_SOLUTION_MD` war
        `MAX_LONG_MARKDOWN * 4`. Die Herleitung steht jetzt nur noch hier — ohne
        diese Zeile waeren es zwei Zahlen ohne Geschichte, und die naechste
        Aenderung an `app/oracle/limits.py` liefe still an ihnen vorbei.
        """
        from app.oracle.limits import MAX_LONG_MARKDOWN, MAX_SHORT_TEXT

        assert MAX_AMBIGUITY == MAX_SHORT_TEXT * 4
        assert MAX_SOLUTION_MD == MAX_LONG_MARKDOWN * 4

    def test_die_antwortmodelle_lesen_genau_diese_zahlen(self) -> None:
        """Eine Grenze, zwei Leser — sonst koennen sie auseinanderlaufen.

        Ueber die Feldmetadaten von Pydantic und nicht ueber die Konstanten:
        Geprueft werden soll, was das Modell **wirklich** bindet, nicht was
        daneben importiert wurde.
        """
        from app.oracle.aufgabe.contracts import TeilaufgabeAnsicht
        from app.oracle.read_solution import Loesungsantwort

        def grenze(modell: type, feld: str) -> int | None:
            for regel in modell.model_fields[feld].metadata:
                if (wert := getattr(regel, "max_length", None)) is not None:
                    return int(wert)
            return None

        assert grenze(Loesungsantwort, "solution_md") == MAX_SOLUTION_MD
        assert grenze(Loesungsantwort, "ambiguity") == MAX_AMBIGUITY
        assert grenze(TeilaufgabeAnsicht, "ambiguity") == MAX_AMBIGUITY

    def test_ein_zu_langes_ambiguity_wird_beim_anlegen_gekuerzt(
        self, inhalte: Inhalte
    ) -> None:
        inhalte.lege_aufgabe_an(aufgabe_id="ex1", source_file="blatt.pdf", jetzt=JETZT)
        angelegt = inhalte.lege_teilaufgabe_an(
            teilaufgabe_id="sub1",
            aufgabe_id="ex1",
            ordinal=1,
            label="1a",
            subexercise_md="Loese.",
            ambiguity="x" * (MAX_AMBIGUITY + 500),
            jetzt=JETZT,
        )

        assert angelegt.ambiguity is not None
        assert len(angelegt.ambiguity) == MAX_AMBIGUITY
        assert "truncated by the host" in angelegt.ambiguity
        # Und in der Zeile steht dasselbe: gekuerzt wird beim Schreiben, einmal.
        gelesen = inhalte.teilaufgabe("sub1")
        assert gelesen is not None
        assert gelesen.ambiguity == angelegt.ambiguity

    def test_eine_zu_lange_loesung_wird_beim_schreiben_gekuerzt(
        self, inhalte: Inhalte
    ) -> None:
        kennung = lege_teilaufgabe_an(inhalte)

        loesung = inhalte.schreibe_loesung(
            loesung_id="sol1",
            teilaufgabe_id=kennung,
            solution_md="y" * (MAX_SOLUTION_MD + 500),
            origin="solver",
            jetzt=JETZT,
        )

        assert len(loesung.solution_md) == MAX_SOLUTION_MD
        assert "truncated by the host" in loesung.solution_md
        gelesen = inhalte.juengste_loesung(kennung)
        assert gelesen is not None
        assert gelesen.solution_md == loesung.solution_md

    def test_ein_text_unter_der_grenze_bleibt_bytegleich(self) -> None:
        """Die Gegenrichtung — ein `kuerze()`, das jeden Text anfasst, waere schlimmer.

        Auch der Grenzfall **genau auf** der Grenze bleibt unangetastet: `<=`
        und nicht `<`, sonst verlöre jede maximal lange Loesung ihre letzten
        Zeichen an eine Marke, die nichts sagt.
        """
        assert kuerze("kurz", 100, feld="probe") == "kurz"
        assert kuerze("x" * 100, 100, feld="probe") == "x" * 100

    def test_die_marke_passt_immer_in_die_grenze(self) -> None:
        """Sonst verschoebe die Kuerzung das Problem nur um die Markenlaenge.

        Der Ausgang ist die Antwort, die den Text traegt: Sie ist auf dieselbe
        Zahl gebunden, und ein Ergebnis von `grenze + len(marke)` liefe wieder
        in denselben `ValidationError`.
        """
        for laenge in (MAX_AMBIGUITY + 1, MAX_AMBIGUITY + 5_000):
            assert len(kuerze("z" * laenge, MAX_AMBIGUITY, feld="probe")) == MAX_AMBIGUITY
        assert len(kuerze("z" * 200_000, MAX_SOLUTION_MD, feld="probe")) == MAX_SOLUTION_MD

    def test_der_anfang_des_textes_bleibt_erhalten(self) -> None:
        """Gekuerzt wird hinten. Die ersten Zeichen sind die, die etwas sagen."""
        gekuerzt = kuerze("ANFANG" + "x" * 2_000, MAX_AMBIGUITY, feld="probe")

        assert gekuerzt.startswith("ANFANG")
