/**
 * The stock and the recommendation — assignment 40, §2 and §5, criteria 1, 2,
 * 3 and 6.
 *
 * One filter used to do two jobs: the palette rule decided what was
 * recommended and, at the same time, what was visible at all. Since
 * assignment 40 there are two places with two questions — the stock ("what is
 * there at all?", every class, always) and the recommendation ("what does this
 * exercise need?", the rule, highlighting only). These tests hold the split:
 *
 *   1. the stock lists **every** class of the catalog — equality, not a lower
 *      bound — whether or not an exercise is loaded;
 *   2. the two notation classes are two entries, not one;
 *   3. the recommendation hides nothing: with two subject classes, a third
 *      class is still two moves away (class, symbol);
 *   4. point 9 of the nine limits: a grown class list changes the
 *      recommendation but leaves no trace of the growth — no field, no memory,
 *      no word about it;
 *   5. the seams: the editor reads the stock, the app feeds the store from the
 *      chosen subexercise, and the fake host sends ids the catalog knows.
 *
 * The rule itself (`paletteFuer`) is unchanged and stays under
 * `symbol-palette.test.ts`.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { getCatalog, resetCatalog } from "../src/lib/symbols/catalog.ts";
import { paletteFuer } from "../src/lib/symbols/palette.ts";
import * as stockModule from "../src/lib/symbols/stock.ts";
import {
  getExpandedClasses,
  isPaletteHidden,
  resetPaletteMemory,
  setExpandedClasses,
  setPaletteHidden,
  stockRows,
  symbolById,
  symbolStock,
} from "../src/lib/symbols/stock.ts";
import {
  getAktiveSymbolklassen,
  resetSymbolklassen,
  setAktiveSymbolklassen,
} from "../src/lib/symbols/aktive-klassen.ts";
import { STRINGS } from "../src/lib/i18n.ts";
import {
  AT_LEAST_CLASSES,
  AT_LEAST_SYMBOLS,
  deliveredCatalog,
  installDelivered,
  tinyCatalog,
} from "./catalog-support.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path: string) => readFileSync(join(root, path), "utf8");

/** Only the code, without comments — the files explain at length what they do NOT do. */
const code = (path: string) =>
  read(path)
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");

/**
 * The catalog the host delivers, read once (order 49b). Until then these tests
 * read two generated files of the client tree; the lower bounds against the
 * empty set now stand in `tests/catalog-support.ts`.
 */
const CATALOG = deliveredCatalog();
const SYMBOL_KLASSEN = CATALOG.classes;
const SYMBOLE = CATALOG.symbols;

const kinds = (kind: string) => SYMBOL_KLASSEN.filter((klasse) => klasse.kind === kind).map((klasse) => klasse.id);

// --- Criterion 1: the stock is the whole catalog ------------------------------

test("the stock lists every class of the catalog — equality, not a lower bound", () => {
  const stock = symbolStock(CATALOG);
  assert.ok(SYMBOL_KLASSEN.length >= AT_LEAST_CLASSES, `only ${SYMBOL_KLASSEN.length} classes`);
  assert.equal(stock.length, SYMBOL_KLASSEN.length);
  // Same classes, same order — the catalog's, not one derived from the kind.
  assert.deepEqual(
    stock.map((entry) => entry.klasse.id),
    SYMBOL_KLASSEN.map((klasse) => klasse.id),
  );
  for (const entry of stock) {
    if (entry.klasse.kind === "superclass") {
      // Order 49b: a superclass carries no symbols — it is the heading over its topics.
      assert.equal(entry.symbole.length, 0, `${entry.klasse.id} carries symbols`);
      continue;
    }
    assert.ok(entry.symbole.length > 0, `${entry.klasse.id} has no symbols`);
    for (const symbol of entry.symbole) {
      const carries =
        entry.klasse.kind === "stage"
          ? symbol.stageClassId === entry.klasse.id
          : symbol.classIds.includes(entry.klasse.id);
      assert.ok(carries, `${symbol.id} in ${entry.klasse.id}`);
    }
  }
  // Built once per catalog, and anew for another one.
  assert.equal(symbolStock(CATALOG), stock);
  assert.notEqual(symbolStock(deliveredCatalog()), stock);
});

test("in the list every superclass stands above its topics — and two moves still reach every symbol", () => {
  const rows = stockRows(CATALOG);
  const superclasses = kinds("superclass");
  assert.ok(superclasses.length >= 5, `only ${superclasses.length} superclasses`);

  // The rows are every class that carries symbols, in the catalog's order — nothing dropped, nothing moved.
  const classRows = rows.flatMap((item) => (item.row === "class" ? [item.entry.klasse.id] : []));
  assert.deepEqual(
    classRows,
    SYMBOL_KLASSEN.filter((klasse) => klasse.kind !== "superclass").map((klasse) => klasse.id),
  );

  let above: string | null = null;
  const headings: string[] = [];
  for (const item of rows) {
    if (item.row === "heading") {
      above = item.heading.by === "superclass" ? item.heading.klasse.id : `kind:${item.heading.kind}`;
      headings.push(above);
      continue;
    }
    const { kind, parentId, id } = item.entry.klasse;
    // The heading above a class is its own superclass, or its kind — never another group's.
    assert.equal(above, kind === "topic" ? parentId : `kind:${kind}`, `${id} stands under ${above}`);
  }
  // Each superclass once, in the catalog's order, then the two kinds without one.
  assert.deepEqual(headings, [...superclasses, "kind:notation", "kind:stage"]);

  // Two moves: a class row, then one of its symbols. A heading is no move.
  const reachable = new Set(
    rows.flatMap((item) => (item.row === "class" ? item.entry.symbole.map((symbol) => symbol.id) : [])),
  );
  assert.equal(reachable.size, SYMBOLE.length);
});

test("every symbol of the catalog is in the stock, under each of its classes and under its stage", () => {
  const stock = symbolStock(CATALOG);
  assert.ok(SYMBOLE.length >= AT_LEAST_SYMBOLS, `only ${SYMBOLE.length} symbols`);
  const byClass = new Map(stock.map((entry) => [entry.klasse.id, entry.symbole]));
  for (const symbol of SYMBOLE) {
    assert.ok(symbol.classIds.length > 0, `${symbol.id} has no class`);
    for (const id of [...symbol.classIds, symbol.stageClassId]) {
      const symbols = byClass.get(id);
      assert.ok(symbols !== undefined, `${symbol.id} names unknown class ${id}`);
      assert.ok(symbols.includes(symbol), `${symbol.id} missing under ${id}`);
    }
  }
  // Every symbol reachable, nothing invented.
  const reachable = new Set(stock.flatMap((entry) => entry.symbole.map((symbol) => symbol.id)));
  assert.equal(reachable.size, SYMBOLE.length);
});

test("the stock does not depend on the exercise — same before, during and after a class list", () => {
  resetSymbolklassen();
  const before = symbolStock(CATALOG).map((entry) => [entry.klasse.id, entry.symbole.length]);
  setAktiveSymbolklassen([...kinds("topic").slice(0, 2), CATALOG.stageOrder[0]]);
  const during = symbolStock(CATALOG).map((entry) => [entry.klasse.id, entry.symbole.length]);
  resetSymbolklassen();
  const after = symbolStock(CATALOG).map((entry) => [entry.klasse.id, entry.symbole.length]);
  assert.deepEqual(during, before);
  assert.deepEqual(after, before);
  assert.equal(before.length, SYMBOL_KLASSEN.length);
});

test("symbolById resolves every symbol of the loaded catalog and nothing else", () => {
  // Before Connect to TIHS there is no catalog, and so no symbol to resolve.
  resetCatalog();
  assert.equal(symbolById(SYMBOLE[0].id), null);
  const loaded = installDelivered();
  try {
    assert.equal(getCatalog(), loaded);
    for (const symbol of loaded.symbols) assert.equal(symbolById(symbol.id), symbol);
    assert.equal(symbolById("does-not-exist"), null);
    assert.equal(symbolById(""), null);
  } finally {
    resetCatalog();
  }
});

// --- Criterion 3: two notation classes, two entries ---------------------------

test("the notation groups are entries of the stock each, not one button", () => {
  const stock = symbolStock(CATALOG);
  const groups = kinds("notation");
  // Order 49: three groups instead of the two classes of the first vocabulary.
  assert.ok(groups.length >= 3, `only ${groups.length} notation groups`);
  for (const id of groups) {
    const entries = stock.filter((entry) => entry.klasse.id === id);
    assert.equal(entries.length, 1, `${id} is not exactly one entry`);
    assert.ok(entries[0].symbole.length >= 10, `${id} carries only ${entries[0].symbole.length} symbols`);
  }
  // No entry of the stock is a merge: each carries exactly one class.
  assert.equal(new Set(stock.map((entry) => entry.klasse.id)).size, stock.length);
  // The collective label is gone from both languages.
  for (const language of ["de", "en"] as const) {
    assert.ok(!("palette.notation" in STRINGS[language]), `${language} still has the merged label`);
  }
});

// --- Criterion 2: the recommendation hides nothing ----------------------------

test("with two subject classes a third class is still two moves away: class, symbol", () => {
  const topics = kinds("topic");
  const classes = [topics[0], topics[1], CATALOG.stageOrder[0]];
  const recommendation = paletteFuer(CATALOG, classes);
  assert.equal(recommendation.quelle, "klassen");
  assert.ok(recommendation.symbole.length > 0, "the recommendation is empty");

  const stock = symbolStock(CATALOG);
  assert.equal(stock.length, SYMBOL_KLASSEN.length, "the recommendation shrank the stock");

  // Third classes, not named by the exercise: first move — the class entry.
  const recommended = new Set(recommendation.symbole.map((symbol) => symbol.id));
  let checked = 0;
  for (const third of stock) {
    if (third.klasse.kind !== "topic" || classes.includes(third.klasse.id)) continue;
    // Second move — a symbol of it that the recommendation does not carry.
    const outside = third.symbole.filter((symbol) => !recommended.has(symbol.id));
    assert.ok(outside.length > 0, `${third.klasse.id} has no symbol outside the recommendation`);
    checked += 1;
  }
  assert.ok(checked >= 40, `only ${checked} third classes checked`);

  // And the classes the exercise names stay in the stock too — the recommendation
  // highlights, it does not move them out.
  for (const id of classes) {
    assert.ok(stock.some((entry) => entry.klasse.id === id), `${id} left the stock`);
  }
});

// --- Criterion 6: point 9 — a grown list leaves no trace ---------------------

/**
 * The words a palette must never use — about a solution, and about growth.
 *
 * B-4: a subexercise's classes grow once module B or C has written. The
 * recommendation may change, and must not say so. The list mirrors the one in
 * `solution-free.test.ts` and adds the vocabulary of change.
 */
const FORBIDDEN_PALETTE_WORDS: readonly string[] = [
  "solution",
  "solved",
  "solving",
  "answer",
  "lösung",
  "loesung",
  "gelöst",
  "geloest",
  "new since",
  "neu seit",
  "updated",
  "aktualisiert",
  "grown",
  "gewachsen",
  "zuwachs",
  "badge",
  "abzeichen",
];

/**
 * A word counts when no letter precedes it: `solutions` and `solved` count,
 * `AufgeloesterText` (a *resolved* text, `text.ts`) does not.
 */
function mentions(text: string, word: string): boolean {
  return new RegExp(`(?<!\\p{L})${word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`, "iu").test(text);
}

test("a grown class list changes the recommendation but leaves no trace of the growth", () => {
  const catalog = tinyCatalog({ baseSymbols: [] });
  const before = ["topic-a", "stage-3"];
  // The growth of report 37 §10 in kind: B and C added classes to the list.
  const after = [...before, "topic-b", "note-n"];

  const first = paletteFuer(catalog, before);
  const grown = paletteFuer(catalog, after);
  assert.ok(grown.symbole.length > first.symbole.length, "the growth changed nothing");

  // The result is a function of the current list alone: no memory of `before`.
  assert.deepEqual(paletteFuer(catalog, after), grown);
  resetSymbolklassen();
  setAktiveSymbolklassen(before);
  setAktiveSymbolklassen(after);
  assert.deepEqual([...getAktiveSymbolklassen()], after);
  resetSymbolklassen();

  /*
   * The result carries exactly these fields — none about what was added.
   * Order 49b changed one name: `ignorierteNotation` is gone, because a named
   * notation group now counts (`palette.ts`), and `superclasses` reports the
   * named classes that carry no symbols. Neither is about growth.
   */
  assert.deepEqual(Object.keys(grown).sort(), [
    "fachklassen",
    "quelle",
    "stufen",
    "superclasses",
    "symbole",
    "unbekannteKlassen",
    "vereinigung",
  ]);
  // The stock module exports exactly this — no history, no diff, no timestamp.
  assert.deepEqual(Object.keys(stockModule).sort(), [
    "getExpandedClasses",
    "isPaletteHidden",
    "resetPaletteMemory",
    "setExpandedClasses",
    "setPaletteHidden",
    "stockRows",
    "symbolById",
    "symbolStock",
  ]);
});

test("no palette text, in either language, speaks about a solution or about growth", () => {
  const texts: [string, string][] = [];
  for (const language of ["de", "en"] as const) {
    for (const [key, value] of Object.entries(STRINGS[language])) {
      if (key.startsWith("palette.")) texts.push([`${language}:${key}`, value]);
    }
  }
  assert.ok(texts.length >= 32, `only ${texts.length} palette texts — the set is too small`);
  for (const [where, text] of texts) {
    for (const word of FORBIDDEN_PALETTE_WORDS) {
      assert.ok(!mentions(text, word), `${where} says "${word}": ${text}`);
    }
  }
});

test("neither the editor nor the palette modules carry the vocabulary of growth", () => {
  for (const file of [
    "src/components/InlineMathEditor.tsx",
    "src/components/SymbolPalette.tsx",
    "src/components/symbol-explanation.ts",
    "src/lib/symbols/stock.ts",
    "src/lib/symbols/palette.ts",
    "src/lib/symbols/palette-keys.ts",
    "src/lib/symbols/catalog.ts",
  ]) {
    const source = code(file);
    for (const word of FORBIDDEN_PALETTE_WORDS) {
      assert.ok(!mentions(source, word), `${file} says "${word}" in code`);
    }
  }
});

// --- The palette's own memory -------------------------------------------------

test("expanded classes and the folded palette are remembered for the session, and resettable", () => {
  resetPaletteMemory();
  assert.deepEqual([...getExpandedClasses()], []);
  assert.equal(isPaletteHidden(), false);

  setExpandedClasses(new Set(["bruchrechnung", "trigonometrie"]));
  setPaletteHidden(true);
  assert.deepEqual([...getExpandedClasses()].sort(), ["bruchrechnung", "trigonometrie"]);
  assert.equal(isPaletteHidden(), true);

  // A copy, not the caller's set: later changes to the argument do not leak in.
  const mutable = new Set(["logik"]);
  setExpandedClasses(mutable);
  mutable.add("geometrie");
  assert.deepEqual([...getExpandedClasses()], ["logik"]);

  resetPaletteMemory();
  assert.deepEqual([...getExpandedClasses()], []);
  assert.equal(isPaletteHidden(), false);
});

// --- The seams ----------------------------------------------------------------

test("the palette shows the stock and the recommendation, and names no class id", () => {
  // Since order 49b the content of the palette is a component of its own; the
  // editor renders it and keeps what needs the browser.
  const editor = code("src/components/InlineMathEditor.tsx");
  const palette = code("src/components/SymbolPalette.tsx");
  assert.ok(editor.includes("<SymbolPalette"), "the editor does not render the palette");
  assert.ok(palette.includes("stockRows(catalog)"), "the stock is not shown");
  assert.ok(code("src/lib/symbols/stock.ts").includes("of symbolStock(catalog)"), "the rows are not the stock");
  assert.ok(palette.includes("paletteFuer(catalog, classIds"), "the palette rule is not applied");
  assert.ok(palette.includes("classEntry(catalog, item.entry)"), "the classes are not listed");
  assert.ok(palette.includes("recommendation.map(chip)"), "the recommendation is not shown");
  // The horizontal row with its overflow is gone — cause of the finding, not state of the art.
  for (const relic of ["quick-chip--more", "extraRows", "rowSizes", "quickNotationOrder", "notationsGruppen"]) {
    assert.ok(!editor.includes(relic), `the old row is back: ${relic}`);
    assert.ok(!palette.includes(relic), `the old row is back: ${relic}`);
  }
  // No class id stands in the UI as a string: ids come from the store and the catalog.
  for (const klasse of SYMBOL_KLASSEN) {
    assert.ok(!editor.includes(`"${klasse.id}"`), `the editor names ${klasse.id}`);
    assert.ok(!palette.includes(`"${klasse.id}"`), `the palette names ${klasse.id}`);
  }
});

test("the app feeds the store from the chosen subexercise — and only from there", () => {
  const app = code("src/App.tsx");
  assert.ok(
    app.includes("setAktiveSymbolklassen(chosen?.symbolClasses ?? [])"),
    "the chosen subexercise does not reach the palette",
  );
  assert.ok(
    app.includes("teil.subexerciseId === oracle.state.selectedSubexerciseId"),
    "the classes are not those of the CHOSEN subexercise",
  );
  /*
   * No module of the oracle feature imports the palette store.
   *
   * Order 55 replaced `OracleUploadPanel.tsx`, which stood in a hand-written
   * list here, by four components. The set is now read from the directory, with
   * a floor, so that the next new file is checked without anyone adding it.
   */
  const oracleFiles = readdirSync(join(root, "src/features/oracle"))
    .filter((file) => file.endsWith(".ts") || file.endsWith(".tsx"))
    .map((file) => `src/features/oracle/${file}`);
  assert.ok(oracleFiles.length >= 10, `only ${oracleFiles.length} modules in src/features/oracle`);
  for (const file of oracleFiles) {
    assert.ok(!code(file).includes("symbols/"), `${file} reaches the symbol modules`);
  }
  // Order 49b: the catalog takes the same seam. The app hands the store's own
  // function to the connection; the connection knows it only as a function.
  assert.ok(
    app.includes("useHostConnection(installCatalogAnswer)"),
    "the catalog does not reach the store through the app",
  );
  assert.ok(app.includes('from "./lib/symbols/catalog"'), "the app does not import the catalog store");
});

test("the fake host sends class ids the catalog knows", () => {
  const fake = code("dev-server/oracle-fake-service.ts");
  const literal = /symbolClasses:\s*\[([^\]]*)\]/.exec(fake);
  assert.ok(literal, "the fake sends no symbolClasses");
  const ids = [...literal[1].matchAll(/"([^"]+)"/g)].map((match) => match[1]);
  assert.ok(ids.length >= 2, "the fake sends fewer than two classes");
  for (const id of ids) assert.ok(CATALOG.classById.has(id), `the fake sends unknown class ${id}`);
  // Subject classes plus exactly one level, as module A is required to deliver.
  const palette = paletteFuer(CATALOG, ids);
  assert.equal(palette.quelle, "klassen");
  assert.equal(palette.stufen.length, 1);
  assert.deepEqual([...palette.unbekannteKlassen], []);
  assert.deepEqual([...palette.superclasses], []);
  assert.ok(palette.symbole.length > 0);
});
