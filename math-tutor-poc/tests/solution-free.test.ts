/**
 * Die Loesung erreicht den Client nie — Auftrag 23, §3.1, §3.2 und §5, Kriterien
 * 3, 4, 5, 8, 9.
 *
 * Der Gegenstand ist eine **Abwesenheit**, und die laesst sich nicht zusagen,
 * sondern nur nachweisen. Deshalb dreierlei, aus drei verschiedenen Richtungen:
 *
 *   1. der Importgraph des Quellbaums — kein Modul des Standardbaus nennt ein
 *      Loesungsfeld oder einen Agent-Realm-Endpunkt;
 *   2. die tatsaechlich zusammengestellten Dynamic Variables — ueber die
 *      serialisierte Fassung geprueft, nicht ueber Feldnamen;
 *   3. die Verankerung der Buildpruefung samt ihrer Gegenprobe.
 *
 * `scripts/verify-solution-free.mjs` geht den vierten Weg und schaut in das
 * fertige `dist`. Diese Suite hier ist die schnelle, taegliche Absicherung; das
 * Skript faengt ab, was ein Quelltextblick nicht sehen kann.
 *
 * **Der Grund steht in `REDESIGN-2026-08-28-ORACLE-PIPELINE.md` §2:**
 * Conversation-Initiation-Webhooks laufen fuer WebRTC-/SDK-Sitzungen nicht, also
 * kommt jede Session-Start-Dynamic-Variable aus dem Browser. Eine geheime
 * Session-Start-Variable kann es deshalb nicht geben — die Lösung erreicht den
 * Agenten ausschliesslich server-zu-server ueber das Webhook-Tool `get_solution`.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import { createTurnPipeline } from "../src/features/tutor-agent/turnPipeline.ts";
import { tutorContextCache } from "../src/lib/tutor-context-cache.ts";
import { STRINGS } from "../src/lib/i18n.ts";
import {
  MAX_HISTORISCH,
  SPUREN,
  camel,
  liesVertrag,
  pruefeSpuren,
  spurenbefund,
} from "../scripts/spuren.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path: string) => readFileSync(join(root, path), "utf8");

/**
 * Nur der Code, ohne Kommentare — dieselbe Notwendigkeit wie in
 * `ocr-isolation.test.ts`: die Dateien dieses Projekts erklaeren ausfuehrlich,
 * was sie NICHT tun. Eine Suche nach `solution_markdown` faende sonst genau die
 * Absaetze, die begruenden, warum es das Feld nicht mehr gibt.
 */
const code = (path: string) =>
  read(path)
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");

const EXTENSIONS = ["", ".ts", ".tsx", ".css", "/index.ts", "/index.tsx"];

function resolveImport(fromFile: string, specifier: string): string | null {
  if (!specifier.startsWith(".")) return null;
  const base = normalize(join(dirname(fromFile), specifier));
  for (const suffix of EXTENSIONS) {
    const candidate = base + suffix;
    if (existsSync(join(root, candidate)) && statSync(join(root, candidate)).isFile()) {
      return candidate;
    }
  }
  return null;
}

function staticSpecifiers(source: string): string[] {
  const found: string[] = [];
  for (const match of source.matchAll(/\bfrom\s*["']([^"']+)["']/g)) found.push(match[1]);
  for (const match of source.matchAll(/\bimport\s+["']([^"']+)["']/g)) found.push(match[1]);
  return found;
}

function dynamicSpecifiers(source: string): string[] {
  return [...source.matchAll(/\bimport\s*\(\s*["']([^"']+)["']/g)].map((match) => match[1]);
}

function htmlEntries(): string[] {
  const entries: string[] = [];
  for (const file of readdirSync(root)) {
    if (!file.endsWith(".html")) continue;
    for (const match of read(file).matchAll(/src="\/([^"]+)"/g)) {
      if (existsSync(join(root, match[1]))) entries.push(match[1]);
    }
  }
  return entries;
}

/**
 * Alle Dateien, die der Standardbau erreicht — **statisch und dynamisch**.
 *
 * Anders als in `ocr-isolation.test.ts` zaehlen hier auch die dynamischen
 * Importe. Dort geht es um einen Zweig, der beim Bauen wegfallen soll; hier geht
 * es um Code, der den Browser erreicht. Ein `import()` erreicht ihn.
 */
function graph(einstiege: string[] = htmlEntries()): Set<string> {
  const files = new Set<string>();
  const queue = [...einstiege];
  while (queue.length > 0) {
    const file = queue.shift()!;
    if (files.has(file)) continue;
    files.add(file);
    if (file.endsWith(".css")) continue;
    const source = code(file);
    for (const specifier of [...staticSpecifiers(source), ...dynamicSpecifiers(source)]) {
      const resolved = resolveImport(file, specifier);
      if (resolved && !files.has(resolved)) queue.push(resolved);
    }
  }
  return files;
}

const dateien = graph();

/**
 * Nur die Haupt-App.
 *
 * `agent-demo.html` und `chat-demo.html` sind eigene Vite-Einstiege und stehen
 * nie im selben Dokument; jeder bringt seinen eigenen Provider mit. „Genau
 * einer" ist eine Aussage je Dokument, nicht je Repository — so haelt es auch
 * `app-composition.test.ts`.
 */
const hauptApp = graph(["src/main.tsx"]);

/**
 * **Die Spurenliste steht in `scripts/spuren.ts`** — dieselbe, die
 * `scripts/verify-solution-free.mjs` im gebauten `dist` sucht.
 *
 * Bis Auftrag 32c stand sie hier UND wortgleich dort. Der Client-Review 32b hat
 * gezeigt, was daraus wird: Beide Kopien suchten `solution_markdown`, waehrend
 * das Feld seit dem Redesign vom 2026-09-03 `solution_md` heisst. Der Review
 * baute Loesungsinhalt unter dem heutigen Namen ins Bundle — beide Haelften
 * blieben gruen (B-1).
 *
 * Warum die Liste dort und nicht hier liegt: Ein `.mjs`-Skript kann ein
 * `.ts`-Modul lesen, umgekehrt zoege ein Test eine Datei ohne Typen herein.
 * (`scripts/symbol-katalog.ts` war bis Auftrag 49b dieselbe Bauform; es ist mit
 * dem eingebauten Katalog entfallen.) Und `scripts/` steht in
 * keinem der beiden Suchbaeume — weder im Importgraphen unten noch in
 * `QUELLBAEUME` des Skripts —, die Liste kann sich also nicht selbst als Fund
 * melden.
 */

/**
 * Die Module des Oracle-Pfads — an **einer** Stelle gesammelt, mit Untergrenze.
 *
 * **Auflage C-2 des Client-Reviews (§5.2).** Vorher schleiften zwei Tests je
 * selbst ueber `readdirSync(…)` ohne Mindestzahl. Waere `src/features/oracle/`
 * leer, waeren beide gruen, ohne etwas geprueft zu haben — und genau dieses
 * Verzeichnis baut Auftrag 32b um. Diese Fehlerklasse ist im Projekt fuenfmal
 * aufgetreten; der Host hat sie seit Auftrag 22a mit genau dieser Bauform
 * geschlossen: eine Sammelfunktion, die ihre eigene Untergrenze traegt.
 *
 * Nach dem Umbau liegen dort sechs Module. Die Untergrenze steht auf fuenf:
 * Vertrag, Client, Ablauf, Hook und Leiste sind baulich noetig — `fehlertext.ts`
 * liesse sich denken, die anderen fuenf nicht. Unter fuenf ist etwas kaputt
 * statt umgebaut.
 */
const ORACLE_VERZEICHNIS = "src/features/oracle";
const ORACLE_MINDESTZAHL = 5;

function oracleModule(): string[] {
  const module = readdirSync(join(root, ORACLE_VERZEICHNIS)).filter(
    (datei) => datei.endsWith(".ts") || datei.endsWith(".tsx"),
  );
  assert.ok(
    module.length >= ORACLE_MINDESTZAHL,
    `nur ${module.length} Module in ${ORACLE_VERZEICHNIS} (mindestens ${ORACLE_MINDESTZAHL} ` +
      `erwartet) — eine Zusicherung ueber der leeren Menge besteht immer.`,
  );
  return module;
}

// --- §3.2, Kriterium 3 und 5: der Quellbaum ----------------------------------

test("die Einstiege sind gefunden — sonst prueft der Graph nichts", () => {
  assert.ok(htmlEntries().includes("src/main.tsx"), htmlEntries().join(", "));
  assert.ok(dateien.size > 20, `nur ${dateien.size} Dateien im Graphen`);
});

test("kein Modul des Standardbaus nennt ein Loesungsfeld oder den Agent-Realm", () => {
  const funde: string[] = [];
  for (const file of dateien) {
    if (file.endsWith(".html")) continue;
    const source = code(file);
    for (const spur of SPUREN) {
      if (spur.muster.test(source)) funde.push(`${file}: ${spur.name}`);
    }
  }
  assert.deepEqual(funde, [], funde.join("\n"));
});

/**
 * **Order 37a, D-2 — the set comes from the build, not from a prefix.**
 *
 * Until 37a "the client realm knows exactly three endpoints" collected only
 * literals starting with `/api/`, and only in `contract.ts`. REVIEW-37 added
 * `SHEET_ARCHIVE_PATH = "/sheet-archive"` there and called it by `fetch` from
 * `exerciseList.ts`: 284/284 green. Extending the prefix would be the next
 * filter (`37a-auflagen-aus-dem-review-37.md` §3). Instead, two closed sets over
 * **every file the standard build reaches** (the graph above, all three entries):
 *
 *   * every absolute path literal, as (file, literal), each with its reason;
 *   * every file that makes a network call, each with its reason.
 *
 * A path nobody thought of — in any file, with any prefix — is outside both
 * sets and turns them red.
 *
 * Named limits: a path assembled from pieces (`"/" + "sheet-archive"`) is no
 * literal, and network calls made inside a library (the ElevenLabs SDK's
 * WebRTC) are not in this graph, which follows only the project's own imports.
 */
const ABSOLUTE_PATH_LITERALS: Readonly<Record<string, string>> = {
  "src/features/oracle/contract.ts /api/exercises":
    "Host client realm: POST upload, and with the id appended the exercise view.",
  "src/features/oracle/contract.ts /api/exercise-list":
    "Host client realm: the exercise list (order 37).",
  /*
   * Order 55: the client flow. Five paths of the host, each held against the
   * host's own constant in `tests/client-flow-contract.test.ts`; the local token
   * service's address (port 5373) is gone with the service.
   */
  "src/features/oracle/contract.ts /health/ready":
    "Host readiness for Connect to TIHS (order 55); only the status code is read.",
  "src/features/oracle/contract.ts /api/instance":
    "Host client realm: the instance name shown after Connect to TIHS (orders 43, 55).",
  "src/features/oracle/contract.ts /api/exercises/markdown":
    "Host client realm: a sheet from Markdown, no vision run (orders 54, 55).",
  "src/features/oracle/contract.ts /api/tutor/token":
    "Host client realm: the conversation token, replacing the local token service (order 55).",
  /*
   * Order 49b: the catalog route of order 49. Master data and two settings of
   * the host — the closed field set is held in
   * `tests/symbol-catalog-contract.test.ts`, the path against the host's
   * constant in `tests/client-flow-contract.test.ts`.
   */
  "src/features/oracle/contract.ts /api/symbol-catalog":
    "Host client realm: the symbol catalog loaded by Connect to TIHS (orders 49, 49b).",
  /*
   * Order 56: the read-aloud route of order 54. The text of one tutor reply goes
   * out, audio comes back; nothing about a sheet or a solution in either
   * direction. The token route's `?mode=` is a query, not a path literal.
   */
  "src/features/oracle/contract.ts /api/tutor/tts":
    "Host client realm: one tutor reply as audio, on the learner's click (orders 54, 56).",
  "src/lib/mathlive-setup.ts /mathlive-fonts":
    "Static font files of this app (public/mathlive-fonts); no endpoint.",
  "src/features/ocr-paused/ocr-contract.ts /api/ocr/detect":
    "The paused OCR service, only behind VITE_OCR_ENABLED (verify:ocr-free).",
};

/**
 * The files that may make a network call — with the reason each may.
 *
 * Order 55 took one away: `useTutorAgent.ts` fetched the token from the local
 * token service itself. The token now comes from the host, through the one
 * host client, so every call of the standard build to a server of ours goes
 * through `oracle-client.ts`. The set is smaller, and still an equality.
 */
const NETWORK_CALL_SITES: Readonly<Record<string, string>> = {
  "src/features/oracle/oracle-client.ts":
    "The Host client realm: exactly the ten calls held below — access per mode, read-aloud and the opaque probe included.",
  "src/features/ocr-paused/ocr-client.ts": "The paused OCR service, behind VITE_OCR_ENABLED.",
};

/** What counts as a network call in the project's own code. */
const NETWORK_PRIMITIVE =
  /\bfetch\s*\(|\bfetchImpl\s*\(|XMLHttpRequest|sendBeacon|\bEventSource\b|\bWebSocket\b|\baxios\b/;

/** Absolute path literals: a quote, optionally a scheme and host, then `/` and more. */
const ABSOLUTE_PATH_LITERAL = /["'`]((?:https?:\/\/[^"'`\s]*)?\/[^"'`\s/][^"'`\s]*)/g;

/** The build's own sources, comments removed — the input of both closed sets. */
function buildSources(): Map<string, string> {
  return new Map(
    [...dateien].filter((file) => !file.endsWith(".css")).map((file) => [file, code(file)]),
  );
}

function pathLiteralsIn(sources: ReadonlyMap<string, string>): string[] {
  const found = new Set<string>();
  for (const [file, source] of sources) {
    for (const hit of source.matchAll(ABSOLUTE_PATH_LITERAL)) found.add(`${file} ${hit[1]}`);
  }
  return [...found].sort();
}

function networkCallSitesIn(sources: ReadonlyMap<string, string>): string[] {
  return [...sources]
    .filter(([, source]) => NETWORK_PRIMITIVE.test(source))
    .map(([file]) => file)
    .sort();
}

test("every absolute path the standard build names is classified — file and literal", () => {
  const sources = buildSources();
  assert.ok(sources.size > 20, `only ${sources.size} files in the build graph`);
  assert.ok(Object.keys(ABSOLUTE_PATH_LITERALS).length >= 5);
  assert.ok(Object.values(ABSOLUTE_PATH_LITERALS).every((reason) => reason.length >= 20));

  assert.deepEqual(pathLiteralsIn(sources), Object.keys(ABSOLUTE_PATH_LITERALS).sort());
});

test("only the classified files make network calls", () => {
  const sources = buildSources();
  // Two since order 55 (see NETWORK_CALL_SITES): the floor is the set, not a wish.
  assert.ok(Object.keys(NETWORK_CALL_SITES).length >= 2);

  assert.deepEqual(networkCallSitesIn(sources), Object.keys(NETWORK_CALL_SITES).sort());
});

test("counter-probe, standing: a path nobody thought of turns both sets red", () => {
  /*
   * REVIEW-37 D-2, on a copy of the sources — the real tree is not touched: a
   * constant outside `/api/` in the contract, and a `fetch` from the list.
   */
  const sources = buildSources();
  const probe = new Map(sources);
  probe.set(
    "src/features/oracle/contract.ts",
    `${sources.get("src/features/oracle/contract.ts")}\nexport const SHEET_ARCHIVE_PATH = "/sheet-archive";\n`,
  );
  probe.set(
    "src/features/oracle/exerciseList.ts",
    `${sources.get("src/features/oracle/exerciseList.ts")}\nvoid fetch("/v2/archive-nobody-thought-of");\n`,
  );

  const literals = pathLiteralsIn(probe);
  assert.ok(literals.includes("src/features/oracle/contract.ts /sheet-archive"), literals.join("\n"));
  assert.ok(
    literals.includes("src/features/oracle/exerciseList.ts /v2/archive-nobody-thought-of"),
    literals.join("\n"),
  );
  assert.notDeepEqual(literals, Object.keys(ABSOLUTE_PATH_LITERALS).sort());
  assert.ok(networkCallSitesIn(probe).includes("src/features/oracle/exerciseList.ts"));
  assert.notDeepEqual(networkCallSitesIn(probe), Object.keys(NETWORK_CALL_SITES).sort());
});

test("der Client-Realm kennt genau diese Endpunkte", () => {
  const vertrag = code("src/features/oracle/contract.ts");
  /*
   * Since order 37a every absolute path literal of the contract, not only those
   * under `/api/` (REVIEW-37 D-2).
   */
  const pfade = [...vertrag.matchAll(ABSOLUTE_PATH_LITERAL)].map((treffer) => treffer[1]);
  /*
   * Zwei Pfadliterale: Die Nachschlage-Route baut auf dem ersten auf
   * (`${UPLOAD_EXERCISE_PATH}/${id}`) und kann deshalb nicht auseinanderlaufen.
   * Die drei alten Client-Pfade sind mit Auftrag 32b fort — `/api/oracle/exercise`
   * mit Auftrag 28, die beiden anderen mit Auftrag 29.
   *
   * **Das zweite Literal ist die Aufgabenliste aus Auftrag 37** — dieser Test
   * wurde beim Einbau rot, und das war sein Zweck: Eine neue Client-Route
   * braucht eine Entscheidung. Sie ist getroffen (§2 des Auftrags, am Host
   * `EXERCISE_LIST_PATH`), und `tests/oracle-reentry.test.ts` haelt den Pfad
   * gegen die Hostdatei.
   */
  /*
   * **Order 55 enters five more**, each a decision of that order and held
   * against the host's constant in `tests/client-flow-contract.test.ts`:
   * readiness and the instance name for Connect to TIHS, the Markdown entry,
   * `prepare` (never read) and the token. None of them is an agent route —
   * the checks below and `scripts/spuren.ts` still see to that. `prepare` went
   * again with the cut of modules B and C.
   */
  /*
   * **Order 49b enters one more**: the catalog route of order 49, loaded by
   * Connect to TIHS. It is a client-realm route like the others — its answer
   * carries master data and nothing about a sheet or a solution.
   *
   * **Order 56 enters the last one**: the read-aloud route of order 54. The
   * token route's second answer (`?mode=text`, order 54c) is a query on the
   * same path and no new literal.
   */
  assert.deepEqual(pfade.sort(), [
    "/api/exercise-list",
    "/api/exercises",
    "/api/exercises/markdown",
    "/api/instance",
    "/api/symbol-catalog",
    "/api/tutor/token",
    "/api/tutor/tts",
    "/health/ready",
  ]);
  assert.ok(vertrag.includes("`${UPLOAD_EXERCISE_PATH}/${encodeURIComponent(exerciseId)}`"));
  for (const alt of ["/api/oracle/exercise", "/api/oracle/session", "/api/oracle/solution"]) {
    assert.ok(!vertrag.includes(alt), `der alte Pfad ${alt} steht wieder im Vertrag`);
  }
});

test("der Oracle-Client hat genau diese Aufrufe, und keiner geht in den Agent-Realm", () => {
  const quelle = code("src/features/oracle/oracle-client.ts");
  const methoden = [...quelle.matchAll(/^\s{4}async (\w+)\(/gm)].map((treffer) => treffer[1]);
  // Seit Auftrag 37 `listExercises` — die Aufgabenliste, kostenlos und ohne Loesungsbezug.
  // Since order 55 five more: readiness, instance, Markdown, prepare (unread), token —
  // and since the cut of modules B and C one fewer: prepare went with module B.
  // Since order 49b one more: the symbol catalog, loaded by Connect to TIHS.
  // Since order 56: the token call takes the mode (`fetchTutorAccess`, orders 54c),
  // read-aloud (`synthesizeSpeech`, order 54 §4) and the opaque probe that tells
  // a blocked host from a missing one (`probeHostResponds`, addendum of 2026-10-04).
  assert.deepEqual(methoden.sort(), [
    "checkReady",
    "createMarkdownExercise",
    "fetchExercise",
    "fetchInstance",
    "fetchSymbolCatalog",
    "fetchTutorAccess",
    "listExercises",
    "probeHostResponds",
    "synthesizeSpeech",
    "uploadExercise",
  ]);
  // And one call on the wire per method, no eleventh hidden in a helper (37a, D-2).
  assert.equal([...quelle.matchAll(/\bfetchImpl\(/g)].length, 10);
  for (const spur of SPUREN) {
    assert.ok(!spur.muster.test(quelle), `oracle-client.ts nennt ${spur.name}`);
  }
});

// --- Kriterium 4 und 8: die tatsaechlichen Dynamic Variables ------------------

/**
 * Genau die Zusammenstellung aus `useTutorAgent.sessionVariables()`.
 *
 * Sie steht hier ein zweites Mal, weil `useTutorAgent` React braucht und im
 * Node-Testlauf nicht laedt. Damit das keine zwei Wahrheiten werden, prueft der
 * Test darunter die echte Datei Feld fuer Feld gegen diese Liste.
 */
function sessionVariables(): Record<string, string> {
  const view = tutorContextCache.getCurrent();
  return {
    canvas_markdown: view.canvas_markdown,
    subexercise_id: view.subexercise_id,
    subexercise_md: view.subexercise_md,
    context_revision: view.context_revision,
  };
}

test("useTutorAgent stellt genau diese vier Sessionwerte zusammen", () => {
  const quelle = code("src/features/tutor-agent/useTutorAgent.ts");
  const block = quelle.slice(
    quelle.indexOf("const sessionVariables"),
    quelle.indexOf("const turnPipeline"),
  );
  assert.ok(block.length > 0, "sessionVariables nicht gefunden");
  const felder = [...block.matchAll(/^\s{6}(\w+):/gm)].map((treffer) => treffer[1]);
  assert.deepEqual(felder.sort(), [
    "canvas_markdown",
    "context_revision",
    "subexercise_id",
    "subexercise_md",
  ]);
});

/**
 * **Auflage C-1 des Client-Reviews (§5.1) — die Weissliste reicht bis zur Uebergabe.**
 *
 * Der Test darueber liest `sessionVariables()`. Das ist der Ort, an dem die
 * Sessionwerte ENTSTEHEN — nicht der, an dem sie das Haus verlassen. Dazwischen
 * liegen zwei Stationen: `turnPipeline.variablesFor()` (durch
 * `turnPipeline.test.ts` und den serialisierten Koerper unten gedeckt) und
 * dieser Aufruf hier. Der Review hat nachgewiesen, dass ein fuenftes Feld unter
 * unverdaechtigem Namen — `dynamicVariables: { ...variables, musterloesung: … }` —
 * **alle 208 Tests, `verify:solution-free` und `typecheck` besteht**: die
 * Namenssuche findet es nicht, und die Weissliste endete davor.
 *
 * Deshalb steht die Uebergabe hier als **erschoepfende** Zusicherung: nicht
 * „enthaelt nichts Verbotenes", sondern „ist genau dieser Wortlaut". Ein fuenftes
 * Feld, ein Spread, ein umbenannter Wert — jedes macht sie rot, unabhaengig
 * davon, wie das Feld heisst. Das ist der Punkt: **die Technik faengt, was eine
 * Namensliste nicht faengt.**
 *
 * Aendert sich die Uebergabe absichtlich (der Redesign benennt die Variablen um),
 * gehoert der neue Wortlaut hierher — bewusst, in einem Zug mit der Aenderung.
 *
 * **Order 55 changed it, on purpose, in one go with the change:** the token is
 * a parameter now (it comes from the host, not from `body` of the local token
 * service), and `textOnly: true` makes the session a text session (order 55
 * §6). The variables are still the bare identifier — no fifth field, no spread.
 */
const UEBERGABE_AN_STARTSESSION =
  'access.mode === "voice" ? { conversationToken: access.token, connectionType: "webrtc", textOnly: false, overrides: { agent: { language: tutorLanguage } }, dynamicVariables: variables, } : { signedUrl: access.signedUrl, connectionType: "websocket", textOnly: true, overrides: { agent: { language: tutorLanguage } }, dynamicVariables: variables, },';

/**
 * The argument of a call, by bracket counting: from the opening parenthesis of
 * `prefix` to the one that closes it. Since order 56 the argument is a ternary
 * of two object literals, not one object, so the paren is the frame to count.
 */
function aufrufArgument(quelle: string, prefix: string): string {
  const start = quelle.indexOf(prefix);
  assert.ok(start >= 0, `${prefix} nicht gefunden`);
  const von = start + prefix.length - 1;
  assert.equal(quelle[von], "(", `${prefix} endet nicht auf der oeffnenden Klammer`);
  let tiefe = 0;
  for (let i = von; i < quelle.length; i++) {
    if (quelle[i] === "(") tiefe++;
    else if (quelle[i] === ")") {
      tiefe--;
      if (tiefe === 0) return quelle.slice(von + 1, i);
    }
  }
  assert.fail(`${prefix} ist nicht geschlossen`);
}

/**
 * **Order 56 changed the wording, on purpose, in one go with the change:** two
 * transports under one call. A text session takes the signed URL over a
 * WebSocket with `textOnly: true` (the measurement of 2026-10-02 showed text
 * over the WebRTC token to die after 10 s; addendum of order 56, point 1), a
 * voice session the conversation token over WebRTC. Both carry the same five
 * variables as the bare identifier, and both carry the page's language as the
 * override `agent.language` (addendum, point 7) — and **nothing else of
 * `overrides`**: `agent.prompt` is in the SDK's type and would be a second way
 * to put text in front of the model; the exhaustive wording below is what keeps
 * it out, independent of any name.
 */
test("die Uebergabe an startSession() ist genau dieser Wortlaut — zwei Transporte, fuenf Werte, kein Spread, kein Prompt", () => {
  const quelle = code("src/features/tutor-agent/useTutorAgent.ts");

  // Es gibt genau eine Uebergabestelle. Eine zweite waere eine zweite Weissliste.
  assert.equal(
    quelle.split("startSessionRef.current(").length - 1,
    1,
    "es gibt mehr als eine Uebergabe an startSession()",
  );

  const block = aufrufArgument(quelle, "startSessionRef.current(");
  assert.equal(
    block.replace(/\s+/g, " ").trim(),
    UEBERGABE_AN_STARTSESSION,
    "die Uebergabe an startSession() ist nicht mehr Wort fuer Wort die erwartete",
  );

  /*
   * Und der Weg, auf dem der Review sie ausgehebelt hat, ausdruecklich verboten:
   * `dynamicVariables` ist der blanke Bezeichner, nie ein Objektliteral; und
   * `overrides` traegt nur die Sprache — keinen Prompt, keine erste Nachricht.
   */
  assert.ok(
    !/dynamicVariables\s*:\s*\{/.test(quelle),
    "dynamicVariables wird als Objektliteral zusammengesetzt — dann deckt die Weissliste es nicht",
  );
  assert.ok(
    !/dynamicVariables\s*:\s*[^,\n]*\.\.\./.test(quelle),
    "in dynamicVariables wird gespreizt",
  );
  assert.ok(!/\.\.\./.test(block), "in der Uebergabe wird gespreizt");
  assert.ok(!/prompt|firstMessage|first_message/.test(block), "die Uebergabe traegt einen Prompt");
  // The two transports are told apart by the access's mode; each literal names its own field and no other.
  assert.ok(block.includes("signedUrl: access.signedUrl") && block.includes('connectionType: "websocket"') && block.includes("textOnly: true"));
  assert.ok(block.includes("conversationToken: access.token") && block.includes('connectionType: "webrtc"') && block.includes("textOnly: false"));
});

test("nur useTutorAgent stellt ueberhaupt Dynamic Variables zu — sonst niemand", () => {
  const treffer = [...hauptApp].filter(
    (file) => !file.endsWith(".html") && code(file).includes("dynamicVariables"),
  );
  assert.deepEqual(
    treffer,
    ["src/features/tutor-agent/useTutorAgent.ts"],
    `zweite Uebergabestelle: ${treffer.join(", ")}`,
  );
});

test("die Conversation startet mit vier Werten plus chat_history — ohne Loesung", async () => {
  tutorContextCache.reset();
  tutorContextCache.setSessionExercise({
    subexercise_md: "## Aufgabe\n\n$2x + 6 = 14$",
    subexercise_id: "sub_" + "7c".repeat(16),
  });

  const gesehen: Record<string, string>[] = [];
  let verbunden = false;
  const pipeline = createTurnPipeline({
    isConnected: () => verbunden,
    sessionVariables,
    openConversation: async (variables) => {
      gesehen.push(variables);
      verbunden = true;
    },
    buildWire: (frage) => frage,
    deliver: () => undefined,
  });

  const ergebnis = await pipeline.send({ question: "Wie fange ich an?", history: "" });
  assert.equal(ergebnis.ok, true);

  assert.deepEqual(Object.keys(gesehen[0]).sort(), [
    "canvas_markdown",
    "chat_history",
    "context_revision",
    "subexercise_id",
    "subexercise_md",
  ]);
  assert.equal(gesehen[0].subexercise_id, "sub_" + "7c".repeat(16));

  /*
   * Der eigentliche Nachweis: ueber den serialisierten Koerper, nicht ueber
   * Feldnamen. Ein Loesungstext koennte auch unter einem anderen Namen
   * hineinlaufen — dann faende ihn diese Zeile trotzdem.
   */
  const draht = JSON.stringify(gesehen[0]);
  assert.ok(!draht.includes("solution"), draht);
  assert.ok(!draht.includes("Musterlösung"), draht);
});

test("auch der Rollover-Pfad traegt die Kennung und keine Loesung", async () => {
  tutorContextCache.reset();
  tutorContextCache.setSessionExercise({
    subexercise_md: "## Aufgabe\n\n$3x = 12$",
    subexercise_id: "sub_rollover",
  });

  const gesehen: Record<string, string>[] = [];
  let verbunden = true;
  const pipeline = createTurnPipeline({
    isConnected: () => verbunden,
    sessionVariables,
    openConversation: async (variables) => {
      gesehen.push(variables);
      verbunden = true;
    },
    buildWire: (frage) => frage,
    deliver: () => undefined,
  });

  // Erst verbunden — kein Aufbau. Dann Abriss, und der naechste Send baut neu auf.
  await pipeline.send({ question: "erste Frage", history: "" });
  assert.equal(gesehen.length, 0);

  verbunden = false;
  await pipeline.send({ question: "und jetzt?", history: "USER: erste Frage" });

  assert.equal(gesehen.length, 1);
  assert.equal(gesehen[0].subexercise_id, "sub_rollover");
  assert.equal(gesehen[0].chat_history, "USER: erste Frage");
  assert.ok(!JSON.stringify(gesehen[0]).includes("solution"));
});

// --- Kriterium 9: die Grenze im Kontextcache bleibt, wo sie war ---------------

test("der Refresh besitzt drei Felder, der Sessionstart zwei — und sie mischen nie", async () => {
  tutorContextCache.reset();
  tutorContextCache.setCanvasPipeline(async () => "# Arbeitsflaeche\n\n- $2x = 8$");
  tutorContextCache.setSessionExercise({
    subexercise_md: "## Aufgabe",
    subexercise_id: "sub_grenze",
  });

  tutorContextCache.markCanvasDirty();
  tutorContextCache.beginContextPreparation();
  const { payload } = await tutorContextCache.awaitPreparedCanvasContext();

  assert.deepEqual(Object.keys(payload).sort(), [
    "canvas_markdown",
    "context_revision",
    "context_status",
  ]);
  assert.deepEqual(Object.keys(tutorContextCache.getSession()).sort(), [
    "subexercise_id",
    "subexercise_md",
  ]);
  // Der Refresh hat die Sessionstart-Felder nicht angefasst.
  assert.equal(tutorContextCache.getSession().subexercise_md, "## Aufgabe");
  assert.equal(tutorContextCache.getSession().subexercise_id, "sub_grenze");
});

// --- Kriterium 3: die Buildpruefung ist verankert, samt Gegenprobe ------------

test("die Buildpruefung ist als Skript verankert, nicht nur als Zusage", () => {
  const scripts = JSON.parse(read("package.json")).scripts as Record<string, string>;
  assert.equal(scripts["verify:solution-free"], "node scripts/verify-solution-free.mjs");

  const skript = read("scripts/verify-solution-free.mjs");
  // Beide Baeume: der Quellbaum UND das fertige dist.
  assert.ok(skript.includes("function quellbefund"), "der Quellbaum wird nicht geprueft");
  assert.ok(skript.includes("function distbefund"), "das dist wird nicht geprueft");
  /*
   * Und die Gegenprobe: ohne sie bestuende die Pruefung, weil sie etwas sucht,
   * das es nirgends gibt — dieselbe Lehre wie in Bericht 19 §5.3.
   */
  assert.ok(skript.includes("PROBE_MODUL"), "es gibt keinen Rueckbau");
  assert.ok(
    skript.includes("die Gegenprobe schlug nicht an"),
    "ein gruener Rueckbau bliebe folgenlos",
  );
});

test("der Rueckbau der Gegenprobe liegt nicht im Baum", () => {
  // Sie schreibt und loescht ihn selbst; bleibt er liegen, war ein Lauf unsauber.
  assert.ok(!existsSync(join(root, "src/lib/solution-gegenprobe.tmp.ts")));
  assert.ok(!code("src/main.tsx").includes("solution-gegenprobe"));
});

// --- Auftrag 32c: die Liste, nach der gesucht wird, ist selbst ein Gegenstand -

/**
 * **Ein Waechter, der nichts findet, sieht gruen aus.**
 *
 * Das ist der Befund B-1 des Client-Reviews 32b, und er ist kein Zufall dieser
 * einen Zeile: Jede Namensliste veraltet still. Sie meldet nicht, dass ihr
 * Gegenstand umgezogen ist — sie findet ihn nur nicht mehr, und das sieht
 * genauso aus wie Sauberkeit.
 *
 * Deshalb steht neben der Liste ihre eigene Pruefung:
 *
 * > Ein Suchbegriff, der nirgends im System vorkommt, ist entweder veraltet oder
 * > falsch — und das muss auffallen.
 *
 * Die Erkennungsregel, warum der Beleg aus dem Host kommt, was als „Vertrag"
 * gilt und welche Luecken bleiben: `scripts/spuren.ts`.
 */
test("die Spurenliste beschreibt noch, wonach zu suchen ist", () => {
  const befund = spurenbefund();
  assert.deepEqual(befund.meldungen, [], befund.meldungen.join("\n"));
});

test("the bound of the historical traces is reached exactly — it was not raised", () => {
  /*
   * Since modules B and C were removed four terms stand on `historisch`, and the
   * decision was to reach the bound, not to raise it. The check above only says
   * "at most"; this one says "exactly", so a bound raised without a fifth trace
   * turns red as well.
   */
  const historisch = SPUREN.filter((spur) => spur.art === "historisch");
  assert.ok(historisch.length > 0, "no historical trace at all");
  assert.equal(historisch.length, MAX_HISTORISCH);
});

test("die Vertragslese liest wirklich etwas — sonst belegt sie jeden Geist", () => {
  const lese = liesVertrag();
  /*
   * Die Untergrenze ist der Kern: Faende die Lese nichts, waere JEDER Begriff
   * ein Geist und die Pruefung waere nur noch laut. Faende sie zu viel — etwa
   * weil jemand die Prosa des Hosts mitlaese —, waere KEIN Begriff je ein
   * Geist. `/api/oracle/solution` steht im Host zweimal in Kommentaren, und
   * `solution_markdown` steckt als Teilzeichenkette in
   * `reference_solution_markdown` (ein Prompt-Block in `user_content.py`).
   * Beide muessen abwesend bleiben, sonst waere B-1 erneut verdeckt.
   */
  assert.ok(lese.feldnamen.size >= 15, `nur ${lese.feldnamen.size} Feldnamen gelesen`);
  assert.ok(lese.pfade.size >= 3, `nur ${lese.pfade.size} Pfade gelesen`);
  assert.ok(lese.feldnamen.has("solution_md"), "das heutige Loesungsfeld fehlt in der Lese");
  assert.ok(!lese.feldnamen.has("solution_markdown"), "die Prosa des Hosts wird mitgelesen");
  assert.ok(![...lese.pfade].some((pfad) => pfad.startsWith("/api/oracle/solution")));
  // Und die camelCase-Ableitung ist die Regel des Hosts, keine Annahme von uns.
  assert.ok(lese.camelIstVertrag, "der Host uebersetzt nicht mehr mit to_camel");
  assert.equal(camel("solution_md"), "solutionMd");
  assert.equal(camel("solution_update"), "solutionUpdate");
});

test("ein Geisterbegriff macht die Pruefung rot", () => {
  /*
   * Der Nachweis, dass die Regel fehlschlagen KANN — an einer eigenen Liste,
   * damit er dauerhaft laufen kann, ohne die echte anzufassen.
   */
  const lese = liesVertrag();
  const geist = pruefeSpuren(
    [
      {
        name: "loesung_markdown (gibt es nirgends)",
        muster: /loesung_markdown/,
        beleg: "loesung_markdown",
        gestalt: "feld",
        art: "aktuell",
      },
      ...SPUREN,
    ],
    lese,
  );
  assert.ok(
    geist.meldungen.some((meldung) => meldung.startsWith("GEIST: „loesung_markdown\"")),
    geist.meldungen.join("\n"),
  );

  // Und umgekehrt: ein heutiger Name, als historisch ausgegeben, faellt auch auf.
  const umetikettiert = pruefeSpuren(
    SPUREN.map((spur) =>
      spur.beleg === "solution_md"
        ? { ...spur, art: "historisch" as const, grund: "Auftrag 999 hat es angeblich entfernt." }
        : spur,
    ),
    lese,
  );
  assert.ok(
    umetikettiert.meldungen.some((meldung) => meldung.startsWith("FALSCH EINGEORDNET")),
    umetikettiert.meldungen.join("\n"),
  );

  // Und eine Route des Agent-Realms, die kein Muster trifft, ist eine Luecke.
  const luecke = pruefeSpuren(
    SPUREN.filter((spur) => spur.beleg !== "/get-solution"),
    lese,
  );
  assert.ok(
    luecke.meldungen.some((meldung) => meldung.startsWith("NICHT GEDECKT")),
    luecke.meldungen.join("\n"),
  );
});

/**
 * **Order W1-02 — the oracle sub-agent's way back is a trace.**
 *
 * The host gained two agent routes, `POST /save-solution` and
 * `GET /symbol-classes`, and two field names only the agent realm has. A client
 * that named any of them would be talking to the agent realm. They are traces,
 * read from the host's contract like every other one, and the second direction
 * reports a route the list does not cover — shown below on a copy of the list.
 */
test("the oracle's way back is a trace the client never names — order W1-02", () => {
  const lese = liesVertrag();
  const belege = SPUREN.map((spur) => spur.beleg);
  const neu = [
    "/save-solution",
    "/symbol-classes",
    "sub_conversation_id",
    "subConversationId",
    "symbol_classes_md",
    "symbolClassesMd",
  ];
  for (const name of neu) {
    assert.ok(belege.includes(name), `${name} is not a trace`);
  }
  assert.ok(lese.agentPfade.has("/save-solution"), [...lese.agentPfade].join(", "));
  assert.ok(lese.agentPfade.has("/symbol-classes"), [...lese.agentPfade].join(", "));
  for (const feld of ["sub_conversation_id", "symbol_classes_md"]) {
    assert.ok(lese.agentFeldnamen.has(feld), `${feld} is not read from the agent contracts`);
    // Agent realm only: no client-realm contract declares it.
    assert.ok(!lese.clientFeldnamen.has(feld), `${feld} is a client-realm field`);
  }
  for (const pfad of ["/save-solution", "/symbol-classes"]) {
    const luecke = pruefeSpuren(
      SPUREN.filter((spur) => spur.beleg !== pfad),
      lese,
    );
    assert.ok(
      luecke.meldungen.some((meldung) => meldung.startsWith("NICHT GEDECKT") && meldung.includes(pfad)),
      luecke.meldungen.join("\n"),
    );
  }
});

/**
 * **Order 37a, E-1 — the list also reads the client realm's responses.**
 *
 * REVIEW-37 P7c put `solution_hint` into the exercise list and let the client
 * read `solutionHint`: `verify:solution-free` ended with exit 0, because the
 * second direction read only the agent realm's contracts. The two probes below
 * run on a copy of the real contract reading; the real tree is not touched.
 */
test("the reader covers the fields of the new response — and of every client response", () => {
  const lese = liesVertrag();
  // The exercise list of order 37: its entry fields are read.
  for (const feld of ["exercise_id", "source_file", "created_at", "subexercise_count"]) {
    assert.ok(lese.clientFeldnamen.has(feld), `${feld} is not read from the client contracts`);
  }
  assert.ok(lese.clientFeldnamen.size >= 10, `only ${lese.clientFeldnamen.size} client fields`);
  /*
   * **The third name, entered — order 43a.**
   *
   * Order 43 gave the client realm `GET /api/instance` and with it a third
   * response, `InstanceView` (id, label). This equality went red over it, and
   * that was its job: it does not describe what the host happens to have, it
   * forces somebody to decide when the host gains a response the browser can
   * receive. The decision is `ABNAHME-43-2026-09-21.md` §4.1 — the route stays,
   * the name is entered here.
   *
   * It stays an equality. A fourth model turns this line red exactly as the
   * third one did.
   *
   * **Three more, entered — order 55.** Order 54 gave the client realm
   * `PrepareAccepted`, `TutorToken` and `TutorSpeech`, and this line went red
   * over them, as it should (report 54 §0.1, acceptance 54). The decision is
   * order 55 §6: the client calls `prepare` and does not read its answer, and
   * it reads the token. `TutorSpeech` is entered with them because the host
   * already serves it; the client does not call the read-aloud route before
   * order 56.
   *
   * **One more, entered — order 49b.** Order 49 gave the client realm
   * `GET /api/symbol-catalog` and its answer `SymbolCatalog`, and this line
   * went red over it (report 49 §5.7, acceptance 49: "wird in 49b
   * aufgenommen"). The decision is order 49b: the client reads the catalog
   * from this route and builds none in. The answer is master data and two
   * settings — nothing about a sheet, a subexercise or a solution.
   *
   * **One more, entered — order 56.** Order 54c gave the token route a second
   * answer, `TutorSignedUrl` for `?mode=text`, and this line went red over it
   * (report 54c §7.4, acceptance 54c: "56 nimmt sie auf"). The decision is the
   * addendum of order 56, point 1: a text session runs over a WebSocket with the
   * signed URL, a voice session over WebRTC with the token. Two fields, neither
   * about a solution; the key never leaves the host.
   */
  assert.deepEqual(
    [...lese.antwortmodelle.client.keys()].sort(),
    [
      "AufgabeAnsicht",
      "AufgabenListe",
      "InstanceView",
      "SymbolCatalog",
      "TutorSignedUrl",
      "TutorSpeech",
      "TutorToken",
    ],
  );
  /*
   * **Two more agent models, entered — order W1-02.** The oracle sub-agent saves
   * its solution (`SaveSolutionResponse`: id and status) and reads the class
   * list (`SymbolClassList`: one string of class ids and labels). Both live in
   * `app/oracle/save_solution.py`, which the contract reader now reads; their
   * paths and agent-only field names are traces in `scripts/spuren.ts`.
   *
   * **One fewer since the cut of modules B and C:** `Reconsultantwort`, the
   * answer of module C at `POST /reconsult`, went with the module.
   */
  assert.deepEqual(
    [...lese.antwortmodelle.agent.keys()].sort(),
    ["Loesungsantwort", "SaveSolutionResponse", "SymbolClassList"],
  );
});

/**
 * **Order 43a — and the fields of each of them, not just their names.**
 *
 * Entering the third name above was the smaller half. Measuring what the name
 * equality does *not* catch was the point of the order, and it caught this: a
 * **third field** on `InstanceView` was invisible to this whole tree. It joined
 * the flat `clientFeldnamen` union, the floor there is `>= 10`, and the only
 * rule over that union is the solution stem — so `region: str` in the host left
 * the client green. The host holds `felder_von(InstanceView) == INSTANZFELDER`
 * and `extra="forbid"`, but that is the host vouching for itself; this tree
 * reads the host precisely because a second pair of eyes is not the same eyes.
 *
 * So the bound is drawn one level down. The map comes from the host's own
 * `ANTWORTMODELLE` tables and its own class blocks — nothing here is a list
 * somebody maintains by hand, which is what `scripts/spuren.ts` exists to avoid.
 *
 * What it does **not** claim: these are the fields each model *declares*. A
 * field added inside a nested model (`TeilaufgabeAnsicht`, `AufgabenEintrag`)
 * does not move these names — gap 4 in `scripts/spuren.ts`. `AufgabenEintrag`
 * is held separately, in `tests/oracle-reentry.test.ts`.
 */
test("order 43a: every client response carries exactly the fields the host declares", () => {
  const lese = liesVertrag();
  const fields = Object.fromEntries(
    [...lese.clientResponseFields]
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([model, names]) => [model, [...names].sort()]),
  );
  /*
   * Order 55 enters the three answers of order 54 (report 54 §0.1): `prepare`
   * could say exactly one thing (it went with the cut of modules B and C), the
   * token carries the token and the silence limit, the read-aloud carries audio
   * and its media type. None of these
   * names has the solution stem, which the reader checks on its own.
   *
   * Order 49b enters the answer of the catalog route with the nine fields the
   * host declares (report 49 §6, point 8). They are the declared ones: the
   * models nested in `classes` and `symbols` are held, field for field, in
   * `tests/symbol-catalog-contract.test.ts` — which closes, for this answer,
   * gap 4 of `scripts/spuren.ts`.
   *
   * Order 56b enters one field in both answers of the token route:
   * `voice_reply_wait_seconds`, the longest the silence limit of the voice mode
   * rests while the learner waits for the tutor — a number of seconds the host
   * derives from two rows of its time ladder. The order names the field after
   * another word; the host's guard of invariant S and the vocabulary of this
   * file (`LOESUNGSWORTSCHATZ` below) both take that word for one about a
   * solution, and Lino's decision of 2026-10-05 was to rename the field and
   * leave both guards as they are.
   */
  assert.deepEqual(fields, {
    AufgabeAnsicht: ["contract", "created_at", "exercise_id", "source_file", "subexercises"],
    AufgabenListe: ["contract", "exercises"],
    InstanceView: ["id", "label"],
    SymbolCatalog: [
      "base_symbols",
      "classes",
      "contract",
      "fallback_locale",
      "revision",
      "stage_order",
      "stage_rule",
      "symbols",
      "writing_order",
    ],
    TutorSignedUrl: ["signed_url", "voice_idle_seconds", "voice_reply_wait_seconds"],
    TutorSpeech: ["audio", "media_type"],
    TutorToken: ["token", "voice_idle_seconds", "voice_reply_wait_seconds"],
  });
});

test("counter-probe, standing: a client response without readable fields is reported", () => {
  /*
   * The floor under the equality above, shown to fail. Were `fieldsOfClass()`
   * to stop matching — a changed indentation in the host, `Annotated`, another
   * base class — every model would read as `[]`, and an equality over empty sets
   * holds against anything. That is Client-Review 32b, B-1, one level down.
   */
  const lese = liesVertrag();
  const befund = pruefeSpuren(SPUREN, {
    ...lese,
    clientResponseFields: new Map([...lese.clientResponseFields, ["InstanceView", []]]),
  });
  assert.ok(
    befund.meldungen.some((meldung) =>
      meldung.startsWith('NO FIELDS READ: the client response model "InstanceView"'),
    ),
    befund.meldungen.join("\n"),
  );
});

test("counter-probe, standing: a solution field in a client response is FORBIDDEN", () => {
  const lese = liesVertrag();
  const befund = pruefeSpuren(SPUREN, {
    ...lese,
    clientFeldnamen: new Set([...lese.clientFeldnamen, "solution_hint"]),
  });
  assert.ok(
    befund.meldungen.some((meldung) => meldung.startsWith('FORBIDDEN: a client-realm contract carries the field "solution_hint"')),
    befund.meldungen.join("\n"),
  );
});

test("counter-probe, standing: a response model in an unread module is UNREAD", () => {
  const lese = liesVertrag();
  const befund = pruefeSpuren(SPUREN, {
    ...lese,
    antwortmodelle: {
      agent: lese.antwortmodelle.agent,
      client: new Map([
        ...lese.antwortmodelle.client,
        ["Blattarchiv", "app/oracle/archiv/contracts.py"],
        ["Nirgends", null],
      ]),
    },
  });
  const unread = befund.meldungen.filter((meldung) => meldung.startsWith("UNREAD"));
  assert.equal(unread.length, 2, befund.meldungen.join("\n"));
  assert.ok(unread[0].includes("Blattarchiv") && unread[1].includes("Nirgends"), unread.join("\n"));
});

test("counter-probe, standing: the agent realm has floors of its own", () => {
  /*
   * The floors of the whole reading are filled by the client realm alone. With
   * the agent router and the agent contracts read as nothing, the coverage of
   * the agent realm would hold over nothing and stay green — so it has floors
   * of its own, and an empty agent reading is reported, the client side intact.
   */
  const lese = liesVertrag();
  assert.ok(lese.agentPfade.size >= 2, [...lese.agentPfade].join(", "));
  assert.ok(lese.agentFeldnamen.size >= 5, [...lese.agentFeldnamen].join(", "));
  assert.deepEqual(pruefeSpuren(SPUREN, lese).meldungen, []);

  const ohneAgent = pruefeSpuren(SPUREN, {
    ...lese,
    agentPfade: new Set<string>(),
    agentFeldnamen: new Set<string>(),
  });
  const floors = ohneAgent.meldungen.filter((meldung) =>
    meldung.startsWith("the contract reader found only"),
  );
  assert.equal(floors.length, 2, ohneAgent.meldungen.join("\n"));
  assert.ok(floors[0].includes("paths of the agent realm"), floors.join("\n"));
  assert.ok(floors[1].includes("field names of the agent realm"), floors.join("\n"));
  // The union of both realms still holds: the client realm fills it alone.
  assert.ok(ohneAgent.lese.pfade.size >= 3 && ohneAgent.lese.feldnamen.size >= 15);
});

test("counter-probe, standing: an agent contract module missing from all contract modules is UNLISTED", () => {
  /*
   * Without this check, taking a module out of the first list alone would drop
   * its field names from the reading and leave every other check green. Handed
   * the real lists it reports nothing; handed a first list without the read
   * module, or an agent list with a module nobody listed, it names the module.
   */
  const lese = liesVertrag();
  const unlisted = (befund: { meldungen: string[] }) =>
    befund.meldungen.filter((meldung) => meldung.startsWith("UNLISTED"));
  assert.ok(lese.contractModules.agent.includes("app/oracle/read_solution.py"));
  assert.ok(lese.contractModules.agent.length >= 2, lese.contractModules.agent.join(", "));
  assert.deepEqual(unlisted(pruefeSpuren(SPUREN, lese)), []);

  const ohneLesemodul = pruefeSpuren(SPUREN, {
    ...lese,
    contractModules: {
      all: lese.contractModules.all.filter((modul) => modul !== "app/oracle/read_solution.py"),
      agent: lese.contractModules.agent,
    },
  });
  const gepflanzt = pruefeSpuren(SPUREN, {
    ...lese,
    contractModules: {
      all: lese.contractModules.all,
      agent: [...lese.contractModules.agent, "app/oracle/planted_contracts.py"],
    },
  });

  assert.deepEqual(
    unlisted(ohneLesemodul).map((meldung) => meldung.split(" ")[1]),
    ["app/oracle/read_solution.py"],
    ohneLesemodul.meldungen.join("\n"),
  );
  assert.deepEqual(
    unlisted(gepflanzt).map((meldung) => meldung.split(" ")[1]),
    ["app/oracle/planted_contracts.py"],
    gepflanzt.meldungen.join("\n"),
  );
});

test("es gibt nur EINE Spurenliste — und die Gegenprobe nimmt ihren Namen daraus", () => {
  const skript = read("scripts/verify-solution-free.mjs");
  /*
   * Die zweite Haelfte von B-1: Die Gegenprobe pflanzte einen fest verdrahteten
   * Namen. Ringsum standen die neuen Feldnamen, in der Mitte der alte — sie
   * belegte damit den Mechanismus und nie den Wortschatz. Jetzt kommt der
   * gepflanzte Name aus der Liste; veraltet die, faellt Durchgang 0.
   */
  assert.ok(skript.includes('from "./spuren.ts"'), "das Skript fuehrt wieder eine eigene Liste");
  assert.ok(!/const SPUREN\s*=/.test(skript), "im Skript steht wieder eine zweite Liste");
  assert.ok(skript.includes("${PROBE_FELD.beleg}"), "die Gegenprobe pflanzt einen festen Namen");
  assert.ok(skript.includes("spurenbefund()"), "das Skript prueft seine Liste nicht");
});

// --- Die Grenzen, die dabei nicht verrutschen duerfen (§4) -------------------

test("der Tool-Return von refresh_canvas_context bleibt bei genau drei Feldern", () => {
  const vertrag = code("src/features/tutor-agent/contract.ts");
  assert.ok(vertrag.includes('export const REFRESH_TOOL_NAME = "refresh_canvas_context"'));
  assert.ok(vertrag.includes("export type CanvasToolReturn = CanvasContextPayload"));

  const cache = code("src/lib/tutor-context-cache.ts");
  const block = cache.slice(
    cache.indexOf("export type CanvasContextPayload"),
    cache.indexOf("export type SessionContext"),
  );
  const felder = [...block.matchAll(/^\s{2}(\w+):/gm)].map((treffer) => treffer[1]);
  assert.deepEqual(felder.sort(), ["canvas_markdown", "context_revision", "context_status"]);
});

test("tutorVisibility bleibt die einzige fachliche Auswahlgrenze", () => {
  const quelle = code("src/lib/tutorVisibility.ts");
  assert.ok(quelle.includes("export function tutorKindOf"));
  assert.ok(quelle.includes('if (element.type === "text") return "text"'));
  assert.ok(quelle.includes('if (element.type === "freedraw") return "handwriting"'));
  assert.ok(quelle.includes('element.type === "image" && readMathPayload(element.customData)'));

  /*
   * **Die Grenze ist mit Auftrag 32b schaerfer geworden, nicht schwaecher.**
   * Bis hierher stand hier, dass der Erfassungspfad die Auswahl NICHT umgeht
   * (`canvas-capture.ts` nimmt `tutorKindOf`, `oracle-input.ts` waehlt nicht
   * selbst). Beide Dateien sind fort: Der Eingang ist eine Datei, und der
   * Oracle-Pfad liest den Canvas ueberhaupt nicht mehr. Statt „er umgeht die
   * Grenze nicht" gilt jetzt „er kommt an ihr gar nicht vorbei" — und das wird
   * hier geprueft, sonst waere die Zusicherung mit ihrem Gegenstand
   * verschwunden.
   */
  for (const datei of oracleModule()) {
    const modul = code(`${ORACLE_VERZEICHNIS}/${datei}`);
    assert.ok(!modul.includes("getSceneElements"), `${datei} greift auf die Szene zu`);
    assert.ok(!/element\.type\s*===/.test(modul), `${datei} waehlt selbst aus`);
    assert.ok(!modul.includes("exportToCanvas"), `${datei} rastert das Blatt`);
    assert.ok(!modul.includes("@excalidraw"), `${datei} kennt den Canvas`);
  }

  // Und der Weg des Arbeitsstands bleibt derselbe: canvas_markdown ueber diese Grenze.
  const canvasWeg = code("src/lib/useTutorCanvasContext.ts");
  assert.ok(canvasWeg.includes("tutorKindOf") || canvasWeg.includes("describeTutorElement"));
});

/*
 * Renamed in order 55, not changed: the title said "TutorWorkspace bleibt
 * unberuehrt", and since order 55 it passes one decision to the chat frame
 * (`chatOpen`). What this test holds is what the title now says.
 */
test("genau ein ConversationProvider, und TutorWorkspace kennt den Oracle-Pfad nicht", () => {
  const treffer = [...hauptApp].filter(
    (file) => !file.endsWith(".html") && code(file).includes("<ConversationProvider>"),
  );
  assert.deepEqual(treffer, ["src/TutorWorkspace.tsx"], treffer.join(", "));
  // Und die Naht selbst ist unveraendert: kein Oracle-Import, keine neue Schicht.
  const workspace = code("src/TutorWorkspace.tsx");
  assert.ok(!/oracle/i.test(workspace), "TutorWorkspace kennt jetzt den Oracle-Pfad");
  // Und der Oracle-Pfad haengt sich nirgends in den Chat- oder WebRTC-Zustand.
  for (const file of oracleModule()) {
    const quelle = code(`${ORACLE_VERZEICHNIS}/${file}`);
    assert.ok(!quelle.includes("@elevenlabs"), `${file} kennt ElevenLabs`);
    assert.ok(!quelle.includes("useConversation"), `${file} haelt WebRTC-Zustand`);
  }
});

/**
 * **Punkt 9 der neun Grenzen: ueber die Loesung nur ein Zustandswort.**
 *
 * Bis Auftrag 29 hatte der Client einen Statusendpunkt und zeigte daraus vier
 * Werte — `absent`, `pending`, `ready`, `failed`. Der Endpunkt ist fort, weil
 * Modul B lazy loeste (and module B itself is gone since the cut); damit weiss
 * der Browser ueber eine Loesung **nichts**,
 * nicht einmal ob es sie gibt. Der Anzeigegrundsatz ist damit nicht
 * aufgeweicht, sondern in seiner schaerfsten Form erfuellt: nicht ein
 * Zustandswort, sondern keines.
 *
 * Der Auftrag benennt diesen Punkt als den, der beim Umbau am leichtesten
 * verrutscht — der neue Eingang verfuehrt dazu, mehr zu zeigen („Loesung wird
 * erstellt (Schritt 2 von 4)"). Deshalb steht hier ein Waechter und keine
 * Zusage. Er prueft **zwei Gruende**: den Code des Oracle-Pfads und die Texte,
 * die der Nutzer wirklich liest. Ein Satz ueber die Loesung braucht beides —
 * einen Zustand, der ihn traegt, und einen Text, der ihn ausspricht.
 */
const LOESUNGSWORTSCHATZ: readonly string[] = [
  "solution",
  "solved",
  "solving",
  "loesung",
  "lösung",
  "musterloesung",
  "musterlösung",
  "answer",
  "reference",
  "referenz",
  "ergebnis",
  "prepared",
  "preparing",
  "vorbereit",
];

/** Fortschritt ueber etwas, das der Browser nicht hat. */
const FORTSCHRITTSMUSTER: readonly RegExp[] = [
  /\d+\s*%/,
  /\bstep\s+\d+\s+of\s+\d+/i,
  /\bschritt\s+\d+\s+von\s+\d+/i,
];

test("der Oracle-Pfad sagt ueber die Loesung nichts — kein Zustand, kein Wort", () => {
  const module = oracleModule();
  for (const datei of module) {
    const modul = code(`${ORACLE_VERZEICHNIS}/${datei}`).toLowerCase();
    for (const wort of LOESUNGSWORTSCHATZ) {
      assert.ok(!modul.includes(wort), `${datei} nennt „${wort}" im Code`);
    }
    for (const muster of FORTSCHRITTSMUSTER) {
      assert.ok(!muster.test(modul), `${datei} leitet einen Fortschritt ab`);
    }
  }
});

test("kein Text der Upload-Leiste spricht ueber die Loesung", () => {
  /*
   * Der zweite Grund: Was der Nutzer liest, steht in `i18n.ts` und nicht im
   * Oracle-Pfad. Ein Satz „the tutor is getting ready" waere dort ein einzelnes
   * Stringliteral — und ohne diese Zusicherung faende ihn nichts.
   */
  const texte: [string, string][] = [];
  for (const sprache of ["de", "en"] as const) {
    for (const [schluessel, wert] of Object.entries(STRINGS[sprache])) {
      if (schluessel.startsWith("oracle.")) texte.push([`${sprache}:${schluessel}`, wert]);
    }
  }
  assert.ok(texte.length >= 30, `nur ${texte.length} Oracle-Texte — die Menge ist zu klein`);

  for (const [wo, text] of texte) {
    const klein = text.toLowerCase();
    for (const wort of LOESUNGSWORTSCHATZ) {
      assert.ok(!klein.includes(wort), `${wo} nennt „${wort}": ${text}`);
    }
    for (const muster of FORTSCHRITTSMUSTER) {
      assert.ok(!muster.test(text), `${wo} nennt einen Fortschritt: ${text}`);
    }
  }
});

test("OCR bleibt pausiert — dieser Pfad schaltet nichts ein", () => {
  for (const file of oracleModule()) {
    const quelle = code(`${ORACLE_VERZEICHNIS}/${file}`);
    assert.ok(!/ocr-paused/.test(quelle), `${file} zieht den pausierten Bereich herein`);
    assert.ok(!quelle.includes("VITE_OCR_ENABLED"), `${file} fasst das OCR-Flag an`);
  }
});
