/**
 * Where the math editor goes — assignment 41, complaint (a).
 *
 * The editor is two surfaces. The **field box** (formula field and button bar)
 * hangs on the anchor: its formula sits on the clicked point. The **palette**
 * is a surface of its own, below the box or — when there is no room below —
 * above it.
 *
 * Until assignment 41 both were one frame, and the frame was placed by its
 * whole height. With every class in the palette that height was ~540 px, so
 * "does not fit below the click" was almost always true, the frame flipped
 * upwards and covered the clicked point. The flip was the consequence, not the
 * fault: a surface whose height hangs on its content cannot be aligned to a
 * point. Now the thing on the anchor is small (~120 px), and the palette's
 * height is **bounded by the room it has** instead of by its content.
 *
 * Pure arithmetic, no DOM: the component measures (in particular the ink inset,
 * which stays measured and stays in the component), this module decides. That
 * keeps the rules testable in the Node run.
 *
 * All coordinates are relative to the editor's container, except
 * `bounds.top` and `viewportHeight`, which are needed to find the keyboard
 * edge: MathLive's virtual keyboard lies at the bottom of the *window*, not of
 * the container, and covers the editor even where the container has room.
 */

/**
 * Height of the virtual keyboard, measured 313 px at a window height of 900 px.
 * A reserve and not its bounding rect: while the keyboard slides in, its rect
 * is not reliable yet.
 *
 * Reserved only WHILE THE KEYBOARD IS SHOWN. The editor no longer opens it by
 * itself — it opens on the keyboard button in the field — so without it the
 * editor has the whole container, and the palette its full height.
 */
export const KEYBOARD_RESERVE = 320;
/** Distance between the clicked point and the field box when the box opens upwards. */
export const FLIP_GAP = 12;
/** Minimum distance to the container edge. */
export const EDGE = 8;
/**
 * What stays free around the clicked point when the box had to open upwards
 * and the palette still goes below: the point itself and a line of canvas.
 */
export const CLICK_WINDOW = 28;
/** Distance between the field box and the palette. */
export const PALETTE_GAP = 8;
/** The palette never grows beyond this, however much room there is. */
export const PALETTE_PREFERRED = 392;
/** With this much room below, the palette opens below without looking at the room above. */
export const PALETTE_COMFORT = 250;
/** Below this the palette is not usable; it keeps this height and runs under the keyboard edge. */
export const PALETTE_MIN = 168;
/**
 * A palette lower than this lays recommendation and stock SIDE BY SIDE, if the
 * container is wide enough. The keyboard takes 320 px of the window's height;
 * what a desktop or a tablet in landscape has left over is width. Stacked, a
 * 200 px palette shows one row of recommendation and two classes; side by
 * side it shows four rows and five classes.
 */
export const PALETTE_WIDE_BELOW = 300;
/** Width of the side-by-side palette, and the least the container must offer for it. */
export const PALETTE_WIDE_WIDTH = 760;
export const PALETTE_WIDE_MIN = 620;

export type PaletteSide = "below" | "above";

/**
 * What is decided **once** per opening and then kept: the side, the number of
 * recommendation rows, the layout. All would otherwise change while the
 * learner types — a fraction grows the field box by 70 px (measured: 143 →
 * 210), and a palette that changed sides at that moment would be exactly the
 * jump criterion 6 rules out.
 *
 * `reach` is a RATCHET. Measured in the browser: with the palette simply
 * hanging on the box's lower edge, inserting a fraction moved every key 67 px
 * down — under the finger that was about to tap the next one — and the first
 * typed character moved them 25 px back up. So the palette only ever gives
 * way, and only as far as the box has actually reached during this opening:
 * it moves when the formula gets taller than it has been so far, and never
 * comes back.
 */
export type PaletteDecision = {
  readonly side: PaletteSide;
  /** Rows of the reserved recommendation field in the stacked layout. */
  readonly rows: 1 | 2 | 3;
  /** Recommendation and stock side by side instead of stacked. */
  readonly wide: boolean;
  /** The furthest the box has reached towards the palette: its lowest bottom (below) or highest top (above). */
  readonly reach: number;
};

export type PlacementInput = {
  /** Where the top left corner of the visible formula belongs. */
  readonly anchor: { readonly left: number; readonly top: number };
  /** Measured distance from the box corner to the formula corner. */
  readonly inset: { readonly x: number; readonly y: number };
  /** The field box alone — without the palette. */
  readonly box: { readonly width: number; readonly height: number };
  /** The container; `top` in window coordinates. */
  readonly bounds: { readonly top: number; readonly width: number; readonly height: number };
  readonly viewportHeight: number;
  /** MathLive's virtual keyboard is on screen — only then its strip is kept free. */
  readonly keyboardVisible: boolean;
  /** The decision of an earlier placement of the same opening, or `null`. */
  readonly decided: PaletteDecision | null;
};

export type Placement = {
  readonly left: number;
  readonly top: number;
  /** The field box opened upwards: its lower edge sits `FLIP_GAP` above the anchor. */
  readonly flipped: boolean;
  readonly palette: PaletteDecision & {
    /** Upper edge, container relative. */
    readonly top: number;
    /** Bounded by the room on its side — never by its content. */
    readonly height: number;
    /** Left edge and width, container relative like `left`/`top` of the box. */
    readonly left: number;
    readonly width: number;
  };
};

/** The lowest line anything may reach: container bottom or keyboard edge, whichever is higher up. */
export function lowerLimit(
  input: Pick<PlacementInput, "bounds" | "viewportHeight" | "keyboardVisible">,
): number {
  const reserve = input.keyboardVisible ? KEYBOARD_RESERVE : 0;
  const keyboardLimit = input.viewportHeight - reserve - input.bounds.top;
  return Math.min(input.bounds.height, keyboardLimit);
}

function rowsFor(height: number): 1 | 2 | 3 {
  if (height >= 340) return 3;
  if (height >= 270) return 2;
  return 1;
}

export function placeEditor(input: PlacementInput): Placement {
  const { anchor, inset, box, bounds, decided } = input;
  const limit = lowerLimit(input);

  const wantLeft = anchor.left - inset.x;
  const wantTop = anchor.top - inset.y;

  /*
   * Clamped to the own container, not to the window: `anchor` is container
   * relative, and as a workspace next to the chat the box would otherwise
   * wander under the chat panel and be cut off there.
   */
  const maxTop = Math.max(EDGE, limit - box.height - EDGE);
  const maxLeft = Math.max(EDGE, bounds.width - box.width - EDGE);

  /*
   * The box opens downwards, formula on the anchor. Only when the box ALONE
   * does not fit below — a strip of about its own height above the keyboard
   * edge — it opens upwards: lower edge at the anchor, so the clicked point
   * stays visible right below it instead of being covered.
   */
  const flipped = wantTop > maxTop;
  const left = Math.min(Math.max(EDGE, wantLeft), maxLeft);
  const top = Math.min(Math.max(EDGE, flipped ? anchor.top - box.height - FLIP_GAP : wantTop), maxTop);

  /*
   * A box that opened upwards ends `FLIP_GAP` above the clicked point — a
   * palette hanging right below it would lie exactly ON that point (found by
   * the property test, not by looking). So below a flipped box the palette
   * starts under the point, and leaves a window around it.
   */
  const lowestCovered = flipped
    ? Math.max(top + box.height, anchor.top + CLICK_WINDOW - PALETTE_GAP)
    : top + box.height;
  const roomBelow = limit - EDGE - (lowestCovered + PALETTE_GAP);
  const roomAbove = top - PALETTE_GAP - EDGE;

  /*
   * What opens, opens downwards — unless there is really no room: then
   * upwards, cleanly above the box, never across it. "No room" means less than
   * a comfortable palette AND less than above. Upwards only if the palette
   * really fits there: above, an overflow would be cut off at the container's
   * upper edge, head first; below, it runs under the keyboard edge, and the
   * head with the info line stays visible.
   */
  const side: PaletteSide =
    decided?.side ??
    (roomBelow < PALETTE_COMFORT && roomAbove >= PALETTE_MIN && roomAbove > roomBelow
      ? "above"
      : "below");
  const reach =
    side === "below"
      ? Math.max(decided?.reach ?? -Infinity, lowestCovered)
      : Math.min(decided?.reach ?? Infinity, top);
  const room = side === "below" ? limit - EDGE - (reach + PALETTE_GAP) : reach - PALETTE_GAP - EDGE;
  const height = Math.round(Math.min(PALETTE_PREFERRED, Math.max(PALETTE_MIN, room)));
  const paletteTop = side === "below" ? reach + PALETTE_GAP : reach - PALETTE_GAP - height;

  const available = bounds.width - 2 * EDGE;
  const wide = decided?.wide ?? (height < PALETTE_WIDE_BELOW && available >= PALETTE_WIDE_MIN);
  const width = wide ? Math.min(PALETTE_WIDE_WIDTH, available) : box.width;
  // Left edge with the box where that fits, otherwise pushed in from the right.
  const paletteLeft = Math.max(EDGE, Math.min(left, bounds.width - width - EDGE));

  return {
    left,
    top,
    flipped,
    palette: {
      side,
      rows: decided?.rows ?? rowsFor(height),
      wide,
      reach,
      top: paletteTop,
      height,
      left: paletteLeft,
      width,
    },
  };
}
