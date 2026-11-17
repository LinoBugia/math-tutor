/**
 * Zieht KaTeX' eigene Symboltabelle (Befehl -> Unicode-Zeichen) aus dem
 * installierten Paket. Quelle ist damit KaTeX 0.16.47 selbst, nicht eine Dokuseite.
 */
import { readFileSync, writeFileSync } from "node:fs";
const src = readFileSync(
  new URL("../../math-tutor-poc/node_modules/katex/dist/katex.mjs", import.meta.url),
  "utf8",
);
const re = /defineSymbol\(\s*\w+,\s*\w+,\s*\w+,\s*("(?:[^"\\]|\\.)*"|null),\s*("(?:[^"\\]|\\.)*")/g;
const map = {};
let m;
while ((m = re.exec(src)) !== null) {
  const glyph = m[1] === "null" ? null : JSON.parse(m[1]);
  const cmd = JSON.parse(m[2]);
  if (!cmd.startsWith("\\")) continue;
  if (map[cmd] === undefined) map[cmd] = glyph;
}
writeFileSync(
  new URL("./katex-symbols.json", import.meta.url),
  JSON.stringify(map, null, 0) + "\n",
);
console.log("Befehle mit Unicode-Zuordnung:", Object.keys(map).length);
for (const c of ["\\pm", "\\int", "\\forall", "\\mathbb", "\\aleph", "\\varnothing", "\\nmid", "\\perp", "\\parallel", "\\angle", "\\triangle", "\\cong", "\\propto", "\\ll", "\\infty", "\\nabla", "\\partial", "\\oplus", "\\bmod"])
  console.log(JSON.stringify(c), "->", JSON.stringify(map[c]));
