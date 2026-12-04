// Arnés de la fuente real (F3-T06): conduce signalsmithStretcher + audioSource con un transporte real
// sobre una pista de clics cada 1 s, y devuelve lo grabado y los sondeos. Se empaqueta con medir-fuente.mjs.
import { createAudioSource } from "../../../ui/src/playback/audioSource";
import { createSignalsmithStretcher } from "../../../ui/src/playback/signalsmithStretcher";
import { createSongTransport } from "../../../ui/src/playback/songTransport";
import type { Clock } from "../../../ui/src/playback/clock";
import type { Stretcher } from "../../../ui/src/playback/stretcher";
import type { SongChartContent } from "../../../ui/src/songs/types";

const TAP = `class Tap extends AudioWorkletProcessor {
  constructor(o) { super(); this.m = new Float32Array(Math.ceil(o.processorOptions.segundos * sampleRate)); this.n = 0; this.f0 = null;
    this.port.onmessage = () => this.port.postMessage({ m: this.m.slice(0, this.n), f0: this.f0, sr: sampleRate }); }
  process(i, o) { const e = i[0]; if (!e.length) return true; if (this.f0 === null) this.f0 = currentFrame;
    for (let k = 0; k < e[0].length && this.n < this.m.length; k++, this.n++) { let s = 0; for (const c of e) s += c[k]; this.m[this.n] = s / e.length; }
    for (let c = 0; c < o[0].length; c++) o[0][c].set(e[c] ?? e[0]); return true; } }
registerProcessor("tap", Tap);`;

const DURACION = 60;
const aBase64 = (f32: Float32Array) => {
  const bytes = new Uint8Array(f32.buffer, f32.byteOffset, f32.byteLength);
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(s);
};

function pistaDeClics(ctx: AudioContext): AudioBuffer {
  const buffer = ctx.createBuffer(2, Math.ceil(DURACION * ctx.sampleRate), ctx.sampleRate);
  const largo = Math.round(0.004 * ctx.sampleRate);
  for (let c = 0; c < 2; c++) {
    const x = buffer.getChannelData(c);
    for (let seg = 1; seg < DURACION; seg++) {
      const inicio = Math.round(seg * ctx.sampleRate);
      for (let i = 0; i < largo; i++) x[inicio + i] = 0.9 * Math.sin((2 * Math.PI * 1000 * i) / ctx.sampleRate) * (1 - i / largo);
    }
  }
  return buffer;
}

const chart = { instrument: "electric", bpm: 120, time_signature: "4/4", sections: [{ id: "a", name: "a", start_s: 0, end_s: DURACION, order: 0, chord_source: "detected", chords: [] }] } as unknown as SongChartContent;
const dormir = (ms: number) => new Promise((r) => setTimeout(r, ms));

interface Pedido {
  velocidad: number;
  desde: number;
  segundos: number;
  loop?: [number, number];
  /** Audio real (decodeAudioData) en lugar de la pista de clics; con `loop` devuelve el tramo del lazo. */
  url?: string;
}

async function audioReal(ctx: AudioContext, url: string): Promise<AudioBuffer> {
  return ctx.decodeAudioData(await (await fetch(url)).arrayBuffer());
}

(window as unknown as { medirFuente: unknown }).medirFuente = async ({ velocidad, desde, segundos, loop, url }: Pedido) => {
  const ctx = new AudioContext({ sampleRate: 44100, latencyHint: "interactive" });
  await ctx.resume();
  await ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([TAP], { type: "text/javascript" })));
  const tap = new AudioWorkletNode(ctx, "tap", { processorOptions: { segundos: segundos + 3 }, outputChannelCount: [2] });
  tap.connect(ctx.destination);
  const clock: Clock = {
    now: () => ctx.currentTime,
    every: (fn, ms) => {
      const id = setInterval(fn, ms);
      return () => clearInterval(id);
    },
    onFrame: (fn) => {
      const id = setInterval(fn, 25);
      return () => clearInterval(id);
    },
  };
  const real = await createSignalsmithStretcher(ctx, tap);
  let programaciones = 0;
  const stretcher: Stretcher = {
    load: (b) => real.load(b),
    schedule: (p) => {
      programaciones++;
      real.schedule(p);
    },
    position_s: () => real.position_s(),
    stop: () => real.stop(),
    dispose: () => real.dispose(),
  };
  const transport = createSongTransport(clock, chart, { duration: DURACION });
  const source = createAudioSource({ transport, clock, stretcher, load: async () => (url ? audioReal(ctx, url) : pistaDeClics(ctx)) });
  await source.load();
  transport.setSpeed(velocidad);
  transport.seek(desde);
  if (loop) transport.setLoop(loop[0], loop[1]);
  await dormir(100);
  const sondeos: number[][] = [];
  const base = programaciones;
  transport.play();
  const t = setInterval(() => sondeos.push([ctx.currentTime, transport.position(), stretcher.position_s()]), 10);
  await dormir(segundos * 1000);
  clearInterval(t);
  let original: string | null = null;
  let originalDesde = 0;
  if (url && loop) {
    const buffer = await audioReal(ctx, url);
    originalDesde = Math.max(0, loop[0] - 1);
    const a = Math.round(originalDesde * ctx.sampleRate);
    const b = Math.min(buffer.length, Math.round((loop[1] + 1) * ctx.sampleRate));
    const mono = new Float32Array(b - a);
    for (let c = 0; c < buffer.numberOfChannels; c++) {
      const x = buffer.getChannelData(c);
      for (let i = 0; i < mono.length; i++) mono[i] += x[a + i] / buffer.numberOfChannels;
    }
    original = aBase64(mono);
  }
  const grabado = await new Promise<{ m: Float32Array; f0: number; sr: number }>((ok) => {
    tap.port.onmessage = ({ data }) => ok(data);
    tap.port.postMessage("leer");
  });
  const resultado = {
    muestras: aBase64(grabado.m),
    frame0: grabado.f0,
    sampleRate: grabado.sr,
    sondeos,
    original,
    originalDesde,
    programaciones: programaciones - base,
    outputLatency: ctx.outputLatency,
    baseLatency: ctx.baseLatency,
  };
  transport.pause();
  source.dispose();
  transport.dispose();
  await ctx.close();
  return resultado;
};
