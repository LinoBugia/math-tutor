"""**Two writers on the same subexercise** — the write path of the store holds.

Until the cut of modules B and C this file built the cases in which module C
wrote while module B solved, and two follow-up questions at once. Both modules
are gone; what stays is the property they relied on, and it is a property of
`Inhalte.schreibe_loesung()`, not of a module:

1. `version` and `sol_counter` stay consistent;
2. the youngest version is determined without doubt;
3. no version that was written is lost;
4. a writer that names the state it began at (`erwarteter_stand`) is refused when
   another version came in between, and leaves nothing half written.

`TestDieNaiveBauformZerbricht` shows what the obvious other build would do —
read the version, wait, write `version + 1` — and that it breaks. Without it the
green lines below would only say that nothing happens today, not that something
**could**.
"""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import UTC, datetime
from typing import Any

import pytest

from app.storage.datenbank import Datenbank
from app.storage.inhalte import FassungUeberholtError, Inhalte
from tests.oracle import builders


def zustand(datenbank: Datenbank, teilaufgabe_id: str) -> tuple[list[int], int, str]:
    """Die drei Zahlen, um die es geht: Fassungen, Zaehler, juengste Kennung."""
    inhalte = Inhalte(datenbank)
    zeilen = inhalte.loesungen(teilaufgabe_id)
    teil = inhalte.teilaufgabe(teilaufgabe_id)
    juengste = inhalte.juengste_loesung(teilaufgabe_id)
    assert teil is not None and juengste is not None
    return [zeile.version for zeile in zeilen], teil.sol_counter, juengste.id


def widerspruchsfrei(datenbank: Datenbank, teilaufgabe_id: str, erwartet: int) -> None:
    """Die drei Zusicherungen aus §3 in einer Zeile — for every test below that
    writes.

    Als gemeinsamer Helfer und nicht mehrfach ausgeschrieben: Die Eigenschaft ist
    **eine**, und mehrere Fassungen davon koennten auseinanderlaufen.
    """
    versionen, zaehler, juengste = zustand(datenbank, teilaufgabe_id)

    # (1) Widerspruchsfrei: lueckenlos ab 1, ohne Dublette, und der Zaehler
    #     nennt genau die hoechste vergebene Nummer.
    assert versionen == list(range(1, erwartet + 1)), versionen
    assert zaehler == erwartet

    # (2) Eindeutig: `juengste_loesung()` liefert genau die Zeile mit der
    #     hoechsten Fassungsnummer — und genau eine.
    inhalte = Inhalte(datenbank)
    hoechste = [
        zeile for zeile in inhalte.loesungen(teilaufgabe_id) if zeile.version == erwartet
    ]
    assert len(hoechste) == 1
    assert hoechste[0].id == juengste

    # (3) Nichts verloren: so viele Zeilen wie Schreibvorgaenge.
    assert len(inhalte.loesungen(teilaufgabe_id)) == erwartet


class TestDieNaiveBauformZerbricht:
    """**Die eigentliche Aussage dieser Datei.**

    The built write path is green (`test_der_gebaute_weg_haelt_dieselbe_last_aus`
    and the class after this one; until modules B and C were removed, three cases
    of two modules stood above). Das koennte zwei Gruende haben: Die Bauform
    haelt — oder die Lage kann in diesem Test gar nicht entstehen. Diese Klasse
    entscheidet das, indem sie die **naheliegende Alternative** hinschreibt und
    zeigt, dass sie zerbricht.

    Die Alternative ist der Bau, den der Schreibweg nicht hat: die geltende
    Fassung lesen, auf etwas warten, danach `version + 1` schreiben. Zwischen
    Lesen und Schreiben liegt dann ein `await` — und zwei gleichzeitige
    Schreiber vergeben dieselbe Nummer.
    """

    @pytest.fixture
    def teilaufgabe(self, eingerichtete_datenbank: Datenbank) -> Any:
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        builders.lege_loesung_an(eingerichtete_datenbank, teilaufgabe_id=teil.id)
        return teil

    @staticmethod
    async def _naiv_schreiben(
        datenbank: Datenbank, teilaufgabe_id: str, loesung_id: str, text: str
    ) -> None:
        """Die verworfene Bauform, ausgeschrieben.

        Sie ist absichtlich **kein** Aufruf von `schreibe_loesung()`: Sie soll
        genau das nicht tun, was diesen Auftrag traegt.
        """
        inhalte = Inhalte(datenbank)
        vorhanden = inhalte.juengste_loesung(teilaufgabe_id)
        assert vorhanden is not None
        naechste = vorhanden.version + 1

        # Der Providerlauf. Hier ein einziger Await-Punkt statt 75 Sekunden — der
        # Unterschied ist die Dauer, nicht die Wirkung.
        await asyncio.sleep(0)

        datenbank.ausfuehren(
            "INSERT INTO solutions (id, subexercise_id, version, solution_md, "
            "solution_json, origin, created_at) VALUES (?, ?, ?, ?, NULL, ?, ?)",
            (
                loesung_id,
                teilaufgabe_id,
                naechste,
                text,
                "reconsult",
                datetime.now(UTC).isoformat(),
            ),
        )

    async def test_zwei_naive_schreiber_verlieren_eine_fassung(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Genau der Schaden, den §3 ausschliesst: eine geschriebene Fassung weg.

        `UNIQUE (subexercise_id, version)` faengt den zweiten Schreibvorgang ab —
        das ist die gute Nachricht: Es entsteht keine Dublette. Die schlechte
        ist, dass er damit **verloren** ist, und zwar der bezahlte Lauf mit.
        """
        with pytest.raises(sqlite3.IntegrityError):
            await asyncio.gather(
                self._naiv_schreiben(
                    eingerichtete_datenbank, teilaufgabe.id, "sol_n1", "eins"
                ),
                self._naiv_schreiben(
                    eingerichtete_datenbank, teilaufgabe.id, "sol_n2", "zwei"
                ),
            )

    async def test_der_gebaute_weg_haelt_dieselbe_last_aus(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Die Gegenrichtung, damit die Zeile darueber etwas ueber **uns** sagt.

        Derselbe Ablauf ueber `schreibe_loesung()`: zwei Fassungen, beide da.
        """
        inhalte = Inhalte(eingerichtete_datenbank)

        async def schreiben(loesung_id: str, text: str) -> None:
            await asyncio.sleep(0)
            inhalte.schreibe_loesung(
                loesung_id=loesung_id,
                teilaufgabe_id=teilaufgabe.id,
                solution_md=text,
                origin="curated",
                jetzt=datetime.now(UTC),
            )

        await asyncio.gather(schreiben("sol_g1", "eins"), schreiben("sol_g2", "zwei"))

        widerspruchsfrei(eingerichtete_datenbank, teilaufgabe.id, erwartet=3)

    def test_die_datenbank_haelt_die_eindeutigkeit_selbst(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Die letzte Verteidigungslinie, ausdruecklich geprueft.

        Ohne `UNIQUE (subexercise_id, version)` waere aus dem verlorenen
        Schreibvorgang oben eine **Dublette** geworden — zwei Zeilen mit
        derselben Nummer, und `juengste_loesung()` haette je nach Laune eine
        davon geliefert. Die Zusicherung „die juengste Fassung ist eindeutig
        bestimmt" haengt an dieser Zeile im Schema.
        """
        with pytest.raises(sqlite3.IntegrityError):
            eingerichtete_datenbank.ausfuehren(
                "INSERT INTO solutions (id, subexercise_id, version, solution_md, "
                "solution_json, origin, created_at) VALUES (?, ?, 1, 'x', NULL, "
                "'reconsult', '2026-09-08T12:00:00+00:00')",
                ("sol_dublette", teilaufgabe.id),
            )


class TestDerErwarteteStand:
    """The rule of order 30a at its source: the store, not a module."""

    @pytest.fixture
    def teilaufgabe(self, eingerichtete_datenbank: Datenbank) -> Any:
        return builders.lege_teilaufgabe_an(eingerichtete_datenbank)

    def test_ein_schreiber_ohne_erwarteten_stand_wird_nicht_geprueft(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Die Gegenrichtung zur Regel — sonst waere sie eine Zwangsjacke.

        Werkzeuge und Testaufbauten schreiben ohne vorangegangenen Providerlauf;
        fuer sie gibt es keinen „Stand bei Laufbeginn". `erwarteter_stand=None`
        heisst deshalb: nicht pruefen. Waere das anders, muesste jeder Aufrufer
        eine Zahl erfinden — und eine erfundene Zahl ist keine Zusicherung.
        """
        inhalte = Inhalte(eingerichtete_datenbank)
        inhalte.schreibe_loesung(
            loesung_id="sol_x1",
            teilaufgabe_id=teilaufgabe.id,
            solution_md="eins",
            origin="solver",
            jetzt=datetime.now(UTC),
        )
        inhalte.schreibe_loesung(
            loesung_id="sol_x2",
            teilaufgabe_id=teilaufgabe.id,
            solution_md="zwei",
            origin="curated",
            jetzt=datetime.now(UTC),
        )

        widerspruchsfrei(eingerichtete_datenbank, teilaufgabe.id, erwartet=2)

    def test_der_falsche_stand_wird_abgewiesen_und_nichts_bleibt_halb(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Die Regel an ihrer Quelle — und `sol_counter` bleibt, wo er war.

        Am Speicher und nicht am Modul: Hier entscheidet sie sich, hier muss sie
        auch dann halten, wenn ein spaeterer Aufrufer sie anders benutzt.
        """
        inhalte = Inhalte(eingerichtete_datenbank)
        builders.lege_loesung_an(eingerichtete_datenbank, teilaufgabe_id=teilaufgabe.id)

        with pytest.raises(FassungUeberholtError) as fehler:
            inhalte.schreibe_loesung(
                loesung_id="sol_zu_spaet",
                teilaufgabe_id=teilaufgabe.id,
                solution_md="zu spaet",
                origin="curated",
                jetzt=datetime.now(UTC),
                erwarteter_stand=0,
            )

        assert fehler.value.erwartet == 0
        assert fehler.value.gefunden == 1
        widerspruchsfrei(eingerichtete_datenbank, teilaufgabe.id, erwartet=1)
        assert inhalte.juengste_loesung(teilaufgabe.id) is not None
