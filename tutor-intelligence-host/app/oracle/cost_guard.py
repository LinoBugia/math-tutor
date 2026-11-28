"""Der Kostendeckel: harte Obergrenze der bezahlten Providerlaeufe.

Der Host ist der einzige Dienst des Projekts, der Geld ausgibt. Gedeckelt wird
deshalb nicht optional, sondern immer — und seit Auftrag 29 an **einer** Stelle.

## Was gezaehlt wird

The provider runs of **module A**, per user and time window, including the
retries from `provider_runner.py`: an upload through `POST /api/exercises` and a
single run of `tools/oracle_dev`. Since modules B and C were removed (the state
before that is kept at the git tag `archive/oracle-modules-b-c`), module A is the
only module that calls a model inside the host; until then the cap counted the
runs of A, B and C together. The mechanism and the defaults did not change with
that. Ein Wiederholversuch kostet genauso viel wie ein erster Versuch; ihn nicht
zu zaehlen hiesse, die Haelfte der moeglichen Ausgaben nicht zu sehen.

## Wo der Zaehler sitzt und warum genau dort

`ProviderGateway.run()` ist der einzige Weg von Modul A zum Provider. Der
Nutzerbezug liegt aber nicht im Zugang — die Module kennen keinen Nutzer.
Deshalb bindet `app/oracle/composition.py` den Zugang: `gebunden_an()` liefert
eine leichte Kopie, deren Rueckruf vor jedem einzelnen Providerlauf feuert. Die
Fachmodule bekommen sie unveraendert als `gateway=` uebergeben und merken davon
nichts.

## Warum es seit Auftrag 29 nur noch einen Deckel gibt

Bis dahin standen hier zwei Klassen: `ProviderBudget` zaehlte je **Oracle-Sitzung**
(Module B und C), `Nutzerdeckel` je **Nutzer und Zeitfenster** (Modul A). Die
Oracle-Sitzung gibt es nach Redesign §9.1 nicht mehr — aber das war nicht der
eigentliche Schaden. Der lag darin, dass **beide** eine globale Notbremse
mitfuehrten, beide mit derselben Zahl `max_provider_runs_per_window`. Wer 200
Laeufe konfigurierte, bekam 400: zwei Zaehler, die nichts voneinander wussten.
Ein Deckel, der doppelt gilt, ist kein Deckel.

## Zwei Gefahren, zwei Zaehler — aber eine Klasse

**Je Nutzer und Fenster** — gegen den einzelnen entgleisten Aufrufer: eine
Schleife, ein hartnaeckiger Agent, ein Client mit einem Fehler in der
Wiederholung.

**Je Zeitfenster ueber alle Nutzer** — die Notbremse gegen das andere Muster:
viele Nutzer, jeder fuer sich brav unter seinem Deckel. Ohne sie waere der
Gesamtbetrag nur durch die Zahl der Nutzer begrenzt, und die legt der Aufrufer
fest.

Ein **Zeitfenster** und kein Konto ohne Ende: Ein Nutzer ist kein Griff, der mit
einem Neustart verschwindet — die erste Stunde eines Lernenden waere sonst sein
ganzes Kontingent.

## Ehrlich abgewiesen, nie still ueberschritten

Ist der Deckel erreicht, entsteht `HostError` — **bevor** der Lauf hinausgeht.
Wer die Grenze erreicht hat, bekommt eine Auskunft und keinen leeren Erfolg.

An upload answers with that error: `422 validation_failed` with the reason
`provider_budget_user_window_exhausted` at the cap per user, `503
provider_unavailable` with `provider_budget_window_exhausted` at the brake over
all users. The refused attempt stands in `runs` with that reason in `error` and
counts as unpaid (`app/oracle/unpaid.py`). Until modules B and C were removed, a
solve of module B turned the refusal into the state `failed`, which the agent
read through the long poll of `get-solution` as HTTP 200.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from app.core.errors import ErrorCode, HostError
from app.core.rate_limit import Fensterzaehler

#: Grund der Ablehnung am Nutzerkontingent.
NUTZER_REASON = "provider_budget_user_window_exhausted"

#: Grund der globalen Notbremse. Ausdruecklich ein anderer als oben: Die eine
#: Lage ist das Kontingent eines Aufrufers, die andere der ganze Host. Wer sie in
#: den Logs nicht unterscheiden kann, sucht den Fehler an der falschen Stelle.
GLOBAL_REASON = "provider_budget_window_exhausted"


class Nutzerdeckel:
    """Der Kostendeckel des Hosts: je **Nutzer und Zeitfenster** und global (V-4).

    Seit Auftrag 29 die **einzige** Klasse dieser Datei. Sie gilt fuer alle drei
    Fachmodule; `app/oracle/composition.py` baut genau eine Instanz und reicht
    sie durch.

    ## Wer der Nutzer ist, wenn niemand angemeldet ist

    Die `users`-Tabelle ist vorerst leer. Der Deckel braucht trotzdem einen
    Schluessel — sonst zaehlte er nichts, und ein Deckel, der nichts zaehlt, ist
    keiner. Die Einzellauf-CLI laeuft deshalb unter `cli.default_user_id`, und
    der Endpunkt unter der Kennung, die der Aufrufer mitbringt, sonst unter
    derselben Vorgabe. Solange es einen Lernenden gibt, ist das exakt; sobald es
    mehrere gibt, gibt es auch Anmeldungen.

    ## Zwei Zaehler, zwei verschiedene Luecken (Auftrag 28a §3)

    Bis Auftrag 28a zaehlte hier **nur** der Prozessspeicher. Ein CLI-Aufruf ist
    ein neuer Prozess: Deckel auf 1, fuenf Aufrufe, fuenf bezahlte Laeufe, kein
    Fehler (Host-Review 28, W-2). Deshalb steht neben dem Prozesszaehler jetzt
    `bestand` — eine Abfrage ueber `runs`, also ueber das, was tatsaechlich
    bezahlt wurde, und damit ueber Prozessgrenzen hinweg.

    | Zaehler | schliesst | sieht nicht |
    |---|---|---|
    | `bestand` (`runs`) | die Luecke **zwischen Aufrufen** | Laeufe, deren Zeile noch nicht steht |
    | `Fensterzaehler` (Prozess) | gleichzeitige Anfragen **im selben Prozess** | andere Prozesse |

    **Sie werden geprueft, nicht addiert.** Ein Lauf, dessen Zeile geschrieben
    ist, steht in beiden — addiert zaehlte er zweimal. Als zwei Bedingungen
    nebeneinander ist jede fuer sich eine wahre Aussage, und abgewiesen wird,
    sobald eine von beiden greift. Die Route behaelt ihren Prozesszaehler damit
    ausdruecklich; sie laeuft in **einem** Prozess und braucht die Deckung gegen
    Gleichzeitigkeit, die die Datenbankabfrage nicht geben kann.

    Ohne `bestand` verhaelt sich die Klasse wie vor Auftrag 28a. Das ist die
    Vorgabe fuer Tests, die den Deckel isoliert pruefen — im Betrieb setzt
    `baue_aufgaben_gateway()` den dauerhaften Zaehler immer.
    """

    def __init__(
        self,
        *,
        je_nutzer: int,
        je_fenster: int,
        fenster_sekunden: float,
        jetzt: Callable[[], float] = time.monotonic,
        bestand: Callable[[str | None], int] | None = None,
    ) -> None:
        self._nutzer = Fensterzaehler(
            grenze=je_nutzer, fenster_sekunden=fenster_sekunden, jetzt=jetzt
        )
        self._global = Fensterzaehler(
            grenze=je_fenster, fenster_sekunden=fenster_sekunden, jetzt=jetzt
        )
        #: Bereits bezahlte Laeufe im Fenster: `bestand(user_id)` je Nutzer,
        #: `bestand(None)` ueber alle. Ohne Angabe zaehlt nur der Prozess.
        self._bestand = bestand
        self._grenze_je_nutzer = je_nutzer
        self._grenze_je_fenster = je_fenster

    @property
    def grenze_je_nutzer(self) -> int:
        return self._nutzer.grenze

    def verbrauche(self, user_id: str) -> None:
        """Verbucht **einen begonnenen** Providerlauf oder weist ihn ab.

        Dieselbe Reihenfolge wie in `ProviderBudget` und aus demselben Grund:
        erst der Nutzer, dann die Notbremse. Ein Nutzer, der sein eigenes
        Kontingent aufgebraucht hat, soll nicht zusaetzlich vom gemeinsamen
        abbuchen.

        Der dauerhafte Bestand wird **vor** dem Prozesszaehler gelesen: Er ist
        die Aussage ueber ausgegebenes Geld, der andere nur ueber diesen Prozess.
        Wer schon zu viel bezahlt hat, soll das erfahren und nicht erst am
        Prozesszaehler scheitern.
        """
        if self._bestand is not None:
            if self._bestand(user_id) >= self._grenze_je_nutzer:
                raise HostError(
                    ErrorCode.VALIDATION_FAILED,
                    {"module": "oracle", "reason": NUTZER_REASON},
                )
            if self._bestand(None) >= self._grenze_je_fenster:
                raise HostError(
                    ErrorCode.PROVIDER_UNAVAILABLE,
                    {"module": "oracle", "reason": GLOBAL_REASON},
                )
        if not self._nutzer.erlaubt(user_id):
            raise HostError(
                ErrorCode.VALIDATION_FAILED,
                {"module": "oracle", "reason": NUTZER_REASON},
            )
        if not self._global.erlaubt("*"):
            raise HostError(
                ErrorCode.PROVIDER_UNAVAILABLE,
                {"module": "oracle", "reason": GLOBAL_REASON},
            )

    def aufraeumen(self) -> int:
        return self._nutzer.aufraeumen() + self._global.aufraeumen()


__all__ = [
    "GLOBAL_REASON",
    "NUTZER_REASON",
    "Nutzerdeckel",
]
