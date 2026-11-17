# Dateieigentum

**Stand:** 2026-08-27, nach Auftrag 18 (Host-Separation).

## Die Regel

**Ein Dienst je Baum. Ein Agent je Baum. Keine gemeinsamen Dateien mehr.**

```text
tutor-intelligence-host/   →  Oracle, Sessions, Zustand        →  ein Agent
ocr-translator-service/    →  OCR-Übersetzerdienst [PAUSIERT]  →  ein Agent
math-tutor-poc/            →  Client                            →  ein Agent
```

Die Bäume teilen keine Datei, kein Lockfile, kein Image und keine App-Factory.
Wer in einem Baum arbeitet, ändert nichts in einem anderen.

## Warum die alte Besitzmatrix weg ist

Bis Auftrag 18 stand hier eine Matrix, die Agent 3 (OCR) und Agent 4 (Oracle)
Datei für Datei gegeneinander abgrenzte, weil beide **im selben Ordner** parallel
arbeiten sollten. `app/main.py`, `app/core/config.py`, `pyproject.toml`,
`Dockerfile`, `.env.example` und die gemeinsamen Testordner waren deshalb
gesperrt: Sie hatten zwei Anwärter.

Der Grund ist entfallen. `REDESIGN-2026-08-27-ZWEI-SYSTEME.md` hält fest, dass
die beiden Module fachlich **nicht** miteinander kommunizieren — die gemeinsame
Verpackung war die einzige Kopplung, und sie hat Serialisierungszwang erzeugt,
wo es keine fachliche Abhängigkeit gab. Nach der Trennung hat jede dieser Dateien
genau einen Anwärter. Eine Sperre, die niemanden mehr trennt, schützt nichts; sie
kostet nur einen Freigabeschritt.

**Was an ihre Stelle tritt:** die Trennung selbst, als geprüfte Eigenschaft.

## Was jetzt geprüft wird

`tests/contract/test_module_boundaries.py` stellt sicher:

1. **Der Host enthält kein OCR.** Kein Modul `app.ocr`, kein OCR-Vertrag, kein
   OCR-Import, kein OCR-Settingfeld, keine OCR-Route, keine OCR-Variable in
   `.env.example`, kein `modules.ocr` in der Readiness-Antwort. Das ist die
   Invariante, die die Trennung schützt: Käme OCR über eine Datei, einen Import
   oder eine Umgebungsvariable zurück, fiele das beim nächsten `pytest` auf.
2. `app/core/**`, `app/contracts/**` und `app/storage/**` importieren **kein**
   Fachmodul. Der Kern muss ohne es vollständig sein.
3. `app/oracle/**` benutzt nur `core`, `contracts`, `storage` und sich selbst.
4. Nur `app/main.py` kennt das Fachmodul. Sie ist der Kompositionspunkt.
5. Kein Client- oder Provider-SDK (ElevenLabs, Anthropic, OpenAI, PaddleOCR,
   Mathpix, pix2text, OpenCV, Torch) wird irgendwo im Host importiert.

Ein Verstoß fällt beim nächsten `uv run pytest` auf, nicht erst im Betrieb.

**Ausdrücklich erlaubt bleibt das OCR-Vokabular des eingefrorenen
Eingabevertrags** `ai-math-tutor-oracle-input@v1`: `kind = ocr_text | ocr_math`,
`source = ocr`, `recognitionStatus`, `regionId`. Ohne OCR bleiben diese Felder
unbenutzt; der Vertrag wurde für die Trennung nicht geändert. Genau das ist der
Beweis, dass die Wiederandock-Naht von Anfang an richtig lag.

## Was weiterhin nicht ohne Ansage geändert wird

Keine Sperre, sondern eine Auflage — sie gilt auch für den alleinigen Eigentümer
des Baums:

| Gegenstand | Warum |
|---|---|
| `uv.lock` und die Dependencyliste | Eine neue Laufzeitabhängigkeit ist eine Betriebs- und Sicherheitsentscheidung, keine Implementierungsdetailfrage. |
| der eingefrorene Eingabevertrag `ai-math-tutor-oracle-input@v1` | Er ist zugleich die Wiederandock-Naht für OCR. |
| `prompts/**` und das ElevenLabs-Dashboard | Produkt- und Promptentscheidungen gehören Lino. |
| `tests/fixtures/openapi_surface.json` | Nur nach einer **bewussten** Vertragsänderung neu erzeugen, mit `TIH_UPDATE_SNAPSHOT=1`. |

## Warum `tools/` weder im Wheel noch im Image landet

`tools/` trägt lokale Bedienwerkzeuge, keinen Produktcode — heute die Dev-CLI
des Oracle (`tools/oracle_dev/`, Auftrag 17). Der Ordner liegt bewusst
außerhalb von `app/` und außerhalb von `tests/`:

* **Nicht im Wheel.** `pyproject.toml` packt `packages = ["app"]`. Was unter
  `tools/` liegt, kann also gar nicht mit ausgeliefert werden.
* **Nicht im Image.** Das Dockerfile kopiert ausschließlich `app/` (und später
  `prompts/`). Ein Werkzeug, das eines Tages echte, kostenpflichtige
  Providerläufe auslösen kann, hat in einem Containerimage nichts verloren.
* **Nicht in `pytest`.** `testpaths = ["tests"]` sammelt `tools/` nicht ein.
  Genau das ist der Grund gegen die Alternative `tests/oracle/devflow/`: Ein
  Bedienwerkzeug im Testordner lädt dazu ein, es später doch in einen Testlauf
  zu ziehen — und das darf bei einem Werkzeug mit möglichem Live-Pfad nie
  passieren. Geprüft wird es trotzdem: `tests/oracle/test_dev_flow.py` fährt es
  vollständig.

**Auflagen, die mit dem Ordner gelten:** `ruff check .` erfasst ihn und muss
grün bleiben; die Typprüfung läuft seit Auftrag 17 als **`mypy app tools`** statt
`mypy app`. Ein `.dockerignore`-Eintrag für `tools/` ist unkritisch, weil das
Dockerfile ohnehin nur `app/` kopiert.

## Erweiterungspunkte

| Vorhaben | Erweiterungspunkt |
|---|---|
| echten Oracle-Provider einsetzen | `OracleProvider`-Port; Verdrahtung in `app/oracle/composition.py` |
| Oracle-Prompts versionieren | `prompts/` — Inhalt gehört Lino |
| persistente Sessions | `SessionRepository`-Port neu implementieren, Verdrahtung in `app/main.py` |
| Auth für Webhook-Tools | neu; siehe `REDESIGN-2026-08-27-ZWEI-SYSTEME.md` §7 |
| OCR wieder andocken | **nicht hier.** `ocr-translator-service/PAUSIERT.md` beschreibt den Weg; der Client ruft den Dienst auf, nicht dieser Host. |
