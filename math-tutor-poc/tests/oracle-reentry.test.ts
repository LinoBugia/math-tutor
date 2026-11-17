/**
 * Der Wiedereinstieg — Auftrag 37 §4, Kriterium 6.
 *
 * Eine vorhandene Aufgabe waehlen statt hochladen. Die Eigenschaft, um die es
 * geht, ist eine **Gleichheit**:
 *
 * > Der Zustand nach dem Waehlen ist derselbe wie nach einem Upload — es
 * > entsteht kein zweiter Weg durch die Anzeige, der eigene Regeln haette.
 *
 * Deshalb baut dieser Test **zwei** Sitzungen gegen denselben Fake: die eine
 * laedt hoch, die andere oeffnet dasselbe Blatt aus der Liste. Verglichen wird
 * der ganze Zustand, die Sessionstart-Felder und — nach der Wahl einer
 * Teilaufgabe — der Kontextcache. Eine Pruefung einzelner Felder saehe ein
 * zusaetzliches nicht.
 *
 * Gebaut gegen einen **lokalen Fake**, wie `tests/oracle-upload.test.ts`: $0,
 * deterministisch, ohne Host. Was der Fake sagt, haelt der letzte Block gegen
 * die Hostdateien.
 */
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createOracleUpload } from "../src/features/oracle/uploadSession.ts";
import { createExerciseList } from "../src/features/oracle/exerciseList.ts";
import { createOracleClient } from "../src/features/oracle/oracle-client.ts";
import { fehlerSchluessel } from "../src/features/oracle/fehlertext.ts";
import {
  EXERCISE_CONTRACT,
  EXERCISE_LIST_CONTRACT,
  EXERCISE_LIST_PATH,
  type ExerciseView,
} from "../src/features/oracle/contract.ts";
import { tutorContextCache } from "../src/lib/tutor-context-cache.ts";
import { STRINGS } from "../src/lib/i18n.ts";
import { camel, HOST_WURZEL } from "../scripts/spuren.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const BASE = "http://oracle.test";

const DATEI = { name: "blatt.png", mediaType: "image/png", bytes: "\x89PNG fake" };

/** Die vier Felder eines Listeneintrags auf der Leitung — abschliessend. */
const EINTRAGSFELDER = ["createdAt", "exerciseId", "sourceFile", "subexerciseCount"];

function ansicht(): ExerciseView {
  return {
    contract: EXERCISE_CONTRACT,
    exerciseId: "ex_4711",
    sourceFile: "blatt.png",
    createdAt: "2026-09-08T10:00:00+00:00",
    subexercises: [1, 2].map((nummer) => ({
      subexerciseId: `sub_${nummer}`,
      ordinal: nummer,
      label: `${String.fromCharCode(96 + nummer)})`,
      subexerciseMd: `Solve $${nummer + 1}x + 6 = 14$ for $x$.`,
      ambiguity: null,
      symbolClasses: ["algebra-und-gleichungen"],
    })),
  };
}

type Aufruf = { url: string; method: string };

type FakeOptionen = {
  /** Was die Liste zusaetzlich traegt — ein Feld, das nicht da sein duerfte. */
  listenzusatz?: Record<string, unknown>;
  /** Die Liste antwortet in einer Form, die der Vertrag nicht kennt. */
  listeKaputt?: boolean;
  /** Jede Anfrage scheitert, bevor eine Antwort entsteht. */
  netzfehler?: boolean;
};

function fake(optionen: FakeOptionen = {}) {
  const aufrufe: Aufruf[] = [];
  const fetchImpl = async (url: string, init?: RequestInit): Promise<Response> => {
    const method = init?.method ?? "GET";
    aufrufe.push({ url, method });
    if (optionen.netzfehler) throw new TypeError("Failed to fetch");
    const antwort = (status: number, payload: unknown) =>
      new Response(JSON.stringify(payload), { status, headers: { "content-type": "application/json" } });

    if (method === "POST") return antwort(201, ansicht());
    if (url === `${BASE}${EXERCISE_LIST_PATH}`) {
      if (optionen.listeKaputt) return antwort(200, { exercises: "keine Liste" });
      return antwort(200, {
        contract: EXERCISE_LIST_CONTRACT,
        exercises: [
          {
            exerciseId: "ex_4711",
            sourceFile: "blatt.png",
            createdAt: "2026-09-08T10:00:00+00:00",
            subexerciseCount: 2,
            ...optionen.listenzusatz,
          },
          {
            exerciseId: "ex_0815",
            sourceFile: "aelter.pdf",
            createdAt: "2026-09-07T09:00:00+00:00",
            subexerciseCount: 5,
          },
        ],
      });
    }
    if (url === `${BASE}/api/exercises/ex_4711`) return antwort(200, ansicht());
    return antwort(404, {
      error: {
        code: "not_found",
        message: "Nicht gefunden.",
        request_id: "req-1",
        retryable: false,
        details: { module: "oracle", reason: "no_exercise" },
      },
    });
  };
  return {
    aufrufe,
    fetchImpl,
    uploads: () => aufrufe.filter((aufruf) => aufruf.method === "POST"),
  };
}

function bau(optionen: FakeOptionen = {}) {
  const dienst = fake(optionen);
  const gesetzt: { subexercise_id: string; subexercise_md: string }[] = [];
  const client = createOracleClient({ baseUrl: BASE, fetchImpl: dienst.fetchImpl });
  const sitzung = createOracleUpload({
    client,
    applySession: (session) => {
      gesetzt.push(session);
      tutorContextCache.setSessionExercise(session);
    },
  });
  return { sitzung, liste: createExerciseList({ client }), dienst, gesetzt };
}

const quelle = (pfad: string) =>
  readFileSync(join(root, pfad), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");

beforeEach(() => tutorContextCache.reset());

// --- Die Gleichheit: waehlen == hochladen -----------------------------------------

test("ein Blatt aus der Liste ergibt denselben Zustand wie sein Upload", async () => {
  const hochgeladen = bau();
  const nachUpload = await hochgeladen.sitzung.upload(DATEI);
  const sessionNachUpload = { ...tutorContextCache.getSession() };

  tutorContextCache.reset();
  const gewaehlt = bau();
  const nachWahl = await gewaehlt.sitzung.open("ex_4711");
  const sessionNachWahl = { ...tutorContextCache.getSession() };

  assert.equal(nachWahl.phase, "ready");
  assert.deepEqual(nachWahl, nachUpload);
  assert.deepEqual(gewaehlt.gesetzt, hochgeladen.gesetzt);
  assert.deepEqual(sessionNachWahl, sessionNachUpload);
  // Es wird nicht vorausgewaehlt — auch nicht beim Wiedereinstieg.
  assert.deepEqual(gewaehlt.gesetzt, [{ subexercise_id: "", subexercise_md: "" }]);
});

test("und nach der Wahl einer Teilaufgabe ebenso — bis in den Kontextcache", async () => {
  const hochgeladen = bau();
  await hochgeladen.sitzung.upload(DATEI);
  const nachUpload = hochgeladen.sitzung.select("sub_2");
  const cacheNachUpload = { ...tutorContextCache.getSession() };

  tutorContextCache.reset();
  const gewaehlt = bau();
  await gewaehlt.sitzung.open("ex_4711");
  const nachWahl = gewaehlt.sitzung.select("sub_2");

  assert.deepEqual(nachWahl, nachUpload);
  assert.deepEqual(tutorContextCache.getSession(), cacheNachUpload);
  assert.deepEqual(tutorContextCache.getSession(), {
    subexercise_id: "sub_2",
    subexercise_md: "Solve $3x + 6 = 14$ for $x$.",
  });
});

test("es gibt genau einen Anzeigeweg — upload, open und Markdown enden in derselben Funktion", () => {
  /*
   * Die Gleichheit oben prueft das Ergebnis. Diese Zeilen pruefen die Bauform,
   * die es traegt: `fetchExercise`, `applySession` und `uebernimm` stehen je
   * genau einmal im Modul — in `zeige()`. Ein zweiter Anzeigeweg brauchte eine
   * zweite Stelle.
   */
  const modul = quelle("src/features/oracle/uploadSession.ts");
  for (const aufruf of ["client.fetchExercise(", "uebernimm(ansicht)"]) {
    assert.equal(modul.split(aufruf).length - 1, 1, `${aufruf} steht nicht genau einmal`);
  }
  /*
   * Order 55 adds the third way, `submitMarkdown()`, and it ends in the same
   * function: three callers of `zeige()`, still one place that displays. A
   * fourth caller would be a fourth way in — a decision, not a diff.
   */
  assert.equal(modul.split("await zeige(").length - 1, 3, "upload, open und submitMarkdown rufen zeige()");
  const markdownWeg = modul.slice(modul.indexOf("async function submitMarkdown"), modul.indexOf("function select"));
  assert.ok(markdownWeg.includes("await zeige(angelegt.exerciseId)"), "the Markdown way has a display of its own");
});

// --- Kosten und Sperre --------------------------------------------------------------

test("der Wiedereinstieg kostet keinen Vision-Lauf", async () => {
  const { sitzung, dienst } = bau();

  await sitzung.open("ex_4711");

  assert.equal(dienst.uploads().length, 0);
  assert.deepEqual(sitzung.stats(), { uploads: 0, fetches: 1 });
  assert.deepEqual(dienst.aufrufe, [{ url: `${BASE}/api/exercises/ex_4711`, method: "GET" }]);
});

test("ein Blatt aus der Liste macht die alte Wahl ungueltig — wie ein neuer Upload", async () => {
  const { sitzung } = bau();
  await sitzung.upload(DATEI);
  sitzung.select("sub_1");
  assert.equal(tutorContextCache.getSession().subexercise_id, "sub_1");

  await sitzung.open("ex_4711");

  assert.deepEqual(tutorContextCache.getSession(), { subexercise_id: "", subexercise_md: "" });
  assert.equal(sitzung.getState().selectedSubexerciseId, "");
});

test("Upload und Wiedereinstieg teilen die Sperre — nie zwei Blaetter um eine Anzeige", async () => {
  const { sitzung, dienst } = bau();

  await Promise.all([sitzung.upload(DATEI), sitzung.open("ex_4711")]);

  // Der Upload kam zuerst: ein POST, ein GET — und der Wiedereinstieg lief nicht.
  assert.deepEqual(
    dienst.aufrufe.map((aufruf) => aufruf.method),
    ["POST", "GET"],
  );
  assert.deepEqual(sitzung.stats(), { uploads: 1, fetches: 1 });
});

test("ein Blatt, das es nicht gibt: ehrliche Meldung, keine Wiederholung", async () => {
  const { sitzung, dienst } = bau();

  const zustand = await sitzung.open("ex_gibt-es-nicht");

  assert.equal(zustand.phase, "failed");
  assert.deepEqual(zustand.error, { code: "not_found", reason: "no_exercise" });
  assert.equal(fehlerSchluessel(zustand.error), "oracle.error.notFound");
  assert.equal(dienst.aufrufe.length, 1, "es wurde von selbst wiederholt");
});

// --- Die Liste ---------------------------------------------------------------------

test("die Liste kommt ueber GET /api/exercise-list, in der Reihenfolge des Hosts", async () => {
  const { liste, dienst } = bau();

  const zustand = await liste.load();

  assert.equal(zustand.phase, "ready");
  assert.deepEqual(
    zustand.entries.map((eintrag) => eintrag.exerciseId),
    ["ex_4711", "ex_0815"],
  );
  assert.deepEqual(dienst.aufrufe, [{ url: `${BASE}${EXERCISE_LIST_PATH}`, method: "GET" }]);
  assert.equal(dienst.uploads().length, 0);
});

test("der Listenzustand traegt genau diese Felder — und je Eintrag genau vier", async () => {
  const { liste } = bau();
  const zustand = await liste.load();

  assert.deepEqual(Object.keys(zustand).sort(), ["entries", "error", "phase"]);
  for (const eintrag of zustand.entries) {
    assert.deepEqual(Object.keys(eintrag).sort(), EINTRAGSFELDER);
  }
});

test("schickt ein Host mehr, kommt es trotzdem nicht in den Zustand", async () => {
  /*
   * Punkt 9 der neun Grenzen: Der Client sagt ueber eine Loesung nichts. Die
   * Liste des Hosts ist so gebaut, dass sie nichts dazu traegt — und falls sie
   * es eines Tages taete, uebernaehme der Client es nicht.
   */
  /*
   * Order 55 adds the mark a curated sheet must not carry in the list — as a
   * flag and as the host's origin column: "Kuratierte Blätter stehen darin wie
   * alle anderen, ohne Kennzeichen" (order 55 §3, order 37 §2.1).
   */
  const { liste } = bau({
    listenzusatz: {
      hasSolution: true,
      symbolClasses: ["potenzen-und-wurzeln"],
      solCounter: 2,
      curated: true,
      origin: "curated",
    },
  });

  const zustand = await liste.load();
  const draht = JSON.stringify(zustand);

  assert.deepEqual(Object.keys(zustand.entries[0]).sort(), EINTRAGSFELDER);
  for (const verboten of ["hasSolution", "symbolClasses", "solCounter", "potenzen", "curated", "origin"]) {
    assert.ok(!draht.includes(verboten), `${verboten} steht im Listenzustand`);
  }
});

test("eine Liste in unbekannter Form wird nicht angezeigt, sondern gemeldet", async () => {
  const { liste } = bau({ listeKaputt: true });

  const zustand = await liste.load();

  assert.equal(zustand.phase, "failed");
  assert.deepEqual(zustand.error, { code: "contract_mismatch", reason: null });
  assert.deepEqual(zustand.entries, []);
});

test("ohne Verbindung sagt die Liste genau das", async () => {
  const { liste } = bau({ netzfehler: true });

  const zustand = await liste.load();

  assert.equal(zustand.phase, "failed");
  assert.deepEqual(zustand.error, { code: null, reason: null });
});

test("Liste und Oeffnen laufen nur auf Nutzeraktion — kein Effekt, kein Timer", () => {
  const modul = quelle("src/features/oracle/exerciseList.ts");
  for (const verboten of ["setTimeout", "setInterval", "requestAnimationFrame", "addEventListener"]) {
    assert.ok(!modul.includes(verboten), `exerciseList.ts benutzt ${verboten}`);
  }
  const hook = quelle("src/features/oracle/useOracleUpload.ts");
  assert.ok(!/useEffect\([^)]*\bliste\.load\(/s.test(hook), "ein Effekt laedt die Liste");
  assert.ok(!/useEffect\([^)]*\bupload\.open\(/s.test(hook), "ein Effekt oeffnet ein Blatt");
  assert.equal(hook.split("liste.load(").length - 1, 1, "mehr als eine Aufrufstelle der Liste");
  assert.equal(hook.split("upload.open(").length - 1, 1, "mehr als eine Aufrufstelle von open");
});

test("die Texte des Wiedereinstiegs gibt es in beiden Sprachen, und keiner spricht ueber Loesungen", () => {
  const schluessel = [
    "oracle.previous",
    "oracle.previous.title",
    "oracle.previous.heading",
    "oracle.previous.loading",
    "oracle.previous.empty",
    "oracle.previous.failed",
    "oracle.previous.parts",
    "oracle.opening",
  ] as const;
  for (const sprache of ["de", "en"] as const) {
    for (const key of schluessel) {
      const text = STRINGS[sprache][key];
      assert.ok(text && text.length > 0, `${sprache}:${key} fehlt`);
      assert.ok(!/solution|l(oe|ö)sung|solved/i.test(text), `${sprache}:${key}: ${text}`);
    }
  }
  assert.ok(STRINGS.en["oracle.previous.parts"].includes("{count}"));
});

// --- Gegen den Host: derselbe Pfad, dieselben Felder, dieselbe Kennung -------------

/**
 * **Was der Fake oben sagt, haelt dieser Block gegen die Hostdateien** — gelesen,
 * nie geschrieben. Dieselbe Kopplung, die Auftrag 32c eingefuehrt hat: Fehlt der
 * Hostbaum, wird es rot und nicht uebersprungen.
 */
function hostdatei(relativ: string): string {
  const pfad = join(HOST_WURZEL, relativ);
  assert.ok(existsSync(pfad), `Hostdatei nicht lesbar: ${pfad}`);
  return readFileSync(pfad, "utf8");
}

test("der Pfad der Liste ist der des Hosts", () => {
  const router = hostdatei("app/oracle/router_client.py");
  const treffer = /^EXERCISE_LIST_PATH\s*=\s*"([^"]+)"/m.exec(router);

  assert.ok(treffer, "router_client.py fuehrt EXERCISE_LIST_PATH nicht mehr");
  assert.equal(treffer[1], EXERCISE_LIST_PATH);
});

test("die Felder eines Eintrags sind die des Hostvertrags — und dessen Kennung", () => {
  const vertrag = hostdatei("app/oracle/aufgabe/contracts.py");
  const block = /^class AufgabenEintrag\(OracleModel\):\n([\s\S]*?)(?=^class )/m.exec(vertrag);
  assert.ok(block, "AufgabenEintrag steht nicht mehr in app/oracle/aufgabe/contracts.py");
  const felder = [...block[1].matchAll(/^ {4}([a-z_][a-z0-9_]*)\s*:/gm)].map((t) => camel(t[1]));

  assert.deepEqual(felder.sort(), EINTRAGSFELDER);
  const kennung = /^AUFGABENLISTE_CONTRACT\s*=\s*"([^"]+)"/m.exec(vertrag);
  assert.equal(kennung?.[1], EXERCISE_LIST_CONTRACT);
});
