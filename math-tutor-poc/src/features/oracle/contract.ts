/**
 * Der Vertrag zwischen Client und Tutor Intelligence Host — Auftrag 32b, gebaut
 * gegen die Client-Routen aus Auftrag 28, und seit Auftrag 37 die Aufgabenliste
 * (`app/oracle/router_client.py`, `app/oracle/aufgabe/contracts.py`).
 *
 * Hier steht **ausschliesslich der Client-Realm**. Das ist keine Sparsamkeit,
 * sondern die Umsetzung von Invariante S
 * (`REDESIGN-2026-09-03-TIHS-BACKEND.md` §9): Es gibt zwei Endpunktklassen, und
 * sie werden nie vermischt.
 *
 * ```text
 * Client-Realm  (hier, CORS, Browser)   Agent-Realm  (NICHT hier, Bearer, kein CORS)
 *   POST /api/exercises                   GET  /get-solution/{subexerciseId}
 *   GET  /api/exercises/{exerciseId}      POST /reconsult
 *   GET  /api/exercise-list
 *   GET  /health/ready          (55)
 *   GET  /api/instance          (55)
 *   POST /api/exercises/markdown             (55)
 *   POST /api/subexercises/{id}/prepare      (55)
 *   GET  /api/tutor/token                    (55)   ?mode=text|voice since 56
 *   GET  /api/symbol-catalog                 (49b)
 *   POST /api/tutor/tts                      (56)
 * ```
 *
 * **Order 55 adds five, and none of them reaches the agent realm.** `/health/ready`
 * and `/api/instance` answer "is the host there, and which one" for *Connect to
 * TIHS*; the Markdown entry is the third way to a sheet; `prepare` tells the
 * host that a subexercise is about to be discussed — **its answer is never
 * read** (order 55 §6: it can say nothing, and the client does not ask it to);
 * the token route replaces the local token service, so the ElevenLabs key lives
 * on the host alone. **Order 56 adds the read-aloud route of order 54 and the
 * `mode` of the token route (order 54c):** a text session is opened over a
 * WebSocket with a signed URL, a voice session over WebRTC with a conversation
 * token; the browser says which transport it takes and nothing else. Every path
 * below is held against the host's own constant in
 * `tests/client-flow-contract.test.ts`.
 *
 * Kein Typ, kein Pfad und keine Funktion dieses Moduls fuehrt in den
 * Agent-Realm. Die Antwortkoerper der beiden Client-Routen tragen **kein**
 * Loesungsfeld und nichts daraus Abgeleitetes — kein `solCounter`, kein
 * `hasSolution`, keinen Fortschritt. Der Host verankert das baulich ueber seine
 * Antwortmodelle (`tests/oracle/test_invariante_s_routen.py`); dieses Modul
 * nennt hier nur, was der Vertrag nennt, und nimmt Unbekanntes nicht auf.
 *
 * **Was Auftrag 32b hier ersetzt hat.** Der ganze alte Erfassungsvertrag:
 * `ai-math-tutor-oracle-input@v1` mit `canvasImage` und `scene`, die drei alten
 * Client-Pfade (`/api/oracle/exercise`, `/api/oracle/solution/start`,
 * `/api/oracle/session/{id}/status`), die gesamte Zielpolitik
 * (`activeTarget`, `needs_user_selection`, `candidates`) und `PayloadStatus`.
 * Grundlage: Redesign §4.1, §9 und §11 — der Eingang ist eine **Datei**, das
 * Sitzungsmodell ist fort, und Modul B loest seit Auftrag 29 lazy im
 * Agent-Realm.
 *
 * Bewusst frameworkneutral: kein React, kein Excalidraw, kein ElevenLabs —
 * damit der ganze Ablauf im Node-Testlauf gegen einen lokalen Fake des Vertrags
 * pruefbar ist und dafuer kein laufender Host und kein Providerlauf noetig sind.
 */

// --- Vertragskennung ------------------------------------------------------------

/** Kennung der Aufgabenansicht (`AUFGABE_CONTRACT` des Hosts). */
export const EXERCISE_CONTRACT = "ai-math-tutor-exercise@v1";

// --- Endpunkte ------------------------------------------------------------------

/*
 * Die Adresse des Hosts steht bewusst NICHT hier, sondern in `oracle-client.ts`.
 * Grund: dieses Modul wird auch vom lokalen Fake (`dev-server/`) importiert, und
 * der laeuft unter den Node-Typen ohne `import.meta.env`. Vertraege und
 * Betriebsadresse gehoeren ohnehin nicht in dieselbe Datei.
 */

/** `POST /api/exercises` — Datei rein, die entstandenen Eintraege raus. */
export const UPLOAD_EXERCISE_PATH = "/api/exercises";

/**
 * Der Name der Datei reist als Abfrageparameter, nicht im Koerper.
 *
 * Der Koerper ist die Datei selbst: **roher Inhalt, kein `multipart`, kein
 * base64 in JSON** (Auftrag 28 §3, `router_client.py`). Der Medientyp steht im
 * `content-type` der Anfrage, die Bytes sind der Koerper, der Name steht hier.
 */
export const FILENAME_PARAM = "filename";

/** `GET /api/exercises/{exerciseId}` — Aufgabe samt Teilaufgaben, ohne Loesungen. */
export function exercisePath(exerciseId: string): string {
  return `${UPLOAD_EXERCISE_PATH}/${encodeURIComponent(exerciseId)}`;
}

/**
 * `GET /api/exercise-list` — die vorhandenen Aufgaben, die juengste zuerst (Auftrag 37).
 *
 * Ein eigener Pfad und nicht `GET /api/exercises`: So fuehrt ihn der Host
 * (`EXERCISE_LIST_PATH` in `app/oracle/router_client.py`), und die Begruendung
 * steht dort. `tests/oracle-reentry.test.ts` haelt diesen Pfad gegen die
 * Hostdatei.
 */
export const EXERCISE_LIST_PATH = "/api/exercise-list";

/** Kennung der Aufgabenliste (`AUFGABENLISTE_CONTRACT` des Hosts). */
export const EXERCISE_LIST_CONTRACT = "ai-math-tutor-exercise-list@v1";

/**
 * `GET /health/ready` — is the host up and able to serve? (`app/core/health.py`)
 *
 * The client reads the **status code and nothing else**. The body names the
 * oracle branch, the realms and, when something is missing, German free-text
 * reasons; none of it is the browser's business, and host text is never shown
 * (see `OracleErrorCode`).
 */
export const HOST_READY_PATH = "/health/ready";

/** `GET /api/instance` — the name of this instance (order 43 §5). */
export const INSTANCE_PATH = "/api/instance";

/** `POST /api/exercises/markdown` — a sheet from Markdown, no vision run (order 54 §1). */
export const MARKDOWN_EXERCISE_PATH = "/api/exercises/markdown";

/**
 * `POST /api/subexercises/{subexerciseId}/prepare` — the host's template, verbatim.
 *
 * Kept as the template the host declares (`PREPARE_PATH` in
 * `app/oracle/router_client.py`) so that a test can compare the two strings
 * directly; `preparePath()` fills in the id.
 */
export const PREPARE_PATH_TEMPLATE = "/api/subexercises/{subexerciseId}/prepare";

export function preparePath(subexerciseId: string): string {
  return PREPARE_PATH_TEMPLATE.replace("{subexerciseId}", encodeURIComponent(subexerciseId));
}

/**
 * `GET /api/tutor/token` — the way into a conversation with this instance's agent.
 *
 * Two answers under one route since order 54c, chosen by `?mode=` (the host's
 * `TUTOR_MODE_PARAM`): `voice` (and no parameter) is `{ token, voiceIdleSeconds }`
 * for WebRTC, `text` is `{ signedUrl, voiceIdleSeconds }` for a WebSocket. Both
 * are fetched anew for every connection and never stored; both carry the
 * silence limit of the voice mode, a `config` row of the host (Grundsatz K).
 * Since order 56b both carry a second limit, `voiceReplyWaitSeconds` — see
 * `TutorAccessView`.
 */
export const TUTOR_TOKEN_PATH = "/api/tutor/token";

/** The query parameter that picks the transport — the host's `TUTOR_MODE_PARAM`. */
export const TUTOR_MODE_PARAM = "mode";

/**
 * The two modes of a tutor session (order 56, target picture "Sprache: Variante B").
 *
 * `text` is the default: a WebSocket session with `textOnly`, no microphone, no
 * audio, billed per message. `voice` is a WebRTC session the learner asks for
 * with a button and that ends on End-Call, on silence, or with the conversation.
 */
export type TutorMode = "text" | "voice";

export function tutorTokenPath(mode: TutorMode): string {
  return `${TUTOR_TOKEN_PATH}?${TUTOR_MODE_PARAM}=${mode}`;
}

/**
 * `POST /api/tutor/tts` — one tutor message as audio (order 54 §4, called since
 * order 56), read in the voice the instance's agent has for the session's
 * language (order 56c).
 *
 * The body is `{ text }` and the session's `language`, and nothing else; voice
 * and model are chosen by the host, which never names them to the browser.
 * The text goes to the TTS provider and into nothing else — never into a
 * prompt. The reply is JSON with the audio base64-encoded, because every
 * client-realm answer is a closed model of the host (report 54, E4).
 */
export const TUTOR_TTS_PATH = "/api/tutor/tts";

/**
 * `GET /api/symbol-catalog` — the whole symbol catalog, with a revision (order 49 §5).
 *
 * Master data and two settings of the host: classes, symbols, cards in every
 * language, the base symbols, the stage rule. Nothing about a sheet, a
 * subexercise or a solution. This module names only the path: the answer is
 * read where it is used, in `src/lib/symbols/catalog.ts`, which the modules of
 * this directory do not import — they pass the answer on untyped
 * (`hostConnection.ts`).
 */
export const SYMBOL_CATALOG_PATH = "/api/symbol-catalog";

/** The name of the instance, exactly the two fields of `InstanceView`. */
export type InstanceView = {
  id: string;
  label: string;
};

/**
 * The way into a conversation, exactly the three fields of the host's reply
 * plus the mode that was asked for (orders 54 §3, 54c, 56b).
 *
 * `voice`: `TutorToken` — the conversation token for WebRTC. `text`:
 * `TutorSignedUrl` — the signed WebSocket address, handed on unchanged under the
 * name the SDK takes it (`PrivateWebSocketSessionConfig.signedUrl`). Both are
 * fetched anew for every connection, never stored and never logged: each is an
 * access billed to this instance.
 *
 * Both carry the two limits of the voice mode, each from the host and neither
 * a constant here (Grundsatz K). `voiceIdleSeconds` is the silence limit: so
 * much silence of the learner, while it is the learner's turn, ends voice.
 * `voiceReplyWaitSeconds` (order 56b) is how long at most that limit rests
 * while the learner waits for the tutor to reply — the host derives it from the
 * two rows that bound how long its agent waits for a tool. A reply of the host
 * without either of them is not completed with a number made up here: the
 * client does not connect and says the host is older than the page
 * (`VOICE_LIMITS_MISSING` in `oracle-client.ts`).
 */
export type TutorAccessView =
  | { mode: "voice"; token: string; voiceIdleSeconds: number; voiceReplyWaitSeconds: number }
  | { mode: "text"; signedUrl: string; voiceIdleSeconds: number; voiceReplyWaitSeconds: number };

/** The read-aloud answer, exactly the two fields of `TutorSpeech` (order 54 §4). */
export type TutorSpeechView = {
  /** `audio/mpeg` — the one format the host asks for. */
  mediaType: string;
  /** The MP3, base64-encoded. */
  audio: string;
};

// --- Die Ansicht des Browsers ---------------------------------------------------

/**
 * Eine Teilaufgabe, wie der Browser sie sieht — die adressierbare Einheit des
 * ganzen Systems (Redesign §3).
 *
 * `subexerciseId` und `subexerciseMd` sind zugleich die **zwei
 * Session-Start-Dynamic-Variables** (Redesign §9.2). Die Kennung darf
 * ausdruecklich im Browser liegen: ohne das Agent-Secret aus Auftrag 22 oeffnet
 * sie nichts, sie ist hochentropisch und traegt keine ableitbare Bedeutung. Der
 * Agent braucht sie, damit `get_solution` weiss, welche Teilaufgabe gemeint ist.
 *
 * **`solCounter` steht hier nicht**, obwohl die Spalte existiert: Er sagt, wie
 * oft geloest wurde, und das ist eine Aussage ueber Loesungen.
 */
export type SubexerciseView = {
  subexerciseId: string;
  ordinal: number;
  /** Kurzbeschriftung, z. B. `a)`. Aufgabentext, nie ein Ergebnis. */
  label: string;
  subexerciseMd: string;
  /**
   * Eine blockierende Unklarheit auf dem Blatt, sonst `null`.
   *
   * Eine Aussage ueber die **Aufgabe** — „das ist nicht eindeutig lesbar" —,
   * keine ueber die Loesung. Bei Mathematik ist eine erfundene Loesung
   * schlimmer als keine (Redesign §3.1), und der Lernende soll erfahren, warum
   * eine Teilaufgabe haengt.
   */
  ambiguity: string | null;
  /** Kennungen der Symbolklassen. Unverwertet im Client, aber Teil des Vertrags. */
  symbolClasses?: readonly string[];
};

/** Eine hochgeladene Datei samt ihren Teilaufgaben. Antwort von Upload **und** Nachschlagen. */
export type ExerciseView = {
  contract: string;
  exerciseId: string;
  /** Der Dateiname, den der Client geschickt hat. Er geht nie an ein Modell. */
  sourceFile: string;
  createdAt: string;
  subexercises: readonly SubexerciseView[];
};

/**
 * Eine vorhandene Aufgabe in der Liste — **genug zum Waehlen**, nicht mehr.
 *
 * Vier Felder, und keines davon aendert sich, wenn der Host eine Loesung
 * schreibt: Das ist die Zusicherung der Route (Auftrag 37 §2.1), am Host als
 * Gleichheit zweier Antworten geprueft. Deshalb **keine** `symbolClasses` hier —
 * sie wachsen, wenn geloest wurde —, und kein Zeitstempel ausser dem Anlegen.
 * Der Browser kann an der Liste nicht ablesen, ob etwas geloest ist.
 */
export type ExerciseListEntry = {
  exerciseId: string;
  sourceFile: string;
  createdAt: string;
  subexerciseCount: number;
};

/** Die Antwort von `GET /api/exercise-list`. */
export type ExerciseListView = {
  contract: string;
  exercises: readonly ExerciseListEntry[];
};

// --- Fehler ---------------------------------------------------------------------

/**
 * Die Fehlercodes des Hosts — geschlossene Menge (`app/core/errors.py`).
 *
 * Sie sind der Grund, aus dem der Client den Text des Hosts **nie** anzeigt:
 * `message` ist dort ein deutscher Satz, die Produktsprache ist seit Auftrag 36
 * Englisch, und ein Antwortkoerper ist ohnehin untrusted data. Der Client bildet
 * `code` und `reason` auf eigene, uebersetzte Saetze ab.
 */
export type OracleErrorCode =
  | "validation_failed"
  | "contract_mismatch"
  | "not_found"
  | "method_not_allowed"
  | "payload_too_large"
  | "unsupported_media_type"
  | "malformed_body"
  | "request_timeout"
  | "provider_unavailable"
  | "provider_not_configured"
  | "session_not_found"
  | "service_not_ready"
  | "internal_error";

/*
 * **Warum die Ablehnungsgruende hier NICHT stehen.**
 *
 * `details.reason` traegt eine geschlossene Menge von Kennungen des Hosts
 * (`app/oracle/aufgabe/datei.py`, `DateiAbgewiesenError`) — und sie sind
 * deutsch benannt, weil die Entwicklungssprache des Projekts Deutsch ist. Als
 * Stringliterale in `src/` waeren sie ein Fund von `tests/produktsprache.test.ts`,
 * und zwar zu Recht: Ein deutsches Literal im Quellbaum kann jederzeit auf einem
 * Bildschirm landen. Genau das soll hier unmoeglich sein.
 *
 * Sie leben deshalb an **einer** Stelle, `fehlertext.ts`, als Schluessel der
 * Abbildung auf Anzeigetexte — dort sind sie Bezeichner und kein Text, und von
 * dort kommt auch der Typ. Dieses Modul typisiert `reason` schlicht als
 * `string`: Was der Host schickt, ist eine Zeichenkette, und ob sie bekannt ist,
 * entscheidet die Abbildung.
 */

/** Der Fehlerumschlag des Hosts. Genau ein Feld, und darin genau diese fuenf. */
export type OracleErrorEnvelope = {
  error: {
    code: OracleErrorCode;
    /** Text des Hosts. **Wird nie angezeigt** — siehe `OracleErrorCode`. */
    message: string;
    request_id: string;
    retryable: boolean;
    /** `reason` deutet `fehlertext.ts`; unbekannte Werte sind erlaubt. */
    details?: {
      module?: string;
      reason?: string;
      /** Why a Markdown text is not a sheet — a code and a position each (order 54 §1). */
      findings?: readonly { code?: string; position?: number | null }[];
    } | null;
  };
};
