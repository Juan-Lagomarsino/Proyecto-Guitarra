// Análisis de las grabaciones del arnés (funciones puras). Spike F3-T01.

export const decodificar = (base64) => {
  const bytes = Buffer.from(base64, "base64");
  return new Float32Array(bytes.buffer, bytes.byteOffset, bytes.byteLength / 4);
};

const media = (v) => v.reduce((a, b) => a + b, 0) / v.length;
const mediana = (v) => [...v].sort((a, b) => a - b)[Math.floor(v.length / 2)];
const desviacion = (v) => Math.sqrt(media(v.map((x) => (x - media(v)) ** 2)));
const db = (razon) => 20 * Math.log10(razon);

/** Instantes (segundos de contexto) de los picos de clic en la salida grabada. */
export function detectarClics({ muestras, sampleRate, frame0 }) {
  const x = decodificar(muestras);
  const maximo = x.reduce((m, v) => Math.max(m, Math.abs(v)), 0);
  const umbral = 0.25 * maximo;
  const instantes = [];
  const refractario = 0.25 * sampleRate;
  for (let i = 0; i < x.length; i++) {
    if (Math.abs(x[i]) < umbral) continue;
    let pico = i;
    for (let j = i; j < Math.min(x.length, i + 0.02 * sampleRate); j++) if (Math.abs(x[j]) > Math.abs(x[pico])) pico = j;
    instantes.push((frame0 + pico) / sampleRate);
    i = pico + refractario;
  }
  return instantes;
}

function ajusteLineal(puntos) {
  const mx = media(puntos.map((p) => p[0]));
  const my = media(puntos.map((p) => p[1]));
  const pendiente = puntos.reduce((s, [x, y]) => s + (x - mx) * (y - my), 0) / puntos.reduce((s, [x]) => s + (x - mx) ** 2, 0);
  return (t) => my + pendiente * (t - mx);
}

/** Error entre la posición que informa el motor y la que se oye (clics cada 1 s de canción, sin lazo). */
export function errorDePosicion(grabacion, { desde }) {
  const clics = detectarClics(grabacion);
  const estable = grabacion.sondeos.filter(([, p]) => p > desde + 0.3);
  const posicion = ajusteLineal(estable);
  const errores = clics.map((t) => {
    const informada = posicion(t);
    return (informada - (Math.round(informada) + 0.001)) * 1000; // el pico del clic cae 1 ms después del segundo
  });
  const offset = media(errores);
  return {
    clics: errores.length,
    offsetMs: +offset.toFixed(1),
    desvioMs: +desviacion(errores).toFixed(1),
    maxAbsMs: +Math.max(...errores.map(Math.abs)).toFixed(1),
    maxAbsTrasOffsetMs: +Math.max(...errores.map((e) => Math.abs(e - offset))).toFixed(1),
  };
}

/** Lazo con clics: todos los intervalos entre clics deben valer 1/velocidad, también el que cruza el empalme. */
export function empalmeDelLazo(grabacion, { velocidad }) {
  const clics = detectarClics(grabacion);
  const esperado = 1 / velocidad;
  const intervalos = clics.slice(1).map((t, i) => t - clics[i]);
  const desvios = intervalos.map((d) => (d - esperado) * 1000);
  return {
    clics: clics.length,
    intervalos: intervalos.map((d) => +d.toFixed(3)),
    maxDesvioMs: +Math.max(...desvios.map(Math.abs)).toFixed(1),
    sobrantes: intervalos.filter((d) => d < esperado * 0.6).length,
    faltantes: intervalos.filter((d) => d > esperado * 1.4).length,
  };
}

/** Seno de 440 Hz en lazo: busca saltos de fase (clic) y caídas de nivel (hueco) respecto de la línea base. */
export function calidadDeSeno({ muestras, sampleRate }) {
  const x = decodificar(muestras);
  const activo = x.findIndex((v) => Math.abs(v) > 0.05);
  let fin = x.length - 1;
  while (fin > 0 && Math.abs(x[fin]) < 0.05) fin--;
  const desde = activo + Math.round(0.6 * sampleRate);
  const hasta = fin - Math.round(0.15 * sampleRate);
  const k = 2 * Math.cos((2 * Math.PI * 440) / sampleRate);
  const bloque = Math.round(0.001 * sampleRate);
  const residuos = [];
  const niveles = [];
  for (let i = desde; i + 2 * bloque < hasta; i += bloque) {
    let r = 0;
    let e = 0;
    for (let j = i; j < i + bloque; j++) {
      r = Math.max(r, Math.abs(x[j] - k * x[j - 1] + x[j - 2]));
      e += x[j] * x[j];
    }
    residuos.push(r);
    niveles.push(Math.sqrt(e / bloque));
  }
  const nivelBase = mediana(niveles);
  const ventana = 3; // 3 ms para promediar el nivel
  const nivelesSuaves = niveles.slice(0, -ventana).map((_, i) => media(niveles.slice(i, i + ventana)));
  return {
    picoClicDb: +db(Math.max(...residuos) / Math.max(mediana(residuos), 1e-9)).toFixed(1),
    caidaMaxDb: +db(Math.min(...nivelesSuaves) / nivelBase).toFixed(1),
    segundos: +((hasta - desde) / sampleRate).toFixed(1),
  };
}
