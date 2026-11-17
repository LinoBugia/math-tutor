/**
 * Eine neue Sprache ist eine Datenlieferung — Auftrag 34 §8.2 und §8.3; since
 * order 49b a delivery of the **host**, in an answer of the catalog route.
 *
 * **Stehender Test, keine einmalige Vorfuehrung.** Eine Eigenschaft, die einmal
 * vorgefuehrt wurde, ist beim naechsten Auftrag wieder offen; deshalb laeuft die
 * Pruefsprache `zz` bei jedem `npm test` durch den Leser.
 *
 * ## Die Kette, die hier geprueft wird
 *
 * Until order 49b: a copy of the delivery with `zz` → the generator → the
 * generated modules, loaded → the reader. The generator and its modules are
 * gone; the client builds no catalog in. The chain is now shorter, and it is
 * the one the product runs:
 *
 * an answer of the catalog route with `zz` in it  →  `readCatalogAnswer()` /
 * the store  →  the readers (`loeseText`, `labelFuer`, `erklaerungFuer`) and the
 * rendered panel.
 *
 * ## Die Bedingung, an der sich alles entscheidet
 *
 * Fuer den `zz`-Durchlauf wird **keine Codezeile** geaendert; die Antwort
 * traegt nur andere **Texte**. Nachgewiesen wird das im ersten Test: Die
 * `zz`-Antwort unterscheidet sich von der gelieferten ausschliesslich in
 * Sprachabbildungen. Kein Test dieser Datei setzt einen Monkeypatch.
 *
 * ## Warum `zz` und warum lueckenhaft
 *
 * `zz` ist in ISO 639-1 nicht vergeben. Sie entsteht in einer Kopie der Antwort
 * und steht nie im Bestand. Die Kopie ist absichtlich **lueckenhaft**: ein
 * Symbol ohne `zz`-Label, eines ohne `zz`-Karte, eine Klasse ohne `zz`-Label.
 * Vollstaendiges Pruefmaterial wuerde den Rueckfall nie ausloesen und damit
 * genau das nicht pruefen, worum es geht.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

/**
 * Die Wurzel des Clientbaums, aus dem Ort DIESER Datei bestimmt.
 *
 * Nicht `process.cwd()`: Ein Testlauf aus einem anderen Verzeichnis heraus faende
 * dann nichts und bestuende ueber der leeren Menge — dieselbe Lehre, die der Host
 * mit Auftrag 22a gezogen hat.
 */
const CLIENT_WURZEL = join(dirname(fileURLToPath(import.meta.url)), "..");

import { SymbolExplanation } from "../src/components/symbol-explanation.ts";
import { STRINGS, interpolate, type Translate } from "../src/lib/i18n.ts";
import {
  installCatalogAnswer,
  readCatalogAnswer,
  resetCatalog,
  type SymbolCatalog,
} from "../src/lib/symbols/catalog.ts";
import { loeseText } from "../src/lib/symbols/text.ts";
import { abweichendeSprache } from "../src/lib/symbols/sprachhinweis.ts";
import { erklaerungFuer } from "../src/lib/symbols/erklaerung.ts";
import { beschreibungFuer, labelFuer } from "../src/lib/symbols/palette.ts";
import {
  AT_LEAST_CLASSES,
  AT_LEAST_SYMBOLS,
  deliveredAnswer,
  wireClasses,
  wireSymbols,
  type Answer,
} from "./catalog-support.ts";

/** Die Pruefsprache. Testmaterial, kein Bestand. */
const ZZ = "zz";

const t: Translate = (key, values) => interpolate(STRINGS.en[key], values);

type ZzAnswer = {
  answer: Answer;
  /** Die drei absichtlichen Luecken, aus den Daten gewaehlt statt fest verdrahtet. */
  luecken: { symbolOhneLabel: string; symbolOhneErklaerung: string; klasseOhneLabel: string };
};

const zzLabel = (id: string) => `zz-Label ${id}`;
const zzCard = (id: string) => `**zz-Karte zu ${id}.**`;

/**
 * Eine Antwort der Katalogroute, erweitert um `zz`.
 *
 * `vollstaendig` steuert §8.2 gegen §8.3: lueckenhaft fuer die Rueckfallprobe,
 * vollstaendig fuer die Umschaltprobe. `fallback` schaltet die deklarierte
 * Fallback-Sprache um — ein Wert der Antwort, keine Codezeile.
 */
function antwortMitZz(optionen: { vollstaendig?: boolean; fallback?: string } = {}): ZzAnswer {
  const { vollstaendig = false, fallback } = optionen;
  const answer = deliveredAnswer();
  const symbols = wireSymbols(answer);
  const classes = wireClasses(answer);
  assert.ok(classes.length >= AT_LEAST_CLASSES, `nur ${classes.length} Klassen in der Antwort`);
  assert.ok(symbols.length >= AT_LEAST_SYMBOLS, `nur ${symbols.length} Symbole in der Antwort`);

  const luecken = {
    symbolOhneLabel: symbols[0].id,
    symbolOhneErklaerung: symbols[1].id,
    klasseOhneLabel: classes[0].id,
  };

  for (const klasse of classes) {
    if (vollstaendig || klasse.id !== luecken.klasseOhneLabel) klasse.label[ZZ] = zzLabel(klasse.id);
    klasse.description[ZZ] = `zz-Beschreibung zu ${klasse.id}.`;
  }
  for (const symbol of symbols) {
    if (vollstaendig || symbol.id !== luecken.symbolOhneLabel) symbol.label[ZZ] = zzLabel(symbol.id);
    if (vollstaendig || symbol.id !== luecken.symbolOhneErklaerung) {
      // A language delivered as text only: the wire says `null` for its typed card.
      symbol.explanations[ZZ] = { markdown: zzCard(symbol.id), content: null, speech: null };
    }
  }

  if (fallback !== undefined) {
    // §8.3: die Fallback-Sprache umschalten — ein Wert der Antwort.
    answer.fallbackLocale = fallback;
    // Und die alte Fallback-Sprache darf jetzt Luecken haben.
    delete symbols[0].label["en"];
  }
  return { answer, luecken };
}

/** The languages a catalog carries — read from its texts, not from a list. */
function sprachenVon(catalog: SymbolCatalog): string[] {
  const sprachen = new Set<string>();
  for (const klasse of catalog.classes) {
    for (const locale of Object.keys(klasse.label)) sprachen.add(locale);
    for (const locale of Object.keys(klasse.description)) sprachen.add(locale);
  }
  for (const symbol of catalog.symbols) {
    for (const locale of Object.keys(symbol.label)) sprachen.add(locale);
    for (const locale of Object.keys(symbol.explanations)) sprachen.add(locale);
  }
  return [...sprachen].sort();
}

/** Everything of an answer that is not a text by language — ids, kinds, classes, formulas. */
function ohneTexte(answer: Answer): unknown {
  return {
    ...answer,
    revision: null,
    classes: wireClasses(answer).map(({ label: _label, description: _description, ...rest }) => rest),
    symbols: wireSymbols(answer).map(({ label: _label, explanations: _explanations, ...rest }) => rest),
  };
}

function render(symbolId: string, language: string): string {
  return renderToStaticMarkup(
    createElement(SymbolExplanation, {
      symbolId,
      language,
      t,
      onInsert: () => undefined,
      onClose: () => undefined,
    }),
  );
}

// --- Die Bedingung: nur Texte ------------------------------------------------

test("die zz-Antwort unterscheidet sich von der gelieferten nur in ihren Texten", () => {
  const { answer } = antwortMitZz();
  const geliefert = deliveredAnswer();
  // Ids, kinds, classes of every symbol, formulas, templates, stages, rule: the same.
  assert.deepEqual(ohneTexte(answer), ohneTexte(geliefert));
  // And the texts really differ — otherwise the equality above proved nothing.
  assert.notDeepEqual(wireSymbols(answer)[5].label, wireSymbols(geliefert)[5].label);
  assert.equal(wireSymbols(geliefert)[5].label[ZZ], undefined, "zz steht im Bestand");
});

// --- §8.2: eine neue Sprache laeuft durch ------------------------------------

test("der Leser nimmt eine Antwort mit zz — und der Katalog traegt die Sprache", () => {
  const { answer } = antwortMitZz();
  const bestand = readCatalogAnswer(deliveredAnswer());
  const katalog = readCatalogAnswer(answer);

  assert.ok(sprachenVon(bestand).length >= 1, "der Bestand traegt keine Sprache");
  assert.ok(!sprachenVon(bestand).includes(ZZ));
  // Gelesen, nicht gewusst (Auftrag 35 §3.1): the languages of the delivery plus the probe.
  assert.deepEqual(sprachenVon(katalog), [...sprachenVon(bestand), ZZ].sort());
  assert.equal(katalog.fallbackLocale, bestand.fallbackLocale);

  assert.ok(katalog.symbols.length >= AT_LEAST_SYMBOLS, `nur ${katalog.symbols.length} Symbole`);
  const mitZz = katalog.symbols.filter((symbol) => symbol.label[ZZ] !== undefined);
  assert.equal(mitZz.length, katalog.symbols.length - 1, "genau eines fehlt absichtlich");
  const mitZzKarte = katalog.symbols.filter((symbol) => symbol.explanations[ZZ] !== undefined);
  assert.equal(mitZzKarte.length, katalog.symbols.length - 1);
});

test("der Leser liefert zz, wo es einen Text gibt — und meldet sonst die Fallback-Sprache", () => {
  const { answer, luecken } = antwortMitZz();
  const katalog = installCatalogAnswer(answer);
  try {
    const symbol = (id: string) => katalog.symbolById.get(id)!;

    // Das Symbol ohne zz-Label: Label in der Fallback-Sprache, Karte auf zz.
    // Der Rueckfall geht JE FELD, nicht je Eintrag.
    const ohneLabel = symbol(luecken.symbolOhneLabel);
    assert.equal(labelFuer(katalog, ohneLabel, ZZ)?.sprache, katalog.fallbackLocale, "der Rueckfall meldet sich nicht");
    assert.equal(erklaerungFuer(ohneLabel.id, ZZ)?.sprache, ZZ);

    // Das Symbol ohne zz-Karte: genau andersherum.
    const ohneErklaerung = symbol(luecken.symbolOhneErklaerung);
    assert.equal(labelFuer(katalog, ohneErklaerung, ZZ)?.sprache, ZZ);
    assert.equal(erklaerungFuer(ohneErklaerung.id, ZZ)?.sprache, katalog.fallbackLocale);

    // Die Klasse ohne zz-Label — ihre Beschreibung gibt es auf zz.
    const klasse = katalog.classById.get(luecken.klasseOhneLabel)!;
    assert.equal(labelFuer(katalog, klasse, ZZ)?.sprache, katalog.fallbackLocale);
    assert.equal(beschreibungFuer(katalog, klasse, ZZ)?.sprache, ZZ);

    // Gegenprobe: Sonst bewiese das oben nur, dass immer zurueckgefallen wird.
    const vollstaendige = katalog.symbols.filter(
      (eintrag) => eintrag.id !== luecken.symbolOhneLabel && eintrag.id !== luecken.symbolOhneErklaerung,
    );
    assert.ok(vollstaendige.length >= AT_LEAST_SYMBOLS - 2);
    for (const eintrag of vollstaendige) {
      assert.deepEqual(labelFuer(katalog, eintrag, ZZ), { text: zzLabel(eintrag.id), sprache: ZZ }, eintrag.id);
      assert.deepEqual(erklaerungFuer(eintrag.id, ZZ), { text: zzCard(eintrag.id), sprache: ZZ }, eintrag.id);
    }

    // And on the page: the zz card is shown in a zz surface, without a hint.
    const html = render(vollstaendige[0].id, ZZ);
    assert.ok(html.includes(`<strong>zz-Karte zu ${vollstaendige[0].id}.</strong>`), html);
    assert.ok(html.includes(`>${zzLabel(vollstaendige[0].id)}<`));
    assert.ok(!html.includes("symbol-explanation__lang-tag"));
    // The symbol without a zz card falls back — and the panel says in which language it stands.
    const zurueck = render(ohneErklaerung.id, ZZ);
    assert.ok(zurueck.includes(`symbol-explanation__lang-tag" title="${STRINGS.en["palette.info.otherLanguage"]}">${katalog.fallbackLocale}<`));
  } finally {
    resetCatalog();
  }
});

test("eine unbekannte Sprache faellt vollstaendig zurueck — und sagt es", () => {
  const { answer } = antwortMitZz();
  const katalog = installCatalogAnswer(answer);
  try {
    assert.ok(katalog.symbols.length >= AT_LEAST_SYMBOLS);
    const labels = new Set(katalog.symbols.map((symbol) => labelFuer(katalog, symbol, "qq")?.sprache));
    const karten = new Set(katalog.symbols.map((symbol) => erklaerungFuer(symbol.id, "qq")?.sprache));
    assert.deepEqual([...labels], [katalog.fallbackLocale]);
    assert.deepEqual([...karten], [katalog.fallbackLocale]);
  } finally {
    resetCatalog();
  }
});

// --- §8.3: die Fallback-Sprache umschalten -----------------------------------

test("die Fallback-Sprache laesst sich umschalten, ohne Code anzufassen", () => {
  const { answer, luecken } = antwortMitZz({ vollstaendig: true, fallback: ZZ });
  const katalog = installCatalogAnswer(answer);
  try {
    // Der Katalog traegt die neue Fallback-Sprache — als Wert der Antwort.
    assert.equal(katalog.fallbackLocale, ZZ);
    assert.ok(katalog.symbols.length >= AT_LEAST_SYMBOLS);

    // Der Rueckfall geht jetzt nach zz — auch fuer den Eintrag, dem die alte Fallback-Sprache fehlt.
    const geluecktes = katalog.symbolById.get(luecken.symbolOhneLabel)!;
    assert.equal(geluecktes.label["en"], undefined, "die Luecke fehlt in der Antwort");
    assert.equal(labelFuer(katalog, geluecktes, "en")?.sprache, ZZ);
    assert.equal(labelFuer(katalog, geluecktes, "qq")?.sprache, ZZ);

    const sprachen = new Set(katalog.symbols.map((symbol) => labelFuer(katalog, symbol, "qq")?.sprache));
    assert.deepEqual([...sprachen], [ZZ]);
    const karten = new Set(katalog.symbols.map((symbol) => erklaerungFuer(symbol.id, "qq")?.sprache));
    assert.deepEqual([...karten], [ZZ]);
    // No file of the client names the fallback language: it is read from the catalog it is given.
    for (const datei of ["src/lib/symbols/palette.ts", "src/lib/symbols/erklaerung.ts"]) {
      const quelle = readFileSync(join(CLIENT_WURZEL, datei), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
      assert.ok(quelle.includes("catalog.fallbackLocale"), `${datei} does not read the fallback language`);
      assert.ok(!/["'](en|de)["']/.test(quelle), `${datei} names a language`);
    }
  } finally {
    resetCatalog();
  }
});

// --- Der Leser selbst ---------------------------------------------------------

test("loeseText nennt immer die gelieferte Sprache, nie die angefragte", () => {
  assert.deepEqual(loeseText({ de: "deutsch", en: "english" }, "en", "de"), {
    text: "english",
    sprache: "en",
  });
  assert.deepEqual(loeseText({ de: "deutsch" }, "en", "de"), {
    text: "deutsch",
    sprache: "de",
  });
  // Ohne beides gibt es keinen Ersatztext: ein leerer Text waere eine
  // Uebersetzung, die niemand geschrieben hat.
  assert.equal(loeseText({ fr: "francais" }, "en", "de"), null);
  assert.equal(loeseText({}, "en", "de"), null);
  assert.equal(loeseText(undefined, "en", "de"), null);
});

test("die Leser des Bestands geben die gelieferte Sprache zurueck", () => {
  const katalog = installCatalogAnswer(deliveredAnswer());
  try {
    assert.ok(katalog.symbols.length >= AT_LEAST_SYMBOLS, `nur ${katalog.symbols.length} Symbole`);
    for (const symbol of katalog.symbols) {
      // Angefragt wird eine Sprache, die es in den Daten nicht gibt — geliefert
      // wird die deklarierte Fallback-Sprache, und die Rueckgabe sagt das.
      const label = labelFuer(katalog, symbol, "qq");
      const erklaerung = erklaerungFuer(symbol.id, "qq");
      assert.equal(label?.sprache, katalog.fallbackLocale, symbol.id);
      assert.equal(erklaerung?.sprache, katalog.fallbackLocale, symbol.id);
    }
  } finally {
    resetCatalog();
  }
});


// --- Auftrag 32b: die gelieferte Sprache wird SICHTBAR -----------------------

/**
 * **Die Ernte aus 34, 35 und 36.** Seit Auftrag 34 kommt die gelieferte Sprache
 * bis ins Palettenfeld; benutzt wurde sie bis Auftrag 32b nicht. Jetzt schon:
 * Weicht sie von der Oberflaechensprache ab, steht sie im i-Feld.
 *
 * Geprueft wird auf zwei Ebenen, und beide braucht es:
 *
 *   1. die **Entscheidung** — eine reine Funktion, im Node-Testlauf vollstaendig
 *      durchspielbar;
 *   2. die **Anzeige** — dass `InlineMathEditor.tsx` sie wirklich rendert. Die
 *      Komponente laedt im Node-Testlauf nicht (React, MathLive); geprueft wird
 *      deshalb am Quelltext. Ohne diese zweite Ebene waere die Entscheidung
 *      getroffen und nirgends zu sehen — genau der Zustand vor diesem Auftrag.
 */
test("abweichende Sprache heisst sichtbar, gleiche Sprache heisst still", () => {
  assert.equal(abweichendeSprache("de", "en"), "de");
  assert.equal(abweichendeSprache("en", "de"), "en");
  assert.equal(abweichendeSprache("en", "en"), null);
  // Ein Text aus `i18n.ts` traegt keine Datensprache — es gibt nichts zu melden.
  assert.equal(abweichendeSprache(null, "en"), null);
  // Exakter Vergleich: `de-AT` ist nicht `de`, und wer das eine bekommt statt
  // des anderen, soll es sehen.
  assert.equal(abweichendeSprache("de", "de-AT"), "de");
});

test("der Rueckfall des Bestands wuerde angezeigt — fuer jedes Symbol", () => {
  /*
   * Der echte Fall, nicht ein erfundener: `qq` gibt es nicht, geliefert wird
   * die Fallback-Sprache, und genau dann muss der Hinweis stehen. Waere die
   * Anzeige an „Deutsch" oder an einer Liste festgemacht statt am Vergleich,
   * fiele das hier auf.
   */
  const katalog = installCatalogAnswer(deliveredAnswer());
  try {
    for (const symbol of katalog.symbols.slice(0, 20)) {
      const erklaerung = erklaerungFuer(symbol.id, "qq");
      assert.equal(abweichendeSprache(erklaerung?.sprache ?? null, "qq"), katalog.fallbackLocale, symbol.id);
    }
    // Und in der gelieferten Sprache selbst steht kein Hinweis.
    const inFallback = erklaerungFuer(katalog.symbols[0].id, katalog.fallbackLocale);
    assert.equal(abweichendeSprache(inFallback?.sprache ?? null, katalog.fallbackLocale), null);
  } finally {
    resetCatalog();
  }
});

test("das i-Feld zeigt den Hinweis wirklich an", () => {
  /*
   * Seit Auftrag 40 ist das i-Feld ein eigenes Modul
   * (`src/components/symbol-explanation.ts`), das die Erklaerung selbst aus dem
   * Katalog aufloest — und es rendert im Node-Testlauf. Die Naht wird trotzdem
   * am Quelltext gehalten: dass der Hinweis wirklich gerendert wird, prueft
   * `symbol-explanation.test.ts` an der Ausgabe.
   */
  const panel = readFileSync(
    join(CLIENT_WURZEL, "src/components/symbol-explanation.ts"),
    "utf8",
  ).replace(/\/\*[\s\S]*?\*\//g, "");

  assert.ok(
    panel.includes('from "../lib/symbols/sprachhinweis"'),
    "das i-Feld kennt die Entscheidung nicht",
  );
  assert.ok(
    panel.includes("abweichendeSprache(explanation?.sprache ?? null, language)"),
    "das i-Feld fragt die gelieferte Sprache nicht ab",
  );
  assert.ok(
    panel.includes('t("palette.info.otherLanguage")'),
    "der Hinweis traegt keinen erklaerenden Text",
  );
  assert.ok(
    /className: "symbol-explanation__lang-tag"/.test(panel),
    "der Hinweis wird nicht gerendert",
  );
});
