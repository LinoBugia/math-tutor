import { useEffect, useMemo, useState } from "react";
import { convertLatexToMarkup } from "mathlive";
import { useT } from "../lib/LanguageProvider";
import type { TutorTab } from "../lib/tutorVisibility";
import type { TutorSeenState } from "../lib/useTutorCanvasContext";

type Props = {
  /** Inhalt der Reiter. */
  tabs: TutorTab[];
  /** Wechselt der Bezug, springt die Ansicht auf den ersten Reiter zurueck. */
  resetKey: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /**
   * `element` — frei positioniert an der Ecke eines Canvas-Elements.
   * `editor`  — an der rechten oberen Ecke des Eingabefelds, per CSS.
   */
  variant: "element" | "editor";
  /** Nur bei `element`: Bildschirmposition der rechten oberen Ecke. */
  left?: number;
  top?: number;
  /**
   * Hat der Tutor diesen Inhalt schon bekommen?
   *
   * Bestimmt, ob das Auge offen oder geschlossen gezeichnet wird, und ergaenzt
   * im Panel eine Zeile darueber. Fehlt der Wert — etwa am offenen Eingabefeld,
   * wo es noch kein Element gibt —, bleibt beides weg: dort gibt es nichts, was
   * der Tutor haette bekommen koennen.
   */
  seen?: TutorSeenState;
};

/**
 * Das Auge — zeigt, was der Tutor von dieser Stelle bekommt.
 *
 * Zwei Einsatzorte, ein Bauteil: am fertigen Canvas-Element und am offenen
 * Eingabefeld. Bei Formeln steht neben der Quelle auch die gerenderte Fassung,
 * damit man beides nebeneinander pruefen kann.
 */
export function TutorEye({ tabs, resetKey, open, onOpenChange, variant, left, top, seen }: Props) {
  const t = useT();
  const [activeTab, setActiveTab] = useState<TutorTab["id"]>(tabs[0]?.id ?? "text");

  useEffect(() => setActiveTab(tabs[0]?.id ?? "text"), [resetKey, tabs]);

  const tab = tabs.find((entry) => entry.id === activeTab) ?? tabs[0];
  const markup = useMemo(
    () => (tab?.latex ? convertLatexToMarkup(tab.latex) : null),
    [tab?.latex],
  );

  const body = tab?.textKey ? t(tab.textKey) : tab?.text;

  return (
    <div
      className={`tutor-eye tutor-eye--${variant}`}
      style={variant === "element" ? { left, top } : undefined}
    >
      <button
        type="button"
        className={[
          "tutor-eye__button",
          open ? "tutor-eye__button--open" : "",
          seen ? `tutor-eye__button--${seen}` : "",
        ]
          .filter(Boolean)
          .join(" ")}
        /*
         * Die Beschriftung sagt den Zustand mit, nicht nur „Tutor-Sicht": das
         * geschlossene Auge ist eine Form und die tragen Screenreader nicht.
         */
        title={seen ? `${t("eye.label")} — ${t(`eye.seen.${seen}.short`)}` : t("eye.label")}
        aria-label={seen ? `${t("eye.label")} — ${t(`eye.seen.${seen}.short`)}` : t("eye.label")}
        aria-expanded={open}
        // Im Eingabefeld darf der Klick dem <math-field> nicht den Fokus nehmen.
        onMouseDown={(event) => event.preventDefault()}
        onClick={() => onOpenChange(!open)}
      >
        {seen === "unseen" ? <EyeGlyphClosed /> : <EyeGlyph />}
      </button>

      {open && (
        <div className="tutor-eye__panel">
          <div className="tutor-eye__tabs" role="tablist">
            {tabs.map((entry) => (
              <button
                key={entry.id}
                type="button"
                role="tab"
                aria-selected={entry.id === tab?.id}
                className={`tutor-eye__tab${entry.id === tab?.id ? " tutor-eye__tab--active" : ""}`}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => setActiveTab(entry.id)}
              >
                {t(entry.id === "math" ? "eye.tab.math" : "eye.tab.text")}
              </button>
            ))}
          </div>

          {tab?.latex ? (
            <div
              className="tutor-eye__rendered"
              // Quelle ist ausschliesslich unser eigenes, kanonisiertes LaTeX.
              dangerouslySetInnerHTML={{ __html: markup ?? "" }}
            />
          ) : (
            <>
              <pre className="out tutor-eye__text">{body || t("eye.empty")}</pre>
              {/*
                Technische Zeile des Erkennungsdienstes: Kategorie, Engine, Version
                bzw. Fehlercode. Steht bewusst getrennt vom Inhaltsfeld — es ist
                Herkunft, kein Inhalt.
              */}
              {tab?.detail && <p className="tutor-eye__meta">{tab.detail}</p>}
            </>
          )}

          {/*
            Der Zustand steht UNTER dem Inhalt und ist bewusst von ihm getrennt:
            er sagt nichts darueber, WAS hier steht, sondern nur, ob der Tutor es
            schon bekommen hat. Bei „nicht gesehen" steht gleich dabei, was zu
            tun ist — die Frage „und wie kriegt er es jetzt?" soll gar nicht erst
            entstehen.
          */}
          {seen && (
            <p className={`tutor-eye__seen tutor-eye__seen--${seen}`}>
              {t(`eye.seen.${seen}`)}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

/**
 * Das geschlossene Auge: der Tutor hat diesen Stand noch nicht.
 *
 * Bewusst eine andere FORM und nicht nur eine andere Farbe — der Unterschied
 * bleibt damit bei Farbfehlsichtigkeit und auf einem blassen Bildschirm lesbar.
 * Der Lidbogen zeigt nach unten, die drei Wimpern machen ihn auch bei 15 px
 * eindeutig; ohne sie liest sich der Bogen allein wie ein Haken.
 */
export function EyeGlyphClosed() {
  return (
    <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" focusable="false">
      <g fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
        {/*
          Eine einzige quadratische Kurve statt einer S-Kurve: bei 15 px las sich
          die S-Kurve wie eine Welle, nicht wie ein geschlossenes Lid. Gemessen im
          Screenshot, nicht geschaetzt.
        */}
        <path d="M3 10.2Q12 17.6 21 10.2" />
        <path d="M5.4 14.6 3.7 17.2" />
        <path d="M12 15.9V18.7" />
        <path d="M18.6 14.6 20.3 17.2" />
      </g>
    </svg>
  );
}

/** Schlichtes Auge, passend zu Excalidraws Strichstaerke. */
export function EyeGlyph() {
  return (
    <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" focusable="false">
      <path
        d="M1.5 12S5 5.5 12 5.5 22.5 12 22.5 12 19 18.5 12 18.5 1.5 12 1.5 12Z"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="12" cy="12" r="3.1" fill="none" stroke="currentColor" strokeWidth="1.7" />
    </svg>
  );
}
