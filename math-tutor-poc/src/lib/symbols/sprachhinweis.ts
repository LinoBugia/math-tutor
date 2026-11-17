/**
 * Die gelieferte Sprache sichtbar machen — Auftrag 32b §2.3, die Ernte aus den
 * Auftraegen 34, 35 und 36.
 *
 * Seit Auftrag 34 gibt `erklaerungFuer()` **Text und gelieferte Sprache**
 * zurueck, und `InlineMathEditor.tsx` reicht die Angabe bis ins Palettenfeld
 * durch. Benutzt wurde sie bis hierher nicht. Diese Datei ist die Entscheidung,
 * was mit ihr geschieht:
 *
 * > **Weicht die gelieferte Sprache von der Oberflaechensprache ab, steht das
 * > da.** Dezent, aber vorhanden.
 *
 * ## Warum das gebaut wird, obwohl es heute niemand braucht
 *
 * Auftrag 35 hat Englisch **vollstaendig** geliefert, und Auftrag 36 hat
 * Englisch zur Produktsprache gemacht: Der Rueckfall tritt heute praktisch nie
 * ein. Genau deshalb ist jetzt der Zeitpunkt. Ein Client, der einen deutschen
 * Text zeigt und Englisch behauptet, ist das **stille Ersatzverhalten**, das
 * Grundsatz K ausschliesst — und die naechste Sprache kommt mit einer
 * unvollstaendigen Lieferung, nicht mit einer vollstaendigen. Eine Absicherung,
 * die erst gebaut wird, wenn sie gebraucht wird, kann niemand mehr in Ruhe
 * pruefen.
 *
 * ## Warum es eine eigene, reine Funktion ist
 *
 * Weil sie damit ohne Browser pruefbar ist. `InlineMathEditor.tsx` braucht
 * React und MathLive und laeuft im Node-Testlauf nicht; diese Entscheidung
 * laeuft dort. Die Komponente rendert nur noch, was hier herauskommt.
 */

/**
 * Die gelieferte Sprache, **wenn** sie von der Oberflaechensprache abweicht.
 *
 * `null` heisst: nichts anzuzeigen. Drei Faelle fallen darunter, und jeder aus
 * eigenem Grund:
 *
 * * **Gleiche Sprache** — der Normalfall, und ein Hinweis waere Rauschen.
 * * **`null` als gelieferte Sprache** — der Text kommt gar nicht aus den
 *   Stammdaten, sondern aus `i18n.ts` (die Schnellbausteine). Er ist damit
 *   immer in der aktiven Sprache; es gibt nichts, worauf zurueckgefallen
 *   werden koennte.
 * * **Kein Text** — ohne Erklaerung gibt es auch keine Sprache, in der sie
 *   dastuende. Die Oberflaeche sagt dann „keine Erklaerung", und das ist die
 *   vollstaendige Auskunft.
 *
 * Der Vergleich ist absichtlich **exakt** und nicht nach Sprachfamilie: `de` und
 * `de-AT` sind fuer die Stammdaten zwei Lieferungen, und wer eine davon bekommt,
 * obwohl er die andere wollte, soll es sehen. Eine Aufweichung hier waere die
 * erste Stelle, an der ein Rueckfall wieder still wuerde.
 */
export function abweichendeSprache(
  gelieferteSprache: string | null,
  oberflaechensprache: string,
): string | null {
  if (gelieferteSprache === null) return null;
  if (gelieferteSprache === oberflaechensprache) return null;
  return gelieferteSprache;
}
