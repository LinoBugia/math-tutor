import { memo, useMemo } from "react";
import { ConversationProvider } from "@elevenlabs/react";
import App from "./App";
import { useElevenLabsTutorPort } from "./features/tutor-chat/elevenLabsTutorPort";
import { TutorChatSurface } from "./features/tutor-chat/TutorChatSurface";
import { useSubexerciseChosen } from "./lib/useSubexerciseChosen";

/**
 * Die Haupt-App: echte Arbeitsflaeche und echter Tutor-Chat in **einem** Baum —
 * Auftrag 12, §4.C.
 *
 * Bis hierher waren beide Haelften nur getrennt vorfuehrbar: `index.html` zeigte
 * den Canvas, `chat-demo.html` den Chat. Diese Datei ist die Naht, und sie ist
 * absichtlich duenn — sie enthaelt keine Chat-, Canvas-, Agent- oder OCR-Logik,
 * sondern legt nur fest, wer wen umschliesst:
 *
 * ```text
 * ConversationProvider          genau einer, deshalb genau eine WebRTC-Sitzung
 *   TutorChatSurface            dieselbe Surface wie in der Chat-Demo
 *     children = <App/>         der reale Canvas als Arbeitsflaeche
 * ```
 *
 * Since order 55 it decides one more thing, and only one: **whether the chat is
 * on the page at all** (`chatOpen`) — once a subexercise is chosen.
 *
 * **Es gibt keine zweite Chat-Implementierung.** Die Surface bekommt denselben
 * `TutorChatPort` aus `useElevenLabsTutorPort()`, den auch `chat-demo.html`
 * benutzt; `chat-demo.html` bleibt daneben als Diagnoseweg bestehen — als
 * eigener Vite-Einstieg, also nie gleichzeitig im selben Dokument.
 */

/**
 * Der Canvas als `memo`-Komponente.
 *
 * Das ist kein vorsorgliches Optimieren, sondern noetig: die Surface rendert bei
 * jeder Chatnachricht, bei jedem Statuswechsel und waehrend jedes Streamings neu.
 * Ohne diese Grenze liefe Excalidraw jedes Mal mit — mitten im Zeichnen. `App`
 * nimmt keine Eigenschaften entgegen, `memo` ist deshalb exakt: gleiche (leere)
 * Props, kein Render.
 */
const CanvasApp = memo(App);

function Workspace() {
  const port = useElevenLabsTutorPort();

  /*
   * The chat opens once a subexercise is chosen, and not before (order 55 §5):
   * until then the page is the canvas and the flow over it, and there is no
   * chat in the DOM, not even an empty frame. The gate is `subexerciseChosen()`
   * in `lib/flow-steps.ts`, read here through `useSubexerciseChosen` from the
   * session start field the tutor itself reads — the one rule for the chat
   * (order 56). `tests/app-composition.test.ts` holds this line.
   */
  const chatOpen = useSubexerciseChosen();

  /*
   * Zusaetzlich ein stabiles Element: `memo` verhindert das Rendern, ein
   * unveraendertes Element-Objekt laesst React den Teilbaum schon davor
   * ueberspringen. Beides zusammen kostet nichts und macht die Grenze eindeutig.
   */
  const canvas = useMemo(() => <CanvasApp />, []);

  return (
    <TutorChatSurface
      port={port}
      chatOpen={chatOpen}
      initialMode="docked"
      persistenceKey="tutor-chat-app"
    >
      {canvas}
    </TutorChatSurface>
  );
}

/**
 * `useConversation()` und `useConversationClientTool()` lesen den Kontext des
 * `ConversationProvider` (geprueft in den Typdefinitionen von `@elevenlabs/react`
 * 1.12.4). Er steht hier ganz aussen und genau einmal — das ist die strukturelle
 * Zusicherung aus §4.C, dass nie zwei Sitzungen entstehen koennen.
 */
export function TutorWorkspace() {
  return (
    <ConversationProvider>
      <Workspace />
    </ConversationProvider>
  );
}
