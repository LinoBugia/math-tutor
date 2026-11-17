/**
 * Der gemeinsame Fingerabdruck-Hash — festgenagelt, nicht nur ausprobiert.
 *
 * `hash32` ist seit Auftrag 12 aus `ocr-ink.ts` herausgezogen, weil ihn jetzt
 * auch `tutor-scene.ts` braucht. An den M2a-Ink-Fingerabdruecken darf sich
 * dadurch NICHTS aendern: sie entscheiden, ob eine Region erneut an die Erkennung
 * geht. Die Werte hier stammen aus der Funktion vor dem Umzug.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { hash32 } from "../src/lib/hash32.ts";

/** Vor dem Umzug erzeugt, damit der Umzug beweisbar folgenlos ist. */
const FIXTURES: readonly [string, string][] = [
  ["", "811c9dc50"],
  ["a", "e40c292c1"],
  ["ink1|2|#1e1e1e|100|0.0000|0.00,0.00;10.00,4.00", "a5a933861a"],
  ["reg_a+reg_b", "e3856755b"],
  ["abc", "1a47e90b3"],
];

test("liefert die Werte von vor dem Umzug", () => {
  for (const [input, expected] of FIXTURES) {
    assert.equal(hash32(input), expected, `hash32(${JSON.stringify(input)})`);
  }
});

test("trennt Eingaben gleicher Laenge", () => {
  assert.notEqual(hash32("ab"), hash32("ba"));
});

test("fuehrt die Laenge mit", () => {
  // Die Laengenendung ist Teil des Ergebnisses — zwei verschieden lange
  // Eingaben koennen deshalb nie dieselbe Zeichenkette liefern.
  assert.ok(hash32("abc").endsWith("3"));
  assert.ok(hash32("a".repeat(36)).endsWith("10"));
});
