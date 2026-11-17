import type { RefObject } from "react";
import { Excalidraw } from "@excalidraw/excalidraw";
// Ohne diese CSS ist die Excalidraw-UI komplett kaputt.
import "@excalidraw/excalidraw/index.css";
import type { AppState, ExcalidrawImperativeAPI } from "@excalidraw/excalidraw/types";

type Props = {
  /** Wird einmal aufgerufen, sobald Excalidraw seine imperative API bereitstellt. */
  onApiReady: (api: ExcalidrawImperativeAPI) => void;
  /**
   * Feuert bei jeder Zustandsaenderung — auch beim Werkzeugwechsel. App nutzt das,
   * um den Mathe-Modus zu beenden, sobald ein Excalidraw-Werkzeug gewaehlt wird.
   */
  onChange: (elements: unknown, appState: AppState) => void;
  /** Container-Ref — App haengt daran die Capture-Listener fuer Klick und Doppelklick. */
  containerRef: RefObject<HTMLDivElement>;
  /** Mathe-Modus aktiv: Fadenkreuz statt Standardcursor. */
  placing: boolean;
  /** Excalidraws Sprachschluessel, folgt der Sprachwahl der App. */
  langCode: string;
  renderTopRightUI?: () => JSX.Element | null;
};

export function ExcalidrawCanvas({
  onApiReady,
  onChange,
  containerRef,
  placing,
  langCode,
  renderTopRightUI,
}: Props) {
  // Der Wrapper braucht eine explizite Groesse — sonst rendert Excalidraw
  // mit Hoehe 0 und man sieht nichts.
  return (
    <div
      className={`canvas-wrap${placing ? " canvas-wrap--placing" : ""}`}
      ref={containerRef}
    >
      <Excalidraw
        excalidrawAPI={onApiReady}
        onChange={onChange}
        theme="light"
        langCode={langCode}
        renderTopRightUI={renderTopRightUI}
      />
    </div>
  );
}
