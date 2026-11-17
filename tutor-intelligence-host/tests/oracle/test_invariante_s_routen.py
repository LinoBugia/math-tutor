"""Invariante S, **baulich** an den Antwortmodellen der Client-Routen (Auftrag 28 §7).

## Warum über die Modelle und nicht über Beispielantworten

`tests/oracle/test_invariante_s.py` prüft den **serialisierten Körper** einer
echten Antwort: Er trägt keinen Lösungsinhalt. Das ist ein guter Nachweis und ein
unvollständiger — er belegt, dass **dieser eine Fall** nichts durchließ. Ein Feld,
das jemand später hinzufügt und das nur bei gesetztem Wert erscheint, sähe er nie.

Diese Datei prüft die **Form** statt eines Falls: Sie läuft rekursiv über die
Antwortmodelle der beiden Client-Routen und hält deren Feldmenge als Gleichheit
fest. Ein neues Feld — gleich welchen Namens, gleich ob optional — macht sie rot,
**ohne dass jemand daran denken muss**. Genau das verlangt §7.

## Warum die Pruefung seit Auftrag 29 **sucht** statt aufzuzaehlen

Die erste Fassung nannte zwei Modellklassen beim Namen. Das trug genau so lange,
wie der Client-Realm aus genau diesen zwei bestand — ein spaeter hinzugefuegtes
Antwortmodell haette sie nicht mehr geprueft, und die Pruefung waere nicht mit
dem gewachsen, was sie prueft (Auftrag 29 §2, Kriterium 8).

Deshalb liest sie jetzt `router_client.ANTWORTMODELLE` und haelt **zwei**
Bedingungen:

1. **Vollstaendigkeit.** Jede Route des Client-Routers steht in der Zuordnung.
   Eine neue Route ohne Eintrag ist rot.
2. **Feldform.** Jedes eingetragene Modell besteht die Namenspruefung, und die
   Vereinigung ihrer Felder ist genau `ERLAUBTE_FELDER`.

Eine neue Client-Route ist damit auf zwei Wegen rot: ohne Eintrag, weil die
Vollstaendigkeit fehlt, und mit Eintrag, sobald ihr Modell ein Feld mit
Loesungsbezug traegt.

## Warum die Pruefung seit Auftrag 29a **alle** Router deckt

Bis dahin las sie ausschliesslich `router_client.ANTWORTMODELLE`. Der Review zu
Auftrag 29 hat die Luecke mit einer eigenen Route belegt: Ein `/health/solution`
im Router von `app/core/health.py`, das `{"solutionMd": …}` lieferte, machte vier
Tests rot — **alle vier nur, weil eine Route dazugekommen war**, keiner, weil sie
eine Loesung trug. Die Frage lautet aber „traegt **irgendein** Modell des
Client-Realms Loesungsinhalt", nicht „traegt dieses eine" (B-2).

Deshalb laeuft die Namenspruefung jetzt ueber **jede Nicht-Agent-Route der
gebauten App** (`tests/routen.py`), und zwar auf zwei Wegen zum Modell:

| Woher | Wer |
|---|---|
| `route.response_model` | `app/core/health.py` |
| `ANTWORTMODELLE` des definierenden Moduls | `app/oracle/router_client.py` |

Der Client-Router serialisiert bewusst selbst (fuer `cache-control:
no-store`) und traegt deshalb kein `response_model`.

Eine Route, zu der sich auf **keinem** der beiden Wege ein Modell finden laesst,
ist rot. Das ist der Punkt: Ein dritter Router mit `solutionMd` faellt damit
nicht mehr nur Listen-Gleichheiten auf, sondern der Pruefung, die nach
Loesungsinhalt sucht.

## Die eine benannte Ausnahme — was der Client-Realm trotzdem verraet

Beide Pruefungen unten sind gegen `symbolClasses` **konstruktionsbedingt
blind**: Der Name klingt harmlos, und das Feld stand schon in
`TeilaufgabeAnsicht`, bevor es etwas verraten konnte. Es verraet trotzdem etwas
(Host-Review 30, B-4):

> Modul B und Modul C rufen nach dem Schreiben einer Loesung
> `ergaenze_symbolklassen()`. Nennt der Loesungsweg eine Klasse, die die Palette
> noch nicht hatte, waechst die Liste. Ein Browser, der
> `GET /api/exercises/{exerciseId}` zweimal liest, sieht daran, **dass** eine
> Loesung entstanden oder revidiert wurde.

Kein Loesungsinhalt — aber eine Aussage **ueber** Loesungen, und genau die Art
Aussage, die `LOESUNGSNAMEN` mit `solCounter` und `hasSolution` ausschliesst.
Die Kette gibt es seit Auftrag 29 (`solver/service.py`), nicht erst seit 30.

**Entschieden: zulaessig** (`ABNAHME-30-2026-09-08.md` §4). Die Palette folgt
nach `FEATURE-MATH-SYMBOLS.md` §4 bewusst dem Loesungsweg; sie existiert, damit
der Lernende die Zeichen hat, die er zum Schreiben braucht. Das Signal ist
schwach — „irgendwann wurde etwas geschrieben, und es kam Algebra vor" — und
fachlich gewollt.

**Aber benannt und beschrankt, nicht uebersehen.** `ABGELEITETE_SIGNALE` unten
fuehrt sie mit ihrem Grund, und `TestDieAusnahmeBleibtEine` haelt die Zahl
fest. Eine zweite Ausnahme dieser Art soll auffallen, statt sich anzureihen —
dieselbe Bauform wie `AGENT_REALM_AUSNAHMEN` in `app/oracle/router_agent.py`.

## Was noch dazukommt

Eine Namensprüfung ist die zweite Hälfte: Sie erkennt ein Feld, das *inhaltlich*
nach Lösung riecht, auch wenn es niemand in die Liste eingetragen hat. Beide
zusammen fangen die zwei Wege, auf denen ein Leck entsteht — jemand fügt ein Feld
hinzu (Gleichheit schlägt an) oder jemand fügt es hinzu **und** trägt es ein
(die Namensprüfung schlägt an).

Die Gegenprobe (Auftrag 28 §12.3) steht als Test hier drin und nicht nur im
Bericht: Ein Modell mit einem Lösungsfeld wird von derselben Prüfung erkannt.
Eine Gegenprobe, die einmal von Hand lief, verfällt mit dem nächsten Umbau.
"""

from __future__ import annotations

import importlib
import re
from typing import Any

import pytest
from pydantic import BaseModel, Field, ValidationError

from app.contracts.common import InstanceView
from app.core.health import LiveResponse, ReadyResponse
from app.oracle.aufgabe.contracts import AufgabeAnsicht, AufgabenListe, TeilaufgabeAnsicht
from app.oracle.models import OracleModel
from app.oracle.router_client import ANTWORTMODELLE
from app.oracle.router_client import router as client_router
from tests.routen import Routeneintrag, answer_variants, client_realm_routen, route_of

#: Die Felder, die die Aufgabenansicht tragen darf — **abschliessend**.
ERLAUBTE_FELDER = frozenset(
    {
        "contract",
        "exerciseId",
        "sourceFile",
        "createdAt",
        "subexercises",
        "subexerciseId",
        "ordinal",
        "label",
        "subexerciseMd",
        "ambiguity",
        "symbolClasses",
    }
)

#: Die Felder der **Aufgabenliste** (`GET /api/exercise-list`, Auftrag 37) — abschliessend.
#:
#: Eine eigene Menge und nicht in `ERLAUBTE_FELDER` hinein: Jene ist die Form der
#: Aufgabenansicht, und `test_die_aufgabenansicht_ist_abgeschlossen` haelt sie
#: als Gleichheit fest. Zwei Antwortformen, zwei Mengen.
#:
#: **Ausdruecklich ohne `symbolClasses`** (Auftrag 37 §2.1): Sie wachsen, wenn
#: Modul B oder C schreibt — die benannte Ausnahme B-4 aus `ABGELEITETE_SIGNALE`
#: unten. Sie bleibt an der Aufgabenansicht und breitet sich nicht ueber die
#: neue Route aus; `test_die_aufgabenliste_traegt_die_ausnahme_nicht` haelt das
#: namentlich fest.
LISTENFELDER = frozenset(
    {
        "contract",
        "exercises",
        "exerciseId",
        "sourceFile",
        "createdAt",
        "subexerciseCount",
    }
)

#: The fields of `GET /api/instance` (order 43 §5) — **exactly two**, and closed.
#:
#: Lino's decision of 2026-09-21: the learner sees which instance the browser is
#: talking to. `id` and `label`, and nothing else — a third field would be the
#: first step from "a name" to "a status page for the browser".
INSTANZFELDER = frozenset({"id", "label"})

#: The fields of `POST /api/subexercises/{subexerciseId}/prepare` (order 54 §2) —
#: **one**, and its type admits one value (`PrepareAccepted`). The answer is the
#: same bytes in every state; `tests/integration/test_prepare_route.py` holds it.
VORBEREITUNGSFELDER = frozenset({"contract"})

#: The fields of `GET /api/tutor/token` (order 54 §3) — "`{ token,
#: voiceIdleSeconds }` und nichts sonst". No agent id, no key, no expiry.
#:
#: **Since order 56b a third**, `voiceReplyWaitSeconds`: the longest the silence
#: limit of the voice mode rests while the learner waits for the tutor — a whole
#: number of seconds, the sum of two rows of the time ladder. The order names it
#: `voiceAnswerWaitSeconds`; under that name the two checks of `verdaechtige()`
#: below turned red, because its stem is one of `LOESUNGSNAMEN`. They were not
#: given an exception: the field was renamed (Lino's decision of 2026-10-05).
TOKENFELDER = frozenset({"token", "voiceIdleSeconds", "voiceReplyWaitSeconds"})

#: The fields of `GET /api/tutor/token?mode=text` (order 54c) — "`{ signedUrl,
#: voiceIdleSeconds }`". No agent id, no key, no expiry, and **no token**: a text
#: session gets an address, a voice session a token, and neither answer carries
#: the member of the other. Since order 56b the same third field as the token's.
SIGNED_URL_FIELDS = frozenset({"signedUrl", "voiceIdleSeconds", "voiceReplyWaitSeconds"})

#: The keys of `router_client.ANTWORTMODELLE` that name a **variant** of a route —
#: the same route asked in a way that changes which model answers (order 54c).
#:
#: An equality, and one line long. A register in which variants pile up would be
#: a register of answers nobody decided on one by one; a second one changes this
#: set, and the change stands in the diff.
CLIENT_ROUTE_VARIANTS = frozenset({"/api/tutor/token?mode=text"})

#: The fields of `POST /api/tutor/tts` (order 54 §4) — the audio of a text the
#: browser itself sent, and its media type.
SPRACHFELDER = frozenset({"mediaType", "audio"})

#: The fields of `GET /api/symbol-catalog` (order 49 §5) — **every** field of the
#: answer and of every model it is built from, in wire spelling, and closed.
#:
#: Written down on purpose and not read off the model: this set is the decision
#: about what a browser may receive of the catalog, and a field added to
#: `app/contracts/common.py` has to be added here by somebody who meant it.
#: The keys of a text by language (`de`, `en`), of the roles of a speech pattern
#: and of its values are **data**, not fields, and are not in it.
#:
#: Read them as four groups: the answer itself, a class, a symbol with its
#: cards, and the six forms with the speech.
CATALOG_FIELDS = frozenset(
    {
        # the answer
        "contract",
        "revision",
        "fallbackLocale",
        "stageRule",
        "stageOrder",
        "baseSymbols",
        "classes",
        "symbols",
        "writingOrder",
        # a class
        "id",
        "kind",
        "parentId",
        "label",
        "description",
        # a symbol
        "latex",
        "unicode",
        "insert",
        "stageClassId",
        "classIds",
        "explanationKind",
        "explanations",
        # its place in the writing order
        "rank",
        "symbolId",
        "priorityTopic",
        "notationClass",
        # a card in one language
        "markdown",
        "content",
        "speech",
        # the typed content: what every form has
        "summary",
        "exampleLatex",
        "notes",
        "text",
        # … and the six forms
        "operator",
        "inputs",
        "operation",
        "output",
        "relation",
        "leftRole",
        "rightRole",
        "claim",
        "truthCondition",
        "structure",
        "layout",
        "parts",
        "slot",
        "marker",
        "role",
        "composition",
        "modifier",
        "position",
        "base",
        "effect",
        "namedSymbol",
        "identity",
        "meaningRule",
        "contexts",
        "context",
        "meaning",
        "greekLetter",
        "alphabetPosition",
        "lowercaseGlyph",
        "uppercaseGlyph",
        "heading",
        "canonicalNotations",
        "notationLatex",
        "noCanonicalUse",
        # the speech
        "mode",
        "primary",
        "alternatives",
        "roles",
        "readings",
        "when",
        "examples",
        "spoken",
        "values",
        "readingIndex",
    }
)

#: Alle Felder, die der **Client-Router** ausliefert — Ansicht, Liste und Instanz,
#: and since order 54 the three answers of the client flow. The Markdown entry
#: answers with the view of an upload and brings no field of its own. **Since
#: order 49 the symbol catalog as well.**
CLIENT_ROUTER_FELDER = (
    ERLAUBTE_FELDER
    | LISTENFELDER
    | INSTANZFELDER
    | VORBEREITUNGSFELDER
    | TOKENFELDER
    | SIGNED_URL_FIELDS
    | SPRACHFELDER
    | CATALOG_FIELDS
)

#: Jedes Feld, das eine **Nicht-Agent-Route** der gebauten App jemals ausliefert.
#:
#: `CLIENT_ROUTER_FELDER` oben ist der enge Vertrag des Client-Routers. Diese
#: Menge ist die weite: Sie deckt zusaetzlich `/health/live` und `/health/ready`,
#: also alles, was ohne Agent-Secret und mit CORS-Freigabe erreichbar ist.
#:
#: Sie ist als Gleichheit geprueft und wird deshalb bei jeder neuen Antwortform
#: rot — das ist der Zweck (Auftrag 29a §4). **Mit Auftrag 37 ist sie genau
#: einmal rot geworden**: `exercises` und `subexerciseCount` kamen mit der
#: Aufgabenliste dazu.
ALLE_CLIENT_REALM_FELDER = CLIENT_ROUTER_FELDER | frozenset(
    {
        # /health/live und /health/ready
        "status",
        "version",
        "environment",
        "modules",
        "agentRealm",
        "oracleBranch",
        # Since order 43: `off` / `configured` / `generated` — an enumeration,
        # never a value — and the instance name (`id`, `label` are already in
        # `INSTANZFELDER`; `/health/ready` embeds the same model).
        "adminRealm",
        "instance",
        "reasons",
        # ModuleState, das Untermodell von `modules`
        "ready",
        "engine",
        "mock",
    }
)

#: Felder des Client-Realms, die eine **Ableitung** ueber Loesungen zulassen.
#:
#: `Feldname (Wire-Schreibweise) -> was es verraet und warum es bleibt`.
#: Ausdruecklich **kein** Loesungsinhalt: Was hier steht, traegt keine
#: Mathematik, laesst aber einen Schluss darauf zu, dass geschrieben wurde.
#:
#: Die Herleitung steht im Modulkopf. Hier steht die Schranke: Die Liste bleibt
#: **eine Zeile lang**. Eine wachsende Ausnahmeliste ist die naechste
#: Verkleidung desselben Fehlers — und Invariante S ist nicht die Stelle, an der
#: dieses Projekt Ausnahmen sammelt.
ABGELEITETE_SIGNALE: dict[str, str] = {
    "symbolClasses": (
        "Waechst, wenn Modul B oder C eine Klasse ergaenzt, die die Palette noch "
        "nicht hatte (solver/service.py, rueckfrage/service.py). Zwei Lesungen "
        "verraten damit, DASS eine Loesung entstand — nie, was darin steht. "
        "Zulaessig, weil die Palette nach FEATURE-MATH-SYMBOLS.md §4 dem "
        "Loesungsweg folgt: Sie ist da, damit der Lernende die Zeichen hat, die "
        "er zum Schreiben braucht. Entschieden in ABNAHME-30-2026-09-08.md §4."
    ),
}

#: Wortstämme, an denen ein Feld mit Lösungsbezug erkennbar wäre.
#:
#: Breiter als „solution": auch das **Abgeleitete** (`solCounter`, `hasSolution`,
#: `solvedAt`) und die Bestandteile einer Lösung (`finalAnswer`, `verification`,
#: `tutorBriefing`). Invariante S kennt keine kleine Menge Lösungsinhalt: Aus
#: „diese Teilaufgabe hat drei Fassungen" liest man zwar keine Mathematik, aber
#: es ist eine Aussage über Lösungen, und der Browser bekommt sie nicht.
LOESUNGSNAMEN = (
    "solution",
    "solved",
    "solcounter",
    "loesung",
    "finalanswer",
    "answer",
    "verification",
    "tutorbriefing",
    "briefing",
    "steps",
    "derivation",
    "hint",
    "result",
)


def felder_von(modell: type[BaseModel], gesehen: set[str] | None = None) -> set[str]:
    """Alle Feldnamen eines Modells und seiner Untermodelle, in Wire-Schreibweise.

    Rekursiv ueber `model_json_schema()` und nicht ueber `model_fields`: Das
    Schema traegt die **Aliase**, also die Namen, die wirklich auf der Leitung
    stehen — und genau die sind es, die ein Client sieht.
    """
    schema = modell.model_json_schema(by_alias=True)
    namen: set[str] = set()
    offen: list[Any] = [schema]
    definitionen = schema.get("$defs", {})
    while offen:
        knoten = offen.pop()
        if isinstance(knoten, dict):
            for feldname, feldschema in (knoten.get("properties") or {}).items():
                namen.add(feldname)
                offen.append(feldschema)
            for schluessel, wert in knoten.items():
                if schluessel == "properties":
                    continue
                if schluessel == "$ref":
                    offen.append(definitionen.get(str(wert).rsplit("/", 1)[-1], {}))
                else:
                    offen.append(wert)
        elif isinstance(knoten, list):
            offen.extend(knoten)
    return namen


def verdaechtige(namen: set[str]) -> set[str]:
    """Feldnamen, die nach Loesungsinhalt klingen — Gross-/Kleinschreibung egal."""
    return {
        name
        for name in namen
        if any(stamm in re.sub(r"[^a-z]", "", name.lower()) for stamm in LOESUNGSNAMEN)
    }


#: Untergrenze der Nicht-Agent-Routenmenge.
#:
#: Fuenf ist der heutige Bestand: `/health/live`, `/health/ready`,
#: `POST /api/exercises`, `GET /api/exercises/{exerciseId}` und seit Auftrag 37
#: `GET /api/exercise-list`. Ohne die Schranke waere jede Zusicherung darunter
#: still gruen, sobald der Routenabstieg nichts mehr findet (`tests/routen.py`).
#:
#: **Six since order 43** — `GET /api/instance`. The ten routes of the admin
#: realm are **not** in this set (`tests/routen.client_realm_routen`): they show
#: solutions on purpose and are reachable from neither other realm, which
#: `tests/integration/test_admin_realm.py` proves instead of assuming.
#:
#: **Ten since order 54** — the four routes of the client flow.
#:
#: **Eleven since order 49** — `GET /api/symbol-catalog`.
MINDESTENS_CLIENT_ROUTEN = 11


def antwortmodell_von(eintrag: Routeneintrag) -> type[BaseModel]:
    """Das Antwortmodell einer Route — **oder ein Fehlschlag**.

    Zwei Wege, weil der Host zwei Bauformen benutzt (Modulkopf). Ein dritter
    ergaebe eine Route, deren Antwortform niemand prueft — deshalb ist „kein
    Modell gefunden" hier ein `AssertionError` und kein `None`. Ein `None`
    liesse die Pruefung ueber genau die Route hinweggehen, die neu ist.
    """
    if eintrag.antwortmodell is not None:
        return eintrag.antwortmodell  # type: ignore[no-any-return]
    modul = importlib.import_module(eintrag.modul)
    zuordnung = getattr(modul, "ANTWORTMODELLE", None)
    if isinstance(zuordnung, dict) and eintrag.pfad in zuordnung:
        return zuordnung[eintrag.pfad]  # type: ignore[no-any-return]
    raise AssertionError(
        f"Zu {eintrag.methoden} {eintrag.pfad} ({eintrag.ort}) laesst sich kein "
        f"Antwortmodell finden. Invariante S wird ueber die Antwortmodelle "
        f"geprueft — eine Route ohne eines ist eine Route, deren Felder niemand "
        f"ansieht. Entweder `response_model=` an die Route, oder einen Eintrag in "
        f"`ANTWORTMODELLE` von {eintrag.modul}."
    )


def modelle_des_client_realms(app: Any) -> dict[str, type[BaseModel]]:
    """Jede Nicht-Agent-Route der gebauten App mit ihrem Antwortmodell.

    **Aus der App und nicht aus einer Liste** (Auftrag 29a §4): Die Frage ist,
    ob *irgendein* Modell des Client-Realms Loesungsinhalt traegt — und die
    beantwortet nur eine Menge, die mit dem Realm mitwaechst.
    """
    modelle: dict[str, type[BaseModel]] = {}
    for eintrag in client_realm_routen(app, mindestens=MINDESTENS_CLIENT_ROUTEN):
        methoden = "/".join(eintrag.methoden)
        modelle[f"{methoden} {eintrag.pfad}"] = antwortmodell_von(eintrag)
        # Since order 54c a route may answer with a second model, chosen by a
        # query parameter. It is a model a browser receives like the first.
        for key, modell in answer_variants(eintrag).items():
            modelle[f"{methoden} {key}"] = modell
    return modelle


class TestDieGrundmengeTraegt:
    """Ohne diese Zeilen liefe die Namenspruefung ueber eine leere Wortstammliste.

    `verdaechtige()` ist eine Abwesenheitspruefung: Mit leerem `LOESUNGSNAMEN`
    findet sie nichts und `test_kein_feld_klingt_nach_loesung` bliebe gruen,
    auch wenn `solutionMarkdown` im Modell staende. Die Gleichheitspruefung
    ueber `ERLAUBTE_FELDER` faenge es weiterhin — aber sie ist die zweite
    Verteidigungslinie, nicht diese.
    """

    def test_es_gibt_genau_dreizehn_wortstaemme(self) -> None:
        assert len(LOESUNGSNAMEN) == 13

    def test_die_wortstaemme_finden_etwas_das_es_gibt(self) -> None:
        """Die Gegenprobe zur Suche selbst — sonst bewiese sie nur sich."""
        assert verdaechtige({"solutionMarkdown", "harmlos"}) == {"solutionMarkdown"}


class TestDieAusnahmeBleibtEine:
    """Die Schranke gegen `ABGELEITETE_SIGNALE` (Auftrag 30a §6).

    Eine benannte Ausnahme ist nur dann besser als ein blinder Fleck, wenn das
    Benennen etwas **kostet**. Diese Klasse ist der Preis: Wer eine zweite
    eintraegt, aendert eine Zahl, und die Aenderung steht im Diff.
    """

    def test_es_gibt_genau_eine_abgeleitete_ausnahme(self) -> None:
        """Gleichheit und nicht `<=`: Auch das Verschwinden soll auffallen.

        Waere die Kette eines Tages entkoppelt, gehoert die Zeile weg — und
        nicht als toter Eintrag stehengelassen, der die naechste Ausnahme deckt.
        """
        assert len(ABGELEITETE_SIGNALE) == 1, sorted(ABGELEITETE_SIGNALE)

    @pytest.mark.parametrize("feld", sorted(ABGELEITETE_SIGNALE))
    def test_jede_ausnahme_zeigt_auf_ein_feld_das_es_gibt(self, feld: str) -> None:
        """Ein Eintrag auf ein Feld, das niemand mehr ausliefert, ist eine tote Zeile.

        Dieselbe Pruefung, die `geschuetzte_pfade()` an `AGENT_REALM_AUSNAHMEN`
        haelt: Eine Ausnahme, die ins Leere zeigt, deckt beim naechsten
        Umbenennen etwas anderes.
        """
        assert feld in ALLE_CLIENT_REALM_FELDER

    @pytest.mark.parametrize("feld", sorted(ABGELEITETE_SIGNALE))
    def test_jede_ausnahme_traegt_einen_grund(self, feld: str) -> None:
        """Leerraum ist kein Grund — sonst waere die Liste eine Liste von Namen."""
        assert ABGELEITETE_SIGNALE[feld].strip()

    def test_die_ausnahme_ist_der_namenspruefung_nicht_verdaechtig(self) -> None:
        """**Warum es sie ueberhaupt braucht.**

        Die Zeile darunter ist die Aussage der ganzen Ausnahme: Die
        Namenspruefung sieht `symbolClasses` nicht, und die Feldmengengleichheit
        auch nicht, weil das Feld schon da war. Wuerde eine der beiden es
        finden, waere die Ausnahme ueberfluessig — und dieser Test rot.
        """
        assert verdaechtige(set(ABGELEITETE_SIGNALE)) == set()


class TestDieZuordnungIstVollstaendig:
    """Die Pruefung waechst mit dem Realm — oder sie ist rot."""

    def test_jede_route_des_client_realms_hat_ein_antwortmodell(self) -> None:
        """Eine neue Client-Route ohne Eintrag faellt hier auf.

        Ohne diese Bedingung liesse sich der ganze Nachweis unterlaufen, indem
        jemand eine Route hinzufuegt und die Zuordnung nicht anfasst: Sein
        Modell wuerde nie geprueft.
        """
        pfade = {str(getattr(route, "path", "")) for route in client_router.routes}

        # Since order 54c a key may be a variant of a route (`<path>?<query>`).
        # The equality is still one of **routes**: every route has an entry, and
        # no key — plain or variant — names a route this router does not have.
        assert pfade == {route_of(key) for key in ANTWORTMODELLE}
        assert pfade <= set(ANTWORTMODELLE), "a route with a variant and no plain entry"

    def test_the_variants_of_the_register_are_exactly_these(self) -> None:
        """Order 54c: one route answers with one of two closed models.

        A variant is a register key with a query. Each is entered here by name;
        each belongs to a route that also has its plain entry; and the model of
        a variant is not the model of its route — a variant that answered with
        the same model would be a line that says nothing.
        """
        variants = {key for key in ANTWORTMODELLE if route_of(key) != key}

        assert len(CLIENT_ROUTE_VARIANTS) == 1
        assert variants == CLIENT_ROUTE_VARIANTS
        for key in sorted(CLIENT_ROUTE_VARIANTS):
            assert route_of(key) in ANTWORTMODELLE, key
            assert ANTWORTMODELLE[key] is not ANTWORTMODELLE[route_of(key)], key

    def test_the_walk_over_the_built_app_meets_every_variant(self, app: Any) -> None:
        """The proofs below walk the routes of the app, not the register. This
        line holds that the walk reaches the variants — otherwise the second
        model of a route would be checked by the register's own test alone.
        """
        met = {name.split(" ", 1)[1] for name in modelle_des_client_realms(app)}

        assert met >= CLIENT_ROUTE_VARIANTS

    def test_es_gibt_ueberhaupt_modelle_zu_pruefen(self) -> None:
        """Geleert waere jede Pruefung darunter gruen ueber einer leeren Menge."""
        assert len(ANTWORTMODELLE) >= 4

    def test_keine_admin_route_zaehlt_zum_client_realm(self, app: Any) -> None:
        """**The exemption of order 43, held from both sides.**

        `client_realm_routen()` leaves the admin realm out. That must take out
        exactly the admin router's routes — not fewer (a console route would be
        checked for solution fields and fail for the wrong reason) and not more
        (a route that merely *looks* like the console would escape Invariante S).
        """
        from app.admin.router import admin_paths
        from tests.routen import admin_routen

        im_client_realm = {
            eintrag.pfad
            for eintrag in client_realm_routen(app, mindestens=MINDESTENS_CLIENT_ROUTEN)
        }
        im_admin_realm = {eintrag.pfad for eintrag in admin_routen(app, mindestens=10)}

        assert im_admin_realm == admin_paths()
        assert not im_client_realm & im_admin_realm
        assert not [pfad for pfad in im_client_realm if pfad.startswith("/admin")]

    def test_eine_route_die_nur_wie_die_konsole_aussieht_bleibt_im_client_realm(
        self, app: Any
    ) -> None:
        """Counter-probe: membership is the **module**, not the `/admin` prefix.

        A route under `/admin/...` that is served from another file is *not*
        taken out — it stays in the set Invariante S is checked over, and a
        solution field in its answer is found like in any other client route.
        """
        from tests.routen import admin_routen

        class LooksLikeTheConsole(OracleModel):
            solution_md: str | None = None

        async def handler() -> LooksLikeTheConsole:  # pragma: no cover - never called
            return LooksLikeTheConsole()

        handler.__module__ = "app.oracle.router_client"
        pfad = "/admin/looks-like-the-console"
        app.add_api_route(pfad, handler, methods=["GET"], response_model=LooksLikeTheConsole)

        assert pfad not in {eintrag.pfad for eintrag in admin_routen(app, mindestens=10)}
        modelle = modelle_des_client_realms(app)
        assert f"GET {pfad}" in modelle
        assert verdaechtige(felder_von(modelle[f"GET {pfad}"])) == {"solutionMd"}


class TestKeinRouterDesClientRealmsTraegtLoesungsinhalt:
    """**Die Pruefung, die alle Router deckt** (Auftrag 29a §4, Befund B-2).

    Die Klasse darunter prueft `router_client` — den Router, dessen Vertrag eng
    und dessen Feldmenge abgeschlossen ist. Diese hier stellt die andere Frage:
    Traegt **irgendeine** Route, die nicht hinter dem Agent-Secret liegt,
    Loesungsinhalt? Sie laeuft ueber die gebaute App, nicht ueber eine Liste, und
    schliesst damit `/health/*` und jeden kuenftigen Router mit ein.
    """

    def test_es_gibt_ueberhaupt_routen_zu_pruefen(self, app: Any) -> None:
        """Die Untergrenze. Sonst waere alles darunter ueber der leeren Menge gruen."""
        assert len(modelle_des_client_realms(app)) >= MINDESTENS_CLIENT_ROUTEN

    def test_jede_nicht_agent_route_hat_ein_pruefbares_antwortmodell(
        self, app: Any
    ) -> None:
        """Vollstaendigkeit — eine Route ohne Modell entkaeme jeder Feldpruefung.

        `antwortmodell_von()` wirft, wenn es keines findet; diese Zeile macht das
        zu einer eigenen, benannten Zusicherung statt zu einem Nebeneffekt der
        Zeile darunter.
        """
        for name, modell in modelle_des_client_realms(app).items():
            assert modell is not None, name

    def test_kein_modell_eines_client_realm_routers_klingt_nach_loesung(
        self, app: Any
    ) -> None:
        """**Die Zeile, um die es geht.**

        Der Review zu 29 hat `/health/solution` mit `{"solutionMd": …}` gebaut,
        und die damalige Fassung dieser Datei sah es nicht: Sie las nur
        `router_client.ANTWORTMODELLE`. Vier Tests wurden rot — alle vier, weil
        eine Route dazugekommen war, keiner, weil sie eine Loesung trug.
        """
        for name, modell in modelle_des_client_realms(app).items():
            assert verdaechtige(felder_von(modell)) == set(), name

    def test_die_feldmenge_aller_client_realm_antworten_ist_abgeschlossen(
        self, app: Any
    ) -> None:
        """Die zweite Verteidigungslinie: auch ein Feld, das **nicht** nach
        Loesung klingt, faellt auf.

        Gleichheit und nicht Teilmenge, aus demselben Grund wie in
        `tests/contract/test_kein_transkript_ueber_http.py`: Jedes neue Feld
        zwingt zu einer Entscheidung, statt sich lautlos in eine Antwort zu
        legen, die ein Browser lesen darf.
        """
        gesamt: set[str] = set()
        for modell in modelle_des_client_realms(app).values():
            gesamt |= felder_von(modell)

        assert gesamt == ALLE_CLIENT_REALM_FELDER

    def test_die_gegenprobe_ausserhalb_von_router_client(self, app: Any) -> None:
        """§4: ein Loesungsfeld in einem Modell **ausserhalb** von `router_client`.

        Als Test und nicht als Handgriff im Bericht — und ausdruecklich an einem
        Modell aus `app/core/health.py`, also genau dort, wo der frühere Nachweis
        blind war. Die Manipulation bleibt lokal: eine Unterklasse, kein Eingriff
        in den Router.
        """

        class ReadyMitLeck(ReadyResponse):
            #: Das Feld, das es in keiner Nicht-Agent-Antwort geben darf.
            solution_md: str | None = None

        assert verdaechtige(felder_von(ReadyMitLeck)) == {"solutionMd"}
        assert felder_von(ReadyMitLeck) - ALLE_CLIENT_REALM_FELDER == {"solutionMd"}

    def test_die_heutigen_health_felder_loesen_die_pruefung_nicht_aus(self) -> None:
        """Gegenrichtung: Ohne sie bewiese die Pruefung nur, dass sie alles frisst."""
        assert verdaechtige(felder_von(ReadyResponse)) == set()
        assert verdaechtige(felder_von(LiveResponse)) == set()


class TestDieAntwortmodelleTragenGenauDieseFelder:
    def test_kein_eingetragenes_modell_klingt_nach_loesung(self) -> None:
        """**Ueber die Zuordnung**, nicht ueber zwei genannte Klassen.

        Das ist die Zeile, die mit dem Realm mitwaechst: Jedes Modell, das eine
        Client-Route jemals beantwortet, laeuft hier durch.
        """
        for pfad, modell in ANTWORTMODELLE.items():
            assert verdaechtige(felder_von(modell)) == set(), pfad

    def test_die_felder_aller_client_antworten_sind_abgeschlossen(self) -> None:
        """Gleichheit, keine Teilmenge: Ein neues Feld faellt hier auf."""
        gesamt: set[str] = set()
        for modell in ANTWORTMODELLE.values():
            gesamt |= felder_von(modell)

        assert gesamt == CLIENT_ROUTER_FELDER

    def test_die_instanzantwort_traegt_genau_zwei_felder(self) -> None:
        """Order 43 §5: `id` and `label`, **and nothing else**.

        Held at the model and at the register: the route answers with
        `InstanceView`, and `InstanceView` has these two fields and forbids a
        third one.
        """
        from app.oracle.router_client import INSTANCE_PATH

        assert ANTWORTMODELLE[INSTANCE_PATH] is InstanceView
        assert felder_von(InstanceView) == INSTANZFELDER
        assert verdaechtige(felder_von(InstanceView)) == set()
        with pytest.raises(ValueError, match="solutionCount"):
            InstanceView.model_validate({"id": "local", "label": "x", "solutionCount": 3})

    def test_the_answers_of_the_client_flow_are_registered_and_closed(self) -> None:
        """Order 54: each of the four routes answers with the model it names — and
        each model has exactly the fields its route promises and forbids a third.
        """
        from app.contracts.common import PrepareAccepted, TutorSpeech, TutorToken
        from app.oracle.router_client import (
            MARKDOWN_EXERCISE_PATH,
            PREPARE_PATH,
            TUTOR_TOKEN_PATH,
            TUTOR_TTS_PATH,
        )

        assert ANTWORTMODELLE[MARKDOWN_EXERCISE_PATH] is AufgabeAnsicht
        assert ANTWORTMODELLE[PREPARE_PATH] is PrepareAccepted
        assert ANTWORTMODELLE[TUTOR_TOKEN_PATH] is TutorToken
        assert ANTWORTMODELLE[TUTOR_TTS_PATH] is TutorSpeech
        assert felder_von(PrepareAccepted) == VORBEREITUNGSFELDER
        assert felder_von(TutorToken) == TOKENFELDER
        assert felder_von(TutorSpeech) == SPRACHFELDER
        # Since order 56b the token has a third required field. Each refusal
        # below is asked on an answer that is **complete** apart from the one
        # thing it refuses: with a field missing, pydantic's message would quote
        # the whole input, and `match` would find the name it looks for in any
        # case — a check that could no longer fail.
        limits = {"voiceIdleSeconds": 10, "voiceReplyWaitSeconds": 255}
        assert TutorToken.model_validate({"token": "t", **limits}).token == "t"
        with pytest.raises(ValidationError, match="agentId") as refused:
            TutorToken.model_validate({"token": "t", **limits, "agentId": "a"})
        assert refused.value.error_count() == 1
        with pytest.raises(ValueError, match="hasSolution"):
            PrepareAccepted.model_validate({"hasSolution": True})

    def test_the_two_answers_of_the_token_route_are_registered_and_closed(self) -> None:
        """Order 54c: "Zwei geschlossene Antwortmodelle in `ANTWORTMODELLE`."

        The route asked plainly answers with the token, as it did; asked for a
        text session with the signed URL. Each model has exactly its fields —
        two until order 56b, three since —, forbids one more — an agent id above
        all — and takes nothing of the other: a token is no signed URL, and the
        signed URL is an address.
        """
        from app.contracts.common import TutorSignedUrl, TutorToken
        from app.oracle.router_client import TUTOR_TOKEN_PATH, TUTOR_TOKEN_TEXT_KEY

        assert TUTOR_TOKEN_TEXT_KEY == "/api/tutor/token?mode=text"
        assert ANTWORTMODELLE[TUTOR_TOKEN_PATH] is TutorToken
        assert ANTWORTMODELLE[TUTOR_TOKEN_TEXT_KEY] is TutorSignedUrl
        assert felder_von(TutorSignedUrl) == SIGNED_URL_FIELDS
        assert felder_von(TutorToken) == TOKENFELDER
        assert verdaechtige(felder_von(TutorSignedUrl)) == set()

        address = "wss://api.elevenlabs.io/v1/convai/conversation?agent_id=a&conversation_signature=s"
        # Complete apart from the one thing each line refuses — see the test
        # above for why (order 56b): exactly one finding per refusal.
        limits = {"voiceIdleSeconds": 10, "voiceReplyWaitSeconds": 255}
        assert TutorSignedUrl.model_validate(
            {"signedUrl": address, **limits}
        ).signed_url == address
        findings: list[int] = []
        with pytest.raises(ValidationError, match="agentId") as refused:
            TutorSignedUrl.model_validate({"signedUrl": address, **limits, "agentId": "a"})
        findings.append(refused.value.error_count())
        with pytest.raises(ValidationError, match="token") as refused:
            TutorSignedUrl.model_validate({"signedUrl": address, **limits, "token": "t"})
        findings.append(refused.value.error_count())
        with pytest.raises(ValidationError, match="signedUrl") as refused:
            TutorToken.model_validate({"token": "t", **limits, "signedUrl": address})
        findings.append(refused.value.error_count())
        with pytest.raises(ValidationError, match="signedUrl") as refused:
            TutorSignedUrl.model_validate({"signedUrl": "FAKE-CONVERSATION-TOKEN", **limits})
        findings.append(refused.value.error_count())
        assert findings == [1, 1, 1, 1]

    def test_the_symbol_catalog_is_registered_and_closed(self) -> None:
        """Order 49 §5: "Ein geschlossenes Antwortmodell in `ANTWORTMODELLE`."

        Closed at **every** level: a member the model does not declare is
        refused in the answer itself, in a class, in a symbol, in a card and in a
        typed block — a solution field could not ride along three levels down.
        """
        from app.contracts.common import (
            CatalogClass,
            CatalogSymbol,
            ExplanationContent,
            OperatorBlock,
            SymbolCatalog,
            SymbolExplanation,
        )
        from app.oracle.router_client import SYMBOL_CATALOG_PATH

        assert ANTWORTMODELLE[SYMBOL_CATALOG_PATH] is SymbolCatalog
        assert len(CATALOG_FIELDS) == 76
        assert felder_von(SymbolCatalog) == CATALOG_FIELDS
        assert verdaechtige(felder_von(SymbolCatalog)) == set()

        operator = {"inputs": "a", "operation": "b", "output": "c"}
        content = {"summary": "s", "exampleLatex": "x", "operator": operator, "notes": []}
        card = {"markdown": "m", "content": content, "speech": None}
        symbol = {
            "id": "plus",
            "latex": "+",
            "unicode": "+",
            "insert": None,
            "label": {"en": "Plus sign"},
            "stageClassId": "stage",
            "classIds": ["topic"],
            "explanationKind": "operator",
            "explanations": {"en": card},
        }
        klass = {"id": "topic", "kind": "topic", "parentId": "top", "label": {}, "description": {}}
        answer = {
            "revision": "r",
            "fallbackLocale": "en",
            "stageRule": "cumulative",
            "stageOrder": ["stage"],
            "baseSymbols": ["plus"],
            "classes": [klass],
            "symbols": [symbol],
            "writingOrder": [],
        }
        SymbolCatalog.model_validate(answer)
        levels: list[tuple[type[BaseModel], dict[str, Any]]] = [
            (SymbolCatalog, answer),
            (CatalogClass, klass),
            (CatalogSymbol, symbol),
            (SymbolExplanation, card),
            (ExplanationContent, content),
            (OperatorBlock, operator),
        ]
        assert len(levels) == 6
        for model, valid in levels:
            model.model_validate(valid)
            with pytest.raises(ValueError, match="solutionMd"):
                model.model_validate({**valid, "solutionMd": "x = 3"})

    def test_the_prepare_answer_has_exactly_one_possible_value(self) -> None:
        """"Die Antwort ist bytegleich" (order 54 §2) — held at the **model**, too:
        its one field admits one value, so no state of the host fits into it.
        """
        from app.contracts.common import PREPARE_CONTRACT, PrepareAccepted

        assert PrepareAccepted().model_dump(by_alias=True) == {"contract": PREPARE_CONTRACT}
        with pytest.raises(ValueError, match="contract"):
            PrepareAccepted.model_validate({"contract": "ai-math-tutor-prepare@v1-stored"})

    def test_die_aufgabenliste_ist_abgeschlossen(self) -> None:
        """Dieselbe Aussage am Modell der Liste (Auftrag 37 §2.2)."""
        assert felder_von(AufgabenListe) == LISTENFELDER
        assert verdaechtige(felder_von(AufgabenListe)) == set()

    def test_die_aufgabenliste_traegt_die_ausnahme_nicht(self) -> None:
        """**Die Ausnahme B-4 breitet sich nicht aus** (Auftrag 37 §2.1).

        Namentlich, weil es die eine Feldnennung ist, die die Namenspruefung
        konstruktionsbedingt nicht sieht (`TestDieAusnahmeBleibtEine`): Fuer sie
        klingt `symbolClasses` harmlos. Stuende das Feld in der Liste, waere
        die Gleichheit darueber rot — und diese Zeile sagt, warum.
        """
        namen = felder_von(AufgabenListe)

        assert not set(ABGELEITETE_SIGNALE) & namen
        assert "solCounter" not in namen

    def test_die_aufgabenansicht_ist_abgeschlossen(self) -> None:
        """Dieselbe Aussage am namentlich genannten Modell.

        Sie steht neben der Pruefung ueber die Zuordnung und nicht statt ihrer:
        Wuerde jemand die Zuordnung leeren, faenge `test_es_gibt_ueberhaupt…`
        das ab — und diese Zeile hier haelt die Feldmenge des Modells fest, das
        heute beide Routen beantwortet.
        """
        assert felder_von(AufgabeAnsicht) == ERLAUBTE_FELDER

    def test_die_teilaufgabenansicht_ist_darin_enthalten(self) -> None:
        """Sie ist das Untermodell — geprueft wird sie trotzdem einzeln.

        Sonst haenge ihre Zusicherung daran, dass die Aufgabenansicht sie
        wirklich einbindet; ein umgebautes Antwortmodell koennte sie
        stillschweigend aus der Pruefung nehmen.
        """
        assert felder_von(TeilaufgabeAnsicht) <= ERLAUBTE_FELDER
        assert "subexerciseMd" in felder_von(TeilaufgabeAnsicht)

    def test_kein_feld_klingt_nach_loesung(self) -> None:
        assert verdaechtige(felder_von(AufgabeAnsicht)) == set()

    def test_der_solcounter_ist_ausdruecklich_nicht_dabei(self) -> None:
        """Er steht in `subexercises` und ist eine Aussage ueber Loesungen.

        Namentlich geprueft und nicht nur ueber die Liste: Er ist das Feld, das
        beim naechsten Umbau am ehesten „mitgenommen" wuerde, weil es aus
        derselben Zeile kommt wie alles andere.
        """
        namen = felder_von(AufgabeAnsicht)

        assert "solCounter" not in namen
        assert "sol_counter" not in namen

    def test_unbekannte_felder_werden_beim_bauen_abgewiesen(self) -> None:
        """`extra="forbid"`: Auch von Hand laesst sich nichts anhaengen."""
        with pytest.raises(ValueError, match="solutionMarkdown"):
            AufgabeAnsicht.model_validate(
                {
                    "contract": "ai-math-tutor-exercise@v1",
                    "exerciseId": "ex_1",
                    "sourceFile": "blatt.png",
                    "createdAt": "2026-09-06T10:00:00+00:00",
                    "subexercises": [],
                    "solutionMarkdown": "$x = 2$",
                }
            )


class TestDieGegenprobe:
    """§12.3: Wird ein Loesungsfeld eingebaut, muss dieselbe Pruefung rot werden.

    Als Test und nicht als einmal von Hand ausgefuehrte Manipulation: Eine
    Gegenprobe, die nur im Bericht steht, verfaellt mit dem naechsten Umbau.
    """

    def test_ein_zusaetzliches_feld_faellt_der_gleichheit_auf(self) -> None:
        class AufgabeAnsichtMitLeck(OracleModel):
            contract: str = "ai-math-tutor-exercise@v1"
            exercise_id: str
            source_file: str
            created_at: str
            subexercises: list[TeilaufgabeAnsicht] = Field(default_factory=list)
            #: Das Feld, das es nicht geben darf.
            solution_markdown: str | None = None

        assert felder_von(AufgabeAnsichtMitLeck) != ERLAUBTE_FELDER
        assert felder_von(AufgabeAnsichtMitLeck) - ERLAUBTE_FELDER == {"solutionMarkdown"}

    def test_ein_getarntes_feld_faellt_der_namenspruefung_auf(self) -> None:
        """Auch unter einem harmlosen Namen — solange er den Stamm traegt."""

        class AufgabeAnsichtMitTarnung(OracleModel):
            exercise_id: str
            #: Kein `solutionMarkdown`, aber dieselbe Aussage.
            has_solution: bool = False

        assert verdaechtige(felder_von(AufgabeAnsichtMitTarnung)) == {"hasSolution"}

    def test_ein_abgeleitetes_feld_faellt_ebenfalls_auf(self) -> None:
        """`solCounter` ist keine Loesung — aber eine Aussage ueber Loesungen."""

        class TeilaufgabeMitZaehler(OracleModel):
            subexercise_id: str
            sol_counter: int = 0

        assert verdaechtige(felder_von(TeilaufgabeMitZaehler)) == {"solCounter"}

    def test_die_namenspruefung_ist_nicht_blind_scharf(self) -> None:
        """Gegenrichtung: Die heutigen Felder loesen sie nicht aus.

        Ohne diese Zeile bewiese die Pruefung nur, dass sie alles frisst — und
        waere als Nachweis wertlos.
        """
        assert verdaechtige(ERLAUBTE_FELDER) == set()
