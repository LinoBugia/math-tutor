/**
 * Grenze zwischen Agent-Anbindung und Arbeitskontext — M4a, zuletzt Folgeauftrag
 * `11-m4a-dirty-context-marker-protocol.md`.
 *
 * Hier steht das Protokoll: wie das Werkzeug heisst, wie der interne Marker aussieht
 * und was die Oberflaeche zum Nachweis braucht. Bewusst getrennt von
 * `src/lib/tutor-context-cache.ts` — der Cache ist die spaeter austauschbare Quelle,
 * dieses Modul der Vertrag darueber.
 */
import type { CanvasContextPayload, CanvasContextStatus } from "../../lib/tutor-context-cache";
import { stripAudioTags } from "./audio-tags";

/**
 * Der Werkzeugname MUSS mit dem Client Tool im ElevenLabs-Dashboard uebereinstimmen
 * (Auftrag 11, §3 und §6). Steht deshalb an genau einer Stelle.
 */
export const REFRESH_TOOL_NAME = "refresh_canvas_context";

/*
 * The conversation token no longer comes from a local service of its own
 * (`TOKEN_ENDPOINT`, port 5373, removed in order 55). The host hands it out at
 * `GET /api/tutor/token`, and the ElevenLabs key lives there alone
 * (`src/features/oracle/oracle-client.ts`, `fetchTutorAccess`).
 */

/**
 * Die interne Praeambel aus Auftrag 11 §2 — Schreibweise seit dem Mini-Auftrag
 * „expliziter Canvas-Revision-Marker".
 *
 * Nur am **Anfang** einer ausgehenden Nachricht, gefolgt vom Zeilenumbruch und der
 * unveraenderten Nutzerfrage:
 *
 *   Revision 3:
 *   Wie loese ich den naechsten Schritt?
 *
 * Frueher stand hier `[[CTX:r3]]`. Geaendert hat sich **ausschliesslich die
 * Schreibweise auf dem Draht**: in App-/Labs-Tests erkennt der Tutor das
 * ausgeschriebene Muster `Revision <N>:` deutlich zuverlaessiger als das Kuerzel.
 * Wer den Marker setzt, wann er entsteht und was er ausloest, bleibt Wort fuer Wort
 * das Protokoll aus Auftrag 11 — `buildWire` markiert weiterhin genau dann, wenn
 * der Cache `dirty` meldet, und genau einmal je Userturn.
 *
 * Der Ausdruck ist an `^` verankert **und** verlangt hinter dem Doppelpunkt einen
 * Zeilenumbruch oder das Textende — genau die Form, die `buildMarkedMessage`
 * erzeugt. Ein „Revision 2: das ist meine zweite Fassung" mitten im Text der
 * Nutzerin bleibt damit gewoehnlicher Text und wird weder als Steuerung gelesen
 * noch entfernt. Diese zweite Schranke braucht die neue Fassung staerker als die
 * alte: `[[CTX:r3]]` tippt niemand versehentlich, „Revision 2:" schon eher.
 */
export const CONTEXT_MARKER_PATTERN = /^Revision (\d+):(?:\r?\n|$)/;

/*
 * Der Marker traegt die blanke Zahl, der Cache fuehrt seine Revision als `rN`
 * (`naechsteRevision()` in `tutor-context-cache.ts`). Der Bindestrich zwischen
 * beiden Schreibweisen liegt bewusst nur hier, in genau diesen zwei Funktionen:
 * `context_revision` — die Dynamic Variable — behaelt ihre bisherige Form `rN`,
 * damit diese Aenderung wirklich nur den gesendeten String betrifft und keinen
 * Vertrag, den das Dashboard schon kennt.
 */
function markerNummer(revision: string): string {
  return revision.replace(/^r/, "");
}

/** Baut die Drahtfassung. Der Rueckgabewert wird **nie** gespeichert (§5). */
export function buildMarkedMessage(revision: string, question: string): string {
  return `Revision ${markerNummer(revision)}:\n${question}`;
}

/**
 * Bringt eine von aussen hereingereichte Revision auf die interne Form `rN`.
 *
 * Gebraucht wird das erst durch diesen Auftrag: solange der Marker `[[CTX:r2]]`
 * hiess, reichte das Dashboard im optionalen `revision`-Parameter genau `r2`
 * durch und traf damit die vorbereitete Pipeline. Jetzt liest das Modell im
 * Marker eine blanke `2` — und `"2" !== "r2"` haette den Cache in seinen
 * sicheren Rueckfall laufen lassen: `context_status: "stale"`, leerer Canvas,
 * obwohl der richtige Stand fertig danebenlag.
 *
 * Deshalb wird hier beides akzeptiert. Was weder `2` noch `r2` ist, geht
 * unveraendert weiter und trifft weiterhin auf den Rueckfall — eine fremde
 * Revision soll nicht durch Zurechtbiegen doch noch passen.
 */
export function normalizeRevisionId(revision: string): string {
  const getrimmt = revision.trim();
  const nummer = /^r?(\d+)$/.exec(getrimmt)?.[1];
  return nummer === undefined ? getrimmt : `r${nummer}`;
}

/**
 * Entfernt eine fuehrende Praeambel.
 *
 * Die **einzige** Stelle, an der ein Marker abgestreift wird: fremder Text betritt
 * das System ueber `onMessage`, sonst nirgends. Was hier durchgeht, ist die
 * sichtbare Nachricht (§5).
 */
export function stripContextMarker(text: string): string {
  return text.replace(CONTEXT_MARKER_PATTERN, "");
}

/**
 * What a message of the platform becomes before the client keeps or shows it —
 * the one gate (order 56a §1).
 *
 * Foreign text enters through the SDK's `onMessage` and nowhere else; the hook
 * calls this there, once. A leading marker goes from either role, as before. A
 * **tutor** message also loses the audio tags of its voice model (`[happy]`,
 * `[slow]`; the rule and what it leaves alone: `audio-tags.ts`). The transcript
 * gets the result, and the chat, `chat_history` and the text for
 * `POST /api/tutor/tts` all read the transcript — so none of them can show or
 * send a tag, and none of them strips anything itself.
 *
 * The learner's own text is not touched: what they typed or said is theirs,
 * brackets included.
 */
export function readIncomingMessage(message: string, role: "user" | "agent"): string {
  const text = stripContextMarker(message);
  return role === "agent" ? stripAudioTags(text) : text;
}

/**
 * Liest die Revision aus einer markierten Nachricht, falls vorhanden.
 *
 * Gibt die **interne** Form `rN` zurueck, nicht die blanke Zahl aus dem Draht:
 * der einzige Aufrufer vergleicht das Ergebnis mit `context_revision` aus dem
 * Tool-Rueckgabewert (`SentTurn.revision`, Nachweis §8). Beides muss dieselbe
 * Schreibweise haben, sonst faende der Nachweis nie eine Uebereinstimmung.
 */
export function readMarkedRevision(text: string): string | null {
  const nummer = CONTEXT_MARKER_PATTERN.exec(text)?.[1];
  return nummer === undefined ? null : `r${nummer}`;
}

/**
 * Was das Client Tool zurueckgibt: `canvas_markdown`, `context_revision`,
 * `context_status` — mehr nicht (Auftrag 11 §3). `subexercise_id` und
 * `subexercise_md` gehoeren dem Sessionstart und kommen hier nicht vor. Ein
 * Loesungsfeld gibt es in beiden Richtungen nicht (Invariante S).
 *
 * **Als JSON-String.** Das SDK typisiert den Rueckgabewert eines Client Tools als
 * `string | number | void` (`ClientToolsConfig` in `@elevenlabs/client`), ein Objekt
 * ist dort nicht vorgesehen. Das Dashboard bildet die Felder also aus dem JSON ab.
 */
export type CanvasToolReturn = CanvasContextPayload;

/** Ein einzelner Tool-Aufruf, fuer den Dev-Nachweis nach §7. */
export type ToolCall = {
  /** Laufende Nummer, beginnend bei 1. */
  index: number;
  at: number;
  /** Revision, die dieser Aufruf ausgeliefert hat. */
  revision: string;
  status: CanvasContextStatus;
  /** Dauer im Handler insgesamt, in Millisekunden. */
  durationMs: number;
  /** Davon reine Wartezeit auf die Pipeline. 0 = sie war schon fertig. */
  waitedMs: number;
  /** Laufzeit der Pipeline, wenn eine lief. */
  pipelineMs: number | null;
  /**
   * `marker` = erwarteter Aufruf nach einem markierten Turn.
   * `unerwartet` = Aufruf ohne vorbereitete Pipeline. Sollte nie vorkommen; taucht
   * er auf, ist die Dashboard-Condition falsch konfiguriert (§6).
   */
  trigger: "marker" | "unerwartet";
  /** Groesse des Rueckgabewerts in Bytes, fuer die Akkumulationsfrage (§8). */
  bytes: number;
};

/** Ein gesendeter Userturn, fuer den Nachweis „3 clean + 2 dirty" (§8). */
export type SentTurn = {
  index: number;
  at: number;
  /** Wurde die Nachricht markiert hinausgeschickt? */
  marked: boolean;
  /** Die Revision im Marker, falls markiert. */
  revision: string | null;
  /** Hat das SDK die Nachricht angenommen? Ohne Verbindung `false`. */
  delivered: boolean;
  /**
   * Musste fuer diesen Turn erst eine neue Conversation aufgebaut werden?
   * Nur fuer den Rollover-Nachweis aus Auftrag 12 §6 (13–19).
   */
  reconnected?: boolean;
};

/**
 * Eine Zeile im Gespraechsverlauf — immer markerfrei. A tutor line is also free
 * of audio tags: its text is the result of `readIncomingMessage()` (order 56a).
 */
export type TranscriptEntry = {
  id: string;
  /**
   * `greeting` ist die einmalige lokale Erstbegruessung (Auftrag „einmalige
   * Begruessung"): sichtbar wie eine Tutor-Nachricht, aber nie an ElevenLabs
   * gesendet und nie Teil von `chat_history` — `isVisibleTurn()` in
   * `chat-history.ts` laesst nur `user`/`agent` durch, `greeting` faellt dort
   * ohne Sonderfall heraus.
   *
   * `notice` is a line of the client about the session itself (order 56: "voice
   * ended after N s of silence"). Shown in the chat, never sent, never part of
   * `chat_history` — it falls out of `isVisibleTurn()` the same way.
   */
  role: "user" | "agent" | "greeting" | "notice";
  text: string;
  at: number;
  /**
   * `failed`, wenn das SDK die Nachricht nicht angenommen hat (z. B. Abriss mitten
   * im Tippen). Die Frage bleibt sichtbar — sie verschwindet nicht unter der Hand.
   */
  state?: "final" | "failed";
};

export type AgentConnectionStatus = "disconnected" | "connecting" | "connected" | "error";
