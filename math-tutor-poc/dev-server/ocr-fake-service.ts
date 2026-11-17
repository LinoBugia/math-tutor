/**
 * Lokaler Fake-Erkennungsdienst — Projektauftrag 2, §7.
 *
 * Er erkennt NICHTS. Er beweist die Wege: Vertrag, Upload, Rasterqualitaet,
 * Fehlerpfade und die Koordinatenrueckrechnung im Client. Jede Antwort traegt
 * `mock: true` und `category: "unknown"`; Felder fuer Text oder LaTeX gibt es
 * hier bewusst nicht, damit auch versehentlich keine erfundene Transkription
 * entstehen kann.
 *
 * Keine Abhaengigkeiten: nur `node:http`. Die Vertragstypen kommen aus dem
 * Client-Quellbaum — nicht kopiert, sondern importiert. Node streift die Typen
 * beim Laden ab (stabil seit Node 22.18).
 *
 * Start:  npm run ocr:service
 * Optionen (Entwicklung):
 *   OCR_FAKE_PORT=5174          Port
 *   OCR_FAKE_SIMULATE=error     jede Anfrage antwortet mit HTTP 503
 *   OCR_FAKE_SIMULATE=timeout   jede Anfrage bleibt unbeantwortet
 *   OCR_FAKE_DELAY_MS=800       kuenstliche Verzoegerung
 * Dieselben Schalter je Anfrage ueber die Query:  ?simulate=error|timeout&delay=800
 */
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import {
  OCR_CONTRACT,
  OCR_DETECT_PATH,
  OCR_SERVICE_PORT,
  checkDetectRequest,
  checkRegion,
  type Detection,
  type DetectError,
  type DetectResponse,
  type OcrRegionRequest,
} from "../src/features/ocr-paused/ocr-contract.ts";

/** Kennung des Dienstes. Landet unveraendert in jeder Annotation im Client. */
const ENGINE = { name: "local-fake-detector", version: "v1", mock: true } as const;

/**
 * Wie weit die Mock-Box vom Rand des gesendeten Rasters einrueckt, in Rasterpixeln.
 *
 * Fest dokumentierter Testparameter (Auftrag §7 erlaubt genau das). Er ist mit
 * Absicht nicht 0: so ist die Rueckrechnung im Client eine echte Rechnung
 * (`x / scale`) und kein Gleichsetzen — ein Vorzeichen- oder Skalierungsfehler
 * faellt dadurch sofort auf.
 */
const MOCK_INSET_PX = 6;

/** Groesse, ab der eine Region als zu gross abgelehnt wird. Schuetzt vor Unfaellen. */
const MAX_RASTER_BYTES = 8 * 1024 * 1024;

const PNG_MAGIC = Buffer.from([0x89, 0x50, 0x4e, 0x47]);

const port = Number(process.env.OCR_FAKE_PORT ?? OCR_SERVICE_PORT);
const defaultSimulate = process.env.OCR_FAKE_SIMULATE ?? "";
const defaultDelay = Number(process.env.OCR_FAKE_DELAY_MS ?? 0);

let requestCounter = 0;

function readBody(request: IncomingMessage): Promise<string> {
  return new Promise((resolve, reject) => {
    const chunks: Buffer[] = [];
    let size = 0;
    request.on("data", (chunk: Buffer) => {
      size += chunk.length;
      if (size > MAX_RASTER_BYTES * 2) {
        reject(new Error("Body zu gross."));
        request.destroy();
        return;
      }
      chunks.push(chunk);
    });
    request.on("end", () => resolve(Buffer.concat(chunks).toString("utf8")));
    request.on("error", reject);
  });
}

function sendJson(response: ServerResponse, status: number, body: unknown): void {
  const text = JSON.stringify(body);
  response.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store",
  });
  response.end(text);
}

/**
 * Prueft, ob das mitgeschickte base64 wirklich ein PNG ist.
 *
 * Der Vertrag sagt `image/png`; ohne diese Probe wuerde der Dienst auch eine
 * leere oder falsch kodierte Nutzlast als gueltige Region durchwinken — genau der
 * Fehler, den M2a aufdecken soll, bevor eine echte Engine daran scheitert.
 */
function checkPngPayload(region: OcrRegionRequest): DetectError | null {
  let bytes: Buffer;
  try {
    bytes = Buffer.from(region.raster.base64, "base64");
  } catch {
    return { regionId: region.regionId, code: "raster_undecodable", message: "base64 laesst sich nicht dekodieren." };
  }
  if (bytes.length === 0) {
    return { regionId: region.regionId, code: "raster_empty", message: "Raster enthaelt keine Bytes." };
  }
  if (bytes.length > MAX_RASTER_BYTES) {
    return { regionId: region.regionId, code: "raster_too_large", message: `Raster ist ${bytes.length} Bytes gross.` };
  }
  if (!bytes.subarray(0, 4).equals(PNG_MAGIC)) {
    return { regionId: region.regionId, code: "raster_not_png", message: "Bytes beginnen nicht mit der PNG-Signatur." };
  }
  return null;
}

/**
 * Die „Erkennung": eine Box je gueltiger Region, abgeleitet aus den Bildmassen.
 * Kategorie bleibt `unknown` — der Dienst behauptet nichts ueber den Inhalt.
 */
function detectionFor(region: OcrRegionRequest, index: number): Detection {
  const { width, height } = region.raster;
  const inset = Math.min(MOCK_INSET_PX, Math.floor(width / 4), Math.floor(height / 4));

  return {
    detectionId: `det_${requestCounter}_${index}`,
    regionId: region.regionId,
    bboxInRegion: {
      x: inset,
      y: inset,
      width: Math.max(1, width - inset * 2),
      height: Math.max(1, height - inset * 2),
    },
    category: "unknown",
  };
}

async function handleDetect(request: IncomingMessage, response: ServerResponse, query: URLSearchParams): Promise<void> {
  const simulate = query.get("simulate") ?? defaultSimulate;
  const delay = Number(query.get("delay") ?? defaultDelay);

  if (simulate === "timeout") {
    // Bewusst keine Antwort: der Client muss selbst abbrechen. Nach einer Minute
    // faellt die Verbindung trotzdem, sonst sammelt der Dienst offene Sockets.
    console.log("  -> simuliertes Timeout: keine Antwort");
    setTimeout(() => response.destroy(), 60_000).unref();
    return;
  }
  if (delay > 0) await new Promise((resolve) => setTimeout(resolve, delay));
  if (simulate === "error") {
    console.log("  -> simulierter Dienstfehler (503)");
    sendJson(response, 503, { error: "simulated_failure", message: "Dev-Option OCR_FAKE_SIMULATE=error" });
    return;
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(await readBody(request));
  } catch (caught) {
    sendJson(response, 400, { error: "body_unparsable", message: String(caught) });
    return;
  }

  const check = checkDetectRequest(parsed);
  if (!check.ok) {
    console.log(`  -> abgelehnt: ${check.problem.code} — ${check.problem.message}`);
    sendJson(response, 400, { error: check.problem.code, message: check.problem.message });
    return;
  }

  requestCounter += 1;
  const detections: Detection[] = [];
  const errors: DetectError[] = [];
  const seen = new Set<string>();

  check.request.regions.forEach((region, index) => {
    const problem = checkRegion(region);
    if (problem) {
      errors.push({ regionId: (region as OcrRegionRequest)?.regionId ?? `#${index}`, ...problem });
      return;
    }
    if (seen.has(region.regionId)) {
      errors.push({ regionId: region.regionId, code: "region_duplicate", message: "regionId kommt mehrfach vor." });
      return;
    }
    seen.add(region.regionId);

    const media = checkPngPayload(region);
    if (media) {
      errors.push(media);
      return;
    }
    detections.push(detectionFor(region, index));
  });

  const body: DetectResponse = {
    contract: OCR_CONTRACT,
    engine: { ...ENGINE },
    detections,
    ...(errors.length ? { errors } : {}),
  };

  console.log(
    `  -> Anfrage #${requestCounter}: ${check.request.regions.length} Region(en), ` +
      `${detections.length} Detection(s), ${errors.length} Fehler` +
      check.request.regions
        .map((region) => `\n     ${region.regionId} ${region.raster.width}x${region.raster.height}px ` +
          `@${region.raster.scale}x, ${region.sourceStrokeIds.length} Stroke(s), ` +
          `${Math.round((region.raster.base64.length * 3) / 4 / 1024)} kB`)
        .join(""),
  );

  sendJson(response, 200, body);
}

const server = createServer((request, response) => {
  const url = new URL(request.url ?? "/", `http://localhost:${port}`);
  console.log(`${request.method} ${url.pathname}${url.search}`);

  if (url.pathname === "/health") {
    sendJson(response, 200, { contract: OCR_CONTRACT, engine: ENGINE, requests: requestCounter });
    return;
  }
  if (url.pathname !== OCR_DETECT_PATH) {
    sendJson(response, 404, { error: "not_found", message: `Nur ${OCR_DETECT_PATH} und /health.` });
    return;
  }
  if (request.method !== "POST") {
    sendJson(response, 405, { error: "method_not_allowed", message: "Nur POST." });
    return;
  }

  handleDetect(request, response, url.searchParams).catch((caught) => {
    console.error("  -> unerwarteter Fehler:", caught);
    if (!response.headersSent) sendJson(response, 500, { error: "internal", message: String(caught) });
  });
});

// Nur lokal binden. Der Dienst ist ein Entwicklungswerkzeug, kein Server.
server.listen(port, "127.0.0.1", () => {
  console.log(`Fake-OCR-Dienst laeuft auf http://127.0.0.1:${port}${OCR_DETECT_PATH}`);
  console.log(`Vertrag ${OCR_CONTRACT} · Engine ${ENGINE.name} ${ENGINE.version} (mock)`);
  if (defaultSimulate) console.log(`Simulationsmodus: ${defaultSimulate}`);
});
