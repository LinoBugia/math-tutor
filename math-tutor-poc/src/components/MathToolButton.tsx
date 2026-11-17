import { useT } from "../lib/LanguageProvider";

type Props = {
  active: boolean;
  onToggle: () => void;
};

/**
 * Werkzeug-Button fuer den Mathe-Modus. Optisch an Excalidraws ToolIcon angelehnt,
 * damit er in der Tool-Reihe nicht wie ein Fremdkoerper wirkt.
 */
export function MathToolButton({ active, onToggle }: Props) {
  const t = useT();

  return (
    <button
      type="button"
      className={`math-tool${active ? " math-tool--active" : ""}`}
      title={t("tool.math.title")}
      aria-label={t("tool.math.label")}
      aria-pressed={active}
      onClick={onToggle}
    >
      {/* KaTeX_Math kommt mit MathLive mit — damit sieht das f wie echte Mathe aus. */}
      <span className="math-tool__glyph">f(x)</span>
    </button>
  );
}
