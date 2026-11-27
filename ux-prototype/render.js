/*
 * Renderer of the prototype: pure functions from a state id and the view
 * options to an HTML string. Nothing here touches the DOM, so check.mjs can
 * render every state without a browser. ui.js puts the string on the page and
 * wires the controls.
 *
 * View options (opts):
 *   layout   "tabs" (V-T) or "header" (V-K): tablet and phone layout of S4
 *   volume   "locked" (V-A) or "mute" (V-B): volume control in voice mode (S8)
 *   symbol   index of the palette symbol explained in s4-symbol
 *   tab      "task" | "canvas" | "chat": open tab in V-T (default: the state's focus)
 *   taskCollapsed, chatCollapsed, readingStopped: local toggles of ui.js
 */
(function (root) {
  "use strict";

  const STATES = root.PROTOTYPE_STATES;
  const PAGES = root.PROTOTYPE_PAGES;
  const D = root.PROTOTYPE_DATA;

  const DEFAULTS = { layout: "tabs", volume: "locked" };
  const LAYOUTS = ["tabs", "header"];
  const VOLUMES = ["locked", "mute"];

  const byId = new Map(STATES.map((s) => [s.id, s]));

  // ---------------------------------------------------------------- helpers

  function esc(text) {
    return String(text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function buildHash(id, opts) {
    const params = [];
    const o = opts || {};
    if (o.layout && o.layout !== DEFAULTS.layout) params.push(`layout=${o.layout}`);
    if (o.volume && o.volume !== DEFAULTS.volume) params.push(`volume=${o.volume}`);
    if (id === "s4-symbol" && Number.isInteger(o.symbol)) params.push(`symbol=${o.symbol}`);
    return `#${id}${params.length ? "?" + params.join("&") : ""}`;
  }

  /** "#s5-ready?layout=header" → { id: "s5-ready", opts: { layout: "header", volume: "locked" } } */
  function resolveHash(hash) {
    const raw = String(hash || "").replace(/^#/, "");
    const [id, query] = raw.split("?");
    const opts = { layout: DEFAULTS.layout, volume: DEFAULTS.volume };
    for (const pair of (query || "").split("&")) {
      const [key, value] = pair.split("=");
      if (key === "layout" && LAYOUTS.includes(value)) opts.layout = value;
      if (key === "volume" && VOLUMES.includes(value)) opts.volume = value;
      if (key === "symbol" && /^\d+$/.test(value || "") && Number(value) < D.SYMBOLS.length) opts.symbol = Number(value);
    }
    return { id: id || "", known: byId.has(id), opts };
  }

  const ICONS = {
    back: '<path d="M15 5l-7 7 7 7"/>',
    right: '<path d="M9 5l7 7-7 7"/>',
    down: '<path d="M5 9l7 7 7-7"/>',
    up: '<path d="M5 15l7-7 7 7"/>',
    upload: '<path d="M12 16V4M6 10l6-6 6 6M4 20h16"/>',
    mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
    micOff: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3M3 3l18 18"/>',
    send: '<path d="M4 12l16-8-6 16-2-7z"/>',
    speaker: '<path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M16 9a4 4 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11"/>',
    speakerOff: '<path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M16 9l5 6M21 9l-5 6"/>',
    lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    stop: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    close: '<path d="M6 6l12 12M18 6L6 18"/>',
    wave: '<path d="M4 12h1M8 8v8M12 5v14M16 8v8M20 12h-1"/>',
    signOut: '<path d="M10 5H5v14h5M14 8l4 4-4 4M18 12H9"/>',
    alert: '<circle cx="12" cy="12" r="9"/><path d="M12 7v6M12 16.5v.5"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
    pen: '<path d="M4 20l4-1 11-11-3-3L5 16z"/>',
    eraser: '<path d="M8 20h12M5 15l8-8 5 5-6 6H9z"/>',
    undo: '<path d="M9 14L4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3"/>',
    sheet: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/>',
    chat: '<path d="M4 5h16v11H9l-5 4z"/>',
    task: '<path d="M6 4h12v16H6z"/><path d="M9 9h6M9 13h6M9 17h3"/>',
    canvas: '<path d="M4 4h16v16H4z"/><path d="M7 15c2-4 4-6 6-3s3 1 4-2"/>',
  };

  function icon(name) {
    return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${ICONS[name]}</svg>`;
  }

  function link(id, opts, label, cls, extra) {
    return `<a class="${cls || "btn"}" href="${buildHash(id, opts)}"${extra || ""}>${label}</a>`;
  }

  function goButton(id, label, cls, extra) {
    return `<button type="button" class="${cls || "btn"}" data-go="${id}"${extra || ""}>${label}</button>`;
  }

  function alertBox(text, actions, kind) {
    return `<div class="alert ${kind || "error"}" role="alert">${icon(kind === "warn" ? "info" : "alert")}<div class="alert-body"><p>${esc(text)}</p>${actions ? `<div class="alert-actions">${actions}</div>` : ""}</div></div>`;
  }

  function busy(text) {
    return `<p class="busy" role="status"><span class="spinner" aria-hidden="true"></span>${esc(text)}</p>`;
  }

  function partCount(sheet) {
    return sheet.exercises.reduce((sum, e) => sum + e.parts.length, 0);
  }

  // ------------------------------------------------------------- app shell

  function shell(active, opts, main) {
    const nav = (id, label, key) =>
      `<a class="nav-link" href="${buildHash(id, opts)}"${active === key ? ' aria-current="page"' : ""}>${label}</a>`;
    return `<div class="shell">
  <header class="app-head">
    <span class="brand">Math Tutor</span>
    <nav class="app-nav" aria-label="Main">
      ${nav("s2-sheets", "Sheets", "sheets")}
      ${nav("s3-sessions", "Sessions", "sessions")}
    </nav>
    <span class="account" title="Signed in as ${esc(D.account)}">${esc(D.account)}</span>
    <a class="btn ghost icon-only" href="${buildHash("s1-sign-in", opts)}" aria-label="Sign out" title="Sign out">${icon("signOut")}</a>
  </header>
  <main class="page" id="main">${main}</main>
</div>`;
  }

  // -------------------------------------------------------------------- S1

  function signIn(id, opts) {
    const failed = id === "s1-sign-in-failed";
    const signing = id === "s1-signing-in";
    const user = failed || signing ? D.account : "";
    return `<main class="center-page" id="main">
  <div class="card signin">
    <h1 tabindex="-1">Math Tutor</h1>
    <p class="lead">Sign in to continue with your sheets.</p>
    ${failed ? alertBox("Sign-in failed. Check your user name and password and try again.") : ""}
    <form class="form" data-submit-go="s1-signing-in" novalidate>
      <label for="user">User name</label>
      <input id="user" name="user" autocomplete="username" value="${esc(user)}"${signing ? " readonly" : ""}>
      <label for="password">Password</label>
      <input id="password" name="password" type="password" autocomplete="current-password"${signing ? ' readonly value="••••••••"' : ""}>
      <label for="language">Language</label>
      <select id="language" name="language"${signing ? " disabled" : ""}>
        <option selected>English</option>
        <option lang="de">Deutsch</option>
      </select>
      ${signing
        ? `<button type="button" class="btn primary wide" aria-disabled="true">${'<span class="spinner" aria-hidden="true"></span>'}Signing in …</button><p class="sr-only" role="status">Signing in …</p>`
        : `<button type="submit" class="btn primary wide">Sign in</button>`}
    </form>
  </div>
</main>`;
  }

  // -------------------------------------------------------------------- S2

  function sheetCard(sheet, opts, target, badge) {
    return `<li><a class="card-link" href="${buildHash(target, opts)}">
      <span class="card-icon">${icon("sheet")}</span>
      <span class="card-text"><span class="card-title">${esc(sheet.title)}</span>
      <span class="card-meta">Uploaded ${esc(sheet.date)} · ${sheet.exercises.length} exercise${sheet.exercises.length === 1 ? "" : "s"} · ${partCount(sheet)} parts</span>
      ${badge ? `<span class="badge warn">${esc(badge)}</span>` : ""}</span>
      ${icon("right")}
    </a></li>`;
  }

  function sheetsPage(id, opts) {
    const head = `<div class="page-head"><h1 tabindex="-1">Your sheets</h1>${link("s2-upload", opts, `${icon("upload")}<span>Upload a new sheet</span>`, "btn primary")}</div>`;
    if (id === "s2-sheets-loading") return shell("sheets", opts, head + busy("Loading your previous sheets …"));
    if (id === "s2-sheets-failed") {
      return shell("sheets", opts, head + alertBox("Your previous sheets could not be loaded.", link("s2-sheets", opts, "Try again", "btn")));
    }
    if (id === "s2-sheets-empty") {
      return shell("sheets", opts, `<div class="page-head"><h1 tabindex="-1">Your sheets</h1></div>
<div class="empty">${icon("sheet")}<p class="empty-title">No sheets yet.</p><p>Upload a photo or a PDF of your worksheet to start.</p>${link("s2-upload", opts, `${icon("upload")}<span>Upload a new sheet</span>`, "btn primary")}</div>`);
    }
    const cards = [
      sheetCard(D.UNCERTAIN_SHEET, opts, "s2-uncertain", "2 parts to check"),
      sheetCard(D.SHEETS[0], opts, "s2-sheet"),
      sheetCard(D.SHEETS[1], opts, "s2-sheet"),
    ].join("");
    return shell("sheets", opts, `${head}<ul class="cards">${cards}</ul>`);
  }

  function backLink(id, opts, label) {
    return `<a class="back" href="${buildHash(id, opts)}">${icon("back")}<span>${esc(label)}</span></a>`;
  }

  function sheetPage(id, opts) {
    const sheet = D.SHEETS[0];
    const items = sheet.exercises.map((ex) => `<li><a class="card-link" href="${buildHash("s2-exercise", opts)}">
      <span class="card-num" aria-hidden="true">${ex.number}</span>
      <span class="card-text"><span class="card-title">Exercise ${ex.number} · ${esc(ex.title)}</span>
      <span class="card-meta">Parts ${ex.parts.map((p) => p.label).join(", ")}</span>
      <span class="card-math">${ex.parts[0].math}</span></span>
      ${icon("right")}</a></li>`).join("");
    return shell("sheets", opts, `${backLink("s2-sheets", opts, "Sheets")}
<div class="page-head"><h1 tabindex="-1">${esc(sheet.title)}</h1></div>
<p class="muted">Uploaded ${esc(sheet.date)}</p>
<ul class="cards">${items}</ul>`);
  }

  function partRow(part, opts, target, action, note) {
    return `<li><a class="part-row${part.uncertain ? " uncertain" : ""}" href="${buildHash(target, opts)}">
      <span class="part-label" aria-hidden="true">${esc(part.label)}</span>
      <span class="part-text"><span class="sr-only">Part ${esc(part.label)}: </span>${esc(part.prompt)} ${part.math}
      ${note ? `<span class="badge ${part.uncertain ? "warn" : "ok"}">${esc(note)}</span>` : ""}</span>
      <span class="part-action">${esc(action)}${icon("right")}</span></a></li>`;
  }

  function exercisePage(id, opts) {
    const sheet = D.SHEETS[0];
    const ex = sheet.exercises[0];
    const rows = ex.parts.map((p) =>
      p.conversation
        ? partRow(p, opts, "s5-part-back", "Continue", "Conversation kept")
        : partRow(p, opts, "s9-preparing", "Start")).join("");
    return shell("sheets", opts, `${backLink("s2-sheet", opts, sheet.title)}
<div class="page-head"><h1 tabindex="-1">Exercise ${ex.number} · ${esc(ex.title)}</h1></div>
<ul class="parts">${rows}</ul>`);
  }

  function uploadPage(id, opts) {
    const back = backLink("s2-sheets", opts, "Sheets");
    if (id === "s2-reading") {
      return shell("sheets", opts, `<div class="page-head"><h1 tabindex="-1">Upload a new sheet</h1></div>
<div class="reading"><div class="sheet-ghost" aria-hidden="true"><span></span><span></span><span></span><span></span></div>
${busy("Reading the sheet …")}
<p class="muted">This takes a moment. The parts appear here once the sheet is read.</p></div>`);
    }
    const failed = id === "s2-upload-failed";
    return shell("sheets", opts, `${back}<div class="page-head"><h1 tabindex="-1">Upload a new sheet</h1></div>
${failed ? alertBox("The upload did not work.", link("s2-reading", opts, `${icon("upload")}<span>Try again</span>`, "btn")) : ""}
<div class="drop">
  ${icon("upload")}
  <p class="drop-title">A photo or a PDF of your worksheet</p>
  <p class="muted">The tutor only reads a sheet when you upload it here.</p>
  ${link("s2-reading", opts, "Choose a file", "btn primary")}
</div>`);
  }

  function uncertainPage(id, opts) {
    const sheet = D.UNCERTAIN_SHEET;
    const ex = sheet.exercises[0];
    const rows = ex.parts.map((p) => partRow(p, opts, "s9-preparing", "Start", p.uncertain ? "Check the text" : "")).join("");
    return shell("sheets", opts, `${backLink("s2-sheets", opts, "Sheets")}
<div class="page-head"><h1 tabindex="-1">${esc(sheet.title)}</h1></div>
${alertBox("Some parts of this sheet were not read reliably. Check the text before you start.", "", "warn")}
<h2 class="section-title">Exercise ${ex.number} · ${esc(ex.title)}</h2>
<ul class="parts">${rows}</ul>`);
  }

  // -------------------------------------------------------------------- S3

  function sessionsPage(id, opts) {
    if (id === "s3-sessions-empty") {
      return shell("sessions", opts, `<div class="page-head"><h1 tabindex="-1">Your sessions</h1></div>
<div class="empty">${icon("chat")}<p class="empty-title">No sessions yet.</p><p>Pick a part of a sheet to start one.</p>${link("s2-sheets", opts, "Go to your sheets", "btn primary")}</div>`);
    }
    const items = D.SESSIONS.map((s) => `<li class="session">
      <div class="session-main">
        <p class="session-date">${esc(s.date)}</p>
        <p class="session-title">${esc(s.sheet)} · ${esc(s.part)}</p>
        <p class="session-last">${esc(s.last)}</p>
      </div>
      <span class="badge ${s.state === "Open" ? "ok" : "neutral"}">${esc(s.state)}</span>
      ${link("s5-part-back", opts, `Continue<span class="sr-only"> ${esc(s.part)}</span>`, "btn")}
    </li>`).join("");
    return shell("sessions", opts, `<div class="page-head"><h1 tabindex="-1">Your sessions</h1></div><ul class="sessions">${items}</ul>`);
  }

  // ------------------------------------------------------------ workspace

  const VOICE_STATES = new Set(["s7-connecting", "s7-listening", "s7-thinking", "s7-speaking", "s7-countdown", "s8-volume", "s8-volume-muted"]);

  /** The part a state names itself, or null when it shows whichever part the learner is on. */
  function fixedPart(id) {
    return id === "s5-part-new" || id.startsWith("s9-") ? "b" : id === "s5-part-back" ? "a" : null;
  }

  /** The part on screen: the state's own, else the part the learner is on (opts.part), else part a. */
  function partOf(id, opts) {
    const label = fixedPart(id) || (opts && opts.part === "b" ? "b" : "a");
    return D.SHEETS[0].exercises[0].parts[label === "b" ? 1 : 0];
  }

  function chatStatus(id) {
    if (id.startsWith("s9-")) return id === "s9-preparing" ? ["preparing", "Preparing …"] : ["error", "Not ready"];
    if (id === "s5-connecting") return ["connecting", "Connecting …"];
    if (id === "s5-error") return ["error", "Connection error"];
    if (["s5-not-connected", "s5-unavailable", "s5-dropped", "s5-part-new", "s5-part-back", "s7-dropped", "s7-mic-denied"].includes(id)) {
      return ["disconnected", "Not connected"];
    }
    if (id === "s7-connecting") return ["connecting", "Setting up voice …"];
    return ["connected", "Connected"];
  }

  function taskBlock(part, collapsed, where) {
    const bodyId = `task-body-${where}`;
    return `<div class="task-card${collapsed ? " collapsed" : ""}">
  <button type="button" class="task-toggle" data-toggle="${where === "chat" ? "chat-task" : "task"}" data-key="task-toggle-${where}" aria-expanded="${!collapsed}" aria-controls="${bodyId}">
    <span class="task-label">Part ${esc(part.label)}</span>
    <span class="task-line">${esc(part.prompt)} ${part.math}</span>
    <span class="task-toggle-text">${collapsed ? "Show the task" : "Hide the task"}</span>${icon(collapsed ? "down" : "up")}
  </button>
  <div class="task-body" id="${bodyId}"${collapsed ? " hidden" : ""}>
    <p>Exercise 1 · ${esc(D.SHEETS[0].exercises[0].title)}</p>
    <p class="task-prompt">${esc(part.prompt)}</p>
    <div class="task-math">${part.math}</div>
  </div>
</div>`;
  }

  function canvasPane(id, opts) {
    // The explanation is an overlay of the page, not a state: tapping a symbol
    // leaves voice mode, the read-aloud switch and the connection as they are.
    // s4-symbol opens it from the address.
    const chosen = Number.isInteger(opts.symbol) ? opts.symbol : id === "s4-symbol" ? 5 : -1;
    const symbolOpen = chosen >= 0;
    const symbols = D.SYMBOLS.map((s, index) => `<button type="button" class="sym${index === chosen ? " active" : ""}" data-symbol="${index}" aria-label="${esc(s.name)}" title="${esc(s.name)}" aria-expanded="${index === chosen}" aria-controls="explain" data-key="sym-${index}">${esc(s.glyph)}</button>`).join("");
    const sym = D.SYMBOLS[chosen];
    const silentNote = readAloudOn(id, opts) || VOICE_STATES.has(id)
      ? `<p class="explain-note">${icon("speakerOff")}<span>Explanations are not read aloud.</span></p>` : "";
    const explain = symbolOpen ? `<div class="explain" id="explain" role="dialog" aria-modal="false" aria-labelledby="explain-title">
      <h3 id="explain-title"><span class="explain-glyph">${esc(sym.glyph)}</span>${esc(sym.name)}</h3>
      <p>${esc(sym.explanation)}</p>
      ${silentNote}
      <button type="button" class="btn" data-toggle="symbol-close" data-key="explain-close">Close</button>
    </div>` : "";
    return `<section class="pane pane-canvas" id="pane-canvas" aria-label="Canvas">
  <div class="tools" role="toolbar" aria-label="Canvas tools">
    <button type="button" class="tool active" aria-pressed="true" aria-label="Pen" title="Pen">${icon("pen")}</button>
    <button type="button" class="tool" aria-pressed="false" aria-label="Eraser" title="Eraser">${icon("eraser")}</button>
    <button type="button" class="tool" aria-label="Undo" title="Undo">${icon("undo")}</button>
    <span class="tools-note">Canvas placeholder</span>
  </div>
  <div class="board" role="img" aria-label="${partOf(id, opts).label === "a" ? "Canvas placeholder with sample strokes" : "Canvas placeholder, empty"}">
    <svg class="strokes" viewBox="0 0 400 140" aria-hidden="true" focusable="false" preserveAspectRatio="xMinYMin meet">
      ${partOf(id, opts).label === "a" ? '<text x="24" y="64">3x − 5 = 16</text><path d="M24 84c40-6 90 6 130 0s60-6 90 2"/>' : ""}
    </svg>
  </div>
  <div class="palette" role="toolbar" aria-label="Symbol palette">${symbols}</div>
  ${explain}
</section>`;
  }

  const RECORD_STATES = new Set(["s6-recording"]);

  /** Read-aloud switch in text mode: on in its own states, otherwise as the learner left it (opts.readAloud), off in s5-ready. */
  const READ_ALOUD_STATES = new Set(["s5-read-aloud-on", "s5-reading-aloud", "s5-read-aloud-failed"]);
  function readAloudOn(id, opts) {
    return READ_ALOUD_STATES.has(id) || (id !== "s5-ready" && !!opts.readAloud && !VOICE_STATES.has(id));
  }

  function message(m, extra) {
    const who = m.role === "user" ? "You" : m.role === "assistant" ? "Tutor" : "Note";
    return `<li class="msg ${m.role}${m.spoken ? " spoken" : ""}${m.failed ? " failed" : ""}">
  <span class="who">${who}${m.spoken ? '<span class="tag">spoken</span>' : ""}</span>
  <p>${esc(m.text)}</p>${m.failed ? `<p class="msg-error">Not sent — no connection to the tutor.</p>` : ""}${extra || ""}
</li>`;
  }

  function threadFor(id, opts) {
    const label = partOf(id, opts).label;
    const a = label === "a" ? D.THREAD_1A : D.THREAD_1A.slice(0, 1);
    const spoken = D.SPOKEN[label];
    const note = (text) => ({ role: "system", text });
    const last = a.length - 1;
    const plain = (list) => list.map((m) => message(m)).join("");

    if (id.startsWith("s9-")) return "";
    if (id === "s5-connecting") return plain(a.slice(0, 1));
    if (id === "s5-part-new") {
      return plain([note("Part b has its own conversation. Your conversation on part a is kept."), a[0]]);
    }
    const sent = { role: "user", text: opts.sent || D.SENT_SAMPLE };
    const reply = { role: "assistant", text: D.REPLY };
    if (id === "s5-replied") return plain(a) + plain([sent, reply]);
    if (id === "s5-reading-aloud") {
      const reading = opts.readingStopped
        ? ""
        : `<p class="reading-aloud" role="status">${icon("speaker")}<span>Reading aloud …</span><button type="button" class="btn small" data-toggle="reading" data-key="reading-stop">${icon("stop")}<span>Stop</span></button></p>`;
      return plain(a) + message(sent) + message(reply, reading);
    }
    if (id === "s5-thinking") {
      return plain(a) + message(sent) +
        `<li class="msg assistant thinking" role="status"><span class="who">Tutor</span><p><span class="dots" aria-hidden="true"><i></i><i></i><i></i></span>Tutor is thinking …</p></li>`;
    }
    if (id === "s5-error") {
      return plain(a) + message({ ...sent, failed: true });
    }
    if (id === "s5-dropped") return plain(a) + message(note("The connection to the tutor ended. Your conversation is kept."));
    if (id === "s5-read-aloud-failed") {
      const failed = `<div class="msg-error" role="alert"><span>Reading aloud did not work.</span>${goButton("s5-reading-aloud", "Try again", "btn small", ' data-key="read-retry"')}</div>`;
      return plain(a.slice(0, last)) + message(a[last], failed);
    }
    if (id === "s7-ended") {
      return plain(a) + plain(spoken) + message(note(`Voice ended after ${D.voiceIdleSeconds} s without a turn — continuing in text.`));
    }
    if (id === "s7-hung-up") return plain(a) + plain(spoken) + message(note("Voice ended — continuing in text."));
    if (id === "s7-dropped") {
      return plain(a) + plain(spoken) + message(note("The voice connection ended unexpectedly. Your conversation is kept."));
    }
    return plain(a);
  }

  function alertFor(id) {
    if (id === "s5-error") return alertBox("The tutor could not be connected.", goButton("s5-connecting", "Reconnect", "btn", ' data-key="reconnect"'));
    if (id === "s5-unavailable") return alertBox("The tutor is not available right now. Please try again later.", goButton("s5-connecting", "Try again", "btn", ' data-key="reconnect"'));
    if (id === "s5-dropped") return alertBox("The connection to the tutor ended. Your conversation is kept.", goButton("s5-connecting", "Reconnect", "btn", ' data-key="reconnect"'));
    if (id === "s7-dropped") return alertBox("The voice connection ended unexpectedly. Continue in text, or start voice again.", goButton("s7-connecting", "Start voice again", "btn", ' data-key="voice-again"'));
    if (id === "s7-mic-denied") return alertBox("The microphone was not allowed. The tutor stays in text mode.");
    if (id === "s6-denied") return alertBox("The microphone is blocked. Allow it in your browser's site settings to dictate. You can keep typing.");
    if (id === "s6-no-mic") return alertBox("No microphone found. You can keep typing.");
    if (id === "s9-preparing-failed") {
      return alertBox("The tutor could not get ready for this part.", `${goButton("s9-preparing", "Try again", "btn", ' data-key="prep-retry"')}${goButton("s2-exercise", "Back to the parts", "btn ghost", ' data-key="prep-back"')}`);
    }
    return "";
  }

  function volumeSwitch(id, opts, voice) {
    if (!voice) {
      const on = readAloudOn(id, opts);
      const hint = id === "s5-read-aloud-on" ? '<p class="volume-note" role="status">New tutor messages will be read aloud.</p>' : "";
      return `<button type="button" class="volume-switch" role="switch" aria-checked="${on}" data-go="${on ? "s5-ready" : "s5-read-aloud-on"}" data-key="volume">
  ${icon(on ? "speaker" : "speakerOff")}<span class="vs-label">Read aloud</span><span class="vs-state">${on ? "On" : "Off"}</span><span class="track" aria-hidden="true"><span class="thumb"></span></span></button>${hint}`;
    }
    if (opts.volume === "locked") {
      return `<button type="button" class="volume-switch locked" role="switch" aria-checked="true" aria-disabled="true" aria-describedby="volume-note" data-key="volume">
  ${icon("lock")}<span class="vs-label">Read aloud</span><span class="vs-state">On</span><span class="track" aria-hidden="true"><span class="thumb"></span></span></button>
  <p class="volume-note" id="volume-note">In voice mode the tutor always speaks.</p>`;
    }
    const muted = id === "s8-volume-muted";
    return `<button type="button" class="volume-switch" role="switch" aria-checked="${!muted}" data-go="${muted ? "s8-volume" : "s8-volume-muted"}" data-key="volume">
  ${icon(muted ? "speakerOff" : "speaker")}<span class="vs-label">Tutor voice</span><span class="vs-state">${muted ? "Off" : "On"}</span><span class="track" aria-hidden="true"><span class="thumb"></span></span></button>`;
  }

  function composer(id, opts, compact) {
    const preparing = id.startsWith("s9-");
    const disconnected = chatStatus(id)[0] !== "connected";
    let value = "";
    let status = "";
    let micClass = "";
    let micLabel = "Hold to dictate";
    let level = "";
    if (id === "s6-permission") status = "Allow the microphone in your browser to dictate.";
    if (RECORD_STATES.has(id)) {
      status = "Recording … release to stop. Escape discards it.";
      micClass = " recording";
      micLabel = "Recording — release to stop";
      level = '<span class="level" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></span>';
    }
    if (id === "s6-transcribed") {
      value = "Can I start with the minus 5?";
      status = "The dictated text is in the field. Check it, then send.";
    }
    if (id === "s6-discarded") status = "Dictation discarded. Nothing was sent.";
    if (id === "s6-denied" || id === "s6-no-mic") {
      micClass = " off";
      micLabel = id === "s6-denied" ? "Dictation blocked: microphone not allowed" : "Dictation unavailable: no microphone";
    }
    let hint = disconnected ? "Not connected — sending reconnects first" : "Enter sends · Shift+Enter for a new line";
    if (id === "s5-connecting") hint = "Connecting — you can write now; sending waits until the tutor is connected.";
    if (id === "s6-ready") hint = "Hold the microphone button, or hold Space on it, to dictate.";
    if (preparing) hint = id === "s9-preparing" ? "You can write now and send once the tutor is ready." : "Sending works once the tutor is ready.";
    const sendDisabled = preparing ? ' aria-disabled="true"' : "";
    const placeholder = compact ? "Type instead — it joins the same conversation" : "Ask the tutor …";
    return `<form class="composer${compact ? " compact" : ""}" data-submit-go="s5-thinking">
  ${status ? `<p class="dictation-status${RECORD_STATES.has(id) ? " live" : ""}" role="status">${RECORD_STATES.has(id) ? '<span class="rec-dot" aria-hidden="true"></span>' : ""}${esc(status)}</p>` : ""}
  <label class="sr-only" for="composer-input">Message to the tutor</label>
  <div class="composer-row">
    <textarea id="composer-input" rows="${compact ? 1 : 2}" placeholder="${esc(placeholder)}" data-key="composer">${esc(value)}</textarea>
    ${compact ? "" : `<button type="button" class="mic${micClass}" data-ptt data-key="mic" aria-label="${esc(micLabel)}" title="${esc(micLabel)}"${RECORD_STATES.has(id) ? ' aria-pressed="true"' : ""}>${icon(micClass === " off" ? "micOff" : "mic")}${level}</button>`}
    <button type="submit" class="btn primary send" data-key="send"${sendDisabled}>${icon("send")}<span>Send</span></button>
  </div>
  ${compact ? "" : `<p class="composer-hint">${esc(hint)}</p>`}
</form>`;
  }

  function voiceView(id, opts) {
    const turn = id === "s7-connecting" ? "connecting"
      : id === "s7-thinking" ? "thinking"
      : id === "s7-speaking" || id === "s8-volume" || id === "s8-volume-muted" ? "speaking"
      : "listening";
    const label = { connecting: "Setting up voice …", listening: "Listening …", thinking: "Thinking …", speaking: "Tutor is speaking" }[turn];
    const muted = id === "s8-volume-muted" && opts.volume === "mute";
    const caption = D.SPOKEN[partOf(id, opts).label];
    const lines = turn === "connecting" ? [] : turn === "listening" || turn === "thinking" ? caption.slice(0, 2) : caption;
    const countdown = id === "s7-countdown"
      ? `<p class="countdown" role="status">Voice ends in 3 s without a turn</p><div class="meter" aria-hidden="true"><span></span></div>`
      : "";
    const stop = turn === "speaking" ? goButton("s7-listening", `${icon("stop")}<span>Stop tutor</span>`, "btn", ' data-key="stop-tutor"') : "";
    return `<div class="voice-stage" data-turn="${turn}">
  <div class="ball${muted ? " muted" : ""}" aria-hidden="true"><span></span></div>
  <p class="ball-state" role="status">${esc(label)}${muted ? " — voice muted, read the captions" : ""}</p>
  ${countdown}
  ${stop}
</div>
<div class="captions" aria-label="Captions" aria-live="polite">
  ${lines.map((m) => `<p class="cap ${m.role}"><span class="who">${m.role === "user" ? "You" : "Tutor"}</span>${esc(m.text)}</p>`).join("")}
</div>`;
  }

  function chatPane(id, opts) {
    const voice = VOICE_STATES.has(id);
    const [statusKey, statusText] = chatStatus(id);
    const part = partOf(id, opts);
    const preparing = id.startsWith("s9-");
    const collapsed = !!opts.chatCollapsed;
    const voiceStart = preparing
      ? `<button type="button" class="btn voice-start" aria-disabled="true" aria-label="Start voice mode" data-key="voice-start">${icon("wave")}<span class="long">Start voice mode</span><span class="short">Voice</span></button>`
      : goButton("s7-connecting", `${icon("wave")}<span class="long">Start voice mode</span><span class="short">Voice</span>`, "btn voice-start", ' aria-label="Start voice mode" data-key="voice-start"');
    const actions = voice
      ? `${volumeSwitch(id, opts, true)}${goButton("s7-hung-up", `${icon("close")}<span>End voice</span>`, "btn danger", ' data-key="voice-end"')}`
      : `${volumeSwitch(id, opts, false)}${voiceStart}`;
    let body;
    if (collapsed) {
      // Only shown in the tab layout, where the chat tab would otherwise be a dead end.
      body = `<div class="chat-reopen"><button type="button" class="btn primary" data-toggle="chat" data-key="chat-reopen" aria-expanded="false" aria-controls="pane-chat">${icon("chat")}<span>Open tutor</span></button></div>`;
    } else if (voice) {
      body = voiceView(id, opts) + composer(id, opts, true);
    } else if (preparing) {
      body = `${alertFor(id)}${id === "s9-preparing" ? `<div class="prep">${busy("Getting the tutor ready for this part …")}<p class="muted">You can already read the task and work on the canvas.</p></div>` : ""}${composer(id, opts, false)}`;
    } else {
      body = `${alertFor(id)}<ol class="thread" role="log" aria-label="Conversation">${threadFor(id, opts)}</ol>${composer(id, opts, false)}`;
    }
    return `<section class="pane pane-chat${voice ? " voice" : ""}${collapsed ? " collapsed" : ""}" id="pane-chat" aria-label="Tutor chat">
  <header class="chat-head">
    <div class="chat-title">
      <h2>${voice ? "Voice mode" : "Tutor"}</h2>
      <span class="status" data-status="${statusKey}" role="status"><span class="dot" aria-hidden="true"></span>${esc(statusText)}</span>
      <button type="button" class="btn ghost icon-only chat-collapse" data-toggle="chat" data-key="chat-collapse" aria-expanded="${!collapsed}" aria-controls="pane-chat" aria-label="${collapsed ? "Open tutor" : "Collapse tutor"}" title="${collapsed ? "Open tutor" : "Collapse tutor"}">${icon(collapsed ? "up" : "down")}</button>
    </div>
    <div class="chat-task">${taskBlock(part, !opts.chatTaskOpen, "chat")}</div>
    ${collapsed ? "" : `<div class="chat-actions">${actions}</div>`}
  </header>
  ${body}
</section>`;
  }

  function chatRail(id) {
    const [statusKey, statusText] = chatStatus(id);
    return `<button type="button" class="chat-rail" data-toggle="chat" data-key="chat-rail" aria-expanded="false" aria-controls="pane-chat" aria-label="Open tutor — ${esc(statusText)}">
  ${icon("back")}<span class="status" data-status="${statusKey}"><span class="dot" aria-hidden="true"></span></span><span class="rail-label">Tutor</span></button>`;
  }

  function voiceMini(id) {
    if (!VOICE_STATES.has(id)) return "";
    const label = id === "s7-connecting" ? "Setting up voice …" : id === "s7-thinking" ? "Thinking …"
      : id === "s7-speaking" || id.startsWith("s8-") ? "Tutor is speaking" : "Listening …";
    return `<div class="voice-mini" role="status">
  <span class="ball mini" aria-hidden="true"><span></span></span><span class="voice-mini-label">${esc(label)}</span>
  <button type="button" class="btn small" data-tab="chat" data-key="mini-open">Open chat</button>
  ${goButton("s7-hung-up", "End voice", "btn small danger", ' data-key="mini-end"')}
</div>`;
  }

  function workspace(id, opts) {
    const state = byId.get(id);
    const part = partOf(id, opts);
    const ex = D.SHEETS[0].exercises[0];
    const tab = opts.tab || state.focus || "canvas";
    const taskCollapsed = opts.taskCollapsed === undefined ? id === "s4-task-collapsed" : opts.taskCollapsed;
    const chatCollapsed = opts.chatCollapsed === undefined ? id === "s4-chat-collapsed" : opts.chatCollapsed;
    const o = { ...opts, taskCollapsed, chatCollapsed };
    const [statusKey, statusText] = chatStatus(id);
    const parts = ex.parts.map((p) => {
      const target = p.label === "a" ? "s5-part-back" : p.label === "b" ? "s5-part-new" : "s9-preparing";
      const current = p.id === part.id;
      return `<a class="part-chip" href="${buildHash(target, opts)}"${current ? ' aria-current="true"' : ""} aria-label="Part ${p.label}">${p.label}</a>`;
    }).join("");
    const tabButton = (key, label, ic, extra) =>
      `<button type="button" role="tab" class="tab" id="tab-${key}" data-tab="${key}" data-key="tab-${key}" aria-selected="${tab === key}" aria-controls="pane-${key}"${tab === key ? "" : ' tabindex="-1"'}>${icon(ic)}<span>${label}</span>${extra || ""}</button>`;
    return `<div class="ws" data-layout="${opts.layout}" data-open-tab="${tab}" data-chat="${chatCollapsed ? "collapsed" : "open"}" data-voice="${VOICE_STATES.has(id) ? "on" : "off"}">
  <header class="ws-bar">
    <a class="btn ghost back-btn" href="${buildHash("s2-exercise", opts)}" aria-label="Back to the parts">${icon("back")}<span class="wide-only">Parts</span></a>
    <div class="ws-title"><span class="crumb">${esc(D.SHEETS[0].title)}</span><h1 tabindex="-1">Exercise ${ex.number} · part ${esc(part.label)}</h1></div>
    <nav class="part-switch" aria-label="Parts of exercise ${ex.number}">${parts}</nav>
  </header>
  <div class="ws-tabs" role="tablist" aria-label="Workspace">
    ${tabButton("task", "Task", "task")}
    ${tabButton("canvas", "Canvas", "canvas")}
    ${tabButton("chat", "Chat", "chat", `<span class="status" data-status="${statusKey}"><span class="dot" aria-hidden="true"></span><span class="sr-only">${esc(statusText)}</span></span>`)}
  </div>
  <div class="ws-body">
    <section class="pane pane-task" id="pane-task" aria-label="Task">${taskBlock(part, taskCollapsed, "top")}</section>
    ${canvasPane(id, o)}
    ${chatCollapsed ? chatRail(id) : ""}
    ${chatPane(id, o)}
  </div>
  ${voiceMini(id)}
</div>`;
  }

  // ---------------------------------------------------------------- render

  const RENDERERS = {};
  const register = (ids, fn) => ids.forEach((id) => { RENDERERS[id] = fn; });
  register(["s1-sign-in", "s1-signing-in", "s1-sign-in-failed"], signIn);
  register(["s2-sheets", "s2-sheets-loading", "s2-sheets-failed", "s2-sheets-empty"], sheetsPage);
  register(["s2-sheet"], sheetPage);
  register(["s2-exercise"], exercisePage);
  register(["s2-upload", "s2-reading", "s2-upload-failed"], uploadPage);
  register(["s2-uncertain"], uncertainPage);
  register(["s3-sessions", "s3-sessions-empty"], sessionsPage);
  register(STATES.filter((s) => /^s[4-9]-/.test(s.id)).map((s) => s.id), workspace);

  function render(id, opts) {
    const o = { ...DEFAULTS, ...(opts || {}) };
    const fn = RENDERERS[id];
    if (!fn || !byId.has(id)) {
      return `<div class="screen" data-state="unknown"><main class="center-page" id="main"><div class="card"><h1 tabindex="-1">Unknown state</h1><p>There is no state with this address. Open the prototype bar to pick one.</p></div></main></div>`;
    }
    return `<div class="screen" data-state="${id}" data-page="${byId.get(id).page}">${fn(id, o)}</div>`;
  }

  /** The part a workspace state shows ("a", "b"), or null outside the workspace. */
  function partLabel(id, part) {
    return /^s[4-9]-/.test(id) && byId.has(id) ? partOf(id, { part }).label : null;
  }

  root.PrototypeRender = {
    render,
    partLabel,
    fixedPart,
    READ_ALOUD_STATES,
    resolveHash,
    buildHash,
    DEFAULTS,
    LAYOUTS,
    VOLUMES,
    RENDERED_IDS: Object.keys(RENDERERS),
    PAGES,
    STATES,
  };
})(typeof window !== "undefined" ? window : globalThis);
