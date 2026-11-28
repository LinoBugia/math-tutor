"""Befund B-4: Ein hängender Provider wird abgeschnitten, nie ewig gewartet.

`HOST-REVIEW-21-22.md` §5.4 found the case at module B's background run, which
had no middleware above it. Since the cut of modules B and C every provider run
of this host runs inside a request (module A); what stays is the in-process
limit of `ProviderGateway._rufe_provider`, and it is tested here.

**Ein Provider ohne Socket** (`HaengenderProvider`) — er tut nichts als warten.
Kein Transport kann ihn abbrechen, weil kein Transport beteiligt ist. Nur die
prozessinterne Grenze in `ProviderGateway._rufe_provider` erreicht ihn. Das ist
der Fall, für den `asyncio.timeout` da ist, und der Fall, den ein Test gegen
einen HTTP-Server **nicht** abdeckt.

**Ein echter Server, der zu langsam antwortet** — derselbe Endzustand über den
vollen Weg samt Socket. Er steht in `test_http_transport.py`.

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
)
from app.oracle.provider_runner import MAX_PROVIDER_ATTEMPTS, ProviderGateway
from tests.oracle import builders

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
                schema_name="oracle_aufgabenerfassung",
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
                schema_name="oracle_aufgabenerfassung",
                montiere=lambda ergebnis: ergebnis,
            )
        dauer = asyncio.get_running_loop().time() - beginn

        assert dauer < EWIGKEIT_SEKUNDEN / 2, f"Der Lauf dauerte {dauer:.2f} s"

    async def test_ein_schneller_lauf_wird_nicht_abgeschnitten(self) -> None:
        """Gegenprobe: Die Grenze schneidet nicht einfach alles ab.

        Ohne sie wäre der Test oben auch dann grün, wenn `asyncio.timeout` mit
        einer Null aufgerufen würde und jeder Lauf scheiterte.
        """
        provider = builders.ScriptedProvider(builders.aufgaben_output())
        gateway = ProviderGateway(provider=provider, timeout_seconds=LAUF_SEKUNDEN)

        ergebnis = await gateway.run(
            system_prompt="p",
            user_blocks=[],
            output_schema={},
            schema_name="oracle_aufgabenerfassung",
            montiere=lambda lauf: lauf.payload,
        )

        assert ergebnis == builders.aufgaben_output()
        assert provider.call_count == 1
