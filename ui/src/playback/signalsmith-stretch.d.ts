/** Tipos mínimos de signalsmith-stretch 1.3.2 (el paquete no trae .d.ts). */
declare module 'signalsmith-stretch' {
  export interface StretchSchedule {
    /** Instante del AudioContext al que aplica el cambio. */
    output?: number
    active?: boolean
    /** Posición de entrada (segundos del buffer). */
    input?: number
    rate?: number
    semitones?: number
    loopStart?: number
    loopEnd?: number
  }

  export interface SignalsmithStretchNode extends AudioNode {
    addBuffers(channels: Float32Array[]): Promise<unknown>
    dropBuffers(): Promise<unknown>
    schedule(schedule: StretchSchedule): void
    stop(when?: number): void
    setUpdateInterval(
      seconds: number,
      callback?: (inputTime: number) => void,
    ): void
  }

  export default function SignalsmithStretch(
    context: BaseAudioContext,
    options?: unknown,
  ): Promise<SignalsmithStretchNode>
}
