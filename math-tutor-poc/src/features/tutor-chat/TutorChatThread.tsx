import {
  AssistantRuntimeProvider,
  MessagePrimitive,
  ThreadPrimitive,
  useExternalStoreRuntime,
} from "@assistant-ui/react";
import type {
  AppendMessage,
  MessageState,
  MessageStatus,
  TextMessagePartComponent,
  ThreadMessageLike,
} from "@assistant-ui/react";
import type { TutorChatMessage, TutorChatPort } from "./contract";
import { TutorChatComposer } from "./TutorChatComposer";
import { TutorMarkdown } from "./TutorMarkdown";
import { useT } from "../../lib/LanguageProvider";
import type { Translate } from "../../lib/i18n";
import styles from "./TutorChatSurface.module.css";

/**
 * Thread-Darstellung auf Basis der assistant-ui-Primitiven.
 *
 * Wichtige Abgrenzung: assistant-ui liefert hier ausschliesslich Verhalten
 * (Thread-/Message-/Composer-Zustand, Viewport-Autoscroll, Tastaturbedienung).
 * Die Wahrheitsquelle bleibt `TutorChatPort`; ueber `useExternalStoreRuntime`
 * ist die Runtime unsere eigene. Es gibt kein AI-SDK, keinen Modell-Adapter und
 * keine Backend-Annahme — `onNew` ruft nur `port.sendText()`.
 */

const roleKeys: Record<TutorChatMessage["role"], Parameters<Translate>[0]> = {
  user: "chat.role.user",
  assistant: "chat.role.assistant",
  system: "chat.role.system",
};

function assistantStatus(state: TutorChatMessage["state"]): MessageStatus {
  if (state === "streaming") return { type: "running" };
  if (state === "failed") return { type: "incomplete", reason: "error" };
  return { type: "complete", reason: "stop" };
}

/**
 * `status` gibt es im assistant-ui-Modell nur fuer Assistant-Nachrichten. Damit
 * die Surface auch fehlgeschlagene User-Nachrichten kennzeichnen kann, reist der
 * Port-Zustand zusaetzlich in `metadata.custom`.
 */
function toThreadMessage(message: TutorChatMessage): ThreadMessageLike {
  return {
    id: message.id,
    role: message.role,
    content: [{ type: "text", text: message.content }],
    createdAt: new Date(message.createdAt),
    status: message.role === "assistant" ? assistantStatus(message.state) : undefined,
    metadata: { custom: { tutorState: message.state ?? "final" } },
  };
}

const TutorTextPart: TextMessagePartComponent = ({ text }) => <TutorMarkdown content={text} />;

/**
 * Read-aloud per tutor reply (order 56 §2.6). **Not on the page in a voice
 * session** — the tutor speaks there anyway; `tests/read-aloud.test.ts` holds
 * that. While this reply loads or plays, the button is a Stop button; one
 * playback at a time is the port's rule, this is only its face.
 */
function ReadAloudButton({ port, messageId }: { port: TutorChatPort; messageId: string }) {
  const t = useT();
  if (port.mode === "voice") return null;
  const mine = port.readAloud.activeId === messageId;
  if (mine) {
    return (
      <button
        type="button"
        className={styles.readAloudButton}
        onClick={() => port.readAloud.stop()}
        title={t("chat.readAloud.stop.title")}
        data-action="read-aloud-stop"
        data-phase={port.readAloud.phase ?? "playing"}
      >
        {port.readAloud.phase === "loading" ? t("chat.readAloud.loading") : t("chat.readAloud.stop")}
      </button>
    );
  }
  return (
    <button
      type="button"
      className={styles.readAloudButton}
      onClick={() => void port.readAloud.speak(messageId)}
      title={t("chat.readAloud.play.title")}
      data-action="read-aloud"
    >
      {t("chat.readAloud.play")}
    </button>
  );
}

function TutorChatMessageItem({ message, port }: { message: MessageState; port: TutorChatPort }) {
  const t = useT();
  const tutorState = message.metadata.custom?.["tutorState"];
  const isFailed = tutorState === "failed";
  const isStreaming = tutorState === "streaming";
  const readable = message.role === "assistant" && !isFailed && !isStreaming;

  const roleClass =
    message.role === "user"
      ? styles.messageUser
      : message.role === "system"
        ? styles.messageSystem
        : styles.messageAssistant;

  return (
    <MessagePrimitive.Root
      className={[styles.message, roleClass, isFailed ? styles.messageFailed : ""]
        .filter(Boolean)
        .join(" ")}
      data-role={message.role}
      data-state={String(tutorState ?? "final")}
    >
      <p className={styles.messageRole}>{t(roleKeys[message.role])}</p>
      <div className={styles.messageBody}>
        <MessagePrimitive.Parts components={{ Text: TutorTextPart }} />
        {isStreaming ? (
          <span className={styles.streamingDot} aria-label={t("chat.streaming.ariaLabel")} />
        ) : null}
      </div>
      {isFailed ? (
        <p className={styles.failedHint}>
          {message.role === "assistant" ? t("chat.failed.assistant") : t("chat.failed.user")}
        </p>
      ) : null}
      {readable ? (
        <div className={styles.messageTools}>
          <ReadAloudButton port={port} messageId={message.id} />
        </div>
      ) : null}
    </MessagePrimitive.Root>
  );
}

export type TutorChatThreadProps = {
  port: TutorChatPort;
};

export function TutorChatThread({ port }: TutorChatThreadProps) {
  const t = useT();
  const runtime = useExternalStoreRuntime<TutorChatMessage>({
    messages: port.messages,
    isRunning: port.messages.some((message) => message.state === "streaming"),
    /*
     * Gesperrt ist das Senden nur, solange eine Verbindung gerade AUFGEBAUT wird —
     * ein zweiter Klick koennte daraus keinen zweiten Aufbau machen, wohl aber
     * eine zweite Nachricht in ungeklaerter Reihenfolge.
     *
     * Im getrennten Zustand ist es ausdruecklich erlaubt (Auftrag 12 §4.D): eine
     * beendete ElevenLabs-Conversation beendet nicht die Unterhaltung. Der Port
     * baut beim Senden lazy neu auf und uebergibt dabei den bisherigen Verlauf.
     * Waere das Feld hier gesperrt, waere genau dieser Weg unerreichbar.
     */
    isSendDisabled: port.status === "connecting" || port.status === "reconnecting",
    convertMessage: toThreadMessage,
    onNew: async (message: AppendMessage) => {
      const text = message.content
        .map((part) => (part.type === "text" ? part.text : ""))
        .join("")
        .trim();
      if (text.length === 0) return;
      await port.sendText(text);
    },
  });

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <ThreadPrimitive.Root className={styles.thread}>
        {/*
          `autoScroll` haelt die Ansicht nur am Ende, wenn der Nutzer bereits am
          Ende ist. Wer nach oben gescrollt hat, bleibt dort — waehrend des
          Streamings gibt es keine Sprünge.
        */}
        <ThreadPrimitive.Viewport className={styles.viewport} autoScroll role="log">
          <ThreadPrimitive.Empty>
            <div className={styles.empty}>
              <p className={styles.emptyTitle}>{t("chat.empty.title")}</p>
              <p className={styles.emptyHint}>{t("chat.empty.hint")}</p>
            </div>
          </ThreadPrimitive.Empty>

          <ThreadPrimitive.Messages>
            {({ message }) => <TutorChatMessageItem message={message} port={port} />}
          </ThreadPrimitive.Messages>
          {port.readAloud.failed ? (
            <p className={styles.failedHint} role="alert">
              {t("chat.readAloud.failed")}
            </p>
          ) : null}

          <ThreadPrimitive.ViewportFooter className={styles.viewportFooter}>
            <ThreadPrimitive.ScrollToBottom className={styles.scrollToBottom}>
              {t("chat.scrollToBottom")}
            </ThreadPrimitive.ScrollToBottom>
          </ThreadPrimitive.ViewportFooter>
        </ThreadPrimitive.Viewport>

        <TutorChatComposer port={port} />
      </ThreadPrimitive.Root>
    </AssistantRuntimeProvider>
  );
}
