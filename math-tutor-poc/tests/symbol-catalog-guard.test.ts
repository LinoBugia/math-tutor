/**
 * No symbol catalog is built into the client — order 49b, counter-probe 1.
 *
 * > **Rote Gegenproben**, bytegleich zurück: 1. ein fest eingebauter
 * > Katalogtext im Client → der Wächter wird rot
 * >
 * > — order 49b, "Nachweis", quoted, not translated
 *
 * Until order 49b `tests/symbol-palette.test.ts` held the opposite: that the
 * copy of the catalog in the client tree was up to date, character for
 * character. The copy is gone, and this file holds that it stays gone.
 *
 * What a trace is, what deliberately is none, and where the texts to look for
 * come from: `scripts/catalog-traces.ts`. The same module looks into the built
 * `dist` (`npm run verify:catalog-free`); this file is the fast, daily half.
 *
 * **A guard that finds nothing looks green** (Client-Review 32b, B-1). So this
 * file also shows, on every run, that the guard can find: a catalog sentence
 * and a catalog id planted into a copy of a real source file are reported —
 * in memory, the tree is not touched.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

import {
  CLIENT_ROOT,
  MIN_PROBE_LENGTH,
  builtInCatalogRelics,
  clientSourceFiles,
  findCatalogTraces,
  libraryWords,
  probeOf,
  readCatalogTraces,
  withoutComments,
} from "../scripts/catalog-traces.ts";
import { deliveredAnswer, wireSymbols, wireClasses } from "./catalog-support.ts";

const TRACES = readCatalogTraces();
const SOURCES = clientSourceFiles();

test("the guard has something to look for, and something to look in", () => {
  // Floors: the deliveries were read, and the source tree was.
  assert.ok(TRACES.probes.size >= 5000, `only ${TRACES.probes.size} catalog texts to look for`);
  assert.ok(TRACES.ids.length >= 400, `only ${TRACES.ids.length} catalog ids to look for`);
  assert.ok(SOURCES.length >= 90, `only ${SOURCES.length} files of the client read`);
  for (const must of ["src/lib/i18n.ts", "src/lib/symbols/catalog.ts", "src/components/SymbolPalette.tsx", "index.html"]) {
    assert.ok(SOURCES.some((entry) => entry.file === must), `${must} is not scanned`);
  }
  // Every probe is long and has several words — a short one would find a label or a formula.
  for (const probe of TRACES.probes.keys()) assert.ok(probe.length >= MIN_PROBE_LENGTH, probe);
});

test("what the guard looks for is what the host delivers — every card of the catalog route is covered", () => {
  /*
   * The texts come from the deliveries, the catalog route from the host. If the
   * two drifted apart the guard would look for yesterday's texts. So: every
   * card of the answer, in every language, contains at least one of the
   * guard's texts — and so does the description of every class.
   */
  const answer = deliveredAnswer();
  const probes = [...TRACES.probes.keys()];
  let cards = 0;
  for (const symbol of wireSymbols(answer)) {
    for (const [language, card] of Object.entries(symbol.explanations)) {
      const summary = probeOf(String((card.content as { summary: string }).summary));
      const known = summary !== null ? TRACES.probes.has(summary) : probes.some((probe) => card.markdown.includes(probe));
      assert.ok(known, `${symbol.id}/${language}: no text of this card is looked for`);
      cards += 1;
    }
  }
  assert.ok(cards >= 700, `only ${cards} cards checked`);
  let descriptions = 0;
  for (const klasse of wireClasses(answer)) {
    for (const text of Object.values(klasse.description)) {
      const probe = probeOf(text);
      if (probe === null) continue;
      assert.ok(TRACES.probes.has(probe), `${klasse.id}: its description is not looked for`);
      descriptions += 1;
    }
  }
  assert.ok(descriptions >= 100, `only ${descriptions} class descriptions checked`);
});

test("no catalog text and no catalog id stands in the client's source", () => {
  const findings = findCatalogTraces(SOURCES, TRACES, { ids: "all" });
  assert.deepEqual(findings, [], `the client carries catalog content:\n${findings.join("\n")}`);
});

test("the generated files, their generator and its script are gone — and nothing reads the delivery", () => {
  assert.deepEqual(builtInCatalogRelics(), []);
  for (const gone of [
    "src/lib/symbols/katalog.generated.ts",
    "src/lib/symbols/erklaerungen.generated.ts",
    "scripts/symbol-katalog.ts",
    "scripts/build-symbol-catalog.ts",
  ]) {
    assert.ok(!existsSync(join(CLIENT_ROOT, gone)), `${gone} is back`);
  }
  const manifest = readFileSync(join(CLIENT_ROOT, "package.json"), "utf8");
  assert.ok(!manifest.includes("symbols:build"), "npm run symbols:build is back");
});

test("counter-probe, standing: a catalog sentence planted into a source file is found", () => {
  const answer = deliveredAnswer();
  const symbol = wireSymbols(answer)[0];
  // The way a built-in catalog would carry it: the card of a symbol as a string of a module.
  const victim = SOURCES.find((entry) => entry.file === "src/lib/symbols/palette.ts");
  assert.ok(victim, "the file to plant into is not scanned");
  const before = findCatalogTraces([victim], TRACES, { ids: "all" });
  assert.deepEqual(before, [], "the file is not clean before the probe");

  for (const language of Object.keys(symbol.explanations)) {
    const planted = {
      file: victim.file,
      text: `${victim.text}\nconst BUILT_IN = ${JSON.stringify(symbol.explanations[language].markdown)};\n`,
    };
    const findings = findCatalogTraces([planted], TRACES, { ids: "all" });
    assert.ok(findings.length >= 1, `the planted ${language} card was not found`);
    assert.ok(findings.every((finding) => finding.startsWith(`TEXT  ${victim.file}:`)), findings.join("\n"));
  }

  // A single sentence of a card is enough — and so is one of the first delivery,
  // the one the client carried until order 49b.
  const first = JSON.parse(
    readFileSync(join(CLIENT_ROOT, "..", "symbol-taxonomie", "symbole.json"), "utf8"),
  ) as { symbole: { id: string; explanation: Record<string, string> }[] };
  for (const language of ["de", "en"]) {
    const sentence = first.symbole[0].explanation[language];
    const findings = findCatalogTraces(
      [{ file: "src/lib/symbols/erklaerungen.generated.ts", text: `export const E = { plus: ${JSON.stringify(sentence)} };` }],
      TRACES,
      { ids: "all" },
    );
    assert.equal(findings.length, 1, `${language}: ${findings.join("\n")}`);
  }

  // However it is quoted: with single quotes, in a template, escaped.
  const sentence = String((symbol.explanations.en.content as { summary: string }).summary);
  for (const wrapped of [`'${sentence}'`, `\`${sentence}\``, `"${sentence}"`, `<p>${sentence}</p>`]) {
    assert.equal(findCatalogTraces([{ file: "x.ts", text: wrapped }], TRACES, { ids: "all" }).length, 1, wrapped);
  }
});

test("counter-probe, standing: a catalog id as a string is found — and a comment about one is not", () => {
  const symbols = wireSymbols(deliveredAnswer());
  const klasse = wireClasses(deliveredAnswer())[12];
  for (const id of [symbols[0].id, symbols[40].id, klasse.id]) {
    const findings = findCatalogTraces(
      [{ file: "src/x.ts", text: `export const TABLE = { id: "${id}", latex: "+" };` }],
      TRACES,
      { ids: "all" },
    );
    assert.deepEqual(findings, [`ID    src/x.ts: names the catalog id "${id}"`]);
  }
  // In a bundle only the ids with a hyphen count: a short word is also a library's.
  const short = symbols.find((symbol) => !symbol.id.includes("-"));
  const long = symbols.find((symbol) => symbol.id.includes("-"));
  assert.ok(short && long);
  const bundle = [{ file: "dist/a.js", text: `x("${short.id}");y("${long.id}")` }];
  assert.deepEqual(findCatalogTraces(bundle, TRACES, { ids: "hyphenated" }), [
    `ID    dist/a.js: names the catalog id "${long.id}"`,
  ]);
  // The source files explain at length what they do not contain; comments are not scanned.
  const explained = withoutComments(`/* the base symbol "${long.id}" is a row of the host */\nexport const x = 1;`);
  assert.deepEqual(findCatalogTraces([{ file: "src/y.ts", text: explained }], TRACES, { ids: "all" }), []);
});

test("in a bundle an id counts unless a dependency names it itself — looked up, not listed", () => {
  /*
   * Measured for order 49b: MathLive's menu has an entry with the very string
   * that is also the id of a symbol. The check of `dist` does not wave it
   * through by a list; it looks into the package. Shown here in both
   * directions on the ids of the catalog, so that the exemption cannot quietly
   * become "every id is somebody's word".
   */
  const hyphenated = TRACES.ids.filter((id) => id.includes("-"));
  assert.ok(hyphenated.length >= 250, `only ${hyphenated.length} ids with a hyphen`); // measured: 293
  const libraryOwn = libraryWords(hyphenated);
  // Few, and each found in a file of a dependency.
  assert.ok(libraryOwn.size <= 3, `${libraryOwn.size} catalog ids are library words: ${[...libraryOwn.keys()].join(", ")}`);
  for (const [id, where] of libraryOwn) assert.match(where, /^node_modules\/[^/]+\//, id);
  // The ids a built-in catalog would carry are nobody's words: the base symbols of the decision.
  for (const id of ["doppelpunkt-geteilt", "klammer-rund", "unbekannte-x"]) {
    assert.ok(hyphenated.includes(id), `${id} is no catalog id any more`);
    assert.ok(!libraryOwn.has(id), `${id} would be waved through`);
  }
  assert.deepEqual([...libraryWords([])], []);
});
