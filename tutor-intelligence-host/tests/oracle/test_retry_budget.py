"""Gedeckeltes Warten der Wiederholschleife (Entscheidung L5 + L7b).

Der Adapter liest `retry-after` nur; **ob** gewartet wird, entscheidet der
Service. Diese Datei prüft genau diese Entscheidung — und zwar vollständig
deterministisch: Die Uhr ist eine Zahl, die der Test selbst weiterstellt, und
gewartet wird gegen eine Attrappe, die nur mitschreibt. Es verstreicht in keinem
Test dieser Datei eine reale Sekunde.

Die Regel, um die es geht:

```text
Wartehinweis + ein weiterer vollständiger Versuch  <=  verbleibendes Budget
    → warten, dann Versuch 2
sonst
    → sofort scheitern, statt die Wartezeit zu verbrennen und anschließend
      doch an der äußeren Requestzeitgrenze zu enden
```
"""

from __future__ import annotations

from typing import Any

from app.oracle.provider import (
    OracleProviderError,
    OracleProviderRequest,
    OracleProviderResult,
    ProviderErrorCode,
    ProviderUsage,
)
from app.oracle.provider_runner import MAX_PROVIDER_ATTEMPTS
from app.oracle.rueckfrage import Reconsultanfrage, Reconsultstand
from app.oracle.solver import LoesungsModul
from app.storage.datenbank import Datenbank
from tests.oracle import builders
from tests.oracle.conftest import make_loesungsmodul, make_rueckfragemodul

#: Zeitgrenze eines einzelnen Providerlaufs in diesen Tests.
PROVIDER_TIMEOUT = 60.0

#: Äußere Requestzeitgrenze, die die Invariante aus L5 erfüllt
#: (180 > 2 * 60). Es bleiben damit 60 s Spielraum für eine Wartezeit.
REQUEST_BUDGET = 180.0


class SteuerbareUhr:
    """Eine monotone Uhr, die sich nur bewegt, wenn ein Test sie bewegt."""

    def __init__(self) -> None:
        self._jetzt = 1000.0

    def __call__(self) -> float:
        return self._jetzt

    def advance(self, sekunden: float) -> None:
        self._jetzt += sekunden


class Schlafattrappe:
    """Nimmt Wartezeiten entgegen, ohne zu warten — und stellt die Uhr weiter."""

    def __init__(self, uhr: SteuerbareUhr) -> None:
        self._uhr = uhr
        self.wartezeiten: list[float] = []

    async def __call__(self, sekunden: float) -> None:
        self.wartezeiten.append(sekunden)
        self._uhr.advance(sekunden)


class FehlerProvider:
    """Wirft ein vorbereitetes Skript und liefert danach eine gültige Ausgabe.

    Bewusst nicht `ScriptedProvider`: Hier wird zusätzlich die *verstrichene
    Zeit* jedes Versuchs simuliert, weil das Budget genau davon abhängt.
    """

    def __init__(
        self,
        *script: OracleProviderError,
        nutzlast: dict[str, Any] | None = None,
        dauer_je_versuch: float = 0.0,
        uhr: SteuerbareUhr | None = None,
    ) -> None:
        #: Oeffentlich, damit ein Test nach der Analyse ein zweites Skript
        #: anhaengen kann, ohne einen zweiten Service bauen zu muessen.
        self.script = list(script)
        self.nutzlast = nutzlast if nutzlast is not None else builders.solver_output()
        self._dauer = dauer_je_versuch
        self._uhr = uhr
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
        if self._uhr is not None and self._dauer:
            self._uhr.advance(self._dauer)
        if self.script:
            raise self.script.pop(0)
        return OracleProviderResult(
            payload=self.nutzlast,
            provider=self.provider,
            model=self.model,
            latency_ms=1.5,
            usage=ProviderUsage(input_tokens=1200, output_tokens=800),
        )


def baue_modul(
    provider: FehlerProvider,
    uhr: SteuerbareUhr,
    schlaf: Schlafattrappe,
    datenbank: Datenbank,
    *,
    request_budget_seconds: float | None = REQUEST_BUDGET,
) -> LoesungsModul:
    """Modul B mit steuerbarer Uhr und Schlafattrappe.

    Seit Auftrag 29 laeuft die Wiederholregel fuer Modul B durch dieses Modul
    statt durch `OracleService`. Sie sitzt unveraendert im `ProviderGateway`
    und gilt fuer jedes Modul, das durch ihn geht — nachgewiesen wird sie hier
    am Solve und unten zusaetzlich an der Rueckfrage.
    """
    return make_loesungsmodul(
        provider,  # type: ignore[arg-type]
        datenbank,
        timeout_seconds=PROVIDER_TIMEOUT,
        request_budget_seconds=request_budget_seconds,
        monotonic=uhr,
        sleep=schlaf,
    )





class TestWartehinweisPasstInsBudget:
    async def test_es_wird_genau_die_angegebene_zeit_gewartet(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        uhr = SteuerbareUhr()
        schlaf = Schlafattrappe(uhr)
        provider = FehlerProvider(
            OracleProviderError(
                ProviderErrorCode.RATE_LIMITED, 429, retry_after_seconds=30.0
            ),
            uhr=uhr,
        )
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        modul = baue_modul(provider, uhr, schlaf, eingerichtete_datenbank)

        ergebnis = await modul.hole(teil.id)

        assert schlaf.wartezeiten == [30.0]
        assert len(provider.calls) == MAX_PROVIDER_ATTEMPTS
        assert ergebnis.status.value == "ready"

    async def test_ohne_wartehinweis_wird_nicht_gewartet(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Der bisherige Weg bleibt unveraendert: sofort noch einmal versuchen."""
        uhr = SteuerbareUhr()
        schlaf = Schlafattrappe(uhr)
        provider = FehlerProvider(
            OracleProviderError(ProviderErrorCode.UNAVAILABLE, 529), uhr=uhr
        )
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        modul = baue_modul(provider, uhr, schlaf, eingerichtete_datenbank)

        await modul.hole(teil.id)

        assert schlaf.wartezeiten == []
        assert len(provider.calls) == MAX_PROVIDER_ATTEMPTS

    async def test_die_obergrenze_ist_scharf(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Genau der Spielraum wird noch gewartet: 180 - 0 - 60 = 120."""
        uhr = SteuerbareUhr()
        schlaf = Schlafattrappe(uhr)
        provider = FehlerProvider(
            OracleProviderError(
                ProviderErrorCode.RATE_LIMITED, 429, retry_after_seconds=120.0
            ),
            uhr=uhr,
        )
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        modul = baue_modul(provider, uhr, schlaf, eingerichtete_datenbank)

        await modul.hole(teil.id)

        assert schlaf.wartezeiten == [120.0]


class TestWartehinweisPasstNicht:
    async def test_zu_grosser_hinweis_scheitert_sofort(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Eine Sekunde ueber dem Spielraum genuegt — und es wird nicht gewartet."""
        uhr = SteuerbareUhr()
        schlaf = Schlafattrappe(uhr)
        provider = FehlerProvider(
            OracleProviderError(
                ProviderErrorCode.RATE_LIMITED, 429, retry_after_seconds=121.0
            ),
            uhr=uhr,
        )
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        modul = baue_modul(provider, uhr, schlaf, eingerichtete_datenbank)

        antwort = await modul.hole(teil.id)

        assert antwort.status.value == "failed"
        # **Ohne Grund in der Antwort** (Auftrag 29 §5): Es gibt kein fuenftes
        # Tutorverhalten, das an „rate_limited" haengen wuerde. Warum ein Lauf
        # scheiterte, steht in `runs.error` — geprueft in
        # `tests/storage/test_transkript.py`.
        assert "reason" not in antwort.model_dump(by_alias=True)
        assert schlaf.wartezeiten == []
        assert len(provider.calls) == 1

    async def test_verbrauchte_zeit_verkleinert_den_spielraum(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Ein langsamer erster Versuch macht denselben Hinweis unzumutbar.

        Derselbe Wartehinweis von 100 s passt bei einem sofort gescheiterten
        ersten Versuch (Spielraum 120 s), aber nicht mehr, nachdem der erste
        Versuch bereits 50 s verbraucht hat (Spielraum 70 s).
        """
        uhr = SteuerbareUhr()
        schlaf = Schlafattrappe(uhr)
        provider = FehlerProvider(
            OracleProviderError(
                ProviderErrorCode.RATE_LIMITED, 429, retry_after_seconds=100.0
            ),
            dauer_je_versuch=50.0,
            uhr=uhr,
        )
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        modul = baue_modul(provider, uhr, schlaf, eingerichtete_datenbank)

        antwort = await modul.hole(teil.id)

        assert antwort.status.value == "failed"

        assert schlaf.wartezeiten == []
        assert len(provider.calls) == 1

    async def test_ohne_bekanntes_budget_gilt_die_konservative_annahme(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Ohne aeussere Grenze rechnet der Service mit 2 x 60 s.

        Der Spielraum ist dann 120 - 60 = 60 s; ein Hinweis von 61 s passt nicht.
        """
        uhr = SteuerbareUhr()
        schlaf = Schlafattrappe(uhr)
        provider = FehlerProvider(
            OracleProviderError(
                ProviderErrorCode.RATE_LIMITED, 429, retry_after_seconds=61.0
            ),
            uhr=uhr,
        )
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        modul = baue_modul(
            provider, uhr, schlaf, eingerichtete_datenbank, request_budget_seconds=None
        )

        antwort = await modul.hole(teil.id)

        assert antwort.status.value == "failed"

        assert schlaf.wartezeiten == []


class TestAusgabengrenze:
    async def test_wird_nicht_wiederholt(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Ein zweiter Versuch kostet Latenz und aendert am Monatsbudget nichts."""
        uhr = SteuerbareUhr()
        schlaf = Schlafattrappe(uhr)
        provider = FehlerProvider(
            OracleProviderError(
                ProviderErrorCode.RATE_LIMITED, 429, spend_limit_reached=True
            ),
            uhr=uhr,
        )
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        modul = baue_modul(provider, uhr, schlaf, eingerichtete_datenbank)

        antwort = await modul.hole(teil.id)

        assert antwort.status.value == "failed"
        # **Ohne Grund in der Antwort** (Auftrag 29 §5): Es gibt kein fuenftes
        # Tutorverhalten, das an „rate_limited" haengen wuerde. Warum ein Lauf
        # scheiterte, steht in `runs.error` — geprueft in
        # `tests/storage/test_transkript.py`.
        assert "reason" not in antwort.model_dump(by_alias=True)
        assert len(provider.calls) == 1
        assert schlaf.wartezeiten == []

    async def test_auch_mit_wartehinweis_wird_nicht_gewartet(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Nicht wiederholbar schlaegt jeden Wartehinweis."""
        uhr = SteuerbareUhr()
        schlaf = Schlafattrappe(uhr)
        provider = FehlerProvider(
            OracleProviderError(
                ProviderErrorCode.RATE_LIMITED,
                429,
                retry_after_seconds=1.0,
                spend_limit_reached=True,
            ),
            uhr=uhr,
        )
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        modul = baue_modul(provider, uhr, schlaf, eingerichtete_datenbank)

        antwort = await modul.hole(teil.id)

        assert antwort.status.value == "failed"

        assert schlaf.wartezeiten == []
        assert len(provider.calls) == 1


class TestModulCBenutztDasselbeBudget:
    """Die Wiederholregel gehoert dem Providerzugang — also allen drei Modulen.

    Bis Auftrag 30 lief diese Zusicherung ueber `OracleService.reconsult()`. Der
    Gegenstand ist derselbe geblieben: Ein `retry-after` wird gedeckelt
    respektiert, gleich welches Fachmodul laeuft. Nur der Weg dorthin ist jetzt
    `RueckfrageModul` statt eines Sitzungsservice.
    """

    async def test_wartehinweis_gilt_auch_fuer_rueckfragen(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        uhr = SteuerbareUhr()
        schlaf = Schlafattrappe(uhr)
        provider = FehlerProvider(uhr=uhr)
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        builders.lege_loesung_an(eingerichtete_datenbank, teilaufgabe_id=teil.id)
        modul = make_rueckfragemodul(
            provider,  # type: ignore[arg-type]
            eingerichtete_datenbank,
            timeout_seconds=PROVIDER_TIMEOUT,
            request_budget_seconds=REQUEST_BUDGET,
            monotonic=uhr,
            sleep=schlaf,
        )

        # Der erste Versuch der Rueckfrage scheitert mit 429.
        provider.script.append(
            OracleProviderError(
                ProviderErrorCode.RATE_LIMITED, 429, retry_after_seconds=15.0
            )
        )
        provider.nutzlast = builders.rueckfrage_output()

        antwort = await modul.beantworte(
            Reconsultanfrage.model_validate(
                builders.rueckfrage_request_payload(subexerciseId=teil.id)
            )
        )

        assert schlaf.wartezeiten == [15.0]
        assert antwort.status is Reconsultstand.ANSWERED


class TestDieObergrenzeEinesSolvesIstGemessen:
    """**Auftrag 29a §5** (Host-Review 29, B-3): die Zahl, die in die Übergabe geht.

    Der Bericht zu Auftrag 29 nannte 150 s — das Providerbudget. Das ist die
    reine Rechenzeit; ein `retry-after` kommt hinzu, und begrenzt wird er nicht
    vom Providerbudget, sondern vom `request_budget_seconds` des Zugangs, das
    `app/oracle/composition.py` auf die **Routengrenze** setzt.

    Die Klasse misst den ungünstigsten Fall an einem echten Lauf, statt ihn zu
    rechnen: Uhr und Schlaf sind Attrappen, aber die Schleife, die Wiederholregel
    und das Budget sind die des Produktionscodes.
    """

    async def test_ein_solve_laeuft_bis_an_die_routengrenze_und_nicht_weiter(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """60 s Lauf, 60 s Wartehinweis, 60 s Lauf — 180 s, genau das Budget.

        Der Wartehinweis wird gerade noch gewährt: Nach 60 s verstrichener Zeit
        sind 180 - 60 - 60 = 60 s Spielraum, und `erlaubt_wartezeit` verlangt
        genau `wartezeit <= verbleibend - reserve`.
        """
        uhr = SteuerbareUhr()
        schlaf = Schlafattrappe(uhr)
        beginn = uhr()
        provider = FehlerProvider(
            OracleProviderError(
                ProviderErrorCode.RATE_LIMITED, 429, retry_after_seconds=60.0
            ),
            uhr=uhr,
            dauer_je_versuch=PROVIDER_TIMEOUT,
        )
        modul = baue_modul(provider, uhr, schlaf, eingerichtete_datenbank)
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)

        antwort = await modul.hole(teil.id)

        assert antwort.status.value == "ready"
        assert schlaf.wartezeiten == [60.0]
        assert len(provider.calls) == MAX_PROVIDER_ATTEMPTS
        # **Die gemessene Zahl.** 150 s — das Providerbudget — waere hier bereits
        # ueberschritten; die wirkliche Grenze ist die Routengrenze.
        assert uhr() - beginn == REQUEST_BUDGET
        assert uhr() - beginn > MAX_PROVIDER_ATTEMPTS * PROVIDER_TIMEOUT

    async def test_die_staffel_nennt_dieselbe_zahl_wie_die_messung(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Die Rechnung der Staffel und der gemessene Lauf sagen dasselbe.

        Ohne diese Zeile waere `solve_obergrenze_sekunden` eine Formel, die
        neben dem Verhalten steht — und die Uebergabe an Lino truege wieder eine
        erzaehlte Zahl statt einer gemessenen.
        """
        from app.oracle.zeitschichten import Zeitstaffel

        staffel = Zeitstaffel(
            provider_lauf_sekunden=PROVIDER_TIMEOUT,
            provider_versuche=MAX_PROVIDER_ATTEMPTS,
            routengrenze_sekunden=REQUEST_BUDGET,
            long_poll_warten_sekunden=240.0,
            long_poll_zuschlag_sekunden=15.0,
            tool_fenster_sekunden=300.0,
        )

        assert staffel.solve_obergrenze_sekunden == REQUEST_BUDGET
        assert staffel.providerbudget_sekunden == 120.0
        assert staffel.verstoesse() == []

    async def test_ein_zu_langer_wartehinweis_wird_nicht_gewaehrt(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Die Gegenrichtung: Das Budget ist eine Grenze und keine Empfehlung.

        Ohne sie bewiese der Test darueber nur, dass gewartet wird — und die
        Obergrenze waere offen nach oben.
        """
        uhr = SteuerbareUhr()
        schlaf = Schlafattrappe(uhr)
        provider = FehlerProvider(
            OracleProviderError(
                ProviderErrorCode.RATE_LIMITED, 429, retry_after_seconds=61.0
            ),
            uhr=uhr,
            dauer_je_versuch=PROVIDER_TIMEOUT,
        )
        modul = baue_modul(provider, uhr, schlaf, eingerichtete_datenbank)
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)

        antwort = await modul.hole(teil.id)

        assert antwort.status.value == "failed"
        assert schlaf.wartezeiten == []
        assert len(provider.calls) == 1
