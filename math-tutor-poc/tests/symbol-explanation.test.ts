/**
 * The explanation panel and its renderer — assignment 40, §3, criteria 4 and 5.
 *
 * Two things are held here, and both need the panel to render **without a
 * browser** — which is why `symbol-explanation.ts` and `catalog-markdown.ts`
 * are `.ts` modules built with `createElement`:
 *
 *   1. **Criterion 4** — the panel carries a deliberately long Markdown text:
 *      headings, lists, tables, formulas, quotes render as structure, and the
 *      stylesheet gives the panel a fixed frame with its own scrollbar.
 *   2. **Criterion 5** — no model text can reach the renderer. Not by promise
 *      but by shape: the panel has no text prop, it resolves its text from the
 *      catalog by id; the renderer is used from exactly one place with exactly
 *      two catalog-derived values; and it parses no raw HTML, links nothing,
 *      loads nothing.
 *
 * The `TutorMarkdown` whitelist of assignment 37a (`oracle-upload.test.ts`)
 * stays as it is: the catalog renderer is a second, narrower renderer, not a
 * new entry there.
 *
 * ## Order 49b
 *
 * The texts come from the catalog the host delivers, and the renderer itself
 * has **no text parameter** any more: it takes a symbol id and resolves the
 * text from the catalog of the page. So every text in this file — the long
 * one, the hostile one — reaches the renderer the only way a text can: as a
 * card in a catalog that was installed. And two things of §4 are held on the
 * rendered panel: a card shows in its form, and a letter card without
 * notations shows its statement instead of the heading.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { CATALOG_MARKDOWN_ELEMENTS, CatalogMarkdown } from "../src/components/catalog-markdown.ts";
import { SymbolExplanation } from "../src/components/symbol-explanation.ts";
import { installCatalogAnswer, resetCatalog } from "../src/lib/symbols/catalog.ts";
import { longExplanationSample } from "../src/lib/symbols/explanation-sample.ts";
import { erklaerungFuer } from "../src/lib/symbols/erklaerung.ts";
import { STRINGS, interpolate, type Translate } from "../src/lib/i18n.ts";
import {
  AT_LEAST_SYMBOLS,
  deliveredAnswer,
  installDelivered,
  tinyAnswer,
  wireSymbols,
  type WireSymbol,
} from "./catalog-support.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path: string) => readFileSync(join(root, path), "utf8");

/** Only the code, without comments. */
const code = (path: string) =>
  read(path)
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");

/** The English translator, as the panel receives it from the editor. */
const t: Translate = (key, values) => interpolate(STRINGS.en[key], values);

const noop = () => undefined;

function render(symbolId: string, language: string, sample = false): string {
  return renderToStaticMarkup(
    createElement(SymbolExplanation, { symbolId, language, t, sample, onInsert: noop, onClose: noop }),
  );
}

/**
 * A catalog whose one symbol carries exactly this card — the way a text reaches
 * the renderer since order 49b: there is no other.
 */
const PROBE = "a-low";

function installCard(markdown: string): void {
  const answer = tinyAnswer();
  for (const symbol of wireSymbols(answer)) {
    if (symbol.id === PROBE) symbol.explanations.en.markdown = markdown;
  }
  installCatalogAnswer(answer);
}

function renderCard(symbolId: string, language = "en"): string {
  return renderToStaticMarkup(createElement(CatalogMarkdown, { symbolId, language, part: "explanation" }));
}

/** What the wire says about the typed card of a symbol — the client does not keep it. */
function typedCard(symbol: WireSymbol, language: string): Record<string, unknown> {
  const content = symbol.explanations[language].content;
  assert.ok(content !== null, `${symbol.id}/${language}: no typed card`);
  return content;
}

/** A text as React writes it into markup — its five escapes. */
function escaped(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#x27;");
}

function count(haystack: string, needle: string): number {
  return haystack.split(needle).length - 1;
}

/** The text of a CSS block, from `selector {` to its closing brace. */
function cssBlock(selector: string): string {
  const css = read("src/styles.css");
  const start = css.indexOf(`${selector} {`);
  assert.ok(start >= 0, `no rule for ${selector}`);
  return css.slice(start, css.indexOf("}", start));
}

// --- Criterion 4: a long text does not break the panel ------------------------

const SECTIONS = 60;

/** Deliberately long: forty sections with every structure the catalog may use. */
const LONG_TEXT = [
  "# A very long explanation",
  ...Array.from(
    { length: SECTIONS },
    (_, index) =>
      `## Section ${index + 1}\n\n` +
      `Paragraph ${index + 1}: the fraction bar means divided by, and $\\frac{a}{b}$ is read a over b.\n\n` +
      "- point one\n- point two\n- point three\n\n" +
      "$$\n\\sum_{i=1}^{n} a_i\n$$\n\n" +
      "| left | right |\n|---|---|\n| 1 | 2 |\n\n" +
      "> a quotation\n\n" +
      "`code`",
  ),
].join("\n\n");

test("a deliberately long Markdown text renders as structure — headings, lists, tables, formulas", () => {
  assert.ok(LONG_TEXT.length > 10_000, `only ${LONG_TEXT.length} characters — not long`);
  installCard(LONG_TEXT);
  const html = renderCard(PROBE);
  resetCatalog();

  assert.equal(count(html, "<h2"), SECTIONS);
  assert.equal(count(html, "<li"), SECTIONS * 3);
  assert.equal(count(html, "<table"), SECTIONS);
  assert.equal(count(html, "<blockquote"), SECTIONS);
  assert.equal(count(html, "<code"), SECTIONS);
  assert.ok(count(html, 'class="katex"') >= SECTIONS * 2, "the formulas did not render");
  assert.equal(count(html, "katex-display"), SECTIONS);
  // Nothing was swallowed: the last section is there in full.
  assert.ok(html.includes(`Paragraph ${SECTIONS}:`));
  assert.ok(html.length > LONG_TEXT.length, "the output is shorter than the input");
});

test("the panel has a fixed frame of its own and scrolls inside it", () => {
  // The panel lies over the palette, in the palette's size — the editor's height
  // does not depend on the length of the text (assignment 40 §4, property 2).
  const panel = cssBlock(".symbol-explanation");
  assert.ok(panel.includes("position: absolute"), panel);
  assert.ok(panel.includes("inset: 0"), panel);
  const body = cssBlock(".symbol-explanation__body");
  assert.ok(body.includes("overflow-y: auto"), body);
  assert.ok(body.includes("min-height: 0"), body);
  // And the palette itself has fixed heights, so the frame is fixed too.
  assert.ok(cssBlock(".symbol-palette__recommendation").includes("height: calc(var(--palette-rows)"));
  /*
   * Assignment 41 moved this seam, it did not drop it. The stock no longer has
   * a height of its own over `100dvh`: the palette is a surface with a height
   * SET by the placement (`lib/editor-placement.ts`, bounded by the room next to
   * the field box), and the stock takes what the fixed parts leave. The property
   * is the same — no height in the palette hangs on its content.
   */
  const stock = cssBlock(".symbol-palette__stock");
  assert.ok(stock.includes("flex: 1 1 0"), stock);
  assert.ok(stock.includes("min-height: 0"), stock);
  assert.ok(stock.includes("overflow-y: auto"), stock);
  const css = read("src/styles.css");
  const paletteRules = [...css.matchAll(/\.symbol-palette \{[^}]*\}/g)].map((match) => match[0]);
  assert.ok(paletteRules.length >= 2, `only ${paletteRules.length} rules for the palette surface`);
  for (const rule of paletteRules) {
    assert.ok(!/(?<![-\w])height:/.test(rule), `the palette sets a height in CSS: ${rule}`);
  }
  assert.ok(!css.includes("--palette-stock-height"), "the content-independent clamp over 100dvh is back");
  const editor = code("src/components/InlineMathEditor.tsx");
  assert.ok(editor.includes("height: paletteLayout.height,"), "the placement does not set the palette's height");
  // Order 49b: the strip of the base symbols has a bounded height that hangs on
  // the catalog, never on the exercise — nothing moves when an exercise loads.
  const base = cssBlock(".symbol-palette__base");
  assert.ok(base.includes("flex: none"), base);
  assert.ok(base.includes("max-height: 64px"), base);
  assert.ok(base.includes("overflow-y: auto"), base);
});

test("the panel renders a real symbol: preview, label, explanation", () => {
  const catalog = installDelivered();
  try {
    const symbol = catalog.symbols[0];
    const html = render(symbol.id, "en");
    assert.ok(html.includes('role="dialog"'), "not a dialog");
    assert.ok(html.includes(`aria-labelledby="symbol-explanation-title-${symbol.id}"`));
    assert.ok(html.includes(`>${symbol.label.en}<`), "no label");
    assert.ok(html.includes('class="katex"'), "no preview");
    const explanation = erklaerungFuer(symbol.id, "en");
    assert.ok(explanation !== null);
    // The first line of the card is its summary, set in bold by the host.
    const summary = /^\*\*(.+?)\*\*/.exec(explanation.text);
    assert.ok(summary, "the card does not begin with its summary");
    assert.ok(html.includes(`<strong>${escaped(summary[1])}</strong>`), "the explanation is missing");
    assert.ok(html.includes(">Insert<"), "no insert button");
    assert.ok(html.includes('aria-label="Close"'), "no close button");
    // Same language as the UI: no language tag.
    assert.ok(!html.includes("symbol-explanation__lang-tag"));
  } finally {
    resetCatalog();
  }
});

test("the language hint appears exactly when the delivered language differs (assignment 32b)", () => {
  const catalog = installDelivered();
  try {
    const symbol = catalog.symbols[0];
    // `qq` does not exist; the catalog falls back and the panel says so.
    const fallback = render(symbol.id, "qq");
    assert.ok(
      fallback.includes(
        `symbol-explanation__lang-tag" title="${STRINGS.en["palette.info.otherLanguage"]}">${catalog.fallbackLocale}<`,
      ),
      fallback,
    );
    // German delivered for a German UI: no tag, the German card.
    const german = render(symbol.id, "de");
    assert.ok(!german.includes("symbol-explanation__lang-tag"));
    const summary = /^\*\*(.+?)\*\*/.exec(erklaerungFuer(symbol.id, "de")!.text);
    assert.ok(summary && german.includes(`<strong>${escaped(summary[1])}</strong>`), "not the German card");
  } finally {
    resetCatalog();
  }
});

test("an unknown id shows that there is no explanation — and nothing else", () => {
  installDelivered();
  try {
    const html = render("does-not-exist", "en");
    assert.ok(html.includes(STRINGS.en["palette.info.none"]));
    assert.ok(!html.includes('class="katex"'));
    assert.ok(html.includes(">does-not-exist<"), "the id stays visible");
  } finally {
    resetCatalog();
  }
});

test("every symbol of the catalog renders in the panel, in every delivered language", () => {
  const catalog = installDelivered();
  try {
    assert.ok(catalog.symbols.length >= AT_LEAST_SYMBOLS);
    let cards = 0;
    for (const symbol of catalog.symbols) {
      const languages = Object.keys(symbol.explanations);
      assert.ok(languages.length >= 2, `${symbol.id}: fewer than two languages`);
      for (const language of languages) {
        const html = render(symbol.id, language);
        assert.ok(html.includes('class="katex"'), `${symbol.id}/${language}: no preview`);
        // Every formula of every card renders with this client's KaTeX.
        assert.ok(!html.includes("katex-error"), `${symbol.id}/${language}: a formula did not render`);
        assert.ok(!html.includes("symbol-explanation__none"), `${symbol.id}/${language}: no explanation`);
        assert.ok(!html.includes("symbol-explanation__lang-tag"), `${symbol.id}/${language}: fell back`);
        cards += 1;
      }
    }
    assert.ok(cards >= AT_LEAST_SYMBOLS * 2, `only ${cards} cards rendered`);
  } finally {
    resetCatalog();
  }
});

// --- Order 49b §4: the card in its form -----------------------------------------

/**
 * The words the host sets in bold in front of each part of a form. They are the
 * host's, composed into the card; the client adds none. Read here from the
 * delivered cards themselves — the first bold label of the second block — so
 * that the test names no word of a card.
 */
function formLabels(markdown: string): string[] {
  return [...markdown.matchAll(/^\*\*([^*\n]+?):\*\*/gm)].map((match) => match[1]);
}

test("a card shows in its form: each of the six forms renders its own parts", () => {
  const answer = deliveredAnswer();
  installCatalogAnswer(answer);
  try {
    const byKind = new Map<string, WireSymbol[]>();
    for (const symbol of wireSymbols(answer)) {
      byKind.set(symbol.explanationKind, [...(byKind.get(symbol.explanationKind) ?? []), symbol]);
    }
    assert.deepEqual(
      [...byKind.keys()].sort(),
      ["greek_letter", "modifier", "named_symbol", "operator", "relation", "structure"],
    );
    const partsOfForm = new Map<string, string>();
    for (const [kind, symbols] of byKind) {
      assert.ok(symbols.length >= 20, `only ${symbols.length} cards of the form ${kind}`);
      for (const symbol of symbols) {
        const markdown = symbol.explanations.en.markdown;
        const labels = formLabels(markdown);
        // A letter card without notations and without a note names one line of parts; every other card more.
        assert.ok(labels.length >= 1, `${symbol.id}: the card names no part`);
        const html = render(symbol.id, "en");
        // Every part of the form stands on the panel as the host labelled it.
        for (const label of labels) {
          assert.ok(html.includes(`<strong>${escaped(label)}:</strong>`), `${symbol.id}: ${label} is missing`);
        }
        // The summary and the example formula of the typed card are on the panel.
        const typed = typedCard(symbol, "en");
        assert.ok(html.includes(`<strong>${escaped(String(typed.summary))}</strong>`), `${symbol.id}: summary`);
        assert.ok(html.includes("katex-display"), `${symbol.id}: no example formula`);
      }
      // The parts are the form's: the first card of a form names what the others of it name first.
      partsOfForm.set(kind, formLabels(symbols[0].explanations.en.markdown)[0]);
    }
    // Six forms, six different first parts — a card is not rendered as one shape for all.
    assert.equal(new Set(partsOfForm.values()).size, 6, [...partsOfForm.entries()].join(" | "));
  } finally {
    resetCatalog();
  }
});

test("a letter card without notations shows its statement instead of the heading", () => {
  const answer = deliveredAnswer();
  installCatalogAnswer(answer);
  try {
    const letters = wireSymbols(answer).filter((symbol) => symbol.explanationKind === "greek_letter");
    const without: WireSymbol[] = [];
    const withNotations: WireSymbol[] = [];
    for (const letter of letters) {
      const block = typedCard(letter, "en").greekLetter as { canonicalNotations: unknown[] };
      (block.canonicalNotations.length === 0 ? without : withNotations).push(letter);
    }
    // Derived from the catalog, with floors: both kinds of card exist.
    assert.ok(without.length >= 3, `only ${without.length} letter cards without notations`);
    assert.ok(withNotations.length >= 20, `only ${withNotations.length} letter cards with notations`);

    for (const language of ["en", "de"]) {
      for (const letter of without) {
        const block = typedCard(letter, language).greekLetter as { heading: string; noCanonicalUse: string | null };
        const html = render(letter.id, language);
        assert.ok(block.noCanonicalUse !== null && block.noCanonicalUse.length > 0, `${letter.id}: no statement`);
        assert.ok(html.includes(escaped(block.noCanonicalUse)), `${letter.id}/${language}: the statement is missing`);
        assert.ok(!html.includes(escaped(block.heading)), `${letter.id}/${language}: the heading stands over nothing`);
        // And no empty list where the notations would have been.
        assert.ok(!html.includes("<ul>"), `${letter.id}/${language}: a list on a card without notations`);
      }
      for (const letter of withNotations) {
        const block = typedCard(letter, language).greekLetter as {
          heading: string;
          noCanonicalUse: string | null;
          canonicalNotations: unknown[];
        };
        const html = render(letter.id, language);
        assert.equal(block.noCanonicalUse, null, letter.id);
        assert.ok(html.includes(`<strong>${escaped(block.heading)}</strong>`), `${letter.id}/${language}: no heading`);
        assert.equal(count(html, "<li"), block.canonicalNotations.length, `${letter.id}/${language}: notations`);
      }
    }
  } finally {
    resetCatalog();
  }
});

test("before Connect to TIHS the panel says where explanations come from — and shows no catalog text", () => {
  resetCatalog();
  const html = render("quick.fraction", "en");
  // The quick building block is named by the client's own label.
  assert.ok(html.includes(`>${STRINGS.en["quick.fraction"]}<`), html);
  assert.ok(html.includes(escaped(STRINGS.en["palette.offline.explanation"])), "the panel does not say it");
  assert.ok(!html.includes(STRINGS.en["palette.info.none"]), "it claims there is no explanation at all");
  assert.ok(!html.includes("catalog-markdown"), "the Markdown renderer ran without a catalog");
  assert.ok(html.includes(">Insert<"), "the block cannot be inserted from the panel");
  // An id that is neither a block nor a symbol: the id, and the same honest sentence.
  const unknown = render("does-not-exist", "en");
  assert.ok(unknown.includes(">does-not-exist<"));
  assert.ok(unknown.includes(escaped(STRINGS.en["palette.offline.explanation"])));
});

// --- The developer switch: long, but only from the catalog sentence -----------

test("the sample expands the catalog sentence into a long document — and adds no prose of its own", () => {
  const catalog = installDelivered();
  try {
    const symbol = catalog.symbols[0];
    const text = erklaerungFuer(symbol.id, "en")!.text;
    const latex = "\\frac{a}{b}";
    const sample = longExplanationSample(text, latex);
    assert.ok(sample.length > text.length * 10, "not long");
    assert.ok(count(sample, text) >= 12);
    assert.ok(sample.includes(`$$\n${latex}\n$$`));

    // Structure only: remove the sentence, the formula and the fixed headings, and
    // no letter remains.
    const rest = sample
      .split(text).join("")
      .split(latex).join("")
      .replace(/## (Meaning|In detail|Example|Step by step|Common mistakes|More)/g, "");
    assert.ok(!/\p{L}/u.test(rest), `own prose in the sample: ${rest}`);

    const html = render(symbol.id, "en", true);
    assert.ok(count(html, "<h2") >= 6, "the sample did not render as sections");
    assert.ok(html.includes("katex-display"), "the display formula is missing");
    assert.ok(html.includes("<ol"), "the numbered list is missing");
    assert.ok(html.includes("<blockquote"), "the quotation is missing");
  } finally {
    resetCatalog();
  }
});

// --- Criterion 5: no model text reaches the renderer -------------------------

/** The props of a props type that are typed `string` — what a text could travel through. */
function stringProps(file: string, typeName: string): string[] {
  const source = read(file);
  const start = source.indexOf(`export type ${typeName} = {`);
  assert.ok(start >= 0, `${typeName} is gone from ${file}`);
  const block = source.slice(start, source.indexOf("};", start));
  const props = [...block.matchAll(/readonly (\w+)\??: ([^;]+);/g)];
  assert.ok(props.length >= 3, `only ${props.length} props read from ${typeName}`);
  return props.filter((match) => match[2].trim() === "string").map((match) => match[1]).sort();
}

test("the panel has no text prop — the only strings it takes are the id and the language", () => {
  assert.deepEqual(stringProps("src/components/symbol-explanation.ts", "SymbolExplanationProps"), [
    "language",
    "symbolId",
  ]);
  // And the text really comes from the catalog, by that id.
  const stripped = code("src/components/symbol-explanation.ts");
  assert.ok(stripped.includes("erklaerungFuer(symbolId, language)"), "the explanation is not resolved from the catalog");
  assert.ok(stripped.includes("labelFuer(catalog, symbol, language)"), "the label is not resolved from the catalog");
  assert.ok(stripped.includes("symbolById(symbolId)"), "the symbol is not resolved by id");
});

test("order 49b: the renderer itself has no text parameter — it takes an id and resolves the text", () => {
  // The only strings: which symbol, and in which language. `part` is one of two words, `sample` a flag.
  assert.deepEqual(stringProps("src/components/catalog-markdown.ts", "CatalogMarkdownProps"), [
    "language",
    "symbolId",
  ]);
  const source = read("src/components/catalog-markdown.ts");
  const start = source.indexOf("export type CatalogMarkdownProps = {");
  const block = source.slice(start, source.indexOf("};", start));
  const props = Object.fromEntries(
    [...block.matchAll(/readonly (\w+)\??: ([^;]+);/g)].map((match) => [match[1], match[2].trim()]),
  );
  assert.deepEqual(props, {
    symbolId: "string",
    language: "string",
    part: "CatalogTextPart",
    sample: "boolean",
  });
  assert.ok(source.includes('export type CatalogTextPart = "explanation" | "preview";'));

  const stripped = code("src/components/catalog-markdown.ts");
  // The component destructures exactly its four props — nothing else comes in.
  const signature = /export function CatalogMarkdown\(\{([^}]*)\}: CatalogMarkdownProps\)/.exec(stripped);
  assert.ok(signature, "the component's signature is gone");
  assert.deepEqual(
    signature[1].split(",").map((name) => name.trim().split(" ")[0]).filter(Boolean).sort(),
    ["language", "part", "sample", "symbolId"],
  );
  // The text handed to the Markdown component is the one resolved from the catalog.
  assert.ok(stripped.includes("const text = catalogText(symbolId, language, part, sample);"));
  assert.ok(stripped.includes("erklaerungFuer(symbolId, language)"), "the card is not resolved from the catalog");
  assert.ok(stripped.includes("symbolById(symbolId)"), "the symbol is not resolved by id");
  // It is not exported any other way: one component, one constant, two types.
  assert.deepEqual(
    [...stripped.matchAll(/^export (?:function|const|type) (\w+)/gm)].map((match) => match[1]).sort(),
    ["CATALOG_MARKDOWN_ELEMENTS", "CatalogMarkdown", "CatalogMarkdownProps", "CatalogTextPart"],
  );
});

/**
 * Where the catalog renderer may be used — a whitelist, like the one over
 * `TutorMarkdown`. Every other use is red until someone enters it here. Since
 * order 49b the entries are the two parts of a symbol's text, not two values.
 */
const CATALOG_MARKDOWN_WHITELIST = ['part: "explanation", sample', 'part: "preview"'];

test("the catalog renderer is used from exactly one module, for exactly the two texts of a symbol", () => {
  const files = readdirSync(join(root, "src"), { recursive: true })
    .map(String)
    .filter((file) => /\.tsx?$/.test(file))
    .sort();
  assert.ok(files.length >= 50, `only ${files.length} source files — the scan is not reading`);

  const users = files.filter((file) => code(join("src", file)).includes("CatalogMarkdown"));
  assert.deepEqual(users, ["components/catalog-markdown.ts", "components/symbol-explanation.ts"]);

  const panel = code("src/components/symbol-explanation.ts");
  const uses = [
    ...panel.matchAll(/createElement\(CatalogMarkdown,\s*\{\s*symbolId,\s*language,\s*([^}]*?)\s*\}\)/g),
  ].map((match) => match[1]);
  assert.deepEqual(uses.sort(), CATALOG_MARKDOWN_WHITELIST);
  // No other call shape hands the renderer anything.
  assert.equal(count(panel, "CatalogMarkdown"), uses.length + 1, "an unlisted use of the renderer");
});

test("the renderer parses no raw HTML, links nothing and loads nothing", () => {
  // The code, not the comments — the module explains what it does NOT use.
  const source = code("src/components/catalog-markdown.ts");
  assert.ok(!source.includes("rehype-raw"), "raw HTML would be executed");
  assert.ok(!source.includes("dangerouslySetInnerHTML"), "an own HTML path");
  assert.ok(source.includes("allowedElements: CATALOG_MARKDOWN_ELEMENTS"), "no element whitelist");
  assert.ok(source.includes("skipHtml: true"));
  for (const forbidden of ["a", "img", "iframe", "script", "style", "input", "form", "button", "video", "audio", "object", "embed"]) {
    assert.ok(!CATALOG_MARKDOWN_ELEMENTS.includes(forbidden), `${forbidden} is allowed`);
  }
  assert.ok(CATALOG_MARKDOWN_ELEMENTS.length >= 20, "the whitelist is too small to render anything");

  const hostile =
    "<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>\n\n[link](javascript:alert(1))\n\n" +
    "![pic](https://example.test/x.png)\n\n<a href='https://example.test'>x</a>\n\nplain **bold** text";
  // The only way in: as a card of an installed catalog. A catalog comes from the
  // host — and even a hostile card in it is rendered by these rules alone.
  installCard(hostile);
  const html = renderCard(PROBE);
  resetCatalog();
  for (const trace of ["<script", "<img", "href", "onerror", "javascript:", "example.test", "<iframe"]) {
    assert.ok(!html.includes(trace), `${trace} came through: ${html}`);
  }
  // Unwrapped, not swallowed: the link text stays, the emphasis renders.
  assert.ok(html.includes("link"));
  assert.ok(html.includes("<strong>bold</strong>"));
});

test("the palette hands the panel an id, never a text", () => {
  // Since order 49b the palette component renders the panel; the editor renders the palette.
  const editor = code("src/components/SymbolPalette.tsx");
  const start = editor.indexOf("<SymbolExplanation");
  assert.ok(start >= 0, "the panel is not rendered");
  const element = editor.slice(start, editor.indexOf("/>", start));
  assert.ok(element.includes("symbolId={explained}"), element);
  // `explained` is an id the interaction model holds — a string of the catalog's ids, never a card.
  assert.ok(editor.includes("? interaction.explained\n      : null;"), "the id does not come from the model");
  for (const textProp of ["markdown=", "content=", "explanation=", "text="]) {
    assert.ok(!element.includes(textProp), `${textProp} on the panel`);
  }
});

test("the panel and its renderer are not imported by the oracle feature or any sending module", () => {
  const files = readdirSync(join(root, "src/features"), { recursive: true })
    .map(String)
    .filter((file) => /\.tsx?$/.test(file));
  assert.ok(files.length >= 20, `only ${files.length} feature files`);
  for (const file of files) {
    const source = code(join("src/features", file));
    for (const name of ["catalog-markdown", "symbol-explanation", "explanation-sample", "symbols/stock"]) {
      assert.ok(!source.includes(name), `${file} imports ${name}`);
    }
  }
});
