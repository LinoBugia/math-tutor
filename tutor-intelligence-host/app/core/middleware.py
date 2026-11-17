"""Middleware-Kette des Hosts.

Reihenfolge ist Teil des Vertrags und in `app/main.py` festgelegt:

    RequestContextMiddleware   aeusserste Schicht — jede Antwort traegt eine ID
      └── BodySizeLimitMiddleware   lehnt zu grosse Bodys ab, BEVOR sie gelesen werden
            └── TimeoutMiddleware   begrenzt die Bearbeitungszeit
                  └── AgentRealmMiddleware   Secret des Agent-Realms, Ratengrenze
                        └── AdminRealmMiddleware   key and door of the admin realm (order 43)
                              └── RealmScopedCorsMiddleware   CORS **nur** im Client-Realm
                                    └── Routen

Die Groessenpruefung liegt bewusst aussen vor Timeout und Routing: ein 200-MB-Body
darf nicht erst durch JSON-Parsing und base64-Dekodierung laufen, um dann
abgelehnt zu werden. Das ist der teure Pfad, den TASK.md §5D ausschliesst.

## Die zwei Realms (Auftrag 22)

Auftrag 21 hat Client- und Agent-Realm **strukturell** getrennt: zwei Router in
zwei Dateien. Durchgesetzt wird die Trennung hier, an genau zwei Stellen:

`AgentRealmMiddleware` verlangt fuer die Routen des Agent-Realms das Shared
Secret. `RealmScopedCorsMiddleware` legt die CORS-Schicht **nur** ueber alles
Uebrige — eine Antwort des Agent-Realms bekommt unter keinen Umstaenden einen
`access-control-allow-origin`, auch nicht mit gueltigem Secret und auch nicht im
Fehlerfall.

**Warum die Pruefung in der Middleware liegt und nicht als `Depends` am Router.**
Drei Gruende, die ein Dependency nicht liefern kann:

1. Sie laeuft **vor** dem Lesen und Parsen des Koerpers. Ein kaputtes JSON darf
   die Ablehnung nicht ueberholen — sonst verriete die Fehlerform, dass es die
   Route gibt und welchen Vertrag sie erwartet.
2. Sie laeuft **vor** dem Routing. Ein Aufrufer ohne Secret kann so nicht einmal
   feststellen, welche Agent-Routen es gibt.
3. Sie sitzt an derselben Stelle, an der die CORS-Schicht abgegrenzt wird. Beide
   Entscheidungen haengen an derselben Pfadliste — und diese Liste leitet
   `app/main.py` aus dem Agent-Router selbst ab. Eine neue Agent-Route ist damit
   automatisch geschuetzt, statt auf Zuruf.

**Die Pfade werden segmentgenau verglichen, nie per Praefix.** Eine
Praefixpruefung wuerde einen laengeren Pfad in den Realm eines kuerzeren ziehen —
etwa `/get-solution/x/y` in `/get-solution/{subexerciseId}`.

## Warum es dafuer seit Auftrag 29 Pfadmuster gibt

`app/oracle/router_agent.py` leitet die Pfadliste des Agent-Realms **aus dem
Agent-Router** ab. Was dort steht, sind Routen*schablonen*:
`/get-solution/{subexerciseId}`. Was hier ankommt, sind Pfade:
`/get-solution/sub_7`. Solange keine Agent-Route einen Pfadparameter hatte, war
beides dasselbe und ein Mengenvergleich genuegte.

Mit Auftrag 29 hat die eine Route, die Loesungsinhalt ausliefert, einen
Pfadparameter. Ein Mengenvergleich haette sie **nicht** wiedergefunden — und
damit haette der Host sie ohne Secret, ohne Ratengrenze und mit CORS bedient:
die Musterloesung fuer jeden, der die Kennung kennt.

## Warum die Uebersetzung seit Auftrag 29a Starlettes eigene ist (B-1)

Die erste Fassung von `Pfadmuster` uebersetzte selbst: `{x}` als ganzes Segment
nach `([^/]+)`, alles andere wortwoertlich. Das ist **enger** als die
Routengrammatik, die Starlette annimmt — `{x:path}`, ein Parameter mitten im
Segment. Eine Agent-Route in einer solchen Form stand in der geschuetzten Liste
und wurde trotzdem ohne Secret, mit CORS und mit Loesung bedient; rot wurden nur
Listen-Gleichheiten, kein Test sagte „ungeschuetzt".

`Pfadmuster` benutzt deshalb `starlette.routing.compile_path` — dieselbe
Funktion, aus der Starlette den `path_regex` jeder Route baut. Damit ist die
Uebereinstimmung eine **Bauform** und keine Absprache: Es gibt keine zweite
Uebersetzung mehr, die abweichen koennte.

Die Umkehr daneben steht in `app/oracle/router_agent.py`: Eine Route unter dem
Agent-Router ist geschuetzt, **es sei denn**, sie steht mit Grund in
`AGENT_REALM_AUSNAHMEN`.

`tests/integration/test_realm_grenze.py` haelt beide Richtungen fest: **jede**
registrierte Agent-Route wird ohne Secret abgewiesen — ueber die Routen der
gebauten App, nicht ueber eine Liste im Testmodul —, und ein Pfad mit einem
Segment mehr oder weniger faellt nicht in den Realm.
"""

from __future__ import annotations

import asyncio
import json
import re
import secrets
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from urllib.parse import parse_qs

from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import compile_path
from starlette.types import ASGIApp

from app.core import path_overlap
from app.core.context import (
    REQUEST_ID_HEADER,
    get_request_id,
    sanitize_request_id,
    set_request_id,
)
from app.core.errors import STATUS, ErrorCode, ErrorEnvelope, HostError
from app.core.ids import IdFactory
from app.core.logging import get_logger
from app.core.rate_limit import Fensterzaehler

logger = get_logger("tih.http")

Handler = Callable[[Request], Awaitable[Response]]

#: Kopfzeile, in der das Shared Secret des Agent-Realms ankommt.
#:
#: Ein **eigener** Header und nicht `Authorization`: ElevenLabs-Webhook-Tools
#: kennen mehrere Auth-Verfahren, und ein eigener Header macht in der
#: Dashboard-Konfiguration unmissverstaendlich, dass hier ein Shared Secret
#: steht und kein OAuth-Token. Ausserdem kann so keine Zwischenschicht, die
#: `Authorization` fuer sich beansprucht, versehentlich mitreden.
AGENT_SECRET_HEADER = "x-oracle-agent-secret"  # noqa: S105 - ein Headername, kein Wert

#: Optionales Praefix im Header-Wert. `Bearer abc…` wird wie `abc…` gelesen.
#:
#: Kulanz mit genau einem Zweck: In der ElevenLabs-Oberflaeche laesst sich ein
#: Secret sowohl als „Bearer" als auch als eigener Header hinterlegen, und wer
#: das eine Feld gewohnt ist, tippt das Praefix auch in das andere. Ein
#: Fehlschlag daraus waere eine Stunde Fehlersuche an der falschen Stelle.
#: Sicherheitsrelevant ist die Kulanz nicht: ob der Wert mit `Bearer ` beginnt,
#: ist oeffentlich sichtbar und verraet nichts ueber das Secret.
AGENT_SECRET_PRAEFIX = "bearer "  # noqa: S105 - ein Praefix, kein Wert

#: Antwort auf jede Ablehnung im Agent-Realm.
#:
#: `not_found` und nicht ein eigener Auth-Code: Der Fehlerumschlag
#: `ai-math-tutor-error@v1` ist ein **eingefrorener Vertrag** mit geschlossener
#: Codemenge, und Auftrag 22 gibt ihn nicht frei (Stop-Regel).
#:
#: Das ist hier kein Notbehelf, sondern die schaerfere Antwort: Ein 401 bestaetigt
#: dem Aufrufer, dass es die Route gibt und dass ihm nur das Secret fehlt. Ein
#: 404 sagt gar nichts — genau das verlangt „einheitliche Ablehnung ohne Auskunft
#: darueber, welcher Teil falsch war".
#:
#: **Betriebsfolge, die in der Uebergabe steht:** Ein falsch konfiguriertes
#: Webhook-Tool meldet in ElevenLabs 404, nicht 401. Wer dann die URL sucht,
#: sucht an der falschen Stelle — deshalb steht es in der Checkliste.
AGENT_REJECT_CODE = ErrorCode.NOT_FOUND

#: Header that carries the key of the admin realm (order 43 §3).
#:
#: A header of its own, like `AGENT_SECRET_HEADER` and for the same reason: no
#: layer that claims `Authorization` for itself can take part by accident. The
#: console sends it with every request it makes from script.
ADMIN_KEY_HEADER = "x-admin-key"

#: Query parameter that carries the same key — for the **one** request a browser
#: makes without script: the navigation to the console document. A link someone
#: clicks cannot set a header.
#:
#: It is safe here because of what this host does **not** do: no log line ever
#: carries a query string (`RequestContextMiddleware` logs the path alone, and
#: uvicorn's access log is off), and the console loads nothing from anywhere
#: else, so no `Referer` leaves the machine. A cookie would be the obvious
#: alternative and is the wrong one: cookies ignore ports, so the key would
#: travel with every request to the inner and the outer listener as well.
ADMIN_KEY_PARAM = "key"

#: Where in the ASGI scope `AdminGate` leaves its mark, and the mark itself.
#:
#: **An admin path opens only for a request that came through the admin door
#: and carries the key — both.** The key alone is not enough: order 43 requires
#: that an admin route asked for over the inner or the outer listener answers
#: 404 *even with the right key*. And the listener alone is not enough either.
#:
#: The mark is a sentinel **object**, compared by identity. A scope is built by
#: the server from the socket and the request line; a caller controls method,
#: path, query and headers, but no top-level key of the scope — and even a
#: string that got there could not be *this* object. Only `app/admin/gate.py`
#: sets it. A host started as `uvicorn app.main:app`, without any gate, therefore
#: has no open admin realm: there is no door the request could have come through.
ADMIN_DOOR_KEY = "tih.admin_door"
ADMIN_DOOR = object()

#: Answer to every rejection in the admin realm: the same as in the agent realm,
#: and for the same reason (`AGENT_REJECT_CODE`). A 401 would confirm that the
#: route exists and only the key is missing; a 404 says nothing at all.
ADMIN_REJECT_CODE = ErrorCode.NOT_FOUND

#: Antwort auf eine ueberschrittene Ratengrenze.
#:
#: Ebenfalls aus der geschlossenen Menge. `provider_unavailable` traegt genau die
#: richtige Semantik — 503 und `retryable: true`, also „spaeter nochmal" — auch
#: wenn der Name einen Provider nennt. Der maschinenlesbare Grund steht in
#: `details.reason` und ist genau: `rate_limited`.
RATE_LIMIT_CODE = ErrorCode.PROVIDER_UNAVAILABLE


class Pfadmuster:
    """Eine Menge von Routenschablonen, gegen die sich konkrete Pfade pruefen lassen.

    **Die Uebersetzung Schablone → Ausdruck ist Starlettes eigene**
    (`starlette.routing.compile_path`) — dieselbe Funktion, mit der Starlette den
    `path_regex` jeder Route baut. Deshalb gilt hier eine Gleichheit und nicht
    eine Aehnlichkeit:

    > Ein Pfad, den Starlette auf eine dieser Routen routet, trifft genau dann
    > auch dieses Muster.

    ## Warum das seit Auftrag 29a so gebaut ist (Host-Review 29, B-1)

    Vorher stand hier eine **eigene** Uebersetzung: Ein `{x}`, das ein ganzes
    Segment ist, wurde zu `([^/]+)`, alles andere blieb wortwoertlich. Starlettes
    Routengrammatik kann mehr — `{x:path}` frisst Schrägstriche, ein Parameter
    darf mitten im Segment stehen (`/solution-{x}`). Solche Routen bedient
    Starlette; die eigene Uebersetzung bildete sie **nicht** ab, also fand die
    Middleware sie nicht wieder.

    Die Folge war nicht theoretisch: Eine Agent-Route der Form `/solution-{x}`
    stand in der geschuetzten Liste und wurde trotzdem **ohne Secret, mit
    CORS-Freigabe und mit Loesung** bedient. Kein Test sagte „ungeschuetzt" — es
    fielen nur Listen-Gleichheiten.

    Mit `compile_path` gibt es diese Luecke nicht mehr, und zwar **baulich**:
    Es gibt keine zweite Uebersetzung, die von Starlettes abweichen koennte. Wer
    in Auftrag 30 `POST /reconsult` anlegt, muss sich an keine Segmentform
    erinnern.

    ## Was das fuer die Zusicherung des Modulkopfs heisst

    Sie wird **praeziser**, nicht schwaecher: Ein `{x}` frisst weiterhin genau
    ein Segment, weil Starlette es so uebersetzt, und ein laengerer oder
    kuerzerer Pfad trifft die Route nicht. Ein `{x:path}` wuerde mehr fressen —
    aber dann routet Starlette diese Pfade auch wirklich auf die Route, und
    genau die soll die Middleware schuetzen.
    """

    def __init__(self, schablonen: Iterable[str]) -> None:
        # **Die Schablone wird normalisiert, bevor sie uebersetzt wird** — und
        # jeder gefragte Pfad ebenso (`treffer`, `parameter`). Beide Seiten
        # holen ihre Normalform damit aus **einer** Stelle; die Schablone selbst
        # bleibt unveraendert erhalten, weil zwei Aufrufer sie als Schluessel in
        # ihre eigene Abbildung zurueckgeben (`TimeoutMiddleware.grenze_fuer`).
        # The normal form is kept next to the pattern: `shared_paths()` builds its
        # search from exactly the template this gate compiled (order 37a).
        self._normalformen: tuple[tuple[str, str], ...] = tuple(
            (pfad, normalform(pfad)) for pfad in schablonen
        )
        self._muster: tuple[tuple[re.Pattern[str], str, bool], ...] = tuple(
            (ausdruck, pfad, bool(parameter))
            for pfad, (ausdruck, _, parameter) in (
                (pfad, compile_path(normal)) for pfad, normal in self._normalformen
            )
        )

    def __contains__(self, pfad: object) -> bool:
        return isinstance(pfad, str) and self.treffer(pfad) is not None

    def treffer(self, pfad: str) -> str | None:
        """Die Schablone, die diesen Pfad beschreibt — oder `None`.

        Sie und nicht nur ein `bool`, weil zwei Aufrufer den **Eintrag** zu
        einem Pfad brauchen: die Ausnahmeliste der Zeitgrenzen und jeder
        spaetere Aufrufer, der einer Route etwas zuordnet.

        Der gefragte Pfad laeuft durch `normalform()` — dieselbe Funktion, die
        auch die Schablonen im Konstruktor durchlaufen haben. Ein Aufrufer muss
        deshalb **nicht** selbst normalisieren, und er darf es auch: Die Funktion
        ist idempotent.
        """
        gefragt = normalform(pfad)
        for ausdruck, schablone, _ in self._muster:
            if ausdruck.fullmatch(gefragt) is not None:
                return schablone
        return None

    def parameter(self, pfad: str) -> str | None:
        """Der erste Pfadparameter eines Treffers — oder `None`.

        Er ist der Zaehlschluessel der Ratengrenze: die **adressierte
        Ressource**. Eine Sitzungskennung gibt es seit Auftrag 29 nicht mehr, und
        eine vom Aufrufer frei erfundene waere ein Schluessel, den jeder umgehen
        kann, indem er einen neuen erfindet (Auftrag 28a §4). Die adressierte
        Ressource ist wenigstens die Sache, die begrenzt werden soll: dieselbe
        Teilaufgabe hundertmal in der Minute abzurufen ist der Fall, gegen den
        diese Grenze im Betrieb steht.
        """
        gefragt = normalform(pfad)
        for ausdruck, _, hat_parameter in self._muster:
            if not hat_parameter:
                continue
            treffer = ausdruck.fullmatch(gefragt)
            if treffer is not None and treffer.groups():
                # Auf eine sichere Laenge gekuerzt: Der Wert kommt von aussen
                # und darf das Dict des Zaehlers nicht mit langen Schluesseln
                # fuellen.
                return str(treffer.groups()[0])[:200]
        return None

    def shared_paths(self, route_template: str) -> list[tuple[str, str]]:
        """Paths this set lets through **and** Starlette routes to `route_template`.

        One `(template of this set, witness path)` per template that shares a
        path with the route; empty if none does. The languages are intersected
        exactly (`app/core/path_overlap.py`) — this is what makes
        `app/aussen.pruefe_realmgrenze()` as strong as its docstring (order 37a,
        C-1).

        **Every witness is confirmed here by the deciding objects** before it is
        returned: by `treffer()` — the gate's own patterns and normal form — and
        by the route's own regex from `compile_path`, read the way Starlette's
        router reads it (`match`, not `fullmatch`). The search can therefore
        not report an overlap that the gate and the router do not both see.
        """
        route_regex = compile_path(route_template)[0]
        found: list[tuple[str, str]] = []
        for schablone, normal in self._normalformen:
            witness = path_overlap.shared_path(normal, route_template)
            if witness is None:
                continue
            if self.treffer(witness) is None or route_regex.match(witness) is None:
                raise path_overlap.OverlapSearchError(
                    f"The overlap search found {witness!r} for the gate template "
                    f"{schablone!r} and the route {route_template!r}, but the gate "
                    f"({self.treffer(witness) is not None}) or the route regex "
                    f"({route_regex.match(witness) is not None}) rejects it. The "
                    f"search and Starlette disagree about a language."
                )
            found.append((schablone, witness))
        return found


def error_response(
    code: ErrorCode,
    request_id: str,
    status: int,
    details: dict[str, object] | None = None,
) -> JSONResponse:
    """Baut eine Fehlerantwort im Umschlag und haengt die Request-ID an.

    **`cache-control: no-store` seit Auftrag 31**, und nicht aus Sorge um
    Zwischenspeicher. Bis dahin trug nur der Handlerpfad in `app/main.py` diese
    Kopfzeile; die Ablehnungen aus dieser Datei trugen sie nicht. Damit waren
    zwei 404 von aussen **unterscheidbar**, obwohl ihr Koerper zeichengleich ist:
    Eine Agent-Route ohne gueltiges Secret antwortete **ohne** `cache-control`,
    ein frei erfundener Pfad **mit** `cache-control: no-store`.

    Wer von aussen klopft, konnte daran ablesen, **welche Routen es gibt** —
    genau die Auskunft, die `AGENT_REJECT_CODE` verweigern soll (Auftrag 31
    §2.3: „kein Unterschied nach aussen zwischen ,falsches Secret' und ,Route
    gibt es nicht'"). Gemessen am 2026-09-09, bevor diese Zeile stand.

    Die Kopfzeile ist ausserdem in der Sache richtig: Eine Ablehnung gehoert in
    keinen Zwischenspeicher.
    """
    envelope = ErrorEnvelope.build(code, request_id, details)
    return JSONResponse(
        status_code=status,
        content=envelope.model_dump(mode="json"),
        headers={REQUEST_ID_HEADER: request_id, "cache-control": "no-store"},
    )


def secret_stimmt(mitgeliefert: str | None, erwartet: str) -> bool:
    """Vergleicht das mitgelieferte Secret in konstanter Zeit.

    `secrets.compare_digest` und niemals `==`: Ein `==` auf Zeichenketten bricht
    beim ersten abweichenden Zeichen ab. Aus der Antwortzeit liesse sich das
    Secret damit Zeichen fuer Zeichen erraten, statt es raten zu muessen.

    **Fehlend und falsch enden auf demselben Weg.** Ein fehlender Header wird
    nicht frueh verworfen, sondern als leere Zeichenkette gegen das erwartete
    Secret gehalten. Sonst waere „Header fehlt" messbar schneller als „Header
    falsch" — und die Auskunft, die die Antwort verweigert, staende in der Uhr.

    `compare_digest` verlangt Bytes oder reines ASCII. Ein Header mit Umlaut
    wuerde sonst `TypeError` werfen; deshalb wird beidseitig zu UTF-8 kodiert.
    Die Funktion vergleicht dann Bytes gleicher Semantik, und eine
    Laengenabweichung ist der einzige Unterschied, den `compare_digest`
    ueberhaupt durchlaesst.
    """
    wert = (mitgeliefert or "").strip()
    # `startswith` und nicht `==` auf einer Scheibe: In dieser Funktion soll
    # ueberhaupt kein Gleichheitsvergleich stehen. Dann kann auch beim naechsten
    # Handgriff keiner versehentlich auf das Secret rutschen — und der Test in
    # `tests/integration/test_realm_grenze.py` kann das schlicht ueber den AST
    # pruefen, statt zwischen erlaubten und unerlaubten Vergleichen zu raten.
    if wert.lower().startswith(AGENT_SECRET_PRAEFIX):
        wert = wert[len(AGENT_SECRET_PRAEFIX) :].strip()
    return secrets.compare_digest(wert.encode("utf-8"), erwartet.encode("utf-8"))


def normalform(pfad: str) -> str:
    """**Was in diesem Host ein Pfad ist** — die eine Normalisierung, und die einzige.

    Heute genau eine Regel: ein abschliessender Schraegstrich faellt weg.
    `/reconsult/` und `/reconsult` sind fuer die Realm-Zuordnung dieselbe Route.
    Ohne diese Normalisierung koennte ein Aufrufer die Secret-Pflicht mit einem
    angehaengten Schraegstrich umgehen und liefe in die Umleitung, die Starlette
    daraus macht — und die traegt dann die CORS-Header der Client-Schicht.

    ## Warum sie einen eigenen Namen hat (Host-Review 31, B-2)

    Bis Auftrag 31a hiess sie `pfad_ohne_schraegstrich` und wurde an jeder
    entscheidenden Stelle **von Hand** davorgesetzt. Das Tor tat es, die
    Realm-Middleware tat es, die CORS-Schicht tat es — und
    `pruefe_realmgrenze()` tat es nicht. Damit hatten Tor und Startpruefung zwei
    Vorstellungen davon, was ein Pfad ist, und eine Client-Route
    `GET /get-solution/{exerciseId}/` **antwortete von aussen mit 200**, waehrend
    der Start schwieg (Review B(iv)/(v), vom Architekten reproduziert).

    Der Befund war nicht der Schraegstrich. Er war, dass es zwei Stellen gab.
    Deshalb steht die Normalisierung jetzt **in `Pfadmuster`** — auf beiden
    Seiten: Jede Schablone laeuft beim Uebersetzen hindurch, jeder gefragte Pfad
    beim Vergleichen. Wer `Pfadmuster` benutzt, bekommt die Normalform, ohne an
    sie zu denken; eine zweite Stelle, an der jemand „auch noch normalisieren"
    muesste, gibt es nicht mehr.

    Die Funktion bleibt oeffentlich, weil zwei Logzeilen den Pfad **so** nennen
    wollen, wie das Tor ihn verstanden hat. Das ist eine Ausgabe und keine
    Entscheidung; sie ist idempotent und darf deshalb auch dort stehen, wo
    `Pfadmuster` ohnehin normalisiert.

    ## Was sie ausdruecklich **nicht** tut (Host-Review 31, A-1)

    Sie verhindert die Umleitung nicht. `GET /get-solution/x/` mit gueltigem
    Secret bekommt von aussen weiterhin **307** auf `/get-solution/x` — das ist
    Starlettes `redirect_slashes`, und der `Location`-Kopf nennt nur den
    Agent-Pfad, nie einen inneren. Was sie verhindert, ist allein, dass ein
    angehaengter Schraegstrich die **Realm-Zuordnung** umgeht.
    """
    if len(pfad) > 1 and pfad.endswith("/"):
        return pfad[:-1]
    return pfad


class RequestContextMiddleware:
    """Vergibt die Request-ID, misst die Dauer und schreibt genau eine Logzeile.

    Als reine ASGI-Middleware geschrieben statt als `BaseHTTPMiddleware`: letztere
    legt sich zwischen Server und Anwendung und bricht das Weiterreichen von
    `asyncio.CancelledError`, das die Timeout-Schicht braucht.
    """

    def __init__(self, app: ASGIApp, id_factory: IdFactory) -> None:
        self.app = app
        self.id_factory = id_factory

    async def __call__(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {key.decode("latin-1").lower(): value for key, value in scope["headers"]}
        incoming = headers.get(REQUEST_ID_HEADER)
        request_id = sanitize_request_id(
            incoming.decode("latin-1", errors="replace") if incoming else None
        ) or self.id_factory.new_id("req")
        set_request_id(request_id)

        started = time.perf_counter()
        status_holder = {"status": 500}

        async def send_wrapper(message) -> None:  # type: ignore[no-untyped-def]
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                raw_headers = list(message.get("headers", []))
                key = REQUEST_ID_HEADER.encode("latin-1")
                # Nur setzen, wenn die Route sie nicht schon selbst gesetzt hat.
                if not any(existing.lower() == key for existing, _ in raw_headers):
                    raw_headers.append((key, request_id.encode("latin-1")))
                message = {**message, "headers": raw_headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            logger.info(
                "request",
                extra={
                    "event": "http_request",
                    "request_id": request_id,
                    "method": scope.get("method", ""),
                    # Nur der Pfad. Query-Strings koennten Fremddaten enthalten.
                    "path": scope.get("path", ""),
                    "status": status_holder["status"],
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )


class BodySizeLimitMiddleware:
    """Weist zu grosse Anfragekoerper ab, bevor sie verarbeitet werden.

    Zwei Wege, weil `content-length` fehlen darf:
      1. angekuendigte Groesse pruefen und sofort ablehnen;
      2. beim Lesen mitzaehlen und die Antwort ersetzen, sobald die Grenze faellt
         (chunked Upload ohne angekuendigte Groesse).

    Im zweiten Fall bekommt der Handler einen abgeschnittenen Body zu sehen und
    wuerde mit einem Vertragsfehler antworten. Diese Antwort wird verworfen und
    durch `payload_too_large` ersetzt — der Aufrufer soll den wahren Grund sehen.
    """

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {key.decode("latin-1").lower(): value for key, value in scope["headers"]}
        declared = headers.get("content-length")
        if declared is not None:
            try:
                if int(declared) > self.max_bytes:
                    await self._reject(send)
                    return
            except ValueError:
                # Unlesbares content-length: der Zaehler unten faengt es ab.
                pass

        received = 0
        too_large = False
        response_started = False
        hijacked = False

        async def counting_receive():  # type: ignore[no-untyped-def]
            nonlocal received, too_large
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    too_large = True
                    # Body abschneiden: der Handler bekommt keine weiteren Bytes.
                    return {"type": "http.request", "body": b"", "more_body": False}
            return message

        async def guarded_send(message) -> None:  # type: ignore[no-untyped-def]
            nonlocal response_started, hijacked
            if hijacked:
                return
            if not response_started and too_large:
                hijacked = True
                await self._reject(send)
                return
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        await self.app(scope, counting_receive, guarded_send)

    async def _reject(self, send) -> None:  # type: ignore[no-untyped-def]
        """Sendet 413 als rohe ASGI-Nachrichten.

        Bewusst ohne `Response.__call__`: an dieser Stelle liegt kein
        vollstaendiger Scope vor, und eine halb gefuellte Huelle waere eine
        stille Abhaengigkeit von Starlette-Interna.
        """
        request_id = get_request_id()
        envelope = ErrorEnvelope.build(ErrorCode.PAYLOAD_TOO_LARGE, request_id)
        body = json.dumps(envelope.model_dump(mode="json"), ensure_ascii=False).encode("utf-8")

        logger.warning(
            "payload too large",
            extra={
                "event": "payload_too_large",
                "request_id": request_id,
                "error_code": ErrorCode.PAYLOAD_TOO_LARGE.value,
                "byte_count": self.max_bytes,
            },
        )
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("latin-1")),
                    (REQUEST_ID_HEADER.encode("latin-1"), request_id.encode("latin-1")),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body, "more_body": False})


class RealmScopedCorsMiddleware:
    """Legt die CORS-Schicht **nur** ueber den Client-Realm.

    Das ist die Umsetzung von Invariante S auf der Transportebene. Die
    Begruendung steht in Redesign §7.1 und ist kurz: Eine CORS-Freigabe auf
    `GET /get-solution/{subexerciseId}` liefert dem Schueler seine eigene Loesung.

    **Warum eine eigene Schicht und nicht eine Konfiguration der vorhandenen.**
    `CORSMiddleware` kennt nur „diese App" und keine Pfade. Sie haengt an der
    ganzen Anwendung oder an keiner. Ein Realm, dessen Trennung nur darin
    bestuende, dass niemand versehentlich einen `Origin` schickt, waere keine
    Trennung.

    Der Agent-Realm bekommt die CORS-Schicht deshalb gar nicht erst zu sehen —
    weder auf dem Erfolgs- noch auf dem Fehlerpfad, weder bei der eigentlichen
    Anfrage noch beim Preflight. Ein `OPTIONS` auf eine Agent-Route laeuft
    dadurch in das gewoehnliche Routing und endet in `405 method_not_allowed`:
    keine Freigabe, keine erlaubten Methoden, keine erlaubten Header. Der
    Browser stellt die eigentliche Anfrage dann nie.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        agent_pfade: frozenset[str],
        allow_origins: Sequence[str],
        allow_credentials: bool,
        allow_methods: Sequence[str],
        allow_headers: Sequence[str],
        expose_headers: Sequence[str],
        max_age: int,
        admin_paths: frozenset[str] = frozenset(),
    ) -> None:
        self.app = app
        self._agent_pfade = Pfadmuster(agent_pfade)
        # The third realm gets the same treatment as the second (order 43 §3):
        # it never sees the CORS layer — not on success, not on an error, not on
        # a preflight, and on no listener. Decided by the same `Pfadmuster` and
        # therefore by the same normal form as everything else.
        self._admin_paths = Pfadmuster(admin_paths)
        # Die Starlette-Schicht wird vollstaendig durchgereicht und nicht
        # nachgebaut: Preflight, Vary-Header und die Sonderfaelle der
        # CORS-Spezifikation gehoeren nicht in diese Datei. Hier wird nur
        # entschieden, **wer** sie zu sehen bekommt.
        self._cors = CORSMiddleware(
            app,
            allow_origins=list(allow_origins),
            allow_credentials=allow_credentials,
            allow_methods=list(allow_methods),
            allow_headers=list(allow_headers),
            expose_headers=list(expose_headers),
            max_age=max_age,
        )

    async def __call__(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        # Ohne eigene Normalisierung: `Pfadmuster` bringt sie mit (Auftrag 31a
        # §3). Eine zweite Stelle waere die, an der die naechste Vorstellung
        # davon entsteht, was ein Pfad ist.
        pfad = scope.get("path", "")
        if pfad in self._agent_pfade or pfad in self._admin_paths:
            # Ohne Umweg ueber die CORS-Schicht. Was hier durchgeht, kann keinen
            # `access-control-*`-Header bekommen, weil ihn niemand setzt.
            await self.app(scope, receive, send)
            return
        await self._cors(scope, receive, send)


class AgentRealmMiddleware:
    """Verlangt das Shared Secret fuer die Routen des Agent-Realms.

    Sie laeuft **vor** Routing und Koerperpruefung; die Begruendung dafuer steht
    im Modulkopf. Zusaetzlich zaehlt sie die begonnenen Anfragen des Realms
    gegen die Ratengrenze — an derselben Stelle, weil beides denselben Aufrufer
    betrifft und beides vor jeder Arbeit entschieden sein muss.

    **Die Reihenfolge ist Absicht: erst das Secret, dann die Ratengrenze.** Wer
    kein Secret hat, soll die Ratengrenze nicht als Auskunft benutzen koennen
    („dieser Pfad wird begrenzt, also gibt es ihn"). Und ein Fremder soll das
    Kontingent eines echten Aufrufers nicht aufbrauchen koennen.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        agent_pfade: frozenset[str],
        secret: str,
        zaehler: Fensterzaehler | None = None,
        sitzungszaehler: Fensterzaehler | None = None,
        begrenzte_pfade: frozenset[str] = frozenset(),
    ) -> None:
        self.app = app
        self._agent_pfade = Pfadmuster(agent_pfade)
        self._secret = secret
        self._zaehler = zaehler
        self._sitzungszaehler = sitzungszaehler
        self._begrenzte_pfade = Pfadmuster(begrenzte_pfade)

    async def __call__(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Roh und nicht normalisiert: Beide Vergleiche unten laufen ueber
        # `Pfadmuster`, und das normalisiert selbst — auf beiden Seiten
        # (Auftrag 31a §3).
        pfad = scope.get("path", "")

        if pfad in self._agent_pfade and not self._ist_berechtigt(scope):
            await self._weise_ab(scope, receive, send)
            return

        if pfad in self._begrenzte_pfade and not self._im_kontingent(scope, pfad):
            await self._weise_rate_ab(scope, receive, send)
            return

        await self.app(scope, receive, send)

    def _ist_berechtigt(self, scope) -> bool:  # type: ignore[no-untyped-def]
        kopfzeile = self._kopfzeile(scope, AGENT_SECRET_HEADER)
        return secret_stimmt(kopfzeile, self._secret)

    def _im_kontingent(self, scope, pfad: str) -> bool:  # type: ignore[no-untyped-def]
        """Zaehlt eine **begonnene** Anfrage, global und je adressierter Ressource.

        Der zweite Schluessel ist seit Auftrag 29 der **Pfadparameter**: die
        Teilaufgabe bei `GET /get-solution/{subexerciseId}`, das Blatt bei
        `GET /api/exercises/{exerciseId}`. Bis dahin war es `?oracleSessionId=`
        aus dem Query-String — den Parameter traegt seit Auftrag 28 keine Anfrage
        mehr, und ein Zaehler ueber einem Schluessel, den niemand schickt, zaehlt
        nichts (Auftrag 28a §4 hat diesen Zustand ausdruecklich benannt).

        Wo es keinen Pfadparameter gibt — `POST /api/exercises`,
        `POST /reconsult` mit der Kennung im Koerper —, greift die globale
        Grenze. Ein Koerper laesst sich hier nicht lesen, ohne ihn dem Handler
        wegzunehmen.

        **Der Pfad ist mit Auftrag 30 nachgezogen:** Modul C liegt auf
        `POST /reconsult` und nicht mehr unter `/api/oracle` (Redesign §9). Die
        Aussage darueber bleibt dieselbe — auch die neue Route traegt ihre
        Kennung im Koerper und faellt damit unter die globale Grenze.

        **Was diese Grenze nicht kann, ausdruecklich benannt:** Der Schluessel
        kommt vom Aufrufer. Wer sie umgehen will, fragt je Anfrage eine andere
        Kennung ab. Sie begrenzt damit die Schleife auf **einer** Teilaufgabe —
        den Fall, der im Betrieb entsteht — und nicht einen entschlossenen
        Angreifer. Gegen den stehen die globale Grenze und der Kostendeckel.
        """
        if self._zaehler is not None and not self._zaehler.erlaubt("*"):
            return False
        ressource = self._begrenzte_pfade.parameter(pfad)
        if ressource is not None and self._sitzungszaehler is not None:
            return self._sitzungszaehler.erlaubt(ressource)
        return True

    @staticmethod
    def _kopfzeile(scope, name: str) -> str | None:  # type: ignore[no-untyped-def]
        gesucht = name.lower().encode("latin-1")
        for schluessel, wert in scope.get("headers", []):
            if schluessel.lower() == gesucht:
                dekodiert: str = wert.decode("latin-1", errors="replace")
                return dekodiert
        return None

    async def _weise_ab(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        """Einheitliche Ablehnung — fehlend, leer und falsch enden hier.

        Es wird ausdruecklich **nicht** geloggt, welcher Header ankam, wie lang
        er war oder womit er verglichen wurde. Ein Log, das ein Secretfragment
        traegt, ist ein Secret an einem zweiten Ort.
        """
        request_id = get_request_id()
        logger.warning(
            "agent realm rejected",
            extra={
                "event": "agent_realm_rejected",
                "request_id": request_id,
                "error_code": AGENT_REJECT_CODE.value,
                "path": normalform(scope.get("path", "")),
                "reason": "invalid_agent_secret",
            },
        )
        antwort = error_response(AGENT_REJECT_CODE, request_id, STATUS[AGENT_REJECT_CODE])
        await antwort(scope, receive, send)

    async def _weise_rate_ab(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        request_id = get_request_id()
        logger.warning(
            "rate limit",
            extra={
                "event": "rate_limited",
                "request_id": request_id,
                "error_code": RATE_LIMIT_CODE.value,
                "path": normalform(scope.get("path", "")),
                "reason": "rate_limited",
            },
        )
        antwort = error_response(
            RATE_LIMIT_CODE,
            request_id,
            STATUS[RATE_LIMIT_CODE],
            {"module": "oracle", "reason": "rate_limited"},
        )
        await antwort(scope, receive, send)


class AdminRealmMiddleware:
    """Opens the admin realm for a request that came through the admin door with the key.

    The third realm, built after the pattern of the second because that pattern
    is checked (order 43 §3): decided **before** routing and before the body is
    read, by `Pfadmuster` — and therefore by the one path normal form this host
    has. A second normal form for the third set would be a breach of the order,
    not a solution.

    ## Two conditions, and both must hold

    1. The request came through `AdminGate` (`ADMIN_DOOR`, see above).
    2. It carries the key, compared by `secret_stimmt()` — `compare_digest`,
       never `==`. Missing, empty and wrong end on the same path.

    **Both are always evaluated.** `_may_enter` compares the key even for a
    request that did not come through the door: a rejection that skipped the
    comparison would be measurably faster, and "this listener has no admin
    realm" would stand in the clock.

    ## The rejection says nothing

    404, `not_found`, the same envelope and the same headers as a path that
    exists nowhere — no path, no module name, no hint that there is something
    here. Which of the two conditions failed stands in the log line and nowhere
    else. **The key stands in no log line and in no error**, not shortened and
    not as a length: this class never passes it to anything but the comparison.

    ## Why the paths come in and are not imported

    `app/main.py` derives them from the admin router and hands them over, as it
    does for the agent realm. This file knows no router; it knows patterns.
    """

    def __init__(self, app: ASGIApp, *, admin_paths: frozenset[str], key: str | None) -> None:
        self.app = app
        self._admin_paths = Pfadmuster(admin_paths)
        # Without an admin door there is no key — and then nothing may open,
        # whatever a caller sends. A fresh random value that nobody learns keeps
        # the comparison below one and the same code path; an empty string would
        # make "no key configured" equal to "no key sent".
        self._key = key if key else secrets.token_urlsafe(32)

    async def __call__(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        # Raw, not normalized: `Pfadmuster` normalizes both sides itself.
        if scope.get("path", "") in self._admin_paths and not self._may_enter(scope):
            await self._reject(scope, receive, send)
            return
        await self.app(scope, receive, send)

    def _may_enter(self, scope) -> bool:  # type: ignore[no-untyped-def]
        key_matches = secret_stimmt(self._presented_key(scope), self._key)
        through_door = scope.get(ADMIN_DOOR_KEY) is ADMIN_DOOR
        return through_door and key_matches

    @staticmethod
    def _presented_key(scope) -> str | None:  # type: ignore[no-untyped-def]
        """The key as sent: the header if there is one, else the query parameter.

        The header wins because it is what the console sends from script; the
        query parameter exists for the navigation that cannot send one. A value
        is never logged and never echoed — it leaves this method only towards
        `secret_stimmt()`.
        """
        header = AgentRealmMiddleware._kopfzeile(scope, ADMIN_KEY_HEADER)
        if header is not None:
            return header
        query = parse_qs(
            scope.get("query_string", b"").decode("latin-1"), keep_blank_values=True
        )
        values = query.get(ADMIN_KEY_PARAM)
        return values[0] if values else None

    async def _reject(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        """The same answer as a path that does not exist. Character for character."""
        request_id = get_request_id()
        logger.warning(
            "admin realm rejected",
            extra={
                "event": "admin_realm_rejected",
                "request_id": request_id,
                "error_code": ADMIN_REJECT_CODE.value,
                # The path and the reason — never the key, its length or what it
                # was compared with.
                "path": scope.get("path", ""),
                "reason": (
                    "invalid_admin_key"
                    if scope.get(ADMIN_DOOR_KEY) is ADMIN_DOOR
                    else "not_through_admin_door"
                ),
            },
        )
        response = error_response(ADMIN_REJECT_CODE, request_id, STATUS[ADMIN_REJECT_CODE])
        await response(scope, receive, send)


class TimeoutMiddleware:
    """Begrenzt die Bearbeitungsdauer eines Requests.

    Der Host wartet niemals unbegrenzt — weder auf ein Vision-Modell noch auf
    einen Solve. Laeuft die Zeit ab, antwortet er im Fehlerumschlag mit
    `request_timeout` und `retryable: true`.

    **Eine Route wartet laenger als alle anderen, und das ist gewollt.** Der
    Long-Poll aus Regel Z (`GET /get-solution/{subexerciseId}`) haelt seine Antwort bis zu
    240 s zurueck, damit die Loesung noch im Tool-Fenster von ElevenLabs
    ankommt. Die hostweite Zeitgrenze liegt bei 30 s — sie wuerde diesen
    Long-Poll nach 30 s mit `504 request_timeout` abschneiden. Genau das
    verhindert Regel Z: Ein 4xx/5xx gilt bei ElevenLabs als **Tool-Fehler** und
    nimmt den Failure-Path, obwohl die Auskunft `pending` korrekt und verwertbar
    gewesen waere.

    Deshalb nimmt die Schicht eine Ausnahmeliste je Pfad entgegen. Sie ist
    ausdruecklich eng: `app/main.py` traegt genau die Long-Poll-Route ein, mit
    der Wartegrenze der Regel Z plus einem kleinen Zuschlag fuer den Rest des
    Requests. Alles andere behaelt die hostweite Grenze. Ein Pfad **ohne**
    Eintrag kann hier also nicht laenger warten als bisher.

    Bis Auftrag 21 nannte dieser Text „einen spaeteren OCR-Provider" als
    Beispiel fuer langes Warten. OCR liegt seit Auftrag 18 im Schwesterbaum; das
    lange Warten ist jetzt der Long-Poll.
    """

    def __init__(
        self,
        app: ASGIApp,
        timeout_seconds: float,
        pfadgrenzen: Mapping[str, float] | None = None,
    ) -> None:
        self.app = app
        self.timeout_seconds = timeout_seconds
        self.pfadgrenzen: Mapping[str, float] = pfadgrenzen or {}
        #: Dieselbe Uebersetzung wie im Agent-Realm: Die Ausnahmeliste kommt aus
        #: den Routenschablonen, und die Long-Poll-Route traegt seit Auftrag 29
        #: einen Pfadparameter. Ein Mengenvergleich haette ihre Ausnahme nicht
        #: mehr gefunden — der Long-Poll waere nach der hostweiten Grenze mit
        #: `504 request_timeout` abgeschnitten worden, also mit genau dem
        #: Tool-Fehler, den Regel Z verhindert.
        self._muster = Pfadmuster(self.pfadgrenzen)

    def grenze_fuer(self, pfad: str) -> float:
        """Die geltende Zeitgrenze eines Pfads.

        `max` und nicht schlicht der Eintrag: Eine Ausnahme darf die Grenze nur
        **anheben**. Waere sie in einem Deployment kleiner als die hostweite
        Grenze konfiguriert, wuerde sie sonst still zur Verschaerfung.
        """
        schablone = self._muster.treffer(pfad)
        if schablone is None:
            return self.timeout_seconds
        return max(self.pfadgrenzen[schablone], self.timeout_seconds)

    async def __call__(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = False

        async def tracking_send(message) -> None:  # type: ignore[no-untyped-def]
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            async with asyncio.timeout(self.grenze_fuer(scope.get("path", ""))):
                await self.app(scope, receive, tracking_send)
        except TimeoutError:
            request_id = get_request_id()
            logger.warning(
                "request timeout",
                extra={
                    "event": "request_timeout",
                    "request_id": request_id,
                    "error_code": ErrorCode.REQUEST_TIMEOUT.value,
                    "path": scope.get("path", ""),
                },
            )
            if started:
                # Die Antwort lief schon: nachtraeglich laesst sich der Status
                # nicht mehr aendern. Verbindung beenden statt Muell anzuhaengen.
                return
            response = error_response(ErrorCode.REQUEST_TIMEOUT, request_id, 504)
            await response(scope, receive, send)


def to_host_error(exc: BaseException) -> HostError:
    """Bildet eine unerwartete Ausnahme auf den Fehlervertrag ab.

    Alles Unbekannte wird `internal_error`. Der urspruengliche Text wird bewusst
    verworfen — er koennte Dateipfade, Providermeldungen oder Nutzdaten tragen.
    """
    if isinstance(exc, HostError):
        return exc
    return HostError(ErrorCode.INTERNAL_ERROR)
