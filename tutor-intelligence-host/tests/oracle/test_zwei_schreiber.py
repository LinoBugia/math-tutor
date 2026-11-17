"""**Zwei Schreiber auf derselben Teilaufgabe** (Auftrag 30 §3, Gegenprobe §8.2).

Auftrag 29 hat die Gleichzeitigkeit **innerhalb** von Modul B geloest: Zwei
Erstanfragen ergeben einen Lauf und eine Loesung. Auftrag 30 bringt einen
**zweiten** Schreiber an dieselbe Teilaufgabe — und damit drei Faelle, die es
vorher nicht gab:

| # | Fall | Wo |
|---|---|---|
| 1 | C schreibt, waehrend B loest | `TestCSchreibtWaehrendBLoest` |
| 2 | C schreibt, waehrend ein `get-solution` wartet | dieselbe Klasse, zweite Zusicherung |
| 3 | Zwei Rueckfragen gleichzeitig | `TestZweiRueckfragenGleichzeitig` |

**Verlangt ist keine Bauform, sondern die Eigenschaft** (§3):

1. `version` und `sol_counter` bleiben widerspruchsfrei;
2. die juengste Fassung ist eindeutig bestimmt;
3. keine Fassung, die geschrieben wurde, geht verloren.

## Was Auftrag 30a §3 daran geaendert hat — die vierte Eigenschaft

Die drei oben sind erhalten geblieben; eine vierte ist dazugekommen, und sie
kippt den Ausgang von Fall 1:

> **Eine Fassung wird nicht die geltende, wenn nach dem Beginn ihres Laufs
> bereits eine andere Fassung derselben Teilaufgabe geschrieben wurde.**

Der Grund steht in `HOST-REVIEW-30.md` B-2: Eine Revision entsteht, **weil** die
Referenz falsch war. Ein Solve, der vor ihr begann, kennt den Einwand nicht und
hat dieselbe Chance, denselben Fehler noch einmal zu machen — er schriebe die
Korrektur zu. „Die juengste Fassung gilt" bleibt richtig; **juengste heisst ab
jetzt zuletzt begonnen, nicht zuletzt geschrieben.**

Die Regel spricht ueber **Laeufe** und nicht ueber Module: Auch eine Rueckfrage,
deren Lauf vor einem Solve begann, ueberschreibt ihn nicht. Sie haengt an
`Inhalte.schreibe_loesung(erwarteter_stand=...)` und damit an derselben
Transaktion wie der Zaehler.

**Der verworfene Lauf ist bezahlt und bleibt sichtbar:** seine `runs`-Zeile
traegt Kosten wie jede andere und dazu den Grund (`VERWORFEN_UEBERHOLT`).
Verwerfen heisst nicht geltend werden, nicht nie stattgefunden haben.

## Wo die Eigenschaft haengt — und warum sie nicht bei Modul C haengt

An `Inhalte.schreibe_loesung()`: `sol_counter` lesen, Zeile schreiben, Zaehler
zurueckschreiben, **eine** SQLite-Transaktion, **kein `await` dazwischen**. Zwei
nebenlaeufige Schreiber koennen darin nicht verschraenken, weil die Event-Loop
nur an Await-Punkten wechselt; ueber Prozessgrenzen haelt dieselbe Transaktion
samt `UNIQUE (subexercise_id, version)`.

Was Modul C dafuer tut, ist eine **Unterlassung**: Es rechnet die Fassungsnummer
nicht selbst aus. `TestDieNaiveBauformZerbricht` zeigt, was der naheliegende Bau
angerichtet haette — die geltende Fassung vor dem Providerlauf lesen und danach
`version + 1` schreiben. Dieser Test ist die eigentliche Aussage der Datei: Ohne
ihn bewiesen die drei Faelle nur, dass heute nichts passiert, und nicht, dass
etwas passieren **koennte**.

## Warum Fall 1 und 2 ueberhaupt konstruiert werden muessen

**In einem einzigen Prozess koennen sie heute nicht entstehen.** Modul B startet
einen Solve nur, wenn **keine** Loesung vorliegt; Modul C laeuft nur, wenn
**eine** vorliegt. Ein B-Lauf und ein C-Schreibvorgang schliessen sich damit
gegenseitig aus, solange nur dieser eine Prozess schreibt.

Das ist eine Aussage ueber die heutige Aufrufreihenfolge und **keine ueber die
Datenbank**. Mit Auftrag 31 wird der Host oeffentlich erreichbar; ein zweiter
Worker auf derselben SQLite-Datei ist dann eine Betriebsentscheidung und kein
Umbau. Deshalb wird die Lage hier ausdruecklich hergestellt: Eine Fassung
entsteht, waehrend ein B-Lauf schon unterwegs ist — genau das, was ein zweiter
Prozess erzeugen wuerde. Ein Test, der die Eigenschaft nur dort prueft, wo sie
ohnehin nicht verletzt werden kann, prueft nichts.
"""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import UTC, datetime
from typing import Any

import pytest

from app.core.ids import RandomIdFactory
from app.oracle.provider import (
    OracleProviderRequest,
    OracleProviderResult,
    ProviderUsage,
)
from app.oracle.rueckfrage import Reconsultanfrage, Reconsultstand
from app.oracle.rueckfrage.service import VERWORFEN_UEBERHOLT
from app.oracle.solver import Loesungsstand
from app.storage.datenbank import Datenbank
from app.storage.inhalte import FassungUeberholtError, Inhalte
from app.storage.transkript import REGISTER, Transkripte, oeffne_schreiber
from tests.oracle import builders
from tests.oracle.builders import ScriptedProvider
from tests.oracle.conftest import make_loesungsmodul, make_rueckfragemodul


class HaltenderProvider:
    """Ein Provider, der erst antwortet, wenn der Test ihn laesst.

    Das Werkzeug fuer alles, was mit **Reihenfolge** zu tun hat. Ein Test, der
    stattdessen auf die Maschinengeschwindigkeit hofft, prueft nichts: Er waere
    an einem langsamen Tag rot und an einem schnellen gruen, ohne dass sich am
    Code etwas geaendert haette.
    """

    def __init__(self, nutzlast: dict[str, Any]) -> None:
        self._nutzlast = nutzlast
        self.freigabe = asyncio.Event()
        self.angefangen = asyncio.Event()
        self.calls: list[OracleProviderRequest] = []

    @property
    def provider(self) -> str:
        return "fake-provider"

    @property
    def model(self) -> str:
        return "fake-model-1"

    @property
    def available(self) -> bool:
        return True

    async def complete(self, request: OracleProviderRequest) -> OracleProviderResult:
        self.calls.append(request)
        self.angefangen.set()
        await self.freigabe.wait()
        return OracleProviderResult(
            payload=self._nutzlast,
            provider=self.provider,
            model=self.model,
            latency_ms=1.0,
            usage=ProviderUsage(input_tokens=10, output_tokens=20),
        )


def anfrage(subexercise_id: str) -> Reconsultanfrage:
    return Reconsultanfrage.model_validate(
        builders.rueckfrage_request_payload(subexerciseId=subexercise_id)
    )


def revision(final_answer: str) -> dict[str, Any]:
    """Eine C-Ausgabe, die die Loesung **wirklich** aendert."""
    return builders.rueckfrage_output(
        revised_solution=builders.solution(final_answer=final_answer)
    )


def _modul_c(datenbank: Datenbank, final_answer: str) -> Any:
    """Ein Modul C, das die Loesung aendert — mit **eigener** Kennungsfabrik.

    `RandomIdFactory` und nicht die fortlaufende aus den uebrigen Tests: Zwei
    unabhaengige Schreiber sind zwei unabhaengige Kennungsraeume, und zwei
    Zaehler, die beide bei eins beginnen, wuerden hier eine Kollision erzeugen,
    die es im Betrieb nicht gibt. Genau die soll dieser Test **nicht** messen.
    """
    return make_rueckfragemodul(
        ScriptedProvider(revision(final_answer)),
        datenbank,
        id_factory=RandomIdFactory(),  # type: ignore[arg-type]
    )


def zustand(datenbank: Datenbank, teilaufgabe_id: str) -> tuple[list[int], int, str]:
    """Die drei Zahlen, um die es geht: Fassungen, Zaehler, juengste Kennung."""
    inhalte = Inhalte(datenbank)
    zeilen = inhalte.loesungen(teilaufgabe_id)
    teil = inhalte.teilaufgabe(teilaufgabe_id)
    juengste = inhalte.juengste_loesung(teilaufgabe_id)
    assert teil is not None and juengste is not None
    return [zeile.version for zeile in zeilen], teil.sol_counter, juengste.id


def widerspruchsfrei(datenbank: Datenbank, teilaufgabe_id: str, erwartet: int) -> None:
    """Die drei Zusicherungen aus §3 in einer Zeile — fuer jeden der drei Faelle.

    Als gemeinsamer Helfer und nicht dreimal ausgeschrieben: Die Eigenschaft ist
    **eine**, und drei Fassungen davon koennten auseinanderlaufen.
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


# --- Fall 1 und 2: C schreibt, waehrend B loest ----------------------------------


class TestCSchreibtWaehrendBLoest:
    """Ein Solve ist unterwegs, eine Rueckfrage schreibt dazwischen.

    Der Aufbau stellt die Lage her, die im Betrieb ein zweiter Worker erzeugt
    (Modulkopf): Modul B beginnt zu loesen, waehrend noch keine Loesung
    vorliegt; danach entsteht eine, und Modul C revidiert sie — der B-Lauf ist
    zu diesem Zeitpunkt immer noch unterwegs.
    """

    @pytest.fixture
    def teilaufgabe(self, eingerichtete_datenbank: Datenbank) -> Any:
        return builders.lege_teilaufgabe_an(eingerichtete_datenbank)

    async def test_der_ueberholte_solve_wird_nicht_die_geltende_fassung(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """**Fall 1, nach Auftrag 30a §3.**

        Bis dahin standen hier drei Fassungen, und die dritte — der Solve, der
        **vor** der Revision begann — war die geltende. Genau das ist der Befund
        B-2 des Reviews: Die Revision entstand, weil die Referenz falsch war,
        und lag danach unter einem Lauf, der ihren Einwand nicht kannte.

        Jetzt sind es zwei Fassungen. Der Solve ist nicht verschwunden — sein
        Lauf steht mit Kosten und Grund in `runs` (siehe
        `TestDerVerworfeneLaufBleibtSichtbar`) —, aber er gilt nicht.
        """
        langsam = HaltenderProvider(builders.solver_output(final_answer="$x = B$"))
        modul_b = make_loesungsmodul(
            langsam,  # type: ignore[arg-type]
            eingerichtete_datenbank,
            id_factory=RandomIdFactory(),  # type: ignore[arg-type]
        )
        modul_c = _modul_c(eingerichtete_datenbank, "$x = C$")

        wartender = asyncio.create_task(modul_b.hole(teilaufgabe.id))
        await asyncio.wait_for(langsam.angefangen.wait(), timeout=2)

        # Die Fassung, auf der Modul C ueberhaupt arbeiten kann. Im Betrieb
        # stammt sie aus einem anderen Prozess; hier wird sie hingeschrieben.
        builders.lege_loesung_an(eingerichtete_datenbank, teilaufgabe_id=teilaufgabe.id)

        antwort_c = await modul_c.beantworte(anfrage(teilaufgabe.id))
        assert antwort_c.status is Reconsultstand.ANSWERED
        assert antwort_c.solution_update is not None

        langsam.freigabe.set()
        antwort_b = await asyncio.wait_for(wartender, timeout=2)

        assert antwort_b.status is Loesungsstand.READY
        widerspruchsfrei(eingerichtete_datenbank, teilaufgabe.id, erwartet=2)

        # Die Revision gilt, und sie gilt auch fuer den, dessen Lauf verworfen
        # wurde: Er bekommt die geltende Fassung statt seiner eigenen.
        juengste = Inhalte(eingerichtete_datenbank).juengste_loesung(teilaufgabe.id)
        assert juengste is not None
        assert juengste.origin == "reconsult"
        assert "$x = C$" in juengste.solution_md
        assert antwort_b.solution_md == juengste.solution_md

    async def test_jede_geschriebene_fassung_ist_noch_lesbar(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Zusicherung (3) am Inhalt und nicht nur an der Anzahl.

        Zeilen zu zaehlen bewiese nicht, dass es **diese** sind: Eine Fassung,
        die eine andere ueberschrieben haette, ergaebe dieselbe Anzahl.

        **Was hier nicht steht, ist die Aussage:** `$x = B$` fehlt. Der Solve
        war zuerst unterwegs und ist zuletzt fertig geworden — nach Auftrag 30a
        §3 wird er damit nicht die geltende Fassung, und weil `solutions` nur
        geltende Fassungen fuehrt, wird er gar nicht erst geschrieben.
        """
        langsam = HaltenderProvider(builders.solver_output(final_answer="$x = B$"))
        modul_b = make_loesungsmodul(
            langsam,  # type: ignore[arg-type]
            eingerichtete_datenbank,
            id_factory=RandomIdFactory(),  # type: ignore[arg-type]
        )
        modul_c = _modul_c(eingerichtete_datenbank, "$x = C$")

        wartender = asyncio.create_task(modul_b.hole(teilaufgabe.id))
        await asyncio.wait_for(langsam.angefangen.wait(), timeout=2)
        builders.lege_loesung_an(
            eingerichtete_datenbank,
            teilaufgabe_id=teilaufgabe.id,
            solution_md="## Final answer\n\n$x = A$\n",
        )
        await modul_c.beantworte(anfrage(teilaufgabe.id))
        langsam.freigabe.set()
        await asyncio.wait_for(wartender, timeout=2)

        zeilen = Inhalte(eingerichtete_datenbank).loesungen(teilaufgabe.id)
        assert [zeile.version for zeile in zeilen] == [1, 2]
        assert "$x = A$" in zeilen[0].solution_md
        assert "$x = C$" in zeilen[1].solution_md
        assert [zeile.origin for zeile in zeilen] == ["solver", "reconsult"]
        assert not any("$x = B$" in zeile.solution_md for zeile in zeilen)

    async def test_der_wartende_bekommt_die_geltende_fassung_und_nicht_seine_eigene(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """**Fall 2 — und die Antwort hat sich mit Auftrag 30a §3 geaendert.**

        Bis dahin bekam der Wartende **seine** Fassung, und sie war ab da die
        geltende. Der Bericht zu 30 hat das begruendet: Die andere Fassung
        stammt aus einer Rueckfrage desselben Agenten, der ihren Wortlaut schon
        hat. Der Review hat gezeigt, was der Satz verschweigt — die Revision
        galt danach **nicht mehr** (B-2).

        Jetzt wird der ueberholte Solve verworfen, und der Wartende bekommt
        stattdessen die Fassung, die gilt. Das ist ausdruecklich **kein**
        Rueckschritt gegenueber Auftrag 29: Er bekommt weiterhin eine Loesung,
        innerhalb desselben Fensters, ohne zweiten Lauf — nur eben die richtige.

        Geprueft wird beides: dass die Antwort in der Datenbank steht und dass
        sie die juengste ist. Nach dem Umbau faellt das nicht mehr zufaellig
        zusammen, sondern weil die Antwort **aus** der geltenden Zeile kommt.
        """
        langsam = HaltenderProvider(builders.solver_output(final_answer="$x = B$"))
        modul_b = make_loesungsmodul(
            langsam,  # type: ignore[arg-type]
            eingerichtete_datenbank,
            id_factory=RandomIdFactory(),  # type: ignore[arg-type]
        )
        modul_c = _modul_c(eingerichtete_datenbank, "$x = C$")

        wartender = asyncio.create_task(modul_b.hole(teilaufgabe.id))
        await asyncio.wait_for(langsam.angefangen.wait(), timeout=2)
        builders.lege_loesung_an(eingerichtete_datenbank, teilaufgabe_id=teilaufgabe.id)
        await modul_c.beantworte(anfrage(teilaufgabe.id))
        langsam.freigabe.set()
        antwort_b = await asyncio.wait_for(wartender, timeout=2)

        inhalte = Inhalte(eingerichtete_datenbank)
        gespeichert = {zeile.solution_md for zeile in inhalte.loesungen(teilaufgabe.id)}
        juengste = inhalte.juengste_loesung(teilaufgabe.id)

        assert antwort_b.solution_md in gespeichert
        assert juengste is not None
        assert antwort_b.solution_md == juengste.solution_md
        # Und ausdruecklich: **nicht** die Fassung des eigenen Laufs.
        assert "$x = B$" not in antwort_b.solution_md
        assert juengste.origin == "reconsult"

    async def test_get_solution_liefert_danach_die_juengste_ohne_invalidierung(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """**Kriterium 3, zweiter Halbsatz.** Nichts muss invalidiert werden.

        Der naechste Abruf liest die Datenbank, nicht einen Zwischenspeicher —
        und bekommt deshalb ohne jedes Zutun die juengste Fassung.
        """
        langsam = HaltenderProvider(builders.solver_output(final_answer="$x = B$"))
        modul_b = make_loesungsmodul(
            langsam,  # type: ignore[arg-type]
            eingerichtete_datenbank,
            id_factory=RandomIdFactory(),  # type: ignore[arg-type]
        )
        modul_c = _modul_c(eingerichtete_datenbank, "$x = C$")

        wartender = asyncio.create_task(modul_b.hole(teilaufgabe.id))
        await asyncio.wait_for(langsam.angefangen.wait(), timeout=2)
        builders.lege_loesung_an(eingerichtete_datenbank, teilaufgabe_id=teilaufgabe.id)
        await modul_c.beantworte(anfrage(teilaufgabe.id))
        langsam.freigabe.set()
        await asyncio.wait_for(wartender, timeout=2)

        erneut = await modul_b.hole(teilaufgabe.id)

        juengste = Inhalte(eingerichtete_datenbank).juengste_loesung(teilaufgabe.id)
        assert juengste is not None
        assert erneut.status is Loesungsstand.READY
        assert erneut.solution_md == juengste.solution_md
        # Kein zweiter Lauf: Der Bestand vor dem Lauf ist die Stelle, an der die
        # zweite Frage nichts kostet (Auftrag 29 §3).
        assert len(langsam.calls) == 1


# --- Fall 3: zwei Rueckfragen gleichzeitig ---------------------------------------


class TestZweiRueckfragenGleichzeitig:
    @pytest.fixture
    def teilaufgabe(self, eingerichtete_datenbank: Datenbank) -> Any:
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        builders.lege_loesung_an(eingerichtete_datenbank, teilaufgabe_id=teil.id)
        return teil

    async def test_zwei_revisionen_ergeben_zwei_fassungen_und_keine_verloren(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """**Fall 3.** Zwei neue Fassungen, nicht eine — und nicht dieselbe Nummer.

        Ausdruecklich **zwei**: Es gibt hier nichts zusammenzufassen. Zwei
        Rueckfragen sind zwei verschiedene Fragen, und jede Antwort darauf ist
        eine eigene Aussage ueber die Loesung. Die Zusammenfassung zweier
        gleichzeitiger Erstanfragen bei Modul B ist ein anderer Sachverhalt: Dort
        ist die Frage dieselbe.
        """
        modul_1 = _modul_c(eingerichtete_datenbank, "$x = C1$")
        modul_2 = _modul_c(eingerichtete_datenbank, "$x = C2$")

        antworten = await asyncio.gather(
            modul_1.beantworte(anfrage(teilaufgabe.id)),
            modul_2.beantworte(anfrage(teilaufgabe.id)),
        )

        assert all(antwort.solution_update for antwort in antworten)
        widerspruchsfrei(eingerichtete_datenbank, teilaufgabe.id, erwartet=3)

        texte = {
            zeile.solution_md
            for zeile in Inhalte(eingerichtete_datenbank).loesungen(teilaufgabe.id)
        }
        assert any("$x = C1$" in text for text in texte)
        assert any("$x = C2$" in text for text in texte)

    async def test_zehn_gleichzeitige_revisionen_vergeben_zehn_nummern(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Die Eigenschaft haelt auch unter Last, nicht nur bei zweien.

        Zehn ist nicht mehr die Lage, die ein Gespraech erzeugt — aber genau
        deshalb: Zwei Aufrufe koennen zufaellig hintereinander laufen, zehn nicht
        alle.
        """
        module = [
            _modul_c(eingerichtete_datenbank, f"$x = C{nummer}$") for nummer in range(10)
        ]

        await asyncio.gather(
            *(modul.beantworte(anfrage(teilaufgabe.id)) for modul in module)
        )

        widerspruchsfrei(eingerichtete_datenbank, teilaufgabe.id, erwartet=11)

    async def test_eine_antwort_ohne_aenderung_dazwischen_schreibt_nichts(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Der gemischte Fall: Wer nichts aendert, verbraucht auch keine Nummer."""
        schreibend = _modul_c(eingerichtete_datenbank, "$x = C$")
        stumm = make_rueckfragemodul(
            ScriptedProvider(builders.rueckfrage_output()),
            eingerichtete_datenbank,
            id_factory=RandomIdFactory(),  # type: ignore[arg-type]
        )

        await asyncio.gather(
            schreibend.beantworte(anfrage(teilaufgabe.id)),
            stumm.beantworte(anfrage(teilaufgabe.id)),
        )

        widerspruchsfrei(eingerichtete_datenbank, teilaufgabe.id, erwartet=2)


# --- Warum die Eigenschaft nicht zufaellig ist -----------------------------------


class TestDieNaiveBauformZerbricht:
    """**Die eigentliche Aussage dieser Datei.**

    Die drei Faelle oben sind gruen. Das koennte zwei Gruende haben: Die Bauform
    haelt — oder die Lage kann in diesem Test gar nicht entstehen. Diese Klasse
    entscheidet das, indem sie die **naheliegende Alternative** hinschreibt und
    zeigt, dass sie zerbricht.

    Die Alternative ist der Bau, den Modul C nicht hat: die geltende Fassung
    lesen, den Providerlauf abwarten, danach `version + 1` schreiben. Zwischen
    Lesen und Schreiben liegt dann ein `await` von bis zu 75 s — und zwei
    gleichzeitige Rueckfragen vergeben dieselbe Nummer.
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
                origin="reconsult",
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


# --- Der verworfene Lauf: sichtbar, symmetrisch, widerspruchsfrei ----------------


class TestDerVerworfeneLaufBleibtSichtbar:
    """**Verwerfen heisst nicht geltend werden, nicht nie stattgefunden haben.**

    Auftrag 30a §3 nennt das als Bedingung: Kein bezahlter Lauf verschwindet
    spurlos. Ohne diese Klasse waere die neue Regel eine Ersparnis, die niemand
    mehr sieht — und die Frage „wie oft passiert das eigentlich" waere im Betrieb
    nicht beantwortbar.

    Die Zeile entsteht, wenn der **Providerlauf** fertig ist; ob seine Fassung
    gilt, entscheidet sich danach. Deshalb ein Nachtrag an derselben Zeile und
    keine zweite: Jede `runs`-Zeile ist fuer den Kostendeckel ein bezahlter Lauf
    (`Laufzaehler`), und eine zweite zaehlte denselben Lauf doppelt.
    """

    @pytest.fixture
    def teilaufgabe(self, eingerichtete_datenbank: Datenbank) -> Any:
        return builders.lege_teilaufgabe_an(eingerichtete_datenbank)

    @staticmethod
    async def _ueberholter_solve(datenbank: Datenbank, teilaufgabe: Any) -> Any:
        """Fall 1 in einer Zeile: Ein Solve laeuft, eine Revision ueberholt ihn."""
        langsam = HaltenderProvider(builders.solver_output(final_answer="$x = B$"))
        modul_b = make_loesungsmodul(
            langsam,  # type: ignore[arg-type]
            datenbank,
            id_factory=RandomIdFactory(),  # type: ignore[arg-type]
        )
        modul_c = _modul_c(datenbank, "$x = C$")

        wartender = asyncio.create_task(modul_b.hole(teilaufgabe.id))
        await asyncio.wait_for(langsam.angefangen.wait(), timeout=2)
        builders.lege_loesung_an(datenbank, teilaufgabe_id=teilaufgabe.id)
        await modul_c.beantworte(anfrage(teilaufgabe.id))
        langsam.freigabe.set()
        return await asyncio.wait_for(wartender, timeout=2)

    async def test_der_verworfene_lauf_steht_mit_kosten_und_grund_in_runs(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any, uhr: Any
    ) -> None:
        """Kosten **und** Grund — beides, sonst ist die Zeile nicht auswertbar."""
        schreiber = oeffne_schreiber(
            eingerichtete_datenbank, ids=RandomIdFactory(), clock=uhr
        )
        REGISTER.setze(schreiber)
        try:
            await self._ueberholter_solve(eingerichtete_datenbank, teilaufgabe)
        finally:
            REGISTER.loesche()

        laeufe = Transkripte(eingerichtete_datenbank).letzte(20)
        b_laeufe = [lauf for lauf in laeufe if lauf.module == "b"]

        assert len(b_laeufe) == 1, [lauf.module for lauf in laeufe]
        verworfen = b_laeufe[0]
        # Kosten: die Zeile ist die eines gelaufenen, bezahlten Versuchs.
        assert verworfen.usage == {"input_tokens": 10, "output_tokens": 20}
        assert verworfen.parsed_ok is True
        # Grund: nachgetragen, nachdem der Schreibversuch abgewiesen wurde.
        assert VERWORFEN_UEBERHOLT in verworfen.notes
        # Und **kein** `error`: Der Lauf ist nicht gescheitert. Stuende hier ein
        # Fehler, zaehlte der Kostendeckel ihn moeglicherweise nicht mehr mit.
        assert verworfen.error is None

    async def test_der_nachtrag_ueberschreibt_die_beobachtungen_des_laufs_nicht(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any, uhr: Any
    ) -> None:
        """Angehaengt, nicht ersetzt.

        Die Ausgabepruefung schreibt waehrend des Laufs in dieselbe Spalte
        (Auftrag 28 §5.1). Ein Nachtrag, der sie ueberschriebe, loeschte
        ausgerechnet an einem verworfenen Lauf die Angabe, was das Modell
        geliefert hatte.
        """
        schreiber = oeffne_schreiber(
            eingerichtete_datenbank, ids=RandomIdFactory(), clock=uhr
        )
        REGISTER.setze(schreiber)
        try:
            langsam = HaltenderProvider(
                builders.solver_output(final_answer="$x = B$", symbol_classes=["gibt-es-nicht"])
            )
            modul_b = make_loesungsmodul(
                langsam,  # type: ignore[arg-type]
                eingerichtete_datenbank,
                id_factory=RandomIdFactory(),  # type: ignore[arg-type]
            )
            modul_c = _modul_c(eingerichtete_datenbank, "$x = C$")
            wartender = asyncio.create_task(modul_b.hole(teilaufgabe.id))
            await asyncio.wait_for(langsam.angefangen.wait(), timeout=2)
            builders.lege_loesung_an(eingerichtete_datenbank, teilaufgabe_id=teilaufgabe.id)
            await modul_c.beantworte(anfrage(teilaufgabe.id))
            langsam.freigabe.set()
            await asyncio.wait_for(wartender, timeout=2)
        finally:
            REGISTER.loesche()

        b_lauf = next(
            lauf for lauf in Transkripte(eingerichtete_datenbank).letzte(20) if lauf.module == "b"
        )

        assert any("gibt-es-nicht" in notiz for notiz in b_lauf.notes), b_lauf.notes
        assert VERWORFEN_UEBERHOLT in b_lauf.notes

    async def test_ohne_transkriptschreiber_laeuft_alles_unveraendert_weiter(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Ein Host ohne Transkripte verwirft genauso — er schreibt nur nichts auf.

        Ohne diese Zeile haenge die neue Regel an einer Betriebsentscheidung:
        `transkripte: aus` machte aus einem Verwurf eine Ausnahme.
        """
        antwort_b = await self._ueberholter_solve(eingerichtete_datenbank, teilaufgabe)

        assert antwort_b.status is Loesungsstand.READY
        widerspruchsfrei(eingerichtete_datenbank, teilaufgabe.id, erwartet=2)

    async def test_die_regel_gilt_auch_in_der_anderen_richtung(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """**Symmetrie.** Sie spricht ueber Laeufe, nicht ueber Module.

        Hier ist es die **Rueckfrage**, deren Lauf zuerst begann und zuletzt
        fertig wird; dazwischen schreibt ein anderer. Sie wird genauso verworfen
        — und der Agent bekommt seine Antwort trotzdem, nur ohne
        `solutionUpdate`.

        Ohne diesen Test waere die Regel eine Aussage ueber Modul B, und die
        naechste Erweiterung koennte sie dort einbauen, wo sie zufaellig gerade
        passt.
        """
        builders.lege_loesung_an(
            eingerichtete_datenbank,
            teilaufgabe_id=teilaufgabe.id,
            solution_md="## Final answer\n\n$x = A$\n",
        )
        langsam = HaltenderProvider(
            builders.rueckfrage_output(revised_solution=builders.solution(final_answer="$x = C$"))
        )
        modul_c = make_rueckfragemodul(
            langsam,  # type: ignore[arg-type]
            eingerichtete_datenbank,
            id_factory=RandomIdFactory(),  # type: ignore[arg-type]
        )

        laufende_rueckfrage = asyncio.create_task(modul_c.beantworte(anfrage(teilaufgabe.id)))
        await asyncio.wait_for(langsam.angefangen.wait(), timeout=2)
        # Der andere Schreiber — im Betrieb ein zweiter Prozess.
        builders.lege_loesung_an(
            eingerichtete_datenbank,
            teilaufgabe_id=teilaufgabe.id,
            loesung_id="sol_fremd",
            solution_md="## Final answer\n\n$x = D$\n",
        )
        langsam.freigabe.set()
        antwort = await asyncio.wait_for(laufende_rueckfrage, timeout=2)

        assert antwort.status is Reconsultstand.ANSWERED
        assert antwort.response
        assert antwort.solution_update is None, "die ueberholte Revision gilt nicht"
        widerspruchsfrei(eingerichtete_datenbank, teilaufgabe.id, erwartet=2)
        juengste = Inhalte(eingerichtete_datenbank).juengste_loesung(teilaufgabe.id)
        assert juengste is not None
        assert "$x = D$" in juengste.solution_md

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
            origin="reconsult",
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
                origin="reconsult",
                jetzt=datetime.now(UTC),
                erwarteter_stand=0,
            )

        assert fehler.value.erwartet == 0
        assert fehler.value.gefunden == 1
        widerspruchsfrei(eingerichtete_datenbank, teilaufgabe.id, erwartet=1)
        assert inhalte.juengste_loesung(teilaufgabe.id) is not None
