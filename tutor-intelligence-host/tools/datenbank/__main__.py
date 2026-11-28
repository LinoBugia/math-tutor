"""CLI-Einstieg des Datenbankwerkzeugs.

```text
python -m tools.datenbank init                 # anlegen, migrieren, alles fuellen
python -m tools.datenbank migrieren            # nur Schema
python -m tools.datenbank prompts-import       # prompts/*.md -> Tabelle, byte-genau
python -m tools.datenbank symbol-catalog-import   # ../symbol-taxonomie -> the catalog
python -m tools.datenbank symbol-catalog-export --target <dir>   # the catalog -> files
python -m tools.datenbank konfiguration        # alle Zeilen mit Wertebereich
python -m tools.datenbank konfiguration-anlegen   # fehlende Zeilen anlegen, sonst nichts
python -m tools.datenbank konfiguration-setzen --key … --wert …
python -m tools.datenbank konfiguration-grenzen-nachziehen   # min/max auf den Code
python -m tools.datenbank stand                # Version, Zeilenzahlen, Befunde
python -m tools.datenbank beispielaufgabe      # eine Beispielaufgabe MIT Loesung, $0
python -m tools.datenbank katalog              # was ist schon geloest: Fassungen, Kosten
python -m tools.datenbank transkripte          # die letzten Laeufe
python -m tools.datenbank transkripte --request-id <id>   # the runs of one request
```

**Was hier niemals ausgegeben wird:** ein Prompttext (nur Kennung, Fassung und
Hash), ein Providerschluessel, das base64 eines Bildes.

**Was hier ausgegeben werden kann:** Loesungsklartext, naemlich in
`transkripte --voll`. Das ist dieselbe bewusste Abkehr wie beim Einzellauf:
Invariante S schuetzt den **Browser** vor Loesungsinhalt, nicht die Konsole des
Betreibers. Ohne `--voll` steht dort nur die Zeilenform.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sqlite3
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from app.core.config import Settings
from app.oracle.prompts import MODUL_JE_PROMPT, PROMPT_ROOT
from app.oracle.tutor_voice import REPLY_WAIT_ROWS, reply_wait_findings
from app.storage.datenbank import Datenbank, DatenbankPfadError, verbinde
from app.storage.konfiguration import (
    ZEILEN,
    Konfiguration,
    KonfigurationsError,
    lege_vorgaben_an,
    setze,
    ziehe_grenzen_nach,
)
from app.storage.migrationen import (
    SCHEMA_VERSION,
    DatenbankVersionError,
    fehlende_tabellen,
    fremde_datei_meldung,
    lies_version,
    migriere,
    pruefe_version,
)
from app.storage.promptspeicher import (
    ACTIVE_PROMPT_MODULES,
    PromptError,
    PromptResolver,
    Promptspeicher,
)
from app.storage.schemapruefung import LieferungUngueltigError
from app.storage.symbol_catalog import (
    BASE_SYMBOLS_ROW,
    IMPORT_COMMAND,
    OVERWRITE_SWITCH,
    base_symbols,
    edited_symbols,
    export_catalog,
    import_catalog,
    import_findings,
    palette_findings,
    stored_symbol_ids,
)
from app.storage.symbolstammdaten import (
    OFFERED_TO_THE_MODEL,
    LieferungError,
    Symbolstammdaten,
)
from app.storage.transkript import Transkripte
from tools.datenbank.beispiel import (
    BEISPIEL_HERKUNFT,
    BEISPIEL_MARKE,
    saee_beispielaufgabe,
)
from tools.datenbank.katalog import VORGABE_GRENZE, baue_katalog, schreibe_katalog

#: Vorgabeort der Symbol-Taxonomie: der Schwesterbaum neben dem Host.
#:
#: Aus `__file__` und nicht aus dem Arbeitsverzeichnis — dieselbe Lehre wie in
#: `tests/baum.py`: Ein relativer Pfad bedeutet je nach Startordner etwas
#: anderes, und ein Import, der still ins Leere greift, ist schlimmer als einer,
#: der abbricht.
HOSTWURZEL = pathlib.Path(__file__).resolve().parent.parent.parent
TAXONOMIE = HOSTWURZEL.parent / "symbol-taxonomie"

EXIT_OK = 0
EXIT_BEDIENFEHLER = 2

#: `stand --strict` found something the host would refuse to start on (order 54b).
#: A code of its own and not `EXIT_BEDIENFEHLER`: the call was right, the file
#: is not ready — `start.sh` stops on either, a reader of the code can tell them
#: apart.
EXIT_FINDING = 1

#: The next command per kind of finding of `stand`, **in the order they have to
#: run**: a schema behind the code first (the other checks read its tables), then
#: the rows `konfiguration-anlegen` adds, then rows that are there but refused,
#: then the prompts.
NEXT_MIGRATE = "python -m tools.datenbank migrieren"
NEXT_CREATE_ROWS = "python -m tools.datenbank konfiguration-anlegen"
NEXT_LOOK_AT_ROWS = (
    "python -m tools.datenbank konfiguration (then konfiguration-setzen --key … --wert …)"
)
NEXT_IMPORT_PROMPTS = "python -m tools.datenbank prompts-import"
#: The symbol catalog comes last (order 49): it is the one step that needs the
#: schema and the configuration rows before it — the import carries the declared
#: fallback language into `config` and holds the base symbols against the row.
NEXT_IMPORT_SYMBOLS = IMPORT_COMMAND

#: How many symbol ids `stand` spells out when it names what the console
#: changed; the count is always the full one.
SHOWN_EDITED_SYMBOLS = 12

#: The tables `stand` counts, in the order it names them. A constant and not a
#: tuple inside the command: the test of "a foreign file" counts the lines that
#: say a table is missing, and it reads the number from here.
STAND_TABLES = (
    "users",
    "exercises",
    "subexercises",
    "solutions",
    "runs",
    "prompts",
    "config",
    "symbol_classes",
    "symbols",
    "symbol_explanations",
)

#: Ein Schreiber nimmt genau eine fertige Ausgabezeile entgegen.
Schreiber = Callable[[str], None]


class WerkzeugError(Exception):
    """Der Aufruf war falsch — kein Befund der Datenbank."""


def baue_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tih-db",
        description=(
            "Legt die SQLite-Datenbank des Hosts an, migriert sie und fuellt "
            "Prompts, Konfiguration und Symbol-Stammdaten."
        ),
    )
    parser.add_argument(
        "--pfad",
        type=str,
        default=None,
        help="Datenbankpfad. Vorgabe: TIH_DB_PATH aus der Umgebung.",
    )
    unterbefehle = parser.add_subparsers(dest="befehl", required=True)

    unterbefehle.add_parser(
        "init",
        help="Anlegen, migrieren, Konfiguration, Prompts und Symbole einspielen.",
    ).add_argument("--taxonomie", type=pathlib.Path, default=TAXONOMIE)
    unterbefehle.add_parser("migrieren", help="Nur das Schema auf den Stand des Codes ziehen.")
    unterbefehle.add_parser(
        "prompts-import", help="prompts/*.md byte-genau in die Tabelle uebernehmen."
    ).add_argument("--quelle", type=pathlib.Path, default=PROMPT_ROOT)
    catalog_import = unterbefehle.add_parser(
        "symbol-catalog-import",
        help=(
            "Read the symbol catalog (classes, symbols, explanations, writing order) from "
            "the symbol tree, check it, and write the complete state. Carries the class "
            "lists of existing subexercises into the new vocabulary."
        ),
    )
    catalog_import.add_argument(
        "--source",
        type=pathlib.Path,
        default=TAXONOMIE,
        help="Directory of the delivery. Default: the symbol tree next to the host.",
    )
    catalog_import.add_argument(
        "--schemas",
        type=pathlib.Path,
        default=None,
        help="Directory of the three schemas. Default: <source>/schema.",
    )
    catalog_import.add_argument(
        OVERWRITE_SWITCH,
        dest="overwrite_console_changes",
        action="store_true",
        help=(
            "Import although symbols were changed in the console since the last import. "
            "Without it such an import is refused and names the symbols."
        ),
    )

    catalog_export = unterbefehle.add_parser(
        "symbol-catalog-export",
        help=(
            "Write the catalog of the database back into files in the format of the "
            "symbol tree. Changes no row."
        ),
    )
    catalog_export.add_argument(
        "--target",
        type=pathlib.Path,
        required=True,
        help="Directory the five files are written into. It is created if it is missing.",
    )
    catalog_export.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace catalog files that already stand in the target directory.",
    )
    unterbefehle.add_parser("konfiguration", help="Alle Zeilen mit Wert und Wertebereich.")
    unterbefehle.add_parser(
        "konfiguration-anlegen",
        help=(
            "Fehlende Zeilen mit ihrer Vorgabe anlegen — nach einem Update, das eine "
            "neue Zeile mitbringt. Vorhandene Zeilen, Prompts und Stammdaten bleiben "
            "unberuehrt."
        ),
    )

    setzen = unterbefehle.add_parser(
        "konfiguration-setzen", help="Den Wert einer vorhandenen Zeile aendern."
    )
    setzen.add_argument("--key", required=True)
    setzen.add_argument("--wert", required=True)

    unterbefehle.add_parser(
        "konfiguration-grenzen-nachziehen",
        help=(
            "min/max jeder Zeile auf den Bereich des Codes schneiden — der "
            "Reparaturweg nach einer Verengung im Code."
        ),
    )

    unterbefehle.add_parser("stand", help="Version, Zeilenzahlen und Befunde.").add_argument(
        "--strict",
        action="store_true",
        help=(
            "Exit with a code other than 0 if there is a finding, and name the next "
            "command (order 54b; used by start.sh). Without it the exit code stays 0."
        ),
    )

    unterbefehle.add_parser(
        "beispielaufgabe",
        help=(
            "Eine als solche gekennzeichnete Beispielaufgabe MIT Loesung anlegen "
            "— ohne Providerlauf, ohne runs-Zeile, ohne Kosten. Zweimal "
            "aufgerufen aendert nichts."
        ),
    )

    katalog = unterbefehle.add_parser(
        "katalog",
        help=(
            "Was ist schon geloest: je Aufgabe die Teilaufgaben, ihre Fassungen "
            "samt Herkunft und was die Laeufe gekostet haben. Ohne Loesungstext."
        ),
    )
    katalog.add_argument("--grenze", type=int, default=VORGABE_GRENZE)

    laeufe = unterbefehle.add_parser("transkripte", help="Die letzten Providerlaeufe.")
    laeufe.add_argument("--grenze", type=int, default=10)
    laeufe.add_argument("--modul", choices=["a", "b", "c"], default=None)
    laeufe.add_argument(
        "--voll",
        action="store_true",
        help="Bloecke und Rohantwort vollstaendig zeigen. ENTHAELT DIE LOESUNG.",
    )
    laeufe.add_argument(
        "--request-id",
        default=None,
        help=(
            "Only the runs started during the request with this id — the value of "
            "request_id in a log line or of the x-request-id header. A correlation "
            "aid: it can come from the caller and is not necessarily unique."
        ),
    )
    return parser


def _pfad_aus(args: argparse.Namespace) -> str:
    pfad = args.pfad or Settings().db_path
    if not pfad:
        raise WerkzeugError(
            "Kein Datenbankpfad. Entweder --pfad angeben oder TIH_DB_PATH setzen. "
            "Der Pfad muss ausserhalb des Quellbaums liegen."
        )
    return str(pfad)


def _oeffne(args: argparse.Namespace, *, anlegen: bool) -> Datenbank:
    return verbinde(_pfad_aus(args), anlegen=anlegen)


# --- Befehle --------------------------------------------------------------------


def _migrieren(datenbank: Datenbank, schreiben: Schreiber) -> None:
    vorher = lies_version(datenbank.verbindung)
    gelaufen = migriere(datenbank)
    if not gelaufen:
        schreiben(f"Schema bereits auf Version {vorher}.")
        return
    for schritt in gelaufen:
        schreiben(f"  Migration {schritt.version}: {schritt.zweck}")
    schreiben(f"Schema {vorher} -> {SCHEMA_VERSION}.")


def _prompts_import(datenbank: Datenbank, quelle: pathlib.Path, schreiben: Schreiber) -> None:
    """Uebernimmt die Promptdateien der laufenden Module **byte-genau** — one since
    modules B and C were removed.

    Der Hash der Zeile muss der Hash der Datei sein, sonst ist er im Transkript
    wertlos (Auftrag 27 §3.2). Deshalb wird der Text gelesen und **unveraendert**
    geschrieben: kein `strip()`, keine Zeilenendenormalisierung, keine
    Kopfzeile.
    """
    speicher = Promptspeicher(datenbank)
    jetzt = datetime.now(UTC)
    for prompt_id, modul in sorted(MODUL_JE_PROMPT.items()):
        datei = quelle / f"{prompt_id}.md"
        try:
            text = datei.read_text(encoding="utf-8")
        except OSError as fehler:
            raise WerkzeugError(f"Promptdatei nicht lesbar: {datei}") from fehler
        zeile = speicher.schreibe_fassung(
            prompt_id=prompt_id, modul=modul, text=text, jetzt=jetzt
        )
        schreiben(
            f"  {modul}  {zeile.prompt_id}@{zeile.version}  "
            f"{zeile.short_hash}  {len(text)} Zeichen"
        )


def _symbol_catalog_import(
    datenbank: Datenbank,
    source: pathlib.Path,
    schreiben: Schreiber,
    *,
    schemas: pathlib.Path | None = None,
    overwrite_console_changes: bool = False,
) -> None:
    """Reads, checks and writes the catalog — and says what it did, in numbers
    counted from what was written (order 49 §1).
    """
    report = import_catalog(
        datenbank, source, schemas=schemas, overwrite_console_changes=overwrite_console_changes
    )
    kinds = ", ".join(f"{kind} {count}" for kind, count in sorted(report.classes_by_kind.items()))
    forms = ", ".join(
        f"{form} {count}" for form, count in sorted(report.explanations_by_kind.items())
    )
    schreiben(f"  classes      : {report.classes} ({kinds})")
    schreiben(f"  symbols      : {report.symbols}, {report.memberships} class assignments")
    schreiben(f"  explanations : {report.symbols} ({forms})")
    schreiben(f"  writing order: {report.order_entries} ranks")
    schreiben(
        f"  languages    : {', '.join(report.locales)} — fallback_locale "
        f"{report.fallback_locale} carried into config"
    )
    schreiben(
        f"  subexercises : {report.vocabulary.migrated} class list(s) carried into the new "
        f"vocabulary through {report.migration_lines} migration lines, "
        f"{report.vocabulary.changed} of them changed"
    )
    if report.overwritten:
        schreiben(
            f"  OVERWRITTEN  : {len(report.overwritten)} symbol(s) changed in the console: "
            f"{', '.join(report.overwritten)}"
        )
    if report.confirmed:
        schreiben(
            f"  confirmed    : {len(report.confirmed)} symbol(s) changed in the console "
            f"stand in the delivery exactly so: {', '.join(report.confirmed)}"
        )


def _symbol_catalog_export(
    datenbank: Datenbank, target: pathlib.Path, schreiben: Schreiber, *, overwrite: bool
) -> None:
    """Writes the catalog back into files; the database stays as it is."""
    report = export_catalog(datenbank, target, overwrite=overwrite)
    schreiben(f"  written to   : {report.target}")
    for name, digest in report.files.items():
        mark = "as imported" if name in report.unchanged else "DIFFERS from the import"
        schreiben(f"  {name:<28} sha256 {digest[:16]}  {mark}")
    if report.edited:
        schreiben(
            f"  changed in the console since the last import: {len(report.edited)} "
            f"symbol(s): {', '.join(report.edited)}"
        )
    else:
        schreiben("  no symbol was changed in the console since the last import.")


def _konfiguration(datenbank: Datenbank, schreiben: Schreiber) -> None:
    konfiguration = Konfiguration(datenbank)
    schreiben(f"{'Schluessel':<38} {'Wert':<14} {'Typ':<24} Bereich")
    schreiben("-" * 100)
    for zeile in konfiguration.alle_zeilen():
        bereich = (
            "-"
            if zeile.minimum is None or zeile.maximum is None
            else f"[{zeile.minimum:g}, {zeile.maximum:g}]"
        )
        schreiben(f"{zeile.key:<38} {zeile.value:<14} {zeile.value_type:<24} {bereich}")
    gruende = konfiguration.verstoesse()
    schreiben("")
    if gruende:
        schreiben(f"{len(gruende)} BEFUND(E):")
        for grund in gruende:
            schreiben(f"  ! {grund}")
    else:
        schreiben("Alle Zeilen liegen in ihrem Wertebereich.")


def _konfiguration_anlegen(datenbank: Datenbank, schreiben: Schreiber) -> None:
    """Legt fehlende Zeilen an — **und sonst nichts** (Auftrag 37).

    ## Warum es diesen Befehl gibt

    Ein Update kann eine neue Zeile mitbringen (Auftrag 37:
    `exercise_list.max_entries`). In einer bestehenden Datenbank fehlt sie, und
    der erste Lesevorgang bricht laut ab — richtig so. Die Meldung dazu nannte
    seit Auftrag 27 genau diesen Befehl; es gab ihn nicht.

    Der einzige Weg zur Zeile war damit `init`, und `init` ist auf einer
    **gepflegten** Datenbank nicht harmlos: Es spielt `prompts/*.md` ein und
    **aktiviert** dabei die Fassung der Datei (`Promptspeicher.schreibe_fassung`
    mit `aktiv=True`). Ein Prompt, den Lino im Testbetrieb in der Tabelle
    nachgezogen hat, stuende danach still wieder auf dem Stand der Datei.

    Dieser Befehl ruft `lege_vorgaben_an()` und nichts weiter: Vorhandene
    Zeilen behalten Wert und Grenzen, Prompts und Stammdaten werden nicht
    angefasst. Zweimal aufgerufen legt er beim zweiten Mal nichts an.
    """
    angelegt = lege_vorgaben_an(datenbank, jetzt=datetime.now(UTC))
    if angelegt:
        schreiben(f"{len(angelegt)} Zeile(n) angelegt: {', '.join(angelegt)}")
    else:
        schreiben("Keine Zeile fehlte; nichts angelegt.")
    schreiben(f"{len(ZEILEN) - len(angelegt)} Zeile(n) unveraendert.")
    gruende = Konfiguration(datenbank).verstoesse()
    schreiben("")
    if gruende:
        schreiben(f"{len(gruende)} BEFUND(E):")
        for grund in gruende:
            schreiben(f"  ! {grund}")
    else:
        schreiben("Alle Zeilen liegen in ihrem Wertebereich.")


def _grenzen_nachziehen(datenbank: Datenbank, schreiben: Schreiber) -> None:
    """Schneidet die Grenzen jeder Zeile auf den Bereich des Codes.

    Ein eigener Befehl und kein Nebeneffekt von `init` (Host-Review 27, W-4):
    `init` laeuft bei jedem Deployment, und ein Wertebereich, der sich dabei von
    selbst verschoebe, waere eine Aenderung, die niemand angeordnet hat.
    """
    angepasst = ziehe_grenzen_nach(datenbank, jetzt=datetime.now(UTC))
    if not angepasst:
        schreiben("Alle Grenzen liegen bereits im Bereich des Codes; nichts geaendert.")
    else:
        schreiben(f"{len(angepasst)} Zeile(n) nachgezogen:")
        for anpassung in angepasst:
            schreiben(f"  {anpassung}")
    schreiben("")
    gruende = Konfiguration(datenbank).verstoesse()
    if gruende:
        # Der Schnitt repariert den **Bereich**, nicht den Wert. Wer danach noch
        # ausserhalb liegt, ist eine Entscheidung des Betreibers und kein Befund,
        # den dieses Werkzeug still wegraeumen darf.
        schreiben(f"{len(gruende)} verbleibende(r) BEFUND(E):")
        for grund in gruende:
            schreiben(f"  ! {grund}")
    else:
        schreiben("Alle Zeilen liegen in ihrem Wertebereich.")


def _stand(datenbank: Datenbank, schreiben: Schreiber) -> list[tuple[str, str | None]]:
    """Meldet den Zustand — auch den, in dem die Datei nicht zu uns gehoert.

    Vor dem Host-Review 27 lief dieser Befehl gegen eine fremde Datei mit
    passender Nummer in einen unbehandelten `OperationalError`: ein Traceback an
    genau der Stelle, an der jemand gerade herausfinden will, was los ist.

    **Returns the findings** (order 54b): per finding its text and the command
    that deals with it, or `None` where no command of this tool does. The lines
    it writes are the same as before 54b — only `--strict` reads the list.
    """
    befunde: list[tuple[str, str | None]] = []
    version = lies_version(datenbank.verbindung)
    if version < SCHEMA_VERSION:
        befunde.append(
            (f"schema version {version}, the code expects {SCHEMA_VERSION}", NEXT_MIGRATE)
        )
    elif version > SCHEMA_VERSION:
        befunde.append(
            (
                f"schema version {version} is newer than this code ({SCHEMA_VERSION}); "
                f"start the host version that wrote it",
                None,
            )
        )
    schreiben(f"Datei                : {datenbank.pfad}")
    schreiben(f"Schemaversion        : {version} (Code erwartet {SCHEMA_VERSION})")

    fehlend = fehlende_tabellen(datenbank.verbindung, stand=version)
    in_der_datei = {
        str(zeile["name"])
        for zeile in datenbank.abfragen("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    for tabelle in STAND_TABLES:
        if tabelle in fehlend:
            schreiben(f"  {tabelle:<16} {'FEHLT':>6}")
            continue
        if tabelle not in in_der_datei:
            # A table of a step this file has not taken yet (order 49: the cards
            # of the symbols come with step 10). Not "missing" — the version
            # line above says the schema is behind, and what follows names the
            # command. Counting it would be a traceback where someone is trying
            # to find out what is going on.
            schreiben(f"  {tabelle:<16} {'-':>6}   (comes with the migration)")
            continue
        zeile = datenbank.eine_zeile(f"SELECT COUNT(*) AS anzahl FROM {tabelle}")  # noqa: S608
        anzahl = 0 if zeile is None else int(zeile["anzahl"])
        schreiben(f"  {tabelle:<16} {anzahl:>6}")

    if fehlend:
        # Abbruch **nach** der Uebersicht: Wer hierher kommt, will zuerst sehen,
        # was in der Datei steht, und dann lesen, was zu tun ist. Alles Weitere —
        # Prompts, Konfiguration, Klassenblock — fragt Tabellen ab, die es nicht
        # gibt; genau dort stand bisher der Traceback.
        schreiben("")
        raise WerkzeugError(fremde_datei_meldung(version, fehlend))

    schreiben("")
    for modul in ACTIVE_PROMPT_MODULES:
        try:
            aktiv = PromptResolver(datenbank).fuer_modul(modul)
            schreiben(f"  Prompt {modul}: {aktiv.prompt_id}@{aktiv.version} {aktiv.short_hash}")
        except PromptError as fehler:
            schreiben(f"  Prompt {modul}: ! {fehler}")
            befunde.append((f"prompt {modul}: {fehler}", NEXT_IMPORT_PROMPTS))

    gruende = Konfiguration(datenbank).verstoesse()
    vorhandene_zeilen = {
        str(zeile["key"]) for zeile in datenbank.abfragen("SELECT key FROM config")
    }
    fehlende_zeilen = set(ZEILEN) - vorhandene_zeilen
    # The order of the voice mode's reply wait — the host asks it at its start.
    # Only when both rows are there; a row out of its range is named above already.
    if not set(REPLY_WAIT_ROWS) & fehlende_zeilen:
        gruende += [
            grund
            for grund in reply_wait_findings(Konfiguration(datenbank))
            if grund not in gruende
        ]
    schreiben("")
    schreiben(
        "Konfiguration        : in Ordnung"
        if not gruende
        else f"Konfiguration        : {len(gruende)} Befund(e)"
    )
    for grund in gruende:
        schreiben(f"  ! {grund}")
    # The rows that are missing are what `konfiguration-anlegen` adds; every other
    # finding of the table (a value out of its range, a key nobody reads) needs a
    # look and a value — the command that adds rows would not change it.
    for grund in gruende:
        befunde.append(
            (grund, NEXT_CREATE_ROWS if fehlende_zeilen else NEXT_LOOK_AT_ROWS)
        )

    if version != SCHEMA_VERSION:
        # The tables of the catalog are of the schema the code expects (step 10).
        # On a file that is behind — or ahead — neither they nor the class block
        # can be asked; the finding about the version stands above, with its
        # command, and it is the first thing to do.
        schreiben("Symbol catalog       : not asked — the schema is not the one this code expects")
        return befunde

    # The symbol catalog (order 49): is it there, are all class lists in its
    # vocabulary, do the two rows of the palette hold — the questions the host
    # asks at its start (`symbol_catalog.demand_catalog`), each with the command
    # that answers it: the import for the first two, a look at the row for the
    # third. A row that is *missing* was reported above and is not said twice.
    catalog = import_findings(datenbank)
    palette = (
        []
        if catalog or fehlende_zeilen
        else palette_findings(datenbank, Konfiguration(datenbank))
    )
    schreiben(
        "Symbol catalog       : in order"
        if not catalog and not palette
        else f"Symbol catalog       : {len(catalog) + len(palette)} finding(s)"
    )
    for finding in catalog:
        schreiben(f"  ! {finding}")
        befunde.append((finding, NEXT_IMPORT_SYMBOLS))
    for finding in palette:
        schreiben(f"  ! {finding}")
        befunde.append((finding, NEXT_LOOK_AT_ROWS))
    if catalog:
        # Without a catalog there is no class block to show, and the lines below
        # would only repeat the finding in the reader's words.
        return befunde
    # Said, not held against the database: a symbol the operator changed is in
    # order. It stands here because the next import will ask about it.
    edited = [identifier for identifier, _ in edited_symbols(datenbank)]
    if edited:
        shown = ", ".join(edited[:SHOWN_EDITED_SYMBOLS])
        more = "" if len(edited) <= SHOWN_EDITED_SYMBOLS else ", …"
        schreiben(
            f"  changed in the console since the last import: {len(edited)} symbol(s): "
            f"{shown}{more}"
        )

    stammdaten = Symbolstammdaten(datenbank)
    # Die Sprache wird **genannt**, nicht vorausgesetzt: `klassenblock()` hat
    # seit Auftrag 34 keinen Vorgabewert, und die Uebersicht soll zeigen, was
    # wirklich herauskommt — einschliesslich des Rueckfalls.
    try:
        rueckfall = stammdaten.fallback_locale
        block = stammdaten.klassenblock(rueckfall)
        gelieferte = sorted({eintrag.sprache for eintrag in block})
        schreiben(
            f"Klassenblock Modul A : {len(block)} Klassen "
            f"({' + '.join(sorted(OFFERED_TO_THE_MODEL))}), "
            f"angefragt {rueckfall}, geliefert {', '.join(gelieferte) or '-'}"
        )
    except (KonfigurationsError, LieferungError) as fehler:
        schreiben(f"Klassenblock Modul A : ! {fehler}")
        befunde.append((f"class block of module A: {fehler}", NEXT_IMPORT_SYMBOLS))
    return befunde


def strict_verdict(befunde: Sequence[tuple[str, str | None]]) -> list[str]:
    """The closing lines of `stand --strict` — empty when there is nothing to do.

    **One** next command, the first in the order of the `NEXT_*` constants: after
    it, `stand` is the command to run again, and it names the next one.
    """
    if not befunde:
        return []
    order = (
        NEXT_MIGRATE,
        NEXT_CREATE_ROWS,
        NEXT_LOOK_AT_ROWS,
        NEXT_IMPORT_PROMPTS,
        NEXT_IMPORT_SYMBOLS,
    )
    commands = [command for _, command in befunde if command is not None]
    lines = [
        "",
        f"stand --strict: {len(befunde)} finding(s) — the host would refuse to start on "
        f"this database.",
    ]
    if commands:
        first = min(commands, key=order.index)
        lines.append(f"Next: {first}   — then run stand again.")
    else:
        lines.append(f"Next: {befunde[0][0]}.")
    return lines


#: How an absent value is shown in `transkripte`.
#:
#: In parentheses because `sanitize_request_id()` never lets them through: an
#: incoming `x-request-id: -` or `none` is a valid id and must not look like a
#: missing one.
NO_VALUE = "(none)"


def _or_none(value: str | None) -> str:
    return NO_VALUE if value is None else value


def _transkripte(datenbank: Datenbank, args: argparse.Namespace, schreiben: Schreiber) -> None:
    transkripte = Transkripte(datenbank)
    if args.request_id is None:
        zeilen = transkripte.letzte(args.grenze, modul=args.modul)
    else:
        # Every run of that id, then the same two filters as without it. They
        # are applied here and not in SQL: a request has one row per attempt,
        # and the storage layer keeps to fixed queries (`Laufzaehler.seit`).
        zeilen = [
            zeile
            for zeile in transkripte.for_request(args.request_id)
            if args.modul is None or zeile.module == args.modul
        ][: args.grenze]
    if not zeilen:
        if args.request_id is None:
            schreiben("Keine Laeufe protokolliert.")
        else:
            schreiben(f"No run carries request_id {args.request_id}.")
            schreiben(
                "  Runs of the single-run CLI carry none, and neither do rows "
                "written before migration step 5."
            )
        return
    for zeile in zeilen:
        schreiben(
            f"{zeile.created_at}  {zeile.module}  {zeile.model_id}  "
            f"{zeile.prompt_id}@{zeile.prompt_version} {zeile.prompt_hash[:12]}  "
            f"request_id={_or_none(zeile.request_id)}  "
            f"exercise_id={_or_none(zeile.exercise_id)}  "
            f"parsed={zeile.parsed_ok}  {zeile.duration_ms:.0f} ms  "
            f"{'' if zeile.error is None else 'FEHLER ' + zeile.error}"
        )
        if args.voll:
            for nummer, block in enumerate(zeile.request_blocks, start=1):
                schreiben(f"    [{nummer}] {block}")
            schreiben(
                "    Rohantwort: "
                + json.dumps(zeile.raw_response, ensure_ascii=False, sort_keys=True)
            )


def _init(datenbank: Datenbank, args: argparse.Namespace, schreiben: Schreiber) -> None:
    schreiben("== Schema ==")
    _migrieren(datenbank, schreiben)
    schreiben("")
    schreiben("== Konfiguration ==")
    angelegt = lege_vorgaben_an(datenbank, jetzt=datetime.now(UTC))
    schreiben(
        f"  {len(angelegt)} Zeile(n) angelegt, {len(ZEILEN) - len(angelegt)} unveraendert."
    )
    schreiben("")
    schreiben("== Prompts ==")
    _prompts_import(datenbank, PROMPT_ROOT, schreiben)
    schreiben("")
    schreiben("== Symbol catalog ==")
    _symbol_catalog_import(datenbank, args.taxonomie, schreiben)


def _beispielaufgabe(datenbank: Datenbank, schreiben: Schreiber) -> None:
    """Legt die Beispielaufgabe an und nennt die Kennung, die Schritt 4.3 braucht.

    Die Ausgabe sagt in **jedem** Fall, dass es Beispieldaten sind — auch beim
    zweiten Aufruf. Wer sie in einem Terminal wiederfindet, soll nicht raten
    muessen, ob dort ein echtes Blatt steht.
    """
    saat = saee_beispielaufgabe(datenbank, jetzt=datetime.now(UTC))
    schreiben(f"== {BEISPIEL_MARKE} ==")
    if saat.angelegt:
        schreiben(
            f"  Angelegt: 1 Aufgabe, 1 Teilaufgabe, 1 Loesung "
            f"(origin {BEISPIEL_HERKUNFT!r}, Fassung 1)."
        )
        schreiben("  KEIN Providerlauf, KEINE runs-Zeile, KEINE Kosten.")
    else:
        schreiben("  Gibt es schon. Nichts angelegt, nichts geaendert.")
    schreiben("")
    schreiben(f"  TEILAUFGABE={saat.teilaufgabe_id}")
    schreiben("")
    schreiben(
        "  Damit ist der positive Nachweis in docs/betrieb.md 4.3 abarbeitbar: "
        "GET /get-solution/<Kennung> liefert `ready` aus der Ablage, ohne Lauf."
    )


def main(argv: Sequence[str] | None = None, schreiben: Schreiber = print) -> int:
    args = baue_parser().parse_args(argv)
    anlegen = args.befehl in {"init", "migrieren"}
    try:
        with _oeffne(args, anlegen=anlegen) as datenbank:
            if args.befehl == "init":
                _init(datenbank, args, schreiben)
            elif args.befehl == "migrieren":
                _migrieren(datenbank, schreiben)
            elif args.befehl == "prompts-import":
                _prompts_import(datenbank, args.quelle, schreiben)
            elif args.befehl == "symbol-catalog-import":
                # The tables of the catalog are of schema step 10; on an older
                # file the import would stop in the middle with "no such table".
                pruefe_version(datenbank)
                _symbol_catalog_import(
                    datenbank,
                    args.source,
                    schreiben,
                    schemas=args.schemas,
                    overwrite_console_changes=args.overwrite_console_changes,
                )
            elif args.befehl == "symbol-catalog-export":
                pruefe_version(datenbank)
                _symbol_catalog_export(
                    datenbank, args.target, schreiben, overwrite=args.overwrite
                )
            elif args.befehl == "konfiguration":
                _konfiguration(datenbank, schreiben)
            elif args.befehl == "konfiguration-anlegen":
                _konfiguration_anlegen(datenbank, schreiben)
            elif args.befehl == "konfiguration-setzen":
                setze(datenbank, args.key, args.wert, jetzt=datetime.now(UTC))
                schreiben(f"{args.key} = {args.wert}")
                _melde_wert(datenbank, args.key, schreiben)
            elif args.befehl == "konfiguration-grenzen-nachziehen":
                _grenzen_nachziehen(datenbank, schreiben)
            elif args.befehl == "stand":
                befunde = _stand(datenbank, schreiben)
                if args.strict and befunde:
                    for zeile in strict_verdict(befunde):
                        schreiben(zeile)
                    return EXIT_FINDING
            elif args.befehl == "beispielaufgabe":
                _beispielaufgabe(datenbank, schreiben)
            elif args.befehl == "katalog":
                if args.grenze < 1:
                    raise WerkzeugError(f"--grenze muss mindestens 1 sein, nicht {args.grenze}.")
                # Both readers name every column of `runs` (`_zu_laufzeile`). On a
                # database that has not been migrated yet they would stop with a
                # traceback right after an update; this stops with the missing
                # step and the command that adds it (task 38).
                pruefe_version(datenbank)
                schreibe_katalog(
                    baue_katalog(datenbank, grenze=args.grenze), schreiben, grenze=args.grenze
                )
            else:
                pruefe_version(datenbank)
                _transkripte(datenbank, args, schreiben)
    except (
        WerkzeugError,
        DatenbankPfadError,
        DatenbankVersionError,
        KonfigurationsError,
        PromptError,
        LieferungError,
        LieferungUngueltigError,
    ) as fehler:
        schreiben(f"Abbruch: {fehler}")
        return EXIT_BEDIENFEHLER
    except sqlite3.DatabaseError as fehler:
        # Die letzte Auffanglinie fuer eine Datei, die keine unsere ist: eine
        # fehlende Tabelle, eine kaputte Datei, ein fremdes Format. Ein Traceback
        # an dieser Stelle ist die schlechteste aller Antworten — er sieht nach
        # einem Fehler des Werkzeugs aus, obwohl er eine Aussage ueber die Datei
        # ist (Host-Review 27, W-1).
        schreiben(f"Abbruch: Die Datenbank antwortet nicht wie erwartet: {fehler}")
        schreiben("Zustand ansehen mit: python -m tools.datenbank stand")
        return EXIT_BEDIENFEHLER
    return EXIT_OK


def _melde_wert(datenbank: Datenbank, key: str, schreiben: Schreiber) -> None:
    """Liest die eben gesetzte Zeile sofort zurueck.

    Gesetzt wird ungeprueft — die Zusicherung gilt beim **Lesen**, und sie gilt
    auch fuer eine Zeile, die jemand mit einem SQLite-Werkzeug geschrieben hat.
    Wer sie hier setzt, soll den Befund trotzdem sofort sehen und nicht beim
    naechsten Start.
    """
    konfiguration = Konfiguration(datenbank)
    try:
        konfiguration.lies(key)
        # The base symbols have a range beyond the bounds of their row (order 49
        # §2): ids of the catalog, each once. Without this the line below would
        # say "in range" for a value the host refuses to start on.
        known = stored_symbol_ids(datenbank) if key == BASE_SYMBOLS_ROW else []
        if known:
            base_symbols(konfiguration, known)
    except KonfigurationsError as fehler:
        schreiben(f"  ! {fehler}")
    else:
        schreiben("  Wert liegt in seinem Bereich.")


if __name__ == "__main__":  # pragma: no cover - der Prozesseinstieg selbst
    sys.exit(main())
