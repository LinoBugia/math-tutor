"""A body `POST /save-solution` refuses gets a line of its own.

Until now a `422` there left only `http_request` with path and status, and the
errors of the oracle sub-agent reach no one else: the host's log is the only
place to look. Now there is one line `oracle_save_solution` with the outcome
`rejected`, the number of findings and their pydantic error types.

What the line must never carry: anything from the body. Not a value, not a
field name, not the location of a finding — an unknown field has a name its
sender chose, and even the ids come from a body that was just refused. The
tests plant a marker in every value and in the name of an unknown field and
search every form of every log record for it.

The HTTP answer stays what it was, byte for byte (apart from the request id):
it is compared with the answer the host gives with the new line switched off.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

import app.main as main_module
from app.core.config import Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.core.middleware import AGENT_SECRET_HEADER
from app.main import create_app
from app.oracle.composition import install_oracle_module
from app.oracle.limits import MAX_ID_LENGTH
from app.oracle.router_agent import ORACLE_SAVE_SOLUTION_PATH, ORACLE_SOLUTION_PATH
from app.oracle.save_solution import SAVE_EVENT
from tests.admin_support import comparable, every_log_line
from tests.conftest import TEST_AGENT_SECRET, agent_headers, run_lifespan
from tests.oracle import builders
from tests.oracle.builders import RoutedProvider
from tests.oracle.conftest import make_module

SUB = "sub_rejected"

#: Planted in every value of the refused body and in the name of an unknown field.
MARKER = "REJECTED-BODY-MARKER-p8Lq"


#: Requests that do not pass the agent secret — none of them may get the line.
SECRETLESS_HEADERS: dict[str, dict[str, str]] = {
    "without-secret": {},
    "wrong-secret": {AGENT_SECRET_HEADER: "tstWRONG" + TEST_AGENT_SECRET[8:]},
}


def refused_body() -> dict[str, Any]:
    """A body with four findings, each carrying the marker somewhere.

    - `subexerciseId`: an id longer than the contract allows
    - `subConversationId`: the same
    - `symbolClasses`: a string where a list belongs
    - an unknown field, the marker in its **name** and in its value

    `solutionMd` is valid and carries the marker too: a value the route did not
    refuse is still a value of a refused body.
    """
    return {
        "subexerciseId": MARKER * (MAX_ID_LENGTH // len(MARKER) + 1),
        "solutionMd": f"## Final answer\n\n{MARKER}\n",
        "subConversationId": f"{MARKER}!",
        "symbolClasses": MARKER,
        f"field_{MARKER}": MARKER,
    }


def save_lines(lines: list[str]) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in lines
        if line.startswith("{") and f'"event":"{SAVE_EVENT}"' in line
    ]


@pytest.fixture
def saving_app(settings: Settings, clock: FixedClock, id_factory: SequenceIdFactory) -> Any:
    app = create_app(settings, clock=clock, id_factory=id_factory)
    install_oracle_module(
        app, make_module(settings, RoutedProvider(), id_factory, app.state.datenbank)
    )
    builders.lege_teilaufgabe_an(app.state.datenbank, teilaufgabe_id=SUB)
    return app


@pytest.fixture
async def client(saving_app: Any) -> AsyncIterator[httpx.AsyncClient]:
    async with run_lifespan(saving_app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=saving_app), base_url="http://host.test"
    ) as http:
        yield http


async def post_save(
    client: httpx.AsyncClient, payload: Any, headers: dict[str, str] | None = None
) -> httpx.Response:
    return await client.post(
        ORACLE_SAVE_SOLUTION_PATH,
        json=payload,
        headers=agent_headers() if headers is None else headers,
    )


class TestARefusedBodyHasItsLine:
    async def test_exactly_one_line_rejected_with_the_number_of_findings(
        self, client: httpx.AsyncClient
    ) -> None:
        with every_log_line() as lines:
            answer = await post_save(client, refused_body())

        assert answer.status_code == 422
        findings = answer.json()["error"]["details"]["fields"]
        assert len(findings) == 4, findings
        [line] = save_lines(lines)
        assert {key: line[key] for key in ("level", "logger", "event", "outcome")} == {
            "level": "WARNING",
            "logger": "tih.oracle",
            "event": SAVE_EVENT,
            "outcome": "rejected",
        }
        assert line["error_count"] == len(findings)
        assert line["reason"] == ",".join(sorted({finding["type"] for finding in findings}))
        assert line["request_id"] == answer.headers["x-request-id"]

    async def test_the_marker_stands_in_no_form_of_any_log_record(
        self, client: httpx.AsyncClient
    ) -> None:
        with every_log_line() as lines:
            answer = await post_save(client, refused_body())

        assert answer.status_code == 422
        # The ground set: lines were captured, the new one among them.
        assert len(save_lines(lines)) == 1 and len(lines) >= 4
        assert [text for text in lines if MARKER in text] == []
        # Nor a field name or a location of a finding — the line holds codes only.
        [line] = save_lines(lines)
        for word in ("subexerciseId", "subConversationId", "symbolClasses", "body", "field_"):
            assert word not in json.dumps(line), word

    async def test_counter_probe_the_search_finds_a_marker_that_is_logged(
        self, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The search above sees a line that carries the marker — it is not blind."""
        original = main_module._log_rejected_save

        def leaking(exc: Any) -> None:
            original(exc)
            main_module.oracle_logger.warning(
                "leak", extra={"event": SAVE_EVENT, "reason": str(exc.errors()[0]["input"])}
            )

        monkeypatch.setattr(main_module, "_log_rejected_save", leaking)
        with every_log_line() as lines:
            await post_save(client, refused_body())

        assert [text for text in lines if MARKER in text] != []

    async def test_the_count_is_the_true_one_past_the_twenty_of_the_answer(
        self, client: httpx.AsyncClient
    ) -> None:
        """The answer lists at most 20 findings; the line counts all of them."""
        many = {**refused_body(), **{f"extra_{number}_{MARKER}": MARKER for number in range(41)}}

        with every_log_line() as lines:
            answer = await post_save(client, many)

        assert answer.status_code == 422
        assert len(answer.json()["error"]["details"]["fields"]) == 20
        [line] = save_lines(lines)
        # Four findings of `refused_body()` and 41 unknown fields.
        assert line["error_count"] == 45
        assert [text for text in lines if MARKER in text] == []

    async def test_malformed_json_is_one_line_too(self, client: httpx.AsyncClient) -> None:
        with every_log_line() as lines:
            answer = await client.post(
                ORACLE_SAVE_SOLUTION_PATH,
                content=f'{{"subexerciseId": "{MARKER}"',
                headers={**agent_headers(), "content-type": "application/json"},
            )

        assert answer.status_code == 422
        [line] = save_lines(lines)
        assert (line["outcome"], line["reason"]) == ("rejected", "json_invalid")
        assert [text for text in lines if MARKER in text] == []


class TestTheAnswerStaysAsItWas:
    async def test_the_answer_is_the_one_without_the_line(
        self, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        with_line = comparable(await post_save(client, refused_body()))
        monkeypatch.setattr(main_module, "_log_rejected_save", lambda exc: None)
        without_line = comparable(await post_save(client, refused_body()))

        assert with_line == without_line
        assert with_line[0] == 422


class TestNoLineWhereItDoesNotBelong:
    def test_both_ways_past_the_secret_are_tried(self) -> None:
        assert len(SECRETLESS_HEADERS) == 2

    @pytest.mark.parametrize("kind", sorted(SECRETLESS_HEADERS))
    async def test_not_for_a_request_that_did_not_pass_the_secret(
        self, client: httpx.AsyncClient, kind: str
    ) -> None:
        with every_log_line() as lines:
            answer = await post_save(client, refused_body(), headers=SECRETLESS_HEADERS[kind])

        assert answer.status_code == 404
        assert save_lines(lines) == []
        assert [text for text in lines if MARKER in text] == []

    async def test_not_for_a_422_at_another_agent_route(self, client: httpx.AsyncClient) -> None:
        """`get-solution` with an id over its bound — the other agent route that can
        answer `422` since the cut of modules B and C (until then `POST /reconsult`
        with a body outside its contract)."""
        with every_log_line() as lines:
            answer = await client.get(
                ORACLE_SOLUTION_PATH.format(subexerciseId="s" * 201), headers=agent_headers()
            )

        assert answer.status_code == 422
        assert save_lines(lines) == []

    async def test_not_for_a_valid_save_which_keeps_its_own_line(
        self, client: httpx.AsyncClient
    ) -> None:
        with every_log_line() as lines:
            answer = await post_save(
                client,
                {
                    "subexerciseId": SUB,
                    "solutionMd": "## Final answer\n\n$x = 2$\n",
                    "subConversationId": "invk_test_rejected",
                },
            )

        assert answer.status_code == 200, answer.text
        assert [line["outcome"] for line in save_lines(lines)] == ["saved"]
