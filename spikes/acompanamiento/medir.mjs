// Mide los candidatos de time-stretch con Chromium (Playwright) y escribe resultados/timestretch.json.
// Uso: PLAYWRIGHT_DIR=<carpeta con node_modules de playwright> node medir.mjs [candidato ...]
import { execFileSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { calidadDeSeno, empalmeDelLazo, errorDePosicion } from "./analisis.mjs";
import { iniciar } from "./servidor.mjs";

const aqui = dirname(fileURLToPath(import.meta.url));
const requerir = createRequire(join(resolve(process.env.PLAYWRIGHT_DIR ?? join(aqui, "..", "..", "e2e")), "package.json"));
const { chromium } = requerir("@playwright/test");

const MEDIBLES = ["nativo", "signalsmith", "soundtouch", "rubberband_r2", "rubberband_r3", "prerender"];
const candidatos = process.argv.length > 2 ? process.argv.slice(2) : MEDIBLES;
const VELOCIDADES = (process.env.VELOCIDADES ?? "0.5,0.75").split(",").map(Number);
const ARCHIVO = process.env.ARCHIVO_RESULTADO ?? "timestretch.json";

const cpuSegundos = () =>
  Number(
    execFileSync("powershell", [
      "-NoProfile",
      "-Command",
      "(Get-Process | Where-Object { $_.Path -like '*ms-playwright*' } | ForEach-Object { $_.TotalProcessorTime.TotalSeconds } | Measure-Object -Sum).Sum",
    ])
      .toString()
      .replace(",", "."),
  );

async function medirCpu(page, candidato, velocidad) {
  await page.evaluate((p) => window.arrancar(p), { candidato, nombre: "flaca", desde: 5, velocidad, lazo: { a: 5, b: 20 } });
  await new Promise((r) => setTimeout(r, 2000)); // que pase el arranque y el render
  const [t0, c0] = [Date.now(), cpuSegundos()];
  await new Promise((r) => setTimeout(r, 10000));
  const [t1, c1] = [Date.now(), cpuSegundos()];
  await page.evaluate(() => window.parar());
  return ((c1 - c0) / ((t1 - t0) / 1000)) * 100; // % de un núcleo, todos los procesos del navegador
}

const servidor = await iniciar(8766);
const navegador = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required", "--mute-audio"] });
const resultados = { fecha: new Date().toISOString(), navegador: navegador.version(), candidatos: {} };

try {
  const page = await navegador.newPage();
  await page.goto("http://127.0.0.1:8766/medicion.html");
  await page.waitForFunction(() => window.listo);
  const grabar = (p) => page.evaluate((q) => window.grabar(q), p);

  const base = await medirCpu(page, "nada", 1);
  resultados.cpuBasePorcentaje = +base.toFixed(1);

  for (const candidato of candidatos) {
    const r = (resultados.candidatos[candidato] = {});
    for (const v of VELOCIDADES) {
      const clave = `x${Math.round(v * 100)}`;
      const posicion = await grabar({ candidato, nombre: "click", desde: 2.5, velocidad: v, lazo: null, segundos: 6.5 / v });
      const lazoClics = await grabar({ candidato, nombre: "click", desde: 3.5, velocidad: v, lazo: { a: 3.5, b: 6.5 }, segundos: 9.8 / v });
      const lazoTono = await grabar({ candidato, nombre: "tono", desde: 2, velocidad: v, lazo: { a: 2, b: 5 }, segundos: 7.5 / v });
      const control = await grabar({ candidato, nombre: "tono", desde: 2, velocidad: v, lazo: null, segundos: 7.5 / v });
      r[clave] = {
        posicion: errorDePosicion(posicion, { desde: 2.5 }),
        lazoClics: empalmeDelLazo(lazoClics, { velocidad: v }),
        lazoTono: calidadDeSeno(lazoTono),
        senoSinLazo: calidadDeSeno(control),
        renderMs: posicion.renderMs,
        outputLatencyMs: Math.round((posicion.outputLatency ?? 0) * 1000),
      };
      const cpu = await medirCpu(page, candidato, v);
      r[clave].cpuPorcentajeNucleo = +Math.max(0, cpu - base).toFixed(1);
      console.log(candidato, clave, JSON.stringify(r[clave]));
    }
  }
} finally {
  await navegador.close();
  servidor.close();
}
mkdirSync(join(aqui, "resultados"), { recursive: true });
writeFileSync(join(aqui, "resultados", ARCHIVO), JSON.stringify(resultados, null, 2));
console.log(`listo: resultados/${ARCHIVO}`);
