"""CLI-Einstieg des Oracle-Dev-Flows: **ein Modul, ein Lauf** (Auftrag 25a §3.5).

```text
python -m tools.oracle_dev run-modul --modul a --datei blatt.pdf
python -m tools.oracle_dev run-modul --modul b --eingabe modul-b.json
```

## Was Auftrag 28 hier entfernt hat

Die Unterbefehle **`run` und `chat`** samt `tools/oracle_dev/session.py`,
`tools/oracle_dev/interactive.py` und den Fixtures `aufgabe-01.json` und
`szenario-01.json`. Sie fuhren einen Durchstich A → B → C ueber die echten
Routen und begannen mit `POST /api/oracle/exercise` und einem `OracleInput` aus
Canvasbild und strukturierter Szene. Diese Route und dieser Vertrag sind
entfallen (Redesign §4.1) — die beiden Befehle haben damit **keinen Eingang
mehr** und liessen sich nicht reparieren, ohne den Durchstich neu zu erfinden.
Er entsteht wieder, wenn Auftrag 29 Modul B auf `subexercise_id` umgestellt hat.

Was bleibt, ist der Befehl, um den es Lino geht: `run-modul`.

## Was hier niemals ausgegeben wird

Systemprompt, API-Schluessel, das base64 der Datei und jeder Anbietertext. Von
den Prompts erscheint ausschliesslich Kennung, Fassung und Kurz-Hash.
"""

from __future__ import annotations

import argparse
import asyncio
import pathlib
import sys
from collections.abc import Callable, Sequence

from app.core.config import Settings
from app.core.ids import RandomIdFactory, SystemClock
from app.oracle.composition import ProviderZweigError, build_oracle_provider
from app.oracle.provider import OracleProvider
from app.storage.datenbank import Datenbank, DatenbankPfadError, aufloesen, verbinde
from app.storage.konfiguration import KonfigurationsError
from app.storage.migrationen import DatenbankVersionError, pruefe_version
from app.storage.promptspeicher import PromptError
from app.storage.transkript import REGISTER, oeffne_schreiber
from tools.oracle_dev.einzellauf import (
    BEISPIELEINGABE,
    JSON_MODULE,
    MEDIENTYP_JE_ENDUNG,
    MODULE,
    STANDARDANTWORT,
    EinzellaufError,
    fuehre_einzellauf_aus,
    lies_eingabedatei,
    lies_quelldatei,
    protokollzeilen,
    schreibe_datei,
)
from tools.oracle_dev.providers import (
    ReplayError,
    ReplayProvider,
    lies_eine_antwort,
)

#: Der einzige in diesem Auftrag unterstützte Provider.
PROVIDER_REPLAY = "replay"

#: Exitcodes. Getrennt, damit ein Skript den Unterschied sieht.
EXIT_OK = 0
EXIT_LAUF_GESCHEITERT = 1
EXIT_BEDIENFEHLER = 2

#: Ein Schreiber nimmt genau eine fertige Ausgabezeile entgegen.
Schreiber = Callable[[str], None]


class BedienungsError(Exception):
    """Der Aufruf war falsch — kein Fachbefund des Oracle."""


# --- Argumente ------------------------------------------------------------------


def baue_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="oracle-dev",
        description=(
            "Fuehrt genau EINEN Providerlauf eines Moduls aus und zeigt ihn "
            "vollstaendig. Vorgabe ist Replay: kein Netz, keine Kosten."
        ),
    )
    unterbefehle = parser.add_subparsers(dest="befehl", required=True)

    # Auftrag 25a §3.5: ein Befehl, ein Modul, ein Lauf. Seit Auftrag 28 der
    # einzige Befehl — `run` und `chat` haben mit `POST /api/oracle/exercise`
    # ihren Eingang verloren (siehe Modulkopf).
    einzeln = unterbefehle.add_parser(
        "run-modul",
        help="Genau einen Lauf eines Moduls ausfuehren und vollstaendig zeigen.",
        description=(
            "Fuehrt EINEN Providerlauf des gewaehlten Moduls auf EINER Eingabe aus "
            "und zeigt Zweig, Modell, Prompt-ID und -Hash, die gesendeten Bloecke, "
            "die Rohantwort, das geparste Ergebnis und die Dauer."
        ),
        epilog=(
            "Modul A nimmt --datei ("
            + ", ".join(sorted(MEDIENTYP_JE_ENDUNG))
            + "). Beispieleingaben fuer B und C: "
            + ", ".join(f"{modul}={BEISPIELEINGABE[modul]}" for modul in JSON_MODULE)
        ),
    )
    einzeln.add_argument(
        "--modul",
        choices=list(MODULE),
        required=True,
        help="a = Aufgabe (Datei), b = Solver, c = Reconsult.",
    )
    einzeln.add_argument(
        "--datei",
        type=pathlib.Path,
        default=None,
        help="Das Aufgabenblatt fuer Modul A: Bild oder PDF. Nur fuer --modul a.",
    )
    einzeln.add_argument(
        "--eingabe",
        type=pathlib.Path,
        default=None,
        help="JSON-Eingabe fuer Modul B oder C. Beispiele siehe unten.",
    )
    einzeln.add_argument(
        "--user",
        default=None,
        help=(
            "Nutzerkennung, gegen deren Kontingent dieser Lauf zaehlt. "
            "Vorgabe: die config-Zeile cli.default_user_id."
        ),
    )
    einzeln.add_argument(
        "--ohne-deckel",
        action="store_true",
        help=(
            "Kostendeckel fuer diesen Lauf uebersteuern. Erscheint in der "
            "Ausgabe UND im runs-Transkript; still umgangen wird er nie."
        ),
    )
    einzeln.add_argument(
        "--echt",
        action="store_true",
        help=(
            "Echter Providerlauf statt Replay. KOSTET GELD. Verlangt zusaetzlich "
            "TIH_ORACLE_API_KEY und TIH_ORACLE_MODEL; ohne beides bricht der Aufruf ab."
        ),
    )
    einzeln.add_argument(
        "--antwort",
        type=pathlib.Path,
        default=None,
        help="Vorbereitete Modellausgabe fuer den Replay-Zweig (Vorgabe je Modul).",
    )
    einzeln.add_argument(
        "--out",
        type=pathlib.Path,
        default=None,
        help=(
            "Protokoll zusaetzlich in diese Datei schreiben, damit zwei Laeufe "
            "vergleichbar sind. ACHTUNG: enthaelt bei Modul B und C die Loesung — "
            "deshalb ist ein Pfad im Quellbaum ausgeschlossen."
        ),
    )
    return parser


async def _run_modul(args: argparse.Namespace, schreiben: Schreiber) -> int:
    """Auftrag 25a §3.5 — ein Befehl, ein Modul, ein Lauf.

    Kein `create_app()`, keine Sitzung, keine Route. **Aber eine Datenbank:**
    Seit Auftrag 28 kommen Prompt, Zeitzahlen, Klassenblock und Kostendeckel aus
    ihr (Grundsatz K), und Modul A schreibt sein Ergebnis hinein. Ohne sie gibt
    es keinen Systemprompt — und einen Ersatztext gibt es ausdruecklich nicht.
    """
    settings = Settings()
    eingabe = None
    datei = None
    if args.modul == "a":
        if args.datei is None:
            raise BedienungsError("Modul A braucht --datei (Bild oder PDF).")
        if args.eingabe is not None:
            raise BedienungsError("--eingabe gilt fuer Modul B und C, nicht fuer A.")
        datei = lies_quelldatei(args.datei)
        schreiben(f"Eingabe              : {args.datei} ({datei.media_type})")
    else:
        if args.datei is not None:
            raise BedienungsError("--datei gilt nur fuer Modul A.")
        if args.eingabe is None:
            raise BedienungsError(
                f"Modul {args.modul.upper()} braucht --eingabe. "
                f"Beispiel: {BEISPIELEINGABE[args.modul]}"
            )
        eingabe = lies_eingabedatei(args.eingabe)
        schreiben(f"Eingabe              : {args.eingabe}")

    provider, zweig = _waehle_einzellaufprovider(args, settings)
    datenbank = _oeffne_datenbank(settings, schreiben)
    schreiben("")
    try:
        lauf = await fuehre_einzellauf_aus(
            modul=args.modul,
            provider=provider,
            zweig=zweig,
            datenbank=datenbank,
            eingabe=eingabe,
            datei=datei,
            user_id=args.user,
            ohne_deckel=args.ohne_deckel,
        )
    finally:
        # Der echte Zweig haelt einen Verbindungspool. Ein Einzellauf endet
        # gleich — ohne dieses `aclose()` bliebe er offen und meldete sich als
        # Warnung an einer Stelle, an der niemand sie erwartet.
        schliessen = getattr(provider, "aclose", None)
        if callable(schliessen):
            await schliessen()
        REGISTER.loesche()
        datenbank.schliessen()

    zeilen = protokollzeilen(lauf)
    for zeile in zeilen:
        schreiben(zeile)

    if args.out is not None:
        geschrieben = schreibe_datei(args.out, zeilen)
        schreiben("")
        schreiben(f"Protokoll geschrieben: {geschrieben}")

    return EXIT_OK if lauf.gelungen else EXIT_LAUF_GESCHEITERT


def _oeffne_datenbank(settings: Settings, schreiben: Schreiber) -> Datenbank:
    """Oeffnet die Datenbank des Einzellaufs und schaltet `runs` ein.

    Bericht 25a §14.2 verlangt **dieselbe** `runs`-Tabelle wie im Betrieb und
    verbietet einen zweiten Speicher. Deshalb wird hier nichts Eigenes gefuehrt —
    der Zugang aus `app/oracle/provider_runner.py` fragt beim Lauf das Register,
    und das Register bekommt hier seinen Schreiber.

    Bis Auftrag 28 lief der Einzellauf auch **ohne** Datenbank weiter, weil er
    von ihr nur das Protokoll brauchte. Das geht nicht mehr: Der Prompt steht in
    der Tabelle. Ein Abbruch mit der Anlegeanweisung ist deshalb die einzige
    ehrliche Antwort — ein Lauf mit unbekanntem Systemprompt waere keiner.
    """
    REGISTER.loesche()
    if not settings.db_path:
        raise BedienungsError(
            "Kein TIH_DB_PATH konfiguriert. Seit Auftrag 28 stehen Prompt, "
            "Zeitgrenzen, Klassenblock und Kostendeckel in der Datenbank. "
            "Anlegen mit: python -m tools.datenbank init"
        )
    ziel = aufloesen(settings.db_path)
    if not ziel.exists():
        raise BedienungsError(
            f"Keine Datenbank unter {ziel}. Anlegen mit: "
            f"python -m tools.datenbank init"
        )
    datenbank = verbinde(ziel, anlegen=False)
    try:
        pruefe_version(datenbank)
    except DatenbankVersionError:
        datenbank.schliessen()
        raise
    REGISTER.setze(
        oeffne_schreiber(datenbank, ids=RandomIdFactory(), clock=SystemClock())
    )
    schreiben(f"Transkript           : ein -> {datenbank.pfad}")
    return datenbank


def _waehle_einzellaufprovider(
    args: argparse.Namespace, settings: Settings
) -> tuple[OracleProvider, str]:
    """Replay als Vorgabe; echt nur mit Flag **und** konfiguriertem Schluessel.

    Zwei Bedingungen und nicht eine: Ein gesetzter Schluessel allein darf keinen
    Lauf ausloesen (eine `.env` aus einem anderen Dienst wuerde sonst Geld
    kosten), und das Flag allein darf es auch nicht — es gaebe sonst einen
    scharfen Zweig ohne Zugang, der erst beim Senden auffiele.
    """
    if not args.echt:
        antwort = args.antwort or STANDARDANTWORT[args.modul]
        return (
            ReplayProvider(lies_eine_antwort(antwort)),
            f"replay (offline, keine Kosten, Antwort aus {antwort.name})",
        )

    scharf = settings.model_copy(
        update={"oracle": settings.oracle.model_copy(update={"branch": "anthropic"})}
    )
    gruende = scharf.check_provider_branch()
    if gruende:
        raise BedienungsError(
            "--echt schaltet den Zweig anthropic scharf, und der ist nicht "
            "vollstaendig konfiguriert: " + " ".join(gruende)
        )
    return (
        build_oracle_provider(scharf),
        f"ECHT — anthropic, Modell {scharf.oracle.model}. Dieser Lauf kostet Geld.",
    )


def main(argv: Sequence[str] | None = None, schreiben: Schreiber = print) -> int:
    args = baue_parser().parse_args(argv)
    try:
        return asyncio.run(_run_modul(args, schreiben))
    except (
        BedienungsError,
        EinzellaufError,
        ReplayError,
        ProviderZweigError,
        DatenbankPfadError,
        DatenbankVersionError,
        KonfigurationsError,
        PromptError,
    ) as fehler:
        schreiben(f"Bedienfehler: {fehler}")
        return EXIT_BEDIENFEHLER


if __name__ == "__main__":  # pragma: no cover - der Prozesseinstieg selbst
    sys.exit(main())
