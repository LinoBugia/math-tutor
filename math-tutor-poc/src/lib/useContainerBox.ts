import { useEffect, useState, type RefObject } from "react";

/**
 * Lage und Groesse der Zeichenflaeche im Fenster.
 *
 * Gebraucht seit Auftrag 12: die App sass frueher allein im Dokument, ihre linke
 * obere Ecke lag also bei (0,0). Alles, was per `getBoundingClientRect()`
 * gemessen und danach absolut in `.app` platziert wurde — der ƒ(x)-Knopf an
 * Excalidraws Textfeld, die Tutor-Legende unter der Hinweiszeile — kam damit
 * automatisch richtig heraus.
 *
 * In der Haupt-App ist die Zeichenflaeche ein Panel neben dem Chat. Fenster- und
 * Containerkoordinaten fallen auseinander, und beide Elemente saessen ohne
 * Korrektur genau um die Panelposition daneben.
 *
 * **Nicht fuer Szenenkoordinaten.** Was aus `sceneCoordsToViewportCoords()`
 * kommt, wird mit `appState.offsetLeft/offsetTop` zurueckgerechnet — mit
 * demselben Wert, mit dem es hingerechnet wurde. Eine eigene Messung koennte
 * dort waehrend eines Resize um einen Frame abweichen, und das waere sichtbar.
 */
export type ContainerBox = { left: number; top: number; width: number; height: number };

const EMPTY: ContainerBox = { left: 0, top: 0, width: 0, height: 0 };

export function useContainerBox(ref: RefObject<HTMLElement | null>): ContainerBox {
  const [box, setBox] = useState<ContainerBox>(EMPTY);

  useEffect(() => {
    const element = ref.current;
    if (!element) return;

    const measure = () => {
      const rect = element.getBoundingClientRect();
      setBox((previous) =>
        previous.left === rect.left &&
        previous.top === rect.top &&
        previous.width === rect.width &&
        previous.height === rect.height
          ? previous
          : { left: rect.left, top: rect.top, width: rect.width, height: rect.height },
      );
    };

    measure();

    /*
     * Drei Ausloeser, und alle drei sind noetig:
     *   - ResizeObserver: das Ziehen der Trennlinie und das Ein-/Ausklappen des
     *     Chatpanels aendern die Groesse, aber loesen kein `resize` am Fenster aus;
     *   - `resize`: Fensterwechsel und Geraetedrehung;
     *   - `scroll` in der Capture-Phase: eine scrollende Huelle verschiebt die
     *     Flaeche, ohne ihre Groesse anzufassen.
     */
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    window.addEventListener("resize", measure);
    window.addEventListener("scroll", measure, true);

    return () => {
      observer.disconnect();
      window.removeEventListener("resize", measure);
      window.removeEventListener("scroll", measure, true);
    };
  }, [ref]);

  return box;
}
