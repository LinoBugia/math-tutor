"""Befund B-4: Ein hängender Provider endet in `failed`, nie in ewigem `pending`.

`HOST-REVIEW-21-22.md` §5.4 beschreibt den Ausgang genau:

> Für Modul A und C fängt die Middleware das ab. **Für Modul B nicht:** Der
> Hintergrundlauf hat keine Middleware über sich. Hält der Provider die
> Verbindung, bleibt `result_status = pending` bis zum Shutdown. Regel Z bleibt
> formal gewahrt — der Host antwortet nach 240 s mit `pending` —, aber die
> Sitzung löst sich nie auf, und der Agent bekommt bei jedem Abruf dieselbe
> `pending`-Auskunft.

Zwei Zugänge, absichtlich beide:

**Ein Provider ohne Socket** (`HaengenderProvider`) — er tut nichts als warten.
Kein Transport kann ihn abbrechen, weil kein Transport beteiligt ist. Nur die
prozessinterne Grenze in `ProviderGateway._rufe_provider` erreicht ihn. Das ist
der Fall, für den `asyncio.timeout` da ist, und der Fall, den ein Test gegen
einen HTTP-Server **nicht** abdeckt.

**Ein echter Server, der zu langsam antwortet** — derselbe Endzustand über den
vollen Weg samt Socket. Er steht in `test_http_transport.py`; hier wird geprüft,
was am Ende in `result_status` steht.

**Maßstabsgetreu verkleinert.** Eine Zeitgrenze lässt sich ohne verstrichene Zeit
nicht prüfen. Statt 75 s je Lauf steht hier 0,2 s; zwischen der Grenze und der
Geduld des Tests liegt eine Größenordnung.

## Die Gegenprobe

Sie steht im Abschlussbericht mit echter Ausgabe: `asyncio.timeout` aus
`_rufe_provider` entfernen, diese Datei laufen lassen, rot sehen, zurückspielen.
Als Test lässt sie sich nicht schreiben — ohne die Grenze kehrt der Lauf gar
nicht zurück, und ein Test, der hängt, ist kein roter Test.
"""

from __future__ import annotations

import asyncio

import pytest

from app.core.errors import ErrorCode, HostError
from app.oracle.provider import (
    OracleProviderRequest,
    OracleProviderResult,
    ProviderUsage,
)
from app.oracle.provider_runner import MAX_PROVIDER_ATTEMPTS, ProviderGateway
from app.oracle.solver import Loesungsstand
from app.storage.datenbank import Datenbank
from app.storage.inhalte import Inhalte
from tests.oracle import builders
from tests.oracle.conftest import make_loesungsmodul

#: Verkleinerter Providerlauf. Zwei Versuche ergeben 0,4 s Gesamtbudget.
LAUF_SEKUNDEN = 0.2

#: Wie lange der hängende Provider warten *würde*. Eine Größenordnung darüber.
EWIGKEIT_SEKUNDEN = 10.0


class HaengenderProvider:
    """Ein Provider, der nie antwortet — ohne Socket, ohne eigene Zeitgrenze.

    Er ist der schärfere Fall gegenüber einem langsamen HTTP-Server: Dort könnte
    theoretisch die Bibliothek abbrechen. Hier gibt es nichts, was abbrechen
    könnte, außer der Grenze, um die es geht.
    """

    def __init__(self) -> None:
        self.aufrufe = 0
        self.abgebrochen = 0

    @property
    def provider(self) -> str:
        return "haengender-provider"

    @property
    def model(self) -> str:
        return "haengt-1"

    @property
    def available(self) -> bool:
        return True

    async def complete(self, request: OracleProviderRequest) -> OracleProviderResult:
        self.aufrufe += 1
        try:
            await asyncio.sleep(EWIGKEIT_SEKUNDEN)
        except asyncio.CancelledError:
            # `asyncio.timeout` bricht den inneren Aufruf ab und wandelt den
            # Abbruch danach in `TimeoutError` um. Mitgezählt, damit der Test
            # zeigen kann, dass der Provider wirklich unterbrochen wurde und
            # nicht etwa nebenher weiterlief.
            self.abgebrochen += 1
            raise
        raise AssertionError("Der haengende Provider ist zurueckgekehrt.")


class RoutenderHaenger(HaengenderProvider):
    """Antwortet auf Modul A normal und hängt nur beim Solverlauf.

    So kommt eine Sitzung überhaupt zustande: Ohne erfolgreiche Erfassung gibt es
    kein Ziel, das man lösen könnte, und der Zustand, um den es geht, entsteht
    nie.
    """

    async def complete(self, request: OracleProviderRequest) -> OracleProviderResult:
        if request.schema_name == "oracle_exercise_reconstruction":
            self.aufrufe += 1
            return OracleProviderResult(
                payload=builders.exercise_output(),
                provider=self.provider,
                model=self.model,
                latency_ms=0.1,
                usage=ProviderUsage(),
            )
        return await super().complete(request)


class TestDerZugang:
    """Die Grenze selbst, unmittelbar am `ProviderGateway`."""

    async def test_ein_haengender_lauf_wird_abgeschnitten(self) -> None:
        provider = HaengenderProvider()
        gateway = ProviderGateway(provider=provider, timeout_seconds=LAUF_SEKUNDEN)

        with pytest.raises(HostError) as fehler:
            await gateway.run(
                system_prompt="p",
                user_blocks=[],
                output_schema={},
                schema_name="oracle_teilaufgabenloesung",
                montiere=lambda ergebnis: ergebnis,
            )

        assert fehler.value.code is ErrorCode.REQUEST_TIMEOUT
        assert provider.aufrufe == MAX_PROVIDER_ATTEMPTS
        assert provider.abgebrochen == MAX_PROVIDER_ATTEMPTS

    async def test_der_abbruch_kommt_vor_der_ewigkeit(self) -> None:
        """Kein Timingtest — eine Obergrenze mit reichlich Luft.

        Zugesichert wird nur: Zwei Versuche zu je 0,2 s brauchen zusammen weniger
        als die 10 s, die der Provider warten wollte. Ohne die Grenze käme dieser
        Aufruf gar nicht zurück.
        """
        gateway = ProviderGateway(
            provider=HaengenderProvider(), timeout_seconds=LAUF_SEKUNDEN
        )

        beginn = asyncio.get_running_loop().time()
        with pytest.raises(HostError):
            await gateway.run(
                system_prompt="p",
                user_blocks=[],
                output_schema={},
                schema_name="oracle_teilaufgabenloesung",
                montiere=lambda ergebnis: ergebnis,
            )
        dauer = asyncio.get_running_loop().time() - beginn

        assert dauer < EWIGKEIT_SEKUNDEN / 2, f"Der Lauf dauerte {dauer:.2f} s"

    async def test_ein_schneller_lauf_wird_nicht_abgeschnitten(self) -> None:
        """Gegenprobe: Die Grenze schneidet nicht einfach alles ab.

        Ohne sie wäre der Test oben auch dann grün, wenn `asyncio.timeout` mit
        einer Null aufgerufen würde und jeder Lauf scheiterte.
        """
        provider = builders.ScriptedProvider(builders.solver_output())
        gateway = ProviderGateway(provider=provider, timeout_seconds=LAUF_SEKUNDEN)

        ergebnis = await gateway.run(
            system_prompt="p",
            user_blocks=[],
            output_schema={},
            schema_name="oracle_teilaufgabenloesung",
            montiere=lambda lauf: lauf.payload,
        )

        assert ergebnis == builders.solver_output()
        assert provider.call_count == 1


class TestDerHintergrundlauf:
    """Der Pfad ohne Middleware darüber — Modul B, im Hintergrund.

    Seit Auftrag 29 laeuft er ueber `LoesungsModul` und nicht mehr ueber
    `OracleService`; die Zusicherung ist dieselbe geblieben, und sie ist nach
    dem Umbau eher schaerfer: Ein abgebrochener Lauf hinterlaesst jetzt **gar
    keinen** Zustand statt eines `pending` im Prozessspeicher.
    """

    async def test_ein_haengender_solve_endet_in_failed(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Der Nachweis zu B-4, über den echten Modulpfad.

        Vor Auftrag 25a stünde hier `pending`, und zwar bis zum Shutdown.
        """
        provider = RoutenderHaenger()
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        modul = make_loesungsmodul(
            provider,  # type: ignore[arg-type]
            eingerichtete_datenbank,
            timeout_seconds=LAUF_SEKUNDEN,
            warte_sekunden=EWIGKEIT_SEKUNDEN,
        )

        antwort = await modul.hole(teil.id)

        assert antwort.status is Loesungsstand.FAILED
        assert antwort.solution_md is None
        assert Inhalte(eingerichtete_datenbank).juengste_loesung(teil.id) is None

    async def test_der_wartende_abruf_kehrt_zurueck_statt_zu_haengen(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Die zweite Hälfte des Befunds: Der Long-Poll löst sich auf.

        Der Abruf wartet auf den gemeinsamen Lauf. Endet der Lauf nie, läuft der
        Abruf in seine Wartegrenze und liefert `pending` — beim nächsten Abruf
        dasselbe, und beim übernächsten auch. Genau das darf nicht passieren.
        """
        provider = RoutenderHaenger()
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        modul = make_loesungsmodul(
            provider,  # type: ignore[arg-type]
            eingerichtete_datenbank,
            timeout_seconds=LAUF_SEKUNDEN,
            warte_sekunden=EWIGKEIT_SEKUNDEN,
        )

        beginn = asyncio.get_running_loop().time()
        antwort = await asyncio.wait_for(
            modul.hole(teil.id), timeout=EWIGKEIT_SEKUNDEN / 2
        )
        dauer = asyncio.get_running_loop().time() - beginn

        assert antwort.status is Loesungsstand.FAILED
        # Der Abruf kehrt nach dem Providerbudget zurueck und nicht erst nach der
        # Wartegrenze. Waere er in die Wartegrenze gelaufen, saehe man `pending`.
        assert dauer < EWIGKEIT_SEKUNDEN / 2

    async def test_eine_zweite_frage_findet_einen_endzustand_vor(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Nach `failed` ist nichts blockiert.

        Ein `pending`, das nie endet, hätte auch den Neuversuch blockiert: Der
        alte Anstoss war ein No-Op, solange der Stand `pending` war. Heute gibt
        es diesen Stand nicht mehr — es steht eine Loesung in der Datenbank oder
        eben keine.
        """
        provider = RoutenderHaenger()
        teil = builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        modul = make_loesungsmodul(
            provider,  # type: ignore[arg-type]
            eingerichtete_datenbank,
            timeout_seconds=LAUF_SEKUNDEN,
            warte_sekunden=EWIGKEIT_SEKUNDEN,
        )

        erste = await modul.hole(teil.id)
        assert erste.status is Loesungsstand.FAILED

        zweite = await modul.hole(teil.id)

        assert zweite.status is Loesungsstand.FAILED
        # Die zweite Frage hat einen neuen Lauf ausgeloest — es lag kein
        # Endzustand in der Datenbank, auf den sie sich haette stuetzen koennen.
        # Der Kostendeckel ist die Stelle, an der das begrenzt wird.
        assert provider.aufrufe > 1
