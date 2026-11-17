/**
 * Der explizite Canvas-Revision-Marker — Mini-Auftrag „expliziter
 * Canvas-Revision-Marker".
 *
 * Auf dem Draht steht seit diesem Auftrag `Revision <N>:` statt `[[CTX:rN]]`.
 * Geaendert hat sich nur die Schreibweise; wann markiert wird, wer die Revision
 * zaehlt und was das ausloest, ist unveraendert das Protokoll aus Auftrag 11.
 * Genau diese Trennung wird hier gepruefft: die neue Form Zeichen fuer Zeichen,
 * und daneben die alten Invarianten, die sie nicht angetastet haben darf.
 */
import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import {
  buildMarkedMessage,
  normalizeRevisionId,
  readMarkedRevision,
  stripContextMarker,
} from "../src/features/tutor-agent/contract.ts";
import { pipelineKnobs, tutorContextCache } from "../src/lib/tutor-context-cache.ts";

beforeEach(() => {
  tutorContextCache.reset();
  // Deterministisch: keine Wartezeit, kein erzwungener Fehler, kein Timing-Test.
  pipelineKnobs.delayMs = 0;
});

/** Ein Turn, wie ihn `buildWire` fahren wuerde: dirty → Marker → zugestellt. */
async function markiertenTurnFahren(frage: string): Promise<string> {
  tutorContextCache.markCanvasDirty();
  const wire = buildMarkedMessage(tutorContextCache.beginContextPreparation(), frage);
  await tutorContextCache.awaitPreparedCanvasContext();
  return wire;
}

// --- Die Schreibweise selbst ------------------------------------------------

test("die Drahtfassung beginnt exakt mit `Revision <Zahl>:` und dann der Frage", () => {
  assert.equal(buildMarkedMessage("r2", "Wie geht es weiter?"), "Revision 2:\nWie geht es weiter?");
});

test("die blanke Zahl steht im Marker, nicht die interne `rN`-Form", () => {
  const wire = buildMarkedMessage("r7", "Frage");
  assert.ok(wire.startsWith("Revision 7:"));
  assert.ok(!wire.includes("r7"));
});

test("das alte Kuerzel kommt in keiner Drahtfassung mehr vor", () => {
  for (const revision of ["r1", "r2", "r13", "r104"]) {
    const wire = buildMarkedMessage(revision, "Frage");
    assert.ok(!wire.includes("[[CTX:"), `${revision} traegt noch das alte Kuerzel`);
    assert.ok(!wire.includes("CTX"), `${revision} traegt noch das alte Kuerzel`);
  }
});

test("der Marker ist konstant bis auf die Zahl — kein Nutzer-, kein Canvasinhalt", () => {
  /*
   * Der Grund fuer diesen Test: der Marker ist Metadatum, keine Nutzeraeusserung.
   * Geriete je ein Stueck Frage oder Canvas in das Praefix, waere er weder
   * konstant noch als Steuerzeichen erkennbar — und der Tutor laese ihn als Inhalt.
   */
  const frage = "Ist $x = 4$ richtig?";
  const canvas = "# Workspace\n\n1. Formula: $2x + 6 = 14$";
  const praefix = buildMarkedMessage("r5", frage).slice(0, -frage.length);

  assert.equal(praefix, "Revision 5:\n");
  assert.ok(!praefix.includes(frage));
  assert.ok(!praefix.includes(canvas));
  // Dasselbe Praefix, voellig andere Frage: nur die Zahl bestimmt es.
  assert.equal(buildMarkedMessage("r5", "etwas ganz anderes").slice(0, praefix.length), praefix);
});

// --- Die Frage bleibt unangetastet ------------------------------------------

test("der Inhalt hinter dem Praefix bleibt bytegleich — auch mehrzeilig und mit LaTeX", () => {
  const frage = "Ich habe hier:\n$2x + 6 = 14$\n\nStimmt das so, oder muss ich zuerst −6 rechnen?";
  const wire = buildMarkedMessage("r3", frage);
  assert.equal(wire, `Revision 3:\n${frage}`);
  assert.equal(wire.slice("Revision 3:\n".length), frage);
});

test("markieren und wieder abstreifen ergibt exakt die urspruengliche Frage", () => {
  for (const frage of ["kurz", "mit Umlauten: Prüfung Größe", "$\\frac{1}{2}$", "a\nb\nc"]) {
    assert.equal(stripContextMarker(buildMarkedMessage("r4", frage)), frage);
  }
});

test("die Revision ueberlebt den Rundweg durch den Draht in der internen Form", () => {
  for (const revision of ["r1", "r2", "r42"]) {
    assert.equal(readMarkedRevision(buildMarkedMessage(revision, "Frage")), revision);
  }
});

test("eine unmarkierte Frage bleibt unberuehrt und meldet keine Revision", () => {
  const frage = "Wie geht es weiter?";
  assert.equal(stripContextMarker(frage), frage);
  assert.equal(readMarkedRevision(frage), null);
});

// --- Die Schranke gegen versehentlichen Nutzertext --------------------------

test("`Revision 2:` mitten im Satz der Nutzerin bleibt gewoehnlicher Text", () => {
  /*
   * Diese Schranke braucht die ausgeschriebene Fassung staerker als das alte
   * Kuerzel: `[[CTX:r3]]` tippt niemand versehentlich, „Revision 2:" schon eher.
   * Der Ausdruck verlangt deshalb hinter dem Doppelpunkt einen Zeilenumbruch
   * oder das Textende — nicht bloss den Zeilenanfang.
   */
  const inline = "Revision 2: das ist meine zweite Fassung";
  assert.equal(stripContextMarker(inline), inline);
  assert.equal(readMarkedRevision(inline), null);

  const mittendrin = "Schau mal\nRevision 2:\nist das richtig?";
  assert.equal(stripContextMarker(mittendrin), mittendrin);
  assert.equal(readMarkedRevision(mittendrin), null);
});

test("ohne Zahl ist es kein Marker", () => {
  for (const text of ["Revision:\nFrage", "Revision r2:\nFrage", "revision 2:\nFrage"]) {
    assert.equal(stripContextMarker(text), text);
    assert.equal(readMarkedRevision(text), null);
  }
});

// --- Die Zaehlweise, unveraendert -------------------------------------------

test("der Anfangsstand ist Revision 1 und geht ohne Marker hinaus", () => {
  /*
   * Revision 1 ist der Stand, den die Sitzung als Dynamic Variable mitbekommt.
   * Ein sauberer Canvas erzeugt keinen Marker — der erste Turn kommt ohne Tool
   * aus (Auftrag 11, Nachweis 1). Der erste Marker ueberhaupt lautet deshalb
   * `Revision 2:`.
   */
  assert.equal(tutorContextCache.getCurrent().context_revision, "r1");
  assert.equal(tutorContextCache.getState().dirty, false);
});

test("die erste materielle Aenderung sendet `Revision 2:`", async () => {
  assert.ok((await markiertenTurnFahren("Und jetzt?")).startsWith("Revision 2:\n"));
  assert.equal(tutorContextCache.getCurrent().context_revision, "r2");
});

test("die naechste materielle Aenderung sendet `Revision 3:` — monoton, ohne Luecke", async () => {
  await markiertenTurnFahren("erste Frage");
  assert.ok((await markiertenTurnFahren("zweite Frage")).startsWith("Revision 3:\n"));
  assert.equal(tutorContextCache.getCurrent().context_revision, "r3");
});

test("unveraenderter Canvas: kein Marker und keine Erhoehung", async () => {
  await markiertenTurnFahren("erste Frage");
  assert.equal(tutorContextCache.getState().dirty, false);
  // Genau das prueft `buildWire`, bevor es ueberhaupt markiert.
  assert.equal(tutorContextCache.getCurrent().context_revision, "r2");
  assert.equal(tutorContextCache.getState().revision, "r2");
});

test("mehrere Aenderungen vor dem Senden fallen zu EINER Revision zusammen", async () => {
  tutorContextCache.markCanvasDirty();
  tutorContextCache.markCanvasDirty();
  tutorContextCache.markCanvasDirty();
  const wire = buildMarkedMessage(tutorContextCache.beginContextPreparation(), "Frage");
  await tutorContextCache.awaitPreparedCanvasContext();
  assert.ok(wire.startsWith("Revision 2:\n"));
  assert.equal(tutorContextCache.getCurrent().context_revision, "r2");
});

test("wiederholtes Vorbereiten desselben Standes erhoeht die Revision nicht", () => {
  /*
   * Der Rollover-Fall aus Auftrag 12: reisst die Verbindung ab und wird fuer
   * denselben Turn neu aufgebaut, laeuft `beginContextPreparation` erneut. Ein
   * kuenstlicher Sprung waere hier ein echter Fehler — der Tutor haelte eine
   * Revision fuer verpasst, die es nie gab.
   */
  tutorContextCache.markCanvasDirty();
  const ersteFassung = buildMarkedMessage(tutorContextCache.beginContextPreparation(), "Frage");
  const zweiteFassung = buildMarkedMessage(tutorContextCache.beginContextPreparation(), "Frage");
  assert.equal(ersteFassung, zweiteFassung);
  assert.ok(ersteFassung.startsWith("Revision 2:\n"));
});

// --- Der optionale `revision`-Parameter des Client Tools --------------------

test("das Dashboard darf die Revision blank oder in interner Form mitgeben", () => {
  /*
   * Im Marker steht jetzt eine blanke Zahl. Reicht das Modell genau die als
   * `revision`-Parameter durch, muss sie die vorbereitete Pipeline treffen —
   * sonst laege der fertige Stand daneben und der Cache lieferte „stale".
   */
  assert.equal(normalizeRevisionId("2"), "r2");
  assert.equal(normalizeRevisionId("r2"), "r2");
  assert.equal(normalizeRevisionId(" 2 "), "r2");
  assert.equal(normalizeRevisionId("Revision 2"), "Revision 2");
  assert.equal(normalizeRevisionId("irgendwas"), "irgendwas");
});

test("eine blank mitgegebene Revision holt denselben Stand wie die interne Form", async () => {
  tutorContextCache.markCanvasDirty();
  const revision = tutorContextCache.beginContextPreparation();
  assert.equal(revision, "r2");

  const ergebnis = await tutorContextCache.awaitPreparedCanvasContext(normalizeRevisionId("2"));
  assert.equal(ergebnis.payload.context_status, "ready");
  assert.equal(ergebnis.payload.context_revision, "r2");
});

test("eine fremde Revision trifft weiterhin den sicheren Rueckfall", async () => {
  tutorContextCache.markCanvasDirty();
  tutorContextCache.beginContextPreparation();

  const ergebnis = await tutorContextCache.awaitPreparedCanvasContext(normalizeRevisionId("99"));
  assert.equal(ergebnis.payload.context_status, "stale");
});
