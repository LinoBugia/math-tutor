/**
 * Die Produkt-Chat-History als `chat_history` — Auftrag 12, §4.D.
 *
 * Der Hintergrund in einem Satz: eine ElevenLabs-Conversation ist zeitlich
 * begrenzt, die Unterhaltung mit der Schuelerin ist es nicht. Endet die eine,
 * bleibt die andere stehen; beim naechsten Senden startet eine neue Conversation
 * und bekommt den bisherigen Verlauf als **fuenfte** Initialisierungsvariable mit.
 *
 * **Bewusst ohne Import und ohne React.** Das Format ist eine Vertragsfrage, kein
 * Renderdetail — und so ist es im Node-Testlauf nachweisbar.
 *
 * ## Das Format (v1)
 *
 * Deterministischer Klartext, chronologisch, zwei Rollen:
 *
 * ```text
 * USER: Wie fange ich an?
 *
 * TUTOR: Schau dir die linke Seite an. Was steht dort?
 *
 * USER: 2x + 6
 * ```
 *
 * Ein Eintrag je Nachricht, Eintraege durch eine Leerzeile getrennt. Mehrzeilige
 * Nachrichten behalten ihre Zeilenumbrueche — die Leerzeile zwischen Eintraegen
 * bleibt die Trennung, weil Nachrichtentexte selbst keine Leerzeile enthalten
 * duerfen (sie werden dafuer normalisiert, siehe unten).
 *
 * ## Was NICHT hineingehoert (Auftrag §4.D)
 *
 * - der interne Marker `Revision N:` — er steht ohnehin nie im Transcript, wird
 *   hier aber ein zweites Mal abgestreift: diese Datei ist die letzte Station vor
 *   der Leitung, und eine zweite Sicherung kostet nichts;
 * - Tool-Aufrufe und Tool-Rueckgaben — sie sind Protokoll, nicht Gespraech;
 * - technische System- und Fehlermeldungen;
 * - gescheiterte Turns (`state: "failed"`) — was nie ankam, ist nicht Teil des
 *   Gespraechs, und der Tutor darf sich nicht auf eine Antwort berufen, die er
 *   nie gegeben hat;
 * - unvollstaendige Streaming-Fragmente;
 * - die lokale Erstbegruessung (`role: "greeting"`, siehe `contract.ts`) — sie
 *   ist ein Client-Text, den der Tutor nie gesagt hat. Wuerde sie mitgehen, hielte
 *   der Tutor sie faelschlich fuer die eigene erste Aeusserung.
 *
 * ## What v1 did not do, and what order 56 adds: one bound, cut honestly
 *
 * v1 sent every history whole — order 12 left compression to a tuning order
 * with real histories. Order 56 makes the history travel on **every** change of
 * mode, so the bound can no longer wait: `HISTORY_MAX_CHARS` is the one place
 * it stands. When the serialized history is longer, the **oldest** entries are
 * dropped whole, never a message in the middle, and the first line says how
 * many are missing — the tutor is told that there was more, not shown a text
 * that silently begins later. No summary, no token heuristic: a count of
 * characters is the only measure the client has that does not guess.
 *
 * Why 12 000 characters: that is roughly 3 000 tokens of English and formula
 * text — far below the context of the agent's model, but it is sent again with
 * every start and read again by the LLM with every turn (`chat_history` stands
 * in the prompt), so it is a cost per turn, not per session. In the measurement
 * of 2026-10-04 (report 56) a six-turn tutoring exchange was about 900
 * characters; 12 000 holds the better part of an hour of chat before anything
 * is cut.
 */
import { stripContextMarker, type TranscriptEntry } from "./contract";

/** Die Rollenbezeichner auf der Leitung. Stehen nur hier. */
export const HISTORY_ROLE_USER = "USER";
export const HISTORY_ROLE_TUTOR = "TUTOR";

/** Der Name der Dynamic Variable im Dashboard. Muss dort genauso heissen. */
export const CHAT_HISTORY_VARIABLE = "chat_history";

/** The bound of the serialized history, in characters — the one place it stands (order 56 §2.3). */
export const HISTORY_MAX_CHARS = 12_000;

/** The first line of a cut history: how many of the oldest entries are missing. */
export function omittedLine(count: number): string {
  return `[${count} earlier ${count === 1 ? "message" : "messages"} omitted]`;
}

/**
 * Normalisiert eine Nachricht auf eine Form, die das Trennzeichen nicht bricht.
 *
 * Zeilenumbrueche innerhalb einer Nachricht bleiben erhalten — eine Antwort mit
 * Aufzaehlung soll auch als Aufzaehlung wieder gelesen werden. Eine **Leerzeile**
 * innerhalb einer Nachricht wuerde dagegen wie eine Eintragsgrenze aussehen; drei
 * aufeinanderfolgende Umbrueche werden deshalb auf einen einzigen eingedampft.
 * Das ist der einzige Eingriff in den Text.
 */
function normalizeBody(text: string): string {
  return text.replace(/\r\n/g, "\n").replace(/\n\s*\n+/g, "\n").trim();
}

/**
 * Was ueberhaupt in den Verlauf darf.
 *
 * Die Pruefung ist absichtlich streng und nicht „alles ausser system": kommt
 * spaeter eine weitere Rolle oder ein weiterer Zustand hinzu, faellt sie hier
 * heraus statt stillschweigend auf der Leitung zu landen.
 */
function isVisibleTurn(entry: TranscriptEntry): boolean {
  if (entry.role !== "user" && entry.role !== "agent") return false;
  if (entry.state === "failed") return false;
  return normalizeBody(stripContextMarker(entry.text)).length > 0;
}

/**
 * Serialisiert den sichtbaren Verlauf.
 *
 * Leerer Verlauf ergibt einen leeren String — und der ist das Signal des
 * Aufrufers, dass es nichts zu uebergeben gibt. Es wird kein Platzhalter
 * erfunden: ein Tutor, der „(kein bisheriger Verlauf)" im Prompt stehen hat,
 * kann das als Gespraechsinhalt missverstehen.
 */
export function serializeChatHistory(entries: readonly TranscriptEntry[]): string {
  const lines = entries.filter(isVisibleTurn).map((entry) => {
    const role = entry.role === "user" ? HISTORY_ROLE_USER : HISTORY_ROLE_TUTOR;
    return `${role}: ${normalizeBody(stripContextMarker(entry.text))}`;
  });
  return boundedHistory(lines, HISTORY_MAX_CHARS);
}

/**
 * Join the lines; when the result would be longer than the bound, drop the
 * oldest lines whole until it fits — the first line then counts what is missing.
 * A single line longer than the bound goes out alone and uncut: cutting inside
 * a message would hand the tutor half a sentence as if it were whole.
 */
export function boundedHistory(lines: readonly string[], maxChars: number): string {
  const whole = lines.join("\n\n");
  if (whole.length <= maxChars) return whole;
  for (let from = 1; from < lines.length; from += 1) {
    const text = `${omittedLine(from)}\n\n${lines.slice(from).join("\n\n")}`;
    if (text.length <= maxChars) return text;
  }
  // Even the newest line alone is over the bound: it goes out whole, with the note.
  return `${omittedLine(lines.length - 1)}\n\n${lines[lines.length - 1]}`;
}
