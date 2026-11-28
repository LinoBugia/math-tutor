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
ehrlichen Providerzustands.

**Die Ordnung ist die Aussage, nicht die einzelne Zahl:**

```text
Providerlauf < Providerbudget < Routengrenze
```

Das ist die Kette von Modul A, dem einen Modul, das im Host ein Modell ruft: Ein
Upload läuft **im** Request, und solange die Kette hält, meldet er seinen
Providerzustand, bevor die hostweite Routengrenze zuschlägt. Reißt sie, meldet
der Host eine Transportstörung, wo er einen Fachzustand hätte melden können.

**Bis Modul B und C entfernt wurden, war die Kette länger** (Stand am Git-Tag
`archive/oracle-modules-b-c`): Über der Routengrenze standen die Wartegrenze der
Regel Z, die Routengrenze des Long-Polls von `get-solution` und das Tool-Fenster
von ElevenLabs, und geprüft wurde dazu die Obergrenze eines Solves. Seit
`get-solution` nur noch die Ablage liest, wartet keine Route auf einen Lauf; die
Glieder darüber sind mit dem Long-Poll entfallen. Die Zeilen
`solution_wait_seconds` und `long_poll_zuschlag_seconds` gibt es weiter: Sie
sagen dem Client, wie lange er im Sprachmodus auf die Antwort des Tutors wartet
(`voiceReplyWaitSeconds`), und gehören zu keiner Kette dieser Datei.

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
#:
#: Seit Modul B und C entfernt wurden, wartet keine Route mehr auf einen Lauf. Es
#: bleibt die Obergrenze der beiden Zeitzahlen in `GRENZEN`, und die Routengrenze
#: liegt **streng** darunter (`Zeitstaffel.verstoesse()`): Auch die Agent-Routen
#: stehen unter der hostweiten Routengrenze, und der Host antwortet einem Werkzeug
#: selbst, bevor die Plattform aufgibt. Bis zum Schnitt erzwang das die Kette des
#: Long-Polls; seitdem eine eigene Regel.
TOOL_FENSTER_SECONDS: Final = 300.0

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

        Diese Zahl ist deshalb **nicht** die Obergrenze eines Laufs: Die ist das
        größere aus ihr und der Routengrenze. Bis Modul B und C entfernt wurden,
        stand sie als eigene Eigenschaft hier, gegen die Wartegrenze der Regel Z.
        """
        return self.provider_versuche * self.provider_lauf_sekunden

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

        # The host answers every tool call itself and within the tool window: its
        # own limit lies strictly below it. Until modules B and C were removed the
        # chain of the long poll forced that; since then this rule does.
        if (
            math.isfinite(self.routengrenze_sekunden)
            and self.routengrenze_sekunden >= TOOL_FENSTER_SECONDS
        ):
            gruende.append(
                f"Route limit TIH_REQUEST_TIMEOUT_SECONDS={self.routengrenze_sekunden:g} s is "
                f"not below the tool window of ElevenLabs ({TOOL_FENSTER_SECONDS:g} s). A tool "
                f"of the agent realm would run into the platform's timeout instead of the "
                f"host's answer."
            )

        if self.providerbudget_sekunden >= self.routengrenze_sekunden:
            gruende.append(
                f"Providerbudget {self.providerbudget_sekunden:g} s "
                f"({self.provider_versuche} x TIH_ORACLE_TIMEOUT_SECONDS="
                f"{self.provider_lauf_sekunden:g} s) ist nicht kleiner als die "
                f"Routengrenze TIH_REQUEST_TIMEOUT_SECONDS="
                f"{self.routengrenze_sekunden:g} s. Folge: Modul A endet immer in "
                f"504 request_timeout statt im Providerzustand."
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
        ]


def zeitstaffel_aus_konfiguration(konfiguration: Konfiguration) -> Zeitstaffel:
    """Baut die Staffel aus der `config`-Tabelle und prüft ihre Ordnung dabei.

    Drei Zeilen, eine Lesestelle, dieselbe Prüfung wie beim Start. Fünf waren es,
    bis Modul B und C entfernt wurden: `solution_wait_seconds` und
    `long_poll_zuschlag_seconds` gehörten zur Kette des Long-Polls.

    Zwei Fehlerarten, beide laut: `KonfigurationsError`, wenn eine Zeile fehlt
    oder ihr Wert außerhalb ihres Bereichs liegt; `ZeitstaffelError`, wenn die
    Zahlen einzeln zulässig sind, aber in einer Ordnung stehen, in der eine
    Schicht die andere frisst.
    """
    staffel = Zeitstaffel(
        provider_lauf_sekunden=konfiguration.zahl("oracle.timeout_seconds"),
        provider_versuche=konfiguration.ganzzahl("max_provider_attempts"),
        routengrenze_sekunden=konfiguration.zahl("request_timeout_seconds"),
    )
    gruende = staffel.verstoesse()
    if gruende:
        raise ZeitstaffelError(" ".join(gruende))
    return staffel
