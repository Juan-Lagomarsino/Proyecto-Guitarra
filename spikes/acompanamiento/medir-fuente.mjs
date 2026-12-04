// Mide la fuente real de F3-T06 (ui/src/playback/signalsmithStretcher + audioSource) con Chromium.
// Pista de clics cada 1 s de canción: compara lo que se OYE contra transport.position() y cuenta las
// re-programaciones por deriva en 30 s. Uso:
//   PLAYWRIGHT_DIR=<carpeta con node_modules de @playwright/test> node medir-fuente.mjs [velocidad ...]
// Necesita ui/node_modules (vite) instalado. Por defecto mide 1 y 0.6. Script manual, no corre en CI.
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { detectarClics } from "./analisis.mjs";

const aqui = dirname(fileURLToPath(import.meta.url));
const ui = resolve(aqui, "..", "..", "ui");
const requerirUi = createRequire(join(ui, "package.json"));
const { build } = requerirUi("vite");
const requerir = createRequire(join(resolve(process.env.PLAYWRIGHT_DIR ?? join(aqui, "..", "..", "e2e")), "package.json"));
const { chromium } = requerir("@playwright/test");

const salida = join(process.env.TEMP ?? aqui, "fuente-bundle");
await build({
  root: ui,
  configFile: false,
  logLevel: "warn",
  build: { outDir: salida, emptyOutDir: true, minify: false, lib: { entry: join(aqui, "web", "fuente.ts"), name: "fuente", formats: ["iife"], fileName: () => "fuente.js" } },
});
const codigo = readFileSync(join(salida, "fuente.js"), "utf8");

const servidor = createServer((req, res) => {
  if (req.url === "/fuente.js") res.writeHead(200, { "Content-Type": "text/javascript" }).end(codigo);
  else res.writeHead(200, { "Content-Type": "text/html" }).end("<!doctype html><script src='/fuente.js'></script>");
});
await new Promise((ok) => servidor.listen(8767, "127.0.0.1", ok));
const velocidades = process.argv.length > 2 ? process.argv.slice(2).map(Number) : [1, 0.6];
const SEGUNDOS = Number(process.env.SEGUNDOS ?? 30);
const media = (v) => v.reduce((a, b) => a + b, 0) / v.length;
const maxAbs = (v) => Math.max(...v.map(Math.abs));
const navegador = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required", "--mute-audio"] });
try {
  const page = await navegador.newPage();
  await page.goto("http://127.0.0.1:8767/");
  for (const velocidad of velocidades) {
    const g = await page.evaluate((p) => window.medirFuente(p), { velocidad, desde: 2.5, segundos: SEGUNDOS });
    const clics = detectarClics(g);
    const lat = g.outputLatency || g.baseLatency || 0;
    const interpolar = (t, col) => {
      const i = g.sondeos.findIndex((s) => s[0] >= t);
      if (i <= 0) return null;
      const [a, b] = [g.sondeos[i - 1], g.sondeos[i]];
      return a[col] + ((t - a[0]) / (b[0] - a[0])) * (b[col] - a[col]);
    };
    // Posición del transporte cuando el clic llega a los auriculares (grabado + latencia de salida) menos el segundo de canción del clic.
    const errores = clics.flatMap((t) => {
      const p = interpolar(t + lat, 1);
      return p === null ? [] : [(p - (Math.round(p) + 0.001)) * 1000];
    });
    const motor = g.sondeos.slice(30).map((s) => (s[2] - s[1]) * 1000);
    console.log(
      `velocidad ${velocidad}: clics ${errores.length}, oído-vs-transporte medio ${media(errores).toFixed(1)} ms, máx ${maxAbs(errores).toFixed(1)} ms; ` +
        `position_s-vs-transporte medio ${media(motor).toFixed(1)} ms, máx ${maxAbs(motor).toFixed(1)} ms; ` +
        `programaciones ${g.programaciones} (1 = solo el play); outputLatency ${(g.outputLatency * 1000).toFixed(0)} ms`,
    );
  }
} finally {
  await navegador.close();
  servidor.close();
}
