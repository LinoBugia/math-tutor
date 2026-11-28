"""Grundsatz K, erster Teil: Prompttexte als Zeilen — vollstaendig, nie als Vorlage.

## Die eine Sache, die hier nicht entstehen darf

Ein Resolver mit `.format()` oder `{{…}}`. Die staerkste Abwehr des Projekts
gegen Prompt Injection ist nicht der Prompttext, sondern der Aufbau: Der
Systemprompt kommt byte-genau aus **einer** Quelle und kennt **keine**
Platzhalter; Quellinhalt reist ausschliesslich als getrennter, markierter
Userblock. Gaebe es hier eine Interpolation, waere handgeschriebener Text auf
einem Aufgabenblatt einen Schritt davon entfernt, Teil der Systemanweisung zu
werden (Redesign §3a.2).

Diese Datei liest deshalb nur. `text` geht aus der Zeile heraus, wie er
hineingegangen ist — `{name}`, `{{name}}`, `%s` und `$VAR` sind Text und keine
Anweisung. `tests/storage/test_promptspeicher.py` prueft das an einem Prompt,
der von Platzhaltersyntax nur so wimmelt, und dazu auf AST-Ebene, dass in diesem
Modul kein Formatierungsaufruf steht.

## Warum der Hash mitgeprueft wird

Der Hash der Zeile ist der Hash des tatsaechlich gesendeten Systemprompts —
sonst ist er im `runs`-Transkript wertlos (Auftrag 27 §3.2). Eine Zeile, deren
`hash` nicht zu ihrem `text` passt, ist deshalb ein Fehler und keine
Nachlaessigkeit: Sie wuerde jedes Transkript, das sie nennt, zu einer falschen
Auskunft ueber die gelaufene Fassung machen.

## Genau eine aktive Zeile je Modul

Zwei aktive Zeilen oder keine ist ein Fehler **beim Lesen**, kein Ratespiel
(Auftrag 27 §3.2). Absichtlich nicht als partieller Unique-Index in der
Migration: Ein Index verhindert den Zustand beim Schreiben und macht die
Lesepruefung damit untestbar — und die Lesepruefung ist die, die auch fuer eine
Zeile gilt, die jemand mit einem SQLite-Werkzeug gesetzt hat.

## Was die Allowlist im Code ersetzt

`KNOWN_PROMPT_IDS` war noetig, solange eine Prompt-ID zu einem **Dateipfad**
wurde. Ein Primaerschluessel ist kein Pfad: Ein unbekannter Schluessel findet
hier keine Zeile und kann kein Verzeichnis verlassen. Die Aufgabe der Allowlist
uebernimmt damit die Tabelle.
"""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from app.storage.datenbank import Datenbank

#: Die drei Module. Dieselben Kennungen wie in der Einzellauf-CLI und in `runs`.
#:
#: The **readable** set: every module a stored prompt version may belong to —
#: the same set as the `CHECK` of `prompts.module`. Old versions stay readable,
#: also of a module that no longer runs; `runs` rows name them.
MODULE: tuple[str, ...] = ("a", "b", "c")

#: The modules that **run** and therefore need exactly one active prompt — a
#: non-empty subset of `MODULE`. It feeds `fuer_modul()`, `alle_aktiven()`, the
#: prompt import and the prompt lines of the state report (`tools/datenbank`).
#:
#: Module A alone since modules B and C were removed (the state before that is
#: kept at the git tag `archive/oracle-modules-b-c`). Their versions stay in
#: `prompts`, under the same `CHECK`, because old `runs` rows name them; no new
#: version is written for them, and none of them is activated again.
ACTIVE_PROMPT_MODULES: tuple[str, ...] = ("a",)

#: Wie viele Hexstellen ein Kurz-Hash zeigt. Genug, um Fassungen zu unterscheiden.
KURZ_HASH_LAENGE = 12


class PromptError(RuntimeError):
    """Der Prompt ist nicht eindeutig, nicht vorhanden oder nicht unversehrt.

    Ausdruecklich ein harter Fehler ohne Ersatztext: Ein Oracle mit einem
    Notfallprompt waere ein Oracle mit unbekanntem Verhalten — und der Prompt
    traegt die gesamte Vertrauens- und Sicherheitsgrenze.
    """


def inhalts_hash(text: str) -> str:
    """Der Hash, der in `runs` landet: sha256 ueber den UTF-8-Bytes des Textes.

    Dieselbe Rechnung wie im dateibasierten Lader (`app/oracle/prompts.py`).
    Sie muss dieselbe bleiben, sonst laesst sich ein Transkript von vor dem
    Umzug nicht mehr mit einem danach vergleichen.
    """
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Promptzeile:
    """Eine Fassung eines Modulprompts, wie sie in der Tabelle steht."""

    prompt_id: str
    module: str
    version: int
    text: str
    hash: str
    active: bool
    created_at: str

    @property
    def short_hash(self) -> str:
        return self.hash[:KURZ_HASH_LAENGE]


class PromptResolver:
    """Liefert den aktiven Prompt eines Moduls. Liest, formatiert nie."""

    def __init__(self, datenbank: Datenbank) -> None:
        self._datenbank = datenbank

    def fuer_modul(self, modul: str) -> Promptzeile:
        if modul not in ACTIVE_PROMPT_MODULES:
            raise PromptError(
                f"Unbekanntes Modul {modul!r}; bekannt sind {', '.join(ACTIVE_PROMPT_MODULES)}."
            )

        zeilen = [
            _zu_zeile(roh)
            for roh in self._datenbank.abfragen(
                "SELECT id, module, version, text, hash, active, created_at "
                "FROM prompts WHERE module = ? AND active = 1 "
                "ORDER BY version",
                (modul,),
            )
        ]
        if not zeilen:
            raise PromptError(
                f"Modul {modul!r} hat keine aktive Promptzeile. Es gibt keinen "
                f"Ersatztext; ein Lauf ohne Systemanweisung findet nicht statt."
            )
        if len(zeilen) > 1:
            benannt = ", ".join(f"{zeile.prompt_id}@{zeile.version}" for zeile in zeilen)
            raise PromptError(
                f"Modul {modul!r} hat {len(zeilen)} aktive Promptzeilen ({benannt}). "
                f"Welche laeuft, ist kein Ratespiel."
            )

        zeile = zeilen[0]
        if inhalts_hash(zeile.text) != zeile.hash:
            raise PromptError(
                f"Promptzeile {zeile.prompt_id}@{zeile.version} traegt einen Hash, der "
                f"nicht zu ihrem Text passt. Jedes Transkript, das ihn nennt, waere "
                f"eine falsche Auskunft ueber die gelaufene Fassung."
            )
        return zeile

    def alle_aktiven(self) -> dict[str, Promptzeile]:
        """The active version of every running module. Breaks off as soon as one is
        not unique."""
        return {modul: self.fuer_modul(modul) for modul in ACTIVE_PROMPT_MODULES}

    def nach_hash(self, hash_wert: str) -> Promptzeile | None:
        """Die Zeile zu einem Prompt-Hash — der Weg des Transkriptschreibers.

        Er hat den gesendeten Systemprompt in der Hand und sonst nichts. Ueber
        seinen Hash findet er Kennung, Fassung und Modul, ohne dass eine einzige
        Signatur im gesperrten Fachcode sich aendern muesste.
        """
        roh = self._datenbank.eine_zeile(
            "SELECT id, module, version, text, hash, active, created_at "
            "FROM prompts WHERE hash = ? ORDER BY active DESC, version DESC LIMIT 1",
            (hash_wert,),
        )
        return None if roh is None else _zu_zeile(roh)

    def fassungen(self, prompt_id: str) -> list[Promptzeile]:
        return [
            _zu_zeile(roh)
            for roh in self._datenbank.abfragen(
                "SELECT id, module, version, text, hash, active, created_at "
                "FROM prompts WHERE id = ? ORDER BY version",
                (prompt_id,),
            )
        ]

    def all_versions(self) -> list[Promptzeile]:
        """Every version of every prompt — for the operator's list (order 45 §4).

        **Raw, without the read check.** The list has to show a table in which
        two rows of a module are active or none is: that is the moment somebody
        opens it. Which version *runs* is still answered by `fuer_modul()` and by
        nothing else; whoever shows this list shows that answer next to it.
        """
        return [
            _zu_zeile(roh)
            for roh in self._datenbank.abfragen(
                "SELECT id, module, version, text, hash, active, created_at "
                "FROM prompts ORDER BY module, id, version"
            )
        ]

    def one_version(self, prompt_id: str, version: int) -> Promptzeile | None:
        """One version with its text — what the operator loads into the edit field."""
        roh = self._datenbank.eine_zeile(
            "SELECT id, module, version, text, hash, active, created_at "
            "FROM prompts WHERE id = ? AND version = ?",
            (prompt_id, version),
        )
        return None if roh is None else _zu_zeile(roh)


class Promptspeicher:
    """Schreibt Promptfassungen. Getrennt vom Resolver, weil Schreiben Linos Sache ist.

    Personalisierung heisst auswaehlen, nicht schreiben (Redesign §3a.2): Wer
    hier schreibt, ist Lino — serverseitig, ueber `tools/datenbank`. Kein
    Codepfad, der eine Anfrage bedient, benutzt diese Klasse.

    **Since order 45 with one exception, and it is the same person:** the admin
    realm (`app/admin/setting.py`) writes through this class — the operator, on a
    listener only his machine reaches, behind its own key. No code path of the
    client realm or of the agent realm does, and
    `tests/integration/test_admin_setting.py` holds that: a learner still never
    delivers prompt text.
    """

    def __init__(self, datenbank: Datenbank) -> None:
        self._datenbank = datenbank
        self._resolver = PromptResolver(datenbank)

    def schreibe_fassung(
        self, *, prompt_id: str, modul: str, text: str, jetzt: datetime, aktiv: bool = True
    ) -> Promptzeile:
        """Legt eine neue Fassung an und aktiviert sie auf Wunsch.

        Eine neue Fassung ist ein **Insert**, kein Update: Eine Datei kann
        ueberschrieben werden, eine Zeile wird danebengelegt. Genau das macht ein
        Transkript von gestern noch lesbar (Redesign §3a.3).

        Ist der Text mit der aktiven Fassung identisch, entsteht **keine** neue
        Zeile. Der Import ist damit wiederholbar, ohne den Bestand mit
        Dubletten zu fuellen, die sich nur im Zeitstempel unterscheiden.
        """
        _refuse_a_module_that_does_not_run(modul)
        if not text.strip():
            raise PromptError(f"Der Prompttext von {prompt_id!r} ist leer.")

        hash_wert = inhalts_hash(text)
        vorhandene = self._resolver.fassungen(prompt_id)
        gleich = [zeile for zeile in vorhandene if zeile.hash == hash_wert]
        if gleich:
            juengste = gleich[-1]
            if aktiv:
                self.aktiviere(prompt_id=prompt_id, version=juengste.version)
                return self._resolver.fuer_modul(modul)
            return juengste

        naechste = max((zeile.version for zeile in vorhandene), default=0) + 1
        with self._datenbank.transaktion() as verbindung:
            verbindung.execute(
                "INSERT INTO prompts (id, module, version, text, hash, active, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (prompt_id, modul, naechste, text, hash_wert, 0, jetzt.isoformat()),
            )
        if aktiv:
            self.aktiviere(prompt_id=prompt_id, version=naechste)
        return Promptzeile(
            prompt_id=prompt_id,
            module=modul,
            version=naechste,
            text=text,
            hash=hash_wert,
            active=aktiv,
            created_at=jetzt.isoformat(),
        )

    def aktiviere(self, *, prompt_id: str, version: int) -> None:
        """Schaltet genau eine Fassung scharf und alle anderen desselben Moduls ab.

        In **einer** Transaktion: Ein Zwischenzustand mit zwei aktiven Zeilen
        waere genau der, den der Resolver als Fehler meldet — und er waere je
        nach Zeitpunkt sichtbar oder nicht.
        """
        roh = self._datenbank.eine_zeile(
            "SELECT module FROM prompts WHERE id = ? AND version = ?", (prompt_id, version)
        )
        if roh is None:
            raise PromptError(f"Promptfassung {prompt_id}@{version} gibt es nicht.")
        modul = str(roh["module"])
        _refuse_a_module_that_does_not_run(modul)

        with self._datenbank.transaktion() as verbindung:
            verbindung.execute("UPDATE prompts SET active = 0 WHERE module = ?", (modul,))
            verbindung.execute(
                "UPDATE prompts SET active = 1 WHERE id = ? AND version = ?",
                (prompt_id, version),
            )


def _refuse_a_module_that_does_not_run(modul: str) -> None:
    """A write for a module outside `ACTIVE_PROMPT_MODULES` is refused loudly.

    Readable and running are two sets: a version of module b or c may be read,
    because a run names it, but a new or reactivated one would be a prompt that
    no code path sends — a setting that nobody reads.
    """
    if modul not in MODULE:
        raise PromptError(f"Unbekanntes Modul {modul!r}; bekannt sind {', '.join(MODULE)}.")
    if modul not in ACTIVE_PROMPT_MODULES:
        raise PromptError(
            f"Module {modul!r} no longer runs; its versions stay readable, but no "
            f"version of it is written or activated. Running: "
            f"{', '.join(ACTIVE_PROMPT_MODULES)}."
        )


def _zu_zeile(roh: sqlite3.Row) -> Promptzeile:
    return Promptzeile(
        prompt_id=str(roh["id"]),
        module=str(roh["module"]),
        version=int(roh["version"]),
        text=str(roh["text"]),
        hash=str(roh["hash"]),
        active=bool(roh["active"]),
        created_at=str(roh["created_at"]),
    )
