import { convertToExcalidrawElements, viewportCoordsToSceneCoords } from "@excalidraw/excalidraw";
import type { BinaryFileData, ExcalidrawImperativeAPI } from "@excalidraw/excalidraw/types";
import type { FileId, NonDeletedExcalidrawElement } from "@excalidraw/excalidraw/element/types";
import { convertLatexToMarkup } from "mathlive";
import { getFontEmbedCSS, toPng } from "html-to-image";
import { readMathPayload, type MathPayload } from "./math-notation";

/**
 * Schriftgroesse des Offscreen-Renders — bestimmt die Basisgroesse im Canvas.
 *
 * Das Eingabefeld rechnet mit derselben Zahl: nur wenn dort in gleicher Groesse
 * gesetzt wird, aendert sich beim Uebernehmen nichts mehr an der Formel.
 */
export const RENDER_FONT_SIZE_PX = 32;
/** 3x fuer scharfe Kanten beim Skalieren im Canvas. */
const RASTER_PIXEL_RATIO = 3;

/**
 * Rand um die gerenderte Formel im Bild, in Bildpunkten des Offscreen-Renders.
 *
 * Er faengt Glyphen ab, die ueber ihre Box hinausragen — kursive f, Integralzeichen,
 * Wurzelhaken. Er steht im Code und nicht im CSS, weil er zur Bildgroesse gehoert
 * und nicht zur Darstellung.
 *
 * Damit ist die Bildecke NICHT die Formelecke: die sichtbare Formel — die „Tinte" —
 * beginnt um genau diesen Rand weiter innen. Verankert wird die Tinte, nicht das Bild.
 */
const RENDER_PADDING = { x: 12, y: 8 };

/**
 * Wo die Tinte im Bild sitzt — als ANTEIL der Bildkanten, nicht in Pixeln.
 *
 * Der Anteil ueberlebt jede gleichmaessige Skalierung: ein von Hand vergroessertes
 * Formelbild traegt seinen Schutzrand mit, und `mathInkOrigin` findet die Formelecke
 * trotzdem. In Pixeln gespeichert waere der Wert nach dem ersten Ziehen an den
 * Anfassern falsch.
 */
type InkFraction = { fx: number; fy: number };

function inkFractionFor(width: number, height: number): InkFraction {
  return { fx: RENDER_PADDING.x / width, fy: RENDER_PADDING.y / height };
}

function readInkFraction(element: {
  width: number;
  height: number;
  customData?: unknown;
}): InkFraction {
  const stored = (element.customData as { ink?: Partial<InkFraction> } | null | undefined)?.ink;
  const valid =
    stored &&
    typeof stored.fx === "number" &&
    typeof stored.fy === "number" &&
    stored.fx > 0 &&
    stored.fx < 0.5 &&
    stored.fy > 0 &&
    stored.fy < 0.5;
  if (valid) return { fx: stored.fx as number, fy: stored.fy as number };

  // Formeln aus einer Fassung vor dieser Rechnung: unskaliert eingefuegt, der
  // Schutzrand steht also noch in seiner urspruenglichen Pixelgroesse im Bild.
  return inkFractionFor(Math.max(1, element.width), Math.max(1, element.height));
}

/**
 * Linke obere Ecke der sichtbaren Formel eines Mathe-Bildes, in Szenenkoordinaten —
 * plus der Massstab, in dem das Bild gerade dargestellt wird (1 = Originalgroesse).
 *
 * Beides braucht der Editor beim Bearbeiten: die Ecke, um sich deckungsgleich
 * darueberzulegen, den Massstab, um in derselben Groesse zu setzen.
 */
export function mathInkOrigin(element: {
  x: number;
  y: number;
  width: number;
  height: number;
  customData?: unknown;
}): { x: number; y: number; scale: number } {
  const ink = readInkFraction(element);
  return {
    x: element.x + element.width * ink.fx,
    y: element.y + element.height * ink.fy,
    scale: (element.height * ink.fy) / RENDER_PADDING.y,
  };
}

/**
 * html-to-image muss Webfonts als data:-URIs in das SVG inlinen, weil der
 * foreignObject-Render keine externen Ressourcen laden darf. Teuer, aber stabil
 * -> einmal berechnen und cachen.
 */
let fontEmbedCache: string | null = null;

/**
 * Wie viele ersetzte Bilder aufgehoben werden, bevor das aelteste freigegeben wird.
 *
 * Jede Bearbeitung erzeugt ein neues PNG; das alte blieb bisher fuer immer im
 * Speicher liegen (gemessen: sechs Bearbeitungen einer Formel -> 9 Dateien, davon
 * 3 genutzt, 0,63 MB und weiter steigend).
 *
 * Einfach sofort loeschen geht aber nicht: Rueckgaengig stellt nachweislich die ALTE
 * fileId wieder her — das Bild wird dann noch gebraucht. Deshalb ein begrenzter
 * Vorrat. Die letzten Bearbeitungen lassen sich vollstaendig zurueckholen, aelteste
 * Staende geben ihr Bild frei.
 */
const KEEP_SUPERSEDED_IMAGES = 8;

/** Ersetzte fileIds, aelteste zuerst. */
const supersededFiles: FileId[] = [];

/**
 * Gibt ein ersetztes Bild frei, sobald genug neuere nachgerueckt sind — aber nur,
 * wenn wirklich kein Element mehr darauf zeigt. Geloeschte Elemente zaehlen mit:
 * Rueckgaengig kann sie samt ihrem Bild zurueckholen.
 */
function retireImage(api: ExcalidrawImperativeAPI, fileId: FileId): void {
  supersededFiles.push(fileId);
  if (supersededFiles.length <= KEEP_SUPERSEDED_IMAGES) return;

  const candidate = supersededFiles.shift();
  if (!candidate) return;

  const stillReferenced = new Set(
    api
      .getSceneElementsIncludingDeleted()
      .map((element) => (element.type === "image" ? element.fileId : null))
      .filter(Boolean),
  );
  if (stillReferenced.has(candidate)) return;

  // getFiles() liefert die lebende Referenz — geprueft.
  delete api.getFiles()[candidate];
}

/**
 * Rendert LaTeX offscreen als MathLive-Markup und rastert es zu einer PNG-DataURL.
 */
async function rasterizeLatex(latex: string): Promise<{
  dataURL: string;
  width: number;
  height: number;
}> {
  // Zwei Ebenen, und das ist wichtig: html-to-image klont den Zielknoten MIT seinen
  // berechneten Styles in ein SVG-foreignObject. Saesse das "off-screen"-Offset
  // (position:fixed; left:-10000px) auf dem Zielknoten selbst, wuerde der Inhalt
  // auch im Klon nach draussen geschoben -> vollstaendig transparentes PNG.
  const stage = document.createElement("div");
  stage.className = "math-raster-stage";

  const host = document.createElement("div");
  host.className = "math-raster-host";
  host.style.fontSize = `${RENDER_FONT_SIZE_PX}px`;
  host.style.padding = `${RENDER_PADDING.y}px ${RENDER_PADDING.x}px`;
  host.innerHTML = convertLatexToMarkup(latex);

  stage.appendChild(host);
  document.body.appendChild(stage);

  try {
    // Ohne geladene Fonts rastert html-to-image Fallback-Glyphen.
    await document.fonts.ready;

    const rect = host.getBoundingClientRect();
    const width = Math.max(1, Math.ceil(rect.width));
    const height = Math.max(1, Math.ceil(rect.height));

    fontEmbedCache ??= await getFontEmbedCSS(host);

    const dataURL = await toPng(host, {
      pixelRatio: RASTER_PIXEL_RATIO,
      width,
      height,
      fontEmbedCSS: fontEmbedCache,
    });

    return { dataURL, width, height };
  } finally {
    stage.remove();
  }
}

function registerImage(api: ExcalidrawImperativeAPI, dataURL: string): FileId {
  const fileId = `mathfield-${Date.now()}-${Math.random().toString(36).slice(2, 8)}` as FileId;
  const file: BinaryFileData = {
    id: fileId,
    dataURL: dataURL as BinaryFileData["dataURL"],
    mimeType: "image/png",
    created: Date.now(),
  };
  // Excalidraw braucht BEIDES: die Bilddatei via addFiles UND ein Element,
  // das genau diese fileId referenziert.
  api.addFiles([file]);
  return fileId;
}

/**
 * Fuegt die Formel als Bild ein.
 *
 * Der Szenenpunkt ist die linke obere Ecke der sichtbaren FORMEL, nicht die des
 * Bildes: das Bild wird um seinen Schutzrand nach links oben versetzt, damit die
 * Tinte genau auf dem Punkt landet. Uebergeben wird die Stelle, an der die Formel
 * eben noch im Eingabefeld stand — dadurch bewegt sie sich beim Uebernehmen nicht.
 *
 * Die frueheren Ankerbegriffe (Mittelpunkt, linke Kante mittig, Feldecke, Bildecke)
 * sind damit erledigt: es gibt nur noch diesen einen.
 */
export async function insertMathAt(
  api: ExcalidrawImperativeAPI,
  payload: MathPayload,
  scene: { x: number; y: number },
): Promise<string> {
  const element = await createMathElement(api, payload, {
    x: scene.x - RENDER_PADDING.x,
    y: scene.y - RENDER_PADDING.y,
  });

  api.updateScene({ elements: [...api.getSceneElements(), element] });
  return element.id;
}

/**
 * A formula as an image element that is **not yet on the canvas** — order 55.
 *
 * `insertMathAt` places one formula where the editor stood. *Print to Canvas*
 * places a whole subexercise at once and has to know every piece's size before
 * it can decide where the block goes (`print-layout.ts`). So the two halves of
 * `insertMathAt` are separated here: this one rasterizes and builds the element
 * at `topLeft` (the image's corner, protective margin included), and the caller
 * adds it to the scene. The element is exactly the one `insertMathAt` would
 * have added: same raster, same `customData` with the LaTeX source, so it can
 * be edited by double click like any formula.
 */
export async function createMathElement(
  api: ExcalidrawImperativeAPI,
  payload: MathPayload,
  topLeft: { x: number; y: number },
): Promise<NonDeletedExcalidrawElement> {
  const latex = payload.latex.trim();
  if (!latex) {
    throw new Error("The formula is empty.");
  }

  // Gerastert wird die Vertragsform, nicht die Rohform: die enthielte noch
  // \placeholder{} und wuerde leere Kaestchen ins Bild zeichnen.
  const { dataURL, width, height } = await rasterizeLatex(latex);
  const fileId = registerImage(api, dataURL);

  const [element] = convertToExcalidrawElements([
    {
      type: "image",
      fileId,
      x: topLeft.x,
      y: topLeft.y,
      width,
      height,
      status: "saved",
      // Reference List §0.5: das Bild ist die Darstellung, die Quelle bleibt am Element.
      customData: { ...payload, ink: inkFractionFor(width, height) },
    },
  ]);

  return element;
}

/**
 * Ersetzt die Formel eines bestehenden Elements an Ort und Stelle.
 *
 * Erhalten bleibt der MASSSTAB, nicht die Hoehe.
 *
 * Zuerst war es die Hoehe — mit der Absicht, dass eine bearbeitete Formel nicht
 * ploetzlich ihre Groesse aendert. Die Absicht stimmt, die Groesse war die falsche:
 * wer `x` zu `x=\int_a^b t^2\,dt` erweitert, dessen Formel muss hoeher werden duerfen.
 * Gemessen wurde sie stattdessen auf 63,5 % gestaucht — 117,6 x 61 px, wo dieselbe
 * Formel frisch gesetzt 185 x 96 px gross ist. Zwei gleiche Formeln sahen damit je
 * nach Entstehungsweg verschieden aus.
 *
 * Der Massstab steht im Schutzrand-Anteil am Element, ueberlebt also auch das Ziehen
 * an den Anfassern: eine von Hand vergroesserte Formel bleibt beim Bearbeiten gross.
 * Und weil der Rand mitskaliert, bleibt die Formelecke dabei exakt stehen.
 */
export async function replaceMathElement(
  api: ExcalidrawImperativeAPI,
  elementId: string,
  payload: MathPayload,
): Promise<void> {
  const latex = payload.latex.trim();
  if (!latex) {
    throw new Error("The formula is empty.");
  }

  const elements = api.getSceneElements();
  const existing = elements.find((element) => element.id === elementId);
  if (!existing) {
    throw new Error("The element no longer exists.");
  }

  const { dataURL, width, height } = await rasterizeLatex(latex);
  const fileId = registerImage(api, dataURL);

  // Das bisherige Bild dieses Elements wandert in den begrenzten Vorrat.
  if (existing.type === "image" && existing.fileId) retireImage(api, existing.fileId);

  const { scale } = mathInkOrigin(existing);

  const next = elements.map((element) =>
    element.id === elementId
      ? {
          ...element,
          fileId,
          width: width * scale,
          height: height * scale,
          // Der Anteil ist massstabsfrei — er gilt fuer die Originalgroesse genauso
          // wie fuer das hier auf `scale` gebrachte Bild.
          customData: { ...payload, ink: inkFractionFor(width, height) },
          // Ohne Versions-Bump zeichnet Excalidraw das Element nicht neu.
          version: element.version + 1,
          versionNonce: Math.floor(Math.random() * 2 ** 31),
          updated: Date.now(),
        }
      : element,
  );

  api.updateScene({ elements: next });
}

/** Liest die Mathe-Nutzlast aus dem customData eines Elements, falls vorhanden. */
export function getMathPayload(element: { customData?: unknown }): MathPayload | null {
  return readMathPayload(element.customData);
}

/**
 * Sucht das oberste Mathe-Bild unter einer Bildschirmposition.
 * Rotation wird bewusst ignoriert — Formeln werden im PoC nicht gedreht.
 */
export function findMathElementAtViewport(
  api: ExcalidrawImperativeAPI,
  clientX: number,
  clientY: number,
): NonDeletedExcalidrawElement | null {
  const appState = api.getAppState();
  const { x, y } = viewportCoordsToSceneCoords({ clientX, clientY }, appState);
  const elements = api.getSceneElements();

  for (let index = elements.length - 1; index >= 0; index--) {
    const element = elements[index];
    if (element.type !== "image" || !getMathPayload(element)) continue;
    if (
      x >= element.x &&
      x <= element.x + element.width &&
      y >= element.y &&
      y <= element.y + element.height
    ) {
      return element;
    }
  }
  return null;
}
