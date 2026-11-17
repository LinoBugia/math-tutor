/**
 * Erzeugt die Stichprobenliste aus Auftrag 33 Kriterium 9: 20 Eintraege quer
 * ueber die Klassen, damit Lino die Erklaerungen abnehmen kann, ohne 320
 * JSON-Objekte zu lesen. Dazu die vollstaendige Liste der Eintraege, bei denen
 * die Recherche fachlich unsicher ist — Auftrag 33 §7 verlangt kennzeichnen
 * statt raten.
 */
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HIER = dirname(fileURLToPath(import.meta.url));
const WURZEL = join(HIER, "..");
const klassenDatei = JSON.parse(readFileSync(join(WURZEL, "klassen.json"), "utf8"));
const symbolDatei = JSON.parse(readFileSync(join(WURZEL, "symbole.json"), "utf8"));
const klassen = klassenDatei.klassen;
const symbole = symbolDatei.symbole;
const nachId = new Map(symbole.map((s) => [s.id, s]));

/**
 * Die Stichprobe zeigt die DEKLARIERTE Fallback-Sprache.
 *
 * Sie ist die Sprache, die vollstaendig sein muss (Auftrag 34 §4.3) — also die
 * einzige, in der eine Stichprobe garantiert keine Luecken hat. Welche es ist,
 * steht im Kopf der Lieferung und nicht hier.
 */
const SPRACHE = symbolDatei.fallback_locale;
const text = (karte) => karte[SPRACHE] ?? "";
const labelVon = new Map(klassen.map((k) => [k.id, text(k.label)]));

/** Bewusst gewaehlt, nicht gelost: je eine andere Fachklasse, alle fuenf Stufen. */
const AUSWAHL = [
  "mal-punkt", "bruch", "prozent", "wurzel", "menge-rational", "pq-formel", "kosinus",
  "identisch", "zuordnungspfeil", "natuerlicher-logarithmus", "bestimmtes-integral",
  "summenzeichen", "mengendifferenz", "bedingte-wahrscheinlichkeit", "fuer-alle",
  "supremum", "determinante-matrix", "kongruenz-modulo", "vektorpfeil", "laplace-operator",
];

const fehlend = AUSWAHL.filter((id) => !nachId.has(id));
if (fehlend.length) { console.error("Unbekannte ids in der Auswahl: " + fehlend.join(", ")); process.exit(1); }

const zelle = (t) => t.replaceAll("|", "\\|");
const klassenText = (s) => s.class_ids.map((c) => labelVon.get(c)).join(", ");

const zeilen = [];
zeilen.push("# Stichprobe zur fachlichen Abnahme — Symbolerklaerungen");
zeilen.push("");
zeilen.push("**Auftrag 33, Kriterium 9.** 20 Eintraege quer ueber die Klassen und alle fuenf Stufen.");
zeilen.push("Zu pruefen ist die Spalte **Erklaerung** — sie erscheint im Client am i-Feld des Symbols");
zeilen.push("und richtet sich an einen Lernenden, der das Zeichen nicht kennt.");
zeilen.push("");
zeilen.push(`Stand: ${new Date().toISOString().slice(0, 10)} · Bestand: ${symbole.length} Symbole, ${klassen.length} Klassen · Sprache: ${SPRACHE}.`);
zeilen.push("");
zeilen.push("| # | Zeichen | LaTeX | Bezeichnung | Erklaerung | Klassen |");
zeilen.push("|---|---|---|---|---|---|");
AUSWAHL.forEach((id, i) => {
  const s = nachId.get(id);
  zeilen.push(`| ${i + 1} | ${s.unicode ? zelle(s.unicode) : "—"} | \`${zelle(s.latex)}\` | ${zelle(text(s.label))} | ${zelle(text(s.explanation))} | ${zelle(klassenText(s))} |`);
});

const unsicher = symbole.filter((s) => s.unsicher);
zeilen.push("");
zeilen.push("## Fachlich unsicher — diese brauchen Linos Blick");
zeilen.push("");
zeilen.push(`${unsicher.length} von ${symbole.length} Eintraegen sind gekennzeichnet. Die Erklaerung steht trotzdem`);
zeilen.push("vollstaendig da; gekennzeichnet ist, **woran** die Unsicherheit haengt — meist eine");
zeilen.push("Schreibweise, die je nach Buch etwas anderes bedeutet.");
zeilen.push("");
zeilen.push("| Zeichen | LaTeX | Bezeichnung | Erklaerung | Woran es haengt |");
zeilen.push("|---|---|---|---|---|");
for (const s of unsicher) {
  zeilen.push(`| ${s.unicode ? zelle(s.unicode) : "—"} | \`${zelle(s.latex)}\` | ${zelle(text(s.label))} | ${zelle(text(s.explanation))} | ${zelle(s.unsicher_grund)} |`);
}
zeilen.push("");

writeFileSync(join(WURZEL, "stichprobe-fuer-lino.md"), zeilen.join("\n"));
console.log(`stichprobe-fuer-lino.md geschrieben: ${AUSWAHL.length} Stichproben, ${unsicher.length} gekennzeichnete Eintraege`);
