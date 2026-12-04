import type { ChartChord, ChartSection, SongChartContent } from '../songs/types'
import { BeatTimeline } from './beatTimeline'
import type { BackingEvent, BackingInstrument, BackingOptions } from './types'
import { bassNotes, chordMidiNotes, fingerNote, type Finger } from './voicing'

const EPSILON = 1e-9
const DENSE_SLOTS_PER_BEAT = 2
const DRUM_DUR_S = 0.1
const UPSTROKE_STRINGS = 3
const BASS_RING_BEATS = 2

const VELOCITY = {
  kick: 0.9,
  snare: 0.8,
  hatDownbeat: 0.55,
  hat: 0.4,
  bassRoot: 0.85,
  bassFifth: 0.7,
  down: 0.75,
  up: 0.5,
  accentBoost: 0.2,
  arpeggioThumb: 0.7,
  arpeggioFinger: 0.55,
} as const

interface Segment {
  chord: ChartChord
  start: number
  end: number
}

interface SectionBeats {
  start: number
  end: number
  segments: Segment[]
}

interface Voicing {
  notes: number[]
  velocity: number
  /** Cuánto puede sonar la nota, en slots. */
  ringSlots: number
}

/** Cómo se tocan los acordes de una sección: un slot de `slotBeats` beats por paso. */
interface Comping {
  slotBeats: number
  voice(slot: number, chord: ChartChord): Voicing | null
}

const clamp01 = (value: number) => Math.min(1, Math.max(0, value))

function strumComping(
  pattern: string,
  accent: readonly number[],
  cycleBeats: number,
  capo: number,
): Comping {
  const slots = [...pattern]
  return {
    slotBeats: cycleBeats / slots.length,
    voice(slot, chord) {
      const index = slot % slots.length
      const stroke = slots[index]
      if (stroke === '-') return null
      const notes = chordMidiNotes(chord, capo)
      if (notes.length === 0) return null
      const accented = accent.includes(index)
      const base = stroke === 'D' ? VELOCITY.down : VELOCITY.up
      return {
        notes:
          stroke === 'D' ? notes : notes.slice(-UPSTROKE_STRINGS).reverse(),
        velocity: clamp01(base + (accented ? VELOCITY.accentBoost : 0)),
        ringSlots: 1,
      }
    },
  }
}

/** El arpegio reparte sus dedos a lo largo de un compás. */
function arpeggioComping(
  pattern: string,
  barBeats: number,
  capo: number,
): Comping {
  const fingers = pattern.split('-') as Finger[]
  return {
    slotBeats: barBeats / fingers.length,
    voice(slot, chord) {
      const finger = fingers[slot % fingers.length]
      const note = fingerNote(chord, finger, capo)
      if (note === null) return null
      return {
        notes: [note],
        velocity:
          finger === 'p' ? VELOCITY.arpeggioThumb : VELOCITY.arpeggioFinger,
        ringSlots: 2,
      }
    },
  }
}

function compingFor(
  chart: SongChartContent,
  section: ChartSection,
  barBeats: number,
): Comping {
  const capo = chart.capo ?? 0
  if (chart.instrument === 'classical' && section.arpeggio) {
    return arpeggioComping(section.arpeggio.pattern, barBeats, capo)
  }
  if (section.strum) {
    const { pattern, accent, beats_per_cycle } = section.strum
    return strumComping(
      pattern,
      accent ?? [],
      beats_per_cycle ?? barBeats,
      capo,
    )
  }
  return strumComping('D', [], 1, capo)
}

/** Acordes de la sección en beats enteros: cada uno vale hasta el siguiente. */
function sectionBeats(
  section: ChartSection,
  timeline: BeatTimeline,
): SectionBeats {
  const snap = (t_s: number) => Math.round(timeline.timeToBeat(t_s))
  const start = snap(section.start_s)
  const end = snap(section.end_s)
  const starts = (section.chords ?? [])
    .map((chord) => ({ chord, start: Math.max(start, snap(chord.t_s)) }))
    .filter(({ start: s }) => s < end)
  // Dos acordes en el mismo beat: gana el último.
  const distinct = starts.filter((c, i) => starts[i + 1]?.start !== c.start)
  const segments = distinct.map((c, i) => ({
    ...c,
    end: distinct[i + 1]?.start ?? end,
  }))
  return { start, end, segments }
}

class EventCollector {
  readonly events: BackingEvent[] = []

  constructor(private readonly timeline: BeatTimeline) {}

  add(
    instrument: BackingInstrument,
    pos: number,
    event: Pick<BackingEvent, 'notes' | 'velocity'> & { durBeats?: number },
  ): void {
    const t_s = this.timeline.beatToTime(pos)
    const dur_s = event.durBeats
      ? this.timeline.beatToTime(pos + event.durBeats) - t_s
      : DRUM_DUR_S
    this.events.push({
      t_s,
      instrument,
      notes: event.notes,
      velocity: event.velocity,
      dur_s,
    })
  }
}

function addDrums(
  out: EventCollector,
  timeline: BeatTimeline,
  { start, end }: SectionBeats,
  comping: Comping,
): void {
  const { beatsPerBar } = timeline
  // Fase 3: 5/8, 6/8 y 7/8 se tocan con la regla de 4/4 (bombo en 1 y 3, caja en 2 y 4).
  const kicks = beatsPerBar >= 4 ? [0, 2] : [0]
  const snares = beatsPerBar >= 4 ? [1, 3] : beatsPerBar === 3 ? [2] : [1]
  const dense = 1 / comping.slotBeats >= DENSE_SLOTS_PER_BEAT - EPSILON
  for (let beat = start; beat < end; beat++) {
    const inBar = timeline.beatInBar(beat)
    const none = { notes: [] }
    if (kicks.includes(inBar))
      out.add('kick', beat, { ...none, velocity: VELOCITY.kick })
    if (snares.includes(inBar))
      out.add('snare', beat, { ...none, velocity: VELOCITY.snare })
    const hatVelocity = inBar === 0 ? VELOCITY.hatDownbeat : VELOCITY.hat
    out.add('hat', beat, { ...none, velocity: hatVelocity })
    if (dense) out.add('hat', beat + 0.5, { ...none, velocity: VELOCITY.hat })
  }
}

function addBass(
  out: EventCollector,
  timeline: BeatTimeline,
  { segments }: SectionBeats,
): void {
  for (const { chord, start, end } of segments) {
    const notes = bassNotes(chord.name)
    if (!notes) continue
    for (let beat = start; beat < end; beat++) {
      const inBar = timeline.beatInBar(beat)
      const isRoot = beat === start || inBar === 0
      const isFifth = inBar === 2 && timeline.beatsPerBar >= 3
      if (!isRoot && !isFifth) continue
      out.add('bass', beat, {
        notes: [isRoot ? notes.root : notes.fifth],
        velocity: isRoot ? VELOCITY.bassRoot : VELOCITY.bassFifth,
        durBeats: Math.min(BASS_RING_BEATS, end - beat),
      })
    }
  }
}

function addChords(
  out: EventCollector,
  timeline: BeatTimeline,
  { start, end, segments }: SectionBeats,
  comping: Comping,
): void {
  const { slotBeats } = comping
  const anchor = timeline.barStart(start)
  const firstSlot = Math.max(
    0,
    Math.ceil((start - anchor) / slotBeats - EPSILON),
  )
  for (let slot = firstSlot; ; slot++) {
    const pos = anchor + slot * slotBeats
    if (pos >= end - EPSILON) break
    const segment = segments.find(
      (s) => pos >= s.start - EPSILON && pos < s.end - EPSILON,
    )
    const voicing = segment && comping.voice(slot, segment.chord)
    if (!segment || !voicing) continue
    const ringBeats = Math.min(voicing.ringSlots * slotBeats, segment.end - pos)
    out.add('chord', pos, {
      notes: voicing.notes,
      velocity: voicing.velocity,
      durBeats: ringBeats,
    })
  }
}

/**
 * Acompañamiento (batería, bajo y acordes) del chart, sobre la grilla real de
 * beats. Función pura: devuelve eventos ordenados por `t_s` (segundos de canción).
 */
export function generateBacking(
  chart: SongChartContent,
  options: BackingOptions = {},
): BackingEvent[] {
  const { drums = true, bass = true, chords = true } = options
  const timeline = new BeatTimeline(chart)
  const out = new EventCollector(timeline)
  const sections = [...chart.sections].sort((a, b) => a.start_s - b.start_s)
  for (const section of sections) {
    const beats = sectionBeats(section, timeline)
    const comping = compingFor(chart, section, timeline.beatsPerBar)
    if (drums) addDrums(out, timeline, beats, comping)
    if (bass) addBass(out, timeline, beats)
    if (chords) addChords(out, timeline, beats, comping)
  }
  return out.events.sort((a, b) => a.t_s - b.t_s)
}
