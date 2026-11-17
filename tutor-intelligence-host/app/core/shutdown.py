"""Whether this process has begun to shut down (order 54b).

One question needs the answer: **why was a provider run cancelled?** A run that
is cancelled leaves a `runs` row since order 54b (`app/oracle/provider_runner.py`),
and its reason must say what happened. Two things can cancel a run in this host:

* **the shutdown** — the first Ctrl-C or SIGTERM (`app/server.py`), the grace
  period that ends for an open request, the lifespan that cancels module B's
  running solves (`app/main.py`);
* **the host-wide request limit** (`app/core/middleware.py`) around a request in
  which module A or C runs. The time layers are built so that the provider's own
  limit ends first (`app/oracle/zeitschichten.py`); structurally it can still
  happen, and "cancelled at shutdown" would then be a false statement in `runs`.

So the process says when its shutdown began, and the gateway asks.

**Set by** the server's signal handler (before any listener stops) and by the
lifespan when it ends (for everyone who runs the app without `app/server.py`).
**Cleared** when a lifespan starts: in the test suite many apps start and stop
in one process, and a flag left from the last one would label the next one's
cancellations wrongly.

A plain module attribute and no `threading.Event`: it is written and read on the
event loop only.
"""

from __future__ import annotations

_begun = False


def begin() -> None:
    """The process is shutting down — from here on a cancelled run was cancelled by it."""
    global _begun
    _begun = True


def clear() -> None:
    """A lifespan starts: whatever an earlier app in this process did is over."""
    global _begun
    _begun = False


def has_begun() -> bool:
    return _begun


__all__ = ["begin", "clear", "has_begun"]
