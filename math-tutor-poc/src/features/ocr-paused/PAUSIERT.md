# PAUSIERT — der OCR-Pfad des Clients

**Stand:** 2026-08-27 · **Auftrag:** 19 (Client-Isolation) · **Grundlage:**
`project-management/architecture/REDESIGN-2026-08-27-ZWEI-SYSTEME.md`

## Zustand

Dieser Ordner ist **vollständig und lauffähig, aber abgeschaltet**. Nichts wurde
gelöscht: der Vertrag, die Rasterung, der Client, der Annotationsspeicher, das
Overlay und die Bedienung liegen unverändert hier. Der Standardbau erreicht sie
nicht — er enthält keine dieser Dateien.

Der Grund ist keine Qualitätsfrage. OCR ist für den Betrieb nicht erforderlich:
getippter Inhalt kommt über MathLive bereits exakt, kostenlos und sofort, und
Handschrift wird seither **ehrlich als ungelesene Ink gemeldet** statt geraten.
OCR kauft nicht Fähigkeit, sondern Latenz und Preis — und das erst, wenn
Handschrift häufig gelesen werden soll.

## Der Schalter

```text
Flag:     VITE_OCR_ENABLED
Vorgabe:  aus  (Umgebungsvariable nicht gesetzt)
An:       VITE_OCR_ENABLED=1
```

Gelesen wird er an genau zwei Stellen:

| Stelle | Wirkung |
|---|---|
| `src/lib/featureFlags.ts` | `OCR_ENABLED` für den Client |
| `vite.config.ts` | der Dev-Proxy auf `/api/ocr/detect` entsteht nur mit Flag |

Ist das Flag aus, wird **kein** OCR-Modul geladen, **kein** Endpunkt gerufen,
**keine** Rasterung ausgeführt und **kein** OCR-Overlay gerendert. Das ist keine
Zusage, sondern geprüft: `tests/ocr-isolation.test.ts` läuft den Importgraphen
ab den HTML-Einstiegen ab.

## Der Rückweg

1. **Dienst starten.** Ohne laufenden Erkennungsdienst antwortet der Endpunkt
   nicht, und jede Region endet in `failed`.

   ```bash
   npm run ocr:service          # lokaler Fake-Dienst, Port 5273
   ```

   Der Fake erkennt nichts. Er bestätigt nur, dass eine Region angekommen ist —
   jede Antwort trägt `mock: true` und `category: "unknown"`. Ein echter Dienst
   tritt an dieselbe Stelle; der Vertrag `ai-math-tutor-ocr@v1` bleibt.

2. **Client mit Flag starten.**

   ```bash
   VITE_OCR_ENABLED=1 npm run dev
   # oder beides zusammen:
   VITE_OCR_ENABLED=1 npm run dev:all
   ```

3. **Bauen mit Flag**, falls der Pfad in einen Produktionsbau soll:

   ```bash
   VITE_OCR_ENABLED=1 npm run build
   ```

   Dann entsteht ein eigener Chunk für diesen Ordner. Ohne Flag entsteht keiner.

## Die Naht

```text
src/lib/ocrBridge.ts        einzige Ladestelle: dynamischer Import hinter dem Flag
  → OcrLayer.tsx            die gesamte Verdrahtung (bis Auftrag 19 in App.tsx)
```

Zwei Dinge meldet die Ebene an den Canvas zurück, und nur diese zwei:

- `onInkReading` — was über eine Region bekannt ist. Ohne OCR gilt der
  Vorgabewert `unreadInk` aus `src/lib/inkReading.ts`: **jede Region ungelesen**.
- `onEvaluate` — Bitte, den Tutorkontext neu zu bewerten. Ein Lauf ändert die
  Zusammenfassung, nicht die Szene.

## Was beim Pausieren aus diesem Ordner herausgezogen wurde

Nicht gelöscht, sondern an eine Stelle gelegt, die auch ohne OCR gebraucht wird —
Geometrie ist keine Erkennung:

| von | nach | warum |
|---|---|---|
| `ocr-ink.ts` (Geometrie) | `src/lib/ink-regions.ts` | Ink-Regionen braucht der Tutorkontext auch ohne Lesedienst |
| `tutorVisibility.tutorTabsForUnreadInk` | `src/lib/inkReading.ts` | die Aussage „ungelesen" ist der Normalfall, nicht der OCR-Fall |
| `OcrOverlay` (Positionierung, Auge) | `src/components/RegionOverlay.tsx` | eine Darstellung für beide Wege, damit sie nicht auseinanderlaufen |
| `tutorVisibility.tutorTabsForAnnotation` | `ocrTutorTabs.ts` (hier) | das ist umgekehrt reine OCR-Bedeutung |
| `useTutorCanvasContext.inkStateOf` | `ocrInkReading.ts` (hier) | ebenso |

`ocr-ink.ts` reicht die Geometrie unverändert durch und behält nur `OCR_TUNING`
mit den beiden Werten, die einen Dienst voraussetzen (`rasterScale`,
`requestTimeoutMs`). Bestehender Code hier ändert sich dadurch nicht.

## Was sich am Vertrag NICHT geändert hat

`ocr-contract.ts` ist unverändert: `ai-math-tutor-ocr@v1`, derselbe Endpunkt,
dieselben Prüffunktionen, dieselben 226 Zusicherungen auf der Dienstseite.
`tests/ocr-contract.test.ts` läuft weiter mit — pausiert heißt nicht ungeprüft.

Ebenso unverändert bleibt die Wiederandock-Naht des Oracle-Eingabevertrags
(`ai-math-tutor-oracle-input@v1`): `kind = ocr_text | ocr_math`, `source = ocr`,
`recognitionStatus`, `regionId`. Ohne OCR bleiben diese Felder schlicht unbenutzt.

## Was jemand wissen muss, der ihn wieder anschaltet

- **Die Regionsbildung ist nie an echter Handschrift kalibriert worden.** Die
  Werte in `INK_TUNING` stammen aus einer gezeichneten Testszene (159 Striche,
  drei Schriftgrößen). Sie werden sich mit echter Handschrift bewegen.
- **Die Erkennungsqualität ist unbelegt.** Der bisherige Dienst ist ein Fake und
  erkennt nichts; eine Aussage über Trefferquote gibt es nicht und hat es nie
  gegeben.
- **Der Tutortext ändert sich mit.** Sobald eine Region `detected` ist, sagt die
  Zusammenfassung „als Region erkannt, aber noch nicht transkribiert" statt
  „nicht gelesen". Eine echte Transkription setzt dort noch einmal etwas
  anderes ein — dafür braucht `tutor-scene.ts` ein Inhaltsfeld am Ink-Eintrag,
  und das ist eine bewusste Entscheidung, keine Nebenwirkung.
- **Der Standardbau darf dadurch nicht wieder OCR bekommen.** Die Prüfung dafür
  ist `tests/ocr-isolation.test.ts`; sie muss auch nach dem Wiederandocken grün
  bleiben, solange das Flag aus ist.
