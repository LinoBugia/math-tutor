import { useEffect, useState } from "react";

/**
 * Unterkante von Excalidraws Hinweiszeile (`.HintViewer`) in Bildschirmpixeln.
 *
 * Die Zeile gibt es nur bei manchen Werkzeugen (gemessen: bei Auswahl und Text ja,
 * bei Rechteck und unserem Mathe-Werkzeug nicht) und ihre Hoehe schwankt mit der
 * Textlaenge — 23 px einzeilig, 38 px zweizeilig. Wer darunter etwas platzieren
 * will, muss also messen statt zu raten. Ohne Hinweis kommt die Unterkante der
 * Werkzeugleiste zurueck.
 */
const HINT = ".HintViewer";
const TOOLBAR = ".App-toolbar";
const FALLBACK_BOTTOM = 60;

export function useHintBottom(): number {
  const [bottom, setBottom] = useState(FALLBACK_BOTTOM);

  useEffect(() => {
    let observed: Element | null = null;
    let resizeObserver: ResizeObserver | null = null;

    const measure = () => {
      const hint = document.querySelector(HINT);
      if (hint) {
        const box = hint.getBoundingClientRect();
        // Eine leere Hinweiszeile hat Hoehe 0 — dann zaehlt die Werkzeugleiste.
        if (box.height > 0) {
          setBottom(box.bottom);
          return;
        }
      }
      const toolbar = document.querySelector(TOOLBAR);
      setBottom(toolbar ? toolbar.getBoundingClientRect().bottom : FALLBACK_BOTTOM);
    };

    const sync = () => {
      const hint = document.querySelector(HINT);
      if (hint !== observed) {
        resizeObserver?.disconnect();
        observed = hint;
        if (hint) {
          resizeObserver = new ResizeObserver(measure);
          resizeObserver.observe(hint);
        }
      }
      measure();
    };

    sync();
    const mutationObserver = new MutationObserver(sync);
    mutationObserver.observe(document.body, { childList: true, subtree: true, characterData: true });
    window.addEventListener("resize", measure);

    return () => {
      mutationObserver.disconnect();
      resizeObserver?.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, []);

  return bottom;
}
