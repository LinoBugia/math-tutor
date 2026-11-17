"""Die Zeitstaffel-Ordnung greift beim Lesen aus der Tabelle (Kriterium 8).

## Warum das ein eigener Nachweis ist

`tests/oracle/test_zeitschichten.py` prueft die Ordnung ueber `Settings` — also
ueber Zahlen, die zwischen zwei Starts nicht wechseln koennen. Seit Grundsatz K
stehen sie in einer Tabelle und wechseln sehr wohl, ohne dass jemand neu
startet. Ein Startabbruch allein waere ab da eine Zusage, die genau in dem
Moment nicht mehr gilt, in dem sie gebraucht wird.

Deshalb steht hier die Gegenprobe, die Auftrag 27 §3.3 verlangt: **eine Zeile so
setzen, dass die Kette bricht, und nachweisen, dass es auffaellt.**

## Zwei Ebenen, absichtlich getrennt

Der **Wertebereich** je Zeile gehoert der Konfiguration
(`tests/storage/test_konfiguration.py`); die **Ordnung** zwischen den Zeilen
gehoert hierher. Eine einzelne Zeile kann nicht ausdruecken, dass das
Providerbudget unter der Routengrenze liegen muss — und eine Ordnungspruefung
kann nicht ausdruecken, dass 100000 Sekunden keine Zeitgrenze sind.
"""

from __future__ import annotations

import pytest

from app.oracle.zeitschichten import (
    LONG_POLL_ZUSCHLAG_SECONDS,
    TOOL_FENSTER_SECONDS,
    ZeitstaffelError,
    zeitstaffel_aus_konfiguration,
)
from app.storage.datenbank import Datenbank
from app.storage.konfiguration import Konfiguration, KonfigurationsError, setze
from tests.conftest import JETZT

#: Die Staffel, wie sie am 2026-09-04 abgenommen wurde (Bericht 25a).
ABGENOMMENE_STAFFEL = (75.0, 150.0, 180.0, 240.0, 255.0, 300.0)


def staffel_aus(datenbank: Datenbank) -> object:
    return zeitstaffel_aus_konfiguration(Konfiguration(datenbank))


class TestDieVorgabenAusDerTabelleSindDieAbgenommenen:
    def test_die_zahlen_stimmen_mit_der_abnahme_ueberein(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        staffel = zeitstaffel_aus_konfiguration(Konfiguration(konfigurierte_datenbank))

        assert (
            staffel.provider_lauf_sekunden,
            staffel.providerbudget_sekunden,
            staffel.routengrenze_sekunden,
            staffel.long_poll_warten_sekunden,
            staffel.long_poll_routengrenze_sekunden,
            staffel.tool_fenster_sekunden,
        ) == ABGENOMMENE_STAFFEL

    def test_die_settings_tragen_keine_zeitzahl_mehr(self) -> None:
        """Nachfolger von `test_die_tabelle_liefert_dieselbe_staffel_wie_die_settings`.

        Der Bruecktest von Auftrag 27 hielt fest, dass Tabelle und Settings
        dasselbe ergeben, **solange beide Wege nebeneinander stehen**. Seit
        Auftrag 28 steht nur noch einer: `zeitstaffel_fuer(settings)` ist
        entfallen, und die Felder in `Settings` sind es auch.

        Damit wird hier die **Nachfolgeeigenschaft** geprueft — es gibt keine
        zweite Quelle mehr. Ein Test, der die Gleichheit weiter behauptete,
        haette keinen Gegenstand; einer, der nur „die Tabelle liefert Zahlen"
        sagte, saehe nicht, wenn jemand die Settingsfelder zurueckbaut.
        """
        from app.core.config import Settings

        felder = set(Settings.model_fields)

        for verboten in (
            "request_timeout_seconds",
            "rate_limit_window_seconds",
            "rate_limit_global_requests",
            "rate_limit_session_requests",
            "max_concurrent_long_polls",
            "max_concurrent_long_polls_per_session",
            "max_provider_runs_per_window",
            "provider_run_window_seconds",
        ):
            assert verboten not in felder, verboten

        from app.core.config import OracleProviderSettings

        assert "timeout_seconds" not in set(OracleProviderSettings.model_fields)

    def test_das_toolfenster_kommt_nicht_aus_der_tabelle(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Der Wert gehoert ElevenLabs (Bericht 25a §14.1).

        Ihn verstellbar zu machen hiesse, eine Tatsache zur Meinung zu erklaeren.
        """
        zeilen = {zeile.key for zeile in Konfiguration(konfigurierte_datenbank).alle_zeilen()}

        assert not [key for key in zeilen if "tool" in key]
        assert (
            zeitstaffel_aus_konfiguration(
                Konfiguration(konfigurierte_datenbank)
            ).tool_fenster_sekunden
            == TOOL_FENSTER_SECONDS
        )


class TestDieOrdnungBrichtBeimLesen:
    """Kriterium 8: die Gegenprobe, Zeile fuer Zeile."""

    def test_ein_zu_grosses_providerbudget_faellt_auf(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Der Fall aus Befund B-3, jetzt aus der Tabelle heraus.

        75 s x 3 Versuche = 225 s liegen ueber der Routengrenze von 180 s. Jede
        Zahl fuer sich ist zulaessig; ihre Ordnung ist es nicht.
        """
        setze(konfigurierte_datenbank, "max_provider_attempts", "3", jetzt=JETZT)

        with pytest.raises(ZeitstaffelError, match="Providerbudget"):
            staffel_aus(konfigurierte_datenbank)

    def test_eine_zu_kleine_routengrenze_faellt_auf(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        setze(konfigurierte_datenbank, "request_timeout_seconds", "100", jetzt=JETZT)

        with pytest.raises(ZeitstaffelError, match="Routengrenze"):
            staffel_aus(konfigurierte_datenbank)

    def test_eine_zu_kleine_wartegrenze_faellt_auf(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Sonst kann ein Hintergrund-Solve im Long-Poll nicht fertig werden."""
        setze(konfigurierte_datenbank, "solution_wait_seconds", "100", jetzt=JETZT)

        with pytest.raises(ZeitstaffelError, match="Wartegrenze"):
            staffel_aus(konfigurierte_datenbank)

    def test_ein_zu_grosser_zuschlag_reisst_das_toolfenster(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Dann laeuft ElevenLabs in sein eigenes Timeout und Regel Z ins Leere."""
        setze(konfigurierte_datenbank, "long_poll_zuschlag_seconds", "60", jetzt=JETZT)

        with pytest.raises(ZeitstaffelError, match="Tool-Fenster"):
            staffel_aus(konfigurierte_datenbank)

    def test_die_zurueckgespielte_zeile_stellt_die_ordnung_wieder_her(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Die Rueckspielung der Gegenprobe, im Test statt nur im Bericht."""
        setze(konfigurierte_datenbank, "max_provider_attempts", "3", jetzt=JETZT)
        with pytest.raises(ZeitstaffelError):
            staffel_aus(konfigurierte_datenbank)

        setze(konfigurierte_datenbank, "max_provider_attempts", "2", jetzt=JETZT)

        staffel = zeitstaffel_aus_konfiguration(Konfiguration(konfigurierte_datenbank))
        assert staffel.verstoesse() == []

    def test_ein_wert_ausserhalb_seines_bereichs_faellt_vorher_auf(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Zwei Ebenen: Bereich zuerst, Ordnung danach.

        Ein `KonfigurationsError` und kein `ZeitstaffelError` — die Zeile ist
        schon fuer sich unbrauchbar, und der Aufrufer soll erfahren, welche.
        """
        setze(konfigurierte_datenbank, "oracle.timeout_seconds", "5000", jetzt=JETZT)

        with pytest.raises(KonfigurationsError, match=r"oracle\.timeout_seconds"):
            staffel_aus(konfigurierte_datenbank)

    def test_eine_fehlende_zeile_faellt_auf(self, konfigurierte_datenbank: Datenbank) -> None:
        konfigurierte_datenbank.ausfuehren(
            "DELETE FROM config WHERE key = 'solution_wait_seconds'"
        )

        with pytest.raises(KonfigurationsError, match="solution_wait_seconds"):
            staffel_aus(konfigurierte_datenbank)


class TestDieKonstantenSindMitgezogen:
    def test_der_zuschlag_steht_in_der_tabelle_und_im_code_gleich(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Bis Auftrag 28 gibt es beide Quellen — sie duerfen nicht auseinanderlaufen."""
        aus_tabelle = Konfiguration(konfigurierte_datenbank).zahl("long_poll_zuschlag_seconds")

        assert aus_tabelle == LONG_POLL_ZUSCHLAG_SECONDS

    def test_die_versuchszahl_steht_in_der_tabelle_und_im_code_gleich(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        from app.oracle.provider_runner import MAX_PROVIDER_ATTEMPTS

        assert (
            Konfiguration(konfigurierte_datenbank).ganzzahl("max_provider_attempts")
            == MAX_PROVIDER_ATTEMPTS
        )

    def test_die_wartegrenze_der_zeile_landet_in_der_staffel(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Bis Auftrag 29 hielt dieser Test **zwei** Zahlen gegeneinander.

        Die zweite war `MAX_SOLUTION_WAIT_SECONDS` in `app/oracle/service.py` —
        eine Konstante neben der Tabellenzeile, also genau die doppelte
        Wahrheit, die Grundsatz K ausschliesst. Sie ist mit dem alten Modul B
        entfallen. Was bleibt und was zaehlt: Die Zahl der Zeile kommt in der
        Staffel an, und die Staffel ist die einzige Lesestelle.
        """
        konfiguration = Konfiguration(konfigurierte_datenbank)
        staffel = zeitstaffel_aus_konfiguration(konfiguration)

        assert staffel.long_poll_warten_sekunden == konfiguration.zahl(
            "solution_wait_seconds"
        )
