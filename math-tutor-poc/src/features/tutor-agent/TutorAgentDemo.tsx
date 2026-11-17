/**
 * Minimale Bedienoberflaeche fuer den M4a-Spike — Projektauftrag 3, §5.
 *
 * Ausdruecklich KEIN Produkt-Chat: die Chat Surface entsteht in Stream A
 * (`08-m4a-chat-shell-parallel-contract.md`). Was hier steht, ist das Noetigste, um
 * die Akzeptanzkriterien vorzufuehren — Verbinden, Senden, den Canvas dirty machen,
 * und ein Debug-Panel, das Userturns, markierte Turns, Tool-Aufrufe, Wartezeit und
 * Rueckgabegroesse zeigt.
 *
 * Der Vergleich „gesendete Turns" gegen „Tool-Aufrufe" ist der Kern des Nachweises
 * aus Auftrag 11 §7: bei sauberem Canvas darf die zweite Zahl nicht steigen.
 */
import { useState } from "react";
import { ConversationProvider } from "@elevenlabs/react";
import { useTutorAgent } from "./useTutorAgent";
import styles from "./TutorAgentDemo.module.css";

const STATUS_TEXT: Record<string, string> = {
  disconnected: "disconnected",
  connecting: "connecting …",
  connected: "connected",
  error: "error",
};

function Surface() {
  const agent = useTutorAgent();
  const [draft, setDraft] = useState("");

  const send = () => {
    // Bewusst nicht abgewartet: die Eingabe soll sofort frei sein. Der Ausgang
    // steht danach in der Turn-Tabelle des Debug-Panels.
    void agent.sendText(draft);
    setDraft("");
  };

  return (
    <div className={styles.root}>
      <header className={styles.head}>
        <h1 className={styles.title}>M4a — Agent Context Refresh</h1>
        <span className={`${styles.status} ${styles[`status--${agent.status}`] ?? ""}`}>
          {STATUS_TEXT[agent.status] ?? agent.status}
        </span>
        {agent.status === "connected" ? (
          <button type="button" className={styles.btn} onClick={agent.disconnect}>
            Disconnect
          </button>
        ) : (
          <button
            type="button"
            className={`${styles.btn} ${styles["btn--primary"]}`}
            onClick={agent.connect}
            disabled={agent.status === "connecting"}
          >
            Connect
          </button>
        )}
      </header>

      {agent.error && <p className={styles.error}>{agent.error}</p>}

      <div className={styles.columns}>
        <section className={styles.chat}>
          <div className={styles.transcript}>
            {agent.transcript.length === 0 && (
              <p className={styles.empty}>
                Nothing said yet. Connect, then ask something like: “Which exercise is on the
                sheet right now?”
              </p>
            )}
            {agent.transcript.map((entry) => (
              <p key={entry.id} className={`${styles.line} ${styles[`line--${entry.role}`]}`}>
                <span className={styles.who}>{entry.role === "user" ? "You" : "Tutor"}</span>
                {entry.text}
              </p>
            ))}
          </div>

          <div className={styles.composer}>
            <input
              className={styles.input}
              value={draft}
              placeholder="Question for the tutor …"
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") send();
              }}
              disabled={agent.status !== "connected"}
            />
            <button
              type="button"
              className={`${styles.btn} ${styles["btn--primary"]}`}
              onClick={send}
              disabled={agent.status !== "connected" || draft.trim() === ""}
            >
              Send
            </button>
          </div>
        </section>

        <aside className={styles.panel}>
          <h2 className={styles.h2}>Work context (mock)</h2>
          <dl className={styles.facts}>
            <dt>Revision</dt>
            <dd>{agent.context.context_revision}</dd>
            <dt>Status</dt>
            <dd>{agent.context.context_status}</dd>
            <dt>Canvas</dt>
            <dd>{agent.dirty ? "changed — the next turn will be marked" : "unchanged"}</dd>
            <dt>Exercise</dt>
            <dd className={styles.excerpt}>{agent.context.subexercise_md || "—"}</dd>
          </dl>

          <div className={styles.actions}>
            <button type="button" className={styles.btn} onClick={agent.markCanvasDirty}>
              Keep working on the sheet
            </button>
            <label className={styles.toggle}>
              <input
                type="checkbox"
                checked={agent.context.context_status === "stale"}
                onChange={(event) => agent.setStale(event.target.checked)}
              />
              force stale
            </label>
            <label className={styles.toggle}>
              <input
                type="checkbox"
                checked={agent.toolDelayMs > 0}
                onChange={(event) => agent.setToolDelayMs(event.target.checked ? 1000 : 0)}
              />
              Delay tool by 1 s
            </label>
            <label className={styles.toggle}>
              <input
                type="checkbox"
                checked={agent.pipelineDelayMs >= 1000}
                onChange={(event) => agent.setPipelineDelayMs(event.target.checked ? 1000 : 40)}
              />
              Delay pipeline by 1 s
            </label>
          </div>

          <h2 className={styles.h2}>User turns</h2>
          <dl className={styles.facts}>
            <dt>sent</dt>
            <dd>{agent.turns.length}</dd>
            <dt>of those marked</dt>
            <dd>{agent.turns.filter((turn) => turn.marked).length}</dd>
            <dt>tool calls</dt>
            <dd>{agent.calls.length}</dd>
          </dl>

          <h2 className={styles.h2}>Client Tool</h2>
          <dl className={styles.facts}>
            <dt>last duration</dt>
            <dd>{agent.lastCall ? `${agent.lastCall.durationMs} ms` : "—"}</dd>
            <dt>of that waiting</dt>
            <dd>{agent.lastCall ? `${agent.lastCall.waitedMs} ms` : "—"}</dd>
            <dt>Pipeline</dt>
            <dd>{agent.lastCall?.pipelineMs != null ? `${agent.lastCall.pipelineMs} ms` : "—"}</dd>
            <dt>last revision</dt>
            <dd>{agent.lastCall?.revision ?? "—"}</dd>
            <dt>return size</dt>
            <dd>{agent.lastCall ? `${agent.lastCall.bytes} B` : "—"}</dd>
          </dl>

          {agent.calls.length > 0 && (
            <ol className={styles.calls}>
              {agent.calls.slice(-6).map((call) => (
                <li key={call.index}>
                  #{call.index} · {call.revision} · {call.status} · {call.durationMs} ms (
                  {call.waitedMs} ms waiting) · {call.bytes} B · {call.trigger}
                </li>
              ))}
            </ol>
          )}
        </aside>
      </div>
    </div>
  );
}

/**
 * `useConversation` und `useConversationClientTool` verlangen den Provider als
 * Elternteil (geprueft in den Typdefinitionen von 1.12.4) — deshalb diese Huelle.
 */
export function TutorAgentDemo() {
  return (
    <ConversationProvider>
      <Surface />
    </ConversationProvider>
  );
}
