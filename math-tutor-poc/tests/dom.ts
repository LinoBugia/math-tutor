/**
 * Rendering real components to their DOM in the Node test run — order 55.
 *
 * `tests/register-hooks.mjs` lets this run load `.tsx` and stylesheets. What is
 * left for a test that wants the markup of a component is three small things,
 * and they are here so that no test grows its own copy:
 *
 *   1. **Loading a `.tsx` module without type-checking it here.** The tests
 *      project (`tsconfig.tests.json`) deliberately has no DOM types; a static
 *      `import` of a component would pull its DOM code into that check. A
 *      dynamic import with a computed path is typed `any` and is checked where
 *      it belongs, in `tsconfig.app.json`. The caller names the shape it uses.
 *   2. **A `localStorage` that forgets.** `react-resizable-panels` reads its
 *      stored layout while rendering (`useDefaultLayout`). There is no storage
 *      in Node; this one answers "nothing stored" and keeps nothing.
 *   3. **One known warning, silenced — and only that one.** React warns once per
 *      component that `useLayoutEffect` does nothing on the server. That is true
 *      and harmless here: layout effects measure, they do not decide what is in
 *      the DOM. Every other message still reaches the console.
 *
 * `renderToStaticMarkup` gives the markup React would put into the DOM on the
 * first render, with no effect run. For the questions of order 55 — *is this
 * part there at all?* — that is the DOM to ask.
 */
import { renderToStaticMarkup } from "react-dom/server";
import type { ReactElement } from "react";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");

const memoryless = {
  getItem: () => null,
  setItem: () => undefined,
  removeItem: () => undefined,
  clear: () => undefined,
  key: () => null,
  length: 0,
};

/*
 * Defined, not assigned after a look: Node 26 has an experimental
 * `localStorage` of its own whose getter warns when read without
 * `--localstorage-file`. Defining the property never calls that getter.
 */
Object.defineProperty(globalThis, "localStorage", {
  value: memoryless,
  configurable: true,
  writable: true,
});

/** A `.tsx` module of this tree, by its path from the tree's root. */
export async function loadTsx<T>(relativePath: string): Promise<T> {
  const url = pathToFileURL(join(root, relativePath)).href;
  return (await import(url)) as T;
}

const LAYOUT_EFFECT_WARNING = "useLayoutEffect does nothing on the server";

/** The markup of an element — the DOM of its first render. */
export function renderDom(element: ReactElement): string {
  const original = console.error;
  console.error = (...args: unknown[]) => {
    if (typeof args[0] === "string" && args[0].includes(LAYOUT_EFFECT_WARNING)) return;
    original(...args);
  };
  try {
    return renderToStaticMarkup(element);
  } finally {
    console.error = original;
  }
}

/** How often a `data-…` marker stands in the markup — a count, not a guess. */
export function countMarker(html: string, name: string, value: string): number {
  return html.split(`${name}="${value}"`).length - 1;
}
