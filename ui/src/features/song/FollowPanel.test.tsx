import { act, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { ChartSection, SongChartContent } from '../../songs/types'
import { createAccompanimentController } from './accompaniment/controller'
import { createFakeRuntime } from './accompaniment/fakeRuntime'
import { SectionTimeline } from './SectionTimeline'
import { FollowPanel } from './FollowPanel'

const section = (
  id: string,
  name: string,
  order: number,
  start_s: number,
  chords: ChartSection['chords'],
): ChartSection => ({
  id,
  name,
  start_s,
  end_s: start_s + 8,
  order,
  chord_source: 'detected',
  chords,
  strum: {
    pattern: 'D-DU-UDU',
    beats_per_cycle: 4,
    pattern_id: 'p',
    confidence: 1,
  },
})

const chart: SongChartContent = {
  instrument: 'classical',
  bpm: 120,
  time_signature: '4/4',
  beat_grid: {
    beats_s: Array.from({ length: 41 }, (_, i) => 1 + i * 0.5) as [
      number,
      number,
      ...number[],
    ],
  },
  sections: [
    section('verso', 'Verso', 0, 1, [
      { t_s: 1, name: 'C', shape: ['x', 3, 2, 0, 1, 0], confidence: 1 },
      { t_s: 5, name: 'G', shape: [3, 2, 0, 0, 0, 3], confidence: 1 },
    ]),
    section('coro', 'Coro', 1, 9, [
      { t_s: 9, name: 'Am', shape: ['x', 0, 2, 2, 1, 0], confidence: 1 },
    ]),
  ],
}

function setup(selectedId = 'verso') {
  const fake = createFakeRuntime()
  const controller = createAccompanimentController({
    chart,
    createRuntime: fake.createRuntime,
  })
  const selected = chart.sections.find((s) => s.id === selectedId)!
  const view = render(
    <>
      <SectionTimeline
        sections={chart.sections}
        selectedId={selectedId}
        onSelect={() => undefined}
        playback={controller}
      />
      <FollowPanel controller={controller} chart={chart} selected={selected} />
    </>,
  )
  const advance = (seconds: number) => act(() => fake.clock.advance(seconds))
  return { controller, advance, ...fake, ...view }
}

/** Índice de la columna de la tab que está resaltada, o -1. */
function activeColumn(container: HTMLElement): number {
  const columns = [...container.querySelectorAll('[data-role="column"]')]
  return columns.findIndex((column) =>
    column.querySelector('[data-role="note"][data-active="true"]'),
  )
}

describe('en pausa', () => {
  it('muestra la sección elegida: acorde, mástil y tab sin golpe activo', () => {
    const { container } = setup()
    expect(screen.getByTestId('follow-chord')).toHaveTextContent('C')
    expect(
      screen.getByRole('img', { name: /Mástil de la guitarra/ }),
    ).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /Tablatura/ })).toBeInTheDocument()
    expect(activeColumn(container)).toBe(-1)
    expect(screen.queryByTestId('timeline-live')).toBeNull()
  })
})

describe('con el audio sonando', () => {
  it('la columna activa cambia en el t_s exacto de cada golpe', () => {
    const { container, controller, advance } = setup()
    act(() => controller.seek(1))
    act(() => controller.play())
    expect(activeColumn(container)).toBe(0)
    advance(0.45) // 1,45 s: el segundo golpe es en 1,5 s
    expect(activeColumn(container)).toBe(0)
    advance(0.1) // 1,55 s
    expect(activeColumn(container)).toBe(1)
    advance(0.5) // 2,05 s: el golpe de 1,5 beats (1,75 s) se sostiene
    expect(activeColumn(container)).toBe(2)
    advance(0.15) // 2,20 s: el siguiente golpe es en 2,25 s
    expect(activeColumn(container)).toBe(2)
    advance(0.1) // 2,30 s
    expect(activeColumn(container)).toBe(3)
  })

  it('a 50 % el índice cambia en el mismo t_s de canción (el reloj va a la mitad)', () => {
    const { container, controller, advance } = setup()
    act(() => controller.setSpeed(0.5))
    act(() => controller.seek(1))
    act(() => controller.play())
    advance(0.9) // canción en 1,45 s
    expect(activeColumn(container)).toBe(0)
    advance(0.2) // canción en 1,55 s
    expect(activeColumn(container)).toBe(1)
  })

  it('compensa la latencia de salida con el metrónomo', () => {
    const { container, controller, advance, latency } = setup()
    latency.s = 0.1
    act(() => controller.seek(1))
    act(() => controller.play())
    advance(0.55) // transporte en 1,55 s, pero se oye 1,45 s
    expect(activeColumn(container)).toBe(0)
    advance(0.06) // se oye 1,51 s
    expect(activeColumn(container)).toBe(1)
  })

  it('al dar la vuelta el loop vuelve al primer golpe', () => {
    const { container, controller, advance } = setup()
    act(() => controller.loopSection('verso'))
    act(() => controller.seek(8.7))
    act(() => controller.play())
    expect(activeColumn(container)).toBe(22) // golpe de 3 beats del último ciclo
    advance(0.4) // 9,1 s -> dio la vuelta a 1,1 s
    expect(activeColumn(container)).toBe(0)
    expect(screen.getByTestId('follow-chord')).toHaveTextContent('C')
  })

  it('el mástil y la línea de tiempo marcan el acorde y la sección que suenan', () => {
    const { controller, advance } = setup()
    act(() => controller.seek(4.5))
    act(() => controller.play())
    expect(screen.getByTestId('follow-chord')).toHaveTextContent('C')
    expect(screen.getByTestId('timeline-chord')).toHaveTextContent('C')
    advance(0.6) // 5,1 s: entra G
    expect(screen.getByTestId('follow-chord')).toHaveTextContent('G')
    expect(screen.getByTestId('timeline-chord')).toHaveTextContent('G')
    expect(screen.getAllByTestId('timeline-live')).toHaveLength(1)
  })

  it('al pasar de sección sigue la que suena aunque haya otra elegida', () => {
    const { controller, advance } = setup('verso')
    act(() => controller.seek(8.8))
    act(() => controller.play())
    expect(screen.getByText('Verso: lo que suena')).toBeInTheDocument()
    advance(0.3) // 9,1 s: coro
    expect(screen.getByText('Coro: lo que suena')).toBeInTheDocument()
    expect(screen.getByTestId('follow-chord')).toHaveTextContent('Am')
    expect(screen.getByTestId('timeline-chord')).toHaveTextContent('Am')
  })

  it('al pausar vuelve a la sección elegida y se detiene el resaltado', () => {
    const { container, controller, advance } = setup('verso')
    act(() => controller.seek(9.5))
    act(() => controller.play())
    expect(screen.getByText('Coro: lo que suena')).toBeInTheDocument()
    act(() => controller.pause())
    expect(screen.getByText('Verso: lo que suena')).toBeInTheDocument()
    advance(1)
    expect(activeColumn(container)).toBe(-1)
  })
})

describe('con capo', () => {
  it('avisa el capo junto al acorde', () => {
    const fake = createFakeRuntime()
    const withCapo = { ...chart, capo: 2 }
    const controller = createAccompanimentController({
      chart: withCapo,
      createRuntime: fake.createRuntime,
    })
    render(
      <FollowPanel
        controller={controller}
        chart={withCapo}
        selected={withCapo.sections[0]}
      />,
    )
    expect(
      screen.getByText('Forma desde el capo (traste 2)'),
    ).toBeInTheDocument()
  })
})
