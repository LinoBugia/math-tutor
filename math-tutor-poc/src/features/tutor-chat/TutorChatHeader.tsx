import type { TutorChatPort, TutorConnectionStatus, TutorContextIndicator } from "./contract";
import { useT } from "../../lib/LanguageProvider";
import type { Translate } from "../../lib/i18n";
import styles from "./TutorChatSurface.module.css";

/**
 * Kopfzeile des Tutor-Panels: Verbindungszustand, Context-Indikator, Einklappen.
 *
 * Der Context-Indikator ist eine reine Statuszeile, keine Debug-Konsole: Er zeigt
 * nur, ob der Arbeitsstand aktuell ist, und niemals dessen Inhalt.
 */

const statusKeys: Record<TutorConnectionStatus, Parameters<Translate>[0]> = {
  disconnected: "chat.status.disconnected",
  connecting: "chat.status.connecting",
  connected: "chat.status.connected",
  reconnecting: "chat.status.reconnecting",
  error: "chat.status.error",
};

function contextLabel(context: TutorContextIndicator, t: Translate): string {
  switch (context.status) {
    case "ready":
      return context.revision === null
        ? t("chat.context.ready")
        : t("chat.context.readyWithRevision", { revision: context.revision });
    case "refreshing":
      return t("chat.context.refreshing");
    case "stale":
      return t("chat.context.stale");
    case "unavailable":
      return t("chat.context.unavailable");
  }
}

export type TutorChatHeaderProps = {
  port: TutorChatPort;
  /** Bestimmt nur die Beschriftung des Einklapp-Buttons. */
  layout: "desktop" | "tablet" | "mobile";
  onMinimize: () => void;
};

export function TutorChatHeader({ port, layout, onMinimize }: TutorChatHeaderProps) {
  const t = useT();
  const isSwitching = port.switching !== null;
  const isBusy = port.status === "connecting" || port.status === "reconnecting" || isSwitching;
  const isConnected = port.status === "connected";
  const inVoice = port.mode === "voice";

  return (
    <header className={styles.header}>
      <div className={styles.headerTop}>
        <div className={styles.headerIdentity}>
          <h2 className={styles.headerTitle}>{t("chat.header.title")}</h2>
          <p className={styles.statusPill} data-status={port.status} data-mode={port.mode}>
            <span className={styles.statusDot} aria-hidden="true" />
            <span>{t(statusKeys[port.status])}</span>
            {inVoice && !isSwitching ? <span className={styles.modeTag}>{t("chat.voice.mode")}</span> : null}
          </p>
          {/*
            The small indicator while a change of mode runs (order 56 §2.2): it
            names the target and is gone the moment the new session stands.
          */}
          {isSwitching ? (
            <p className={styles.switchingBadge} data-switching={port.switching} role="status">
              <span className={styles.switchingDot} aria-hidden="true" />
              {port.switching === "voice" ? t("chat.voice.switchingToVoice") : t("chat.voice.switchingToText")}
            </p>
          ) : null}
          {port.isTutorSpeaking ? (
            <p className={styles.speakingBadge}>
              <span className={styles.speakingBars} aria-hidden="true" />
              {t("chat.header.speaking")}
            </p>
          ) : null}
        </div>

        <div className={styles.headerActions}>
          {/*
            Voice as an option (order 56 §2.2 and §2.4): *Speak* ends the text
            session and builds a voice session; *End call* comes back to text.
            One of the two is on the page, never both; while a change runs, it
            is disabled and the indicator above says what is happening.
          */}
          {inVoice ? (
            <button
              type="button"
              className={`${styles.headerButton} ${styles.voiceButton}`}
              onClick={() => void port.endVoice()}
              disabled={isSwitching}
              title={t("chat.voice.end.title")}
              data-action="voice-end"
            >
              {t("chat.voice.end")}
            </button>
          ) : (
            <button
              type="button"
              className={`${styles.headerButton} ${styles.voiceButton}`}
              onClick={() => void port.startVoice()}
              disabled={isBusy}
              title={t("chat.voice.start.title")}
              data-action="voice-start"
            >
              {t("chat.voice.start")}
            </button>
          )}
          {/*
            The chat's own Connect (order 55 §6): prepare, token, text session.
            `data-action` names it for the DOM property test of the client flow.
          */}
          <button
            type="button"
            className={styles.headerButton}
            onClick={() => void (isConnected ? port.disconnect() : port.connect())}
            disabled={isBusy}
            data-action={isConnected ? "tutor-disconnect" : "tutor-connect"}
          >
            {isConnected ? t("chat.header.disconnect") : t("chat.header.connect")}
          </button>
          <button
            type="button"
            className={styles.headerButton}
            onClick={onMinimize}
            aria-expanded={true}
          >
            {layout === "mobile" ? t("chat.header.backToWorkspace") : t("chat.header.collapse")}
          </button>
        </div>
      </div>

      <p className={styles.contextLine} data-context={port.context.status} aria-live="polite">
        <span className={styles.contextDot} aria-hidden="true" />
        {contextLabel(port.context, t)}
      </p>

      {port.errorMessage ? (
        <p className={styles.errorLine} role="alert">
          {port.errorMessage}
        </p>
      ) : null}
    </header>
  );
}
