"""Grundsatz K, zweiter Teil (Auftrag 27 §3.3, Kriterium 7).

Die Zusage lautet: **Jede** `config`-Zeile hat einen geprueften Wertebereich, und
ein Wert ausserhalb fuehrt zu lautem Abbruch, nie zu stillem Ersatzverhalten.
Kriterium 7 verlangt dafuer ausdruecklich „fuer jede Zeile ein Test, nicht nur
fuer eine Beispielzeile".

Deshalb sind die Tests hier **ueber `ZEILEN` parametrisiert** und nicht von Hand
aufgezaehlt. Eine Handliste waere schon beim naechsten Schluessel unvollstaendig,
und niemand saehe es: Genau die Zeile, die jemand neu und unbedacht hinzufuegt,
haette dann keinen Test. Ein zusaetzlicher Test prueft, dass die Parametrisierung
wirklich den ganzen Bestand erfasst — sonst waere sie ueber einer leeren Menge
gruen.
"""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.storage.datenbank import Datenbank
from app.storage.konfiguration import (
    BEKANNTE_TYPEN,
    ZEILEN,
    Konfiguration,
    KonfigurationsError,
    Zeilenbestand,
    lege_vorgaben_an,
    setze,
    ziehe_grenzen_nach,
)
from tests.conftest import JETZT

#: Die Zeilen, ueber die parametrisiert wird — als Liste, damit `ids` lesbar sind.
BESTAND = sorted(ZEILEN.values(), key=lambda eintrag: eintrag.key)
SCHLUESSEL = [eintrag.key for eintrag in BESTAND]


def unzulaessig_zu_gross(eintrag: Zeilenbestand) -> str:
    """Ein Wert, der garantiert ueber dem zulaessigen Bereich liegt."""
    if eintrag.ist_aufzaehlung:
        return "ein-wert-den-es-nicht-gibt"
    assert eintrag.maximum is not None
    if eintrag.value_type == "str":
        return "x" * (int(eintrag.maximum) + 1)
    if eintrag.value_type == "int":
        return str(int(eintrag.maximum) + 1)
    return f"{eintrag.maximum + 1:g}"


def unzulaessig_zu_klein(eintrag: Zeilenbestand) -> str | None:
    """Ein Wert unter dem Bereich — oder `None`, wo es keinen gibt."""
    if eintrag.ist_aufzaehlung:
        return None
    assert eintrag.minimum is not None
    if eintrag.value_type == "str":
        return None if eintrag.minimum <= 0 else ""
    if eintrag.value_type == "int":
        return str(int(eintrag.minimum) - 1)
    return f"{eintrag.minimum / 2:g}" if eintrag.minimum > 0 else str(eintrag.minimum - 1)


#: Zeilen, die sich ueberhaupt unterschreiten lassen. Welche fehlen und warum,
#: steht in `test_welche_zeilen_keine_unterschreitung_haben_steht_hier`.
MIT_UNTERGRENZE = [eintrag for eintrag in BESTAND if unzulaessig_zu_klein(eintrag) is not None]
MIT_UNTERGRENZE_IDS = [eintrag.key for eintrag in MIT_UNTERGRENZE]


class TestDerBestandIstVollstaendig:
    """Ohne diese Klasse waeren die Parametrisierungen unten stumm."""

    def test_es_gibt_ueberhaupt_zeilen_zu_pruefen(self) -> None:
        assert len(BESTAND) >= 15

    def test_es_gibt_ueberhaupt_zeilen_mit_untergrenze(self) -> None:
        """`MIT_UNTERGRENZE` ist abgeleitet — und deshalb genauso stumm zu machen.

        Eine Aenderung an `unzulaessig_zu_klein()` koennte die Liste leeren, ohne
        dass `BESTAND` schrumpft; die Parametrisierungen darueber verschwaenden
        dann lautlos (Auftrag 28a §2).
        """
        assert len(MIT_UNTERGRENZE) >= 15

    def test_die_vorgaben_legen_genau_den_bestand_an(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        zeilen = {zeile.key for zeile in Konfiguration(konfigurierte_datenbank).alle_zeilen()}

        assert zeilen == set(ZEILEN)

    def test_jede_zeile_hat_einen_bekannten_typ(self) -> None:
        for eintrag in BESTAND:
            assert eintrag.ist_aufzaehlung or eintrag.value_type in BEKANNTE_TYPEN

    def test_jede_nichtaufzaehlung_hat_beide_grenzen(self) -> None:
        """Eine Zeile ohne Bereich waere eine Zeile ohne Pruefung."""
        for eintrag in BESTAND:
            if eintrag.ist_aufzaehlung:
                assert eintrag.minimum is None and eintrag.maximum is None
            else:
                assert eintrag.minimum is not None and eintrag.maximum is not None

    def test_jede_vorgabe_liegt_in_ihrem_eigenen_bereich(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Eine Vorgabe, die ihren Bereich verletzt, waere ein Start, der nie geht."""
        assert Konfiguration(konfigurierte_datenbank).verstoesse() == []


class TestJedeZeileHatEinenGeprueftenWertebereich:
    """Kriterium 7, je Zeile."""

    @pytest.mark.parametrize("eintrag", BESTAND, ids=SCHLUESSEL)
    def test_die_vorgabe_laesst_sich_lesen(
        self, konfigurierte_datenbank: Datenbank, eintrag: Zeilenbestand
    ) -> None:
        Konfiguration(konfigurierte_datenbank).lies(eintrag.key)

    @pytest.mark.parametrize("eintrag", BESTAND, ids=SCHLUESSEL)
    def test_ein_zu_grosser_wert_wird_laut_abgewiesen(
        self, konfigurierte_datenbank: Datenbank, eintrag: Zeilenbestand
    ) -> None:
        setze(
            konfigurierte_datenbank,
            eintrag.key,
            unzulaessig_zu_gross(eintrag),
            jetzt=JETZT,
        )
        konfiguration = Konfiguration(konfigurierte_datenbank)

        with pytest.raises(KonfigurationsError, match=eintrag.key):
            konfiguration.lies(eintrag.key)
        assert any(eintrag.key in grund for grund in konfiguration.verstoesse())

    @pytest.mark.parametrize("eintrag", MIT_UNTERGRENZE, ids=MIT_UNTERGRENZE_IDS)
    def test_ein_zu_kleiner_wert_wird_laut_abgewiesen(
        self, konfigurierte_datenbank: Datenbank, eintrag: Zeilenbestand
    ) -> None:
        zu_klein = unzulaessig_zu_klein(eintrag)
        assert zu_klein is not None  # nach Konstruktion der Liste
        setze(konfigurierte_datenbank, eintrag.key, zu_klein, jetzt=JETZT)

        with pytest.raises(KonfigurationsError, match=eintrag.key):
            Konfiguration(konfigurierte_datenbank).lies(eintrag.key)

    def test_welche_zeilen_keine_unterschreitung_haben_steht_hier(self) -> None:
        """Kein `skip`, sondern eine benannte Ausnahmeliste.

        Ein uebersprungener Test sieht in der Zusammenfassung aus wie ein
        bestandener und sagt nichts darueber, **warum** er nicht lief — genau die
        stumme Luecke, gegen die Auftrag 22a angetreten ist. Zwei Zeilen koennen
        ihren Bereich nach unten nicht verletzen, und beide aus einem Grund, der
        hier steht:

        * `oracle.branch` ist eine Aufzaehlung; ihr Bereich ist ihr Vokabular,
          und ein fremder Wert wird in `TestDieAufzaehlung` geprueft.
        * `oracle.model` darf leer sein, solange der Zweig `replay` laeuft —
          die leere Zeichenkette ist ihr Minimum, nicht ihre Verletzung.
        * `reconsult.revise_curated` (order 46 §7) is an enumeration like
          `oracle.branch`, and for the same reason has no "below".
        * `elevenlabs.agent_id` (order 54) may be empty for the reason
          `oracle.model` may: the empty string means "not set", and the routes
          name the row. Its other way out of its range is its **form** — a
          pattern — and that is driven in
          `tests/integration/test_tutor_access.py`. Until order 56c
          `tts.voice_id` and `tts.model_id` stood here for the same reason; the
          rows are gone, the voice is the agent's.
        * `symbols.base_symbols` (order 49 §2) may be empty: no base symbols is
          a choice the operator has. Its ways out of its range are its form and
          what the catalog holds — driven in
          `tests/storage/test_symbol_palette_rows.py`.
        * `symbols.stage_rule` (order 49 §2) is an enumeration like
          `oracle.branch`.
        """
        ohne = {eintrag.key for eintrag in BESTAND if unzulaessig_zu_klein(eintrag) is None}

        assert ohne == {
            "oracle.branch",
            "oracle.model",
            "reconsult.revise_curated",
            "elevenlabs.agent_id",
            "symbols.base_symbols",
            "symbols.stage_rule",
        }

    @pytest.mark.parametrize("eintrag", BESTAND, ids=SCHLUESSEL)
    def test_kein_wert_wird_still_ersetzt(
        self, konfigurierte_datenbank: Datenbank, eintrag: Zeilenbestand
    ) -> None:
        """Die eigentliche Aussage: keine Ausweichzahl, sondern ein Abbruch.

        Ein Leser, der bei einem unbrauchbaren Wert die Vorgabe zurueckgaebe,
        waere die bequemere Art, das System kaputtzumachen — der Betrieb liefe
        mit einer Zahl, die niemand konfiguriert hat.
        """
        setze(konfigurierte_datenbank, eintrag.key, "voelliger-unsinn", jetzt=JETZT)

        try:
            gelesen = Konfiguration(konfigurierte_datenbank).lies(eintrag.key)
        except KonfigurationsError:
            return
        # Nur ein freier Text darf „voelliger-unsinn" ueberhaupt annehmen —
        # und dann ist es sein Wert und kein Ersatz.
        assert eintrag.value_type == "str"
        assert gelesen == "voelliger-unsinn"


class TestDieGrenzenSindNichtMitverstellbar:
    """Die Zeile darf den Bereich verengen, nie erweitern."""

    def test_eine_zeile_darf_ihren_bereich_verengen(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        konfigurierte_datenbank.ausfuehren(
            "UPDATE config SET min = 60, max = 90 WHERE key = 'oracle.timeout_seconds'"
        )

        assert Konfiguration(konfigurierte_datenbank).zahl("oracle.timeout_seconds") == 75.0

        setze(konfigurierte_datenbank, "oracle.timeout_seconds", "120", jetzt=JETZT)
        with pytest.raises(KonfigurationsError, match=r"\[60, 90\]"):
            Konfiguration(konfigurierte_datenbank).zahl("oracle.timeout_seconds")

    def test_eine_zeile_darf_ihren_bereich_nicht_erweitern(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Sonst waere die Pruefung von dem mitverstellbar, den sie pruefen soll."""
        konfigurierte_datenbank.ausfuehren(
            "UPDATE config SET max = 100000 WHERE key = 'oracle.timeout_seconds'"
        )

        with pytest.raises(KonfigurationsError, match="verengen, nicht erweitern"):
            Konfiguration(konfigurierte_datenbank).zahl("oracle.timeout_seconds")

    def test_eine_zeile_ohne_grenzen_ist_ein_fehler(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        konfigurierte_datenbank.ausfuehren(
            "UPDATE config SET min = NULL, max = NULL WHERE key = 'request_timeout_seconds'"
        )

        with pytest.raises(KonfigurationsError, match="ohne Bereich"):
            Konfiguration(konfigurierte_datenbank).zahl("request_timeout_seconds")

    def test_ein_verdrehter_bereich_ist_ein_fehler(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        konfigurierte_datenbank.ausfuehren(
            "UPDATE config SET min = 200, max = 10 WHERE key = 'request_timeout_seconds'"
        )

        with pytest.raises(KonfigurationsError, match="kein Wert zulaessig"):
            Konfiguration(konfigurierte_datenbank).zahl("request_timeout_seconds")

    def test_ein_gefaelschter_typ_wird_bemerkt(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        konfigurierte_datenbank.ausfuehren(
            "UPDATE config SET value_type = 'str' WHERE key = 'max_provider_attempts'"
        )

        with pytest.raises(KonfigurationsError, match="value_type"):
            Konfiguration(konfigurierte_datenbank).ganzzahl("max_provider_attempts")


class TestDieAufzaehlung:
    """Der Wertebereich einer Aufzaehlung ist ihr Vokabular."""

    def test_das_vokabular_gilt(self, konfigurierte_datenbank: Datenbank) -> None:
        assert Konfiguration(konfigurierte_datenbank).auswahl("oracle.branch") == "replay"

        setze(konfigurierte_datenbank, "oracle.branch", "anthropic", jetzt=JETZT)
        assert Konfiguration(konfigurierte_datenbank).auswahl("oracle.branch") == "anthropic"

    def test_ein_fremder_zweig_wird_abgewiesen(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Der einzige Schalter, der Geld kostet — ein Tippfehler darf nicht laufen."""
        setze(konfigurierte_datenbank, "oracle.branch", "anthropc", jetzt=JETZT)

        with pytest.raises(KonfigurationsError, match="replay, anthropic"):
            Konfiguration(konfigurierte_datenbank).auswahl("oracle.branch")

    def test_eine_aufzaehlung_mit_grenzen_ist_ein_fehler(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        konfigurierte_datenbank.ausfuehren(
            "UPDATE config SET min = 0, max = 1 WHERE key = 'oracle.branch'"
        )

        with pytest.raises(KonfigurationsError, match="Vokabular"):
            Konfiguration(konfigurierte_datenbank).auswahl("oracle.branch")


class TestQuerbezuege:
    """Regeln, die eine einzelne Zeile nicht ausdruecken kann."""

    def test_der_echte_zweig_verlangt_ein_modell(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        setze(konfigurierte_datenbank, "oracle.branch", "anthropic", jetzt=JETZT)

        gruende = Konfiguration(konfigurierte_datenbank).verstoesse()

        assert any("oracle.model-Kennung" in grund for grund in gruende)

    def test_ein_latest_alias_wird_abgewiesen(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Ein Alias wechselt das Modell, ohne dass jemand etwas aendert."""
        setze(konfigurierte_datenbank, "oracle.model", "claude-x-latest", jetzt=JETZT)

        assert any(
            "latest-Alias" in grund
            for grund in Konfiguration(konfigurierte_datenbank).verstoesse()
        )

    def test_der_replay_zweig_darf_ohne_modell_laufen(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        assert Konfiguration(konfigurierte_datenbank).text("oracle.model") == ""
        assert Konfiguration(konfigurierte_datenbank).verstoesse() == []


class TestFehlendeUndFremdeZeilen:
    def test_eine_fehlende_zeile_meldet_sich(self, konfigurierte_datenbank: Datenbank) -> None:
        konfigurierte_datenbank.ausfuehren("DELETE FROM config WHERE key = 'oracle.branch'")
        konfiguration = Konfiguration(konfigurierte_datenbank)

        assert any("'oracle.branch' fehlt" in grund for grund in konfiguration.verstoesse())
        with pytest.raises(KonfigurationsError, match="fehlt"):
            konfiguration.auswahl("oracle.branch")

    def test_eine_fremde_zeile_ist_ein_befund_und_keine_freiheit(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Sie waere eine Einstellung, die niemand liest."""
        konfigurierte_datenbank.ausfuehren(
            "INSERT INTO config (key, value, value_type, min, max, updated_at) "
            "VALUES ('erfunden', '1', 'int', 0, 9, 'jetzt')"
        )

        gruende = Konfiguration(konfigurierte_datenbank).verstoesse()

        assert any("'erfunden' ist dem Code unbekannt" in grund for grund in gruende)

    def test_setzen_legt_nichts_an(self, konfigurierte_datenbank: Datenbank) -> None:
        with pytest.raises(KonfigurationsError, match="gibt es nicht"):
            setze(konfigurierte_datenbank, "vertippt", "1", jetzt=JETZT)

    def test_vorgaben_ueberschreiben_keinen_gesetzten_wert(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Ein zweiter `init`-Lauf darf Linos Zahlen nicht zuruecksetzen."""
        setze(konfigurierte_datenbank, "max_provider_runs_per_user_window", "7", jetzt=JETZT)

        assert lege_vorgaben_an(konfigurierte_datenbank, jetzt=JETZT) == []
        assert (
            Konfiguration(konfigurierte_datenbank).ganzzahl("max_provider_runs_per_user_window")
            == 7
        )


class TestZeilenBestandIstUnveraenderlich:
    """Host-Review 27, H-4: `Final[Mapping[...]]` ist eine Zusage an mypy.

    Kein Loch im Bedrohungsmodell — wer Python im Prozess ausfuehrt, hat ohnehin
    gewonnen. Aber `ZEILEN` ist die **aeussere** der drei Ebenen, und eine Ebene,
    die sich zur Laufzeit umschreiben laesst, ist keine.
    """

    def test_der_bestand_laesst_sich_nicht_ueberschreiben(self) -> None:
        with pytest.raises(TypeError):
            ZEILEN["oracle.timeout_seconds"] = ZEILEN["request_timeout_seconds"]  # type: ignore[index]

    def test_der_bestand_laesst_sich_nicht_erweitern(self) -> None:
        with pytest.raises(TypeError):
            ZEILEN["frei_erfunden"] = ZEILEN["oracle.timeout_seconds"]  # type: ignore[index]

    def test_er_ist_trotzdem_lesbar_wie_ein_dict(self) -> None:
        """Die Gegenrichtung — sonst bewiese der Abbruch nur, dass er immer wirft."""
        assert ZEILEN["oracle.timeout_seconds"].maximum == 300.0
        # The exact count, not a floor far below it: 32 rows until migration
        # step 13 deleted the two rows of the long poll. A floor of 15 stayed
        # green over that deletion and would stay green over the next.
        assert len(ZEILEN) == 30


class TestDerReparaturwegFuerGrenzen:
    """Host-Review 27, W-4: Was passiert, wenn der Code den Bereich verengt?

    Bis 27a: Die Zeile trug weiter die alte, weitere Grenze, jeder Lesevorgang
    scheiterte laut — richtig — und **kein** mitgeliefertes Werkzeug konnte sie
    anfassen. Der Docstring von `lege_vorgaben_an()` behauptete das Gegenteil.

    Die Simulation ist dieselbe wie im Review: ein Bestand, in dem
    `max_provider_attempts` nur noch bis 3 reicht.
    """

    def verengter_bestand(self) -> dict[str, Zeilenbestand]:
        alt = ZEILEN["max_provider_attempts"]
        enger = dict(ZEILEN)
        enger["max_provider_attempts"] = Zeilenbestand(
            key=alt.key,
            value_type=alt.value_type,
            vorgabe=alt.vorgabe,
            minimum=alt.minimum,
            maximum=3,
            zweck=alt.zweck,
        )
        return enger

    def test_ohne_verengung_aendert_der_lauf_nichts(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Ein Reparaturweg, der immer etwas tut, ist keiner."""
        assert ziehe_grenzen_nach(konfigurierte_datenbank, jetzt=JETZT) == []

    def test_eine_zu_weite_grenze_wird_auf_den_code_geschnitten(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        enger = self.verengter_bestand()
        # Vorher: der Lesevorgang scheitert — die Lage aus dem Review.
        with pytest.raises(KonfigurationsError, match="verengen, nicht erweitern"):
            Konfiguration(konfigurierte_datenbank, bestand=enger).ganzzahl(
                "max_provider_attempts"
            )

        angepasst = ziehe_grenzen_nach(konfigurierte_datenbank, jetzt=JETZT, bestand=enger)

        assert [anpassung.key for anpassung in angepasst] == ["max_provider_attempts"]
        assert angepasst[0].alt == (1.0, 5.0)
        assert angepasst[0].neu == (1.0, 3.0)
        assert angepasst[0].verengung_verworfen is False
        assert (
            Konfiguration(konfigurierte_datenbank, bestand=enger).ganzzahl(
                "max_provider_attempts"
            )
            == 2
        )

    def test_eine_verengung_des_betreibers_bleibt_erhalten(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Der Betrieb darf strenger sein als der Code — auch nach der Reparatur."""
        konfigurierte_datenbank.ausfuehren(
            "UPDATE config SET min = 60, max = 90 WHERE key = 'oracle.timeout_seconds'"
        )

        assert ziehe_grenzen_nach(konfigurierte_datenbank, jetzt=JETZT) == []
        zeile = Konfiguration(konfigurierte_datenbank).zeile("oracle.timeout_seconds")
        assert (zeile.minimum, zeile.maximum) == (60.0, 90.0)

    def test_eine_zeile_ohne_bereich_bekommt_den_bereich_des_codes(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Eine Zeile ohne Bereich ist eine Zeile ohne Pruefung."""
        konfigurierte_datenbank.ausfuehren(
            "UPDATE config SET min = NULL, max = NULL WHERE key = 'request_timeout_seconds'"
        )

        angepasst = ziehe_grenzen_nach(konfigurierte_datenbank, jetzt=JETZT)

        assert [anpassung.key for anpassung in angepasst] == ["request_timeout_seconds"]
        assert angepasst[0].neu == (0.001, 300.0)
        assert Konfiguration(konfigurierte_datenbank).verstoesse() == []

    def test_eine_aufzaehlung_bekommt_wieder_keine_grenzen(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Ihr Wertebereich ist ihr Vokabular; ein Intervall stuende dort leer."""
        konfigurierte_datenbank.ausfuehren(
            "UPDATE config SET min = 0, max = 1 WHERE key = 'oracle.branch'"
        )

        angepasst = ziehe_grenzen_nach(konfigurierte_datenbank, jetzt=JETZT)

        assert [anpassung.key for anpassung in angepasst] == ["oracle.branch"]
        assert angepasst[0].neu == (None, None)
        assert Konfiguration(konfigurierte_datenbank).auswahl("oracle.branch") == "replay"

    def test_eine_verengung_ganz_ausserhalb_wird_laut_verworfen(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Schneiden allein liesse ein Intervall stehen, in dem kein Wert liegt."""
        konfigurierte_datenbank.ausfuehren(
            "UPDATE config SET min = 4, max = 5 WHERE key = 'max_provider_attempts'"
        )
        enger = self.verengter_bestand()

        angepasst = ziehe_grenzen_nach(konfigurierte_datenbank, jetzt=JETZT, bestand=enger)

        assert angepasst[0].verengung_verworfen is True
        assert angepasst[0].neu == (1.0, 3.0)
        assert "Verengung der Zeile verworfen" in str(angepasst[0])

    def test_der_wert_selbst_wird_nicht_angefasst(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Repariert wird der Bereich, nicht die Entscheidung des Betreibers."""
        setze(konfigurierte_datenbank, "max_provider_attempts", "5", jetzt=JETZT)
        enger = self.verengter_bestand()

        ziehe_grenzen_nach(konfigurierte_datenbank, jetzt=JETZT, bestand=enger)

        assert Konfiguration(konfigurierte_datenbank).zeile("max_provider_attempts").value == "5"
        with pytest.raises(KonfigurationsError, match="ausserhalb des zulaessigen Bereichs"):
            Konfiguration(konfigurierte_datenbank, bestand=enger).ganzzahl(
                "max_provider_attempts"
            )

    def test_ein_zweiter_lauf_ist_folgenlos(self, konfigurierte_datenbank: Datenbank) -> None:
        enger = self.verengter_bestand()
        ziehe_grenzen_nach(konfigurierte_datenbank, jetzt=JETZT, bestand=enger)

        assert ziehe_grenzen_nach(konfigurierte_datenbank, jetzt=JETZT, bestand=enger) == []


#: Schluessel, die es in `Settings` **und** in `config` gibt.
#:
#: Die Settings-Seite wird mit `oracle.`-Praefix geschrieben, wo der Wert im
#: eingebetteten Providerblock steht — genau so heisst der Schluessel in der
#: Tabelle. Beide Mengen werden unten aus dem Code berechnet und gegen diese
#: Aufzaehlung gehalten: Wer einen weiteren Wert doppelt fuehrt, faellt hier auf
#: und traegt ihn ein, statt ihn unbemerkt auseinanderlaufen zu lassen.
#: Seit Auftrag 28 leer: Die beiden Zeitzahlen stehen **nur noch** in der
#: Tabelle; `Settings.request_timeout_seconds` und
#: `OracleProviderSettings.timeout_seconds` sind entfallen (Grundsatz K).
UEBER_DIE_ZEITSTAFFEL: frozenset[str] = frozenset()

#: Was **heute noch** doppelt gefuehrt wird.
#:
#: Auftrag 28 hat die Doppelfuehrung fuer Zeitzahlen, Ratengrenzen, Long-Polls
#: und die Notbremse aufgeloest — die Settingsfelder sind weg, die Tabelle ist
#: die einzige Quelle. Uebrig bleiben die zwei Zeilen des Providerzweigs: Sie
#: stehen in `Settings`, weil der **Schluessel** aus der Umgebung kommen muss
#: und Zweig und Modell zu ihm gehoeren; und sie stehen in der Tabelle, weil
#: Lino sie ohne Neustart umstellen koennen soll.
DIREKT_VERGLICHEN = frozenset({"oracle.branch", "oracle.model"})


def settings_seite() -> dict[str, object]:
    """Alle Settings-Werte unter dem Namen, den die `config`-Tabelle benutzt."""
    from app.core.config import OracleProviderSettings

    settings = Settings()
    werte: dict[str, object] = {
        feld: getattr(settings, feld) for feld in Settings.model_fields if feld != "oracle"
    }
    for feld in OracleProviderSettings.model_fields:
        werte[f"oracle.{feld}"] = getattr(settings.oracle, feld)
    return werte


class TestDieDoppeltGefuehrtenZahlen:
    """Host-Review 27, H-2: fuenf Zahlen stimmten von Hand ueberein.

    Die Zeitstaffel hat fuer genau dieses Risiko einen Brueckentest
    (`test_die_tabelle_liefert_dieselbe_staffel_wie_die_settings`); diese hier
    hatten keinen. Solange beide Wege nebeneinanderstehen — der Betrieb liest die
    Settings, die Tabelle wartet auf Auftrag 28 —, laege ein Unterschied zwischen
    ihnen als **stille Verhaltensaenderung** zwischen den beiden Auftraegen.

    Mitgenommen sind ueber die fuenf des Befundes hinaus `oracle.branch` und
    `oracle.model`: Dieselbe Bauart, dasselbe Risiko, und der Zweig ist der eine
    Schalter dieser Tabelle, der Geld ausgibt.
    """

    def test_es_gibt_ueberhaupt_zahlen_zu_vergleichen(self) -> None:
        """Sonst liefe die Parametrisierung unten ueber eine leere Menge."""
        assert len(DIREKT_VERGLICHEN) == 2
        assert not UEBER_DIE_ZEITSTAFFEL

    def test_die_bruecke_deckt_jede_doppelt_gefuehrte_zeile_ab(self) -> None:
        """Berechnet statt aufgezaehlt: eine neue Doppelfuehrung faellt hier auf.

        Ohne diese Zeile waere die Liste oben eine Momentaufnahme — richtig heute
        und stumm ab dem Tag, an dem jemand eine sechste Zahl doppelt fuehrt.
        """
        doppelt = set(ZEILEN) & set(settings_seite())

        assert doppelt == DIREKT_VERGLICHEN | UEBER_DIE_ZEITSTAFFEL

    @pytest.mark.parametrize("key", sorted(DIREKT_VERGLICHEN))
    def test_die_tabelle_traegt_denselben_wert_wie_die_settings(
        self, konfigurierte_datenbank: Datenbank, key: str
    ) -> None:
        aus_der_tabelle = Konfiguration(konfigurierte_datenbank).lies(key)
        aus_den_settings = settings_seite()[key]

        # `oracle.model` ist in den Settings `None` und in der Tabelle die leere
        # Zeichenkette. Beides heisst „nicht gesetzt"; die Tabelle kennt kein
        # NULL fuer `value`, weil eine Zeile ohne Wert keine Zeile ist.
        if aus_den_settings is None:
            aus_den_settings = ""

        assert aus_der_tabelle == aus_den_settings, (
            f"{key}: Tabelle {aus_der_tabelle!r}, Settings {aus_den_settings!r}. "
            f"Solange beide Wege nebeneinanderstehen, waere der Unterschied eine "
            f"stille Verhaltensaenderung beim Umschalten in Auftrag 28."
        )

    def test_die_zeitstaffel_zahlen_sind_nicht_mehr_doppelt(self) -> None:
        """Nachfolger von `test_die_zeitstaffel_zahlen_haben_ihre_eigene_bruecke`.

        Bis Auftrag 28 gab es zwei Wege zu denselben Zahlen und deshalb eine
        Bruecke zwischen ihnen. Es gibt nur noch einen — also wird hier
        geprueft, dass der zweite wirklich fort ist, statt eine Gleichheit zu
        behaupten, die nichts mehr vergleicht.
        """
        from app.core.config import OracleProviderSettings
        from tests.baum import BAUM

        quelle = (
            BAUM / "tests" / "oracle" / "test_zeitstaffel_aus_konfiguration.py"
        ).read_text(encoding="utf-8")

        assert "def test_die_settings_tragen_keine_zeitzahl_mehr" in quelle
        assert "request_timeout_seconds" not in set(Settings.model_fields)
        assert "timeout_seconds" not in set(OracleProviderSettings.model_fields)


class TestDerKostendeckelV4:
    """V-4: je Nutzer und Zeitfenster plus global je Zeitfenster."""

    def test_die_drei_zeilen_stehen_da(self, konfigurierte_datenbank: Datenbank) -> None:
        konfiguration = Konfiguration(konfigurierte_datenbank)

        assert konfiguration.ganzzahl("max_provider_runs_per_user_window") == 40
        assert konfiguration.ganzzahl("max_provider_runs_per_window") == 200
        assert konfiguration.zahl("provider_run_window_seconds") == 3600.0

    def test_der_sitzungsdeckel_ist_ausdruecklich_nicht_dabei(self) -> None:
        """Die Oracle-Sitzung faellt mit Redesign §9.1 weg.

        Eine Zeile fuer einen Deckel, der gerade abgeschafft wird, waere Pflege
        ohne Zweck — und sie waere die Zeile, die spaeter jemand einstellt,
        obwohl sie nichts mehr tut.
        """
        assert "max_provider_runs_per_session" not in ZEILEN

    def test_der_nutzerdeckel_liegt_unter_dem_globalen(
        self, konfigurierte_datenbank: Datenbank
    ) -> None:
        """Sonst waere die Notbremse keine: Ein Nutzer erschoepfte sie allein."""
        konfiguration = Konfiguration(konfigurierte_datenbank)

        assert konfiguration.ganzzahl("max_provider_runs_per_user_window") < konfiguration.ganzzahl(
            "max_provider_runs_per_window"
        )
