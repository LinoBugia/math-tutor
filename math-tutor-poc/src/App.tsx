import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { sceneCoordsToViewportCoords, viewportCoordsToSceneCoords } from "@excalidraw/excalidraw";
import type { AppState, ExcalidrawImperativeAPI } from "@excalidraw/excalidraw/types";
import { ExcalidrawCanvas } from "./components/ExcalidrawCanvas";
import { InlineMathEditor } from "./components/InlineMathEditor";
import { MathToolButton } from "./components/MathToolButton";
import { TutorEye } from "./components/TutorEye";
import { LanguagePicker } from "./components/LanguagePicker";
import { RegionOverlay, type OverlayRegion } from "./components/RegionOverlay";
import { useInkRegions, type InkRegion } from "./lib/useInkRegions";
import { tutorTabsForUnreadInk, unreadInk, type InkReadingLookup } from "./lib/inkReading";
import { useOcrLayer } from "./lib/ocrBridge";
import { useI18n } from "./lib/LanguageProvider";
import { useContainerBox } from "./lib/useContainerBox";
import { useHintBottom } from "./lib/useHintBottom";
import { useToolbarSlot } from "./lib/useToolbarSlot";
import { useTutorCanvasContext } from "./lib/useTutorCanvasContext";
import { trackPendingCanvasEdit } from "./lib/pendingCanvasEdit";
import { setMathliveLocale } from "./lib/mathlive-setup";
import { getTextEditingTextarea, useTextEditing } from "./lib/useTextEditing";
import {
  findMathElementAtViewport,
  getMathPayload,
  insertMathAt,
  mathInkOrigin,
  replaceMathElement,
} from "./lib/insertMathToCanvas";
import { editableLatex, type MathPayload } from "./lib/math-notation";
import { describeTutorElement, findTutorElementAtViewport, type TutorElement } from "./lib/tutorVisibility";
import { FlowOverlay } from "./features/oracle/FlowOverlay";
import { useHostConnection } from "./features/oracle/useHostConnection";
import { useOracleUpload } from "./features/oracle/useOracleUpload";
import { setAktiveSymbolklassen } from "./lib/symbols/aktive-klassen";
import { installCatalogAnswer } from "./lib/symbols/catalog";
import { printSheetText } from "./lib/printToCanvas";

/**
 * Ungelesene Ink als Overlay-Regionen — Auftrag 19, §4.2.
 *
 * Die Uebersetzung steht an genau einer Stelle, und `tutorTabsForUnreadInk()` ist
 * dieselbe Quelle, aus der auch das Auge am Element schoepft. Es gibt hier kein
 * Inhaltsfeld: was der Kasten sagt, ist ein Zustand, nie eine Transkription.
 */
function unreadInkRegions(regions: readonly InkRegion[]): OverlayRegion[] {
  return regions.map((region) => ({
    key: region.id,
    variant: "unread",
    box: region.box,
    tabs: tutorTabsForUnreadInk(),
    resetKey: region.id,
    data: { "data-region": region.id, "data-strokes": region.strokes },
  }));
}

type EditorState = {
  /**
   * Wohin die linke obere Ecke der sichtbaren Formel gehoert, relativ zum
   * Canvas-Container. Nur der Ankerpunkt — die endgueltige Position bestimmt der
   * Editor selbst, sobald er seine tatsaechliche Groesse kennt.
   */
  anchorLeft: number;
  anchorTop: number;
  /** Derselbe Punkt in Szenen-Koordinaten, als Rueckfall fuers Uebernehmen. */
  sceneX: number;
  sceneY: number;
  /** Massstab der Darstellung: 1 = Originalgroesse bei Zoomstufe 100 %. */
  fontScale: number;
  latex: string;
  /** Gesetzt, wenn eine bestehende Formel bearbeitet wird. */
  elementId?: string;
  /**
   * Gesetzt, wenn die Formel aus einer laufenden Textzeile heraus entsteht.
   * Danach bleibt das Textwerkzeug scharf, damit man direkt weiterschreiben kann.
   */
  fromText?: boolean;
};

/** Abstand zwischen Text und eingefuegter Formel, in Szeneneinheiten. */
const INLINE_GAP = 14;

/** Wie lange der Hinweis nach dem Wechsel von Formel zu Text stehen bleibt. */
const TEXT_HINT_MS = 4000;

/**
 * Wie lange nach dem Platzieren der Folgeklick (zweite Haelfte eines Doppelklicks)
 * abgefangen wird. Etwas ueber der ueblichen Doppelklick-Schwelle.
 */
const FOLLOW_UP_CLICK_MS = 500;

/**
 * Excalidraw traegt waehrend des Mathe-Modus dieses eigene Werkzeug.
 *
 * Damit leuchtet keiner der eingebauten Knoepfe mit — es ist sichtbar genau EIN
 * Werkzeug aktiv — und Excalidraw kann in der Zeit nichts zeichnen, radieren oder
 * schwenken, selbst wenn ein Zeigerereignis doch einmal durchrutscht.
 */
const MATH_TOOL = "math-formula";

/**
 * Werkzeuge, deren Ergebnisse beim Tutor ankommen — dieselben drei, die in der
 * Werkzeugleiste ein Auge tragen. `custom` ist unser Mathe-Werkzeug.
 */
const TUTOR_TOOLS: ReadonlySet<string> = new Set(["text", "freedraw", "custom"]);

/**
 * Werkzeuge, bei denen das Auge einer Region erscheinen darf.
 *
 * Bei allen anderen ist ein Zeichenwerkzeug scharf, und dann darf auf der
 * Zeichenflaeche kein Knopf stehen. Beim Schreiben verlaesst der Zeiger staendig
 * kurz eine Region und kommt wieder herein — beim Querstrich eines „t" etwa —,
 * und jedes Mal poppte das Auge auf. Der graue Kasten bleibt, er faengt nichts ab.
 */
const EYE_TOOLS: ReadonlySet<string> = new Set(["selection", "hand"]);

export default function App() {
  const [api, setApi] = useState<ExcalidrawImperativeAPI | null>(null);
  const [mathMode, setMathMode] = useState(false);
  const [editor, setEditor] = useState<EditorState | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const containerRef = useRef<HTMLDivElement>(null);
  const toolbarSlot = useToolbarSlot();
  const textRect = useTextEditing();
  const hintBottom = useHintBottom();
  const { t, entry } = useI18n();

  /**
   * Wo die Zeichenflaeche im Fenster liegt.
   *
   * Seit die App als Arbeitsflaeche in der Tutor-Surface haengt, ist das nicht
   * mehr (0,0). Gebraucht wird der Wert nur fuer Positionen, die aus dem DOM
   * gemessen wurden — Szenenkoordinaten rechnen weiter ueber `appState`.
   */
  const canvasBox = useContainerBox(containerRef);

  // Menue und virtuelle Tastatur von MathLive folgen der Sprachwahl mit.
  useEffect(() => setMathliveLocale(entry.mathlive), [entry.mathlive]);

  /**
   * Aktives Excalidraw-Werkzeug. Nur dafuer da, die Legende einzublenden, wenn
   * gerade eines der tutor-sichtbaren Werkzeuge gewaehlt ist.
   */
  const [activeTool, setActiveTool] = useState("selection");

  /** Element unter dem Zeiger, an dem das Auge haengt. */
  const [eye, setEye] = useState<{ target: TutorElement; left: number; top: number } | null>(null);
  const [eyeOpen, setEyeOpen] = useState(false);

  /**
   * Die Handschrift-Regionen der Flaeche — ohne jede Erkennung (Auftrag 19, §4.2).
   *
   * Dieselbe Buendelung, die auch der Tutorkontext benutzt. Sie sagt, WO etwas
   * steht und WIE VIEL, und ausdruecklich nicht, was.
   */
  const inkRegions = useInkRegions(api);

  /**
   * Was ueber diese Regionen bekannt ist.
   *
   * Vorgabe `unreadInk`: nichts. Nur der pausierte OCR-Pfad traegt hier — wenn er
   * eingeschaltet ist — eine echte Lesung ein; ohne ihn bleibt dieser Wert fuer
   * die ganze Sitzung stehen.
   */
  const [inkReading, setInkReading] = useState<InkReadingLookup>(() => unreadInk);

  /**
   * Die Anbindung an den Tutor-Kontext (Auftrag 12, §4.A/B).
   *
   * `useTutorCanvasContext` registriert die reale Canvas-Pipeline und stellt
   * `evaluate()` bereit; WANN geprueft wird, entscheidet diese Komponente — siehe
   * `scheduleSync`. Der Kenntnisstand ueber Handschrift geht als
   * Nachschlagefunktion hinein, damit die Zusammenfassung genau das nennt, was
   * auch das Auge zeigt.
   */
  const tutorContext = useTutorCanvasContext(api, inkReading);
  const tutorContextRef = useRef(tutorContext);
  tutorContextRef.current = tutorContext;

  /**
   * Der Upload der Aufgabe (Auftrag 32b, Redesign §4).
   *
   * Der Hook **startet von sich aus nichts**. Sein einziger Ausloeser ist das
   * Dateifeld in `ExerciseChoice` (seit Auftrag 55); weder `scheduleSync`, noch eine
   * Canvasaenderung, noch ein Refresh ruft ihn. Ein Vision-Lauf je Datei, und
   * jeder kostet Geld.
   *
   * **Er bekommt den Canvas nicht mehr.** Der Eingang ist eine Datei; das
   * Canvas bleibt Arbeitsflaeche und erreicht den Tutor unveraendert ueber
   * `refresh_canvas_context`.
   */
  const oracle = useOracleUpload();

  /**
   * *Connect to TIHS* — the first step of the client flow (order 55 §2).
   *
   * Nothing talks to the host before this is pressed; until it succeeded, the
   * canvas is the whole page. Which steps show over the canvas afterwards is
   * `openSteps()`'s decision, read by `FlowOverlay`; the chat has its own gate
   * (`useSubexerciseChosen` in `TutorWorkspace.tsx`).
   *
   * Since order 49b the same step brings the host's symbol catalog. It is
   * handed over here and not inside the oracle feature: `installCatalogAnswer`
   * lives in `src/lib/symbols/`, which no module that talks to the host may
   * reach (`tests/symbol-palette.test.ts`). The palette reads the store; until
   * the catalog is there it shows the quick building blocks.
   */
  const host = useHostConnection(installCatalogAnswer);

  /**
   * *Print to Canvas* (order 55 §4): the chosen part as ordinary elements, top
   * left of the visible area, covering nothing. Tracked like a formula commit,
   * so that a tutor snapshot taken while it rasterizes waits for it.
   */
  const printTask = useCallback(
    async (subexerciseMd: string) => {
      if (!api) throw new Error("The canvas is not ready.");
      // The cards of the flow over the canvas: printed under them, the task could not be seen.
      const cards = [...document.querySelectorAll('[data-flow="choice"], [data-flow="task"], [data-flow="host"]')]
        .map((card) => card.getBoundingClientRect());
      const work = printSheetText(api, subexerciseMd, cards);
      trackPendingCanvasEdit(work);
      const outcome = await work;
      return { formulas: outcome.formulas, broken: outcome.broken };
    },
    [api],
  );

  /**
   * The symbol classes of the chosen subexercise feed the palette's
   * recommendation — assignment 40; report 32b §12.3 had left this connection
   * open ("gewählte Teilaufgabe → aktive Symbolklassen").
   *
   * It lives here and not in `useOracleUpload`: that hook is a sending module,
   * and no sending module may reach `src/lib/symbols/`
   * (`tests/symbol-palette.test.ts`). The list is copied as the host sent it;
   * `paletteFuer()` sorts it into subject, level and the rest. Without a
   * chosen subexercise the store is empty and the palette shows the stock
   * alone. A list that grows after a solve (B-4) simply replaces the previous
   * one — nothing here remembers what it was before.
   */
  useEffect(() => {
    const chosen = oracle.state.subexercises.find(
      (teil) => teil.subexerciseId === oracle.state.selectedSubexerciseId,
    );
    setAktiveSymbolklassen(chosen?.symbolClasses ?? []);
  }, [oracle.state.subexercises, oracle.state.selectedSubexerciseId]);

  /** Region unter dem Zeiger. Nur sie zeigt ihren Kasten. */
  const [hoveredRegion, setHoveredRegion] = useState<string | null>(null);

  /**
   * Die pausierte OCR-Ebene — `null`, solange das Flag aus ist (Vorgabe).
   *
   * Sie bringt ihre eigene Bedienung, ihre eigenen Kaesten und ihren eigenen
   * Zustand mit; diese Komponente reicht ihr nur den Canvas, den Frame-Takt und
   * die beiden Rueckwege. Ohne Flag existiert der Zweig im Bau nicht.
   */
  const OcrLayer = useOcrLayer();
  const ocrSyncRef = useRef<((withRegions: boolean) => void) | null>(null);
  const [extrasSlot, setExtrasSlot] = useState<HTMLDivElement | null>(null);

  /**
   * Testoption: reduzierte Canvas-Werkzeugleiste.
   *
   * Rein optisch (CSS, siehe styles.css) — Excalidraws Werkzeuge bleiben alle
   * funktionsfaehig und ueber Tastenkuerzel erreichbar, auch ausgeblendet.
   * Nicht persistiert: ein Ausprobierschalter, keine Produkteinstellung.
   *
   * Bedient wird er im Dev-Inspektor, und der liegt im pausierten Bereich. Ohne
   * Flag ist der Schalter deshalb nicht erreichbar — die Testoption selbst
   * bleibt aber hier, weil die Klasse an dieser Wurzel haengt.
   */
  const [reducedToolbar, setReducedToolbar] = useState(false);

  /** Hinweis „jetzt klicken" nach dem Wechsel von Formel zu Text. */
  const [textHint, setTextHint] = useState(false);

  /**
   * Ansicht fuer die Overlay-Ebene. Ohne Nachfuehren blieben die grauen Kaesten
   * beim Schwenken und Zoomen stehen — sie liegen in Bildschirm-, die Annotationen
   * aber in Szenenkoordinaten.
   */
  const [view, setView] = useState<AppState | null>(null);

  /**
   * Refs statt Abhaengigkeiten: `handleExcalidrawChange` muss stabil bleiben —
   * Excalidraw ruft es sehr haeufig auf, und ein Identitaetswechsel bei jedem
   * Render wuerde den Callback bei jedem Frame neu setzen.
   */
  const inkRegionsRef = useRef(inkRegions);
  inkRegionsRef.current = inkRegions;
  const latestAppState = useRef<AppState | null>(null);
  const syncFrame = useRef(0);

  /**
   * Liegt gerade ein Zeiger auf der Flaeche?
   *
   * Waehrend eines Strichs waere die Regionsvorschau unfertig — sie waechst mit
   * jedem Punkt und flackerte. Neu gebildet wird sie deshalb erst, wenn der Strich
   * fertig ist (und bei allem anderen, was die Szene aendert: Loeschen, Radieren,
   * Rueckgaengig).
   */
  const pointerDown = useRef(false);

  /** Fuer Callbacks, die stabil bleiben muessen, aber den aktuellen Modus brauchen. */
  const mathModeRef = useRef(mathMode);
  mathModeRef.current = mathMode;
  const activeToolRef = useRef(activeTool);
  activeToolRef.current = activeTool;

  /**
   * Zeitfenster, in dem Klicks auf die Zeichenflaeche uns gehoeren.
   * Siehe die Doppelklick-Absicherung weiter unten.
   */
  const swallowUntil = useRef(0);

  /*
   * Der Hinweis verschwindet nach kurzer Zeit von selbst. Nicht zusaetzlich beim
   * Werkzeugwechsel abraeumen: `activeTool` folgt Excalidraws onChange und steht
   * beim Setzen des Hinweises noch auf dem alten Wert — eine solche Regel loeschte
   * ihn sofort wieder, bevor er zu sehen war. Die Anzeigebedingung unten prueft
   * das Werkzeug ohnehin bei jedem Rendern.
   */
  useEffect(() => {
    if (!textHint) return;
    const timer = setTimeout(() => setTextHint(false), TEXT_HINT_MS);
    return () => clearTimeout(timer);
  }, [textHint]);

  const handleApiReady = useCallback((next: ExcalidrawImperativeAPI) => {
    setApi(next);
    // Debug-Zugriff nur im Dev-Server — die Testskripte lesen darueber
    // Szene und AppState aus. Im Produktionsbuild ist das nicht vorhanden.
    if (import.meta.env.DEV) {
      (window as unknown as { __api: ExcalidrawImperativeAPI }).__api = next;
    }
  }, []);

  /**
   * Mathe-Modus ist ein Werkzeug wie jedes andere — also darf immer nur EINES
   * aktiv sein. Beim Einschalten uebernimmt Excalidraw unser Custom-Tool, beim
   * Ausschalten geht es zurueck auf Auswahl.
   *
   * Ohne diese Uebergabe blieb das zuvor gewaehlte Excalidraw-Werkzeug scharf —
   * gemessen fuer hand, rectangle, diamond, ellipse, arrow, line, freedraw, text
   * und eraser. Folgen: der naechste Klick zeichnete ungewollt weiter, und mit dem
   * Hand-Werkzeug schob der naechste Zug die ganze Ansicht ins Leere
   * (Scroll 0,0 -> 650,450). Der Canvas wirkt dann weiss, obwohl alles noch da ist.
   */
  const applyMathMode = useCallback(
    (on: boolean, restoreTool = true) => {
      if (on) api?.setActiveTool({ type: "custom", customType: MATH_TOOL });
      else if (restoreTool) api?.setActiveTool({ type: "selection", locked: false });
      setMathMode(on);
    },
    [api],
  );

  const toggleMathMode = useCallback(() => applyMathMode(!mathMode), [applyMathMode, mathMode]);

  /**
   * Die Gegenrichtung: waehlt der Nutzer ein Excalidraw-Werkzeug, endet der
   * Mathe-Modus — ohne ihm dabei sein frisch gewaehltes Werkzeug wieder wegzunehmen.
   * Sonst zeigten beide Knoepfe gleichzeitig "aktiv" und der naechste Klick tat
   * etwas anderes als der sichtbare Zustand versprach.
   */
  /**
   * Ein Frame, in dem Annotationen nachgefuehrt und — sofern kein Strich laeuft —
   * die Regionsvorschau neu gebildet wird. Hoechstens einmal je Bild.
   */
  const scheduleSync = useCallback(() => {
    if (syncFrame.current) return;
    syncFrame.current = requestAnimationFrame(() => {
      syncFrame.current = 0;
      /*
       * Ausgesetzt wird die Vorschau nur waehrend eines LAUFENDEN Strichs — dort
       * waechst die Ink mit jedem Punkt und der Rahmen zappelte unter dem Stift.
       *
       * Beim Verschieben, Radieren und Rueckgaengig wird sie dagegen mitgefuehrt,
       * genau wie die erkannten Kaesten. Sonst liefen beide waehrend einer Geste
       * auseinander: der eine folgte, der andere blieb stehen. Kosten dafuer sind
       * gering, weil die Fingerabdruecke ohnehin in demselben Durchgang entstehen.
       */
      const drawingStroke = pointerDown.current && activeToolRef.current === "freedraw";
      inkRegionsRef.current.refresh(!drawingStroke);
      // Die pausierte Ebene fuehrt in demselben Frame nach — oder es gibt sie nicht.
      ocrSyncRef.current?.(!drawingStroke);
      setView(latestAppState.current);

      /*
       * Die Dirty-Pruefung — und die Stelle, an der Auftrag 12 §4.A sein
       * „keine Revision pro Pointer-Move" bekommt.
       *
       * Bei gedruecktem Zeiger wird gar nicht erst geprueft: waehrend eines
       * Strichs waechst die Ink mit jedem Punkt, und beim Ziehen eines Elements
       * aendert sich die Lage mit jedem Frame. Beides waere fachlich derselbe
       * eine Vorgang. Das Loslassen ruft `scheduleSync()` erneut (siehe unten) —
       * dort faellt dann genau eine Pruefung an. Aenderungen ohne Zeiger
       * (Rueckgaengig, Entfernen-Taste, Flaeche leeren) laufen ueber `onChange`
       * und werden hier ebenfalls erfasst.
       */
      if (!pointerDown.current) tutorContextRef.current.evaluate();
    });
  }, []);

  // Strichende ist der Auslöser der Vorschau. `pointerup` kommt auch dann, wenn der
  // Zeiger die Flaeche verlassen hat — deshalb am Fenster und in der Capture-Phase.
  useEffect(() => {
    const onDown = () => {
      pointerDown.current = true;
    };
    const onUp = () => {
      pointerDown.current = false;
      scheduleSync();
    };
    window.addEventListener("pointerdown", onDown, true);
    window.addEventListener("pointerup", onUp, true);
    window.addEventListener("pointercancel", onUp, true);
    return () => {
      window.removeEventListener("pointerdown", onDown, true);
      window.removeEventListener("pointerup", onUp, true);
      window.removeEventListener("pointercancel", onUp, true);
    };
  }, [scheduleSync]);

  const handleExcalidrawChange = useCallback((_elements: unknown, appState: AppState) => {
    latestAppState.current = appState;
    const tool = appState.activeTool.type;
    // onChange feuert sehr haeufig; bei gleichem Wert bricht React das Rendern ab.
    setActiveTool((previous) => (previous === tool ? previous : tool));

    if (mathModeRef.current && tool !== "custom") {
      setMathMode(false);
    }

    /*
     * Gedrosselt auf ein Bild: onChange feuert waehrend eines Strichs bei jeder
     * Zeigerbewegung; ungebremst waere das ein React-Render pro Ereignis.
     *
     * Frueher stand hier eine Abkuerzung: ohne Handschrift und ohne Annotationen
     * gab es nichts nachzufuehren, und der Aufruf entfiel. Seit Auftrag 12 haengt
     * an demselben Takt auch die Dirty-Pruefung des Tutor-Kontexts — und die
     * betrifft Text und Formeln, also genau die Faelle, die diese Abkuerzung
     * uebersprungen haette. Der Aufruf ist deshalb bedingungslos; `syncFromScene`
     * bricht bei nichts zu tun selbst sofort ab, und die Fingerabdruck-Pruefung
     * laeuft ohnehin nur bei losgelassenem Zeiger.
     */
    scheduleSync();
  }, [scheduleSync]);

  useEffect(() => () => {
    if (syncFrame.current) cancelAnimationFrame(syncFrame.current);
  }, []);

  // Erste Region der Sitzung: die Ansicht steht noch auf null, weil bis dahin
  // nichts nachzufuehren war.
  useEffect(() => {
    if (inkRegions.regions.length > 0) setView((previous) => previous ?? latestAppState.current);
  }, [inkRegions.regions]);

  /*
   * Excalidraw merkt eine Fenstergroesse selbst, aber nicht jede Containergroesse:
   * das Ziehen der Chat-Trennlinie und das Ein-/Ausklappen des Panels aendern die
   * Flaeche ohne `resize`-Ereignis. `refresh()` ist genau dafuer da — ohne den
   * Aufruf blieben Excalidraws Offsets stehen, und jeder Klick landete um die
   * Panelbreite versetzt in der Szene.
   */
  useEffect(() => {
    if (!api) return;
    api.refresh();
  }, [api, canvasBox.left, canvasBox.top, canvasBox.width, canvasBox.height]);

  /** Editor an einer Bildschirmposition oeffnen. Geklemmt wird im Editor selbst. */
  const openEditor = useCallback(
    (state: Omit<EditorState, "anchorLeft" | "anchorTop">, clientX: number, clientY: number) => {
      const container = containerRef.current;
      if (!container) return;

      const rect = container.getBoundingClientRect();

      setError(null);
      setEditor({ ...state, anchorLeft: clientX - rect.left, anchorTop: clientY - rect.top });
    },
    [],
  );

  // --- Mathe-Modus: der naechste Klick in den Canvas setzt die Formel ---
  useEffect(() => {
    const container = containerRef.current;
    if (!mathMode || !api || !container) return;

    const onPointerDown = (event: PointerEvent) => {
      // NUR Klicks auf die Zeichenflaeche selbst platzieren eine Formel.
      // Der Container umschliesst die komplette Excalidraw-Oberflaeche — ohne diese
      // Pruefung wuerden auch Toolbar, Menue und der f(x)-Button abgefangen. Folge:
      // der Modus liesse sich nicht mehr abschalten (der spaetere click-Event schaltet
      // ihn wieder an), und Streu-Editoren oeffnen sich ueber dem Menue, direkt neben
      // "Zeichenflaeche loeschen".
      if (!(event.target instanceof HTMLCanvasElement)) return;

      // Excalidraw darf diesen Klick nicht sehen, sonst zeichnet/selektiert es.
      event.preventDefault();
      event.stopPropagation();

      // Der zweite Teil eines Doppelklicks gehoert ab jetzt uns: ohne diese Sperre
      // legt Excalidraw an derselben Stelle sein natives Textelement an, waehrend
      // der Formel-Editor gerade aufgeht.
      swallowUntil.current = Date.now() + FOLLOW_UP_CLICK_MS;

      const scene = viewportCoordsToSceneCoords(
        { clientX: event.clientX, clientY: event.clientY },
        api.getAppState(),
      );
      openEditor(
        {
          sceneX: scene.x,
          sceneY: scene.y,
          latex: "",
          fontScale: api.getAppState().zoom.value,
        },
        event.clientX,
        event.clientY,
      );
      // Werkzeug zurueckgeben: der Mathe-Modus ist mit dem Setzen erledigt.
      applyMathMode(false);
    };

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") applyMathMode(false);
    };

    container.addEventListener("pointerdown", onPointerDown, true);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      container.removeEventListener("pointerdown", onPointerDown, true);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [mathMode, api, openEditor, applyMathMode]);

  // --- Doppelklick auf eine Formel: bearbeiten statt zuschneiden ---
  useEffect(() => {
    const container = containerRef.current;
    if (!api || !container) return;

    const onDoubleClick = (event: MouseEvent) => {
      // Gleiche Absicherung wie beim Platzieren: ein Doppelklick auf die Toolbar
      // wuerde sonst in Szenen-Koordinaten umgerechnet und koennte zufaellig eine
      // dort liegende Formel treffen.
      if (!(event.target instanceof HTMLCanvasElement)) return;

      // Gerade eine Formel platziert -> dieser Doppelklick ist die zweite Haelfte
      // des Platzierungsklicks. Excalidraw darf daraus kein Textelement machen.
      if (Date.now() < swallowUntil.current) {
        event.preventDefault();
        event.stopPropagation();
        return;
      }

      const hit = findMathElementAtViewport(api, event.clientX, event.clientY);
      if (!hit) return;
      const payload = getMathPayload(hit);

      // Beim Bearbeiten gilt dasselbe wie beim Platzieren: nur ein Werkzeug.
      api.setActiveTool({ type: "selection", locked: false });

      // Ohne dieses Abfangen startet Excalidraw bei Doppelklick auf ein Bild
      // seinen Crop-Modus — der Trigger ist also besetzt.
      event.preventDefault();
      event.stopPropagation();

      const appState = api.getAppState();
      // Die Ecke der sichtbaren FORMEL, nicht die des Bildes: das Bild traegt einen
      // Schutzrand, und der Editor haengt seine Formelecke an diesen Punkt. Dadurch
      // deckt sich die Formel im Feld mit der darunterliegenden.
      const ink = mathInkOrigin(hit);
      const corner = sceneCoordsToViewportCoords({ sceneX: ink.x, sceneY: ink.y }, appState);

      openEditor(
        {
          sceneX: ink.x,
          sceneY: ink.y,
          // Ein von Hand vergroessertes Formelbild soll auch gross bearbeitet werden.
          fontScale: ink.scale * appState.zoom.value,
          // Rohform, damit gesetzte Platzhalter beim Weiterarbeiten erhalten bleiben.
          latex: payload ? editableLatex(payload) : "",
          elementId: hit.id,
        },
        corner.x,
        corner.y,
      );
    };

    container.addEventListener("dblclick", onDoubleClick, true);
    return () => container.removeEventListener("dblclick", onDoubleClick, true);
  }, [api, openEditor]);

  const handleCommit = useCallback(
    async (payload: MathPayload) => {
      // Die Rasterung dauert ~1-2 s. In dieser Zeit kann ein Klick daneben oder ein
      // zweites Enter erneut ausloesen — ohne diese Sperre landet die Formel doppelt.
      if (!api || !editor || busy) return;

      setBusy(true);
      setError(null);
      try {
        // Nachgemessen: die Rasterung dauert ~1-2 s. Ein Schnappschuss, der in
        // diesem Fenster liest (OCR-Lauf, Tutor-Kontext), wartet ueber
        // `awaitPendingCanvasEdit()` auf genau diese Promise (siehe dort).
        const work = editor.elementId
          ? replaceMathElement(api, editor.elementId, payload)
          : insertMathAt(api, payload, { x: editor.sceneX, y: editor.sceneY });
        trackPendingCanvasEdit(work);
        await work;
        setEditor(null);

        // Kam die Formel aus einer Textzeile, bleibt das Textwerkzeug scharf:
        // ein Klick rechts neben der Formel schreibt weiter.
        if (editor.fromText) api.setActiveTool({ type: "text" });
      } catch (caught) {
        setError(caught instanceof Error ? caught.message : String(caught));
      } finally {
        setBusy(false);
      }
    },
    [api, editor, busy],
  );

  const handleCancel = useCallback(() => {
    setEditor(null);
    setError(null);
  }, []);

  /**
   * Von der Formel zurueck zum Text.
   *
   * Anders als die Gegenrichtung braucht das noch einen Klick: Excalidraws
   * Texteingabe laesst sich NICHT programmatisch oeffnen. Gemessen wurden drei Wege
   * — Textwerkzeug plus synthetische Zeigerereignisse, Auswahlwerkzeug plus
   * synthetischer Doppelklick, und ein selbst angelegtes Textelement plus
   * Doppelklick darauf. Alle drei lassen `editingTextElement` leer und erzeugen
   * keine Textarea, waehrend derselbe Klick von aussen funktioniert. Die imperative
   * API bietet dafuer nichts an (geprueft in den Typdefinitionen).
   *
   * Also: Formel uebernehmen, Textwerkzeug scharf machen, und mit einem Hinweis
   * sagen, was jetzt zu tun ist.
   */
  const handleSwitchToText = useCallback(
    async (payload: MathPayload | null) => {
      if (!api) return;
      if (payload && editor && !busy) {
        setBusy(true);
        setError(null);
        try {
          const work = editor.elementId
            ? replaceMathElement(api, editor.elementId, payload)
            : insertMathAt(api, payload, { x: editor.sceneX, y: editor.sceneY });
          trackPendingCanvasEdit(work);
          await work;
        } catch (caught) {
          setError(caught instanceof Error ? caught.message : String(caught));
        } finally {
          setBusy(false);
        }
      }
      setEditor(null);
      api.setActiveTool({ type: "text" });
      setTextHint(true);
    },
    [api, editor, busy],
  );

  // --- Aus einer laufenden Textzeile in eine Formel wechseln ---

  /** Wartet, bis Excalidraw seine Textarea abgebaut und den Text uebernommen hat. */
  const awaitTextCommitted = () =>
    new Promise<void>((resolve) => {
      const started = performance.now();
      const tick = () => {
        if (!getTextEditingTextarea() || performance.now() - started > 400) resolve();
        else requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    });

  const switchTextToMath = useCallback(async () => {
    if (!api) return;

    const textarea = getTextEditingTextarea();
    const editing = api.getAppState().editingTextElement;
    if (!textarea || !editing) return;

    const textId = editing.id;

    // Die Textarea JETZT vermessen, nicht spaeter.
    //
    // Ein leeres Textelement verwirft Excalidraw beim Abschliessen ersatzlos, und
    // die Textarea ist dann aus dem DOM. `getBoundingClientRect()` liefert danach
    // lauter Nullen — der Editor landete dadurch oben links in der Ecke statt an
    // der Schreibstelle.
    const box = textarea.getBoundingClientRect();
    const fallbackViewport = { clientX: box.left, clientY: box.top };

    // blur() ist Excalidraws eigener Abschluss-Weg — der Text landet damit sauber
    // in der Szene, inklusive korrekter Breite.
    textarea.blur();
    await awaitTextCommitted();

    const appState = api.getAppState();
    const committed = api.getSceneElements().find((element) => element.id === textId);

    // Mit Text: rechts daneben anknuepfen. Ohne Text: genau dort beginnen, wo der
    // Cursor stand.
    /*
     * Oberkante der Zeile, nicht ihre Mitte: die Schreibmarke des Formelfelds
     * setzt dort an, wo auch Excalidraws Textcursor stand — und die Formel beginnt
     * anschliessend an derselben Oberkante wie der Text daneben.
     */
    const anchorScene = committed
      ? { x: committed.x + committed.width + INLINE_GAP, y: committed.y }
      : viewportCoordsToSceneCoords(fallbackViewport, appState);

    // EIN Punkt fuer beides: das Feld legt seine Schreibzeile mittig darauf, die
    // Formel landet spaeter an derselben Stelle.
    const viewport = sceneCoordsToViewportCoords(
      { sceneX: anchorScene.x, sceneY: anchorScene.y },
      appState,
    );

    openEditor(
      {
        sceneX: anchorScene.x,
        sceneY: anchorScene.y,
        fontScale: appState.zoom.value,
        latex: "",
        fromText: true,
      },
      viewport.x,
      viewport.y,
    );
  }, [api, openEditor]);

  // --- Auge: was der Tutor am jeweiligen Element sieht ---

  useEffect(() => {
    const container = containerRef.current;
    if (!api || !container) return;

    const onMove = (event: PointerEvent) => {
      if (!(event.target instanceof HTMLCanvasElement)) {
        // Ueber der Oberflaeche: Region ausblenden. Ueber dem Auge-Panel nicht —
        // sonst verschwaende es unter dem Zeiger, waehrend man es liest.
        if (!(event.target as HTMLElement | null)?.closest(".tutor-eye")) {
          setHoveredRegion((previous) => (previous === null ? previous : null));
        }
        return;
      }

      // Welche Handschrift-Region liegt unter dem Zeiger? Nur die wird
      // eingeblendet — Kasten und Auge gemeinsam.
      const scene = viewportCoordsToSceneCoords(
        { clientX: event.clientX, clientY: event.clientY },
        api.getAppState(),
      );
      const region = inkRegionsRef.current.regionAtScene(scene.x, scene.y);
      setHoveredRegion((previous) => (previous === region ? previous : region));

      // Offenes Panel bleibt stehen, sonst zappelt es beim Zielen weg.
      if (eyeOpen) return;
      if (mathMode || editor) return;

      // Ohne Nachschlagefunktion: Handschrift bekommt hier ohnehin kein Auge
      // (siehe unten), und `tutorVisibility` bleibt die einzige Stelle, die ueber
      // Tutor-Sichtbarkeit entscheidet.
      const found = findTutorElementAtViewport(api, event.clientX, event.clientY);
      if (!found) {
        setEye((previous) => (previous ? null : previous));
        return;
      }

      /*
       * Handschrift bekommt KEIN Auge am einzelnen Strich.
       *
       * Beim Schreiben poppte sonst bei jeder Bewegung ueber einen frueheren Strich
       * ein Knopf auf — mitten in der Zeichenflaeche, mitten im Schreiben. Der Tutor
       * sieht Handschrift ohnehin regionsweise, nicht strichweise: das Auge sitzt
       * an der Region (RegionOverlay) und sagt dort genau das, was `tabsFor()`
       * fuer diese Ink liefert.
       */
      if (found.kind === "handwriting") {
        setEye((previous) => (previous ? null : previous));
        return;
      }

      /*
       * Zurueckgerechnet mit DEMSELBEN Offset, mit dem hingerechnet wurde:
       * `sceneCoordsToViewportCoords` liefert Fensterkoordinaten (es addiert
       * `offsetLeft`/`offsetTop`), das Auge sitzt aber absolut in `.app`. Solange
       * die App das ganze Fenster fuellte, war die Differenz null; als Panel
       * neben dem Chat ist sie die Panelposition.
       */
      const appState = api.getAppState();
      const corner = sceneCoordsToViewportCoords(
        { sceneX: found.bounds[2], sceneY: found.bounds[1] },
        appState,
      );
      setEye({
        target: found,
        left: corner.x - appState.offsetLeft,
        top: corner.y - appState.offsetTop,
      });
    };

    container.addEventListener("pointermove", onMove);
    return () => container.removeEventListener("pointermove", onMove);
  }, [api, eyeOpen, mathMode, editor]);

  // Panel schliessen, wenn daneben geklickt oder Escape gedrueckt wird.
  useEffect(() => {
    if (!eyeOpen) return;

    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.closest(".tutor-eye")) return;
      setEyeOpen(false);
      setEye(null);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setEyeOpen(false);
        setEye(null);
      }
    };

    // Capture-Phase, sonst verschluckt Excalidraw die Escape-Taste, solange der
    // Fokus auf der Zeichenflaeche liegt (gemessen in beiden Engines).
    document.addEventListener("pointerdown", onPointerDown, true);
    window.addEventListener("keydown", onKeyDown, true);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown, true);
      window.removeEventListener("keydown", onKeyDown, true);
    };
  }, [eyeOpen]);

  // Bearbeitetes Element aktuell halten, solange das Panel offen ist.
  useEffect(() => {
    if (!api || !eye || !eyeOpen) return;
    const fresh = api.getSceneElements().find((element) => element.id === eye.target.id);
    const described = fresh ? describeTutorElement(fresh) : null;
    if (described) setEye((previous) => (previous ? { ...previous, target: described } : previous));
    // Nur beim Oeffnen neu einlesen — sonst liefe das bei jedem Rendern.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [eyeOpen]);

  const toolButton = (
    <MathToolButton active={mathMode} onToggle={toggleMathMode} />
  );

  return (
    <div className={`app${reducedToolbar ? " app--reduced-toolbar" : ""}`}>
      <ExcalidrawCanvas
        onApiReady={handleApiReady}
        onChange={handleExcalidrawChange}
        containerRef={containerRef}
        placing={mathMode}
        langCode={entry.excalidraw}
        renderTopRightUI={() => (
          <>
            {/* Fallback: findet der Portal-Hook die Tool-Reihe nicht, landet der
                Button hier — offiziell unterstuetzt, nur eben oben rechts. */}
            {toolbarSlot.unavailable && toolButton}
            {/*
              Ankerpunkt fuer Zusatzbedienung, die nicht zum Standardbau gehoert —
              zurzeit genau eine: die Bedienleiste des pausierten OCR-Pfades, die
              sich per Portal hier einhaengt. Ohne Flag bleibt der Knoten leer.
            */}
            <div className="canvas-extras" ref={setExtrasSlot} />
            {/* Sprachwahl dort, wo vorher Bibliothek und customData sassen. */}
            <LanguagePicker />
          </>
        )}
      />

      {/*
        Graue Kaesten ueber ungelesener Handschrift. Overlay-Ebene, kein
        Szeneninhalt — und ohne jeden Inhalt: der Kasten sagt „hier steht etwas",
        sein Auge sagt „ich kann es nicht lesen".

        Laeuft der pausierte OCR-Pfad, zeichnet dessen Ebene die Kaesten samt
        Erkennungszustand; dann traete diese hier doppelt daneben.
      */}
      {view && !OcrLayer && (
        <RegionOverlay
          regions={unreadInkRegions(inkRegions.regions)}
          view={view}
          hoveredId={hoveredRegion}
          showEye={EYE_TOOLS.has(activeTool)}
          // Handschrift-Regionen tragen dieselbe Regions-ID wie im Tutorkontext,
          // ihr Auge kann deshalb denselben Zustand zeigen wie das am Element.
          seenStateOf={tutorContext.seenStateOf}
        />
      )}

      {/*
        Der pausierte OCR-Pfad — nur mit `VITE_OCR_ENABLED=1`. Er bringt seine
        Kaesten, seine Bedienleiste und seinen Inspektor selbst mit; hier steht
        nur die Naht (`ocrBridge.ts`).
      */}
      {OcrLayer && api && (
        <OcrLayer
          api={api}
          view={view}
          syncRef={ocrSyncRef}
          showEye={EYE_TOOLS.has(activeTool)}
          seenStateOf={tutorContext.seenStateOf}
          onInkReading={(lookup) => setInkReading(() => lookup)}
          onEvaluate={() => tutorContextRef.current.evaluate()}
          extrasSlot={extrasSlot}
          reducedToolbar={reducedToolbar}
          onToggleReducedToolbar={() => setReducedToolbar((value) => !value)}
        />
      )}

      {/*
        The client flow over the canvas (order 55): Connect to TIHS, the three
        ways to a sheet, the view of the chosen part with Print to Canvas. The
        upload in there is still the one place of the standard build where a
        vision run begins. Nothing in it says anything about a solution.
      */}
      <FlowOverlay
        host={host.state}
        onConnectHost={host.connect}
        upload={oracle.state}
        list={oracle.list}
        onLoadList={oracle.loadList}
        onOpen={oracle.open}
        onUpload={oracle.upload}
        onMarkdown={oracle.submitMarkdown}
        onSelect={oracle.select}
        onPrint={printTask}
      />

      {toolbarSlot.node && createPortal(toolButton, toolbarSlot.node)}

      {/*
        Legende nur, solange eines der tutor-sichtbaren Werkzeuge gewaehlt ist —
        dauerhaft eingeblendet war sie nur Rauschen.
        Position direkt unter Excalidraws Hinweiszeile: deren Hoehe schwankt und bei
        manchen Werkzeugen fehlt sie ganz, sie wird deshalb gemessen (useHintBottom).
      */}
      {TUTOR_TOOLS.has(activeTool) && (
        <div className="tutor-legend" style={{ top: hintBottom - canvasBox.top + 6 }}>
          <span className="tutor-legend__eye" aria-hidden="true" />
          {t("legend.text")}
        </div>
      )}

      {mathMode && (
        <div className="placing-hint">
          {t("placing.text")} · <kbd>Esc</kbd> {t("placing.cancel")}
        </div>
      )}

      {textHint && activeTool === "text" && (
        <div className="placing-hint">{t("mathToText.hint")}</div>
      )}

      {/* Aus dem Schreiben heraus direkt in eine Formel wechseln. */}
      {textRect && !editor && (
        <button
          type="button"
          className="text-to-math"
          /* Beide Werte kommen aus `getBoundingClientRect()`, sind also
             Fensterkoordinaten — der Knopf sitzt absolut in `.app`. */
          style={{
            left: textRect.left - canvasBox.left,
            top: textRect.top - canvasBox.top + textRect.height + 6,
          }}
          title={t("textToMath.label")}
          aria-label={t("textToMath.label")}
          // Ohne preventDefault verliert die Textarea den Fokus, bevor wir sie
          // kontrolliert abschliessen koennen.
          onMouseDown={(event) => event.preventDefault()}
          onClick={switchTextToMath}
        >
          <span className="text-to-math__glyph">ƒ(x)</span>
        </button>
      )}

      {eye && !editor && !mathMode && (
        <TutorEye
          tabs={eye.target.tabs}
          resetKey={eye.target.id}
          variant="element"
          left={eye.left}
          top={eye.top}
          open={eyeOpen}
          onOpenChange={setEyeOpen}
          // Offen oder geschlossen: hat der Tutor genau diesen Stand schon?
          seen={tutorContext.seenStateOf(eye.target.id) ?? undefined}
        />
      )}

      {editor && (
        <InlineMathEditor
          key={editor.elementId ?? `${editor.sceneX}:${editor.sceneY}`}
          initialLatex={editor.latex}
          anchorLeft={editor.anchorLeft}
          anchorTop={editor.anchorTop}
          fontScale={editor.fontScale}
          busy={busy}
          isEdit={Boolean(editor.elementId)}
          onCommit={handleCommit}
          onCancel={handleCancel}
          onSwitchToText={handleSwitchToText}
        />
      )}

      {error && <div className="error-toast">{error}</div>}
    </div>
  );
}
