"""Oracle-Modul — drei Fachmodule, zwei Realms, eine Geheimhaltung.

Das Modul beantwortet drei getrennte Fragen, und die Trennung ist der Punkt:

```text
A  Was steht auf diesem Blatt?            Datei              → exercises + subexercises
B  Wie lautet die Loesung dieser Aufgabe? subexercise_md     → solutions
C  Stimmt das, und stimmt die Loesung?    Frage + solution_md → Antwort [+ solutions]
```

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
| `solver/` | **Modul B** — loesen, kennt kein Bild |
| `rueckfrage/` | **Modul C** — antworten, und die Loesung neu schreiben duerfen |
| `composition.py` | modul-eigener Kompositionspunkt |
| `router_client.py` | **Client-Realm** — nie Loesungsinhalt |
| `router_agent.py` | **Agent-Realm** — die einzige Stelle mit Loesungsinhalt |
| `http.py` | gemeinsame Antwortform beider Realms |
| `engine.py` | Welle-A-Port, unveraendert fuer `app/main.py` |

**Was Auftrag 29 hier entfernt hat:** `solve_tasks.py` (Hintergrundlaeufe des
alten Modul B) und `status.py` (Sitzungsstatus samt `solveTarget`).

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

**Quellinhalt ist Material, keine Anweisung.** Blatt, Aufgabentext und
Schuelertext erreichen das Modell ausschliesslich als markierter Userblock; der
Systemprompt kommt byte-genau aus einer `prompts`-Zeile und kennt keinen
Platzhalter.

**Die Rueckfrage veraendert die Loesung nur, wenn sie falsch ist.** Modul C hat
seit Auftrag 30 Schreibrecht (Redesign §6) — und schreibt trotzdem in vier von
fuenf Faellen des Eval-Korpus nichts. Wenn es schreibt, dann **eine** Zeile mit
`origin="reconsult"`, in einer Transaktion mit `sol_counter`; die alte Fassung
bleibt stehen.

**Modul B und Modul C kennen kein Bild.** Kein Import, kein Feld, kein Pfad.
Deshalb ist ein wiederholter Solve billig, und eine zweite Teilaufgabe desselben
Blattes kostet keinen zweiten Vision-Lauf. Von den drei Fachmodulen nimmt nur A
ein Bild entgegen, und dort ist es die hochgeladene Datei selbst.

**Invariante S.** `solution_md` verlaesst den Host ausschliesslich ueber
`router_agent.py`. Der Client-Realm traegt in keinem Zustand Loesungsinhalt.

Dieses Modul kennt keine OCR-Typen und ruft keine OCR-Funktion auf
(`tests/contract/test_module_boundaries.py`).
"""
