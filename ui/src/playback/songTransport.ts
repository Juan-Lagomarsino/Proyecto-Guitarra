import type { Clock } from './clock'
import type { ChartChord, ChartSection, SongChartContent } from '../songs/types'

export const MIN_SPEED = 0.5
export const MAX_SPEED = 1
const FRAME_MS = 25
const EPSILON = 1e-9
const DEFAULT_BEATS_PER_BAR = 4

export interface LoopRange {
  a: number
  b: number
}

export interface TransportState {
  playing: boolean
  speed: number
  position: number
  duration: number
  loop: LoopRange | null
}

export type TransportEvent =
  | { type: 'play' }
  | { type: 'pause' }
  | { type: 'seek'; position: number }
  | { type: 'speed'; speed: number }
  | { type: 'loopchange'; loop: LoopRange | null }
  /** El transporte pasó de `from` (=B) a `to` (=A): las fuentes deben re-sincronizar. */
  | { type: 'loop'; from: number; to: number }
  | { type: 'end' }

export interface CurrentChord {
  sectionIndex: number
  chordIndex: number
  chord: ChartChord
}

export interface CurrentBeat {
  index: number
  isDownbeat: boolean
}

export interface NowPlaying {
  position: number
  sectionIndex: number | null
  chord: CurrentChord | null
  beat: CurrentBeat | null
}

export interface TransportOptions {
  /** Duración en segundos; por defecto, el `end_s` más grande de las secciones. */
  duration?: number
}

export interface SongTransport {
  play(): void
  pause(): void
  seek(seconds: number): void
  setSpeed(speed: number): void
  setLoop(a: number, b: number): void
  loopSection(sectionId: string): void
  clearLoop(): void
  /** Posición actual en segundos de canción. */
  position(): number
  state(): TransportState
  subscribe(listener: (event: TransportEvent) => void): () => void
  sectionIndexAt(t: number): number | null
  chordAt(t: number): CurrentChord | null
  beatAt(t: number): CurrentBeat | null
  current(): NowPlaying
  dispose(): void
}

/** Índice del último elemento con `valueOf(item) <= t`, o -1 (búsqueda binaria). */
function lastIndexAtOrBefore<T>(
  items: readonly T[],
  t: number,
  valueOf: (item: T) => number,
): number {
  let lo = 0
  let hi = items.length - 1
  let found = -1
  while (lo <= hi) {
    const mid = (lo + hi) >> 1
    if (valueOf(items[mid]) <= t) {
      found = mid
      lo = mid + 1
    } else {
      hi = mid - 1
    }
  }
  return found
}

function beatsPerBar(timeSignature: string | undefined): number {
  const numerator = Number.parseInt(timeSignature?.split('/')[0] ?? '', 10)
  return numerator > 0 ? numerator : DEFAULT_BEATS_PER_BAR
}

function requireFinite(value: number, what: string): void {
  if (!Number.isFinite(value))
    throw new RangeError(`${what} inválido: ${value}`)
}

const clamp = (value: number, min: number, max: number) =>
  Math.min(max, Math.max(min, value))

/** Consultas de "qué suena" sobre el chart: puras, sin reloj. */
class ChartLookup {
  private readonly sections: ChartSection[]
  private readonly beats: readonly number[] | null
  private readonly downbeats: readonly number[]
  private readonly bpm: number
  private readonly barBeats: number

  constructor(chart: SongChartContent) {
    this.sections = [...chart.sections].sort((x, y) => x.start_s - y.start_s)
    this.beats = chart.beat_grid?.beats_s ?? null
    this.downbeats = chart.beat_grid?.downbeats_s ?? []
    this.bpm = chart.bpm
    this.barBeats = beatsPerBar(chart.time_signature)
  }

  get sectionList(): readonly ChartSection[] {
    return this.sections
  }

  get end(): number {
    const sectionEnds = this.sections.map((s) => s.end_s)
    if (sectionEnds.length > 0) return Math.max(...sectionEnds)
    return this.beats?.at(-1) ?? 0
  }

  sectionIndexAt(t: number): number | null {
    const index = lastIndexAtOrBefore(this.sections, t, (s) => s.start_s)
    if (index < 0) return null
    const isLast = index === this.sections.length - 1
    const { end_s } = this.sections[index]
    return t < end_s || (isLast && t <= end_s) ? index : null
  }

  chordAt(t: number): CurrentChord | null {
    const sectionIndex = this.sectionIndexAt(t)
    if (sectionIndex === null) return null
    const chords = this.sections[sectionIndex].chords ?? []
    const chordIndex = lastIndexAtOrBefore(chords, t, (c) => c.t_s)
    return chordIndex < 0
      ? null
      : { sectionIndex, chordIndex, chord: chords[chordIndex] }
  }

  /** Después del último beat + un intervalo medio ya no hay beat (outro). */
  beatAt(t: number): CurrentBeat | null {
    return this.beats ? this.beatFromGrid(this.beats, t) : this.beatFromBpm(t)
  }

  private beatFromGrid(
    beats: readonly number[],
    t: number,
  ): CurrentBeat | null {
    const index = lastIndexAtOrBefore(beats, t, (b) => b)
    if (index < 0) return null
    const meanInterval =
      (beats[beats.length - 1] - beats[0]) / (beats.length - 1)
    if (t > beats[beats.length - 1] + meanInterval) return null
    const at = beats[index]
    const d = lastIndexAtOrBefore(this.downbeats, at + 1e-6, (b) => b)
    const isDownbeat = d >= 0 && Math.abs(this.downbeats[d] - at) < 1e-6
    return { index, isDownbeat }
  }

  private beatFromBpm(t: number): CurrentBeat | null {
    if (!(this.bpm > 0) || t < 0) return null
    const index = Math.floor((t * this.bpm) / 60 + EPSILON)
    return { index, isDownbeat: index % this.barBeats === 0 }
  }
}

/**
 * Transporte en tiempo de canción. La posición se calcula del reloj inyectado:
 * `anchorSong + (now - anchorClock) * speed`; cada cambio (velocidad, seek, pausa)
 * re-ancla primero, así no hay saltos.
 */
export function createSongTransport(
  clock: Clock,
  chart: SongChartContent,
  options: TransportOptions = {},
): SongTransport {
  const lookup = new ChartLookup(chart)
  const duration = options.duration ?? lookup.end
  const listeners = new Set<(event: TransportEvent) => void>()
  let playing = false
  let speed = MAX_SPEED
  let loop: LoopRange | null = null
  let anchorClock = clock.now()
  let anchorSong = 0
  let stopTicking: (() => void) | null = null

  const emit = (event: TransportEvent) =>
    [...listeners].forEach((l) => l(event))

  const reanchor = (song: number) => {
    anchorClock = clock.now()
    anchorSong = song
  }

  const stopClock = () => {
    stopTicking?.()
    stopTicking = null
  }

  /** Avanza el ancla según el reloj: da las vueltas del loop o termina la canción. */
  function settle(): void {
    if (!playing) return
    let raw = anchorSong + (clock.now() - anchorClock) * speed
    let wrapped: LoopRange | null = null
    if (loop && raw >= loop.b - EPSILON) {
      const length = loop.b - loop.a
      raw -= Math.floor((raw - loop.a + EPSILON) / length) * length
      wrapped = loop
    } else if (!loop && raw >= duration - EPSILON) {
      playing = false
      stopClock()
      anchorSong = duration
      emit({ type: 'end' })
      return
    }
    reanchor(raw)
    // Un solo evento aunque se hayan salteado varias vueltas (seek lejano, reloj atrasado).
    if (wrapped) emit({ type: 'loop', from: wrapped.b, to: wrapped.a })
  }

  const position = (): number => {
    settle()
    return anchorSong + (playing ? (clock.now() - anchorClock) * speed : 0)
  }

  const setPosition = (song: number) => {
    reanchor(clamp(song, 0, duration))
  }

  return {
    play() {
      if (playing || !(duration > 0)) return
      const atEnd = anchorSong >= duration - EPSILON
      reanchor(atEnd ? (loop?.a ?? 0) : anchorSong)
      playing = true
      stopTicking ??= clock.every(settle, FRAME_MS)
      emit({ type: 'play' })
    },
    pause() {
      if (!playing) return
      const at = position()
      if (!playing) return // terminó durante settle()
      playing = false
      stopClock()
      anchorSong = at
      emit({ type: 'pause' })
    },
    seek(seconds) {
      requireFinite(seconds, 'seek')
      setPosition(seconds)
      emit({ type: 'seek', position: anchorSong })
    },
    setSpeed(value) {
      requireFinite(value, 'velocidad')
      const at = position()
      speed = clamp(value, MIN_SPEED, MAX_SPEED)
      reanchor(at)
      emit({ type: 'speed', speed })
    },
    setLoop(a, b) {
      requireFinite(a, 'loop A')
      requireFinite(b, 'loop B')
      const range = { a: clamp(a, 0, duration), b: clamp(b, 0, duration) }
      if (!(range.b > range.a)) throw new RangeError('El loop necesita A < B')
      const at = position()
      loop = range
      if (at >= range.b) {
        setPosition(range.a)
        emit({ type: 'seek', position: range.a })
      }
      emit({ type: 'loopchange', loop })
    },
    loopSection(sectionId) {
      const target = lookup.sectionList.find((s) => s.id === sectionId)
      if (!target) throw new RangeError(`Sección inexistente: ${sectionId}`)
      this.setLoop(target.start_s, target.end_s)
    },
    clearLoop() {
      position() // asienta primero: no pierde una vuelta pendiente
      loop = null
      emit({ type: 'loopchange', loop: null })
    },
    position,
    state: () => ({ playing, speed, position: position(), duration, loop }),
    subscribe(listener) {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    sectionIndexAt: (t) => lookup.sectionIndexAt(t),
    chordAt: (t) => lookup.chordAt(t),
    beatAt: (t) => lookup.beatAt(t),
    current() {
      const at = position()
      return {
        position: at,
        sectionIndex: lookup.sectionIndexAt(at),
        chord: lookup.chordAt(at),
        beat: lookup.beatAt(at),
      }
    },
    dispose() {
      stopClock()
      playing = false
      listeners.clear()
    },
  }
}
