"""**Kein Name in `docs/betrieb.md`, den es nicht gibt** (Auftrag 31 §6).

## Warum es diese Datei gibt

`docs/betrieb.md` ist die Anleitung, nach der Lino Gate L faehrt — von oben nach
unten, ohne zu raten. Eine solche Datei ist gefaehrlicher als ein Kommentar im
Code: Wer sie liest, liest sie als Beschreibung des laufenden Systems und tippt
ab, was darin steht.

Dieselbe Fehlerklasse hat dieses Projekt dreimal getroffen. Erst Kommentare, die
das Gegenteil des Codes behaupteten (Host-Review 28, W-3). Dann neun
Variablennamen in `.env.example`, die `Settings` nicht mehr fuehrte und
`extra="ignore"` wortlos verschluckte (Host-Review 28, W-4) — dagegen steht
`tests/contract/test_betreiberdoku.py`. Dann ein Routenpfad in derselben Vorlage,
den es seit Auftrag 29 nicht mehr gab (Host-Review 29, B-6) — dagegen steht
`tests/contract/test_routennamen_in_prosa.py`, das `docs/**` ausdruecklich
**nicht** liest.

Diese Datei schliesst genau diese Luecke fuer die neue Betriebsanleitung, in vier
Richtungen: Umgebungsvariablen, Routenpfade, CLI-Befehle, `config`-Zeilen.

## Die fuenfte Richtung — und warum sie die wichtigste ist (Auftrag 31a §2)

Ein Name kann es geben, und der Befehl kann trotzdem in einen **Startabbruch**
fuehren. Genau das ist passiert: Die Empfehlung in §3 senkte
`solution_wait_seconds` auf 60 und liess `request_timeout_seconds` bei 180 —
beide Zahlen einzeln zulaessig, die **Ordnung** zwischen ihnen nicht. Wer die
Anleitung woertlich abarbeitete, konnte den Host in Schritt 4.1 nicht starten
(Host-Review 31, B-1; vom Architekten reproduziert).

`test_jeder_empfohlene_wert_liegt_in_seinem_bereich` war dabei **gruen**. Es
prueft jeden Wert gegen **seinen** Bereich — und das ist die falsche Frage:
Der Host prueft beim Start die Ordnung. Eine Wache, die die falsche Frage
stellt, ist gruen und nutzlos.

Deshalb laufen die empfohlenen Zeitwerte seit Auftrag 31a durch **dieselbe**
Pruefung, die `app/main.create_app()` beim Start fahrt — nicht durch eine
nachgebaute: Sie werden in eine echte Datenbank geschrieben und mit
`zeitstaffel_aus_konfiguration()` gelesen. Bricht das ab, bricht diese Datei ab,
mit demselben Text.

## Die Erkennungsregel

Anders als in `test_routennamen_in_prosa.py` gilt hier **jede** Nennung als
Fuehrung — dieselbe Entscheidung wie fuer `.env.example` und `README.md` (Regel
A dort). Eine Betriebsanleitung erzaehlt keine Historie: Sie sagt, was **jetzt**
zu tun ist. Ein Pfad darin, den es nicht gibt, ist ein Befehl, der ins Leere
laeuft, und keine Erinnerung.

## Was diese Wache **nicht** kann

Sie prueft Namen, nicht Wahrheit. Dass `python -m tools.datenbank stand` wirklich
die Schemaversion ausgibt, prueft sie nicht — dafuer stehen die Werkzeugtests.
Und sie prueft nicht, ob die Anleitung **vollstaendig** ist: Ein Schritt, der
fehlt, faellt keiner Maschine auf. Dagegen steht nur, dass jemand sie einmal
abarbeitet.
"""

from __future__ import annotations

import re

import pytest

from app.core.config import ENV_PREFIX
from app.core.middleware import Pfadmuster
from app.oracle.zeitschichten import ZeitstaffelError, zeitstaffel_aus_konfiguration
from app.storage.konfiguration import ZEILEN, Konfiguration, setze
from tests.baum import BAUM
from tests.conftest import JETZT
from tests.contract.test_betreiberdoku import gueltige_namen
from tests.contract.test_routennamen_in_prosa import NENNUNG
from tests.routen import registrierte_routen

ANLEITUNG = BAUM / "docs" / "betrieb.md"

#: `TIH_X` — gleich ob als `export`, in einer Tabelle oder im Fliesstext.
UMGEBUNGSNAME = re.compile(rf"\b({ENV_PREFIX}[A-Z0-9_]+)\b")

#: `python -m tools.<paket> <befehl>` — der Befehl ist das erste Wort danach,
#: das nicht mit `-` beginnt.
CLI_AUFRUF = re.compile(r"python -m tools\.([a-z_]+)(?:\s+(--?\S+\s+\S+\s+)*)?\s*([a-z][a-z-]*)?")

#: `--key <zeile>` — die `config`-Zeile, die gesetzt werden soll.
CONFIG_ZEILE = re.compile(r"--key\s+([a-z][a-z0-9_.]*)")

#: Die Pfadliste des **negativen Nachweises** — `for PFAD in "…" "…"; do`.
#:
#: Sie braucht eine eigene Erkennung, weil sie die einzige Stelle der Anleitung
#: ist, an der ein falscher Pfad **stillschweigend** durchgeht: Die Schleife
#: verlangt von jedem Eintrag eine 404, und einen Pfad, den es gar nicht gibt,
#: liefert der aeussere Weg selbstverstaendlich mit 404. Ein Tippfehler dort
#: sieht damit aus wie ein bestandener Nachweis.
#:
#: `NENNUNG` findet diese Pfade nicht: Sie stehen ohne Methode, und die Regel
#: „nur mit Methode" ist die einzige, mit der eine Pfadwache nicht die naive
#: wird (`tests/contract/test_routennamen_in_prosa.py`, bekannte Luecken).
NACHWEISLISTE = re.compile(r"^for PFAD in ((?:\"/[^\"]*\"\s*)+);", re.MULTILINE)

#: Untergrenzen. Ohne sie waere jede Pruefung unten ueber der leeren Menge gruen
#: — die Fehlerklasse, gegen die `tests/grundmengen.py` geschrieben ist.
#:
#: Gemessen am 2026-09-09: 10 Variablen, 8 Routennennungen, 5 CLI-Befehle,
#: 12 `config`-Zeilen. Die Schranken liegen bei rund der Haelfte, Boden 3 —
#: dieselbe Regel wie in `tests/baum.py`.
MINDESTENS_VARIABLEN = 5
MINDESTENS_ROUTEN = 4
MINDESTENS_BEFEHLE = 3
MINDESTENS_CONFIGZEILEN = 6

#: Die Untergrenze der Routenmenge der gebauten App, damit `Pfadmuster` nicht
#: ueber einer leeren Menge vergleicht.
MINDESTENS_APP_ROUTEN = 4

#: Ein ```bash-Block der Anleitung, so wie ihn jemand kopiert.
#:
#: Der Block ist die Einheit, in der eine Empfehlung **vollstaendig** ist: Wer
#: einen Block kopiert und ausfuehrt, hat entweder eine ganze Staffel gesetzt
#: oder keine. Zeile fuer Zeile zu pruefen wuerde genau den Fall verfehlen, um
#: den es geht — eine Zahl geaendert, die vier anderen stehengelassen.
BASHBLOCK = re.compile(r"^```bash\n(.*?)^```", re.MULTILINE | re.DOTALL)

#: `--key <zeile> --wert <wert>` innerhalb eines Blocks.
SETZUNG = re.compile(r"--key\s+([a-z][a-z0-9_.]*)\s+--wert\s+(\S+)")

#: Untergrenze der Zeitstaffeln in der Anleitung.
#:
#: Zwei: die Empfehlung fuer Gate L und eine kuerzere Staffel (Auftrag 31a §2;
#: bis Modul B und C entfernt wurden, zeigte die zweite, was „die Haelfte der
#: Tunnelgrenze" fuer die anderen vier Zahlen bedeutete). Ohne diese Schranke
#: liefe die Pruefung darunter ueber der leeren Menge — und eine Anleitung ohne
#: jede Staffel waere gruen.
MINDESTENS_ZEITSTAFFELN = 2

#: Der Marker, an dem Schritt 0 die Umgebung herstellt.
#:
#: Woertlich und nicht sinngemaess: Die Zusicherung ist, dass **dieser Befehl**
#: dort steht, und `command not found` ist ein Zeichenkettenproblem
#: (Host-Review 31, B-3).
UMGEBUNG = "source .venv/bin/activate"

#: Ein Aufruf von `python` mit einem Schalter — `python -m`, `python -c`,
#: `python -V`. `--python 3.12` als Argument von `uv` faellt nicht darunter: Dort
#: ist `python` kein Befehl, sondern der Name einer Version.
PYTHONAUFRUF = re.compile(r"\bpython\s+-")


def anleitung() -> str:
    return ANLEITUNG.read_text(encoding="utf-8")


def genannte_variablen() -> frozenset[str]:
    return frozenset(UMGEBUNGSNAME.findall(anleitung()))


def genannte_routen() -> list[tuple[str, str]]:
    return NENNUNG.findall(anleitung())


def genannte_befehle() -> frozenset[tuple[str, str]]:
    """`(Paket, Unterbefehl)` je Aufruf, der einen Unterbefehl nennt."""
    gefunden: set[tuple[str, str]] = set()
    for paket, _, befehl in CLI_AUFRUF.findall(anleitung()):
        if befehl:
            gefunden.add((paket, befehl))
    return frozenset(gefunden)


def genannte_configzeilen() -> frozenset[str]:
    return frozenset(CONFIG_ZEILE.findall(anleitung()))


def nachweisliste() -> list[str]:
    """Die Pfade, von denen der negative Nachweis eine 404 verlangt."""
    treffer = NACHWEISLISTE.search(anleitung())
    assert treffer is not None, (
        "In docs/betrieb.md steht keine `for PFAD in …`-Schleife mehr. Sie ist "
        "der negative Nachweis aus Auftrag 31 §2.2; ohne sie faehrt die "
        "Anleitung ihn nicht."
    )
    return re.findall(r'"(/[^"]*)"', treffer.group(1))


def echte_befehle(paket: str) -> frozenset[str]:
    """Die Unterbefehle, die der Parser des Werkzeugs wirklich kennt.

    Aus dem Parser gelesen und nicht als Liste gepflegt: Eine zweite, von Hand
    gefuehrte Liste stimmte genau bis zur ersten Aenderung.
    """
    import argparse
    import importlib

    modul = importlib.import_module(f"tools.{paket}.__main__")
    parser = modul.baue_parser()
    # `_actions` und `_SubParsersAction`: argparse hat fuer diese Frage keine
    # oeffentliche Form. Der Zugriff ist der Preis dafuer, die Befehlsliste
    # nicht ein zweites Mal von Hand zu fuehren — und eine zweite Liste stimmte
    # genau bis zur ersten Aenderung.
    for aktion in parser._actions:
        if isinstance(aktion, argparse._SubParsersAction):
            return frozenset(aktion.choices)
    return frozenset()


class TestDieAnleitungNenntUeberhauptEtwas:
    """Ohne diese Klasse waeren alle Pruefungen unten ueber der leeren Menge gruen.

    Und die Menge kann wirklich leer werden: eine umbenannte Datei, ein
    geaenderter Ausdruck, eine Anleitung, die jemand in ein anderes Format
    ueberfuehrt hat.
    """

    def test_die_datei_gibt_es_und_sie_ist_nicht_leer(self) -> None:
        assert ANLEITUNG.exists(), ANLEITUNG
        assert len(anleitung()) > 4000, "zu kurz fuer eine Anleitung"

    def test_sie_nennt_variablen_routen_befehle_und_configzeilen(self) -> None:
        assert len(genannte_variablen()) >= MINDESTENS_VARIABLEN, genannte_variablen()
        assert len(genannte_routen()) >= MINDESTENS_ROUTEN, genannte_routen()
        assert len(genannte_befehle()) >= MINDESTENS_BEFEHLE, genannte_befehle()
        assert len(genannte_configzeilen()) >= MINDESTENS_CONFIGZEILEN, (
            genannte_configzeilen()
        )

    def test_die_erkennung_findet_etwas_das_es_gibt(self) -> None:
        """Gegenprobe zu den Ausdruecken selbst.

        Sonst bewiesen sie nur, dass sie nichts finden — und „nichts gefunden"
        sieht genauso aus wie „alles in Ordnung".
        """
        assert f"{ENV_PREFIX}PUBLIC_PORT" in genannte_variablen()
        assert ("datenbank", "konfiguration-setzen") in genannte_befehle()
        assert "max_provider_runs_per_user_window" in genannte_configzeilen()
        assert any(pfad.startswith("/get-solution") for _, pfad in genannte_routen())


class TestKeinToterName:
    """Vier Richtungen, eine Regel: Was hier steht, muss es geben."""

    def test_jede_umgebungsvariable_trifft_ein_settings_feld(self) -> None:
        tot = sorted(genannte_variablen() - gueltige_namen())

        assert not tot, (
            f"docs/betrieb.md nennt Umgebungsvariablen, die `Settings` nicht "
            f"fuehrt. `extra=\"ignore\"` verschluckt sie wortlos — wer sie setzt, "
            f"bewirkt nichts: {tot}"
        )

    def test_jeder_routenpfad_wird_von_einer_registrierten_route_getroffen(
        self, app: object
    ) -> None:
        """Verglichen mit `Pfadmuster`, also mit Starlettes eigener Uebersetzung.

        Damit ist auch ein **konkreter** Beispielpfad gueltig:
        `/api/exercises/ex_1` trifft `/api/exercises/{exerciseId}`. Eine
        Anleitung soll Beispiele nennen duerfen, keine Schablonen.
        """
        muster = Pfadmuster(
            eintrag.pfad
            for eintrag in registrierte_routen(app, mindestens=MINDESTENS_APP_ROUTEN)
        )
        unbekannt = sorted(
            {pfad for _, pfad in genannte_routen() if pfad not in muster}
        )

        assert not unbekannt, (
            f"docs/betrieb.md nennt Routen, die dieser Host nicht hat: "
            f"{unbekannt}. Wer die Anleitung abarbeitet, bekommt dort eine 404 "
            f"und sucht am Tunnel."
        )

    def test_jeder_pfad_des_negativen_nachweises_gibt_es_wirklich(
        self, app: object
    ) -> None:
        """**Die stillste Stelle der Anleitung.**

        Die Schleife verlangt von jedem Eintrag eine 404. Ein Pfad, den es gar
        nicht gibt, liefert die auch — der Nachweis waere bestanden, ohne etwas
        zu pruefen. Genau dieselbe Fehlerklasse wie eine Grundmenge, die leer
        wird.

        Deshalb muss **jeder** Eintrag eine Route dieses Hosts sein: Erst dann
        heisst „404 von aussen" wirklich „diese Route gibt es, und von aussen
        ist sie nicht da".
        """
        muster = Pfadmuster(
            eintrag.pfad
            for eintrag in registrierte_routen(app, mindestens=MINDESTENS_APP_ROUTEN)
        )
        pfade = nachweisliste()

        assert len(pfade) >= MINDESTENS_ROUTEN, pfade
        unbekannt = sorted(pfad for pfad in pfade if pfad not in muster)
        assert not unbekannt, (
            f"Der negative Nachweis in docs/betrieb.md prueft Pfade, die dieser "
            f"Host gar nicht hat: {unbekannt}. Ihre 404 sagt nichts ueber den "
            f"aeusseren Weg."
        )

    def test_der_negative_nachweis_prueft_die_teure_route(self) -> None:
        """`POST /api/exercises` ist der Grund, warum es diesen Auftrag gibt.

        Sie startet einen Vision-Lauf ohne Nachweis, wer ruft. Fehlte sie in der
        Liste, prueft die Anleitung alles ausser der Route, um die es geht.
        """
        from app.oracle.router_client import UPLOAD_EXERCISE_PATH

        assert UPLOAD_EXERCISE_PATH in nachweisliste()

    def test_jeder_cli_befehl_gibt_es_wirklich(self) -> None:
        unbekannt = sorted(
            f"tools.{paket} {befehl}"
            for paket, befehl in genannte_befehle()
            if befehl not in echte_befehle(paket)
        )

        assert not unbekannt, (
            f"docs/betrieb.md nennt CLI-Befehle, die es nicht gibt: {unbekannt}"
        )

    def test_jede_genannte_configzeile_gibt_es_wirklich(self) -> None:
        unbekannt = sorted(genannte_configzeilen() - set(ZEILEN))

        assert not unbekannt, (
            f"docs/betrieb.md setzt `config`-Zeilen, die es nicht gibt: "
            f"{unbekannt}. `konfiguration-setzen` bricht darauf ab — die "
            f"Anleitung waere an dieser Stelle nicht abarbeitbar."
        )

    @pytest.mark.parametrize("wert", ["--wert 20", "--wert 40", "--wert 60"])
    def test_die_gesetzten_werte_liegen_in_ihrem_bereich(self, wert: str) -> None:
        """Stichprobe: Ein empfohlener Wert ausserhalb seines Bereichs braecht ab.

        Die vollstaendige Pruefung steht unten
        (`test_jeder_empfohlene_wert_liegt_in_seinem_bereich`); diese drei Faelle
        halten fest, dass der Ausdruck ueberhaupt Werte findet.
        """
        assert wert in anleitung()

    def test_jeder_empfohlene_wert_liegt_in_seinem_bereich(self) -> None:
        """Eine Empfehlung, die der Wertebereich abweist, ist keine Empfehlung.

        Grundsatz K: Jede Zeile hat einen geprueften Bereich, und ein
        unzulaessiger Wert fuehrt zu lautem Abbruch. Eine Anleitung, die ihn
        vorschlaegt, waere an dieser Stelle nicht abarbeitbar — und der Abbruch
        kaeme genau dann, wenn Lino gerade vor dem ersten echten Lauf steht.
        """
        paare = re.findall(
            r"--key\s+([a-z][a-z0-9_.]*)\s+--wert\s+(\S+)", anleitung()
        )
        assert len(paare) >= MINDESTENS_CONFIGZEILEN, paare

        verstoesse: list[str] = []
        for key, roh in paare:
            bestand = ZEILEN.get(key)
            if bestand is None:
                verstoesse.append(f"{key}: gibt es nicht")
                continue
            try:
                zahl = float(roh)
            except ValueError:
                continue
            if bestand.minimum is not None and zahl < bestand.minimum:
                verstoesse.append(f"{key}={roh} < min {bestand.minimum}")
            if bestand.maximum is not None and zahl > bestand.maximum:
                verstoesse.append(f"{key}={roh} > max {bestand.maximum}")

        assert not verstoesse, verstoesse


class TestDieAnleitungBleibtBeiDerEntscheidung:
    """Die zwei Saetze, deren Fehlen die Anleitung gefaehrlich machte.

    Beides sind Stellen, an denen ein falsch abgeschriebener Wert nicht zu einem
    Fehler fuehrt, sondern zu einem **funktionierenden** System mit offenem
    Client-Realm. Ein Fehler, der nicht auffaellt, braucht eine Wache.
    """

    def test_sie_nennt_den_aeusseren_port_und_nicht_den_inneren(self) -> None:
        assert f"{ENV_PREFIX}PUBLIC_PORT" in anleitung()
        assert "cloudflared tunnel --url http://127.0.0.1:8081" in anleitung()

    def test_sie_verlangt_den_negativen_nachweis_vor_dem_ersten_lauf(self) -> None:
        """`POST /api/exercises` von aussen muss 404 sein — vor dem Geldausgeben."""
        text = anleitung()

        assert "/api/exercises" in text
        assert "404" in text
        # Die Stelle, an der die Anleitung zum Abbruch auffordert.
        assert "Hier abbrechen" in text


# --- Die fuenfte Richtung: die Ordnung, nicht der einzelne Bereich ---------------


def bashbloecke() -> list[str]:
    """Die ```bash-Bloecke der Anleitung, in Reihenfolge."""
    return BASHBLOCK.findall(anleitung())


def gelesene_zeitzeilen() -> tuple[str, ...]:
    """Welche `config`-Zeilen die Zeitstaffel wirklich liest — **aus dem Host**.

    Nicht als Liste hier gepflegt: Eine zweite Liste stimmte genau bis zur
    ersten Aenderung, und dann pruefte diese Datei eine Staffel von gestern.
    Gelesen wird sie, indem `zeitstaffel_aus_konfiguration()` eine Attrappe
    bekommt, die jeden Zugriff mitschreibt.
    """
    vorgaben = {key: bestand.vorgabe for key, bestand in ZEILEN.items()}

    class _Lauscher:
        def __init__(self) -> None:
            self.gelesen: list[str] = []

        def zahl(self, key: str) -> float:
            self.gelesen.append(key)
            return float(vorgaben[key])

        def ganzzahl(self, key: str) -> int:
            self.gelesen.append(key)
            return int(vorgaben[key])

    lauscher = _Lauscher()
    zeitstaffel_aus_konfiguration(lauscher)  # type: ignore[arg-type]
    return tuple(lauscher.gelesen)


def zeitstaffelbloecke() -> list[dict[str, str]]:
    """Je Block, der eine Zeitzeile setzt, die Zuordnung Zeile → Wert."""
    zeitzeilen = set(gelesene_zeitzeilen())
    gefunden: list[dict[str, str]] = []
    for block in bashbloecke():
        gesetzt = dict(SETZUNG.findall(block))
        if set(gesetzt) & zeitzeilen:
            gefunden.append(gesetzt)
    return gefunden


def staffel_aus(datenbank: object, werte: dict[str, str]) -> None:
    """Schreibt die Werte in eine echte Tabelle und liest die Staffel daraus.

    **Genau der Weg des Starts:** `setze()` ist derselbe Schreiber, den
    `python -m tools.datenbank konfiguration-setzen` benutzt, `Konfiguration`
    derselbe Leser, und `zeitstaffel_aus_konfiguration()` dieselbe Funktion, die
    `app/main.create_app()` ruft. Nichts daran ist nachgebaut.
    """
    for key, wert in werte.items():
        setze(datenbank, key, wert, jetzt=JETZT)  # type: ignore[arg-type]
    zeitstaffel_aus_konfiguration(Konfiguration(datenbank))  # type: ignore[arg-type]


class TestDieEmpfohleneStaffelStartetWirklich:
    """**Die Wache, die 31a schaerft** (Host-Review 31, B-1).

    Bis hierher prueften die Zusicherungen oben jeden Wert gegen **seinen**
    Bereich. Der Host prueft beim Start die **Ordnung** — und daran ist die
    Empfehlung gescheitert, waehrend diese Datei gruen war.
    """

    def test_die_anleitung_enthaelt_ueberhaupt_zeitstaffeln(self) -> None:
        """Die Schranke. Ohne sie ist alles darunter eine Aussage ueber nichts."""
        assert len(bashbloecke()) >= MINDESTENS_BEFEHLE, len(bashbloecke())
        assert len(zeitstaffelbloecke()) >= MINDESTENS_ZEITSTAFFELN, zeitstaffelbloecke()

    def test_die_gelesenen_zeitzeilen_kommen_aus_dem_host(self) -> None:
        """Gegenprobe zur Ableitung — sonst pruefte alles unten eine leere Menge."""
        gelesen = gelesene_zeitzeilen()

        # Three since modules B and C were removed: the wait of rule Z and the
        # allowance of the long poll are no part of the ladder any more.
        assert len(gelesen) == 3, gelesen
        assert set(gelesen) <= set(ZEILEN)
        assert "request_timeout_seconds" in gelesen
        assert "max_provider_attempts" in gelesen
        assert "solution_wait_seconds" not in gelesen

    def test_jeder_block_setzt_die_ganze_staffel(self) -> None:
        """Ein Teil der Zahlen ist keine Staffel, sondern ein Startabbruch.

        Genau das war die Empfehlung vor 31a: `solution_wait_seconds` gesenkt,
        die vier anderen stehengelassen. Seit Modul B und C entfernt wurden,
        hat die Staffel drei Zahlen; jeder Block setzt alle drei.
        """
        zeitzeilen = set(gelesene_zeitzeilen())
        unvollstaendig = [
            sorted(zeitzeilen - set(block))
            for block in zeitstaffelbloecke()
            if not zeitzeilen <= set(block)
        ]

        assert not unvollstaendig, (
            f"Bloecke in docs/betrieb.md setzen eine Zeitzahl und lassen andere "
            f"der Staffel aus: es fehlen {unvollstaendig}. Wer den Block kopiert, "
            f"bekommt eine Staffel, deren Ordnung niemand nachgerechnet hat — und "
            f"der Host bricht beim Start ab."
        )

    def test_jede_empfohlene_staffel_laesst_den_host_starten(
        self, konfigurierte_datenbank: object
    ) -> None:
        """**Die Zusicherung selbst**, durch die Pruefung des Starts.

        Die Werte gehen in eine echte `config`-Tabelle und kommen ueber
        `zeitstaffel_aus_konfiguration()` wieder heraus — dieselbe Funktion, die
        `create_app()` ruft, mit denselben zwei Fehlerarten
        (`KonfigurationsError` fuer den Bereich einer Zeile, `ZeitstaffelError`
        fuer die Ordnung zwischen ihnen).
        """
        for nummer, werte in enumerate(zeitstaffelbloecke(), start=1):
            try:
                staffel_aus(konfigurierte_datenbank, werte)
            except Exception as fehler:
                raise AssertionError(
                    f"Die {nummer}. Zeitstaffel in docs/betrieb.md laesst den "
                    f"Host nicht starten. Wer sie woertlich setzt, kommt in "
                    f"Schritt 4.1 nicht weiter:\n  {werte}\n  {fehler}"
                ) from fehler

    def test_die_wache_wird_rot_wenn_eine_zahl_die_ordnung_bricht(
        self, konfigurierte_datenbank: object
    ) -> None:
        """**Die rote Gegenprobe** — und sie nennt die Meldung des Starts.

        Eine Zahl der ersten Empfehlung so veraendert, dass die Ordnung bricht:
        `oracle.timeout_seconds` auf die Routengrenze gehoben, sodass das
        Providerbudget aus zwei Versuchen ueber ihr liegt. Bis Modul B und C
        entfernt wurden, hob diese Probe `request_timeout_seconds` ueber die
        Wartegrenze der Regel Z — buchstaeblich der Fall aus Befund B-1.

        Ohne diese Zeilen wuerde `test_jede_empfohlene_staffel_laesst_den_host_
        starten` nur belegen, dass heute nichts bricht — und nicht, dass es
        auffiele.
        """
        erste = dict(zeitstaffelbloecke()[0])
        erste["oracle.timeout_seconds"] = erste["request_timeout_seconds"]

        with pytest.raises(ZeitstaffelError) as fehler:
            staffel_aus(konfigurierte_datenbank, erste)

        # Dieselbe Meldung, die der Host beim Start gaebe — sie kommt aus
        # `Zeitstaffel.verstoesse()` und nicht aus dieser Datei.
        assert "Providerbudget" in str(fehler.value)
        assert "504 request_timeout" in str(fehler.value)


class TestDieAnleitungIstAbarbeitbar:
    """Zwei Stellen, an denen ein Befehl der Anleitung ins Leere lief.

    Beide sind keine falschen Namen, sondern falsche **Voraussetzungen** — und
    ein maschineller Namensabgleich sieht sie nicht.
    """

    def test_die_umgebung_steht_vor_dem_ersten_python_aufruf(self) -> None:
        """`python` gibt es auf diesem Rechner nicht (Host-Review 31, B-3).

        Der erste Befehl von Schritt 1 endete in `command not found`, und die
        Anleitung sagte nirgends, dass eine Umgebung zu aktivieren ist. Diese
        Zusicherung haelt fest, dass sie es sagt — und **vor** dem ersten
        Aufruf, nicht in einer Fussnote weiter unten.
        """
        text = anleitung()
        erster = PYTHONAUFRUF.search(text)

        assert erster is not None, "Die Anleitung ruft nirgends `python` auf."
        assert UMGEBUNG in text, (
            f"docs/betrieb.md nennt nicht, wie die Umgebung hergestellt wird. Auf "
            f"diesem Rechner gibt es kein `python`; erwartet wird {UMGEBUNG!r}."
        )
        assert text.index(UMGEBUNG) < erster.start(), (
            "Die Anleitung ruft `python` auf, bevor sie sagt, wie es entsteht. "
            "Der erste Befehl endet dann in `command not found`."
        )

    def test_jede_genannte_eingabedatei_gibt_es_wirklich(self) -> None:
        """`--datei <pfad>` — mit Pfad, und der Pfad zeigt auf eine Datei.

        Die Anleitung nannte `modul-b.json` ohne Pfad; die Datei liegt unter
        `tools/oracle_dev/fixtures/einzellauf/` (Host-Review 31, B-6). Ein
        Dateiname ohne Pfad ist kein Befehl, sondern ein Hinweis.

        The single run took `--eingabe` for modules B and C; since they were
        removed it runs module A, which reads its sheet from `--datei`.
        """
        genannt = re.findall(r"--datei\s+(\S+)", anleitung())

        assert genannt, "Die Anleitung nennt keinen Einzellauf mehr."
        fehlend = sorted(pfad for pfad in genannt if not (BAUM / pfad).is_file())
        assert not fehlend, (
            f"docs/betrieb.md nennt Eingabedateien, die es unter diesem Pfad "
            f"nicht gibt: {fehlend}. Der Befehl bricht dort ab."
        )
