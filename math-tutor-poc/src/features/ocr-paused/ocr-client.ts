/**
 * DIE Austauschstelle.
 *
 * Kommt spaeter eine echte Erkennung — lokal in M2b oder als Dienst danach —, wird
 * genau diese Datei ersetzt und sonst nichts. Alles darueber (Delta-Bildung,
 * Rasterung, Annotationen, Auge, Overlay) kennt nur `detectRegions()` und die
 * Typen aus `ocr-contract.ts`.
 *
 * Was die Datei deshalb leisten muss und was ein echter Client genauso leisten wird:
 *   - Vertragsversion in der Antwort pruefen, nicht blind vertrauen,
 *   - ein Zeitlimit haben (Auftrag §5.2: niemals unendlich warten),
 *   - Fehler so melden, dass die Region erneut versuchbar bleibt.
 */
import {
  OCR_CONTRACT,
  OCR_DETECT_PATH,
  checkDetectResponse,
  type DetectRequest,
  type DetectResponse,
} from "./ocr-contract";
import { OCR_TUNING } from "./ocr-ink";

/** Fehler mit maschinenlesbarem Code — der Code landet im Auge, nicht der Rohtext. */
export class OcrRequestError extends Error {
  code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = "OcrRequestError";
    this.code = code;
  }
}

/**
 * Dev-Schalter fuer die Fehlerpfade (Auftrag §7: „klar dokumentierte Dev-Option").
 *
 * Der Wert wird als Query an den Fake-Dienst durchgereicht; der Client selbst
 * taeuscht nichts vor, damit auch der echte Netzweg mitgetestet wird.
 * Im Browser: `window.__ocr.simulate("error" | "timeout" | null)`.
 */
export type SimulationMode = "error" | "timeout" | null;

let simulation: SimulationMode = null;

export function setSimulation(mode: SimulationMode): void {
  simulation = mode;
}

export function getSimulation(): SimulationMode {
  return simulation;
}

function detectUrl(): string {
  return simulation ? `${OCR_DETECT_PATH}?simulate=${simulation}` : OCR_DETECT_PATH;
}

/**
 * Schickt die Regionen an den lokalen Dienst und gibt die geprueft Antwort zurueck.
 * Wirft `OcrRequestError` — der Aufrufer markiert die Regionen dann als `failed`.
 */
export async function detectRegions(request: DetectRequest): Promise<DetectResponse> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), OCR_TUNING.requestTimeoutMs);

  let response: Response;
  try {
    response = await fetch(detectUrl(), {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ ...request, contract: OCR_CONTRACT }),
      signal: controller.signal,
    });
  } catch (caught) {
    // AbortError heisst hier immer: unser Zeitlimit ist abgelaufen.
    if (caught instanceof DOMException && caught.name === "AbortError") {
      throw new OcrRequestError(
        "timeout",
        `Keine Antwort innerhalb von ${OCR_TUNING.requestTimeoutMs} ms.`,
      );
    }
    throw new OcrRequestError(
      "unreachable",
      `Der lokale Dienst ist nicht erreichbar (${caught instanceof Error ? caught.message : String(caught)}).`,
    );
  } finally {
    clearTimeout(timer);
  }

  if (!response.ok) {
    throw new OcrRequestError(`http_${response.status}`, `Dienst antwortete mit HTTP ${response.status}.`);
  }

  let payload: unknown;
  try {
    payload = await response.json();
  } catch (caught) {
    throw new OcrRequestError("response_unparsable", `Antwort ist kein JSON (${String(caught)}).`);
  }

  const problem = checkDetectResponse(payload);
  if (problem) throw new OcrRequestError(problem.code, problem.message);

  return payload as DetectResponse;
}
