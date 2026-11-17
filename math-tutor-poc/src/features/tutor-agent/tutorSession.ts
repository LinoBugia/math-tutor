/**
 * One tutor session: open it, notice it is there, end it — order 55 §6 and §7.
 *
 * ```text
 * Connect (the chat's own button, a message sent while disconnected, or a
 *          change of mode — order 56)
 *   → POST /api/subexercises/{id}/prepare   its reply is not read
 *   → GET  /api/tutor/token?mode=…          fetched anew for every connection
 *   → startSession(…)                       text: WebSocket + signed URL, textOnly
 *                                           voice: WebRTC + conversation token
 *   → wait for onConnect                    or give up after a bound
 * ```
 *
 * **Since order 56 a session has a mode** (`TutorMode`, default `text`). The
 * mode decides only which access is fetched and which transport the SDK gets;
 * the order of the steps, the one-session rule and the waiting are the same in
 * both. The call to the SDK stays in `useTutorAgent.ts`, where
 * `tests/solution-free.test.ts` holds its wording for both transports.
 *
 * **Why this is its own module and not part of `useTutorAgent.ts`.** The order of
 * these steps, the one-session rule and what happens when a subexercise changes
 * in the middle of a connection are the properties order 55 asks to be shown
 * (property (d): "a change of subexercise ends the session before a new one is
 * possible"). At a real agent they can neither be produced reliably nor for
 * free. As a module that gets the SDK's two functions injected, they run in the
 * Node test run against a fake that behaves like `ConversationProvider`
 * (`tests/tutor-session.test.ts`) — the same decision order 12 made for
 * `turnPipeline.ts`.
 *
 * **What the SDK does that this module relies on** (read in
 * `@elevenlabs/react` 1.12.4, `ConversationProvider.js`):
 *
 *   * `startSession()` while a session is live **or still connecting** is
 *     dropped without a word. So a new start must wait until the old session is
 *     really gone — `close()` below waits for exactly that.
 *   * `endSession()` while connecting marks the pending start to be ended as soon
 *     as it connects, and suppresses its `onConnect`. The waiting `open()` then
 *     learns of it by `onDisconnect` — or, if the pending start fails silently,
 *     by its own time bound.
 *
 * `start` is handed the access of the mode (token or signed URL, with the
 * silence limit) and the variables; it starts the session for that mode.
 */
import type { TutorAccessView, TutorMode } from "../oracle/contract";

/** A cancellation flag, set by `turnPipeline.close()` while a connection is being built. */
export type OpenCancel = { readonly cancelled: boolean };

export class SessionCancelled extends Error {
  constructor() {
    super("The connection was cancelled because the subexercise changed.");
    this.name = "SessionCancelled";
  }
}

export type TimerHandle = unknown;

export type TutorSessionDeps = {
  /** `POST …/prepare`. Must resolve in every case; its outcome is not read. */
  prepare: (subexerciseId: string) => Promise<void>;
  /** `GET /api/tutor/token?mode=…` — the access of that mode, or a throw. */
  fetchAccess: (mode: TutorMode) => Promise<TutorAccessView>;
  /** The SDK's `startSession` for the access's mode, with these five variables. */
  start: (access: TutorAccessView, variables: Record<string, string>) => void;
  /** The SDK's `endSession`. */
  end: () => void;
  /** How long to wait for `onConnect` after starting. */
  connectTimeoutMs: number;
  /** How long to wait for `onDisconnect` after ending a live session. */
  disconnectWaitMs: number;
  setTimer?: (callback: () => void, ms: number) => TimerHandle;
  clearTimer?: (handle: TimerHandle) => void;
};

export function createTutorSession(deps: TutorSessionDeps) {
  const setTimer = deps.setTimer ?? ((callback, ms) => setTimeout(callback, ms));
  const clearTimer = deps.clearTimer ?? ((handle) => clearTimeout(handle as ReturnType<typeof setTimeout>));

  /**
   * Is a conversation standing? Set by `onConnect`, cleared by `onDisconnect` —
   * **not** derived from a render, for the reason given in `useTutorAgent.ts`:
   * the send that waited for the connection continues in the same tick.
   */
  let connected = false;

  /** Waiting for `onConnect` — one per start. */
  let connectWaiters: { resolve: () => void; reject: (error: Error) => void }[] = [];
  /** Waiting for `onDisconnect` after an `end()`. */
  let disconnectWaiters: (() => void)[] = [];

  function settleConnect(failure: Error | null): void {
    const waiters = connectWaiters;
    connectWaiters = [];
    for (const waiter of waiters) {
      if (failure) waiter.reject(failure);
      else waiter.resolve();
    }
  }

  function settleDisconnect(): void {
    const waiters = disconnectWaiters;
    disconnectWaiters = [];
    for (const resolve of waiters) resolve();
  }

  /**
   * Prepare, token, start — and wait until the session is there.
   *
   * Cancelled before the start: nothing is started. Cancelled after it: the
   * start belongs to the SDK now, and `close()` ends it; this call learns of it
   * by `onDisconnect` or its time bound, like any failed connection.
   */
  async function open(
    variables: Record<string, string>,
    cancel: OpenCancel,
    mode: TutorMode = "text",
  ): Promise<void> {
    const subexerciseId = variables.subexercise_id ?? "";
    if (subexerciseId) {
      // Awaited for the order (the host hears of the part before the token is
      // asked for), and nothing more: `prepare` resolves in every case.
      await deps.prepare(subexerciseId);
    }
    if (cancel.cancelled) throw new SessionCancelled();

    const access = await deps.fetchAccess(mode);
    if (cancel.cancelled) throw new SessionCancelled();

    let waiter: { resolve: () => void; reject: (error: Error) => void } | null = null;
    const connectedPromise = new Promise<void>((resolve, reject) => {
      waiter = { resolve, reject };
      connectWaiters.push(waiter);
    });
    const forget = () => {
      connectWaiters = connectWaiters.filter((entry) => entry !== waiter);
    };
    try {
      deps.start(access, variables);
    } catch (caught) {
      forget();
      throw caught instanceof Error ? caught : new Error(String(caught));
    }

    await new Promise<void>((resolve, reject) => {
      const timer = setTimer(() => {
        forget();
        reject(new Error("The connection to the tutor was not established in time."));
      }, deps.connectTimeoutMs);
      connectedPromise.then(
        () => {
          clearTimer(timer);
          resolve();
        },
        (caught: unknown) => {
          clearTimer(timer);
          reject(caught instanceof Error ? caught : new Error(String(caught)));
        },
      );
    });
  }

  /**
   * End the session and resolve when it is gone.
   *
   * A live session: `end()`, then wait for `onDisconnect` — bounded, and at the
   * bound the session counts as gone (`connected = false`): the SDK has already
   * released it, and a Connect that never becomes possible again would be worse.
   * A session still connecting: `end()` marks it; the pending `open()` settles by
   * itself, and `turnPipeline.close()` waits for that.
   */
  async function close(): Promise<void> {
    deps.end();
    if (!connected) return;
    await new Promise<void>((resolve) => {
      const timer = setTimer(() => {
        disconnectWaiters = disconnectWaiters.filter((waiter) => waiter !== finish);
        connected = false;
        resolve();
      }, deps.disconnectWaitMs);
      const finish = () => {
        clearTimer(timer);
        resolve();
      };
      disconnectWaiters.push(finish);
    });
  }

  return {
    open,
    close,
    isConnected: (): boolean => connected,
    /** The SDK's `onConnect`. */
    onConnect(): void {
      connected = true;
      settleConnect(null);
    },
    /**
     * The SDK's `onDisconnect`. A drop ends the conversation — not the product
     * session: nothing is fetched or started here (order 12 §4.D).
     */
    onDisconnect(): void {
      connected = false;
      settleConnect(new Error("The connection ended before it was established."));
      settleDisconnect();
    },
    /** The SDK's `onError`. */
    onError(message: string): void {
      settleConnect(new Error(message));
    },
  };
}

export type TutorSession = ReturnType<typeof createTutorSession>;
