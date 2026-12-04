import type { SongChartContent } from '../songs/types'

const DEFAULT_BEATS_PER_BAR = 4
const DOWNBEAT_TOLERANCE_S = 0.01

export function beatsPerBar(timeSignature: string | undefined): number {
  const numerator = Number.parseInt(timeSignature?.split('/')[0] ?? '', 10)
  return numerator > 0 ? numerator : DEFAULT_BEATS_PER_BAR
}

/** Índice del último elemento <= value, o -1. */
function lastAtOrBefore(items: readonly number[], value: number): number {
  let lo = 0
  let hi = items.length - 1
  let found = -1
  while (lo <= hi) {
    const mid = (lo + hi) >> 1
    if (items[mid] <= value) {
      found = mid
      lo = mid + 1
    } else {
      hi = mid - 1
    }
  }
  return found
}

/**
 * Línea de tiempo en beats: la posición 0 es el primer beat de la grilla y cada
 * entero, el siguiente. Convierte entre posición en beats (fraccionaria) y
 * segundos de canción, interpolando entre beats reales (respeta cambios de
 * tempo) y extrapolando con el intervalo del borde fuera de la grilla.
 */
export class BeatTimeline {
  readonly beatsPerBar: number
  private readonly beats: readonly number[]
  private readonly downbeatIndexes: readonly number[]

  constructor(chart: SongChartContent) {
    this.beatsPerBar = beatsPerBar(chart.time_signature)
    const grid = chart.beat_grid
    this.beats = grid?.beats_s ?? this.fixedTempoBeats(chart.bpm)
    this.downbeatIndexes = grid
      ? this.indexesOfDownbeats(grid.downbeats_s ?? [])
      : [0]
  }

  /** Grilla mínima de bpm fijo: solo hacen falta dos puntos para extrapolar. */
  private fixedTempoBeats(bpm: number): number[] {
    const interval = bpm > 0 ? 60 / bpm : 0.5
    return [0, interval]
  }

  private indexesOfDownbeats(downbeats: readonly number[]): number[] {
    const indexes = downbeats
      .map((t) => this.nearestBeatIndex(t))
      .filter((index, i, all) => index >= 0 && all.indexOf(index) === i)
    return indexes.length > 0 ? indexes : [0]
  }

  private nearestBeatIndex(t: number): number {
    const pos = this.timeToBeat(t)
    const index = Math.round(pos)
    return Math.abs(this.beatToTime(index) - t) <= DOWNBEAT_TOLERANCE_S
      ? index
      : -1
  }

  beatToTime(pos: number): number {
    const { beats } = this
    const last = beats.length - 1
    if (pos <= 0) return beats[0] + pos * (beats[1] - beats[0])
    if (pos >= last)
      return beats[last] + (pos - last) * (beats[last] - beats[last - 1])
    const index = Math.floor(pos)
    return beats[index] + (pos - index) * (beats[index + 1] - beats[index])
  }

  timeToBeat(t: number): number {
    const { beats } = this
    const last = beats.length - 1
    if (t <= beats[0]) return (t - beats[0]) / (beats[1] - beats[0])
    if (t >= beats[last]) {
      return last + (t - beats[last]) / (beats[last] - beats[last - 1])
    }
    const index = lastAtOrBefore(beats, t)
    return index + (t - beats[index]) / (beats[index + 1] - beats[index])
  }

  /** Posición (0-based) del beat entero `index` dentro de su compás. */
  beatInBar(index: number): number {
    const found = lastAtOrBefore(this.downbeatIndexes, index)
    const downbeat = this.downbeatIndexes[Math.max(found, 0)]
    const offset = (index - downbeat) % this.beatsPerBar
    return (offset + this.beatsPerBar) % this.beatsPerBar
  }

  /** Beat entero donde empieza el compás que contiene a `index`. */
  barStart(index: number): number {
    return index - this.beatInBar(index)
  }
}
