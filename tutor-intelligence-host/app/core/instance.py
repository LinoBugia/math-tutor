"""The name of this instance — one process, one database (order 43 §5).

## What an instance is

An instance is **a process and a database**. Several courses mean several
instances, not tenants separated inside one database. That decision is made and
lives in the planning documents; what lives here is the cheap part that cannot
be retrofitted without touching everything: the instance has a name, and the
name appears wherever someone has to tell two instances apart —

1. in the header of the admin console;
2. in **every** log line, next to `request_id` (`app/core/logging.py`);
3. in the readiness answer (`app/core/health.py`);
4. for the learner, in `GET /api/instance` (`app/oracle/router_client.py`).

## One value per process, read once at start

The two `config` rows `instance.id` and `instance.label` are read by
`app/main.create_app()` and bound for the lifetime of the process. All four
places above show the **same object**. A label changed in the table takes
effect at the next start — like the rate limits and the time ladder, which the
middleware chain also binds at start. The alternative, reading the rows where
they are shown, would let a log line and the readiness answer of the same
process disagree about who they are; and a log formatter that queries the
database for every line is not an option.

## A missing row is a finding, not an occasion for a default

`create_app()` reads both rows with the checked reader. On a database that
predates order 43 the rows are missing, the reader raises `KonfigurationsError`
— its message names the command that adds exactly the missing rows,
`python -m tools.datenbank konfiguration-anlegen` — and the start stops. There
is deliberately no fallback value in this file: a host that called itself
"unknown" would look like a host with a name.

## Why this file does not read the table itself

`tests/contract/test_schnitt_27.py` enumerates the files that may use the
persistence. `app/main.py` already is the composition point that opens the
database and reads the configuration; this file stays a plain value and a wire
model, so the list does not grow for a second reader of two rows.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.contracts.common import InstanceView

#: The `config` keys of the two rows. Named here once; `app/main.py` reads them.
INSTANCE_ID_KEY = "instance.id"
INSTANCE_LABEL_KEY = "instance.label"


@dataclass(frozen=True)
class InstanceIdentity:
    """Who this process is. Bound once at start, never changed afterwards."""

    id: str
    label: str


def view_of(identity: InstanceIdentity) -> InstanceView:
    """The wire form of the identity: `InstanceView`, exactly two fields.

    The model itself stands in `app/contracts/common.py` — with the contracts of
    the client realm, where the client tree's reader finds its fields. This file
    holds who the process is; that file holds what crosses the wire.
    """
    return InstanceView(id=identity.id, label=identity.label)


__all__ = [
    "INSTANCE_ID_KEY",
    "INSTANCE_LABEL_KEY",
    "InstanceIdentity",
    "InstanceView",
    "view_of",
]
