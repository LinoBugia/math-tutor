"""Oracle-Modul — ein Fachmodul, zwei Realms, eine Geheimhaltung.

Im Host beantwortet ein Fachmodul eine Frage; die Loesung kommt von aussen:

```text
A        Was steht auf diesem Blatt?   Datei                    → exercises + subexercises
Agent    Wie lautet die Loesung?       POST /save-solution      → solutions
Ablage   Was gilt?                     GET /get-solution/{id}   → ready | blocked | pending
```

Bis Modul B und C entfernt wurden, loeste Modul B eine Teilaufgabe im Host
(`subexercise_md` → `solutions`), und Modul C beantwortete Rueckfragen und
schrieb bei Bedarf eine neue Fassung. Der Oracle laeuft heute als Subagent auf der
Agentenplattform.

## Aufbau

| Datei | Zweck |
|---|---|
| `models.py` | Basismodell und die wiederverwendeten Feldtypen |
| `model_output.py` | Basis der Modellausgaben, Structured-Output-Schema, `OracleOutputError` |
| `limits.py` | Mengen-, Laengen- und Groessengrenzen |
| `prompts.py` | Kennungen der Promptdateien; die Texte stehen in `prompts` |
| `user_content.py` | die Vertrauensgrenze in ihrer technischen Form |
| `provider.py` | Providerport und sicherer Nichtzustand |
| `provider_runner.py` | Zeitbudget, Wiederholregel, Kostendeckel, Transkript |
| `anthropic_provider.py`, `http_transport.py` | der echte Transport |
| `cost_guard.py` | **der** Kostendeckel: je Nutzer und Zeitfenster |
| `zeitschichten.py` | die Ordnung der Zeitgrenzen, geprueft beim Lesen |
| `aufgabe/` | **Modul A** — Datei lesen, nicht loesen |
| `read_solution.py` | the read path of `get_solution`: the stored solution, nothing run |
| `save_solution.py` | the write path of the oracle sub-agent: `save-solution`, `symbol-classes` |
| `composition.py` | modul-eigener Kompositionspunkt |
| `router_client.py` | **Client-Realm** — nie Loesungsinhalt |
| `router_agent.py` | **Agent-Realm** — die einzige Stelle mit Loesungsinhalt |
| `http.py` | gemeinsame Antwortform beider Realms |
| `engine.py` | Welle-A-Port, unveraendert fuer `app/main.py` |

**Was Auftrag 29 hier entfernt hat:** `solve_tasks.py` (Hintergrundlaeufe des
alten Modul B) und `status.py` (Sitzungsstatus samt `solveTarget`).

**What the cut of modules B and C removed:** `solver/` (module B, solving),
`rueckfrage/` (module C, the follow-up question) and `prepare.py` (the client's
trigger of module B's solve). The oracle runs as a sub-agent on the agent
platform now; the state before the cut is kept at the git tag
`archive/oracle-modules-b-c`.

**Was Auftrag 30 hier entfernt hat — die groesste Loeschung der Kette:**
`service.py` (`OracleService`, ein Anwendungsfall auf 445 Zeilen),
`repository.py`, `manifest.py`, `assembly.py`, `solution.py` und `reconsult.py`.
Dazu ausserhalb dieses Pakets `app/storage/memory.py`, `app/storage/ports.py`
und `app/contracts/session.py`. **Alle waren seit Auftrag 28 ohne Eingang:** Kein
Endpunkt legte mehr eine Oracle-Sitzung oder ein Manifest an, und der letzte
Leser war ein Modul C, das praktisch unerreichbar war. Mit ihnen sind
`CanvasImage` und `LearnerContext` gegangen.

## Fuenf Zusagen

**Keine erfundene Mathematik.** Provider-, Schema- oder Invariantenfehler enden
in einem ausdruecklichen Zustand, nie in einem Teilergebnis. Und eine
Teilaufgabe, die nicht verlaesslich lesbar ist, wird **nicht geloest**: Der
Tutor bekommt die Unklarheit im Wortlaut (`subexercises.ambiguity`).

**Quellinhalt ist Material, keine Anweisung.** Das Blatt erreicht das Modell
ausschliesslich als markierter Userblock; der
Systemprompt kommt byte-genau aus einer `prompts`-Zeile und kennt keinen
Platzhalter. (Until modules B and C were removed, the exercise text and the
learner's text did too; module A, the one model call left, reads the file.)

**Eine neue Fassung ueberschreibt nichts.** Jede Speicherung des Oracle-Subagenten
ist **eine** Zeile in einer Transaktion mit `sol_counter`; die alte Fassung bleibt
stehen. (Bis Modul C entfernt wurde, galt das ebenso fuer seine Fassungen mit
`origin="reconsult"`.)

**Nur Modul A nimmt ein Bild entgegen**, und dort ist es die hochgeladene Datei
selbst. Bis Modul B und C entfernt wurden, kannten beide kein Bild — deshalb war
ein wiederholter Solve billig.

**Invariante S.** `solution_md` verlaesst den Host ausschliesslich ueber
`router_agent.py`. Der Client-Realm traegt in keinem Zustand Loesungsinhalt.

Dieses Modul kennt keine OCR-Typen und ruft keine OCR-Funktion auf
(`tests/contract/test_module_boundaries.py`).
"""
