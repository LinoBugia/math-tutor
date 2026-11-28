"""Modul-eigener Kompositionspunkt (Auftrag 14 §4, §10).

`app/main.py` verdrahtet aus Welle A nur den fachlich leeren `OracleEngine`-Port
und kennt weder die Fachmodule noch den Promptresolver. Ohne einen Weg, das
Modul **ohne** Änderung an der App-Factory zusammenzusetzen, wäre das gesamte
Oracle in Welle B nicht erreichbar.

Deshalb baut sich das Modul beim ersten Zugriff selbst zusammen — aus dem, was
die App-Factory ohnehin bereitstellt (`settings`, `id_factory`, `datenbank`) — und
legt sein Ergebnis unter einem oracle-eigenen Schlüssel in `app.state` ab. Es
wird nichts überschrieben und nichts Gemeinsames verändert.

**Warum das ohne Lock sicher ist.** `_baue()` enthält kein `await`. Zwischen der
Prüfung „ist der Schlüssel gesetzt?" und dem Setzen kann deshalb kein anderer
Task laufen; die Event-Loop wechselt nur an Await-Punkten. Zwei gleichzeitige
Requests können also nicht zwei Repositories erzeugen.

**Die Vorgabe ist der sichere Nichtzustand.** Ohne freigegebene
Runtime-HTTP-Dependency lässt sich kein echter Transport bauen, also entsteht
`NotConfiguredOracleProvider`. Der gesamte Servicepfad läuft trotzdem und endet
in `provider_not_configured` statt in erfundener Mathematik. Der Austausch gegen
den echten Adapter steht als serieller Integrationsschritt in
`docs/oracle-modul.md`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from app.core.config import Settings
from app.core.ids import Clock, IdFactory, SystemClock
from app.oracle.aufgabe import (
    AufgabeAnsicht,
    AufgabenEintrag,
    AufgabenListe,
    AufgabenModul,
    Dateigrenzen,
    TeilaufgabeAnsicht,
)
from app.oracle.cost_guard import Nutzerdeckel
from app.oracle.provider import NotConfiguredOracleProvider, OracleProvider
from app.oracle.provider_runner import ProviderGateway
from app.oracle.save_solution import AgentSaves
from app.oracle.unpaid import UNPAID_REASONS
from app.oracle.zeitschichten import Zeitstaffel, zeitstaffel_aus_konfiguration
from app.storage.datenbank import Datenbank
from app.storage.inhalte import Inhalte
from app.storage.konfiguration import Konfiguration
from app.storage.promptspeicher import PromptResolver
from app.storage.symbolstammdaten import Symbolstammdaten
from app.storage.transkript import Laufzaehler

#: Schlüssel in `app.state`. Oracle-eigen, damit er mit nichts kollidiert.
ORACLE_STATE_KEY = "oracle_module"


class ProviderZweigError(RuntimeError):
    """Der konfigurierte Providerzweig lässt sich nicht bauen.

    Ein Startabbruch und ausdrücklich **kein** Rückfall auf `replay`: Der
    Betreiber hat einen echten Zweig verlangt, und ihn heimlich durch den
    kostenlosen zu ersetzen hieße, dass jemand auf eine echte Antwort wartet,
    die nie kommt.
    """


#: Sprache, in der der Klassenblock von Modul A angefordert wird.
#:
#: `"en"` und kein Vorgabewert im Stammdatenleser (Bericht 34 §9.1): Der
#: A-Prompt ist englisch, also wird der Block englisch **angefragt**. Was
#: geliefert wird, sagt der Rueckgabewert — heute `de`, nach Auftrag 35 `en`, und
#: beides steht im `runs`-Transkript.
KLASSENBLOCK_SPRACHE = "en"


@dataclass(frozen=True)
class OracleModule:
    """Die zusammengesetzten Bausteine des Oracle-Moduls.

    Since the cut of modules B and C one module runs a provider: module A
    (`aufgaben`). The solution comes from the oracle sub-agent (`saves`), and
    `GET /get-solution/{subexerciseId}` reads it from the store (`inhalte`).
    """

    aufgaben: AufgabenModul
    provider: OracleProvider
    prompts: PromptResolver
    inhalte: Inhalte
    staffel: Zeitstaffel
    #: Fuer Zeilen, die **je Anfrage** gelesen werden (Grundsatz K: ohne Cache).
    konfiguration: Konfiguration
    #: The write path of the oracle sub-agent: `POST /save-solution` and the
    #: class list of `GET /symbol-classes` (order W1-02).
    saves: AgentSaves

    def liste(self) -> AufgabenListe:
        """Die vorhandenen Aufgaben, die juengste zuerst — Auftrag 37 §2.

        **Die Obergrenze wird bei jedem Aufruf gelesen.** `Konfiguration` hat
        keinen Cache, und das ist hier die Zusage: Setzt Lino die Zeile
        `exercise_list.max_entries` um, gilt sie bei der naechsten Anfrage, ohne
        Neustart. Ein Wert ausserhalb des Bereichs bricht laut ab
        (`KonfigurationsError`), nie mit einer stillen Vorgabe.

        Von Hand uebersetzt wie `ansicht()`, und aus demselben Grund: Eine
        automatische Uebernahme der Zeile naehme jedes spaeter hinzugefuegte
        Datenbankfeld mit.
        """
        grenze = self.konfiguration.ganzzahl("exercise_list.max_entries")
        return AufgabenListe(
            exercises=[
                AufgabenEintrag(
                    exercise_id=eintrag.aufgabe.id,
                    source_file=eintrag.aufgabe.source_file,
                    created_at=eintrag.aufgabe.created_at,
                    subexercise_count=eintrag.teilaufgaben,
                )
                for eintrag in self.inhalte.juengste_aufgaben(grenze)
            ]
        )

    def ansicht(self, aufgabe_id: str) -> AufgabeAnsicht | None:
        """Die Client-Sicht auf eine Aufgabe — `None`, wenn es sie nicht gibt.

        Sie steht hier und nicht im Router, weil `router_client.py` die
        Persistenz nicht kennen darf
        (`tests/contract/test_kein_transkript_ueber_http.py`): Ein Router, der
        `app.storage.inhalte` importieren duerfte, duerfte auch
        `app.storage.transkript` importieren, und dann waere die Zusage „kein
        Transkript ueber HTTP" eine Frage der Aufmerksamkeit.

        **Kein Loesungsfeld, auch keins, das man ableiten koennte.**
        `sol_counter` steht in `Teilaufgabe` und wird hier nicht uebernommen —
        `TeilaufgabeAnsicht` hat kein Feld dafuer, und das ist der Grund, warum
        diese Uebersetzung von Hand geschrieben ist statt als
        `model_validate(dataclass)`: Eine automatische Uebernahme haette jedes
        spaeter hinzugefuegte Datenbankfeld mitgenommen.
        """
        aufgabe = self.inhalte.aufgabe(aufgabe_id)
        if aufgabe is None:
            return None
        return AufgabeAnsicht(
            exercise_id=aufgabe.id,
            source_file=aufgabe.source_file,
            created_at=aufgabe.created_at,
            subexercises=[
                TeilaufgabeAnsicht(
                    subexercise_id=teil.id,
                    ordinal=teil.ordinal,
                    label=teil.label,
                    subexercise_md=teil.subexercise_md,
                    ambiguity=teil.ambiguity,
                    symbol_classes=list(teil.symbol_classes),
                )
                for teil in self.inhalte.teilaufgaben(aufgabe.id)
            ],
        )


def build_oracle_provider(settings: Settings) -> OracleProvider:
    """Wählt den Provider anhand des konfigurierten Zweigs (Auftrag 25a §3.2).

    Zwei Zweige, ausdrücklich konfiguriert, ohne Zwischenstufe:

    ``replay`` — die **Vorgabe**. Kein Netz, kein Schlüssel, $0. Es entsteht
    `NotConfiguredOracleProvider`: Der gesamte Servicepfad läuft, endet aber in
    `provider_not_configured` statt in erfundener Mathematik. Ein
    Platzhalterprovider, der „vorläufige" Mathematik liefert, wäre von einem
    echten nicht zu unterscheiden — und ein Tutor würde sie einem Lernenden
    gegenüber vertreten.

    ``anthropic`` — der echte Transport. Er verlangt Schlüssel und Modell-ID und
    **verweigert den Start**, wenn eines fehlt. Kein stiller Rückfall auf
    `replay`: Der Betreiber hat einen bezahlten Lauf verlangt, und ein Host, der
    stattdessen schweigend `provider_not_configured` liefert, lässt jemanden auf
    eine Antwort warten, die nie kommt.

    Bis Auftrag 25a gab es diesen zweiten Zweig nicht — der Adapter bekam seinen
    `AsyncHttpTransport` injiziert und die `httpx`-Hülle fehlte. Sie steht jetzt
    in `app/oracle/http_transport.py`.
    """
    if not settings.oracle.ist_echter_zweig:
        return NotConfiguredOracleProvider(
            provider=settings.oracle.provider,
            model=settings.oracle.model,
        )

    gruende = settings.check_provider_branch()
    if gruende:
        raise ProviderZweigError(" ".join(gruende))

    # Erst hier importiert und nicht oben: Der Vorgabezweig soll ohne die
    # HTTP-Bibliothek auskommen. Wer `replay` fährt, laedt keinen Transportcode
    # und braucht `httpx` nicht — auch dann nicht, wenn ein Deployment eines
    # Tages ohne sie gebaut wird.
    from app.oracle.anthropic_provider import AnthropicOracleProvider
    from app.oracle.http_transport import HttpxTransport

    schluessel = settings.oracle.api_key
    modell = settings.oracle.model
    if schluessel is None or modell is None:  # pragma: no cover - von oben ausgeschlossen
        raise ProviderZweigError("Zweig anthropic ohne Schluessel oder Modell.")

    return AnthropicOracleProvider(
        api_key=schluessel,
        model=modell,
        transport=HttpxTransport(),
    )


def build_oracle_module(
    *,
    settings: Settings,
    id_factory: IdFactory,
    datenbank: Datenbank,
    provider: OracleProvider | None = None,
    clock: Clock | None = None,
) -> OracleModule:
    """Setzt das Modul zusammen. Jeder Baustein ist ersetzbar.

    Die Ersetzbarkeit ist der Grund, warum die gesamte Fachlogik ohne
    Modellkosten prüfbar ist: Tests setzen einen skriptgesteuerten Provider ein
    und lassen alles andere unverändert laufen.

    ## Ein Kostendeckel, nicht zwei (Auftrag 29 §7, Kriterium 10)

    Bis Auftrag 28 standen hier zwei: `ProviderBudget` je Oracle-Sitzung für die
    Module B und C, `Nutzerdeckel` je Nutzer und Zeitfenster für Modul A. Beide
    trugen **je eine eigene globale Notbremse** — dieselbe Zahl
    `max_provider_runs_per_window`, zweimal gezählt. Ein Host an der Grenze hätte
    also in Wahrheit das Doppelte ausgegeben, und keiner der beiden Zähler hätte
    davon gewusst.

    Jetzt gibt es **einen** Deckel, gebaut an genau dieser Stelle. Er zählt je
    Nutzer und je Zeitfenster, über Prozessgrenzen hinweg (`bestand` über
    `runs`, Auftrag 28a §3) und innerhalb des Prozesses gegen gleichzeitige
    Anfragen. Die Oracle-Sitzung als Schlüssel ist mit dem Sitzungsmodell
    entfallen (Redesign §9.1). Since the cut of modules B and C the one module it
    counts is module A; the command line's single run goes through the same cap
    (`baue_zugang()`).
    """
    tatsaechlicher_provider = provider or build_oracle_provider(settings)

    # Grundsatz K: Zeitzahlen, Prompts, Grenzen und Deckel kommen aus der
    # Tabelle. `zeitstaffel_aus_konfiguration()` prueft die Ordnung **beim
    # Lesen** und bricht laut ab, statt sich spaeter als `504 request_timeout`
    # zu tarnen (Befund B-3).
    konfiguration = Konfiguration(datenbank)
    staffel = zeitstaffel_aus_konfiguration(konfiguration)
    resolver = PromptResolver(datenbank)
    inhalte = Inhalte(datenbank)
    uhr = clock or SystemClock()

    #: Der **eine** Kostendeckel des Hosts. Er wird hier gebaut; ein Fachmodul,
    #: das ihn selbst baute, hätte einen eigenen Prozesszähler und damit ein
    #: eigenes Kontingent.
    deckel = baue_nutzerdeckel(konfiguration, datenbank=datenbank, clock=uhr)
    vorgabenutzer = konfiguration.text("cli.default_user_id")

    basiszugang = ProviderGateway(
        provider=tatsaechlicher_provider,
        timeout_seconds=staffel.provider_lauf_sekunden,
        request_budget_seconds=staffel.routengrenze_sekunden,
    )

    def zugang(user_id: str | None, subexercise_id: str | None) -> ProviderGateway:
        """Der Providerzugang eines Laufs — **immer** mit demselben Deckel.

        `user_id` kommt aus `exercises.user_id`, solange dort etwas steht; sonst
        gilt die Vorgabezeile. Solange `users` leer ist, teilen sich damit alle
        Aufrufer ein Kontingent — exakt bei einem Lernenden, ein offener Punkt
        ab zweien (Auftrag 28a §8, Stufe P).
        """
        nutzer = user_id or vorgabenutzer
        return basiszugang.gebunden_an(
            lambda: deckel.verbrauche(nutzer),
            user_id=nutzer,
            subexercise_id=subexercise_id,
        )

    aufgaben = AufgabenModul(
        gateway=zugang(None, None),
        prompts=resolver,
        stammdaten=Symbolstammdaten(datenbank, konfiguration=konfiguration),
        inhalte=inhalte,
        grenzen=Dateigrenzen.aus_konfiguration(konfiguration),
        ids=id_factory,
        sprache=KLASSENBLOCK_SPRACHE,
    )
    saves = AgentSaves(
        inhalte=inhalte,
        stammdaten=Symbolstammdaten(datenbank, konfiguration=konfiguration),
        ids=id_factory,
        clock=uhr,
        # The class block in the language module A asks for:
        # `GET /symbol-classes` hands the oracle exactly that list.
        sprache=KLASSENBLOCK_SPRACHE,
        # Read at the moment a save would write over a curated version in
        # effect — the row the operator sets in the console, so it takes effect
        # at the next request. `auswahl()` is the checked reader: a value outside
        # `off|on` ends the request loudly instead of reading as "off". The check
        # itself stands in the write path (`Inhalte.save_agent_version`).
        may_revise_curated=lambda: konfiguration.auswahl("reconsult.revise_curated") == "on",
    )
    return OracleModule(
        aufgaben=aufgaben,
        provider=tatsaechlicher_provider,
        prompts=resolver,
        inhalte=inhalte,
        staffel=staffel,
        konfiguration=konfiguration,
        saves=saves,
    )


def baue_nutzerdeckel(
    konfiguration: Konfiguration,
    *,
    datenbank: Datenbank | None = None,
    clock: Clock | None = None,
) -> Nutzerdeckel:
    """Der eine Kostendeckel: je Nutzer und Zeitfenster, plus globale Notbremse.

    **Er zaehlt ueber Prozessgrenzen** (Auftrag 28a §3). Mit `datenbank` bekommt
    er einen zweiten Zaehler: ein Fenster ueber `runs`, also ueber die Laeufe,
    die tatsaechlich bezahlt wurden. Das ist die Stelle, an der **CLI und Route
    denselben Deckel sehen** — beide lesen dieselbe Tabelle. Ohne `datenbank`
    bleibt es beim Prozesszaehler; das ist die Lage in Tests, die ohne Datenbank
    bauen, und ausdruecklich nicht die des Betriebs.

    Der Fensteranfang kommt aus der **Wanduhr** und nicht aus `time.monotonic`:
    `runs.created_at` ist ein Zeitstempel, und monotone Zeit ist zwischen zwei
    Prozessen nicht vergleichbar.
    """
    fenster_sekunden = konfiguration.zahl("provider_run_window_seconds")
    return Nutzerdeckel(
        je_nutzer=konfiguration.ganzzahl("max_provider_runs_per_user_window"),
        je_fenster=konfiguration.ganzzahl("max_provider_runs_per_window"),
        fenster_sekunden=fenster_sekunden,
        bestand=_bestand_aus_runs(datenbank, fenster_sekunden, clock or SystemClock()),
    )


def baue_zugang(
    *,
    provider: OracleProvider,
    staffel: Zeitstaffel,
    konfiguration: Konfiguration,
    deckel: Nutzerdeckel | None = None,
    user_id: str | None = None,
    subexercise_id: str | None = None,
    datenbank: Datenbank | None = None,
    clock: Clock | None = None,
) -> ProviderGateway:
    """Ein Providerzugang **mit Kostendeckel** — der Weg der Einzellauf-CLI.

    Bis Auftrag 29 hiess diese Funktion `baue_aufgaben_gateway` und gehoerte
    Modul A. Sie gehoert jetzt keinem Modul mehr: Seit die beiden Deckel einer
    sind, baut `build_oracle_module()` den Zugang des Hosts selbst, und was hier
    bleibt, ist die Bauform fuer **einen** Lauf ausserhalb einer laufenden App.

    Sie steht weiterhin hier und nicht in `tools/`: Ein Werkzeug, das die einzige
    Kostenbremse umgeht, ist genau dann gefaehrlich, wenn es am meisten benutzt
    wird — und es soll dieselbe Bauform benutzen wie der Betrieb, nicht eine
    zweite daneben.

    `user_id` ohne Angabe ist `cli.default_user_id` — eine Zeile und keine
    Konstante, damit Lino zwei Tuning-Sessions auseinanderhalten kann, ohne Code
    anzufassen. `subexercise_id` steht in jeder `runs`-Zeile dieses Zugangs; ein
    Lauf der CLI ist damit im Transkript von einem Betriebslauf nicht zu
    unterscheiden, und genau dafuer ist die CLI da.
    """
    nutzer = user_id or konfiguration.text("cli.default_user_id")
    genommen = deckel or baue_nutzerdeckel(konfiguration, datenbank=datenbank, clock=clock)
    return ProviderGateway(
        provider=provider,
        timeout_seconds=staffel.provider_lauf_sekunden,
        request_budget_seconds=staffel.routengrenze_sekunden,
    ).gebunden_an(
        lambda: genommen.verbrauche(nutzer), user_id=nutzer, subexercise_id=subexercise_id
    )


#: `runs.error`-Werte von Laeufen, die **nie hinausgegangen** sind.
#:
#: Seit Auftrag 29 sind es zwei Gruende und nicht mehr drei: `BUDGET_REASON`
#: gehoerte dem Sitzungsdeckel, und den gibt es nicht mehr (§7, Kriterium 10).
#:
#: Ein am Deckel abgewiesener Lauf hinterlaesst eine Zeile, kostet aber nichts.
#: Zaehlte sie mit, hielte sich ein erreichtes Fenster durch seine eigenen
#: Ablehnungen am Leben — und die Ablehnungen eines Nutzers koennten die globale
#: Notbremse fuer alle ausloesen. Die Form ist die von `_hostgrund()` in
#: `provider_runner.py`: `<code>:<reason>`.
#:
#: **Since order 45 this name is not a list of its own any more.** It is *the
#: same object* as `app.oracle.unpaid.UNPAID_REASONS` — the one place the set
#: stands at, with the rule that decides membership and the reason per entry.
#: The name stays because `tools/datenbank/katalog.py` imports it from here, and
#: `tools/` is not touched by order 45. A third reason came with it: a run the
#: gateway refused because no provider is configured never went out either.
#: `tests/oracle/test_unpaid_runs.py` holds the identity of the two names.
UNBEZAHLTE_GRUENDE: tuple[str, ...] = UNPAID_REASONS


def _bestand_aus_runs(
    datenbank: Datenbank | None, fenster_sekunden: float, clock: Clock
) -> Callable[[str | None], int] | None:
    """Die Abfrage, die zaehlt, was schon bezahlt wurde — oder `None`.

    Getrennt von `baue_aufgaben_gateway` gehalten, damit die eine Stelle, an der
    das Zeitfenster ausgerechnet wird, benannt und einzeln pruefbar ist.
    """
    if datenbank is None:
        return None
    zaehler = Laufzaehler(datenbank)

    def bestand(schluessel: str | None) -> int:
        beginn = clock.now() - timedelta(seconds=fenster_sekunden)
        return zaehler.seit(
            beginn, user_id=schluessel, ohne_gruende=UNBEZAHLTE_GRUENDE
        )

    return bestand


def get_oracle_module(app: Any) -> OracleModule:
    """Liefert das Modul der Anwendung und baut es beim ersten Zugriff.

    `app` ist weit typisiert, damit diese Datei nicht von FastAPI abhängt — sie
    braucht nur ein Objekt mit `.state`.
    """
    vorhanden = getattr(app.state, ORACLE_STATE_KEY, None)
    if isinstance(vorhanden, OracleModule):
        return vorhanden

    modul = build_oracle_module(
        settings=app.state.settings,
        id_factory=app.state.id_factory,
        datenbank=app.state.datenbank,
        clock=getattr(app.state, "clock", None),
    )
    setattr(app.state, ORACLE_STATE_KEY, modul)
    return modul


def install_oracle_module(app: Any, modul: OracleModule) -> None:
    """Setzt ein vorbereitetes Modul ein — für Tests und den späteren Live-Pfad.

    Damit lässt sich der echte Adapter nach der Dependency-Freigabe einhängen,
    ohne dass diese Datei ihn kennen müsste.
    """
    setattr(app.state, ORACLE_STATE_KEY, modul)
