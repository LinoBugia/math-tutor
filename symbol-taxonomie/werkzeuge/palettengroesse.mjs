/**
 * Wie gross wird die Palette wirklich? Auftrag 28 legt die Klassen in den Prompt,
 * Auftrag 32 zeigt sie an — beide brauchen die Zahl, nicht das Gefuehl.
 * Gerechnet werden Vereinigung (alle Symbole der genannten Klassen) und
 * Schnitt mit der Stufe (Fachklassen vereinigt, danach auf die Stufe gefiltert).
 */
import { readFileSync } from "node:fs";
const symbole = JSON.parse(readFileSync(new URL("../symbole.json", import.meta.url), "utf8")).symbole;
const hat = (s, c) => s.class_ids.includes(c);

const FAELLE = [
  ["Bruchrechnung Unterstufe", ["bruchrechnung", "grundrechenarten"], "stufe-unterstufe"],
  ["Quadratische Gleichung", ["algebra-und-gleichungen", "potenzen-und-wurzeln"], "stufe-mittelstufe"],
  ["Kurvendiskussion", ["differentialrechnung", "funktionen", "grenzwerte"], "stufe-oberstufe"],
  ["Integralaufgabe", ["integralrechnung", "funktionen"], "stufe-oberstufe"],
  ["Analytische Geometrie", ["vektorrechnung", "geometrie", "matrizen-und-determinanten"], "stufe-oberstufe"],
  ["Stochastik-Abitur", ["stochastik", "kombinatorik"], "stufe-oberstufe"],
  ["Lineare Algebra 1", ["matrizen-und-determinanten", "vektorrechnung", "zahlenmengen"], "stufe-grundstudium"],
  ["Analysis-1-Beweis", ["grenzwerte", "logik", "topologie-und-analysis"], "stufe-grundstudium"],
];

console.log("Fall".padEnd(26) + "Fachklassen".padEnd(12) + "Vereinigung".padEnd(13) + "mit Stufe geschnitten");
for (const [name, fach, stufe] of FAELLE) {
  const vereinigung = symbole.filter((s) => fach.some((c) => hat(s, c)));
  const geschnitten = vereinigung.filter((s) => hat(s, stufe));
  console.log(
    name.padEnd(26) + String(fach.length).padEnd(12) +
    String(vereinigung.length).padEnd(13) + geschnitten.length,
  );
}
console.log("");
console.log(`Gesamtbestand: ${symbole.length}. Heutige Schnellbausteine im Client: 38.`);
