import { readFileSync } from "node:fs";
import { pruefeKatex, KATEX_VERSION } from "./katex-check.mjs";
const zeilen = readFileSync(process.argv[2], "utf8").split("\n").map((s) => s.trim()).filter(Boolean);
const schlecht = [];
for (const z of zeilen) {
  const varianten = z.includes("{") || !/^\\[a-zA-Z]+$/.test(z) ? [z] : [z, `${z}{x}`, `${z}{x}{y}`, `${z}[n]{x}`, `x ${z} y`];
  let ok = false;
  let grund = "";
  for (const v of varianten) {
    const r = pruefeKatex(v);
    if (r.ok) { ok = true; break; }
    grund = r.grund;
  }
  if (!ok) schlecht.push(`${z}  ->  ${grund}`);
}
console.log(`KaTeX ${KATEX_VERSION} — geprueft: ${zeilen.length}, nicht darstellbar: ${schlecht.length}`);
console.log(schlecht.join("\n"));
