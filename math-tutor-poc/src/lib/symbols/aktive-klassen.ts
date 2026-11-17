/**
 * Woher die Klassen kommen — und woher noch nicht.
 *
 * **Bis Auftrag 32b von nirgendwo.** Es gibt keine Aufgabe mit `symbol_classes`,
 * bis Modul A sie liefert (`FEATURE-MATH-SYMBOLS.md` §4, Auftrag 28). Dieser
 * Speicher ist deshalb die eine Stelle, an der die Klassenliste steht — heute
 * gesetzt vom Entwicklerschalter, spaeter vom aktiven Subexercise. Fuer die
 * Oberflaeche aendert sich dabei nichts: sie liest hier, nicht dort.
 *
 * Bewusst **ohne DOM**: dieses Modul haelt Zustand und rechnet, es liest keine
 * Adresszeile. Das Auslesen von `?symbolklassen=…` steht als reine Funktion
 * daneben und wird in der Oberflaeche einmal angewandt — dadurch bleibt der
 * Speicher im Node-Testlauf pruefbar, ohne Browser.
 *
 * Die Klassenliste ist **flach**, genau wie `subexercises.symbol_classes`: zwei
 * bis vier Fachklassen und genau eine Stufe in einem Feld. `paletteFuer()`
 * trennt sie nach Art auf.
 */

/** Der Entwicklerschalter: `?symbolklassen=funktionen,grenzwerte,stufe-oberstufe`. */
export const KLASSEN_PARAMETER = "symbolklassen";

/** Der Schalter aus F-3: `?symbolealle=1` zeigt sofort die volle Vereinigung. */
export const ALLE_PARAMETER = "symbolealle";

let aktiveKlassen: readonly string[] = [];
let volleVereinigung = false;
const hoerer = new Set<() => void>();

function melde(): void {
  for (const fn of hoerer) fn();
}

export function getAktiveSymbolklassen(): readonly string[] {
  return aktiveKlassen;
}

export function setAktiveSymbolklassen(klassen: readonly string[]): void {
  aktiveKlassen = [...klassen];
  melde();
}

export function getVolleVereinigung(): boolean {
  return volleVereinigung;
}

export function setVolleVereinigung(an: boolean): void {
  volleVereinigung = an;
  melde();
}

/** Meldet jede Aenderung. Rueckgabe kuendigt das Abonnement. */
export function abonniereSymbolklassen(fn: () => void): () => void {
  hoerer.add(fn);
  return () => {
    hoerer.delete(fn);
  };
}

/** Ausgangszustand — fuer Tests und fuer einen Aufgabenwechsel. */
export function resetSymbolklassen(): void {
  aktiveKlassen = [];
  volleVereinigung = false;
  melde();
}

/**
 * Klassenliste aus einer Adresszeile. Rein, damit sie ohne Browser pruefbar ist.
 *
 * Leere Eintraege fallen weg; unbekannte Kennungen bleiben stehen und werden von
 * `paletteFuer()` ausgewiesen statt still verschluckt.
 */
export function klassenAusAdresse(search: string): string[] {
  const wert = new URLSearchParams(search).get(KLASSEN_PARAMETER);
  if (wert === null) return [];
  return wert
    .split(",")
    .map((teil) => teil.trim())
    .filter((teil) => teil.length > 0);
}

export function volleVereinigungAusAdresse(search: string): boolean {
  return new URLSearchParams(search).get(ALLE_PARAMETER) === "1";
}
