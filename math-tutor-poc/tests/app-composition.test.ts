/**
 * Strukturelle Zusicherungen der Haupt-App — Auftrag 12, §4.C und
 * Pflichtnachweise 10, 11, 12.
 *
 * Diese Suite prueft den Quelltext, nicht die Laufzeit — und das ist Absicht.
 * „Es darf zu keinem Zeitpunkt zwei WebRTC-Sitzungen geben" ist eine Eigenschaft
 * des Baus, nicht eines Klickpfads: ein Browsertest kann zeigen, dass es JETZT
 * eine ist, aber nicht, dass ein zweiter `ConversationProvider` nie eingebaut
 * wird. Genau das faengt eine Strukturpruefung ab, und sie faellt beim naechsten
 * `npm test` auf statt in einer Sitzung mit einer Schuelerin.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path: string) => readFileSync(join(root, path), "utf8");
const count = (haystack: string, needle: string) => haystack.split(needle).length - 1;

/**
 * Nur der Code, ohne Kommentare.
 *
 * Noetig, weil die Dateien dieses Projekts erklaeren, was sie NICHT tun — eine
 * Suche nach `useConversation(` faende sonst den Satz, der begruendet, warum der
 * Aufruf woanders steht.
 */
const code = (path: string) =>
  read(path)
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");

const workspace = code("src/TutorWorkspace.tsx");
const main = code("src/main.tsx");

// --- Nachweis 10: eine App, eine Sitzung ------------------------------------

test("der Einstieg der Haupt-App rendert die Werkstatt, nicht den Canvas allein", () => {
  assert.ok(main.includes("<TutorWorkspace />"));
  assert.ok(!/<App\s*\/>/.test(main), "App haengt nicht mehr direkt am Root");
});

test("genau ein ConversationProvider im Baum der Haupt-App", () => {
  assert.equal(count(workspace, "<ConversationProvider>"), 1);
  assert.equal(count(main, "ConversationProvider"), 0);
  assert.equal(count(code("src/App.tsx"), "ConversationProvider"), 0);
});

test("die Haupt-App benutzt dieselbe Surface und denselben Port wie die Demo", () => {
  assert.ok(workspace.includes("useElevenLabsTutorPort"));
  assert.ok(workspace.includes("<TutorChatSurface"));
  // Keine zweite Chat-Implementierung: die Werkstatt baut keinen eigenen Thread,
  // keinen eigenen Composer und keine eigene Nachrichtenliste.
  for (const verboten of ["TutorChatThread", "TutorChatComposer", "useConversation("]) {
    assert.ok(!workspace.includes(verboten), `${verboten} gehoert nicht in die Werkstatt`);
  }
});

test("der reale Canvas ist der children-Inhalt der Surface", () => {
  const zwischen = workspace.slice(
    workspace.indexOf("<TutorChatSurface"),
    workspace.indexOf("</TutorChatSurface>"),
  );
  assert.ok(zwischen.includes("{canvas}"));
  assert.ok(workspace.includes("const CanvasApp = memo(App)"));
});

// --- Nachweis 11: der Mock bleibt ein eigener, unabhaengiger Weg -------------

test("chat-demo.html bleibt ein eigener Einstieg und ist im Build enthalten", () => {
  assert.ok(read("chat-demo.html").includes("/src/features/tutor-chat/chat-demo.tsx"));
  assert.ok(read("vite.config.ts").includes("'chat-demo': 'chat-demo.html'"));
});

test("der Mock-Transport kennt weder Token noch WebRTC noch Agent", () => {
  const mock = code("src/features/tutor-chat/mockTutorTransport.ts");
  for (const verboten of ["fetch(", "elevenlabs", "ElevenLabs", "convai-token", "startSession"]) {
    assert.ok(!mock.includes(verboten), `${verboten} gehoert nicht in den Mock`);
  }
});

// --- Nachweis 12: der Marker erreicht die Surface nicht ---------------------

test("keine Datei der Chat-Surface kennt den Marker", () => {
  const dateien = [
    "src/features/tutor-chat/TutorChatSurface.tsx",
    "src/features/tutor-chat/TutorChatThread.tsx",
    "src/features/tutor-chat/TutorChatComposer.tsx",
    "src/features/tutor-chat/TutorChatHeader.tsx",
    "src/features/tutor-chat/contract.ts",
    "src/features/tutor-chat/mockTutorTransport.ts",
  ];
  for (const datei of dateien) {
    const inhalt = code(datei);
    assert.ok(!inhalt.includes("CTX:"), `${datei} kennt den alten Marker`);
    assert.ok(!/Revision \d|Revision <|Revision \$\{/.test(inhalt), `${datei} kennt den Marker`);
    assert.ok(!inhalt.includes("refresh_canvas_context"), `${datei} kennt das Tool`);
  }
});

test("die Marker-Fassung wird nirgends in den sichtbaren Verlauf geschrieben", () => {
  const agent = code("src/features/tutor-agent/useTutorAgent.ts");
  /*
   * `buildMarkedMessage` darf genau einmal vorkommen — in `buildWire`, dessen
   * Rueckgabewert direkt ans SDK geht. Jede weitere Verwendung waere der Weg,
   * auf dem der Marker doch in eine Bubble geriete.
   */
  assert.equal(count(agent, "buildMarkedMessage("), 1);
  // Die lokale Bubble traegt `frage` — die getrimmte Originalfrage, nie `wire`.
  assert.ok(/role: "user", text: frage/.test(agent));
  assert.ok(!/text: (wire|drahtfassung)/.test(agent));
  // Die Drahtfassung wird ausschliesslich unter DEV abgelegt.
  assert.ok(/import\.meta\.env\.DEV\) lastWire\.current =/.test(agent));
});

// --- Die Auswahlgrenze bleibt eine ------------------------------------------

test("die Canvas-Pipeline benutzt tutorVisibility statt einer eigenen Auswahl", () => {
  const adapter = code("src/lib/useTutorCanvasContext.ts");
  assert.ok(adapter.includes("tutorKindOf"));
  // Elementarten werden ueber `tutorKindOf` erkannt, nicht ueber `element.type`.
  assert.ok(!/element\.type\s*===/.test(adapter));
  // Und Handschrift wird ueber die bestehende M2a-Buendelung zu Regionen.
  assert.ok(adapter.includes("clusterStrokes"));
  assert.ok(adapter.includes("collectInkStrokes"));
});

test("der Tutorkontext leitet Formeln ausschliesslich aus customData.latex ab", () => {
  const adapter = code("src/lib/useTutorCanvasContext.ts");
  assert.ok(adapter.includes("readMathPayload"));
  assert.ok(adapter.includes("toAgentView"));
  // Kein Bild, kein Raster, keine OCR im Formelpfad.
  for (const verboten of ["rasterize", "dataUrl", "base64", "detectRegions"]) {
    assert.ok(!adapter.includes(verboten), `${verboten} gehoert nicht in den Tutorkontext`);
  }
});
