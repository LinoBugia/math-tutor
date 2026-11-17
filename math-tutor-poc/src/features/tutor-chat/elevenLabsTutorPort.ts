/**
 * Der Anschluss der M4a-Agent-Anbindung an die Chat-Surface —
 * Integrationsauftrag `10-m4a-chat-agent-integration-contract.md`, §3.
 *
 * Diese Datei ist die **einzige** Stelle, an der beide Welten sich beruehren. Die
 * Surface kennt nur `TutorChatPort` aus `./contract`; alles darunter — WebRTC,
 * Token-Proxy, Workflow Dispatch, das Client Tool `refresh_tutor_context`, die vier
 * Dynamic Variables und der lokale Context-Cache — bleibt hinter dieser Grenze.
 *
 * Bis zum Merge von Stream A standen die Porttypen hier als lokale Kopie, weil
 * `src/features/tutor-chat/**` in einem eigenen Arbeitsbaum entstand. Diese Kopien
 * sind entfallen: der Vertrag wird jetzt importiert, nicht nachgebaut (§3).
 */
import { useMemo } from "react";
import type { CanvasContextStatus } from "../../lib/tutor-context-cache";
import { useTutorAgent } from "../tutor-agent/useTutorAgent";
import type {
  TutorChatMessage,
  TutorChatPort,
  TutorConnectionStatus,
  TutorContextIndicator,
} from "./contract";

/**
 * Der Zustand des Kontexts, wie ihn die Statuszeile der Chat-Surface anzeigt.
 *
 * Vier Faelle, in dieser Reihenfolge:
 *
 *   nicht verbunden   → `unavailable`
 *   Tool laeuft       → `refreshing`. Der Zustand entsteht nicht im Cache, sondern
 *                       aus dem laufenden Aufruf — genau dann wartet der Tutor
 *   Canvas dirty      → `stale`. Auf dem Blatt steht etwas, das der Tutor noch
 *                       nicht kennt; erst der naechste markierte Turn holt es
 *   sonst             → der Cachezustand selbst
 *
 * `failed` faellt auf `stale` zusammen: der Port kennt den Zustand nicht, und fuer
 * die Nutzerin ist er dasselbe — der Arbeitsstand ist nicht aktuell. Die Ursache
 * gehoert in den Dev-Trace, nicht in die Kopfzeile.
 */
function indicatorFor(
  cacheStatus: CanvasContextStatus,
  revision: string,
  dirty: boolean,
  toolRunning: boolean,
  connected: boolean,
): TutorContextIndicator {
  if (!connected) return { revision: null, status: "unavailable" };
  if (toolRunning) return { revision, status: "refreshing" };
  if (dirty || cacheStatus !== "ready") return { revision, status: "stale" };
  return { revision, status: "ready" };
}

/**
 * Erfuellt `TutorChatPort` mit der M4a-Anbindung.
 *
 * **Braucht einen `<ConversationProvider>` als Vorfahren** — `useConversation()`
 * und `useConversationClientTool()` lesen dessen Kontext (geprueft in den
 * Typdefinitionen von `@elevenlabs/react` 1.12.4).
 *
 * Die Chat-Surface ruft nur diesen Hook auf und reicht das Ergebnis als `port`
 * weiter: `<TutorChatSurface port={useElevenLabsTutorPort()} />`.
 */
export function useElevenLabsTutorPort(): TutorChatPort {
  const agent = useTutorAgent();

  return useMemo(() => {
    /*
     * `reconnecting` gibt es im SDK nicht — sein Status kennt vier Werte
     * (`disconnected` | `connecting` | `connected` | `error`, geprueft in
     * ConversationStatus.d.ts). Der fuenfte Portwert bleibt deshalb ungenutzt,
     * statt ihn zu erfinden; die Surface kommt damit zurecht.
     */
    const status: TutorConnectionStatus = agent.status;

    const messages: TutorChatMessage[] = agent.transcript.map((entry) => ({
      id: entry.id,
      // A notice of the client (order 56: "voice ended") is a system line, not a tutor turn.
      role: entry.role === "user" ? "user" : entry.role === "notice" ? "system" : "assistant",
      content: entry.text,
      createdAt: entry.at,
      state: entry.state ?? "final",
    }));

    return {
      status,
      isTutorSpeaking: agent.isSpeaking,
      messages,
      context: indicatorFor(
        agent.context.context_status,
        agent.context.context_revision,
        agent.dirty,
        agent.toolRunning,
        status === "connected",
      ),
      ...(agent.error ? { errorMessage: agent.error } : {}),
      connect: agent.connect,
      disconnect: agent.disconnect,
      /*
       * Order 56: text by default, voice as an option, read-aloud per reply. All
       * three live in `useTutorAgent.ts` and its two pure modules; the surface
       * only shows and triggers them.
       */
      mode: agent.mode,
      switching: agent.switching,
      startVoice: agent.startVoice,
      endVoice: agent.endVoice,
      readAloud: agent.readAloud,
      /*
       * Seit Auftrag 12 ist das Senden echt asynchron: bei getrennter
       * Conversation baut es erst eine neue auf und uebergibt dabei die bisherige
       * History. Das Promise loest deshalb erst auf, wenn die Nachricht wirklich
       * hinaus ist oder endgueltig gescheitert — die Surface darf davor nicht
       * weiterlaufen.
       */
      sendText: agent.sendText,
    };
  }, [agent]);
}
