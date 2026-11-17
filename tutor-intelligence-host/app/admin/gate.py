"""The admin door — the ASGI shell of the third listener (order 43 §2).

```text
127.0.0.1:8082   admin_app(application)   the admin realm only   (the console)
```

## Built from the gate that is already checked

The door **is** an `app.aussen.AussenTor`, given the admin paths instead of the
agent paths. That is the point and not a shortcut: the class decides by
`Pfadmuster` — the one path normal form of this host —, turns everything else
away with the answer of a path that exists nowhere, answers the lifespan itself
and gives a rejected request its id. A second gate class would be a second place
at which someone decides what a path is; the start check
(`app.aussen.pruefe_realmgrenze`) and `tests/integration/test_aussenweg.py`
would then prove their property for one gate and not for the other.

## The one thing this file adds: the mark

`AdminDoorMark` sits between the gate and the app and marks every request **the
gate let through** as having come through the admin door
(`app.core.middleware.ADMIN_DOOR`). Behind the gate and not in front of it: what
the gate turns away never reaches the mark, so a marked request is one whose
path the gate accepted.

`AdminRealmMiddleware` opens an admin path only for a marked request that
carries the key. Without this shell — `uvicorn app.main:app`, the inner
listener, the outer listener — there is no mark, and the admin realm answers 404
to everybody, the right key included.

## What the door offers

Exactly the routes of `app/admin/router.py`. No `/health`, no client route, no
agent route: each listener offers exactly its set.
"""

from __future__ import annotations

from typing import Any

from app.aussen import (
    AdminRealmMismatchError,
    AussenTor,
    admin_erreichbare_pfade,
    pruefe_realmgrenze,
)
from app.core.middleware import ADMIN_DOOR, ADMIN_DOOR_KEY


class AdminDoorError(RuntimeError):
    """The admin door is configured in a way it must not run.

    A bind address other than `127.0.0.1`, or a port that is also the inner or
    the outer one (`Settings.check_admin_door()`). A start abort in every
    environment and no warning: the address and the numbers **are** the
    separation between a console on this machine and the bunch of keys in the
    net.
    """


class AdminDoorMark:
    """Marks what came through the admin gate. Nothing else, and nothing else may.

    The mark is set **in** the scope the server built and not on a copy: the
    route that answered is written into the same scope by the router, and the
    proofs read it from there.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        if scope["type"] == "http":
            scope[ADMIN_DOOR_KEY] = ADMIN_DOOR
        await self.app(scope, receive, send)


def admin_app(app: Any) -> AussenTor:
    """The ASGI app of the third listener for a built inner app — start check included.

    Built by `app/server.py` and driven by the proofs in
    `tests/integration/test_admin_realm.py`: both get the same object, for the
    reason `aussen_app()` gives.
    """
    pruefe_realmgrenze(app)
    paths = admin_erreichbare_pfade(app)
    if not paths:
        raise AdminRealmMismatchError(
            "The admin door would offer no route at all. A door that lets nothing "
            "through is safe and useless — and it would only show when the "
            "console answers 404."
        )
    return AussenTor(
        AdminDoorMark(app),
        erlaubte_pfade=paths,
        id_factory=getattr(app.state, "id_factory", None),
        log_event="admin_door_rejected",
        log_reason="not_in_admin_realm",
    )


__all__ = ["AdminDoorError", "AdminDoorMark", "admin_app"]
