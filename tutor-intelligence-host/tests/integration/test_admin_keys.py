"""**The keys** — order 45, criterion 7.

> **Der Schlüssel steht nirgends** (Mitschnitt wie 43, jetzt über die neuen
> Wege), **die Umgebung schlägt die Datenbank** (beide Richtungen gemessen),
> **weltlesbare Datenbank bricht den Start ab**.
>
> — order 45 §7, criterion 7, quoted

Three assurances, each with the direction in which it could be green for the
wrong reason:

* **The value stands nowhere.** Worthless with a capture that saw no lines, or a
  search that finds no fragment — both carry a floor, and a planted leak must
  turn it red.
* **The environment beats the database.** Measured in **both** directions: with
  an `export` the table's value must *not* open the agent realm; without one it
  *must*.
* **A database everybody can read stops the start.** The same file with `0600`
  starts — otherwise the abort would only prove that the host is broken.

**No provider is ever called here.** The provider key is followed to the object
the host would send it with (`build_oracle_provider`), whose transport is
replaced by one that fails the test if it is used.
"""

from __future__ import annotations

import hashlib
import os
import pathlib
import stat
from collections.abc import AsyncIterator
from typing import Any

import pytest
from pydantic import SecretStr

from app.admin import setting
from app.admin.router import KEY_REMOVE_PATH, KEY_SET_PATH, KEYS_PATH, MAX_KEY_VALUE_LENGTH
from app.core.config import MIN_AGENT_SECRET_LENGTH, OracleProviderSettings
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import ProductionConfigError, create_app
from app.oracle.composition import ProviderZweigError, build_oracle_provider
from app.storage.datenbank import PRIVATE_MODE, DatabasePermissionError, verbinde
from app.storage.keystore import (
    AGENT_SECRET,
    KEY_RULES,
    ORACLE_API_KEY,
    ORACLE_MODEL,
    KeyStore,
    KeyStoreError,
    fingerprint,
)
from tests.admin_support import (
    ADMIN_ROUTES_AT_LEAST,
    SUBEXERCISE,
    TEST_ADMIN_KEY,
    admin_door,
    admin_request_plan,
    admin_settings,
    built_admin_app,
    drive,
    every_log_line,
    inner_door,
    key_headers,
    places_that_carry,
)
from tests.baum import python_dateien
from tests.conftest import JETZT, TEST_AGENT_SECRET, run_lifespan

#: Values of the proof — spelled so that none can occur in a line by accident,
#: and none shares eight characters in a row with another or with the suite's.
STORED_AGENT_SECRET = "dbAGENTw4Xn8Rt2Lq6Vz0Hc5Jf9Pm3Ks7Yb1GdUe"
STORED_PROVIDER_KEY = "sk-probe-db-Qm7Tz3Vx9Lc1Nf5Hr8Wp2Ky6Jd4Sg0BaUo"
EXPORTED_PROVIDER_KEY = "sk-probe-env-Ue2Gb6Jn0Rq4Yt8Xk3Cf7Lw1Pd5Zh9MsVa"
REFUSED_VALUE = "tooSHORT-but-Dist1nct"
STORED_MODEL = "claude-probe-exact-2026"

#: The values that must stand nowhere. (The model id is no secret: it is
#: **meant** to appear in every `runs` row of a real run — see the report.)
SECRETS_OF_THE_PROOF = (STORED_AGENT_SECRET, STORED_PROVIDER_KEY, REFUSED_VALUE)

#: Permission bits that stop the start, and ones that do not.
REFUSED_MODES = (0o644, 0o604, 0o602, 0o666, 0o606)
ACCEPTED_MODES = (0o600, 0o640, 0o660, 0o400)

#: A value **the body model refuses** — longer than `MAX_KEY_VALUE_LENGTH`, so it never
#: reaches the key store. Letters that are no hex digits: a piece of it cannot stand in a
#: hash or a fingerprint by accident.
OVERLONG_VALUE = "".join(
    "GHJKLMNPQRSTUVWXYZ"[hashlib.sha256(str(number).encode()).digest()[0] % 18]
    for number in range(640)
)

#: The pieces a text is searched for. At least this long, or it is a letter pair.
PIECE_WIDTH = 8


def pieces_of(value: str) -> list[str]:
    """Every piece of `PIECE_WIDTH` characters. A text carries a fragment of at least that
    length if and only if it carries one of these — the search of `places_that_carry()`,
    without its quadratic number of fragments (this value is 640 characters long).
    """
    return [value[start : start + PIECE_WIDTH] for start in range(len(value) - PIECE_WIDTH + 1)]


#: What is no value of a key — `(name, value, reason code)`.
KEYS_OUT_OF_RANGE = (
    (AGENT_SECRET, "x" * (MIN_AGENT_SECRET_LENGTH - 1), "key_length_out_of_range"),
    (AGENT_SECRET, "x" * 501, "key_length_out_of_range"),
    (
        AGENT_SECRET,
        "with a blank in the middle of it, and long enough",
        "key_has_forbidden_characters",
    ),
    (AGENT_SECRET, STORED_AGENT_SECRET + "\n", "key_has_forbidden_characters"),
    (ORACLE_API_KEY, "short", "key_length_out_of_range"),
    (ORACLE_MODEL, "claude-sonnet-latest", "model_id_is_an_alias"),
    (ORACLE_MODEL, "", "key_length_out_of_range"),
    ("TIH_ADMIN_SECRET", "x" * 40, "unknown_key"),
)


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(SECRETS_OF_THE_PROOF) == 3
    assert len(REFUSED_MODES) == 5 and len(ACCEPTED_MODES) == 4
    assert len(KEYS_OUT_OF_RANGE) == 8
    assert len(OVERLONG_VALUE) > MAX_KEY_VALUE_LENGTH and len(set(pieces_of(OVERLONG_VALUE))) >= 100
    # Four since order 54: `TIH_ELEVENLABS_API_KEY`, the tutor's key, after the
    # pattern of the three above. Iterated by the console and by `resolve()`.
    assert len(KEY_RULES) == 4


@pytest.fixture
async def built(
    eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
) -> AsyncIterator[Any]:
    async with built_admin_app(eingerichteter_pfad, clock, id_factory) as app:
        yield app


async def post(app: Any, path: str, body: dict[str, Any]) -> Any:
    async with admin_door(app) as client:
        return await client.post(path, headers=key_headers(), json=body)


async def keys_shown(app: Any) -> dict[str, dict[str, Any]]:
    async with admin_door(app) as client:
        answer = await client.get(KEYS_PATH, headers=key_headers())
    assert answer.status_code == 200, answer.text
    return {key["name"]: key for key in answer.json()["keys"]}


# --- 1. Writable, never readable ---------------------------------------------------------------


async def use_every_key_route(app: Any) -> list[str]:
    """The new ways, with accepted and refused values, and then **every** admin
    route — a key must not come back through a view that was there before.
    Returns every body that came back.
    """
    bodies: list[str] = []
    calls = [
        (KEY_SET_PATH, {"name": AGENT_SECRET, "value": STORED_AGENT_SECRET}),
        (KEY_SET_PATH, {"name": ORACLE_API_KEY, "value": STORED_PROVIDER_KEY}),
        (KEY_SET_PATH, {"name": ORACLE_MODEL, "value": STORED_MODEL}),
        (KEY_SET_PATH, {"name": AGENT_SECRET, "value": REFUSED_VALUE}),
        (KEY_SET_PATH, {"name": "NO_SUCH_KEY", "value": REFUSED_VALUE}),
        (KEY_SET_PATH, {"name": AGENT_SECRET, "value": REFUSED_VALUE, "unknown": True}),
        (KEY_SET_PATH, {"name": AGENT_SECRET}),
        (KEY_REMOVE_PATH, {"name": ORACLE_MODEL}),
    ]
    for path, body in calls:
        bodies.append((await post(app, path, body)).text)
    bodies.append(str(await keys_shown(app)))
    async with admin_door(app) as client:
        for request in admin_request_plan(app):
            if request.template in (KEY_SET_PATH, KEY_REMOVE_PATH):
                continue
            for answer in await drive(client, request):
                bodies.append(answer.text)
    return bodies


class TestTheValueStandsNowhere:
    async def test_no_log_line_and_no_body_carries_a_stored_or_a_refused_value(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        with every_log_line() as lines:
            async with built_admin_app(
                eingerichteter_pfad, clock, id_factory, through_module_b=True
            ) as app:
                bodies = await use_every_key_route(app)
                stored = KeyStore(app.state.datenbank).stored()

        assert set(stored) == {AGENT_SECRET, ORACLE_API_KEY}, "the routes did store something"
        assert len(bodies) >= ADMIN_ROUTES_AT_LEAST and len(lines) >= 4 * len(bodies)
        assert sum("validation_failed" in body or "not_found" in body for body in bodies) >= 4
        for secret in SECRETS_OF_THE_PROOF:
            assert places_that_carry(secret, [*lines, *bodies]) == [], secret[:4]

    async def test_what_is_shown_is_a_hash_and_an_origin(self, built: Any) -> None:
        answer = await post(
            built, KEY_SET_PATH, {"name": AGENT_SECRET, "value": STORED_AGENT_SECRET}
        )
        shown = (await keys_shown(built))[AGENT_SECRET]

        assert answer.status_code == 200
        assert answer.json() == {
            "name": AGENT_SECRET,
            "fingerprint": fingerprint(STORED_AGENT_SECRET),
            "updatedAt": built.state.clock.now().isoformat(),
            "takesEffect": "once_per_process",
        }
        assert shown["database"]["fingerprint"] == fingerprint(STORED_AGENT_SECRET)
        # Twelve hex digits of a hash — not a piece of the value.
        assert len(shown["database"]["fingerprint"]) == 12
        assert shown["database"]["fingerprint"] not in STORED_AGENT_SECRET

    def test_no_file_of_the_admin_package_can_read_a_value(self) -> None:
        """`KeyStore.value_for_start()` is the one reader of a value. The
        console stores keys and shows fingerprints; it has no business there.
        """
        files = [datei for datei in python_dateien("app") if datei.parent.name == "admin"]
        readers = [
            datei.name for datei in files if "value_for_start" in datei.read_text(encoding="utf-8")
        ]
        callers = sorted(
            datei.name
            for datei in python_dateien("app")
            if "value_for_start(" in datei.read_text(encoding="utf-8")
        )

        assert len(files) >= 7 and readers == []
        assert callers == ["keystore.py"], callers

    def test_there_is_no_route_that_shows_a_secret(self) -> None:
        from app.admin.router import admin_paths

        paths = admin_paths()

        assert len(paths) >= ADMIN_ROUTES_AT_LEAST
        assert not [path for path in paths if "show" in path or "reveal" in path or "value" in path]

    @pytest.mark.parametrize("name_value_reason", KEYS_OUT_OF_RANGE)
    async def test_a_value_outside_the_range_of_its_key_is_refused_and_changes_nothing(
        self, built: Any, name_value_reason: tuple[str, str, str]
    ) -> None:
        """A key has a checked range like a configuration row — and a refused one
        leaves no half row either.
        """
        from tests.admin_support import database_fingerprint

        name, value, reason = name_value_reason
        before, _ = database_fingerprint(built.state.datenbank)

        answer = await post(built, KEY_SET_PATH, {"name": name, "value": value})

        after, _ = database_fingerprint(built.state.datenbank)
        assert answer.status_code in (404, 422), answer.text
        if value:
            assert answer.json()["error"]["details"]["reason"] == reason
            assert value not in answer.text
        assert before == after

    async def test_a_value_the_body_model_refuses_is_not_echoed_either(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """A value longer than the body model allows is refused where the request is
        parsed, before any code of the console sees it. The framework's own answer to
        that carries the offending input; the host's handler names place and kind only
        (`app/main.py`, `_validation_error`). Held here for the one field whose input is
        a key — found missing when the report to order 45 was written.
        """
        from tests.admin_support import database_fingerprint

        with every_log_line() as lines:
            async with built_admin_app(eingerichteter_pfad, clock, id_factory) as app:
                before, _ = database_fingerprint(app.state.datenbank)
                answer = await post(
                    app, KEY_SET_PATH, {"name": AGENT_SECRET, "value": OVERLONG_VALUE}
                )
                after, _ = database_fingerprint(app.state.datenbank)

        assert answer.status_code == 422 and before == after
        assert answer.json()["error"]["details"]["fields"][0]["location"] == "body.value"
        assert len(lines) >= 4, "a search over no log lines finds nothing"
        pieces = pieces_of(OVERLONG_VALUE)
        carrying = [t[:160] for t in [*lines, answer.text] if any(p in t for p in pieces)]
        assert carrying == []

    def test_the_floor_of_a_stored_agent_secret_is_the_floor_of_the_start(self) -> None:
        """A stored secret below it would be stored and never apply."""
        assert KEY_RULES[AGENT_SECRET].minimum_length == MIN_AGENT_SECRET_LENGTH


class TestTheSearchTurnsRedWhenAValueIsWrittenOut:
    """The counter-probe, standing: the same capture, over a console made to leak."""

    async def test_an_answer_that_echoes_the_value_is_found(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        real = setting.set_key

        def echoes(datenbank: Any, name: str, value: str, **more: Any) -> dict[str, Any]:
            return {**real(datenbank, name, value, **more), "preview": value[:12] + "…"}

        monkeypatch.setattr(setting, "set_key", echoes)
        with every_log_line() as lines:
            async with built_admin_app(
                eingerichteter_pfad, clock, id_factory, through_module_b=True
            ) as app:
                bodies = await use_every_key_route(app)

        assert places_that_carry(STORED_AGENT_SECRET, [*lines, *bodies]) != []

    async def test_a_refusal_that_names_the_value_is_found(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from app.storage import keystore

        def talkative(name: str, value: str) -> None:
            raise KeyStoreError("key_length_out_of_range", f"{name} = {value!r} is too short.")

        monkeypatch.setattr(keystore, "check_value", talkative)
        with every_log_line() as lines:
            async with built_admin_app(
                eingerichteter_pfad, clock, id_factory, through_module_b=True
            ) as app:
                bodies = await use_every_key_route(app)

        assert places_that_carry(REFUSED_VALUE, [*lines, *bodies]) != []

    async def test_a_log_line_that_carries_the_value_is_found(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        import logging

        real = setting.set_key

        def logs_it(datenbank: Any, name: str, value: str, **more: Any) -> dict[str, Any]:
            logging.getLogger("tih.admin").info("key stored", extra={"reason": value})
            return real(datenbank, name, value, **more)

        monkeypatch.setattr(setting, "set_key", logs_it)
        with every_log_line() as lines:
            async with built_admin_app(
                eingerichteter_pfad, clock, id_factory, through_module_b=True
            ) as app:
                await use_every_key_route(app)

        assert places_that_carry(STORED_PROVIDER_KEY, lines) != []

    async def test_a_validation_answer_that_carries_the_input_is_found(
        self,
        eingerichteter_pfad: pathlib.Path,
        clock: FixedClock,
        id_factory: SequenceIdFactory,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The host with the **framework's** answer to a refused body in the place of its
        own: the over-long key comes back in the error body, and the search sees it.
        """
        from fastapi.exception_handlers import request_validation_exception_handler
        from fastapi.exceptions import RequestValidationError

        from app import main

        real = main._register_error_handlers

        def with_the_frameworks_answer(application: Any) -> None:
            real(application)
            application.add_exception_handler(
                RequestValidationError, request_validation_exception_handler
            )

        monkeypatch.setattr(main, "_register_error_handlers", with_the_frameworks_answer)
        async with built_admin_app(eingerichteter_pfad, clock, id_factory) as app:
            answer = await post(app, KEY_SET_PATH, {"name": AGENT_SECRET, "value": OVERLONG_VALUE})

        assert answer.status_code == 422
        assert any(piece in answer.text for piece in pieces_of(OVERLONG_VALUE))


# --- 2. The environment beats the database -------------------------------------------------------


def store(pfad: pathlib.Path, **values: str) -> None:
    """Lays keys into the table **before** the host opens it."""
    with verbinde(pfad, anlegen=False) as datenbank:
        for name, value in values.items():
            KeyStore(datenbank).put(name, value, jetzt=JETZT)


async def agent_realm_answers(app: Any, secret: str) -> int:
    async with inner_door(app) as client:
        answer = await client.get(
            f"/get-solution/{SUBEXERCISE}", headers={"X-Oracle-Agent-Secret": secret}
        )
    return answer.status_code


class TestTheEnvironmentBeatsTheDatabase:
    async def test_with_an_export_the_stored_secret_opens_nothing(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """**Direction one.** Both hold a value; the exported one is in effect."""
        store(eingerichteter_pfad, **{AGENT_SECRET: STORED_AGENT_SECRET})

        async with built_admin_app(eingerichteter_pfad, clock, id_factory) as app:
            with_export = await agent_realm_answers(app, TEST_AGENT_SECRET)
            with_stored = await agent_realm_answers(app, STORED_AGENT_SECRET)
            shown = (await keys_shown(app))[AGENT_SECRET]

        assert (with_export, with_stored) == (200, 404)
        assert shown["running"] == {
            "origin": "environment",
            "fingerprint": fingerprint(TEST_AGENT_SECRET),
        }
        assert shown["environment"] == {"set": True, "fingerprint": fingerprint(TEST_AGENT_SECRET)}
        assert shown["database"]["fingerprint"] == fingerprint(STORED_AGENT_SECRET)
        assert shown["afterRestart"] == "environment"

    async def test_without_an_export_the_stored_secret_is_the_one_in_effect(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """**Direction two.** The same table, no export: the stored value opens
        the agent realm, the suite's own secret does not, and the realm counts
        as configured — not as generated.
        """
        store(eingerichteter_pfad, **{AGENT_SECRET: STORED_AGENT_SECRET})

        async with built_admin_app(
            eingerichteter_pfad,
            clock,
            id_factory,
            agent_secret=None,
            solve_with=STORED_AGENT_SECRET,
        ) as app:
            with_stored = await agent_realm_answers(app, STORED_AGENT_SECRET)
            with_other = await agent_realm_answers(app, TEST_AGENT_SECRET)
            shown = (await keys_shown(app))[AGENT_SECRET]
            async with inner_door(app) as client:
                ready = (await client.get("/health/ready")).json()
            credential = app.state.admin_agent_credential

        assert (with_stored, with_other) == (200, 404)
        assert ready["agentRealm"] == "configured"
        assert shown["running"] == {
            "origin": "database",
            "fingerprint": fingerprint(STORED_AGENT_SECRET),
        }
        assert shown["environment"] == {"set": False, "fingerprint": None}
        assert shown["afterRestart"] == "database"
        assert credential.source == "database" and credential.configured is True

    async def test_with_neither_the_secret_is_generated_as_before(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        async with built_admin_app(
            eingerichteter_pfad, clock, id_factory, agent_secret=None, solve_with=None
        ) as app:
            shown = (await keys_shown(app))[AGENT_SECRET]
            async with inner_door(app) as client:
                ready = (await client.get("/health/ready")).json()

        assert ready["agentRealm"] == "generated"
        assert shown["running"]["origin"] == "generated" and shown["afterRestart"] == "none"

    async def test_an_exported_secret_that_is_too_short_does_not_win(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        """What the environment does not *usably* hold, it does not win with —
        the settings count a short secret as not configured.
        """
        store(eingerichteter_pfad, **{AGENT_SECRET: STORED_AGENT_SECRET})

        async with built_admin_app(
            eingerichteter_pfad,
            clock,
            id_factory,
            agent_secret=SecretStr("short"),
            solve_with=STORED_AGENT_SECRET,
        ) as app:
            opened = await agent_realm_answers(app, STORED_AGENT_SECRET)
            shown = (await keys_shown(app))[AGENT_SECRET]

        assert opened == 200 and shown["running"]["origin"] == "database"

    async def test_a_key_entered_now_takes_effect_at_the_next_start(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        async with built_admin_app(
            eingerichteter_pfad, clock, id_factory, agent_secret=None, solve_with=None
        ) as app:
            entered = await post(
                app, KEY_SET_PATH, {"name": AGENT_SECRET, "value": STORED_AGENT_SECRET}
            )
            now = await agent_realm_answers(app, STORED_AGENT_SECRET)
            shown = (await keys_shown(app))[AGENT_SECRET]

        assert entered.json()["takesEffect"] == "once_per_process"
        assert now == 404, "the running process still holds the secret it started with"
        assert shown["running"]["origin"] == "generated" and shown["afterRestart"] == "database"

        # The restart: a second process on the same file, built the way the host
        # builds itself — the fixture's sheet is there already.
        restarted = create_app(
            admin_settings(eingerichteter_pfad, agent_secret=None),
            clock=FixedClock(clock.now()),
            id_factory=SequenceIdFactory(),
        )
        async with run_lifespan(restarted):
            assert await agent_realm_answers(restarted, STORED_AGENT_SECRET) == 200
            assert await agent_realm_answers(restarted, TEST_AGENT_SECRET) == 404
            assert restarted.state.keys_in_effect[AGENT_SECRET].origin == "database"

    def test_the_provider_key_and_the_model_id_follow_the_same_rule(
        self, eingerichteter_pfad: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Both directions, for the two values of the paid branch — followed to
        the provider object the host would send them with. **Nothing is sent:**
        the transport fails the test if it is used.
        """
        from app.oracle import http_transport

        async def never(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("order 45 sends nothing to a provider")

        monkeypatch.setattr(http_transport.HttpxTransport, "post_json", never)
        store(
            eingerichteter_pfad,
            **{ORACLE_API_KEY: STORED_PROVIDER_KEY, ORACLE_MODEL: STORED_MODEL},
        )

        from_table = create_app(
            admin_settings(eingerichteter_pfad, oracle=OracleProviderSettings(branch="anthropic"))
        )
        provider = build_oracle_provider(from_table.state.settings)
        origins = {name: key.origin for name, key in from_table.state.keys_in_effect.items()}
        from_table.state.datenbank.schliessen()

        assert provider.available and provider.model == STORED_MODEL
        assert fingerprint(_key_of(provider)) == fingerprint(STORED_PROVIDER_KEY)
        assert origins[ORACLE_API_KEY] == origins[ORACLE_MODEL] == "database"

        exported = create_app(
            admin_settings(
                eingerichteter_pfad,
                oracle=OracleProviderSettings(
                    branch="anthropic",
                    api_key=SecretStr(EXPORTED_PROVIDER_KEY),
                    model="claude-probe-exported-1",
                ),
            )
        )
        provider = build_oracle_provider(exported.state.settings)
        origins = {name: key.origin for name, key in exported.state.keys_in_effect.items()}
        exported.state.datenbank.schliessen()

        assert provider.model == "claude-probe-exported-1"
        assert fingerprint(_key_of(provider)) == fingerprint(EXPORTED_PROVIDER_KEY)
        assert origins[ORACLE_API_KEY] == origins[ORACLE_MODEL] == "environment"

    def test_the_paid_branch_without_a_key_anywhere_still_stops_the_start(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """The start abort of order 25a stays — it now asks both places first."""
        with pytest.raises(ProviderZweigError, match="TIH_ORACLE_API_KEY"):
            create_app(
                admin_settings(
                    eingerichteter_pfad, oracle=OracleProviderSettings(branch="anthropic")
                )
            )

    def test_in_production_the_stored_secret_does_not_replace_the_export(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Order 45 §5: "der Startabbruch in `production` bleibt, wie er ist"."""
        store(eingerichteter_pfad, **{AGENT_SECRET: STORED_AGENT_SECRET})

        with pytest.raises(ProductionConfigError, match="agent_secret"):
            create_app(
                admin_settings(
                    eingerichteter_pfad,
                    environment="production",
                    agent_secret=None,
                    admin_secret=SecretStr(TEST_ADMIN_KEY),
                )
            )

    def test_a_stored_value_outside_its_range_stops_the_start_and_is_not_named(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """A row written with an SQLite tool is no exception (Grundsatz K)."""
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            datenbank.ausfuehren(
                "INSERT INTO secrets (name, value, updated_at) VALUES (?, ?, ?)",
                (AGENT_SECRET, REFUSED_VALUE, JETZT.isoformat()),
            )

        with pytest.raises(KeyStoreError) as refusal:
            create_app(admin_settings(eingerichteter_pfad, agent_secret=None))

        assert refusal.value.reason == "key_length_out_of_range"
        assert REFUSED_VALUE not in str(refusal.value)


def _key_of(provider: Any) -> str:
    return str(provider._api_key.get_secret_value())


# --- 3. A database everybody can read stops the start ---------------------------------------


needs_posix = pytest.mark.skipif(os.name != "posix", reason="permission bits are POSIX")


@needs_posix
class TestTheFilePermissions:
    @pytest.mark.parametrize("mode", REFUSED_MODES)
    def test_a_file_others_can_read_or_write_stops_the_start(
        self, eingerichteter_pfad: pathlib.Path, mode: int
    ) -> None:
        os.chmod(eingerichteter_pfad, mode)

        with pytest.raises(DatabasePermissionError) as refusal:
            create_app(admin_settings(eingerichteter_pfad))

        message = str(refusal.value)
        assert f"{mode:04o}" in message and "chmod 600" in message
        assert str(eingerichteter_pfad.resolve()) in message

    @pytest.mark.parametrize("mode", ACCEPTED_MODES)
    async def test_the_same_file_for_its_owner_or_group_starts(
        self, eingerichteter_pfad: pathlib.Path, mode: int
    ) -> None:
        """The other direction — and it runs the start for real."""
        os.chmod(eingerichteter_pfad, 0o600)
        app = create_app(admin_settings(eingerichteter_pfad))
        os.chmod(eingerichteter_pfad, mode)

        async with run_lifespan(app), inner_door(app) as client:
            assert (await client.get("/health/ready")).json()["status"] == "ready"
        assert not _refuses(eingerichteter_pfad)

    def test_a_side_file_of_the_wal_is_checked_with_it(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        side = eingerichteter_pfad.with_name(eingerichteter_pfad.name + "-wal")
        side.write_bytes(b"")
        os.chmod(side, 0o644)

        with pytest.raises(DatabasePermissionError, match="-wal"):
            create_app(admin_settings(eingerichteter_pfad))

    def test_a_database_this_code_creates_is_private_from_its_first_byte(
        self, tmp_path: pathlib.Path
    ) -> None:
        """`python -m tools.datenbank init` creates the file through
        `verbinde()`. With the umask's `0644` the manual would have led straight
        into the start abort above — and `tools/` is not touched by order 45.
        """
        from tools.datenbank.__main__ import main as datenbank_cli

        fresh = tmp_path / "fresh" / "tih.sqlite3"
        previous = os.umask(0o022)
        try:
            code = datenbank_cli(["--pfad", str(fresh), "migrieren"], schreiben=lambda line: None)
        finally:
            os.umask(previous)

        assert code == 0
        assert stat.S_IMODE(fresh.stat().st_mode) == PRIVATE_MODE == 0o600
        assert not _refuses(fresh)

    def test_the_permissions_of_an_existing_file_are_never_changed(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Opening is not repairing: the start says what is wrong and names the
        command; nothing sets the bits of a file somebody else created.
        """
        os.chmod(eingerichteter_pfad, 0o644)

        with verbinde(eingerichteter_pfad) as datenbank:
            assert datenbank.eine_zeile("SELECT COUNT(*) AS n FROM config") is not None

        assert stat.S_IMODE(eingerichteter_pfad.stat().st_mode) == 0o644


def _refuses(pfad: pathlib.Path) -> bool:
    from app.storage.datenbank import check_file_permissions

    return bool(check_file_permissions(pfad))
