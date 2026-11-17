/**
 * Die Liste der vorhandenen Blaetter — Auftrag 37 §4.
 *
 * ```text
 * ausdrueckliche Nutzeraktion („Open a previous sheet")
 *   → GET /api/exercise-list        kostenlos, kein Providerlauf
 *   → der Lernende waehlt ein Blatt → uploadSession.open(exerciseId)
 * ```
 *
 * **Warum ein eigenes Modul und nicht ein Feld im Upload-Zustand.** Der Zustand
 * nach dem Waehlen soll **derselbe** sein wie nach einem Upload
 * (`uploadSession.ts`). Stuende die Liste in `OracleUploadState`, unterschieden
 * sich beide Zustaende genau in ihr — je nachdem, ob sie vorher geladen wurde.
 * Getrennt bleibt die Zusage einfach: Die Liste ist ein Weg zur Kennung, und ab
 * der Kennung ist alles wie immer.
 *
 * ## Was die Liste weiss — und was nicht
 *
 * Kennung, Dateiname, wann angelegt, wie viele Teilaufgaben. **Kein Wort ueber
 * eine Loesung**, und das nicht aus Zurueckhaltung: Der Host baut die Antwort so,
 * dass sie sich nicht aendert, wenn eine Loesung geschrieben wird (Auftrag 37
 * §2.1). Der Browser kann daran nicht einmal ablesen, ob etwas geloest ist — das
 * weiss nur die Konsole des Betreibers (`python -m tools.datenbank katalog`).
 *
 * **Uebernommen werden genau die vier Vertragsfelder** (`eintragAus`). Schickte
 * ein Host eines Tages mehr, kaeme es trotzdem nicht in diesen Zustand — und
 * `tests/oracle-reentry.test.ts` prueft das mit einem Feld, das nicht da sein
 * duerfte.
 *
 * Bewusst frameworkneutral und mit eingespeistem Client, wie `uploadSession.ts`:
 * im Node-Testlauf deterministisch pruefbar, ohne Host und ohne Kosten.
 */
import { EXERCISE_LIST_CONTRACT, type ExerciseListEntry } from "./contract";
import { OracleRequestError, type OracleClient } from "./oracle-client";
import { fehlerAus, type OracleUploadError } from "./uploadSession";

export type ExerciseListPhase = "idle" | "loading" | "ready" | "failed";

/**
 * Der Zustand der Liste — **abschliessend**, wie der des Uploads.
 *
 * `tests/oracle-reentry.test.ts` prueft die Feldmenge als Gleichheit; ein Feld
 * ueber eine Loesung kann nicht still dazukommen.
 */
export type ExerciseListState = {
  phase: ExerciseListPhase;
  /** Die juengste zuerst — die Reihenfolge des Hosts, unveraendert. */
  entries: readonly ExerciseListEntry[];
  error: OracleUploadError | null;
};

export type ExerciseListDeps = {
  client: OracleClient;
};

const LEER: ExerciseListState = { phase: "idle", entries: [], error: null };

/** Genau die vier Felder des Vertrags. Alles andere bleibt draussen. */
function eintragAus(roh: ExerciseListEntry): ExerciseListEntry {
  return {
    exerciseId: String(roh.exerciseId),
    sourceFile: String(roh.sourceFile),
    createdAt: String(roh.createdAt),
    subexerciseCount: Number(roh.subexerciseCount),
  };
}

export function createExerciseList(deps: ExerciseListDeps) {
  let state: ExerciseListState = { ...LEER };
  const listeners = new Set<(state: ExerciseListState) => void>();
  let laeuft = false;

  function publish(next: Partial<ExerciseListState>): void {
    state = { ...state, ...next };
    for (const listener of listeners) listener(state);
  }

  /**
   * Die Liste laden. **Nur aus einer ausdruecklichen Nutzeraktion heraus.**
   *
   * Kostenlos, aber trotzdem kein Effekt: Ein Laden beim Start fragte einen Host
   * ab, der vielleicht gar nicht laeuft, und zeigte dann einen Fehler, nach dem
   * niemand gefragt hat.
   */
  async function load(): Promise<ExerciseListState> {
    if (laeuft) return state;
    laeuft = true;
    publish({ phase: "loading", error: null });
    try {
      const antwort = await deps.client.listExercises();
      if (antwort?.contract !== EXERCISE_LIST_CONTRACT || !Array.isArray(antwort.exercises)) {
        throw new OracleRequestError("The sheet list has an unknown shape.", null, "contract_mismatch");
      }
      publish({ phase: "ready", entries: antwort.exercises.map(eintragAus), error: null });
    } catch (caught) {
      publish({ phase: "failed", error: fehlerAus(caught) });
    } finally {
      laeuft = false;
    }
    return state;
  }

  return {
    load,
    getState: (): ExerciseListState => state,
    subscribe(listener: (state: ExerciseListState) => void): () => void {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}

export type ExerciseList = ReturnType<typeof createExerciseList>;
