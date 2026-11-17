// Kopiert die MathLive-Schriftdateien nach public/mathlive-fonts.
//
// Hintergrund (Spec 5.3 / Stolperstein 6): MathLive laedt seine KaTeX-Fonts zur
// Laufzeit ueber MathfieldElement.fontsDirectory. Das mathlive-Paket definiert eine
// "exports"-Map ohne Eintrag fuer ./fonts, ein Deep-Import waere also blockiert.
// Statt eines CDN (waere offline kaputt) kopieren wir die Dateien einmalig ins
// public/-Verzeichnis; Vite serviert sie im Dev-Server und im Build unter /mathlive-fonts.
//
// Laeuft automatisch als "predev"/"prebuild"-Hook -> `npm run dev` bleibt ein Schritt.
import { cp, mkdir, stat } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const source = resolve(root, "node_modules/mathlive/fonts");
const target = resolve(root, "public/mathlive-fonts");

try {
  await stat(source);
} catch {
  console.error(
    "[fonts] node_modules/mathlive/fonts nicht gefunden. Bitte zuerst `npm install` ausfuehren.",
  );
  process.exit(1);
}

await mkdir(dirname(target), { recursive: true });
await cp(source, target, { recursive: true });

console.log("[fonts] MathLive-Fonts kopiert -> public/mathlive-fonts");
