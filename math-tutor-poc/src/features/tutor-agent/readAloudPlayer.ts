/**
 * The browser half of read-aloud (order 56 §2.6): a `Blob` of the right media
 * type, an object URL, an `Audio` element. Only this file touches the DOM;
 * `readAloud.ts` never does and runs in the Node test run.
 */
import type { TutorSpeechView } from "../oracle/contract";
import { decodeBase64, type Player } from "./readAloud";

export function browserPlayer(speech: TutorSpeechView): { player: Player; release: () => void } {
  const blob = new Blob([decodeBase64(speech.audio) as BlobPart], { type: speech.mediaType });
  const url = URL.createObjectURL(blob);
  const audio = new Audio(url);
  return {
    player: {
      play: () =>
        new Promise<void>((resolve, reject) => {
          audio.onended = () => resolve();
          audio.onerror = () => reject(new Error("The audio could not be played."));
          audio.play().catch(reject);
        }),
      stop: () => {
        audio.pause();
        audio.currentTime = 0;
      },
    },
    release: () => URL.revokeObjectURL(url),
  };
}
