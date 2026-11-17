/**
 * The answer of `GET /api/symbol-catalog`, built from the delivery — order 49b.
 *
 * The local fake of the host's client realm has to answer the catalog route,
 * or *Connect to TIHS* against it would fail. It has no database, so it builds
 * the answer the way the host builds it from one: out of the five files of the
 * delivery in `../symbol-taxonomie/`, read at start. Nothing of the catalog is
 * copied into this tree — the fake reads the same files the host imports.
 *
 * This is a second writing of `app/oracle/symbol_catalog_view.py` (`_body`,
 * `_symbol`, `_content`, `_speech`, `revision_of`), and a second writing can
 * drift. Three things hold it in place:
 *
 *   * `tests/symbol-catalog-contract.test.ts` holds every member name of this
 *     answer, model by model, against the host's models in
 *     `app/contracts/common.py` — as an equality;
 *   * the revision is computed the host's way, so two answers with the same
 *     content carry the same revision;
 *   * for order 49b the whole answer was compared with the answer of a running
 *     host on the same delivery (report 49b): equal, member for member.
 *
 * The two settings of the palette are rows of the host (`symbols.base_symbols`,
 * `symbols.stage_rule`). The fake has no rows; it takes them as parameters,
 * with the host's defaults.
 *
 * Reads only. No dependency: `node:fs`, `node:path`, `node:crypto`.
 */
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));

/** The delivery — the tree next to the client tree. Read only. */
export const TAXONOMY_ROOT = join(here, "..", "..", "symbol-taxonomie");

/** The files of the delivery this answer is built from. */
export const DELIVERY_FILES = {
  classes: "klassen-v2.json",
  symbols: "symbole-v3.json",
  writingOrder: "explanation-order-v2.json",
} as const;

export const SYMBOL_CATALOG_CONTRACT = "ai-math-tutor-symbol-catalog@v1";

/**
 * The base symbols a new instance starts with — the eight ids of the decision
 * of 2026-10-02 §2, in its order. A row of the host; here a default.
 */
export const DEFAULT_BASE_SYMBOLS: readonly string[] = [
  "plus",
  "minus",
  "gleich",
  "kleiner",
  "groesser",
  "klammer-rund",
  "doppelpunkt-geteilt",
  "unbekannte-x",
];

/** The stage rule a new instance starts with (decision of 2026-10-02 §1). */
export const DEFAULT_STAGE_RULE = "cumulative";

type Json = Record<string, unknown>;
type Texts = Record<string, string>;

type DeliveredClass = {
  id: string;
  axis: string;
  art?: string;
  parent_id?: string | null;
  label: Texts;
  description: Texts;
};

type DeliveredSymbol = {
  id: string;
  latex: string;
  unicode: string | null;
  insert?: string;
  label: Texts;
  class_ids: string[];
  explanation: Texts;
  explanation_kind: string;
  explanation_content: Record<string, Json>;
  speech: Record<string, Json>;
};

type DeliveredRank = {
  rank: number;
  symbol_id: string;
  priority_topic: string | null;
  notation_class?: string | null;
};

export type Delivery = {
  fallbackLocale: string;
  classes: DeliveredClass[];
  symbols: DeliveredSymbol[];
  writingOrder: DeliveredRank[];
};

/** Reads the delivery. `root` is a parameter so that a test can read a copy. */
export function readDelivery(root: string = TAXONOMY_ROOT): Delivery {
  const read = (name: string) => JSON.parse(readFileSync(join(root, name), "utf8")) as Json;
  const classes = read(DELIVERY_FILES.classes);
  const symbols = read(DELIVERY_FILES.symbols);
  const order = read(DELIVERY_FILES.writingOrder);
  return {
    fallbackLocale: symbols.fallback_locale as string,
    classes: classes.klassen as DeliveredClass[],
    symbols: symbols.symbole as DeliveredSymbol[],
    writingOrder: order.symbols as DeliveredRank[],
  };
}

/** The four kinds — the host's `kind_of`, from the same three members. */
export function kindOf(record: DeliveredClass): "superclass" | "topic" | "notation" | "stage" {
  if (record.axis === "stufe") return "stage";
  if (record.art === "notation") return "notation";
  return record.parent_id ? "topic" : "superclass";
}

function camel(name: string): string {
  const [head, ...rest] = name.split("_");
  return head + rest.map((part) => part.charAt(0).toUpperCase() + part.slice(1)).join("");
}

/** A typed block with its members in wire spelling — lists and objects alike. */
function block(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(block);
  if (typeof value === "object" && value !== null) {
    return Object.fromEntries(
      Object.entries(value as Json).map(([name, member]) => [camel(name), block(member)]),
    );
  }
  return value;
}

/** The six forms, in the order the host's model declares them. */
const FORMS = ["operator", "relation", "structure", "modifier", "named_symbol", "greek_letter"];

function content(kind: string, typed: Json): Json {
  const form = { ...(typed[kind] as Json) };
  // A letter card without notations carries its statement; with notations the
  // delivery has no such member, and the wire says `null`.
  if (kind === "greek_letter" && !("no_canonical_use" in form)) form.no_canonical_use = null;
  const forms = Object.fromEntries(
    FORMS.map((name) => [camel(name), name === kind ? block(form) : null]),
  );
  return {
    summary: typed.summary,
    exampleLatex: typed.example_latex,
    ...forms,
    // A list, in the stored order: the order of the notes is content.
    notes: Object.entries((typed.notes ?? {}) as Texts).map(([name, text]) => ({ kind: name, text })),
  };
}

function speech(stored: Json): Json {
  const examples = ("tests" in stored ? stored.tests : [stored.test]) as Json[];
  return {
    mode: stored.mode,
    primary: stored.primary ?? null,
    alternatives: [...((stored.alternatives ?? []) as string[])],
    roles: { ...((stored.roles ?? {}) as Texts) },
    readings: ((stored.readings ?? []) as Json[]).map((reading) => ({
      when: reading.when,
      primary: reading.primary,
      alternatives: [...(reading.alternatives as string[])],
      roles: { ...(reading.roles as Texts) },
    })),
    examples: examples.map((example) => ({
      latex: example.latex,
      spoken: example.spoken,
      values: { ...((example.values ?? {}) as Texts) },
      readingIndex: example.reading_index ?? null,
    })),
  };
}

function symbol(record: DeliveredSymbol, stages: ReadonlySet<string>): Json {
  const kind = record.explanation_kind;
  const typed = record.explanation_content;
  return {
    id: record.id,
    latex: record.latex,
    unicode: record.unicode,
    insert: record.insert ?? null,
    label: { ...record.label },
    stageClassId: record.class_ids.find((id) => stages.has(id)),
    classIds: record.class_ids.filter((id) => !stages.has(id)),
    explanationKind: kind,
    explanations: Object.fromEntries(
      Object.entries(record.explanation).map(([locale, markdown]) => [
        locale,
        {
          markdown,
          content: locale in typed ? content(kind, typed[locale]) : null,
          speech: locale in typed ? speech(record.speech[locale]) : null,
        },
      ]),
    ),
  };
}

/**
 * Canonical JSON, the host's way: keys sorted, no blanks, characters as
 * written. The order of lists stays — it is content.
 */
export function canonicalJson(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(",")}]`;
  if (typeof value === "object" && value !== null) {
    const record = value as Json;
    return `{${Object.keys(record)
      .sort()
      .map((name) => `${JSON.stringify(name)}:${canonicalJson(record[name])}`)
      .join(",")}}`;
  }
  return JSON.stringify(value);
}

/** The hash of an answer without its member `revision` — the host's `revision_of`. */
export function revisionOf(body: Json): string {
  const { revision: _ignored, ...rest } = body;
  return createHash("sha256").update(canonicalJson(rest), "utf8").digest("hex");
}

export type PaletteSettings = {
  baseSymbols?: readonly string[];
  stageRule?: string;
};

/** The answer of the catalog route for a delivery and the two settings of the palette. */
export function buildCatalogAnswer(delivery: Delivery, settings: PaletteSettings = {}): Json {
  const classes = delivery.classes.map((record) => ({
    id: record.id,
    kind: kindOf(record),
    parentId: record.parent_id ?? null,
    label: { ...record.label },
    description: { ...record.description },
  }));
  const stageOrder = classes.filter((entry) => entry.kind === "stage").map((entry) => entry.id);
  const stages = new Set(stageOrder);
  const body: Json = {
    contract: SYMBOL_CATALOG_CONTRACT,
    fallbackLocale: delivery.fallbackLocale,
    stageRule: settings.stageRule ?? DEFAULT_STAGE_RULE,
    stageOrder,
    baseSymbols: [...(settings.baseSymbols ?? DEFAULT_BASE_SYMBOLS)],
    classes,
    symbols: delivery.symbols.map((record) => symbol(record, stages)),
    writingOrder: delivery.writingOrder.map((entry) => ({
      rank: entry.rank,
      symbolId: entry.symbol_id,
      priorityTopic: entry.priority_topic,
      notationClass: entry.notation_class ?? null,
    })),
  };
  return { ...body, revision: revisionOf(body) };
}
