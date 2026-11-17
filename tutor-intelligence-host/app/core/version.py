"""Version des Hosts.

Eine Konstante statt eines Lesens aus `pyproject.toml` zur Laufzeit: im Container
liegt die Datei nicht zwingend neben dem Code, und ein fehlgeschlagenes Lesen
dürfte den Start nicht gefährden.
"""

HOST_VERSION = "0.1.0"
