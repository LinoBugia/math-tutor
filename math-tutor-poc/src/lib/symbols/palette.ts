/**
 * Die Symbolpalette — Auftrag 32a, §3.2, auf Grundlage von
 * `project-management/architecture/FEATURE-MATH-SYMBOLS.md`.
 *
 * **Die Regel, entschieden am 2026-09-04** (Abnahme 25a/33 §4, aus den Messungen
 * in Bericht 33 §9):
 *
 * > Fachklassen werden **vereinigt** — was die Aufgabe braucht.
 * > Die Stufenklasse **schneidet** — was der Lernende schon kennt.
 * > Die Palette ist `Vereinigung(fach) ∩ stufe`.
 *
 * ## Since order 49b the rule reads the catalog it is given
 *
 * The rule itself is unchanged. What changed is where its data come from and
 * how the stage cuts:
 *
 * * **The catalog is a parameter.** Until 49b this module imported generated
 *   master data; now every function takes the catalog the host delivered
 *   (`catalog.ts`). The module stays pure — no host, no `fetch`, no React, no
 *   store — and is checked in the Node run against catalogs built for the test.
 * * **The stage rule comes from the catalog** (decision of 2026-10-02 §1):
 *   `cumulative` highlights the symbols of the task's stage **and of every
 *   lower one**, `exact` those of that stage alone. Which of the two holds is a
 *   row of the host; this module has no default. The order of the stages is
 *   the catalog's `stageOrder`, not a list here.
 * * **A symbol has exactly one stage**, in `stageClassId`, and its `classIds`
 *   are topics and notation groups without it.
 * * **Base symbols stand in a category of their own** (decision §2), visible in
 *   every task whatever its classes say — `baseSymbolsOf()`. The
 *   recommendation leaves them out: they are already on the page, and "die
 *   Kategorie macht sie für die Anzeige überflüssig".
 *
 * ## Which named classes count
 *
 * Every named class that **carries symbols** joins the union: topics and
 * notation groups. Until 49b the two notation classes of the first vocabulary
 * were left out, because a model could have chosen them and flooded the
 * palette. Since order 49 a model is not offered notation groups at all; a
 * notation group in a list was put there by a curated sheet or by the
 * migration of an old list (`vergleiche-und-relationen` became
 * `notation-relations`) — in both cases on purpose. A superclass carries no
 * symbols; it is reported, like an unknown id, and adds nothing.
 */
import type { CatalogClass, CatalogSymbol, SymbolCatalog } from "./catalog";
import { loeseText, type AufgeloesterText, type Sprachtexte } from "./text";

/** Was beim Klick ins Feld geht: die Vorlage, sonst das Symbol selbst. */
export function vorlageFuer(symbol: CatalogSymbol): string {
  return symbol.insert ?? symbol.latex;
}

export type PaletteQuelle = "klassen" | "rueckfall";

export type Palette = {
  /** `rueckfall`, wenn keine Klasse vorliegt, die Symbole traegt — dann gibt es nichts zu empfehlen. */
  readonly quelle: PaletteQuelle;
  readonly symbole: readonly CatalogSymbol[];
  /** The named classes that carry symbols — topics and notation groups. */
  readonly fachklassen: readonly string[];
  readonly stufen: readonly string[];
  /** Groesse der reinen Vereinigung, **vor** dem Schnitt mit der Stufe. */
  readonly vereinigung: number;
  /** Named superclasses: known, but they carry no symbols and add nothing. */
  readonly superclasses: readonly string[];
  /**
   * Kennungen ohne Eintrag im Bestand. Sie werden verworfen, aber ausgewiesen:
   * eine leere Palette ohne Grund ist schlimmer als gar keine Klasse
   * (`FEATURE-MATH-SYMBOLS.md` §3.2).
   */
  readonly unbekannteKlassen: readonly string[];
};

export type PaletteOptionen = {
  /**
   * F-3, der Schalter des Lernenden: die volle Vereinigung statt des Schnitts.
   * Ohne ihn waere eine falsche Klassifikation eine Blockade statt einer
   * Unbequemlichkeit.
   */
  readonly volleVereinigung?: boolean;
};

/**
 * The stages a list of named stages lets through, by the catalog's rule.
 *
 * `exact`: the named stages. `cumulative`: every stage up to the highest named
 * one, in the catalog's order. A list names one stage in practice; with several
 * the highest decides, which is the generous reading.
 */
export function stagesInReach(catalog: SymbolCatalog, named: readonly string[]): ReadonlySet<string> {
  if (catalog.stageRule === "exact") return new Set(named);
  const highest = Math.max(...named.map((id) => catalog.stageOrder.indexOf(id)));
  return new Set(catalog.stageOrder.slice(0, highest + 1));
}

/** The base symbols of the catalog, in the operator's order — visible in every task. */
export function baseSymbolsOf(catalog: SymbolCatalog): readonly CatalogSymbol[] {
  return catalog.baseSymbols.flatMap((id) => {
    const symbol = catalog.symbolById.get(id);
    return symbol === undefined ? [] : [symbol];
  });
}

/**
 * `Vereinigung(fach) ∩ stufe`, aus einer Klassenliste, wie sie an
 * `subexercises.symbol_classes` steht — over the catalog it is given.
 *
 * Ohne Klasse, die Symbole traegt, gibt es nichts zu vereinigen — dann
 * `rueckfall`: die Empfehlung ist leer, und die Oberflaeche sagt das. Ohne
 * Stufe entfaellt der Schnitt; die Vereinigung ist dann grosszuegig, aber nie
 * leer. The base symbols are never part of the result.
 */
export function paletteFuer(
  catalog: SymbolCatalog,
  symbolClasses: readonly string[],
  optionen: PaletteOptionen = {},
): Palette {
  const fachklassen: string[] = [];
  const stufen: string[] = [];
  const superclasses: string[] = [];
  const unbekannteKlassen: string[] = [];

  for (const id of symbolClasses) {
    const klasse = catalog.classById.get(id);
    if (!klasse) unbekannteKlassen.push(id);
    else if (klasse.kind === "stage") stufen.push(id);
    else if (klasse.kind === "superclass") superclasses.push(id);
    else fachklassen.push(id);
  }

  const leer = { fachklassen, stufen, superclasses, unbekannteKlassen } as const;

  if (fachklassen.length === 0) {
    return { quelle: "rueckfall", symbole: [], vereinigung: 0, ...leer };
  }

  const base = new Set(catalog.baseSymbols);
  const vereinigung = catalog.symbols.filter(
    (symbol) => !base.has(symbol.id) && fachklassen.some((id) => symbol.classIds.includes(id)),
  );

  let geschnitten = vereinigung;
  if (!optionen.volleVereinigung && stufen.length > 0) {
    const reach = stagesInReach(catalog, stufen);
    geschnitten = vereinigung.filter((symbol) => reach.has(symbol.stageClassId));
  }

  return {
    quelle: "klassen",
    symbole: geschnitten,
    vereinigung: vereinigung.length,
    ...leer,
  };
}

/**
 * Die Bezeichnung eines Symbols oder einer Klasse in der gewuenschten Sprache —
 * Auftrag 34 §6.3.
 *
 * Gibt Text **und gelieferte Sprache** zurueck. Der Rueckfall geht auf die
 * Fallback-Sprache, die der Katalog deklariert; er steht damit an genau einer
 * Stelle und nicht als Literal in der Oberflaeche.
 *
 * Nimmt bewusst nur `{ label }` entgegen und nicht `CatalogSymbol | CatalogClass`:
 * Beide tragen dasselbe Feld, und eine Fallunterscheidung waere zwei Wege zu
 * derselben Auflosung.
 */
export function labelFuer(
  catalog: SymbolCatalog,
  eintrag: { readonly label: Sprachtexte },
  sprache: string,
): AufgeloesterText | null {
  return loeseText(eintrag.label, sprache, catalog.fallbackLocale);
}

/** Die Beschreibung einer Klasse. Anzeige, sonst nichts — sie geht in keinen Prompt. */
export function beschreibungFuer(
  catalog: SymbolCatalog,
  klasse: CatalogClass,
  sprache: string,
): AufgeloesterText | null {
  return loeseText(klasse.description, sprache, catalog.fallbackLocale);
}
