// F3-T11b, paso 5: loop A-B con el motor real (signalsmithStretcher + audioSource + songTransport) y audio real.
// Reproduce un tramo de una canción en lazo, N vueltas, en Chromium (Playwright), graba la salida y mide:
//   - error de posición: desfase entre lo que se oye y lo que informa el transporte (correlación de
//     envolventes entre la salida grabada y el original a la posición del transporte), por vuelta, en
//     los primeros y los últimos segundos de cada una (detecta deriva dentro de la vuelta);
//   - clic o hueco en el borde: energía en ventanas de 20 ms alrededor de cada vuelta contra el resto
//     de la grabación, y el salto máximo muestra a muestra contra el del resto;
//   - re-sincronizaciones: cantidad de schedule() del stretcher (1 = el play; se espera 1 por vuelta).
// Uso (PowerShell, desde la raíz; el audio sale de un archivo local, p. ej. el .ogg que sirve la API):
//   $env:AUDIO_FILE = "C:\ruta\flaca.ogg"; $env:PLAYWRIGHT_DIR = "e2e"
//   node spikes\acompanamiento\medir-loop.mjs [velocidad ...]
// Variables: LOOP="8,15" (segundos de canción), VUELTAS=5. Por defecto mide 1 y 0.5.
// Necesita ui/node_modules (vite) y @playwright/test. Script manual, no corre en CI.
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { decodificar } from "./analisis.mjs";

const aqui = dirname(fileURLToPath(import.meta.url));
const ui = resolve(aqui, "..", "..", "ui");
const requerirUi = createRequire(join(ui, "package.json"));
const { build } = requerirUi("vite");
const requerir = createRequire(join(resolve(process.env.PLAYWRIGHT_DIR ?? join(aqui, "..", "..", "e2e")), "package.json"));
const { chromium } = requerir("@playwright/test");

const AUDIO = process.env.AUDIO_FILE;
if (!AUDIO) throw new Error("Falta AUDIO_FILE (ruta al audio de la canción)");
const [A, B] = (process.env.LOOP ?? "8,15").split(",").map(Number);
const VUELTAS = Number(process.env.VUELTAS ?? 5);
const velocidades = process.argv.length > 2 ? process.argv.slice(2).map(Number) : [1, 0.5];

const salida = join(process.env.TEMP ?? aqui, "fuente-bundle");
await build({
  root: ui,
  configFile: false,
  logLevel: "warn",
  build: { outDir: salida, emptyOutDir: true, minify: false, lib: { entry: join(aqui, "web", "fuente.ts"), name: "fuente", formats: ["iife"], fileName: () => "fuente.js" } },
});
const codigo = readFileSync(join(salida, "fuente.js"), "utf8");
const audio = readFileSync(AUDIO);

const servidor = createServer((req, res) => {
  if (req.url === "/fuente.js") res.writeHead(200, { "Content-Type": "text/javascript" }).end(codigo);
  else if (req.url === "/audio") res.writeHead(200, { "Content-Type": "application/octet-stream" }).end(audio);
  else res.writeHead(200, { "Content-Type": "text/html" }).end("<!doctype html><script src='/fuente.js'></script>");
});
await new Promise((ok) => servidor.listen(8768, "127.0.0.1", ok));

const media = (v) => v.reduce((a, b) => a + b, 0) / v.length;
const maxAbs = (v) => Math.max(...v.map(Math.abs));
const percentil = (v, p) => [...v].sort((a, b) => a - b)[Math.min(v.length - 1, Math.floor(p * v.length))];

/** Envolvente a 200 Hz (media del valor absoluto cada 5 ms; paso fraccionario para no acumular deriva). */
function envolvente(x, sr) {
  const hop = sr * 0.005;
  const env = new Float32Array(Math.floor(x.length / hop) - 1);
  for (let i = 0; i < env.length; i++) {
    const ini = Math.round(i * hop), fin = Math.round((i + 1) * hop);
    let s = 0;
    for (let k = ini; k < fin; k++) s += Math.abs(x[k]);
    env[i] = s / (fin - ini);
  }
  return env;
}

/** Posición del transporte (s de canción) en el instante de contexto t, dentro de una vuelta sin salto. */
function posicionEn(sondeos, t) {
  const i = sondeos.findIndex((s) => s[0] >= t);
  if (i <= 0) return null;
  const [a, b] = [sondeos[i - 1], sondeos[i]];
  if (b[1] < a[1]) return null; // cruza la vuelta
  return a[1] + ((t - a[0]) / (b[0] - a[0])) * (b[1] - a[1]);
}

/** Lag (ms) que mejor alinea la envolvente grabada con la esperada; > 0: se oye tarde respecto del transporte. */
function lagDeEnvolventes(grabada, esperada) {
  let mejor = { lag: 0, c: -Infinity };
  const n = Math.min(grabada.length, esperada.length);
  for (let lag = -40; lag <= 40; lag++) {
    let sxy = 0, sxx = 0, syy = 0;
    for (let i = 40; i < n - 40; i++) {
      const x = grabada[i + lag], y = esperada[i];
      sxy += x * y; sxx += x * x; syy += y * y;
    }
    const c = sxy / Math.sqrt(sxx * syy || 1);
    if (c > mejor.c) mejor = { lag, c };
  }
  return { ms: mejor.lag * 5, corr: mejor.c };
}

function medirVuelta(g, mono, original, t0, t1) {
  const hz = 200;
  const envGrab = envolvente(mono, g.sampleRate);
  const envOrig = envolvente(original, g.sampleRate);
  const paso = 1 / hz;
  const grabada = [], esperada = [];
  for (let t = t0; t < t1; t += paso) {
    const p = posicionEn(g.sondeos, t);
    const iG = Math.round((t * g.sampleRate - g.frame0) / (g.sampleRate * paso));
    const iO = p === null ? -1 : Math.round((p - g.originalDesde) * hz);
    if (p === null || iG < 0 || iG >= envGrab.length || iO < 0 || iO >= envOrig.length) continue;
    grabada.push(envGrab[iG]);
    esperada.push(envOrig[iO]);
  }
  return lagDeEnvolventes(Float32Array.from(grabada), Float32Array.from(esperada));
}

/**
 * Desfase a nivel de muestra (solo a 100 %, donde la salida debe ser el original): correlación entre 2 s
 * grabados desde el instante de contexto t0 y el original a la posición que informa el transporte.
 * ms > 0: se oye tarde respecto del transporte; < 0: el audio va adelantado.
 */
function desfaseMuestra(mono, original, g, t0) {
  const sr = g.sampleRate, dec = 1;
  const ventana = Math.round((2 * sr) / dec);
  const p = posicionEn(g.sondeos, t0);
  const media4 = (x, i) => {
    let s = 0;
    for (let j = 0; j < dec; j++) s += x[i * dec + j] ?? 0;
    return s / dec;
  };
  const grab = Float32Array.from({ length: ventana }, (_, k) => media4(mono, Math.round((t0 * sr - g.frame0) / dec) + k));
  const base = Math.round(((p - g.originalDesde) * sr) / dec);
  const maxLag = Math.round((0.12 * sr) / dec);
  let mejor = { lag: 0, c: -Infinity };
  for (let lag = -maxLag; lag <= maxLag; lag++) {
    let sxy = 0, sxx = 0, syy = 0;
    for (let k = 0; k < ventana; k++) {
      const x = grab[k], y = media4(original, base + k + lag);
      sxy += x * y; sxx += x * x; syy += y * y;
    }
    const c = sxy / Math.sqrt(sxx * syy || 1);
    if (c > mejor.c) mejor = { lag, c };
  }
  return { ms: -((mejor.lag * dec) / sr) * 1000, corr: mejor.c };
}

function analizar(g, velocidad) {
  const mono = decodificar(g.muestras);
  const original = decodificar(g.original);
  const sr = g.sampleRate;
  const t = (i) => (g.frame0 + i) / sr;
  // Instantes (contexto) de cada vuelta: donde la posición del transporte salta hacia atrás.
  const vueltas = [];
  for (let i = 1; i < g.sondeos.length; i++) {
    if (g.sondeos[i][1] < g.sondeos[i - 1][1] - 1) vueltas.push((g.sondeos[i][0] + g.sondeos[i - 1][0]) / 2);
  }
  // Energía en ventanas de 20 ms y salto máximo, lejos y cerca de cada vuelta.
  const v20 = Math.round(0.02 * sr);
  const energia = [];
  for (let i = 0; i + v20 <= mono.length; i += v20) {
    let s = 0;
    for (let k = 0; k < v20; k++) s += mono[i + k] ** 2;
    energia.push([t(i + v20 / 2), s / v20]);
  }
  const cerca = (tt) => vueltas.some((w) => Math.abs(tt - w) < 0.3);
  const lejos = energia.filter(([tt]) => !cerca(tt) && tt > g.sondeos[0][0] + 0.5).map((e) => e[1]);
  const mediaLejos = media(lejos);
  const p1 = percentil(lejos, 0.01);
  const saltos = (tt0, tt1) => {
    let m = 0;
    for (let i = Math.max(1, Math.round(tt0 * sr - g.frame0)); i < Math.min(mono.length, Math.round(tt1 * sr - g.frame0)); i++) m = Math.max(m, Math.abs(mono[i] - mono[i - 1]));
    return m;
  };
  const saltoLejos = [];
  for (let tt = g.sondeos[0][0] + 1; tt < g.sondeos.at(-1)[0] - 1; tt += 0.06) if (!cerca(tt)) saltoLejos.push(saltos(tt, tt + 0.06));
  const saltoRef = percentil(saltoLejos, 0.999);
  const bordes = vueltas.map((w) => {
    const ventana = energia.filter(([tt]) => Math.abs(tt - w) < 0.15).map((e) => e[1]);
    return {
      minEnergiaVsMedia: Math.min(...ventana) / mediaLejos,
      minEnergiaVsP1: Math.min(...ventana) / p1,
      saltoVsRef: saltos(w - 0.03, w + 0.03) / saltoRef,
    };
  });
  // Error de posición por tramo: 2 s al inicio y 2 s al final de cada vuelta (entre vueltas consecutivas).
  const tramos = [];
  const largo = Math.min(2, (B - A) / velocidad / 2 - 0.2);
  const limites = [g.sondeos[0][0] + 0.3, ...vueltas, g.sondeos.at(-1)[0] - 0.3];
  for (let i = 0; i + 1 < limites.length; i++) {
    const [ini, fin] = [limites[i] + 0.3, limites[i + 1] - 0.3];
    if (fin - ini < 2 * largo) continue;
    tramos.push({ vuelta: i, inicio: medirVuelta(g, mono, original, ini, ini + largo), final: medirVuelta(g, mono, original, fin - largo, fin) });
  }
  const periodos = [];
  if (velocidad === 1) {
    for (let i = 0; i < vueltas.length; i++) {
      if (vueltas[i] + 3.2 > g.sondeos.at(-1)[0]) continue;
      periodos.push({ vuelta: i + 1, ...desfaseMuestra(mono, original, g, vueltas[i] + 1) });
    }
  }
  return { vueltas, bordes, tramos, mediaLejos, p1, periodos };
}

const navegador = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required", "--mute-audio"] });
try {
  const page = await navegador.newPage();
  page.on("pageerror", (e) => console.error("pageerror", e.message));
  await page.goto("http://127.0.0.1:8768/");
  for (const velocidad of velocidades) {
    const segundos = (VUELTAS * (B - A)) / velocidad + 0.4;
    const g = await page.evaluate((p) => window.medirFuente(p), { velocidad, desde: A, segundos, loop: [A, B], url: "/audio" });
    const r = analizar(g, velocidad);
    const lat = ((g.outputLatency || g.baseLatency || 0) * 1000).toFixed(0);
    console.log(`\n== velocidad ${velocidad}: lazo ${A}-${B} s, ${r.vueltas.length} vueltas en ${segundos.toFixed(1)} s ==`);
    console.log(`re-sincronizaciones (schedule): ${g.programaciones} (1 = solo el play: el motor repite el lazo solo; cada re-sincronización de más es un salto posible); outputLatency ${lat} ms`);
    console.log("tramo        lag inicio (ms, corr)   lag final (ms, corr)");
    for (const t of r.tramos) console.log(`vuelta ${t.vuelta}      ${t.inicio.ms.toString().padStart(5)} (${t.inicio.corr.toFixed(2)})          ${t.final.ms.toString().padStart(5)} (${t.final.corr.toFixed(2)})`);
    const lags = r.tramos.flatMap((t) => [t.inicio.ms, t.final.ms]);
    console.log(`lag medio ${media(lags).toFixed(1)} ms, máx abs ${maxAbs(lags)} ms (resolución 5 ms)`);
    if (r.periodos.length) console.log("desfase a nivel de muestra (a 100 %), 1 s después de cada vuelta (ms, correlación):");
    for (const p of r.periodos) console.log(`  vuelta ${p.vuelta + 1}: ${p.ms.toFixed(1)} ms (${p.corr.toFixed(3)})`);
    console.log("borde        energía mín 20 ms / media   / p1 del resto   salto máx / ref (p99.9)");
    r.bordes.forEach((b, i) => console.log(`vuelta ${i + 1}      ${b.minEnergiaVsMedia.toFixed(3).padStart(8)}           ${b.minEnergiaVsP1.toFixed(2).padStart(8)}        ${b.saltoVsRef.toFixed(2).padStart(8)}`));
  }
} finally {
  await navegador.close();
  servidor.close();
}
