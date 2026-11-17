/**
 * `pendingCanvasEdit.ts` — Auftrag „Fokus-/Selektions-Untersuchung".
 *
 * Der Fehler, den dieses Modul behebt, hatte zwei Stufen (siehe Doc-Kommentar der
 * Quelle): eine wartende Snapshot-Funktion sah die Formel nicht, UND — tiefer —
 * `dirty` blieb falsch, solange die Rasterung noch lief, sodass gar kein Marker
 * und kein Tool-Aufruf zustande kam. Beide Stufen werden hier einzeln geprueft.
 */
import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { tutorContextCache } from "../src/lib/tutor-context-cache.ts";
import { awaitPendingCanvasEdit, trackPendingCanvasEdit } from "../src/lib/pendingCanvasEdit.ts";

beforeEach(() => {
  tutorContextCache.reset();
});

test("ohne laufenden Commit kehrt awaitPendingCanvasEdit sofort zurueck", async () => {
  /*
   * "Immediately" as a property of scheduling, not of the wall clock — order 55.
   *
   * Until order 55 this read `Date.now() - started < 20`. In a suite run of
   * order 55 it measured 56 ms and went red while nothing here had changed:
   * `node --test` runs the files side by side, and the new DOM walk
   * (`tests/client-flow.test.ts`) keeps the processor busy for seconds. A wall
   * clock under load says nothing about this function.
   *
   * What "immediately" means here is stricter and load-free: it settles through
   * microtasks alone — no timer, no I/O, nothing it waits for. A handful of
   * microtask hops is enough; any timer or I/O would need a macrotask.
   */
  let settled = false;
  const waiter = awaitPendingCanvasEdit().then(() => {
    settled = true;
  });
  for (let hop = 0; hop < 5; hop += 1) await Promise.resolve();
  assert.ok(settled, "awaitPendingCanvasEdit waited for something although no commit runs");
  await waiter;
});

test("waehrend eines laufenden Commits wartet awaitPendingCanvasEdit auf dessen Ende", async () => {
  let resolveCommit!: () => void;
  const commit = new Promise<void>((resolve) => {
    resolveCommit = resolve;
  });
  trackPendingCanvasEdit(commit);

  let settled = false;
  const waiter = awaitPendingCanvasEdit().then(() => {
    settled = true;
  });

  await new Promise((resolve) => setTimeout(resolve, 10));
  assert.equal(settled, false, "darf nicht vor dem Commit-Ende aufloesen");

  resolveCommit();
  await waiter;
  assert.equal(settled, true);
});

test("ein gescheiterter Commit blockiert Wartende trotzdem nicht dauerhaft", async () => {
  trackPendingCanvasEdit(Promise.reject(new Error("Rasterung fehlgeschlagen")));
  // awaitPendingCanvasEdit schluckt den Fehler bewusst -- ein misslungener
  // Formel-Commit darf einen OCR-Lauf oder eine Tutor-Anfrage nicht mitreissen.
  await assert.doesNotReject(awaitPendingCanvasEdit());
});

test("nach Abschluss eines Commits ist die Sperre wieder frei", async () => {
  trackPendingCanvasEdit(Promise.resolve());
  await awaitPendingCanvasEdit();
  // Ein zweiter Aufruf ohne neuen Commit darf nicht auf den alten haengen bleiben.
  // Checked by scheduling, not by the wall clock — see the first test (order 55).
  let settled = false;
  const waiter = awaitPendingCanvasEdit().then(() => {
    settled = true;
  });
  for (let hop = 0; hop < 5; hop += 1) await Promise.resolve();
  assert.ok(settled, "the second call hangs on the finished commit");
  await waiter;
});

// --- Stufe 2: der eigentliche, tiefere Fehler -------------------------------

test("trackPendingCanvasEdit markiert SOFORT dirty — nicht erst nach dem Commit", () => {
  assert.equal(tutorContextCache.getState().dirty, false);

  let resolveCommit!: () => void;
  const commit = new Promise<void>((resolve) => {
    resolveCommit = resolve;
  });
  trackPendingCanvasEdit(commit);

  // Genau das war der Fehler: ohne diese Zeile bliebe dirty hier falsch, ein
  // sofortiges buildWire() haette also NIE einen Marker gesetzt.
  assert.equal(tutorContextCache.getState().dirty, true);

  resolveCommit();
});

test("ein Schnappschuss, der die Sperre respektiert, sieht den frisch committeten Stand", async () => {
  let resolveCommit!: () => void;
  const commit = new Promise<void>((resolve) => {
    resolveCommit = resolve;
  });

  // Simuliert readTutorScene(): sie liefert erst NACH dem Commit die neue Formel.
  let szeneHatFormel = false;
  tutorContextCache.setCanvasPipeline(async () => {
    await awaitPendingCanvasEdit();
    return szeneHatFormel ? "# Workspace\n\n1. Formula: $y=2x$" : "# Workspace\n\nempty";
  });

  trackPendingCanvasEdit(commit);
  const revision = tutorContextCache.beginContextPreparation();

  // Waehrenddessen "landet" die Formel — wie in `insertMathAt`, das die Szene
  // erst nach der Rasterung aktualisiert.
  szeneHatFormel = true;
  resolveCommit();

  const ergebnis = await tutorContextCache.awaitPreparedCanvasContext(revision);
  assert.equal(ergebnis.payload.context_status, "ready");
  assert.ok(ergebnis.payload.canvas_markdown.includes("y=2x"));
});
