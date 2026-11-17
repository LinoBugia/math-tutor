/**
 * Baut symbole.json aus Struktur und Sprachtexten.
 *
 * Der Umweg ueber eigene Quelldateien hat einen Grund: in JSON muss jeder
 * LaTeX-Backslash verdoppelt werden. Beim Redigieren von 300 Erklaerungen ist
 * das eine sichere Fehlerquelle. Die Quelldatei haelt LaTeX so, wie es auch im
 * Client steht; die Verdoppelung macht JSON.stringify.
 *
 * Seit Auftrag 34 sind es **zwei** Quellen statt einer (§4.4):
 *
 *   werkzeuge/symbole.quelle.txt        Struktur, ohne jeden Anzeigetext
 *   werkzeuge/texte/symbole.<locale>.txt  Bezeichnung und Erklaerung je Sprache
 *
 * Gelesen werden **alle** Sprachdateien, die dem Muster entsprechen — nicht eine
 * Liste im Code. Eine neue Sprache ist damit eine neue Datei, kein Eingriff hier.
 *
 * Das Unicode-Feld wird, wo "auto" steht, aus KaTeX' eigener Symboltabelle
 * gefuellt — nicht aus dem Gedaechtnis.
 */
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";
import { dirname, join } from "node:path";
import {
  liesLieferungskopf,
  liesSprachtexte,
  liesStruktur,
  sprachobjekt,
  unbekannteKennungen,
} from "./sprachtexte.mjs";

const HIER = dirname(fileURLToPath(import.meta.url));

const KLASSEN_KUERZEL = {
  GR: "grundrechenarten", BR: "bruchrechnung", PW: "potenzen-und-wurzeln",
  PE: "prozent-und-einheiten", ZM: "zahlenmengen", VR: "vergleiche-und-relationen",
  AG: "algebra-und-gleichungen", FU: "funktionen", EL: "exponential-und-logarithmus",
  TR: "trigonometrie", GW: "grenzwerte", DR: "differentialrechnung",
  IR: "integralrechnung", FR: "folgen-und-reihen", ML: "mengenlehre", LO: "logik",
  VK: "vektorrechnung", MD: "matrizen-und-determinanten", GE: "geometrie",
  ST: "stochastik", KO: "kombinatorik", ZT: "zahlentheorie", KZ: "komplexe-zahlen",
  VA: "vektoranalysis", AA: "abstrakte-algebra", TA: "topologie-und-analysis",
  NU: "numerik", GB: "griechische-buchstaben", NS: "notation-und-struktur",
  s1: "stufe-unterstufe", s2: "stufe-mittelstufe", s3: "stufe-oberstufe",
  s4: "stufe-grundstudium", s5: "stufe-hoehere-mathematik",
};

const QUELLEN_KUERZEL = {
  RL2: "math-formulas-reference-list.md v1.1 §2 (Core symbol reference)",
  RL3: "math-formulas-reference-list.md v1.1 §3 (Multi-part structures)",
  CQ: "math-tutor-poc/src/lib/math-vocabulary.ts — QUICK_NOTATIONS",
  CS: "math-tutor-poc/src/lib/math-vocabulary.ts — CUSTOM_SHORTCUTS",
  CH: "math-tutor-poc/src/lib/math-vocabulary.ts — EMPTY_HINTS",
  MLK: "MathLive 0.110.0 — Standardlayouts der virtuellen Tastatur (node_modules/mathlive/mathlive.mjs, LAYOUTS)",
  KTX: "KaTeX 0.16.47 — Symboltabelle im Paket selbst (node_modules/katex/dist/katex.mjs, defineSymbol)",
  FDE: "Uebliche deutsche Schul- und Hochschulnotation (Fachkonvention, von Lino abzunehmen)",
};

/**
 * Baut `symbole.json` unterhalb von `wurzel` neu und gibt den Bericht zurueck.
 *
 * `wurzel` ist ein Parameter und keine Konstante, damit die Pruefung einer
 * neuen Sprache (§8.2) in einer **Kopie** der Lieferung laufen kann, ohne den
 * Bestand anzufassen — und ohne dass dafuer eine Codezeile geaendert wird.
 */
export function baueSymbole(wurzel) {
  const werkzeuge = join(wurzel, "werkzeuge");
  const kopf = liesLieferungskopf(werkzeuge);
  const katexSymbole = JSON.parse(readFileSync(join(HIER, "katex-symbols.json"), "utf8"));
  const { sprachen, felder } = liesSprachtexte(werkzeuge, "symbole", ["label", "explanation"]);

  const symbole = [];
  const fehler = [];

  for (const { nummer, teile } of liesStruktur(join(werkzeuge, "symbole.quelle.txt"), 7)) {
    const [rohId, latex, unicodeRoh, klassenRoh, quellenRoh, insertRoh, unsicherRoh] = teile;
    const id = rohId.trim();

    let unicode = null;
    if (unicodeRoh === "auto" || unicodeRoh.startsWith("auto:")) {
      // "auto:\\surd" schlaegt ausdruecklich unter einem anderen KaTeX-Befehl nach.
      // Noetig, wo der Eintrag ein Makro ist (\\implies -> \\Longrightarrow) oder eine
      // zusammengesetzte Formel (x\\in\\mathbb{R} -> \\in).
      const schluessel = unicodeRoh.startsWith("auto:")
        ? unicodeRoh.slice("auto:".length)
        : (latex.match(/^\\[a-zA-Z]+/)?.[0] ?? latex);
      const treffer = katexSymbole[schluessel];
      if (treffer === undefined || treffer === null) {
        fehler.push(`Zeile ${nummer} (${id}): kein Treffer in der KaTeX-Symboltabelle fuer ${schluessel}`);
      } else {
        unicode = treffer;
      }
    } else if (unicodeRoh !== "-") {
      unicode = unicodeRoh;
    }

    const klassen = klassenRoh.split(",").map((k) => {
      const voll = KLASSEN_KUERZEL[k.trim()];
      if (!voll) fehler.push(`Zeile ${nummer} (${id}): unbekanntes Klassenkuerzel "${k}"`);
      return voll ?? k.trim();
    });

    const quellen = quellenRoh.split(",").map((q) => {
      const voll = QUELLEN_KUERZEL[q.trim()];
      if (!voll) fehler.push(`Zeile ${nummer} (${id}): unbekanntes Quellenkuerzel "${q}"`);
      return voll ?? q.trim();
    });

    symbole.push({
      id,
      latex,
      unicode,
      label: sprachobjekt(felder.label, id),
      explanation: sprachobjekt(felder.explanation, id),
      class_ids: klassen,
      quelle: quellen,
      ...(insertRoh !== "-" ? { insert: insertRoh } : {}),
      ...(unsicherRoh !== "-" ? { unsicher: true, unsicher_grund: unsicherRoh } : {}),
    });
  }

  // Eine Kennung, die nur in einer Sprachdatei steht, ist ein Tippfehler und
  // keine Auslassung: Ihr Text erschiene in keiner Ausgabe und niemand saehe warum.
  const unbekannt = unbekannteKennungen(felder, new Set(symbole.map((s) => s.id)));
  if (unbekannt.length > 0) {
    fehler.push(`Sprachtexte zu unbekannten Symbolen: ${unbekannt.join(", ")}`);
  }

  if (fehler.length > 0) {
    throw new Error("Bau abgebrochen:\n" + fehler.join("\n"));
  }

  writeFileSync(
    join(wurzel, "symbole.json"),
    JSON.stringify(
      {
        $schema: "./schema/symbole.schema.json",
        version: kopf.version,
        stand: kopf.stand,
        fallback_locale: kopf.fallback_locale,
        hinweis: kopf.hinweis.symbole,
        symbole,
      },
      null,
      2,
    ) + "\n",
  );
  return { anzahl: symbole.length, sprachen, fallback_locale: kopf.fallback_locale };
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const wurzel = process.argv[2] ?? join(HIER, "..");
  try {
    const bericht = baueSymbole(wurzel);
    console.log(
      `symbole.json geschrieben: ${bericht.anzahl} Eintraege, ` +
        `Sprachen ${bericht.sprachen.join(", ")}, fallback_locale ${bericht.fallback_locale}`,
    );
  } catch (fehler) {
    console.error(fehler.message);
    process.exit(1);
  }
}
