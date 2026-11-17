"""Die Routenmengen einer gebauten App — aus `app.routes`, mit Untergrenze.

## Warum es diese Datei gibt

`tests/baum.py` sichert die **Dateimengen** des Hosts, `tests/grundmengen.py` die
**Kennungsmengen** des Testbaums. Hier fehlte die dritte: die **Routenmenge**
einer gebauten App.

Drei Zusicherungen des Hosts laufen darüber, und alle drei sind
Abwesenheitsprüfungen — über einer leeren Routenmenge wären sie still grün:

| Prüfung | Frage |
|---|---|
| `tests/integration/test_realm_grenze.py` | Verlangt **jede** Agent-Route das Secret? |
| `tests/oracle/test_invariante_s_routen.py` | Trägt **keine** Nicht-Agent-Route Lösungsinhalt? |
| `tests/contract/test_kein_transkript_ueber_http.py` | Liefert **kein** Endpunkt ein Transkript? |

Und die Menge kann wirklich leer werden, ohne dass etwas kaputt aussieht: FastAPI
hängt eingebundene Router seit Starlette 1.x nicht als flache Liste ein, sondern
als `_IncludedRouter`-Knoten mit eigenen `routes`. Wer `app.routes` naiv liest,
sieht **vier** Routen — `/docs`, `/docs/oauth2-redirect`, `/openapi.json`,
`/redoc` — und keine einzige eigene. Genau das ist beim Bau von Auftrag 29a
zuerst passiert; die Untergrenze hat es gemeldet.

## Die Untergrenze ist Pflicht, nicht Kür

`registrierte_routen()` **verlangt** sie als Argument, so wie `tests/baum.sammle()`
sie verlangt. Eine Sammelstelle ohne Schranke ist die Form, in der dieses Projekt
siebenmal denselben Fehler hatte: Die Menge wird leer, der Test bleibt grün.

## Was hier ausdrücklich **nicht** steht

Keine Liste erwarteter Pfade. Wer eine Route hinzufügt, soll sie in den
Zusicherungen wiederfinden, ohne hier eine Zeile zu pflegen — sonst prüften die
Tests darüber wieder nur, dass zwei Listen übereinstimmen (Auftrag 29a §2.2).
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any

#: Modul der Endpunktfunktionen des Agent-Realms.
#:
#: **Die Zugehörigkeit ist die Datei**, nicht ein Präfix im Pfad: Die zwei
#: heutigen Agent-Routen (`/get-solution/{subexerciseId}`,
#: `/api/oracle/reconsult`) teilen kein gemeinsames Präfix, und eine
#: Namenskonvention wäre wieder etwas, an das jemand denken muss. Dieselbe Regel
#: benutzt `app/oracle/router_agent.geschuetzte_pfade()`, nur von der anderen
#: Seite: Was dort in der Datei steht, ist geschützt.
AGENT_MODUL = "app.oracle.router_agent"

#: Module of the endpoint functions of the **admin realm** (order 43 §2).
#:
#: The same rule as `AGENT_MODUL`: membership is the file. Since order 43 there
#: are three realms, and "everything that is not agent realm" no longer names
#: the client realm — it would swallow the console, whose routes show solutions
#: on purpose and are reachable from neither of the other two realms.
ADMIN_MODUL = "app.admin.router"

#: Module, deren Routen das Rahmenwerk selbst mitbringt (`/docs`, `/openapi.json`).
RAHMENWERK_PRAEFIX = "fastapi"


class LeereRoutenmengeError(AssertionError):
    """Die Routensammlung hat zu wenig gefunden, um eine Aussage zu tragen.

    `AssertionError` aus demselben Grund wie `UnplausibleGrundmengeError` in
    `tests/baum.py`: Nicht der Hostcode ist kaputt, sondern die Zusicherung über
    ihn ist keine mehr.
    """


@dataclass(frozen=True)
class Routeneintrag:
    """Eine registrierte Route der gebauten App."""

    #: Die Schablone, wie sie im Router steht: `/get-solution/{subexerciseId}`.
    pfad: str
    #: HTTP-Methoden, aufsteigend sortiert.
    methoden: tuple[str, ...]
    #: Punktname des Moduls, in dem die Endpunktfunktion definiert ist.
    modul: str
    #: Name der Endpunktfunktion.
    name: str
    #: `response_model` der Route, falls sie eines fuehrt.
    #:
    #: Der Client-Router serialisiert bewusst selbst (fuer `cache-control:
    #: no-store`) und traegt deshalb keines; sein Modell steht in seiner
    #: `ANTWORTMODELLE`-Zuordnung. `app/core/health.py` traegt eines. Beide Wege
    #: fuehrt `antwortmodell_von()` in
    #: `tests/oracle/test_invariante_s_routen.py` zusammen.
    antwortmodell: Any | None = None
    #: The model a route binds its JSON body to — `None` where it binds none
    #: (a `GET`, or a route that reads the raw body, like the upload). Since
    #: order 54: `tests/oracle/test_invariante_s.py` drives every client route
    #: with a body built from it, instead of a list that names the routes.
    body_model: Any | None = None

    @property
    def ist_agent_realm(self) -> bool:
        return self.modul == AGENT_MODUL

    @property
    def ist_admin_realm(self) -> bool:
        return self.modul == ADMIN_MODUL

    @property
    def ist_rahmenwerk(self) -> bool:
        return self.modul.startswith(RAHMENWERK_PRAEFIX)

    @property
    def ort(self) -> str:
        return f"{self.modul}.{self.name}"


#: What separates a route from its variant in a register key (order 54c).
VARIANT_SEPARATOR = "?"


def route_of(register_key: str) -> str:
    """The route a key of an `ANTWORTMODELLE` register belongs to.

    A key is a path — or, since order 54c, a path with a query: the same route
    asked in a way that changes **which model** answers
    (`/api/tutor/token?mode=text`). The route is what stands before the `?`.
    """
    return register_key.partition(VARIANT_SEPARATOR)[0]


def answer_variants(eintrag: Routeneintrag) -> dict[str, Any]:
    """The **further** answers of one route: `register key -> model`.

    Until order 54c every route of this host answered with one model, and the
    proofs of Invariante S asked for *the* model of a route. Since 54c the token
    route answers a text session with a second closed model. It stands in the
    router's own register under a key of the form `<path>?<query>`; this
    function reads those keys, so that a proof that walks the routes of the
    built app meets the second model too — and drives the second request.

    Empty for a route without variants, and for a module without a register
    (`app/core/health.py` carries `response_model=` instead).
    """
    register = getattr(importlib.import_module(eintrag.modul), "ANTWORTMODELLE", None)
    if not isinstance(register, dict):
        return {}
    return {
        key: model
        for key, model in register.items()
        if key.startswith(eintrag.pfad + VARIANT_SEPARATOR)
    }


def _body_model(route: Any) -> Any | None:
    """The model FastAPI binds the JSON body of this route to, if any."""
    field = getattr(route, "body_field", None)
    return None if field is None else field.field_info.annotation


def registrierte_routen(app: Any, *, mindestens: int) -> list[Routeneintrag]:
    """Jede Route der gebauten App — auch die aus eingebundenen Routern.

    Der Abstieg ist derselbe, den `endpunkte()` in
    `tests/contract/test_kein_transkript_ueber_http.py` seit Auftrag 27 fährt: über
    `routes` **und** `original_router`, mit Zyklusschutz über die Objektidentität.
    Er steht jetzt hier, damit es ihn nur einmal gibt.

    `mindestens` zählt die **eigenen** Routen, nicht die des Rahmenwerks: Die vier
    Doku-Routen sind auch dann da, wenn kein einziger eigener Router eingebunden
    wurde — sie mitzuzählen machte die Schranke stumm.
    """
    gefunden: list[Routeneintrag] = []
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
            gefunden.append(
                Routeneintrag(
                    pfad=pfad,
                    methoden=tuple(sorted(getattr(eintrag, "methods", set()) or set())),
                    modul=str(getattr(funktion, "__module__", "")),
                    name=str(getattr(funktion, "__name__", "")),
                    antwortmodell=getattr(eintrag, "response_model", None),
                    body_model=_body_model(eintrag),
                )
            )
        offen.extend(getattr(eintrag, "routes", []) or [])
        original = getattr(eintrag, "original_router", None)
        if original is not None:
            offen.append(original)

    eigene = [eintrag for eintrag in gefunden if not eintrag.ist_rahmenwerk]
    if len(eigene) < mindestens:
        raise LeereRoutenmengeError(
            f"Die Routensammlung fand {len(eigene)} eigene Routen, erwartet sind "
            f"mindestens {mindestens}. Entweder ist kein Router eingebunden, oder "
            f"der Abstieg ueber `routes`/`original_router` findet sie nicht mehr — "
            f"jede Zusicherung ueber dieser Menge waere still gruen. Gefunden: "
            f"{sorted(eintrag.ort for eintrag in eigene)}"
        )
    return gefunden


def agent_routen(app: Any, *, mindestens: int) -> list[Routeneintrag]:
    """Die Routen des Agent-Realms — **aus der App**, nicht aus einer Liste.

    Ausnahmen (`AGENT_REALM_AUSNAHMEN`) bleiben draussen: Sie sollen ausdrücklich
    kein Secret verlangen, und ein Test, der es von ihnen forderte, wäre die
    Umkehr der Umkehr.
    """
    from app.oracle.router_agent import AGENT_REALM_AUSNAHMEN

    gefunden = [
        eintrag
        for eintrag in registrierte_routen(app, mindestens=mindestens)
        if eintrag.ist_agent_realm and eintrag.pfad not in AGENT_REALM_AUSNAHMEN
    ]
    if len(gefunden) < mindestens:
        raise LeereRoutenmengeError(
            f"Nur {len(gefunden)} Agent-Routen gefunden, erwartet sind mindestens "
            f"{mindestens}. Ohne sie waere die Zusicherung, dass jede Agent-Route "
            f"das Secret verlangt, eine Aussage ueber die leere Menge."
        )
    return gefunden


def client_realm_routen(app: Any, *, mindestens: int) -> list[Routeneintrag]:
    """Jede Route, die **nicht** im Agent-Realm liegt und uns gehört.

    Das ist die Menge, über die Invariante S baulich geprüft wird: Alles, was
    nicht hinter dem Secret liegt, ist im Zweifel für einen Browser erreichbar und
    trägt eine CORS-Freigabe — `/health/*` eingeschlossen.

    **Since order 43: and not in the admin realm either.** The definition stays
    a complement — every route of ours that belongs to **no** keyed realm — so a
    route in a fourth file still falls in here without anyone thinking of it.
    What is taken out is exactly one module, and that this module really is
    closed to a browser is not assumed here but proven elsewhere:
    `tests/integration/test_admin_realm.py` drives every admin route over the
    inner and the outer way and demands the 404 of a path that exists nowhere.
    """
    gefunden = [
        eintrag
        for eintrag in registrierte_routen(app, mindestens=mindestens)
        if not eintrag.ist_agent_realm
        and not eintrag.ist_admin_realm
        and not eintrag.ist_rahmenwerk
    ]
    if len(gefunden) < mindestens:
        raise LeereRoutenmengeError(
            f"Nur {len(gefunden)} Nicht-Agent-Routen gefunden, erwartet sind "
            f"mindestens {mindestens}."
        )
    return gefunden


def admin_routen(app: Any, *, mindestens: int) -> list[Routeneintrag]:
    """The routes of the admin realm — **from the app**, not from a list.

    With a lower bound, like the two above: the proofs over this set are absence
    proofs ("no admin route answers without the key", "no admin route writes"),
    and over an empty set every one of them would be silently green.
    """
    gefunden = [
        eintrag
        for eintrag in registrierte_routen(app, mindestens=mindestens)
        if eintrag.ist_admin_realm
    ]
    if len(gefunden) < mindestens:
        raise LeereRoutenmengeError(
            f"Only {len(gefunden)} admin routes found, at least {mindestens} are "
            f"expected. Without them every assurance about the admin realm would "
            f"be a statement about the empty set."
        )
    return gefunden


__all__ = [
    "ADMIN_MODUL",
    "AGENT_MODUL",
    "VARIANT_SEPARATOR",
    "LeereRoutenmengeError",
    "Routeneintrag",
    "admin_routen",
    "agent_routen",
    "answer_variants",
    "client_realm_routen",
    "registrierte_routen",
    "route_of",
]
