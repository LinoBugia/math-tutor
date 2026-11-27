"""**The oracle sub-agent's way back** — `POST /save-solution`, `GET /symbol-classes` (order W1-02).

One class per acceptance criterion of the order, named after it:

| Class | Criterion |
|---|---|
| `TestTheSavedSolutionComesBack` | A1 — `get-solution` answers `ready` with the text, no run |
| `TestRepetitionAndNewVersions` | A2 — a repetition is one version; another text the next |
| `TestACuratedVersionInEffect` | A3 — `reconsult.revise_curated` off keeps it, on writes |
| `TestConcurrentSaves` | A4 — real concurrency: no 5xx, no gap, no double |
| `TestRefusals` | A5 — 422 with exactly one finding, 404, the secret, the body size |
| `TestSymbolClasses` | A6 — the class list is module B's block; the palette and the latch |
| `TestTheLogLine` | A7 — one line per save, and the text in no line |
| `TestOnlyOnTheAgentListener` | A8 — the two routes on the agent listener only |

The migration (A9) is `tests/storage/test_agent_origin_migration.py`.

**The text of the solution carries a marker** (`MARKER`). Wherever this file
asserts that the text went nowhere — an answer, a log line —, it searches for
the marker, and `test_the_search_finds_the_marker_where_it_is` shows that the
search can find it.
"""

from __future__ import annotations

import asyncio
import json
import logging
import pathlib
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.core.logging import INSTANCE_FIELDS, SAFE_FIELDS, SafeJsonFormatter
from app.main import create_app
from app.oracle.composition import KLASSENBLOCK_SPRACHE, install_oracle_module
from app.oracle.router_agent import (
    ORACLE_RECONSULT_PATH,
    ORACLE_SAVE_SOLUTION_PATH,
    ORACLE_SOLUTION_PATH,
    ORACLE_SYMBOL_CLASSES_PATH,
)
from app.oracle.save_solution import MAX_SAVED_CLASSES, SAVE_EVENT
from app.oracle.solver.modellausgabe import MAX_SYMBOLKLASSEN
from app.storage.datenbank import verbinde
from app.storage.inhalte import (
    MAX_SOLUTION_MD,
    AgentSaveOutcome,
    Inhalte,
    InhaltNichtGefundenError,
)
from app.storage.konfiguration import setze
from app.storage.symbolstammdaten import Symbolstammdaten
from tests.admin_support import (
    admin_door,
    built_admin_app,
    comparable,
    every_log_line,
    inner_door,
    key_headers,
    outer_door,
)
from tests.conftest import JETZT, agent_headers, run_lifespan
from tests.oracle import builders
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import make_module

#: The subexercise every test here saves to.
SUB = "sub_save"
EXERCISE = "ex_save"

#: Found in the text of every saved solution, and searched for where it must not be.
MARKER = "W102-SOLUTION-MARKER-q7Zt"

#: A solution as the oracle writes one: Markdown, LaTeX with backslashes, `$`,
#: non-ASCII, quotes, line breaks — and the marker.
TEXT = (
    "**Final answer**\n\n$x = \\frac{1}{2}$ — geprüft „so“, 'quoted'\n\n"
    f"1. $2x - 1 = 0$\n2. $x = \\tfrac12$\n\n{MARKER}\n"
)

#: An id like the platform's (`invk_…`), invented.
CONVERSATION = "invk_test_a1"

#: Classes of the catalog that module B could name — read from the block itself
#: in the tests that need them (`known_classes()`), never assumed here.
INVENTED_CLASS = "class-that-is-in-no-catalog"


def body(**overrides: Any) -> dict[str, Any]:
    """A complete, valid body — every refusal test changes exactly one thing."""
    values: dict[str, Any] = {
        "subexerciseId": SUB,
        "solutionMd": TEXT,
        "subConversationId": CONVERSATION,
    }
    values.update(overrides)
    return {key: value for key, value in values.items() if value is not _ABSENT}


_ABSENT = object()


def known_classes(app: Any) -> list[str]:
    """The ids of the class block module B gets — in its order."""
    return [
        entry.id
        for entry in Symbolstammdaten(app.state.datenbank).klassenblock(KLASSENBLOCK_SPRACHE)
    ]


def chain(app: Any, sub: str = SUB) -> list[tuple[int, str, str | None]]:
    """The version chain: `(version, origin, sub_conversation_id)`."""
    return [
        (version.version, version.origin, version.sub_conversation_id)
        for version in Inhalte(app.state.datenbank).loesungen(sub)
    ]


def palette(app: Any, sub: str = SUB) -> tuple[str, ...]:
    teil = Inhalte(app.state.datenbank).teilaufgabe(sub)
    assert teil is not None
    return teil.symbol_classes


def runs_count(app: Any) -> int:
    zeile = app.state.datenbank.eine_zeile("SELECT COUNT(*) AS n FROM runs")
    return int(zeile["n"])


def lay_down_curated(app: Any, *, text: str = "TEACHER'S SOLUTION, typed.") -> None:
    """A curated version in effect on `SUB` — written the way module 46 writes one."""
    builders.lege_loesung_an(
        app.state.datenbank,
        teilaufgabe_id=SUB,
        solution_md=text,
        origin="curated",
        loesung_id="sol_curated",
    )


def switch_revise_curated(app: Any, value: str) -> None:
    setze(app.state.datenbank, "reconsult.revise_curated", value, jetzt=JETZT)


@pytest.fixture
def provider() -> RoutedProvider:
    """A provider that would answer — so that a run that started would be seen."""
    return RoutedProvider()


@pytest.fixture
def saving_app(
    settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory, provider: RoutedProvider
) -> Any:
    app = create_app(settings, clock=clock, id_factory=id_factory)
    install_oracle_module(app, make_module(settings, provider, id_factory, app.state.datenbank))
    builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id=SUB, aufgabe_id=EXERCISE)
    return app


@pytest.fixture
async def agent(saving_app: Any) -> AsyncIterator[httpx.AsyncClient]:
    """The agent platform: the secret on every request, the full lifecycle."""
    async with run_lifespan(saving_app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=saving_app),
        base_url="http://host.test",
        headers=agent_headers(),
    ) as client:
        yield client


@pytest.fixture
def roomy_app(
    settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory, provider: RoutedProvider
) -> Any:
    """`saving_app` with room for a body over `MAX_SOLUTION_MD` characters: the
    body limit of the test settings (64 KiB) would refuse such a body first."""
    roomy = settings.model_copy(update={"max_request_bytes": 1024 * 1024})
    app = create_app(roomy, clock=clock, id_factory=id_factory)
    install_oracle_module(app, make_module(roomy, provider, id_factory, app.state.datenbank))
    builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id=SUB, aufgabe_id=EXERCISE)
    return app


@pytest.fixture
async def roomy_agent(roomy_app: Any) -> AsyncIterator[httpx.AsyncClient]:
    async with run_lifespan(roomy_app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=roomy_app),
        base_url="http://host.test",
        headers=agent_headers(),
    ) as client:
        yield client


def over_long(text: str) -> str:
    """`text`, padded past `MAX_SOLUTION_MD` — what the host cuts before it stores it."""
    return text + "x" * (MAX_SOLUTION_MD + 500)


async def save(client: httpx.AsyncClient, **overrides: Any) -> httpx.Response:
    return await client.post(ORACLE_SAVE_SOLUTION_PATH, json=body(**overrides))


async def get_solution(client: httpx.AsyncClient, sub: str = SUB) -> dict[str, Any]:
    answer = await client.get(ORACLE_SOLUTION_PATH.format(subexerciseId=sub))
    assert answer.status_code == 200, answer.text
    result: dict[str, Any] = answer.json()
    return result


# --- A1 ------------------------------------------------------------------------------------


class TestTheSavedSolutionComesBack:
    async def test_get_solution_is_ready_with_exactly_the_text_and_no_run_starts(
        self, agent: httpx.AsyncClient, saving_app: Any, provider: RoutedProvider
    ) -> None:
        saved = await save(agent)

        assert saved.status_code == 200, saved.text
        assert saved.json() == {"subexerciseId": SUB, "status": "saved"}

        answer = await get_solution(agent)

        assert answer == {"subexerciseId": SUB, "status": "ready", "solutionMd": TEXT}
        assert provider.call_count == 0
        assert runs_count(saving_app) == 0

    async def test_the_answer_carries_no_word_of_the_solution(
        self, agent: httpx.AsyncClient
    ) -> None:
        saved = await save(agent)

        assert set(saved.json()) == {"subexerciseId", "status"}
        assert MARKER not in saved.text
        assert "solutionMd" not in saved.text
        assert saved.headers["cache-control"] == "no-store"

    async def test_the_version_is_the_agents_and_names_its_sub_conversation(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        await save(agent)

        assert chain(saving_app) == [(1, "agent", CONVERSATION)]

    def test_the_older_write_path_refuses_the_agent_origin_itself(self, saving_app: Any) -> None:
        """`schreibe_loesung()` turns `agent` away before the database's `CHECK`
        would: an agent version comes from `save_agent_version()` only — with its
        sub-conversation and the rule of which version holds. Nothing is written,
        and the counter stays.
        """
        inhalte = Inhalte(saving_app.state.datenbank)

        with pytest.raises(InhaltNichtGefundenError, match=r"save_agent_version\(\) only"):
            inhalte.schreibe_loesung(
                loesung_id="sol_older_way",
                teilaufgabe_id=SUB,
                solution_md=TEXT,
                origin="agent",
                jetzt=JETZT,
            )

        assert chain(saving_app) == []
        counter = saving_app.state.datenbank.eine_zeile(
            "SELECT sol_counter FROM subexercises WHERE id = ?", (SUB,)
        )
        assert int(counter["sol_counter"]) == 0

    async def test_an_over_long_text_is_cut_with_a_visible_mark(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, settings: Settings
    ) -> None:
        """Over 80 000 characters the text is cut like module B's output — and the
        tutor reads that it was. The body limit of the test settings (64 KiB)
        would refuse the body first, so this app is built with the default one.
        """
        roomy = settings.model_copy(update={"max_request_bytes": 1024 * 1024})
        app = create_app(roomy, clock=clock, id_factory=SequenceIdFactory())
        builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id=SUB, aufgabe_id=EXERCISE)
        long_text = TEXT + "x" * (MAX_SOLUTION_MD + 500)

        async with run_lifespan(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://host.test",
            headers=agent_headers(),
        ) as client:
            saved = await save(client, solutionMd=long_text)
            answer = await get_solution(client)

        assert saved.json()["status"] == "saved"
        stored = answer["solutionMd"]
        assert len(stored) == MAX_SOLUTION_MD
        assert stored.startswith(TEXT)
        assert stored.endswith(
            f"[truncated by the host: {len(long_text)} characters exceeded the limit of "
            f"{MAX_SOLUTION_MD}]"
        )


# --- A2 ------------------------------------------------------------------------------------


class TestRepetitionAndNewVersions:
    async def test_the_same_request_twice_is_one_version_and_saved_both_times(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        first = await save(agent)
        second = await save(agent)

        assert first.json() == second.json() == {"subexerciseId": SUB, "status": "saved"}
        assert chain(saving_app) == [(1, "agent", CONVERSATION)]

    async def test_another_text_from_the_same_sub_conversation_is_the_next_version(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        corrected = TEXT.replace("geprüft", "korrigiert")

        await save(agent)
        second = await save(agent, solutionMd=corrected)

        assert second.json()["status"] == "saved"
        assert chain(saving_app) == [(1, "agent", CONVERSATION), (2, "agent", CONVERSATION)]
        assert (await get_solution(agent))["solutionMd"] == corrected

    async def test_a_late_repetition_does_not_put_the_older_text_back_in_front(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        """The platform repeats a request after a 503 (spike W0-03). If the repetition of
        the first text arrives after a correction, the correction stays in effect.
        """
        corrected = TEXT.replace("geprüft", "korrigiert")

        await save(agent)
        await save(agent, solutionMd=corrected)
        late = await save(agent)

        assert late.json()["status"] == "saved"
        assert len(chain(saving_app)) == 2
        assert (await get_solution(agent))["solutionMd"] == corrected

    async def test_the_same_text_from_another_sub_conversation_is_a_new_version(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        """Saves from different conversations: the last one holds (spike W0-03)."""
        await save(agent)
        await save(agent, subConversationId="invk_test_b2")

        assert chain(saving_app) == [(1, "agent", CONVERSATION), (2, "agent", "invk_test_b2")]

    async def test_a_saved_version_comes_after_a_version_of_module_b(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        builders.lege_loesung_an(saving_app.state.datenbank, teilaufgabe_id=SUB)

        await save(agent)

        assert chain(saving_app) == [(1, "solver", None), (2, "agent", CONVERSATION)]
        assert (await get_solution(agent))["solutionMd"] == TEXT

    async def test_the_same_over_long_request_twice_is_one_version_and_saved_both_times(
        self, roomy_agent: httpx.AsyncClient, roomy_app: Any
    ) -> None:
        """The text is cut before it is compared: the repetition of an over-long
        text meets the cut text the first request left behind.
        """
        long_text = over_long(TEXT)

        with every_log_line() as lines:
            first = await save(roomy_agent, solutionMd=long_text)
            second = await save(roomy_agent, solutionMd=long_text)

        assert first.json() == second.json() == {"subexerciseId": SUB, "status": "saved"}
        assert chain(roomy_app) == [(1, "agent", CONVERSATION)]
        assert [
            (line["outcome"], line["version"], line["truncated"]) for line in save_lines(lines)
        ] == [("saved", 1, True), ("repeat", 1, True)]

    async def test_a_late_repetition_of_an_over_long_text_stays_behind_the_correction(
        self, roomy_agent: httpx.AsyncClient, roomy_app: Any
    ) -> None:
        long_text = over_long(TEXT)
        corrected = TEXT.replace("geprüft", "korrigiert")

        await save(roomy_agent, solutionMd=long_text)
        await save(roomy_agent, solutionMd=corrected)
        late = await save(roomy_agent, solutionMd=long_text)

        assert late.json() == {"subexerciseId": SUB, "status": "saved"}
        assert chain(roomy_app) == [(1, "agent", CONVERSATION), (2, "agent", CONVERSATION)]
        assert (await get_solution(roomy_agent))["solutionMd"] == corrected


# --- A3 ------------------------------------------------------------------------------------


class TestACuratedVersionInEffect:
    async def test_switch_off_keeps_it_and_writes_nothing(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        lay_down_curated(saving_app)
        switch_revise_curated(saving_app, "off")
        before = palette(saving_app)
        new_class = next(c for c in known_classes(saving_app) if c not in before)

        kept = await save(agent, symbolClasses=[new_class])

        assert kept.status_code == 200, kept.text
        assert kept.json() == {"subexerciseId": SUB, "status": "kept"}
        assert chain(saving_app) == [(1, "curated", None)]
        assert palette(saving_app) == before
        answer = await get_solution(agent)
        assert answer["solutionMd"] == "TEACHER'S SOLUTION, typed."

    async def test_switch_on_writes_the_next_version_and_the_curated_one_stays_in_the_chain(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        lay_down_curated(saving_app)
        switch_revise_curated(saving_app, "on")

        saved = await save(agent)

        assert saved.json() == {"subexerciseId": SUB, "status": "saved"}
        assert chain(saving_app) == [(1, "curated", None), (2, "agent", CONVERSATION)]
        assert (await get_solution(agent))["solutionMd"] == TEXT

    async def test_the_switch_is_read_at_each_save(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        """Grundsatz K: a row set in the console takes effect at the next request."""
        lay_down_curated(saving_app)
        switch_revise_curated(saving_app, "off")
        assert (await save(agent)).json()["status"] == "kept"

        switch_revise_curated(saving_app, "on")

        assert (await save(agent)).json()["status"] == "saved"

    async def test_a_curated_version_no_longer_in_effect_protects_nothing(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        """The rule is about the version **in effect**, like module C's."""
        lay_down_curated(saving_app)
        switch_revise_curated(saving_app, "on")
        await save(agent)
        switch_revise_curated(saving_app, "off")

        again = await save(agent, solutionMd=TEXT + "\nAnd once more.")

        assert again.json()["status"] == "saved"
        assert [origin for _, origin, _ in chain(saving_app)] == ["curated", "agent", "agent"]

    async def test_a_value_outside_the_range_ends_the_save_loudly_and_writes_nothing(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        lay_down_curated(saving_app)
        saving_app.state.datenbank.ausfuehren(
            "UPDATE config SET value = 'maybe' WHERE key = 'reconsult.revise_curated'"
        )

        refused = await save(agent)

        assert refused.status_code == 500
        assert refused.json()["error"]["code"] == "internal_error"
        assert MARKER not in refused.text
        assert chain(saving_app) == [(1, "curated", None)]

    async def test_the_protection_is_in_the_write_path_not_in_the_caller(
        self, saving_app: Any
    ) -> None:
        """Called directly, past the route and the service: the same rule."""
        lay_down_curated(saving_app)

        outcome = Inhalte(saving_app.state.datenbank).save_agent_version(
            loesung_id="sol_direct",
            teilaufgabe_id=SUB,
            solution_md=TEXT,
            sub_conversation_id=CONVERSATION,
            jetzt=datetime(2026, 11, 27, tzinfo=UTC),
            may_revise_curated=lambda: False,
        )

        assert outcome.outcome is AgentSaveOutcome.CURATED_KEPT
        assert outcome.version == 1
        assert chain(saving_app) == [(1, "curated", None)]

    def test_the_switch_is_asked_only_while_a_curated_version_is_in_effect(
        self, saving_app: Any
    ) -> None:
        """No version, the agent's, module B's: the switch is not asked. On a
        curated version in effect it is — the counter-probe that the record can
        fill —, and once the agent's version follows the curated one, it is not
        asked again.
        """
        asked: list[str] = []
        inhalte = Inhalte(saving_app.state.datenbank)

        def switch() -> bool:
            asked.append("asked")
            return True

        def save_directly(text: str) -> AgentSaveOutcome:
            return inhalte.save_agent_version(
                loesung_id=f"sol_direct_{len(chain(saving_app)) + 1}",
                teilaufgabe_id=SUB,
                solution_md=text,
                sub_conversation_id=CONVERSATION,
                jetzt=JETZT,
                may_revise_curated=switch,
            ).outcome

        outcomes = [save_directly(TEXT)]
        outcomes.append(save_directly(TEXT + "\nafter the agent's"))
        builders.lege_loesung_an(saving_app.state.datenbank, teilaufgabe_id=SUB, loesung_id="sol_b")
        outcomes.append(save_directly(TEXT + "\nafter module B's"))

        assert outcomes == [AgentSaveOutcome.SAVED] * 3
        assert asked == []

        lay_down_curated(saving_app)
        outcomes.append(save_directly(TEXT + "\non a curated one"))

        assert outcomes[-1] is AgentSaveOutcome.SAVED
        assert asked == ["asked"]

        outcomes.append(save_directly(TEXT + "\nafter the curated one"))

        assert outcomes[-1] is AgentSaveOutcome.SAVED
        assert asked == ["asked"]
        assert [origin for _, origin, _ in chain(saving_app)] == [
            "agent", "agent", "solver", "agent", "curated", "agent", "agent",
        ]

    async def test_a_value_outside_the_range_is_not_read_while_no_curated_version_holds(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        """The row is read only when a curated version is in effect: an invalid
        value stops nothing else."""
        saving_app.state.datenbank.ausfuehren(
            "UPDATE config SET value = 'maybe' WHERE key = 'reconsult.revise_curated'"
        )

        first = await save(agent)
        second = await save(agent, solutionMd=TEXT + "\nAnd once more.")

        assert [first.status_code, second.status_code] == [200, 200], second.text
        assert chain(saving_app) == [(1, "agent", CONVERSATION), (2, "agent", CONVERSATION)]


# --- A4 ------------------------------------------------------------------------------------

#: How many threads save at once, and how many saves each makes.
THREADS = 8
SAVES_PER_THREAD = 5


def _save_in_threads(
    open_store: Any, *, same_request: bool = False
) -> tuple[list[AgentSaveOutcome], list[BaseException]]:
    """`THREADS` threads, released together by a barrier, each saving in a loop."""
    barrier = threading.Barrier(THREADS)
    outcomes: list[AgentSaveOutcome] = []
    failures: list[BaseException] = []
    lock = threading.Lock()

    def worker(index: int) -> None:
        try:
            with open_store() as inhalte:
                barrier.wait(timeout=10)
                for round_ in range(SAVES_PER_THREAD):
                    result = inhalte.save_agent_version(
                        loesung_id=f"sol_t{index}_{round_}",
                        teilaufgabe_id=SUB,
                        solution_md=TEXT if same_request else f"{TEXT}\nthread {index}/{round_}",
                        sub_conversation_id=CONVERSATION if same_request else f"invk_t{index}",
                        jetzt=datetime(2026, 11, 27, tzinfo=UTC),
                        may_revise_curated=lambda: False,
                    )
                    with lock:
                        outcomes.append(result.outcome)
        except BaseException as failure:  # noqa: BLE001 - collected and asserted below
            with lock:
                failures.append(failure)

    threads = [threading.Thread(target=worker, args=(index,)) for index in range(THREADS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert not any(thread.is_alive() for thread in threads)
    return outcomes, failures


def assert_numbered_without_gap_or_double(app: Any, expected: int) -> None:
    versions = [version for version, _, _ in chain(app)]
    assert versions == list(range(1, expected + 1)), versions
    teil = Inhalte(app.state.datenbank).teilaufgabe(SUB)
    assert teil is not None and teil.sol_counter == expected


class TestConcurrentSaves:
    """**Real concurrency** — threads, not tasks of one event loop.

    Each case runs several times (`ROUNDS`): a race that shows only now and then
    would otherwise pass on a good day.
    """

    ROUNDS = 5

    @pytest.mark.parametrize("round_", range(ROUNDS))
    def test_threads_on_separate_connections_number_without_gap_or_double(
        self, saving_app: Any, eingerichteter_pfad: pathlib.Path, round_: int
    ) -> None:
        """Every thread has a connection of its own — like two processes on the file."""
        del round_

        @contextmanager
        def own_connection() -> Iterator[Inhalte]:
            with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
                yield Inhalte(datenbank)

        outcomes, failures = _save_in_threads(own_connection)

        assert failures == []
        assert outcomes == [AgentSaveOutcome.SAVED] * (THREADS * SAVES_PER_THREAD)
        assert_numbered_without_gap_or_double(saving_app, THREADS * SAVES_PER_THREAD)

    @pytest.mark.parametrize("round_", range(ROUNDS))
    def test_threads_on_the_hosts_connection_number_without_gap_or_double(
        self, saving_app: Any, round_: int
    ) -> None:
        """All threads on the one connection of the process — the host's case."""
        del round_

        @contextmanager
        def shared() -> Iterator[Inhalte]:
            yield Inhalte(saving_app.state.datenbank)

        outcomes, failures = _save_in_threads(shared)

        assert failures == []
        assert len(outcomes) == THREADS * SAVES_PER_THREAD
        assert_numbered_without_gap_or_double(saving_app, THREADS * SAVES_PER_THREAD)

    @pytest.mark.parametrize("round_", range(ROUNDS))
    def test_the_same_request_from_many_threads_is_one_version(
        self, saving_app: Any, eingerichteter_pfad: pathlib.Path, round_: int
    ) -> None:
        """Repetitions at the same moment: one of them writes, the others repeat."""
        del round_

        @contextmanager
        def own_connection() -> Iterator[Inhalte]:
            with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
                yield Inhalte(datenbank)

        outcomes, failures = _save_in_threads(own_connection, same_request=True)

        assert failures == []
        assert outcomes.count(AgentSaveOutcome.SAVED) == 1
        assert outcomes.count(AgentSaveOutcome.REPEAT) == THREADS * SAVES_PER_THREAD - 1
        assert chain(saving_app) == [(1, "agent", CONVERSATION)]

    @pytest.mark.parametrize("round_", range(ROUNDS))
    async def test_concurrent_requests_answer_no_5xx_and_the_youngest_holds(
        self, agent: httpx.AsyncClient, saving_app: Any, round_: int
    ) -> None:
        del round_
        count = 16

        answers = await asyncio.gather(
            *(
                save(
                    agent,
                    solutionMd=f"{TEXT}\nrequest {index}",
                    subConversationId=f"invk_r{index}",
                )
                for index in range(count)
            )
        )

        assert [answer.status_code for answer in answers] == [200] * count
        assert_numbered_without_gap_or_double(saving_app, count)
        youngest = Inhalte(saving_app.state.datenbank).juengste_loesung(SUB)
        assert youngest is not None and youngest.version == count
        assert (await get_solution(agent))["solutionMd"] == youngest.solution_md


# --- A5 ------------------------------------------------------------------------------------


def findings(answer: httpx.Response) -> list[dict[str, str]]:
    assert answer.status_code == 422, answer.text
    error = answer.json()["error"]
    assert error["code"] == "validation_failed"
    result: list[dict[str, str]] = error["details"]["fields"]
    return result


class TestRefusals:
    @pytest.mark.parametrize("field", ["subexerciseId", "solutionMd", "subConversationId"])
    async def test_a_missing_required_field_is_one_finding(
        self, agent: httpx.AsyncClient, saving_app: Any, field: str
    ) -> None:
        answer = await agent.post(ORACLE_SAVE_SOLUTION_PATH, json=body(**{field: _ABSENT}))

        assert findings(answer) == [{"location": f"body.{field}", "type": "missing"}]
        assert chain(saving_app) == []

    @pytest.mark.parametrize(
        ("field", "empty", "kind"),
        [
            ("subexerciseId", "", "string_too_short"),
            ("solutionMd", "", "string_too_short"),
            ("solutionMd", " \n\t ", "value_error"),
            ("subConversationId", "", "string_pattern_mismatch"),
        ],
    )
    async def test_an_empty_required_field_is_one_finding(
        self, agent: httpx.AsyncClient, saving_app: Any, field: str, empty: str, kind: str
    ) -> None:
        answer = await save(agent, **{field: empty})

        assert findings(answer) == [{"location": f"body.{field}", "type": kind}]
        assert chain(saving_app) == []

    async def test_an_unknown_field_is_one_finding(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        """The spike's measuring field — a tool built with it is refused."""
        answer = await save(agent, probeSubexerciseMd=f"leaked {MARKER}")

        assert findings(answer) == [
            {"location": "body.probeSubexerciseMd", "type": "extra_forbidden"}
        ]
        assert MARKER not in answer.text
        assert chain(saving_app) == []

    @pytest.mark.parametrize(
        "bad", ["invk 1", "invk/1", "invk_1\n", "invk.1", "invk_ü", "<invk_1>", "x" * 201]
    )
    async def test_an_inadmissible_sub_conversation_id_is_one_finding(
        self, agent: httpx.AsyncClient, saving_app: Any, bad: str
    ) -> None:
        answer = await save(agent, subConversationId=bad)

        assert findings(answer) == [
            {"location": "body.subConversationId", "type": "string_pattern_mismatch"}
        ]
        assert chain(saving_app) == []

    async def test_the_longest_admissible_sub_conversation_id_is_taken(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        longest = "A-z_9" * 40

        assert (await save(agent, subConversationId=longest)).status_code == 200
        assert chain(saving_app) == [(1, "agent", longest)]

    async def test_an_over_long_subexercise_id_is_one_finding(
        self, agent: httpx.AsyncClient
    ) -> None:
        answer = await save(agent, subexerciseId="s" * 201)

        assert findings(answer) == [{"location": "body.subexerciseId", "type": "string_too_long"}]

    async def test_an_over_long_class_id_is_one_finding(self, agent: httpx.AsyncClient) -> None:
        answer = await save(agent, symbolClasses=["c" * 201])

        assert findings(answer) == [{"location": "body.symbolClasses.0", "type": "string_too_long"}]

    async def test_too_many_classes_are_one_finding(self, agent: httpx.AsyncClient) -> None:
        answer = await save(agent, symbolClasses=[f"class-{index}" for index in range(65)])

        assert findings(answer) == [{"location": "body.symbolClasses", "type": "too_long"}]

    async def test_a_class_list_as_a_string_is_one_finding(
        self, agent: httpx.AsyncClient
    ) -> None:
        """The form of the field is provisional (W1-01 measures it); a list it is today."""
        answer = await save(agent, symbolClasses='["a"]')

        assert findings(answer) == [{"location": "body.symbolClasses", "type": "list_type"}]

    async def test_an_unknown_subexercise_is_404_and_writes_nothing(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        answer = await save(agent, subexerciseId="sub_nowhere")

        assert answer.status_code == 404
        assert answer.json()["error"]["code"] == "not_found"
        assert MARKER not in answer.text
        assert chain(saving_app, "sub_nowhere") == []

    @pytest.mark.parametrize("secret", [None, "", "wrong-secret-of-the-right-length-xxxxxxxxx"])
    async def test_without_or_with_a_wrong_secret_it_is_the_404_of_every_agent_route(
        self, saving_app: Any, secret: str | None
    ) -> None:
        headers = {} if secret is None else {"x-oracle-agent-secret": secret}
        async with run_lifespan(saving_app), inner_door(saving_app) as client:
            refused_save = await client.post(
                ORACLE_SAVE_SOLUTION_PATH, json=body(), headers=headers
            )
            refused_classes = await client.get(ORACLE_SYMBOL_CLASSES_PATH, headers=headers)
            refused_get = await client.get(
                ORACLE_SOLUTION_PATH.format(subexerciseId=SUB), headers=headers
            )
            refused_reconsult = await client.post(
                ORACLE_RECONSULT_PATH, json={"subexerciseId": SUB, "query": "?"}, headers=headers
            )
            written = chain(saving_app)

        assert refused_save.status_code == 404
        assert refused_save.json()["error"]["code"] == "not_found"
        assert comparable(refused_save) == comparable(refused_get) == comparable(refused_reconsult)
        assert comparable(refused_classes) == comparable(refused_get)
        assert written == []

    async def test_a_body_over_the_limit_is_refused_like_at_the_other_routes(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        """The test settings bound a body at 64 KiB — `POST /reconsult` the same way."""
        huge = "y" * (70 * 1024)

        too_big = await save(agent, solutionMd=huge)
        too_big_reconsult = await agent.post(
            ORACLE_RECONSULT_PATH, json={"subexerciseId": SUB, "query": huge}
        )

        assert too_big.status_code == 413
        assert too_big.json()["error"]["code"] == "payload_too_large"
        assert comparable(too_big) == comparable(too_big_reconsult)
        assert chain(saving_app) == []


# --- A6 ------------------------------------------------------------------------------------


class TestSymbolClasses:
    async def test_the_list_is_exactly_the_class_block_module_b_gets(
        self, agent: httpx.AsyncClient, saving_app: Any, provider: RoutedProvider
    ) -> None:
        """Equal to what module B **receives** — captured from a scripted run of it —
        and not empty. The scripted run costs nothing; it is the only way to read
        the block as module B sees it rather than as this file thinks it does.
        """
        builders.lege_teilaufgabe_an(
            saving_app.state.datenbank, teilaufgabe_id="sub_b", aufgabe_id="ex_b"
        )
        await get_solution(agent, "sub_b")
        [solve] = provider.calls_for(RoutedProvider.SOLVER_SCHEMA)
        [vocabulary] = [
            block.text
            for block in solve.user_blocks
            if getattr(block, "text", "").startswith("symbol_class_vocabulary:")
        ]
        module_b = json.loads(vocabulary.split(":\n", 1)[1])["classes"]

        answer = await agent.get(ORACLE_SYMBOL_CLASSES_PATH)

        assert answer.status_code == 200, answer.text
        lines = answer.json()["symbolClassesMd"].split("\n")
        assert len(lines) >= 10, lines
        assert lines == [f"{entry['id']}: {entry['label']}" for entry in module_b]

    async def test_the_ids_are_the_topics_and_stages_of_the_catalog_in_its_order(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        """Against the master data, read with SQL and not with the reader under test."""
        rows = saving_app.state.datenbank.abfragen(
            "SELECT id FROM symbol_classes WHERE axis = 'stufe' "
            "OR (art = 'fach' AND parent_id IS NOT NULL) ORDER BY position"
        )
        from_the_tables = [str(row["id"]) for row in rows]

        answer = await agent.get(ORACLE_SYMBOL_CLASSES_PATH)
        ids = [line.split(": ", 1)[0] for line in answer.json()["symbolClassesMd"].split("\n")]

        assert len(from_the_tables) >= 10
        assert ids == from_the_tables

    async def test_the_body_is_one_flat_string(self, agent: httpx.AsyncClient) -> None:
        """Flat, so the platform can assign it to one dynamic variable."""
        answer = (await agent.get(ORACLE_SYMBOL_CLASSES_PATH)).json()

        assert list(answer) == ["symbolClassesMd"]
        assert isinstance(answer["symbolClassesMd"], str)

    async def test_known_classes_extend_the_palette_and_unknown_ones_are_dropped(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        before = palette(saving_app)
        new = [c for c in known_classes(saving_app) if c not in before][:2]

        await save(agent, symbolClasses=[new[0], INVENTED_CLASS, before[0], new[1], new[0]])

        assert palette(saving_app) == (*before, *new)

    async def test_the_latch_turns_the_extension_away(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        Inhalte(saving_app.state.datenbank).set_symbol_latch(SUB, locked=True)
        before = palette(saving_app)
        new = next(c for c in known_classes(saving_app) if c not in before)

        saved = await save(agent, symbolClasses=[new])

        assert saved.json()["status"] == "saved"
        assert palette(saving_app) == before
        assert chain(saving_app) == [(1, "agent", CONVERSATION)]

    @pytest.mark.parametrize("classes", [_ABSENT, None, []])
    async def test_without_classes_the_palette_stays(
        self, agent: httpx.AsyncClient, saving_app: Any, classes: Any
    ) -> None:
        before = palette(saving_app)

        assert (await save(agent, symbolClasses=classes)).status_code == 200
        assert palette(saving_app) == before

    async def test_a_repetition_leaves_the_palette_alone(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        await save(agent)
        before = palette(saving_app)
        new = next(c for c in known_classes(saving_app) if c not in before)

        await save(agent, symbolClasses=[new])

        assert palette(saving_app) == before

    async def test_at_most_module_bs_number_of_classes_is_added(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        before = palette(saving_app)
        new = [c for c in known_classes(saving_app) if c not in before]
        assert len(new) > MAX_SAVED_CLASSES

        await save(agent, symbolClasses=new)

        assert palette(saving_app) == (*before, *new[:MAX_SAVED_CLASSES])

    async def test_a_repeated_id_takes_one_place_under_the_cap(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        """A known id sent as often as the cap allows, then one more known id: both
        are taken. A repeated id counts once — and, as in module B's check, a
        repeated **known** id is no drop.
        """
        before = palette(saving_app)
        first, second = [c for c in known_classes(saving_app) if c not in before][:2]

        with every_log_line() as lines:
            await save(agent, symbolClasses=[first] * MAX_SAVED_CLASSES + [second])

        assert palette(saving_app) == (*before, first, second)
        [line] = save_lines(lines)
        assert (line["accepted_class_count"], line["dropped_class_count"]) == (2, 0)

    def test_the_cap_is_module_bs_number(self) -> None:
        """Written out in `app/oracle/save_solution.py` so that it outlives module B."""
        assert MAX_SAVED_CLASSES == MAX_SYMBOLKLASSEN == 8


# --- A7 ------------------------------------------------------------------------------------


def save_lines(lines: list[str]) -> list[dict[str, Any]]:
    """The JSON lines of the save event among everything captured."""
    found = []
    for line in lines:
        if line.startswith("{") and f'"event":"{SAVE_EVENT}"' in line:
            found.append(json.loads(line))
    return found


def carrying(marker: str, lines: list[str]) -> list[str]:
    return [line for line in lines if marker in line]


class TestTheLogLine:
    async def test_one_line_per_save_with_the_fields_of_the_order(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        before = palette(saving_app)
        new = next(c for c in known_classes(saving_app) if c not in before)

        with every_log_line() as lines:
            await save(agent, symbolClasses=[new, INVENTED_CLASS])

        [line] = save_lines(lines)
        # The instance's name is added by the formatter to every line (order 43).
        assert set(line) - {"level", "logger", "message", *INSTANCE_FIELDS} <= SAFE_FIELDS
        assert {
            key: line[key] for key in line if key not in {"request_id", *INSTANCE_FIELDS}
        } == {
            "level": "INFO",
            "logger": "tih.oracle",
            "message": "save-solution",
            "event": SAVE_EVENT,
            "subexercise_id": SUB,
            "sub_conversation_id": CONVERSATION,
            "char_count": len(TEXT),
            "truncated": False,
            "outcome": "saved",
            "version": 1,
            "accepted_class_count": 1,
            "dropped_class_count": 1,
            "refused_class_count": 0,
        }
        assert line["request_id"]

    async def test_truncated_turns_true_one_character_past_the_limit(
        self, roomy_agent: httpx.AsyncClient
    ) -> None:
        """Exactly `MAX_SOLUTION_MD` characters are kept as they are; one more is cut."""
        at_the_limit = TEXT + "x" * (MAX_SOLUTION_MD - len(TEXT))
        one_past = at_the_limit + "y"
        assert len(at_the_limit) == MAX_SOLUTION_MD

        with every_log_line() as lines:
            await save(roomy_agent, solutionMd=at_the_limit)
            kept_whole = (await get_solution(roomy_agent))["solutionMd"]
            await save(roomy_agent, solutionMd=one_past)
            cut = (await get_solution(roomy_agent))["solutionMd"]

        assert [
            (line["char_count"], line["truncated"], line["version"]) for line in save_lines(lines)
        ] == [(MAX_SOLUTION_MD, False, 1), (MAX_SOLUTION_MD + 1, True, 2)]
        assert kept_whole == at_the_limit
        assert len(cut) == MAX_SOLUTION_MD
        assert cut.endswith(
            f"[truncated by the host: {MAX_SOLUTION_MD + 1} characters exceeded the limit of "
            f"{MAX_SOLUTION_MD}]"
        )

    async def test_a_repetition_a_kept_version_and_the_latch_say_so(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        with every_log_line() as lines:
            await save(agent)
            await save(agent)
        assert [line["outcome"] for line in save_lines(lines)] == ["saved", "repeat"]
        assert [line["version"] for line in save_lines(lines)] == [1, 1]

        Inhalte(saving_app.state.datenbank).set_symbol_latch(SUB, locked=True)
        new = next(c for c in known_classes(saving_app) if c not in palette(saving_app))
        with every_log_line() as lines:
            await save(agent, solutionMd=TEXT + "\nv2", symbolClasses=[new])
        [latched] = save_lines(lines)
        assert (latched["outcome"], latched["refused_class_count"]) == ("saved", 1)

    async def test_a_kept_curated_version_says_kept(
        self, agent: httpx.AsyncClient, saving_app: Any
    ) -> None:
        lay_down_curated(saving_app)

        with every_log_line() as lines:
            await save(agent)

        [line] = save_lines(lines)
        assert (line["outcome"], line["version"]) == ("curated_kept", 1)

    async def test_an_unknown_subexercise_says_not_found(self, agent: httpx.AsyncClient) -> None:
        with every_log_line() as lines:
            await save(agent, subexerciseId="sub_nowhere")

        [line] = save_lines(lines)
        assert (line["outcome"], line["subexercise_id"]) == ("not_found", "sub_nowhere")

    async def test_the_marker_is_in_no_line_whatever_happened(
        self, agent: httpx.AsyncClient, saving_app: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Saved, repeated, kept, refused with 422 — the marker in the solution
        and in the refused field —, not found, and a forced failure in the write
        path whose exception **quotes the text**.
        """
        with every_log_line() as lines:
            await save(agent)
            await save(agent)
            await save(agent, probeSubexerciseMd=MARKER)
            await save(agent, solutionMd=f"{TEXT}", subConversationId=f"bad {MARKER}")
            await save(agent, subexerciseId="sub_nowhere")
            lay_down_curated(saving_app, text=f"curated {MARKER}")
            await save(agent, solutionMd=TEXT + "\nafter the curated one")

            def broken(self: Inhalte, **kwargs: Any) -> Any:
                raise RuntimeError(f"the write broke on {kwargs['solution_md']}")

            monkeypatch.setattr(Inhalte, "save_agent_version", broken)
            failed = await save(agent, solutionMd=TEXT + "\nforced failure")

        assert failed.status_code == 500
        assert failed.json()["error"]["code"] == "internal_error"
        assert MARKER not in failed.text
        outcomes = [line["outcome"] for line in save_lines(lines)]
        # The two bodies refused with 422 have a line of their own since a refused
        # save is logged (`tests/oracle/test_save_solution_rejected.py`).
        assert outcomes == [
            "saved",
            "repeat",
            "rejected",
            "rejected",
            "not_found",
            "curated_kept",
            "failed",
        ]
        assert save_lines(lines)[-1]["reason"] == "RuntimeError"
        assert len(lines) >= 40, len(lines)
        assert carrying(MARKER, lines) == []

    def test_the_search_finds_the_marker_where_it_is(self) -> None:
        """The counter-probe of the search above: a line that carries the marker."""
        record = logging.LogRecord("tih.oracle", logging.INFO, __file__, 1, MARKER, None, None)

        assert carrying(MARKER, [SafeJsonFormatter().format(record)])


# --- A8 ------------------------------------------------------------------------------------


class TestOnlyOnTheAgentListener:
    """The agent listener serves the two routes; the client and the console
    listener answer them as a path that does not exist.

    The client listener is the inner one, `127.0.0.1:8080`: it serves the agent
    realm too, **behind the secret** — like `get-solution` and `reconsult`
    (`app/aussen.py`). The browser has no secret, so to it the routes are a path
    that does not exist. The console listener does not serve them at all.
    """

    async def test_through_the_outer_gate_both_answer_with_the_secret(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        async with built_admin_app(
            eingerichteter_pfad, clock, id_factory, solve_with=None
        ) as built:
            builders.lege_teilaufgabe_an(
                built.state.datenbank, teilaufgabe_id=SUB, aufgabe_id=EXERCISE
            )
            async with outer_door(built) as outer:
                saved = await outer.post(
                    ORACLE_SAVE_SOLUTION_PATH, json=body(), headers=agent_headers()
                )
                classes = await outer.get(ORACLE_SYMBOL_CLASSES_PATH, headers=agent_headers())
                without = await outer.post(ORACLE_SAVE_SOLUTION_PATH, json=body())
                unknown = await outer.post("/save-solution-nowhere", json=body())

        assert saved.status_code == 200, saved.text
        assert saved.json()["status"] == "saved"
        assert classes.status_code == 200
        assert "access-control-allow-origin" not in saved.headers
        assert comparable(without) == comparable(unknown)

    async def test_the_console_listener_answers_them_as_a_path_that_does_not_exist(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        async with built_admin_app(
            eingerichteter_pfad, clock, id_factory, solve_with=None
        ) as built:
            builders.lege_teilaufgabe_an(
                built.state.datenbank, teilaufgabe_id=SUB, aufgabe_id=EXERCISE
            )
            both = {**agent_headers(), **key_headers()}
            async with admin_door(built) as console:
                saved = await console.post(ORACLE_SAVE_SOLUTION_PATH, json=body(), headers=both)
                classes = await console.get(ORACLE_SYMBOL_CLASSES_PATH, headers=both)
                unknown_post = await console.post(
                    "/save-solution-nowhere", json=body(), headers=both
                )
                unknown_get = await console.get("/symbol-classes-nowhere", headers=both)
            written = chain(built)

        assert saved.status_code == 404
        assert comparable(saved) == comparable(unknown_post)
        assert comparable(classes) == comparable(unknown_get)
        assert written == []

    async def test_the_client_listener_answers_the_browser_as_a_path_that_does_not_exist(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        async with built_admin_app(
            eingerichteter_pfad, clock, id_factory, solve_with=None
        ) as built:
            builders.lege_teilaufgabe_an(
                built.state.datenbank, teilaufgabe_id=SUB, aufgabe_id=EXERCISE
            )
            browser = {"origin": "http://localhost:5173"}
            async with inner_door(built) as inner:
                saved = await inner.post(ORACLE_SAVE_SOLUTION_PATH, json=body())
                classes = await inner.get(ORACLE_SYMBOL_CLASSES_PATH)
                unknown_post = await inner.post("/save-solution-nowhere", json=body())
                unknown_get = await inner.get("/symbol-classes-nowhere")
                from_a_page = [
                    await inner.post(ORACLE_SAVE_SOLUTION_PATH, json=body(), headers=browser),
                    await inner.get(ORACLE_SYMBOL_CLASSES_PATH, headers=browser),
                ]
            written = chain(built)

        assert saved.status_code == 404
        assert comparable(saved) == comparable(unknown_post)
        assert comparable(classes) == comparable(unknown_get)
        # And to a page that asks with an origin: no CORS grant on either — the
        # same as `get-solution` (`tests/integration/test_realm_grenze.py`).
        assert [answer.status_code for answer in from_a_page] == [404, 404]
        assert all("access-control-allow-origin" not in answer.headers for answer in from_a_page)
        assert written == []


# --- Scope point 8: the console shows an agent version for what it is ----------------------


class TestTheConsoleShowsAnAgentVersion:
    """Point 8 of the order: nothing new in the console — only that a version of
    the new origin appears rightly in the views that exist."""

    async def test_the_catalog_says_saved_by_the_agent_and_names_no_run(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        from app.admin import curated
        from app.admin.router import CATALOG_PATH, CURATED_VERSIONS_PATH

        async with built_admin_app(
            eingerichteter_pfad, clock, id_factory, solve_with=None
        ) as built:
            builders.lege_teilaufgabe_an(
                built.state.datenbank, teilaufgabe_id=SUB, aufgabe_id=EXERCISE
            )
            async with outer_door(built) as outer:
                await outer.post(ORACLE_SAVE_SOLUTION_PATH, json=body(), headers=agent_headers())
            async with admin_door(built) as console:
                catalog = await console.get(f"{CATALOG_PATH}?limit=50", headers=key_headers())
                versions = await console.get(
                    CURATED_VERSIONS_PATH.format(subexerciseId=SUB), headers=key_headers()
                )

        [sheet] = [s for s in catalog.json()["sheets"] if s["exerciseId"] == EXERCISE]
        [part] = sheet["subexercises"]
        assert [(v["version"], v["origin"], v["run"], v["runId"]) for v in part["versions"]] == [
            (1, "agent", curated.SAVED_BY_AGENT, None)
        ]
        # The cost column says why it is empty, as for a curated version: the run
        # took place on the agent platform — not "no run yet".
        assert (part["costs"], part["costNote"]) == ({}, curated.SAVED_BY_AGENT)
        assert versions.status_code == 200, versions.text
        [version] = versions.json()["versions"]
        assert (version["origin"], version["curated"], version["solutionMd"]) == (
            "agent",
            False,
            TEXT,
        )

    def test_the_page_words_the_code_and_names_the_origin(self) -> None:
        from app.admin import console, curated

        script = (console.STATIC_ROOT / console.SCRIPT_FILE).read_text(encoding="utf-8")

        assert f'const SAVED_BY_AGENT = "{curated.SAVED_BY_AGENT}";' in script
        assert "if (version.run === SAVED_BY_AGENT)" in script
        assert "if (costNote === SAVED_BY_AGENT) return SAVED_BY_AGENT_TEXT;" in script
        assert 'agent: "Oracle-Agent"' in script


# --- A11: the documentation names the routes ------------------------------------------------


def test_the_readme_and_the_manual_name_every_agent_route() -> None:
    """The other direction to `tests/contract/test_betriebsanleitung.py` (which holds
    that every route the documents name exists): every agent route is named in
    both — they are what the operator enters in the agent platform.
    """
    from app.oracle.router_agent import alle_pfade
    from tests.baum import BAUM

    routes = alle_pfade()
    readme = (BAUM / "README.md").read_text(encoding="utf-8")
    manual = (BAUM / "docs" / "betrieb.md").read_text(encoding="utf-8")

    assert len(routes) >= 4
    missing = sorted(
        (document, route)
        for route in routes
        for document, text in (("README.md", readme), ("docs/betrieb.md", manual))
        if f"{route}`" not in text
    )
    assert missing == [], missing
