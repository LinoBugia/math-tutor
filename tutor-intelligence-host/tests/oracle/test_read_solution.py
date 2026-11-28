"""The read path of `GET /get-solution/{subexerciseId}` — the store, and nothing run.

The read contract (`Loesungsantwort`, `Loesungsstand`) and the read path live
in `app/oracle/read_solution.py`. Since the cut of modules B and C the route
reads the store and answers at once; the solution comes from the oracle
sub-agent through `POST /save-solution`. This file holds what is true now:

- a stored solution is read with exactly one line `oracle_solution_read`, and
  **no run**; an ambiguity wins over a stored version, an unknown id is a `404`;
- an empty store answers `pending` at once, with `retryAfterSeconds` from the row
  `solution_retry_after_seconds` — no provider call, no row in `runs`, nothing
  started that a second request could find;
- `ready`, `blocked` and the unknown id answer with the bytes they had before the
  cut (measured against the git tag `archive/oracle-modules-b-c`);
- the read contract is defined in exactly one place.
"""

from __future__ import annotations

import ast
import inspect
import json
import pathlib
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.core.errors import ErrorCode, HostError
from app.core.ids import FixedClock, SequenceIdFactory
from app.core.logging import SafeJsonFormatter
from app.main import create_app
from app.oracle.composition import install_oracle_module
from app.oracle.read_solution import (
    RETRY_AFTER_ROW,
    Loesungsstand,
    StoredState,
    read_solution,
    stored_state,
)
from app.oracle.router_agent import ORACLE_SOLUTION_PATH
from app.storage.datenbank import Datenbank
from app.storage.inhalte import MAX_AMBIGUITY, MAX_SOLUTION_MD, Inhalte
from app.storage.konfiguration import ZEILEN
from tests.admin_support import every_log_line
from tests.baum import BAUM, MINDESTENS, READ_CONTRACT_AREA, python_dateien
from tests.conftest import agent_headers, konfiguriere, run_lifespan
from tests.oracle import builders
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import make_module

SUB = "sub_read"
EXERCISE = "ex_read"
READ_EVENT = "oracle_solution_read"

#: Stands in the stored solution and is searched for in the answer.
STORED_MARKER = "READ-PATH-STORED-MARKER-k3Vb"
STORED_TEXT = f"## Final answer\n\n$x = 2$\n\n{STORED_MARKER}\n"

#: The names of the read contract.
MOVED_NAMES = frozenset({"Loesungsantwort", "Loesungsstand", "LOESUNGSTRAGENDE_FELDER"})

#: A `retryAfterSeconds` no default carries, so that an answer with it can only
#: come from the row.
CONFIGURED_RETRY = 7.5

#: The bytes the route answered with **before** the cut, measured against the
#: git tag `archive/oracle-modules-b-c` with the same rows; the request id is
#: masked. The measurement compared status, body, headers and the read line of
#: both states and found them equal.
BYTES_BEFORE_THE_CUT: dict[str, tuple[int, str]] = {
    "sub_ready": (
        200,
        '{"subexerciseId": "sub_ready", "status": "ready", '
        '"solutionMd": "## Final answer\\n\\n$x = 2$\\n"}',
    ),
    "sub_blocked": (
        200,
        '{"subexerciseId": "sub_blocked", "status": "blocked", '
        '"ambiguity": "Der Exponent ist nicht lesbar."}',
    ),
    "sub_both": (
        200,
        '{"subexerciseId": "sub_both", "status": "blocked", '
        '"ambiguity": "Steht dort x hoch 2?"}',
    ),
    "sub_unknown": (
        404,
        '{"error":{"code":"not_found","message":"Die angefragte Ressource existiert nicht.",'
        '"request_id":"<rid>","retryable":false,'
        '"details":{"module":"oracle","reason":"no_subexercise"}}}',
    ),
}


def read_lines(lines: list[str]) -> list[dict[str, Any]]:
    """The JSON lines of the read event among everything captured."""
    return [
        json.loads(line)
        for line in lines
        if line.startswith("{") and f'"event":"{READ_EVENT}"' in line
    ]


def runs_count(datenbank: Datenbank) -> int:
    row = datenbank.eine_zeile("SELECT COUNT(*) AS n FROM runs")
    assert row is not None
    return int(row["n"])


@pytest.fixture
def provider() -> RoutedProvider:
    """A provider that would answer — so that a run that started would be seen."""
    return RoutedProvider()


@pytest.fixture
def reading_app(
    settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory, provider: RoutedProvider
) -> Any:
    app = create_app(settings, clock=clock, id_factory=id_factory)
    install_oracle_module(app, make_module(settings, provider, id_factory, app.state.datenbank))
    return app


async def get_solution(app: Any, sub: str = SUB) -> tuple[httpx.Response, int]:
    """One call of the agent route — and the rows in `runs` before the host stops."""
    async with run_lifespan(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://host.test"
    ) as client:
        answer = await client.get(
            ORACLE_SOLUTION_PATH.format(subexerciseId=sub), headers=agent_headers()
        )
        return answer, runs_count(app.state.datenbank)


async def get_twice(
    app: Any, sub: str = SUB, *, between: Any = None
) -> tuple[list[httpx.Response], int]:
    """Two calls of the agent route in one run of the host, `between` in between —
    and the rows in `runs` before the host stops."""
    async with run_lifespan(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://host.test"
    ) as client:
        first = await client.get(
            ORACLE_SOLUTION_PATH.format(subexerciseId=sub), headers=agent_headers()
        )
        if between is not None:
            between()
        second = await client.get(
            ORACLE_SOLUTION_PATH.format(subexerciseId=sub), headers=agent_headers()
        )
        return [first, second], runs_count(app.state.datenbank)


class TestAStoredSolutionIsReadWithoutARun:
    async def test_ready_with_one_read_line_and_no_provider_call(
        self, reading_app: Any, provider: RoutedProvider
    ) -> None:
        datenbank = reading_app.state.datenbank
        builders.lege_teilaufgabe_an(datenbank, teilaufgabe_id=SUB, aufgabe_id=EXERCISE)
        builders.lege_loesung_an(datenbank, teilaufgabe_id=SUB, solution_md=STORED_TEXT)

        with every_log_line() as lines:
            answer, runs = await get_solution(reading_app)

        assert answer.status_code == 200, answer.text
        assert answer.json() == {
            "subexerciseId": SUB,
            "status": "ready",
            "solutionMd": STORED_TEXT,
        }
        [line] = read_lines(lines)
        assert line["logger"] == "tih.oracle"
        assert line["subexercise_id"] == SUB
        assert line["reason"] == "ready"
        assert isinstance(line["duration_ms"], int | float)
        # The read line names the state, never a word of the solution.
        assert not [text for text in lines if STORED_MARKER in text]
        # No run: no call to the provider, no row in `runs`.
        assert provider.calls == []
        assert runs == 0

    async def test_an_ambiguity_wins_over_a_stored_version(
        self, reading_app: Any, provider: RoutedProvider
    ) -> None:
        datenbank = reading_app.state.datenbank
        builders.lege_teilaufgabe_an(
            datenbank,
            teilaufgabe_id=SUB,
            aufgabe_id=EXERCISE,
            ambiguity="The exponent is not legible.",
        )
        builders.lege_loesung_an(datenbank, teilaufgabe_id=SUB, solution_md=STORED_TEXT)

        with every_log_line() as lines:
            answer, runs = await get_solution(reading_app)

        assert answer.json() == {
            "subexerciseId": SUB,
            "status": "blocked",
            "ambiguity": "The exponent is not legible.",
        }
        assert [line["reason"] for line in read_lines(lines)] == ["blocked"]
        assert provider.calls == [] and runs == 0

    async def test_an_unknown_id_is_a_404_and_no_read_line(self, reading_app: Any) -> None:
        with every_log_line() as lines:
            answer, _ = await get_solution(reading_app, "sub_nobody")

        assert answer.status_code == 404
        assert read_lines(lines) == []


class TestAnEmptyStoreAnswersPendingAndStartsNothing:
    """The one answer the cut changes: `pending` means "the store holds nothing".

    Until the cut module B started a run here and held the request open; the only
    test of `pending` hung on that run (`test_regel_z.py`). Now the answer comes
    at once, from the store and one row.
    """

    async def test_pending_with_the_row_and_no_run(
        self, settings: Settings, reading_app: Any, provider: RoutedProvider
    ) -> None:
        konfiguriere(settings.db_path, **{RETRY_AFTER_ROW: CONFIGURED_RETRY})  # type: ignore[arg-type]
        builders.lege_teilaufgabe_an(
            reading_app.state.datenbank, teilaufgabe_id=SUB, aufgabe_id=EXERCISE
        )

        with every_log_line() as lines:
            answer, runs = await get_solution(reading_app)

        assert answer.status_code == 200, answer.text
        assert answer.json() == {
            "subexerciseId": SUB,
            "status": "pending",
            "retryAfterSeconds": CONFIGURED_RETRY,
        }
        assert [line["reason"] for line in read_lines(lines)] == ["pending"]
        # Nothing run: no call to the provider, no row in `runs`.
        assert provider.calls == []
        assert runs == 0

    async def test_the_number_is_read_at_the_request_that_needs_it(
        self, settings: Settings, reading_app: Any
    ) -> None:
        """Grundsatz K: a changed row takes effect at the next request, no restart."""
        builders.lege_teilaufgabe_an(
            reading_app.state.datenbank, teilaufgabe_id=SUB, aufgabe_id=EXERCISE
        )

        answers, _ = await get_twice(
            reading_app,
            between=lambda: konfiguriere(
                settings.db_path,  # type: ignore[arg-type]
                **{RETRY_AFTER_ROW: CONFIGURED_RETRY},
            ),
        )

        assert [answer.json()["retryAfterSeconds"] for answer in answers] == [
            float(ZEILEN[RETRY_AFTER_ROW].vorgabe),
            CONFIGURED_RETRY,
        ]
        assert float(ZEILEN[RETRY_AFTER_ROW].vorgabe) == 5.0

    async def test_asking_again_finds_nothing_started(
        self, reading_app: Any, provider: RoutedProvider
    ) -> None:
        """Until the cut a second request joined the run the first had started.
        Now there is none: the second answer is the first one again."""
        builders.lege_teilaufgabe_an(
            reading_app.state.datenbank, teilaufgabe_id=SUB, aufgabe_id=EXERCISE
        )

        answers, runs = await get_twice(reading_app)

        assert [answer.json()["status"] for answer in answers] == ["pending", "pending"]
        assert answers[0].content == answers[1].content
        assert provider.calls == []
        assert runs == 0

    async def test_a_saved_solution_turns_pending_into_ready(self, reading_app: Any) -> None:
        """The way it is meant to go: nothing stored, the oracle saves, the next
        read is `ready` with exactly that text."""
        datenbank = reading_app.state.datenbank
        builders.lege_teilaufgabe_an(datenbank, teilaufgabe_id=SUB, aufgabe_id=EXERCISE)

        answers, _ = await get_twice(
            reading_app,
            between=lambda: builders.lege_loesung_an(
                datenbank, teilaufgabe_id=SUB, solution_md=STORED_TEXT
            ),
        )

        assert [answer.json()["status"] for answer in answers] == ["pending", "ready"]
        assert answers[1].json()["solutionMd"] == STORED_TEXT


class TestTheBytesAreThoseOfBeforeTheCut:
    async def test_ready_blocked_and_an_unknown_id_answer_as_before(self, app: Any) -> None:
        datenbank = app.state.datenbank
        builders.lege_teilaufgabe_an(datenbank, teilaufgabe_id="sub_ready", aufgabe_id="ex_r")
        builders.lege_loesung_an(datenbank, teilaufgabe_id="sub_ready")
        builders.lege_teilaufgabe_an(
            datenbank,
            teilaufgabe_id="sub_blocked",
            aufgabe_id="ex_b",
            ambiguity="Der Exponent ist nicht lesbar.",
        )
        builders.lege_teilaufgabe_an(
            datenbank,
            teilaufgabe_id="sub_both",
            aufgabe_id="ex_c",
            ambiguity="Steht dort x hoch 2?",
        )
        builders.lege_loesung_an(datenbank, teilaufgabe_id="sub_both", loesung_id="sol_both")

        seen: dict[str, tuple[int, str]] = {}
        async with run_lifespan(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://host.test"
        ) as client:
            for sub in BYTES_BEFORE_THE_CUT:
                answer = await client.get(
                    ORACLE_SOLUTION_PATH.format(subexerciseId=sub), headers=agent_headers()
                )
                request_id = answer.headers["x-request-id"]
                seen[sub] = (answer.status_code, answer.text.replace(request_id, "<rid>"))
                assert answer.headers["cache-control"] == "no-store"

        assert len(BYTES_BEFORE_THE_CUT) == 4
        assert seen == BYTES_BEFORE_THE_CUT


class TestTheReadPathItself:
    """`read_solution()` on its own — what the agent route calls."""

    @staticmethod
    def counting(calls: list[int], value: float = 5.0) -> Any:
        def retry_after() -> float:
            calls.append(1)
            return value

        return retry_after

    def test_a_stored_version_does_not_read_the_row(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        builders.lege_teilaufgabe_an(eingerichtete_datenbank, teilaufgabe_id=SUB)
        builders.lege_loesung_an(
            eingerichtete_datenbank, teilaufgabe_id=SUB, solution_md=STORED_TEXT
        )
        calls: list[int] = []

        answer = read_solution(
            Inhalte(eingerichtete_datenbank), SUB, retry_after=self.counting(calls)
        )

        assert (answer.status, answer.solution_md) == (Loesungsstand.READY, STORED_TEXT)
        assert calls == []

    def test_an_empty_store_is_pending_with_the_number_it_is_given(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        builders.lege_teilaufgabe_an(eingerichtete_datenbank, teilaufgabe_id=SUB)
        calls: list[int] = []

        with every_log_line() as lines:
            answer = read_solution(
                Inhalte(eingerichtete_datenbank), SUB, retry_after=self.counting(calls, 7.5)
            )

        assert (answer.status, answer.retry_after_seconds) == (Loesungsstand.PENDING, 7.5)
        assert answer.solution_md is None
        assert calls == [1]
        assert [line["reason"] for line in read_lines(lines)] == ["pending"]

    def test_an_unknown_id_raises_not_found_and_reads_no_row(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        calls: list[int] = []

        with pytest.raises(HostError) as raised:
            read_solution(
                Inhalte(eingerichtete_datenbank), "sub_nobody", retry_after=self.counting(calls)
            )

        assert raised.value.code is ErrorCode.NOT_FOUND
        assert raised.value.details == {"module": "oracle", "reason": "no_subexercise"}
        assert calls == []

    def test_the_read_path_cannot_wait(self) -> None:
        """Not a coroutine, and no `await` in its file: there is nothing to wait for."""
        source = (BAUM / "app/oracle/read_solution.py").read_text(encoding="utf-8")

        assert not inspect.iscoroutinefunction(read_solution)
        assert awaits_in(source) == 0

    def test_counter_probe_an_await_is_found(self) -> None:
        planted = "async def f(x):\n    return await x\n"

        assert awaits_in(planted) == 1

    def test_the_decision_is_ambiguity_first_then_the_store(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        inhalte = Inhalte(eingerichtete_datenbank)
        offen = builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, teilaufgabe_id="sub_open", aufgabe_id="ex_open"
        )
        geloest = builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, teilaufgabe_id="sub_solved", aufgabe_id="ex_solved"
        )
        beides = builders.lege_teilaufgabe_an(
            eingerichtete_datenbank,
            teilaufgabe_id="sub_both",
            aufgabe_id="ex_both",
            ambiguity="Unclear.",
        )
        for teil in (geloest, beides):
            builders.lege_loesung_an(
                eingerichtete_datenbank, teilaufgabe_id=teil.id, loesung_id=f"sol_{teil.id}"
            )

        states = {
            teil.id: stored_state(inhalte, teil)[0] for teil in (offen, geloest, beides)
        }

        assert states == {
            "sub_open": StoredState.ABSENT,
            "sub_solved": StoredState.STORED,
            "sub_both": StoredState.BLOCKED,
        }
        assert stored_state(inhalte, geloest)[1] is not None
        assert stored_state(inhalte, beides)[1] is None


def awaits_in(source: str) -> int:
    return sum(isinstance(knoten, ast.Await) for knoten in ast.walk(ast.parse(source)))


class TestWhatTheStoreHoldsIsWhatIsRead:
    """Moved from the tests of module B, where these held over its `hole()`:
    the statements are about the store and the read path, and they stay true."""

    @staticmethod
    def read(datenbank: Datenbank, sub: str = SUB) -> Any:
        return read_solution(Inhalte(datenbank), sub, retry_after=lambda: 5.0)

    def test_the_structure_stays_in_the_database_and_does_not_go_out(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        builders.lege_teilaufgabe_an(eingerichtete_datenbank, teilaufgabe_id=SUB)
        builders.lege_loesung_an(
            eingerichtete_datenbank,
            teilaufgabe_id=SUB,
            solution_md=STORED_TEXT,
            solution_json='{"finalAnswerMarkdown": "$x = 2$"}',
        )

        answer = self.read(eingerichtete_datenbank)
        body = answer.model_dump(mode="json", by_alias=True, exclude_none=True)

        assert body == {"subexerciseId": SUB, "status": "ready", "solutionMd": STORED_TEXT}
        stored = Inhalte(eingerichtete_datenbank).juengste_loesung(SUB)
        assert stored is not None and stored.solution_json is not None

    def test_the_youngest_version_holds(self, eingerichtete_datenbank: Datenbank) -> None:
        builders.lege_teilaufgabe_an(eingerichtete_datenbank, teilaufgabe_id=SUB)
        builders.lege_loesung_an(
            eingerichtete_datenbank, teilaufgabe_id=SUB, solution_md="first\n", loesung_id="sol_a"
        )
        builders.lege_loesung_an(
            eingerichtete_datenbank,
            teilaufgabe_id=SUB,
            solution_md="second\n",
            loesung_id="sol_b",
            origin="curated",
        )

        assert self.read(eingerichtete_datenbank).solution_md == "second\n"

    def test_an_overlong_ambiguity_is_blocked_with_a_visible_cut(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """A column over the bound of the answer must not end in a 500 (order 29a)."""
        builders.lege_teilaufgabe_an(
            eingerichtete_datenbank,
            teilaufgabe_id=SUB,
            ambiguity="Der Exponent ist nicht lesbar. " * 60,
        )

        answer = self.read(eingerichtete_datenbank)

        assert answer.status is Loesungsstand.BLOCKED
        assert answer.ambiguity is not None
        assert len(answer.ambiguity) <= MAX_AMBIGUITY
        assert "truncated by the host" in answer.ambiguity
        assert answer.ambiguity.startswith("Der Exponent ist nicht lesbar.")

    def test_an_overlong_solution_is_ready_with_a_visible_cut(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        builders.lege_teilaufgabe_an(eingerichtete_datenbank, teilaufgabe_id=SUB)
        Inhalte(eingerichtete_datenbank).schreibe_loesung(
            loesung_id="sol_lang",
            teilaufgabe_id=SUB,
            solution_md="$x = 2$\n\n" * 20_000,
            origin="solver",
            jetzt=datetime(2026, 9, 7, 12, 0, tzinfo=UTC),
        )

        answer = self.read(eingerichtete_datenbank)

        assert answer.status is Loesungsstand.READY
        assert answer.solution_md is not None
        assert len(answer.solution_md) <= MAX_SOLUTION_MD
        assert "truncated by the host" in answer.solution_md

    def test_the_database_carries_the_cut_version(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Cut **once**, when written — not at every read."""
        builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, teilaufgabe_id=SUB, ambiguity="unlesbar " * 200
        )

        gespeichert = Inhalte(eingerichtete_datenbank).teilaufgabe(SUB)

        assert gespeichert is not None
        assert len(gespeichert.ambiguity or "") <= MAX_AMBIGUITY
        assert "truncated by the host" in (gespeichert.ambiguity or "")

    def test_a_field_under_the_bound_stays_as_it_is(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """The other direction: a cut that touched every text would be worse than none."""
        builders.lege_teilaufgabe_an(
            eingerichtete_datenbank,
            teilaufgabe_id=SUB,
            ambiguity="Der Exponent ist nicht lesbar.",
        )

        assert self.read(eingerichtete_datenbank).ambiguity == "Der Exponent ist nicht lesbar."


# --- Where the read contract lives -------------------------------------------------------


def classes_defined(datei: pathlib.Path) -> set[str]:
    baum = ast.parse(datei.read_text(encoding="utf-8"), filename=str(datei))
    return {knoten.name for knoten in baum.body if isinstance(knoten, ast.ClassDef)}


class TestTheReadContractLivesInOnePlace:
    def test_it_is_defined_in_exactly_one_file_and_that_is_read_solution(self) -> None:
        """Collected over `app/oracle` — the area of the new place, with its floor
        in `tests/baum.py`. Two definitions would be two contracts; one inside
        module B would go with it."""
        orte = {
            str(datei.relative_to(BAUM)): classes_defined(datei) & MOVED_NAMES
            for datei in python_dateien(READ_CONTRACT_AREA)
        }
        defined = {ort: names for ort, names in orte.items() if names}

        assert defined == {
            "app/oracle/read_solution.py": {"Loesungsantwort", "Loesungsstand"}
        }

    def test_the_area_of_the_read_contract_has_its_floor_and_holds_the_file(self) -> None:
        """The floor of the new place: an area of `tests/baum.py` with an entry in
        `MINDESTENS`, and the read module directly in it — not below a package
        that goes with module B."""
        assert MINDESTENS[READ_CONTRACT_AREA] >= 2
        read_module_file = BAUM / "app/oracle/read_solution.py"
        assert read_module_file in python_dateien(READ_CONTRACT_AREA)
        assert read_module_file.parent == BAUM / READ_CONTRACT_AREA

    def test_the_agent_router_takes_them_from_the_read_module(self) -> None:
        """The positive control of the search above: it finds imports at all."""
        router = (BAUM / "app/oracle/router_agent.py").read_text(encoding="utf-8")
        baum = ast.parse(router)
        from_read_module = {
            alias.name
            for knoten in ast.walk(baum)
            if isinstance(knoten, ast.ImportFrom) and knoten.module == "app.oracle.read_solution"
            for alias in knoten.names
        }

        assert {"Loesungsantwort", "Loesungsstand"} <= from_read_module

    def test_the_log_line_of_the_read_path_passes_the_formatter_whole(self) -> None:
        """Every field of the read line is one the formatter lets through."""
        import logging

        record = logging.LogRecord("tih.oracle", logging.INFO, __file__, 1, "x", None, None)
        for name, value in {
            "event": READ_EVENT,
            "subexercise_id": SUB,
            "duration_ms": 1.0,
            "reason": "ready",
        }.items():
            setattr(record, name, value)

        line = json.loads(SafeJsonFormatter().format(record))

        assert {"event", "subexercise_id", "duration_ms", "reason"} <= set(line)
