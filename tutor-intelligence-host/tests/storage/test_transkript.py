"""`runs` — der eine Verbraucher, der schon schreibt (Auftrag 27 §3.5).

Kriterium 10 verlangt: Eine Zeile je Providerlauf, fuer **alle drei** Module,
mit allen Feldern, und das Bild als Referenz statt als base64. Kriterium 12
verlangt: kein Secret in einer Zeile, auch nicht gekuerzt, auch nicht als Laenge.

Der Nachweis laeuft ueber den **echten** Zugang (`ProviderGateway`) und nicht
ueber den Schreiber allein: Was in einer Zeile steht, entscheidet die Stelle, die
sie fuellt, und nicht die, die sie speichert.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic import BaseModel

from app.core.errors import ErrorCode, HostError
from app.core.ids import Clock, IdFactory
from app.oracle.model_output import OracleOutputError
from app.oracle.provider import (
    ContentBlock,
    ImageBlock,
    OracleProviderError,
    OracleProviderRequest,
    OracleProviderResult,
    ProviderErrorCode,
    ProviderUsage,
    TextBlock,
)
from app.oracle.provider_runner import MODUL_JE_SCHEMA, ProviderGateway, block_referenz
from app.storage.datenbank import Datenbank
from app.storage.promptspeicher import Promptspeicher, inhalts_hash
from app.storage.transkript import (
    REGISTER,
    UNBEKANNTER_PROMPT,
    Laufprotokoll,
    Transkripte,
    Transkriptschreiber,
    oeffne_schreiber,
)
from tests.conftest import JETZT, TEST_AGENT_SECRET

#: Ein erfundener Providerschluessel. Er darf in keiner Zeile auftauchen —
#: weder ganz, noch gekuerzt, noch als Laenge.
PROBE_SCHLUESSEL = "sk-ant-api03-GEHEIM-nichts-davon-gehoert-in-eine-zeile"

SYSTEMPROMPT = "Du bist der Solver. Antworte ausschliesslich im vorgegebenen Schema."


class _Antwort(BaseModel):
    ergebnis: str


class ScriptProvider:
    """Ein Provider, der eine vorbereitete Antwort oder einen Fehler liefert."""

    def __init__(self, ergebnisse: list[Any]) -> None:
        self._ergebnisse = list(ergebnisse)
        self.gesehen: list[OracleProviderRequest] = []

    @property
    def provider(self) -> str:
        return "probe"

    @property
    def model(self) -> str:
        return "probe-modell-2026"

    @property
    def available(self) -> bool:
        return True

    async def complete(self, request: OracleProviderRequest) -> OracleProviderResult:
        self.gesehen.append(request)
        naechstes = self._ergebnisse.pop(0)
        if isinstance(naechstes, Exception):
            raise naechstes
        payload: dict[str, Any] = naechstes
        return OracleProviderResult(
            payload=payload,
            provider=self.provider,
            model=self.model,
            latency_ms=1.0,
            usage=ProviderUsage(input_tokens=1234, output_tokens=56),
        )


@pytest.fixture
def schreiber(
    datenbank: Datenbank, kennungen: IdFactory, uhr: Clock
) -> Transkriptschreiber:
    Promptspeicher(datenbank).schreibe_fassung(
        prompt_id="oracle-aufgabe-v1", modul="a", text=SYSTEMPROMPT, jetzt=JETZT
    )
    return oeffne_schreiber(datenbank, ids=kennungen, clock=uhr)


def bloecke() -> list[ContentBlock]:
    return [
        ImageBlock(media_type="image/png", data_base64="A" * 400),
        TextBlock(text="<<<UNTRUSTED-SOURCE-DATA>>> 3x + 7 = 22 <<<END>>>"),
    ]


async def lauf(
    provider: ScriptProvider,
    schreiber: Transkriptschreiber,
    *,
    schema_name: str = "oracle_aufgabenerfassung",
    montiere: Any = None,
) -> Any:
    gateway = ProviderGateway(
        provider=provider, timeout_seconds=5.0, transkript=schreiber
    )
    return await gateway.run(
        system_prompt=SYSTEMPROMPT,
        user_blocks=bloecke(),
        output_schema={"type": "object"},
        schema_name=schema_name,
        montiere=montiere or (lambda ergebnis: _Antwort.model_validate(ergebnis.payload)),
    )


class TestEineZeileJeProviderlauf:
    async def test_ein_gelungener_lauf_hinterlaesst_eine_vollstaendige_zeile(
        self, datenbank: Datenbank, schreiber: Transkriptschreiber
    ) -> None:
        provider = ScriptProvider([{"ergebnis": "x = 5"}])

        await lauf(provider, schreiber)

        zeilen = Transkripte(datenbank).letzte()
        assert len(zeilen) == 1
        zeile = zeilen[0]
        assert zeile.module == "a"
        assert zeile.prompt_id == "oracle-aufgabe-v1"
        assert zeile.prompt_version == 1
        assert zeile.prompt_hash == inhalts_hash(SYSTEMPROMPT)
        assert zeile.model_id == "probe-modell-2026"
        assert zeile.raw_response == {"ergebnis": "x = 5"}
        assert zeile.parsed_ok is True
        assert zeile.usage == {"input_tokens": 1234, "output_tokens": 56}
        assert zeile.duration_ms > 0
        assert zeile.error is None
        assert zeile.created_at == JETZT.isoformat()
        # Bis Auftrag 28 gibt es kein adressierbares Subexercise, an dem ein Lauf
        # haengen koennte. Die Spalten sind da und bleiben vorerst leer.
        assert zeile.subexercise_id is None
        assert zeile.solution_id is None

    @pytest.mark.parametrize(
        ("schema_name", "modul"), sorted(MODUL_JE_SCHEMA.items())
    )
    async def test_jedes_modul_schreibt(
        self,
        datenbank: Datenbank,
        schreiber: Transkriptschreiber,
        schema_name: str,
        modul: str,
    ) -> None:
        """Kriterium 10: fuer **jedes** Modul, das laeuft — since the cut of modules B
        and C module A alone; their rows stay readable (`TestDerLeser`)."""
        await lauf(ScriptProvider([{"ergebnis": "…"}]), schreiber, schema_name=schema_name)

        zeilen = Transkripte(datenbank).letzte(modul=modul)

        assert [zeile.module for zeile in zeilen] == [modul]

    def test_die_schemazuordnung_deckt_die_laufenden_module_ab(self) -> None:
        """Sonst liefe die Parametrisierung oben ueber eine halbe Menge — or, since
        the cut of modules B and C took their schemas, over a stale one."""
        assert MODUL_JE_SCHEMA == {"oracle_aufgabenerfassung": "a"}

    async def test_jeder_versuch_bekommt_seine_eigene_zeile(
        self, datenbank: Datenbank, schreiber: Transkriptschreiber
    ) -> None:
        """Ein Wiederholversuch kostet genauso viel wie der erste."""
        provider = ScriptProvider(
            [OracleProviderError(ProviderErrorCode.UNAVAILABLE), {"ergebnis": "x = 5"}]
        )

        await lauf(provider, schreiber)

        zeilen = Transkripte(datenbank).letzte()
        assert len(zeilen) == 2
        gruende = {zeile.error for zeile in zeilen}
        assert gruende == {None, "unavailable"}

    async def test_ein_gescheiterter_lauf_wird_ebenfalls_protokolliert(
        self, datenbank: Datenbank, schreiber: Transkriptschreiber
    ) -> None:
        provider = ScriptProvider(
            [
                OracleProviderError(ProviderErrorCode.UNAVAILABLE),
                OracleProviderError(ProviderErrorCode.UNAVAILABLE),
            ]
        )

        with pytest.raises(HostError):
            await lauf(provider, schreiber)

        zeilen = Transkripte(datenbank).letzte()
        assert len(zeilen) == 2
        assert zeilen[0].error == "provider_unavailable:unavailable"
        assert zeilen[0].parsed_ok is None
        assert zeilen[0].raw_response is None

    async def test_ein_montagefehler_steht_als_solcher_drin(
        self, datenbank: Datenbank, schreiber: Transkriptschreiber
    ) -> None:
        """Beim Feilen an einem Prompt ist genau das die interessante Zeile."""
        provider = ScriptProvider([{"falsches_feld": 1}, {"ergebnis": "x = 5"}])

        await lauf(provider, schreiber)

        zeilen = sorted(Transkripte(datenbank).letzte(), key=lambda zeile: zeile.id)
        assert zeilen[0].parsed_ok is False
        assert zeilen[0].error == "schema_invalid"
        assert zeilen[0].raw_response == {"falsches_feld": 1}
        assert zeilen[1].parsed_ok is True

    async def test_ein_ausgabefehler_traegt_seinen_grund(
        self, datenbank: Datenbank, schreiber: Transkriptschreiber
    ) -> None:
        def montiere(ergebnis: OracleProviderResult) -> None:
            raise OracleOutputError("kein_endergebnis")

        provider = ScriptProvider([{"a": 1}, {"a": 2}])
        with pytest.raises(HostError):
            await lauf(provider, schreiber, montiere=montiere)

        assert {zeile.error for zeile in Transkripte(datenbank).letzte()} == {"kein_endergebnis"}

    async def test_ein_hostfehler_bei_der_montage_wird_protokolliert(
        self, datenbank: Datenbank, schreiber: Transkriptschreiber
    ) -> None:
        def montiere(ergebnis: OracleProviderResult) -> None:
            raise HostError(ErrorCode.VALIDATION_FAILED, {"reason": "kontext_fehlt"})

        with pytest.raises(HostError):
            await lauf(ScriptProvider([{"a": 1}]), schreiber, montiere=montiere)

        zeilen = Transkripte(datenbank).letzte()
        assert len(zeilen) == 1
        assert zeilen[0].error == "validation_failed:kontext_fehlt"
        assert zeilen[0].parsed_ok is False


class TestDasBildStehtAlsReferenz:
    """Kriterium 10: **Bild als Referenz, nicht als base64.**"""

    async def test_kein_base64_in_der_zeile(
        self, datenbank: Datenbank, schreiber: Transkriptschreiber
    ) -> None:
        await lauf(ScriptProvider([{"ergebnis": "x = 5"}]), schreiber)

        zeile = Transkripte(datenbank).letzte()[0]
        gesamt = json.dumps(list(zeile.request_blocks))

        assert "A" * 400 not in gesamt
        assert "A" * 40 not in gesamt
        assert zeile.request_blocks[0].startswith("[BILD] mediaType=image/png")
        assert "base64Zeichen=400" in zeile.request_blocks[0]
        assert "sha256=" in zeile.request_blocks[0]

    async def test_der_textblock_steht_vollstaendig_drin(
        self, datenbank: Datenbank, schreiber: Transkriptschreiber
    ) -> None:
        """Was `user_content.py` gebaut hat, ist beim Feilen die halbe Frage."""
        await lauf(ScriptProvider([{"ergebnis": "x = 5"}]), schreiber)

        zeile = Transkripte(datenbank).letzte()[0]

        assert zeile.request_blocks[1] == "<<<UNTRUSTED-SOURCE-DATA>>> 3x + 7 = 22 <<<END>>>"

    def test_gleiches_bild_gleicher_hash_verschiedenes_bild_anderer(self) -> None:
        eins = ImageBlock(media_type="image/png", data_base64="AAAA")
        zwei = ImageBlock(media_type="image/png", data_base64="BBBB")

        nochmal = ImageBlock(media_type="image/png", data_base64="AAAA")

        assert block_referenz(eins) == block_referenz(nochmal)
        assert block_referenz(eins) != block_referenz(zwei)

    def test_ein_unbekannter_block_faellt_auf(self) -> None:
        with pytest.raises(TypeError):
            block_referenz("kein Block")  # type: ignore[arg-type]


class TestKeinSecretInEinerZeile:
    """Kriterium 12."""

    async def test_weder_agent_secret_noch_providerschluessel_stehen_in_einer_zeile(
        self, datenbank: Datenbank, schreiber: Transkriptschreiber
    ) -> None:
        await lauf(ScriptProvider([{"ergebnis": "x = 5"}]), schreiber)

        alles = _ganze_tabelle(datenbank)

        assert TEST_AGENT_SECRET not in alles
        assert PROBE_SCHLUESSEL not in alles
        # Auch nicht gekuerzt: kein Fragment ab acht Zeichen.
        for geheim in (TEST_AGENT_SECRET, PROBE_SCHLUESSEL):
            for start in range(0, len(geheim) - 8):
                assert geheim[start : start + 8] not in alles

    async def test_der_systemprompt_steht_nicht_in_der_zeile(
        self, datenbank: Datenbank, schreiber: Transkriptschreiber
    ) -> None:
        """Er steht in `prompts`; die Zeile nennt ihn ueber Kennung und Hash."""
        await lauf(ScriptProvider([{"ergebnis": "x = 5"}]), schreiber)

        alles = _ganze_tabelle(datenbank)

        assert SYSTEMPROMPT not in alles
        assert "Du bist der Solver" not in alles
        assert inhalts_hash(SYSTEMPROMPT) in alles

    def test_die_tabelle_hat_gar_keine_spalte_fuer_einen_prompttext(
        self, datenbank: Datenbank
    ) -> None:
        """Strukturell und nicht nur der Gewohnheit nach."""
        spalten = {
            str(zeile["name"]) for zeile in datenbank.abfragen("PRAGMA table_info(runs)")
        }

        assert "system_prompt" not in spalten
        assert "text" not in spalten
        assert "api_key" not in spalten


class TestDerSchreiberIstNichtDerFlaschenhals:
    async def test_ein_ausfall_beim_schreiben_beendet_keinen_lauf(
        self, datenbank: Datenbank, schreiber: Transkriptschreiber
    ) -> None:
        """Ein bezahlter Providerlauf ist wertvoller als sein Protokoll."""
        datenbank.ausfuehren("DROP TABLE runs")

        ergebnis = await lauf(ScriptProvider([{"ergebnis": "x = 5"}]), schreiber)

        assert ergebnis.ergebnis == "x = 5"

    async def test_ohne_schreiber_passiert_gar_nichts(self, datenbank: Datenbank) -> None:
        gateway = ProviderGateway(provider=ScriptProvider([{"ergebnis": "x"}]), timeout_seconds=5.0)

        await gateway.run(
            system_prompt=SYSTEMPROMPT,
            user_blocks=bloecke(),
            output_schema={"type": "object"},
            schema_name="oracle_aufgabenerfassung",
            montiere=lambda ergebnis: _Antwort.model_validate(ergebnis.payload),
        )

        assert Transkripte(datenbank).anzahl() == 0

    async def test_ein_unbekannter_prompt_wird_trotzdem_protokolliert(
        self, datenbank: Datenbank, kennungen: IdFactory, uhr: Clock
    ) -> None:
        """Ein Platzhalter und keine Auslassung — der Hash sagt trotzdem, was lief."""
        eigener = oeffne_schreiber(datenbank, ids=kennungen, clock=uhr)

        await lauf(ScriptProvider([{"ergebnis": "x"}]), eigener)

        zeile = Transkripte(datenbank).letzte()[0]
        assert zeile.prompt_id == UNBEKANNTER_PROMPT
        assert zeile.prompt_version is None
        assert zeile.prompt_hash == inhalts_hash(SYSTEMPROMPT)


class TestDasRegister:
    def test_die_vorgabe_ist_kein_schreiber(self) -> None:
        assert REGISTER.aktiv() is None
        assert REGISTER.eingeschaltet is False

    async def test_der_zugang_nimmt_den_schreiber_des_prozesses(
        self, datenbank: Datenbank, schreiber: Transkriptschreiber
    ) -> None:
        """So kommt der Schreiber an `app/oracle/service.py` vorbei, das gesperrt ist."""
        REGISTER.setze(schreiber)
        try:
            gateway = ProviderGateway(
                provider=ScriptProvider([{"ergebnis": "x"}]), timeout_seconds=5.0
            )
            await gateway.run(
                system_prompt=SYSTEMPROMPT,
                user_blocks=bloecke(),
                output_schema={"type": "object"},
                schema_name="oracle_aufgabenerfassung",
                montiere=lambda ergebnis: _Antwort.model_validate(ergebnis.payload),
            )
        finally:
            REGISTER.loesche()

        assert Transkripte(datenbank).anzahl() == 1

    async def test_die_gebundene_kopie_traegt_den_schreiber_mit(
        self, datenbank: Datenbank, schreiber: Transkriptschreiber
    ) -> None:
        """`gebunden_an()` ist der Weg, den `OracleService` je Sitzung nimmt."""
        gateway = ProviderGateway(
            provider=ScriptProvider([{"ergebnis": "x"}]),
            timeout_seconds=5.0,
            transkript=schreiber,
        )
        gebunden = gateway.gebunden_an(lambda: None)

        await gebunden.run(
            system_prompt=SYSTEMPROMPT,
            user_blocks=bloecke(),
            output_schema={"type": "object"},
            schema_name="oracle_aufgabenerfassung",
            montiere=lambda ergebnis: _Antwort.model_validate(ergebnis.payload),
        )

        assert Transkripte(datenbank).anzahl() == 1


class TestDerLeser:
    def test_die_letzten_laeufe_kommen_zuerst(
        self, datenbank: Datenbank, kennungen: IdFactory, uhr: Clock
    ) -> None:
        eigener = oeffne_schreiber(datenbank, ids=kennungen, clock=uhr)
        for modul in ("a", "b", "c"):
            eigener.schreibe(
                Laufprotokoll(modul=modul, model_id="m", prompt_hash="h", duration_ms=1.0)
            )

        assert Transkripte(datenbank).anzahl() == 3
        assert len(Transkripte(datenbank).letzte(grenze=2)) == 2
        assert [zeile.module for zeile in Transkripte(datenbank).letzte(modul="b")] == ["b"]

    def test_eine_unbekannte_kennung_liefert_nichts(self, datenbank: Datenbank) -> None:
        assert Transkripte(datenbank).eine("gibt-es-nicht") is None


def _ganze_tabelle(datenbank: Datenbank) -> str:
    """Der gesamte Inhalt von `runs` als ein Text — fuer Abwesenheitsnachweise."""
    zeilen = datenbank.abfragen("SELECT * FROM runs")
    assert zeilen, "Es gibt keine Zeile; der Nachweis waere ueber nichts gefuehrt."
    return "\n".join("|".join(str(wert) for wert in zeile) for zeile in zeilen)
