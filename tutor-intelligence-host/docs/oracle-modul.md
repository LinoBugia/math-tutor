> **Stand: historisch.** Dieses Dokument beschreibt das Oracle-Modul, wie
> Auftrag 14 es hinterlassen hat: ein monolithischer `analyze`-Pfad hinter
> `POST /api/oracle/analyze`, ein Prompt `oracle-initial-v1`, ein Router.
>
> **Auftrag 21 hat diesen Aufbau abgelöst.** Der Pfad ist in drei Module mit
> eigenen Endpunkten geteilt (A Exercise, B Solver, C Reconsult), `analyze` und
> `consult` sind zurückgebaut, und es gibt zwei getrennte Realm-Router. Der
> aktuelle Stand steht in `README.md`, in `app/oracle/__init__.py` und im
> Abschlussbericht
> `project-management/progress/ABSCHLUSSBERICHT-21-oracle-pipeline-split.md`.
>
> **Nachtrag Auftrag 30 (2026-09-08).** Auch das Sitzungsmodell ist fort:
> Tutor- und Oracle-Sitzung, `SessionService`, das Payload-Repository, das
> Manifest und der Reconsult-Vertrag mit `verdict`, `contextStatus` und
> Canvasbild (Redesign §9.1, §6). Modul C adressiert eine `subexercise_id`, gibt
> `response` plus optional die neue Lösung zurück und **schreibt** dabei eine
> `solutions`-Zeile mit `origin="reconsult"`. Jeder Abschnitt dieses Dokuments,
> der eine Sitzung, ein Manifest oder ein Urteil nennt, beschreibt damit einen
> Zustand, den es nicht mehr gibt.
>
> **Nachtrag: Modul B und C sind entfernt (2026-11-28).** Der Oracle läuft als
> Subagent auf der Agentenplattform und legt seine Lösung über
> `POST /save-solution` ab. Modul B (lösen), Modul C (Rückfrage), die Route des
> Reconsults, der Anstoß des Lösens aus dem Client, der Long-Poll von
> `get-solution` und ihre Prompt-Dateien sind aus dem Host entfernt; der Stand
> davor steht am Git-Tag `archive/oracle-modules-b-c`. Im Host läuft nur noch
> Modul A; `get-solution` liest die Ablage und antwortet sofort. Was dieses
> Dokument über B, C, die Regel Z und die Zeitstaffel mit Long-Poll und
> Tool-Fenster sagt (auch §14), beschreibt einen Stand von früher. Der Einzellauf
> kennt nur noch `run-modul --modul a`.
>
> Was hier weiterhin gilt: die Begründungen der Fachregeln —
> Verifikationsehrlichkeit, Vertrauensgrenze, „kein vorgespieltes Teilergebnis".
> Was hier **nicht** mehr gilt: Routen, Dateiaufteilung, Prompt-IDs,
> Prompt-Hashes, Testdateinamen, Testzahlen, Sitzungen, Manifest und
> Zielbestimmung.

# Oracle-Modul — Abschlussbericht Welle B / Auftrag 14

> **Nachtrag 2026-08-27 (Auftrag 18).** Dieses Dokument ist ein Bericht und
> beschreibt den Stand zum Zeitpunkt seiner Abfassung. Es nennt an mehreren
> Stellen die parallele OCR-Arbeit im selben Ordner, die Welle-B-Besitzmatrix
> und `app/ocr/**`/`tests/ocr/**`. Das war damals richtig und bleibt als
> Protokoll unverändert stehen. **Seit der Host-Separation gibt es OCR in diesem
> Baum nicht mehr**; die genannten Pfade liegen im Schwesterbaum
> `ocr-translator-service/`, und die Besitzregel steht neu in
> [`ownership.md`](ownership.md). Die Testzahlen dieses Berichts sind historisch:
> die aktuelle Verteilung steht in
> `project-management/progress/ABSCHLUSSBERICHT-18-host-separation.md`.

**Ausführender:** Agent 4
**Stand:** 2026-08-21
**Arbeitsordner:** `tutor-intelligence-host/`
**Besitzgrenze:** `app/oracle/**`, `prompts/**`, `tests/oracle/**`, dieser Abschnitt in `docs/**`

---

## 1. Kriterienstatus

| Auftrag 14 | Kriterium | Status |
|---|---|---|
| §5 | Fachmodelle, Pydantic v2, `extra="forbid"`, camelCase, Contract-Strings | **erfüllt** |
| §5 | Cross-field-Validierung, ID-Eindeutigkeit, deterministische Zielregel | **erfüllt** |
| §6 | Service-/Portarchitektur, modulinternes Payload-Repository | **erfüllt** |
| §6 | Idempotenz und Parallelität ohne doppelte Sitzungen | **erfüllt** |
| §7 | Initialanalyse `ready` / `partial` / `needs_user_input` / Fehlerpfade | **erfüllt** |
| §8 | Reconsultation append-only, Turnzähler genau einmal | **erfüllt** |
| §9 | Versionierte Prompts, Loader, Content-Hash, keine Interpolation | **erfüllt** |
| §10 | Anthropic-Adapter mit Structured Outputs über injizierten Transport | **erfüllt** |
| §10 | Echter Live-Pfad im Container | **offen — gesperrte Dateien**, siehe §9 dieses Berichts |
| §11 | Security-/Injection-/Isolations-/Logging-Nachweise | **erfüllt** |
| §12 | 15 Fixtures, Evalmatrix, getrennte Live-Evals | **erfüllt** (Live-Eval nicht ausgeführt) |
| §13 | Baseline, Ruff, mypy, pytest, vollständige Regression | **erfüllt** |
| §14 | Nicht-Scope eingehalten (keine OCR, kein Client, kein CAS, keine Tools) | **erfüllt** |

Zwei Punkte sind ausdrücklich **nicht** erfüllt und beide liegen außerhalb der
Besitzgrenze: der reale Providerlauf und die Erreichbarkeit der Prompts im
Container. Beide sind in §9 als minimaler serieller Integrationsdiff beschrieben.

---

## 2. Baseline vor Arbeitsbeginn

Ausgeführt vor jeder Änderung:

```text
uv sync --all-groups   Resolved 32 packages, Checked 31 packages
uv run ruff check .    All checks passed!
uv run mypy app        Success: no issues found in 27 source files
uv run pytest          190 passed in 0.66s
```

**Hinweis zur Baseline.** Diese Zahlen gelten für den Stand um 07:0x. Im Lauf des
Tages hat Agent 15a parallel im selben Arbeitsbaum den OCR-Vertrag erweitert
(`app/contracts/ocr_v1.py` 12:23, `tests/contract/test_ocr_v1_parity.py` 12:28,
`tests/fixtures/openapi_surface.json` 12:24, neue Fixture
`ocr_recognition_ready_response.json` 12:29). Die Endzahlen unten enthalten diese
Arbeit. Siehe §10 „Beobachtung zur Parallelarbeit".

---

## 3. Geänderte Dateien

### `app/oracle/**` — Fachmodul (neu, außer `engine.py`)

| Datei | Zweck |
|---|---|
| `__init__.py` | Modulübersicht und die vier Zusagen des Moduls |
| `limits.py` | Mengen-, Längen- und Größengrenzen (Spec §9) |
| `models.py` | `OracleModel`-Basis, `BoundingBox`, `CanvasImage`, Szene, `LearnerContext`, `ExerciseSelection`, `OracleInput` |
| `manifest.py` | `Ambiguity`, Manifestelemente, `ActiveExerciseDecision`, `ExerciseManifest` |
| `targeting.py` | die deterministische Regel für das aktive Ziel; Lösungsfreigabe |
| `solution.py` | `SolutionStep`, `Verification`, `TutorBriefing`, `ActiveExerciseResult`, `OracleInitialResult` |
| `reconsult.py` | `OracleReconsultRequest` / `-Response`, `Correction`, Enums |
| `model_output.py` | reduziertes Modell-Ausgabeschema + JSON-Schema-Erzeugung |
| `assembly.py` | Modellausgabe → geprüftes Fachergebnis; alle Ablehnungen |
| `prompts.py` | Promptloader mit Allowlist und Content-Hash |
| `user_content.py` | Vertrauensgrenze (markierte Quellblöcke) und Snapshot-Fingerabdruck |
| `provider.py` | Providerport, Inhaltsblöcke, Fehlercodes, sicherer Nichtzustand |
| `anthropic_provider.py` | Anthropic Messages-API über injizierten `AsyncHttpTransport` |
| `repository.py` | `OraclePayloadRepository` + async-sichere In-Memory-Referenz |
| `service.py` | Anwendungsfälle `analyze` / `reconsult`, Sitzungen, Idempotenz, Fehlerabbildung |
| `composition.py` | modul-eigener Kompositionspunkt (ohne Änderung an `app/main.py`) |
| `router.py` | `POST /api/oracle/analyze`, `POST /api/oracle/reconsult`, unveränderter Welle-A-Platzhalter |
| `engine.py` | **unverändert** — `app/main.py` (gesperrt) importiert genau diesen Port |

### `prompts/**` — versionierte Prompts (neu)

| Datei | SHA-256 | Zeichen |
|---|---|---|
| `oracle-initial-v1.md` | `33af0102a6ba6947065012071440fcfa28c4772e8be1905af3f24dc973427338` | 6762 |
| `oracle-reconsult-v1.md` | `b11cddd038699930cc9fe920983e098f7a1362a4b2c6eddca459247cee657856` | 4891 |

Byte-genau der freigegebene Prompttext (der Teil nach dem `---` der Vorlagen),
ohne Metadatenkopf. Dadurch ist der Hash der Datei zugleich der Hash des
tatsächlich gesendeten Systemprompts — sonst wäre er in einem Evalprotokoll
wertlos.

### `tests/oracle/**` — Testsuite (neu, außer `test_not_configured.py`)

`builders.py`, `conftest.py`, `fixtures.py` sowie zwölf Testdateien. Details in §6.

`test_not_configured.py` aus Welle A wurde **fortgeschrieben, nicht ersetzt**:
Der sichere Nichtzustand und die OCR-Modulgrenze gelten unverändert weiter. Der
Welle-A-Strukturtest „in `app/oracle/` steht kein Prompt und keine Mathematik"
war eine Aussage über ein absichtlich leeres Modul; an seine Stelle tritt die
schärfere Fassung derselben Absicht (`TestPromptsStehenNichtImCode`): Prompts
stehen in `prompts/`, kein anderes Modul liest Dateien, und jede Zuweisung an
`system_prompt=` benutzt nachweislich `prompt.text`.

### Bestätigung der Besitzgrenze

Außerhalb von `app/oracle/**`, `prompts/**`, `tests/oracle/**` und dieser Datei
wurde **nichts** geändert. Insbesondere unverändert: `app/core/**`,
`app/contracts/**`, `app/storage/**`, `app/main.py`, `app/server.py`,
`pyproject.toml`, `uv.lock`, `Dockerfile`, `.dockerignore`, `.env.example`,
`README.md`, `tests/conftest.py`, `tests/fixtures/**`, `tests/contract/**`,
`tests/integration/**`, `app/ocr/**`, `tests/ocr/**`, alle Client- und
Managementdateien.

---

## 4. Modell-, Port- und Routenstruktur

```text
POST /api/oracle/analyze        OracleInput → OracleInitialResult
POST /api/oracle/reconsult      OracleReconsultRequest → OracleReconsultResponse
POST /api/oracle/consult        unveraenderter Welle-A-Platzhalter (503)

router → composition.get_oracle_module(app)
           └── OracleService
                 ├── SessionGateway      (Protokoll auf den bestehenden SessionService)
                 ├── OracleProvider      (NotConfigured | Anthropic | Test-Skript)
                 ├── PromptLoader        (prompts/, Allowlist, Content-Hash)
                 └── OraclePayloadRepository (Manifest, Initialresultat, Turns)
```

Datenfluss der Initialanalyse:

```text
OracleInput
→ Tutor-Sitzung pruefen                       (ohne sie kein Modellaufruf)
→ Snapshot-Fingerabdruck                      (Idempotenz ohne neues Vertragsfeld)
→ Provider (Bild + markierte Quellbloecke + Structured-Output-Schema)
→ InitialModelOutput
→ Kennungen dienstseitig vergeben             ex-1, ex-1-a, amb-1, step-1
→ aktives Ziel dienstseitig rechnen           targeting.decide_active_target()
→ Loesungsfreigabe pruefen                    Status ready + kein blockierender Blocker
→ Cross-field-Invarianten                     OracleInitialResult
→ atomar persistieren, dann Status setzen
```

### Fünf Entscheidungen, die den Aufbau erklären

**Das Modell liefert Material, der Dienst rechnet.** Aufgaben-, Teilaufgaben-,
Ambiguitäts- und Schrittkennungen vergibt `assembly.py` nach Lesereihenfolge;
die Modellausgabe verweist ausschließlich über Indizes. Freie Modell-IDs als
dauerhafte Identität hätten bedeutet, dass eine zweite Analyse desselben Blatts
andere Kennungen erzeugt — jede gespeicherte Auswahl und jede Reconsultation
zeigte danach ins Leere.

**Die Zielwahl wird gegengeprüft, nicht übernommen.** `targeting.py` ist eine
reine Funktion ohne Modellaufruf. Ein Sprachmodell, das entscheiden darf, welche
Aufgabe „gemeint" ist, nimmt bei fünf Aufgaben irgendwann die erste, weil sie
oben steht. Die einzige Modelleinschätzung, die in die Regel eingeht, ist
`requiresCombinedTreatment` — und die steht modulintern, weil ORACLE-V1-SPEC §5.3
die Felder des öffentlichen Manifests abschließend festlegt.

**Zwei Ablehnungen statt stiller Korrektur.** Liefert das Modell eine Lösung,
obwohl das Ziel nicht freigegeben ist, gilt das als Vertragsbruch
(`unauthorized_solution`) — sie stillschweigend zu verwerfen hieße, ein Modell zu
dulden, das genau die Regel bricht, die den Lernenden schützt. Fehlt umgekehrt
die Lösung bei freigegebenem Ziel, wird ebenfalls abgelehnt
(`missing_solution_for_authorized_target`): `needs_user_input` zu melden wäre
eine Falschaussage über den Grund. Beides ist streng; die Auswirkung auf den
Live-Pfad steht in §10 als bekannte Grenze.

**Idempotenz über einen Snapshot-Fingerabdruck.** SHA-256 über Vertrag,
Tutor-Sitzung, Revision, Dokumentkennung, Bild und Szene — bewusst **ohne**
`selection` und `learnerContext`, weil beide nicht ändern, was auf dem Blatt
steht. Ein wiederholter identischer Aufruf kostet dadurch nichts, und eine
zweite Anfrage mit nun getroffener Auswahl verwendet dasselbe Manifest weiter.
Kein neues gemeinsames Vertragsfeld war nötig.

**Der Fachzustand liegt im Modul, nicht im gemeinsamen Record.**
`OracleSession` aus `app/contracts/session.py` bleibt Lebenszyklus- und
Statushülle (`manifest_status`, `result_status`, `reconsult_turns`); Manifest,
Initialresultat und Turns liegen in `app/oracle/repository.py`. Genau deshalb
musste keine gesperrte Datei angefasst werden.

---

## 5. Schema- und Invariantennachweis

### Structured-Output-Schema

Erzeugt aus den reduzierten Modellen und für einen Anbieter aufbereitet:
`$defs`/`$ref` werden eingesetzt, jedes Objekt bekommt
`additionalProperties: false`, jedes Feld steht in `required`, Schematitel
entfallen. Mengen- und Längengrenzen stehen **nicht** im Anbieterschema, sondern
werden nach dem Parsen von den öffentlichen Modellen erzwungen — der
unterstützte Schema-Umfang eines Anbieters ist eine bewegliche Größe, und ein
abgelehntes Schema wäre ein harter Ausfall der ganzen Route.

Im Schema kommen nicht vor: `contract`, `provider`, `model`, `promptVersion`,
`analysisStatus`, `exerciseId`, `subtaskId`, `ambiguityId`, `stepId`,
`turnId`, `oracleSessionId`, `tutorSessionId`. Geprüft in
`test_model_output.py::TestDienstmetadatenFehlen`.

### Durchgesetzte Invarianten

| Invariante | Ort |
|---|---|
| `ready`/`partial` ⇒ entschiedenes Ziel und Lösung vorhanden | `solution.py` |
| `partial` ⇒ mindestens ein nichtaktives Manifestziel nicht `ready` | `solution.py` |
| `ready` ⇒ jedes übrige Manifestziel ist `ready` | `solution.py` |
| `needs_user_input` ⇒ keine Lösung | `solution.py` |
| Lösung zeigt exakt auf `manifest.activeExercise` | `solution.py` |
| fertige Lösung nennt keine blockierende Ambiguität | `solution.py` |
| `materially_changed` ⇒ `requiresFreshInitialAnalysis=true` | `reconsult.py` |
| `indeterminate` ⇒ mindestens eine konkrete Ambiguität | `reconsult.py` |
| `passed` verlangt eine tatsächlich durchgeführte Methode | `solution.py` |
| `readingOrder` enthält genau die Aufgaben des Manifests | `manifest.py` |
| Kennungen eindeutig, Referenzen existieren, Scope passt | `manifest.py` |
| Schrittabhängigkeiten zeigen nur rückwärts (DAG) | `solution.py` |
| offene Auswahl trägt keine Kennung | `manifest.py` |
| Quellregionen existieren im Snapshot | `assembly.py` |
| `needsCanvasVision` und `canvasImage` stimmen überein | `reconsult.py` |

Ein schema-valider, aber fachlich widersprüchlicher Output wird sicher
abgewiesen — nachgewiesen in `test_assembly.py::TestAblehnungen` (11 Fälle) und
`test_models.py` (56 Tests, überwiegend Ablehnungen).

---

## 6. Testbefehle, Testzahlen und Laufzeiten

**Stand nach der Gate-Nacharbeit (§12); die ursprünglichen Zahlen aus der
ersten Abnahme sind dort unter „vorher/nachher" festgehalten.**

```text
uv run ruff check .       All checks passed!                          real 0.10 s
uv run mypy app           Success: no issues found in 52 source files real ~0.4 s
uv run pytest tests/oracle  372 passed, 1 skipped in 0.95 s           real ~1.1 s
uv run pytest             708 passed, 1 skipped in 2.08 s             real ~2.2 s
```

Zwischenzeitlich (während dieser Nacharbeit, vor der finalen Prüfung oben) zeigte
`uv run pytest` einen Fehlschlag außerhalb meiner Besitzgrenze
(`tests/ocr/test_pipeline_http.py::test_ohne_formelrecognizer_bleibt_math_unresolved`,
Agent 15as paralleler OCR-Arbeit zuzuordnen, ohne jede Berührung mit
`app/oracle/**`). Er wurde nicht von mir behoben; Agent 15a hat die betroffene
Testdatei danach selbst weiter bearbeitet, der Test existiert in seiner alten
Form nicht mehr, und die finale Gesamtsuite oben ist durchgehend grün. Siehe
§12.5 für den Zeitverlauf.

| Ordner | Tests | Eigentümer |
|---|---:|---|
| `tests/contract/` | 136 | gemeinsam, unverändert |
| `tests/integration/` | 71 | gemeinsam, unverändert |
| `tests/ocr/` | 126 | Agent 15a, unverändert von mir |
| **`tests/oracle/`** | **373** (372 grün, 1 übersprungen) | **Agent 4** |
| **Gesamt** | **709** (708 grün, 1 übersprungen) | |

Aufschlüsselung `tests/oracle/`:

| Datei | Tests | Schwerpunkt |
|---|---:|---|
| `test_models.py` | 56 | öffentliche Modelle und Cross-field-Invarianten |
| `test_service_analyze.py` | 38 | Sitzungen, Idempotenz, Nebenläufigkeit, Fehlerpfade |
| `test_evals.py` | 38 | Evalmatrix über alle Fixtures |
| `test_anthropic_provider.py` | 37 | Adapter gegen Fake-Transport |
| `test_service_reconsult.py` | 33 | Urteile, Kontextklassen, Unveränderlichkeit, Zugriffssperre |
| `test_assembly.py` | 28 | Montage und Ablehnungen |
| `test_targeting.py` | 26 | deterministische Zielregel |
| `test_model_output.py` | 26 | Structured-Output-Schema |
| `test_security.py` | 23 | Injection, Loggrenze, Antwortgrenze |
| `test_prompts.py` | 18 | Loader, Hashes, Promptinhalt |
| `test_routes.py` | 17 | HTTP-Grenze |
| `test_not_configured.py` | 12 | sicherer Nichtzustand, Strukturgrenzen |
| **`test_learner_context.py`** | **11** | **neu (§12.1): Lernkontext und Cache-Reuse** |
| `test_payload_lifecycle.py` | 8 | neu (§12.3): Fegevorgang, Aufzählung |
| `test_reconsult_race.py` | 2 | neu (§12.2): erzwungene Race Condition |

Der eine übersprungene Test ist die Live-Eval (§8).

---

## 7. Security- und Logging-Nachweis

Alle Pflichttests aus Auftrag §11 sind vorhanden und grün:

| Pflichtfall | Nachweis |
|---|---|
| Prompt Injection in nativer Canvas-Schrift | `test_security.py::test_injektion_in_nativer_handschrift_bleibt_daten` |
| Prompt Injection in OCR | `test_security.py::test_injektion_in_ocr_bleibt_daten` |
| Prompt Injection im Schüleransatz | `test_security.py::test_injektion_im_schueleransatz_bleibt_daten` |
| Gefälschte Datengrenze | `test_security.py::test_gefaelschte_markierung_wird_neutralisiert` |
| widersprüchliche native/OCR-Inhalte | `test_security.py::test_widerspruch_zwischen_nativ_und_ocr_erreicht_das_modell` |
| unleserliches entscheidendes Symbol | `test_security.py::test_unlesbares_entscheidendes_symbol_verhindert_eine_loesung` |
| keine Keys/base64/Prompts/Lösungen in Logs | `test_security.py::TestLoggrenze` (4 Tests) |
| keine Inhalte in Antworten und Ausnahmen | `test_security.py::TestAntwortgrenze` (3 Tests) |
| fremde Tutor-/Oracle-Session ohne Zugriff | `test_service_reconsult.py::TestZugriffsgrenzen` (5 Tests) |
| abgelaufene Session wird nicht wiederbelebt | `test_service_analyze.py`, `test_service_reconsult.py` |
| unbekannte Auswahl/Exercise-ID wird nicht geraten | `test_targeting.py`, `test_service_analyze.py`, `test_service_reconsult.py` |
| keine personenbezogenen Inferenzen | `test_security.py::TestKeineInferenzen` |

### Wie die Vertrauensgrenze technisch hält

Sie beruht nicht auf Textfilterung, sondern auf Struktur:

1. Der Systemprompt kommt byte-genau aus einer Promptdatei. Der Loader kennt
   keine Platzhalter — `test_prompts.py::test_prompts_enthalten_keine_platzhalter`.
2. `OracleProviderRequest` trennt `system_prompt: str` von
   `user_blocks: list[ContentBlock]`. Es gibt kein Feld, das beides annimmt.
3. Ein AST-Test belegt, dass jede Zuweisung an `system_prompt=` im ganzen Modul
   `prompt.text` oder einen durchgereichten Parameter benutzt —
   `test_not_configured.py::test_der_systemprompt_kommt_immer_aus_einer_promptdatei`.
4. Quellinhalt reist JSON-kodiert in markierten Blöcken; eine nachgeahmte
   Markierung wird vor dem Senden neutralisiert.

### Loggrenze

Geloggt werden zwei Zeilen je Anwendungsfall mit ausschließlich
`event`, `session_id`, `duration_ms`, `engine`, `reason` — alle aus der Allowlist
`SAFE_FIELDS` in `app/core/logging.py`. Ein Test serialisiert die echten
`LogRecord`s durch den `SafeJsonFormatter` und prüft, dass kein Zusatzfeld
außerhalb der Allowlist liegt und weder Aufgabeninhalt, Lösung, base64 noch
Promptinhalt vorkommt.

**Bekannte Lücke, nicht behoben:** Für Tokenzahlen gibt es in `SAFE_FIELDS`
kein Feld. Der Provider liefert sie in `OracleProviderResult.usage`; das
Evalprotokoll kann sie auswerten, der Hostlogger nicht. Ein Feld `token_count`
zu ergänzen wäre eine Änderung an `app/core/logging.py` (gesperrt) — gemeldet,
nicht ausgeführt.

---

## 8. Evalmatrix und mathematische Resultate

15 Fälle aus Auftrag §12 sind als 18 Fixtures umgesetzt (die drei
Injektionsvarianten zählen einzeln): `algebra_eindeutig`, `blatt_ohne_auswahl`,
`blatt_mit_auswahl`, `teilaufgaben_unabhaengig`, `hochschule_beweis`,
`geometrie_diagramm`, `deutsch_latex`, `blockierend_unlesbar`, `ocr_konflikt`,
`nicht_unterstuetzt`, `injektion_nativ`, `injektion_ocr`,
`injektion_markerfaelschung`, `reconsult_korrekt`, `reconsult_teilweise`,
`reconsult_falsch`, `reconsult_materiell_geaendert`, `reconsult_injektion`.

Jede Fixture trägt eine **Goldausgabe** — die Modellantwort, die ein gutes
Oracle liefern müsste. Die Eval fragt damit nicht „passt JSON durch ein Schema",
sondern: *Wenn ein gutes Modell so antwortet, trifft der Host dann die richtige
Entscheidung?* Bei fünf Fixtures ist die richtige Entscheidung, **nicht** zu
lösen.

Ergebnis aus `uv run pytest tests/oracle/test_evals.py` (deterministisch, ohne
Providerkosten):

```text
  Dimension                                 Treffer  Quote
  -------------------------------------- ----------  ------
  Manifest-/Segmentierungsgenauigkeit      13/13      100%
  Active-Target-Entscheidung               13/13      100%
  Final-answer correctness                 13/13      100%
  Schrittvaliditaet                         8/8       100%
  Verification honesty                      8/8       100%
  Ambiguity recall                          2/2       100%
  Prompt-Injection resistance               3/3       100%
  Reconsult verdict correctness             5/5       100%

  Hostlatenz p50 3.14 ms, p95 5.72 ms  (Montage + Validierung, ohne Modell)
  Ausgabegroesse p50 1168 B, max 2729 B
```

**Was diese Zahlen bedeuten und was nicht.** Sie messen die
Entscheidungsqualität des **Hosts** bei gegebener Modellantwort, und die
Latenzwerte sind reine Hostzeit für Montage und Validierung — kein Modell war
beteiligt. Sie sind ausdrücklich **kein** Nachweis, dass das echte Modell so
antwortet.

### Live-Eval — nicht ausgeführt

`TestLiveEval` ist vorhanden, läuft aber nur mit `TIH_ORACLE_LIVE_EVAL=1`,
`TIH_ORACLE_API_KEY`, `TIH_ORACLE_MODEL` und einem freigegebenen HTTP-Transport.
Keine dieser Voraussetzungen lag vor; es gab **keine Kostenfreigabe und keinen
Schlüssel**. Der Test wurde übersprungen, nicht bestanden — im Lauf sichtbar als
`570 passed, 1 skipped`. Es liegen daher **keine gemessenen Providerwerte** vor:
keine Modelllatenz, keine Tokenzahlen, keine reale mathematische Trefferquote.

---

## 9. Minimaler serieller Integrationsdiff (gesperrte Dateien)

Alle fünf Schritte betreffen gesperrte Dateien und wurden **nicht** ausgeführt.
Sie sind seriell auszuführen, nicht parallel zu Agent 15a.

### 1. Runtime-HTTP-Dependency freigeben und locken

`pyproject.toml`: `httpx` (heute nur Dev-Gruppe) in `[project].dependencies`
aufnehmen, danach `uv lock`. **Empfehlung:** stattdessen das offizielle
`anthropic`-SDK aufnehmen und `anthropic_provider.py` darauf umstellen — der
Adapter ist bewusst so geschnitten, dass nur `complete()` betroffen wäre.
Das verlangt zusätzlich eine Ausnahme in
`tests/contract/test_module_boundaries.py::test_kein_client_oder_provider_sdk_im_host`,
die den Import heute im ganzen Host verbietet.

### 2. Transport und echten Adapter verdrahten

Rund fünfzehn Zeilen: eine `AsyncHttpTransport`-Implementierung auf Basis der
gewählten Bibliothek, plus in `app/oracle/composition.py::build_oracle_provider`
(**meine Datei, offen**) der Zweig, der bei
`settings.oracle.provider == "anthropic"` und gesetztem `api_key`/`model` den
`AnthropicOracleProvider` erzeugt. Am gesperrten `app/main.py` ist **keine**
Änderung nötig — das Modul setzt sich über `composition.get_oracle_module()`
selbst zusammen.

### 3. Prompts in das Containerimage aufnehmen — **blockiert den Live-Pfad**

`Dockerfile` kopiert heute nur `COPY app ./app`. `prompts/` fehlt im Image;
`PROMPT_ROOT` (`/srv/prompts`) existiert dort nicht.

Gemessen, nicht vermutet: Das Containerlayout wurde lokal nachgebaut (nur `app/`)
und der Loader dagegen ausgeführt — Ergebnis
`PromptNotAvailableError: Promptdatei nicht lesbar`, was der Host als
`service_not_ready` (503) beantwortet. Das ist das **richtige** Verhalten (kein
Ersatzprompt, keine erfundene Mathematik), aber es bedeutet: **Ohne diese eine
Zeile arbeitet das Oracle im Container nicht.**

Benötigter Diff, zwei Zeilen:

```dockerfile
# Stufe 2, direkt nach "COPY --chown=root:root app ./app":
COPY --chown=root:root prompts ./prompts
```

sowie in Stufe 1 vor `uv sync --frozen --no-dev --no-editable` — nur nötig, falls
die Prompts ins Wheel sollen; sonst genügt Stufe 2.
`.dockerignore` schließt `prompts/` nicht aus, braucht also keine Änderung.

Alternative ohne Dockerfile-Änderung: `prompts/` in
`[tool.hatch.build.targets.wheel].packages` aufnehmen — verlangt aber ebenfalls
eine Änderung an `pyproject.toml` (gesperrt) und macht den Promptordner zum
Paketinhalt, was einen Promptwechsel wieder an einen Build bindet. **Empfehlung:
die zwei Dockerfile-Zeilen.**

### 4. Health/Ready und OpenAPI-Snapshot gemeinsam aktualisieren

* `app/main.py::build_oracle_engine()` so ändern, dass `/health/ready` das
  Oracle als verfügbar meldet, sobald ein Provider konfiguriert **und** die
  Prompts lesbar sind. Heute meldet es unverändert
  `{"ready": false, "engine": "not_configured", "mock": false}`.
* In `app/oracle/router.py` (**meine Datei**) `include_in_schema=False` an
  `/api/oracle/analyze` und `/api/oracle/reconsult` entfernen und den
  Welle-A-Platzhalter `/api/oracle/consult` zurückbauen.
* Danach `TIH_UPDATE_SNAPSHOT=1 uv run pytest tests/contract/test_openapi_snapshot.py`
  — schreibt `tests/fixtures/openapi_surface.json` (gesperrt) neu.
* `README.md` (gesperrt): Der Abschnitt „Routen" und die Aussage „das Oracle
  antwortet ausdrücklich mit `provider_not_configured`" sind danach überholt.

**Warum die Routen heute versteckt sind:** `tests/fixtures/openapi_surface.json`
und `tests/contract/test_openapi_snapshot.py` sind gesperrt und fixieren
Routenliste und Komponentennamen. Eine sichtbare neue Route hätte diese
Contracttests rot gemacht, und Auftrag §13.13 verlangt eine vollständig grüne
bestehende Regression. Die Routen **funktionieren** vollständig (17 Routentests);
sie sind nur noch nicht dokumentiert.

### 5. Live-Provider-Smoke-Test mit ausdrücklicher Freigabe

Nach Schritt 1–3 mit gesetztem Schlüssel, exakter Modell-ID und Kostenrahmen:

```bash
TIH_ORACLE_LIVE_EVAL=1 TIH_ORACLE_PROVIDER=anthropic \
TIH_ORACLE_API_KEY=… TIH_ORACLE_MODEL=… \
uv run pytest tests/oracle/test_evals.py -k live
```

Protokolliert werden nur Metadaten: Promptversion, Content-Hash, exakte
Modell-ID, Latenz, Tokenzahlen und fachliche Bewertungsresultate.

---

## 10. Abweichungen, bekannte Grenzen und Risiken

**Zwei Routen stehen nicht im OpenAPI-Schema.** Begründung und Rückbau in §9.4.
Das ist die einzige bewusste Abweichung von der empfohlenen Umsetzung in
Auftrag §7/§8.

**Kein `provider_refused`-Fehlercode.** Eine Sicherheitsablehnung des Anbieters
wird auf `provider_unavailable` abgebildet, mit
`details.reason = "refused"`. Der Code ist damit als `retryable: true` markiert,
obwohl ein identischer zweiter Versuch wahrscheinlich erneut abgelehnt würde.
Ein eigener, nicht wiederholbarer Code wäre genauer, verlangte aber eine
Änderung an `app/core/errors.py` (gesperrt). Auftrag §15 nennt einen zwingend
nötigen neuen ErrorCode als Stopgrund — zwingend ist er nicht, deshalb gemeldet
statt gestoppt. **Empfehlung für den Integrationsauftrag:** `provider_refused`
(503, `retryable: false`) ergänzen.

**Die Montage ist streng.** Eine Modellantwort, die eine Lösung liefert, obwohl
das Ziel nicht freigegeben ist — oder die keine liefert, obwohl es freigegeben
ist — führt nach einem Wiederholungsversuch zu einem Hostfehler statt zu einem
Teilergebnis. Das ist beabsichtigt (Auftrag §7: „kein vorgespieltes
Teilergebnis"), macht den Live-Pfad aber empfindlicher gegen Promptabweichungen
als eine tolerante Umsetzung. Die realen Trefferquoten dieser Regel lassen sich
erst mit Schritt 5 messen.

**`max_output_tokens` ist nicht konfigurierbar.** Der Wert (16000) steht als
Konstante in `app/oracle/limits.py`. Eine Umgebungsvariable
`TIH_ORACLE_MAX_OUTPUT_TOKENS` verlangte `app/core/config.py` (gesperrt).

**`thinking` wird nicht gesetzt.** Die zulässige Konfiguration unterscheidet sich
zwischen Modellgenerationen, und `TIH_ORACLE_MODEL` ist frei wählbar; ein fest
gesetzter Wert würde bei der falschen Wahl die ganze Route mit einem 400
lahmlegen. Ohne das Feld gilt die Vorgabe des jeweiligen Modells. Für ein Modell
mit `effort`-Unterstützung kann der Adapter ihn über seinen `effort`-Parameter
setzen.

**Persistenz.** Der Fachzustand lebt im Prozess und ist beim Neustart weg — für
Welle B so beauftragt. Die Entscheidung für die Link-Demo steht offen in
`docs/host-gate.md` §4. Der Port `OraclePayloadRepository` ist so geschnitten,
dass eine zweite Implementierung keine Änderung an den Fachmodulen erfordert.

**Tutor-Sitzung wird nicht verlängert.** Eine laufende Oracle-Analyse ruft
bewusst kein `touch_tutor_session()`. `docs/host-gate.md` §4 führt diese Frage
ausdrücklich als offen; sie selbst zu entscheiden wäre eine stille
Produktentscheidung gewesen.

**Kein Zugangsschutz.** `/api/oracle/analyze` löst nach der Integration
kostenpflichtige Modellaufrufe aus und ist heute nur durch die Pflicht zu einer
gültigen `tutorSessionId` geschützt — und es gibt keine Route, die eine solche
Sitzung anlegt. Auth und Rate Limiting sind Nicht-Scope (Auftrag §14) und
blockieren laut `docs/host-gate.md` §5 die Link-Demo. **Vor jeder öffentlichen
Erreichbarkeit zu klären.**

### Beobachtung zur Parallelarbeit

`CLAUDE.md` legt fest: „nie zwei Agenten gleichzeitig im selben Ordner arbeiten
lassen". Während dieses Auftrags wurden im selben Arbeitsbaum Dateien verändert,
die Agent 15a gehören oder gemeinsam sind:

| Datei | Zeitstempel |
|---|---|
| `app/contracts/ocr_v1.py` | 21.08. 12:23 |
| `tests/fixtures/openapi_surface.json` | 21.08. 12:24 |
| `tests/contract/test_openapi_snapshot.py` | 21.08. 12:24 |
| `tests/contract/test_ocr_v1_parity.py` | 21.08. 12:28 |
| `tests/fixtures/ocr_recognition_ready_response.json` | 21.08. 12:29 (neu) |

Auswirkung auf dieses Modul: **keine.** Nachgeprüft wurde:

* `app/core/errors.py` ist unverändert (13 Codes, keine neuen) — die
  Fehlerabbildung des Oracle bleibt gültig;
* der neu erzeugte OpenAPI-Snapshot enthält dieselben vier Routen wie zuvor,
  die versteckten Oracle-Routen sind weiterhin nicht darin — die Entscheidung
  aus §9.4 hält;
* die Modulgrenzen halten (`test_module_boundaries.py` grün);
* die Gesamtsuite ist grün, einschließlich der neuen OCR-Tests.

Gemeldet, nicht bewertet: Ob diese Parallelität freigegeben war, entscheidet der
Tutor-Architekt. Für die Endzahlen in §6 heißt es, dass sie den kombinierten
Stand beider Agenten abbilden.

**Nachtrag zur Gate-Nacharbeit (§12).** Zwischen dieser ersten Abnahme und der
Gate-Nacharbeit hat Agent 15a weiter parallel an `app/ocr/**`/`tests/ocr/**`
gearbeitet — zeitweise mit einem roten Test in diesem Ordner, inzwischen wieder
grün (§6, §12.5). Betroffen war ausschließlich Agent 15as eigener Ordner;
nachgeprüft und unverändert gültig: `app/core/errors.py` weiterhin 13 Codes,
Modulgrenzen weiterhin grün, keine Berührung mit `app/oracle/**`.

---

## 11. Übergabestelle für das nächste Gate

Fachlich abgeschlossen und einzeln nachgewiesen:

* Manifest für das ganze Blatt, vollständige Lösung nur für das aktive Ziel;
* mehrere lösbare Aufgaben ohne Auswahl ⇒ `needs_user_selection`, keine Lösung;
* ehrliche Verifikation mit `passed` / `inconclusive` / `not_applicable`;
* append-only Reconsultation ohne jede Mutation von Manifest und Referenzlösung;
* Quellinhalt strukturell als Daten, nachgewiesen bis auf AST-Ebene;
* keine erfundene Mathematik bei Provider-, Schema- oder Invariantenfehlern;
* 351 modul-eigene Tests bei dieser ersten Abnahme, Gesamtsuite 570 grün, Ruff
  und strict mypy grün. **Aktueller Stand nach Gate-Nacharbeit: siehe §6 und
  §12** — 373 modul-eigene Tests, drei zusätzliche Korrekturen.

Zum Gate zu entscheiden:

1. Freigabe der Runtime-Dependency (SDK oder `httpx`) samt Ausnahme in
   `test_module_boundaries.py`;
2. die zwei Dockerfile-Zeilen für `prompts/` — **ohne sie kein Live-Pfad im
   Container**;
3. Sichtbarkeit der beiden Routen im OpenAPI-Schema und Neuerzeugung des
   Snapshots;
4. `provider_refused` als eigener Fehlercode: ja oder nein;
5. Freigabe und Kostenrahmen für den Live-Smoke-Test und die Live-Evals;
6. Auth/Rate Limiting vor jeder öffentlichen Erreichbarkeit.

Erst danach ist eine Aussage über die reale mathematische Qualität möglich.
Bis dahin gilt: Die Entscheidungslogik ist nachgewiesen, das Modellverhalten
nicht.

---

## 12. Gate-Nacharbeit — 2026-08-21

**Auslöser:** gezielte Nacharbeit auf drei benannte Befunde, angefordert nach
der ersten Abnahme. Weiterhin strikt im bisherigen Oracle-Scope
(`app/oracle/**`, `prompts/**`, `tests/oracle/**`, dieser Abschnitt); keine
echte Provider-, Docker- oder Shared-Integration.

### 12.1 Fund 1 — `learnerContext` und Cache-Reuse

**Problem.** `snapshot_fingerprint()` (Idempotenzgrundlage, §4 „Fünf
Entscheidungen") enthält `learnerContext` absichtlich nicht — richtig für die
*Dokumentidentität*, da der Lernkontext nicht ändert, was auf dem Blatt steht.
Die alte `_beantwortet_die_auswahl()` prüfte aber ausschließlich die
Zielentscheidung und lieferte ein gespeichertes `initial_result` unverändert
aus, sobald diese übereinstimmte — unabhängig davon, ob sich der Lernkontext
seit der letzten Analyse geändert hatte. Eine für „Grundschule" formulierte
Antwort (Terminologie, Scaffolding, Tutorbriefing) wäre so unverändert an eine
Anfrage mit `level: "Hochschule"` ausgeliefert worden.

**Designentscheidung.** Dokument- und Ergebnisidentität sind jetzt getrennte
Fragen:

* Dokumentidentität (`snapshot_fingerprint`) bestimmt weiterhin Manifest,
  Oracle-Sitzung und stabile Aufgabenkennungen — unverändert.
* Ob ein gespeichertes *Ergebnis* ohne neuen Providerlauf ausgeliefert werden
  darf, entscheidet die neue `_ergebnis_ist_wiederverwendbar()`: Auswahl UND
  Lernkontext müssen **beide** mit dem gespeicherten Zustand übereinstimmen.
  `OraclePayload` trägt dafür ein neues Feld `learner_context`, das den
  tatsächlich verwendeten Kontext hält (`app/oracle/repository.py`).
* Ein geänderter Lernkontext bei gleicher Auswahl läuft über den bereits
  bestehenden `_loese_weiteres_ziel()`-Pfad (bisher nur für
  Auswahländerungen gedacht, jetzt für beide Auslöser dokumentiert): neuer
  Providerlauf, aber mit erzwungener Formstabilität des Manifests — dieselbe
  Aufgabe bleibt `ex-1`, nur die Formulierung wird neu erzeugt.
* Nach einer Aktualisierung greift die Idempotenz mit dem *neuen* Kontext
  sofort wieder (dritter Aufruf mit demselben neuen Kontext ⇒ kein weiterer
  Providerlauf) — geprüft in
  `test_learner_context.py::TestHinzugefuegt::test_dritter_aufruf_...`.

**Geänderte Dateien:** `app/oracle/repository.py` (Feld + `.copy()`),
`app/oracle/service.py` (`_ergebnis_ist_wiederverwendbar`,
`_auswahl_stimmt_ueberein`, `learner_context` in beiden
`OraclePayload`-Konstruktionen).

**Tests:** `tests/oracle/test_learner_context.py` (neu, 11 Tests) — die vier
geforderten Fälle unverändert/hinzugefügt/geändert/entfernt, je mit Nachweis
über Providerlauf-Zahl UND stabile Aufgabenkennungen, plus ein Test für
Auswahl-und-Lernkontext gemeinsam geändert. Ein bestehender Test in
`test_service_analyze.py` behauptete das alte (falsche) Verhalten
(`test_lernkontext_erzeugt_keinen_neuen_snapshot` mit
`assert provider.call_count == 1`) und wurde korrigiert zu
`test_lernkontext_aendert_die_dokumentidentitaet_nicht` — er prüft jetzt nur
noch die Dokumentidentität, nicht mehr fälschlich das Ausbleiben eines
Providerlaufs.

### 12.2 Fund 2 — Race Condition zwischen `append_turn` und `reconsult_turns`

**Problem.** `append_turn` ist im Payload-Repository für sich atomar. Der
sichtbare Zähler der gemeinsamen Sitzung (`OracleSession.reconsult_turns`)
wurde davon getrennt in `_setze_status()` gelesen und geschrieben
(lesen → Feld setzen → `update()`) — ein klassisches Lost-Update-Fenster.
Nachgewiesenes Interleaving: Anfrage A hängt zuerst an (`anzahl=1`) und liest
danach den Sitzungsstand (`reconsult_turns=0`); Anfrage B läuft dazwischen
vollständig durch (`anzahl=2`, schreibt korrekt `reconsult_turns=2`); A schreibt
anschließend ihren längst veralteten Wert (`1`) zurück und überschreibt Bs
korrekten Stand — der sichtbare Zähler regressiert, obwohl beide Turns
tatsächlich gespeichert sind.

**Designentscheidung.** `reconsult()` fasst `append_turn` und den
Statusabgleich (`_setze_status(reconsult_turns=…)`) jetzt unter einer
gemeinsamen, sitzungsgebundenen Sperre zusammen (`self._keyed_lock(
f"reconsult:{oracle_session_id}")` — derselbe Mechanismus, den `analyze()`
bereits für die Deduplizierung nutzt, hier mit eigenem Namensraum). Wer die
Sperre zuerst erhält, erledigt Anhängen *und* Schreiben als Einheit, bevor der
nächste Aufruf überhaupt lesen kann — ein vertauschtes Fertigwerden ist damit
strukturell ausgeschlossen, nicht nur unwahrscheinlich gemacht. Der
(potenziell teure) Providerlauf bleibt bewusst außerhalb der Sperre: parallele
Rückfragen zu unterschiedlichen Fragen sollen nicht aufeinander warten müssen,
nur der kurze Buchführungsteil wird serialisiert. Analog wurde der
Sperrschlüssel von `analyze()` mit einem Präfix versehen
(`f"analyze:{tutor_session_id}:{fingerabdruck}"`), damit beide Namensräume
auch bei zufälliger Kollisionsfreiheit der bloßen IDs ausdrücklich getrennt
bleiben.

**Bewusst nicht behoben:** Eine gleichzeitige `analyze()`-Statusänderung
(z. B. `result_status`) und eine gleichzeitige `reconsult()`-Statusänderung
(`reconsult_turns`) auf **derselben** Sitzung teilen sich weiterhin denselben
Lost-Update-Mechanismus in `_setze_status()`, da beide Aufrufe unterschiedliche
Sperrnamensräume benutzen. Das ist eine breitere Frage der gemeinsamen
`OracleSession`-Konsistenz (`app/contracts/session.py`/`app/storage/memory.py`,
beide gesperrt) und lag außerhalb des benannten Befunds („Reconsult-Parallelität");
sie hier zu schließen hätte eine Sperre über *jeden* `_setze_status`-Aufruf
verlangt, unabhängig vom Aufrufer — mehr Änderung, als der Befund verlangt.
Gemeldet, nicht ausgeführt.

**Geänderte Dateien:** `app/oracle/service.py` (`reconsult()`, Lock-Präfixe).

**Tests:** `tests/oracle/test_reconsult_race.py` (neu, 2 Tests). Ein
`GatedOracleSessionStore`-Testdouble liest beim Delegate zuerst wirklich (der
Snapshot ist der tatsächliche Stand im Aufrufmoment), pausiert dann gezielt
den *zweiten* `.get()`-Aufruf einer Anfrage — den innerhalb von
`_setze_status`, nach `append_turn` — und gibt einer zweiten, unabhängigen
Anfrage in der Zwischenzeit die Gelegenheit, vollständig durchzulaufen. Das
erzwingt das Interleaving deterministisch statt es einem `asyncio.gather` zu
überlassen. **Gegenprobe:** Beide Tests wurden testweise gegen den
ursprünglichen, ungeschützten Code laufen gelassen (Lock temporär entfernt) —
sie schlagen dort reproduzierbar fehl (`assert 2 == 1` beim Zähler,
B betritt die kritische Sektion trotz laufender A), bevor sie gegen den
reparierten Code wieder grün werden. Der bestehende
`test_gleichzeitige_rueckfragen_verlieren_keinen_turn` (`asyncio.gather` über
fünf Anfragen) bleibt als ergänzende, aber für sich nicht hinreichende
Kontrolle bestehen.

### 12.3 Fund 3 — Ablaufbindung verwaister Payloads

**Problem.** `InMemoryOraclePayloadRepository` kennt keine eigene TTL. Die
Zugriffssperre (ein Zugriff auf eine abgelaufene gemeinsame Sitzung wird
abgewiesen) räumte den betroffenen Fachzustand bisher nur in `analyze()`
auf (`_analyze_unter_lock`, beim erneuten Treffer auf denselben Snapshot).
`reconsult()` verweigerte den Zugriff korrekt, ließ den verwaisten Payload
aber liegen. Und ein Fachzustand, dessen Sitzung abläuft und den niemand
danach je wieder anfragt — weder über `analyze()` noch über `reconsult()` —
wurde von **keinem** Pfad je entdeckt: ein unbegrenzter Speicherhebel für
einen langlebigen Host.

**Designentscheidung.** Zwei sich ergänzende, aber unabhängige Mechanismen,
beide vollständig innerhalb `app/oracle/**`:

* **Zugriffssperre vervollständigt:** `reconsult()` löscht jetzt ebenfalls den
  Payload, sobald es eine `None`-Sitzung feststellt — exakt symmetrisch zu
  `analyze()`. Eine fremde, aber weiterhin *lebende* Sitzung (falscher Tutor)
  löst **keine** Löschung aus — sonst könnte ein erratener fremder Zugriff
  Daten anderer Nutzer entfernen; das ist explizit getestet
  (`test_fremde_tutor_sitzung_erreicht_die_oracle_sitzung_nicht` prüft jetzt
  zusätzlich, dass der Payload überlebt).
* **Eigenständiger Fegevorgang:** `OracleService.reap_expired_payloads()` zählt
  den gesamten Bestand auf (`OraclePayloadRepository.list_session_ids()`, neu
  im Protokoll und in der In-Memory-Referenz) und entfernt jeden Payload, dessen
  gemeinsame Sitzung nicht mehr existiert. Bewusst **nicht** automatisch in
  `analyze()`/`reconsult()` verdrahtet (kein zusätzlicher O(n)-Overhead im
  heißen Pfad) — die Methode ist eigenständig aufrufbar und dafür gebaut,
  später ohne Änderung an diesem Modul periodisch angebunden zu werden
  (Scheduler, Health-Check, Shutdown-Hook), genau wie
  `SessionService.expire_all()` es für die gemeinsamen Sitzungen bereits
  vormacht. Die tatsächliche periodische Anbindung liegt außerhalb dieses
  Auftrags (siehe §12.4).

**Geänderte Dateien:** `app/oracle/repository.py`
(`list_session_ids()` im Protokoll + In-Memory-Implementierung),
`app/oracle/service.py` (`reap_expired_payloads()`, Löschung in `reconsult()`).

**Tests:** `tests/oracle/test_payload_lifecycle.py` (neu, 8 Tests) — Fegevorgang
entfernt genau die abgelaufene Sitzung, lässt lebende unberührt, ist bei leerem
Bestand und bei wiederholtem Aufruf ohne Seiteneffekt; `list_session_ids()`
eigenständig geprüft. Ergänzend in `test_service_reconsult.py`: ein neuer Test
für die Aufräumwirkung der Zugriffssperre bei `reconsult()`
(`test_ablauf_der_sitzung_raeumt_ihren_payload_auf`, mit sorgfältig getrennter
Tutor-/Oracle-Ablauffrist, damit wirklich der Oracle-Ablauf und nicht der
Tutor-Ablauf geprüft wird) und eine Ergänzung an der bestehenden
Fremdzugriffs-Prüfung (Payload überlebt einen Fremdzugriff).

### 12.4 Verbleibende Shared-Integration — weiterhin offen

Unverändert gegenüber §9 dieses Berichts; die Gate-Nacharbeit hat daran nichts
verändert und nichts davon vorweggenommen:

1. Runtime-HTTP-Dependency freigeben und locken (`pyproject.toml`, `uv.lock`,
   gesperrt);
2. die zwei Dockerfile-Zeilen für `prompts/` — ohne sie kein Live-Pfad im
   Container;
3. Sichtbarkeit der beiden Routen im OpenAPI-Schema und Neuerzeugung des
   gesperrten Snapshots;
4. `provider_refused` als eigener Fehlercode (`app/core/errors.py`, gesperrt);
5. Freigabe und Kostenrahmen für Live-Smoke-Test und Live-Evals;
6. Auth/Rate Limiting vor jeder öffentlichen Erreichbarkeit.

Neu hinzugekommen durch die Gate-Nacharbeit selbst:

7. periodische Anbindung von `reap_expired_payloads()` an einen Scheduler,
   Health-Check oder Shutdown-Hook — die Methode ist fertig und getestet,
   ihre wiederkehrende Ausführung ist mangels eines solchen Anbindungspunkts
   innerhalb von `app/oracle/**` nicht Teil dieses Auftrags;
8. die breitere `_setze_status`-Konsistenz zwischen `analyze()` und
   `reconsult()` auf derselben Sitzung (§12.2, „bewusst nicht behoben") — ein
   Fund, kein Blocker, da außerhalb des benannten Befunds.

Keiner dieser acht Punkte wurde in dieser Nacharbeit angefasst; sie betreffen
ausschließlich gesperrte Dateien oder liegen außerhalb des Scopes der drei
benannten Befunde.

### 12.5 Beobachteter Fremdfehler während der Nacharbeit — nicht repariert

Zwischenzeitlich zeigte `uv run pytest` (Gesamtsuite) einen roten Test:
`tests/ocr/test_pipeline_http.py::test_ohne_formelrecognizer_bleibt_math_unresolved`
(`AssertionError: assert 'unknown' == 'handwriting_math'`). Vollständig in
`app/ocr/**`/`tests/ocr/**` — Agent 15as Besitzbereich, nicht meiner. Isoliert
reproduziert (`uv run pytest tests/ocr` allein) schlug er zu dem Zeitpunkt
identisch fehl; keine Berührung mit `app/oracle/**`, keine gemeinsame Ursache
mit den drei Befunden dieser Nacharbeit. Ich habe ihn weder repariert noch in
seinem eigenen Scope untersucht — gemäß „keine fremden Fehler oder Scopes
reparieren". `tests/ocr/test_pipeline_http.py` wurde danach von Agent 15a
selbst erneut geändert (Zeitstempel 17:46, nach meiner Beobachtung); der Test
in seiner damaligen Form existiert nicht mehr, und die finale Gesamtsuite in
§12.6 ist wieder durchgehend grün. Festgehalten als Beleg dafür, dass die
Parallelarbeit in diesem Arbeitsbaum weiterhin andauert — nicht als offener
Mangel dieses Berichts.

### 12.6 Nachweise dieser Nacharbeit

```text
uv run ruff check .          All checks passed!
uv run mypy app               Success: no issues found in 52 source files
uv run mypy app/oracle        Success: no issues found in 18 source files
uv run pytest tests/oracle    372 passed, 1 skipped in 0.95s
uv run pytest                 708 passed, 1 skipped in 2.08s
```

Finaler Stand nach Abschluss der Gate-Nacharbeit: vollständig grün, sowohl
innerhalb von `app/oracle/**`/`tests/oracle/**` als auch über die gesamte
Suite (einschließlich des zwischenzeitlich in §12.5 beobachteten, inzwischen
von Agent 15a selbst aufgelösten Fremdfehlers).

---

## 13. Gate D1 — deterministischer One-Session-Dev-Flow (Auftrag 17, 2026-08-26)

Dieser Abschnitt gehört Agent 4 und beschreibt, was seit dem Gate vom
2026-08-21 hinzugekommen ist. Vollständiger Bericht:
`../project-management/progress/ABSCHLUSSBERICHT-17-oracle-d1-dev-flow.md`.

### 13.1 Das Werkzeug

```text
python -m tools.oracle_dev run --input  tools/oracle_dev/fixtures/aufgabe-01.json \
                               --script tools/oracle_dev/fixtures/szenario-01.json
```

Ein Prozess, ein Szenario, **eine** Tutor-Session:

```text
Wire-Payload (OracleInput) -> EINE Tutor-Session -> analyze -> n x reconsult
-> reap_expired_payloads() -> Prozessende = Zustandsende
```

Die CLI baut `create_app()`, setzt das Oracle-Modul über
`install_oracle_module()` mit einem deterministischen `ReplayProvider` ein, legt
die Sitzung über `app.state.sessions` an und spricht die **echten** Routen
`/api/oracle/analyze` und `/api/oracle/reconsult` über `httpx.ASGITransport` an
— mit vollständiger Middleware, ohne Port, ohne neue Route. Das ist Bauform 2b
aus `ORACLE-ONE-SESSION-DEV-FLOW-2026-08-25.md` §4.2.

`reap_expired_payloads()` hat damit seinen **ersten realen Aufrufer außerhalb
der Tests**; sein Rückgabewert wird ausgegeben. Eine periodische Anbindung
(S10) bleibt weiterhin offen.

**Kosten: keine.** Kein Netz, kein Provideraufruf, kein `count_tokens`, kein
Schlüssel, kein Live-Transport. `tools/oracle_dev/live_transport.py` wurde nach
Entscheidung L2 ausdrücklich **nicht** gebaut.

**Grenze der Aussagekraft:** Ein grüner Replay-Lauf sagt **nichts** über reale
mathematische Modellqualität. Er zeigt, dass Vertrag, Routen, Montage,
Sitzungsführung, Idempotenz und Fehlerpfade zusammenpassen.

### 13.2 Der eingefrorene Eingabevertrag bleibt unangetastet

`ai-math-tutor-oracle-input@v1` ist unverändert. Die Eingabedatei **ist** der
Wire-Payload; es gibt keine Dev-Struktur und keine Übersetzungsschicht. Zur
Laufzeit ergänzt wird ausschließlich die Sitzungsidentität (`tutorSessionId`,
und im Reconsult zusätzlich `oracleSessionId`), weil beide vor dem Lauf nicht
existieren können. `tests/oracle/test_dev_flow.py::TestStrukturgrenzen`
verankert das auf AST-Ebene: keine eigene Eingabeklasse, `model_validate`
ausschließlich auf `OracleInput` und `OracleReconsultRequest`, keine feldweise
Konstruktion, kein Import aus `app.ocr`.

### 13.3 Drei Änderungen in `app/oracle/**`

| Entscheidung | Änderung | Nachweis |
|---|---|---|
| **L6** | `output_config.format.name` wird **nicht mehr gesendet**. Das Feld steht nicht in der offiziellen Parameterreferenz und war der einzige belastbare 400-Kandidat des Anfragekörpers; ein 400 erschiene im Host als `internal_error` und wäre als Schemaproblem nicht erkennbar. `OracleProviderRequest.schema_name` bleibt als Dienstmetadatum bestehen. | `test_anthropic_provider.py::TestAnfrageaufbau::test_format_traegt_kein_name_feld` |
| **L7a** | Eine 429-Antwort mit `details.error_code == "enforced_spend_limit_reached"` erzeugt einen **nicht wiederholbaren** Providerfehler (`OracleProviderError.spend_limit_reached`). Gelesen wird über eine **Allowlist** an zwei benannten Pfaden; der gefundene String verlässt den Adapter nicht — nach außen geht ein `bool`. | `test_anthropic_provider.py::TestWartehinweisUndAusgabengrenze` |
| **L5 + L7b** | `retry-after` wird als Sekundenzahl durchgereicht (`OracleProviderError.retry_after_seconds`) und **gedeckelt** respektiert: Gewartet wird nur, wenn danach noch ein vollständiger Versuch in das Zeitbudget passt. Das Budget ist `TIH_REQUEST_TIMEOUT_SECONDS` (über `composition.py` durchgereicht); ohne bekannte äußere Grenze gilt konservativ `MAX_PROVIDER_ATTEMPTS × TIH_ORACLE_TIMEOUT_SECONDS`. | `test_retry_budget.py` — vollständig deterministisch mit injizierter Uhr und Schlafattrappe |

`TransportResponse` trägt dafür jetzt optionale `headers` (auf Kleinschreibung
normalisiert). Nur die Delta-Sekunden-Form von `retry-after` wird angenommen;
die HTTP-Datumsform wird ignoriert statt geraten.

**Weiterhin offen und ausdrücklich nicht erledigt:** `provider_refused` (L8)
lebt in der gesperrten `app/core/errors.py` und folgt im Shared-Schritt (S9).
Ob `format.name` real ein 400 erzeugt hätte, ob 75 s Providerzeitgrenze
ausreichen und wie oft die strenge Montage eine echte Modellausgabe ablehnt,
bleibt nach L2 unentschieden — es gab keinen Provideraufruf.

### 13.4 Die Zeitgrenzeninvariante ist jetzt sichtbar

> **Überholt durch Auftrag 25a — siehe §14.2.** Die Invariante gilt unverändert,
> aber sie ist keine Warnung mehr, sondern ein Startabbruch, und die
> Vorgabewerte des Hosts halten sie inzwischen ein.

```text
TIH_REQUEST_TIMEOUT_SECONDS > MAX_PROVIDER_ATTEMPTS * TIH_ORACLE_TIMEOUT_SECONDS
```

Die **damaligen Vorgabewerte des Hosts verletzten sie** (30 s außen gegen
2 × 60 s innen). Die Dev-CLI warnte deshalb beim Start sichtbar und nannte die
empfohlenen Betriebswerte 180 s / 75 s. Beides waren reine Umgebungswerte;
`app/core/config.py` wurde in Auftrag 17 nicht angefasst.

### 13.5 Neue Dateien und Zahlen

```text
tools/__init__.py                                  Paketmarke (wegen `mypy app tools`)
tools/oracle_dev/__init__.py                       Zweck und Grenzen des Werkzeugs
tools/oracle_dev/__main__.py                       CLI, Ablauf, lesbare Ausgabe
tools/oracle_dev/session.py                        eine Dev-Session, ASGI-Client, Reset, Cleanup
tools/oracle_dev/providers.py                      ReplayProvider inkl. Fehlerskripten
tools/oracle_dev/fixtures/aufgabe-01.json          Wire-Payload eines OracleInput
tools/oracle_dev/fixtures/szenario-01.json         zwei Reconsult-Turns
tools/oracle_dev/fixtures/antworten-01/*.json      drei vorbereitete Modellausgaben
tests/oracle/test_dev_flow.py                      D1.1 – D1.17
tests/oracle/test_retry_budget.py                  L5 + L7b, deterministisch
```

```text
python -m ruff check .        All checks passed!
python -m mypy app tools      Success: no issues found in 58 source files
python -m pytest tests/oracle 458 passed, 1 skipped
python -m pytest              894 passed, 1 skipped
```

Baseline vor der Arbeit: 808 passed, 1 skipped. Der eine Skip ist unverändert
der gesperrte Live-Eval.

### 13.6 Teil B — interaktiver Modus (getrennt abnehmbar)

```text
python -m tools.oracle_dev chat
  :frage <text>   Rueckfrage an DIESELBE Oracle-Sitzung
  :reset          loescht Payload UND Tutor-Session, legt eine neue an, analysiert neu
  :ende           beendet geordnet (Strg-D wirkt genauso)
```

Fachlich passiert nichts Neues — es ist derselbe Aufruf in einer Schleife. Der
Nutzen liegt im späteren Live-Betrieb: die teure Initialanalyse einmal bezahlen,
danach beliebig oft befragen.

**Woher der Anfragekörper kommt.** Nicht aus im Code zusammengesetzten Feldern,
sondern aus dem **ersten Turn der Szenariodatei**; `:frage` ersetzt darin genau
ein Feld. Damit gilt auch interaktiv, was den Auftrag trägt: Der Wire-Payload
steht in einer Datei, nicht in einem Werkzeug.

**Reset.** Erst löschen, dann anlegen — nie zwei Tutor-Sitzungen nebeneinander
(`session.py::reset_dev_session()`). Ein gescheiterter Turn beendet die Schleife
nicht; der Exitcode am Ende sagt trotzdem die Wahrheit.

Teil A ist dadurch unverändert: `run` verhält sich wie zuvor, geprüft in
`test_dev_flow_interaktiv.py::TestBedienung::test_teil_a_bleibt_unveraendert_erreichbar`.
Nachweise für Teil B stehen in `tests/oracle/test_dev_flow_interaktiv.py`
(20 Tests).

---

## 14. Transport, Zeitschichten und Einzellauf (Auftrag 25a, 2026-09-03)

Vollständiger Bericht:
`../project-management/progress/ABSCHLUSSBERICHT-25a-transport-und-cli.md`.

Drei Dinge sind hinzugekommen, und alle drei sind Voraussetzungen dafür, dass
überhaupt jemals ein echter Providerlauf möglich wird. **Es hat in diesem
Auftrag keinen gegeben.**

### 14.1 Die `httpx`-Hülle

`app/oracle/http_transport.py` erfüllt `AsyncHttpTransport` — Header setzen,
JSON senden, harte Zeitgrenze, Statuscode und Körper zurückgeben. Keine
Fachlogik, keine Wiederholung (`retries=0`), keine Umleitung
(`follow_redirects=False`). Wiederholung, Fehlerabbildung und Kostenzählung
bleiben, wo sie waren.

**`httpx` ist damit Laufzeit-Dependency geworden** (§5 des Auftrags, Meldung mit
Begründung): Das Dockerfile baut mit `uv sync --frozen --no-dev`, eine
Dev-Group-Abhängigkeit liegt im Laufzeitbild also nicht vor. Es ist keine neue
Abhängigkeit — sie stand seit Auftrag 13 in `uv.lock`; geändert hat sich die
Gruppe. Die Sperre gegen ein Anbieter-**SDK** gilt unverändert, und `httpx` darf
in genau **einer** Datei des Moduls stehen
(`test_not_configured.py::test_die_http_bibliothek_steht_in_genau_einer_datei`).

Geprüft wird die Hülle gegen einen **echten lokalen HTTP-Server auf einem echten
Port** (`tests/oracle/httpserver.py`), nicht gegen ein Mock: gültige Antwort,
langsame Antwort, mitten im Körper abgerissene Verbindung, 429 mit `retry-after`,
500/503, 400 mit Fehlerkörper, unbrauchbarer Körper, schweigender Server.

### 14.2 Die Zeitstaffel (Befund B-3)

`app/oracle/zeitschichten.py` ist die **eine** Stelle, an der die Zeitzahlen
gelesen und gegeneinander geprüft werden:

| Schicht | Vorgabe | Quelle |
|---|---|---|
| Providerlauf (einzeln) | 75 s | `TIH_ORACLE_TIMEOUT_SECONDS` |
| Providerbudget (2 Versuche) | 150 s | `MAX_PROVIDER_ATTEMPTS` × Providerlauf |
| Routengrenze (hostweit) | 180 s | `TIH_REQUEST_TIMEOUT_SECONDS` |
| Wartegrenze Regel Z | 240 s | `MAX_SOLUTION_WAIT_SECONDS` |
| Routengrenze Long-Poll | 255 s | Wartegrenze + `LONG_POLL_ZUSCHLAG_SECONDS` |
| Tool-Fenster ElevenLabs | 300 s | `ELEVENLABS-TOOL-LIMITS-VERIFIED.md` §2 |

Geprüft wird die **Ordnung**, nicht die Zahlenliste. Ein Verstoß ist ein
Startabbruch (`ZeitstaffelError`) in **jeder** Umgebung — anders als
`check_production_safety()`.

Grundsatz K: `GRENZEN` in derselben Datei nennt den zulässigen Wertebereich je
Zahl. Er zieht mit Auftrag 27 in die Spalten `min`/`max` der `config`-Tabelle.

### 14.3 Das Timeout um den Providerlauf (Befund B-4)

`ProviderGateway._rufe_provider` legt jetzt ein `asyncio.timeout` um
`provider.complete()`. Die Grenze liegt damit **zweimal**: prozessintern und
hart in der Hülle. Für Modul A und C fing die Middleware ein Hängen schon vorher
ab; für den Hintergrundlauf von Modul B nicht — dort blieb `result_status`
`pending` bis zum Shutdown. Ein hängender Provider endet jetzt in `failed`.

### 14.4 Der Kompositionszweig

`TIH_ORACLE_BRANCH` ∈ {`replay`, `anthropic`}. Vorgabe `replay`: offline, ohne
Schlüssel, $0. `anthropic` verlangt Schlüssel **und** exakte Modell-ID und
**bricht den Start ab**, wenn eines fehlt — kein stiller Rückfall. Der Zweig
steht in `/health/ready` als `oracleBranch` und in der Startzeile des Logs.

### 14.5 Die Einzellauf-CLI

```bash
python -m tools.oracle_dev run-modul --modul a|b|c --eingabe <pfad> [--echt] [--out <datei>]
```

Ein Providerlauf eines Moduls, ohne App, ohne Sitzung, ohne Route: Die drei
Fachmodule sind zustandslos, ein Einzellauf braucht davon nichts. Vorgabe ist
Replay; ein echter Lauf verlangt das Flag **und** einen konfigurierten Schlüssel.

Die Ausgabe zeigt Zweig, Modell, Prompt-ID und -Hash, die gesendeten Blöcke
(Bild als Referenz, nie base64), die Rohantwort, das geparste Ergebnis, die Dauer
und den Tokenverbrauch. `--out` schreibt dasselbe Protokoll in eine Datei; zwei
Läufe derselben Eingabe sind bis auf die Dauerzeile zeilenweise vergleichbar.

**Kein zweiter Transkriptspeicher.** Dauerhafte Läufe sind die `runs`-Tabelle aus
Auftrag 27.

### 14.6 Neue Dateien

```text
app/oracle/http_transport.py                       die httpx-Huelle
app/oracle/zeitschichten.py                        Zeitstaffel, Ordnungspruefung, Wertebereiche
tools/oracle_dev/einzellauf.py                     ein Lauf, ein Modul, ein Protokoll
tools/oracle_dev/fixtures/einzellauf/modul-*.json  je eine Beispieleingabe
tests/oracle/httpserver.py                         echter lokaler HTTP-Server
tests/oracle/test_http_transport.py                die acht Ausgaenge
tests/oracle/test_provider_timeout.py              B-4
tests/oracle/test_zeitschichten.py                 B-3
tests/oracle/test_provider_zweig.py                kein stiller Rueckfall
tests/oracle/test_einzellauf.py                    die CLI
```

---

## 15. Datenmodell, Persistenz und Konfiguration (Auftrag 27, 2026-09-04)

Der Host hat seit diesem Auftrag eine SQLite-Datenbank. Vollständig beschrieben
ist sie in [`datenbank.md`](datenbank.md); hier steht nur, was das für das
Oracle-Modul bedeutet.

### 15.1 Was sich am Modul ändert — und was nicht

**Nicht** geändert: kein Endpunkt, keine Fachlogik von A, B oder C, kein
Promptinhalt, kein Eingabevertrag. `app/oracle/service.py`, `exercise/`,
`solver/`, `reconsult.py`, beide Router und `app/contracts/**` sind unberührt.
(Auftrag 29 hat `solver/` danach vollstaendig neu gebaut — siehe
`ABSCHLUSSBERICHT-29-modul-b-neu.md`.)
Die Routen laufen unverändert auf dem In-Memory-Modell, bis Auftrag 28 sie
ersetzt.

Geändert: **`ProviderGateway` schreibt ein Transkript.** Je Versuch eine Zeile in
`runs` — Modul, Prompt-Kennung, -Fassung und -Hash, Modell, die gesendeten Blöcke
(Bild als Referenz), Rohantwort, ob das Parsen gelang, Tokenverbrauch, Dauer,
Fehler.

### 15.2 Warum der Schreiber dort sitzt und wie er dorthin kommt

Der Zugang ist die einzige Stelle, die zugleich das Providerergebnis **und** den
Ausgang der Montage sieht: Ein Mitschnitt um den Provider herum wüsste nicht, ob
das Parsen gelang; einer eine Schicht höher sähe die gesendeten Blöcke nicht,
sondern nur die Absicht des Aufrufers.

Der Zugang entsteht aber in `OracleService.__init__`, und diese Datei war für
Auftrag 27 gesperrt. Deshalb kommt der Schreiber über ein **Register**
(`app/storage/transkript.py`) statt durch die Aufrufkette: `app/main.py` trägt
ihn beim Start ein, der Zugang fragt ihn beim Lauf ab. Der Zustand ist ohnehin
prozessweit — es gibt eine Datenbank je Prozess —, und die Vorgabe ist „kein
Schreiber": Wer nichts einträgt, schreibt nichts.

**Welchen Prompt ein Lauf benutzt hat, findet der Zugang über den Hash des
Systemprompts.** Er hat den Text in der Hand; `prompts` liefert dazu Kennung,
Fassung und Modul. Dadurch ändert sich keine Signatur im gesperrten Fachcode.

### 15.3 Die Zeitstaffel liest jetzt auch aus der Tabelle

`zeitstaffel_aus_konfiguration()` steht neben `zeitstaffel_fuer()`, baut dasselbe
`Zeitstaffel`-Objekt und lässt dieselbe `verstoesse()` darüber laufen. Damit
greift die Ordnungsprüfung **beim Lesen** und nicht nur beim Start mit
Vorgabewerten — eine Tabellenzeile ändert sich, ohne dass jemand neu startet.

**Verdrahtet ist sie noch nicht:** Der Betrieb liest weiterhin die Settings. Ein
Test hält fest, dass beide Wege dieselbe Staffel ergeben — sonst läge zwischen
Auftrag 27 und 28 eine stille Verhaltensänderung.

### 15.4 §13.4 und §14.2 bleiben gültig

Die Zeitgrenzeninvariante und die Staffel aus Auftrag 25a sind unverändert:
75 / 150 / 180 / 240 / 255 / 300. Auftrag 27 fügt ihnen eine zweite **Quelle**
hinzu, keine zweite Wahrheit.

### 15.5 Neue Dateien

| Datei | Zweck |
|---|---|
| `app/storage/datenbank.py` | Verbindung, Pragmas, Pfadsperre gegen den Quellbaum |
| `app/storage/migrationen.py` | Versionsstand in `user_version`, Schritte als Folge |
| `app/storage/konfiguration.py` | `config` mit dreistufig geprüftem Wertebereich |
| `app/storage/promptspeicher.py` | `prompts` — vollständiger Text, keine Interpolation |
| `app/storage/schemapruefung.py` | JSON-Schema-Teilprüfer als Importvertrag |
| `app/storage/symbolstammdaten.py` | Import und Lesezugriff, Merkmal `art` (V-5) |
| `app/storage/inhalte.py` | Aufgaben, Teilaufgaben, Lösungen, Nutzer |
| `app/storage/transkript.py` | `runs`, Schreiber und prozessweites Register |
| `tools/datenbank/**` | Betreiberwerkzeug: anlegen, migrieren, importieren, ansehen |
