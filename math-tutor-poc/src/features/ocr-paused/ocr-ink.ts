/**
 * Ink-Delta und Regionsbildung — Projektauftrag 2, §6.A. **PAUSIERT.**
 *
 * Diese Datei ist seit Auftrag 19 nur noch die OCR-Haelfte ihrer selbst. Alles,
 * was reine Geometrie ist — Fingerabdruecke, Buendelung, Huellboxen —, steht
 * jetzt in `src/lib/ink-regions.ts` und wird auch ohne OCR gebraucht: der Client
 * muss weiterhin wissen, WO Handschrift liegt und ob sie sich geaendert hat.
 * Hier durchgereicht statt kopiert, denn zwei Buendelungen nebeneinander waeren
 * der sichere Weg dazu, dass Auge, Overlay und Tutorkontext auseinanderlaufen.
 *
 * Was blieb: die beiden Stellschrauben, die einen DIENST voraussetzen.
 */
export {
  bufferOf,
  boundsOfElements,
  clusterStrokes,
  collectInkStrokes,
  regionBoxOf,
  regionFingerprint,
  regionIdFor,
  strokeFingerprint,
  unionBounds,
} from "../../lib/ink-regions";
export type { InkBox, InkStroke } from "../../lib/ink-regions";

import { INK_TUNING } from "../../lib/ink-regions";

/**
 * Die Stellschrauben, wie der OCR-Pfad sie kennt.
 *
 * Wortgleich zu frueher: die vier Werte der Regionsbildung kommen aus
 * `INK_TUNING`, die beiden Dienstwerte stehen hier. Bestehender Code — auch der
 * Dev-Inspektor, der sie anzeigt — liest weiterhin `OCR_TUNING`.
 */
export const OCR_TUNING = {
  ...INK_TUNING,
  /** Rasterpixel je Szeneneinheit. Fest — unabhaengig von Zoom, Pan und Bildschirm. */
  rasterScale: 2,
  /** Nach dieser Zeit bricht der Client die Anfrage ab, statt endlos zu warten. */
  requestTimeoutMs: 6000,
} as const;
