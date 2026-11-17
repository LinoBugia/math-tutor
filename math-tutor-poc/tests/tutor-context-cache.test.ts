/**
 * Dirty-Marke, Coalescing, Concurrent Edit und Fehlerpfad des Kontext-Caches —
 * Auftrag 12, §4.B und Pflichtnachweise 1, 5, 7, 8, 9.
 *
 * Der Cache ist bewusst frameworkneutral geschrieben; deshalb laesst er sich
 * genau so pruefen, wie der Tool-Handler ihn benutzt.
 */
import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { pipelineKnobs, tutorContextCache } from "../src/lib/tutor-context-cache.ts";

beforeEach(() => {
  tutorContextCache.reset();
  pipelineKnobs.delayMs = 0;
  pipelineKnobs.shouldFail = false;
});

/** Eine Pipeline, die einen kontrollierten Stand liefert und ihre Aufrufe zaehlt. */
function stubPipeline(stände: string[]) {
  const starts: string[] = [];
  let index = 0;
  tutorContextCache.setCanvasPipeline(async (revision) => {
    starts.push(revision);
    const wert = stände[Math.min(index, stände.length - 1)];
    index += 1;
    return wert;
  });
  return { starts };
}

// --- Nachweis 1: sauberer Canvas -------------------------------------------

test("ohne Aenderung: nicht dirty, keine Pipeline, keine neue Revision", () => {
  const { starts } = stubPipeline(["egal"]);
  assert.equal(tutorContextCache.getState().dirty, false);

  const revision = tutorContextCache.beginContextPreparation();

  assert.equal(revision, "r1");
  assert.deepEqual(starts, []);
  assert.equal(tutorContextCache.getState().pendingContext, null);
});

// --- Nachweis 5: Coalescing -------------------------------------------------

test("viele Aenderungen vor dem Senden ergeben genau eine Revision", async () => {
  const { starts } = stubPipeline(["Stand nach allen Aenderungen"]);
  for (let i = 0; i < 25; i++) tutorContextCache.markCanvasDirty();

  const revision = tutorContextCache.beginContextPreparation();
  assert.equal(revision, "r2");
  assert.deepEqual(starts, ["r2"]);

  const ergebnis = await tutorContextCache.awaitPreparedCanvasContext();
  assert.equal(ergebnis.payload.context_revision, "r2");
  assert.equal(ergebnis.payload.canvas_markdown, "Stand nach allen Aenderungen");
  assert.equal(tutorContextCache.getState().dirty, false);
});

// --- Nachweis 8: direkt danach erneut senden --------------------------------

test("nach erfolgreichem Refresh ist der Canvas sauber — kein zweiter Toolgrund", async () => {
  const { starts } = stubPipeline(["Stand"]);
  tutorContextCache.markCanvasDirty();
  tutorContextCache.beginContextPreparation();
  await tutorContextCache.awaitPreparedCanvasContext();

  assert.equal(tutorContextCache.getState().dirty, false);
  assert.equal(tutorContextCache.beginContextPreparation(), "r2");
  assert.deepEqual(starts, ["r2"], "kein zweiter Pipelinestart");
});

// --- Nachweis 9: Concurrent Edit --------------------------------------------

test("Aenderung waehrend laufender Vorbereitung gilt nicht als zugestellt", async () => {
  let freigeben: (() => void) | null = null;
  const gate = new Promise<void>((resolve) => {
    freigeben = resolve;
  });
  const gelesen: string[] = [];
  let stand = "erster Stand";
  tutorContextCache.setCanvasPipeline(async (revision) => {
    const snapshot = stand; // synchron gelesen — wie die echte Pipeline
    await gate;
    gelesen.push(revision);
    return snapshot;
  });

  tutorContextCache.markCanvasDirty();
  tutorContextCache.beginContextPreparation();

  // Die Schuelerin schreibt weiter, waehrend der Tutor noch wartet.
  stand = "zweiter Stand";
  tutorContextCache.markCanvasDirty();

  freigeben!();
  const ergebnis = await tutorContextCache.awaitPreparedCanvasContext();

  assert.equal(ergebnis.payload.canvas_markdown, "erster Stand");
  assert.equal(ergebnis.payload.context_revision, "r2");
  assert.equal(
    tutorContextCache.getState().dirty,
    true,
    "der neuere Stand darf nicht als zugestellt gelten",
  );

  // Der naechste Send liefert ihn nach — als eigene Revision.
  assert.equal(tutorContextCache.beginContextPreparation(), "r3");
  const nach = await tutorContextCache.awaitPreparedCanvasContext();
  assert.equal(nach.payload.canvas_markdown, "zweiter Stand");
  assert.equal(nach.payload.context_revision, "r3");
  assert.equal(tutorContextCache.getState().dirty, false);
  assert.deepEqual(gelesen, ["r2", "r3"]);
});

// --- Fehlerpfad -------------------------------------------------------------

test("Pipelinefehler liefert leeren Inhalt mit failed — nie den alten Stand", async () => {
  tutorContextCache.setCanvasPipeline(async () => "guter Stand");
  tutorContextCache.markCanvasDirty();
  tutorContextCache.beginContextPreparation();
  await tutorContextCache.awaitPreparedCanvasContext();
  assert.equal(tutorContextCache.getCurrent().canvas_markdown, "guter Stand");

  tutorContextCache.setCanvasPipeline(async () => {
    throw new Error("canvas_unavailable");
  });
  tutorContextCache.markCanvasDirty();
  tutorContextCache.beginContextPreparation();
  const ergebnis = await tutorContextCache.awaitPreparedCanvasContext();

  assert.equal(ergebnis.payload.context_status, "failed");
  assert.equal(ergebnis.payload.canvas_markdown, "");
  assert.equal(tutorContextCache.getState().dirty, true, "bleibt erneut versuchbar");
});

test("Tool-Aufruf ohne Vorbereitung liefert bei dirty Canvas keinen alten Inhalt", async () => {
  tutorContextCache.setCanvasPipeline(async () => "neuer Stand");
  tutorContextCache.markCanvasDirty();

  const ergebnis = await tutorContextCache.awaitPreparedCanvasContext();

  assert.equal(ergebnis.hadPending, false);
  assert.equal(ergebnis.payload.context_status, "stale");
  assert.equal(ergebnis.payload.canvas_markdown, "");
});

test("der Tool-Return traegt genau drei Felder", async () => {
  tutorContextCache.setCanvasPipeline(async () => "Stand");
  tutorContextCache.markCanvasDirty();
  tutorContextCache.beginContextPreparation();
  const { payload } = await tutorContextCache.awaitPreparedCanvasContext();

  assert.deepEqual(Object.keys(payload).sort(), [
    "canvas_markdown",
    "context_revision",
    "context_status",
  ]);
});

test("der Canvas-Refresh fasst die Sessionstart-Felder nie an", async () => {
  tutorContextCache.setSessionExercise({
    subexercise_md: "Teilaufgabe aus Modul A",
    subexercise_id: "sub_kennung",
  });
  const vorher = tutorContextCache.getSession();
  tutorContextCache.setCanvasPipeline(async () => "Stand");
  tutorContextCache.markCanvasDirty();
  tutorContextCache.beginContextPreparation();
  const { payload } = await tutorContextCache.awaitPreparedCanvasContext();

  assert.ok(!("subexercise_md" in payload));
  assert.ok(!("subexercise_id" in payload));
  assert.deepEqual(tutorContextCache.getSession(), vorher);
});

/*
 * Invariante S im Kontextcache: das Loesungsfeld ist ausgebaut, nicht geleert.
 * Ein `solution_markdown: ""` waere die fertig verlegte Leitung, die Auftrag 23
 * ausdruecklich entfernt — es koennte jederzeit wieder gefuellt werden.
 */
test("weder Sessionstand noch Sicht kennen ein Loesungsfeld", () => {
  assert.deepEqual(Object.keys(tutorContextCache.getSession()).sort(), [
    "subexercise_id",
    "subexercise_md",
  ]);
  const serialisiert = JSON.stringify(tutorContextCache.getCurrent());
  assert.ok(!serialisiert.includes("solution"), serialisiert);
});

test("setSessionExercise ruehrt die Refresh-Felder nicht an", async () => {
  tutorContextCache.setCanvasPipeline(async () => "Stand nach dem Refresh");
  tutorContextCache.markCanvasDirty();
  tutorContextCache.beginContextPreparation();
  await tutorContextCache.awaitPreparedCanvasContext();

  const vorher = tutorContextCache.getCurrent();
  const zustandVorher = tutorContextCache.getState();

  tutorContextCache.setSessionExercise({
    subexercise_md: "Neue Teilaufgabe",
    subexercise_id: "sub_zwei",
  });

  const nachher = tutorContextCache.getCurrent();
  assert.equal(nachher.canvas_markdown, vorher.canvas_markdown);
  assert.equal(nachher.context_revision, vorher.context_revision);
  assert.equal(nachher.context_status, vorher.context_status);
  // Und es wird nichts dirty markiert und keine Vorbereitung gestartet.
  assert.deepEqual(tutorContextCache.getState(), zustandVorher);
});

test("die echte Pipeline bringt ihren Anfangsstand mit", () => {
  tutorContextCache.setCanvasPipeline(async () => "spaeter", "leeres Blatt");
  assert.equal(tutorContextCache.getCurrent().canvas_markdown, "leeres Blatt");
  assert.equal(tutorContextCache.getCurrent().context_revision, "r1");
  assert.equal(tutorContextCache.getState().dirty, false);
});

// --- Die vier Sessionwerte der Conversation-Initialisierung ------------------

test("getCurrent liefert genau die vier Initialwerte — und veraendert nichts", async () => {
  tutorContextCache.setCanvasPipeline(async () => "Stand nach dem Refresh");
  tutorContextCache.markCanvasDirty();
  tutorContextCache.beginContextPreparation();
  await tutorContextCache.awaitPreparedCanvasContext();

  const vorher = tutorContextCache.getState();
  const view = tutorContextCache.getCurrent();

  assert.deepEqual(Object.keys(view).sort(), [
    "canvas_markdown",
    "context_revision",
    "context_status",
    "subexercise_id",
    "subexercise_md",
  ]);
  // Der zuletzt ZUGESTELLTE Stand, nicht ein frisch geholter.
  assert.equal(view.canvas_markdown, "Stand nach dem Refresh");
  assert.equal(view.context_revision, "r2");

  /*
   * Der entscheidende Teil: das Lesen fuer die Initialisierung darf den Canvas
   * weder dirty markieren noch eine Vorbereitung starten — sonst zoege jede neue
   * Conversation einen Tool-Aufruf nach sich, den niemand angefordert hat.
   */
  const nachher = tutorContextCache.getState();
  assert.deepEqual(nachher, vorher);
  assert.equal(nachher.dirty, false);
  assert.equal(nachher.pendingContext, null);
});

test("bei dirty Canvas traegt der Initialwert den zuletzt zugestellten Stand", async () => {
  tutorContextCache.setCanvasPipeline(async () => "zugestellt");
  tutorContextCache.markCanvasDirty();
  tutorContextCache.beginContextPreparation();
  await tutorContextCache.awaitPreparedCanvasContext();

  // Danach schreibt die Schuelerin weiter — noch nicht zugestellt.
  tutorContextCache.markCanvasDirty();

  const view = tutorContextCache.getCurrent();
  assert.equal(view.canvas_markdown, "zugestellt");
  assert.equal(view.context_revision, "r2");
  assert.equal(tutorContextCache.getState().dirty, true, "der Marker holt den Rest nach");
});
