/**
 * Upload → Anzeige → Wahl — Auftrag 32b, Kriterien 1, 2 und 3.
 *
 * Gebaut wird gegen einen **lokalen Fake** der zwei Client-Routen aus Auftrag 28,
 * nicht gegen einen laufenden Host: Der Kostenrahmen dieses Auftrags ist $0, und
 * ein Vision-Lauf kostet Geld. Der Fake hier ist derselbe Vertrag wie
 * `dev-server/oracle-fake-service.ts`, nur als eingespeistes `fetch` statt als
 * Prozess — dadurch sind Reihenfolge und Zeitpunkte deterministisch.
 *
 * Die fuenf Eigenschaften, um die es geht:
 *
 *   1. ein Vision-Lauf je AUSDRUECKLICHEM Upload — kein Effekt, kein Timer, kein
 *      Abonnent loest einen aus;
 *   2. angezeigt wird, was `GET /api/exercises/{id}` liefert — ein Anzeigeweg,
 *      nicht zwei;
 *   3. die Wahl setzt genau die zwei Session-Start-Felder `subexercise_id` und
 *      `subexercise_md`;
 *   4. **jede** Ablehnung des Dateitors wird verstaendlich — und der deutsche
 *      Text des Hosts erreicht die Anzeige nie;
 *   5. ueber eine Loesung sagt dieser Pfad nichts, weil er nichts weiss.
 */
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createOracleUpload } from "../src/features/oracle/uploadSession.ts";
import { createOracleClient } from "../src/features/oracle/oracle-client.ts";
import { BEKANNTE_GRUENDE, fehlerSchluessel } from "../src/features/oracle/fehlertext.ts";
import {
  EXERCISE_CONTRACT,
  UPLOAD_EXERCISE_PATH,
  type ExerciseView,
} from "../src/features/oracle/contract.ts";
import { tutorContextCache } from "../src/lib/tutor-context-cache.ts";
import { STRINGS } from "../src/lib/i18n.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const BASE = "http://oracle.test";

const DATEI = {
  name: "blatt.png",
  mediaType: "image/png",
  bytes: "\x89PNG\r\n\x1a\n fake bytes",
};

type Aufruf = { url: string; method: string };

type FakeOptionen = {
  /** Der Upload wird mit diesem `details.reason` abgewiesen (HTTP 422). */
  abweisung?: string;
  /** Der Upload scheitert mit diesem Status und Code. */
  fehler?: { status: number; code: string };
  /** Der Upload wirft, bevor eine Antwort entsteht — Netz, CORS, Abbruch. */
  netzfehler?: boolean;
  /** Wie viele Teilaufgaben die Ansicht traegt. */
  teile?: number;
};

/**
 * Die Ansicht, die beide Routen liefern — mit **unterscheidbaren** Feldern.
 *
 * `sourceFile` unterscheidet sich absichtlich zwischen POST und GET: Nur so
 * laesst sich zeigen, dass die Anzeige wirklich aus dem GET kommt und nicht aus
 * der Upload-Antwort. Im echten Host sind beide gleich; hier ist der Unterschied
 * das Messinstrument.
 */
function ansicht(quelle: string, teile: number): ExerciseView {
  return {
    contract: EXERCISE_CONTRACT,
    exerciseId: "ex_4711",
    sourceFile: quelle,
    createdAt: "2026-09-08T10:00:00Z",
    subexercises: Array.from({ length: teile }, (_, index) => ({
      subexerciseId: `sub_${index + 1}`,
      ordinal: index + 1,
      label: `${String.fromCharCode(97 + index)})`,
      subexerciseMd: `Solve $${index + 2}x + 6 = 14$ for $x$.`,
      ambiguity: null,
      symbolClasses: ["gleichungen"],
    })),
  };
}

function fake(optionen: FakeOptionen = {}) {
  const aufrufe: Aufruf[] = [];
  const teile = optionen.teile ?? 2;

  const fetchImpl = async (url: string, init?: RequestInit): Promise<Response> => {
    const method = init?.method ?? "GET";
    aufrufe.push({ url, method });

    if (optionen.netzfehler) throw new TypeError("Failed to fetch");

    const antwort = (status: number, payload: unknown) =>
      new Response(JSON.stringify(payload), {
        status,
        headers: { "content-type": "application/json" },
      });

    if (method === "POST") {
      if (optionen.abweisung !== undefined) {
        return antwort(422, {
          error: {
            code: "validation_failed",
            // Der Host antwortet deutsch. Er darf nie in der Anzeige landen.
            message: "Die Anfrage ist ungueltig.",
            request_id: "req-1",
            retryable: false,
            details: { module: "oracle", reason: optionen.abweisung },
          },
        });
      }
      if (optionen.fehler !== undefined) {
        return antwort(optionen.fehler.status, {
          error: {
            code: optionen.fehler.code,
            message: "Die Anfrage ist zu gross.",
            request_id: "req-1",
            retryable: false,
            details: null,
          },
        });
      }
      return antwort(201, ansicht("aus dem POST", teile));
    }

    return antwort(200, ansicht("aus dem GET", teile));
  };

  return {
    aufrufe,
    fetchImpl,
    uploads: () => aufrufe.filter((a) => a.method === "POST"),
    abrufe: () => aufrufe.filter((a) => a.method === "GET"),
  };
}

function bau(optionen: FakeOptionen = {}) {
  const dienst = fake(optionen);
  const gesetzt: { subexercise_id: string; subexercise_md: string }[] = [];

  const upload = createOracleUpload({
    client: createOracleClient({ baseUrl: BASE, fetchImpl: dienst.fetchImpl }),
    applySession: (session) => {
      gesetzt.push(session);
      tutorContextCache.setSessionExercise(session);
    },
  });

  return { upload, dienst, gesetzt };
}

const quelle = (pfad: string) =>
  readFileSync(join(root, pfad), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");

/**
 * **Die Ablehnungsgruende, aus der Hostdatei gelesen — Auflage B-2.**
 *
 * Der Bericht zu 32b sagte, der Test halte die sieben Gruende „woertlich gegen
 * `app/oracle/aufgabe/datei.py`". Das tat er nicht: Die Liste war eine
 * hartcodierte Kopie im Test. Beide blieben stimmig zueinander ueber einem
 * Stand, den es nicht mehr geben muesste — dieselbe Fehlerklasse wie B-1, nur
 * eine Etage hoeher. Von den zwei zulaessigen Wegen (lesen oder die Behauptung
 * zuruecknehmen) ist dies der erste, weil er die Behauptung **wahr macht und
 * wahr haelt**, statt sie kleiner zu schreiben: Ein achter Grund im Host macht
 * hier jetzt rot.
 *
 * Gelesen wird ausschliesslich. Der Hostbaum wird von hier nie geschrieben.
 *
 * **Bekannte Grenze:** Gelesen werden die literalen Argumente von
 * `DateiAbgewiesenError(...)`. Ein Grund, der zur Laufzeit zusammengesetzt
 * wuerde, bliebe unsichtbar. Heute sind alle sieben Literale, und alle sieben
 * stehen in dieser einen Datei — sonst waere die Lese unvollstaendig statt
 * genau.
 */
const HOST_DATEIMODUL = join(root, "..", "tutor-intelligence-host", "app/oracle/aufgabe/datei.py");

function gruendeDesHosts(): string[] {
  assert.ok(
    existsSync(HOST_DATEIMODUL),
    `Die Ablehnungsgruende des Hosts sind nicht lesbar: ${HOST_DATEIMODUL}\n` +
      "Ohne sie prueft dieser Test eine Kopie gegen sich selbst.",
  );
  const roh = readFileSync(HOST_DATEIMODUL, "utf8").replace(/(^|[^"'])#.*$/gm, "$1");
  const gefunden = [
    ...new Set(
      [...roh.matchAll(/DateiAbgewiesenError\(\s*["']([a-z_]+)["']/g)].map((treffer) => treffer[1]),
    ),
  ];
  // Untergrenze: Faende die Lese nichts, waere die Gleichheit unten trivial.
  assert.ok(
    gefunden.length >= 5,
    `nur ${gefunden.length} Ablehnungsgruende im Host gefunden — die Lese greift nicht.`,
  );
  return gefunden;
}

beforeEach(() => tutorContextCache.reset());

// --- Kriterium 1: eine Datei geht hoch, die Teilaufgaben erscheinen -----------

test("ein Upload legt die Aufgabe an und zeigt ihre Teilaufgaben", async () => {
  const { upload, dienst } = bau({ teile: 3 });
  const zustand = await upload.upload(DATEI);

  assert.equal(zustand.phase, "ready");
  assert.equal(zustand.exerciseId, "ex_4711");
  assert.equal(zustand.subexercises.length, 3);
  assert.deepEqual(
    zustand.subexercises.map((teil) => teil.label),
    ["a)", "b)", "c)"],
  );
  assert.equal(dienst.uploads().length, 1);
  assert.ok(dienst.uploads()[0].url.startsWith(`${BASE}${UPLOAD_EXERCISE_PATH}?filename=`));
});

test("die Datei geht als roher Koerper hinaus, mit ihrem Medientyp im Kopf", async () => {
  const gesehen: { headers: unknown; body: unknown }[] = [];
  const client = createOracleClient({
    baseUrl: BASE,
    fetchImpl: async (_url, init) => {
      gesehen.push({ headers: init?.headers, body: init?.body });
      return new Response(JSON.stringify(ansicht("x", 1)), { status: 201 });
    },
  });
  await client.uploadExercise(DATEI);

  assert.deepEqual(gesehen[0].headers, { "content-type": "image/png" });
  // Der Koerper ist die Datei selbst — kein JSON, kein `multipart`, kein base64.
  assert.equal(gesehen[0].body, DATEI.bytes);
});

test("angezeigt wird, was der GET liefert — nicht die Antwort des Uploads", async () => {
  const { upload, dienst } = bau();
  const zustand = await upload.upload(DATEI);

  assert.equal(zustand.sourceFile, "aus dem GET");
  assert.equal(dienst.abrufe().length, 1);
  assert.equal(dienst.abrufe()[0].url, `${BASE}/api/exercises/ex_4711`);
  // Reihenfolge: erst der teure Lauf, dann das kostenlose Nachschlagen.
  assert.deepEqual(
    dienst.aufrufe.map((a) => a.method),
    ["POST", "GET"],
  );
});

test("zwei schnelle Klicks ergeben einen Vision-Lauf, nicht zwei", async () => {
  const { upload, dienst } = bau();
  const [erster, zweiter] = await Promise.all([upload.upload(DATEI), upload.upload(DATEI)]);

  assert.equal(dienst.uploads().length, 1);
  assert.equal(erster.phase === "ready" || zweiter.phase === "ready", true);
  assert.equal(upload.stats().uploads, 1);
});

test("nichts ausser dem Aufruf loest einen Upload aus — kein Timer, kein Abonnent", () => {
  const modul = quelle("src/features/oracle/uploadSession.ts");
  for (const verboten of ["setTimeout", "setInterval", "requestAnimationFrame", "addEventListener"]) {
    assert.ok(!modul.includes(verboten), `uploadSession.ts benutzt ${verboten}`);
  }
  const hook = quelle("src/features/oracle/useOracleUpload.ts");
  /*
   * Der Hook hat Effekte — aber keiner ruft `upload(`. Ein Effekt, der einen
   * Vision-Lauf startet, waere ein Lauf, den niemand bestellt hat.
   */
  assert.ok(!/useEffect\([^)]*\bupload\.upload\(/s.test(hook), "ein Effekt startet einen Upload");
  assert.equal(hook.split("upload.upload(").length - 1, 1, "mehr als eine Aufrufstelle");
});

// --- Kriterium 3: die zwei Session-Start-Variablen ----------------------------

test("die Wahl setzt genau subexercise_id und subexercise_md", async () => {
  const { upload, gesetzt } = bau();
  await upload.upload(DATEI);

  // Der Upload selbst waehlt NICHT vor — er leert nur.
  assert.deepEqual(gesetzt[0], { subexercise_id: "", subexercise_md: "" });
  assert.equal(upload.getState().selectedSubexerciseId, "");

  upload.select("sub_2");

  assert.deepEqual(gesetzt[1], {
    subexercise_id: "sub_2",
    subexercise_md: "Solve $3x + 6 = 14$ for $x$.",
  });
  assert.deepEqual(Object.keys(tutorContextCache.getSession()).sort(), [
    "subexercise_id",
    "subexercise_md",
  ]);
  assert.equal(tutorContextCache.getSession().subexercise_id, "sub_2");
  assert.equal(upload.getState().selectedSubexerciseId, "sub_2");
});

test("eine unbekannte Kennung aendert nichts", async () => {
  const { upload, gesetzt } = bau();
  await upload.upload(DATEI);
  const vorher = { ...tutorContextCache.getSession() };

  upload.select("sub_gibt-es-nicht");

  assert.equal(gesetzt.length, 1, "es wurde trotzdem etwas gesetzt");
  assert.deepEqual(tutorContextCache.getSession(), vorher);
  assert.equal(upload.getState().selectedSubexerciseId, "");
});

test("ein neues Blatt macht die alte Wahl ungueltig", async () => {
  const { upload } = bau();
  await upload.upload(DATEI);
  upload.select("sub_1");
  assert.equal(tutorContextCache.getSession().subexercise_id, "sub_1");

  await upload.upload(DATEI);

  assert.deepEqual(tutorContextCache.getSession(), { subexercise_id: "", subexercise_md: "" });
  assert.equal(upload.getState().selectedSubexerciseId, "");
});

// --- Kriterium 2: eine abgewiesene Datei ist verstaendlich --------------------

test("jeder Ablehnungsgrund des Hosts hat einen eigenen Satz", async () => {
  /*
   * Vollstaendigkeit, nicht Stichprobe — und seit Auflage B-2 wirklich gegen
   * `app/oracle/aufgabe/datei.py` gehalten statt gegen eine Kopie daneben.
   * Kommt dort ein Grund dazu, faellt er hier als fehlender Schluessel auf.
   */
  const GRUENDE_DES_HOSTS = gruendeDesHosts();
  assert.deepEqual([...BEKANNTE_GRUENDE].sort(), [...GRUENDE_DES_HOSTS].sort());

  const gesehen = new Set<string>();
  for (const grund of GRUENDE_DES_HOSTS) {
    const { upload } = bau({ abweisung: grund });
    const zustand = await upload.upload(DATEI);

    assert.equal(zustand.phase, "failed");
    assert.deepEqual(zustand.error, { code: "validation_failed", reason: grund });

    const schluessel = fehlerSchluessel(zustand.error);
    const text = STRINGS.en[schluessel];
    assert.ok(text.length > 0, `${grund} hat keinen Text`);
    gesehen.add(schluessel);
  }
  // Sieben Gruende, sieben verschiedene Saetze — kein Sammeltext.
  assert.equal(gesehen.size, GRUENDE_DES_HOSTS.length);
});

test("der deutsche Text des Hosts erreicht den Zustand nicht", async () => {
  const { upload } = bau({ abweisung: "datei_zu_gross" });
  const zustand = await upload.upload(DATEI);

  const draht = JSON.stringify(zustand);
  assert.ok(!draht.includes("ungueltig"), draht);
  assert.ok(!draht.includes("Die Anfrage"), draht);
  // Und es gibt gar kein Feld, in dem er stehen koennte.
  assert.deepEqual(Object.keys(zustand.error ?? {}).sort(), ["code", "reason"]);
});

test("Codes ohne Grund bekommen den Satz zu ihrem Code", async () => {
  const faelle: [number, string, string][] = [
    [413, "payload_too_large", "oracle.error.tooLarge"],
    [503, "provider_unavailable", "oracle.error.unavailable"],
    [503, "service_not_ready", "oracle.error.unavailable"],
    [404, "not_found", "oracle.error.notFound"],
    [415, "unsupported_media_type", "oracle.rejected.type"],
    [500, "internal_error", "oracle.error.generic"],
  ];
  for (const [status, code, schluessel] of faelle) {
    const { upload } = bau({ fehler: { status, code } });
    const zustand = await upload.upload(DATEI);
    assert.equal(zustand.phase, "failed");
    assert.equal(fehlerSchluessel(zustand.error), schluessel, code);
  }
});

test("kommt die Anfrage gar nicht an, sagt die Anzeige genau das", async () => {
  const { upload } = bau({ netzfehler: true });
  const zustand = await upload.upload(DATEI);

  assert.equal(zustand.phase, "failed");
  assert.deepEqual(zustand.error, { code: null, reason: null });
  assert.equal(fehlerSchluessel(zustand.error), "oracle.error.network");
});

test("nach einem Fehlschlag ist der naechste Versuch moeglich — aber keiner laeuft von selbst", async () => {
  const dienst = fake({ abweisung: "datei_leer" });
  const upload = createOracleUpload({
    client: createOracleClient({ baseUrl: BASE, fetchImpl: dienst.fetchImpl }),
    applySession: () => undefined,
  });

  await upload.upload(DATEI);
  assert.equal(dienst.uploads().length, 1, "ein automatischer Retry ist gelaufen");

  await upload.upload(DATEI);
  assert.equal(dienst.uploads().length, 2, "der Waechter blieb nach dem Fehlschlag stehen");
});

// --- Der Zustand ist abschliessend — die Weissliste dieses Moduls -------------

test("der Zustand traegt genau diese Felder — und keines ueber eine Loesung", async () => {
  const { upload } = bau();
  const zustand = await upload.upload(DATEI);

  assert.deepEqual(Object.keys(zustand).sort(), [
    "error",
    "exerciseId",
    "phase",
    "selectedSubexerciseId",
    "sourceFile",
    "subexercises",
  ]);
  assert.deepEqual(Object.keys(zustand.subexercises[0]).sort(), [
    "ambiguity",
    "label",
    "ordinal",
    "subexerciseId",
    "subexerciseMd",
    "symbolClasses",
  ]);
  /*
   * Der eigentliche Nachweis: ueber die serialisierte Fassung, nicht ueber
   * Feldnamen. Ein Loesungstext koennte auch unter einem anderen Namen
   * hineinlaufen — dann faende ihn diese Zeile trotzdem.
   */
  assert.ok(!JSON.stringify(zustand).toLowerCase().includes("solution"));
});

// --- Auflage B-3: was durch den Markdown-Renderer darf, ist eine Weissliste ---

/**
 * **`subexerciseMd` kommt von einem Modell, das ein Foto gelesen hat.**
 *
 * Der Bericht zu 32b sagte, der Wert stehe „nie als gerendertes Markdown". Fuer
 * das Upload-Panel stimmte das — dort sind `label`, `subexerciseMd` und
 * `ambiguity` JSX-Textkinder, React escapt sie. Fuer
 * `ElevenLabsChatDemo.tsx:166` stimmte es nicht: Dort lief `subexercise_md`
 * durch `TutorMarkdown`, und `chat-demo.html` ist ein gebauter Vite-Einstieg —
 * kein toter Code, sondern eine mitgelieferte Oberflaeche.
 *
 * Von den zwei zulaessigen Wegen — die Aussage einschraenken oder den Pfad
 * nachziehen — ist dies der zweite. Er kostete eine Zeile, und er macht aus
 * einer Zusage einen Zustand.
 *
 * **Die Form ist bewusst eine Weissliste und keine Verbotsliste.** Eine Liste
 * verbotener Namen (`subexerciseMd`, `ambiguity`, …) faengt genau die Namen, an
 * die jemand gedacht hat — dieselbe Schwaeche, die Grenze 8 des Auftrags 32b
 * schon einmal vorgefuehrt hat, als ein fuenftes Feld unter unverdaechtigem
 * Namen durch alle Namenssuchen kam. Hier steht deshalb, **was durch darf**:
 * Jede neue Verwendung von `TutorMarkdown` ist rot, bis jemand sie hier
 * eintraegt — unabhaengig davon, wie ihr Wert heisst.
 *
 * ## Order 55: one more site, named — and the list names sites, not values
 *
 * Order 55 renders `subexerciseMd` in the view of the chosen part, and it has
 * to go through this renderer, never through `CatalogMarkdown`. That is a
 * deliberate widening by **exactly one** site, so the site is named here by its
 * file and by the expression it renders, with the reason next to it.
 *
 * The list became a list of **sites** in the same step. Until order 55 it held
 * the rendered expressions as a set: a second `<TutorMarkdown content={text} />`
 * in any other file would have passed, because `text` was already in it. Now
 * every entry stands for exactly one place, and the found places must equal the
 * entries — a second, unnamed place is red whatever it renders.
 */
const TUTORMARKDOWN_WEISSLISTE: Readonly<Record<string, string>> = {
  "src/features/tutor-chat/TutorChatThread.tsx text":
    "A message of the tutor's conversation — model output, the renderer's original purpose.",
  "src/features/oracle/TaskView.tsx subexercise.subexerciseMd":
    "Order 55: the view of the chosen part; sheet variant — no raw HTML, no links, no images.",
};

function markdownVerwendungen(): { stellen: string[]; attribute: Map<string, string> } {
  const dateien = readdirSync(join(root, "src"), { recursive: true })
    .map(String)
    .filter((datei) => datei.endsWith(".tsx"));
  assert.ok(dateien.length >= 10, `nur ${dateien.length} .tsx-Dateien — die Lese greift nicht.`);

  const stellen: string[] = [];
  const attribute = new Map<string, string>();
  for (const datei of dateien) {
    const text = quelle(join("src", datei));
    for (const treffer of text.matchAll(/<TutorMarkdown\b([^>]*)>/g)) {
      const inhalt = /content=\{([^}]*)\}/.exec(treffer[1]);
      assert.ok(inhalt, `${datei}: <TutorMarkdown> ohne content={…} — nicht auswertbar.`);
      const stelle = `src/${datei.split("\\").join("/")} ${inhalt[1].trim()}`;
      stellen.push(stelle);
      attribute.set(stelle, treffer[1]);
    }
  }
  return { stellen: stellen.sort(), attribute };
}

test("nur die benannten Stellen gehen durch TutorMarkdown — sonst nichts", () => {
  const { stellen, attribute } = markdownVerwendungen();
  // Untergrenze: Ohne eine einzige Verwendung besteht die Gleichheit von selbst.
  assert.ok(stellen.length >= 2, "fewer uses of TutorMarkdown than named sites");
  assert.deepEqual(stellen, Object.keys(TUTORMARKDOWN_WEISSLISTE).sort(), stellen.join("\n"));
  assert.ok(Object.values(TUTORMARKDOWN_WEISSLISTE).every((grund) => grund.length >= 40));
  // The text of a sheet goes through the narrow variant, and only that one does.
  const sheet = "src/features/oracle/TaskView.tsx subexercise.subexerciseMd";
  assert.ok(attribute.get(sheet)?.includes('variant="sheet"'), "the view of the part renders without the sheet variant");
  for (const [stelle, attr] of attribute) {
    if (stelle !== sheet) assert.ok(!attr.includes("variant="), `${stelle} picks a variant`);
  }
});

test("die Demoseite zeigt die Teilaufgabe als Klartext", () => {
  const demo = quelle("src/features/tutor-chat/ElevenLabsChatDemo.tsx");
  assert.ok(
    demo.includes("<p className={styles.demoWorkHint}>{context.subexercise_md}</p>"),
    "der Demopfad rendert die Teilaufgabe wieder statt sie anzuzeigen",
  );
  assert.ok(!demo.includes("TutorMarkdown"), "TutorMarkdown ist wieder in der Demo");
});

test("und der Renderer selbst laesst weiterhin kein rohes HTML durch", () => {
  /*
   * Die zweite Haelfte derselben Frage: Was ein Renderer aus Modellausgabe
   * macht, will man kennen. `rehype-raw` waere der Schalter, der rohes HTML aus
   * dem Markdown ausfuehrbar machte; er ist bewusst nicht gesetzt
   * (`TutorMarkdown.tsx:13-16`). Ohne diese Zeile waere das eine Zusage im
   * Kommentar.
   */
  const renderer = quelle("src/features/tutor-chat/TutorMarkdown.tsx");
  assert.ok(!renderer.includes("rehype-raw"), "rohes HTML wird wieder ausgefuehrt");
  assert.ok(!renderer.includes("dangerouslySetInnerHTML"), "es gibt einen eigenen HTML-Pfad");
});
