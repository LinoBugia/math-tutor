/**
 * Der Erkennungszustand einer Region als Ink-Lesung. **PAUSIERT.**
 *
 * Wortgleich aus `useTutorCanvasContext.ts` hierher gezogen (Auftrag 19, §2).
 * Der Adapter dort kennt seit dem Umbau nur noch `InkReadingLookup`; welche
 * Auskunft dahintersteht, entscheidet der Aufrufer. Ohne OCR ist es `unreadInk`,
 * mit OCR diese Datei.
 */
import type { InkReading, InkReadingLookup } from "../../lib/inkReading";
import type { OcrAnnotation } from "./ocr-contract";

/**
 * Die Herkunftszeile einer erkannten Region.
 *
 * Wortgleich zu dem, was das Auge zeigt (`ocrTutorTabs.describeAnnotation`),
 * aber bewusst hier noch einmal gebildet statt dort exportiert: die Auge-Zeile
 * ist Oberflaeche und darf sich aendern, ohne den Tutorkontext mitzuziehen.
 */
function originOf(annotation: OcrAnnotation): string | undefined {
  if (annotation.status === "failed") return annotation.error?.code;
  if (annotation.status === "pending") return undefined;
  const engine = `${annotation.engine.name} ${annotation.engine.version}`;
  return `${annotation.category} · ${engine}${annotation.engine.mock ? " · mock" : ""}`;
}

/**
 * Welchen Erkennungszustand eine Region hat.
 *
 * Eine Region kann Striche aus mehreren Erkennungslaeufen enthalten — dann ist
 * ihr Zustand nicht einer, sondern mehrere. In dem Fall gilt sie als `unread`:
 * das ist die Aussage, die nichts behauptet, und sie ist damit immer wahr.
 * Alles andere waere eine Statusangabe, die fuer einen Teil der Striche falsch
 * ist.
 */
export function ocrInkReading(
  annotationForStroke: (elementId: string) => OcrAnnotation | null,
): InkReadingLookup {
  return (strokeIds): InkReading => {
    const annotations = new Set<OcrAnnotation>();
    for (const id of strokeIds) {
      const found = annotationForStroke(id);
      if (found) annotations.add(found);
    }
    if (annotations.size !== 1) return { state: "unread" };

    const [annotation] = [...annotations];
    const coversAll = strokeIds.every((id) => annotation.sourceStrokeIds.includes(id));
    if (!coversAll) return { state: "unread" };

    const detail = originOf(annotation);
    return detail ? { state: annotation.status, detail } : { state: annotation.status };
  };
}
