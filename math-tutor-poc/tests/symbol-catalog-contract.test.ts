/**
 * The contract of the catalog route — order 49b §1.
 *
 * > Die Tests, die heute die erzeugten Dateien gegen die Taxonomie vergleichen,
 * > prüfen jetzt den Vertrag der Route.
 * >
 * > — order 49b §1, quoted, not translated
 *
 * Three parties have to agree, and this file holds each pair:
 *
 *   * **the host** — the closed wire models of `GET /api/symbol-catalog` in
 *     `app/contracts/common.py`, read from the host tree (read only);
 *   * **the client's reader** — `src/lib/symbols/catalog.ts`, which takes an
 *     answer apart;
 *   * **the answer the tests and the local fake use** — built from the delivery
 *     by `dev-server/symbol-catalog-answer.ts`, a second writing of the host's
 *     view.
 *
 * Until order 49b the client held the field names of a response only for the
 * models the host's routers name (`tests/solution-free.test.ts`), not for the
 * models nested in them — gap 4 of `scripts/spuren.ts`. For this answer the gap
 * is closed here: every model the answer is built from, every member of it, as
 * an equality. A member added to a symbol of the catalog — `solutionHint`, say —
 * turns this file red, in the client tree, without anyone listing it.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { HOST_WURZEL, camel } from "../scripts/spuren.ts";
import {
  DEFAULT_BASE_SYMBOLS,
  DEFAULT_STAGE_RULE,
  SYMBOL_CATALOG_CONTRACT as ANSWER_CONTRACT,
  canonicalJson,
  revisionOf,
} from "../dev-server/symbol-catalog-answer.ts";
import {
  CATALOG_MEMBERS_READ,
  CLASS_KINDS,
  CatalogRefusedError,
  STAGE_RULES,
  SYMBOL_CATALOG_CONTRACT,
  getCatalog,
  installCatalogAnswer,
  readCatalogAnswer,
  resetCatalog,
  subscribeCatalog,
  type CatalogRefusal,
} from "../src/lib/symbols/catalog.ts";
import {
  AT_LEAST_CLASSES,
  AT_LEAST_INSERTS,
  AT_LEAST_SYMBOLS,
  deliveredAnswer,
  tinyAnswer,
  wireClasses,
  wireSymbols,
  type Answer,
} from "./catalog-support.ts";

// --- The host's models, read from its source ----------------------------------------

const CONTRACT_MODULE = "app/contracts/common.py";

function hostSource(relative: string): string {
  const path = join(HOST_WURZEL, relative);
  assert.ok(existsSync(path), `host file not readable: ${path}`);
  // Without docstrings and comments: the host explains in prose what it does not send.
  return readFileSync(path, "utf8")
    .replace(/"""[\s\S]*?"""/g, "")
    .replace(/(^|[^"'])#.*$/gm, "$1");
}

type HostField = { name: string; model: string | null; container: "one" | "list" | "map" };
type HostModels = Map<string, HostField[]>;

/**
 * Every model of the answer with its fields — the class blocks that derive from
 * `CatalogModel`, the base that forbids undeclared members.
 */
function hostCatalogModels(): HostModels {
  const source = hostSource(CONTRACT_MODULE);
  const names = [...source.matchAll(/^class (\w+)\(CatalogModel\):/gm)].map((match) => match[1]);
  const models: HostModels = new Map();
  for (const name of names) {
    const start = source.indexOf(`class ${name}(CatalogModel):`);
    const rest = source.slice(start + 1);
    const next = /^class /m.exec(rest);
    const block = next ? rest.slice(0, next.index) : rest;
    const fields: HostField[] = [];
    for (const match of block.matchAll(/^ {4}([a-z_][a-z0-9_]*)\s*:\s*([^=\n]+?)(?:\s*=.*)?$/gm)) {
      const annotation = match[2].trim();
      const model = names.find((candidate) => new RegExp(`\\b${candidate}\\b`).test(annotation)) ?? null;
      const container = /^list\[/.test(annotation) ? "list" : /^dict\[/.test(annotation) ? "map" : "one";
      fields.push({ name: camel(match[1]), model, container });
    }
    models.set(name, fields);
  }
  return models;
}

const HOST_MODELS = hostCatalogModels();

/** The members an answer really carries, per model — found by walking it along the host's types. */
function membersOnTheWire(answer: Answer): Map<string, Set<string>> {
  const seen = new Map<string, Set<string>>();
  const mismatches: string[] = [];
  const walk = (value: unknown, model: string, where: string): void => {
    const fields = HOST_MODELS.get(model);
    assert.ok(fields, `no host model ${model}`);
    assert.ok(typeof value === "object" && value !== null && !Array.isArray(value), `${where} is no object`);
    const record = value as Record<string, unknown>;
    const members = seen.get(model) ?? new Set<string>();
    seen.set(model, members);
    const declared = fields.map((field) => field.name).sort();
    const carried = Object.keys(record).sort();
    for (const name of carried) members.add(name);
    // Closed, at every single object: not one member more, not one less.
    if (JSON.stringify(declared) !== JSON.stringify(carried)) {
      mismatches.push(`${where} (${model}): carries ${carried.join(",")} — the host declares ${declared.join(",")}`);
      return;
    }
    for (const field of fields) {
      const member = record[field.name];
      if (field.model === null || member === null) continue;
      if (field.container === "list") {
        (member as unknown[]).forEach((item, index) => walk(item, field.model!, `${where}.${field.name}[${index}]`));
      } else if (field.container === "map") {
        for (const [key, item] of Object.entries(member as Record<string, unknown>)) {
          walk(item, field.model, `${where}.${field.name}.${key}`);
        }
      } else {
        walk(member, field.model, `${where}.${field.name}`);
      }
    }
  };
  walk(answer, "SymbolCatalog", "answer");
  assert.deepEqual(mismatches.slice(0, 5), [], `${mismatches.length} objects differ from the host's models`);
  return seen;
}

// --- 1. The models ---------------------------------------------------------------------

test("the host's catalog models are read — otherwise the comparison checks nothing", () => {
  // Report 49 §6: one closed model and eighteen more, 76 member names. Floors, not literals.
  assert.ok(HOST_MODELS.size >= 15, `only ${HOST_MODELS.size} catalog models read from ${CONTRACT_MODULE}`);
  assert.ok(HOST_MODELS.has("SymbolCatalog") && HOST_MODELS.has("CatalogSymbol") && HOST_MODELS.has("CatalogClass"));
  const total = [...HOST_MODELS.values()].reduce((sum, fields) => sum + fields.length, 0);
  assert.ok(total >= 70, `only ${total} members read`);
  for (const [model, fields] of HOST_MODELS) {
    assert.ok(fields.length >= 2, `${model}: only ${fields.length} members read`);
  }
  // The base of them all forbids what is not declared — that is what makes the sets closed.
  const source = hostSource(CONTRACT_MODULE);
  const base = source.slice(source.indexOf("class CatalogModel("), source.indexOf("class CatalogClass("));
  assert.ok(base.includes('extra="forbid"'), "the host's catalog models are no longer closed");
  // Every model is reachable from the answer: none stands in the file unused.
  const reachable = new Set<string>(["SymbolCatalog"]);
  for (let grown = true; grown; ) {
    grown = false;
    for (const model of [...reachable]) {
      for (const field of HOST_MODELS.get(model) ?? []) {
        if (field.model !== null && !reachable.has(field.model)) {
          reachable.add(field.model);
          grown = true;
        }
      }
    }
  }
  assert.deepEqual([...reachable].sort(), [...HOST_MODELS.keys()].sort());
});

test("the answer carries exactly the members the host declares — every model, every object", () => {
  const answer = deliveredAnswer();
  assert.ok(wireSymbols(answer).length >= AT_LEAST_SYMBOLS);
  assert.ok(wireClasses(answer).length >= AT_LEAST_CLASSES);
  const seen = membersOnTheWire(answer);
  // Every model of the host occurs in the answer, and with every one of its members.
  assert.deepEqual([...seen.keys()].sort(), [...HOST_MODELS.keys()].sort());
  for (const [model, fields] of HOST_MODELS) {
    assert.deepEqual([...seen.get(model)!].sort(), fields.map((field) => field.name).sort(), model);
  }
});

test("counter-probe, standing: one member more on a symbol is found — whatever it is called", () => {
  const answer = deliveredAnswer();
  (wireSymbols(answer)[17] as unknown as Record<string, unknown>).hint = "x";
  assert.throws(() => membersOnTheWire(answer), /symbols\[17\] \(CatalogSymbol\): carries .*hint/);
  const less = deliveredAnswer();
  delete (wireClasses(less)[3] as unknown as Record<string, unknown>).parentId;
  assert.throws(() => membersOnTheWire(less), /classes\[3\] \(CatalogClass\)/);
});

test("the members the client reads exist in the host's models, under exactly these names", () => {
  const read = Object.entries(CATALOG_MEMBERS_READ);
  assert.ok(read.length >= 4, "the reader names fewer than four models");
  for (const [model, members] of read) {
    const declared = HOST_MODELS.get(model);
    assert.ok(declared, `the client reads a model the host does not have: ${model}`);
    const names = declared.map((field) => field.name);
    for (const member of members) {
      assert.ok(names.includes(member), `${model}.${member} is not a member of the host's model`);
    }
  }
  // And the reader really reads them: each name stands in its code.
  const reader = readFileSync(new URL("../src/lib/symbols/catalog.ts", import.meta.url), "utf8").replace(
    /\/\*[\s\S]*?\*\//g,
    "",
  );
  for (const members of Object.values(CATALOG_MEMBERS_READ)) {
    for (const member of members) assert.ok(new RegExp(`\\b${member}\\b`).test(reader), `${member} is not read`);
  }
});

test("contract id, class kinds and stage rules are the host's — as equalities", () => {
  const source = hostSource(CONTRACT_MODULE);
  const literal = (name: string): string[] => {
    const match = new RegExp(`^${name}\\s*=\\s*Literal\\[([\\s\\S]*?)\\]`, "m").exec(source);
    assert.ok(match, `${name} is no longer declared in ${CONTRACT_MODULE}`);
    return [...match[1].matchAll(/"([^"]+)"/g)].map((hit) => hit[1]);
  };
  const contract = /^SYMBOL_CATALOG_CONTRACT: Final = "([^"]+)"/m.exec(source);
  assert.ok(contract, "the host no longer declares the contract id");
  assert.equal(SYMBOL_CATALOG_CONTRACT, contract[1]);
  assert.equal(ANSWER_CONTRACT, contract[1]);
  assert.deepEqual([...CLASS_KINDS], literal("CatalogClassKind"));
  assert.deepEqual([...STAGE_RULES], literal("StageRule"));
});

test("the two settings of the local fake are the host's defaults", () => {
  const source = hostSource("app/storage/konfiguration.py");
  const base = /^BASE_SYMBOLS_DEFAULT: Final = \(([\s\S]*?)^\)/m.exec(source);
  assert.ok(base, "the host no longer declares BASE_SYMBOLS_DEFAULT");
  const ids = [...base[1].matchAll(/"([^"]*)"/g)].map((hit) => hit[1]).join("").split(",");
  assert.ok(ids.length >= 8, `only ${ids.length} default base symbols read`);
  assert.deepEqual([...DEFAULT_BASE_SYMBOLS], ids);
  const rule = /key="symbols\.stage_rule",\s*value_type="enum:([a-z|]+)",\s*vorgabe="([a-z]+)"/.exec(source);
  assert.ok(rule, "the row symbols.stage_rule is no longer declared");
  assert.deepEqual(rule[1].split("|"), [...STAGE_RULES]);
  assert.equal(DEFAULT_STAGE_RULE, rule[2]);
  assert.equal(deliveredAnswer().stageRule, rule[2]);
});

// --- 2. The revision ------------------------------------------------------------------

test("the revision is a hash of everything else in the answer — it moves with every text and with nothing else", () => {
  const answer = deliveredAnswer();
  assert.match(String(answer.revision), /^[0-9a-f]{64}$/);
  assert.equal(revisionOf(answer), answer.revision);
  // The same answer, its members in another order: the same revision.
  const reordered = Object.fromEntries(Object.entries(answer).reverse());
  assert.equal(revisionOf(reordered), answer.revision);
  assert.equal(canonicalJson({ b: 1, a: [2, { d: null, c: "ü" }] }), '{"a":[2,{"c":"ü","d":null}],"b":1}');

  // A text, a class of a symbol, a base symbol, the rule, the fallback language: each moves it.
  const moved = new Set<string>([String(answer.revision)]);
  const changes: ((changed: Answer) => void)[] = [
    (changed) => void (wireSymbols(changed)[0].label.en += "!"),
    (changed) => void (wireSymbols(changed)[0].explanations.de.markdown += " "),
    (changed) => void wireSymbols(changed)[0].classIds.pop(),
    (changed) => void (changed.baseSymbols as string[]).reverse(),
    (changed) => void (changed.stageRule = "exact"),
    (changed) => void (changed.fallbackLocale = "de"),
  ];
  for (const change of changes) {
    const changed = deliveredAnswer();
    change(changed);
    moved.add(revisionOf(changed));
  }
  assert.equal(moved.size, changes.length + 1, "two different answers share a revision");
});

// --- 3. The reader ----------------------------------------------------------------------

test("the reader takes the delivered answer and keeps what the client computes with", () => {
  const answer = deliveredAnswer();
  const catalog = readCatalogAnswer(answer);
  assert.equal(catalog.revision, answer.revision);
  assert.equal(catalog.fallbackLocale, answer.fallbackLocale);
  assert.equal(catalog.stageRule, answer.stageRule);
  assert.deepEqual([...catalog.stageOrder], answer.stageOrder);
  assert.deepEqual([...catalog.baseSymbols], answer.baseSymbols);
  assert.deepEqual(catalog.classes.map((entry) => entry.id), wireClasses(answer).map((entry) => entry.id));
  for (const [index, symbol] of wireSymbols(answer).entries()) {
    const read = catalog.symbols[index];
    assert.equal(read.id, symbol.id);
    assert.equal(read.latex, symbol.latex);
    assert.equal(read.insert, symbol.insert);
    assert.equal(read.stageClassId, symbol.stageClassId);
    assert.deepEqual([...read.classIds], symbol.classIds);
    assert.deepEqual(read.label, symbol.label);
    for (const [language, card] of Object.entries(symbol.explanations)) {
      assert.equal(read.explanations[language], card.markdown, `${symbol.id}/${language}`);
    }
  }
  const inserts = catalog.symbols.filter((symbol) => symbol.insert !== null);
  assert.ok(inserts.length >= AT_LEAST_INSERTS, `only ${inserts.length} insert templates`);
  // Nothing the contract does not name is kept: a symbol of the client has exactly these members.
  assert.deepEqual(Object.keys(catalog.symbols[0]).sort(), [...CATALOG_MEMBERS_READ.CatalogSymbol].sort());
  assert.deepEqual(Object.keys(catalog.classes[0]).sort(), [...CATALOG_MEMBERS_READ.CatalogClass].sort());
  // The reader does not change what it was given.
  assert.deepEqual(answer, deliveredAnswer());
});

test("an answer the client cannot compute with is refused — with its reason, never trimmed", () => {
  const refusals: [CatalogRefusal, (answer: Answer) => unknown][] = [
    ["not_an_object", () => "a string"],
    ["not_an_object", () => null],
    ["not_an_object", () => [tinyAnswer()]],
    ["contract", (answer) => ({ ...answer, contract: "ai-math-tutor-exercise@v1" })],
    ["revision", (answer) => ({ ...answer, revision: "" })],
    ["fallback_locale", (answer) => ({ ...answer, fallbackLocale: 7 })],
    // The German word of the order is not a value of the row (report 49, A-1) — and no default takes its place.
    ["stage_rule", (answer) => ({ ...answer, stageRule: "exakt" })],
    ["stage_rule", ({ stageRule: _gone, ...rest }) => rest],
    ["stage_order", (answer) => ({ ...answer, stageOrder: ["stage-1", "stage-2"] })],
    ["stage_order", (answer) => ({ ...answer, stageOrder: ["stage-1", "stage-2", "stage-2"] })],
    ["stage_order", (answer) => ({ ...answer, stageOrder: ["stage-1", "stage-2", "topic-a"] })],
    ["base_symbols", (answer) => ({ ...answer, baseSymbols: ["base-b", "no-such-symbol"] })],
    ["base_symbols", (answer) => ({ ...answer, baseSymbols: ["base-b", "base-b"] })],
    ["classes", (answer) => ({ ...answer, classes: "none" })],
    ["classes", (answer) => ({ ...answer, classes: [...wireClasses(answer), wireClasses(answer)[0]] })],
    ["classes", (answer) => ({ ...answer, classes: wireClasses(answer).map((entry) => ({ ...entry, kind: "area" })) })],
    ["symbols", (answer) => ({ ...answer, symbols: [...wireSymbols(answer), wireSymbols(answer)[0]] })],
    ["symbols", (answer) => ({ ...answer, symbols: wireSymbols(answer).map((entry) => ({ ...entry, stageClassId: "topic-a" })) })],
    // A superclass carries no symbols: a symbol that names one cannot be placed.
    ["symbols", (answer) => ({ ...answer, symbols: wireSymbols(answer).map((entry) => ({ ...entry, classIds: ["sup-a"] })) })],
    ["symbols", (answer) => ({ ...answer, symbols: wireSymbols(answer).map((entry) => ({ ...entry, explanations: { en: "a text" } })) })],
    ["symbols", (answer) => ({ ...answer, symbols: wireSymbols(answer).map(({ latex: _gone, ...rest }) => rest) })],
    // Never an empty catalog (report 49 §6, point 7).
    ["empty", (answer) => ({ ...answer, symbols: [], baseSymbols: [] })],
  ];
  for (const [refusal, change] of refusals) {
    const changed = change(tinyAnswer());
    assert.throws(
      () => readCatalogAnswer(changed),
      (caught: unknown) => caught instanceof CatalogRefusedError && caught.refusal === refusal,
      `expected the refusal ${refusal}`,
    );
  }
  // And the unchanged one is taken — otherwise the list above proved only that everything is refused.
  assert.equal(readCatalogAnswer(tinyAnswer()).symbols.length, 7);
});

test("the store holds one catalog: every accepted answer replaces it, a refused one leaves it", () => {
  resetCatalog();
  const reports: (string | null)[] = [];
  const unsubscribe = subscribeCatalog(() => reports.push(getCatalog()?.revision ?? null));
  try {
    assert.equal(getCatalog(), null, "a catalog before any answer");

    const first = installCatalogAnswer(tinyAnswer());
    assert.equal(getCatalog(), first);
    assert.equal(getCatalog()?.revision, "tiny-1");

    // A refused answer: thrown, and the catalog of the page is still the first.
    assert.throws(() => installCatalogAnswer({ ...tinyAnswer(), stageRule: "exakt" }), CatalogRefusedError);
    assert.equal(getCatalog(), first);

    // The same revision again: installed all the same — the revision is a label, not a reason to skip.
    const again = installCatalogAnswer(tinyAnswer());
    assert.notEqual(again, first);
    assert.equal(getCatalog(), again);

    const second = installCatalogAnswer({ ...tinyAnswer({ stageRule: "exact" }), revision: "tiny-2" });
    assert.equal(getCatalog(), second);
    assert.equal(second.stageRule, "exact");
    assert.deepEqual(reports, ["tiny-1", "tiny-1", "tiny-2"]);

    unsubscribe();
    resetCatalog();
    assert.equal(getCatalog(), null);
    assert.deepEqual(reports, ["tiny-1", "tiny-1", "tiny-2"], "a report after the subscription ended");
  } finally {
    unsubscribe();
    resetCatalog();
  }
});
