/**
 * Der Weg einer Userfrage nach draussen — Auftrag 12, §4.D.
 *
 * Genau vier Regeln, und sie sind der ganze Zweck dieser Datei:
 *
 *   1. Es gibt nie zwei WebRTC-Sitzungen. Ein laufender Startvorgang wird
 *      wiederverwendet, nicht verdoppelt.
 *   2. Turns gehen in der Reihenfolge hinaus, in der sie abgeschickt wurden, und
 *      jeder genau einmal.
 *   3. Ist die Conversation getrennt, wird sie beim Senden neu aufgebaut — lazy,
 *      mit der bisherigen History, und **erst danach** geht die neue Nachricht
 *      hinaus. Sie steht nicht in der uebergebenen History.
 *   4. Scheitert etwas davon, wird nichts zugestellt und nichts erfunden. Der
 *      Aufrufer erfaehrt es und laesst die Bubble sichtbar scheitern.
 *
 * **Bewusst ohne React und ohne ElevenLabs-Import.** Alles, was das SDK betrifft,
 * kommt als vier Funktionen herein. Dadurch sind genau die Faelle pruefbar, die
 * sich an einem echten Agenten nur schwer und nie kostenlos herstellen lassen:
 * zwei schnelle Sends waehrend eines laufenden Verbindungsaufbaus, ein
 * Tokenfehler mitten im Rollover, ein Abriss zwischen zwei Turns.
 *
 * ## A fifth rule since order 55: a new subexercise ends the session first
 *
 *   5. When the subexercise changes, the running conversation — standing or
 *      still being built — is ended, and **no new one can begin before the old
 *      one is gone** (order 55 §7, property (d)). `sessionChanged()` notices the
 *      change; `close()` ends; every `ensureOpen()` and every turn waits for a
 *      close in progress. A conversation is never started for the subexercise
 *      that was chosen before: its five values are read when it is started, not
 *      when it was asked for.
 *
 * Both new functions come in as optional dependencies (`closeConversation`,
 * `sessionKey`), so that a pipeline without them — every test written before
 * order 55 — behaves exactly as before.
 *
 * ## Order 56: a mode, and one way to change it
 *
 *   6. A conversation is opened in the **mode** `sessionMode()` names at that
 *      moment (`text` without the dependency). A change of mode is `reopen()`:
 *      the standing or building conversation is closed **first**, and the new
 *      one is opened only when the old one is gone — the same `close()` a change
 *      of subexercise uses, followed by the same `ensureOpen()` a Connect uses.
 *      There is no second way to switch, and the history travels as it does on
 *      every open: as `chat_history` (`variablesFor`). "Never two tutor
 *      sessions" is counted at the SDK fake in `tests/voice-mode.test.ts`.
 */
import { CHAT_HISTORY_VARIABLE } from "./chat-history";
import type { TutorMode } from "../oracle/contract";
import type { OpenCancel } from "./tutorSession";

export type TurnRequest = {
  /** Die sichtbare Nutzerfrage, markerfrei. */
  question: string;
  /**
   * Der serialisierte Verlauf **ohne** diese Frage, erhoben im Moment des
   * Absendens (Auftrag §4.D). Leerer String heisst: nichts zu uebergeben.
   */
  history: string;
};

export type TurnResult =
  | { ok: true; /** Was tatsaechlich auf der Leitung stand. */ wire: string; reconnected: boolean }
  | { ok: false; error: string };

export type TurnPipelineDeps = {
  /** Steht gerade eine Conversation? */
  isConnected: () => boolean;
  /**
   * Die vier bestehenden Sessionwerte im Moment der Initialisierung:
   * `canvas_markdown`, `subexercise_id`, `subexercise_md`, `context_revision`.
   * Ein Loesungsfeld ist ausdruecklich keines davon — Invariante S, siehe
   * `useTutorAgent.ts`.
   *
   * Ein reiner Lesevorgang — er markiert nichts dirty und loest keinen Tool-Aufruf
   * aus. Genau darauf kommt es an: eine neue Conversation soll den zuletzt
   * zugestellten Stand **mitbekommen**, nicht ihn neu anfordern.
   */
  sessionVariables: () => Record<string, string>;
  /**
   * Token holen, Conversation starten und aufloesen, sobald sie steht.
   * Muss werfen, wenn sie nicht zustande kommt — ein stilles „vielleicht" waere
   * hier der schlimmste Ausgang.
   *
   * `cancel` is set by `close()` (order 55): a connection being built for a
   * subexercise that is no longer chosen must not start its session.
   */
  openConversation: (variables: Record<string, string>, cancel: OpenCancel, mode: TutorMode) => Promise<void>;
  /**
   * Marker-Entscheidung und Start der vorbereitenden Canvas-Pipeline.
   *
   * Wird **nach** dem Verbindungsaufbau und unmittelbar vor dem Versand
   * aufgerufen. Andersherum haette ein gescheiterter Rollover eine Pipeline und
   * eine verbrauchte Revision hinterlassen, die niemand abholt.
   */
  buildWire: (question: string) => string;
  /** Uebergibt die Drahtfassung ans SDK. Wirft, wenn sie nicht angenommen wird. */
  deliver: (wire: string) => void;
  /**
   * End the conversation and resolve when it is gone (order 55). Without it,
   * `close()` only cancels a connection being built.
   */
  closeConversation?: () => Promise<void>;
  /**
   * What a conversation is about — the subexercise id (order 55). Without it,
   * `sessionChanged()` never closes anything.
   */
  sessionKey?: () => string;
  /**
   * The mode a conversation is opened in (order 56): read when it is started,
   * not when it was asked for — like the five values. Without it, `text`.
   */
  sessionMode?: () => TutorMode;
};

/** Zaehler fuer den Nachweis „hoechstens ein Startvorgang" (Auftrag §6.19). */
export type TurnPipelineStats = {
  /** Wie oft ein Verbindungsaufbau tatsaechlich BEGONNEN wurde. */
  opened: number;
  /** Wie oft ein bereits laufender Aufbau mitbenutzt wurde. */
  joined: number;
  delivered: number;
  failed: number;
  /** How often a conversation was ended by `close()` (order 55). */
  closed: number;
};

export type TurnPipeline = {
  send: (request: TurnRequest) => Promise<TurnResult>;
  /** Derselbe Gate wie beim Senden — fuer den „Verbinden"-Knopf der Kopfzeile. */
  ensureOpen: (history?: string) => Promise<void>;
  /** End the conversation, standing or being built; resolves when it is gone (order 55). */
  close: () => Promise<void>;
  /**
   * Change of mode (order 56): close what stands, then open anew in the mode
   * `sessionMode()` names now, with this history. Rejects as `ensureOpen` does.
   */
  reopen: (history?: string) => Promise<void>;
  /** Call on every change of the session start fields; closes when the subexercise changed. */
  sessionChanged: () => Promise<void>;
  stats: () => TurnPipelineStats;
};

function messageOf(caught: unknown): string {
  return caught instanceof Error ? caught.message : String(caught);
}

export function createTurnPipeline(deps: TurnPipelineDeps): TurnPipeline {
  const stats: TurnPipelineStats = { opened: 0, joined: 0, delivered: 0, failed: 0, closed: 0 };

  /**
   * Der laufende Verbindungsaufbau — die Stelle, an der „niemals zwei
   * Sitzungen" durchgesetzt wird.
   *
   * Das SDK hat zwar eine eigene Sperre (`ConversationProvider` verwirft ein
   * `startSession()` bei aktiver oder anstehender Sitzung stillschweigend), aber
   * genau dieses Stillschweigen ist das Problem: der zweite Aufrufer wartete
   * dann auf ein `onConnect`, das seiner Sitzung nie gilt, und liefe in seinen
   * Timeout. Deshalb wartet er hier auf DIESELBE Promise.
   */
  let opening: Promise<void> | null = null;

  /** The cancellation flag of the connection being built, if one is. */
  let openingCancel: { cancelled: boolean } | null = null;

  /**
   * A close in progress (order 55). While it runs, nothing opens and nothing is
   * delivered: the conversation it ends belongs to the subexercise before.
   */
  let closing: Promise<void> | null = null;

  /** The subexercise the standing or building conversation was started for. */
  let openKey: string | null = null;

  /**
   * Die fuenf Initialisierungswerte einer Conversation: vier Sessionwerte plus
   * `chat_history`.
   *
   * Vier davon gibt es laengst — sie standen bisher nur nicht auf der Leitung,
   * weil eine Conversation frueher immer die erste war. Mit dem lazy Rollover ist
   * sie das nicht mehr: die zweite Conversation wuesste sonst weder, was auf dem
   * Blatt steht, noch welche Aufgabe laeuft — und bei sauberem Canvas gaebe es
   * auch keinen Marker, der es nachholt. Deshalb gehen sie bei **jeder**
   * Initialisierung mit, auch bei der ersten.
   *
   * `chat_history` ist die fuenfte und beim ersten Verbinden leer. Sie wird
   * trotzdem gesetzt: ein Prompt, der `{{chat_history}}` liest, soll einen
   * definierten Wert vorfinden und keinen fehlenden.
   */
  const variablesFor = (history: string): Record<string, string> => ({
    ...deps.sessionVariables(),
    [CHAT_HISTORY_VARIABLE]: history,
  });

  const ensureOpen = (history = ""): Promise<void> => {
    // Order 55: after a change of subexercise, the old conversation goes first.
    if (closing) return closing.then(() => ensureOpen(history));
    if (deps.isConnected()) return Promise.resolve();
    if (opening) {
      stats.joined += 1;
      return opening;
    }

    const variables = variablesFor(history);
    const cancel = { cancelled: false };
    openingCancel = cancel;
    openKey = deps.sessionKey ? deps.sessionKey() : null;
    stats.opened += 1;
    const mode = deps.sessionMode ? deps.sessionMode() : "text";
    const run = (async () => {
      try {
        await deps.openConversation(variables, cancel, mode);
      } finally {
        opening = null;
        openingCancel = null;
      }
    })();
    opening = run;
    return run;
  };

  /**
   * End the conversation — the standing one, or the one being built.
   *
   * In this order: cancel a connection being built (it will not start its
   * session if it has not yet), end what the SDK has, wait until a connection
   * being built has settled, and end it too if it connected after all. Only then
   * is the close over — and only then can `ensureOpen()` begin a new one.
   */
  const close = (): Promise<void> => {
    if (closing) return closing;
    const pending = opening;
    if (openingCancel) openingCancel.cancelled = true;
    if (!pending && !deps.isConnected()) {
      openKey = null;
      return Promise.resolve();
    }

    stats.closed += 1;
    /*
     * `closing` is set **before** the work begins, and the work begins in a
     * microtask. Written as `closing = (async () => …)()`, a close with nothing
     * to await would run its `finally` synchronously — before the assignment —
     * and leave `closing` set for good; every later `ensureOpen()` would then
     * chain onto it without end. The DOM-free test of order 55 ran into exactly
     * that (`tests/tutor-session.test.ts`, the pipeline without `closeConversation`).
     */
    const run = new Promise<void>((resolve) => {
      queueMicrotask(async () => {
        try {
          if (deps.closeConversation) await deps.closeConversation();
          if (pending) await pending.catch(() => undefined);
          if (deps.isConnected() && deps.closeConversation) await deps.closeConversation();
        } catch {
          // A close that fails still ends: the next Connect must not wait for ever.
        } finally {
          closing = null;
          openKey = null;
          resolve();
        }
      });
    });
    closing = run;
    return run;
  };

  /**
   * The one way to change the mode. The close comes first and is awaited —
   * `ensureOpen()` would wait for it anyway (rule 5), but a reopen that started
   * the new session before the old one was gone would be exactly the second
   * session the invariant forbids; `tests/voice-mode.test.ts` plants that order
   * as its counter-probe. A close that fails still ends (see `close()`).
   */
  const reopen = async (history = ""): Promise<void> => {
    await close();
    await ensureOpen(history);
  };

  const sessionChanged = (): Promise<void> => {
    if (!deps.sessionKey) return Promise.resolve();
    const key = deps.sessionKey();
    if (openKey === null || key === openKey) return closing ?? Promise.resolve();
    return close();
  };

  /**
   * Die Warteschlange. Ein Turn wartet auf den vorherigen — sonst koennte der
   * zweite Send waehrend des Rollovers des ersten hinausgehen und die
   * Reihenfolge im Gespraech umdrehen.
   *
   * Bewusst eine Kette und kein Array: ein abgeschlossener Turn faellt aus der
   * Kette heraus, es gibt nichts aufzuraeumen und keinen Zustand, der
   * auseinanderlaufen kann.
   */
  let queue: Promise<unknown> = Promise.resolve();

  const run = async (request: TurnRequest): Promise<TurnResult> => {
    // Order 55: a turn never goes into the conversation of the subexercise before.
    if (closing) await closing;
    let reconnected = false;

    if (!deps.isConnected()) {
      reconnected = true;
      try {
        await ensureOpen(request.history);
      } catch (caught) {
        stats.failed += 1;
        return { ok: false, error: messageOf(caught) };
      }

      // Aufgeloest, aber trotzdem nicht verbunden: dann wird nichts zugestellt.
      if (!deps.isConnected()) {
        stats.failed += 1;
        return { ok: false, error: "The connection could not be established." };
      }
    }

    let wire: string;
    try {
      wire = deps.buildWire(request.question);
    } catch (caught) {
      stats.failed += 1;
      return { ok: false, error: messageOf(caught) };
    }

    try {
      deps.deliver(wire);
    } catch (caught) {
      stats.failed += 1;
      return { ok: false, error: messageOf(caught) };
    }

    stats.delivered += 1;
    return { ok: true, wire, reconnected };
  };

  const send = (request: TurnRequest): Promise<TurnResult> => {
    const task = queue.then(() => run(request));
    // Die Kette darf an einem gescheiterten Turn nicht abreissen.
    queue = task.then(
      () => undefined,
      () => undefined,
    );
    return task;
  };

  return { send, ensureOpen, close, reopen, sessionChanged, stats: () => ({ ...stats }) };
}
