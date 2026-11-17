import { useEffect, useState } from "react";

/**
 * Meldet, ob Excalidraw gerade seinen Text-Editor offen hat — und wo er steht.
 *
 * Excalidraw legt dafuer ein `textarea.excalidraw-wysiwyg` ueber die Zeichenflaeche.
 * Eine offizielle API dafuer gibt es nicht; `appState.editingTextElement` verraet zwar
 * das Element, aber nicht seine Bildschirmposition. Deshalb wird die Textarea selbst
 * beobachtet.
 *
 * Sie waechst waehrend des Tippens mit, also reicht ein einmaliges Messen nicht —
 * ResizeObserver haelt das Rechteck aktuell.
 */
export type TextEditingRect = {
  left: number;
  top: number;
  width: number;
  height: number;
};

const SELECTOR = "textarea.excalidraw-wysiwyg";

export function useTextEditing(): TextEditingRect | null {
  const [rect, setRect] = useState<TextEditingRect | null>(null);

  useEffect(() => {
    let current: HTMLTextAreaElement | null = null;
    let resizeObserver: ResizeObserver | null = null;

    const measure = () => {
      if (!current || !current.isConnected) {
        setRect(null);
        return;
      }
      const box = current.getBoundingClientRect();
      setRect({ left: box.left, top: box.top, width: box.width, height: box.height });
    };

    const attach = (node: HTMLTextAreaElement | null) => {
      if (node === current) return;
      resizeObserver?.disconnect();
      resizeObserver = null;
      current = node;

      if (!node) {
        setRect(null);
        return;
      }
      resizeObserver = new ResizeObserver(measure);
      resizeObserver.observe(node);
      measure();
    };

    const scan = () => attach(document.querySelector<HTMLTextAreaElement>(SELECTOR));

    scan();
    const mutationObserver = new MutationObserver(scan);
    mutationObserver.observe(document.body, { childList: true, subtree: true });

    return () => {
      mutationObserver.disconnect();
      resizeObserver?.disconnect();
    };
  }, []);

  return rect;
}

/** Die aktuell offene Textarea, falls vorhanden. */
export function getTextEditingTextarea(): HTMLTextAreaElement | null {
  return document.querySelector<HTMLTextAreaElement>(SELECTOR);
}
