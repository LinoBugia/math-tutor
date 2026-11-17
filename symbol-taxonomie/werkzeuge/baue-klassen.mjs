/**
 * Baut klassen.json aus Struktur und Sprachtexten.
 *
 * ## Warum klassen.json seit Auftrag 34 erzeugt wird
 *
 * Bis dahin wurde es von Hand gepflegt — bei 34 Zeilen ohne LaTeX war das
 * vertretbar. Mit Sprachobjekten ist es das nicht mehr: Eine neue Sprache
 * hiesse sonst, in **jede** der 34 Zeilen einen Schluessel einzutragen, also
 * genau das Anfassen einer bestehenden Datei, das §4.4 fuer die Symbole
 * abschafft. Fuer beide Ebenen gilt dieselbe Regel, und die
 * Fallback-Sprache liegt nicht anders als jede andere.
 *
 *   werkzeuge/klassen.quelle.txt          id | name | axis
 *   werkzeuge/texte/klassen.<locale>.txt  id | label | description
 */
import { writeFileSync } from "node:fs";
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

/** Die Achsen aus FEATURE-MATH-SYMBOLS.md §5. Zwei, und keine dritte. */
const ACHSEN = new Set(["fach", "stufe"]);

export function baueKlassen(wurzel) {
  const werkzeuge = join(wurzel, "werkzeuge");
  const kopf = liesLieferungskopf(werkzeuge);
  const { sprachen, felder } = liesSprachtexte(werkzeuge, "klassen", ["label", "description"]);

  const klassen = [];
  const fehler = [];

  for (const { nummer, teile } of liesStruktur(join(werkzeuge, "klassen.quelle.txt"), 3)) {
    const [rohId, name, axis] = teile.map((teil) => teil.trim());
    if (!ACHSEN.has(axis)) {
      fehler.push(`Zeile ${nummer} (${rohId}): unbekannte Achse "${axis}"`);
    }
    klassen.push({
      id: rohId,
      name,
      axis,
      label: sprachobjekt(felder.label, rohId),
      description: sprachobjekt(felder.description, rohId),
    });
  }

  const unbekannt = unbekannteKennungen(felder, new Set(klassen.map((k) => k.id)));
  if (unbekannt.length > 0) {
    fehler.push(`Sprachtexte zu unbekannten Klassen: ${unbekannt.join(", ")}`);
  }

  if (fehler.length > 0) {
    throw new Error("Bau abgebrochen:\n" + fehler.join("\n"));
  }

  writeFileSync(
    join(wurzel, "klassen.json"),
    JSON.stringify(
      {
        $schema: "./schema/klassen.schema.json",
        version: kopf.version,
        stand: kopf.stand,
        fallback_locale: kopf.fallback_locale,
        hinweis: kopf.hinweis.klassen,
        klassen,
      },
      null,
      2,
    ) + "\n",
  );
  return { anzahl: klassen.length, sprachen, fallback_locale: kopf.fallback_locale };
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const wurzel = process.argv[2] ?? join(HIER, "..");
  try {
    const bericht = baueKlassen(wurzel);
    console.log(
      `klassen.json geschrieben: ${bericht.anzahl} Eintraege, ` +
        `Sprachen ${bericht.sprachen.join(", ")}, fallback_locale ${bericht.fallback_locale}`,
    );
  } catch (fehler) {
    console.error(fehler.message);
    process.exit(1);
  }
}
