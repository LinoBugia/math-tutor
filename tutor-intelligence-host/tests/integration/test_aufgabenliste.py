"""**Die Aufgabenliste** — `GET /api/exercise-list`, Auftrag 37.

## Die Eigenschaft, die alles andere bestimmt (§2.1)

> **Kein Feld dieser Antwort aendert sich, wenn eine Loesung geschrieben wird.**

Das ist Invariante S in ihrer schaerfsten Form, und sie ist **maschinell
pruefbar**: Antwort holen, eine Loesung schreiben, Antwort noch einmal holen —
zeichengleich. `TestDieListeAendertSichNichtWennGeloestWird` tut genau das, und
zwar mit **beiden** Schreibern: Modul B ueber `GET /get-solution/…` und Modul C
ueber `POST /reconsult` mit einer Revision.

Warum das staerker ist als jede Liste verbotener Feldnamen: Eine Namensliste
faengt die Namen, an die jemand gedacht hat. Ein `createdAt`, das still auf
„zuletzt bearbeitet" umgestellt wuerde, traegt denselben Namen wie heute und
sagt trotzdem, **dass** geloest wurde. Die Gleichheit zweier Antworten sieht es.

**Und die Gleichheit ist nicht leer.** Derselbe Test zeigt, dass der
Schreibvorgang wirklich stattfand und **beobachtbar** war: `sol_counter` steht
danach auf 2, und die Aufgabenansicht `GET /api/exercises/{exerciseId}` hat
sich veraendert — ihre `symbolClasses` sind gewachsen (die benannte Ausnahme
B-4). Ohne diese Gegenseite bewiese „zeichengleich" nur, dass nichts geschah.

## The property, restated by order 37a (A-1)

The test above solves only the **older** of two sheets. That catches an order
that pulls solved sheets forward and misses one that pushes them back — the
sheet is already at the back — and it never runs under the cap. REVIEW-37
§5.2 planted two such orders into the list query and the whole suite stayed
green. The architect restated the property, and this file now checks it in
that form:

> „Die ANTWORT ist zeichengleich — einschliesslich Reihenfolge und Abschnitt."
> (`37a-auflagen-aus-dem-review-37.md` §2)

`TestTheResponseIsByteIdenticalIncludingOrderAndCut` lays out four sheets
under a cap of three and writes at every position — the youngest, the middle,
the one at the cap and the one cut off —, each in a fresh host. The review's
two orders, and one order per remaining direction, stand as **planted
probes** that must turn that check red.

## Die Nutzerzuordnung (§2.4)

`user_id` ist auf dem Client-Weg heute `None`, und die Liste nennt deshalb jede
Aufgabe. `TestDieNutzerzuordnungFaelltAuf` haelt fest, dass das **auffaellt**,
sobald es nicht mehr stimmt — mit einer Gegenprobe, die die Ankunft einer
Nutzerkennung nachstellt und dabei rot wird.
"""

from __future__ import annotations

import json
import pathlib
import shutil
import sqlite3
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

import httpx
import pytest

from app.aussen import aussen_app
from app.core.config import Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import create_app
from app.oracle.aufgabe.contracts import AUFGABENLISTE_CONTRACT, AufgabenListe
from app.oracle.composition import get_oracle_module, install_oracle_module
from app.oracle.router_agent import ORACLE_RECONSULT_PATH, ORACLE_SOLUTION_PATH
from app.oracle.router_client import EXERCISE_LIST_PATH, EXERCISE_PATH, UPLOAD_EXERCISE_PATH
from app.storage.datenbank import Datenbank
from app.storage.inhalte import Inhalte
from app.storage.konfiguration import MAX_AUFGABENLISTE, ZEILEN, setze
from tests.conftest import JETZT, agent_headers, make_png, run_lifespan
from tests.oracle import builders
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import make_module

#: Die Felder eines Listeneintrags auf der Leitung — **abschliessend**.
#:
#: Dieselbe Menge fuehrt `tests/oracle/test_invariante_s_routen.py` als Teil von
#: `LISTENFELDER`. Hier steht sie ein zweites Mal, weil diese Datei den
#: **serialisierten Koerper** prueft und nicht das Modell: Was auf der Leitung
#: steht, muss dasselbe sein wie das, was das Schema verspricht.
EINTRAGSFELDER = frozenset({"exerciseId", "sourceFile", "createdAt", "subexerciseCount"})

#: Symbolklassen, die Modul A der Teilaufgabe gibt (`builders.modell_teilaufgabe`).
KLASSEN_AUS_A = (
    "gleichungen-und-ungleichungen",
    "zahlen-und-rechenoperationen",
    "stufe-mittelstufe",
)

#: Die Klasse, die **Modul B** ergaenzt. Sie steht nicht in `KLASSEN_AUS_A` —
#: sonst wuchse die Palette nicht, und der Nachweis, dass der Schreibvorgang
#: beobachtbar war, fiele leer aus.
KLASSE_AUS_B = "potenzen-und-wurzeln"

#: Die Klasse, die **Modul C** mit seiner Revision ergaenzt — aus demselben Grund
#: eine dritte.
KLASSE_AUS_C = "bruch-und-dezimalzahlen"

#: Werte der Zeile `exercise_list.max_entries`, die der Leser abweisen muss:
#: unter dem Bereich, ueber dem Rahmen, keine Zahl.
UNZULAESSIGE_OBERGRENZEN = ("0", str(MAX_AUFGABENLISTE + 1), "zwei")


def test_die_grundmengen_dieser_datei_sind_keine_null() -> None:
    """`tests/grundmengen.py` verlangt fuer jede Modulkonstante eine Schranke."""
    assert len(EINTRAGSFELDER) == 4
    assert len(KLASSEN_AUS_A) == 3
    assert len(UNZULAESSIGE_OBERGRENZEN) == 3
    assert KLASSE_AUS_B not in KLASSEN_AUS_A
    assert KLASSE_AUS_C not in (*KLASSEN_AUS_A, KLASSE_AUS_B)


def provider_mit_schreibern() -> RoutedProvider:
    """A legt eine Teilaufgabe an, B loest sie, C revidiert sie — alle drei ergaenzen."""
    return RoutedProvider(
        solver=builders.solver_output(symbol_classes=[KLASSE_AUS_B]),
        reconsult=builders.rueckfrage_output(
            response="Der dritte Schritt stimmt nicht; die Loesung ist berichtigt.",
            revised_solution=builders.solution(
                final_answer="$x = 2$ (berichtigt)", symbol_classes=[KLASSE_AUS_C]
            ),
        ),
    )


@pytest.fixture
def uhr_der_app() -> FixedClock:
    """Eine eigene Uhr, damit die Tests Aufgaben zu verschiedenen Zeiten anlegen koennen."""
    return FixedClock(JETZT)


@pytest.fixture
async def gebaute_app(
    settings: Settings, uhr_der_app: FixedClock, id_factory: SequenceIdFactory
) -> AsyncIterator[Any]:
    """Die App mit echtem Oracle-Modul — derselbe Aufbau wie in `test_aussenweg.py`."""
    app = create_app(settings, clock=uhr_der_app, id_factory=id_factory)
    install_oracle_module(
        app,
        make_module(
            settings, provider_mit_schreibern(), id_factory, app.state.datenbank, clock=uhr_der_app
        ),
    )
    async with run_lifespan(app):
        yield app


@pytest.fixture
async def client(gebaute_app: Any) -> AsyncIterator[httpx.AsyncClient]:
    """Innen, mit dem Agent-Secret als Vorgabe — es braucht beide Realms."""
    transport = httpx.ASGITransport(app=gebaute_app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://host.test", headers=agent_headers()
    ) as instanz:
        yield instanz


async def lade_hoch(client: httpx.AsyncClient, name: str = "blatt.png") -> str:
    """Ein Upload ueber die echte Client-Route. Liefert die Kennung der Aufgabe."""
    antwort = await client.post(
        UPLOAD_EXERCISE_PATH,
        params={"filename": name},
        content=make_png(16, 8),
        headers={"content-type": "image/png"},
    )
    assert antwort.status_code == 201, antwort.text
    return str(antwort.json()["exerciseId"])


async def liste(client: httpx.AsyncClient) -> httpx.Response:
    antwort = await client.get(EXERCISE_LIST_PATH)
    assert antwort.status_code == 200, antwort.text
    return antwort


def kennungen(antwort: httpx.Response) -> list[str]:
    return [eintrag["exerciseId"] for eintrag in antwort.json()["exercises"]]


# --- Kriterium 1: zeichengleich, mit dem Schreibvorgang dazwischen ---------------


class TestDieListeAendertSichNichtWennGeloestWird:
    """**Die Zusicherung des Auftrags** (§2.1, Kriterium 1).

    Since order 37a this class covers one direction only: it solves the older
    of two sheets, uncapped. Order and cut are checked by
    `TestTheResponseIsByteIdenticalIncludingOrderAndCut` below.
    """

    async def test_zeichengleich_nach_einem_solve_und_einer_revision(
        self, client: httpx.AsyncClient, gebaute_app: Any, uhr_der_app: FixedClock
    ) -> None:
        """Zwei Aufgaben, die **aeltere** wird geloest und revidiert.

        Die aeltere und nicht die juengste: Eine Liste, die nach „zuletzt
        bearbeitet" ordnete, schoebe sie nach dem Solve nach vorn. Mit nur einer
        Aufgabe waere eine solche Umordnung unsichtbar.
        """
        aeltere = await lade_hoch(client, "aeltere.png")
        uhr_der_app.advance(60)
        juengere = await lade_hoch(client, "juengere.png")
        teil = (await client.get(EXERCISE_PATH.format(exerciseId=aeltere))).json()[
            "subexercises"
        ][0]["subexerciseId"]

        vorher = await liste(client)
        ansicht_vorher = (await client.get(EXERCISE_PATH.format(exerciseId=aeltere))).json()

        # --- der Schreibvorgang: Modul B, dann Modul C mit Revision -------------
        uhr_der_app.advance(60)
        geloest = await client.get(ORACLE_SOLUTION_PATH.format(subexerciseId=teil))
        assert geloest.json()["status"] == "ready", geloest.text
        uhr_der_app.advance(60)
        revidiert = await client.post(
            ORACLE_RECONSULT_PATH,
            json=builders.rueckfrage_request_payload(subexerciseId=teil),
        )
        assert revidiert.json()["status"] == "answered", revidiert.text
        assert "solutionUpdate" in revidiert.json(), "Modul C hat nicht geschrieben"

        nachher = await liste(client)

        # Die Zusicherung: Byte fuer Byte dieselbe Antwort.
        assert nachher.content == vorher.content
        assert kennungen(vorher) == [juengere, aeltere]

        # --- und der Schreibvorgang war wirklich da und beobachtbar -------------
        inhalte = Inhalte(gebaute_app.state.datenbank)
        fassungen = inhalte.loesungen(teil)
        assert [f.origin for f in fassungen] == ["solver", "reconsult"]
        assert inhalte.teilaufgabe(teil).sol_counter == 2  # type: ignore[union-attr]

        ansicht_nachher = (await client.get(EXERCISE_PATH.format(exerciseId=aeltere))).json()
        klassen_vorher = ansicht_vorher["subexercises"][0]["symbolClasses"]
        klassen_nachher = ansicht_nachher["subexercises"][0]["symbolClasses"]
        assert klassen_vorher == list(KLASSEN_AUS_A)
        assert klassen_nachher == [*KLASSEN_AUS_A, KLASSE_AUS_B, KLASSE_AUS_C], (
            "Die Aufgabenansicht hat sich nicht veraendert — dann bewiese die "
            "Gleichheit der Liste nur, dass nichts geschrieben wurde."
        )

    async def test_auch_die_beispielaufgabe_mit_loesung_aendert_nichts(
        self, client: httpx.AsyncClient, gebaute_app: Any
    ) -> None:
        """Eine Fassung, geschrieben **ohne** Lauf und ohne Route — direkt in `solutions`.

        Der Weg ueber `Inhalte.schreibe_loesung()` ist derselbe, den der
        Saatbefehl und jeder Test benutzt. Auch er darf die Liste nicht bewegen.
        """
        builders.lege_teilaufgabe_an(gebaute_app.state.datenbank, teilaufgabe_id="sub_direkt")
        vorher = await liste(client)

        builders.lege_loesung_an(gebaute_app.state.datenbank, teilaufgabe_id="sub_direkt")
        Inhalte(gebaute_app.state.datenbank).ergaenze_symbolklassen(
            "sub_direkt", [KLASSE_AUS_B]
        )

        assert (await liste(client)).content == vorher.content


# --- Order 37a, A-1: the RESPONSE is byte-identical, order and cut included -------

#: The cap under which the property is checked.
#:
#: Four sheets, three visible: one sheet sits exactly at the cap and one lies
#: beyond it. Any write that moved a sheet across the cap changes the capped
#: response, even when no field of any entry changes.
LIST_CAP_UNDER_TEST = 3

#: Where a write is aimed — positions in the list as the real query orders it.
#:
#: Each position catches a different reordering, and none catches all of them
#: (REVIEW-37 §5.2): an order that pushes solved sheets **back** only moves the
#: youngest; one that pulls them **forward** only moves a sheet behind it; "last
#: written first" moves the middle one. Hence all four, and the fourth is the
#: sheet the cap cuts off.
LIST_WRITE_TARGETS = ("youngest", "middle", "at_the_cap", "cut_off")

#: The order clause of the real list query, `Inhalte.juengste_aufgaben`.
#:
#: The planted probes below rewrite exactly this clause and nothing else — the
#: review's manipulation, "nur das ORDER BY". If the real query no longer
#: contains it, the probes fail loudly instead of planting nothing.
REAL_LIST_ORDER = "ORDER BY e.created_at DESC, e.rowid DESC"

#: Orders that must turn the check red — each one derived from what a write
#: changes, and each one put **in front of** the real order.
#:
#: The first two are the review's probes (REVIEW-37 §5.2, P3a and P3b). P3b is
#: exception B-4 as an order: the symbol classes that B and C add never appear
#: as a field of the list, and a sort over them would still carry them out. The
#: other two cover the remaining directions: forward, and by recency of writing.
PLANTED_LIST_ORDERS: dict[str, str] = {
    "REVIEW-37 P3a: solved sheets last": (
        "(SELECT COALESCE(SUM(s.sol_counter), 0) > 0 FROM subexercises AS s "
        "WHERE s.exercise_id = e.id) ASC"
    ),
    "REVIEW-37 P3b: fewest symbol classes first (B-4 as an order)": (
        "(SELECT COALESCE(SUM(json_array_length(s.symbol_classes)), 0) "
        "FROM subexercises AS s WHERE s.exercise_id = e.id) ASC"
    ),
    "solved sheets first": (
        "(SELECT COALESCE(SUM(s.sol_counter), 0) > 0 FROM subexercises AS s "
        "WHERE s.exercise_id = e.id) DESC"
    ),
    "last written first": (
        "(SELECT COALESCE(MAX(l.created_at), '') FROM solutions AS l "
        "JOIN subexercises AS s ON s.id = l.subexercise_id "
        "WHERE s.exercise_id = e.id) DESC"
    ),
}

#: The marker every failure of the property carries. The planted probes match
#: on it, so a probe that went red for another reason — a broken layout, an
#: invalid planted query — does not count as the property catching the order.
LIST_MOVED = "exercise list moved"

FreshApp = Callable[[str], AbstractAsyncContextManager[tuple[Any, httpx.AsyncClient, FixedClock]]]


def test_the_ground_sets_of_order_37a_are_not_empty() -> None:
    """`tests/grundmengen.py` asks every module constant for a bound."""
    assert len(LIST_WRITE_TARGETS) == 4
    assert len(PLANTED_LIST_ORDERS) == 4
    assert len(LIST_WRITE_TARGETS) - 1 == LIST_CAP_UNDER_TEST


@pytest.fixture
def fresh_app(
    settings: Settings, _eingerichtete_vorlage: pathlib.Path, tmp_path: pathlib.Path
) -> FreshApp:
    """A factory for hosts of their own — one database each, same set-up as `gebaute_app`.

    One test needs several: a planted probe runs the check at all four positions,
    and every position needs untouched sheets. Writing at the youngest first
    and at the cut-off sheet afterwards would test a cumulative state, and an
    order keyed on "solved or not" becomes the original order again once
    everything is solved.
    """

    @asynccontextmanager
    async def build(name: str) -> AsyncIterator[tuple[Any, httpx.AsyncClient, FixedClock]]:
        own_path = tmp_path / f"list-{name}.sqlite3"
        # `copy`, not `copyfile`: the permission bits travel along — since order 45
        # the host refuses a database everybody can read (`tests/conftest.py`).
        shutil.copy(_eingerichtete_vorlage, own_path)
        own_settings = settings.model_copy(update={"db_path": str(own_path)})
        clock = FixedClock(JETZT)
        ids = SequenceIdFactory()
        app = create_app(own_settings, clock=clock, id_factory=ids)
        install_oracle_module(
            app,
            make_module(
                own_settings, provider_mit_schreibern(), ids, app.state.datenbank, clock=clock
            ),
        )
        async with run_lifespan(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://host.test", headers=agent_headers()
            ) as own_client:
                yield app, own_client, clock

    return build


async def lay_out_four_sheets(
    client: httpx.AsyncClient, app: Any, clock: FixedClock
) -> dict[str, str]:
    """The layout of REVIEW-37 §5.1 — four sheets, three of them under the cap.

    ```text
    a.png  t0        1 subexercise    same timestamp as b, created first -> cut off
    b.png  t0        1 subexercise    the last sheet inside the cap
    c.png  t0+60     3 subexercises   the middle one
    d.png  t0+120    1 subexercise    the youngest
    ```

    The tie between a and b is deliberate: the real order breaks it by
    insertion (`rowid`), and an order that broke it otherwise would move the
    cap.
    """
    module = get_oracle_module(app)
    cut_off = await lade_hoch(client, "a.png")
    at_the_cap = await lade_hoch(client, "b.png")
    clock.advance(60)
    module.provider.setze(  # type: ignore[attr-defined]
        RoutedProvider.AUFGABE_SCHEMA,
        builders.aufgaben_output(
            [builders.modell_teilaufgabe(label=label) for label in ("a", "b", "c")]
        ),
    )
    middle = await lade_hoch(client, "c.png")
    module.provider.setze(  # type: ignore[attr-defined]
        RoutedProvider.AUFGABE_SCHEMA, builders.aufgaben_output()
    )
    clock.advance(60)
    youngest = await lade_hoch(client, "d.png")
    return {"youngest": youngest, "middle": middle, "at_the_cap": at_the_cap, "cut_off": cut_off}


async def capped_and_full(client: httpx.AsyncClient, app: Any) -> tuple[bytes, bytes]:
    """Both responses, as bytes: under the cap, and with everything visible."""
    datenbank = app.state.datenbank
    setze(datenbank, "exercise_list.max_entries", str(LIST_CAP_UNDER_TEST), jetzt=JETZT)
    capped = (await liste(client)).content
    setze(datenbank, "exercise_list.max_entries", str(MAX_AUFGABENLISTE), jetzt=JETZT)
    full = (await liste(client)).content
    return capped, full


async def subexercise_ids(client: httpx.AsyncClient, exercise_id: str) -> list[str]:
    view = (await client.get(EXERCISE_PATH.format(exerciseId=exercise_id))).json()
    return [teil["subexerciseId"] for teil in view["subexercises"]]


async def write_at(
    client: httpx.AsyncClient, app: Any, clock: FixedClock, exercise_id: str
) -> None:
    """Every kind of write, aimed at one sheet — and after each, the property.

    Module B through `GET /get-solution/…`, module C with a revision through
    `POST /reconsult`, and a version written directly through
    `Inhalte.schreibe_loesung` plus `ergaenze_symbolklassen` (the seed path, no
    route). On the middle sheet B and C take the second subexercise and the
    direct write the third, so two subexercises of one sheet get written.

    Afterwards the writes are shown to have happened: `sol_counter` moved and
    the exercise view changed. Without that, "byte-identical" would only prove
    that nothing was written.
    """
    snapshot = await capped_and_full(client, app)
    capped_entries = json.loads(snapshot[0])["exercises"]
    full_entries = json.loads(snapshot[1])["exercises"]
    # The layout, independent of order: under a planted order the sheets stand
    # elsewhere, and the probe must go red at the write, not here.
    assert len(capped_entries) == LIST_CAP_UNDER_TEST, snapshot[0].decode()
    assert len(full_entries) == len(LIST_WRITE_TARGETS), snapshot[1].decode()

    parts = await subexercise_ids(client, exercise_id)
    solved = parts[1] if len(parts) > 1 else parts[0]
    direct = parts[2] if len(parts) > 2 else parts[0]
    view_before = (await client.get(EXERCISE_PATH.format(exerciseId=exercise_id))).json()
    steps: list[str] = []

    async def the_response_has_not_moved(step: str) -> None:
        steps.append(step)
        capped, full = await capped_and_full(client, app)
        assert capped == snapshot[0], (
            f"{LIST_MOVED} under the cap of {LIST_CAP_UNDER_TEST} after {steps}:\n"
            f"before {snapshot[0].decode()}\nafter  {capped.decode()}"
        )
        assert full == snapshot[1], (
            f"{LIST_MOVED} (uncapped) after {steps}:\n"
            f"before {snapshot[1].decode()}\nafter  {full.decode()}"
        )

    clock.advance(30)
    solution = await client.get(ORACLE_SOLUTION_PATH.format(subexerciseId=solved))
    assert solution.json()["status"] == "ready", solution.text
    await the_response_has_not_moved(f"B {solved}")

    clock.advance(30)
    revision = await client.post(
        ORACLE_RECONSULT_PATH, json=builders.rueckfrage_request_payload(subexerciseId=solved)
    )
    assert revision.json()["status"] == "answered", revision.text
    assert "solutionUpdate" in revision.json(), "module C did not write"
    await the_response_has_not_moved(f"C {solved}")

    inhalte = Inhalte(app.state.datenbank)
    inhalte.schreibe_loesung(
        loesung_id=f"sol_direct_{exercise_id}",
        teilaufgabe_id=direct,
        solution_md="## Final answer\n\n$x = 2$\n",
        origin="solver",
        jetzt=JETZT,
    )
    inhalte.ergaenze_symbolklassen(direct, [KLASSE_AUS_B])
    await the_response_has_not_moved(f"direct {direct}")

    # --- the writes were real and observable --------------------------------
    counters = {part: inhalte.teilaufgabe(part).sol_counter for part in parts}  # type: ignore[union-attr]
    expected = dict.fromkeys(parts, 0)
    expected[solved] += 2
    expected[direct] += 1
    assert counters == expected
    view_after = (await client.get(EXERCISE_PATH.format(exerciseId=exercise_id))).json()
    assert view_after != view_before, (
        "the exercise view did not change — then the identical list only proves "
        "that nothing was written"
    )


async def the_list_holds_at(fresh_app: FreshApp, target: str) -> None:
    """**The check of order 37a**: four sheets, a write at `target`, nothing moves."""
    async with fresh_app(target) as (app, own_client, clock):
        sheets = await lay_out_four_sheets(own_client, app, clock)
        await write_at(own_client, app, clock, sheets[target])


def plant_list_order(monkeypatch: pytest.MonkeyPatch, key: str) -> list[str]:
    """Rewrites the order clause of the list query — and records that it did.

    Planted one level below `Inhalte`, at `Datenbank.abfragen`, so the query
    text of `juengste_aufgaben` itself runs: only its `ORDER BY` changes, the
    way the review changed it in `inhalte.py`. The returned list collects every
    rewritten statement; empty afterwards means the probe planted nothing.
    """
    ran: list[str] = []
    original = Datenbank.abfragen

    def planted(self: Datenbank, sql: str, parameter: Sequence[Any] = ()) -> list[sqlite3.Row]:
        if REAL_LIST_ORDER in sql:
            sql = sql.replace(REAL_LIST_ORDER, f"ORDER BY {key}, e.created_at DESC, e.rowid DESC")
            ran.append(sql)
        return original(self, sql, parameter)

    monkeypatch.setattr(Datenbank, "abfragen", planted)
    return ran


class TestTheResponseIsByteIdenticalIncludingOrderAndCut:
    """**Order 37a, A-1** — the property in the form the architect restated it.

    > „Die ANTWORT ist zeichengleich — einschliesslich Reihenfolge und
    > Abschnitt." (`37a-auflagen-aus-dem-review-37.md` §2)

    No field name, no value and no list of forbidden words is consulted here.
    What is compared is the serialized response, twice — capped and uncapped —
    before and after every write.
    """

    async def test_the_positions_are_what_their_names_say(
        self, fresh_app: FreshApp
    ) -> None:
        """Without this, `youngest` and `cut_off` would be labels, not positions."""
        async with fresh_app("positions") as (app, own_client, clock):
            sheets = await lay_out_four_sheets(own_client, app, clock)
            capped, full = await capped_and_full(own_client, app)

        ids_capped = [eintrag["exerciseId"] for eintrag in json.loads(capped)["exercises"]]
        ids_full = [eintrag["exerciseId"] for eintrag in json.loads(full)["exercises"]]
        assert ids_capped == [sheets["youngest"], sheets["middle"], sheets["at_the_cap"]]
        assert ids_full == [*ids_capped, sheets["cut_off"]]
        counts = [eintrag["subexerciseCount"] for eintrag in json.loads(full)["exercises"]]
        assert counts == [1, 3, 1, 1]

    @pytest.mark.parametrize("target", LIST_WRITE_TARGETS)
    async def test_a_write_at_any_position_moves_nothing(
        self, fresh_app: FreshApp, target: str
    ) -> None:
        await the_list_holds_at(fresh_app, target)

    async def test_many_sheets_many_writes_nothing_moves(
        self, client: httpx.AsyncClient, gebaute_app: Any, uhr_der_app: FixedClock
    ) -> None:
        """The review's own layout, cumulatively (REVIEW-37 §5.1 and appendix).

        Seven writes in one host: B and C on the youngest, B on the second part
        of the middle sheet, B on the sheet at the cap, B and C on the cut-off
        sheet, and one version written directly on the third part of the middle
        sheet. After every one, both responses are byte-identical to the first.
        """
        sheets = await lay_out_four_sheets(client, gebaute_app, uhr_der_app)
        before = await capped_and_full(client, gebaute_app)
        (youngest,) = await subexercise_ids(client, sheets["youngest"])
        middle = await subexercise_ids(client, sheets["middle"])
        (at_the_cap,) = await subexercise_ids(client, sheets["at_the_cap"])
        (cut_off,) = await subexercise_ids(client, sheets["cut_off"])
        steps: list[str] = []

        async def solve(part: str) -> None:
            uhr_der_app.advance(30)
            answer = await client.get(ORACLE_SOLUTION_PATH.format(subexerciseId=part))
            assert answer.json()["status"] == "ready", answer.text
            steps.append(f"B {part}")

        async def revise(part: str) -> None:
            uhr_der_app.advance(30)
            answer = await client.post(
                ORACLE_RECONSULT_PATH, json=builders.rueckfrage_request_payload(subexerciseId=part)
            )
            assert answer.json()["status"] == "answered", answer.text
            assert "solutionUpdate" in answer.json(), "module C did not write"
            steps.append(f"C {part}")

        def write_directly(part: str) -> None:
            inhalte = Inhalte(gebaute_app.state.datenbank)
            inhalte.schreibe_loesung(
                loesung_id="sol_direct",
                teilaufgabe_id=part,
                solution_md="## Final answer\n\n$x = 2$\n",
                origin="solver",
                jetzt=JETZT,
            )
            inhalte.ergaenze_symbolklassen(part, [KLASSE_AUS_B, KLASSE_AUS_C])
            steps.append(f"direct {part}")

        writes: list[Callable[[], Any]] = [
            lambda: solve(youngest),
            lambda: revise(youngest),
            lambda: solve(middle[1]),
            lambda: solve(at_the_cap),
            lambda: solve(cut_off),
            lambda: revise(cut_off),
        ]
        for write in writes:
            await write()
            assert await capped_and_full(client, gebaute_app) == before, f"{LIST_MOVED}: {steps}"
        write_directly(middle[2])
        assert await capped_and_full(client, gebaute_app) == before, f"{LIST_MOVED}: {steps}"

        inhalte = Inhalte(gebaute_app.state.datenbank)
        counters = {
            part: inhalte.teilaufgabe(part).sol_counter  # type: ignore[union-attr]
            for part in (youngest, middle[1], middle[2], at_the_cap, cut_off)
        }
        assert counters == {youngest: 2, middle[1]: 1, middle[2]: 1, at_the_cap: 1, cut_off: 2}

    @pytest.mark.parametrize("order", sorted(PLANTED_LIST_ORDERS))
    async def test_a_planted_order_turns_the_check_red(
        self, fresh_app: FreshApp, monkeypatch: pytest.MonkeyPatch, order: str
    ) -> None:
        """**The standing probes.** Only the `ORDER BY` changes — no field, no name, no value.

        Before order 37a, REVIEW-37 P3a and P3b left all 1495 tests green. The
        check above must now go red under each of them, at least at one
        position, and for the right reason: the list moved.
        """
        ran = plant_list_order(monkeypatch, PLANTED_LIST_ORDERS[order])
        red: list[str] = []
        for target in LIST_WRITE_TARGETS:
            try:
                await the_list_holds_at(fresh_app, target)
            except AssertionError as error:
                if LIST_MOVED not in str(error):
                    raise
                red.append(target)

        assert ran, (
            f"the planted order never ran: the list query no longer contains "
            f"{REAL_LIST_ORDER!r}, so this probe planted nothing and proves nothing"
        )
        assert red, f"planted order {order!r}: the check stayed green at every position"


# --- Kriterium 2: was die Antwort traegt ------------------------------------------


class TestWasDieListeTraegt:
    async def test_genau_vier_felder_je_eintrag_und_kein_loesungsfeld(
        self, client: httpx.AsyncClient
    ) -> None:
        """Ueber den **Koerper**, nicht das Modell: Was auf der Leitung steht."""
        await lade_hoch(client)

        koerper = (await liste(client)).json()

        assert set(koerper) == {"contract", "exercises"}
        assert koerper["contract"] == AUFGABENLISTE_CONTRACT
        assert koerper["exercises"], "leer — dann prueft die Zeile darunter nichts"
        for eintrag in koerper["exercises"]:
            assert set(eintrag) == EINTRAGSFELDER
        assert "symbolClasses" not in (await liste(client)).text
        assert "solution" not in (await liste(client)).text.lower()

    async def test_die_zahl_der_teilaufgaben_stimmt(
        self, client: httpx.AsyncClient, gebaute_app: Any
    ) -> None:
        modul = get_oracle_module(gebaute_app)
        modul.provider.setze(  # type: ignore[attr-defined]
            RoutedProvider.AUFGABE_SCHEMA,
            builders.aufgaben_output(
                [
                    builders.modell_teilaufgabe(label="a"),
                    builders.modell_teilaufgabe(label="b"),
                    builders.modell_teilaufgabe(label="c"),
                ]
            ),
        )
        kennung = await lade_hoch(client, "drei-teile.pdf.png")

        eintrag = (await liste(client)).json()["exercises"][0]

        assert eintrag == {
            "exerciseId": kennung,
            "sourceFile": "drei-teile.pdf.png",
            "createdAt": JETZT.isoformat(),
            "subexerciseCount": 3,
        }

    async def test_die_liste_kostet_nichts(
        self, client: httpx.AsyncClient, gebaute_app: Any
    ) -> None:
        """Kein Providerlauf, keine `runs`-Zeile — nur eine Abfrage."""
        await lade_hoch(client)
        modul = get_oracle_module(gebaute_app)
        laeufe_vorher = modul.provider.call_count  # type: ignore[attr-defined]

        for _ in range(3):
            await liste(client)

        assert modul.provider.call_count == laeufe_vorher  # type: ignore[attr-defined]


# --- Kriterium 3: die juengste zuerst, begrenzt aus `config` ----------------------


class TestReihenfolgeUndObergrenze:
    async def test_die_juengste_zuerst(
        self, client: httpx.AsyncClient, uhr_der_app: FixedClock
    ) -> None:
        erste = await lade_hoch(client, "1.png")
        uhr_der_app.advance(10)
        zweite = await lade_hoch(client, "2.png")
        uhr_der_app.advance(10)
        dritte = await lade_hoch(client, "3.png")

        assert kennungen(await liste(client)) == [dritte, zweite, erste]

    async def test_bei_gleichem_zeitpunkt_die_zuletzt_angelegte_zuerst(
        self, client: httpx.AsyncClient
    ) -> None:
        """Die Uhr steht still — dann entscheidet die Einfuegereihenfolge, nicht die Kennung."""
        erste = await lade_hoch(client, "1.png")
        zweite = await lade_hoch(client, "2.png")

        assert kennungen(await liste(client)) == [zweite, erste]

    async def test_die_obergrenze_kommt_aus_config_und_wirkt_ohne_neustart(
        self, client: httpx.AsyncClient, gebaute_app: Any, uhr_der_app: FixedClock
    ) -> None:
        """Grundsatz K: eine Zeile, zur Laufzeit gelesen — die naechste Anfrage sieht sie."""
        angelegt = []
        for nummer in range(4):
            angelegt.append(await lade_hoch(client, f"{nummer}.png"))
            uhr_der_app.advance(10)
        assert len(kennungen(await liste(client))) == 4

        setze(gebaute_app.state.datenbank, "exercise_list.max_entries", "2", jetzt=JETZT)

        assert kennungen(await liste(client)) == [angelegt[3], angelegt[2]]

    @pytest.mark.parametrize("wert", UNZULAESSIGE_OBERGRENZEN)
    async def test_ein_wert_ausserhalb_des_bereichs_bricht_laut_ab(
        self, client: httpx.AsyncClient, gebaute_app: Any, wert: str
    ) -> None:
        """**Nie** ein stiller Ersatzwert: kein Rueckfall auf 50, keine leere Liste.

        `raise_app_exceptions=False` bildet den Betrieb ab, wie in
        `tests/integration/test_error_paths.py`: Starlette antwortet mit dem
        Umschlag und reicht die Ausnahme danach weiter — ein Server loggt sie,
        der Testtransport wuerde sie sonst werfen.
        """
        await lade_hoch(client)
        setze(gebaute_app.state.datenbank, "exercise_list.max_entries", wert, jetzt=JETZT)

        transport = httpx.ASGITransport(app=gebaute_app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://host.test") as innen:
            antwort = await innen.get(EXERCISE_LIST_PATH)

        assert antwort.status_code == 500
        assert antwort.json()["error"]["code"] == "internal_error"
        assert "exercises" not in antwort.json()

    def test_zeile_und_vertrag_tragen_dieselbe_zahl(self) -> None:
        """Eine Grenze, die nur an einem Ort gilt, ist keine (Auftrag 29a §3)."""
        bestand = ZEILEN["exercise_list.max_entries"]

        assert bestand.value_type == "int"
        assert bestand.minimum == 1
        assert bestand.maximum == MAX_AUFGABENLISTE
        assert 1 <= int(bestand.vorgabe) <= MAX_AUFGABENLISTE
        assert AufgabenListe.model_fields["exercises"].metadata[0].max_length == (
            MAX_AUFGABENLISTE
        )


# --- Kriterium 4: die Nutzerzuordnung faellt auf, wenn sie ankommt ---------------

#: Der Nutzer, dem die fremde Aufgabe gehoert.
FREMDER_NUTZER = "fremder-nutzer"

#: Die Kennung, die in der Gegenprobe auf dem Client-Weg „ankommt".
ANGEMELDETER_NUTZER = "angemeldeter-nutzer"


async def pruefe_nutzerzuordnung(client: httpx.AsyncClient, app: Any) -> str:
    """**Die Pruefung aus §2.4** — rot, sobald `user_id` ankommt und die Liste sie ignoriert.

    Sie fragt nicht den Quelltext, ob irgendwo `user_id=` steht, sondern den
    **Weg**: Eine Aufgabe wird ueber die echte Client-Route hochgeladen, und die
    Datenbank sagt, welche `user_id` dabei geschrieben wurde. Daneben liegt eine
    Aufgabe eines anderen Nutzers.

    * Kommt **keine** Kennung an — der Stand fuer Gate L —, nennt die Liste
      beide. Das ist der im Modulkopf benannte Zustand, und er wird hier als
      solcher festgehalten.
    * Kommt eine an, darf die Liste die fremde Aufgabe **nicht** mehr nennen.
      Tut sie es doch, ist genau das eingetreten, wovor §2.4 warnt: Stufe W mit
      einer Liste, die jedem Browser die Blaetter aller anderen zeigt.

    Rueckgabe: welcher der beiden Zustaende vorlag — fuer die Zeile, die ihn
    ausdruecklich festhaelt.
    """
    datenbank = app.state.datenbank
    builders.lege_teilaufgabe_an(
        datenbank, aufgabe_id="ex_fremd", teilaufgabe_id="sub_fremd", user_id=FREMDER_NUTZER
    )
    hochgeladen = await lade_hoch(client, "meins.png")
    aufgabe = Inhalte(datenbank).aufgabe(hochgeladen)
    assert aufgabe is not None
    gelistet = kennungen(await liste(client))
    assert hochgeladen in gelistet, "die eigene Aufgabe fehlt — dann prueft das nichts"

    if aufgabe.user_id is None:
        assert "ex_fremd" in gelistet
        return "ohne Zuordnung"

    assert "ex_fremd" not in gelistet, (
        f"`user_id` kommt auf dem Client-Weg an ({aufgabe.user_id!r}), und die "
        f"Aufgabenliste ignoriert sie: Sie nennt die Aufgabe von "
        f"{FREMDER_NUTZER!r}. Das ist der Zustand, vor dem Auftrag 37 §2.4 "
        f"warnt — in Stufe W saehe jeder Browser die Blaetter aller anderen. "
        f"Die Liste muss je Nutzer aufzaehlen (Inhalte.juengste_aufgaben, "
        f"app/oracle/router_client.py)."
    )
    return "je Nutzer"


class TestDieNutzerzuordnungFaelltAuf:
    """§2.4, Kriterium 4 — die Pruefung und ihre rote Gegenprobe."""

    async def test_heute_kommt_keine_an_und_die_liste_nennt_alles(
        self, client: httpx.AsyncClient, gebaute_app: Any
    ) -> None:
        """Der Zustand fuer Gate L, ausdruecklich — und dieselbe Pruefung, die spaeter rot wird."""
        assert await pruefe_nutzerzuordnung(client, gebaute_app) == "ohne Zuordnung"

    async def test_gegenprobe_kommt_user_id_an_wird_die_pruefung_rot(
        self, client: httpx.AsyncClient, gebaute_app: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """**Die Ankunft nachgestellt** — so, wie Stufe W sie bringen wird.

        Der Upload bekommt eine Nutzerkennung mit, der Nutzer steht in `users`
        (Fremdschluessel), und sonst aendert sich nichts: Die Liste bleibt, wie
        sie ist. Genau dann muss die Pruefung rot werden.
        """
        modul = get_oracle_module(gebaute_app)
        Inhalte(gebaute_app.state.datenbank).lege_nutzer_an(
            user_id=ANGEMELDETER_NUTZER, jetzt=JETZT
        )
        original = modul.aufgaben.erfasse

        async def mit_nutzer(datei: Any, *, jetzt: Any, **_: Any) -> Any:
            return await original(datei, jetzt=jetzt, user_id=ANGEMELDETER_NUTZER)

        monkeypatch.setattr(modul.aufgaben, "erfasse", mit_nutzer)

        with pytest.raises(AssertionError, match="kommt auf dem Client-Weg an"):
            await pruefe_nutzerzuordnung(client, gebaute_app)

    def test_die_spalte_ist_wirklich_ein_fremdschluessel(self, gebaute_app: Any) -> None:
        """Warum die Gegenprobe den Nutzer anlegt: Ohne ihn scheiterte schon der Upload.

        Dann waere sie aus dem falschen Grund rot — nicht an der Liste, sondern
        an der Datenbank.
        """
        with pytest.raises(sqlite3.IntegrityError):
            Inhalte(gebaute_app.state.datenbank).lege_aufgabe_an(
                aufgabe_id="ex_x", source_file="x.png", jetzt=JETZT, user_id="gibt-es-nicht"
            )


# --- Von aussen: nicht vorhanden --------------------------------------------------


class TestVonAussenNichtVorhanden:
    async def test_die_liste_ist_von_aussen_404_auch_mit_secret(self, gebaute_app: Any) -> None:
        """Die Liste nennt Dateinamen aller Blaetter. Von aussen gibt es sie nicht.

        Den negativen Nachweis ueber **jede** Client-Route fuehrt
        `tests/integration/test_aussenweg.py` aus der gebauten App — die Liste
        faellt dort von selbst darunter. Diese Zeile nennt sie beim Namen.
        """
        transport = httpx.ASGITransport(app=aussen_app(gebaute_app))
        async with httpx.AsyncClient(
            transport=transport, base_url="http://aussen.test", headers=agent_headers()
        ) as aussen:
            antwort = await aussen.get(EXERCISE_LIST_PATH)

        assert antwort.status_code == 404
        assert antwort.json()["error"]["code"] == "not_found"
