"""The keys the operator enters in the console — **writable, never readable** (order 45 §5).

Four values: `TIH_ORACLE_API_KEY`, `TIH_ORACLE_MODEL`, `TIH_AGENT_SECRET` and,
since order 54, `TIH_ELEVENLABS_API_KEY` — the key behind the tutor's
conversation token and read-aloud, one per instance. Until order 45 the host
read them from the exported environment and from nowhere else
(`docs/betrieb.md` §2). That stays the way for real deployments. What is added
is a second place for a local test run: a table the console writes into.

## The four rules, and where each is kept

1. **Writable, never readable.** After entering, only fingerprint and origin.
   `KeyStore` has one method that returns a value — `value_for_start()` — and
   `tests/integration/test_admin_keys.py` holds that no file of `app/admin/`
   calls it.
2. **The environment beats the database.** Where an `export` stands, it wins —
   decided in `resolve()`, and only there.
3. **File permissions are checked.** A database everybody can read stops the
   start: `app/storage/datenbank.check_file_permissions`, called by
   `app/main.py`.
4. **The value stands in no log line, no error body, no answer** — not shortened
   either. Every exception of this file names a rule, never the value; the
   fingerprint is a hash, not a piece.

## Every key has a checked range — like every configuration row

Grundsatz K: a value outside its range is turned away loudly, and it is turned
away **before** anything is written (`KeyStore.put`). The range of a key is a
length, a character class and, for the model id, the rule the configuration
table already knows: never a `latest` alias, because then the model changes
without anybody changing anything.

A stored agent secret shorter than the lower bound of the start check would be a
value that *never* applies — `Settings.agent_secret_configured` counts it as not
configured, and the host would generate a replacement while the console showed a
stored key. It is therefore refused here, with the same number.

## What takes effect when

**At the next start.** The agent secret is bound into `AgentRealmMiddleware` when
the app is built, the provider is built once, and neither is swapped under a
running tutor: ElevenLabs holds the old secret until somebody changes it there.
The ElevenLabs key of order 54 follows the same rule: the client behind the
tutor token and the read-aloud is built once, at start (`app/main.py`).
The console says so next to every key.

## What this is at stage W

`provisorisch` (`ADMIN-KONSOLE-UND-INSTANZEN-2026-09-21.md` §3: "Schlüssel in der
Datenbank" is dropped with hosting). With a platform that injects secrets, this
table stays empty and `resolve()` answers `environment` for all four.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Final, Literal

from pydantic import SecretStr

from app.core.config import MIN_AGENT_SECRET_LENGTH, Settings
from app.core.fingerprint import FINGERPRINT_LENGTH, fingerprint
from app.storage.datenbank import Datenbank

#: The four names — the names of the environment variables they stand in for,
#: so that the console, the manual and the table say the same word.
ORACLE_API_KEY: Final = "TIH_ORACLE_API_KEY"
ORACLE_MODEL: Final = "TIH_ORACLE_MODEL"
AGENT_SECRET: Final = "TIH_AGENT_SECRET"  # noqa: S105 - the name of a variable, not a secret
#: Since order 54 §3: the tutor's ElevenLabs key, per instance.
ELEVENLABS_API_KEY: Final = "TIH_ELEVENLABS_API_KEY"

#: Where the value in effect comes from.
KeyOrigin = Literal["environment", "database", "none"]


class KeyStoreError(RuntimeError):
    """A key was turned away, or the table holds something it must not hold.

    Carries a `reason` code for the answer of the console and a sentence for the
    operator. **Neither ever contains the value, a piece of it or its length** —
    the sentence names the rule the value broke.
    """

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class KeyRule:
    """The checked range of one key."""

    name: str
    minimum_length: int
    maximum_length: int
    #: What the whole value has to look like. Deliberately a character class and
    #: not the format of one vendor: a provider may change how its keys look.
    pattern: str
    purpose: str
    #: Whether a `latest` alias is refused — the rule of the `oracle.model` row.
    exact_model_id: bool = False


#: Printable ASCII without a blank. A key pasted with a line break or a blank at
#: the end is the classic way to a header that never matches.
_TOKEN: Final = r"[\x21-\x7e]+"  # noqa: S105 - a character class, not a secret

KEY_RULES: Final[Mapping[str, KeyRule]] = MappingProxyType(
    {
        ORACLE_API_KEY: KeyRule(
            name=ORACLE_API_KEY,
            minimum_length=16,
            maximum_length=500,
            pattern=_TOKEN,
            purpose="The provider key. Needed only in the branch `anthropic`.",
        ),
        ORACLE_MODEL: KeyRule(
            name=ORACLE_MODEL,
            minimum_length=1,
            maximum_length=100,
            pattern=r"[A-Za-z0-9][A-Za-z0-9._:@/-]*",
            purpose="The exact model id. Never a `latest` alias.",
            exact_model_id=True,
        ),
        AGENT_SECRET: KeyRule(
            name=AGENT_SECRET,
            # The bound of the start check, imported and not copied: a secret
            # that is stored and shorter would be stored and never apply.
            minimum_length=MIN_AGENT_SECRET_LENGTH,
            maximum_length=500,
            pattern=_TOKEN,
            purpose="The shared secret of the agent realm — what stands in ElevenLabs.",
        ),
        # Order 54 §3. The bound of the provider key: long enough that a pasted
        # fragment is refused, a character class and not ElevenLabs' current
        # format. Behind it stand the conversation token and the read-aloud;
        # the browser gets neither the key nor a piece of it.
        ELEVENLABS_API_KEY: KeyRule(
            name=ELEVENLABS_API_KEY,
            minimum_length=16,
            maximum_length=500,
            pattern=_TOKEN,
            purpose=(
                "The ElevenLabs key of this instance — for the tutor's conversation "
                "token and the read-aloud. It never leaves the host."
            ),
        ),
    }
)


def check_value(name: str, value: str) -> None:
    """Holds a value against the range of its key. Raises `KeyStoreError`.

    The message names the rule, never the value: it ends up in an answer.
    """
    rule = KEY_RULES.get(name)
    if rule is None:
        raise KeyStoreError(
            "unknown_key", f"There is no key of that name. Known are: {', '.join(KEY_RULES)}."
        )
    if not (rule.minimum_length <= len(value) <= rule.maximum_length):
        raise KeyStoreError(
            "key_length_out_of_range",
            f"{name} must be between {rule.minimum_length} and {rule.maximum_length} "
            f"characters long. The value itself is deliberately not shown.",
        )
    if re.fullmatch(rule.pattern, value) is None:
        raise KeyStoreError(
            "key_has_forbidden_characters",
            f"{name} contains a character that is not allowed — a blank, a line break or a "
            f"character outside of printable ASCII. A value pasted with its line end is the "
            f"usual cause.",
        )
    if rule.exact_model_id and "latest" in value.lower():
        raise KeyStoreError(
            "model_id_is_an_alias",
            f"{name} names a `latest` alias. A model id has to be exact, or the model "
            f"changes without anybody changing anything.",
        )


@dataclass(frozen=True)
class StoredKey:
    """What may be said about a stored key: that it is there, since when, and its hash."""

    name: str
    fingerprint: str
    updated_at: str


class KeyStore:
    """The `secrets` table. Writes check first; reading a value has one door."""

    def __init__(self, datenbank: Datenbank) -> None:
        self._datenbank = datenbank

    def stored(self) -> dict[str, StoredKey]:
        """Every stored key — by name, without its value.

        A name the code does not know is a finding and no freedom, exactly as in
        `config`: it would be a key nobody reads.
        """
        found: dict[str, StoredKey] = {}
        for row in self._datenbank.abfragen(
            "SELECT name, value, updated_at FROM secrets ORDER BY name"
        ):
            name = str(row["name"])
            if name not in KEY_RULES:
                raise KeyStoreError(
                    "unknown_key_in_table",
                    f"The secrets table holds a name the code does not know: {name!r}. "
                    f"Known are: {', '.join(KEY_RULES)}.",
                )
            found[name] = StoredKey(
                name=name,
                fingerprint=fingerprint(str(row["value"])),
                updated_at=str(row["updated_at"]),
            )
        return found

    def value_for_start(self, name: str) -> str | None:
        """**The one reader of a value** — for `resolve()`, at start, and for nobody else.

        The value is held against its rule again: a row written with an SQLite
        tool is no exception, and a key outside its range stops the start
        instead of applying quietly (Grundsatz K, the same rule as for `config`).
        """
        if name not in KEY_RULES:
            raise KeyStoreError("unknown_key", f"There is no key named {name!r}.")
        row = self._datenbank.eine_zeile("SELECT value FROM secrets WHERE name = ?", (name,))
        if row is None:
            return None
        value = str(row["value"])
        check_value(name, value)
        return value

    def put(self, name: str, value: str, *, jetzt: datetime) -> StoredKey:
        """Checks the value, **then** writes it. A refused value changes nothing."""
        check_value(name, value)
        zeitpunkt = jetzt.isoformat()
        with self._datenbank.transaktion() as verbindung:
            _upsert(verbindung, name, value, zeitpunkt)
        return StoredKey(name=name, fingerprint=fingerprint(value), updated_at=zeitpunkt)

    def remove(self, name: str) -> bool:
        """Takes a key out of the table. `False` if there was none.

        There is no "show" and therefore there must be a "remove": a key that
        moved into the environment, or one that was entered by mistake, must not
        stay in a file for ever because nobody can look at it.
        """
        if name not in KEY_RULES:
            raise KeyStoreError(
                "unknown_key", f"There is no key of that name. Known are: {', '.join(KEY_RULES)}."
            )
        with self._datenbank.transaktion() as verbindung:
            cursor = verbindung.execute("DELETE FROM secrets WHERE name = ?", (name,))
        return cursor.rowcount > 0


def _upsert(verbindung: sqlite3.Connection, name: str, value: str, zeitpunkt: str) -> None:
    verbindung.execute(
        "INSERT INTO secrets (name, value, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(name) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (name, value, zeitpunkt),
    )


# --- The environment beats the database -------------------------------------------------


@dataclass(frozen=True)
class KeyInEffect:
    """Where one key of the running process comes from — never what it is."""

    name: str
    origin: KeyOrigin
    #: Fingerprint of the value in effect; `None` where there is none.
    fingerprint: str | None


@dataclass(frozen=True)
class Resolution:
    """The settings the host runs with, and where each key in them came from."""

    settings: Settings
    keys: Mapping[str, KeyInEffect]


def environment_value(settings: Settings, name: str) -> str | None:
    """The value the **environment** holds for this key — usable, or `None`.

    "Usable" is what the settings themselves call it: an agent secret shorter
    than the start bound counts as not configured (`agent_secret_configured`),
    an empty provider key as none (`schluessel_vorhanden`). What the environment
    does not usably hold, it does not win with.
    """
    if name == AGENT_SECRET:
        if settings.agent_secret is None or not settings.agent_secret_configured:
            return None
        return settings.agent_secret.get_secret_value().strip()
    if name == ORACLE_API_KEY:
        if settings.oracle.api_key is None or not settings.oracle.schluessel_vorhanden:
            return None
        return settings.oracle.api_key.get_secret_value()
    if name == ORACLE_MODEL:
        model = (settings.oracle.model or "").strip()
        return model or None
    if name == ELEVENLABS_API_KEY:
        if settings.elevenlabs_api_key is None or not settings.elevenlabs_key_present:
            return None
        return settings.elevenlabs_api_key.get_secret_value()
    raise KeyStoreError("unknown_key", f"There is no key named {name!r}.")


def resolve(settings: Settings, store: KeyStore) -> Resolution:
    """**The environment beats the database** — per key, and nowhere but here.

    Where the environment usably holds a value, it is taken and the table is not
    even asked for that key. Where it does not, the table's value is filled into
    a **copy** of the settings. Everything after this — the branch check, the
    provider, the agent realm — reads that copy and needs to know nothing about
    two sources. Where a key came from stands next to it, never in it.
    """
    keys: dict[str, KeyInEffect] = {}
    from_database: dict[str, str] = {}
    for name in KEY_RULES:
        in_environment = environment_value(settings, name)
        if in_environment is not None:
            keys[name] = KeyInEffect(name, "environment", fingerprint(in_environment))
            continue
        stored = store.value_for_start(name)
        if stored is None:
            keys[name] = KeyInEffect(name, "none", None)
            continue
        keys[name] = KeyInEffect(name, "database", fingerprint(stored))
        from_database[name] = stored

    effective = settings
    if from_database:
        oracle = settings.oracle.model_copy(
            update={
                **(
                    {"api_key": SecretStr(from_database[ORACLE_API_KEY])}
                    if ORACLE_API_KEY in from_database
                    else {}
                ),
                **({"model": from_database[ORACLE_MODEL]} if ORACLE_MODEL in from_database else {}),
            }
        )
        effective = settings.model_copy(
            update={
                "oracle": oracle,
                **(
                    {"agent_secret": SecretStr(from_database[AGENT_SECRET])}
                    if AGENT_SECRET in from_database
                    else {}
                ),
                **(
                    {"elevenlabs_api_key": SecretStr(from_database[ELEVENLABS_API_KEY])}
                    if ELEVENLABS_API_KEY in from_database
                    else {}
                ),
            }
        )
    return Resolution(settings=effective, keys=MappingProxyType(keys))


__all__ = [
    "AGENT_SECRET",
    "ELEVENLABS_API_KEY",
    "FINGERPRINT_LENGTH",
    "KEY_RULES",
    "ORACLE_API_KEY",
    "ORACLE_MODEL",
    "KeyInEffect",
    "KeyOrigin",
    "KeyRule",
    "KeyStore",
    "KeyStoreError",
    "Resolution",
    "StoredKey",
    "check_value",
    "environment_value",
    "fingerprint",
    "resolve",
]
