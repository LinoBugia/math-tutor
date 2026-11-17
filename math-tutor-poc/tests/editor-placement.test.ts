/**
 * Where the math editor goes — assignment 41, criteria 1, 2 and 6.
 *
 * Properties, not examples: the rules are checked over a grid of click points
 * and box heights, in a desktop window, a tablet in both orientations and a
 * phone. The numbers of the fixed cases are the ones measured in the browser
 * (report 41 §4).
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import {
  CLICK_WINDOW,
  EDGE,
  FLIP_GAP,
  PALETTE_GAP,
  PALETTE_MIN,
  PALETTE_PREFERRED,
  lowerLimit,
  placeEditor,
  type PaletteDecision,
  type PlacementInput,
} from "../src/lib/editor-placement.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const code = (path: string) =>
  readFileSync(join(root, path), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");

const INSET = { x: 27, y: 27.6 };

const SCREENS = [
  { name: "desktop", bounds: { top: 0, width: 870, height: 900 }, viewportHeight: 900 },
  { name: "tablet portrait", bounds: { top: 0, width: 774, height: 1180 }, viewportHeight: 1180 },
  { name: "tablet landscape", bounds: { top: 0, width: 1134, height: 820 }, viewportHeight: 820 },
  { name: "phone", bounds: { top: 0, width: 400, height: 800 }, viewportHeight: 800 },
] as const;

/** Box heights measured: one line 132, the fraction placeholder 143, a fraction 210. */
const BOX_HEIGHTS = [118, 132, 143, 210];

function* grid(): Generator<PlacementInput & { name: string }> {
  for (const screen of SCREENS) {
    const width = Math.min(460, screen.bounds.width - 16);
    for (const height of BOX_HEIGHTS)
      for (let top = 20; top < screen.bounds.height; top += 17)
        for (const left of [10, screen.bounds.width / 2, screen.bounds.width - 10])
          yield {
            name: `${screen.name} click ${left},${top} box ${height}`,
            anchor: { left, top },
            inset: INSET,
            box: { width, height },
            bounds: screen.bounds,
            viewportHeight: screen.viewportHeight,
            keyboardVisible: true,
            decided: null,
          };
  }
}

const intersects = (aTop: number, aHeight: number, bTop: number, bHeight: number) =>
  aTop < bTop + bHeight && bTop < aTop + aHeight;

test("the grid is not empty — and covers points above and below the keyboard edge", () => {
  const all = [...grid()];
  assert.ok(all.length >= 2000, `only ${all.length} cases`);
  assert.ok(all.some((input) => input.anchor.top > lowerLimit(input)));
  assert.ok(all.some((input) => input.anchor.top < 100));
});

test("criterion 1: nothing but the formula itself ever lies on the clicked point", () => {
  for (const input of grid()) {
    const placed = placeEditor(input);
    const { anchor, box } = input;
    // The palette never crosses the anchor's line inside its own columns …
    const paletteOnAnchor =
      anchor.top >= placed.palette.top &&
      anchor.top <= placed.palette.top + placed.palette.height &&
      anchor.left >= placed.palette.left &&
      anchor.left <= placed.palette.left + placed.palette.width;
    assert.ok(!paletteOnAnchor, `${input.name}: the palette covers the clicked point`);
    // … and the box is on the anchor only to put the FORMULA there.
    const boxOnAnchor = anchor.top >= placed.top && anchor.top <= placed.top + box.height;
    if (boxOnAnchor && placed.top > EDGE) {
      const inkTop = placed.top + input.inset.y;
      assert.ok(Math.abs(inkTop - anchor.top) < 0.01, `${input.name}: the box covers the click without the formula on it`);
    }
  }
});

test("criterion 2: the palette never overlaps the field box, on either side", () => {
  for (const input of grid()) {
    const placed = placeEditor(input);
    assert.ok(
      !intersects(placed.top, input.box.height, placed.palette.top, placed.palette.height),
      `${input.name}: palette ${placed.palette.top}+${placed.palette.height} over box ${placed.top}+${input.box.height}`,
    );
    const gap =
      placed.palette.side === "below"
        ? placed.palette.top - (placed.top + input.box.height)
        : placed.top - (placed.palette.top + placed.palette.height);
    // Exactly the gap — except below a box that opened upwards: there the
    // palette keeps clear of the clicked point, which lies between the two.
    if (placed.flipped && placed.palette.side === "below") {
      assert.ok(gap >= PALETTE_GAP - 0.01, `${input.name}: gap ${gap}`);
      assert.ok(placed.palette.top >= input.anchor.top + CLICK_WINDOW - 0.01, `${input.name}: no window around the click`);
    } else assert.ok(Math.abs(gap - PALETTE_GAP) < 0.01, `${input.name}: gap ${gap}`);
  }
});

test("criterion 2: it opens downwards whenever a usable palette fits below", () => {
  let below = 0;
  let above = 0;
  for (const input of grid()) {
    const placed = placeEditor(input);
    const roomBelow = lowerLimit(input) - EDGE - (placed.top + input.box.height + PALETTE_GAP);
    if (roomBelow >= 250) assert.equal(placed.palette.side, "below", input.name);
    if (placed.palette.side === "above") {
      above++;
      // Upwards only where it really fits: never cut off at the container's upper edge.
      assert.ok(placed.palette.top >= EDGE - 0.01, `${input.name}: cut off above (${placed.palette.top})`);
      assert.ok(placed.palette.height >= PALETTE_MIN);
    } else below++;
    assert.ok(placed.palette.height <= PALETTE_PREFERRED && placed.palette.height >= PALETTE_MIN);
  }
  assert.ok(below > 100 && above > 100, `both sides must occur: ${below} below, ${above} above`);
});

test("the keyboard edge is respected: box and a fitting palette stay above it", () => {
  for (const input of grid()) {
    const placed = placeEditor(input);
    const limit = lowerLimit(input);
    if (limit - input.box.height - EDGE >= EDGE) {
      assert.ok(placed.top + input.box.height <= limit - EDGE + 0.01, `${input.name}: box under the keyboard`);
    }
    const bottom = placed.palette.top + placed.palette.height;
    if (bottom > limit - EDGE + 0.5) {
      // Only the declared case: no side had room for even the smallest palette.
      assert.equal(placed.palette.side, "below", input.name);
      assert.equal(placed.palette.height, PALETTE_MIN, input.name);
    }
  }
});

test("the box opens upwards only when it alone does not fit — then its lower edge sits above the click", () => {
  const desktop = { bounds: SCREENS[0].bounds, viewportHeight: 900, keyboardVisible: true, inset: INSET, decided: null };
  // Measured in the browser: click at 440 stays on the click, palette above.
  const low = placeEditor({ ...desktop, anchor: { left: 300, top: 440 }, box: { width: 460, height: 131.55 } });
  assert.equal(low.flipped, false);
  assert.ok(Math.abs(low.top + INSET.y - 440) < 0.01);
  assert.equal(low.palette.side, "above");
  // Click at 560, where the box no longer fits above the keyboard edge (580).
  const lowest = placeEditor({ ...desktop, anchor: { left: 300, top: 560 }, box: { width: 460, height: 169.69 } });
  assert.equal(lowest.flipped, true);
  assert.ok(Math.abs(lowest.top + 169.69 - (560 - FLIP_GAP)) < 0.01, "lower edge not above the click");
  // Click at the top: palette below, at its preferred height or what is left.
  const top = placeEditor({ ...desktop, anchor: { left: 300, top: 140 }, box: { width: 460, height: 143.08 } });
  assert.equal(top.palette.side, "below");
  assert.equal(top.flipped, false);
});

test("criterion 6: typing never changes side, rows or layout, and the palette only ever gives way", () => {
  for (const screen of SCREENS) {
    for (let anchorTop = 40; anchorTop < screen.bounds.height - 340; anchorTop += 35) {
      const base = {
        anchor: { left: 200, top: anchorTop },
        inset: INSET,
        bounds: screen.bounds,
        viewportHeight: screen.viewportHeight,
        keyboardVisible: true,
      };
      const width = Math.min(460, screen.bounds.width - 16);
      let decided: PaletteDecision | null = null;
      let first: PaletteDecision | null = null;
      let previousTop: number | null = null;
      let moves = 0;
      // Empty field, first character (box shrinks), fraction (grows), back to one line, fraction again.
      for (const height of [143, 132, 132, 210, 132, 210, 132]) {
        const placed = placeEditor({ ...base, box: { width, height }, decided });
        const { side, rows, wide, reach } = placed.palette;
        decided = { side, rows, wide, reach };
        first ??= decided;
        assert.equal(side, first.side, `${screen.name} ${anchorTop}: side changed`);
        assert.equal(rows, first.rows, `${screen.name} ${anchorTop}: rows changed`);
        assert.equal(wide, first.wide, `${screen.name} ${anchorTop}: layout changed`);
        if (previousTop !== null && side === "below") {
          assert.ok(placed.palette.top >= previousTop, "the palette came back up");
          if (placed.palette.top !== previousTop) moves++;
        }
        previousTop = placed.palette.top;
      }
      // One fraction moves it once; the second fraction, and every shrinking, not at all.
      assert.ok(moves <= 1, `${screen.name} ${anchorTop}: the palette moved ${moves} times`);
    }
  }
});

test("a low palette goes side by side where the container is wide, and never on a phone", () => {
  const mid = placeEditor({
    anchor: { left: 300, top: 300 },
    inset: INSET,
    box: { width: 460, height: 132 },
    bounds: SCREENS[0].bounds,
    viewportHeight: 900,
    keyboardVisible: true,
    decided: null,
  });
  assert.equal(mid.palette.wide, true);
  assert.ok(mid.palette.left >= EDGE && mid.palette.left + mid.palette.width <= 870 - EDGE);
  for (const input of grid()) {
    const placed = placeEditor(input);
    assert.ok(placed.palette.left >= EDGE - 0.01, input.name);
    assert.ok(placed.palette.left + placed.palette.width <= input.bounds.width - EDGE + 0.01, input.name);
    if (input.bounds.width <= 480) assert.equal(placed.palette.wide, false, input.name);
  }
});

test("the keyboard strip is kept free only while the keyboard is shown — and the editor never shows it itself", () => {
  const base = {
    anchor: { left: 300, top: 300 },
    inset: INSET,
    box: { width: 460, height: 132 },
    bounds: SCREENS[0].bounds,
    viewportHeight: 900,
    decided: null,
  };
  const without = placeEditor({ ...base, keyboardVisible: false });
  const withKeyboard = placeEditor({ ...base, keyboardVisible: true });
  assert.equal(lowerLimit({ ...base, keyboardVisible: false }), 900);
  assert.equal(lowerLimit({ ...base, keyboardVisible: true }), 580);
  // Without the keyboard a click in the middle has the full palette below it.
  assert.equal(without.palette.side, "below");
  assert.equal(without.palette.height, PALETTE_PREFERRED);
  assert.ok(withKeyboard.palette.height < without.palette.height);
  // A click at 700 lies under the keyboard strip — without the keyboard the formula sits on it.
  const low = placeEditor({ ...base, anchor: { left: 300, top: 700 }, keyboardVisible: false });
  assert.equal(low.flipped, false);
  assert.ok(Math.abs(low.top + INSET.y - 700) < 0.01);

  const editor = code("src/components/InlineMathEditor.tsx");
  assert.ok(!editor.includes("mathVirtualKeyboard.show("), "the editor opens the keyboard by itself again");
  assert.ok(editor.includes('mathVirtualKeyboardPolicy = "manual"'));
  assert.ok(editor.includes('addEventListener("geometrychange"'), "the placement does not follow the keyboard");
});

test("the editor measures and this module decides — the ink measurement is still in the editor", () => {
  const editor = code("src/components/InlineMathEditor.tsx");
  assert.ok(editor.includes("placeEditor({"), "the editor does not use the placement");
  // The anchor measurement of the earlier assignments, verbatim.
  assert.ok(editor.includes('querySelector(".ML__latex")'));
  assert.ok(editor.includes("inkInset.current = { x: ink.left - rootRect.left, y: ink.top - rootRect.top };"));
  assert.ok(editor.includes("const inset = inkInset.current ?? FIELD_INSET;"));
  // The old rule, which placed by the height of field AND palette, is gone.
  assert.ok(!editor.includes("wantTop > maxTop"), "the placement is back in the component");
  // The palette is outside the box: the box closes before the palette opens.
  const box = editor.indexOf('className="inline-editor__box"');
  const bar = editor.indexOf('className="inline-editor__bar"');
  const palette = editor.indexOf('"symbol-palette",');
  assert.ok(box >= 0 && bar > box && palette > bar, "the palette is inside the field box again");
});
