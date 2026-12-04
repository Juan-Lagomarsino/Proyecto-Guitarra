// Worker clásico: estira un buffer entero con Rubber Band (WASM, modo offline). Adaptado del demo de rubberband-wasm.
importScripts("/lib/rubberband-wasm/dist/index.umd.min.js");

const OPCIONES = { r2: 0x00000000, r3: 0x20000000 }; // Offline + motor R2 (rápido) o R3 (fino)
let api = null;

async function iniciar() {
  const wasm = await WebAssembly.compileStreaming(fetch("/lib/rubberband-wasm/dist/rubberband.wasm"));
  api = await rubberband.RubberBandInterface.initialize(wasm);
}
const listo = iniciar();

onmessage = async ({ data }) => {
  await listo;
  const { canales, sampleRate, velocidad, motor } = data;
  const t0 = performance.now();
  const n = canales[0].length;
  const ratio = 1 / velocidad;
  const salida = canales.map(() => new Float32Array(Math.ceil(n * ratio)));
  const estado = api.rubberband_new(sampleRate, canales.length, OPCIONES[motor], 1, 1);
  api.rubberband_set_pitch_scale(estado, 1);
  api.rubberband_set_time_ratio(estado, ratio);
  const bloque = api.rubberband_get_samples_required(estado);
  const ptrCanales = api.malloc(canales.length * 4);
  const ptrDatos = canales.map((_, i) => {
    const p = api.malloc(bloque * 4);
    api.memWritePtr(ptrCanales + i * 4, p);
    return p;
  });
  api.rubberband_set_expected_input_duration(estado, n);

  const alimentar = (accion) => {
    for (let leido = 0; leido < n; ) {
      const cuantos = Math.min(bloque, n - leido);
      canales.forEach((c, i) => api.memWrite(ptrDatos[i], c.subarray(leido, leido + cuantos)));
      leido += cuantos;
      accion(cuantos, leido >= n);
    }
  };
  alimentar((cuantos, final) => api.rubberband_study(estado, ptrCanales, cuantos, final ? 1 : 0));

  let escritas = 0;
  const recuperar = (todo) => {
    for (;;) {
      const hay = api.rubberband_available(estado);
      if (hay < 1 || (!todo && hay < bloque)) break;
      const recibidas = api.rubberband_retrieve(estado, ptrCanales, Math.min(bloque, hay));
      ptrDatos.forEach((p, i) => {
        const trozo = api.memReadF32(p, recibidas);
        salida[i].set(trozo.subarray(0, Math.min(recibidas, salida[i].length - escritas)), escritas);
      });
      escritas += recibidas;
    }
  };
  alimentar((cuantos, final) => {
    api.rubberband_process(estado, ptrCanales, cuantos, final ? 1 : 0);
    recuperar(false);
  });
  recuperar(true);
  ptrDatos.forEach((p) => api.free(p));
  api.free(ptrCanales);
  api.rubberband_delete(estado);
  postMessage({ canales: salida, ms: performance.now() - t0, escritas }, salida.map((c) => c.buffer));
};
