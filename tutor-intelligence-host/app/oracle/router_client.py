"""**Client-Realm.** Die neun Routen, die der Browser aufrufen darf.

```text
POST /api/exercises                             Modul A   Datei rein, Eintraege raus
POST /api/exercises/markdown                    —         Markdown rein, Eintraege raus, kein Lauf
GET  /api/exercises/{exerciseId}                —         Aufgabe samt Teilaufgaben
GET  /api/exercise-list                         —         die vorhandenen Aufgaben, zum Waehlen
GET  /api/instance                              —         the name of this instance: id and label
POST /api/subexercises/{subexerciseId}/prepare  Modul B   starts the solve, answers nothing
GET  /api/tutor/token                           —         a short-lived way into a conversation:
                                                          a token (voice) or a signed URL (text)
POST /api/tutor/tts                             —         audio for a text
GET  /api/symbol-catalog                        —         the whole symbol catalog, with a revision
```

**Since order 49 the ninth**: the symbol catalog — classes, symbols,
explanations, speech, writing order, base symbols, stage rule — read from the
database at every request (`app/oracle/symbol_catalog_view.py`). Master data
and two settings; nothing in it is about a sheet or a solution.

Die zwei aus Redesign §9, seit Auftrag 37 die Liste und seit Auftrag 43 der Name
der Instanz. **Since order 54 four more** — the client flow of the target
picture of 2026-09-26: Markdown in without a vision run, the solve started
without a word about it, the tutor's token and the read-aloud, the ElevenLabs
key behind the host. Their modules: `app/oracle/markdown_sheet.py`,
`app/oracle/prepare.py`, `app/oracle/tutor_voice.py`.

## Die Aufgabenliste — und die eine Eigenschaft, die sie traegt (Auftrag 37 §2)

> **Kein Feld dieser Antwort aendert sich, wenn eine Loesung geschrieben wird.**

Der Host gibt eine vorhandene Loesung kostenlos heraus (`solver/service.py`:
erst Unklarheit, dann Bestand, dann Lauf). Was fehlte, war der Weg zurueck
hinein: Ohne Liste hiess „dasselbe Blatt noch einmal testen" neuer Upload, neuer
bezahlter Vision-Lauf, neue Kennungen, neuer bezahlter Solve. Die Liste nennt,
was da ist — Kennung, Name, Zeitpunkt, Zahl der Teilaufgaben —, und sonst nichts.

Die Frage „**was ist schon geloest**" beantwortet sie ausdruecklich nicht. Das
ist eine Betreiberfrage und keine Browserfrage; sie steht in
`python -m tools.datenbank katalog`, an der einzigen Stelle, an der
Loesungswissen sichtbar sein darf.

## Die Nutzerzuordnung fehlt — ausdruecklich (Auftrag 37 §2.4)

**`user_id` ist auf dem Client-Weg heute `None`.** Kein Upload traegt eine
Nutzerkennung, nur die Einzellauf-CLI hat eine Vorgabezeile
(`cli.default_user_id`). Die Liste kann deshalb nicht je Nutzer aufzaehlen, und
sie tut es nicht: **Sie nennt jede Aufgabe dieses Hosts, gleich wer sie
hochgeladen hat.**

Fuer Gate L ist das richtig: ein Rechner, ein Mensch, und der Client-Realm ist
von aussen nicht vorhanden (`app/aussen.py`). **Fuer Stufe W ist es eine
Datenschutzfrage** — dann saehe jeder Browser die Blaetter aller anderen.

Damit das auffaellt, wenn es zaehlt, statt vergessen zu werden, steht in
`tests/integration/test_aufgabenliste.py` eine Pruefung, die **rot wird, sobald
`user_id` auf dem Client-Weg wirklich ankommt und die Liste sie weiterhin
ignoriert**. Wer die Nutzerzuordnung einbaut, bekommt dort die Aufgabe mit
geliefert, die Liste nachzuziehen.

**Was Auftrag 29 hier entfernt hat:** `POST /api/oracle/solution/start` und
`GET /api/oracle/session/{id}/status`. Die erste stiess einen Solve an und
lieferte nur Status; die zweite meldete den Fortschritt samt `solveTarget`.
Beide gehoerten zum eager geloesten Sitzungsmodell. Seit Modul B **lazy** loest
(Redesign §5), stoesst der Agent den Solve mit seiner ersten Frage selbst an —
ein Anstoss aus dem Browser waere ein zweiter Weg, Geld auszugeben, und ein
Fortschrittsbalken ueber einer Loesung ist eine Aussage ueber Loesungen.

**What order 54 brought back, and what it did not.** The trigger is back —
Lino's decision in the target picture of 2026-09-26: the client's Connect
starts the solve, so that the agent's first `get_solution` finds it running or
done. The second way to spend money is taken knowingly; the cost cap and the
rate limit apply to it unchanged. **The status is not back.** `prepare` answers
byte for byte the same in every state, before anything about the solution is
read (`app/oracle/prepare.py`) — the progress bar stays what it was: a
statement about solutions, and the browser gets none.

**Since order 54c the token route has two answers.** `GET /api/tutor/token?mode=text`
answers a text session with a signed URL (WebSocket), `?mode=voice` — and the
route asked without a parameter, as the client of order 55 asks it — a voice
session with the conversation token (WebRTC). One path, one parameter with two
values, two closed models; the register below holds both.

`POST /api/oracle/exercise` war schon mit Auftrag 28 entfallen: Sie band
`OracleInput` mit Canvasbild und strukturierter Szene — einen Vertrag, den es
nicht mehr gibt.

**Invariante S ist hier eine Eigenschaft der Datei, nicht eine Zusage.** Keine
Antwort dieses Routers trägt Lösungsinhalt — keinen Lösungsschritt, kein
Endergebnis, kein Tutorbriefing, kein `solutionMd`, auch nicht unter einem
anderen Feldnamen und auch nichts Abgeleitetes daraus. Sie kann es nicht tragen,
weil die Verträge dieses Routers kein Feld dafür haben und `extra="forbid"`
gilt. Geprüft wird das zweifach: über den serialisierten Antwortkörper
(`tests/oracle/test_invariante_s.py`) **und** über die Antwortmodelle selbst
(`tests/oracle/test_invariante_s_routen.py`) — ein Feld, das später hinzukäme,
fällt damit auf, ohne dass jemand daran denkt.

**Damit dieser Nachweis mitwächst, gibt es `ANTWORTMODELLE`.** Die Prüfung liest
dort, welches Modell zu welcher Route gehört, und hält dagegen, dass **jede**
Route dieses Routers eingetragen ist. Eine neue Client-Route ist damit auf zwei
Wegen rot: ohne Eintrag, weil die Vollständigkeit fehlt, und mit Eintrag, sobald
ihr Modell ein Feld mit Lösungsbezug trägt. Ohne diese Zuordnung prüfte der
bauliche Nachweis genau die zwei Modelle, die jemand 2026 von Hand
hineingeschrieben hat — und wüchse nicht mit dem, was er prüft (Auftrag 29 §2).

**Warum zwei Router und nicht einer mit Präfixen.** Auftrag 22 hängt die
Authentifizierung je Realm davor: Tutor-Sitzung und CORS-Allowlist hier,
Bearer-Secret ohne CORS dort. Läge beides in einem Router, wäre die Trennung
eine Sache der Aufmerksamkeit beim nächsten Handgriff. So ist sie eine Sache der
Datei, in der die Route steht.

Die Antworten werden bewusst selbst serialisiert statt über `response_model`:
So tragen sie `cache-control: no-store`. Ein Aufgabenmanifest gehört in keinen
Zwischenspeicher, und im Agent-Realm gilt dasselbe erst recht.
"""

from __future__ import annotations

from typing import Final, Literal

from fastapi import APIRouter, Path, Query, Request, Response

from app.contracts.common import (
    InstanceView,
    PrepareAccepted,
    SpeechRequest,
    SymbolCatalog,
    TutorSignedUrl,
    TutorSpeech,
    TutorToken,
)
from app.core.errors import ErrorCode, HostError, error_responses
from app.core.instance import view_of
from app.oracle import prepare
from app.oracle.aufgabe import AufgabeAnsicht, AufgabenListe, Quelldatei
from app.oracle.composition import get_oracle_module
from app.oracle.http import antwort
from app.oracle.markdown_sheet import MarkdownSheets
from app.oracle.symbol_catalog_view import catalog_view
from app.oracle.tutor_voice import TutorAccess

router = APIRouter(tags=["oracle-client"])

#: Routen des Client-Realms.
UPLOAD_EXERCISE_PATH = "/api/exercises"
EXERCISE_PATH = "/api/exercises/{exerciseId}"
#: Die Aufgabenliste (Auftrag 37).
#:
#: **Ein eigener Pfad und nicht `GET /api/exercises`.** Das waere die
#: REST-Form, aber dort steht schon `POST /api/exercises`, und diese Datei
#: ordnet Antwortmodelle **nach Pfad** zu (`ANTWORTMODELLE` unten, dieselbe
#: Bauform im Agent-Router). Zwei Methoden auf einem Pfad haetten einen Schluessel
#: fuer zwei Modelle verlangt — also einen Umbau der Pruefungen, die ueber diese
#: Zuordnung laufen, nur um einer Namenskonvention willen. Ein eigener Pfad
#: laesst jede dieser Pruefungen von selbst mitwachsen.
#:
#: Auch nicht `GET /api/exercises/recent`: Das traefe die Schablone
#: `/api/exercises/{exerciseId}`, und welche Route antwortet, entschiede die
#: Reihenfolge im Router.
EXERCISE_LIST_PATH = "/api/exercise-list"
#: The name of this instance, for the learner (order 43 §5, Lino's decision of
#: 2026-09-21). **Exactly two fields**, `id` and `label`, and nothing else.
INSTANCE_PATH = "/api/instance"
#: A sheet from Markdown, without a vision run (order 54 §1).
#:
#: Under `/api/exercises/…` like the upload, because it is the same thing by a
#: different way in. A `POST` does not meet the template
#: `GET /api/exercises/{exerciseId}`: Starlette routes by path **and** method, and
#: no other route of this router answers `POST` on a path of that shape.
MARKDOWN_EXERCISE_PATH = "/api/exercises/markdown"
#: "This subexercise is about to be discussed" — starts the solve, says nothing
#: (order 54 §2). The id in the path: it is the resource, as at `get-solution`.
PREPARE_PATH = "/api/subexercises/{subexerciseId}/prepare"
#: The short-lived token of a conversation with this instance's agent (order 54 §3).
TUTOR_TOKEN_PATH = "/api/tutor/token"  # noqa: S105 - a route path, not a secret
#: The one query parameter of the token route (order 54c): which of the two ways
#: into a conversation the browser is about to take. `text` — a WebSocket, opened
#: with a signed URL; `voice` — WebRTC, opened with a conversation token.
TUTOR_MODE_PARAM: Final = "mode"
#: The mode of a request that names none. `voice`, because that is what the route
#: answered before it had a parameter: the client of order 55 asks without one.
TUTOR_MODE_DEFAULT: Final = "voice"
#: **The key of the second answer of the token route in `ANTWORTMODELLE`** —
#: the route as it is asked for a text session. A key and not a second path:
#: there is one route, and `tests/oracle/test_invariante_s_routen.py` holds that
#: every key of this shape names a path of this router.
#:
#: Why a key of its own and not two models under one: the register is read from
#: outside as lines of the form `KEY: Model,` — by the client tree, which takes
#: from it which answers a browser can receive (`math-tutor-poc/scripts/spuren.ts`).
#: Two models in one value would be a line that reader does not read.
TUTOR_TOKEN_TEXT_KEY: Final = TUTOR_TOKEN_PATH + "?" + TUTOR_MODE_PARAM + "=text"
#: The audio of one text (order 54 §4) — since order 56c read with the voice the
#: agent of this instance has for the session's language.
TUTOR_TTS_PATH = "/api/tutor/tts"
#: The symbol catalog of this instance (order 49 §5). One path and no template:
#: the catalog is one thing, and the client asks for all of it.
SYMBOL_CATALOG_PATH = "/api/symbol-catalog"

#: Groesste Laenge eines uebernommenen Dateinamens.
#:
#: Er landet in `exercises.source_file` und geht **nie** an ein Modell. Gekuerzt
#: statt abgewiesen: Ein zu langer Name ist kein Grund, ein Aufgabenblatt nicht
#: anzunehmen.
MAX_DATEINAME = 200

#: Der Dateiname, wenn der Aufrufer keinen nennt.
VORGABE_DATEINAME = "unbenannt"

#: The name of a markdown sheet whose caller names none — typed text has no file,
#: and an invented file name would be the quiet lie order 46 §3 refused for
#: curated sheets. English, the product language since order 36.
MARKDOWN_DEFAULT_NAME = "markdown input"


@router.post(
    UPLOAD_EXERCISE_PATH,
    status_code=201,
    summary="Nimmt eine Datei als Rohkoerper entgegen und legt die Eintraege an.",
    responses=error_responses(
        ErrorCode.VALIDATION_FAILED,
        ErrorCode.PAYLOAD_TOO_LARGE,
        ErrorCode.PROVIDER_UNAVAILABLE,
        ErrorCode.SERVICE_NOT_READY,
    ),
)
async def upload_exercise(
    request: Request,
    dateiname: str = Query(
        default=VORGABE_DATEINAME, alias="filename", min_length=1, max_length=MAX_DATEINAME
    ),
) -> Response:
    """Modul A: **eine Datei**, ein Vision-Lauf, Eintraege in der Datenbank.

    ## Warum der rohe Koerper und kein `multipart/form-data`

    Weil `multipart` eine neue Laufzeitabhaengigkeit waere (`python-multipart`)
    und weil sie nichts kann, was hier gebraucht wird. Die Anfrage traegt genau
    **eine** Datei: Ihr Medientyp ist der `content-type` der Anfrage, ihre Bytes
    sind der Koerper, ihr Name steht in `?filename=`. Ein Multipart-Rahmen
    darum herum waere ein zusaetzlicher Parser auf ungepruefter Eingabe — die
    Angriffsflaeche, die man am wenigsten will, direkt am Eingang.

    Auftrag 28 §13 verlangt eine Meldung, falls eine neue Dependency noetig
    **schiene**. Sie ist es nicht: `await request.body()` genuegt, und §3 gilt
    unveraendert — auch der Weg zum Modell braucht keine.

    Base64 im JSON-Koerper waere die dritte Form; sie kostet ein Drittel mehr
    Bytes auf genau dem Weg, auf dem die Groesse die knappe Ressource ist
    (32 MB Anfragegroesse, `app/oracle/aufgabe/datei.py`).

    Die Antwort traegt die entstandenen Eintraege — **ohne** Loesungen.
    """
    modul = get_oracle_module(request.app)
    quelle = Quelldatei(
        name=dateiname,
        # Der Medientyp kommt aus dem Kopf, ohne Parameter wie `; charset=`.
        # Ein fehlender ist kein Grund zu raten: `pruefe_datei()` weist den
        # leeren String ab, weil er in keiner Allowlist steht — und der Inhalt
        # wird ausserdem gegen seine Signatur gehalten.
        media_type=(request.headers.get("content-type") or "").split(";")[0].strip().lower(),
        inhalt=await request.body(),
    )
    lauf = await modul.aufgaben.erfasse(quelle, jetzt=request.app.state.clock.now())
    return antwort(lauf.ansicht.model_dump(mode="json", by_alias=True), status_code=201)


@router.get(
    EXERCISE_PATH,
    summary="Liefert eine Aufgabe samt ihren Teilaufgaben. Niemals eine Loesung.",
    responses=error_responses(ErrorCode.VALIDATION_FAILED, ErrorCode.NOT_FOUND),
)
async def exercise(
    request: Request,
    exercise_id: str = Path(alias="exerciseId", min_length=1, max_length=200),
) -> Response:
    """Die Ansicht des Browsers auf ein hochgeladenes Blatt."""
    modul = get_oracle_module(request.app)
    ansicht = modul.ansicht(exercise_id)
    if ansicht is None:
        raise HostError(ErrorCode.NOT_FOUND, {"module": "oracle", "reason": "no_exercise"})
    return antwort(ansicht.model_dump(mode="json", by_alias=True))


@router.get(
    EXERCISE_LIST_PATH,
    summary="Nennt die vorhandenen Aufgaben, die juengste zuerst. Niemals etwas ueber Loesungen.",
)
async def exercise_list(request: Request) -> Response:
    """Der Weg zurueck in eine vorhandene Aufgabe — Auftrag 37.

    Kostet nichts: kein Providerlauf, eine Abfrage. Wie viele Eintraege sie
    nennt, sagt die `config`-Zeile `exercise_list.max_entries`, gelesen bei
    jeder Anfrage.

    **Keine Nutzerzuordnung** — siehe Modulkopf. Die Liste nennt jede Aufgabe
    dieses Hosts.
    """
    modul = get_oracle_module(request.app)
    return antwort(modul.liste().model_dump(mode="json", by_alias=True))


@router.get(
    INSTANCE_PATH,
    summary="Names this instance: id and label. Nothing else.",
)
async def instance(request: Request) -> Response:
    """Which instance the learner's browser is talking to — order 43 §5.

    An instance is one process and one database; several courses are several
    instances. The browser shows the label so that a learner can tell them
    apart. The value is the one `create_app()` bound at start — the same object
    every log line and the readiness answer carry (`app/core/instance.py`).

    Costs nothing and reads nothing: no provider run, no query. It says nothing
    about exercises or solutions, and it cannot: `InstanceView` has two fields
    and forbids a third.
    """
    return antwort(view_of(request.app.state.instance).model_dump(mode="json"))


@router.post(
    MARKDOWN_EXERCISE_PATH,
    status_code=201,
    summary="Lays down a sheet from Markdown. No vision run, no provider run, no solution.",
    responses=error_responses(ErrorCode.VALIDATION_FAILED, ErrorCode.PAYLOAD_TOO_LARGE),
)
async def markdown_exercise(
    request: Request,
    dateiname: str = Query(
        default=MARKDOWN_DEFAULT_NAME, alias="filename", min_length=1, max_length=MAX_DATEINAME
    ),
) -> Response:
    """The third way in (order 54 §1): the body **is** the Markdown, UTF-8.

    Raw like the upload and for the same reasons (see `upload_exercise`): one
    text, no multipart frame around it, no base64. Every `## <label>` line
    begins a subexercise; the format and every refusal are in
    `app/oracle/markdown_sheet.py`.

    The answer has the form of the answer to an upload — the client treats
    both ways alike. It costs nothing: no run, no `runs` row.
    """
    modul = get_oracle_module(request.app)
    sheets = MarkdownSheets(
        inhalte=modul.inhalte,
        konfiguration=modul.konfiguration,
        ids=request.app.state.id_factory,
    )
    ansicht = sheets.create(
        await request.body(), source_file=dateiname, jetzt=request.app.state.clock.now()
    )
    return antwort(ansicht.model_dump(mode="json", by_alias=True), status_code=201)


@router.post(
    PREPARE_PATH,
    status_code=prepare.ACCEPTED_STATUS,
    summary="Starts the solve of a subexercise. The answer is the same in every state.",
    responses=error_responses(ErrorCode.VALIDATION_FAILED, ErrorCode.NOT_FOUND),
)
async def prepare_subexercise(
    request: Request,
    subexercise_id: str = Path(alias="subexerciseId", min_length=1, max_length=200),
) -> Response:
    """"This subexercise is about to be discussed" — order 54 §2.

    **The answer is a constant**, and it leaves **before** anything about the
    solution is read: the ambiguity, the stock and the run are asked in the
    background task, which Starlette runs after the body has been sent. The one
    question before it is whether the id exists at all — an unknown id is `404`
    like at every client route, and says nothing about solutions.

    Why that holds, and what it costs: `app/oracle/prepare.py`.
    """
    modul = get_oracle_module(request.app)
    if not prepare.subexercise_exists(modul, subexercise_id):
        raise HostError(ErrorCode.NOT_FOUND, {"module": "oracle", "reason": "no_subexercise"})
    return antwort(
        prepare.accepted_payload(),
        status_code=prepare.ACCEPTED_STATUS,
        background=prepare.background_for(modul, subexercise_id),
    )


def _tutor_access(request: Request) -> TutorAccess:
    """The tutor's access of this process — built once by `app/main.py`."""
    access: TutorAccess = request.app.state.tutor_access
    return access


@router.get(
    TUTOR_TOKEN_PATH,
    summary=(
        "A short-lived way into a conversation with this instance's agent — a token "
        "(voice) or a signed URL (text) — and the two limits of the voice mode."
    ),
    responses=error_responses(
        ErrorCode.VALIDATION_FAILED,
        ErrorCode.PROVIDER_NOT_CONFIGURED,
        ErrorCode.PROVIDER_UNAVAILABLE,
    ),
)
async def tutor_token(
    request: Request,
    mode: Literal["text", "voice"] = Query(default=TUTOR_MODE_DEFAULT, alias=TUTOR_MODE_PARAM),
) -> Response:
    """Two ways into a conversation, each with the transport that carries it
    (order 54 §3, order 54c):

    ```text
    ?mode=voice, or no parameter  WebRTC     { token, voiceIdleSeconds, voiceReplyWaitSeconds }
    ?mode=text                    WebSocket  { signedUrl, voiceIdleSeconds, voiceReplyWaitSeconds }
    ```

    Both answers carry the two limits of the voice mode: the silence limit, a
    row, and since order 56b the longest wait for the tutor's answer, the sum of
    two rows of the time ladder (`app/oracle/tutor_voice.py`, `REPLY_WAIT_ROWS`).

    The ElevenLabs key stays on this host; the browser gets what it bought.
    Missing key or agent id: `provider_not_configured`, naming what is missing
    and never a value — the same in both modes. Any other value of `mode` is
    `422`: a mode this host does not know is not quietly answered as voice.

    The browser says which transport it takes, and nothing else: which agent it
    reaches is this instance's row, in both modes.
    """
    access = _tutor_access(request)
    answer: TutorSignedUrl | TutorToken = (
        await access.signed_url() if mode == "text" else await access.token()
    )
    return antwort(answer.model_dump(mode="json", by_alias=True))


@router.post(
    TUTOR_TTS_PATH,
    summary="The audio of one text, in the voice this instance's agent has for the language.",
    responses=error_responses(
        ErrorCode.VALIDATION_FAILED,
        ErrorCode.PROVIDER_NOT_CONFIGURED,
        ErrorCode.PROVIDER_UNAVAILABLE,
    ),
)
async def tutor_tts(request: Request, payload: SpeechRequest) -> Response:
    """Read-aloud — order 54 §4. The text goes to the TTS provider and nowhere else.

    Since order 56c the body may name the session's `language`: the voice and the
    model are the ones the agent of this instance has for it, read from
    ElevenLabs (`app/oracle/agent_voices.py`). Without it the agent's base
    language is spoken. A language the agent does not have is `422` with the
    reason `language_not_available`; an agent that cannot be read is the
    provider's failure, as for the speech itself. The answer never names a
    voice, a model or the agent's languages.
    """
    answer = await _tutor_access(request).speak(payload.text, payload.language)
    return antwort(answer.model_dump(mode="json", by_alias=True))


@router.get(
    SYMBOL_CATALOG_PATH,
    summary="The whole symbol catalog of this instance, with a revision. Nothing about tasks.",
    responses=error_responses(ErrorCode.SERVICE_NOT_READY),
)
async def symbol_catalog(request: Request) -> Response:
    """Classes, symbols, explanations, speech, writing order, base symbols, stage
    rule and fallback language — order 49 §5.

    Read from the database at every request, so a change in the console is in
    the next answer. Costs no money: no provider run. The answer carries a
    `revision` that is a hash of everything else in it; what cannot be read is
    answered with `service_not_ready` and a reason code, never with a catalog
    that has something left out (`app/oracle/symbol_catalog_view.py`).
    """
    view = catalog_view(request.app.state.datenbank, request.app.state.konfiguration)
    return antwort(view.model_dump(mode="json", by_alias=True))


#: **Welches Antwortmodell zu welcher Route dieses Realms gehoert.**
#:
#: Die Zuordnung steht hier und nicht im Test, weil sie zum Router gehoert: Wer
#: eine Route hinzufuegt, sieht die Zeile, die er mitfuellen muss.
#:
#: `tests/oracle/test_invariante_s_routen.py` liest sie und prueft **beides** —
#: dass jede Route dieses Routers eingetragen ist, und dass kein eingetragenes
#: Modell ein Feld mit Loesungsbezug traegt. Das ist der Unterschied zwischen
#: einem Nachweis, der zwei von Hand genannte Modelle prueft, und einem, der mit
#: dem Realm mitwaechst (Auftrag 29 §2, Kriterium 8).
#:
#: **Upload und Nachschlagen antworten mit derselben Ansicht.** Das ist kein
#: Zufall: Der Browser sieht nach dem Hochladen genau das, was er auch beim
#: spaeteren Nachschlagen sieht — Aufgabe samt Teilaufgaben, ohne Loesungen. Die
#: Liste hat ihr eigenes, kleineres Modell; die Ansicht holt der Client danach
#: auf demselben Weg wie nach einem Upload.
#:
#: **Since order 43 the instance name stands here as well.** A client route that
#: nobody enters in this register is exactly the mistake the register was built
#: against.
#:
#: **Since order 54 four more.** The Markdown entry answers with the view of an
#: upload — the same model, on purpose. The other three are new, and each is in
#: `app/contracts/common.py`, where the client tree reads them: `PrepareAccepted`
#: (one possible value), `TutorToken` (two fields), `TutorSpeech` (the audio as
#: base64 — JSON, so that this register can hold its shape at all).
#:
#: **Since order 49 the catalog.** `SymbolCatalog` and every model it is built
#: from stand in `app/contracts/common.py` as well; its field set is held as an
#: equality in `tests/oracle/test_invariante_s_routen.py`, like the others.
#:
#: **Since order 54c one route has two answers** — "Zwei geschlossene
#: Antwortmodelle in `ANTWORTMODELLE`" (order 54c, quoted). The token route
#: answers a voice session with `TutorToken` and a text session with
#: `TutorSignedUrl`. The first stands under the path, as it did; the second
#: under `TUTOR_TOKEN_TEXT_KEY`, the path with `?mode=text`. A key with a `?` is
#: a **variant** of the route before the `?`: the completeness check strips it,
#: and the field checks run over both models.
#:
#: **Since order 56b both of them carry a third field**, `voiceReplyWaitSeconds`
#: — a whole number of seconds derived from two rows of the time ladder. No new
#: model and no new route; the field sets held in
#: `tests/oracle/test_invariante_s_routen.py` grew by that one name.
ANTWORTMODELLE: dict[
    str,
    type[
        AufgabeAnsicht
        | AufgabenListe
        | InstanceView
        | PrepareAccepted
        | TutorToken
        | TutorSignedUrl
        | TutorSpeech
        | SymbolCatalog
    ],
] = {
    UPLOAD_EXERCISE_PATH: AufgabeAnsicht,
    MARKDOWN_EXERCISE_PATH: AufgabeAnsicht,
    EXERCISE_PATH: AufgabeAnsicht,
    EXERCISE_LIST_PATH: AufgabenListe,
    INSTANCE_PATH: InstanceView,
    PREPARE_PATH: PrepareAccepted,
    TUTOR_TOKEN_PATH: TutorToken,
    TUTOR_TOKEN_TEXT_KEY: TutorSignedUrl,
    TUTOR_TTS_PATH: TutorSpeech,
    SYMBOL_CATALOG_PATH: SymbolCatalog,
}
