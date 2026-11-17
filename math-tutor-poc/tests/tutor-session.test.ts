/**
 * The tutor's Connect and the change of subexercise — order 55 §6 and §7.
 *
 * Two things are shown here, both on the real `tutorSession.ts` and the real
 * `turnPipeline.ts`, against a fake of the SDK:
 *
 *   1. **The order of Connect.** `prepare`, then the token, then the session —
 *      and `prepare`'s outcome changes nothing: the token is asked for whatever
 *      it did. No start without a token; no start after a cancel.
 *   2. **Property (d): a change of subexercise ends the session before a new one
 *      is possible.** Not as three examples but over random, reproducible runs:
 *      connect, send, switch, disconnect, the agent hanging up, the SDK's
 *      callbacks arriving late or never — in any order. After every step:
 *
 *        * the SDK is never asked to start while a session is live or still
 *          connecting (it would drop the call without a word, and a live one
 *          would be a second session);
 *        * every start is for the subexercise chosen at that moment;
 *        * every delivered message goes into a session of the subexercise
 *          chosen at that moment;
 *        * when a switch has finished, no session is live and none is connecting.
 *
 * ## The fake, and what it takes from the SDK
 *
 * `FakeProvider` behaves as `ConversationProvider` of `@elevenlabs/react` 1.12.4
 * does in the two ways this module relies on (read in `ConversationProvider.js`):
 * `endSession()` during a pending start suppresses `onConnect` and ends the
 * conversation once it connects, reporting `onDisconnect`; and a pending start
 * can also fail without any callback, which only a time bound notices. Its one
 * deliberate difference: the real provider would accept a new start right after
 * `endSession()` of a live session, while the room is still closing. The fake
 * counts that as a violation — "never two sessions" means the old one is gone,
 * not merely released.
 *
 * Callbacks, network replies and timers do not run by themselves: they wait in
 * a queue, and the run picks what happens next with a seeded generator. A failed
 * run prints its seed; the same seed replays it.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import { createTurnPipeline, type TurnPipeline } from "../src/features/tutor-agent/turnPipeline.ts";
import { SessionCancelled, createTutorSession } from "../src/features/tutor-agent/tutorSession.ts";
import type { TutorAccessView, TutorMode } from "../src/features/oracle/contract.ts";

/**
 * The access the fake host hands out, per mode (order 54c): a token for voice, a
 * signed URL for text — each with the two limits of the voice mode (the second
 * since order 56b; 255 s is what a host with its default rows names).
 */
export function fakeAccess(mode: TutorMode, voiceIdleSeconds = 10, voiceReplyWaitSeconds = 255): TutorAccessView {
  return mode === "voice"
    ? { mode, token: "tok", voiceIdleSeconds, voiceReplyWaitSeconds }
    : { mode, signedUrl: "wss://fake.test/conversation", voiceIdleSeconds, voiceReplyWaitSeconds };
}

/** A small seeded generator (mulberry32), so a failing run can be replayed. */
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

/** Let every promise reaction that is due run. */
const settle = () => new Promise<void>((resolve) => setImmediate(resolve));

type Task = { run: () => void; timer: boolean };

class World {
  readonly random: () => number;
  queue: Task[] = [];
  current = "sub_a";
  readonly violations: string[] = [];

  constructor(seed: number) {
    this.random = generator(seed);
  }

  later(run: () => void, timer = false): Task {
    const task = { run, timer };
    this.queue.push(task);
    return task;
  }

  cancel(task: unknown): void {
    this.queue = this.queue.filter((entry) => entry !== task);
  }

  /**
   * Run one waiting task, chosen at random.
   *
   * **A time bound expires only when what it waits for does not come**: a timer
   * runs only when no callback and no reply is waiting any more. That is the
   * model, and it is named: the SDK reports `onDisconnect` after `endSession()`
   * of a live session in a `finally` (`BaseConversation.js`, "Always reach
   * 'disconnected' and notify onDisconnect"), so the disconnect bound is a net
   * for a broken SDK; the connect bound (20 s) is reached here only by a start
   * that fails without a word — which the fake produces on purpose. A connection
   * slower than 20 s is outside this model (report 55, limits).
   */
  step(): boolean {
    if (this.queue.length === 0) return false;
    const plain = this.queue.filter((task) => !task.timer);
    const pool = plain.length > 0 ? plain : this.queue;
    const task = pool[Math.floor(this.random() * pool.length)];
    this.cancel(task);
    task.run();
    return true;
  }
}

class FakeProvider {
  live: string | null = null;
  pending: string | null = null;
  shouldEnd = false;
  readonly starts: { id: string; textOnly: boolean }[] = [];
  onConnect: () => void = () => undefined;
  onDisconnect: () => void = () => undefined;

  private readonly world: World;

  constructor(world: World) {
    this.world = world;
  }

  start(access: TutorAccessView, variables: Record<string, string>): void {
    const id = variables.subexercise_id;
    if (this.live !== null) this.world.violations.push(`start of ${id} while ${this.live} is live`);
    if (this.pending !== null) this.world.violations.push(`start of ${id} while ${this.pending} connects`);
    if (id !== this.world.current) this.world.violations.push(`start of ${id} while ${this.world.current} is chosen`);
    if (!access) this.world.violations.push("start without an access");
    this.starts.push({ id, textOnly: access.mode === "text" });
    this.shouldEnd = false;
    this.pending = id;
    this.world.later(() => {
      const was = this.pending;
      this.pending = null;
      if (was === null) return;
      if (this.world.random() < 0.08) return; // failed without a word — only a time bound notices
      if (this.shouldEnd) {
        this.world.later(() => this.onDisconnect());
        return;
      }
      this.live = was;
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
        this.onDisconnect();
      });
    }
  }

  /** The agent hangs up by itself. */
  hangUp(): void {
    if (this.live === null) return;
    const was = this.live;
    this.world.later(() => {
      if (this.live !== was) return;
      this.live = null;
      this.onDisconnect();
    });
  }
}

type Setup = {
  world: World;
  provider: FakeProvider;
  pipeline: TurnPipeline;
  delivered: { id: string | null; chosen: string }[];
  calls: string[];
};

function setup(seed: number, options: { withSwitchHandling?: boolean } = {}): Setup {
  const world = new World(seed);
  const provider = new FakeProvider(world);
  const delivered: { id: string | null; chosen: string }[] = [];
  const calls: string[] = [];

  const session = createTutorSession({
    prepare: (id) =>
      new Promise((resolve) => {
        calls.push(`prepare ${id}`);
        world.later(() => resolve());
      }),
    fetchAccess: (mode) =>
      new Promise((resolve, reject) => {
        calls.push("token");
        world.later(() => (world.random() < 0.1 ? reject(new Error("no token")) : resolve(fakeAccess(mode))));
      }),
    start: (access, variables) => {
      calls.push(`start ${variables.subexercise_id}`);
      provider.start(access, variables);
    },
    end: () => provider.end(),
    connectTimeoutMs: 1,
    disconnectWaitMs: 1,
    setTimer: (callback) => world.later(callback, true),
    clearTimer: (handle) => world.cancel(handle),
  });
  provider.onConnect = () => session.onConnect();
  provider.onDisconnect = () => session.onDisconnect();

  const withSwitch = options.withSwitchHandling ?? true;
  const pipeline = createTurnPipeline({
    isConnected: session.isConnected,
    sessionVariables: () => ({
      canvas_markdown: "",
      subexercise_id: world.current,
      subexercise_md: `the task of ${world.current}`,
      context_revision: "r1",
    }),
    openConversation: (variables, cancel) => session.open(variables, cancel),
    buildWire: (question) => question,
    deliver: () => {
      if (provider.live === null) throw new Error("no conversation");
      delivered.push({ id: provider.live, chosen: world.current });
    },
    ...(withSwitch
      ? { closeConversation: session.close, sessionKey: () => world.current }
      : {}),
  });

  return { world, provider, pipeline, delivered, calls };
}

// --- 1. The order of Connect --------------------------------------------------------

async function drain(world: World): Promise<void> {
  for (let guard = 0; guard < 200; guard += 1) {
    await settle();
    if (!world.step()) break;
  }
  await settle();
}

test("Connect: prepare first, then the token, then the session — for the chosen part", async () => {
  // A seed under which the fake connects on the first try.
  let seed = 1;
  for (;; seed += 1) {
    const { world, pipeline, calls, provider } = setup(seed);
    const connecting = pipeline.ensureOpen("").catch(() => undefined);
    await drain(world);
    await connecting;
    if (provider.live !== "sub_a") continue;
    assert.deepEqual(calls, ["prepare sub_a", "token", "start sub_a"]);
    break;
  }
  assert.ok(seed < 50, "no seed connected on the first try");
});

test("prepare's outcome changes nothing: the token is asked for after it, whatever it did", async () => {
  const order: string[] = [];
  const session = createTutorSession({
    // A prepare that "fails" as far as it can: it takes long and reports nothing.
    prepare: async () => {
      await settle();
      order.push("prepare done");
    },
    fetchAccess: async (mode) => {
      order.push("token");
      return fakeAccess(mode);
    },
    start: () => {
      order.push("start");
      session.onConnect();
    },
    end: () => undefined,
    connectTimeoutMs: 1000,
    disconnectWaitMs: 1000,
  });
  await session.open({ subexercise_id: "sub_x" }, { cancelled: false });
  assert.deepEqual(order, ["prepare done", "token", "start"]);
});

test("no subexercise, no prepare — the demos connect without one", async () => {
  const order: string[] = [];
  const session = createTutorSession({
    prepare: async () => {
      order.push("prepare");
    },
    fetchAccess: async (mode) => fakeAccess(mode),
    start: () => {
      order.push("start");
      session.onConnect();
    },
    end: () => undefined,
    connectTimeoutMs: 1000,
    disconnectWaitMs: 1000,
  });
  await session.open({ subexercise_id: "" }, { cancelled: false });
  assert.deepEqual(order, ["start"]);
});

test("the mode decides which access is fetched and what the start gets — text by default", async () => {
  const asked: TutorMode[] = [];
  const started: TutorAccessView[] = [];
  const session = createTutorSession({
    prepare: async () => undefined,
    fetchAccess: async (mode) => {
      asked.push(mode);
      return fakeAccess(mode, 7);
    },
    start: (access) => {
      started.push(access);
      session.onConnect();
    },
    end: () => undefined,
    connectTimeoutMs: 1000,
    disconnectWaitMs: 1000,
  });
  await session.open({ subexercise_id: "sub_x" }, { cancelled: false });
  await session.open({ subexercise_id: "sub_x" }, { cancelled: false }, "voice");
  await session.open({ subexercise_id: "sub_x" }, { cancelled: false }, "text");
  assert.deepEqual(asked, ["text", "voice", "text"]);
  assert.deepEqual(
    started.map((access) => access.mode),
    ["text", "voice", "text"],
  );
  // The silence limit travels with the access, whatever the mode — the hook records it there.
  assert.ok(started.every((access) => access.voiceIdleSeconds === 7));
  // And so does the bound of a waiting for the tutor (order 56b): the same access, the same place.
  assert.ok(started.every((access) => access.voiceReplyWaitSeconds === 255));
  assert.ok("signedUrl" in started[0] && !("token" in started[0]), "a text access carries the signed URL, no token");
  assert.ok("token" in started[1] && !("signedUrl" in started[1]), "a voice access carries the token, no signed URL");
});

test("no token, no session — and the error reaches the caller", async () => {
  let started = 0;
  const session = createTutorSession({
    prepare: async () => undefined,
    fetchAccess: async () => {
      throw new Error("provider_not_configured");
    },
    start: () => {
      started += 1;
    },
    end: () => undefined,
    connectTimeoutMs: 1000,
    disconnectWaitMs: 1000,
  });
  await assert.rejects(session.open({ subexercise_id: "sub_x" }, { cancelled: false }), /provider_not_configured/);
  assert.equal(started, 0);
});

test("cancelled before the start: nothing is started, whether after prepare or after the token", async () => {
  for (const moment of ["prepare", "token"] as const) {
    const cancel = { cancelled: false };
    let started = 0;
    let tokens = 0;
    const session = createTutorSession({
      prepare: async () => {
        if (moment === "prepare") cancel.cancelled = true;
      },
      fetchAccess: async (mode) => {
        tokens += 1;
        if (moment === "token") cancel.cancelled = true;
        return fakeAccess(mode);
      },
      start: () => {
        started += 1;
      },
      end: () => undefined,
      connectTimeoutMs: 1000,
      disconnectWaitMs: 1000,
    });
    await assert.rejects(session.open({ subexercise_id: "sub_x" }, cancel), SessionCancelled);
    assert.equal(started, 0, `started after a cancel at ${moment}`);
    assert.equal(tokens, moment === "prepare" ? 0 : 1, `token asked for after a cancel at ${moment}`);
  }
});

// --- 2. Property (d) ----------------------------------------------------------------

const PARTS = ["sub_a", "sub_b", "sub_c"];

type RunResult = { violations: string[]; starts: number; switches: number; deliveries: number };

async function walk(seed: number, steps: number, withSwitchHandling = true): Promise<RunResult> {
  const { world, provider, pipeline, delivered } = setup(seed, { withSwitchHandling });
  let switches = 0;
  let deliveries = 0;

  const check = (where: string) => {
    for (const delivery of delivered.splice(0)) {
      deliveries += 1;
      if (delivery.id !== delivery.chosen) {
        world.violations.push(`${where}: a message went into ${delivery.id} while ${delivery.chosen} is chosen`);
      }
    }
  };

  for (let index = 0; index < steps; index += 1) {
    const roll = world.random();
    if (roll < 0.18) {
      void pipeline.ensureOpen("").catch(() => undefined);
    } else if (roll < 0.33) {
      void pipeline.send({ question: `q${index}`, history: "" });
    } else if (roll < 0.43) {
      const next = PARTS.filter((part) => part !== world.current)[Math.floor(world.random() * 2)];
      world.current = next;
      switches += 1;
      const chosen = next;
      void pipeline.sessionChanged().then(() => {
        // When the close for this switch is over, nothing may be live or connecting —
        // unless a newer Connect for the part chosen now has already begun.
        if (world.current !== chosen) return;
        if (provider.live !== null && provider.live !== chosen) {
          world.violations.push(`after the switch to ${chosen}, ${provider.live} is still live`);
        }
        if (provider.pending !== null && provider.pending !== chosen) {
          world.violations.push(`after the switch to ${chosen}, ${provider.pending} still connects`);
        }
      });
    } else if (roll < 0.48) {
      void pipeline.close();
    } else if (roll < 0.52) {
      provider.hangUp();
    } else {
      world.step();
    }
    await settle();
    check(`step ${index}`);
  }
  await drain(world);
  check("end");
  return { violations: world.violations, starts: provider.starts.length, switches, deliveries };
}

test("property (d): a switch ends the session before a new one is possible — over 400 random runs", async () => {
  let starts = 0;
  let switches = 0;
  let deliveries = 0;
  for (let seed = 1; seed <= 400; seed += 1) {
    const result = await walk(seed, 80);
    assert.deepEqual(result.violations, [], `seed ${seed}:\n${result.violations.join("\n")}`);
    starts += result.starts;
    switches += result.switches;
    deliveries += result.deliveries;
  }
  // Floors: the runs did what they are about — sessions started, parts switched,
  // messages delivered. An equality over runs that did nothing holds anywhere.
  assert.ok(starts >= 400, `only ${starts} starts in 400 runs`);
  assert.ok(switches >= 400, `only ${switches} switches in 400 runs`);
  assert.ok(deliveries >= 400, `only ${deliveries} deliveries in 400 runs`);
});

test("counter-probe, standing: without the switch handling the same runs are red", async () => {
  // The pipeline as it was before order 55 — no close, no session key. The
  // property above must be able to fail, and here it does.
  let red = 0;
  for (let seed = 1; seed <= 100; seed += 1) {
    const result = await walk(seed, 80, false);
    if (result.violations.length > 0) red += 1;
  }
  assert.ok(red >= 50, `only ${red} of 100 runs red without the switch handling`);
});
