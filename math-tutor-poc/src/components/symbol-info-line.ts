/**
 * The info line at the head of the palette — assignment 41, complaint (b).
 *
 * It replaces the `i` that stood at every one of the 320 symbol keys, and the
 * native tooltip. It names the symbol last pointed at, focused or inserted, and
 * it carries the ONE `i` of the palette: a real button, always rendered, always
 * in the tab order — never revealed by hover, because a tablet has no hover.
 * The model behind it is `lib/symbols/interaction.ts`.
 *
 * `createElement` and no DOM call, like `symbol-explanation.ts`: the Node test
 * run renders this line and holds that the `i` is there in every state.
 *
 * The only text it shows besides UI strings is a catalog **label** — master
 * data, rendered as a plain text child, through no Markdown renderer.
 */
import { createElement, type MouseEvent, type ReactElement } from "react";
import type { Translate } from "../lib/i18n";

export type SymbolInfoLineProps = {
  /** Catalog label of the current symbol, or `null` before any symbol was touched. */
  readonly label: string | null;
  /** The `i` is armed: the next symbol key explains instead of inserting. */
  readonly inspecting: boolean;
  readonly t: Translate;
  readonly onToggleInspect: () => void;
};

/** Keeps the focus in the formula — arming the `i` must not cost the caret. */
function keepFocus(event: MouseEvent<HTMLButtonElement>): void {
  event.preventDefault();
}

export function SymbolInfoLine({
  label,
  inspecting,
  t,
  onToggleInspect,
}: SymbolInfoLineProps): ReactElement {
  const text = inspecting
    ? t("palette.inspect.prompt")
    : label === null
      ? t("palette.inspect.idle")
      : label;
  const named = !inspecting && label !== null;

  return createElement(
    "div",
    { className: `symbol-info-line${inspecting ? " symbol-info-line--inspecting" : ""}` },
    createElement(
      "span",
      {
        className: `symbol-info-line__text${named ? " symbol-info-line__text--named" : ""}`,
        // Announced when it changes — it is the tooltip's replacement.
        "aria-live": "polite",
      },
      text,
    ),
    createElement(
      "button",
      {
        type: "button",
        className: "symbol-info-line__inspect",
        title: t("palette.inspect"),
        "aria-label": t("palette.inspect"),
        "aria-pressed": inspecting,
        onMouseDown: keepFocus,
        onClick: onToggleInspect,
      },
      "i",
    ),
  );
}
