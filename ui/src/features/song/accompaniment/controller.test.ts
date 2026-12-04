import { describe, expect, it } from 'vitest'
import type { SongAudioKind } from '../../../api/songs'
import type { ChartSection, SongChartContent } from '../../../songs/types'
import { createAccompanimentController } from './controller'
import { createFakeRuntime } from './fakeRuntime'

const flush = () => new Promise((resolve) => setTimeout(resolve, 0))

function section(id: string, order: number, start_s: number, end_s: number) {
  return {
    id,
    name: id,
    start_s,
    end_s,
    order,
    chord_source: 'detected',
    chords: [
      {
        t_s: start_s,
        name: 'C',
        shape: [0, 3, 2, 0, 1, 0],
        confidence: 1,
      },
    ],
  } as ChartSection
}

const chart = (): SongChartContent => ({
  instrument: 'electric',
  bpm: 120,
  time_signature: '4/4',
  sections: [section('intro', 0, 0, 10), section('verso', 1, 10, 30)],
})

function setup(audio: SongAudioKind[] = ['original', 'no_guitar']) {
  const fake = createFakeRuntime()
  const controller = createAccompanimentController({
    chart: chart(),
    availability: { audio, separation: 'done' },
    createRuntime: fake.createRuntime,
  })
  return { controller, ...fake }
}

describe('arranque perezoso', () => {
  it('no crea audio hasta el primer gesto', () => {
    const { controller, created } = setup()
    expect(created.runtimes).toBe(0)
    expect(controller.state()).toMatchObject({
      started: false,
      playing: false,
      speed: 1,
      duration: 30,
      source: 'metronome',
      loop: null,
    })
    controller.play()
    expect(created.runtimes).toBe(1)
    expect(controller.state()).toMatchObject({ started: true, playing: true })
  })

  it('con el metrónomo agenda clics al reproducir', () => {
    const { controller, clock, beat } = setup()
    controller.play()
    clock.advance(1)
    expect(beat.events.length).toBeGreaterThan(0)
    expect(beat.events[0].kind).toBe('click')
  })

  it('el selector clic | batería cambia los eventos', () => {
    const { controller, clock, beat } = setup()
    controller.setBeatMode('drums')
    controller.play()
    clock.advance(1)
    expect(beat.events.some((e) => e.kind === 'kick')).toBe(true)
    expect(controller.state().beatMode).toBe('drums')
  })

  it('toggle alterna play y pausa', () => {
    const { controller } = setup()
    controller.toggle()
    expect(controller.state().playing).toBe(true)
    controller.toggle()
    expect(controller.state().playing).toBe(false)
  })
})

describe('cambio de fuente', () => {
  it('sigue en el mismo segundo y sigue sonando', () => {
    const { controller, clock, beat, backing } = setup()
    controller.play()
    clock.advance(3)
    const before = controller.position()
    controller.setSource('backing')
    expect(controller.position()).toBeCloseTo(before)
    expect(controller.state()).toMatchObject({
      source: 'backing',
      playing: true,
    })
    const beatsBefore = beat.events.length
    clock.advance(1)
    expect(beat.events.length).toBe(beatsBefore)
    expect(backing.events.length).toBeGreaterThan(0)
    expect(backing.events[0].t_s).toBeGreaterThanOrEqual(before - 1e-6)
  })

  it('libera la fuente anterior', () => {
    const { controller, backing } = setup()
    controller.setSource('backing')
    controller.setSource('metronome')
    expect(backing.disposed).toBe(1)
  })

  it('original: carga, queda lista y suena en la posición del transporte', async () => {
    const { controller, clock, stretchers, loads } = setup()
    controller.play()
    clock.advance(2)
    controller.setSource('original')
    expect(controller.state().audio.status).toBe('loading')
    await flush()
    expect(loads).toEqual(['original'])
    expect(controller.state().audio.status).toBe('ready')
    const plan = stretchers[0].schedules.at(-1)
    expect(plan?.position_s).toBeCloseTo(2)
    expect(controller.position()).toBeCloseTo(2)
  })

  it('no vuelve a bajar el audio al volver a una fuente ya cargada', async () => {
    const { controller, loads } = setup()
    controller.setSource('original')
    await flush()
    controller.setSource('metronome')
    controller.setSource('original')
    await flush()
    expect(loads).toEqual(['original'])
  })

  it('si la descarga falla muestra el error y permite reintentar', async () => {
    const { controller, fail } = setup()
    fail.audio = new Error('Audio no disponible')
    controller.setSource('no_guitar')
    await flush()
    expect(controller.state().audio).toEqual({
      status: 'error',
      error: 'Audio no disponible',
    })
    fail.audio = null
    controller.retryAudio()
    await flush()
    expect(controller.state().audio.status).toBe('ready')
  })

  it('ignora una fuente deshabilitada', () => {
    const { controller } = setup(['original'])
    controller.setSource('no_guitar')
    expect(controller.state().source).toBe('metronome')
    controller.setSource('original')
    expect(controller.state().source).toBe('original')
  })

  it('una activación vieja no pisa a la nueva', async () => {
    const { controller, stretchers } = setup()
    controller.setSource('original')
    controller.setSource('backing')
    await flush()
    expect(controller.state().audio.status).toBe('idle')
    expect(stretchers.every((s) => s.disposed >= 1)).toBe(true)
  })
})

describe('velocidad y loop', () => {
  it('acota la velocidad a 50-100 %', () => {
    const { controller } = setup()
    controller.setSpeed(0.75)
    expect(controller.state().speed).toBe(0.75)
    controller.setSpeed(0.2)
    expect(controller.state().speed).toBe(0.5)
    controller.setSpeed(3)
    expect(controller.state().speed).toBe(1)
  })

  it('loopea una sección y salta a su inicio si la posición está afuera', () => {
    const { controller } = setup()
    controller.loopSection('verso')
    expect(controller.state().loop).toEqual({ a: 10, b: 30 })
    expect(controller.position()).toBeCloseTo(10)
    controller.clearLoop()
    expect(controller.state().loop).toBeNull()
    expect(controller.state().marks).toEqual({ a: null, b: null })
  })

  it('loop A-B libre con la posición actual', () => {
    const { controller, clock } = setup()
    controller.play()
    clock.advance(4)
    controller.markA()
    expect(controller.state().marks).toEqual({ a: 4, b: null })
    expect(controller.state().loop).toBeNull()
    clock.advance(6)
    controller.markB()
    expect(controller.state().loop).toEqual({ a: 4, b: 10 })
    clock.advance(8)
    expect(controller.position()).toBeGreaterThanOrEqual(4)
    expect(controller.position()).toBeLessThan(10)
  })

  it('B anterior a A descarta el otro extremo en vez de armar un loop inválido', () => {
    const { controller, clock } = setup()
    controller.play()
    clock.advance(8)
    controller.markA()
    controller.seek(3)
    controller.markB()
    expect(controller.state().loop).toBeNull()
    expect(controller.state().marks).toEqual({ a: null, b: 3 })
  })
})

describe('posición y suscripciones', () => {
  it('avisa la posición cuadro a cuadro mientras suena', () => {
    const { controller, clock } = setup()
    const seen: number[] = []
    controller.subscribePosition((p) => seen.push(p))
    controller.play()
    clock.advance(0.1)
    expect(seen.length).toBeGreaterThan(2)
    expect(seen.at(-1)).toBeCloseTo(0.1, 1)
    controller.pause()
    const count = seen.length
    clock.advance(1)
    expect(seen.length).toBe(count)
  })

  it('expone el transporte para el resaltado (T10)', () => {
    const { controller, clock } = setup()
    expect(controller.transport()).toBeNull()
    controller.play()
    clock.advance(12)
    expect(controller.transport()?.current().sectionIndex).toBe(1)
  })

  it('notifica los cambios de estado', () => {
    const { controller } = setup()
    let calls = 0
    controller.subscribe(() => void calls++)
    controller.setSpeed(0.5)
    expect(calls).toBeGreaterThan(0)
  })
})

describe('posición que se oye (compensa outputLatency)', () => {
  it('con metrónomo resta la latencia de salida escalada por la velocidad', () => {
    const { controller, clock, latency } = setup()
    latency.s = 0.1
    controller.setSpeed(0.5)
    controller.play()
    clock.advance(4)
    expect(controller.position()).toBeCloseTo(2, 5)
    expect(controller.heardPosition()).toBeCloseTo(1.95, 5)
  })

  it('con el backing también compensa', () => {
    const { controller, clock, latency } = setup()
    latency.s = 0.1
    controller.setSource('backing')
    controller.play()
    clock.advance(2)
    expect(controller.heardPosition()).toBeCloseTo(1.9, 5)
  })

  it('con el original no compensa de nuevo: el motor ya lo adelanta', async () => {
    const { controller, clock, latency } = setup()
    latency.s = 0.1
    controller.setSource('original')
    await flush()
    controller.play()
    clock.advance(2)
    expect(controller.heardPosition()).toBeCloseTo(2, 5)
  })

  it('en pausa o antes de arrancar es la posición misma', () => {
    const { controller, clock, latency } = setup()
    latency.s = 0.1
    expect(controller.heardPosition()).toBe(0)
    controller.play()
    clock.advance(3)
    controller.pause()
    expect(controller.heardPosition()).toBeCloseTo(3, 5)
  })

  it('al dar la vuelta del loop se oye todavía el final del loop', () => {
    const { controller, clock, latency } = setup()
    latency.s = 0.1
    controller.seek(2)
    controller.markA()
    controller.seek(6)
    controller.markB() // loop 2-6
    controller.seek(2)
    controller.play()
    clock.advance(4.05) // el transporte ya dio la vuelta: 2.05
    expect(controller.position()).toBeCloseTo(2.05, 5)
    expect(controller.heardPosition()).toBeCloseTo(5.95, 5)
  })

  it('nunca es negativa', () => {
    const { controller, clock, latency } = setup()
    latency.s = 0.5
    controller.play()
    clock.advance(0.1)
    expect(controller.heardPosition()).toBe(0)
  })

  it('los suscriptores de posición reciben la posición que se oye', () => {
    const { controller, clock, latency } = setup()
    latency.s = 0.1
    const seen: number[] = []
    controller.subscribePosition((p) => seen.push(p))
    controller.play()
    clock.advance(1)
    expect(seen.at(-1)).toBeCloseTo(controller.heardPosition(), 5)
    expect(seen.at(-1)).toBeLessThan(controller.position())
  })
})

describe('cambio de chart y cierre', () => {
  it('si no se puede crear el audio, lo refleja como error en vez de lanzar', () => {
    const { controller, fail } = setup()
    fail.runtime = new Error('Este navegador no soporta audio')
    expect(() => controller.play()).not.toThrow()
    expect(controller.state().started).toBe(false)
    expect(controller.state().audio).toEqual({
      status: 'error',
      error: 'Este navegador no soporta audio',
    })
    fail.runtime = null
    controller.retryAudio()
    expect(controller.state().started).toBe(true)
    expect(controller.state().audio.status).not.toBe('error')
  })

  it('dispose vacía la caché de audio decodificado', async () => {
    const { controller, loads } = setup()
    controller.setSource('original')
    await flush()
    controller.dispose()
    controller.setSource('original')
    await flush()
    expect(loads).toEqual(['original', 'original'])
  })

  it('al cambiar el chart conserva posición, velocidad, loop y reproducción', () => {
    const { controller, clock } = setup()
    controller.setSpeed(0.5)
    controller.play()
    clock.advance(4)
    controller.markA()
    clock.advance(4)
    controller.markB()
    const position = controller.position()
    controller.setChart(chart())
    expect(controller.position()).toBeCloseTo(position, 1)
    expect(controller.state()).toMatchObject({
      playing: true,
      speed: 0.5,
      loop: { a: 2, b: 4 },
    })
  })

  it('dispose cierra el audio y calla todo', () => {
    const { controller, created, backing } = setup()
    controller.play()
    controller.setSource('backing')
    controller.dispose()
    expect(created.closed).toBe(1)
    expect(backing.disposed).toBe(1)
    expect(controller.transport()).toBeNull()
  })

  it('después de dispose puede volver a arrancar (StrictMode)', () => {
    const { controller, created } = setup()
    controller.play()
    controller.dispose()
    controller.play()
    expect(created.runtimes).toBe(2)
    expect(controller.state().playing).toBe(true)
  })
})
