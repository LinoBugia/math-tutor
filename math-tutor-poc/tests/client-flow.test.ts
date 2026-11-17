/**
 * The client flow, checked as a property of the DOM — order 55, "Nachweis".
 *
 * > Jeder Schritt erscheint erst, wenn der vorige gelungen ist — geprüft als
 * > Eigenschaft am DOM.
 * >
 * > — start prompt of order 55, quoted, not translated
 *
 * ## How
 *
 * The page is composed here exactly as the main app composes it — the real chat
 * frame (`TutorChatSurface.tsx`) with the real flow over the canvas
 * (`FlowOverlay.tsx`) as its work area, and the chat opened by the real hook
 * (`useSubexerciseChosen`). The canvas itself is not here: Excalidraw does not
 * load in Node, and nothing of the flow is inside it. That `TutorWorkspace.tsx`
 * composes it the same way is held by a test at the end of this file.
 *
 * Behind the components run the real state machines — `hostConnection.ts`,
 * `uploadSession.ts`, `exerciseList.ts`, and for the chat `tutorSession.ts` with
 * `turnPipeline.ts` — against a fake host and a fake of the SDK.
 *
 * Then a run is a walk: render the page, **read off the DOM which actions it
 * offers** (`data-action`, not disabled), let a seeded generator pick one of
 * them or an event of the world (the host goes down or comes back, the SDK
 * answers), perform it, render again, and check the DOM. Nothing is done that
 * the page does not offer — so if a step could be reached without the one
 * before, the walk would find the way.
 *
 * ## The properties
 *
 *   (a) before *Connect to TIHS* succeeded, neither the choice nor the chat is in
 *       the DOM;
 *   (b) before a subexercise is chosen, no chat is in the DOM (and no view of a
 *       part) — and once one is, both are;
 *   (c) after each of the three ways in, the state is the same — and so is the
 *       DOM of the choice;
 *   (d) a change of subexercise ends the session before a new one is possible —
 *       over the SDK fake in `tests/tutor-session.test.ts`; here the same walk
 *       reaches the switch only through the DOM, and the fake checks it again.
 *
 * And, on every step: no mark of a curated sheet, no word about one, in the DOM.
 *
 * ## Order 49b: the catalog comes with the connection
 *
 *   (e) the symbol catalog is the catalog of the page exactly when *Connect to
 *       TIHS* succeeded — not before, and never while the host is "connected"
 *       without one. A host whose catalog cannot be loaded is a failed attempt
 *       with its own sentence.
 */
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createElement, type ComponentType, type ReactNode } from "react";

import { createHostConnection } from "../src/features/oracle/hostConnection.ts";
import { createOracleUpload } from "../src/features/oracle/uploadSession.ts";
import { createExerciseList } from "../src/features/oracle/exerciseList.ts";
import { createOracleClient } from "../src/features/oracle/oracle-client.ts";
import {
  EXERCISE_CONTRACT,
  EXERCISE_LIST_CONTRACT,
  type ExerciseView,
  type SubexerciseView,
} from "../src/features/oracle/contract.ts";
import { createTurnPipeline } from "../src/features/tutor-agent/turnPipeline.ts";
import { createTutorSession } from "../src/features/tutor-agent/tutorSession.ts";
import { tutorContextCache } from "../src/lib/tutor-context-cache.ts";
import { openSteps, subexerciseChosen } from "../src/lib/flow-steps.ts";
import { getCatalog, installCatalogAnswer, resetCatalog } from "../src/lib/symbols/catalog.ts";
import { tinyAnswer } from "./catalog-support.ts";
import { useSubexerciseChosen } from "../src/lib/useSubexerciseChosen.ts";
import { countMarker, loadTsx, renderDom } from "./dom.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const code = (path: string) =>
  readFileSync(join(root, path), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");

const { LanguageProvider } = await loadTsx<{
  LanguageProvider: ComponentType<{ children: ReactNode }>;
}>("src/lib/LanguageProvider.tsx");
const { TutorChatSurface } = await loadTsx<{
  TutorChatSurface: ComponentType<Record<string, unknown>>;
}>("src/features/tutor-chat/TutorChatSurface.tsx");
const { FlowOverlay } = await loadTsx<{
  FlowOverlay: ComponentType<Record<string, unknown>>;
}>("src/features/oracle/FlowOverlay.tsx");

const BASE = "http://tihs.test";

/** A seeded generator (mulberry32): a failing run prints its seed and replays. */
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

const settle = () => new Promise<void>((resolve) => setImmediate(resolve));

// --- The fake host ------------------------------------------------------------------

/**
 * `blocked`: the host runs, but the browser refuses its reply (CORS, the page
 * under another address) — in a browser a `TypeError` like `down`, told apart
 * only by the opaque probe (order 56, addendum of 2026-10-04).
 */
type HostMood = "up" | "down" | "not-ready" | "blocked";

/** What the catalog route of the fake answers: a catalog, the host's refusal, or something else. */
type CatalogMood = "catalog" | "refused" | "no-catalog-at-all";

function fakeHost(random: () => number) {
  const sheets = new Map<string, ExerciseView>();
  let counter = 0;
  const host = { mood: "up" as HostMood, catalog: "catalog" as CatalogMood, sheets, calls: [] as string[] };

  const view = (name: string, parts: string[]): ExerciseView => {
    counter += 1;
    const exerciseId = `ex_${counter}`;
    const sheet: ExerciseView = {
      contract: EXERCISE_CONTRACT,
      exerciseId,
      sourceFile: name,
      createdAt: "2026-09-27T10:00:00+00:00",
      subexercises: parts.map(
        (md, index): SubexerciseView => ({
          subexerciseId: `sub_${counter}_${index + 1}`,
          ordinal: index + 1,
          label: `${String.fromCharCode(97 + index)})`,
          subexerciseMd: md,
          ambiguity: null,
          symbolClasses: [],
        }),
      ),
    };
    sheets.set(exerciseId, sheet);
    return sheet;
  };
  // A curated sheet in the stock from the start — the list must not mark it.
  view("curated-sheet-7.md", ["Solve $x^2 = 9$.", "Draw $y = x^2$."]);

  const json = (status: number, payload: unknown) =>
    new Response(JSON.stringify(payload), { status, headers: { "content-type": "application/json" } });

  const fetchImpl = async (url: string, init?: RequestInit): Promise<Response> => {
    const method = init?.method ?? "GET";
    const address = new URL(url);
    const path = address.pathname;
    host.calls.push(`${method} ${path}`);
    if (host.mood === "down") throw new TypeError("Failed to fetch");
    if (host.mood === "blocked") {
      // The opaque probe gets through — something responded; everything else is blocked.
      if (init?.mode === "no-cors") return new Response(null, { status: 200 });
      throw new TypeError("Failed to fetch");
    }
    if (path === "/health/ready") return json(host.mood === "up" ? 200 : 503, { status: "whatever" });
    if (host.mood !== "up") return json(503, { error: { code: "service_not_ready", message: "x", request_id: "r", retryable: true, details: null } });
    if (path === "/api/instance") return json(200, { id: "course-a", label: "Course A" });
    if (path === "/api/symbol-catalog") {
      if (host.catalog === "refused") {
        return json(503, { error: { code: "service_not_ready", message: "x", request_id: "r", retryable: true, details: { module: "oracle", reason: "symbol_catalog_missing" } } });
      }
      // Something that answers 200 and is no catalog — a list of sheets, say.
      if (host.catalog === "no-catalog-at-all") return json(200, { contract: EXERCISE_LIST_CONTRACT, exercises: [] });
      return json(200, tinyAnswer());
    }
    if (path === "/api/exercise-list") {
      return json(200, {
        contract: EXERCISE_LIST_CONTRACT,
        exercises: [...sheets.values()].reverse().map((sheet) => ({
          exerciseId: sheet.exerciseId,
          sourceFile: sheet.sourceFile,
          createdAt: sheet.createdAt,
          subexerciseCount: sheet.subexercises.length,
          // What a host must never send — and if it did, the client must not show.
          curated: sheet.sourceFile.startsWith("curated"),
          origin: sheet.sourceFile.startsWith("curated") ? "curated" : "upload",
        })),
      });
    }
    if (method === "POST" && path === "/api/exercises") {
      const parts = 1 + Math.floor(random() * 3);
      return json(201, view("photo.png", Array.from({ length: parts }, (_, i) => `Part ${i + 1}: $${i + 2}x = 8$`)));
    }
    if (method === "POST" && path === "/api/exercises/markdown") {
      const text = String(init?.body ?? "");
      const parts = text.split(/^## .*$/m).map((part) => part.trim()).filter(Boolean);
      return json(201, view("markdown input", parts.length > 0 ? parts : [text]));
    }
    const sheet = /^\/api\/exercises\/([^/]+)$/.exec(path);
    if (method === "GET" && sheet) {
      const found = sheets.get(decodeURIComponent(sheet[1]));
      return found ? json(200, found) : json(404, { error: { code: "not_found", message: "x", request_id: "r", retryable: false, details: { module: "oracle", reason: "no_exercise" } } });
    }
    if (method === "POST" && /^\/api\/subexercises\/[^/]+\/prepare$/.test(path)) {
      return json(202, { contract: "ai-math-tutor-prepare@v1" });
    }
    if (path === "/api/tutor/token") {
      // Two answers under one route (order 54c): a signed URL for text, a token for voice —
      // each with the two limits of the voice mode (the second since order 56b).
      const limits = { voiceIdleSeconds: 10, voiceReplyWaitSeconds: 255 };
      return address.searchParams.get("mode") === "text"
        ? json(200, { signedUrl: `wss://fake.test/conversation?n=${host.calls.length}`, ...limits })
        : json(200, { token: `tok_${host.calls.length}`, ...limits });
    }
    return json(404, { error: { code: "not_found", message: "x", request_id: "r", retryable: false, details: null } });
  };
  return { host, fetchImpl };
}

// --- The page ------------------------------------------------------------------------

type Port = {
  status: "connected" | "disconnected";
  isTutorSpeaking: boolean;
  messages: readonly never[];
  context: { revision: null; status: "unavailable" };
  connect(): Promise<void>;
  disconnect(): Promise<void>;
  sendText(text: string): Promise<void>;
  // Order 56: the voice option and read-aloud are exercised in `tests/voice-mode.test.ts`
  // and `tests/read-aloud.test.ts`; here the chat stays in text, as it starts.
  mode: "text";
  switching: null;
  startVoice(): Promise<void>;
  endVoice(): Promise<void>;
  readAloud: { activeId: null; phase: null; failed: false; speak(id: string): Promise<void>; stop(): void };
};

function buildWorld(seed: number) {
  const random = generator(seed);
  const { host, fetchImpl } = fakeHost(random);
  const client = createOracleClient({ baseUrl: BASE, fetchImpl });
  resetCatalog();
  const connection = createHostConnection({ client, acceptCatalog: installCatalogAnswer });
  const upload = createOracleUpload({
    client,
    applySession: (session) => tutorContextCache.setSessionExercise(session),
  });
  const list = createExerciseList({ client });

  /*
   * The SDK fake, as in `tests/tutor-session.test.ts`: callbacks wait until the
   * world lets them run; an end during a pending start ends it once it connects.
   * Time bounds are virtual and expire only when nothing else is waiting.
   */
  const waiting: (() => void)[] = [];
  const timers = new Set<() => void>();
  const provider = {
    live: null as string | null,
    pending: null as string | null,
    shouldEnd: false,
    violations: [] as string[],
  };
  const session = createTutorSession({
    prepare: (id) => client.prepareSubexercise(id),
    fetchAccess: (mode) => client.fetchTutorAccess(mode),
    start: (_access, variables) => {
      const id = variables.subexercise_id;
      if (provider.live !== null || provider.pending !== null) provider.violations.push(`start of ${id} over another session`);
      if (id !== tutorContextCache.getSession().subexercise_id) provider.violations.push(`start of ${id}, not the chosen part`);
      provider.pending = id;
      provider.shouldEnd = false;
      waiting.push(() => {
        if (provider.pending !== id) return;
        provider.pending = null;
        if (provider.shouldEnd) {
          session.onDisconnect();
          return;
        }
        provider.live = id;
        session.onConnect();
      });
    },
    end: () => {
      provider.shouldEnd = true;
      if (provider.live !== null) {
        const id = provider.live;
        waiting.push(() => {
          if (provider.live !== id) return;
          provider.live = null;
          session.onDisconnect();
        });
      }
    },
    connectTimeoutMs: 1,
    disconnectWaitMs: 1,
    setTimer: (callback) => {
      timers.add(callback);
      return callback;
    },
    clearTimer: (handle) => {
      timers.delete(handle as () => void);
    },
  });
  const pipeline = createTurnPipeline({
    isConnected: session.isConnected,
    sessionVariables: () => ({
      canvas_markdown: "",
      subexercise_id: tutorContextCache.getSession().subexercise_id,
      subexercise_md: tutorContextCache.getSession().subexercise_md,
      context_revision: "r1",
    }),
    openConversation: (variables, cancel) => session.open(variables, cancel),
    buildWire: (question) => question,
    deliver: () => {
      if (provider.live !== tutorContextCache.getSession().subexercise_id) {
        provider.violations.push(`a message into ${provider.live} while another part is chosen`);
      }
    },
    closeConversation: session.close,
    sessionKey: () => tutorContextCache.getSession().subexercise_id,
  });
  // As `useTutorAgent.ts` wires it: every change of the session fields is shown.
  const unsubscribe = tutorContextCache.subscribe(() => void pipeline.sessionChanged());

  const port: Port = {
    get status() {
      return session.isConnected() ? "connected" : "disconnected";
    },
    isTutorSpeaking: false,
    messages: [],
    context: { revision: null, status: "unavailable" },
    connect: () => pipeline.ensureOpen("").catch(() => undefined),
    disconnect: () => pipeline.close(),
    sendText: async (text) => {
      await pipeline.send({ question: text, history: "" });
    },
    mode: "text",
    switching: null,
    startVoice: async () => undefined,
    endVoice: async () => undefined,
    readAloud: { activeId: null, phase: null, failed: false, speak: async () => undefined, stop: () => undefined },
  };

  /** The page, composed as `TutorWorkspace.tsx` composes it — minus the canvas. */
  function Workspace() {
    const chatOpen = useSubexerciseChosen();
    return createElement(
      TutorChatSurface,
      { port, chatOpen, initialMode: "docked", persistenceKey: "tutor-chat-app" },
      createElement(FlowOverlay, {
        host: connection.getState(),
        onConnectHost: () => undefined,
        upload: upload.getState(),
        list: list.getState(),
        onLoadList: () => undefined,
        onOpen: () => undefined,
        onUpload: () => undefined,
        onMarkdown: () => undefined,
        onSelect: () => undefined,
        onPrint: async () => ({ formulas: 0, broken: 0 }),
      }),
    );
  }
  const render = () => renderDom(createElement(LanguageProvider, null, createElement(Workspace)));

  /** Let one thing happen that the page does not do: a callback, or — if none waits — a bound. */
  const tick = (): boolean => {
    if (waiting.length > 0) {
      waiting.splice(Math.floor(random() * waiting.length), 1)[0]();
      return true;
    }
    const timer = timers.values().next().value;
    if (timer === undefined) return false;
    timers.delete(timer);
    timer();
    return true;
  };

  return { random, host, connection, upload, list, provider, tick, port, render, unsubscribe };
}

type World = ReturnType<typeof buildWorld>;

/** The actions the DOM offers: every element with `data-action` that is not disabled. */
function offered(html: string): { action: string; id: string | null }[] {
  const actions: { action: string; id: string | null }[] = [];
  for (const tag of html.match(/<[a-z][^>]*data-action="[^"]*"[^>]*>/g) ?? []) {
    if (/\sdisabled(=""|\s|>|\/)/.test(tag)) continue;
    const action = /data-action="([^"]*)"/.exec(tag)![1];
    const id = /data-id="([^"]*)"/.exec(tag)?.[1] ?? null;
    actions.push({ action, id });
  }
  // The Markdown text field is an action too: type, then create.
  if (/<textarea(?![^>]*disabled)[^>]*aria-label="Markdown of the sheet"/.test(html)) {
    actions.push({ action: "markdown", id: null });
  }
  // A composer is there whenever the chat is: sending is possible.
  if (countMarker(html, "data-flow", "chat") > 0) actions.push({ action: "send", id: null });
  return actions;
}

async function perform(world: World, choice: { action: string; id: string | null }): Promise<void> {
  switch (choice.action) {
    case "host-connect":
      await world.connection.connect();
      return;
    case "list-load":
      await world.list.load();
      return;
    case "sheet-open":
      await world.upload.open(choice.id!);
      return;
    case "file-upload":
      await world.upload.upload({ name: "photo.png", mediaType: "image/png", bytes: "\x89PNG" });
      return;
    case "markdown":
      await world.upload.submitMarkdown({ text: "## a)\nSolve $x + 1 = 2$.\n\n## b)\nSolve $2x = 4$.\n" });
      return;
    case "subexercise-select":
      world.upload.select(choice.id!);
      return;
    case "tutor-connect":
      void world.port.connect();
      return;
    case "tutor-disconnect":
      void world.port.disconnect();
      return;
    case "voice-start":
    case "voice-end":
      // Order 56: the voice option is a transition of the same session machine; its
      // own property (one session at a time, over every transition) is held in
      // `tests/voice-mode.test.ts`. Here the chat stays in text.
      return;
    case "send":
      void world.port.sendText("How do I start?");
      return;
    case "print":
      return; // the canvas side; `print-layout.test.ts` holds what it decides
    default:
      assert.fail(`the DOM offers an action nobody knows: ${choice.action}`);
  }
}

/**
 * What must hold of every DOM the walk sees.
 *
 * Every broken property is named with its letter, all at once: a chat drawn
 * from the start breaks (a) and (b) together, and the red message says both.
 */
function checkDom(world: World, html: string, where: string): void {
  const connected = world.connection.getState().phase === "connected";
  const chosen = world.upload.getState().selectedSubexerciseId !== "";
  const choice = countMarker(html, "data-flow", "choice");
  const chat = countMarker(html, "data-flow", "chat");
  const task = countMarker(html, "data-flow", "task");
  const broken: string[] = [];

  // The canvas area and Connect to TIHS are always there.
  if (countMarker(html, "data-flow", "host") !== 1) broken.push("Connect to TIHS is not there once");

  // (a) before Connect to TIHS succeeded: no choice, no chat.
  if (!connected) {
    if (choice !== 0) broken.push("(a) the choice is in the DOM before the host answered");
    if (chat !== 0) broken.push("(a) the chat is in the DOM before the host answered");
  } else if (choice !== 1) {
    broken.push("(a) the host answered, and the choice did not open");
  }

  // (b) before a subexercise is chosen: no chat, no view of a part — and with one, both.
  if (!chosen) {
    if (chat !== 0) broken.push("(b) the chat is in the DOM before a subexercise is chosen");
    if (task !== 0) broken.push("(b) the view of a part is in the DOM before one is chosen");
    if (html.includes('data-chat="open"')) broken.push("(b) the chat frame says open before a subexercise is chosen");
  } else {
    if (chat < 1) broken.push("(b) a subexercise is chosen, and the chat did not open");
    if (task !== 1) broken.push("(b) a subexercise is chosen, and its view is not there");
  }

  // The steps over the canvas are one rule: what the DOM shows is what `openSteps` says.
  const steps = openSteps({ hostConnected: connected, subexerciseChosen: chosen });
  if (choice > 0 !== steps.choice) broken.push("the choice differs from openSteps");
  if (task > 0 !== steps.task) broken.push("the view differs from openSteps");
  // The chat has its own gate (order 56): the session start field, and nothing else.
  if (chat > 0 !== subexerciseChosen(tutorContextCache.getSession())) {
    broken.push("the chat differs from subexerciseChosen");
  }

  // (e) the catalog of the page is there exactly when the host is connected.
  if ((getCatalog() !== null) !== connected) {
    broken.push(connected ? "(e) connected without a catalog" : "(e) a catalog before the host answered");
  }

  // No mark of a curated sheet, in any state. The two words the page may say
  // are taken out first: the sheet's own name, and the host's CORS setting in
  // the blocked-host sentence (order 56) — that one names an origin, not an
  // origin of a sheet.
  if (/curated|kuratiert|origin/i.test(html.replace(/curated-sheet-7\.md/g, "").replace(/TIH_CORS_ALLOW_ORIGINS/g, ""))) {
    broken.push("a curated mark is in the DOM");
  }

  assert.deepEqual(broken, [], `${where}:\n  ${broken.join("\n  ")}`);
}

async function walk(seed: number, steps: number) {
  tutorContextCache.reset();
  const world = buildWorld(seed);
  const seen = { connected: false, chosen: false, chatOpen: false, switches: 0, tutorConnected: false, actions: new Set<string>() };
  try {
    let lastChosen = "";
    for (let index = 0; index < steps; index += 1) {
      const html = world.render();
      checkDom(world, html, `seed ${seed}, step ${index}`);
      if (countMarker(html, "data-flow", "chat") > 0) seen.chatOpen = true;

      const roll = world.random();
      if (roll < 0.08) {
        world.host.mood = (["up", "down", "not-ready", "blocked"] as const)[Math.floor(world.random() * 4)];
      } else if (roll < 0.3) {
        world.tick();
      } else {
        const actions = offered(html);
        const choice = actions[Math.floor(world.random() * actions.length)];
        seen.actions.add(choice.action);
        await perform(world, choice);
      }
      await settle();

      const chosenNow = world.upload.getState().selectedSubexerciseId;
      if (chosenNow !== "" && lastChosen !== "" && chosenNow !== lastChosen) seen.switches += 1;
      lastChosen = chosenNow;
      if (world.connection.getState().phase === "connected") seen.connected = true;
      if (chosenNow !== "") seen.chosen = true;
      if (world.provider.live !== null) seen.tutorConnected = true;
      assert.deepEqual(world.provider.violations, [], `seed ${seed}, step ${index}: ${world.provider.violations.join("; ")}`);
    }
    checkDom(world, world.render(), `seed ${seed}, end`);
  } finally {
    world.unsubscribe();
  }
  return seen;
}

beforeEach(() => tutorContextCache.reset());

// --- (a) and (b), as a walk ----------------------------------------------------------

test("(a) and (b): over 80 random walks through the DOM, no step appears before the one before it", async () => {
  const total = { connected: 0, chosen: 0, chatOpen: 0, switches: 0, tutorConnected: 0 };
  const actions = new Set<string>();
  for (let seed = 1; seed <= 80; seed += 1) {
    const seen = await walk(seed, 50);
    for (const key of ["connected", "chosen", "chatOpen", "tutorConnected"] as const) if (seen[key]) total[key] += 1;
    total.switches += seen.switches;
    for (const action of seen.actions) actions.add(action);
  }
  /*
   * Floors: the walks reached every step, often — a property over walks that
   * never got past the canvas would hold for any page. Measured when this was
   * written (seeds 1–80, 50 steps): 77 reached the host, 73 chose a part and
   * opened the chat, 24 connected the tutor, 148 switches of a part.
   */
  assert.ok(total.connected >= 60, `only ${total.connected} walks reached the host`);
  assert.ok(total.chosen >= 50, `only ${total.chosen} walks chose a part`);
  assert.ok(total.chatOpen >= 50, `only ${total.chatOpen} walks opened the chat`);
  assert.ok(total.tutorConnected >= 15, `only ${total.tutorConnected} walks connected the tutor`);
  assert.ok(total.switches >= 80, `only ${total.switches} switches of a part`);
  for (const action of ["host-connect", "list-load", "sheet-open", "file-upload", "markdown", "subexercise-select", "tutor-connect", "tutor-disconnect", "send"]) {
    assert.ok(actions.has(action), `no walk ever took the action ${action}`);
  }
});

test("(a) at the very start: the canvas and Connect to TIHS, nothing else of the flow", () => {
  const world = buildWorld(1);
  try {
    const html = world.render();
    assert.equal(countMarker(html, "data-flow", "host"), 1);
    assert.equal(countMarker(html, "data-flow", "choice"), 0);
    assert.equal(countMarker(html, "data-flow", "task"), 0);
    assert.equal(countMarker(html, "data-flow", "chat"), 0);
    assert.ok(html.includes('data-chat="closed"'));
    // Not an empty frame either: no separator and no chat panel.
    assert.ok(!html.includes('role="separator"'), "a separator stands where the chat is not");
    assert.ok(!html.includes('id="tutor-chat"'), "the chat panel stands empty");
    assert.deepEqual(offered(html).map((entry) => entry.action), ["host-connect"]);
  } finally {
    world.unsubscribe();
  }
});

test("(a) a host that is not there: a message, the canvas stays, and a new try is possible", async () => {
  const world = buildWorld(2);
  try {
    world.host.mood = "down";
    await world.connection.connect();
    let html = world.render();
    assert.equal(countMarker(html, "data-flow", "choice"), 0);
    assert.ok(html.includes("The host cannot be reached. Is it running?"), html);
    assert.deepEqual(offered(html).map((entry) => entry.action), ["host-connect"]);

    world.host.mood = "not-ready";
    await world.connection.connect();
    html = world.render();
    assert.ok(html.includes("The host is running but not ready yet."), html);

    // Order 56, addendum of 2026-10-04: the host runs, the browser blocks its reply.
    // Not "cannot be reached" — the sentence names the allowed address and the host's setting.
    world.host.mood = "blocked";
    await world.connection.connect();
    html = world.render();
    assert.ok(!html.includes("The host cannot be reached"), html);
    assert.ok(html.includes("the browser blocks its reply"), html);
    assert.ok(html.includes("http://localhost:5173"), html);
    assert.ok(html.includes("TIH_CORS_ALLOW_ORIGINS"), html);
    assert.ok(world.host.calls.filter((call) => call === "GET /health/ready").length >= 2, "the probe was not asked");
    assert.deepEqual(offered(html).map((entry) => entry.action), ["host-connect"]);

    world.host.mood = "up";
    await world.connection.connect();
    html = world.render();
    assert.equal(countMarker(html, "data-flow", "choice"), 1);
    assert.ok(html.includes("Connected: Course A"), html);
  } finally {
    world.unsubscribe();
  }
});

test("(e) a host without a readable catalog: its own sentence, no choice, no catalog — and a new try", async () => {
  const world = buildWorld(4);
  const sentence = "The host responds, but its symbol catalog cannot be loaded.";
  try {
    // The host's own refusal: 503 with a reason, never a shorter catalog.
    world.host.catalog = "refused";
    await world.connection.connect();
    let html = world.render();
    assert.equal(world.connection.getState().phase, "failed");
    assert.deepEqual(world.connection.getState().error, { code: "service_not_ready", reason: "symbol_catalog_missing" });
    assert.ok(html.includes(sentence), html);
    assert.ok(!html.includes("The host is running but not ready yet."), "the sentence of a host that is not ready");
    assert.equal(countMarker(html, "data-flow", "choice"), 0);
    assert.equal(getCatalog(), null);
    assert.deepEqual(offered(html).map((entry) => entry.action), ["host-connect"]);

    // Something answers 200, but it is no catalog: the same sentence, and nothing was installed.
    world.host.catalog = "no-catalog-at-all";
    await world.connection.connect();
    html = world.render();
    assert.equal(world.connection.getState().phase, "failed");
    assert.deepEqual(world.connection.getState().error, { code: "contract_mismatch", reason: "symbol_catalog_unusable" });
    assert.ok(html.includes(sentence), html);
    assert.equal(countMarker(html, "data-flow", "choice"), 0);
    assert.equal(getCatalog(), null);
    checkDom(world, html, "after an answer that is no catalog");

    world.host.catalog = "catalog";
    await world.connection.connect();
    html = world.render();
    assert.equal(countMarker(html, "data-flow", "choice"), 1);
    assert.equal(getCatalog()?.revision, "tiny-1");
    // Three requests per successful attempt, in this order — the catalog is the last.
    assert.deepEqual(world.host.calls.slice(-3), ["GET /health/ready", "GET /api/instance", "GET /api/symbol-catalog"]);
    checkDom(world, html, "after the catalog came");
  } finally {
    world.unsubscribe();
    resetCatalog();
  }
});

// --- (c) The three ways end in the same state ------------------------------------------

test("(c) after each of the three ways the state is the same — and so is the DOM of the choice", async () => {
  const states: unknown[] = [];
  const doms: string[] = [];
  for (const way of ["file", "existing", "markdown"] as const) {
    tutorContextCache.reset();
    const world = buildWorld(3);
    try {
      await world.connection.connect();
      // Every way leads to the same sheet here — equality per code path (order 37a, F-2).
      const target = [...world.host.sheets.values()][0];
      if (way === "existing") {
        await world.list.load();
        await world.upload.open(target.exerciseId);
      } else {
        // Answer the POST of the file and of the Markdown with that same sheet.
        const post = createOracleClient({
          baseUrl: BASE,
          fetchImpl: async (_url, init) =>
            (init?.method ?? "GET") === "POST"
              ? new Response(JSON.stringify(target), { status: 201 })
              : new Response(JSON.stringify(target), { status: 200 }),
        });
        const session = createOracleUpload({
          client: post,
          applySession: (fields) => tutorContextCache.setSessionExercise(fields),
        });
        if (way === "file") await session.upload({ name: "x.png", mediaType: "image/png", bytes: "\x89PNG" });
        else await session.submitMarkdown({ text: "## a)\nx\n" });
        states.push({ state: session.getState(), fields: tutorContextCache.getSession() });
        doms.push(
          renderDom(
            createElement(
              LanguageProvider,
              null,
              createElement(FlowOverlay, {
                host: world.connection.getState(),
                onConnectHost: () => undefined,
                upload: session.getState(),
                list: { phase: "idle", entries: [], error: null },
                onLoadList: () => undefined,
                onOpen: () => undefined,
                onUpload: () => undefined,
                onMarkdown: () => undefined,
                onSelect: () => undefined,
                onPrint: async () => ({ formulas: 0, broken: 0 }),
              }),
            ),
          ),
        );
        continue;
      }
      states.push({ state: world.upload.getState(), fields: tutorContextCache.getSession() });
      doms.push(
        renderDom(
          createElement(
            LanguageProvider,
            null,
            createElement(FlowOverlay, {
              host: world.connection.getState(),
              onConnectHost: () => undefined,
              upload: world.upload.getState(),
              list: { phase: "idle", entries: [], error: null },
              onLoadList: () => undefined,
              onOpen: () => undefined,
              onUpload: () => undefined,
              onMarkdown: () => undefined,
              onSelect: () => undefined,
              onPrint: async () => ({ formulas: 0, broken: 0 }),
            }),
          ),
        ),
      );
    } finally {
      world.unsubscribe();
    }
  }

  assert.equal(states.length, 3);
  assert.deepEqual(states[1], states[0], "choosing from the list differs from an upload");
  assert.deepEqual(states[2], states[0], "the Markdown way differs from an upload");
  assert.equal(doms[1], doms[0]);
  assert.equal(doms[2], doms[0]);
  // The same state is: sheet loaded, parts to choose from, none chosen yet.
  const first = states[0] as { state: { phase: string; subexercises: unknown[]; selectedSubexerciseId: string } };
  assert.equal(first.state.phase, "ready");
  assert.ok(first.state.subexercises.length >= 1);
  assert.equal(first.state.selectedSubexerciseId, "");
  assert.ok(countMarker(doms[0], "data-action", "subexercise-select") >= 1, "no part to choose from");
});

test("(c) the Markdown way costs no vision run and writes the sheet through the host", async () => {
  const world = buildWorld(4);
  try {
    await world.connection.connect();
    await world.upload.submitMarkdown({ text: "## a)\nSolve $x = 1$.\n" });
    assert.equal(world.upload.stats().uploads, 0, "the Markdown way counted as a paid upload");
    assert.ok(world.host.calls.includes("POST /api/exercises/markdown"));
    assert.ok(!world.host.calls.includes("POST /api/exercises"));
    assert.equal(world.upload.getState().phase, "ready");
  } finally {
    world.unsubscribe();
  }
});

// --- The composition the walk stands for is the main app's ------------------------------

test("(b) the main app opens the chat with exactly this hook, and passes it to the frame", () => {
  const workspace = code("src/TutorWorkspace.tsx");
  assert.ok(workspace.includes("const chatOpen = useSubexerciseChosen();"), "TutorWorkspace decides the chat otherwise");
  assert.ok(workspace.includes("chatOpen={chatOpen}"), "TutorWorkspace does not pass the decision to the chat frame");
  assert.equal(workspace.split("chatOpen=").length - 1, 1, "a second decision about the chat");
  // And the flow over the canvas is the component the walk rendered.
  const app = code("src/App.tsx");
  assert.equal(app.split("<FlowOverlay").length - 1, 1);
  assert.ok(!app.includes("OracleUploadPanel"), "the old upload bar is back");
});

test("the frame renders nothing of the chat when told so — in every layout mode it knows", () => {
  const port = {
    status: "disconnected",
    isTutorSpeaking: false,
    messages: [],
    context: { revision: null, status: "unavailable" },
    connect: async () => undefined,
    disconnect: async () => undefined,
    sendText: async () => undefined,
    mode: "text",
    switching: null,
    startVoice: async () => undefined,
    endVoice: async () => undefined,
    readAloud: { activeId: null, phase: null, failed: false, speak: async () => undefined, stop: () => undefined },
  };
  for (const initialMode of ["docked", "minimized", "fullscreen"]) {
    const closed = renderDom(
      createElement(
        LanguageProvider,
        null,
        createElement(TutorChatSurface, { port, chatOpen: false, initialMode, persistenceKey: `probe-${initialMode}` }, createElement("div", { id: "canvas-stub" })),
      ),
    );
    assert.equal(countMarker(closed, "data-flow", "chat"), 0, `${initialMode}: chat in the DOM`);
    assert.ok(closed.includes('id="canvas-stub"'), `${initialMode}: the work area is gone`);
    const open = renderDom(
      createElement(
        LanguageProvider,
        null,
        createElement(TutorChatSurface, { port, chatOpen: true, initialMode, persistenceKey: `probe-${initialMode}` }, createElement("div", { id: "canvas-stub" })),
      ),
    );
    assert.ok(countMarker(open, "data-flow", "chat") >= 1, `${initialMode}: no chat although open`);
  }
});
