/**
 * *Print to Canvas* — the chosen subexercise as ordinary canvas elements (order 55 §4).
 *
 * ```text
 * the text of the subexercise
 *   → splitSheetText()                rows of text runs and formulas
 *   → a text element per text run     (Excalidraw measures it)
 *   → an image element per formula    through insertMathToCanvas.ts, LaTeX at the element
 *   → layoutLines(), placeBlock()     top left of the visible area, covering nothing
 *   → one updateScene()               nothing replaced, nothing deleted
 * ```
 *
 * **Ordinary elements, and that is the point.** A printed text is a text
 * element, a printed formula is exactly the image a typed formula would be,
 * with its LaTeX in `customData` — double click edits it. The tutor sees them
 * through `tutorVisibility.ts` like anything else on the canvas; this module
 * adds no second way for the canvas to reach the tutor.
 *
 * **A formula KaTeX cannot render does not stop the print.** It is checked with
 * KaTeX first (the renderer of the view above the canvas and of the chat), and
 * a formula that fails there — or fails to rasterize — lands as a red text
 * element that shows its source with a warning sign in front. The sheet is
 * printed in full; the broken piece is visible and can be fixed by hand.
 *
 * Browser only: it measures and rasterizes. The decisions it makes are in
 * `print-layout.ts` and checked in the Node test run.
 */
import {
  convertToExcalidrawElements,
  getCommonBounds,
  getVisibleSceneBounds,
  viewportCoordsToSceneCoords,
} from "@excalidraw/excalidraw";
import type { ExcalidrawImperativeAPI } from "@excalidraw/excalidraw/types";
import type { NonDeletedExcalidrawElement } from "@excalidraw/excalidraw/element/types";
import { createMathElement } from "./insertMathToCanvas";
import { buildMathPayload } from "./math-notation";
import {
  brokenFormulaText,
  katexRenders,
  layoutLines,
  placeBlock,
  splitSheetText,
  type Box,
} from "./print-layout";

/** Where the block starts, measured from the visible area's top left, in screen pixels. */
const PRINT_INSET = { x: 24, y: 88 } as const;

/** Text of a printed sheet: Excalidraw's default family, one size. */
const PRINT_FONT_SIZE = 20;

/** The colour of a formula that could not be drawn; its sign is in `print-layout.ts`. */
const BROKEN_COLOR = "#b42318";

export type PrintOutcome = {
  /** Elements added in this print. */
  elements: number;
  /** Formulas drawn as formulas. */
  formulas: number;
  /** Formulas that landed as marked text instead. */
  broken: number;
};

function textElement(text: string, color?: string): NonDeletedExcalidrawElement {
  const [element] = convertToExcalidrawElements([
    {
      type: "text",
      x: 0,
      y: 0,
      text,
      fontSize: PRINT_FONT_SIZE,
      ...(color ? { strokeColor: color } : {}),
    },
  ]);
  return element as NonDeletedExcalidrawElement;
}

function brokenFormula(latex: string, display: boolean): NonDeletedExcalidrawElement {
  return textElement(brokenFormulaText(latex, display), BROKEN_COLOR);
}

/** A rectangle on the screen — what `getBoundingClientRect()` gives. */
export type ScreenRect = { left: number; top: number; width: number; height: number };

function boxOf(element: NonDeletedExcalidrawElement): Box {
  const [minX, minY, maxX, maxY] = getCommonBounds([element]);
  return { x: minX, y: minY, width: maxX - minX, height: maxY - minY };
}

/**
 * Print the text of a subexercise onto the canvas.
 *
 * Every call adds the whole task again, below whatever it would cover. The
 * scene is updated once, at the end: a failure half-way leaves the canvas as it
 * was.
 *
 * `avoid` are the cards of the flow lying over the canvas (the choice of a
 * sheet, the view of the part). They are not canvas elements, but a task
 * printed under them could not be seen — the browser run of order 55 showed
 * exactly that — so the block keeps clear of them like of an element.
 */
export async function printSheetText(
  api: ExcalidrawImperativeAPI,
  markdown: string,
  avoid: readonly ScreenRect[] = [],
): Promise<PrintOutcome> {
  const outcome: PrintOutcome = { elements: 0, formulas: 0, broken: 0 };
  const rows: NonDeletedExcalidrawElement[][] = [];

  for (const line of splitSheetText(markdown)) {
    const row: NonDeletedExcalidrawElement[] = [];
    for (const segment of line) {
      if (segment.kind === "text") {
        row.push(textElement(segment.text));
        continue;
      }
      const payload = buildMathPayload({ expandedLatex: segment.latex, rawLatex: segment.latex });
      if (!katexRenders(payload.latex, segment.display)) {
        row.push(brokenFormula(segment.latex, segment.display));
        outcome.broken += 1;
        continue;
      }
      try {
        row.push(await createMathElement(api, payload, { x: 0, y: 0 }));
        outcome.formulas += 1;
      } catch {
        row.push(brokenFormula(segment.latex, segment.display));
        outcome.broken += 1;
      }
    }
    rows.push(row);
  }

  const measured = rows.map((row) => row.map((element) => ({ element, ...boxOf(element) })));
  const { placed, size } = layoutLines(measured);
  if (placed.length === 0) return outcome;

  const appState = api.getAppState();
  const [visibleX, visibleY, visibleRight, visibleBottom] = getVisibleSceneBounds(appState);
  const zoom = appState.zoom.value;
  const start = { x: visibleX + PRINT_INSET.x / zoom, y: visibleY + PRINT_INSET.y / zoom };
  const existing = api.getSceneElements();
  const cards = avoid.map((rect): Box => {
    const topLeft = viewportCoordsToSceneCoords({ clientX: rect.left, clientY: rect.top }, appState);
    const bottomRight = viewportCoordsToSceneCoords(
      { clientX: rect.left + rect.width, clientY: rect.top + rect.height },
      appState,
    );
    return { x: topLeft.x, y: topLeft.y, width: bottomRight.x - topLeft.x, height: bottomRight.y - topLeft.y };
  });
  const at = placeBlock(size, start, [...existing.map(boxOf), ...cards], {
    right: visibleRight - PRINT_INSET.x / zoom,
    bottom: visibleBottom,
  });

  const added = placed.map(({ item, x, y }) => ({
    ...item.element,
    x: at.x + x + (item.element.x - item.x),
    y: at.y + y + (item.element.y - item.y),
  }));

  api.updateScene({ elements: [...existing, ...added] });
  outcome.elements = added.length;

  /*
   * A block that found no room in view went below it, in a column clear of the
   * cards. The view follows it **downwards only**, so far that the block
   * begins where the cards would first let it begin in an empty scene — the
   * cards stay where they are on the screen, and the block stays beside them.
   */
  if (at.y + size.height > visibleBottom) {
    const clearOfCards = placeBlock(size, { x: at.x, y: start.y }, cards);
    const scrollY = appState.scrollY - (at.y - clearOfCards.y);
    api.updateScene({ appState: { scrollY } });
  }
  return outcome;
}
