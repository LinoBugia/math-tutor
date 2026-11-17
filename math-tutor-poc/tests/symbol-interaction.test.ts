/**
 * The interaction model at the symbol — assignment 41, criteria 3 and 4.
 *
 * The two conditions of the assignment are properties of reachability, so they
 * are checked on the transition function (`lib/symbols/interaction.ts`), by
 * walking it: with the events a TABLET has — no pointer-over, no right-click —
 * every symbol can be inserted and every symbol can be explained; ten
 * insertions in a row open nothing; and Escape leads out of every state.
 *
 * Then the seams: the editor really runs on this model and has no second way
 * around it, the one `i` is a real button in every state, and nothing in the
 * CSS hides it behind a hover.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { SymbolInfoLine } from "../src/components/symbol-info-line.ts";
import { STRINGS, interpolate, type Translate } from "../src/lib/i18n.ts";
import {
  INITIAL_INTERACTION,
  TOUCH_EVENT_TYPES,
  interact,
  type InteractionEffect,
  type InteractionEvent,
  type InteractionState,
} from "../src/lib/symbols/interaction.ts";
import { AT_LEAST_SYMBOLS, deliveredCatalog } from "./catalog-support.ts";

/** The symbols of the catalog the host delivers (order 49b) — the ids the model walks over. */
const SYMBOLE = deliveredCatalog().symbols;

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path: string) => readFileSync(join(root, path), "utf8");
const code = (path: string) =>
  read(path)
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");
const t: Translate = (key, values) => interpolate(STRINGS.en[key], values);

/** Runs events and collects the effects. Throws if an event is not a touch event. */
function walk(
  events: readonly InteractionEvent[],
  from: InteractionState = INITIAL_INTERACTION,
  { touchOnly = true } = {},
): { state: InteractionState; effects: InteractionEffect[]; states: InteractionState[] } {
  let state = from;
  const effects: InteractionEffect[] = [];
  const states: InteractionState[] = [];
  for (const event of events) {
    if (touchOnly) {
      assert.ok(TOUCH_EVENT_TYPES.includes(event.type), `${event.type} does not exist on a tablet`);
    }
    const step = interact(state, event);
    state = step.state;
    states.push(state);
    if (step.effect !== null) effects.push(step.effect);
  }
  return { state, effects, states };
}

// --- Criterion 3: both actions without hover and without right-click ----------

test("the touch events contain neither pointing nor the secondary click", () => {
  // The guard of the guard: if someone adds "point" to the list, every test below proves nothing.
  assert.ok(!TOUCH_EVENT_TYPES.includes("point"));
  assert.ok(!TOUCH_EVENT_TYPES.includes("secondary"));
  assert.ok(TOUCH_EVENT_TYPES.includes("press"));
  assert.ok(TOUCH_EVENT_TYPES.includes("toggle-inspect"));
});

test("every symbol of the catalog can be INSERTED with a press alone", () => {
  assert.ok(SYMBOLE.length >= AT_LEAST_SYMBOLS, `only ${SYMBOLE.length} symbols`);
  for (const symbol of SYMBOLE) {
    const { effects, state } = walk([{ type: "press", id: symbol.id }]);
    assert.deepEqual(effects, [{ kind: "insert", id: symbol.id }]);
    assert.equal(state.explained, null, "a press opened something");
  }
});

test("every symbol of the catalog can be EXPLAINED without hover and without right-click", () => {
  for (const symbol of SYMBOLE) {
    const { effects, state } = walk([{ type: "toggle-inspect" }, { type: "press", id: symbol.id }]);
    assert.equal(state.explained, symbol.id, `${symbol.id} is not explained`);
    assert.deepEqual(effects, [], `${symbol.id}: reading about a symbol inserted something`);
    assert.equal(state.inspecting, false, "the pick is one shot and must be used up");
  }
});

test("information never costs an insertion, and insertion from the explanation is one press", () => {
  const opened = walk([{ type: "toggle-inspect" }, { type: "press", id: "plus" }]);
  const inserted = walk([{ type: "insert-explained" }], opened.state);
  assert.deepEqual(inserted.effects, [{ kind: "insert", id: "plus" }]);
  assert.equal(inserted.state.explained, null);
});

// --- Criterion 4: ten insertions, nothing to dismiss ---------------------------

test("ten insertions in a row open nothing and arm nothing", () => {
  const ids = SYMBOLE.slice(0, 10).map((symbol) => symbol.id);
  assert.equal(ids.length, 10);
  const { effects, states } = walk(ids.map((id) => ({ type: "press", id }) as const));
  assert.deepEqual(
    effects,
    ids.map((id) => ({ kind: "insert", id })),
  );
  for (const state of states) {
    assert.equal(state.explained, null, "an explanation opened while inserting");
    assert.equal(state.inspecting, false);
  }
});

test("the armed pick is ONE shot: the press after it inserts again", () => {
  const { effects, state } = walk([
    { type: "toggle-inspect" },
    { type: "press", id: "plus" },
    { type: "close-explanation" },
    { type: "press", id: "minus" },
    { type: "press", id: "plus" },
  ]);
  assert.deepEqual(effects, [
    { kind: "insert", id: "minus" },
    { kind: "insert", id: "plus" },
  ]);
  assert.equal(state.explained, null);
});

test("an armed i is forgotten when the learner types, and can be taken back by pressing it again", () => {
  const typed = walk([{ type: "toggle-inspect" }, { type: "field-input" }, { type: "press", id: "plus" }]);
  assert.deepEqual(typed.effects, [{ kind: "insert", id: "plus" }]);
  const takenBack = walk([{ type: "toggle-inspect" }, { type: "toggle-inspect" }, { type: "press", id: "plus" }]);
  assert.deepEqual(takenBack.effects, [{ kind: "insert", id: "plus" }]);
});

// --- The shortcuts are shortcuts ----------------------------------------------

test("pointing names a symbol and does nothing else — it cannot obstruct inserting", () => {
  const pointed = walk([{ type: "point", id: "plus" }], INITIAL_INTERACTION, { touchOnly: false });
  assert.deepEqual(pointed.state, { inspecting: false, current: "plus", explained: null });
  assert.deepEqual(pointed.effects, []);
  // Pointing at what is already current returns the SAME state: no re-render per pointer move.
  const again = interact(pointed.state, { type: "point", id: "plus" });
  assert.equal(again.state, pointed.state);
});

test("the secondary click reaches exactly the state that i + press reaches", () => {
  const shortcut = walk([{ type: "secondary", id: "plus" }], INITIAL_INTERACTION, { touchOnly: false });
  const longWay = walk([{ type: "toggle-inspect" }, { type: "press", id: "plus" }]);
  assert.deepEqual(shortcut.state, longWay.state);
  assert.deepEqual(shortcut.effects, []);
});

// --- No state without a way out -------------------------------------------------

test("from every reachable state, Escape leads out of the editor in at most three presses", () => {
  // Every state the model can be in: 2 × 2 × 2 combinations over one symbol.
  const states: InteractionState[] = [];
  for (const inspecting of [false, true])
    for (const current of [null, "plus"])
      for (const explained of [null, "plus"]) states.push({ inspecting, current, explained });
  assert.equal(states.length, 8);
  for (const start of states) {
    let state = start;
    let closed = false;
    for (let presses = 0; presses < 3 && !closed; presses++) {
      const step = interact(state, { type: "escape" });
      state = step.state;
      closed = step.effect?.kind === "close-editor";
    }
    assert.ok(closed, `no way out of ${JSON.stringify(start)}`);
  }
  // And the order: what opened last closes first, the formula is lost last.
  const first = interact({ inspecting: false, current: "plus", explained: "plus" }, { type: "escape" });
  assert.equal(first.effect, null);
  assert.equal(first.state.explained, null);
});

// --- The seams -------------------------------------------------------------------

test("the one i is a real button in every state — rendered, labelled, never disabled", () => {
  for (const props of [
    { label: null, inspecting: false },
    { label: "Plus sign", inspecting: false },
    { label: "Plus sign", inspecting: true },
  ]) {
    const html = renderToStaticMarkup(
      createElement(SymbolInfoLine, { ...props, t, onToggleInspect: () => undefined }),
    );
    assert.equal(html.split("<button").length - 1, 1, html);
    assert.ok(html.includes(`aria-pressed="${props.inspecting}"`), html);
    assert.ok(html.includes('aria-label="Explain a symbol"'), html);
    assert.ok(!html.includes("disabled"), html);
  }
  const named = renderToStaticMarkup(
    createElement(SymbolInfoLine, { label: "Plus sign", inspecting: false, t, onToggleInspect: () => undefined }),
  );
  assert.ok(named.includes(">Plus sign<"), "the line does not name the symbol");
});

test("no CSS rule makes the i or a symbol key depend on hover to be visible", () => {
  const css = read("src/styles.css").replace(/\/\*[\s\S]*?\*\//g, "");
  const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((match) => ({
    selector: match[1].trim(),
    body: match[2],
  }));
  const ours = rules.filter((rule) => /symbol-info-line|symbol-chip/.test(rule.selector));
  assert.ok(ours.length >= 8, `only ${ours.length} rules for the info line and the keys`);
  for (const rule of ours) {
    assert.ok(
      !/(?<![-\w])(opacity\s*:|visibility\s*:\s*hidden|display\s*:\s*none)/.test(rule.body),
      `${rule.selector} switches visibility: ${rule.body.trim()}`,
    );
  }
  // The per-key i of assignment 40, revealed on hover, is gone.
  assert.ok(!css.includes("symbol-chip__info"), "the hover-revealed i is back");
});

test("the editor runs on the model — and has no way around it", () => {
  /*
   * Since order 49b the keys are rendered by `SymbolPalette.tsx` and the model
   * is run by the editor; the seam between them is ONE callback, `onSymbol`,
   * that carries the model's own event type. So the wiring is checked on both
   * sides of it.
   */
  const editor = code("src/components/InlineMathEditor.tsx");
  const palette = code("src/components/SymbolPalette.tsx");
  // Every symbol key: a press, and the two shortcuts.
  assert.ok(palette.includes('onSymbol("press", item.id, event.currentTarget)'));
  assert.ok(palette.includes('onSymbol("secondary", item.id, event.currentTarget)'));
  assert.ok(palette.includes('onSymbol("point", item.id, null)'));
  // The three actions a key can report are exactly three of the model's events.
  assert.ok(palette.includes('export type SymbolKeyAction = "press" | "secondary" | "point";'));
  // And the editor hands each of them to the model unchanged — it has no branch of its own.
  assert.ok(editor.includes("send({ type: action, id });"), "the keys do not reach the model");
  assert.ok(editor.includes("onSymbol={onSymbol}"), "the palette is not wired to the model");
  // The i itself is wired — not merely the event mentioned somewhere (the first
  // version of this line stayed green with the i disconnected: red check C).
  const line = palette.slice(palette.indexOf("<SymbolInfoLine"), palette.indexOf("/>", palette.indexOf("<SymbolInfoLine")));
  assert.ok(line.includes("onToggleInspect={onToggleInspect}"), line);
  assert.ok(line.includes("inspecting={interaction.inspecting}"), line);
  assert.ok(editor.includes('onToggleInspect={() => send({ type: "toggle-inspect" })}'), "the i is not wired");
  // Insertion from the palette happens in exactly one place: the effect of the model.
  assert.equal(editor.split("insertNotation(").length - 1, 1, "a second way to insert");
  assert.ok(!palette.includes("insert("), "the palette inserts by itself");
  // The context menu is taken over on the symbol key and nowhere else.
  assert.equal(editor.split("onContextMenu").length - 1, 0, "the editor overrides a context menu");
  assert.equal(palette.split("onContextMenu").length - 1, 1, "the context menu is overridden elsewhere");
  const key = palette.slice(palette.indexOf("const chip ="), palette.indexOf("const headingRow ="));
  assert.ok(key.includes("onContextMenu"), "not on the key");
  // Hover handlers only feed `point` — nothing else hangs on the pointer being over something.
  let hovers = 0;
  for (const handler of ["onPointerEnter", "onMouseEnter", "onMouseOver", "onPointerOver"]) {
    for (const source of [editor, palette]) {
      for (const match of source.matchAll(new RegExp(`${handler}=\\{([^\\n]*)\\}`, "g"))) {
        assert.ok(match[1].includes('onSymbol("point"'), `${handler} does more than pointing: ${match[1]}`);
        hovers += 1;
      }
    }
  }
  assert.equal(hovers, 1, "the one hover handler of the key was not found");
  assert.ok(!palette.includes("title={item.label}"), "the native tooltip is back on the keys");
});
