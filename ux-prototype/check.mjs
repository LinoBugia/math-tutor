#!/usr/bin/env node
/*
 * Check of the UX prototype. Node standard library only.
 *
 *   node ux-prototype/check.mjs
 *
 * 1. Pages: every page S1 to S9 has at least one state in states.js; the list
 *    is not empty, and every entry is complete.
 * 2. Reachability: every id renders as its own state, its address with "#"
 *    leads back to it, every rendered state has an entry in the list, and every
 *    link and button of a rendered state leads to a known state.
 * 3. Words: no file of the prototype, and no file name, carries a word for the
 *    reference answer of an exercise. The stems are those the client's name
 *    guards reject (scripts/spuren.ts and tests/oracle-reentry.test.ts); the
 *    pattern below writes them with a bracket so this file does not name them.
 *    Names and contents are normalised to NFC first, so a decomposed umlaut
 *    counts too. Nor does any file load from the network, and index.html
 *    carries the content security policy that forbids it.
 *
 * Exit code 0 when everything holds, 1 otherwise. A check over an empty set
 * fails.
 */
import { readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const here = dirname(fileURLToPath(import.meta.url));
const PAGES = ["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9"];
const FORBIDDEN_STEMS = /s[o]lution|l(oe|ö)sung|s[o]lved/i;
const NETWORK = [
  { name: "web address", pattern: /h[t]tps?:\/\/|w[s]s?:\/\//i },
  { name: "protocol-relative address", pattern: /(src|href)\s*=\s*["']\/\//i },
  { name: "network call", pattern: /\bf[e]tch\s*\(|XMLHttp[R]equest|new\s+Web[S]ocket|E[v]entSource|sendB[e]acon|\bi[m]port\s*\(/ },
  { name: "remote stylesheet import", pattern: /@i[m]port\s+url/i },
  { name: "remote url() in a stylesheet", pattern: /u[r]l\(\s*["']?\s*(\/\/|[a-z][a-z0-9+.-]*:)/i },
];

const failures = [];
const fail = (message) => failures.push(message);

// ------------------------------------------------------------- load list

const context = vm.createContext({ console });
for (const file of ["states.js", "data.js", "render.js"]) {
  vm.runInContext(readFileSync(join(here, file), "utf8"), context, { filename: file });
}
const STATES = context.PROTOTYPE_STATES;
const R = context.PrototypeRender;

// ---------------------------------------------------------------- 1. pages

if (!Array.isArray(STATES) || STATES.length === 0) {
  fail("the state list is empty");
}
const states = Array.isArray(STATES) ? STATES : [];
const ids = new Set();
for (const s of states) {
  if (!/^s[1-9]-[a-z0-9-]+$/.test(s.id || "")) fail(`bad id: ${JSON.stringify(s.id)}`);
  if (ids.has(s.id)) fail(`id twice: ${s.id}`);
  ids.add(s.id);
  if (!PAGES.includes(s.page)) fail(`${s.id}: unknown page ${JSON.stringify(s.page)}`);
  else if (s.id.slice(0, 2) !== s.page.toLowerCase()) fail(`${s.id}: id does not start with its page ${s.page}`);
  if (typeof s.sentence !== "string" || s.sentence.trim().length < 10) fail(`${s.id}: no sentence`);
  if (s.hash !== `#${s.id}`) fail(`${s.id}: address is ${JSON.stringify(s.hash)}, not "#${s.id}"`);
  if (!("extension" in s)) fail(`${s.id}: no extension field`);
  else if (s.extension !== null) {
    const { port, host } = s.extension;
    const ok = (v) => v === null || (typeof v === "string" && v.trim().length > 0);
    if (!ok(port) || !ok(host) || (port === null && host === null)) fail(`${s.id}: extension must name port or host, or be null`);
  }
}
const perPage = Object.fromEntries(PAGES.map((p) => [p, states.filter((s) => s.page === p).length]));
for (const page of PAGES) {
  if (perPage[page] === 0) fail(`page ${page} has no state`);
}

// --------------------------------------------------------- 2. reachability

const targets = (html) => {
  const found = [];
  for (const m of html.matchAll(/href="#([^"?]*)(\?[^"]*)?"/g)) found.push(m[1]);
  for (const m of html.matchAll(/data-(?:go|submit-go)="([^"]*)"/g)) found.push(m[1]);
  return found;
};

let rendered = 0;
let links = 0;
const variantSets = [];
for (const layout of R ? R.LAYOUTS : []) for (const volume of R.VOLUMES) variantSets.push({ layout, volume });
if (!R) fail("render.js does not define PrototypeRender");
if (R && variantSets.length === 0) fail("no layout or volume variants");

for (const s of states) {
  if (!R) break;
  const parsed = R.resolveHash(s.hash);
  if (!parsed.known || parsed.id !== s.id) fail(`${s.id}: its address resolves to ${JSON.stringify(parsed.id)}`);
  if (s.next !== undefined && !ids.has(s.next)) fail(`${s.id}: next state ${s.next} is unknown`);
  for (const v of variantSets) {
    const html = R.render(s.id, v);
    const back = R.resolveHash(R.buildHash(s.id, v));
    if (back.id !== s.id || back.opts.layout !== v.layout || back.opts.volume !== v.volume) {
      fail(`${s.id}: address with ${v.layout}/${v.volume} does not lead back`);
    }
    if (!html.includes(`data-state="${s.id}"`)) {
      fail(`${s.id} (${v.layout}/${v.volume}): does not render as itself`);
      continue;
    }
    rendered += 1;
    for (const t of targets(html)) {
      links += 1;
      if (!ids.has(t)) fail(`${s.id}: link to unknown state ${JSON.stringify(t)}`);
    }
  }
}
for (const id of R ? R.RENDERED_IDS : []) {
  if (!ids.has(id)) fail(`rendered state ${id} is missing from the list`);
}
if (R && R.resolveHash("#no-such-state").known) fail("an unknown address counts as known");
if (states.length > 0 && links === 0) fail("no links found in any state");

// --------------------------------------------------------------- 3. words

function walk(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) out.push(...walk(path));
    else out.push(path);
  }
  return out;
}
const files = walk(here);
if (files.length === 0) fail("the prototype has no files");
let scanned = 0;
for (const path of files) {
  const rel = relative(here, path);
  if (FORBIDDEN_STEMS.test(rel.normalize("NFC"))) fail(`file name carries a forbidden stem: ${rel}`);
  const text = readFileSync(path, "utf8").normalize("NFC");
  scanned += 1;
  text.split("\n").forEach((line, index) => {
    const word = line.match(FORBIDDEN_STEMS);
    if (word) fail(`${rel}:${index + 1}: forbidden word "${word[0]}"`);
    for (const rule of NETWORK) {
      if (rule.pattern.test(line)) fail(`${rel}:${index + 1}: ${rule.name}`);
    }
  });
}
const indexPath = files.find((f) => relative(here, f) === "index.html");
if (!indexPath) {
  fail("index.html is missing");
} else {
  const csp = readFileSync(indexPath, "utf8").match(/<meta\s+http-equiv="Content-Security-Policy"\s+content="([^"]*)"/i);
  if (!csp) fail("index.html has no content security policy");
  else if (!/(^|;)\s*default-src\s+'none'\s*(;|$)/.test(csp[1])) fail("the content security policy of index.html lacks default-src 'none'");
}

// ----------------------------------------------------------------- report

console.log(`states: ${states.length} · pages: ${PAGES.map((p) => `${p}=${perPage[p]}`).join(" ")}`);
console.log(`rendered: ${rendered} (states × ${variantSets.length} variant sets) · links checked: ${links}`);
console.log(`files scanned for words and network: ${scanned}`);
if (failures.length > 0) {
  console.log(`FAILED — ${failures.length} problem(s):`);
  for (const f of failures) console.log(`  - ${f}`);
  process.exit(1);
}
console.log("OK — every page has a state, every state is reachable, no forbidden word, no network, the CSP stands.");
