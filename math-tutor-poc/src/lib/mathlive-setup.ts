import { MathfieldElement } from "mathlive";

/**
 * Globale MathLive-Konfiguration. Idempotent, muss vor dem ersten
 * `new MathfieldElement()` laufen.
 *
 * Bewusst KEINE ComputeEngine: siehe "Warum kein MathJSON" in der README.
 * Kurz — sie wurde nur benutzt, um einen MathJSON-String zu speichern, mit dem
 * nie gerechnet wurde, und kostete ein Drittel des Bundles.
 */

let initialized = false;

export function setupMathlive(): void {
  if (initialized) return;
  initialized = true;

  // Ohne korrektes fontsDirectory rendert die Mathe-Typografie mit Fallback-Glyphen.
  // Die Dateien liegen dank scripts/copy-mathlive-fonts.mjs unter public/mathlive-fonts.
  MathfieldElement.fontsDirectory = "/mathlive-fonts";

  // Tastatur-Sounds aus -> sonst 404s auf /sounds/*.
  MathfieldElement.soundsDirectory = null;
}

/**
 * Sprache von MathLives Menue und virtueller Tastatur.
 * Statisch — gilt fuer alle Felder, deshalb getrennt vom einmaligen Setup.
 */
export function setMathliveLocale(locale: string): void {
  MathfieldElement.locale = locale;
}
