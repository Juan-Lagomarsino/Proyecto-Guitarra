import type { BackingEvent, EventSink } from './types'

const MASTER_GAIN = 0.6
const STRUM_SPREAD_S = 0.012
const NOISE_SECONDS = 0.5
const MIN_GAIN = 0.0001
const RELEASE_S = 0.08
const CANCEL_FADE_S = 0.02

export interface BackingSinkOptions {
  /** Nodo de salida; por defecto, `ctx.destination`. */
  destination?: AudioNode
  /** Volumen general, 0..1. */
  volume?: number
}

const midiToHz = (note: number) => 440 * 2 ** ((note - 69) / 12)

/**
 * Backing sintetizado con Web Audio (sin samples: nada que licenciar).
 * Cada evento se agenda en `when` (reloj del AudioContext); las duraciones de
 * canción se estiran por 1/velocidad.
 */
class BackingVoices {
  private readonly out: GainNode
  private noise: AudioBuffer | null = null
  private readonly active = new Set<{
    source: OscillatorNode | AudioBufferSourceNode
    gain: GainNode
  }>()

  constructor(
    private readonly ctx: AudioContext,
    options: BackingSinkOptions,
  ) {
    this.out = ctx.createGain()
    this.out.gain.value = options.volume ?? MASTER_GAIN
    this.out.connect(options.destination ?? ctx.destination)
  }

  play(event: BackingEvent, when: number, speed: number): void {
    const start = Math.max(when, this.ctx.currentTime)
    const dur = event.dur_s / (speed > 0 ? speed : 1)
    switch (event.instrument) {
      case 'kick':
        return this.kick(start, event.velocity)
      case 'snare':
        return this.snare(start, event.velocity)
      case 'hat':
        return this.hat(start, event.velocity)
      case 'bass':
        return event.notes.forEach((n) =>
          this.bass(n, start, dur, event.velocity),
        )
      case 'chord':
        return event.notes.forEach((n, i) =>
          this.pluck(n, start + i * STRUM_SPREAD_S, dur, event.velocity),
        )
    }
  }

  /** Conecta `source -> ...chain -> gain(envolvente) -> salida` y libera los nodos al terminar. */
  private voice(
    source: OscillatorNode | AudioBufferSourceNode,
    chain: AudioNode[],
    gain: GainNode,
    start: number,
    stop: number,
  ): void {
    const nodes = [source, ...chain, gain]
    nodes.reduce((from, to) => {
      from.connect(to)
      return to
    })
    gain.connect(this.out)
    const entry = { source, gain }
    this.active.add(entry)
    source.onended = () => {
      this.active.delete(entry)
      nodes.forEach((n) => n.disconnect())
    }
    source.start(start)
    source.stop(stop)
  }

  /** Corta con un fade corto las voces agendadas que no terminaron. Sin nada pendiente no hace nada. */
  cancel(): void {
    const now = this.ctx.currentTime
    for (const { source, gain } of this.active) {
      gain.gain.cancelScheduledValues(now)
      gain.gain.setValueAtTime(gain.gain.value, now)
      gain.gain.linearRampToValueAtTime(0, now + CANCEL_FADE_S)
      try {
        source.stop(now + CANCEL_FADE_S)
      } catch {
        // ya había terminado
      }
    }
  }

  /** Corta todo y desconecta la salida: el sink no se usa más. */
  dispose(): void {
    this.cancel()
    this.active.clear()
    this.out.disconnect()
  }

  private envelope(
    start: number,
    peak: number,
    attack: number,
    end: number,
  ): GainNode {
    const gain = this.ctx.createGain()
    gain.gain.setValueAtTime(MIN_GAIN, start)
    gain.gain.linearRampToValueAtTime(peak, start + attack)
    gain.gain.exponentialRampToValueAtTime(MIN_GAIN, end)
    return gain
  }

  private oscillator(type: OscillatorType, hz: number): OscillatorNode {
    const osc = this.ctx.createOscillator()
    osc.type = type
    osc.frequency.value = hz
    return osc
  }

  private noiseSource(): AudioBufferSourceNode {
    if (!this.noise) {
      const length = Math.floor(this.ctx.sampleRate * NOISE_SECONDS)
      const buffer = this.ctx.createBuffer(1, length, this.ctx.sampleRate)
      const data = buffer.getChannelData(0)
      for (let i = 0; i < length; i++) data[i] = Math.random() * 2 - 1
      this.noise = buffer
    }
    const source = this.ctx.createBufferSource()
    source.buffer = this.noise
    source.loop = true
    return source
  }

  private filter(type: BiquadFilterType, hz: number): BiquadFilterNode {
    const filter = this.ctx.createBiquadFilter()
    filter.type = type
    filter.frequency.value = hz
    return filter
  }

  private kick(start: number, velocity: number): void {
    const end = start + 0.18
    const osc = this.oscillator('sine', 150)
    osc.frequency.setValueAtTime(150, start)
    osc.frequency.exponentialRampToValueAtTime(45, start + 0.12)
    this.voice(osc, [], this.envelope(start, velocity, 0.002, end), start, end)
  }

  private snare(start: number, velocity: number): void {
    const end = start + 0.16
    const noise = this.noiseSource()
    const gain = this.envelope(start, velocity * 0.7, 0.002, end)
    this.voice(noise, [this.filter('highpass', 1800)], gain, start, end)
    const body = this.oscillator('triangle', 185)
    this.voice(
      body,
      [],
      this.envelope(start, velocity * 0.4, 0.002, start + 0.1),
      start,
      start + 0.1,
    )
  }

  private hat(start: number, velocity: number): void {
    const end = start + 0.05
    const gain = this.envelope(start, velocity * 0.35, 0.001, end)
    this.voice(
      this.noiseSource(),
      [this.filter('highpass', 7000)],
      gain,
      start,
      end,
    )
  }

  private bass(
    note: number,
    start: number,
    dur: number,
    velocity: number,
  ): void {
    const end = start + dur + RELEASE_S
    const osc = this.oscillator('triangle', midiToHz(note))
    const gain = this.envelope(start, velocity, 0.01, end)
    this.voice(osc, [this.filter('lowpass', 600)], gain, start, end)
  }

  /** Cuerda pulsada: diente de sierra con filtro que cierra, caída exponencial. */
  private pluck(
    note: number,
    start: number,
    dur: number,
    velocity: number,
  ): void {
    const end = start + Math.max(dur, 0.15) + RELEASE_S
    const osc = this.oscillator('sawtooth', midiToHz(note))
    const lowpass = this.filter('lowpass', 2500)
    lowpass.frequency.setValueAtTime(2500, start)
    lowpass.frequency.exponentialRampToValueAtTime(500, end)
    const gain = this.envelope(start, velocity * 0.18, 0.004, end)
    this.voice(osc, [lowpass], gain, start, end)
  }
}

export interface BackingSink {
  sink: EventSink<BackingEvent>
  /** Para `createSongScheduler({ cancel })`: corta lo agendado y aún no terminado. */
  cancel: () => void
  /** Corta lo que suena y desconecta la salida; no usar el sink después. */
  dispose: () => void
}

export function createBackingSink(
  ctx: AudioContext,
  options: BackingSinkOptions = {},
): BackingSink {
  const voices = new BackingVoices(ctx, options)
  return {
    sink: (event, when, speed) => voices.play(event, when, speed),
    cancel: () => voices.cancel(),
    dispose: () => voices.dispose(),
  }
}
