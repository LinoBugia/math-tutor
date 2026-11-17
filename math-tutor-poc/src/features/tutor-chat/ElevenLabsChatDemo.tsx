import { useCallback, useEffect, useRef, useState } from "react";
import { ConversationProvider } from "@elevenlabs/react";
import { pipelineKnobs, tutorContextCache } from "../../lib/tutor-context-cache";
import { toolDebugKnobs } from "../tutor-agent/useTutorAgent";
import { useElevenLabsTutorPort } from "./elevenLabsTutorPort";
import { TutorChatSurface } from "./TutorChatSurface";
import styles from "./TutorChatSurface.module.css";

/**
 * Die Chat-Surface am **echten** M4a-Port — Integrationsauftrag 10, §4.B.
 *
 * Bewusst dieselbe `TutorChatSurface` wie die Mock-Demo, mit demselben Aussehen
 * und denselben Bedienelementen. Der einzige Unterschied liegt im `port`: hier
 * kommt er aus `useElevenLabsTutorPort()`, dort aus dem Mock-Transport. Genau das
 * ist die Behauptung des Vertrags — die Surface merkt den Unterschied nicht.
 *
 * Es wird **nicht** automatisch verbunden: dafuer braucht es den lokalen
 * Token-Dienst und die Zugangsdaten. „Verbinden" steht in der Kopfzeile des
 * Panels, wie im spaeteren Produkt auch.
 */

type DemoView = "desktop" | "tablet" | "mobile";

const views: readonly { id: DemoView; label: string }[] = [
  { id: "desktop", label: "Desktop" },
  { id: "tablet", label: "Tablet" },
  { id: "mobile", label: "Mobile" },
];

function ElevenLabsStage() {
  const port = useElevenLabsTutorPort();
  const [view, setView] = useState<DemoView>("desktop");
  const [slowTool, setSlowTool] = useState(toolDebugKnobs.delayMs > 0);
  const [slowPipeline, setSlowPipeline] = useState(pipelineKnobs.delayMs >= 1000);

  /*
   * Der Kontext-Cache steht hier fuer die spaetere Arbeitsflaeche: er ist die
   * Quelle, aus der sich der Tutor bedient, und die Platzhalterkarte unten zeigt
   * seinen Stand. Die Chat-Surface sieht davon nichts — sie kennt nur den Port.
   */
  const [context, setContext] = useState(() => tutorContextCache.getCurrent());
  const [dirty, setDirty] = useState(() => tutorContextCache.getState().dirty);
  useEffect(
    () =>
      tutorContextCache.subscribe((view) => {
        setContext(view);
        setDirty(tutorContextCache.getState().dirty);
      }),
    [],
  );

  // Beim Wechsel zurueck auf den Mock die Sitzung schliessen, statt sie im
  // Hintergrund offen zu lassen.
  const portRef = useRef(port);
  useEffect(() => {
    portRef.current = port;
  }, [port]);
  useEffect(
    () => () => {
      if (portRef.current.status === "connected") void portRef.current.disconnect();
    },
    [],
  );

  const toggleSlowTool = useCallback(() => {
    setSlowTool((previous) => {
      const next = !previous;
      // Nachweis aus §7: ein verzoegerter Tool-Return darf die Tutorantwort
      // aufhalten. Im echten Betrieb steht die Stellschraube auf 0.
      toolDebugKnobs.delayMs = next ? 1000 : 0;
      return next;
    });
  }, []);

  const toggleSlowPipeline = useCallback(() => {
    setSlowPipeline((previous) => {
      const next = !previous;
      /*
       * Damit wird die Parallelitaet sichtbar: eine langsame Pipeline, die beim
       * Senden startet, ist beim Tool-Aufruf schon ein Stueck weit — die gemessene
       * Wartezeit im Tool ist kuerzer als die Pipelinelaufzeit.
       */
      pipelineKnobs.delayMs = next ? 1000 : 40;
      return next;
    });
  }, []);

  const isStale = context.context_status !== "ready";

  return (
    <div className={styles.demoRoot}>
      <div className={styles.demoBar}>
        <div className={styles.demoBarGroup}>
          <p className={styles.demoBarLabel}>Width</p>
          {views.map(({ id, label }) => (
            <button
              key={id}
              type="button"
              className={[styles.demoButton, view === id ? styles.demoButtonActive : ""]
                .filter(Boolean)
                .join(" ")}
              onClick={() => setView(id)}
              aria-pressed={view === id}
            >
              {label}
            </button>
          ))}
        </div>

        <div className={styles.demoBarGroup}>
          <p className={styles.demoBarLabel}>Workspace</p>
          <button
            type="button"
            className={styles.demoButton}
            onClick={() => tutorContextCache.markCanvasDirty()}
          >
            Keep working on the sheet
          </button>
          <button
            type="button"
            className={styles.demoButton}
            onClick={() => tutorContextCache.setStale(!isStale)}
            aria-pressed={isStale}
          >
            {isStale ? "Restore the work in progress" : "Let the work in progress go stale"}
          </button>
        </div>

        <div className={styles.demoBarGroup}>
          <p className={styles.demoBarLabel}>Evidence</p>
          <button
            type="button"
            className={[styles.demoButton, slowTool ? styles.demoButtonActive : ""]
              .filter(Boolean)
              .join(" ")}
            onClick={toggleSlowTool}
            aria-pressed={slowTool}
          >
            Delay tool answer by 1 s
          </button>
          <button
            type="button"
            className={[styles.demoButton, slowPipeline ? styles.demoButtonActive : ""]
              .filter(Boolean)
              .join(" ")}
            onClick={toggleSlowPipeline}
            aria-pressed={slowPipeline}
          >
            Delay pipeline by 1 s
          </button>
        </div>
      </div>

      <div className={styles.demoStage}>
        <div className={styles.demoFrame} data-view={view}>
          <TutorChatSurface port={port} initialMode="docked" persistenceKey="tutor-chat-elevenlabs">
            <div className={styles.demoWork}>
              <div className={styles.demoWorkCard}>
                <p className={styles.demoWorkTitle}>Exercise of this session</p>
                {/*
                 * **Klartext, nicht gerendertes Markdown — Auflage B-3 (32c).**
                 *
                 * Bis hierher lief dieser Wert durch `TutorMarkdown`, denselben
                 * Renderer wie im Chat. Der Unterschied ist die HERKUNFT:
                 * `subexercise_md` schreibt Modul A aus einem Foto, das ein
                 * Fremder hochgeladen hat — es ist untrusted data, waehrend eine
                 * Chatnachricht vom Tutor kommt. Diese Seite ist ein gebauter
                 * Vite-Einstieg (`chat-demo.html`) und wird mit ausgeliefert,
                 * also ist der Pfad nicht tot, nur unbenutzt.
                 *
                 * Der Produktweg — `OracleUploadPanel` — zeigt denselben Wert
                 * seit Auftrag 32b als JSX-Textkind. (Since order 55 the list
                 * is `ExerciseChoice.tsx`, still plain text, and the rendered
                 * view is `TaskView.tsx` — the one named call site of
                 * `TutorMarkdown` for this value, in its `sheet` variant.)
                 * Hier stand es anders, und
                 * damit war die Zusage des Berichts („nie als gerendertes
                 * Markdown") an einer Stelle unwahr. Jetzt ist sie wahr, und
                 * `tests/oracle-upload.test.ts` haelt sie: Was durch
                 * `TutorMarkdown` gehen darf, steht dort als Weissliste.
                 *
                 * Die Aufgabe gehört dem Sessionstart und bleibt über jeden
                 * Canvas-Refresh hinweg stehen — die Trennung aus §3 des
                 * Auftrags ist davon unberührt.
                 */}
                <p className={styles.demoWorkHint}>{context.subexercise_md}</p>
              </div>
              <div className={styles.demoWorkCard}>
                <p className={styles.demoWorkTitle}>
                  Workspace (placeholder) · at the tutor: revision {context.context_revision}
                </p>
                <p className={styles.demoWorkHint}>
                  {isStale
                    ? "The work in progress counts as out of date. The tutor deliberately gets empty fields — it should ask instead of guessing."
                    : dirty
                      ? "There is something new on the sheet. The next question goes out marked and fetches the state in the same turn."
                      : "The tutor knows the current state. The next question costs no tool call."}
                </p>
              </div>
            </div>
          </TutorChatSurface>
        </div>
      </div>
    </div>
  );
}

/**
 * `useConversation()` und `useConversationClientTool()` brauchen einen
 * `ConversationProvider` als Vorfahren (geprueft in den Typdefinitionen von
 * `@elevenlabs/react` 1.12.4) — deshalb diese Huelle.
 */
export function ElevenLabsChatDemo() {
  return (
    <ConversationProvider>
      <ElevenLabsStage />
    </ConversationProvider>
  );
}
