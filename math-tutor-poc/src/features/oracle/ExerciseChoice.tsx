/**
 * The choice of a sheet — three ways, one result (order 55 §3).
 *
 *   * **Existing sheets** — `GET /api/exercise-list`, as since order 37. A
 *     curated sheet stands there like any other, **without a mark**: marking it
 *     would tell the browser that a solution exists (order 37 §2.1). The list
 *     carries four fields and the client takes over exactly those
 *     (`exerciseList.ts`), so there is nothing a mark could be made from.
 *   * **A file** — the upload as before: module A, one paid vision run. The
 *     note about the cost is always visible next to it.
 *   * **Markdown** — a text field and a `.md` file field, `## <label>` per
 *     part. No model reads it; it costs nothing.
 *
 * After each of the three the state is the same — sheet loaded, parts to
 * choose from — because all three end in the same function
 * (`uploadSession.ts`, `zeige()`), and this card renders that one state.
 *
 * ## What is untrusted here
 *
 * `label`, `subexerciseMd` and `ambiguity` come from a model that read a photo,
 * or from typed Markdown. In this list they stand as **plain text**, as they
 * did in the upload bar before: React escapes them. The rendered view of the
 * chosen part is `TaskView.tsx`, and that is the one named place where the text
 * goes through a Markdown renderer.
 *
 * ## Nothing here is said about a solution
 *
 * Not a state word, not a hint, not a progress — the browser knows nothing about
 * one (point 9 of the nine limits in `CLIENT-REVIEW-23.md` §8.1).
 */
import { useEffect, useState, type ChangeEvent } from "react";
import { useT } from "../../lib/LanguageProvider";
import type { ExerciseListState } from "./exerciseList";
import { fehlerSchluessel } from "./fehlertext";
import type { OracleUploadState } from "./uploadSession";
import styles from "./FlowOverlay.module.css";

export type ExerciseChoiceProps = {
  upload: OracleUploadState;
  list: ExerciseListState;
  onLoadList: () => void;
  onOpen: (exerciseId: string) => void;
  onUpload: (file: File) => void;
  onMarkdown: (text: string, filename?: string) => void;
  onSelect: (subexerciseId: string) => void;
};

/**
 * The moment a sheet was laid down, in the browser's own notation.
 *
 * If it cannot be read, the host's value stands there — raw rather than made up.
 */
function zeitpunkt(iso: string): string {
  const datum = new Date(iso);
  return Number.isNaN(datum.getTime())
    ? iso
    : datum.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

type Way = "existing" | "file" | "markdown";

const ALL_CLOSED: Readonly<Record<Way, boolean>> = { existing: false, file: false, markdown: false };

export function ExerciseChoice({
  upload,
  list,
  onLoadList,
  onOpen,
  onUpload,
  onMarkdown,
  onSelect,
}: ExerciseChoiceProps) {
  const t = useT();
  const busy = upload.phase === "uploading" || upload.phase === "opening" || upload.phase === "creating";
  const [markdown, setMarkdown] = useState("");
  const [markdownFile, setMarkdownFile] = useState<string | undefined>(undefined);

  /*
   * Which of the three ways is unfolded. Once a part is chosen they fold up:
   * the card then shows the sheet and its parts and stays small, so that the
   * canvas beside it — where Print to Canvas puts the task — is not covered by
   * a list nobody is reading any more. Measured in the browser run of order 55:
   * unfolded, the card hid the printed task.
   */
  const [open, setOpen] = useState<Record<Way, boolean>>({ ...ALL_CLOSED });
  const chosen = upload.selectedSubexerciseId;
  useEffect(() => {
    if (chosen !== "") setOpen({ ...ALL_CLOSED });
  }, [chosen]);
  const toggled = (way: Way) => (event: { currentTarget: { open: boolean } }) => {
    const isOpen = event.currentTarget.open;
    setOpen((current) => (current[way] === isOpen ? current : { ...current, [way]: isOpen }));
    if (way === "existing" && isOpen && list.phase === "idle") onLoadList();
  };

  const chooseFile = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    // Emptied at once, so that the same file can be chosen again after a failure.
    event.target.value = "";
    if (file) onUpload(file);
  };

  const chooseMarkdownFile = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    void file.text().then((text) => {
      setMarkdown(text);
      setMarkdownFile(file.name);
    });
  };

  return (
    <section
      className={`${styles.card} ${styles.choice}`}
      data-flow="choice"
      aria-label={t("oracle.exercise.title")}
    >
      {upload.subexercises.length > 0 ? (
        <div className={styles.sheet} data-sheet={upload.exerciseId}>
          <p className={styles.title}>{t("oracle.choice.sheet", { name: upload.sourceFile })}</p>
          <p className={styles.hint}>{t("oracle.subexercises.hint")}</p>
          <ul className={styles.choices}>
            {upload.subexercises.map((teil) => (
              <li key={teil.subexerciseId}>
                <button
                  type="button"
                  className={styles.item}
                  data-action="subexercise-select"
                  data-id={teil.subexerciseId}
                  aria-pressed={teil.subexerciseId === upload.selectedSubexerciseId}
                  disabled={busy}
                  onClick={() => onSelect(teil.subexerciseId)}
                >
                  <span className={styles.label}>{teil.label}</span>
                  <span className={styles.text}>{teil.subexerciseMd}</span>
                  {/*
                    An ambiguity on the sheet belongs to the learner: it explains
                    why a part may get stuck, and it is a statement about the
                    TASK, not about a solution.
                  */}
                  {teil.ambiguity ? <span className={styles.ambiguity}>{teil.ambiguity}</span> : null}
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <details className={styles.way} data-way="existing" open={open.existing} onToggle={toggled("existing")}>
        <summary>{t("oracle.choice.previous")}</summary>
        <div className={styles.wayBody}>
          <div className={styles.row}>
            <button
              type="button"
              className={`${styles.button} ${styles.secondary}`}
              data-action="list-load"
              disabled={busy || list.phase === "loading"}
              onClick={onLoadList}
            >
              {list.phase === "idle" ? t("oracle.previous") : t("oracle.choice.reload")}
            </button>
          </div>
          {list.phase === "loading" ? <p className={styles.hint}>{t("oracle.previous.loading")}</p> : null}
          {list.phase === "ready" && list.entries.length === 0 ? (
            <p className={styles.hint}>{t("oracle.previous.empty")}</p>
          ) : null}
          {list.phase === "ready" && list.entries.length > 0 ? (
            <ul className={styles.choices}>
              {list.entries.map((eintrag) => (
                <li key={eintrag.exerciseId}>
                  <button
                    type="button"
                    className={styles.item}
                    data-action="sheet-open"
                    data-id={eintrag.exerciseId}
                    disabled={busy}
                    onClick={() => onOpen(eintrag.exerciseId)}
                  >
                    <span className={styles.label}>{eintrag.sourceFile}</span>
                    <span className={styles.text}>
                      {zeitpunkt(eintrag.createdAt)} ·{" "}
                      {t("oracle.previous.parts", { count: eintrag.subexerciseCount })}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
          {list.phase === "failed" ? (
            <p className={styles.error} role="alert">
              {t(list.error?.code === null ? "oracle.error.network" : "oracle.previous.failed")}
            </p>
          ) : null}
        </div>
      </details>

      <details className={styles.way} data-way="file" open={open.file} onToggle={toggled("file")}>
        <summary>{t("oracle.choice.file")}</summary>
        <div className={styles.wayBody}>
          <div className={styles.row}>
            {/*
              No `accept` on the field: which types are allowed, the host decides
              before the paid run. A list here would be a copy that drifts.
            */}
            <input
              id="oracle-upload-input"
              className={styles.fileInput}
              type="file"
              data-action="file-upload"
              disabled={busy}
              onChange={chooseFile}
            />
            <label
              className={styles.button}
              htmlFor="oracle-upload-input"
              aria-disabled={busy}
              title={t("oracle.upload.title")}
            >
              {upload.phase === "uploading" ? t("oracle.uploading") : t("oracle.upload")}
            </label>
          </div>
          <p className={styles.hint}>{t("oracle.upload.hint")}</p>
          <p className={styles.cost}>{t("oracle.upload.cost")}</p>
        </div>
      </details>

      <details className={styles.way} data-way="markdown" open={open.markdown} onToggle={toggled("markdown")}>
        <summary>{t("oracle.choice.markdown")}</summary>
        <div className={styles.wayBody}>
          <textarea
            className={styles.textarea}
            aria-label={t("oracle.markdown.label")}
            placeholder={t("oracle.markdown.placeholder")}
            value={markdown}
            disabled={busy}
            onChange={(event) => {
              setMarkdown(event.target.value);
            }}
          />
          <div className={styles.row}>
            <input
              id="oracle-markdown-file"
              className={styles.fileInput}
              type="file"
              accept=".md,text/markdown,text/plain"
              disabled={busy}
              onChange={chooseMarkdownFile}
            />
            <label
              className={`${styles.button} ${styles.secondary}`}
              htmlFor="oracle-markdown-file"
              aria-disabled={busy}
            >
              {t("oracle.markdown.file")}
            </label>
            <button
              type="button"
              className={styles.button}
              data-action="markdown-submit"
              disabled={busy || markdown.trim().length === 0}
              onClick={() => onMarkdown(markdown, markdownFile)}
            >
              {upload.phase === "creating" ? t("oracle.creating") : t("oracle.markdown.submit")}
            </button>
          </div>
          {markdownFile ? (
            <p className={styles.hint}>{t("oracle.markdown.fileLoaded", { name: markdownFile })}</p>
          ) : null}
          <p className={styles.hint}>{t("oracle.markdown.format")}</p>
          <p className={styles.hint}>{t("oracle.markdown.free")}</p>
        </div>
      </details>

      {upload.phase === "opening" ? <p className={styles.hint}>{t("oracle.opening")}</p> : null}

      {upload.phase === "failed" ? (
        <p className={styles.error} role="alert">
          {t(fehlerSchluessel(upload.error))}
        </p>
      ) : null}
    </section>
  );
}
