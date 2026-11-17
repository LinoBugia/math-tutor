/**
 * *Print to Canvas* without the canvas — the pure half (order 55 §4).
 *
 * Three questions are answered here, all without React, Excalidraw or a DOM, so
 * that the Node test run can hold them as properties:
 *
 *   1. **What goes on the canvas?** `splitSheetText()` cuts the text of a
 *      subexercise into lines of text runs and formulas: every `$…$` and every
 *      `$$…$$` becomes a formula, the rest stays text.
 *   2. **Where does it go?** `layoutLines()` puts the pieces into rows, and
 *      `placeBlock()` finds a spot at the top left of the visible area that
 *      covers **nothing** already on the canvas. Printing twice puts the task on
 *      the canvas twice; nothing is replaced or deleted.
 *   3. **Can KaTeX draw this formula?** If not, `brokenFormulaText()` is what
 *      stands there instead — the print goes on.
 *
 * The browser half — measuring text, rasterizing formulas, adding elements — is
 * `printToCanvas.ts`.
 *
 * ## The reading of `$`
 *
 * Kept deliberately simple, and named: `$$…$$` is a formula on its own row and
 * may span lines; `$…$` is a formula inside a line and may not; `\$` is a dollar
 * sign. An opening `$` without its closing one stays text. This is close to what
 * `remark-math` does for the view above the canvas, not identical: a sheet
 * where the two readings differ shows it on the canvas as text, where it can be
 * edited, and nothing is lost.
 */

import katex from "katex";

export type SheetSegment =
  | { kind: "text"; text: string }
  | { kind: "math"; latex: string; display: boolean };

/** One row of the printed block. An empty row is a paragraph gap. */
export type SheetLine = readonly SheetSegment[];

/**
 * Longest run of text on one row before it is wrapped at a blank.
 *
 * Forty characters of Excalidraw's hand font are about 450 scene units wide —
 * narrow enough for the block to stand beside the cards of the flow at the top
 * left (measured in the browser run of order 55; 64 made rows of 700).
 */
export const MAX_TEXT_CHARS = 40;

/** Placeholder for an escaped dollar while the text is cut, restored afterwards. */
const DOLLAR = "\u0000";

function restore(text: string): string {
  return text.split(DOLLAR).join("$");
}

/** Wraps a long run at blanks; a word longer than the limit stays whole. */
export function wrapText(text: string, limit = MAX_TEXT_CHARS): string {
  if (text.length <= limit) return text;
  const rows: string[] = [];
  let row = "";
  for (const word of text.split(" ")) {
    if (row.length > 0 && row.length + 1 + word.length > limit) {
      rows.push(row);
      row = word;
    } else {
      row = row.length > 0 ? `${row} ${word}` : word;
    }
  }
  if (row.length > 0) rows.push(row);
  return rows.join("\n");
}

function inlineSegments(line: string): SheetSegment[] {
  const segments: SheetSegment[] = [];
  let rest = line;
  while (rest.length > 0) {
    const open = rest.indexOf("$");
    const close = open >= 0 ? rest.indexOf("$", open + 1) : -1;
    if (open < 0 || close < 0) {
      segments.push({ kind: "text", text: rest });
      break;
    }
    const latex = rest.slice(open + 1, close);
    if (latex.trim().length === 0) {
      // `$$` inside a line, or `$ $`: not a formula — keep it as it was typed.
      segments.push({ kind: "text", text: rest.slice(0, close + 1) });
      rest = rest.slice(close + 1);
      continue;
    }
    if (open > 0) segments.push({ kind: "text", text: rest.slice(0, open) });
    segments.push({ kind: "math", latex: restore(latex).trim(), display: false });
    rest = rest.slice(close + 1);
  }
  return segments
    .map((segment) =>
      segment.kind === "text" ? { kind: "text" as const, text: wrapText(restore(segment.text).trim()) } : segment,
    )
    .filter((segment) => segment.kind === "math" || segment.text.length > 0);
}

/**
 * The text of a subexercise as rows of text runs and formulas.
 *
 * Blank lines at both ends are dropped; a run of blank lines inside is one
 * paragraph gap. The result never contains an empty text run.
 */
export function splitSheetText(markdown: string): SheetLine[] {
  const text = markdown.replace(/\r\n?/g, "\n").replace(/\\\$/g, DOLLAR);
  const lines: SheetLine[] = [];

  // Display formulas first: they may span lines and always stand on their own row.
  const parts = text.split(/\$\$([\s\S]*?)\$\$/);
  parts.forEach((part, index) => {
    if (index % 2 === 1) {
      const latex = restore(part).trim();
      if (latex.length > 0) lines.push([{ kind: "math", latex, display: true }]);
      return;
    }
    const rows = part.split("\n");
    // The line break right before `$$` and right after it only puts the formula
    // on its own row, where it stands anyway — it is not a paragraph gap.
    if (index > 0 && rows.length > 1 && rows[0].trim() === "") rows.shift();
    if (index < parts.length - 1 && rows.length > 1 && rows[rows.length - 1].trim() === "") rows.pop();
    for (const raw of rows) {
      const segments = inlineSegments(raw);
      if (segments.length === 0) {
        if (lines.length > 0 && lines[lines.length - 1].length > 0) lines.push([]);
        continue;
      }
      lines.push(segments);
    }
  });

  while (lines.length > 0 && lines[lines.length - 1].length === 0) lines.pop();
  return lines;
}

// --- A formula KaTeX cannot draw -----------------------------------------------

/** The sign in front of a formula that could not be drawn (order 55 §4). */
export const BROKEN_FORMULA_MARK = "\u26a0";

/**
 * Does KaTeX render this LaTeX? The question the view above the canvas and the
 * chat answer by drawing it; asked here before a formula is rasterized.
 */
export function katexRenders(latex: string, display: boolean): boolean {
  try {
    katex.renderToString(latex, { throwOnError: true, strict: false, displayMode: display });
    return true;
  } catch {
    return false;
  }
}

/**
 * What stands on the canvas instead of a formula that could not be drawn: its
 * source, with its dollars and a warning sign in front — visible, editable, and
 * read by the tutor as what it is.
 */
export function brokenFormulaText(latex: string, display: boolean): string {
  const delimiter = display ? "$$" : "$";
  return `${BROKEN_FORMULA_MARK} ${delimiter}${latex}${delimiter}`;
}

// --- Layout -------------------------------------------------------------------

export type Size = { width: number; height: number };
export type Point = { x: number; y: number };
/** A rectangle in scene coordinates. */
export type Box = { x: number; y: number; width: number; height: number };

/** Gaps of the printed block, in scene units. */
export const PRINT_GAPS = { inline: 10, row: 12, paragraph: 18, clearance: 24 } as const;

export type Placed<T> = { item: T; x: number; y: number };

/**
 * Rows of measured pieces → positions relative to the block's top left.
 *
 * Pieces of one row share their **top edge**: that is how the tutor scene
 * groups a row (`tutor-scene.ts`, `ROW_TOLERANCE`), and how a formula written
 * from a line of text is placed today (`App.tsx`, `switchTextToMath`).
 */
export function layoutLines<T extends Size>(
  rows: readonly (readonly T[])[],
): { placed: Placed<T>[]; size: Size } {
  const placed: Placed<T>[] = [];
  let y = 0;
  let width = 0;
  rows.forEach((row, index) => {
    if (row.length === 0) {
      y += PRINT_GAPS.paragraph;
      return;
    }
    if (index > 0) y += PRINT_GAPS.row;
    let x = 0;
    let height = 0;
    for (const item of row) {
      placed.push({ item, x, y });
      x += item.width + PRINT_GAPS.inline;
      height = Math.max(height, item.height);
    }
    width = Math.max(width, x - PRINT_GAPS.inline);
    y += height;
  });
  return { placed, size: { width, height: y } };
}

function overlaps(a: Box, b: Box, margin: number): boolean {
  return (
    a.x < b.x + b.width + margin &&
    b.x < a.x + a.width + margin &&
    a.y < b.y + b.height + margin &&
    b.y < a.y + a.height + margin
  );
}

/** Above this many obstacles in view the search gives up and takes the simple rule. */
const MAX_OBSTACLES_SEARCHED = 150;

/**
 * Where the block goes: the **topmost, then leftmost** free spot of the visible
 * area, starting at its top left — "oben links im sichtbaren Bereich, ohne
 * vorhandene Elemente zu überdecken" (order 55 §4).
 *
 * The candidates are the start and every spot just right of or just below an
 * obstacle; the first one (smallest `y`, then smallest `x`) where the block
 * covers nothing and still fits the visible **width** wins. It may lie below the
 * visible area — then the printer scrolls down to it, and only down, so the
 * column it found stays clear of the cards. The browser run of order 55 needed
 * this: with the choice of a sheet on the left, a block that could only move
 * down went out of view, and scrolling to it put it under the card again.
 *
 * If no spot fits the width — or the scene is crowded beyond
 * `MAX_OBSTACLES_SEARCHED` — the block goes straight down from the start until
 * nothing is in the way, the rule before this search. Either way it covers
 * nothing: every candidate is checked against every obstacle.
 */
export function placeBlock(
  size: Size,
  start: Point,
  occupied: readonly Box[],
  view?: { right: number; bottom: number },
): Point {
  const free = (x: number, y: number) =>
    !occupied.some((box) => overlaps({ x, y, width: size.width, height: size.height }, box, PRINT_GAPS.clearance));

  if (view) {
    // Obstacles in the band the block can use: right of the start, left of the view's edge.
    const inView = occupied.filter(
      (box) => box.x < view.right && box.x + box.width > start.x && box.y + box.height > start.y,
    );
    if (inView.length <= MAX_OBSTACLES_SEARCHED) {
      const unique = (values: number[]) => [...new Set(values)].sort((a, b) => a - b);
      const xs = unique([start.x, ...inView.map((box) => box.x + box.width + PRINT_GAPS.clearance)]).filter(
        (x) => x >= start.x && x + size.width <= view.right,
      );
      const ys = unique([start.y, ...inView.map((box) => box.y + box.height + PRINT_GAPS.clearance)]).filter(
        (y) => y >= start.y,
      );
      for (const y of ys) {
        for (const x of xs) {
          if (free(x, y)) return { x, y };
        }
      }
    }
  }

  let y = start.y;
  for (let guard = 0; guard <= occupied.length; guard += 1) {
    const block: Box = { x: start.x, y, width: size.width, height: size.height };
    const inTheWay = occupied.filter((box) => overlaps(block, box, PRINT_GAPS.clearance));
    if (inTheWay.length === 0) return { x: start.x, y };
    y = Math.max(...inTheWay.map((box) => box.y + box.height)) + PRINT_GAPS.clearance;
  }
  return { x: start.x, y };
}
