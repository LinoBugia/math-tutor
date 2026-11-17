/**
 * The elements the text of a sheet may render to — order 55.
 *
 * Its own module and not an export of `TutorMarkdown.tsx`: a component file
 * that also exports a constant breaks fast refresh (oxlint,
 * `react/only-export-components`), and the Node test run reads the list
 * without loading the component.
 *
 * Text structure as in the catalog renderer, plus KaTeX's output in both of its
 * forms: `span`/`svg`/`path`/`line` for the drawn formula, the MathML elements
 * for assistive technology (`output: "htmlAndMathml"`, as in the chat).
 * Deliberately absent: `a`, `img`, `input`, `iframe`, `video`, `audio`,
 * `script`, `style`, `form`, `button`, `section`.
 */
export const SHEET_MARKDOWN_ELEMENTS: readonly string[] = [
  "p",
  "h1",
  "h2",
  "h3",
  "h4",
  "h5",
  "h6",
  "ul",
  "ol",
  "li",
  "strong",
  "em",
  "del",
  "code",
  "pre",
  "blockquote",
  "hr",
  "br",
  "sup",
  "sub",
  "table",
  "thead",
  "tbody",
  "tr",
  "th",
  "td",
  "span",
  "svg",
  "path",
  "line",
  "math",
  "semantics",
  "annotation",
  "mrow",
  "mi",
  "mn",
  "mo",
  "ms",
  "mtext",
  "mspace",
  "msup",
  "msub",
  "msubsup",
  "mfrac",
  "msqrt",
  "mroot",
  "mover",
  "munder",
  "munderover",
  "mtable",
  "mtr",
  "mtd",
  "mlabeledtr",
  "mstyle",
  "mpadded",
  "mphantom",
  "menclose",
  "mglyph",
];
