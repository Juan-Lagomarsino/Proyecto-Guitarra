// Mezclador sincronizado para escuchar las versiones separadas (spike F3-T01). Todas suenan a la vez; solo una con volumen.
import { cargar } from "/motores.js";

const CANCIONES = ["flaca", "de-musica-ligera", "boys-dont-cry", "no-voy-en-tren", "cerca-del-fuego"];
const VERSIONES = [
  ["", "Original"],
  ["-singuitarra", "Sin guitarra (htdemucs_6s)"],
  ["-guitarra", "Solo la guitarra (htdemucs_6s)"],
  ["-sinvoz", "Sin voz (htdemucs_6s)"],
  ["-sinvoz4", "Sin voz (htdemucs, 4 pistas)"],
];
const $ = (id) => document.getElementById(id);

let ctx = null;
let fuentes = [];
let ganancias = [];
let elegida = 0;

CANCIONES.forEach((c) => $("cancion").append(new Option(c, c)));
VERSIONES.forEach(([, nombre], i) => {
  const b = document.createElement("button");
  b.textContent = nombre;
  b.dataset.i = i;
  $("pistas").append(b);
});

function marcar() {
  document.querySelectorAll("#pistas button").forEach((b, i) => b.classList.toggle("activo", i === elegida));
  ganancias.forEach((g, i) => g.gain.setTargetAtTime(i === elegida ? 1 : 0, ctx.currentTime, 0.01));
}

async function reproducir() {
  fuentes.forEach((f) => f.stop());
  await ctx?.close();
  ctx = new AudioContext({ latencyHint: "playback" });
  $("estado").textContent = "Cargando…";
  const nombre = $("cancion").value;
  const buffers = await Promise.all(VERSIONES.map(([sufijo]) => cargar(`/audio/${nombre}-30s${sufijo}.wav`, ctx).then((r) => r.buffer, () => null)));
  const inicio = ctx.currentTime + 0.2;
  ganancias = buffers.map(() => ctx.createGain());
  fuentes = buffers.map((buffer, i) => {
    const f = ctx.createBufferSource();
    f.buffer = buffer ?? ctx.createBuffer(2, 1, ctx.sampleRate);
    f.loop = true;
    f.connect(ganancias[i]).connect(ctx.destination);
    f.start(inicio);
    return f;
  });
  marcar();
  $("estado").textContent = buffers.some((b) => !b) ? "Falta alguna versión (no se generó para esta canción)." : "";
}

$("pistas").addEventListener("click", (e) => {
  if (e.target.dataset.i === undefined || !ctx) return;
  elegida = Number(e.target.dataset.i);
  marcar();
});
$("reproducir").addEventListener("click", reproducir);
$("cancion").addEventListener("change", reproducir);
$("estado").textContent = "Apretá Reproducir.";
