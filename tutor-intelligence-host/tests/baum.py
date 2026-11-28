"""Die Dateimengen des Hostbaums — aus `__file__`, mit Untergrenze.

## Warum es diese Datei gibt

Der Host prüft an neun Stellen Eigenschaften, indem er über eine Menge von
Python-Dateien läuft und für jede Datei etwas **ausschließt**: „`SequenceIdFactory`
kommt in `app/` und `tools/` nicht vor", „das Testsecret steht nirgends im
Hostcode", „Modul B nennt kein Bild". Eine Abwesenheitsprüfung ist über einer
leeren Menge immer grün. Sie kann also aus zwei Gründen schweigen — weil nichts
zu finden war, oder weil sie nichts durchsucht hat — und von außen sieht beides
gleich aus.

Zwei Eigenschaften dieses Moduls machen den Unterschied unmöglich:

**Die Wurzel kommt aus `__file__`, nie aus dem Arbeitsverzeichnis.** Ein
`pathlib.Path("app").rglob("*.py")` liefert aus `tutor-intelligence-host/`
50 Dateien und aus dem Elternverzeichnis null. Dieselbe Suite, dasselbe Wort
„grün", zwei verschiedene Aussagen. Der Host-Review 21+22 §5.1 (Befund B-1) hat
das mit einer echten eingebauten Verletzung belegt: Testsecret und ein
`SequenceIdFactory()`-Aufruf in `app/core/version.py` machen die beiden
zuständigen Tests aus der Hostwurzel rot — und aus dem Elternverzeichnis nicht.

**Jede Menge hat eine Untergrenze.** Nicht nur „nicht leer": eine halb
weggefallene Menge ist genauso stumm wie eine leere, nur unauffälliger. Die
Zahlen stehen in `MINDESTENS`, eine je Bereich, und ein Bereich ohne Eintrag
lässt sich gar nicht erst sammeln — wer eine neue Sammelstelle baut, muss die
Zahl nennen.

Vorbild ist die Schranke des Clients (`ABSCHLUSSBERICHT-23` §4.1): „unter 20
Quelldateien oder unter 5 Baudateien bricht die Prüfung ab. Eine Prüfung über
ein leeres Verzeichnis besteht immer."

## Wie die Zahlen in `MINDESTENS` gewählt sind

Der Fehler, gegen den die Schranke steht, ist immer ein **Totalausfall der
Sammlung**: Die Wurzel zeigt woanders hin, der Ordner ist umbenannt, der Baum
ist nicht ins Image kopiert worden, das Muster passt nicht mehr. Keiner dieser
Fälle nimmt drei Dateien von fünfzig weg; sie nehmen alle.

Deshalb liegt die Schranke bei **rund der Hälfte des heutigen Bestands**, nach
unten gerundet, mit einem Boden von **2** für die kleinen Pakete — ein Paket ist
mehr als sein `__init__.py`. Das trifft jeden Totalausfall und jede halb
weggefallene Menge sicher, lässt einer echten Umstrukturierung aber die Hälfte
des Bestands als Spielraum. Fiele ein Bereich wirklich unter seine Zahl, ist das
ein Umbau, bei dem jemand über diese Datei nachdenken soll — und nicht eine
Zeile, die im Vorbeigehen angepasst wird.

## Warum eine Schranke auch **von oben** geprüft wird (Host-Review 27, W-3)

Die Regel oben ist eine Aussage über ein Verhältnis, nicht über eine Zahl. Sie
gilt am Tag, an dem jemand sie hinschreibt, und verfällt danach von selbst: Der
Bereich wächst, die Zahl bleibt. Am 2026-09-05 lagen **sechs von zehn**
Bereichen unter ihrer eigenen Regel, am deutlichsten `app/storage` mit der
Schranke 2 bei elf Dateien — neun Dateien hätten verschwinden können, und jede
Abwesenheitsprüfung darüber wäre grün geblieben.

Das ist derselbe Sachverhalt wie eine fehlende Schranke, nur in langsamer Form.
Deshalb steht neben jeder Untergrenze eine **Verfallsgrenze**, geprüft in
`tests/test_baum.py`:

> Eine Schranke muss mindestens **ein Viertel** des Bestands ihres Bereichs
> halten. Hält sie weniger, ist der Test rot und nennt die Zahl, die nach der
> Regel dort hingehört.

**Warum ein Viertel und nicht die Hälfte.** Eine Prüfung, die exakt die Regel
durchsetzte, würde bei der ersten hinzugefügten Datei rot — die Zahl liefe dem
Bestand automatisch hinterher, jeder Auftrag höbe sie im Vorbeigehen an, und die
Schranke wäre wieder das, was sie nicht sein soll: eine Zeile, über die niemand
nachdenkt. Ein Viertel heißt dagegen: Die Zahl darf auf die Hälfte ihres Anspruchs
absinken, weiter nicht. Genau dort hört sie auf zu wirken — eine Schranke unter
einem Viertel überlebt es, dass **die Hälfte** des Bereichs wegfällt, und das ist
der Fehler, gegen den diese Datei überhaupt gebaut ist.

**Warum das bei normaler Arbeit nicht ständig zuschlägt.** Mit den am 2026-09-05
nachgezogenen Zahlen darf jeder Bereich sich ungefähr **verdoppeln**, bevor die
Grenze greift: 60 weitere Dateien in `app`, 68 in `tests`, 9 in `app/storage`.
Auftrag 27 — der Auftrag, der `app/storage` angelegt hat — brachte acht. Ein
Auftrag dieser Größe passt also hinein; erst der zweite oder dritte in Folge
löst aus, und dann zu Recht.
"""

from __future__ import annotations

import pathlib

#: Wurzel des Hostbaums: das Verzeichnis über `tests/`. Aus `__file__`, damit sie
#: nicht davon abhängt, aus welchem Ordner `pytest` gestartet wurde.
BAUM = pathlib.Path(__file__).resolve().parent.parent

#: Der Teiler der Regel: rund die **Hälfte** des Bestands.
TEILER = 2

#: Der Boden für kleine Pakete — ein Paket ist mehr als sein `__init__.py`.
BODEN = 2

#: Ab welchem Vielfachen der Schranke ein Bereich als „entwachsen" gilt.
#:
#: Vier heißt: Die Schranke hält noch ein Viertel des Bestands. Die Herleitung
#: steht oben im Modulkopf; kurz — die Hälfte wäre eine Prüfung, die bei jeder
#: neuen Datei anschlägt und deshalb gedankenlos weggeklickt würde, und ein
#: Viertel ist der Punkt, an dem die Schranke aufhört, eine halb weggefallene
#: Menge zu bemerken.
VERFALLSFAKTOR = 4

#: Untergrenze je Bereich, daneben der Bestand am 2026-09-05 (Auftrag 27a).
#:
#: Ein Bereich, der hier nicht steht, lässt sich nicht sammeln. Das ist Absicht:
#: Die Zahl ist Teil der Zusicherung, nicht ihre Verzierung.
#:
#: Die Zahlen sind mit Auftrag 27a auf den Bestand nachgezogen worden, nachdem
#: der Host-Review 27 (W-3) sie in sechs von zehn Bereichen als verfallen
#: nachgewiesen hatte. `tests/test_baum.py` hält beide Richtungen fest: dass
#: heute jeder Bereich seine Zahl erreicht **und** dass keine Zahl gegenüber
#: ihrem Bereich verfallen ist.
MINDESTENS: dict[str, int] = {
    "app": 30,  # 2026-09-06: 61  (unveraendert; 2026-09-05: 60)
    "tools": 3,  # 2026-09-06:  7  (vorher 4 bei 9) — Auftrag 28
    "app/core": 5,  # 2026-09-06: 11  (unveraendert)
    "app/contracts": 2,  # 2026-09-06:  3  — Boden
    "app/storage": 5,  # 2026-09-06: 11  (unveraendert)
    "app/oracle": 16,  # 2026-09-06: 33  (unveraendert; +aufgabe, -exercise)
    "app/oracle/aufgabe": 2,  # 2026-09-06:  5  — Boden, neu in Auftrag 28
    # `app/oracle/solver` (2) and `app/oracle/rueckfrage` (2) went with the cut of
    # modules B and C: there is nothing left to collect there.
    "tools/oracle_dev": 2,  # 2026-09-06:  4  (vorher 3 bei 6) — Auftrag 28
    "tests": 32,  # 2026-09-06: 75  (unveraendert; 64 vor Auftrag 28a)
}

#: **Was Auftrag 28 an diesen Zahlen geaendert hat und warum.**
#:
#: Drei Bereiche sind geschrumpft, weil Code entfallen ist — nicht, weil er
#: umgezogen waere:
#:
#: | Bereich | vorher | jetzt | Grund |
#: |---|---|---|---|
#: | `tools` | 9 → 7 | 4 → 3 | `session.py` und `interactive.py` entfallen mit `run`/`chat` |
#: | `tools/oracle_dev` | 6 → 4 | 3 → 2 | dieselben zwei Dateien |
#: | `tests` | 68 → 64 | 34 → 32 | vier Testdateien haben ihren Gegenstand verloren |
#:
#: Die Schranken sind **nach unten nachgezogen**, weil ein Bereich sonst unter
#: seiner Zahl laege und `sammle()` mit `UnplausibleGrundmengeError` abbraeche —
#: eine Abwesenheitspruefung waere dann nicht mehr grün ueber einer leeren
#: Menge, sondern gar nicht mehr lauffaehig. Die Regel ist dieselbe geblieben:
#: rund die Haelfte des Bestands, Boden 2.
#:
#: `app/oracle/exercise` ist **ersetzt** durch `app/oracle/aufgabe` — dasselbe
#: Modul A auf dem neuen Datenmodell. `app/oracle` selbst bleibt bei 16: Es hat
#: ein Paket verloren und eines gewonnen, und die Zahl der Dateien ist mit 33
#: sogar leicht gestiegen.


def empfohlene_schranke(bestand: int) -> int:
    """Die Zahl, die nach der Regel dieser Datei in `MINDESTENS` gehört.

    Als Funktion und nicht als Kopfrechnung im Bericht: Wer eine Zahl nachzieht,
    soll sie nicht selbst ableiten müssen — und der Test, der das Verfallen
    meldet, nennt damit dieselbe Zahl, die der Mensch hinschreiben würde.
    """
    return max(BODEN, bestand // TEILER)


def verfallsgrenze(schranke: int) -> int:
    """Der größte Bestand, den diese Schranke noch trägt."""
    return max(BODEN, schranke) * VERFALLSFAKTOR


class UnplausibleGrundmengeError(AssertionError):
    """Die Sammlung hat zu wenig gefunden, um eine Aussage zu tragen.

    `AssertionError`, weil genau das der Sachverhalt ist: Nicht der Hostcode ist
    kaputt, sondern die Zusicherung über ihn ist keine mehr.
    """


def sammle(wurzel: pathlib.Path, bereich: str, mindestens: int) -> list[pathlib.Path]:
    """Die eine Stelle, an der im Host über Dateien gesammelt wird.

    Getrennt von `python_dateien` gehalten, damit die Schranke selbst gegen ein
    echtes leeres Verzeichnis prüfbar ist (`tests/test_baum.py`) — ohne dafür
    einen nur für Tests gedachten Parameter in die öffentliche Form zu ziehen.
    """
    ordner = wurzel / bereich
    if not ordner.is_dir():
        raise UnplausibleGrundmengeError(f"{ordner} ist kein Verzeichnis")

    dateien = sorted(ordner.rglob("*.py"))
    if len(dateien) < mindestens:
        raise UnplausibleGrundmengeError(
            f"{ordner} enthaelt {len(dateien)} Python-Dateien, erwartet sind "
            f"mindestens {mindestens}. Entweder zeigt die Wurzel woanders hin, "
            f"oder der Baum ist umgebaut worden — im zweiten Fall gehoert die "
            f"Zahl in tests/baum.py angefasst, nicht der Test."
        )
    return dateien


def files_below(directory: pathlib.Path, *, at_least: int) -> list[pathlib.Path]:
    """Every file below a directory **a test produced** — with a floor (order 46).

    The second collector of this file, and here for the reason the first is: a
    walk over the wrong root finds nothing, and two empty listings are equal.
    The round trip of a course package compares exactly such listings; without
    the floor it would be green over a directory that was never written.

    Not for the source tree — that is `sammle()` with its roots from `__file__`.
    """
    if not directory.is_dir():
        raise UnplausibleGrundmengeError(f"{directory} is no directory")
    found = sorted(path for path in directory.rglob("*") if path.is_file())
    if len(found) < at_least:
        raise UnplausibleGrundmengeError(
            f"{directory} holds {len(found)} file(s), expected are at least {at_least}."
        )
    return found


#: Untergrenze der Betreiberdateien (Auftrag 31a §5).
#:
#: Heute sieben: `.env.example`, `README.md` und fuenf unter `docs/`. Nach der
#: Regel dieser Datei — rund die Haelfte, Boden 2 — also drei. Sie faellt bei
#: genau dem Fehler, gegen den sie steht: umbenannter Ordner, geaendertes
#: Muster, falsche Wurzel.
MINDESTENS_BETREIBERDATEIEN = 3


def betreiberdateien() -> list[pathlib.Path]:
    """Die Dateien, in denen ein **Betreiber** nachschlaegt — Markdown und Vorlage.

    Sie steht hier und nicht im pruefenden Testmodul, weil hier die **eine**
    Sammelstelle des Testbaums ist (`TestEsGibtNurEineSammelstelle`): Wer
    sammelt, sammelt ueber diese Datei — mit Wurzel aus `__file__` und mit
    Untergrenze. Ein zweites `glob` anderswo waere die naechste Verkleidung des
    Befunds B-1.

    `docs/` als **Ordner** und nicht als Liste: Eine neue Betreiberdatei faellt
    damit von selbst unter die Zusicherungen, die ueber diese Menge laufen.
    """
    ordner = BAUM / "docs"
    if not ordner.is_dir():
        raise UnplausibleGrundmengeError(f"{ordner} ist kein Verzeichnis")

    gefunden = [BAUM / ".env.example", BAUM / "README.md", *sorted(ordner.glob("*.md"))]
    fehlend = [datei for datei in gefunden if not datei.is_file()]
    if fehlend:
        raise UnplausibleGrundmengeError(f"Betreiberdateien fehlen: {fehlend}")
    if len(gefunden) < MINDESTENS_BETREIBERDATEIEN:
        raise UnplausibleGrundmengeError(
            f"{len(gefunden)} Betreiberdateien, erwartet sind mindestens "
            f"{MINDESTENS_BETREIBERDATEIEN}. Entweder zeigt die Wurzel woanders "
            f"hin, oder der Baum ist umgebaut worden."
        )
    return gefunden


def python_dateien(*bereiche: str) -> list[pathlib.Path]:
    """Alle `*.py` unter den genannten Bereichen des Hostbaums, sortiert.

    Die Wurzel ist immer `BAUM`, die Schranke immer die aus `MINDESTENS`. Bei
    mehreren Bereichen wird **jeder einzeln** geprüft und nicht die Summe:
    sonst gäbe ein voller Bereich einem leeren Deckung — `app` mit 50 Dateien
    trüge ein leeres `tools` mit, und genau das ist der Fehler B-1 in neuer
    Verkleidung.
    """
    if not bereiche:
        raise UnplausibleGrundmengeError(
            "python_dateien() ohne Bereich. Das Ergebnis waere eine leere Liste, "
            "und jede Abwesenheitspruefung darueber waere gruen, ohne etwas "
            "durchsucht zu haben — genau der Fehler, gegen den diese Datei steht. "
            "Aufgetreten ueber `python_dateien(*CODEBEREICHE)` mit geleertem "
            "CODEBEREICHE (Host-Review 28, W-1b)."
        )

    unbekannt = [bereich for bereich in bereiche if bereich not in MINDESTENS]
    if unbekannt:
        raise UnplausibleGrundmengeError(
            f"Bereiche ohne Untergrenze in tests/baum.py: {unbekannt}"
        )

    dateien: list[pathlib.Path] = []
    for bereich in bereiche:
        dateien.extend(sammle(BAUM, bereich, MINDESTENS[bereich]))
    return dateien


#: **The area the read contract of the agent realm lives in, and so its floor.**
#:
#: The answer of `GET /get-solution/{subexerciseId}` and its read path left
#: module B for `app/oracle/read_solution.py` — a file directly in `app/oracle`,
#: whose floor stands in `MINDESTENS` above. Until then the floor of their place
#: was that of `app/oracle/solver`, and that entry goes when module B goes; this
#: area stays. `tests/oracle/test_read_solution.py` collects over it and demands
#: the contract be defined in exactly that one file: with the area's entry taken
#: out of `MINDESTENS`, the collection refuses, and the test is red.
READ_CONTRACT_AREA = "app/oracle"
