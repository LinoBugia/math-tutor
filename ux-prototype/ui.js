/*
 * Wiring of the prototype in the browser: the address with "#" picks the
 * state, the prototype bar lists every state and switches the variants, and
 * the controls of the product move between states. Nothing is sent anywhere:
 * no network, no microphone, no sound.
 */
(function () {
  "use strict";

  const R = window.PrototypeRender;
  const app = document.getElementById("app");
  const bar = document.getElementById("proto-bar");

  let current = { id: "", opts: {} };
  let local = {};
  let focusKey = null;
  let pttActive = false;
  let barOpen = false;

  // What the learner typed, per part ("a", "b"): kept across every redraw, tab,
  // collapse, variant and mode switch, and restored when the part comes back.
  const drafts = {};
  let drawnPart = null;
  // The part the learner is on: set by a state that names its part, kept by the
  // workspace states that do not, dropped when the learner leaves the workspace.
  let part = null;
  let dictationCaret = null;
  // The last message sent, and the read-aloud switch as the learner left it.
  let sent = null;
  let readAloud = false;
  const DICTATED = "Can I start with the minus 5?";

  function stateOf(id) {
    return R.STATES.find((s) => s.id === id);
  }

  function variants() {
    return { layout: current.opts.layout, volume: current.opts.volume };
  }

  function go(id, extra) {
    const hash = R.buildHash(id, { ...variants(), ...(extra || {}) });
    if (location.hash === hash) {
      route();
    } else {
      location.hash = hash;
    }
  }

  function keepDraft() {
    const field = document.getElementById("composer-input");
    if (field && drawnPart) drafts[drawnPart] = field.value;
  }

  function draw() {
    keepDraft();
    app.innerHTML = R.render(current.id, { ...current.opts, ...local, sent, readAloud, part });
    drawnPart = R.partLabel(current.id, part);
    const field = document.getElementById("composer-input");
    if (field && drawnPart && drafts[drawnPart] !== undefined) field.value = drafts[drawnPart];
    // A chat shows its newest lines: scroll the thread and the captions to the end.
    const toEnd = () => { for (const list of app.querySelectorAll(".thread, .captions")) list.scrollTop = list.scrollHeight; };
    toEnd();
    requestAnimationFrame(toEnd);
    drawBar();
    const target = focusKey && app.querySelector(`[data-key="${focusKey}"]`);
    if (target) target.focus({ preventScroll: true });
    focusKey = null;
    return Boolean(target);
  }

  let firstRoute = true;

  function route() {
    const parsed = R.resolveHash(location.hash || "#s1-sign-in");
    const changed = parsed.id !== current.id;
    current = { id: parsed.known ? parsed.id : "unknown", opts: parsed.opts };
    if (changed) local = {};
    if (R.fixedPart(current.id)) part = R.fixedPart(current.id);
    else if (!R.partLabel(current.id)) part = null;
    if (R.READ_ALOUD_STATES.has(current.id)) readAloud = true;
    if (current.id === "s5-ready") readAloud = false;
    const restored = draw();
    if (changed && !restored && !firstRoute) {
      const heading = app.querySelector("h1[tabindex]");
      if (heading) heading.focus({ preventScroll: true });
    }
    firstRoute = false;
  }

  // ------------------------------------------------------------ the bar

  function esc(text) {
    return String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function extensionText(ext) {
    if (!ext) return "No extension of port or host";
    return [ext.port && `Port: ${ext.port}`, ext.host && `Host: ${ext.host}`].filter(Boolean).join(" · ");
  }

  /** With the read-aloud switch on, the reply to a sent message is read aloud. */
  function nextOf(state) {
    return state.id === "s5-thinking" && readAloud ? "s5-reading-aloud" : state.next;
  }

  function drawBar() {
    const state = stateOf(current.id);
    const v = variants();
    const groups = Object.keys(R.PAGES).map((page) => {
      const items = R.STATES.filter((s) => s.page === page).map((s) =>
        `<li><a href="${R.buildHash(s.id, v)}"${s.id === current.id ? ' aria-current="page"' : ""}><code>${esc(s.id)}</code><span>${esc(s.sentence)}</span>${s.extension ? '<em class="ext">needs extension</em>' : ""}</a></li>`).join("");
      return `<section><h3>${page} · ${esc(R.PAGES[page])}</h3><ul>${items}</ul></section>`;
    }).join("");
    const radio = (name, value, label, checked) =>
      `<label class="pv-option"><input type="radio" name="${name}" value="${value}"${checked ? " checked" : ""}> ${label}</label>`;
    const nextId = state && state.next ? nextOf(state) : null;
    const next = nextId
      ? `<button type="button" class="pb-next" data-proto-next="${nextId}">Next state ▸ <code>${esc(nextId)}</code></button>` : "";
    bar.innerHTML = `<div class="pb-row">
  <button type="button" class="pb-toggle" aria-expanded="${barOpen}" aria-controls="pb-drawer">Prototype ${barOpen ? "▴" : "▾"}</button>
  <span class="pb-current"><code>${esc(current.id)}</code>${state ? ` <span class="pb-page">${state.page} · ${esc(R.PAGES[state.page])}</span>` : ""}</span>
  <span class="pb-variants"><span class="long">Layout: <b>${v.layout === "tabs" ? "V-T tabs" : "V-K header"}</b> · Volume: <b>${v.volume === "locked" ? "V-A locked" : "V-B mute"}</b></span><span class="short"><b>${v.layout === "tabs" ? "V-T" : "V-K"}</b> · <b>${v.volume === "locked" ? "V-A" : "V-B"}</b></span></span>
  ${next}
</div>
<div class="pb-drawer" id="pb-drawer"${barOpen ? "" : " hidden"}>
  <div class="pb-info">
    ${state ? `<p><b>${esc(state.id)}</b> — ${esc(state.sentence)}</p><p class="pb-ext">${esc(extensionText(state.extension))}</p>` : "<p>Unknown address.</p>"}
    <fieldset><legend>S4 layout on tablet and phone</legend>
      ${radio("layout", "tabs", "V-T: tabs Task / Canvas / Chat", v.layout === "tabs")}
      ${radio("layout", "header", "V-K: task as header line in the chat", v.layout === "header")}
    </fieldset>
    <fieldset><legend>S8 volume in voice mode</legend>
      ${radio("volume", "locked", "V-A: on and locked", v.volume === "locked")}
      ${radio("volume", "mute", "V-B: mute switch for the tutor's voice", v.volume === "mute")}
    </fieldset>
    <p class="pb-note">Prototype with invented data. No sign-in, no host, no microphone, no sound.</p>
  </div>
  <nav class="pb-list" aria-label="All states">${groups}</nav>
</div>`;
  }

  bar.addEventListener("click", (event) => {
    const toggle = event.target.closest(".pb-toggle");
    if (toggle) {
      barOpen = !barOpen;
      drawBar();
      bar.querySelector(".pb-toggle").focus();
      return;
    }
    const next = event.target.closest("[data-proto-next]");
    if (next) go(next.getAttribute("data-proto-next"));
  });

  bar.addEventListener("change", (event) => {
    const input = event.target;
    if (input.name !== "layout" && input.name !== "volume") return;
    const v = { ...variants(), [input.name]: input.value };
    const hash = R.buildHash(current.id, { ...v, symbol: Number.isInteger(local.symbol) ? local.symbol : current.opts.symbol });
    history.replaceState(null, "", hash);
    current.opts = { ...current.opts, ...v };
    draw();
    const again = bar.querySelector(`input[name="${input.name}"][value="${input.value}"]`);
    if (again) again.focus();
  });

  // ------------------------------------------------------ product controls

  app.addEventListener("click", (event) => {
    const el = event.target.closest("[data-go], [data-tab], [data-toggle], [data-symbol]");
    if (!el) return;
    if (el.getAttribute("aria-disabled") === "true") {
      event.preventDefault();
      return;
    }
    const key = el.getAttribute("data-key");
    if (el.hasAttribute("data-symbol")) {
      local.symbol = Number(el.getAttribute("data-symbol"));
      focusKey = "explain-close";
      draw();
      return;
    }
    if (el.hasAttribute("data-go")) {
      focusKey = key;
      go(el.getAttribute("data-go"));
      return;
    }
    if (el.hasAttribute("data-tab")) {
      local.tab = el.getAttribute("data-tab");
      focusKey = key && key.startsWith("tab-") ? key : `tab-${local.tab}`;
      draw();
      return;
    }
    const what = el.getAttribute("data-toggle");
    if (what === "symbol-close") {
      closeSymbol();
      return;
    }
    if (what === "task") local.taskCollapsed = el.getAttribute("aria-expanded") === "true";
    if (what === "chat-task") local.chatTaskOpen = el.getAttribute("aria-expanded") !== "true";
    if (what === "chat") local.chatCollapsed = el.getAttribute("aria-expanded") === "true";
    if (what === "reading") local.readingStopped = true;
    focusKey = what === "chat" ? (local.chatCollapsed ? "chat-rail" : "chat-collapse") : what === "reading" ? "volume" : key;
    draw();
  });

  app.addEventListener("submit", (event) => {
    const form = event.target.closest("[data-submit-go]");
    if (!form) return;
    event.preventDefault();
    const send = form.querySelector('[type="submit"]');
    if (send && send.getAttribute("aria-disabled") === "true") return;
    const field = form.querySelector("#composer-input");
    const text = field ? field.value.trim() : "";
    if (text) sent = text;
    if (field) field.value = "";
    keepDraft();
    focusKey = "composer";
    go(form.getAttribute("data-submit-go"));
  });

  app.addEventListener("keydown", (event) => {
    const target = event.target;
    if (target.id === "composer-input" && event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      target.form.requestSubmit();
      return;
    }
    if (target.getAttribute && target.getAttribute("role") === "tab" && (event.key === "ArrowRight" || event.key === "ArrowLeft")) {
      const tabs = [...app.querySelectorAll('[role="tab"]')];
      const index = tabs.indexOf(target);
      const next = tabs[(index + (event.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
      local.tab = next.getAttribute("data-tab");
      focusKey = next.getAttribute("data-key");
      draw();
      event.preventDefault();
      return;
    }
    if (target.hasAttribute && target.hasAttribute("data-ptt") && (event.key === " " || event.key === "Enter")) {
      event.preventDefault();
      if (!event.repeat && current.id !== "s6-recording") startDictation();
    }
  });

  app.addEventListener("keyup", (event) => {
    if (pttActive && (event.key === " " || event.key === "Enter")) stopDictation("s6-transcribed");
  });

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (pttActive || current.id === "s6-recording") {
      stopDictation("s6-discarded");
    } else if (app.querySelector(".explain")) {
      closeSymbol();
    } else if (barOpen) {
      barOpen = false;
      drawBar();
      bar.querySelector(".pb-toggle").focus();
    }
  });

  function closeSymbol() {
    const open = Number.isInteger(local.symbol) ? local.symbol : Number.isInteger(current.opts.symbol) ? current.opts.symbol : 5;
    focusKey = `sym-${open}`;
    if (current.id === "s4-symbol") {
      go("s4-workspace");
      return;
    }
    local.symbol = -1;
    draw();
  }

  // Push-to-talk: hold the microphone button (pointer, Space or Enter).
  // The typed text stays; the dictated words go in at the caret.
  function startDictation() {
    const blocked = current.id === "s6-denied" || current.id === "s6-no-mic";
    if (blocked) return;
    const field = document.getElementById("composer-input");
    dictationCaret = field ? [field.selectionStart, field.selectionEnd] : null;
    pttActive = true;
    focusKey = "mic";
    go("s6-recording");
  }

  function stopDictation(target) {
    pttActive = false;
    if (target === "s6-transcribed" && drawnPart) {
      const field = document.getElementById("composer-input");
      const text = field ? field.value : drafts[drawnPart] || "";
      const [start, end] = dictationCaret || [text.length, text.length];
      const before = text.slice(0, start);
      const after = text.slice(end);
      const gapBefore = before && !/\s$/.test(before) ? " " : "";
      const gapAfter = after && !/^\s/.test(after) ? " " : "";
      if (field) field.value = before + gapBefore + DICTATED + gapAfter + after;
    }
    dictationCaret = null;
    focusKey = "mic";
    go(target);
  }

  app.addEventListener("pointerdown", (event) => {
    const mic = event.target.closest("[data-ptt]");
    if (!mic || event.button !== 0) return;
    event.preventDefault();
    startDictation();
  });

  document.addEventListener("pointerup", () => {
    if (pttActive) stopDictation("s6-transcribed");
  });

  window.addEventListener("hashchange", route);
  route();
})();
