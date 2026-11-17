/**
 * FNV-1a, 32 Bit — der gemeinsame Fingerabdruck-Hash.
 *
 * Stand seit M2a wortgleich in `ocr-ink.ts`; seit Auftrag 12 braucht ihn auch
 * `tutor-scene.ts`. Statt ihn zu verdoppeln, steht er jetzt an einer Stelle.
 *
 * **Die Funktion ist unveraendert uebernommen worden.** Das ist keine Kosmetik:
 * die M2a-Ink-Fingerabdruecke entscheiden darueber, ob eine Region erneut an die
 * Erkennung geht — eine auch nur leicht andere Streuung haette dort stille
 * Folgen. Die Bytegleichheit ist in `tests/hash32.test.ts` festgenagelt.
 *
 * Bewusst ohne Import: dieses Modul laeuft in beiden Laufzeiten (Browser und
 * Node-Testlauf) und darf weder DOM noch Excalidraw kennen.
 */

/** Reicht fuer „hat sich etwas geaendert" und braucht keine Bibliothek. */
export function hash32(input: string): string {
  let hash = 0x811c9dc5;
  for (let index = 0; index < input.length; index++) {
    hash ^= input.charCodeAt(index);
    hash = Math.imul(hash, 0x01000193);
  }
  // Laenge mitfuehren: trennt Eingaben, die denselben Hash treffen wuerden.
  return `${(hash >>> 0).toString(16).padStart(8, "0")}${input.length.toString(36)}`;
}
