/**
 * Bauschalter des Clients — Auftrag 19, §4.1.
 *
 * Genau einer, und seine Vorgabe ist **aus**.
 */

/**
 * Der pausierte OCR-Pfad (`src/features/ocr-paused/`).
 *
 * Vorgabe aus: ohne gesetzte Umgebungsvariable ist `import.meta.env.VITE_OCR_ENABLED`
 * schlicht nicht vorhanden, der Vergleich also `false`. Es gibt bewusst **keinen**
 * Rueckfallwert (`?? "1"` oder aehnlich) — ein Schalter, der sich selbst einschaltet,
 * waere keiner.
 *
 * Die Schreibweise ist woertlich und darf es bleiben: Vite ersetzt genau diesen
 * Ausdruck beim Bauen durch eine Konstante, und erst dadurch faellt der
 * dynamische Import in `ocrBridge.ts` samt seines Chunks aus dem Bau heraus.
 * Nachgemessen mit Vite 8: ohne Flag entsteht keine OCR-Datei im `dist`, mit
 * Flag ein eigener Chunk.
 *
 * Einschalten:  `VITE_OCR_ENABLED=1 npm run dev`  (siehe `PAUSIERT.md`)
 */
export const OCR_ENABLED = import.meta.env.VITE_OCR_ENABLED === "1";
