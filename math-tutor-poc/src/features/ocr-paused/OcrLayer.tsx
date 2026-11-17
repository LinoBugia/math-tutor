import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { viewportCoordsToSceneCoords } from "@excalidraw/excalidraw";
import type { OcrLayerProps } from "../../lib/ocrBridge";
import { useOcr } from "./useOcr";
import { ocrInkReading } from "./ocrInkReading";
import { OcrOverlay } from "./OcrOverlay";
import { OcrControls, OcrInspector } from "./OcrPanel";
import "./ocr-paused.css";

/**
 * Der gesamte OCR-Pfad an einer Stelle. **PAUSIERT.**
 *
 * Das ist die Verdrahtung, die bis Auftrag 19 in `App.tsx` stand: Zustand,
 * Bedienleiste, Kaesten, Inspektor und die Rueckmeldung an den Tutorkontext.
 * Sie liegt jetzt hier, weil `App` ohne OCR vollstaendig sein soll — und weil
 * ein pausierter Pfad an einer Stelle liegen muss, sonst ist er nicht pausiert,
 * sondern verstreut.
 *
 * Geladen wird diese Datei ausschliesslich ueber `lib/ocrBridge.ts`, dynamisch
 * und nur mit `VITE_OCR_ENABLED=1`. Ohne Flag existiert sie im Bau nicht.
 *
 * Zwei Dinge reicht die Ebene nach oben zurueck, und beide sind noetig, damit der
 * Tutorkontext dieselbe Auskunft gibt wie die Oberflaeche:
 *
 *   `onInkReading`  — was ueber eine Region bekannt ist (statt „ungelesen")
 *   `onEvaluate`    — bitte neu bewerten; ein Lauf aendert die Zusammenfassung
 */
export function OcrLayer({
  api,
  view,
  syncRef,
  showEye,
  seenStateOf,
  onInkReading,
  onEvaluate,
  extrasSlot,
  reducedToolbar,
  onToggleReducedToolbar,
}: OcrLayerProps) {
  const ocr = useOcr(api);
  const [inspectorOpen, setInspectorOpen] = useState(false);
  /** Region unter dem Zeiger. Nur sie zeigt ihren Kasten. */
  const [hoveredRegion, setHoveredRegion] = useState<string | null>(null);

  /*
   * Der Canvas ruft in seinem Frame-Takt; die Ebene traegt sich dort ein. Kein
   * eigener Takt und kein zweiter `requestAnimationFrame`: zwei Takte liefen
   * waehrend einer Geste auseinander, und die Kaesten folgten unterschiedlich.
   */
  useEffect(() => {
    syncRef.current = (withRegions: boolean) => ocr.syncFromScene(withRegions);
    return () => {
      syncRef.current = null;
    };
  }, [ocr, syncRef]);

  /*
   * Ein Lauf aendert die Szene nicht, wohl aber die Zusammenfassung: aus
   * „nicht gelesen" wird „als Region erkannt". Auftrag 12 §4.A zaehlt das
   * ausdruecklich zu den dirty machenden Aenderungen — allerdings nur, wenn es
   * die Zusammenfassung wirklich veraendert. Genau das entscheidet der
   * Fingerabdruck, nicht diese Zeile: sie meldet nur den neuen Kenntnisstand und
   * loest die Pruefung aus.
   */
  useEffect(() => {
    onInkReading(ocrInkReading(ocr.annotationForStroke));
    onEvaluate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ocr.annotations]);

  // Welche Region liegt unter dem Zeiger? Nur die wird eingeblendet — Kasten und
  // Auge gemeinsam, erkannt wie offen.
  useEffect(() => {
    const onMove = (event: PointerEvent) => {
      if (!(event.target instanceof HTMLCanvasElement)) {
        // Ueber dem Auge-Panel nicht ausblenden, sonst verschwaende es unter dem
        // Zeiger, waehrend man es liest.
        if (!(event.target as HTMLElement | null)?.closest(".tutor-eye")) {
          setHoveredRegion((previous) => (previous === null ? previous : null));
        }
        return;
      }
      const scene = viewportCoordsToSceneCoords(
        { clientX: event.clientX, clientY: event.clientY },
        api.getAppState(),
      );
      const region = ocr.regionAtScene(scene.x, scene.y);
      setHoveredRegion((previous) => (previous === region ? previous : region));
    };

    document.addEventListener("pointermove", onMove);
    return () => document.removeEventListener("pointermove", onMove);
  }, [api, ocr]);

  /**
   * Nach einem Lauf auf das Auswahlwerkzeug wechseln.
   *
   * Das Auge einer Region erscheint bewusst nicht, solange ein Zeichenwerkzeug
   * scharf ist. Ohne diesen Wechsel waere es nach dem Schreiben unerreichbar: der
   * Stift bleibt aktiv, man faehrt ueber eine erkannte Region — und nichts passiert.
   * „OCR ausfuehren" ist genau der Moment, in dem das Schreiben endet und das
   * Nachschauen beginnt.
   */
  const runOcr = useCallback(async () => {
    await ocr.run();
    api.setActiveTool({ type: "selection", locked: false });
  }, [ocr, api]);

  return (
    <>
      {extrasSlot &&
        createPortal(
          <OcrControls
            running={ocr.running}
            outcome={ocr.outcome}
            onRun={runOcr}
            inspectorOpen={inspectorOpen}
            onToggleInspector={() => setInspectorOpen((open) => !open)}
            showInspector={import.meta.env.DEV}
          />,
          extrasSlot,
        )}

      {/* Graue Kaesten. Overlay-Ebene, kein Szeneninhalt. */}
      {view && (
        <OcrOverlay
          annotations={ocr.annotations}
          prospects={ocr.prospects}
          view={view}
          hoveredId={hoveredRegion}
          showEye={showEye}
          seenStateOf={seenStateOf}
        />
      )}

      {inspectorOpen && import.meta.env.DEV && (
        <OcrInspector
          api={api}
          previews={ocr.previews}
          stats={ocr.stats}
          onClose={() => setInspectorOpen(false)}
          reducedToolbar={reducedToolbar}
          onToggleReducedToolbar={onToggleReducedToolbar}
        />
      )}
    </>
  );
}
