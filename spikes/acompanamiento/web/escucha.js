// Página de comparación a ciegas de time-stretch (spike F3-T01). Letra -> candidato: ver clave.json (aparte).
import { CANDIDATOS, cargar } from "/motores.js";

const CANCIONES = ["flaca", "de-musica-ligera", "boys-dont-cry", "no-voy-en-tren", "cerca-del-fuego"];
const $ = (id) => document.getElementById(id);

const clave = await (await fetch("/clave.json")).json(); // { A: "signalsmith", ... }; la página no muestra los valores hasta "Revelar"
const letras = Object.keys(clave);
const puntajes = Object.fromEntries(letras.map((l) => [l, ""]));

let ctx = null;
let salida = null;
let motores = {}; // letra -> motor
let activo = null;
let original = null;

CANCIONES.forEach((c) => $("cancion").append(new Option(c, c)));
letras.forEach((l) => {
  const caja = document.createElement("div");
  caja.className = "candidato";
  caja.innerHTML = `<button data-letra="${l}">${l}</button>
    <select data-puntaje="${l}" aria-label="Puntaje de ${l}"><option value="">puntaje</option>${[1, 2, 3, 4, 5].map((n) => `<option>${n}</option>`).join("")}</select>`;
  $("letras").append(caja);
});

const estado = (texto) => ($("estado").textContent = texto);
const ajustes = () => ({ velocidad: Number($("velocidad").value), lazo: { a: Number($("a").value), b: Number($("b").value) } });

async function prepararCancion() {
  parar();
  Object.values(motores).forEach((m) => m.cerrar());
  motores = {};
  await ctx?.close();
  ctx = new AudioContext({ latencyHint: "playback" });
  salida = ctx.createGain();
  salida.connect(ctx.destination);
}

async function motorDe(letra) {
  const { bytes, buffer } = await cargarCancion();
  motores[letra] ??= await CANDIDATOS[clave[letra]].crear(ctx, salida, { bytes, buffer, nombre: `${$("cancion").value}-30s` });
  return motores[letra];
}

let cache = new Map();
function cargarCancion() {
  const nombre = $("cancion").value;
  if (!cache.has(`${nombre}|${ctx.sampleRate}`)) cache.set(`${nombre}|${ctx.sampleRate}`, cargar(`/audio/${nombre}-30s.wav`, ctx));
  return cache.get(`${nombre}|${ctx.sampleRate}`);
}

function parar() {
  activo?.detener();
  activo = null;
  document.querySelectorAll("button.activo").forEach((b) => b.classList.remove("activo"));
  $("posicion").textContent = "-";
}

async function tocar(boton, obtenerMotor, ajustesReproduccion) {
  if (ctx.state !== "running") await ctx.resume();
  parar();
  boton.classList.add("activo");
  estado("Preparando…");
  const motor = await obtenerMotor();
  const { velocidad, lazo } = ajustesReproduccion();
  await motor.iniciar({ desde: lazo.a, velocidad, lazo });
  activo = motor;
  estado("");
}

$("letras").addEventListener("click", (e) => {
  const letra = e.target.dataset?.letra;
  if (letra) tocar(e.target, () => motorDe(letra), ajustes);
});
$("letras").addEventListener("change", (e) => {
  const letra = e.target.dataset?.puntaje;
  if (letra) puntajes[letra] = e.target.value;
});
$("original").addEventListener("click", (e) =>
  tocar(
    e.target,
    async () => {
      const { bytes, buffer } = await cargarCancion();
      original ??= await CANDIDATOS.prerender.crear(ctx, salida, { bytes, buffer, nombre: "" });
      return original;
    },
    () => ({ velocidad: 1, lazo: ajustes().lazo }),
  ),
);
$("parar").addEventListener("click", parar);
$("cancion").addEventListener("change", async () => {
  await prepararCancion();
  original = null;
  estado("Elegí una letra para escuchar.");
});
$("velocidad").addEventListener("change", () => {
  parar();
  estado("Elegí una letra para escuchar.");
});

$("revelar").addEventListener("click", () => {
  $("resultado").hidden = false;
  $("resultado").textContent = letras
    .map((l) => `${l} = ${CANDIDATOS[clave[l]].nombre}  [${CANDIDATOS[clave[l]].licencia}]  puntaje: ${puntajes[l] || "-"}`)
    .join("\n");
});

(function actualizarPosicion() {
  if (activo) $("posicion").textContent = activo.posicion().toFixed(2);
  requestAnimationFrame(actualizarPosicion);
})();

await prepararCancion();
estado("Elegí una letra para escuchar.");
