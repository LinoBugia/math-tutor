"""Der Host und seine Datenbank beim Hoch- und Herunterfahren (Auftrag 27 §3.5, §3.6).

Drei Lagen — und **seit Auftrag 28 endet jede laut**:

| Lage | Antwort bis 27 | Antwort seit 28 |
|---|---|---|
| kein `TIH_DB_PATH` | laeuft, schreibt nichts | **Startabbruch** |
| Pfad da, Datei fehlt | WARNING, laeuft weiter | **Startabbruch** |
| Datei da, falsche Version | Startabbruch | Startabbruch |

Der Grund fuer die Verschaerfung: Bis Auftrag 27 brauchte der Host die Datenbank
nur fuer das **Protokoll**; ohne sie lief er vollstaendig. Seit Auftrag 28 stehen
Prompt, Zeitgrenzen, Ratengrenzen, Kostendeckel und die Aufgaben selbst darin
(Grundsatz K). Ein Host ohne Datenbank hat keinen Systemprompt — und einen
Ersatztext gibt es ausdruecklich nicht. Weiterlaufen hiesse, mit unbekanntem
Verhalten zu antworten.

Dazu §3.6: `oracle_branch` ist seit diesem Auftrag ein **strukturiertes Feld**
und nicht mehr nur Text in der Meldung.
"""

from __future__ import annotations

import io
import json
import logging
import pathlib
from typing import Any

import pytest

from app.core.config import Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.core.logging import SAFE_FIELDS, SafeJsonFormatter
from app.main import create_app
from app.storage.datenbank import verbinde
from app.storage.migrationen import SCHEMA_VERSION, DatenbankVersionError, migriere
from app.storage.transkript import REGISTER
from tests.conftest import TEST_AGENT_SECRET, run_lifespan


class Mitschnitt:
    """Ein Loghandler, der **nach** `create_app()` angehaengt wird.

    Die Reihenfolge ist der ganze Trick: `configure_logging()` raeumt beim Bau
    der App alle Wurzelhandler ab (sonst erschiene jede Zeile mehrfach, weil die
    Factory in Tests oft laeuft). Ein Handler aus einem Fixture waere danach weg,
    und der Nachweis liefe ueber einen leeren Puffer.
    """

    def __init__(self) -> None:
        self.strom = io.StringIO()
        self._handler = logging.StreamHandler(self.strom)
        self._handler.setFormatter(SafeJsonFormatter())

    def __enter__(self) -> Mitschnitt:
        logging.getLogger().addHandler(self._handler)
        return self

    def __exit__(self, *_: object) -> None:
        logging.getLogger().removeHandler(self._handler)


def zeilen(strom: io.StringIO) -> list[dict[str, Any]]:
    ergebnis: list[dict[str, Any]] = []
    for zeile in strom.getvalue().splitlines():
        try:
            ergebnis.append(json.loads(zeile))
        except ValueError:  # pragma: no cover - fremde Handler im Testlauf
            continue
    return ergebnis


def startzeile(strom: io.StringIO) -> dict[str, Any]:
    treffer = [eintrag for eintrag in zeilen(strom) if eintrag.get("event") == "startup"]
    assert treffer, "Es gibt keine Startzeile; der Nachweis liefe ueber nichts."
    return treffer[-1]


def baue_settings(pfad: pathlib.Path | None) -> Settings:
    from pydantic import SecretStr

    return Settings(
        environment="test",
        cors_allow_origins=["http://localhost:5173"],
        agent_secret=SecretStr(TEST_AGENT_SECRET),
        db_path=None if pfad is None else str(pfad),
    )


async def fahre_hoch(settings: Settings) -> tuple[io.StringIO, list[str], bool]:
    """Baut die App, faehrt sie ueber das echte ASGI-Lifespan hoch und wieder herunter.

    Zurueck kommen der Logmitschnitt, die Lifespan-Ereignisse und die Antwort auf
    die eigentliche Frage: Schrieb dieser Prozess Transkripte?
    """
    app = create_app(settings, clock=FixedClock(), id_factory=SequenceIdFactory())
    with Mitschnitt() as mitschnitt:
        async with run_lifespan(app) as ereignisse:
            eingeschaltet = REGISTER.eingeschaltet
        return mitschnitt.strom, list(ereignisse), eingeschaltet


async def starte_und_erwarte_abbruch(settings: Settings) -> None:
    """Faehrt nur den Lifespan, damit die Ausnahme des Starts sichtbar bleibt.

    Ueber das ASGI-Protokoll waere sie es nicht: Starlette faengt einen
    gescheiterten Start ab und meldet ihn als Nachricht, nicht als Ausnahme —
    der Aufrufer saehe eine Zeitueberschreitung statt des Grundes. Geprueft wird
    derselbe Lifespan, nur unmittelbar.
    """
    app = create_app(settings, clock=FixedClock(), id_factory=SequenceIdFactory())
    async with app.router.lifespan_context(app):
        pass  # pragma: no cover - der Start kommt nie so weit


class TestOhneKonfiguriertenPfad:
    """Nachfolger von „laeuft und schreibt nichts" (Auftrag 28).

    Die beiden Tests hier pruefen dieselbe Lage wie vorher — nur ist die
    richtige Antwort eine andere geworden.
    """

    def test_der_host_startet_nicht(self) -> None:
        from app.main import DatenbankPflichtError

        with pytest.raises(DatenbankPflichtError, match="TIH_DB_PATH"):
            create_app(
                baue_settings(None), clock=FixedClock(), id_factory=SequenceIdFactory()
            )

    def test_der_abbruch_sagt_was_zu_tun_ist(self) -> None:
        """Ein Abbruch, der nur „geht nicht" sagt, kostet eine halbe Stunde."""
        from app.main import DatenbankPflichtError

        with pytest.raises(DatenbankPflichtError) as fehler:
            create_app(
                baue_settings(None), clock=FixedClock(), id_factory=SequenceIdFactory()
            )

        assert "python -m tools.datenbank init" in str(fehler.value)
        assert REGISTER.aktiv() is None


class TestMitDatenbank:
    async def test_der_schreiber_wird_eingehaengt_und_wieder_geloest(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        strom, ereignisse, eingeschaltet = await fahre_hoch(
            baue_settings(eingerichteter_pfad)
        )

        assert eingeschaltet is True
        assert startzeile(strom)["transkripte"] == "ein"
        assert ereignisse[-1] == "lifespan.shutdown.complete"
        # Nach dem Herunterfahren haelt der Prozess keine Verbindung mehr.
        assert REGISTER.aktiv() is None

    def test_eine_fehlende_datei_bricht_den_start_ab(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Anlegen waere falsch: Eine frische Datei haette keine Prompts.

        Bis Auftrag 27 war das eine WARNING und der Host lief weiter. Seit
        Auftrag 28 braucht er den Prompt aus der Tabelle — also bricht er ab,
        und die Datei entsteht weiterhin nicht.
        """
        from app.main import DatenbankPflichtError

        pfad = tmp_path / "gibt-es-nicht.sqlite3"

        with pytest.raises(DatenbankPflichtError, match="Keine Datenbank unter"):
            create_app(
                baue_settings(pfad), clock=FixedClock(), id_factory=SequenceIdFactory()
            )

        assert not pfad.exists()
        assert REGISTER.aktiv() is None

    async def test_eine_datenbank_mit_falscher_version_bricht_den_start_ab(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Kriterium 3: Ein Start gegen einen anderen Stand meldet das."""
        pfad = tmp_path / "alt.sqlite3"
        verbinde(pfad).schliessen()  # angelegt, aber nie migriert: user_version = 0

        with pytest.raises(DatenbankVersionError, match="Version 0"):
            await starte_und_erwarte_abbruch(baue_settings(pfad))

        assert REGISTER.aktiv() is None

    async def test_eine_neuere_datenbank_bricht_den_start_ebenfalls_ab(
        self, tmp_path: pathlib.Path
    ) -> None:
        pfad = tmp_path / "neu.sqlite3"
        with verbinde(pfad) as datenbank:
            migriere(datenbank)
            datenbank.ausfuehren(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")

        with pytest.raises(DatenbankVersionError, match="neueren Fassung"):
            await starte_und_erwarte_abbruch(baue_settings(pfad))

    async def test_eine_fremde_datei_mit_passender_nummer_bricht_den_start_ab(
        self, tmp_path: pathlib.Path
    ) -> None:
        """Host-Review 27, W-1 — an der Stelle, an der der Schaden entstand.

        Vorher fuhr der Host hoch, meldete `transkripte: ein` und verlor danach
        jede Zeile still: Jeder `INSERT INTO runs` scheiterte an einer Tabelle,
        die es nicht gibt, und der Schreiber schluckt den Fehler bewusst. Ein
        Host, der meldet zu schreiben und nichts schreibt, ist schlimmer als
        einer, der gar nicht startet.
        """
        pfad = tmp_path / "fremd.sqlite3"
        with verbinde(pfad) as datenbank:
            datenbank.ausfuehren("CREATE TABLE irgendwas_fremdes (id INTEGER PRIMARY KEY)")
            datenbank.ausfuehren(f"PRAGMA user_version = {SCHEMA_VERSION}")

        with pytest.raises(DatenbankVersionError, match="Schema aber nicht"):
            await starte_und_erwarte_abbruch(baue_settings(pfad))

        assert REGISTER.aktiv() is None

    async def test_eine_datenbank_im_quellbaum_bricht_den_start_ab(self) -> None:
        """Kriterium 13, an der Stelle, an der es zaehlt: beim Hochfahren."""
        from app.storage.datenbank import QUELLBAUM, DatenbankPfadError

        with pytest.raises(DatenbankPfadError, match="Quellbaum"):
            await starte_und_erwarte_abbruch(baue_settings(QUELLBAUM / "tih.sqlite3"))


class TestDieStartzeile:
    """§3.6: `oracle_branch` als Feld statt als Meldungstext."""

    def test_das_feld_steht_in_der_allowlist(self) -> None:
        assert "oracle_branch" in SAFE_FIELDS
        assert "transkripte" in SAFE_FIELDS

    async def test_der_zweig_erscheint_als_strukturiertes_feld(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        strom, _, _ = await fahre_hoch(baue_settings(eingerichteter_pfad))

        eintrag = startzeile(strom)

        assert eintrag["oracle_branch"] == "replay"
        # Und weiterhin im Meldungstext: Eine Logansicht ohne Feldspalten
        # saehe sonst nichts.
        assert "oracle_branch=replay" in eintrag["message"]

    async def test_kein_datenbankpfad_steht_im_log(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Der Dateiname gehoert nicht ins Log."""
        strom, _, _ = await fahre_hoch(baue_settings(eingerichteter_pfad))

        assert str(eingerichteter_pfad) not in strom.getvalue()
