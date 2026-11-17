/**
 * Lokaler Fake des Oracle-Client-Realms — Auftrag 32b, gegen die zwei Routen aus
 * Auftrag 28, und seit Auftrag 37 die Aufgabenliste (`app/oracle/router_client.py`).
 *
 * Er liest NICHTS und loest NICHTS. Er beweist die Wege: den rohen Dateikoerper,
 * die Ablehnung **vor** dem Lauf, die Vertragskennung
 * `ai-math-tutor-exercise@v1`, die Ansicht mit Teilaufgaben und die Gleichheit
 * beider Routen.
 *
 * **Der Agent-Realm fehlt hier vollstaendig.** Es gibt kein
 * `GET /get-solution/{subexerciseId}` und kein `POST /reconsult` — nicht als
 * Route, nicht als Zeichenkette. Auch der Fake soll dem Browser nie eine Loesung
 * anbieten koennen; genau das ist Invariante S.
 *
 * **Er faelscht auch die Ablehnungen**, und das ist sein wichtigster Dienst: Eine
 * abgewiesene Datei ist der haeufigste Fall, den ein Nutzer erlebt, und ohne
 * echten Host laesst er sich sonst nirgends ansehen. Die Gruende sind
 * **woertlich** die des Hosts (`app/oracle/aufgabe/datei.py`) — ein Fake mit
 * eigenen Gruenden prueft die Abbildung im Client nicht, sondern sich selbst.
 *
 * Keine Abhaengigkeiten: nur `node:http` und `node:crypto`. Die Vertragstypen
 * kommen aus dem Client-Quellbaum — nicht kopiert, sondern importiert.
 *
 * **Since order 55 it fakes the client flow too**: `GET /health/ready` and
 * `GET /api/instance` for *Connect to TIHS*, the Markdown entry, `prepare`
 * (the constant 202) and the token route — which it **refuses**
 * (`provider_not_configured`): this fake has no ElevenLabs, and a made-up token
 * would only fail one step later, at ElevenLabs. Its Markdown reading is the
 * host's format in its simplest form (`## <label>`, nothing before the first);
 * the host's full rules stay the host's.
 *
 * **Since order 49b it answers the catalog route**, because *Connect to TIHS*
 * loads the symbol catalog and fails without it. The fake has no database; it
 * builds the answer from the delivery in `../symbol-taxonomie/`, the files the
 * host imports (`symbol-catalog-answer.ts`). Nothing of the catalog stands in
 * this tree. The two settings of the palette, rows in the host, are options
 * here.
 *
 * Start:  npm run oracle:fake
 * Optionen (Entwicklung):
 *   ORACLE_FAKE_PORT=8080          Port
 *   ORACLE_FAKE_MAX_BYTES=…        ab welcher Groesse abgewiesen wird
 *   ORACLE_FAKE_SIMULATE=error     der Upload antwortet mit HTTP 503
 *   ORACLE_FAKE_SIMULATE=ambiguity die zweite Teilaufgabe traegt eine Unklarheit
 *   ORACLE_FAKE_SIMULATE=no-catalog the catalog route answers 503, as a host without a catalog
 *   ORACLE_FAKE_STAGE_RULE=exact    the stage rule of the catalog (default: cumulative)
 *   ORACLE_FAKE_BASE_SYMBOLS=a,b    the base symbols of the catalog (default: the host's eight)
 */
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import { randomUUID } from "node:crypto";
import {
  EXERCISE_CONTRACT,
  EXERCISE_LIST_CONTRACT,
  EXERCISE_LIST_PATH,
  HOST_READY_PATH,
  INSTANCE_PATH,
  MARKDOWN_EXERCISE_PATH,
  PREPARE_PATH_TEMPLATE,
  SYMBOL_CATALOG_PATH,
  TUTOR_TOKEN_PATH,
  TUTOR_TTS_PATH,
  UPLOAD_EXERCISE_PATH,
  type ExerciseListView,
  type ExerciseView,
  type OracleErrorCode,
  type OracleErrorEnvelope,
  type SubexerciseView,
} from "../src/features/oracle/contract.ts";
import { buildCatalogAnswer, readDelivery } from "./symbol-catalog-answer.ts";

const PORT = Number(process.env.ORACLE_FAKE_PORT ?? 8080);
const SIMULATE = process.env.ORACLE_FAKE_SIMULATE ?? "";
const MAX_BYTES = Number(process.env.ORACLE_FAKE_MAX_BYTES ?? 8 * 1024 * 1024);

/**
 * Medientypen und Signaturen — dieselbe Menge wie im Host.
 *
 * Sie steht hier, weil der Fake genau das nachstellen soll, was der Client
 * erlebt: eine Ablehnung, die den Grund maschinenlesbar mitschickt. Der **Client**
 * kennt diese Liste weiterhin nicht.
 */
const SIGNATUREN: Record<string, readonly number[][]> = {
  "application/pdf": [[0x25, 0x50, 0x44, 0x46, 0x2d]],
  "image/png": [[0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]],
  "image/jpeg": [[0xff, 0xd8, 0xff]],
  "image/webp": [[0x52, 0x49, 0x46, 0x46]],
};

const aufgaben = new Map<string, ExerciseView>();

/**
 * The catalog this fake hands out — built once at start, like a host that
 * reads its database per request and finds nothing changed.
 */
const catalogAnswer = buildCatalogAnswer(readDelivery(), {
  stageRule: process.env.ORACLE_FAKE_STAGE_RULE,
  baseSymbols: process.env.ORACLE_FAKE_BASE_SYMBOLS?.split(",")
    .map((id) => id.trim())
    .filter((id) => id.length > 0),
});

function kopf(): Record<string, string> {
  return {
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store",
    "x-request-id": randomUUID(),
    // Client-Realm: CORS ist hier ausdruecklich erwuenscht. Der Agent-Realm
    // haette es nie — er existiert in diesem Fake gar nicht.
    "access-control-allow-origin": "*",
    "access-control-allow-headers": "content-type",
    "access-control-allow-methods": "GET,POST,OPTIONS",
  };
}

function json(res: ServerResponse, status: number, body: unknown): void {
  res.writeHead(status, kopf());
  res.end(JSON.stringify(body));
}

/** Der Fehlerumschlag des Hosts, Feld fuer Feld. */
function fehler(
  res: ServerResponse,
  status: number,
  code: OracleErrorCode,
  reason: string | null,
  extra: Record<string, unknown> = {},
): void {
  const koerper: OracleErrorEnvelope = {
    error: {
      code,
      // Der Host antwortet deutsch. Der Client zeigt diesen Text nie an — er
      // bildet `code` und `reason` selbst ab. Genau das soll pruefbar sein.
      message: "Die Anfrage ist ungueltig.",
      request_id: randomUUID(),
      retryable: code === "provider_unavailable" || code === "service_not_ready",
      details: reason === null ? null : { module: "oracle", reason, ...extra },
    },
  };
  json(res, status, koerper);
}

async function bytesLesen(req: IncomingMessage): Promise<Buffer> {
  const teile: Buffer[] = [];
  let groesse = 0;
  for await (const stueck of req) {
    groesse += (stueck as Buffer).length;
    if (groesse > MAX_BYTES * 4) throw new Error("body_too_large");
    teile.push(stueck as Buffer);
  }
  return Buffer.concat(teile);
}

/**
 * Das Dateitor — dieselbe Reihenfolge wie im Host: leer, Typ, Groesse, Signatur.
 *
 * `null` heisst angenommen. Alles davor kostet nichts; ein Lauf faende erst
 * dahinter statt.
 */
function abweisung(mediaType: string, inhalt: Buffer): string | null {
  if (inhalt.length === 0) return "datei_leer";
  if (!(mediaType in SIGNATUREN)) return "medientyp_nicht_zugelassen";
  if (inhalt.length > MAX_BYTES) return "datei_zu_gross";
  const passt = SIGNATUREN[mediaType].some((signatur) =>
    signatur.every((byte, index) => inhalt[index] === byte),
  );
  if (!passt) return "inhalt_passt_nicht_zum_medientyp";
  return null;
}

/**
 * Die Teilaufgaben werden **deterministisch** aus Name und Groesse gebildet,
 * nicht erfunden: Damit ist im Client sichtbar, dass wirklich seine Datei
 * angekommen ist — und zwei verschiedene Dateien ergeben zwei verschiedene
 * Blaetter.
 */
function teilaufgabenAus(name: string, groesse: number): SubexerciseView[] {
  const anzahl = (groesse % 3) + 2;
  return Array.from({ length: anzahl }, (_, index): SubexerciseView => ({
    subexerciseId: `sub_${randomUUID().replace(/-/g, "")}`,
    ordinal: index + 1,
    label: `${String.fromCharCode(97 + index)})`,
    subexerciseMd: `Part ${index + 1} of "${name}" (fake, not read): solve $${index + 2}x + 6 = 14$ for $x$.`,
    ambiguity:
      SIMULATE === "ambiguity" && index === 1
        ? "The second line is not clearly readable on the sheet."
        : null,
    // Real catalog ids — the host validates classes against the catalog, and a
    // fake that sends an unknown id would never show a recommendation in the
    // client (assignment 40). Two topics and one stage of the vocabulary of
    // order 49: what module A would name for a quadratic equation.
    symbolClasses: ["gleichungen-und-ungleichungen", "potenzen-und-wurzeln", "stufe-mittelstufe"],
  }));
}

const server = createServer((req, res) => {
  const adresse = new URL(req.url ?? "/", `http://127.0.0.1:${PORT}`);
  const pfad = adresse.pathname;

  if (req.method === "OPTIONS") {
    res.writeHead(204, kopf());
    res.end();
    return;
  }

  if (req.method === "POST" && pfad === UPLOAD_EXERCISE_PATH) {
    void (async () => {
      if (SIMULATE === "error") {
        fehler(res, 503, "provider_unavailable", null);
        return;
      }
      let inhalt: Buffer;
      try {
        inhalt = await bytesLesen(req);
      } catch {
        fehler(res, 413, "payload_too_large", null);
        return;
      }

      const mediaType = (req.headers["content-type"] ?? "").split(";")[0].trim().toLowerCase();
      const grund = abweisung(mediaType, inhalt);
      if (grund !== null) {
        fehler(res, 422, "validation_failed", grund);
        return;
      }

      const name = adresse.searchParams.get("filename") ?? "unbenannt";
      const exerciseId = `ex_${randomUUID().replace(/-/g, "")}`;
      const ansicht: ExerciseView = {
        contract: EXERCISE_CONTRACT,
        exerciseId,
        sourceFile: name,
        createdAt: new Date().toISOString(),
        subexercises: teilaufgabenAus(name, inhalt.length),
      };
      aufgaben.set(exerciseId, ansicht);
      json(res, 201, ansicht);
    })();
    return;
  }

  /*
   * Die Aufgabenliste (Auftrag 37) — die juengste zuerst, genau die vier Felder.
   * Der Fake loest nie etwas; die Liste haette hier also auch dann nichts zu
   * verraten, wenn sie es wollte. Die Zusicherung, dass sie sich beim Loesen
   * nicht aendert, gehoert dem Host und steht dort als Test.
   */
  if (req.method === "GET" && pfad === EXERCISE_LIST_PATH) {
    const liste: ExerciseListView = {
      contract: EXERCISE_LIST_CONTRACT,
      exercises: [...aufgaben.values()].reverse().map((ansicht) => ({
        exerciseId: ansicht.exerciseId,
        sourceFile: ansicht.sourceFile,
        createdAt: ansicht.createdAt,
        subexerciseCount: ansicht.subexercises.length,
      })),
    };
    json(res, 200, liste);
    return;
  }

  // --- The client flow (order 55) --------------------------------------------

  if (req.method === "GET" && pfad === HOST_READY_PATH) {
    json(res, 200, { status: "ready" });
    return;
  }

  if (req.method === "GET" && pfad === INSTANCE_PATH) {
    json(res, 200, { id: "local-fake", label: "Local fake" });
    return;
  }

  if (req.method === "GET" && pfad === SYMBOL_CATALOG_PATH) {
    if (SIMULATE === "no-catalog") {
      // The host's refusal: never a shorter catalog, a reason instead (report 49 §6).
      fehler(res, 503, "service_not_ready", "symbol_catalog_missing");
      return;
    }
    json(res, 200, catalogAnswer);
    return;
  }

  if (req.method === "POST" && pfad === MARKDOWN_EXERCISE_PATH) {
    void (async () => {
      const text = (await bytesLesen(req)).toString("utf8").replace(/\r\n?/g, "\n");
      const zeilen = text.split("\n");
      const koepfe = zeilen.flatMap((zeile, index) => {
        const kopf = /^##[ \t]+(\S.*?)[ \t]*$/.exec(zeile);
        return kopf ? [{ index, label: kopf[1] }] : [];
      });
      if (!text.trim()) {
        fehler(res, 422, "validation_failed", "markdown_empty");
        return;
      }
      if (koepfe.length > 0 && zeilen.slice(0, koepfe[0].index).some((zeile) => zeile.trim())) {
        fehler(res, 422, "validation_failed", "markdown_refused", {
          findings: [{ code: "text_before_first_subexercise", position: null }],
        });
        return;
      }
      const teile =
        koepfe.length === 0
          ? [{ label: "1", md: text.trim() }]
          : koepfe.map((kopf, nummer) => ({
              label: kopf.label,
              md: zeilen
                .slice(kopf.index + 1, nummer + 1 < koepfe.length ? koepfe[nummer + 1].index : zeilen.length)
                .join("\n")
                .trim(),
            }));
      const exerciseId = `ex_${randomUUID().replace(/-/g, "")}`;
      const ansicht: ExerciseView = {
        contract: EXERCISE_CONTRACT,
        exerciseId,
        sourceFile: adresse.searchParams.get("filename") ?? "markdown input",
        createdAt: new Date().toISOString(),
        subexercises: teile.map((teil, index): SubexerciseView => ({
          subexerciseId: `sub_${randomUUID().replace(/-/g, "")}`,
          ordinal: index + 1,
          label: teil.label,
          subexerciseMd: teil.md,
          ambiguity: null,
          // No model read it: no classes, the palette shows the whole stock.
          symbolClasses: [],
        })),
      };
      aufgaben.set(exerciseId, ansicht);
      json(res, 201, ansicht);
    })();
    return;
  }

  const vorbereitung = new RegExp(
    `^${PREPARE_PATH_TEMPLATE.replace("{subexerciseId}", "([^/]+)").replace(/\//g, "\\/")}$`,
  ).exec(pfad);
  if (req.method === "POST" && vorbereitung) {
    // The same bytes in every state, as the host sends them — the fake starts nothing.
    json(res, 202, { contract: "ai-math-tutor-prepare@v1" });
    return;
  }

  if ((req.method === "GET" && pfad === TUTOR_TOKEN_PATH) || (req.method === "POST" && pfad === TUTOR_TTS_PATH)) {
    // No ElevenLabs here: the refusal the host gives when key and agent id are
    // missing — for both modes of the token route (order 54c) and for the
    // read-aloud route (order 56) alike. A made-up token, address or audio would
    // only fail one step later, at ElevenLabs.
    const koerper: OracleErrorEnvelope = {
      error: {
        code: "provider_not_configured",
        message: "Der Tutor-Zugang ist nicht eingerichtet.",
        request_id: randomUUID(),
        retryable: false,
        details: { module: "tutor", reason: "not_configured" },
      },
    };
    json(res, 503, koerper);
    return;
  }

  const treffer = /^\/api\/exercises\/([^/]+)$/.exec(pfad);
  if (req.method === "GET" && treffer) {
    const ansicht = aufgaben.get(decodeURIComponent(treffer[1]));
    if (!ansicht) {
      fehler(res, 404, "not_found", "no_exercise");
      return;
    }
    // Beide Routen antworten mit derselben Ansicht — wie im echten Host.
    json(res, 200, ansicht);
    return;
  }

  fehler(res, 404, "not_found", null);
});

server.listen(PORT, "127.0.0.1", () => {
  console.log(`oracle fake listening on http://127.0.0.1:${PORT}`);
  console.log(`  POST ${UPLOAD_EXERCISE_PATH}?filename=…   raw body, content-type = media type`);
  console.log(`  GET  ${UPLOAD_EXERCISE_PATH}/{exerciseId}`);
  console.log(`  GET  ${EXERCISE_LIST_PATH}`);
  console.log(`  GET  ${HOST_READY_PATH}, GET ${INSTANCE_PATH}`);
  console.log(`  GET  ${SYMBOL_CATALOG_PATH}   built from ../symbol-taxonomie, revision ${String(catalogAnswer.revision).slice(0, 12)}…`);
  console.log(`  POST ${MARKDOWN_EXERCISE_PATH}   raw Markdown, "## <label>" per part`);
  console.log(`  POST ${PREPARE_PATH_TEMPLATE}   202, always the same`);
  console.log(`  GET  ${TUTOR_TOKEN_PATH}   refused (both modes): this fake has no ElevenLabs`);
  console.log(`  POST ${TUTOR_TTS_PATH}     refused: this fake has no ElevenLabs`);
});
