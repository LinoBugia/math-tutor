"""The console document — three static files, served as **one** (order 43 §7).

## No build step

`static/console.html`, `static/console.css` and `static/console.js` are what
they look like: files someone can open and read. No npm, no bundler, no
framework, no source outside this directory — the page loads nothing from the
net and works offline. On a server there is no `npm`; a second Vite app would
blur the realm boundary this order sharpens; and an interface with a build step
is one the architect cannot check when accepting it.

## Why one document and not three routes

Every admin route answers 404 without the key — also the ones that would
deliver a stylesheet. A `<link>` or a `<script src>` cannot send a header, so
two more routes would mean the key in two more URLs, or two routes that open
without it and thereby say that there is something here.

So the document route reads the three files and puts the stylesheet and the
script **into** the document. One navigation carries the key in its URL — the
link someone clicks —, and everything the console does afterwards sends it as a
header.

Nothing is templated beyond that: no value, and **never the key**, is written
into the document. The script reads the key from the address it was opened
with.

## The content security policy

`default-src 'none'`, and the two inlined blocks are admitted by a **nonce**
that is fresh per response — not by `'unsafe-inline'`. `connect-src 'self'`
is the one door the script has, and it leads back to this listener.
"""

from __future__ import annotations

import pathlib
import secrets

#: Where the three files lie. From `__file__`, never from the working directory.
STATIC_ROOT = pathlib.Path(__file__).resolve().parent / "static"

DOCUMENT_FILE = "console.html"
STYLE_FILE = "console.css"
SCRIPT_FILE = "console.js"

#: The two lines of the document that are replaced by the file they name.
#: Written the way someone would link the files — so the document says by
#: itself what belongs where.
STYLE_MARK = '<link rel="stylesheet" href="console.css">'
SCRIPT_MARK = '<script src="console.js"></script>'


class ConsoleDocumentError(RuntimeError):
    """The static files do not fit together. Loud, because a console that came up
    without its script would look like a host that has nothing to show.
    """


def new_nonce() -> str:
    return secrets.token_urlsafe(18)


def content_security_policy(nonce: str) -> str:
    return (
        "default-src 'none'; "
        f"script-src 'nonce-{nonce}'; "
        f"style-src 'nonce-{nonce}'; "
        "connect-src 'self'; "
        "img-src 'self' data:; "
        "base-uri 'none'; "
        "form-action 'none'; "
        "frame-ancestors 'none'"
    )


def _read(name: str) -> str:
    try:
        return (STATIC_ROOT / name).read_text(encoding="utf-8")
    except OSError as fehler:
        raise ConsoleDocumentError(f"Console file not readable: {name}") from fehler


def render(nonce: str) -> str:
    """The document with stylesheet and script in place. Read per request: three
    small files, and an edit shows on reload without a restart.
    """
    document = _read(DOCUMENT_FILE)
    style = _read(STYLE_FILE)
    script = _read(SCRIPT_FILE)
    for mark in (STYLE_MARK, SCRIPT_MARK):
        if document.count(mark) != 1:
            raise ConsoleDocumentError(
                f"{DOCUMENT_FILE} must contain exactly one line {mark!r}; "
                f"found {document.count(mark)}."
            )
    # A closing tag inside the file would end the block early and let the rest
    # be read as markup.
    if "</style" in style.lower() or "</script" in script.lower():
        raise ConsoleDocumentError(
            f"{STYLE_FILE} must not contain '</style' and {SCRIPT_FILE} must not "
            f"contain '</script'."
        )
    return document.replace(STYLE_MARK, f'<style nonce="{nonce}">\n{style}</style>').replace(
        SCRIPT_MARK, f'<script nonce="{nonce}">\n{script}</script>'
    )


__all__ = [
    "DOCUMENT_FILE",
    "SCRIPT_FILE",
    "SCRIPT_MARK",
    "STATIC_ROOT",
    "STYLE_FILE",
    "STYLE_MARK",
    "ConsoleDocumentError",
    "content_security_policy",
    "new_nonce",
    "render",
]
