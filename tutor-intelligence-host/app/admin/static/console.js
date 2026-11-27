// Admin console — plain JavaScript, no framework, no build step, nothing from the net.
//
// The surface is German because a person reads it (order 43); the code is English.
// Everything that comes from the host is put into the page as TEXT (textContent),
// never as markup: a transcript carries model output.
"use strict";

(() => {
  // The key comes with the address this page was opened with and leaves this
  // script only as a request header to the listener that served the page.
  const KEY = new URLSearchParams(window.location.search).get("key") || "";

  const API = {
    overview: "/admin/api/overview",
    lamps: "/admin/api/lamps",
    state: "/admin/api/state",
    configuration: "/admin/api/configuration",
    catalog: "/admin/api/catalog",
    runs: "/admin/api/runs",
    transcript: "/admin/api/runs/{runId}",
    subexerciseRuns: "/admin/api/subexercises/{subexerciseId}/runs",
    sheetRuns: "/admin/api/exercises/{exerciseId}/runs",
    entrySheet: "/admin/api/workshop/entry-sheet",
    timeLadder: "/admin/api/workshop/time-ladder",
    proofAgentRoutes: "/admin/api/workshop/proofs/agent-routes",
    proofClientRealmAbsent: "/admin/api/workshop/proofs/client-realm-absent",
    tunnelProbe: "/admin/api/workshop/proofs/tunnel",
    webhookProbe: "/admin/api/workshop/webhook-probe",
    startSolve: "/admin/api/workshop/start-solve",
    startReconsult: "/admin/api/workshop/start-reconsult",
    singleRun: "/admin/api/workshop/single-run",
    configurationCheck: "/admin/api/configuration/check",
    configurationSet: "/admin/api/configuration/set",
    configurationCreateMissing: "/admin/api/configuration/create-missing",
    prompts: "/admin/api/prompts",
    promptVersion: "/admin/api/prompts/{promptId}/{version}",
    promptNewVersion: "/admin/api/prompts/new-version",
    promptActivate: "/admin/api/prompts/activate",
    keys: "/admin/api/keys",
    keySet: "/admin/api/keys/set",
    keyRemove: "/admin/api/keys/remove",
    curatedCreate: "/admin/api/curated/create",
    curatedRollBack: "/admin/api/curated/roll-back",
    curatedSetLatch: "/admin/api/curated/set-latch",
    curatedVersions: "/admin/api/curated/versions/{subexerciseId}",
    coursePackages: "/admin/api/course-packages",
    coursePackageExport: "/admin/api/course-packages/export",
    coursePackageImport: "/admin/api/course-packages/import",
    symbols: "/admin/api/symbols",
    symbolEntry: "/admin/api/symbols/entry/{symbolId}",
    symbolCheck: "/admin/api/symbols/check",
    symbolSet: "/admin/api/symbols/set",
  };

  // Which route a view stands on — its purpose comes from the host's register.
  const VIEW_ROUTE = {
    lampen: API.lamps,
    stand: API.state,
    konfiguration: API.configuration,
    katalog: API.catalog,
    blatt: API.catalog,
    laeufe: API.runs,
    suche: API.runs,
    lauf: API.transcript,
    teilaufgabe: API.subexerciseRuns,
    werkstatt: API.webhookProbe,
    eintragsblatt: API.entrySheet,
    zeitstaffel: API.timeLadder,
    prompts: API.prompts,
    schluessel: API.keys,
    kuratiert: API.curatedCreate,
    fassungen: API.curatedVersions,
    kurspaket: API.coursePackages,
    symbole: API.symbols,
    symbol: API.symbolEntry,
  };

  // What the footer says about the view one stands on. Since order 44 the
  // sentence "this console changes nothing" is true of every view but one —
  // and since order 45 of every view but four.
  const FOOTER_READS = "Diese Ansicht liest. Sie schreibt nichts, startet nichts und ruft kein Modell.";
  const FOOTER_WORKSHOP = "Die Werkstatt führt aus, was docs/betrieb.md ausführt. Drei Wege verändern " +
    "etwas — Solve starten, Reconsult starten, Einzellauf — und jeder sagt es vorher.";
  // Order 45: no confirmation dialogue anywhere. What protects the host is the
  // checked range — a value outside it is refused, and a refused value changes nothing.
  const FOOTER_SETS = {
    konfiguration: "Diese Ansicht setzt Konfigurationszeilen — auf demselben Weg wie " +
      "`konfiguration-setzen`. Geprüft wird vor dem Schreiben: Ein abgewiesener Wert verändert nichts.",
    prompts: "Diese Ansicht schreibt Promptfassungen. Eine neue Fassung ist eine neue Zeile; die alten " +
      "bleiben, und der Rückweg ist ein Klick. Sie ruft kein Modell.",
    schluessel: "Diese Ansicht nimmt Schlüssel entgegen und zeigt sie nie wieder — nur Fingerabdruck " +
      "und Herkunft. Die Umgebung schlägt die Datenbank.",
    // Order 46: curated content. Nothing here deletes — taking a revision back is a new version.
    kuratiert: "Diese Ansicht legt ein Blatt an, das kein Modell erzeugt hat: Aufgabe, Teilaufgaben und je " +
      "eine Lösung — in einem Zug oder gar nicht. Sie ruft kein Modell und schreibt keinen Lauf.",
    fassungen: "Diese Ansicht zeigt Lösungstext. Zurückrollen legt eine NEUE Fassung mit dem alten Text an; " +
      "gelöscht wird nichts. Der Riegel gilt für diese eine Teilaufgabe.",
    kurspaket: "Der Export schreibt Dateien neben die Datenbank und verändert keine Zeile. Der Import legt " +
      "alle Blätter eines Pakets an — oder keines.",
    // Order 49: the symbol catalog. Checked by the form check of the import; nothing here
    // creates a symbol or a class.
    symbole: "Diese Ansicht setzt die Grundzeichen und die Stufenregel — Konfigurationszeilen, geprüft vor " +
      "dem Schreiben. Die Symbole selbst änderst du je Symbol.",
    symbol: "Diese Ansicht ändert EIN Symbol: Bezeichnung, Kartentexte, Sprechweise, Klassen. Geprüft wird " +
      "vor dem Schreiben, mit der Prüfung des Imports: Eine abgewiesene Änderung verändert nichts.",
  };

  const PURPOSE_TEXT = {
    betrieb: "Zweck: betrieb — Betreiberfunktion, bleibt bei Stufe W unverändert.",
    werkstatt: "Zweck: werkstatt — Diagnose, bleibt und bekommt bei Stufe W ein Recht davor.",
    provisorisch: "Zweck: provisorisch — gibt es nur, weil Hosting und Konten fehlen; wird bei Stufe W ersetzt.",
  };

  const CATALOG_LIMIT = 200;
  let purposes = {};
  let overview = null;
  // The public address the operator typed — kept for the life of the page and
  // nowhere else: no storage, no cookie, not part of the address.
  let publicAddress = "";

  // --- small helpers ---------------------------------------------------------

  const $ = (id) => document.getElementById(id);

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    children = children.flat(Infinity);
    for (const [name, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (name === "class") node.className = value;
      else if (name === "onclick") node.addEventListener("click", value);
      else node.setAttribute(name, value === true ? "" : String(value));
    }
    for (const child of children) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  const show = (value) => (value === null || value === undefined || value === "" ? "—" : String(value));
  const jump = (hash, label) => el("a", { class: "sprung", href: "#" + hash }, label);
  const fill = (template, values) =>
    template.replace(/\{(\w+)\}/g, (_, name) => encodeURIComponent(values[name]));

  class ApiError extends Error {
    constructor(status, body) {
      super("HTTP " + status);
      this.status = status;
      this.body = body;
    }
  }

  async function api(path, query) {
    const url = new URL(path, window.location.origin);
    for (const [name, value] of Object.entries(query || {})) {
      if (value !== null && value !== undefined && value !== "") url.searchParams.set(name, value);
    }
    const answer = await fetch(url, { headers: { "X-Admin-Key": KEY }, cache: "no-store" });
    let body = null;
    try { body = await answer.json(); } catch (_) { body = null; }
    if (!answer.ok) throw new ApiError(answer.status, body);
    return body;
  }

  // Executing is always a POST (order 44 §4): nothing a prefetcher or a history
  // entry triggers may start a run.
  async function apiPost(path, body) {
    const answer = await fetch(new URL(path, window.location.origin), {
      method: "POST",
      headers: { "X-Admin-Key": KEY, "content-type": "application/json" },
      cache: "no-store",
      body: JSON.stringify(body),
    });
    let parsed = null;
    try { parsed = await answer.json(); } catch (_) { parsed = null; }
    if (!answer.ok) throw new ApiError(answer.status, parsed);
    return parsed;
  }

  const REFUSAL = {
    confirmation_required: "Nicht gestartet: Die Bestätigung fehlt oder stimmt nicht. Tippe die " +
      "Kennung der Teilaufgabe genau so, wie sie dasteht.",
    no_run_would_start: "Nicht gestartet: Dieser Aufruf würde gar keinen Lauf starten — er gehört " +
      "zur kostenlosen Probe darüber.",
    no_subexercise: "Diese Teilaufgabe gibt es in diesem Bestand nicht.",
    no_outer_listener: "Es ist kein TIH_PUBLIC_PORT gesetzt — es gibt keinen äußeren Weg, über den " +
      "die Probe gehen könnte. Das ist nicht grün.",
    public_address_missing: "Trag die öffentliche Adresse ein.",
    public_address_not_https: "Die Adresse muss mit https beginnen (http nur für 127.0.0.1): Die " +
      "Probe trägt das Agent-Secret, und das reist nicht im Klartext über ein Netz.",
    public_address_with_path: "Nur Schema und Rechnername — ohne Pfad, ohne Fragezeichen. Die Pfade " +
      "der Anleitung hängt die Probe selbst an.",
    public_address_with_credentials: "Eine Adresse mit Benutzername oder Passwort nimmt die Werkstatt nicht.",
    public_address_without_host: "In der Adresse fehlt der Rechnername.",
    public_address_with_bad_port: "Der Port in der Adresse ist keine Zahl.",
  };

  function explain(error) {
    if (error instanceof ApiError) {
      const reason = error.body && error.body.error && error.body.error.details
        ? error.body.error.details.reason : null;
      if (reason && REFUSAL[reason]) return REFUSAL[reason];
      if (error.status === 404 && reason === "no_run") return "Diesen Lauf gibt es nicht (mehr).";
      if (error.status === 404) {
        return "Der Host antwortet mit 404: Der Schlüssel in der Adresse fehlt oder ist falsch — " +
          "oder diese Seite wurde nicht über den Admin-Port geöffnet. Die Zeile mit dem Link steht " +
          "im Terminal, in dem der Host gestartet wurde.";
      }
      if (error.status === 503 && reason === "operator_tools_missing") {
        return "Diese Ansicht ruft dieselbe Funktion wie `python -m tools.datenbank` — und `tools/` " +
          "ist neben diesem Host nicht installiert (das Container-Image liefert nur `app/` und `prompts/`).";
      }
      if (error.status === 422) return "Die Anfrage war ungültig (422).";
      return "Der Host antwortet mit " + error.status + ".";
    }
    return "Der Host ist nicht erreichbar: " + error.message;
  }

  // Flattened all the way down: a view that maps a list to groups of nodes hands in
  // arrays of arrays, and `replaceChildren` turns an array it is given into the TEXT
  // "[object HTMLHeadingElement],…". Every route test was green over that page; it was
  // found by clicking through the prompts view in a real browser (report to order 45).
  function render(...nodes) {
    const main = $("inhalt");
    main.replaceChildren(...nodes.flat(Infinity).filter(Boolean));
    main.scrollTop = 0;
  }

  function toolbar(title, reload, extra) {
    return el("div", { class: "werkzeile" },
      el("h1", {}, title),
      extra || null,
      el("button", { class: "rechts", type: "button", onclick: reload }, "Neu laden"));
  }

  function table(headers, rows) {
    return el("table", {},
      el("thead", {}, el("tr", {}, headers.map((header) => el("th", {}, header)))),
      el("tbody", {}, rows));
  }

  // Composed from the numbers, not taken from the command line's sentence: that one
  // calls every unpaid run "am Deckel abgewiesen", and since order 45 a run that was
  // refused because no provider is configured is unpaid too.
  function costSentence(entry) {
    const parts = [entry.paidRuns + " bezahlte(r) Lauf/Läufe"];
    if (entry.failedRuns) parts.push("davon " + entry.failedRuns + " mit Fehler");
    parts.push("in " + entry.inputTokens + " / out " + entry.outputTokens + " Tokens");
    if (entry.runsWithoutUsage) parts.push(entry.runsWithoutUsage + " ohne Tokenangabe (Summe ist Untergrenze)");
    if (entry.unpaidRuns) parts.push(entry.unpaidRuns + " nie hinausgegangen (unbezahlt)");
    return parts.join(", ");
  }

  function tokens(costs) {
    const modules = Object.keys(costs || {});
    if (!modules.length) return "keine Läufe";
    return modules.map((module) => module + ": " + costSentence(costs[module])).join(" · ");
  }

  // --- header ----------------------------------------------------------------

  async function loadHeader() {
    const data = await api(API.overview);
    overview = data;
    purposes = Object.fromEntries(data.routes.map((route) => [route.path, route.purpose]));
    document.title = "Admin-Konsole — " + data.instance.label;
    $("instanz-label").textContent = data.instance.label;
    $("instanz-id").textContent = "Instanz " + data.instance.id + " · Host " + data.version +
      " · " + data.environment;
    const branch = $("zweig");
    branch.className = "zweig " + (data.costsMoney ? "kostet" : "kostenlos");
    branch.textContent = data.costsMoney
      ? "KOSTET GELD · " + data.oracleBranch
      : "KOSTENLOS · " + data.oracleBranch;
    const facts = [
      ["Agent-Realm", data.agentRealm],
      ["Admin-Realm", data.adminRealm],
      ["innen", show(data.listeners.inner)],
      ["außen", data.listeners.outer || "kein äußerer Weg"],
      ["Konsole", show(data.listeners.admin)],
    ];
    $("kopfdaten").replaceChildren(
      ...facts.map(([name, value]) => el("div", {}, el("dt", {}, name), el("dd", {}, value))));
  }

  function markView(view) {
    for (const link of document.querySelectorAll("#reiter a")) {
      link.classList.toggle("aktiv", link.dataset.ansicht === view ||
        (view === "suche" && link.dataset.ansicht === "laeufe") ||
        (view === "lauf" && link.dataset.ansicht === "laeufe") ||
        (view === "teilaufgabe" && link.dataset.ansicht === "katalog") ||
        (view === "blatt" && link.dataset.ansicht === "katalog") ||
        (view === "symbol" && link.dataset.ansicht === "symbole"));
    }
    const purpose = purposes[VIEW_ROUTE[view]] || null;
    $("fusssatz").textContent = view === "werkstatt" ? FOOTER_WORKSHOP : (FOOTER_SETS[view] || FOOTER_READS);
    $("streifen").hidden = purpose !== "provisorisch";
    $("zweck").textContent = purpose ? PURPOSE_TEXT[purpose] || ("Zweck: " + purpose) : "";
  }

  // --- the seven lamps ---------------------------------------------------------

  const LAMP_TITLE = {
    ready: "Bereit?",
    agent_realm: "Agent-Realm gesichert?",
    branch: "Welcher Zweig?",
    outside_learns_nothing: "Verrät eine unautorisierte Anfrage von außen etwas?",
    upload_closed_from_outside: "Antwortet POST /api/exercises von außen mit 404?",
    cap: "Steht der Deckel?",
    clean_start: "Ist die Ausgangslage sauber?",
  };

  const NOT_CHECKED_OUTSIDE =
    "Nicht geprüft: Es ist kein TIH_PUBLIC_PORT gesetzt, es gibt also keinen äußeren Weg, an dem " +
    "man klopfen könnte. Das ist nicht grün.";
  const LISTENER_NOT_TUNNEL =
    "Geprüft wird der äußere Listener dieses Hosts, nicht der Tunnel. Ob der Tunnel auf diesen " +
    "Port zeigt, prüft weiterhin docs/betrieb.md §4.4 mit der öffentlichen Adresse.";

  function lampBody(lamp) {
    const facts = lamp.facts || {};
    const list = (items) => el("ul", {}, items.map((item) => el("li", {}, item)));
    if (lamp.state === "not_reached") {
      return [el("div", { class: "leise" }, "Nicht erreicht — eine Lampe davor ist rot, und die erste rote beendet die Liste.")];
    }
    switch (lamp.key) {
      case "ready":
        return lamp.state === "green"
          ? ["/health/ready meldet „ready“."]
          : ["/health/ready meldet „" + show(facts.status) + "“.", list(facts.reasons || [])];
      case "agent_realm":
        return lamp.state === "green"
          ? ["„configured“ — der Host benutzt das Secret aus TIH_AGENT_SECRET."]
          : ["„" + show(facts.agentRealm) + "“ — der Host hat sich einen Ersatzwert erzeugt, weil " +
             "TIH_AGENT_SECRET fehlt oder zu kurz ist. Das Secret in ElevenLabs ist dann nicht das " +
             "des Hosts, und jeder Werkzeugaufruf endet in 404."];
      case "branch":
        return [
          el("div", { class: "gross" }, facts.costsMoney ? "KOSTET GELD" : "KOSTENLOS"),
          facts.costsMoney
            ? "Zweig „" + facts.oracleBranch + "“: Der nächste Lauf kostet Geld."
            : "Zweig „" + facts.oracleBranch + "“: keine echten Läufe, keine Kosten.",
        ];
      case "outside_learns_nothing":
        if (lamp.state === "unchecked") return [NOT_CHECKED_OUTSIDE];
        if (facts.unreachable) {
          return ["Der äußere Listener " + show(facts.listener) + " ist nicht erreichbar (" +
            facts.unreachable + "). Läuft der Host über `python -m app.server`?"];
        }
        return [
          "GET " + facts.path + " ohne Secret an " + facts.listener + " → " + facts.status + ".",
          list([
            "Umschlag 404 / not_found: " + (facts.notFoundEnvelope ? "ja" : "NEIN"),
            "Kopfzeile access-control-allow-origin: " + (facts.corsHeader ? "VORHANDEN" : "keine"),
            "Pfad, Modulname oder Stacktrace im Körper: " +
              ((facts.leaks || []).length ? "JA — " + facts.leaks.join(", ") : "nichts"),
            "Dieselbe Antwort wie auf " + facts.unknownPath + ": " +
              (facts.sameAsUnknownPath ? "ja" : "NEIN"),
          ]),
          el("div", { class: "leise" }, LISTENER_NOT_TUNNEL),
        ];
      case "upload_closed_from_outside":
        if (lamp.state === "unchecked") return [NOT_CHECKED_OUTSIDE];
        if (facts.unreachable) {
          return ["Der äußere Listener " + show(facts.listener) + " ist nicht erreichbar (" +
            facts.unreachable + ")."];
        }
        return [
          "POST " + facts.path + " an " + facts.listener + " → " + facts.status + ".",
          lamp.state === "green" ? null
            : "Steht dort 201, 413, 422 oder 503, bietet der äußere Weg den Client-Realm an. " +
              "Hier abbrechen.",
          el("div", { class: "leise" }, LISTENER_NOT_TUNNEL),
        ];
      case "cap": {
        const values = facts.values || {};
        return [
          list(Object.keys(values).map((name) => name + " = " + values[name])),
          (facts.findings || []).length ? list(facts.findings) : null,
        ];
      }
      case "clean_start": {
        const runs = facts.runs || [];
        if (lamp.state === "unchecked") {
          return ["Nicht geprüft: Welche Modellkennung ein Replay-Lauf trägt, steht in `tools/` — " +
            "und das ist neben diesem Host nicht installiert.", runList(runs)];
        }
        if (!runs.length) return ["Noch kein Lauf protokolliert."];
        // What counts as paid is decided by the host, in one place (order 45 §6):
        // a run that never reached a provider is not paid, whatever model id it carries.
        const neverSent = facts.neverSentRuns || 0;
        return [
          lamp.state === "green"
            ? "Keiner der letzten " + runs.length + " Läufe hat einen Provider erreicht: " +
              (runs.length - neverSent) + " Replay-Lauf/-Läufe (" + facts.replayModel + "), " +
              neverSent + " nie hinausgegangen."
            : facts.paidRuns + " der letzten " + runs.length + " Läufe haben einen Provider erreicht.",
          neverSent ? el("div", { class: "leise" }, neverSent + " Lauf/Läufe sind nie hinausgegangen " +
            "(kein Provider konfiguriert oder am Kostendeckel abgewiesen): Sie stehen in runs, zählen " +
            "aber nirgends als bezahlt — nicht hier, nicht im Katalog, nicht am Deckel.") : null,
          runList(runs),
        ];
      }
      default:
        return [JSON.stringify(facts)];
    }
  }

  function runList(runs) {
    return el("ul", {}, runs.map((run) => el("li", {},
      jump("lauf/" + encodeURIComponent(run.runId), run.createdAt),
      " · Modul " + run.module + " · " + run.modelId)));
  }

  async function viewLamps() {
    const data = await api(API.lamps);
    const mark = { green: "✓", red: "✗", attention: "!", unchecked: "?", not_reached: "·" };
    render(
      toolbar("Bevor Geld ausgegeben wird — die sieben Lampen", route),
      el("p", { class: data.firstRed ? "satz" : "satz ruhig" }, data.firstRed
        ? "Lampe " + data.firstRed + " ist rot. Die erste rote Lampe beendet die Liste; " +
          "was danach kommt, wurde nicht geprüft."
        : "Keine Lampe ist rot. „Nicht geprüft“ ist nicht grün."),
      el("ol", { class: "lampen" }, data.lamps.map((lamp) =>
        el("li", { class: "lampe " + lamp.state },
          el("div", { class: "licht", "aria-hidden": "true" }, mark[lamp.state] || "?"),
          el("div", {},
            el("div", { class: "titel" }, lamp.number + ". " + (LAMP_TITLE[lamp.key] || lamp.key)),
            ...lampBody(lamp))))));
  }

  // --- state -------------------------------------------------------------------

  async function viewState() {
    const data = await api(API.state);
    render(
      toolbar("Stand — was `" + data.command + "` meldet", route),
      data.clean
        ? el("p", { class: "satz ruhig" }, "Keine Befunde.")
        : el("p", { class: "satz" },
            "Steht dort ein Befund, ist der nächste Schritt nicht der nächste Schritt."),
      data.findings.length ? el("ul", {}, data.findings.map((line) => el("li", {}, line))) : null,
      el("pre", {}, data.lines.join("\n")),
      data.exitCode ? el("p", { class: "leise" }, "Rückgabewert des Befehls: " + data.exitCode) : null);
  }

  // --- configuration (order 45: set, checked first) ---------------------------------
  //
  // No confirmation dialogue. What protects the host is the checked range: the
  // host judges the value BEFORE it writes, and a refused value changes nothing.

  const NOT_SETTABLE_TEXT = {
    branch_is_switched_in_the_environment: "Den Zweig schaltet die Konsole nicht um. Er steht in der " +
      "Umgebung (TIH_ORACLE_BRANCH), und der Neustart ist die Bremse. Diese Zeile liest der Host nicht.",
    model_id_is_a_key: "Die Modell-ID kommt aus TIH_ORACLE_MODEL oder aus der Ansicht „Schlüssel“ — " +
      "diese Zeile liest der Host nicht. Zwei Felder für eine Modell-ID trägt man zweimal falsch ein.",
    attempts_are_a_constant_of_the_gateway: "Die Zahl der Versuche ist im Code fest (2). Diese Zeile geht " +
      "nur in die Rechnung der Zeitstaffel; ein anderer Wert ließe die Startprüfung mit einer Zahl " +
      "rechnen, die der Host nicht fährt.",
    row_belongs_to_the_symbol_import: "Diese Zeile schreibt der Symbolimport aus der Lieferung; ein von " +
      "Hand gesetzter Wert stünde beim nächsten Import wieder auf dem der Lieferung.",
  };

  const EFFECT_TEXT = {
    per_request: "wirkt sofort — der Host liest diese Zeile bei jeder Anfrage",
    once_per_process: "wirkt nach dem Neustart — der laufende Prozess hat den alten Wert gebunden",
  };

  function refusalNode(error) {
    const details = error instanceof ApiError && error.body && error.body.error
      ? error.body.error.details || {} : {};
    const findings = details.findings || [];
    const known = { row_not_settable_here: "Diese Zeile setzt die Konsole nicht.",
      value_refused: "Abgewiesen — und nichts wurde geschrieben." };
    if (!details.reason || (!known[details.reason] && !findings.length)) {
      return el("div", { class: "abgewiesen" }, explain(error));
    }
    return el("div", { class: "abgewiesen" },
      el("strong", {}, known[details.reason] || "Abgewiesen — und nichts wurde geschrieben."),
      el("ul", {}, findings.map((line) => el("li", {}, NOT_SETTABLE_TEXT[line] || KEY_REFUSAL[line] || line))));
  }

  function verdictLine(check) {
    if (check.accepted) {
      return el("div", { class: "annahme" }, "Würde angenommen · " + (EFFECT_TEXT[check.takesEffect] || ""),
        (check.unresolved || []).length ? el("ul", {}, check.unresolved.map((line) =>
          el("li", {}, "Hält auch danach noch nicht: " + line))) : null);
    }
    return el("div", { class: "abgewiesen" }, "Würde abgewiesen:",
      el("ul", {}, check.reasons.map((line) => el("li", {}, NOT_SETTABLE_TEXT[line] || line))));
  }

  function settingCell(row, reload) {
    if (!row.settable) {
      return el("td", { class: "leise" }, NOT_SETTABLE_TEXT[row.notSettableReason] ||
        "Diese Zeile setzt die Konsole nicht.");
    }
    const input = el("input", { type: "text", class: "wert", autocomplete: "off", spellcheck: "false",
      maxlength: 1000, "aria-label": "neuer Wert für " + row.key });
    input.value = row.value;
    const say = el("div", {});
    const button = el("button", { type: "button", disabled: true }, "Setzen");
    let timer = null;
    // The host is asked before the click: whoever sets one number of the time ladder
    // learns BEFORE the write whether the ladder still holds (order 45 §3).
    input.addEventListener("input", () => {
      button.disabled = input.value === row.value;
      window.clearTimeout(timer);
      if (input.value === row.value) { say.replaceChildren(); return; }
      timer = window.setTimeout(async () => {
        const asked = input.value;
        try {
          const check = await apiPost(API.configurationCheck, { key: row.key, value: asked });
          if (input.value === asked) say.replaceChildren(verdictLine(check));
        } catch (error) { say.replaceChildren(el("div", { class: "abgewiesen" }, explain(error))); }
      }, 250);
    });
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        const done = await apiPost(API.configurationSet, { key: row.key, value: input.value });
        reload("Gesetzt: " + done.key + " = " + done.value + " · " + (EFFECT_TEXT[done.takesEffect] || "") + ".");
      } catch (error) {
        say.replaceChildren(refusalNode(error));
        button.disabled = false;
      }
    });
    return el("td", {}, el("div", { class: "reihe" }, input, button),
      el("div", { class: "leise" }, EFFECT_TEXT[row.takesEffect] || ""), say);
  }

  async function viewConfiguration(_, notice) {
    const data = await api(API.configuration);
    const range = (low, high) => (low === null || high === null ? "—" : "[" + low + ", " + high + "]");
    const deviating = data.rows.filter((row) => row.deviates).length;
    const reload = (message) => viewConfiguration(null, message).catch((error) =>
      render(el("p", { class: "satz" }, explain(error))));
    const missing = el("button", { type: "button" }, "Fehlende Zeilen anlegen");
    missing.addEventListener("click", async () => {
      missing.disabled = true;
      try {
        const done = await apiPost(API.configurationCreateMissing, {});
        reload(done.created.length
          ? done.created.length + " Zeile(n) angelegt: " + done.created.join(", ") + "."
          : "Keine Zeile fehlte; nichts angelegt.");
      } catch (error) { render(el("p", { class: "satz" }, explain(error))); }
    });
    const next = data.nextStart || { holds: true, findings: [] };
    render(
      toolbar("Konfiguration — setzen, mit geprüftem Wertebereich", () => reload(null)),
      notice ? el("p", { class: "satz ruhig" }, notice) : null,
      data.findings.length
        ? [el("p", { class: "satz" }, data.findings.length + " Befund(e):"),
           el("ul", {}, data.findings.map((line) => el("li", {}, line)))]
        : el("p", { class: "satz ruhig" }, "Alle Zeilen liegen in ihrem Wertebereich. " +
            deviating + " von " + data.rows.length + " weichen von ihrer Vorgabe ab (markiert)."),
      next.holds
        ? el("p", { class: "leise" }, "Mit den Zeilen, wie sie jetzt dastehen, startet der Host: Zeitstaffel " +
            "und Dateigrenzen halten — dieselbe Prüfung, die der Start fährt.")
        : [el("p", { class: "satz" }, "Mit den Zeilen, wie sie jetzt dastehen, startet der Host NICHT:"),
           el("ul", {}, next.findings.map((line) => el("li", {}, line)))],
      el("p", { class: "leise" }, "Ein Wert außerhalb seines Bereichs wird abgewiesen, und ein abgewiesener " +
        "Wert verändert nichts. Die fünf Zahlen der Zeitstaffel sind ein Verbund: Abgewiesen wird auch ein " +
        "Wert, mit dem die Staffel nicht mehr hält — in den Worten der Startprüfung. Dasselbe tut " +
        "`python -m tools.datenbank konfiguration-setzen`, nur prüft die Kommandozeile erst nach dem Schreiben."),
      table(["Schlüssel", "Wert", "Vorgabe", "Bereich der Zeile", "Rahmen im Code", "neuer Wert", "wozu"],
        data.rows.map((row) => el("tr", { class: row.deviates ? "abweichend" : null },
          el("td", { class: "mono" }, row.key, el("div", { class: "leise" }, row.valueType)),
          el("td", { class: "mono" }, row.value, row.deviates ? " ◂" : "",
            el("div", { class: "leise" }, row.updatedAt)),
          el("td", { class: "mono leise" }, show(row.default)),
          el("td", { class: "mono" }, range(row.min, row.max)),
          el("td", { class: "mono leise" }, range(row.outerMin, row.outerMax)),
          settingCell(row, reload),
          el("td", { class: "leise" }, show(row.purpose))))),
      el("h2", {}, "Nach einem Update, das eine neue Zeile mitbringt"),
      el("p", {}, "Legt an, was fehlt — mit der Vorgabe, und sonst nichts: Vorhandene Zeilen behalten Wert " +
        "und Grenzen. Das ist `python -m tools.datenbank konfiguration-anlegen`. ",
        el("strong", {}, "Den Befehl, der zusätzlich die Promptdateien zurückspielt, bietet die Konsole " +
          "nicht an: "), "Er machte eine hier nachgezogene Promptfassung still zunichte."),
      el("div", { class: "reihe" }, missing));
  }

  // --- prompts (order 45) -----------------------------------------------------------
  //
  // A row is the COMPLETE text, never a template. A new version is a new row; the
  // way back is one click. Which version runs is said by the host's read check.

  const MODULE_TITLE = { a: "Modul A — Aufgabe (Vision)", b: "Modul B — Solver", c: "Modul C — Reconsult" };

  async function viewPrompts(_, notice) {
    const data = await api(API.prompts);
    const reload = (message) => viewPrompts(null, message).catch((error) =>
      render(el("p", { class: "satz" }, explain(error))));
    const editor = el("textarea", { class: "prompttext", rows: 22, spellcheck: "false",
      maxlength: data.maxCharacters, "aria-label": "Prompttext" });
    const editing = el("p", { class: "leise" }, "Noch keine Fassung geladen — unten eine wählen.");
    const counter = el("span", { class: "leise" }, "");
    const say = el("div", {});
    const save = el("button", { type: "button", disabled: true }, "Als neue Fassung speichern und aktivieren");
    let loaded = null;
    const count = () => {
      counter.textContent = editor.value.length + " / " + data.maxCharacters + " Zeichen";
      save.disabled = !loaded || !editor.value.trim() || editor.value === loaded.text;
    };
    editor.addEventListener("input", count);

    async function load(version) {
      try {
        loaded = await api(fill(API.promptVersion, { promptId: version.promptId, version: version.version }));
        editor.value = loaded.text;
        editing.textContent = "Geladen: " + loaded.promptId + " @ " + loaded.version + " · " + loaded.shortHash +
          " · Gespeichert wird immer als NEUE Fassung von " + loaded.promptId + "; diese bleibt, wie sie ist.";
        // A text field cannot hold every text: browsers turn CRLF into LF. A prompt row is
        // byte-exact, so the difference is said instead of being saved silently.
        say.replaceChildren(editor.value === loaded.text ? "" : el("div", { class: "abgewiesen" },
          "Diese Fassung enthält Zeilenenden (CRLF), die ein Eingabefeld nicht erhält. Wird von hier aus " +
          "gespeichert, trägt die neue Fassung LF — der Text ist dann nicht mehr zeichengleich mit dieser."));
        count();
        editor.focus();
      } catch (error) { say.replaceChildren(el("div", { class: "abgewiesen" }, explain(error))); }
    }

    save.addEventListener("click", async () => {
      save.disabled = true;
      try {
        const done = await apiPost(API.promptNewVersion, { promptId: loaded.promptId, text: editor.value });
        reload(done.inserted
          ? "Fassung " + done.version + " von " + done.promptId + " angelegt und aktiv. Der nächste Lauf benutzt sie."
          : "Kein neuer Eintrag: Der Text ist zeichengleich mit Fassung " + done.version +
            " — sie ist jetzt die aktive.");
      } catch (error) { say.replaceChildren(refusalNode(error)); count(); }
    });

    const activate = (version) => {
      const button = el("button", { type: "button" }, "Aktivieren");
      button.addEventListener("click", async () => {
        button.disabled = true;
        try {
          await apiPost(API.promptActivate, { promptId: version.promptId, version: version.version });
          reload("Aktiv ist jetzt " + version.promptId + " @ " + version.version + ". Der nächste Lauf benutzt sie.");
        } catch (error) { say.replaceChildren(refusalNode(error)); button.disabled = false; }
      });
      return button;
    };

    render(
      toolbar("Prompts — Fassungen, und der Weg zurück", () => reload(null)),
      notice ? el("p", { class: "satz ruhig" }, notice) : null,
      el("p", { class: "leise" }, "Eine Promptzeile ist der vollständige Text, kein Template — Platzhalter " +
        "sind Text. Eine neue Fassung ist eine neue Zeile; keine alte wird überschrieben, damit ein Transkript " +
        "von gestern noch sagt, was lief. Welche Fassung läuft, prüft der Host beim Lesen: genau eine aktive " +
        "Zeile je Modul."),
      data.modules.map((module) => [
        el("h2", {}, MODULE_TITLE[module.module] || module.module),
        module.readCheck.holds
          ? el("p", { class: "satz ruhig" }, "Es läuft " + module.readCheck.promptId + " @ " + module.readCheck.version + ".")
          : el("p", { class: "satz" }, "Die Leseprüfung schlägt an — dieses Modul läuft so nicht: " +
              module.readCheck.finding + " „Aktivieren“ an der gewünschten Fassung stellt genau eine aktive her."),
        table(["Prompt", "Fassung", "angelegt", "aktiv", "Hash", "Zeichen", "", ""],
          module.versions.map((version) => el("tr", { class: version.active ? "markiert" : null },
            el("td", { class: "mono" }, version.promptId),
            el("td", { class: "zahl mono" }, version.version),
            el("td", { class: "leise" }, version.createdAt),
            el("td", {}, version.active ? "● aktiv" : ""),
            el("td", { class: "mono leise" }, version.shortHash),
            el("td", { class: "zahl" }, version.characters),
            el("td", {}, (() => {
              const button = el("button", { type: "button" }, "In das Feld laden");
              button.addEventListener("click", () => load(version));
              return button;
            })()),
            el("td", {}, version.active && module.readCheck.holds ? "" : activate(version))))),
      ]),
      el("h2", {}, "Bearbeiten"),
      editing,
      editor,
      el("div", { class: "reihe" }, save, counter),
      say);
  }

  // --- keys (order 45) ----------------------------------------------------------------
  //
  // Writable, never readable: the value goes out once, in the body of one POST, and
  // comes back as a fingerprint. Nothing here keeps it — no storage, no cookie, and
  // the field is emptied the moment the request has been sent.

  const KEY_TITLE = {
    TIH_ORACLE_API_KEY: "Providerschlüssel",
    TIH_ORACLE_MODEL: "Modell-ID (exakt, nie ein latest-Alias)",
    TIH_AGENT_SECRET: "Agent-Secret — das, was in ElevenLabs steht",
    // Order 54 §3: the tutor's key — conversation token and read-aloud, per instance.
    TIH_ELEVENLABS_API_KEY: "ElevenLabs-Schlüssel — Gesprächstoken und Vorlesen des Tutors",
  };

  const ORIGIN_TEXT = {
    environment: "aus der Umgebung (export)",
    database: "aus der Datenbank dieser Instanz",
    generated: "ERZEUGT — nur für diesen Prozess, niemand außerhalb kennt es",
    none: "keiner",
  };

  const KEY_REFUSAL = {
    key_length_out_of_range: "Die Länge liegt außerhalb des zulässigen Bereichs.",
    key_has_forbidden_characters: "Der Wert enthält ein Leerzeichen, einen Zeilenumbruch oder ein Zeichen " +
      "außerhalb von druckbarem ASCII — meist ein mitkopiertes Zeilenende.",
    model_id_is_an_alias: "Eine Modell-ID muss exakt sein; ein latest-Alias wechselt das Modell, ohne dass " +
      "jemand etwas ändert.",
    unknown_key: "Diesen Schlüssel gibt es nicht.",
  };

  function keyRefusal(error) {
    const details = error instanceof ApiError && error.body && error.body.error
      ? error.body.error.details || {} : {};
    const text = KEY_REFUSAL[details.reason];
    return el("div", { class: "abgewiesen" }, text
      ? "Abgewiesen — und nichts wurde gespeichert. " + text : explain(error));
  }

  // Order 56c: "Die Konsole zeigt stattdessen lesend je Sprache: Stimme, Modell, Quelle
  // (Grundstimme oder Sprachvorgabe), Zeitpunkt des letzten Lesens." Nothing here is typed:
  // voice and model are the agent's, read from ElevenLabs by the host. A page served to a
  // process from before order 56c gets no `voices` and shows nothing in their place.
  const VOICE_SOURCE = {
    base_voice: "Grundstimme",
    language_preset: "Sprachvorgabe",
  };

  const VOICE_FAILURE = {
    credentials_rejected: "ElevenLabs weist den Schlüssel ab.",
    upstream_error: "ElevenLabs antwortet mit einem Fehler — meist stimmt die Agent-ID nicht.",
    upstream_unreachable: "ElevenLabs ist nicht erreichbar.",
    upstream_timeout: "ElevenLabs hat nicht rechtzeitig geantwortet.",
    upstream_malformed: "Die Antwort von ElevenLabs trägt nicht, was das Vorlesen braucht.",
  };

  const VOICE_FINDING = {
    document_is_no_object: "Die Agentenkonfiguration ist kein JSON-Objekt.",
    base_language_missing: "Der Agent nennt keine Grundsprache.",
    base_voice_missing: "Der Agent hat keine Grundstimme.",
    base_model_missing: "Der Agent nennt kein Modell für die Grundstimme.",
    language_presets_unreadable: "Die Sprachvorgaben des Agenten sind nicht lesbar.",
    id_out_of_frame: "Eine Stimmen- oder Modell-ID hat eine Form, die der Host nicht weiterreicht.",
  };

  function readAloudVoices(voices) {
    if (!voices) return null;
    const heading = el("h3", {}, "Vorlesestimme je Sprache — vom Agenten gelesen, hier nicht einstellbar");
    const refresh = voices.refreshSeconds === null || voices.refreshSeconds === undefined ? null
      : el("p", { class: "leise" }, "Der Host merkt sich das Gelesene " + voices.refreshSeconds +
          " Sekunden (Konfigurationszeile ", el("code", {}, voices.refreshRow), ") und liest danach beim " +
          "nächsten Vorlesen neu. Eine Änderung beim Agenten wirkt also ohne Neustart. Wechselt die " +
          "Agent-ID, liest er sofort neu.");
    if (voices.state === "not_configured") {
      return [heading, el("p", { class: "satz" }, "Noch nicht lesbar — es fehlt: ",
        voices.missing.map((name, index) => [index ? ", " : "", el("code", {}, name)]), "."), refresh];
    }
    if (voices.state === "row_unreadable") {
      return [heading, el("p", { class: "satz" }, "Nicht lesbar: " + show(voices.finding))];
    }
    if (voices.state === "failed") {
      return [heading, el("p", { class: "satz" }, "Der Agent ließ sich nicht lesen — das Vorlesen antwortet " +
        "so lange mit einem Fehler, und der Host erfindet keine Stimme. ",
        VOICE_FAILURE[voices.reason] || voices.reason,
        voices.upstreamStatus ? " (Status " + voices.upstreamStatus + ")" : "",
        voices.finding ? " " + (VOICE_FINDING[voices.finding] || voices.finding) : ""), refresh];
    }
    const hints = voices.languages.filter((voice) => !voice.ownVoice);
    return [heading,
      table(["Sprache", "Stimme", "Modell", "Quelle"],
        voices.languages.map((voice) => el("tr", {},
          el("td", {}, el("code", {}, voice.language), voice.baseLanguage ? " (Grundsprache)" : ""),
          el("td", { class: "mono" }, voice.voiceId),
          el("td", { class: "mono" }, voice.modelId),
          el("td", {}, VOICE_SOURCE[voice.source] || voice.source)))),
      hints.map((voice) => el("p", { class: "satz" }, voice.language +
        ": keine eigene Stimme beim Agenten — es spricht die Grundstimme.")),
      el("p", { class: "leise" }, "Zuletzt beim Agenten gelesen: " + show(voices.readAt) + "."),
      refresh,
      el("p", { class: "leise" }, "Eine neue Sprache entsteht, indem beim Agenten in ElevenLabs eine " +
        "Sprachvorgabe mit Stimme angelegt wird. Der Vorleseknopf spricht in der Sprache der Sitzung; " +
        "eine Sprache, die der Agent nicht hat, weist der Host ab."),
      // Found with Lino's key on 2026-10-11: it could read the agent and was refused the speech.
      el("p", { class: "leise" }, "Diese Tabelle zeigt, dass der Schlüssel den Agenten lesen darf — nicht, " +
        "dass er vorlesen darf. Fehlt ihm bei ElevenLabs die Berechtigung text_to_speech, antwortet " +
        "POST /api/tutor/tts mit credentials_rejected (Status 401), und in der Logzeile steht tutor_speech.")];
  }

  // Order 54 §3: "Die Konsole zeigt, ob Schlüssel und Agent-ID gesetzt sind und woher sie kommen."
  // The key is shown by origin only; the agent id is a configuration row and no secret.
  function tutorAccessBox(access) {
    if (!access) return null;
    const key = access.key;
    const agent = access.agentId;
    const keyText = key.set
      ? "gesetzt — " + (ORIGIN_TEXT[key.origin] || key.origin)
      : "nicht gesetzt — der laufende Prozess hat keinen (Karte unten; wirkt nach dem nächsten Start)";
    const after = key.afterRestart === "none" ? "keiner" : (ORIGIN_TEXT[key.afterRestart] || key.afterRestart);
    const agentText = agent.finding ? "nicht lesbar: " + agent.finding
      : agent.set ? ["gesetzt: ", el("code", {}, agent.value)] : "nicht gesetzt";
    return el("section", { class: "kasten" },
      el("h2", {}, "Tutor-Zugang (ElevenLabs) — Gesprächstoken und Vorlesen"),
      el("table", {}, el("tbody", {},
        el("tr", {}, el("th", {}, "Schlüssel " + key.name),
          el("td", {}, keyText, el("div", { class: "leise" }, "Nach dem nächsten Start gilt: " + after))),
        el("tr", {}, el("th", {}, "Agent-ID"),
          el("td", {}, agentText, el("div", { class: "leise" }, "aus der Konfigurationszeile ",
            el("code", {}, agent.row), " dieser Instanz (Ansicht „Konfiguration“) — wirkt bei der nächsten Anfrage"))))),
      el("p", { class: "leise" }, "Fehlt eins von beiden, antwortet GET /api/tutor/token mit einer Ablehnung, " +
        "die nur die Namen nennt. Der Schlüssel verlässt den Host nie; der Browser bekommt nur das kurzlebige Token."),
      readAloudVoices(access.voices));
  }

  async function viewKeys(_, notice) {
    const data = await api(API.keys);
    const reload = (message) => viewKeys(null, message).catch((error) =>
      render(el("p", { class: "satz" }, explain(error))));
    const mark = (print) => (print ? el("code", {}, "sha256:" + print) : "—");

    const card = (key) => {
      const field = el("input", { type: "password", class: "breit", autocomplete: "off",
        spellcheck: "false", maxlength: 600, "aria-label": "neuer Wert für " + key.name });
      const say = el("div", {});
      const enter = el("button", { type: "button", disabled: true }, "Eintragen");
      field.addEventListener("input", () => { enter.disabled = !field.value; });
      enter.addEventListener("click", async () => {
        const value = field.value;
        field.value = "";
        enter.disabled = true;
        try {
          const done = await apiPost(API.keySet, { name: key.name, value });
          reload(done.name + " ist eingetragen (sha256:" + done.fingerprint + "). Er wirkt nach dem Neustart" +
            " — und nur, wo die Umgebung keinen Wert trägt.");
        } catch (error) { say.replaceChildren(keyRefusal(error)); }
      });
      const remove = el("button", { type: "button" }, "Aus der Datenbank entfernen");
      remove.addEventListener("click", async () => {
        remove.disabled = true;
        try {
          await apiPost(API.keyRemove, { name: key.name });
          reload(key.name + " steht nicht mehr in der Datenbank.");
        } catch (error) { say.replaceChildren(keyRefusal(error)); remove.disabled = false; }
      });
      const wins = key.afterRestart === "environment"
        ? "die Umgebung" + (key.database.stored ? " — der Wert in der Datenbank bleibt liegen und gilt NICHT" : "")
        : key.afterRestart === "database" ? "die Datenbank" : "keiner von beiden";
      return el("section", { class: "kasten" },
        el("h2", {}, KEY_TITLE[key.name] || key.name, " ", el("code", {}, key.name)),
        el("table", {}, el("tbody", {},
          el("tr", {}, el("th", {}, "Der laufende Prozess benutzt"),
            el("td", {}, ORIGIN_TEXT[key.running.origin] || key.running.origin, " ", mark(key.running.fingerprint))),
          el("tr", {}, el("th", {}, "In der Umgebung"),
            el("td", {}, key.environment.set ? "gesetzt " : "nicht gesetzt ", mark(key.environment.fingerprint))),
          el("tr", {}, el("th", {}, "In der Datenbank"),
            el("td", {}, key.database.stored ? "hinterlegt seit " + key.database.updatedAt + " " : "nichts hinterlegt ",
              mark(key.database.fingerprint))),
          el("tr", {}, el("th", {}, "Nach dem nächsten Start gilt"), el("td", {}, wins)))),
        el("div", { class: "reihe" }, field, enter, key.database.stored ? remove : null),
        el("p", { class: "leise" }, "Zulässig: " + key.minimumLength + " bis " + key.maximumLength +
          " Zeichen, druckbares ASCII ohne Leerzeichen."),
        say);
    };

    render(
      toolbar("Schlüssel — eintragen, nie wieder lesen", () => reload(null)),
      notice ? el("p", { class: "satz ruhig" }, notice) : null,
      tutorAccessBox(data.tutorAccess),
      el("p", { class: "satz" }, "Die Umgebung schlägt die Datenbank: Wo ein export steht, gewinnt er. " +
        "Ein hier eingetragener Wert wirkt erst nach dem nächsten Start."),
      el("p", { class: "leise" }, "Die Konsole zeigt keinen Wert — nicht ganz, nicht gekürzt —, sondern seinen " +
        "Fingerabdruck und woher er kommt. Vergleichen, ohne ihn jemandem zu zeigen:"),
      el("pre", {}, 'printf %s "$WERT" | shasum -a 256 | cut -c1-12'),
      el("p", { class: "leise" }, "In production muss das Agent-Secret weiterhin in der Umgebung stehen; ein " +
        "hinterlegtes ersetzt den Startabbruch dort nicht. Die Datenbankdatei muss privat sein " +
        "(chmod 600): Eine Datei, die jeder auf diesem Rechner lesen kann, verweigert der Host beim Start."),
      el("div", { class: "werkbank" }, data.keys.map(card)));
  }

  // --- catalog -------------------------------------------------------------------

  // Order 46 §3: a curated version has no run. Where a run would stand, the page
  // says so — never an empty cost column, which would make a typed solution look
  // like a model run that cost nothing.
  const HAND_MAINTAINED = "hand_maintained_no_run";
  const HAND_MAINTAINED_TEXT = "handgepflegt, kein Lauf";
  const ORIGIN_LABEL = {
    curated: "kuratiert", reconsult: "Modellrevision", solver: "Modelllösung", agent: "Oracle-Agent",
  };
  // Order W1-02: a version the oracle sub-agent saved. Its run took place on the
  // agent platform — there is no run in this host to point at.
  const SAVED_BY_AGENT = "saved_by_agent_no_run";
  const SAVED_BY_AGENT_TEXT = "saved by the oracle sub-agent, no run in this host";
  // Order 54 §1: a sheet that came in as Markdown — module A never read a file.
  const FROM_MARKDOWN = "from_markdown_no_run";
  const FROM_MARKDOWN_TEXT = "aus Markdown angelegt, kein Lauf";
  // How a sheet came in (exercises.origin, migration step 8).
  const SHEET_ORIGIN_LABEL = { upload: "hochgeladen", curated: "kuratiert", markdown: "Markdown" };

  function costCell(costs, costNote) {
    if (costNote === FROM_MARKDOWN) return FROM_MARKDOWN_TEXT;
    if (costNote === SAVED_BY_AGENT) return SAVED_BY_AGENT_TEXT;
    return costNote === HAND_MAINTAINED ? HAND_MAINTAINED_TEXT : tokens(costs);
  }

  function versionLabel(version) {
    const label = (ORIGIN_LABEL[version.origin] || version.origin) + " (v" + version.version + ")";
    if (version.run === HAND_MAINTAINED) return el("span", { class: "kuratiert" }, label);
    if (version.run === SAVED_BY_AGENT) return el("span", {}, label + " — " + SAVED_BY_AGENT_TEXT);
    if (version.run === "run" && version.requestId) {
      return el("span", {}, label + " ← ",
        jump("suche/" + encodeURIComponent(version.requestId), version.requestId));
    }
    if (version.run === "run") {
      return el("span", {}, label + " ← ", jump("lauf/" + encodeURIComponent(version.runId), "Lauf"));
    }
    return el("span", {}, label + " (Lauf nicht verzeichnet — Zeile von vor Auftrag 46)");
  }

  function versionChain(sub) {
    if (!sub.versions.length) return "keine Fassung";
    const parts = [];
    sub.versions.forEach((version, index) => {
      if (index) parts.push(" · ");
      parts.push(versionLabel(version));
    });
    parts.push("  ← v" + sub.versions[sub.versions.length - 1].version + " gilt  ");
    parts.push(jump("fassungen/" + encodeURIComponent(sub.subexerciseId), "Fassungen ansehen"));
    return parts;
  }

  function latchNote(sub) {
    if (!sub.symbolClassesLocked && !(sub.refusedByLatch || []).length) return null;
    const refused = (sub.refusedByLatch || []).flatMap((entry) => entry.refused);
    return el("div", { class: "riegel" },
      sub.symbolClassesLocked ? "Symbolvorrat vom Betreiber beschnitten (Riegel an)" : "Riegel aus",
      refused.length ? " — abgewiesen: " + refused.join(", ") : "");
  }

  function sheetNode(sheet, marked) {
    const solved = sheet.subexercises.filter((sub) => sub.state === "GELOEST").length;
    return el("section", { class: "blatt" + (marked && marked.sheet === sheet.exerciseId ? " markiert" : "") },
      el("div", { class: "kopfzeile" },
        el("strong", {}, sheet.sourceFile),
        jump("blatt/" + encodeURIComponent(sheet.exerciseId), sheet.exerciseId),
        el("span", { class: "leise" }, sheet.createdAt),
        el("span", {}, solved + "/" + sheet.subexercises.length + " Teilaufgabe(n) gelöst"),
        sheet.isSample ? el("span", { class: "marke" }, "Beispieldaten") : null,
        sheet.curated ? el("span", { class: "marke kuratiert" }, "kuratiert") : null,
        el("span", { class: "leise" }, "Herkunft: " + (SHEET_ORIGIN_LABEL[sheet.origin] || sheet.origin))),
      el("div", { class: "kosten" }, "Blatt selbst (Modul A) — " + costCell(sheet.costs, sheet.costNote)),
      table(["Teilaufgabe", "", "Zustand", "Fassungen", "Kosten je Modul (Tokens)"],
        sheet.subexercises.map((sub) => el("tr",
          { class: marked && marked.subexercise === sub.subexerciseId ? "markiert" : null },
          el("td", {}, jump("teilaufgabe/" + encodeURIComponent(sub.subexerciseId), sub.subexerciseId)),
          el("td", {}, sub.label),
          el("td", { class: "zustand " + sub.state }, sub.state),
          el("td", {}, versionChain(sub), latchNote(sub)),
          el("td", { class: "leise" }, costCell(sub.costs, sub.costNote))))));
  }

  // Costs are tokens per module (order 44 §5g). The host keeps no price list,
  // and the console invents none: what is added up here is what `runs.usage` says.
  function tokenTotals(data) {
    const totals = {};
    const add = (costs) => {
      for (const [module, entry] of Object.entries(costs || {})) {
        const sum = totals[module] || (totals[module] =
          { paidRuns: 0, failedRuns: 0, unpaidRuns: 0, inputTokens: 0, outputTokens: 0, runsWithoutUsage: 0 });
        for (const name of Object.keys(sum)) sum[name] += entry[name] || 0;
      }
    };
    for (const sheet of data.sheets) {
      add(sheet.costs);
      for (const sub of sheet.subexercises) add(sub.costs);
    }
    add(data.unattributed);
    const modules = Object.keys(totals).sort();
    if (!modules.length) return el("p", { class: "leise" }, "Noch kein Lauf — keine Kosten.");
    return table(["Modul", "bezahlte Läufe", "davon gescheitert", "nie hinausgegangen", "Tokens ein",
      "Tokens aus", "Läufe ohne Angabe"],
      modules.map((module) => el("tr", {},
        el("td", {}, module.toUpperCase()),
        el("td", { class: "zahl" }, totals[module].paidRuns),
        el("td", { class: "zahl" }, totals[module].failedRuns),
        el("td", { class: "zahl" }, totals[module].unpaidRuns),
        el("td", { class: "zahl" }, totals[module].inputTokens),
        el("td", { class: "zahl" }, totals[module].outputTokens),
        el("td", { class: "zahl" }, totals[module].runsWithoutUsage))));
  }

  async function viewCatalog() {
    const data = await api(API.catalog, { limit: CATALOG_LIMIT });
    render(
      toolbar("Katalog — Blätter, die jüngsten zuerst", route),
      el("p", { class: "leise" }, "Kosten sind Tokens aus runs.usage. Einen Preis führt der Host " +
        "nicht, und einen Lösungstext gibt der Katalog nicht aus."),
      el("h2", {}, "Was die gezeigten Blätter gekostet haben — in Tokens, je Modul"),
      tokenTotals(data),
      el("h2", {}, "Blätter"),
      data.sheets.length ? data.sheets.map((sheet) => sheetNode(sheet, null))
        : el("p", {}, "Keine Aufgaben angelegt."),
      el("h2", {}, "Läufe, die an keinem Blatt hängen"),
      el("p", { class: "leise" }, tokens(data.unattributed)));
  }

  async function viewSheet(exerciseId) {
    const [catalog, own] = await Promise.all([
      api(API.catalog, { limit: CATALOG_LIMIT }),
      api(fill(API.sheetRuns, { exerciseId })),
    ]);
    const sheet = catalog.sheets.find((entry) => entry.exerciseId === exerciseId);
    render(
      toolbar("Blatt " + exerciseId, route, jump("katalog", "← zum Katalog")),
      sheet ? sheetNode(sheet, { sheet: exerciseId })
        : el("p", { class: "satz" }, "Dieses Blatt steht nicht unter den jüngsten " +
            CATALOG_LIMIT + " des Katalogs (oder es gibt es nicht mehr)."),
      el("h2", {}, "Läufe am Blatt selbst"),
      runsTable(own.runs));
  }

  async function viewSubexercise(subexerciseId) {
    const [data, catalog] = await Promise.all([
      api(fill(API.subexerciseRuns, { subexerciseId })),
      api(API.catalog, { limit: CATALOG_LIMIT }),
    ]);
    const sheet = catalog.sheets.find((entry) =>
      entry.subexercises.some((sub) => sub.subexerciseId === subexerciseId));
    render(
      toolbar("Teilaufgabe " + subexerciseId, route,
        sheet ? jump("blatt/" + encodeURIComponent(sheet.exerciseId), "← zum Blatt " + sheet.exerciseId)
          : null),
      sheet ? sheetNode(sheet, { subexercise: subexerciseId }) : null,
      el("h2", {}, "Läufe dieser Teilaufgabe — der Klick führt zum Transkript"),
      runsTable(data.runs));
  }

  // --- runs and transcripts ----------------------------------------------------------

  function runsTable(runs) {
    if (!runs.length) return el("p", { class: "leise" }, "Keine Läufe.");
    return table(["Zeitpunkt", "Modul", "Modell", "Prompt", "request_id", "Blatt", "Teilaufgabe",
      "Tokens in / out", "Dauer", "Ergebnis"],
      runs.map((run) => el("tr", {},
        el("td", {}, jump("lauf/" + encodeURIComponent(run.runId), run.createdAt)),
        el("td", {}, run.module),
        el("td", { class: "mono" }, run.modelId),
        el("td", { class: "mono" }, run.promptId + "@" + show(run.promptVersion)),
        el("td", { class: "mono" }, run.requestId
          ? jump("suche/" + encodeURIComponent(run.requestId), run.requestId) : "(none)"),
        el("td", { class: "mono" }, run.exerciseId
          ? jump("blatt/" + encodeURIComponent(run.exerciseId), run.exerciseId) : "(none)"),
        el("td", { class: "mono" }, run.subexerciseId
          ? jump("teilaufgabe/" + encodeURIComponent(run.subexerciseId), run.subexerciseId) : "(none)"),
        el("td", { class: "zahl" }, show(run.inputTokens) + " / " + show(run.outputTokens)),
        el("td", { class: "zahl" }, Math.round(run.durationMs) + " ms"),
        el("td", {}, run.error ? "FEHLER " + run.error : "parsed=" + show(run.parsedOk)))));
  }

  async function viewRuns(requestId) {
    const module = new URLSearchParams(window.location.hash.split("?")[1] || "").get("modul");
    const data = await api(API.runs, { limit: 50, module, requestId });
    const filter = el("span", {}, "Modul: ", ["", "a", "b", "c"].map((name) => el("a", {
      class: "sprung", href: "#" + (requestId ? "suche/" + encodeURIComponent(requestId) : "laeufe") +
        (name ? "?modul=" + name : ""),
    }, name ? " " + name + " " : " alle ")));
    render(
      toolbar(requestId ? "Läufe der Anfrage " + requestId : "Die letzten Läufe", route, filter),
      requestId ? el("p", { class: "leise" },
        "Eine Zeile je Versuch. Die Kennung ist eine Suchhilfe, keine Identität: Ein Aufrufer kann " +
        "seine eigene x-request-id schicken. Läufe der Einzellauf-CLI tragen keine.") : null,
      requestId && !data.runs.length
        ? el("p", { class: "satz" }, "Kein Lauf trägt request_id " + requestId + ".") : null,
      runsTable(data.runs));
  }

  async function viewTranscript(runId) {
    const run = await api(fill(API.transcript, { runId }));
    const fact = (name, value) => el("tr", {}, el("th", {}, name), el("td", { class: "mono" }, value));
    render(
      toolbar("Transkript " + run.runId, route, jump("laeufe", "← zu den Läufen")),
      el("p", { class: "satz" }, "Dieses Transkript enthält die Lösung im Klartext."),
      el("table", {}, el("tbody", {},
        fact("Zeitpunkt", run.createdAt),
        fact("Modul", run.module),
        fact("Modell", run.modelId),
        fact("Prompt-Fassung", run.promptId + "@" + show(run.promptVersion)),
        fact("Prompt-Hash", run.promptHash),
        fact("Dauer", Math.round(run.durationMs) + " ms"),
        fact("Tokens (Kosten)", "in " + show(run.inputTokens) + " / out " + show(run.outputTokens)),
        fact("Fehler", show(run.error)),
        fact("parsed", show(run.parsedOk)),
        fact("request_id → Logzeilen", run.requestId
          ? jump("suche/" + encodeURIComponent(run.requestId), run.requestId) : "(none)"),
        fact("Blatt", run.exerciseId
          ? jump("blatt/" + encodeURIComponent(run.exerciseId), run.exerciseId) : "(none)"),
        fact("Teilaufgabe", run.subexerciseId
          ? jump("teilaufgabe/" + encodeURIComponent(run.subexerciseId), run.subexerciseId) : "(none)"),
        fact("Lösungsfassung", show(run.solutionId)),
        fact("Nutzer", show(run.userId)))),
      run.notes.length ? [el("h2", {}, "Beobachtungen"),
        el("ul", {}, run.notes.map((note) => el("li", {}, note)))] : null,
      el("h2", {}, "Anfrageblöcke"),
      run.requestBlocks.map((block, index) => el("pre", {}, "[" + (index + 1) + "] " + block)),
      el("h2", {}, "Rohantwort"),
      el("pre", {}, run.rawResponse === null ? "(keine)" : JSON.stringify(run.rawResponse, null, 2)));
  }

  // --- the workshop (order 44) ---------------------------------------------------------
  //
  // Every verdict comes from the host and stands NEXT TO the raw exchanges it was
  // derived from. Nothing here decides whether a probe is green.

  const VERDICT_WORD = { green: "GRÜN", red: "ROT", incomplete: "UNVOLLSTÄNDIG" };

  const DIAGNOSIS = {
    points_at_client_realm:
      "Der Tunnel zeigt auf den Client-Realm (den inneren Port statt TIH_PUBLIC_PORT): Ein Pfad, den " +
      "es von außen nicht geben darf, hat geantwortet. Hier abbrechen, den Tunnel umstellen, von vorn " +
      "(docs/betrieb.md §6 Punkt 5, §4.2).",
    agent_routes_do_not_answer:
      "Die Adresse erreicht einen Host, aber die Agent-Routen antworten dort nicht mit 200: Sie zeigt " +
      "nicht auf den äußeren Port dieses Hosts (sondern etwa auf den Admin-Port), oder das Secret dort " +
      "ist ein anderes. Den Tunnel prüfen, von vorn.",
    no_host_behind_the_address:
      "Hinter dieser Adresse antwortet kein Host wie dieser: Die Antwort trägt die mitgeschickte " +
      "x-request-id nicht zurück. Das ist die Fehlerseite eines Proxys, eine geparkte Domain oder ein " +
      "Tunnel ohne Host dahinter.",
    unreachable: "Die Adresse ist nicht erreichbar. Läuft der Tunnel? Läuft der Host über `python -m app.server`?",
  };

  const FINDING = {
    unexpected_status: "anderer Statuscode als erwartet",
    not_answered_by_a_host: "die Antwort trägt die mitgeschickte x-request-id nicht zurück",
    not_the_rejection_envelope: "der Körper ist nicht der Umschlag 404 / not_found",
    cors_header_present: "Kopfzeile access-control-allow-origin VORHANDEN",
    rejection_leaks: "die Ablehnung nennt einen Pfad, einen Modulnamen oder einen Stacktrace",
    unexpected_answer_state: "das Feld status im Körper ist keiner der bekannten Zustände",
    slower_than_the_tool_window: "langsamer als response_timeout_secs — ElevenLabs hätte abgebrochen",
    body_truncated: "der Körper war zu groß und ist gekürzt gezeigt",
    nothing_to_compare_with: "der Vergleichspfad hat nicht geantwortet",
    differs_from_unknown_path: "NICHT dieselbe Antwort wie auf einen Pfad, den es nirgends gibt",
    unreachable: "nicht erreichbar",
    no_response_shown: "keine Antwort gezeigt",
    run_failed: "der Lauf ist gescheitert",
    nothing_parsed: "es gibt kein geparstes Ergebnis",
  };

  const STAGE_TITLE = {
    outside_learns_nothing: "1 · Ohne Secret: verrät die Adresse etwas, geht der Upload? (§6 Punkt 4 und 5)",
    client_realm_absent: "2 · Mit Secret: der Client-Realm ist nicht vorhanden (§4.4)",
    agent_routes_answer: "3 · Mit Secret: die zwei Agent-Routen antworten (§4.3)",
  };

  const LOCKED = {
    would_start_solve_run: "Nicht gesendet: Diese Teilaufgabe hat keine Lösung — der Aufruf würde einen " +
      "Solve starten. Das geht nur unten, mit Bestätigung.",
    would_start_reconsult_run: "Nicht gesendet: Diese Teilaufgabe hat eine Lösung — POST /reconsult würde " +
      "einen Modul-C-Lauf starten. Das geht nur unten, mit Bestätigung.",
  };

  function verdictNode(verdict, extra) {
    const findings = verdict.findings || [];
    const unchecked = verdict.unchecked || [];
    return el("div", { class: "urteil " + verdict.state },
      el("div", { class: "wort" }, VERDICT_WORD[verdict.state] || verdict.state),
      verdict.state === "incomplete"
        ? el("div", {}, "Nicht geprüft ist nicht grün.") : null,
      verdict.diagnosis ? el("div", { class: "abbruch" }, DIAGNOSIS[verdict.diagnosis] || verdict.diagnosis) : null,
      verdict.firstRed ? el("div", {}, "Die erste rote Stufe beendet die Liste: " +
        (STAGE_TITLE[verdict.firstRed] || verdict.firstRed) + ". Was danach kommt, wurde nicht gesendet.") : null,
      findings.length ? el("ul", {}, findings.map((finding) =>
        el("li", {}, finding.exchange + ": " + (FINDING[finding.code] || finding.code)))) : null,
      unchecked.length ? el("ul", {}, unchecked.map((item) =>
        el("li", {}, item.exchange + ": nicht geprüft (" + item.state + ")"))) : null,
      extra || null,
      el("div", { class: "leise" }, "Das Urteil ist aus den Rohantworten darunter abgeleitet — und aus nichts sonst."));
  }

  function headerLines(headers) {
    return Object.keys(headers || {}).sort().map((name) => name + ": " + headers[name]).join("\n") || "(keine)";
  }

  function exchangeNode(exchange, verdict) {
    const response = exchange.response;
    const bad = (verdict.findings || []).some((finding) => finding.exchange === exchange.label);
    const head = [
      el("strong", {}, exchange.label),
      el("span", { class: "mono" }, exchange.request.method + " " + exchange.request.url),
      response ? el("span", { class: "status" }, "→ " + response.status) : null,
      exchange.durationMs !== null && exchange.durationMs !== undefined
        ? el("span", { class: "leise" }, exchange.durationMs + " ms") : null,
      el("span", { class: "leise" }, exchange.manual),
    ];
    if (exchange.state !== "sent") {
      const why = exchange.state === "locked" ? (LOCKED[exchange.reason] || exchange.reason)
        : exchange.state === "skipped" ? "Nicht gesendet: eine Stufe davor ist rot, oder die Adresse antwortet nicht."
        : "Nicht erreichbar (" + show(exchange.transportError) + ").";
      return el("details", { class: "austausch ungesendet" + (bad ? " befund" : ""), open: true },
        el("summary", {}, ...head), el("div", { class: "roh" }, el("div", {}, why)));
    }
    return el("details", { class: "austausch" + (bad ? " befund" : ""), open: bad },
      el("summary", {}, ...head),
      el("div", { class: "roh" },
        el("div", {}, el("h3", {}, "Gesendet — Kopfzeilen (das Secret ist geschwärzt)"),
          el("pre", {}, headerLines(exchange.request.headers) +
            (exchange.request.body ? "\n\n" + exchange.request.body : ""))),
        el("div", {}, el("h3", {}, "Erwartet"), el("pre", {}, JSON.stringify(exchange.expect, null, 2))),
        el("div", {}, el("h3", {}, "Antwort — Status und Kopfzeilen"),
          el("pre", {}, response.status + "\n" + headerLines(response.headers))),
        el("div", {}, el("h3", {}, "Antwort — Körper, Zeichen für Zeichen"),
          el("pre", {}, response.body === "" ? "(leer)" : response.body))));
  }

  function causedRuns(result) {
    if (!result.runs) return null;
    return [
      el("h2", {}, "Was dieser Aufruf in runs hinterlassen hat"),
      result.capHit ? el("p", { class: "satz" }, "Der Kostendeckel hat gegriffen: " + result.capHit +
        " — dieselben Worte stehen in runs.error und in der Logzeile (event oracle_solve / " +
        "oracle_reconsult, Feld reason). Der Deckel der Werkstatt ist der des Betriebs.") : null,
      runsTable(result.runs),
    ];
  }

  function resultNode(result) {
    if (result.probe === "single_run") {
      return [
        verdictNode(result.verdict, el("div", {}, "Zweig dieses Laufs: " + result.runBranch +
          " (Host: " + result.hostBranch + ") · Tokens ein " + show(result.inputTokens) + " / aus " +
          show(result.outputTokens) + " · " + result.durationMs + " ms")),
        el("p", { class: "mono leise" }, result.command),
        el("pre", {}, result.lines.join("\n")),
        causedRuns(result),
      ];
    }
    if (result.stages) {
      return [
        verdictNode(result.verdict),
        result.stages.map((stage) => [
          el("h2", {}, STAGE_TITLE[stage.stage] || stage.stage),
          verdictNode(stage.verdict),
          stage.exchanges.map((exchange) => exchangeNode(exchange, stage.verdict)),
        ]),
      ];
    }
    return [
      verdictNode(result.verdict),
      result.exchanges.map((exchange) => exchangeNode(exchange, result.verdict)),
      causedRuns(result),
    ];
  }

  async function viewWorkshop() {
    const catalog = await api(API.catalog, { limit: CATALOG_LIMIT });
    const paid = overview && overview.costsMoney;
    const outer = overview && overview.listeners.outer;
    const subs = catalog.sheets.flatMap((sheet) => sheet.subexercises.map((sub) =>
      ({ id: sub.subexerciseId, state: sub.state, sheet: sheet.sourceFile, sample: sheet.isSample })));
    const out = el("div", {});
    const say = (...nodes) => { out.replaceChildren(...nodes.flat(Infinity).filter(Boolean)); };

    const address = el("input", { type: "text", class: "breit", id: "adresse", maxlength: 300,
      autocomplete: "off", spellcheck: "false", placeholder: "öffentliche Adresse aus Schritt 4.2" });
    address.value = publicAddress;
    address.addEventListener("input", () => { publicAddress = address.value.trim(); });
    const useListener = el("input", { type: "radio", name: "ziel", value: "listener", checked: true });
    const usePublic = el("input", { type: "radio", name: "ziel", value: "public" });
    const target = () => (usePublic.checked
      ? { target: "public", publicAddress } : { target: "listener" });

    const picker = el("select", { id: "teilaufgabe-wahl" }, subs.map((sub) =>
      el("option", { value: sub.id }, sub.id + " — " + sub.state + " — " + sub.sheet +
        (sub.sample ? " (Beispieldaten)" : ""))));
    const chosen = () => subs.find((sub) => sub.id === picker.value) || null;

    async function run(button, path, body) {
      button.disabled = true;
      say(el("p", { class: "leise" }, "Läuft …"));
      try { say(resultNode(await apiPost(path, body))); } catch (error) { say(el("p", { class: "satz" }, explain(error))); }
      button.disabled = false;
    }
    const action = (label, path, body, cls) => {
      const button = el("button", { type: "button", class: cls || null }, label);
      button.addEventListener("click", () => run(button, path, body()));
      return button;
    };

    // The confirmed way: a sentence that says what happens, and a field in which
    // the id has to be typed. A click alone starts nothing.
    const paidBox = el("div", {});
    function renderPaidBox() {
      const sub = chosen();
      if (!sub) { paidBox.replaceChildren(); return; }
      const blocked = sub.state === "blockiert";
      const solved = sub.state === "GELOEST";
      if (blocked) {
        paidBox.replaceChildren(el("p", { class: "leise" }, sub.id + " ist blockiert (Unklarheit auf dem Blatt): " +
          "Weder get_solution noch reconsult starten hier einen Lauf. Beide gehören zur kostenlosen Probe oben."));
        return;
      }
      const confirm = el("input", { type: "text", autocomplete: "off", spellcheck: "false",
        placeholder: "Kennung der Teilaufgabe tippen", maxlength: 200 });
      const start = el("button", { type: "button", class: "scharf", disabled: true },
        solved ? "Reconsult starten" : "Solve starten");
      confirm.addEventListener("input", () => { start.disabled = confirm.value !== sub.id; });
      start.addEventListener("click", () => run(start, solved ? API.startReconsult : API.startSolve,
        { ...target(), subexerciseId: sub.id, confirmation: confirm.value }));
      paidBox.replaceChildren(
        el("p", { class: "warnung" }, solved
          ? "Dieser Aufruf startet einen bezahlten Modul-C-Lauf (Reconsult)."
          : "Dieser Aufruf startet einen bezahlten Solve."),
        el("p", {}, paid
          ? "Der Host läuft im Zweig „" + overview.oracleBranch + "“: KOSTET GELD. Er hinterlässt eine runs-Zeile" +
            (solved ? " und, wenn Modul C die Lösung ändert, eine neue Fassung." : " und eine Lösungsfassung.")
          : "Der Host läuft im Zweig „replay“: Es kostet nichts — und beweist auch nichts über einen echten " +
            "Lauf. Der Aufruf endet in „failed“ und hinterlässt eine runs-Zeile, die nirgends als bezahlt " +
            "zählt — nicht am Kostendeckel, nicht an Lampe 7, nicht im Katalog: Sie hat keinen Provider " +
            "erreicht. Den Zweig schaltet die Konsole nicht um: Er steht in der Umgebung " +
            "(TIH_ORACLE_BRANCH), und der Neustart ist die Bremse."),
        el("p", {}, solved
          ? sub.id + " hat eine Lösung: get_solution gibt sie kostenlos heraus — POST /reconsult aus " +
            "Nachweis 1 (§4.3) ist dagegen ein echter Lauf. Frage: „Stimmt mein dritter Schritt?“"
          : sub.id + " hat keine Lösung: GET /get-solution/" + sub.id + " erzeugt jetzt eine."),
        el("div", { class: "reihe" }, el("label", {}, "Zur Bestätigung ", el("code", {}, sub.id), " tippen:"),
          confirm, start));
    }
    picker.addEventListener("change", renderPaidBox);
    renderPaidBox();

    render(
      toolbar("Werkstatt — ausführen, was die Anleitung ausführt", route),
      el("p", { class: paid ? "satz" : "satz ruhig" }, paid
        ? "Zweig „" + overview.oracleBranch + "“: KOSTET GELD. Die Proben in den ersten zwei Kästen starten " +
          "trotzdem keinen Lauf — was einen starten würde, senden sie nicht."
        : "Zweig „replay“: kostenlos. Grün heißt hier: Der Weg steht. Über einen echten Providerlauf sagt es nichts."),
      el("div", { class: "werkbank" },
        el("section", { class: "kasten" },
          el("h2", {}, "Wohin die Probe geht"),
          el("div", { class: "reihe" },
            el("label", {}, useListener, "äußerer Listener dieses Hosts (" + (outer || "keiner — TIH_PUBLIC_PORT fehlt") + ")"),
            el("label", {}, usePublic, "öffentliche Adresse:"), address),
          el("p", { class: "leise" }, "Der Listener beweist: das Tor dieses Hosts hält. Die öffentliche Adresse " +
            "beweist: der Tunnel zeigt auf den richtigen Port — und das ist der Satz, an dem Gate L scheitert, " +
            "wenn er nicht stimmt. Das Secret legt der Host selbst an die Anfrage; die Konsole zeigt es nicht."),
          el("div", { class: "reihe" }, el("label", { for: "teilaufgabe-wahl" }, "Teilaufgabe:"),
            subs.length ? picker : el("span", { class: "leise" },
              "keine im Bestand — `python -m tools.datenbank beispielaufgabe` (docs/betrieb.md §4.3)"))),
        el("section", { class: "kasten" },
          el("h2", {}, "Proben, die nichts verändern"),
          el("div", { class: "reihe" },
            action("Nachweis 2 (§4.4): der Client-Realm ist von außen nicht vorhanden",
              API.proofClientRealmAbsent, () => target()),
            action("Nachweis 1 (§4.3): die zwei Agent-Routen antworten",
              API.proofAgentRoutes, () => ({ ...target(), subexerciseId: picker.value })),
            action("Webhook-Probe: get_solution, wie ElevenLabs es sieht",
              API.webhookProbe, () => ({ ...target(), subexerciseId: picker.value }))),
          el("div", { class: "reihe" },
            action("Tunnelprobe (§4.2.3): alles durch die öffentliche Adresse, das Secret zuletzt",
              API.tunnelProbe, () => (subs.length
                ? { publicAddress, subexerciseId: picker.value } : { publicAddress }))),
          el("p", { class: "leise" }, "Ein Aufruf, der einen Lauf starten würde, wird hier nicht gesendet, sondern " +
            "als „nicht geprüft“ gezeigt — und das Urteil ist dann nicht grün.")),
        el("section", { class: "kasten bezahlt" },
          el("h2", {}, "Der echte Weg — verändert den Bestand"), paidBox),
        el("section", { class: "kasten" },
          el("h2", {}, "Einzellauf eines Moduls (docs/betrieb.md §7)"),
          el("p", {}, "Fährt `python -m tools.oracle_dev run-modul` auf der mitgelieferten Eingabe. ",
            el("strong", {}, "Immer Replay — auch wenn der Host im Zweig anthropic läuft: "),
            "Die Kommandozeile entscheidet über `--echt`, nicht über TIH_ORACLE_BRANCH, und die Konsole " +
            "schaltet keinen Zweig um. Kostet nichts, beweist nichts über einen echten Lauf, hinterlässt " +
            "eine runs-Zeile und zählt gegen denselben Kostendeckel."),
          el("div", { class: "reihe" },
            action("Modul B (Solver)", API.singleRun, () => ({ module: "b" })),
            action("Modul C (Reconsult)", API.singleRun, () => ({ module: "c" }))))),
      el("h2", {}, "Ergebnis"), out);
  }

  async function viewEntrySheet() {
    const sheet = await api(API.entrySheet);
    const base = publicAddress || "$OEFFENTLICH";
    const timeout = sheet.responseTimeoutSecs;
    const parameters = (tool) => tool.parameters.map((parameter) => parameter.name +
      (parameter.in === "path" ? " im Pfad" : parameter.required ? "" : " (optional)")).join(", ");
    const secret = sheet.secretHeader;
    const timeoutText = timeout.atLeast === null ? "— (siehe Befund)"
      : "mindestens " + timeout.atLeast + ", nie über " + timeout.neverAbove;
    render(
      toolbar("Was in ElevenLabs einzutragen ist — " + sheet.manual, route),
      sheet.findings.length ? el("ul", { class: "satz" }, sheet.findings.map((line) => el("li", {}, line))) : null,
      secret.configured ? null : el("p", { class: "satz" }, "Das Agent-Secret dieses Hosts ist ERZEUGT, nicht " +
        "konfiguriert: Was in ElevenLabs steht, ist dann nicht das, was dieser Host erwartet, und jeder " +
        "Werkzeugaufruf endet in 404. TIH_AGENT_SECRET setzen (docs/betrieb.md §2) oder in der Ansicht " +
        "„Schlüssel“ eintragen — und neu starten."),
      table(["", ...sheet.tools.map((tool, index) => "Werkzeug " + (index + 1))], [
        el("tr", {}, el("th", {}, "Name"), sheet.tools.map((tool) => el("td", { class: "mono" }, tool.name))),
        el("tr", {}, el("th", {}, "Methode"), sheet.tools.map((tool) => el("td", { class: "mono" }, tool.method))),
        el("tr", {}, el("th", {}, "URL"), sheet.tools.map((tool) => el("td", { class: "mono" }, base + tool.path))),
        el("tr", {}, el("th", {}, "Parameter"), sheet.tools.map((tool) => el("td", {}, parameters(tool)))),
        el("tr", {}, el("th", {}, "Header"), sheet.tools.map(() =>
          el("td", { class: "mono" }, secret.name + ": <Workspace-Secret>"))),
        el("tr", {}, el("th", {}, "response_timeout_secs"), sheet.tools.map(() => el("td", {}, timeoutText))),
      ]),
      el("h2", {}, "Woher die Zahl kommt"),
      el("p", {}, Object.keys(timeout.from).map((key) => key + " = " + timeout.from[key]).join("  +  ") +
        (timeout.atLeast === null ? "" : "  →  aufgerundet " + timeout.atLeast) +
        ". Gerechnet aus den Konfigurationszeilen dieses Hosts, nicht abgeschrieben. Nach oben begrenzt " +
        "sie, was die Tunnelgrenze zulässt, und das Tool-Fenster von " + timeout.neverAbove + " s."),
      timeout.restartPending ? el("p", { class: "satz" }, "Der laufende Prozess wartet noch " +
        timeout.runningProcess + " s: Die Zeilen wurden seit dem Start geändert und wirken erst nach einem Neustart.") : null,
      el("h2", {}, "Der Agent dieser Instanz"),
      sheet.agent.finding ? el("p", { class: "satz" }, "Die Agent-ID ist nicht lesbar: " + sheet.agent.finding)
        : sheet.agent.set
          ? el("p", {}, "Agent-ID: ", el("code", {}, sheet.agent.agentId), " — aus der Konfigurationszeile ",
            el("code", {}, sheet.agent.row), ". Die beiden Werkzeuge gehören zu genau diesem Agenten; " +
            "für ihn holt der Host das Gesprächstoken (GET /api/tutor/token).")
          : el("p", { class: "satz" }, "Keine Agent-ID gesetzt (Konfigurationszeile ", el("code", {}, sheet.agent.row),
            "). Ohne sie gibt GET /api/tutor/token kein Gesprächstoken aus. Die ID steht im ElevenLabs-Dashboard " +
            "beim Agenten; eintragen in der Ansicht „Konfiguration“."),
      el("h2", {}, "Das Secret"),
      el("p", {}, "Die Konsole zeigt den Wert nicht. Er kommt ",
        secret.source === "database"
          ? "aus der Datenbank dieser Instanz (Ansicht „Schlüssel“; in der Umgebung steht keiner)"
          : ["aus ", el("code", {}, secret.source)],
        ". Fingerabdruck des Werts, den dieser Host erwartet: ",
        el("code", {}, "sha256:" + secret.fingerprint), "."),
      el("p", { class: "leise" }, "Vergleichen, ohne ihn zu zeigen: "), el("pre", {}, secret.fingerprintCommand),
      el("p", { class: "leise" }, publicAddress ? "Die Adresse ist die, die in der Werkstatt eingetragen ist."
        : "$OEFFENTLICH ist die öffentliche Adresse aus Schritt 4.2 — in der Werkstatt eintragen, dann steht sie hier."));
  }

  const LAYER_TITLE = {
    provider_run: "Providerlauf (einzeln)",
    provider_budget: "Providerbudget",
    route_limit: "Routengrenze (hostweit)",
    solve_upper_bound: "Obergrenze eines Solves",
    rule_z_wait: "Wartegrenze Regel Z",
    long_poll_route_limit: "Routengrenze Long-Poll",
    tool_window: "Tool-Fenster ElevenLabs",
  };

  // The width goes in through the CSSOM, not through a `style` attribute: the
  // policy of this document allows no inline style, and a bar whose width the
  // browser refused is a picture that lies (found by driving it in a browser).
  function bar(percent) {
    const node = el("div", { class: "balken" });
    node.style.width = percent.toFixed(2) + "%";
    return node;
  }

  async function viewTimeLadder() {
    const ladder = await api(API.timeLadder);
    const widest = Math.max(...ladder.layers.map((layer) => layer.seconds), 1);
    render(
      toolbar("Zeitstaffel — " + ladder.manual, route),
      el("p", { class: "satz ruhig" }, "Die Ordnung dieser Zahlen prüft der Host beim Start und bricht ab, wenn " +
        "sie nicht stimmt. Diese Ansicht zeigt sie — sie prüft sie nicht ein zweites Mal."),
      ladder.findings.length ? el("ul", { class: "satz" }, ladder.findings.map((line) => el("li", {}, line))) : null,
      el("div", { class: "staffel" }, ladder.layers.map((layer) =>
        el("div", { class: "stufe" + (layer.key === "tool_window" ? " fremd" : "") },
          el("div", {}, LAYER_TITLE[layer.key] || layer.key, el("div", { class: "leise mono" }, layer.source)),
          el("div", { class: "bahn" }, bar(100 * layer.seconds / widest)),
          el("div", { class: "zahl mono" }, layer.seconds + " s")))),
      el("h2", {}, "Die fünf Zeilen dahinter"),
      table(["Schlüssel", "beim Start gelesen", "jetzt in der Tabelle", ""],
        ladder.rows.map((row) => el("tr", { class: row.restartPending ? "abweichend" : null },
          el("td", { class: "mono" }, row.key),
          el("td", { class: "zahl mono" }, row.startedWith),
          el("td", { class: "zahl mono" }, show(row.now)),
          el("td", {}, row.restartPending ? "geändert — wirkt nach dem Neustart" : "")))));
  }

  // --- routing -----------------------------------------------------------------------

  // --- curated content (order 46) -----------------------------------------------------------

  const CURATED_REFUSAL = {
    sheet_refused: "Das Blatt wurde abgewiesen — und nichts wurde angelegt.",
    title_out_of_range: "Der Titel fehlt, ist zu lang oder enthält Steuerzeichen. Nichts wurde angelegt.",
    subexercise_count_out_of_range: "Ein Blatt hat 1 bis 50 Teilaufgaben. Nichts wurde angelegt.",
    sheet_not_written: "Die Datenbank hat eine Zeile abgewiesen. Vom Blatt ist nichts geblieben.",
    solution_too_long: "Eine Lösung ist zu lang. Nichts wurde angelegt.",
    version_not_curated: "Zurückrollen geht nur auf eine kuratierte Fassung — nicht auf eine Modellfassung.",
    version_already_in_effect: "Diese Fassung gilt bereits. Es wurde nichts geschrieben.",
    no_such_version: "Diese Fassung gibt es nicht.",
    no_subexercise: "Diese Teilaufgabe gibt es nicht.",
    package_name_refused: "Ein Paketname besteht aus Kleinbuchstaben, Ziffern und Bindestrichen (höchstens 40).",
    package_exists: "Ein Paket dieses Namens gibt es schon. Überschrieben wird nichts — anderen Namen wählen.",
    nothing_to_export: "Diese Instanz hat kein kuratiertes Blatt.",
    no_such_package: "Ein Paket dieses Namens liegt nicht neben der Datenbank.",
    package_refused: "Das Paket wurde abgewiesen — und kein Blatt daraus wurde angelegt.",
    package_file_too_large: "Eine Datei des Pakets ist größer, als ihr Feld erlaubt. Nichts wurde angelegt.",
  };

  function curatedRefusal(error) {
    const details = error instanceof ApiError && error.body && error.body.error
      ? error.body.error.details || {} : {};
    if (!details.reason || !CURATED_REFUSAL[details.reason]) {
      return el("div", { class: "abgewiesen" }, explain(error));
    }
    return el("div", { class: "abgewiesen" }, el("strong", {}, CURATED_REFUSAL[details.reason]),
      el("ul", {}, (details.findings || []).map((line) => el("li", {}, line))));
  }

  function partFields(number) {
    const field = (label, node) => el("label", { class: "feld" }, el("span", {}, label), node);
    const label = el("input", { type: "text", class: "wert", maxlength: "200", autocomplete: "off" });
    const task = el("textarea", { rows: 5, spellcheck: "false" });
    const solution = el("textarea", { rows: 9, spellcheck: "false" });
    const classes = el("input", { type: "text", class: "wert", autocomplete: "off", spellcheck: "false",
      placeholder: "z. B. gleichungen-und-ungleichungen, stufe-mittelstufe" });
    const locked = el("input", { type: "checkbox" });
    const node = el("fieldset", { class: "teilaufgabe" },
      el("legend", {}, "Teilaufgabe " + number),
      field("Bezeichnung (a, b, 1 …)", label),
      field("Aufgabentext (Markdown, LaTeX in $…$) — sieht der Schüler", task),
      field("Lösung (Markdown) — erreicht nur den Tutor, nie den Browser des Schülers", solution),
      field("Symbolklassen, mit Komma getrennt — Themen, Notation und Stufe; die Kennungen stehen " +
        "in der Ansicht „Symbole“", classes),
      el("label", { class: "feld quer" }, locked,
        el("span", {}, "Riegel: Diese Symbolvorgabe gilt abschließend. Was ein Modell ergänzen wollte, " +
          "wird abgewiesen und aufgezeichnet.")));
    return { node, read: () => ({
      label: label.value,
      subexerciseMd: task.value,
      solutionMd: solution.value,
      symbolClasses: classes.value.split(",").map((name) => name.trim()).filter(Boolean),
      symbolClassesLocked: locked.checked,
    }) };
  }

  // After a sheet was laid down the view is rendered anew — an empty form and the
  // notice. A form left filled turns a second click into a second, identical sheet
  // (found in the browser run of order 46; no route test sees it).
  async function viewCurated(_, notice) {
    // The title is the sheet's whole name since order 54a (curated.MAX_TITLE).
    const title = el("input", { type: "text", class: "wert breit", maxlength: "200", autocomplete: "off" });
    const parts = [partFields(1)];
    const list = el("div", {}, parts[0].node);
    const say = el("div", {}, notice || null);
    const more = el("button", { type: "button", onclick: () => {
      const next = partFields(parts.length + 1);
      parts.push(next);
      list.append(next.node);
    } }, "Teilaufgabe hinzufügen");
    const create = el("button", { type: "button" }, "Blatt anlegen");
    create.addEventListener("click", async () => {
      create.disabled = true;
      try {
        const done = await apiPost(API.curatedCreate,
          { title: title.value, subexercises: parts.map((part) => part.read()) });
        await viewCurated(null, el("div", { class: "annahme" },
          "Angelegt: " + done.sourceFile + " — ", jump("blatt/" + encodeURIComponent(done.exerciseId),
            done.exerciseId), " · " + done.subexercises.length + " Teilaufgabe(n), je eine Fassung „kuratiert (v1)“ · " +
            HAND_MAINTAINED_TEXT + ".",
          el("ul", {}, done.subexercises.map((sub) => el("li", {}, sub.label + ": ",
            jump("fassungen/" + encodeURIComponent(sub.subexerciseId), sub.subexerciseId),
            sub.symbolClassesLocked ? " · Riegel an" : "")))));
      } catch (error) {
        say.replaceChildren(curatedRefusal(error));
        create.disabled = false;
      }
    });
    render(
      toolbar("Kuratiert — ein Blatt anlegen, das kein Modell erzeugt hat", route,
        jump("kurspaket", "Kurspaket →")),
      el("p", { class: "leise" }, "Für eine kuratierte Aufgabe braucht es keinen bezahlten Vision-Lauf: " +
        "GET /get-solution gibt eine vorhandene Lösung heraus, ohne ein Modell zu rufen. Das Blatt erscheint " +
        "in der Aufgabenliste des Clients wie jedes andere."),
      el("label", { class: "feld" }, el("span", {}, "Titel des Blatts"), title),
      list, el("div", { class: "werkzeile" }, more, create), say);
  }

  async function viewVersions(subexerciseId, notice) {
    if (!subexerciseId) {
      render(toolbar("Fassungen", route), el("p", { class: "leise" },
        "Eine Teilaufgabe im ", jump("katalog", "Katalog"), " wählen: „Fassungen ansehen“."));
      return;
    }
    const data = await api(fill(API.curatedVersions, { subexerciseId }));
    const reload = (message) => viewVersions(subexerciseId, message).catch((error) =>
      render(el("p", { class: "satz" }, explain(error))));
    const say = el("div", {}, notice ? el("div", { class: "annahme" }, notice) : null);
    const rollBack = (version) => {
      const button = el("button", { type: "button" }, "Auf diese Fassung zurückrollen");
      button.addEventListener("click", async () => {
        button.disabled = true;
        try {
          const done = await apiPost(API.curatedRollBack, { subexerciseId, version: version.version });
          reload("Zurückgerollt auf v" + done.rolledBackTo + ": neue Fassung v" + done.version +
            " (kuratiert) gilt jetzt. Gelöscht wurde nichts (" + done.deleted + ").");
        } catch (error) {
          say.replaceChildren(curatedRefusal(error));
          button.disabled = false;
        }
      });
      return button;
    };
    const latch = el("button", { type: "button" },
      data.symbolClassesLocked ? "Riegel lösen" : "Riegel setzen");
    latch.addEventListener("click", async () => {
      latch.disabled = true;
      try {
        const done = await apiPost(API.curatedSetLatch,
          { subexerciseId, locked: !data.symbolClassesLocked });
        reload(done.symbolClassesLocked
          ? "Riegel gesetzt: Der Symbolvorrat dieser Teilaufgabe gilt jetzt abschließend."
          : "Riegel gelöst: Ein Solve ergänzt den Symbolvorrat wieder.");
      } catch (error) {
        say.replaceChildren(curatedRefusal(error));
        latch.disabled = false;
      }
    });
    render(
      toolbar("Fassungen von " + data.subexerciseId + " (" + data.label + ")", route,
        jump("teilaufgabe/" + encodeURIComponent(data.subexerciseId), "← zur Teilaufgabe")),
      say,
      el("p", {}, data.inEffect === null ? "Noch keine Fassung."
        : "Es gilt v" + data.inEffect + " — " + (data.inEffectIsCurated
          ? "kuratiert: Das Wort des Lehrers steht."
          : "eine Modellfassung. GET /get-solution liefert sie an jeden Schüler, der folgt.")),
      el("h2", {}, "Aufgabentext"), el("pre", { class: "roh" }, data.subexerciseMd),
      el("h2", {}, "Symbolvorrat"),
      el("p", {}, (data.symbolClasses.length ? data.symbolClasses.join(", ") : "leer") + " — " +
        (data.symbolClassesLocked ? "vom Betreiber beschnitten (Riegel an): abschließend."
          : "Riegel aus: Ein Solve ergänzt."), " ", latch),
      (data.refusedByLatch || []).length ? table(["Zeitpunkt", "Modul", "request_id", "abgewiesen"],
        data.refusedByLatch.map((entry) => el("tr", {},
          el("td", {}, jump("lauf/" + encodeURIComponent(entry.runId), entry.createdAt)),
          el("td", {}, entry.module),
          el("td", { class: "mono" }, show(entry.requestId)),
          el("td", {}, entry.refused.join(", "))))) : null,
      el("h2", {}, "Fassungen — die jüngste gilt"),
      data.versions.map((version) => el("section", { class: "blatt" },
        el("div", { class: "kopfzeile" }, el("strong", {}, versionLabel(version)),
          el("span", { class: "leise" }, version.createdAt),
          version.version === data.inEffect ? el("span", { class: "marke" }, "gilt") : null,
          version.curated && version.version !== data.inEffect ? rollBack(version) : null),
        version.curated ? el("div", { class: "kosten" }, HAND_MAINTAINED_TEXT) : null,
        el("pre", { class: "roh" }, version.solutionMd))));
  }

  async function viewCoursePackage(_, notice) {
    const data = await api(API.coursePackages);
    const reload = (message) => viewCoursePackage(null, message).catch((error) =>
      render(el("p", { class: "satz" }, explain(error))));
    const say = el("div", {}, notice ? el("div", { class: "annahme" }, notice) : null);
    const name = el("input", { type: "text", class: "wert", maxlength: "40", autocomplete: "off",
      spellcheck: "false", placeholder: "z. B. kurs-11b" });
    // `send` and not a path: every route that sets something is named where it is
    // sent, `apiPost(API.…)` — a test reads the script for exactly that.
    const act = (label, send, told) => {
      const button = el("button", { type: "button" }, label);
      button.addEventListener("click", async (event) => {
        const chosen = event.currentTarget.dataset.paket || name.value.trim();
        button.disabled = true;
        try {
          reload(told(await send(chosen)));
        } catch (error) {
          say.replaceChildren(curatedRefusal(error));
          button.disabled = false;
        }
      });
      return button;
    };
    const exported = (done) => "Exportiert: " + done.sheets + " Blatt/Blätter, " + done.files +
      " Dateien nach " + done.directory + ". Keine Zeile der Datenbank wurde verändert.";
    const imported = (done) => "Importiert: " + done.sheets.length + " Blatt/Blätter aus „" + done.name +
      "“, je Teilaufgabe eine Fassung „kuratiert (v1)“ · " + HAND_MAINTAINED_TEXT + ".";
    render(
      toolbar("Kurspaket — Aufgaben, Lösungen und Symbolvorgaben als Dateien", route,
        jump("kuratiert", "← Kuratiert")),
      say,
      el("p", { class: "leise" }, "Ein Paket ist ein Ordner mit Dateien, kein Datenbankexport: Mehrere Kurse " +
        "sind mehrere Instanzen, und was zwischen Instanzen wandert, gehört in Dateien. Ein Paket trägt keine " +
        "Kennungen und keine Zeitstempel — die vergibt der Host beim Import."),
      el("p", {}, "Ordner: ", el("span", { class: "mono" }, data.directory)),
      el("h2", {}, "Exportieren"),
      el("div", { class: "werkzeile" }, el("label", { class: "feld" }, el("span", {}, "Name des Pakets"), name),
        act("Alle kuratierten Blätter exportieren",
          (chosen) => apiPost(API.coursePackageExport, { name: chosen }), exported)),
      el("h2", {}, "Importieren"),
      data.packages.length ? table(["Paket", ""], data.packages.map((entry) => {
        const button = act("Importieren",
          (chosen) => apiPost(API.coursePackageImport, { name: chosen }), imported);
        button.dataset.paket = entry;
        return el("tr", {}, el("td", { class: "mono" }, entry), el("td", {}, button));
      })) : el("p", { class: "leise" }, "Kein Paket neben der Datenbank. Ein Paket einer anderen Instanz " +
        "in den Ordner oben kopieren, dann neu laden."));
  }


  // --- the symbol catalog (order 49) ----------------------------------------------------
  //
  // No confirmation dialogue here either. What protects the catalog is the form
  // check — the SAME function the import of a delivery is checked by: the host is
  // asked before the click, and a refused change changes nothing. New symbols and
  // new classes are not made here; structure comes from the symbol tree.

  const SYMBOL_REFUSAL = {
    symbol_change_refused: "Abgewiesen — und nichts wurde geschrieben.",
    no_symbol: "Dieses Symbol gibt es im Katalog nicht.",
    symbol_catalog_missing: "Diese Datenbank hat noch keinen Symbolkatalog.",
  };

  const CLASS_KIND_TEXT = { superclass: "Oberklasse", topic: "Themenklasse", notation: "Notationsklasse",
    stage: "Stufe" };
  const FORM_TEXT = { operator: "Operator", relation: "Relation", structure: "Struktur",
    modifier: "Modifikator", named_symbol: "benanntes Symbol", greek_letter: "griechischer Buchstabe" };
  const FIELD_TEXT = {
    summary: "Kurzaussage", example_latex: "Beispiel (LaTeX)", inputs: "Eingaben", operation: "Handlung",
    output: "Ergebnis", left_role: "linke Rolle", right_role: "rechte Rolle", claim: "Behauptung",
    truth_condition: "Wahrheitsbedingung", layout: "Anordnung", parts: "Teile und Plätze",
    composition: "Zusammenspiel", slot: "Platz (Kennung)", marker: "Marke", role: "Rolle",
    position: "Position", base: "Grundausdruck", effect: "Wirkung", identity: "Identität",
    meaning_rule: "Bedeutungsregel", contexts: "Kontexte", context: "Kontext", meaning: "Bedeutung",
    canonical_notations: "kanonische Notationen (0 bis 6)", notation_latex: "Notation (LaTeX)",
    no_canonical_use: "Aussage, wenn es keine kanonische Notation gibt (nur dann)",
    heading: "Überschrift", alphabet_position: "Alphabetplatz", lowercase_glyph: "Kleinbuchstabe",
    uppercase_glyph: "Großbuchstabe", notes: "Hinweise", ambiguity: "Mehrdeutigkeit",
    variants: "Andere Verwendung", confusion: "Nicht verwechseln", later_use: "Später",
    mode: "Sprechart", primary: "Sprechweise", alternatives: "weitere Sprechweisen",
    roles: "Rollen", test: "Beispiel", tests: "Beispiele", latex: "Formel (LaTeX)",
    values: "eingesetzte Werte", spoken: "gesprochen", readings: "Lesarten", when: "wann",
    reading_index: "Lesart (Nummer)",
  };
  // What a new row of a list starts as — the members the form check asks for.
  const ROW_TEMPLATE = {
    canonical_notations: () => ({ notation_latex: "", meaning: "" }),
    contexts: () => ({ context: "", meaning: "" }),
    parts: () => ({ slot: "", marker: "", role: "" }),
    alternatives: () => "",
  };
  // Members that are structure, not text: shown, not edited.
  const FIXED_FIELDS = ["mode", "heading", "alphabet_position", "lowercase_glyph", "uppercase_glyph",
    "reading_index"];

  const localized = (texts, locale) => (texts && (texts[locale] || Object.values(texts)[0])) || "";

  function symbolRefusal(error) {
    const details = error instanceof ApiError && error.body && error.body.error
      ? error.body.error.details || {} : {};
    if (!details.reason || !SYMBOL_REFUSAL[details.reason]) {
      return el("div", { class: "abgewiesen" }, explain(error));
    }
    return el("div", { class: "abgewiesen" }, el("strong", {}, SYMBOL_REFUSAL[details.reason]),
      el("ul", {}, (details.findings || []).map((line) => el("li", {}, line))));
  }

  function symbolVerdict(check) {
    if (!check.accepted) {
      return el("div", { class: "abgewiesen" }, "Würde abgewiesen:",
        el("ul", {}, check.findings.map((line) => el("li", {}, line))));
    }
    return el("div", { class: "annahme" }, check.changed.length
      ? "Würde angenommen · ändert: " + check.changed.join(", ") + " · wirkt sofort"
      : "Keine Änderung gegenüber dem Bestand.",
      (check.unresolved || []).length ? el("ul", {}, check.unresolved.map((line) =>
        el("li", {}, "Hält auch danach noch nicht: " + line))) : null);
  }

  // An editor for one value of the catalog's own shape. Returns the node and a
  // function that reads the value back in that shape: text stays text, a list a
  // list, an object an object with the members it had — plus the two members the
  // form allows to come and go (`notes`, `no_canonical_use`).
  function valueEditor(name, value, changed) {
    const caption = FIELD_TEXT[name] || name;
    if (FIXED_FIELDS.includes(name) || typeof value === "number" || value === null) {
      return { node: el("div", { class: "feld quer" }, el("span", { class: "leise" }, caption + ":"),
        el("span", { class: "mono" }, show(value))), read: () => value };
    }
    if (typeof value === "string") {
      const input = el("input", { type: "text", class: "wert breit", autocomplete: "off",
        spellcheck: "false", "aria-label": caption });
      input.value = value;
      input.addEventListener("input", changed);
      return { node: el("label", { class: "feld" }, el("span", {}, caption), input), read: () => input.value };
    }
    if (Array.isArray(value)) {
      const rows = [];
      const list = el("div", { class: "liste" });
      const add = (item) => {
        const editor = valueEditor(name === "alternatives" ? "primary" : "", item, changed);
        const row = { editor, node: null };
        const remove = el("button", { type: "button", onclick: () => {
          rows.splice(rows.indexOf(row), 1);
          row.node.remove();
          changed();
        } }, "entfernen");
        row.node = el("div", { class: "reihe" }, editor.node, remove);
        rows.push(row);
        list.append(row.node);
      };
      value.forEach(add);
      const template = ROW_TEMPLATE[name] || (value.length
        ? () => JSON.parse(JSON.stringify(value[0])) : null);
      const more = template ? el("button", { type: "button", onclick: () => { add(template()); changed(); } },
        "Eintrag hinzufügen") : null;
      return { node: el("fieldset", { class: "teilaufgabe" }, el("legend", {}, caption), list, more),
        read: () => rows.map((row) => row.editor.read()) };
    }
    const members = [];
    const box = el("fieldset", { class: "teilaufgabe" }, caption ? el("legend", {}, caption) : null);
    const member = (key, item) => {
      const editor = valueEditor(key, item, changed);
      members.push({ key, editor, optional: false });
      box.append(editor.node);
    };
    for (const [key, item] of Object.entries(value)) member(key, item);
    // The two members that come and go with their content.
    const optional = (key) => {
      if (key in value) { members.find((entry) => entry.key === key).optional = true; return; }
      const editor = valueEditor(key, "", changed);
      members.push({ key, editor, optional: true });
      box.append(editor.node);
    };
    if (name === "greek_letter") optional("no_canonical_use");
    if (name === "notes") ["ambiguity", "variants", "confusion", "later_use"].forEach(optional);
    return { node: box, read: () => {
      const read = {};
      for (const entry of members) {
        const item = entry.editor.read();
        if (entry.optional && item === "") continue;
        read[entry.key] = item;
      }
      return read;
    } };
  }

  // The typed content of one language: the card's members, and `notes` offered
  // also where the card has none yet.
  function contentEditor(content, changed) {
    const editor = valueEditor("", content, changed);
    if ("notes" in content) return editor;
    const notes = valueEditor("notes", {}, changed);
    editor.node.append(notes.node);
    return { node: editor.node, read: () => {
      const read = editor.read();
      const written = notes.read();
      if (Object.keys(written).length) read.notes = written;
      return read;
    } };
  }

  async function viewSymbols(_, notice) {
    const data = await api(API.symbols);
    const reload = (message) => viewSymbols(null, message).catch((error) =>
      render(el("p", { class: "satz" }, explain(error))));
    const locale = data.fallbackLocale;
    const classLabel = Object.fromEntries(data.classes.map((entry) => [entry.id, localized(entry.label, locale)]));
    const search = el("input", { type: "search", class: "wert breit", autocomplete: "off", spellcheck: "false",
      placeholder: "Kennung, Bezeichnung oder Klasse", "aria-label": "Symbole durchsuchen" });
    const count = el("span", { class: "leise" });
    const body = el("tbody", {});
    const words = (symbol) => [symbol.id, symbol.latex, ...Object.values(symbol.label), symbol.stageClassId,
      classLabel[symbol.stageClassId], ...symbol.classIds, ...symbol.classIds.map((id) => classLabel[id])]
      .join(" ").toLowerCase();
    const indexed = data.symbols.map((symbol) => [words(symbol), symbol]);
    const show_rows = () => {
      const wanted = search.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
      const found = indexed.filter(([text]) => wanted.every((word) => text.includes(word)));
      count.textContent = found.length + " von " + data.symbols.length + " Symbolen";
      body.replaceChildren(...found.map(([, symbol]) => el("tr", { class: symbol.editedAt ? "abweichend" : null },
        el("td", { class: "mono" }, jump("symbol/" + encodeURIComponent(symbol.id), symbol.id)),
        el("td", { class: "mono formel" }, symbol.latex),
        el("td", {}, Object.entries(symbol.label).map(([code, text]) => el("div", {}, code + ": " + text))),
        el("td", {}, FORM_TEXT[symbol.explanationKind] || symbol.explanationKind),
        el("td", {}, classLabel[symbol.stageClassId] || symbol.stageClassId),
        el("td", { class: "leise" }, symbol.classIds.join(", ")),
        el("td", { class: "leise" }, symbol.editedAt ? "in der Konsole geändert · " + symbol.editedAt : ""))));
    };
    search.addEventListener("input", show_rows);
    show_rows();
    const paletteRow = (entry, purpose) => el("tr", {},
      el("td", { class: "mono" }, entry.row, el("div", { class: "leise" }, purpose)),
      el("td", { class: "mono" }, show(entry.value),
        entry.finding ? el("div", { class: "abgewiesen" }, entry.finding) : null),
      settingCell({ key: entry.row, value: entry.value === null ? "" : entry.value, settable: true,
        takesEffect: data.takesEffect }, reload));
    render(
      toolbar("Symbole — der Katalog dieser Instanz", () => reload(null)),
      notice ? el("p", { class: "satz ruhig" }, notice) : null,
      el("p", { class: "leise" }, "Der Katalog steht in der Datenbank; Client und Tutor lesen ihn bei jeder " +
        "Anfrage. Hier änderst du Bezeichnungen, Kartentexte, Sprechweise und Klassenzuordnungen eines " +
        "Symbols — geprüft von derselben Funktion, die auch eine Lieferung prüft. Neue Symbole und neue " +
        "Klassen entstehen in der Taxonomie, nicht hier."),
      data.editedSinceImport.length
        ? el("p", { class: "satz" }, data.editedSinceImport.length + " Symbol(e) seit dem letzten Import in der " +
            "Konsole geändert: " + data.editedSinceImport.join(", ") + ". Ein neuer Import wird deshalb " +
            "abgewiesen, bis du es ausdrücklich erlaubst. Zurück in Dateien schreibt " +
            "`python -m tools.datenbank symbol-catalog-export --target <Ordner>`.")
        : el("p", { class: "satz ruhig" }, "Seit dem letzten Import wurde kein Symbol in der Konsole geändert."),
      el("h2", {}, "Grundzeichen und Stufenregel"),
      el("p", { class: "leise" }, "Grundzeichen stehen in jeder Aufgabe oben, unabhängig von Klassen und Stufe: " +
        "Symbol-Kennungen, mit Komma getrennt, höchstens " + data.baseSymbols.maximum + ", jede nur einmal. " +
        "Die Stufenregel sagt, ob eine Aufgabe auch die Symbole der niedrigeren Stufen hervorhebt " +
        "(cumulative) oder nur die der eigenen (exact)."),
      table(["Zeile", "Wert", "neuer Wert"], [
        paletteRow(data.baseSymbols, "Grundzeichen"), paletteRow(data.stageRule, "Stufenregel")]),
      el("h2", {}, "Symbole"),
      el("div", { class: "werkzeile" }, search, count),
      el("table", {},
        el("thead", {}, el("tr", {}, ["Kennung", "LaTeX", "Bezeichnung", "Form", "Stufe", "Klassen", "Stand"]
          .map((header) => el("th", {}, header)))),
        body));
  }

  async function viewSymbol(symbolId, notice) {
    if (!symbolId) { await viewSymbols(null, null); return; }
    const [data, catalog] = await Promise.all([
      api(fill(API.symbolEntry, { symbolId })), api(API.symbols)]);
    const reload = (message) => viewSymbol(symbolId, message).catch((error) =>
      render(el("p", { class: "satz" }, explain(error))));
    const locale = data.fallbackLocale;
    const say = el("div", {}, notice ? el("div", { class: "annahme" }, notice) : null);
    const set = el("button", { type: "button", disabled: true }, "Setzen");
    let timer = null;
    let read = null;
    // The host is asked before the click, with the whole document as it stands in
    // the fields — the answer is the import's form check, in its own words.
    const changed = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(async () => {
        const asked = JSON.stringify(read());
        try {
          const check = await apiPost(API.symbolCheck, JSON.parse(asked));
          if (JSON.stringify(read()) !== asked) return;
          say.replaceChildren(symbolVerdict(check));
          set.disabled = !(check.accepted && check.changed.length);
        } catch (error) { say.replaceChildren(symbolRefusal(error)); set.disabled = true; }
      }, 400);
    };

    const labels = Object.entries(data.label).map(([code, text]) => {
      const input = el("input", { type: "text", class: "wert breit", autocomplete: "off",
        maxlength: data.limits.label, "aria-label": "Bezeichnung " + code });
      input.value = text;
      input.addEventListener("input", changed);
      return { code, input };
    });

    const stage = el("select", { "aria-label": "Stufe" }, catalog.classes
      .filter((entry) => entry.kind === "stage")
      .map((entry) => el("option", { value: entry.id }, localized(entry.label, locale))));
    stage.value = data.stageClassId;
    stage.addEventListener("change", changed);

    // What the symbol carries keeps its order; what is ticked in addition comes last.
    const boxes = catalog.classes.filter((entry) => entry.kind === "topic" || entry.kind === "notation")
      .map((entry) => {
        const box = el("input", { type: "checkbox" });
        box.checked = data.classIds.includes(entry.id);
        box.addEventListener("change", changed);
        return { entry, box };
      });
    const group = (title, members) => (members.length ? el("fieldset", { class: "teilaufgabe" },
      el("legend", {}, title), el("div", { class: "reihe" }, members.map(({ entry, box }) =>
        el("label", {}, box, el("span", {}, localized(entry.label, locale) + " "),
          el("span", { class: "leise mono" }, entry.id))))) : null);
    const classBoxes = [
      ...catalog.classes.filter((entry) => entry.kind === "superclass").map((parent) =>
        group(localized(parent.label, locale), boxes.filter(({ entry }) => entry.parentId === parent.id))),
      group(CLASS_KIND_TEXT.notation + "n", boxes.filter(({ entry }) => entry.kind === "notation")),
    ];

    const texts = Object.entries(data.texts).map(([code, text]) => {
      if (!text.typed) {
        return { code, node: el("section", { class: "blatt" },
          el("div", { class: "kopfzeile" }, el("strong", {}, "Karte · " + code),
            el("span", { class: "leise" }, "als Text geliefert, ohne typisierten Inhalt — hier nicht änderbar")),
          el("pre", { class: "roh" }, text.markdown)), read: null };
      }
      const content = contentEditor(text.content, changed);
      const speech = valueEditor("", text.speech, changed);
      return { code, read: () => ({ content: content.read(), speech: speech.read() }),
        node: el("section", { class: "blatt" },
          el("div", { class: "kopfzeile" }, el("strong", {}, "Karte · " + code),
            el("span", { class: "leise" }, FORM_TEXT[data.explanationKind] || data.explanationKind)),
          el("div", { class: "kosten" }, "Warum diese Form: " + show(text.formatReason)),
          el("h2", {}, "Inhalt der Karte"), content.node,
          el("h2", {}, "Sprechweise"), speech.node,
          el("h2", {}, "Die Karte, wie der Schüler sie liest"),
          el("p", { class: "leise" }, "Der Host setzt sie aus dem Inhalt oben zusammen; sie wird nicht getippt. " +
            "Hier steht der gespeicherte Stand."),
          el("pre", { class: "roh" }, text.markdown)) };
    });

    read = () => {
      const kept = data.classIds.filter((id) => boxes.some(({ entry, box }) => entry.id === id && box.checked));
      const added = boxes.filter(({ entry, box }) => box.checked && !kept.includes(entry.id))
        .map(({ entry }) => entry.id);
      return {
        symbolId: data.symbolId,
        label: Object.fromEntries(labels.map(({ code, input }) => [code, input.value])),
        classIds: [...kept, ...added],
        stageClassId: stage.value,
        texts: Object.fromEntries(texts.filter((text) => text.read).map((text) => [text.code, text.read()])),
      };
    };

    set.addEventListener("click", async () => {
      set.disabled = true;
      try {
        const done = await apiPost(API.symbolSet, read());
        reload(done.changed.length
          ? "Gesetzt: " + done.symbolId + " — geändert: " + done.changed.join(", ") + " · wirkt sofort."
          : "Keine Änderung — nichts wurde geschrieben.");
      } catch (error) {
        say.replaceChildren(symbolRefusal(error));
        set.disabled = false;
      }
    });

    render(
      toolbar("Symbol " + data.symbolId, () => reload(null), jump("symbole", "← alle Symbole")),
      el("p", {}, el("span", { class: "mono" }, data.latex), " · ",
        FORM_TEXT[data.explanationKind] || data.explanationKind,
        data.insert ? [" · Einfügevorlage ", el("span", { class: "mono" }, data.insert)] : null,
        data.editedAt ? [" · ", el("span", { class: "marke" }, "in der Konsole geändert · " + data.editedAt)] : null),
      el("p", { class: "leise" }, "Formel, Einfügevorlage und Form der Karte sind Struktur und kommen aus der " +
        "Taxonomie. Quellen: " + data.sources.join("; ") +
        (data.uncertain ? " · als unsicher markiert: " + show(data.uncertainReason) : "")),
      el("h2", {}, "Bezeichnung"),
      labels.map(({ code, input }) => el("label", { class: "feld" }, el("span", {}, code), input)),
      el("h2", {}, "Stufe und Klassen"),
      el("label", { class: "feld" }, el("span", {}, "Stufe — genau eine"), stage),
      classBoxes,
      texts.map((text) => text.node),
      el("div", { class: "werkzeile" }, set), say);
  }

  const VIEWS = {
    lampen: viewLamps,
    stand: viewState,
    konfiguration: viewConfiguration,
    katalog: viewCatalog,
    laeufe: () => viewRuns(null),
    suche: viewRuns,
    lauf: viewTranscript,
    blatt: viewSheet,
    teilaufgabe: viewSubexercise,
    werkstatt: viewWorkshop,
    eintragsblatt: viewEntrySheet,
    zeitstaffel: viewTimeLadder,
    prompts: viewPrompts,
    schluessel: viewKeys,
    kuratiert: viewCurated,
    fassungen: viewVersions,
    kurspaket: viewCoursePackage,
    symbole: viewSymbols,
    symbol: viewSymbol,
  };

  async function route() {
    const [head] = (window.location.hash.slice(1) || "lampen").split("?");
    const [view, ...rest] = head.split("/");
    const argument = rest.length ? decodeURIComponent(rest.join("/")) : null;
    const handler = VIEWS[view] || viewLamps;
    markView(VIEWS[view] ? view : "lampen");
    render(el("p", { class: "leise" }, "Lade …"));
    try {
      await handler(argument);
    } catch (error) {
      render(el("p", { class: "satz" }, explain(error)));
    }
  }

  $("suche").addEventListener("submit", (event) => {
    event.preventDefault();
    const value = $("suche-request-id").value.trim();
    if (value) window.location.hash = "suche/" + encodeURIComponent(value);
  });
  window.addEventListener("hashchange", route);

  loadHeader().catch((error) => {
    $("instanz-label").textContent = "Admin-Konsole";
    $("zweig").textContent = "?";
    render(el("p", { class: "satz" }, explain(error)));
  }).finally(route);
})();
