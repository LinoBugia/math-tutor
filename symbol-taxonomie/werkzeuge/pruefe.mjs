/**
 * Sachpruefung der Stammdaten. Prueft die Akzeptanzkriterien 2 bis 7 aus
 * Auftrag 33 maschinell — nichts davon wird behauptet.
 *
 *  K2  hoechstens 40 Klassen, beide Achsen belegt
 *  K3  jedes Symbol hat mindestens eine Klasse
 *  K4  jede class_id existiert in klassen.json
 *  K5  latex, label und explanation gefuellt, keine Platzhalter — JE SPRACHE
 *  K8  die deklarierte Fallback-Sprache ist vollstaendig (Auftrag 34 §4.3)
 *  K6  jedes latex ist KaTeX-faehig (KaTeX 0.16.47, dieselbe Version wie der Client)
 *  K7  der heutige Symbolbestand des Clients ist enthalten — in beide Richtungen
 */
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { pruefeKatex, KATEX_VERSION } from "./katex-check.mjs";
import { pruefeVollstaendigkeit } from "./vollstaendigkeit.mjs";

const HIER = dirname(fileURLToPath(import.meta.url));
const WURZEL = join(HIER, "..");
const CLIENT = join(WURZEL, "..", "math-tutor-poc");
// math-formulas-reference-list.md moved from the old project root into this tree.
const PROJEKT = WURZEL;

const klassenDatei = JSON.parse(readFileSync(join(WURZEL, "klassen.json"), "utf8"));
const symbolDatei = JSON.parse(readFileSync(join(WURZEL, "symbole.json"), "utf8"));
const klassen = klassenDatei.klassen;
const symbole = symbolDatei.symbole;

const zeilen = [];
let fehler = 0;
const sage = (s) => { zeilen.push(s); console.log(s); };
const pruefung = (name, ok, text) => {
  if (!ok) fehler++;
  sage(`${ok ? "OK  " : "FEHL"}  ${name}: ${text}`);
};

sage(`Pruefung der Symbolstammdaten — ${new Date().toISOString().slice(0, 10)}`);
sage(`KaTeX ${KATEX_VERSION} (aus ${CLIENT}/node_modules/katex)`);
sage("");

// --- K2 ---------------------------------------------------------------------
const proAchse = { fach: 0, stufe: 0 };
for (const k of klassen) proAchse[k.axis]++;
pruefung("K2 Klassenzahl", klassen.length <= 40,
  `${klassen.length} Klassen (Grenze 40) — fach ${proAchse.fach}, stufe ${proAchse.stufe}`);
pruefung("K2 beide Achsen", proAchse.fach > 0 && proAchse.stufe > 0, "beide Achsen belegt");
const klassenIds = new Set(klassen.map((k) => k.id));
pruefung("K2 Klassen-ids eindeutig", klassenIds.size === klassen.length,
  `${klassenIds.size} eindeutige von ${klassen.length}`);

// --- K3 / K4 ----------------------------------------------------------------
const verwaist = symbole.filter((s) => s.class_ids.length === 0).map((s) => s.id);
pruefung("K3 kein verwaistes Symbol", verwaist.length === 0,
  verwaist.length === 0 ? "jedes Symbol traegt mindestens eine Klasse" : verwaist.join(", "));

const unbekannt = [];
for (const s of symbole) {
  for (const c of s.class_ids) if (!klassenIds.has(c)) unbekannt.push(`${s.id} -> ${c}`);
}
pruefung("K4 Klassenverweise", unbekannt.length === 0,
  unbekannt.length === 0 ? "alle class_ids existieren in klassen.json" : unbekannt.join(", "));

const symbolIds = new Set(symbole.map((s) => s.id));
pruefung("K4 Symbol-ids eindeutig", symbolIds.size === symbole.length,
  `${symbolIds.size} eindeutige von ${symbole.length}`);

// Gleiches latex zweimal bedeutet in der Palette zwei Tasten mit demselben
// Zeichen und zwei verschiedenen i-Texten. Das ist kein Schoenheitsfehler.
const nachLatex = new Map();
for (const s2 of symbole) {
  if (!nachLatex.has(s2.latex)) nachLatex.set(s2.latex, []);
  nachLatex.get(s2.latex).push(s2.id);
}
const doppelt = [...nachLatex].filter(([, g]) => g.length > 1);
pruefung("K4 latex eindeutig", doppelt.length === 0,
  doppelt.length === 0
    ? "kein latex-Wert kommt zweimal vor"
    : doppelt.map(([l, g]) => `${l}: ${g.join(" / ")}`).join(", "));

// --- K5 ---------------------------------------------------------------------
//
// Seit Auftrag 34 laeuft die Pruefung ueber ALLE Sprachen eines Feldes, nicht
// ueber ein Suffixfeld: ein Platzhalter in der zweiten Sprache waere sonst
// ungeprueft, und genau dort wird er beim Uebersetzen entstehen.
const PLATZHALTER = /(\bTODO\b|\bTBD\b|\bFIXME\b|\bXXX\b|\?\?\?|#\?)/i;
const luecken = [];
let gepruefteTexte = 0;
for (const s of symbole) {
  if (typeof s.latex !== "string" || s.latex.trim().length === 0) luecken.push(`${s.id}.latex leer`);
  else if (PLATZHALTER.test(s.latex)) luecken.push(`${s.id}.latex enthaelt einen Platzhalter`);
  for (const feld of ["label", "explanation"]) {
    const karte = s[feld];
    if (typeof karte !== "object" || karte === null || Object.keys(karte).length === 0) {
      luecken.push(`${s.id}.${feld} ist kein gefuelltes Sprachobjekt`);
      continue;
    }
    for (const [locale, text] of Object.entries(karte)) {
      gepruefteTexte++;
      if (typeof text !== "string" || text.trim().length === 0) {
        luecken.push(`${s.id}.${feld}.${locale} leer`);
      } else if (PLATZHALTER.test(text)) {
        luecken.push(`${s.id}.${feld}.${locale} enthaelt einen Platzhalter`);
      }
    }
  }
  if (s.quelle.length === 0) luecken.push(`${s.id}.quelle leer`);
}
// Untergrenze: zwei Textfelder je Symbol, mindestens in einer Sprache.
if (gepruefteTexte < symbole.length * 2) {
  luecken.push(`nur ${gepruefteTexte} Texte geprueft, erwartet mindestens ${symbole.length * 2}`);
}
pruefung("K5 Pflichtfelder", luecken.length === 0,
  luecken.length === 0
    ? `latex, quelle und ${gepruefteTexte} Sprachtexte (label, explanation) ueberall gefuellt`
    : luecken.join(", "));

// --- K8 (Auftrag 34 §4.3) ----------------------------------------------------
//
// Die deklarierte Fallback-Sprache muss vollstaendig sein. Geprueft wird sie
// HIER und noch einmal beim Import im Host — nicht im Schema: Ein
// `"required": ["de"]` waere die Sprache als Literal, und die Umstellung auf
// Englisch waere wieder eine Schemaaenderung statt einer Datenzeile.
const vollstaendig = pruefeVollstaendigkeit(WURZEL);
pruefung("K8 Fallback-Sprache vollstaendig", vollstaendig.befunde.length === 0,
  vollstaendig.befunde.length === 0
    ? `fallback_locale "${vollstaendig.fallback_locale}" ist in allen `
      + `${vollstaendig.anzahl.klassen} Klassen und ${vollstaendig.anzahl.symbole} Symbolen `
      + `gesetzt; gelieferte Sprachen: ${vollstaendig.sprachen.join(", ")}`
    : vollstaendig.befunde.slice(0, 10).join("; "));

// --- K6 ---------------------------------------------------------------------
const nichtRenderbar = [];
for (const s of symbole) {
  const r = pruefeKatex(s.latex);
  if (!r.ok) nichtRenderbar.push(`${s.id} (${s.latex}): ${r.grund}`);
}
pruefung("K6 KaTeX-Faehigkeit latex", nichtRenderbar.length === 0,
  nichtRenderbar.length === 0
    ? `alle ${symbole.length} latex-Werte rendern warnungsfrei`
    : nichtRenderbar.join("\n        "));

// insert-Vorlagen: #? ist MathLive, nicht KaTeX — zum Pruefen durch einen
// renderbaren Koerper ersetzen, damit die Struktur trotzdem geprueft wird.
const insertKaputt = [];
for (const s of symbole.filter((x) => x.insert)) {
  const r = pruefeKatex(s.insert.replaceAll("#?", "{x}"));
  if (!r.ok) insertKaputt.push(`${s.id} (${s.insert}): ${r.grund}`);
}
pruefung("K6 KaTeX-Faehigkeit insert", insertKaputt.length === 0,
  insertKaputt.length === 0
    ? `alle ${symbole.filter((x) => x.insert).length} insert-Vorlagen rendern nach Platzhalterersatz`
    : insertKaputt.join("\n        "));

// --- K7 Abdeckung -----------------------------------------------------------
/** Alle \befehl-Tokens aus einem Text. */
const befehle = (text) => new Set((text.match(/\\[a-zA-Z]+/g) ?? []));

/** Nur die LaTeX-Strings aus math-vocabulary.ts, nicht der Fliesstext drumherum. */
function clientVokabular() {
  const quelle = readFileSync(join(CLIENT, "src/lib/math-vocabulary.ts"), "utf8");
  // Alle doppelt gequoteten String-Literale; im TS-Quelltext ist "\\frac" ein einfaches \frac.
  const literale = quelle.match(/"(?:[^"\\]|\\.)*"/g) ?? [];
  const treffer = new Set();
  for (const roh of literale) {
    let wert;
    try { wert = JSON.parse(roh); } catch { continue; }
    if (!wert.includes("\\")) continue;
    for (const b of befehle(wert)) treffer.add(b);
  }
  return treffer;
}

/** \befehle aus den Codespans von math-formulas-reference-list.md §2/§3. */
function referenzListe() {
  const md = readFileSync(join(PROJEKT, "math-formulas-reference-list.md"), "utf8");
  const von = md.indexOf("## 2. Core symbol reference");
  const bis = md.indexOf("## 4. Notes for CODING agents");
  return befehle(md.slice(von, bis));
}

/** \befehle aus MathLives Standardlayouts der virtuellen Tastatur. */
function mathliveTastatur() {
  const bundle = readFileSync(join(CLIENT, "node_modules/mathlive/mathlive.mjs"), "utf8");
  const von = bundle.indexOf("var LAYOUTS = {");
  const bis = bundle.indexOf('"compact": {', von);
  const abschnitt = bundle.slice(von, bis);
  // Im Bundle steht "\\forall" fuer ein einfaches \forall.
  return new Set((abschnitt.match(/\\\\[a-zA-Z]+/g) ?? []).map((s) => s.slice(1)));
}

/** Alles, was der Bestand an Befehlen abdeckt — latex und insert zusammen. */
const bestandBefehle = new Set();
for (const s of symbole) {
  for (const b of befehle(s.latex)) bestandBefehle.add(b);
  if (s.insert) for (const b of befehle(s.insert)) bestandBefehle.add(b);
}

/**
 * Befehle, die im Bestand bewusst nicht als eigener Eintrag stehen, weil sie
 * keine Symbole sind: Struktur- und Layoutbefehle, MathLive-Eigenmakros, die
 * `canonicalizeLatex()` ohnehin aufloest, und Editorbegriffe.
 */
const AUSGENOMMEN = new Map(Object.entries({
  "\\begin": "Umgebungsklammer, kein Symbol", "\\end": "Umgebungsklammer, kein Symbol",
  "\\left": "Groessenanpassung, nur im Paar sinnvoll", "\\right": "Groessenanpassung, nur im Paar sinnvoll",
  "\\char": "Zeichencode-Befehl von MathLive, kein Symbol",
  "\\placeholder": "MathLive-Editorbegriff, wird von canonicalizeLatex() entfernt",
  "\\exponentialE": "MathLive-Eigenmakro, canonicalizeLatex() macht daraus \\mathrm{e} (siehe math-notation.ts)",
  "\\imaginaryI": "MathLive-Eigenmakro, canonicalizeLatex() macht daraus \\mathrm{i}",
  "\\imaginaryJ": "MathLive-Eigenmakro, canonicalizeLatex() macht daraus \\mathrm{j}",
  "\\differentialD": "MathLive-Eigenmakro, canonicalizeLatex() macht daraus \\mathrm{d}",
  "\\ne": "Synonym, canonicalizeLatex() vereinheitlicht es auf \\neq",
  "\\operatorname": "Traeger fuer Funktionsnamen, im Bestand ueber die konkreten Namen abgedeckt",
  "\\textcolor": "Farbe, kein mathematisches Symbol",
  "\\colorbox": "Farbe, kein mathematisches Symbol",
  "\\smallint": "kleinere Satzvariante von \\int, gleiches Zeichen",
  "\\intop": "Satzvariante von \\int, gleiches Zeichen",
  "\\gets": "Synonym fuer \\leftarrow", "\\larr": "Synonym fuer \\leftarrow",
  "\\lArr": "Synonym fuer \\Leftarrow", "\\lrArr": "Synonym fuer \\Leftrightarrow",
  "\\owns": "Synonym fuer \\ni", "\\lnot": "Synonym fuer \\neg", "\\le": "Synonym fuer \\leq",
  "\\ge": "Synonym fuer \\geq", "\\not": "Durchstreichpraefix, kein eigenes Symbol",
  "\\ldotp": "Satzbaustein der Auslassungspunkte", "\\cdotp": "Satzbaustein der Auslassungspunkte",
  "\\dfrac": "im Bestand als eigener Eintrag bruch-gross", "\\degree": "im Bestand als eigener Eintrag grad (^\\circ)",
  "\\rightarrow": "Synonym fuer \\to",
  "\\underleftarrow": "unter den Ausdruck gesetzte Spiegelvariante von \\overleftarrow",
  "\\underrightarrow": "unter den Ausdruck gesetzte Spiegelvariante von \\overrightarrow",
  "\\underleftrightarrow": "unter den Ausdruck gesetzte Spiegelvariante von \\overleftrightarrow",
  "\\undergroup": "unter den Ausdruck gesetzte Spiegelvariante von \\overgroup",
  "\\underlinesegment": "unter den Ausdruck gesetzte Spiegelvariante von \\overlinesegment",
  "\\Vert": "Klammerform; Reference List §2 schreibt die Norm ausdruecklich als \\lVert … \\rVert",
  "\\vert": "Klammerform; Reference List §2 schreibt den Betrag ausdruecklich als \\lvert … \\rvert",
  "\\subsetneqq": "zweistrichige Satzvariante von \\subsetneq, gleiche Bedeutung",
  "\\supsetneqq": "zweistrichige Satzvariante von \\supsetneq, gleiche Bedeutung",
  "\\varsubsetneq": "Satzvariante von \\subsetneq, gleiche Bedeutung",
  "\\smallsetminus": "kleinere Satzvariante von \\setminus, gleiches Zeichen",
  "\\leftrightarrows": "Paar gegenlaeufiger Pfeile aus der Chemie (Gleichgewichtsreaktion), kein mathematisches Symbol",
}));

/** Bewusst nicht im Bestand, weil KaTeX sie nicht rendern kann — Auftrag 33 §7. */
const nichtDarstellbar = JSON.parse(readFileSync(join(WURZEL, "nicht-darstellbar.json"), "utf8")).eintraege;
const nichtDarstellbarSet = new Set(nichtDarstellbar.map((e) => e.latex));
const faelschlichDarstellbar = nichtDarstellbar.filter((e) => pruefeKatex(e.latex).ok).map((e) => e.latex);
pruefung("K6 Liste \"nicht darstellbar\" stimmt", faelschlichDarstellbar.length === 0,
  faelschlichDarstellbar.length === 0
    ? `alle ${nichtDarstellbar.length} Eintraege scheitern in KaTeX ${KATEX_VERSION} tatsaechlich`
    : `rendert entgegen der Liste doch: ${faelschlichDarstellbar.join(" ")}`);

const quellen = {
  "Reference List §2/§3": referenzListe(),
  "Client math-vocabulary.ts": clientVokabular(),
  "MathLive-Standardtastatur": mathliveTastatur(),
};

const luecke = {};
for (const [name, menge] of Object.entries(quellen)) {
  const offen = [...menge].filter((b) => !bestandBefehle.has(b) && !AUSGENOMMEN.has(b) && !nichtDarstellbarSet.has(b)).sort();
  luecke[name] = offen;
  const abgedeckt = menge.size - offen.length;
  sage(`      K7 ${name}: ${abgedeckt}/${menge.size} Befehle abgedeckt${offen.length ? `, offen: ${offen.join(" ")}` : ""}`);
}
// Schaerfer als die Befehlsebene: LaTeX-Umgebungen (\begin{…}) und die exakten
// Einfuegevorlagen der heutigen Schnellbausteine. Ein Befehlsvergleich sieht nur
// \begin und \end und wuerde eine fehlende pmatrix-Umgebung durchgehen lassen.
const umgebungen = (text) => new Set([...text.matchAll(/\\begin\{([a-zA-Z*]+)\}/g)].map((m) => m[1]));
const bestandUmgebungen = new Set();
for (const s2 of symbole) {
  for (const u of umgebungen(s2.latex)) bestandUmgebungen.add(u);
  if (s2.insert) for (const u of umgebungen(s2.insert)) bestandUmgebungen.add(u);
}
const heuteUmgebungen = new Set([
  ...umgebungen(readFileSync(join(CLIENT, "src/lib/math-vocabulary.ts"), "utf8")),
  ...umgebungen(readFileSync(join(PROJEKT, "math-formulas-reference-list.md"), "utf8")),
]);
const offeneUmgebungen = [...heuteUmgebungen].filter((u) => !bestandUmgebungen.has(u)).sort();
pruefung("K7 LaTeX-Umgebungen", offeneUmgebungen.length === 0,
  offeneUmgebungen.length === 0
    ? `alle ${heuteUmgebungen.size} heute benutzten Umgebungen im Bestand (${[...heuteUmgebungen].sort().join(" ")})`
    : `offen: ${offeneUmgebungen.join(" ")}`);

/** Die exakten insert-Vorlagen der Schnellbausteine und die Kuerzelziele. */
function clientVorlagen() {
  const quelle = readFileSync(join(CLIENT, "src/lib/math-vocabulary.ts"), "utf8");
  const von = quelle.indexOf("export const QUICK_NOTATIONS");
  const bis = quelle.indexOf("export const QUICK_VISIBLE");
  const inserts = [...quelle.slice(von, bis).matchAll(/insert:\s*("(?:[^"\\]|\\.)*")/g)].map((m) => JSON.parse(m[1]));
  const kvon = quelle.indexOf("export const CUSTOM_SHORTCUTS");
  const kbis = quelle.indexOf("export const HIDDEN_MENU_ITEMS");
  const kuerzel = [...quelle.slice(kvon, kbis).matchAll(/:\s*("(?:[^"\\]|\\.)*")/g)]
    .map((m) => JSON.parse(m[1]))
    .filter((w) => w.includes("\\"));
  return { inserts, kuerzel };
}

const { inserts, kuerzel } = clientVorlagen();
const bestandVorlagen = new Set();
for (const s2 of symbole) {
  bestandVorlagen.add(s2.latex);
  if (s2.insert) bestandVorlagen.add(s2.insert);
}
const offeneInserts = inserts.filter((v) => !bestandVorlagen.has(v));
pruefung("K7 Schnellbausteine wortgleich", offeneInserts.length === 0,
  offeneInserts.length === 0
    ? `alle ${inserts.length} insert-Vorlagen aus QUICK_NOTATIONS stehen wortgleich im Bestand`
    : `offen: ${offeneInserts.join(" | ")}`);
const offeneKuerzel = kuerzel.filter((v) => !bestandVorlagen.has(v));
pruefung("K7 Tastenkuerzel-Ziele", offeneKuerzel.length === 0,
  offeneKuerzel.length === 0
    ? `alle ${kuerzel.length} Ziele aus CUSTOM_SHORTCUTS stehen wortgleich im Bestand`
    : `offen: ${offeneKuerzel.join(" | ")}`);

const pflicht = [...luecke["Reference List §2/§3"], ...luecke["Client math-vocabulary.ts"]];
pruefung("K7 Pflichtbestand (Reference List + Client)", pflicht.length === 0,
  pflicht.length === 0 ? "vollstaendig enthalten" : `offen: ${pflicht.join(" ")}`);

// Gegenrichtung: was der Bestand ueber das heutige Angebot hinaus enthaelt.
const allesHeute = new Set([...Object.values(quellen).flatMap((m) => [...m])]);
const neu = [...bestandBefehle].filter((b) => !allesHeute.has(b)).sort();
sage(`      K7 Gegenrichtung: ${neu.length} Befehle im Bestand, die heute nirgends angeboten werden`);
sage(`         ${neu.join(" ")}`);

// --- Kennzahlen -------------------------------------------------------------
sage("");
const proKlasse = Object.fromEntries(klassen.map((k) => [k.id, 0]));
for (const s of symbole) for (const c of s.class_ids) proKlasse[c]++;
const leereKlassen = Object.entries(proKlasse).filter(([, n]) => n === 0).map(([k]) => k);
pruefung("Zusatz: keine leere Klasse", leereKlassen.length === 0,
  leereKlassen.length === 0 ? "jede Klasse hat mindestens ein Symbol" : leereKlassen.join(", "));

const klassenProSymbol = symbole.map((s) => s.class_ids.length);
sage(`      Symbole: ${symbole.length}`);
sage(`      Klassen je Symbol: min ${Math.min(...klassenProSymbol)}, max ${Math.max(...klassenProSymbol)}, Schnitt ${(klassenProSymbol.reduce((a, b) => a + b, 0) / symbole.length).toFixed(2)}`);
sage(`      Symbole mit Klassen auf beiden Achsen: ${symbole.filter((s) => s.class_ids.some((c) => klassen.find((k) => k.id === c)?.axis === "fach") && s.class_ids.some((c) => klassen.find((k) => k.id === c)?.axis === "stufe")).length}`);
sage(`      Symbole mit insert-Vorlage: ${symbole.filter((s) => s.insert).length}`);
sage(`      Symbole mit unicode: ${symbole.filter((s) => s.unicode).length}`);
sage(`      fachlich gekennzeichnet unsicher: ${symbole.filter((s) => s.unsicher).length}`);
sage("");
sage("Symbole je Klasse:");
for (const k of klassen) sage(`      ${k.axis.padEnd(5)} ${k.id.padEnd(30)} ${String(proKlasse[k.id]).padStart(3)}`);

sage("");
sage(fehler === 0 ? "ERGEBNIS: alle Pruefungen bestanden." : `ERGEBNIS: ${fehler} Pruefung(en) fehlgeschlagen.`);
writeFileSync(join(WURZEL, "pruefbericht.txt"), zeilen.join("\n") + "\n");
process.exit(fehler === 0 ? 0 : 1);
