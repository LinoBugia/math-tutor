"""Request-Kontext: die Request-ID, ohne sie durch jede Signatur zu reichen.

Ein `ContextVar` statt eines globalen Werts, weil der Host asynchron mehrere
Requests gleichzeitig bearbeitet; ein globaler Wert wuerde zwischen ihnen
wandern und Logzeilen falsch zuordnen.
"""

from __future__ import annotations

from contextvars import ContextVar

#: Header, ueber den ein Aufrufer seine eigene Korrelations-ID mitgeben kann.
REQUEST_ID_HEADER = "x-request-id"

#: Laenge, ab der eine fremde Request-ID als unbrauchbar gilt und ersetzt wird.
MAX_REQUEST_ID_LENGTH = 128

_request_id: ContextVar[str] = ContextVar("request_id", default="")


def set_request_id(value: str) -> None:
    """Binds a request id to the current context — never an empty one.

    Empty is reserved: it is the default of the context variable and therefore
    the one sign that no request is being handled (`current_request_id`). Every
    caller — `RequestContextMiddleware` and the outer gate in `app/aussen.py` —
    passes a checked incoming id or a freshly generated one, so this refusal
    never fires in operation. It turns "empty means no request" from a
    convention into a property of the code (task 38).
    """
    if not value:
        raise ValueError("A request id must not be empty: empty means 'no request'.")
    _request_id.set(value)


def get_request_id() -> str:
    return _request_id.get()


def current_request_id() -> str | None:
    """The id of the request this code runs for — or `None` when there is none.

    **`None` means there was no request**, not that the id got lost. An empty
    value cannot be set (`set_request_id`), so it is only ever the default of a
    context in which no request handler ran: the single-run CLI, an operator
    tool, a test that calls a module directly.

    **A task keeps the id of the request that created it.** `asyncio.create_task`
    copies the current context when the task is created. The background solve of
    module B is created inside the request that finds no running solve, so it
    reports that request's id for as long as it runs — also after that request
    has been answered. A second request that joins the running solve only waits
    on the task and never touches its context. Measured in
    `tests/integration/test_run_traceability.py`, not assumed.

    **A correlation aid, not an identity.** The value can come from an incoming
    `x-request-id` header (`sanitize_request_id` treats it as foreign input): it
    is caller-influenced and not necessarily unique. Use it to find log lines;
    never let a value, an attribution or a decision depend on it.
    """
    return _request_id.get() or None


def sanitize_request_id(raw: str | None) -> str | None:
    """Prueft eine fremde Request-ID, bevor sie in Logs und Antworten landet.

    Eine uebernommene ID ist Fremdeingabe. Ohne Pruefung koennte sie Zeilenumbrueche
    (Log-Injection), Steuerzeichen oder ein Kilobyte Text in jede Logzeile und in
    einen Response-Header tragen. Zugelassen sind darum nur unbedenkliche Zeichen.
    Alles andere fuehrt zu `None` — der Aufrufer erzeugt dann eine eigene ID,
    statt die Anfrage abzulehnen.
    """
    if raw is None:
        return None
    candidate = raw.strip()
    if not candidate or len(candidate) > MAX_REQUEST_ID_LENGTH:
        return None
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.:")
    if not set(candidate) <= allowed:
        return None
    return candidate
