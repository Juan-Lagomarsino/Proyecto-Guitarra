import { act, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import type { SeparationStatus, SongAudioKind } from '../../../api/songs'
import type { ChartSection, SongChartContent } from '../../../songs/types'
import { SectionTimeline } from '../SectionTimeline'
import { AccompanimentPanel } from './AccompanimentPanel'
import { createAccompanimentController } from './controller'
import { createFakeRuntime } from './fakeRuntime'

const section = (
  id: string,
  order: number,
  start_s: number,
  end_s: number,
): ChartSection => ({
  id,
  name: id,
  start_s,
  end_s,
  order,
  chord_source: 'detected',
  chords: [
    { t_s: start_s, name: 'C', shape: [0, 3, 2, 0, 1, 0], confidence: 1 },
  ],
})

const chart: SongChartContent = {
  instrument: 'electric',
  bpm: 120,
  sections: [section('intro', 0, 0, 10), section('verso', 1, 10, 30)],
}

function setup(
  audio: SongAudioKind[] = ['original', 'no_guitar'],
  separation: SeparationStatus | null = 'done',
) {
  const fake = createFakeRuntime()
  const controller = createAccompanimentController({
    chart,
    availability: { audio, separation },
    createRuntime: fake.createRuntime,
  })
  const view = render(
    <>
      <AccompanimentPanel controller={controller} />
      <SectionTimeline
        sections={chart.sections}
        selectedId="verso"
        onSelect={() => undefined}
        playback={controller}
      />
    </>,
  )
  return { controller, ...fake, ...view }
}

const flush = () => act(() => new Promise((r) => setTimeout(r, 0)))

describe('selector de fuente', () => {
  it('muestra las cuatro opciones con metrónomo elegido', () => {
    setup()
    expect(screen.getByRole('radio', { name: /Metrónomo/ })).toBeChecked()
    expect(screen.getByRole('radio', { name: /Original/ })).toBeEnabled()
    expect(screen.getByRole('radio', { name: /Sin guitarra/ })).toBeEnabled()
    expect(
      screen.getByRole('radio', { name: /Backing generado/ }),
    ).toBeEnabled()
    expect(screen.getByText('experimental')).toBeInTheDocument()
  })

  it.each([
    ['pending', 'separando…'],
    ['running', 'separando…'],
    ['failed', 'no disponible'],
    [null, 'no disponible'],
  ] as const)('sin guitarra deshabilitada (%s) dice %s', (separation, text) => {
    setup(['original'], separation)
    const radio = screen.getByRole('radio', { name: /Sin guitarra/ })
    expect(radio).toBeDisabled()
    expect(radio).toHaveAccessibleDescription(text)
  })

  it('el motivo de sin guitarra está en el DOM, visible y en su propia línea', () => {
    setup(['original'], 'running')
    const reason = screen.getByText('separando…')
    expect(reason).toBeVisible()
    expect(reason).toHaveClass('accompaniment__reason')
    expect(reason.closest('label')).toHaveTextContent(/Sin guitarra/)
  })

  it('no ofrece reintentar la separación', () => {
    setup(['original'], 'failed')
    expect(screen.queryByRole('button', { name: /reintentar/i })).toBeNull()
  })

  it('original deshabilitada con motivo si no hay audio', () => {
    setup([], null)
    const radio = screen.getByRole('radio', { name: /Original/ })
    expect(radio).toBeDisabled()
    expect(radio).toHaveAccessibleDescription('no hay audio original')
  })

  it('el sub-selector clic | batería solo aparece con el metrónomo', async () => {
    const user = userEvent.setup()
    setup()
    await user.click(screen.getByRole('radio', { name: 'Batería' }))
    expect(screen.getByRole('radio', { name: 'Batería' })).toBeChecked()
    await user.click(screen.getByRole('radio', { name: /Backing generado/ }))
    expect(screen.queryByRole('radio', { name: 'Batería' })).toBeNull()
  })

  it('cambiar a backing no corta la reproducción', async () => {
    const user = userEvent.setup()
    const { controller, clock } = setup()
    await user.click(screen.getByRole('button', { name: 'Reproducir' }))
    act(() => clock.advance(3))
    await user.click(screen.getByRole('radio', { name: /Backing generado/ }))
    expect(controller.state().playing).toBe(true)
    expect(controller.position()).toBeCloseTo(3, 1)
    expect(screen.getByRole('button', { name: 'Pausar' })).toBeInTheDocument()
  })
})

describe('carga del audio', () => {
  it('muestra cargando y después nada', async () => {
    const user = userEvent.setup()
    const { hold } = setup()
    let release = () => undefined as void
    hold.audio = new Promise<void>((resolve) => (release = resolve))
    await user.click(screen.getByRole('radio', { name: /Original/ }))
    expect(screen.getByText(/cargando audio/i)).toBeInTheDocument()
    release()
    await flush()
    expect(screen.queryByText(/cargando audio/i)).toBeNull()
  })

  it('muestra el error y reintenta la descarga', async () => {
    const user = userEvent.setup()
    const { fail } = setup()
    fail.audio = new Error('Audio no disponible')
    await user.click(screen.getByRole('radio', { name: /Original/ }))
    await flush()
    expect(screen.getByRole('alert')).toHaveTextContent('Audio no disponible')
    fail.audio = null
    await user.click(screen.getByRole('button', { name: /reintentar/i }))
    await flush()
    expect(screen.queryByRole('alert')).toBeNull()
  })
})

describe('transporte', () => {
  it('play y pausa con el botón', async () => {
    const user = userEvent.setup()
    const { controller } = setup()
    await user.click(screen.getByRole('button', { name: 'Reproducir' }))
    expect(controller.state().playing).toBe(true)
    await user.click(screen.getByRole('button', { name: 'Pausar' }))
    expect(controller.state().playing).toBe(false)
  })

  it('la barra espaciadora alterna dentro del panel', () => {
    const { controller } = setup()
    const panel = screen.getByRole('region', { name: 'Acompañamiento' })
    fireEvent.keyDown(panel, { key: ' ' })
    expect(controller.state().playing).toBe(true)
    fireEvent.keyDown(panel, { key: ' ' })
    expect(controller.state().playing).toBe(false)
  })

  it('el espacio sobre un botón no lo duplica', () => {
    const { controller } = setup()
    fireEvent.keyDown(screen.getByRole('button', { name: 'Reproducir' }), {
      key: ' ',
    })
    expect(controller.state().playing).toBe(false)
  })

  it('el espacio sobre el slider de velocidad no hace play/pausa', () => {
    const { controller } = setup()
    fireEvent.keyDown(screen.getByRole('slider', { name: 'Velocidad' }), {
      key: ' ',
    })
    expect(controller.state().playing).toBe(false)
  })

  it('muestra la posición y la duración', () => {
    setup()
    expect(screen.getByText('0:00 / 0:30')).toBeInTheDocument()
  })
})

describe('velocidad', () => {
  it('va de 50 a 100 % de a 5 y cambia el transporte', () => {
    const { controller } = setup()
    const slider = screen.getByRole('slider', { name: 'Velocidad' })
    expect(slider).toHaveAttribute('min', '50')
    expect(slider).toHaveAttribute('max', '100')
    expect(slider).toHaveAttribute('step', '5')
    expect(slider).toHaveValue('100')
    fireEvent.change(slider, { target: { value: '75' } })
    expect(controller.state().speed).toBe(0.75)
    expect(screen.getByText('75 %')).toBeInTheDocument()
  })
})

describe('loop', () => {
  it('loopear esta sección desde la línea de tiempo y quitarlo', async () => {
    const user = userEvent.setup()
    const { controller } = setup()
    const button = screen.getByRole('button', { name: /loopear esta sección/i })
    expect(button).toHaveAttribute('aria-pressed', 'false')
    await user.click(button)
    expect(controller.state().loop).toEqual({ a: 10, b: 30 })
    expect(button).toHaveAttribute('aria-pressed', 'true')
    await user.click(button)
    expect(controller.state().loop).toBeNull()
  })

  it('loop A-B libre con la posición actual', async () => {
    const user = userEvent.setup()
    const { controller, clock } = setup()
    await user.click(screen.getByRole('button', { name: 'Reproducir' }))
    act(() => clock.advance(4))
    await user.click(screen.getByRole('button', { name: 'Marcar A' }))
    expect(screen.getByRole('status', { name: 'Loop' })).toHaveTextContent(
      'A 0:04',
    )
    act(() => clock.advance(6))
    await user.click(screen.getByRole('button', { name: 'Marcar B' }))
    expect(controller.state().loop).toEqual({ a: 4, b: 10 })
    expect(screen.getByRole('status', { name: 'Loop' })).toHaveTextContent(
      'A 0:04 – B 0:10',
    )
    await user.click(screen.getByRole('button', { name: 'Quitar loop' }))
    expect(controller.state().loop).toBeNull()
  })

  it('quitar loop está deshabilitado sin loop ni marcas', () => {
    setup()
    expect(screen.getByRole('button', { name: 'Quitar loop' })).toBeDisabled()
  })
})

describe('cursor en la línea de tiempo', () => {
  it('se dibuja dentro de la sección que suena', async () => {
    const user = userEvent.setup()
    const { controller, clock } = setup()
    expect(
      document.querySelector<HTMLElement>('.song-timeline__cursor')?.style.left,
    ).toBe('0%')
    act(() => controller.seek(5))
    await user.click(screen.getByRole('button', { name: 'Reproducir' }))
    act(() => clock.advance(0.05))
    const cursor = document.querySelector<HTMLElement>('.song-timeline__cursor')
    expect(cursor).not.toBeNull()
    expect(cursor?.closest('li')).toHaveTextContent('intro')
    expect(parseFloat(cursor!.style.left)).toBeGreaterThan(50)
  })
})
