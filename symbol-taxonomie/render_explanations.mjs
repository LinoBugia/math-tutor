/** Strict formula checks and server rendering through the actual client consumer. */
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = path.dirname(fileURLToPath(import.meta.url));
const client = path.resolve(root, "../math-tutor-poc");
const require = createRequire(path.join(client, "package.json"));
const katex = require("katex");
const { createElement } = require("react");
const { renderToStaticMarkup } = require("react-dom/server");
const { CatalogMarkdown } = await import(pathToFileURL(path.join(client, "src/components/catalog-markdown.ts")));

function strictParse(latex) {
  if (/\\(?:phantom|hphantom|vphantom|color|textcolor|html\w*|href|url)\b/.test(latex)) {
    throw new Error("Hidden, coloured or external content is not an example");
  }
  const warnings = [];
  const previous = console.warn;
  console.warn = (...args) => warnings.push(args.join(" "));
  try {
    katex.renderToString(latex, { throwOnError: true, strict: "error", trust: false });
    if (warnings.length) throw new Error(warnings.join("; "));
    return katex.__parse(latex, { strict: "error", trust: false });
  } finally {
    console.warn = previous;
  }
}

/**
 * Keep the preview's mathematical structure and exact command identities.
 * Ordinary variable letters and numbers are slots. A singleton group is
 * transparent, so _i and _{i} match. Structural slots (sub/sup/numer/denom)
 * remain mandatory even when their contents are variables. Text mode stays
 * distinct from mathematics. No substring search can confuse \in with \int.
 *
 * This uses KaTeX's private parse tree, pinned to the locally installed version
 * and exercised by the mutation suite. A future KaTeX update needs this suite.
 */
function pattern(node) {
  if (Array.isArray(node)) return node.map(pattern).filter(value => value !== null);
  if (!node || typeof node !== "object") return node;
  if (node.type === "ordgroup" && node.body.length === 1) return pattern(node.body[0]);
  if (["mathord", "textord"].includes(node.type) && /^[a-zA-Z0-9]$/.test(node.text)) return null;
  if (node.type === "kern" || node.type === "spacing") return null;
  const result = {};
  for (const [key, value] of Object.entries(node)) {
    if (["loc", "parentIsSupSub"].includes(key) || value === undefined || value === null) continue;
    const next = pattern(value);
    if (next !== null) result[key] = next;
    else if (["base", "sub", "sup", "numer", "denom", "body"].includes(key)) result[key] = {};
  }
  return result;
}

function unwrap(node) {
  return node?.type === "ordgroup" && node.body.length === 1 ? unwrap(node.body[0]) : node;
}

function matches(expected, actual) {
  actual = unwrap(actual);
  if (Array.isArray(expected)) {
    if (!Array.isArray(actual)) actual = [actual];
    let index = 0;
    for (const item of actual) if (index < expected.length && matches(expected[index], item)) index++;
    return index === expected.length;
  }
  if (expected && typeof expected === "object") {
    if (!actual || typeof actual !== "object") return false;
    return Object.entries(expected).every(([key, value]) => key in actual && matches(value, actual[key]));
  }
  return expected === actual;
}

function contains(expected, actual) {
  if (matches(expected, actual)) return true;
  if (!actual || typeof actual !== "object") return false;
  return Object.entries(actual).some(([key, value]) => key !== "loc" && value && typeof value === "object" && contains(expected, value));
}

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const input = JSON.parse(Buffer.concat(chunks).toString("utf8"));
const items = input.map(item => {
  try {
    const example = strictParse(item.example);
    const signature = pattern(strictParse(item.latex));
    if (!signature.length) throw new Error("Preview has no structural signature");
    if (!contains(signature, example)) return { id: item.id, locale: item.locale, ok: false, code: "EXAMPLE.SYMBOL", error: "Valid formula does not contain the symbol's mathematical structure" };
    const html = renderToStaticMarkup(createElement(CatalogMarkdown, { markdown: item.markdown }));
    if (!html.includes('class="katex-display"') || !html.includes("<strong>") || html.includes("katex-error") || html.includes("$$")) {
      return { id: item.id, locale: item.locale, ok: false, code: "MARKDOWN.RENDER", error: "Consumer lost bold summary or display formula, or rendered an error" };
    }
    return { id: item.id, locale: item.locale, ok: true, html };
  } catch (error) {
    return { id: item.id, locale: item.locale, ok: false, code: "KATEX", error: error.message.replace(/\s+/g, " ") };
  }
});
let css;
if (process.argv.includes("--css")) {
  const dist = path.dirname(require.resolve("katex/dist/katex.min.css"));
  css = fs.readFileSync(path.join(dist, "katex.min.css"), "utf8").replace(/url\((fonts\/[^)]+)\)/g, (_, name) => {
    const extension = path.extname(name).slice(1);
    return `url(data:font/${extension};base64,${fs.readFileSync(path.join(dist, name)).toString("base64")})`;
  });
}
process.stdout.write(JSON.stringify({ katex_version: katex.version, items, ...(css ? { css } : {}) }));
