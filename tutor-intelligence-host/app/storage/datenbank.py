"""Die SQLite-Verbindung des Hosts — Pfad, Pragmas, Ausfuehrung.

## Warum SQLite und warum ohne ORM

Auftrag 27 §4 sagt es ausdruecklich: `sqlite3` ist Standardbibliothek, eine neue
Abhaengigkeit ist nicht noetig. Das Datenmodell aus Redesign §3 hat neun
Tabellen, flache Felder und keine Beziehung, die ueber einen Fremdschluessel
hinausginge. Ein ORM wuerde daran nichts vereinfachen, aber eine Schicht
hinzufuegen, in der Abfragen entstehen, die niemand mehr liest.

## Was diese Datei zusichert

**Der Pfad liegt ausserhalb des Quellbaums.** Nicht als Bitte, sondern als
Pruefung: `aufloesen()` lehnt jeden Pfad unterhalb der Hostwurzel ab. Eine
Datenbank im Quellbaum landet frueher oder spaeter in einem Commit oder in einem
Container-Image — und eine `runs`-Zeile zu einem Solve enthaelt die Loesung im
Klartext.

**Eine Verbindung je Prozess, geschuetzt durch ein Lock.** `sqlite3` erlaubt die
Nutzung aus mehreren Threads nur mit `check_same_thread=False`, und dann liegt
die Serialisierung bei uns. Die Alternative — eine Verbindung je Thread — waere
bei einem Dienst mit genau einem Schreiber (dem Transkriptschreiber) Aufwand
ohne Gegenwert.

**Fremdschluessel sind an.** SQLite prueft sie sonst nicht, obwohl es sie
speichert. Ein `subexercise_id`, das auf nichts zeigt, waere genau die Art
stiller Schaden, gegen den dieses Datenmodell ueberhaupt gebaut wird.
"""

from __future__ import annotations

import os
import pathlib
import sqlite3
import stat
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from types import TracebackType
from typing import Any, Self

#: Wurzel des Hostbaums, aus `__file__` und nicht aus dem Arbeitsverzeichnis.
#:
#: Dieselbe Technik wie `PROMPT_ROOT` und `tests/baum.py`: Ein aus dem
#: Arbeitsverzeichnis abgeleiteter Vergleich wuerde je nach Startordner etwas
#: anderes bedeuten, und die Pfadsperre unten waere dann eine Zufallsentscheidung.
QUELLBAUM: pathlib.Path = pathlib.Path(__file__).resolve().parent.parent.parent

#: Wie lange SQLite auf eine gesperrte Datenbank wartet, bevor es aufgibt.
#:
#: Fuenf Sekunden sind grosszuegig fuer einen Dienst mit einem Schreiber und
#: kurz genug, dass ein haengendes Fremdwerkzeug (ein offener `sqlite3`-Prompt)
#: als Fehler auffaellt statt als Stillstand.
BUSY_TIMEOUT_MS = 5000


class DatenbankPfadError(RuntimeError):
    """Der konfigurierte Datenbankpfad ist nicht zulaessig.

    Ein lauter Abbruch und kein Ausweichpfad: Wer die Datenbank versehentlich in
    den Quellbaum legt, soll das beim ersten Start erfahren und nicht beim ersten
    `git status`, in dem eine Datei mit Loesungsklartext auftaucht.
    """


def aufloesen(pfad: str | pathlib.Path) -> pathlib.Path:
    """Macht aus einer Konfigurationsangabe einen geprueften absoluten Pfad.

    `~` und `$VAR` werden ausgewertet, weil die Angabe aus einer
    Umgebungsvariablen kommt und dort beides ueblich ist. Danach gilt genau eine
    Bedingung: nicht im Quellbaum.
    """
    roh = os.path.expandvars(str(pfad)).strip()
    if not roh:
        raise DatenbankPfadError("Der Datenbankpfad ist leer.")

    aufgeloest = pathlib.Path(roh).expanduser()
    # `resolve()` ohne `strict`: Die Datei muss noch nicht existieren, der
    # Elternordner darf noch fehlen. Geprueft wird die Lage, nicht die Existenz.
    aufgeloest = aufgeloest.resolve()

    if aufgeloest == QUELLBAUM or QUELLBAUM in aufgeloest.parents:
        raise DatenbankPfadError(
            f"Die Datenbank darf nicht im Quellbaum liegen ({QUELLBAUM}). "
            f"Eine runs-Zeile zu einem Solve enthaelt die Loesung im Klartext; "
            f"im Quellbaum landet sie im naechsten Commit oder Image. "
            f"Gewaehlt war: {aufgeloest}"
        )
    return aufgeloest


class DatabasePermissionError(RuntimeError):
    """The database file can be read or written by everybody on this machine.

    A start abort and no warning (order 45 §5): the file holds solutions in
    clear text, and since order 45 it may hold the agent secret and the provider
    key as well —

    > die Datei hält Lösungen im Klartext; mit dem Agent-Secret darin ist sie ein
    > Schlüsselbund
    >
    > — order 45 §5, quoted

    The message names the command that repairs it and never a content of the
    file.
    """


#: The permission bits that stop the start: read **or write** for "others". The
#: order names "weltlesbar"; a file everybody may *write* is worse, not better —
#: whoever can write it can plant a prompt or an agent secret of his own.
WORLD_BITS: int = stat.S_IROTH | stat.S_IWOTH

#: What a database file this code creates gets: the owner, nobody else.
PRIVATE_MODE: int = 0o600

#: The files SQLite keeps next to the database in WAL mode. They hold the newest
#: pages — that is: the same content — and are checked with it.
SIDE_FILE_SUFFIXES: tuple[str, ...] = ("-wal", "-shm")


def check_file_permissions(pfad: str | pathlib.Path) -> list[str]:
    """Reasons why this database file must not be opened by the host. Empty: fine.

    Checked are the file itself and its two WAL side files where they exist.
    SQLite creates those with the permissions of the main file, so they differ
    only if somebody changed them by hand — and then that is the finding.

    **Not checked: the directory.** A private file in a directory others can
    list gives away its name and nothing else.

    On a platform without POSIX permission bits (`os.name != "posix"`) the mode
    of a file says nothing; the check then reports nothing rather than guessing.
    """
    if os.name != "posix":
        return []
    ziel = aufloesen(pfad)
    reasons: list[str] = []
    for candidate in (ziel, *(ziel.with_name(ziel.name + suffix) for suffix in SIDE_FILE_SUFFIXES)):
        try:
            mode = stat.S_IMODE(candidate.stat().st_mode)
        except FileNotFoundError:
            continue
        if mode & WORLD_BITS:
            reasons.append(
                f"{candidate} has mode {mode:04o}: everybody on this machine can "
                f"{'read' if mode & stat.S_IROTH else 'write'} it. The file holds solutions "
                f"in clear text and may hold the agent secret and the provider key. "
                f'Repair with: chmod 600 "{candidate}"'
            )
    return reasons


def _create_private(ziel: pathlib.Path) -> None:
    """Creates the database file for its owner alone — **only if it is not there yet**.

    `sqlite3.connect()` would create it with the permissions the process's umask
    leaves, which on a usual machine is `0644`: readable by everybody. The host
    refuses such a file since order 45 (`check_file_permissions`), so a database
    laid down by `python -m tools.datenbank init` would not have been startable.
    Creating the empty file first, with `O_EXCL`, settles its mode before SQLite
    writes a byte into it; SQLite then gives the WAL files the same one.

    **An existing file is never touched.** Changing the permissions of a file
    somebody else created is a side effect nobody ordered — the start says what
    is wrong and names the command instead.
    """
    try:
        descriptor = os.open(ziel, os.O_CREAT | os.O_EXCL | os.O_WRONLY, PRIVATE_MODE)
    except FileExistsError:
        return
    os.close(descriptor)


class Datenbank:
    """Eine geoeffnete SQLite-Datei mit serialisiertem Zugriff.

    Absichtlich duenn: `ausfuehren`, `abfragen`, `eine_zeile` und eine
    Transaktion. Alles Fachliche steht in den Repositories daneben — sonst
    entstuende hier mit der Zeit eine zweite Fachschicht, die niemand als solche
    liest.
    """

    def __init__(self, verbindung: sqlite3.Connection, pfad: pathlib.Path) -> None:
        self._verbindung = verbindung
        self._pfad = pfad
        self._lock = threading.RLock()

    @property
    def pfad(self) -> pathlib.Path:
        return self._pfad

    @property
    def verbindung(self) -> sqlite3.Connection:
        """Die rohe Verbindung — fuer Migrationen und Pragmas.

        Wer sie benutzt, uebernimmt die Serialisierung selbst; im Normalfall
        genuegen die Methoden unten.
        """
        return self._verbindung

    def ausfuehren(self, sql: str, parameter: Sequence[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._verbindung.execute(sql, parameter)

    def abfragen(self, sql: str, parameter: Sequence[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._verbindung.execute(sql, parameter).fetchall())

    def eine_zeile(self, sql: str, parameter: Sequence[Any] = ()) -> sqlite3.Row | None:
        zeilen = self.abfragen(sql, parameter)
        return zeilen[0] if zeilen else None

    @contextmanager
    def transaktion(self) -> Iterator[sqlite3.Connection]:
        """Alles oder nichts.

        Der Importer schreibt 34 Klassen und 320 Symbole; ein Abbruch in der
        Mitte hinterliesse einen halben Stammdatenbestand, der aussieht wie ein
        vollstaendiger. Deshalb ist der Import **eine** Transaktion und nicht
        354 einzelne Schreibvorgaenge.
        """
        with self._lock:
            # `BEGIN` ausdruecklich, weil die Verbindung mit `isolation_level=None`
            # geoeffnet ist: Ohne sie liefe jede Anweisung einzeln durch und
            # `commit()` waere ein wirkungsloser Aufruf ueber einer Folge bereits
            # geschriebener Zeilen — eine Transaktion nur dem Namen nach.
            #
            # **`IMMEDIATE` und nicht deferred, und der Grund ist nicht Stil**
            # (Host-Review 30, B-1; Auftrag 30a §2): Eine deferred Transaktion
            # nimmt die Schreibsperre erst beim ersten Schreibvorgang. Hat sie
            # bis dahin schon **gelesen**, haelt sie einen Lesestand — und
            # SQLite ruft den Busy-Handler fuer eine Verbindung, die bereits in
            # einer Transaktion steckt, **nicht** auf. `PRAGMA busy_timeout`
            # greift fuer sie also nicht: Hat ein anderer seit ihrem Lesestand
            # geschrieben, bekommt sie `SQLITE_BUSY` nach 0,000 s statt nach
            # fuenf Sekunden Wartezeit. Es gibt keine Wartezeit, die man dagegen
            # einstellen koennte.
            #
            # `IMMEDIATE` nimmt die Sperre am Anfang, wo die Verbindung noch
            # keine Transaktion haelt — dort **gilt** der Busy-Handler, und der
            # zweite Schreiber wartet, liest danach frisch und schreibt.
            #
            # Der Preis waere ein Aufrufer, der nur liest und jetzt auf eine
            # Schreibsperre wartete. Den gibt es nicht: Alle acht Aufrufer von
            # `transaktion()` schreiben, sechs davon lesen erst und schreiben
            # dann — also genau die Form, die ohne Busy-Handler sofort
            # scheitert. Wer nur liest, nimmt `abfragen()`/`eine_zeile()` und
            # kommt hier nie vorbei.
            #
            # Die stehende Verhaltensprobe dazu steht in
            # `tests/storage/test_datenbank_und_migration.py`
            # (`TestZweiSchreiberAufDerselbenDatei`) — sie prueft das Warten,
            # nicht das Wort `IMMEDIATE`.
            self._verbindung.execute("BEGIN IMMEDIATE")
            try:
                yield self._verbindung
            except BaseException:
                self._verbindung.rollback()
                raise
            self._verbindung.commit()

    def schliessen(self) -> None:
        with self._lock:
            self._verbindung.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        typ: type[BaseException] | None,
        wert: BaseException | None,
        spur: TracebackType | None,
    ) -> None:
        self.schliessen()


def verbinde(pfad: str | pathlib.Path, *, anlegen: bool = True) -> Datenbank:
    """Oeffnet die Datenbankdatei und setzt die Pragmas, die zaehlen.

    `anlegen=False` fuer Aufrufer, die eine **vorhandene** Datenbank erwarten:
    Der Host im Betrieb legt keine an, weil eine frisch angelegte Datei eine
    leere `prompts`-Tabelle haette — und ein Host mit leerer Prompttabelle waere
    nach Auftrag 28 ein Host ohne Systemanweisung.
    """
    ziel = aufloesen(pfad)
    if not anlegen and not ziel.exists():
        raise DatenbankPfadError(f"Die Datenbank existiert nicht: {ziel}")

    if anlegen:
        ziel.parent.mkdir(parents=True, exist_ok=True)
        _create_private(ziel)

    verbindung = sqlite3.connect(ziel, check_same_thread=False, isolation_level=None)
    verbindung.row_factory = sqlite3.Row
    # WAL, weil ein lesender Betrachter (Lino mit einem SQLite-Werkzeug) den
    # schreibenden Dienst sonst blockieren wuerde. `foreign_keys` ist bei SQLite
    # je Verbindung abzuschalten — es ist die Vorgabe AUS, nicht AN.
    verbindung.execute("PRAGMA journal_mode = WAL")
    verbindung.execute("PRAGMA foreign_keys = ON")
    verbindung.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    return Datenbank(verbindung, ziel)
