/**
 * The explanation panel behind the `i` — assignment 40, §3.
 *
 * A tooltip was not enough: Lino will put long texts behind the `i`, and they
 * need room, a scrollbar and a way to close. This panel lays itself over the
 * palette area of the editor — the same size, so the editor never changes its
 * height and the formula above stays where it is — and shows one symbol: its
 * preview, its label, the explanation as Markdown, and the language hint from
 * assignment 32b when the delivered language differs from the UI language.
 *
 * ## The one property that matters: there is no text prop
 *
 * The panel takes a **symbol id**, not a text. It resolves label and
 * explanation from the catalog itself (`labelFuer`, `erklaerungFuer`), so the
 * only text that can ever reach the Markdown renderer is master data. Model
 * text — `subexerciseMd`, `label`, `ambiguity` from a model that read a
 * photo — has no parameter to travel through (assignment 37a, B-3 from review
 * 32b). `tests/symbol-explanation.test.ts` holds this at the props type: the
 * only string-typed props are the id and the language. Since order 49b the
 * renderer below it has no text parameter either (`catalog-markdown.ts`): the
 * panel hands it the same id.
 *
 * ## The card is the host's — order 49b §4
 *
 * The catalog delivers every card composed, in its form: an operator with its
 * inputs, action and output, a relation with its claim, a Greek letter with its
 * canonical notations. A letter card without notations carries its statement in
 * the place of the heading — composed so by the host, shown so here. The panel
 * renders the card and adds no word of its own to it.
 *
 * ## Before *Connect to TIHS* — order 49b §2
 *
 * Without a catalog the palette shows the quick building blocks, and they have
 * no explanation. The panel then says exactly that, in the client's own words
 * from `i18n.ts`, and names the block by its own label. It does not show a
 * catalog text, because there is none in this tree.
 *
 * ## Why `createElement` and not JSX
 *
 * This panel is meant to be rendered in the Node test run, with a deliberately
 * long text, through `react-dom/server` — so it is written without JSX. It also
 * imports nothing that needs a browser: no MathLive, no React context, no DOM
 * call. Translator and language come in as props; the focus — into the panel
 * when it opens, back to the `i` when it closes — is the editor's job, because
 * that needs the DOM.
 */
import { createElement, type MouseEvent, type ReactElement } from "react";
import type { Translate } from "../lib/i18n";
import { getCatalog } from "../lib/symbols/catalog";
import { erklaerungFuer } from "../lib/symbols/erklaerung";
import { labelFuer } from "../lib/symbols/palette";
import { quickBlockById } from "../lib/symbols/palette-keys";
import { abweichendeSprache } from "../lib/symbols/sprachhinweis";
import { symbolById } from "../lib/symbols/stock";
import { CatalogMarkdown } from "./catalog-markdown";

export type SymbolExplanationProps = {
  /** The symbol whose explanation is shown. The text is resolved here, never passed in. */
  readonly symbolId: string;
  /** The UI language; the catalog falls back per field and reports what it delivered. */
  readonly language: string;
  readonly t: Translate;
  /**
   * Developer switch: show the catalog sentence expanded into a long document
   * (`longExplanationSample`), to look at the layout before long texts exist.
   */
  readonly sample?: boolean;
  /** Insert this symbol into the formula. */
  readonly onInsert: () => void;
  readonly onClose: () => void;
};

/** Keeps the focus where it is — the buttons act on the formula, not on themselves. */
function keepFocus(event: MouseEvent<HTMLButtonElement>): void {
  event.preventDefault();
}

export function SymbolExplanation({
  symbolId,
  language,
  t,
  sample = false,
  onInsert,
  onClose,
}: SymbolExplanationProps): ReactElement {
  const catalog = getCatalog();
  const symbol = symbolById(symbolId);
  const label = symbol === null || catalog === null ? null : labelFuer(catalog, symbol, language);
  const explanation = erklaerungFuer(symbolId, language);
  /*
   * Before *Connect to TIHS* the id is a quick building block's, and its name
   * is the client's own text. Nothing of it goes through the Markdown renderer.
   */
  const quickBlock = catalog === null ? quickBlockById(symbolId) : null;
  /*
   * The language hint of assignment 32b: when the delivered language differs
   * from the UI language, it is said — a client that shows German and claims
   * English would be the silent fallback that principle K rules out.
   */
  const otherLanguage = abweichendeSprache(explanation?.sprache ?? null, language);
  const titleId = `symbol-explanation-title-${symbolId}`;

  return createElement(
    "div",
    {
      className: "symbol-explanation",
      role: "dialog",
      "aria-labelledby": titleId,
    },
    createElement(
      "div",
      { className: "symbol-explanation__head" },
      symbol === null
        ? null
        : createElement(
            "div",
            { className: "symbol-explanation__preview", "aria-hidden": "true" },
            createElement(CatalogMarkdown, { symbolId, language, part: "preview" }),
          ),
      createElement(
        "h3",
        { className: "symbol-explanation__label", id: titleId },
        // Without any label the id stays — visibly wrong beats an empty heading.
        label?.text ?? (quickBlock === null ? symbolId : t(quickBlock.labelKey)),
      ),
      createElement(
        "div",
        { className: "symbol-explanation__actions" },
        createElement(
          "button",
          {
            type: "button",
            className: "btn btn-primary symbol-explanation__insert",
            onMouseDown: keepFocus,
            onClick: onInsert,
          },
          t("palette.explanation.insert"),
        ),
        createElement(
          "button",
          {
            type: "button",
            className: "btn btn-ghost symbol-explanation__close",
            title: t("palette.explanation.close"),
            "aria-label": t("palette.explanation.close"),
            onClick: onClose,
          },
          "×",
        ),
      ),
    ),
    createElement(
      "div",
      { className: "symbol-explanation__body" },
      explanation === null
        ? createElement(
            "p",
            { className: "symbol-explanation__none" },
            // Not connected: say where explanations come from, instead of "none".
            t(catalog === null ? "palette.offline.explanation" : "palette.info.none"),
          )
        : createElement(CatalogMarkdown, { symbolId, language, part: "explanation", sample }),
      otherLanguage === null
        ? null
        : createElement(
            "p",
            { className: "symbol-explanation__lang" },
            createElement(
              "span",
              { className: "symbol-explanation__lang-tag", title: t("palette.info.otherLanguage") },
              otherLanguage,
            ),
          ),
    ),
  );
}
