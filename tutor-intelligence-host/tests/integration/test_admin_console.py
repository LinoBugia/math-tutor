"""What the console shows — and that it shows **what the command line shows** (order 43 §5-§7, §9).

Three subjects:

1. **One truth.** Every view is held against the reader the command line uses:
   the state lines against `python -m tools.datenbank stand`, the catalog
   against `baue_katalog()`, the runs against `Transkripte`. And the files of
   `app/admin/` hold no SQL of their own — as a property of the source.
2. **The seven lamps.** The order, the first red one ending the list, "not
   checked" never being green, and the knock going through the real gate.
3. **The instance has a name** — in the header, in every log line, in the
   readiness answer and in `GET /api/instance`; and a missing row is a finding.
"""

from __future__ import annotations

import ast
import json
import pathlib
import re
import shutil
from collections.abc import AsyncIterator, Mapping
from typing import Any

import pytest

from app.admin import console, lamps
from app.admin.lamps import LampState, OuterAnswer
from app.aussen import aussen_app
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import create_app
from app.storage.datenbank import verbinde
from app.storage.inhalte import Inhalte
from app.storage.konfiguration import Konfiguration, KonfigurationsError, setze
from tests.admin_support import (
    REQUEST_ID,
    SUBEXERCISE,
    TEST_ADMIN_KEY,
    admin_door,
    admin_settings,
    built_admin_app,
    client_for,
    every_log_line,
    inner_door,
    key_headers,
    wants_a_run,
)
from tests.baum import BAUM, python_dateien
from tests.conftest import JETZT, run_lifespan

#: Words that would make a string in `app/admin/` a query of its own.
SQL_WORDS = ("SELECT ", "INSERT ", "UPDATE ", "DELETE ", "PRAGMA ", "CREATE ", "DROP ")
#: Methods of `Datenbank` through which a file would ask the database itself.
DATABASE_CALLS = frozenset({"abfragen", "ausfuehren", "eine_zeile", "transaktion", "verbindung"})
#: The three static files of the console.
STATIC_FILES = (console.DOCUMENT_FILE, console.STYLE_FILE, console.SCRIPT_FILE)
#: What a build step would leave next to them.
BUILD_STEP_TRACES = ("package.json", "package-lock.json", "node_modules", "vite.config.js",
                     "tsconfig.json")
#: Values of `instance.id` that are no slug — each stops the start.
BAD_INSTANCE_IDS = ("Hat Leerzeichen", "UPPER", "-vorn", "zeilen\numbruch", "")


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(SQL_WORDS) == 7
    assert len(DATABASE_CALLS) == 5
    assert len(STATIC_FILES) == 3
    assert len(BUILD_STEP_TRACES) == 5
    assert len(BAD_INSTANCE_IDS) == 5
    assert len(lamps.LAMPS) == 7


@pytest.fixture
async def built(
    eingerichteter_pfad: pathlib.Path,
    clock: FixedClock,
    id_factory: SequenceIdFactory,
    request: pytest.FixtureRequest,
) -> AsyncIterator[Any]:
    async with built_admin_app(
        eingerichteter_pfad, clock, id_factory, with_a_run=wants_a_run(request)
    ) as app:
        yield app


async def fetch(app: Any, path: str, **params: Any) -> Any:
    async with admin_door(app) as client:
        answer = await client.get(path, params=params or None, headers=key_headers())
    assert answer.status_code == 200, (path, answer.status_code, answer.text[:200])
    return answer.json()


def gate_probe(gate: Any, calls: list[tuple[str, str]]) -> lamps.OuterProbe:
    async def probe(method: str, path: str, headers: Mapping[str, str]) -> OuterAnswer:
        calls.append((method, path))
        async with client_for(gate, "http://outer.test") as client:
            answer = await client.request(method, path, headers=dict(headers))
        return OuterAnswer(
            status=answer.status_code,
            headers={name.lower(): value for name, value in answer.headers.items()},
            body=answer.text,
        )

    return probe


# --- 1. One truth ---------------------------------------------------------------------


class TestTheConsoleShowsWhatTheCommandLineShows:
    async def test_the_state_is_the_command_line_report_verbatim(self, built: Any) -> None:
        from tools.datenbank.__main__ import main as datenbank_cli

        expected: list[str] = []
        code = datenbank_cli(
            ["--pfad", str(built.state.datenbank.pfad), "stand"], schreiben=expected.append
        )

        shown = await fetch(built, "/admin/api/state")

        assert len(expected) >= 15 and any("Schemaversion" in line for line in expected)
        assert shown["lines"] == expected and shown["exitCode"] == code == 0
        assert shown["clean"] is True and shown["findings"] == []

    async def test_a_finding_of_the_command_line_is_a_finding_of_the_console(
        self, built: Any
    ) -> None:
        built.state.datenbank.ausfuehren(
            "UPDATE config SET value = ? WHERE key = ?", ("0", "exercise_list.max_entries")
        )

        shown = await fetch(built, "/admin/api/state")

        assert shown["clean"] is False
        assert any("exercise_list.max_entries" in finding for finding in shown["findings"])

    async def test_the_configuration_is_the_table_with_default_and_deviation(
        self, built: Any
    ) -> None:
        setze(built.state.datenbank, "max_provider_runs_per_window", "40", jetzt=JETZT)
        konfiguration = Konfiguration(built.state.datenbank)

        shown = await fetch(built, "/admin/api/configuration")
        rows = {row["key"]: row for row in shown["rows"]}

        assert len(rows) >= 20
        assert list(rows) == [zeile.key for zeile in konfiguration.alle_zeilen()]
        assert shown["findings"] == konfiguration.verstoesse() == []
        assert rows["max_provider_runs_per_window"]["value"] == "40"
        assert rows["max_provider_runs_per_window"]["deviates"] is True
        assert rows["instance.id"]["deviates"] is False
        assert rows["instance.id"]["default"] == "local"
        assert {"min", "max", "outerMin", "outerMax", "purpose"} <= set(rows["instance.id"])

    @pytest.mark.needs_a_run
    async def test_the_catalog_is_baue_katalog_reshaped(self, built: Any) -> None:
        from tools.datenbank.katalog import baue_katalog

        expected = baue_katalog(built.state.datenbank, grenze=20)

        shown = await fetch(built, "/admin/api/catalog", limit=20)

        # Two sheets: the one of the stored solution and the one module A's run
        # created — a run of module A is paid on its sheet, not on a subexercise.
        assert len(expected.aufgaben) >= 2
        assert [sheet["exerciseId"] for sheet in shown["sheets"]] == [
            stand.aufgabe.id for stand in expected.aufgaben
        ]
        position = next(
            index
            for index, stand in enumerate(expected.aufgaben)
            if SUBEXERCISE in {teil.teilaufgabe.id for teil in stand.teilaufgaben}
        )
        sub = shown["sheets"][position]["subexercises"][0]
        teil = expected.aufgaben[position].teilaufgaben[0]
        assert (sub["subexerciseId"], sub["state"]) == (teil.teilaufgabe.id, teil.zustand)
        assert sub["state"] == "GELOEST" and [v["version"] for v in sub["versions"]] == [1]
        uploaded = next(
            index for index, stand in enumerate(expected.aufgaben) if "a" in stand.kosten
        )
        sheet_costs = shown["sheets"][uploaded]["costs"]
        assert sheet_costs["a"]["summary"] == str(expected.aufgaben[uploaded].kosten["a"])
        assert sheet_costs["a"]["paidRuns"] == expected.aufgaben[uploaded].kosten["a"].bezahlt == 1

    @pytest.mark.needs_a_run
    async def test_the_catalog_carries_no_solution_text_and_the_transcript_does(
        self, built: Any
    ) -> None:
        """The catalog says **that** something is solved; the transcript is
        `transkripte --voll` and says how. A marker from the solution itself
        tells the two apart.
        """
        loesung = Inhalte(built.state.datenbank).juengste_loesung(SUBEXERCISE)
        assert loesung is not None
        marker = max(re.findall(r"[^\s$\\#*]{4,}", loesung.solution_md), key=len)
        assert len(marker) >= 4

        catalog = await fetch(built, "/admin/api/catalog", limit=20)
        run_id = (await fetch(built, "/admin/api/runs"))["runs"][0]["runId"]
        transcript = await fetch(built, f"/admin/api/runs/{run_id}")

        assert marker not in json.dumps(catalog, ensure_ascii=False)
        assert transcript["rawResponse"] is not None and transcript["requestBlocks"]

    @pytest.mark.needs_a_run
    async def test_from_a_log_line_to_its_run_and_back(self, built: Any) -> None:
        """Log line → run → sheet → transcript → costs, and back.

        The run is module A's: it names the sheet it created and no
        subexercise, so it is listed with the sheet and with no subexercise.
        """
        found = (await fetch(built, "/admin/api/runs", requestId=REQUEST_ID))["runs"]
        assert len(found) == 1
        run = found[0]
        assert run["requestId"] == REQUEST_ID and run["subexerciseId"] is None

        sheets = (await fetch(built, "/admin/api/catalog", limit=200))["sheets"]
        sheet = next(entry for entry in sheets if entry["exerciseId"] == run["exerciseId"])
        assert sheet["costs"]["a"]["paidRuns"] == 1

        of_sheet = await fetch(built, f"/admin/api/exercises/{run['exerciseId']}/runs")
        assert [entry["runId"] for entry in of_sheet["runs"]] == [run["runId"]]
        of_sub = await fetch(built, f"/admin/api/subexercises/{SUBEXERCISE}/runs")
        assert of_sub["runs"] == []

        transcript = await fetch(built, f"/admin/api/runs/{run['runId']}")
        assert transcript["requestId"] == REQUEST_ID  # …and back to the log line
        assert transcript["exerciseId"] == run["exerciseId"]
        costs_and_facts = {"inputTokens", "outputTokens", "durationMs", "promptHash", "error"}
        assert costs_and_facts <= set(transcript)

        assert (await fetch(built, "/admin/api/runs", requestId="no-such-request"))["runs"] == []

    async def test_an_unknown_run_is_a_404_with_a_reason(self, built: Any) -> None:
        async with admin_door(built) as client:
            answer = await client.get("/admin/api/runs/run_nope", headers=key_headers())
        assert answer.status_code == 404
        assert answer.json()["error"]["details"] == {"module": "admin", "reason": "no_run"}


class TestTheAdminFilesAskTheDatabaseNothingThemselves:
    """*"ein Leseweg, der nur in der Konsole existiert, ist verboten"* — as a
    property of the source, over every file of `app/admin/`.
    """

    @staticmethod
    def own_queries(source: str) -> list[str]:
        tree = ast.parse(source)
        docstrings = {
            id(node.body[0].value)
            for node in ast.walk(tree)
            if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
        }
        found = [
            f"string: {node.value[:40]!r}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
            and any(word in node.value.upper() for word in SQL_WORDS)
        ]
        found += [
            f"call: .{node.attr}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and node.attr in DATABASE_CALLS
        ]
        return found

    def test_no_file_of_the_admin_package_holds_a_query(self) -> None:
        files = [datei for datei in python_dateien("app") if datei.parent.name == "admin"]

        assert len(files) >= 6, [datei.name for datei in files]
        for datei in files:
            assert self.own_queries(datei.read_text(encoding="utf-8")) == [], datei.name

    def test_the_check_finds_a_query_when_there_is_one(self) -> None:
        planted = 'def count(db):\n    return db.abfragen("SELECT COUNT(*) FROM runs")\n'

        assert self.own_queries(planted) == [
            "string: 'SELECT COUNT(*) FROM runs'",
            "call: .abfragen",
        ]


# --- The document -----------------------------------------------------------------------


class TestTheConsoleDocument:
    async def test_it_is_one_document_with_a_nonce_and_without_the_key(self, built: Any) -> None:
        async with admin_door(built) as client:
            answer = await client.get("/admin", params={"key": TEST_ADMIN_KEY})
        policy = answer.headers["content-security-policy"]
        nonce = re.search(r"script-src 'nonce-([^']+)'", policy)

        assert answer.status_code == 200 and nonce is not None
        assert f'<script nonce="{nonce.group(1)}">' in answer.text
        assert f'<style nonce="{nonce.group(1)}">' in answer.text
        assert "default-src 'none'" in policy and "unsafe-inline" not in policy
        assert console.STYLE_MARK not in answer.text and console.SCRIPT_MARK not in answer.text
        assert TEST_ADMIN_KEY not in answer.text
        assert answer.headers["cache-control"] == "no-store"
        assert answer.headers["referrer-policy"] == "no-referrer"

    async def test_two_answers_carry_two_nonces(self, built: Any) -> None:
        async with admin_door(built) as client:
            first = await client.get("/admin", headers=key_headers())
            second = await client.get("/admin", headers=key_headers())
        assert first.headers["content-security-policy"] != second.headers["content-security-policy"]

    def test_the_page_loads_nothing_from_the_net(self) -> None:
        """No external source: no URL with a scheme, no protocol-relative one, no
        `@import`, no `src=`/`href=` beyond the two marks of the document.
        """
        for name in STATIC_FILES:
            text = (console.STATIC_ROOT / name).read_text(encoding="utf-8")
            assert len(text) > 500, name
            assert not re.findall(r"""(?:https?:)?//[\w.-]+\.\w{2,}""", text), name
            assert "@import" not in text and "url(" not in text, name
        document = (console.STATIC_ROOT / console.DOCUMENT_FILE).read_text(encoding="utf-8")
        linked = re.findall(r"""(?:src|href)="([^"#][^"]*)\"""", document)
        assert linked == ["console.css", "console.js"]

    def test_there_is_no_build_step(self) -> None:
        """No package manifest, no bundler configuration, no node_modules."""
        for name in STATIC_FILES:
            assert (console.STATIC_ROOT / name).is_file(), name
        for ort in (console.STATIC_ROOT, console.STATIC_ROOT.parent, BAUM):
            for trace in BUILD_STEP_TRACES:
                assert not (ort / trace).exists(), (ort, trace)

    def test_a_missing_mark_is_loud(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
        for name in STATIC_FILES:
            shutil.copy(console.STATIC_ROOT / name, tmp_path / name)
        broken = (tmp_path / console.DOCUMENT_FILE).read_text(encoding="utf-8")
        (tmp_path / console.DOCUMENT_FILE).write_text(
            broken.replace(console.SCRIPT_MARK, ""), encoding="utf-8"
        )
        monkeypatch.setattr(console, "STATIC_ROOT", tmp_path)

        with pytest.raises(console.ConsoleDocumentError, match="exactly one line"):
            console.render("n")


# --- 2. The seven lamps -------------------------------------------------------------------


class TestTheSevenLamps:
    def test_the_order_is_the_order_of_the_manual(self) -> None:
        assert [number for number, _, _ in lamps.LAMPS] == [1, 2, 3, 4, 5, 6, 7]
        assert [key for _, key, _ in lamps.LAMPS] == [
            "ready", "agent_realm", "branch", "outside_learns_nothing",
            "upload_closed_from_outside", "cap", "clean_start",
        ]

    @pytest.mark.needs_a_run
    async def test_with_a_real_gate_the_first_six_hold(self, built: Any) -> None:
        calls: list[tuple[str, str]] = []
        built.state.admin_outer_probe = gate_probe(aussen_app(built), calls)

        result = await lamps.evaluate(built)
        states = {lamp["number"]: lamp["state"] for lamp in result["lamps"]}

        assert [states[number] for number in range(1, 7)] == ["green"] * 6
        assert calls == [
            ("GET", lamps.KNOCK_PATH), ("GET", lamps.NOWHERE_PATH), ("POST", lamps.UPLOAD_PATH),
        ]
        # The run of the fixture is no replay run: the starting point is not clean.
        assert states[7] == "red" and result["firstRed"] == 7

    async def test_the_first_red_lamp_ends_the_list_and_nothing_after_it_runs(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """A generated agent secret makes lamp 2 red. Lamps 3 to 7 are not reached —
        and **no knock goes out**.
        """
        app = create_app(admin_settings(eingerichteter_pfad, agent_secret=None))
        calls: list[tuple[str, str]] = []
        app.state.admin_outer_probe = gate_probe(aussen_app(app), calls)

        async with run_lifespan(app):
            result = await lamps.evaluate(app)
        states = [lamp["state"] for lamp in result["lamps"]]

        assert result["firstRed"] == 2
        assert states == ["green", "red", *["not_reached"] * 5]
        assert calls == []

    async def test_without_an_outer_way_lamps_4_and_5_say_not_checked(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        app = create_app(admin_settings(eingerichteter_pfad, public_port=None))
        async with run_lifespan(app):
            result = await lamps.evaluate(app)
        states = {lamp["number"]: lamp["state"] for lamp in result["lamps"]}

        assert app.state.admin_outer_probe is None
        assert states[4] == states[5] == LampState.UNCHECKED.value != "green"
        assert states[6] == "green" and states[7] == "green" and result["firstRed"] is None

    async def test_an_open_outer_way_turns_lamp_4_red(self, built: Any) -> None:
        """Counter-probe: the knock goes to the **bare app** — a tunnel on the
        wrong port. The unknown path and the agent route now differ in CORS.
        """
        built.state.admin_outer_probe = gate_probe(built, [])

        result = await lamps.evaluate(built)
        fourth = result["lamps"][3]

        assert fourth["state"] == "red" and result["firstRed"] == 4
        assert fourth["facts"]["sameAsUnknownPath"] is False

    async def test_an_open_upload_turns_lamp_5_red(self, built: Any) -> None:
        async def upload_open(method: str, path: str, headers: Mapping[str, str]) -> OuterAnswer:
            if method == "POST":
                return OuterAnswer(status=422, headers={}, body="{}")
            return OuterAnswer(
                status=404, headers={}, body='{"error":{"code":"not_found"}}'
            )

        built.state.admin_outer_probe = upload_open

        result = await lamps.evaluate(built)

        assert result["lamps"][3]["state"] == "green"
        assert result["lamps"][4]["state"] == "red" and result["firstRed"] == 5

    async def test_the_paid_branch_demands_attention_and_does_not_end_the_list(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        app = create_app(admin_settings(eingerichteter_pfad, public_port=None))
        app.state.oracle_branch = "anthropic"
        async with run_lifespan(app):
            result = await lamps.evaluate(app)
        third = result["lamps"][2]

        assert third["state"] == "attention" and third["facts"]["costsMoney"] is True
        assert result["lamps"][5]["state"] == "green"

    async def test_a_cap_row_out_of_range_turns_lamp_6_red_with_the_readers_words(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        app = create_app(admin_settings(eingerichteter_pfad, public_port=None))
        app.state.datenbank.ausfuehren(
            "UPDATE config SET value = ? WHERE key = ?", ("0", "max_provider_runs_per_window")
        )
        async with run_lifespan(app):
            result = await lamps.evaluate(app)
        sixth = result["lamps"][5]

        assert sixth["state"] == "red" and result["firstRed"] == 6
        assert "max_provider_runs_per_window" in sixth["facts"]["findings"][0]


# --- 3. The instance has a name -------------------------------------------------------------


class TestTheInstanceHasAName:
    async def test_the_learner_gets_exactly_two_fields(self, built: Any) -> None:
        async with inner_door(built) as client:
            answer = await client.get("/api/instance", headers={"origin": "http://localhost:5173"})

        assert answer.status_code == 200
        assert answer.json() == {"id": "local", "label": "Local test instance"}
        assert answer.headers["access-control-allow-origin"] == "http://localhost:5173"

    async def test_the_readiness_answer_and_the_console_header_name_it(self, built: Any) -> None:
        async with inner_door(built) as client:
            ready = (await client.get("/health/ready")).json()
        header = await fetch(built, "/admin/api/overview")

        assert ready["instance"] == header["instance"] == {
            "id": "local", "label": "Local test instance",
        }
        assert header["listeners"] == {
            "inner": "127.0.0.1:8080", "outer": "127.0.0.1:8081", "admin": "127.0.0.1:8082",
        }

    async def test_every_log_line_carries_it_next_to_the_request_id(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        with every_log_line() as lines:
            async with built_admin_app(
                eingerichteter_pfad, clock, id_factory, with_a_run=True
            ) as app:
                await fetch(app, "/admin/api/overview")
        json_lines = [json.loads(line) for line in lines if line.startswith('{"level"')]

        # Not over nothing: the start, the request of module A's run, the
        # request of the overview, the shutdown.
        assert len(json_lines) >= 4
        assert any(
            line.get("event") == "http_request" and "request_id" in line for line in json_lines
        )
        for line in json_lines:
            assert (line.get("instance_id"), line.get("instance_label")) == (
                "local", "Local test instance",
            ), line

    async def test_a_changed_row_names_the_next_start(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            setze(datenbank, "instance.id", "kurs-7b", jetzt=JETZT)
            setze(datenbank, "instance.label", "Kurs 7b — Testlauf", jetzt=JETZT)

        app = create_app(admin_settings(eingerichteter_pfad))
        async with run_lifespan(app), inner_door(app) as client:
            assert (await client.get("/api/instance")).json() == {
                "id": "kurs-7b", "label": "Kurs 7b — Testlauf",
            }

    @pytest.mark.parametrize("value", BAD_INSTANCE_IDS)
    def test_an_id_that_is_no_slug_stops_the_start(
        self, eingerichteter_pfad: pathlib.Path, value: str
    ) -> None:
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            datenbank.ausfuehren("UPDATE config SET value = ? WHERE key = 'instance.id'", (value,))

        with pytest.raises(KonfigurationsError, match=r"instance\.id"):
            create_app(admin_settings(eingerichteter_pfad))


class TestAMissingRowIsAFinding:
    """A database from before order 43: `stand` reports the rows as missing,
    `konfiguration-anlegen` adds exactly them — and the host invents no name.
    """

    @staticmethod
    def without_the_rows(pfad: pathlib.Path) -> None:
        with verbinde(pfad, anlegen=False) as datenbank:
            datenbank.ausfuehren("DELETE FROM config WHERE key LIKE 'instance.%'")

    def test_the_host_does_not_start_and_names_the_command(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        self.without_the_rows(eingerichteter_pfad)

        with pytest.raises(KonfigurationsError, match="konfiguration-anlegen"):
            create_app(admin_settings(eingerichteter_pfad))

    def test_stand_reports_them_and_konfiguration_anlegen_adds_exactly_them(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        from tools.datenbank.__main__ import main as datenbank_cli

        self.without_the_rows(eingerichteter_pfad)
        report: list[str] = []
        datenbank_cli(["--pfad", str(eingerichteter_pfad), "stand"], schreiben=report.append)
        added: list[str] = []
        datenbank_cli(
            ["--pfad", str(eingerichteter_pfad), "konfiguration-anlegen"], schreiben=added.append
        )

        assert "  ! config-Zeile 'instance.id' fehlt." in report
        assert "  ! config-Zeile 'instance.label' fehlt." in report
        assert added[0] == "2 Zeile(n) angelegt: instance.id, instance.label"
        create_app(admin_settings(eingerichteter_pfad)).state.datenbank.schliessen()
