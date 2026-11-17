/**
 * Die Aufloesung eines Sprachobjekts — Auftrag 34 §4.3, §6.3.
 *
 * Seit Auftrag 34 tragen `label`, `description` und `explanation` eine
 * **Sprachabbildung** statt eines `_de`-Suffixes. Diese Datei ist die eine
 * Stelle, an der aus so einer Abbildung ein anzuzeigender Text wird.
 *
 * ## Drei Eigenschaften, und jede hat einen Grund
 *
 * **Der Rueckfall geht je Feld, nicht je Eintrag.** Ein halb uebersetztes Symbol
 * zeigt sein englisches Label und seine deutsche Erklaerung — nicht wieder alles
 * in der Fallback-Sprache, nur weil ein Satz fehlt.
 *
 * **Der Rueckfall ist nie still.** Die Rueckgabe traegt den Text UND die
 * Sprache, die wirklich darin steht. Eine Oberflaeche, die Deutsch anzeigt und
 * Englisch behauptet, ist genau das stille Ersatzverhalten, das Grundsatz K
 * ausschliesst. Was die Oberflaeche mit der Angabe macht — ob sie eine noch
 * nicht uebersetzte Erklaerung kennzeichnet —, entscheidet Auftrag 32b; dass sie
 * sie bekommt, entscheidet dieser Auftrag.
 *
 * **Der Typ ist `Record<string, string>` und nicht `Record<Language, string>`.**
 * Eine Bindung an die Union `Language` aus `i18n.ts` hiesse: neue Datensprache
 * ergibt TypeScript-Aenderung. Die Sprachliste der Oberflaeche und die
 * Sprachliste der Daten sind zwei Listen, und sie duerfen verschieden sein.
 */

/** Ein Text je Sprachkennung, wie er aus den Stammdaten kommt. */
export type Sprachtexte = Readonly<Record<string, string>>;

/** Ein Text **und** die Sprache, in der er tatsaechlich geliefert wurde. */
export type AufgeloesterText = {
  readonly text: string;
  /** Die gelieferte Sprache — nicht die angefragte. */
  readonly sprache: string;
};

/**
 * Der Rueckfall, an genau einer Stelle.
 *
 * Gibt es die angefragte Sprache, kommt sie zurueck; sonst die Fallback-Sprache,
 * und die Rueckgabe sagt das. Gibt es auch die nicht, ist die Antwort `null` —
 * ein leerer Text waere eine Uebersetzung, die niemand geschrieben hat.
 */
export function loeseText(
  texte: Sprachtexte | undefined,
  sprache: string,
  rueckfall: string,
): AufgeloesterText | null {
  if (texte === undefined) return null;
  const gewuenscht = texte[sprache];
  if (gewuenscht !== undefined) return { text: gewuenscht, sprache };
  const ersatz = texte[rueckfall];
  if (ersatz !== undefined) return { text: ersatz, sprache: rueckfall };
  return null;
}
