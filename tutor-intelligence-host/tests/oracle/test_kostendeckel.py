"""**Der Kostendeckel.** Der Host ist der einzige Dienst, der Geld ausgibt.

## Seit Auftrag 29 ist es **einer** — das ist der Gegenstand dieser Datei

Bis hierher standen zwei nebeneinander: `ProviderBudget` je Oracle-Sitzung für
die Module B und C, `Nutzerdeckel` je Nutzer und Zeitfenster für Modul A und die
Einzellauf-CLI. Die Zwischenlage war benannt und befristet (Auftrag 28 §10) —
und sie hatte einen Fehler, den erst die Zusammenlegung sichtbar macht:

> **Beide führten eine eigene globale Notbremse**, beide gespeist aus derselben
> Zeile `max_provider_runs_per_window`. Wer 200 Läufe konfigurierte, bekam 400.

Geprüft wird deshalb dreierlei: dass ein Deckel **existiert**, dass er **am
einen Zugang** greift, dass er **Wiederholversuche mitzählt** — und dass eine
Überschreitung **ehrlich abgewiesen** wird statt still zu passieren. Since the
cut of modules B and C the one module that runs is module A; the cap, its rows
and its default stay as they are.

Nicht geprüft wird, ob 40 die richtige Zahl ist. Das ist eine Produktfrage und
gehört Lino; die Zahlen kommen aus der Konfiguration.

"""

from __future__ import annotations

from typing import Any

import pytest

from app.core.config import Settings
from app.core.errors import ErrorCode, HostError
from app.core.ids import SequenceIdFactory
from app.core.rate_limit import Fensterzaehler
from app.oracle.aufgabe import AufgabenModul, Dateigrenzen, Quelldatei
from app.oracle.aufgabe.datei import RAHMEN_MAX_BYTES, RAHMEN_MAX_SEITEN, RAHMEN_MEDIENTYPEN
from app.oracle.composition import baue_nutzerdeckel
from app.oracle.cost_guard import GLOBAL_REASON, NUTZER_REASON, Nutzerdeckel
from app.oracle.provider import (
    OracleProviderError,
    OracleProviderRequest,
    OracleProviderResult,
    ProviderErrorCode,
)
from app.oracle.provider_runner import ProviderGateway
from app.storage.datenbank import Datenbank
from app.storage.inhalte import Inhalte
from app.storage.konfiguration import Konfiguration
from app.storage.promptspeicher import PromptResolver
from app.storage.symbolstammdaten import Symbolstammdaten
from tests.conftest import JETZT, make_png
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import TEST_NUTZER


def enger_deckel(laeufe: int) -> Nutzerdeckel:
    """Ein Deckel, der in diesem Test wirklich greifen soll."""
    return Nutzerdeckel(je_nutzer=laeufe, je_fenster=10_000, fenster_sekunden=3600.0)


def aufgabenmodul(provider: Any, datenbank: Datenbank, deckel: Nutzerdeckel) -> AufgabenModul:
    """Modul A behind a gateway bound to `deckel` — as `build_oracle_module` binds it."""
    gateway = ProviderGateway(provider=provider, timeout_seconds=60.0).gebunden_an(
        lambda: deckel.verbrauche(TEST_NUTZER), user_id=TEST_NUTZER, subexercise_id=None
    )
    return AufgabenModul(
        gateway=gateway,
        prompts=PromptResolver(datenbank),
        stammdaten=Symbolstammdaten(datenbank),
        inhalte=Inhalte(datenbank),
        grenzen=Dateigrenzen(
            medientypen=RAHMEN_MEDIENTYPEN,
            max_bytes=RAHMEN_MAX_BYTES,
            max_seiten=RAHMEN_MAX_SEITEN,
        ),
        ids=SequenceIdFactory(),
        sprache="en",
    )


def blatt() -> Quelldatei:
    return Quelldatei(name="blatt.png", media_type="image/png", inhalt=make_png(16, 8))


# --- Das Zählwerk für sich -------------------------------------------------------


class TestFensterzaehler:
    """Er traegt seit Auftrag 29 **beide** Haelften des Deckels."""

    def test_das_fenster_laeuft_ab_und_fuellt_wieder_auf(self) -> None:
        uhr = [0.0]
        zaehler = Fensterzaehler(grenze=2, fenster_sekunden=60.0, jetzt=lambda: uhr[0])

        assert [zaehler.erlaubt("a") for _ in range(3)] == [True, True, False]

        uhr[0] = 61.0
        assert zaehler.erlaubt("a") is True

    def test_kurz_vor_der_fenstergrenze_bleibt_gesperrt(self) -> None:
        uhr = [0.0]
        zaehler = Fensterzaehler(grenze=1, fenster_sekunden=60.0, jetzt=lambda: uhr[0])
        zaehler.erlaubt("a")

        uhr[0] = 59.9

        assert zaehler.erlaubt("a") is False

    def test_aufraeumen_vergisst_abgelaufene_fenster(self) -> None:
        """Sonst waechst der Zaehler mit jedem je gesehenen Schluessel."""
        uhr = [0.0]
        zaehler = Fensterzaehler(grenze=5, fenster_sekunden=60.0, jetzt=lambda: uhr[0])
        for nummer in range(3):
            zaehler.erlaubt(f"schluessel_{nummer}")
        assert len(zaehler) == 3

        uhr[0] = 61.0

        assert zaehler.aufraeumen() == 3
        assert len(zaehler) == 0


# --- Der Deckel für sich ---------------------------------------------------------


class TestDerDeckel:
    def test_er_zaehlt_je_nutzer_und_nicht_gemeinsam(self) -> None:
        deckel = Nutzerdeckel(je_nutzer=2, je_fenster=100, fenster_sekunden=3600.0)

        deckel.verbrauche("lino")
        deckel.verbrauche("lino")
        with pytest.raises(HostError) as fehler:
            deckel.verbrauche("lino")

        # Ein anderer Nutzer ist davon unberuehrt.
        deckel.verbrauche("mira")

        assert (fehler.value.details or {})["reason"] == NUTZER_REASON
        assert fehler.value.code is ErrorCode.VALIDATION_FAILED

    def test_das_fenster_fuellt_sich_wieder_auf(self) -> None:
        """Ein Nutzer lebt laenger als eine Stunde.

        Ein Konto ohne Ende — die Form des alten Sitzungsdeckels — waere fuer
        einen Nutzer die falsche: Die erste Lerneinheit haette sein ganzes
        Kontingent verbraucht.
        """
        uhr = [0.0]
        deckel = Nutzerdeckel(
            je_nutzer=1, je_fenster=100, fenster_sekunden=60.0, jetzt=lambda: uhr[0]
        )

        deckel.verbrauche("lino")
        with pytest.raises(HostError):
            deckel.verbrauche("lino")

        uhr[0] = 61.0
        deckel.verbrauche("lino")

    def test_die_notbremse_greift_ueber_alle_nutzer(self) -> None:
        """Viele Nutzer, jeder brav — der Gesamtbetrag braucht eine eigene Grenze."""
        deckel = Nutzerdeckel(je_nutzer=100, je_fenster=2, fenster_sekunden=3600.0)

        deckel.verbrauche("a")
        deckel.verbrauche("b")
        with pytest.raises(HostError) as fehler:
            deckel.verbrauche("c")

        assert (fehler.value.details or {})["reason"] == GLOBAL_REASON
        assert fehler.value.code is ErrorCode.PROVIDER_UNAVAILABLE

    def test_ein_erschoepfter_nutzer_bucht_nicht_vom_gemeinsamen_kontingent_ab(
        self,
    ) -> None:
        """Sonst naehme ein einzelner entgleister Aufrufer allen anderen das Budget."""
        deckel = Nutzerdeckel(je_nutzer=1, je_fenster=5, fenster_sekunden=3600.0)
        deckel.verbrauche("laut")
        for _ in range(10):
            with pytest.raises(HostError):
                deckel.verbrauche("laut")

        # Die anderen vier Plaetze des Fensters sind unberuehrt geblieben.
        for nummer in range(4):
            deckel.verbrauche(f"leise_{nummer}")

        # Und danach ist das Fenster wirklich zu — die Notbremse gibt es also.
        with pytest.raises(HostError):
            deckel.verbrauche("noch_einer")

    def test_die_grenzenlage_traegt_den_richtigen_fehlercode(self) -> None:
        """Nutzerkontingent nicht wiederholbar, Notbremse wiederholbar.

        Der Unterschied ist keine Kosmetik: Ein Aufrufer darf sich auf
        `retryable` verlassen.
        """
        nutzergrenze = Nutzerdeckel(je_nutzer=0, je_fenster=10, fenster_sekunden=60.0)
        with pytest.raises(HostError) as nutzer:
            nutzergrenze.verbrauche("lino")

        notbremse = Nutzerdeckel(je_nutzer=10, je_fenster=0, fenster_sekunden=60.0)
        with pytest.raises(HostError) as global_:
            notbremse.verbrauche("lino")

        assert nutzer.value.code is ErrorCode.VALIDATION_FAILED
        assert global_.value.code is ErrorCode.PROVIDER_UNAVAILABLE


# --- Ein Deckel (Kriterium 10) -------------------------------------------------------


class TestEinDeckelFuerDenHost:
    """Der Kern von Auftrag 29 §7: aus zwei Deckeln wird einer."""

    def test_die_komposition_baut_genau_einen_deckel(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Die bauliche Aussage — geprueft am Quelltext der Komposition.

        Ein Modul, das sich seinen Deckel selbst baute, haette einen eigenen
        Prozesszaehler und damit ein eigenes Kontingent. Der Nachweis ueber das
        Verhalten steht darunter; dieser hier zeigt, **warum** es hält.
        """
        import ast
        import pathlib

        quelle = (
            pathlib.Path(__file__).parent.parent.parent
            / "app"
            / "oracle"
            / "composition.py"
        ).read_text(encoding="utf-8")
        baum = ast.parse(quelle)
        bauaufrufe = [
            knoten
            for knoten in ast.walk(baum)
            if isinstance(knoten, ast.Call)
            and isinstance(knoten.func, ast.Name)
            and knoten.func.id in {"Nutzerdeckel", "baue_nutzerdeckel"}
        ]
        in_build = [
            knoten
            for knoten in ast.walk(
                next(
                    k
                    for k in ast.walk(baum)
                    if isinstance(k, ast.FunctionDef) and k.name == "build_oracle_module"
                )
            )
            if isinstance(knoten, ast.Call)
            and isinstance(knoten.func, ast.Name)
            and knoten.func.id in {"Nutzerdeckel", "baue_nutzerdeckel"}
        ]

        assert len(in_build) == 1, "build_oracle_module baut mehr als einen Deckel."
        # Und die Klasse selbst entsteht an genau **einer** Stelle der Datei:
        # in `baue_nutzerdeckel()`. Jeder andere Aufruf waere ein zweiter
        # Prozesszaehler und damit ein zweites Kontingent.
        klassenaufrufe = [
            knoten
            for knoten in bauaufrufe
            if isinstance(knoten.func, ast.Name) and knoten.func.id == "Nutzerdeckel"
        ]
        assert len(klassenaufrufe) == 1

    async def test_ein_lauf_von_a_findet_das_verbrauchte_kontingent_vor(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Ein Lauf ist frei; wer ihn verbraucht, verbraucht ihn fuer den Host.

        Until the cut of modules B and C module A shared the quota with them; the
        statement that stays is the one cap at the gateway: a run of module A
        finds what was booked against the same user before it — by a run of the
        command line, say — and is refused before it goes out.
        """
        deckel = enger_deckel(1)
        provider = RoutedProvider()
        deckel.verbrauche(TEST_NUTZER)

        with pytest.raises(HostError):
            await aufgabenmodul(provider, eingerichtete_datenbank, deckel).erfasse(
                blatt(), jetzt=JETZT
            )

        assert provider.call_count == 0

    async def test_der_wiederholversuch_kostet_und_wird_gezaehlt(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Ein zweiter Versuch kostet genauso viel wie der erste.

        Ein Zaehler, der nur `run()`-Aufrufe zaehlte statt Providerlaeufe, saehe
        die Haelfte der moeglichen Ausgaben nicht.
        """

        class StolpertEinmal(RoutedProvider):
            def __init__(self) -> None:
                super().__init__()
                self.versuche = 0

            async def complete(
                self, request: OracleProviderRequest
            ) -> OracleProviderResult:
                self.versuche += 1
                if self.versuche == 1:
                    raise OracleProviderError(ProviderErrorCode.RATE_LIMITED)
                return await super().complete(request)

        deckel = enger_deckel(2)
        provider = StolpertEinmal()

        await aufgabenmodul(provider, eingerichtete_datenbank, deckel).erfasse(
            blatt(), jetzt=JETZT
        )

        assert provider.versuche == 2
        # Zwei Laeufe, zwei Buchungen: Der dritte findet nichts mehr vor.
        with pytest.raises(HostError):
            deckel.verbrauche(TEST_NUTZER)


# --- Ehrlich abgewiesen ----------------------------------------------------------


class TestEhrlichAbgewiesen:
    async def test_die_ablehnung_ist_kein_leerer_erfolg(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Ein Blatt ohne Inhalt waere die schlimmste aller Antworten.

        A refused run of module A ends in `HostError` — and lays down nothing.
        Until the cut this stood for module B's `failed` without a solution.
        """
        provider = RoutedProvider()

        with pytest.raises(HostError):
            await aufgabenmodul(provider, eingerichtete_datenbank, enger_deckel(0)).erfasse(
                blatt(), jetzt=JETZT
            )

        assert provider.call_count == 0
        assert Inhalte(eingerichtete_datenbank).juengste_aufgaben(10) == []


# --- Was der Deckel aus der Konfiguration liest -----------------------------------


def test_der_gebaute_deckel_nimmt_die_zahlen_aus_der_tabelle(
    eingerichtete_datenbank: Datenbank,
) -> None:
    """Grundsatz K: Die Zahlen kommen aus `config`, nicht aus `Settings`.

    Bis Auftrag 29 stand daneben ein zweiter Nachweis: `Settings` und Modul
    fuehrten dieselbe Vorgabe (`max_provider_runs_per_session`) an zwei Orten,
    und dieser Test war die Klammer darum. Das Settingsfeld ist mit dem
    Sitzungsdeckel entfallen — die Doppelfuehrung ist damit **aufgeloest** statt
    bewacht.
    """
    konfiguration = Konfiguration(eingerichtete_datenbank)
    deckel = baue_nutzerdeckel(konfiguration)

    assert deckel.grenze_je_nutzer == konfiguration.ganzzahl(
        "max_provider_runs_per_user_window"
    )
    assert "max_provider_runs_per_session" not in set(Settings.model_fields)
    assert "max_provider_runs_per_window" not in set(Settings.model_fields)


def test_kein_fachmodul_baut_sich_seinen_zugang_selbst(
    eingerichtete_datenbank: Datenbank,
) -> None:
    """Gegenprobe zu einem echten Fehler aus Auftrag 22 — auf der neuen Bauform.

    Die erste Fassung schrieb `self._budget = budget or ProviderBudget(...)`.
    Der Deckel hatte ein `__len__`; ein noch leerer war damit **falsy**, und der
    uebergebene wurde stillschweigend durch die Vorgabe ersetzt.

    Seit Auftrag 29 kann das nicht mehr passieren, und zwar strukturell: Ein
    Fachmodul bekommt einen **fertigen Zugang** und kennt den Deckel gar nicht.
    Since the cut of modules B and C module A is the one module that takes a
    gateway; it takes no cap.

    Geprueft an den Signaturen und nicht an einem Lauf: Ein Modul, das einen
    Deckel annaehme, koennte auch einen bauen.
    """
    import inspect

    parameter = set(inspect.signature(AufgabenModul.__init__).parameters)
    assert "deckel" not in parameter
    assert parameter & {"zugang", "gateway"}


def test_die_unbezahlten_gruende_decken_jede_ablehnung_ab() -> None:
    """Ein am Deckel abgewiesener Lauf darf sich nicht selbst am Leben halten.

    Er hinterlaesst eine `runs`-Zeile und kostet nichts. Zaehlte sie mit, hielte
    sich ein erreichtes Fenster durch seine eigenen Ablehnungen — und die
    Ablehnungen eines Nutzers koennten die globale Notbremse fuer alle
    ausloesen.

    Seit Auftrag 29 sind es **zwei** Gruende statt drei: `BUDGET_REASON` gehoerte
    dem Sitzungsdeckel.

    **Order 45 §6: three again, and the third is a different kind.** A run the
    gateway refused because no provider is configured never went out either
    (finding B-4 of report 44). This number turned red when the entry was added
    — as it should: widening this set is a decision about what the cost cap no
    longer sees, and it is taken here too, not only in `app/oracle/unpaid.py`.
    Why it is exactly this one and no fourth stands in
    `tests/oracle/test_unpaid_runs.py`.
    """
    from app.oracle.composition import UNBEZAHLTE_GRUENDE

    assert len(UNBEZAHLTE_GRUENDE) == 3
    assert f"validation_failed:{NUTZER_REASON}" in UNBEZAHLTE_GRUENDE
    assert f"provider_unavailable:{GLOBAL_REASON}" in UNBEZAHLTE_GRUENDE
    assert "provider_not_configured:not_configured" in UNBEZAHLTE_GRUENDE


def test_kein_zweiter_deckel_steht_mehr_im_code() -> None:
    """Die Zusammenlegung, als Abwesenheit geprueft (Kriterium 10).

    `ProviderBudget` und `Verbrauchszaehler` sind fort. Ein Test ueber ihren
    Namen ist hier ausdruecklich richtig: Die Gefahr ist nicht, dass jemand die
    Klasse zufaellig wieder erfindet, sondern dass sie beim Umbau **stehen
    bleibt** — unbenutzt, aber vorhanden, und beim naechsten Handgriff wieder
    eingehaengt.
    """
    import ast

    from tests.baum import python_dateien

    #: Gesucht wird im **Code**, nicht im Text: Die Docstrings erklaeren
    #: ausdruecklich, warum es die beiden nicht mehr gibt, und dieser Nachweis
    #: darf die Erklaerung nicht verbieten.
    fort = {"ProviderBudget", "Verbrauchszaehler"}
    treffer: list[Any] = []
    for datei in python_dateien("app", "tools"):
        baum = ast.parse(datei.read_text(encoding="utf-8"), filename=str(datei))
        for knoten in ast.walk(baum):
            if isinstance(knoten, ast.ClassDef) and knoten.name in fort:
                treffer.append((datei.name, knoten.name, "Klasse"))
            elif isinstance(knoten, ast.Name) and knoten.id in fort:
                treffer.append((datei.name, knoten.id, "Benutzung"))
            elif isinstance(knoten, ast.alias) and knoten.name in fort:
                treffer.append((datei.name, knoten.name, "Import"))

    assert not treffer, treffer
