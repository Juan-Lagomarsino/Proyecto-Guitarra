import type { ChartChord } from '../songs/types'
import { parseChordName } from './chordName'

/** MIDI de las cuerdas al aire en afinación estándar, de la 6 (grave) a la 1. */
const OPEN_STRING_MIDI = [40, 45, 50, 55, 59, 64]
const LOWEST_BASS_MIDI = 28 // E1: el bajo vive entre E1 y D#2

/** Nota MIDI (con `capo` sumado: `shape` es relativo al capo) de la cuerda `string` (6 = grave) del acorde, o `null` si está apagada. */
function stringNote(
  { shape, barre }: ChartChord,
  string: number,
  capo: number,
): number | null {
  const index = 6 - string
  const fret = shape[index]
  if (fret === 'x') return null
  const barred =
    barre && string <= barre.from_string && string >= barre.to_string
  return (
    OPEN_STRING_MIDI[index] +
    capo +
    (barred ? Math.max(fret, barre.fret) : fret)
  )
}

/** Nota MIDI de cada cuerda tocada del acorde (la cejilla sube lo que cubre), de grave a aguda. */
export function chordMidiNotes(chord: ChartChord, capo = 0): number[] {
  return [6, 5, 4, 3, 2, 1]
    .map((string) => stringNote(chord, string, capo))
    .filter((note): note is number => note !== null)
}

/** Cuerda (1 = aguda) de cada dedo del arpegio; `p` toca la cuerda grave más baja que suena. */
const FINGER_STRING = { i: 3, m: 2, a: 1 } as const

export type Finger = 'p' | 'i' | 'm' | 'a'

/** Nota del dedo `finger` sobre el acorde, o `null` si esa cuerda no suena. */
export function fingerNote(
  chord: ChartChord,
  finger: Finger,
  capo = 0,
): number | null {
  if (finger === 'p') return chordMidiNotes(chord, capo)[0] ?? null
  return stringNote(chord, FINGER_STRING[finger], capo)
}

export interface BassNotes {
  root: number
  fifth: number
}

/** Nota más cercana por encima (o igual) de `floor` con la clase de altura `pitchClass`. */
const atOrAbove = (pitchClass: number, floor: number) =>
  floor + ((((pitchClass - floor) % 12) + 12) % 12)

/** Fundamental (o bajo del slash) y quinta del acorde, en el registro del bajo. */
export function bassNotes(name: string): BassNotes | null {
  const parsed = parseChordName(name)
  if (!parsed) return null
  const root = atOrAbove(parsed.bass, LOWEST_BASS_MIDI)
  const fifth = atOrAbove((parsed.root + parsed.fifth) % 12, root)
  return { root, fifth }
}
