/**
 * Catalogs for the test run — order 49b.
 *
 * Until order 49b the tests imported the catalog from two generated files of
 * the client tree. Those files are gone: the client builds no catalog in. The
 * tests still need one, and they get it from two places, neither of them a
 * copy:
 *
 *   * **the delivered catalog** — the answer of the catalog route, built from
 *     `../symbol-taxonomie/` the way the host builds it from its database
 *     (`dev-server/symbol-catalog-answer.ts`, held against the host's models in
 *     `tests/symbol-catalog-contract.test.ts`). It goes through
 *     `readCatalogAnswer()` like any answer of the host, so what the tests see
 *     is what the client would hold;
 *   * **a tiny catalog** — a handful of classes and symbols written here, where
 *     a rule is checked against data whose every member the test can name.
 *
 * The delivered numbers are **derived, not written down**: no test names 69,
 * 388 or 95. Each derived set carries a floor instead, so that a delivery read
 * empty turns the suite red rather than green.
 */
import {
  DEFAULT_BASE_SYMBOLS,
  buildCatalogAnswer,
  readDelivery,
  revisionOf,
  type Delivery,
  type PaletteSettings,
} from "../dev-server/symbol-catalog-answer.ts";
import {
  SYMBOL_CATALOG_CONTRACT,
  installCatalogAnswer,
  readCatalogAnswer,
  type SymbolCatalog,
} from "../src/lib/symbols/catalog.ts";

/** Floors — a comparison of two empty sets always passes. */
export const AT_LEAST_CLASSES = 60;
export const AT_LEAST_SYMBOLS = 350;
export const AT_LEAST_INSERTS = 90;

export type Answer = Record<string, unknown>;

/** A symbol as it stands on the wire — with the members the client does not keep. */
export type WireSymbol = {
  id: string;
  latex: string;
  unicode: string | null;
  insert: string | null;
  label: Record<string, string>;
  stageClassId: string;
  classIds: string[];
  explanationKind: string;
  explanations: Record<
    string,
    { markdown: string; content: Record<string, unknown> | null; speech: Record<string, unknown> | null }
  >;
};

export type WireClass = {
  id: string;
  kind: string;
  parentId: string | null;
  label: Record<string, string>;
  description: Record<string, string>;
};

let delivery: Delivery | null = null;

/**
 * The answer of the catalog route for the delivery — a fresh object on every
 * call, so a test may change it without leaking into the next one.
 */
export function deliveredAnswer(settings: PaletteSettings = {}): Answer {
  delivery ??= readDelivery();
  return structuredClone(buildCatalogAnswer(delivery, settings));
}

export function wireSymbols(answer: Answer): WireSymbol[] {
  return answer.symbols as WireSymbol[];
}

export function wireClasses(answer: Answer): WireClass[] {
  return answer.classes as WireClass[];
}

/** The delivered catalog as the client reads it — without touching the store. */
export function deliveredCatalog(settings: PaletteSettings = {}): SymbolCatalog {
  return readCatalogAnswer(deliveredAnswer(settings));
}

/** The delivered catalog, installed as the catalog of the page. */
export function installDelivered(settings: PaletteSettings = {}): SymbolCatalog {
  return installCatalogAnswer(deliveredAnswer(settings));
}

/** The base symbols a new instance of the host starts with. */
export const HOST_BASE_SYMBOLS: readonly string[] = DEFAULT_BASE_SYMBOLS;

/** An answer with its revision computed anew — after a test changed a text. */
export function withRevision(answer: Answer): Answer {
  return { ...answer, revision: revisionOf(answer) };
}

// --- A tiny catalog, every member of it named here -------------------------------

const TINY_TEXT = (id: string) => ({ en: `${id} (en)`, de: `${id} (de)` });

function tinyClass(id: string, kind: string, parentId: string | null = null): WireClass {
  return { id, kind, parentId, label: TINY_TEXT(id), description: TINY_TEXT(`about ${id}`) };
}

function tinySymbol(id: string, stageClassId: string, classIds: string[], insert: string | null = null): WireSymbol {
  return {
    id,
    latex: `\\mathrm{${id.replace(/[^a-z]/g, "")}}`,
    unicode: null,
    insert,
    label: TINY_TEXT(id),
    stageClassId,
    classIds,
    explanationKind: "operator",
    explanations: {
      en: { markdown: `**Card of ${id}.**\n\n$$\nx+${id.length}\n$$`, content: null, speech: null },
      de: { markdown: `**Karte zu ${id}.**`, content: null, speech: null },
    },
  };
}

/**
 * ```text
 * stages   stage-1 < stage-2 < stage-3
 * classes  sup-a (superclass) › topic-a      topic-b (parent sup-a too)      note-n (notation)
 *
 * symbol   classes            stage
 * a-low    topic-a            stage-1
 * a-mid    topic-a            stage-2
 * ab-high  topic-a, topic-b   stage-3
 * b-low    topic-b            stage-1
 * n-mid    note-n             stage-2
 * base-b   topic-b            stage-1     base symbol
 * base-n   note-n             stage-3     base symbol
 * ```
 */
export function tinyAnswer(settings: { stageRule?: string; baseSymbols?: string[] } = {}): Answer {
  return {
    contract: SYMBOL_CATALOG_CONTRACT,
    revision: "tiny-1",
    fallbackLocale: "en",
    stageRule: settings.stageRule ?? "cumulative",
    stageOrder: ["stage-1", "stage-2", "stage-3"],
    baseSymbols: settings.baseSymbols ?? ["base-b", "base-n"],
    classes: [
      tinyClass("sup-a", "superclass"),
      tinyClass("topic-a", "topic", "sup-a"),
      tinyClass("topic-b", "topic", "sup-a"),
      tinyClass("note-n", "notation"),
      tinyClass("stage-1", "stage"),
      tinyClass("stage-2", "stage"),
      tinyClass("stage-3", "stage"),
    ],
    symbols: [
      tinySymbol("a-low", "stage-1", ["topic-a"]),
      tinySymbol("a-mid", "stage-2", ["topic-a"], "\\mathrm{amid}{#?}"),
      tinySymbol("ab-high", "stage-3", ["topic-a", "topic-b"]),
      tinySymbol("b-low", "stage-1", ["topic-b"]),
      tinySymbol("n-mid", "stage-2", ["note-n"]),
      tinySymbol("base-b", "stage-1", ["topic-b"]),
      tinySymbol("base-n", "stage-3", ["note-n"]),
    ],
    writingOrder: [],
  };
}

export function tinyCatalog(settings: { stageRule?: string; baseSymbols?: string[] } = {}): SymbolCatalog {
  return readCatalogAnswer(tinyAnswer(settings));
}
