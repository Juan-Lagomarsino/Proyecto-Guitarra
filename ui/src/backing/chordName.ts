import { pitchClass } from '../notation/pitch'

export interface ParsedChord {
  /** Clase de altura de la fundamental (0 = C). */
  root: number
  /** Clase de altura del bajo si es acorde con bajo (`A/C#`), si no, la fundamental. */
  bass: number
  /** Semitonos de la quinta sobre la fundamental (7 justa, 6 disminuida, 8 aumentada). */
  fifth: number
}

const CHORD_NAME = /^([A-G][#b]?)([^/]*)(?:\/([A-G][#b]?|\d*))?$/
const DIMINISHED_FIFTH = /dim|°|º|ø|m7b5|b5/
const AUGMENTED_FIFTH = /aug|\+|#5/
const PERFECT_FIFTH = 7

function fifthInterval(quality: string): number {
  if (DIMINISHED_FIFTH.test(quality)) return PERFECT_FIFTH - 1
  if (AUGMENTED_FIFTH.test(quality)) return PERFECT_FIFTH + 1
  return PERFECT_FIFTH
}

/** Fundamental, bajo y quinta de un nombre de acorde; `null` si no se reconoce ("N.C."). */
export function parseChordName(name: string): ParsedChord | null {
  const match = CHORD_NAME.exec(name.trim())
  if (!match) return null
  const [, rootName, quality, bassName] = match
  const root = pitchClass(rootName)
  // `C/` (sin bajo) y `C6/9` (la barra no marca un bajo): se toma la fundamental.
  const hasBass = /^[A-G]/.test(bassName ?? '')
  return {
    root,
    bass: hasBass ? pitchClass(bassName) : root,
    fifth: fifthInterval(quality),
  }
}
