import { useCallback } from 'react'
import type { ChartSection } from '../../songs/types'
import type { AccompanimentController } from './accompaniment/controller'
import {
  useAccompanimentState,
  useHeard,
  useSectionCursor,
} from './accompaniment/useAccompaniment'
import { formatTime } from './chartView'
import { chordIndexAt } from './songFollow'

interface SectionTimelineProps {
  sections: ChartSection[]
  selectedId: string
  onSelect: (id: string) => void
  /** Si se pasa, la línea de tiempo muestra el cursor y el botón de loop. */
  playback?: AccompanimentController
}

const LOOP_EPSILON = 1e-6

/** Cursor, marco de sección actual y acorde actual (de lo que se oye). */
function SectionLive({
  controller,
  section,
}: {
  controller: AccompanimentController
  section: ChartSection
}) {
  const fraction = useSectionCursor(controller, section)
  const chordName = useHeard(
    controller,
    useCallback(
      (t: number) => {
        const index = chordIndexAt(section, t)
        return index === null ? null : (section.chords?.[index]?.name ?? null)
      },
      [section],
    ),
  )
  if (fraction === null) return null
  return (
    <>
      <span
        className="song-timeline__live"
        data-testid="timeline-live"
        aria-hidden="true"
      />
      {chordName && (
        <span className="song-timeline__chord" data-testid="timeline-chord">
          {chordName}
        </span>
      )}
      <span
        className="song-timeline__cursor"
        style={{ left: `${fraction * 100}%` }}
        aria-hidden="true"
      />
    </>
  )
}

function LoopSectionButton({
  controller,
  section,
}: {
  controller: AccompanimentController
  section: ChartSection
}) {
  const { loop } = useAccompanimentState(controller)
  const looping =
    loop !== null &&
    Math.abs(loop.a - section.start_s) < LOOP_EPSILON &&
    Math.abs(loop.b - section.end_s) < LOOP_EPSILON
  return (
    <button
      type="button"
      className="explore-mode song-timeline__loop"
      aria-pressed={looping}
      onClick={() =>
        looping ? controller.clearLoop() : controller.loopSection(section.id)
      }
    >
      Loopear esta sección
    </button>
  )
}

/** Línea de tiempo: cada sección ocupa un ancho proporcional a su duración. */
export function SectionTimeline({
  sections,
  selectedId,
  onSelect,
  playback,
}: SectionTimelineProps) {
  const selected = sections.find((s) => s.id === selectedId)
  return (
    <>
      <ol className="song-timeline" aria-label="Secciones de la canción">
        {sections.map((section) => (
          <li
            key={section.id}
            className="song-timeline__item"
            style={{ flexGrow: Math.max(section.end_s - section.start_s, 1) }}
          >
            <button
              type="button"
              className="song-timeline__button"
              aria-pressed={section.id === selectedId}
              onClick={() => onSelect(section.id)}
            >
              <span className="song-timeline__name">{section.name}</span>
              <span className="song-timeline__time">
                {formatTime(section.start_s)}
              </span>
            </button>
            {playback && (
              <SectionLive controller={playback} section={section} />
            )}
          </li>
        ))}
      </ol>
      {playback && selected && (
        <LoopSectionButton controller={playback} section={selected} />
      )}
    </>
  )
}
