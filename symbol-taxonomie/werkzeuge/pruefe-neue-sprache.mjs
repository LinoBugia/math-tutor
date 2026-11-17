/**
 * Gegenproben 34 §8.2 und §8.3 im Stammdatenbaum — **stehend**, nicht einmalig.
 *
 * §8.2  Eine neue Sprache laeuft durch, ohne dass eine Schemadatei oder eine
 *       Codezeile geaendert wird. Nur Datendateien kommen hinzu.
 * §8.3  Die Fallback-Sprache laesst sich umschalten, ohne Code anzufassen.
 *
 * ## Warum als Test und nicht als Vorfuehrung
 *
 * Eine Eigenschaft, die einmal vorgefuehrt wurde, ist beim naechsten Auftrag
 * wieder offen. Dieser Lauf gehoert deshalb zu `pruefe-alles.sh` und faellt um,
 * sobald jemand die Sprachfaehigkeit wieder zubaut.
 *
 * ## Die Pruefsprache `zz`
 *
 * `zz` ist in ISO 639-1 nicht vergeben und deshalb als Pruefkennung sicher. Sie
 * entsteht in einer **Kopie** der Lieferung im Systemtempordner, wird
 * durchgeschickt und weggeworfen — im Bestand steht sie nie. Sie ist
 * absichtlich **lueckenhaft**: mindestens ein Symbol ohne `zz`-Label und
 * mindestens eines ohne `zz`-Erklaerung. Vollstaendiges Pruefmaterial wuerde den
 * Rueckfall nie ausloesen und damit genau das nicht pruefen, worum es geht.
 *
 * ## Die Bedingung, an der sich alles entscheidet
 *
 * Der Lauf haelt **vorher und nachher** einen Hashabzug ueber alle Schema- und
 * Codedateien des Baums und weist nach, dass keine von ihnen sich geaendert
 * hat. Und er zaehlt in der Kopie auf, welche Dateien neu sind und welche sich
 * geaendert haben. Ohne diesen Nachweis waere „eine neue Sprache ist eine
 * Datenlieferung" eine Behauptung, egal wie gruen alles andere ist.
 */
import { createHash } from "node:crypto";
import { cpSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { tmpdir } from "node:os";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";

import { baueKlassen } from "./baue-klassen.mjs";
import { baueSymbole } from "./baue-symbole.mjs";
import { pruefeVollstaendigkeit } from "./vollstaendigkeit.mjs";

const HIER = dirname(fileURLToPath(import.meta.url));
const WURZEL = join(HIER, "..");
const PRUEFSPRACHE = "zz";

/** Untergrenzen — eine Gegenprobe ueber einer leeren Menge besteht immer. */
const MINDESTENS = { klassen: 20, symbole: 150 };

const zeilen = [];
let fehler = 0;
const sage = (s) => { zeilen.push(s); console.log(s); };
const pruefung = (name, ok, text) => {
  if (!ok) fehler++;
  sage(`${ok ? "OK  " : "FEHL"}  ${name}: ${text}`);
};

// --- Der Abzug, der „keine Codezeile geaendert" pruefbar macht ----------------

/**
 * Schema- und Codedateien des Baums, mit Hash.
 *
 * Ausdruecklich **alles**, was kein Datenbestand ist: die beiden Schemata, jedes
 * Werkzeug und das Pruefskript. Was hier fehlte, koennte sich unbemerkt aendern.
 */
function codeabzug() {
  const abzug = new Map();
  const dateien = [
    ...readdirSync(join(WURZEL, "schema")).map((n) => join("schema", n)),
    ...readdirSync(HIER)
      .filter((n) => n.endsWith(".mjs") || n.endsWith(".py"))
      .map((n) => join("werkzeuge", n)),
    "pruefe-alles.sh",
  ].sort();
  for (const name of dateien) {
    abzug.set(name, createHash("sha256").update(readFileSync(join(WURZEL, name))).digest("hex"));
  }
  return abzug;
}

const vorher = codeabzug();
pruefung("Grundmenge des Abzugs", vorher.size >= 10,
  `${vorher.size} Schema- und Codedateien im Abzug (mindestens 10)`);

// --- Die Kopie ---------------------------------------------------------------

const kopie = mkdtempSync(join(tmpdir(), "symbol-taxonomie-zz-"));
try {
  for (const teil of ["klassen.json", "symbole.json", "schema"]) {
    cpSync(join(WURZEL, teil), join(kopie, teil), { recursive: true });
  }
  for (const teil of ["lieferung.json", "klassen.quelle.txt", "symbole.quelle.txt", "texte"]) {
    cpSync(join(HIER, teil), join(kopie, "werkzeuge", teil), { recursive: true });
  }

  /** Abzug der Kopie: relativer Pfad -> Hash. Fuer „was hat sich geaendert". */
  const abzugKopie = (wurzel) => {
    const abzug = new Map();
    const lauf = (ordner) => {
      for (const eintrag of readdirSync(ordner, { withFileTypes: true })) {
        const pfad = join(ordner, eintrag.name);
        if (eintrag.isDirectory()) lauf(pfad);
        else abzug.set(relative(wurzel, pfad), createHash("sha256").update(readFileSync(pfad)).digest("hex"));
      }
    };
    lauf(wurzel);
    return abzug;
  };
  const kopieVorher = abzugKopie(kopie);

  const symbole = JSON.parse(readFileSync(join(kopie, "symbole.json"), "utf8")).symbole;
  const klassen = JSON.parse(readFileSync(join(kopie, "klassen.json"), "utf8")).klassen;
  pruefung("Grundmenge der Kopie",
    symbole.length >= MINDESTENS.symbole && klassen.length >= MINDESTENS.klassen,
    `${klassen.length} Klassen und ${symbole.length} Symbole in der Kopie`);

  // Die Luecken: das erste Symbol ohne zz-Label, das zweite ohne zz-Erklaerung,
  // die erste Klasse ohne zz-Beschreibung. Aus den Daten gewaehlt, nicht fest
  // verdrahtet — eine Kennung im Code waere beim naechsten Umbau still falsch.
  const ohneLabel = symbole[0].id;
  const ohneErklaerung = symbole[1].id;
  const klasseOhneBeschreibung = klassen[0].id;

  /** Schreibt die zz-Textdateien. `luecken` steuert, was fehlt. */
  function schreibeZz({ luecken }) {
    const symbolzeilen = symbole.map((s) => {
      const label = luecken && s.id === ohneLabel ? "" : `zz-Label ${s.id}`;
      const erklaerung =
        luecken && s.id === ohneErklaerung
          ? ""
          : `zz-Erklaerung zu ${s.id} mit ausreichender Laenge fuer das Schema.`;
      return `${s.id}|${label}|${erklaerung}`;
    });
    const klassenzeilen = klassen.map((k) => {
      const beschreibung =
        luecken && k.id === klasseOhneBeschreibung
          ? ""
          : `zz-Beschreibung zu ${k.id}, lang genug.`;
      return `${k.id}|zz-Label ${k.id.slice(0, 26)}|${beschreibung}`;
    });
    writeFileSync(
      join(kopie, "werkzeuge", "texte", `symbole.${PRUEFSPRACHE}.txt`),
      `# Pruefsprache ${PRUEFSPRACHE} — Testmaterial, kein Bestand.\n` + symbolzeilen.join("\n") + "\n",
    );
    writeFileSync(
      join(kopie, "werkzeuge", "texte", `klassen.${PRUEFSPRACHE}.txt`),
      `# Pruefsprache ${PRUEFSPRACHE} — Testmaterial, kein Bestand.\n` + klassenzeilen.join("\n") + "\n",
    );
  }

  const schemapruefung = () =>
    spawnSync("python3", [join(HIER, "pruefe-schema.py"), kopie], { encoding: "utf8" });

  // --- §8.2: die neue Sprache laeuft durch -----------------------------------

  schreibeZz({ luecken: true });
  const bauKlassen = baueKlassen(kopie);
  const bauSymbole = baueSymbole(kopie);
  pruefung("§8.2 der Bauschritt nimmt die zusaetzliche Sprachdatei an",
    bauSymbole.sprachen.includes(PRUEFSPRACHE) && bauKlassen.sprachen.includes(PRUEFSPRACHE),
    `Sprachen aus den Dateinamen: Symbole ${bauSymbole.sprachen.join(", ")}, `
      + `Klassen ${bauKlassen.sprachen.join(", ")}`);

  const schema = schemapruefung();
  pruefung("§8.2 die Kopie besteht beide Schemata", schema.status === 0,
    schema.status === 0
      ? schema.stdout.trim().split("\n").map((z) => z.trim()).join(" | ")
      : (schema.stdout + schema.stderr).trim());

  const mitZz = {
    klassen: JSON.parse(readFileSync(join(kopie, "klassen.json"), "utf8")),
    symbole: JSON.parse(readFileSync(join(kopie, "symbole.json"), "utf8")),
  };
  const zzSymbole = mitZz.symbole.symbole;
  const mitZzLabel = zzSymbole.filter((s) => s.label[PRUEFSPRACHE] !== undefined).length;
  const mitZzErklaerung = zzSymbole.filter((s) => s.explanation[PRUEFSPRACHE] !== undefined).length;
  pruefung("§8.2 die Sprachobjekte tragen zz, wo es einen Text gibt",
    mitZzLabel === zzSymbole.length - 1 && mitZzErklaerung === zzSymbole.length - 1,
    `${mitZzLabel} von ${zzSymbole.length} Labels und ${mitZzErklaerung} von `
      + `${zzSymbole.length} Erklaerungen tragen zz (je einer fehlt absichtlich)`);

  const luecke = zzSymbole.find((s) => s.id === ohneLabel);
  const luecke2 = zzSymbole.find((s) => s.id === ohneErklaerung);
  pruefung("§8.2 die Luecke ist eine Luecke und kein leerer Text",
    luecke.label[PRUEFSPRACHE] === undefined
      && luecke.label.de !== undefined
      && luecke2.explanation[PRUEFSPRACHE] === undefined
      && luecke2.explanation.de !== undefined,
    `${ohneLabel}.label hat nur ${Object.keys(luecke.label).join(", ")}; `
      + `${ohneErklaerung}.explanation hat nur ${Object.keys(luecke2.explanation).join(", ")}`);

  const vollLuecken = pruefeVollstaendigkeit(kopie);
  pruefung("§8.2 eine lueckenhafte Zweitsprache ist zulaessig",
    vollLuecken.befunde.length === 0,
    `fallback_locale "${vollLuecken.fallback_locale}" vollstaendig, Sprachen `
      + `${vollLuecken.sprachen.join(", ")}, keine Befunde`);

  // Der Nachweis fuer §8.2, an genau dieser Stelle: Bis hierher ist nichts
  // geschehen ausser „Sprache hinzufuegen und neu bauen". Die Gegenproben
  // darunter fassen absichtlich Datendateien an und wuerden das Bild truebe
  // machen, wenn die Aufstellung erst am Ende entstuende.
  const nachSprache = abzugKopie(kopie);
  const neu = [...nachSprache.keys()].filter((p) => !kopieVorher.has(p)).sort();
  const geaendert = [...nachSprache.keys()]
    .filter((p) => kopieVorher.has(p) && kopieVorher.get(p) !== nachSprache.get(p))
    .sort();
  pruefung("§8.2 neu angelegt: ausschliesslich die zwei Sprachdateien",
    JSON.stringify(neu) === JSON.stringify([
      join("werkzeuge", "texte", `klassen.${PRUEFSPRACHE}.txt`),
      join("werkzeuge", "texte", `symbole.${PRUEFSPRACHE}.txt`),
    ]),
    neu.join(", ") || "(keine)");
  pruefung("§8.2 geaendert: ausschliesslich die zwei Bauergebnisse",
    JSON.stringify(geaendert) === JSON.stringify(["klassen.json", "symbole.json"]),
    geaendert.join(", ") || "(keine)");

  // Gegenprobe zum Sprachmuster: Es laesst jede kuenftige Sprache zu und
  // trotzdem nicht alles. Ein Schluessel, den niemand je anfragt, waere ein
  // Text, der nie erscheint. Geprueft mit dem Python-Pruefer, also derselben
  // Stelle, die auch `pruefe-alles.sh` benutzt.
  const symbolPfad = join(kopie, "symbole.json");
  const heil = readFileSync(symbolPfad, "utf8");
  const kaputt = JSON.parse(heil);
  kaputt.symbole[0].label.DE = "Grossgeschrieben ist keine Sprachkennung";
  writeFileSync(symbolPfad, JSON.stringify(kaputt, null, 2) + "\n");
  const schemaRot = schemapruefung();
  pruefung("§8.2 Gegenprobe: eine unbrauchbare Sprachkennung faellt auf",
    schemaRot.status !== 0 && schemaRot.stdout.includes("[a-z]{2}"),
    schemaRot.status !== 0
      ? schemaRot.stdout
          .trim()
          .split("\n")
          .filter((z) => z.includes("FEHLER") || z.includes("-"))
          .slice(0, 2)
          .map((z) => z.trim())
          .join(" | ")
      : "KEIN BEFUND — das Schema nimmt jeden Schluessel an");
  writeFileSync(symbolPfad, heil);

  // Gegenprobe zur Vollstaendigkeitspruefung: eine Luecke in der DEKLARIERTEN
  // Sprache muss auffallen — mit Nennung des Eintrags. Sonst waere die Zusage
  // oben nur die Auskunft einer Pruefung, die nie etwas findet.
  //
  // Welche Sprache das ist, wird GELESEN und nicht gewusst (Auftrag 35 §3.1).
  // Bis zum 2026-09-06 stand hier fest `symbole.de.txt`. Als die Lieferung auf
  // `en` umschaltete, riss diese Gegenprobe die Luecke in einer Sprache, die
  // lueckenhaft sein DARF — und fand folgerichtig nichts. Eine Gegenprobe, die
  // ins Leere greift, meldet Gruen fuer eine Pruefung, die sie nie erreicht hat.
  const deklariert = vollLuecken.fallback_locale;
  const deklarierteDatei = join(kopie, "werkzeuge", "texte", `symbole.${deklariert}.txt`);
  const deOriginal = readFileSync(deklarierteDatei, "utf8");
  const deLueckig = deOriginal
    .split("\n")
    .map((z) => (z.startsWith(`${ohneLabel}|`) ? `${ohneLabel}||${z.split("|")[2] ?? ""}` : z))
    .join("\n");
  writeFileSync(deklarierteDatei, deLueckig);
  baueSymbole(kopie);
  const vollRot = pruefeVollstaendigkeit(kopie);
  pruefung("§8.2 Gegenprobe: eine Luecke in der deklarierten Sprache faellt auf",
    vollRot.befunde.length === 1 && vollRot.befunde[0].includes(ohneLabel),
    vollRot.befunde.join("; ") || "KEIN BEFUND — die Pruefung findet nichts");
  writeFileSync(deklarierteDatei, deOriginal);

  // --- §8.3: die Fallback-Sprache umschalten ---------------------------------
  //
  // zz vollstaendig, de lueckenhaft, fallback_locale auf zz. Eine Datenzeile.

  schreibeZz({ luecken: false });
  const deOhneLuecke = readFileSync(deklarierteDatei, "utf8");
  writeFileSync(
    deklarierteDatei,
    deOhneLuecke
      .split("\n")
      .map((z) => (z.startsWith(`${ohneLabel}|`) ? `${ohneLabel}||` : z))
      .join("\n"),
  );
  const kopfPfad = join(kopie, "werkzeuge", "lieferung.json");
  const kopf = JSON.parse(readFileSync(kopfPfad, "utf8"));
  writeFileSync(kopfPfad, JSON.stringify({ ...kopf, fallback_locale: PRUEFSPRACHE }, null, 2) + "\n");

  baueKlassen(kopie);
  baueSymbole(kopie);
  const schemaZz = schemapruefung();
  pruefung("§8.3 die Kette laeuft mit fallback_locale = zz", schemaZz.status === 0,
    schemaZz.status === 0
      ? schemaZz.stdout.trim().split("\n").map((z) => z.trim()).join(" | ")
      : (schemaZz.stdout + schemaZz.stderr).trim());

  const vollZz = pruefeVollstaendigkeit(kopie);
  pruefung(`§8.3 die Vollstaendigkeitspruefung verlangt jetzt ${PRUEFSPRACHE} statt ${deklariert}`,
    vollZz.befunde.length === 0 && vollZz.fallback_locale === PRUEFSPRACHE,
    `fallback_locale "${vollZz.fallback_locale}" vollstaendig, obwohl ${deklariert} bei `
      + `${ohneLabel}.label eine Luecke hat`);

  const nachUmschalten = JSON.parse(readFileSync(join(kopie, "symbole.json"), "utf8")).symbole;
  const geluecktesDe = nachUmschalten.find((s) => s.id === ohneLabel);
  pruefung("§8.3 die alte Fallback-Sprache darf jetzt lueckenhaft sein",
    geluecktesDe.label[deklariert] === undefined
      && geluecktesDe.label[PRUEFSPRACHE] !== undefined,
    `${ohneLabel}.label traegt nur ${Object.keys(geluecktesDe.label).join(", ")}`);

  // --- Der Nachweis fuer §8.3: die Umschaltung ist eine Datenzeile ------------

  const nachUmschaltung = abzugKopie(kopie);
  const geaendertGesamt = [...nachUmschaltung.keys()]
    .filter((p) => kopieVorher.has(p) && kopieVorher.get(p) !== nachUmschaltung.get(p))
    .sort();
  pruefung("§8.3 zusaetzlich angefasst: nur Datendateien",
    JSON.stringify(geaendertGesamt) === JSON.stringify([
      "klassen.json",
      "symbole.json",
      join("werkzeuge", "lieferung.json"),
      join("werkzeuge", "texte", `symbole.${deklariert}.txt`),
    ]),
    `${geaendertGesamt.join(", ")} — lieferung.json traegt die eine umgeschaltete `
      + `Zeile, symbole.${deklariert}.txt die absichtliche Luecke der Gegenprobe`);

  const nachher = codeabzug();
  const angefasst = [...vorher.keys()].filter((p) => vorher.get(p) !== nachher.get(p)).sort();
  pruefung("§8.2 keine Schemadatei und keine Codezeile geaendert",
    angefasst.length === 0 && vorher.size === nachher.size,
    angefasst.length === 0
      ? `${vorher.size} Schema- und Codedateien vor und nach dem Lauf Byte fuer Byte gleich`
      : angefasst.join(", "));
} finally {
  rmSync(kopie, { recursive: true, force: true });
}

sage("");
sage(fehler === 0
  ? "ERGEBNIS: eine neue Sprache ist eine Datenlieferung — belegt, nicht behauptet."
  : `ERGEBNIS: ${fehler} Pruefung(en) fehlgeschlagen.`);
process.exit(fehler === 0 ? 0 : 1);
