// Graba lo que sale por la cadena (canales mezclados a mono) junto con el frame de contexto del primer bloque.
class Tap extends AudioWorkletProcessor {
  constructor(opciones) {
    super();
    this.muestras = new Float32Array(Math.ceil(opciones.processorOptions.segundos * sampleRate));
    this.n = 0;
    this.frame0 = null;
    this.port.onmessage = ({ data }) => {
      if (data === "leer") {
        this.port.postMessage({ muestras: this.muestras.slice(0, this.n), frame0: this.frame0, sampleRate });
      }
      this.n = 0;
      this.frame0 = null;
    };
  }

  process(entradas, salidas) {
    const entrada = entradas[0];
    if (entrada.length === 0) return true;
    const largo = entrada[0].length;
    if (this.frame0 === null) this.frame0 = currentFrame;
    for (let i = 0; i < largo && this.n < this.muestras.length; i++, this.n++) {
      let s = 0;
      for (const canal of entrada) s += canal[i];
      this.muestras[this.n] = s / entrada.length;
    }
    for (let c = 0; c < salidas[0].length; c++) salidas[0][c].set(entrada[c] ?? entrada[0]);
    return true;
  }
}
registerProcessor("tap", Tap);
