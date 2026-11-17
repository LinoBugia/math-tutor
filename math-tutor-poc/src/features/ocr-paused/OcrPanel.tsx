import type { ExcalidrawImperativeAPI } from "@excalidraw/excalidraw/types";
import { useT } from "../../lib/LanguageProvider";
import { getSimulation, setSimulation, type SimulationMode } from "./ocr-client";
import { OCR_TUNING } from "./ocr-ink";
import { describeRegionContent, type OcrOutcome, type OcrStats, type RegionPreview } from "./useOcr";

type ControlsProps = {
  running: boolean;
  outcome: OcrOutcome;
  onRun: () => void;
  inspectorOpen: boolean;
  onToggleInspector: () => void;
  /** Der Inspektor ist ein Entwicklungswerkzeug und faellt im Produktionsbuild weg. */
  showInspector: boolean;
};

/** Statuszeile — sagt genau, was der letzte Lauf getan hat, auch wenn das „nichts" war. */
function statusText(outcome: OcrOutcome, t: ReturnType<typeof useT>): string {
  switch (outcome.kind) {
    case "never":
      return t("ocr.status.never");
    case "idle":
      return t("ocr.status.idle");
    case "done":
      return t("ocr.status.done", { regions: outcome.regions, detections: outcome.detections });
    case "failed":
      return t("ocr.status.failed", { code: outcome.code });
  }
}

export function OcrControls({
  running,
  outcome,
  onRun,
  inspectorOpen,
  onToggleInspector,
  showInspector,
}: ControlsProps) {
  const t = useT();

  return (
    <div className="ocr-controls">
      <div className="ocr-controls__row">
        <button
          type="button"
          className="btn btn-primary ocr-controls__run"
          onClick={onRun}
          disabled={running}
        >
          {running ? t("ocr.running") : t("ocr.run")}
        </button>
        {showInspector && (
          <button
            type="button"
            className={`topright-btn${inspectorOpen ? " topright-btn--active" : ""}`}
            onClick={onToggleInspector}
          >
            {t("ocr.inspector.open")}
          </button>
        )}
      </div>
      <div
        className={`ocr-controls__status${outcome.kind === "failed" ? " ocr-controls__status--failed" : ""}`}
      >
        {statusText(outcome, t)}
      </div>
    </div>
  );
}

type InspectorProps = {
  api: ExcalidrawImperativeAPI;
  previews: readonly RegionPreview[];
  stats: OcrStats;
  onClose: () => void;
  /** Testoption: reduzierte Canvas-Werkzeugleiste (siehe App.tsx). */
  reducedToolbar: boolean;
  onToggleReducedToolbar: () => void;
};

/**
 * Dev-Vorschau — Projektauftrag 2, §6.B und Kriterium 12.
 *
 * Sie zeigt exakt das Bild, das die Prozessgrenze ueberquert hat, samt Pixelmass,
 * Skalierung, Szenenbereich und beteiligten Strichen. Damit ist mit blossem Auge
 * pruefbar, dass weder Oberflaeche noch getippter Text noch Formelbilder noch
 * fruehere Annotationen mitgehen — und die Zeile darunter prueft dasselbe noch
 * einmal rechnerisch gegen die Szene.
 */
export function OcrInspector({
  api,
  previews,
  stats,
  onClose,
  reducedToolbar,
  onToggleReducedToolbar,
}: InspectorProps) {
  const t = useT();
  const simulation = getSimulation();

  return (
    <div className="inspector-popover ocr-inspector">
      <div className="inspector-popover__head">
        <span>{t("ocr.inspector.title")}</span>
        <button type="button" className="btn btn-ghost" onClick={onClose}>
          {t("ocr.inspector.close")}
        </button>
      </div>

      <div className="ocr-inspector__counters">
        {t("ocr.inspector.counters", {
          runs: stats.runs,
          requests: stats.requests,
          regions: stats.regionsSent,
        })}
      </div>

      {/*
        Die Stellschrauben der Regionsbildung im Klartext. Sie werden sich mit
        echter Handschrift noch bewegen — dann soll beim Ausprobieren sichtbar
        sein, welcher Wert gerade gilt. Geaendert werden sie in `ocr-ink.ts`
        (OCR_TUNING); der Dev-Server laedt die Aenderung sofort nach.
      */}
      <pre className="out ocr-inspector__tuning">
        {`Cluster  relativeGap ${OCR_TUNING.relativeGap}  minGap ${OCR_TUNING.minGap}  maxGap ${OCR_TUNING.maxGap}
Raster   padding ${OCR_TUNING.regionPadding}  scale ${OCR_TUNING.rasterScale}x  timeout ${OCR_TUNING.requestTimeoutMs} ms`}
      </pre>

      <label className="ocr-inspector__simulate">
        {t("ocr.simulate")}
        <select
          defaultValue={simulation ?? ""}
          onChange={(event) => setSimulation((event.target.value || null) as SimulationMode)}
        >
          <option value="">{t("ocr.simulate.none")}</option>
          <option value="error">{t("ocr.simulate.error")}</option>
          <option value="timeout">{t("ocr.simulate.timeout")}</option>
        </select>
      </label>

      <label className="ocr-inspector__reduced-toolbar" title={t("ocr.reducedToolbar.hint")}>
        <input
          type="checkbox"
          checked={reducedToolbar}
          onChange={onToggleReducedToolbar}
          data-testid="reduced-toolbar-toggle"
        />
        {t("ocr.reducedToolbar")}
      </label>

      {previews.length === 0 ? (
        <p className="ocr-inspector__empty">{t("ocr.inspector.empty")}</p>
      ) : (
        <div className="ocr-inspector__list">
          {previews.map((preview) => {
            const content = describeRegionContent(api, preview.sourceStrokeIds);
            return (
              <div key={preview.regionId} className="ocr-inspector__item">
                <img className="ocr-inspector__image" src={preview.dataUrl} alt={preview.regionId} />
                <pre className="out ocr-inspector__meta">
                  {`${preview.regionId}
${preview.rasterWidth}x${preview.rasterHeight} px @ ${preview.scale}x · ${Math.round(preview.bytes / 1024)} kB
sceneBounds  x ${preview.sceneBounds.x.toFixed(1)}  y ${preview.sceneBounds.y.toFixed(1)}  ${preview.sceneBounds.width.toFixed(1)} x ${preview.sceneBounds.height.toFixed(1)}
${t("ocr.inspector.strokes", { count: preview.sourceStrokeIds.length })}`}
                </pre>
                <p
                  className={`ocr-inspector__check${content.other > 0 ? " ocr-inspector__check--bad" : ""}`}
                >
                  {content.other > 0
                    ? t("ocr.inspector.dirty", { count: content.other })
                    : t("ocr.inspector.clean")}
                </p>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
