/**
 * Aufloeser fuer extensionslose TypeScript-Importe im Node-Testlauf.
 *
 * Start ueber `node --import ./tests/register-hooks.mjs --test tests/`
 * (siehe `npm test`).
 *
 * Warum es das braucht: der Quellbaum ist fuer einen Bundler geschrieben —
 * `import … from "./contract"`, ohne Endung. Node braucht in ESM den
 * vollstaendigen Pfad und schreibt ihn beim Typ-Abstreifen auch nicht um. Ohne
 * diesen Haken liesse sich kein einziges Modul aus `src/` im Testlauf laden.
 *
 * Warum kein Test-Framework: der Prototyp haelt seine Abhaengigkeitsliste kurz
 * (fuenf Laufzeitpakete seit M1, und der Auftrag erlaubt keine stillen neuen
 * Pakete). `node --test` bringt Runner, Zusicherungen und Bericht schon mit —
 * gefehlt haben genau diese zwanzig Zeilen.
 *
 * Der Haken greift NUR als Rueckfall: erst wird normal aufgeloest, und nur wenn
 * das scheitert, werden `.ts`, `.tsx` und `/index.ts` versucht. Ein echter
 * Auflosefehler bleibt damit ein Fehler.
 *
 * ## Since order 55: `.tsx` and stylesheets load too
 *
 * Order 55 asks for its steps to be checked "as a property of the DOM": the chat
 * must not be in the DOM before a subexercise is chosen, the choice not before
 * the host answered. The chat frame (`TutorChatSurface.tsx`) and the new flow
 * components are JSX, and Node strips types from `.ts` but refuses `.tsx`
 * (`ERR_UNKNOWN_FILE_EXTENSION`). Until now that forced every component a test
 * wanted to render into a `.ts` module built with `createElement` (order 40);
 * the chat frame could not be rendered at all.
 *
 * So `load` below does two things, and only for files that could not be loaded
 * before — nothing that loaded before loads differently now:
 *
 *   * **`.tsx`** is transpiled by the TypeScript compiler that has always been a
 *     devDependency here (the same package `tsc -b` runs). JSX becomes the
 *     automatic runtime (`react/jsx-runtime`), exactly what the Vite build emits.
 *     No type check happens here; `tsc -b` checks these files in their own
 *     project (`tsconfig.app.json`, with DOM types).
 *   * **stylesheets** become empty modules. A CSS module (`*.module.css`) maps
 *     every class name to itself, so a rendered element carries a readable
 *     class. Tests assert on `data-` attributes and text, never on styling.
 *
 * No package was added for this.
 */
import { registerHooks, createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const CANDIDATES = [".ts", ".tsx", "/index.ts", "/index.tsx"];

/** The TypeScript compiler of this tree — CommonJS, so it is required, not imported. */
const typescript = createRequire(import.meta.url)("typescript");

/** A CSS module: every class name is itself. A plain stylesheet: nothing. */
const CSS_MODULE_STUB =
  "export default new Proxy({}, { get: (_target, key) => (typeof key === 'string' ? key : undefined) });";
const CSS_STUB = "export {};";

registerHooks({
  load(url, context, nextLoad) {
    if (url.startsWith("file:") && url.endsWith(".css")) {
      return {
        format: "module",
        source: url.endsWith(".module.css") ? CSS_MODULE_STUB : CSS_STUB,
        shortCircuit: true,
      };
    }
    if (url.startsWith("file:") && url.endsWith(".tsx")) {
      const fileName = fileURLToPath(url);
      const { outputText } = typescript.transpileModule(readFileSync(fileName, "utf8"), {
        fileName,
        compilerOptions: {
          module: typescript.ModuleKind.ESNext,
          target: typescript.ScriptTarget.ES2023,
          jsx: typescript.JsxEmit.ReactJSX,
          verbatimModuleSyntax: true,
        },
      });
      return { format: "module", source: outputText, shortCircuit: true };
    }
    return nextLoad(url, context);
  },

  resolve(specifier, context, nextResolve) {
    try {
      return nextResolve(specifier, context);
    } catch (error) {
      if (!specifier.startsWith(".")) throw error;
      for (const suffix of CANDIDATES) {
        try {
          return nextResolve(specifier + suffix, context);
        } catch {
          // Naechster Kandidat.
        }
      }
      throw error;
    }
  },
});
