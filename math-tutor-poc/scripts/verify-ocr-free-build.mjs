/**
 * Buildpruefung: der Standardbau enthaelt keine OCR-Datei — Auftrag 19, §4.5.
 *
 * `tests/ocr-isolation.test.ts` prueft den Quellbaum: kein statischer Pfad fuehrt
 * in den pausierten Bereich. Das ist die schnelle, taegliche Absicherung. Diese
 * Pruefung geht den anderen Weg und schaut in das FERTIGE Ergebnis — sie faengt
 * genau das ab, was eine Quelltextpruefung nicht sehen kann: dass der Bundler den
 * flag-gesteuerten Zweig doch mitnimmt.
 *
 * Der Fall ist real und war der Grund fuer diese Datei. Mit der Flagpruefung ueber
 * eine importierte Konstante statt woertlich im Ausdruck lagen `OcrLayer-*.js` und
 * `OcrLayer-*.css` im `dist`, obwohl sie niemand mehr laedt. Der Quelltext sah
 * dabei vollkommen richtig aus.
 *
 * Es wird ZWEIMAL gebaut, und beide Richtungen zaehlen:
 *
 *   ohne Flag  → keine OCR-Datei, kein OCR-Inhalt   (die eigentliche Zusicherung)
 *   mit Flag   → OCR-Datei und OCR-Inhalt vorhanden (sonst prueft die erste nichts)
 *
 * Die zweite Haelfte ist kein Beiwerk: eine Pruefung, die immer besteht, weil sie
 * nach etwas sucht, das es nirgends mehr gibt, beweist nichts.
 *
 * Start:  npm run verify:ocr-free
 * Ausgang: 0 = beides wie erwartet, 1 = nicht.
 */
import { execFileSync } from "node:child_process";
import { readFileSync, readdirSync, rmSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const dist = join(root, "dist");

/** Zeichenketten, die es ohne OCR im Bau nicht geben darf. */
const OCR_SPUREN = ["/api/ocr/detect", "ai-math-tutor-ocr@v1", "ocr-inspector", "ocr-controls"];

function bauen(mitFlag) {
  rmSync(dist, { recursive: true, force: true });
  const env = { ...process.env };
  if (mitFlag) env.VITE_OCR_ENABLED = "1";
  else delete env.VITE_OCR_ENABLED;
  execFileSync("npm", ["run", "build"], { cwd: root, env, stdio: "pipe" });
}

function dateien(verzeichnis) {
  const gefunden = [];
  for (const eintrag of readdirSync(verzeichnis)) {
    const pfad = join(verzeichnis, eintrag);
    if (statSync(pfad).isDirectory()) gefunden.push(...dateien(pfad));
    else gefunden.push(pfad);
  }
  return gefunden;
}

/** Was der Bau ueber OCR verraet: Dateinamen und Inhalte. */
function befund() {
  const namen = [];
  const inhalte = [];
  for (const pfad of dateien(dist)) {
    const kurz = pfad.slice(root.length + 1);
    if (/ocr/i.test(kurz)) namen.push(kurz);
    const inhalt = readFileSync(pfad, "latin1");
    for (const spur of OCR_SPUREN) {
      if (inhalt.includes(spur)) inhalte.push(`${kurz}: ${spur}`);
    }
  }
  return { namen, inhalte };
}

let fehler = 0;

bauen(false);
const ohne = befund();
if (ohne.namen.length > 0 || ohne.inhalte.length > 0) {
  fehler = 1;
  console.error("FEHLER — der Standardbau enthaelt OCR:");
  for (const eintrag of [...ohne.namen, ...ohne.inhalte]) console.error(`  ${eintrag}`);
} else {
  console.log("ok  ohne Flag: keine OCR-Datei, kein OCR-Inhalt im dist");
}

bauen(true);
const mit = befund();
if (mit.namen.length === 0 || mit.inhalte.length === 0) {
  fehler = 1;
  console.error(
    "FEHLER — mit VITE_OCR_ENABLED=1 fehlt der OCR-Pfad im Bau. Dann prueft die\n" +
      "         erste Haelfte nichts: sie sucht etwas, das es nirgends mehr gibt.",
  );
} else {
  console.log(`ok  mit Flag:  ${mit.namen.length} OCR-Datei(en), ${mit.inhalte.length} Fundstelle(n)`);
}

// Kein halber Bau bleibt liegen: der Standardbau ist der Normalzustand.
bauen(false);

process.exit(fehler);
