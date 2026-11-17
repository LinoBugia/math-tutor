"""Startpunkt des Prozesses.

Existiert, damit Host, Port und Log-Level aus **einer** Quelle kommen: den
Settings. Ein `CMD ["uvicorn", "--host", "0.0.0.0", "--port", "8080"]` im
Container hätte dieselben Werte ein zweites Mal festgelegt — und beim nächsten
Ändern wäre eine der beiden Stellen vergessen worden.

## Ein Prozess, ein oder zwei Zugänge (Auftrag 31 §2)

Ohne `TIH_PUBLIC_PORT` läuft alles wie bisher: ein Listener auf `TIH_HOST:TIH_PORT`
mit beiden Realms, erreichbar nur von dieser Maschine.

Mit `TIH_PUBLIC_PORT` kommt ein **zweiter Listener auf derselben gebauten App**
dazu, hinter `AussenTor` — er bietet nur den Agent-Realm an. Der Tunnel zeigt auf
ihn; der Browser bleibt beim inneren.

**Warum zwei Listener und nicht zwei Prozesse.** Ein zweiter Prozess hätte eine
zweite SQLite-Verbindung, einen zweiten Ratengrenzenzähler und einen zweiten
Gleichzeitigkeitszähler — beide sind prozesslokal. Der äußere Weg soll aber
dieselben Grenzen sehen wie der innere, nicht eigene. Ein Prozess, eine App, ein
Zähler.

## Since order 43: one, two or three doors

`TIH_ADMIN_PORT` opens a **third listener on the same built app**, behind the
admin gate (`app/admin/gate.py`) — the way `TIH_PUBLIC_PORT` opens the second.
The same app, the same database, **one** cost cap, **one** rate counter; the
measured reason for a single worker (report 31 §5) stays untouched.

```text
127.0.0.1:8080   client and agent realm   — browser, tools, /health
127.0.0.1:8081   agent realm only         — the tunnel
127.0.0.1:8082   admin realm only         — the console
```

Each door is optional on its own: the console without a tunnel is the normal
case while setting up, the tunnel without a console the case before order 43.

**The one terminal moment that remains:** at start this file *prints* the
address of the console. If the host generated the admin key, the line carries
it — a finished URL someone clicks. It is printed and not logged: the key stands
in no log line (order 43 §3). A configured key is never printed; the line then
names the variable it comes from.

## Since order 54b: one Ctrl-C ends it, in bounded time, and frees every port

> Ein Ctrl-C beendet den Host in begrenzter Zeit vollständig, und danach sind
> alle seine Ports frei. Ein zweites Ctrl-C beendet ihn sofort.
>
> — order 54b, quoted, not translated

Measured before the change (report 54b §1): a second Ctrl-C did nothing, and a
request that waits for a model — a long poll of `get-solution` on the inner
port, an upload in which module A runs — held the process for as long as it
waited. What this file does about it, in the order it happens:

1. **The ports are bound before anything else** (`bind_listeners`), before the
   database is opened. A taken port ends the start with **one line, the last
   one**: which port, which variable, and the `lsof` command that finds the
   process. Until 54b the inner port's `address already in use` stood between
   two tracebacks, after the other two listeners and the lifespan had started.
2. **One path for one, two or three doors.** Without extra ports the host used
   to run through `uvicorn.run()`; it now runs through the same function, so the
   bound, the second signal and the lines below hold for both.
3. **The lifespan is run here, around all listeners** — not by the inner
   listener. The inner listener used to end its lifespan (and close the
   database) as soon as *its* connections were done, while the outer or the
   admin listener could still be cutting off a request whose provider run then
   wrote its `runs` row onto a closed connection. Now the lifespan ends after
   every listener has ended and every cut-off request has finished.
4. **The first signal** (SIGINT or SIGTERM) asks every listener to stop, prints
   one line — the number of open requests and of running solves, never a
   content, and how long at most it waits (`TIH_SHUTDOWN_GRACE_SECONDS`,
   `timeout_graceful_shutdown` of every listener) — and **cancels module B's
   running solves at once**, through module B's own `shutdown()`
   (`shutdown_oracle_module`). Before 54b the inner listener's lifespan did that
   as soon as the inner listener had no connection left; a long poll of
   `get-solution` on the outer port (ElevenLabs' way) then answered `failed`
   within 0.4 s (measured). Point 3 moved the lifespan behind all listeners;
   without this cancel that long poll waited the whole grace period and was cut
   off with a `500` (measured too, before this line existed). Now every long
   poll, on any port, answers `failed` at once — the answer rule Z asks for —,
   and the bound is left to what waits for a model **inside** a request: an
   upload (module A), a reconsult (module C).
5. **The second signal** stops at once: `force_exit` on every listener, as
   uvicorn's own handler does, **and** every open request is cancelled. The
   second half is not decoration: on Python 3.12 `asyncio.Server.wait_closed()`
   waits for every open connection, and uvicorn awaits it even under
   `force_exit` — without the cancel the second Ctrl-C would wait for the bound.
6. **A start that fails ends with one readable line**, the reason the app gave,
   instead of `Task exception was never retrieved … SystemExit(3)`.

A cancelled request's traceback is not printed while the host shuts down
(`_CutOffIsNoCrash`): the terminal already said what is cut off, and a traceback
after Ctrl-C reads like a crash.
"""

from __future__ import annotations

import asyncio
import errno
import logging
import signal
import socket
import sys
import traceback
from collections.abc import Awaitable, Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Final, NoReturn

import uvicorn
from pydantic import ValidationError

from app.admin.gate import admin_app
from app.admin.router import CONSOLE_PATH
from app.aussen import aussen_app
from app.core import shutdown
from app.core.config import ENV_PREFIX, Settings, get_settings
from app.core.logging import get_logger
from app.main import create_app
from app.oracle.composition import shutdown_oracle_module

logger = get_logger("tih.app")

#: The exit code of a start that did not happen — uvicorn's `STARTUP_FAILURE`,
#: so that whoever knew uvicorn's code reads this one the same way.
EXIT_START_FAILED: Final = 3

#: The exit code after a signal stopped a start that was still under way.
EXIT_INTERRUPTED: Final = 130

#: The name module B gives each running solve (`LoesungsModul._starte_oder_finde`,
#: `name=f"oracle-solve:{subexercise_id}"`). Only **counted** here, for the line
#: of the first signal — the id in the name is never printed. Module B is not
#: changed by order 54b; if it renames its tasks, the process test of 54b
#: (`tests/integration/test_clean_shutdown.py`) turns red at the count.
SOLVE_TASK_PREFIX: Final = "oracle-solve:"


@contextmanager
def _keine_eigenen_signale() -> Iterator[None]:
    """Ersetzt `uvicorn.Server.capture_signals` — ein Server fängt hier nichts.

    Gefangen wird eine Ebene höher, für alle Listener gemeinsam
    (`_zwei_zugaenge`). Ein leerer Kontextmanager und kein Weglassen des
    Aufrufs, weil `serve()` ihn benutzt und ein `None` dort ein Fehler wäre.
    """
    yield


def _basiskonfiguration(settings: Settings) -> dict[str, Any]:
    """Was für alle Listener gleich gilt."""
    return {
        "log_level": settings.log_level.lower(),
        # Access-Logs sind aus: sie würden Query-Strings ungefiltert ausgeben.
        # Dieselbe Information schreibt `RequestContextMiddleware` kontrolliert.
        "access_log": False,
        # Order 54b: the bound on waiting for open requests after the first
        # signal — the same for every listener.
        "timeout_graceful_shutdown": settings.shutdown_grace_seconds,
        # The lifespan runs once, in `_zwei_zugaenge`, around all listeners.
        "lifespan": "off",
    }


def console_line(settings: Settings, generated_key: str | None) -> str:
    """The line that says where the console is — printed once at start.

    With a generated key it is the finished URL. With a configured one the key
    is **not** printed: whoever set `TIH_ADMIN_SECRET` has it, and a terminal is
    something people share their screen with.
    """
    address = f"http://{settings.admin_host}:{settings.admin_port}{CONSOLE_PATH}"
    if generated_key is not None:
        return (
            f"Admin console (key generated for this process only): "
            f"{address}?key={generated_key}"
        )
    return f"Admin console: {address}?key=<the value of TIH_ADMIN_SECRET>"


# --- The lines of order 54b -------------------------------------------------------------------


def waiting_line(open_requests: int, running_solves: int, grace_seconds: int) -> str:
    """The one line after the first signal: what is waited for, and how long at most.

    Numbers only. A path, an id or a body of a request would be content, and
    content does not go into a terminal line of this host.
    """
    return (
        f"Shutting down — Ctrl-C again stops at once. Waiting at most {grace_seconds} s "
        f"for {open_requests} open request(s); {running_solves} running solve(s) are "
        f"cancelled now. A cancelled run stands in runs as cancelled:host_shutdown "
        f"and costs a run again when it is next asked for."
    )


def stopping_line(open_requests: int, running_solves: int) -> str:
    """The line after the second signal."""
    return (
        f"Stopping now: {open_requests} open request(s) cut off, "
        f"{running_solves} running solve(s) cancelled."
    )


@dataclass(frozen=True)
class Door:
    """One listener to bind: the variable that names its port, address and port."""

    variable: str
    host: str
    port: int


class PortTakenError(Exception):
    """A port of this host is taken by another process."""

    def __init__(self, door: Door) -> None:
        super().__init__(door.port)
        self.door = door


class PortUnusableError(Exception):
    """A port cannot be listened on for another reason (a privileged port, an address
    this machine does not have)."""

    def __init__(self, door: Door, reason: str) -> None:
        super().__init__(door.port)
        self.door = door
        self.reason = reason


def port_taken_line(door: Door) -> str:
    """**The last line** of a start that found a port taken (order 54b, addendum 4)."""
    return (
        f"Port {door.port} is taken ({door.variable} on {door.host}) — another process "
        f"listens on it, most likely a host that is still running. Find it with: "
        f"lsof -nP -iTCP:{door.port} -sTCP:LISTEN — The host did not start and did not "
        f"open the database."
    )


def start_failed_line(reason: str) -> str:
    return f"The host did not start: {reason}"


def doors_of(settings: Settings) -> list[Door]:
    """The listeners this configuration opens, inner first."""
    doors = [Door(f"{ENV_PREFIX}PORT", settings.host, settings.port)]
    if settings.public_port is not None:
        doors.append(Door(f"{ENV_PREFIX}PUBLIC_PORT", settings.public_host, settings.public_port))
    if settings.admin_port is not None:
        doors.append(Door(f"{ENV_PREFIX}ADMIN_PORT", settings.admin_host, settings.admin_port))
    return doors


def bind_listener(door: Door) -> socket.socket:
    """Binds one listening socket the way uvicorn binds its own
    (`uvicorn.Config.bind_socket`): the family from the address, `SO_REUSEADDR`
    set. `listen()` is left to the event loop, which calls it when it serves.

    The same options as uvicorn's matter: `SO_REUSEADDR` lets a restart bind a
    port whose old connections are still in `TIME_WAIT` — measured in 54b: a
    restart succeeds while an old process is still waiting for a request.
    """
    family = socket.AF_INET6 if ":" in door.host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((door.host, door.port))
    except OSError as failure:
        sock.close()
        if failure.errno == errno.EADDRINUSE:
            raise PortTakenError(door) from failure
        raise PortUnusableError(door, failure.strerror or type(failure).__name__) from failure
    return sock


def bind_listeners(doors: Sequence[Door]) -> list[socket.socket]:
    """All or nothing: a port that cannot be bound closes the ones bound before it."""
    bound: list[socket.socket] = []
    try:
        for door in doors:
            bound.append(bind_listener(door))
    except BaseException:
        for sock in bound:
            sock.close()
        raise
    return bound


def settings_reason(failure: ValidationError) -> str:
    """A refused setting, named by its **variable** — never by its value.

    `str(failure)` is not used: pydantic writes `input_value=` into it, and for a
    model validator that is the whole input, secrets included (the leak measured
    on 2026-09-09, `Settings.check_aeusseren_weg`). `loc` and `msg` carry no value.
    """
    prefix = {"Settings": ENV_PREFIX, "OracleProviderSettings": f"{ENV_PREFIX}ORACLE_"}.get(
        failure.title, ""
    )
    return "; ".join(
        f"{prefix}{'_'.join(str(part) for part in error['loc']).upper()}: {error['msg']}"
        for error in failure.errors()
    )


class StartFailedError(Exception):
    """The app refused to start. Carries the reason it gave."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _reason_of(failure: BaseException) -> str:
    """What the app said. A refusal of this host is an exception of `app/` with a
    message written for the operator (a missing migration, a missing row, a file
    others can read); it is printed as it is. Anything else is a defect, and its
    traceback is printed above the line — the line stays the last one.
    """
    if type(failure).__module__.split(".")[0] == "app":
        return str(failure)
    traceback.print_exception(failure, file=sys.stderr)
    return f"{type(failure).__name__}: {failure}"


def _stop_start(line: str) -> NoReturn:
    print(line, file=sys.stderr, flush=True)
    sys.exit(EXIT_START_FAILED)


def main() -> None:
    try:
        settings = get_settings()
    except ValidationError as failure:
        _stop_start(start_failed_line(settings_reason(failure)))

    # The checks `create_app()` makes about the ports, made **before** binding:
    # with `TIH_ADMIN_PORT` equal to `TIH_PORT` the second bind would fail on the
    # host's own socket, and the line would blame another process.
    port_problems = settings.check_aeusseren_weg() + settings.check_admin_door()
    if port_problems:
        _stop_start(start_failed_line(" ".join(port_problems)))

    doors = doors_of(settings)
    try:
        sockets = bind_listeners(doors)
    except PortTakenError as taken:
        _stop_start(port_taken_line(taken.door))
    except PortUnusableError as unusable:
        _stop_start(
            f"Cannot listen on {unusable.door.host}:{unusable.door.port} "
            f"({unusable.door.variable}): {unusable.reason} — The host did not start and "
            f"did not open the database."
        )

    try:
        asyncio.run(_zwei_zugaenge(settings, list(zip(doors, sockets, strict=True))))
    except StartFailedError as failed:
        _stop_start(start_failed_line(failed.reason))
    except KeyboardInterrupt:
        # A Ctrl-C while the app was still being built — before the handlers of
        # `_zwei_zugaenge` were in place.
        print("Stopped while starting.", file=sys.stderr, flush=True)
        sys.exit(EXIT_INTERRUPTED)
    finally:
        for sock in sockets:
            sock.close()


class _CutOffIsNoCrash(logging.Filter):
    """Drops uvicorn's traceback of a request **the shutdown** cancelled.

    uvicorn logs every cancelled request as `Exception in ASGI application` with
    the full `CancelledError` traceback — after the grace period and after a
    second Ctrl-C alike. What was cut off is already said, in numbers, by the
    lines of this file and by uvicorn's own `Cancel N running task(s)`. Any other
    exception, and any cancellation outside a shutdown, is logged as before.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        cancelled = record.exc_info is not None and isinstance(
            record.exc_info[1], asyncio.CancelledError
        )
        return not (cancelled and shutdown.has_begun())


def _running_solves() -> int:
    return sum(
        1
        for task in asyncio.all_tasks()
        if task.get_name().startswith(SOLVE_TASK_PREFIX) and not task.done()
    )


def _open_request_tasks(servers: Sequence[uvicorn.Server]) -> list[asyncio.Task[Any]]:
    return [task for server in servers for task in server.server_state.tasks if not task.done()]


async def _serve_one(
    server: uvicorn.Server, sock: socket.socket, alle: Sequence[uvicorn.Server]
) -> None:
    """One listener. If it fails, the others are asked to stop as well — a host
    with one door missing is not a host that runs.

    `SystemExit` is uvicorn's way of saying that a start failed. Raised inside a
    task it escapes the event loop and leaves `Task exception was never
    retrieved` behind; here it becomes an ordinary exception with a reason.
    """
    try:
        await server.serve(sockets=[sock])
    except SystemExit as stopped:
        for other in alle:
            other.should_exit = True
        raise StartFailedError(f"a listener stopped with exit code {stopped.code}.") from None
    except BaseException:
        for other in alle:
            other.should_exit = True
        raise


async def _zwei_zugaenge(settings: Settings, doors: Sequence[tuple[Door, socket.socket]]) -> None:
    """Innerer und äußerer Listener auf **einer** App, in einer Event-Loop.

    Die App wird hier gebaut und nicht als Importstring übergeben: Beide
    Listener müssen dasselbe Objekt bedienen. Ein Importstring ließe uvicorn
    zweimal `app.main:app` auswerten — und `__getattr__` in `app/main.py` baut
    dabei jedes Mal eine **neue** App mit einer eigenen Datenbankverbindung.

    Since order 43 the name says less than the function does: it serves the
    inner listener and, each on its own, the outer and the admin one. Since
    order 54b it also serves the host **without** extra ports (one listener). It
    keeps its name because nothing is renamed in passing (`CLAUDE.md`).
    """
    try:
        application = create_app(settings)
    except Exception as failure:
        raise StartFailedError(_reason_of(failure)) from failure

    servers: list[tuple[uvicorn.Server, socket.socket]] = []
    innerer_socket = doors[0][1]

    if settings.public_port is not None:
        aussen = aussen_app(application)
        logger.info(
            "aussenweg %s:%s bietet %s an",
            settings.public_host,
            settings.public_port,
            ", ".join(sorted(aussen.pfade)),
            extra={
                "event": "aussenweg_start",
                "environment": settings.environment,
                # Nur die Zahl und die Schablonen — beides steht ohnehin in jedem
                # Werkzeug, das ElevenLabs konfiguriert. Kein Secret, kein Zweig.
                "routes": len(aussen.pfade),
            },
        )
        servers.append(
            (
                uvicorn.Server(
                    uvicorn.Config(
                        aussen,
                        host=settings.public_host,
                        port=settings.public_port,
                        # **Der Lebenszyklus läuft genau einmal** — seit Auftrag 54b
                        # in `_zwei_zugaenge` um alle Listener herum
                        # (`_basiskonfiguration`, `lifespan="off"`). `AussenTor`
                        # beantwortet die Nachrichten zusätzlich selbst, falls es
                        # jemand anders startet.
                        **_basiskonfiguration(settings),
                    )
                ),
                _socket_of(doors, f"{ENV_PREFIX}PUBLIC_PORT"),
            )
        )

    if settings.admin_port is not None:
        admin = admin_app(application)
        logger.info(
            "admin door %s:%s offers %s routes",
            settings.admin_host,
            settings.admin_port,
            len(admin.pfade),
            extra={
                "event": "admin_door_start",
                "environment": settings.environment,
                # The state, never the key: `configured` or `generated`.
                "reason": application.state.admin_realm_state,
            },
        )
        # Printed, not logged — see the module docstring. `flush` because the
        # line is what someone is waiting for.
        print(console_line(settings, application.state.admin_generated_key), flush=True)
        servers.append(
            (
                uvicorn.Server(
                    uvicorn.Config(
                        admin,
                        host=settings.admin_host,
                        port=settings.admin_port,
                        **_basiskonfiguration(settings),
                    )
                ),
                _socket_of(doors, f"{ENV_PREFIX}ADMIN_PORT"),
            )
        )

    innerer = uvicorn.Server(
        uvicorn.Config(
            application,
            host=settings.host,
            port=settings.port,
            **_basiskonfiguration(settings),
        )
    )
    servers.insert(0, (innerer, innerer_socket))
    # **Ein Signalbehandler für alle.**
    #
    # `uvicorn.Server.serve()` legt sich sonst je Server einen eigenen um den
    # Lauf (`capture_signals`), und der zweite überschreibt den ersten. Ein
    # Ctrl-C beendete dann genau einen Listener; der andere hielte den Prozess
    # offen, bis jemand ein zweites Mal drückt. Für eine Betriebsanleitung, die
    # „mit Ctrl-C beenden" sagt, ist das der Unterschied zwischen einer Anweisung
    # und einer Fehlersuche.
    alle = [server for server, _ in servers]
    for server in alle:
        server.capture_signals = _keine_eigenen_signale  # type: ignore[method-assign]
    # After the `uvicorn.Config`s above: they configure uvicorn's loggers.
    logging.getLogger("uvicorn.error").addFilter(_CutOffIsNoCrash())

    lifespan = application.router.lifespan_context(application)
    try:
        await lifespan.__aenter__()
    except Exception as failure:
        raise StartFailedError(_reason_of(failure)) from failure

    async def cancel_running_solves() -> None:
        cancelled = await shutdown_oracle_module(application)
        logger.info(
            "running solves cancelled at shutdown",
            extra={"event": "shutdown", "error_count": cancelled},
        )

    try:
        await _serve_all(settings, servers, cancel_running_solves)
    finally:
        await lifespan.__aexit__(None, None, None)


async def _serve_all(
    settings: Settings,
    servers: Sequence[tuple[uvicorn.Server, socket.socket]],
    at_first_signal: Callable[[], Awaitable[None]],
) -> None:
    """All listeners, under one pair of signal handlers — and after them the
    requests they cut off, so that their rows land before the lifespan ends."""
    alle = [server for server, _ in servers]
    schleife = asyncio.get_running_loop()
    signals_seen = 0
    begun: list[asyncio.Future[None]] = []

    def beenden() -> None:
        nonlocal signals_seen
        signals_seen += 1
        offen = _open_request_tasks(alle)
        if signals_seen == 1:
            # First: from here on a cancelled run was cancelled by the shutdown.
            shutdown.begin()
            for server in alle:
                server.should_exit = True
            print(
                waiting_line(len(offen), _running_solves(), settings.shutdown_grace_seconds),
                file=sys.stderr,
                flush=True,
            )
            begun.append(asyncio.ensure_future(at_first_signal()))
            return
        if signals_seen == 2:
            print(stopping_line(len(offen), _running_solves()), file=sys.stderr, flush=True)
        for server in alle:
            server.force_exit = True
            server.should_exit = True
        # See the module docstring, point 5: without this `wait_closed()` holds.
        for task in offen:
            task.cancel()

    for zeichen in (signal.SIGINT, signal.SIGTERM):
        schleife.add_signal_handler(zeichen, beenden)
    try:
        await asyncio.gather(
            *(_serve_one(server, sock, alle) for server, sock in servers), _announce(alle)
        )
    finally:
        for zeichen in (signal.SIGINT, signal.SIGTERM):
            schleife.remove_signal_handler(zeichen)

    # uvicorn cancels what outlived the grace period but does not wait for it;
    # after a second signal it cancels nothing (above, we did). A cancelled
    # request ends at its next `await` — and a provider run in it writes its
    # `runs` row there. That must happen before the lifespan closes the database.
    offen = _open_request_tasks(alle)
    for task in offen:
        task.cancel()
    if offen:
        await asyncio.gather(*offen, return_exceptions=True)
    # The cancel of the running solves, started by the first signal — done before
    # the lifespan runs module B's shutdown a second time (which then finds none).
    if begun:
        await asyncio.gather(*begun, return_exceptions=True)


async def _announce(alle: Sequence[uvicorn.Server]) -> None:
    """`Uvicorn running on http://…` once every listener listens — in uvicorn's
    words, which it leaves out itself when it is handed a bound socket (it then
    assumes a Gunicorn worker that said it already).
    """
    while not all(server.started for server in alle):
        if any(server.should_exit for server in alle):
            return
        await asyncio.sleep(0.05)
    for server in alle:
        logging.getLogger("uvicorn.error").info(
            "Uvicorn running on http://%s:%d (Press CTRL+C to quit)",
            server.config.host,
            server.config.port,
        )


def _socket_of(doors: Sequence[tuple[Door, socket.socket]], variable: str) -> socket.socket:
    return next(sock for door, sock in doors if door.variable == variable)


if __name__ == "__main__":
    main()
