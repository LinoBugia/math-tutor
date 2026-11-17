/**
 * Was das Auge an einer ERKANNTEN Region sagt. **PAUSIERT.**
 *
 * Wortgleich aus `tutorVisibility.ts` hierher gezogen (Auftrag 19, §2): die
 * Auswahlgrenze selbst bleibt dort und bleibt frei von OCR — was eine Annotation
 * bedeutet, ist Sache des Lesedienstes.
 *
 * Die Regel darin ist unveraendert die alte und die wichtigste: gesagt wird, was
 * der DIENST ueber die Region gesagt hat — nie, was darin steht. Auch eine
 * erkannte Region traegt in M2a keinen Inhalt.
 */
import type { TutorTab, TutorTextKey } from "../../lib/tutorVisibility";
import type { OcrAnnotation, OcrAnnotationStatus } from "./ocr-contract";

const OCR_STATUS_KEY: Record<OcrAnnotationStatus, TutorTextKey> = {
  pending: "eye.ocr.pending",
  detected: "eye.ocr.detected",
  stale: "eye.ocr.stale",
  failed: "eye.ocr.failed",
};

/**
 * Der Auge-Inhalt einer OCR-Annotation.
 *
 * Steht an einer Stelle und nicht in der Overlay-Ebene, damit beide Zugaenge —
 * Auge am Strich und Auge an der Region — nachweislich denselben Text zeigen.
 */
export function tutorTabsForAnnotation(annotation: OcrAnnotation): TutorTab[] {
  return [
    {
      id: "text",
      textKey: OCR_STATUS_KEY[annotation.status],
      detail: describeAnnotation(annotation),
    },
  ];
}

/** Was der Dienst ueber diese Region gesagt hat — nie, was darin steht. */
function describeAnnotation(annotation: OcrAnnotation): string | undefined {
  if (annotation.status === "failed") {
    return annotation.error ? `${annotation.error.code}: ${annotation.error.message}` : undefined;
  }
  if (annotation.status === "pending") return undefined;
  const engine = `${annotation.engine.name} ${annotation.engine.version}`;
  return `${annotation.category} · ${engine}${annotation.engine.mock ? " · mock" : ""}`;
}
