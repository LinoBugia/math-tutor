/**
 * Arbeitskontext des Tutors mit Dirty-Marker und vorbereitender Pipeline —
 * Folgeauftrag `11-m4a-dirty-context-marker-protocol.md`, §4.
 *
 * Der Unterschied zum Vorgaenger ist der Zeitpunkt der Arbeit. Frueher hielt dieses
 * Modul einen dauerhaft warmen Wert, den jeder Userturn abholte. Jetzt gilt:
 *
 *   Canvas unveraendert  → keine Pipeline, kein Tool, keine Arbeit
 *   Canvas veraendert    → beim Senden startet die Vorbereitung, der Turn geht
 *                          markiert raus, das Tool wartet nur noch auf das Ergebnis
 *
 * Damit kostet der Normalfall nichts, und der teure Fall laeuft parallel zum
 * Netzwerkweg der Nutzerfrage statt danach.
 *
 * **Zwei getrennte Besitzverhaeltnisse** (Auftrag 11 §3, unveraendert seit
 * Auftrag 23):
 *
 *   canvas_markdown, context_revision, context_status  gehoeren diesem Refresh
 *   subexercise_id, subexercise_md                     gehoeren dem Sessionstart
 *
 * Der Canvas-Refresh fasst die beiden letzten nie an. Sie kommen seit Auftrag 32b
 * aus der Wahl einer Teilaufgabe (`features/oracle/`, nach einem Upload an
 * Modul A), die sie ueber `setSessionExercise()` setzt; bis dahin sind es
 * kontrollierte Vorgabewerte. **Die Grenze ist dieselbe wie in Auftrag 23 — es
 * haben nur die Namen gewechselt** (Redesign §9.2).
 *
 * **Die Loesung gehoert NICHT dazu und stand hier zuletzt in Auftrag 19.**
 * `solution_markdown` ist mit Auftrag 23 vollstaendig ausgebaut — nicht geleert,
 * sondern entfernt: Feld, Typ und Mockwert. Grund ist Invariante S aus
 * `REDESIGN-2026-08-28-ORACLE-PIPELINE.md` §2. Weil
 * Conversation-Initiation-Webhooks fuer WebRTC-/SDK-Sitzungen nicht laufen, kommt
 * **jede** Session-Start-Dynamic-Variable aus dem Browser; eine geheime
 * Session-Start-Variable kann es deshalb nicht geben. Die Loesung erreicht den
 * Agenten ausschliesslich server-zu-server ueber das Webhook-Tool `get_solution`.
 * Der Client stoesst die Berechnung nur an und erfaehrt allein, OB sie fertig ist.
 *
 * Bewusst frameworkneutral: kein React, kein Excalidraw, kein ElevenLabs. M2b/M2c
 * ersetzen spaeter **nur** die Pipeline (`setCanvasPipeline`), nicht diese Mechanik.
 */

/*
 * Dieses Modul haelt Singleton-Zustand: den zugestellten Stand, die Dirty-Marke,
 * die laufende Vorbereitung und die Abonnenten. Ein Hot-Update wuerde daraus zwei
 * Instanzen machen — der Canvas markierte die eine dirty, der Agent laese die
 * andere, und es ginge nie wieder ein Marker hinaus. Das sieht im Betrieb aus wie
 * „der Tutor bekommt keine Updates mehr" und ist beim Entwickeln genau einmal
 * lehrreich; deshalb laedt das Modul die Seite stattdessen neu.
 *
 * `invalidate()` reicht dafuer nicht: es reicht die Aktualisierung nur an die
 * Importeure weiter, und die erste Komponentendatei auf dem Weg nach oben faengt
 * sie per React Fast Refresh ab — der Reload kaeme nie an. Nachgemessen.
 *
 * Betroffen ist nur eine Aenderung an DIESER Datei; unveraenderte Module werden
 * von Vite nicht neu ausgefuehrt und behalten ihre Instanz.
 *
 * Nur im Dev-Server: `import.meta.hot` gibt es im Produktionsbuild nicht, der
 * Zweig faellt beim Bauen weg.
 */
if (import.meta.hot) {
  /*
   * Der Aufruf steht bewusst woertlich da: Vite erkennt ein selbst-akzeptierendes
   * Modul beim Parsen. Hinter einer Variablen versteckt, wuerde er nicht greifen.
   *
   * `globalThis` statt `window`, damit dieses Modul ohne DOM-Typen auskommt — es
   * laeuft auch im Node-Testlauf, und genau das soll so bleiben.
   */
  import.meta.hot.accept(() => {
    (globalThis as unknown as { location: { reload(): void } }).location.reload();
  });
}

export type CanvasContextStatus = "ready" | "stale" | "failed";

/** Was das Client Tool zurueckgibt — genau diese drei Felder (Auftrag §3). */
export type CanvasContextPayload = {
  canvas_markdown: string;
  context_revision: string;
  context_status: CanvasContextStatus;
};

/**
 * Was der Sessionstart besitzt und der Canvas-Refresh nie ueberschreibt.
 *
 * **Zwei Felder, und seit Redesign §9.2 heissen sie `subexercise_id` und
 * `subexercise_md`** — vorher `oracle_session_id` und `exercise_markdown`. Die
 * Sitzung als Griff ist fort; adressiert wird die Teilaufgabe, und die
 * ueberlebt einen Prozessneustart.
 *
 * `subexercise_id` ist die opake Kennung der Teilaufgabe. Sie darf ausdruecklich
 * im Browser liegen: ohne das Agent-Secret aus Auftrag 22 oeffnet sie nichts,
 * sie ist hochentropisch und traegt keine ableitbare Bedeutung. Der Agent
 * braucht sie, damit `get_solution` weiss, welche Teilaufgabe gemeint ist.
 *
 * Ein Loesungsfeld gibt es hier nicht und darf hier nie wieder entstehen —
 * `scripts/verify-solution-free.mjs` und `tests/solution-free.test.ts` halten das
 * fest.
 */
export type SessionContext = {
  subexercise_id: string;
  subexercise_md: string;
};

/** Zusammengesetzte Sicht — nur zur Anzeige in den Demos, nie fuer den Agenten. */
export type TutorContextView = CanvasContextPayload & SessionContext;

/** Der Zustand, den der Adapter beim Senden abfragt (Auftrag §4). */
export type ContextRefreshState = {
  /** Die Revision, um die es gerade geht: bei `dirty` die naechste, sonst die geltende. */
  revision: string;
  dirty: boolean;
  pendingContext: Promise<CanvasContextPayload> | null;
};

/** Ergebnis eines Tool-Aufrufs samt Messwerten fuer den Nachweis (§7). */
export type CanvasContextResult = {
  payload: CanvasContextPayload;
  /** Wartezeit im Tool. 0 heisst: die Pipeline war beim Aufruf schon fertig. */
  waitedMs: number;
  /** Gab es eine vorbereitete Pipeline? `false` = Aufruf ohne vorherigen Marker. */
  hadPending: boolean;
  /** Gesamtlaufzeit der Pipeline, wenn eine lief. */
  pipelineMs: number | null;
};

/**
 * Die Einspeisestelle fuer M2b/M2c: liefert das Canvas-Markdown der genannten
 * Revision. Alles, was dauert — OCR, Transkription, Zusammenfassung — gehoert
 * hierhin und **nicht** in den Tool-Handler.
 */
export type CanvasPipeline = (revision: string) => Promise<string>;

/**
 * Was bei `stale`/`failed` hinausgeht.
 *
 * Bewusst LEER statt „der letzte bekannte Stand": ein Tutor, der veralteten
 * Canvas-Inhalt bekommt, kann nicht merken, dass er veraltet ist — er wuerde ueber
 * eine Aufgabe sprechen, die nicht mehr auf dem Blatt steht (Auftrag §4.6).
 */
const LEER = "";

/**
 * Die gewaehlte Teilaufgabe und ihr Text. Sie wechseln waehrend des
 * Canvas-Refresh **nicht** — genau das ist die Eigenschaft, die Auftrag 11 §3
 * verlangt und §8 nachgefragt haben will. Geaendert werden sie ausschliesslich
 * ueber `setSessionExercise()`, also durch eine ausdrueckliche Wahl.
 */
let session: SessionContext = {
  subexercise_id: "",
  subexercise_md: "Solve the linear equation $2x + 6 = 14$ for $x$.",
};

/** Der Anfangsstand, auf den `reset()` zurueckfaellt. */
const SESSION_VORGABE: SessionContext = { ...session };

/**
 * Der Canvas waechst, waehrend die Schuelerin rechnet — dieselbe Aufgabe, mehr
 * Handschrift. Die Staende unterscheiden sich deutlich voneinander, damit am
 * Tutorverhalten ablesbar ist, ob er wirklich die neue Revision benutzt oder aus
 * dem Gespraechsverlauf antwortet (Auftrag §7, Fall „r1 → r2").
 */
const MOCK_CANVAS: readonly string[] = [
  ["# Worksheet", "", "Handwriting on the sheet:", "", "- $2x + 6 = 14$ (copied down)"].join("\n"),
  [
    "# Worksheet",
    "",
    "Handwriting on the sheet:",
    "",
    "- $2x + 6 = 14$",
    "- below it: $2x = 8$",
  ].join("\n"),
  [
    "# Worksheet",
    "",
    "Handwriting on the sheet:",
    "",
    "- $2x + 6 = 14$",
    "- $2x = 8$",
    "- $x = 8 - 2$  ← crossed out, a question mark next to it",
  ].join("\n"),
  [
    "# Worksheet",
    "",
    "Handwriting on the sheet:",
    "",
    "- $2x + 6 = 14$",
    "- $2x = 8$",
    "- $x = 4$",
    "- check started: $2 \\cdot 4 + 6 = \\ldots$",
  ].join("\n"),
];

type Listener = (view: TutorContextView) => void;

/** Der Stand, den der Tutor zuletzt bekommen hat. */
let committed: CanvasContextPayload = {
  canvas_markdown: MOCK_CANVAS[0],
  context_revision: "r1",
  context_status: "ready",
};

/**
 * Zaehler der fachlichen Canvas-Aenderungen seit dem Start.
 *
 * Zwei Aufgaben, dieselbe Zahl: die Mock-Pipeline liest daraus, welchen
 * Beispielstand sie liefert, und `awaitPreparedCanvasContext` erkennt daran, ob
 * der Canvas waehrend einer laufenden Vorbereitung weitergeschrieben wurde. Mit
 * der echten Pipeline zaehlt nur noch die zweite Aufgabe.
 */
let entwurfsStand = 0;
let dirty = false;
let staleErzwungen = false;

type Pending = {
  revision: string;
  promise: Promise<CanvasContextPayload>;
  startedAt: number;
  /** Welchen Canvas-Stand diese Pipeline liest — siehe `beginContextPreparation`. */
  stand: number;
  /** Wird beim Aufloesen gefuellt; Objekt, damit die Promise es schreiben kann. */
  messung: { pipelineMs: number | null };
};
let pending: Pending | null = null;

const listeners = new Set<Listener>();

/*
 * Stellschrauben fuer den Nachweis (§7). Im echten Betrieb: 40 ms Mock-Laufzeit,
 * kein erzwungener Fehler.
 */
export const pipelineKnobs = { delayMs: 40, shouldFail: false };

/** Die Vorgabe-Pipeline: schneller Mock. M2b ersetzt sie ueber `setCanvasPipeline`. */
const mockPipeline: CanvasPipeline = async () => {
  if (pipelineKnobs.delayMs > 0) {
    await new Promise((resolve) => setTimeout(resolve, pipelineKnobs.delayMs));
  }
  if (pipelineKnobs.shouldFail) throw new Error("pipeline_failed");
  return MOCK_CANVAS[entwurfsStand % MOCK_CANVAS.length];
};

let pipeline: CanvasPipeline = mockPipeline;

function revisionsNummer(revision: string): number {
  return Number(revision.replace(/^r/, "")) || 1;
}

function naechsteRevision(): string {
  return `r${revisionsNummer(committed.context_revision) + 1}`;
}

function ansicht(): TutorContextView {
  return { ...committed, ...session };
}

function publish(): void {
  const view = ansicht();
  for (const listener of listeners) listener(view);
}

/**
 * Was das Tool liefert, wenn nichts vorbereitet wurde.
 *
 * Die Regel dahinter: **`ready` nur bei sauberem Canvas.** Ist der Canvas dirty und
 * es kam trotzdem ein Tool-Aufruf (Dashboard falsch konfiguriert, Marker verloren),
 * waere der geltende Stand bereits ueberholt — dann geht er nicht hinaus.
 */
function rueckfallNutzlast(): CanvasContextPayload {
  if (staleErzwungen || dirty) {
    return {
      canvas_markdown: LEER,
      context_revision: committed.context_revision,
      context_status: "stale",
    };
  }
  return committed;
}

export const tutorContextCache = {
  /** Anzeige fuer die Demos — nie der Weg zum Agenten. */
  getCurrent(): TutorContextView {
    return ansicht();
  },

  getSession(): SessionContext {
    return { ...session };
  },

  /**
   * Die Sessionstart-Felder setzen — die Einspeisestelle der Aufgabenwahl
   * (Auftrag 32b; vorher die Erfassung aus Auftrag 23 §3.3).
   *
   * Das Gegenstueck zu `setCanvasPipeline`: wer die Quelle stellt, stellt auch
   * den Startwert. `useOracleUpload` ruft das einmal beim Mount mit leeren
   * Werten — sonst stuende in der Haupt-App weiter der Vorgabetext dieses
   * Moduls und der Tutor bekaeme eine Aufgabe, die auf keinem Blatt steht — und
   * danach bei jeder Wahl einer Teilaufgabe mit deren Kennung und Text.
   *
   * **Es aendert ausschliesslich Sessionstart-Felder.** Weder `canvas_markdown`
   * noch `context_revision` noch `context_status` werden beruehrt, nichts wird
   * dirty markiert und keine Vorbereitung gestartet. Die Grenze zwischen
   * Refresh- und Sessionstart-Besitz bleibt genau dort, wo sie war.
   */
  setSessionExercise(next: SessionContext): void {
    session = { ...next };
    publish();
  },

  getState(): ContextRefreshState {
    return {
      revision: dirty ? (pending?.revision ?? naechsteRevision()) : committed.context_revision,
      dirty,
      pendingContext: pending?.promise ?? null,
    };
  },

  /**
   * Eine Canvas-/Ink-Aenderung markiert die naechste Revision als dirty (§4.1).
   *
   * Mehrere Aenderungen vor dem Senden fallen bewusst zu **einer** Revision
   * zusammen: der Tutor bekommt den Stand beim Fragen, nicht jeden Zwischenschritt.
   * Es wird hier nichts berechnet und nichts gestartet — nur ein Vermerk.
   */
  markCanvasDirty(): void {
    entwurfsStand += 1;
    dirty = true;
    staleErzwungen = false;
    publish();
  },

  /**
   * Startet die vorbereitende Pipeline und gibt die Revision fuer den Marker
   * zurueck (§4.2 und §4.3).
   *
   * Aufgerufen wird das beim echten `sendText()` — und nur dann. Die Funktion
   * **wartet nicht**: sie legt die Promise ab und kehrt sofort zurueck, damit der
   * markierte Turn sofort rausgehen kann und die Pipeline daneben laeuft.
   */
  beginContextPreparation(): string {
    if (!dirty) return committed.context_revision;

    /*
     * Eine laufende Vorbereitung wird wiederverwendet — aber nur, wenn sie noch
     * denselben Canvas-Stand liest. Wurde der Turn nie vom Tool abgeholt (Agent
     * getrennt, Condition falsch) und in der Zwischenzeit weitergeschrieben, waere
     * ihr Ergebnis bereits ueberholt; dann wird sie ersetzt. Die Revision bleibt
     * dieselbe, weil sie nie zugestellt wurde.
     */
    if (pending && pending.stand === entwurfsStand) return pending.revision;

    const revision = pending?.revision ?? naechsteRevision();
    const startedAt = Date.now();
    const messung: { pipelineMs: number | null } = { pipelineMs: null };
    const stand = entwurfsStand;

    const promise = pipeline(revision)
      .then((canvas): CanvasContextPayload => {
        messung.pipelineMs = Date.now() - startedAt;
        return { canvas_markdown: canvas, context_revision: revision, context_status: "ready" };
      })
      .catch((): CanvasContextPayload => {
        messung.pipelineMs = Date.now() - startedAt;
        // Auftrag §4.6: sicherer Zustand ohne alten Canvas-Inhalt.
        return { canvas_markdown: LEER, context_revision: revision, context_status: "failed" };
      });

    pending = { revision, promise, startedAt, stand, messung };
    publish();
    return revision;
  },

  /**
   * Der Tool-Handler. Er **wartet nur** — er startet nichts (§4.4).
   *
   * Ist die Pipeline schon fertig, kostet das nichts; laeuft sie noch, ist die
   * Wartezeit genau der Rest, den der parallele Start eingespart hat.
   */
  async awaitPreparedCanvasContext(requestedRevision?: string): Promise<CanvasContextResult> {
    const eintrag = pending;

    if (!eintrag || (requestedRevision && requestedRevision !== eintrag.revision)) {
      return { payload: rueckfallNutzlast(), waitedMs: 0, hadPending: false, pipelineMs: null };
    }

    const wartebeginn = Date.now();
    const payload = await eintrag.promise;
    const waitedMs = Date.now() - wartebeginn;
    pending = null;

    if (payload.context_status === "ready") {
      committed = payload;
      /*
       * Sauber ist der Canvas nur, wenn er sich seit dem Start DIESER Vorbereitung
       * nicht weiterbewegt hat (Auftrag 12, §4.B und Nachweis 9).
       *
       * Der Fall ist real: die Schuelerin schreibt weiter, waehrend der Tutor noch
       * auf das Tool wartet. Der Stand, der gleich hinausgeht, ist dann bereits
       * der vorletzte. Wuerde `dirty` hier bedingungslos fallen, gaelte die neuere
       * Zeile als zugestellt — der naechste Turn traege keinen Marker, und der
       * Tutor spraeche ueber ein Blatt, auf dem inzwischen mehr steht. Der
       * Zaehler `entwurfsStand` ist genau dafuer da: er zaehlt fachliche
       * Aenderungen, `pending.stand` haelt seinen Wert beim Pipelinestart fest.
       */
      dirty = entwurfsStand !== eintrag.stand;
    } else {
      /*
       * Fehlgeschlagen: die Revision gilt als nicht zugestellt. `committed` bleibt
       * stehen, `dirty` bleibt gesetzt — der naechste markierte Turn versucht es
       * erneut. Hinaus geht trotzdem der leere `failed`-Stand, nie der alte Inhalt.
       */
      dirty = true;
    }
    publish();

    return { payload, waitedMs, hadPending: true, pipelineMs: eintrag.messung.pipelineMs };
  },

  /** Dev-Schalter fuer den Sicherheitsnachweis: erzwingt leere Werte. */
  setStale(next: boolean): void {
    staleErzwungen = next;
    if (next) {
      committed = {
        canvas_markdown: LEER,
        context_revision: committed.context_revision,
        context_status: "stale",
      };
    }
    publish();
  },

  /**
   * Die Einspeisestelle fuer die echte Arbeitsflaeche (Auftrag 12, §4.B) und
   * spaeter fuer M2b/M2c.
   *
   * `initialCanvasMarkdown` ist der Anfangsstand derselben Quelle. Ohne ihn
   * stuende im Cache weiter der Mock-Canvas, den dieses Modul fuer die Demos
   * mitbringt — und die Haupt-App zeigte in ihrer Statuszeile eine Aufgabe an,
   * die auf ihrem Blatt gar nicht steht. Wer die Pipeline stellt, stellt auch
   * den Startwert.
   *
   * Die Revision bleibt dabei `r1` und der Zustand `ready`: ein leeres Blatt ist
   * kein veralteter Stand, und der erste Turn soll ohne Tool auskommen
   * (Nachweis 1).
   */
  setCanvasPipeline(next: CanvasPipeline, initialCanvasMarkdown?: string): void {
    pipeline = next;
    if (initialCanvasMarkdown !== undefined) {
      committed = { ...committed, canvas_markdown: initialCanvasMarkdown };
      publish();
    }
  },

  subscribe(listener: Listener): () => void {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },

  /** Nur fuer Tests: zurueck auf den Anfangszustand. */
  reset(): void {
    committed = { canvas_markdown: MOCK_CANVAS[0], context_revision: "r1", context_status: "ready" };
    session = { ...SESSION_VORGABE };
    entwurfsStand = 0;
    dirty = false;
    staleErzwungen = false;
    pending = null;
    pipelineKnobs.delayMs = 40;
    pipelineKnobs.shouldFail = false;
    pipeline = mockPipeline;
    publish();
  },
};
