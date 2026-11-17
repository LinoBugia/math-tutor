/**
 * The guard of order 49b: **the client builds no symbol catalog in.**
 *
 * > Der Client baut **keinen** Symbolkatalog mehr ein. Was die Palette und das
 * > i-Feld zeigen, kommt aus `GET /api/symbol-catalog`.
 * >
 * > — order 49b, "Die eine Zusicherung", quoted, not translated
 *
 * Until order 49b two generated files with 34 classes, 320 symbols and their
 * explanations stood in `src/lib/symbols/`. They are gone. This module is what
 * keeps them — or a hand-written successor — from coming back unnoticed: it
 * knows what the catalog says, and it looks for that in what the client ships.
 * Two users, like `scripts/spuren.ts`: `tests/symbol-catalog-guard.test.ts` in
 * the source tree, `scripts/verify-catalog-free.mjs` in the built `dist`.
 *
 * ## What counts as a trace
 *
 * **Texts.** Every sentence the catalog carries that only a catalog carries:
 * the parts of a card (summary, the parts of its form, its notes), the
 * one-sentence explanations of the first two deliveries, the descriptions of
 * the classes, the reasons for a form. A text is looked for by its longest
 * stretch without a quote or a backslash — so that it is found whichever way a
 * source file or a bundler quotes it — and only if that stretch is long and
 * has several words.
 *
 * **Ids.** A catalog built into a client needs ids. No file of the source tree
 * names one as a string — measured for order 49b: of 474 ids, none. A bundle
 * also carries the libraries, and a library has words of its own: short ones
 * such as `plus`, so there only the ids with a hyphen count — and one with a
 * hyphen too, measured: MathLive's menu has an entry `nth-derivative`, which is
 * also the id of a symbol. Such a word is not waved through by a list here.
 * `libraryWords()` looks it up in the dependency itself: an id in the bundle
 * counts unless a package the client depends on names that very string.
 *
 * ## What deliberately does not count
 *
 * **Labels.** The names of mathematical things are the same words wherever
 * they stand: the client's quick building blocks are called "Fraction" and
 * "Binomial coefficient" in `i18n.ts` since the first milestone, and so are the
 * catalog's symbols. A rule that reported them would be red on the day it was
 * written and would be switched off. A catalog of labels alone is caught by its
 * ids. **Formulas** do not count for the same reason: `\frac{a}{b}` is nobody's
 * text.
 *
 * ## Where the texts come from
 *
 * From `../symbol-taxonomie/` — **all three deliveries**, not only the one the
 * host serves today: the files that were built in until order 49b were made
 * from the first one, and their return would be a text of that delivery.
 *
 * A text Lino changes in the console afterwards is not in these files. That is
 * a named limit and not a gap in the property: what the guard keeps out is a
 * catalog *built in*, and anything built in comes from a delivery.
 *
 * Reads only. Floors against the empty set stand at the reading.
 */
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));

/** The client tree. */
export const CLIENT_ROOT = join(here, "..");

/** The deliveries — the tree next to the client tree. Read only. */
export const TAXONOMY_ROOT = join(CLIENT_ROOT, "..", "symbol-taxonomie");

/** The files of the three deliveries, and the list each of them carries. */
const DELIVERIES: readonly (readonly [string, "klassen" | "symbole"])[] = [
  ["klassen.json", "klassen"],
  ["symbole.json", "symbole"],
  ["klassen-v2.json", "klassen"],
  ["symbole-v2.json", "symbole"],
  ["symbole-v3.json", "symbole"],
];

/** The members of an entry that carry catalog texts. Not `label`: see the module head. */
const TEXT_MEMBERS = ["description", "explanation", "explanation_content", "format_reason"] as const;

/** Members inside a typed card that are formulas or single marks, not text. */
const NOT_TEXT = new Set(["example_latex", "notation_latex", "latex", "marker", "slot"]);

/** A probe has at least this many characters and this many words. */
export const MIN_PROBE_LENGTH = 24;
export const MIN_PROBE_WORDS = 4;

/**
 * Floors: below these the deliveries were not read, and a clean scan would mean
 * nothing. Measured for order 49b: 6369 texts and 474 ids.
 */
const MIN_PROBES = 5000;
const MIN_IDS = 400;

export type CatalogTraces = {
  /** What is looked for in a text: a stretch of a catalog sentence → where it is from. */
  readonly probes: ReadonlyMap<string, string>;
  /** Every id of a class or a symbol, of any delivery. */
  readonly ids: readonly string[];
};

/**
 * The longest stretch of a text without a quote or a backslash.
 *
 * A source file writes a text between quotes and escapes what it must; a
 * bundler may choose other quotes. Whatever they do, a stretch without any of
 * these characters stands in the file as it stands in the catalog.
 */
export function probeOf(text: string): string | null {
  let best = "";
  for (const stretch of text.split(/["'`\\\n]/)) {
    const trimmed = stretch.trim();
    if (trimmed.length > best.length) best = trimmed;
  }
  if (best.length < MIN_PROBE_LENGTH) return null;
  if (best.split(/\s+/).length < MIN_PROBE_WORDS) return null;
  return best;
}

function collectTexts(value: unknown, where: string, into: Map<string, string>): void {
  if (typeof value === "string") {
    const probe = probeOf(value);
    if (probe !== null && !into.has(probe)) into.set(probe, where);
    return;
  }
  if (Array.isArray(value)) {
    for (const item of value) collectTexts(item, where, into);
    return;
  }
  if (typeof value === "object" && value !== null) {
    for (const [name, member] of Object.entries(value)) {
      if (!NOT_TEXT.has(name)) collectTexts(member, where, into);
    }
  }
}

/** What the catalog says and how it names things — read from the deliveries. */
export function readCatalogTraces(root: string = TAXONOMY_ROOT): CatalogTraces {
  const probes = new Map<string, string>();
  const ids = new Set<string>();
  for (const [file, list] of DELIVERIES) {
    const path = join(root, file);
    if (!existsSync(path)) {
      throw new Error(
        `The delivery is not readable: ${path}\n` +
          "Without it the guard has nothing to look for, and a scan for nothing always passes.",
      );
    }
    const entries = (JSON.parse(readFileSync(path, "utf8")) as Record<string, unknown>)[list] as Record<
      string,
      unknown
    >[];
    for (const entry of entries) {
      ids.add(String(entry.id));
      for (const member of TEXT_MEMBERS) {
        if (entry[member] !== undefined) collectTexts(entry[member], `${file}: ${String(entry.id)}.${member}`, probes);
      }
    }
  }
  if (probes.size < MIN_PROBES || ids.size < MIN_IDS) {
    throw new Error(
      `Only ${probes.size} catalog texts and ${ids.size} ids read from ${root} ` +
        `(at least ${MIN_PROBES} and ${MIN_IDS} expected) — the guard would look for almost nothing.`,
    );
  }
  return { probes, ids: [...ids] };
}

export type ScannedFile = { readonly file: string; readonly text: string };

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export type ScanOptions = {
  /**
   * `all`: every id counts (the source tree). `hyphenated`: only ids with a
   * hyphen (a minified bundle, where a short word is also a library's).
   */
  readonly ids: "all" | "hyphenated";
};

/** The first characters of a probe index it: a text is searched once, not once per probe. */
const PREFIX = 16;
const PREFIX_INDEX = new WeakMap<CatalogTraces, ReadonlyMap<string, readonly string[]>>();

function prefixIndex(traces: CatalogTraces): ReadonlyMap<string, readonly string[]> {
  let index = PREFIX_INDEX.get(traces);
  if (index === undefined) {
    const built = new Map<string, string[]>();
    for (const probe of traces.probes.keys()) {
      const key = probe.slice(0, PREFIX);
      built.set(key, [...(built.get(key) ?? []), probe]);
    }
    index = built;
    PREFIX_INDEX.set(traces, index);
  }
  return index;
}

/**
 * Every trace of the catalog in the given files — one line per finding, empty
 * when there is none.
 */
export function findCatalogTraces(
  files: readonly ScannedFile[],
  traces: CatalogTraces,
  options: ScanOptions,
): string[] {
  const findings: string[] = [];
  const index = prefixIndex(traces);
  const ids = options.ids === "all" ? traces.ids : traces.ids.filter((id) => id.includes("-"));
  const quotedId = new RegExp(`["'\`](${ids.map(escapeRegExp).join("|")})["'\`]`, "g");
  for (const { file, text } of files) {
    const found = new Set<string>();
    for (let position = 0; position + PREFIX <= text.length; position += 1) {
      const candidates = index.get(text.slice(position, position + PREFIX));
      if (candidates === undefined) continue;
      for (const probe of candidates) {
        if (!found.has(probe) && text.startsWith(probe, position)) found.add(probe);
      }
    }
    for (const probe of found) findings.push(`TEXT  ${file}: "${probe}" (${traces.probes.get(probe)})`);
    const named = new Set([...text.matchAll(quotedId)].map((match) => match[1]));
    for (const id of named) findings.push(`ID    ${file}: names the catalog id "${id}"`);
  }
  return findings;
}

/** The script files of a package, without the packages nested in it. */
function packageScripts(directory: string, into: string[] = []): string[] {
  for (const entry of readdirSync(directory)) {
    if (entry === "node_modules") continue;
    const path = join(directory, entry);
    if (statSync(path).isDirectory()) packageScripts(path, into);
    else if (/\.(mjs|cjs|js)$/.test(entry)) into.push(path);
  }
  return into;
}

/**
 * Which of these ids a dependency of the client names itself — and where.
 *
 * Asked for ids that were found in the bundle and are not in the source tree.
 * An id that is missing from the result is named by no dependency: it did not
 * come from a library. The dependencies are read from `package.json`, not from
 * a list here — a new one is looked into without anyone adding it. Every file
 * is read once, whatever the number of ids.
 */
export function libraryWords(ids: readonly string[]): Map<string, string> {
  const found = new Map<string, string>();
  if (ids.length === 0) return found;
  const manifest = JSON.parse(readFileSync(join(CLIENT_ROOT, "package.json"), "utf8")) as {
    dependencies: Record<string, string>;
  };
  const quoted = new RegExp(`["'\`](${ids.map(escapeRegExp).join("|")})["'\`]`, "g");
  for (const dependency of Object.keys(manifest.dependencies)) {
    const directory = join(CLIENT_ROOT, "node_modules", dependency);
    if (!existsSync(directory)) continue;
    for (const path of packageScripts(directory)) {
      for (const match of readFileSync(path, "utf8").matchAll(quoted)) {
        if (!found.has(match[1])) found.set(match[1], relativeToClient(path));
      }
      if (found.size === ids.length) return found;
    }
  }
  return found;
}

/** Comments out: the files of this project explain at length what they do NOT contain. */
export function withoutComments(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/.*$/gm, "$1");
}

function filesUnder(directory: string, extensions: readonly string[]): string[] {
  const found: string[] = [];
  for (const entry of readdirSync(directory)) {
    const path = join(directory, entry);
    if (statSync(path).isDirectory()) found.push(...filesUnder(path, extensions));
    else if (extensions.some((extension) => entry.endsWith(extension))) found.push(path);
  }
  return found;
}

const relativeToClient = (path: string) => relative(CLIENT_ROOT, path).split(sep).join("/");

/** What the client ships, as source: everything under `src/` and the HTML entries. */
const SOURCE_EXTENSIONS = [".ts", ".tsx", ".mjs", ".js", ".css", ".json", ".html", ".md", ".svg"];

/**
 * The source the client is built from — `src/`, `public/` and the HTML entries,
 * without comments. `dev-server/`, `scripts/` and `tests/` are not the client:
 * the fake host reads the delivery at runtime, and the guard itself names what
 * it looks for.
 */
export function clientSourceFiles(): ScannedFile[] {
  const paths = [
    ...filesUnder(join(CLIENT_ROOT, "src"), SOURCE_EXTENSIONS),
    ...filesUnder(join(CLIENT_ROOT, "public"), SOURCE_EXTENSIONS),
    ...readdirSync(CLIENT_ROOT)
      .filter((entry) => entry.endsWith(".html"))
      .map((entry) => join(CLIENT_ROOT, entry)),
  ];
  return paths.map((path) => ({
    file: relativeToClient(path),
    text: /\.(md|svg|html|json)$/.test(path) ? readFileSync(path, "utf8") : withoutComments(readFileSync(path, "utf8")),
  }));
}

/** The built client: every text file under `dist/`. */
const DIST_EXTENSIONS = [".js", ".css", ".html", ".json", ".map", ".svg", ".txt"];

export function distFiles(): ScannedFile[] {
  const dist = join(CLIENT_ROOT, "dist");
  if (!existsSync(dist)) throw new Error(`No build to scan: ${dist}`);
  return filesUnder(dist, DIST_EXTENSIONS).map((path) => ({
    file: relativeToClient(path),
    text: readFileSync(path, "utf8"),
  }));
}

/**
 * What must be gone from the tree for good: the generated files and what made
 * them. A finding per thing that is back.
 */
export function builtInCatalogRelics(): string[] {
  const relics: string[] = [];
  const generated = filesUnder(join(CLIENT_ROOT, "src"), [".ts", ".tsx", ".json", ".js"]).filter((path) =>
    /\.generated\.|katalog|catalog\.json|symbole\.json|klassen\.json/.test(relativeToClient(path)),
  );
  for (const path of generated) relics.push(`RELIC ${relativeToClient(path)}: a catalog file in the source tree`);
  for (const script of ["scripts/symbol-katalog.ts", "scripts/build-symbol-catalog.ts"]) {
    if (existsSync(join(CLIENT_ROOT, script))) relics.push(`RELIC ${script}: the catalog generator is back`);
  }
  const scripts = (JSON.parse(readFileSync(join(CLIENT_ROOT, "package.json"), "utf8")) as { scripts: Record<string, string> })
    .scripts;
  for (const [name, command] of Object.entries(scripts)) {
    if (name.startsWith("symbols:") || /symbol-taxonomie|symbol-katalog|build-symbol/.test(command)) {
      relics.push(`RELIC package.json: the script "${name}" builds a catalog in`);
    }
  }
  // No module of the client reads the delivery or a JSON catalog at build time.
  for (const { file, text } of clientSourceFiles()) {
    if (!/\.(ts|tsx|mjs|js)$/.test(file)) continue;
    if (/symbol-taxonomie/.test(text)) relics.push(`RELIC ${file}: reaches into symbol-taxonomie/`);
    if (/from\s+["'][^"']+\.json["']|import\s*\(\s*["'][^"']+\.json["']/.test(text)) {
      relics.push(`RELIC ${file}: imports a JSON file`);
    }
  }
  return relics;
}
