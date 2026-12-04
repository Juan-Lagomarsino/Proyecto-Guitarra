import type { SongChartContent } from '../songs/types'
import type { ClickSink } from './clock'
import type { EventSink, SongEvent } from './songScheduler'
import { parseBarLength } from './timing'

export type BeatMode = 'click' | 'drums'
export type BeatKind = 'click' | 'kick' | 'snare' | 'hat'

/** Un golpe del metrónomo o la batería, en tiempo de canción. */
export interface BeatClickEvent extends SongEvent {
  kind: BeatKind
  /** True en el 1 del compás. */
  accent: boolean
}

/** Salida de batería: un ClickSink que además sabe tocar bombo, redoblante y hi-hat. */
export interface DrumSink extends ClickSink {
  drum(time: number, kind: Exclude<BeatKind, 'click'>, accent: boolean): void
}

interface Beat {
  t_s: number
  /** Posición dentro del compás, 0 = downbeat. */
  position: number
}

const MATCH_EPSILON = 1e-3

const barBeats = (chart: SongChartContent): number =>
  Math.max(1, Math.round(parseBarLength(chart.time_signature)))

function songEnd(chart: SongChartContent): number {
  return Math.max(0, ...chart.sections.map((s) => s.end_s))
}

/** Beats a BPM fijo: se usa cuando el chart no trae `beat_grid`. */
function beatsFromBpm(chart: SongChartContent, bar: number): Beat[] {
  if (!(chart.bpm > 0)) return []
  const interval = 60 / chart.bpm
  const end = songEnd(chart)
  const beats: Beat[] = []
  for (let i = 0; i * interval < end - 1e-9; i++) {
    beats.push({ t_s: i * interval, position: i % bar })
  }
  return beats
}

/** Beats de la grilla real; el compás se reinicia en cada downbeat detectado. */
function beatsFromGrid(
  beatTimes: readonly number[],
  downbeats: readonly number[],
  bar: number,
): Beat[] {
  const flags = downbeatFlags(beatTimes, downbeats)
  const firstDown = flags.indexOf(true)
  const anchorIndex = firstDown < 0 ? 0 : firstDown
  let position = (((0 - anchorIndex) % bar) + bar) % bar
  return beatTimes.map((t_s, i) => {
    if (firstDown >= 0 ? flags[i] : i === 0) position = 0
    else if (i > 0) position = (position + 1) % bar
    return { t_s, position }
  })
}

/** Marca qué beats son downbeat con dos punteros (ambas listas van ordenadas). */
function downbeatFlags(
  beatTimes: readonly number[],
  downbeats: readonly number[],
): boolean[] {
  let d = 0
  return beatTimes.map((t) => {
    while (d < downbeats.length && downbeats[d] < t - MATCH_EPSILON) d++
    return d < downbeats.length && Math.abs(downbeats[d] - t) < MATCH_EPSILON
  })
}

function beatsOf(chart: SongChartContent): Beat[] {
  const bar = barBeats(chart)
  const grid = chart.beat_grid
  return grid && grid.beats_s.length > 0
    ? beatsFromGrid(grid.beats_s, grid.downbeats_s ?? [], bar)
    : beatsFromBpm(chart, bar)
}

/** Patrón de compás: 4/4 bombo-redoblante-bombo-redoblante; 3/4 bombo-hat-redoblante. */
function drumVoice(position: number, bar: number): 'kick' | 'snare' | 'hat' {
  if (position === 0) return 'kick'
  if (bar === 3) return position === 2 ? 'snare' : 'hat'
  return position % 2 === 0 ? 'kick' : 'snare'
}

/**
 * Función pura chart -> eventos. Sigue la grilla de beats (o el BPM si no hay)
 * en segundos de canción: la velocidad la aplica el planificador, no esta función.
 */
export function generateBeatEvents(
  chart: SongChartContent,
  mode: BeatMode,
): BeatClickEvent[] {
  const bar = barBeats(chart)
  return beatsOf(chart).flatMap(({ t_s, position }): BeatClickEvent[] => {
    const accent = position === 0
    if (mode === 'click') return [{ t_s, kind: 'click', accent }]
    const voice = drumVoice(position, bar)
    const hat: BeatClickEvent = { t_s, kind: 'hat', accent }
    return voice === 'hat' ? [hat] : [{ t_s, kind: voice, accent }, hat]
  })
}

/** Sink del metrónomo/batería sobre el `ClickSink` de la Fase 1 (o un `DrumSink`). */
export function createBeatClickSink(audio: ClickSink | DrumSink): {
  sink: EventSink<BeatClickEvent>
  cancel: () => void
} {
  const drum = 'drum' in audio ? audio.drum.bind(audio) : null
  return {
    sink(event, when) {
      if (event.kind === 'click') return audio.click(when, event.accent)
      if (drum) return drum(when, event.kind, event.accent)
      // Sin batería: el bombo hace de clic y el resto no suena.
      if (event.kind === 'kick') audio.click(when, event.accent)
    },
    cancel: () => audio.cancel(),
  }
}
