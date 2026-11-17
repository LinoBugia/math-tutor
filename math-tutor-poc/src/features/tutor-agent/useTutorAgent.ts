/**
 * Die Agent-Anbindung — M4a, zuletzt Auftrag 12
 * (`12-m4a-real-canvas-app-integration.md`).
 *
 * Vier Dinge passieren hier, und nur diese vier:
 *
 *   1. eine WebRTC-Conversation mit einem serverseitig geminteten Token starten —
 *      **lazy**: erst wenn wirklich gesendet wird, und niemals zweimal parallel.
 *      Since order 55: the token comes from the host (`GET /api/tutor/token`,
 *      the local token service is gone), `prepare` goes first, the session is a
 *      **text** session (`textOnly`), and a change of subexercise ends it before
 *      a new one can begin (`tutorSession.ts`, `turnPipeline.ts`). Since order
 *      56 the session has a **mode**: text by default over a WebSocket with a
 *      signed URL, voice on the learner's button over WebRTC with a token; a
 *      change of mode is one `reopen()` of the pipeline (`voiceMode.ts`), the
 *      chat stays, and the tutor gets it as `chat_history`. Every start also
 *      carries the page's language as the override `agent.language`, so that a
 *      change of mode never changes the tutor's language (addendum, point 7),
 *   2. beim Senden entscheiden, ob der Turn markiert hinausgeht, und im dirty Fall
 *      die vorbereitende Pipeline **starten, ohne auf sie zu warten**,
 *   3. das Client Tool `refresh_canvas_context` registrieren, das genau auf diese
 *      Pipeline wartet — und sonst nichts tut,
 *   4. die sichtbare Produkt-History halten, die eine einzelne Conversation
 *      **ueberlebt**, und sie bei einer Neuinitialisierung als `chat_history`
 *      uebergeben.
 *
 * Kein OCR, kein Oracle, kein Server-Aufruf im Tool selbst. Der Aufruf blockiert die
 * Tutorantwort; alles, was hier dauert, ist Stille im Gespraech.
 *
 * **Sichtbarer und interner Text.** Die markierte Fassung existiert ausschliesslich
 * als Argument von `sendUserMessage()`. Sie wird nirgends gespeichert — nicht im
 * Transcript, nicht im Port, nicht im Debug-Panel. Der Marker kann die Chat-Surface
 * deshalb nicht erreichen (Auftrag 11 §5).
 *
 * **Die Reihenfolge- und Rollover-Logik steht nicht hier**, sondern in
 * `turnPipeline.ts`. Der Grund ist der Nachweis: „hoechstens ein Startvorgang bei
 * schnellen Mehrfach-Sends" und „Tokenfehler mitten im Rollover" lassen sich an
 * einem echten Agenten nur schwer und nie kostenlos herstellen. Als eingespeiste
 * Funktionen sind sie im Node-Testlauf reproduzierbar.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useConversation, useConversationClientTool } from "@elevenlabs/react";
import { tutorContextCache, pipelineKnobs, type TutorContextView } from "../../lib/tutor-context-cache";
import { useI18n } from "../../lib/LanguageProvider";
import type { Language } from "../../lib/i18n";
import type { TutorMode } from "../oracle/contract";
import { createOracleClient, OracleRequestError } from "../oracle/oracle-client";
import { tutorFehlerSchluessel, voiceStartFehlerSchluessel } from "../oracle/fehlertext";
import { fehlerAus } from "../oracle/uploadSession";
import { serializeChatHistory } from "./chat-history";
import { createReadAloud, type ReadAloudView } from "./readAloud";
import { browserPlayer } from "./readAloudPlayer";
import { createTurnPipeline } from "./turnPipeline";
import { SessionCancelled, createTutorSession, type OpenCancel, type TutorSession } from "./tutorSession";
import { createVoiceMode, isSilencePlaceholder, type VoiceMode, type VoiceModeView } from "./voiceMode";
import {
  REFRESH_TOOL_NAME,
  buildMarkedMessage,
  normalizeRevisionId,
  readIncomingMessage,
  readMarkedRevision,
  type SentTurn,
  type ToolCall,
  type TranscriptEntry,
} from "./contract";

/**
 * Modulweite Stellschraube fuer den Latenznachweis (Auftrag 11 §7, Zeile „Latenz").
 *
 * Bewusst ausserhalb von React: den Wert setzt mal die Agent-Demo, mal die
 * Chat-Demo — beide sollen dieselbe Verzoegerung treffen, ohne dass die eine die
 * andere kennen muss. Im echten Betrieb bleibt sie 0 und damit wirkungslos.
 */
export const toolDebugKnobs = { delayMs: 0 };

/**
 * Wie lange auf `onConnect` gewartet wird, bevor der Aufbau als gescheitert gilt.
 *
 * Grosszuegig, aber endlich. Ohne Obergrenze bliebe eine Nachricht bei einem
 * stillen Verbindungsproblem fuer immer „unterwegs" — und die Nutzerin saehe eine
 * Bubble, die weder ankommt noch scheitert.
 */
const CONNECT_TIMEOUT_MS = 20_000;

/**
 * How long a close waits for `onDisconnect` of a live session (order 55).
 *
 * The SDK releases the conversation at once and closes the room behind it;
 * `onDisconnect` usually follows within a moment. Past this bound the session
 * counts as gone, so that the chat's *Connect* never stays blocked.
 */
const DISCONNECT_WAIT_MS = 5_000;

/**
 * How long a change of mode waits for a running tool call and for the canvas
 * pipeline before it closes the old session (order 56 §2.7). Past this bound the
 * change goes ahead with the state the cache has; the next marked turn fetches
 * the rest, as it does after any missed refresh.
 */
const SETTLE_CONTEXT_MS = 5_000;

/** The SDK's word when the dashboard does not allow an override (addendum, point 7). */
const OVERRIDE_REFUSED = /override/i;

let entryCounter = 0;
const nextId = () => `e${(entryCounter += 1)}`;

/** Ein lokal angelegter Userturn, der auf seine moegliche Spiegelung wartet. */
type OutboxEntry = { text: string; at: number };

/** Nach dieser Zeit gilt eine ausbleibende Spiegelung als „kommt nicht mehr". */
const OUTBOX_TTL_MS = 30_000;

export function useTutorAgent() {
  const [transcript, setTranscript] = useState<readonly TranscriptEntry[]>([]);
  const [calls, setCalls] = useState<readonly ToolCall[]>([]);
  const [turns, setTurns] = useState<readonly SentTurn[]>([]);
  const [context, setContext] = useState<TutorContextView>(() => tutorContextCache.getCurrent());
  const [dirty, setDirty] = useState(() => tutorContextCache.getState().dirty);
  const [error, setError] = useState<string | null>(null);
  const [connecting, setConnecting] = useState(false);
  const [toolDelayMs, setToolDelayMsState] = useState(toolDebugKnobs.delayMs);
  const [pipelineDelayMs, setPipelineDelayMsState] = useState(pipelineKnobs.delayMs);
  /**
   * Laeuft gerade ein Tool-Aufruf?
   *
   * Genau in diesem Fenster wartet der Tutor auf den Kontext — die Chat-Surface
   * zeigt dafuer „Arbeitsstand wird aktualisiert …" (siehe elevenLabsTutorPort.ts).
   */
  const [toolRunning, setToolRunning] = useState(false);

  const setToolDelayMs = useCallback((ms: number) => {
    toolDebugKnobs.delayMs = ms;
    setToolDelayMsState(ms);
  }, []);

  const setPipelineDelayMs = useCallback((ms: number) => {
    pipelineKnobs.delayMs = ms;
    setPipelineDelayMsState(ms);
  }, []);

  const callIndex = useRef(0);
  const turnIndex = useRef(0);

  /**
   * Der Verlauf als Ref.
   *
   * Die Serialisierung fuer `chat_history` passiert in einem Callback, der die
   * Conversation ueberlebt; ein `transcript` aus dem Closure waere dort der
   * Stand von vorgestern. Der Ref wird beim Rendern nachgezogen — dieselbe
   * Bauart wie `ocrRef` in `App.tsx`.
   */
  const transcriptRef = useRef<readonly TranscriptEntry[]>(transcript);
  transcriptRef.current = transcript;

  /**
   * Die Tutor-Sitzung — since order 55 its own module (`tutorSession.ts`).
   *
   * Whether a conversation stands is still **not** derived from a render: the
   * module sets it in `onConnect`, in the same tick the waiting send continues
   * in. What moved there is the order of Connect (prepare, token, text session)
   * and the waiting, so that the Node test run can drive them against a fake of
   * the SDK. A ref, because the SDK's callbacks below are built before it.
   */
  const sessionRef = useRef<TutorSession | null>(null);

  /**
   * The mode of the session and its changes — order 56, its own module
   * (`voiceMode.ts`), as a ref for the same reason as `sessionRef`: the SDK's
   * callbacks below are built before it, and the pipeline reads the mode from
   * it when a session is started.
   */
  const voiceModeRef = useRef<VoiceMode | null>(null);
  const [voice, setVoice] = useState<VoiceModeView>({
    mode: "text",
    switching: null,
    voiceIdleSeconds: null,
    voiceReplyWaitSeconds: null,
    idleTimerArmed: false,
    idleRemainingMs: null,
    turn: null,
    replyWaitRemainingMs: null,
    tutorSpeaking: false,
  });

  /** The running `refresh_canvas_context`, if one is — a change of mode waits for it. */
  const toolPromise = useRef<Promise<unknown> | null>(null);

  /**
   * The page's language goes to the agent as the override `agent.language` with
   * every start (addendum of order 56, point 7). When the dashboard does not
   * allow that override, the start is repeated once without it and the chat
   * says so; the session then runs in the agent's default language.
   */
  const { t, language } = useI18n();
  const languageRef = useRef<Language>(language);
  languageRef.current = language;
  const languageOverrideAllowed = useRef(true);

  /**
   * Zaehler fuer den Nachweis aus Auftrag 12 §6.19 — und nur dafuer.
   *
   * `tokenRequests` und `sessionStarts` muessen bei schnellen Mehrfach-Sends
   * beide bei 1 stehen bleiben; `disconnects` belegt, dass ein Abriss von sich
   * aus nichts ausloest (§6.14).
   */
  const sessionStats = useRef({ tokenRequests: 0, sessionStarts: 0, disconnects: 0 });

  /**
   * Die Outbox: lokal angelegte Userfragen, die noch nicht quittiert sind.
   *
   * Ob ElevenLabs die ausgehende Usernachricht ueber `onMessage` zurueckspiegelt,
   * legen die SDK-Typen nicht fest (`MessagePayload` sagt darueber nichts). Diese
   * Liste faengt beide Faelle: kommt eine Spiegelung, quittiert sie den bestehenden
   * Eintrag statt eine zweite Bubble zu erzeugen; kommt keine, verfaellt er
   * folgenlos. Jeder Eintrag wird genau **einmal** quittiert — dieselbe Frage
   * zweimal gestellt ergibt also weiterhin zwei Bubbles (Auftrag 11 §5).
   */
  const outbox = useRef<OutboxEntry[]>([]);

  /**
   * Die zuletzt hinausgeschickte Drahtfassung — **nur unter `import.meta.env.DEV`**.
   *
   * Das ist die einzige Stelle im Code, an der eine markierte Nachricht ueberhaupt
   * abgelegt wird, und sie existiert allein fuer den Nachweis: nur so laesst sich
   * ohne verbundenen Agenten zeigen, dass der Marker draussen draufsteht und im
   * Transcript trotzdem fehlt. Im Produktionsbuild fehlt der Zweig.
   */
  const lastWire = useRef<string | null>(null);

  /**
   * Die zuletzt uebergebenen Dynamic Variables — **nur unter `import.meta.env.DEV`**.
   *
   * Ohne sie liesse sich „die neue Conversation bekam alle fuenf Werte" (vier
   * Sessionstart-Variablen plus die Kennung) nur im
   * ElevenLabs-Dashboard nachlesen. Hier steht es im Browser und ist damit
   * automatisiert pruefbar. Enthaelt ausschliesslich Kontextwerte, nie den Token.
   */
  const lastVariables = useRef<Record<string, string> | null>(null);

  /**
   * Die einmalige lokale Erstbegruessung — Auftrag „einmalige Begruessung ohne
   * ElevenLabs-First-Message".
   *
   * Kein Dashboard-First-Message-Feld mehr (das ist Linos Bereich und wird hier
   * nicht angefasst): stattdessen legt der Client selbst genau einen sichtbaren
   * `greeting`-Eintrag an, sobald diese Komponente das erste Mal steht — nicht
   * beim Verbindungsaufbau, sondern beim Mount, damit die Begruessung sofort da
   * ist und nicht erst nach dem ersten `connect()`.
   *
   * Der Ref-Wächter ist noetig wegen React 18 StrictMode: `main.tsx` und
   * `chat-demo.tsx` rendern beide unter `<StrictMode>`, das im Dev-Betrieb jeden
   * Mount-Effekt zweimal ausfuehrt, um unreine Effekte aufzudecken. Ohne den
   * Wächter stuenden zwei Begruessungen im Verlauf. Ein Reconnect oder der lazy
   * Rollover ruft diesen Effekt nicht erneut auf — er haengt an nichts, was sich
   * dabei aendert (Auftrag: „nie erneut bei Reconnect/Rollover").
   *
   * Der Text kommt bewusst aus genau einem Schluessel (`chat.greeting`, siehe
   * `i18n.ts`) — die einzige Stelle, die ein spaeterer Oracle-Text ersetzt.
   *
   * **Folgt der Sprachwahl.** Anders als eine echte Tutor-Antwort ist die
   * Begruessung ausschliesslich unser eigener, lokal erzeugter Text — es gibt
   * keinen Grund, sie auf dem Stand der Sprache einzufrieren, die beim ersten
   * Rendern zufaellig aktiv war. Schaltet die Schuelerin danach die Sprache um,
   * zieht der zweite Zweig unten den bereits sichtbaren Eintrag nach, statt einen
   * zweiten anzulegen.
   */
  const greetingInserted = useRef(false);
  useEffect(() => {
    const text = t("chat.greeting");
    if (!greetingInserted.current) {
      greetingInserted.current = true;
      setTranscript((previous) => [
        ...previous,
        { id: nextId(), role: "greeting", text, at: Date.now(), state: "final" },
      ]);
      return;
    }
    setTranscript((previous) =>
      previous.map((entry) => (entry.role === "greeting" ? { ...entry, text } : entry)),
    );
  }, [t]);

  // Der Cache ist die Quelle; die Oberflaeche spiegelt ihn nur.
  useEffect(
    () =>
      tutorContextCache.subscribe((view) => {
        setContext(view);
        setDirty(tutorContextCache.getState().dirty);
      }),
    [],
  );

  const conversation = useConversation({
    onConnect: () => {
      setError(null);
      sessionRef.current?.onConnect();
      voiceModeRef.current?.onConnected();
    },
    onDisconnect: () => {
      /*
       * Ein Abriss beendet die Conversation — **nicht** die Produkt-Session.
       * Hier wird deshalb bewusst nichts geholt, nichts gestartet und vor allem
       * nichts geleert: der sichtbare Verlauf bleibt unveraendert stehen
       * (Auftrag 12 §4.D, Nachweise 13 und 14). Erst der naechste User-Send
       * baut wieder auf. A voice session that ends this way is over: the mode
       * falls back to text (`voiceMode.ts`), and that next send builds text.
       */
      sessionStats.current.disconnects += 1;
      sessionRef.current?.onDisconnect();
      voiceModeRef.current?.onDisconnected();
    },
    onError: (message) => {
      setError(message);
      sessionRef.current?.onError(message);
    },
    onMessage: ({ message, role }) => {
      /*
       * Die einzige Stelle, an der ein Marker abgestreift wird. Fremder Text
       * betritt das System nur hier. Since order 56a the same gate takes the
       * audio tags of the voice model out of a tutor message (`[happy]`,
       * `[slow]`): what is kept below is what the chat shows, what travels as
       * `chat_history` and what is read aloud — none of them strips again.
       */
      const text = readIncomingMessage(message, role);

      // A tutor message of tags and nothing else says nothing: no empty bubble.
      if (role === "agent" && text.trim() === "") return;

      if (role === "user") {
        /*
         * Not a turn of the learner: when the learner stays silent in a voice
         * session, the platform's turn timeout reports a user transcript that is
         * only "..." (`platform_event: user_turn_timeout`, seen in the browser
         * run of 2026-10-04, report 56). It is no bubble and no activity — were
         * it counted, the silence timer would start over on silence itself.
         */
        if (isSilencePlaceholder(text)) return;
        const grenze = Date.now() - OUTBOX_TTL_MS;
        outbox.current = outbox.current.filter((eintrag) => eintrag.at >= grenze);
        const treffer = outbox.current.findIndex((eintrag) => eintrag.text === text);
        if (treffer >= 0) {
          /*
           * Quittung: die Bubble steht bereits lokal. And the turn was counted
           * when it was sent (`sendText`) — it is not counted a second time
           * here. Since order 56b that matters: a turn puts the learner into
           * waiting for the tutor, and an acknowledgement that arrived after the
           * tutor had begun to reply would start that waiting once more, with
           * nothing left to end it but the bound.
           */
          outbox.current.splice(treffer, 1);
          return;
        }
        // A spoken turn of the learner: the silence of the voice mode is full again, and the learner waits for the tutor.
        voiceModeRef.current?.onUserTurn();
      }

      setTranscript((previous) => [
        ...previous,
        { id: nextId(), role: role === "user" ? "user" : "agent", text, at: Date.now() },
      ]);
    },
  });

  /**
   * Die drei SDK-Funktionen als Refs.
   *
   * `useConversation()` baut sein Rueckgabeobjekt bei **jedem** Render neu — die
   * enthaltenen Funktionen sind zwar stabil, das Objekt ist es nicht. Haengte die
   * Turn-Pipeline daran, entstuende sie bei jedem Render neu, und mit ihr die
   * beiden Dinge, die sie ausmachen: der laufende Verbindungsaufbau und die
   * Warteschlange. Genau dann gaebe es wieder zwei Sitzungen.
   */
  const startSessionRef = useRef(conversation.startSession);
  startSessionRef.current = conversation.startSession;
  const sendUserMessageRef = useRef(conversation.sendUserMessage);
  sendUserMessageRef.current = conversation.sendUserMessage;
  const endSessionRef = useRef(conversation.endSession);
  endSessionRef.current = conversation.endSession;

  /** The host, for `prepare` and the token — the one address `VITE_ORACLE_BASE_URL` sets. */
  const hostClient = useMemo(() => createOracleClient(), []);

  /**
   * The translator for error lines, as a ref: `openConversation` must stay stable
   * across a change of language, or the turn pipeline would be rebuilt under it.
   */
  const tRef = useRef(t);
  tRef.current = t;

  const session = useMemo(
    () =>
      createTutorSession({
        prepare: (subexerciseId) => hostClient.prepareSubexercise(subexerciseId),
        fetchAccess: async (mode) => {
          sessionStats.current.tokenRequests += 1;
          try {
            return await hostClient.fetchTutorAccess(mode);
          } catch (caught) {
            // A host that cannot be reached is a `code: null` error like any
            // other failed request, so that the chat names it the same way.
            if (caught instanceof OracleRequestError) throw caught;
            throw new OracleRequestError("The host could not be reached for a token.", null);
          }
        },
        start: (access, variables) => {
          sessionStats.current.sessionStarts += 1;
          if (import.meta.env.DEV) lastVariables.current = variables;
          // The silence limit is the host's row, read with every access — never a constant here.
          voiceModeRef.current?.setVoiceIdleSeconds(access.voiceIdleSeconds);
          // So is the bound of a waiting for the tutor (order 56b): the host derives it from its rows.
          voiceModeRef.current?.setVoiceReplyWaitSeconds(access.voiceReplyWaitSeconds);
          const tutorLanguage = languageOverrideAllowed.current ? languageRef.current : undefined;
          /*
           * The one place a session is started, in one of two transports (order
           * 56, addendum point 1): **text** over a WebSocket with the signed URL
           * and `textOnly` — the measurement of 2026-10-02 showed text over the
           * WebRTC token to die after 10 s; **voice** over WebRTC with the
           * conversation token, as before. Both carry the same five variables,
           * the bare identifier, and the page's language as `agent.language`.
           * The agent must allow the `text_only` and `language` overrides in
           * its dashboard (Security → Conversation Overrides) — Lino's side.
           * `tests/solution-free.test.ts` holds this call word for word.
           */
          startSessionRef.current(
            access.mode === "voice"
              ? {
                  conversationToken: access.token,
                  connectionType: "webrtc",
                  textOnly: false,
                  overrides: { agent: { language: tutorLanguage } },
                  dynamicVariables: variables,
                }
              : {
                  signedUrl: access.signedUrl,
                  connectionType: "websocket",
                  textOnly: true,
                  overrides: { agent: { language: tutorLanguage } },
                  dynamicVariables: variables,
                },
          );
        },
        end: () => endSessionRef.current(),
        connectTimeoutMs: CONNECT_TIMEOUT_MS,
        disconnectWaitMs: DISCONNECT_WAIT_MS,
      }),
    [hostClient],
  );
  sessionRef.current = session;

  /**
   * Das Client Tool `refresh_canvas_context`. **Wait for response** ist im Dashboard
   * gesetzt (Auftrag 11 §6); der Tutor antwortet erst, wenn diese Funktion
   * aufgeloest hat.
   *
   * Der Handler startet nichts. Er wartet auf die Promise, die beim Senden schon
   * losgelaufen ist — deshalb ist seine Wartezeit nur der Rest, den die Pipeline
   * noch braucht, und im Normalfall null.
   *
   * Der Rueckgabewert ist ein JSON-String, weil das SDK nur `string | number | void`
   * zulaesst — siehe `contract.ts`.
   */
  const runRefreshTool = useCallback(async (parameters?: unknown) => {
    const started = performance.now();
    setToolRunning(true);
    // Known to the change of mode (order 56 §2.7), which waits for it.
    let finish: () => void = () => undefined;
    toolPromise.current = new Promise<void>((resolve) => {
      finish = resolve;
    });

    /*
     * Das Dashboard kann eine Revision mitgeben, muss aber nicht. Passt sie nicht
     * zur vorbereiteten Pipeline, liefert der Cache den sicheren Rueckfall statt
     * einer fremden Revision.
     */
    const angefragt =
      typeof parameters === "object" && parameters !== null && "revision" in parameters
        ? normalizeRevisionId(String((parameters as { revision: unknown }).revision))
        : undefined;

    const ergebnis = await tutorContextCache.awaitPreparedCanvasContext(angefragt);

    // Ausschliesslich fuer den Latenznachweis; sonst 0 und damit wirkungslos.
    // Der Wert wird beim Aufruf gelesen, nicht bei der Registrierung.
    const delayMs = toolDebugKnobs.delayMs;
    if (delayMs > 0) {
      await new Promise((resolve) => setTimeout(resolve, delayMs));
    }

    const payload = JSON.stringify(ergebnis.payload);
    const durationMs = performance.now() - started;
    callIndex.current += 1;

    const record: ToolCall = {
      index: callIndex.current,
      at: Date.now(),
      revision: ergebnis.payload.context_revision,
      status: ergebnis.payload.context_status,
      durationMs: Math.round(durationMs * 10) / 10,
      waitedMs: ergebnis.waitedMs,
      pipelineMs: ergebnis.pipelineMs,
      trigger: ergebnis.hadPending ? "marker" : "unerwartet",
      bytes: new TextEncoder().encode(payload).length,
    };
    setCalls((previous) => [...previous, record]);

    // Dev-Log ohne Inhalte: Start, Revision, Dauer, Wartezeit, Groesse — nicht der
    // Kontext selbst.
    if (import.meta.env.DEV) {
      console.info(
        `[${REFRESH_TOOL_NAME}] #${record.index} · ${record.revision} · ${record.status} · ` +
          `${record.durationMs} ms (davon ${record.waitedMs} ms Warten) · ${record.bytes} B · ${record.trigger}`,
      );
    }

    setToolRunning(false);
    toolPromise.current = null;
    finish();
    return payload;
  }, []);

  useConversationClientTool(REFRESH_TOOL_NAME, runRefreshTool);

  /**
   * The failure the latest open has **already reported** in the chat's own
   * words, by the developer text it was thrown with; `null` when the latest open
   * reported none.
   *
   * A message sent while disconnected opens a session first, and when that open
   * fails the failure comes back twice: `openConversation` puts the sentence of
   * `fehlertext.ts` on the error line, and the pipeline hands `sendText` the
   * text of the same error as a string. Until order 56b `sendText` wrote that
   * string over the sentence — so a learner whose first message met a refusing
   * host read the developer's wording ("The tutor access does not name the
   * limits of the voice mode.", seen in the browser run of 2026-10-05) and not
   * the sentence meant for them. Now the sentence stays when it is about this
   * very failure.
   */
  const openReported = useRef<string | null>(null);

  /**
   * Connect: prepare, token, text session — the one place a conversation is
   * started (order 55 §6; the steps themselves are in `tutorSession.ts`).
   *
   * Aufgeloest wird erst bei `onConnect`. Das ist die Bedingung aus Auftrag 12
   * §4.D („Verbindung abwarten und anschliessend die neue Usernachricht genau
   * einmal senden"): das SDK nimmt `sendUserMessage()` vor der Verbindung nicht
   * an, und ein optimistisches Senden waere entweder verloren oder doppelt.
   *
   * A connection cancelled because the subexercise changed is not an error the
   * learner needs to read; every other failure is, in words of the client
   * (`fehlertext.ts`) and never in the host's.
   */
  const openConversation = useCallback(
    async (variables: Record<string, string>, cancel: OpenCancel, mode: TutorMode) => {
      setError(null);
      openReported.current = null;
      setConnecting(true);
      try {
        try {
          await session.open(variables, cancel, mode);
        } catch (caught) {
          /*
           * The dashboard does not allow the language override (addendum of
           * order 56, point 7): say so, and start once more without it — the
           * session then runs in the agent's default language. Not measured
           * against the platform (the override is allowed on Lino's agent); the
           * word the SDK reports is taken from the error message.
           */
          if (!(caught instanceof Error) || !OVERRIDE_REFUSED.test(caught.message) || !languageOverrideAllowed.current) {
            throw caught;
          }
          languageOverrideAllowed.current = false;
          // A line in the chat, not the error line: the connect that follows clears that line.
          setTranscript((previous) => [
            ...previous,
            { id: nextId(), role: "notice", text: tRef.current("chat.voice.languageNotApplied"), at: Date.now(), state: "final" },
          ]);
          await session.open(variables, cancel, mode);
        }
      } catch (caught) {
        if (!(caught instanceof SessionCancelled)) {
          setError(
            caught instanceof OracleRequestError
              ? tRef.current(tutorFehlerSchluessel(fehlerAus(caught)))
              : caught instanceof Error
                ? caught.message
                : String(caught),
          );
          openReported.current = caught instanceof Error ? caught.message : String(caught);
        }
        throw caught;
      } finally {
        setConnecting(false);
      }
    },
    // `session` is built once; everything else is a ref or a setter — the
    // function must be stable, or the turn pipeline is rebuilt under it.
    [session],
  );

  /**
   * Der Kern des Marker-Protokolls (Auftrag 11 §2 und §4).
   *
   * **Dirty heisst markiert. Ohne Ausnahme.**
   *
   * Hier stand zwischenzeitlich eine Sperre, die eine bereits markierte Revision
   * kein zweites Mal markierte — gedacht gegen doppelte Tool-Aufrufe bei zwei
   * schnellen Sends. Sie hatte einen Zustand ohne Ausweg: ruft der Agent das Tool
   * nicht auf (falsch konfigurierte Condition, verworfener Turn), wird die Sperre
   * nie zurueckgenommen. Die Revision bleibt dieselbe, weil sie nie zugestellt
   * wurde — und ab da ging **nie wieder** ein Marker hinaus. Von Lino im Betrieb
   * gefunden: „es hat jetzt zweimal nicht geklappt."
   *
   * Der Preis des Verzichts ist klein und selbstheilend: zwei Sends innerhalb
   * derselben Vorbereitung tragen beide einen Marker, der zweite Tool-Aufruf
   * findet die Vorbereitung abgeholt und liefert den soeben zugestellten Stand.
   * Ein ueberzaehliger Aufruf gegen einen Zustand ohne Ausweg — das ist keine
   * enge Entscheidung.
   *
   *   sauberer Canvas → nur die Frage. Keine Pipeline, kein Tool, keine Latenz.
   *   dirty Canvas    → Pipeline starten, Frage markiert senden, weitergehen.
   *
   * Aufgerufen wird das **nach** dem Verbindungsaufbau und unmittelbar vor dem
   * Versand — so laeuft die Pipeline waehrend des Netzwerkwegs des Turns und der
   * LLM-Condition, und ein gescheiterter Rollover hinterlaesst keine
   * angefangene Revision.
   */
  const buildWire = useCallback((frage: string): string => {
    if (!tutorContextCache.getState().dirty) return frage;
    return buildMarkedMessage(tutorContextCache.beginContextPreparation(), frage);
  }, []);

  /**
   * Genau **eine** Turn-Pipeline je Sitzung der Komponente.
   *
   * `[]` ist hier kein Versehen: `openConversation` und `buildWire` sind
   * absichtlich stabil, und die Pipeline traegt Zustand, den ein Neuaufbau
   * verlieren wuerde — den laufenden Verbindungsaufbau und die Reihenfolge der
   * noch nicht zugestellten Turns.
   */
  /**
   * Die vier bestehenden Sessionwerte, wie sie gerade gelten.
   *
   * `canvas_markdown` und `context_revision` kommen aus dem zuletzt
   * **zugestellten** Stand des Kontext-Caches — nicht aus dem Canvas. Das ist der
   * Unterschied, auf den es ankommt: die Initialisierung soll den Tutor auf den
   * Stand bringen, den er schon hatte, und nicht heimlich einen frischen holen.
   * Ein sauberer Canvas bleibt dadurch sauber; es wird nichts dirty markiert und
   * kein Tool-Aufruf erzwungen.
   *
   * `subexercise_id` und `subexercise_md` gehoeren dem Sessionstart. Der
   * Canvas-Refresh fasst sie nie an — sie stehen deshalb auch nicht im
   * Tool-Return, sondern nur hier. Beide setzt seit Auftrag 32b die Wahl einer
   * Teilaufgabe ueber `tutorContextCache.setSessionExercise()`; sie hiessen bis
   * dahin `exercise_markdown` und `oracle_session_id` (Redesign §9.2 — es
   * wechseln die Namen, nicht die Grenze).
   *
   * **Ein Loesungsfeld gibt es hier nicht — Invariante S** (Redesign §2). Es
   * stand bis Auftrag 19 an genau dieser Stelle und ist mit Auftrag 23 entfernt,
   * nicht geleert. Der Grund ist eine Plattformgrenze, keine Vorsicht:
   * Conversation-Initiation-Webhooks laufen fuer WebRTC-/SDK-Sitzungen nicht,
   * also kommt jede Session-Start-Dynamic-Variable aus dem Browser. Eine geheime
   * Session-Start-Variable kann es deshalb nicht geben. Die Loesung erreicht den
   * Agenten ausschliesslich server-zu-server ueber das Webhook-Tool
   * `get_solution`, und `subexercise_id` ist genau das, was dieses Tool
   * braucht — opak, ohne ableitbare Bedeutung, ohne das Agent-Secret wertlos.
   */
  const sessionVariables = useCallback((): Record<string, string> => {
    const view = tutorContextCache.getCurrent();
    return {
      canvas_markdown: view.canvas_markdown,
      subexercise_id: view.subexercise_id,
      subexercise_md: view.subexercise_md,
      context_revision: view.context_revision,
    };
  }, []);

  const turnPipeline = useMemo(
    () =>
      createTurnPipeline({
        isConnected: session.isConnected,
        sessionVariables,
        openConversation,
        buildWire,
        deliver: (wire) => sendUserMessageRef.current(wire),
        // Order 55 §7: a new subexercise ends the conversation first.
        closeConversation: session.close,
        sessionKey: () => tutorContextCache.getSession().subexercise_id,
        // Order 56: the mode of the next session, read when it is started.
        sessionMode: () => voiceModeRef.current?.mode() ?? "text",
      }),
    [session, openConversation, buildWire, sessionVariables],
  );

  /**
   * Voice as an option (order 56) — the controller is `voiceMode.ts`; here it
   * gets the pipeline's `reopen`, the chat, and the two things only this hook
   * has: the running tool call and the context cache.
   */
  const voiceMode = useMemo(
    () =>
      createVoiceMode({
        reopen: (history) => turnPipeline.reopen(history),
        history: () => serializeChatHistory(transcriptRef.current),
        settleContext: async () => {
          /*
           * Order 56 §2.7: a change in the middle of a tool call. The call is
           * let finish, and a canvas that has moved is prepared, so that the
           * new session starts with the current state in its five values —
           * the result is handed on with the start, not lost with the session.
           * Bounded: a pipeline that hangs must not block the change.
           */
          const bound = new Promise<void>((resolve) => setTimeout(resolve, SETTLE_CONTEXT_MS));
          const running = toolPromise.current;
          if (running) await Promise.race([running.then(() => undefined, () => undefined), bound]);
          if (tutorContextCache.getState().dirty) {
            tutorContextCache.beginContextPreparation();
            await Promise.race([tutorContextCache.awaitPreparedCanvasContext().then(() => undefined), bound]);
          }
        },
        onSilence: (seconds) => {
          setTranscript((previous) => [
            ...previous,
            {
              id: nextId(),
              role: "notice",
              text: tRef.current("chat.voice.endedSilence", { seconds }),
              at: Date.now(),
              state: "final",
            },
          ]);
        },
        onFailure: (failure, _message, cause) => {
          // Which sentence: `fehlertext.ts`. A host that names no limit of the voice mode is said to be
          // older than the page here too (order 56b) — every other failure keeps its sentence of order 56.
          const refusal = cause instanceof OracleRequestError ? fehlerAus(cause) : null;
          setError(tRef.current(voiceStartFehlerSchluessel(failure === "microphone_denied", refusal)));
        },
      }),
    [turnPipeline],
  );
  voiceModeRef.current = voiceMode;
  useEffect(() => {
    setVoice(voiceMode.getView());
    return voiceMode.subscribe(setVoice);
  }, [voiceMode]);

  // The tutor speaks: the silence timer rests; when the tutor stops, it runs on
  // with what was left (order 56a §2) — a check-in of the tutor is no turn of the learner.
  // The beginning of a speech also ends a waiting of the learner (order 56b §2). The hook
  // only hands the event on; what it means is decided in `voiceMode.ts`.
  useEffect(() => {
    voiceMode.onTutorSpeaking(conversation.isSpeaking);
  }, [voiceMode, conversation.isSpeaking]);

  /**
   * Read-aloud per reply (order 56 §2.6) — `readAloud.ts`, with the host's TTS
   * route and the browser's audio element injected. The route is told the
   * session's language (order 56c): the same value the session start sets as
   * `agent.language`, and none where that start sets none.
   */
  const readAloud = useMemo(
    () =>
      createReadAloud({
        synthesize: (text) => hostClient.synthesizeSpeech(text, languageOverrideAllowed.current ? languageRef.current : undefined),
        createPlayer: browserPlayer,
      }),
    [hostClient],
  );
  const [reading, setReading] = useState<ReadAloudView>(() => readAloud.getView());
  useEffect(() => {
    setReading(readAloud.getView());
    return readAloud.subscribe(setReading);
  }, [readAloud]);
  const speak = useCallback(
    async (messageId: string) => {
      const entry = transcriptRef.current.find((candidate) => candidate.id === messageId);
      // Tutor replies and the client's own greeting; never a user turn or a notice.
      if (!entry || (entry.role !== "agent" && entry.role !== "greeting")) return;
      await readAloud.speak(messageId, entry.text);
    },
    [readAloud],
  );

  /*
   * Every change of the session start fields is shown to the pipeline; it
   * closes only when the subexercise is another one (`sessionChanged()`).
   * Another subexercise also clears the error line: it was about a connection
   * for the one before (seen in the browser run of order 55).
   */
  const lastSubexercise = useRef(tutorContextCache.getSession().subexercise_id);
  useEffect(
    () =>
      tutorContextCache.subscribe(() => {
        const current = tutorContextCache.getSession().subexercise_id;
        if (current !== lastSubexercise.current) {
          lastSubexercise.current = current;
          setError(null);
        }
        void turnPipeline.sessionChanged();
      }),
    [turnPipeline],
  );

  const connect = useCallback(async () => {
    try {
      /*
       * Auch der „Verbinden"-Knopf ist eine Initialisierung: wurde vorher
       * getrennt und steht schon ein Verlauf, geht er genauso mit wie beim lazy
       * Rollover. Sonst haetten zwei Wege in dieselbe Conversation zwei
       * verschiedene Startzustaende.
       */
      await turnPipeline.ensureOpen(serializeChatHistory(transcriptRef.current));
    } catch {
      // Der Fehlertext steht bereits in `error`; die Oberflaeche zeigt ihn.
    }
  }, [turnPipeline]);

  const disconnect = useCallback(async () => {
    // Through the pipeline since order 55: a connection still being built is
    // cancelled as well, and a Connect right after waits until this is done.
    await turnPipeline.close();
  }, [turnPipeline]);

  /**
   * Eine Userfrage abschicken.
   *
   * Die Reihenfolge ist der ganze Punkt (Auftrag 12 §4.D):
   *
   *   1. Verlauf serialisieren — **ohne** diese Frage,
   *   2. Bubble lokal anlegen, damit sie sofort sichtbar ist,
   *   3. bei getrennter Conversation genau eine neue starten und `chat_history`
   *      uebergeben,
   *   4. erst danach die Frage genau einmal senden.
   *
   * Schritt 1 steht vor Schritt 2, weil die neue Frage kein Teil der uebergebenen
   * History sein darf — sie kommt gleich als echter neuer Turn.
   */
  const sendText = useCallback(
    async (text: string) => {
      const frage = text.trim();
      if (!frage) return;

      const history = serializeChatHistory(transcriptRef.current);

      const id = nextId();
      setTranscript((previous) => [
        ...previous,
        { id, role: "user", text: frage, at: Date.now(), state: "final" },
      ]);

      const outboxEntry: OutboxEntry = { text: frage, at: Date.now() };
      outbox.current.push(outboxEntry);
      // A typed turn counts like a spoken one (order 56b §2) — here, once, when it is sent.
      voiceMode.onUserTurn();

      const result = await turnPipeline.send({ question: frage, history });

      turnIndex.current += 1;
      if (result.ok) {
        if (import.meta.env.DEV) lastWire.current = result.wire;
        const revision = readMarkedRevision(result.wire);
        setTurns((previous) => [
          ...previous,
          {
            index: turnIndex.current,
            at: Date.now(),
            marked: revision !== null,
            revision,
            delivered: true,
            reconnected: result.reconnected,
          },
        ]);
        return;
      }

      /*
       * Nicht zugestellt: die Bubble bleibt stehen und wird als gescheitert
       * markiert. Kein stilles Verschlucken, keine Phantomantwort, kein Duplikat —
       * und die Outbox-Quittung wird zurueckgenommen, damit eine spaetere,
       * gleichlautende Frage nicht faelschlich als „schon da" gilt.
       */
      outbox.current = outbox.current.filter((eintrag) => eintrag !== outboxEntry);
      setTranscript((previous) =>
        previous.map((entry) => (entry.id === id ? { ...entry, state: "failed" } : entry)),
      );
      // A failed open has said why in the chat's own words; only what it did not report is written here.
      if (openReported.current !== result.error) setError(result.error);
      setTurns((previous) => [
        ...previous,
        {
          index: turnIndex.current,
          at: Date.now(),
          marked: false,
          revision: null,
          delivered: false,
        },
      ]);
    },
    [turnPipeline, voiceMode],
  );

  const status = connecting && conversation.status === "disconnected" ? "connecting" : conversation.status;

  const lastCall = calls.length > 0 ? calls[calls.length - 1] : null;

  /*
   * Dev-Zugang fuer die Nachweisskripte — dieselbe Bauart wie `window.__api` und
   * `window.__ocr` in der Canvas-App, und wie dort nur unter `import.meta.env.DEV`.
   * Im Produktionsbuild existiert das nicht.
   *
   * `buildTurn` ist genau die Funktion, die der echte Versand aufruft. Damit
   * lassen sich Marker- und Toolzahlen ohne verbundenen Agenten und ohne
   * ElevenLabs-Kosten nachweisen — dieselbe Entscheidung, dieselben Seiteneffekte.
   */
  useEffect(() => {
    if (!import.meta.env.DEV) return;
    (window as unknown as Record<string, unknown>).__m4a = {
      callTool: runRefreshTool,
      sendText,
      buildTurn: buildWire,
      history: () => serializeChatHistory(transcriptRef.current),
      sessions: () => ({ ...sessionStats.current, pipeline: turnPipeline.stats() }),
      voice: () => ({ ...voiceMode.getView(), sdkSpeaking: conversation.isSpeaking, sdkStatus: conversation.status, toolRunning }),
      lastWire: () => lastWire.current,
      lastVariables: () => lastVariables.current,
      cache: tutorContextCache,
      pipelineKnobs,
      calls,
      turns,
      transcript,
      toolDelayMs,
      setToolDelayMs,
      pipelineDelayMs,
      setPipelineDelayMs,
    };
  }, [
    runRefreshTool,
    sendText,
    buildWire,
    turnPipeline,
    voiceMode,
    conversation.isSpeaking,
    conversation.status,
    toolRunning,
    calls,
    turns,
    transcript,
    toolDelayMs,
    setToolDelayMs,
    pipelineDelayMs,
    setPipelineDelayMs,
  ]);

  return useMemo(
    () => ({
      status,
      isSpeaking: conversation.isSpeaking,
      error,
      transcript,
      context,
      dirty,
      calls,
      turns,
      lastCall,
      toolRunning,
      toolDelayMs,
      setToolDelayMs,
      pipelineDelayMs,
      setPipelineDelayMs,
      connect,
      disconnect,
      sendText,
      // Order 56: the mode, its change, and read-aloud.
      mode: voice.mode,
      switching: voice.switching,
      voiceIdleSeconds: voice.voiceIdleSeconds,
      startVoice: voiceMode.startVoice,
      endVoice: voiceMode.endVoice,
      readAloud: {
        activeId: reading.activeId,
        phase: reading.phase,
        failed: reading.failed,
        speak,
        stop: readAloud.stop,
      },
      markCanvasDirty: () => tutorContextCache.markCanvasDirty(),
      setStale: (next: boolean) => tutorContextCache.setStale(next),
    }),
    [
      status,
      conversation.isSpeaking,
      error,
      transcript,
      context,
      dirty,
      calls,
      turns,
      lastCall,
      toolRunning,
      toolDelayMs,
      setToolDelayMs,
      pipelineDelayMs,
      setPipelineDelayMs,
      connect,
      disconnect,
      sendText,
      voice,
      voiceMode,
      reading,
      readAloud,
      speak,
    ],
  );
}
