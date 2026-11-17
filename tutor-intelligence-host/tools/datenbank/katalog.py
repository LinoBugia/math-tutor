"""Der Katalog — **was ist schon geloest**, fuer den Betreiber (Auftrag 37 §3).

```text
python -m tools.datenbank katalog              # die juengsten 20 Aufgaben
python -m tools.datenbank katalog --grenze 50
```

## Warum diese Frage hier steht und nicht im Browser

„Was ist schon geloest" ist eine **Betreiberfrage**. Im Client-Realm waere schon
die Antwort „ja" eine Aussage ueber Loesungen — Invariante S kennt keine kleine
Menge davon, und die Aufgabenliste (`GET /api/exercise-list`) ist deshalb so
gebaut, dass sie sich nicht einmal aendert, wenn geloest wird.

Hier darf der Katalog alles sagen: welche Aufgabe, welche Teilaufgaben, wie viele
Fassungen, woher (`solver`/`reconsult`), wann, und was die Laeufe gekostet haben.
Er entsteht an der einzigen Stelle, an der Loesungswissen sichtbar sein darf —
der Konsole dessen, der den Host betreibt —, und die HTTP-Grenze lernt davon
nichts. Das ist **Linos Katalog**: Wer vor einem Testlauf wissen will, welches
Blatt schon bezahlt ist, liest es hier und waehlt es im Client.

## Was er ausdruecklich **nicht** ausgibt

**Keinen Loesungstext.** Nicht, weil er ihn nicht zeigen duerfte — das tut
`transkripte --voll` —, sondern weil die Frage „was ist geloest" ihn nicht
braucht. Ein Katalog, der nebenbei Musterloesungen in ein Terminal schreibt, landet
in Screenshots.

## Die Kosten — und was an ihnen fehlt

**Kosten sind Tokens.** `runs.usage` traegt je Lauf `input_tokens` und
`output_tokens`; einen Preis fuehrt der Host nicht, und ihn hier hinzuschreiben
waere eine zweite, ungepflegte Wahrheit neben der Rechnung des Anbieters.

**Nicht jede `runs`-Zeile ist ein bezahlter Lauf.** Ein Lauf, den der
Kostendeckel abgewiesen hat, hinterlaesst eine Zeile und ist nie hinausgegangen
(`UNBEZAHLTE_GRUENDE` in `app/oracle/composition.py` — dieselbe Menge, mit der der
Deckel selbst zaehlt). Der Katalog zaehlt sie getrennt.

**Module A costs belong to their sheet (task 38).** An A run creates the
subexercises, so its row has no `subexercise_id`. Since migration step 5 it
carries `exercise_id` instead, set once the sheet exists, and the catalog shows
those runs under their sheet in a `sheet` line above the subexercises. B and C
runs carry both anchors and are counted under their subexercise only — never
twice.

What is left at the end belongs to **no** sheet: an A run that ended in an error
(it produced none), a single run of B or C on free text, and every row written
before step 5. They are not guessed from timestamps: that would be an
attribution that turns wrong with two concurrent uploads or a rejected run,
without saying so.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from app.oracle.composition import UNBEZAHLTE_GRUENDE
from app.storage.datenbank import Datenbank
from app.storage.inhalte import Aufgabe, Inhalte, Loesung, Teilaufgabe
from app.storage.transkript import Laufzeile, Transkripte
from tools.datenbank.beispiel import BEISPIEL_QUELLE

#: Wie viele Aufgaben der Katalog ohne `--grenze` nennt.
#:
#: Eine Zahl im Werkzeug und keine `config`-Zeile: Sie begrenzt keine Route und
#: keinen Erschoepfungshebel, sondern die Laenge einer Terminalausgabe, und wer
#: mehr sehen will, sagt es beim Aufruf.
VORGABE_GRENZE = 20

#: The label of a sheet's own runs in the output (task 38). A word and not an
#: indentation alone, so the line cannot be mistaken for the cost line of a
#: subexercise or for the collected runs at the end.
SHEET_LABEL = "sheet"

Schreiber = Callable[[str], None]


@dataclass
class Kosten:
    """Was die Laeufe **eines** Moduls an einer Stelle gekostet haben."""

    #: Laeufe, die hinausgegangen sind — also bezahlt.
    bezahlt: int = 0
    #: Davon mit Fehlergrund. Bezahlt sind sie trotzdem.
    fehlgeschlagen: int = 0
    #: Am Kostendeckel abgewiesen: eine Zeile, aber nie hinausgegangen.
    unbezahlt: int = 0
    eingabe_tokens: int = 0
    ausgabe_tokens: int = 0
    #: Bezahlte Laeufe ohne Tokenangabe — dann sind die Summen eine Untergrenze.
    ohne_angabe: int = 0

    def zaehle(self, lauf: Laufzeile) -> None:
        if lauf.error in UNBEZAHLTE_GRUENDE:
            self.unbezahlt += 1
            return
        self.bezahlt += 1
        if lauf.error is not None:
            self.fehlgeschlagen += 1
        verbrauch = lauf.usage or {}
        eingabe = verbrauch.get("input_tokens")
        ausgabe = verbrauch.get("output_tokens")
        if eingabe is None and ausgabe is None:
            self.ohne_angabe += 1
        self.eingabe_tokens += int(eingabe or 0)
        self.ausgabe_tokens += int(ausgabe or 0)

    def __str__(self) -> str:
        teile = [f"{self.bezahlt} bezahlte(r) Lauf/Laeufe"]
        if self.fehlgeschlagen:
            teile.append(f"davon {self.fehlgeschlagen} mit Fehler")
        teile.append(f"in {self.eingabe_tokens} / out {self.ausgabe_tokens} Tokens")
        if self.ohne_angabe:
            teile.append(f"{self.ohne_angabe} ohne Tokenangabe (Summe ist Untergrenze)")
        if self.unbezahlt:
            teile.append(f"{self.unbezahlt} am Deckel abgewiesen, unbezahlt")
        return ", ".join(teile)


def kosten_je_modul(laeufe: Iterable[Laufzeile]) -> dict[str, Kosten]:
    """Die Laeufe, nach Modul summiert — `a`, `b`, `c` in dieser Reihenfolge."""
    summe: dict[str, Kosten] = {}
    for lauf in laeufe:
        summe.setdefault(lauf.module, Kosten()).zaehle(lauf)
    return dict(sorted(summe.items()))


@dataclass(frozen=True)
class Teilaufgabenstand:
    teilaufgabe: Teilaufgabe
    #: Alle Fassungen, aelteste zuerst. Die letzte gilt (Redesign §5).
    fassungen: tuple[Loesung, ...]
    kosten: dict[str, Kosten] = field(default_factory=dict)

    @property
    def zustand(self) -> str:
        """Ein Wort fuer die Frage, um die es geht — geloest oder nicht, und warum nicht.

        `blockiert` ist die Teilaufgabe mit einer Unklarheit: Modul B loest sie
        nicht, sondern antwortet `blocked` (Redesign §3.1). Sie wird auch durch
        einen weiteren Testlauf nicht geloest, und das soll hier stehen.
        """
        if self.fassungen:
            return "GELOEST"
        if self.teilaufgabe.ambiguity:
            return "blockiert"
        return "offen"


@dataclass(frozen=True)
class Aufgabenstand:
    aufgabe: Aufgabe
    teilaufgaben: tuple[Teilaufgabenstand, ...]
    #: Runs on the sheet itself and on none of its subexercises: its module A
    #: run, and any B or C run whose subexercise has since been deleted
    #: (migration step 5).
    kosten: dict[str, Kosten] = field(default_factory=dict)


@dataclass(frozen=True)
class Katalog:
    #: Dieselbe Reihenfolge wie `GET /api/exercise-list`: die juengste zuerst.
    aufgaben: tuple[Aufgabenstand, ...]
    #: Runs attached to no sheet at all: an A run that ended in an error, a
    #: single run of B or C on free text, every row older than migration step 5.
    #: Until task 38 this held every run without a subexercise — and with it
    #: every A run.
    unattributed: dict[str, Kosten]


def baue_katalog(datenbank: Datenbank, *, grenze: int = VORGABE_GRENZE) -> Katalog:
    """Liest den Bestand. Schreibt nichts, ruft nichts, kostet nichts.

    Die Aufgaben kommen aus **derselben** Abfrage wie die Aufgabenliste
    (`Inhalte.juengste_aufgaben`) — was Lino hier oben sieht, steht im Client
    ebenfalls oben.
    """
    if grenze < 1:
        raise ValueError(f"--grenze muss mindestens 1 sein, nicht {grenze}.")
    inhalte = Inhalte(datenbank)
    transkripte = Transkripte(datenbank)
    aufgaben = tuple(
        Aufgabenstand(
            aufgabe=eintrag.aufgabe,
            teilaufgaben=tuple(
                Teilaufgabenstand(
                    teilaufgabe=teil,
                    fassungen=tuple(inhalte.loesungen(teil.id)),
                    kosten=kosten_je_modul(transkripte.fuer_teilaufgabe(teil.id)),
                )
                for teil in inhalte.teilaufgaben(eintrag.aufgabe.id)
            ),
            kosten=kosten_je_modul(transkripte.exercise_level(eintrag.aufgabe.id)),
        )
        for eintrag in inhalte.juengste_aufgaben(grenze)
    )
    return Katalog(
        aufgaben=aufgaben,
        unattributed=kosten_je_modul(transkripte.unattributed()),
    )


def schreibe_katalog(katalog: Katalog, schreiben: Schreiber, *, grenze: int) -> None:
    """Die Ausgabe. Kennungen, Zustaende, Fassungen, Kosten — kein Loesungstext."""
    schreiben(
        f"== Katalog: {len(katalog.aufgaben)} Aufgabe(n), die juengste zuerst "
        f"(hoechstens {grenze}) =="
    )
    schreiben("   Kosten sind Tokens aus runs.usage. Einen Preis fuehrt der Host nicht.")
    if not katalog.aufgaben:
        schreiben("")
        schreiben("Keine Aufgaben angelegt.")

    for stand in katalog.aufgaben:
        aufgabe = stand.aufgabe
        geloest = sum(1 for teil in stand.teilaufgaben if teil.fassungen)
        marke = "  [Beispieldaten]" if aufgabe.source_file == BEISPIEL_QUELLE else ""
        schreiben("")
        # The origin of every sheet (`exercises.origin`, order 54). Since order
        # 54a it is the only place a curated sheet says so on this line: its name
        # is the bare title and no longer begins with "curated: ".
        schreiben(
            f"{aufgabe.id}  {aufgabe.created_at}  {aufgabe.source_file}  "
            f"{geloest}/{len(stand.teilaufgaben)} Teilaufgabe(n) geloest"
            f"  [{aufgabe.origin}]{marke}"
        )
        # The sheet's own runs before its subexercises: the vision run came
        # first, and it is what a new upload of the same sheet would cost again.
        if not stand.kosten:
            schreiben(f"  {SHEET_LABEL}  no run attached to the sheet itself")
        for modul, kosten in stand.kosten.items():
            schreiben(f"  {SHEET_LABEL}  {modul}: {kosten}")
        for teil in stand.teilaufgaben:
            schreiben(
                f"  {teil.teilaufgabe.id}  {teil.teilaufgabe.label:<6} {teil.zustand:<10} "
                f"{_fassungen(teil.fassungen)}"
            )
            if not teil.kosten:
                schreiben("      keine Laeufe")
            for modul, kosten in teil.kosten.items():
                schreiben(f"      {modul}: {kosten}")

    schreiben("")
    if katalog.unattributed:
        schreiben(
            "Runs attached to no sheet — an A run that ended in an error produced "
            "none, a single run of B or C works on free text, and rows written "
            "before migration step 5 carry no anchor:"
        )
        for modul, kosten in katalog.unattributed.items():
            schreiben(f"  {modul}: {kosten}")
    else:
        schreiben("Runs attached to no sheet: none.")


def _fassungen(fassungen: tuple[Loesung, ...]) -> str:
    if not fassungen:
        return "keine Fassung"
    teile = [f"v{fassung.version} {fassung.origin} {fassung.created_at}" for fassung in fassungen]
    return f"{len(fassungen)} Fassung(en): {', '.join(teile)}  <- v{fassungen[-1].version} gilt"


__all__ = [
    "VORGABE_GRENZE",
    "Aufgabenstand",
    "Katalog",
    "Kosten",
    "Teilaufgabenstand",
    "baue_katalog",
    "kosten_je_modul",
    "schreibe_katalog",
]
