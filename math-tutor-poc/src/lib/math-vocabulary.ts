import type { InlineShortcutDefinitions } from "mathlive";
import type { StringKey, Translate } from "./i18n";

/**
 * Eingabeseitiger Wortschatz — Tipphilfen, Platzhalter und Schnellbausteine.
 *
 * Bewusst getrennt von `math-notation.ts`: das hier ist Komfort fuer den Menschen,
 * die Notation dort ist der Vertrag fuer die Maschine. Wer hier etwas ergaenzt, muss
 * nur eines einhalten — das Ergebnis muss LaTeX nach `math-formulas-reference-list.md`
 * §2/§3 sein. Dann bleibt die Nutzlast automatisch vertragskonform.
 *
 * MathLive bringt selbst 262 Inline-Kuerzel mit (gemessen). Hier stehen deshalb nur
 * echte Luecken und zwei Korrekturen — nichts, was ohnehin schon funktioniert.
 * Bereits vorhanden und unveraendert nutzbar: `frac` `sqrt` `sum` `int` `prod` `lim`
 * `RR` `NN` `ZZ` `QQ` `CC` `oo` `AA` `EE` `in` `!in` `uu` `nn` `sube` `supe` `->` `|->`
 * `=>` `<=>` `+-` `*` `xx` `lt=` `gt=` `~~` `-=` `&&` `or` `not`.
 */
export const CUSTOM_SHORTCUTS: InlineShortcutDefinitions = {
  // --- Korrekturen an MathLive-Defaults, die dem Vertrag widersprechen ---

  // MathLive bildet "setminus" auf \backslash ab. §2 fuehrt die Mengendifferenz
  // als \setminus — anderer Abstand, andere Bedeutung.
  setminus: "\\setminus",
  // MathLives "!=" liefert \ne. §2 schreibt \neq. (math-notation.ts faengt \ne
  // zusaetzlich ab, falls es ueber die Tastatur statt ueber das Kuerzel kommt.)
  "!=": "\\neq",

  // --- Luecken aus §2 ---

  simeq: "\\simeq",
  "-+": "\\mp",
  emptyset: "\\emptyset",
  implies: "\\implies",
  // §2 schreibt Betrag und Norm ausdruecklich mit \lvert / \lVert, nicht mit | oder \|.
  abs: "\\lvert#?\\rvert",
  norm: "\\lVert#?\\rVert",
  binom: "\\binom{#?}{#?}",
  vec: "\\vec{#?}",
  hat: "\\hat{#?}",
  bar: "\\bar{#?}",
  text: "\\text{#?}",

  // --- §3 Mehrteilige Strukturen ---

  pmatrix: "\\begin{pmatrix}#? & #?\\\\ #? & #?\\end{pmatrix}",
  cases: "\\begin{cases}#? & #?\\\\ #? & #?\\end{cases}",

  // --- Deutsche Schulmathematik ---

  pq: "x_{1,2}=-\\frac{p}{2}\\pm\\sqrt{\\left(\\frac{p}{2}\\right)^2-q}",
  mw: "\\bar{x}",
  qed: "\\blacksquare",
};

/**
 * Eintraege, die aus MathLives Kontextmenue (☰ im Eingabefeld) verschwinden.
 *
 * - `mode`   — enthaelt „Text" und „LaTeX". Dieses Overlay ist ausschliesslich fuer
 *              Formeln da; wer Fliesstext will, nimmt Excalidraws Textwerkzeug.
 *              Im Textmodus getippte Zeichen landen sonst als aufrechter Text in
 *              einer Formel, was den Vertrag aus der Reference List unterlaeuft.
 * - `variant` — Schriftvarianten (Fraktur, kalligrafisch, fett …). Nicht gebraucht.
 * - `ce-*`   — „Auswerten", „Vereinfachen", „Loesen". Die brauchen die ComputeEngine,
 *              die bewusst nicht mehr geladen wird (siehe README). Ohne sie waeren
 *              das drei Menuepunkte, die nichts tun.
 * - `background-color` — setzt zwar `\colorbox{…}`, aber das kommt beim Rastern nicht
 *              an: der Offscreen-Knoten ist transparent, die Hinterlegung bleibt
 *              unsichtbar. Ein Menuepunkt ohne Wirkung.
 *
 * Die Textfarbe bleibt drin — `\textcolor{…}` uebersteht die Kanonisierung und wird
 * beim Rastern korrekt uebernommen (geprueft).
 */
export const HIDDEN_MENU_ITEMS: ReadonlySet<string> = new Set([
  "mode",
  "variant",
  "background-color",
  "ce-evaluate",
  "ce-simplify",
  "ce-solve",
]);

/**
 * Platzhalter im leeren Feld.
 *
 * MathLive rendert `placeholder` als echtes LaTeX und blendet es aus, sobald Inhalt
 * im Feld steht — das Verschwinden beim Tippen ist Standardverhalten, kein eigener Code.
 * Die Liste rotiert, damit man beim Arbeiten nach und nach sieht, was das Feld kann.
 *
 * Zum Anpassen: Eintraege ersetzen. Ein einzelner Eintrag = fester Platzhalter.
 */
export const EMPTY_HINTS: readonly string[] = [
  // Platzhalter fuer den sprachabhaengigen Eintrag, siehe nextEmptyHint().
  "",
  "\\frac{a}{b}",
  "x^{2}",
  "\\sqrt{x}",
  "\\sum_{i=1}^{n}a_i",
  "\\int_a^b f(x)\\,\\mathrm{d}x",
];

let hintCursor = 0;

/**
 * Naechster Platzhalter aus der Rotation.
 * Der erste Eintrag ist Text und kommt deshalb uebersetzt aus der Sprachschicht.
 */
export function nextEmptyHint(t: Translate): string {
  const hint = EMPTY_HINTS[hintCursor % EMPTY_HINTS.length];
  hintCursor++;
  return hint === "" ? t("editor.emptyHint") : hint;
}

/*
 * The quick building blocks themselves — `QuickNotation`, `QUICK_NOTATIONS` and
 * the note on how each entry was checked — stand in `quick-notations.ts` since
 * order 49b, because the palette renders them in a run without `window`.
 */
export { QUICK_NOTATIONS, type QuickNotation } from "./quick-notations";
import { QUICK_NOTATIONS, type QuickNotation } from "./quick-notations";

/**
 * Startwert fuer die Anzahl in der Zeile, bis gemessen ist, wie viele hineinpassen.
 *
 * Eine feste Anzahl reicht nicht: die Vorschauen sind unterschiedlich breit — `a/b`
 * misst 34 px, die pq-Formel ueber 150. Sobald ein breiter Baustein nach vorne
 * wandert, passen keine sechs mehr in eine Zeile. Wie viele es wirklich sind,
 * entscheidet die Messung im Editor.
 */
export const QUICK_VISIBLE = 6;

/**
 * Zuletzt benutzte Bausteine, neueste zuerst. Nur Schluessel, keine Objekte:
 * so bleibt der Speicher gueltig, wenn sich ein `insert` spaeter aendert.
 */
const QUICK_ORDER_KEY = "math-tutor:quick-order";

/**
 * localStorage ist nicht ueberall da (Safari im privaten Modus wirft beim Schreiben,
 * in Tests fehlt es ganz). Ein Komfortmerkmal darf daran nicht scheitern — im
 * Zweifel gilt eben die Reihenfolge aus dem Katalog.
 */
function readOrderKeys(): string[] {
  try {
    const raw = window.localStorage.getItem(QUICK_ORDER_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : null;
    return Array.isArray(parsed) ? parsed.filter((entry): entry is string => typeof entry === "string") : [];
  } catch {
    return [];
  }
}

function writeOrderKeys(keys: readonly string[]): void {
  try {
    window.localStorage.setItem(QUICK_ORDER_KEY, JSON.stringify(keys));
  } catch {
    // Ohne Speicher bleibt die Reihenfolge eben nur fuer diese Sitzung sortiert.
  }
}

/** Katalog in der Reihenfolge „zuletzt benutzt zuerst", Unbenutztes hinten. */
function sortByKeys(keys: readonly string[]): QuickNotation[] {
  const byKey = new Map(QUICK_NOTATIONS.map((item) => [item.labelKey as string, item]));
  const seen = new Set<string>();
  const ordered: QuickNotation[] = [];

  for (const key of keys) {
    const item = byKey.get(key);
    // Unbekannte Schluessel kommen von einer aelteren Fassung des Katalogs.
    if (item && !seen.has(key)) {
      ordered.push(item);
      seen.add(key);
    }
  }
  for (const item of QUICK_NOTATIONS) {
    if (!seen.has(item.labelKey)) ordered.push(item);
  }
  return ordered;
}

/** Aktuelle Anzeigereihenfolge der Bausteine. */
export function quickNotationOrder(): QuickNotation[] {
  return sortByKeys(readOrderKeys());
}

/**
 * Merkt sich einen benutzten Baustein und gibt die neue Reihenfolge zurueck.
 * Er steht danach ganz vorne — auch beim naechsten Oeffnen des Feldes.
 */
export function noteQuickUse(labelKey: StringKey): QuickNotation[] {
  const keys = [labelKey as string, ...readOrderKeys().filter((key) => key !== labelKey)];
  writeOrderKeys(keys);
  return sortByKeys(keys);
}

/*
 * Kein "Text"-Baustein.
 *
 * Er war gemessen kaputt: Klick setzte korrekt `\text{\placeholder{}}`, aber das
 * anschliessend Getippte landete NEBEN dem Textblock statt darin — aus "abc" wurde
 * `abc` statt `\text{abc}`, also kursive Variablen a·b·c im Canvas.
 *
 * Ueber das Kuerzel `text` (siehe CUSTOM_SHORTCUTS) bleibt `\text{}` erreichbar.
 */
