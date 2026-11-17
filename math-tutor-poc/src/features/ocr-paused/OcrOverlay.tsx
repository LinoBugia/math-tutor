import { RegionOverlay, type OverlayRegion } from "../../components/RegionOverlay";
import type { AppState } from "@excalidraw/excalidraw/types";
import { tutorTabsForUnreadInk } from "../../lib/inkReading";
import type { TutorSeenState } from "../../lib/useTutorCanvasContext";
import { tutorTabsForAnnotation } from "./ocrTutorTabs";
import type { OcrAnnotation } from "./ocr-contract";
import type { ProspectRegion } from "./useOcr";

type Props = {
  annotations: readonly OcrAnnotation[];
  /**
   * Noch nicht eingelesene Regionen. Neu gebildet nach jedem fertigen Strich; sie
   * zeigen, was beim naechsten Lauf als EINE Einheit gelesen wuerde.
   */
  prospects: readonly ProspectRegion[];
  view: AppState;
  hoveredId: string | null;
  showEye: boolean;
  seenStateOf: (elementId: string) => TutorSeenState | null;
};

/**
 * Die Kaesten des OCR-Pfades — Projektauftrag 2, §6.C. **PAUSIERT.**
 *
 * Seit Auftrag 19 zeichnet diese Datei nicht mehr selbst. Positionierung, Auge,
 * Escape und Klick-daneben liegen in `components/RegionOverlay.tsx`, die auch der
 * Standardbau benutzt; hier bleibt genau der Teil, der OCR ist: welche Regionen
 * es gibt und was ihr Auge sagt.
 *
 * Erkannte und noch offene Regionen verhalten sich gleich und unterscheiden sich
 * nur im Strich und in dem, was ihr Auge sagt: die eine nennt Kategorie und
 * Engine, die andere „nicht gelesen".
 */
export function OcrOverlay({ annotations, prospects, view, hoveredId, showEye, seenStateOf }: Props) {
  const regions: OverlayRegion[] = [
    ...annotations.map((annotation) => ({
      key: annotation.id,
      variant: annotation.status,
      box: annotation.bbox,
      tabs: tutorTabsForAnnotation(annotation),
      resetKey: `${annotation.id}:${annotation.status}`,
      data: {
        "data-region": annotation.id,
        "data-status": annotation.status,
        "data-category": annotation.category,
      },
    })),
    /*
     * Vorschauen, die keine Annotation doppeln.
     *
     * Eine `stale` oder `failed` Region behaelt ihre Regions-ID, und weil ihre
     * Striche wieder Kandidaten sind, bildet `pendingClusters` fuer dieselben
     * Striche eine Vorschau mit DERSELBEN ID. Ungefiltert lagen dann zwei Kaesten
     * und zwei Augen exakt uebereinander — und React bekam zweimal denselben Key.
     */
    ...prospects
      .filter((region) => !annotations.some((annotation) => annotation.id === region.id))
      .map((region) => ({
        key: region.id,
        variant: "unread",
        box: region.bbox,
        tabs: tutorTabsForUnreadInk(),
        resetKey: region.id,
        data: { "data-prospect": region.id, "data-strokes": region.strokes },
      })),
  ];

  return (
    <RegionOverlay
      regions={regions}
      view={view}
      hoveredId={hoveredId}
      showEye={showEye}
      seenStateOf={seenStateOf}
    />
  );
}
