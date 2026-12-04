import type { SongEvent } from '../playback/songScheduler'

export type { SongEvent, EventSink } from '../playback/songScheduler'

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
