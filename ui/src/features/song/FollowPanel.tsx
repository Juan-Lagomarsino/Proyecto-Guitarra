import { Fragment, useCallback, useMemo } from 'react'
import { Fretboard } from '../../components/Fretboard/Fretboard'
import { Tab } from '../../components/Tab/Tab'
import type { ChartSection, SongChartContent } from '../../songs/types'
import type { AccompanimentController } from './accompaniment/controller'
import {
  useAccompanimentState,
  useHeard,
} from './accompaniment/useAccompaniment'
import {
  buildSectionTab,
  chordIndexAt,
  chordNotation,
  sectionAt,
  tabCursor,
  type SectionTab,
  type TabCursor,
} from './songFollow'
import './follow.css'

interface FollowProps {
  controller: AccompanimentController
  chart: SongChartContent
  /** Sección elegida en la línea de tiempo: se muestra cuando no suena nada. */
  selected: ChartSection
}

const NO_CURSOR: TabCursor = { page: 0, index: null }
const sameCursor = (a: TabCursor, b: TabCursor) =>
  a.page === b.page && a.index === b.index

function FollowBoard({
  controller,
  section,
  capo,
}: {
  controller: AccompanimentController
  section: ChartSection
  capo: number
}) {
  const chords = section.chords ?? []
  const current = useHeard(
    controller,
    useCallback((t: number) => chordIndexAt(section, t), [section]),
  )
  const chord = chords[current ?? 0]
  const notation = useMemo(
    () => (chord ? chordNotation(chord, capo) : null),
    [chord, capo],
  )
  if (!chord || !notation) return null
  return (
    <div className="follow__board">
      <p className="follow__chord" aria-live="off">
        <b data-testid="follow-chord">{chord.name}</b>
        {capo > 0 && (
          <span className="follow__capo">
            Forma desde el capo (traste {capo})
          </span>
        )}
      </p>
      <Fretboard notation={notation} activeIndex={null} showLegend={false} />
    </div>
  )
}

function FollowTab({
  controller,
  chart,
  section,
}: {
  controller: AccompanimentController
  chart: SongChartContent
  section: ChartSection
}) {
  const tab = useMemo(() => buildSectionTab(chart, section), [chart, section])
  if (!tab) return null
  return (
    <TabPlayer
      controller={controller}
      chart={chart}
      section={section}
      tab={tab}
    />
  )
}

function TabPlayer({
  controller,
  chart,
  section,
  tab,
}: {
  controller: AccompanimentController
  chart: SongChartContent
  section: ChartSection
  tab: SectionTab
}) {
  const cursor = useHeard(
    controller,
    useCallback(
      (t: number) => (tab ? tabCursor(tab, chart, section, t) : NO_CURSOR),
      [tab, chart, section],
    ),
    sameCursor,
  )
  const page = tab.pages[Math.min(cursor.page, tab.pages.length - 1)]
  return (
    <div className="follow__tab">
      <Tab notation={page.notation} activeIndex={cursor.index} />
      {tab.pages.length > 1 && (
        <p className="follow__page">
          Parte {cursor.page + 1} de {tab.pages.length}
        </p>
      )}
    </div>
  )
}

/**
 * Mástil con la forma del acorde que suena y tab de la sección (rasgueo sobre su
 * progresión) que avanza golpe a golpe con el audio. Mientras suena sigue la sección
 * que suena; en pausa muestra la elegida en la línea de tiempo.
 */
export function FollowPanel({ controller, chart, selected }: FollowProps) {
  const { playing } = useAccompanimentState(controller)
  const playingId = useHeard(
    controller,
    useCallback(
      (t: number) => (playing ? (sectionAt(chart, t)?.id ?? null) : null),
      [chart, playing],
    ),
  )
  const section = chart.sections.find((s) => s.id === playingId) ?? selected
  return (
    <section className="follow" aria-label="Mástil y tablatura">
      <h3 className="progress-subtitle">{section.name}: lo que suena</h3>
      <Fragment key={section.id}>
        <FollowBoard
          controller={controller}
          section={section}
          capo={chart.capo ?? 0}
        />
        <FollowTab controller={controller} chart={chart} section={section} />
      </Fragment>
    </section>
  )
}
