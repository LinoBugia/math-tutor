"""**Agent-Realm.** Die Routen, die der ElevenLabs-Server aufruft.

```text
GET  /get-solution/{subexerciseId}   Modul B   Loesung liefern (Regel Z)
POST /reconsult                      Modul C   Rueckfrage, mit Schreibrecht
GET  /symbol-classes                 Oracle    Klassenliste fuer den Oracle-Subagenten
POST /save-solution                  Oracle    Loesung des Oracle-Subagenten ablegen
```

The last two came with order W1-02: the oracle runs as a sub-agent on the agent
platform and hands its solution back through this host
(`app/oracle/save_solution.py`).

**Dies ist die einzige Stelle des Hosts, an der Loesungsinhalt die HTTP-Grenze
ueberschreitet.** Invariante S sagt: `solution_md` erreicht den Browser nie.
Diese Datei ist die Umsetzung — alles, was hier antwortet, ist fuer den
Server-zu-Server-Pfad bestimmt, nie fuer eine CORS-freigegebene Anfrage.

Die Pruefung haengt davor und nicht an den Handlern: Bearer-Secret im eigenen
Header, Vergleich in konstanter Zeit, kein CORS. `geschuetzte_pfade()` unten
leitet die Liste **aus diesem Router** ab — eine neue Route hier ist damit
geschuetzt und von CORS ausgenommen, ohne dass jemand daran denkt.

## Geschuetzt, es sei denn (Auftrag 29a §2)

> **Eine Route unter diesem Router ist geschuetzt — es sei denn, sie steht in
> `AGENT_REALM_AUSNAHMEN`.**

Das ist die Umkehr, die Host-Review 29 (B-1) verlangt hat. Bis dahin hing der
Schutz an einer *Bedingung*: geschuetzt, wenn der Pfad in ein Muster passte, das
`app/core/middleware.py` selbst uebersetzte. Wer eine Route in einer Form
anlegte, die diese Uebersetzung nicht abbildete — `{x:path}`, ein Parameter
mitten im Segment —, bekam eine Route **ohne Secret, mit CORS und mit Loesung**,
und rot wurden nur Listen-Gleichheiten.

Zwei Dinge tragen die Umkehr, und beide sind Bauform statt Absprache:

1. **Die Zugehoerigkeit ist die Datei.** Was hier steht, ist Agent-Realm. Nicht
   ein Praefix im Pfad, nicht eine Namenskonvention — beides waere wieder etwas,
   an das jemand denken muss. `/get-solution/{subexerciseId}` und `/reconsult`
   teilen kein Praefix — auch nicht `/api`, das die **Client**-Routen tragen.
   Schon ein Praefixvergleich waere hier falsch gewesen.
2. **Das Vergleichsverfahren ist Starlettes eigenes.** `Pfadmuster` uebersetzt
   seit 29a mit `starlette.routing.compile_path` — derselben Funktion, aus der
   Starlette den `path_regex` jeder Route baut. Ein Pfad, den Starlette hierher
   routet, trifft damit zwangslaeufig auch das Muster.

**Die bekannte Luecke, ausdruecklich benannt:** Eine Route, die *nicht* in dieser
Datei steht und trotzdem Loesungsinhalt fuehrte, faellt nicht unter diesen
Schutz. Dagegen steht die andere Haelfte — `tests/oracle/test_invariante_s_routen.py`
prueft **jede** Nicht-Agent-Route der gebauten App auf Loesungsfelder, und
`tests/contract/test_kein_transkript_ueber_http.py` haelt die Routenmenge als
Gleichheit fest. Wer eine dritte Tuer aufmachte, muesste beide zugleich
uebersehen.

## Warum die Teilaufgabenkennung im Pfad steht und nicht im Query-String

Weil sie die Ressource **ist**. `GET /get-solution/{subexerciseId}` benennt
genau eine Teilaufgabe, so wie `GET /api/exercises/{exerciseId}` genau ein Blatt
benennt; Redesign §9 schreibt die Route in dieser Form.

Der Preis war eine Stelle, die stimmen musste: Die Realm-Pruefung vergleicht
Pfade, und ein **Muster** ist kein Pfad. `/get-solution/sub_1` ist nicht die
Zeichenkette `/get-solution/{subexerciseId}`. Seit 29a ist das keine Stelle mehr,
die stimmen muss, sondern eine, die stimmt: Die Uebersetzung ist die von
Starlette. `tests/integration/test_realm_grenze.py` faehrt jede registrierte
Agent-Route ohne Secret an und verlangt 404 ohne CORS.

## Regel Z

`GET /get-solution/{subexerciseId}` antwortet **immer selbst und immer innerhalb
des Tool-Fensters**. Das heisst konkret HTTP **200 auch bei `pending`, `blocked`
und `failed`**: Der Statuscode beschreibt den Transport, nicht den fachlichen
Zustand. Ein 4xx/5xx gilt bei ElevenLabs als Tool-Fehler und nimmt den
Failure-Path, obwohl die Auskunft korrekt ist. Fuer echte Transportfehler — eine
unbekannte Kennung, eine kaputte Anfrage — bleibt der normale Fehlerumschlag.
"""

from __future__ import annotations

from fastapi import APIRouter, Path, Request, Response

from app.core.context import get_request_id
from app.core.errors import ErrorCode, HostError, error_responses
from app.core.logging import get_logger
from app.oracle.composition import get_oracle_module
from app.oracle.http import antwort
from app.oracle.read_solution import Loesungsantwort, Loesungsstand
from app.oracle.rueckfrage import Reconsultanfrage, Reconsultantwort
from app.oracle.save_solution import SaveSolutionRequest, SaveSolutionResponse, SymbolClassList

logger = get_logger("tih.oracle")

router = APIRouter(tags=["oracle-agent"])

#: Routen des Agent-Realms.
ORACLE_SOLUTION_PATH = "/get-solution/{subexerciseId}"
ORACLE_RECONSULT_PATH = "/reconsult"
#: Since order W1-02: the oracle sub-agent saves its solution, and reads the
#: class list it names the solution's classes from.
ORACLE_SAVE_SOLUTION_PATH = "/save-solution"
ORACLE_SYMBOL_CLASSES_PATH = "/symbol-classes"


class AgentRealmError(RuntimeError):
    """Die Ausnahmeliste des Agent-Realms passt nicht zu seinen Routen.

    Ein Startabbruch und keine Warnung — aus demselben Grund wie bei der
    Zeitstaffel: Ein Host, dessen Ausnahmeliste eine Route nennt, die es nicht
    gibt, laeuft mit einer Zusage, die niemand mehr nachpruefen kann. Und ein
    Eintrag ohne Grund ist keine Entscheidung, sondern eine Zeile.
    """


#: **Agent-Routen, die ohne Secret erreichbar sein sollen — mit Grund.**
#:
#: Heute leer, und das ist die Aussage. Sie ist die Umkehr aus Auftrag 29a §2
#: (Host-Review 29, B-1):
#:
#: > Eine Route unter diesem Router ist geschuetzt, **es sei denn**, sie steht
#: > hier.
#:
#: Vorher war es andersherum — geschuetzt, *wenn* der Pfad in ein Muster passte.
#: Der Unterschied zeigt sich erst, wenn jemand etwas Neues baut, und genau dann
#: soll er sich zeigen: Wer in Auftrag 30 `POST /reconsult` anlegt, bekommt den
#: Schutz, ohne daran zu denken. Wer ihn **nicht** will, traegt hier eine Zeile
#: ein und schreibt dazu, warum — eine Handlung, kein Nebeneffekt der
#: Schreibweise.
#:
#: **Die Liste bleibt kurz.** Eine, die waechst, ist die naechste Verkleidung
#: desselben Fehlers; `tests/integration/test_realm_grenze.py` haelt eine
#: Obergrenze dagegen. Und eine Ausnahme entzieht die Route dem Realm
#: **vollstaendig** — kein Secret heisst auch: CORS-Freigabe wie im
#: Client-Realm. Wer das nicht will, will keine Ausnahme.
#:
#: Die Ratengrenze bleibt davon unberuehrt: Sie haengt an *allen* Routen dieses
#: Routers, weil Last und Kosten nicht davon abhaengen, wer fragen darf
#: (`app/main.py`).
AGENT_REALM_AUSNAHMEN: dict[str, str] = {}


def alle_pfade() -> frozenset[str]:
    """Jede Routenschablone dieses Routers — Ausnahmen eingeschlossen.

    Sie ist die Grundmenge der **Ratengrenze**, nicht die des Schutzes.
    """
    return frozenset(str(getattr(route, "path", "")) for route in router.routes)


def geschuetzte_pfade() -> frozenset[str]:
    """Die Pfade, die das Shared Secret verlangen — **abgeleitet, nicht gepflegt**.

    Alle Routen dieses Routers minus der benannten Ausnahmen. Eine handgepflegte
    Liste waere die Stelle, an der die Trennung eines Tages stillschweigend
    zerfaellt.

    Geprueft wird dabei die Ausnahmeliste selbst, und beide Pruefungen brechen
    den Start ab:

    1. **Jede Ausnahme ist eine echte Route dieses Routers.** Ein Eintrag, der
       auf nichts zeigt, ist eine tote Zeile — und beim naechsten Umbenennen
       einer Route wird aus ihr stillschweigend eine Route ohne Ausnahme oder
       eine Ausnahme ohne Route.
    2. **Jede Ausnahme traegt einen Grund.** Ein leerer Grund ist die Form, in
       der eine Ausnahme zur Gewohnheit wird.
    """
    pfade = alle_pfade()
    ohne_grund = sorted(pfad for pfad, grund in AGENT_REALM_AUSNAHMEN.items() if not grund.strip())
    if ohne_grund:
        raise AgentRealmError(
            f"AGENT_REALM_AUSNAHMEN nennt Routen ohne Grund: {ohne_grund}. "
            f"Eine Ausnahme vom Agent-Realm ist eine Entscheidung und traegt sie."
        )
    unbekannt = sorted(set(AGENT_REALM_AUSNAHMEN) - pfade)
    if unbekannt:
        raise AgentRealmError(
            f"AGENT_REALM_AUSNAHMEN nennt Pfade, die dieser Router nicht hat: "
            f"{unbekannt}. Bekannt sind: {sorted(pfade)}."
        )
    return pfade - frozenset(AGENT_REALM_AUSNAHMEN)


@router.get(
    ORACLE_SOLUTION_PATH,
    summary="Liefert die Loesung. Erzeugt sie, wenn es keine gibt. Immer HTTP 200.",
    responses=error_responses(ErrorCode.VALIDATION_FAILED, ErrorCode.NOT_FOUND),
)
async def solution(
    request: Request,
    # `subexerciseId` und nicht `subexercise_id`: Auf der Leitung steht
    # camelCase, dieselbe Regel wie in jedem Vertragsmodell des Projekts. Der
    # Redesigntext schreibt den Pfad in Prosa mit Unterstrich; der Wire-Name
    # folgt der Konvention, nach der auch `{exerciseId}` benannt ist.
    subexercise_id: str = Path(alias="subexerciseId", min_length=1, max_length=200),
) -> Response:
    """Modul B, Abholung durch das Webhook-Tool `get_solution`.

    ## The net under it — since order 54c

    > Und `get_solution` antwortet ElevenLabs nie mit 500.
    >
    > — order 54c, "Die eine Zusicherung", quoted, not translated

    Until 54c rule Z held for everything a **run** can do — module B catches
    whatever happens inside its background task and answers `failed`. It did not
    hold for the few lines around the run: composing the module, reading the
    subexercise, reading the stored solution, building the answer. An exception
    there left this function, became `500 internal_error`, and uvicorn printed
    its traceback. Three ways were driven with a real process over the outer
    port (report 54c §5): a stored `solution_md` or `ambiguity` longer than the
    answer allows, and a `symbol_classes` column that is not JSON. On the first
    two, pydantic's message in that traceback quotes the beginning and the end
    of the stored text — **solution content in the terminal**.

    Now every failure of that kind is answered with the state the contract
    already has for it: `failed` — "kein Ergebnis, kein Warten", HTTP 200. For
    ElevenLabs a 5xx is a tool error and takes the failure path although the
    host knew what to say.

    **What stays an error envelope, on purpose:** what rule Z calls a real
    transport error — an unknown id (`404`), a request the route cannot read
    (`422`). They are `HostError`s with a status below 500 and pass through.
    A `HostError` that would be a 5xx is no statement about the request, and is
    answered `failed` like any other failure in here.

    **What is not caught:** `asyncio.CancelledError`. It is not an `Exception`,
    and it must travel — the shutdown of order 54b cancels open requests with it.

    **The log line carries the type of the exception and never its text.** A
    text can quote a row; the type cannot. Nothing is re-raised, so no traceback
    is printed either.
    """
    try:
        modul = get_oracle_module(request.app)
        ergebnis = await modul.loesungen.hole(subexercise_id)
    except HostError as failure:
        if failure.status_code < 500:
            raise
        ergebnis = _failed_internally(request, subexercise_id, failure)
    except Exception as failure:  # noqa: BLE001 - see the docstring: never a 500 to the tool
        ergebnis = _failed_internally(request, subexercise_id, failure)
    return antwort(ergebnis.model_dump(mode="json", by_alias=True, exclude_none=True))


def _failed_internally(
    request: Request, subexercise_id: str, failure: Exception
) -> Loesungsantwort:
    """`failed` for a request the host could not answer — and one line that says so.

    An `ERROR` with the fields of the host-wide handler for the same thing
    (`app/main.py`, `_unexpected`): the event `internal_error`, the path as it
    was asked, the type of the exception. Whoever watches for that event keeps
    seeing it, although the answer is no longer a 500.

    The answer is built from the id of the path alone, which the route has
    bounded to the length the answer allows — it cannot fail in its turn.
    """
    logger.error(
        "get-solution answered failed after an internal error",
        extra={
            "event": "internal_error",
            "request_id": get_request_id(),
            "error_code": ErrorCode.INTERNAL_ERROR.value,
            "path": request.url.path,
            "reason": type(failure).__name__,
        },
    )
    return Loesungsantwort(subexercise_id=subexercise_id, status=Loesungsstand.FAILED)


@router.post(
    ORACLE_RECONSULT_PATH,
    summary="Beantwortet eine Rueckfrage und schreibt die Loesung neu, wenn sie falsch ist.",
    responses=error_responses(
        ErrorCode.VALIDATION_FAILED,
        ErrorCode.NOT_FOUND,
    ),
)
async def reconsult(request: Request, payload: Reconsultanfrage) -> Response:
    """Modul C, Abholung durch das Webhook-Tool `reconsult_oracle`.

    `exclude_none=True` wie bei Modul B, und aus demselben Grund: Liegt keine
    geaenderte Loesung vor, **fehlt** `solutionUpdate` in der Antwort — es ist
    nicht leer (Redesign §7). Ein Feld mit `null` waere eine Zeile im Kontext des
    Gespraechsagenten, die nichts sagt.

    Ein Fachzustand ist HTTP 200, auch `no_solution` und `failed` (Regel Z). Die
    Fehlerliste oben ist deshalb kurz: eine unbekannte Teilaufgabenkennung
    (404) und ein Koerper, der den Vertrag verletzt (422) — mehr kann diese
    Route nicht ablehnen.
    """
    modul = get_oracle_module(request.app)
    ergebnis = await modul.rueckfragen.beantworte(payload)
    return antwort(ergebnis.model_dump(mode="json", by_alias=True, exclude_none=True))


@router.get(
    ORACLE_SYMBOL_CLASSES_PATH,
    summary="Lists the symbol classes the oracle may name, one line per class.",
)
async def symbol_classes(request: Request) -> Response:
    """The class list of the oracle sub-agent (order W1-02).

    The same classes, labels, language and order module B gets in its class
    block — read from the master data at every call, so a change to the catalog
    reaches the oracle without a change to its prompt. One flat field, so the
    platform can assign it to a dynamic variable.
    """
    modul = get_oracle_module(request.app)
    return antwort(modul.saves.symbol_classes().model_dump(mode="json", by_alias=True))


@router.post(
    ORACLE_SAVE_SOLUTION_PATH,
    summary="Saves the oracle's solution as a new version, unless a curated one stays.",
    responses=error_responses(ErrorCode.VALIDATION_FAILED, ErrorCode.NOT_FOUND),
)
async def save_solution(request: Request, payload: SaveSolutionRequest) -> Response:
    """The oracle sub-agent hands its solution back (order W1-02).

    `saved` when the solution stands as a version — also for a repeated request
    —, `kept` when a curated version is in effect and stays. Which solution
    holds is decided in the write path (`Inhalte.save_agent_version`), not here.

    The refusals are the ones of every agent route: `404` for an unknown
    subexercise, `422` for a body outside the contract. The answer never
    carries a word of the solution.
    """
    modul = get_oracle_module(request.app)
    ergebnis = modul.saves.save(payload)
    return antwort(ergebnis.model_dump(mode="json", by_alias=True))


#: **Welches Antwortmodell zu welcher Route dieses Realms gehoert** (Auftrag 31 §5).
#:
#: Dieselbe Bauform wie `ANTWORTMODELLE` in `app/oracle/router_client.py`, und
#: aus demselben Grund: Die Zuordnung gehoert zum Router, nicht in einen Test.
#: Wer eine Route hinzufuegt, sieht die Zeile, die er mitfuellen muss.
#:
#: Der Client-Router braucht sie, damit Invariante S baulich pruefbar bleibt
#: (kein Feld mit Loesungsbezug). Hier ist es die Umkehrung: Genau diese Modelle
#: **duerfen** Loesungsinhalt tragen — und `tests/contract/
#: test_loesungstragende_felder.py` verlangt, dass jedes Feld, das ihn traegt,
#: die Markierung `LOESUNGSTRAGEND` fuehrt.
#:
#: Die Antworten werden bewusst selbst serialisiert (fuer `cache-control:
#: no-store`) und tragen deshalb kein `response_model`; ohne diese Zuordnung
#: waere aus der gebauten App nicht abzuleiten, welches Modell zu welcher Route
#: gehoert. Dass **jede** Route dieses Routers hier steht, ist Teil der Pruefung
#: — sonst pruefte sie genau die Modelle, die jemand einmal von Hand eingetragen
#: hat, und wuechse nicht mit dem, was sie prueft.
ANTWORTMODELLE: dict[
    str,
    type[Loesungsantwort | Reconsultantwort | SaveSolutionResponse | SymbolClassList],
] = {
    ORACLE_SOLUTION_PATH: Loesungsantwort,
    ORACLE_RECONSULT_PATH: Reconsultantwort,
    ORACLE_SAVE_SOLUTION_PATH: SaveSolutionResponse,
    ORACLE_SYMBOL_CLASSES_PATH: SymbolClassList,
}
