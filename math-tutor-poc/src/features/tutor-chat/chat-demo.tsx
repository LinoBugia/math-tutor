import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { LanguageProvider } from "../../lib/LanguageProvider";
import { TutorDemoSwitch } from "./TutorDemoSwitch";

/**
 * Mount-Einstieg fuer `chat-demo.html`.
 *
 * Bewusst getrennt von `src/main.tsx`: Die Demo ist ein eigener Vite-Einstieg und
 * beruehrt die Canvas-App nicht.
 *
 * Seit der M4a-Integration (Auftrag 10 §4.B) haengt hier nicht mehr die
 * Mock-Demo direkt, sondern die Umschaltung zwischen Mock- und ElevenLabs-Tutor.
 * Die Mock-Demo bleibt die Vorgabe und laeuft weiterhin ohne Zugangsdaten.
 *
 * `LanguageProvider` steht seit dem i18n-Auftrag auch hier: `TutorChatSurface`
 * und ihre Kinder lesen `useT()` bedingungslos und werfen ohne Vorfahren. Die
 * Demo teilt exakt dieselbe Surface wie die Haupt-App (`TutorDemoSwitch`s
 * eigener Kommentar) — sie braucht deshalb denselben Rahmen.
 */

const container = document.getElementById("tutor-chat-demo-root");
if (!container) {
  throw new Error("chat-demo.html: Container #tutor-chat-demo-root fehlt.");
}

createRoot(container).render(
  <StrictMode>
    <LanguageProvider>
      <TutorDemoSwitch />
    </LanguageProvider>
  </StrictMode>,
);
