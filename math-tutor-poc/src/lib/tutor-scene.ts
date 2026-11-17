/**
 * Die fachliche Zwischenrepraesentation der Arbeitsflaeche — Auftrag 12, §4.A/B.
 *
 * Zwei Dinge entstehen hier, und beide aus derselben Quelle:
 *
 *   sceneFingerprint()     entscheidet, OB der Canvas tutor-relevant anders ist
 *   renderCanvasMarkdown() sagt, WAS der Tutor beim naechsten Refresh bekommt
 *
 * Sie muessen aus derselben Quelle kommen. Waeren es zwei Rechnungen, koennte der
 * Canvas als „unveraendert" gelten, obwohl die Zusammenfassung anders ausfiele —
 * und der Tutor bliebe auf einem Stand sitzen, den es nicht mehr gibt.
 *
 * **Bewusst ohne jeden Import.** Kein React, kein Excalidraw, kein DOM. Die
 * Uebersetzung von Excalidraw-Elementen in `TutorSceneItem` macht der Adapter
 * `useTutorCanvasContext.ts`; er ist die einzige Stelle, die `tutorVisibility.ts`
 * und `ink-regions.ts` kennt. Dadurch ist dieses Modul im Node-Testlauf pruefbar —
 * genau das, was der Auftrag unter „fokussierte Tests" verlangt.
 *
 * **Dies ist kein endgueltiges Scene-Summary-Schema** (Auftrag 12, §4.B und §7).
 * Es ist die kleinste Form, die eine spaetere Lesung um echte Transkriptionen
 * ergaenzen kann: ein Handschrift-Eintrag bekaeme dann einen `text`/`latex`-Inhalt
 * statt einer Zustandszeile, Reihenfolge und Format bleiben.
 */
import { hash32 } from "./hash32";

/** [minX, minY, maxX, maxY] in Szenenkoordinaten. */
export type SceneBounds = readonly [number, number, number, number];

/**
 * Der Verarbeitungszustand einer Handschrift-Region.
 *
 * `unread` ist seit Auftrag 19 der Normalfall und der einzige Zustand des
 * Standardbaus: es gibt keinen Lesedienst. Die uebrigen vier sind exakt die
 * Zustaende des pausierten OCR-Vertrags — hier bewusst als eigener Typ, damit
 * dieses Modul ihn nicht importieren muss und pausiert bleiben kann, was pausiert ist.
 */
export type InkReadState = "unread" | "pending" | "detected" | "stale" | "failed";

export type TutorSceneItem =
  | {
      kind: "text";
      id: string;
      bounds: SceneBounds;
      /** Der Elementinhalt, unveraendert. */
      text: string;
    }
  | {
      kind: "formula";
      id: string;
      bounds: SceneBounds;
      /** Kanonisches LaTeX aus `customData.latex` — nie ein Bild, nie OCR. */
      latex: string;
      /** Genau die Zeile, die uebertragen wird: `toAgentView(...).inline`. */
      inline: string;
    }
  | {
      kind: "ink";
      id: string;
      bounds: SceneBounds;
      strokes: number;
      state: InkReadState;
      /**
       * Inhaltlicher Fingerabdruck der Striche (Geometrie und Stil, ohne
       * absolute Lage) — kommt aus `regionFingerprint()` der M2a-Schicht.
       * Ohne ihn faende ein Neuzeichnen innerhalb derselben Huellbox nicht statt.
       */
      contentFingerprint: string;
      /** Nur zur Herkunftsangabe: Kategorie und Engine des Dienstes. */
      detail?: string;
    };

export type TutorScene = {
  items: readonly TutorSceneItem[];
};

/**
 * Wie weit zwei Elemente senkrecht auseinanderliegen duerfen und trotzdem als
 * dieselbe Zeile gelten, in Szeneneinheiten.
 *
 * Gebraucht wird das fuer die Lesereihenfolge: eine Formel rechts neben einem
 * Text gehoert hinter diesen Text, nicht darunter. Ein fester Raster-Schnitt
 * (`Math.round(y / 24)`) waere einfacher, haette aber eine unangenehme
 * Eigenschaft: zwei Elemente, die 1 Einheit auseinanderliegen, koennen genau auf
 * einer Rasterkante in verschiedene Zeilen fallen. Deshalb wird gruppiert, nicht
 * gerastert — das Ergebnis haengt nur an den Abstaenden, nicht an der Lage zum
 * Nullpunkt.
 */
const ROW_TOLERANCE = 28;

/**
 * Deterministische Lesereihenfolge: oben nach unten, innerhalb einer Zeile links
 * nach rechts, bei Gleichstand nach `id`.
 *
 * Der Gleichstandsschluessel ist Pflicht, kein Detail. Excalidraw liefert seine
 * Elemente in Zeichenreihenfolge; ohne dritten Schluessel haetten zwei exakt
 * uebereinanderliegende Elemente je nach Entstehungsweg eine andere Reihenfolge —
 * und damit einen anderen Fingerabdruck fuer denselben Inhalt.
 */
function readingOrder(items: readonly TutorSceneItem[]): TutorSceneItem[] {
  return [...items].sort((left, right) => {
    const dy = left.bounds[1] - right.bounds[1];
    if (Math.abs(dy) > ROW_TOLERANCE) return dy;
    const dx = left.bounds[0] - right.bounds[0];
    if (dx !== 0) return dx;
    return left.id < right.id ? -1 : left.id > right.id ? 1 : 0;
  });
}

/**
 * Teilt die bereits sortierten Elemente in Zeilen.
 *
 * Eine Zeile beginnt neu, sobald ein Element mehr als `ROW_TOLERANCE` unter der
 * Oberkante der laufenden Zeile ansetzt. Die Oberkante bleibt dabei die der
 * ersten Zeilenelemente — sonst wandert die Zeile mit jedem etwas tieferen
 * Element weiter nach unten und schluckt am Ende die halbe Seite.
 */
function groupRows(sorted: readonly TutorSceneItem[]): TutorSceneItem[][] {
  const rows: TutorSceneItem[][] = [];
  let rowTop = Number.NaN;

  for (const item of sorted) {
    if (rows.length === 0 || item.bounds[1] - rowTop > ROW_TOLERANCE) {
      rows.push([item]);
      rowTop = item.bounds[1];
      continue;
    }
    rows[rows.length - 1].push(item);
  }
  return rows;
}

/** Ordnet die Szene und gruppiert sie in Zeilen — die eine Quelle fuer beides. */
export function layoutScene(scene: TutorScene): TutorSceneItem[][] {
  return groupRows(readingOrder(scene.items));
}

/**
 * Lage auf eine Nachkommastelle festgezurrt.
 *
 * Der Fingerabdruck soll auf Verschieben reagieren (Auftrag §4.A) und nicht auf
 * Gleitkommarauschen. `-0` und `0` muessen dabei dieselbe Zeichenkette ergeben,
 * sonst wackelt der Abdruck ohne jede Aenderung.
 */
function quantize(value: number): string {
  const fixed = value.toFixed(1);
  return fixed === "-0.0" ? "0.0" : fixed;
}

/**
 * Der Fingerabdruck eines EINZELNEN Elements.
 *
 * Dieselbe Zeile, aus der sich der Szenen-Abdruck zusammensetzt — deshalb hier
 * exportiert statt nachgebaut: die Canvas-Markierung soll genau dann „noch nicht
 * beim Tutor" sagen, wenn dieses Element auch den Szenen-Abdruck bewegt hat.
 */
export function itemFingerprint(item: TutorSceneItem): string {
  return fingerprintLine(item);
}

function fingerprintLine(item: TutorSceneItem): string {
  const box = item.bounds.map(quantize).join(",");
  switch (item.kind) {
    case "text":
      return `text|${box}|${item.text}`;
    case "formula":
      return `math|${box}|${item.latex}`;
    case "ink":
      return `ink|${box}|${item.strokes}|${item.state}|${item.contentFingerprint}`;
  }
}

/**
 * Der fachliche Fingerabdruck der Arbeitsflaeche.
 *
 * Drin ist genau das, was die Zusammenfassung veraendern kann: Sorte, Inhalt,
 * Lage und — bei Handschrift — Strichgeometrie und Erkennungszustand.
 *
 * Draussen ist alles, was nur die Ansicht betrifft: Zoom, Scroll, Auswahl,
 * Hover, Werkzeugwechsel, Panelbreite. Diese Werte stehen im AppState und nicht
 * an den Elementen; sie koennen hier gar nicht erst ankommen. Ebenso draussen
 * sind Excalidraws `version`/`versionNonce`/`updated` — sie steigen auch bei
 * fachlich folgenlosen Operationen und waeren der klassische Fehlalarm.
 *
 * **Die Element-`id` steht bewusst NICHT drin.** Sonst haette dieselbe Formel,
 * einmal geloescht und identisch neu gesetzt, einen anderen Abdruck — fachlich
 * ist das aber derselbe Stand. Fuer die Reihenfolge wird die `id` weiterhin als
 * Gleichstandsschluessel gebraucht; in den Abdruck gehoert sie nicht.
 *
 * Der Kontrast zur Regionsbildung ist Absicht: `regionFingerprint()` laesst die absolute
 * Lage bewusst weg, damit reines Verschieben dieselbe Region bleibt. Hier
 * zaehlt sie, weil die Lage die Lesereihenfolge bestimmt — und eine andere
 * Reihenfolge ist ein anderer Arbeitsstand.
 */
export function sceneFingerprint(scene: TutorScene): string {
  const lines = readingOrder(scene.items).map(fingerprintLine);
  return hash32(`scene1|${lines.length}|${lines.join("\n")}`);
}

// --- Markdown ------------------------------------------------------------------

/**
 * Was zu einer Handschrift-Region gesagt wird.
 *
 * Fuenf Zustaende, fuenf ehrliche Saetze — und in keinem steht, was dort
 * geschrieben sein koennte. Ein geratener Inhalt stuende hier wie eine Tatsache
 * und waere schlimmer als die Luecke (Auftrag 12, §4.B).
 *
 * `unread` ist seit Auftrag 19 der einzige Zustand des Standardbaus, und sein
 * Satz sagt das auch: **`not read`**, nicht `not yet read`. Der Unterschied ist
 * keine Wortklauberei — der zweite waere ein Versprechen auf einen Dienst, den es
 * hier nicht gibt, und der Tutor wartete auf eine Lesung, die nie kommt. Die vier
 * uebrigen Zustaende erreicht nur der pausierte OCR-Pfad.
 *
 * Englisch seit Auftrag 36 (Entscheidung S-3): siehe `renderCanvasMarkdown()`.
 */
const INK_TEXT: Record<InkReadState, string> = {
  unread: "not read — the content is unknown",
  pending: "being read right now — content still unknown",
  detected: "detected as a region but not yet transcribed — content unknown",
  stale: "source changed, reading out of date — content unknown",
  failed: "reading failed — content unknown",
};

/**
 * Mehrzeiliger Text in einem Listenpunkt.
 *
 * Die Folgezeilen werden um drei Leerzeichen eingerueckt — das ist die
 * Markdown-Fortsetzung eines Listenpunkts. Die Zeichen des Textes selbst bleiben
 * unangetastet; verlustfrei heisst hier: es faellt nichts weg und es wird nichts
 * ersetzt (Auftrag §4.B).
 */
function indentContinuation(text: string): string {
  return text.split("\n").join("\n   ");
}

function describeItem(item: TutorSceneItem, row: number): string {
  const prefix = `[Row ${row}]`;
  switch (item.kind) {
    case "text":
      return `${prefix} Text: ${indentContinuation(item.text)}`;
    case "formula":
      return `${prefix} Formula: ${item.inline}`;
    case "ink": {
      const strokes = item.strokes === 1 ? "1 stroke" : `${item.strokes} strokes`;
      const detail = item.detail ? ` (${item.detail})` : "";
      return `${prefix} Handwriting (${strokes}): ${INK_TEXT[item.state]}${detail}`;
    }
  }
}

/**
 * Die vollstaendige, aktuelle Zusammenfassung — nie ein Delta (Auftrag §4.B).
 *
 * Vollstaendig heisst: was hier fehlt, steht nicht auf dem Blatt. Deshalb kann
 * ein geloeschtes Element nicht fortleben — es ist schlicht nicht mehr in der
 * Elementliste, aus der diese Funktion arbeitet.
 *
 * **Die Sprache ist fest Englisch und folgt nicht der UI-Sprachwahl.** Die
 * Begruendung ist unveraendert: das hier ist der Text fuer den Tutor, und dessen
 * Sprache ist eine Produktentscheidung (Systemprompt, Lino), keine
 * Oberflaecheneinstellung. Nur ist diese Entscheidung inzwischen gefallen —
 * Entscheidung S-3 vom 2026-09-06, umgesetzt mit Auftrag 36: Produktsprache ist
 * Englisch, und dieser Text steht neben einem englischen Systemprompt. Deutsch
 * waere hier ein Fremdkoerper in der Eingabe eines englischsprachigen Modells.
 *
 * Waehlt die Oberflaeche Deutsch, aendert das an diesem Text nichts. Er ist
 * Modelleingabe, keine Anzeige.
 *
 * **Die Struktur ist der Vertrag, nicht die Wortwahl** (Auftrag 36 §7): gleiche
 * Zeilen, gleiche Reihenfolge, gleiche Einrueckung der Fortsetzungszeilen.
 * Auftrag 36 hat ausschliesslich die Woerter getauscht.
 */
export function renderCanvasMarkdown(scene: TutorScene): string {
  const rows = layoutScene(scene);

  if (rows.length === 0) {
    return ["# Workspace", "", "The workspace is empty."].join("\n");
  }

  const lines: string[] = ["# Workspace", ""];
  let index = 0;
  rows.forEach((row, rowIndex) => {
    for (const item of row) {
      index += 1;
      lines.push(`${index}. ${describeItem(item, rowIndex + 1)}`);
    }
  });

  /*
   * Die Schlusszeile ist kein Schmuck, sondern die Grundlage fuer Regel 3 des
   * Systemprompts: der Tutor soll offen sagen, dass er etwas nicht lesen kann,
   * statt eine Aufgabe zu erfinden. Ohne Lesedienst ist KEINE Handschrift
   * gelesen — deshalb zaehlt sie alle.
   */
  const inkRegions = scene.items.filter((item) => item.kind === "ink").length;
  if (inkRegions > 0) {
    lines.push("");
    lines.push(
      inkRegions === 1
        ? "_One handwriting region has not been read; its content is unknown._"
        : `_${inkRegions} handwriting regions have not been read; their content is unknown._`,
    );
  }

  return lines.join("\n");
}
