/**
 * The symbol palette — what it shows, as a component of its own (order 49b §3).
 *
 * ```text
 * before Connect to TIHS    the quick building blocks, and a sentence that says so
 *
 * after it                  BASIC SYMBOLS      always, whatever the task's classes say
 *                           FOR THIS EXERCISE  Vereinigung(Fachklassen) ∩ Stufe,
 *                                              the stage rule read from the catalog
 *                           ALL SYMBOLS        every class of the catalog (since order 40)
 * ```
 *
 * ## Why this is not inside `InlineMathEditor.tsx` any more
 *
 * The editor needs MathLive and therefore a browser; nothing it renders could
 * be asked in the Node test run. But what the palette *shows* is exactly what
 * order 49b makes assurances about — the base symbols are visible in every
 * task, the stage rule is the catalog's, no catalog text is built in. So the
 * content of the palette lives here, without MathLive and without the DOM, and
 * `tests/symbol-palette-view.test.ts` renders it and asks the markup. The
 * editor keeps what needs the browser: the field, the placement, the focus.
 *
 * The one thing of MathLive the keys need — the markup of a formula — comes in
 * as the function `preview`.
 *
 * ## What it takes, and what it does not
 *
 * The catalog comes in as a prop (`null`: not connected). The texts of the
 * explanation do **not** pass through here: the panel gets an id and resolves
 * the card itself (`symbol-explanation.ts`). No class id stands in this file as
 * a string, and no symbol id — both come from the catalog.
 *
 * About the recommendation the surface says only what it is. A class list that
 * grows (B-4) changes the recommendation, and that stays uncommented — point 9
 * of the nine limits.
 */
import { useMemo, type CSSProperties, type ReactElement } from "react";
import type { Translate } from "../lib/i18n";
import type { SymbolCatalog } from "../lib/symbols/catalog";
import type { InteractionState } from "../lib/symbols/interaction";
import { baseSymbolsOf, beschreibungFuer, labelFuer, paletteFuer } from "../lib/symbols/palette";
import {
  keyOfSymbol,
  paletteKeyById,
  quickBlockKeys,
  type PaletteKey,
} from "../lib/symbols/palette-keys";
import { stockRows, type StockEntry, type StockHeading } from "../lib/symbols/stock";
import { SymbolExplanation } from "./symbol-explanation";
import { SymbolInfoLine } from "./symbol-info-line";

/** What a symbol key reports: the one way every device has, and the two shortcuts. */
export type SymbolKeyAction = "press" | "secondary" | "point";

export type SymbolPaletteProps = {
  /** The catalog the host delivered, or `null` before *Connect to TIHS*. */
  readonly catalog: SymbolCatalog | null;
  /** The classes of the chosen subexercise, as the host sent them. */
  readonly classIds: readonly string[];
  /** F-3: the whole union instead of the cut with the stage. */
  readonly wholeTopics: boolean;
  /** Which classes of the stock are open. */
  readonly expanded: ReadonlySet<string>;
  readonly interaction: InteractionState;
  readonly language: string;
  readonly t: Translate;
  /** Developer switch of the explanation panel. */
  readonly sample: boolean;
  /** The markup of a formula for a key's face — MathLive's in the browser. */
  readonly preview: (latex: string) => string;
  /** Classes and inline style of the surface: its side, its size, its rows. */
  readonly className: string;
  readonly style?: CSSProperties;
  readonly onSymbol: (action: SymbolKeyAction, id: string, key: HTMLElement | null) => void;
  readonly onToggleInspect: () => void;
  readonly onToggleClass: (id: string) => void;
  readonly onToggleWholeTopics: () => void;
  readonly onInsertExplained: () => void;
  readonly onCloseExplanation: () => void;
};

export function SymbolPalette({
  catalog,
  classIds,
  wholeTopics,
  expanded,
  interaction,
  language,
  t,
  sample,
  preview,
  className,
  style,
  onSymbol,
  onToggleInspect,
  onToggleClass,
  onToggleWholeTopics,
  onInsertExplained,
  onCloseExplanation,
}: SymbolPaletteProps): ReactElement {
  /**
   * The base symbols — the category that is on the page in every task
   * (decision of 2026-10-02 §2). It hangs on the catalog alone: neither the
   * class list nor the stage is asked.
   */
  const base = useMemo<readonly PaletteKey[]>(
    () =>
      catalog === null
        ? []
        : baseSymbolsOf(catalog).map((symbol) => keyOfSymbol(catalog, symbol, language)),
    [catalog, language],
  );

  /**
   * Die Empfehlung: `Vereinigung(fach) ∩ stufe` — Hervorhebung, kein Filter
   * (Auftrag 40 §2). Sie holt nach vorn und nimmt nichts weg: der Vorrat
   * darunter zeigt immer alle Klassen. `null` without a class that carries
   * symbols — then the slot shows its empty state.
   */
  const recommendation = useMemo<readonly PaletteKey[] | null>(() => {
    if (catalog === null) return null;
    const palette = paletteFuer(catalog, classIds, { volleVereinigung: wholeTopics });
    return palette.quelle === "klassen"
      ? palette.symbole.map((symbol) => keyOfSymbol(catalog, symbol, language))
      : null;
  }, [catalog, classIds, wholeTopics, language]);

  /**
   * The stock: every class of the catalog (`symbolStock(catalog)`), as the rows
   * of the list — each class that carries symbols, under the heading of its
   * group. It hangs on the master data, never on the exercise.
   */
  const stock = useMemo(() => (catalog === null ? [] : stockRows(catalog)), [catalog]);

  /** Before *Connect to TIHS*: the quick building blocks (F-2). */
  const quickBlocks = useMemo(() => (catalog === null ? quickBlockKeys(t) : []), [catalog, t]);

  /** What the info line names: the label of the current key, in the source that is on the page. */
  const currentLabel =
    interaction.current === null
      ? null
      : (paletteKeyById(catalog, interaction.current, language, t)?.label ?? null);

  /** The id whose explanation is open — only if it is a key of the source on the page. */
  const explained =
    interaction.explained !== null &&
    paletteKeyById(catalog, interaction.explained, language, t) !== null
      ? interaction.explained
      : null;

  /**
   * A symbol of the palette: ONE key (assignment 41). It inserts — always,
   * except for the single pick the `i` of the info line has armed.
   *
   * Pointer-over, focus and right-click are SHORTCUTS: they name the symbol in
   * the info line or open its explanation directly. Nothing depends on them —
   * a tablet has neither hover nor right-click, and `interaction.ts` with its
   * test holds that press and `i` alone reach everything. The right-click
   * replaces the browser's context menu on the key and nowhere else; what it
   * opens closes with Escape, with its close button or by inserting.
   *
   * No native `title`: the info line names the symbol at once, a tooltip
   * would arrive a second later on top of the neighbouring keys.
   */
  const chip = (item: PaletteKey) => (
    <button
      type="button"
      key={item.id}
      className="symbol-chip"
      data-symbol={item.id}
      aria-label={item.label}
      // Ohne preventDefault nimmt der Klick dem Feld den Fokus,
      // bevor insert() ihn zurueckgeben kann.
      onMouseDown={(event) => event.preventDefault()}
      onClick={(event) => onSymbol("press", item.id, event.currentTarget)}
      onContextMenu={(event) => {
        event.preventDefault();
        onSymbol("secondary", item.id, event.currentTarget);
      }}
      onPointerEnter={() => onSymbol("point", item.id, null)}
      onFocus={() => onSymbol("point", item.id, null)}
      dangerouslySetInnerHTML={{ __html: preview(item.preview) }}
    />
  );

  /**
   * What stands above a group of classes: the label of their superclass from
   * the catalog, or — for notation groups and stages, which have none — the
   * name of their kind in the surface's own words.
   */
  const headingRow = (loaded: SymbolCatalog, heading: StockHeading) => {
    if (heading.by === "kind") {
      return (
        <h4 className="symbol-superclass" key={`kind:${heading.kind}`} data-group={heading.kind}>
          {t(heading.kind === "notation" ? "palette.group.notation" : "palette.group.stages")}
        </h4>
      );
    }
    const id = heading.klasse.id;
    return (
      <h4 className="symbol-superclass" key={`superclass:${id}`} data-superclass={id}>
        {labelFuer(loaded, heading.klasse, language)?.text ?? id}
      </h4>
    );
  };

  /** One class of the stock: a row that expands to its description and its symbols. */
  const classEntry = (loaded: SymbolCatalog, entry: StockEntry) => {
    const id = entry.klasse.id;
    const label = labelFuer(loaded, entry.klasse, language)?.text ?? id;
    const open = expanded.has(id);
    const bodyId = `symbol-class-${id}`;
    const description = open ? beschreibungFuer(loaded, entry.klasse, language) : null;
    return (
      <div className="symbol-class" key={id} data-class={id}>
        <button
          type="button"
          className="symbol-class__toggle"
          aria-expanded={open}
          aria-controls={open ? bodyId : undefined}
          onMouseDown={(event) => event.preventDefault()}
          onClick={() => onToggleClass(id)}
        >
          <span className="symbol-class__caret" aria-hidden="true">
            {open ? "▾" : "▸"}
          </span>
          <span className="symbol-class__label">{label}</span>
          <span className="symbol-class__count">
            {t("palette.class.count", { count: entry.symbole.length })}
          </span>
        </button>
        {open && (
          <div className="symbol-class__body" id={bodyId}>
            {description === null ? null : (
              <p className="symbol-class__description">{description.text}</p>
            )}
            <div className="symbol-grid">
              {entry.symbole.map((symbol) => chip(keyOfSymbol(loaded, symbol, language)))}
            </div>
          </div>
        )}
      </div>
    );
  };

  return (
    <div
      className={[
        className,
        explained !== null ? "symbol-palette--explaining" : "",
        interaction.inspecting ? "symbol-palette--inspecting" : "",
      ]
        .filter(Boolean)
        .join(" ")}
      style={style}
      data-palette-source={catalog === null ? "quick-blocks" : "catalog"}
      data-catalog-revision={catalog?.revision}
    >
      <SymbolInfoLine
        label={currentLabel}
        inspecting={interaction.inspecting}
        t={t}
        onToggleInspect={onToggleInspect}
      />

      {catalog === null ? (
        /*
          Not connected (order 49b §2): the quick building blocks, and the
          sentence that says what is missing and where it comes from. Honest
          rather than empty — and no catalog text, because there is none here.
        */
        <div
          className="symbol-palette__section symbol-palette__section--stock symbol-palette__section--offline"
          data-palette="quick-blocks"
        >
          <div className="symbol-palette__head">
            <span className="symbol-palette__title">{t("palette.offline.title")}</span>
          </div>
          <p className="symbol-palette__note" role="note">
            {t("palette.offline.note")}
          </p>
          <div className="symbol-palette__stock">
            <div className="symbol-grid">{quickBlocks.map(chip)}</div>
          </div>
        </div>
      ) : (
        <>
          <div className="symbol-palette__section symbol-palette__section--task">
            {/*
              The base symbols: on the page in every task. Not inside the
              recommendation and not behind a condition on it — an exercise
              whose classes carry none of them shows them all the same.
            */}
            {base.length > 0 && (
              <div className="symbol-palette__base" data-palette="base">
                <span className="symbol-palette__title symbol-palette__title--inline">
                  {t("palette.base")}
                </span>
                <div className="symbol-grid">{base.map(chip)}</div>
              </div>
            )}

            <div className="symbol-palette__head">
              <span className="symbol-palette__title">{t("palette.task")}</span>
              {/*
                F-3. Nur da, wo er etwas bewirkt: ohne Klassen gibt es keine
                Empfehlung, die er weiten koennte.
              */}
              {recommendation !== null && (
                <button
                  type="button"
                  className={`palette-switch${wholeTopics ? " palette-switch--on" : ""}`}
                  title={t(wholeTopics ? "palette.all.off" : "palette.all.on")}
                  aria-pressed={wholeTopics}
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={onToggleWholeTopics}
                >
                  {t("palette.all")}
                </button>
              )}
            </div>

            <div className="symbol-palette__recommendation" data-palette="recommendation">
              {recommendation === null ? (
                <p className="symbol-palette__empty">{t("palette.noExercise")}</p>
              ) : recommendation.length === 0 ? (
                /*
                  Eine falsche Klassifikation darf keine Sackgasse sein: steht hier
                  nichts, sagt die Oberflaeche warum und zeigt auf den Schalter —
                  und der Vorrat darunter hat ohnehin alles.
                */
                <p className="symbol-palette__empty">{t("palette.empty")}</p>
              ) : (
                <div className="symbol-grid">{recommendation.map(chip)}</div>
              )}
            </div>
          </div>

          <div className="symbol-palette__section symbol-palette__section--stock">
            <div className="symbol-palette__head symbol-palette__head--stock">
              <span className="symbol-palette__title">{t("palette.stock")}</span>
            </div>

            <div className="symbol-palette__stock" data-palette="stock">
              {stock.map((item) =>
                item.row === "heading" ? headingRow(catalog, item.heading) : classEntry(catalog, item.entry),
              )}
            </div>
          </div>
        </>
      )}

      {/*
        Das Erklaerungsfeld (`FEATURE-MATH-SYMBOLS.md` §3.3), seit Auftrag 40
        eine Flaeche mit Raum: es ueberlagert die Palette in deren Groesse,
        traegt lange Markdown-Texte, rollt und schliesst. Es bekommt die
        KENNUNG des Symbols und loest den Text selbst aus dem Katalog auf —
        der Text geht in keinen Koerper und in keine Dynamic Variable, und
        kein Modelltext kann hier hinein.
      */}
      {explained !== null && (
        <SymbolExplanation
          key={explained}
          symbolId={explained}
          language={language}
          t={t}
          sample={sample}
          onInsert={onInsertExplained}
          onClose={onCloseExplanation}
        />
      )}
    </div>
  );
}
