/**
 * Die React-Naht des Uploads — Auftrag 32b.
 *
 * Bewusst duenn. Der ganze Ablauf steht in `uploadSession.ts` und ist dort ohne
 * Browser pruefbar; hier wird nur verdrahtet:
 *
 *   `File` aus dem Dateifeld  →  Name, Medientyp, roher Koerper
 *   Ergebnis                  →  tutorContextCache.setSessionExercise()
 *   Zustand                   →  React-State fuer die Oberflaeche
 *
 * **Kein Effekt dieses Hooks ruft `upload()`.** Der einzige Ausloeser ist die
 * Nutzeraktion in `ExerciseChoice` (seit Auftrag 55): ein Vision-Lauf je Datei, und jeder
 * kostet Geld.
 *
 * **Und keiner ruft `open()` oder `load()`** (Auftrag 37). Beide sind kostenlos,
 * aber sie gehoeren trotzdem der Nutzeraktion: die Liste hinter „Open a previous
 * sheet", das Oeffnen hinter der Wahl eines Blattes daraus.
 *
 * **Nor `submitMarkdown()`** (order 55): free as well, and still the user's —
 * behind "Create sheet". It lays down rows in the host's database.
 *
 * **Der Hook kennt den Canvas nicht mehr.** Bis Auftrag 23 hing hier die
 * Excalidraw-API, weil die Erfassung das Blatt rasterte. Der Eingang ist seit
 * Redesign §4 eine Datei; das Canvas bleibt Arbeitsflaeche und erreicht den
 * Tutor unveraendert ueber `refresh_canvas_context`.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { tutorContextCache } from "../../lib/tutor-context-cache";
import { createExerciseList, type ExerciseListState } from "./exerciseList";
import { createOracleClient } from "./oracle-client";
import { createOracleUpload, type OracleUploadState } from "./uploadSession";

export type UseOracleUpload = {
  state: OracleUploadState;
  /** Die ausdrueckliche Nutzeraktion. Genau ein Vision-Lauf je Aufruf. */
  upload: (datei: File) => void;
  /** Die Wahl der Teilaufgabe — sie setzt die zwei Session-Start-Variablen. */
  select: (subexerciseId: string) => void;
  /** Die vorhandenen Blaetter (Auftrag 37). */
  list: ExerciseListState;
  /** „Open a previous sheet" — die Liste laden. Kostenlos. */
  loadList: () => void;
  /** Ein vorhandenes Blatt oeffnen. Danach alles wie nach einem Upload. */
  open: (exerciseId: string) => void;
  /** The Markdown entry (order 55). No vision run; afterwards everything as after an upload. */
  submitMarkdown: (text: string, filename?: string) => void;
};

export function useOracleUpload(): UseOracleUpload {
  const [state, setState] = useState<OracleUploadState>(() => ({
    phase: "idle",
    exerciseId: "",
    sourceFile: "",
    subexercises: [],
    selectedSubexerciseId: "",
    error: null,
  }));

  const [list, setList] = useState<ExerciseListState>(() => ({
    phase: "idle",
    entries: [],
    error: null,
  }));

  /*
   * **Ein** Client fuer beide: Upload und Liste sprechen mit demselben Host, und
   * zwei Clients waeren zwei Stellen, an denen die Adresse gelesen wird.
   */
  const { upload, liste } = useMemo(() => {
    const client = createOracleClient();
    return {
      upload: createOracleUpload({
        client,
        applySession: (session) => tutorContextCache.setSessionExercise(session),
      }),
      liste: createExerciseList({ client }),
    };
  }, []);

  useEffect(() => {
    setState(upload.getState());
    return upload.subscribe(setState);
  }, [upload]);

  useEffect(() => {
    setList(liste.getState());
    return liste.subscribe(setList);
  }, [liste]);

  /**
   * Der Startwert der Sessionstart-Felder — dasselbe Prinzip wie
   * `setCanvasPipeline(pipeline, initialCanvasMarkdown)`: wer die Quelle stellt,
   * stellt auch den Anfangswert.
   *
   * Ohne diese Zeile traege die Haupt-App weiter den Vorgabetext aus
   * `tutor-context-cache.ts` und gaebe dem Tutor beim Sessionstart eine Aufgabe
   * mit, die auf keinem Blatt steht. Die Demos ohne diesen Hook behalten ihren
   * Vorgabewert.
   *
   * Es ist ausdruecklich **kein** Upload: hier wird nichts gesendet und nichts
   * bezahlt.
   */
  useEffect(() => {
    tutorContextCache.setSessionExercise({ subexercise_id: "", subexercise_md: "" });
  }, [upload]);

  return {
    state,
    upload: useCallback(
      (datei: File) =>
        void upload.upload({
          name: datei.name,
          /*
           * Der Medientyp kommt vom Browser und geht ungeprueft weiter. Der Host
           * haelt ihn gegen seine Allowlist UND gegen die Signatur des Inhalts
           * (`app/oracle/aufgabe/datei.py`); eine zweite Pruefung hier waere eine
           * Kopie, die irgendwann von der echten abweicht. Ein leerer Wert ist
           * kein Sonderfall — der Host weist ihn ab, und die Anzeige sagt warum.
           */
          mediaType: datei.type,
          /*
           * Die Datei geht als **roher Koerper** hinaus. `fetch` nimmt ein `File`
           * direkt an; die Bytes laufen damit nie durch den JS-Speicher dieses
           * Moduls, und es gibt kein base64, das ein Drittel mehr kostet.
           */
          bytes: datei,
        }),
      [upload],
    ),
    select: useCallback((subexerciseId: string) => void upload.select(subexerciseId), [upload]),
    list,
    loadList: useCallback(() => void liste.load(), [liste]),
    open: useCallback((exerciseId: string) => void upload.open(exerciseId), [upload]),
    submitMarkdown: useCallback(
      (text: string, filename?: string) => void upload.submitMarkdown({ text, filename }),
      [upload],
    ),
  };
}
