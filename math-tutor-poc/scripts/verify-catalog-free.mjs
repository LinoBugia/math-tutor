/**
 * Proof in the built client: **no symbol catalog is built in** — order 49b.
 *
 * `tests/symbol-catalog-guard.test.ts` looks into the source tree on every
 * `npm test`. This script goes the other way, as `verify-solution-free.mjs`
 * does for the solution:
 *
 *   source  — no file the client is built from carries a text or an id of the
 *             catalog, and the generated files and their generator are gone;
 *   dist    — the same in the FINISHED build. That catches what a look at the
 *             sources cannot: a text that arrives through a chain of imports,
 *             a JSON file a plugin inlines, a generated module somebody added
 *             to the bundle without putting it under `src/`.
 *
 * What a trace is, and what deliberately is none, stands in
 * `scripts/catalog-traces.ts` — the one list both halves use.
 *
 * Three passes:
 *
 *   1. source and `dist` carry no trace of the catalog;
 *   2. the counter-probe — a card of the catalog and its id are BUILT IN, as a
 *      real module in the real entry graph, and the check MUST turn red in both
 *      halves. Without it a green run would prove nothing. The card and the id
 *      are read from the delivery at run time: the probe names no text itself;
 *   3. after the probe the tree and the build are clean again.
 *
 * The probe is taken back in every case, also when the run is aborted.
 *
 * Start:  npm run verify:catalog-free
 * Exit:   0 = clean and the counter-probe was found, 1 = not.
 */
import { execFileSync } from "node:child_process";
import { readFileSync, rmSync, unlinkSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  TAXONOMY_ROOT,
  builtInCatalogRelics,
  clientSourceFiles,
  distFiles,
  findCatalogTraces,
  libraryWords,
  readCatalogTraces,
} from "./catalog-traces.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const dist = join(root, "dist");

/** The probe module. It exists only while the counter-probe runs. */
const PROBE_MODULE = join(root, "src", "lib", "symbols", "catalog-counter-probe.tmp.ts");
const PROBE_FILE = "src/lib/symbols/catalog-counter-probe.tmp.ts";
const PROBE_ENTRY = join(root, "src", "main.tsx");
const PROBE_IMPORT = '\nimport "./lib/symbols/catalog-counter-probe.tmp";\n';

const traces = readCatalogTraces();

function sourceFindings() {
  const files = clientSourceFiles();
  return {
    count: files.length,
    findings: [...findCatalogTraces(files, traces, { ids: "all" }), ...builtInCatalogRelics()],
  };
}

/**
 * An id in the bundle that a dependency names itself is that library's word,
 * not a catalog built in — looked up in the packages on every run
 * (`libraryWords()`); what no dependency names stays a finding.
 */
const notCounted = new Map();

function distFindings() {
  const files = distFiles();
  const all = findCatalogTraces(files, traces, { ids: "hyphenated" });
  const idOf = (finding) => /^ID .*names the catalog id "([^"]+)"$/.exec(finding)?.[1];
  const own = libraryWords([...new Set(all.map(idOf).filter((id) => id !== undefined))]);
  for (const [id, where] of own) notCounted.set(id, where);
  return { count: files.length, findings: all.filter((finding) => !own.has(idOf(finding))) };
}

function libraryNote() {
  const words = [...notCounted];
  return words.length === 0
    ? ""
    : `\n      not counted, a dependency's own word: ${words.map(([id, where]) => `"${id}" (${where})`).join(", ")}`;
}

function build() {
  rmSync(dist, { recursive: true, force: true });
  execFileSync("npm", ["run", "build"], { cwd: root, env: { ...process.env }, stdio: "pipe" });
}

let failed = 0;

console.log(
  `ok  what is looked for: ${traces.probes.size} catalog texts and ${traces.ids.length} ids, ` +
    `read from ${TAXONOMY_ROOT}`,
);

// --- Pass 1: source and dist -------------------------------------------------------

const source = sourceFindings();
if (source.findings.length > 0) {
  failed = 1;
  console.error("FAILED — the client's source carries catalog content:");
  for (const finding of source.findings) console.error(`  ${finding}`);
} else {
  console.log(`ok  source:  ${source.count} files, no trace of the catalog`);
}

build();
const built = distFindings();
if (built.findings.length > 0) {
  failed = 1;
  console.error("FAILED — the built client carries catalog content:");
  for (const finding of built.findings) console.error(`  ${finding}`);
} else {
  console.log(`ok  dist:    ${built.count} files, no trace of the catalog${libraryNote()}`);
}

// --- Pass 2: the counter-probe -------------------------------------------------------
//
// A card of the catalog is built in — the way the generated files carried the
// explanations until order 49b: as a string of a module the app imports.

const delivered = JSON.parse(readFileSync(join(TAXONOMY_ROOT, "symbole-v3.json"), "utf8")).symbole;
const probeSymbol = delivered.find((symbol) => symbol.id.includes("-"));
const entryBefore = readFileSync(PROBE_ENTRY, "utf8");
let probeSource = [];
let probeDist = [];

try {
  writeFileSync(
    PROBE_MODULE,
    [
      "// Counter-probe of scripts/verify-catalog-free.mjs. Deleted after the run.",
      "export const BUILT_IN_CATALOG = {",
      `  id: ${JSON.stringify(probeSymbol.id)},`,
      `  explanation: ${JSON.stringify(probeSymbol.explanation.en)},`,
      "};",
      "",
      "// Used through globalThis, so that the bundler does not drop it.",
      "(globalThis as unknown as Record<string, unknown>).__catalogProbe = BUILT_IN_CATALOG;",
      "",
    ].join("\n"),
    "utf8",
  );
  writeFileSync(PROBE_ENTRY, entryBefore + PROBE_IMPORT, "utf8");

  build();
  probeSource = sourceFindings().findings;
  probeDist = distFindings().findings;
} finally {
  writeFileSync(PROBE_ENTRY, entryBefore, "utf8");
  try {
    unlinkSync(PROBE_MODULE);
  } catch {
    // Already gone — nothing to do.
  }
  // No half build stays: the standard build is the normal state.
  build();
}

const inSource = (kind) => probeSource.some((finding) => finding.startsWith(`${kind} ${PROBE_FILE}:`));
const inDist = (kind) => probeDist.some((finding) => finding.startsWith(`${kind} dist/`));

if (!inSource("TEXT ") || !inSource("ID   ") || !inDist("TEXT ") || !inDist("ID   ")) {
  failed = 1;
  console.error(
    "FAILED — the counter-probe was not found. A card of the catalog was built in and the\n" +
      "         check stayed green. Then pass 1 proves nothing:\n" +
      `         source ${probeSource.length} finding(s), dist ${probeDist.length} finding(s).`,
  );
  for (const finding of [...probeSource, ...probeDist]) console.error(`  ${finding}`);
} else {
  console.log(
    `ok  counter-probe: built in, it turns RED — ` +
      `${probeSource.length} finding(s) in the source, ${probeDist.length} in dist`,
  );
  for (const finding of [...probeSource, ...probeDist]) console.log(`      ${finding}`);
}

// --- Pass 3: clean again -----------------------------------------------------------

const after = sourceFindings().findings.concat(distFindings().findings);
if (after.length > 0) {
  failed = 1;
  console.error("FAILED — after the counter-probe the tree is not clean again:");
  for (const finding of after) console.error(`  ${finding}`);
} else {
  console.log("ok  after the counter-probe: source and dist are free again");
}

process.exit(failed);
