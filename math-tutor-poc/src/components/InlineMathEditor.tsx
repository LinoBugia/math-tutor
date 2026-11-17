import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { MathfieldElement, convertLatexToMarkup } from "mathlive";
// KaTeX styles for the explanation panel: `CatalogMarkdown` renders formulas
// with KaTeX, and this is the one module of the editor that a browser loads.
import "katex/dist/katex.min.css";
import { useI18n } from "../lib/LanguageProvider";
import { TutorEye } from "./TutorEye";
import { toInlineMath, canonicalizeLatex } from "../lib/math-notation";
import { setupMathlive } from "../lib/mathlive-setup";
import { CUSTOM_SHORTCUTS, HIDDEN_MENU_ITEMS, nextEmptyHint } from "../lib/math-vocabulary";
import { getCatalog, subscribeCatalog } from "../lib/symbols/catalog";
import { paletteKeyById } from "../lib/symbols/palette-keys";
import {
  getExpandedClasses,
  isPaletteHidden,
  setExpandedClasses,
  setPaletteHidden,
} from "../lib/symbols/stock";
import {
  INITIAL_INTERACTION,
  interact,
  type InteractionEvent,
  type InteractionState,
} from "../lib/symbols/interaction";
import { placeEditor, type PaletteDecision, type Placement } from "../lib/editor-placement";
import {
  abonniereSymbolklassen,
  getAktiveSymbolklassen,
  getVolleVereinigung,
  klassenAusAdresse,
  setAktiveSymbolklassen,
  setVolleVereinigung,
  volleVereinigungAusAdresse,
} from "../lib/symbols/aktive-klassen";
import { SymbolPalette, type SymbolKeyAction } from "./SymbolPalette";
import { RENDER_FONT_SIZE_PX } from "../lib/insertMathToCanvas";
import { MATHLIVE_FORMATS, buildMathPayload, type MathPayload } from "../lib/math-notation";

type Props = {
  /** Startwert — bei "bearbeiten" die bestehende Formel, sonst leer. */
  initialLatex: string;
  /**
   * Wohin die linke obere Ecke der sichtbaren FORMEL gehoert, relativ zum
   * Canvas-Container. Beim Setzen der Klickpunkt, beim Bearbeiten die Ecke der
   * vorhandenen Formel.
   */
  anchorLeft: number;
  anchorTop: number;
  /**
   * Massstab, in dem gesetzt wird: 1 = Originalgroesse bei Zoomstufe 100 %.
   * Damit steht die Formel im Feld so gross da wie danach im Canvas.
   */
  fontScale: number;
  busy: boolean;
  isEdit: boolean;
  onCommit: (payload: MathPayload) => void;
  onCancel: () => void;
  /**
   * Weiter mit Text statt mit Formel. `payload` ist null, wenn nichts geschrieben
   * wurde — dann gibt es auch nichts einzufuegen.
   */
  onSwitchToText: (payload: MathPayload | null) => void;
};

/*
 * The keyboard reserve, the flip gap and the edge distance live in
 * `lib/editor-placement.ts` since assignment 41 — with the arithmetic that
 * uses them.
 */
/**
 * Wo die FORMEL im aeusseren Rahmen beginnt, grob: Polsterung des Rahmens plus die
 * des Eingabefeldes.
 *
 * Nur der Startwert — die tatsaechliche Lage wird gemessen, sobald MathLive gesetzt
 * hat. Ohne ihn saesse der Rahmen einen Frame lang sichtbar falsch.
 */
const FIELD_INSET = { x: 25, y: 24 };
/**
 * Grenzen der Schriftgroesse im Feld.
 *
 * Bei starkem Zoom waere die massstabsgetreue Groesse unbenutzbar — 32 px mal
 * Zoomfaktor 8 passt in kein Eingabefeld. Innerhalb der Grenzen stimmt die Groesse
 * exakt; ausserhalb steht die Formel im Feld groesser oder kleiner da, als sie im
 * Canvas landet. Die POSITION stimmt in beiden Faellen: die haengt am Ankerpunkt.
 */
const FONT_RANGE = { min: 16, max: 48 };
/**
 * Kurz nach dem Oeffnen zaehlt kein Klick als "daneben".
 *
 * Sonst schliesst die zweite Haelfte eines Doppelklicks den Editor sofort wieder —
 * gemessen: Doppelklick im Mathe-Modus liess gar keine Formel entstehen, dafuer
 * aber ein leeres Excalidraw-Textelement.
 */
const OPEN_GRACE_MS = 450;

/**
 * Developer switch for the explanation panel (assignment 40 §3):
 * `?symbolexplanation=sample` shows every catalog sentence expanded into a long
 * Markdown document, so the layout of long texts can be looked at before the
 * texts exist. Development build only — see `explanation-sample.ts`.
 */
const SAMPLE_PARAMETER = "symbolexplanation";
/**
 * Developer switch for the glass (assignment 41 §4): `?editorglass=dark` shows
 * the smoked, black variant instead of the grey one, so both can be looked at
 * over the same canvas. Development build only.
 */
const GLASS_PARAMETER = "editorglass";

/**
 * Das Symbol des Textwerkzeugs, Strich fuer Strich wie in Excalidraws Leiste.
 *
 * Abgeschrieben statt nachempfunden: der Knopf schaltet auf genau dieses Werkzeug
 * um, und zwei aehnliche A wirken wie zwei verschiedene Funktionen. Die Vorlage ist
 * das <svg> hinter `[data-testid="toolbar-text"]` (Excalidraw 0.18.1).
 */
function TextToolGlyph() {
  return (
    <svg
      viewBox="0 0 24 24"
      width="16"
      height="16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <line x1="4" y1="20" x2="7" y2="20" />
      <line x1="14" y1="20" x2="21" y2="20" />
      <line x1="6.9" y1="15" x2="13.8" y2="15" />
      <line x1="10.2" y1="6.3" x2="16" y2="20" />
      <polyline points="5 20 11 4 13 4 20 20" />
    </svg>
  );
}

/**
 * Gerendertes Vorschau-Markup je Symbol.
 *
 * Modulweit statt im Zustand: die Vorschauen aendern sich nie, das Feld wird aber oft
 * geoeffnet und geschlossen. Sonst laufen bei jedem Oeffnen Hunderte Renderlaeufe.
 *
 * Der Schluessel ist das LaTeX selbst und nicht der Feldschluessel: dasselbe Symbol
 * steht in mehreren Klassen und in der Empfehlung, die Vorschau ist immer dieselbe.
 */
const previewCache = new Map<string, string>();

function previewHtml(latex: string): string {
  const cached = previewCache.get(latex);
  if (cached !== undefined) return cached;
  const html = convertLatexToMarkup(latex);
  previewCache.set(latex, html);
  return html;
}

/**
 * Schwebendes Mathe-Eingabefeld direkt im Canvas, an der Klickposition.
 * Enter uebernimmt, Escape bricht ab, Klick daneben uebernimmt ebenfalls.
 */
export function InlineMathEditor({
  initialLatex,
  anchorLeft,
  anchorTop,
  fontScale,
  busy,
  isEdit,
  onCommit,
  onCancel,
  onSwitchToText,
}: Props) {
  const rootRef = useRef<HTMLDivElement | null>(null);
  const hostRef = useRef<HTMLDivElement | null>(null);
  const mathfieldRef = useRef<MathfieldElement | null>(null);
  const openedAt = useRef(Date.now());

  const [position, setPosition] = useState({
    left: anchorLeft - FIELD_INSET.x,
    top: anchorTop - FIELD_INSET.y,
  });
  /**
   * Die Klassen des aktiven Subexercise — aus dem Speicher `aktive-klassen.ts`.
   *
   * Seit Auftrag 40 fuellt `App.tsx` ihn aus der gewaehlten Teilaufgabe; davor
   * kamen sie nur aus dem Entwicklerschalter. Fuer die Oberflaeche aendert sich
   * dabei nichts, weil sie im Speicher liest und nicht an der Aufgabe.
   */
  const [klassen, setKlassen] = useState<readonly string[]>(getAktiveSymbolklassen);
  /** F-3: die volle Vereinigung statt `Vereinigung(fach) ∩ stufe`. */
  const [alleZeigen, setAlleZeigen] = useState<boolean>(getVolleVereinigung);
  /**
   * Which classes of the stock are expanded — remembered across openings of
   * the editor (`stock.ts`), so a learner who works on fractions finds
   * "Fractions" open the next time as well. Several may be open at once: an
   * accordion that closes the previous one moves the row just clicked, and
   * that is exactly the jump assignment 40 §4 rules out.
   */
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(getExpandedClasses);
  /** The palette folded away — field and buttons only. Remembered like the classes. */
  const [paletteHidden, setPaletteHiddenState] = useState<boolean>(isPaletteHidden);
  /**
   * The interaction model at the symbol (assignment 41): a key inserts, the
   * info line names, the one `i` arms a single explaining pick. The rules are
   * `lib/symbols/interaction.ts`; here are only its state and its effects.
   * The ref is the truth, the state its rendered copy — two events in one
   * frame must not both start from the same stale state.
   */
  const interactionRef = useRef<InteractionState>(INITIAL_INTERACTION);
  const [interaction, setInteraction] = useState<InteractionState>(INITIAL_INTERACTION);
  /**
   * The symbol key that opened the explanation, to give the focus back on
   * close — the dialog pattern. `null` once the focus should go to the formula
   * instead (after "Insert").
   */
  const explanationOpener = useRef<HTMLElement | null>(null);
  /**
   * Where the palette goes and how high it is — decided by
   * `lib/editor-placement.ts`, `null` until the field box has its real height.
   */
  const [paletteLayout, setPaletteLayout] = useState<
    (Placement["palette"] & { offsetLeft: number; offsetTop: number }) | null
  >(null);
  /**
   * Whether MathLive's virtual keyboard is on screen. The editor does not open
   * it — the learner does, with the keyboard button in the field — and only
   * while it is there its strip at the window's lower edge is kept free.
   */
  const [keyboardVisible, setKeyboardVisible] = useState<boolean>(false);
  /** Side and rows are decided once per anchor and container, then kept (no jumping). */
  const paletteDecision = useRef<{ key: string; decision: PaletteDecision } | null>(null);
  /*
   * Die aktive Sprache kommt aus dem vorhandenen i18n-Zustand (Auftrag 34 §6.3).
   * Eine zweite Quelle fuer „welche Sprache gilt gerade" wird nicht angelegt —
   * und die Datensprache wird nicht an die Union `Language` gebunden: die
   * Symbolleser nehmen einen `string` entgegen.
   */
  const { t, language } = useI18n();

  /**
   * Developer switches, read once when the editor opens — development build
   * only: in the standard build Vite replaces `import.meta.env.DEV` with `false`
   * and the branch falls out.
   */
  const [sampleExplanation] = useState<boolean>(
    () =>
      import.meta.env.DEV &&
      new URLSearchParams(window.location.search).get(SAMPLE_PARAMETER) === "sample",
  );
  const [darkGlass] = useState<boolean>(
    () =>
      import.meta.env.DEV &&
      new URLSearchParams(window.location.search).get(GLASS_PARAMETER) === "dark",
  );

  /*
   * Die Klassen aus dem Speicher — und im Entwicklungsbau aus der Adresszeile
   * (`?symbolklassen=…`, dazu `?symbolealle=1` fuer den Schalter aus F-3),
   * solange der Speicher leer ist. Der Speicher selbst kennt die Adresszeile
   * nicht; im Betrieb bekommt er dieselbe Liste vom aktiven Subexercise.
   */
  useEffect(() => {
    const abbestellen = abonniereSymbolklassen(() => {
      setKlassen(getAktiveSymbolklassen());
      setAlleZeigen(getVolleVereinigung());
    });
    if (import.meta.env.DEV && getAktiveSymbolklassen().length === 0) {
      const ausAdresse = klassenAusAdresse(window.location.search);
      if (ausAdresse.length > 0) setAktiveSymbolklassen(ausAdresse);
      if (volleVereinigungAusAdresse(window.location.search)) setVolleVereinigung(true);
    }
    return abbestellen;
  }, []);

  /**
   * The catalog of this page (order 49b): `null` before *Connect to TIHS*, then
   * what the host delivered. The store reports every installed catalog, so an
   * editor that is open while the answer arrives changes over by itself.
   *
   * What the palette shows from it — base symbols, recommendation, stock, or
   * the quick building blocks without a catalog — is `SymbolPalette.tsx`.
   */
  const catalog = useSyncExternalStore(subscribeCatalog, getCatalog);

  const mathFontPx = Math.min(
    FONT_RANGE.max,
    Math.max(FONT_RANGE.min, RENDER_FONT_SIZE_PX * fontScale),
  );

  /**
   * Rechteck der sichtbaren Formel im Feld, in Bildschirmkoordinaten.
   *
   * `.ML__latex` ist im Shadow-DOM von MathLive genau die Box, die beim Rastern zum
   * Bildinhalt wird — gemessen: 77,9 x 54,8 px bei 22 px Schrift, im Bild bei 32 px
   * 114 x 80 px, also derselbe Kasten mal 32/22. Im leeren Feld ist es die
   * Schreibmarke, deren Oberkante genau dort sitzt, wo die Formel beginnen wird.
   */
  const inkRect = useCallback((): DOMRect | null => {
    const content = mathfieldRef.current?.shadowRoot?.querySelector(".ML__latex");
    return content ? content.getBoundingClientRect() : null;
  }, []);

  /**
   * Abstand der Formelecke zur Rahmenecke, bei jeder Platzierung neu gemessen.
   *
   * Dass der Rahmen dabei wandert, ist gewollt und faellt kaum auf: der Versatz ist
   * gemessen konstant — 26 px, egal ob „x", ein Doppelbruch (78 px hoch) oder eine
   * Summe im Feld steht. Er aendert sich genau einmal, beim ersten Zeichen, weil das
   * leere Feld die Schreibmarke senkrecht mittig fuehrt (34 px). Der Rahmen rueckt
   * dann um 8 px nach — dafuer steht die Formel ab da exakt auf dem Klickpunkt.
   */
  const inkInset = useRef<{ x: number; y: number } | null>(null);
  /** Erst wenn MathLive im DOM haengt, laesst sich die Formelecke messen. */
  const [fieldMounted, setFieldMounted] = useState(false);

  /** Auge am Eingabefeld: zeigt live, was aus dem aktuellen Inhalt beim Tutor ankaeme. */
  const [eyeOpen, setEyeOpen] = useState(false);
  const [liveLatex, setLiveLatex] = useState(() => canonicalizeLatex(initialLatex));

  /**
   * Endgueltige Position, sobald die echte Groesse feststeht.
   *
   * Bewusst gemessen statt geschaetzt: die Hoehe haengt am Eingabefeld, an der
   * Palette und daran, ob die Mathe-Schriften schon geladen sind. Zwei
   * geschaetzte Konstanten lagen daneben — einmal verschwand der Editor hinter
   * der Tastatur, einmal rutschte er vom Klickpunkt weg.
   *
   * Einmaliges Messen reicht nicht: das <math-field> wird erst im Effekt weiter unten
   * eingehaengt, und die Vorschauen wachsen beim Laden der Schriften. Deshalb ein
   * ResizeObserver statt einer Momentaufnahme.
   *
   * Seit Auftrag 40 hat die Palette eine **feste Hoehe**, die nicht davon abhaengt,
   * ob eine Aufgabe geladen ist: die Empfehlung erscheint in einem reservierten
   * Feld, das Erklaerungsfeld ueberlagert die Palette in derselben Groesse. Der
   * Rahmen aendert seine Hoehe deshalb nicht, wenn die Aufgabe laedt — und
   * damit rutscht weder das Feld noch der Vorrat (§4, Eigenschaft 2).
   *
   * Passt der Editor unterhalb des Klickpunkts nicht mehr, wird er nach OBEN geklappt
   * (Unterkante an den Klickpunkt), statt einfach hochgeschoben zu werden — so bleibt
   * er dort verankert, wo geklickt wurde.
   *
   * Assignment 41: "the editor" in the paragraphs above is now the field box
   * alone. The palette left this rectangle, because its height made the flip
   * the rule instead of the exception; its own height is bounded by the room
   * it has. The measuring below is unchanged.
   */
  useLayoutEffect(() => {
    const root = rootRef.current;
    if (!root) return;

    const place = () => {
      const rootRect = root.getBoundingClientRect();
      const { width, height } = rootRect;
      if (height === 0) return;

      /*
       * Angesetzt wird die FORMEL selbst — nicht der aeussere Rahmen und auch nicht
       * die Eingabeflaeche.
       *
       * Beide tragen Polsterung: der Rahmen 10 px, das Feld noch einmal 9 px, und
       * MathLive setzt seinen Inhalt darin senkrecht mittig. Haengt einer der beiden
       * Kaesten am Ankerpunkt, steht die sichtbare Formel um diese Summe daneben —
       * gemessen 4 px nach links und 3,2 px nach oben, plus 11 px Rahmenoberkante
       * ueber der Formel. Genau das war das „immer bisschen drueber".
       *
       * Gemessen und nicht aus dem CSS gerechnet: der Versatz haengt an der
       * Schriftgroesse und daran, was gerade im Feld steht.
       */
      const ink = inkRect();
      if (ink) inkInset.current = { x: ink.left - rootRect.left, y: ink.top - rootRect.top };
      const inset = inkInset.current ?? FIELD_INSET;

      /*
       * Since assignment 41 the root is the FIELD BOX alone — the palette is a
       * surface of its own and hangs outside this rectangle. What is aligned to
       * the clicked point is therefore small again, and the rules (container
       * clamp, keyboard edge, opening upwards only without room, where the
       * palette goes) are `placeEditor()` in `lib/editor-placement.ts`.
       */
      const parent = root.offsetParent as HTMLElement | null;
      const bounds = parent
        ? parent.getBoundingClientRect()
        : { top: 0, width: window.innerWidth, height: window.innerHeight };

      // Decided once the field hangs in the box — before that the box is too
      // low, and a side chosen then could change one frame later.
      // The keyboard is part of the key: showing or hiding it changes the room, and
      // that one move is the learner's own doing.
      const key = `${anchorLeft}:${anchorTop}:${bounds.width}:${bounds.height}:${window.innerHeight}:${keyboardVisible}`;
      const decided = paletteDecision.current?.key === key ? paletteDecision.current.decision : null;

      const placement = placeEditor({
        anchor: { left: anchorLeft, top: anchorTop },
        inset,
        box: { width, height },
        bounds,
        viewportHeight: window.innerHeight,
        keyboardVisible,
        decided,
      });
      const next = { left: placement.left, top: placement.top };

      if (fieldMounted) {
        const { side, rows, wide, reach } = placement.palette;
        paletteDecision.current = { key, decision: { side, rows, wide, reach } };
        // The palette is a child of the root: its corner relative to the box's.
        const layout = {
          ...placement.palette,
          offsetLeft: placement.palette.left - placement.left,
          offsetTop: placement.palette.top - placement.top,
        };
        setPaletteLayout((prev) =>
          prev !== null &&
          prev.side === layout.side &&
          prev.rows === layout.rows &&
          prev.wide === layout.wide &&
          prev.height === layout.height &&
          prev.width === layout.width &&
          prev.offsetTop === layout.offsetTop &&
          prev.offsetLeft === layout.offsetLeft
            ? prev
            : layout,
        );
      }

      // Nur bei echter Aenderung neu rendern — sonst Endlosschleife mit dem Observer.
      setPosition((prev) => (prev.left === next.left && prev.top === next.top ? prev : next));
    };

    place();
    const observer = new ResizeObserver(place);
    observer.observe(root);
    // The window is part of the rules (keyboard edge) — a rotated tablet places anew.
    window.addEventListener("resize", place);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", place);
    };
  }, [anchorLeft, anchorTop, mathFontPx, fieldMounted, inkRect, keyboardVisible]);

  // Follow the keyboard: MathLive reports every change of its geometry.
  useEffect(() => {
    const keyboard = window.mathVirtualKeyboard;
    const sync = () => setKeyboardVisible(keyboard.visible);
    sync();
    keyboard.addEventListener("geometrychange", sync);
    return () => keyboard.removeEventListener("geometrychange", sync);
  }, []);

  const eyeTabs = useMemo(
    () => [
      { id: "text" as const, text: liveLatex ? toInlineMath(liveLatex) : "" },
      { id: "math" as const, text: liveLatex, latex: liveLatex },
    ],
    [liveLatex],
  );

  useEffect(() => {
    setupMathlive();

    const mathfield = new MathfieldElement();
    // Erst mounten, dann konfigurieren: der inlineShortcuts-Getter wirft
    // "Mathfield not mounted", solange das Element nicht im DOM haengt.
    hostRef.current?.appendChild(mathfield);
    mathfield.inlineShortcuts = { ...mathfield.inlineShortcuts, ...CUSTOM_SHORTCUTS };

    // Menue ausduennen. Danach koennen fuehrende/doppelte Trenner uebrig bleiben —
    // die faltet der zweite Durchgang weg.
    const kept = mathfield.menuItems.filter(
      (item) => !("id" in item && typeof item.id === "string" && HIDDEN_MENU_ITEMS.has(item.id)),
    );
    mathfield.menuItems = kept.filter((item, index) => {
      const isDivider = "type" in item && item.type === "divider";
      if (!isDivider) return true;
      const previous = kept[index - 1];
      const previousIsDivider =
        previous !== undefined && "type" in previous && previous.type === "divider";
      return index !== 0 && index !== kept.length - 1 && !previousIsDivider;
    });

    // Nativer MathLive-Platzhalter: LaTeX-faehig, und er verschwindet von selbst,
    // sobald Inhalt im Feld steht. Kein eigener Code noetig.
    mathfield.placeholder = nextEmptyHint(t);
    mathfield.value = initialLatex;

    // "manual": the keyboard appears only on the keyboard button in the field —
    // never by itself on opening, on focus or on inserting a symbol (Lino,
    // 2026-09-21: it used to be shown here on every opening).
    mathfield.mathVirtualKeyboardPolicy = "manual";
    mathfieldRef.current = mathfield;

    const onInput = () => {
      setLiveLatex(canonicalizeLatex(mathfield.getValue(MATHLIVE_FORMATS.source)));
      // Whoever types has gone back to the formula — an armed `i` is forgotten.
      const step = interact(interactionRef.current, { type: "field-input" });
      interactionRef.current = step.state;
      setInteraction(step.state);
    };
    mathfield.addEventListener("input", onInput);

    // Loest eine Neuplatzierung aus: jetzt erst laesst sich die Formelecke messen.
    setFieldMounted(true);

    // Absicherung: ein Fehler aus MathLive darf den React-Baum nicht mitreissen.
    // Ohne die Abmeldung unten warf genau dieser focus()-Aufruf in WebKit/Safari.
    try {
      mathfield.focus();
    } catch (caught) {
      console.warn("MathLive could not focus the input field:", caught);
    }

    return () => {
      mathfield.removeEventListener("input", onInput);
      // Erst abmelden, dann entfernen.
      //
      // MathLive merkt sich global, welches Feld den Fokus hat. Verschwindet ein
      // fokussiertes Feld einfach aus dem DOM, zeigt diese Referenz auf ein bereits
      // zerstoertes Objekt: dessen Model hat keine Rueckreferenz mehr auf sein
      // Mathfield. Der naechste focus() eines NEUEN Feldes laeuft dann beim Abmelden
      // des alten in "undefined is not an object (evaluating 'this.mathfield.options')".
      //
      // Das passiert in einem useEffect — React haengt daraufhin den GESAMTEN Baum
      // aus, inklusive Excalidraw. Genau das war der weisse Bildschirm.
      // In WebKit/Safari bei jedem zweiten Oeffnen reproduzierbar, in Chromium nie.
      try {
        mathfield.blur();
        window.mathVirtualKeyboard.hide();
      } catch (caught) {
        console.warn("MathLive-Aufraeumen unvollstaendig:", caught);
      }

      mathfield.remove();
      mathfieldRef.current = null;
    };
    // Bewusst nur beim Oeffnen — initialLatex ist der Startwert, nicht der State.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const commit = useCallback(() => {
    const mathfield = mathfieldRef.current;
    if (!mathfield) return;

    // Zwei Formate, zwei Aufgaben — die Uebersetzung selbst macht math-notation.ts:
    //   latex-expanded  -> Vertragsform (MathLive-Makros aufgeloest)
    //   latex           -> Rohform fuer den Editor-Roundtrip
    const payload = buildMathPayload({
      expandedLatex: mathfield.getValue(MATHLIVE_FORMATS.source),
      rawLatex: mathfield.getValue(MATHLIVE_FORMATS.raw),
    });

    if (!payload.latex) {
      onCancel();
      return;
    }
    onCommit(payload);
  }, [onCommit, onCancel]);

  /**
   * Gegenstueck zum f(x)-Knopf unter Excalidraws Textfeld: von der Formel zurueck
   * zum Text. Geschriebenes wird uebernommen, danach ist das Textwerkzeug bereit.
   */
  const switchToText = useCallback(() => {
    const mathfield = mathfieldRef.current;
    if (!mathfield) {
      onSwitchToText(null);
      return;
    }
    const payload = buildMathPayload({
      expandedLatex: mathfield.getValue(MATHLIVE_FORMATS.source),
      rawLatex: mathfield.getValue(MATHLIVE_FORMATS.raw),
    });
    onSwitchToText(payload.latex ? payload : null);
  }, [onSwitchToText]);

  /** Vorlage einfuegen, Cursor auf den ersten Platzhalter. */
  const insertNotation = useCallback((template: string) => {
    const mathfield = mathfieldRef.current;
    if (!mathfield) return;

    mathfield.insert(template, { selectionMode: "placeholder", focus: true });
    // insert() loest kein input-Event aus (gemessen) — Zustand also selbst nachziehen.
    setLiveLatex(canonicalizeLatex(mathfield.getValue(MATHLIVE_FORMATS.source)));
  }, []);

  /**
   * One event of the interaction model: advance the state, perform the effect.
   * Every handler below goes through here — there is no second way to insert
   * from the palette and none to open an explanation.
   */
  const send = useCallback(
    (event: InteractionEvent) => {
      const step = interact(interactionRef.current, event);
      interactionRef.current = step.state;
      setInteraction(step.state);
      if (step.effect === null) return;
      if (step.effect.kind === "close-editor") {
        onCancel();
        return;
      }
      // The id resolves in the source that is on the page: the catalog once it
      // is loaded, the quick building blocks before.
      const key = paletteKeyById(catalog, step.effect.id, language, t);
      if (key !== null) insertNotation(key.insert);
    },
    [catalog, insertNotation, language, onCancel, t],
  );

  /**
   * A new catalog is a new set of keys. What the model still holds from the
   * one before — an open explanation, an armed `i`, a named key — belongs to
   * keys that are no longer on the page, so it starts over.
   */
  const shownCatalog = useRef(catalog);
  useEffect(() => {
    if (shownCatalog.current === catalog) return;
    shownCatalog.current = catalog;
    interactionRef.current = INITIAL_INTERACTION;
    setInteraction(INITIAL_INTERACTION);
  }, [catalog]);

  /** One action of a symbol key, translated into the model's event. */
  const onSymbol = useCallback(
    (action: SymbolKeyAction, id: string, key: HTMLElement | null) => {
      if (key !== null) explanationOpener.current = key;
      send({ type: action, id });
    },
    [send],
  );

  const closeExplanation = useCallback(() => send({ type: "close-explanation" }), [send]);

  /**
   * The dialog pattern, both directions. When the panel opens, the focus goes
   * into it — to its close button, so that Escape and Tab start there. When it
   * closes, the focus goes back to the symbol key that opened it — once the
   * palette is visible again, which is only after this render. Not after
   * "Insert": then the formula has the focus, and that is where the learner
   * continues.
   *
   * Here and not in the panel: the panel renders in the Node test run and
   * makes no DOM call.
   */
  const explainedId = interaction.explained;
  useEffect(() => {
    if (explainedId !== null) {
      rootRef.current?.querySelector<HTMLElement>(".symbol-explanation__close")?.focus();
      return;
    }
    const opener = explanationOpener.current;
    explanationOpener.current = null;
    opener?.focus();
  }, [explainedId]);

  const insertExplained = useCallback(() => {
    explanationOpener.current = null;
    send({ type: "insert-explained" });
  }, [send]);

  const toggleClass = useCallback(
    (id: string) => {
      const next = new Set(expanded);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      setExpandedClasses(next);
      setExpanded(next);
    },
    [expanded],
  );

  const togglePalette = useCallback(() => {
    // What lives in the palette goes with it: an open explanation, an armed `i`.
    // Otherwise the next Escape would close something nobody can see.
    if (!paletteHidden) {
      send({ type: "close-explanation" });
      if (interactionRef.current.inspecting) send({ type: "toggle-inspect" });
    }
    setPaletteHidden(!paletteHidden);
    setPaletteHiddenState(!paletteHidden);
  }, [paletteHidden, send]);

  // Enter uebernimmt, Escape bricht ab — im Feld.
  useEffect(() => {
    const mathfield = mathfieldRef.current;
    if (!mathfield) return;

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Enter") {
        event.preventDefault();
        event.stopPropagation();
        commit();
      } else if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        // Escape closes what has opened (assignment 40 §4): first the
        // explanation, then an armed `i`, and only then the editor — sonst
        // verliert man mit einem Escape versehentlich die ganze Eingabe. The
        // order is the model's (`interaction.ts`), not this handler's.
        send({ type: "escape" });
      }
    };

    mathfield.addEventListener("keydown", onKeyDown, { capture: true });
    return () => mathfield.removeEventListener("keydown", onKeyDown, { capture: true });
  }, [commit, send]);

  /**
   * Escape outside the field — on a class row, a symbol, the explanation. The
   * field's own listener stops its events before they reach React, so nothing
   * is handled twice.
   */
  const onRootKeyDown = useCallback(
    (event: React.KeyboardEvent<HTMLDivElement>) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      send({ type: "escape" });
    },
    [send],
  );

  // Klick ausserhalb uebernimmt. Die MathLive-Tastatur haengt am body und zaehlt
  // ausdruecklich NICHT als "ausserhalb".
  useEffect(() => {
    const onPointerDown = (event: PointerEvent) => {
      if (Date.now() - openedAt.current < OPEN_GRACE_MS) return;
      const target = event.target as HTMLElement | null;
      if (!target) return;
      if (rootRef.current?.contains(target)) return;
      if (target.closest(".ML__keyboard, .ML__menu-container, .ML__suggestion-popover")) return;
      if (target.closest(".tutor-eye")) return;
      commit();
    };

    document.addEventListener("pointerdown", onPointerDown, true);
    return () => document.removeEventListener("pointerdown", onPointerDown, true);
  }, [commit]);

  return (
    <div
      className="inline-editor"
      style={{ left: position.left, top: position.top, ["--math-font-size" as string]: `${mathFontPx}px` }}
      ref={rootRef}
      data-glass={darkGlass ? "dark" : undefined}
      onKeyDown={onRootKeyDown}
    >
      {/*
        The FIELD BOX — what hangs on the clicked point (assignment 41). It is
        the only thing in the flow of the root, so the root's rectangle is this
        box: that is what the placement measures and what the ink inset refers
        to. The palette below is positioned out of it.
      */}
      <div className="inline-editor__box">
        <TutorEye
          tabs={eyeTabs}
          resetKey="editor"
          variant="editor"
          open={eyeOpen}
          onOpenChange={setEyeOpen}
        />
        <div className="inline-editor__field" ref={hostRef} />

        <div className="inline-editor__bar">
          <button
            type="button"
            className="palette-switch inline-editor__palette-toggle"
            aria-expanded={!paletteHidden}
            title={t(paletteHidden ? "palette.show" : "palette.hide")}
            onMouseDown={(event) => event.preventDefault()}
            onClick={togglePalette}
          >
            {paletteHidden ? "▸" : "▾"} {t("palette.symbols")}
          </button>
          <span className="inline-editor__hint">
            <kbd>Enter</kbd> {t("editor.commit")} · <kbd>Esc</kbd> {t("editor.cancel")}
          </span>
          <div className="inline-editor__actions">
            <button
              type="button"
              className="btn btn-ghost math-to-text"
              title={t("mathToText.label")}
              aria-label={t("mathToText.label")}
              // Ohne preventDefault verliert das Feld den Fokus, bevor wir seinen
              // Inhalt auslesen koennen.
              onMouseDown={(event) => event.preventDefault()}
              onClick={switchToText}
              disabled={busy}
            >
              <TextToolGlyph />
            </button>
            <button type="button" className="btn btn-ghost" onClick={onCancel} disabled={busy}>
              {t("editor.buttonCancel")}
            </button>
            <button type="button" className="btn btn-primary" onClick={commit} disabled={busy}>
              {busy ? "…" : isEdit ? t("editor.buttonReplace") : t("editor.buttonInsert")}
            </button>
          </div>
        </div>
      </div>

      {/*
        Die Symbolpalette — Auftrag 40: zwei Orte, zwei Fragen.

        OBEN die Empfehlung („Was braucht diese Aufgabe?"): die Klassen des
        Subexercise nach der Palettenregel, in einem Feld fester Hoehe. Ohne
        Aufgabe steht dort ein Satz; die Hoehe bleibt — so rutscht nichts, wenn
        die Aufgabe laedt. UNTEN der Vorrat („Was gibt es ueberhaupt?"): alle
        Klassen des Katalogs, jede aufklappbar bis zum Symbol, an jedem das i.
        Beides steht immer da, auch waehrend im Feld schon etwas steht — ein
        Symbol wird auch mitten in einer Formel gebraucht.

        Ueber die Empfehlung sagt die Oberflaeche nur, was sie ist. Waechst die
        Klassenliste einer Teilaufgabe (B-4), aendert sich die Empfehlung — und
        genau das bleibt unkommentiert: kein „neu", kein Abzeichen. Punkt 9 der
        neun Grenzen: der Client sagt ueber eine Loesung nichts.

        Assignment 41: the palette is a surface of its OWN — below the field
        box, or above it when there is no room below; never across it, so the
        clicked point stays visible. Its height comes from the room it has
        (`paletteLayout`), its rows are decided once per opening. At its head
        the info line with the one `i`; "an jedem das i" above is history.

        Order 49b: what stands IN the surface is `SymbolPalette.tsx` — the base
        symbols, the recommendation and the stock from the catalog the host
        delivered, or the quick building blocks while there is none. This
        component gives it the surface (side, size, rows) and performs what its
        keys ask for.
      */}
      {!paletteHidden && paletteLayout !== null && (
        <SymbolPalette
          catalog={catalog}
          classIds={klassen}
          wholeTopics={alleZeigen}
          expanded={expanded}
          interaction={interaction}
          language={language}
          t={t}
          sample={sampleExplanation}
          preview={previewHtml}
          className={[
            "symbol-palette",
            `symbol-palette--${paletteLayout.side}`,
            paletteLayout.wide ? "symbol-palette--wide" : "",
          ]
            .filter(Boolean)
            .join(" ")}
          style={{
            height: paletteLayout.height,
            top: paletteLayout.offsetTop,
            left: paletteLayout.offsetLeft,
            width: paletteLayout.width,
            ["--palette-rows" as string]: paletteLayout.rows,
          }}
          onSymbol={onSymbol}
          onToggleInspect={() => send({ type: "toggle-inspect" })}
          onToggleClass={toggleClass}
          onToggleWholeTopics={() => setVolleVereinigung(!alleZeigen)}
          onInsertExplained={insertExplained}
          onCloseExplanation={closeExplanation}
        />
      )}
      </div>
    );
  }
