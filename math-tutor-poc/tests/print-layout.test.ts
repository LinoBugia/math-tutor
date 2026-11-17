/**
 * *Print to Canvas*, the half that decides — order 55 §4.
 *
 * `src/lib/printToCanvas.ts` measures, rasterizes and adds elements; it needs a
 * browser and runs in the one this report drove. What it **decides** is in
 * `src/lib/print-layout.ts`, and that is held here:
 *
 *   * which parts of a text become formulas (`$…$`, `$$…$$`) and which stay text;
 *   * that a printed block covers **nothing** already on the canvas — as a
 *     property over random scenes, not three examples;
 *   * that printing again puts the task there again, below, and covers neither
 *     the scene nor the first print;
 *   * that a formula KaTeX cannot draw is a marked text, not a stop.
 *
 * And the browser half is held in its shape: it asks KaTeX before it rasterizes,
 * it falls back to the marked text, and it adds everything in one scene update.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import {
  BROKEN_FORMULA_MARK,
  PRINT_GAPS,
  brokenFormulaText,
  katexRenders,
  layoutLines,
  placeBlock,
  splitSheetText,
  wrapText,
  type Box,
} from "../src/lib/print-layout.ts";
import { AT_LEAST_SYMBOLS, deliveredCatalog } from "./catalog-support.ts";

/** The formulas of the catalog the host delivers (order 49b) — no catalog is built into this tree. */
const SYMBOLE = deliveredCatalog().symbols;

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const code = (path: string) =>
  readFileSync(join(root, path), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");

function generator(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let value = state;
    value = Math.imul(value ^ (value >>> 15), value | 1);
    value ^= value + Math.imul(value ^ (value >>> 7), value | 61);
    return ((value ^ (value >>> 14)) >>> 0) / 4294967296;
  };
}

// --- What becomes a formula -----------------------------------------------------------

test("inline formulas stand in their line, between the text around them", () => {
  assert.deepEqual(splitSheetText("Solve $2x + 6 = 14$ for $x$."), [
    [
      { kind: "text", text: "Solve" },
      { kind: "math", latex: "2x + 6 = 14", display: false },
      { kind: "text", text: "for" },
      { kind: "math", latex: "x", display: false },
      { kind: "text", text: "." },
    ],
  ]);
});

test("a display formula stands on its own row and may span lines", () => {
  assert.deepEqual(splitSheetText("Compute\n$$\n\\int_0^1 x\\,dx\n$$\nand explain."), [
    [{ kind: "text", text: "Compute" }],
    [{ kind: "math", latex: "\\int_0^1 x\\,dx", display: true }],
    [{ kind: "text", text: "and explain." }],
  ]);
});

test("a paragraph gap is kept once; blank lines at both ends are not", () => {
  assert.deepEqual(splitSheetText("\n\nFirst.\n\n\n\nSecond.\n\n"), [
    [{ kind: "text", text: "First." }],
    [],
    [{ kind: "text", text: "Second." }],
  ]);
});

test("an escaped dollar is a dollar, and an unclosed one stays text", () => {
  assert.deepEqual(splitSheetText("It costs \\$5, and $x$ is unknown."), [
    [
      { kind: "text", text: "It costs $5, and" },
      { kind: "math", latex: "x", display: false },
      { kind: "text", text: "is unknown." },
    ],
  ]);
  assert.deepEqual(splitSheetText("A lonely $ sign."), [[{ kind: "text", text: "A lonely $ sign." }]]);
});

test("nothing of the text is lost: every character comes back, in order", () => {
  const random = generator(55);
  // Pieces joined by blanks: `$a$$b$` without one is ambiguous in Markdown itself.
  const pieces = ["Solve", "$x^2 = 4$", "and", "$$\\frac{a}{b}$$", "\n\n", "for $y$.", "Then", "check."];
  for (let run = 0; run < 200; run += 1) {
    const text = Array.from({ length: 1 + Math.floor(random() * 8) }, () => pieces[Math.floor(random() * pieces.length)]).join(" ");
    const lines = splitSheetText(text);
    const again = lines
      .flat()
      .map((segment) => (segment.kind === "text" ? segment.text.replace(/\n/g, " ") : segment.latex))
      .join("");
    const expected = text.replace(/\$\$?/g, "").replace(/\s+/g, "");
    assert.equal(again.replace(/\s+/g, ""), expected, JSON.stringify(text));
    for (const line of lines) for (const segment of line) {
      if (segment.kind === "text") assert.ok(segment.text.length > 0, "an empty text run");
    }
  }
});

test("a long run of text is wrapped at blanks, and no word is cut", () => {
  const long = "word ".repeat(40).trim();
  const wrapped = wrapText(long, 30);
  for (const row of wrapped.split("\n")) assert.ok(row.length <= 30, row);
  assert.equal(wrapped.replace(/\n/g, " "), long);
  const unbreakable = "x".repeat(80);
  assert.equal(wrapText(unbreakable, 30), unbreakable);
});

// --- Where it goes --------------------------------------------------------------------

function overlap(a: Box, b: Box, margin = 0): boolean {
  return (
    a.x < b.x + b.width + margin &&
    b.x < a.x + a.width + margin &&
    a.y < b.y + b.height + margin &&
    b.y < a.y + a.height + margin
  );
}

test("pieces of a row share their top edge — the tutor scene reads them as one row", () => {
  const { placed, size } = layoutLines([
    [
      { width: 60, height: 24 },
      { width: 120, height: 70 },
      { width: 40, height: 24 },
    ],
    [],
    [{ width: 200, height: 48 }],
  ]);
  assert.deepEqual(
    placed.map(({ x, y }) => [x, y]),
    [
      [0, 0],
      [60 + PRINT_GAPS.inline, 0],
      [60 + 120 + 2 * PRINT_GAPS.inline, 0],
      [0, 70 + PRINT_GAPS.paragraph + PRINT_GAPS.row],
    ],
  );
  assert.equal(size.width, 60 + 120 + 40 + 2 * PRINT_GAPS.inline);
  assert.equal(size.height, 70 + PRINT_GAPS.paragraph + PRINT_GAPS.row + 48);
});

test("a printed block covers nothing on the canvas — over 500 random scenes", () => {
  const random = generator(4711);
  for (let scene = 0; scene < 500; scene += 1) {
    const occupied: Box[] = Array.from({ length: Math.floor(random() * 25) }, () => ({
      x: -200 + random() * 1200,
      y: -200 + random() * 1200,
      width: 5 + random() * 400,
      height: 5 + random() * 300,
    }));
    const size = { width: 50 + random() * 600, height: 20 + random() * 400 };
    const start = { x: random() * 300, y: random() * 300 };

    const at = placeBlock(size, start, occupied);
    const block = { ...at, ...size };

    assert.equal(at.x, start.x, "the block left the left edge of the visible area");
    assert.ok(at.y >= start.y, "the block moved up, out of the visible area");
    for (const box of occupied) {
      assert.ok(!overlap(block, box), `scene ${scene}: the block covers ${JSON.stringify(box)}`);
    }
    // Where nothing is in the way — not even within the clearance — the block
    // stands exactly at the start.
    if (!occupied.some((box) => overlap({ ...start, ...size }, box, PRINT_GAPS.clearance))) {
      assert.deepEqual(at, start, `scene ${scene}: moved although nothing was in the way`);
    }
  }
});

test("printing again puts the task there again — below, covering neither the scene nor the first print", () => {
  const random = generator(2026);
  for (let scene = 0; scene < 200; scene += 1) {
    const occupied: Box[] = Array.from({ length: Math.floor(random() * 10) }, () => ({
      x: random() * 600,
      y: random() * 600,
      width: 10 + random() * 200,
      height: 10 + random() * 200,
    }));
    const size = { width: 300, height: 120 };
    const start = { x: 20, y: 40 };
    const first = { ...placeBlock(size, start, occupied), ...size };
    const second = { ...placeBlock(size, start, [...occupied, first]), ...size };
    assert.ok(!overlap(first, second), `scene ${scene}: the second print covers the first`);
    for (const box of occupied) assert.ok(!overlap(second, box), `scene ${scene}: the second print covers the scene`);
    assert.ok(second.y > first.y, `scene ${scene}: the second print is not below the first`);
  }
});

test("in view: the topmost, then leftmost free spot — over 500 random scenes, covering nothing", () => {
  const random = generator(55055);
  let beside = 0;
  for (let scene = 0; scene < 500; scene += 1) {
    const view = { right: 800 + random() * 600, bottom: 600 + random() * 400 };
    const occupied: Box[] = Array.from({ length: Math.floor(random() * 20) }, () => ({
      x: random() * view.right,
      y: random() * view.bottom,
      width: 10 + random() * 350,
      height: 10 + random() * 250,
    }));
    const size = { width: 100 + random() * 400, height: 50 + random() * 300 };
    const start = { x: 24, y: 88 };
    const at = placeBlock(size, start, occupied, view);
    const block = { ...at, ...size };

    for (const box of occupied) assert.ok(!overlap(block, box), `scene ${scene}: covers ${JSON.stringify(box)}`);
    assert.ok(at.x >= start.x && at.y >= start.y, `scene ${scene}: left the visible top left`);
    assert.ok(Number.isFinite(at.x) && Number.isFinite(at.y));
    if (at.x !== start.x) {
      beside += 1;
      // A spot beside something is taken only where the block fits the view.
      assert.ok(at.x + size.width <= view.right, `scene ${scene}: placed beside, out of view`);
    }
    // Nothing in the way at the start: the block stands exactly there.
    if (!occupied.some((box) => overlap({ ...start, ...size }, box, PRINT_GAPS.clearance))) {
      assert.deepEqual(at, start, `scene ${scene}: moved although nothing was in the way`);
    }
  }
  assert.ok(beside >= 50, `only ${beside} scenes used a spot beside an obstacle`);
});

test("the cards of the flow: the task goes beside the choice and below the view, where it can be seen", () => {
  // The layout of the browser run of order 55, in scene units at zoom 1.
  const view = { right: 1000, bottom: 800 };
  const choiceCard: Box = { x: 0, y: 80, width: 450, height: 620 };
  const taskView: Box = { x: 560, y: 60, width: 440, height: 170 };
  const at = placeBlock({ width: 420, height: 300 }, { x: 24, y: 88 }, [choiceCard, taskView], view);
  assert.deepEqual(at, { x: 450 + PRINT_GAPS.clearance, y: 230 + PRINT_GAPS.clearance });
  // A second print: no room left in view — it goes below, in the same free column.
  const first = { ...at, width: 420, height: 300 };
  const second = placeBlock({ width: 420, height: 300 }, { x: 24, y: 88 }, [choiceCard, taskView, first], view);
  assert.equal(second.x, first.x, "the second print left the column beside the choice");
  assert.equal(second.y, first.y + first.height + PRINT_GAPS.clearance);
  // Wider than the view: the rule before, straight down from the start.
  const crowded = placeBlock({ width: 900, height: 700 }, { x: 24, y: 88 }, [choiceCard, taskView], view);
  assert.equal(crowded.x, 24);
  assert.ok(crowded.y >= 700 + PRINT_GAPS.clearance);
});

// --- A formula KaTeX cannot draw -------------------------------------------------------

test("every formula of the catalog passes the KaTeX check; a broken one does not", () => {
  const formulas = SYMBOLE.map((symbol) => symbol.latex).filter((latex) => latex.trim().length > 0);
  assert.ok(formulas.length >= AT_LEAST_SYMBOLS);
  const refused = formulas.filter((latex) => !katexRenders(latex, false));
  assert.deepEqual(refused, [], "the check refuses formulas of our own catalog");
  for (const broken of ["\\frac{1}{", "\\notacommand{x}", "x^{", "\\begin{matrix} 1 & 2"]) {
    assert.equal(katexRenders(broken, false), false, broken);
  }
});

test("a broken formula stands as marked text with its source — the print goes on", () => {
  assert.equal(brokenFormulaText("\\frac{1}{", false), `${BROKEN_FORMULA_MARK} $\\frac{1}{$`);
  assert.equal(brokenFormulaText("x^{", true), `${BROKEN_FORMULA_MARK} $$x^{$$`);
});

test("the browser half asks KaTeX first, falls back to the marked text, and adds all at once", () => {
  const printer = code("src/lib/printToCanvas.ts");
  const loop = printer.slice(printer.indexOf("for (const line of splitSheetText(markdown))"), printer.indexOf("const measured"));
  assert.ok(loop.indexOf("katexRenders(") < loop.indexOf("createMathElement("), "rasterized before KaTeX was asked");
  assert.equal(loop.split("brokenFormula(").length - 1, 2, "a failure path without the marked text");
  assert.ok(/catch \{\s*row\.push\(brokenFormula\(/.test(loop), "a failed raster stops the print");
  // Formulas are the images a typed formula would be: through insertMathToCanvas, LaTeX at the element.
  assert.ok(printer.includes('from "./insertMathToCanvas"'));
  assert.ok(printer.includes("buildMathPayload({ expandedLatex: segment.latex, rawLatex: segment.latex })"));
  // One change of the elements, appending: nothing replaced, nothing deleted. The
  // only other scene update moves the view and touches no element.
  assert.equal(printer.split("api.updateScene({ elements:").length - 1, 1);
  assert.ok(printer.includes("api.updateScene({ elements: [...existing, ...added] })"));
  const updates = [...printer.matchAll(/api\.updateScene\(\{([^}]*)\}/g)].map((hit) => hit[1].trim());
  assert.deepEqual(updates.sort(), ["appState: { scrollY", "elements: [...existing, ...added]"].sort());
  assert.ok(!/isDeleted:\s*true/.test(printer), "the print deletes something");
  // The block is placed against everything on the canvas — and against the flow's
  // cards over it, which would hide it — at the visible top left.
  assert.ok(printer.includes("placeBlock(size, start, [...existing.map(boxOf), ...cards], {"));
  assert.ok(printer.includes("getVisibleSceneBounds(appState)"));
  // No second way for the canvas to reach the tutor: nothing here names the tutor's context.
  for (const forbidden of ["tutorContextCache", "canvas_markdown", "tutor-scene", "refresh_canvas_context"]) {
    assert.ok(!printer.includes(forbidden), `printToCanvas.ts names ${forbidden}`);
  }
});
