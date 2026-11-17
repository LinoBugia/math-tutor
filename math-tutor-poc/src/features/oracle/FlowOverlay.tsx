/**
 * The client flow over the canvas — order 55, "Der Ablauf".
 *
 * ```text
 * always                           Connect to TIHS            (bottom left)
 * once the host answered           the choice of a sheet      (above it)
 * once a subexercise is chosen     the view of the part       (at the top)
 * ```
 *
 * Which of them is on the page is decided by `openSteps()` in
 * `lib/flow-steps.ts` and by nothing here: this component reads the rule, it
 * does not restate it. The chat — the fourth step — is outside the canvas and
 * has its own gate, `subexerciseChosen()` in the same file, read in
 * `TutorWorkspace.tsx` through `useSubexerciseChosen`.
 *
 * A step that is not open is **not in the DOM** — not hidden, not empty, not a
 * frame waiting for content. `tests/client-flow.test.ts` renders this component
 * together with the real chat frame and checks exactly that, on the markup,
 * after every action the markup offers.
 *
 * The component holds no state of the flow. Host, sheet and choice live in
 * their state machines (`hostConnection.ts`, `uploadSession.ts`,
 * `exerciseList.ts`); `App` passes them in, and the functions back.
 */
import { openSteps } from "../../lib/flow-steps";
import { ExerciseChoice } from "./ExerciseChoice";
import { HostConnect } from "./HostConnect";
import { TaskView, type PrintCount } from "./TaskView";
import type { ExerciseListState } from "./exerciseList";
import type { HostConnectionState } from "./hostConnection";
import type { OracleUploadState } from "./uploadSession";
import styles from "./FlowOverlay.module.css";

export type FlowOverlayProps = {
  host: HostConnectionState;
  onConnectHost: () => void;
  upload: OracleUploadState;
  list: ExerciseListState;
  onLoadList: () => void;
  onOpen: (exerciseId: string) => void;
  onUpload: (file: File) => void;
  onMarkdown: (text: string, filename?: string) => void;
  onSelect: (subexerciseId: string) => void;
  onPrint: (subexerciseMd: string) => Promise<PrintCount>;
};

export function FlowOverlay(props: FlowOverlayProps) {
  const { host, upload } = props;
  const chosen = upload.subexercises.find(
    (teil) => teil.subexerciseId === upload.selectedSubexerciseId,
  );
  const steps = openSteps({
    hostConnected: host.phase === "connected",
    subexerciseChosen: chosen !== undefined,
  });

  return (
    <>
      <div className={styles.dock}>
        {steps.choice ? (
          <ExerciseChoice
            upload={upload}
            list={props.list}
            onLoadList={props.onLoadList}
            onOpen={props.onOpen}
            onUpload={props.onUpload}
            onMarkdown={props.onMarkdown}
            onSelect={props.onSelect}
          />
        ) : null}
        <HostConnect state={host} onConnect={props.onConnectHost} />
      </div>
      {steps.task && chosen ? (
        <TaskView key={chosen.subexerciseId} subexercise={chosen} onPrint={props.onPrint} />
      ) : null}
    </>
  );
}
