/**
 * *Connect to TIHS* — bottom left, the first thing the client asks of the host
 * (order 55 §2).
 *
 * Before it is pressed, nothing talks to the host and nothing else of the flow
 * is on the page. Afterwards it shows the name of the instance, or a message
 * that says what went wrong and a button to try again. The canvas is usable in
 * every one of these states: this is a card over it, not a gate in front of it.
 *
 * The message never repeats text of the host (`fehlertext.ts`).
 */
import { useT } from "../../lib/LanguageProvider";
import { hostFehlerSchluessel } from "./fehlertext";
import type { HostConnectionState } from "./hostConnection";
import styles from "./FlowOverlay.module.css";

/** The address this page runs under, or nothing where there is no window (the Node test run). */
function pageOrigin(): string {
  return typeof window === "undefined" ? "" : window.location.origin;
}

export type HostConnectProps = {
  state: HostConnectionState;
  onConnect: () => void;
};

export function HostConnect({ state, onConnect }: HostConnectProps) {
  const t = useT();

  if (state.phase === "connected") {
    const name = state.instance?.label || state.instance?.id || "";
    return (
      <section className={`${styles.card} ${styles.host}`} data-flow="host" data-host="connected">
        <span className={styles.connected}>
          <span className={styles.connectedDot} aria-hidden="true" />
          {t("oracle.host.connected", { label: name })}
        </span>
      </section>
    );
  }

  const checking = state.phase === "checking";
  return (
    <section className={`${styles.card} ${styles.host}`} data-flow="host" data-host={state.phase}>
      <button
        type="button"
        className={styles.button}
        data-action="host-connect"
        disabled={checking}
        title={t("oracle.host.connect.title")}
        onClick={onConnect}
      >
        {checking
          ? t("oracle.host.checking")
          : state.phase === "failed"
            ? t("oracle.host.retry")
            : t("oracle.host.connect")}
      </button>
      {state.phase === "failed" ? (
        <p className={styles.error} role="alert">
          {/*
            `origin` is the page's own address — the one to allow on the host when
            the browser blocked the reply (order 56, addendum). Only that sentence
            uses it; the others leave the placeholder unused.
          */}
          {t(hostFehlerSchluessel(state.error), { origin: pageOrigin() })}
        </p>
      ) : null}
    </section>
  );
}
