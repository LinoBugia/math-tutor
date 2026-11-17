import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type {
  TutorChatMessage,
  TutorChatPort,
  TutorConnectionStatus,
  TutorContextIndicator,
} from "./contract";

/**
 * Lokaler Mock-Transport fuer die Chat-Surface.
 *
 * Er simuliert ausschliesslich den `TutorChatPort` — kein Netzwerk, kein Agent,
 * keine OCR-/Canvas-Logik, keine Tokens. Der Mock existiert, damit die Surface
 * ohne Stream B vollstaendig bedien- und pruefbar ist.
 */

const CONNECT_DELAY_MS = 700;
const RECONNECT_DELAY_MS = 1200;
const CONTEXT_REFRESH_MS = 550;
const STREAM_INTERVAL_MS = 45;

const WELCOME_TEXT =
  "Tutor connected. Ask your question about the current exercise — the work in progress is refreshed before every answer.";

/**
 * Beispielantwort mit GFM (Liste, Tabelle, Hervorhebung, Inline-Code) sowie
 * Inline- und Display-LaTeX. Damit ist der Markdown-/KaTeX-Pfad ohne echten
 * Agenten nachweisbar.
 */
function buildReply(prompt: string): string {
  const quoted = prompt.length > 80 ? `${prompt.slice(0, 80)}…` : prompt;
  return [
    `Let us look at **“${quoted}”** together.`,
    "",
    "The approach is right: the derivative of $x^2$ is $2x$, and for the area under the curve you need the antiderivative.",
    "",
    "$$\\int_0^1 x^2\\,dx = \\left[\\frac{x^3}{3}\\right]_0^1 = \\frac{1}{3}$$",
    "",
    "Three steps:",
    "",
    "1. Form the antiderivative: $F(x) = \\frac{x^3}{3}$",
    "2. Insert the bounds (upper minus lower)",
    "3. Reduce the result and write it down",
    "",
    "| Step | Intermediate result |",
    "| --- | --- |",
    "| Antiderivative | $\\frac{x^3}{3}$ |",
    "| Evaluation | $\\frac{1}{3} - 0$ |",
    "| Result | $\\frac{1}{3}$ |",
    "",
    "Write the second step down yourself — then we will check it together.",
  ].join("\n");
}

/**
 * Zerlegt den Antworttext in Streaming-Haeppchen. Display-Formeln bleiben ein
 * einziges Haeppchen, damit waehrend des Streamings keine halbe Formel gerendert
 * wird und der Textfluss ruhig bleibt.
 */
function chunkReply(text: string): string[] {
  return text
    .split(/(\$\$[\s\S]*?\$\$)/)
    .flatMap((segment) =>
      segment.startsWith("$$") ? [segment] : (segment.match(/\S+\s*|\s+/g) ?? []),
    )
    .filter((chunk) => chunk.length > 0);
}

export type MockContextStatus = TutorContextIndicator["status"];

export type MockTutorControls = {
  /** Erhoeht die Context-Revision und setzt den Indikator auf `ready`. */
  bumpRevision(): void;
  /** Setzt den Context-Indikator direkt auf einen Zustand. */
  setContextStatus(status: MockContextStatus): void;
  /** Simuliert einen Verbindungsfehler. */
  simulateError(): void;
  /** Simuliert einen kurzen Verbindungsabriss mit automatischem Wiederaufbau. */
  simulateReconnect(): void;
  /** Setzt Verlauf und Zustand auf den Ausgangspunkt zurueck. */
  reset(): void;
};

export type MockTutorTransport = {
  port: TutorChatPort;
  controls: MockTutorControls;
};

export type MockTutorTransportOptions = {
  /** Startet mit einem Beispielverlauf, damit Layout und Rendering sofort sichtbar sind. */
  seedConversation?: boolean;
};

function seedMessages(): TutorChatMessage[] {
  const now = Date.now();
  return [
    {
      id: "seed-system",
      role: "system",
      content: "Session started. The tutor can see the work you have shared.",
      createdAt: now - 120_000,
      state: "final",
    },
    {
      id: "seed-user",
      role: "user",
      content: "How do I get further with the area under $x^2$?",
      createdAt: now - 90_000,
      state: "final",
    },
    {
      id: "seed-assistant",
      role: "assistant",
      content: buildReply("How do I get further with the area under $x^2$?"),
      createdAt: now - 80_000,
      state: "final",
    },
  ];
}

export function useMockTutorTransport(
  options: MockTutorTransportOptions = {},
): MockTutorTransport {
  const { seedConversation = false } = options;

  const [status, setStatus] = useState<TutorConnectionStatus>("disconnected");
  const [messages, setMessages] = useState<TutorChatMessage[]>(() =>
    seedConversation ? seedMessages() : [],
  );
  const [isTutorSpeaking, setIsTutorSpeaking] = useState(false);
  /*
   * Order 56 in the mock: the mode flips after the connect delay, read-aloud
   * "plays" for a moment. No audio, no microphone — the surface is what is shown.
   */
  const [mode, setMode] = useState<TutorChatPort["mode"]>("text");
  const [switching, setSwitching] = useState<TutorChatPort["switching"]>(null);
  const [readingId, setReadingId] = useState<string | null>(null);
  const [context, setContext] = useState<TutorContextIndicator>(() =>
    seedConversation
      ? { revision: "7", status: "ready" }
      : { revision: null, status: "unavailable" },
  );
  const [errorMessage, setErrorMessage] = useState<string | undefined>(undefined);

  const timersRef = useRef<number[]>([]);
  const idRef = useRef(0);

  const schedule = useCallback((task: () => void, delayMs: number) => {
    const timer = window.setTimeout(task, delayMs);
    timersRef.current.push(timer);
  }, []);

  const clearTimers = useCallback(() => {
    for (const timer of timersRef.current) window.clearTimeout(timer);
    timersRef.current = [];
  }, []);

  useEffect(() => clearTimers, [clearTimers]);

  const nextId = useCallback((prefix: string) => {
    idRef.current += 1;
    return `${prefix}-${idRef.current}`;
  }, []);

  const bumpRevision = useCallback(() => {
    setContext((prev) => ({
      revision: String(Number(prev.revision ?? "0") + 1),
      status: "ready",
    }));
  }, []);

  const streamReply = useCallback(
    (prompt: string) => {
      const messageId = nextId("assistant");
      const chunks = chunkReply(buildReply(prompt));

      setMessages((prev) => [
        ...prev,
        {
          id: messageId,
          role: "assistant",
          content: "",
          createdAt: Date.now(),
          state: "streaming",
        },
      ]);
      setIsTutorSpeaking(true);

      chunks.forEach((chunk, index) => {
        schedule(
          () =>
            setMessages((prev) =>
              prev.map((message) =>
                message.id === messageId
                  ? { ...message, content: message.content + chunk }
                  : message,
              ),
            ),
          STREAM_INTERVAL_MS * (index + 1),
        );
      });

      schedule(() => {
        setMessages((prev) =>
          prev.map((message) =>
            message.id === messageId ? { ...message, state: "final" } : message,
          ),
        );
        setIsTutorSpeaking(false);
      }, STREAM_INTERVAL_MS * (chunks.length + 1));
    },
    [nextId, schedule],
  );

  const connect = useCallback(async () => {
    clearTimers();
    setErrorMessage(undefined);
    setStatus("connecting");
    setContext((prev) => ({ ...prev, status: "refreshing" }));

    schedule(() => {
      setStatus("connected");
      bumpRevision();
      setMessages((prev) => [
        ...prev,
        {
          id: nextId("system"),
          role: "system",
          content: WELCOME_TEXT,
          createdAt: Date.now(),
          state: "final",
        },
      ]);
    }, CONNECT_DELAY_MS);
  }, [bumpRevision, clearTimers, nextId, schedule]);

  const disconnect = useCallback(async () => {
    clearTimers();
    setStatus("disconnected");
    setIsTutorSpeaking(false);
    setErrorMessage(undefined);
    setContext((prev) => ({ ...prev, status: "unavailable" }));
    setMessages((prev) =>
      prev.map((message) =>
        message.state === "streaming" ? { ...message, state: "final" } : message,
      ),
    );
  }, [clearTimers]);

  const sendText = useCallback(
    async (text: string) => {
      const trimmed = text.trim();
      if (trimmed.length === 0) return;

      const userMessage: TutorChatMessage = {
        id: nextId("user"),
        role: "user",
        content: trimmed,
        createdAt: Date.now(),
        state: status === "connected" ? "final" : "failed",
      };
      setMessages((prev) => [...prev, userMessage]);

      if (status !== "connected") {
        setErrorMessage("Not connected — the message was not sent.");
        return;
      }

      // Spiegelt den spaeteren deterministischen Kontext-Refresh pro Userturn —
      // hier rein visuell, ohne jeden Zugriff auf echten Arbeitsstand.
      setContext((prev) => ({ ...prev, status: "refreshing" }));
      schedule(() => {
        bumpRevision();
        streamReply(trimmed);
      }, CONTEXT_REFRESH_MS);
    },
    [bumpRevision, nextId, schedule, status, streamReply],
  );

  const controls = useMemo<MockTutorControls>(
    () => ({
      bumpRevision,
      setContextStatus: (nextStatus) =>
        setContext((prev) => ({ ...prev, status: nextStatus })),
      simulateError: () => {
        clearTimers();
        setStatus("error");
        setIsTutorSpeaking(false);
        setErrorMessage("Connection to the tutor was lost. Please connect again.");
        setContext((prev) => ({ ...prev, status: "stale" }));
        // Ein Abbruch mitten im Turn laesst genau die Nachrichten scheitern, die
        // noch unterwegs waren: die laufende Antwort und eine Frage, auf die noch
        // keine Antwort begonnen hat.
        setMessages((prev) =>
          prev.map((message, index) => {
            if (message.state === "streaming") return { ...message, state: "failed" };
            const isPendingQuestion = index === prev.length - 1 && message.role === "user";
            return isPendingQuestion ? { ...message, state: "failed" } : message;
          }),
        );
      },
      simulateReconnect: () => {
        setStatus("reconnecting");
        setContext((prev) => ({ ...prev, status: "stale" }));
        schedule(() => {
          setStatus("connected");
          bumpRevision();
        }, RECONNECT_DELAY_MS);
      },
      reset: () => {
        clearTimers();
        setStatus("disconnected");
        setMessages(seedConversation ? seedMessages() : []);
        setIsTutorSpeaking(false);
        setErrorMessage(undefined);
        setContext(
          seedConversation
            ? { revision: "7", status: "ready" }
            : { revision: null, status: "unavailable" },
        );
      },
    }),
    [bumpRevision, clearTimers, schedule, seedConversation],
  );

  const startVoice = useCallback(async () => {
    setSwitching("voice");
    await new Promise<void>((resolve) => schedule(resolve, CONNECT_DELAY_MS));
    setMode("voice");
    setSwitching(null);
  }, [schedule]);

  const endVoice = useCallback(async () => {
    setSwitching("text");
    await new Promise<void>((resolve) => schedule(resolve, CONNECT_DELAY_MS));
    setMode("text");
    setSwitching(null);
  }, [schedule]);

  const speak = useCallback(
    async (messageId: string) => {
      setReadingId(messageId);
      await new Promise<void>((resolve) => schedule(resolve, 3 * CONNECT_DELAY_MS));
      setReadingId((current) => (current === messageId ? null : current));
    },
    [schedule],
  );

  const port = useMemo<TutorChatPort>(
    () => ({
      status,
      isTutorSpeaking,
      messages,
      context,
      errorMessage,
      connect,
      disconnect,
      sendText,
      mode,
      switching,
      startVoice,
      endVoice,
      readAloud: {
        activeId: readingId,
        phase: readingId === null ? null : "playing",
        failed: false,
        speak,
        stop: () => setReadingId(null),
      },
    }),
    [
      connect,
      context,
      disconnect,
      endVoice,
      errorMessage,
      isTutorSpeaking,
      messages,
      mode,
      readingId,
      sendText,
      speak,
      startVoice,
      status,
      switching,
    ],
  );

  return { port, controls };
}
