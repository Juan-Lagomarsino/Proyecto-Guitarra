import type { SeparationStatus, SongAudioKind } from '../../../api/songs'

export type SourceId = 'metronome' | 'original' | 'no_guitar' | 'backing'

export interface Availability {
  /** Audios que la API tiene guardados (`SongDetail.audio`). */
  audio?: SongAudioKind[]
  separation?: SeparationStatus | null
}

export interface SourceOption {
  id: SourceId
  label: string
  experimental?: boolean
  /** null = se puede elegir; si no, el motivo que se muestra al usuario. */
  disabledReason: string | null
}

const SEPARATING = 'separando…'
const UNAVAILABLE = 'no disponible'

function noGuitarReason({ audio = [], separation }: Availability) {
  if (audio.includes('no_guitar')) return null
  return separation === 'pending' || separation === 'running'
    ? SEPARATING
    : UNAVAILABLE
}

/** Las cuatro fuentes de acompañamiento con su disponibilidad. Sin reintentar la separación. */
export function sourceOptions(availability: Availability): SourceOption[] {
  const { audio = [] } = availability
  return [
    { id: 'metronome', label: 'Metrónomo / batería', disabledReason: null },
    {
      id: 'original',
      label: 'Original',
      disabledReason: audio.includes('original')
        ? null
        : 'no hay audio original',
    },
    {
      id: 'no_guitar',
      label: 'Sin guitarra',
      experimental: true,
      disabledReason: noGuitarReason(availability),
    },
    { id: 'backing', label: 'Backing generado', disabledReason: null },
  ]
}
