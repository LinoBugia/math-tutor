/**
 * Der Ablauf eines Uploads — Auftrag 32b, gegen Redesign §4, §9 und §9.2.
 *
 * ```text
 * ausdrueckliche Nutzeraktion (Datei waehlen)
 *   → POST /api/exercises          EIN Vision-Lauf, er kostet Geld
 *   → GET  /api/exercises/{id}     kostenlos, und der einzige Anzeigeweg
 *   → Teilaufgaben anzeigen, der Lernende waehlt eine
 *   → applySession({ subexercise_id, subexercise_md })
 * ```
 *
 * **Warum das hier steht und nicht im Hook.** Dieselbe Entscheidung wie bei
 * `turnPipeline.ts`: die Eigenschaften, auf die es ankommt — genau ein
 * Vision-Lauf je Upload, kein Aufruf bei Canvasaenderung, kein Retry-Sturm,
 * eine abgewiesene Datei ohne rohen Fehler — lassen sich an einem laufenden
 * Host weder zuverlaessig herstellen noch kostenlos wiederholen. Als
 * eingespeiste Funktionen sind sie im Node-Testlauf deterministisch.
 *
 * **Es gibt hier keinen zweiten Chat- oder WebRTC-Zustand.** Dieses Modul kennt
 * weder ElevenLabs noch die Turn-Pipeline. Sein einziger Draht dorthin ist
 * `applySession` — es schreibt die beiden Sessionstart-Felder in den
 * Kontextcache, und die Conversation liest sie beim naechsten Start.
 *
 * ## Zwei Eigenschaften, die dieses Modul ausmachen
 *
 * **Der Anzeigeweg ist genau einer.** Die Antwort auf `POST` traegt bereits die
 * ganze Ansicht — der Host antwortet auf beiden Routen mit demselben Modell.
 * Angezeigt wird trotzdem, was `GET` zurueckgibt, und aus dem `POST` wird nur
 * die `exerciseId` genommen. Grund: So kann die Anzeige nach einem frischen
 * Upload gar nicht von der beim spaeteren Nachschlagen abweichen, und der
 * Client belegt nebenbei, dass die Eintraege wirklich in der Datenbank stehen.
 * Der zweite Aufruf ist ein Nachschlagen, kein Providerlauf: er kostet nichts.
 *
 * **Ueber die Loesung steht hier nichts.** Kein Feld, kein Zustand, kein
 * Zaehler. Seit Auftrag 29 lazy loest, weiss der Browser ueber eine Loesung
 * nicht einmal mehr, OB es sie gibt — und das ist die schaerfste Fassung des
 * Anzeigegrundsatzes aus `CLIENT-REVIEW-23.md` §8.1 Punkt 9: nicht ein
 * Zustandswort, sondern keines.
 *
 * ## Der Wiedereinstieg — Auftrag 37 §4
 *
 * ```text
 * ausdrueckliche Nutzeraktion (ein Blatt aus der Liste waehlen)
 *   → GET  /api/exercises/{id}     kostenlos, derselbe Anzeigeweg
 *   → ab hier alles wie nach einem Upload
 * ```
 *
 * `open()` ist `upload()` **ohne den ersten Schritt**. Beide enden in `zeige()`,
 * und nur dort wird angezeigt: Der Zustand nach dem Waehlen ist deshalb nicht
 * „aehnlich" wie nach einem Upload, sondern entsteht in denselben Zeilen —
 * dieselben Sessionstart-Felder werden geleert, dieselbe Ansicht wird
 * uebernommen, es wird nicht vorausgewaehlt. `tests/oracle-reentry.test.ts`
 * haelt beide Zustaende als Gleichheit gegeneinander.
 *
 * Der Weg kostet nichts: kein Vision-Lauf (`stats().uploads` bleibt stehen),
 * und `get_solution` gibt eine vorhandene Fassung heraus, ohne neu zu loesen.
 * Dass es eine gibt, erfaehrt der Browser dabei nicht.
 *
 * ## The third way — Markdown (order 55 §3)
 *
 * ```text
 * explicit user action (text typed or a .md file chosen, then "Create sheet")
 *   → POST /api/exercises/markdown   no vision run, costs nothing
 *   → GET  /api/exercises/{id}       the same way to the display
 *   → from here on everything as after an upload
 * ```
 *
 * `submitMarkdown()` ends in `zeige()` like the other two. Three ways in, one
 * way to the display — "after each of the three ways the state is the same"
 * (order 55 §3) is a property of these lines, not of three careful copies.
 *
 * ## What that equality holds — and what it does not (order 37a, F-1 and F-2)
 *
 * **Per code path, not per data (F-2).** The state after choosing a sheet is
 * built in the same lines as after uploading it; the data need not be the
 * same. Re-entering a sheet that has been solved brings the symbol classes that
 * modules B and C added since (exception B-4): a larger palette than the upload
 * of the same sheet showed. Decided admissible (`ABNAHME-37-2026-09-11.md` §5):
 * the palette follows the solution path, and the browser holds no earlier state
 * to compare it with. "The same state as after an upload" is a statement about
 * the code path, not about the view.
 *
 * **The view is taken over unfiltered (F-1).** `uebernimm()` stores
 * `ansicht.subexercises` exactly as the host sends them. Unlike the exercise
 * list — `eintragAus()` in `exerciseList.ts` keeps an allowlist of four fields —
 * there is no second bolt here: whatever a host puts into a subexercise reaches
 * this state. Point 9 of the nine limits (`CLIENT-REVIEW-23.md` §8.1: nothing
 * about the solution) therefore holds on the re-entry path **because the host
 * sends no solution content in this view** — `extra="forbid"` and closed field
 * sets in `tests/oracle/test_invariante_s_routen.py`. The list's client-side
 * allowlist is not the defence of this path, and nobody should count on it as
 * one.
 */
import type { ExerciseUpload, OracleClient } from "./oracle-client";
import { OracleRequestError } from "./oracle-client";
import type { ExerciseView, OracleErrorCode, SubexerciseView } from "./contract";

/**
 * `opening` ist das Nachschlagen eines vorhandenen Blattes (Auftrag 37). Ein
 * eigener Wert und nicht `uploading`, weil die Oberflaeche sonst „Reading the
 * sheet" zeigte, waehrend nichts gelesen wird — und weil nur `uploading` Geld
 * kostet.
 *
 * `creating` is the Markdown entry of order 55 — its own value for the same
 * reason: nothing is read by a model, nothing costs money.
 */
export type OracleUploadPhase = "idle" | "uploading" | "opening" | "creating" | "ready" | "failed";

/**
 * Was schiefging — **strukturiert, nicht als Satz**.
 *
 * Der Host schickt einen deutschen Text mit; angezeigt wird er nie (Auftrag 36:
 * die Produktsprache ist Englisch, und ein Antwortkoerper ist untrusted data).
 * Die Oberflaeche bildet `code` und `reason` ueber `i18n.ts` auf einen eigenen
 * Satz ab — deshalb steht hier kein `message`-Feld.
 */
export type OracleUploadError = {
  /** `null`, wenn die Anfrage gar nicht erst ankam (Netz, CORS, Abbruch). */
  code: OracleErrorCode | null;
  /** Der Ablehnungsgrund des Dateitors, wenn der Host einen nennt. */
  reason: string | null;
};

/**
 * Der Zustand der Oberflaeche — **abschliessend**.
 *
 * Die Feldliste ist die Weissliste dieses Moduls, und
 * `tests/oracle-upload.test.ts` prueft sie erschoepfend gegen genau diese
 * Namen. Ein Feld ueber die Loesung — `solutionState`, `preparing`,
 * `hasSolution`, `sol_counter` — kann deshalb nicht still dazukommen: es macht
 * die Zusicherung rot, egal wie es heisst.
 */
export type OracleUploadState = {
  phase: OracleUploadPhase;
  /** Die Kennung des hochgeladenen Blattes, oder `""`. */
  exerciseId: string;
  /** Der Dateiname, wie der Host ihn uebernommen hat. */
  sourceFile: string;
  /** Die Teilaufgaben, in der Reihenfolge des Blattes. Nie eine Loesung. */
  subexercises: readonly SubexerciseView[];
  /** Die gewaehlte Teilaufgabe, oder `""`. Sie ist die Session-Start-Kennung. */
  selectedSubexerciseId: string;
  error: OracleUploadError | null;
};

export type OracleUploadStats = {
  /** Vision-Laeufe. Muss der Zahl ausdruecklicher Uploads entsprechen. */
  uploads: number;
  /** Nachschlagevorgaenge. Kostenlos, aber gezaehlt — sie sind der Anzeigeweg. */
  fetches: number;
};

export type OracleUploadDeps = {
  client: OracleClient;
  /** Die beiden Sessionstart-Felder in den Kontextcache schreiben. */
  applySession: (session: { subexercise_id: string; subexercise_md: string }) => void;
};

const LEER: OracleUploadState = {
  phase: "idle",
  exerciseId: "",
  sourceFile: "",
  subexercises: [],
  selectedSubexerciseId: "",
  error: null,
};

/**
 * Aus einem gefangenen Wurf einen strukturierten Fehler machen.
 *
 * Ein `OracleRequestError` traegt Code und Grund; alles andere ist ein
 * Netzfehler, ein Abbruch oder etwas, das der Client nicht deuten kann — dann
 * bleiben beide Felder leer und die Oberflaeche zeigt ihren allgemeinen Satz.
 * Der Text des Wurfs wird ausdruecklich **nicht** uebernommen.
 *
 * Exportiert, weil die Aufgabenliste (`exerciseList.ts`) dieselbe Abbildung
 * braucht — eine zweite Fassung waere die Stelle, an der doch einmal ein Text
 * des Hosts durchrutscht.
 */
export function fehlerAus(caught: unknown): OracleUploadError {
  if (caught instanceof OracleRequestError) {
    return { code: caught.code, reason: caught.reason };
  }
  return { code: null, reason: null };
}

export function createOracleUpload(deps: OracleUploadDeps) {
  let state: OracleUploadState = { ...LEER };
  const stats: OracleUploadStats = { uploads: 0, fetches: 0 };
  const listeners = new Set<(state: OracleUploadState) => void>();

  /**
   * Laeuft gerade ein Upload?
   *
   * Der Waechter ist kein Komfort, sondern Kostenschutz: zwei schnelle Klicks
   * waeren sonst zwei Vision-Laeufe. Er wird im `finally` zurueckgenommen,
   * damit ein Fehlschlag keinen Zustand ohne Ausweg hinterlaesst — dieselbe
   * Lehre wie bei der Markersperre in `useTutorAgent.ts`.
   */
  let laeuft = false;

  function publish(next: Partial<OracleUploadState>): void {
    state = { ...state, ...next };
    for (const listener of listeners) listener(state);
  }

  function uebernimm(ansicht: ExerciseView): void {
    publish({
      phase: "ready",
      exerciseId: ansicht.exerciseId,
      sourceFile: ansicht.sourceFile,
      subexercises: ansicht.subexercises,
      /*
       * **Es wird nicht vorausgewaehlt**, auch nicht bei genau einer
       * Teilaufgabe. Der Sessionstart traegt, was der Lernende gewaehlt hat;
       * eine stille Wahl waere eine Aussage des Clients darueber, worueber
       * gleich gesprochen wird.
       */
      selectedSubexerciseId: "",
      error: null,
    });
  }

  /**
   * **Der eine Anzeigeweg** — nach einem Upload und nach einer Wahl aus der Liste.
   *
   * Hier und nur hier wird ein Blatt zur Anzeige: nachschlagen, die
   * Sessionstart-Felder leeren, die Ansicht uebernehmen. `upload()` und
   * `open()` rufen diese Funktion und tun darueber hinaus nichts an der
   * Anzeige — deshalb kann der Wiedereinstieg keine eigenen Regeln haben
   * (Auftrag 37 §4).
   */
  async function zeige(exerciseId: string): Promise<void> {
    stats.fetches += 1;
    const ansicht = await deps.client.fetchExercise(exerciseId);

    /*
     * Die Sessionstart-Felder werden hier **geleert**, nicht gesetzt: Ein
     * neues Blatt macht die zuvor gewaehlte Teilaufgabe ungueltig, und der
     * Tutor darf nicht mit der Kennung von gestern weiterreden. Gesetzt
     * werden sie erst durch die Wahl.
     */
    deps.applySession({ subexercise_id: "", subexercise_md: "" });
    uebernimm(ansicht);
  }

  /**
   * Ein Upload. **Nur aus einer ausdruecklichen Nutzeraktion heraus.**
   *
   * Es gibt in diesem Modul keinen Effekt, keinen Abonnenten und keinen Timer,
   * der das aufruft. Tippen, Zeichnen und ein Canvas-Refresh loesen deshalb
   * keinen Vision-Lauf aus — sie erreichen den Tutor ueber `canvas_markdown`,
   * und die Aufgabe aendert sich dabei nicht.
   */
  async function upload(datei: ExerciseUpload): Promise<OracleUploadState> {
    if (laeuft) return state;
    laeuft = true;
    publish({ phase: "uploading", error: null });

    try {
      stats.uploads += 1;
      const angelegt = await deps.client.uploadExercise(datei);
      await zeige(angelegt.exerciseId);
      return state;
    } catch (caught) {
      /*
       * Ehrliche Meldung, Wiederholung moeglich — aber **kein automatischer
       * Retry**. Ein angenommener Versuch ist ein Vision-Lauf und kostet Geld;
       * wiederholt wird nur, was der Nutzer selbst wiederholt.
       */
      publish({ phase: "failed", error: fehlerAus(caught) });
      return state;
    } finally {
      laeuft = false;
    }
  }

  /**
   * Der Wiedereinstieg: ein **vorhandenes** Blatt anzeigen (Auftrag 37 §4).
   *
   * `upload()` ohne den Upload — dieselbe Sperre gegen Doppelklicks, derselbe
   * Anzeigeweg (`zeige`), dieselbe ehrliche Meldung ohne automatische
   * Wiederholung. Nur aus einer ausdruecklichen Nutzeraktion heraus, wie der
   * Upload auch.
   *
   * **Die Sperre ist mit dem Upload geteilt.** Ein Upload und ein Wiedereinstieg
   * gleichzeitig waeren zwei Blaetter, die um dieselbe Anzeige laufen — und
   * welches zuletzt ankaeme, entschiede das Netz.
   */
  async function open(exerciseId: string): Promise<OracleUploadState> {
    if (laeuft) return state;
    laeuft = true;
    publish({ phase: "opening", error: null });

    try {
      await zeige(exerciseId);
      return state;
    } catch (caught) {
      publish({ phase: "failed", error: fehlerAus(caught) });
      return state;
    } finally {
      laeuft = false;
    }
  }

  /**
   * The third way to a sheet: Markdown, typed or from a `.md` file (order 55 §3).
   *
   * `upload()` with a different first step, exactly as `open()` is `upload()`
   * without one: the same lock, then `zeige()` — so the state afterwards is built
   * in the same lines as after an upload and after a choice from the list
   * (`tests/client-flow.test.ts`, property (c)). The host writes the sheet
   * without a vision run and without a provider run; this costs nothing, and
   * `stats().uploads` does not move. A refusal is shown like a refused file,
   * through `fehlertext.ts`, and nothing is retried by itself.
   */
  async function submitMarkdown(eingabe: { text: string; filename?: string }): Promise<OracleUploadState> {
    if (laeuft) return state;
    laeuft = true;
    publish({ phase: "creating", error: null });

    try {
      const angelegt = await deps.client.createMarkdownExercise(eingabe);
      await zeige(angelegt.exerciseId);
      return state;
    } catch (caught) {
      publish({ phase: "failed", error: fehlerAus(caught) });
      return state;
    } finally {
      laeuft = false;
    }
  }

  /**
   * Die Wahl des Lernenden — **die Quelle der zwei Session-Start-Variablen**
   * (Redesign §9.2).
   *
   * Eine unbekannte Kennung aendert nichts. Der Aufrufer koennte sie nur aus
   * einer veralteten Anzeige haben, und eine Sitzung auf eine Teilaufgabe zu
   * starten, die auf diesem Blatt nicht steht, waere schlechter als gar keine.
   */
  function select(subexerciseId: string): OracleUploadState {
    const gewaehlt = state.subexercises.find((teil) => teil.subexerciseId === subexerciseId);
    if (!gewaehlt) return state;

    deps.applySession({
      subexercise_id: gewaehlt.subexerciseId,
      subexercise_md: gewaehlt.subexerciseMd,
    });
    publish({ selectedSubexerciseId: gewaehlt.subexerciseId });
    return state;
  }

  return {
    upload,
    open,
    submitMarkdown,
    select,
    getState: (): OracleUploadState => state,
    stats: (): OracleUploadStats => ({ ...stats }),
    subscribe(listener: (state: OracleUploadState) => void): () => void {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}

export type OracleUpload = ReturnType<typeof createOracleUpload>;
