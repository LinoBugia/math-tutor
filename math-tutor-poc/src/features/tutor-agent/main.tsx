/**
 * Einstieg der M4a-Demo. Bewusst NICHT `src/main.tsx` — die steht unter
 * Aenderungssperre, und der Spike soll den Canvas nicht anfassen.
 *
 * `LanguageProvider` seit dem i18n-Auftrag: `useTutorAgent()` liest fuer die
 * lokale Erstbegruessung `useT()` und wirft ohne Vorfahren.
 */
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { LanguageProvider } from "../../lib/LanguageProvider";
import { TutorAgentDemo } from "./TutorAgentDemo";

const host = document.getElementById("root");
if (!host) throw new Error("No #root in the document.");

createRoot(host).render(
  <StrictMode>
    <LanguageProvider>
      <TutorAgentDemo />
    </LanguageProvider>
  </StrictMode>,
);
