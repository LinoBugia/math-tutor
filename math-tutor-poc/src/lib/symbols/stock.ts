/**
 * The stock — every symbol class, always — assignment 40, §2.
 *
 * Until assignment 40 one filter did two jobs: the palette rule
 * `Vereinigung(fach) ∩ stufe` decided what was *recommended* and, at the same
 * time, what was *visible at all*. Without a loaded exercise the editor fell
 * back to the 38 quick building blocks, and nothing of the 34 classes could be
 * guessed. This module is the other half of the answer: the stock is the whole
 * catalog, grouped by class, independent of any exercise.
 *
 * Two places, two questions (assignment 40 §2):
 *
 *   * **the stock** (this module) answers "what is there at all?" — every class
 *     of the catalog, in catalog order, each with its symbols;
 *   * **the recommendation** (`paletteFuer()` in `palette.ts`) answers "what
 *     does *this* exercise need?" — it highlights, it never hides.
 *
 * The rule itself is untouched and lives in `palette.ts`; this module only
 * reads the catalog the host delivered (`catalog.ts`, order 49b). Like
 * `palette.ts` it calls no host, no `fetch`, no React, no DOM — so it can be
 * checked in the Node test run.
 *
 * The bundling by kind is gone on purpose: the notation groups share one kind,
 * and until assignment 40 that data field had silently become one UI button
 * ("Notation and Greek letters"). Here every class is one entry; its kind may
 * decide what it carries, never a merge — and the order is simply the
 * catalog's.
 *
 * ## What is deliberately absent (B-4, nine limits, point 9)
 *
 * A subexercise's classes *grow* once module B or C has written — a named,
 * accepted exception (`ABNAHME-30-2026-09-08.md` §4). The recommendation may
 * change because of it, but it must not *comment* on it: no "new since",
 * no badge, no highlight of the growth. This module therefore keeps **no
 * history** — no previous class list, no diff, no timestamp. Everything here is
 * a function of the catalog and of the current list, and nothing else.
 */
import { getCatalog, type CatalogClass, type CatalogSymbol, type SymbolCatalog } from "./catalog";

/**
 * One entry of the stock: a class and the symbols that carry its id.
 *
 * Since order 49b the catalog has four kinds of classes, and each is one entry:
 * a topic and a notation group carry the symbols that name them in `classIds`,
 * a stage carries the symbols whose one stage it is, and a **superclass
 * carries none** — it only names what its topics have in common
 * (`stockRows()`). Two moves still reach every symbol: a class, a symbol.
 */
export type StockEntry = {
  readonly klasse: CatalogClass;
  readonly symbole: readonly CatalogSymbol[];
};

function symbolsOf(catalog: SymbolCatalog, klasse: CatalogClass): readonly CatalogSymbol[] {
  if (klasse.kind === "superclass") return [];
  if (klasse.kind === "stage") {
    return catalog.symbols.filter((symbol) => symbol.stageClassId === klasse.id);
  }
  return catalog.symbols.filter((symbol) => symbol.classIds.includes(klasse.id));
}

/**
 * Built once per catalog: a catalog does not change after it was read, and the
 * editor opens and closes often. A new answer of the host is a new catalog
 * object and gets its own stock.
 */
const STOCKS = new WeakMap<SymbolCatalog, readonly StockEntry[]>();

/**
 * Every class of the catalog, in catalog order, with its symbols.
 *
 * **Equality with the catalog is the contract**, not a lower bound: the stock
 * has exactly as many entries as the catalog has classes, whether or not an
 * exercise is loaded and whatever `symbol_classes` says.
 * `tests/symbol-stock.test.ts` holds that equality.
 */
export function symbolStock(catalog: SymbolCatalog): readonly StockEntry[] {
  let stock = STOCKS.get(catalog);
  if (stock === undefined) {
    stock = catalog.classes.map((klasse) => ({ klasse, symbole: symbolsOf(catalog, klasse) }));
    STOCKS.set(catalog, stock);
  }
  return stock;
}

/** What stands above a run of classes in the list: a superclass, or the kind of the classes. */
export type StockHeading =
  | { readonly by: "superclass"; readonly klasse: CatalogClass }
  | { readonly by: "kind"; readonly kind: "notation" | "stage" };

export type StockRow =
  | { readonly row: "heading"; readonly heading: StockHeading }
  | { readonly row: "class"; readonly entry: StockEntry };

/**
 * The stock as the list shows it: every class that carries symbols, in the
 * catalog's order, with a heading wherever a new group begins.
 *
 * The catalog lists its superclasses first and their topics after them, group
 * by group. A superclass carries no symbols, so as a row of its own it would be
 * a row that opens nothing; instead it stands as the **heading** above its
 * topics. Notation groups and stages have no superclass — their heading is
 * their kind, named by the surface. A heading is no button and no third move:
 * class and symbol stay the two moves of assignment 40.
 *
 * A heading is emitted whenever the group changes, so topics of one superclass
 * that the catalog does not list together simply get their heading twice.
 */
export function stockRows(catalog: SymbolCatalog): readonly StockRow[] {
  const rows: StockRow[] = [];
  let group: string | null = null;
  for (const entry of symbolStock(catalog)) {
    const { kind, parentId } = entry.klasse;
    if (kind === "superclass") continue;
    const next = kind === "topic" ? `superclass:${parentId}` : `kind:${kind}`;
    if (next !== group) {
      group = next;
      const parent = kind === "topic" && parentId !== null ? catalog.classById.get(parentId) : undefined;
      if (kind !== "topic") rows.push({ row: "heading", heading: { by: "kind", kind } });
      else if (parent !== undefined) rows.push({ row: "heading", heading: { by: "superclass", klasse: parent } });
    }
    rows.push({ row: "class", entry });
  }
  return rows;
}

/**
 * The symbol behind an id in the catalog of this page, or `null` — the
 * explanation panel resolves its content from here. `null` too while no
 * catalog is loaded: before *Connect to TIHS* there is no symbol to resolve.
 */
export function symbolById(id: string): CatalogSymbol | null {
  return getCatalog()?.symbolById.get(id) ?? null;
}

/*
 * ## Memory of the palette's own state — session only
 *
 * Which classes a learner has expanded, and whether the palette is folded
 * away, survives closing and reopening the editor. It is UI state and nothing
 * more: it is not persisted, it is not sent anywhere, and it says nothing about
 * an exercise. Held here rather than in the component so that the decision is
 * checkable without a browser, and so that a remount of the editor (every
 * click into the canvas is one) does not start from scratch.
 */
let expandedClasses: ReadonlySet<string> = new Set();
let paletteHidden = false;

export function getExpandedClasses(): ReadonlySet<string> {
  return expandedClasses;
}

export function setExpandedClasses(ids: ReadonlySet<string>): void {
  expandedClasses = new Set(ids);
}

export function isPaletteHidden(): boolean {
  return paletteHidden;
}

export function setPaletteHidden(hidden: boolean): void {
  paletteHidden = hidden;
}

/** Initial state — for tests. */
export function resetPaletteMemory(): void {
  expandedClasses = new Set();
  paletteHidden = false;
}
