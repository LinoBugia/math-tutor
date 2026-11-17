/**
 * `ocr-contract.ts` — Prüfungen des Vertrags selbst, Auftrag 15a.
 *
 * Bis 15a hatten `checkRegion()`, `checkDetectRequest()` und
 * `checkDetectResponse()` keine eigenen Unit-Tests; sie liefen nur indirekt
 * über den Fake-Dienst und `useOcr.ts` mit. Die additive Recognition-Erweiterung
 * bringt Fachinvarianten (§6 des Auftrags) mit, die falsch herum genauso
 * gefährlich wären wie gar keine Prüfung — deshalb jetzt direkt getestet, hier
 * UND als Parität in `tutor-intelligence-host/tests/contract/test_ocr_v1_parity.py`.
 *
 * `RUNDREISE_FIXTURE` unten ist absichtlich inhaltlich bytegleich zu
 * `tutor-intelligence-host/tests/fixtures/ocr_recognition_ready_response.json`
 * — kein Dateiimport über die Ordnergrenze (die Arbeitsbereiche bleiben
 * unabhängig ausführbar), sondern zwei von Hand synchron gehaltene Kopien.
 * Dass beide Sprachen dasselbe Dokument unabhängig voneinander akzeptieren, ist
 * der TypeScript-↔-Python-Rückrechnungsnachweis aus Auftrag 15a §7.3.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  checkDetectResponse,
  checkDetection,
  checkRecognition,
  checkRegion,
  effectiveContextFingerprint,
  type Detection,
  type DetectResponse,
  type RecognitionCandidate,
  type RecognitionResult,
} from "../src/features/ocr-paused/ocr-contract.ts";

// --- Bausteine --------------------------------------------------------------

function region(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    regionId: "region-1",
    sourceStrokeIds: ["stroke-a"],
    inkFingerprint: "fp-ink",
    sceneBounds: { x: 0, y: 0, width: 20, height: 10 },
    raster: { mimeType: "image/png", scale: 2, width: 40, height: 20, base64: "AAAA" },
    ...overrides,
  };
}

function candidate(overrides: Partial<RecognitionCandidate> = {}): RecognitionCandidate {
  return {
    candidateId: "cand-1",
    contentType: "text",
    rawContent: "Beispieltext",
    script: "Latin",
    language: "de",
    languageStatus: "session_prior",
    engine: { name: "paddleocr", version: "3.0", model: "latin_PP-OCRv5_mobile_rec" },
    engineScore: 0.9,
    ...overrides,
  };
}

function recognition(overrides: Partial<RecognitionResult> = {}): RecognitionResult {
  return {
    status: "ready",
    selectedCandidateId: "cand-1",
    candidates: [candidate()],
    ...overrides,
  };
}

function detection(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    detectionId: "det-1",
    regionId: "region-1",
    bboxInRegion: { x: 6, y: 6, width: 10, height: 10 },
    category: "unknown",
    ...overrides,
  };
}

// --- Kontextabdruck (Pflichtfall 1) ------------------------------------------

test("checkRegion: alte Region ohne contextFingerprint bleibt gueltig", () => {
  const r = region();
  assert.ok(!("contextFingerprint" in r));
  assert.equal(checkRegion(r), null);
});

test("checkRegion: neue Region mit contextFingerprint ist gueltig", () => {
  assert.equal(checkRegion(region({ contextFingerprint: "fp-ctx" })), null);
});

test("checkRegion: leerer contextFingerprint wird abgewiesen", () => {
  const problem = checkRegion(region({ contextFingerprint: "" }));
  assert.equal(problem?.code, "context_fingerprint_invalid");
});

test("checkRegion: Pruefreihenfolge bleibt hinter dem Pflichtabdruck", () => {
  const problem = checkRegion(region({ inkFingerprint: "", contextFingerprint: "" }));
  assert.equal(problem?.code, "fingerprint_missing");
});

test("effectiveContextFingerprint: alter Client faellt auf inkFingerprint zurueck", () => {
  assert.equal(effectiveContextFingerprint({ inkFingerprint: "fp-only" }), "fp-only");
});

test("effectiveContextFingerprint: neuer Client nutzt contextFingerprint", () => {
  assert.equal(
    effectiveContextFingerprint({ inkFingerprint: "fp-src", contextFingerprint: "fp-ctx" }),
    "fp-ctx",
  );
});

// --- Detection ohne additive Felder bleibt gueltig (Pflichtfall 2) ----------

test("checkDetection: reine Detection-Antwort wie vor 15a bleibt gueltig", () => {
  assert.equal(checkDetection(detection()), null);
});

// --- Recognition-Fachinvarianten (Auftrag 15a §6) ----------------------------

test("checkRecognition: math ready mit latex-Kandidat ist gueltig", () => {
  const r = recognition({ candidates: [candidate({ contentType: "latex", rawContent: "x^2" })] });
  assert.equal(checkRecognition(r, "handwriting_math"), null);
});

test("checkRecognition: text ready mit text-Kandidat ist gueltig", () => {
  assert.equal(checkRecognition(recognition(), "handwriting_text"), null);
});

test("checkRecognition: math ready mit Textkandidat wird abgewiesen (Pflichtfall 8)", () => {
  const problem = checkRecognition(recognition(), "handwriting_math");
  assert.equal(problem?.code, "recognition_category_mismatch");
});

test("checkRecognition: text ready mit LaTeX-Kandidat wird abgewiesen (Pflichtfall 8)", () => {
  const r = recognition({ candidates: [candidate({ contentType: "latex", rawContent: "x^2" })] });
  const problem = checkRecognition(r, "handwriting_text");
  assert.equal(problem?.code, "recognition_category_mismatch");
});

test("checkRecognition: ready ohne Kandidat wird abgewiesen (Pflichtfall 7)", () => {
  const r = recognition({ selectedCandidateId: null });
  const problem = checkRecognition(r, "handwriting_text");
  assert.equal(problem?.code, "recognition_selection_missing");
});

test("checkRecognition: ungueltige Candidate-Referenz wird abgewiesen (Pflichtfall 6)", () => {
  const r = recognition({ selectedCandidateId: "nicht-vorhanden" });
  const problem = checkRecognition(r, "handwriting_text");
  assert.equal(problem?.code, "recognition_selection_unknown");
});

for (const status of ["unresolved", "unsupported", "failed"] as const) {
  test(`checkRecognition: ${status} mit Auswahl wird abgewiesen`, () => {
    const r = recognition({ status, selectedCandidateId: "cand-1" });
    const problem = checkRecognition(r, "handwriting_text");
    assert.equal(problem?.code, "recognition_selection_forbidden");
  });

  test(`checkRecognition: ${status} ohne Auswahl ist gueltig`, () => {
    const r = recognition({ status, selectedCandidateId: null });
    assert.equal(checkRecognition(r, "handwriting_math"), null);
  });
}

for (const category of ["other", "unknown"] as const) {
  test(`checkRecognition: ${category} darf nicht ready selektieren`, () => {
    const problem = checkRecognition(recognition(), category);
    assert.equal(problem?.code, "recognition_category_unsupported");
  });
}

test("checkRecognition: unknown darf Text- und LaTeX-Kandidaten ohne Auswahl tragen", () => {
  const r = recognition({
    status: "unresolved",
    selectedCandidateId: null,
    candidates: [
      candidate({ candidateId: "cand-1", contentType: "text" }),
      candidate({ candidateId: "cand-2", contentType: "latex", rawContent: "x^2" }),
    ],
  });
  assert.equal(checkRecognition(r, "unknown"), null);
});

test("checkRecognition: leerer ausgewaehlter Kandidat wird abgewiesen", () => {
  const r = recognition({ candidates: [candidate({ rawContent: "   " })] });
  const problem = checkRecognition(r, "handwriting_text");
  assert.equal(problem?.code, "recognition_selected_empty");
});

test("checkRecognition: doppelte candidateId wird abgewiesen", () => {
  const r = recognition({
    candidates: [candidate({ candidateId: "cand-1" }), candidate({ candidateId: "cand-1" })],
  });
  const problem = checkRecognition(r, "unknown");
  assert.equal(problem?.code, "candidate_duplicate");
});

for (const score of [Infinity, -Infinity, NaN]) {
  test(`checkRecognition: engineScore ${score} wird abgewiesen (Pflichtfall 9)`, () => {
    const r = recognition({ candidates: [candidate({ engineScore: score })] });
    const problem = checkRecognition(r, "handwriting_text");
    assert.equal(problem?.code, "candidate_score_invalid");
  });
}

for (const confidence of [Infinity, -Infinity, NaN]) {
  test(`checkDetection: confidence ${confidence} wird abgewiesen (Pflichtfall 9)`, () => {
    const problem = checkDetection(detection({ confidence }));
    assert.equal(problem?.code, "confidence_invalid");
  });
}

test("checkDetection: leere sourceStrokeIds werden abgewiesen", () => {
  /*
   * §6: IDs nicht leer — `sourceStrokeIds: []` behauptet eine Quellzuordnung,
   * ohne eine zu nennen. Anders als eine fehlende Angabe (das Feld ist optional).
   */
  const problem = checkDetection(detection({ sourceStrokeIds: [] }));
  assert.equal(problem?.code, "source_stroke_ids_invalid");
});

test("checkDetection: doppelte sourceStrokeIds werden abgewiesen", () => {
  // §6: IDs innerhalb einer Detection eindeutig.
  const problem = checkDetection(detection({ sourceStrokeIds: ["stroke-1", "stroke-1"] }));
  assert.equal(problem?.code, "source_stroke_ids_invalid");
});

test("checkDetection: eindeutige sourceStrokeIds bleiben gueltig", () => {
  assert.equal(checkDetection(detection({ sourceStrokeIds: ["stroke-1", "stroke-2"] })), null);
});

test("checkDetection: eine kaputte Detection reisst checkDetectResponse als Ganzes", () => {
  /*
   * Anders als bei Regionen der Anfrage (Teilfehler bleiben isoliert) ist eine
   * widersprüchliche Detection ein Fehler des Dienstes, nicht der Eingabe — die
   * GANZE Antwort ist dann verworfen. Vgl. Docstring an `checkDetectResponse()`.
   */
  const response: DetectResponse = {
    contract: "ai-math-tutor-ocr@v1",
    engine: { name: "host-mock-detector", version: "v1", mock: true },
    detections: [
      detection() as unknown as Detection,
      detection({
        detectionId: "det-2",
        category: "handwriting_math",
        recognition: recognition(), // Text-Kandidat bei Math-Kategorie
      }) as unknown as Detection,
    ],
  };
  const problem = checkDetectResponse(response);
  assert.equal(problem?.code, "recognition_category_mismatch");
});

// --- Rueckrechnungsnachweis TypeScript <-> Python (Pflichtfall 3, §7.11) ----

/**
 * Inhaltlich bytegleich zu
 * `tutor-intelligence-host/tests/fixtures/ocr_recognition_ready_response.json`.
 * Aendert sich die additive Form, muessen beide Kopien von Hand nachgezogen
 * werden — wie schon `ocr-contract.ts` und `ocr_v1.py` selbst.
 */
const RUNDREISE_FIXTURE: DetectResponse = {
  contract: "ai-math-tutor-ocr@v1",
  engine: { name: "host-mock-detector", version: "v1", mock: true },
  detections: [
    {
      detectionId: "det-math-1",
      regionId: "region-1",
      bboxInRegion: { x: 6, y: 6, width: 200, height: 60 },
      category: "handwriting_math",
      confidence: 0.82,
      sourceStrokeIds: ["stroke-1", "stroke-2"],
      sourceFingerprint: "fp-src-1",
      contextFingerprint: "fp-ctx-1",
      recognition: {
        status: "ready",
        selectedCandidateId: "cand-1",
        candidates: [
          {
            candidateId: "cand-1",
            contentType: "latex",
            rawContent: "\\frac{a}{b}",
            languageStatus: "unknown",
            engine: { name: "paddleocr", version: "3.0", model: "PP-FormulaNet-S" },
            engineScore: 0.91,
          },
        ],
      },
    },
    {
      detectionId: "det-text-1",
      regionId: "region-2",
      bboxInRegion: { x: 6, y: 6, width: 150, height: 40 },
      category: "handwriting_text",
      sourceStrokeIds: ["stroke-3"],
      sourceFingerprint: "fp-src-2",
      contextFingerprint: "fp-ctx-2",
      recognition: {
        status: "ready",
        selectedCandidateId: "cand-2",
        candidates: [
          {
            candidateId: "cand-2",
            contentType: "text",
            rawContent: "Bestimme die Nullstellen",
            script: "Latin",
            language: "de",
            languageStatus: "session_prior",
            engine: { name: "paddleocr", version: "3.0", model: "latin_PP-OCRv5_mobile_rec" },
            engineScore: 0.94,
          },
        ],
      },
    },
    {
      detectionId: "det-unknown-1",
      regionId: "region-3",
      bboxInRegion: { x: 6, y: 6, width: 90, height: 30 },
      category: "unknown",
      recognition: { status: "unresolved", candidates: [] },
    },
  ],
};

test("checkDetectResponse: das Python-Golden-Dokument ist auch hier gueltig", () => {
  assert.equal(checkDetectResponse(RUNDREISE_FIXTURE), null);
});

test("checkDetectResponse: legacy Detection-only-Antwort bleibt gueltig (Pflichtfall 2)", () => {
  const response: DetectResponse = {
    contract: "ai-math-tutor-ocr@v1",
    engine: { name: "local-fake-detector", version: "v1", mock: true },
    detections: [
      { detectionId: "det-1", regionId: "region-1", bboxInRegion: { x: 6, y: 6, width: 10, height: 10 }, category: "unknown" },
    ],
  };
  assert.equal(checkDetectResponse(response), null);
});
