import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
// Wird von convertLatexToMarkup() beim Rastern gebraucht (statisches MathLive-Markup).
import "mathlive/static.css";
import "./styles.css";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { LanguageProvider } from "./lib/LanguageProvider";
import { setupMathlive } from "./lib/mathlive-setup";
import { TutorWorkspace } from "./TutorWorkspace";

// Muss vor dem ersten <math-field> laufen (Schriften, Sounds).
setupMathlive();

/*
 * Seit Auftrag 12 haengt hier nicht mehr der Canvas allein, sondern die
 * Haupt-App: Arbeitsflaeche und Tutor-Chat in einem Baum (`TutorWorkspace.tsx`).
 * `chat-demo.html` und `agent-demo.html` bleiben eigene Einstiege — sie teilen
 * dieses Dokument nie, es kann also auch keine zweite WebRTC-Sitzung entstehen.
 */
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {/* Sprache aussen: auch die Absturzanzeige soll uebersetzt sein. */}
    <LanguageProvider>
      <ErrorBoundary>
        <TutorWorkspace />
      </ErrorBoundary>
    </LanguageProvider>
  </StrictMode>,
);
