import { useMemo, useState } from "react";
import { ElevenLabsChatDemo } from "./ElevenLabsChatDemo";
import { TutorChatDemo } from "./TutorChatDemo";
import surface from "./TutorChatSurface.module.css";
import styles from "./TutorDemoSwitch.module.css";

/**
 * Die Umschaltung zwischen beiden Tutoren — Integrationsauftrag 10, §4.B.
 *
 *   Mock Tutor            Vorgabe, laeuft ohne Zugangsdaten und ohne Netzwerk
 *   ElevenLabs Tutor      der echte M4a-Port ueber WebRTC
 *
 * Beide fuehren **dieselbe** `TutorChatSurface` vor; es gibt keine zweite Chat-UI
 * und kein Widget. Immer nur einer ist eingehaengt: so entsteht im Mock-Modus
 * weder eine WebRTC-Sitzung noch ein Tokenabruf.
 *
 * Reproduzierbar ueber `chat-demo.html?tutor=elevenlabs`, in derselben Bauart wie
 * die Parameter der Mock-Demo.
 */

type TutorSource = "mock" | "elevenlabs";

const sources: readonly { id: TutorSource; label: string }[] = [
  { id: "mock", label: "Mock Tutor" },
  { id: "elevenlabs", label: "ElevenLabs Tutor (M4a)" },
];

function readSource(): TutorSource {
  const value = new URLSearchParams(window.location.search).get("tutor");
  return value === "elevenlabs" ? "elevenlabs" : "mock";
}

export function TutorDemoSwitch() {
  const initial = useMemo(readSource, []);
  const [source, setSource] = useState<TutorSource>(initial);

  return (
    <div className={surface.demoRoot}>
      <div className={surface.demoBar}>
        <div className={surface.demoBarGroup}>
          <p className={surface.demoBarLabel}>Tutor</p>
          {sources.map(({ id, label }) => (
            <button
              key={id}
              type="button"
              className={[surface.demoButton, source === id ? surface.demoButtonActive : ""]
                .filter(Boolean)
                .join(" ")}
              onClick={() => setSource(id)}
              aria-pressed={source === id}
            >
              {label}
            </button>
          ))}
        </div>

        <p className={styles.hint}>
          {source === "mock"
            ? "Local mock — no credentials, no network."
            : "Real agent — needs the host (VITE_ORACLE_BASE_URL) with an ElevenLabs key and agent ID."}
        </p>
      </div>

      <div className={styles.body}>
        {source === "mock" ? <TutorChatDemo /> : <ElevenLabsChatDemo />}
      </div>
    </div>
  );
}
