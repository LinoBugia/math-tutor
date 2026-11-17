/**
 * Strict KaTeX rendering of single formulas for order 53 (build_53.py, check_53.py).
 *
 * Input on stdin: a JSON list of {id, latex, display}. Output: {katex_version, items},
 * each item {id, ok, html} or {id, ok: false, error}. The KaTeX of the client is used,
 * read-only, with the options of render_explanations.mjs: throwOnError, strict "error",
 * no trust, and no hidden, coloured or external content. Nothing is written.
 */
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const root = path.dirname(fileURLToPath(import.meta.url));
const client = path.resolve(root, "../math-tutor-poc");
const require = createRequire(path.join(client, "package.json"));
const katex = require("katex");

function render(latex, displayMode) {
  if (/\\(?:phantom|hphantom|vphantom|color|textcolor|html\w*|href|url)\b/.test(latex)) {
    throw new Error("Hidden, coloured or external content is not allowed");
  }
  const warnings = [];
  const previous = console.warn;
  console.warn = (...args) => warnings.push(args.join(" "));
  try {
    const html = katex.renderToString(latex, { throwOnError: true, strict: "error", trust: false, displayMode });
    if (warnings.length) throw new Error(warnings.join("; "));
    return html;
  } finally {
    console.warn = previous;
  }
}

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const input = JSON.parse(Buffer.concat(chunks).toString("utf8"));
const items = input.map((item) => {
  try {
    return { id: item.id, ok: true, html: render(item.latex, Boolean(item.display)) };
  } catch (error) {
    return { id: item.id, ok: false, error: error.message.replace(/\s+/g, " ") };
  }
});
process.stdout.write(JSON.stringify({ katex_version: katex.version, items }));
