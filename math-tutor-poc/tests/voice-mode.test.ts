/**
 * Voice as an option — order 56, "Die eine Zusicherung" and "Invariante: eine
 * Sitzung zur Zeit".
 *
 * > In jedem Zustandsübergang (Text → Sprache, Sprache → Text, Stille, End-Call,
 * > Teilaufgabenwechsel, Verbindungsfehler während des Wechsels) ist die Zahl
 * > offener Sitzungen höchstens 1. Die Prüfung zählt die Aufrufe von
 * > `startSession`/`endSession` am SDK-Fake, nicht einen internen Zustand.
 * >
 * > — order 56, quoted, not translated
 *
 * The real `voiceMode.ts`, `turnPipeline.ts` and `tutorSession.ts` run against
 * the SDK fake of `tests/tutor-session.test.ts`, extended by what order 56
 * needs: the fake records every start with its mode and its `chat_history`,
 * every end, and keeps a **count of open sessions** (a pending start counts as
 * open — the SDK holds a lock for it). A voice start can fail like a refused
 * microphone does in the SDK: `onError` with the browser's words, no connect.
 *
 * Time is virtual: the silence timer is a task that runs only when nothing else
 * waits (the model of `tests/tutor-session.test.ts`), so "the timer fires" is a
 * decision of the run, never of the wall clock.
 *
 * **Order 56a — the silence is the learner's.** The rule changed: the timer
 * rests while the tutor speaks and runs on with what was left; only a turn of
 * the learner starts it over. That is a statement about **amounts of time**, so
 * section 4 brings a clock of its own (`Clock`): time passes when the test says
 * so, a timer fires at its own moment, and the question is always the same —
 * after how much silence of the learner did voice end? The world above keeps
 * its clock too (`World.clock`), still, unless a test moves it.
 *
 * **Order 56b — silence counts only on the learner's turn.** A turn of the
 * learner fills the count and puts it to rest until the tutor **begins** to
 * speak; for how long at most, the host says (`voiceReplyWaitSeconds`). Section
 * 5 holds that on the same clock: a model that integrates the learner's silence
 * over the three states predicts the moment voice ends, and the controller hits
 * it to the millisecond. The controller now sets two kinds of timers; the world
 * and the clock tell them apart by what they count.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { createTurnPipeline } from "../src/features/tutor-agent/turnPipeline.ts";
import { createTutorSession } from "../src/features/tutor-agent/tutorSession.ts";
import {
  classifyVoiceFailure,
  createVoiceMode,
  isSilencePlaceholder,
  type VoiceFailure,
  type VoiceTimer,
  type VoiceTurn,
} from "../src/features/tutor-agent/voiceMode.ts";
import type { TutorAccessView, TutorMode } from "../src/features/oracle/contract.ts";
import { voiceStartFehlerSchluessel } from "../src/features/oracle/fehlertext.ts";
import { OracleRequestError, VOICE_LIMITS_MISSING } from "../src/features/oracle/oracle-client.ts";
import { fehlerAus } from "../src/features/oracle/uploadSession.ts";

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

const settle = () => new Promise<void>((resolve) => setImmediate(resolve));

type Task = { run: () => void; timer: boolean; ms?: number; label?: string };

class World {
  readonly random: () => number;
  queue: Task[] = [];
  current = "sub_a";
  readonly violations: string[] = [];
  /** The host's silence limit, as the fake access answers it. */
  voiceIdleSeconds = 10;
  /** The host's bound of a waiting for the tutor (order 56b), as the fake access answers it. */
  voiceReplyWaitSeconds = 255;
  /** Does the browser refuse the microphone? */
  micDenied = false;
  /** What the client's reading of the host's access throws for a voice session, if it refuses it (order 56b). */
  voiceAccessRefusal: Error | null = null;
  /** The clock the controller measures the silence on, in ms. Moves only when a test moves it. */
  clock = 0;

  constructor(seed: number) {
    this.random = generator(seed);
  }

  later(run: () => void, timer = false, ms?: number, label?: string): Task {
    const task = { run, timer, ms, label };
    this.queue.push(task);
    return task;
  }

  cancel(task: unknown): void {
    this.queue = this.queue.filter((entry) => entry !== task);
  }

  /** One waiting task, at random; a timer only when no callback and no reply waits. */
  step(): boolean {
    if (this.queue.length === 0) return false;
    const plain = this.queue.filter((task) => !task.timer);
    const pool = plain.length > 0 ? plain : this.queue;
    const task = pool[Math.floor(this.random() * pool.length)];
    this.cancel(task);
    task.run();
    return true;
  }

  /** The silence timers waiting right now, with their delay in ms. */
  idleTimers(): number[] {
    return this.queue.filter((task) => task.timer && task.label === "idle").map((task) => task.ms ?? -1);
  }

  /** The bounds of a waiting for the tutor that are running right now, with their delay in ms (order 56b). */
  replyWaitTimers(): number[] {
    return this.queue.filter((task) => task.timer && task.label === "reply-wait").map((task) => task.ms ?? -1);
  }
}

/** The label a timer of the controller gets in the world's queue, by what it counts. */
const timerLabel = (counts: VoiceTimer): string => (counts === "silence" ? "idle" : "reply-wait");

type Start = { id: string; mode: TutorMode; history: string; n: number };

/**
 * The SDK fake, counting. `open` is live plus pending — what the SDK holds a
 * lock for. A start while anything is open is a violation, as is a start for a
 * part that is not chosen.
 */
class FakeProvider {
  live: Start | null = null;
  pending: Start | null = null;
  shouldEnd = false;
  readonly starts: Start[] = [];
  readonly ends: Start[] = [];
  /** The sequence of SDK events, for the order of a switch. */
  readonly events: string[] = [];
  onConnect: () => void = () => undefined;
  onDisconnect: () => void = () => undefined;
  onError: (message: string) => void = () => undefined;

  private readonly world: World;

  constructor(world: World) {
    this.world = world;
  }

  open(): number {
    return (this.live ? 1 : 0) + (this.pending ? 1 : 0);
  }

  start(access: TutorAccessView, variables: Record<string, string>): void {
    const id = variables.subexercise_id;
    const start: Start = { id, mode: access.mode, history: variables.chat_history ?? "", n: this.starts.length + 1 };
    if (this.open() > 0) {
      this.world.violations.push(`start #${start.n} (${access.mode}) while ${this.open()} session(s) are open`);
    }
    if (id !== this.world.current) this.world.violations.push(`start of ${id} while ${this.world.current} is chosen`);
    this.starts.push(start);
    this.events.push(`start ${access.mode}`);
    this.shouldEnd = false;
    this.pending = start;
    this.world.later(() => {
      const was = this.pending;
      this.pending = null;
      if (was === null) return;
      // A voice start that the browser refuses: the SDK reports onError, nothing connects.
      if (was.mode === "voice" && this.world.micDenied) {
        this.events.push("error NotAllowedError");
        this.onError("NotAllowedError: Permission denied");
        return;
      }
      if (this.world.random() < 0.06) return; // failed without a word — only the time bound notices
      if (this.shouldEnd) {
        this.world.later(() => {
          this.ends.push(was);
          this.events.push(`end ${was.mode}`);
          this.onDisconnect();
        });
        return;
      }
      this.live = was;
      this.events.push(`connected ${was.mode}`);
      this.onConnect();
    });
  }

  end(): void {
    this.shouldEnd = true;
    if (this.live !== null) {
      const was = this.live;
      this.world.later(() => {
        if (this.live !== was) return;
        this.live = null;
        this.ends.push(was);
        this.events.push(`end ${was.mode}`);
        this.onDisconnect();
      });
    }
  }

  hangUp(): void {
    if (this.live === null) return;
    const was = this.live;
    this.world.later(() => {
      if (this.live !== was) return;
      this.live = null;
      this.ends.push(was);
      this.events.push(`hangup ${was.mode}`);
      this.onDisconnect();
    });
  }
}

type Setup = ReturnType<typeof setup>;

function setup(seed: number, options: { settleOrder?: string[] } = {}) {
  const world = new World(seed);
  const provider = new FakeProvider(world);
  const transcript: string[] = [];
  const notices: number[] = [];
  const failures: VoiceFailure[] = [];
  /** What each failed voice start threw, as the controller handed it on. */
  const causes: unknown[] = [];
  const limitsRecorded: number[] = [];
  const boundsRecorded: number[] = [];
  const settleOrder = options.settleOrder ?? [];

  const session = createTutorSession({
    fetchAccess: (mode) =>
      new Promise((resolve, reject) => {
        world.later(() => {
          // Asked before the die is cast, so that a run without a refusal draws what it always drew.
          if (mode === "voice" && world.voiceAccessRefusal !== null) {
            reject(world.voiceAccessRefusal);
            return;
          }
          if (world.random() < 0.08) {
            reject(new Error("no token"));
            return;
          }
          const limits = { voiceIdleSeconds: world.voiceIdleSeconds, voiceReplyWaitSeconds: world.voiceReplyWaitSeconds };
          resolve(
            mode === "voice"
              ? { mode, token: "tok", ...limits }
              : { mode, signedUrl: "wss://fake.test/conversation", ...limits },
          );
        });
      }),
    start: (access, variables) => {
      // As the hook does: both limits are the host's answer, recorded at every start.
      limitsRecorded.push(access.voiceIdleSeconds);
      voice.setVoiceIdleSeconds(access.voiceIdleSeconds);
      boundsRecorded.push(access.voiceReplyWaitSeconds);
      voice.setVoiceReplyWaitSeconds(access.voiceReplyWaitSeconds);
      provider.start(access, variables);
    },
    end: () => provider.end(),
    connectTimeoutMs: 1,
    disconnectWaitMs: 1,
    setTimer: (callback) => world.later(callback, true),
    clearTimer: (handle) => world.cancel(handle),
  });
  provider.onConnect = () => {
    session.onConnect();
    voice.onConnected();
  };
  provider.onDisconnect = () => {
    session.onDisconnect();
    voice.onDisconnected();
  };
  provider.onError = (message) => session.onError(message);

  const pipeline = createTurnPipeline({
    isConnected: session.isConnected,
    sessionVariables: () => ({
      canvas_markdown: "",
      subexercise_id: world.current,
      subexercise_md: `the task of ${world.current}`,
      context_revision: "r1",
    }),
    openConversation: (variables, cancel, mode) => session.open(variables, cancel, mode),
    buildWire: (question) => question,
    deliver: (wire) => {
      if (provider.live === null) throw new Error("no conversation");
      transcript.push(`USER: ${wire}`);
    },
    closeConversation: session.close,
    sessionKey: () => world.current,
    sessionMode: () => voice.mode(),
  });

  const voice = createVoiceMode({
    reopen: (history) => pipeline.reopen(history),
    history: () => transcript.join("\n\n"),
    settleContext: async () => {
      settleOrder.push("settle");
      await settle();
    },
    onSilence: (seconds) => {
      notices.push(seconds);
      transcript.push(`NOTICE: voice ended after ${seconds} s`);
    },
    onFailure: (failure, _message, cause) => {
      failures.push(failure);
      causes.push(cause);
      provider.events.push(`failure ${failure}`);
    },
    setTimer: (callback, ms, counts) => world.later(callback, true, ms, timerLabel(counts)),
    clearTimer: (handle) => world.cancel(handle),
    now: () => world.clock,
  });

  return { world, provider, session, pipeline, voice, transcript, notices, failures, causes, limitsRecorded, boundsRecorded, settleOrder };
}

async function drain(world: World): Promise<void> {
  for (let guard = 0; guard < 400; guard += 1) {
    await settle();
    if (!world.step()) break;
  }
  await settle();
}

/** Callbacks and replies only — every timer keeps waiting (a voice session stays up). */
async function drainCallbacks(world: World): Promise<void> {
  for (let guard = 0; guard < 400; guard += 1) {
    await settle();
    if (!world.queue.some((task) => !task.timer)) break;
    world.step();
  }
  await settle();
}

/** A seed under which the first voice session connects and nothing fails on the way. */
async function connectedSetup(predicate: (s: Setup) => boolean, make: (seed: number) => Setup, drive: (s: Setup) => Promise<void>): Promise<Setup> {
  for (let seed = 1; seed < 200; seed += 1) {
    const s = make(seed);
    await drive(s);
    if (predicate(s)) return s;
  }
  assert.fail("no seed under which the run went through");
}

// --- 1. The transitions, one by one ---------------------------------------------------

test("text → voice: the text session ends before the voice session starts, and the chat travels as chat_history", async () => {
  const s = await connectedSetup(
    (s) => s.provider.live?.mode === "voice" && s.provider.starts.length === 2,
    (seed) => setup(seed),
    async (s) => {
      void s.pipeline.ensureOpen("").catch(() => undefined);
      await drain(s.world);
      if (s.provider.live?.mode !== "text") return;
      await s.pipeline.send({ question: "How do I start?", history: "" });
      s.transcript.push("TUTOR: Look at the left side.");
      void s.voice.startVoice();
      await drainCallbacks(s.world);
    },
  );
  assert.deepEqual(s.world.violations, []);
  assert.deepEqual(
    s.provider.starts.map((start) => start.mode),
    ["text", "voice"],
  );
  // The order at the SDK: the text session is gone before voice is started.
  const events = s.provider.events;
  assert.ok(events.indexOf("end text") < events.indexOf("start voice"), events.join(" | "));
  // The visible chat went along — as the variable, the way (b) of the addendum.
  assert.equal(s.provider.starts[1].history, "USER: How do I start?\n\nTUTOR: Look at the left side.");
  assert.equal(s.voice.getView().mode, "voice");
  assert.equal(s.voice.getView().switching, null);
  // The context was settled before the old session was ended.
  assert.ok(s.settleOrder.includes("settle"));
  assert.ok(events.indexOf("end text") > 0);
});

test("voice → text by End-Call: the voice session ends first, a text session follows, no notice", async () => {
  const s = await connectedSetup(
    (s) => s.provider.starts.length === 3 && s.provider.live?.mode === "text",
    (seed) => setup(seed),
    async (s) => {
      void s.pipeline.ensureOpen("").catch(() => undefined);
      await drain(s.world);
      void s.voice.startVoice();
      await drainCallbacks(s.world);
      if (s.provider.live?.mode !== "voice") return;
      void s.voice.endVoice();
      await drainCallbacks(s.world);
    },
  );
  assert.deepEqual(s.world.violations, []);
  assert.deepEqual(
    s.provider.starts.map((start) => start.mode),
    ["text", "voice", "text"],
  );
  const events = s.provider.events;
  assert.ok(events.lastIndexOf("end voice") < events.lastIndexOf("start text"), events.join(" | "));
  assert.deepEqual(s.notices, []);
  assert.deepEqual(s.world.idleTimers(), [], "a silence timer survives the End-Call");
  assert.deepEqual(s.world.replyWaitTimers(), [], "the bound of a waiting survives the End-Call");
  assert.equal(s.voice.getView().mode, "text");
});

test("silence: after voiceIdleSeconds without a turn, voice ends by itself, a text session follows, and the chat says so", async () => {
  const s = await connectedSetup(
    (s) => s.notices.length === 1 && s.provider.live?.mode === "text",
    (seed) => {
      const made = setup(seed);
      made.world.voiceIdleSeconds = 7; // the host's row, not 10
      return made;
    },
    async (s) => {
      void s.pipeline.ensureOpen("").catch(() => undefined);
      await drain(s.world);
      // A seed whose text session never came is not the course this test is about.
      // Read through a function: the mode changes under the calls below, and a
      // narrowed property would tell the type checker it cannot.
      const liveMode = (): string | undefined => s.provider.live?.mode;
      if (liveMode() !== "text") return;
      void s.voice.startVoice();
      await drainCallbacks(s.world); // the timer must still be waiting afterwards
      if (s.provider.live?.mode !== "voice") return;
      assert.deepEqual(s.world.idleTimers(), [7000], "the silence timer is not armed with the host's limit");
      await drain(s.world); // now only the timer waits — it fires
    },
  );
  assert.deepEqual(s.world.violations, []);
  assert.deepEqual(s.notices, [7]);
  assert.ok(s.transcript.at(-1)?.startsWith("NOTICE: voice ended after 7 s"));
  assert.deepEqual(
    s.provider.starts.map((start) => start.mode),
    ["text", "voice", "text"],
  );
  // The limit came from the access answer at every start — never a constant.
  assert.ok(s.limitsRecorded.every((limit) => limit === 7));
});

test("the silence timer rests while the tutor speaks and runs on with what was left — only a turn of the learner fills it, and then it rests until the tutor has replied", async () => {
  const s = await connectedSetup(
    (s) => s.provider.live?.mode === "voice",
    (seed) => setup(seed),
    async (s) => {
      void s.pipeline.ensureOpen("").catch(() => undefined);
      await drain(s.world);
      void s.voice.startVoice();
      await drainCallbacks(s.world);
    },
  );
  assert.deepEqual(s.world.idleTimers(), [10000]);
  assert.equal(s.voice.getView().idleRemainingMs, 10000);

  // 4 s of silence, then the tutor speaks: no timer waits. Draining everything now ends nothing.
  s.world.clock += 4000;
  assert.equal(s.voice.getView().idleRemainingMs, 6000);
  s.voice.onTutorSpeaking(true);
  assert.deepEqual(s.world.idleTimers(), [], "the timer runs while the tutor speaks");
  await drain(s.world);
  assert.equal(s.voice.getView().mode, "voice");
  assert.deepEqual(s.notices, []);
  assert.equal(s.provider.live?.mode, "voice");

  // The tutor speaks for 2 s. That time is not the learner's silence: the rest holds.
  s.world.clock += 2000;
  assert.equal(s.voice.getView().idleRemainingMs, 6000, "the tutor's speaking was counted as silence of the learner");

  // The tutor stops: the timer runs on with what was left — it does not start over (order 56a §2).
  s.voice.onTutorSpeaking(false);
  assert.deepEqual(s.world.idleTimers(), [6000], "the timer started over when the tutor stopped speaking");

  // The tutor asks again, right away: nothing is used up, nothing is given back.
  s.voice.onTutorSpeaking(true);
  s.world.clock += 2000;
  s.voice.onTutorSpeaking(false);
  assert.deepEqual(s.world.idleTimers(), [6000]);

  /*
   * A turn of the learner: the count is full again — and since order 56b it
   * **rests**, because now the learner waits for the tutor. What runs instead is
   * the bound of that waiting, the host's number (one timer, of the other kind).
   * Until order 56b the silence timer ran from here with the full limit; the
   * line that held that is the one changed.
   */
  s.world.clock += 1000;
  s.voice.onUserTurn();
  assert.deepEqual(s.world.idleTimers(), [], "the learner's waiting for the tutor is counted as silence");
  assert.deepEqual(s.world.replyWaitTimers(), [255000]);
  assert.equal(s.voice.getView().idleRemainingMs, 10000);
  assert.equal(s.voice.getView().turn, "waiting");

  // The tutor thinks for 30 s — three times the limit. Nothing is used up, voice stays on.
  s.world.clock += 30000;
  assert.equal(s.voice.getView().idleRemainingMs, 10000);
  assert.equal(s.voice.getView().mode, "voice");

  // The tutor begins to reply: the waiting is over, its bound is gone, the count rests on.
  s.voice.onTutorSpeaking(true);
  assert.deepEqual(s.world.replyWaitTimers(), [], "the bound of the waiting outlives the tutor's reply");
  assert.deepEqual(s.world.idleTimers(), []);
  assert.equal(s.voice.getView().turn, "tutor");

  // The reply ends: now it is the learner's turn, and the full limit runs.
  s.world.clock += 5000;
  s.voice.onTutorSpeaking(false);
  assert.deepEqual(s.world.idleTimers(), [10000]);
  assert.equal(s.voice.getView().turn, "learner");

  // A turn while the tutor speaks: the count is full again, and the learner waits for the tutor's NEXT speech —
  // the end of the one under way starts nothing.
  s.world.clock += 3000;
  s.voice.onTutorSpeaking(true);
  s.voice.onUserTurn();
  assert.deepEqual(s.world.idleTimers(), []);
  s.voice.onTutorSpeaking(false);
  assert.deepEqual(s.world.idleTimers(), [], "the end of a speech that was under way ended the learner's waiting");
  assert.deepEqual(s.world.replyWaitTimers(), [255000]);
  s.voice.onTutorSpeaking(true);
  assert.deepEqual(s.world.replyWaitTimers(), []);
  s.voice.onTutorSpeaking(false);
  assert.deepEqual(s.world.idleTimers(), [10000]);

  // Nothing else waits — the timer fires, voice ends.
  await drain(s.world);
  assert.deepEqual(s.notices, [10]);
  assert.equal(s.voice.getView().mode, "text");
  assert.equal(s.voice.getView().idleRemainingMs, null);
  assert.equal(s.voice.getView().turn, null);
  assert.deepEqual(s.world.violations, []);
});

test("the limit is the host's answer: a changed row changes the timer, with no constant in between", async () => {
  for (const limit of [5, 25, 300]) {
    const s = await connectedSetup(
      (s) => s.provider.live?.mode === "voice",
      (seed) => {
        const made = setup(seed);
        made.world.voiceIdleSeconds = limit;
        return made;
      },
      async (s) => {
        void s.pipeline.ensureOpen("").catch(() => undefined);
        await drain(s.world);
        void s.voice.startVoice();
        await drainCallbacks(s.world);
      },
    );
    assert.deepEqual(s.world.idleTimers(), [limit * 1000], `limit ${limit}`);
    assert.equal(s.voice.getView().voiceIdleSeconds, limit);
  }
});

test("a refused microphone: voice fails softly, the text session is restored, one sentence says why", async () => {
  const s = await connectedSetup(
    (s) => s.failures.length === 1 && s.provider.live?.mode === "text" && s.provider.starts.length === 3,
    (seed) => {
      const made = setup(seed);
      made.world.micDenied = true;
      return made;
    },
    async (s) => {
      void s.pipeline.ensureOpen("").catch(() => undefined);
      await drain(s.world);
      void s.voice.startVoice();
      await drain(s.world);
    },
  );
  assert.deepEqual(s.world.violations, []);
  assert.deepEqual(s.failures, ["microphone_denied"]);
  assert.deepEqual(
    s.provider.starts.map((start) => start.mode),
    ["text", "voice", "text"],
  );
  assert.equal(s.voice.getView().mode, "text");
  assert.equal(s.voice.getView().switching, null);
  // The sentence comes after the text session is back — a connect would clear it otherwise.
  const events = s.provider.events;
  assert.ok(events.lastIndexOf("start text") < events.indexOf("failure microphone_denied"), events.join(" | "));
  assert.equal(classifyVoiceFailure("NotAllowedError: Permission denied"), "microphone_denied");
  assert.equal(classifyVoiceFailure("The connection to the tutor was not established in time."), "voice_failed");
});

test("the agent hangs up in voice: voice is over, and the next message builds a text session", async () => {
  const s = await connectedSetup(
    (s) => s.provider.starts.length === 3 && s.provider.live?.mode === "text",
    (seed) => setup(seed),
    async (s) => {
      void s.pipeline.ensureOpen("").catch(() => undefined);
      await drain(s.world);
      void s.voice.startVoice();
      await drainCallbacks(s.world);
      if (s.provider.live?.mode !== "voice") return;
      s.provider.hangUp();
      await drainCallbacks(s.world);
      if (s.voice.getView().mode !== "text") return;
      void s.pipeline.send({ question: "still there?", history: "" });
      await drain(s.world);
    },
  );
  assert.deepEqual(s.world.violations, []);
  assert.deepEqual(
    s.provider.starts.map((start) => start.mode),
    ["text", "voice", "text"],
  );
  assert.ok(s.provider.events.includes("hangup voice"));
});

test("a change of subexercise in voice ends the session, and the mode falls back to text", async () => {
  const s = await connectedSetup(
    (s) => s.voice.getView().mode === "text" && s.provider.open() === 0 && s.provider.ends.some((e) => e.mode === "voice"),
    (seed) => setup(seed),
    async (s) => {
      void s.pipeline.ensureOpen("").catch(() => undefined);
      await drain(s.world);
      void s.voice.startVoice();
      await drainCallbacks(s.world);
      if (s.provider.live?.mode !== "voice") return;
      s.world.current = "sub_b";
      void s.pipeline.sessionChanged();
      await drain(s.world);
    },
  );
  assert.deepEqual(s.world.violations, []);
  assert.equal(s.provider.live, null);
  assert.equal(s.provider.pending, null);
});

// --- 2. The invariant, as a count over random runs -----------------------------------

const PARTS = ["sub_a", "sub_b", "sub_c"];

/**
 * Floors of the steps on which the learner waited for the tutor (order 56b) —
 * each about half of what its walks reached when the floor was set, measured on
 * 2026-10-05: 58 over the 300 walks of order 56, 1100 over the 200 walks with
 * many turns. A walk in which nobody ever waits holds every invariant of the
 * waiting without having looked at it.
 */
const WALK_WAITINGS_AT_LEAST = 25;
const TURN_HEAVY_WAITINGS_AT_LEAST = 500;

type RunResult = {
  violations: string[];
  starts: number;
  voiceStarts: number;
  switches: number;
  silences: number;
  maxOpen: number;
  /** Steps after which the learner was waiting for the tutor (order 56b). */
  waitings: number;
  turnsSeen: Set<VoiceTurn>;
};

/**
 * `turnShare`: while a voice session stands, the share of steps that are a turn
 * of the learner or a change of the tutor's speaking **instead of** a step of
 * the walk of order 56 — drawn from the walk's own generator, so that with `0`
 * (the default) the walk is the one of order 56, step for step, and nothing is
 * drawn for it. Without it a walk tears a voice session down again before much
 * can happen in it.
 */
async function walk(seed: number, steps: number, turnShare = 0): Promise<RunResult> {
  const s = setup(seed);
  const { world, provider, pipeline, voice } = s;
  let switches = 0;
  let maxOpen = 0;
  let waitings = 0;
  const turnsSeen = new Set<VoiceTurn>();
  // Its own generator, so that the walk itself is the one of order 56, step for step.
  const tick = generator(seed ^ 0x5bd1e995);
  /*
   * The count: `open()` is what `startSession` opened and no `endSession` (or
   * hang-up) has closed yet — a pending start included, because the SDK holds a
   * lock for it. Read after every step, never from the controller's state.
   */
  const observe = (where: string) => {
    maxOpen = Math.max(maxOpen, provider.open());
    if (provider.open() > 1) world.violations.push(`${where}: ${provider.open()} sessions open`);
    /*
     * Order 56a: whatever the walk did, there is at most one silence timer, it
     * never waits for longer than the host's limit (nothing ever gives the
     * learner's silence time back beyond it), and never for less than nothing.
     */
    const timers = world.idleTimers();
    if (timers.length > 1) world.violations.push(`${where}: ${timers.length} silence timers wait`);
    for (const ms of timers) {
      if (ms < 0 || ms > world.voiceIdleSeconds * 1000) world.violations.push(`${where}: a silence timer of ${ms} ms`);
    }
    /*
     * Order 56b: at most one bound of a waiting, and it is the host's number —
     * and never both kinds at once: while the learner waits for the tutor, no
     * silence is counted. What the controller says of itself agrees with the
     * timers it has set, and a silence timer runs on the learner's turn only.
     */
    const bounds = world.replyWaitTimers();
    if (bounds.length > 1) world.violations.push(`${where}: ${bounds.length} bounds of a waiting run`);
    for (const ms of bounds) {
      if (ms !== world.voiceReplyWaitSeconds * 1000) world.violations.push(`${where}: a bound of ${ms} ms`);
    }
    if (bounds.length > 0 && timers.length > 0) world.violations.push(`${where}: silence is counted while the learner waits`);
    const view = voice.getView();
    if ((view.turn === "waiting") !== (bounds.length === 1)) world.violations.push(`${where}: turn ${view.turn} with ${bounds.length} bound(s)`);
    if (view.idleTimerArmed !== (timers.length === 1)) world.violations.push(`${where}: idleTimerArmed ${view.idleTimerArmed} with ${timers.length} timer(s)`);
    if (timers.length === 1 && view.turn !== "learner") world.violations.push(`${where}: silence is counted on the turn of "${view.turn}"`);
    if (view.turn !== null) turnsSeen.add(view.turn);
    if (view.turn === "waiting") waitings += 1;
  };

  for (let index = 0; index < steps; index += 1) {
    if (turnShare > 0 && provider.live?.mode === "voice" && tick() < turnShare) {
      // Order 56b: the events the waiting is made of — a turn, the tutor begins, the tutor stops.
      const pick = tick();
      if (pick < 0.5) voice.onUserTurn();
      else voice.onTutorSpeaking(pick < 0.75);
      world.clock += Math.floor(tick() * 4000);
      await settle();
      observe(`step ${index}`);
      continue;
    }
    const roll = world.random();
    if (roll < 0.12) {
      void pipeline.ensureOpen("").catch(() => undefined);
    } else if (roll < 0.24) {
      void pipeline.send({ question: `q${index}`, history: "" });
    } else if (roll < 0.36) {
      world.micDenied = world.random() < 0.15;
      void voice.startVoice();
    } else if (roll < 0.44) {
      void voice.endVoice();
    } else if (roll < 0.52) {
      const next = PARTS.filter((part) => part !== world.current)[Math.floor(world.random() * 2)];
      world.current = next;
      switches += 1;
      void pipeline.sessionChanged();
    } else if (roll < 0.56) {
      void pipeline.close();
    } else if (roll < 0.6) {
      provider.hangUp();
    } else if (roll < 0.66) {
      voice.onTutorSpeaking(world.random() < 0.5);
    } else if (roll < 0.7) {
      voice.onUserTurn();
    } else {
      world.step();
    }
    // Time passes between the steps — up to 4 s, so that rests of every size occur.
    world.clock += Math.floor(tick() * 4000);
    await settle();
    observe(`step ${index}`);
  }
  await drain(world);
  observe("end");
  return {
    violations: world.violations,
    starts: provider.starts.length,
    voiceStarts: provider.starts.filter((start) => start.mode === "voice").length,
    switches,
    silences: s.notices.length,
    maxOpen,
    waitings,
    turnsSeen,
  };
}

test("invariant: over 300 random runs through every transition, the SDK never has more than one session open", async () => {
  let starts = 0;
  let voiceStarts = 0;
  let switches = 0;
  let silences = 0;
  let maxOpen = 0;
  let waitings = 0;
  const turnsSeen = new Set<VoiceTurn>();
  for (let seed = 1; seed <= 300; seed += 1) {
    const result = await walk(seed, 60);
    assert.deepEqual(result.violations, [], `seed ${seed}:\n${result.violations.join("\n")}`);
    starts += result.starts;
    voiceStarts += result.voiceStarts;
    switches += result.switches;
    silences += result.silences;
    maxOpen = Math.max(maxOpen, result.maxOpen);
    waitings += result.waitings;
    for (const turn of result.turnsSeen) turnsSeen.add(turn);
  }
  // Floors: the runs did what they are about.
  assert.ok(starts >= 600, `only ${starts} starts`);
  assert.ok(voiceStarts >= 150, `only ${voiceStarts} voice starts`);
  assert.ok(switches >= 300, `only ${switches} part switches`);
  assert.ok(silences >= 20, `only ${silences} silence ends`);
  assert.equal(maxOpen, 1, "no run ever had a session open — the count counted nothing");
  // Order 56b: the walks really passed through all three states, and through the waiting often.
  assert.deepEqual([...turnsSeen].sort(), ["learner", "tutor", "waiting"]);
  assert.ok(waitings >= WALK_WAITINGS_AT_LEAST, `only ${waitings} steps on which the learner waited for the tutor`);
});

test("order 56b, invariant: in 200 walks with many turns of the learner, silence is never counted while the learner waits — and the SDK still never has two sessions", async () => {
  let waitings = 0;
  let silences = 0;
  let voiceStarts = 0;
  let maxOpen = 0;
  const turnsSeen = new Set<VoiceTurn>();
  for (let seed = 1; seed <= 200; seed += 1) {
    const result = await walk(seed, 60, 0.8);
    assert.deepEqual(result.violations, [], `seed ${seed}:\n${result.violations.join("\n")}`);
    waitings += result.waitings;
    silences += result.silences;
    voiceStarts += result.voiceStarts;
    maxOpen = Math.max(maxOpen, result.maxOpen);
    for (const turn of result.turnsSeen) turnsSeen.add(turn);
  }
  assert.deepEqual([...turnsSeen].sort(), ["learner", "tutor", "waiting"]);
  assert.ok(waitings >= TURN_HEAVY_WAITINGS_AT_LEAST, `only ${waitings} steps on which the learner waited for the tutor`);
  assert.ok(voiceStarts >= 100, `only ${voiceStarts} voice starts`);
  assert.ok(silences >= 20, `only ${silences} silence ends`);
  assert.equal(maxOpen, 1, "no run ever had a session open — the count counted nothing");
});

test("the platform's silence placeholder is no turn of the learner — a real transcript is", () => {
  for (const placeholder of ["...", "…", " ... ", ""]) assert.equal(isSilencePlaceholder(placeholder), true, JSON.stringify(placeholder));
  for (const turn of ["x", "... and then?", "8k - 7 = 3k + 12", "Yes."]) assert.equal(isSilencePlaceholder(turn), false, turn);
  const hook = code("src/features/tutor-agent/useTutorAgent.ts");
  // Read before the turn counts and before the bubble is made — in the user branch of onMessage.
  const branch = hook.slice(hook.indexOf('if (role === "user") {'), hook.indexOf("voiceModeRef.current?.onUserTurn();"));
  assert.ok(branch.includes("if (isSilencePlaceholder(text)) return;"), "the placeholder is counted as a turn");
});

// --- 3. The hook, structurally: what only a browser could show otherwise -------------

test("useTutorAgent records the host's silence limit from the access, and the tutor's speaking at the controller", () => {
  const hook = code("src/features/tutor-agent/useTutorAgent.ts");
  assert.ok(hook.includes("setVoiceIdleSeconds(access.voiceIdleSeconds)"), "the silence limit is not taken from the access answer");
  assert.ok(!/setVoiceIdleSeconds\(\s*\d/.test(hook), "the silence limit is a constant in the hook");
  assert.ok(hook.includes("voiceMode.onTutorSpeaking(conversation.isSpeaking)"), "the controller is not told when the tutor speaks");
  assert.ok(hook.includes("sessionMode: () => voiceModeRef.current?.mode()"), "the pipeline does not read the mode from the controller");
  // The SDK's callbacks reach the controller: connect, disconnect, and the learner's turns.
  for (const call of ["voiceModeRef.current?.onConnected()", "voiceModeRef.current?.onDisconnected()", "voiceModeRef.current?.onUserTurn()", "voiceMode.onUserTurn()"]) {
    assert.ok(hook.includes(call), `${call} is not wired`);
  }
  // No second way to change the mode: the controller's two functions are what the port gets.
  assert.ok(hook.includes("startVoice: voiceMode.startVoice") && hook.includes("endVoice: voiceMode.endVoice"));
  const controller = code("src/features/tutor-agent/voiceMode.ts");
  assert.equal(controller.split("deps.reopen(").length - 1, 3, "the controller changes sessions by something other than reopen");
});

test("after a refused microphone, the next Speak arms the silence timer like the first one would", async () => {
  const s = await connectedSetup(
    (s) => s.failures.length === 1 && s.provider.live?.mode === "voice",
    (seed) => {
      const made = setup(seed);
      made.world.micDenied = true;
      return made;
    },
    async (s) => {
      void s.pipeline.ensureOpen("").catch(() => undefined);
      await drain(s.world);
      void s.voice.startVoice(); // refused
      await drainCallbacks(s.world);
      if (s.failures.length !== 1 || s.provider.live?.mode !== "text") return;
      s.world.micDenied = false;
      void s.voice.startVoice(); // allowed now
      await drainCallbacks(s.world);
    },
  );
  assert.deepEqual(s.world.violations, []);
  assert.equal(s.voice.getView().idleTimerArmed, true, "no silence timer after the second Speak");
  assert.deepEqual(s.world.idleTimers(), [10000]);
  await drain(s.world);
  assert.deepEqual(s.notices, [10]);
  assert.equal(s.voice.getView().mode, "text");
});

// --- 4. Order 56a: the silence is the learner's — on a clock -------------------------

/**
 * A clock with timers. Time passes only when the test lets it; a timer that
 * comes due on the way fires at its own moment, not at the end of the step.
 */
class Clock {
  t = 0;
  private timers: { due: number; run: () => void; counts: VoiceTimer }[] = [];
  readonly now = (): number => this.t;
  readonly setTimer = (run: () => void, ms: number, counts: VoiceTimer): unknown => {
    const timer = { due: this.t + ms, run, counts };
    this.timers.push(timer);
    return timer;
  };
  readonly clearTimer = (handle: unknown): void => {
    this.timers = this.timers.filter((timer) => timer !== handle);
  };
  /** What the timers set right now count (order 56b) — the learner's silence, the bound of a waiting, or nothing. */
  armed(): VoiceTimer[] {
    return this.timers.map((timer) => timer.counts).sort();
  }
  advance(ms: number): void {
    const end = this.t + ms;
    for (;;) {
      const next = this.timers.filter((timer) => timer.due <= end).sort((a, b) => a.due - b.due)[0];
      if (next === undefined) break;
      this.clearTimer(next);
      this.t = next.due;
      next.run();
    }
    this.t = end;
  }
}

/**
 * The real controller in a standing voice session, on that clock. `reopen` is
 * what the pipeline's is as far as the controller can see: the old session
 * disconnects, the new one records the host's two limits and connects.
 *
 * `replyWaitSeconds` is the host's bound of a waiting for the tutor (order 56b);
 * 255 is what a host with its default rows names. `null` leaves the controller
 * untold — which the hook never does, and which one test of section 5 is about.
 */
async function voiceOnClock(limitSeconds: number, replyWaitSeconds: number | null = 255) {
  const clock = new Clock();
  const ended: { at: number; seconds: number }[] = [];
  const voice = createVoiceMode({
    reopen: async () => {
      voice.onDisconnected();
      voice.setVoiceIdleSeconds(limitSeconds);
      if (replyWaitSeconds !== null) voice.setVoiceReplyWaitSeconds(replyWaitSeconds);
      voice.onConnected();
    },
    history: () => "",
    settleContext: async () => undefined,
    onSilence: (seconds) => ended.push({ at: clock.t, seconds }),
    onFailure: () => undefined,
    setTimer: clock.setTimer,
    clearTimer: clock.clearTimer,
    now: clock.now,
  });
  await voice.startVoice();
  assert.equal(voice.getView().mode, "voice");
  assert.equal(voice.getView().idleRemainingMs, limitSeconds * 1000);
  return { clock, voice, ended };
}

/**
 * The sequence of the order, as it is written there:
 *
 * > Eine Folge „Nutzer still, Tutor fragt nach (2 s), still, Tutor fragt nach
 * > (2 s), still" endet nach `voiceIdleSeconds` **reiner Nutzerstille**,
 * > unabhängig von der Zahl der Nachfragen.
 * >
 * > — order 56a, "Nachweis", quoted, not translated
 *
 * The learner says nothing. Every `gapMs` of silence the tutor asks for
 * `askMs`. Returned: how much silence of the learner had passed when voice
 * ended, how often the tutor had asked by then, and the wall time.
 */
async function silentLearner(limitSeconds: number, gapMs: number, askMs: number) {
  const { clock, voice, ended } = await voiceOnClock(limitSeconds);
  let silence = 0;
  let asked = 0;
  // Far more check-ins than any limit here needs: a run that is still in voice after them never ends.
  for (let round = 0; round < 2000 && ended.length === 0; round += 1) {
    const from = clock.t;
    clock.advance(gapMs);
    if (ended.length > 0) {
      silence += ended[0].at - from;
      break;
    }
    silence += gapMs;
    voice.onTutorSpeaking(true);
    clock.advance(askMs);
    voice.onTutorSpeaking(false);
    asked += 1;
  }
  await settle();
  return { silence, asked, wall: ended[0]?.at ?? null, ended, voice };
}

test("order 56a: a silent learner ends voice after voiceIdleSeconds of their own silence — however often the tutor asks", async () => {
  const seen = new Set<number>();
  for (const limit of [5, 7, 10, 25, 60]) {
    // From a tutor that asks twice a second to one that asks once just before the limit, and one that never gets to.
    for (const gapMs of [500, 1000, 3000, 7000, 9000, limit * 1000 - 1, limit * 1000, limit * 1000 + 5000]) {
      const run = await silentLearner(limit, gapMs, 2000);
      const where = `limit ${limit} s, the tutor asks every ${gapMs} ms`;
      assert.equal(run.ended.length, 1, `${where}: voice never ended — after ${run.asked} check-ins the learner's silence was ${run.silence} ms`);
      // The assurance: the learner's own silence, to the millisecond, whatever the tutor did.
      assert.equal(run.silence, limit * 1000, `${where}: voice ended after ${run.silence} ms of the learner's silence`);
      assert.equal(run.ended[0].seconds, limit, `${where}: the chat line names another limit`);
      // And the wall clock: that silence plus the time the tutor spent asking, nothing else.
      assert.equal(run.wall, limit * 1000 + run.asked * 2000, where);
      assert.equal(run.voice.getView().mode, "text", where);
      seen.add(run.asked);
    }
  }
  // "Unabhängig von der Zahl der Nachfragen": the runs differed in exactly that number.
  assert.ok(seen.has(0), "no run without a check-in");
  assert.ok(seen.has(1), "no run with exactly one check-in");
  assert.ok([...seen].some((asked) => asked >= 100), `no run with many check-ins: ${[...seen].join(", ")}`);
  assert.ok(seen.size >= 10, `only ${seen.size} different numbers of check-ins`);
});

test("order 56a: the agent of the browser run — it asks after 7 s and then keeps asking; with a limit of 10 s voice ends, where it never did", async () => {
  // Report 56 §0.4: the first check-in after 7 s, 2 s long here; under the rule of order 56 the
  // timer started over after each one and the 10 s were never reached (63 s and 143 s in the browser).
  const run = await silentLearner(10, 7000, 2000);
  assert.equal(run.ended.length, 1, "voice did not end by itself although the learner never said a word");
  assert.equal(run.asked, 1);
  assert.equal(run.silence, 10_000);
  assert.equal(run.wall, 12_000); // 7 s of silence, 2 s of the tutor, 3 s of silence
});

/*
 * Here stood "order 56a, property: over 400 random courses of silence, tutor
 * speech and turns, voice ends exactly when the learner's silence since their
 * last turn reaches the limit". Its model had one number that a turn refilled
 * and silence used up from the very next millisecond on — the rule of order
 * 56a, in which the learner's waiting for the tutor counted as silence. Order
 * 56b changes exactly that, so the property went with the rule; its successor
 * is the property of section 5, whose model knows the three states. What order
 * 56a showed about check-ins — the two tests above — holds unchanged: no turn
 * of the learner occurs in them.
 */

test("order 56a: the limit of that count is the host's row, and the clock is injected — no constant, no wall clock in the controller", () => {
  const controller = code("src/features/tutor-agent/voiceMode.ts");
  // The one place the full limit is put on the count, and it is the host's value.
  assert.equal(controller.split("idleRemainingMs = voiceIdleSeconds * 1000").length - 1, 1, "the count is not filled from the host's limit at one place");
  assert.ok(!/idleRemainingMs = \d/.test(controller), "the count is filled with a constant");
  // Time is read through the injected clock only.
  assert.ok(!controller.includes("Date.now("), "the controller reads the wall clock");
  assert.equal(controller.split("performance.now()").length - 1, 1, "the controller reads the clock at more than its one default");
});

// --- 5. Order 56b: silence counts only on the learner's turn — on the same clock ------

/**
 * The rule of order 56b as plain arithmetic, with nothing of the controller in
 * it: no timer, no rest that is paused and resumed. Time is handed out piece by
 * piece to whoever's turn it is, and only the pieces that fall on the learner's
 * own turn are taken off the silence they have left.
 *
 * ```text
 * the learner waits   the piece goes to the waiting; at the host's bound the waiting is over
 * the tutor speaks    the piece is nobody's silence
 * the learner's turn  the piece is the learner's silence; when none is left, voice ends
 * ```
 */
class TurnModel {
  t = 0;
  left: number;
  speaking = false;
  waiting = false;
  waitLeft = 0;
  end: number | null = null;
  /** The learner's silence on their own turn since the count was last full — what the order's sentence is about. */
  ownSilence = 0;
  /** Did the waiting since the last turn run into the host's bound? */
  boundReached = false;
  /** The longest waiting that the tutor ended by beginning to speak, in ms. */
  longestAnsweredWait = 0;
  private waitedSince = 0;
  readonly limitMs: number;
  readonly boundMs: number;

  constructor(limitSeconds: number, boundSeconds: number) {
    this.limitMs = limitSeconds * 1000;
    this.boundMs = boundSeconds * 1000;
    this.left = this.limitMs;
  }

  advance(ms: number): void {
    let rest = ms;
    while (rest > 0 && this.end === null) {
      if (this.waiting) {
        const piece = Math.min(rest, this.waitLeft);
        this.t += piece;
        this.waitLeft -= piece;
        rest -= piece;
        if (this.waitLeft === 0) {
          this.waiting = false;
          this.boundReached = true;
        }
      } else if (this.speaking) {
        this.t += rest;
        rest = 0;
      } else {
        const piece = Math.min(rest, this.left);
        this.t += piece;
        this.left -= piece;
        this.ownSilence += piece;
        rest -= piece;
        if (this.left === 0) this.end = this.t;
      }
    }
  }

  turn(): void {
    this.left = this.limitMs;
    this.ownSilence = 0;
    this.waiting = true;
    this.waitLeft = this.boundMs;
    this.waitedSince = this.t;
    this.boundReached = false;
  }

  tutorBegins(): void {
    if (this.speaking) return;
    this.speaking = true;
    if (this.waiting) this.longestAnsweredWait = Math.max(this.longestAnsweredWait, this.t - this.waitedSince);
    this.waiting = false;
  }

  tutorStops(): void {
    this.speaking = false;
  }

  whose(): VoiceTurn {
    return this.waiting ? "waiting" : this.speaking ? "tutor" : "learner";
  }
}

/**
 * The real controller and the model, driven by the same events on the same
 * clock, and compared after every one of them: whose turn it is, what is left
 * of the silence and of the waiting, which timer runs — and that voice has not
 * ended as long as the model says the learner has silence left.
 */
async function onTurnRig(limitSeconds: number, boundSeconds: number) {
  const { clock, voice, ended } = await voiceOnClock(limitSeconds, boundSeconds);
  const model = new TurnModel(limitSeconds, boundSeconds);
  const seen = new Set<VoiceTurn>();

  const compare = (where: string) => {
    const armed = clock.armed();
    assert.ok(armed.length <= 1, `${where}: two timers at once — ${armed.join(" and ")}`);
    if (model.end !== null) return;
    assert.deepEqual(ended, [], `${where}: voice ended with ${model.left} ms of the learner's silence left`);
    const view = voice.getView();
    assert.equal(view.turn, model.whose(), `${where}: whose turn it is`);
    assert.equal(view.idleRemainingMs, model.left, `${where}: the rest of the silence`);
    assert.equal(view.replyWaitRemainingMs, model.waiting ? model.waitLeft : null, `${where}: the rest of the waiting`);
    const expected: VoiceTimer[] = model.waiting ? ["reply-wait"] : model.speaking ? [] : ["silence"];
    assert.deepEqual(armed, expected, `${where}: which timer runs on the turn of "${model.whose()}"`);
    seen.add(model.whose());
  };
  compare("after the connect");

  return {
    clock,
    voice,
    ended,
    model,
    seen,
    advance(ms: number, where = `after ${ms} ms`): void {
      clock.advance(ms);
      model.advance(ms);
      compare(where);
    },
    turn(where = "after a turn of the learner"): void {
      voice.onUserTurn();
      model.turn();
      compare(where);
    },
    tutorBegins(where = "the tutor begins to speak"): void {
      voice.onTutorSpeaking(true);
      model.tutorBegins();
      compare(where);
    },
    tutorStops(where = "the tutor stops speaking"): void {
      voice.onTutorSpeaking(false);
      model.tutorStops();
      compare(where);
    },
  };
}

test("order 56b: the three states, one after the other — the count runs on the learner's turn and nowhere else", async () => {
  const rig = await onTurnRig(10, 255);
  const { voice, clock } = rig;

  // After the connect it is the learner's turn: the count runs.
  assert.equal(voice.getView().turn, "learner");
  rig.advance(4000);
  assert.equal(voice.getView().idleRemainingMs, 6000);

  // A turn of the learner: the count is full and rests; the learner waits, for at most the host's 255 s.
  rig.turn();
  assert.equal(voice.getView().turn, "waiting");
  assert.equal(voice.getView().idleRemainingMs, 10_000);
  assert.equal(voice.getView().idleTimerArmed, false);
  assert.equal(voice.getView().replyWaitRemainingMs, 255_000);
  assert.deepEqual(clock.armed(), ["reply-wait"]);
  rig.advance(25_000); // the tutor thinks, or waits for a tool
  assert.equal(voice.getView().idleRemainingMs, 10_000);
  assert.equal(voice.getView().replyWaitRemainingMs, 230_000);

  // The tutor begins to speak: the waiting is over, the count rests while the tutor speaks.
  rig.tutorBegins();
  assert.equal(voice.getView().turn, "tutor");
  assert.equal(voice.getView().replyWaitRemainingMs, null);
  assert.deepEqual(clock.armed(), []);
  rig.advance(7000);
  assert.equal(voice.getView().idleRemainingMs, 10_000);

  // The reply ends: the learner's turn — the count runs, with the full limit the turn gave it.
  rig.tutorStops();
  assert.equal(voice.getView().turn, "learner");
  assert.deepEqual(clock.armed(), ["silence"]);
  rig.advance(3000);
  assert.equal(voice.getView().idleRemainingMs, 7000);

  // A check-in of the tutor, with no turn of the learner before it: it rests the count while it is spoken — and starts no waiting.
  rig.tutorBegins("the tutor checks in");
  assert.equal(voice.getView().turn, "tutor");
  rig.advance(4000);
  rig.tutorStops("the check-in ends");
  assert.equal(voice.getView().turn, "learner");
  assert.equal(voice.getView().idleRemainingMs, 7000);
  assert.deepEqual(clock.armed(), ["silence"]);

  // The learner stays silent: voice ends when their 7 s are used up — 50 s after the connect, 10 of them their own silence.
  rig.advance(6999);
  assert.deepEqual(rig.ended, []);
  rig.advance(1);
  await settle();
  assert.deepEqual(rig.ended, [{ at: 50_000, seconds: 10 }]);
  assert.equal(voice.getView().mode, "text");
  assert.equal(voice.getView().turn, null);
  assert.deepEqual(clock.armed(), []);
  assert.deepEqual([...rig.seen].sort(), ["learner", "tutor", "waiting"]);
});

/**
 * The directed test of the order, as it is written there:
 *
 * > Nutzerbeitrag, 200 s keine Tutorrede, Antwort, dann Stille → die Sprache
 * > endet erst `voiceIdleSeconds` nach dem Ende der Antwort.
 * >
 * > — order 56b, "Nachweis", quoted, not translated
 */
test("order 56b: a turn, 200 s without a word of the tutor, the reply, then silence — voice ends voiceIdleSeconds after the end of the reply, and not before", async () => {
  const rig = await onTurnRig(10, 255);
  rig.advance(2000); // two seconds into the call the learner asks
  rig.turn();

  // 200 s — twenty times the limit — in which the tutor says nothing. Under the rule of order 56a voice ended after the first ten.
  for (let second = 1; second <= 200; second += 1) {
    rig.advance(1000, `${second} s into the waiting`);
    assert.equal(rig.voice.getView().mode, "voice", `voice ended ${second} s into the learner's waiting for the reply`);
  }
  assert.equal(rig.voice.getView().turn, "waiting");
  assert.equal(rig.voice.getView().idleRemainingMs, 10_000);
  assert.equal(rig.voice.getView().replyWaitRemainingMs, 55_000);

  // The reply, 8 s long.
  rig.tutorBegins();
  rig.advance(8000);
  rig.tutorStops();
  const replyEnded = rig.clock.t;
  assert.equal(replyEnded, 210_000);

  // Then silence. One millisecond before the limit voice is on; at the limit it ends.
  rig.advance(9999);
  assert.deepEqual(rig.ended, []);
  rig.advance(1);
  await settle();
  assert.deepEqual(rig.ended, [{ at: replyEnded + 10_000, seconds: 10 }]);
  assert.equal(rig.voice.getView().mode, "text");
});

/** Limits and bounds a host can name: its default rows, the two ladders of its manual, and a bound below the limit. */
const LIMITS_AND_BOUNDS: readonly (readonly [number, number])[] = [
  [10, 255],
  [10, 135],
  [5, 65],
  [25, 136],
  [60, 20],
  [300, 360],
];

test("order 56b: a waiting that outlasts the host's bound — the count runs again with the full limit, and voice ends voiceIdleSeconds after the bound", async () => {
  assert.equal(LIMITS_AND_BOUNDS.length, 6);
  for (const [limit, bound] of LIMITS_AND_BOUNDS) {
    const where = `limit ${limit} s, bound ${bound} s`;
    const rig = await onTurnRig(limit, bound);
    rig.advance(3000);
    rig.turn();
    const asked = rig.clock.t;

    // One millisecond before the bound the learner still waits, and nothing of the silence is used.
    rig.advance(bound * 1000 - 1, `${where}: just before the bound`);
    assert.equal(rig.voice.getView().turn, "waiting", where);
    assert.equal(rig.voice.getView().idleRemainingMs, limit * 1000, where);

    // At the bound the tutor has still said nothing: it is the learner's turn again — with the full limit.
    rig.advance(1, `${where}: at the bound`);
    assert.equal(rig.voice.getView().turn, "learner", where);
    assert.equal(rig.voice.getView().idleRemainingMs, limit * 1000, `${where}: not the full limit after the bound`);
    assert.deepEqual(rig.clock.armed(), ["silence"], where);

    // So that no voice session hangs for ever: it ends voiceIdleSeconds after the bound, to the millisecond.
    rig.advance(limit * 1000 - 1, `${where}: just before the end`);
    assert.deepEqual(rig.ended, [], where);
    rig.advance(1);
    await settle();
    assert.deepEqual(rig.ended, [{ at: asked + (bound + limit) * 1000, seconds: limit }], where);
  }

  // And a reply that comes late — after the bound, while the count is running again: it rests the count, as any speech does.
  const late = await onTurnRig(10, 135);
  late.turn();
  late.advance(135_000 + 4000); // the bound, and four seconds of the learner's turn
  assert.equal(late.voice.getView().idleRemainingMs, 6000);
  late.tutorBegins("the late reply begins");
  late.advance(9000);
  assert.equal(late.voice.getView().idleRemainingMs, 6000);
  late.tutorStops();
  late.advance(6000);
  await settle();
  assert.deepEqual(late.ended, [{ at: 135_000 + 4000 + 9000 + 6000, seconds: 10 }]);
});

test("order 56b: a check-in of the tutor starts no waiting — only a turn of the learner does", async () => {
  // The learner never says a word; the tutor asks every 3 s, for 2 s. Never is the learner taken as waiting.
  const rig = await onTurnRig(10, 255);
  let checkIns = 0;
  for (let round = 0; round < 20 && rig.ended.length === 0; round += 1) {
    rig.advance(3000, `silence before check-in ${round + 1}`);
    if (rig.ended.length > 0) break;
    rig.tutorBegins(`check-in ${round + 1} begins`);
    assert.equal(rig.voice.getView().turn, "tutor");
    assert.equal(rig.voice.getView().replyWaitRemainingMs, null);
    rig.advance(2000);
    rig.tutorStops(`check-in ${round + 1} ends`);
    assert.equal(rig.voice.getView().turn, "learner", `after check-in ${round + 1} the learner is taken as waiting`);
    assert.deepEqual(rig.clock.armed(), ["silence"], `after check-in ${round + 1}`);
    checkIns += 1;
  }
  await settle();
  // 10 s of the learner's own silence: three check-ins fit in, voice ends in the fourth stretch of silence.
  assert.equal(checkIns, 3);
  assert.deepEqual(rig.ended, [{ at: 16_000, seconds: 10 }]);
  assert.ok(!rig.seen.has("waiting"), "a run without a turn of the learner passed through the waiting");
});

test("order 56b: a turn while the tutor is speaking waits for the tutor's next speech — and a second turn starts the bound over", async () => {
  // The tutor speaks from second 2; at second 3 the learner cuts in (spoken or typed — the controller has one event for both).
  const rig = await onTurnRig(10, 255);
  rig.advance(2000);
  rig.tutorBegins("the tutor speaks");
  rig.advance(1000);
  rig.turn("the learner cuts in");
  assert.equal(rig.voice.getView().turn, "waiting");
  rig.advance(1000);
  // The speech that was under way ends. That is not the reply: the learner still waits, and no silence is counted.
  rig.tutorStops("the speech under way ends");
  assert.equal(rig.voice.getView().turn, "waiting");
  assert.deepEqual(rig.clock.armed(), ["reply-wait"]);
  rig.advance(30_000, "30 s without a reply");
  assert.equal(rig.voice.getView().idleRemainingMs, 10_000);
  // The reply begins: the waiting is over. It lasts 5 s; 10 s of silence after it end voice.
  rig.tutorBegins("the reply begins");
  rig.advance(5000);
  rig.tutorStops("the reply ends");
  rig.advance(10_000);
  await settle();
  assert.deepEqual(rig.ended, [{ at: 2000 + 1000 + 1000 + 30_000 + 5000 + 10_000, seconds: 10 }]);

  // A second turn while the learner waits: the bound counts from that turn, the silence stays full.
  const again = await onTurnRig(10, 20);
  again.turn("the first turn");
  again.advance(15_000);
  assert.equal(again.voice.getView().replyWaitRemainingMs, 5000);
  again.turn("the second turn");
  assert.equal(again.voice.getView().replyWaitRemainingMs, 20_000);
  assert.deepEqual(again.clock.armed(), ["reply-wait"]);
  again.advance(19_999);
  assert.equal(again.voice.getView().turn, "waiting");
  again.advance(1);
  assert.equal(again.voice.getView().turn, "learner");
  again.advance(10_000);
  await settle();
  assert.deepEqual(again.ended, [{ at: 15_000 + 20_000 + 10_000, seconds: 10 }]);
});

test("order 56b: the bound is the host's number — another row, another bound; told none, the controller does not wait at all", async () => {
  for (const bound of [1, 65, 135, 136, 255, 360]) {
    const s = await connectedSetup(
      (s) => s.provider.live?.mode === "voice",
      (seed) => {
        const made = setup(seed);
        made.world.voiceReplyWaitSeconds = bound;
        return made;
      },
      async (s) => {
        void s.pipeline.ensureOpen("").catch(() => undefined);
        await drain(s.world);
        // A seed whose text session never came is not the course this test is about.
        const liveMode = (): string | undefined => s.provider.live?.mode;
        if (liveMode() !== "text") return;
        void s.voice.startVoice();
        await drainCallbacks(s.world);
      },
    );
    s.voice.onUserTurn();
    assert.deepEqual(s.world.replyWaitTimers(), [bound * 1000], `bound ${bound}`);
    assert.deepEqual(s.world.idleTimers(), [], `bound ${bound}`);
    assert.equal(s.voice.getView().voiceReplyWaitSeconds, bound);
    // It came from the access answer at every start — never a constant.
    assert.ok(s.boundsRecorded.length >= 2 && s.boundsRecorded.every((recorded) => recorded === bound), `bound ${bound}`);
  }

  // A controller that was never told a bound: no waiting without an end — the turn fills the count, and it runs (the rule of order 56a).
  const untold = await voiceOnClock(10, null);
  untold.voice.onUserTurn();
  assert.equal(untold.voice.getView().turn, "learner");
  assert.equal(untold.voice.getView().voiceReplyWaitSeconds, null);
  assert.deepEqual(untold.clock.armed(), ["silence"]);
  untold.clock.advance(10_000);
  await settle();
  assert.deepEqual(untold.ended, [{ at: 10_000, seconds: 10 }]);

  const controller = code("src/features/tutor-agent/voiceMode.ts");
  // The bound is set with the host's value at one place, and never with a number.
  assert.equal(controller.split("voiceReplyWaitSeconds * 1000,").length - 1, 1, "the bound is not set from the host's number at one place");
  assert.ok(!/voiceReplyWaitSeconds = \d/.test(controller), "the bound is a constant in the controller");
  assert.ok(!/"reply-wait"[\s\S]{0,20}\d{3}/.test(controller), "a bound timer is set with a number");
  const hook = code("src/features/tutor-agent/useTutorAgent.ts");
  assert.ok(hook.includes("setVoiceReplyWaitSeconds(access.voiceReplyWaitSeconds)"), "the bound is not taken from the access answer");
  assert.ok(!/setVoiceReplyWaitSeconds\(\s*\d/.test(hook), "the bound is a constant in the hook");
});

test("order 56b: the waiting ends with the session — End-Call, a hang-up of the agent, and a turn outside voice leave no bound behind", async () => {
  const inVoice = () =>
    connectedSetup(
      (s) => s.provider.live?.mode === "voice",
      (seed) => setup(seed),
      async (s) => {
        void s.pipeline.ensureOpen("").catch(() => undefined);
        await drain(s.world);
        void s.voice.startVoice();
        await drainCallbacks(s.world);
      },
    );

  // End-Call while the learner waits for the tutor.
  const ended = await inVoice();
  ended.voice.onUserTurn();
  assert.deepEqual(ended.world.replyWaitTimers(), [255000]);
  void ended.voice.endVoice();
  await drainCallbacks(ended.world);
  assert.deepEqual([ended.world.replyWaitTimers(), ended.world.idleTimers()], [[], []]);
  assert.equal(ended.voice.getView().turn, null);
  assert.deepEqual(ended.notices, [], "an End-Call during the waiting was reported as silence");

  // The agent hangs up while the learner waits.
  const dropped = await inVoice();
  dropped.voice.onUserTurn();
  dropped.provider.hangUp();
  await drainCallbacks(dropped.world);
  assert.deepEqual([dropped.world.replyWaitTimers(), dropped.world.idleTimers()], [[], []]);
  assert.equal(dropped.voice.getView().mode, "text");
  assert.equal(dropped.voice.getView().turn, null);

  // A turn in a text session starts nothing — there is no silence to count and nobody to hang up on.
  const text = setup(1);
  text.voice.setVoiceIdleSeconds(10);
  text.voice.setVoiceReplyWaitSeconds(255);
  text.voice.onUserTurn();
  text.voice.onTutorSpeaking(true);
  text.voice.onTutorSpeaking(false);
  assert.deepEqual([text.world.replyWaitTimers(), text.world.idleTimers()], [[], []]);
  assert.equal(text.voice.getView().turn, null);
});

type Course =
  | { kind: "silence"; ms: number }
  | { kind: "checkIn"; ms: number }
  | { kind: "turn"; waitMs: number; replyMs: number }
  | { kind: "turnWhileTutor"; beforeMs: number; afterMs: number; waitMs: number; replyMs: number };

/**
 * The property of the order:
 *
 * > **Eigenschaft mit Fake-Uhr** über Zufallsläufe aus Nutzerbeitrag, Wartezeit
 * > (0 bis über die Obergrenze), Tutorrede, Nachfrage und Stille: Die Sprache
 * > endet **genau dann**, wenn die Stille des Lernenden **in Zuständen „am
 * > Zug"** die Grenze erreicht, oder wenn das Warten die Obergrenze
 * > überschreitet und danach die Grenze erreicht ist.
 * >
 * > — order 56b, "Nachweis", quoted, not translated
 */
test("order 56b, property: over 600 random courses of turns, waiting from none to beyond the bound, replies, check-ins and silence, voice ends exactly when the learner's silence on their own turn reaches the limit", async () => {
  let endings = 0;
  let stillOn = 0;
  let endedAfterAReply = 0;
  let endedAfterBound = 0;
  let survivedLongWait = 0;
  let endedWithoutATurn = 0;
  const kindsOfWait = new Set<string>();
  for (let seed = 1; seed <= 600; seed += 1) {
    const random = generator(seed);
    const limit = 5 + Math.floor(random() * 56);
    const bound = 20 + Math.floor(random() * 281);
    const rig = await onTurnRig(limit, bound);
    const { model } = rig;
    let turns = 0;

    /** How long the tutor lets the learner wait: not at all, briefly, longer than the limit, up to the bound, beyond it. */
    const wait = (): number => {
      const roll = random();
      if (roll < 0.15) return (kindsOfWait.add("none"), 0);
      if (roll < 0.4) return (kindsOfWait.add("short"), Math.floor(random() * limit * 1000));
      if (roll < 0.78) return (kindsOfWait.add("longer than the limit"), limit * 1000 + Math.floor(random() * Math.max(1, (bound - limit) * 1000)));
      if (roll < 0.88) return (kindsOfWait.add("to the bound"), bound * 1000);
      return (kindsOfWait.add("beyond the bound"), bound * 1000 + 1 + Math.floor(random() * limit * 2000));
    };

    const courses: Course[] = [];
    for (let index = 0; index < 14; index += 1) {
      const roll = random();
      if (roll < 0.3) courses.push({ kind: "silence", ms: Math.floor(random() * limit * 1300) });
      else if (roll < 0.55) courses.push({ kind: "checkIn", ms: Math.floor(random() * 8000) });
      else if (roll < 0.9) courses.push({ kind: "turn", waitMs: wait(), replyMs: Math.floor(random() * 12_000) });
      else {
        courses.push({
          kind: "turnWhileTutor",
          beforeMs: Math.floor(random() * 3000),
          afterMs: Math.floor(random() * 3000),
          waitMs: wait(),
          replyMs: Math.floor(random() * 12_000),
        });
      }
    }

    for (const course of courses) {
      if (model.end !== null) break;
      const where = `seed ${seed}, limit ${limit} s, bound ${bound} s, at ${rig.clock.t} ms, ${JSON.stringify(course)}`;
      if (course.kind === "silence") {
        rig.advance(course.ms, where);
      } else if (course.kind === "checkIn") {
        rig.tutorBegins(where);
        rig.advance(course.ms, where);
        rig.tutorStops(where);
      } else {
        if (course.kind === "turnWhileTutor") {
          rig.tutorBegins(where);
          rig.advance(course.beforeMs, where);
          rig.turn(where);
          rig.advance(course.afterMs, where);
          rig.tutorStops(where);
        } else {
          rig.turn(where);
        }
        turns += 1;
        // The learner waits. Voice may end in here only after the bound — the model says when.
        rig.advance(course.waitMs, where);
        if (model.end !== null) break;
        rig.tutorBegins(where);
        rig.advance(course.replyMs, where);
        rig.tutorStops(where);
      }
    }
    await settle();

    if (model.end === null) {
      stillOn += 1;
      assert.equal(rig.voice.getView().mode, "voice", `seed ${seed}`);
      assert.deepEqual(rig.ended, [], `seed ${seed}`);
      continue;
    }
    endings += 1;
    // The moment, to the millisecond — and the chat line names the host's limit.
    assert.deepEqual(rig.ended, [{ at: model.end, seconds: limit }], `seed ${seed}, limit ${limit} s, bound ${bound} s`);
    assert.equal(rig.voice.getView().mode, "text", `seed ${seed}`);
    assert.equal(rig.voice.getView().idleRemainingMs, null, `seed ${seed}`);
    assert.deepEqual(rig.clock.armed(), [], `seed ${seed}: a timer survived the end`);
    // The sentence of the order: the learner's silence on their own turn, since the count was last full, is the limit — exactly.
    assert.equal(model.ownSilence, limit * 1000, `seed ${seed}`);
    if (model.boundReached) endedAfterBound += 1;
    else if (turns > 0) endedAfterAReply += 1;
    if (model.longestAnsweredWait > limit * 1000) survivedLongWait += 1;
    if (turns === 0) endedWithoutATurn += 1;
  }
  /*
   * Floors: the runs did what they are about. Each is about half of what the
   * 600 courses reached when it was set (2026-10-05: 528 endings, 72 runs still
   * on, 248 endings after a reply, 174 after the bound, 268 after an outlasted
   * long waiting, 106 without a turn).
   */
  assert.equal(kindsOfWait.size, 5, `kinds of waiting: ${[...kindsOfWait].join(", ")}`);
  assert.ok(endings >= 250, `only ${endings} runs ended in silence`);
  assert.ok(stillOn >= 30, `only ${stillOn} runs in which voice stayed on — the property never said "not yet"`);
  assert.ok(endedAfterAReply >= 120, `only ${endedAfterAReply} endings on the learner's turn after a reply of the tutor`);
  assert.ok(endedAfterBound >= 80, `only ${endedAfterBound} endings after a waiting had run into the bound`);
  assert.ok(survivedLongWait >= 130, `only ${survivedLongWait} endings in runs where voice had outlasted a waiting longer than the limit`);
  assert.ok(endedWithoutATurn >= 50, `only ${endedWithoutATurn} endings without any turn of the learner`);
});

test("order 56b: Speak against a host that names no limit — no voice session is started, text is restored, and the chat is told the host is older than the page", async () => {
  // What `fetchTutorAccess` throws for the reply of a host from before order 56b (`tests/client-flow-contract.test.ts`).
  const refusal = new OracleRequestError(
    "The tutor access does not name the limits of the voice mode.",
    200,
    "contract_mismatch",
    VOICE_LIMITS_MISSING,
  );
  const s = await connectedSetup(
    (s) => s.failures.length === 1 && s.provider.live?.mode === "text" && s.provider.starts.length === 2,
    (seed) => {
      const made = setup(seed);
      made.world.voiceAccessRefusal = refusal;
      return made;
    },
    async (s) => {
      void s.pipeline.ensureOpen("").catch(() => undefined);
      await drain(s.world);
      void s.voice.startVoice();
      await drain(s.world);
    },
  );
  assert.deepEqual(s.world.violations, []);
  // Nothing was started for voice: the SDK saw two text sessions, one after the other, and no number of the client's own.
  assert.deepEqual(
    s.provider.starts.map((start) => start.mode),
    ["text", "text"],
  );
  assert.equal(s.voice.getView().mode, "text");
  assert.deepEqual([s.world.idleTimers(), s.world.replyWaitTimers()], [[], []]);
  // The controller knows nothing of hosts: it hands on what was thrown, as it was thrown …
  assert.deepEqual(s.failures, ["voice_failed"]);
  assert.equal(s.causes.length, 1);
  assert.equal(s.causes[0], refusal);
  // … and the hook's mapping makes the sentence of it — the one about the host, not the general one about voice.
  const cause = s.causes[0];
  assert.equal(
    voiceStartFehlerSchluessel(s.failures[0] === "microphone_denied", cause instanceof OracleRequestError ? fehlerAus(cause) : null),
    "oracle.tutor.hostOutdated",
  );
  const hook = code("src/features/tutor-agent/useTutorAgent.ts");
  assert.ok(hook.includes("const refusal = cause instanceof OracleRequestError ? fehlerAus(cause) : null;"), "the hook does not read the cause of a failed Speak");
  assert.ok(hook.includes('voiceStartFehlerSchluessel(failure === "microphone_denied", refusal)'), "the hook does not take the sentence of a failed Speak from the mapping");

  /*
   * And on the way a learner takes first — a typed message while disconnected:
   * the open reports the sentence, and `sendText` does not write the pipeline's
   * developer text of the same failure over it. Found in the browser run of
   * 2026-10-05 against a host process from before order 56b: the chat read
   * "The tutor access does not name the limits of the voice mode." where the
   * sentence about the older host belonged. A property of React state — held
   * here by the wording of the hook, and shown in the browser.
   */
  const open = hook.slice(hook.indexOf("const openConversation = useCallback("), hook.indexOf("const buildWire = useCallback("));
  assert.ok(open.includes("openReported.current = null;"), "an open does not forget what the open before it reported");
  assert.ok(
    open.indexOf("tRef.current(tutorFehlerSchluessel(fehlerAus(caught)))") < open.indexOf("openReported.current = caught instanceof Error ? caught.message : String(caught);"),
    "the open does not record which failure it has reported",
  );
  const failedSend = hook.slice(hook.indexOf("const sendText = useCallback("), hook.indexOf("const status ="));
  assert.ok(failedSend.includes("if (openReported.current !== result.error) setError(result.error);"), "a failed send writes the developer text over the sentence of the open");
  assert.equal(failedSend.split("setError(").length - 1, 1, "a failed send sets the error line at a second place");
  // What the pipeline hands back for a failed open is the text the open recorded — the same expression on both sides.
  const pipelineSource = code("src/features/tutor-agent/turnPipeline.ts");
  assert.ok(pipelineSource.includes("return caught instanceof Error ? caught.message : String(caught);"));

  // The positive control: a refused microphone is still a refused microphone — the cause is the browser's word, no refusal of the host.
  const mic = await connectedSetup(
    (s) => s.failures.length === 1 && s.provider.live?.mode === "text",
    (seed) => {
      const made = setup(seed);
      made.world.micDenied = true;
      return made;
    },
    async (s) => {
      void s.pipeline.ensureOpen("").catch(() => undefined);
      await drain(s.world);
      void s.voice.startVoice();
      await drain(s.world);
    },
  );
  const micCause = mic.causes[0];
  assert.ok(micCause instanceof Error && !(micCause instanceof OracleRequestError));
  assert.equal(
    voiceStartFehlerSchluessel(mic.failures[0] === "microphone_denied", micCause instanceof OracleRequestError ? fehlerAus(micCause) : null),
    "chat.voice.micDenied",
  );
});

test("order 56b: the hook hands the events on and decides nothing — the bound from the access, a typed turn counted once", () => {
  const hook = code("src/features/tutor-agent/useTutorAgent.ts");
  // Both limits are recorded where a session is started, from the same access answer.
  const start = hook.slice(hook.indexOf("start: (access, variables) => {"), hook.indexOf("startSessionRef.current("));
  assert.ok(start.includes("setVoiceIdleSeconds(access.voiceIdleSeconds)") && start.includes("setVoiceReplyWaitSeconds(access.voiceReplyWaitSeconds)"));

  // A typed turn is counted where it is sent, once.
  const send = hook.slice(hook.indexOf("const sendText = useCallback("), hook.indexOf("const status ="));
  assert.equal(send.split("voiceMode.onUserTurn()").length - 1, 1, "a typed turn is not counted exactly once where it is sent");
  assert.ok(send.indexOf("voiceMode.onUserTurn()") < send.indexOf("turnPipeline.send("), "the typed turn is counted after it was sent");

  // The platform's user message counts as a turn only when it is not the acknowledgement of a typed one — and never when it is the placeholder.
  const branch = hook.slice(hook.indexOf('if (role === "user") {'), hook.indexOf("setTranscript((previous) => [", hook.indexOf('if (role === "user") {')));
  const placeholder = branch.indexOf("if (isSilencePlaceholder(text)) return;");
  const acknowledged = branch.indexOf("outbox.current.splice(treffer, 1);");
  const counted = branch.indexOf("voiceModeRef.current?.onUserTurn();");
  assert.ok(placeholder >= 0 && acknowledged >= 0 && counted >= 0, "the user branch of onMessage is not the one this test reads");
  assert.ok(placeholder < acknowledged && acknowledged < counted, "an acknowledged typed turn is counted a second time");
  assert.equal(hook.split("onUserTurn()").length - 1, 2, "a turn of the learner reaches the controller on more than its two ways");

  // The hook knows the events and the two numbers; the states, the timers and the bound's meaning are the controller's.
  for (const word of ["awaitingTutor", "beginReplyWait", "replyWaitTimer", "resumeIdleTimer", "pauseIdleTimer"]) {
    assert.ok(!hook.includes(word), `the hook reaches into the controller: ${word}`);
  }
  assert.ok(hook.includes("voiceMode.onTutorSpeaking(conversation.isSpeaking)"));
  const controller = code("src/features/tutor-agent/voiceMode.ts");
  for (const word of ["awaitingTutor", "beginReplyWait", "replyWaitTimer"]) {
    assert.ok(controller.includes(word), `the controller does not have ${word} — this test reads names that are gone`);
  }
});
