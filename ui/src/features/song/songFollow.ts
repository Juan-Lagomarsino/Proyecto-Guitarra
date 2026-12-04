import type { Notation, NoteEvent } from '../../notation/types'
import { parseBarLength } from '../../playback/timing'
import type {
  ChartChord,
  ChartSection,
  SongChartContent,
} from '../../songs/types'
import { chordTonic } from './chartView'

/**
 * Lógica pura del "seguimiento": dada la posición que se OYE (segundos de canción)
 * y el chart que se ve, dice qué sección, qué acorde y qué golpe de la tab suenan.
 * No conoce el reloj ni React.
 */

type ChordShape = Pick<ChartChord, 'name' | 'shape'>

/** Beats por página de tab (ciclos completos de rasgueo, para que se lea bien). */
const PAGE_BEATS = 16
const BEAT_EPSILON = 1e-6
const SKIPPED = 'x'
const MUTED_STRING = '-'
const STRING_COUNT = 6

/** Posición en beats (el primer beat de la grilla es 0); sin grilla, por bpm. */
export function beatPosition(chart: SongChartContent, t_s: number): number {
  const beats = chart.beat_grid?.beats_s
  if (!beats) return (t_s * chart.bpm) / 60
  let lo = 0
  let hi = beats.length - 1
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1
    if (beats[mid] <= t_s) lo = mid
    else hi = mid - 1
  }
  const index = Math.min(lo, beats.length - 2)
  const [start, end] = [beats[index], beats[index + 1]]
  return index + (t_s - start) / (end - start)
}

export function sectionAt(
  chart: SongChartContent,
  t_s: number,
): ChartSection | null {
  return chart.sections.find((s) => t_s >= s.start_s && t_s < s.end_s) ?? null
}

/** Índice (en `section.chords`) del acorde vigente, o null fuera de la sección. */
export function chordIndexAt(
  section: ChartSection,
  t_s: number,
): number | null {
  if (t_s < section.start_s || t_s >= section.end_s) return null
  const chords = section.chords ?? []
  let found: number | null = null
  for (let i = 0; i < chords.length && chords[i].t_s <= t_s; i++) found = i
  return found
}

// --- tab --------------------------------------------------------------

export interface TabHit {
  /** Beat dentro de la página. */
  t: number
  /** Índice del primer evento del golpe en `notation.events`. */
  index: number
}

export interface TabPage {
  notation: Notation
  hits: TabHit[]
}

export interface SectionTab {
  /** Beat de la grilla donde arranca la tab (el primer acorde de la sección). */
  origin: number
  pageBeats: number
  pages: TabPage[]
}

interface Hit {
  beat: number
  dur: number
  chord: ChartChord
}

/** Eventos de una cuerda por golpe: de la 6 a la 1; silenciadas no suenan. */
function chordEvents(chord: ChordShape, t: number, dur: number): NoteEvent[] {
  return chord.shape.flatMap((fret, index) =>
    fret === SKIPPED
      ? []
      : [{ t, dur, string: STRING_COUNT - index, fret: fret as number }],
  )
}

function distinctChords(chords: ChartChord[]): ChartChord[] {
  return chords.filter(
    (chord, i) =>
      i === 0 ||
      chords[i - 1].name !== chord.name ||
      chords[i - 1].shape.join() !== chord.shape.join(),
  )
}

function chordAtBeat(
  chords: { beat: number; chord: ChartChord }[],
  beat: number,
): ChartChord {
  let found = chords[0].chord
  for (const entry of chords) {
    if (entry.beat <= beat + BEAT_EPSILON) found = entry.chord
  }
  return found
}

function strumHits(
  chords: { beat: number; chord: ChartChord }[],
  pattern: string,
  cycle: number,
  total: number,
): Hit[] {
  const cell = cycle / pattern.length
  const hits: Hit[] = []
  for (let start = 0; start < total - BEAT_EPSILON; start += cycle) {
    for (const [k, mark] of [...pattern].entries()) {
      const beat = start + k * cell
      if (mark === MUTED_STRING || beat >= total - BEAT_EPSILON) continue
      hits.push({ beat, dur: cell, chord: chordAtBeat(chords, beat) })
    }
  }
  return hits
}

function changeHits(
  chords: { beat: number; chord: ChartChord }[],
  total: number,
): Hit[] {
  return chords
    .filter(({ beat }) => beat < total - BEAT_EPSILON)
    .map(({ beat, chord }, i, list) => ({
      beat,
      dur: (list[i + 1]?.beat ?? total) - beat,
      chord,
    }))
}

function pageOf(hits: Hit[], page: number, pageBeats: number): TabPage {
  const events: NoteEvent[] = []
  const pageHits: TabHit[] = []
  for (const { beat, dur, chord } of hits) {
    if (Math.floor(beat / pageBeats + BEAT_EPSILON) !== page) continue
    const t = Math.round((beat - page * pageBeats) * 1000) / 1000
    pageHits.push({ t, index: events.length })
    events.push(...chordEvents(chord, t, dur))
  }
  return { notation: { bpm: 0, events }, hits: pageHits }
}

/**
 * Tab de una sección: el rasgueo de la sección sobre su progresión, en páginas
 * de ciclos completos. null si la sección no tiene acordes.
 */
export function buildSectionTab(
  chart: SongChartContent,
  section: ChartSection,
): SectionTab | null {
  const chords = distinctChords(section.chords ?? [])
  if (chords.length === 0) return null
  const origin = beatPosition(chart, chords[0].t_s)
  const total = beatPosition(chart, section.end_s) - origin
  const timeline = chords.map((chord) => ({
    beat: beatPosition(chart, chord.t_s) - origin,
    chord,
  }))
  const barBeats = parseBarLength(chart.time_signature)
  const cycle = section.strum?.beats_per_cycle || barBeats
  const pageBeats = cycle * Math.max(1, Math.floor(PAGE_BEATS / cycle))
  const hits = section.strum
    ? strumHits(timeline, section.strum.pattern, cycle, total)
    : changeHits(timeline, total)
  const count = Math.max(1, Math.ceil(total / pageBeats - BEAT_EPSILON))
  const pages = Array.from({ length: count }, (_, page) => {
    const built = pageOf(hits, page, pageBeats)
    return {
      ...built,
      notation: {
        ...built.notation,
        bpm: chart.bpm,
        time_signature: chart.time_signature,
      },
    }
  })
  return { origin, pageBeats, pages }
}

export interface TabCursor {
  page: number
  /** Índice en `notation.events` de la página, o null si no suena ningún golpe. */
  index: number | null
}

/** Qué golpe de qué página suena en `t_s`; el golpe se sostiene hasta el siguiente. */
export function tabCursor(
  tab: SectionTab,
  chart: SongChartContent,
  section: ChartSection,
  t_s: number,
): TabCursor {
  if (t_s < section.start_s || t_s >= section.end_s) {
    return { page: 0, index: null }
  }
  const rel = beatPosition(chart, t_s) - tab.origin
  if (rel < -BEAT_EPSILON) return { page: 0, index: null }
  const page = Math.min(
    Math.floor(rel / tab.pageBeats + BEAT_EPSILON),
    tab.pages.length - 1,
  )
  const local = rel - page * tab.pageBeats
  const hits = tab.pages[page].hits
  let index: number | null = null
  for (const hit of hits) {
    if (hit.t <= local + BEAT_EPSILON) index = hit.index
  }
  return { page, index }
}

// --- mástil -----------------------------------------------------------

/** El mástil muestra la forma del acorde; con capo la forma se lee desde el capo. */
export function chordNotation(chord: ChordShape, capo: number): Notation {
  return {
    bpm: 60,
    events: chordEvents(chord, 0, 1),
    tonic: capo > 0 ? null : (chordTonic(chord.name) ?? null),
  }
}
