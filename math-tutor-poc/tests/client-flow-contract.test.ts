/**
 * The client flow's contract with the host — order 55 against report 54 §7.
 *
 * Three kinds of claims, each held here against the **host's own files**, read
 * and never written (the same coupling as `tests/oracle-reentry.test.ts`; a
 * missing host tree is red, not skipped):
 *
 *   1. **the paths** — every new path of `contract.ts` is the host's constant;
 *   2. **the reasons** — every refusal the Markdown entry and the token route
 *      can name has a sentence here, and no sentence waits for a reason the host
 *      does not have;
 *   3. **the calls** — what each new call of `oracle-client.ts` sends and what it
 *      takes over, against a fake `fetch`. The one that matters most: `prepare`
 *      **reads nothing** of the host's reply — not the body, not the status —
 *      and does not fail when the host does.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

import {
  HOST_READY_PATH,
  INSTANCE_PATH,
  MARKDOWN_EXERCISE_PATH,
  PREPARE_PATH_TEMPLATE,
  SYMBOL_CATALOG_PATH,
  TUTOR_MODE_PARAM,
  TUTOR_TOKEN_PATH,
  TUTOR_TTS_PATH,
  EXERCISE_CONTRACT,
  preparePath,
  tutorTokenPath,
} from "../src/features/oracle/contract.ts";
import { createOracleClient, OracleRequestError, VOICE_LIMITS_MISSING } from "../src/features/oracle/oracle-client.ts";
import {
  CATALOG_GRUENDE,
  HOST_GRUENDE,
  MARKDOWN_GRUENDE,
  TUTOR_CLIENT_GRUENDE,
  TUTOR_GRUENDE,
  fehlerSchluessel,
  hostFehlerSchluessel,
  tutorFehlerSchluessel,
  voiceStartFehlerSchluessel,
} from "../src/features/oracle/fehlertext.ts";
import { fehlerAus } from "../src/features/oracle/uploadSession.ts";
import { createTutorSession } from "../src/features/tutor-agent/tutorSession.ts";
import { BLOCKED_BY_BROWSER, CATALOG_UNUSABLE, createHostConnection } from "../src/features/oracle/hostConnection.ts";
import { STRINGS } from "../src/lib/i18n.ts";
import { HOST_WURZEL } from "../scripts/spuren.ts";

const BASE = "http://oracle.test";

function hostdatei(relativ: string): string {
  const pfad = join(HOST_WURZEL, relativ);
  assert.ok(existsSync(pfad), `Hostdatei nicht lesbar: ${pfad}`);
  return readFileSync(pfad, "utf8");
}

/** A Python file without its comments — a `#` line is not a declaration. */
function ohnePythonKommentare(text: string): string {
  return text.replace(/(^|[^"'])#.*$/gm, "$1");
}

// --- 1. The paths are the host's ----------------------------------------------------

test("every path of the client flow is the constant the host declares", () => {
  const router = hostdatei("app/oracle/router_client.py");
  const konstante = (name: string) => {
    const treffer = new RegExp(`^${name}\\s*=\\s*"([^"]+)"`, "m").exec(router);
    assert.ok(treffer, `router_client.py no longer declares ${name}`);
    return treffer[1];
  };
  assert.equal(konstante("INSTANCE_PATH"), INSTANCE_PATH);
  assert.equal(konstante("MARKDOWN_EXERCISE_PATH"), MARKDOWN_EXERCISE_PATH);
  assert.equal(konstante("PREPARE_PATH"), PREPARE_PATH_TEMPLATE);
  assert.equal(konstante("TUTOR_TOKEN_PATH"), TUTOR_TOKEN_PATH);
  // Order 49b: the catalog route of order 49.
  assert.equal(konstante("SYMBOL_CATALOG_PATH"), SYMBOL_CATALOG_PATH);
  // Order 56: the read-aloud route of order 54, and the mode of the token route (order 54c).
  assert.equal(konstante("TUTOR_TTS_PATH"), TUTOR_TTS_PATH);
  const modeParam = /^TUTOR_MODE_PARAM:\s*Final\s*=\s*"([^"]+)"/m.exec(router);
  assert.ok(modeParam, "router_client.py no longer declares TUTOR_MODE_PARAM");
  assert.equal(modeParam[1], TUTOR_MODE_PARAM);
  // The host's register key for the text variant is exactly the path the client asks.
  assert.ok(
    router.includes('TUTOR_TOKEN_TEXT_KEY: Final = TUTOR_TOKEN_PATH + "?" + TUTOR_MODE_PARAM + "=text"'),
    "the host's text variant of the token route is no longer the path with ?mode=text",
  );
  assert.equal(tutorTokenPath("text"), `${TUTOR_TOKEN_PATH}?${TUTOR_MODE_PARAM}=text`);
  assert.equal(tutorTokenPath("voice"), `${TUTOR_TOKEN_PATH}?${TUTOR_MODE_PARAM}=voice`);
  // Both modes the host accepts, and only these — a third value is 422 on the host.
  assert.ok(/mode: Literal\["text", "voice"\]/.test(router), "the host no longer accepts exactly text and voice");

  const health = hostdatei("app/core/health.py");
  assert.ok(
    new RegExp(`@router\\.get\\(\\s*"${HOST_READY_PATH.replace(/\//g, "\\/")}"`).test(health),
    `app/core/health.py does not serve ${HOST_READY_PATH}`,
  );
});

test("the id is put into the prepare path encoded, and nowhere else", () => {
  assert.equal(preparePath("sub_1"), "/api/subexercises/sub_1/prepare");
  assert.equal(preparePath("a/b?c"), "/api/subexercises/a%2Fb%3Fc/prepare");
});

// --- 2. The reasons are the host's --------------------------------------------------

test("every refusal of the Markdown entry has a sentence — read from the host", () => {
  const modul = ohnePythonKommentare(hostdatei("app/oracle/markdown_sheet.py"));
  // Digits too: `markdown_not_utf8` ends in one (a first reading missed it).
  const findings = [...modul.matchAll(/Finding\(\s*"([a-z0-9_]+)"/g)].map((hit) => hit[1]);
  const refusals = [...modul.matchAll(/_refused\(\s*"([a-z0-9_]+)"/g)].map((hit) => hit[1]);
  const host = [...new Set([...findings, ...refusals])].sort();
  // Floor: seven finding codes and four refusals, one of them shared.
  assert.ok(host.length >= 10, `only ${host.length} codes read from markdown_sheet.py`);

  assert.deepEqual([...MARKDOWN_GRUENDE].sort(), host);
  const saetze = new Set<string>();
  for (const grund of host) {
    const key = fehlerSchluessel({ code: "validation_failed", reason: grund });
    assert.ok(key.startsWith("oracle.markdown."), `${grund} falls back to ${key}`);
    assert.ok(STRINGS.en[key].length > 0);
    saetze.add(key);
  }
  // `markdown_empty` is a reason and a finding with one meaning — one sentence.
  assert.equal(saetze.size, host.length);
});

test("every reason the token route can name has a sentence — read from the host", () => {
  const modul = ohnePythonKommentare(hostdatei("app/oracle/tutor_voice.py"));
  const provider = [...modul.matchAll(/VoiceProviderError\(\s*"([a-z0-9_]+)"/g)].map((hit) => hit[1]);
  const configured = [...modul.matchAll(/"reason":\s*"(not_configured)"/g)].map((hit) => hit[1]);
  const host = [...new Set([...provider, ...configured])].sort();
  assert.ok(host.length >= 5, `only ${host.length} reasons read from tutor_voice.py`);

  assert.deepEqual([...TUTOR_GRUENDE].sort(), host);
  for (const grund of host) {
    const key = tutorFehlerSchluessel({ code: "provider_unavailable", reason: grund });
    assert.ok(key.startsWith("oracle.tutor."), `${grund} falls back to ${key}`);
  }
});

test("every reason the catalog route can name has the catalog's sentence — read from the host", () => {
  const modul = ohnePythonKommentare(hostdatei("app/oracle/symbol_catalog_view.py"));
  const host = [...modul.matchAll(/^REASON_[A-Z_]+\s*=\s*"([a-z_]+)"/gm)].map((hit) => hit[1]).sort();
  // Floor: the three refusals of report 49 §6.
  assert.ok(host.length >= 3, `only ${host.length} reasons read from symbol_catalog_view.py`);
  // And each of them is really used for a refusal — a constant nobody raises would be a ghost.
  for (const name of [...modul.matchAll(/^(REASON_[A-Z_]+)\s*=/gm)].map((hit) => hit[1])) {
    assert.ok(new RegExp(`_refused\\(${name}\\b`).test(modul), `${name} is never raised`);
  }

  // The host's reasons and the one the client makes itself — nothing else, nothing missing.
  assert.deepEqual([...CATALOG_GRUENDE].sort(), [...host, CATALOG_UNUSABLE].sort());
  for (const grund of CATALOG_GRUENDE) {
    assert.equal(hostFehlerSchluessel({ code: "service_not_ready", reason: grund }), "oracle.host.catalog", grund);
    assert.equal(hostFehlerSchluessel({ code: "contract_mismatch", reason: grund }), "oracle.host.catalog", grund);
  }
  // The sentence names the catalog and repeats no text of the host.
  assert.ok(STRINGS.en["oracle.host.catalog"].includes("symbol catalog"));
  // Without a reason a 503 stays what it was: a host that is not ready yet.
  assert.equal(hostFehlerSchluessel({ code: "service_not_ready", reason: null }), "oracle.host.notReady");
});

test("the catalog call is one GET, hands the answer on untyped, and carries the host's reason", async () => {
  const antwort = { contract: "whatever", anything: [1, 2, 3] };
  const { oracle, aufrufe } = client(() => new Response(JSON.stringify(antwort), { status: 200 }));
  assert.deepEqual(await oracle.fetchSymbolCatalog(), antwort);
  assert.deepEqual(aufrufe.map((a) => [a.method, a.url, a.body]), [["GET", `${BASE}${SYMBOL_CATALOG_PATH}`, undefined]]);

  const abgewiesen = client(
    () =>
      new Response(
        JSON.stringify({
          error: {
            code: "service_not_ready",
            message: "Der Dienst ist noch nicht bereit.",
            request_id: "r",
            retryable: true,
            details: { module: "oracle", reason: "symbol_catalog_unreadable" },
          },
        }),
        { status: 503 },
      ),
  );
  await assert.rejects(abgewiesen.oracle.fetchSymbolCatalog(), (caught: unknown) => {
    assert.ok(caught instanceof OracleRequestError);
    assert.deepEqual(fehlerAus(caught), { code: "service_not_ready", reason: "symbol_catalog_unreadable" });
    assert.ok(!caught.message.includes("Der Dienst"), "the host's text is in the error");
    return true;
  });

  // A host from before order 49 has no such route: that is no TIHS this client can use.
  const alt = client(
    () =>
      new Response(
        JSON.stringify({ error: { code: "not_found", message: "x", request_id: "r", retryable: false, details: null } }),
        { status: 404 },
      ),
  );
  await assert.rejects(alt.oracle.fetchSymbolCatalog(), (caught: unknown) => {
    assert.equal(hostFehlerSchluessel(fehlerAus(caught)), "oracle.host.notTihs");
    return true;
  });
});

test("Connect to TIHS names the four ways it can fail, each in its own words", () => {
  assert.equal(hostFehlerSchluessel({ code: null, reason: null }), "oracle.host.unreachable");
  assert.equal(hostFehlerSchluessel({ code: "service_not_ready", reason: null }), "oracle.host.notReady");
  assert.equal(hostFehlerSchluessel({ code: "contract_mismatch", reason: null }), "oracle.host.notTihs");
  assert.equal(hostFehlerSchluessel({ code: "internal_error", reason: null }), "oracle.host.failed");
  // Order 56, addendum of 2026-10-04: the host runs, the browser blocks its reply.
  assert.deepEqual([...HOST_GRUENDE], [BLOCKED_BY_BROWSER]);
  assert.equal(hostFehlerSchluessel({ code: null, reason: BLOCKED_BY_BROWSER }), "oracle.host.blocked");
  for (const sprache of ["de", "en"] as const) {
    const satz = STRINGS[sprache]["oracle.host.blocked"];
    assert.ok(satz.includes("http://localhost:5173"), `${sprache}: the allowed address is not named`);
    assert.ok(satz.includes("TIH_CORS_ALLOW_ORIGINS"), `${sprache}: the host's setting is not named`);
    assert.ok(satz.includes("{origin}"), `${sprache}: the page's own address is not named`);
  }
});

test("Connect to TIHS: a host that responds but is blocked by the browser is told apart from one that is not there", async () => {
  // `checkReady` fails without a status in both cases; only the opaque probe differs.
  for (const [respondsOpaquely, expected] of [
    [true, "oracle.host.blocked"],
    [false, "oracle.host.unreachable"],
  ] as const) {
    const probes: string[] = [];
    const connection = createHostConnection({
      client: {
        checkReady: async () => {
          throw new TypeError("Failed to fetch");
        },
        probeHostResponds: async () => {
          probes.push("probe");
          return respondsOpaquely;
        },
        fetchInstance: async () => ({ id: "x", label: "X" }),
        fetchSymbolCatalog: async () => ({}),
      },
      acceptCatalog: () => undefined,
    });
    const state = await connection.connect();
    assert.equal(state.phase, "failed");
    assert.equal(hostFehlerSchluessel(state.error), expected);
    assert.deepEqual(probes, ["probe"], "the probe runs exactly once per failed attempt");
  }
  // A host that answers with a status is not probed: the status already says what it is.
  const probes: string[] = [];
  const answered = createHostConnection({
    client: {
      checkReady: async () => {
        throw new OracleRequestError("not ready", 503, "service_not_ready");
      },
      probeHostResponds: async () => {
        probes.push("probe");
        return true;
      },
      fetchInstance: async () => ({ id: "x", label: "X" }),
      fetchSymbolCatalog: async () => ({}),
    },
    acceptCatalog: () => undefined,
  });
  assert.equal(hostFehlerSchluessel((await answered.connect()).error), "oracle.host.notReady");
  assert.deepEqual(probes, []);
});

test("the probe is one opaque GET of the readiness path, and reads nothing", async () => {
  const there = client(() => new Response(null, { status: 200 }));
  assert.equal(await there.oracle.probeHostResponds(), true);
  assert.deepEqual(
    there.aufrufe.map((a) => [a.method, a.url]),
    [["GET", `${BASE}${HOST_READY_PATH}`]],
  );
  const gone = client(() => {
    throw new TypeError("Failed to fetch");
  });
  assert.equal(await gone.oracle.probeHostResponds(), false);
});

// --- 3. The calls -------------------------------------------------------------------

type Aufruf = { url: string; method: string; headers: unknown; body: unknown };

/** A reply whose body records whether anyone looked at it. */
function beobachteteAntwort(status: number, payload: unknown) {
  const blicke: string[] = [];
  const response = new Response(JSON.stringify(payload), {
    status,
    headers: { "content-type": "application/json" },
  });
  const beobachtet = new Proxy(response, {
    get(target, key) {
      if (key === "json" || key === "text" || key === "body" || key === "arrayBuffer" || key === "blob") {
        blicke.push(String(key));
      }
      if (key === "status" || key === "ok") blicke.push(String(key));
      // The target as `this`: a Response keeps its state in private fields.
      const value = Reflect.get(target, key, target);
      return typeof value === "function" ? value.bind(target) : value;
    },
  });
  return { response: beobachtet, blicke };
}

function client(antwort: (aufruf: Aufruf) => Response | Promise<Response>) {
  const aufrufe: Aufruf[] = [];
  const oracle = createOracleClient({
    baseUrl: BASE,
    fetchImpl: async (url, init) => {
      const aufruf = { url, method: init?.method ?? "GET", headers: init?.headers, body: init?.body };
      aufrufe.push(aufruf);
      return antwort(aufruf);
    },
  });
  return { oracle, aufrufe };
}

test("prepare reads nothing of the reply — not the body, not the status", async () => {
  for (const [status, payload] of [
    [202, { contract: "ai-math-tutor-prepare@v1" }],
    [404, { error: { code: "not_found", message: "x", request_id: "r", retryable: false, details: null } }],
    [503, { error: { code: "provider_unavailable", message: "x", request_id: "r", retryable: true, details: null } }],
  ] as const) {
    const beobachtung = beobachteteAntwort(status, payload);
    const { oracle, aufrufe } = client(() => beobachtung.response);

    await oracle.prepareSubexercise("sub_7c");

    assert.deepEqual(aufrufe.map((a) => [a.method, a.url]), [["POST", `${BASE}/api/subexercises/sub_7c/prepare`]]);
    assert.equal(aufrufe[0].body, undefined, "prepare sends a body");
    assert.deepEqual(beobachtung.blicke, [], `prepare looked at the reply (${status}): ${beobachtung.blicke}`);
  }
});

test("counter-probe, standing: the observed reply does see a look", async () => {
  // Shows that the observation above can see one: a call that reads the reply.
  const beobachtung = beobachteteAntwort(200, { id: "i", label: "L" });
  const { oracle } = client(() => beobachtung.response);
  await oracle.fetchInstance();
  assert.ok(beobachtung.blicke.includes("json"), String(beobachtung.blicke));
});

test("prepare does not fail when the host is not there", async () => {
  const { oracle } = client(() => {
    throw new TypeError("Failed to fetch");
  });
  await oracle.prepareSubexercise("sub_7c");
});

test("the readiness check reads the status and nothing else; 503 is 'not ready'", async () => {
  const bereit = beobachteteAntwort(200, { status: "ready", reasons: ["Datenbank ist nicht erreichbar."] });
  await client(() => bereit.response).oracle.checkReady();
  assert.ok(!bereit.blicke.some((blick) => ["json", "text", "body"].includes(blick)), String(bereit.blicke));

  for (const [status, code] of [
    [503, "service_not_ready"],
    [404, "contract_mismatch"],
  ] as const) {
    const { oracle } = client(() => new Response("{}", { status }));
    await assert.rejects(oracle.checkReady(), (caught: unknown) => {
      assert.ok(caught instanceof OracleRequestError);
      assert.equal(caught.code, code);
      assert.equal(caught.status, status);
      return true;
    });
  }
});

test("the instance: exactly the two fields of InstanceView are taken over", async () => {
  const { oracle, aufrufe } = client(
    () => new Response(JSON.stringify({ id: "kurs-a", label: "Course A", region: "eu", hasSolution: true })),
  );
  const instance = await oracle.fetchInstance();
  assert.deepEqual(instance, { id: "kurs-a", label: "Course A" });
  assert.deepEqual(aufrufe.map((a) => a.url), [`${BASE}/api/instance`]);
});

test("Markdown goes out raw, as UTF-8 text, with a name only when there is one", async () => {
  const ansicht = { contract: EXERCISE_CONTRACT, exerciseId: "ex_md", sourceFile: "x", createdAt: "t", subexercises: [] };
  const { oracle, aufrufe } = client(() => new Response(JSON.stringify(ansicht), { status: 201 }));

  const text = "## a)\nSolve $x^2 = 4$.\n";
  await oracle.createMarkdownExercise({ text });
  await oracle.createMarkdownExercise({ text, filename: "blatt 3.md" });

  assert.equal(aufrufe[0].url, `${BASE}/api/exercises/markdown`);
  assert.equal(aufrufe[1].url, `${BASE}/api/exercises/markdown?filename=blatt%203.md`);
  for (const aufruf of aufrufe) {
    assert.equal(aufruf.method, "POST");
    assert.deepEqual(aufruf.headers, { "content-type": "text/markdown; charset=utf-8" });
    assert.equal(aufruf.body, text, "the body is not the text itself");
  }
});

test("a refused Markdown text: the first finding is the reason, and the host's text is not taken", async () => {
  const { oracle } = client(
    () =>
      new Response(
        JSON.stringify({
          error: {
            code: "validation_failed",
            message: "Die Anfrage ist ungueltig.",
            request_id: "r",
            retryable: false,
            details: {
              module: "oracle",
              reason: "markdown_refused",
              findings: [
                { code: "text_before_first_subexercise", position: null },
                { code: "empty_subexercise", position: 2 },
              ],
            },
          },
        }),
        { status: 422 },
      ),
  );
  await assert.rejects(oracle.createMarkdownExercise({ text: "Title\n## a)\n" }), (caught: unknown) => {
    const fehler = fehlerAus(caught);
    assert.deepEqual(fehler, { code: "validation_failed", reason: "text_before_first_subexercise" });
    assert.equal(fehlerSchluessel(fehler), "oracle.markdown.textBefore");
    assert.ok(!JSON.stringify(fehler).includes("ungueltig"));
    return true;
  });
});

test("the access per mode: voice is token and the two limits, text is signed URL and the two limits — nothing else", async () => {
  // The two limits of the voice mode, as a host of order 56b names them with its default rows.
  const limits = { voiceIdleSeconds: 10, voiceReplyWaitSeconds: 255 };
  const voice = client(() => new Response(JSON.stringify({ token: "tok_1", ...limits, agentId: "agent_x" })));
  assert.deepEqual(await voice.oracle.fetchTutorAccess("voice"), { mode: "voice", token: "tok_1", ...limits });
  assert.deepEqual(voice.aufrufe.map((a) => [a.method, a.url]), [["GET", `${BASE}/api/tutor/token?mode=voice`]]);

  const text = client(
    () =>
      new Response(
        JSON.stringify({
          signedUrl: "wss://api.test/v1/convai/conversation?agent_id=a&conversation_signature=s",
          voiceIdleSeconds: 25,
          voiceReplyWaitSeconds: 136,
          extra: 1,
        }),
      ),
  );
  assert.deepEqual(await text.oracle.fetchTutorAccess("text"), {
    mode: "text",
    signedUrl: "wss://api.test/v1/convai/conversation?agent_id=a&conversation_signature=s",
    voiceIdleSeconds: 25,
    voiceReplyWaitSeconds: 136,
  });
  assert.deepEqual(text.aufrufe.map((a) => [a.method, a.url]), [["GET", `${BASE}/api/tutor/token?mode=text`]]);

  /*
   * The refusals below are each asked of a reply that is complete apart from the
   * one thing refused — both limits are there. Since order 56b a reply without a
   * limit is refused before its shape is looked at, so a mix-up tested on such a
   * reply would be refused for the missing limit, whatever became of the check
   * it is about. `reason: null` says which refusal it was.
   */
  const shapeRefused = (caught: unknown) => {
    assert.ok(caught instanceof OracleRequestError);
    assert.deepEqual([caught.code, caught.reason], ["contract_mismatch", null]);
    return true;
  };
  // The one mix-up the route could make, refused on this side too: a token where an address was asked for, and the reverse.
  const mixedUp = client(() => new Response(JSON.stringify({ token: "tok_1", ...limits })));
  await assert.rejects(mixedUp.oracle.fetchTutorAccess("text"), shapeRefused);
  const reversed = client(() => new Response(JSON.stringify({ signedUrl: "wss://api.test/x", ...limits })));
  await assert.rejects(reversed.oracle.fetchTutorAccess("voice"), shapeRefused);
  // A signed URL that is no wss:// address does not travel on either.
  const notAnAddress = client(() => new Response(JSON.stringify({ signedUrl: "https://api.test/x", ...limits })));
  await assert.rejects(notAnAddress.oracle.fetchTutorAccess("text"), shapeRefused);
  // And the positive control of those three: the same replies, asked for the transport they belong to, are taken.
  assert.equal((await mixedUp.oracle.fetchTutorAccess("voice")).mode, "voice");
  assert.equal((await reversed.oracle.fetchTutorAccess("text")).mode, "text");
  // The silence limit must be there (the host's row has ge=1) — what a reply without it is, the next test holds.
  const noLimit = client(() => new Response(JSON.stringify({ token: "tok_1" })));
  await assert.rejects(noLimit.oracle.fetchTutorAccess("voice"), (caught: unknown) => {
    assert.equal((caught as OracleRequestError).code, "contract_mismatch");
    return true;
  });

  const ohne = client(
    () =>
      new Response(
        JSON.stringify({
          error: {
            code: "provider_not_configured",
            message: "Es fehlt etwas.",
            request_id: "r",
            retryable: false,
            details: { module: "tutor", reason: "not_configured", missing: ["TIH_ELEVENLABS_API_KEY"] },
          },
        }),
        { status: 503 },
      ),
  );
  await assert.rejects(ohne.oracle.fetchTutorAccess("text"), (caught: unknown) => {
    assert.equal(tutorFehlerSchluessel(fehlerAus(caught)), "oracle.tutor.notConfigured");
    return true;
  });
});

/**
 * Order 56b §2, the last sentence:
 *
 * > Fehlt das Feld in der Host-Antwort, verbindet der Client nicht mit einer
 * > erfundenen Zahl, sondern meldet den Host als zu alt (wie bei
 * > `voiceIdleSeconds`).
 * >
 * > — quoted, not translated
 *
 * Lino's decision of 2026-10-05: a sentence of its own, for both limits. The
 * first reply below is what a host of orders 54c to 56a sends, byte for byte
 * (`ANSWER_WITHOUT_A_PARAMETER` in the host's
 * `tests/integration/test_tutor_signed_url.py`, as it stood until order 56b).
 */
const REPLIES_WITHOUT_A_LIMIT: readonly (readonly [string, string])[] = [
  ["a host from before order 56b, voice", '{"token": "FAKE-CONVERSATION-TOKEN-54", "voiceIdleSeconds": 10}'],
  ["a host from before order 56b, text", '{"signedUrl": "wss://api.test/c?agent_id=a&conversation_signature=s", "voiceIdleSeconds": 10}'],
  ["the silence limit is missing", '{"token": "tok_1", "voiceReplyWaitSeconds": 255}'],
  ["both limits are missing", '{"token": "tok_1"}'],
  ["the new limit is null", '{"token": "tok_1", "voiceIdleSeconds": 10, "voiceReplyWaitSeconds": null}'],
  ["the silence limit is null", '{"signedUrl": "wss://api.test/c", "voiceIdleSeconds": null, "voiceReplyWaitSeconds": 255}'],
];

test("order 56b: a reply that does not name a limit of the voice mode gives no access — the host is called older than the page, and no number is made up", async () => {
  assert.equal(REPLIES_WITHOUT_A_LIMIT.length, 6);
  for (const [was, body] of REPLIES_WITHOUT_A_LIMIT) {
    for (const mode of ["voice", "text"] as const) {
      const host = client(() => new Response(body));
      await assert.rejects(
        host.oracle.fetchTutorAccess(mode),
        (caught: unknown) => {
          assert.ok(caught instanceof OracleRequestError, `${was}, ${mode}`);
          assert.deepEqual([caught.code, caught.reason], ["contract_mismatch", VOICE_LIMITS_MISSING], `${was}, ${mode}`);
          assert.equal(tutorFehlerSchluessel(fehlerAus(caught)), "oracle.tutor.hostOutdated", `${was}, ${mode}`);
          return true;
        },
        `${was}, ${mode}: an access was handed out`,
      );
    }
  }
  // The sentence says what it is about and what to do, in both languages — and it is a sentence of its own.
  assert.match(STRINGS.en["oracle.tutor.hostOutdated"], /older than this page/);
  assert.match(STRINGS.en["oracle.tutor.hostOutdated"], /Restart the host/);
  assert.match(STRINGS.de["oracle.tutor.hostOutdated"], /älter als diese Seite/);
  assert.notEqual(STRINGS.en["oracle.tutor.hostOutdated"], STRINGS.en["oracle.tutor.failed"]);
  // The reason is the client's own: one, named once, and the host never sends it.
  assert.deepEqual([...TUTOR_CLIENT_GRUENDE], [VOICE_LIMITS_MISSING]);
  assert.ok(!TUTOR_GRUENDE.includes(VOICE_LIMITS_MISSING));
  assert.ok(!hostdatei("app/oracle/tutor_voice.py").includes(VOICE_LIMITS_MISSING));
});

test("order 56b: without the limit nothing connects — the real client behind the real session, and the SDK is never started", async () => {
  // What Lino's host answers until it is restarted: the reply of order 54c, without the new limit.
  const old = client(() => new Response('{"token": "FAKE-CONVERSATION-TOKEN-54", "voiceIdleSeconds": 10}'));
  const current = client(
    () => new Response('{"token": "FAKE-CONVERSATION-TOKEN-54", "voiceIdleSeconds": 10, "voiceReplyWaitSeconds": 255}'),
  );
  const drive = async (host: ReturnType<typeof client>) => {
    const started: unknown[] = [];
    const session = createTutorSession({
      prepare: async () => undefined,
      fetchAccess: (mode) => host.oracle.fetchTutorAccess(mode),
      start: (access) => {
        started.push(access);
        session.onConnect();
      },
      end: () => undefined,
      connectTimeoutMs: 1000,
      disconnectWaitMs: 1000,
    });
    let failure: unknown = null;
    await session.open({ subexercise_id: "sub_x" }, { cancelled: false }, "voice").catch((caught: unknown) => {
      failure = caught;
    });
    return { started, failure, connected: session.isConnected() };
  };

  const refused = await drive(old);
  assert.deepEqual(refused.started, [], "a session was started on a reply without the limit");
  assert.equal(refused.connected, false);
  assert.equal(tutorFehlerSchluessel(fehlerAus(refused.failure)), "oracle.tutor.hostOutdated");

  // The positive control: the same drive, the same client, a host of order 56b — it connects, with the host's two numbers.
  const taken = await drive(current);
  assert.equal(taken.failure, null);
  assert.equal(taken.connected, true);
  assert.deepEqual(taken.started, [
    { mode: "voice", token: "FAKE-CONVERSATION-TOKEN-54", voiceIdleSeconds: 10, voiceReplyWaitSeconds: 255 },
  ]);
});

/** Refusals a failed *Speak* can come with that are not "the host names no limit" — each keeps the sentence of order 56. */
const OTHER_FAILURES_OF_SPEAK: readonly (readonly [string, { code: "contract_mismatch" | "provider_not_configured" | "provider_unavailable" | null; reason: string | null } | null])[] = [
  ["no refusal of the host at all (the SDK, the connection)", null],
  ["nothing answered", { code: null, reason: null }],
  ["the tutor is not set up", { code: "provider_not_configured", reason: "not_configured" }],
  ["ElevenLabs timed out", { code: "provider_unavailable", reason: "upstream_timeout" }],
  ["a reply of unknown shape", { code: "contract_mismatch", reason: null }],
];

test("order 56b: a failed Speak says the host is older than the page when that is why — and keeps its two sentences of order 56 for everything else", () => {
  assert.equal(OTHER_FAILURES_OF_SPEAK.length, 5);
  const outdated = { code: "contract_mismatch", reason: VOICE_LIMITS_MISSING } as const;
  // Whatever the browser said about the microphone: the host's missing limit is the cause that is named.
  assert.equal(voiceStartFehlerSchluessel(false, outdated), "oracle.tutor.hostOutdated");
  assert.equal(voiceStartFehlerSchluessel(true, outdated), "oracle.tutor.hostOutdated");
  // The same sentence the text session gets for the same reply — one cause, one sentence.
  assert.equal(voiceStartFehlerSchluessel(false, outdated), tutorFehlerSchluessel(outdated));
  for (const [was, fehler] of OTHER_FAILURES_OF_SPEAK) {
    assert.equal(voiceStartFehlerSchluessel(false, fehler), "chat.voice.failed", was);
    assert.equal(voiceStartFehlerSchluessel(true, fehler), "chat.voice.micDenied", was);
  }
});

/** What stands where a limit should — and is none. Each with the other limit in order. */
const LIMITS_THAT_ARE_NONE: readonly (readonly [string, unknown])[] = [
  ["zero", 0],
  ["negative", -5],
  ["a fraction", 135.5],
  ["a word", "soon"],
  ["an empty text", ""],
  ["a list", [255, 10]],
  ["an object", { seconds: 255 }],
];

test("order 56b: a limit that is there but is no whole number of seconds is a reply of unknown shape — for both limits alike", async () => {
  assert.equal(LIMITS_THAT_ARE_NONE.length, 7);
  for (const [was, value] of LIMITS_THAT_ARE_NONE) {
    for (const field of ["voiceIdleSeconds", "voiceReplyWaitSeconds"] as const) {
      const reply = { token: "tok_1", voiceIdleSeconds: 10, voiceReplyWaitSeconds: 255, [field]: value };
      const host = client(() => new Response(JSON.stringify(reply)));
      await assert.rejects(
        host.oracle.fetchTutorAccess("voice"),
        (caught: unknown) => {
          assert.ok(caught instanceof OracleRequestError, `${field} is ${was}`);
          // Not "older than the page": the host names the limit, it names it wrongly.
          assert.deepEqual([caught.code, caught.reason], ["contract_mismatch", null], `${field} is ${was}`);
          assert.equal(tutorFehlerSchluessel(fehlerAus(caught)), "oracle.tutor.failed", `${field} is ${was}`);
          return true;
        },
        `${field} is ${was}: an access was handed out`,
      );
    }
  }
  // The positive control: whole numbers from one on are taken as they are, for each limit.
  for (const [idle, wait] of [[1, 1], [5, 65], [10, 255], [300, 360]] as const) {
    const host = client(() => new Response(JSON.stringify({ token: "t", voiceIdleSeconds: idle, voiceReplyWaitSeconds: wait })));
    assert.deepEqual(await host.oracle.fetchTutorAccess("voice"), { mode: "voice", token: "t", voiceIdleSeconds: idle, voiceReplyWaitSeconds: wait });
  }
});

test("order 56b: the client reads the limit under the name the host declares it — in both models of the token route", () => {
  const contract = ohnePythonKommentare(hostdatei("app/contracts/common.py"));
  const camel = (name: string) => name.replace(/_([a-z])/g, (_, letter: string) => letter.toUpperCase());
  for (const model of ["TutorToken", "TutorSignedUrl"]) {
    const block = contract.slice(contract.indexOf(`class ${model}(`));
    const body = block.slice(0, block.indexOf("\nclass ", 1));
    const fields = [...body.matchAll(/^ {4}([a-z_]+): /gm)].map((hit) => camel(hit[1]));
    assert.ok(fields.length >= 3, `only ${fields.length} fields read from ${model}`);
    assert.ok(fields.includes("voiceIdleSeconds") && fields.includes("voiceReplyWaitSeconds"), `${model}: ${fields.join(", ")}`);
  }
  // And the client reads exactly these two names off the reply — written once each in the reader.
  const reader = readFileSync(new URL("../src/features/oracle/oracle-client.ts", import.meta.url), "utf8");
  assert.equal(reader.split("roh?.voiceIdleSeconds").length - 1, 1);
  assert.equal(reader.split("roh?.voiceReplyWaitSeconds").length - 1, 1);
});

test("read-aloud: one POST with the text and nothing else; exactly media type and audio are taken over", async () => {
  const gut = client(() => new Response(JSON.stringify({ mediaType: "audio/mpeg", audio: "SUQz", voiceId: "v" })));
  assert.deepEqual(await gut.oracle.synthesizeSpeech("The area is $\\pi r^2$."), { mediaType: "audio/mpeg", audio: "SUQz" });
  assert.equal(gut.aufrufe.length, 1);
  assert.equal(gut.aufrufe[0].method, "POST");
  assert.equal(gut.aufrufe[0].url, `${BASE}${TUTOR_TTS_PATH}`);
  assert.deepEqual(JSON.parse(String(gut.aufrufe[0].body)), { text: "The area is $\\pi r^2$." });
  assert.deepEqual(Object.keys(JSON.parse(String(gut.aufrufe[0].body))), ["text"]);

  const leer = client(() => new Response(JSON.stringify({ mediaType: "audio/mpeg" })));
  await assert.rejects(leer.oracle.synthesizeSpeech("x"), (caught: unknown) => {
    assert.equal((caught as OracleRequestError).code, "contract_mismatch");
    return true;
  });

  // The host's refusals of order 54 §4: too long, empty after the formula rewrite — a sentence, never the host's text.
  const zuLang = client(
    () =>
      new Response(
        JSON.stringify({
          error: {
            code: "validation_failed",
            message: "Zu lang.",
            request_id: "r",
            retryable: false,
            details: { module: "tutor", reason: "text_too_long", limit: 1500, characters: 1600 },
          },
        }),
        { status: 422 },
      ),
  );
  await assert.rejects(zuLang.oracle.synthesizeSpeech("x".repeat(10)), (caught: unknown) => {
    assert.ok(caught instanceof OracleRequestError);
    assert.equal(caught.code, "validation_failed");
    assert.equal(caught.reason, "text_too_long");
    return true;
  });
});

test("order 56c: read-aloud names the session's language — the one the session start sets, and none where it sets none", async () => {
  const host = client(() => new Response(JSON.stringify({ mediaType: "audio/mpeg", audio: "SUQz" })));
  await host.oracle.synthesizeSpeech("Hallo.", "de");
  await host.oracle.synthesizeSpeech("Hello.", undefined);
  await host.oracle.synthesizeSpeech("Hello.");
  const bodies = host.aufrufe.map((aufruf) => JSON.parse(String(aufruf.body)) as Record<string, unknown>);
  assert.deepEqual(bodies, [{ text: "Hallo.", language: "de" }, { text: "Hello." }, { text: "Hello." }]);
  // No language is no member — not `null`, not an empty string: the host then reads in the agent's base language.
  assert.deepEqual(bodies.map((body) => Object.keys(body)), [["text", "language"], ["text"], ["text"]]);

  // The hook hands the read-aloud what it hands the session start: the same expression, once in each place.
  const hook = readFileSync(new URL("../src/features/tutor-agent/useTutorAgent.ts", import.meta.url), "utf8");
  const sessionLanguage = "languageOverrideAllowed.current ? languageRef.current : undefined";
  assert.ok(hook.includes(`const tutorLanguage = ${sessionLanguage};`), "the session start no longer sets the language this test knows");
  assert.equal(hook.split("overrides: { agent: { language: tutorLanguage } },").length - 1, 2, "text and voice no longer start with the same language");
  assert.ok(hook.includes(`synthesize: (text) => hostClient.synthesizeSpeech(text, ${sessionLanguage}),`), "the read-aloud is not told the session's language");
  assert.equal(hook.split(sessionLanguage).length - 1, 2);

  // And the host takes it under this name: the members of its request model, read off its contract.
  const contract = ohnePythonKommentare(hostdatei("app/contracts/common.py"));
  const block = contract.slice(contract.indexOf("class SpeechRequest("));
  const members = [...block.slice(0, block.indexOf("\nclass ", 1)).matchAll(/^ {4}([a-z_]+): /gm)].map((hit) => hit[1]);
  assert.deepEqual(members, ["text", "language"]);
});

// --- 4. Connect to TIHS, the state machine ------------------------------------------

test("Connect to TIHS: a closed state, one attempt per click, no retry of its own", async () => {
  let bereit = 0;
  let instanz = 0;
  let unten = true;
  let katalog = 0;
  const angenommen: unknown[] = [];
  const connection = createHostConnection({
    client: {
      checkReady: async () => {
        bereit += 1;
        if (unten) throw new TypeError("Failed to fetch");
      },
      fetchInstance: async () => {
        instanz += 1;
        return { id: "kurs-a", label: "Course A" };
      },
      // Order 49b: the third request of an attempt. The connection hands the
      // answer on as it came and knows nothing about its shape.
      fetchSymbolCatalog: async () => {
        katalog += 1;
        return { anything: katalog };
      },
    },
    acceptCatalog: (answer) => {
      angenommen.push(answer);
    },
  });

  assert.deepEqual(Object.keys(connection.getState()).sort(), ["error", "instance", "phase"]);
  assert.equal(connection.getState().phase, "idle");

  // Two quick clicks while the host is down: one attempt, then a message, then nothing.
  await Promise.all([connection.connect(), connection.connect()]);
  assert.equal(bereit, 1, "two clicks were two attempts");
  assert.deepEqual(connection.getState(), { phase: "failed", instance: null, error: { code: null, reason: null } });
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.equal(bereit, 1, "a failed attempt retried by itself");

  // A new try is possible, and it succeeds once the host is there.
  unten = false;
  await connection.connect();
  assert.deepEqual(connection.getState(), { phase: "connected", instance: { id: "kurs-a", label: "Course A" }, error: null });
  assert.equal(instanz, 1);
  // Order 49b: the catalog was fetched once and handed on as it came — and not
  // by the failed attempt, which never got that far.
  assert.equal(katalog, 1);
  assert.deepEqual(angenommen, [{ anything: 1 }]);
  // The state is still the closed three: the catalog is not a field of the connection.
  assert.deepEqual(Object.keys(connection.getState()).sort(), ["error", "instance", "phase"]);

  // Connected stays connected: a further click asks nothing.
  await connection.connect();
  assert.equal(bereit, 2);
  assert.equal(instanz, 1);
  assert.equal(katalog, 1);
});

test("an answer nobody accepts as a catalog is a failed attempt — and the next one may succeed", async () => {
  let brauchbar = false;
  const connection = createHostConnection({
    client: {
      checkReady: async () => undefined,
      fetchInstance: async () => ({ id: "kurs-a", label: "Course A" }),
      fetchSymbolCatalog: async () => ({ contract: "something-else" }),
    },
    acceptCatalog: () => {
      if (!brauchbar) throw new Error("a text of the host's data that must not travel on");
    },
  });
  await connection.connect();
  // The cause is not passed on: code and reason are the client's own, closed.
  assert.deepEqual(connection.getState(), {
    phase: "failed",
    instance: null,
    error: { code: "contract_mismatch", reason: CATALOG_UNUSABLE },
  });
  brauchbar = true;
  await connection.connect();
  assert.equal(connection.getState().phase, "connected");
});

test("nothing but the button connects to the host — no effect, no timer", () => {
  const read = (path: string) =>
    readFileSync(new URL(`../${path}`, import.meta.url), "utf8")
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(/(^|[^:])\/\/.*$/gm, "$1");
  const modul = read("src/features/oracle/hostConnection.ts");
  for (const verboten of ["setTimeout", "setInterval", "requestAnimationFrame", "addEventListener"]) {
    assert.ok(!modul.includes(verboten), `hostConnection.ts uses ${verboten}`);
  }
  const hook = read("src/features/oracle/useHostConnection.ts");
  assert.ok(!/useEffect\([^)]*\bconnection\.connect\(/s.test(hook), "an effect connects to the host");
  assert.equal(hook.split("connection.connect(").length - 1, 1, "more than one place connects");
  const view = read("src/features/oracle/HostConnect.tsx");
  assert.equal(view.split("onClick={onConnect}").length - 1, 1, "the button is not the one trigger");
});
