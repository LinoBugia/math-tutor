/**
 * Audio tags of the voice model are not text for the learner — order 56a.
 *
 * A voice reply of the agent carries stage directions for its speech model:
 * `[happy]`, `[slow]`, `[laughs]`, `[whispers]`. The SDK hands the reply over as
 * the model wrote it ("You typically use [slow] x.", browser run of 2026-10-04,
 * report 56 §9.2). They are taken out here, and this function is called at
 * **one** place — where a message of the platform enters the client
 * (`readIncomingMessage()` in `contract.ts`). Everything behind that place — the
 * chat, the agent demo, `chat_history`, the text for `POST /api/tutor/tts` —
 * reads the transcript and so never sees a tag.
 *
 * ## The rule is narrow, on purpose
 *
 * > Entfernt wird ein Tag aus eckigen Klammern mit einem oder wenigen Wörtern
 * > aus Buchstaben, Bindestrich und Leerzeichen, ohne Ziffern und ohne Zeichen
 * > der Mathematik. **Nicht** entfernt werden mathematische Klammern wie
 * > `[a,b]`, `[0,1)`, `[x]`, `\left[`, Inhalte in `$…$` und Markdown-Links.
 * >
 * > — order 56a §1, quoted, not translated
 *
 * A tag left standing is a blemish; a bracket of the tutor's mathematics taken
 * away changes what the tutor said. Wherever the two cannot be told apart by
 * their shape, the bracket stays. A tag is, exactly:
 *
 * ```text
 * [word]   [word word]   …   up to MAX_WORDS words, one blank between them
 *
 * word        two or more letters a–z, lower case; a hyphen only between two
 *             such runs (`rapid-fire`)
 * first word  begins with at least MIN_FIRST_LETTERS letters
 * before it   no letter, no digit, no backslash   (f[x], \left[, \sqrt[n], \[)
 * after it    no "("                              ([text](url), ![alt](src))
 * ```
 *
 * What that leaves alone, each for its reason:
 *
 *   * `[x]`, `[a b]`, `[case a]`, `[sinh x]` — a single letter is a variable or
 *     a label, never a word;
 *   * `[a,b]`, `[0,1)`, `[2x+1]`, `[a-b]`, `[G:H]` — a digit, a comma, an
 *     operator; the hyphen between single letters is a minus;
 *   * `[AB]`, `[ABC]`, `[Hint]` — capitals: a segment, an area, a label;
 *   * `[kg]`, `[cm]`, `[sin]`, `[max]`, `[mol]`, `[rad]` — units and function
 *     names are shorter than a tag's first word. **The price:** a three-letter
 *     tag (`[sad]`, `[woo]`) stays visible. None was seen so far; order 56a's
 *     stop rule is about exactly this overlap, and the report names it.
 *
 * And nothing inside these spans is looked at, tag-shaped or not:
 *
 *   * math as the chat's renderer reads it (`remark-math`): `$…$`, `$$…$$` — an
 *     opening run of `$`, a closing run of the same length, no blank line in
 *     between; a `$` without a partner is a dollar sign and protects nothing;
 *   * LaTeX's own delimiters `\(…\)` and `\[…\]`;
 *   * code: `` `…` `` and fenced blocks.
 *
 * What the rule cannot know: a bracketed lower-case word the tutor **means** as
 * text ("fill in [blank]", "[length]/[time]") has the shape of a tag and goes.
 * No rule of shape can tell them apart; the report says so.
 *
 * Without a regex lookbehind (Safari before 16.4 does not parse one): the
 * character before a bracket is read by hand.
 */

/** "One or a few words": the longest tag, in words. */
const MAX_WORDS = 4;

/**
 * The first word of a tag begins with at least this many letters. Bracketed
 * letters shorter than that are mathematics (`[x]`, `[kg]`, `[sin]`, `[max]`).
 */
const MIN_FIRST_LETTERS = 4;

const WORD = "[a-z]{2,}(?:-[a-z]{2,})*";
const FIRST_WORD = `[a-z]{${MIN_FIRST_LETTERS},}(?:-[a-z]{2,})*`;

/** A tag, tried at one position (`sticky`). */
const TAG = new RegExp(`\\[${FIRST_WORD}(?: ${WORD}){0,${MAX_WORDS - 1}}\\]`, "y");

/** A bracket right after one of these belongs to what stands before it. */
const ATTACHED = /[\p{L}\p{N}\\]/u;

/** A blank line ends a paragraph, and with it any inline span. */
const BLANK_LINE = /\n[ \t]*\r?\n/;

const isBlank = (char: string | undefined): boolean => char === " " || char === "\t";

/**
 * The end of the protected span that begins at `index`, or `-1` when none
 * begins there. Mathematics and code — what is inside is never a tag.
 */
function protectedSpanEnd(text: string, index: number): number {
  const char = text[index];

  if (char === "`") {
    let run = 1;
    while (text[index + run] === "`") run += 1;
    const fence = "`".repeat(run);
    const close = text.indexOf(fence, index + run);
    // A fenced block that is never closed runs to the end, as the renderer reads it.
    if (close < 0) return run >= 3 ? text.length : -1;
    if (run < 3 && BLANK_LINE.test(text.slice(index, close))) return -1;
    return close + run;
  }

  if (char === "$") {
    // `\$` is a dollar sign, not an opening.
    if (text[index - 1] === "\\") return -1;
    let run = 1;
    while (text[index + run] === "$") run += 1;
    // The closing run has exactly the length of the opening one (micromark-extension-math).
    let from = index + run;
    for (;;) {
      const close = text.indexOf("$", from);
      if (close < 0) return -1;
      let closing = 1;
      while (text[close + closing] === "$") closing += 1;
      if (closing === run) {
        return run === 1 && BLANK_LINE.test(text.slice(index, close)) ? -1 : close + closing;
      }
      from = close + closing;
    }
  }

  if (char === "\\" && (text[index + 1] === "(" || text[index + 1] === "[")) {
    const close = text.indexOf(text[index + 1] === "(" ? "\\)" : "\\]", index + 2);
    return close < 0 ? -1 : close + 2;
  }

  return -1;
}

/** The end of the tag that begins at `index`, or `-1`. */
function tagEnd(text: string, index: number): number {
  if (text[index] !== "[") return -1;
  const before = text[index - 1];
  if (before !== undefined && ATTACHED.test(before)) return -1;
  TAG.lastIndex = index;
  const match = TAG.exec(text);
  if (match === null) return -1;
  const end = index + match[0].length;
  // `[text](url)` is a link, `![alt](src)` an image.
  return text[end] === "(" ? -1 : end;
}

/**
 * One pass: every tag outside the protected spans goes, with the one blank that
 * held it apart. No other character of the text is changed.
 */
function stripOnce(text: string): string {
  let out = "";
  let index = 0;
  while (index < text.length) {
    const spanEnd = protectedSpanEnd(text, index);
    if (spanEnd > index) {
      out += text.slice(index, spanEnd);
      index = spanEnd;
      continue;
    }

    const end = tagEnd(text, index);
    if (end < 0) {
      out += text[index];
      index += 1;
      continue;
    }

    // The tag is dropped. What is left of the blanks around it: one, where
    // there were two; none at the start or end of a line and before a closing mark.
    index = end;
    const lineStart = out.length === 0 || out.endsWith("\n");
    const next = text[index];
    const lineEnd = next === undefined || next === "\n" || next === "\r";
    if (lineStart) {
      while (isBlank(text[index])) index += 1;
      // A tag alone on its line takes the line with it.
      if (text[index] === "\r" && text[index + 1] === "\n") index += 2;
      else if (text[index] === "\n") index += 1;
      else if (index >= text.length) out = out.replace(/\r?\n$/, "");
    } else if (lineEnd) {
      out = out.replace(/[ \t]+$/, "");
    } else if (isBlank(out[out.length - 1])) {
      if (isBlank(next)) while (isBlank(text[index])) index += 1;
      else if (/[.,;:!?)]/.test(next)) out = out.replace(/[ \t]+$/, "");
    }
  }
  return out;
}

/**
 * The tutor's text without the audio tags of its voice model.
 *
 * Repeated until nothing changes: taking a tag out can bring a bracket and a
 * word together that form a tag only now. Each pass makes the text shorter, so
 * this ends; the result holds no tag outside the protected spans, and stripping
 * it again changes nothing.
 */
export function stripAudioTags(text: string): string {
  let current = text;
  for (;;) {
    const next = stripOnce(current);
    if (next === current) return current;
    current = next;
  }
}
