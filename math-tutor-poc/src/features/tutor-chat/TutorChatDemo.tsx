import { useEffect, useMemo, useRef, useState } from "react";
import type { TutorChatMode } from "./contract";
import { useMockTutorTransport } from "./mockTutorTransport";
import { TutorChatSurface } from "./TutorChatSurface";
import styles from "./TutorChatSurface.module.css";

/**
 * Eigenstaendige Demo der Chat-Surface (Einstieg: `chat-demo.html`).
 *
 * Die Demo haengt ausschliesslich am Mock-Transport. Sie kennt weder Canvas noch
 * OCR, weder Agent noch Tokens — sie fuehrt nur den `TutorChatPort` vor.
 *
 * Reproduzierbare Zustaende ueber Query-Parameter, damit Nachweise ohne Klickpfad
 * moeglich sind:
 *
 *   ?view=desktop|tablet|mobile   Buehnenbreite (Container-Breakpoint)
 *   ?mode=docked|minimized        Startmodus des Panels
 */

type DemoView = "desktop" | "tablet" | "mobile";

const views: readonly { id: DemoView; label: string }[] = [
  { id: "desktop", label: "Desktop" },
  { id: "tablet", label: "Tablet" },
  { id: "mobile", label: "Mobile" },
];

function readParams(): { view: DemoView; mode: TutorChatMode | null } {
  const params = new URLSearchParams(window.location.search);
  const view = params.get("view");
  const mode = params.get("mode");
  return {
    view: view === "tablet" || view === "mobile" ? view : "desktop",
    mode: mode === "minimized" || mode === "docked" ? mode : null,
  };
}

export function TutorChatDemo() {
  const initial = useMemo(readParams, []);
  const [view, setView] = useState<DemoView>(initial.view);
  const { port, controls } = useMockTutorTransport({ seedConversation: true });

  // Beim Start automatisch verbinden, damit die Demo sofort im verbundenen
  // Zustand steht. Der Port wandert ueber eine Ref in den Effekt: so laeuft der
  // Verbindungsaufbau genau beim Mount und nicht bei jedem Render — und er
  // ueberlebt den Remount, den StrictMode in der Entwicklung simuliert.
  const portRef = useRef(port);
  useEffect(() => {
    portRef.current = port;
  }, [port]);
  useEffect(() => {
    void portRef.current.connect();
  }, []);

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
          <p className={styles.demoBarLabel}>Connection</p>
          <button type="button" className={styles.demoButton} onClick={() => void port.connect()}>
            Connect
          </button>
          <button
            type="button"
            className={styles.demoButton}
            onClick={() => void port.disconnect()}
          >
            Disconnect
          </button>
          <button type="button" className={styles.demoButton} onClick={controls.simulateError}>
            Error
          </button>
          <button type="button" className={styles.demoButton} onClick={controls.simulateReconnect}>
            Reconnect
          </button>
        </div>

        <div className={styles.demoBarGroup}>
          <p className={styles.demoBarLabel}>Work in progress</p>
          <button type="button" className={styles.demoButton} onClick={controls.bumpRevision}>
            Revision +1
          </button>
          <button
            type="button"
            className={styles.demoButton}
            onClick={() => controls.setContextStatus("refreshing")}
          >
            refreshing
          </button>
          <button
            type="button"
            className={styles.demoButton}
            onClick={() => controls.setContextStatus("stale")}
          >
            out of date
          </button>
          <button
            type="button"
            className={styles.demoButton}
            onClick={() => controls.setContextStatus("unavailable")}
          >
            unavailable
          </button>
        </div>

        <div className={styles.demoBarGroup}>
          <button type="button" className={styles.demoButton} onClick={controls.reset}>
            Reset
          </button>
        </div>
      </div>

      <div className={styles.demoStage}>
        <div className={styles.demoFrame} data-view={view}>
          <TutorChatSurface
            port={port}
            initialMode={initial.mode ?? "docked"}
            // Eigener Namensraum je vorgeführtem Startmodus: so überschreibt ein
            // Nachweis-Aufruf die gespeicherte Präferenz des anderen nicht.
            persistenceKey={initial.mode ? `tutor-chat-demo:${initial.mode}` : "tutor-chat-demo"}
          >
            <div className={styles.demoWork}>
              <div className={styles.demoWorkCard}>
                <p className={styles.demoWorkTitle}>Workspace (placeholder)</p>
                <p className={styles.demoWorkHint}>
                  In the product the existing workspace sits here. The demo deliberately leaves
                  it empty: stream A touches neither canvas nor OCR.
                </p>
              </div>
              <div className={styles.demoWorkCard}>
                <p className={styles.demoWorkTitle}>Operating the panel</p>
                <p className={styles.demoWorkHint}>
                  Drag the divider, or focus it with Tab and move it with the arrow keys.
                  “Collapse” folds the panel down to the narrow tutor bar.
                </p>
              </div>
            </div>
          </TutorChatSurface>
        </div>
      </div>
    </div>
  );
}
