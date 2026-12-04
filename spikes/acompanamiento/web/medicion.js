// Arnés de medición: reproduce con un candidato, graba la salida y las posiciones informadas.
import { CANDIDATOS, cargar } from "/motores.js";

const aBase64 = (f32) => {
  const bytes = new Uint8Array(f32.buffer, f32.byteOffset, f32.byteLength);
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(s);
};
const dormir = (ms) => new Promise((r) => setTimeout(r, ms));

/** Una corrida: candidato + señal + velocidad + lazo -> salida grabada y sondeos de posición. */
window.grabar = async ({ candidato, nombre, desde, velocidad, lazo, segundos }) => {
  const ctx = new AudioContext({ sampleRate: 44100, latencyHint: "interactive" });
  await ctx.resume();
  await ctx.audioWorklet.addModule("/tap-worklet.js");
  const salida = ctx.createGain();
  const tap = new AudioWorkletNode(ctx, "tap", { processorOptions: { segundos: segundos + 2 }, numberOfOutputs: 1, outputChannelCount: [2] });
  salida.connect(tap).connect(ctx.destination);

  const { bytes, buffer } = await cargar(`/audio/${nombre}-30s.wav`, ctx);
  const motor = await CANDIDATOS[candidato].crear(ctx, salida, { bytes, buffer, nombre: `${nombre}-30s` });
  let renderMs = null;
  if (motor.renderizar) renderMs = (await motor.renderizar(velocidad)).ms;
  if (motor.obtener) await motor.obtener(velocidad);
  tap.port.postMessage("reset");
  await dormir(100);

  const sondeos = [];
  const iniciado = performance.now();
  await motor.iniciar({ desde, velocidad, lazo });
  const t = setInterval(() => sondeos.push([ctx.currentTime, motor.posicion()]), 10);
  await dormir(segundos * 1000);
  clearInterval(t);
  motor.detener();
  const grabado = await new Promise((ok) => {
    tap.port.onmessage = ({ data }) => ok(data);
    tap.port.postMessage("leer");
  });
  const resultado = {
    candidato,
    sampleRate: grabado.sampleRate,
    frame0: grabado.frame0,
    muestras: aBase64(grabado.muestras),
    sondeos,
    renderMs,
    inicioMs: performance.now() - iniciado,
    baseLatency: ctx.baseLatency,
    outputLatency: ctx.outputLatency,
  };
  motor.cerrar();
  await ctx.close();
  return resultado;
};

let sostenido = null;

/** Reproduce sin grabar, para medir el CPU del proceso desde afuera. candidato "nada" = solo el contexto, en silencio. */
window.arrancar = async ({ candidato, nombre, desde, velocidad, lazo }) => {
  const ctx = new AudioContext({ sampleRate: 44100, latencyHint: "interactive" });
  await ctx.resume();
  const salida = ctx.createGain();
  salida.connect(ctx.destination);
  if (candidato === "nada") {
    sostenido = { ctx, motor: { detener() {}, cerrar() {} } };
    return;
  }
  const { bytes, buffer } = await cargar(`/audio/${nombre}-30s.wav`, ctx);
  const motor = await CANDIDATOS[candidato].crear(ctx, salida, { bytes, buffer, nombre: `${nombre}-30s` });
  await motor.iniciar({ desde, velocidad, lazo });
  sostenido = { ctx, motor };
};

window.parar = async () => {
  sostenido.motor.detener();
  sostenido.motor.cerrar();
  await sostenido.ctx.close();
  sostenido = null;
};

window.listo = true;
