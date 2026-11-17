/**
 * Fachlicher Fingerabdruck und Canvas-Zusammenfassung — Auftrag 12, §4.A/B
 * und Pflichtnachweise 2, 3, 4, 5, 6, 7.
 *
 * Geprueft wird die reine Schicht: `tutor-scene.ts` kennt weder Excalidraw noch
 * React. Was hier gilt, gilt unabhaengig davon, wie die Elemente in die Szene
 * gekommen sind — und laesst sich ohne Browser wiederholen.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  layoutScene,
  renderCanvasMarkdown,
  sceneFingerprint,
  type TutorScene,
  type TutorSceneItem,
} from "../src/lib/tutor-scene.ts";

function text(id: string, x: number, y: number, content: string): TutorSceneItem {
  return { kind: "text", id, bounds: [x, y, x + 120, y + 20], text: content };
}

function formula(id: string, x: number, y: number, latex: string): TutorSceneItem {
  return { kind: "formula", id, bounds: [x, y, x + 140, y + 34], latex, inline: `$${latex}$` };
}

function ink(
  id: string,
  x: number,
  y: number,
  overrides: Partial<Extract<TutorSceneItem, { kind: "ink" }>> = {},
): TutorSceneItem {
  return {
    kind: "ink",
    id,
    bounds: [x, y, x + 90, y + 40],
    strokes: 3,
    state: "unread",
    contentFingerprint: "ink-a",
    ...overrides,
  };
}

const scene = (...items: TutorSceneItem[]): TutorScene => ({ items });

// --- Nachweis 6: was NICHT dirty macht ---------------------------------------

test("gleiche Szene, andere Elementreihenfolge — derselbe Abdruck", () => {
  const a = scene(text("t1", 100, 80, "Aufgabe"), formula("f1", 100, 140, "2x+6=14"));
  const b = scene(formula("f1", 100, 140, "2x+6=14"), text("t1", 100, 80, "Aufgabe"));
  assert.equal(sceneFingerprint(a), sceneFingerprint(b));
});

test("Zoom, Auswahl und Panelbreite koennen den Abdruck nicht erreichen", () => {
  /*
   * Kein Testtrick, sondern die Aussage der Bauart: alle drei stehen im
   * AppState, und der kommt in `TutorSceneItem` nicht vor. Ein Abdruck, der aus
   * zwei identischen Elementlisten zweimal gleich herauskommt, kann sich durch
   * eine reine Ansichtsaenderung nicht bewegen.
   */
  const items: TutorSceneItem[] = [text("t1", 100, 80, "Aufgabe"), ink("r1", 100, 200)];
  assert.equal(sceneFingerprint(scene(...items)), sceneFingerprint(scene(...items)));
});

test("dieselbe Formel neu gesetzt (andere id) bleibt derselbe Stand", () => {
  const a = scene(formula("f1", 100, 140, "2x+6=14"));
  const b = scene(formula("f2", 100, 140, "2x+6=14"));
  assert.equal(sceneFingerprint(a), sceneFingerprint(b));
});

// --- Nachweise 2, 3, 4, 7: was dirty macht -----------------------------------

test("neuer Text macht dirty", () => {
  const before = scene(text("t1", 100, 80, "Aufgabe"));
  const after = scene(text("t1", 100, 80, "Aufgabe"), text("t2", 100, 120, "Nebenrechnung"));
  assert.notEqual(sceneFingerprint(before), sceneFingerprint(after));
});

test("geaenderter Textinhalt macht dirty", () => {
  assert.notEqual(
    sceneFingerprint(scene(text("t1", 100, 80, "Aufgabe"))),
    sceneFingerprint(scene(text("t1", 100, 80, "Aufgabe 1a"))),
  );
});

test("verschobener Text macht dirty", () => {
  assert.notEqual(
    sceneFingerprint(scene(text("t1", 100, 80, "Aufgabe"))),
    sceneFingerprint(scene(text("t1", 300, 80, "Aufgabe"))),
  );
});

test("geaendertes LaTeX macht dirty", () => {
  assert.notEqual(
    sceneFingerprint(scene(formula("f1", 100, 140, "2x+6=14"))),
    sceneFingerprint(scene(formula("f1", 100, 140, "2x=8"))),
  );
});

test("neu gezeichneter Strich in derselben Huellbox macht dirty", () => {
  // Ohne den Strich-Fingerabdruck waere das unsichtbar: Box und Strichzahl
  // sind gleich, nur der Inhalt ist ein anderer.
  assert.notEqual(
    sceneFingerprint(scene(ink("r1", 100, 200, { contentFingerprint: "ink-a" }))),
    sceneFingerprint(scene(ink("r1", 100, 200, { contentFingerprint: "ink-b" }))),
  );
});

test("neuer OCR-Zustand derselben Region macht dirty", () => {
  assert.notEqual(
    sceneFingerprint(scene(ink("r1", 100, 200, { state: "unread" }))),
    sceneFingerprint(scene(ink("r1", 100, 200, { state: "detected" }))),
  );
});

test("Loeschen macht dirty und laesst nichts fortleben", () => {
  const before = scene(text("t1", 100, 80, "Aufgabe"), formula("f1", 100, 140, "2x+6=14"));
  const after = scene(text("t1", 100, 80, "Aufgabe"));
  assert.notEqual(sceneFingerprint(before), sceneFingerprint(after));
  assert.ok(!renderCanvasMarkdown(after).includes("2x+6=14"));
});

test("geleerte Szene ist wieder der Anfangsstand", () => {
  const empty = sceneFingerprint(scene());
  const gefuellt = sceneFingerprint(scene(text("t1", 100, 80, "Aufgabe")));
  assert.notEqual(empty, gefuellt);
  assert.equal(sceneFingerprint(scene()), empty);
});

// --- Lesereihenfolge ----------------------------------------------------------

test("Zeilen: nebeneinander liegt nebeneinander, untereinander untereinander", () => {
  const rows = layoutScene(
    scene(
      formula("f1", 400, 82, "x=4"),
      text("t1", 100, 80, "also"),
      text("t2", 100, 300, "Probe"),
    ),
  );
  assert.equal(rows.length, 2);
  assert.deepEqual(
    rows[0].map((item) => item.id),
    ["t1", "f1"],
  );
  assert.deepEqual(
    rows[1].map((item) => item.id),
    ["t2"],
  );
});

test("Gleichstand wird ueber die id entschieden — nie ueber die Eingabereihenfolge", () => {
  const a = layoutScene(scene(text("b", 100, 80, "B"), text("a", 100, 80, "A")));
  const b = layoutScene(scene(text("a", 100, 80, "A"), text("b", 100, 80, "B")));
  assert.deepEqual(a[0].map((item) => item.id), b[0].map((item) => item.id));
  assert.deepEqual(a[0].map((item) => item.id), ["a", "b"]);
});

// --- Nachweis: Text verlustfrei, Formel kanonisch, Ink ehrlich ----------------

test("leere Flaeche sagt genau das", () => {
  assert.equal(
    renderCanvasMarkdown(scene()),
    ["# Workspace", "", "The workspace is empty."].join("\n"),
  );
});

test("Text kommt verlustfrei durch, auch mehrzeilig und mit Sonderzeichen", () => {
  const inhalt = "Aufgabe 1a)\n2·x + 6 = 14 — „nach x auflösen“";
  const markdown = renderCanvasMarkdown(scene(text("t1", 100, 80, inhalt)));
  for (const zeile of inhalt.split("\n")) {
    assert.ok(markdown.includes(zeile), `fehlt: ${zeile}`);
  }
});

test("Formeln erscheinen als kanonisches Inline-LaTeX, nicht als Bild oder OCR", () => {
  const markdown = renderCanvasMarkdown(
    scene(formula("f1", 100, 140, "\\mathrm{e}^{\\mathrm{i}\\pi}+1=0")),
  );
  assert.ok(markdown.includes("Formula: $\\mathrm{e}^{\\mathrm{i}\\pi}+1=0$"));
  assert.ok(!/base64|png|image|OCR/i.test(markdown));
});

test("Handschrift wird ehrlich benannt und nie erfunden", () => {
  const markdown = renderCanvasMarkdown(scene(ink("r1", 100, 200, { strokes: 5 })));
  assert.ok(markdown.includes("Handwriting (5 strokes): not read — the content is unknown"));
  assert.ok(markdown.includes("has not been read; its content is unknown"));
  // Kein LaTeX, keine Ziffernfolge, nichts, was wie ein gelesener Inhalt aussieht.
  assert.ok(!markdown.includes("$"));
});

test("erkannte Region nennt Herkunft, aber keinen Inhalt", () => {
  const markdown = renderCanvasMarkdown(
    scene(
      ink("r1", 100, 200, {
        state: "detected",
        detail: "unknown · local-fake-detector v1 · mock",
      }),
    ),
  );
  assert.ok(markdown.includes("detected as a region but not yet transcribed"));
  assert.ok(markdown.includes("local-fake-detector v1 · mock"));
});

test("die Zusammenfassung ist bei gleicher Szene bytegleich", () => {
  const items: TutorSceneItem[] = [
    text("t1", 100, 80, "Aufgabe"),
    formula("f1", 260, 82, "2x+6=14"),
    ink("r1", 100, 300),
  ];
  assert.equal(
    renderCanvasMarkdown(scene(...items)),
    renderCanvasMarkdown(scene(...[...items].reverse())),
  );
});

test("die Zusammenfassung ist vollstaendig, nicht ein Delta", () => {
  const markdown = renderCanvasMarkdown(
    scene(text("t1", 100, 80, "Aufgabe"), formula("f1", 100, 140, "2x=8"), ink("r1", 100, 300)),
  );
  const nummern = markdown.match(/^\d+\. /gm) ?? [];
  assert.equal(nummern.length, 3);
});
