// Humo de las páginas de escucha: cada letra arranca, la posición avanza y no hay errores de consola.
// Uso: PLAYWRIGHT_DIR=<carpeta con node_modules de playwright> node verificar_paginas.mjs
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { iniciar } from "./servidor.mjs";

const aqui = dirname(fileURLToPath(import.meta.url));
const requerir = createRequire(join(resolve(process.env.PLAYWRIGHT_DIR ?? join(aqui, "..", "..", "e2e")), "package.json"));
const { chromium } = requerir("@playwright/test");

const servidor = await iniciar(8767);
const navegador = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required", "--mute-audio"] });
const errores = [];
try {
  const page = await navegador.newPage();
  page.on("pageerror", (e) => errores.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errores.push(m.text()));
  await page.goto("http://127.0.0.1:8767/escucha.html");
  const letras = await page.locator("[data-letra]").evaluateAll((bs) => bs.map((b) => b.dataset.letra));
  for (const velocidad of ["0.5", "0.75"]) {
    await page.selectOption("#velocidad", velocidad);
    for (const letra of letras) {
      await page.click(`[data-letra="${letra}"]`);
      await page.waitForFunction(() => document.getElementById("estado").textContent === "", null, { timeout: 60000 });
      await page.waitForTimeout(1500);
      const p1 = Number(await page.textContent("#posicion"));
      await page.waitForTimeout(1500);
      const p2 = Number(await page.textContent("#posicion"));
      console.log(`x${velocidad * 100} ${letra}: posicion ${p1.toFixed(2)} -> ${p2.toFixed(2)}`);
      if (!(p2 > p1 || p2 < p1 - 1)) errores.push(`${letra} a ${velocidad}: la posición no avanza (${p1} -> ${p2})`);
    }
  }
  await page.goto("http://127.0.0.1:8767/separacion.html");
  await page.click("#reproducir");
  await page.waitForFunction(() => document.getElementById("estado").textContent !== "Cargando…", null, { timeout: 60000 });
  console.log("separacion:", await page.textContent("#estado"));
} finally {
  await navegador.close();
  servidor.close();
}
console.log(errores.length ? `ERRORES:\n${errores.join("\n")}` : "sin errores");
process.exit(errores.length ? 1 : 0);
