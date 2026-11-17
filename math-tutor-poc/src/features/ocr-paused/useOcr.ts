/**
 * Annotationsspeicher und Ablauf eines OCR-Laufs — Projektauftrag 2, §6.
 *
 * Hier laufen die drei Bausteine zusammen: `ocr-ink` sagt, WAS geschickt werden
 * muss, `ocr-raster` macht daraus ein Bild, `ocr-client` bringt es ueber die
 * Prozessgrenze. Dieses Modul haelt den Zustand dazwischen.
 *
 * Der Zustand liegt bewusst NUR im Arbeitsspeicher. Der Auftrag erlaubt das fuer
 * M2a ausdruecklich und verlangt vor einer echten Erkennung ein eigenes
 * Persistenz-Gate — Szene, Bilddateien, `customData` und Annotationen gehoeren
 * dann gemeinsam gespeichert, nicht stueckweise.
 *
 * Wichtig fuer die Szene: hier entsteht KEIN Excalidraw-Element. Annotationen sind
 * Overlay und Metadaten. Wuerden sie Szenenelemente, waeren sie beim naechsten Lauf
 * selbst wieder OCR-Eingabe (Auftrag §3.7).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import type { ExcalidrawImperativeAPI } from "@excalidraw/excalidraw/types";
import type { NonDeletedExcalidrawElement } from "@excalidraw/excalidraw/element/types";
import {
  OCR_CONTRACT,
  toSceneBbox,
  type Bbox,
  type DetectRequest,
  type OcrAnnotation,
  type OcrRegionRequest,
} from "./ocr-contract";
import {
  OCR_TUNING,
  clusterStrokes,
  collectInkStrokes,
  regionFingerprint,
  regionIdFor,
  unionBounds,
  type InkStroke,
} from "./ocr-ink";
import { rasterizeInkRegion } from "./ocr-raster";
import { OcrRequestError, detectRegions, getSimulation, setSimulation, type SimulationMode } from "./ocr-client";
import { awaitPendingCanvasEdit } from "../../lib/pendingCanvasEdit";

/**
 * Eine Annotation samt ihrer Verankerung.
 *
 * `offset` ist die Lage der Box RELATIV zur Huellbox ihrer Quell-Striche. Genau das
 * traegt Anforderung 10 aus dem Auftrag: verschiebt der Nutzer die Handschrift,
 * wird die Box neu abgeleitet — ohne Fingerabdruck-Aenderung und ohne Request.
 */
type AnnotationRecord = {
  annotation: OcrAnnotation;
  offset: { dx: number; dy: number; width: number; height: number };
};

/** Was der Dev-Inspektor ueber eine gesendete Region zeigt. */
export type RegionPreview = {
  regionId: string;
  sourceStrokeIds: string[];
  sceneBounds: Bbox;
  rasterWidth: number;
  rasterHeight: number;
  scale: number;
  bytes: number;
  /** Bleibt im Browser. Der Inspektor zeigt exakt das Bild, das gesendet wurde. */
  dataUrl: string;
  sentAt: string;
};

/**
 * Eine Region, die noch NICHT eingelesen ist — die Vorschau waehrend des Schreibens.
 *
 * Bewusst keine Annotation: sie traegt keinen Zustand, keine Engine und kein Auge.
 * Sie sagt nur, was beim naechsten Lauf als EINE Einheit gelesen wuerde. Genau
 * deshalb kommt sie aus derselben Funktion wie der Lauf (`pendingClusters`).
 */
export type ProspectRegion = {
  id: string;
  bbox: Bbox;
  strokes: number;
};

export type OcrStats = {
  /** Wie oft „OCR ausfuehren" gedrueckt wurde. */
  runs: number;
  /** Wie viele HTTP-Anfragen daraus wurden. Kein Delta -> kein Request -> kein Zaehler. */
  requests: number;
  regionsSent: number;
};

export type OcrOutcome =
  | { kind: "never" }
  | { kind: "idle" }
  | { kind: "done"; regions: number; detections: number }
  | { kind: "failed"; code: string; message: string };

export type OcrController = {
  annotations: OcrAnnotation[];
  /** Noch nicht eingelesene Regionen — die Vorschau. */
  prospects: ProspectRegion[];
  run: () => Promise<void>;
  running: boolean;
  outcome: OcrOutcome;
  previews: RegionPreview[];
  stats: OcrStats;
  /**
   * Vom Canvas aufgerufen, wenn sich die Szene bewegt hat.
   * `withProspects` nur, wenn gerade kein Zeiger gedrueckt ist — waehrend eines
   * Strichs waere die Vorschau ohnehin unfertig und wuerde nur flackern.
   */
  syncFromScene: (withProspects?: boolean) => void;
  /** Annotation zu einem Strich — Grundlage fuer das Auge. Stabil ueber Renderings. */
  annotationForStroke: (elementId: string) => OcrAnnotation | null;
  /**
   * Region an einer Szenenposition — erkannte oder noch offene. Steuert, welcher
   * Kasten samt Auge sichtbar wird. Gibt die Regions-ID zurueck oder null.
   */
  regionAtScene: (x: number, y: number) => string | null;
};

const SESSION_ID = `dev_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;

/**
 * Die Cluster, die ein Lauf JETZT senden wuerde.
 *
 * Eine Quelle fuer beides: den Lauf selbst und die Vorschau waehrend des
 * Schreibens. Zwei getrennte Rechnungen waeren die schlechteste Loesung — eine
 * Vorschau, die etwas anderes zeigt als der Lauf tut, ist irrefuehrender als gar
 * keine.
 *
 * Schmutzig sind Striche ohne gueltige Erkennung: neu gezeichnete, solche einer
 * `stale` gewordenen Annotation und solche eines Fehlversuchs. Alles, was zu einer
 * `detected`-Annotation mit passendem Fingerabdruck gehoert, ist sauber — daher
 * laeuft ein zweiter Lauf ohne Aenderung ohne Request.
 *
 * Geclustert wird ueber ALLE Striche, nicht nur ueber die schmutzigen — und ein
 * betroffenes Cluster geht VOLLSTAENDIG hinaus, inklusive der bereits erkannten
 * Striche darin. Der Grund ist inhaltlich: schickte man nur den neuen Strich,
 * bekaeme die Erkennung einen Ausschnitt mitten aus einem Wort oder einer Formel.
 * Ein nachtraeglich gesetzter Bruchstrich, ein Exponent, ein Vorzeichen — das ergibt
 * einzeln gelesen etwas anderes als im Zusammenhang. Der Preis ist, dass eine
 * kleine Aenderung ihre ganze Region neu kostet; das ist genau der Zusammenhang,
 * den eine Erkennung braucht.
 */
function pendingClusters(
  strokes: readonly InkStroke[],
  records: ReadonlyMap<string, AnnotationRecord>,
): InkStroke[][] {
  const clean = new Set<string>();
  for (const record of records.values()) {
    if (record.annotation.status !== "detected") continue;
    for (const strokeId of record.annotation.sourceStrokeIds) clean.add(strokeId);
  }
  return clusterStrokes(strokes).filter((cluster) =>
    cluster.some((stroke) => !clean.has(stroke.id)),
  );
}

/** Vergleichswert, um ueberfluessige Renderings zu vermeiden. */
function signatureOf(annotations: readonly OcrAnnotation[]): string {
  return annotations
    .map(
      (annotation) =>
        `${annotation.id}:${annotation.status}:${annotation.category}:` +
        `${annotation.bbox.x.toFixed(1)},${annotation.bbox.y.toFixed(1)},` +
        `${annotation.bbox.width.toFixed(1)},${annotation.bbox.height.toFixed(1)}`,
    )
    .join("|");
}

export function useOcr(api: ExcalidrawImperativeAPI | null): OcrController {
  const records = useRef(new Map<string, AnnotationRecord>());
  const runningRef = useRef(false);

  const [annotations, setAnnotations] = useState<OcrAnnotation[]>([]);
  const [prospects, setProspects] = useState<ProspectRegion[]>([]);
  const [running, setRunning] = useState(false);
  const [outcome, setOutcome] = useState<OcrOutcome>({ kind: "never" });
  const [previews, setPreviews] = useState<RegionPreview[]>([]);
  const [stats, setStats] = useState<OcrStats>({ runs: 0, requests: 0, regionsSent: 0 });

  const signature = useRef("");
  const prospectSignature = useRef("");
  /** Fuer die Trefferpruefung: sie muss stabil sein und darf nicht neu gebunden werden. */
  const prospectsRef = useRef<ProspectRegion[]>([]);

  /**
   * Bestand gegen die Szene pruefen und Boxen nachfuehren.
   *
   * Drei Faelle, und nur diese drei:
   *   - alle Quell-Striche weg  -> Annotation faellt weg, es gibt nichts mehr zu zeigen
   *   - Fingerabdruck abweichend -> `stale`, also „Quelle geaendert"
   *   - sonst                    -> Box aus der aktuellen Huellbox neu ableiten
   */
  const revalidate = useCallback((strokes: readonly InkStroke[]): OcrAnnotation[] => {
    const byId = new Map(strokes.map((stroke) => [stroke.id, stroke]));
    const derived: OcrAnnotation[] = [];

    for (const [id, record] of [...records.current]) {
      const living = record.annotation.sourceStrokeIds
        .map((strokeId) => byId.get(strokeId))
        .filter((stroke): stroke is InkStroke => Boolean(stroke));

      if (living.length === 0) {
        records.current.delete(id);
        continue;
      }

      const fingerprint = regionFingerprint(living);
      const changed = fingerprint !== record.annotation.inkFingerprint;

      // `pending` nicht ueberschreiben: die Anfrage laeuft noch, ihr Ergebnis
      // entscheidet gleich selbst — und prueft dabei erneut gegen die Szene.
      const status =
        record.annotation.status === "pending"
          ? "pending"
          : changed
            ? "stale"
            : record.annotation.status;

      const [minX, minY, maxX, maxY] = unionBounds(living);

      /*
       * Zwei Arten, den Kasten zu setzen — und die Unterscheidung ist wichtig:
       *
       * `detected` behaelt die Box, die der Dienst geliefert hat, und haengt sie
       * an die linke obere Ecke der Quell-Ink. Verschiebt man die Handschrift,
       * wandert die Box exakt mit.
       *
       * Alles andere leitet sich aus der Ink ab, die JETZT da ist. Sonst bleibt
       * nach dem Wegwischen eines Strichs ein Kasten in der alten Groesse ueber
       * leerer Flaeche stehen — die Erkennung gilt ja gerade nicht mehr.
       */
      const bbox =
        status === "detected"
          ? {
              x: minX + record.offset.dx,
              y: minY + record.offset.dy,
              width: record.offset.width,
              height: record.offset.height,
            }
          : {
              x: minX - OCR_TUNING.regionPadding,
              y: minY - OCR_TUNING.regionPadding,
              width: maxX - minX + OCR_TUNING.regionPadding * 2,
              height: maxY - minY + OCR_TUNING.regionPadding * 2,
            };

      const next: OcrAnnotation = { ...record.annotation, status, bbox };

      records.current.set(id, { ...record, annotation: next });
      derived.push(next);
    }

    return derived;
  }, []);

  const publish = useCallback((derived: OcrAnnotation[]) => {
    const next = signatureOf(derived);
    if (next === signature.current) return;
    signature.current = next;
    setAnnotations(derived);
  }, []);

  const publishProspects = useCallback((clusters: readonly InkStroke[][]) => {
    const next: ProspectRegion[] = clusters.map((cluster) => {
      const [minX, minY, maxX, maxY] = unionBounds(cluster);
      return {
        id: regionIdFor(cluster.map((stroke) => stroke.id)),
        strokes: cluster.length,
        bbox: {
          x: minX - OCR_TUNING.regionPadding,
          y: minY - OCR_TUNING.regionPadding,
          width: maxX - minX + OCR_TUNING.regionPadding * 2,
          height: maxY - minY + OCR_TUNING.regionPadding * 2,
        },
      };
    });

    const fingerprint = next
      .map((region) => `${region.id}:${region.bbox.x.toFixed(1)},${region.bbox.y.toFixed(1)},${region.bbox.width.toFixed(1)},${region.bbox.height.toFixed(1)}`)
      .join("|");
    if (fingerprint === prospectSignature.current) return;
    prospectSignature.current = fingerprint;
    prospectsRef.current = next;
    setProspects(next);
  }, []);

  /**
   * Bestand nachfuehren und — auf Wunsch — die Vorschau neu bilden.
   *
   * Beides in EINEM Durchgang, weil beide dieselben Fingerabdruecke brauchen.
   * Getrennt aufgerufen wuerde jeder Strich der Szene zweimal gehasht.
   */
  const syncFromScene = useCallback(
    (withProspects = false) => {
      if (!api) return;

      // Weder Annotationen noch Vorschau: nichts zu tun — der haeufigste Fall.
      if (records.current.size === 0 && !withProspects) {
        publish([]);
        return;
      }

      const strokes = collectInkStrokes(api);
      publish(records.current.size > 0 ? revalidate(strokes) : []);
      if (withProspects) publishProspects(pendingClusters(strokes, records.current));
    },
    [api, publish, publishProspects, revalidate],
  );

  const run = useCallback(async () => {
    if (!api || runningRef.current) return;
    runningRef.current = true;
    setRunning(true);
    setStats((previous) => ({ ...previous, runs: previous.runs + 1 }));

    try {
      // Ein gerade laufender Formel-Commit landet erst nach seiner Rasterung in
      // der Szene (siehe pendingCanvasEdit.ts). Ohne diese Wartemarke koennte ein
      // Klick auf „OCR ausführen" mitten in diesem Fenster lesen — die Formel
      // waere fuer diesen Lauf unsichtbar, obwohl sie laengst getippt ist.
      await awaitPendingCanvasEdit();
      const strokes = collectInkStrokes(api);
      publish(revalidate(strokes));

      const clusters = pendingClusters(strokes, records.current);

      if (clusters.length === 0) {
        setOutcome({ kind: "idle" });
        return;
      }
      const regions: OcrRegionRequest[] = [];
      const sentPreviews: RegionPreview[] = [];
      const anchors = new Map<string, { origin: readonly [number, number]; sceneBounds: Bbox; scale: number; strokeIds: string[]; fingerprint: string }>();

      for (const cluster of clusters) {
        const strokeIds = cluster.map((stroke) => stroke.id);
        const regionId = regionIdFor(strokeIds);
        const fingerprint = regionFingerprint(cluster);
        const rastered = await rasterizeInkRegion(cluster.map((stroke) => stroke.element));
        const [minX, minY] = unionBounds(cluster);

        regions.push({
          regionId,
          sourceStrokeIds: strokeIds,
          inkFingerprint: fingerprint,
          sceneBounds: rastered.sceneBounds,
          raster: rastered.raster,
        });
        anchors.set(regionId, {
          origin: [minX, minY],
          sceneBounds: rastered.sceneBounds,
          scale: rastered.raster.scale,
          strokeIds,
          fingerprint,
        });
        sentPreviews.push({
          regionId,
          sourceStrokeIds: strokeIds,
          sceneBounds: rastered.sceneBounds,
          rasterWidth: rastered.raster.width,
          rasterHeight: rastered.raster.height,
          scale: rastered.raster.scale,
          bytes: Math.round((rastered.raster.base64.length * 3) / 4),
          dataUrl: rastered.dataUrl,
          sentAt: new Date().toISOString(),
        });
      }

      // Alte Annotationen, deren Striche jetzt in einer neuen Region stecken,
      // weichen. Sonst lieferte derselbe Strich zwei Boxen.
      const claimed = new Set(regions.flatMap((region) => region.sourceStrokeIds));
      for (const [id, record] of [...records.current]) {
        if (record.annotation.sourceStrokeIds.some((strokeId) => claimed.has(strokeId))) {
          records.current.delete(id);
        }
      }

      const createdAt = new Date().toISOString();
      const pendingEngine = { name: "pending", version: "-", mock: true };
      for (const region of regions) {
        const anchor = anchors.get(region.regionId);
        if (!anchor) continue;
        records.current.set(region.regionId, {
          annotation: {
            id: region.regionId,
            sourceStrokeIds: region.sourceStrokeIds,
            inkFingerprint: region.inkFingerprint,
            bbox: region.sceneBounds,
            category: "unknown",
            status: "pending",
            engine: pendingEngine,
            createdAt,
          },
          offset: {
            dx: region.sceneBounds.x - anchor.origin[0],
            dy: region.sceneBounds.y - anchor.origin[1],
            width: region.sceneBounds.width,
            height: region.sceneBounds.height,
          },
        });
      }
      publish(revalidate(strokes));
      setPreviews(sentPreviews);
      setStats((previous) => ({
        ...previous,
        requests: previous.requests + 1,
        regionsSent: previous.regionsSent + regions.length,
      }));

      const request: DetectRequest = { contract: OCR_CONTRACT, sessionId: SESSION_ID, regions };

      let failure: { code: string; message: string } | null = null;
      let detectedCount = 0;

      try {
        const response = await detectRegions(request);
        const errorsByRegion = new Map((response.errors ?? []).map((error) => [error.regionId, error]));

        for (const region of regions) {
          const anchor = anchors.get(region.regionId);
          const record = records.current.get(region.regionId);
          if (!anchor || !record) continue;

          const detection = response.detections.find((item) => item.regionId === region.regionId);
          const error = errorsByRegion.get(region.regionId);

          if (!detection) {
            records.current.set(region.regionId, {
              ...record,
              annotation: {
                ...record.annotation,
                status: "failed",
                engine: response.engine,
                error: error ?? { code: "no_detection", message: "Der Dienst lieferte keine Box zu dieser Region." },
              },
            });
            continue;
          }

          const bbox = toSceneBbox(detection.bboxInRegion, anchor.sceneBounds, anchor.scale);
          detectedCount += 1;
          records.current.set(region.regionId, {
            annotation: {
              id: region.regionId,
              sourceStrokeIds: anchor.strokeIds,
              inkFingerprint: anchor.fingerprint,
              bbox,
              category: detection.category,
              status: "detected",
              detectionId: detection.detectionId,
              engine: response.engine,
              createdAt,
            },
            offset: {
              dx: bbox.x - anchor.origin[0],
              dy: bbox.y - anchor.origin[1],
              width: bbox.width,
              height: bbox.height,
            },
          });
        }
        setOutcome({ kind: "done", regions: regions.length, detections: detectedCount });
      } catch (caught) {
        /*
         * Fehlerpfad (Auftrag §5.2): NICHTS wird faelschlich `detected`. Die
         * betroffenen Regionen stehen auf `failed` und sind damit im naechsten Lauf
         * wieder Kandidaten — ohne Zutun des Nutzers ausser „nochmal ausfuehren".
         */
        failure =
          caught instanceof OcrRequestError
            ? { code: caught.code, message: caught.message }
            : { code: "unexpected", message: caught instanceof Error ? caught.message : String(caught) };

        for (const region of regions) {
          const record = records.current.get(region.regionId);
          if (!record) continue;
          records.current.set(region.regionId, {
            ...record,
            annotation: { ...record.annotation, status: "failed", error: failure },
          });
        }
        setOutcome({ kind: "failed", ...failure });
      }

    } catch (caught) {
      setOutcome({
        kind: "failed",
        code: "client_error",
        message: caught instanceof Error ? caught.message : String(caught),
      });
    } finally {
      runningRef.current = false;
      setRunning(false);

      /*
       * Nach dem Lauf erneut gegen die Szene pruefen — aus zwei Gruenden:
       * hat sich die Ink waehrend der Anfrage geaendert, gilt das Ergebnis nicht
       * mehr und die Annotation faellt auf `stale`. Und die Vorschau muss stimmen:
       * was erkannt wurde, ist keine offene Region mehr.
       */
      if (api) {
        const settled = collectInkStrokes(api);
        publish(revalidate(settled));
        publishProspects(pendingClusters(settled, records.current));
      }
    }
  }, [api, publish, publishProspects, revalidate]);

  const annotationForStroke = useCallback((elementId: string): OcrAnnotation | null => {
    for (const record of records.current.values()) {
      if (record.annotation.sourceStrokeIds.includes(elementId)) return record.annotation;
    }
    return null;
  }, []);

  /**
   * Region an einer Szenenposition — Grundlage dafuer, dass Kasten und Auge nur
   * beim Ueberfahren erscheinen. Erkannte und noch offene Regionen zaehlen gleich.
   * Bei Ueberlappung gewinnt die kleinere Flaeche, sonst waere eine Region innerhalb
   * einer groesseren nicht mehr erreichbar.
   */
  const regionAtScene = useCallback((x: number, y: number): string | null => {
    let best: string | null = null;
    let bestArea = Infinity;

    const consider = (id: string, bbox: Bbox) => {
      if (x < bbox.x || x > bbox.x + bbox.width || y < bbox.y || y > bbox.y + bbox.height) return;
      const area = bbox.width * bbox.height;
      if (area >= bestArea) return;
      best = id;
      bestArea = area;
    };

    for (const { annotation } of records.current.values()) consider(annotation.id, annotation.bbox);
    for (const region of prospectsRef.current) consider(region.id, region.bbox);
    return best;
  }, []);

  // Dev-Zugriff fuer die Testskripte: Zaehler, Bestand und die Fehlersimulation.
  // Nur im Dev-Server; im Produktionsbuild existiert das nicht.
  useEffect(() => {
    if (!import.meta.env.DEV) return;
    (window as unknown as { __ocr: unknown }).__ocr = {
      stats,
      annotations,
      prospects,
      previews,
      sessionId: SESSION_ID,
      simulate: (mode: SimulationMode) => setSimulation(mode),
      simulation: getSimulation(),
      run,
    };
  }, [stats, annotations, prospects, previews, run]);

  return {
    annotations,
    prospects,
    run,
    running,
    outcome,
    previews,
    stats,
    syncFromScene,
    annotationForStroke,
    regionAtScene,
  };
}

/** Nur fuer die Dev-Vorschau: welche Elementarten stecken in einer Region. */
export function describeRegionContent(
  api: ExcalidrawImperativeAPI,
  strokeIds: readonly string[],
): { freedraw: number; other: number } {
  const ids = new Set(strokeIds);
  let freedraw = 0;
  let other = 0;
  for (const element of api.getSceneElements() as readonly NonDeletedExcalidrawElement[]) {
    if (!ids.has(element.id)) continue;
    if (element.type === "freedraw") freedraw += 1;
    else other += 1;
  }
  return { freedraw, other };
}
