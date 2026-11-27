"""The read path of `GET /get-solution/{subexerciseId}` — without module B.

The contract of the answer and the way it is read from the store live in
`app/oracle/read_solution.py`, outside module B, so that they stay when module
B goes. This file holds what has to stay true then:

- a stored solution is read with exactly one line `oracle_solution_read`, and
  **no run** — until now the only assertion on that line hung on the tests of
  module B (`tests/oracle/test_security.py`);
- an ambiguity wins over a stored version, an unknown id is a `404`;
- the read contract is defined in exactly one place, and no module under `app/`
  outside module B takes its names from module B.
"""

from __future__ import annotations

import ast
import json
import pathlib
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.core.errors import ErrorCode, HostError
from app.core.ids import FixedClock, SequenceIdFactory
from app.core.logging import SafeJsonFormatter
from app.main import create_app
from app.oracle import read_solution as read_module
from app.oracle import solver
from app.oracle.composition import install_oracle_module
from app.oracle.read_solution import (
    Loesungsantwort,
    Loesungsstand,
    StoredState,
    read_solution,
    stored_state,
)
from app.oracle.router_agent import ORACLE_SOLUTION_PATH
from app.oracle.solver import contracts as solver_contracts
from app.storage.datenbank import Datenbank
from app.storage.inhalte import Inhalte, Teilaufgabe
from tests.admin_support import every_log_line
from tests.baum import BAUM, MINDESTENS, READ_CONTRACT_AREA, python_dateien
from tests.conftest import agent_headers, run_lifespan
from tests.oracle import builders
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import make_module

SUB = "sub_read"
EXERCISE = "ex_read"
READ_EVENT = "oracle_solution_read"

#: Stands in the stored solution and is searched for in the answer.
STORED_MARKER = "READ-PATH-STORED-MARKER-k3Vb"
STORED_TEXT = f"## Final answer\n\n$x = 2$\n\n{STORED_MARKER}\n"

#: The names of the read contract that moved out of module B.
MOVED_NAMES = frozenset({"Loesungsantwort", "Loesungsstand", "LOESUNGSTRAGENDE_FELDER"})

#: The module B packages that may still take the names from `app.oracle.solver`.
MODULE_B = "app/oracle/solver/"

#: Planted sources that take a moved name through module B's package or one of
#: its modules as an attribute — each with the names that must be found.
PLANTED_ATTRIBUTE_REFERENCES: dict[str, set[str]] = {
    "from app.oracle import solver as _pkg\n_X = _pkg.Loesungsstand\n": {"Loesungsstand"},
    "from app.oracle import solver\nx = solver.Loesungsantwort\n": {"Loesungsantwort"},
    "from app.oracle.solver import contracts\nx = contracts.Loesungsstand\n": {"Loesungsstand"},
    "import app.oracle.solver as b\nx = b.LOESUNGSTRAGENDE_FELDER\n": {"LOESUNGSTRAGENDE_FELDER"},
    "import app.oracle.solver.contracts\nx = app.oracle.solver.contracts.Loesungsantwort\n": {
        "Loesungsantwort"
    },
    "import app.oracle.solver\nx = app.oracle.solver.Loesungsstand\n": {"Loesungsstand"},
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


class TestTheReadPathItself:
    """`read_solution()` on its own — the shape the agent route keeps after the cut."""

    @staticmethod
    def recording(calls: list[Teilaufgabe]) -> Any:
        async def when_absent(teilaufgabe: Teilaufgabe) -> Loesungsantwort:
            calls.append(teilaufgabe)
            return Loesungsantwort(
                subexercise_id=teilaufgabe.id,
                status=Loesungsstand.PENDING,
                retry_after_seconds=5.0,
            )

        return when_absent

    async def test_a_stored_version_never_asks_the_caller(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        builders.lege_teilaufgabe_an(eingerichtete_datenbank, teilaufgabe_id=SUB)
        builders.lege_loesung_an(
            eingerichtete_datenbank, teilaufgabe_id=SUB, solution_md=STORED_TEXT
        )
        calls: list[Teilaufgabe] = []

        answer = await read_solution(
            Inhalte(eingerichtete_datenbank), SUB, when_absent=self.recording(calls)
        )

        assert (answer.status, answer.solution_md) == (Loesungsstand.READY, STORED_TEXT)
        assert calls == []

    async def test_an_empty_store_hands_over_to_the_caller_once(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        builders.lege_teilaufgabe_an(eingerichtete_datenbank, teilaufgabe_id=SUB)
        calls: list[Teilaufgabe] = []

        with every_log_line() as lines:
            answer = await read_solution(
                Inhalte(eingerichtete_datenbank), SUB, when_absent=self.recording(calls)
            )

        assert answer.status is Loesungsstand.PENDING
        assert [teilaufgabe.id for teilaufgabe in calls] == [SUB]
        # The line carries the state the caller answered with.
        assert [line["reason"] for line in read_lines(lines)] == ["pending"]

    async def test_an_unknown_id_raises_not_found_and_asks_nobody(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        calls: list[Teilaufgabe] = []

        with pytest.raises(HostError) as raised:
            await read_solution(
                Inhalte(eingerichtete_datenbank), "sub_nobody", when_absent=self.recording(calls)
            )

        assert raised.value.code is ErrorCode.NOT_FOUND
        assert raised.value.details == {"module": "oracle", "reason": "no_subexercise"}
        assert calls == []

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


# --- Where the read contract lives -------------------------------------------------------


def classes_defined(datei: pathlib.Path) -> set[str]:
    baum = ast.parse(datei.read_text(encoding="utf-8"), filename=str(datei))
    return {knoten.name for knoten in baum.body if isinstance(knoten, ast.ClassDef)}


#: The package of module B, and the one module of it that offered the contract.
MODULE_B_PACKAGE = "app.oracle.solver"


def names_taken_from_module_b(source: str, filename: str = "<planted>") -> set[str]:
    """The moved names a source takes from module B — in every form Python offers.

    - `from app.oracle.solver import Loesungsantwort` (or from a module below it)
    - the package or one of its modules bound to a name — `from app.oracle import
      solver`, `from app.oracle.solver import contracts`, `import app.oracle.solver
      as b` — and a moved name read from it as an attribute (`solver.Loesungsstand`)
    - `import app.oracle.solver…` and the dotted path itself
      (`app.oracle.solver.contracts.Loesungsantwort`)
    """
    baum = ast.parse(source, filename=filename)
    found: set[str] = set()
    #: Names bound to module B's package or to one of its modules.
    bound: set[str] = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.ImportFrom) and knoten.level == 0:
            module = knoten.module or ""
            for alias in knoten.names:
                full = f"{module}.{alias.name}"
                if module.startswith(MODULE_B_PACKAGE) and alias.name in MOVED_NAMES:
                    found.add(alias.name)
                elif full == MODULE_B_PACKAGE or (
                    module.startswith(MODULE_B_PACKAGE) and alias.name not in MOVED_NAMES
                    and alias.name[:1].islower()
                ):
                    bound.add(alias.asname or alias.name)
        elif isinstance(knoten, ast.Import):
            for alias in knoten.names:
                if alias.name.startswith(MODULE_B_PACKAGE) and alias.asname:
                    bound.add(alias.asname)
    for knoten in ast.walk(baum):
        if not (isinstance(knoten, ast.Attribute) and knoten.attr in MOVED_NAMES):
            continue
        holder = ast.unparse(knoten.value)
        if holder in bound or holder.startswith(MODULE_B_PACKAGE):
            found.add(knoten.attr)
    return found


class TestTheReadContractLivesOutsideModuleB:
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

    def test_module_b_offers_the_same_objects_and_not_copies(self) -> None:
        assert solver.Loesungsantwort is read_module.Loesungsantwort
        assert solver.Loesungsstand is read_module.Loesungsstand
        assert solver_contracts.Loesungsantwort is read_module.Loesungsantwort
        assert not hasattr(solver_contracts, "LOESUNGSTRAGENDE_FELDER")

    def test_no_module_outside_module_b_takes_the_names_from_module_b(self) -> None:
        dateien = python_dateien("app")
        outside = [
            datei for datei in dateien if not str(datei.relative_to(BAUM)).startswith(MODULE_B)
        ]
        taken = {
            str(datei.relative_to(BAUM)): found
            for datei in outside
            if (found := names_taken_from_module_b(datei.read_text(encoding="utf-8")))
        }

        assert len(outside) < len(dateien), "module B was not among the files collected"
        assert taken == {}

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

    def test_counter_probe_a_planted_import_from_module_b_is_found(self) -> None:
        planted = (
            "from app.oracle.solver import Loesungsantwort\n"
            "from app.oracle.solver.contracts import Loesungsstand as Stand\n"
            "from app.oracle.solver import LoesungsModul\n"
        )

        assert names_taken_from_module_b(planted) == {"Loesungsantwort", "Loesungsstand"}

    @pytest.mark.parametrize("planted", sorted(PLANTED_ATTRIBUTE_REFERENCES))
    def test_counter_probe_a_reference_through_the_package_is_found(self, planted: str) -> None:
        """Not only a from-import: the package bound to a name, then read as an
        attribute — the form the review planted in `app/oracle/prepare.py`."""
        assert names_taken_from_module_b(planted) == PLANTED_ATTRIBUTE_REFERENCES[planted]

    def test_every_planted_form_is_tried(self) -> None:
        assert len(PLANTED_ATTRIBUTE_REFERENCES) == 6

    def test_module_b_bound_to_a_name_without_a_moved_name_is_no_finding(self) -> None:
        """The other direction: `composition.py` may keep its `LoesungsModul`."""
        planted = (
            "from app.oracle import solver\n"
            "from app.oracle.solver import LoesungsModul\n"
            "MODUL = solver.LoesungsModul\n"
            "STAND = other.Loesungsstand\n"
        )

        assert names_taken_from_module_b(planted) == set()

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
