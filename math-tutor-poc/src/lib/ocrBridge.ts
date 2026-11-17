/**
 * Die EINZIGE Naht zum pausierten OCR-Pfad — Auftrag 19, §4.1 und §4.5.
 *
 * Diese Datei nennt den pausierten Bereich, und sie ist die einzige, die das
 * darf. Sie importiert ihn **dynamisch und nur hinter dem Flag**; beides ist
 * Absicht:
 *
 *   - dynamisch, weil ein statischer Import den Bau erreicht, egal ob er
 *     aufgerufen wird oder nicht;
 *   - hinter der Flagpruefung, weil Vite den Ausdruck beim Bauen durch eine
 *     Konstante ersetzt und den ganzen Zweig danach entfernt.
 *
 * **Die Bedingung steht dort woertlich, und das ist kein Versehen.** Mit dem
 * importierten `OCR_ENABLED` an derselben Stelle bleibt der Zweig zwar leer,
 * aber der Chunk entsteht trotzdem — nachgemessen mit Vite 8: `dist/assets`
 * enthielt `OcrLayer-*.js` und `OcrLayer-*.css`, obwohl sie niemand mehr laedt.
 * Ueber Modulgrenzen hinweg faltet der Bundler die Konstante nicht weit genug.
 * Woertlich geschrieben verschwindet die Datei vollstaendig. `OCR_ENABLED` traegt
 * dieselbe Bedingung und bleibt die dokumentierte Heimat des Flags; ein Test
 * haelt beide Schreibweisen auf demselben Namen fest.
 *
 * Nachgemessen mit Vite 8: **ohne** Flag entsteht kein Chunk fuer den pausierten
 * Bereich, **mit** Flag ein eigener. Der Standardbau enthaelt die OCR-Dateien
 * damit nicht — er laedt sie nicht bloss nicht nach.
 * `tests/ocr-isolation.test.ts` haelt fest, dass es bei genau dieser einen
 * Ladestelle bleibt.
 *
 * Die Ebene selbst ist eine gewoehnliche React-Komponente. Sie haengt neben dem
 * Canvas, bringt ihre eigenen Hooks mit und traegt ihren Zustand selbst; ob sie
 * da ist, steht fuer die Lebensdauer der Sitzung fest. Die Hookreihenfolge von
 * `App` bleibt davon unberuehrt.
 */
import { useEffect, useState, type ComponentType, type MutableRefObject } from "react";
import type { AppState, ExcalidrawImperativeAPI } from "@excalidraw/excalidraw/types";
import { OCR_ENABLED } from "./featureFlags";
import type { InkReadingLookup } from "./inkReading";
import type { TutorSeenState } from "./useTutorCanvasContext";

/**
 * Was die pausierte Ebene vom Canvas braucht.
 *
 * Bewusst schmal und ausschliesslich aus Bausteinen des Standardbaus: kein
 * Annotationstyp, kein Vertrag, kein Dienst. Sonst waere dieser Typ der Weg, auf
 * dem OCR doch wieder in den Standardbau geriete.
 */
export type OcrLayerProps = {
  api: ExcalidrawImperativeAPI;
  /** Ansicht fuer die Overlay-Ebene (Scroll, Zoom, Versatz). */
  view: AppState | null;
  /**
   * Hier traegt die Ebene ihre Nachfuehrfunktion ein; der Canvas ruft sie in
   * seinem ohnehin vorhandenen Frame-Takt.
   *
   * Eine Ref und kein Zustand: ein `setState` je Bild waere ein Rendering je
   * Zeigerbewegung — genau das, was der Frame-Takt verhindern soll.
   */
  syncRef: MutableRefObject<((withRegions: boolean) => void) | null>;
  /** Darf ein Auge erscheinen? Falsch, solange ein Zeichenwerkzeug scharf ist. */
  showEye: boolean;
  seenStateOf: (elementId: string) => TutorSeenState | null;
  /** Die Ebene meldet hier ihre Lesung; ohne sie bleibt der Vorgabewert stehen. */
  onInkReading: (lookup: InkReadingLookup) => void;
  /** Bitte den Tutorkontext neu bewerten — ein Lauf aendert die Zusammenfassung. */
  onEvaluate: () => void;
  /** Zielknoten fuer die Bedienleiste oben rechts (Portal). */
  extrasSlot: HTMLElement | null;
  /** Testoption der Arbeitsflaeche, erreichbar ueber den Dev-Inspektor. */
  reducedToolbar: boolean;
  onToggleReducedToolbar: () => void;
};

export type OcrLayerComponent = ComponentType<OcrLayerProps>;

/** Einmal geladen, bleibt geladen — ein zweiter Mount holt nichts erneut. */
let cached: OcrLayerComponent | null = null;

/**
 * Die pausierte Ebene, sobald sie da ist — sonst `null`.
 *
 * Ohne Flag gibt dieser Hook `null` zurueck und ruehrt nichts an. Der Zweig
 * darunter existiert im Standardbau nicht mehr.
 */
export function useOcrLayer(): OcrLayerComponent | null {
  const [layer, setLayer] = useState<OcrLayerComponent | null>(cached);

  useEffect(() => {
    if (import.meta.env.VITE_OCR_ENABLED === "1" && !cached) {
      let aktuell = true;
      void import("../features/ocr-paused/OcrLayer").then((modul) => {
        cached = modul.OcrLayer;
        // `setLayer(fn)` wuerde React als Updater-Funktion deuten.
        if (aktuell) setLayer(() => modul.OcrLayer);
      });
      return () => {
        aktuell = false;
      };
    }
  }, []);

  return OCR_ENABLED ? layer : null;
}
