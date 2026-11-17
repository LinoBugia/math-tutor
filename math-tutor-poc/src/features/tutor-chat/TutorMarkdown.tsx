import ReactMarkdown from "react-markdown";
import type { Options } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";
import styles from "./TutorChatSurface.module.css";
import { SHEET_MARKDOWN_ELEMENTS } from "./sheet-markdown";

/**
 * Markdown-Rendering fuer Tutor-Inhalte: GFM plus kanonisches LaTeX
 * (`$...$` inline, `$$...$$` als Block).
 *
 * Sicherheitsgrenze: bewusst **kein** `rehype-raw`. Rohes HTML im Markdown wird
 * dadurch nicht ausgefuehrt, sondern als Text gezeigt (order 55 measured it:
 * `<b>x</b>` arrives as `&lt;b&gt;x&lt;/b&gt;`; "verworfen" stood here before and
 * was not what happens). Ebenso keine eigenen
 * `dangerouslySetInnerHTML`-Pfade — die einzige HTML-Erzeugung ist KaTeX' eigener
 * Renderer fuer erkannte Formeln.
 *
 * ## Two variants since order 55 — and still one renderer for untrusted text
 *
 * Every call site of this component is named in a whitelist
 * (`tests/oracle-upload.test.ts`, condition B-3 of review 32b). Order 55 adds
 * exactly one: the view of the chosen subexercise (`TaskView.tsx`), whose text
 * comes from a model that read a photo or from typed Markdown. It renders here
 * and **never** through `CatalogMarkdown`, which is reserved for our own master
 * data and has no text parameter on purpose (`catalog-markdown.ts`).
 *
 * That call site asks for `variant="sheet"`, and the sheet variant is narrower
 * than the chat's (order 55: "Kein rohes HTML, keine Links, keine Bilder"):
 *
 *   * an **allowlist** of elements, `SHEET_MARKDOWN_ELEMENTS` — text structure
 *     and exactly what KaTeX draws, as HTML and as MathML (`sheet-markdown.ts`);
 *   * everything else is unwrapped to its text: a link becomes its words, an
 *     image disappears, a task-list checkbox is gone;
 *   * raw HTML stays what it is in both variants — visible text, never markup.
 *     It is **not** dropped: in a maths text `a<b and c>d` is a tag to a Markdown
 *     parser, and dropping it would silently cut the task.
 *
 * `tests/task-view.test.ts` renders the real component: links, images and raw
 * HTML in a sheet text reach the DOM as text or not at all, and for every
 * formula of the symbol catalog the sheet variant draws exactly what the chat
 * variant draws — so the allowlist loses no piece of KaTeX.
 */

const remarkPlugins: Options["remarkPlugins"] = [remarkGfm, remarkMath];

const rehypePlugins: Options["rehypePlugins"] = [
  [
    rehypeKatex,
    {
      // Eine kaputte Formel darf den Chat nie leer laufen lassen: KaTeX rendert
      // den Fehler dann sichtbar inline statt zu werfen.
      throwOnError: false,
      strict: false,
      output: "htmlAndMathml",
      errorColor: "#b42318",
    },
  ],
];

export type TutorMarkdownProps = {
  content: string;
  className?: string;
  /**
   * `chat` (default) for the tutor's messages; `sheet` for the text of a
   * subexercise — no links, no images, an allowlist of elements (order 55).
   */
  variant?: "chat" | "sheet";
};

export function TutorMarkdown({ content, className, variant = "chat" }: TutorMarkdownProps) {
  const sheet = variant === "sheet";
  return (
    <div
      className={className ? `${styles.markdown} ${className}` : styles.markdown}
      data-markdown={variant}
    >
      <ReactMarkdown
        remarkPlugins={remarkPlugins}
        rehypePlugins={rehypePlugins}
        allowedElements={sheet ? SHEET_MARKDOWN_ELEMENTS : undefined}
        unwrapDisallowed={sheet}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
