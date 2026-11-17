/**
 * Voice as an option — order 56, target picture "Sprache: Variante B".
 *
 * ```text
 * text (default)  ──Speak──▶  switching to voice  ──connected──▶  voice
 *   ▲                                                              │
 *   └── End-Call · silence (voiceIdleSeconds) · the agent hangs up ┘
 * ```
 *
 * **The one assurance:** the chat is the same before and after every change, for
 * the learner and for the tutor, and there is never more than one tutor session.
 * This module holds the mode and drives every change of it through **one**
 * function of the turn pipeline, `reopen()`: close the standing session, then
 * open a new one in the mode this module names now. The history travels as it
 * does on every open — as the dynamic variable `chat_history`, the way the
 * follow-up measurement of 2026-10-04 showed to work (addendum of order 56,
 * point 2: way (b)). Nothing here sends a second copy.
 *
 * **Why a module without React and without the SDK.** The transitions that must
 * hold — text → voice, voice → text, silence, End-Call, a failed microphone, a
 * voice session the agent drops, a change of subexercise in the middle — are
 * exactly the ones that cannot be produced at a real agent reliably or for
 * free. With the pipeline injected they run in the Node test run against the
 * SDK fake of `tests/tutor-session.test.ts`, where "one session at a time" is a
 * **count of `startSession`/`endSession`**, not a state of this module
 * (`tests/voice-mode.test.ts`).
 *
 * **The silence timer** (order 56 §2.5, the rules of orders 56a §2 and 56b §2):
 * a voice session ends by itself, and the chat goes back to text, once the
 * **learner** has been silent for `voiceIdleSeconds` **while it was the
 * learner's turn** — however often the tutor asks in between, and however long
 * the tutor took to reply. The limit is the host's reply at the latest connect
 * — a `config` row, never a constant here (Grundsatz K;
 * `tests/voice-mode.test.ts` plants the constant as its counter-probe).
 *
 * ```text
 * the learner's turn   after the connect; when a speech of the tutor has ended   the count RUNS
 * the tutor speaks     `isSpeaking`                                             it RESTS
 * the learner waits    from a turn of the learner to the BEGINNING of the       it RESTS, for at most
 *                      tutor's next speech                                      `voiceReplyWaitSeconds`
 * ```
 *
 * The count is the learner's silence that is still allowed. It **rests while
 * the tutor speaks** — a learner who listens is not silent — and **runs on with
 * what was left** when the tutor stops. Only two things fill it with the full
 * limit: a voice session connects, and a turn of the learner, spoken or typed.
 *
 * Until order 56a it started over whenever the tutor stopped speaking. Lino's
 * agent asks "Are you still there?" after about 7 s of silence and again every
 * ~13 s, so the 10 s were never reached and voice never ended by itself
 * (report 56 §0.4; acceptance 56, condition 2: "Gemeint war Stille des
 * Lernenden" — quoted, not translated). A check-in of the tutor is no turn of
 * the learner.
 *
 * **Since order 56b a learner who waits is not silent either.** Until then the
 * time between a turn of the learner and the beginning of the tutor's reply
 * counted as silence: 2.4 s of 10 in the browser run of order 56a — and up to
 * 240 s once the agent really waits for `get_solution` (rule Z), so that the
 * client would have hung up in the middle of the waiting (report 56a §10.2).
 * Now a turn fills the count and puts it to rest until the tutor **begins** to
 * speak; when that speech ends, it runs.
 *
 * > Überschreitet das Warten `voiceAnswerWaitSeconds`, läuft der Zeitgeber
 * > wieder (mit der vollen Grenze). So hängt keine Sprachsitzung endlos.
 * >
 * > — order 56b §2, quoted, not translated
 *
 * That bound is the host's as well, read with every access: the longest its
 * agent rightly waits for a tool. (The order's name for it has a stem the
 * guards of invariant S take for a solution word; on the wire and here it is
 * `voiceReplyWaitSeconds` — Lino's decision of 2026-10-05.) A speech of the
 * tutor that no turn of the learner went before starts no waiting: it is a
 * check-in, and it rests the count only while it is spoken, as in order 56a.
 *
 * **A change in the middle of a tool call** (order 56 §2.7): before the old
 * session is closed, `settleContext()` is awaited — the hook lets a running
 * `refresh_canvas_context` finish and, if the canvas has moved, prepares its
 * current state. The new session then gets that state in its five values; the
 * result is not lost, it arrives with the start (addendum, point 3).
 */
import type { TutorMode } from "../oracle/contract";

export type VoiceFailure = "microphone_denied" | "voice_failed";

/** A change of mode that is under way, named by its target. */
export type ModeSwitch = TutorMode | null;

/**
 * Whose turn it is in a standing voice session — the three states of order 56b.
 * `waiting` wins over `tutor`: a learner who took a turn while the tutor was
 * still speaking waits for the tutor's **next** speech.
 */
export type VoiceTurn = "learner" | "tutor" | "waiting";

/** What a timer of this module counts: the learner's silence, or the bound of a waiting. */
export type VoiceTimer = "silence" | "reply-wait";

export type VoiceModeView = {
  mode: TutorMode;
  switching: ModeSwitch;
  /** The silence limit the host named at the latest connect, in seconds; `null` before the first. */
  voiceIdleSeconds: number | null;
  /** The longest the silence limit rests while the learner waits, as the host named it, in seconds; `null` before the first connect. */
  voiceReplyWaitSeconds: number | null;
  /** Is the silence timer running right now? Shown in the dev access, decided nowhere. */
  idleTimerArmed: boolean;
  /**
   * What is left of the learner's silence before voice ends, in ms, at the
   * moment the view is read; `null` outside a standing voice session. Falls
   * while the timer runs, holds while the tutor speaks and while the learner
   * waits. Shown in the dev access, decided nowhere.
   */
  idleRemainingMs: number | null;
  /** Whose turn it is; `null` outside a standing voice session. Shown in the dev access, decided nowhere. */
  turn: VoiceTurn | null;
  /** What is left of the waiting before silence counts again, in ms; `null` unless the learner waits. Shown, decided nowhere. */
  replyWaitRemainingMs: number | null;
  /** Does the controller take the tutor as speaking right now? */
  tutorSpeaking: boolean;
};

export type VoiceModeDeps = {
  /** The turn pipeline's `reopen` and `close` — the one way sessions change. */
  reopen: (history: string) => Promise<void>;
  /** The visible chat, serialized — what every new session gets as `chat_history`. */
  history: () => string;
  /** Let a running tool call finish and bring the canvas state up to date. Bounded by the caller. */
  settleContext: () => Promise<void>;
  /** The chat line "voice ended after N s of silence" (order 56 §2.5). */
  onSilence: (seconds: number) => void;
  /**
   * A voice session that could not be built; the chat stays in text. `cause` is
   * what the open threw, as it was thrown: the hook can tell a refusal of the
   * host from a failure of the connection by it (order 56b) — this module does
   * not look into it.
   */
  onFailure: (failure: VoiceFailure, message: string, cause: unknown) => void;
  /** Sets a timer. The third argument says what it counts; the browser's timer does not need it, the tests tell the two apart by it. */
  setTimer?: (callback: () => void, ms: number, counts: VoiceTimer) => unknown;
  clearTimer?: (handle: unknown) => void;
  /** The clock the silence is measured on, in ms. Monotonic in the browser; the tests bring their own. */
  now?: () => number;
};

/** What the browser says when the learner refuses the microphone, in Chrome, Firefox and Safari. */
const MICROPHONE_REFUSED = /NotAllowed|Permission denied|permission dismissed|not allowed by the user|denied/i;

export function classifyVoiceFailure(message: string): VoiceFailure {
  return MICROPHONE_REFUSED.test(message) ? "microphone_denied" : "voice_failed";
}

/**
 * The platform's placeholder for "the learner said nothing": when the learner
 * stays silent in a voice session, the agent's turn timeout reports a user
 * transcript of "..." (`platform_event: user_turn_timeout`; browser run of
 * 2026-10-04, report 56). Dots and nothing else — no bubble, no turn.
 */
export function isSilencePlaceholder(text: string): boolean {
  return /^[.…\s]*$/.test(text);
}

export function createVoiceMode(deps: VoiceModeDeps) {
  const setTimer = deps.setTimer ?? ((callback, ms) => setTimeout(callback, ms));
  const clearTimer = deps.clearTimer ?? ((handle) => clearTimeout(handle as ReturnType<typeof setTimeout>));
  const now = deps.now ?? (() => performance.now());

  let mode: TutorMode = "text";
  let switching: ModeSwitch = null;
  let voiceIdleSeconds: number | null = null;
  let voiceReplyWaitSeconds: number | null = null;
  /** Is a voice session standing? Set by `onConnected`, cleared by `onDisconnected`. */
  let voiceConnected = false;
  let tutorSpeaking = false;
  /**
   * Does the learner wait for the tutor to reply? From a turn of the learner to
   * the beginning of the tutor's next speech — or to the host's bound.
   */
  let awaitingTutor = false;
  /** The bound of that waiting, running; `null` unless the learner waits. */
  let replyWaitTimer: unknown = null;
  /** When the waiting began, on the clock `now`. */
  let replyWaitSince = 0;
  /** The running timer; `null` while the count rests or there is nothing to count. */
  let idleTimer: unknown = null;
  /** When the running timer was set, on the clock `now`. */
  let idleRunningSince = 0;
  /**
   * The learner's silence that is still allowed, in ms, as of the moment the
   * timer was last set or put to rest; `null` when no silence is being counted.
   */
  let idleRemainingMs: number | null = null;

  /** What is left right now: the stored rest, less what the running timer has used. */
  const idleLeft = (): number | null => {
    if (idleRemainingMs === null) return null;
    return idleTimer === null ? idleRemainingMs : Math.max(0, idleRemainingMs - (now() - idleRunningSince));
  };

  /** Whose turn it is — only a standing voice session has one. */
  const turn = (): VoiceTurn | null => {
    if (mode !== "voice" || !voiceConnected) return null;
    if (awaitingTutor) return "waiting";
    return tutorSpeaking ? "tutor" : "learner";
  };

  const listeners = new Set<(view: VoiceModeView) => void>();
  const view = (): VoiceModeView => ({
    mode,
    switching,
    voiceIdleSeconds,
    voiceReplyWaitSeconds,
    idleTimerArmed: idleTimer !== null,
    idleRemainingMs: idleLeft(),
    turn: turn(),
    replyWaitRemainingMs:
      !awaitingTutor || voiceReplyWaitSeconds === null
        ? null
        : Math.max(0, voiceReplyWaitSeconds * 1000 - (now() - replyWaitSince)),
    tutorSpeaking,
  });
  const publish = () => {
    for (const listener of listeners) listener(view());
  };

  /** The learner does not wait any more: the bound is gone. What follows is the caller's. */
  function endReplyWait(): void {
    if (replyWaitTimer !== null) clearTimer(replyWaitTimer);
    replyWaitTimer = null;
    awaitingTutor = false;
  }

  /** No silence is counted any more: the timer is gone, and so are its rest and a waiting. */
  function clearIdleTimer(): void {
    if (idleTimer !== null) clearTimer(idleTimer);
    idleTimer = null;
    idleRemainingMs = null;
    endReplyWait();
  }

  /** The count rests: the time the timer has run is taken off what is left. */
  function pauseIdleTimer(): void {
    if (idleTimer === null) return;
    idleRemainingMs = idleLeft();
    clearTimer(idleTimer);
    idleTimer = null;
    publish();
  }

  /**
   * The count runs on with what is left — only in a standing voice session and
   * only while it is the learner's turn: not while the tutor speaks, and not
   * while the learner waits for the tutor. It never gets time back here.
   */
  function resumeIdleTimer(): void {
    if (idleTimer !== null || idleRemainingMs === null) return;
    if (mode !== "voice" || !voiceConnected || tutorSpeaking || awaitingTutor || voiceIdleSeconds === null) return;
    const seconds = voiceIdleSeconds;
    idleRunningSince = now();
    idleTimer = setTimer(
      () => {
        idleTimer = null;
        idleRemainingMs = null;
        void endVoice("silence", seconds);
      },
      idleRemainingMs,
      "silence",
    );
    publish();
  }

  /**
   * The count is full again: the host's limit, and nothing is counted yet. The
   * one place it is filled; `false` when there is no standing voice session to
   * count in.
   */
  function refillIdle(): boolean {
    clearIdleTimer();
    if (mode !== "voice" || !voiceConnected || voiceIdleSeconds === null) return false;
    idleRemainingMs = voiceIdleSeconds * 1000;
    return true;
  }

  /**
   * A voice session connects: it is the learner's turn, and their silence is
   * counted from here with the host's full limit. The tutor's speaking does not
   * bring the count here (order 56a §2).
   */
  function restartIdleTimer(): void {
    if (refillIdle()) resumeIdleTimer();
  }

  /**
   * A turn of the learner (order 56b §2): the count is full — and **rests**,
   * because from here the learner waits for the tutor. The waiting ends when
   * the tutor begins to speak (`onTutorSpeaking`), or when it has lasted as long
   * as the host says its agent may wait for a tool; then it is the learner's
   * turn again, with the full limit, so that no voice session hangs for ever.
   *
   * Without a bound from the host there is no waiting: the count runs at once,
   * as it did until order 56b. (The client does not connect without the bound —
   * `oracle-client.ts` — so this is a floor, not a way that is taken.)
   */
  function beginReplyWait(): void {
    if (!refillIdle()) return;
    if (voiceReplyWaitSeconds === null) {
      resumeIdleTimer();
      return;
    }
    awaitingTutor = true;
    replyWaitSince = now();
    replyWaitTimer = setTimer(
      () => {
        replyWaitTimer = null;
        awaitingTutor = false;
        resumeIdleTimer();
        publish();
      },
      voiceReplyWaitSeconds * 1000,
      "reply-wait",
    );
    publish();
  }

  /**
   * Speak: end the text session, build a voice session, keep the chat.
   *
   * Fails softly: a refused microphone or a voice session that does not come
   * leaves the learner in text — the text session is restored, and one sentence
   * says why. Both ways go through `reopen()`, so there is never a second
   * session: the old one is closed before anything is started.
   */
  async function startVoice(): Promise<void> {
    if (mode === "voice" || switching !== null) return;
    switching = "voice";
    mode = "voice";
    publish();
    let failure: { kind: VoiceFailure; message: string; cause: unknown } | null = null;
    try {
      await deps.settleContext();
      await deps.reopen(deps.history());
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : String(caught);
      failure = { kind: classifyVoiceFailure(message), message, cause: caught };
      mode = "text";
      switching = "text";
      publish();
      // Back to text — a failed voice session is not the end of the chat. Its
      // own failure is reported by the open, as every Connect's is.
      await deps.reopen(deps.history()).catch(() => undefined);
    } finally {
      switching = null;
      publish();
      /*
       * Reported **after** the text session is back: the hook clears its error
       * line at every connect, so a sentence given before the restore would be
       * gone the moment the restore connects (seen in the browser run of
       * 2026-10-04). Given here, it stays until the learner's next action.
       */
      if (failure) deps.onFailure(failure.kind, failure.message, failure.cause);
    }
  }

  /**
   * End-Call, or silence: end the voice session and return to a text session.
   * The chat stays; the tutor gets it as `chat_history` with the new start.
   */
  async function endVoice(reason: "user" | "silence", seconds?: number): Promise<void> {
    if (mode !== "voice" || switching !== null) return;
    switching = "text";
    mode = "text";
    clearIdleTimer();
    publish();
    if (reason === "silence") deps.onSilence(seconds ?? voiceIdleSeconds ?? 0);
    try {
      await deps.reopen(deps.history());
    } catch {
      // The text session reports its own failure through the open; the mode is
      // text either way — voice is over.
    } finally {
      switching = null;
      publish();
    }
  }

  return {
    startVoice,
    endVoice: (): Promise<void> => endVoice("user"),
    getView: view,
    subscribe(listener: (view: VoiceModeView) => void): () => void {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    /** The mode the next session is opened in — the pipeline's `sessionMode`. */
    mode: (): TutorMode => mode,
    /**
     * The silence limit, from the host's access answer, recorded at every start
     * (`useTutorAgent.ts`, `start`). Not a constant: the host's row decides.
     */
    setVoiceIdleSeconds(seconds: number): void {
      voiceIdleSeconds = seconds;
      publish();
    },
    /**
     * The bound of a waiting, from the same access, recorded at every start
     * (order 56b). Not a constant either: the host derives it from its rows.
     */
    setVoiceReplyWaitSeconds(seconds: number): void {
      voiceReplyWaitSeconds = seconds;
      publish();
    },
    /** The SDK's `onConnect`. In voice the learner's silence is counted from here, with the full limit. */
    onConnected(): void {
      if (mode === "voice") {
        voiceConnected = true;
        restartIdleTimer();
      }
    },
    /**
     * The SDK's `onDisconnect`. A voice session that ends without this module
     * having asked (the agent hangs up, the connection drops, the subexercise
     * changed) is over: the mode falls back to text, so that the lazy reconnect
     * of the next message builds a text session, not a microphone. During a
     * switch this module asked for the end, and the target mode stands.
     */
    onDisconnected(): void {
      voiceConnected = false;
      clearIdleTimer();
      if (mode === "voice" && switching === null) {
        mode = "text";
        publish();
      }
    },
    /**
     * A turn of the learner, spoken or typed: the silence is full again — the
     * only thing in a session that fills it — and the learner waits for the
     * tutor from here (order 56b §2).
     */
    onUserTurn(): void {
      beginReplyWait();
    },
    /**
     * The tutor speaks (`isSpeaking`): the count rests. The tutor stops: it runs
     * on with what was left. It does **not** start over — the tutor asking
     * "Are you still there?" is no turn of the learner (order 56a §2).
     *
     * The **beginning** of a speech also ends a waiting of the learner: what
     * they waited for has come (order 56b §2). A speech that was already under
     * way when the learner took their turn is not that beginning — its end
     * leaves the learner waiting, and the count at rest.
     */
    onTutorSpeaking(speaking: boolean): void {
      if (speaking === tutorSpeaking) return;
      tutorSpeaking = speaking;
      if (speaking) {
        endReplyWait();
        pauseIdleTimer();
      } else resumeIdleTimer();
      publish();
    },
  };
}

export type VoiceMode = ReturnType<typeof createVoiceMode>;
