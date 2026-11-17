/**
 * Audio tags out, mathematics untouched — order 56a §1.
 *
 * > Im Chat und in der Vorlesefunktion steht **kein Audio-Tag** des Agenten.
 * > […] **Nicht** entfernt werden mathematische Klammern wie `[a,b]`, `[0,1)`,
 * > `[x]`, `\left[`, Inhalte in `$…$` und Markdown-Links. Dafür gibt es Tests
 * > mit genau diesen Fällen.
 * >
 * > — order 56a, quoted, not translated
 *
 * Four questions, in this order:
 *
 *   1. the rule itself (`audio-tags.ts`): what goes, and what the text looks
 *      like afterwards;
 *   2. what stays — the cases of the order word for word, then the edge the
 *      rule draws on its own, then two properties over generated texts;
 *   3. the one gate (`readIncomingMessage`): the tutor's messages pass through
 *      the rule, the learner's do not;
 *   4. behind the gate: the same text in the chat's DOM, in `chat_history`, and
 *      in the body of the request to `POST /api/tutor/tts` — the real client
 *      call against a fake `fetch`, so "no tag in the TTS request" is read off
 *      the request, not off a variable.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createElement, type ComponentType, type ReactNode } from "react";

import { stripAudioTags } from "../src/features/tutor-agent/audio-tags.ts";
import { serializeChatHistory } from "../src/features/tutor-agent/chat-history.ts";
import { buildMarkedMessage, readIncomingMessage, type TranscriptEntry } from "../src/features/tutor-agent/contract.ts";
import { createReadAloud } from "../src/features/tutor-agent/readAloud.ts";
import { TUTOR_TTS_PATH } from "../src/features/oracle/contract.ts";
import { createOracleClient } from "../src/features/oracle/oracle-client.ts";
import type { TutorChatPort } from "../src/features/tutor-chat/contract.ts";
import { loadTsx, renderDom } from "./dom.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const code = (path: string) =>
  readFileSync(join(root, path), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");

function generator(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let value = state;
    value = Math.imul(value ^ (value >>> 15), value | 1);
    value ^= value + Math.imul(value ^ (value >>> 7), value | 61);
    return ((value ^ (value >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * Tags as the voice model writes them: the two seen in the browser run of
 * 2026-10-04 (report 56 §9.2: `[slow]`, `[happy]`), the one of the run of
 * 2026-10-05 (report 56a: "[friendly] Hey there, are you still there?"), the
 * two the order names (`[laughs]`, `[whispers]`), and others of the same
 * family, one to four words.
 */
const TAGS = [
  "[happy]",
  "[slow]",
  "[friendly]",
  "[laughs]",
  "[whispers]",
  "[sighs]",
  "[excited]",
  "[curious]",
  "[sarcastic]",
  "[exhales]",
  "[chuckles]",
  "[pause]",
  "[laughs harder]",
  "[starts laughing]",
  "[short pause]",
  "[clears throat]",
  "[rapid-fire]",
  "[sigh of relief]",
  "[speaking very slowly now]",
];

/** A tag-shaped bracket anywhere in a text — what must not be left where the learner reads. */
const TAG_SHAPED = /\[[a-z]{4,}(?:[ -][a-z]{2,}){0,3}\]/;

// --- 1. What goes ---------------------------------------------------------------------

test("order 56a: every audio tag goes — alone, at the start, in the middle, at the end of a sentence", () => {
  for (const tag of TAGS) {
    assert.equal(stripAudioTags(tag), "", tag);
    assert.equal(stripAudioTags(`${tag} Are you still there?`), "Are you still there?", tag);
    assert.equal(stripAudioTags(`You typically use ${tag} x.`), "You typically use x.", tag);
    assert.equal(stripAudioTags(`That is right! ${tag}`), "That is right!", tag);
    assert.equal(stripAudioTags(`That is right ${tag}.`), "That is right.", tag);
  }
  // The floor of this loop: it ran over the tags that were seen, and over ones of several words.
  for (const seen of ["[happy]", "[slow]", "[friendly]", "[laughs]", "[whispers]"]) assert.ok(TAGS.includes(seen), seen);
  assert.ok(TAGS.filter((tag) => tag.includes(" ")).length >= 5);
  assert.ok(TAGS.every((tag) => TAG_SHAPED.test(tag)), "the search pattern of this file does not know its own tags");
});

test("order 56a: the two sentences of the browser run, and what is left of the blanks around a tag", () => {
  const cases: [string, string][] = [
    // Report 56 §6.3 and §6.5, as the chat showed them.
    ["You typically use [slow] x.", "You typically use x."],
    ["Are you still there? Feel free to ask [happy] any questions …", "Are you still there? Feel free to ask any questions …"],
    // Report 56a §6: the platform's transcript on the left, the chat on the right.
    ["[friendly] Hey there, are you still there? Let me know if you are ready to continue!", "Hey there, are you still there? Let me know if you are ready to continue!"],
    // One blank where there were two; none before a closing mark.
    ["Well [sighs], let us try again.", "Well, let us try again."],
    ["First [happy] and [slow] second", "First and second"],
    ["(quietly [whispers]) yes", "(quietly) yes"],
    // Tags in a row, with and without a blank between them.
    ["[excited][laughs] Yes!", "Yes!"],
    ["[excited] [laughs] Yes!", "Yes!"],
    ["Yes! [excited] [laughs]", "Yes!"],
    // A tag alone on its line takes the line with it; the other lines keep their breaks.
    ["Good.\n[short pause]\nNow the next step.", "Good.\nNow the next step."],
    ["Good.\r\n[short pause]\r\nNow the next step.", "Good.\r\nNow the next step."],
    ["Hello\n[laughs]", "Hello"],
    ["[laughs]\nHello", "Hello"],
    ["Line one [happy]\nLine two", "Line one\nLine two"],
    // Nothing else of the text moves: indentation, lists, double blanks elsewhere.
    ["- one\n  - [happy] two  three", "- one\n  - two  three"],
    // A tag next to mathematics: the tag goes, the formula is the same to the character.
    ["So [happy] $x \\in [a,b]$ holds.", "So $x \\in [a,b]$ holds."],
    ["[slow] $$\\left[ \\frac{x^2}{2} \\right]_0^1$$", "$$\\left[ \\frac{x^2}{2} \\right]_0^1$$"],
  ];
  for (const [raw, expected] of cases) assert.equal(stripAudioTags(raw), expected, JSON.stringify(raw));
});

// --- 2. What stays --------------------------------------------------------------------

/** The cases the order names, each in a sentence a tutor could write. */
const ORDER_CASES: Record<string, string[]> = {
  "[a,b]": ["The interval [a,b] is closed.", "[a,b]", "Take $f$ on [a, b] first."],
  "[0,1)": ["On [0,1) the function is continuous.", "[0,1)", "x lies in [0, 1) or in (1, 2]."],
  "[x]": ["The floor [x] of x.", "[x]", "Write [x] for the class of x, and [y] for that of y."],
  "\\left[": [
    "\\left[ x^2 \\right]_0^1",
    "\\left[ a + b \\right]",
    "$\\left[ \\frac{x^3}{3} \\right]_0^2$",
    // Tag-shaped behind the command, and still the command's bracket.
    "\\left[slow\\right]",
    "\\left[slow]",
    "\\bigl[happy\\bigr]",
  ],
  "content of $…$": [
    "$[slow]$",
    "the set $[happy]$ of all happy numbers",
    "$\\text{[whispers]}$",
    "$x \\in [laughs] \\cup [a,b]$",
    "$$[slow]$$",
    "$$\n[laughs]\n$$",
    "$a$ and $[slow]$ and $b$",
  ],
  "Markdown links": [
    "[click here](https://example.org)",
    "See [the rule](https://example.org/rule) again.",
    "[happy](https://example.org)",
    "[slow](#steps)",
    "![diagram](pic.png)",
    "![laughs](pic.png)",
  ],
};

test("order 56a: the mathematical brackets the order names stay, character for character — [a,b], [0,1), [x], \\left[, the content of $…$, Markdown links", () => {
  assert.deepEqual(Object.keys(ORDER_CASES), ["[a,b]", "[0,1)", "[x]", "\\left[", "content of $…$", "Markdown links"]);
  for (const [name, texts] of Object.entries(ORDER_CASES)) {
    assert.ok(texts.length >= 3, name);
    for (const text of texts) assert.equal(stripAudioTags(text), text, `${name}: ${JSON.stringify(text)}`);
  }
  // Each case, next to a real tag in the same sentence: the tag goes, the case stays.
  for (const [name, texts] of Object.entries(ORDER_CASES)) {
    for (const text of texts) {
      assert.equal(stripAudioTags(`[happy] ${text} [slow]`), text, `${name}: ${JSON.stringify(text)}`);
    }
  }
});

test("order 56a: where a bracket could be mathematics by its shape, it stays — the edge the rule draws", () => {
  const stays = [
    // A single letter is a variable or a label, never a word.
    "[y]",
    "[a b]",
    "[case a]",
    "[part b]",
    "[sinh x]",
    "- [x] done",
    "- [ ] open",
    // Digits, commas, operators; a hyphen between single letters is a minus.
    "[2x+1]",
    "[a-b]",
    "[n-k]",
    "[x_1]",
    "[G:H]",
    "[1]",
    "[a;b]",
    "[alpha+beta]",
    // Capitals: a segment, an area, a label.
    "[AB]",
    "[ABC]",
    "[ABCD]",
    "[Hint]",
    "[Step two]",
    // Units and function names are shorter than a tag's first word.
    "[kg]",
    "[cm]",
    "[mol]",
    "[rad]",
    "[sin]",
    "[max]",
    "[min]",
    "[gcd]",
    // Letters that are not a–z.
    "[αβγδ]",
    "[über]",
    // The bracket belongs to what stands before it.
    "f[slow]",
    "list[index]",
    "A[happy]",
    "x2[slow]",
    "\\sqrt[three]{x}",
    "\\[slow\\]",
    "\\[ [slow] \\]",
    "\\( [slow] \\)",
    // Not the shape of a tag: blanks at the edge, two blanks, five words, other characters.
    "[ slow]",
    "[slow ]",
    "[slow  motion]",
    "[one two three four five]",
    "[happy!]",
    "[it's]",
    "[^note]",
    "[slow",
    "slow]",
    "[]",
    // Code is shown as it is.
    "`[slow]`",
    "``[happy] `x` ``",
    "```\n[laughs]\n```",
    "```\n[laughs] and no closing fence",
    // A dollar sign without a partner is a dollar sign — but an escaped one opens nothing either way.
    "\\$[x]\\$",
  ];
  for (const text of stays) {
    assert.equal(stripAudioTags(text), text, JSON.stringify(text));
    assert.equal(stripAudioTags(`Look: ${text} — right?`), `Look: ${text} — right?`, JSON.stringify(text));
  }
  // The price of the edge, said out loud: a three-letter tag has the shape of [sin] and [max] and stays.
  for (const short of ["[sad]", "[woo]", "[awe]"]) assert.equal(stripAudioTags(`${short} Oh.`), `${short} Oh.`, short);
  // And the other side of the edge: a lone dollar sign protects nothing, a closed pair does.
  assert.equal(stripAudioTags("It costs $5 [laughs] today."), "It costs $5 today.");
  assert.equal(stripAudioTags("It costs \\$5 [laughs] and \\$6."), "It costs \\$5 and \\$6.");
  assert.equal(stripAudioTags("From $5 [laughs] to $6."), "From $5 [laughs] to $6.");
  // An inline span does not reach across a blank line: these are two dollar signs in two paragraphs.
  assert.equal(stripAudioTags("It costs $5.\n\n[happy] And that one $6."), "It costs $5.\n\nAnd that one $6.");
});

/** Fragments no rule may touch: mathematics, code, links, and brackets that are not tags. */
const KEPT = [
  "$[slow]$",
  "$x \\in [a,b]$",
  "$$[happy]$$",
  "$\\left[ x \\right]_0^1$",
  "$\\text{[whispers]}$",
  "`[laughs]`",
  "\\([whispers]\\)",
  "\\[ [sighs] \\]",
  "[a,b]",
  "[0,1)",
  "[x]",
  "[AB]",
  "[kg]",
  "[sin]",
  "[2x+1]",
  "[case a]",
  "[text](https://example.org)",
  "[happy](https://example.org)",
  "f[slow]",
  "\\left[slow\\right]",
];
const WORDS = ["Look", "at", "the", "left", "side", "of", "x", "and", "then", "2x+1", "=", "7.", "Why?", "(so)", "—", "3,5"];
const GAPS = [" ", " ", " ", "  ", "\n", "\n\n", " \n"];

test("order 56a, property: over 500 generated replies, exactly the tags go — every formula, link and bracket is there afterwards, to the character", () => {
  let tags = 0;
  let kept = 0;
  let adjacent = 0;
  for (let seed = 1; seed <= 500; seed += 1) {
    const random = generator(seed);
    const pick = <T,>(list: readonly T[]): T => list[Math.floor(random() * list.length)];
    const parts: { text: string; kind: "tag" | "kept" | "word" }[] = [];
    const length = 3 + Math.floor(random() * 14);
    for (let index = 0; index < length; index += 1) {
      const roll = random();
      if (roll < 0.3) parts.push({ text: pick(TAGS), kind: "tag" });
      else if (roll < 0.65) parts.push({ text: pick(KEPT), kind: "kept" });
      else parts.push({ text: pick(WORDS), kind: "word" });
    }
    let raw = "";
    parts.forEach((part, index) => {
      // Two tags may stand directly next to each other; everything else is held apart.
      const before = parts[index - 1];
      const glued = index > 0 && part.kind === "tag" && before.kind === "tag" && random() < 0.3;
      if (glued) adjacent += 1;
      raw += (index === 0 || glued ? "" : pick(GAPS)) + part.text;
    });

    const out = stripAudioTags(raw);
    const where = `seed ${seed}: ${JSON.stringify(raw)} → ${JSON.stringify(out)}`;
    const dense = (text: string) => text.replace(/\s+/g, "");

    // Exactly the tags went, and blanks: the rest is the same text, in the same order.
    assert.equal(dense(out), dense(parts.filter((part) => part.kind !== "tag").map((part) => part.text).join("")), where);

    // Every kept fragment stands there afterwards as often as before, unchanged.
    for (const fragment of new Set(parts.filter((part) => part.kind === "kept").map((part) => part.text))) {
      assert.equal(out.split(fragment).length, raw.split(fragment).length, `${fragment} — ${where}`);
    }

    // No tag is left where the learner reads: with the kept fragments taken out, nothing tag-shaped remains.
    let plain = out;
    for (const fragment of [...KEPT].sort((a, b) => b.length - a.length)) plain = plain.split(fragment).join("§");
    assert.ok(!TAG_SHAPED.test(plain), `a tag is left: ${where}`);

    // Stripping again changes nothing; and no blank was added anywhere.
    assert.equal(stripAudioTags(out), out, where);
    assert.ok(out.length <= raw.length, where);

    tags += parts.filter((part) => part.kind === "tag").length;
    kept += parts.filter((part) => part.kind === "kept").length;
  }
  assert.ok(tags >= 1000, `only ${tags} tags`);
  assert.ok(kept >= 1000, `only ${kept} kept fragments`);
  assert.ok(adjacent >= 50, `only ${adjacent} tags directly next to another`);
});

test("order 56a, property: over 3000 random strings, nothing but lower-case letters, brackets, hyphens and blanks ever goes", () => {
  // Whole tags, halves of tags, the letters a tag is made of — and the characters around which the rule decides.
  const ALPHABET = [
    ...["[slow]", "[happy]", "[laughs harder]", "[rapid-fire]", "[slow", "happy]", "[", "]"],
    ...["slow", "happy", "laughs", "of", "a", "x", "A", "1", "-", ",", "+"],
    ...["$", "$", "$$", "\\", "(", ")", "`", " ", " ", " ", "\n", "\n\n"],
  ];
  let changed = 0;
  for (let seed = 1; seed <= 3000; seed += 1) {
    const random = generator(seed * 7919);
    let raw = "";
    const length = 1 + Math.floor(random() * 24);
    for (let index = 0; index < length; index += 1) raw += ALPHABET[Math.floor(random() * ALPHABET.length)];

    const out = stripAudioTags(raw);
    const where = `seed ${seed}: ${JSON.stringify(raw)} → ${JSON.stringify(out)}`;
    // Digits, operators, capitals, commas, dollars, backslashes, parentheses, backticks: all there, in order.
    const hard = (text: string) => text.replace(/[a-z[\]\- \t\r\n]/g, "");
    assert.equal(hard(out), hard(raw), where);
    // What is left is the text in its order: `out` is `raw` with characters taken out, none added, none moved.
    let at = 0;
    for (const char of out) {
      at = raw.indexOf(char, at);
      assert.ok(at >= 0, where);
      at += 1;
    }
    // Brackets go in pairs — a tag — or not at all.
    const count = (text: string, char: string) => text.split(char).length - 1;
    assert.equal(count(raw, "[") - count(out, "["), count(raw, "]") - count(out, "]"), where);
    assert.equal(stripAudioTags(out), out, where);
    if (out !== raw) changed += 1;
  }
  assert.ok(changed >= 1000, `only ${changed} strings held a tag — the property looked at too little`);
});

// --- 3. The one gate ------------------------------------------------------------------

test("order 56a: the gate — a tutor message loses its tags, the learner's text keeps its brackets, the marker goes from both", () => {
  assert.equal(readIncomingMessage("You typically use [slow] x.", "agent"), "You typically use x.");
  assert.equal(readIncomingMessage("[happy] The interval [a,b] is right.", "agent"), "The interval [a,b] is right.");
  // What the learner typed or said is theirs: tag-shaped or not, it stays.
  assert.equal(readIncomingMessage("Is the answer [blank] or [slow]?", "user"), "Is the answer [blank] or [slow]?");
  // The marker of order 11, as before, for either role.
  assert.equal(readIncomingMessage(buildMarkedMessage("r3", "Is [slow] right?"), "user"), "Is [slow] right?");
  assert.equal(readIncomingMessage(buildMarkedMessage("r3", "[laughs] Yes."), "agent"), "Yes.");
  // A message of tags and nothing else is empty — the hook makes no bubble of it.
  assert.equal(readIncomingMessage("[laughs] [sighs]", "agent").trim(), "");
});

test("order 56a: one place — the hook reads every platform message through the gate, and nothing else strips or keeps tutor text", () => {
  const hook = code("src/features/tutor-agent/useTutorAgent.ts");
  // Exactly one call, on the raw arguments of the SDK's onMessage.
  assert.equal(hook.split("readIncomingMessage(").length - 1, 1, "the gate is not called exactly once");
  assert.ok(hook.includes("const text = readIncomingMessage(message, role);"), "the gate does not get the SDK's message and role");
  // No way around it: in the handler the raw message is named twice — as its parameter and as the gate's argument.
  const handler = hook.slice(hook.indexOf("onMessage: ({ message, role }) => {"), hook.indexOf("const startSessionRef"));
  assert.ok(handler.includes("setTranscript("), "the handler of the SDK's messages was not found");
  assert.equal(handler.split(/\bmessage\b/).length - 1, 2, "the raw message is used somewhere besides the gate");
  assert.ok(!hook.includes("stripContextMarker(") && !hook.includes("stripAudioTags("), "the hook strips on its own, beside the gate");
  // One place makes a tutor entry, and it stores the gate's result.
  assert.equal(hook.split('"agent", text,').length - 1, 1, "a tutor entry is made elsewhere or with another text");
  assert.ok(hook.includes('{ id: nextId(), role: role === "user" ? "user" : "agent", text, at: Date.now() }'));
  // An empty tutor message makes no entry.
  assert.ok(hook.includes('if (role === "agent" && text.trim() === "") return;'), "a tutor message of tags alone becomes an empty bubble");
  // Read-aloud takes the entry's text, the chat's port too; neither has a text of its own.
  assert.ok(hook.includes("await readAloud.speak(messageId, entry.text);"), "read-aloud does not speak the transcript's text");
  assert.equal(hook.split("synthesizeSpeech(").length - 1, 1);
  const port = code("src/features/tutor-chat/elevenLabsTutorPort.ts");
  assert.ok(port.includes("content: entry.text,"), "the chat does not show the transcript's text");
  // The rule itself lives in one module and is called from one function.
  const gate = code("src/features/tutor-agent/contract.ts");
  assert.equal(gate.split("stripAudioTags(").length - 1, 1);
  for (const file of ["chat-history.ts", "readAloud.ts", "readAloudPlayer.ts", "turnPipeline.ts", "tutorSession.ts", "voiceMode.ts"]) {
    assert.ok(!code(`src/features/tutor-agent/${file}`).includes("stripAudioTags"), `${file} strips tags on its own`);
  }
});

// --- 4. Behind the gate: the chat, chat_history, the TTS request ------------------------

/** Replies as the voice model sends them, each with tags and with brackets that are none. */
const RAW_REPLIES = [
  "You typically use [slow] x.",
  "[happy] Are you still there? Feel free to ask any questions.",
  "Yes! [laughs] The interval [a,b] is closed and [0,1) is not. [whispers] Look at [x].",
  "[excited] Then $\\left[ \\frac{x^2}{2} \\right]_0^1 = \\frac{1}{2}$ — see [the rule](https://example.org/rule). [short pause]",
];

let entryCounter = 0;
/** A transcript line the way the hook makes one: its text is the gate's result. */
function tutorEntry(raw: string): TranscriptEntry {
  entryCounter += 1;
  return { id: `a${entryCounter}`, role: "agent", text: readIncomingMessage(raw, "agent"), at: entryCounter };
}

test("order 56a: no tag reaches POST /api/tutor/tts — read off the request the client sends", async () => {
  const requests: { url: string; method: string; body: string }[] = [];
  const oracle = createOracleClient({
    baseUrl: "http://host.test",
    fetchImpl: async (url, init) => {
      requests.push({ url, method: init?.method ?? "GET", body: String(init?.body) });
      return new Response(JSON.stringify({ mediaType: "audio/mpeg", audio: "SUQz" }));
    },
  });
  const aloud = createReadAloud({
    synthesize: (text) => oracle.synthesizeSpeech(text),
    createPlayer: () => ({ player: { play: async () => undefined, stop: () => undefined }, release: () => undefined }),
  });

  const transcript = RAW_REPLIES.map(tutorEntry);
  for (const entry of transcript) await aloud.speak(entry.id, entry.text); // as the hook's `speak` does

  assert.equal(requests.length, RAW_REPLIES.length);
  const spoken = requests.map((request) => {
    assert.equal(request.method, "POST");
    assert.equal(request.url, `http://host.test${TUTOR_TTS_PATH}`);
    const body = JSON.parse(request.body) as Record<string, unknown>;
    assert.deepEqual(Object.keys(body), ["text"]);
    return String(body.text);
  });
  for (const [index, text] of spoken.entries()) {
    const where = `${JSON.stringify(RAW_REPLIES[index])} → ${JSON.stringify(text)}`;
    for (const tag of TAGS) assert.ok(!text.includes(tag), `the TTS request carries ${tag}: ${where}`);
    assert.ok(!/\[(?:happy|slow|laughs|whispers|excited|short pause)\]/.test(text), `a tag in the TTS request: ${where}`);
  }
  // The raw replies did carry tags — otherwise the lines above looked at nothing.
  assert.ok(RAW_REPLIES.every((raw) => TAGS.some((tag) => raw.includes(tag))));
  // And the mathematics is in the request as the tutor wrote it.
  assert.equal(spoken[0], "You typically use x.");
  assert.equal(spoken[2], "Yes! The interval [a,b] is closed and [0,1) is not. Look at [x].");
  assert.equal(spoken[3], "Then $\\left[ \\frac{x^2}{2} \\right]_0^1 = \\frac{1}{2}$ — see [the rule](https://example.org/rule).");
});

test("order 56a: chat_history gets the cleaned text — the tutor's next session reads no tag of its own", () => {
  const transcript: TranscriptEntry[] = [
    { id: "u1", role: "user", text: readIncomingMessage("Which letter? Is it [blank]?", "user"), at: 1 },
    ...RAW_REPLIES.map(tutorEntry),
  ];
  const history = serializeChatHistory(transcript);
  for (const tag of TAGS) assert.ok(!history.includes(tag), `chat_history carries ${tag}`);
  assert.equal(
    history,
    [
      "USER: Which letter? Is it [blank]?",
      "TUTOR: You typically use x.",
      "TUTOR: Are you still there? Feel free to ask any questions.",
      "TUTOR: Yes! The interval [a,b] is closed and [0,1) is not. Look at [x].",
      "TUTOR: Then $\\left[ \\frac{x^2}{2} \\right]_0^1 = \\frac{1}{2}$ — see [the rule](https://example.org/rule).",
    ].join("\n\n"),
  );
});

const { LanguageProvider } = await loadTsx<{ LanguageProvider: ComponentType<{ children: ReactNode }> }>("src/lib/LanguageProvider.tsx");
const { TutorChatThread } = await loadTsx<{ TutorChatThread: ComponentType<{ port: TutorChatPort }> }>(
  "src/features/tutor-chat/TutorChatThread.tsx",
);

test("order 56a: the chat's DOM shows no tag — and shows the brackets that are mathematics", () => {
  const transcript = RAW_REPLIES.map(tutorEntry);
  const port: TutorChatPort = {
    status: "connected",
    isTutorSpeaking: false,
    // As `elevenLabsTutorPort.ts` maps a transcript entry.
    messages: transcript.map((entry) => ({ id: entry.id, role: "assistant", content: entry.text, createdAt: entry.at, state: "final" })),
    context: { revision: "r1", status: "ready" },
    connect: async () => undefined,
    disconnect: async () => undefined,
    sendText: async () => undefined,
    mode: "voice",
    switching: null,
    startVoice: async () => undefined,
    endVoice: async () => undefined,
    readAloud: { activeId: null, phase: null, failed: false, speak: async () => undefined, stop: () => undefined },
  };
  const html = renderDom(createElement(LanguageProvider, null, createElement(TutorChatThread, { port })));
  // The replies are on the page …
  assert.ok(html.includes("You typically use x."), html);
  assert.ok(html.includes("Are you still there?"));
  // … no tag is, in any of its spellings …
  for (const tag of TAGS) assert.ok(!html.includes(tag), `the chat shows ${tag}`);
  assert.ok(!/\[(?:happy|slow|laughs|whispers|excited|short pause)\]/.test(html), "the chat shows a tag");
  // … and the brackets of the mathematics are: as text, and inside the formula KaTeX drew.
  assert.ok(html.includes("The interval [a,b] is closed and [0,1) is not."), html);
  assert.ok(html.includes("Look at [x]."));
  assert.ok(html.includes("\\left[ \\frac{x^2}{2} \\right]_0^1"), "the formula's source is not in the DOM");
});
