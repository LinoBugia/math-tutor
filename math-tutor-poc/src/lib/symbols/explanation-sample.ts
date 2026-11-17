/**
 * A long explanation, built from a short one — assignment 40, §3.
 *
 * Today every catalog explanation is one sentence; Lino will deliver long
 * Markdown texts later, and the panel that shows them must carry that length
 * *now*. Two things need a long text before the data exist: the test that
 * proves the panel does not break (`tests/symbol-explanation.test.ts`), and
 * the developer switch `?symbolexplanation=sample` that lets Lino look at the
 * layout in the browser before any text is written.
 *
 * **This module writes no prose of its own.** It only adds *structure* around
 * the text it is given — headings, a list, a numbered list, a quotation, a
 * display formula built from the symbol's own LaTeX — and repeats the catalog
 * sentence. Nothing here can end up in a prompt, in a dynamic variable or in a
 * response body: the only reader is the explanation panel, and only in the
 * development build or in the test run.
 */

/**
 * Wraps `text` into a Markdown document of several hundred words.
 *
 * `latex` becomes the display formula of the "Example" section; an empty
 * string leaves the section with text only.
 */
export function longExplanationSample(text: string, latex: string): string {
  const example = latex.length > 0 ? ["$$", latex, "$$"] : [text];
  return [
    "## Meaning",
    text,
    "",
    "## In detail",
    `- ${text}`,
    `- ${text}`,
    `- ${text}`,
    "",
    "## Example",
    ...example,
    "",
    text,
    "",
    "## Step by step",
    `1. ${text}`,
    `2. ${text}`,
    `3. ${text}`,
    "",
    "## Common mistakes",
    `> ${text}`,
    "",
    "## More",
    ...Array.from({ length: 6 }, () => `${text}\n`),
  ].join("\n");
}
