/**
 * Der Standardbau enthaelt keinen OCR-Code — Auftrag 19, §5.1 und §5.8.
 *
 * Diese Suite prueft den **Importgraphen des Quellbaums**, nicht die Laufzeit.
 * Das ist Absicht und derselbe Gedanke wie in `app-composition.test.ts`: „im
 * Standardbau wird kein OCR-Modul geladen" ist eine Eigenschaft des Baus. Ein
 * Klickpfad im Browser koennte zeigen, dass gerade jetzt keine Anfrage hinausgeht;
 * er kann nicht zeigen, dass nie wieder eine Datei angehaengt wird. Genau das
 * faengt eine Graphpruefung ab — und sie faellt beim naechsten `npm test` auf.
 *
 * Der Graph startet an den echten HTML-Einstiegen und folgt ausschliesslich
 * STATISCHEN Importen. Der dynamische Import hinter dem Flag ist die eine
 * erlaubte Naht; dass es bei genau einer bleibt, prueft dieser Lauf ebenfalls.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, normalize, relative } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path: string) => readFileSync(join(root, path), "utf8");

/**
 * Nur der Code, ohne Kommentare.
 *
 * Pflicht hier: die Dateien dieses Projekts erklaeren ausfuehrlich, was sie NICHT
 * tun. Eine Suche nach `ocr-ink` faende sonst den Satz, der begruendet, warum
 * dieser Import verschwunden ist.
 */
const code = (path: string) =>
  read(path)
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");

/** Die eine erlaubte Naht: sie kennt den Pfad, laedt ihn aber nur hinter dem Flag. */
const BRIDGE = "src/lib/ocrBridge.ts";

/** Der abgekapselte Bereich. Nichts im Standardgraphen darf hier hineinzeigen. */
const PAUSED = "src/features/ocr-paused";

const EXTENSIONS = ["", ".ts", ".tsx", ".css", "/index.ts", "/index.tsx"];

function resolveImport(fromFile: string, specifier: string): string | null {
  if (!specifier.startsWith(".")) return null;
  const base = normalize(join(dirname(fromFile), specifier));
  for (const suffix of EXTENSIONS) {
    const candidate = base + suffix;
    const absolute = join(root, candidate);
    if (existsSync(absolute) && statSync(absolute).isFile()) return candidate;
  }
  return null;
}

/** `from "x"` und `import "x"` — ausdruecklich NICHT `import("x")`. */
function staticSpecifiers(source: string): string[] {
  const found: string[] = [];
  for (const match of source.matchAll(/\bfrom\s*["']([^"']+)["']/g)) found.push(match[1]);
  for (const match of source.matchAll(/\bimport\s+["']([^"']+)["']/g)) found.push(match[1]);
  return found;
}

function dynamicSpecifiers(source: string): string[] {
  return [...source.matchAll(/\bimport\s*\(\s*["']([^"']+)["']/g)].map((match) => match[1]);
}

/** Die Einstiege, wie der Browser sie sieht: aus den HTML-Dateien gelesen. */
function htmlEntries(): string[] {
  const entries: string[] = [];
  for (const file of readdirSync(root)) {
    if (!file.endsWith(".html")) continue;
    for (const match of read(file).matchAll(/src="\/([^"]+)"/g)) {
      const candidate = match[1];
      if (existsSync(join(root, candidate))) entries.push(candidate);
    }
  }
  return entries;
}

/** Alle Dateien, die der Standardbau ueber statische Importe erreicht. */
function staticGraph(): { files: Set<string>; dynamic: Map<string, string[]> } {
  const files = new Set<string>();
  const dynamic = new Map<string, string[]>();
  const queue = htmlEntries();

  while (queue.length > 0) {
    const file = queue.shift()!;
    if (files.has(file)) continue;
    files.add(file);
    if (file.endsWith(".css")) continue;

    const source = code(file);
    for (const specifier of staticSpecifiers(source)) {
      const resolved = resolveImport(file, specifier);
      if (resolved && !files.has(resolved)) queue.push(resolved);
    }
    const lazy = dynamicSpecifiers(source)
      .map((specifier) => resolveImport(file, specifier))
      .filter((value): value is string => value !== null);
    if (lazy.length > 0) dynamic.set(file, lazy);
  }
  return { files, dynamic };
}

const graph = staticGraph();

// --- §5.1: kein OCR-Modul im Standardgraphen ---------------------------------

test("die HTML-Einstiege sind gefunden — sonst prueft der Graph nichts", () => {
  const entries = htmlEntries();
  assert.ok(entries.includes("src/main.tsx"), `Einstiege: ${entries.join(", ")}`);
  assert.ok(graph.files.size > 20, `nur ${graph.files.size} Dateien im Graphen`);
});

test("kein statisch erreichbarer Pfad fuehrt in den pausierten Bereich", () => {
  const treffer = [...graph.files].filter((file) => file.startsWith(PAUSED));
  assert.deepEqual(treffer, [], `pausierte Dateien im Standardbau: ${treffer.join(", ")}`);
});

test("keine Datei des Standardbaus heisst nach OCR — ausser der Naht selbst", () => {
  const treffer = [...graph.files].filter((file) => /ocr/i.test(file) && file !== BRIDGE);
  assert.deepEqual(treffer, [], `OCR-Dateien im Standardbau: ${treffer.join(", ")}`);
});

test("keine Datei des Standardbaus importiert ein OCR-Modul", () => {
  for (const file of graph.files) {
    if (file === BRIDGE || file.endsWith(".css") || file.endsWith(".html")) continue;
    for (const specifier of staticSpecifiers(code(file))) {
      // Die Naht darf importiert werden — sie ist selbst frei von OCR-Code.
      if (resolveImport(file, specifier) === BRIDGE) continue;
      assert.ok(
        !/ocr/i.test(specifier),
        `${file} importiert ${specifier} — OCR gehoert nicht in den Standardbau`,
      );
    }
  }
});

// --- §5.1: kein OCR-Netzaufruf, keine Rasterung ------------------------------

/*
 * **`exportToCanvas` steht mit Auftrag 32b wieder auf der Liste.**
 *
 * Es stand bis Auftrag 19 hier, fiel mit Auftrag 23 heraus (weil
 * `features/oracle/canvas-capture.ts` damit das Blatt fuer Modul A rasterte) und
 * kommt jetzt zurueck: Der Eingang ist seit Redesign §4 eine **Datei**, die
 * Rasterung ist ersatzlos fort, und damit stimmt auch die Zusage aus
 * `ABSCHLUSSBERICHT-19-client-ocr-isolation.md` §7 wieder — **kein Bild
 * verlaesst den Rechner, weil keines entsteht** (Client-Review §6.4, H-4).
 *
 * Was OCR ausmacht, bleibt ohnehin verboten: der Endpunkt (`/api/ocr`), der
 * Aufruf (`detectRegions`) und die OCR-spezifische Ink-Rasterung
 * (`rasterizeInkRegion`).
 */
test("kein OCR-Endpunkt und keine Rasterung im Standardbau", () => {
  const verboten = ["/api/ocr", "detectRegions", "rasterizeInkRegion", "exportToCanvas"];
  for (const file of graph.files) {
    if (file.endsWith(".html")) continue;
    const source = code(file);
    for (const wort of verboten) {
      assert.ok(!source.includes(wort), `${file} enthaelt ${wort}`);
    }
  }
});

test("im Standardbau entsteht ueberhaupt kein Bild — die Zusage aus Bericht 19 gilt wieder", () => {
  const rasternde = [...graph.files].filter(
    (file) => !file.endsWith(".html") && !file.endsWith(".css") && code(file).includes("exportToCanvas"),
  );
  assert.deepEqual(rasternde, [], `unerwartete Rasterstellen: ${rasternde.join(", ")}`);
  // Und der Weg, ueber den es bis Auftrag 23 entstand, existiert nicht mehr.
  assert.ok(!existsSync(join(root, "src/features/oracle/canvas-capture.ts")));
});

test("die Stylesheets des Standardbaus tragen keine OCR-Regeln", () => {
  for (const file of graph.files) {
    if (!file.endsWith(".css")) continue;
    assert.ok(!/\.ocr-/.test(read(file)), `${file} enthaelt OCR-Klassen`);
  }
});

// --- §4.1: das Flag, und seine Vorgabe -------------------------------------

test("das Flag heisst VITE_OCR_ENABLED und ist ohne Zutun aus", () => {
  const flags = code("src/lib/featureFlags.ts");
  // Woertlich, damit Vite den Wert beim Bauen ersetzen und den Zweig entfernen kann.
  assert.ok(flags.includes('import.meta.env.VITE_OCR_ENABLED === "1"'));
  // Kein Vorgabewert, der das Flag von selbst einschaltet.
  assert.ok(!/VITE_OCR_ENABLED\s*(\|\||\?\?)/.test(flags));
});

test("die Naht prueft dasselbe Flag wie featureFlags — woertlich, aus gemessenem Grund", () => {
  /*
   * Die Bedingung im dynamischen Import steht woertlich da und nicht als
   * importierte Konstante. Der Grund ist gemessen: ueber Modulgrenzen hinweg
   * bleibt der Zweig zwar leer, aber `OcrLayer-*.js` und `OcrLayer-*.css` liegen
   * trotzdem im `dist`. Genau deshalb muessen beide Schreibweisen denselben
   * Namen tragen — sonst schaltete die eine etwas anderes als die andere.
   */
  const name = "VITE_OCR_ENABLED";
  assert.ok(code("src/lib/featureFlags.ts").includes(`import.meta.env.${name} === "1"`));
  assert.ok(code(BRIDGE).includes(`import.meta.env.${name} === "1"`));
  // Und kein zweiter Flagname schleicht sich ein.
  const namen = new Set(
    [...code(BRIDGE).matchAll(/import\.meta\.env\.(\w+)/g)].map((match) => match[1]),
  );
  assert.deepEqual([...namen], [name]);
});

test("die Buildpruefung ist als Skript verankert, nicht nur als Zusage", () => {
  const scripts = JSON.parse(read("package.json")).scripts as Record<string, string>;
  assert.ok(scripts["verify:ocr-free"], "npm run verify:ocr-free fehlt");
  const skript = read("scripts/verify-ocr-free-build.mjs");
  // Beide Richtungen: ohne Flag nichts, MIT Flag etwas — sonst prueft sie nichts.
  assert.ok(skript.includes("bauen(false)"));
  assert.ok(skript.includes("bauen(true)"));
});

test("keine .env-Datei und kein Standardskript setzt das Flag", () => {
  for (const file of readdirSync(root)) {
    if (!file.startsWith(".env")) continue;
    assert.ok(!read(file).includes("VITE_OCR_ENABLED"), `${file} setzt das Flag`);
  }
  const scripts = JSON.parse(read("package.json")).scripts as Record<string, string>;
  for (const name of ["dev", "build", "preview", "test"]) {
    assert.ok(
      !(scripts[name] ?? "").includes("VITE_OCR_ENABLED"),
      `npm run ${name} setzt das Flag`,
    );
  }
});

test("genau eine Naht laedt den pausierten Bereich — dynamisch und hinter dem Flag", () => {
  const lader = [...graph.dynamic]
    .filter(([, ziele]) => ziele.some((ziel) => ziel.startsWith(PAUSED)))
    .map(([datei]) => datei);
  assert.deepEqual(lader, [BRIDGE], `pausierte Ladestellen: ${lader.join(", ") || "keine"}`);

  const bridge = code(BRIDGE);
  /*
   * Der dynamische Import steht INNERHALB des Flag-Zweigs; sonst faellt er beim
   * Bauen nicht weg. Gemessen an Vite 8: mit gesetztem Flag entsteht ein eigener
   * Chunk, ohne Flag entsteht keiner.
   */
  const pruefung = bridge.indexOf('if (import.meta.env.VITE_OCR_ENABLED === "1"');
  const laden = bridge.indexOf("import(");
  assert.ok(pruefung >= 0, "die Naht prueft das Flag nicht woertlich vor dem Laden");
  assert.ok(laden > pruefung, "der dynamische Import steht vor der Flagpruefung");
  assert.equal(dynamicSpecifiers(bridge).length, 1, "mehr als ein dynamischer Import in der Naht");
});

test("die Naht selbst zieht statisch nichts aus dem pausierten Bereich herein", () => {
  for (const specifier of staticSpecifiers(code(BRIDGE))) {
    assert.ok(!/ocr-paused/.test(specifier), `die Naht importiert ${specifier} statisch`);
  }
});

// --- §4.4: der pausierte Bereich ist vollstaendig und beschrieben -------------

test("der pausierte Bereich enthaelt den alten Pfad vollstaendig", () => {
  for (const datei of [
    "ocr-client.ts",
    "ocr-contract.ts",
    "ocr-ink.ts",
    "ocr-raster.ts",
    "useOcr.ts",
    "OcrOverlay.tsx",
    "OcrPanel.tsx",
    "OcrLayer.tsx",
    "PAUSIERT.md",
  ]) {
    assert.ok(existsSync(join(root, PAUSED, datei)), `${datei} fehlt im pausierten Bereich`);
  }
});

test("PAUSIERT.md nennt Zustand, Flag, Rueckweg und den noetigen Dienst", () => {
  const text = read(`${PAUSED}/PAUSIERT.md`);
  for (const pflicht of ["VITE_OCR_ENABLED", "ocr:service", "PAUSIERT", "Rückweg"]) {
    assert.ok(text.includes(pflicht), `PAUSIERT.md sagt nichts zu „${pflicht}"`);
  }
});

// --- Die Grenzen, die dabei nicht verrutschen duerfen (§3) -------------------

test("tutorVisibility bleibt die Auswahlgrenze und kennt kein OCR mehr", () => {
  const quelle = code("src/lib/tutorVisibility.ts");
  assert.ok(quelle.includes("export function tutorKindOf"));
  assert.ok(quelle.includes('if (element.type === "freedraw") return "handwriting"'));
  assert.ok(quelle.includes('if (element.type === "text") return "text"'));
  for (const specifier of staticSpecifiers(quelle)) {
    assert.ok(!/ocr/i.test(specifier), `tutorVisibility importiert ${specifier}`);
  }
});

test("der Tutorkontext liest Handschrift ohne jede OCR-Abhaengigkeit", () => {
  const adapter = code("src/lib/useTutorCanvasContext.ts");
  // Die Buendelung bleibt dieselbe — sie ist Geometrie, nicht Erkennung.
  assert.ok(adapter.includes("clusterStrokes"));
  assert.ok(adapter.includes("collectInkStrokes"));
  // Und ohne Lesung gilt der ehrliche Vorgabewert.
  assert.ok(adapter.includes("unreadInk"));
  for (const specifier of staticSpecifiers(adapter)) {
    assert.ok(!/ocr/i.test(specifier), `der Adapter importiert ${specifier}`);
  }
});

test("die Haupt-App kennt weder OCR-Ebene noch OCR-Bedienung", () => {
  const app = code("src/App.tsx");
  for (const verboten of [
    "useOcr(",
    "OcrOverlay",
    "OcrControls",
    "OcrInspector",
    "annotation",
    "prospect",
  ]) {
    assert.ok(!app.includes(verboten), `${verboten} steht noch in App.tsx`);
  }
  // Was bleibt, ist die Naht — und sie fuehrt ueber `lib/`, nicht in den Bereich.
  for (const specifier of staticSpecifiers(app)) {
    assert.ok(!/ocr-paused/.test(specifier), `App.tsx importiert ${specifier}`);
  }
});

test("der Dev-Proxy oeffnet den OCR-Endpunkt nur mit gesetztem Flag", () => {
  const config = code("vite.config.ts");
  const proxy = config.slice(config.indexOf("proxy"));
  assert.ok(/OCR_ENABLED|VITE_OCR_ENABLED/.test(config), "das Flag kommt in der Config nicht vor");
  assert.ok(
    /OCR_ENABLED\s*\?|OCR_ENABLED\s*&&/.test(config.slice(0, config.indexOf("proxy") + proxy.length)),
    "der Proxy haengt nicht am Flag",
  );
});

// --- §5.6: der alte Marker ist nirgends mehr ---------------------------------

test("kein Modul des Standardbaus schreibt den alten `ctx`-Marker", () => {
  for (const file of graph.files) {
    if (file.endsWith(".html") || file.endsWith(".css")) continue;
    const source = code(file);
    assert.ok(!source.includes("[[CTX"), `${file} baut den alten Marker`);
    assert.ok(!/CTX:/.test(source), `${file} baut den alten Marker`);
  }
});

test("die verschobenen Dateien sind aus dem alten Ort verschwunden", () => {
  for (const alt of [
    "src/lib/ocr-client.ts",
    "src/lib/ocr-contract.ts",
    "src/lib/ocr-ink.ts",
    "src/lib/ocr-raster.ts",
    "src/lib/useOcr.ts",
    "src/components/OcrOverlay.tsx",
    "src/components/OcrPanel.tsx",
  ]) {
    assert.ok(!existsSync(join(root, alt)), `${alt} liegt noch am alten Ort`);
  }
  // Und nichts davon ist verloren gegangen.
  const pausiert = readdirSync(join(root, PAUSED));
  assert.ok(pausiert.length >= 10, `pausierter Bereich hat nur ${pausiert.length} Dateien`);
});

test("der pausierte Bereich liegt vollstaendig unterhalb eines Ordners", () => {
  // Damit „was ist pausiert?" eine Ordnerfrage bleibt und keine Suche.
  const streuner = [...graph.files].filter(
    (file) => /ocr/i.test(relative("src", file)) && file !== BRIDGE,
  );
  assert.deepEqual(streuner, []);
});
