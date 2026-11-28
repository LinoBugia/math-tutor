"""Kein Name in der Betreiberdoku, den es nicht gibt (Auftrag 28a §5).

## Warum es diese Datei gibt

Auftrag 28 hat sieben Settings-Felder entfernt und die Entfernung ausdrücklich
damit begründet, dass ein Feld, das nichts mehr tut, den Betreiber täuscht. Die
Namen blieben trotzdem in `.env.example` und `README.md` stehen — **die Täuschung
ist aus dem Code in die Betreiberdatei gewandert**, dorthin, wo der Betreiber
tatsächlich nachschlägt (Host-Review 28, W-4). Gemessen waren es neun, nicht
sieben.

`Settings` hat `extra="ignore"`. Eine gesetzte Variable, die kein Feld mehr
trifft, wird deshalb **wortlos** verschluckt: kein Fehler, keine Warnung, keine
Wirkung. Von außen sieht ein wirkungsloser Wert genauso aus wie ein wirksamer.

Diese Datei schließt das in beide Richtungen: Jeder Name, den die Doku nennt,
muss ein Feld haben — und jedes Feld, das es gibt, muss vorkommen. Sonst wäre die
Vorlage nach der nächsten Umstellung wieder halb wahr.

## Die zweite Täuschung: ein Ladeweg, den es nicht gibt (Auftrag 31a §5)

`Settings` führt **kein** `env_file`, und weder `uv run` noch `python -m` laden
eines. Trotzdem versprachen drei Betreiberdateien genau das: `.env.example`
(„Kopieren nach …"), `README.md` (`cp .env.example …`) und `docs/betrieb.md`
(„Ablegen in einer …"). Gemessen im Host-Review 31 (B-4): Datei angelegt, Host
gestartet, `"agentRealm":"generated"`, Logzeile `agent_realm_unsecured` — und
jeder Werkzeugaufruf aus ElevenLabs endet in `404`, weil das Secret dort nicht
das des Hosts ist.

**Entschieden wurde gegen `env_file`** (Abnahme 31 §2): Es läse eine Datei
**relativ zum Arbeitsverzeichnis**. Der Host verhielte sich je nachdem anders,
wo man steht, und dieselbe Datei würde in Tests und CLI-Läufen mitgeladen. Ein
Geheimnis, das je nach Standort geladen wird oder nicht, ist schlimmer als eines,
das man ausdrücklich exportiert.

Also ändert sich die Doku — und `TestKeinErfundenerLadeweg` hält fest, dass sie
geändert bleibt: Solange `Settings` keinen Ladeweg hat, darf keine
Betreiberdatei einen beschreiben.
"""

from __future__ import annotations

import re

import pytest

from app.core.config import ENV_PREFIX, Settings
from tests.baum import (
    BAUM,
    MINDESTENS_BETREIBERDATEIEN,
    betreiberdateien,
)

ENV_VORLAGE = BAUM / ".env.example"
README = BAUM / "README.md"

#: Der Dateiname, den keine Betreiberdatei mehr als Ladeweg nennen darf.
#:
#: Der Ausdruck trifft `.env` als eigenständigen Namen und **nicht**
#: `.env.example`: Die Vorlage gibt es weiterhin, sie ist nur eine Liste zum
#: Abschreiben.
#:
#: **Warum der ganze Name verboten ist und nicht nur ein Ladesatz.** Eine Regel,
#: die „Kopieren", „liest", „lädt" neben dem Namen suchte, wäre die naive Wache:
#: Sie fiele über den ehrlichen Satz „der Host liest **keine** `.env`" und
#: gleichzeitig über jede Umformulierung hinweg, die den Ladeweg anders
#: beschreibt. Ein Verbot des Namens hat diese Zweideutigkeit nicht — und es
#: kostet nichts, weil die Datei, um die es geht, ohnehin außerhalb des
#: Quellbaums liegen soll und dort jeden Namen tragen darf.
PUNKT_ENV = re.compile(r"\.env\b(?!\.example)")

#: `TIH_X=…` in der Vorlage — gesetzt oder auskommentiert, beides ist eine Ansage.
_ZUWEISUNG = re.compile(rf"^\s*#?\s*({ENV_PREFIX}[A-Z0-9_]+)\s*=", re.MULTILINE)

#: `| \\`TIH_X\\` |` in einer README-Tabelle: die Spalte, die eine Variable **führt**.
#:
#: Absichtlich nur diese Stelle und nicht jedes Vorkommen im Fließtext: Der
#: Korrekturvermerk in `README.md` nennt die neun entfernten Namen, und er soll
#: sie nennen dürfen — er sagt ja gerade, dass es sie nicht mehr gibt.
_TABELLENZEILE = re.compile(rf"^\|\s*`({ENV_PREFIX}[A-Z0-9_]+)`", re.MULTILINE)


def gueltige_namen() -> frozenset[str]:
    """Die Umgebungsnamen, die `Settings` wirklich führt.

    Aus dem Modell gelesen und nicht als Liste gepflegt: Eine zweite, von Hand
    geführte Liste stimmte genau bis zur ersten Änderung — und genau darum geht
    es hier.
    """
    oracle = Settings.model_fields["oracle"].annotation
    assert oracle is not None
    # `oracle` selbst ist das Untermodell und keine skalare Variable: Es wird
    # ueber `TIH_ORACLE_*` angesprochen, nie als `TIH_ORACLE=`. Es hier
    # mitzufuehren hiesse, von `.env.example` einen Namen zu verlangen, den zu
    # setzen falsch waere.
    namen = {
        f"{ENV_PREFIX}{feld.upper()}"
        for feld in Settings.model_fields
        if feld != "oracle"
    }
    namen |= {f"{ENV_PREFIX}ORACLE_{feld.upper()}" for feld in oracle.model_fields}
    return frozenset(namen)


def genannte_namen() -> dict[str, frozenset[str]]:
    return {
        ".env.example": frozenset(_ZUWEISUNG.findall(ENV_VORLAGE.read_text(encoding="utf-8"))),
        "README.md": frozenset(_TABELLENZEILE.findall(README.read_text(encoding="utf-8"))),
    }


class TestDieGrundmengeTraegt:
    """Ohne diese Klasse wäre jede Prüfung unten über einer leeren Menge grün."""

    def test_es_gibt_ueberhaupt_gueltige_namen(self) -> None:
        assert len(gueltige_namen()) >= 14

    @pytest.mark.parametrize("datei", [".env.example", "README.md"])
    def test_beide_dateien_nennen_ueberhaupt_variablen(self, datei: str) -> None:
        """Untergrenze je Datei. Sie faellt nur, wenn eine Variable wirklich geht.

        **Von 8 auf 7 mit Auftrag 30**, und zwar in `README.md`:
        `TIH_SESSION_TTL_SECONDS` ist entfallen, weil es keine Sitzung mehr gibt,
        deren Lebensdauer er begrenzen koennte (Redesign §9.1). Die Zeile in der
        Tabelle ist mit dem Settingsfeld gegangen — beides oder keines, sonst
        beschriebe die Betreiberdoku eine Einstellung, die nichts bewirkt.
        """
        assert len(genannte_namen()[datei]) >= 7

    def test_die_erkennung_findet_einen_namen_den_es_gibt(self) -> None:
        """Gegenprobe zum Ausdruck selbst — sonst bewiese er nur, dass er nichts findet."""
        assert f"{ENV_PREFIX}DB_PATH" in genannte_namen()[".env.example"]
        assert f"{ENV_PREFIX}AGENT_SECRET" in genannte_namen()["README.md"]


class TestKeinToterName:
    @pytest.mark.parametrize("datei", [".env.example", "README.md"])
    def test_jeder_genannte_name_trifft_ein_settings_feld(self, datei: str) -> None:
        tot = sorted(genannte_namen()[datei] - gueltige_namen())

        assert not tot, (
            f"{datei} nennt Umgebungsvariablen, die `Settings` nicht mehr fuehrt. "
            f"`extra=\"ignore\"` verschluckt sie wortlos — der Betreiber setzt sie "
            f"und nichts geschieht: {tot}"
        )

    def test_die_neun_namen_aus_dem_review_stehen_nicht_mehr_als_einstellung_da(
        self,
    ) -> None:
        """Namentlich, weil der Review sie namentlich gemeldet hat (W-4).

        Sie **dürfen** im Korrekturvermerk vorkommen; was nicht mehr vorkommen
        darf, ist eine Zeile, die sie setzt oder als wirksam führt.
        """
        entfernt = {
            f"{ENV_PREFIX}REQUEST_TIMEOUT_SECONDS",
            f"{ENV_PREFIX}ORACLE_TIMEOUT_SECONDS",
            f"{ENV_PREFIX}RATE_LIMIT_WINDOW_SECONDS",
            f"{ENV_PREFIX}RATE_LIMIT_GLOBAL_REQUESTS",
            f"{ENV_PREFIX}RATE_LIMIT_SESSION_REQUESTS",
            f"{ENV_PREFIX}MAX_CONCURRENT_LONG_POLLS",
            f"{ENV_PREFIX}MAX_CONCURRENT_LONG_POLLS_PER_SESSION",
            f"{ENV_PREFIX}MAX_PROVIDER_RUNS_PER_WINDOW",
            f"{ENV_PREFIX}PROVIDER_RUN_WINDOW_SECONDS",
        }
        assert len(entfernt) == 9
        genannt = genannte_namen()

        assert entfernt & genannt[".env.example"] == set()
        assert entfernt & genannt["README.md"] == set()


class TestKeinVerschwiegenesFeld:
    """Die Gegenrichtung: Ein Feld, das niemand dokumentiert, ist auch eine Lücke.

    Sie ist die stillere von beiden — eine undokumentierte Einstellung merkt
    niemand, bis sie gebraucht wird.
    """

    def test_jedes_settings_feld_kommt_in_der_vorlage_vor(self) -> None:
        fehlend = sorted(gueltige_namen() - genannte_namen()[".env.example"])

        assert not fehlend, f".env.example nennt diese Felder nicht: {fehlend}"


class TestDieZahlenDerDokuStehenInDerTabelle:
    """Was aus `.env.example` verschwunden ist, muss in `config` erreichbar sein.

    Sonst wäre „steht jetzt in der Datenbank" eine Behauptung, und ein Betreiber
    suchte eine Zeile, die es nicht gibt.
    """

    @pytest.mark.parametrize(
        "zeile",
        [
            "request_timeout_seconds",
            "oracle.timeout_seconds",
            "rate_limit_window_seconds",
            "rate_limit_global_requests",
            "rate_limit_user_requests",
            "max_provider_runs_per_window",
            "provider_run_window_seconds",
        ],
    )
    def test_die_zeile_gibt_es_wirklich(self, zeile: str) -> None:
        from app.storage.konfiguration import ZEILEN

        assert zeile in ZEILEN

    def test_the_rows_of_the_long_poll_are_gone_from_the_table_and_the_readme(self) -> None:
        """`max_concurrent_long_polls` and `max_concurrent_long_polls_per_user`
        moved from `.env.example` into the table and left it with migration
        step 13, when modules B and C were removed. The README's table of rows
        names neither — an operator would look for a row that is not there.
        """
        from app.storage.konfiguration import ZEILEN

        gone = ("max_concurrent_long_polls", "max_concurrent_long_polls_per_user")
        readme = (BAUM / "README.md").read_text(encoding="utf-8")
        rows = re.findall(r"^\| `([a-z_.]+)` \|", readme, flags=re.MULTILINE)

        assert len(rows) >= 10, "a search over no table rows finds nothing"
        assert not set(gone) & set(ZEILEN)
        assert not set(gone) & set(rows)


class TestKeinErfundenerLadeweg:
    """Solange `Settings` keinen Ladeweg hat, beschreibt keine Doku einen.

    Die Regel bindet an den **Code** und nicht an eine Meinung: Bekommt
    `Settings` eines Tages ein `env_file`, darf die Doku es wieder nennen, und
    diese Klasse tritt von selbst zurück.
    """

    @staticmethod
    def ladeweg_im_code() -> object | None:
        """Was `Settings` von sich aus einliest — heute nichts.

        Beide Modelle, weil das Untermodell seinen eigenen `SettingsConfigDict`
        führt: Ein `env_file` dort läde genauso.
        """
        oracle = Settings.model_fields["oracle"].annotation
        assert oracle is not None
        return Settings.model_config.get("env_file") or oracle.model_config.get(
            "env_file"
        )

    def test_settings_liest_heute_keine_datei(self) -> None:
        """Die Prämisse, ausdrücklich geprüft — sonst wäre alles darunter Zufall."""
        assert self.ladeweg_im_code() is None, (
            "`Settings` führt ein `env_file`. Dann ist die Regel unten falsch und "
            "die Doku darf den Ladeweg wieder beschreiben — aber jemand muss das "
            "entscheiden, nicht ein Test stillschweigend hinnehmen."
        )

    def test_keine_betreiberdatei_beschreibt_einen(self) -> None:
        fundstellen = [
            f"{datei.relative_to(BAUM)}:{nummer}"
            for datei in betreiberdateien()
            for nummer, zeile in enumerate(
                datei.read_text(encoding="utf-8").splitlines(), start=1
            )
            if PUNKT_ENV.search(zeile)
        ]

        assert not fundstellen, (
            f"Diese Zeilen nennen eine `.env`, obwohl `Settings` keine liest — "
            f"`extra=\"ignore\"` hin oder her, die Datei bewirkt schlicht nichts: "
            f"{fundstellen}. Der Weg, der funktioniert, ist `export` bzw. "
            f"`set -a; source …; set +a` aus einer Datei ausserhalb des "
            f"Quellbaums (docs/betrieb.md §2)."
        )

    def test_die_erkennung_findet_wirklich_etwas(self) -> None:
        """Gegenprobe zum Ausdruck — sonst bewiese er nur, dass er nichts findet.

        Die vier Formen, in denen der Ladeweg in den drei Dateien stand, plus
        `.env.example`, das **nicht** treffen darf.
        """
        assert PUNKT_ENV.search("Kopieren nach `.env` und anpassen")
        assert PUNKT_ENV.search("cp .env.example .env")
        assert PUNKT_ENV.search("**Ablegen** in einer `.env` neben dem Quellbaum")
        assert PUNKT_ENV.search("`.env` steht in `.gitignore`")
        assert not PUNKT_ENV.search("Vollstaendig mit Erlaeuterungen in `.env.example`.")

    def test_die_dateimenge_waechst_mit_dem_ordner(self) -> None:
        """Eine neue Betreiberdatei unter `docs/` faellt von selbst darunter."""
        namen = {str(datei.relative_to(BAUM)) for datei in betreiberdateien()}

        assert len(namen) >= MINDESTENS_BETREIBERDATEIEN
        assert {".env.example", "README.md", "docs/betrieb.md"} <= namen
