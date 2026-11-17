/**
 * Kanonische Mathe-Notation — Umsetzung von `math-formulas-reference-list.md` (v1.1).
 *
 * Die Reference List ist die Single Source of Truth. Was dort steht, gilt hier:
 *   §0.1  LaTeX ist die Nutzlast — nicht Unicode, nicht AsciiMath, nicht Typst.
 *   §0.2  Delimiter sind `$…$` (inline) und `$$…$$` (Block). Keine eigenen erfinden.
 *   §0.4  Rechnen passiert ausserhalb des Canvas; hier wird nur LaTeX gehalten.
 *   §0.5  Die Quelle bleibt verlustfrei am Element haengen, auch wenn gerastert wird.
 *   §1    Renderziel ist KaTeX.
 *
 * Dieses Modul ist die EINZIGE Stelle, die MathLive-Ausgabe in Vertragsform uebersetzt.
 * Alles, was ein Tutor-Agent spaeter zu sehen bekommt, geht hier durch — deshalb liegt
 * es getrennt von `math-vocabulary.ts`, das nur die Tipphilfe fuer den Menschen ist.
 */

/** Vertragskennung, wandert in jedes customData. Bei einer neuen Version der Reference List mitziehen. */
export const NOTATION_CONTRACT = "math-formulas-reference-list@v1.1";

const INLINE_DELIMITER = "$";
const BLOCK_DELIMITER = "$$";

/**
 * MathLive-Ausgabeformat, aus dem die kanonische Form entsteht.
 *
 * Gemessen an MathLive 0.110: `latex-expanded` loest MathLives Eigenmakros in genau
 * die Schreibweise auf, die die Reference List §2 vorgibt:
 *   \exponentialE -> \mathrm{e}   \imaginaryI -> \mathrm{i}   \differentialD -> \mathrm{d}
 * Diese drei Makros sind weder KaTeX-Befehle noch Teil des Vertrags. Ungefiltert —
 * also aus dem naheliegenden `getValue("latex")` — wuerden sie beim Empfaenger als
 * unbekannter Befehl auflaufen. Und sie sind leicht zu treffen: `ee` und `ii` sind
 * MathLive-Standardkuerzel.
 */
const SOURCE_FORMAT = "latex-expanded";

/** Rohformat fuer den Editor-Roundtrip: enthaelt noch \placeholder{} und Makros. */
const RAW_FORMAT = "latex";

export const MATHLIVE_FORMATS = {
  source: SOURCE_FORMAT,
  raw: RAW_FORMAT,
} as const;

// --- LaTeX in Vertragsform bringen ---------------------------------------------

const PLACEHOLDER_COMMAND = "\\placeholder";

/**
 * Liest eine `{…}`-Gruppe ab `open` und gibt Inhalt plus Endindex zurueck.
 * Zaehlt Klammertiefe und ueberspringt escapte Klammern (`\{`, `\}`) sowie `\\`.
 */
function readGroup(source: string, open: number): { inner: string; end: number } {
  let depth = 0;
  for (let index = open; index < source.length; index++) {
    const char = source[index];
    if (char === "\\") {
      index++; // naechstes Zeichen ist escaped und zaehlt nicht als Klammer
      continue;
    }
    if (char === "{") depth++;
    else if (char === "}") {
      depth--;
      if (depth === 0) return { inner: source.slice(open + 1, index), end: index + 1 };
    }
  }
  // Unbalanciert — Rest als Inhalt nehmen, statt den String zu verlieren.
  return { inner: source.slice(open + 1), end: source.length };
}

/**
 * Entfernt `\placeholder{…}` und behaelt den Koerper.
 *
 * Noetig, weil eine halbfertige Formel sonst `\placeholder{}` in die Nutzlast traegt:
 * `getValue("latex")` liefert fuer einen leeren Bruch-Nenner `\frac{a}{\placeholder{}}`
 * (gemessen). `\placeholder` ist ein MathLive-Editorbegriff, kein KaTeX-Befehl — beim
 * Empfaenger waere die Formel damit unrenderbar.
 *
 * MathLive hat dafuer zwar das Format `latex-without-placeholders`, aber das expandiert
 * die Makros oben *nicht*. Beides zusammen gibt die API nicht her, also erledigt der
 * Scanner hier den zweiten Schritt.
 */
export function stripPlaceholders(latex: string): string {
  let out = "";
  let index = 0;

  while (index < latex.length) {
    const at = latex.indexOf(PLACEHOLDER_COMMAND, index);
    if (at === -1) {
      out += latex.slice(index);
      break;
    }

    // `\placeholderfoo` waere ein anderer Befehl — nur exakte Treffer anfassen.
    const following = latex[at + PLACEHOLDER_COMMAND.length];
    if (following !== undefined && /[a-zA-Z]/.test(following)) {
      out += latex.slice(index, at + PLACEHOLDER_COMMAND.length);
      index = at + PLACEHOLDER_COMMAND.length;
      continue;
    }

    out += latex.slice(index, at);
    let cursor = at + PLACEHOLDER_COMMAND.length;

    // Optionales `[label]` ueberspringen.
    if (latex[cursor] === "[") {
      const close = latex.indexOf("]", cursor);
      if (close !== -1) cursor = close + 1;
    }

    if (latex[cursor] === "{") {
      const group = readGroup(latex, cursor);
      out += stripPlaceholders(group.inner); // Koerper kann selbst Platzhalter enthalten
      index = group.end;
    } else {
      index = cursor;
    }
  }

  return out;
}

/**
 * Vereinheitlicht Synonyme auf die Schreibweise der Reference List.
 *
 * `\ne` und `\neq` rendern identisch, §2 fuehrt aber `\neq`. MathLives Kuerzel `!=`
 * liefert `\ne` (gemessen). Ohne Vereinheitlichung stehen fuer dieselbe Aussage zwei
 * verschiedene Strings im Bestand — fuer einen Agenten, der Formeln vergleicht oder
 * gruppiert, ist das ein Unterschied.
 *
 * Die Wortgrenze ist Pflicht: `\neg`, `\nexists` und `\neq` beginnen genauso.
 */
function unifyAliases(latex: string): string {
  return latex.replace(/\\ne(?![a-zA-Z])/g, "\\neq");
}

/** MathLive-Ausgabe -> kanonisches LaTeX nach Reference List. */
export function canonicalizeLatex(expandedLatex: string): string {
  return unifyAliases(stripPlaceholders(expandedLatex)).trim();
}

/** §1: Inline-Mathe im Fliesstext. */
export function toInlineMath(latex: string): string {
  return `${INLINE_DELIMITER}${latex}${INLINE_DELIMITER}`;
}

/** §1: Block-Mathe steht auf einer eigenen Zeile. */
export function toBlockMath(latex: string): string {
  return `${BLOCK_DELIMITER}\n${latex}\n${BLOCK_DELIMITER}`;
}

// --- Nutzlast am Canvas-Element ------------------------------------------------

/**
 * Was am Excalidraw-Element haengt (`customData`).
 *
 * `latex` ist die Vertragsform, `source` nur die Editor-Rohform — und nur dann
 * gespeichert, wenn sie wirklich abweicht (Platzhalter, unaufgeloeste Makros).
 */
export type MathPayload = {
  contract: string;
  latex: string;
  source?: string;
};

export function buildMathPayload(input: {
  expandedLatex: string;
  rawLatex: string;
}): MathPayload {
  const latex = canonicalizeLatex(input.expandedLatex);
  const raw = input.rawLatex.trim();

  return {
    contract: NOTATION_CONTRACT,
    latex,
    ...(raw && raw !== latex ? { source: raw } : {}),
  };
}

/** Liest die Nutzlast aus einem customData zurueck. Null, wenn das Element keine Formel ist. */
export function readMathPayload(customData: unknown): MathPayload | null {
  const data = customData as Partial<MathPayload> | null | undefined;
  if (!data || typeof data.latex !== "string" || data.latex.trim().length === 0) return null;

  return {
    contract: typeof data.contract === "string" ? data.contract : NOTATION_CONTRACT,
    latex: data.latex,
    ...(typeof data.source === "string" ? { source: data.source } : {}),
  };
}

/**
 * Womit der Editor beim Bearbeiten befuellt wird.
 * Die Rohform gewinnt, damit gesetzte Platzhalter beim Weiterarbeiten erhalten bleiben.
 */
export function editableLatex(payload: MathPayload): string {
  return payload.source ?? payload.latex;
}

// --- Uebergabe an den Tutor-Agenten --------------------------------------------

/**
 * Genau das, was ein Agent ueber eine Formel erfaehrt — nicht mehr, nicht weniger.
 *
 * Nur Text, kein Bild: das Rasterbild bleibt auf dem Rechner, ueber die Leitung geht
 * ausschliesslich diese Repraesentation.
 */
export type AgentView = {
  contract: string;
  inline: string;
  block: string;
};

export function toAgentView(payload: MathPayload): AgentView {
  return {
    contract: payload.contract,
    inline: toInlineMath(payload.latex),
    block: toBlockMath(payload.latex),
  };
}
