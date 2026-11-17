/**
 * Sprachtexte einlesen — die eine Stelle, an der eine Sprache entdeckt wird.
 *
 * ## Warum die Texte nicht mehr in der Quelldatei stehen
 *
 * Waere `symbole.json` sprachfaehig und die Quelldatei nicht, waere nichts
 * gewonnen: eine zweite Sprache hiesse zwei weitere Spalten quer ueber 320
 * Zeilen, in derselben Datei, in der auch das LaTeX steht — und jeder, der ein
 * LaTeX korrigiert, kollidiert mit jedem, der uebersetzt (Auftrag 34 §4.4).
 *
 * Deshalb ist getrennt: **Struktur** in `symbole.quelle.txt` und
 * `klassen.quelle.txt`, **Texte** je Sprache in `texte/<praefix>.<locale>.txt`.
 * Eine neue Sprache ist damit **eine neue Datei** und fasst keine bestehende an.
 *
 * ## Wie eine Sprache entdeckt wird
 *
 * Nicht aus einer Liste im Code — die waere genau die Codeaenderung, die dieser
 * Auftrag abschafft —, sondern aus den Dateinamen im Ordner `texte/`. Was auf
 * `SPRACHMUSTER` passt, ist eine Sprache; was nicht darauf passt, ist ein
 * **Fehler** und keine uebersehene Datei. Eine `symbole.sicherung.txt`, die
 * still mitgelesen wuerde, waere eine Sprache, von der niemand weiss.
 *
 * ## Was ein leeres Feld bedeutet
 *
 * „In dieser Sprache nicht uebersetzt." Der Eintrag entfaellt dann in der
 * Sprachabbildung — er steht nicht als leerer Text darin. Fuer die deklarierte
 * Fallback-Sprache ist eine solche Luecke ein Fehler; geprueft wird das in
 * `vollstaendigkeit.mjs` und noch einmal beim Import im Host, nicht im Schema
 * (Auftrag 34 §4.3).
 */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

/** BCP-47-Kurzform: zwei Kleinbuchstaben, optional ein Landesteil. */
export const SPRACHMUSTER = /^[a-z]{2}(-[A-Z]{2})?$/;

/** Der Ordner, in dem die Sprachdateien liegen — relativ zu `werkzeuge/`. */
export const TEXTORDNER = "texte";

/** Zeilen einer pipe-getrennten Datei, ohne Kommentare und Leerzeilen. */
export function datenzeilen(inhalt) {
  const zeilen = [];
  inhalt.split("\n").forEach((roh, nummer) => {
    const zeile = roh.replace(/\r$/, "");
    if (!zeile.trim() || zeile.startsWith("#")) return;
    zeilen.push({ nummer: nummer + 1, zeile });
  });
  return zeilen;
}

/**
 * Eine Strukturdatei mit fester Spaltenzahl.
 *
 * `spalten` ist die erwartete Anzahl; eine Zeile mit einer anderen bricht ab
 * statt still ein Feld zu verlieren.
 */
export function liesStruktur(pfad, spalten) {
  const eintraege = [];
  const fehler = [];
  for (const { nummer, zeile } of datenzeilen(readFileSync(pfad, "utf8"))) {
    const teile = zeile.split("|");
    if (teile.length !== spalten) {
      fehler.push(`${pfad}:${nummer}: ${teile.length} Felder statt ${spalten}`);
      continue;
    }
    eintraege.push({ nummer, teile });
  }
  if (fehler.length > 0) throw new Error(fehler.join("\n"));
  return eintraege;
}

/** Der Kopf der Lieferung: `fallback_locale`, `version`, `stand`, `hinweis`. */
export function liesLieferungskopf(werkzeugeOrdner) {
  const kopf = JSON.parse(readFileSync(join(werkzeugeOrdner, "lieferung.json"), "utf8"));
  if (typeof kopf.fallback_locale !== "string" || !SPRACHMUSTER.test(kopf.fallback_locale)) {
    throw new Error(
      `lieferung.json: fallback_locale ${JSON.stringify(kopf.fallback_locale)} passt nicht ` +
        `auf ${SPRACHMUSTER}. Die Fallback-Sprache ist eine Datenzeile, aber eine gepruefte.`,
    );
  }
  return kopf;
}

/** Die Sprachen, zu denen es eine Textdatei gibt — aus den Dateinamen, sortiert. */
export function gefundeneSprachen(werkzeugeOrdner, praefix) {
  const ordner = join(werkzeugeOrdner, TEXTORDNER);
  const sprachen = [];
  const fremd = [];
  for (const name of readdirSync(ordner).sort()) {
    if (!name.startsWith(`${praefix}.`) || !name.endsWith(".txt")) continue;
    const locale = name.slice(praefix.length + 1, -".txt".length);
    if (!SPRACHMUSTER.test(locale)) {
      fremd.push(name);
      continue;
    }
    sprachen.push(locale);
  }
  if (fremd.length > 0) {
    throw new Error(
      `${ordner}: ${fremd.join(", ")} sieht aus wie eine Sprachdatei, traegt aber keine ` +
        `gueltige Sprachkennung. Still mitgelesen waere sie eine Sprache, von der niemand weiss.`,
    );
  }
  return sprachen;
}

/**
 * Alle Sprachtexte einer Ebene.
 *
 * Rueckgabe: `{ sprachen, felder }` mit
 * `felder[feldname][id][locale] = text` — die Form, die als Sprachobjekt ins
 * JSON geht.
 */
export function liesSprachtexte(werkzeugeOrdner, praefix, feldnamen) {
  const sprachen = gefundeneSprachen(werkzeugeOrdner, praefix);
  const felder = Object.fromEntries(feldnamen.map((name) => [name, {}]));
  const fehler = [];

  for (const locale of sprachen) {
    const pfad = join(werkzeugeOrdner, TEXTORDNER, `${praefix}.${locale}.txt`);
    const gesehen = new Set();
    for (const { nummer, zeile } of datenzeilen(readFileSync(pfad, "utf8"))) {
      const teile = zeile.split("|");
      if (teile.length !== feldnamen.length + 1) {
        fehler.push(
          `${pfad}:${nummer}: ${teile.length} Felder statt ${feldnamen.length + 1} ` +
            `(id | ${feldnamen.join(" | ")})`,
        );
        continue;
      }
      const id = teile[0].trim();
      if (gesehen.has(id)) {
        fehler.push(`${pfad}:${nummer}: ${id} steht zweimal in dieser Sprachdatei`);
        continue;
      }
      gesehen.add(id);
      feldnamen.forEach((name, spalte) => {
        const text = teile[spalte + 1];
        // Leer heisst „nicht uebersetzt". Der Eintrag entfaellt, statt als
        // leerer Text dazustehen — ein leerer Text waere eine Uebersetzung,
        // die niemand geschrieben hat.
        if (text.trim().length === 0) return;
        felder[name][id] ??= {};
        felder[name][id][locale] = text;
      });
    }
  }
  if (fehler.length > 0) throw new Error(fehler.join("\n"));
  return { sprachen, felder };
}

/**
 * Die Sprachabbildung eines Eintrags, in stabiler Reihenfolge.
 *
 * Sortiert, damit der erzeugte JSON-Text nicht davon abhaengt, in welcher
 * Reihenfolge das Dateisystem die Sprachdateien geliefert hat.
 */
export function sprachobjekt(je_id, id) {
  const roh = je_id[id];
  if (roh === undefined) return {};
  return Object.fromEntries(Object.keys(roh).sort().map((locale) => [locale, roh[locale]]));
}

/** Kennungen, die eine Sprachdatei nennt, die es in der Struktur nicht gibt. */
export function unbekannteKennungen(felder, bekannt) {
  const offen = new Set();
  for (const je_id of Object.values(felder)) {
    for (const id of Object.keys(je_id)) if (!bekannt.has(id)) offen.add(id);
  }
  return [...offen].sort();
}
