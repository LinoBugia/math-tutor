import { useEffect, useState } from "react";
import { sceneCoordsToViewportCoords } from "@excalidraw/excalidraw";
import type { AppState } from "@excalidraw/excalidraw/types";
import { TutorEye } from "./TutorEye";
import type { InkBox } from "../lib/ink-regions";
import type { TutorTab } from "../lib/tutorVisibility";
import type { TutorSeenState } from "../lib/useTutorCanvasContext";

/** Ein Kasten samt Auge, fertig beschrieben. Was drinsteht, entscheidet der Aufrufer. */
export type OverlayRegion = {
  /** Regions-ID. Sie entscheidet ueber Hover, Auge-Zustand und React-Key. */
  key: string;
  /** Strichart des Kastens: ergibt die Klasse `region-box--<variant>`. */
  variant: string;
  /** Lage in SZENEN-Koordinaten. Die Umrechnung macht diese Ebene. */
  box: InkBox;
  tabs: TutorTab[];
  resetKey: string;
  /** Zusatzattribute fuer Testskripte, etwa `data-region`. */
  data?: Record<string, string | number>;
};

type Props = {
  regions: readonly OverlayRegion[];
  /**
   * Momentaufnahme der Ansicht (Scroll, Zoom, Versatz). Kommt fertig von App,
   * damit diese Ebene eine reine Funktion ihrer Eigenschaften bleibt: neue
   * Ansicht -> neue Eigenschaft -> neues Rendering. Kein eigener Zustand.
   */
  view: AppState;
  /** Region unter dem Zeiger. Nur diese wird gezeigt — siehe unten. */
  hoveredId: string | null;
  /**
   * Darf das Auge erscheinen? Falsch, solange ein Zeichenwerkzeug scharf ist:
   * beim Schreiben streift der Zeiger laufend Regionen, und ein aufpoppender Knopf
   * mitten auf der Flaeche stoert genau dann am meisten.
   */
  showEye: boolean;
  /**
   * Hat der Tutor diese Region schon bekommen? Dieselbe Auskunft wie am Element —
   * bewusst hereingereicht statt hier gebildet, damit es nur eine Quelle gibt.
   */
  seenStateOf: (elementId: string) => TutorSeenState | null;
};

/**
 * Die grauen Kaesten ueber der Handschrift — Projektauftrag 2, §6.C.
 *
 * Ausdruecklich eine OVERLAY-Ebene und kein Szeneninhalt: hier entsteht kein
 * Excalidraw-Element. Waeren die Kaesten Szenenelemente, waeren sie beim naechsten
 * Lesen selbst wieder Eingabe und die Regionsbildung liefe auf ihre eigenen
 * Ergebnisse (Auftrag 2, §3.3 und §3.7).
 *
 * Der Kasten selbst traegt KEINE Beschriftung. Was der Tutor hier bekommt, sagt
 * das bekannte Auge in der rechten oberen Ecke — dieselbe Geste wie an Werkzeugen
 * und Elementen. Im Standardbau sagt es genau eine Sache: „Handschrift, die ich
 * nicht lesen kann." Ein Inhalt steht dort nie.
 *
 * EINE Regel fuer alles: sichtbar ist nur die Region unter dem Zeiger, und dann
 * Kasten und Auge gemeinsam. Dauerhaft eingeblendet legten sich die Rahmen wie ein
 * Raster ueber die Skizze; die Region ist eine Auskunft auf Nachfrage, kein
 * Bestandteil der Zeichnung. Ein geoeffnetes Auge haelt seine Region sichtbar,
 * sonst risse das Panel beim Hinzeigen ab.
 *
 * Zwei Ebenen, weil sie unterschiedlich hoch liegen muessen: die Kaesten bleiben
 * unter Excalidraws Bedienfeldern, die Augen darueber, damit ihr Panel nicht
 * angeschnitten wird. Beide lassen Zeigerereignisse durch, nur der Auge-Knopf
 * selbst nicht.
 *
 * Seit Auftrag 19 ist die Ebene inhaltsfrei: WAS eine Region sagt, entscheidet
 * der Aufrufer. Der Standardbau schickt ungelesene Ink herein, der pausierte
 * OCR-Pfad seine Annotationen — beide durch dieselbe Darstellung, damit sie nicht
 * auseinanderlaufen koennen.
 */
export function RegionOverlay({ regions, view, hoveredId, showEye, seenStateOf }: Props) {
  const [openId, setOpenId] = useState<string | null>(null);

  /*
   * Escape und Klick daneben schliessen das Panel — dieselben zwei Gesten wie beim
   * Auge am Element (siehe App). Ohne das blieb es offen stehen, bis man denselben
   * Knopf noch einmal traf; bei mehreren Regionen war das schlicht kaputt.
   */
  useEffect(() => {
    if (!openId) return;

    const onPointerDown = (event: PointerEvent) => {
      if ((event.target as HTMLElement | null)?.closest(".tutor-eye")) return;
      setOpenId(null);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpenId(null);
    };

    /*
     * Beide in der Capture-Phase. Fuer Escape ist das Pflicht: liegt der Fokus auf
     * der Zeichenflaeche, behandelt Excalidraw die Taste selbst und sie erreicht
     * einen Listener in der Bubble-Phase nicht mehr. Gemessen in Chromium und
     * WebKit — das Panel liess sich dann nur durch erneuten Klick schliessen.
     */
    document.addEventListener("pointerdown", onPointerDown, true);
    window.addEventListener("keydown", onKeyDown, true);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown, true);
      window.removeEventListener("keydown", onKeyDown, true);
    };
  }, [openId]);

  /**
   * Szenen-Box -> Rechteck in der Overlay-Ebene.
   *
   * `sceneCoordsToViewportCoords` liefert FENSTER-Koordinaten: es addiert
   * `offsetLeft`/`offsetTop` der Zeichenflaeche. Diese Ebene liegt aber absolut
   * ueber der Zeichenflaeche, nicht ueber dem Fenster — also wird derselbe
   * Offset wieder abgezogen.
   *
   * Solange die App das ganze Fenster fuellte, war er null und der Schritt
   * unsichtbar. Seit sie als Arbeitsflaeche neben dem Chat haengt, ist er die
   * Panelposition, und ohne ihn saessen alle Kaesten um diese Strecke daneben.
   *
   * Bewusst aus `view` und nicht aus einer eigenen Messung: es ist exakt der
   * Wert, mit dem oben hingerechnet wurde. Zwei Quellen koennten waehrend eines
   * Resize um einen Frame auseinanderliegen — sichtbar als springender Kasten.
   */
  const place = (box: InkBox) => {
    const topLeft = sceneCoordsToViewportCoords({ sceneX: box.x, sceneY: box.y }, view);
    const zoom = view.zoom.value;
    return {
      left: topLeft.x - view.offsetLeft,
      top: topLeft.y - view.offsetTop,
      width: box.width * zoom,
      height: box.height * zoom,
    };
  };

  const placed = regions
    .filter((region) => region.key === hoveredId || region.key === openId)
    .map((region) => ({ ...region, ...place(region.box) }));

  if (placed.length === 0) return null;

  return (
    <>
      <div className="region-overlay" aria-hidden="true">
        {placed.map((region) => (
          <div
            key={region.key}
            className={`region-box region-box--${region.variant}`}
            {...region.data}
            style={{ left: region.left, top: region.top, width: region.width, height: region.height }}
          />
        ))}
      </div>

      <div className="region-eye-layer">
        {(showEye ? placed : []).map((region) => (
          <TutorEye
            key={region.key}
            tabs={region.tabs}
            resetKey={region.resetKey}
            variant="element"
            left={region.left + region.width}
            top={region.top}
            open={openId === region.key}
            onOpenChange={(open) => setOpenId(open ? region.key : null)}
            seen={seenStateOf(region.key) ?? undefined}
          />
        ))}
      </div>
    </>
  );
}
