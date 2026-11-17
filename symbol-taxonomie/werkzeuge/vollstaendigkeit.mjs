/**
 * Die Vollstaendigkeit der DEKLARIERTEN Fallback-Sprache — Auftrag 34 §4.3.
 *
 * ## Warum das hier steht und nicht im Schema
 *
 * Das Schema prueft die **Form**, die Sachpruefung den **Inhalt**; diese
 * Trennung besteht seit Auftrag 33 und wird hier nur benutzt. Ein
 * `"required": ["de"]` im Schema waere die Fallback-Sprache als Literal — und
 * damit waere die Umstellung auf eine andere Produktsprache wieder eine
 * Schemaaenderung statt einer Datenzeile.
 *
 * ## Die Regel
 *
 * * Beide Lieferdateien deklarieren im Kopf `fallback_locale`. Sie muessen
 *   **dieselbe** nennen: Der Host schreibt daraus **eine** Zeile in `config`,
 *   und zwei verschiedene Angaben waeren zwei Wahrheiten mit einem Platz.
 * * Die deklarierte Sprache ist **vollstaendig** — jede Klasse, jedes Symbol,
 *   jedes der drei Felder.
 * * Jede andere Sprache **darf** lueckenhaft sein. Der Rueckfall geht je Feld,
 *   und er wird an der Leseseite gemeldet, nicht hier verhindert.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

/**
 * Untergrenzen der Grundmenge.
 *
 * Ohne sie waere diese Pruefung ueber einer leeren Lieferung gruen — dieselbe
 * stumme leere Menge, die im Projekt schon sechsmal aufgetreten ist. Die Zahlen
 * sind bewusst keine `> 0`: `symbole` traegt die Untergrenze des Schemas
 * (`minItems: 150`), `klassen` rund die Haelfte des heutigen Bestands.
 */
export const MINDESTENS = { klassen: 20, symbole: 150 };

/** Die drei umgestellten Felder, je Ebene. */
const FELDER = {
  klassen: ["label", "description"],
  symbole: ["label", "explanation"],
};

/**
 * Prueft eine Lieferung unter `wurzel`.
 *
 * Rueckgabe: `{ fallback_locale, sprachen, anzahl, befunde }`. `befunde` ist
 * leer, wenn die deklarierte Sprache vollstaendig ist.
 */
export function pruefeVollstaendigkeit(wurzel, { mindestens = MINDESTENS } = {}) {
  const klassenDatei = JSON.parse(readFileSync(join(wurzel, "klassen.json"), "utf8"));
  const symbolDatei = JSON.parse(readFileSync(join(wurzel, "symbole.json"), "utf8"));
  const befunde = [];

  const fbKlassen = klassenDatei.fallback_locale;
  const fbSymbole = symbolDatei.fallback_locale;
  if (typeof fbKlassen !== "string" || typeof fbSymbole !== "string") {
    befunde.push("fallback_locale fehlt im Kopf einer der beiden Lieferdateien.");
    return { fallback_locale: null, sprachen: [], anzahl: {}, befunde };
  }
  if (fbKlassen !== fbSymbole) {
    befunde.push(
      `klassen.json deklariert fallback_locale "${fbKlassen}", symbole.json "${fbSymbole}". ` +
        `Der Host schreibt daraus EINE config-Zeile; zwei Angaben waeren zwei Wahrheiten.`,
    );
  }
  const fallback = fbKlassen;

  const anzahl = {
    klassen: klassenDatei.klassen.length,
    symbole: symbolDatei.symbole.length,
  };
  for (const [ebene, untergrenze] of Object.entries(mindestens)) {
    if (anzahl[ebene] < untergrenze) {
      befunde.push(
        `Die Lieferung enthaelt ${anzahl[ebene]} ${ebene}, erwartet sind mindestens ` +
          `${untergrenze}. Eine Vollstaendigkeitspruefung ueber einer (fast) leeren Menge ` +
          `ist immer gruen und sagt nichts.`,
      );
    }
  }

  const sprachen = new Set();
  for (const [ebene, eintraege] of [
    ["klassen", klassenDatei.klassen],
    ["symbole", symbolDatei.symbole],
  ]) {
    for (const eintrag of eintraege) {
      for (const feld of FELDER[ebene]) {
        const karte = eintrag[feld];
        if (karte === undefined || karte === null || typeof karte !== "object") {
          befunde.push(`${ebene}/${eintrag.id}.${feld} ist kein Sprachobjekt.`);
          continue;
        }
        for (const locale of Object.keys(karte)) sprachen.add(locale);
        const text = karte[fallback];
        if (typeof text !== "string" || text.trim().length === 0) {
          befunde.push(
            `${ebene}/${eintrag.id}.${feld} fehlt in der deklarierten Fallback-Sprache ` +
              `"${fallback}". Sie muss vollstaendig sein; jede andere Sprache darf ` +
              `lueckenhaft sein.`,
          );
        }
      }
    }
  }

  return { fallback_locale: fallback, sprachen: [...sprachen].sort(), anzahl, befunde };
}
