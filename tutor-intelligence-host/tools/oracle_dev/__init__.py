"""Lokales Bedienwerkzeug für das Oracle-Modul: **ein Modul, ein Lauf**.

`run-modul` führt genau einen Providerlauf eines Fachmoduls aus und zeigt ihn
vollständig — Zweig, Modell, Promptfassung, gesendete Blöcke, Rohantwort,
montiertes Ergebnis. Vorgabe ist Replay: kein Netz, keine Kosten.

Aufruf:

```text
python -m tools.oracle_dev run-modul --modul a --datei blatt.pdf
python -m tools.oracle_dev run-modul --modul b --eingabe modul-b.json
python -m tools.oracle_dev run-modul --modul c --eingabe modul-c.json
```

**Was hier bis Auftrag 28 stand**, ist mit seinem Gegenstand entfallen: die
Unterbefehle `run` und `chat`, die einen Durchstich über `POST /api/oracle/analyze`
und `POST /api/oracle/reconsult` gegen eine Tutor-Session fuhren. Beide Routen
und die Session gibt es nicht mehr (Redesign §4.1, §9.1).

**Dieser Ordner ist kein Produktcode.** Er liegt bewusst außerhalb von `app/`:
Das Wheel packt nur `packages = ["app"]`, und das Containerimage kopiert nur
`app/`. Ein Werkzeug, das eines Tages echte, kostenpflichtige Aufrufe auslösen
kann, hat in beidem nichts verloren — und im Testordner erst recht nicht, weil
es dort früher oder später jemand in `pytest` zöge.

**Was dieses Werkzeug in seinem heutigen Stand nicht tut und nicht kann:** Es
spricht kein Netz, es kennt keinen API-Schlüssel, es ruft keinen Provider auf
und es hat keinen Live-Transport. Der einzige unterstützte Provider ist der
deterministische `ReplayProvider` aus `providers.py`. Ein Lauf kostet nichts.

**Und ausdrücklich:** Ein grüner Replay-Lauf sagt **nichts** über reale
mathematische Modellqualität aus. Er zeigt, dass Vertrag, Routen, Middleware,
Montage, Sitzungsführung und Fehlerpfade zusammenpassen — mehr nicht.
"""
