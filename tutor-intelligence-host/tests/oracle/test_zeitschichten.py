"""Befund B-3: Die Ordnung der Zeitschichten, verankert als Test.

Auftrag 25a §3.4 verlangt es wörtlich: *Verankere die ORDNUNG als Test, der rot
wird, wenn jemand eine Zahl verstellt — eine Zahlenliste in der Konfiguration ist
keine Zusicherung.*

Deshalb prüft diese Datei **kein** „request_timeout ist 180". Sie prüft die
Kette:

```text
Providerlauf < Providerbudget < Routengrenze
```

— die Kette von Modul A. Bis Modul B und C entfernt wurden, ging sie weiter:
Wartegrenze der Regel Z, Routengrenze des Long-Polls, Tool-Fenster von
ElevenLabs. Die Tests dieser Glieder sind mit ihnen entfallen.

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
    TOOL_FENSTER_SECONDS,
    Zeitstaffel,
    ZeitstaffelError,
    zeitstaffel_aus_konfiguration,
)
from app.storage.datenbank import verbinde
from app.storage.konfiguration import Konfiguration
from tests.conftest import konfiguriere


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

        Als **eine** Kette geschrieben und nicht als Einzelvergleiche: So steht
        die Ordnung im Test genauso da, wie sie in `zeitschichten.py` begründet
        ist, und ein Leser sieht sofort, was gemeint ist.
        """
        staffel = staffel_aus(eingerichteter_pfad)

        assert (
            staffel.provider_lauf_sekunden
            < staffel.providerbudget_sekunden
            < staffel.routengrenze_sekunden
        )
        assert staffel.verstoesse() == []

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

    def test_die_tabelle_nennt_jede_schicht_mit_ihrer_quelle(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Für Bericht und CLI: drei Zeilen, jede mit dem Ort ihrer Zahl.

        Ohne die Quelle ist die Tabelle eine Zahlenkolonne, und wer etwas ändern
        soll, sucht sie im Quelltext zusammen.
        """
        zeilen = staffel_aus(eingerichteter_pfad).als_tabelle()

        # Sieben seit Auftrag 29a, drei seit Modul B und C entfernt wurden: Die
        # Obergrenze eines Solves, die Wartegrenze der Regel Z, die Routengrenze
        # des Long-Polls und das Tool-Fenster gingen mit ihnen.
        assert len(zeilen) == 3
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
        )

        gruende = staffel.verstoesse()

        assert len(gruende) == 1
        assert "Providerbudget 120 s" in gruende[0]
        assert "504 request_timeout" in gruende[0]

    def test_die_gegenrichtung_eine_ordnung_die_haelt_meldet_nichts(self) -> None:
        """Ohne sie bewiese die Regel nur, dass sie alles ablehnt.

        Die Routengrenze eine halbe Sekunde ueber dem Providerbudget: Das ist
        die knappste Staffel, die noch zulaessig ist — und an der Grenze selbst
        die erste, die es nicht mehr ist. (Bis Modul B und C entfernt wurden,
        stand hier die Wartegrenze eine Sekunde ueber der Obergrenze eines
        Solves.)
        """
        knapp = Zeitstaffel(
            provider_lauf_sekunden=75.0, provider_versuche=2, routengrenze_sekunden=150.5
        )
        gleich = Zeitstaffel(
            provider_lauf_sekunden=75.0, provider_versuche=2, routengrenze_sekunden=150.0
        )

        assert knapp.verstoesse() == []
        assert len(gleich.verstoesse()) == 1

    def test_a_route_limit_at_the_tool_window_is_refused(self) -> None:
        """The host's own limit lies strictly below the tool window.

        Until modules B and C were removed the long poll's chain forced that
        (`test_eine_long_poll_grenze_ueber_dem_toolfenster_faellt_auf`); the range
        of the row alone is inclusive and would let exactly 300 s through.
        """
        staffel = Zeitstaffel(
            provider_lauf_sekunden=75.0,
            provider_versuche=2,
            routengrenze_sekunden=TOOL_FENSTER_SECONDS,
        )

        gruende = staffel.verstoesse()

        assert len(gruende) == 1
        assert "tool window" in gruende[0]
        assert "TIH_REQUEST_TIMEOUT_SECONDS=300 s" in gruende[0]

    def test_counter_probe_just_below_the_tool_window_holds(self) -> None:
        staffel = Zeitstaffel(
            provider_lauf_sekunden=75.0,
            provider_versuche=2,
            routengrenze_sekunden=TOOL_FENSTER_SECONDS - 0.5,
        )

        assert staffel.verstoesse() == []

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
        )

        assert any("request_timeout_seconds" in grund for grund in staffel.verstoesse())

    def test_null_versuche_faellt_auf(self) -> None:
        """Ein Providerbudget von 0 s bestünde die Ordnungsprüfung sonst mühelos."""
        staffel = Zeitstaffel(
            provider_lauf_sekunden=1.0,
            provider_versuche=0,
            routengrenze_sekunden=10.0,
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
        # Since the cut of modules B and C `get-solution` reads the store and has
        # no limit of its own: the host-wide one holds for it too.
        assert (
            gebaut.grenze_fuer(ORACLE_SOLUTION_PATH.format(subexerciseId="sub_1"))
            == staffel.routengrenze_sekunden
        )

    def test_no_path_waits_longer_than_the_host_wide_limit(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """The app hands the middleware no path exception at all.

        Until the cut of modules B and C three paths had one: the long poll of
        rule Z and the two workshop routes that waited on it or on
        `POST /reconsult`. Said as its own statement and not as an equality over
        an empty map: the factory passes no `pfadgrenzen`, and the middleware it
        builds knows none.
        """
        from app.core.middleware import TimeoutMiddleware

        app = create_app(settings, clock=clock, id_factory=id_factory)
        schicht = next(
            eintrag for eintrag in app.user_middleware if eintrag.cls is TimeoutMiddleware
        )

        assert "pfadgrenzen" not in schicht.kwargs
        assert not TimeoutMiddleware(app, **schicht.kwargs).pfadgrenzen

    def test_counter_probe_a_path_exception_would_be_seen(
        self, settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """The same reading over a middleware that has one: it raises that path's
        limit — so the check above can tell an exception from none."""
        from app.core.middleware import TimeoutMiddleware
        from app.oracle.router_agent import ORACLE_SOLUTION_PATH

        app = create_app(settings, clock=clock, id_factory=id_factory)
        mit_ausnahme = TimeoutMiddleware(
            app, timeout_seconds=10.0, pfadgrenzen={ORACLE_SOLUTION_PATH: 99.0}
        )

        assert mit_ausnahme.pfadgrenzen
        assert mit_ausnahme.grenze_fuer(ORACLE_SOLUTION_PATH.format(subexerciseId="s")) == 99.0
        assert mit_ausnahme.grenze_fuer("/api/exercises") == 10.0
