/**
 * Das i-Feld — Auftrag 32a, §3.2, aus `FEATURE-MATH-SYMBOLS.md` §3.3.
 *
 * **Das einzige Modul, das die Erklaerungen liest.** Sie sind Anzeigetext fuer den
 * Client, sonst nichts: sie erreichen nie ein Modell, weder in einem gesendeten
 * Koerper noch als Dynamic Variable. Diese Grenze ist baulich und nicht nur
 * zugesagt — `tests/symbol-palette.test.ts` weist ueber den Importgraphen nach,
 * dass kein sendendes Modul dieses hier erreicht.
 *
 * Der didaktische Grund steht im Feature: Wer ein Symbol nicht einordnen kann,
 * kann die Aufgabe nicht lesen.
 *
 * ## Die Sprache kommt von aussen (Auftrag 34 §6.3)
 *
 * `erklaerungFuer()` nimmt die aktive Sprache entgegen und gibt Text **und
 * gelieferte Sprache** zurueck. Beides ist Absicht:
 *
 * * **Entgegennehmen statt selbst wissen.** Die Sprache kommt aus dem
 *   vorhandenen i18n-Zustand; eine zweite Quelle fuer „welche Sprache gilt
 *   gerade" wird nicht angelegt.
 * * **Zurueckgeben statt verschweigen.** Steht die Erklaerung nur auf Deutsch
 *   da, waehrend die Oberflaeche Englisch spricht, dann soll das sichtbar sein
 *   koennen. Ob und wie es angezeigt wird, entscheidet Auftrag 32b; dass die
 *   Angabe ankommt, entscheidet dieser Auftrag.
 *
 * Der Rueckfall geht auf die Fallback-Sprache, die der **Katalog** deklariert —
 * nicht auf eine Konstante in diesem Modul.
 *
 * ## Since order 49b the texts come from the host
 *
 * Until 49b this module read a generated file. Now it reads the catalog of
 * this page (`catalog.ts`): the composed card of a symbol, Markdown with KaTeX,
 * as the host delivered it. Before *Connect to TIHS* there is no catalog and
 * therefore no explanation — `null`, never a text this tree carries itself.
 * It stays the one reader of the explanations, and it still reaches no module
 * that sends.
 */
import { getCatalog } from "./catalog";
import { loeseText, type AufgeloesterText } from "./text";

export type { AufgeloesterText };

/**
 * Die Erklaerung zu einem Symbol in der gewuenschten Sprache.
 *
 * `null` heisst: zu dieser Kennung gibt es keinen Text — weder in der
 * gewuenschten Sprache noch in der Fallback-Sprache, or no catalog is loaded.
 * Ein leerer Text waere eine Erklaerung, die niemand geschrieben hat.
 */
export function erklaerungFuer(
  symbolId: string | null,
  sprache: string,
): AufgeloesterText | null {
  if (symbolId === null) return null;
  const catalog = getCatalog();
  if (catalog === null) return null;
  return loeseText(catalog.symbolById.get(symbolId)?.explanations, sprache, catalog.fallbackLocale);
}
