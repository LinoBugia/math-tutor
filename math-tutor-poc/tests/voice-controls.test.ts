/**
 * The voice controls of the chat header — order 56 §2.2 and §2.4, on the real
 * `TutorChatHeader.tsx`: *Speak* in text, *End call* in voice, never both; a
 * small indicator while a change of mode runs, and a disabled button for that
 * time; the mode shown next to the status; a refused microphone as one sentence.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { createElement, type ComponentType, type ReactNode } from "react";

import type { TutorChatPort } from "../src/features/tutor-chat/contract.ts";
import { STRINGS } from "../src/lib/i18n.ts";
import { countMarker, loadTsx, renderDom } from "./dom.ts";

const { LanguageProvider } = await loadTsx<{ LanguageProvider: ComponentType<{ children: ReactNode }> }>(
  "src/lib/LanguageProvider.tsx",
);
const { TutorChatHeader } = await loadTsx<{
  TutorChatHeader: ComponentType<{ port: TutorChatPort; layout: string; onMinimize: () => void }>;
}>("src/features/tutor-chat/TutorChatHeader.tsx");

function port(overrides: Partial<TutorChatPort>): TutorChatPort {
  return {
    status: "connected",
    isTutorSpeaking: false,
    messages: [],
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
  renderDom(createElement(LanguageProvider, null, createElement(TutorChatHeader, { port: p, layout: "desktop", onMinimize: () => undefined })));

const enabled = (html: string, action: string) =>
  (html.match(/<button[^>]*>/g) ?? []).some((tag) => tag.includes(`data-action="${action}"`) && !/\sdisabled(=""|\s|>|\/)/.test(tag));

test("text: Speak is offered, End call is not — also before the first connect", () => {
  for (const status of ["connected", "disconnected"] as const) {
    const html = render(port({ status }));
    assert.equal(countMarker(html, "data-action", "voice-start"), 1, status);
    assert.equal(countMarker(html, "data-action", "voice-end"), 0, status);
    assert.ok(enabled(html, "voice-start"), `${status}: Speak is disabled`);
    assert.ok(!html.includes(STRINGS.en["chat.voice.mode"]), "the mode tag says voice in a text session");
  }
});

test("voice: End call is offered, Speak is not, and the status carries the mode", () => {
  const html = render(port({ mode: "voice" }));
  assert.equal(countMarker(html, "data-action", "voice-end"), 1);
  assert.equal(countMarker(html, "data-action", "voice-start"), 0);
  assert.ok(enabled(html, "voice-end"));
  assert.ok(html.includes('data-mode="voice"'));
  assert.ok(html.includes(`>${STRINGS.en["chat.voice.mode"]}<`));
});

test("while a change of mode runs: the indicator names the target, the button is disabled, no second button appears", () => {
  const toVoice = render(port({ mode: "voice", switching: "voice" }));
  assert.ok(toVoice.includes(STRINGS.en["chat.voice.switchingToVoice"]), toVoice);
  assert.ok(toVoice.includes('data-switching="voice"'));
  assert.equal(countMarker(toVoice, "data-action", "voice-end") + countMarker(toVoice, "data-action", "voice-start"), 1);
  assert.ok(!enabled(toVoice, "voice-end") && !enabled(toVoice, "voice-start"), "a button is enabled during the change");

  const toText = render(port({ mode: "text", switching: "text" }));
  assert.ok(toText.includes(STRINGS.en["chat.voice.switchingToText"]), toText);
  assert.ok(!enabled(toText, "voice-start"));

  const quiet = render(port({}));
  assert.ok(!quiet.includes("data-switching="), "an indicator without a change");
});

test("a refused microphone is one sentence in the header's error line, in both languages", () => {
  for (const lang of ["de", "en"] as const) {
    const sentence = STRINGS[lang]["chat.voice.micDenied"];
    const html = render(port({ errorMessage: sentence }));
    assert.ok(html.includes(sentence), lang);
    assert.ok(html.includes('role="alert"'));
  }
  // The notice of the silence end carries the host's number, not a fixed one.
  assert.ok(STRINGS.en["chat.voice.endedSilence"].includes("{seconds}"));
  assert.ok(STRINGS.de["chat.voice.endedSilence"].includes("{seconds}"));
});
