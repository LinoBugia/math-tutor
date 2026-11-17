"""Lokale Entwicklungswerkzeuge des Hosts — kein Produktcode.

Nichts unter `tools/` gehört in das Wheel (`packages = ["app"]`) oder in das
Containerimage (das Dockerfile kopiert ausschließlich `app/`). Der Ordner
existiert, damit ein Bedienwerkzeug weder im Produktpaket noch im Testordner
landet; die Begründung steht in `docs/ownership.md`.

Dass hier eine `__init__.py` liegt und `tools` damit ein echtes Paket ist, hat
einen praktischen Grund: `mypy app tools` fände dieselbe Datei sonst unter zwei
Modulnamen und bräche ab, und `pyproject.toml` ist gesperrt, könnte die
Auflösung also nicht konfigurieren.
"""
