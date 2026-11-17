import { getCommonBounds, viewportCoordsToSceneCoords } from "@excalidraw/excalidraw";
import type { ExcalidrawImperativeAPI } from "@excalidraw/excalidraw/types";
import type { NonDeletedExcalidrawElement } from "@excalidraw/excalidraw/element/types";
import { readMathPayload, toAgentView } from "./math-notation";
import { tutorTabsForUnreadInk } from "./inkReading";

/**
 * Was der Tutor spaeter zu sehen bekommt — und was nicht.
 *
 * Sichtbar sind genau drei Sorten:
 *   - Text        (Excalidraws Textwerkzeug)
 *   - Handschrift (Stift/freedraw, als ungelesene Ink)
 *   - Formeln     (unsere Mathe-Bilder, erkennbar am customData)
 *
 * Alles andere — Rechtecke, Pfeile, Linien, eingefuegte Bilder — ist reine
 * Zeichnung und bleibt fuer den Tutor unsichtbar. Diese Liste ist die einzige
 * Stelle, an der das festgelegt wird; die Augen-Markierungen in der Werkzeugleiste
 * und am Element leiten sich daraus ab.
 */
export type TutorKind = "text" | "handwriting" | "formula";

/**
 * Texte, die selbst uebersetzt gehoeren — im Gegensatz zu Inhalten, die schon
 * fertig vorliegen. Alle betreffen Handschrift: sie hat keinen Inhalt, nur einen
 * Verarbeitungszustand.
 *
 * `eye.handwriting` ist der Standardfall und der einzige, den der Standardbau je
 * erzeugt. Die vier `eye.ocr.*`-Schluessel entstehen ausschliesslich im pausierten
 * OCR-Pfad (`features/ocr-paused/ocrTutorTabs.ts`); sie stehen hier, weil die
 * Sprachschicht ihre Uebersetzungen behaelt und der Reitertyp einer bleibt.
 */
export type TutorTextKey =
  | "eye.handwriting"
  | "eye.ocr.pending"
  | "eye.ocr.detected"
  | "eye.ocr.stale"
  | "eye.ocr.failed";

export type TutorTab = {
  /** Beschriftung kommt ueber diesen Schluessel aus der Sprachschicht. */
  id: "text" | "math";
  /** Fertiger Inhalt (LaTeX-Quelle oder Textinhalt). */
  text?: string;
  /** Alternativ ein Schluessel, wenn der Inhalt selbst uebersetzt gehoert. */
  textKey?: TutorTextKey;
  /**
   * Technische Zusatzzeile: Kategorie, Engine, Version, Fehlercode.
   * Bewusst unuebersetzt — das sind Bezeichner des Dienstes, keine Prosa.
   */
  detail?: string;
  /** LaTeX, das als gerenderte Mathematik gezeigt wird. Nur beim Mathe-Reiter. */
  latex?: string;
};

/**
 * Nachschlagen, was ueber die Handschrift eines Elements bekannt ist.
 *
 * Absichtlich als Funktion hereingereicht statt als Import: `tutorVisibility`
 * bleibt damit frei von jedem Lesedienst, und die Selektionsgrenze bleibt an
 * einer Stelle (Auftrag 2, §3.5), ohne dass ein zweites Sichtbarkeitssystem
 * entsteht. Ohne Lookup — der Standardfall seit Auftrag 19 — gilt die ehrliche
 * Vorgabe `tutorTabsForUnreadInk()`.
 */
export type InkTabsLookup = (elementId: string) => TutorTab[] | null;

export type TutorElement = {
  id: string;
  kind: TutorKind;
  element: NonDeletedExcalidrawElement;
  /**
   * Echte Huellbox in Szenenkoordinaten: [minX, minY, maxX, maxY].
   *
   * NICHT `x + width` verwenden. Bei Freihand-Strichen ist `x`/`y` der Startpunkt
   * und die Punkte koennen negativ davon abweichen — je nach Zugrichtung sass das
   * Auge dann irgendwo am Strich statt an dessen rechter oberer Ecke.
   * `getCommonBounds` ist Excalidraws eigener, exportierter Helfer dafuer.
   */
  bounds: readonly [number, number, number, number];
  tabs: TutorTab[];
};

/** Erkennt die Sorte — oder null, wenn der Tutor das Element nicht sieht. */
export function tutorKindOf(element: { type: string; customData?: unknown }): TutorKind | null {
  if (element.type === "text") return "text";
  if (element.type === "freedraw") return "handwriting";
  if (element.type === "image" && readMathPayload(element.customData)) return "formula";
  return null;
}

/**
 * Was im Auge steht.
 *
 * Der Reiter „Text" gibt es bei jeder Sorte — das ist bewusst: der Tutor bekommt
 * immer Text, und dieser Reiter zeigt genau den. Formeln haben zusaetzlich „Mathe"
 * mit der gerenderten Fassung derselben Quelle.
 */
function tabsFor(
  kind: TutorKind,
  element: NonDeletedExcalidrawElement,
  inkTabsFor?: InkTabsLookup,
): TutorTab[] {
  if (kind === "text") {
    const text = (element as { text?: string }).text ?? "";
    return [{ id: "text", text }];
  }

  if (kind === "formula") {
    const payload = readMathPayload(element.customData);
    const latex = payload?.latex ?? "";
    return [
      // Genau die Zeile, die spaeter uebertragen wird — inklusive Delimiter.
      { id: "text", text: payload ? toAgentView(payload).inline : latex },
      { id: "math", text: latex, latex },
    ];
  }

  /*
   * Handschrift: der Reiter zeigt den VERARBEITUNGSZUSTAND, nie einen Inhalt.
   * Ohne Lesedienst gibt es keine Transkription — ein erfundener Text stuende hier
   * sonst wie eine Tatsache und waere schlimmer als die ehrliche Luecke.
   */
  return inkTabsFor?.(element.id) ?? tutorTabsForUnreadInk();
}

/** Baut die Auge-Daten fuer ein Element. */
export function describeTutorElement(
  element: NonDeletedExcalidrawElement,
  inkTabsFor?: InkTabsLookup,
): TutorElement | null {
  const kind = tutorKindOf(element);
  if (!kind) return null;
  const [minX, minY, maxX, maxY] = getCommonBounds([element]);
  return {
    id: element.id,
    kind,
    element,
    bounds: [minX, minY, maxX, maxY],
    tabs: tabsFor(kind, element, inkTabsFor),
  };
}

/**
 * Oberstes tutor-sichtbares Element unter einer Bildschirmposition.
 * Rotation wird ignoriert — im PoC werden Elemente nicht gedreht.
 */
export function findTutorElementAtViewport(
  api: ExcalidrawImperativeAPI,
  clientX: number,
  clientY: number,
  inkTabsFor?: InkTabsLookup,
): TutorElement | null {
  const appState = api.getAppState();
  const { x, y } = viewportCoordsToSceneCoords({ clientX, clientY }, appState);
  const elements = api.getSceneElements();

  // Element in Bearbeitung ueberspringen: seine Masse aendern sich beim Tippen
  // laufend, das Auge wuerde mitzappeln.
  const editingId = appState.editingTextElement?.id;

  for (let index = elements.length - 1; index >= 0; index--) {
    const element = elements[index];
    if (!tutorKindOf(element) || element.id === editingId) continue;

    const [minX, minY, maxX, maxY] = getCommonBounds([element]);
    if (x >= minX && x <= maxX && y >= minY && y <= maxY) {
      return describeTutorElement(element, inkTabsFor);
    }
  }
  return null;
}
