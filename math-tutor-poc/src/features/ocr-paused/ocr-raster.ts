/**
 * Deterministische Rasterung einer Ink-Region — Projektauftrag 2, §6.B.
 *
 * Was hier entsteht, ist das EINZIGE, was die lokale Prozessgrenze ueberquert.
 * Deshalb zwei harte Eigenschaften:
 *
 *   1. Es enthaelt ausschliesslich die uebergebenen Freihand-Striche. Kein Canvas-
 *      Ausschnitt, kein Screenshot, keine UI, kein getippter Text, kein Formelbild
 *      und keine Annotation. Das ist nicht nur Absicht, sondern gesichert: die
 *      Funktion nimmt nur Elemente entgegen und weist alles zurueck, was kein
 *      `freedraw` ist.
 *   2. Es haengt nicht am Zustand der Anzeige. Zoom, Pan, Bildschirmaufloesung und
 *      Farbwahl des Nutzers gehen NICHT ein — dieselbe Handschrift ergibt immer
 *      dasselbe Bild. Sonst waere jeder OCR-Vergleich wertlos.
 */
import { exportToCanvas, getCommonBounds } from "@excalidraw/excalidraw";
import type { NonDeletedExcalidrawElement } from "@excalidraw/excalidraw/element/types";
import type { Bbox, OcrRaster } from "./ocr-contract";
import { OCR_TUNING } from "./ocr-ink";

/** Feste Darstellung der Ink im Raster. Die Wahl des Nutzers bleibt aussen vor. */
const INK_COLOR = "#111111";
const INK_STROKE_WIDTH = 2;
const RASTER_BACKGROUND = "#ffffff";

const DATA_URL_PREFIX = "data:image/png;base64,";

export type InkRasterResult = {
  raster: OcrRaster;
  /** Flaeche, die das Raster in Szenenkoordinaten abdeckt — inklusive Padding. */
  sceneBounds: Bbox;
  /** Nur fuer die Dev-Vorschau im Browser. Wird nicht versendet. */
  dataUrl: string;
};

/**
 * Vereinheitlicht Farbe, Breite und Deckkraft.
 *
 * Begruendung: ein roter 4-px-Stift und ein schwarzer 1-px-Stift sollen derselben
 * Erkennung dieselbe Vorlage geben. Der Fingerabdruck in `ocr-ink.ts` fuehrt Farbe
 * und Breite dagegen mit — eine Stilaenderung gilt also als Aenderung der Quelle
 * und macht die Annotation `stale`, auch wenn das neue Raster gleich aussieht.
 * Das ist die vorsichtigere von beiden Richtungen.
 */
function normalizeForRaster(element: NonDeletedExcalidrawElement): NonDeletedExcalidrawElement {
  return {
    ...element,
    strokeColor: INK_COLOR,
    strokeWidth: INK_STROKE_WIDTH,
    backgroundColor: "transparent",
    opacity: 100,
  } as NonDeletedExcalidrawElement;
}

export async function rasterizeInkRegion(
  elements: readonly NonDeletedExcalidrawElement[],
): Promise<InkRasterResult> {
  if (elements.length === 0) {
    throw new Error("Ink-Region ohne Elemente laesst sich nicht rastern.");
  }
  const foreign = elements.find((element) => element.type !== "freedraw");
  if (foreign) {
    // Absicherung gegen kuenftige Aufrufer: nur Handschrift geht nach draussen.
    throw new Error(`Nur Freihand darf gerastert werden, nicht "${foreign.type}".`);
  }

  const scale = OCR_TUNING.rasterScale;
  const [minX, minY, maxX, maxY] = getCommonBounds(elements);

  /*
   * Die gepolsterte Groesse kommt aus Excalidraw selbst, statt sie aus
   * `regionPadding` nachzurechnen. Der Callback bekommt genau die Szenenmasse,
   * mit denen exportiert wird — damit stimmt die Rueckabbildung auch dann, wenn
   * Excalidraw das Padding intern anders auslegt als erwartet.
   */
  let paddedWidth = 0;
  let paddedHeight = 0;

  const canvas = await exportToCanvas({
    elements: elements.map(normalizeForRaster),
    files: null,
    exportPadding: OCR_TUNING.regionPadding,
    appState: { exportBackground: true, viewBackgroundColor: RASTER_BACKGROUND },
    getDimensions: (width: number, height: number) => {
      paddedWidth = width;
      paddedHeight = height;
      return { width: Math.ceil(width * scale), height: Math.ceil(height * scale), scale };
    },
  });

  // Sollte der Callback je ausbleiben, ist die Rechnung aus dem Padding der Ersatz.
  if (paddedWidth <= 0 || paddedHeight <= 0) {
    paddedWidth = maxX - minX + OCR_TUNING.regionPadding * 2;
    paddedHeight = maxY - minY + OCR_TUNING.regionPadding * 2;
  }

  // Padding liegt symmetrisch um die Ink — daraus folgt die linke obere Ecke.
  const sceneBounds: Bbox = {
    x: minX - (paddedWidth - (maxX - minX)) / 2,
    y: minY - (paddedHeight - (maxY - minY)) / 2,
    width: paddedWidth,
    height: paddedHeight,
  };

  const dataUrl = canvas.toDataURL("image/png");
  if (!dataUrl.startsWith(DATA_URL_PREFIX)) {
    throw new Error("Der Canvas hat kein PNG geliefert.");
  }

  return {
    raster: {
      mimeType: "image/png",
      scale,
      width: canvas.width,
      height: canvas.height,
      base64: dataUrl.slice(DATA_URL_PREFIX.length),
    },
    sceneBounds,
    dataUrl,
  };
}
