/**
 * Die ungelesenen Ink-Regionen der Arbeitsflaeche — Auftrag 19, §4.2.
 *
 * Der Standardbau hat keinen Lesedienst und deshalb auch keine Annotationen. Was
 * bleibt, ist die ehrliche Haelfte: WO Handschrift liegt und WIE VIEL. Genau das
 * haelt dieser Hook — als Grundlage fuer die graue Region auf der Flaeche und
 * ihr Auge.
 *
 * Er ersetzt damit den Teil von `useOcr`, den der Standardbau wirklich braucht
 * (die Vorschau „was waere EINE Einheit"), und laesst alles weg, was einen Dienst
 * voraussetzt: Lauf, Zustand, Fehlerpfade, Bildvorschau, Statistik.
 *
 * **Dieselbe Buendelung wie der Tutorkontext.** `clusterStrokes()` ist die eine
 * Quelle; zwei Gruppierungen nebeneinander waeren der sichere Weg dazu, dass die
 * Flaeche etwas anderes zeigt als der Tutor bekommt.
 */
import { useCallback, useRef, useState } from "react";
import type { ExcalidrawImperativeAPI } from "@excalidraw/excalidraw/types";
import {
  clusterStrokes,
  collectInkStrokes,
  regionBoxOf,
  regionIdFor,
  type InkBox,
} from "./ink-regions";

/** Eine Handschrift-Region, so wie die Oberflaeche sie zeigt. */
export type InkRegion = {
  /** Dieselbe Regions-ID wie im Tutorkontext — das Auge kann denselben Zustand zeigen. */
  id: string;
  box: InkBox;
  strokes: number;
};

export type InkRegionView = {
  regions: readonly InkRegion[];
  /**
   * Neu bilden. Wird im Frame-Takt des Canvas gerufen; `withRegions = false`
   * waehrend eines laufenden Strichs, weil die Region dann mit jedem Punkt
   * waechst und der Rahmen unter dem Stift zappelte.
   */
  refresh: (withRegions?: boolean) => void;
  /**
   * Region an einer Szenenposition oder `null`. Bei Ueberlappung gewinnt die
   * kleinere Flaeche, sonst waere eine Region innerhalb einer groesseren nicht
   * mehr erreichbar.
   */
  regionAtScene: (x: number, y: number) => string | null;
};

/** Vergleichswert, damit ein unveraenderter Stand kein Rendering ausloest. */
function signatureOf(regions: readonly InkRegion[]): string {
  return regions
    .map(
      (region) =>
        `${region.id}:${region.box.x.toFixed(1)},${region.box.y.toFixed(1)},` +
        `${region.box.width.toFixed(1)},${region.box.height.toFixed(1)}`,
    )
    .join("|");
}

export function useInkRegions(api: ExcalidrawImperativeAPI | null): InkRegionView {
  const [regions, setRegions] = useState<readonly InkRegion[]>([]);
  /*
   * Zusaetzlich als Ref: `regionAtScene` wird aus einem `pointermove`-Listener
   * gerufen, der bewusst stabil bleibt. Ueber den State gelesen brauchte er bei
   * jeder Aenderung eine neue Identitaet — und der Listener muesste jedes Mal neu
   * gesetzt werden.
   */
  const current = useRef<readonly InkRegion[]>([]);
  const signature = useRef("");
  const apiRef = useRef(api);
  apiRef.current = api;

  const refresh = useCallback((withRegions = false) => {
    const excalidraw = apiRef.current;
    if (!excalidraw) return;

    // Waehrend eines Strichs gibt es nichts zu zeigen, was schon fertig waere.
    if (!withRegions) return;

    const next: InkRegion[] = clusterStrokes(collectInkStrokes(excalidraw)).map((cluster) => ({
      id: regionIdFor(cluster.map((stroke) => stroke.id)),
      box: regionBoxOf(cluster),
      strokes: cluster.length,
    }));

    const fingerprint = signatureOf(next);
    if (fingerprint === signature.current) return;
    signature.current = fingerprint;
    current.current = next;
    setRegions(next);
  }, []);

  const regionAtScene = useCallback((x: number, y: number): string | null => {
    let best: string | null = null;
    let bestArea = Infinity;

    for (const { id, box } of current.current) {
      if (x < box.x || x > box.x + box.width || y < box.y || y > box.y + box.height) continue;
      const area = box.width * box.height;
      if (area >= bestArea) continue;
      best = id;
      bestArea = area;
    }
    return best;
  }, []);

  return { regions, refresh, regionAtScene };
}
