/**
 * The quick building blocks — the data alone (moved here by order 49b).
 *
 * Until order 49b this list stood in `math-vocabulary.ts`, next to the code
 * that remembers the order of use in `localStorage`. Since 49b the palette
 * shows these blocks again — as the fallback before *Connect to TIHS* — and
 * the module that turns them into keys (`symbols/palette-keys.ts`) is rendered
 * in the Node test run, which has no `window`. So the list stands in a module
 * of its own, without a browser API; `math-vocabulary.ts` re-exports it, and
 * nothing about the list itself changed.
 */
import type { StringKey } from "./i18n";

/**
 * Schnellbausteine unter dem leeren Feld.
 *
 * `insert` ist die Vorlage — `#?` wird zu einem Platzhalter, in den der Cursor springt.
 * `preview` ist dieselbe Struktur mit Beispielwerten, weil `#?` sich nicht sinnvoll
 * als Vorschau rendern laesst. `label` erscheint als Tooltip.
 */
export type QuickNotation = {
  /** Schluessel statt fertigem Text — der Baustein selbst ist sprachneutral. */
  labelKey: StringKey;
  insert: string;
  preview: string;
};

export const QUICK_NOTATIONS: readonly QuickNotation[] = [
  { labelKey: "quick.fraction", insert: "\\frac{#?}{#?}", preview: "\\frac{a}{b}" },
  { labelKey: "quick.root", insert: "\\sqrt{#?}", preview: "\\sqrt{x}" },
  { labelKey: "quick.power", insert: "{#?}^{#?}", preview: "x^{n}" },
  { labelKey: "quick.sum", insert: "\\sum_{i=1}^{n}#?", preview: "\\sum_{i=1}^{n}a_i" },
  { labelKey: "quick.integral", insert: "\\int_{#?}^{#?}#?\\,\\mathrm{d}x", preview: "\\int_a^b f\\,\\mathrm{d}x" },
  { labelKey: "quick.abs", insert: "\\lvert#?\\rvert", preview: "\\lvert x\\rvert" },
  // Ab hier: erreichbar ueber „…". Die Reihenfolge unten ist nur der Startzustand —
  // benutzte Bausteine wandern nach vorne (siehe noteQuickUse).
  { labelKey: "quick.index", insert: "{#?}_{#?}", preview: "x_{i}" },
  { labelKey: "quick.rootN", insert: "\\sqrt[#?]{#?}", preview: "\\sqrt[n]{x}" },
  { labelKey: "quick.product", insert: "\\prod_{i=1}^{n}#?", preview: "\\prod_{i=1}^{n}a_i" },
  { labelKey: "quick.limit", insert: "\\lim_{#?\\to#?}#?", preview: "\\lim_{x\\to 0}f" },
  { labelKey: "quick.derivative", insert: "\\frac{\\mathrm{d}#?}{\\mathrm{d}#?}", preview: "\\frac{\\mathrm{d}y}{\\mathrm{d}x}" },
  { labelKey: "quick.partial", insert: "\\frac{\\partial#?}{\\partial#?}", preview: "\\frac{\\partial f}{\\partial x}" },
  { labelKey: "quick.log", insert: "\\log_{#?}#?", preview: "\\log_{2}x" },
  { labelKey: "quick.binom", insert: "\\binom{#?}{#?}", preview: "\\binom{n}{k}" },
  { labelKey: "quick.vector", insert: "\\vec{#?}", preview: "\\vec{v}" },
  { labelKey: "quick.mean", insert: "\\bar{#?}", preview: "\\bar{x}" },
  { labelKey: "quick.norm", insert: "\\lVert#?\\rVert", preview: "\\lVert v\\rVert" },
  {
    labelKey: "quick.matrix",
    insert: "\\begin{pmatrix}#? & #?\\\\ #? & #?\\end{pmatrix}",
    preview: "\\begin{pmatrix}a & b\\\\ c & d\\end{pmatrix}",
  },
  {
    labelKey: "quick.cases",
    insert: "\\begin{cases}#? & #?\\\\ #? & #?\\end{cases}",
    preview: "\\begin{cases}a & x<0\\\\ b & x\\geq 0\\end{cases}",
  },
  {
    labelKey: "quick.pq",
    insert: "x_{1,2}=-\\frac{#?}{2}\\pm\\sqrt{\\left(\\frac{#?}{2}\\right)^2-#?}",
    preview: "x_{1,2}=-\\frac{p}{2}\\pm\\sqrt{\\left(\\frac{p}{2}\\right)^2-q}",
  },
  { labelKey: "quick.intIndef", insert: "\\int #?\\,\\mathrm{d}#?", preview: "\\int f\\,\\mathrm{d}x" },
  { labelKey: "quick.intDouble", insert: "\\iint_{#?}#?", preview: "\\iint_D f" },
  {
    labelKey: "quick.derivative2",
    insert: "\\frac{\\mathrm{d}^{2}#?}{\\mathrm{d}#?^{2}}",
    preview: "\\frac{\\mathrm{d}^{2}y}{\\mathrm{d}x^{2}}",
  },
  { labelKey: "quick.exp", insert: "\\mathrm{e}^{#?}", preview: "\\mathrm{e}^{x}" },
  { labelKey: "quick.ln", insert: "\\ln\\left(#?\\right)", preview: "\\ln(x)" },
  { labelKey: "quick.sin", insert: "\\sin\\left(#?\\right)", preview: "\\sin(x)" },
  { labelKey: "quick.hat", insert: "\\hat{#?}", preview: "\\hat{x}" },
  { labelKey: "quick.overline", insert: "\\overline{#?}", preview: "\\overline{AB}" },
  { labelKey: "quick.underbrace", insert: "\\underbrace{#?}_{#?}", preview: "\\underbrace{a+b}_{c}" },
  { labelKey: "quick.numberSet", insert: "\\mathbb{#?}", preview: "\\mathbb{R}" },
  { labelKey: "quick.elementOf", insert: "#?\\in#?", preview: "x\\in\\mathbb{R}" },
  { labelKey: "quick.mapsto", insert: "#?\\mapsto#?", preview: "x\\mapsto x^{2}" },
  { labelKey: "quick.implies", insert: "#?\\implies#?", preview: "a\\implies b" },
  { labelKey: "quick.bigCup", insert: "\\bigcup_{#?}#?", preview: "\\bigcup_{i}A_i" },
  {
    labelKey: "quick.columnVector",
    insert: "\\begin{pmatrix}#?\\\\ #?\\end{pmatrix}",
    preview: "\\begin{pmatrix}x\\\\ y\\end{pmatrix}",
  },
  {
    labelKey: "quick.determinant",
    insert: "\\begin{vmatrix}#? & #?\\\\ #? & #?\\end{vmatrix}",
    preview: "\\begin{vmatrix}a & b\\\\ c & d\\end{vmatrix}",
  },
  {
    labelKey: "quick.bracketMatrix",
    insert: "\\begin{bmatrix}#? & #?\\\\ #? & #?\\end{bmatrix}",
    preview: "\\begin{bmatrix}a & b\\\\ c & d\\end{bmatrix}",
  },
  {
    labelKey: "quick.aligned",
    insert: "\\begin{aligned}#? &= #?\\\\ &= #?\\end{aligned}",
    preview: "\\begin{aligned}f &= a\\\\ &= b\\end{aligned}",
  },
];

/*
 * Jeder Eintrag oben ist gegen `math-formulas-reference-list.md` §2/§3 geprueft:
 * `\iint` und `\bigcup` stehen dort unter den grossen Operatoren, `\overline` und
 * `\underbrace` unter den Dekorationen, `\ln \sin \exp` unter den Funktionen,
 * `\mathbb` unter den Alphabeten, `\mapsto` und `\implies` unter Pfeilen und Logik,
 * `vmatrix`/`bmatrix`/`aligned` unter §3. Bewusst NICHT aufgenommen: `\infty`,
 * `\nabla`, `\angle` — sie stehen in der Liste nicht drin. `\infty` ist ueber
 * MathLives Kuerzel `oo` trotzdem erreichbar.
 */
