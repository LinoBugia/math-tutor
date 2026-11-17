/**
 * Die Produktsprache ist Englisch — Auftrag 36, Entscheidung S-3 vom 2026-09-06.
 *
 * ## Warum dieser Test die eigentliche Lieferung ist
 *
 * Ein Auftrag, der einmal alle deutschen Texte einsammelt, ist in drei Monaten
 * wieder offen: Der naechste Agent schreibt eine Fehlermeldung auf Deutsch, weil
 * im ganzen Baum Deutsch steht — Kommentare, Docstrings, Bezeichner,
 * Testnamen —, und niemand sieht es. Diese Datei ist der Grund, aus dem das
 * auffaellt.
 *
 * ## Die Grenze, die dieser Test zieht
 *
 * ```text
 * Entwicklungssprache = DEUTSCH   Kommentare, Docstrings, Bezeichner, Testnamen
 * Produktsprache      = ENGLISCH  jedes Stringliteral im Quellbaum `src/`
 * ```
 *
 * Sie laeuft **genau zwischen Kommentar und Stringliteral**, und das ist keine
 * Bequemlichkeit, sondern die einzige Grenze, die sich nicht wegdiskutieren
 * laesst: Ein Kommentar erreicht zur Laufzeit niemanden. Ein Stringliteral kann
 * jederzeit auf einem Bildschirm, in einer Logzeile, in einem Screenshot oder —
 * der teuerste Fall — in einem Prompt landen. Deshalb gibt es hier **keine**
 * Kategorie „nur fuer Entwickler": kein Ausnahmefach fuer `console.warn`, keins
 * fuer `throw new Error`. Ein solches Fach waere binnen eines Auftrags die
 * Stelle, an der wieder Deutsch einzieht.
 *
 * Damit die Grenze auch wirklich dort liegt, liest dieser Test die Quellen
 * **mit dem TypeScript-Parser** statt mit einem Regex. Ein Regex ueber `"…"`
 * findet zuverlaessig auch den Inhalt von Kommentaren und von Regex-Literalen
 * (`/["']…/` steht so in `solution-free.test.ts`); der Parser kennt den
 * Unterschied von Haus aus. `typescript` liegt seit jeher als devDependency im
 * Baum — es kommt kein Paket dazu.
 *
 * ## Wie „Deutsch" erkannt wird, und was daran nicht erkannt wird
 *
 * Zwei Merkmale, in ODER-Verknuepfung:
 *
 *   1. **Umlaut oder `ß`.** Billig und trennscharf, findet „Formel einfügen".
 *   2. **Ein deutsches Funktionswort** aus `FUNKTIONSWOERTER`, als ganzes Wort.
 *      Findet „Der Tutor ist bereit", wo Merkmal 1 nichts sieht.
 *
 * In der Wortliste stehen ausschliesslich Woerter, die **im Englischen nicht
 * vorkommen**. `hat`, `man`, `war`, `in`, `an`, `am`, `was`, `will`, `so`,
 * `links` sind deshalb bewusst **nicht** drin: sie waeren Fehlalarme auf
 * englischem Text, und ein Fehlalarm ist das, was den naechsten Agenten dazu
 * bringt, die Erkennung aufzuweichen statt den Text zu uebersetzen.
 *
 * Aus demselben Grund fehlt **`im`** — hier aber wegen der Fachsprache, nicht
 * wegen des Englischen: In einem Matheprodukt ist `im` Notation. `\Im` ist der
 * Imaginaerteil und `\operatorname{im}(f)` das Bild einer Abbildung; beides
 * stand bis Auftrag 49b in `katalog.generated.ts` (seither kommt der Katalog
 * vom Host und steht in keiner Datei dieses Baums) und beides ist kein
 * deutscher Text. Dieselbe
 * Falle stellt `hat` (`\hat{x}`), das ohnehin schon draussen ist. Kurze Token
 * kollidieren mit LaTeX — das ist der Preis eines Wortnetzes in genau dieser
 * Fachdomaene.
 *
 * **Die bekannte Luecke:** Ein deutscher Text ohne Umlaut und ohne
 * Funktionswort bleibt unsichtbar — „Senden", „Bruch", „Arbeitsblatt",
 * „Verbinden". Das ist der Preis dafuer, auf englischem Text still zu bleiben,
 * und er ist bewusst bezahlt. Ganze Saetze haben praktisch immer eines von
 * beidem; einzelne Substantive nicht. Wer einen kurzen deutschen Begriff
 * einbaut, kommt hier durch — die Erkennung ist ein Netz, kein Beweis.
 *
 * ## Drei Dinge, die dieser Test nicht darf (Auftrag 36 §6)
 *
 * * **Kommentare anfassen.** Siehe oben: der Parser sieht sie gar nicht.
 * * **Ueber einer leeren Menge gruen sein.** Diese Fehlerklasse ist im Projekt
 *   **sechsmal** aufgetreten. Dagegen stehen hier drei Sperren: eine
 *   Untergrenze fuer Dateien, eine fuer Literale — und, die schaerfste, ein
 *   **eingebauter Positivbefund**: der `GERMAN`-Block in `i18n.ts` MUSS als
 *   deutsch erkannt werden. Faende der Sammler nichts mehr, waere auch er leer,
 *   und der Test faellt, statt zu bestehen.
 * * **Ohne rote Gegenprobe geliefert werden.** Sie steht in
 *   `ABSCHLUSSBERICHT-36-produktsprache-englisch.md` §6, mit beiden Ausgaben.
 *
 * ## Wo Deutsch erlaubt bleibt
 *
 * Deutsch ist **zweite Produktsprache**, nicht verboten. Es hat genau zwei
 * ausgewiesene Wohnungen, und beide sind daran erkennbar, dass die Sprache
 * **danebensteht**:
 *
 *   1. der `GERMAN`-Block in `src/lib/i18n.ts`;
 *   2. jeder Wert unter dem Schluessel `"de"` — die Sprachabbildungen der
 *      Symbolstammdaten aus den Auftraegen 34 und 35.
 *
 * Ein deutscher Text ausserhalb davon ist ein Text, der **nicht sagt, dass er
 * deutsch ist** — und genau das ist der Fund.
 */
import ts from "typescript";
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";

import { DEFAULT_LANGUAGE, LANGUAGES, STRINGS, type StringKey } from "../src/lib/i18n.ts";
import { renderCanvasMarkdown, type TutorScene } from "../src/lib/tutor-scene.ts";
import { erklaerungFuer } from "../src/lib/symbols/erklaerung.ts";
import { resetCatalog } from "../src/lib/symbols/catalog.ts";
import { installDelivered } from "./catalog-support.ts";
import { loeseText } from "../src/lib/symbols/text.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const lies = (pfad: string) => readFileSync(join(root, pfad), "utf8");

// --- Die Erkennung ------------------------------------------------------------

const UMLAUTE = /[äöüÄÖÜß]/;

/**
 * Deutsche Funktionswoerter, die es im Englischen nicht gibt.
 *
 * Bewusst Funktionswoerter und keine Fachbegriffe: sie stehen in fast jedem
 * deutschen Satz und in keinem englischen. Ein Fachwort waere haeufiger falsch
 * als richtig.
 */
const FUNKTIONSWOERTER: readonly string[] = [
  "der", "die", "das", "dem", "des", "den",
  "ein", "eine", "einen", "einem", "einer", "eines",
  "kein", "keine", "keinen", "keinem", "keiner",
  "und", "oder", "nicht", "noch", "auch", "schon", "wieder", "aber", "wenn", "dann",
  "ist", "sind", "wird", "werden", "wurde", "wurden", "sein", "seine",
  "haben", "hatte", "kann", "koennen", "können", "muss", "müssen",
  "soll", "sollen", "darf", "dürfen", "duerfen",
  "mit", "ohne", "für", "fuer", "von", "vom", "zum", "zur", "beim",
  "auf", "aus", "bei", "nach", "über", "ueber", "unter", "vor", "zu", "als",
  "hier", "dort", "oben", "unten", "rechts", "jetzt", "bitte", "sehr", "nur", "mehr",
  "sich", "alle", "jede", "jeder", "jedes", "dieser", "diese", "dieses",
  "wie", "dass", "weil", "damit", "nichts", "etwas",
  "geht", "steht", "liegt", "gibt", "macht", "bleibt", "kommt", "zeigt",
  "ich", "du", "er", "sie", "wir", "ihr", "ihre", "es",
];

const WORTMUSTER = new RegExp(`(?<!\\p{L})(?:${FUNKTIONSWOERTER.join("|")})(?!\\p{L})`, "iu");

/**
 * Ein Bezeichner ist kein Text — `algebra-und-gleichungen`, `soll-gleich`.
 *
 * Die Symbolstammdaten aus Auftrag 33 tragen deutschstaemmige Kennungen, und
 * **Auftrag 36 §1 verbietet ausdruecklich, sie umzubenennen**: sie sind der
 * Schluessel, unter dem Host und Client dasselbe Symbol meinen. Ohne diese
 * Ausnahme verlangte der Test genau die Umbenennung, die der Auftrag untersagt.
 *
 * Die Form ist eng gefasst: **durchgehend klein, ASCII, mit Bindestrich
 * getrennt.** Ein angezeigter Text sieht nie so aus. Vor allem enthaelt sie
 * `[a-z0-9-]` und damit **keinen Umlaut** — der Umlautzweig der Erkennung bleibt
 * also unberuehrt, und „Zurücksetzen" oder „verfügbar" kommen hier nicht durch.
 */
const BEZEICHNERFORM = /^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/;

/** Der Befund zu einem Text: die Begruendung, oder `null` fuer „nicht deutsch". */
function deutschBefund(text: string): string | null {
  const umlaut = UMLAUTE.exec(text);
  if (umlaut) return `Umlaut „${umlaut[0]}"`;
  if (BEZEICHNERFORM.test(text)) return null;
  const wort = WORTMUSTER.exec(text);
  if (wort) return `deutsches Wort „${wort[0]}"`;
  return null;
}

// --- Der Sammler --------------------------------------------------------------

/**
 * Der pausierte OCR-Pfad — die **einzige** ausgenommene Wegstrecke.
 *
 * Auftrag 19 hat ihn eingefroren („Nichts wurde geloescht … liegen unveraendert
 * hier", `src/features/ocr-paused/PAUSIERT.md`), und der Standardbau enthaelt
 * keine dieser Dateien: hinter `VITE_OCR_ENABLED` erreicht kein Lernender und
 * kein Tutor einen dieser Texte. Ihn zu uebersetzen hiesse, einen eingefrorenen
 * Baum aufzutauen, um an Text zu kommen, den niemand liest.
 *
 * Wird OCR je entpausiert, gehoert diese Zeile weg und der Ordner uebersetzt.
 */
const AUSGENOMMEN = "src/features/ocr-paused";

const QUELLVERZEICHNIS = "src";

/** Untergrenzen. Kein Ergebnis ueber der leeren Menge — siehe Kopfkommentar. */
const MINDESTENS_DATEIEN = 50;
const MINDESTENS_LITERALE = 2000;
const MINDESTENS_DEUTSCH_IM_GERMAN_BLOCK = 40;

function quelldateien(verzeichnis: string): string[] {
  const gefunden: string[] = [];
  for (const name of readdirSync(join(root, verzeichnis)).sort()) {
    const pfad = join(verzeichnis, name);
    if (pfad === AUSGENOMMEN) continue;
    if (statSync(join(root, pfad)).isDirectory()) {
      gefunden.push(...quelldateien(pfad));
    } else if (/\.tsx?$/.test(name)) {
      gefunden.push(pfad);
    }
  }
  return gefunden;
}

type Fundstelle = { pfad: string; zeile: number; text: string; lizenziert: boolean };

/**
 * Ist dieses Literal ein ausgewiesen deutscher Text?
 *
 * Zwei Wohnungen, beide daran erkennbar, dass die Sprache **danebensteht**:
 * der `GERMAN`-Block, und jeder Wert unter dem Schluessel `"de"`.
 */
function istLizenziert(knoten: ts.Node, germanBereich: readonly [number, number] | null): boolean {
  if (germanBereich && knoten.getStart() >= germanBereich[0] && knoten.getEnd() <= germanBereich[1]) {
    return true;
  }
  const eltern = knoten.parent;
  if (eltern && ts.isPropertyAssignment(eltern) && eltern.initializer === knoten) {
    const name = eltern.name;
    const schluessel = ts.isIdentifier(name) || ts.isStringLiteral(name) ? name.text : null;
    if (schluessel === "de") return true;
  }
  return false;
}

/** Die Textspanne der `GERMAN`-Deklaration, falls diese Datei sie traegt. */
function germanBereich(quelle: ts.SourceFile): readonly [number, number] | null {
  let bereich: readonly [number, number] | null = null;
  const gehe = (knoten: ts.Node): void => {
    if (
      ts.isVariableDeclaration(knoten) &&
      ts.isIdentifier(knoten.name) &&
      knoten.name.text === "GERMAN"
    ) {
      bereich = [knoten.getStart(), knoten.getEnd()];
      return;
    }
    ts.forEachChild(knoten, gehe);
  };
  gehe(quelle);
  return bereich;
}

/**
 * Alle Stringliterale einer Datei — und **nur** Stringliterale.
 *
 * `JsxText` gehoert ausdruecklich dazu: „Auf dem Blatt weiterrechnen" zwischen
 * zwei Tags ist kein Literalknoten, aber sehr wohl Text, den jemand liest.
 */
function literale(pfad: string): Fundstelle[] {
  const inhalt = lies(pfad);
  const quelle = ts.createSourceFile(
    pfad,
    inhalt,
    ts.ScriptTarget.Latest,
    /* setParentNodes */ true,
    pfad.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS,
  );
  const bereich = germanBereich(quelle);
  const gefunden: Fundstelle[] = [];

  const gehe = (knoten: ts.Node): void => {
    const istLiteral =
      ts.isStringLiteral(knoten) ||
      ts.isNoSubstitutionTemplateLiteral(knoten) ||
      ts.isTemplateHead(knoten) ||
      ts.isTemplateMiddle(knoten) ||
      ts.isTemplateTail(knoten) ||
      ts.isJsxText(knoten);
    if (istLiteral && knoten.text.trim() !== "") {
      gefunden.push({
        pfad,
        zeile: quelle.getLineAndCharacterOfPosition(knoten.getStart()).line + 1,
        text: knoten.text,
        lizenziert: istLizenziert(knoten, bereich),
      });
    }
    ts.forEachChild(knoten, gehe);
  };
  gehe(quelle);
  return gefunden;
}

const DATEIEN = quelldateien(QUELLVERZEICHNIS);
const ALLE_LITERALE = DATEIEN.flatMap(literale);

// --- 1. Das Messgeraet selbst -------------------------------------------------

/**
 * Proben, an denen die Erkennung nachweislich anschlaegt beziehungsweise
 * schweigt. Sie stehen vor allem anderen: ein Test, dessen Messgeraet nichts
 * misst, besteht ueber jedem Baum.
 */
const DEUTSCHE_PROBEN: readonly string[] = [
  "Formel einfügen",
  "Der Tutor ist bereit",
  "Die Verbindung wurde beendet, bevor sie stand.",
  "nicht gelesen — der Inhalt ist unbekannt",
  "Auf dem Blatt weiterrechnen",
  "Handschrift auf dem Blatt:",
  "Kein #root im Dokument.",
];

const ENGLISCHE_PROBEN: readonly string[] = [
  "Insert formula",
  "The tutor is ready",
  "The connection ended before it was established.",
  "not read — the content is unknown",
  "Keep working on the sheet",
  "# Workspace",
  "The workspace is empty.",
  "Handwriting (5 strokes)",
  "Solve the linear equation $2x + 6 = 14$ for $x$.",
  "content-type",
  "application/json",
  "image/png",
  "refresh_canvas_context",
  "\\mathrm{e}^{\\mathrm{i}\\pi}+1=0",
  // Fachnotation, kein deutscher Text: Imaginaerteil und Bild einer Abbildung.
  "\\Im",
  "\\operatorname{im}(f)",
  "\\hat{x}",
  // Bezeichner der Symbolstammdaten — deutschstaemmig, aber kein Text (§1).
  "algebra-und-gleichungen",
  "potenzen-und-wurzeln",
  "soll-gleich",
  "stufe-oberstufe",
];

test("die Erkennung findet Deutsch — mit und ohne Umlaut", () => {
  for (const probe of DEUTSCHE_PROBEN) {
    assert.ok(deutschBefund(probe) !== null, `nicht als deutsch erkannt: ${probe}`);
  }
  // Und beide Merkmale einzeln, damit nicht eines allein alles traegt.
  assert.ok(deutschBefund("Formel einfügen")?.startsWith("Umlaut"));
  assert.ok(deutschBefund("Der Tutor ist bereit")?.startsWith("deutsches Wort"));
});

test("die Bezeichnerausnahme schluckt keinen Satz und keinen Umlaut", () => {
  /*
   * Die einzige Ausnahme der Erkennung, und deshalb ihre schwaechste Stelle.
   * Sie darf genau eine Form durchlassen: durchgehend klein, ASCII, Bindestrich.
   * Alles, was ein Mensch lesen soll, faellt aus dieser Form heraus.
   */
  assert.equal(deutschBefund("algebra-und-gleichungen"), null);
  assert.ok(deutschBefund("der Wert ist zu gross") !== null, "ein Satz mit Leerzeichen");
  assert.ok(deutschBefund("Der-Wert-ist-zu-gross") !== null, "Grossbuchstaben");
  assert.ok(deutschBefund("zurücksetzen") !== null, "ein Umlaut kommt nie durch");
  assert.ok(deutschBefund("verfügbar") !== null, "auch nicht als einzelnes Wort");
});

test("die Erkennung schweigt auf Englisch — sonst weicht sie der naechste auf", () => {
  for (const probe of ENGLISCHE_PROBEN) {
    assert.equal(deutschBefund(probe), null, `Fehlalarm auf: ${probe} → ${deutschBefund(probe)}`);
  }
});

// --- 2. Der Sammler sieht ueberhaupt etwas ------------------------------------

test("der Sammler sieht Dateien und Literale — sonst prueft er nichts", () => {
  assert.ok(
    DATEIEN.length >= MINDESTENS_DATEIEN,
    `nur ${DATEIEN.length} Quelldateien (mindestens ${MINDESTENS_DATEIEN} erwartet)`,
  );
  assert.ok(
    ALLE_LITERALE.length >= MINDESTENS_LITERALE,
    `nur ${ALLE_LITERALE.length} Literale (mindestens ${MINDESTENS_LITERALE} erwartet)`,
  );
  assert.ok(DATEIEN.includes("src/lib/i18n.ts"), "i18n.ts fehlt im Sammelgut");
  assert.ok(DATEIEN.includes("src/lib/tutor-scene.ts"), "tutor-scene.ts fehlt im Sammelgut");
});

test("der eingebaute Positivbefund: der GERMAN-Block wird als deutsch erkannt", () => {
  /*
   * Die schaerfste der drei Sperren gegen „gruen ueber der leeren Menge".
   * Untergrenzen fangen einen kaputten Verzeichnisdurchlauf; diese Zusage faengt
   * zusaetzlich eine kaputte ERKENNUNG. Waere `deutschBefund()` versehentlich
   * immer `null`, bliebe der Fundtest darunter gruen — dieser hier nicht.
   */
  const imBlock = ALLE_LITERALE.filter(
    (fund) => fund.pfad === "src/lib/i18n.ts" && fund.lizenziert && deutschBefund(fund.text),
  );
  assert.ok(
    imBlock.length >= MINDESTENS_DEUTSCH_IM_GERMAN_BLOCK,
    `nur ${imBlock.length} deutsche Texte im GERMAN-Block ` +
      `(mindestens ${MINDESTENS_DEUTSCH_IM_GERMAN_BLOCK} erwartet) — Sammler oder Erkennung ist kaputt`,
  );
});

test("die Ausnahme fuer den pausierten OCR-Pfad ist eine echte, belegte Ausnahme", () => {
  /*
   * Eine Ausnahme auf einen Ordner, den es nicht mehr gibt, waere eine stille
   * Erweiterung der Perimetergrenze — genau das, was hier nie passieren soll.
   */
  const ordner = join(root, AUSGENOMMEN);
  assert.ok(existsSync(ordner), `${AUSGENOMMEN} gibt es nicht mehr — Ausnahme gehoert entfernt`);
  const drin = readdirSync(ordner).filter((name) => /\.tsx?$/.test(name));
  assert.ok(drin.length > 0, `${AUSGENOMMEN} ist leer — Ausnahme gehoert entfernt`);
  assert.equal(
    DATEIEN.filter((pfad) => pfad.startsWith(AUSGENOMMEN)).length,
    0,
    "der pausierte Pfad ist doch im Sammelgut",
  );
});

// --- 3. Der Fund --------------------------------------------------------------

test("kein deutsches Stringliteral ausserhalb der ausgewiesenen Sprachbloecke", () => {
  const funde = ALLE_LITERALE.filter((fund) => !fund.lizenziert)
    .map((fund) => ({ ...fund, befund: deutschBefund(fund.text) }))
    .filter((fund) => fund.befund !== null)
    .map(
      (fund) =>
        `${fund.pfad}:${fund.zeile} — ${fund.befund}: ` +
        JSON.stringify(fund.text.length > 120 ? `${fund.text.slice(0, 120)}…` : fund.text),
    );

  assert.deepEqual(
    funde,
    [],
    `Produktsprache ist Englisch (Entscheidung S-3, Auftrag 36). Deutscher Text gehoert in den ` +
      `GERMAN-Block von src/lib/i18n.ts oder unter einen "de"-Schluessel — nicht hierhin:\n` +
      funde.join("\n"),
  );
});

// --- 4. Die teuerste Stelle: der Text, den der Tutor liest --------------------

/**
 * Eine Szene mit allem, was `renderCanvasMarkdown` unterscheiden kann: getippter
 * Text, eine Formel, Handschrift in jedem der fuenf Lesezustaende.
 *
 * Der getippte Text ist absichtlich **deutsch**. Er ist Nutzereingabe und muss
 * unveraendert durchkommen — die Zusage darunter zieht ihn deshalb ab, bevor sie
 * urteilt. Sonst wuerde dieser Test verlangen, dass Lernende Englisch schreiben.
 */
const NUTZERTEXT = "Rechnung für die Prüfung: das ist meine Nebenrechnung";

function tutorSzene(): TutorScene {
  const zustaende = ["unread", "pending", "detected", "stale", "failed"] as const;
  return {
    items: [
      { kind: "text", id: "t1", bounds: [0, 0, 120, 24], text: NUTZERTEXT },
      { kind: "formula", id: "f1", bounds: [200, 0, 320, 24], latex: "2x+6=14", inline: "$2x+6=14$" },
      ...zustaende.map((state, index) => ({
        kind: "ink" as const,
        id: `r${index}`,
        bounds: [0, 100 + index * 60, 120, 140 + index * 60] as const,
        strokes: index === 0 ? 1 : index + 2,
        state,
        contentFingerprint: `fp${index}`,
      })),
    ],
  };
}

test("der Text fuer den Tutor traegt kein deutsches Wort — die Stelle, die niemand sieht", () => {
  /*
   * Hier waere ein Rueckfall nach Deutsch am teuersten: Dieser Text landet nicht
   * auf einem Bildschirm, sondern in einem Prompt, neben einem englischen
   * Systemprompt (`REDESIGN-2026-08-28-ORACLE-PIPELINE.md`). Ein deutscher Satz
   * darin faellt niemandem auf — ausser hier.
   */
  const markdown = renderCanvasMarkdown(tutorSzene());

  // Erst der Gegenstand: eine leere Ausgabe waere still gruen.
  assert.ok(markdown.includes("# Workspace"), markdown);
  assert.ok(markdown.includes("Handwriting"), markdown);
  assert.equal(markdown.split("\n").filter((zeile) => zeile.trim() !== "").length, 9);

  // Die Nutzereingabe abziehen — sie darf und soll deutsch bleiben.
  const ohneNutzertext = markdown.split(NUTZERTEXT).join(" ");
  assert.equal(
    deutschBefund(ohneNutzertext),
    null,
    `deutscher Text im Tutor-Markdown:\n${ohneNutzertext}`,
  );

  // Und die Gegenprobe zur Gegenprobe: mit dem Nutzertext schlaegt es an.
  assert.ok(deutschBefund(markdown) !== null, "der deutsche Nutzertext kommt gar nicht durch");
});

test("die Struktur des Tutor-Markdown ist unveraendert — sie ist der Vertrag, nicht die Wortwahl", () => {
  const zeilen = renderCanvasMarkdown(tutorSzene()).split("\n");

  // Kopf, Leerzeile, sieben nummerierte Punkte, Leerzeile, Schlusszeile.
  assert.equal(zeilen[0], "# Workspace");
  assert.equal(zeilen[1], "");
  for (let i = 0; i < 7; i++) {
    assert.ok(zeilen[2 + i].startsWith(`${i + 1}. [Row `), zeilen[2 + i]);
  }
  assert.equal(zeilen[9], "");
  assert.ok(zeilen[10].startsWith("_5 handwriting regions"), zeilen[10]);

  // Die Fortsetzungseinrueckung mehrzeiliger Texte: weiterhin drei Leerzeichen.
  const mehrzeilig = renderCanvasMarkdown({
    items: [{ kind: "text", id: "t", bounds: [0, 0, 10, 10], text: "erste\nzweite" }],
  });
  assert.equal(mehrzeilig.split("\n")[2], "1. [Row 1] Text: erste");
  assert.equal(mehrzeilig.split("\n")[3], "   zweite");

  // Und die leere Flaeche bleibt drei Zeilen.
  assert.deepEqual(renderCanvasMarkdown({ items: [] }).split("\n"), [
    "# Workspace",
    "",
    "The workspace is empty.",
  ]);
});

// --- 5. Die Oberflaeche startet englisch, bleibt aber zweisprachig ------------

test("die Vorgabesprache ist Englisch — eine frisch geladene Seite stellt niemand um", () => {
  assert.equal(DEFAULT_LANGUAGE, "en");
});

test("der Sprachwaehler bleibt, und Deutsch funktioniert vollstaendig", () => {
  /*
   * Kriterium 2. Deutsch wegzunehmen war nicht beauftragt: es ist zweite
   * Produktsprache, nur ohne Pflegepflicht. „Vollstaendig" heisst hier: jeder
   * Schluessel, den Englisch kennt, hat auch auf Deutsch einen nicht leeren Text.
   */
  assert.deepEqual(
    LANGUAGES.map((eintrag) => eintrag.code).sort(),
    ["de", "en"],
    "der Sprachwaehler traegt nicht mehr beide Sprachen",
  );

  const schluessel = Object.keys(STRINGS.en) as StringKey[];
  assert.ok(schluessel.length >= 100, `nur ${schluessel.length} Schluessel`);
  const luecken = schluessel.filter((key) => !STRINGS.de[key]?.trim());
  assert.deepEqual(luecken, [], `Deutsch fehlt bei: ${luecken.join(", ")}`);
});

test("html lang und Seitentitel sind englisch — alle drei Einstiege", () => {
  for (const datei of ["index.html", "chat-demo.html", "agent-demo.html"]) {
    const inhalt = lies(datei);
    assert.ok(inhalt.includes('<html lang="en">'), `${datei}: html lang ist nicht en`);
    const titel = /<title>([^<]*)<\/title>/.exec(inhalt);
    assert.ok(titel, `${datei}: kein Titel`);
    assert.equal(
      deutschBefund(titel[1]),
      null,
      `${datei}: der Seitentitel ist deutsch — ${titel[1]}`,
    );
  }
});

// --- 6. Die Sprachangabe des Rueckfalls kommt an (Auftrag 36, Kriterium 5) ----

test("der Rueckfall aus Auftrag 34 meldet weiterhin die GELIEFERTE Sprache", () => {
  /*
   * Auftrag 36 stellt die Produktsprache um und erzeugt damit einen
   * Zwischenzustand: englische Oberflaeche, moeglicherweise noch deutsche
   * Symboltexte. Tragbar ist das nur, solange es **benannt** wird — ein Client,
   * der Deutsch zeigt und Englisch behauptet, waere das stille Ersatzverhalten,
   * das Grundsatz K ausschliesst. Dieser Auftrag darf die Angabe unterwegs nicht
   * wegwerfen.
   */
  assert.deepEqual(loeseText({ de: "deutsch", en: "english" }, "de", "en"), {
    text: "deutsch",
    sprache: "de",
  });
  assert.deepEqual(loeseText({ en: "english" }, "de", "en"), {
    text: "english",
    sprache: "en",
  });

  // Und am echten Bestand, nicht nur am Aufloeser — since order 49b the
  // catalog the host delivers, installed as the catalog of the page.
  const katalog = installDelivered();
  try {
    const symbol = katalog.symbols[0];
    const geliefert = erklaerungFuer(symbol.id, "de");
    assert.ok(geliefert, `das Symbol ${symbol.id} hat keine Erklaerung mehr`);
    assert.equal(geliefert.sprache, "de");
    const zurueckgefallen = erklaerungFuer(symbol.id, "qq");
    assert.ok(zurueckgefallen, "kein Rueckfall fuer eine unbekannte Sprache");
    assert.equal(zurueckgefallen.sprache, katalog.fallbackLocale);
    assert.equal(katalog.fallbackLocale, "en", "die deklarierte Fallback-Sprache ist nicht die Produktsprache");
  } finally {
    resetCatalog();
  }
});

test("die Oberflaeche bekommt die gelieferte Sprache je Feld gereicht", () => {
  /*
   * `InlineMathEditor.tsx` braucht React und MathLive und laedt im Node-Testlauf
   * nicht. Geprueft wird deshalb die Naht am Quelltext — dieselbe Technik, mit
   * der `solution-free.test.ts` die Uebergabe an `startSession()` festhaelt.
   */
  /*
   * Since order 49b the key of the palette is built in `palette-keys.ts` — a
   * pure module, where the same seam stands under an English name: the
   * delivered language of a label travels with the key.
   */
  const quelle = lies("src/lib/symbols/palette-keys.ts");
  for (const naht of ["readonly labelLanguage: string | null;", "labelLanguage: label?.sprache ?? null,"]) {
    assert.ok(quelle.includes(naht), `die Sprachangabe erreicht die Palette nicht mehr: ${naht}`);
  }
  /*
   * Seit Auftrag 40 loest das i-Feld (`symbol-explanation.ts`) die Erklaerung
   * selbst aus dem Katalog auf — die gelieferte Sprache kommt dort an, wo sie
   * angezeigt wird, und laeuft nicht mehr durch das Palettenfeld.
   */
  const feld = lies("src/components/symbol-explanation.ts");
  for (const naht of [
    "erklaerungFuer(symbolId, language)",
    "abweichendeSprache(explanation?.sprache ?? null, language)",
  ]) {
    assert.ok(feld.includes(naht), `die Sprachangabe erreicht das i-Feld nicht mehr: ${naht}`);
  }
});

// --- 7. Der Perimeter ist benannt, nicht stillschweigend ---------------------

test("was ausserhalb des Perimeters liegt, liegt dort mit Grund", () => {
  /*
   * `tests/`, `scripts/`, `dev-server/` und `tutor-agent-server/` werden NICHT
   * gescannt, und das ist eine Entscheidung, keine Vergesslichkeit:
   *
   *   tests/               Testnamen sind Entwicklungssprache und deutsch.
   *   scripts/             Pruefskripte und ihre Spurenlisten; ihre Meldungen
   *                        gehen auf eine Konsole. (Bis Auftrag 49b erzeugte
   *                        dort `symbol-katalog.ts` die deutschen
   *                        Kopfkommentare der generierten Module als
   *                        Stringliterale; mit dem eingebauten Katalog ist
   *                        es entfallen.)
   *   dev-server/,
   *   tutor-agent-server/  lokale Entwicklungsdienste; ihre Ausgabe geht auf
   *                        eine Konsole, nicht an einen Lernenden.
   *
   * Was aus `dev-server/` in einen Prompt laeuft, ist trotzdem englisch —
   * Auftrag 36 hat die drei Zeilen der Fake-Aufgabe mitgezogen. Diese Zusage
   * haelt genau das fest, damit die Perimetergrenze nicht zur Ausrede wird.
   */
  const fake = lies("dev-server/oracle-fake-service.ts");
  for (const zeile of ['`Part ${index + 1} of "${name}" (fake, not read)', "not clearly readable on the sheet"]) {
    assert.ok(fake.includes(zeile), `die Fake-Aufgabe ist nicht mehr englisch: ${zeile}`);
  }
  assert.equal(DATEIEN.every((pfad) => pfad.startsWith(`${QUELLVERZEICHNIS}/`)), true);
  assert.equal(relative(root, join(root, QUELLVERZEICHNIS)), "src");
});
