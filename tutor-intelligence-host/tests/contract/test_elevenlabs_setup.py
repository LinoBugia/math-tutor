"""The setup page for the agent platform, held against the code of the host.

`docs/elevenlabs-setup.md` tells the operator how to configure the tutor and
the oracle agent so that the oracle runs as a sub-agent and saves its solution
through this host. The operator copies its tool schemas into the platform as
they stand and follows its troubleshooting and checklist word for word. A route,
a header, a field, a status or a log field on that page that the host does not
have is a tool that fails in a conversation, or a log line nobody finds — and
the failure is silent: a refused save reaches nobody.

Three layers hold the page:

1. **Every inline code span of the page** is accounted for: it is a name the
   code has (route, method, status, field, variable, event, outcome, error
   code, log field, limit, configuration row or value, setting, header, file),
   a placeholder, or one of the few platform terms listed in this file. A span
   that is none of these is red. So a name in prose, in the troubleshooting or
   in the checklist is checked like one in a table. A number counts only as
   what its place says: a limit in the limits, a default after its row, a
   status elsewhere. A host name outside backticks is red, because no check
   would hold it there.
2. **The JSON blocks and tables** are compared with the code as wholes: tool
   schemas with the routes and request models, the status table with the error
   codes the routes can produce, the limits with their constants.
3. **The statements a name alone cannot carry** — that `Bearer ` is accepted,
   which fields a log line has, the format of the class list, the bound of the
   path id, which routes the rate limit covers, what the curated row does,
   which field each state of `get_solution` carries, where the wait after
   `pending` and the time limit of the host come from, which method the
   checklist shows for each tool, which sections of the operations guide it
   points to — each have a test of their own, bound to a sentence of the page.
   Where the code can be asked, it is asked in-process: a wrong method, a
   missing secret, an internal error on the read route, a refused body.

A second part checks that the page carries nothing that must not be in a
public repository, with general patterns, each tried on a planted value.

Every set this file runs over has a lower bound.
"""

from __future__ import annotations

import inspect
import json
import re
from collections.abc import AsyncIterator
from enum import Enum
from functools import cache
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from app.core.config import ENV_PREFIX, MIN_AGENT_SECRET_LENGTH, Settings
from app.core.errors import STATUS, ErrorBody, ErrorCode, ErrorEnvelope
from app.core.health import ReadyResponse
from app.core.health import router as health_router
from app.core.middleware import (
    AGENT_REJECT_CODE,
    AGENT_SECRET_HEADER,
    AGENT_SECRET_PRAEFIX,
    RATE_LIMIT_CODE,
    TimeoutMiddleware,
)
from app.main import create_app
from app.oracle.limits import MAX_ID_LENGTH
from app.oracle.read_solution import RETRY_AFTER_ROW, answer_from_store
from app.oracle.router_agent import (
    ANTWORTMODELLE,
    ORACLE_SAVE_SOLUTION_PATH,
    ORACLE_SOLUTION_PATH,
    ORACLE_SYMBOL_CLASSES_PATH,
    alle_pfade,
)
from app.oracle.router_agent import router as agent_router
from app.oracle.router_agent import solution as solution_route
from app.oracle.save_solution import (
    MAX_SAVED_CLASSES,
    SAVE_EVENT,
    SaveSolutionRequest,
    SaveSolutionResponse,
    SymbolClassList,
    class_lines,
)
from app.storage.inhalte import MAX_SOLUTION_MD, MAX_SUBEXERCISE_CLASSES, AgentSaveOutcome
from app.storage.konfiguration import ZEILEN
from tests.admin_support import every_log_line
from tests.baum import BAUM, python_dateien
from tests.conftest import agent_headers, run_lifespan

#: The page under test.
PAGE = BAUM / "docs" / "elevenlabs-setup.md"

#: The client file that builds the session variables, and the one that names
#: the chat history variable.
CLIENT_SESSION_SOURCE = (
    BAUM.parent / "math-tutor-poc" / "src" / "features" / "tutor-agent" / "useTutorAgent.ts"
)
CLIENT_HISTORY_SOURCE = (
    BAUM.parent / "math-tutor-poc" / "src" / "features" / "tutor-agent" / "chat-history.ts"
)

#: The routes the page describes: the three agent routes the platform calls.
SETUP_PAGE_ROUTES = frozenset(
    {ORACLE_SOLUTION_PATH, ORACLE_SYMBOL_CLASSES_PATH, ORACLE_SAVE_SOLUTION_PATH}
)

#: The limits the page names as numbers, by the name of the constant it gives.
SETUP_PAGE_LIMITS: dict[str, int] = {
    "MAX_SOLUTION_MD": MAX_SOLUTION_MD,
    "MAX_SAVED_CLASSES": MAX_SAVED_CLASSES,
    "MAX_SUBEXERCISE_CLASSES": MAX_SUBEXERCISE_CLASSES,
    "MAX_ID_LENGTH": MAX_ID_LENGTH,
    "MIN_AGENT_SECRET_LENGTH": MIN_AGENT_SECRET_LENGTH,
}

#: The error codes the three routes can answer with, and where each comes from.
#: The status table of the page must name exactly these, each with its status.
SETUP_PAGE_ERRORS: dict[ErrorCode, str] = {
    AGENT_REJECT_CODE: "a missing or wrong secret, an unknown subexercise",
    ErrorCode.METHOD_NOT_ALLOWED: "a method the route does not take",
    ErrorCode.PAYLOAD_TOO_LARGE: "the body limit of the host",
    ErrorCode.VALIDATION_FAILED: "a request outside the contract",
    ErrorCode.INTERNAL_ERROR: "an exception while answering",
    RATE_LIMIT_CODE: "the rate limit",
    ErrorCode.REQUEST_TIMEOUT: "the time limit of the host",
}

#: The parts the page must have, by a word of their heading.
SETUP_PAGE_PARTS = (
    "Overview",
    "Prerequisites",
    "Variables",
    "Tools",
    "sub-agent",
    "Workflow",
    "prompts",
    "Authentication",
    "Troubleshooting",
    "Checklist",
)

#: Code spans that are terms of the agent platform, not names of this host.
#: Kept short on purpose: everything else on the page must be held by the code.
SETUP_PAGE_PLATFORM_TERMS = frozenset(
    {
        "GET",
        "POST",
        "async",
        "immediate",
        "tool",
        "override_agent",
        "run_subagent",
        "details.sub_conversation_id",
        "system__conversation_id",
        "exit_slot: any",
        "entry_behavior: generate_immediately",
        'additional_tool_ids: ["<get_solution>"]',
        "prevent_subagent_loops",
        "secret_id",
        "value_path",
        "is_system_provided",
        "null",
        "NONE",
        "none",
        "Error code: <n>. Details: HTTP <n>",
    }
)

#: The sections of the operations guide the page points to, each with a word of
#: its heading: a reference to a section that is gone or has moved is red.
SETUP_PAGE_GUIDE_SECTIONS: dict[str, str] = {
    "2": "Schlüssel",
    "4.2": "Tunnel",
    "4.2.2": "feste Adresse",
    "4.3": "Nachweis 1",
    "4.4": "Nachweis 2",
    "7": "schiefgeht",
}

#: The files the requests of the agent routes pass through, with the log lines
#: they write. An event written elsewhere belongs to another realm.
SETUP_PAGE_AGENT_PATH_SOURCES = (
    "app/core/middleware.py",
    "app/main.py",
    "app/oracle/router_agent.py",
    "app/oracle/read_solution.py",
    "app/oracle/save_solution.py",
)

#: Modules that start or pay for a run; the read route imports none of them.
SETUP_PAGE_RUN_MODULES = ("engine", "provider", "provider_runner", "anthropic_provider")

#: A host name outside a code span: a route-like word, or a name with an
#: underscore. On the page every such name stands in backticks, where the span
#: check holds it.
SETUP_PAGE_BARE_NAME = re.compile(
    r"(?<![\w<>/.-])/[a-z][a-z-]+|\b[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+\b"
)

#: One planted bare name per form.
SETUP_PAGE_BARE_PLANTED = (
    "first http_request for /symbol-class with 209",
    "export TIH_AGENT_SECRET first",
    "the route /save-solution answers",
)

#: The form of the class list, as the page writes it.
CLASS_LINE_SPAN = "<identifier>: <label>"

#: The error envelope of the host, as the page writes it.
ENVELOPE_SPAN = '{"error": {...}}'

#: Routes that are gone with modules B and C and must not stand on the page.
SETUP_PAGE_RETIRED = re.compile(r"/reconsult\b|\breconsult_oracle\b|/prepare\b")

#: One planted form per way the retired routes could come back.
SETUP_PAGE_RETIRED_PLANTED = (
    "POST /reconsult",
    "the route /reconsult answers",
    "the tool reconsult_oracle",
    "GET /api/subexercises/{subexerciseId}/prepare",
)

#: What must not stand on a page of a public repository, by pattern.
#:
#: General patterns, not a list of known values: a known value written here
#: would be the leak itself. What no pattern can find — the name of a person
#: without a title, a short secret that looks like a word, a host name ending
#: like a file — is left to reading.
SETUP_PAGE_FORBIDDEN: dict[str, re.Pattern[str]] = {
    "url": re.compile(r"\b[a-z][a-z0-9+.-]*://", re.IGNORECASE),
    "ip address": re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"),
    "ipv6 address": re.compile(
        r"(?<![\w:])::[0-9a-f]{1,4}\b|\b(?=[0-9a-f:]*\d)(?:[0-9a-f]{1,4}:){2,7}[0-9a-f]{1,4}\b",
        re.IGNORECASE,
    ),
    "local host name": re.compile(r"\blocalhost\b", re.IGNORECASE),
    "host and port": re.compile(r"[A-Za-z0-9\]]:\d{2,5}\b"),
    # Any name of two or more labels whose last label is 2 to 24 letters of one
    # case, unless that label is an extension of a file of this tree. A name
    # after `/` is the rest of a path, not a host; `response.solutionMd` is a
    # field path, not a host, because its last label mixes cases.
    "domain name": re.compile(
        r"(?<![\w/.@-])(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+"
        r"(?!(?:md|py|ts|tsx|js|mjs|json|toml|ya?ml|txt|html|css|lock|sqlite|db|png)\b)"
        r"(?:[a-z]{2,24}|[A-Z]{2,24})\b(?![\w/(-])"
    ),
    "home path": re.compile(
        r"/Users/|/home/|/root/|/var/home/|[A-Za-z]:\\Users\\|(?<![\w/])~/|\$HOME\b"
    ),
    "e-mail address": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    "platform id": re.compile(
        r"\b(?:agent|conv|invk|agtvrsn|tlcal|tool|tkn|sec|secret|xi|sk)_[A-Za-z0-9]{8,}"
    ),
    "long token with digits": re.compile(
        r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{20,}\b"
    ),
    "mixed-case token with digits": re.compile(
        r"\b(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[a-z])(?=[A-Za-z0-9]*[A-Z])[A-Za-z0-9]{10,}\b"
    ),
    "long mixed-case letters": re.compile(r"\b(?=[A-Za-z]*[a-z])(?=[A-Za-z]*[A-Z])[A-Za-z]{24,}\b"),
    # No English word of the page comes near 24 letters; a secret of lower-case
    # letters only does.
    "long lower-case letters": re.compile(r"\b[a-z]{24,}\b"),
    "person with a title": re.compile(r"\b(?:Dr|Prof|Mr|Mrs|Ms)\.\s+[A-Z]"),
    "task number": re.compile(r"\bW\d+-\d+\b|\b(?:order|Auftrag)\s+\d+", re.IGNORECASE),
    "decision or finding id": re.compile(r"\b[A-Z]{1,2}-\d{1,3}\b"),
    "measurement id": re.compile(r"\b(?:[GMPRVK]\d{1,2}|[CS]\d{2})\b"),
    "local notes": re.compile(r"research-docs|umsetzung", re.IGNORECASE),
    "working words": re.compile(
        r"\b(?:spike|wave|welle|lead|review|abschlussbericht|nacharbeit|codeplan|arbeitsweise)\b",
        re.IGNORECASE,
    ),
    "model or vendor name": re.compile(
        r"\b(?:claude|gemini|haiku|sonnet|opus|llama|mistral|grok|deepseek|qwen|openai|"
        r"anthropic|cohere|o\d)\b|\bgpt[\w.-]*|\beleven_\w+",
        re.IGNORECASE,
    ),
}

#: One planted value per pattern above; each must be found.
SETUP_PAGE_PLANTED: dict[str, str] = {
    "url": "see https://example.invalid/x",
    "ip address": "on 10.0.0.12 now",
    "ipv6 address": "the host listens on ::1 only",
    "local host name": "curl localhost",
    "host and port": "the listener at host:8443",
    "domain name": "a tunnel at abc-def-ghi.loca.lt for now",
    "home path": "the database at /Users/someone/db.sqlite",
    "e-mail address": "write to someone@example.org",
    "platform id": "the agent agent_0123abcdefgh",
    "long token with digits": "secret value Zk3uQ9pLmN2vB7xC4tR8wY",
    "mixed-case token with digits": "the secret id is Ab3dE5gH7jK",
    "long mixed-case letters": "the value QwErTyUiOpAsDfGhJkLzXcVbNmQwErTy here",
    "long lower-case letters": "secret qwertyuiopasdfghjklzxcvbnmqwer",
    "person with a title": "set up by Dr. Example",
    "task number": "as in W9-99",
    "decision or finding id": "this follows decision X-23",
    "measurement id": "measured as G19",
    "local notes": "see research-docs/spikes",
    "working words": "the review asked for it",
    "model or vendor name": "use the voice model eleven_flash_v9",
}

#: Further plants that must be caught: other forms of a home path, other model
#: and vendor names, other working words, tunnel hosts of other families and
#: endings, a decision id with two letters.
SETUP_PAGE_PLANTED_MORE = (
    "keep it in ~/.config/x",
    "use grok-4 or deepseek-r1",
    "Siehe Abschlussbericht und Nacharbeit.",
    "box.tail0a1b.ts.net",
    "finding B-14",
    "the tunnel quick-blue-fox.serveo.link answers",
    "agent listener at abc123.tunnel.xyz",
    "at agent.example.ch",
    "C:\\Users\\someone\\db.sqlite",
    "/root/.local/db",
    "use cohere for this",
    "the model gpt4o",
    "decision AB-12",
)


# --- reading the page --------------------------------------------------------


def page_text() -> str:
    """The page as text; a missing page is a red test, not an empty one."""
    assert PAGE.is_file(), f"{PAGE} is missing"
    text = PAGE.read_text(encoding="utf-8")
    assert len(text) > 1000
    return text


def flat(text: str) -> str:
    """`text` with every run of whitespace made one space."""
    return " ".join(text.split())


def sections() -> dict[str, str]:
    """The `## ` sections of the page by their heading line."""
    found: dict[str, str] = {}
    heading = ""
    lines: list[str] = []
    for line in page_text().splitlines():
        if line.startswith("## "):
            if heading:
                found[heading] = "\n".join(lines)
            heading, lines = line[3:].strip(), []
        else:
            lines.append(line)
    if heading:
        found[heading] = "\n".join(lines)
    assert len(found) >= 10
    return found


def section(word: str) -> str:
    """The one section whose heading contains `word`."""
    matching = [body for heading, body in sections().items() if word in heading]
    assert len(matching) == 1, f"expected one section with {word!r}, found {len(matching)}"
    return matching[0]


def json_blocks(text: str) -> list[Any]:
    """Every ```json block of `text`, parsed. A block that is no JSON is red."""
    return [json.loads(block) for block in re.findall(r"```json\n(.*?)\n```", text, re.DOTALL)]


def code_spans(text: str) -> list[str]:
    """The inline code spans of `text` outside fenced blocks, whitespace made one space."""
    prose = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    return [flat(span) for span in re.findall(r"`([^`]+)`", prose) if span.strip()]


def spans_in_context() -> list[tuple[str, str, str]]:
    """Each code span of the page outside fenced blocks, with where it stands.

    `(span, before, heading)`: `before` is the text ahead of the span in its
    paragraph or table cell, `heading` the `## ` heading of its section (empty
    before the first). A number is only accounted for by its place: a limit in
    the limits, a default after the row it belongs to, a status elsewhere.
    """
    found: list[tuple[str, str, str]] = []
    for part in re.split(r"^## ", page_text(), flags=re.MULTILINE):
        first, _, rest = part.partition("\n")
        heading, body = (first, rest) if first[:1].isdigit() else ("", part)
        prose = re.sub(r"```.*?```", "", body, flags=re.DOTALL)
        for block in re.split(r"\n\s*\n|\|", prose):
            for match in re.finditer(r"`([^`]+)`", block):
                if match.group(1).strip():
                    found.append((flat(match.group(1)), flat(block[: match.start()]), heading))
    assert len(found) == len(code_spans(page_text()))
    return found


def table_rows(text: str) -> list[list[str]]:
    """The body rows of the Markdown tables in `text`, cells stripped."""
    rows: list[list[str]] = []
    lines = text.splitlines()
    for number, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("|") and set(stripped) <= {"|", "-", " "}:
            # A separator without a header row above it is no table to a reader.
            assert number > 0 and lines[number - 1].strip().startswith("|"), (
                f"a table without a header row before {lines[number + 1 : number + 2]}"
            )
        if not stripped.startswith("|") or set(stripped) <= {"|", "-", " "}:
            continue
        rows.append([cell.strip() for cell in stripped.strip("|").split("|")])
    headers = {"Method", "Variable", "Status", "Event", "Outcome", "Limit", "Node"}
    return [row for row in rows if row[0] not in headers]


def code(cell: str) -> str:
    """The text inside the first backticks of a cell."""
    found = re.search(r"`([^`]+)`", cell)
    assert found, f"no code in cell {cell!r}"
    return found.group(1)


def tools() -> dict[str, dict[str, Any]]:
    """The webhook tools of the page by name."""
    found = {
        block["name"]: block
        for block in json_blocks(section("Tools"))
        if isinstance(block, dict) and block.get("type") == "webhook"
    }
    assert len(found) == 3
    return found


def sub_agents() -> list[dict[str, Any]]:
    """The two sub-agent entries of the page."""
    blocks = [block for block in json_blocks(section("sub-agent")) if isinstance(block, list)]
    assert len(blocks) == 1
    entries: list[dict[str, Any]] = blocks[0]
    assert len(entries) == 2
    return entries


def edges() -> dict[str, dict[str, Any]]:
    """The workflow edges of the page by name."""
    blocks = [block for block in json_blocks(section("Workflow")) if isinstance(block, dict)]
    assert len(blocks) == 1
    found: dict[str, dict[str, Any]] = blocks[0]
    assert len(found) == 5
    return found


def status_rows() -> list[list[str]]:
    """The rows of the status table of the troubleshooting section."""
    rows = [
        row
        for row in table_rows(section("Troubleshooting"))
        if re.fullmatch(r"`\d{3}`", row[0])
    ]
    assert len(rows) >= 8
    return rows


def status_codes() -> dict[int, str]:
    """Status -> error code, for the rows of the status table that name one."""
    return {int(code(row[0])): code(row[1]) for row in status_rows() if "`" in row[1]}


def page_variables() -> set[str]:
    """The tutor's variables (table), the oracle's (sub-agent parameters)."""
    tutor = {code(row[0]) for row in table_rows(section("Variables"))}
    assert len(tutor) == 7
    oracle = {name for entry in sub_agents() for name in entry["parameters"]["properties"]}
    assert len(oracle) == 4
    return tutor | oracle


def page_states() -> dict[str, set[str]]:
    """The states of `get_solution` the page lists, each with the answer fields it names."""
    items = re.findall(
        r"^  - `(\w+)`: (.*?)(?=^  - |^\s*$)", section("Tools"), re.MULTILINE | re.DOTALL
    )
    assert len(items) >= 4
    fields = wire_fields(ANSWER_MODEL)
    return {state: set(re.findall(r"`(\w+)`", text)) & fields for state, text in items}


def json_pairs() -> set[str]:
    """`key: value` for every scalar pair in the JSON blocks of the page."""
    pairs: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(value, bool | int | float | str):
                    pairs.add(f"{key}: {json.dumps(value).strip(chr(34))}")
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    for block in json_blocks(page_text()):
        walk(block)
    assert len(pairs) >= 40
    return pairs


# --- reading the code --------------------------------------------------------


def wire_fields(model: type[BaseModel]) -> set[str]:
    """The field names of a contract model as they stand on the wire."""
    return set(model.model_json_schema(by_alias=True)["properties"])


def enum_values(model: type[BaseModel], field: str) -> set[str]:
    """The values of an enum field of a contract model."""
    annotation = model.model_fields[field].annotation
    assert isinstance(annotation, type) and issubclass(annotation, Enum)
    return {member.value for member in annotation}


def agent_routes() -> dict[str, set[str]]:
    """Path template -> methods of every route of the agent router."""
    found: dict[str, set[str]] = {}
    for route in agent_router.routes:
        found.setdefault(str(getattr(route, "path", "")), set()).update(
            getattr(route, "methods", set()) or set()
        )
    assert len(found) >= 3
    return found


def neutral_path(path: str) -> str:
    """A path template with every parameter, or `…`, made `{}`."""
    return re.sub(r"\{[^}]*\}|…", "{}", path)


def source(relative: str) -> str:
    """One file of the host, as text."""
    return (BAUM / relative).read_text(encoding="utf-8")


@cache
def app_source() -> str:
    """The text of every Python file of the host's `app/`."""
    return "\n".join(path.read_text(encoding="utf-8") for path in python_dateien("app"))


def dict_around(text: str, anchor: str) -> list[set[str]]:
    """The quoted keys of each dict literal `anchor` stands in."""
    found: list[set[str]] = []
    for match in re.finditer(re.escape(anchor), text):
        start = text.rfind("{", 0, match.start())
        end = text.find("}", match.end())
        found.append(set(re.findall(r'"(\w+)":', text[start:end])))
    return found


def written_events() -> set[str]:
    """Events the host writes as the field `event` of a log line."""
    found = set(re.findall(r'"event":\s*"(\w+)"', app_source()))
    if re.search(r'"event":\s*SAVE_EVENT\b', app_source()):
        found.add(SAVE_EVENT)
    assert len(found) >= 10
    return found


def agent_path_events() -> set[str]:
    """Events the requests of the agent routes can write.

    Those of the files in `SETUP_PAGE_AGENT_PATH_SOURCES`, without the ones of a
    class of the admin realm in them. Some must be left out, or the split says
    nothing.
    """
    found: set[str] = set()
    left_out: set[str] = set()
    for relative in SETUP_PAGE_AGENT_PATH_SOURCES:
        text = source(relative)
        for match in re.finditer(r'"event":\s*(?:"(\w+)"|(SAVE_EVENT)\b)', text):
            name = SAVE_EVENT if match.group(2) else match.group(1)
            classes = re.findall(r"^class (\w+)", text[: match.start()], re.MULTILINE)
            (left_out if classes and classes[-1].startswith("Admin") else found).add(name)
    assert len(found) >= 8 and left_out
    assert found <= written_events()
    return found


def read_log_fields() -> set[str]:
    """The fields of the line `oracle_solution_read`, beside `event`."""
    found = dict_around(source("app/oracle/read_solution.py"), '"event": "oracle_solution_read"')
    assert len(found) == 1
    return found[0] - {"event"}


def save_log_fields() -> set[str]:
    """The fields of the line `oracle_save_solution`."""
    text = source("app/oracle/save_solution.py")
    line = re.search(r"line: dict\[str, Any\] = \{(.*?)\}", text, re.DOTALL)
    counts = re.search(r"counts: dict\[str, Any\] = \{(.*?)\}", text, re.DOTALL)
    assert line and counts
    fields = set(re.findall(r'"(\w+)":', line.group(1) + counts.group(1)))
    fields |= set(re.findall(r"\b(outcome|version|reason|error_code)=", text))
    assert len(fields) >= 8
    return fields


def http_request_fields() -> set[str]:
    """The fields of the line `http_request`, beside `event` and `request_id`."""
    found = dict_around(source("app/core/middleware.py"), '"event": "http_request"')
    assert len(found) == 1
    return found[0] - {"event", "request_id"}


def internal_error_fields() -> list[set[str]]:
    """The fields of every line `internal_error` the host writes."""
    found = dict_around(app_source(), '"event": "internal_error"')
    assert len(found) >= 2
    return found


def outcomes() -> set[str]:
    """Every outcome the line `oracle_save_solution` can carry."""
    literals = set(re.findall(r'outcome="(\w+)"', source("app/oracle/save_solution.py")))
    assert len(literals) >= 2
    # The line for a body the route refused is written before the route, in
    # the validation handler of `app/main.py`.
    refused = re.findall(
        r'"event": SAVE_EVENT,[^}]*"outcome": "(\w+)"', source("app/main.py"), re.DOTALL
    )
    assert len(refused) == 1
    return {member.value for member in AgentSaveOutcome} | literals | set(refused)


def config_values(row: str) -> set[str]:
    """The values an enum row of the configuration allows."""
    value_type = ZEILEN[row].value_type
    assert value_type.startswith("enum:")
    return set(value_type.removeprefix("enum:").split("|"))


def readiness_properties() -> dict[str, Any]:
    """The fields of the readiness answer, with their schema."""
    properties: dict[str, Any] = ReadyResponse.model_json_schema(by_alias=True)["properties"]
    return properties


ANSWER_MODEL = ANTWORTMODELLE[ORACLE_SOLUTION_PATH]
CURATED_ROW = "reconsult.revise_curated"


# --- every span accounted for --------------------------------------------------


@cache
def span_sets() -> dict[str, frozenset[str]]:
    """The names of the code, by kind, against which a span of the page is held."""
    sets = {
        "wire field": wire_fields(ANSWER_MODEL)
        | wire_fields(SaveSolutionRequest)
        | wire_fields(SaveSolutionResponse)
        | wire_fields(SymbolClassList),
        "variable": page_variables(),
        "event": agent_path_events(),
        "outcome": outcomes(),
        "save status": enum_values(SaveSolutionResponse, "status"),
        "solution status": enum_values(ANSWER_MODEL, "status"),
        "error code": {member.value for member in ErrorCode},
        "envelope field": set(ErrorBody.model_fields),
        "log field": save_log_fields()
        | read_log_fields()
        | http_request_fields()
        | set().union(*internal_error_fields()),
        "setting": {f"{ENV_PREFIX}{field.upper()}" for field in Settings.model_fields},
        "configuration row": set(ZEILEN),
        "configuration value": config_values(CURATED_ROW),
        "header": {AGENT_SECRET_HEADER},
        "limit": set(SETUP_PAGE_LIMITS),
        "tool": set(tools()),
        "node": {edge[end] for edge in edges().values() for end in ("source", "target")},
        "platform": set(SETUP_PAGE_PLATFORM_TERMS),
        "json pair": json_pairs(),
    }
    return {kind: frozenset(names) for kind, names in sets.items()}


def route_owner(method: str | None, path: str) -> str | None:
    """`route` when the host has `path` (and takes `method` there)."""
    paths = {neutral_path(p): m for p, m in agent_routes().items()}
    paths |= {str(getattr(r, "path", "")): {"GET"} for r in health_router.routes}
    methods = paths.get(neutral_path(path))
    if methods is not None and (method is None or method in methods):
        return "route"
    return None


def number_owner(number: str, before: str, heading: str) -> str | None:
    """What a number of the page is, by its place; `None` when it is not that.

    In the limits a limit of the code; right after `` `row` (default `` the
    default of that row; anywhere else a status of the status table.
    """
    if "Limits" in heading:
        return "limit" if int(number) in SETUP_PAGE_LIMITS.values() else None
    default = re.search(r"`([\w.]+)` \(default$", before)
    if default:
        row = ZEILEN.get(default.group(1))
        return "default" if row is not None and float(row.vorgabe) == float(number) else None
    return "status" if number in {code(row[0]) for row in status_rows()} else None


def span_owner(span: str, before: str = "", heading: str = "") -> str | None:
    """Which part of the code holds `span`, or `None` when nothing does."""
    if re.fullmatch(r"\d+", span):
        return number_owner(span, before, heading)
    for kind, names in span_sets().items():
        if span in names:
            return kind
    if re.fullmatch(r"<[a-z_-]+>", span):
        return "placeholder"
    if span == "Bearer" and AGENT_SECRET_PRAEFIX.strip() == span.lower():
        return "secret prefix"
    if span == CLASS_LINE_SPAN:
        return "class line"
    if span == ENVELOPE_SPAN and set(ErrorEnvelope.model_fields) == {"error"}:
        return "error envelope"
    if span == "subexercise" and "subexerciseId" in span_sets()["wire field"]:
        return "contract word"
    if "/" in span and " " not in span and (BAUM / span).is_file():
        return "file"
    route = re.fullmatch(r"(?:([A-Z]+) )?(/\S*)", span)
    if route:
        return route_owner(route.group(1), route.group(2))
    pair = re.fullmatch(r"(status|outcome): (\w+)", span)
    if pair:
        kind = "solution status" if pair.group(1) == "status" else "outcome"
        return kind if pair.group(2) in span_sets()[kind] else None
    compared = re.fullmatch(r'(==|!=)? ?"(\w+)"', span)
    if compared:
        value = compared.group(2)
        realm = readiness_properties()["agentRealm"]["enum"]
        if value in span_sets()["solution status"] or (not compared.group(1) and value in realm):
            return "quoted value"
        return None
    ready = re.fullmatch(r'"(\w+)": "(\w+)"', span)
    if ready:
        field = readiness_properties().get(ready.group(1), {})
        return "readiness field" if ready.group(2) in field.get("enum", []) else None
    nested = re.fullmatch(r"response\.(\w+)", span)
    if nested and nested.group(1) in span_sets()["wire field"]:
        return "counter-example"
    block = re.fullmatch(r"<(\w+)>\{\{(\w+)\}\}</\1>", span)
    if block and block.group(2) in span_sets()["variable"]:
        return "solution block"
    return None


class TestEverySpanIsAccountedFor:
    def test_the_page_has_spans_to_check(self) -> None:
        assert len(code_spans(page_text())) >= 150
        assert len(set(code_spans(page_text()))) >= 100

    def test_every_span_is_a_name_of_the_code_a_placeholder_or_a_platform_term(self) -> None:
        unknown = sorted(
            {
                f"{span} (§{heading.split('.')[0]})"
                for span, before, heading in spans_in_context()
                if span_owner(span, before, heading) is None
            }
        )
        assert not unknown, f"no part of the code holds these spans of the page: {unknown}"

    def test_a_number_counts_only_as_what_its_place_says(self) -> None:
        tools_heading = next(heading for heading in sections() if "Tools" in heading)
        limits_heading = next(heading for heading in sections() if "Limits" in heading)
        assert span_owner("200", "with ", "11. Checklist") == "status"
        assert span_owner("32", "with ", "11. Checklist") is None
        assert span_owner("200", "", limits_heading) == "limit"
        assert span_owner("503", "", limits_heading) is None
        row = f"`{RETRY_AFTER_ROW}` (default"
        assert span_owner(ZEILEN[RETRY_AFTER_ROW].vorgabe, row, tools_heading) == "default"
        assert span_owner("7", row, tools_heading) is None

    def test_no_host_name_stands_outside_backticks(self) -> None:
        prose = re.sub(r"```.*?```", " ", page_text(), flags=re.DOTALL)
        prose = re.sub(r"`[^`]+`", " ", prose)
        assert len(prose.split()) >= 2000
        found = SETUP_PAGE_BARE_NAME.findall(prose)
        assert not found, f"names outside backticks, which no check holds: {found}"

    def test_the_bare_name_check_sees_every_planted_form(self) -> None:
        for planted in SETUP_PAGE_BARE_PLANTED:
            assert SETUP_PAGE_BARE_NAME.search(planted), planted
        assert SETUP_PAGE_BARE_NAME.findall(SETUP_PAGE_BARE_PLANTED[0]) == [
            "http_request",
            "/symbol-class",
        ]

    def test_the_check_refuses_invented_names(self) -> None:
        for invented in (
            "/get-answer/…",
            "/store-solution",
            "GET /save-solution",
            "409",
            "sub_conv_id",
            "outcome: stored",
            "http_access",
            "- <identifier>: <label>",
            "state",
            "status: done",
            '!= "waiting"',
            '"agentRealm": "unsecured"',
            "admin_realm_rejected",
        ):
            assert span_owner(invented) is None, invented

    def test_the_platform_terms_stay_few(self) -> None:
        assert 10 <= len(SETUP_PAGE_PLATFORM_TERMS) <= 25


class TestTheSetsAreNotEmpty:
    def test_the_constants_have_their_size(self) -> None:
        assert len(SETUP_PAGE_ROUTES) == 3
        assert len(SETUP_PAGE_LIMITS) >= 5
        assert len(SETUP_PAGE_ERRORS) >= 7
        assert len(SETUP_PAGE_PARTS) >= 10
        assert len(SETUP_PAGE_FORBIDDEN) >= 20
        assert len(SETUP_PAGE_PLANTED) >= 20
        assert len(SETUP_PAGE_PLANTED_MORE) >= 13
        assert len(SETUP_PAGE_RETIRED_PLANTED) >= 4
        assert len(SETUP_PAGE_GUIDE_SECTIONS) >= 6
        assert len(SETUP_PAGE_AGENT_PATH_SOURCES) >= 5
        assert len(SETUP_PAGE_RUN_MODULES) >= 4
        assert len(SETUP_PAGE_BARE_PLANTED) >= 3

    def test_the_page_yields_names_to_check(self) -> None:
        names = (
            len(tools())
            + len(sub_agents())
            + len(edges())
            + len(table_rows(section("Variables")))
            + len(table_rows(section("Troubleshooting")))
            + len(table_rows(section("Limits")))
        )
        assert names >= 40


class TestThePageHasEveryPart:
    def test_every_part_has_a_section(self) -> None:
        headings = " | ".join(sections())
        missing = [part for part in SETUP_PAGE_PARTS if part not in headings]
        assert not missing, f"the page lacks sections for {missing}"

    def test_every_tool_has_a_complete_schema(self) -> None:
        for name, tool in tools().items():
            schema = tool["api_schema"]
            assert {"url", "method", "request_headers"} <= set(schema), name
            assert tool["response_timeout_secs"] > 0, name
            assert tool["description"].strip(), name

    def test_every_edge_has_a_condition(self) -> None:
        for name, edge in edges().items():
            condition = edge["forward_condition"]
            assert condition["type"] in {"unconditional", "expression", "llm"}, name
            if condition["type"] == "expression":
                assert condition["expression"]["left"]["name"], name
            if condition["type"] == "llm":
                assert condition["condition"].strip(), name

    def test_the_checklist_has_boxes(self) -> None:
        assert section("Checklist").count("- [ ]") >= 15


class TestRoutesAndMethods:
    def test_the_route_table_names_the_three_routes_with_their_methods(self) -> None:
        rows = table_rows(section("Overview"))
        assert len(rows) == 3
        routes = agent_routes()
        for method, path, tool, _ in rows:
            assert code(path) in routes, f"the host has no route {code(path)}"
            assert code(method) in routes[code(path)], f"{code(path)} takes no {code(method)}"
            assert code(tool) in tools()
        assert {code(row[1]) for row in rows} == SETUP_PAGE_ROUTES

    def test_every_tool_calls_a_route_of_the_host_with_its_method(self) -> None:
        routes = {neutral_path(path): methods for path, methods in agent_routes().items()}
        prefix = "<agent-base-url>"
        for name, tool in tools().items():
            url = tool["api_schema"]["url"]
            assert url.startswith(prefix), name
            path = neutral_path(url[len(prefix) :])
            assert path in routes, f"{name} calls {path}, which the host does not have"
            assert tool["api_schema"]["method"] in routes[path], name

    def test_the_agent_realm_has_exactly_the_routes_of_the_page(self) -> None:
        assert set(agent_routes()) == SETUP_PAGE_ROUTES
        assert alle_pfade() == SETUP_PAGE_ROUTES

    def test_the_checklist_shows_each_tool_with_the_method_of_its_route(self) -> None:
        shown = re.findall(
            r"- \[ \] \*\*`(\w+)`\*\* as in §4\.\d\. Holds when the tool shows "
            r"(?:method )?`([A-Z]+)`, the address ending in `([^`]+)`",
            flat(section("Checklist")),
        )
        assert len(shown) == 3
        routes = {neutral_path(path): methods for path, methods in agent_routes().items()}
        for name, method, ending in shown:
            url = tools()[name]["api_schema"]["url"]
            assert neutral_path(url).endswith(neutral_path(ending)), name
            assert method == tools()[name]["api_schema"]["method"], name
            assert method in routes[neutral_path(ending)], name
        assert {name for name, _, _ in shown} == set(tools())

    def test_the_tools_reach_exactly_the_routes_of_the_page(self) -> None:
        reached = {
            neutral_path(tool["api_schema"]["url"].removeprefix("<agent-base-url>"))
            for tool in tools().values()
        }
        assert reached == {neutral_path(path) for path in SETUP_PAGE_ROUTES}

    def test_the_page_names_no_retired_route(self) -> None:
        found = SETUP_PAGE_RETIRED.findall(page_text())
        assert not found, f"the page names retired routes: {found}"

    def test_the_retired_route_check_sees_every_planted_form(self) -> None:
        for planted in SETUP_PAGE_RETIRED_PLANTED:
            assert SETUP_PAGE_RETIRED.search(planted), planted


class TestTheSecretHeader:
    def test_every_tool_sends_the_header_of_the_host_from_the_workspace_secret(self) -> None:
        for name, tool in tools().items():
            headers = tool["api_schema"]["request_headers"]
            assert set(headers) == {AGENT_SECRET_HEADER}, name
            assert headers[AGENT_SECRET_HEADER] == {"secret_id": "<secret>"}, name

    def test_the_prose_names_the_same_header(self) -> None:
        named = set(re.findall(r"`(x-[a-z-]+)`", page_text()))
        assert named == {AGENT_SECRET_HEADER}

    def test_a_bearer_prefix_is_accepted_as_the_page_says(self) -> None:
        assert "A leading `Bearer ` in the value is accepted by the host." in flat(page_text())
        assert AGENT_SECRET_PRAEFIX == "bearer "


class TestFieldsAndStatusValues:
    def test_the_assignments_read_fields_of_the_answer(self) -> None:
        assignments = tools()["get_solution"]["assignments"]
        assert len(assignments) == 2
        paths = {assignment["value_path"] for assignment in assignments}
        assert paths <= wire_fields(ANSWER_MODEL), paths - wire_fields(ANSWER_MODEL)

    def test_the_save_body_is_the_request_model(self) -> None:
        body = tools()["save_solution"]["api_schema"]["request_body_schema"]
        schema = SaveSolutionRequest.model_json_schema(by_alias=True)
        assert set(body["properties"]) == set(schema["properties"])
        assert set(body["required"]) == set(schema["required"])
        assert "is_system_provided" not in json.dumps(body)

    def test_the_class_list_field_and_its_lines_are_the_ones_of_the_host(self) -> None:
        assert wire_fields(SymbolClassList) == {"symbolClassesMd"}
        assert "`symbolClassesMd`" in section("Tools")
        assert f"one line per class, `{CLASS_LINE_SPAN}`" in flat(section("Tools"))

        class Entry:
            id = "<identifier>"
            label = "<label>"

        class Catalog:
            def klassenblock(self, sprache: str) -> list[Entry]:
                return [Entry(), Entry()]

        lines = class_lines(Catalog(), "en")  # type: ignore[arg-type]
        assert lines == f"{CLASS_LINE_SPAN}\n{CLASS_LINE_SPAN}"

    def test_the_save_statuses_are_the_ones_of_the_answer(self) -> None:
        named = set(re.findall(r"`status` `(\w+)`|or `(\w+)` \(a curated", section("Tools")))
        statuses = {value for pair in named for value in pair if value}
        assert statuses == enum_values(SaveSolutionResponse, "status")
        assert wire_fields(SaveSolutionResponse) == {"subexerciseId", "status"}

    def test_the_solution_statuses_are_values_of_the_host(self) -> None:
        literals = {
            edge["forward_condition"]["expression"]["right"]["value"]
            for edge in edges().values()
            if edge["forward_condition"]["type"] == "expression"
        }
        assert literals == {"pending"}
        assert literals <= enum_values(ANSWER_MODEL, "status")
        assert "Only `pending` leads into the pre-tutor." in flat(section("Tools"))

    def test_the_page_names_every_state_with_the_field_it_carries(self) -> None:
        assert page_states() == {
            "ready": {"solutionMd"},
            "blocked": {"ambiguity"},
            "pending": {"retryAfterSeconds"},
            "failed": set(),
        }
        assert set(page_states()) == enum_values(ANSWER_MODEL, "status")

    def test_the_store_answers_with_the_fields_the_page_names(self) -> None:
        class Stored:
            solution_md = "## stored"

        class Store:
            def __init__(self, stored: Stored | None) -> None:
                self.stored = stored

            def juengste_loesung(self, subexercise_id: str) -> Stored | None:
                return self.stored

        class Subexercise:
            def __init__(self, ambiguity: str | None) -> None:
                self.id = "sub_x"
                self.ambiguity = ambiguity

        cases = {
            "ready": (Store(Stored()), Subexercise(None)),
            "blocked": (Store(Stored()), Subexercise("x or y?")),
            "pending": (Store(None), Subexercise(None)),
        }
        for state, (store, subexercise) in cases.items():
            answer = answer_from_store(store, subexercise, lambda: 7.0)  # type: ignore[arg-type]
            body = answer.model_dump(mode="json", by_alias=True, exclude_none=True)
            assert body["status"] == state
            assert set(body) - {"subexerciseId", "status"} == page_states()[state], state
        pending = answer_from_store(Store(None), Subexercise(None), lambda: 7.0)  # type: ignore[arg-type]
        assert pending.retry_after_seconds == 7.0

    def test_pending_takes_its_wait_from_the_row_the_page_names(self) -> None:
        text = flat(section("Tools"))
        named = re.search(r"from the configuration row `(\w+)` \(default `(\d+)`\)", text)
        assert named
        assert named.group(1) == RETRY_AFTER_ROW
        assert float(named.group(2)) == float(ZEILEN[RETRY_AFTER_ROW].vorgabe)
        assert "konfiguration.zahl(RETRY_AFTER_ROW)" in source("app/oracle/router_agent.py")

    def test_the_read_route_starts_no_run(self) -> None:
        assert "it starts no run and does not wait" in flat(section("Prerequisites"))
        assert "The route starts nothing" in flat(section("Tools"))
        for module in SETUP_PAGE_RUN_MODULES:
            assert (BAUM / "app" / "oracle" / f"{module}.py").is_file(), module
        for relative in ("app/oracle/router_agent.py", "app/oracle/read_solution.py"):
            imported = {
                name
                for pair in re.findall(
                    r"^(?:from|import) app\.oracle(?:\.(\w+)| import (\w+))", source(relative), re.M
                )
                for name in pair
                if name
            }
            assert imported, relative
            assert not imported & set(SETUP_PAGE_RUN_MODULES), relative

    def test_the_branch_tests_a_variable_the_tool_assigns(self) -> None:
        assigned = {a["dynamic_variable"] for a in tools()["get_solution"]["assignments"]}
        tested = {
            edge["forward_condition"]["expression"]["left"]["name"]
            for edge in edges().values()
            if edge["forward_condition"]["type"] == "expression"
        }
        assert len(tested) == 1
        assert tested <= assigned


class TestVariables:
    def test_the_client_variables_are_exactly_the_ones_the_client_sends(self) -> None:
        session = CLIENT_SESSION_SOURCE.read_text(encoding="utf-8")
        built = re.search(
            r"const sessionVariables = useCallback\(\(\)[^{]*\{.*?return \{(.*?)\};",
            session,
            re.DOTALL,
        )
        assert built, "the client builds no session variables where this test looks"
        keys = set(re.findall(r"^\s*(\w+):", built.group(1), re.MULTILINE))
        history = re.search(
            r'CHAT_HISTORY_VARIABLE = "(\w+)"', CLIENT_HISTORY_SOURCE.read_text(encoding="utf-8")
        )
        assert history
        sent = keys | {history.group(1)}
        assert len(sent) >= 5
        rows = [row for row in table_rows(section("Variables")) if "the client" in row[1]]
        assert {code(row[0]) for row in rows} == sent

    def test_the_tool_variables_are_the_assignments(self) -> None:
        rows = [row for row in table_rows(section("Variables")) if "assignment" in row[1]]
        assigned = {a["dynamic_variable"] for a in tools()["get_solution"]["assignments"]}
        assert {code(row[0]) for row in rows} == assigned

    def test_every_binding_names_a_listed_variable(self) -> None:
        listed = page_variables()
        bindings = re.findall(r'"dynamic_variable": "(\w+)"', page_text())
        assert len(bindings) >= 8
        unknown = set(bindings) - listed - {"system__conversation_id"}
        assert not unknown

    def test_every_entry_passes_what_the_oracle_tools_bind(self) -> None:
        bound_by_oracle = {
            spec["dynamic_variable"]
            for spec in tools()["save_solution"]["api_schema"]["request_body_schema"][
                "properties"
            ].values()
            if "dynamic_variable" in spec
        } - {"system__conversation_id"}
        assert bound_by_oracle
        for entry in sub_agents():
            assert bound_by_oracle <= set(entry["parameters"]["properties"]), entry["description"]
            assert set(entry["parameters"]["required"]) == set(entry["parameters"]["properties"])

    def test_the_environment_variable_is_a_setting(self) -> None:
        named = set(re.findall(rf"\b{ENV_PREFIX}[A-Z_]+\b", page_text()))
        assert named == {f"{ENV_PREFIX}AGENT_SECRET"}
        assert named <= span_sets()["setting"]

    async def test_the_checklist_waits_for_what_a_host_with_its_secret_reports(
        self, agent_client: httpx.AsyncClient
    ) -> None:
        ready = await agent_client.get("/health/ready")
        reported = ready.json()["agentRealm"]
        quoted = re.findall(r'`"agentRealm": "(\w+)"`', page_text())
        assert len(quoted) >= 2
        assert set(quoted) == {reported}
        secret_step = re.search(r"\*\*Secret\.\*\*(.*?)- \[ \]", section("Checklist"), re.DOTALL)
        assert secret_step and f'`"agentRealm": "{reported}"`' in secret_step.group(1)

    def test_the_readiness_answer_says_what_the_page_says(self) -> None:
        paths = {str(getattr(route, "path", "")) for route in health_router.routes}
        assert "/health/ready" in paths
        text = section("Prerequisites")
        assert '`"agentRealm": "configured"`' in text
        assert '`"generated"`' in text
        assert set(readiness_properties()["agentRealm"]["enum"]) == {"configured", "generated"}


class TestStatusTable:
    def test_the_table_names_exactly_the_errors_the_routes_can_answer(self) -> None:
        assert set(status_codes().values()) == {error.value for error in SETUP_PAGE_ERRORS}

    def test_every_status_is_the_one_of_its_error_code(self) -> None:
        for row in status_rows():
            status = int(code(row[0]))
            if "`" not in row[1]:  # no error code: the answer of the host itself
                assert status == 200
                continue
            assert STATUS[ErrorCode(code(row[1]))] == status, row

    def test_every_error_is_produced_on_the_way_to_the_agent_routes(self) -> None:
        """Where each code of the table comes from; a code nothing answers with is red."""
        middleware = source("app/core/middleware.py")
        main = source("app/main.py")
        assert "AGENT_REJECT_CODE" in middleware and "RATE_LIMIT_CODE" in middleware
        assert "ErrorCode.PAYLOAD_TOO_LARGE" in middleware
        assert "ErrorCode.REQUEST_TIMEOUT" in middleware
        assert "ErrorCode.METHOD_NOT_ALLOWED" in main
        assert "ErrorCode.VALIDATION_FAILED" in main
        assert "ErrorCode.INTERNAL_ERROR" in main

    def test_the_rate_limit_answers_with_the_status_the_page_names(self) -> None:
        named = re.search(
            r"The host answers `(\d+)` only from its rate limit", flat(section("Troubleshooting"))
        )
        assert named and int(named.group(1)) == STATUS[RATE_LIMIT_CODE]

    def test_the_page_claims_no_completeness_and_names_the_dead_tunnel_sign(self) -> None:
        text = flat(section("Troubleshooting"))
        assert "answer only with" not in text
        assert "The host then has no `http_request` line for the call" in text
        assert f"`{ENVELOPE_SPAN}`" in text


@pytest.fixture
async def agent_client(settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    """The agent routes in-process, with the secret on every request."""
    app = create_app(settings)
    async with run_lifespan(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://host.test",
        headers=agent_headers(),
    ) as client:
        yield client


class TestTheStatusesAnswered:
    """What the table says, asked of the host itself: the cases a tool can cause."""

    async def test_a_wrong_method_on_every_route_is_405_in_the_envelope(
        self, agent_client: httpx.AsyncClient
    ) -> None:
        assert status_codes()[405] == ErrorCode.METHOD_NOT_ALLOWED.value
        cases = {
            ORACLE_SOLUTION_PATH: ("POST", "/get-solution/x"),
            ORACLE_SYMBOL_CLASSES_PATH: ("PUT", ORACLE_SYMBOL_CLASSES_PATH),
            ORACLE_SAVE_SOLUTION_PATH: ("GET", ORACLE_SAVE_SOLUTION_PATH),
        }
        assert set(cases) == SETUP_PAGE_ROUTES
        for method, path in cases.values():
            answer = await agent_client.request(method, path)
            assert answer.status_code == 405, (method, path)
            assert answer.json()["error"]["code"] == status_codes()[405]

    async def test_no_secret_a_long_id_and_a_large_body_answer_as_the_table_says(
        self, agent_client: httpx.AsyncClient, settings: Settings
    ) -> None:
        table = status_codes()
        no_secret = await agent_client.get(
            ORACLE_SYMBOL_CLASSES_PATH, headers={AGENT_SECRET_HEADER: ""}
        )
        assert (no_secret.status_code, no_secret.json()["error"]["code"]) == (404, table[404])
        too_long = await agent_client.get("/get-solution/" + "a" * (MAX_ID_LENGTH + 1))
        assert (too_long.status_code, too_long.json()["error"]["code"]) == (422, table[422])
        large = await agent_client.post(
            ORACLE_SAVE_SOLUTION_PATH,
            content=b"{" + b" " * settings.max_request_bytes + b"}",
            headers={"content-type": "application/json"},
        )
        assert (large.status_code, large.json()["error"]["code"]) == (413, table[413])


class TestTheStatesAndLinesAnswered:
    """What the page says about `failed` and `rejected`, asked of the host itself."""

    async def test_an_internal_error_on_the_read_route_answers_as_the_page_says(
        self, agent_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        row = [r for r in status_rows() if code(r[0]) == "500"]
        assert len(row) == 1
        named = re.search(r"`GET (/\S+)` answers `(\d+)` with `(\w+)` instead", row[0][2])
        assert named, row
        path, status, state = named.groups()

        def broken(*args: Any, **kwargs: Any) -> None:
            raise RuntimeError("planted")

        monkeypatch.setattr("app.oracle.router_agent.read_solution", broken)
        with every_log_line() as lines:
            answer = await agent_client.get(path.replace("…", "sub_x"))
        assert (answer.status_code, answer.json().get("status")) == (int(status), state)
        assert set(answer.json()) == {"subexerciseId", "status"}
        assert page_states()[state] == set()
        internal = [ln for ln in lines if ln.startswith("{") and '"event":"internal_error"' in ln]
        assert internal and all(json.loads(ln)["reason"] == "RuntimeError" for ln in internal)

    async def test_a_refused_body_gets_the_outcome_the_page_names(
        self, agent_client: httpx.AsyncClient
    ) -> None:
        text = section("Troubleshooting")
        table = text[text.index("`outcome` of `oracle_save_solution`") :]
        refused = [code(row[0]) for row in table_rows(table) if "`422`" in row[1]]
        assert len(refused) == 1
        with every_log_line() as lines:
            answer = await agent_client.post(ORACLE_SAVE_SOLUTION_PATH, json={})
        assert answer.status_code == 422
        saves = [
            json.loads(ln)
            for ln in lines
            if ln.startswith("{") and f'"event":"{SAVE_EVENT}"' in ln
        ]
        assert [line["outcome"] for line in saves] == refused


class TestStatementsOfThePage:
    """Statements a name alone cannot carry, each bound to its sentence."""

    def test_the_access_line_has_the_fields_the_page_names(self) -> None:
        row = [r for r in table_rows(section("Troubleshooting")) if r[0] == "`http_request`"]
        assert len(row) == 1
        named = set(re.findall(r"`(\w+)`", row[0][1]))
        assert named == http_request_fields()

    def test_every_internal_error_line_names_the_type_in_reason(self) -> None:
        row = [r for r in table_rows(section("Troubleshooting")) if r[0] == "`internal_error`"]
        assert len(row) == 1 and "`reason` is the type" in row[0][1]
        assert all("reason" in fields for fields in internal_error_fields())

    def test_the_save_line_carries_the_sub_conversation_id(self) -> None:
        text = flat(section("Troubleshooting"))
        assert "the field `sub_conversation_id` of `oracle_save_solution`" in text
        row = [r for r in table_rows(section("Troubleshooting")) if r[0] == f"`{SAVE_EVENT}`"]
        assert len(row) == 1
        named = set(re.findall(r"`(\w+)`", row[0][1]))
        assert {"sub_conversation_id", "outcome"} <= named <= save_log_fields()

    def test_the_path_id_has_the_bound_of_the_body_ids(self) -> None:
        assert "has the same bound as `subexerciseId` in the body" in flat(section("Limits"))
        bound = inspect.signature(solution_route).parameters["subexercise_id"].default
        path_max = [m.max_length for m in bound.metadata if hasattr(m, "max_length")]
        schema = SaveSolutionRequest.model_json_schema(by_alias=True)["properties"]
        classes = next(s for s in schema["symbolClasses"]["anyOf"] if s.get("type") == "array")
        assert path_max == [MAX_ID_LENGTH]
        assert schema["subexerciseId"]["maxLength"] == MAX_ID_LENGTH
        assert classes["items"]["maxLength"] == MAX_ID_LENGTH
        assert f"{{1,{MAX_ID_LENGTH}}}" in schema["subConversationId"]["pattern"]

    def test_the_rate_limit_covers_the_three_routes(self) -> None:
        assert "it covers all three routes." in flat(section("Limits"))
        assert re.search(r"begrenzte_pfade = alle_pfade\(\)", source("app/main.py"))
        assert alle_pfade() >= SETUP_PAGE_ROUTES

    def test_the_curated_row_decides_kept_as_the_page_says(self) -> None:
        composition = source("app/oracle/composition.py")
        revising = re.findall(rf'auswahl\("{re.escape(CURATED_ROW)}"\) == "(\w+)"', composition)
        assert len(revising) == 1
        text = flat(section("Tools"))
        stays = re.search(rf"`{re.escape(CURATED_ROW)}`: with `(\w+)`, the default, it stays", text)
        replaces = re.search(r"with `(\w+)` the oracle's solution replaces it", text)
        assert stays and replaces
        assert stays.group(1) == ZEILEN[CURATED_ROW].vorgabe != revising[0]
        assert replaces.group(1) == revising[0]
        kept = re.search(
            rf"\| `curated_kept` \|[^|]*\(`{re.escape(CURATED_ROW)}` is `(\w+)`\)",
            section("Troubleshooting"),
        )
        assert kept and kept.group(1) in config_values(CURATED_ROW) - {revising[0]}

    def test_the_class_identifiers_arrive_as_the_list_the_page_names(self) -> None:
        named = re.search(
            r"`(\w+)` arrives as a JSON list of strings; an empty list is allowed",
            flat(section("Tools")),
        )
        assert named
        schema = SaveSolutionRequest.model_json_schema(by_alias=True)["properties"]
        forms = schema[named.group(1)].get("anyOf", [schema[named.group(1)]])
        lists = [form for form in forms if form.get("type") == "array"]
        assert len(lists) == 1
        assert lists[0]["items"]["type"] == "string"
        assert lists[0].get("minItems", 0) == 0

    async def test_the_time_limit_of_the_host_is_the_row_the_page_names(
        self, settings: Settings
    ) -> None:
        text = flat(section("Tools"))
        assert "is this page's own choice, not a number of the host" in text
        assert "console" not in text.lower()
        named = re.search(
            r"the configuration row `(\w+)` \(default `(\d+)` seconds\), ends the request "
            r"with `(\d+)` `(\w+)`",
            text,
        )
        assert named
        row, default, status, error = named.groups()
        assert float(default) == float(ZEILEN[row].vorgabe)
        assert ErrorCode(error) is ErrorCode.REQUEST_TIMEOUT
        assert STATUS[ErrorCode(error)] == int(status)
        assert {tool["response_timeout_secs"] for tool in tools().values()} == {30}
        assert float(default) > 30
        application = create_app(settings)
        async with run_lifespan(application):
            stack = application.user_middleware
            layers = [m for m in stack if getattr(m, "cls", None) is TimeoutMiddleware]
            assert len(layers) == 1
            options: dict[str, Any] = dict(layers[0].kwargs)
            path_limits: dict[str, float] = options.get("pfadgrenzen") or {}
            assert options["timeout_seconds"] == float(default)
            assert not set(path_limits) & SETUP_PAGE_ROUTES

    def test_every_section_of_the_guide_the_page_points_to_is_there(self) -> None:
        references = re.findall(
            r"`docs/betrieb\.md`((?:,? (?:and )?§[\d.]*\d)+)", flat(page_text())
        )
        named = {number for found in references for number in re.findall(r"§([\d.]*\d)", found)}
        assert named == set(SETUP_PAGE_GUIDE_SECTIONS)
        guide = source("docs/betrieb.md")
        for number, word in SETUP_PAGE_GUIDE_SECTIONS.items():
            heading = re.findall(rf"^#+ {re.escape(number)}\.? (.*)$", guide, re.MULTILINE)
            assert len(heading) == 1, number
            assert word in heading[0], (number, heading[0])

    def test_the_read_line_has_the_fields_the_page_names(self) -> None:
        rows = table_rows(section("Troubleshooting"))
        row = [r for r in rows if r[0] == "`oracle_solution_read`"]
        assert len(row) == 1
        named = set(re.findall(r"`(\w+)`", row[0][1])) - set(tools())
        assert named == read_log_fields()
        assert "the state of the answer in `reason`" in row[0][1]
        assert re.search(r'"reason": antwort\.status\.value', source("app/oracle/read_solution.py"))


class TestStatusesEventsAndOutcomes:
    def test_every_log_event_is_written_by_the_host(self) -> None:
        rows = [
            row
            for row in table_rows(section("Troubleshooting"))
            if re.fullmatch(r"`[a-z_]+`", row[0]) and len(row) == 2
        ]
        events = {code(row[0]) for row in rows} - outcomes()
        assert len(events) >= 6
        foreign = sorted(events - agent_path_events())
        assert not foreign, f"no request of an agent route writes the events {foreign}"
        assert {SAVE_EVENT, "oracle_solution_read"} <= events

    def test_every_outcome_is_one_of_the_host(self) -> None:
        text = section("Troubleshooting")
        table = text[text.index("`outcome` of `oracle_save_solution`") :]
        named = {code(row[0]) for row in table_rows(table)}
        assert len(named) >= 6
        assert named == outcomes(), named ^ outcomes()


class TestLimits:
    def test_every_limit_is_the_number_in_the_code(self) -> None:
        rows = table_rows(section("Limits"))
        named = {code(row[2]): int(code(row[1])) for row in rows}
        assert set(named) == set(SETUP_PAGE_LIMITS)
        wrong = {name: value for name, value in named.items() if SETUP_PAGE_LIMITS[name] != value}
        assert not wrong, f"the page names other numbers than the code: {wrong}"

    def test_the_rate_limit_rows_exist(self) -> None:
        named = set(re.findall(r"`(rate_limit_\w+)`", section("Limits")))
        assert len(named) == 2
        assert named <= set(ZEILEN)


def forbidden_findings(text: str) -> dict[str, list[str]]:
    """What the patterns of `SETUP_PAGE_FORBIDDEN` find in `text`."""
    found: dict[str, list[str]] = {}
    for name, pattern in SETUP_PAGE_FORBIDDEN.items():
        hits = [match.group(0) for match in pattern.finditer(text)]
        if hits:
            found[name] = hits
    return found


class TestNothingThatMustNotBePublic:
    def test_the_page_carries_no_address_id_secret_or_working_note(self) -> None:
        findings = forbidden_findings(page_text())
        assert not findings, f"the page carries: {findings}"

    def test_every_pattern_finds_its_planted_value(self) -> None:
        assert set(SETUP_PAGE_PLANTED) == set(SETUP_PAGE_FORBIDDEN)
        for name, planted in SETUP_PAGE_PLANTED.items():
            assert name in forbidden_findings(planted), f"{name} misses {planted!r}"

    def test_the_further_plants_are_caught_as_well(self) -> None:
        for planted in SETUP_PAGE_PLANTED_MORE:
            assert forbidden_findings(planted), planted

    def test_the_placeholders_stand_where_the_values_would(self) -> None:
        text = page_text()
        for placeholder in ("<agent-base-url>", "<secret>", "<oracle-agent>"):
            assert placeholder in text
        assert {entry["agent_id"] for entry in sub_agents()} == {"<oracle-agent>"}
