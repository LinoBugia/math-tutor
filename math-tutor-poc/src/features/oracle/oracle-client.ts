/**
 * Die Client-Realm-Aufrufe — Auftrag 32b gegen den Vertrag aus Auftrag 28, seit
 * Auftrag 37 die Aufgabenliste, seit Auftrag 55 der ganze Fluss vom leeren
 * Canvas bis zum Tutor.
 *
 * **Keiner davon geht in den Agent-Realm, und daran aendert auch Auftrag 55
 * nichts.** `GET /get-solution/{subexerciseId}` und `POST /reconsult` brauchen
 * das Bearer-Secret aus Auftrag 22, haben kein CORS und werden vom Browser
 * nicht gerufen. Dieses Modul kennt sie nicht einmal als Zeichenkette
 * (`scripts/verify-solution-free.mjs` prueft genau das, im Quellbaum und im
 * gebauten `dist`).
 *
 * **The trigger for module B is back — in a form that cannot say anything.**
 * Until order 55 this header read "there is no trigger for module B here any
 * more": order 29 had removed `POST /api/oracle/solution/start` and its status
 * route, because a trigger with a status is a statement about solutions. Order
 * 54 built the trigger again as `POST /api/subexercises/{id}/prepare`, whose
 * answer is one constant in every state, and order 55 calls it on *Connect* —
 * without reading the answer (`prepareSubexercise`). What the old route could
 * say, this one cannot: there is no status to show and no progress to derive.
 * It costs what the agent's first `get_solution` would have cost anyway; it
 * only starts it earlier.
 *
 * Bewusst frameworkneutral und mit eingespeistem `fetch`: dadurch laeuft der
 * vollstaendige Ablauf im Node-Testlauf gegen einen lokalen Fake des Vertrags —
 * ohne laufenden Host, ohne Netz, ohne Providerlauf und damit ohne Kosten.
 */
import {
  EXERCISE_LIST_PATH,
  FILENAME_PARAM,
  HOST_READY_PATH,
  INSTANCE_PATH,
  MARKDOWN_EXERCISE_PATH,
  SYMBOL_CATALOG_PATH,
  TUTOR_TTS_PATH,
  UPLOAD_EXERCISE_PATH,
  exercisePath,
  preparePath,
  tutorTokenPath,
  type ExerciseListView,
  type ExerciseView,
  type InstanceView,
  type OracleErrorCode,
  type OracleErrorEnvelope,
  type TutorAccessView,
  type TutorMode,
  type TutorSpeechView,
} from "./contract";

/**
 * Wo der Host liegt. Ohne gesetzte Variable `http://127.0.0.1:8080` — dort lauscht
 * der Host in seiner Vorgabe (`TIH_PORT`), und dort lauscht auch der lokale Fake
 * aus `dev-server/oracle-fake-service.ts` (`npm run oracle:fake`).
 *
 * **Since order 55 this is the one switch for the host's address**, for every
 * call the client makes — the tutor's token included. The local token service
 * with its own address and its own key file is gone.
 *
 * Bewusst ohne Rueckfall auf eine oeffentliche Adresse: ein Client, der sich
 * seinen Host selbst aussucht, waere keiner. Im Node-Testlauf gibt es
 * `import.meta.env` nicht — dort wird die Adresse ohnehin eingespeist.
 */
export const ORACLE_BASE_URL: string =
  (import.meta.env?.VITE_ORACLE_BASE_URL as string | undefined) ?? "http://127.0.0.1:8080";

/** Genau die Teilmenge von `fetch`, die dieses Modul braucht. */
export type OracleFetch = (url: string, init?: RequestInit) => Promise<Response>;

export type OracleClientOptions = {
  baseUrl?: string;
  fetchImpl?: OracleFetch;
};

/** Die Datei, wie der Client sie hochlaedt. Bytes, Medientyp, Name — mehr nicht. */
export type ExerciseUpload = {
  /** Der Name. Er landet in `exercises.source_file` und geht nie an ein Modell. */
  name: string;
  /** Der `content-type` der Anfrage. Was der Host damit macht, ist seine Sache. */
  mediaType: string;
  /**
   * Der rohe Koerper. Kein `multipart`, kein base64 (Auftrag 28 §3).
   *
   * Der Typ wird aus `fetch` abgeleitet statt hingeschrieben: `BodyInit` ist
   * unter den DOM-Typen global, unter den Node-Typen des Testlaufs nicht — und
   * dieses Modul muss in beiden uebersetzen.
   */
  bytes: NonNullable<RequestInit["body"]>;
};

/**
 * Ein Fehler, aus dem sich eine **uebersetzte** Anzeige bauen laesst.
 *
 * Er traegt bewusst `code` und `reason` statt eines fertigen Satzes: Der Text
 * des Hosts ist deutsch (`app/core/errors.py`), die Produktsprache ist seit
 * Auftrag 36 Englisch, und ein Antwortkoerper ist untrusted data. Was der Nutzer
 * liest, entscheidet die Oberflaeche ueber `i18n.ts` — nicht der Host.
 *
 * `message` bleibt englisch und technisch: es ist ein Entwicklertext fuer den
 * Testlauf, kein Anzeigetext. Die Oberflaeche liest ihn nicht.
 */
export class OracleRequestError extends Error {
  readonly status: number | null;
  readonly code: OracleErrorCode | null;
  /**
   * Der Ablehnungsgrund aus `details.reason`, wenn der Host einen nennt.
   *
   * Bewusst `string` und keine Union: Die Kennungen des Hosts stehen an genau
   * einer Stelle im Client (`fehlertext.ts`), und ein unbekannter Grund ist kein
   * Fehler, sondern ein allgemeiner Satz.
   */
  readonly reason: string | null;

  constructor(
    message: string,
    status: number | null,
    code: OracleErrorCode | null = null,
    reason: string | null = null,
  ) {
    super(message);
    this.name = "OracleRequestError";
    this.status = status;
    this.code = code;
    this.reason = reason;
  }
}

function url(baseUrl: string, path: string): string {
  return `${baseUrl.replace(/\/+$/, "")}${path}`;
}

/**
 * The client's own reason for a refused tutor access (order 56b): the host's
 * reply does not name one of the two limits of the voice mode.
 *
 * > Fehlt das Feld in der Host-Antwort, verbindet der Client nicht mit einer
 * > erfundenen Zahl, sondern meldet den Host als zu alt (wie bei
 * > `voiceIdleSeconds`).
 * >
 * > — order 56b §2, quoted, not translated
 *
 * A host from before the order that brought a limit sends a reply without it —
 * so the sentence for this reason says the host is older than the page
 * (`fehlertext.ts`, Lino's decision of 2026-10-05: one sentence of its own, for
 * both limits). Not a reason of the host: the host never sends it.
 */
export const VOICE_LIMITS_MISSING = "voice_limits_missing";

/**
 * A limit of the voice mode as the host names it: a whole number of seconds, at
 * least one (the host's models have `ge=1`). Read for both limits the way the
 * silence limit has been read since order 55, so that neither is read more
 * loosely than the other.
 */
function wholeSeconds(value: unknown): number | null {
  const seconds = Number(value);
  return Number.isInteger(seconds) && seconds >= 1 ? seconds : null;
}

/**
 * Aus einer Fehlerantwort Code und Grund lesen — und nichts sonst.
 *
 * Faellt das Lesen aus (kein JSON, anderer Aufbau, Proxy dazwischen), bleibt es
 * beim Status. Ein unlesbarer Koerper ist kein Grund, etwas zu erfinden.
 */
async function fehler(response: Response, was: string): Promise<OracleRequestError> {
  let code: OracleErrorCode | null = null;
  let reason: string | null = null;
  try {
    const body = (await response.json()) as OracleErrorEnvelope;
    code = body?.error?.code ?? null;
    reason = body?.error?.details?.reason ?? null;
    /*
     * Order 55: a refused Markdown text says *why* in `findings` — codes of a
     * closed set, each with the position of a subexercise, never the text that
     * came in (`app/oracle/markdown_sheet.py`). The first code is the thing the
     * user can act on, so it takes the place of the general reason. Only a code
     * is taken, and only as a string; `fehlertext.ts` decides what it means.
     */
    const erster = body?.error?.details?.findings?.[0]?.code;
    if (typeof erster === "string" && erster.length > 0) reason = erster;
  } catch {
    // Kein lesbarer Umschlag — der Status traegt die Anzeige.
  }
  return new OracleRequestError(
    `${was} failed (status ${response.status}).`,
    response.status,
    code,
    reason,
  );
}

async function lesen<T>(response: Response, was: string): Promise<T> {
  if (!response.ok) throw await fehler(response, was);
  try {
    return (await response.json()) as T;
  } catch {
    throw new OracleRequestError(`${was} returned no readable response.`, response.status);
  }
}

export function createOracleClient(options: OracleClientOptions = {}) {
  const baseUrl = options.baseUrl ?? ORACLE_BASE_URL;
  const fetchImpl: OracleFetch =
    options.fetchImpl ?? ((input, init) => globalThis.fetch(input, init));

  return {
    /**
     * Modul A. **Der einzige teure Aufruf des Clients** — er zahlt Bildtokens.
     *
     * Er laeuft nur auf ausdrueckliche Nutzeraktion: Es gibt in diesem Pfad
     * keinen Effekt, keinen Abonnenten und keinen Timer, der ihn aufruft
     * (`tests/oracle-upload.test.ts` haelt das fest).
     *
     * Der Host prueft Medientyp, Signatur, Groesse und Seitenzahl **vor** dem
     * Providerlauf; eine abgewiesene Datei kostet nichts. Deshalb prueft der
     * Client hier nichts nach — eine zweite Grenze im Browser waere eine
     * Kopie, die irgendwann von der echten abweicht.
     */
    async uploadExercise(datei: ExerciseUpload, signal?: AbortSignal): Promise<ExerciseView> {
      const pfad = `${UPLOAD_EXERCISE_PATH}?${FILENAME_PARAM}=${encodeURIComponent(datei.name)}`;
      const response = await fetchImpl(url(baseUrl, pfad), {
        method: "POST",
        headers: { "content-type": datei.mediaType },
        body: datei.bytes,
        signal,
      });
      return lesen<ExerciseView>(response, "Uploading the sheet");
    },

    /**
     * Die Ansicht auf ein hochgeladenes Blatt — **ohne Loesungen**.
     *
     * Kostet nichts: kein Providerlauf, nur ein Nachschlagen in der Datenbank.
     * Sie ist der **einzige** Anzeigeweg des Clients (siehe `uploadSession.ts`).
     */
    async fetchExercise(exerciseId: string, signal?: AbortSignal): Promise<ExerciseView> {
      const response = await fetchImpl(url(baseUrl, exercisePath(exerciseId)), {
        method: "GET",
        signal,
      });
      return lesen<ExerciseView>(response, "Fetching the exercise");
    },

    /**
     * Die vorhandenen Aufgaben, die juengste zuerst — **der Weg zurueck hinein** (Auftrag 37).
     *
     * Kostet nichts: eine Abfrage, kein Providerlauf. Wer daraus waehlt, holt
     * die Ansicht danach ueber `fetchExercise` — denselben Aufruf wie nach
     * einem Upload (`uploadSession.ts`). Einen zweiten Anzeigeweg gibt es nicht.
     */
    async listExercises(signal?: AbortSignal): Promise<ExerciseListView> {
      const response = await fetchImpl(url(baseUrl, EXERCISE_LIST_PATH), {
        method: "GET",
        signal,
      });
      return lesen<ExerciseListView>(response, "Listing the sheets");
    },

    /**
     * *Connect to TIHS*, first half: is the host up? (order 55 §2)
     *
     * Resolves when the host answers `2xx` and throws otherwise. **The body is
     * not read**: it names the oracle branch, the realms and German reasons —
     * nothing the browser shows. A `503` of this route carries no error envelope;
     * the host declares `service_not_ready` for it, and that is the code the
     * thrown error gets. Any other status means something answered at this
     * address that is not a ready TIHS: `contract_mismatch`.
     */
    async checkReady(signal?: AbortSignal): Promise<void> {
      const response = await fetchImpl(url(baseUrl, HOST_READY_PATH), { method: "GET", signal });
      if (!response.ok) {
        throw new OracleRequestError(
          `The host is not ready (status ${response.status}).`,
          response.status,
          response.status === 503 ? "service_not_ready" : "contract_mismatch",
        );
      }
    },

    /**
     * *Connect to TIHS*, second half: which instance is this? (order 43 §5)
     *
     * Exactly the two fields of the host's `InstanceView` are taken over.
     */
    async fetchInstance(signal?: AbortSignal): Promise<InstanceView> {
      const response = await fetchImpl(url(baseUrl, INSTANCE_PATH), { method: "GET", signal });
      const roh = await lesen<InstanceView>(response, "Reading the instance name");
      return { id: String(roh?.id ?? ""), label: String(roh?.label ?? "") };
    },

    /**
     * *Connect to TIHS*, third part: the symbol catalog of this host (order 49b §1).
     *
     * The answer is returned **as it came**, untyped. Whether it is a catalog
     * is decided where it is read (`src/lib/symbols/catalog.ts`), and this
     * module does not import that one: a module that sends must not be able to
     * reach the catalog's texts (`tests/symbol-palette.test.ts`). The texts
     * pass through here once, inwards, and are never held.
     *
     * A `503` carries the host's reason — the catalog is missing, a palette
     * row was refused, a stored card is unreadable. The host hands out no
     * shorter catalog instead (report 49 §6), and the client asks for none.
     */
    async fetchSymbolCatalog(signal?: AbortSignal): Promise<unknown> {
      const response = await fetchImpl(url(baseUrl, SYMBOL_CATALOG_PATH), { method: "GET", signal });
      return lesen<unknown>(response, "Loading the symbol catalog");
    },

    /**
     * The third way to a sheet: Markdown, **no vision run** (order 54 §1).
     *
     * The body is the text itself, UTF-8, raw — like the file of an upload, and
     * for the same reason: no multipart frame, no JSON around it. The format
     * (`## <label>` per subexercise) is the host's to check; the client does not
     * keep a second copy of the rules. A name goes along only when there is one
     * (a `.md` file); typed text lets the host use its own default.
     */
    async createMarkdownExercise(
      eingabe: { text: string; filename?: string },
      signal?: AbortSignal,
    ): Promise<ExerciseView> {
      const name = eingabe.filename?.trim();
      const pfad = name
        ? `${MARKDOWN_EXERCISE_PATH}?${FILENAME_PARAM}=${encodeURIComponent(name)}`
        : MARKDOWN_EXERCISE_PATH;
      const response = await fetchImpl(url(baseUrl, pfad), {
        method: "POST",
        headers: { "content-type": "text/markdown; charset=utf-8" },
        body: eingabe.text,
        signal,
      });
      return lesen<ExerciseView>(response, "Creating the sheet from Markdown");
    },

    /**
     * "This subexercise is about to be discussed" (order 54 §2, order 55 §6).
     *
     * **Nothing of the host's reply is read** — not the body, not the status.
     * The host sends the same bytes in every state, and the client does not ask
     * it anything: whether a run started, runs or is done is none of the
     * browser's business (invariant S, point 9 of the nine limits). A failure is
     * not the caller's problem either; the conversation token that follows
     * reports a host that is not there. So this resolves in every case.
     */
    async prepareSubexercise(subexerciseId: string, signal?: AbortSignal): Promise<void> {
      try {
        await fetchImpl(url(baseUrl, preparePath(subexerciseId)), { method: "POST", signal });
      } catch {
        // Not read, not reported — see above.
      }
    },

    /**
     * The way into a conversation with this instance's agent, for the mode the
     * caller takes (orders 54 §3, 54c; read by order 56).
     *
     * `voice`: `GET /api/tutor/token?mode=voice` → the WebRTC conversation token.
     * `text`: `GET /api/tutor/token?mode=text` → the signed WebSocket address. The
     * mode is the only thing the browser says; which agent it reaches is the
     * host's row. Fetched anew for every connection, never stored, never logged
     * (both are an access billed to this instance). The shape is checked per
     * mode: a token where an address was asked for is refused here, and the value
     * does not travel on.
     *
     * **The two limits of the voice mode are the host's, or there is no access**
     * (order 56b). Each must be a whole number of seconds, at least one. A reply
     * that does not name one of them is refused with `VOICE_LIMITS_MISSING`; one
     * that names something else in its place is refused as a reply of unknown
     * shape. In neither case is a number put in its place.
     */
    async fetchTutorAccess(mode: TutorMode, signal?: AbortSignal): Promise<TutorAccessView> {
      const response = await fetchImpl(url(baseUrl, tutorTokenPath(mode)), { method: "GET", signal });
      const roh = await lesen<{
        token?: unknown;
        signedUrl?: unknown;
        voiceIdleSeconds?: unknown;
        voiceReplyWaitSeconds?: unknown;
      }>(response, "Fetching the tutor access");
      const named = [roh?.voiceIdleSeconds, roh?.voiceReplyWaitSeconds];
      if (named.some((limit) => limit === undefined || limit === null)) {
        throw new OracleRequestError(
          "The tutor access does not name the limits of the voice mode.",
          response.status,
          "contract_mismatch",
          VOICE_LIMITS_MISSING,
        );
      }
      const [idle, replyWait] = named.map(wholeSeconds);
      if (idle === null || replyWait === null) {
        throw new OracleRequestError("The tutor access has an unknown shape.", response.status, "contract_mismatch");
      }
      const limits = { voiceIdleSeconds: idle, voiceReplyWaitSeconds: replyWait };
      if (mode === "text") {
        if (typeof roh?.signedUrl !== "string" || !roh.signedUrl.startsWith("wss://")) {
          throw new OracleRequestError("The tutor access has an unknown shape.", response.status, "contract_mismatch");
        }
        return { mode, signedUrl: roh.signedUrl, ...limits };
      }
      if (typeof roh?.token !== "string" || roh.token.length === 0) {
        throw new OracleRequestError("The tutor access has an unknown shape.", response.status, "contract_mismatch");
      }
      return { mode, token: roh.token, ...limits };
    },

    /**
     * Read-aloud: one tutor message as audio (order 54 §4, called since order 56).
     *
     * `POST /api/tutor/tts` with `{ text }` and, since order 56c, the session's
     * `language` — nothing else. Voice and model are the host's to choose: it
     * takes the ones its agent has for that language. `language` is what the
     * session start set as `agent.language`; where it set none, none is sent
     * (an `undefined` member is left out of the JSON) and the host reads in the
     * agent's base language. The text is what the tutor said, as the chat shows
     * it; it goes to the TTS provider and into nothing else. The reply is the
     * MP3 as base64 in JSON; decoding and playing happen where there is an audio
     * element (`src/features/tutor-agent/readAloud.ts`), not here. Every call
     * costs ElevenLabs characters, so it runs only on the learner's click.
     */
    async synthesizeSpeech(text: string, language?: string, signal?: AbortSignal): Promise<TutorSpeechView> {
      const response = await fetchImpl(url(baseUrl, TUTOR_TTS_PATH), {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ text, language }),
        signal,
      });
      const roh = await lesen<TutorSpeechView>(response, "Reading the message aloud");
      if (typeof roh?.audio !== "string" || roh.audio.length === 0 || typeof roh?.mediaType !== "string") {
        throw new OracleRequestError("The speech reply has an unknown shape.", response.status, "contract_mismatch");
      }
      return { mediaType: roh.mediaType, audio: roh.audio };
    },

    /**
     * Does *anything* respond at the host's address? (order 56, addendum of
     * 2026-10-04)
     *
     * Asked only after `checkReady()` failed without a status: in a browser a
     * host that is not running and a host that responds but whose reply the
     * browser blocks (CORS, the page opened under another address than
     * `TIH_CORS_ALLOW_ORIGINS` allows) look the same — a `TypeError` with no
     * response. An opaque request (`mode: "no-cors"`) tells the two apart: it
     * resolves when something responded, whatever the headers, and rejects when
     * nothing did. The response itself is opaque and nothing of it is read.
     * `true` therefore means "the host is there, the browser blocks" — the
     * message then names the allowed address instead of "is it running?".
     */
    async probeHostResponds(signal?: AbortSignal): Promise<boolean> {
      try {
        await fetchImpl(url(baseUrl, HOST_READY_PATH), { method: "GET", mode: "no-cors", signal });
        return true;
      } catch {
        return false;
      }
    },
  };
}

export type OracleClient = ReturnType<typeof createOracleClient>;
