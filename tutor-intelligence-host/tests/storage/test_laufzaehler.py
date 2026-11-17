"""`Laufzaehler` — der Kostendeckel zählt über `runs`, nicht im Prozessspeicher.

Auftrag 28a §3, Host-Review 28 W-2. Bis dahin hielt `Nutzerdeckel` seine Zähler
als Objekte im Prozess. Ein CLI-Aufruf ist ein **neuer Prozess**: Deckel auf 1,
fünf Aufrufe, fünf bezahlte Läufe, kein Fehler. Das war kein Umsetzungsfehler,
sondern der falsche Ort für den Zähler.

Diese Datei prüft die Abfrage, aus der der neue Zähler besteht — Fenster, Nutzer
und die eine Feinheit, die der Auftrag nicht vorhersah: **nicht jede `runs`-Zeile
ist ein bezahlter Lauf.** Ein am Deckel abgewiesener Lauf hinterlässt eine Zeile
und hat nichts gekostet.
"""

from __future__ import annotations

import pathlib
from datetime import UTC, datetime, timedelta

import pytest

from app.core.ids import FixedClock, SequenceIdFactory
from app.oracle.composition import UNBEZAHLTE_GRUENDE
from app.storage.datenbank import Datenbank
from app.storage.transkript import Laufprotokoll, Laufzaehler, Transkriptschreiber

JETZT = datetime(2026, 9, 6, 12, 0, 0, tzinfo=UTC)

#: Eine Kennungsquelle je Datenbank — siehe `schreibe()`.
_KENNUNGEN: dict[int, SequenceIdFactory] = {}


@pytest.fixture
def schreiber(eingerichtete_datenbank: Datenbank) -> Transkriptschreiber:
    return Transkriptschreiber(
        eingerichtete_datenbank, ids=SequenceIdFactory(), clock=FixedClock(JETZT)
    )


def schreibe(
    datenbank: Datenbank,
    *,
    zeitpunkt: datetime,
    user_id: str | None,
    error: str | None = None,
) -> None:
    """Eine `runs`-Zeile zu einem gewählten Zeitpunkt.

    Eigene Uhr je Zeile statt einer beweglichen: Der Zähler liest `created_at`,
    und ein Test über ein Zeitfenster muss diese Spalte genau setzen können.

    Die Kennungsquelle ist dagegen **eine** je Datenbank: Zwei frische
    `SequenceIdFactory` lieferten dieselbe erste Kennung, der zweite `INSERT`
    liefe in den Primärschlüssel — und `Transkriptschreiber` schluckt den Fehler
    bewusst. Der Test wäre dann grün über einer Tabelle mit einer Zeile.
    """
    Transkriptschreiber(
        datenbank, ids=_KENNUNGEN.setdefault(id(datenbank), SequenceIdFactory()),
        clock=FixedClock(zeitpunkt),
    ).schreibe(
        Laufprotokoll(
            modul="a", model_id="m", prompt_hash="h", user_id=user_id, error=error
        )
    )


class TestDasFenster:
    def test_eine_leere_tabelle_zaehlt_null(self, eingerichtete_datenbank: Datenbank) -> None:
        """Ohne diese Zeile wäre jede Zusicherung unten über null Zeilen grün."""
        assert Laufzaehler(eingerichtete_datenbank).seit(JETZT - timedelta(hours=1)) == 0

    def test_eine_zeile_im_fenster_zaehlt(self, eingerichtete_datenbank: Datenbank) -> None:
        schreibe(eingerichtete_datenbank, zeitpunkt=JETZT, user_id="lino")

        assert Laufzaehler(eingerichtete_datenbank).seit(JETZT - timedelta(hours=1)) == 1

    def test_eine_zeile_vor_dem_fenster_zaehlt_nicht(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Sonst wäre der Deckel ein Konto ohne Ende statt ein Zeitfenster."""
        schreibe(
            eingerichtete_datenbank, zeitpunkt=JETZT - timedelta(hours=2), user_id="lino"
        )

        assert Laufzaehler(eingerichtete_datenbank).seit(JETZT - timedelta(hours=1)) == 0

    def test_die_grenze_selbst_gehoert_ins_fenster(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """`>=` und nicht `>`: Eine Zeile genau auf der Grenze ist bezahlt."""
        grenze = JETZT - timedelta(hours=1)
        schreibe(eingerichtete_datenbank, zeitpunkt=grenze, user_id="lino")

        assert Laufzaehler(eingerichtete_datenbank).seit(grenze) == 1

    def test_eine_andere_zeitzone_verschiebt_das_fenster_nicht(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """`created_at` ist UTC; der Vergleich rechnet um, statt zu hoffen."""
        from datetime import timezone

        schreibe(eingerichtete_datenbank, zeitpunkt=JETZT, user_id="lino")
        grenze = (JETZT - timedelta(minutes=30)).astimezone(timezone(timedelta(hours=9)))

        assert Laufzaehler(eingerichtete_datenbank).seit(grenze) == 1


class TestDerNutzer:
    def test_gezaehlt_wird_je_nutzer(self, eingerichtete_datenbank: Datenbank) -> None:
        schreibe(eingerichtete_datenbank, zeitpunkt=JETZT, user_id="lino")
        schreibe(eingerichtete_datenbank, zeitpunkt=JETZT, user_id="mira")
        schreibe(eingerichtete_datenbank, zeitpunkt=JETZT, user_id="mira")
        zaehler = Laufzaehler(eingerichtete_datenbank)
        fenster = JETZT - timedelta(hours=1)

        assert zaehler.seit(fenster, user_id="lino") == 1
        assert zaehler.seit(fenster, user_id="mira") == 2
        assert zaehler.seit(fenster) == 3

    def test_eine_zeile_ohne_nutzer_zaehlt_nur_global(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """`NULL` heisst „ohne benannten Nutzer" — die Notbremse sieht sie trotzdem."""
        schreibe(eingerichtete_datenbank, zeitpunkt=JETZT, user_id=None)
        zaehler = Laufzaehler(eingerichtete_datenbank)
        fenster = JETZT - timedelta(hours=1)

        assert zaehler.seit(fenster, user_id="lino") == 0
        assert zaehler.seit(fenster) == 1


class TestNichtJedeZeileIstEinBezahlterLauf:
    """Die Feinheit, die Auftrag 28a §3.2 nicht vorsah.

    Der Auftrag nimmt an, jede `runs`-Zeile sei ein Providerlauf. Ein am Deckel
    **abgewiesener** Lauf hinterlässt aber ebenfalls eine Zeile
    (`provider_runner.py` protokolliert jeden `HostError`), und er ist nie
    hinausgegangen. Zählte er mit, hielte sich ein erreichtes Fenster durch seine
    eigenen Ablehnungen am Leben — und die Ablehnungen **eines** Nutzers könnten
    die globale Notbremse für alle auslösen.
    """

    def test_es_gibt_ueberhaupt_unbezahlte_gruende(self) -> None:
        # Order 45 §6: three. The third is a run the gateway refused because no
        # provider is configured — why exactly this one and no fourth stands in
        # `tests/oracle/test_unpaid_runs.py`.
        assert len(UNBEZAHLTE_GRUENDE) == 3

    @pytest.mark.parametrize("grund", UNBEZAHLTE_GRUENDE)
    def test_eine_am_deckel_abgewiesene_zeile_zaehlt_nicht(
        self, eingerichtete_datenbank: Datenbank, grund: str
    ) -> None:
        schreibe(eingerichtete_datenbank, zeitpunkt=JETZT, user_id="lino", error=grund)

        assert (
            Laufzaehler(eingerichtete_datenbank).seit(
                JETZT - timedelta(hours=1), user_id="lino", ohne_gruende=UNBEZAHLTE_GRUENDE
            )
            == 0
        )

    def test_ein_bezahlter_fehlschlag_zaehlt_sehr_wohl(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Ein Lauf, der hinausging und scheiterte, ist bezahlt.

        Das ist die Gegenrichtung: Ohne sie wäre „Fehler heisst kostenlos" die
        Regel, und ein Prompt, der reihenweise Schemafehler erzeugt, liefe gegen
        keinen Deckel.
        """
        schreibe(
            eingerichtete_datenbank, zeitpunkt=JETZT, user_id="lino", error="schema_invalid"
        )

        assert (
            Laufzaehler(eingerichtete_datenbank).seit(
                JETZT - timedelta(hours=1), user_id="lino", ohne_gruende=UNBEZAHLTE_GRUENDE
            )
            == 1
        )

    def test_ohne_gruende_zaehlt_alles(self, eingerichtete_datenbank: Datenbank) -> None:
        """Die Ausnahme ist eine Entscheidung des Aufrufers, keine der Tabelle."""
        schreibe(
            eingerichtete_datenbank,
            zeitpunkt=JETZT,
            user_id="lino",
            error=UNBEZAHLTE_GRUENDE[0],
        )

        assert Laufzaehler(eingerichtete_datenbank).seit(JETZT - timedelta(hours=1)) == 1


class TestDieZeileTraegtDenNutzer:
    def test_der_schreiber_legt_die_kennung_ab(
        self, eingerichtete_datenbank: Datenbank, schreiber: Transkriptschreiber
    ) -> None:
        from app.storage.transkript import Transkripte

        schreiber.schreibe(
            Laufprotokoll(modul="a", model_id="m", prompt_hash="h", user_id="lino-cli")
        )

        assert Transkripte(eingerichtete_datenbank).letzte()[0].user_id == "lino-cli"

    def test_ohne_kennung_bleibt_die_spalte_leer(
        self, eingerichtete_datenbank: Datenbank, schreiber: Transkriptschreiber
    ) -> None:
        from app.storage.transkript import Transkripte

        schreiber.schreibe(Laufprotokoll(modul="a", model_id="m", prompt_hash="h"))

        assert Transkripte(eingerichtete_datenbank).letzte()[0].user_id is None


def test_die_datenbank_der_fixture_liegt_ausserhalb_des_quellbaums(
    eingerichteter_pfad: pathlib.Path,
) -> None:
    """Kein Test legt eine Datei in den Baum — dieselbe Regel wie im Betrieb."""
    from tests.baum import BAUM

    assert BAUM not in eingerichteter_pfad.parents
