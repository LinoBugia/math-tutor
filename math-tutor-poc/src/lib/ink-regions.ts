/**
 * Handschrift zu Regionen buendeln — Geometrie, keine Erkennung.
 *
 * Diese Datei ist der aus `ocr-ink.ts` herausgeloeste Teil (Auftrag 19, §2). Sie
 * enthaelt genau das, was der Client auch **ohne** OCR braucht: wo Handschrift
 * liegt, was fachlich zu einer Einheit gehoert und ob sie sich veraendert hat.
 * Kein Netz, kein Raster, kein Dienst, kein Vertrag.
 *
 * Der Kern ist der Fingerabdruck. Er beschreibt die Ink INHALTLICH, also Geometrie
 * und Stil, aber ausdruecklich OHNE absolute Position. Daraus folgen zwei
 * Verhaltensweisen, die seit M2a gelten und hier unveraendert bleiben:
 *
 *   - Verschieben unveraenderter Ink aendert nur `x`/`y` -> Fingerabdruck bleibt
 *     gleich -> die Region ist dieselbe, ihr Kasten wandert einfach mit.
 *   - Umzeichnen, Skalieren, Umfaerben oder Loeschen aendert den Fingerabdruck
 *     -> genau diese Region gilt als veraendert, keine andere.
 *
 * Die Auswahl der Kandidaten laeuft ueber `tutorKindOf()` aus `tutorVisibility.ts`.
 * Das ist die einzige Selektionsgrenze fuer Tutor-Inhalte; hier wird sie benutzt,
 * nicht nachgebaut. Getippter Text und Formelbilder koennen dadurch gar nicht erst
 * in eine Ink-Region geraten.
 *
 * Der pausierte OCR-Pfad benutzt weiterhin genau diese Funktionen
 * (`features/ocr-paused/ocr-ink.ts` reicht sie durch). Zwei Buendelungen
 * nebeneinander waeren der sichere Weg dazu, dass das Auge etwas anderes zeigt
 * als der Tutor bekommt.
 */
import { getCommonBounds } from "@excalidraw/excalidraw";
import type { ExcalidrawImperativeAPI } from "@excalidraw/excalidraw/types";
import type { NonDeletedExcalidrawElement } from "@excalidraw/excalidraw/element/types";
import { hash32 } from "./hash32";
import { tutorKindOf } from "./tutorVisibility";

/**
 * Die Stellschrauben der Regionsbildung — bewusst an einer Stelle und benannt.
 *
 * Wortgleich uebernommen aus `OCR_TUNING` (M2a); die dort zusaetzlich enthaltenen
 * Werte `rasterScale` und `requestTimeoutMs` betreffen ausschliesslich den Weg zu
 * einem Dienst und sind deshalb im pausierten Bereich geblieben.
 */
export const INK_TUNING = {
  /**
   * Pufferzone um jeden Strich, ANTEILIG an seiner eigenen Groesse.
   *
   * Ein fester Abstand geht bei Handschrift nicht auf: wer gross schreibt, laesst
   * zwischen zwei Buchstaben desselben Wortes mehr Platz als jemand, der klein
   * schreibt — bei festem Wert zerfaellt grosse Schrift in lauter Einzelregionen.
   * Die Zone waechst deshalb mit dem Strich.
   *
   * Als Groessenmass dient die mittlere Kantenlaenge (Breite + Hoehe) / 2. Weder
   * Breite noch Hoehe allein taugen: ein Minuszeichen ist breit und flach, ein
   * Bruchstrich-Zaehler schmal und hoch — jedes einzelne Mass verschaetzt einen
   * der beiden Faelle grob.
   *
   * Beide Striche bringen ihre Zone mit; toleriert wird also rund die halbe
   * mittlere Kantenlaenge als Luecke. Die Richtung der Einstellung ist bewusst
   * grosszuegig: eine Region zu weit gefasst meldet etwas mehr Flaeche als
   * ungelesen, eine Region zu eng gefasst zerschneidet eine Rechnung mitten im
   * Ausdruck — und zaehlt sie dem Tutor als zwei getrennte Stellen.
   *
   * 0,65 ist nicht geschaetzt, sondern die Mitte eines gemessenen Plateaus. Auf einer
   * Testszene mit 159 handschriftaehnlichen Strichen in drei Schriftgroessen:
   *
   *   0,25 -> 13 Regionen    0,35..0,55 -> 10 Regionen (grosse Schrift zerfaellt)
   *   0,60..0,75 ->  7 Regionen (jeder Schriftblock haelt zusammen)
   *   0,80 ->  6            1,10 ->  5 Regionen (Fremdes wird eingesammelt)
   *
   * Zwischen 0,60 und 0,75 aendert sich nichts — dort liegt keine Luecke der Szene.
   * Deshalb die Mitte: von beiden Kanten gleich weit weg.
   */
  relativeGap: 0.65,
  /**
   * Untergrenze. Bei kleiner Schrift traegt der Anteil zu wenig: ein 50 Einheiten
   * hoher Strich braeuchte danach 32 — gemessen zerfiel eine handgeschriebene
   * Rechnung mit 12 in sechs Einzelregionen. Auch Punkte, Kommas und i-Tuepfel
   * haetten mit reiner Verhaeltnisrechnung fast keine Zone.
   */
  minGap: 28,
  /**
   * Obergrenze, damit ein sehr langer Strich nicht die halbe Flaeche einsammelt.
   * Ein Bruchstrich ueber eine ganze Zeile ist schnell 400 Einheiten breit — ohne
   * Deckel zoege der alles im Umkreis von 200 Einheiten mit herein.
   */
  maxGap: 140,
  /** Rand um die Ink herum, damit Strichenden nicht am Kastenrand kleben. */
  regionPadding: 10,
} as const;

export type InkStroke = {
  id: string;
  element: NonDeletedExcalidrawElement;
  fingerprint: string;
  /** [minX, minY, maxX, maxY] in Szenenkoordinaten. */
  bounds: readonly [number, number, number, number];
};

/**
 * Rechteck in Szenenkoordinaten.
 *
 * Strukturgleich zu `Bbox` aus dem eingefrorenen OCR-Vertrag — bewusst hier noch
 * einmal benannt, statt den Vertrag zu importieren: der Standardbau soll keine
 * Zeile OCR kennen, und ein Rechteck ist keine Vertragsangelegenheit.
 */
export type InkBox = { x: number; y: number; width: number; height: number };

// --- Fingerabdruck ---------------------------------------------------------------

/**
 * Inhaltlicher Fingerabdruck eines Freihand-Strichs.
 *
 * Enthalten: Punktfolge (relativ zum Element-Ursprung, also von Haus aus
 * verschiebungsunabhaengig), Strichbreite, Farbe, Deckkraft, Drehung.
 * NICHT enthalten: `x`, `y` — das ist der ganze Trick.
 */
export function strokeFingerprint(element: NonDeletedExcalidrawElement): string {
  const points = (element as { points?: readonly (readonly number[])[] }).points ?? [];
  const geometry = points.map((point) => `${point[0].toFixed(2)},${point[1].toFixed(2)}`).join(";");
  const style = [
    element.strokeWidth,
    element.strokeColor,
    element.opacity,
    element.angle.toFixed(4),
  ].join("|");
  return hash32(`ink1|${style}|${geometry}`);
}

/**
 * Fingerabdruck einer ganzen Region.
 *
 * Zwei Bestandteile, und beide sind noetig:
 *   - die Fingerabdruecke der einzelnen Striche, sortiert (die Zeichenreihenfolge
 *     darf keine Rolle spielen — sonst waere dieselbe Ink zweimal „verschieden"),
 *   - die Lage der Striche ZUEINANDER, gemessen ab der linken oberen Ecke der Region.
 *
 * Der zweite Teil ist der Unterschied zwischen „die ganze Notiz wurde verschoben"
 * und „ein Strich wurde innerhalb der Notiz verschoben". Das erste aendert am Inhalt
 * nichts. Das zweite ist eine andere Anordnung — ein Exponent, der zur Grundzahl
 * wird, steht fuer etwas anderes — und ist damit ein anderer Arbeitsstand.
 */
export function regionFingerprint(strokes: readonly InkStroke[]): string {
  const [minX, minY] = unionBounds(strokes);
  const parts = strokes
    .map(
      (stroke) =>
        `${stroke.fingerprint}@${(stroke.bounds[0] - minX).toFixed(1)},${(stroke.bounds[1] - minY).toFixed(1)}`,
    )
    .sort();
  return hash32(parts.join("+"));
}

/** Stabile Regions-ID aus den beteiligten Element-IDs. Gleiche Ink -> gleiche ID. */
export function regionIdFor(strokeIds: readonly string[]): string {
  return `reg_${hash32([...strokeIds].sort().join("+"))}`;
}

// --- Kandidaten ------------------------------------------------------------------

/**
 * Alle Freihand-Striche der Szene, jeweils mit Fingerabdruck und Huellbox.
 *
 * Der Filter ist `tutorKindOf(...) === "handwriting"` und nicht `type === "freedraw"`:
 * so bleibt die Elementauswahl an genau einer Stelle definiert.
 */
export function collectInkStrokes(api: ExcalidrawImperativeAPI): InkStroke[] {
  const strokes: InkStroke[] = [];
  for (const element of api.getSceneElements()) {
    if (tutorKindOf(element) !== "handwriting") continue;
    const [minX, minY, maxX, maxY] = getCommonBounds([element]);
    strokes.push({
      id: element.id,
      element,
      fingerprint: strokeFingerprint(element),
      bounds: [minX, minY, maxX, maxY],
    });
  }
  return strokes;
}

// --- Clustern --------------------------------------------------------------------

/**
 * Pufferzone eines einzelnen Strichs — waechst mit seiner Groesse, begrenzt nach
 * unten und oben. Zwei Striche gehoeren zusammen, wenn sich ihre Zonen beruehren;
 * jeder bringt also seine eigene mit.
 */
export function bufferOf(bounds: readonly [number, number, number, number]): number {
  const width = bounds[2] - bounds[0];
  const height = bounds[3] - bounds[1];
  const size = (width + height) / 2;
  return Math.min(INK_TUNING.maxGap, Math.max(INK_TUNING.minGap, size * INK_TUNING.relativeGap));
}

function zonesTouch(a: InkStroke, b: InkStroke): boolean {
  const gap = bufferOf(a.bounds) + bufferOf(b.bounds);
  return (
    a.bounds[0] - gap <= b.bounds[2] &&
    b.bounds[0] - gap <= a.bounds[2] &&
    a.bounds[1] - gap <= b.bounds[3] &&
    b.bounds[1] - gap <= a.bounds[3]
  );
}

/**
 * Fasst nahe beieinanderliegende Striche zu Regionen zusammen.
 *
 * Union-Find ueber alle Paare. Quadratisch in der Strichzahl und damit fuer eine
 * Skizzenflaeche voellig ausreichend; bei Tausenden Strichen waere ein Gitter noetig.
 */
export function clusterStrokes(strokes: readonly InkStroke[]): InkStroke[][] {
  const parent = strokes.map((_, index) => index);

  const find = (index: number): number => {
    let root = index;
    while (parent[root] !== root) root = parent[root];
    // Pfadverkuerzung, damit wiederholte Suchen flach bleiben.
    let cursor = index;
    while (parent[cursor] !== root) {
      const next = parent[cursor];
      parent[cursor] = root;
      cursor = next;
    }
    return root;
  };

  for (let a = 0; a < strokes.length; a++) {
    for (let b = a + 1; b < strokes.length; b++) {
      if (!zonesTouch(strokes[a], strokes[b])) continue;
      const rootA = find(a);
      const rootB = find(b);
      if (rootA !== rootB) parent[rootB] = rootA;
    }
  }

  const groups = new Map<number, InkStroke[]>();
  strokes.forEach((stroke, index) => {
    const root = find(index);
    const group = groups.get(root);
    if (group) group.push(stroke);
    else groups.set(root, [stroke]);
  });

  // Stabile Reihenfolge: oben links zuerst. Erleichtert das Lesen von Logs und Tests.
  return [...groups.values()].sort((left, right) => {
    const a = unionBounds(left);
    const b = unionBounds(right);
    return a[1] - b[1] || a[0] - b[0];
  });
}

/** Huellbox mehrerer Striche. */
export function unionBounds(
  strokes: readonly InkStroke[],
): readonly [number, number, number, number] {
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const stroke of strokes) {
    minX = Math.min(minX, stroke.bounds[0]);
    minY = Math.min(minY, stroke.bounds[1]);
    maxX = Math.max(maxX, stroke.bounds[2]);
    maxY = Math.max(maxY, stroke.bounds[3]);
  }
  return [minX, minY, maxX, maxY];
}

/**
 * Der sichtbare Kasten einer Region: Huellbox plus Rand.
 *
 * Eine Quelle fuer beide Ebenen — die ungelesene Ink des Standardbaus und die
 * Vorschau des pausierten OCR-Pfades. Zwei Rechnungen ergaeben zwei leicht
 * verschiedene Kaesten fuer dieselbe Ink.
 */
export function regionBoxOf(strokes: readonly InkStroke[]): InkBox {
  const [minX, minY, maxX, maxY] = unionBounds(strokes);
  return {
    x: minX - INK_TUNING.regionPadding,
    y: minY - INK_TUNING.regionPadding,
    width: maxX - minX + INK_TUNING.regionPadding * 2,
    height: maxY - minY + INK_TUNING.regionPadding * 2,
  };
}

/** Huellbox aus rohen Elementen — fuer das Nachfuehren bestehender Kaesten. */
export function boundsOfElements(
  elements: readonly NonDeletedExcalidrawElement[],
): readonly [number, number, number, number] | null {
  if (elements.length === 0) return null;
  const [minX, minY, maxX, maxY] = getCommonBounds(elements);
  return [minX, minY, maxX, maxY];
}
