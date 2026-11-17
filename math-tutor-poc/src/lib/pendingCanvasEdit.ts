/**
 * Sperre fuer einen laufenden, aber noch nicht in der Szene angekommenen
 * Formel-Commit — Auftrag „Fokus-/Selektions-Untersuchung".
 *
 * Formeln landen als gerastertes Bild (`insertMathAt`/`replaceMathElement`,
 * ~1-2 s Rasterung, siehe `insertMathToCanvas.ts`). Der Klick, der das ausloest —
 * Enter im Formel-Editor oder ein Klick ausserhalb —, schliesst das Editor-UI
 * synchron; die Szene aendert sich aber erst, wenn die Rasterung fertig ist.
 *
 * Reproduziert, in zwei Stufen:
 *
 *   1. Formel-Editor offen, Formel getippt, sofort „OCR ausführen" geklickt. Zum
 *      Zeitpunkt des Klicks war die Szene noch leer — die Formel landete gemessen
 *      Sekundenbruchteile spaeter. Ein Schnappschuss, der genau in diesem Fenster
 *      liest (OCR-Lauf, Tutor-Kontext-Pipeline), sieht die Formel dann nicht, weil
 *      sie noch unterwegs ist — nicht, weil sie fehlt. Das behebt
 *      `awaitPendingCanvasEdit()` unten.
 *
 *   2. Tiefer: `tutorContextCache.getState().dirty` wird erst durch die normale
 *      `onChange`-Kette wahr — also erst, wenn die Rasterung laengst fertig ist.
 *      Sendet die Schuelerin SOFORT nach dem Commit-Klick (Enter im Composer,
 *      keine kuenstliche Pause), sieht `buildWire()` `dirty === false` und schickt
 *      die Frage komplett unmarkiert hinaus — kein Tool-Aufruf, keine Pipeline, die
 *      `awaitPendingCanvasEdit()` ueberhaupt haette abwarten koennen. Nachgemessen
 *      mit einem Klick in den Chat-Composer direkt nach dem Formel-Commit.
 *
 * Deshalb markiert `trackPendingCanvasEdit` sofort dirty, wenn der Commit
 * LOSLAEUFT — nicht erst, wenn er ankommt. Die Absicht steht in diesem Moment
 * bereits fest; nur ihr Ergebnis auf der Szene laesst noch auf sich warten. Beide
 * Stufen zusammen schliessen die Luecke: dirty wird sofort wahr, und der
 * Schnappschuss, den das ausloest, liest erst NACH der Landung.
 *
 * Getippter Text und Excalidraws eigene Werkzeuge sind davon nicht betroffen:
 * ihr Commit lauft synchron im Blur-Handler, bevor der ausloesende Klick
 * ueberhaupt feuert (nachgemessen) — `evaluate()`s eigene Fingerabdruck-Pruefung
 * markiert sie ganz normal dirty.
 *
 * Bewusst ein einzelner modulweiter Platz, kein Zaehler: es gibt nie zwei
 * Formel-Editoren gleichzeitig (Auftrag 1, „ein Werkzeug"), also gibt es auch nie
 * zwei gleichzeitige Commits abzuwarten.
 */
import { tutorContextCache } from "./tutor-context-cache";

/*
 * Haelt Singleton-Zustand — dieselbe Gefahr wie bei `tutor-context-cache.ts`
 * (siehe dort): ein Hot-Update wuerde eine zweite Instanz mit eigenem `pending`
 * erzeugen, waehrend App.tsx noch die alte importiert. Ein Formel-Commit
 * markierte dann dirty in der einen, wartete aber in der anderen — die Luecke,
 * die dieses Modul gerade schliesst, waere beim naechsten Speichern wieder da.
 * Nur im Dev-Server; im Produktionsbuild gibt es `import.meta.hot` nicht.
 */
if (import.meta.hot) {
  import.meta.hot.accept(() => {
    (globalThis as unknown as { location: { reload(): void } }).location.reload();
  });
}

let pending: Promise<void> | null = null;

/** Vom Formel-Commit aufgerufen, sobald die Rasterung losgelaufen ist. */
export function trackPendingCanvasEdit(promise: Promise<unknown>): void {
  const settled = promise.then(
    () => undefined,
    () => undefined,
  );
  pending = settled;
  void settled.then(() => {
    if (pending === settled) pending = null;
  });
  // Sofort, nicht erst nach der Rasterung — siehe Stufe 2 oben.
  tutorContextCache.markCanvasDirty();
}

/**
 * Von jedem Schnappschuss aufgerufen, bevor er die Szene liest — OCR-Lauf und
 * Tutor-Kontext-Pipeline. Ohne laufenden Commit kehrt das sofort zurueck.
 */
export async function awaitPendingCanvasEdit(): Promise<void> {
  if (pending) await pending;
}
