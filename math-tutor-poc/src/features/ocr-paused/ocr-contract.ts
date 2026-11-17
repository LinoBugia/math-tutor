/**
 * Datenvertrag zwischen Client und Erkennungsdienst — Projektauftrag 2, §5.
 *
 * Diese Datei ist die EINZIGE Quelle dieser Typen. Der lokale Fake-Service unter
 * `dev-server/ocr-fake-service.ts` importiert sie direkt (Node 22+ streift Typen
 * beim Laden ab), statt sie zu kopieren. Damit kann eine Vertragsaenderung nicht
 * auf einer Seite unbemerkt bleiben — sie bricht sofort den Typecheck.
 *
 * Deshalb gilt hier: kein DOM, kein React, kein Excalidraw. Nur Typen, Konstanten
 * und Pruefungen, die in beiden Laufzeiten gelten.
 *
 * ADDITIVE ERWEITERUNG (Auftrag 15a, 2026-08-21) — die Kennung bleibt `@v1`:
 *   Anfrage:  `OcrRegionRequest.contextFingerprint`
 *   Antwort:  `Detection.sourceStrokeIds`, `.sourceFingerprint`,
 *             `.contextFingerprint`, `.recognition`
 *   neu:      `RecognitionResult`, `RecognitionCandidate`, `RecognitionEngineInfo`,
 *             `RecognitionStatus`, `RecognitionContentType`, `LanguageStatus`
 *   Pruefung: `checkDetection()`, `checkRecognition()`, `effectiveContextFingerprint()`
 *
 * Jedes neue Feld ist optional. Ein Client vor 15a sendet und liest weiter genau
 * das, was er vorher gelesen hat; ein Dienst vor 15a bleibt eine gueltige
 * Detection-only-Antwort. Kein `@v2`, weil eine neue Kennung Client und Host
 * gleichzeitig zum Umbau zwaenge, obwohl keine bestehende Zusage bricht.
 *
 * Diese Datei implementiert KEINE Erkennung. Sie beschreibt nur, was eine echte
 * Erkennung spaeter sagen darf — und was sie nicht behaupten darf.
 */

/** Vertragskennung. Steht in Request UND Response und wird beidseitig geprueft. */
export const OCR_CONTRACT = "ai-math-tutor-ocr@v1";

/** Route des lokalen Dienstes. Der Vite-Dev-Server leitet sie an den Fake-Service weiter. */
export const OCR_DETECT_PATH = "/api/ocr/detect";

/**
 * Standard-Port des lokalen Fake-Service. Nur Entwicklung, nie extern.
 *
 * Bewusst weit weg von 5173: ist Vites Port belegt, wandert Vite auf 5174, 5175
 * und so weiter. Der Dienst duerfte dann genau den Port besetzen, den der
 * Dev-Server als naechstes haben will — und der Proxy zeigte auf sich selbst.
 * Gemessen und deshalb hier festgehalten.
 */
export const OCR_SERVICE_PORT = 5273;

// --- Geometrie -----------------------------------------------------------------

export type Bbox = { x: number; y: number; width: number; height: number };

/**
 * Was der Dienst ueber eine Region aussagt.
 *
 * `unknown` ist fuer M2a der Normalfall: der Fake-Service erkennt nichts, er
 * bestaetigt nur, dass eine Region angekommen ist. Die drei fachlichen Kategorien
 * stehen schon im Vertrag, damit M2b sie fuellen kann, ohne ihn zu aendern.
 */
export type OcrCategory = "handwriting_text" | "handwriting_math" | "other" | "unknown";

/**
 * Lebenslauf einer Annotation im Client.
 *
 * `pending`  — Anfrage laeuft.
 * `detected` — Dienst hat geantwortet, Quelle unveraendert.
 * `stale`    — Quell-Ink hat sich geaendert oder wurde geloescht.
 * `failed`   — Anfrage fehlgeschlagen; die Region bleibt erneut versuchbar.
 */
export type OcrAnnotationStatus = "pending" | "detected" | "stale" | "failed";

// --- Anfrage --------------------------------------------------------------------

/**
 * Das Rasterbild einer Ink-Region.
 *
 * TRANSPORTENTSCHEIDUNG (Auftrag §5.2 verlangt eine, dokumentiert im README):
 * base64 in JSON, nicht `multipart/form-data`.
 *
 * Gruende:
 *   1. Region und Metadaten bleiben ein einziges Dokument — eine Region kann nicht
 *      von ihrer `regionId` oder ihren `sceneBounds` getrennt ankommen.
 *   2. Der Fake-Service kommt ohne Multipart-Parser und damit ohne jede Abhaengigkeit
 *      aus (`node:http` und sonst nichts).
 *   3. Request und Response teilen sich dieselbe Serialisierung; die Typen oben
 *      beschreiben beides vollstaendig.
 *
 * Preis: base64 kostet rund ein Drittel mehr Bytes. Bei Ink-Regionen sind das
 * einige zehn Kilobyte — vertretbar. Wird das spaeter relevant, ist der Wechsel
 * auf Binaertransport auf `ocr-client.ts` und den Dienst begrenzt.
 */
export type OcrRaster = {
  mimeType: "image/png";
  /** Rasterpixel je Szeneneinheit. Fest gewaehlt, unabhaengig von Zoom und Bildschirm. */
  scale: number;
  width: number;
  height: number;
  /** PNG-Bytes als base64, OHNE `data:`-Praefix. */
  base64: string;
};

export type OcrRegionRequest = {
  regionId: string;
  sourceStrokeIds: string[];
  /**
   * Abdruck GENAU der gesendeten Quellstriche. Pflicht, unveraendert seit M2a.
   */
  inkFingerprint: string;
  /**
   * Abdruck derselben Region EINSCHLIESSLICH des Kontext-Halos (§15a.4).
   *
   * `inkFingerprint` sagt „diese Striche"; `contextFingerprint` sagt „diese
   * Striche in genau dieser Nachbarschaft". Erst der zweite Abdruck macht eine
   * Wiederverwendung ehrlich: ein spaeter danebengesetzter Exponent aendert die
   * Quellstriche nicht, aber ihre Bedeutung.
   *
   * Optional und rueckwaertskompatibel. Fehlt das Feld — jeder Client vor 15a —,
   * gilt `inkFingerprint` auch als Kontextabdruck (`effectiveContextFingerprint`).
   * Es wird bewusst KEINE Generation und KEINE Revision in den gemeinsamen
   * Vertrag erfunden: welches Ergebnis veraltet ist, entscheidet allein der
   * Client aus seinen Abdruecken und dem aktuellen Szenenzustand.
   */
  contextFingerprint?: string;
  /** Szenenkoordinaten der gerasterten Flaeche, inklusive Padding. */
  sceneBounds: Bbox;
  raster: OcrRaster;
};

export type DetectRequest = {
  contract: string;
  /** Nur die laufende Entwicklungssitzung. Keine Identitaet, nichts Persistentes. */
  sessionId: string;
  regions: OcrRegionRequest[];
};

// --- Antwort --------------------------------------------------------------------

/**
 * Wie weit die Erkennung einer Detection gekommen ist.
 *
 * `ready`       — es gibt genau eine gueltige, ausgewaehlte Transkription.
 * `unresolved`  — ehrliches Ergebnis ohne hinreichende Transkription.
 * `unsupported` — Inhalt ist fuer diese Engine grundsaetzlich nicht erkennbar.
 * `failed`      — technischer oder Providerfehler.
 *
 * Nur `ready` darf einen ausgewaehlten Kandidaten haben. Die drei anderen sind
 * ausdruecklich KEINE Abstufungen von „fast fertig": sie duerfen Kandidaten zur
 * Diagnose tragen, aber keine Auswahl vortaeuschen.
 */
export type RecognitionStatus = "ready" | "unresolved" | "unsupported" | "failed";

/** Was in `rawContent` steht: Fliesstext oder Roh-LaTeX. */
export type RecognitionContentType = "text" | "latex";

/**
 * Woher die Sprachangabe eines Kandidaten kommt (Routing-Spec §9).
 *
 * Die Reihenfolge ist die Guete der Herkunft, nicht die Reihenfolge einer
 * Pruefung: eine ausdrueckliche Nutzersprache ist etwas anderes als eine aus
 * drei Buchstaben geratene.
 */
export type LanguageStatus =
  | "explicit"
  | "session_prior"
  | "script_only"
  | "model_inferred"
  | "ambiguous"
  | "unknown";

/**
 * Welche Erkennung diesen Kandidaten erzeugt hat.
 *
 * Getrennt von `DetectResponse.engine`: die Antwort nennt den Dienst, der
 * Kandidat nennt das konkrete Modell. Ein Text- und ein Formelmodell koennen im
 * selben Lauf verschiedene Kandidaten fuer dieselbe Ink liefern.
 */
export type RecognitionEngineInfo = {
  name: string;
  version: string;
  model: string;
};

/**
 * Eine moegliche Lesart einer Detection.
 *
 * `rawContent` ist ROH: bei `contentType: "latex"` genau die Ausgabe der Engine,
 * NICHT kanonisiert. Die Kanonisierung (`canonicalizeLatex()` in
 * `math-notation.ts`) bleibt beim Client — sonst gaebe es zwei Stellen mit
 * derselben Verantwortung und irgendwann zwei Ergebnisse.
 *
 * `language` darf `null` sein. Eine kurze Zeichenfolge traegt oft nur ein
 * Schriftsystem und keine Sprache; ein erfundener BCP-47-Wert waere schlechter
 * als gar keiner, weil er im naechsten Schritt wie eine Tatsache aussaehe.
 *
 * `engineScore` ist enginespezifisch und NUR innerhalb derselben Engine- und
 * Modellversion vergleichbar. Zwischen Text- und Formelmodell sagt ein hoeherer
 * Wert nichts; der Vertrag behauptet ausdruecklich keine globale Skala.
 */
export type RecognitionCandidate = {
  candidateId: string;
  contentType: RecognitionContentType;
  rawContent: string;
  script?: string | null;
  language?: string | null;
  languageStatus: LanguageStatus;
  engine: RecognitionEngineInfo;
  engineScore?: number | null;
};

/**
 * Das Erkennungsergebnis einer Detection.
 *
 * Mehrere Kandidaten sind der Normalfall, nicht die Ausnahme: sobald Text- und
 * Formelweg dieselbe Ink beanspruchen, ist die ehrliche Antwort „zwei Lesarten",
 * nicht eine erzwungene.
 */
export type RecognitionResult = {
  status: RecognitionStatus;
  selectedCandidateId?: string | null;
  candidates: RecognitionCandidate[];
};

export type Detection = {
  detectionId: string;
  regionId: string;
  /**
   * Relativ zum Ursprung des gesendeten Rasters, in RASTERPIXELN.
   *
   * Bewusst lokal: der Dienst kennt weder Excalidraw noch Szenenkoordinaten. Die
   * Rueckabbildung besitzt allein der Client (`toSceneBbox`) und ist damit testbar.
   */
  bboxInRegion: Bbox;
  category: OcrCategory;
  /**
   * Rohe Routing-/Detektionsconfidence der Engine.
   *
   * Ausdruecklich KEINE Transkriptionswahrscheinlichkeit und keine ueber Engines
   * hinweg vergleichbare Groesse. Wie sicher eine Lesart ist, steht in
   * `recognition`, nicht hier.
   */
  confidence?: number;

  // --- additiv seit 15a; alle vier optional ------------------------------------

  /**
   * Quellstriche genau dieser Detection.
   *
   * Der Request nennt die Striche einer ganzen Region; eine Region kann mehrere
   * Detections enthalten. Erst dieses Feld bindet eine einzelne Box an ihre Ink
   * und macht sie im Client persistierbar.
   */
  sourceStrokeIds?: string[];
  /** Abdruck genau dieser Quellstriche. Gegenstueck zu `inkFingerprint`. */
  sourceFingerprint?: string;
  /** Abdruck derselben Quelle mit Kontext-Halo. Gegenstueck zu `contextFingerprint`. */
  contextFingerprint?: string;
  /**
   * Die Transkription — oder das ehrliche Eingestaendnis, dass es keine gibt.
   *
   * Fehlt das Feld, ist die Antwort eine reine Detection-Antwort wie vor 15a.
   * Das ist kein Fehler und wird von `checkDetection()` ausdruecklich zugelassen.
   */
  recognition?: RecognitionResult;
};

export type DetectError = { regionId: string; code: string; message: string };

export type DetectResponse = {
  contract: string;
  engine: { name: string; version: string; mock: boolean };
  detections: Detection[];
  errors?: DetectError[];
};

// --- Annotation im Client -------------------------------------------------------

export type OcrAnnotation = {
  id: string;
  sourceStrokeIds: string[];
  inkFingerprint: string;
  /** Zurueckgerechnet in Szenenkoordinaten. Folgt dem Verschieben der Quell-Ink. */
  bbox: Bbox;
  category: OcrCategory;
  status: OcrAnnotationStatus;
  detectionId?: string;
  engine: { name: string; version: string; mock: boolean };
  createdAt: string;
  /** Nur bei `failed`: was schiefging. Wird im Auge angezeigt, nie als Inhalt. */
  error?: { code: string; message: string };
};

// --- Rueckabbildung -------------------------------------------------------------

/**
 * Rasterpixel -> Szenenkoordinaten.
 *
 * Der Ursprung des Rasters ist die linke obere Ecke von `sceneBounds`; `scale`
 * sagt, wie viele Rasterpixel eine Szeneneinheit sind. Mehr braucht es nicht —
 * genau deshalb liefert der Dienst lokale Boxen.
 */
export function toSceneBbox(bboxInRegion: Bbox, sceneBounds: Bbox, scale: number): Bbox {
  return {
    x: sceneBounds.x + bboxInRegion.x / scale,
    y: sceneBounds.y + bboxInRegion.y / scale,
    width: bboxInRegion.width / scale,
    height: bboxInRegion.height / scale,
  };
}

/**
 * Welcher Abdruck die Region samt Kontext bezeichnet.
 *
 * Ein Client vor 15a sendet nur `inkFingerprint`. Dann IST dieser Abdruck der
 * Kontextabdruck — nicht, weil das genau waere, sondern weil ein alter Client
 * keine feinere Aussage gemacht hat und der Dienst ihm keine unterstellen darf.
 * Beide Seiten muessen dieselbe Regel anwenden, sonst haelt eine Seite ein
 * Ergebnis fuer wiederverwendbar, das die andere schon verworfen hat.
 */
export function effectiveContextFingerprint(region: {
  inkFingerprint: string;
  contextFingerprint?: string;
}): string {
  return region.contextFingerprint && region.contextFingerprint.length > 0
    ? region.contextFingerprint
    : region.inkFingerprint;
}

// --- Pruefungen, die beide Seiten teilen ----------------------------------------

export type ContractProblem = { code: string; message: string };

function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function isBbox(value: unknown): value is Bbox {
  const box = value as Partial<Bbox> | null;
  return (
    !!box &&
    isFiniteNumber(box.x) &&
    isFiniteNumber(box.y) &&
    isFiniteNumber(box.width) &&
    isFiniteNumber(box.height)
  );
}

/**
 * Prueft eine einzelne Region. Rueckgabe `null` heisst: in Ordnung.
 *
 * Der Dienst beantwortet eine schlechte Region mit einem Eintrag in `errors`,
 * nicht mit einem Abbruch der ganzen Anfrage — sonst reisst eine kaputte Region
 * alle anderen mit.
 */
export function checkRegion(value: unknown): ContractProblem | null {
  const region = value as Partial<OcrRegionRequest> | null;
  if (!region || typeof region !== "object") {
    return { code: "region_malformed", message: "Region ist kein Objekt." };
  }
  if (typeof region.regionId !== "string" || region.regionId.length === 0) {
    return { code: "region_id_missing", message: "regionId fehlt." };
  }
  if (!Array.isArray(region.sourceStrokeIds) || region.sourceStrokeIds.length === 0) {
    return { code: "source_strokes_missing", message: "sourceStrokeIds ist leer." };
  }
  if (typeof region.inkFingerprint !== "string" || region.inkFingerprint.length === 0) {
    return { code: "fingerprint_missing", message: "inkFingerprint fehlt." };
  }
  /*
   * Additiv seit 15a und deshalb bewusst hier, direkt hinter dem Pflichtabdruck:
   * ein Client vor 15a sendet das Feld nicht, die Pruefung ist fuer ihn ein
   * No-op, und die Reihenfolge aller bisherigen Fehlercodes bleibt unveraendert.
   * Vorhanden heisst aber: benutzbar. Ein leerer Kontextabdruck waere schlimmer
   * als keiner, weil er eine Aussage vortaeuscht.
   */
  if (
    region.contextFingerprint !== undefined &&
    (typeof region.contextFingerprint !== "string" || region.contextFingerprint.length === 0)
  ) {
    return { code: "context_fingerprint_invalid", message: "contextFingerprint ist leer." };
  }
  if (!isBbox(region.sceneBounds)) {
    return { code: "scene_bounds_invalid", message: "sceneBounds ist unvollstaendig." };
  }

  const raster = region.raster;
  if (!raster || typeof raster !== "object") {
    return { code: "raster_missing", message: "raster fehlt." };
  }
  if (raster.mimeType !== "image/png") {
    return { code: "media_type_unsupported", message: `mimeType ${String(raster.mimeType)} wird nicht unterstuetzt.` };
  }
  if (!isFiniteNumber(raster.scale) || raster.scale <= 0) {
    return { code: "raster_scale_invalid", message: "raster.scale muss > 0 sein." };
  }
  if (!isFiniteNumber(raster.width) || !isFiniteNumber(raster.height) || raster.width < 1 || raster.height < 1) {
    return { code: "raster_size_invalid", message: "raster.width/height sind ungueltig." };
  }
  if (typeof raster.base64 !== "string" || raster.base64.length === 0) {
    return { code: "raster_empty", message: "raster.base64 ist leer." };
  }
  return null;
}

export type DetectRequestCheck =
  | { ok: true; request: DetectRequest }
  | { ok: false; problem: ContractProblem };

/** Prueft den Umschlag der Anfrage: Vertragsversion, Sitzung, Regionsliste. */
export function checkDetectRequest(value: unknown): DetectRequestCheck {
  const request = value as Partial<DetectRequest> | null;
  if (!request || typeof request !== "object") {
    return { ok: false, problem: { code: "body_malformed", message: "Body ist kein JSON-Objekt." } };
  }
  if (request.contract !== OCR_CONTRACT) {
    return {
      ok: false,
      problem: {
        code: "contract_mismatch",
        message: `Erwartet ${OCR_CONTRACT}, erhalten ${String(request.contract)}.`,
      },
    };
  }
  if (typeof request.sessionId !== "string" || request.sessionId.length === 0) {
    return { ok: false, problem: { code: "session_missing", message: "sessionId fehlt." } };
  }
  if (!Array.isArray(request.regions)) {
    return { ok: false, problem: { code: "regions_missing", message: "regions ist keine Liste." } };
  }
  return { ok: true, request: request as DetectRequest };
}

// --- Fachpruefung der Erkennung (additiv seit 15a) ------------------------------

/*
 * Die Regeln unten sind der einzige Grund, warum Recognition-Felder ueberhaupt in
 * den Vertrag durften. Ohne sie koennte eine Engine „ready" behaupten und dabei
 * auf nichts zeigen, oder zu einer Formel einen Textkandidaten auswaehlen — und
 * der Tutor hielte das Ergebnis fuer eine mathematische Tatsache.
 *
 * Sie stehen hier und nicht im Client-UI, weil Client UND Host dieselbe Pruefung
 * brauchen: der Host darf so etwas nicht senden, der Client darf es nicht
 * annehmen. `app/contracts/ocr_v1.py` spiegelt diese Reihenfolge Schritt fuer
 * Schritt.
 */

const RECOGNITION_STATUS = new Set<string>(["ready", "unresolved", "unsupported", "failed"]);
const CONTENT_TYPES = new Set<string>(["text", "latex"]);
const LANGUAGE_STATUS = new Set<string>([
  "explicit",
  "session_prior",
  "script_only",
  "model_inferred",
  "ambiguous",
  "unknown",
]);
const CATEGORIES = new Set<string>(["handwriting_text", "handwriting_math", "other", "unknown"]);

function isNonEmptyString(value: unknown): value is string {
  return typeof value === "string" && value.length > 0;
}

/** `undefined` und `null` sind erlaubt; ein leerer String ist es nicht. */
function isOptionalText(value: unknown): boolean {
  return value === undefined || value === null || isNonEmptyString(value);
}

/** `undefined` und `null` sind erlaubt; unendlich und NaN sind es nicht. */
function isOptionalScore(value: unknown): boolean {
  return value === undefined || value === null || isFiniteNumber(value);
}

function checkCandidate(value: unknown): ContractProblem | null {
  const candidate = value as Partial<RecognitionCandidate> | null;
  if (!candidate || typeof candidate !== "object") {
    return { code: "candidate_malformed", message: "Kandidat ist kein Objekt." };
  }
  if (!isNonEmptyString(candidate.candidateId)) {
    return { code: "candidate_id_missing", message: "candidateId fehlt." };
  }
  if (!CONTENT_TYPES.has(String(candidate.contentType))) {
    return { code: "candidate_content_type_invalid", message: "contentType ist unbekannt." };
  }
  if (typeof candidate.rawContent !== "string") {
    return { code: "candidate_content_invalid", message: "rawContent ist kein Text." };
  }
  if (!isOptionalText(candidate.script)) {
    return { code: "candidate_script_invalid", message: "script ist leer." };
  }
  if (!isOptionalText(candidate.language)) {
    // `null` heisst „unbekannt" und ist ausdruecklich erlaubt. Ein leerer String
    // waere ein vorgetaeuschter Sprachwert.
    return { code: "candidate_language_invalid", message: "language ist leer." };
  }
  if (!LANGUAGE_STATUS.has(String(candidate.languageStatus))) {
    return { code: "candidate_language_status_invalid", message: "languageStatus ist unbekannt." };
  }
  const engine = candidate.engine as Partial<RecognitionEngineInfo> | null | undefined;
  if (
    !engine ||
    typeof engine !== "object" ||
    !isNonEmptyString(engine.name) ||
    !isNonEmptyString(engine.version) ||
    !isNonEmptyString(engine.model)
  ) {
    return { code: "candidate_engine_invalid", message: "engine ist unvollstaendig." };
  }
  if (!isOptionalScore(candidate.engineScore)) {
    return { code: "candidate_score_invalid", message: "engineScore ist keine endliche Zahl." };
  }
  return null;
}

/**
 * Prueft ein Erkennungsergebnis gegen die Kategorie seiner Detection.
 *
 * Die Kategorie ist Teil der Pruefung, weil beide zusammen erst eine Aussage
 * ergeben: `handwriting_math` mit ausgewaehltem Textkandidaten ist kein
 * Grenzfall, sondern ein Widerspruch.
 */
export function checkRecognition(value: unknown, category: OcrCategory): ContractProblem | null {
  const recognition = value as Partial<RecognitionResult> | null;
  if (!recognition || typeof recognition !== "object") {
    return { code: "recognition_malformed", message: "recognition ist kein Objekt." };
  }
  if (!RECOGNITION_STATUS.has(String(recognition.status))) {
    return { code: "recognition_status_invalid", message: "status ist unbekannt." };
  }
  if (!Array.isArray(recognition.candidates)) {
    return { code: "candidates_missing", message: "candidates ist keine Liste." };
  }

  const seen = new Set<string>();
  for (const candidate of recognition.candidates) {
    const problem = checkCandidate(candidate);
    if (problem) return problem;
    const id = (candidate as RecognitionCandidate).candidateId;
    if (seen.has(id)) {
      return { code: "candidate_duplicate", message: "candidateId kommt mehrfach vor." };
    }
    seen.add(id);
  }

  const selectedId = recognition.selectedCandidateId;
  const hasSelection = selectedId !== undefined && selectedId !== null;
  if (hasSelection) {
    if (!isNonEmptyString(selectedId)) {
      return { code: "recognition_selection_invalid", message: "selectedCandidateId ist leer." };
    }
    if (!seen.has(selectedId)) {
      return {
        code: "recognition_selection_unknown",
        message: "selectedCandidateId zeigt auf keinen Kandidaten.",
      };
    }
  }

  if (recognition.status !== "ready") {
    /*
     * `unresolved`, `unsupported` und `failed` duerfen Kandidaten zur Diagnose
     * tragen — aber keine Auswahl. Sonst waere die Auswahl im Client verwertbar
     * und der Status nur Dekoration.
     */
    if (hasSelection) {
      return {
        code: "recognition_selection_forbidden",
        message: "Nur status ready darf einen Kandidaten auswaehlen.",
      };
    }
    return null;
  }

  /*
   * `other` ist positiv erkannter Nicht-Text/Nicht-Mathe-Inhalt, `unknown` ist
   * eine fehlende Entscheidung. Beide duerfen Kandidaten tragen, aber keine
   * fertige Transkription behaupten. Fuer `unknown` ist das die ausdrueckliche
   * konservative Festlegung von v1 (15a §6): erst wenn ein nachgelagerter
   * Validator die Kategorie belegt auf Text oder Mathe setzt, darf ausgewaehlt
   * werden.
   */
  if (category === "other" || category === "unknown") {
    return {
      code: "recognition_category_unsupported",
      message: `Kategorie ${category} darf keine fertige Transkription auswaehlen.`,
    };
  }
  if (!hasSelection) {
    return {
      code: "recognition_selection_missing",
      message: "status ready ohne selectedCandidateId.",
    };
  }

  const selected = (recognition.candidates as RecognitionCandidate[]).find(
    (candidate) => candidate.candidateId === selectedId,
  ) as RecognitionCandidate;
  if (selected.rawContent.trim().length === 0) {
    // Leerraum ist keine Transkription. Ohne diese Zeile waere „ready" mit einem
    // Leerzeichen ein gueltiges Ergebnis.
    return {
      code: "recognition_selected_empty",
      message: "Ausgewaehlter Kandidat hat keinen Inhalt.",
    };
  }
  const erwartet: RecognitionContentType = category === "handwriting_math" ? "latex" : "text";
  if (selected.contentType !== erwartet) {
    return {
      code: "recognition_category_mismatch",
      message: `Kategorie ${category} verlangt contentType ${erwartet}.`,
    };
  }
  return null;
}

/**
 * Prueft eine einzelne Detection.
 *
 * Fehlen die additiven Felder vollstaendig, ist die Detection eine gueltige
 * Detection-only-Antwort wie vor 15a — das ist der Normalfall des Fake-Dienstes
 * und ausdruecklich kein Fehler.
 */
export function checkDetection(value: unknown): ContractProblem | null {
  const detection = value as Partial<Detection> | null;
  if (!detection || typeof detection !== "object") {
    return { code: "detection_malformed", message: "Detection ist kein Objekt." };
  }
  if (!isNonEmptyString(detection.detectionId)) {
    return { code: "detection_id_missing", message: "detectionId fehlt." };
  }
  if (!isNonEmptyString(detection.regionId)) {
    return { code: "detection_region_missing", message: "regionId fehlt." };
  }
  if (!isBbox(detection.bboxInRegion)) {
    return { code: "bbox_in_region_invalid", message: "bboxInRegion ist unvollstaendig." };
  }
  if (!CATEGORIES.has(String(detection.category))) {
    return { code: "detection_category_invalid", message: "category ist unbekannt." };
  }
  if (!isOptionalScore(detection.confidence)) {
    return { code: "confidence_invalid", message: "confidence ist keine endliche Zahl." };
  }
  if (detection.sourceStrokeIds !== undefined) {
    const ids = detection.sourceStrokeIds;
    /*
     * IDs nicht leer, innerhalb einer Detection eindeutig — §6. Reihenfolge
     * (Liste? -> leer? -> jedes Element gueltig? -> Duplikate?) haelt jede
     * Pruefung auf bereits garantiert wohlgeformten Daten: `new Set(ids)` liefe
     * auf fehlenden oder falsch typisierten Elementen sonst ins Leere.
     */
    if (
      !Array.isArray(ids) ||
      ids.length === 0 ||
      !ids.every((id) => isNonEmptyString(id)) ||
      new Set(ids).size !== ids.length
    ) {
      return { code: "source_stroke_ids_invalid", message: "sourceStrokeIds ist ungueltig." };
    }
  }
  if (detection.sourceFingerprint !== undefined && !isNonEmptyString(detection.sourceFingerprint)) {
    return { code: "source_fingerprint_invalid", message: "sourceFingerprint ist leer." };
  }
  if (
    detection.contextFingerprint !== undefined &&
    !isNonEmptyString(detection.contextFingerprint)
  ) {
    return { code: "context_fingerprint_invalid", message: "contextFingerprint ist leer." };
  }
  if (detection.recognition !== undefined) {
    return checkRecognition(detection.recognition, detection.category as OcrCategory);
  }
  return null;
}

/**
 * Gegenprobe auf der Client-Seite: antwortet der Dienst im selben Vertrag?
 *
 * Seit 15a wird zusaetzlich jede Detection fachlich geprueft. Ein Verstoss macht
 * die GANZE Antwort ungueltig, nicht nur eine Detection — anders als bei den
 * Regionen der Anfrage. Der Grund ist nicht Strenge um ihrer selbst willen:
 * Regionsfehler entstehen aus fremden Eingaben und muessen einzeln ueberlebbar
 * sein, eine widerspruechliche Detection dagegen ist ein Fehler des Dienstes.
 * Waehlte der Client hier einzelne Detections aus, wuerde er einen kaputten
 * Dienst stillschweigend zurechtruecken und der Fehler bliebe unentdeckt.
 * Ein `OcrRequestError` laesst die betroffenen Regionen erneut versuchbar.
 */
export function checkDetectResponse(value: unknown): ContractProblem | null {
  const response = value as Partial<DetectResponse> | null;
  if (!response || typeof response !== "object") {
    return { code: "response_malformed", message: "Antwort ist kein JSON-Objekt." };
  }
  if (response.contract !== OCR_CONTRACT) {
    return {
      code: "contract_mismatch",
      message: `Antwort meldet ${String(response.contract)}, erwartet ${OCR_CONTRACT}.`,
    };
  }
  if (!response.engine || typeof response.engine.name !== "string") {
    return { code: "engine_missing", message: "engine fehlt in der Antwort." };
  }
  if (!Array.isArray(response.detections)) {
    return { code: "detections_missing", message: "detections ist keine Liste." };
  }
  for (const detection of response.detections) {
    const problem = checkDetection(detection);
    if (problem) return problem;
  }
  return null;
}
