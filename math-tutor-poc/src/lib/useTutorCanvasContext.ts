/**
 * Die Verbindung zwischen echtem Canvas und Tutor-Kontext — Auftrag 12, §4.A/B.
 *
 * Bis hierher fehlte genau dieses Stueck: `tutorContextCache` konnte dirty werden
 * und eine Pipeline ausliefern, aber niemand rief `markCanvasDirty()`, und die
 * Pipeline lieferte einen Mock-Text. Beides passiert jetzt hier — und nur hier.
 *
 * ```text
 * Excalidraw-Szene
 *   → tutorVisibility.ts / ink-regions.ts  (die bestehenden Auswahlgrenzen)
 *   → InkReadingLookup                     (was ueber eine Ink-Region bekannt ist)
 *   → TutorSceneItem[]                     (fachliche Zwischenrepraesentation)
 *   → sceneFingerprint()  ungleich?        → markCanvasDirty()
 *   → renderCanvasMarkdown()               → setCanvasPipeline()
 * ```
 *
 * **Es entsteht keine zweite Sichtbarkeitslogik.** Welche Elemente der Tutor
 * sieht, entscheidet weiterhin `tutorKindOf()`; wie Handschrift zu Regionen
 * wird, entscheidet weiterhin `clusterStrokes()`. Dieses Modul uebersetzt nur.
 *
 * Seit Auftrag 19 kommt der Kenntnisstand ueber eine Ink-Region als
 * `InkReadingLookup` herein. Vorgabe ist `unreadInk` — ohne Lesedienst ist jede
 * Region ungelesen, und genau das steht dann auch im Tutorkontext. Ein
 * spaeterer Lesedienst reicht hier eine eigene Auskunft herein; an dieser Datei
 * aendert sich dafuer nichts.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { getCommonBounds } from "@excalidraw/excalidraw";
import type { ExcalidrawImperativeAPI } from "@excalidraw/excalidraw/types";
import type { NonDeletedExcalidrawElement } from "@excalidraw/excalidraw/element/types";
import { readMathPayload, toAgentView } from "./math-notation";
import { tutorKindOf } from "./tutorVisibility";
import { clusterStrokes, collectInkStrokes, regionFingerprint, regionIdFor, unionBounds } from "./ink-regions";
import { unreadInk, type InkReadingLookup } from "./inkReading";
import {
  itemFingerprint,
  renderCanvasMarkdown,
  sceneFingerprint,
  type TutorScene,
  type TutorSceneItem,
} from "./tutor-scene";
import { tutorContextCache } from "./tutor-context-cache";
import { awaitPendingCanvasEdit } from "./pendingCanvasEdit";

/**
 * Die fachliche Szene aus dem aktuellen Canvas — synchron und vollstaendig.
 *
 * Synchron ist wichtig: die Pipeline ruft das als Erstes und ohne `await`, damit
 * der Stand feststeht, bevor irgendetwas anderes ihn aendern kann (Auftrag §4.B,
 * „konsistenter Snapshot").
 */
export function readTutorScene(
  api: ExcalidrawImperativeAPI,
  inkReading: InkReadingLookup = unreadInk,
): TutorScene {
  const items: TutorSceneItem[] = [];

  for (const element of api.getSceneElements() as readonly NonDeletedExcalidrawElement[]) {
    const kind = tutorKindOf(element);
    if (kind === "text") {
      const [minX, minY, maxX, maxY] = getCommonBounds([element]);
      items.push({
        kind: "text",
        id: element.id,
        bounds: [minX, minY, maxX, maxY],
        // Verlustfrei: der Inhalt wird uebernommen, nicht gekuerzt und nicht umgeschrieben.
        text: (element as { text?: string }).text ?? "",
      });
      continue;
    }
    if (kind === "formula") {
      const payload = readMathPayload(element.customData);
      if (!payload) continue;
      const [minX, minY, maxX, maxY] = getCommonBounds([element]);
      items.push({
        kind: "formula",
        id: element.id,
        bounds: [minX, minY, maxX, maxY],
        // Ausschliesslich aus dem bereits kanonischen customData.latex —
        // kein Rasterbild, keine Erkennung, keine zweite Kanonisierung.
        latex: payload.latex,
        inline: toAgentView(payload).inline,
      });
    }
    // `handwriting` wird nicht strichweise aufgenommen: Handschrift ist
    // regionsweise zu lesen, und die Regionen entstehen unten.
  }

  /*
   * Handschrift: dieselbe Buendelung, die auch die Overlay-Ebene benutzt — und,
   * wenn er wieder laeuft, der pausierte Lesedienst. Zwei Gruppierungen
   * nebeneinander waeren der sichere Weg dazu, dass das Auge etwas anderes zeigt
   * als der Tutor bekommt.
   */
  for (const cluster of clusterStrokes(collectInkStrokes(api))) {
    const strokeIds = cluster.map((stroke) => stroke.id);
    const [minX, minY, maxX, maxY] = unionBounds(cluster);
    const { state, detail } = inkReading(strokeIds);
    items.push({
      kind: "ink",
      id: regionIdFor(strokeIds),
      bounds: [minX, minY, maxX, maxY],
      strokes: cluster.length,
      state,
      contentFingerprint: regionFingerprint(cluster),
      ...(detail ? { detail } : {}),
    });
  }

  return { items };
}

/** Der leere Anfangsstand — derselbe Text, den ein leeres Blatt spaeter liefert. */
const EMPTY_SCENE: TutorScene = { items: [] };
const EMPTY_CANVAS = renderCanvasMarkdown(EMPTY_SCENE);

/**
 * Der Bezugspunkt beim Start.
 *
 * Die App startet ohne Persistenz mit einem leeren Blatt (M1 §6, M2a §9) — der
 * Anfangsstand steht damit fest und muss nicht erst beobachtet werden. Das ist
 * kein Detail: waere der Bezugspunkt „was ich beim ersten Mal sehe", ginge genau
 * die erste Aenderung verloren, weil sie zugleich die erste Beobachtung waere.
 *
 * Kommt spaeter eine Szenenpersistenz dazu, ist das die eine Zeile, die
 * mitziehen muss: dann ist der Anfangsstand die geladene Szene.
 */
const EMPTY_FINGERPRINT = sceneFingerprint(EMPTY_SCENE);

/**
 * Ob der Tutor ein bestimmtes Element schon bekommen hat.
 *
 * Es gibt genau zwei ehrliche Antworten. `seen` heisst: dieses Element stand in
 * der Zusammenfassung, die zuletzt wirklich beim Tutor angekommen ist. `unseen`
 * heisst alles andere — neu, geaendert oder verschoben seit dieser Zustellung.
 *
 * Ein Element aus einer vorbereiteten, aber nie zugestellten Revision bleibt
 * `unseen`. Vorbereitet ist nicht angekommen, und eine Anzeige, die das
 * verwischt, waere schlimmer als gar keine.
 *
 * **Es heisst „gesehen", nicht „verstanden".** Mehr weiss der Client nicht.
 */
export type TutorSeenState = "seen" | "unseen";

export type TutorCanvasContext = {
  /**
   * Prueft den Canvas gegen den zuletzt vermerkten Stand und markiert bei
   * fachlicher Abweichung dirty. Stabil ueber Renderings.
   */
  evaluate: () => void;
  /**
   * Hat der Tutor dieses Element? `null` fuer alles, was er ohnehin nicht sieht.
   *
   * Bewusst eine Nachschlagefunktion und keine Liste: die Antwort wird an genau
   * einer Stelle gebraucht — im Auge, und das steht immer nur an einem Element.
   */
  seenStateOf: (elementId: string) => TutorSeenState | null;
};

/**
 * Haengt den echten Canvas an `tutorContextCache`.
 *
 * Der Aufrufer entscheidet, WANN geprueft wird — und das ist eine
 * Leistungsfrage: `onChange` feuert bei jeder Zeigerbewegung, und waehrend eines
 * Strichs waechst die Ink mit jedem Punkt. Deshalb prueft `App` nur in seinem
 * ohnehin vorhandenen Frame-Takt und nur bei losgelassenem Zeiger. Mehrere
 * Aenderungen vor dem naechsten Senden fallen dadurch — und durch die Semantik
 * des Caches — zu genau einer auszuliefernden Revision zusammen.
 */
export function useTutorCanvasContext(
  api: ExcalidrawImperativeAPI | null,
  inkReading: InkReadingLookup = unreadInk,
): TutorCanvasContext {
  const apiRef = useRef(api);
  apiRef.current = api;
  const inkReadingRef = useRef(inkReading);
  inkReadingRef.current = inkReading;

  /**
   * Der zuletzt vermerkte fachliche Stand.
   *
   * Verglichen wird gegen das, was zuletzt GESEHEN wurde, nicht gegen das, was
   * zuletzt zugestellt wurde. Der Unterschied faellt beim Zurueckaendern auf:
   * wer eine Zeile schreibt und wieder loescht, hat zweimal etwas veraendert —
   * beide Male zu Recht dirty, denn zwischendurch stand etwas anderes auf dem
   * Blatt. Ob daraus eine oder zwei Revisionen werden, entscheidet allein das
   * Senden.
   */
  const lastFingerprint = useRef<string>(EMPTY_FINGERPRINT);

  /**
   * Was eine laufende Vorbereitung ausliefern WUERDE, und was zuletzt wirklich
   * beim Tutor ANGEKOMMEN ist.
   *
   * Zwei Karten, weil das zwei verschiedene Dinge sind. Die Pipeline liest ihren
   * Snapshot beim Senden; ob er ankommt, entscheidet sich erst, wenn das Tool
   * ihn abholt. Erst dann wird aus `prepared` ein `delivered`.
   */
  const prepared = useRef(new Map<string, string>());
  const delivered = useRef(new Map<string, string>());

  /**
   * Der Zustand je Element als React-State — nicht als Ref.
   *
   * Das Auge liest ihn beim Rendern; als Ref wuerde es die Aenderung erst beim
   * naechsten zufaelligen Rendern mitbekommen, und ein Auge, das nach dem Senden
   * noch „nicht gesehen" sagt, waere genau die Verwirrung, die es aufloesen soll.
   */
  const [seen, setSeen] = useState<ReadonlyMap<string, TutorSeenState>>(() => new Map());
  const seenSignature = useRef("");

  const publishSeen = useCallback((scene: TutorScene) => {
    const next = new Map<string, TutorSeenState>(
      scene.items.map((item) => [
        item.id,
        delivered.current.get(item.id) === itemFingerprint(item) ? "seen" : "unseen",
      ]),
    );
    const signature = [...next].map(([id, state]) => `${id}:${state}`).join("|");
    if (signature === seenSignature.current) return;
    seenSignature.current = signature;
    setSeen(next);
  }, []);

  const seenStateOf = useCallback(
    (elementId: string): TutorSeenState | null => seen.get(elementId) ?? null,
    [seen],
  );

  const evaluate = useCallback(() => {
    const current = apiRef.current;
    if (!current) return;

    const scene = readTutorScene(current, inkReadingRef.current);
    publishSeen(scene);

    const fingerprint = sceneFingerprint(scene);
    if (fingerprint === lastFingerprint.current) return;

    lastFingerprint.current = fingerprint;
    tutorContextCache.markCanvasDirty();
  }, [publishSeen]);

  /*
   * Der Cache sagt, wann eine Revision wirklich zugestellt ist: sein Zustand geht
   * auf `ready` und die Revision waechst. Genau dann — und nur dann — wird aus
   * dem vorbereiteten Snapshot der zugestellte.
   */
  useEffect(() => {
    let letzteRevision = tutorContextCache.getCurrent().context_revision;
    return tutorContextCache.subscribe((view) => {
      if (view.context_status !== "ready" || view.context_revision === letzteRevision) return;
      letzteRevision = view.context_revision;
      delivered.current = new Map(prepared.current);
      const current = apiRef.current;
      if (current) publishSeen(readTutorScene(current, inkReadingRef.current));
    });
  }, [publishSeen]);

  /*
   * Die Pipeline wird einmal registriert und bleibt stehen. Sie liest den
   * Snapshot SYNCHRON — vor jedem eigenen `await` —, damit sie genau den Stand
   * ausliefert, der beim Senden auf dem Blatt stand.
   *
   * Eine Ausnahme davon ist bewusst: ein noch nicht in der Szene angekommener
   * Formel-Commit (Rasterung, ~1-2 s, siehe `pendingCanvasEdit.ts`). Ohne dieses
   * Warten wuerde ein Senden mitten in genau diesem Fenster die eben getippte
   * Formel nicht sehen — nicht weil sie fehlt, sondern weil sie noch unterwegs
   * ist. Das Warten selbst bleibt konsistent mit dem Grundsatz: es liefert den
   * Stand, der beim Senden GEMEINT war, nicht einen zufaelligen Zwischenstand.
   */
  useEffect(() => {
    tutorContextCache.setCanvasPipeline(async () => {
      await awaitPendingCanvasEdit();
      const current = apiRef.current;
      if (!current) {
        /*
         * Ohne Canvas gibt es keinen Arbeitsstand. Der Fehler laeuft in den
         * `failed`-Pfad des Caches — leere Felder statt eines alten Standes.
         */
        throw new Error("canvas_unavailable");
      }
      const scene = readTutorScene(current, inkReadingRef.current);
      // Der Snapshot, der gleich hinausgeht — noch nicht zugestellt.
      prepared.current = new Map(scene.items.map((item) => [item.id, itemFingerprint(item)]));
      return renderCanvasMarkdown(scene);
    }, EMPTY_CANVAS);
  }, []);

  return { evaluate, seenStateOf };
}
