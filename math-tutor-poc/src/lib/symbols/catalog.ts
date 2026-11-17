/**
 * The symbol catalog, as the host delivers it — order 49b.
 *
 * > Der Client baut **keinen** Symbolkatalog mehr ein. Was die Palette und das
 * > i-Feld zeigen, kommt aus `GET /api/symbol-catalog`.
 * >
 * > — order 49b, "Die eine Zusicherung", quoted, not translated
 *
 * Until order 49b two generated files stood in this directory, built from
 * `symbol-taxonomie/` by `npm run symbols:build`. A changed text needed a new
 * build of the client. Since order 49 the host's database is the truth at
 * runtime (decision of 2026-10-02 §4); this module is the client's half: it
 * **reads** an answer of the catalog route and **holds** it, with its revision,
 * in memory. Nothing here is persisted, and nothing here knows a symbol, a
 * class or a text before an answer arrived.
 *
 * ## Two halves, on purpose
 *
 * `readCatalogAnswer()` is pure: an unknown value in, a catalog out, or a
 * refusal. The store below it holds the one catalog of this page. Neither half
 * calls the host — the call is `oracle-client.ts`, and the answer is handed in
 * by `App.tsx`. So no module that *sends* can reach this one in the import
 * graph, exactly as before (`tests/symbol-palette.test.ts`): the explanations
 * are display text and never travel back out.
 *
 * ## An answer the client cannot compute with is refused, not trimmed
 *
 * The host answers `503` rather than hand out a shorter catalog (report 49 §6,
 * point 7). The client mirrors that: a stage rule it does not know, a symbol
 * whose stage is not in the stage order, a base symbol that does not exist —
 * each is a refusal with a reason, never a default in place of a member. A
 * palette that silently used `cumulative` because the member was unreadable
 * would be exactly the silent replacement Grundsatz K rules out.
 *
 * ## What is taken over, and what is not
 *
 * Only the members the client uses are copied; the rest of the answer is not
 * kept. Not taken: `unicode`, `explanationKind`, the typed `content`, the
 * `speech` and the writing order. The card the explanation panel shows is the
 * host's composed `markdown` — one composition, in the host, so a text changed
 * in the console is the text shown here. The names of the members read are
 * held against the host's own models in `tests/symbol-catalog-contract.test.ts`.
 *
 * ## Every answer is installed — the revision is a label, not a reason to skip
 *
 * The host's `revision` is a hash of its answer. It is kept with the catalog
 * and can be asked for, but it is never the reason to keep an older catalog:
 * whatever answer arrives replaces the one before. A client that kept its copy
 * because the label was the same would show a stale text the moment the label
 * was wrong — and the order asks for the opposite property, that a changed
 * answer appears "ohne Neubau", under the same revision or a new one.
 */
import type { Sprachtexte } from "./text";

/** The contract of the response (`SYMBOL_CATALOG_CONTRACT` of the host). */
export const SYMBOL_CATALOG_CONTRACT = "ai-math-tutor-symbol-catalog@v1";

/** What a class is — the four kinds of the host. */
export const CLASS_KINDS = ["superclass", "topic", "notation", "stage"] as const;
export type ClassKind = (typeof CLASS_KINDS)[number];

/**
 * How the stage of a task selects among the symbols of its classes.
 *
 * `cumulative`: the stage of the task **and every lower one**; `exact`: that
 * stage alone. The value is a row of the host (`symbols.stage_rule`) and comes
 * with every response — the client holds no default of its own.
 */
export const STAGE_RULES = ["cumulative", "exact"] as const;
export type StageRule = (typeof STAGE_RULES)[number];

export type CatalogClass = {
  readonly id: string;
  readonly kind: ClassKind;
  /** The superclass of a topic; `null` for every other kind. */
  readonly parentId: string | null;
  readonly label: Sprachtexte;
  readonly description: Sprachtexte;
};

export type CatalogSymbol = {
  readonly id: string;
  readonly latex: string;
  /** The insert template with `#?` placeholders, where a symbol has one. */
  readonly insert: string | null;
  readonly label: Sprachtexte;
  /** Exactly one stage. */
  readonly stageClassId: string;
  /** Topics and notation groups — WITHOUT the stage. */
  readonly classIds: readonly string[];
  /** The composed card by language: Markdown with KaTeX. */
  readonly explanations: Sprachtexte;
};

export type SymbolCatalog = {
  readonly revision: string;
  readonly fallbackLocale: string;
  readonly stageRule: StageRule;
  /** The stage classes from the lowest to the highest. */
  readonly stageOrder: readonly string[];
  /** The symbols shown in every task, in the operator's order. */
  readonly baseSymbols: readonly string[];
  readonly classes: readonly CatalogClass[];
  readonly symbols: readonly CatalogSymbol[];
  readonly classById: ReadonlyMap<string, CatalogClass>;
  readonly symbolById: ReadonlyMap<string, CatalogSymbol>;
};

/**
 * The members this module reads from an response, model by model, in the host's
 * wire spelling. `tests/symbol-catalog-contract.test.ts` holds every name here
 * against the model of the same name in `app/contracts/common.py`: a renamed
 * member in the host turns that test red instead of emptying the palette.
 */
export const CATALOG_MEMBERS_READ = {
  SymbolCatalog: [
    "contract",
    "revision",
    "fallbackLocale",
    "stageRule",
    "stageOrder",
    "baseSymbols",
    "classes",
    "symbols",
  ],
  CatalogClass: ["id", "kind", "parentId", "label", "description"],
  CatalogSymbol: ["id", "latex", "insert", "label", "stageClassId", "classIds", "explanations"],
  SymbolExplanation: ["markdown"],
} as const;

/**
 * Why an response was refused — a closed set, for the test run and the log.
 *
 * Never shown: the surface says in its own words that the catalog could not be
 * read (`fehlertext.ts`).
 */
export type CatalogRefusal =
  | "not_an_object"
  | "contract"
  | "revision"
  | "fallback_locale"
  | "stage_rule"
  | "stage_order"
  | "base_symbols"
  | "classes"
  | "symbols"
  | "empty";

export class CatalogRefusedError extends Error {
  readonly refusal: CatalogRefusal;

  constructor(refusal: CatalogRefusal, detail: string) {
    super(`The symbol catalog was refused (${refusal}): ${detail}`);
    this.name = "CatalogRefusedError";
    this.refusal = refusal;
  }
}

type Json = Record<string, unknown>;

function isObject(value: unknown): value is Json {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isText(value: unknown): value is string {
  return typeof value === "string" && value.length > 0;
}

function isIdList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every(isText);
}

/** A text by language: an object whose values are all strings. */
function texts(value: unknown): Sprachtexte | null {
  if (!isObject(value)) return null;
  const entries = Object.entries(value);
  if (!entries.every(([, text]) => typeof text === "string")) return null;
  return Object.fromEntries(entries) as Sprachtexte;
}

function readClass(value: unknown, position: number): CatalogClass {
  const where = `classes[${position}]`;
  if (!isObject(value)) throw new CatalogRefusedError("classes", `${where} is not an object`);
  const { id, kind, parentId } = value;
  const label = texts(value.label);
  const description = texts(value.description);
  if (!isText(id)) throw new CatalogRefusedError("classes", `${where} has no id`);
  if (!CLASS_KINDS.includes(kind as ClassKind)) {
    throw new CatalogRefusedError("classes", `${where} (${id}) has an unknown kind`);
  }
  if (parentId !== null && !isText(parentId)) {
    throw new CatalogRefusedError("classes", `${where} (${id}) has an unreadable parentId`);
  }
  if (label === null || description === null) {
    throw new CatalogRefusedError("classes", `${where} (${id}) has unreadable texts`);
  }
  return { id, kind: kind as ClassKind, parentId, label, description };
}

function readSymbol(value: unknown, position: number): CatalogSymbol {
  const where = `symbols[${position}]`;
  if (!isObject(value)) throw new CatalogRefusedError("symbols", `${where} is not an object`);
  const { id, latex, insert, stageClassId, classIds } = value;
  if (!isText(id)) throw new CatalogRefusedError("symbols", `${where} has no id`);
  if (!isText(latex)) throw new CatalogRefusedError("symbols", `${where} (${id}) has no latex`);
  if (insert !== null && !isText(insert)) {
    throw new CatalogRefusedError("symbols", `${where} (${id}) has an unreadable insert`);
  }
  const label = texts(value.label);
  if (label === null) throw new CatalogRefusedError("symbols", `${where} (${id}) has no label`);
  if (!isText(stageClassId)) {
    throw new CatalogRefusedError("symbols", `${where} (${id}) has no stageClassId`);
  }
  if (!isIdList(classIds)) {
    throw new CatalogRefusedError("symbols", `${where} (${id}) has unreadable classIds`);
  }
  if (!isObject(value.explanations)) {
    throw new CatalogRefusedError("symbols", `${where} (${id}) has no explanations`);
  }
  const explanations: Record<string, string> = {};
  for (const [locale, card] of Object.entries(value.explanations)) {
    if (!isObject(card) || typeof card.markdown !== "string") {
      throw new CatalogRefusedError("symbols", `${where} (${id}) has an unreadable card (${locale})`);
    }
    explanations[locale] = card.markdown;
  }
  return { id, latex, insert, label, stageClassId, classIds: [...classIds], explanations };
}

/**
 * An response of `GET /api/symbol-catalog` as the catalog the client computes
 * with — or a `CatalogRefusedError`.
 *
 * Pure: it reads its argument and nothing else, and it changes nothing.
 */
export function readCatalogAnswer(response: unknown): SymbolCatalog {
  if (!isObject(response)) throw new CatalogRefusedError("not_an_object", "the response is no object");
  if (response.contract !== SYMBOL_CATALOG_CONTRACT) {
    throw new CatalogRefusedError("contract", `expected ${SYMBOL_CATALOG_CONTRACT}`);
  }
  const { revision, fallbackLocale, stageRule, stageOrder, baseSymbols } = response;
  if (!isText(revision)) throw new CatalogRefusedError("revision", "no revision");
  if (!isText(fallbackLocale)) throw new CatalogRefusedError("fallback_locale", "no fallbackLocale");
  if (!STAGE_RULES.includes(stageRule as StageRule)) {
    throw new CatalogRefusedError("stage_rule", "the stage rule is none of the known ones");
  }
  if (!isIdList(stageOrder)) throw new CatalogRefusedError("stage_order", "no stageOrder");
  if (!isIdList(baseSymbols)) throw new CatalogRefusedError("base_symbols", "no baseSymbols");
  if (!Array.isArray(response.classes)) throw new CatalogRefusedError("classes", "no classes");
  if (!Array.isArray(response.symbols)) throw new CatalogRefusedError("symbols", "no symbols");

  const classes = response.classes.map(readClass);
  const symbols = response.symbols.map(readSymbol);
  if (classes.length === 0 || symbols.length === 0) {
    throw new CatalogRefusedError("empty", "a catalog without classes or without symbols");
  }

  const classById = new Map(classes.map((entry) => [entry.id, entry]));
  const symbolById = new Map(symbols.map((entry) => [entry.id, entry]));
  if (classById.size !== classes.length) throw new CatalogRefusedError("classes", "a class id twice");
  if (symbolById.size !== symbols.length) throw new CatalogRefusedError("symbols", "a symbol id twice");

  // The stage order is exactly the stage classes: the rule is computed over it.
  const stageClasses = classes.filter((entry) => entry.kind === "stage").map((entry) => entry.id);
  const ordered = new Set(stageOrder);
  if (ordered.size !== stageOrder.length || ordered.size !== stageClasses.length) {
    throw new CatalogRefusedError("stage_order", "stageOrder is not the stage classes, each once");
  }
  for (const id of stageClasses) {
    if (!ordered.has(id)) throw new CatalogRefusedError("stage_order", `stage ${id} has no place`);
  }

  for (const symbol of symbols) {
    if (!ordered.has(symbol.stageClassId)) {
      throw new CatalogRefusedError("symbols", `${symbol.id} names a stage that is none`);
    }
    for (const id of symbol.classIds) {
      const kind = classById.get(id)?.kind;
      if (kind !== "topic" && kind !== "notation") {
        throw new CatalogRefusedError("symbols", `${symbol.id} names ${id}, which carries no symbols`);
      }
    }
  }

  if (new Set(baseSymbols).size !== baseSymbols.length) {
    throw new CatalogRefusedError("base_symbols", "a base symbol twice");
  }
  for (const id of baseSymbols) {
    if (!symbolById.has(id)) throw new CatalogRefusedError("base_symbols", `${id} is no symbol`);
  }

  return {
    revision,
    fallbackLocale,
    stageRule: stageRule as StageRule,
    stageOrder: [...stageOrder],
    baseSymbols: [...baseSymbols],
    classes,
    symbols,
    classById,
    symbolById,
  };
}

/*
 * ## The store — the one catalog of this page
 *
 * `null` until *Connect to TIHS* brought an response. Module state and not React
 * state: the editor mounts anew with every click into the canvas, and the
 * explanation panel resolves its texts from here by id.
 */
let current: SymbolCatalog | null = null;
const listeners = new Set<() => void>();

/** The catalog of this page, or `null` before the host delivered one. */
export function getCatalog(): SymbolCatalog | null {
  return current;
}

/**
 * Read an response and make it the catalog of this page.
 *
 * Throws `CatalogRefusedError` and **leaves the store as it was** when the
 * response is no catalog. An accepted response always replaces what was there —
 * see the module head on the revision.
 */
export function installCatalogAnswer(response: unknown): SymbolCatalog {
  const catalog = readCatalogAnswer(response);
  current = catalog;
  for (const listener of listeners) listener();
  return catalog;
}

/** Reports every installed catalog. The return value ends the subscription. */
export function subscribeCatalog(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Back to "no catalog" — for tests. */
export function resetCatalog(): void {
  current = null;
  for (const listener of listeners) listener();
}
