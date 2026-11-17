/**
 * Handschrift bleibt eine MATERIELLE Aenderung — Auftrag 19, §4.3 und §5.4–§5.7.
 *
 * Der Kern des Auftrags steht in einem Satz: der Tutor muss erfahren, **dass**
 * sich etwas geaendert hat, auch wenn er nicht weiss, **was**. Ohne OCR faellt der
 * Inhalt weg, die Aenderungsmeldung nicht. Faellt sie doch weg, redet der Tutor
 * ueber ein Blatt, auf dem inzwischen etwas anderes steht — und merkt es nie.
 *
 * Geprueft wird die Kette so, wie sie im Betrieb laeuft, nur ohne Browser:
 *
 * ```text
 *   Szene aendert sich  → sceneFingerprint ungleich → markCanvasDirty()
 *   Senden              → beginContextPreparation() → `Revision N:` auf dem Draht
 *   Tool holt ab        → awaitPreparedCanvasContext() → zugestellt, wieder sauber
 * ```
 *
 * Der Adapter `useTutorCanvasContext.ts` verbindet diese Teile im Browser; er
 * haengt an Excalidraw und ist im Node-Lauf nicht ladbar. Sein Vergleich ist
 * genau die eine Zeile `fingerprint !== last → markCanvasDirty()` — sie steht
 * hier als `bewerten()` nachgebaut, und `ocr-isolation.test.ts` prueft daneben,
 * dass der Adapter nichts anderes tut.
 *
 * Deterministisch: `pipelineKnobs.delayMs = 0`, kein Sleep, kein Timing.
 */
import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import {
  renderCanvasMarkdown,
  sceneFingerprint,
  type TutorScene,
  type TutorSceneItem,
} from "../src/lib/tutor-scene.ts";
import { pipelineKnobs, tutorContextCache } from "../src/lib/tutor-context-cache.ts";
import { buildMarkedMessage, readMarkedRevision } from "../src/features/tutor-agent/contract.ts";
import { createTurnPipeline } from "../src/features/tutor-agent/turnPipeline.ts";

// --- Die Arbeitsflaeche als Pruefstand ---------------------------------------

const ink = (
  id: string,
  y: number,
  strokes: number,
  contentFingerprint: string,
): TutorSceneItem => ({
  kind: "ink",
  id,
  bounds: [100, y, 240, y + 40],
  strokes,
  state: "unread",
  contentFingerprint,
});

const text = (id: string, y: number, inhalt: string): TutorSceneItem => ({
  kind: "text",
  id,
  bounds: [100, y, 220, y + 24],
  text: inhalt,
});

/** Die Szene, die gerade auf dem Blatt steht. */
let blatt: TutorScene = { items: [] };
/** Der zuletzt bewertete Stand — im Browser die Ref `lastFingerprint`. */
let bewerteterStand = "";

/** Der Vergleich des Adapters: nur bei fachlicher Abweichung wird markiert. */
function bewerten(): void {
  const fingerprint = sceneFingerprint(blatt);
  if (fingerprint === bewerteterStand) return;
  bewerteterStand = fingerprint;
  tutorContextCache.markCanvasDirty();
}

function schreiben(...items: TutorSceneItem[]): void {
  blatt = { items };
  bewerten();
}

/** Ein Userturn, wie `buildWire` ihn fahren wuerde. */
async function senden(frage: string): Promise<string> {
  const zustand = tutorContextCache.getState();
  const wire = zustand.dirty
    ? buildMarkedMessage(tutorContextCache.beginContextPreparation(), frage)
    : frage;
  if (zustand.dirty) await tutorContextCache.awaitPreparedCanvasContext();
  return wire;
}

const revision = () => tutorContextCache.getCurrent().context_revision;
const canvas = () => tutorContextCache.getCurrent().canvas_markdown;

beforeEach(() => {
  tutorContextCache.reset();
  pipelineKnobs.delayMs = 0;
  blatt = { items: [] };
  bewerteterStand = sceneFingerprint(blatt);
  // Die echte Pipeline: dieselbe Quelle fuer Fingerabdruck und Zusammenfassung.
  tutorContextCache.setCanvasPipeline(
    async () => renderCanvasMarkdown(blatt),
    renderCanvasMarkdown(blatt),
  );
});

// --- §5.4: Handschrift erhoeht die Revision genau einmal ---------------------

test("ein handschriftlicher Strich macht dirty — obwohl niemand ihn lesen kann", () => {
  assert.equal(tutorContextCache.getState().dirty, false);
  schreiben(ink("r1", 200, 3, "aaa"));
  assert.equal(tutorContextCache.getState().dirty, true);
});

test("eine handschriftliche Aenderung erhoeht die Revision genau einmal", async () => {
  schreiben(ink("r1", 200, 3, "aaa"));
  const wire = await senden("Stimmt das so?");

  assert.ok(wire.startsWith("Revision 2:\n"), wire);
  assert.equal(revision(), "r2");
  // Und der Stand, der hinausging, meldet die Ink ehrlich als ungelesen.
  assert.ok(canvas().includes("Handwriting (3 strokes)"));
  assert.ok(canvas().includes("content is unknown"));
});

test("weitergeschriebene Handschrift ist eine neue materielle Aenderung", async () => {
  schreiben(ink("r1", 200, 3, "aaa"));
  await senden("erste Frage");

  // Derselbe Ort, dieselbe Huellbox, andere Striche: der Inhalt hat sich geaendert.
  schreiben(ink("r1", 200, 5, "bbb"));
  assert.ok((await senden("zweite Frage")).startsWith("Revision 3:\n"));
  assert.equal(revision(), "r3");
  assert.ok(canvas().includes("Handwriting (5 strokes)"));
});

test("verschobene Handschrift zaehlt auch — die Lesereihenfolge ist ein Arbeitsstand", async () => {
  schreiben(ink("r1", 200, 3, "aaa"));
  await senden("erste Frage");

  schreiben(ink("r1", 480, 3, "aaa"));
  assert.ok((await senden("und jetzt?")).startsWith("Revision 3:\n"));
});

test("geloeschte Handschrift ist ebenfalls eine Aenderung und lebt nicht fort", async () => {
  schreiben(ink("r1", 200, 3, "aaa"));
  await senden("erste Frage");

  schreiben();
  assert.ok((await senden("und jetzt?")).startsWith("Revision 3:\n"));
  assert.ok(canvas().includes("The workspace is empty."));
  assert.ok(!canvas().includes("Handwriting"));
});

test("mehrere Striche vor dem Senden fallen zu EINER Revision zusammen", async () => {
  schreiben(ink("r1", 200, 1, "a"));
  schreiben(ink("r1", 200, 2, "ab"));
  schreiben(ink("r1", 200, 3, "abc"));

  assert.ok((await senden("Frage")).startsWith("Revision 2:\n"));
  assert.equal(revision(), "r2");
  assert.ok(canvas().includes("Handwriting (3 strokes)"));
});

// --- §5.5: identischer Snapshot, Reconnect, Rollover ------------------------

test("identischer Snapshot erhoeht die Revision nicht", async () => {
  schreiben(ink("r1", 200, 3, "aaa"), text("t1", 80, "Aufgabe 3"));
  await senden("erste Frage");
  assert.equal(revision(), "r2");

  // Dieselbe Szene noch einmal bewertet: nichts hat sich fachlich bewegt.
  schreiben(ink("r1", 200, 3, "aaa"), text("t1", 80, "Aufgabe 3"));
  assert.equal(tutorContextCache.getState().dirty, false);

  const wire = await senden("zweite Frage");
  assert.equal(wire, "zweite Frage", "ein unveraenderter Canvas darf keinen Marker tragen");
  assert.equal(readMarkedRevision(wire), null);
  assert.equal(revision(), "r2");
});

test("wiederholtes Vorbereiten desselben Standes — Reconnect — erhoeht nichts", () => {
  schreiben(ink("r1", 200, 3, "aaa"));

  /*
   * Der Fall: die Verbindung reisst zwischen Marker und Zustellung ab und wird
   * fuer denselben Turn neu aufgebaut. Ein Sprung waere hier ein echter Fehler —
   * der Tutor hielte eine Revision fuer verpasst, die es nie gab.
   */
  const erst = tutorContextCache.beginContextPreparation();
  const nochmal = tutorContextCache.beginContextPreparation();
  assert.equal(erst, "r2");
  assert.equal(nochmal, "r2");
  assert.equal(buildMarkedMessage(erst, "Frage"), buildMarkedMessage(nochmal, "Frage"));
});

test("der WebRTC-Rollover traegt den zugestellten Stand mit und zaehlt nicht weiter", async () => {
  schreiben(ink("r1", 200, 3, "aaa"));
  await senden("erste Frage");
  const zugestellt = { revision: revision(), canvas: canvas() };
  assert.equal(zugestellt.revision, "r2");

  /*
   * Jetzt reisst die Conversation ab. Der naechste Send baut sie lazy neu auf und
   * gibt ihr die fuenf Initialisierungswerte mit — vier Sessionwerte plus
   * `chat_history`. Ein reiner Lesevorgang, der nichts markiert und keinen
   * Tool-Aufruf ausloest.
   */
  let verbunden = false;
  const gesehen: Record<string, string>[] = [];
  const pipeline = createTurnPipeline({
    isConnected: () => verbunden,
    sessionVariables: () => {
      const view = tutorContextCache.getCurrent();
      return {
        canvas_markdown: view.canvas_markdown,
        subexercise_id: view.subexercise_id,
        subexercise_md: view.subexercise_md,
        context_revision: view.context_revision,
      };
    },
    openConversation: async (variables) => {
      gesehen.push(variables);
      verbunden = true;
    },
    buildWire: (frage) => {
      const zustand = tutorContextCache.getState();
      return zustand.dirty
        ? buildMarkedMessage(tutorContextCache.beginContextPreparation(), frage)
        : frage;
    },
    deliver: () => undefined,
  });

  const ergebnis = await pipeline.send({ question: "geht es weiter?", history: "U: erste Frage" });

  assert.equal(ergebnis.ok, true);
  assert.equal(pipeline.stats().opened, 1);
  assert.equal(gesehen.length, 1);
  // Der Rollover selbst zaehlt keine Revision hoch und aendert den Canvas nicht.
  assert.equal(gesehen[0].context_revision, zugestellt.revision);
  assert.equal(gesehen[0].canvas_markdown, zugestellt.canvas);
  assert.equal(revision(), "r2");
  // Und die neue Conversation bekommt die fuenfte Variable, den Verlauf.
  assert.equal(gesehen[0].chat_history, "U: erste Frage");
  assert.deepEqual(Object.keys(gesehen[0]).sort(), [
    "canvas_markdown",
    "chat_history",
    "context_revision",
    "subexercise_id",
    "subexercise_md",
  ]);
  // Invariante S: kein Loesungsfeld, in keiner Schreibweise, in keinem Wert.
  const rollover = JSON.stringify(gesehen[0]);
  assert.ok(!rollover.includes("solution"), rollover);
});

test("Handschrift waehrend der Trennung wird beim Rollover mitgemeldet", async () => {
  schreiben(ink("r1", 200, 3, "aaa"));
  await senden("erste Frage");

  // Getrennt, und die Schuelerin schreibt weiter.
  schreiben(ink("r1", 200, 3, "aaa"), ink("r2", 300, 2, "ccc"));
  assert.equal(tutorContextCache.getState().dirty, true);

  const wire = await senden("und jetzt?");
  assert.ok(wire.startsWith("Revision 3:\n"), wire);
  assert.ok(canvas().includes("2 handwriting regions have not been read"));
});

// --- §5.6: der alte Marker kommt nirgends mehr vor --------------------------

test("keine Drahtfassung dieses Ablaufs traegt den alten `ctx`-Marker", async () => {
  const draht: string[] = [];
  schreiben(ink("r1", 200, 3, "aaa"));
  draht.push(await senden("erste Frage"));
  draht.push(await senden("zweite Frage"));
  schreiben(ink("r1", 200, 4, "aaaa"));
  draht.push(await senden("dritte Frage"));

  for (const wire of draht) {
    assert.ok(!wire.includes("[[CTX"), wire);
    assert.ok(!wire.includes("CTX"), wire);
    assert.ok(!/\[\[/.test(wire), wire);
  }
});

// --- §5.7: die beiden Besitzverhaeltnisse im Kontextcache -------------------

test("der Tool-Return traegt genau die drei Refresh-Felder", async () => {
  schreiben(ink("r1", 200, 3, "aaa"));
  tutorContextCache.beginContextPreparation();
  const { payload } = await tutorContextCache.awaitPreparedCanvasContext();

  assert.deepEqual(Object.keys(payload).sort(), [
    "canvas_markdown",
    "context_revision",
    "context_status",
  ]);
  assert.equal(payload.context_status, "ready");
});

test("eine handschriftliche Aenderung fasst die Sessionstart-Felder nie an", async () => {
  /*
   * Die Erfassung setzt beide Sessionstart-Felder — genau so, wie es
   * `useOracleUpload` nach der Wahl einer Teilaufgabe tut. Danach darf keine
   * Canvasaenderung sie noch anfassen: die Aufgabe wechselt nicht, waehrend die
   * Schuelerin rechnet.
   */
  tutorContextCache.setSessionExercise({
    subexercise_md: "Loese $3x = 12$ nach $x$ auf.",
    subexercise_id: "sub_" + "a".repeat(32),
  });
  const vorher = tutorContextCache.getSession();

  schreiben(ink("r1", 200, 3, "aaa"));
  await senden("erste Frage");
  schreiben(ink("r1", 200, 9, "zzz"));
  await senden("zweite Frage");

  const nachher = tutorContextCache.getSession();
  assert.deepEqual(nachher, vorher);
  assert.deepEqual(Object.keys(nachher).sort(), ["subexercise_id", "subexercise_md"]);
  // Und die Aufgabe steht nicht im Canvas-Feld — die beiden Wege bleiben getrennt.
  assert.ok(!canvas().includes(vorher.subexercise_md));
  assert.ok(!canvas().includes(vorher.subexercise_id));
});

test("bei einem Pipelinefehler geht kein alter Handschriftstand hinaus", async () => {
  schreiben(ink("r1", 200, 3, "aaa"));
  await senden("erste Frage");
  const zugestellt = canvas();
  assert.ok(zugestellt.includes("Handwriting"));

  tutorContextCache.setCanvasPipeline(async () => {
    throw new Error("pipeline_failed");
  });

  schreiben(ink("r1", 200, 8, "bbb"));
  tutorContextCache.beginContextPreparation();
  const { payload } = await tutorContextCache.awaitPreparedCanvasContext();

  assert.equal(payload.context_status, "failed");
  assert.equal(payload.canvas_markdown, "");
  // Der Canvas bleibt dirty: der naechste markierte Turn versucht es erneut.
  assert.equal(tutorContextCache.getState().dirty, true);
});
