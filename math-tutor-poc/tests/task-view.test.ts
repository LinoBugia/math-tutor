/**
 * The view of the chosen part is a trust boundary — order 55, "Die
 * Aufgabenansicht ist eine Vertrauensgrenze".
 *
 * `subexerciseMd` comes from a model that read a photo, or from typed Markdown.
 * It is rendered **by `TutorMarkdown` in its `sheet` variant, and never by
 * `CatalogMarkdown`** — the renderer of our own master data, which has no text
 * parameter on purpose. This file renders the **real** `TaskView.tsx` with the
 * **real** `TutorMarkdown.tsx` (the Node test run loads `.tsx` since order 55,
 * `tests/register-hooks.mjs`) and asks the DOM:
 *
 *   1. it is this renderer and not the other one;
 *   2. no raw HTML, no link, no image, no form control reaches the DOM as an
 *      element — whatever the text contains;
 *   3. the allowlist of the sheet variant loses no piece of any formula: for
 *      every formula of the symbol catalog the sheet variant draws exactly what
 *      the chat variant draws.
 *
 * The whitelist of call sites is in `tests/oracle-upload.test.ts`; that
 * `CatalogMarkdown` has exactly one user is held by
 * `tests/symbol-explanation.test.ts`.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createElement, type ComponentType, type ReactNode } from "react";

import { SHEET_MARKDOWN_ELEMENTS } from "../src/features/tutor-chat/sheet-markdown.ts";
import { CATALOG_MARKDOWN_ELEMENTS } from "../src/components/catalog-markdown.ts";
import { AT_LEAST_SYMBOLS, deliveredCatalog } from "./catalog-support.ts";

/** The formulas of the catalog the host delivers (order 49b) — no catalog is built into this tree. */
const SYMBOLE = deliveredCatalog().symbols;
import { loadTsx, renderDom } from "./dom.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const code = (path: string) =>
  readFileSync(join(root, path), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");

type Subexercise = {
  subexerciseId: string;
  ordinal: number;
  label: string;
  subexerciseMd: string;
  ambiguity: string | null;
  symbolClasses?: readonly string[];
};

const { LanguageProvider } = await loadTsx<{
  LanguageProvider: ComponentType<{ children: ReactNode }>;
}>("src/lib/LanguageProvider.tsx");
const { TaskView } = await loadTsx<{
  TaskView: ComponentType<{
    subexercise: Subexercise;
    onPrint: (md: string) => Promise<{ formulas: number; broken: number }>;
  }>;
}>("src/features/oracle/TaskView.tsx");
const { TutorMarkdown } = await loadTsx<{
  TutorMarkdown: ComponentType<{ content: string; variant?: "chat" | "sheet" }>;
}>("src/features/tutor-chat/TutorMarkdown.tsx");

const noPrint = async () => ({ formulas: 0, broken: 0 });

function renderTask(subexerciseMd: string): string {
  const subexercise: Subexercise = {
    subexerciseId: "sub_task_view",
    ordinal: 1,
    label: "a)",
    subexerciseMd,
    ambiguity: null,
    symbolClasses: [],
  };
  return renderDom(
    createElement(LanguageProvider, null, createElement(TaskView, { subexercise, onPrint: noPrint })),
  );
}

/**
 * The rendered text of the part alone — the region `TutorMarkdown` owns.
 *
 * The card around it has its own section and buttons; they are ours, not the
 * sheet's. ReactMarkdown and KaTeX draw no `div`, so the region ends at the
 * first closing `div`.
 */
function sheetRegion(html: string): string {
  const start = html.indexOf('data-markdown="sheet"');
  assert.ok(start >= 0, "no sheet region in the view");
  return html.slice(start, html.indexOf("</div>", start));
}

/** Every element name in a piece of markup. */
function elements(html: string): Set<string> {
  return new Set([...html.matchAll(/<([a-zA-Z][a-zA-Z0-9-]*)[\s/>]/g)].map((hit) => hit[1].toLowerCase()));
}

// --- 1. This renderer, not the other one ------------------------------------------

test("the view of the part renders its text through TutorMarkdown's sheet variant", () => {
  const html = renderTask("Solve $2x + 6 = 14$ for $x$.");

  assert.ok(html.includes('data-flow="task"'), "the view is not there");
  assert.ok(html.includes('data-markdown="sheet"'), "not the sheet variant of TutorMarkdown");
  assert.ok(html.includes('class="katex"'), "the formula did not render");
  assert.ok(!html.includes("catalog-markdown"), "the catalog renderer draws the text of a sheet");
  assert.ok(html.includes(">a)<") || html.includes("Part a)"), "the label is missing");
  assert.ok(html.includes('data-action="print"'), "Print to Canvas is missing");
});

test("the source says the same: TutorMarkdown is imported, CatalogMarkdown is not", () => {
  const view = code("src/features/oracle/TaskView.tsx");
  assert.ok(view.includes('from "../tutor-chat/TutorMarkdown"'));
  assert.ok(view.includes('<TutorMarkdown content={subexercise.subexerciseMd} variant="sheet" />'));
  assert.ok(!view.includes("CatalogMarkdown"), "TaskView names the catalog renderer");
  assert.ok(!view.includes("catalog-markdown"), "TaskView imports the catalog renderer");
});

// --- 2. Whatever the text contains --------------------------------------------------

/** Texts that try to become markup — each on its own and all at once. */
const HOSTILE: readonly string[] = [
  "Click [here](https://example.test/steal) to start.",
  "See <https://example.test/autolink> for more.",
  "![a photo](https://example.test/tracker.png) of the sheet",
  '<img src="x" onerror="alert(1)"> and <script>alert(2)</script>',
  "<b>bold</b> <a href=\"https://example.test\">raw link</a> <iframe src=\"https://example.test\"></iframe>",
  "- [ ] a task-list box\n- [x] a ticked one",
  "A footnote[^1].\n\n[^1]: https://example.test/footnote",
  "$\\href{https://example.test}{x}$ and $\\includegraphics{https://example.test/i.png}$",
  "Compare $a<b$ with a<b and c>d outside of a formula.",
];

test("no link, no image, no form control and no raw HTML becomes an element", () => {
  const texts = [...HOSTILE, HOSTILE.join("\n\n")];
  for (const text of texts) {
    const html = sheetRegion(renderTask(text));
    const found = elements(html);
    for (const forbidden of ["a", "img", "input", "iframe", "script", "b", "section", "form", "video", "audio"]) {
      assert.ok(!found.has(forbidden), `<${forbidden}> in the view of: ${text}\n${html}`);
    }
    // And no element points anywhere or listens: the attributes of real tags —
    // escaped raw HTML is text (`&lt;img src=…`), and text may say anything.
    for (const tag of html.match(/<[a-zA-Z][^>]*>/g) ?? []) {
      assert.ok(!/\s(href|src|srcset|action|formaction|xlink:href)=/i.test(tag), `a reference to elsewhere: ${tag}`);
      assert.ok(!/\son[a-z]+=/i.test(tag), `an event handler attribute: ${tag}`);
    }
  }
});

test("counter-probe, standing: the same texts in the chat variant do become links and images", () => {
  // Shows that the check above can fail: the element scan sees `a` and `img`
  // where the renderer makes them. The chat keeps them — its text is the tutor's.
  const chat = renderDom(
    createElement(TutorMarkdown, { content: `${HOSTILE[0]}\n\n${HOSTILE[2]}`, variant: "chat" }),
  );
  const found = elements(chat);
  assert.ok(found.has("a"), chat);
  assert.ok(found.has("img"), chat);
});

test("raw HTML stays visible as text — it is shown, never run and never silently cut", () => {
  const html = renderTask("Before <b>bold</b> after");
  assert.ok(html.includes("&lt;b&gt;bold&lt;/b&gt;"), html);
  // In a maths text `a<b and c>d` is a tag to a Markdown parser; it must not vanish.
  const math = renderTask("Compare a<b and c>d here.");
  assert.ok(math.includes("a&lt;b and c&gt;d"), math);
});

test("a link keeps its words and loses its target; an image disappears", () => {
  const html = renderTask("Click [the words](https://example.test/x) now. ![alt text](https://example.test/i.png)");
  assert.ok(html.includes("the words"), "the words of the link are gone");
  assert.ok(!html.includes("example.test"), "the target of a link or image is in the DOM");
});

// --- 3. The allowlist loses nothing of KaTeX ------------------------------------------

test("for every formula of the catalog the sheet variant draws exactly what the chat variant draws", () => {
  const formulas = SYMBOLE.map((symbol) => symbol.latex).filter((latex) => latex.trim().length > 0);
  assert.ok(formulas.length >= AT_LEAST_SYMBOLS, `only ${formulas.length} formulas in the catalog`);

  const used = new Set<string>();
  for (const latex of formulas) {
    for (const markdown of [`Inline $${latex}$ here.`, `$$\n${latex}\n$$`]) {
      const chat = renderDom(createElement(TutorMarkdown, { content: markdown, variant: "chat" }));
      const sheet = renderDom(createElement(TutorMarkdown, { content: markdown, variant: "sheet" }));
      assert.equal(
        sheet.replace('data-markdown="sheet"', 'data-markdown="chat"'),
        chat,
        `the sheet variant draws ${latex} differently`,
      );
      for (const name of elements(sheet)) used.add(name);
    }
  }
  // Every element KaTeX drew is on the list — the equality above says it, this names them.
  for (const name of used) {
    if (name === "div") continue; // the wrapper of TutorMarkdown itself, outside ReactMarkdown
    assert.ok(SHEET_MARKDOWN_ELEMENTS.includes(name), `${name} is drawn but not on the allowlist`);
  }
});

test("the allowlist names no element that can link, load or take input", () => {
  for (const forbidden of ["a", "img", "input", "iframe", "video", "audio", "script", "style", "form", "button", "object", "embed", "source"]) {
    assert.ok(!SHEET_MARKDOWN_ELEMENTS.includes(forbidden), `${forbidden} is allowed in a sheet text`);
  }
  // And it is not the catalog's list under another name: the two renderers stay two.
  assert.notDeepEqual([...SHEET_MARKDOWN_ELEMENTS].sort(), [...CATALOG_MARKDOWN_ELEMENTS].sort());
});
