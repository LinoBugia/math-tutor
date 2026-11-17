/**
 * The interaction model at the symbol — assignment 41, complaint (b).
 *
 * ## One model
 *
 *   **A symbol key inserts. Always.** Click, tap, Enter — one move, and nothing
 *   opens that would have to be closed again.
 *
 *   **The info line tells.** One line at the head of the palette names the
 *   symbol last pointed at, focused or inserted. It costs nothing to ignore.
 *
 *   **One `i` asks.** The `i` on that line arms a single pick: the NEXT symbol
 *   key explains instead of inserting, and the pick is over. Not a mode that
 *   stays — whoever goes back to inserting cannot be caught in it.
 *
 *   **Right-click is the mouse's shortcut** for `i` + symbol; pointing is the
 *   mouse's shortcut for reading a name. Neither is the only way to anything.
 *
 * ## Why a state machine in a module of its own
 *
 * The two conditions of the assignment are properties of *reachability*:
 * every action works without hover and without right-click; ten insertions in
 * a row never open anything. Reachability is checked on a transition function,
 * not on a rendered component — so the model lives here, pure, and
 * `tests/symbol-interaction.test.ts` walks it with the touch events alone.
 * The editor only translates DOM events into these events and performs the
 * effect that comes back.
 *
 * No symbol text passes through here — only ids.
 */

export type InteractionState = {
  /** Armed by the `i`: the next pressed symbol is explained instead of inserted. One shot. */
  readonly inspecting: boolean;
  /** The symbol the info line names, or `null` before any symbol was touched. */
  readonly current: string | null;
  /** The symbol whose explanation is open, or `null`. */
  readonly explained: string | null;
};

export type InteractionEvent =
  /** Click, tap, pen, Enter or Space on a symbol key — the ONE way every device has. */
  | { readonly type: "press"; readonly id: string }
  /** Right-click or the context-menu key on a symbol key. Shortcut, mouse and keyboard only. */
  | { readonly type: "secondary"; readonly id: string }
  /** The pointer is over a symbol key, or it has the keyboard focus. Shortcut, passive. */
  | { readonly type: "point"; readonly id: string }
  /** The `i` on the info line. */
  | { readonly type: "toggle-inspect" }
  | { readonly type: "escape" }
  /** The close button of the explanation. */
  | { readonly type: "close-explanation" }
  /** The insert button of the explanation. */
  | { readonly type: "insert-explained" }
  /** The learner typed into the formula — whatever was armed is forgotten. */
  | { readonly type: "field-input" };

/** What the editor has to DO after a transition. The state only says what to show. */
export type InteractionEffect =
  | { readonly kind: "insert"; readonly id: string }
  | { readonly kind: "close-editor" }
  | null;

export type InteractionStep = {
  readonly state: InteractionState;
  readonly effect: InteractionEffect;
};

export const INITIAL_INTERACTION: InteractionState = {
  inspecting: false,
  current: null,
  explained: null,
};

/** Events that exist on a tablet: no hover, no right-click. The test walks only these. */
export const TOUCH_EVENT_TYPES: readonly InteractionEvent["type"][] = [
  "press",
  "toggle-inspect",
  "escape",
  "close-explanation",
  "insert-explained",
  "field-input",
];

export function interact(state: InteractionState, event: InteractionEvent): InteractionStep {
  switch (event.type) {
    case "press":
      if (state.inspecting) {
        // The one armed pick: explain, do not insert, and the pick is used up.
        return {
          state: { inspecting: false, current: event.id, explained: event.id },
          effect: null,
        };
      }
      return {
        state: { ...state, current: event.id },
        effect: { kind: "insert", id: event.id },
      };

    case "secondary":
      return {
        state: { inspecting: false, current: event.id, explained: event.id },
        effect: null,
      };

    case "point":
      // Passive: names the symbol, opens nothing, arms nothing.
      return state.current === event.id
        ? { state, effect: null }
        : { state: { ...state, current: event.id }, effect: null };

    case "toggle-inspect":
      return { state: { ...state, inspecting: !state.inspecting }, effect: null };

    case "escape":
      // Escape closes what has opened, innermost first — and always leads out.
      if (state.explained !== null) return { state: { ...state, explained: null }, effect: null };
      if (state.inspecting) return { state: { ...state, inspecting: false }, effect: null };
      return { state, effect: { kind: "close-editor" } };

    case "close-explanation":
      return { state: { ...state, explained: null }, effect: null };

    case "insert-explained":
      if (state.explained === null) return { state, effect: null };
      return {
        state: { ...state, explained: null },
        effect: { kind: "insert", id: state.explained },
      };

    case "field-input":
      return state.inspecting
        ? { state: { ...state, inspecting: false }, effect: null }
        : { state, effect: null };
  }
}
