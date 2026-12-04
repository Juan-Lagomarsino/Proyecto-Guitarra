// Candidatos de time-stretch con una interfaz común (spike F3-T01, descartable).
//   crear(ctx, salida, { bytes, buffer, nombre }) -> motor
//   motor.iniciar({ desde, velocidad, lazo: { a, b } | null })  (segundos de canción; velocidad 0.5 = mitad)
//   motor.posicion() -> segundos de canción que se están oyendo ahora
//   motor.detener(), motor.cerrar()
// Todo el lazo A-B se expresa en tiempo de canción, igual que lo hará el transporte de producción.

export async function cargar(url, ctx) {
  const bytes = await (await fetch(url)).arrayBuffer();
  const buffer = await ctx.decodeAudioData(bytes.slice(0));
  return { bytes, buffer };
}

const canalesDe = (buffer) => Array.from({ length: buffer.numberOfChannels }, (_, i) => buffer.getChannelData(i).slice());

/** Posición anclada al reloj del contexto: sirve para los motores que reproducen un AudioBufferSourceNode. */
function posicionAnclada(ctx, { t0, desde, v, lazo }) {
  return () => {
    let p = desde + Math.max(0, ctx.currentTime - t0) * v;
    if (lazo && p >= lazo.b) p = lazo.a + ((p - lazo.a) % (lazo.b - lazo.a));
    return p;
  };
}

function fuenteConLazo(ctx, buffer, { desde, v, lazo, escalaTiempo }) {
  const fuente = ctx.createBufferSource();
  fuente.buffer = buffer;
  if (lazo) {
    fuente.loop = true;
    fuente.loopStart = lazo.a * escalaTiempo;
    fuente.loopEnd = lazo.b * escalaTiempo;
  }
  const t0 = ctx.currentTime + 0.1;
  return { fuente, t0, arrancar: () => fuente.start(t0, desde * escalaTiempo), posicion: posicionAnclada(ctx, { t0, desde, v, lazo }) };
}

async function crearNativo(ctx, salida, { bytes }) {
  const el = new Audio(URL.createObjectURL(new Blob([bytes], { type: "audio/wav" })));
  el.preservesPitch = true;
  ctx.createMediaElementSource(el).connect(salida);
  let temporizador = null;
  return {
    async iniciar({ desde, velocidad, lazo }) {
      el.playbackRate = velocidad;
      el.currentTime = desde;
      await el.play();
      // El <audio> no tiene lazo A-B: hay que vigilar currentTime y saltar (cuanto más se vigila, más CPU).
      if (lazo) temporizador = setInterval(() => el.currentTime >= lazo.b && (el.currentTime = lazo.a), 5);
    },
    posicion: () => el.currentTime,
    detener() {
      clearInterval(temporizador);
      el.pause();
    },
    cerrar() {
      this.detener();
      URL.revokeObjectURL(el.src);
    },
  };
}

async function crearSignalsmith(ctx, salida, { buffer }) {
  const { default: SignalsmithStretch } = await import("/lib/signalsmith-stretch/SignalsmithStretch.mjs");
  const nodo = await SignalsmithStretch(ctx);
  nodo.connect(salida);
  await nodo.addBuffers(canalesDe(buffer));
  let ultimo = { t: 0, en: 0 };
  let v = 1;
  return {
    async iniciar({ desde, velocidad, lazo }) {
      v = velocidad;
      nodo.setUpdateInterval(0.02, (t) => (ultimo = { t, en: ctx.currentTime }));
      nodo.schedule({
        output: ctx.currentTime + 0.1,
        active: true,
        input: desde,
        rate: velocidad,
        loopStart: lazo?.a ?? 0,
        loopEnd: lazo?.b ?? 0,
      });
      ultimo = { t: desde, en: ctx.currentTime + 0.1 };
    },
    posicion: () => ultimo.t + Math.max(0, ctx.currentTime - ultimo.en) * v,
    detener: () => nodo.stop(),
    cerrar() {
      nodo.stop();
      nodo.disconnect();
    },
  };
}

const registrados = new WeakSet();
async function crearSoundTouch(ctx, salida, { buffer }) {
  const { SoundTouchNode } = await import("/lib/@soundtouchjs/audio-worklet/.dist/index.js");
  if (!registrados.has(ctx)) {
    await SoundTouchNode.register(ctx, "/lib/@soundtouchjs/audio-worklet/.dist/soundtouch-processor.js");
    registrados.add(ctx);
  }
  const nodo = new SoundTouchNode({ context: ctx });
  nodo.connect(salida);
  let fuente = null;
  return {
    async iniciar({ desde, velocidad, lazo }) {
      // Receta del README: el tempo lo da el playbackRate de la fuente y SoundTouch corrige el tono.
      const f = fuenteConLazo(ctx, buffer, { desde, v: velocidad, lazo, escalaTiempo: 1 });
      f.fuente.playbackRate.value = velocidad;
      nodo.playbackRate.value = velocidad;
      nodo.pitch.value = 1;
      f.fuente.connect(nodo);
      f.arrancar();
      fuente = f;
      this.posicion = f.posicion;
    },
    posicion: () => 0,
    detener: () => fuente?.fuente.stop(),
    cerrar() {
      fuente?.fuente.stop();
      nodo.disconnect();
    },
  };
}

/** Rubber Band WASM: se estira el buffer entero en un worker y se reproduce con lazo exacto de muestras. */
function crearRubberBand(motorRb) {
  return async (ctx, salida, { buffer }) => {
    const cache = new Map();
    const worker = new Worker("/rb-worker.js");
    const renderizar = (velocidad) => {
      if (!cache.has(velocidad)) {
        cache.set(
          velocidad,
          new Promise((ok) => {
            worker.onmessage = ({ data }) => {
              const salidaBuf = ctx.createBuffer(data.canales.length, data.canales[0].length, buffer.sampleRate);
              data.canales.forEach((c, i) => salidaBuf.copyToChannel(c, i));
              ok({ buffer: salidaBuf, ms: data.ms });
            };
            const canales = canalesDe(buffer);
            worker.postMessage({ canales, sampleRate: buffer.sampleRate, velocidad, motor: motorRb }, canales.map((c) => c.buffer));
          }),
        );
      }
      return cache.get(velocidad);
    };
    let fuente = null;
    return {
      renderizar,
      async iniciar({ desde, velocidad, lazo }) {
        const { buffer: estirado } = await renderizar(velocidad);
        const f = fuenteConLazo(ctx, estirado, { desde, v: velocidad, lazo, escalaTiempo: 1 / velocidad });
        f.fuente.connect(salida);
        f.arrancar();
        fuente = f;
        this.posicion = f.posicion;
      },
      posicion: () => 0,
      detener: () => fuente?.fuente.stop(),
      cerrar() {
        fuente?.fuente.stop();
        worker.terminate();
      },
    };
  };
}

/** Plan B: archivos ya estirados por el worker (aquí con el filtro rubberband de ffmpeg) a velocidades fijas. */
async function crearPreRender(ctx, salida, { nombre, buffer }) {
  const archivos = new Map();
  const obtener = async (v) => {
    if (v === 1) return buffer;
    if (!archivos.has(v)) archivos.set(v, cargar(`/audio/${nombre}-x${Math.round(v * 100)}.wav`, ctx).then((r) => r.buffer));
    return archivos.get(v);
  };
  let fuente = null;
  return {
    obtener,
    async iniciar({ desde, velocidad, lazo }) {
      const estirado = await obtener(velocidad);
      const f = fuenteConLazo(ctx, estirado, { desde, v: velocidad, lazo, escalaTiempo: 1 / velocidad });
      f.fuente.connect(salida);
      f.arrancar();
      fuente = f;
      this.posicion = f.posicion;
    },
    posicion: () => 0,
    detener: () => fuente?.fuente.stop(),
    cerrar: () => fuente?.fuente.stop(),
  };
}

/** Tone.GrainPlayer: usa el contexto propio de Tone y sale directo a su destino (no se puede espiar con el tap). */
async function crearTone(_ctx, _salida, { buffer }) {
  await import("/lib/tone/build/Tone.js"); // UMD: define globalThis.Tone
  const Tone = globalThis.Tone;
  await Tone.start();
  const jugador = new Tone.GrainPlayer(new Tone.ToneAudioBuffer(buffer)).toDestination();
  let anclaje = { t0: 0, desde: 0, v: 1, lazo: null };
  const reloj = () => Tone.getContext().rawContext.currentTime;
  return {
    async iniciar({ desde, velocidad, lazo }) {
      jugador.playbackRate = velocidad;
      jugador.loop = Boolean(lazo);
      if (lazo) {
        jugador.loopStart = lazo.a;
        jugador.loopEnd = lazo.b;
      }
      anclaje = { t0: reloj(), desde, v: velocidad, lazo };
      jugador.start(undefined, desde);
    },
    posicion() {
      const { t0, desde, v, lazo } = anclaje;
      return posicionAnclada({ currentTime: reloj() }, { t0, desde, v, lazo })();
    },
    detener: () => jugador.stop(),
    cerrar: () => jugador.dispose(),
  };
}

export const CANDIDATOS = {
  nativo: { nombre: "<audio> nativo (preservesPitch)", licencia: "sin librería", crear: crearNativo },
  signalsmith: { nombre: "signalsmith-stretch 1.3.2 (WASM)", licencia: "MIT", crear: crearSignalsmith },
  soundtouch: { nombre: "@soundtouchjs/audio-worklet 2.1.1", licencia: "MPL-2.0 (SoundTouch LGPL-2.1)", crear: crearSoundTouch },
  rubberband_r2: { nombre: "rubberband-wasm 3.3.0, motor R2, render en el navegador", licencia: "GPL-2.0", crear: crearRubberBand("r2") },
  rubberband_r3: { nombre: "rubberband-wasm 3.3.0, motor R3 (fino), render en el navegador", licencia: "GPL-2.0", crear: crearRubberBand("r3") },
  prerender: { nombre: "Plan B: pre-render con Rubber Band (ffmpeg) a 50/75 %", licencia: "GPL (en el worker)", crear: crearPreRender },
  tone: { nombre: "Tone.js 15.1.22 GrainPlayer", licencia: "MIT", crear: crearTone },
};
