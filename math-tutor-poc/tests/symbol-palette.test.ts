/**
 * Die Symbolpalette — Auftrag 32a, §3.2 und §4, Kriterien 6 bis 9; since order
 * 49b over the catalog the host delivers.
 *
 * Geprueft werden vier Dinge, und keines davon braucht einen Host:
 *
 *   1. **die Regel** `Vereinigung(fach) ∩ stufe` — on a tiny catalog whose every
 *      member the test names, and as a property over the delivered one;
 *   2. **the stage rule and the base symbols come from the catalog** (order 49b
 *      §3): `cumulative` and `exact` give different palettes from the same
 *      list, and the base symbols are a category of their own;
 *   3. **die drei Faelle** — mit Klassen, ohne Klassen, Schalter auf alles;
 *   4. **das i-Feld**: die Erklaerung ist Anzeigetext und erreicht kein Modell —
 *      ueber den Importgraphen und ueber den serialisierten Koerper geprueft.
 *
 * ## What changed with order 49b, test by test
 *
 * Until 49b this file compared two generated files of the client tree with
 * `symbol-taxonomie/`, character for character. The files are gone — the
 * client builds no catalog in — and so is that comparison; its successors are
 * `tests/symbol-catalog-contract.test.ts` (the contract of the route) and
 * `tests/symbol-catalog-guard.test.ts` (no catalog text in this tree). The
 * eight measured cases of report 33 §9 were numbers of the **first**
 * vocabulary (34 classes, 320 symbols); the catalog of order 49 has other
 * classes, so they are replaced by the rule itself, recomputed independently.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, statSync } from "node:fs";
import { dirname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import katex from "katex";

import { resetCatalog, type CatalogSymbol, type SymbolCatalog } from "../src/lib/symbols/catalog.ts";
import { erklaerungFuer } from "../src/lib/symbols/erklaerung.ts";
import {
  baseSymbolsOf,
  labelFuer,
  paletteFuer,
  stagesInReach,
  vorlageFuer,
} from "../src/lib/symbols/palette.ts";
import { quickBlockKeys } from "../src/lib/symbols/palette-keys.ts";
import { QUICK_NOTATIONS } from "../src/lib/quick-notations.ts";
import {
  getAktiveSymbolklassen,
  getVolleVereinigung,
  klassenAusAdresse,
  resetSymbolklassen,
  setAktiveSymbolklassen,
  setVolleVereinigung,
  volleVereinigungAusAdresse,
  abonniereSymbolklassen,
} from "../src/lib/symbols/aktive-klassen.ts";
import { createTurnPipeline } from "../src/features/tutor-agent/turnPipeline.ts";
import { tutorContextCache } from "../src/lib/tutor-context-cache.ts";
import { STRINGS, interpolate, type Translate } from "../src/lib/i18n.ts";
import {
  AT_LEAST_CLASSES,
  AT_LEAST_INSERTS,
  AT_LEAST_SYMBOLS,
  HOST_BASE_SYMBOLS,
  deliveredCatalog,
  installDelivered,
  tinyCatalog,
} from "./catalog-support.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path: string) => readFileSync(join(root, path), "utf8");

const code = (path: string) =>
  read(path)
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/.*$/gm, "$1");

const t: Translate = (key, values) => interpolate(STRINGS.en[key], values);

const ids = (symbols: readonly CatalogSymbol[]) => symbols.map((symbol) => symbol.id);

/** The delivered catalog, read once: it does not change within a run. */
const DELIVERED = deliveredCatalog();

const kinds = (catalog: SymbolCatalog, kind: string) =>
  catalog.classes.filter((klasse) => klasse.kind === kind).map((klasse) => klasse.id);

// --- The delivery is there ------------------------------------------------------

test("die Stammdaten liegen vor — sonst prueft der Vergleich nichts", () => {
  // Untergrenzen: ein Vergleich zweier leerer Mengen besteht immer.
  assert.ok(DELIVERED.classes.length >= AT_LEAST_CLASSES, `nur ${DELIVERED.classes.length} Klassen`);
  assert.ok(DELIVERED.symbols.length >= AT_LEAST_SYMBOLS, `nur ${DELIVERED.symbols.length} Symbole`);
  // Die Fallback-Sprache reist als DATENZEILE mit und steht nirgends im
  // Clientcode (Auftrag 34 §4.3) — since order 49b in every answer of the host.
  assert.ok(DELIVERED.fallbackLocale.length > 0);
  for (const symbol of DELIVERED.symbols) {
    assert.ok(DELIVERED.fallbackLocale in symbol.label, `${symbol.id}: no label in the fallback language`);
    assert.ok(DELIVERED.fallbackLocale in symbol.explanations, `${symbol.id}: no card in the fallback language`);
  }
  assert.ok(DELIVERED.revision.length >= 32, "the answer carries no revision");
});

test("the kinds of the classes are the catalog's — four of them, and a symbol has exactly one stage", () => {
  const all = ["superclass", "topic", "notation", "stage"].flatMap((kind) => kinds(DELIVERED, kind));
  assert.equal(all.length, DELIVERED.classes.length, "a class of a fifth kind");
  for (const kind of ["superclass", "topic", "notation", "stage"]) {
    assert.ok(kinds(DELIVERED, kind).length >= 3, `only ${kinds(DELIVERED, kind).length} classes of kind ${kind}`);
  }
  // The stage order is the stage classes, from the lowest to the highest.
  assert.deepEqual([...DELIVERED.stageOrder], kinds(DELIVERED, "stage"));
  const carrying = new Set([...kinds(DELIVERED, "topic"), ...kinds(DELIVERED, "notation")]);
  for (const symbol of DELIVERED.symbols) {
    assert.ok(DELIVERED.stageOrder.includes(symbol.stageClassId), symbol.id);
    assert.ok(symbol.classIds.length > 0, `${symbol.id} is in no class`);
    for (const id of symbol.classIds) assert.ok(carrying.has(id), `${symbol.id} names ${id}`);
  }
  // A topic hangs under a superclass; nothing else has a parent.
  for (const klasse of DELIVERED.classes) {
    if (klasse.kind === "topic") {
      assert.equal(DELIVERED.classById.get(klasse.parentId ?? "")?.kind, "superclass", klasse.id);
    } else {
      assert.equal(klasse.parentId, null, klasse.id);
    }
  }
});

// --- Kriterium 6, Fall 1: mit Klassen ----------------------------------------

test("die Palette ist Vereinigung(fach) geschnitten mit der Stufe — on a catalog the test names", () => {
  const catalog = tinyCatalog({ baseSymbols: [] });

  const one = paletteFuer(catalog, ["topic-a", "stage-2"]);
  assert.equal(one.quelle, "klassen");
  assert.deepEqual([...one.fachklassen], ["topic-a"]);
  assert.deepEqual([...one.stufen], ["stage-2"]);
  assert.equal(one.vereinigung, 3, "a-low, a-mid, ab-high");
  // Cumulative: stage-2 and every lower one — not the symbol of stage-3.
  assert.deepEqual(ids(one.symbole), ["a-low", "a-mid"]);

  // Two classes are united, in the catalog's order, each symbol once.
  const two = paletteFuer(catalog, ["topic-b", "topic-a", "stage-3"]);
  assert.deepEqual(ids(two.symbole), ["a-low", "a-mid", "ab-high", "b-low", "base-b"]);
  assert.equal(two.vereinigung, 5);

  // The lowest stage lets only its own symbols through.
  assert.deepEqual(ids(paletteFuer(catalog, ["topic-a", "topic-b", "stage-1"]).symbole), [
    "a-low",
    "b-low",
    "base-b",
  ]);
});

test("the rule over the delivered catalog equals an independent recomputation — for every topic and stage", () => {
  const topics = kinds(DELIVERED, "topic");
  assert.ok(topics.length >= 40, `only ${topics.length} topics`);
  let compared = 0;
  let cutSomething = 0;
  for (const [index, topic] of topics.entries()) {
    // Two topics per case: the one at hand and its neighbour — the union is the point.
    const pair = [topic, topics[(index + 7) % topics.length]];
    for (const [rank, stage] of DELIVERED.stageOrder.entries()) {
      const palette = paletteFuer(DELIVERED, [...pair, stage]);
      const allowed = new Set(DELIVERED.stageOrder.slice(0, rank + 1));
      const expected = DELIVERED.symbols.filter(
        (symbol) =>
          !DELIVERED.baseSymbols.includes(symbol.id) &&
          symbol.classIds.some((id) => pair.includes(id)) &&
          allowed.has(symbol.stageClassId),
      );
      assert.deepEqual(ids(palette.symbole), ids(expected), `${pair.join("+")} at ${stage}`);
      assert.ok(palette.symbole.length <= palette.vereinigung);
      if (palette.symbole.length < palette.vereinigung) cutSomething += 1;
      compared += 1;
    }
  }
  assert.ok(compared >= 200, `only ${compared} cases compared`);
  // Sonst waere das Feature aufgehoben: the stage really cuts, in most cases.
  assert.ok(cutSomething >= compared / 2, `the stage cut in only ${cutSomething} of ${compared} cases`);
});

test("die Stufe schneidet wirklich — und die hoechste Stufe laesst alles durch", () => {
  const highest = DELIVERED.stageOrder[DELIVERED.stageOrder.length - 1];
  const lowest = DELIVERED.stageOrder[0];
  let smaller = 0;
  for (const topic of kinds(DELIVERED, "topic")) {
    const low = paletteFuer(DELIVERED, [topic, lowest]);
    const high = paletteFuer(DELIVERED, [topic, highest]);
    // Cumulative at the highest stage is the whole union.
    assert.equal(high.symbole.length, high.vereinigung, topic);
    assert.ok(low.symbole.length <= high.symbole.length, topic);
    if (low.symbole.length < high.symbole.length) smaller += 1;
  }
  assert.ok(smaller >= 30, `the lowest stage is smaller for only ${smaller} topics`);
});

// --- Order 49b §3: the stage rule comes from the catalog ------------------------

test("the stage rule is the catalog's: cumulative and exact give different palettes from one list", () => {
  const cumulative = tinyCatalog({ stageRule: "cumulative", baseSymbols: [] });
  const exact = tinyCatalog({ stageRule: "exact", baseSymbols: [] });
  const list = ["topic-a", "stage-2"];

  assert.deepEqual(ids(paletteFuer(cumulative, list).symbole), ["a-low", "a-mid"]);
  assert.deepEqual(ids(paletteFuer(exact, list).symbole), ["a-mid"]);

  assert.deepEqual([...stagesInReach(cumulative, ["stage-2"])], ["stage-1", "stage-2"]);
  assert.deepEqual([...stagesInReach(exact, ["stage-2"])], ["stage-2"]);
  // The order of the stages is the catalog's: turned around, "lower" means the other end.
  const turned = { ...cumulative, stageOrder: ["stage-3", "stage-2", "stage-1"] };
  assert.deepEqual([...stagesInReach(turned, ["stage-2"])], ["stage-3", "stage-2"]);
});

test("on the delivered catalog the two rules differ — and the exact one is never larger", () => {
  const exact = deliveredCatalog({ stageRule: "exact" });
  assert.equal(DELIVERED.stageRule, "cumulative", "the host's default is the cumulative rule");
  assert.equal(exact.stageRule, "exact");
  let differ = 0;
  let cases = 0;
  for (const topic of kinds(DELIVERED, "topic")) {
    // From the second stage on: at the lowest one the two rules agree by definition.
    for (const stage of DELIVERED.stageOrder.slice(1)) {
      const wide = ids(paletteFuer(DELIVERED, [topic, stage]).symbole);
      const narrow = ids(paletteFuer(exact, [topic, stage]).symbole);
      assert.ok(narrow.every((id) => wide.includes(id)), `${topic} at ${stage}: exact is no subset`);
      if (narrow.length < wide.length) differ += 1;
      cases += 1;
    }
  }
  assert.ok(cases >= 150, `only ${cases} cases`);
  assert.ok(differ >= cases / 2, `the rules differ in only ${differ} of ${cases} cases`);
});

test("the palette module holds no rule and no stage of its own", () => {
  const source = code("src/lib/symbols/palette.ts");
  // The rule is read from the catalog it is given, at exactly one place.
  assert.equal(source.split("catalog.stageRule").length - 1, 1, "the rule is not read from the catalog once");
  assert.ok(source.includes("catalog.stageOrder"), "the stage order is not the catalog's");
  // No literal assigns or defaults the rule; the only literal is the comparison.
  assert.deepEqual(
    [...source.matchAll(/"(cumulative|exact)"/g)].map((match) => match[0]),
    ['"exact"'],
  );
  assert.ok(/catalog\.stageRule === "exact"/.test(source), "the comparison is not on the catalog's member");
  for (const stage of DELIVERED.stageOrder) {
    assert.ok(!source.includes(stage), `the palette module names the stage ${stage}`);
  }
});

// --- Order 49b §3: the base symbols ---------------------------------------------

test("the base symbols are the catalog's list, in its order — whatever the task says", () => {
  assert.deepEqual(ids(baseSymbolsOf(DELIVERED)), [...HOST_BASE_SYMBOLS]);
  assert.ok(HOST_BASE_SYMBOLS.length >= 8, "fewer than the eight of the decision");

  // Another list in the answer is another category on the page — no code names an id.
  const other = deliveredCatalog({ baseSymbols: ["bruch", "plus"] });
  assert.deepEqual(ids(baseSymbolsOf(other)), ["bruch", "plus"]);
  assert.deepEqual(ids(baseSymbolsOf(deliveredCatalog({ baseSymbols: [] }))), []);

  const source = code("src/lib/symbols/palette.ts") + code("src/components/SymbolPalette.tsx");
  for (const id of HOST_BASE_SYMBOLS) {
    assert.ok(!source.includes(`"${id}"`), `the client names the base symbol ${id}`);
  }
});

test("the recommendation leaves the base symbols out — they are on the page already", () => {
  const catalog = tinyCatalog();
  const palette = paletteFuer(catalog, ["topic-b", "note-n", "stage-3"]);
  assert.deepEqual(ids(palette.symbole), ["ab-high", "b-low", "n-mid"]);
  // Without the category they are ordinary symbols of their classes again.
  const without = paletteFuer(tinyCatalog({ baseSymbols: [] }), ["topic-b", "note-n", "stage-3"]);
  assert.deepEqual(ids(without.symbole), ["ab-high", "b-low", "n-mid", "base-b", "base-n"]);

  for (const topic of kinds(DELIVERED, "topic")) {
    const recommended = ids(paletteFuer(DELIVERED, [topic], { volleVereinigung: true }).symbole);
    for (const id of DELIVERED.baseSymbols) assert.ok(!recommended.includes(id), `${topic}: ${id} twice`);
  }
});

test("jedes Feld der Palette laesst sich einfuegen und anzeigen", () => {
  const topics = kinds(DELIVERED, "topic").slice(0, 2);
  const palette = paletteFuer(DELIVERED, [...topics, DELIVERED.stageOrder[DELIVERED.stageOrder.length - 1]]);
  assert.ok(palette.symbole.length > 0);
  for (const symbol of palette.symbole) {
    assert.equal(vorlageFuer(symbol), symbol.insert ?? symbol.latex);
    assert.ok(symbol.latex.length > 0, symbol.id);
    const label = labelFuer(DELIVERED, symbol, DELIVERED.fallbackLocale);
    assert.ok(label !== null && label.text.length > 0, symbol.id);
    assert.equal(label.sprache, DELIVERED.fallbackLocale, symbol.id);
  }
});

/**
 * Jede Vorschau rendert — mit der KaTeX-Fassung DIESES Clients.
 *
 * Auftrag 33 hat den Bestand gegen KaTeX 0.16.47 geprueft. Das hier ist nicht
 * dieselbe Zusicherung noch einmal, sondern eine andere: sie laeuft im
 * Client-Baum, gegen die dort installierte Fassung, und ueber die Zeichenketten,
 * wie sie in der Antwort der Katalogroute stehen. Ein Fehler beim Uebersetzen —
 * eine verlorene Maskierung, ein verdoppelter Backslash — faellt damit hier auf
 * und nicht erst im Browser.
 *
 * **Was sie nicht zeigt:** ob MathLive jedes Symbol auch einfuegt. Das braucht
 * einen Browserlauf — the report of order 49b carries it for the insert
 * templates.
 */
test("jedes Symbol des Bestands rendert mit der KaTeX-Fassung dieses Clients", () => {
  const gescheitert: string[] = [];
  for (const symbol of DELIVERED.symbols) {
    try {
      katex.renderToString(symbol.latex, { throwOnError: true, displayMode: false });
    } catch (fehler) {
      gescheitert.push(`${symbol.id} (${symbol.latex}): ${(fehler as Error).message}`);
    }
  }
  assert.deepEqual(gescheitert, [], gescheitert.join("\n"));
  assert.ok(DELIVERED.symbols.length >= AT_LEAST_SYMBOLS, `nur ${DELIVERED.symbols.length} Symbole geprueft`);
});

// --- Kriterium 6, Fall 2: ohne Klassen ---------------------------------------

test("ohne Klassen gilt der Rueckfall — es gibt nichts zu empfehlen", () => {
  const palette = paletteFuer(DELIVERED, []);
  assert.equal(palette.quelle, "rueckfall");
  assert.deepEqual([...palette.symbole], []);
  assert.equal(palette.vereinigung, 0);

  // Auch dann, wenn ausschliesslich Unbekanntes, eine Stufe oder eine Oberklasse hereinkommt.
  assert.equal(paletteFuer(DELIVERED, ["gibt-es-nicht"]).quelle, "rueckfall");
  assert.equal(paletteFuer(DELIVERED, [DELIVERED.stageOrder[2]]).quelle, "rueckfall");
  assert.equal(paletteFuer(DELIVERED, [kinds(DELIVERED, "superclass")[0]]).quelle, "rueckfall");
});

test("der Rueckfall vor dem Verbinden sind genau die 38 Bausteine, und jeder steht im Katalog", () => {
  const blocks = quickBlockKeys(t);
  assert.equal(blocks.length, 38, `${blocks.length} Schnellbausteine`);
  assert.equal(new Set(blocks.map((block) => block.id)).size, blocks.length);
  for (const block of blocks) {
    assert.ok(block.label.length > 0 && !block.label.startsWith("quick."), `${block.id} has no label`);
    assert.ok(block.insert.length > 0 && block.preview.length > 0, block.id);
  }
  assert.deepEqual(
    blocks.map((block) => block.insert),
    QUICK_NOTATIONS.map((block) => block.insert),
  );

  // Nothing is lost by connecting: the catalog has every template of the fallback.
  const templates = new Set(
    DELIVERED.symbols.flatMap((symbol) => (symbol.insert === null ? [] : [symbol.insert])),
  );
  assert.ok(templates.size >= AT_LEAST_INSERTS, `only ${templates.size} insert templates in the catalog`);
  const ohneEintrag = blocks.filter((block) => !templates.has(block.insert)).map((block) => block.id);
  assert.deepEqual(ohneEintrag, [], `ohne Katalogeintrag: ${ohneEintrag.join(", ")}`);
});

// --- Kriterium 6, Fall 3: der Schalter (F-3) ---------------------------------

test("der Schalter zeigt die volle Vereinigung — eine Fehlklassifikation blockiert nicht", () => {
  const lowest = DELIVERED.stageOrder[0];
  for (const topic of kinds(DELIVERED, "topic")) {
    const eng = paletteFuer(DELIVERED, [topic, lowest]);
    const alle = paletteFuer(DELIVERED, [topic, lowest], { volleVereinigung: true });
    assert.equal(alle.symbole.length, eng.vereinigung, `${topic}: Schalter an`);
    assert.equal(alle.vereinigung, eng.vereinigung, topic);
    assert.ok(alle.symbole.length >= eng.symbole.length, topic);
  }
});

test("eine falsche Stufe ergibt eine kleine Palette — und der Schalter holt sie zurueck", () => {
  const catalog = tinyCatalog({ baseSymbols: [] });
  const klassen = ["topic-a", "stage-1"];
  const eng = paletteFuer(catalog, klassen);
  const weit = paletteFuer(catalog, klassen, { volleVereinigung: true });
  assert.deepEqual(ids(eng.symbole), ["a-low"]);
  assert.deepEqual(ids(weit.symbole), ["a-low", "a-mid", "ab-high"]);
  assert.equal(weit.symbole.length, eng.vereinigung);
});

// --- Kriterium 7: which named classes count -----------------------------------

test("a named notation group joins the union; a superclass adds nothing and is reported", () => {
  /*
   * Changed by order 49b, on purpose. Until then the two notation classes of
   * the first vocabulary were left out of the recommendation, because a model
   * could have chosen them. Since order 49 a model is not offered notation
   * groups; one in a list was put there by a curated sheet or by the migration
   * of an old list — and then it is meant.
   */
  const catalog = tinyCatalog({ baseSymbols: [] });
  const mit = paletteFuer(catalog, ["topic-a", "note-n", "sup-a", "stage-2"]);
  assert.deepEqual([...mit.fachklassen], ["topic-a", "note-n"]);
  assert.deepEqual([...mit.superclasses], ["sup-a"]);
  assert.deepEqual(ids(mit.symbole), ["a-low", "a-mid", "n-mid"]);

  // The superclass alone changes nothing: same palette with and without it.
  const ohne = paletteFuer(catalog, ["topic-a", "note-n", "stage-2"]);
  assert.deepEqual(ids(mit.symbole), ids(ohne.symbole));

  // On the delivered catalog: every notation group carries symbols and can be named.
  const groups = kinds(DELIVERED, "notation");
  assert.ok(groups.length >= 3, `only ${groups.length} notation groups`);
  for (const group of groups) {
    const palette = paletteFuer(DELIVERED, [group]);
    assert.equal(palette.quelle, "klassen", group);
    assert.ok(palette.symbole.length > 0, `${group} carries no symbols`);
  }
});

test("die Oberflaeche blendet den Vorrat selbst ein und nennt keine Klassenkennung", () => {
  /*
   * Seit Auftrag 40 nicht mehr als eigene Sammelgruppe, sondern als Klassen
   * des Vorrats, der ALLE Klassen zeigt (`symbolStock()`, geprueft in
   * `symbol-stock.test.ts`). Since order 49b the content of the palette is
   * `SymbolPalette.tsx`; the editor only gives it the surface.
   */
  const palette = code("src/components/SymbolPalette.tsx");
  assert.ok(palette.includes("stockRows(catalog)"), "der Vorrat wird nicht eingeblendet");
  assert.ok(palette.includes("paletteFuer(catalog, classIds"), "die Palettenregel wird nicht angewandt");
  assert.ok(palette.includes("baseSymbolsOf(catalog)"), "the base symbols are not shown");
  // Keine Klassenkennung steht als Zeichenkette in der Oberflaeche: sie kommen
  // aus dem Speicher und aus dem Katalog, nie aus dem Bauteil.
  const editor = code("src/components/InlineMathEditor.tsx");
  for (const klasse of DELIVERED.classes) {
    assert.ok(!palette.includes(`"${klasse.id}"`), `die Palette nennt ${klasse.id} woertlich`);
    assert.ok(!editor.includes(`"${klasse.id}"`), `der Editor nennt ${klasse.id} woertlich`);
  }
});

test("unbekannte Kennungen werden verworfen und ausgewiesen, nicht verschluckt", () => {
  const topic = kinds(DELIVERED, "topic")[0];
  const palette = paletteFuer(DELIVERED, [topic, "gibt-es-nicht", DELIVERED.stageOrder[4]]);
  assert.deepEqual([...palette.unbekannteKlassen], ["gibt-es-nicht"]);
  assert.equal(palette.quelle, "klassen");
  assert.ok(palette.symbole.length > 0);
});

// --- Der Speicher, aus dem die Oberflaeche liest ------------------------------

test("der Klassenspeicher meldet jede Aenderung und laesst sich zuruecksetzen", () => {
  resetSymbolklassen();
  const gesehen: number[] = [];
  const abbestellen = abonniereSymbolklassen(() => gesehen.push(getAktiveSymbolklassen().length));

  setAktiveSymbolklassen(["funktionen", "stufe-oberstufe"]);
  assert.deepEqual([...getAktiveSymbolklassen()], ["funktionen", "stufe-oberstufe"]);
  setVolleVereinigung(true);
  assert.equal(getVolleVereinigung(), true);

  abbestellen();
  resetSymbolklassen();
  assert.deepEqual([...getAktiveSymbolklassen()], []);
  assert.equal(getVolleVereinigung(), false);
  // Zwei Meldungen vor dem Abbestellen, danach keine mehr.
  assert.deepEqual(gesehen, [2, 2]);
});

test("der Entwicklerschalter liest die Klassen aus der Adresszeile", () => {
  assert.deepEqual(klassenAusAdresse("?symbolklassen=funktionen,%20grenzwerte,stufe-oberstufe"), [
    "funktionen",
    "grenzwerte",
    "stufe-oberstufe",
  ]);
  assert.deepEqual(klassenAusAdresse(""), []);
  assert.deepEqual(klassenAusAdresse("?symbolklassen="), []);
  assert.equal(volleVereinigungAusAdresse("?symbolealle=1"), true);
  assert.equal(volleVereinigungAusAdresse("?symbolealle=0"), false);
});

// --- Kriterium 8: das i-Feld erreicht nie ein Modell --------------------------

test("das i-Feld zeigt die Erklaerung — je Symbol, aus dem Katalog des Hosts", () => {
  // Before Connect to TIHS there is no catalog, and so no explanation at all.
  resetCatalog();
  assert.equal(erklaerungFuer("plus", "en"), null, "an explanation without a catalog");

  const catalog = installDelivered();
  try {
    assert.ok(catalog.symbols.length >= AT_LEAST_SYMBOLS, `nur ${catalog.symbols.length} Symbole`);
    for (const symbol of catalog.symbols) {
      const erklaerung = erklaerungFuer(symbol.id, catalog.fallbackLocale);
      assert.ok(
        erklaerung !== null && erklaerung.text.length > 0,
        `keine Erklaerung zu ${symbol.id}`,
      );
      // Der Rueckfall ist nie still: die Rueckgabe sagt, welche Sprache dasteht.
      assert.equal(erklaerung.sprache, catalog.fallbackLocale, symbol.id);
      // The card is the one the answer carried, character for character.
      assert.equal(erklaerung.text, symbol.explanations[catalog.fallbackLocale], symbol.id);
    }
    assert.equal(erklaerungFuer("gibt-es-nicht", catalog.fallbackLocale), null);
    assert.equal(erklaerungFuer(null, catalog.fallbackLocale), null);
    // Zwei Sprachstaende, beide benannt (Auftrag 35 §3.1) — and both are the
    // delivered texts, whatever they say: the test names no word of a card.
    const some = catalog.symbols[0];
    assert.equal(erklaerungFuer(some.id, "de")?.sprache, "de");
    assert.equal(erklaerungFuer(some.id, "de")?.text, some.explanations.de);
    assert.equal(erklaerungFuer(some.id, "en")?.sprache, "en");
    assert.notEqual(some.explanations.de, some.explanations.en);
  } finally {
    resetCatalog();
  }
});

/** Alle Dateien, die von einem Einstieg aus statisch oder dynamisch erreichbar sind. */
function graph(einstieg: string): Set<string> {
  const EXT = ["", ".ts", ".tsx", ".css", "/index.ts", "/index.tsx"];
  const files = new Set<string>();
  const queue = [einstieg];
  while (queue.length > 0) {
    const file = queue.shift()!;
    if (files.has(file)) continue;
    files.add(file);
    if (file.endsWith(".css")) continue;
    const source = code(file);
    const specifiers = [
      ...[...source.matchAll(/\bfrom\s*["']([^"']+)["']/g)].map((treffer) => treffer[1]),
      ...[...source.matchAll(/\bimport\s*\(?\s*["']([^"']+)["']/g)].map((treffer) => treffer[1]),
    ];
    for (const specifier of specifiers) {
      if (!specifier.startsWith(".")) continue;
      const base = normalize(join(dirname(file), specifier));
      for (const suffix of EXT) {
        const kandidat = base + suffix;
        if (existsSync(join(root, kandidat)) && statSync(join(root, kandidat)).isFile()) {
          if (!files.has(kandidat)) queue.push(kandidat);
          break;
        }
      }
    }
  }
  return files;
}

/**
 * Die Module, die etwas hinausgeben: Dynamic Variables, Toolantwort, HTTP-Koerper.
 *
 * Der Nachweis ist baulich und nicht namentlich: keines von ihnen ERREICHT die
 * Erklaerungen im Importgraphen. Ein Text, den man nicht laden kann, kann man
 * auch nicht mitsenden — das gilt unabhaengig davon, wie ein Feld heisst.
 */
const SENDENDE_MODULE = [
  "src/features/tutor-agent/useTutorAgent.ts",
  "src/features/tutor-agent/turnPipeline.ts",
  "src/lib/tutor-context-cache.ts",
  "src/lib/useTutorCanvasContext.ts",
  "src/features/oracle/oracle-client.ts",
  "src/features/oracle/useOracleUpload.ts",
  "src/features/oracle/uploadSession.ts",
  // Seit Auftrag 37: die Aufgabenliste. Sie sendet nur eine GET-Anfrage, aber sie
  // spricht mit dem Host — und gehoert damit in diese Menge.
  "src/features/oracle/exerciseList.ts",
  // Since order 49b: *Connect to TIHS* fetches the catalog and hands it on. It
  // gets the answer through its hands once, inwards — and must not be able to
  // read the store it went into.
  "src/features/oracle/hostConnection.ts",
  "src/features/oracle/useHostConnection.ts",
];

test("kein sendendes Modul erreicht die Erklaerungen oder den Katalog", () => {
  for (const einstieg of SENDENDE_MODULE) {
    assert.ok(existsSync(join(root, einstieg)), `${einstieg} fehlt`);
    const erreichbar = graph(einstieg);
    const funde = [...erreichbar].filter((file) => file.startsWith("src/lib/symbols/"));
    assert.deepEqual(funde, [], `${einstieg} erreicht ${funde.join(", ")}`);
  }
});

test("nur ein Modul liest die Erklaerungen — und kein Modul des Katalogs sendet etwas", () => {
  /*
   * Until order 49b: exactly one module imported the generated explanations.
   * The file is gone; the cards now stand in the catalog of the page. The same
   * bound, one level down: of everything the main app loads, only the reader of
   * an answer (`catalog.ts`) and the reader of a card (`erklaerung.ts`) touch
   * the member that holds the cards.
   */
  // Outside string literals: a sentence of the surface may use the word, a member access may not hide.
  const ohneTexte = (file: string) => code(file).replace(/"(?:[^"\\\n]|\\.)*"/g, '""');
  const leser = [...graph("src/main.tsx")]
    .filter((file) => !file.endsWith(".css") && /\bexplanations\b/.test(ohneTexte(file)))
    .sort();
  assert.deepEqual(leser, ["src/lib/symbols/catalog.ts", "src/lib/symbols/erklaerung.ts"], leser.join(", "));

  const module = [...graph("src/main.tsx")].filter((file) => file.startsWith("src/lib/symbols/"));
  assert.ok(module.length >= 8, `only ${module.length} symbol modules in the app`);
  for (const datei of module) {
    const quelle = code(datei);
    assert.ok(!quelle.includes("fetch("), `${datei} ruft fetch`);
    assert.ok(!quelle.includes("dynamicVariables"), `${datei} stellt Dynamic Variables zu`);
    assert.ok(!/tutor-context-cache/.test(quelle), `${datei} haengt am Kontextcache`);
    assert.ok(!/features\/(oracle|tutor-agent|tutor-chat)/.test(quelle), `${datei} reaches a feature`);
  }
});

test("keine Erklaerung landet in einer Dynamic Variable", async () => {
  const catalog = installDelivered();
  tutorContextCache.reset();
  tutorContextCache.setCanvasPipeline(async () => "# Arbeitsflaeche\n\n- $2x = 8$");
  tutorContextCache.setSessionExercise({
    subexercise_md: "## Aufgabe\n\n$\\frac{a}{b}$",
    subexercise_id: "sub_palette",
  });
  const topics = kinds(catalog, "topic").slice(0, 2);
  setAktiveSymbolklassen([...topics, catalog.stageOrder[catalog.stageOrder.length - 1]]);

  const gesehen: Record<string, string>[] = [];
  let verbunden = false;
  const pipeline = createTurnPipeline({
    isConnected: () => verbunden,
    sessionVariables: () => {
      const view = tutorContextCache.getCurrent();
      return {
        canvas_markdown: view.canvas_markdown,
        subexercise_id: view.subexercise_id,
        subexercise_md: view.subexercise_md,
        context_revision: view.context_revision,
      };
    },
    openConversation: async (variables) => {
      gesehen.push(variables);
      verbunden = true;
    },
    buildWire: (frage) => frage,
    deliver: () => undefined,
  });

  await pipeline.send({ question: "Was bedeutet der Bruchstrich?", history: "" });
  const draht = JSON.stringify(gesehen[0]);

  const palette = paletteFuer(catalog, getAktiveSymbolklassen());
  const shown = [...baseSymbolsOf(catalog), ...palette.symbole];
  assert.ok(palette.symbole.length > 0, "die Probe laeuft ueber einer leeren Palette");
  const sprachen = Object.keys(shown[0].explanations);
  assert.ok(sprachen.length >= 2, "the cards come in fewer than two languages");
  // The first lines of a card, without its Markdown marks — what a reader would recognise.
  const anfang = (text: string) => text.replace(/[*$\n]/g, " ").trim().slice(0, 24);
  for (const symbol of shown) {
    // Ueber ALLE gelieferten Sprachen, nicht nur die aktive: ein Text, der nur
    // in der zweiten Sprache auf der Leitung stuende, waere derselbe Fehler.
    for (const sprache of sprachen) {
      const text = erklaerungFuer(symbol.id, sprache)!.text;
      assert.ok(!draht.includes(text), `${symbol.id}/${sprache}: Erklaerung auf der Leitung`);
      // Und auch kein Anfang davon — ein gekuerzter Text waere derselbe Fehler.
      assert.ok(anfang(text).length >= 12, `${symbol.id}/${sprache}: the card is too short to look for`);
      assert.ok(!draht.includes(anfang(text)), `${symbol.id}/${sprache}: Anfang`);
    }
  }
  // Dieselbe Zusicherung ueber die Toolantwort des Refresh-Pfads.
  tutorContextCache.markCanvasDirty();
  tutorContextCache.beginContextPreparation();
  const { payload } = await tutorContextCache.awaitPreparedCanvasContext();
  const toolRueckgabe = JSON.stringify(payload);
  for (const symbol of shown) {
    for (const sprache of sprachen) {
      const text = erklaerungFuer(symbol.id, sprache)!.text;
      assert.ok(!toolRueckgabe.includes(anfang(text)), `${symbol.id}/${sprache}`);
    }
  }
  resetSymbolklassen();
  resetCatalog();
});
