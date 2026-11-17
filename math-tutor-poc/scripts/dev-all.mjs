/**
 * Startet beide Entwicklungsprozesse in einem Terminal: den Vite-Dev-Server und
 * den lokalen Fake-OCR-Dienst.
 *
 * Bewusst mit `node:child_process` statt einer Abhaengigkeit wie `concurrently` —
 * der Prototyp haelt seine Abhaengigkeitsliste kurz. Wer die Ausgaben getrennt
 * sehen will, startet `npm run dev` und `npm run ocr:service` in zwei Terminals.
 */
import { spawn } from "node:child_process";

const children = [
  { name: "vite", command: "npm", args: ["run", "dev"] },
  { name: "ocr ", command: "npm", args: ["run", "ocr:service"] },
];

const running = children.map(({ name, command, args }) => {
  const child = spawn(command, args, { stdio: ["ignore", "pipe", "pipe"], shell: false });

  const forward = (stream, target) => {
    stream.setEncoding("utf8");
    let rest = "";
    stream.on("data", (chunk) => {
      const lines = (rest + chunk).split("\n");
      rest = lines.pop() ?? "";
      for (const line of lines) target.write(`[${name}] ${line}\n`);
    });
  };

  forward(child.stdout, process.stdout);
  forward(child.stderr, process.stderr);
  return child;
});

const stopAll = () => {
  for (const child of running) child.kill("SIGTERM");
};

// Faellt ein Prozess aus, endet auch der andere — sonst laeuft der Client ohne
// Dienst weiter und der Fehler sieht aus wie ein Client-Problem.
for (const child of running) child.on("exit", (code) => {
  stopAll();
  process.exit(code ?? 0);
});

process.on("SIGINT", stopAll);
process.on("SIGTERM", stopAll);
