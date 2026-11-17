import { ComposerPrimitive } from "@assistant-ui/react";
import type { TutorChatPort } from "./contract";
import { useT } from "../../lib/LanguageProvider";
import styles from "./TutorChatSurface.module.css";

/**
 * Composer auf Basis der assistant-ui-Composer-Primitiven.
 *
 * - Enter sendet, Shift+Enter fuegt eine Zeile ein (`submitMode="enter"`).
 * - Leere und reine Whitespace-Eingaben werden nicht versendet: der Send-Button
 *   ist ohne Inhalt deaktiviert, und `onNew` im Thread trimmt zusaetzlich.
 * - Ohne Verbindung bleibt beides bedienbar. Was daraus wird, entscheidet der
 *   Port: der ElevenLabs-Port baut die Conversation beim Senden neu auf, der
 *   Mock-Port laesst die Nachricht sichtbar scheitern. Die Surface kennt den
 *   Unterschied nicht und behauptet deshalb auch nichts darueber.
 */

const inputId = "tutor-chat-composer-input";
const hintId = "tutor-chat-composer-hint";

export type TutorChatComposerProps = {
  port: TutorChatPort;
};

export function TutorChatComposer({ port }: TutorChatComposerProps) {
  const t = useT();
  const isConnected = port.status === "connected";

  return (
    <ComposerPrimitive.Root className={styles.composer}>
      <label className={styles.srOnly} htmlFor={inputId}>
        {t("chat.composer.label")}
      </label>
      <ComposerPrimitive.Input
        id={inputId}
        className={styles.composerInput}
        placeholder={t("chat.composer.placeholder")}
        submitMode="enter"
        aria-describedby={hintId}
        rows={1}
        maxRows={8}
      />
      <div className={styles.composerFooter}>
        <p id={hintId} className={styles.composerHint}>
          {isConnected ? t("chat.composer.hint.connected") : t("chat.composer.hint.disconnected")}
        </p>
        <ComposerPrimitive.Send className={styles.composerSend}>
          {t("chat.composer.send")}
        </ComposerPrimitive.Send>
      </div>
    </ComposerPrimitive.Root>
  );
}
