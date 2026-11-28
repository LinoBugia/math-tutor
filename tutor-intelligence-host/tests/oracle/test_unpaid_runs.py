"""**What counts as paid counts the same everywhere** (order 45 §6, criterion 8).

> Eine Zeile, die den Provider nie erreicht hat, ist nicht bezahlt. […] Nimm
> auf, was **nachweislich** nie beim Provider war, und nichts weiter. Ein
> abgelehnter, ein abgebrochener und ein fehlgeschlagener Aufruf sind drei
> verschiedene Dinge; nur beim ersten ist sicher, dass niemand etwas berechnet.
>
> — order 45 §6, quoted

Three things are held here, and the second is the one the order is about.

1. **One set.** The cost cap, the catalog and lamp 7 read the same object. A
   place that went back to a list of its own is found
   (`TestThreeReadersOneSet`).
2. **The set is not too wide.** A run is unpaid **if and only if** the provider's
   `complete()` was never called for it. Every way a run can end is driven
   through a gateway whose provider counts its calls — through the real Anthropic
   adapter over a transport that counts its posts, for every status the adapter
   knows (`TestUnpaidMeansNeverSent`). Before order 45 a `401` of the provider
   and a run that never went out wrote **the same** `runs.error`; taking that
   string into the set as it stood would have hidden a host with a wrong key
   from its own cost cap.
3. **The other direction.** A run that reached the provider and failed still
   counts — at the cap, in the catalog and at the lamp.
"""

from __future__ import annotations

import ast
import asyncio
import json
import pathlib
from collections.abc import AsyncIterator
from typing import Any

import pytest
from pydantic import BaseModel, SecretStr

from app.admin import lamps
from app.core import shutdown
from app.core.errors import HostError
from app.core.ids import Clock, FixedClock, IdFactory, SequenceIdFactory
from app.oracle import composition, unpaid
from app.oracle.anthropic_provider import (
    AnthropicOracleProvider,
    TransportConnectionError,
    TransportResponse,
    TransportTimeoutError,
)
from app.oracle.composition import baue_nutzerdeckel
from app.oracle.cost_guard import GLOBAL_REASON, NUTZER_REASON, Nutzerdeckel
from app.oracle.model_output import OracleOutputError
from app.oracle.provider import NotConfiguredOracleProvider, TextBlock
from app.oracle.provider_runner import ProviderGateway
from app.oracle.unpaid import (
    CANCELLED_AT_SHUTDOWN_REASON,
    CANCELLED_REQUEST_ABORTED_REASON,
    CREDENTIALS_REJECTED_REASON,
    UNPAID_REASONS,
    counts_as_paid,
)
from app.storage.datenbank import Datenbank
from app.storage.konfiguration import Konfiguration
from app.storage.promptspeicher import Promptspeicher
from app.storage.transkript import Transkripte, Transkriptschreiber, oeffne_schreiber
from tests.admin_support import (
    admin_door,
    built_admin_app,
    key_headers,
    knock_through_the_gate,
)
from tests.baum import BAUM, python_dateien
from tests.conftest import JETZT

SYSTEM_PROMPT = "You are the solver of the unpaid-run proof. Answer in the schema."

#: Every HTTP status the Anthropic adapter tells apart (`_fehlercode_fuer`), and
#: two it lumps together. Each of them is an answer **of the provider** — the
#: request was there, whatever the bill says.
PROVIDER_STATUSES = (400, 401, 403, 404, 408, 413, 429, 500, 502, 529)

#: The two statuses that used to write the never-sent reason. The finding.
CREDENTIAL_STATUSES = (401, 403)

#: Ways a run ends after the transport was used, other than an error status.
TRANSPORT_FAILURES = (TransportTimeoutError, TransportConnectionError)

#: The two reasons of a cancelled attempt (order 54b): `(shutdown begun, reason)`.
CANCELLATIONS = (
    (True, CANCELLED_AT_SHUTDOWN_REASON),
    (False, CANCELLED_REQUEST_ABORTED_REASON),
)


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(PROVIDER_STATUSES) == 10
    assert len(CREDENTIAL_STATUSES) == 2
    assert len(TRANSPORT_FAILURES) == 2
    assert len(UNPAID_REASONS) == 3
    assert len(CANCELLATIONS) == 2


class _Answer(BaseModel):
    result: str


class CountingTransport:
    """The transport of the real adapter — it counts what was posted."""

    def __init__(self, answer: TransportResponse | Exception) -> None:
        self._answer = answer
        self.posts = 0

    async def post_json(
        self, url: str, headers: dict[str, str], payload: dict[str, Any], timeout_seconds: float
    ) -> TransportResponse:
        self.posts += 1
        if isinstance(self._answer, Exception):
            raise self._answer
        return self._answer


def good_answer(payload: dict[str, Any] | str) -> TransportResponse:
    text = payload if isinstance(payload, str) else json.dumps(payload)
    body = {
        "model": "probe-model-1",
        "stop_reason": "end_turn",
        "content": [{"type": "text", "text": text}],
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }
    return TransportResponse(200, json.dumps(body).encode("utf-8"))


def adapter(transport: CountingTransport, key: str = "probe-key-local-only") -> Any:
    return AnthropicOracleProvider(
        api_key=SecretStr(key), model="probe-model-1", transport=transport
    )


@pytest.fixture
def writer(datenbank: Datenbank, kennungen: IdFactory, uhr: Clock) -> Transkriptschreiber:
    Promptspeicher(datenbank).schreibe_fassung(
        prompt_id="oracle-aufgabe-v1", modul="a", text=SYSTEM_PROMPT, jetzt=JETZT
    )
    return oeffne_schreiber(datenbank, ids=kennungen, clock=uhr)


async def _never_sleep(seconds: float) -> None:
    del seconds


async def drive(
    provider: Any,
    writer: Transkriptschreiber,
    *,
    count_run: Any = None,
    assemble: Any = None,
) -> HostError | None:
    """One use case through the real gateway. Returns the host error, if any."""
    gateway = ProviderGateway(
        provider=provider,
        timeout_seconds=5.0,
        transkript=writer,
        zaehle_lauf=count_run,
        sleep=_never_sleep,
    )
    try:
        await gateway.run(
            system_prompt=SYSTEM_PROMPT,
            user_blocks=[TextBlock(text="3x + 7 = 22")],
            output_schema={"type": "object"},
            schema_name="oracle_teilaufgabenloesung",
            montiere=assemble or (lambda result: _Answer.model_validate(result.payload)),
        )
    except HostError as error:
        return error
    return None


def errors_of(datenbank: Datenbank) -> list[str | None]:
    return [row.error for row in Transkripte(datenbank).letzte(50)]


# --- 2. The set is not too wide -----------------------------------------------------------


class TestUnpaidMeansNeverSent:
    """`error in UNPAID_REASONS`  ⇔  the transport was never used."""

    async def test_no_provider_configured_nothing_is_sent_and_the_row_is_unpaid(
        self, datenbank: Datenbank, writer: Transkriptschreiber
    ) -> None:
        error = await drive(NotConfiguredOracleProvider(), writer)

        assert error is not None and error.code.value == "provider_not_configured"
        assert errors_of(datenbank) == ["provider_not_configured:not_configured"]
        assert counts_as_paid(errors_of(datenbank)[0]) is False

    async def test_an_adapter_without_a_key_is_turned_away_before_its_transport(
        self, datenbank: Datenbank, writer: Transkriptschreiber
    ) -> None:
        """The real adapter, `available` false: not one post, and unpaid."""
        transport = CountingTransport(good_answer({"result": "x = 5"}))

        await drive(adapter(transport, key=""), writer)

        assert transport.posts == 0
        assert errors_of(datenbank) == ["provider_not_configured:not_configured"]

    async def test_the_refusal_books_nothing_against_the_cap(
        self, datenbank: Datenbank, writer: Transkriptschreiber
    ) -> None:
        """Until order 45 the process counter counted these attempts as begun
        runs: a free walk through the manual used up budget.
        """
        booked: list[str] = []

        await drive(NotConfiguredOracleProvider(), writer, count_run=lambda: booked.append("x"))

        assert booked == []

    @pytest.mark.parametrize("status", PROVIDER_STATUSES)
    async def test_every_answer_of_the_provider_counts_as_paid(
        self, datenbank: Datenbank, writer: Transkriptschreiber, status: int
    ) -> None:
        """**The other direction, for every status the adapter knows.** The
        request was at the provider; the row must not look like one that was not.
        """
        transport = CountingTransport(TransportResponse(status, b'{"type":"error"}'))

        error = await drive(adapter(transport), writer)

        assert error is not None
        assert transport.posts >= 1
        rows = errors_of(datenbank)
        assert len(rows) == transport.posts, "one row per attempt that went out"
        for reason in rows:
            assert reason is not None and counts_as_paid(reason), (status, reason)

    @pytest.mark.parametrize("status", CREDENTIAL_STATUSES)
    async def test_a_rejected_key_is_named_apart_from_a_missing_provider(
        self, datenbank: Datenbank, writer: Transkriptschreiber, status: int
    ) -> None:
        """The finding of order 45: both used to write `…:not_configured`."""
        transport = CountingTransport(TransportResponse(status, b'{"type":"error"}'))

        error = await drive(adapter(transport), writer)

        assert error is not None and error.code.value == "provider_not_configured"
        assert (error.details or {})["reason"] == CREDENTIALS_REJECTED_REASON
        assert errors_of(datenbank) == [f"provider_not_configured:{CREDENTIALS_REJECTED_REASON}"]
        assert transport.posts == 1

    @pytest.mark.parametrize("failure", TRANSPORT_FAILURES)
    async def test_an_aborted_call_counts_as_paid(
        self, datenbank: Datenbank, writer: Transkriptschreiber, failure: type[Exception]
    ) -> None:
        """Aborted is not rejected: the request left, and nobody on this side
        knows whether the provider worked on it.
        """
        transport = CountingTransport(failure("probe"))

        await drive(adapter(transport), writer)

        assert transport.posts >= 1
        assert all(counts_as_paid(reason) for reason in errors_of(datenbank))
        assert len(errors_of(datenbank)) == transport.posts

    @pytest.mark.parametrize(("shutting_down", "reason"), CANCELLATIONS)
    async def test_a_cancelled_call_leaves_its_row_and_counts_as_paid(
        self,
        datenbank: Datenbank,
        writer: Transkriptschreiber,
        shutting_down: bool,
        reason: str,
    ) -> None:
        """**Order 54b.** A run cancelled while `complete()` runs wrote no row
        before 54b: it vanished from `runs`, from the cap and from the catalog.
        Now it leaves one — why it ended, no answer, no usage — and the
        cancellation goes on to the caller unchanged.
        """
        provider = BlockingProvider()
        if shutting_down:
            shutdown.begin()
        try:
            run = asyncio.create_task(drive(provider, writer))
            await provider.entered.wait()
            run.cancel()
            with pytest.raises(asyncio.CancelledError):
                await run
        finally:
            shutdown.clear()

        assert provider.calls == 1
        rows = Transkripte(datenbank).letzte(50)
        assert [(row.error, row.raw_response, row.usage) for row in rows] == [(reason, None, None)]
        assert counts_as_paid(reason) and reason not in UNPAID_REASONS

    async def test_a_failed_assembly_and_a_good_run_count_as_paid(
        self, datenbank: Datenbank, writer: Transkriptschreiber
    ) -> None:
        def refuse(result: Any) -> Any:
            raise OracleOutputError("final_answer_missing")

        failing = CountingTransport(good_answer({"result": "x = 5"}))
        await drive(adapter(failing), writer, assemble=refuse)
        good = CountingTransport(good_answer({"result": "x = 5"}))
        assert await drive(adapter(good), writer) is None

        rows = errors_of(datenbank)
        assert failing.posts == 2 and good.posts == 1 and len(rows) == 3
        assert all(counts_as_paid(reason) for reason in rows)

    async def test_the_cap_turns_a_run_away_before_the_transport(
        self, datenbank: Datenbank, writer: Transkriptschreiber
    ) -> None:
        """The two reasons the set held before order 45 — under the same rule."""
        cap = Nutzerdeckel(je_nutzer=1, je_fenster=100, fenster_sekunden=3600.0)
        transport = CountingTransport(good_answer({"result": "x = 5"}))

        assert (
            await drive(adapter(transport), writer, count_run=lambda: cap.verbrauche("u")) is None
        )
        rejected = await drive(adapter(transport), writer, count_run=lambda: cap.verbrauche("u"))

        assert rejected is not None and transport.posts == 1
        rows = errors_of(datenbank)
        assert sorted(counts_as_paid(reason) for reason in rows) == [False, True]
        assert f"validation_failed:{NUTZER_REASON}" in rows

    def test_the_set_is_exactly_the_three_refusals_of_the_gateway(self) -> None:
        """An equality. A fourth reason is a decision about what the cost cap no
        longer sees — it is taken here too, with the proof above extended.
        """
        assert set(UNPAID_REASONS) == {
            f"validation_failed:{NUTZER_REASON}",
            f"provider_unavailable:{GLOBAL_REASON}",
            "provider_not_configured:not_configured",
        }

    def test_the_gateway_is_the_only_place_that_writes_the_never_sent_reason(self) -> None:
        """The proof above holds for the providers it drives. This holds the
        source: outside the gateway and the set itself, no file of `app/oracle/`
        builds a host error with that reason.
        """
        users = sorted(
            file.name
            for file in python_dateien("app/oracle")
            if "NEVER_SENT_REASON" in file.read_text(encoding="utf-8")
        )
        assert users == ["provider_runner.py", "unpaid.py"]


# --- 1. and 3.: three readers, one set ------------------------------------------------------


class BlockingProvider:
    """A provider whose `complete()` never returns — until it is cancelled."""

    provider = "blocking-fake"
    model = "blocking-fake-model"
    available = True

    def __init__(self) -> None:
        self.calls = 0
        self.entered = asyncio.Event()

    async def complete(self, request: Any) -> Any:
        self.calls += 1
        self.entered.set()
        await asyncio.Event().wait()


def plant_run(datenbank: Datenbank, run_id: str, error: str | None, clock: FixedClock) -> None:
    """A `runs` row of **now**, as the gateway writes it — with the given error."""
    datenbank.ausfuehren(
        "INSERT INTO runs (id, module, prompt_id, prompt_version, prompt_hash, model_id, "
        "request_blocks, duration_ms, error, created_at, user_id) "
        "VALUES (?, 'c', 'oracle-rueckfrage-v1', 1, 'h', 'not_configured', '[]', 1.0, ?, ?, ?)",
        (run_id, error, clock.now().isoformat(), "probe-user"),
    )


def cap_count(datenbank: Datenbank, clock: FixedClock) -> int:
    """What the cost cap of this host counts as paid in its window — through the
    function the host builds its cap from, not through a copy of its query.
    """
    from app.oracle.composition import _bestand_aus_runs

    counted = _bestand_aus_runs(datenbank, 3600.0, clock)
    assert counted is not None
    return counted(None)


def catalog_count(datenbank: Datenbank) -> tuple[int, int]:
    """`(paid, unpaid)` over everything the catalog of the command line counts."""
    from tools.datenbank.katalog import baue_katalog

    katalog = baue_katalog(datenbank, grenze=200)
    costs = [
        entry
        for stand in katalog.aufgaben
        for group in (stand.kosten, *(teil.kosten for teil in stand.teilaufgaben))
        for entry in group.values()
    ] + list(katalog.unattributed.values())
    return sum(entry.bezahlt for entry in costs), sum(entry.unbezahlt for entry in costs)


@pytest.fixture
async def built(
    eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
) -> AsyncIterator[Any]:
    async with built_admin_app(eingerichteter_pfad, clock, id_factory) as app:
        knock_through_the_gate(app)
        yield app


async def lamp_seven(app: Any) -> dict[str, Any]:
    async with admin_door(app) as client:
        answer = await client.get("/admin/api/lamps", headers=key_headers())
    assert answer.status_code == 200
    return next(lamp for lamp in answer.json()["lamps"] if lamp["number"] == 7)


#: Lamp 7 walks over the latest runs at least twice: once for what decides its
#: colour, once for what it counts as never sent. A walk count of zero would mean
#: the guard below looks at nothing (a renamed variable, a moved function).
WALKS_OVER_LATEST_RUNS_AT_LEAST = 2


def walks_over_latest_runs(source: str) -> list[tuple[str, bool]]:
    """Every comprehension and every loop in `_clean_start` that walks `latest`,
    as source text, with whether it asks `counts_as_paid()`.
    """
    tree = ast.parse(source)
    lamp = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "_clean_start"
    )
    walks: list[tuple[str, bool]] = []
    for node in ast.walk(lamp):
        if isinstance(node, ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp):
            sources = [generator.iter for generator in node.generators]
        elif isinstance(node, ast.For | ast.AsyncFor):
            sources = [node.iter]
        else:
            continue
        if not any(isinstance(walked, ast.Name) and walked.id == "latest" for walked in sources):
            continue
        asks = any(
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Name)
            and call.func.id == "counts_as_paid"
            for call in ast.walk(node)
        )
        walks.append((ast.unparse(node), asks))
    return walks


class TestThreeReadersOneSet:
    def test_the_legacy_name_is_the_same_object(self) -> None:
        """`tools/datenbank/katalog.py` imports `UNBEZAHLTE_GRUENDE` from the
        composition. A copy there would be the second list the order forbids.
        """
        assert composition.UNBEZAHLTE_GRUENDE is unpaid.UNPAID_REASONS

    async def test_a_run_that_never_went_out_is_unpaid_at_all_three(
        self, built: Any, clock: FixedClock
    ) -> None:
        """**Criterion 8.** One `provider_not_configured` row, three readers."""
        datenbank = built.state.datenbank
        cap_before = cap_count(datenbank, clock)
        paid_before, unpaid_before = catalog_count(datenbank)
        lamp_before = await lamp_seven(built)

        plant_run(datenbank, "run_never_sent", "provider_not_configured:not_configured", clock)

        assert cap_count(datenbank, clock) == cap_before
        assert catalog_count(datenbank) == (paid_before, unpaid_before + 1)
        lamp = await lamp_seven(built)
        assert lamp["facts"]["paidRuns"] == lamp_before["facts"]["paidRuns"]
        assert lamp["facts"]["neverSentRuns"] == lamp_before["facts"]["neverSentRuns"] + 1

    async def test_a_run_that_reached_the_provider_and_failed_is_paid_at_all_three(
        self, built: Any, clock: FixedClock
    ) -> None:
        """**The other direction** — otherwise the cap has been made blind."""
        datenbank = built.state.datenbank
        cap_before = cap_count(datenbank, clock)
        paid_before, unpaid_before = catalog_count(datenbank)
        lamp_before = await lamp_seven(built)

        plant_run(
            datenbank,
            "run_key_rejected",
            f"provider_not_configured:{CREDENTIALS_REJECTED_REASON}",
            clock,
        )

        assert cap_count(datenbank, clock) == cap_before + 1
        assert catalog_count(datenbank) == (paid_before + 1, unpaid_before)
        lamp = await lamp_seven(built)
        assert lamp["facts"]["paidRuns"] == lamp_before["facts"]["paidRuns"] + 1
        assert lamp["state"] == "red"

    @pytest.mark.parametrize("reason", [reason for _, reason in CANCELLATIONS])
    async def test_a_cancelled_run_is_paid_at_all_three(
        self, built: Any, clock: FixedClock, reason: str
    ) -> None:
        """**Order 54b, addendum 2.** Paid means the provider was reached; a
        cancellation arrives only inside `complete()`. The cap, the catalog and
        lamp 7 count the row alike — through the one set.
        """
        datenbank = built.state.datenbank
        cap_before = cap_count(datenbank, clock)
        paid_before, unpaid_before = catalog_count(datenbank)
        lamp_before = await lamp_seven(built)

        plant_run(datenbank, "run_cancelled", reason, clock)

        assert cap_count(datenbank, clock) == cap_before + 1
        assert catalog_count(datenbank) == (paid_before + 1, unpaid_before)
        lamp = await lamp_seven(built)
        assert lamp["facts"]["paidRuns"] == lamp_before["facts"]["paidRuns"] + 1
        assert lamp["facts"]["neverSentRuns"] == lamp_before["facts"]["neverSentRuns"]

    async def test_the_walk_through_the_manual_leaves_lamp_seven_green(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """Finding B-4 of report 44, as it happened: a host in the branch
        `replay`, a run that cannot reach a provider — and afterwards lamp 7 was
        red. The run is real here, not planted: it goes through the real module,
        the real gateway and `NotConfiguredOracleProvider`.

        Until the cut of modules B and C the walk was the reconsult of the
        manual's proof 1; since the cut it is the upload from the inside the
        manual names for the replay branch (`docs/betrieb.md` §4.3: "ein Upload
        von innen liefert im Replay-Zweig `503`") — a run of module A.
        """
        from app.main import create_app
        from tests.admin_support import admin_settings, inner_door
        from tests.conftest import make_png, run_lifespan

        app = create_app(admin_settings(eingerichteter_pfad), clock=clock, id_factory=id_factory)
        knock_through_the_gate(app)
        async with run_lifespan(app):
            async with inner_door(app) as client:
                answer = await client.post(
                    "/api/exercises",
                    content=make_png(16, 8),
                    headers={"content-type": "image/png"},
                )
            assert answer.status_code == 503, answer.text
            rows = errors_of(app.state.datenbank)
            assert rows == ["provider_not_configured:not_configured"]

            lamp = await lamp_seven(app)
            counted_by_the_cap = cap_count(app.state.datenbank, clock)

        assert lamp["state"] == "green"
        assert lamp["facts"]["paidRuns"] == 0 and lamp["facts"]["neverSentRuns"] == 1
        assert counted_by_the_cap == 0

    def test_lamp_seven_has_no_list_of_its_own(self) -> None:
        """The lamp reads `counts_as_paid`, names no reason itself — and **every**
        walk it makes over the latest runs asks that one definition.

        The last clause came out of the counter-probe of the report (GP-8a).
        With `paid = [run for run in latest if run["modelId"] != replay]` the lamp
        had a rule of its own again; the two behaviour tests above turned red, and
        this guard stayed **green**: it looked for the text `counts_as_paid(run[`,
        and the two other lists of the function still carried it. A guard by this
        name has to see a list that stopped asking.
        """
        source = (BAUM / "app" / "admin" / "lamps.py").read_text(encoding="utf-8")

        assert lamps.counts_as_paid is unpaid.counts_as_paid
        for reason in UNPAID_REASONS:
            assert reason not in source, reason

        walks = walks_over_latest_runs(source)
        assert len(walks) >= WALKS_OVER_LATEST_RUNS_AT_LEAST, walks
        on_their_own = [text for text, asks in walks if not asks]
        assert on_their_own == [], (
            "Lamp 7 sorts the latest runs without asking counts_as_paid(): "
            f"{on_their_own}. What counts as paid is decided in app/oracle/unpaid.py and "
            "nowhere else — the cost cap and the catalog read the same set (order 45 §6)."
        )

    def test_the_guard_over_lamp_seven_sees_a_list_that_stopped_asking(self) -> None:
        """The guard above, held against the break it missed — and against an empty
        look: a function without any walk over `latest` is not "clean", it is
        unseen.
        """
        broken = (
            "async def _clean_start(app):\n"
            "    latest = recent(app)\n"
            "    never_sent = [run for run in latest if not counts_as_paid(run['error'])]\n"
            "    paid = [run for run in latest if run['modelId'] != replay]\n"
            "    return paid, never_sent\n"
        )
        renamed = broken.replace("latest", "recent_runs")

        assert [asks for _, asks in walks_over_latest_runs(broken)] == [True, False]
        assert len(walks_over_latest_runs(renamed)) < WALKS_OVER_LATEST_RUNS_AT_LEAST

    def test_the_cap_is_built_over_the_same_set(
        self, konfigurierte_datenbank: Datenbank, clock: FixedClock
    ) -> None:
        """Through `baue_nutzerdeckel()`, the way the host and the command line
        build it: a window full of never-sent rows turns nobody away.
        """
        for number in range(5):
            plant_run(
                konfigurierte_datenbank,
                f"run_never_{number}",
                "provider_not_configured:not_configured",
                clock,
            )
        konfigurierte_datenbank.ausfuehren(
            "UPDATE config SET value = '1' WHERE key = 'max_provider_runs_per_window'"
        )
        cap = baue_nutzerdeckel(
            Konfiguration(konfigurierte_datenbank), datenbank=konfigurierte_datenbank, clock=clock
        )

        cap.verbrauche("probe-user")  # does not raise: nothing in the window was paid

        plant_run(konfigurierte_datenbank, "run_paid", "request_timeout:timeout", clock)
        fresh = baue_nutzerdeckel(
            Konfiguration(konfigurierte_datenbank), datenbank=konfigurierte_datenbank, clock=clock
        )
        with pytest.raises(HostError) as error:
            fresh.verbrauche("probe-user")
        assert (error.value.details or {})["reason"] == GLOBAL_REASON

    def test_a_row_outside_the_window_is_not_what_makes_the_difference(
        self, konfigurierte_datenbank: Datenbank, clock: FixedClock
    ) -> None:
        """Guard against a proof that is green for the wrong reason: the planted
        rows lie **inside** the window the cap counts over.
        """
        plant_run(konfigurierte_datenbank, "run_in_window", "request_timeout:timeout", clock)

        assert cap_count(konfigurierte_datenbank, clock) == 1
        clock.advance(2 * 3600.0)
        assert cap_count(konfigurierte_datenbank, clock) == 0
