"""Der Katalog — `python -m tools.datenbank katalog` (Auftrag 37 §3, Kriterium 5).

Er beantwortet die Betreiberfrage „was ist schon geloest" **vollstaendig**:
Fassungen, Herkunft, Kosten. Geprueft wird ueber `main()` mit echten Argumenten,
so wie Lino ihn aufruft — dieselbe Bauform wie `test_datenbank_werkzeug.py`.

Drei Dinge, die diese Datei ausdruecklich festhaelt:

* **Der Katalog sagt, was die Liste nicht sagen darf** — und dieselbe
  Reihenfolge wie sie, damit oben dasselbe Blatt steht.
* **Er gibt keinen Loesungstext aus.** Die Frage braucht ihn nicht.
* **Er zaehlt ehrlich:** abgewiesene Laeufe als unbezahlt. Since task 38 an A
  run stands under the sheet it created; only runs attached to no sheet are
  collected at the end, and the catalog says why.
"""

from __future__ import annotations

import pathlib
from datetime import timedelta

import pytest

from app.core.ids import FixedClock, SequenceIdFactory
from app.oracle.composition import UNBEZAHLTE_GRUENDE
from app.storage.datenbank import Datenbank, verbinde
from app.storage.inhalte import Inhalte
from app.storage.transkript import Laufprotokoll, Transkripte, oeffne_schreiber
from tests.conftest import JETZT
from tests.oracle import builders
from tests.storage.test_datenbank_werkzeug import Ausgabe, rufe
from tools.datenbank.__main__ import EXIT_BEDIENFEHLER, main
from tools.datenbank.katalog import baue_katalog

#: Ein Kennzeichen, das **nur** im Loesungstext steht — die Probe, dass er fehlt.
LOESUNGSKENNZEICHEN = "GEHEIM-KATALOG-7Q"


def lauf(
    datenbank: Datenbank,
    ids: SequenceIdFactory,
    *,
    modul: str,
    teilaufgabe: str | None,
    ein: int | None = 1000,
    aus: int | None = 500,
    fehler: str | None = None,
    sheet: str | None = None,
) -> None:
    """Eine `runs`-Zeile, geschrieben vom **echten** Transkriptschreiber.

    `sheet` links the row the way module A links its runs once the sheet
    exists (task 38) — through the writer, not by hand.
    """
    schreiber = oeffne_schreiber(datenbank, ids=ids, clock=FixedClock(JETZT))
    verbrauch = None if ein is None and aus is None else {"input_tokens": ein, "output_tokens": aus}
    kennung = schreiber.schreibe(
        Laufprotokoll(
            modul=modul,
            model_id="fake-model-1",
            prompt_hash="0" * 64,
            usage=verbrauch,
            error=fehler,
            subexercise_id=teilaufgabe,
        )
    )
    assert kennung is not None
    if sheet is not None:
        schreiber.link_exercise([kennung], sheet)


def lege_bestand_an(datenbank: Datenbank) -> None:
    """Zwei Blaetter: ein aelteres mit drei Teilaufgaben, ein juengeres unberuehrtes.

    Das aeltere traegt jeden Zustand, den der Katalog unterscheidet: geloest und
    revidiert, blockiert, offen.
    """
    inhalte = Inhalte(datenbank)
    inhalte.lege_aufgabe_an(aufgabe_id="ex_alt", source_file="alt.pdf", jetzt=JETZT)
    for ordinal, (kennung, unklar) in enumerate(
        [("sub_geloest", None), ("sub_blockiert", "Zeile 2 unlesbar."), ("sub_offen", None)],
        start=1,
    ):
        inhalte.lege_teilaufgabe_an(
            teilaufgabe_id=kennung,
            aufgabe_id="ex_alt",
            ordinal=ordinal,
            label=f"1{chr(96 + ordinal)}",
            subexercise_md="Loese $x + 1 = 3$.",
            ambiguity=unklar,
            jetzt=JETZT,
        )
    builders.lege_loesung_an(
        datenbank,
        teilaufgabe_id="sub_geloest",
        loesung_id="sol_1",
        origin="solver",
        solution_md=f"$x = 2$ {LOESUNGSKENNZEICHEN}",
    )
    builders.lege_alte_loesung_an(
        datenbank,
        teilaufgabe_id="sub_geloest",
        loesung_id="sol_2",
        origin="reconsult",
        solution_md=f"$x = 2$ berichtigt {LOESUNGSKENNZEICHEN}",
    )
    inhalte.lege_aufgabe_an(
        aufgabe_id="ex_neu", source_file="neu.png", jetzt=JETZT + timedelta(minutes=5)
    )
    inhalte.lege_teilaufgabe_an(
        teilaufgabe_id="sub_neu",
        aufgabe_id="ex_neu",
        ordinal=1,
        label="a",
        subexercise_md="Berechne $2 + 2$.",
        jetzt=JETZT + timedelta(minutes=5),
    )

    # Kosten: zwei B-Laeufe (einer mit Fehler), ein C-Lauf, ein abgewiesener
    # B-Lauf, zwei A-Laeufe ohne Teilaufgabe. **Eine** Kennungsfabrik fuer alle:
    # Zwei Fabriken vergaeben dieselbe Laufkennung, und der Schreiber schluckte
    # den zweiten Eintrag — mit Absicht, ein Protokollausfall beendet keinen Lauf.
    ids = SequenceIdFactory()
    lauf(datenbank, ids, modul="b", teilaufgabe="sub_geloest", ein=1200, aus=800)
    lauf(datenbank, ids, modul="b", teilaufgabe="sub_geloest", ein=900, aus=None, fehler="x:y")
    lauf(datenbank, ids, modul="c", teilaufgabe="sub_geloest", ein=1500, aus=700)
    lauf(datenbank, ids, modul="b", teilaufgabe="sub_geloest", ein=None, aus=None,
         fehler=UNBEZAHLTE_GRUENDE[0])
    lauf(datenbank, ids, modul="a", teilaufgabe=None, ein=5000, aus=300)
    lauf(datenbank, ids, modul="a", teilaufgabe=None, ein=4000, aus=200)


@pytest.fixture
def bestand(datenbankpfad: pathlib.Path) -> pathlib.Path:
    rufe("init", pfad=datenbankpfad)
    with verbinde(datenbankpfad, anlegen=False) as datenbank:
        lege_bestand_an(datenbank)
    return datenbankpfad


class TestWasDerKatalogSagt:
    def test_geloest_blockiert_offen_und_jede_fassung_mit_herkunft(
        self, bestand: pathlib.Path
    ) -> None:
        text = rufe("katalog", pfad=bestand).text

        assert "ex_alt  " in text and "1/3 Teilaufgabe(n) geloest" in text
        zeile_geloest = next(z for z in text.splitlines() if "sub_geloest" in z)
        assert "GELOEST" in zeile_geloest
        assert "2 Fassung(en): v1 solver" in zeile_geloest
        assert "v2 reconsult" in zeile_geloest
        assert zeile_geloest.endswith("<- v2 gilt")
        assert "blockiert" in next(z for z in text.splitlines() if "sub_blockiert" in z)
        assert "offen" in next(z for z in text.splitlines() if "sub_offen" in z)

    def test_die_kosten_je_modul_und_ehrlich_gezaehlt(self, bestand: pathlib.Path) -> None:
        """Bezahlt, mit Fehler, ohne Angabe, am Deckel abgewiesen — jedes beim Namen."""
        zeilen = rufe("katalog", pfad=bestand).text.splitlines()

        b = next(z.strip() for z in zeilen if z.strip().startswith("b: "))
        c = next(z.strip() for z in zeilen if z.strip().startswith("c: "))
        assert b == (
            "b: 2 bezahlte(r) Lauf/Laeufe, davon 1 mit Fehler, in 2100 / out 800 Tokens, "
            "1 am Deckel abgewiesen, unbezahlt"
        )
        assert c == "c: 1 bezahlte(r) Lauf/Laeufe, in 1500 / out 700 Tokens"

    def test_modul_a_steht_gesammelt_und_sagt_warum(self, bestand: pathlib.Path) -> None:
        """Runs without any anchor are collected, and the catalog says why.

        The two A runs of this stock carry no `exercise_id` — exactly like every
        A row written before migration step 5. How an A run that names its sheet
        is shown: `TestModuleACostsBelongToTheirSheet`.
        """
        text = rufe("katalog", pfad=bestand).text

        assert "Runs attached to no sheet — an A run that ended in an error" in text
        assert "rows written before migration step 5 carry no anchor" in text
        assert "  a: 2 bezahlte(r) Lauf/Laeufe, in 9000 / out 500 Tokens" in text

    def test_eine_teilaufgabe_ohne_lauf_sagt_das(self, bestand: pathlib.Path) -> None:
        zeilen = rufe("katalog", pfad=bestand).text.splitlines()
        nach_offen = zeilen[next(i for i, z in enumerate(zeilen) if "sub_offen" in z) + 1]

        assert nach_offen.strip() == "keine Laeufe"

    def test_kein_loesungstext_in_der_ausgabe(self, bestand: pathlib.Path) -> None:
        """Die Frage „was ist geloest" braucht ihn nicht — also steht er nicht da."""
        assert LOESUNGSKENNZEICHEN not in rufe("katalog", pfad=bestand).text

    def test_dieselbe_reihenfolge_wie_die_aufgabenliste(self, bestand: pathlib.Path) -> None:
        """Was Lino hier oben sieht, steht im Client ebenfalls oben."""
        with verbinde(bestand, anlegen=False) as datenbank:
            katalog = [stand.aufgabe.id for stand in baue_katalog(datenbank).aufgaben]
            liste = [eintrag.aufgabe.id for eintrag in Inhalte(datenbank).juengste_aufgaben(50)]

        assert katalog == liste == ["ex_neu", "ex_alt"]

    def test_die_grenze_begrenzt(self, bestand: pathlib.Path) -> None:
        text = rufe("katalog", "--grenze", "1", pfad=bestand).text

        assert "ex_neu" in text and "ex_alt" not in text
        assert "1 Aufgabe(n), die juengste zuerst (hoechstens 1)" in text

    def test_die_beispielaufgabe_ist_als_solche_erkennbar(
        self, datenbankpfad: pathlib.Path
    ) -> None:
        rufe("init", pfad=datenbankpfad)
        rufe("beispielaufgabe", pfad=datenbankpfad)

        text = rufe("katalog", pfad=datenbankpfad).text

        zeile = next(z for z in text.splitlines() if z.startswith("ex_beispiel"))
        assert zeile.endswith("[Beispieldaten]")
        assert "Runs attached to no sheet: none." in text

    def test_leerer_bestand(self, datenbankpfad: pathlib.Path) -> None:
        rufe("init", pfad=datenbankpfad)

        assert "Keine Aufgaben angelegt." in rufe("katalog", pfad=datenbankpfad).text


class TestDerKatalogLiestNur:
    def test_er_aendert_keine_zeile(self, bestand: pathlib.Path) -> None:
        def abzug() -> tuple[int, ...]:
            with verbinde(bestand, anlegen=False) as datenbank:
                return tuple(
                    int(datenbank.eine_zeile(f"SELECT COUNT(*) AS n FROM {t}")["n"])  # type: ignore[index]  # noqa: S608
                    for t in ("exercises", "subexercises", "solutions", "runs", "config")
                )

        vorher = abzug()
        rufe("katalog", pfad=bestand)

        assert abzug() == vorher
        with verbinde(bestand, anlegen=False) as datenbank:
            assert Transkripte(datenbank).anzahl() == 6

    def test_eine_grenze_unter_eins_ist_ein_bedienfehler(self, bestand: pathlib.Path) -> None:
        ausgabe = Ausgabe()

        code = main(["--pfad", str(bestand), "katalog", "--grenze", "0"], schreiben=ausgabe)

        assert code == EXIT_BEDIENFEHLER
        assert "--grenze muss mindestens 1 sein" in ausgabe.text


class TestModuleACostsBelongToTheirSheet:
    """Task 38: a run that names its sheet stands under it, not among the collected runs."""

    def test_the_vision_run_stands_under_the_sheet_it_created(
        self, bestand: pathlib.Path
    ) -> None:
        from app.core.ids import RandomIdFactory

        with verbinde(bestand, anlegen=False) as datenbank:
            lauf(
                datenbank,
                RandomIdFactory(),
                modul="a",
                teilaufgabe=None,
                ein=7000,
                aus=400,
                sheet="ex_neu",
            )

        zeilen = rufe("katalog", pfad=bestand).text.splitlines()
        neu = next(i for i, zeile in enumerate(zeilen) if zeile.startswith("ex_neu"))
        alt = next(i for i, zeile in enumerate(zeilen) if zeile.startswith("ex_alt"))

        assert zeilen[neu + 1] == "  sheet  a: 1 bezahlte(r) Lauf/Laeufe, in 7000 / out 400 Tokens"
        # The B and C runs of `ex_alt` name that sheet as well — through their
        # subexercise — and are counted there only, not a second time here.
        assert zeilen[alt + 1] == "  sheet  no run attached to the sheet itself"
        start = next(
            i for i, zeile in enumerate(zeilen) if zeile.startswith("Runs attached to no sheet")
        )
        collected = zeilen[start + 1 :]
        assert [zeile for zeile in collected if zeile.strip()] == [
            "  a: 2 bezahlte(r) Lauf/Laeufe, in 9000 / out 500 Tokens"
        ]

    def test_a_run_whose_subexercise_was_deleted_stays_with_its_sheet(
        self, bestand: pathlib.Path
    ) -> None:
        """The second anchor at work: the cost stays with the sheet instead of vanishing."""
        with verbinde(bestand, anlegen=False) as datenbank:
            datenbank.ausfuehren("DELETE FROM subexercises WHERE id = 'sub_geloest'")

        zeilen = rufe("katalog", pfad=bestand).text.splitlines()
        alt = next(i for i, zeile in enumerate(zeilen) if zeile.startswith("ex_alt"))

        assert zeilen[alt + 1 : alt + 3] == [
            "  sheet  b: 2 bezahlte(r) Lauf/Laeufe, davon 1 mit Fehler, in 2100 / out 800 "
            "Tokens, 1 am Deckel abgewiesen, unbezahlt",
            "  sheet  c: 1 bezahlte(r) Lauf/Laeufe, in 1500 / out 700 Tokens",
        ]
        start = next(
            i for i, zeile in enumerate(zeilen) if zeile.startswith("Runs attached to no sheet")
        )
        collected = zeilen[start + 1 :]
        assert [zeile for zeile in collected if zeile.strip()] == [
            "  a: 2 bezahlte(r) Lauf/Laeufe, in 9000 / out 500 Tokens"
        ]
