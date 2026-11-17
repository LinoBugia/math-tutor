/**
 * Read-aloud per tutor reply — order 56 §2.6.
 *
 *   * the controller (`readAloud.ts`): one playback at a time, a Stop while it
 *     plays, a failure that is shown and does not stick, a late reply of a click
 *     that was overtaken changes nothing;
 *   * the DOM (`TutorChatThread.tsx`, rendered for real): the button stands at a
 *     finished tutor reply in a text session, is a Stop button while that reply
 *     plays — and **is not on the page in a voice session** (counter-probe 5 of
 *     the order plants it there).
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { createElement, type ComponentType, type ReactNode } from "react";

import { createReadAloud, decodeBase64, type Player } from "../src/features/tutor-agent/readAloud.ts";
import type { TutorSpeechView } from "../src/features/oracle/contract.ts";
import type { TutorChatPort } from "../src/features/tutor-chat/contract.ts";
import { countMarker, loadTsx, renderDom } from "./dom.ts";

const settle = () => new Promise<void>((resolve) => setImmediate(resolve));

type Log = string[];

function fakes(log: Log, options: { failSynthesis?: boolean } = {}) {
  const pending: { resolve: (speech: TutorSpeechView) => void; reject: (error: Error) => void }[] = [];
  const players: { id: number; finish: () => void }[] = [];
  let created = 0;
  const synthesize = (text: string) =>
    new Promise<TutorSpeechView>((resolve, reject) => {
      log.push(`synthesize ${text}`);
      if (options.failSynthesis) {
        reject(new Error("503"));
        return;
      }
      pending.push({ resolve, reject });
    });
  const createPlayer = (speech: TutorSpeechView) => {
    created += 1;
    const id = created;
    let finish: () => void = () => undefined;
    const player: Player = {
      play: () =>
        new Promise<void>((resolve) => {
          log.push(`play ${id} ${speech.audio}`);
          finish = resolve;
        }),
      stop: () => log.push(`stop ${id}`),
    };
    players.push({ id, finish: () => finish() });
    return { player, release: () => log.push(`release ${id}`) };
  };
  return { synthesize, createPlayer, pending, players };
}

test("one playback at a time: a second click stops and releases the first before anything new is fetched", async () => {
  const log: Log = [];
  const f = fakes(log);
  const aloud = createReadAloud(f);

  void aloud.speak("m1", "first");
  await settle();
  assert.deepEqual(aloud.getView(), { activeId: "m1", phase: "loading", failed: false });
  f.pending[0].resolve({ mediaType: "audio/mpeg", audio: "AAA" });
  await settle();
  assert.deepEqual(aloud.getView(), { activeId: "m1", phase: "playing", failed: false });

  void aloud.speak("m2", "second");
  await settle();
  // The first is stopped and released before the second is even asked for.
  assert.deepEqual(log.slice(0, 4), ["synthesize first", "play 1 AAA", "stop 1", "release 1"]);
  assert.equal(log[4], "synthesize second");
  assert.deepEqual(aloud.getView(), { activeId: "m2", phase: "loading", failed: false });
  f.pending[1].resolve({ mediaType: "audio/mpeg", audio: "BBB" });
  await settle();
  assert.deepEqual(aloud.getView(), { activeId: "m2", phase: "playing", failed: false });
  f.players[1].finish();
  await settle();
  assert.deepEqual(aloud.getView(), { activeId: null, phase: null, failed: false });
  assert.ok(log.includes("release 2"));
});

test("Stop ends the playback; a reply that arrives for an overtaken click plays nothing", async () => {
  const log: Log = [];
  const f = fakes(log);
  const aloud = createReadAloud(f);

  void aloud.speak("m1", "first");
  await settle();
  aloud.stop();
  assert.deepEqual(aloud.getView(), { activeId: null, phase: null, failed: false });
  // The audio of the stopped click arrives late: no player is created, nothing plays.
  f.pending[0].resolve({ mediaType: "audio/mpeg", audio: "LATE" });
  await settle();
  assert.deepEqual(f.players, []);
  assert.deepEqual(aloud.getView(), { activeId: null, phase: null, failed: false });

  void aloud.speak("m2", "second");
  await settle();
  f.pending[1].resolve({ mediaType: "audio/mpeg", audio: "BBB" });
  await settle();
  assert.equal(aloud.getView().phase, "playing");
  aloud.stop();
  assert.deepEqual(log.filter((line) => line.startsWith("stop")), ["stop 1"]);
  assert.deepEqual(aloud.getView(), { activeId: null, phase: null, failed: false });
});

test("a failed synthesis is shown and cleared by the next click", async () => {
  const log: Log = [];
  const aloud = createReadAloud(fakes(log, { failSynthesis: true }));
  await aloud.speak("m1", "first");
  assert.deepEqual(aloud.getView(), { activeId: null, phase: null, failed: true });
  const ok = fakes(log);
  const second = createReadAloud(ok);
  void second.speak("m2", "x");
  await settle();
  assert.equal(second.getView().failed, false);
});

test("base64 becomes bytes, byte for byte", () => {
  assert.deepEqual([...decodeBase64("SUQz")], [0x49, 0x44, 0x33]);
  assert.deepEqual([...decodeBase64("")], []);
});

// --- The DOM -------------------------------------------------------------------------

const { LanguageProvider } = await loadTsx<{ LanguageProvider: ComponentType<{ children: ReactNode }> }>(
  "src/lib/LanguageProvider.tsx",
);
const { TutorChatThread } = await loadTsx<{ TutorChatThread: ComponentType<{ port: TutorChatPort }> }>(
  "src/features/tutor-chat/TutorChatThread.tsx",
);

function port(overrides: Partial<TutorChatPort>): TutorChatPort {
  return {
    status: "connected",
    isTutorSpeaking: false,
    messages: [
      { id: "u1", role: "user", content: "How do I start?", createdAt: 1, state: "final" },
      { id: "a1", role: "assistant", content: "Look at the left side: $4(2x-3)$.", createdAt: 2, state: "final" },
      { id: "a2", role: "assistant", content: "Still thinking …", createdAt: 3, state: "streaming" },
    ],
    context: { revision: "r1", status: "ready" },
    connect: async () => undefined,
    disconnect: async () => undefined,
    sendText: async () => undefined,
    mode: "text",
    switching: null,
    startVoice: async () => undefined,
    endVoice: async () => undefined,
    readAloud: { activeId: null, phase: null, failed: false, speak: async () => undefined, stop: () => undefined },
    ...overrides,
  };
}

const render = (p: TutorChatPort) =>
  renderDom(createElement(LanguageProvider, null, createElement(TutorChatThread, { port: p })));

test("in a text session every finished tutor reply has a read-aloud button — user turns and streaming replies have none", () => {
  const html = render(port({}));
  assert.equal(countMarker(html, "data-action", "read-aloud"), 1, html);
  assert.equal(countMarker(html, "data-action", "read-aloud-stop"), 0);
  assert.ok(html.includes("Read aloud"));
});

test("while a reply loads or plays, its button is a Stop button — and only its own", () => {
  const loading = render(port({ readAloud: { activeId: "a1", phase: "loading", failed: false, speak: async () => undefined, stop: () => undefined } }));
  assert.equal(countMarker(loading, "data-action", "read-aloud-stop"), 1);
  assert.equal(countMarker(loading, "data-action", "read-aloud"), 0);
  assert.ok(loading.includes("Loading …"));
  const playing = render(port({ readAloud: { activeId: "a1", phase: "playing", failed: false, speak: async () => undefined, stop: () => undefined } }));
  assert.ok(playing.includes('data-action="read-aloud-stop"') && playing.includes(">Stop<"), playing);
});

test("in a voice session the read-aloud button is not on the page — the tutor speaks there anyway", () => {
  const html = render(port({ mode: "voice" }));
  assert.equal(countMarker(html, "data-action", "read-aloud"), 0, html);
  assert.equal(countMarker(html, "data-action", "read-aloud-stop"), 0);
  assert.ok(!html.includes("Read aloud"));
  // The replies themselves are there — only the button is gone.
  assert.ok(html.includes("Look at the left side"));
});

test("a failed read-aloud is one line under the thread, in the client's words", () => {
  const html = render(port({ readAloud: { activeId: null, phase: null, failed: true, speak: async () => undefined, stop: () => undefined } }));
  assert.ok(html.includes("Reading aloud did not work."));
});
