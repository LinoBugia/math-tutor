"""Die eine Stelle, an der die Zeitgrenzen gelesen und gegeneinander geprüft werden.

## Warum es diese Datei gibt (Befund B-3, `HOST-REVIEW-21-22.md` §5.3)

Der Host hatte fünf Zeitzahlen an vier Orten und keine Aussage darüber, wie sie
zueinander stehen. Gemessen ergab das:

```text
TIH_REQUEST_TIMEOUT_SECONDS  (Middleware, alle Routen)   30 s
TIH_ORACLE_TIMEOUT_SECONDS   (je Providerlauf)           60 s  x 2 Versuche
```

Das Providerbudget (120 s) lag **über** der Routengrenze (30 s). Die Routengrenze
schnitt also immer zuerst, und der Aufrufer bekam `504 request_timeout` statt des
ehrlichen Providerzustands. Für die Rückfrage — heute `POST /reconsult`, damals
`POST /api/oracle/reconsult` — ist das mehr als kosmetisch: Ein 504 ist bei
ElevenLabs ein Tool-Fehler und nimmt den Failure-Path, genau der Ausgang, den
Regel Z für `get_solution` verhindert. Der Befund von damals gilt unverändert
für die Route von heute; sie läuft **im** Request und hat deshalb keine eigene
Zeitschicht, sondern die hostweite Routengrenze.

**Die Ordnung ist die Aussage, nicht die einzelne Zahl:**

```text
Providerlauf < Providerbudget < Routengrenze < Wartegrenze Regel Z
            < Routengrenze Long-Poll < Tool-Fenster ElevenLabs
                                  ↑
                    Obergrenze eines Solves = max(Providerbudget, Routengrenze)
```

Solange diese Kette hält, kann **jede** Route ihren eigenen Zustand melden,
bevor die Schicht darüber zuschlägt. Reißt sie, meldet der Host eine
Transportstörung, wo er einen Fachzustand hätte melden können.

**Bis Auftrag 29a war das dritte Glied nicht geprüft** (Host-Review 29, B-3):
`Routengrenze < Wartegrenze` stand hier als Kette, aber `verstoesse()` hielt nur
`Providerbudget ≤ Wartegrenze` dagegen — eine schwächere Aussage. Mit den
Vorgabewerten stimmte die Kette; erzwungen war sie nicht, und
`request_timeout_seconds = 180` neben `solution_wait_seconds = 170` passierte den
Start. Geprüft wird jetzt die **Obergrenze eines Solves**, weil das die Zahl ist,
die die Wartegrenze wirklich reißen kann.

## Warum das ein Startabbruch ist und keine Warnung

`Zeitstaffel.verstoesse()` ist die Prüfung, `app/main.py` bricht den Start damit
ab. Ein Host mit falsch gestaffelten Zahlen ist nicht „etwas ungünstig
konfiguriert" — er antwortet **immer** mit dem falschen Fehler, und zwar in
jeder Umgebung. Eine Warnung im Log wäre die Art Auskunft, die man erst liest,
wenn man den Fehler schon gesucht hat.

Der Abbruch gilt deshalb ausdrücklich nicht nur in production, anders als
`check_production_safety()`. Eine Wildcard-CORS-Regel ist lokal harmlos; eine
verdrehte Zeitstaffel ist es nicht.

## Grundsatz K: der Umzug in die Tabelle (Auftrag 27)

`REDESIGN-2026-09-03-TIHS-BACKEND.md` §3a verlangt, dass Zeitgrenzen als Zeilen
in der `config`-Tabelle liegen und zur Laufzeit gelesen werden. Diese Datei war
die Vorbereitung darauf, und der Umzug hat genau **eine** Lesestelle gekostet:
`zeitstaffel_aus_konfiguration()` stand zunaechst **neben** `zeitstaffel_fuer()`.
Mit Auftrag 28 ist die Settings-Fassung entfallen: Zwei Lesestellen fuer
dieselben Zahlen sind zwei Wahrheiten, und die Tabelle ist die, die Lino
verwaltet. Der Host verlangt dafuer seit Auftrag 28 eine Datenbank — ohne sie
gibt es weder Zeitzahlen noch Prompts, und ein Host ohne Prompt hat nichts, was
er tun koennte.

**Die Ordnungsprüfung greift damit beim Lesen und nicht nur beim Start mit
Vorgabewerten** (Auftrag 27 §3.3). Das ist der Punkt: Solange die Zahlen aus dem
Code kamen, war ein Startabbruch ausreichend, weil sie sich zwischen zwei Starts
nicht ändern konnten. Eine Zeile in einer Tabelle ändert sich, ohne dass jemand
neu startet — also muss die Prüfung dort sitzen, wo gelesen wird.

**Zwei Ebenen, absichtlich getrennt.** Der *Wertebereich* je Zeile ist Sache von
`app/storage/konfiguration.py` (`min`/`max` an der Zeile, eingerahmt von der
Zusicherung im Code). Die *Ordnung* zwischen den Zeilen ist Sache dieser Datei —
eine einzelne Zeile kann sie gar nicht ausdrücken. Beides zusammen ist die
Zusage; keine der beiden Hälften genügt allein.

**Welcher Zustand daraus folgt, entscheidet der Aufrufer.** Beim Start ist es ein
Abbruch. Beim Neuladen zur Laufzeit empfiehlt Bericht 25a §14.2 das Gegenteil:
die Zeile ablehnen und den alten Wert behalten — eine Tippfehlerzeile darf keinen
laufenden Tutor beenden. Deshalb liefert `zeitstaffel_aus_konfiguration()` die
Gründe als Ausnahme, statt selbst über den Prozess zu entscheiden.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

from app.storage.konfiguration import Konfiguration

#: Tool-Fenster von ElevenLabs für Webhook-Tools, in Sekunden.
#:
#: Belegt in `project-management/architecture/ELEVENLABS-TOOL-LIMITS-VERIFIED.md`
#: §2 — Primärquelle, gewinnt gegen jede Dokuseite. Keine Konfiguration: Der Wert
#: gehört einer fremden Plattform, und ihn hier verstellbar zu machen hieße, eine
#: Tatsache zur Meinung zu erklären.
TOOL_FENSTER_SECONDS: Final = 300.0

#: Zuschlag auf die Wartegrenze der Regel Z für den Rest des Requests.
#:
#: 240 s Warten plus 15 s ergeben 255 s — immer noch mit 45 s Abstand unter dem
#: Tool-Fenster. Der Zuschlag deckt Sitzungsprüfung, Zielauflösung und
#: Serialisierung; er ist bewusst klein, damit die Zeitgrenze eine Grenze bleibt.
#:
#: Stand bis Auftrag 25a in `app/main.py`. Er steht jetzt hier, weil er Teil der
#: Staffel ist und nicht Teil der App-Factory.
LONG_POLL_ZUSCHLAG_SECONDS: Final = 15.0

#: Zulässiger Wertebereich je konfigurierbarer Zahl: `(min, max)`, beide inklusiv.
#:
#: Das ist die Liste, die mit Auftrag 27 in die Spalten `min` und `max` der
#: `config`-Tabelle wandert (Grundsatz K). Sie steht hier als Datenstruktur und
#: nicht als `if`-Kette, damit der Umzug ein Kopiervorgang ist und keine
#: Übersetzungsarbeit.
#:
#: Die Untergrenzen sind bewusst nicht null: Eine Zeitgrenze von 0 s ist keine
#: enge Grenze, sondern ein Dienst, der nie antwortet. Die Obergrenzen halten die
#: Staffel unter dem Tool-Fenster, das niemand von hier aus verschieben kann.
GRENZEN: Final[dict[str, tuple[float, float]]] = {
    "oracle.timeout_seconds": (0.001, TOOL_FENSTER_SECONDS),
    "request_timeout_seconds": (0.001, TOOL_FENSTER_SECONDS),
}


class ZeitstaffelError(RuntimeError):
    """Die Zeitgrenzen stehen in einer Ordnung, in der eine Schicht die andere frisst.

    Ein Startabbruch und keine Warnung: Der Host würde sonst laufen und dabei
    jede betroffene Route mit einem Transportfehler beantworten, obwohl er den
    Fachzustand kennt.
    """


@dataclass(frozen=True)
class Zeitstaffel:
    """Alle Zeitschichten eines Hostlaufs, von innen nach außen.

    Frozen und ohne Zugriff auf `Settings`: Wer die Staffel in der Hand hat,
    liest Zahlen und leitet daraus ab — er kann sie nicht nebenbei verstellen.
    """

    #: Zeitgrenze **eines** Providerlaufs (`TIH_ORACLE_TIMEOUT_SECONDS`).
    provider_lauf_sekunden: float
    #: Wie viele Läufe ein Anwendungsfall höchstens auslöst (`MAX_PROVIDER_ATTEMPTS`).
    provider_versuche: int
    #: Hostweite Zeitgrenze je Request (`TIH_REQUEST_TIMEOUT_SECONDS`).
    routengrenze_sekunden: float
    #: Wartegrenze der Regel Z (`MAX_SOLUTION_WAIT_SECONDS`).
    long_poll_warten_sekunden: float
    #: Zuschlag der Long-Poll-Route über die Wartegrenze hinaus.
    long_poll_zuschlag_sekunden: float
    #: Tool-Fenster der Plattform. Nicht von uns verstellbar.
    tool_fenster_sekunden: float

    @property
    def providerbudget_sekunden(self) -> float:
        """Was ein Anwendungsfall im ungünstigsten Fall **rechnend** beim Anbieter verbringt.

        Alle zulässigen Versuche zu ihrer vollen Zeitgrenze — die reine Rechenzeit
        des Modells, ohne jede Wartezeit dazwischen.

        **BERICHTIGT IN AUFTRAG 29a (Host-Review 29, B-3).** Hier stand: „Die
        Wartezeit eines `retry-after` kommt **nicht** hinzu: `ProviderGateway`
        wartet nur, wenn danach noch ein vollständiger Versuch in das Budget
        passt." Der zweite Halbsatz stimmt, der erste folgt nicht aus ihm — *in
        welches* Budget der Versuch passen muss, sagt er nicht, und es ist nicht
        dieses hier. `app/oracle/composition.py` baut den Zugang mit
        `request_budget_seconds = routengrenze_sekunden` (180 s), nicht mit dem
        Providerbudget (150 s). Ein Wartehinweis von 30 s nach 75 s ist damit
        erlaubt, und der Lauf endet nach 180 s.

        Diese Zahl ist deshalb **nicht** die Obergrenze eines Laufs. Die steht in
        `solve_obergrenze_sekunden` — und sie ist die Zahl, die in eine Übergabe
        gehört.
        """
        return self.provider_versuche * self.provider_lauf_sekunden

    @property
    def solve_obergrenze_sekunden(self) -> float:
        """**Wie lange ein Solve im ungünstigsten Fall wirklich dauert.**

        Die Zahl, nach der Lino den Stalling-Zweig konfiguriert (Auftrag 24) —
        und die Zahl, gegen die die Wartegrenze der Regel Z stehen muss.

        Sie ist das Maximum zweier Wege, weil `ProviderGateway` zwei Uhren hat:

        - **ohne Wartehinweis** läuft die Versuchsschleife bis
          `providerbudget_sekunden`; das Zeitbudget begrenzt sie nicht, es
          begrenzt nur Wartezeiten;
        - **mit Wartehinweis** endet der letzte Versuch spätestens am
          `request_budget_seconds` des Zugangs, und das ist die Routengrenze:
          Ein `retry-after` wird nur gewährt, wenn danach noch ein voller Versuch
          hineinpasst (`Zeitbudget.erlaubt_wartezeit`, Reserve = eine
          Providerzeitgrenze).

        Mit den Vorgabewerten: `max(2 mal 75 s, 180 s) = 180 s`. Der Bericht zu
        Auftrag 29 nannte 150 s — das war das Providerbudget und damit die
        falsche der beiden Zahlen (B-3).
        """
        return max(self.providerbudget_sekunden, self.routengrenze_sekunden)

    @property
    def long_poll_routengrenze_sekunden(self) -> float:
        """Zeitgrenze der einen Route, die länger warten darf als alle anderen."""
        return self.long_poll_warten_sekunden + self.long_poll_zuschlag_sekunden

    def verstoesse(self) -> list[str]:
        """Alle verletzten Regeln als Klartext. Leer heißt: die Ordnung hält.

        Geprüft wird die **Ordnung**, nicht eine Zahlenliste. Eine Liste erlaubter
        Werte wäre bei der nächsten Anpassung veraltet; die Ordnung bleibt richtig,
        egal wie groß die Zahlen sind. Genau deshalb bleibt dieser Test auch dann
        aussagekräftig, wenn Auftrag 27 die Werte in die `config`-Tabelle verlegt.

        Die Meldungen nennen die Umgebungsvariable, die man anfassen muss. Ein
        Abbruch, der nur „Zeitgrenzen falsch" sagt, kostet eine halbe Stunde.
        """
        gruende: list[str] = []

        for name, wert in (
            ("oracle.timeout_seconds", self.provider_lauf_sekunden),
            ("request_timeout_seconds", self.routengrenze_sekunden),
        ):
            unten, oben = GRENZEN[name]
            if not math.isfinite(wert) or not (unten <= wert <= oben):
                gruende.append(
                    f"{name}={wert:g} liegt ausserhalb des zulaessigen Bereichs "
                    f"[{unten:g}, {oben:g}]."
                )

        if self.provider_versuche < 1:
            gruende.append(
                f"MAX_PROVIDER_ATTEMPTS={self.provider_versuche} ist kleiner als 1; "
                f"dann findet nie ein Providerlauf statt."
            )

        if self.providerbudget_sekunden >= self.routengrenze_sekunden:
            gruende.append(
                f"Providerbudget {self.providerbudget_sekunden:g} s "
                f"({self.provider_versuche} x TIH_ORACLE_TIMEOUT_SECONDS="
                f"{self.provider_lauf_sekunden:g} s) ist nicht kleiner als die "
                f"Routengrenze TIH_REQUEST_TIMEOUT_SECONDS="
                f"{self.routengrenze_sekunden:g} s. Folge: Modul A und Modul C "
                f"enden immer in 504 request_timeout statt im Providerzustand."
            )

        # **Die Regel, die bis Auftrag 29a fehlte** (Host-Review 29, B-3).
        #
        # Hier stand `providerbudget > long_poll_warten` — eine schwaechere
        # Aussage ueber dieselbe Sache. Sie liess `request_timeout_seconds = 180`
        # neben `solution_wait_seconds = 170` durch: Die Kette im Modulkopf
        # verlangt `Routengrenze < Wartegrenze`, geprueft wurde sie nie, und ein
        # Solve mit einem 30-s-Wartehinweis endete nach 170 s in `pending`.
        #
        # Die neue Regel prueft die **Obergrenze eines Solves** und deckt die
        # alte vollstaendig ab: `solve_obergrenze >= providerbudget` gilt immer,
        # also faellt jeder Fall, den die alte Regel fand, auch hier. Zwei
        # Meldungen fuer denselben Sachverhalt waeren eine, die nie erscheint.
        if self.solve_obergrenze_sekunden >= self.long_poll_warten_sekunden:
            gruende.append(
                f"Die Obergrenze eines Solves {self.solve_obergrenze_sekunden:g} s "
                f"(das groessere aus Providerbudget {self.providerbudget_sekunden:g} s "
                f"und Routengrenze TIH_REQUEST_TIMEOUT_SECONDS="
                f"{self.routengrenze_sekunden:g} s) ist nicht kleiner als die "
                f"Wartegrenze der Regel Z MAX_SOLUTION_WAIT_SECONDS="
                f"{self.long_poll_warten_sekunden:g} s. Folge: Ein Hintergrund-Solve "
                f"kann innerhalb des Long-Polls nicht fertig werden, und der Agent "
                f"bekommt regelmaessig pending, obwohl das Ergebnis Sekunden spaeter "
                f"da waere."
            )

        if self.routengrenze_sekunden > self.long_poll_routengrenze_sekunden:
            gruende.append(
                f"Routengrenze {self.routengrenze_sekunden:g} s ist groesser als die "
                f"Ausnahme der Long-Poll-Route "
                f"{self.long_poll_routengrenze_sekunden:g} s. Die Ausnahme darf die "
                f"Grenze nur anheben, sonst ist sie eine stille Verschaerfung."
            )

        if self.long_poll_warten_sekunden >= self.long_poll_routengrenze_sekunden:
            gruende.append(
                f"Wartegrenze {self.long_poll_warten_sekunden:g} s laesst der "
                f"Long-Poll-Route ({self.long_poll_routengrenze_sekunden:g} s) keinen "
                f"Zuschlag fuer Sitzungspruefung und Serialisierung."
            )

        if self.long_poll_routengrenze_sekunden >= self.tool_fenster_sekunden:
            gruende.append(
                f"Routengrenze des Long-Polls {self.long_poll_routengrenze_sekunden:g} s "
                f"ist nicht kleiner als das Tool-Fenster "
                f"{self.tool_fenster_sekunden:g} s. Dann laeuft ElevenLabs in sein "
                f"eigenes Timeout, und Regel Z laeuft ins Leere."
            )

        return gruende

    def als_tabelle(self) -> list[tuple[str, float, str]]:
        """Die Staffel als Zeilen `(Schicht, Sekunden, Quelle)` — für CLI und Bericht.

        Eine Methode und keine handgeschriebene Tabelle: Eine Tabelle im Bericht,
        die von Hand gepflegt wird, stimmt genau bis zur ersten Änderung.
        """
        return [
            ("Providerlauf (einzeln)", self.provider_lauf_sekunden, "TIH_ORACLE_TIMEOUT_SECONDS"),
            (
                f"Providerbudget ({self.provider_versuche} Versuche)",
                self.providerbudget_sekunden,
                "MAX_PROVIDER_ATTEMPTS x TIH_ORACLE_TIMEOUT_SECONDS",
            ),
            (
                "Routengrenze (hostweit)",
                self.routengrenze_sekunden,
                "TIH_REQUEST_TIMEOUT_SECONDS",
            ),
            (
                "Obergrenze eines Solves",
                self.solve_obergrenze_sekunden,
                "max(Providerbudget, Routengrenze) — die Zahl fuer Auftrag 24",
            ),
            (
                "Wartegrenze Regel Z",
                self.long_poll_warten_sekunden,
                "MAX_SOLUTION_WAIT_SECONDS",
            ),
            (
                "Routengrenze Long-Poll",
                self.long_poll_routengrenze_sekunden,
                "MAX_SOLUTION_WAIT_SECONDS + LONG_POLL_ZUSCHLAG_SECONDS",
            ),
            (
                "Tool-Fenster ElevenLabs",
                self.tool_fenster_sekunden,
                "ELEVENLABS-TOOL-LIMITS-VERIFIED.md §2",
            ),
        ]


def zeitstaffel_aus_konfiguration(konfiguration: Konfiguration) -> Zeitstaffel:
    """Baut die Staffel aus der `config`-Tabelle und prüft ihre Ordnung dabei.

    Fünf Zeilen, eine Lesestelle, dieselbe Prüfung wie beim Start aus den
    Settings. `TOOL_FENSTER_SECONDS` kommt ausdrücklich **nicht** aus der
    Tabelle: Der Wert gehört ElevenLabs, und ihn verstellbar zu machen hieße,
    eine Tatsache zur Meinung zu erklären (Bericht 25a §14.1).

    Zwei Fehlerarten, beide laut: `KonfigurationsError`, wenn eine Zeile fehlt
    oder ihr Wert außerhalb ihres Bereichs liegt; `ZeitstaffelError`, wenn die
    Zahlen einzeln zulässig sind, aber in einer Ordnung stehen, in der eine
    Schicht die andere frisst.
    """
    staffel = Zeitstaffel(
        provider_lauf_sekunden=konfiguration.zahl("oracle.timeout_seconds"),
        provider_versuche=konfiguration.ganzzahl("max_provider_attempts"),
        routengrenze_sekunden=konfiguration.zahl("request_timeout_seconds"),
        long_poll_warten_sekunden=konfiguration.zahl("solution_wait_seconds"),
        long_poll_zuschlag_sekunden=konfiguration.zahl("long_poll_zuschlag_seconds"),
        tool_fenster_sekunden=TOOL_FENSTER_SECONDS,
    )
    gruende = staffel.verstoesse()
    if gruende:
        raise ZeitstaffelError(" ".join(gruende))
    return staffel
