"""**What counts as paid** — one set, read by everyone who asks (order 45 §6).

> Eine Zeile, die den Provider nie erreicht hat, ist nicht bezahlt.
>
> — order 45 §6, quoted, not translated

Three places ask this question, and until order 45 they gave three answers: the
cost cap (`UNBEZAHLTE_GRUENDE` in `app/oracle/composition.py`), the catalog
(`tools/datenbank/katalog.py`, reading the same name) and lamp 7 of the console,
which had a rule of its own. After a free walk through the manual in the branch
`replay`, lamp 7 was red and the catalog said "2 bezahlte Läufe" (finding B-4 of
report 44). The set now stands **here**; the three read it.

## The rule that decides membership

> **A run is unpaid if and only if `OracleProvider.complete()` was never called
> for it.**

Not "it failed", not "it was rejected by someone", not "the provider did not
bill it". `ProviderGateway._rufe_provider()` produces every reason below
**itself, before `complete()`** — so that nothing can have left the process:

| `runs.error` | who turned the run away |
|---|---|
| `validation_failed:provider_budget_user_window_exhausted` | the cost cap, per user |
| `provider_unavailable:provider_budget_window_exhausted` | the cost cap, global brake |
| `provider_not_configured:not_configured` | the gateway: no provider to call |

The first two are raised by `zaehle_lauf()`, the callback in front of every
single provider run. The third is the gateway's own refusal of a provider whose
`available` is false — raised even before that callback, so that a run nobody
made books nothing against the cap.

`tests/oracle/test_unpaid_runs.py` holds exactly that equivalence with a
provider that counts its `complete()` calls, over every way a run can end.

## What is deliberately **not** in the set

The danger of this set is being too wide, not too narrow: a reason in it is a
reason the cost cap no longer sees.

* **`provider_not_configured:credentials_rejected`** — the provider answered
  `401` or `403`. No bill follows a rejected key, but the request **was** at the
  provider. Until order 45 this case carried the same string as the third row
  above (`_fehlercode_fuer()` maps both statuses to `NOT_CONFIGURED`); taking
  that string into the set as it stood would have made the cap blind for a host
  with a wrong key and an agent in a loop. `als_hostfehler()` now names it
  apart.
* **`request_timeout:timeout`** — aborted. The request went out; whether the
  provider worked on it and bills it, nobody on this side knows.
* **`provider_unavailable:rate_limited`, `…:unavailable`, `…:refused`,
  `…:invalid_output`, `internal_error:invalid_request`, `schema_invalid`** and
  every reason of the output checks — the provider was reached, and most of
  these are billed.
* **`cancelled:host_shutdown` and `cancelled:request_aborted`** (order 54b) —
  the attempt was cancelled while `complete()` was running: by the shutdown of
  the host, or by the host-wide request limit. There is no `await` between the
  cap's callback and the call of `complete()`, so a cancellation can only arrive
  **inside** it (or in the wait between two attempts, after the first one
  reached the provider). The request may already be at the provider and may be
  billed; that is exactly the second sentence of the rule above.
* **A run without an error.**

A rejected, an aborted and a failed call are three different things; only for
the first is it certain that nobody charges anything.

## What this set cannot express

It is keyed on `runs.error`. A run of the replay provider of the single-run
command line (`model_id = replay-fixture`) carries no error and never reached a
provider either. The cost cap counts it **on purpose** — that is how the cap is
exercised for free since order 28a (`docs/betrieb.md` §7) — and the catalog
therefore calls it "bezahlt". Lamp 7 tells it apart by its model id, as the
manual words it ("leer oder nur Replay-Läufe"). Reported to the architect in the
report to order 45; not changed here.
"""

from __future__ import annotations

from typing import Final

from app.core.errors import ErrorCode
from app.oracle.cost_guard import GLOBAL_REASON, NUTZER_REASON
from app.oracle.provider import ProviderErrorCode

#: Reason of a run the gateway refused because the provider cannot make a real
#: call — the value `als_hostfehler()` has always given it.
NEVER_SENT_REASON: Final = ProviderErrorCode.NOT_CONFIGURED.value

#: Reason of a `NOT_CONFIGURED` that came **out of** `complete()`: the provider
#: answered and turned the credentials down. The request was there.
CREDENTIALS_REJECTED_REASON: Final = "credentials_rejected"

#: Reasons of an attempt that was **cancelled** while it ran (order 54b) — written
#: by `ProviderGateway.run()`, which until order 54b wrote no row at all for it:
#: the run vanished from `runs`, and from the cost cap with it.
#:
#: The form is `<code>:<reason>` like every other reason, with a code of its own:
#: a cancelled attempt raised no host error, and none of the closed host error
#: codes (`app/core/errors.py`) says "cancelled". **Both count as paid** — see the
#: module docstring; they are not in the set below, and they must never be.
CANCELLED_AT_SHUTDOWN_REASON: Final = "cancelled:host_shutdown"
CANCELLED_REQUEST_ABORTED_REASON: Final = "cancelled:request_aborted"

#: **`runs.error` values of runs that never reached the provider** — the form is
#: `<host error code>:<reason>`, as `provider_runner._hostgrund()` writes it.
#:
#: A tuple, because `Laufzaehler.seit(ohne_gruende=…)` and the catalog take it
#: as it is; the order is the order of the table in the module docstring.
UNPAID_REASONS: Final[tuple[str, ...]] = (
    f"{ErrorCode.VALIDATION_FAILED.value}:{NUTZER_REASON}",
    f"{ErrorCode.PROVIDER_UNAVAILABLE.value}:{GLOBAL_REASON}",
    f"{ErrorCode.PROVIDER_NOT_CONFIGURED.value}:{NEVER_SENT_REASON}",
)


def counts_as_paid(error: str | None) -> bool:
    """Whether a `runs` row with this `error` counts as a paid provider run.

    Equality on whole values and no prefix match, for the reason
    `Laufzaehler.seit()` gives: a reason that contains another one as a
    substring must not take it out with it.
    """
    return error not in UNPAID_REASONS


__all__ = [
    "CANCELLED_AT_SHUTDOWN_REASON",
    "CANCELLED_REQUEST_ABORTED_REASON",
    "CREDENTIALS_REJECTED_REASON",
    "NEVER_SENT_REASON",
    "UNPAID_REASONS",
    "counts_as_paid",
]
