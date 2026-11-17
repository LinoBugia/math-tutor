/**
 * Lazy Rollover, Sendereihenfolge und „niemals zwei Sitzungen" —
 * Auftrag 12, §4.D und Pflichtnachweise 14, 15, 16, 17, 18, 19.
 *
 * Das ist der Grund, warum die Orchestrierung ein eigenes Modul mit
 * eingespeisten Funktionen ist: die Faelle, auf die es hier ankommt — zwei
 * Sends waehrend eines laufenden Verbindungsaufbaus, ein Tokenfehler mitten im
 * Rollover, ein Abriss zwischen zwei Turns — lassen sich an einem echten
 * ElevenLabs-Agenten weder zuverlaessig herstellen noch kostenlos wiederholen.
 * Hier sind sie deterministisch.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { createTurnPipeline } from "../src/features/tutor-agent/turnPipeline.ts";
import { buildMarkedMessage } from "../src/features/tutor-agent/contract.ts";

type Aufbau = {
  variables: Record<string, string>;
  resolve: () => void;
  reject: (error: Error) => void;
};

/**
 * Ein Doppel des SDK-Teils: es merkt sich jeden Startversuch und laesst den Test
 * entscheiden, wann und ob die Verbindung zustande kommt.
 */
/**
 * Die vier bestehenden Sessionwerte, wie sie der Kontext-Cache liefert.
 *
 * Ein Loesungsfeld ist keines davon (Invariante S, Auftrag 23 §3.1) —
 * `subexercise_id` steht an seiner Stelle und ist die opake Kennung, mit der
 * das Webhook-Tool `get_solution` die Sitzung findet.
 */
const SESSION = {
  canvas_markdown: "# Workspace\n\n1. [Row 1] Formula: $2x=8$",
  subexercise_id: "sub_5f3c9a2b7e1d4088",
  subexercise_md: "Loese $2x + 6 = 14$ nach $x$ auf.",
  context_revision: "r4",
};

function harness(options: { dirty?: boolean; deliverThrows?: boolean } = {}) {
  const state = {
    connected: false,
    /** Wie oft die Sessionwerte gelesen wurden — ein reiner Lesevorgang. */
    sessionReads: 0,
    /** Jeder BEGONNENE Verbindungsaufbau — die Zahl, um die es in §6.19 geht. */
    aufbauten: [] as Aufbau[],
    /** Was tatsaechlich auf der Leitung stand, in genau dieser Reihenfolge. */
    wire: [] as string[],
    markerZaehler: 0,
    dirty: options.dirty ?? false,
    deliverThrows: options.deliverThrows ?? false,
  };

  const pipeline = createTurnPipeline({
    isConnected: () => state.connected,
    sessionVariables: () => {
      state.sessionReads += 1;
      return { ...SESSION };
    },
    openConversation: (variables) =>
      new Promise<void>((resolve, reject) => {
        state.aufbauten.push({
          variables,
          resolve: () => {
            state.connected = true;
            resolve();
          },
          reject,
        });
      }),
    buildWire: (question) => {
      if (!state.dirty) return question;
      state.dirty = false;
      state.markerZaehler += 1;
      return buildMarkedMessage(`r${state.markerZaehler + 1}`, question);
    },
    deliver: (wire) => {
      if (state.deliverThrows) throw new Error("No active conversation");
      state.wire.push(wire);
    },
  });

  return { state, pipeline };
}

/** Laesst anhaengige Microtasks durchlaufen, ohne Zeit zu verbrauchen. */
const tick = () => new Promise<void>((resolve) => setImmediate(resolve));

// --- Nachweis 14: ein Abriss allein loest nichts aus -------------------------

test("ein Disconnect allein holt keinen Token und startet keine Conversation", async () => {
  const { state } = harness();
  state.connected = true;
  state.connected = false; // Abriss — sonst passiert nichts.
  await tick();
  assert.equal(state.aufbauten.length, 0);
});

// --- Nachweis 15 und 16: History-Uebergabe und Sendereihenfolge --------------

test("beim ersten Send nach Abriss: eine neue Conversation mit vollstaendiger History", async () => {
  const { state, pipeline } = harness();
  const history = "USER: Wie fange ich an?\n\nTUTOR: Schau links.";

  const gesendet = pipeline.send({ question: "Und jetzt?", history });
  await tick();

  assert.equal(state.aufbauten.length, 1);
  assert.deepEqual(state.aufbauten[0].variables, { ...SESSION, chat_history: history });
  assert.deepEqual(state.wire, [], "vor dem Verbindungsaufbau geht nichts hinaus");

  state.aufbauten[0].resolve();
  const ergebnis = await gesendet;

  assert.equal(ergebnis.ok, true);
  assert.deepEqual(state.wire, ["Und jetzt?"]);
});

test("dirty Rollover ueberschreibt den Marker-Pfad nicht: Initialwert UND Marker", async () => {
  const { state, pipeline } = harness({ dirty: true });
  const gesendet = pipeline.send({ question: "Und jetzt?", history: "USER: alt" });
  await tick();
  state.aufbauten[0].resolve();
  await gesendet;

  // Der Initialwert ist der zuletzt zugestellte Stand …
  assert.equal(state.aufbauten[0].variables.context_revision, "r4");
  // … und der Marker holt im selben Turn den neueren nach.
  assert.equal(state.markerZaehler, 1);
  assert.ok(state.wire[0].startsWith("Revision 2:\n"));
});

test("die neue Nachricht steht nicht in der uebergebenen History und geht genau einmal hinaus", async () => {
  const { state, pipeline } = harness();
  const history = "USER: erste Frage\n\nTUTOR: erste Antwort";

  const gesendet = pipeline.send({ question: "zweite Frage", history });
  await tick();

  assert.ok(!state.aufbauten[0].variables.chat_history.includes("zweite Frage"));
  state.aufbauten[0].resolve();
  await gesendet;

  assert.deepEqual(state.wire, ["zweite Frage"]);
  assert.equal(state.wire.filter((line) => line.includes("zweite Frage")).length, 1);
});

// --- Der vollstaendige Initialisierungspfad: alle fuenf Variablen ------------

test("Initial-Connect uebergibt alle fuenf Werte, chat_history leer", async () => {
  const { state, pipeline } = harness();
  const gesendet = pipeline.send({ question: "Hallo", history: "" });
  await tick();

  assert.deepEqual(Object.keys(state.aufbauten[0].variables).sort(), [
    "canvas_markdown",
    "chat_history",
    "context_revision",
    "subexercise_id",
    "subexercise_md",
  ]);
  assert.deepEqual(state.aufbauten[0].variables, { ...SESSION, chat_history: "" });

  state.aufbauten[0].resolve();
  await gesendet;
});

test("clean Rollover: alle fuenf Werte, kein Marker, kein Tool-Grund", async () => {
  const { state, pipeline } = harness({ dirty: false });
  const history = "USER: frueher\n\nTUTOR: frueher";

  const gesendet = pipeline.send({ question: "Und jetzt?", history });
  await tick();
  state.aufbauten[0].resolve();
  const ergebnis = await gesendet;

  assert.equal(ergebnis.ok, true);
  assert.deepEqual(state.aufbauten[0].variables, { ...SESSION, chat_history: history });
  // Der zuletzt zugestellte Stand geht als Initialwert mit …
  assert.equal(state.aufbauten[0].variables.canvas_markdown, SESSION.canvas_markdown);
  assert.equal(state.aufbauten[0].variables.context_revision, "r4");
  // … und genau deshalb braucht der cleane Canvas weder Marker noch Tool.
  assert.deepEqual(state.wire, ["Und jetzt?"]);
  assert.equal(state.markerZaehler, 0);
  assert.equal(state.dirty, false, "das Lesen der Sessionwerte macht nichts dirty");
});

test("die Sessionwerte werden gelesen, nicht erzeugt", async () => {
  const { state, pipeline } = harness();
  state.connected = true;

  await pipeline.send({ question: "eins", history: "" });

  // Bei stehender Verbindung wird gar nicht initialisiert — also auch nicht gelesen.
  assert.equal(state.sessionReads, 0);
  assert.equal(state.aufbauten.length, 0);
});

test("auch der Verbinden-Knopf initialisiert mit allen fuenf Werten", async () => {
  const { state, pipeline } = harness();
  const history = "USER: frueher";

  const geklickt = pipeline.ensureOpen(history);
  await tick();
  assert.deepEqual(state.aufbauten[0].variables, { ...SESSION, chat_history: history });
  state.aufbauten[0].resolve();
  await geklickt;
});

// --- Nachweis 19: niemals zwei Sitzungen ------------------------------------

test("drei schnelle Sends erzeugen genau einen Verbindungsaufbau", async () => {
  const { state, pipeline } = harness();

  const a = pipeline.send({ question: "eins", history: "USER: alt" });
  const b = pipeline.send({ question: "zwei", history: "USER: alt" });
  const c = pipeline.send({ question: "drei", history: "USER: alt" });
  await tick();

  assert.equal(state.aufbauten.length, 1, "genau ein Startvorgang");

  state.aufbauten[0].resolve();
  await Promise.all([a, b, c]);

  assert.equal(state.aufbauten.length, 1);
  assert.deepEqual(state.wire, ["eins", "zwei", "drei"], "und in der Reihenfolge des Absendens");
  assert.equal(pipeline.stats().opened, 1);
});

test("ein paralleler Verbinden-Klick benutzt denselben Aufbau", async () => {
  const { state, pipeline } = harness();

  const gesendet = pipeline.send({ question: "eins", history: "" });
  await tick();
  const geklickt = pipeline.ensureOpen();
  await tick();

  assert.equal(state.aufbauten.length, 1);
  state.aufbauten[0].resolve();
  await Promise.all([gesendet, geklickt]);
  assert.equal(pipeline.stats().opened, 1);
  assert.equal(pipeline.stats().joined, 1);
});

test("bei stehender Verbindung wird gar nicht erst aufgebaut", async () => {
  const { state, pipeline } = harness();
  state.connected = true;

  const ergebnis = await pipeline.send({ question: "eins", history: "USER: alt" });

  assert.equal(ergebnis.ok, true);
  assert.equal(state.aufbauten.length, 0);
  assert.deepEqual(state.wire, ["eins"]);
});

// --- Nachweis 17: Dirty Rollover --------------------------------------------

test("Canvas nach Abriss geaendert: neue Conversation, alter Verlauf, genau ein Marker", async () => {
  const { state, pipeline } = harness({ dirty: true });
  const history = "USER: frueher\n\nTUTOR: frueher";

  const gesendet = pipeline.send({ question: "Und jetzt?", history });
  await tick();

  // Der Marker entsteht erst NACH dem Verbindungsaufbau — sonst haette ein
  // gescheiterter Rollover eine Revision verbraucht, die niemand abholt.
  assert.equal(state.markerZaehler, 0);

  state.aufbauten[0].resolve();
  const ergebnis = await gesendet;

  assert.equal(ergebnis.ok, true);
  assert.equal(state.aufbauten.length, 1);
  assert.deepEqual(state.aufbauten[0].variables, { ...SESSION, chat_history: history });
  assert.deepEqual(state.wire, ["Revision 2:\nUnd jetzt?"]);
  assert.equal(state.markerZaehler, 1, "genau ein Marker");
});

// --- Nachweis 18: Reconnect-Fehler ------------------------------------------

test("Tokenfehler: nichts zugestellt, keine Phantomantwort, kein verbrauchter Marker", async () => {
  const { state, pipeline } = harness({ dirty: true });

  const gesendet = pipeline.send({ question: "Und jetzt?", history: "USER: alt" });
  await tick();
  state.aufbauten[0].reject(new Error("Der Token-Dienst ist nicht erreichbar."));
  const ergebnis = await gesendet;

  assert.equal(ergebnis.ok, false);
  assert.equal(ergebnis.ok === false && ergebnis.error, "Der Token-Dienst ist nicht erreichbar.");
  assert.deepEqual(state.wire, []);
  assert.equal(state.markerZaehler, 0, "die dirty Revision bleibt unverbraucht");
  assert.equal(state.dirty, true);
});

test("nach einem Fehlschlag ist ein neuer Versuch moeglich und erzeugt keine Duplikate", async () => {
  const { state, pipeline } = harness();

  const erster = pipeline.send({ question: "Und jetzt?", history: "" });
  await tick();
  state.aufbauten[0].reject(new Error("kaputt"));
  assert.equal((await erster).ok, false);

  const zweiter = pipeline.send({ question: "Und jetzt?", history: "" });
  await tick();
  assert.equal(state.aufbauten.length, 2, "ein neuer Versuch darf neu aufbauen");
  state.aufbauten[1].resolve();
  assert.equal((await zweiter).ok, true);

  assert.deepEqual(state.wire, ["Und jetzt?"], "genau einmal zugestellt");
  assert.equal(pipeline.stats().failed, 1);
  assert.equal(pipeline.stats().delivered, 1);
});

test("verweigert das SDK die Nachricht, gilt der Turn als gescheitert", async () => {
  const { state, pipeline } = harness({ deliverThrows: true });
  state.connected = true;

  const ergebnis = await pipeline.send({ question: "eins", history: "" });

  assert.equal(ergebnis.ok, false);
  assert.deepEqual(state.wire, []);
});

test("ein gescheiterter Turn reisst die Warteschlange nicht ab", async () => {
  const { state, pipeline } = harness({ deliverThrows: true });
  state.connected = true;

  const erster = pipeline.send({ question: "eins", history: "" });
  // Erst durchlaufen lassen: die Warteschlange arbeitet in Microtasks, ein
  // sofortiges Umschalten haette schon den ERSTEN Turn gelingen lassen.
  await tick();
  state.deliverThrows = false;
  const zweiter = pipeline.send({ question: "zwei", history: "" });

  assert.equal((await erster).ok, false);
  assert.equal((await zweiter).ok, true);
  assert.deepEqual(state.wire, ["zwei"]);
});
