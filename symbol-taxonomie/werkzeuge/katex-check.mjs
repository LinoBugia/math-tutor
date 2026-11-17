/**
 * Strenge KaTeX-Pruefung.
 *
 * Ein Symbol gilt nur dann als darstellbar, wenn KaTeX es OHNE Ausnahme UND OHNE
 * Warnung setzt. Die Warnung zaehlt mit, weil KaTeX bei fehlenden Glyphenmetriken
 * ("No character metrics for …") zwar HTML liefert, im Browser aber ein falsch
 * gesetztes oder leeres Zeichen erscheint — genau der Fall, den Kriterium 6 ausschliesst.
 *
 * Geprueft wird gegen exakt die KaTeX-Version, die der Client benutzt.
 */
import { createRequire } from "node:module";
const require = createRequire(
  new URL("../../math-tutor-poc/package.json", import.meta.url),
);
const katex = require("katex");

export const KATEX_VERSION = katex.version;

/** @returns {{ok: true} | {ok: false, grund: string}} */
export function pruefeKatex(latex) {
  const warnungen = [];
  const original = console.warn;
  console.warn = (...args) => warnungen.push(args.join(" "));
  try {
    katex.renderToString(latex, { throwOnError: true, strict: "error", displayMode: false });
  } catch (fehler) {
    return { ok: false, grund: String(fehler.message).replace(/\s+/g, " ").slice(0, 160) };
  } finally {
    console.warn = original;
  }
  if (warnungen.length > 0) {
    return { ok: false, grund: "KaTeX-Warnung: " + warnungen[0].replace(/\s+/g, " ").slice(0, 160) };
  }
  return { ok: true };
}
