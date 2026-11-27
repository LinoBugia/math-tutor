"""**Modul B** als Anwendungsfall: lazy loesen, einmal laufen, Regel Z einhalten.

Diese Datei loest `test_service_solution.py` ab. Was sie prueft, ist derselbe
Gegenstand auf dem neuen Datenmodell — mit einem Unterschied, der zwei neue
Klassen hier unten kostet: **Der Solve wird nicht mehr angestossen, er entsteht
aus der Frage.** Damit ist Gleichzeitigkeit kein Randfall mehr, sondern der
Normalfall, sobald zwei Fragen dieselbe Teilaufgabe treffen.

Der Provider ist in jedem Fall skriptgesteuert: **$0**, und die gesamte
Fachlogik ist trotzdem gedeckt.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import pytest

from app.core.errors import ErrorCode, HostError
from app.core.rate_limit import Gleichzeitigkeit
from app.oracle.provider import (
    OracleProviderError,
    OracleProviderRequest,
    OracleProviderResult,
    ProviderErrorCode,
    ProviderUsage,
)
from app.oracle.solver import Loesungsstand
from app.oracle.solver.contracts import MAX_LOESUNG_MARKDOWN
from app.server import SOLVE_TASK_PREFIX
from app.storage.datenbank import Datenbank
from app.storage.inhalte import MAX_AMBIGUITY, Inhalte
from app.storage.transkript import REGISTER, Laufzaehler, oeffne_schreiber
from tests.oracle import builders
from tests.oracle.builders import ScriptedProvider
from tests.oracle.conftest import make_loesungsmodul


class LangsamerProvider:
    """Ein Provider, der erst antwortet, wenn der Test ihn laesst.

    Er ist das Werkzeug fuer alles, was mit **Zeit** zu tun hat: Regel Z, die
    Gleichzeitigkeit, der Shutdown. Ein Test, der stattdessen echte Sekunden
    abwartete, waere langsam und trotzdem ungenau — und einer, der auf die
    Maschinengeschwindigkeit hofft, prueft nichts.
    """

    def __init__(self, nutzlast: dict[str, Any] | None = None) -> None:
        self._nutzlast = nutzlast if nutzlast is not None else builders.solver_output()
        #: Der Test setzt es, wenn der Lauf enden soll.
        self.freigabe = asyncio.Event()
        #: Wird gesetzt, sobald der erste Lauf wirklich begonnen hat.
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

    @property
    def call_count(self) -> int:
        return len(self.calls)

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


def laufender_solve(subexercise_id: str) -> asyncio.Task[Any]:
    """The background run of module B for this subexercise, while it runs.

    Found by the name the module gives its task — the name `app/server.py`
    counts at shutdown (`SOLVE_TASK_PREFIX`). Exactly one, and not done: a run
    that was cancelled together with its waiter is no longer here, and then
    this says so instead of letting the next call start a second, paid run.
    """
    laeufe = [
        task
        for task in asyncio.all_tasks()
        if task.get_name() == f"{SOLVE_TASK_PREFIX}{subexercise_id}" and not task.done()
    ]
    assert len(laeufe) == 1, (
        f"expected exactly one running solve for {subexercise_id}, found {len(laeufe)}: "
        f"the run did not outlive its waiter"
    )
    return laeufe[0]


@pytest.fixture
def teilaufgabe(eingerichtete_datenbank: Datenbank) -> Any:
    """Eine Aufgabe mit **einer** Teilaufgabe — die Ausgangslage von Modul B."""
    return builders.lege_teilaufgabe_an(eingerichtete_datenbank)


# --- Der Normalfall -------------------------------------------------------------


class TestDieErsteFrageLoest:
    async def test_die_loesung_kommt_und_steht_in_der_datenbank(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Lazy heisst: Die Frage loest aus, und danach liegt eine Zeile da."""
        provider = ScriptedProvider(builders.solver_output())
        modul = make_loesungsmodul(provider, eingerichtete_datenbank)

        antwort = await modul.hole(teilaufgabe.id)

        assert antwort.status is Loesungsstand.READY
        assert antwort.subexercise_id == teilaufgabe.id
        assert antwort.solution_md is not None
        assert "$x = 2$" in antwort.solution_md
        assert provider.call_count == 1

        gespeichert = Inhalte(eingerichtete_datenbank).juengste_loesung(teilaufgabe.id)
        assert gespeichert is not None
        assert gespeichert.solution_md == antwort.solution_md
        assert gespeichert.origin == "solver"
        assert gespeichert.version == 1

    async def test_die_struktur_liegt_daneben_und_geht_nicht_hinaus(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """`solution_json` in der Datenbank, **nicht** in der Antwort (§5)."""
        modul = make_loesungsmodul(
            ScriptedProvider(builders.solver_output()), eingerichtete_datenbank
        )

        antwort = await modul.hole(teilaufgabe.id)
        gespeichert = Inhalte(eingerichtete_datenbank).juengste_loesung(teilaufgabe.id)

        assert gespeichert is not None
        assert gespeichert.solution_json is not None
        assert "finalAnswerMarkdown" in gespeichert.solution_json
        assert "solutionJson" not in antwort.model_dump(by_alias=True)

    async def test_der_zaehler_am_subexercise_geht_mit(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """`version` und `sol_counter` in **einer** Transaktion (Kriterium 6)."""
        modul = make_loesungsmodul(
            ScriptedProvider(builders.solver_output()), eingerichtete_datenbank
        )
        await modul.hole(teilaufgabe.id)

        inhalte = Inhalte(eingerichtete_datenbank)
        nachher = inhalte.teilaufgabe(teilaufgabe.id)
        loesung = inhalte.juengste_loesung(teilaufgabe.id)

        assert nachher is not None and loesung is not None
        assert nachher.sol_counter == loesung.version == 1

    async def test_die_juengste_fassung_gilt(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Mehrere Fassungen sind vorgesehen — Modul C schreibt spaeter eine.

        Hier steht die zweite ausdruecklich in der Datenbank (so, wie Auftrag 30
        sie schreiben wird), und die Route liefert **sie**.
        """
        inhalte = Inhalte(eingerichtete_datenbank)
        modul = make_loesungsmodul(
            ScriptedProvider(builders.solver_output()), eingerichtete_datenbank
        )
        await modul.hole(teilaufgabe.id)

        from datetime import UTC, datetime

        inhalte.schreibe_loesung(
            loesung_id="sol_zweite",
            teilaufgabe_id=teilaufgabe.id,
            solution_md="# Die neuere Fassung",
            origin="reconsult",
            jetzt=datetime(2026, 9, 7, 13, 0, tzinfo=UTC),
        )

        antwort = await modul.hole(teilaufgabe.id)

        assert antwort.solution_md == "# Die neuere Fassung"
        nachher = inhalte.teilaufgabe(teilaufgabe.id)
        assert nachher is not None and nachher.sol_counter == 2

    async def test_die_symbolklassen_werden_ergaenzt_und_nicht_ersetzt(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """`FEATURE-MATH-SYMBOLS.md` §4: A schaetzt, B verfeinert."""
        teil = builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, symbol_classes=("mengenlehre",)
        )
        modul = make_loesungsmodul(
            ScriptedProvider(builders.solver_output(symbol_classes=["gleichungen-und-ungleichungen"])),
            eingerichtete_datenbank,
        )

        await modul.hole(teil.id)

        nachher = Inhalte(eingerichtete_datenbank).teilaufgabe(teil.id)
        assert nachher is not None
        assert nachher.symbol_classes == ("mengenlehre", "gleichungen-und-ungleichungen")

    async def test_eine_erfundene_klasse_wird_verworfen_und_vermerkt(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Kein Fehler, kein Durchreichen — dieselbe Behandlung wie bei Modul A."""
        modul = make_loesungsmodul(
            ScriptedProvider(
                builders.solver_output(symbol_classes=["gibt-es-nicht", "mengenlehre"])
            ),
            eingerichtete_datenbank,
        )

        await modul.hole(teilaufgabe.id)

        nachher = Inhalte(eingerichtete_datenbank).teilaufgabe(teilaufgabe.id)
        assert nachher is not None
        assert "gibt-es-nicht" not in nachher.symbol_classes
        assert "mengenlehre" in nachher.symbol_classes


# --- Gegenprobe §11.1: Der zweite Aufruf kostet nichts ---------------------------


class TestDerZweiteAufrufKostetNichts:
    """Kriterium 2, nachgewiesen ueber die **Zahl der Laeufe**, nicht ueber die Zeit."""

    async def test_zwei_anfragen_nacheinander_ergeben_einen_lauf(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        provider = ScriptedProvider(builders.solver_output())
        modul = make_loesungsmodul(provider, eingerichtete_datenbank)

        erste = await modul.hole(teilaufgabe.id)
        zweite = await modul.hole(teilaufgabe.id)

        assert provider.call_count == 1
        assert erste.solution_md == zweite.solution_md
        assert len(Inhalte(eingerichtete_datenbank).loesungen(teilaufgabe.id)) == 1

    async def test_auch_ueber_einen_prozessneustart_hinweg(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Der Bestand steht in der **Datenbank**, nicht im Prozess.

        Ein zweites Modul auf derselben Datei ist die naechstliegende Form eines
        Neustarts — und es darf ebenfalls keinen Lauf ausloesen. Waere der
        Vorhanden-Zweig ein Zwischenspeicher im Prozess, kostete jeder Neustart
        eine neue Loesung.
        """
        erster = ScriptedProvider(builders.solver_output())
        await make_loesungsmodul(erster, eingerichtete_datenbank).hole(teilaufgabe.id)

        zweiter = ScriptedProvider(builders.solver_output())
        await make_loesungsmodul(zweiter, eingerichtete_datenbank).hole(teilaufgabe.id)

        assert erster.call_count == 1
        assert zweiter.call_count == 0


# --- Gegenprobe §11.3: Zwei Fragen zur selben Zeit -------------------------------


class TestGleichzeitigkeit:
    """**Der neue Punkt** (§6). Zwei Fragen, ein Lauf, eine Zeile, dieselbe Antwort.

    Das ist der Fehler, den ein Test findet und eine Sichtpruefung nie: Zwei
    gleichzeitige Erstanfragen sehen beide „keine Loesung vorhanden" und wuerden
    beide loesen — doppelte Kosten und zwei Fassungen mit demselben Anspruch.
    """

    async def test_zwei_gleichzeitige_erstanfragen_erzeugen_einen_lauf(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        provider = LangsamerProvider()
        modul = make_loesungsmodul(provider, eingerichtete_datenbank)

        erste = asyncio.create_task(modul.hole(teilaufgabe.id))
        await provider.angefangen.wait()
        # Erst **nachdem** der erste Lauf laeuft: Genau dann sieht die zweite
        # Anfrage noch keine Loesung in der Datenbank — die Lage, in der ein
        # zweiter Lauf entstuende.
        zweite = asyncio.create_task(modul.hole(teilaufgabe.id))
        await asyncio.sleep(0)
        provider.freigabe.set()

        antworten = await asyncio.gather(erste, zweite)

        assert provider.call_count == 1
        assert len(Inhalte(eingerichtete_datenbank).loesungen(teilaufgabe.id)) == 1
        assert antworten[0].status is antworten[1].status is Loesungsstand.READY
        assert antworten[0].solution_md == antworten[1].solution_md

    async def test_zehn_gleichzeitige_anfragen_erzeugen_einen_lauf(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Zwei koennten Zufall sein; zehn sind es nicht."""
        provider = LangsamerProvider()
        modul = make_loesungsmodul(
            provider,
            eingerichtete_datenbank,
            long_polls=Gleichzeitigkeit(global_grenze=64, je_schluessel=64),
        )

        aufrufe = [asyncio.create_task(modul.hole(teilaufgabe.id)) for _ in range(10)]
        await provider.angefangen.wait()
        await asyncio.sleep(0)
        provider.freigabe.set()
        antworten = await asyncio.gather(*aufrufe)

        assert provider.call_count == 1
        assert len(Inhalte(eingerichtete_datenbank).loesungen(teilaufgabe.id)) == 1
        assert {antwort.solution_md for antwort in antworten} == {antworten[0].solution_md}

    async def test_zwei_verschiedene_teilaufgaben_laufen_beide(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Die Gegenrichtung: Die Zusammenfuehrung darf nicht zu viel zusammenfassen.

        Ohne diesen Test waere „ein Lauf" auch dann gruen, wenn das Modul
        **jede** zweite Frage auf den laufenden Solve einer **anderen**
        Teilaufgabe wartend legte — und der zweite Lernende bekaeme die Loesung
        einer fremden Aufgabe.
        """
        eine = builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, teilaufgabe_id="sub_a", aufgabe_id="ex_a"
        )
        andere = builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, teilaufgabe_id="sub_b", aufgabe_id="ex_b"
        )
        provider = LangsamerProvider()
        modul = make_loesungsmodul(provider, eingerichtete_datenbank)

        aufrufe = [
            asyncio.create_task(modul.hole(eine.id)),
            asyncio.create_task(modul.hole(andere.id)),
        ]
        await provider.angefangen.wait()
        await asyncio.sleep(0)
        provider.freigabe.set()
        await asyncio.gather(*aufrufe)

        assert provider.call_count == 2
        assert len(Inhalte(eingerichtete_datenbank).loesungen(eine.id)) == 1
        assert len(Inhalte(eingerichtete_datenbank).loesungen(andere.id)) == 1


# --- Gegenprobe §11.4: Die Wartegrenze -------------------------------------------


class TestRegelZ:
    """Die Wartegrenze ist **erreichbar** und liefert eine verwertbare Auskunft."""

    async def test_erreichte_wartegrenze_meldet_pending_mit_hinweis(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        provider = LangsamerProvider()
        modul = make_loesungsmodul(
            provider,
            eingerichtete_datenbank,
            warte_sekunden=0.01,
            retry_after_seconds=7.5,
        )

        antwort = await modul.hole(teilaufgabe.id)

        assert antwort.status is Loesungsstand.PENDING
        assert antwort.retry_after_seconds == 7.5
        # **Keine Teilloesung und kein Fehler** — das ist der Kern der Regel Z.
        assert antwort.solution_md is None
        assert antwort.ambiguity is None

        provider.freigabe.set()
        await modul.shutdown()

    async def test_der_lauf_geht_nach_dem_pending_weiter(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Der wichtigste Teil des Stalling-Zweigs: Warten hat sich gelohnt.

        Waere der Lauf mit dem Wartenden abgebrochen worden, zahlte der zweite
        Aufruf ihn noch einmal — und der Agent haenge in einer Schleife, die
        jedes Mal Geld kostet.
        """
        provider = LangsamerProvider()
        modul = make_loesungsmodul(provider, eingerichtete_datenbank, warte_sekunden=0.01)

        erste = await modul.hole(teilaufgabe.id)
        assert erste.status is Loesungsstand.PENDING

        # The run outlived its waiter: it is still there. The second call waits
        # for **this** run to end — an event, not a window. Until then it asked
        # within the module's 10 ms, and on a slow runner the run took longer
        # after the release: `pending` instead of `ready`, a test that depended
        # on the speed of the machine. The 30 s are only a backstop.
        lauf = laufender_solve(teilaufgabe.id)
        provider.freigabe.set()
        await asyncio.wait_for(asyncio.shield(lauf), timeout=30)
        zweite = await modul.hole(teilaufgabe.id)

        assert zweite.status is Loesungsstand.READY
        assert provider.call_count == 1

    async def test_zu_viele_offene_wartende_bekommen_sofort_pending(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Kein Fehler, keine Warteschlange vor der Warteschlange (Auftrag 22 §2.4)."""
        provider = LangsamerProvider()
        modul = make_loesungsmodul(
            provider,
            eingerichtete_datenbank,
            long_polls=Gleichzeitigkeit(global_grenze=1, je_schluessel=1),
        )

        erste = asyncio.create_task(modul.hole(teilaufgabe.id))
        await provider.angefangen.wait()
        await asyncio.sleep(0)
        zweite = await modul.hole(teilaufgabe.id)

        assert zweite.status is Loesungsstand.PENDING
        assert zweite.retry_after_seconds is not None

        provider.freigabe.set()
        assert (await erste).status is Loesungsstand.READY
        assert provider.call_count == 1


# --- Die Unklarheit --------------------------------------------------------------


class TestBlockierendeUnklarheit:
    """Bei Mathematik ist eine erfundene Loesung schlimmer als keine (§3.1)."""

    async def test_eine_unklare_teilaufgabe_wird_nicht_geloest(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        teil = builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, ambiguity="Der Exponent ist nicht lesbar."
        )
        provider = ScriptedProvider(builders.solver_output())
        modul = make_loesungsmodul(provider, eingerichtete_datenbank)

        antwort = await modul.hole(teil.id)

        assert antwort.status is Loesungsstand.BLOCKED
        assert antwort.ambiguity == "Der Exponent ist nicht lesbar."
        assert antwort.solution_md is None
        # **Kein Providerlauf.** Der Deckel ist nicht der Ort, an dem das
        # verhindert wird — es findet gar nicht erst statt.
        assert provider.call_count == 0
        assert Inhalte(eingerichtete_datenbank).juengste_loesung(teil.id) is None


class TestUeberlangeFelderSprengenDieAntwortNicht:
    """**Auftrag 29a §3** (Host-Review 29, B-5): eine Grenze, zwei Leser.

    Bis 29a waren die Antwortmodelle gebunden und die Spalten nicht. Ein
    `ambiguity` ueber 800 Zeichen — geschrieben von **Modul A** — und ein
    `solution_md` ueber 80 000 — geschrieben von **Modul B oder C** — ergaben
    beim Lesen einen `ValidationError` und damit **HTTP 500 statt `blocked`
    bzw. `ready`**: an der einzigen Route, die Loesungsinhalt fuehrt, ein
    Transportfehler statt einer der vier Auskuenfte, fuer die Auftrag 29 die
    Zustaende gebaut hat.

    Das Futter kam dabei aus dem eigenen Haus, nicht von einem Angreifer — und
    der Fehler erschien Stunden spaeter, an einer anderen Route als der, die
    geschrieben hatte.

    Die Wahl: **beim Schreiben kuerzen, mit sichtbarem Vermerk** (die Begruendung
    steht an `app/storage/inhalte.kuerze()`). Diese Klasse haelt beide Haelften
    fest — dass kein 500 mehr entsteht, und dass der Tutor die Kuerzung sieht.
    """

    async def test_eine_ueberlange_unklarheit_ergibt_blocked_und_keinen_fehler(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Der Fall aus dem Review: 1200 Zeichen in der Spalte."""
        teil = builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, ambiguity="Der Exponent ist nicht lesbar. " * 60
        )
        provider = ScriptedProvider(builders.solver_output())
        modul = make_loesungsmodul(provider, eingerichtete_datenbank)

        antwort = await modul.hole(teil.id)

        assert antwort.status is Loesungsstand.BLOCKED
        assert antwort.ambiguity is not None
        assert len(antwort.ambiguity) <= MAX_AMBIGUITY
        # **Der Tutor sieht, dass abgeschnitten wurde.** Ohne diese Zeile waere
        # „kein 500" auch durch ein stilles Abschneiden erfuellt — und ein
        # abgeschnittener Text, den niemand als abgeschnitten erkennt, ist
        # gefaehrlicher als ein fehlender.
        assert "truncated by the host" in antwort.ambiguity
        assert antwort.ambiguity.startswith("Der Exponent ist nicht lesbar.")
        assert provider.call_count == 0

    async def test_eine_ueberlange_loesung_ergibt_ready_und_keinen_fehler(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Der zweite Fall: eine Fassung ueber 80 000 Zeichen in der Tabelle.

        Sie wird hier von Hand geschrieben und nicht ueber einen Providerlauf
        erzeugt: Modul B weist eine zu lange Modellausgabe schon **innerhalb**
        seines Providerzugangs ab und bekaeme einen zweiten Versuch. Gemeint ist
        der Weg, den Modul C ab Auftrag 30 nimmt — eine Fassung, die jemand
        anderes geschrieben hat und die B nur noch liest.
        """
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        inhalte = Inhalte(eingerichtete_datenbank)
        inhalte.schreibe_loesung(
            loesung_id="sol_lang",
            teilaufgabe_id=teil.id,
            solution_md="$x = 2$\n\n" * 20_000,
            origin="reconsult",
            jetzt=datetime(2026, 9, 7, 12, 0, tzinfo=UTC),
        )
        provider = ScriptedProvider(builders.solver_output())
        modul = make_loesungsmodul(provider, eingerichtete_datenbank)

        antwort = await modul.hole(teil.id)

        assert antwort.status is Loesungsstand.READY
        assert antwort.solution_md is not None
        assert len(antwort.solution_md) <= MAX_LOESUNG_MARKDOWN
        assert "truncated by the host" in antwort.solution_md
        # Kein zweiter, bezahlter Lauf: Die gekuerzte Fassung ist eine Fassung.
        assert provider.call_count == 0

    async def test_die_datenbank_traegt_dieselbe_gekuerzte_fassung(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Gekuerzt wird **einmal**, beim Schreiben — nicht bei jedem Lesen.

        Der Unterschied ist nicht kosmetisch: Beim Lesen zu kuerzen liesse den
        sprengenden Wert in der Datenbank stehen, und jede spaetere Leseform
        (Modul C, ein Export, ein Werkzeug) muesste dieselbe Kuerzung noch einmal
        bauen. Hier ist es eine Eigenschaft der Zeile.
        """
        teil = builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, ambiguity="unlesbar " * 200
        )
        inhalte = Inhalte(eingerichtete_datenbank)

        gespeichert = inhalte.teilaufgabe(teil.id)

        assert gespeichert is not None
        assert len(gespeichert.ambiguity or "") <= MAX_AMBIGUITY
        assert "truncated by the host" in (gespeichert.ambiguity or "")

    async def test_ein_feld_unter_der_grenze_bleibt_unangetastet(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Die Gegenrichtung. Ohne sie bewiese die Pruefung nur, dass gekuerzt wird —

        und ein `kuerze()`, das jeden Text anfasst, waere schlimmer als keines.
        """
        teil = builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, ambiguity="Der Exponent ist nicht lesbar."
        )
        provider = ScriptedProvider(builders.solver_output())
        modul = make_loesungsmodul(provider, eingerichtete_datenbank)

        antwort = await modul.hole(teil.id)

        assert antwort.ambiguity == "Der Exponent ist nicht lesbar."
        assert "truncated" not in (antwort.ambiguity or "")


# --- Fehlerpfade -----------------------------------------------------------------


class TestFehlerpfade:
    async def test_unbekannte_teilaufgabe_ist_ein_echter_fehler(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Regel Z gilt fuer fachliche Zustaende, nicht fuer kaputte Anfragen."""
        modul = make_loesungsmodul(
            ScriptedProvider(builders.solver_output()), eingerichtete_datenbank
        )

        with pytest.raises(HostError) as fehler:
            await modul.hole("sub_gibt-es-nicht")

        assert fehler.value.code is ErrorCode.NOT_FOUND

    async def test_providerfehler_endet_in_failed(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        modul = make_loesungsmodul(
            ScriptedProvider(
                OracleProviderError(ProviderErrorCode.UNAVAILABLE),
                OracleProviderError(ProviderErrorCode.UNAVAILABLE),
            ),
            eingerichtete_datenbank,
        )

        antwort = await modul.hole(teilaufgabe.id)

        assert antwort.status is Loesungsstand.FAILED
        assert antwort.solution_md is None
        assert antwort.retry_after_seconds is None
        assert Inhalte(eingerichtete_datenbank).juengste_loesung(teilaufgabe.id) is None

    async def test_schemafehler_endet_in_failed(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Zweimal unbrauchbar heisst `failed` — nie eine halbe Loesung."""
        provider = ScriptedProvider({"finalAnswerMarkdown": "$x=2$"}, {"kaputt": True})
        modul = make_loesungsmodul(provider, eingerichtete_datenbank)

        antwort = await modul.hole(teilaufgabe.id)

        assert antwort.status is Loesungsstand.FAILED
        assert provider.call_count == 2

    async def test_eine_loesung_ohne_schritt_wird_abgewiesen(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Ein Endergebnis ohne Weg ist keine Loesung, die ein Tutor zeigen kann."""
        provider = ScriptedProvider(builders.solver_output(steps=[]))
        modul = make_loesungsmodul(provider, eingerichtete_datenbank)

        antwort = await modul.hole(teilaufgabe.id)

        assert antwort.status is Loesungsstand.FAILED

    async def test_fehlender_prompt_endet_in_failed_und_kostet_nichts(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Kein Ersatztext: Ein Oracle ohne Systemprompt hat unbekanntes Verhalten."""
        eingerichtete_datenbank.ausfuehren("UPDATE prompts SET active = 0 WHERE module = 'b'")
        provider = ScriptedProvider(builders.solver_output())
        modul = make_loesungsmodul(provider, eingerichtete_datenbank)

        antwort = await modul.hole(teilaufgabe.id)

        assert antwort.status is Loesungsstand.FAILED
        assert provider.call_count == 0

    async def test_eine_gescheiterte_palettenergaenzung_verwirft_die_loesung_nicht(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any, monkeypatch: Any
    ) -> None:
        """**Auftrag 30a §4 — dieselbe Entscheidung wie bei Modul C.**

        Bei B wog die Lage bisher leichter: Der Wartende bekam die Fassung aus
        dem Hintergrundlauf, und ein Fehler in der Palette machte daraus ein
        `failed` fuer eine Loesung, die geschrieben war. Bei C war die Antwort
        selbst der Kanal, dort wog es schwerer — aber es ist derselbe Bau, und
        eine Entscheidung, die nur an einer der beiden Stellen gilt, ist keine.

        Die Palette ist die **Nebenwirkung**; die Loesung ist das Ergebnis.
        """
        def kaputt(*args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("Palette kaputt")

        modul = make_loesungsmodul(
            ScriptedProvider(
                builders.solver_output(
                    final_answer="$x = 9$", symbol_classes=["gleichungen-und-ungleichungen"]
                )
            ),
            eingerichtete_datenbank,
        )
        monkeypatch.setattr(Inhalte, "ergaenze_symbolklassen", kaputt)

        antwort = await modul.hole(teilaufgabe.id)

        assert antwort.status is Loesungsstand.READY
        assert antwort.solution_md is not None
        assert "$x = 9$" in antwort.solution_md
        juengste = Inhalte(eingerichtete_datenbank).juengste_loesung(teilaufgabe.id)
        assert juengste is not None
        assert antwort.solution_md == juengste.solution_md


# --- Kosten und Transkript --------------------------------------------------------


class TestKostenUndTranskript:
    async def test_der_lauf_haengt_im_transkript_an_seiner_teilaufgabe(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """`runs.subexercise_id` wird gefuellt (Kriterium 10).

        Die Spalte stand seit Auftrag 27 leer, weil es keine adressierbare
        Teilaufgabe gab. Ohne sie laesst sich nicht sagen, **wofuer** ein Lauf
        bezahlt wurde.
        """
        from app.core.ids import SequenceIdFactory, SystemClock

        REGISTER.setze(
            oeffne_schreiber(
                eingerichtete_datenbank, ids=SequenceIdFactory(), clock=SystemClock()
            )
        )
        try:
            modul = make_loesungsmodul(
                ScriptedProvider(builders.solver_output()), eingerichtete_datenbank
            )
            await modul.hole(teilaufgabe.id)
        finally:
            REGISTER.loesche()

        zeilen = eingerichtete_datenbank.abfragen(
            "SELECT module, subexercise_id, user_id FROM runs"
        )
        assert len(zeilen) == 1
        assert zeilen[0]["module"] == "b"
        assert zeilen[0]["subexercise_id"] == teilaufgabe.id
        assert zeilen[0]["user_id"] == "test-nutzer"

    async def test_der_erreichte_kostendeckel_endet_in_failed(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        """Ein erschoepftes Budget ist ein Endzustand der Loesung, kein Tool-Fehler."""
        from app.oracle.cost_guard import Nutzerdeckel

        provider = ScriptedProvider(builders.solver_output())
        modul = make_loesungsmodul(
            provider,
            eingerichtete_datenbank,
            deckel=Nutzerdeckel(je_nutzer=0, je_fenster=10, fenster_sekunden=3600.0),
        )

        antwort = await modul.hole(teilaufgabe.id)

        assert antwort.status is Loesungsstand.FAILED
        assert provider.call_count == 0

    async def test_der_deckel_zaehlt_die_teilaufgabe_ihres_nutzers(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Die Kennung kommt aus `exercises.user_id`, wenn dort eine steht."""
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank, user_id="lernende-1")
        from app.core.ids import SequenceIdFactory, SystemClock

        REGISTER.setze(
            oeffne_schreiber(
                eingerichtete_datenbank, ids=SequenceIdFactory(), clock=SystemClock()
            )
        )
        try:
            modul = make_loesungsmodul(
                ScriptedProvider(builders.solver_output()), eingerichtete_datenbank
            )
            await modul.hole(teil.id)
        finally:
            REGISTER.loesche()

        zaehler = Laufzaehler(eingerichtete_datenbank)
        from datetime import UTC, datetime

        beginn = datetime(2000, 1, 1, tzinfo=UTC)
        assert zaehler.seit(beginn, user_id="lernende-1") == 1
        assert zaehler.seit(beginn, user_id="test-nutzer") == 0


# --- Shutdown ---------------------------------------------------------------------


class TestShutdown:
    async def test_ein_laufender_solve_wird_abgebrochen_und_gemeldet(
        self, eingerichtete_datenbank: Datenbank, teilaufgabe: Any
    ) -> None:
        provider = LangsamerProvider()
        modul = make_loesungsmodul(provider, eingerichtete_datenbank)

        wartender = asyncio.create_task(modul.hole(teilaufgabe.id))
        await provider.angefangen.wait()
        await asyncio.sleep(0)

        abgebrochen = await modul.shutdown()
        antwort = await wartender

        assert abgebrochen == 1
        # `failed` und nicht `pending`: Ein Agent, der nach einem `pending`
        # wiederkaeme, faende einen Host, der gerade heruntergefahren ist.
        assert antwort.status is Loesungsstand.FAILED
        assert Inhalte(eingerichtete_datenbank).juengste_loesung(teilaufgabe.id) is None
