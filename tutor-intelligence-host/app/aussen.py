"""**Der aeussere Weg.** Was von ausserhalb dieser Maschine erreichbar ist.

```text
GET  /get-solution/{subexerciseId}   Oracle    erreichbar, mit Secret
POST /save-solution                  Oracle    erreichbar, mit Secret
GET  /symbol-classes                 Oracle    erreichbar, mit Secret
alles andere                                   404, ununterscheidbar
```

## Die Eigenschaft, die diese Datei traegt (Auftrag 31 §2.2)

> **Von aussen ist genau der Agent-Realm erreichbar. Der Client-Realm ist von
> aussen nicht ungeschuetzt, sondern nicht vorhanden.**

Der Grund ist nicht Sparsamkeit. `POST /api/exercises` startet einen
**Vision-Lauf**: Er kostet Geld und verlangt keinen Nachweis, wer ruft. `user_id`
ist auf diesem Weg `None`, der Kostendeckel je Nutzer greift dort also nicht, und
der Zaehlschluessel der Ratengrenze ist die adressierte Ressource, nicht der
Aufrufer. Auf `127.0.0.1` ist das richtig und harmlos. Zeigt eine oeffentliche
Adresse darauf, ist es eine unauthentifizierte Route, die auf Zuruf Geld ausgibt.

Der Client braucht die oeffentliche Adresse nicht: Er laeuft auf demselben
Rechner und spricht ueber `127.0.0.1`. Oeffentlich erreichbar sein muss nur, was
die ElevenLabs-Infrastruktur server-zu-server ruft — die zwei Agent-Routen.

## Warum die Zusicherung **hier** liegt und nicht im Tunnel

Eine Tunnelregel ist keine Zusicherung dieses Projekts. Sie steht in einer
Konfiguration, die niemand testet, die beim naechsten Tunnel neu geschrieben wird
und die kein Test rot machen kann. Was hier steht, ist Code: Es laesst sich
anfahren, es laesst sich brechen, und wenn es bricht, wird eine Suite rot.

## Der Mechanismus: **ein Prozess, zwei Zugaenge**

`app/server.py` startet zwei Listener auf **einer** gebauten App:

```text
127.0.0.1:8080   application            Client-Realm + Agent-Realm   (der Browser)
127.0.0.1:8081   AussenTor(application) nur der Agent-Realm          (der Tunnel)
```

Eine App, eine Datenbank, ein Kostendeckel, ein Ratengrenzenzaehler. Zwei
getrennte Prozesse haetten zwei Zaehler und zwei Verbindungen; zwei getrennte
Apps zusaetzlich zwei Zustaende. Der Unterschied zwischen innen und aussen ist
allein die **Steckdose**, an der eine Anfrage ankommt — und genau das ist die
Unterscheidung, die eine Maschine treffen kann.

## Was `AussenTor` durchlaesst — und woher es die Menge nimmt

Aus der **gebauten App**, in zwei Schritten, deren Schnittmenge gilt:

1. jede registrierte Route, deren Endpunktfunktion in `app/oracle/router_agent.py`
   definiert ist (dieselbe Zugehoerigkeitsregel wie `geschuetzte_pfade()`: was in
   dieser Datei steht, ist Agent-Realm);
2. davon nur die, die das Shared Secret wirklich verlangen — also ohne die
   Eintraege aus `AGENT_REALM_AUSNAHMEN`.

Damit gilt die schaerfere Aussage: **Alles, was von aussen erreichbar ist,
verlangt das Secret.** Eine Ausnahme vom Secret bleibt auf `127.0.0.1`; wer sie
eintraegt, oeffnet damit nichts nach aussen.

Eine Client-Route, die morgen jemand hinzufuegt, faellt von selbst darunter: Sie
steht in `router_client.py`, ist also in Schritt 1 nicht dabei, und `AussenTor`
antwortet ihr mit 404.

## Die eine Luecke, die eine Pfadpruefung offen laesst — und wie sie zu ist

`AussenTor` entscheidet **vor** dem Routing und kann nur den Pfad ansehen. Legte
jemand eine Client-Route unter einen Pfad, den ein Agent-Muster trifft
(`/get-solution/{exerciseId}` im Client-Router), kaeme sie durch das Tor und
Starlette routete sie — der Client-Router wird zuerst eingebunden — an den
**Client**-Handler. Umgekehrt fienge eine Client-Route `/{alles:path}` die
Agent-Pfade ab.

Deshalb prueft `pruefe_realmgrenze()` beim Start **beide** Richtungen und bricht
ab. Das ist keine Vorsichtsmassnahme gegen Boeswilligkeit, sondern gegen die
naechste Route, die jemand in guter Absicht anlegt.

**Auch den naheliegendsten Fall — seit Auftrag 37.** Eine Client-Route mit exakt
demselben Pfad wie eine Agent-Route (damals `POST /reconsult` im Client-Router) sah die
Pruefung bis dahin nicht: Die Innenmenge war als „alles, was nicht aussen steht"
gebildet und verlor den Pfad dadurch. Beide Mengen folgen jetzt der
Zugehoerigkeit der Route (`innen_erreichbare_pfade()`).

**And every other case — since order 37a.** The check no longer holds
templates against each other as samples of themselves; it intersects the
language the gate lets through with the language each non-agent route takes
(`app/core/path_overlap.py`) and names a concrete witness path. Crossed
parameters (REVIEW-37, C-1) and a trailing newline — Starlette's `$` — were the
two cases the samples could not see.

## Since order 43: three realms, three doors

```text
127.0.0.1:8080   application                 client realm + agent realm   (the browser)
127.0.0.1:8081   AussenTor(application)      the agent realm only         (the tunnel)
127.0.0.1:8082   the admin gate(application) the admin realm only         (the console)
```

The third door is built from the class in this file (`app/admin/gate.py`), and
the start check asks its question a second time, for the second gate
(`_pruefe_admin_grenze`): three sets, pairwise disjoint, **one** normal form.
Nothing in this order widens what the outer way offers — it is still exactly the
two agent routes, and the admin routes fall under "everything else: 404" like
any client route.

## Was von aussen **nicht** erreichbar ist — und warum auch `/health`

`/health/live` und `/health/ready` bleiben drinnen. `/health/ready` nennt
`agentRealm: "configured" | "generated"`, `oracleBranch`, `environment` und die
Gruende einer fehlenden Bereitschaft. Das ist eine Aussage ueber die Sicherheit
und die Kostenlage dieses Hosts; sie gehoert dem Betreiber und nicht dem offenen
Netz. Ein Fremder, der `"agentRealm": "generated"` liest, weiss, dass das Secret
erraten werden kann statt gebrochen werden zu muessen.

Die ElevenLabs-Infrastruktur braucht `/health` nicht — sie ruft zwei Werkzeuge.
Der Betreiber prueft die Bereitschaft dort, wo er ohnehin steht: auf
`127.0.0.1`. Ein Healthcheck, der nur von aussen ginge, waere ein Grund; es gibt
ihn nicht.

## Die Ablehnung sagt nichts

Eine geblockte Route und eine Route, die es nie gab, enden in **derselben**
Antwort: 404, `not_found`, derselbe Umschlag, dieselben Kopfzeilen — und
dieselbe, die eine Agent-Route ohne gueltiges Secret liefert. Wer von aussen
klopft, lernt weder, dass es `POST /api/exercises` gibt, noch, dass sein Secret
falsch war statt fehlend.

**Was bleibt und benannt ist:** die Antwortzeit. Eine Ablehnung im Tor ist
messbar schneller als eine Anfrage, die durch die Kette laeuft. Ueber eine
Tunnelstrecke im offenen Netz liegt der Unterschied unter der Streuung; als
Zusicherung wird er nicht behauptet.
"""

from __future__ import annotations

from typing import Any

from app.core.context import (
    REQUEST_ID_HEADER,
    sanitize_request_id,
    set_request_id,
)
from app.core.errors import STATUS
from app.core.ids import IdFactory, RandomIdFactory
from app.core.logging import get_logger
from app.core.middleware import (
    AGENT_REJECT_CODE,
    Pfadmuster,
    error_response,
    normalform,
)

logger = get_logger("tih.http")

#: Punktname des Moduls, in dem die Endpunktfunktionen des Agent-Realms stehen.
#:
#: **Die Zugehoerigkeit ist die Datei** und nicht ein Praefix im Pfad:
#: `/get-solution/{subexerciseId}` und `/save-solution` teilen keines — auch nicht
#: `/api`, das die **Client**-Routen tragen. Dieselbe Regel benutzt
#: `app/oracle/router_agent.geschuetzte_pfade()`, nur von der anderen Seite.
AGENT_MODUL = "app.oracle.router_agent"

#: Dotted name of the module in which the endpoint functions of the **admin
#: realm** stand (order 43 §2). The same rule as `AGENT_MODUL`: membership is the
#: file, not a prefix in the path.
ADMIN_MODUL = "app.admin.router"

#: Module, deren Routen das Rahmenwerk selbst mitbringt (`/docs`, `/openapi.json`).
#:
#: Sie gehoeren keinem Realm und sind von aussen ebenso wenig erreichbar wie
#: `/health` — ein Schemadokument beschreibt jede Route, die es gibt.
RAHMENWERK_PRAEFIX = "fastapi"


class RealmUeberschneidungError(RuntimeError):
    """Ein Pfad des Client-Realms reicht in den Agent-Realm hinein oder umgekehrt.

    Ein Startabbruch und keine Warnung, aus demselben Grund wie bei der
    Zeitstaffel und der Ausnahmeliste: `AussenTor` entscheidet nach dem Pfad und
    **vor** dem Routing. Ueberschneiden sich die beiden Mengen, ist die Aussage
    „von aussen ist genau der Agent-Realm erreichbar" nicht mehr wahr — und zwar
    still, ohne dass eine Antwort anders aussaehe.
    """


class AeussererWegError(RuntimeError):
    """Der aeussere Weg ist unzulaessig konfiguriert.

    Heute genau ein Fall: innerer und aeusserer Port sind derselbe. Ein
    Startabbruch und keine Warnung, weil die Zahl, die hier falsch steht, den
    Unterschied zwischen „zwei Routen im Netz" und „der ganze Client-Realm im
    Netz" traegt.

    Die Pruefung selbst steht in `Settings.check_aeusseren_weg()`; dort steht
    auch, warum sie kein `model_validator` ist — der haette das Agent-Secret in
    die Fehlermeldung geschrieben.
    """


class LeererAussenwegError(RuntimeError):
    """Der aeussere Weg boete keine einzige Route an.

    Dieselbe Fehlerklasse, die dieses Projekt achtmal getroffen hat: Eine Menge
    wird leer, und die Zusicherung darueber sieht weiter gruen aus. Ein Tor, das
    nichts durchlaesst, ist sicher und nutzlos — und es faellt erst auf, wenn ein
    Werkzeug in ElevenLabs 404 meldet.
    """


class AdminRealmMismatchError(RuntimeError):
    """The admin realm the key check covers is not the admin realm the app has.

    Two cases, both a start abort. A route stands in `app/admin/router.py` and is
    **not** in the path set the key check was built from — it would be served
    without the key. Or the path set names routes and the built app has none of
    them — then the check below would be a statement about the empty set, the
    eleven-times mistake of this project in a twelfth place.
    """


def routeneintraege(app: Any) -> list[tuple[str, str]]:
    """`(Pfad, Modul)` je registrierter Route der gebauten App.

    Der Abstieg geht ueber `routes` **und** `original_router`, mit Zyklusschutz
    ueber die Objektidentitaet: FastAPI haengt eingebundene Router nicht als
    flache Liste ein, sondern als Knoten mit eigenen `routes`. Wer `app.routes`
    naiv liest, sieht vier Doku-Routen und keine einzige eigene.

    Dieselbe Bauform steht in `tests/routen.py`, die zusaetzlich Methoden und
    Antwortmodelle sammelt. Dass beide dieselbe Pfadmenge finden, haelt
    `tests/integration/test_aussenweg.py` fest — zwei Abstiege, die
    auseinanderlaufen koennten, waeren zwei Wahrheiten.
    """
    gefunden: list[tuple[str, str]] = []
    offen: list[Any] = list(app.routes)
    gesehen: set[int] = set()
    while offen:
        eintrag = offen.pop()
        if id(eintrag) in gesehen:
            continue
        gesehen.add(id(eintrag))
        funktion = getattr(eintrag, "endpoint", None)
        pfad = str(getattr(eintrag, "path", "") or "")
        if funktion is not None and pfad:
            gefunden.append((pfad, str(getattr(funktion, "__module__", ""))))
        offen.extend(getattr(eintrag, "routes", []) or [])
        original = getattr(eintrag, "original_router", None)
        if original is not None:
            offen.append(original)
    return gefunden


def _geht_nach_aussen(modul: str, pfad: str, geschuetzt: frozenset[str]) -> bool:
    """Gehoert **diese Route** zum aeusseren Weg? Die eine Regel fuer beide Mengen.

    Gefragt wird nach der Route — Modul **und** Pfad — und nicht nach dem Pfad
    allein: Sie steht im Agent-Router, und ihr Pfad verlangt das Secret.
    """
    return modul == AGENT_MODUL and pfad in geschuetzt


def aussen_erreichbare_pfade(app: Any) -> frozenset[str]:
    """Die Pfade, die der aeussere Weg durchlaesst — aus der **gebauten App**.

    Schnittmenge zweier abgeleiteter Mengen (Modulkopf): die Routen des
    Agent-Routers und die Pfade, die das Secret verlangen. Keine Liste, die
    jemand pflegt — eine gepflegte waere die Stelle, an der die Trennung eines
    Tages stillschweigend zerfaellt.
    """
    geschuetzt: frozenset[str] = getattr(app.state, "agent_realm_paths", frozenset())
    return frozenset(
        pfad for pfad, modul in routeneintraege(app) if _geht_nach_aussen(modul, pfad, geschuetzt)
    )


def innen_erreichbare_pfade(app: Any) -> frozenset[str]:
    """Alles, was **nicht** ueber den aeusseren Weg geht: der Client-Realm im weiten Sinn.

    Also jede eigene Route, die keine geschuetzte Agent-Route ist —
    `/health/*` eingeschlossen und eine etwaige Agent-Route ohne Secret
    ebenfalls. Der Name folgt der Sache: Was hier steht, ist auf `127.0.0.1`
    erreichbar und sonst nirgends.

    Die Doku-Routen des Rahmenwerks bleiben draussen; sie haben keinen Realm und
    sind ueber `TIH_DOCS_ENABLED` ohnehin abschaltbar. Von aussen erreichbar sind
    sie trotzdem nicht — `AussenTor` laesst nur die Menge oben durch.

    ## Die Menge folgt der Zugehoerigkeit, nicht der Abwesenheit (Auftrag 37 §5)

    Bis Auftrag 37 stand hier `pfad not in aussen`: innen war, was **nicht**
    aussen stand. Damit zog die Menge genau die Pfade ab, um die es der
    Startpruefung geht. Eine Client-Route mit **exakt demselben Pfad** wie eine
    Agent-Route war nie in `innen`, wurde nie verglichen — und von aussen
    antwortete mit gueltigem Secret der Client-Handler mit 200
    (`ABNAHME-31a-2026-09-10.md` §3, F5, vom Architekten reproduziert).
    Die offensichtlichste Ueberschneidung war die einzige, die die Pruefung
    nicht sehen **konnte**.

    Jetzt entscheidet je Route dieselbe Regel wie fuer die Aussenmenge
    (`_geht_nach_aussen`), und die beiden Mengen duerfen sich im Pfad
    **ueberschneiden** — das ist nicht mehr ein Zustand, den die Konstruktion
    ausschliesst, sondern der Befund, den `pruefe_realmgrenze()` meldet.
    """
    geschuetzt: frozenset[str] = getattr(app.state, "agent_realm_paths", frozenset())
    # Since order 43 there are three realms, and "everything that is not outside"
    # would swallow the third: an admin route is neither. It is left out by the
    # same kind of rule — the route, module **and** path — and not by its prefix.
    admin: frozenset[str] = getattr(app.state, "admin_realm_paths", frozenset())
    return frozenset(
        pfad
        for pfad, modul in routeneintraege(app)
        if not _geht_nach_aussen(modul, pfad, geschuetzt)
        and not _is_admin_route(modul, pfad, admin)
        and not modul.startswith(RAHMENWERK_PRAEFIX)
    )


def _is_admin_route(modul: str, pfad: str, admin: frozenset[str]) -> bool:
    """Does **this route** belong to the admin realm? Module and path, as above."""
    return modul == ADMIN_MODUL and pfad in admin


def admin_erreichbare_pfade(app: Any) -> frozenset[str]:
    """The paths the admin door lets through — from the **built app** (order 43 §2).

    The third set, built exactly like the first: the routes of the admin router,
    intersected with the paths the key check covers (`app.state.admin_realm_paths`,
    derived by `app/main.py` from the same router). No list that someone keeps.
    """
    admin: frozenset[str] = getattr(app.state, "admin_realm_paths", frozenset())
    return frozenset(
        pfad for pfad, modul in routeneintraege(app) if _is_admin_route(modul, pfad, admin)
    )


def pruefe_realmgrenze(app: Any) -> None:
    """Kein Pfad reicht in den anderen Realm hinein — in **beide** Richtungen.

    `AussenTor` sieht nur den Pfad, denn es entscheidet vor dem Routing.
    Ueberschneiden sich die Mengen, faellt die Zusicherung still:

    **Hinrichtung.** Eine Client-Route `/get-solution/{exerciseId}` traefe das
    Agent-Muster, kaeme durch das Tor — und Starlette routete sie an den
    Client-Handler, weil der Client-Router zuerst eingebunden wird. Eine
    Client-Route von aussen erreichbar, ohne dass eine Zeile danach aussieht.

    **Rueckrichtung.** Eine Client-Route `/{alles:path}` faengt jeden Agent-Pfad
    ab. Das Tor liesse ihn durch, und beantwortet wuerde er vom Client-Realm —
    mit CORS und ohne Secret.

    ## How it checks — since order 37a: the languages are intersected

    Until order 37a the templates of one side were held against the patterns
    of the other, each template standing in as its own concrete case. That
    finds an overlap only when one template, read as a string, lies in the
    other's language. Four times the property below did not hold, and the
    fourth case showed why it cannot: a client route `/{bereich}/sub_{nummer}`
    has literals where `/get-solution/{subexerciseId}` has parameters and vice
    versa, neither template lies in the other's language — and from outside,
    with the secret, `GET /get-solution/sub_beispiel` was answered by the
    client handler with 200 while the start stayed silent (REVIEW-37, C-1;
    reproduced by the architect). A fifth sample form would have been a fifth
    filter.

    Now, for every route that does **not** go outside and every gate template,
    `Pfadmuster.shared_paths()` intersects the two languages exactly — the
    gate's (`normalform`, then `fullmatch`) and the router's (`match`, where
    `$` also takes a final newline) — and returns a concrete witness path if
    the intersection is not empty. The witness is confirmed by the gate's own
    patterns and the route's own regex before it is reported. The mechanism,
    its limits and why a finite alphabet is exact: `app/core/path_overlap.py`.

    Three consequences, stated because they are wider than before:

    * **Both directions are one question.** "A client route in the agent
      pattern" and "a catch-all client route over agent paths" are the same
      condition — a path the gate lets through and a non-agent route takes.
    * **The framework's routes count.** `/openapi.json` and `/docs` are
      answered by FastAPI, not by the agent realm; an agent template that
      covered them would open them to the outside. They are checked like any
      other route (`innen_erreichbare_pfade()` still leaves them out; it names
      the client realm, not what may answer).
    * **An unknown convertor stops the start** (`UncheckablePathShapeError`)
      instead of being skipped.

    ## Die Eigenschaft, die diese Funktion mit dem Tor teilt (Auftrag 31a §3)

    > **Ueber jede Route der gebauten App sagen das Tor und diese Pruefung
    > dasselbe.** Was das Tor durchlaesst, hat sie gesehen; was sie nicht
    > gesehen hat, laesst das Tor nicht durch.

    Bis Auftrag 31a galt das nicht. Das Tor und `AgentRealmMiddleware` streiften
    einen abschliessenden Schraegstrich ab, **bevor** sie verglichen; diese
    Funktion hielt die Schablonen unnormalisiert gegeneinander. Eine Client-Route
    `GET /get-solution/{exerciseId}/` traf `^/get-solution/[^/]+$` deshalb nicht
    — hier keine Ueberschneidung, kein Abbruch. Zur Laufzeit liess das Tor
    `/get-solution/sub_1/` durch (gestrippt: Agentpfad), die Secret-Pflicht
    griff, die CORS-Schicht wurde umgangen, und Starlette routete den
    **ungestrippten** Pfad an den **Client**-Handler: 200 von aussen
    (Host-Review 31, B-2; vom Architekten reproduziert).

    Der Befund war nicht der Schraegstrich, sondern dass es **zwei** Stellen
    gab, an denen entschieden wurde, was ein Pfad ist. Seit 31a gibt es eine:
    `Pfadmuster` normalisiert jede Schablone beim Uebersetzen und jeden
    gefragten Pfad beim Vergleichen (`app/core/middleware.normalform`). Tor,
    Realm-Middleware, Zeitgrenzen-Ausnahme und diese Pruefung leiten ihre
    Normalform damit aus derselben Stelle ab — es gibt keine zweite mehr, an
    der jemand „auch noch normalisieren" muesste.

    Gehalten wird das nicht als Absprache, sondern als Nachweis ueber die
    **gebaute App**: `tests/integration/test_aussenweg.py`
    (`TestTorUndStartpruefungSagenDasselbe`) fragt fuer jede Route jeden
    Probepfad zweimal — einmal das echte Tor, einmal Starlettes Routing — und
    verlangt, dass beide Antworten zusammenpassen.
    """
    aussen = aussen_erreichbare_pfade(app)
    if not aussen:
        raise LeererAussenwegError(
            "Der aeussere Weg boete keine einzige Route an. Entweder findet der "
            "Routenabstieg nichts mehr, oder der Agent-Realm hat keine "
            "geschuetzte Route — beides macht die Zusicherung ueber ihn zu einer "
            "Aussage ueber die leere Menge."
        )
    gate = Pfadmuster(aussen)
    geschuetzt: frozenset[str] = getattr(app.state, "agent_realm_paths", frozenset())
    answering = sorted(
        {
            pfad
            for pfad, modul in routeneintraege(app)
            if not _geht_nach_aussen(modul, pfad, geschuetzt)
        }
    )
    overlaps = [
        (pfad, schablone, witness)
        for pfad in answering
        for schablone, witness in gate.shared_paths(pfad)
    ]

    hinein = sorted({pfad for pfad, _, _ in overlaps})
    heraus = sorted({schablone for _, schablone, _ in overlaps})
    if overlaps:
        witnesses = "; ".join(
            f"{witness!r} passes the gate as {schablone} and is routed to {pfad}"
            for pfad, schablone, witness in overlaps
        )
        raise RealmUeberschneidungError(
            f"Die Realms ueberschneiden sich im Pfad. Von innen in den "
            f"Agent-Realm hinein: {hinein}. Vom Agent-Realm in den Client-Realm "
            f"heraus: {heraus}. `AussenTor` entscheidet vor dem Routing und kann "
            f"nur den Pfad ansehen — bei einer Ueberschneidung waere die Zusage "
            f"„von aussen ist genau der Agent-Realm erreichbar\" nicht mehr wahr. "
            f"Witnesses: {witnesses}."
        )
    _pruefe_admin_grenze(app)


def _pruefe_admin_grenze(app: Any) -> None:
    """The second gate question: **three** realms, pairwise disjoint (order 43 §2).

    With two realms there was one gate and therefore one question — a path the
    outer gate lets through and a non-agent route takes. With three there are two
    gates and two questions; the client realm has no gate of its own, so every
    pair is covered by one of them, in both directions:

    | Pair | Asked by |
    |---|---|
    | agent / client | the agent gate against every non-agent route (above) |
    | agent / admin | the agent gate against the admin routes (above: they are non-agent
      routes) **and** the admin gate against the agent routes (here) |
    | admin / client | the admin gate against every non-admin route (here) |

    **The same normal form, by construction.** The admin gate is a `Pfadmuster`
    like the outer one, and the question is put by the same
    `Pfadmuster.shared_paths()` — which intersects the language the gate lets
    through with the language each route takes (`app/core/path_overlap.py`).
    There is no second place at which a path is normalized for the third set;
    the six known divergence cases are driven against it in
    `tests/integration/test_admin_realm.py`.

    What the overlap would mean, in both directions: a client route the admin
    gate lets through is a client handler **behind the admin door** — with the
    CORS layer of the client realm and without anybody having decided that. An
    admin route that catches a client or agent path is claimed by the key check,
    and the inner listener answers 404 for a route that exists.

    An app without `admin_realm_paths` in its state has no admin realm declared,
    and nothing is asked: the rule is proven on stub apps that know two realms.
    """
    declared: frozenset[str] = getattr(app.state, "admin_realm_paths", frozenset())
    routes = routeneintraege(app)

    uncovered = sorted({pfad for pfad, modul in routes if modul == ADMIN_MODUL} - declared)
    if uncovered:
        raise AdminRealmMismatchError(
            f"Routes of {ADMIN_MODUL} that the key check does not cover: {uncovered}. "
            f"Every route of the admin router demands the key; the path set is "
            f"derived from that router and must contain them all."
        )
    if not declared:
        return
    admin = admin_erreichbare_pfade(app)
    if not admin:
        raise AdminRealmMismatchError(
            f"The key check covers {sorted(declared)}, but the built app has none "
            f"of these routes in {ADMIN_MODUL}. Either the route descent finds "
            f"nothing any more or the router is not included — both turn the "
            f"disjointness below into a statement about the empty set."
        )

    gate = Pfadmuster(admin)
    answering = sorted(
        {pfad for pfad, modul in routes if not _is_admin_route(modul, pfad, declared)}
    )
    overlaps = [
        (pfad, schablone, witness)
        for pfad in answering
        for schablone, witness in gate.shared_paths(pfad)
    ]
    if overlaps:
        witnesses = "; ".join(
            f"{witness!r} passes the admin gate as {schablone} and is routed to {pfad}"
            for pfad, schablone, witness in overlaps
        )
        raise RealmUeberschneidungError(
            f"The realms overlap in the path. Routes outside the admin realm that "
            f"reach into it: {sorted({pfad for pfad, _, _ in overlaps})}. Admin "
            f"templates they meet: {sorted({schablone for _, schablone, _ in overlaps})}. "
            f"The admin gate and the key check decide before routing and see the "
            f"path alone — with an overlap, 'the admin door offers exactly the "
            f"admin realm, and the other doors none of it' is no longer true. "
            f"Witnesses: {witnesses}."
        )


class AussenTor:
    """Die ASGI-Huelle, hinter der von aussen genau der Agent-Realm liegt.

    Sie steht **vor** der gesamten Middlewarekette der App: Was sie ablehnt,
    erreicht weder das Routing noch die CORS-Schicht noch einen Handler. Eine
    abgelehnte Anfrage bekommt deshalb ihre Request-ID hier — die Kette, die sie
    sonst vergibt, laeuft fuer sie nie.

    **Kein Zustand, keine zweite Wahrheit.** Das Tor entscheidet nach einer
    Pfadmenge, die es aus der gebauten App liest; es haelt keinen Zaehler, keine
    Sitzung und keine Verbindung. Kostendeckel, Ratengrenze und Datenbank sind
    dieselben wie auf dem inneren Weg, weil es dieselbe App ist.
    """

    def __init__(
        self,
        app: Any,
        *,
        erlaubte_pfade: frozenset[str],
        id_factory: IdFactory | None = None,
        log_event: str = "aussenweg_rejected",
        log_reason: str = "not_in_agent_realm",
    ) -> None:
        self.app = app
        self._erlaubt = Pfadmuster(erlaubte_pfade)
        self._pfade = frozenset(erlaubte_pfade)
        self._ids = id_factory or RandomIdFactory()
        # What a rejection is called **in the log** — never in the answer. Since
        # order 43 a second door is built from this class (`app/admin/gate.py`),
        # and a knock at the admin door must not read like one at the tunnel.
        # The answer itself stays the same for both, character for character.
        self._log_event = log_event
        self._log_reason = log_reason

    @property
    def pfade(self) -> frozenset[str]:
        """Was dieses Tor durchlaesst. Fuer Betriebsausgabe und Nachweis."""
        return self._pfade

    async def __call__(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        if scope["type"] == "lifespan":
            await self._eigener_lebenszyklus(receive, send)
            return
        if scope["type"] != "http":
            # Websockets gibt es in diesem Host nicht. Sie hier durchzureichen
            # hiesse, eine Tuer offenzulassen, die noch niemand gebaut hat.
            return
        # Roh in `Pfadmuster` hinein: Es normalisiert selbst, und zwar
        # **dieselbe** Normalform, aus der `pruefe_realmgrenze()` seine
        # Ueberschneidungspruefung baut (Auftrag 31a §3). Vorher stand hier ein
        # eigener Aufruf — und die Startpruefung hatte keinen.
        if scope.get("path", "") in self._erlaubt:
            await self.app(scope, receive, send)
            return
        await self._weise_ab(scope, receive, send)

    async def _eigener_lebenszyklus(self, receive, send) -> None:  # type: ignore[no-untyped-def]
        """Startup und Shutdown werden **nicht** durchgereicht.

        Beide Listener bedienen dieselbe App. Liefe der Lebenszyklus zweimal,
        wuerde die Datenbank zweimal geschlossen und der Shutdown der
        Fachmodule zweimal ausgeloest. Der innere Listener faehrt die App hoch
        und herunter; das Tor beantwortet die vier Nachrichten selbst.

        `app/server.py` setzt fuer den aeusseren Listener zusaetzlich
        `lifespan="off"` — Guertel und Hosentraeger, weil diese Datei auch
        alleine richtig sein soll.
        """
        while True:
            nachricht = await receive()
            if nachricht["type"] == "lifespan.startup":
                await send({"type": "lifespan.startup.complete"})
            elif nachricht["type"] == "lifespan.shutdown":
                await send({"type": "lifespan.shutdown.complete"})
                return

    async def _weise_ab(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        """Dieselbe Antwort wie eine Agent-Route ohne Secret. Wortgleich.

        Der Pfad steht im Log und nirgends sonst: Die Antwort selbst nennt weder
        ihn noch einen Grund. „Es gibt diese Route hier nicht" und „dein Secret
        stimmt nicht" duerfen sich von aussen nicht unterscheiden lassen —
        sonst waere die Ablehnung eine Auskunft ueber den Bauplan des Hosts.
        """
        # Hier ist die Normalisierung eine **Ausgabe**: Das Log nennt den Pfad
        # so, wie das Tor ihn verstanden hat. Sie entscheidet nichts.
        pfad = normalform(scope.get("path", ""))
        request_id = self._request_id(scope)
        set_request_id(request_id)
        logger.warning(
            self._log_event.replace("_", " "),
            extra={
                "event": self._log_event,
                "request_id": request_id,
                "error_code": AGENT_REJECT_CODE.value,
                "path": pfad,
                "reason": self._log_reason,
            },
        )
        antwort = error_response(AGENT_REJECT_CODE, request_id, STATUS[AGENT_REJECT_CODE])
        await antwort(scope, receive, send)

    def _request_id(self, scope) -> str:  # type: ignore[no-untyped-def]
        """Dieselbe Ableitung wie in `RequestContextMiddleware`.

        Eine uebernommene Kennung ist Fremdeingabe und laeuft durch dieselbe
        Pruefung; was sie nicht besteht, wird ersetzt statt abgelehnt.
        """
        gesucht = REQUEST_ID_HEADER.lower().encode("latin-1")
        roh: str | None = None
        for schluessel, wert in scope.get("headers", []):
            if schluessel.lower() == gesucht:
                roh = wert.decode("latin-1", errors="replace")
                break
        return sanitize_request_id(roh) or self._ids.new_id("req")


def aussen_app(app: Any) -> AussenTor:
    """Die aeussere ASGI-App zu einer gebauten inneren — mit beiden Startpruefungen.

    Sie wird von `app/server.py` gebaut und von den Nachweisen in
    `tests/integration/test_aussenweg.py` angefahren. Beide bekommen dasselbe
    Objekt: Ein Nachweis, der eine andere Huelle pruefte als der Betrieb
    benutzt, waere kein Nachweis.
    """
    pruefe_realmgrenze(app)
    return AussenTor(
        app,
        erlaubte_pfade=aussen_erreichbare_pfade(app),
        id_factory=getattr(app.state, "id_factory", None),
    )


__all__ = [
    "ADMIN_MODUL",
    "AGENT_MODUL",
    "AdminRealmMismatchError",
    "AeussererWegError",
    "AussenTor",
    "LeererAussenwegError",
    "RealmUeberschneidungError",
    "admin_erreichbare_pfade",
    "aussen_app",
    "aussen_erreichbare_pfade",
    "innen_erreichbare_pfade",
    "pruefe_realmgrenze",
    "routeneintraege",
]
