"""Strukturiertes Logging — Metadaten, niemals Inhalte.

Was geloggt wird: Route, Methode, Status, Dauer, Request-ID, Fehlercode, Groessen
und Zaehler. Was niemals geloggt wird: Raster-base64, Canvasbilder, Prompts,
Chat- oder Oracle-Inhalte, Schluessel.

Diese Grenze wird nicht nur durch Disziplin gehalten, sondern durch
`SAFE_FIELDS`: der Formatter serialisiert ausschliesslich Felder aus dieser
Allowlist. Ein versehentliches `logger.info(..., extra={"base64": ...})` erscheint
nicht im Log, weil das Feld unbekannt ist und verworfen wird.
"""

from __future__ import annotations

import json
import logging
import sys
from typing import Any

#: Ausschliesslich diese Zusatzfelder erscheinen im Log. Allowlist, keine Blockliste.
SAFE_FIELDS: frozenset[str] = frozenset(
    {
        "request_id",
        "method",
        "path",
        "status",
        "duration_ms",
        "error_code",
        "event",
        "region_count",
        "detection_count",
        "error_count",
        "byte_count",
        "session_id",
        "session_count",
        # Seit Auftrag 29: an welcher Teilaufgabe ein Lauf oder ein Abruf haengt.
        # Eine dienstseitig vergebene, opake Kennung — kein Aufgabentext, kein
        # Loesungsinhalt, nichts, was aus ihr abzuleiten waere.
        "subexercise_id",
        # Since order 49: which symbol of the catalog the console changed. An id
        # of the master data (`plus`, `integral`) — curated by us, never typed
        # by a learner, and no text of a card.
        "symbol_id",
        "engine",
        "environment",
        "reason",
        # Seit Auftrag 27 (Uebergabe aus 25a §12.5): Aus welchem Zweig eine
        # Antwort kaeme — `replay` (offline, $0) oder `anthropic` (bezahlt).
        # Er stand bis hierher im Meldungstext der Startzeile, weil diese Datei
        # gesperrt war; als Feld ist er maschinell auswertbar. Ein Aufzaehlungs-
        # wert, niemals ein Schluessel.
        "oracle_branch",
        # Ob dieser Prozess Transkripte schreibt. Zwei Zustaende, kein Pfad:
        # Der Dateiname der Datenbank gehoert nicht ins Log.
        "transkripte",
        # Since order W1-02: the one line per `POST /save-solution`. The
        # sub-agent's own errors never reach anyone (measured in spike W0-03) — this
        # line is the only record of what the oracle handed back.
        #
        # The id of the sub-conversation that saved: an id the platform assigns,
        # opaque, no text of anybody's.
        "sub_conversation_id",
        # The length of the text that arrived, in characters — the unit of the
        # limit it is cut to. A number, never the text.
        "char_count",
        # What became of the save: `saved`, `repeat`, `curated_kept`, or
        # `not_found` / `failed` for a request that wrote nothing. A code.
        # `rejected` for a body the route refused with `422` — that line counts
        # its findings in `error_count` and names their pydantic error types in
        # `reason`, never a value or a field name (`app/main.py`).
        "outcome",
        # Whether the text was cut to the limit before it was stored. A flag.
        "truncated",
        # The number of the version the outcome is about. A number.
        "version",
        # The symbol classes of the save, counted: handed to the palette, thrown
        # away (unknown, or over the cap), turned away by the latch. Counts only
        # — the class ids stay where module B records them, out of this line.
        "accepted_class_count",
        "dropped_class_count",
        "refused_class_count",
    }
)

#: Standardattribute eines LogRecord. Nur zur Abgrenzung der `extra`-Felder.
_RESERVED = frozenset(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {
    "message",
    "asctime",
    "taskName",
}

#: The two fields **every** line carries once the process knows who it is
#: (order 43 §5): `instance.id` and `instance.label` from the `config` table.
#:
#: They are not `extra` fields and do not pass through `SAFE_FIELDS`: no caller
#: supplies them. The formatter adds them itself, from the one value
#: `bind_instance()` holds — so a line cannot carry a different name than the
#: readiness answer of the same process, and no call site can forget them.
INSTANCE_FIELDS: tuple[str, str] = ("instance_id", "instance_label")

#: `(id, label)` of this process, or `None` before `create_app()` has read it.
#:
#: Process-wide on purpose: an instance **is** a process (`app/core/instance.py`).
#: A line written before the binding carries no instance fields — there is no
#: placeholder, for the same reason there is no default name.
_instance: tuple[str, str] | None = None


def bind_instance(instance_id: str, instance_label: str) -> None:
    """Binds the name that every following log line carries.

    Called once by `app/main.create_app()`, right after the two rows were read.
    Calling it again replaces the value: tests build several apps in one
    process, and the last one built is the one that logs.
    """
    global _instance
    _instance = (instance_id, instance_label)


def unbind_instance() -> None:
    """Forgets the name. For tests that must not inherit it from a neighbour."""
    global _instance
    _instance = None


def bound_instance() -> tuple[str, str] | None:
    """The bound `(id, label)`. For proofs, not for decisions."""
    return _instance


class SafeJsonFormatter(logging.Formatter):
    """Eine JSON-Zeile je Log-Eintrag, gefiltert auf `SAFE_FIELDS`."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if _instance is not None:
            payload.update(zip(INSTANCE_FIELDS, _instance, strict=True))
        for key, value in record.__dict__.items():
            if key in _RESERVED or key not in SAFE_FIELDS:
                continue
            payload[key] = value

        if record.exc_info:
            # Nur der Ausnahmetyp. Der Stacktrace bleibt draussen: er kann Pfade,
            # Variablenwerte und damit Nutzdaten enthalten.
            exc_type = record.exc_info[0]
            payload["exception_type"] = exc_type.__name__ if exc_type else "unknown"

        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


class SafeTextFormatter(logging.Formatter):
    """Menschenlesbare Variante fuer die lokale Entwicklung, gleiche Allowlist."""

    def format(self, record: logging.LogRecord) -> str:
        extras = " ".join(
            f"{key}={value}"
            for key, value in record.__dict__.items()
            if key not in _RESERVED and key in SAFE_FIELDS
        )
        if _instance is not None:
            # Same two fields as the JSON form, in front of the caller's extras.
            # `!r` on the label: it may contain spaces, and a line that is read
            # as `key=value` pairs must stay readable as such.
            name = f"{INSTANCE_FIELDS[0]}={_instance[0]} {INSTANCE_FIELDS[1]}={_instance[1]!r}"
            extras = f"{name} {extras}".rstrip()
        base = f"{record.levelname:<7} {record.name} :: {record.getMessage()}"
        return f"{base} {extras}".rstrip()


def configure_logging(level: str, as_json: bool) -> None:
    """Setzt die Wurzelkonfiguration des Prozesses.

    Bewusst idempotent: mehrfaches Aufrufen (App-Factory in Tests) haengt keine
    zweiten Handler an, sonst erschiene jede Zeile doppelt.
    """
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(SafeJsonFormatter() if as_json else SafeTextFormatter())

    root = logging.getLogger()
    for existing in list(root.handlers):
        root.removeHandler(existing)
    root.addHandler(handler)
    root.setLevel(level)

    # Uvicorns eigene Access-Logs wuerden Query-Strings ungefiltert ausgeben.
    # Unsere Middleware loggt dieselbe Information kontrolliert.
    logging.getLogger("uvicorn.access").handlers = []
    logging.getLogger("uvicorn.access").propagate = False

    # Fremdbibliotheken schreiben ihre Meldung in den *Text*, nicht in `extra` —
    # die Allowlist oben greift dort nicht. `httpx` protokolliert jede Anfrage
    # samt vollstaendiger URL inklusive Query. Sobald Welle B einen Provider
    # aufruft, stuenden dessen URLs und Parameter im Log. Deshalb werden diese
    # Logger von vornherein stummgeschaltet; gemessen an einer echten Testzeile,
    # nicht vermutet (siehe tests/integration/test_logging_boundary.py).
    for fremd in ("httpx", "httpcore", "urllib3"):
        logging.getLogger(fremd).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
