import { useEffect, useState } from "react";

/**
 * Excalidraw bietet KEINE offizielle API, um eigene Werkzeuge in die Haupt-Toolbar
 * zu haengen — `UIOptions.tools` kennt nur `image: boolean`. Offiziell sind nur
 * renderTopRightUI, Footer, MainMenu und Sidebar.
 *
 * Wir haengen den Button deshalb per Portal in die Tool-Reihe. Das ist getestet
 * (ueberlebt Tool-Wechsel, Zeichnen, Selektion und das Extra-Tools-Dropdown), haengt
 * aber an einem internen Klassennamen. Findet der Hook den Knoten nicht, meldet er
 * `unavailable` — der Aufrufer weicht dann auf renderTopRightUI aus.
 */
const TOOLBAR_SELECTOR = ".App-toolbar .Stack_horizontal";
const GIVE_UP_AFTER_MS = 5000;

export function useToolbarSlot(): { node: HTMLElement | null; unavailable: boolean } {
  const [node, setNode] = useState<HTMLElement | null>(null);
  const [unavailable, setUnavailable] = useState(false);

  useEffect(() => {
    const find = () => document.querySelector<HTMLElement>(TOOLBAR_SELECTOR);

    const existing = find();
    if (existing) {
      setNode(existing);
      return;
    }

    // Excalidraw mountet asynchron — auf das Erscheinen der Toolbar warten.
    const observer = new MutationObserver(() => {
      const found = find();
      if (found) {
        observer.disconnect();
        clearTimeout(timer);
        setNode(found);
      }
    });
    observer.observe(document.body, { childList: true, subtree: true });

    const timer = setTimeout(() => {
      observer.disconnect();
      setUnavailable(true);
    }, GIVE_UP_AFTER_MS);

    return () => {
      observer.disconnect();
      clearTimeout(timer);
    };
  }, []);

  return { node, unavailable };
}
