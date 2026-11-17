/**
 * Format und Filterregeln von `chat_history` — Auftrag 12, §4.D und
 * Pflichtnachweis 15.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  HISTORY_MAX_CHARS,
  boundedHistory,
  omittedLine,
  serializeChatHistory,
} from "../src/features/tutor-agent/chat-history.ts";
import { buildMarkedMessage, type TranscriptEntry } from "../src/features/tutor-agent/contract.ts";

let counter = 0;
function entry(
  role: TranscriptEntry["role"],
  text: string,
  state: TranscriptEntry["state"] = "final",
): TranscriptEntry {
  counter += 1;
  return { id: `e${counter}`, role, text, at: counter, state };
}

test("leerer Verlauf ergibt einen leeren String — kein erfundener Platzhalter", () => {
  assert.equal(serializeChatHistory([]), "");
});

test("chronologisch, zwei Rollen, Leerzeile dazwischen", () => {
  const history = serializeChatHistory([
    entry("user", "Wie fange ich an?"),
    entry("agent", "Schau dir die linke Seite an."),
    entry("user", "Da steht 2x + 6."),
  ]);

  assert.equal(
    history,
    ["USER: Wie fange ich an?", "", "TUTOR: Schau dir die linke Seite an.", "", "USER: Da steht 2x + 6."].join(
      "\n",
    ),
  );
});

test("der Marker taucht nie auf — auch nicht, wenn er ins Transcript geriete", () => {
  const history = serializeChatHistory([
    entry("user", buildMarkedMessage("r3", "Wie geht es weiter?")),
  ]);
  assert.equal(history, "USER: Wie geht es weiter?");
  assert.ok(!history.includes("Revision"));
  // Auch die abgeloeste Schreibweise bleibt geprueft: taucht sie je wieder auf,
  // hat jemand zwei Marker-Fassungen nebeneinander im Umlauf.
  assert.ok(!history.includes("[[CTX:"));
});

test("gescheiterte Turns bleiben draussen", () => {
  const history = serializeChatHistory([
    entry("user", "Angekommen"),
    entry("user", "Nie angekommen", "failed"),
    entry("agent", "Antwort auf die erste"),
  ]);
  assert.ok(!history.includes("Nie angekommen"));
  assert.equal(history, "USER: Angekommen\n\nTUTOR: Antwort auf die erste");
});

test("technische Hinweise ohne Gespraechsrolle bleiben draussen", () => {
  const history = serializeChatHistory([
    { id: "s1", role: "system", text: "Sitzung gestartet.", at: 1 } as unknown as TranscriptEntry,
    entry("user", "Hallo"),
  ]);
  assert.ok(!history.includes("Sitzung gestartet"));
  assert.equal(history, "USER: Hallo");
});

test("die lokale Erstbegruessung bleibt draussen — sie ist kein Tutor-Turn", () => {
  const history = serializeChatHistory([
    entry("greeting", "Hallo! Ich bin dein Tutor."),
    entry("user", "Wie fange ich an?"),
  ]);
  assert.ok(!history.includes("Ich bin dein Tutor"));
  assert.equal(history, "USER: Wie fange ich an?");
});

test("leere und reine Whitespace-Nachrichten fallen heraus", () => {
  assert.equal(serializeChatHistory([entry("user", "   \n  "), entry("agent", "Da.")]), "TUTOR: Da.");
});

test("Zeilenumbrueche bleiben, Leerzeilen innerhalb einer Nachricht nicht", () => {
  const history = serializeChatHistory([
    entry("agent", "Schritt 1: minus 6\n\nSchritt 2: durch 2"),
    entry("user", "verstanden"),
  ]);
  assert.equal(history, "TUTOR: Schritt 1: minus 6\nSchritt 2: durch 2\n\nUSER: verstanden");

  /*
   * Der Grund fuer diese eine Normalisierung: die Leerzeile IST die
   * Eintragsgrenze. Bliebe sie im Nachrichtentext stehen, waere der Verlauf
   * nicht mehr eindeutig zu lesen — genau ein Eintrag wuerde zu zweien.
   */
  assert.equal(history.split("\n\n").length, 2);
});

test("below the bound nothing is cut — a long history goes out whole (order 12)", () => {
  const lang = Array.from({ length: 200 }, (_, index) =>
    entry(index % 2 === 0 ? "user" : "agent", `Nachricht ${index}`),
  );
  const history = serializeChatHistory(lang);
  assert.ok(history.length <= HISTORY_MAX_CHARS);
  assert.equal(history.split("\n\n").length, 200);
  assert.ok(history.includes("Nachricht 199"));
});

test("order 56: over the bound the oldest entries are dropped whole, and the first line says how many", () => {
  // Every entry is about 60 characters; 400 of them are far over HISTORY_MAX_CHARS.
  const lang = Array.from({ length: 400 }, (_, index) =>
    entry(index % 2 === 0 ? "user" : "agent", `Turn ${String(index).padStart(3, "0")}: ${"x".repeat(48)}`),
  );
  const history = serializeChatHistory(lang);
  assert.ok(history.length <= HISTORY_MAX_CHARS, `${history.length} > ${HISTORY_MAX_CHARS}`);
  const lines = history.split("\n\n");
  const omitted = /^\[(\d+) earlier messages omitted\]$/.exec(lines[0]);
  assert.ok(omitted, `the first line does not say what is missing: ${lines[0]}`);
  const count = Number(omitted[1]);
  assert.equal(lines.length - 1, 400 - count, "lines kept plus lines omitted are not all lines");
  // The newest stays, the oldest goes; nothing in the middle, and no line is cut.
  assert.ok(lines[lines.length - 1].endsWith(`Turn 399: ${"x".repeat(48)}`));
  assert.equal(lines[1], `${count % 2 === 0 ? "USER" : "TUTOR"}: Turn ${String(count).padStart(3, "0")}: ${"x".repeat(48)}`);
  assert.ok(!history.includes("Turn 000"));
  for (const line of lines.slice(1)) assert.ok(/^(USER|TUTOR): Turn \d{3}: x{48}$/.test(line), `a cut line: ${line}`);
  // One more character would not fit: the bound is used, not undershot by a whole entry.
  assert.ok(history.length + lines[1].length + 2 > HISTORY_MAX_CHARS, "an entry that would have fit was dropped");
});

test("the bound stands in one place, and the note is spelled there", () => {
  assert.equal(HISTORY_MAX_CHARS, 12_000);
  assert.equal(omittedLine(1), "[1 earlier message omitted]");
  assert.equal(omittedLine(7), "[7 earlier messages omitted]");
  // A single entry longer than the bound goes out whole, with the note — never cut inside.
  const huge = "y".repeat(HISTORY_MAX_CHARS + 100);
  const history = boundedHistory(["USER: first", `TUTOR: ${huge}`], HISTORY_MAX_CHARS);
  assert.equal(history, `${omittedLine(1)}\n\nTUTOR: ${huge}`);
  assert.equal(boundedHistory([], HISTORY_MAX_CHARS), "");
});

test("Formeln im Verlauf bleiben unveraendert", () => {
  const history = serializeChatHistory([entry("agent", "Setze $x = 4$ ein.")]);
  assert.equal(history, "TUTOR: Setze $x = 4$ ein.");
});
