/**
 * A narrow Markdown renderer for catalog texts — assignment 40, §3.
 *
 * The explanation panel shows the card of a symbol, and the cards are long
 * texts: headings, lists, formulas. So the text is rendered as Markdown. This
 * renderer exists next to `TutorMarkdown` on purpose, and the difference is the
 * trust boundary:
 *
 *   * `TutorMarkdown` renders **model output** — the tutor's chat messages —
 *     and every call site of it is held by a whitelist
 *     (`tests/oracle-upload.test.ts`, condition B-3 from review 32b).
 *   * `CatalogMarkdown` renders **our own master data** and nothing else.
 *
 * ## It has no text parameter — order 49b §4
 *
 * > `CatalogMarkdown` rendert nur Katalogtexte, aufgelöst über die Symbol-ID,
 * > und hat weiterhin keinen Textparameter.
 * >
 * > — order 49b, quoted, not translated
 *
 * Until order 49b this component took a `markdown` string, and the boundary
 * was held one level up: its one user, `symbol-explanation.ts`, has no text
 * prop. Since 49b the boundary is the renderer's own shape. It takes a
 * **symbol id**, a language and *which* text of that symbol, and resolves the
 * text from the catalog of this page itself (`erklaerungFuer`, `symbolById`).
 * `subexerciseMd`, `label` and `ambiguity` — text from a model that read a
 * photo — cannot reach it, because there is no parameter they could travel
 * through. `tests/symbol-explanation.test.ts` holds that at the props type.
 *
 * The catalog comes from the host since order 49b instead of from a file. It
 * is still our master data, written by us and checked by the host's form
 * function before it is stored — and still only *data*: whatever a card
 * contains is rendered by the rules below and by nothing else.
 *
 * Widening the `TutorMarkdown` whitelist would have blurred that boundary
 * (assignment 40 §3: "die Weißliste stillschweigend zu weiten ist ein
 * Rückschritt"). A second, narrower renderer keeps it sharp.
 *
 * ## Why it is narrow
 *
 * `allowedElements` is a whitelist of the elements that may appear at all;
 * everything else is unwrapped to its text. No links, no images, no form
 * controls, no embedded frames — a catalog explanation has no business loading
 * a remote resource or leaving the editor. Raw HTML is never parsed: there is
 * no `rehype-raw`, and `skipHtml` drops it. The only HTML producer is KaTeX,
 * with `output: "html"` so that its result is spans (plus the SVG paths it
 * draws for roots and wide accents), all of them on the list.
 *
 * Written with `createElement` and not JSX: this renderer is meant to be
 * rendered in the Node test run, with a deliberately long text, through
 * `react-dom/server`.
 */
import { createElement, type ReactElement } from "react";
import Markdown, { type Options } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import { erklaerungFuer } from "../lib/symbols/erklaerung";
import { longExplanationSample } from "../lib/symbols/explanation-sample";
import { symbolById } from "../lib/symbols/stock";

/**
 * The elements a catalog text may render to.
 *
 * Text structure (paragraphs, headings, lists, emphasis, code, quotes, rules,
 * tables from GFM) and the output of KaTeX (`span`, `svg`, `path`, `line`).
 * Deliberately absent: `a`, `img`, `input`, `iframe`, `video`, `audio`,
 * `script`, `style`, `form`, `button`.
 */
export const CATALOG_MARKDOWN_ELEMENTS: readonly string[] = [
  "p",
  "h1",
  "h2",
  "h3",
  "h4",
  "h5",
  "h6",
  "ul",
  "ol",
  "li",
  "strong",
  "em",
  "del",
  "code",
  "pre",
  "blockquote",
  "hr",
  "br",
  "sup",
  "sub",
  "table",
  "thead",
  "tbody",
  "tr",
  "th",
  "td",
  "span",
  "svg",
  "path",
  "line",
];

const remarkPlugins: Options["remarkPlugins"] = [remarkGfm, remarkMath];

const rehypePlugins: Options["rehypePlugins"] = [
  [
    rehypeKatex,
    {
      // A broken formula in a catalog text must never empty the panel: KaTeX
      // renders the error inline instead of throwing.
      throwOnError: false,
      strict: false,
      output: "html",
      errorColor: "#b42318",
    },
  ],
];

/** Which text of a symbol: its card, or its own formula as a preview. */
export type CatalogTextPart = "explanation" | "preview";

export type CatalogMarkdownProps = {
  /** The symbol whose text is rendered. The text itself is resolved here. */
  readonly symbolId: string;
  /** The wanted language; the catalog falls back per field. */
  readonly language: string;
  readonly part: CatalogTextPart;
  /**
   * Developer switch: the card expanded into a long document
   * (`longExplanationSample`). A flag, not a text.
   */
  readonly sample?: boolean;
};

/**
 * The catalog text behind an id — the one place a text for this renderer comes
 * from. `null`: the catalog of this page has no such text, or there is no
 * catalog.
 */
function catalogText(
  symbolId: string,
  language: string,
  part: CatalogTextPart,
  sample: boolean,
): string | null {
  const symbol = symbolById(symbolId);
  if (symbol === null) return null;
  if (part === "preview") return `$${symbol.latex}$`;
  const explanation = erklaerungFuer(symbolId, language);
  if (explanation === null) return null;
  return sample ? longExplanationSample(explanation.text, symbol.latex) : explanation.text;
}

export function CatalogMarkdown({
  symbolId,
  language,
  part,
  sample = false,
}: CatalogMarkdownProps): ReactElement | null {
  const text = catalogText(symbolId, language, part, sample);
  if (text === null) return null;
  return createElement(
    "div",
    { className: "catalog-markdown" },
    createElement(
      Markdown,
      {
        remarkPlugins,
        rehypePlugins,
        allowedElements: CATALOG_MARKDOWN_ELEMENTS,
        unwrapDisallowed: true,
        skipHtml: true,
      },
      text,
    ),
  );
}
