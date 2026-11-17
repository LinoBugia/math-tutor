/**
 * Which step of the client flow may be on the page — order 55, "Der Ablauf".
 *
 * ```text
 * canvas alone                        always
 *   Connect to TIHS                   always (bottom left)
 *   the choice of a sheet             once the host answered
 *   the view of the subexercise       once a subexercise is chosen
 *   the chat                          once a subexercise is chosen
 * ```
 *
 * **Each step appears only when the one before has succeeded** (order 55, "Die
 * eine Zusicherung"). `openSteps()` is the rule for the two steps **over the
 * canvas** — the choice and the view of the part — and `FlowOverlay.tsx` is its
 * only reader. `tests/client-flow.test.ts` checks it where it matters: on the
 * rendered DOM, while the real state machines are driven only through what the
 * DOM offers.
 *
 * **The chat is not decided here** (order 56, cleaning up after the acceptance
 * of 55). It sits outside the canvas app (`TutorWorkspace.tsx` wraps `App` in
 * the chat frame) and has no view of the host connection; its one gate is
 * `subexerciseChosen()` below, read through `useSubexerciseChosen` from the
 * session start fields — the same place the tutor's session reads
 * `subexercise_id` from. That field is set by the choice and cleared by every
 * new sheet (`uploadSession.ts`), so "a subexercise is chosen" and "the tutor
 * has a subexercise to talk about" are the same fact. Until order 56 this type
 * carried a field `chat` that nothing read; two apparent truths, one of them
 * dead. Now there is one per step, and each is read where it decides.
 */
import type { SessionContext } from "./tutor-context-cache";

export type FlowFacts = {
  /** *Connect to TIHS* succeeded. */
  hostConnected: boolean;
  /** A subexercise of the loaded sheet is chosen. */
  subexerciseChosen: boolean;
};

export type FlowSteps = {
  /** The three ways to a sheet, and the sheet's subexercises. */
  choice: boolean;
  /** The view of the chosen subexercise, with *Print to Canvas*. */
  task: boolean;
};

export function openSteps(facts: FlowFacts): FlowSteps {
  const choice = facts.hostConnected;
  const task = choice && facts.subexerciseChosen;
  return { choice, task };
}

/**
 * The chat's one gate (order 55 §5), read from the session start fields —
 * `useSubexerciseChosen` in the main app, `tests/client-flow.test.ts` on the DOM.
 */
export function subexerciseChosen(session: SessionContext): boolean {
  return session.subexercise_id !== "";
}
