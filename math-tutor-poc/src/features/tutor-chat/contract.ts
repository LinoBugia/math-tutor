/**
 * Einziger Integrationspunkt zwischen Chat-Surface (Stream A) und dem spaeteren
 * ElevenLabs-Adapter (Stream B, `elevenLabsTutorPort.ts`).
 *
 * Die Surface kennt ausschliesslich diesen Vertrag: keine Agent-ID, keine Tokens,
 * keine Dynamic Variables, keine Tool-Calls, kein Canvas-Markdown, keine OCR-Details.
 * Wer den Port erfuellt, ist der Surface egal — Mock oder echter Agent.
 */

export type TutorConnectionStatus =
  | "disconnected"
  | "connecting"
  | "connected"
  | "reconnecting"
  | "error";

export type TutorMessageRole = "user" | "assistant" | "system";

export type TutorChatMessage = {
  id: string;
  role: TutorMessageRole;
  content: string; // GFM + kanonisches $...$ / $$...$$
  createdAt: number;
  state?: "streaming" | "final" | "failed";
};

/**
 * Reine Darstellung des spaeteren M4a-Client-Tool-Zustands. Der Indikator zeigt
 * an, ob der Arbeitsstand des Tutors aktuell ist — er transportiert selbst nie
 * den Arbeitsstand (kein Canvas-Payload, keine Positionsdaten, keine Bilder).
 */
export type TutorContextIndicator = {
  revision: string | null;
  status: "ready" | "refreshing" | "stale" | "unavailable";
};

/**
 * "floating" ist bewusst Teil des Typs, damit ein spaeteres frei platzierbares
 * Fenster die oeffentliche API nicht bricht. Aktuell rendert die Surface dafuer
 * den sicheren Docked-Fallback.
 */
export type TutorChatMode = "docked" | "minimized" | "fullscreen" | "floating";

/**
 * Voice as an option (order 56). `mode` is what the session is now; `switching`
 * names the target while a change is under way — the header shows a small
 * indicator for exactly that time. Nothing here says how a session is built.
 */
export type TutorSessionMode = "text" | "voice";

/**
 * Read-aloud per tutor reply (order 56 §2.6): the reply that is loading or
 * playing, by its message id. One at a time; `speak` stops whatever plays.
 */
export type TutorReadAloud = {
  activeId: string | null;
  phase: "loading" | "playing" | null;
  failed: boolean;
  speak(messageId: string): Promise<void>;
  stop(): void;
};

export type TutorChatPort = {
  status: TutorConnectionStatus;
  isTutorSpeaking: boolean;
  messages: readonly TutorChatMessage[];
  context: TutorContextIndicator;
  errorMessage?: string;
  connect(): Promise<void>;
  disconnect(): Promise<void>;
  sendText(text: string): Promise<void>;
  mode: TutorSessionMode;
  switching: TutorSessionMode | null;
  /** Speak: end the text session, build a voice session, keep the chat. */
  startVoice(): Promise<void>;
  /** End-Call: back to a text session, same chat. */
  endVoice(): Promise<void>;
  readAloud: TutorReadAloud;
};
