/**
 * Isolationsnachweis: die Loesung erreicht den Client nie — Auftrag 23, §3.2.
 *
 * `tests/solution-free.test.ts` prueft den Importgraphen und die tatsaechlich
 * serialisierten Koerper. Das ist die schnelle, taegliche Absicherung. Diese
 * Pruefung geht zwei andere Wege:
 *
 *   Quellbaum  — kein Modul unter `src/` oder `dev-server/` nennt ein
 *                Loesungsfeld oder einen Agent-Realm-Endpunkt (ohne Kommentare:
 *                die Dateien dieses Projekts erklaeren ausfuehrlich, was sie NICHT
 *                tun, und genau diese Saetze duerfen nicht als Fund gelten);
 *   dist       — dasselbe im FERTIGEN Bau. Das faengt ab, was eine
 *                Quelltextpruefung nicht sehen kann: dass der Bundler einen
 *                Zweig doch mitnimmt oder ein Wert ueber eine Kette hineinlaeuft.
 *
 * **Wonach gesucht wird, steht nicht mehr hier.** Die Spurenliste liegt seit
 * Auftrag 32c in `scripts/spuren.ts` — gemeinsam mit `tests/solution-free.test.ts`,
 * das dieselben Namen im Importgraphen sucht. Bis dahin trug jede Haelfte ihre
 * eigene Kopie, und der Client-Review 32b hat vorgefuehrt, wohin das fuehrt:
 * Beide suchten `solution_markdown`, waehrend das Feld seit dem Redesign vom
 * 2026-09-03 `solution_md` heisst. Loesungsinhalt unter dem heutigen Namen ging
 * durch beide hindurch.
 *
 * Deshalb pruefen sich hier jetzt DREI Dinge, und das dritte ist neu:
 *
 *   1. Quellbaum und `dist` nennen keine der verbotenen Spuren;
 *   2. die Gegenprobe — das Feld wird voruebergehend ZURUECKGEBAUT, und die
 *      Pruefung MUSS in beiden Haelften rot werden. Ohne sie bewiese ein
 *      gruener Lauf nichts, dieselbe Lehre wie in `verify-ocr-free-build.mjs`.
 *      **Der zurueckgebaute Name kommt aus der Liste selbst** und nicht mehr aus
 *      einer eigenen Zeile: Genau diese Zeile war beim Redesign stehengeblieben;
 *   3. die Liste selbst — jeder Begriff, der nirgends im Vertrag des Hosts
 *      vorkommt, ist veraltet oder falsch und macht diesen Lauf ROT. Die
 *      Erkennungsregel und ihre bekannten Luecken stehen in `scripts/spuren.ts`.
 *
 * Der Rueckbau der Gegenprobe wird in jedem Fall zurueckgenommen, auch bei
 * Abbruch.
 *
 * Start:  npm run verify:solution-free
 * Ausgang: 0 = sauber und die Gegenprobe schlug an, 1 = nicht.
 */
import { execFileSync } from "node:child_process";
import { readFileSync, readdirSync, rmSync, statSync, writeFileSync, unlinkSync } from "node:fs";
import { dirname, join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { SPUREN, spurenbefund } from "./spuren.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const dist = join(root, "dist");

/** Was im Quellbaum gelesen wird. `scripts/` und `tests/` bewusst nicht: dort */
/** stehen die Pruefungen selbst und muessen die verbotenen Namen nennen.      */
const QUELLBAEUME = ["src", "dev-server"];
const QUELLENDUNGEN = [".ts", ".tsx", ".mjs", ".js", ".css"];

/** Der Probename der Gegenprobe. Existiert nur waehrend ihres Durchgangs. */
const PROBE_MODUL = join(root, "src", "lib", "solution-gegenprobe.tmp.ts");
const PROBE_EINSTIEG = join(root, "src", "main.tsx");
const PROBE_IMPORT = '\nimport "./lib/solution-gegenprobe.tmp";\n';

/**
 * **Die Spurenliste steht in `scripts/spuren.ts`.**
 *
 * Sie stand bis Auftrag 32c hier UND wortgleich in `tests/solution-free.test.ts`.
 * Zwei Kopien einer Liste sind zwei Staende, sobald jemand nur eine pflegt —
 * und beim Redesign vom 2026-09-03 hat niemand eine von beiden gepflegt. Der
 * Grund fuer jeden einzelnen Begriff, die Unterscheidung zwischen heutigen und
 * historischen Namen und die Pruefung der Liste gegen die Vertraege des Hosts
 * stehen dort.
 */
const PROBE_FELD = SPUREN.find((spur) => spur.art === "aktuell" && spur.gestalt === "feld");
if (!PROBE_FELD) {
  console.error(
    "FEHLER — die Spurenliste kennt kein heutiges Loesungsfeld. Dann gibt es\n" +
      "         nichts zurueckzubauen, und die Gegenprobe waere eine Attrappe.",
  );
  process.exit(1);
}

/**
 * Kommentare entfernen — Pflicht hier, aus demselben Grund wie in
 * `tests/ocr-isolation.test.ts`: eine Suche nach `solution_markdown` faende sonst
 * genau die Absaetze, die begruenden, warum es das Feld nicht mehr gibt.
 */
function ohneKommentare(text) {
  return text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/.*$/gm, "$1");
}

function dateien(verzeichnis, endungen) {
  const gefunden = [];
  for (const eintrag of readdirSync(verzeichnis)) {
    if (eintrag === "node_modules") continue;
    const pfad = join(verzeichnis, eintrag);
    if (statSync(pfad).isDirectory()) gefunden.push(...dateien(pfad, endungen));
    else if (!endungen || endungen.some((endung) => eintrag.endsWith(endung))) gefunden.push(pfad);
  }
  return gefunden;
}

function pruefe(pfade, strippeKommentare) {
  const funde = [];
  for (const pfad of pfade) {
    const roh = readFileSync(pfad, "latin1");
    const inhalt = strippeKommentare ? ohneKommentare(roh) : roh;
    for (const spur of SPUREN) {
      if (spur.muster.test(inhalt)) funde.push(`${relative(root, pfad)}: ${spur.name}`);
    }
  }
  return funde;
}

function quellbefund() {
  const pfade = QUELLBAEUME.flatMap((baum) => dateien(join(root, baum), QUELLENDUNGEN));
  return { anzahl: pfade.length, funde: pruefe(pfade, true) };
}

function distbefund() {
  const pfade = dateien(dist, null);
  return { anzahl: pfade.length, funde: pruefe(pfade, false) };
}

function bauen() {
  rmSync(dist, { recursive: true, force: true });
  execFileSync("npm", ["run", "build"], { cwd: root, env: { ...process.env }, stdio: "pipe" });
}

let fehler = 0;

// --- Durchgang 0: beschreibt die Liste noch, wonach gesucht werden muss? -----
//
// Ein Waechter, der nichts findet, sieht gruen aus. Diese Pruefung haelt jeden
// Begriff der Spurenliste gegen die Vertraege des Hosts: Ein Begriff ohne
// Vorkommen ist ein Geist, und ein Agent-Realm-Angebot ohne Muster ist eine
// Luecke. Beides macht diesen Lauf rot, ohne dass ein Leck vorliegen muesste.

const spuren = spurenbefund();

if (spuren.meldungen.length > 0) {
  fehler = 1;
  console.error("FEHLER — die Spurenliste beschreibt nicht mehr, wonach zu suchen ist:");
  for (const meldung of spuren.meldungen) console.error(`  ${meldung}`);
} else {
  console.log(
    `ok  Spurenliste: ${SPUREN.length} Begriffe gegen ${spuren.lese.feldnamen.size} Feldnamen ` +
      `und ${spuren.lese.pfade.size} Pfade des Hosts`,
  );
  console.log(`      belegt:      ${spuren.belegt.join(", ")}`);
  console.log(`      historisch:  ${spuren.abwesend.join(", ")} (im Vertrag abwesend)`);
  console.log(`      abgeleitet:  ${spuren.abgeleitet.join(", ")} (camelCase des Hosts)`);
  // Order 37a, E-1: the client realm's responses are read too, and none may
  // carry a field with the solution stem.
  const clientModelle = [...spuren.lese.antwortmodelle.client.keys()].join(", ");
  console.log(
    `      client realm: ${clientModelle} — ${spuren.lese.clientFeldnamen.size} field ` +
      "names, none with the solution stem",
  );
}

// --- Durchgang 1: der Standardbau ist frei -----------------------------------

bauen();
const quelle = quellbefund();
const gebaut = distbefund();

if (quelle.anzahl < 20 || gebaut.anzahl < 5) {
  fehler = 1;
  console.error(
    `FEHLER — zu wenig geprueft (${quelle.anzahl} Quelldateien, ${gebaut.anzahl} Baudateien).\n` +
      "         Eine Pruefung ueber ein leeres Verzeichnis besteht immer.",
  );
}

if (quelle.funde.length > 0) {
  fehler = 1;
  console.error("FEHLER — der Quellbaum nennt Loesung oder Agent-Realm:");
  for (const fund of quelle.funde) console.error(`  ${fund}`);
} else {
  console.log(`ok  Quellbaum: ${quelle.anzahl} Dateien, keine Fundstelle`);
}

if (gebaut.funde.length > 0) {
  fehler = 1;
  console.error("FEHLER — der gebaute dist nennt Loesung oder Agent-Realm:");
  for (const fund of gebaut.funde) console.error(`  ${fund}`);
} else {
  console.log(`ok  dist:      ${gebaut.anzahl} Dateien, keine Fundstelle`);
}

// --- Durchgang 2: die Gegenprobe ---------------------------------------------
//
// Das Feld wird zurueckgebaut — als echtes Modul im echten Einstiegsgraphen,
// nicht als Attrappe. Danach MUSS die Pruefung in beiden Haelften anschlagen.

const einstiegVorher = readFileSync(PROBE_EINSTIEG, "utf8");
let gegenprobeQuelle = [];
let gegenprobeDist = [];

try {
  writeFileSync(
    PROBE_MODUL,
    [
      "// Gegenprobe zu scripts/verify-solution-free.mjs. Wird nach dem Lauf geloescht.",
      "export function dynamicVariablesMitLoesung(): Record<string, string> {",
      "  return {",
      '    subexercise_md: "",',
      '    canvas_markdown: "",',
      '    context_revision: "r1",',
      '    chat_history: "",',
      '    subexercise_id: "",',
      // **Der heutige Name, aus der Liste gelesen.** Genau diese Zeile war beim
      // Redesign vom 2026-09-03 stehengeblieben: Ringsum standen die neuen
      // Feldnamen, in der Mitte der alte — die Gegenprobe belegte den
      // Mechanismus und nie den Wortschatz (Client-Review 32b, B-1).
      `    ${PROBE_FELD.beleg}: "1. minus 6\\n2. durch 2",`,
      "  };",
      "}",
      "",
      "// Nutzung ueber globalThis, damit der Bundler den Zweig nicht wegwirft.",
      "(globalThis as unknown as Record<string, unknown>).__gegenprobe =",
      "  dynamicVariablesMitLoesung;",
      "",
    ].join("\n"),
    "utf8",
  );
  writeFileSync(PROBE_EINSTIEG, einstiegVorher + PROBE_IMPORT, "utf8");

  bauen();
  gegenprobeQuelle = quellbefund().funde;
  gegenprobeDist = distbefund().funde;
} finally {
  writeFileSync(PROBE_EINSTIEG, einstiegVorher, "utf8");
  try {
    unlinkSync(PROBE_MODUL);
  } catch {
    // Schon weg — dann ist nichts zu tun.
  }
  // Kein halber Bau bleibt liegen: der Standardbau ist der Normalzustand.
  bauen();
}

const probeQuelltreffer = gegenprobeQuelle.some((fund) =>
  fund.startsWith(`src${sep}lib${sep}solution-gegenprobe.tmp.ts`),
);

if (!probeQuelltreffer || gegenprobeDist.length === 0) {
  fehler = 1;
  console.error(
    "FEHLER — die Gegenprobe schlug nicht an. Das Feld wurde zurueckgebaut und die\n" +
      "         Pruefung blieb gruen. Dann prueft der erste Durchgang nichts:\n" +
      `         Quellbaum ${gegenprobeQuelle.length} Fund(e), dist ${gegenprobeDist.length} Fund(e).`,
  );
} else {
  console.log(
    `ok  Gegenprobe: zurueckgebaut wird sie ROT — ` +
      `${gegenprobeQuelle.length} Fund(e) im Quellbaum, ${gegenprobeDist.length} im dist`,
  );
  for (const fund of [...gegenprobeQuelle, ...gegenprobeDist]) console.log(`      ${fund}`);
}

// Nach der Gegenprobe muss der Standardbau wieder sauber sein — sonst haette der
// Rueckbau etwas hinterlassen.
const nachher = quellbefund().funde.concat(distbefund().funde);
if (nachher.length > 0) {
  fehler = 1;
  console.error("FEHLER — nach der Gegenprobe ist der Baum nicht wieder sauber:");
  for (const fund of nachher) console.error(`  ${fund}`);
} else {
  console.log("ok  nach der Gegenprobe: Quellbaum und dist wieder frei");
}

process.exit(fehler);
