/**
 * Is a subexercise chosen? — the chat's gate in the main app (order 55 §5).
 *
 * Read from the session start fields of the context cache, the same place the
 * tutor's session reads `subexercise_id` from. `useSyncExternalStore` and not a
 * state copy: the choice sets the field synchronously, and the chat must open
 * in the same render as the view of the subexercise, not one effect later.
 *
 * The server snapshot is the same function: the Node test run renders with
 * `react-dom/server`, and React 18 refuses `useSyncExternalStore` there without
 * one.
 */
import { useSyncExternalStore } from "react";
import { subexerciseChosen } from "./flow-steps";
import { tutorContextCache } from "./tutor-context-cache";

const subscribe = (onChange: () => void) => tutorContextCache.subscribe(() => onChange());
const snapshot = () => subexerciseChosen(tutorContextCache.getSession());

export function useSubexerciseChosen(): boolean {
  return useSyncExternalStore(subscribe, snapshot, snapshot);
}
