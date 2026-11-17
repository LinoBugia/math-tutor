/**
 * The keys of the palette — one shape for both of its sources (order 49b §2).
 *
 * ```text
 * before Connect to TIHS   the quick building blocks   quick-notations.ts, labels from i18n
 * after it                 the symbols of the catalog  catalog.ts, labels from the catalog
 * ```
 *
 * > **Vor dem Verbinden:** Der Canvas mit seinem Formelwerkzeug ist schon
 * > benutzbar. Er zeigt die heutigen Schnellbausteine als **Rückfall** (F-2),
 * > ohne i-Feld-Texte aus dem Katalog, und sagt das ehrlich.
 * >
 * > — order 49b §2, quoted, not translated
 *
 * The quick building blocks are the client's own: 38 templates that have been
 * in this tree since the first milestone, each with a label in `i18n.ts`. They
 * are not a copy of the catalog — they carry no explanation, no class and no
 * stage, and nothing of the catalog's texts. Once a catalog is loaded they
 * leave the page: the catalog has every one of their templates
 * (`tests/symbol-palette.test.ts` holds that).
 *
 * Pure: no store, no React, no DOM. The catalog comes in as a parameter, and
 * `null` means "not connected".
 */
import type { StringKey, Translate } from "../i18n";
import { QUICK_NOTATIONS, type QuickNotation } from "../quick-notations";
import type { CatalogSymbol, SymbolCatalog } from "./catalog";
import { labelFuer, vorlageFuer } from "./palette";

export type PaletteKey = {
  /** A symbol id of the catalog, or the label key of a quick building block. */
  readonly id: string;
  /** What goes into the field on a press, with `#?` placeholders. */
  readonly insert: string;
  /** LaTeX that can be rendered as the key's face. */
  readonly preview: string;
  /** What the info line names. */
  readonly label: string;
  /**
   * The language `label` really stands in (assignment 34 §4.3, §6.3) — the
   * delivered one, which may be the catalog's fallback. `null` for a quick
   * building block: its label comes from `i18n.ts` and is always in the active
   * language. Deliberately not marked on the key: a label is a caption, and a
   * tag on every key of a language not translated yet would be a field of
   * marks instead of a hint. The card's language is shown where the card is.
   */
  readonly labelLanguage: string | null;
};

/** A symbol of the catalog as a key — its label in the wanted language. */
export function keyOfSymbol(
  catalog: SymbolCatalog,
  symbol: CatalogSymbol,
  language: string,
): PaletteKey {
  const label = labelFuer(catalog, symbol, language);
  return {
    id: symbol.id,
    insert: vorlageFuer(symbol),
    preview: symbol.latex,
    // Without any label the id stays — visibly wrong beats a key without a name.
    label: label?.text ?? symbol.id,
    labelLanguage: label?.sprache ?? null,
  };
}

function keyOfQuickBlock(block: QuickNotation, t: Translate): PaletteKey {
  return {
    id: block.labelKey,
    insert: block.insert,
    preview: block.preview,
    label: t(block.labelKey),
    labelLanguage: null,
  };
}

/** The quick building block behind an id, or `null`. */
export function quickBlockById(id: string): QuickNotation | null {
  return QUICK_NOTATIONS.find((block) => block.labelKey === (id as StringKey)) ?? null;
}

/** The fallback: the quick building blocks, in their own order. */
export function quickBlockKeys(t: Translate): readonly PaletteKey[] {
  return QUICK_NOTATIONS.map((block) => keyOfQuickBlock(block, t));
}

/**
 * The key behind an id, in the source that is on the page.
 *
 * With a catalog only its symbols resolve, without one only the quick building
 * blocks: the two never mix, so an id held over from before *Connect to TIHS*
 * resolves to nothing afterwards instead of to a key that is not shown.
 */
export function paletteKeyById(
  catalog: SymbolCatalog | null,
  id: string,
  language: string,
  t: Translate,
): PaletteKey | null {
  if (catalog === null) {
    const block = quickBlockById(id);
    return block === null ? null : keyOfQuickBlock(block, t);
  }
  const symbol = catalog.symbolById.get(id);
  return symbol === undefined ? null : keyOfSymbol(catalog, symbol, language);
}
