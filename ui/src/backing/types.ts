/**
 * Copia estructural de la interfaz de `ui/src/playback/songScheduler.ts` (F3-T07).
 * Al integrar, reemplazar por `import type { SongEvent, EventSink } from '../playback/songScheduler'`.
 */
export interface SongEvent {
  /** Tiempo de canción en segundos. */
  t_s: number
}

export type EventSink<E extends SongEvent> = (
  event: E,
  /** Segundos del reloj del AudioContext. */
  when: number,
  speed: number,
) => void

export type BackingInstrument = 'kick' | 'snare' | 'hat' | 'bass' | 'chord'

export interface BackingEvent extends SongEvent {
  instrument: BackingInstrument
  /**
   * Notas MIDI en el orden en que se tocan (vacío en la batería). Un rasgueo
   * trae varias: el sink las reparte en el tiempo.
   */
  notes: number[]
  /** Fuerza del ataque, 0..1. */
  velocity: number
  /** Duración en segundos de canción (el sink la escala por 1/velocidad). */
  dur_s: number
}

export interface BackingOptions {
  drums?: boolean
  bass?: boolean
  chords?: boolean
}
