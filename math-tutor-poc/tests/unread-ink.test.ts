/**
 * Was der Tutor ohne OCR bekommt — Auftrag 19, §4.2 und §5.2/§5.3.
 *
 * Zwei Aussagen, und sie duerfen sich nie vermischen:
 *
 *   getippter Inhalt  → exakt, verlustfrei, unveraendert (er liegt kanonisch vor)
 *   Handschrift       → „hier steht etwas, das ich nicht lesen kann" — sonst nichts
 *
 * Der zweite Fall ist der gefaehrliche. Ein Platzhalter, der wie Inhalt aussieht,
 * waere schlimmer als die Luecke: der Tutor spraeche dann ueber eine Rechnung, die
 * niemand geschrieben hat. Diese Suite prueft deshalb nicht nur, dass die richtige
 * Aussage dasteht, sondern auch, dass keine falsche danebensteht.
 *
 * Alles hier laeuft auf reinen Modulen: `tutor-scene.ts` hat keinen Import,
 * `inkReading.ts` nur Typimporte. Kein Browser, kein Timing, kein Zufall.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  renderCanvasMarkdown,
  sceneFingerprint,
  type TutorScene,
  type TutorSceneItem,
} from "../src/lib/tutor-scene.ts";
import { UNREAD_INK, tutorTabsForUnreadInk, unreadInk } from "../src/lib/inkReading.ts";
import { STRINGS } from "../src/lib/i18n.ts";

// --- Bausteine --------------------------------------------------------------

const text = (id: string, x: number, y: number, inhalt: string): TutorSceneItem => ({
  kind: "text",
  id,
  bounds: [x, y, x + 120, y + 24],
  text: inhalt,
});

const formula = (id: string, x: number, y: number, latex: string): TutorSceneItem => ({
  kind: "formula",
  id,
  bounds: [x, y, x + 90, y + 26],
  latex,
  inline: `$${latex}$`,
});

const ink = (
  id: string,
  x: number,
  y: number,
  strokes = 3,
  contentFingerprint = "abc123",
): TutorSceneItem => ({
  kind: "ink",
  id,
  bounds: [x, y, x + 140, y + 40],
  strokes,
  state: "unread",
  contentFingerprint,
});

const scene = (...items: TutorSceneItem[]): TutorScene => ({ items });

// --- §5.2: getippter Inhalt bleibt exakt ------------------------------------

test("getippter Text kommt zeichengenau durch — mehrzeilig, mit Umlauten und Sonderzeichen", () => {
  const inhalt = "Rechnung für Prüfung:\n2x + 6 = 14  ⇒  x = 4\n„Probe\" & <Test> 100 %";
  const markdown = renderCanvasMarkdown(scene(text("t1", 100, 80, inhalt)));

  // Jede Zeile steht drin, unveraendert. Fortsetzungszeilen sind nur eingerueckt —
  // das ist Markdown-Listensyntax und keine Aenderung am Inhalt.
  for (const zeile of inhalt.split("\n")) {
    assert.ok(markdown.includes(zeile), `Zeile fehlt oder wurde veraendert: ${zeile}`);
  }
  assert.ok(markdown.includes("Text: Rechnung für Prüfung:"));
});

test("MathLive-Formeln erscheinen als kanonisches LaTeX, nie als Bild oder Beschreibung", () => {
  const markdown = renderCanvasMarkdown(scene(formula("f1", 100, 80, "\\frac{2x+6}{2} = 7")));
  assert.ok(markdown.includes("Formula: $\\frac{2x+6}{2} = 7$"));
  // Kein Rasterweg, keine Erkennung, keine zweite Kanonisierung.
  assert.ok(!/base64|png|image|data:|OCR/i.test(markdown));
});

test("getippter Inhalt und Handschrift stehen nebeneinander, ohne sich zu vermischen", () => {
  const markdown = renderCanvasMarkdown(
    scene(text("t1", 100, 80, "Aufgabe 3"), formula("f1", 260, 82, "2x+6=14"), ink("r1", 100, 300)),
  );
  const zeilen = markdown.split("\n").filter((zeile) => /^\d+\./.test(zeile));
  assert.equal(zeilen.length, 3);
  assert.ok(zeilen[0].includes("Text: Aufgabe 3"));
  assert.ok(zeilen[1].includes("Formula: $2x+6=14$"));
  assert.ok(zeilen[2].includes("Handwriting"));
  // Die Handschriftzeile traegt nichts aus den beiden anderen.
  assert.ok(!zeilen[2].includes("Aufgabe"));
  assert.ok(!zeilen[2].includes("2x+6=14"));
});

// --- §5.3: Handschrift ohne Inhalt ------------------------------------------

test("Freedraw erscheint als ungelesene Ink: Ort und Umfang, aber kein Inhalt", () => {
  const markdown = renderCanvasMarkdown(scene(ink("r1", 100, 200, 5)));

  // Ort (Zeile) und Umfang (Striche) — das ist alles, was der Client wirklich weiss.
  assert.ok(markdown.includes("[Row 1] Handwriting (5 strokes):"));
  assert.ok(markdown.includes("not read"));
  assert.ok(markdown.includes("content is unknown"));
});

test("in einer reinen Handschrift-Zusammenfassung steht nichts, was als Inhalt gelesen werden kann", () => {
  const markdown = renderCanvasMarkdown(scene(ink("r1", 100, 200, 5), ink("r2", 100, 320, 2)));

  /*
   * Woertlich geprueft, nicht stichprobenhaft: dies ist die Stelle, an der eine
   * erfundene Transkription auftauchen wuerde. Jede Zahl darin ist eine, die der
   * Client wirklich zaehlen kann — Listenplatz, Zeile, Strichzahl, Regionszahl.
   * Nichts davon stammt vom Blatt.
   */
  assert.equal(
    markdown,
    [
      "# Workspace",
      "",
      "1. [Row 1] Handwriting (5 strokes): not read — the content is unknown",
      "2. [Row 2] Handwriting (2 strokes): not read — the content is unknown",
      "",
      "_2 handwriting regions have not been read; their content is unknown._",
    ].join("\n"),
  );
  // Kein LaTeX, keine Formelzeichen, keine erfundene Rechnung.
  assert.ok(!markdown.includes("$"));
  assert.ok(!/[=+×÷]/.test(markdown));
});

test("die Schlusszeile sagt, dass Handschrift unlesbar ist — nicht, dass sie noch komme", () => {
  const eine = renderCanvasMarkdown(scene(ink("r1", 100, 200)));
  const zwei = renderCanvasMarkdown(scene(ink("r1", 100, 200), ink("r2", 100, 320)));

  assert.ok(eine.includes("One handwriting region has not been read; its content is unknown."));
  assert.ok(zwei.includes("2 handwriting regions have not been read; their content is unknown."));

  /*
   * Der Unterschied zu frueher ist der ganze Auftrag: „noch nicht transkribiert"
   * ist ein Versprechen auf einen Dienst, den es im Standardbau nicht gibt. Der
   * Tutor darf nicht auf eine Lesung warten, die nie kommt.
   */
  for (const markdown of [eine, zwei]) {
    assert.ok(!markdown.includes("transkribiert"));
    assert.ok(!markdown.includes("noch nicht eingelesen"));
    assert.ok(!/OCR/i.test(markdown));
  }
});

test("ohne Handschrift steht auch keine Handschriftzeile da", () => {
  const markdown = renderCanvasMarkdown(scene(text("t1", 100, 80, "nur Text")));
  assert.ok(!markdown.includes("Handwriting"));
});

test("die leere Flaeche sagt genau das und erfindet keine Ink", () => {
  assert.equal(
    renderCanvasMarkdown(scene()),
    ["# Workspace", "", "The workspace is empty."].join("\n"),
  );
});

// --- Die Lesung selbst: ohne OCR gibt es genau eine Antwort ------------------

test("ohne Lesung ist jede Ink `unread` — fuer jede Strichmenge, ohne Zusatzangabe", () => {
  for (const strokes of [[], ["a"], ["a", "b", "c"]]) {
    const lesung = unreadInk(strokes);
    assert.equal(lesung.state, "unread");
    assert.equal(lesung.detail, undefined);
    // Kein Inhaltsfeld — auch kein leeres. Was es nicht gibt, kann nicht ausgeliefert werden.
    assert.deepEqual(Object.keys(lesung), ["state"]);
  }
});

test("die Vorgabe-Lesung ist ein fester Wert und keine wechselnde Auskunft", () => {
  assert.equal(unreadInk(["a"]), UNREAD_INK);
  assert.equal(unreadInk(["a"]), unreadInk(["b"]));
});

test("das Auge an ungelesener Ink zeigt einen Zustand, nie einen Inhalt", () => {
  const tabs = tutorTabsForUnreadInk();
  assert.equal(tabs.length, 1);
  assert.equal(tabs[0].id, "text");
  // Der Inhalt kommt aus der Sprachschicht — es gibt kein `text` und kein `latex`,
  // also auch nichts, was versehentlich als Transkription durchginge.
  assert.equal(tabs[0].textKey, "eye.handwriting");
  assert.equal(tabs[0].text, undefined);
  assert.equal(tabs[0].latex, undefined);
  assert.equal(tabs[0].detail, undefined);
});

test("der Text am Auge verspricht keine spaetere Erkennung mehr", () => {
  for (const sprache of ["de", "en"] as const) {
    const satz = STRINGS[sprache]["eye.handwriting"];
    assert.ok(!/OCR/i.test(satz), `${sprache}: nennt OCR`);
    assert.ok(!/später|later|noch nicht|not yet/i.test(satz), `${sprache}: verspricht eine Lesung`);
    assert.ok(/nicht lesen|cannot read/i.test(satz), `${sprache}: sagt nicht, dass er nicht liest`);
  }
});

// --- Der Fingerabdruck bleibt an der Ink haengen ----------------------------

test("zwei verschiedene Handschriften sind zwei verschiedene Staende", () => {
  assert.notEqual(
    sceneFingerprint(scene(ink("r1", 100, 200, 3, "aaa"))),
    sceneFingerprint(scene(ink("r1", 100, 200, 3, "bbb"))),
  );
});

test("dieselbe Handschrift ergibt denselben Stand — Wort fuer Wort dieselbe Zusammenfassung", () => {
  const einmal = scene(text("t1", 100, 80, "Aufgabe"), ink("r1", 100, 200));
  const nochmal = scene(text("t1", 100, 80, "Aufgabe"), ink("r1", 100, 200));
  assert.equal(sceneFingerprint(einmal), sceneFingerprint(nochmal));
  assert.equal(renderCanvasMarkdown(einmal), renderCanvasMarkdown(nochmal));
});
