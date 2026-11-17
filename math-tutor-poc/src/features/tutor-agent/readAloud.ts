/**
 * Read-aloud: one tutor reply as audio, on the learner's click — order 56 §2.6.
 *
 * `POST /api/tutor/tts` returns the MP3 as base64 in JSON (report 54, E4); this
 * module turns it into something the browser can play and plays it. **One
 * playback at a time:** a second click stops the first before anything new is
 * fetched. While a reply is loading or playing, its button is a Stop button
 * (`activeId`). In a voice session the button is not on the page at all — the
 * tutor speaks there anyway (`TutorChatThread.tsx`, held by
 * `tests/read-aloud.test.ts`).
 *
 * Framework-free with the two things injected that need a browser or a host:
 * `synthesize` (the host client's call) and `createPlayer` (an `Audio` element
 * around a blob URL). The Node test run drives both with fakes; the browser half
 * is `browserPlayer()` in `readAloudPlayer.ts` — its own file, because it needs
 * the DOM and this one must load without it.
 */
import type { TutorSpeechView } from "../oracle/contract";

export type ReadAloudPhase = "loading" | "playing";

export type ReadAloudView = {
  /** The reply that is loading or playing, by its message id; `null` when quiet. */
  activeId: string | null;
  phase: ReadAloudPhase | null;
  /** The last failure, until the next click. */
  failed: boolean;
};

export type Player = {
  /** Resolves when playback ends by itself; rejects when the browser refuses. */
  play(): Promise<void>;
  stop(): void;
};

export type ReadAloudDeps = {
  synthesize: (text: string) => Promise<TutorSpeechView>;
  /** A player for one piece of audio; `release` is called when it is no longer needed. */
  createPlayer: (speech: TutorSpeechView) => { player: Player; release: () => void };
};

export function createReadAloud(deps: ReadAloudDeps) {
  let activeId: string | null = null;
  let phase: ReadAloudPhase | null = null;
  let failed = false;
  let current: { player: Player; release: () => void } | null = null;
  /** The click that is still in force; an older one that finishes later changes nothing. */
  let turn = 0;

  const listeners = new Set<(view: ReadAloudView) => void>();
  const view = (): ReadAloudView => ({ activeId, phase, failed });
  const publish = () => {
    for (const listener of listeners) listener(view());
  };

  function stop(): void {
    turn += 1;
    if (current) {
      current.player.stop();
      current.release();
      current = null;
    }
    activeId = null;
    phase = null;
    publish();
  }

  /**
   * Fetch and play one reply. Stops whatever plays first — one playback at a
   * time. The text is what the chat shows for that reply; the host counts and
   * refuses on its side (`tts.max_characters`), the client keeps no second copy.
   */
  async function speak(id: string, text: string): Promise<void> {
    stop();
    const mine = ++turn;
    activeId = id;
    phase = "loading";
    failed = false;
    publish();
    try {
      const speech = await deps.synthesize(text);
      if (mine !== turn) return;
      current = deps.createPlayer(speech);
      phase = "playing";
      publish();
      await current.player.play();
      if (mine !== turn) return;
      current.release();
      current = null;
      activeId = null;
      phase = null;
      publish();
    } catch {
      if (mine !== turn) return;
      if (current) {
        current.release();
        current = null;
      }
      activeId = null;
      phase = null;
      failed = true;
      publish();
    }
  }

  return {
    speak,
    stop,
    getView: view,
    subscribe(listener: (view: ReadAloudView) => void): () => void {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}

export type ReadAloud = ReturnType<typeof createReadAloud>;

/** base64 → bytes, without a DOM: `atob` is a global in browsers and in Node since 16. */
export function decodeBase64(encoded: string): Uint8Array {
  const binary = atob(encoded);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
  return bytes;
}
