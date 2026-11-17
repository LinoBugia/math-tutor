/**
 * The view of the chosen subexercise, at the top — order 55 §4.
 *
 * A collapsible card with the part's label, its text **rendered**, and the
 * button *Print to Canvas*.
 *
 * ## This card is a trust boundary
 *
 * `subexerciseMd` comes from a model that read a photo, or from typed Markdown.
 * Neither is trustworthy. It is rendered here by `TutorMarkdown` in its `sheet`
 * variant — no raw HTML, no links, no images, an allowlist of elements — and by
 * nothing else:
 *
 *   * **not by `CatalogMarkdown`.** That renderer belongs to our own master data
 *     and has no text parameter on purpose (`catalog-markdown.ts`,
 *     `tests/symbol-explanation.test.ts`). It stays that way.
 *   * **this is the one new call site of `TutorMarkdown`**, named in its
 *     whitelist in `tests/oracle-upload.test.ts` by file and by expression. A
 *     second, unnamed one turns that whitelist red.
 *
 * ## What *Print to Canvas* does, and what this card does not know
 *
 * The button hands the text to the canvas (`printToCanvas.ts`, through `App`).
 * This card knows no canvas and no Excalidraw: it gets a function and shows how
 * many formulas were drawn and how many had to stand as marked text. It says
 * nothing about a solution — the browser has none.
 */
import { useState } from "react";
import { useT } from "../../lib/LanguageProvider";
import { TutorMarkdown } from "../tutor-chat/TutorMarkdown";
import type { SubexerciseView } from "./contract";
import styles from "./FlowOverlay.module.css";

/** What a print reports back: counts, nothing else. */
export type PrintCount = { formulas: number; broken: number };

type PrintPhase =
  | { phase: "idle" }
  | { phase: "printing" }
  | { phase: "done"; count: PrintCount }
  | { phase: "failed" };

/**
 * `FlowOverlay` mounts this card with the part's id as its `key`: another part
 * is another card, and the last print's report does not carry over to it.
 */
export type TaskViewProps = {
  subexercise: SubexerciseView;
  /** Put the text on the canvas. Resolves with what was drawn. */
  onPrint: (subexerciseMd: string) => Promise<PrintCount>;
};

export function TaskView({ subexercise, onPrint }: TaskViewProps) {
  const t = useT();
  const [open, setOpen] = useState(true);
  const [print, setPrint] = useState<PrintPhase>({ phase: "idle" });

  const printing = print.phase === "printing";

  return (
    <section
      className={`${styles.card} ${styles.task}`}
      data-flow="task"
      data-subexercise={subexercise.subexerciseId}
      aria-label={t("oracle.task.title", { label: subexercise.label })}
    >
      <div className={styles.taskHead}>
        <button
          type="button"
          className={styles.taskToggle}
          aria-expanded={open}
          title={open ? t("oracle.task.hide") : t("oracle.task.show")}
          onClick={() => setOpen((value) => !value)}
        >
          <span className={styles.chevron} aria-hidden="true">
            ▾
          </span>
          {t("oracle.task.title", { label: subexercise.label })}
        </button>
        <button
          type="button"
          className={styles.button}
          data-action="print"
          disabled={printing}
          title={t("oracle.task.print.title")}
          onClick={() => {
            // One print at a time: rasterizing a formula takes a second or two,
            // and a second click in that window would print the task twice.
            if (printing) return;
            setPrint({ phase: "printing" });
            onPrint(subexercise.subexerciseMd).then(
              (count) => setPrint({ phase: "done", count }),
              () => setPrint({ phase: "failed" }),
            );
          }}
        >
          {printing ? t("oracle.task.printing") : t("oracle.task.print")}
        </button>
      </div>

      {open ? (
        <div className={styles.taskBody}>
          <TutorMarkdown content={subexercise.subexerciseMd} variant="sheet" />
        </div>
      ) : null}

      {/*
        The report line is always there, empty until a print reports. The card
        must not grow when it does: Print to Canvas measures this card before it
        places the task, and a line added afterwards covered the task's first
        row in the browser run of order 55.
      */}
      <p
        className={print.phase === "failed" ? `${styles.report} ${styles.error}` : `${styles.report} ${styles.hint}`}
        role="status"
        data-print={print.phase}
      >
        {print.phase === "done"
          ? print.count.broken > 0
            ? t("oracle.task.printedBroken", { broken: print.count.broken })
            : t("oracle.task.printed", { formulas: print.count.formulas })
          : print.phase === "failed"
            ? t("oracle.task.printFailed")
            : ""}
      </p>
    </section>
  );
}
