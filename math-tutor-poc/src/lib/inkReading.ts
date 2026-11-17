/**
 * Was ueber eine Handschrift-Region bekannt ist — Auftrag 19, §4.2.
 *
 * Im Standardbau ist die Antwort immer dieselbe und immer wahr: **nichts**. Der
 * Client sieht, DASS an einer Stelle etwas steht, wie viele Striche es sind und
 * wo sie liegen. Was dort steht, weiss er nicht — und er behauptet es auch nicht.
 *
 * ```text
 *   getippter Text / MathLive-Formel  → nativer, kanonischer Inhalt (exakt)
 *   Freedraw / Handschrift            → „hier steht Ungelesenes"    (kein Inhalt)
 * ```
 *
 * Diese Datei ist die Naht, an der eine spaetere Lesung wieder andocken kann: der
 * pausierte OCR-Pfad reicht eine eigene `InkReadingLookup` herein, die statt
 * `unread` den Erkennungszustand seiner Annotation meldet. Der Adapter, der
 * Tutorkontext und das Auge aendern sich dafuer nicht — sie fragen weiterhin nur
 * diese eine Funktion.
 *
 * **Bewusst ohne Laufzeitimport.** Beide Importe sind reine Typimporte und werden
 * beim Uebersetzen entfernt; das Modul laeuft dadurch im Node-Testlauf, obwohl
 * `tutorVisibility.ts` Excalidraw braucht.
 */
import type { TutorTab } from "./tutorVisibility";
import type { InkReadState } from "./tutor-scene";

/**
 * Der Kenntnisstand ueber eine Region.
 *
 * `detail` ist eine reine Herkunftsangabe (Kategorie, Engine, Fehlercode) und
 * ausdruecklich **kein** Inhalt. Ohne Lesung gibt es sie gar nicht.
 */
export type InkReading = { state: InkReadState; detail?: string };

/** Nachschlagen, was ueber die Striche einer Region bekannt ist. */
export type InkReadingLookup = (strokeIds: readonly string[]) => InkReading;

/**
 * Die eine ehrliche Auskunft ohne Lesedienst.
 *
 * Ein fester Wert und kein je Aufruf neu gebautes Objekt: der Zustand haengt an
 * nichts, was sich aendern koennte, und ein stabiler Wert erspart dem Adapter
 * ueberfluessige Vergleiche.
 */
export const UNREAD_INK: InkReading = { state: "unread" };

/** Die Vorgabe: keine Region ist gelesen, keine bekommt einen Inhalt angedichtet. */
export const unreadInk: InkReadingLookup = () => UNREAD_INK;

/**
 * Der Auge-Inhalt einer ungelesenen Ink-Region.
 *
 * Ein einziger Reiter, und er traegt einen SCHLUESSEL, keinen Text: was dort
 * steht, ist eine Zustandsaussage der Oberflaeche („Handschrift — kann ich nicht
 * lesen"), die uebersetzt wird. Ein `text`- oder `latex`-Feld gibt es hier nicht,
 * und genau deshalb kann an dieser Stelle nie eine erfundene Transkription
 * erscheinen: es gaebe kein Feld, in dem sie stuende.
 *
 * Steht hier und nicht in der Overlay-Ebene, damit beide Zugaenge — Auge am
 * Strich und Auge an der Region — nachweislich denselben Text zeigen.
 */
export function tutorTabsForUnreadInk(): TutorTab[] {
  return [{ id: "text", textKey: "eye.handwriting" }];
}
