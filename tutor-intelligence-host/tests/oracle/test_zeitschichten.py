"""Befund B-3: Die Ordnung der Zeitschichten, verankert als Test.

Auftrag 25a §3.4 verlangt es wörtlich: *Verankere die ORDNUNG als Test, der rot
wird, wenn jemand eine Zahl verstellt — eine Zahlenliste in der Konfiguration ist
keine Zusicherung.*

Deshalb prüft diese Datei **kein** „request_timeout ist 180". Sie prüft die
Kette:

```text
Providerlauf < Providerbudget < Routengrenze < Wartegrenze Regel Z
            < Routengrenze Long-Poll < Tool-Fenster ElevenLabs
```

Der Unterschied ist der zwischen einem Test, der bei jeder Anpassung nachgezogen
werden muss, und einem, der bei jeder falschen Anpassung anschlägt. Die Zahlen
dürfen sich ändern; ihre Reihenfolge nicht.

**Die Gegenprobe steht als Test da**, nicht nur im Bericht: `TestGegenprobe`
verstellt jede Zahl einzeln und belegt, welcher Verstoß dabei entsteht und dass
`create_app()` daran abbricht. Eine Ordnungsprüfung ohne Gegenprobe wäre über
einer Konfiguration, die zufällig passt, genauso grün wie über einer geprüften.
"""

from __future__ import annotations

import pathlib

import pytest

from app.core.config import Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import create_app
from app.oracle.provider_runner import MAX_PROVIDER_ATTEMPTS
from app.oracle.zeitschichten import (
    GRENZEN,
    LONG_POLL_ZUSCHLAG_SECONDS,
    TOOL_FENSTER_SECONDS,
    Zeitstaffel,
    ZeitstaffelError,
    zeitstaffel_aus_konfiguration,
)
from app.storage.datenbank import verbinde
from app.storage.konfiguration import ZEILEN, Konfiguration
from tests.conftest import konfiguriere

#: Die Wartegrenze der Regel Z — aus der **Vorgabezeile** der Konfiguration.
#:
#: Bis Auftrag 29 stand hier `MAX_SOLUTION_WAIT_SECONDS` aus `app/oracle/service.py`.
#: Die Konstante ist mit dem alten Modul B entfallen; die Zahl kommt seit
#: Auftrag 28 ohnehin aus der Tabelle (Grundsatz K). Sie hier aus `ZEILEN` zu
#: lesen ist die eine verbliebene Quelle — eine Kopie im Test waere die zweite
#: Wahrheit, gegen die diese Datei ueberhaupt geschrieben ist.
WARTEGRENZE = float(ZEILEN["solution_wait_seconds"].vorgabe)



def staffel_aus(pfad: pathlib.Path) -> Zeitstaffel:
    """Die Staffel einer eingerichteten Datenbank.

    Seit Auftrag 28 gibt es `zeitstaffel_fuer(settings)` nicht mehr: Die Zahlen
    stehen in der `config`-Tabelle und werden dort gelesen (Grundsatz K). Wer
    eine andere Staffel meint, schreibt sie mit `konfiguriere()` hinein.
    """
    with verbinde(pfad, anlegen=False) as datenbank:
        return zeitstaffel_aus_konfiguration(Konfiguration(datenbank))


class TestDieOrdnung:
    def test_die_vorgabewerte_halten_die_kette_ein(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Die eigentliche Aussage: von innen nach außen, jede Schicht kleiner.

        Als **eine** Kette geschrieben und nicht als sechs Einzelvergleiche: So
        steht die Ordnung im Test genauso da, wie sie in `zeitschichten.py`
        begründet ist, und ein Leser sieht sofort, was gemeint ist.
        """
        staffel = staffel_aus(eingerichteter_pfad)

        assert (
            staffel.provider_lauf_sekunden
            < staffel.providerbudget_sekunden
            < staffel.routengrenze_sekunden
            < staffel.long_poll_warten_sekunden
            < staffel.long_poll_routengrenze_sekunden
            < staffel.tool_fenster_sekunden
        )
        assert staffel.verstoesse() == []

    def test_ein_hintergrund_solve_passt_in_das_fenster_der_regel_z(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Sonst wäre Regel Z eine Zusage, die der Solve nicht einhalten kann.

        Der Agent bekäme dann bei jedem ersten `get_solution` ein `pending` —
        und nach dem Redesign vom 03.09. ist genau dieser erste Aufruf der
        Normalfall (§5.1), nicht die Ausnahme.
        """
        staffel = staffel_aus(eingerichteter_pfad)

        # **Die Obergrenze und nicht das Providerbudget** (Auftrag 29a §5,
        # Host-Review 29 B-3): Das Providerbudget ist die reine Rechenzeit; ein
        # Solve kann durch einen `retry-after` bis an die Routengrenze laufen.
        # Der Bericht zu 29 hat mit der falschen der beiden Zahlen begruendet.
        assert staffel.solve_obergrenze_sekunden < staffel.long_poll_warten_sekunden
        assert staffel.solve_obergrenze_sekunden == staffel.routengrenze_sekunden

    def test_die_staffel_ist_aus_der_konfiguration_abgeleitet(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Nicht aus Konstanten: Wer die Tabelle ändert, ändert die Staffel."""
        konfiguriere(
            eingerichteter_pfad,
            request_timeout_seconds=200.0,
            oracle__timeout_seconds=90.0,
        )
        staffel = staffel_aus(eingerichteter_pfad)

        assert staffel.provider_lauf_sekunden == 90.0
        assert staffel.routengrenze_sekunden == 200.0
        assert staffel.providerbudget_sekunden == MAX_PROVIDER_ATTEMPTS * 90.0
        assert staffel.long_poll_warten_sekunden == WARTEGRENZE
        assert (
            staffel.long_poll_routengrenze_sekunden
            == WARTEGRENZE + LONG_POLL_ZUSCHLAG_SECONDS
        )
        assert staffel.tool_fenster_sekunden == TOOL_FENSTER_SECONDS

    def test_die_tabelle_nennt_jede_schicht_mit_ihrer_quelle(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Für Bericht und CLI: sechs Zeilen, jede mit dem Ort ihrer Zahl.

        Ohne die Quelle ist die Tabelle eine Zahlenkolonne, und wer etwas ändern
        soll, sucht sie im Quelltext zusammen.
        """
        zeilen = staffel_aus(eingerichteter_pfad).als_tabelle()

        # Sieben seit Auftrag 29a: die **Obergrenze eines Solves** ist
        # dazugekommen. Sie steht in der Tabelle und nicht nur im Bericht, weil
        # sie die Zahl ist, die Lino fuer Auftrag 24 braucht — und weil eine
        # Zahl, die nur in einem Bericht steht, mit dem naechsten Auftrag
        # veraltet (`als_tabelle()`, dieselbe Begruendung wie 25a).
        assert len(zeilen) == 7
        assert [sekunden for _, sekunden, _ in zeilen] == sorted(
            sekunden for _, sekunden, _ in zeilen
        )
        for schicht, sekunden, quelle in zeilen:
            assert schicht and quelle
            assert sekunden > 0


class TestGegenprobe:
    """Jede Zahl einzeln verstellt — und der Verstoß, der daraus folgt."""

    def test_das_alte_verhaeltnis_aus_befund_b3_wird_abgewiesen(self) -> None:
        """30 s Routengrenze gegen 2 x 60 s Providerbudget — der Fund selbst."""
        staffel = Zeitstaffel(
            provider_lauf_sekunden=60.0,
            provider_versuche=2,
            routengrenze_sekunden=30.0,
            long_poll_warten_sekunden=WARTEGRENZE,
            long_poll_zuschlag_sekunden=LONG_POLL_ZUSCHLAG_SECONDS,
            tool_fenster_sekunden=TOOL_FENSTER_SECONDS,
        )

        gruende = staffel.verstoesse()

        assert len(gruende) == 1
        assert "Providerbudget 120 s" in gruende[0]
        assert "504 request_timeout" in gruende[0]

    def test_ein_providerbudget_ueber_der_wartegrenze_faellt_auf(self) -> None:
        staffel = Zeitstaffel(
            provider_lauf_sekunden=200.0,
            provider_versuche=2,
            routengrenze_sekunden=290.0,
            long_poll_warten_sekunden=WARTEGRENZE,
            long_poll_zuschlag_sekunden=LONG_POLL_ZUSCHLAG_SECONDS,
            tool_fenster_sekunden=TOOL_FENSTER_SECONDS,
        )

        gruende = " ".join(staffel.verstoesse())

        assert "Wartegrenze der Regel Z" in gruende
        assert "Routengrenze 290 s ist groesser" in gruende
        # Seit Auftrag 29a nennt die Meldung die **Obergrenze eines Solves** und
        # nicht mehr nur das Providerbudget: Sie ist die Zahl, die die
        # Wartegrenze wirklich reissen kann (Host-Review 29, B-3).
        assert "Obergrenze eines Solves 400 s" in gruende

    def test_die_routengrenze_dicht_unter_der_wartegrenze_faellt_auf(self) -> None:
        """**Der Fall, der bis Auftrag 29a durchging** (Host-Review 29, B-3).

        `request_timeout_seconds = 180` neben `solution_wait_seconds = 170`:
        Jede einzelne Zahl liegt in ihrem Bereich, das Providerbudget (150 s)
        liegt unter beiden — die alte Regel `Providerbudget ≤ Wartegrenze` sah
        nichts. Trotzdem kann ein Solve mit einem 30-s-Wartehinweis nach 180 s
        enden, also **nach** der Wartegrenze: Der Agent bekommt `pending`,
        obwohl das Ergebnis Sekunden spaeter da ist.

        Die Kette im Modulkopf verlangt `Routengrenze < Wartegrenze` seit
        Auftrag 25a. Geprueft wird sie erst jetzt.
        """
        staffel = Zeitstaffel(
            provider_lauf_sekunden=75.0,
            provider_versuche=2,
            routengrenze_sekunden=180.0,
            long_poll_warten_sekunden=170.0,
            long_poll_zuschlag_sekunden=LONG_POLL_ZUSCHLAG_SECONDS,
            tool_fenster_sekunden=TOOL_FENSTER_SECONDS,
        )

        # Die Zahlen selbst sind unauffaellig: Das Providerbudget liegt unter
        # beiden Grenzen, die alte Regel haette geschwiegen.
        assert staffel.providerbudget_sekunden == 150.0
        assert staffel.providerbudget_sekunden <= staffel.long_poll_warten_sekunden

        gruende = " ".join(staffel.verstoesse())

        assert "Obergrenze eines Solves 180 s" in gruende
        assert "Wartegrenze der Regel Z" in gruende

    def test_die_gegenrichtung_eine_ordnung_die_haelt_meldet_nichts(self) -> None:
        """Ohne sie bewiese die Regel nur, dass sie alles ablehnt.

        Dieselben Zahlen, die Wartegrenze eine Sekunde ueber der Obergrenze:
        Das ist die knappste Staffel, die noch zulaessig ist.
        """
        staffel = Zeitstaffel(
            provider_lauf_sekunden=75.0,
            provider_versuche=2,
            routengrenze_sekunden=180.0,
            long_poll_warten_sekunden=181.0,
            long_poll_zuschlag_sekunden=LONG_POLL_ZUSCHLAG_SECONDS,
            tool_fenster_sekunden=TOOL_FENSTER_SECONDS,
        )

        assert staffel.solve_obergrenze_sekunden == 180.0
        assert staffel.verstoesse() == []

    def test_eine_long_poll_grenze_ueber_dem_toolfenster_faellt_auf(self) -> None:
        """Sonst wäre der Fehler nur verschoben: Dann liefe ElevenLabs ins Timeout."""
        staffel = Zeitstaffel(
            provider_lauf_sekunden=1.0,
            provider_versuche=2,
            routengrenze_sekunden=10.0,
            long_poll_warten_sekunden=290.0,
            long_poll_zuschlag_sekunden=20.0,
            tool_fenster_sekunden=TOOL_FENSTER_SECONDS,
        )

        gruende = " ".join(staffel.verstoesse())

        assert "Tool-Fenster" in gruende

    def test_eine_wartegrenze_ohne_zuschlag_faellt_auf(self) -> None:
        staffel = Zeitstaffel(
            provider_lauf_sekunden=1.0,
            provider_versuche=2,
            routengrenze_sekunden=10.0,
            long_poll_warten_sekunden=240.0,
            long_poll_zuschlag_sekunden=0.0,
            tool_fenster_sekunden=TOOL_FENSTER_SECONDS,
        )

        gruende = " ".join(staffel.verstoesse())

        assert "keinen Zuschlag" in gruende

    @pytest.mark.parametrize("wert", [0.0, -1.0, TOOL_FENSTER_SECONDS + 1.0])
    def test_ein_wert_ausserhalb_seines_bereichs_faellt_auf(self, wert: float) -> None:
        """Grundsatz K: Jede Konfigurationszahl hat einen geprüften Wertebereich.

        Der Bereich steht in `GRENZEN` und zieht mit Auftrag 27 in die Spalten
        `min`/`max` der `config`-Tabelle. Er wird hier schon geprüft, damit der
        Umzug ein Kopiervorgang ist.
        """
        unten, oben = GRENZEN["request_timeout_seconds"]
        assert not (unten <= wert <= oben)

        staffel = Zeitstaffel(
            provider_lauf_sekunden=1.0,
            provider_versuche=2,
            routengrenze_sekunden=wert,
            long_poll_warten_sekunden=WARTEGRENZE,
            long_poll_zuschlag_sekunden=LONG_POLL_ZUSCHLAG_SECONDS,
            tool_fenster_sekunden=TOOL_FENSTER_SECONDS,
        )

        assert any("request_timeout_seconds" in grund for grund in staffel.verstoesse())

    def test_null_versuche_faellt_auf(self) -> None:
        """Ein Providerbudget von 0 s bestünde die Ordnungsprüfung sonst mühelos."""
        staffel = Zeitstaffel(
            provider_lauf_sekunden=1.0,
            provider_versuche=0,
            routengrenze_sekunden=10.0,
            long_poll_warten_sekunden=WARTEGRENZE,
            long_poll_zuschlag_sekunden=LONG_POLL_ZUSCHLAG_SECONDS,
            tool_fenster_sekunden=TOOL_FENSTER_SECONDS,
        )

        assert any("MAX_PROVIDER_ATTEMPTS" in grund for grund in staffel.verstoesse())


class TestDerStartabbruch:
    """Die Ordnung ist nicht nur geprüft, sie verhindert den Start."""

    def test_die_staffel_wirft_bei_verdrehter_ordnung(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        konfiguriere(eingerichteter_pfad, oracle__timeout_seconds=120.0)

        with pytest.raises(ZeitstaffelError) as fehler:
            staffel_aus(eingerichteter_pfad)

        assert "Providerbudget" in str(fehler.value)

    def test_create_app_bricht_ab_statt_falsch_zu_antworten(
        self,
        settings: Settings,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        eingerichteter_pfad: pathlib.Path,
    ) -> None:
        """Ein Startabbruch in **jeder** Umgebung, nicht nur in production.

        Eine Wildcard-CORS-Regel ist lokal harmlos. Eine verdrehte Zeitstaffel
        ist es nicht: Der Host antwortet damit immer mit einem Transportfehler,
        wo er einen Fachzustand kennt.
        """
        konfiguriere(eingerichteter_pfad, oracle__timeout_seconds=120.0)

        with pytest.raises(ZeitstaffelError):
            create_app(settings, clock=clock, id_factory=id_factory)

    def test_die_geprueften_zahlen_stehen_an_der_app(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """Gegenprobe: Bei gültiger Staffel startet die App und trägt sie mit.

        Ohne diesen Nachweis wäre der Test oben auch dann grün, wenn
        `create_app()` grundsätzlich abbräche.
        """
        app = create_app(settings, clock=clock, id_factory=id_factory)

        staffel: Zeitstaffel = app.state.zeitstaffel
        assert staffel.verstoesse() == []
        assert staffel.routengrenze_sekunden == 180.0

    def test_die_middleware_bekommt_genau_diese_zahlen(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """Die Staffel ist nicht Zierde: Sie ist die Zeitgrenze der Kette.

        Geprüft an der gebauten Middlewarekette, nicht am Aufrufargument — sonst
        stünde nur da, dass die Factory eine Zahl weiterreicht, die anschließend
        niemand benutzt.
        """
        from app.core.middleware import TimeoutMiddleware
        from app.oracle.router_agent import ORACLE_SOLUTION_PATH

        app = create_app(settings, clock=clock, id_factory=id_factory)
        staffel: Zeitstaffel = app.state.zeitstaffel

        schicht = next(
            eintrag
            for eintrag in app.user_middleware
            if eintrag.cls is TimeoutMiddleware
        )
        gebaut = TimeoutMiddleware(app, **schicht.kwargs)

        assert gebaut.grenze_fuer("/api/exercises") == staffel.routengrenze_sekunden
        assert (
            gebaut.grenze_fuer(ORACLE_SOLUTION_PATH)
            == staffel.long_poll_routengrenze_sekunden
        )
