/**
 * What the palette shows — order 49b, checked on the rendered component.
 *
 * > DIE EIGENSCHAFT: Der Client baut keinen Katalog mehr ein. Ein geänderter
 * > Text in der Katalogantwort erscheint im i-Feld ohne Neubau. Grundzeichen
 * > sind immer oben sichtbar; die Stufenregel kommt aus dem Katalog.
 * >
 * > — start prompt of order 49b, quoted, not translated
 *
 * `SymbolPalette.tsx` is the real component the editor renders. It needs no
 * MathLive and no DOM, so it is rendered here, with `react-dom/server`, and the
 * markup is asked. Three of the four assurances of the order are properties of
 * that markup:
 *
 *   (1) **base symbols** — for every class list, also one none of whose classes
 *       carries a base symbol, exactly the catalog's base symbols stand in
 *       their own section, above the recommendation;
 *   (2) **stage rule** — the recommendation on the page is the one the
 *       catalog's rule gives; the same list under the other rule is another
 *       recommendation;
 *   (3) **no rebuild** — the page is rendered, the catalog answer changes, the
 *       page is rendered again by the same loaded modules: the changed text
 *       stands in the explanation panel. With a new revision and with the same.
 *
 * The fourth — nothing of the catalog is built in — is
 * `tests/symbol-catalog-guard.test.ts`.
 */
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createElement, type ComponentType } from "react";

import { STRINGS, interpolate, type Translate } from "../src/lib/i18n.ts";
import { createHostConnection } from "../src/features/oracle/hostConnection.ts";
import {
  getCatalog,
  installCatalogAnswer,
  readCatalogAnswer,
  resetCatalog,
  type SymbolCatalog,
} from "../src/lib/symbols/catalog.ts";
import { INITIAL_INTERACTION, interact, type InteractionState } from "../src/lib/symbols/interaction.ts";
import { QUICK_NOTATIONS } from "../src/lib/quick-notations.ts";
import {
  AT_LEAST_CLASSES,
  deliveredAnswer,
  tinyAnswer,
  wireSymbols,
  withRevision,
  type Answer,
} from "./catalog-support.ts";
import { loadTsx, renderDom } from "./dom.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const code = (path: string) =>
  readFileSync(join(root, path), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");

const { SymbolPalette } = await loadTsx<{
  SymbolPalette: ComponentType<Record<string, unknown>>;
}>("src/components/SymbolPalette.tsx");

const t: Translate = (key, values) => interpolate(STRINGS.en[key], values);

/** A text as React writes it into markup. */
function escaped(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#x27;");
}

type View = {
  catalog: SymbolCatalog | null;
  classIds?: readonly string[];
  wholeTopics?: boolean;
  expanded?: ReadonlySet<string>;
  interaction?: InteractionState;
  language?: string;
};

/** The palette as the editor renders it — the same props, a marker instead of MathLive's markup. */
function render(view: View): string {
  return renderDom(
    createElement(SymbolPalette, {
      catalog: view.catalog,
      classIds: view.classIds ?? [],
      wholeTopics: view.wholeTopics ?? false,
      expanded: view.expanded ?? new Set<string>(),
      interaction: view.interaction ?? INITIAL_INTERACTION,
      language: view.language ?? "en",
      t,
      sample: false,
      preview: (latex: string) => `<i data-face="${encodeURIComponent(latex)}"></i>`,
      className: "symbol-palette symbol-palette--below",
      onSymbol: () => undefined,
      onToggleInspect: () => undefined,
      onToggleClass: () => undefined,
      onToggleWholeTopics: () => undefined,
      onInsertExplained: () => undefined,
      onCloseExplanation: () => undefined,
    }),
  );
}

const SECTIONS = ["base", "recommendation", "stock", "quick-blocks"] as const;
type Section = (typeof SECTIONS)[number];

/** The markup of one section: from its marker to the next marker, or to the explanation panel. */
function section(html: string, name: Section): string | null {
  const start = html.indexOf(`data-palette="${name}"`);
  if (start < 0) return null;
  const ends = [
    ...SECTIONS.filter((other) => other !== name).map((other) => html.indexOf(`data-palette="${other}"`, start)),
    html.indexOf('class="symbol-explanation"', start),
  ].filter((position) => position > start);
  return html.slice(start, ends.length > 0 ? Math.min(...ends) : html.length);
}

/** The keys of a section, in the order they stand on the page. */
function keys(html: string | null): string[] {
  return html === null ? [] : [...html.matchAll(/data-symbol="([^"]+)"/g)].map((match) => match[1]);
}

const kinds = (catalog: SymbolCatalog, kind: string) =>
  catalog.classes.filter((klasse) => klasse.kind === kind).map((klasse) => klasse.id);

const DELIVERED = readCatalogAnswer(deliveredAnswer());

beforeEach(() => resetCatalog());

// --- Before Connect to TIHS ------------------------------------------------------------

test("before Connect to TIHS: the quick building blocks, the sentence that says so — and nothing of a catalog", () => {
  const html = render({ catalog: null, classIds: ["topic-a", "stage-1"] });
  assert.ok(html.includes('data-palette-source="quick-blocks"'), html.slice(0, 300));
  assert.ok(!html.includes("data-catalog-revision"), "a revision without a catalog");

  // Exactly the quick building blocks, in their order, each with its own label from i18n.
  assert.deepEqual(keys(section(html, "quick-blocks")), QUICK_NOTATIONS.map((block) => block.labelKey));
  assert.equal(keys(html).length, QUICK_NOTATIONS.length);
  for (const block of QUICK_NOTATIONS) {
    assert.ok(html.includes(`aria-label="${escaped(STRINGS.en[block.labelKey])}"`), block.labelKey);
    assert.ok(html.includes(`data-face="${encodeURIComponent(block.preview)}"`), block.labelKey);
  }

  // It says so, honestly: what is here, what is missing, and where it comes from.
  assert.ok(html.includes(escaped(STRINGS.en["palette.offline.note"])), "the palette does not say it");
  assert.ok(STRINGS.en["palette.offline.note"].includes("Connect to TIHS"));
  assert.ok(html.includes(`>${STRINGS.en["palette.offline.title"]}<`));

  // No section of the catalog, whatever classes an exercise names.
  for (const name of ["base", "recommendation", "stock"] as const) {
    assert.equal(section(html, name), null, `the section ${name} is on the page without a catalog`);
  }
  assert.ok(!html.includes('class="symbol-class"') && !html.includes("symbol-superclass"));
  // The one i is there as always — the model is the same in both states.
  assert.ok(html.includes('class="symbol-info-line__inspect"'));
});

test("before Connect to TIHS the i explains a block with the client's own sentence — no catalog text", () => {
  // The same model as with a catalog: i, then a key.
  const armed = interact(INITIAL_INTERACTION, { type: "toggle-inspect" }).state;
  const picked = interact(armed, { type: "press", id: QUICK_NOTATIONS[0].labelKey });
  assert.equal(picked.effect, null, "explaining inserted something");

  const html = render({ catalog: null, interaction: picked.state });
  const panel = html.slice(html.indexOf('class="symbol-explanation"'));
  assert.ok(html.includes("symbol-palette--explaining"));
  assert.ok(panel.includes(`>${STRINGS.en[QUICK_NOTATIONS[0].labelKey]}<`), "the block is not named");
  assert.ok(panel.includes(escaped(STRINGS.en["palette.offline.explanation"])), "the panel does not say it");
  assert.ok(!panel.includes("catalog-markdown"), "the catalog renderer ran without a catalog");

  // And a catalog installed elsewhere does not leak in while the palette is told "no catalog".
  const answer = deliveredAnswer();
  for (const symbol of wireSymbols(answer)) {
    assert.ok(!html.includes(symbol.explanations.en.markdown.slice(2, 40)), `${symbol.id}: its card is on the page`);
  }
});

// --- After it: three places, in this order -----------------------------------------------

test("with a catalog: base symbols on top, the recommendation below, the whole stock at the bottom", () => {
  const topics = kinds(DELIVERED, "topic").slice(0, 2);
  const html = render({ catalog: DELIVERED, classIds: [...topics, DELIVERED.stageOrder[1]] });
  assert.ok(html.includes('data-palette-source="catalog"'));
  assert.ok(html.includes(`data-catalog-revision="${DELIVERED.revision}"`));

  const positions = (["base", "recommendation", "stock"] as const).map((name) =>
    html.indexOf(`data-palette="${name}"`),
  );
  assert.ok(positions.every((position) => position > 0), `a section is missing: ${positions}`);
  assert.deepEqual([...positions].sort((a, b) => a - b), positions, "the sections are not in this order");
  assert.equal(section(html, "quick-blocks"), null, "the fallback is on the page next to the catalog");
  assert.ok(!html.includes(escaped(STRINGS.en["palette.offline.note"])));

  assert.ok(html.includes(`>${STRINGS.en["palette.base"]}<`), "the category has no name");
  assert.deepEqual(keys(section(html, "base")), [...DELIVERED.baseSymbols]);
  assert.ok(keys(section(html, "recommendation")).length > 0, "no recommendation for two topics");
  // The stock: every class that carries symbols is a row, closed until it is opened.
  const stock = section(html, "stock")!;
  const rows = [...stock.matchAll(/data-class="([^"]+)"/g)].map((match) => match[1]);
  assert.deepEqual(
    rows,
    DELIVERED.classes.filter((klasse) => klasse.kind !== "superclass").map((klasse) => klasse.id),
  );
  assert.ok(rows.length >= AT_LEAST_CLASSES - 15, `only ${rows.length} class rows`);
  assert.deepEqual(keys(stock), [], "a class is open without having been opened");
  // The superclasses are headings over their topics, not rows — and not buttons.
  const headings = [...stock.matchAll(/<h4 class="symbol-superclass" data-superclass="([^"]+)">/g)].map((m) => m[1]);
  assert.deepEqual(headings, kinds(DELIVERED, "superclass"));
  assert.equal([...stock.matchAll(/<h4 class="symbol-superclass" data-group="([^"]+)">/g)].length, 2);
  assert.ok(!/<button[^>]*symbol-superclass/.test(stock));
});

test("an opened class shows its description and its symbols — two moves to every symbol", () => {
  const topic = DELIVERED.classById.get(kinds(DELIVERED, "topic")[3])!;
  const stage = DELIVERED.classById.get(DELIVERED.stageOrder[0])!;
  const html = render({ catalog: DELIVERED, expanded: new Set([topic.id, stage.id]) });
  const stock = section(html, "stock")!;
  const expected = [
    ...DELIVERED.symbols.filter((symbol) => symbol.classIds.includes(topic.id)),
    ...DELIVERED.symbols.filter((symbol) => symbol.stageClassId === stage.id),
  ].map((symbol) => symbol.id);
  assert.deepEqual(keys(stock), expected);
  assert.ok(stock.includes(escaped(topic.description.en)), "the description of the opened class is missing");
  assert.ok(stock.includes(`id="symbol-class-${topic.id}"`));
  // In German the same rows carry the German labels of the catalog.
  const german = render({ catalog: DELIVERED, language: "de", expanded: new Set([topic.id]) });
  assert.ok(german.includes(`>${escaped(topic.label.de)}<`));
  assert.ok(german.includes(escaped(topic.description.de)));
});

// --- (1) The base symbols are on the page in every task -----------------------------------

test("(1) the base symbols stand on top for every class list — also when no class of it carries one", () => {
  const base = [...DELIVERED.baseSymbols];
  assert.ok(base.length >= 8, `only ${base.length} base symbols in the catalog`);

  // Topics none of whose symbols is a base symbol: the case the order names.
  const topics = kinds(DELIVERED, "topic");
  const without = topics.filter(
    (topic) => !DELIVERED.symbols.some((symbol) => base.includes(symbol.id) && symbol.classIds.includes(topic)),
  );
  assert.ok(without.length >= 10, `only ${without.length} topics without a base symbol — the case is not covered`);

  const highest = DELIVERED.stageOrder[DELIVERED.stageOrder.length - 1];
  const lists: (readonly string[])[] = [
    [],
    ["does-not-exist"],
    [DELIVERED.stageOrder[0]],
    [kinds(DELIVERED, "superclass")[0]],
    ...kinds(DELIVERED, "notation").map((group) => [group, highest]),
    ...topics.map((topic) => [topic, DELIVERED.stageOrder[0]]),
    ...without.map((topic) => [topic, highest]),
    ...without.map((topic) => [topic]),
    [...without.slice(0, 4), DELIVERED.stageOrder[2]],
  ];
  assert.ok(lists.length >= 80, `only ${lists.length} class lists`);

  let empty = 0;
  for (const classIds of lists) {
    for (const wholeTopics of [false, true]) {
      const html = render({ catalog: DELIVERED, classIds, wholeTopics });
      const shown = keys(section(html, "base"));
      assert.deepEqual(shown, base, `[${classIds.join(", ")}]: the base symbols are not all on top`);
      // Above the recommendation, and not a second time inside it.
      assert.ok(html.indexOf('data-palette="base"') < html.indexOf('data-palette="recommendation"'));
      const recommended = keys(section(html, "recommendation"));
      for (const id of base) assert.ok(!recommended.includes(id), `${id} stands twice on top`);
      if (recommended.length === 0) empty += 1;
    }
  }
  // The property was really checked where the recommendation has nothing to show.
  assert.ok(empty >= 6, `the recommendation was empty in only ${empty} renders`);
});

test("(1) the category is the catalog's list: another answer, another top row — and no code names an id", () => {
  const more = readCatalogAnswer(deliveredAnswer({ baseSymbols: [...DELIVERED.baseSymbols, "bruch"] }));
  assert.deepEqual(keys(section(render({ catalog: more }), "base")), [...DELIVERED.baseSymbols, "bruch"]);
  const other = readCatalogAnswer(deliveredAnswer({ baseSymbols: ["bruch", "plus"] }));
  assert.deepEqual(keys(section(render({ catalog: other }), "base")), ["bruch", "plus"]);
  // An operator who empties the list gets no empty frame, and everything else stays.
  const none = render({ catalog: readCatalogAnswer(deliveredAnswer({ baseSymbols: [] })) });
  assert.equal(section(none, "base"), null);
  assert.ok(section(none, "recommendation") !== null && section(none, "stock") !== null);

  // The base section hangs on the catalog alone: no condition on the classes or the recommendation.
  const source = code("src/components/SymbolPalette.tsx");
  assert.ok(source.includes("{base.length > 0 && ("), "the base section has another condition");
  const baseMemo = source.slice(source.indexOf("const base = useMemo"), source.indexOf("const recommendation = useMemo"));
  assert.ok(baseMemo.includes("[catalog, language]"), "the base symbols depend on more than the catalog");
  assert.ok(!/classIds|wholeTopics|recommendation/.test(baseMemo), "the base symbols look at the exercise");
});

// --- (2) The stage rule is the catalog's --------------------------------------------------

test("(2) the recommendation on the page follows the catalog's stage rule — cumulative or exact", () => {
  const cumulative = DELIVERED;
  const exact = readCatalogAnswer(deliveredAnswer({ stageRule: "exact" }));
  assert.equal(cumulative.stageRule, "cumulative");
  assert.equal(exact.stageRule, "exact");

  let cases = 0;
  let differ = 0;
  for (const topic of kinds(DELIVERED, "topic")) {
    for (const [rank, stage] of DELIVERED.stageOrder.entries()) {
      if (rank === 0) continue; // at the lowest stage the two rules agree by definition
      const classIds = [topic, stage];
      const inTopic = DELIVERED.symbols.filter(
        (symbol) => symbol.classIds.includes(topic) && !DELIVERED.baseSymbols.includes(symbol.id),
      );
      // Recomputed here, independently of `palette.ts`: by position in the stage order.
      const upTo = inTopic.filter((symbol) => DELIVERED.stageOrder.indexOf(symbol.stageClassId) <= rank);
      const only = inTopic.filter((symbol) => symbol.stageClassId === stage);

      const shownCumulative = keys(section(render({ catalog: cumulative, classIds }), "recommendation"));
      const shownExact = keys(section(render({ catalog: exact, classIds }), "recommendation"));
      assert.deepEqual(shownCumulative, upTo.map((symbol) => symbol.id), `${topic} at ${stage}, cumulative`);
      assert.deepEqual(shownExact, only.map((symbol) => symbol.id), `${topic} at ${stage}, exact`);
      if (shownCumulative.length !== shownExact.length) differ += 1;
      cases += 1;
    }
  }
  assert.ok(cases >= 150, `only ${cases} cases`);
  // If the page ignored the rule, the two would never differ.
  assert.ok(differ >= cases / 2, `the two rules gave different pages in only ${differ} of ${cases} cases`);
});

test("(2) no file of the surface holds a stage rule of its own", () => {
  for (const file of ["src/components/SymbolPalette.tsx", "src/components/InlineMathEditor.tsx", "src/App.tsx"]) {
    const source = code(file);
    assert.ok(!/["'`](cumulative|exact)["'`]/.test(source), `${file} names a stage rule`);
    assert.ok(!/stageRule\s*[:=]/.test(source), `${file} sets a stage rule`);
  }
  // The palette hands the catalog it was given to the rule — not a copy with another rule.
  assert.ok(code("src/components/SymbolPalette.tsx").includes("paletteFuer(catalog, classIds, { volleVereinigung: wholeTopics })"));
});

// --- (3) A changed answer appears without a rebuild ---------------------------------------

/** The explanation panel of a rendered palette. */
function panelOf(html: string): string {
  const start = html.indexOf('class="symbol-explanation"');
  assert.ok(start >= 0, "the explanation panel is not open");
  return html.slice(start);
}

/** The state after `i` and a key — reached through the model, as a learner reaches it. */
function explaining(id: string): InteractionState {
  const armed = interact(INITIAL_INTERACTION, { type: "toggle-inspect" }).state;
  return interact(armed, { type: "press", id }).state;
}

/** An answer in which the card and the label of one symbol say something else. */
function changedAnswer(id: string, card: string, label: string): Answer {
  const answer = deliveredAnswer();
  const symbol = wireSymbols(answer).find((entry) => entry.id === id)!;
  symbol.explanations.en.markdown = card;
  symbol.label.en = label;
  return answer;
}

test("(3) a changed catalog answer stands in the i-Feld without a rebuild — new revision or the same", () => {
  const first = deliveredAnswer();
  const id = wireSymbols(first)[0].id;
  const before = wireSymbols(first)[0].explanations.en.markdown;
  const summaryBefore = /^\*\*(.+?)\*\*/.exec(before)![1];

  const loaded = installCatalogAnswer(first);
  const page = (catalog: SymbolCatalog) => render({ catalog, interaction: explaining(id) });
  assert.ok(panelOf(page(loaded)).includes(`<strong>${escaped(summaryBefore)}</strong>`), "the delivered card is not shown");

  // (a) The host's way: another text, and with it another revision.
  const cardA = "**Changed in the console, first time.**\n\n$$\n1+1=2\n$$\n\n**Inputs:** two ones.";
  const answerA = withRevision(changedAnswer(id, cardA, "Plus sign, renamed"));
  assert.notEqual(answerA.revision, first.revision);
  const afterA = installCatalogAnswer(answerA);
  let panel = panelOf(page(afterA));
  assert.ok(panel.includes("<strong>Changed in the console, first time.</strong>"), panel.slice(0, 600));
  assert.ok(panel.includes("<strong>Inputs:</strong> two ones."));
  assert.ok(panel.includes(">Plus sign, renamed<"), "the changed label is not the panel's title");
  assert.ok(!panel.includes(escaped(summaryBefore)), "the old card is still on the page");
  assert.ok(page(afterA).includes(`data-catalog-revision="${String(answerA.revision)}"`));

  // (b) Another text under the SAME revision: it is shown all the same. The
  //     revision is a label of the answer, never a reason to keep the old one.
  const cardB = "**Changed again, and the revision stayed.**";
  const answerB = { ...changedAnswer(id, cardB, "Plus sign, renamed twice"), revision: answerA.revision };
  const afterB = installCatalogAnswer(answerB);
  assert.equal(afterB.revision, afterA.revision);
  panel = panelOf(page(afterB));
  assert.ok(panel.includes("<strong>Changed again, and the revision stayed.</strong>"), panel.slice(0, 600));
  assert.ok(panel.includes(">Plus sign, renamed twice<"));
  assert.ok(!panel.includes("Changed in the console, first time."), "the card of the same revision before it is shown");

  // The key itself is named by the changed label, on top and in the info line.
  const idle = render({ catalog: afterB, interaction: { ...INITIAL_INTERACTION, current: id } });
  assert.ok(idle.includes('aria-label="Plus sign, renamed twice"'));
  assert.ok(idle.includes(">Plus sign, renamed twice</span>"), "the info line names the old label");

  // Nothing was built in between: the component and its modules are the ones loaded at the top.
  assert.equal(getCatalog(), afterB);
});

test("(3) the same through Connect to TIHS: the next connection brings the changed text to the page", async () => {
  let served = deliveredAnswer();
  const id = wireSymbols(served)[0].id;
  const connect = async () => {
    // A page load: a new connection, the store as the page left it.
    const connection = createHostConnection({
      client: {
        checkReady: async () => undefined,
        fetchInstance: async () => ({ id: "course-a", label: "Course A" }),
        // What a host sends over the wire: the answer as JSON, read anew each time.
        fetchSymbolCatalog: async () => JSON.parse(JSON.stringify(served)) as unknown,
      },
      acceptCatalog: installCatalogAnswer,
    });
    await connection.connect();
    assert.equal(connection.getState().phase, "connected");
  };

  await connect();
  const before = panelOf(render({ catalog: getCatalog(), interaction: explaining(id) }));

  // Lino changes a text in the console; the host's next answer carries it.
  served = withRevision(changedAnswer(id, "**Said differently since this morning.**", "Plus"));
  await connect();
  const after = panelOf(render({ catalog: getCatalog(), interaction: explaining(id) }));
  assert.ok(after.includes("<strong>Said differently since this morning.</strong>"), after.slice(0, 500));
  assert.notEqual(after, before);
  assert.equal(getCatalog()?.revision, served.revision);
});

// --- The seam to the editor ------------------------------------------------------------------

test("the palette takes a catalog and ids — no prop carries a text of the catalog", () => {
  const source = readFileSync(join(root, "src/components/SymbolPalette.tsx"), "utf8");
  const start = source.indexOf("export type SymbolPaletteProps = {");
  assert.ok(start >= 0);
  const block = source.slice(start, source.indexOf("\n};", start));
  const props = Object.fromEntries(
    [...block.matchAll(/readonly (\w+)\??: ([^;]+);/g)].map((match) => [match[1], match[2].trim()]),
  );
  assert.ok(Object.keys(props).length >= 15, `only ${Object.keys(props).length} props read`);
  // The only strings: the language and the class of the surface.
  const strings = Object.entries(props)
    .filter(([, type]) => type === "string")
    .map(([name]) => name)
    .sort();
  assert.deepEqual(strings, ["className", "language"]);
  assert.equal(props.catalog, "SymbolCatalog | null");
  // The editor reads the catalog from the store and passes it on — it resolves no text itself.
  const editor = code("src/components/InlineMathEditor.tsx");
  assert.ok(editor.includes("useSyncExternalStore(subscribeCatalog, getCatalog)"), "the editor does not follow the store");
  assert.ok(editor.includes("catalog={catalog}"));
  for (const reader of ["erklaerungFuer(", "labelFuer(", "explanations"]) {
    assert.ok(!editor.includes(reader), `the editor reads catalog texts itself: ${reader}`);
  }
});

test("a tiny catalog renders too: the page hangs on the answer, not on the delivery", () => {
  const catalog = readCatalogAnswer(tinyAnswer());
  const html = render({ catalog, classIds: ["topic-a", "stage-2"], expanded: new Set(["note-n"]) });
  assert.deepEqual(keys(section(html, "base")), ["base-b", "base-n"]);
  assert.deepEqual(keys(section(html, "recommendation")), ["a-low", "a-mid"]);
  assert.deepEqual(keys(section(html, "stock")), ["n-mid", "base-n"]);
  assert.ok(html.includes('data-superclass="sup-a"'));
  assert.ok(html.includes(">sup-a (en)<"));
});
