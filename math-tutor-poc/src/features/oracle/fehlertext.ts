/**
 * Aus einem Fehler wird ein Satz — Auftrag 32b, Kriterium 2.
 *
 * **Eine abgewiesene Datei ist der haeufigste Fall, den ein Nutzer erlebt.**
 * Falscher Typ, Foto zu gross, geschuetztes PDF, ein Screenshot mit falscher
 * Endung — das passiert oefter als jeder Erfolg. Deshalb ist die Abbildung von
 * Ablehnung auf Anzeigetext eine eigene, reine Funktion und keine Kette von
 * Bedingungen in der Komponente: Sie ist ohne Browser pruefbar, und sie ist
 * **vollstaendig** — jeder Grund, den das Dateitor des Hosts kennt, hat hier
 * einen Satz.
 *
 * ## Warum der Client den Text des Hosts nicht anzeigt
 *
 * Der Host schickt zu jedem Fehler eine `message` mit. Sie ist **deutsch**
 * (`app/core/errors.py`), die Produktsprache ist seit Auftrag 36 Englisch, und
 * ein Antwortkoerper ist ohnehin untrusted data. Angezeigt wird deshalb nie der
 * Text des Hosts, sondern immer ein eigener aus `i18n.ts`, ausgewaehlt ueber
 * `code` und `details.reason` — beides geschlossene Mengen.
 *
 * ## Was der Client dabei NICHT weiss
 *
 * Keine Byteschranke, keine Seitenzahl, keine Liste zugelassener Medientypen.
 * Die Grenzen stehen im Host und werden dort **vor** dem kostenpflichtigen Lauf
 * durchgesetzt (Redesign §4, `app/oracle/aufgabe/datei.py`). Der Client bildet
 * nur den Grund ab. Deshalb nennen die Saetze auch keine Zahlen: eine Zahl im
 * Client waere eine zweite Wahrheit, die beim ersten Konfigurationswechsel
 * falsch wird — und die Grenzen sind nach Grundsatz K Konfiguration.
 */
import type { StringKey } from "../../lib/i18n";
import type { OracleUploadError } from "./uploadSession";

/**
 * Die Gruende des Dateitors (`DateiAbgewiesenError`) — jeder mit seinem Satz.
 *
 * Sie kommen alle mit `validation_failed` und HTTP 422; unterschieden werden sie
 * ueber `details.reason`. Der Grund ist der bessere Schluessel: er sagt, was der
 * Nutzer **anders machen kann**, und genau das soll dastehen.
 */
const GRUND_TEXTE = {
  datei_leer: "oracle.rejected.empty",
  medientyp_nicht_zugelassen: "oracle.rejected.type",
  datei_zu_gross: "oracle.rejected.size",
  inhalt_passt_nicht_zum_medientyp: "oracle.rejected.mismatch",
  pdf_verschluesselt: "oracle.rejected.pdfProtected",
  pdf_seitenzahl_unbestimmbar: "oracle.rejected.pdfPages",
  pdf_zu_viele_seiten: "oracle.rejected.pdfTooManyPages",
} as const satisfies Record<string, StringKey>;

/**
 * Der Typ eines Ablehnungsgrunds — **abgeleitet, nicht hingeschrieben**.
 *
 * Damit gibt es die Kennungen genau einmal im Quellbaum. Sie stehen hier als
 * Bezeichner und nicht als Stringliterale: Ein deutsches Literal in `src/`
 * waere ein Fund von `tests/produktsprache.test.ts`, und die Kennungen sind
 * Protokoll des Hosts, kein Anzeigetext.
 */
export type FileRejectionReason = keyof typeof GRUND_TEXTE;

/**
 * Die Fehlercodes des Hosts, soweit sie den Nutzer betreffen.
 *
 * Was hier fehlt, faellt bewusst auf `oracle.error.generic`: `contract_mismatch`,
 * `method_not_allowed`, `malformed_body` und `internal_error` sind Fehler
 * **zwischen den Diensten**. Ein Nutzer kann daran nichts aendern, und ein
 * eigener Satz je Code taeuschte eine Handlungsmoeglichkeit vor.
 */
const CODE_TEXTE: Readonly<Record<string, StringKey>> = {
  payload_too_large: "oracle.error.tooLarge",
  unsupported_media_type: "oracle.rejected.type",
  not_found: "oracle.error.notFound",
  validation_failed: "oracle.error.rejected",
  request_timeout: "oracle.error.unavailable",
  provider_unavailable: "oracle.error.unavailable",
  provider_not_configured: "oracle.error.unavailable",
  service_not_ready: "oracle.error.unavailable",
};

/**
 * The refusals of the Markdown entry — order 54 §1, read by order 55.
 *
 * Two kinds, one map: the three that come before the text is read
 * (`markdown_too_large`, `markdown_not_utf8`, `markdown_empty`) and the codes
 * of the format findings. For a refused format the client takes the **first
 * finding's code** as the reason (`oracle-client.ts`), because that is what the
 * user can change; `markdown_refused` itself stays mapped for a refusal that
 * names no finding. `markdown_empty` is both a reason and a finding in the host,
 * with one meaning, so it has one sentence.
 *
 * Held against `app/oracle/markdown_sheet.py` in
 * `tests/client-flow-contract.test.ts`: a new code there turns that file red.
 * The sentences name no number — the limits are rows of the host (Grundsatz K).
 */
const MARKDOWN_TEXTE = {
  markdown_too_large: "oracle.markdown.tooLarge",
  markdown_not_utf8: "oracle.markdown.notUtf8",
  markdown_empty: "oracle.markdown.empty",
  markdown_refused: "oracle.markdown.refused",
  text_before_first_subexercise: "oracle.markdown.textBefore",
  empty_subexercise: "oracle.markdown.emptyPart",
  label_missing: "oracle.markdown.labelMissing",
  label_out_of_range: "oracle.markdown.labelRange",
  label_repeated: "oracle.markdown.labelRepeated",
  subexercise_too_long: "oracle.markdown.partTooLong",
  too_many_subexercises: "oracle.markdown.tooManyParts",
} as const satisfies Record<string, StringKey>;

/**
 * Why the host cannot hand out a conversation token — order 54 §3.
 *
 * `not_configured` names what is missing on the host (only by name, and the
 * client does not repeat the names: they are the operator's, not the learner's);
 * `credentials_rejected` means ElevenLabs refused the host's key; the four
 * `upstream_*` mean ElevenLabs did not answer usefully. Held against
 * `app/oracle/tutor_voice.py` in `tests/client-flow-contract.test.ts`.
 */
const TUTOR_TEXTE = {
  not_configured: "oracle.tutor.notConfigured",
  credentials_rejected: "oracle.tutor.keyRejected",
  upstream_error: "oracle.tutor.unreachable",
  upstream_timeout: "oracle.tutor.unreachable",
  upstream_unreachable: "oracle.tutor.unreachable",
  upstream_malformed: "oracle.tutor.unreachable",
} as const satisfies Record<string, StringKey>;

/**
 * The client's own reason at the tutor's *Connect* (order 56b): the host's
 * reply to the token route does not name one of the two limits of the voice
 * mode (`VOICE_LIMITS_MISSING`, `oracle-client.ts`). The client then does not
 * connect — it has no number of its own to put there — and says what the person
 * at the screen can do about it: the host is older than the page. Not in
 * `TUTOR_TEXTE`, which is held against the reasons the **host** names.
 */
const TUTOR_CLIENT_TEXTE = {
  voice_limits_missing: "oracle.tutor.hostOutdated",
} as const satisfies Record<string, StringKey>;

/**
 * The client's own reason for *Connect to TIHS* (order 56, addendum of 2026-10-04):
 * the host responds, the browser blocks the reply (CORS, wrong page address).
 * The sentence names the allowed address and the host's setting, because that
 * is what the person at the screen can change.
 */
const HOST_TEXTE = {
  blocked_by_browser: "oracle.host.blocked",
} as const satisfies Record<string, StringKey>;

/**
 * Why *Connect to TIHS* got no symbol catalog — order 49 §5, read by order 49b.
 *
 * Three reasons are the host's, for its `503` (`app/oracle/symbol_catalog_view.py`):
 * no catalog was imported, a row of the palette was refused, a stored card is
 * unreadable. The fourth is the client's own: something answered, but not a
 * catalog it can compute with (`hostConnection.ts`). A learner can do nothing
 * about any of them, and all four mean the same for the page — so they share
 * one sentence, which names the catalog and not the cause. The three of the
 * host are held against its source in `tests/client-flow-contract.test.ts`.
 */
const CATALOG_TEXTE = {
  symbol_catalog_missing: "oracle.host.catalog",
  symbol_palette_row_refused: "oracle.host.catalog",
  symbol_catalog_unreadable: "oracle.host.catalog",
  symbol_catalog_unusable: "oracle.host.catalog",
} as const satisfies Record<string, StringKey>;

/**
 * Der Anzeigeschluessel zu einem Fehler.
 *
 * Reihenfolge mit Absicht: erst der **Grund**, dann der Code. Derselbe Code
 * `validation_failed` traegt sieben verschiedene Ablehnungen; der Grund ist
 * feiner und sagt mehr. Ist beides unbekannt oder kam die Anfrage gar nicht erst
 * an (Netz, CORS, Abbruch), steht der allgemeine Satz da — ehrlich unbestimmt
 * statt falsch bestimmt.
 *
 * Since order 55 the reasons of the Markdown entry are known here too; they
 * reach this function through the same state as a refused upload.
 */
export function fehlerSchluessel(fehler: OracleUploadError | null): StringKey {
  if (fehler === null) return "oracle.error.generic";
  const grund = fehler.reason as FileRejectionReason | null;
  if (grund !== null && grund in GRUND_TEXTE) return GRUND_TEXTE[grund];
  const markdownGrund = fehler.reason as keyof typeof MARKDOWN_TEXTE | null;
  if (markdownGrund !== null && markdownGrund in MARKDOWN_TEXTE) return MARKDOWN_TEXTE[markdownGrund];
  if (fehler.code !== null && fehler.code in CODE_TEXTE) {
    return CODE_TEXTE[fehler.code];
  }
  if (fehler.code === null) return "oracle.error.network";
  return "oracle.error.generic";
}

/**
 * *Connect to TIHS* — why the host could not be reached (order 55 §2).
 *
 * `checkReady()` gives a `503` of `/health/ready` the host's own code for that
 * state, `service_not_ready`, and anything else that answers but is no TIHS
 * `contract_mismatch`. No code at all means nothing answered.
 */
export function hostFehlerSchluessel(fehler: OracleUploadError | null): StringKey {
  if (fehler === null) return "oracle.host.failed";
  // The reason first: a refused catalog comes with the same code as a host that is not ready.
  const katalogGrund = fehler.reason as keyof typeof CATALOG_TEXTE | null;
  if (katalogGrund !== null && katalogGrund in CATALOG_TEXTE) return CATALOG_TEXTE[katalogGrund];
  const hostGrund = fehler.reason as keyof typeof HOST_TEXTE | null;
  if (hostGrund !== null && hostGrund in HOST_TEXTE) return HOST_TEXTE[hostGrund];
  if (fehler.code === null) return "oracle.host.unreachable";
  if (fehler.code === "service_not_ready") return "oracle.host.notReady";
  if (fehler.code === "contract_mismatch" || fehler.code === "not_found") return "oracle.host.notTihs";
  return "oracle.host.failed";
}

/** The tutor's *Connect* — why no conversation token came (order 55 §6). */
export function tutorFehlerSchluessel(fehler: OracleUploadError | null): StringKey {
  if (fehler === null) return "oracle.tutor.failed";
  const grund = fehler.reason as keyof typeof TUTOR_TEXTE | null;
  if (grund !== null && grund in TUTOR_TEXTE) return TUTOR_TEXTE[grund];
  const eigenerGrund = fehler.reason as keyof typeof TUTOR_CLIENT_TEXTE | null;
  if (eigenerGrund !== null && eigenerGrund in TUTOR_CLIENT_TEXTE) return TUTOR_CLIENT_TEXTE[eigenerGrund];
  if (fehler.code === null) return "oracle.host.unreachable";
  if (fehler.code === "provider_not_configured") return "oracle.tutor.notConfigured";
  if (fehler.code === "provider_unavailable") return "oracle.error.unavailable";
  return "oracle.tutor.failed";
}

/**
 * *Speak* — why no voice session came (order 56 §2, order 56b §2).
 *
 * A refused microphone and a voice connection that did not come have had their
 * sentence since order 56. Order 56b adds one case in front of them: the host
 * did not name a limit of the voice mode. That is the client's own reason
 * (`TUTOR_CLIENT_TEXTE`), and its sentence — the host is older than the page —
 * is the one that tells the person at the screen what to do; the general
 * "voice did not work" would hide it, and *Speak* is the very button the limit
 * is for.
 *
 * **Only that reason.** Every other refusal of the host on the way into voice
 * keeps the general sentence it has had since order 56 — changing that is not
 * this order's.
 */
export function voiceStartFehlerSchluessel(mikrofonVerweigert: boolean, fehler: OracleUploadError | null): StringKey {
  const eigenerGrund = (fehler?.reason ?? null) as keyof typeof TUTOR_CLIENT_TEXTE | null;
  if (eigenerGrund !== null && eigenerGrund in TUTOR_CLIENT_TEXTE) return TUTOR_CLIENT_TEXTE[eigenerGrund];
  return mikrofonVerweigert ? "chat.voice.micDenied" : "chat.voice.failed";
}

/** Alle Gruende, die diese Abbildung kennt — fuer den Vollstaendigkeitsnachweis. */
export const BEKANNTE_GRUENDE: readonly string[] = Object.keys(GRUND_TEXTE);

/** The Markdown entry's reasons and finding codes this mapping knows. */
export const MARKDOWN_GRUENDE: readonly string[] = Object.keys(MARKDOWN_TEXTE);

/** The catalog route's reasons this mapping knows — the host's three and the client's own. */
export const CATALOG_GRUENDE: readonly string[] = Object.keys(CATALOG_TEXTE);

/** The token route's reasons this mapping knows. */
export const TUTOR_GRUENDE: readonly string[] = Object.keys(TUTOR_TEXTE);

/** The client's own reasons for a tutor access it does not take. */
export const TUTOR_CLIENT_GRUENDE: readonly string[] = Object.keys(TUTOR_CLIENT_TEXTE);

/** The client's own reasons for a failed *Connect to TIHS*. */
export const HOST_GRUENDE: readonly string[] = Object.keys(HOST_TEXTE);
