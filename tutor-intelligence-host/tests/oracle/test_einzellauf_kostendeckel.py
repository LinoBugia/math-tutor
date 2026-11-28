"""H-6: Die Einzellauf-CLI zählt gegen denselben Kostendeckel (Auftrag 28 §8.1).

## Warum das ein eigener Nachweis ist

Der Host-Review 27 hat gemeldet: **die CLI umgeht den Kostendeckel.** Bis dahin
stand in `_baue_gateway()` wörtlich „ohne Kostenrückruf: Die Grenze ist hier der
Mensch, der den Befehl tippt." Ein Werkzeug, das die einzige Kostenbremse des
Systems umgeht, ist genau dann gefährlich, wenn es am meisten benutzt wird — und
das ist ab jetzt, in Linos Tuning-Sessions.

Auftrag 28 §8.1 hat entschieden: **Die CLI bekommt denselben Deckel.** Sie läuft
unter einer benannten `user_id` aus `cli.default_user_id`, und ihre Läufe zählen
mit.

## Übersteuern darf man — aber laut

`--ohne-deckel` gibt es, weil ein Betreiber manchmal mehr braucht als sein
Kontingent. Der Unterschied zu vorher ist, dass es **sichtbar** ist: in der
Ausgabe **und** im `runs`-Transkript. Still umgehen darf es nichts.

## Was Auftrag 28a daran korrigiert hat

Auftrag 28 hat den Deckel eingehängt, aber an der falschen Stelle gezählt: im
**Prozessspeicher**. Ein `run-modul`-Aufruf ist ein neuer Prozess, also begann
jeder bei null. Der Host-Review 28 hat es gemessen — Deckel auf 1, fünf Aufrufe,
fünf bezahlte Läufe, fünf `runs`-Zeilen, kein Fehler (W-2).

Seit Auftrag 28a zählt der Deckel über `runs`: Jede Zeile ist ein Providerlauf
und trägt seit Migrationsschritt 4 die `user_id`. Damit sehen **CLI und Route
denselben Deckel** — sie lesen dieselbe Tabelle.
"""

from __future__ import annotations

import pathlib
from datetime import UTC, datetime, timedelta

import pytest

from app.core.errors import HostError
from app.oracle.composition import UNBEZAHLTE_GRUENDE
from app.oracle.cost_guard import NUTZER_REASON
from app.storage.datenbank import verbinde
from app.storage.transkript import Laufzaehler, Transkripte
from tests.conftest import konfiguriere, make_png
from tools.oracle_dev.__main__ import EXIT_LAUF_GESCHEITERT, EXIT_OK, main
from tools.oracle_dev.einzellauf import UEBERSTEUERT_HINWEIS


@pytest.fixture(autouse=True)
def _datenbank(
    eingerichteter_pfad: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> pathlib.Path:
    monkeypatch.setenv("TIH_DB_PATH", str(eingerichteter_pfad))
    return eingerichteter_pfad


@pytest.fixture
def blatt(tmp_path: pathlib.Path) -> pathlib.Path:
    ziel = tmp_path / "blatt.png"
    ziel.write_bytes(make_png(16, 8))
    return ziel


def cli(*argv: str) -> tuple[int, str]:
    zeilen: list[str] = []
    code = main(list(argv), schreiben=zeilen.append)
    return code, "\n".join(zeilen)


class TestDerDeckelGreiftAuchInDerCli:
    def test_der_deckel_ist_am_lauf_sichtbar(
        self, eingerichteter_pfad: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        """Ohne diese Zeile waere „der Deckel gilt" eine Zusage ohne Anzeige."""
        code, text = cli("run-modul", "--modul", "a", "--datei", str(blatt))

        assert code == EXIT_OK, text
        assert "Kostendeckel         : aktiv, Nutzer lino-cli" in text

    def test_der_zweite_versuch_desselben_laufs_faellt_in_den_deckel(
        self,
        eingerichteter_pfad: pathlib.Path,
        blatt: pathlib.Path,
        tmp_path: pathlib.Path,
    ) -> None:
        """Die eine Haelfte von 12.4: **innerhalb** eines Aufrufs.

        Der Deckel steht auf 1. Eine unbrauchbare Modellantwort loest den
        Wiederholversuch aus (`MAX_PROVIDER_ATTEMPTS = 2`) — und der zweite
        Providerlauf desselben Aufrufs findet kein Kontingent mehr vor.

        **Berichtigung, Auftrag 28a.** Bis hierher stand an dieser Stelle, zwei
        getrennte CLI-Aufrufe seien „dafuer der falsche Nachweis", weil jeder
        Prozess seinen eigenen Zaehler baue. Der zweite Satz stimmte, die
        Schlussfolgerung nicht: Dass jeder Prozess bei null begann, **war** der
        Befund und nicht der Grund, ihn nicht zu pruefen (Host-Review 28, W-2).
        Die andere Haelfte steht jetzt in
        `TestDerDeckelGreiftUeberAufrufgrenzen`.
        """
        import json

        konfiguriere(eingerichteter_pfad, max_provider_runs_per_user_window=1)
        unbrauchbar = tmp_path / "unbrauchbar.json"
        unbrauchbar.write_text(json.dumps({"subexercises": []}), encoding="utf-8")

        code, text = cli(
            "run-modul",
            "--modul",
            "a",
            "--datei",
            str(blatt),
            "--antwort",
            str(unbrauchbar),
        )

        assert code == EXIT_LAUF_GESCHEITERT, text
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            zeilen = Transkripte(datenbank).letzte()

        # Zwei Zeilen: der erste Versuch (Ausgabefehler) und der zweite, der
        # gar nicht mehr hinausging.
        assert len(zeilen) == 2
        assert any(NUTZER_REASON in (zeile.error or "") for zeile in zeilen)

    def test_mit_uebersteuerung_greift_der_deckel_nicht(
        self,
        eingerichteter_pfad: pathlib.Path,
        blatt: pathlib.Path,
        tmp_path: pathlib.Path,
    ) -> None:
        """Die andere Haelfte von 12.4: Mit dem Flag geht der Lauf durch.

        Derselbe Aufruf, derselbe Deckel — nur mit `--ohne-deckel`. Keine Zeile
        traegt den Grund des Kontingents; der Lauf scheitert am
        **Ausgabefehler**, so wie er es ohne Deckel immer getan haette.

        Die Zeilenzahl wird hier ausdruecklich **nicht** geprueft: Der
        Replay-Provider hat nur eine vorbereitete Antwort, und sein
        Erschoepfungsfehler ist kein Providerfehler — er beendet die Schleife
        ohne zweite Zeile. Das ist eine Eigenschaft des Testwerkzeugs und
        gehoert nicht in eine Zusicherung ueber den Deckel.
        """
        import json

        konfiguriere(eingerichteter_pfad, max_provider_runs_per_user_window=1)
        unbrauchbar = tmp_path / "unbrauchbar.json"
        unbrauchbar.write_text(json.dumps({"subexercises": []}), encoding="utf-8")

        code, text = cli(
            "run-modul",
            "--modul",
            "a",
            "--datei",
            str(blatt),
            "--antwort",
            str(unbrauchbar),
            "--ohne-deckel",
        )

        assert code == EXIT_LAUF_GESCHEITERT, text
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            zeilen = Transkripte(datenbank).letzte()

        assert zeilen
        assert not any(NUTZER_REASON in (zeile.error or "") for zeile in zeilen)
        assert "keine_teilaufgabe" in (zeilen[0].error or "")
        assert UEBERSTEUERT_HINWEIS in " ".join(zeilen[0].notes)

    def test_ein_erschoepfter_deckel_verhindert_den_lauf(
        self, eingerichteter_pfad: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        """Der Deckel steht auf 1; zwei Laeufe im selben Prozess ergeben einen.

        Der zweite Lauf laeuft ueber `fuehre_einzellauf_aus` mit **demselben**
        Zugang — genau so, wie eine Schleife in einer Tuning-Session ihn
        benutzen wuerde.
        """
        import asyncio

        from app.oracle.composition import baue_zugang
        from app.oracle.zeitschichten import zeitstaffel_aus_konfiguration
        from app.storage.konfiguration import Konfiguration
        from tools.oracle_dev.einzellauf import STANDARDANTWORT
        from tools.oracle_dev.providers import ReplayProvider, lies_eine_antwort

        konfiguriere(eingerichteter_pfad, max_provider_runs_per_user_window=1)
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            konfiguration = Konfiguration(datenbank)
            gateway = baue_zugang(
                provider=ReplayProvider(
                    lies_eine_antwort(STANDARDANTWORT["a"]),
                    lies_eine_antwort(STANDARDANTWORT["a"]),
                ),
                staffel=zeitstaffel_aus_konfiguration(konfiguration),
                konfiguration=konfiguration,
            )

            async def lauf() -> None:
                await gateway.run(
                    system_prompt="x",
                    user_blocks=[],
                    output_schema={},
                    schema_name="oracle_aufgabenerfassung",
                    montiere=lambda ergebnis: None,
                )

            asyncio.run(lauf())
            with pytest.raises(HostError) as fehler:
                asyncio.run(lauf())

        details = fehler.value.details or {}
        assert details["reason"] == NUTZER_REASON


class TestDerDeckelGreiftUeberAufrufgrenzen:
    """Die Gegenprobe aus Auftrag 28 §12.4, woertlich — und ueber Aufrufe hinweg.

    „Deckel auf einen kleinen Wert, dann so viele CLI-Laeufe. Erwartet: der
    Deckel greift. Mit dem Uebersteuerungsflag: der Lauf geht durch **und** die
    Ausgabe und das Transkript sagen es."

    **Warum wiederholte `main()`-Aufrufe der richtige Nachweis sind.** Jeder Aufruf
    baut sich seinen `Nutzerdeckel` neu (`_baue_gateway` → `baue_zugang`),
    sein Prozesszaehler beginnt also bei null — genau wie in einem frischen
    Prozess. Was zwischen den Aufrufen ueberlebt, ist ausschliesslich die
    Datenbank. Bestehen diese Tests, kann es nur am Zaehler ueber `runs` liegen.
    """

    def test_fuenf_aufrufe_bei_deckel_eins_ergeben_einen_bezahlten_lauf(
        self, eingerichteter_pfad: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        konfiguriere(eingerichteter_pfad, max_provider_runs_per_user_window=1)

        ergebnisse = [
            cli("run-modul", "--modul", "a", "--datei", str(blatt))[0] for _ in range(5)
        ]

        assert ergebnisse == [EXIT_OK] + [EXIT_LAUF_GESCHEITERT] * 4
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            zeilen = Transkripte(datenbank).letzte()
            aufgaben = datenbank.eine_zeile("SELECT COUNT(*) AS a FROM exercises")

        # Ein bezahlter Lauf, vier Ablehnungen — vor Auftrag 28a waren es fuenf
        # bezahlte Laeufe und fuenf Aufgaben.
        assert aufgaben is not None
        assert aufgaben["a"] == 1
        abgewiesen = [z for z in zeilen if NUTZER_REASON in (z.error or "")]
        assert len(abgewiesen) == 4

    def test_jede_zeile_traegt_den_nutzer_gegen_den_gezaehlt_wird(
        self, eingerichteter_pfad: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        """Ohne die Spalte gaebe es den Zaehler nicht (Migrationsschritt 4)."""
        cli("run-modul", "--modul", "a", "--datei", str(blatt), "--user", "mira")

        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            zeile = Transkripte(datenbank).letzte()[0]

        assert zeile.user_id == "mira"

    def test_ein_anderer_nutzer_hat_sein_eigenes_kontingent(
        self, eingerichteter_pfad: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        """Sonst waere es keine Grenze je Nutzer, sondern eine globale."""
        konfiguriere(eingerichteter_pfad, max_provider_runs_per_user_window=1)

        erst, _ = cli("run-modul", "--modul", "a", "--datei", str(blatt), "--user", "lino")
        wieder, _ = cli("run-modul", "--modul", "a", "--datei", str(blatt), "--user", "lino")
        andere, _ = cli("run-modul", "--modul", "a", "--datei", str(blatt), "--user", "mira")

        assert (erst, wieder, andere) == (EXIT_OK, EXIT_LAUF_GESCHEITERT, EXIT_OK)

    def test_eine_ablehnung_verbraucht_selbst_kein_kontingent(
        self, eingerichteter_pfad: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        """Eine abgewiesene Zeile ist kein bezahlter Lauf (Auftrag 28a §3, Befund).

        Deckel 2: Ein Lauf, dann eine Ablehnung unter fremdem Namen, dann wieder
        derselbe Nutzer. Zaehlten Ablehnungen mit, waere der dritte Aufruf
        faelschlich abgewiesen — und die globale Notbremse liesse sich von einem
        einzelnen Nutzer fuer alle ausloesen.
        """
        konfiguriere(eingerichteter_pfad, max_provider_runs_per_user_window=1)
        cli("run-modul", "--modul", "a", "--datei", str(blatt), "--user", "laut")
        cli("run-modul", "--modul", "a", "--datei", str(blatt), "--user", "laut")
        cli("run-modul", "--modul", "a", "--datei", str(blatt), "--user", "laut")

        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            zaehler = Laufzaehler(datenbank)
            fenster = datetime.now(UTC) - timedelta(hours=2)
            alle = zaehler.seit(fenster, user_id="laut")
            bezahlt = zaehler.seit(
                fenster, user_id="laut", ohne_gruende=UNBEZAHLTE_GRUENDE
            )

        assert (alle, bezahlt) == (3, 1)

    def test_mit_uebersteuerung_gehen_beliebig_viele_aufrufe_durch(
        self, eingerichteter_pfad: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        """Die zweite Haelfte von 12.4 — und `--ohne-deckel` bleibt wie gebaut."""
        konfiguriere(eingerichteter_pfad, max_provider_runs_per_user_window=1)

        ergebnisse = [
            cli("run-modul", "--modul", "a", "--datei", str(blatt), "--ohne-deckel")
            for _ in range(3)
        ]

        assert [code for code, _ in ergebnisse] == [EXIT_OK] * 3
        assert all(UEBERSTEUERT_HINWEIS in text for _, text in ergebnisse)
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            zeilen = Transkripte(datenbank).letzte()

        assert len(zeilen) == 3
        assert all(UEBERSTEUERT_HINWEIS in " ".join(z.notes) for z in zeilen)
        # Auch der uebersteuerte Lauf ist bezahlt und traegt seinen Nutzer: Er
        # zaehlt gegen **spaetere** Laeufe mit.
        assert all(z.user_id == "lino-cli" for z in zeilen)


class TestUebersteuernIstLaut:
    def test_der_hinweis_steht_in_der_ausgabe(
        self, eingerichteter_pfad: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        code, text = cli(
            "run-modul", "--modul", "a", "--datei", str(blatt), "--ohne-deckel"
        )

        assert code == EXIT_OK, text
        assert "Kostendeckel         : UEBERSTEUERT (--ohne-deckel)" in text
        assert UEBERSTEUERT_HINWEIS in text

    def test_der_hinweis_steht_im_transkript(
        self, eingerichteter_pfad: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        """Die zweite Haelfte der Zusage: Auch wer nur die Tabelle liest, sieht es."""
        code, _ = cli(
            "run-modul", "--modul", "a", "--datei", str(blatt), "--ohne-deckel"
        )

        assert code == EXIT_OK
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            zeile = Transkripte(datenbank).letzte()[0]

        assert UEBERSTEUERT_HINWEIS in " ".join(zeile.notes)

    def test_ohne_das_flag_steht_der_hinweis_nirgends(
        self, eingerichteter_pfad: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        """Gegenrichtung: Ein Hinweis, der immer kommt, sagt nichts."""
        code, text = cli("run-modul", "--modul", "a", "--datei", str(blatt))

        assert code == EXIT_OK
        assert UEBERSTEUERT_HINWEIS not in text
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            zeile = Transkripte(datenbank).letzte()[0]
        assert UEBERSTEUERT_HINWEIS not in " ".join(zeile.notes)


class TestDieNutzerkennung:
    def test_die_vorgabe_kommt_aus_der_tabelle(
        self, eingerichteter_pfad: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        """Grundsatz K: Lino soll zwei Sessions trennen koennen, ohne Code."""
        konfiguriere(eingerichteter_pfad, cli__default_user_id="tuning-abend")

        code, text = cli("run-modul", "--modul", "a", "--datei", str(blatt))

        assert code == EXIT_OK
        assert "Nutzer tuning-abend" in text

    def test_die_kennung_laesst_sich_am_aufruf_setzen(
        self, eingerichteter_pfad: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        code, text = cli(
            "run-modul", "--modul", "a", "--datei", str(blatt), "--user", "mira"
        )

        assert code == EXIT_OK
        assert "Nutzer mira" in text


class TestDieBedienung:
    def test_modul_a_ohne_datei_ist_ein_bedienfehler(self) -> None:
        code, text = cli("run-modul", "--modul", "a")

        assert code != EXIT_OK
        assert "--datei" in text

    @pytest.mark.parametrize("archiviert", ["b", "c"])
    def test_ein_archiviertes_modul_wird_abgewiesen(
        self, blatt: pathlib.Path, archiviert: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Modules B and C went with the cut; the command line refuses them before
        anything runs, and says which modules it knows."""
        with pytest.raises(SystemExit) as beendet:
            cli("run-modul", "--modul", archiviert, "--datei", str(blatt))

        assert beendet.value.code != EXIT_OK
        assert "invalid choice" in capsys.readouterr().err

    def test_eine_unbekannte_dateiendung_wird_abgewiesen(
        self, tmp_path: pathlib.Path
    ) -> None:
        fremd = tmp_path / "blatt.tiff"
        fremd.write_bytes(b"II*\x00")

        code, text = cli("run-modul", "--modul", "a", "--datei", str(fremd))

        assert code != EXIT_OK
        assert ".tiff" in text
        assert "Bekannt sind" in text

    def test_ein_gescheiterter_lauf_traegt_den_lauf_exitcode(
        self, tmp_path: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        """Ein gescheiterter Lauf ist etwas anderes als ein Bedienfehler."""
        import json

        antwort = tmp_path / "unbrauchbar.json"
        antwort.write_text(json.dumps({"subexercises": []}), encoding="utf-8")

        code, text = cli(
            "run-modul", "--modul", "a", "--datei", str(blatt), "--antwort", str(antwort)
        )

        assert code == EXIT_LAUF_GESCHEITERT
        assert "ABBRUCH" in text


class TestDieAbbruchmeldungNenntDenGrund:
    """Host-Review 28, H-4 — umgesetzt in Auftrag 28a.

    Über HTTP steht `reason=datei_zu_gross` in der Antwort; die CLI meldete nur
    `DateiAbgewiesenError: validation_failed`. Beim Feilen an einem Blatt ist der
    Unterschied zwischen „zu groß" und „falscher Typ" die ganze Auskunft.

    Der Review hat H-4 nach Auftrag 29 verwiesen. Umgesetzt wurde er hier
    trotzdem, weil **A-2 dieselbe Ausgabe erbt**: Der Kostendeckel, den dieser
    Auftrag erst wirksam macht, endet in genau dieser Zeile — und erschiene sonst
    als blankes `validation_failed`, ausgerechnet in Linos Tuning-Session.
    """

    def test_eine_zu_grosse_datei_nennt_ihren_grund(
        self, eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        konfiguriere(eingerichteter_pfad, upload__max_file_bytes=1024)
        gross = tmp_path / "gross.png"
        gross.write_bytes(make_png(16, 8) + b"\x00" * 4096)

        code, text = cli("run-modul", "--modul", "a", "--datei", str(gross))

        assert code == EXIT_LAUF_GESCHEITERT
        assert "datei_zu_gross" in text

    def test_der_erreichte_deckel_nennt_seinen_grund(
        self, eingerichteter_pfad: pathlib.Path, blatt: pathlib.Path
    ) -> None:
        konfiguriere(eingerichteter_pfad, max_provider_runs_per_user_window=1)
        cli("run-modul", "--modul", "a", "--datei", str(blatt))

        code, text = cli("run-modul", "--modul", "a", "--datei", str(blatt))

        assert code == EXIT_LAUF_GESCHEITERT
        assert NUTZER_REASON in text

    def test_ein_fehler_ohne_grund_bekommt_keinen_erfundenen(
        self, eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        """Gegenrichtung: Der Zusatz erscheint nur, wenn es wirklich einen gibt."""
        import json

        antwort = tmp_path / "unbrauchbar.json"
        antwort.write_text(json.dumps({"subexercises": []}), encoding="utf-8")
        blatt = tmp_path / "blatt.png"
        blatt.write_bytes(make_png(16, 8))

        _, text = cli(
            "run-modul", "--modul", "a", "--datei", str(blatt), "--antwort", str(antwort)
        )

        assert "()" not in text
        assert "(None)" not in text
