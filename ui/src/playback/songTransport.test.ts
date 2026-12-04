import { describe, expect, it } from 'vitest'
import type { ChartChord, ChartSection, SongChartContent } from '../songs/types'
import { FakeClock } from './fakeClock'
import { createSongTransport, type TransportEvent } from './songTransport'

function chord(t_s: number, name: string): ChartChord {
  return { t_s, name, shape: [0, 0, 0, 0, 0, 0], confidence: 1 }
}

function section(
  id: string,
  order: number,
  start_s: number,
  end_s: number,
  chords: ChartChord[] = [],
): ChartSection {
  return {
    id,
    name: id,
    start_s,
    end_s,
    order,
    chord_source: 'detected',
    chords,
  }
}

function makeChart(
  overrides: Partial<SongChartContent> = {},
): SongChartContent {
  return {
    instrument: 'electric',
    bpm: 120,
    time_signature: '4/4',
    sections: [
      section('intro', 0, 0, 10, [chord(0, 'C'), chord(5, 'G')]),
      section('verso', 1, 10, 30, [chord(12, 'Am')]),
      section('coro', 2, 30, 40),
    ],
    beat_grid: {
      beats_s: [1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5],
      downbeats_s: [1, 3],
    },
    ...overrides,
  }
}

function setup(chart = makeChart()) {
  const clock = new FakeClock()
  const transport = createSongTransport(clock, chart)
  const events: TransportEvent[] = []
  transport.subscribe((e) => events.push(e))
  return { clock, transport, events }
}

describe('posición y reproducción', () => {
  it('queda quieta en pausa y avanza a velocidad 1 al reproducir', () => {
    const { clock, transport } = setup()
    clock.advance(5)
    expect(transport.position()).toBe(0)
    transport.play()
    clock.advance(2)
    expect(transport.position()).toBeCloseTo(2)
    transport.pause()
    clock.advance(5)
    expect(transport.position()).toBeCloseTo(2)
    expect(transport.state().playing).toBe(false)
  })

  it('con velocidad 0,5 avanza medio segundo de canción por segundo de reloj', () => {
    const { clock, transport } = setup()
    transport.setSpeed(0.5)
    transport.play()
    clock.advance(4)
    expect(transport.position()).toBeCloseTo(2)
  })

  it('cambiar la velocidad a mitad de camino no salta la posición', () => {
    const { clock, transport } = setup()
    transport.play()
    clock.advance(4)
    const before = transport.position()
    transport.setSpeed(0.5)
    expect(transport.position()).toBeCloseTo(before)
    clock.advance(4)
    expect(transport.position()).toBeCloseTo(before + 2)
    transport.setSpeed(0.75)
    expect(transport.position()).toBeCloseTo(before + 2)
  })

  it('limita la velocidad a 0,5-1,0', () => {
    const { transport } = setup()
    transport.setSpeed(0.1)
    expect(transport.state().speed).toBe(0.5)
    transport.setSpeed(3)
    expect(transport.state().speed).toBe(1)
    expect(() => transport.setSpeed(Number.NaN)).toThrow(RangeError)
  })

  it('seek reubica y sigue reproduciendo desde ahí', () => {
    const { clock, transport } = setup()
    transport.play()
    clock.advance(1)
    transport.seek(20)
    expect(transport.position()).toBeCloseTo(20)
    clock.advance(1)
    expect(transport.position()).toBeCloseTo(21)
  })

  it('seek fuera de rango se acota a [0, duración]', () => {
    const { transport } = setup()
    transport.seek(-5)
    expect(transport.position()).toBe(0)
    transport.seek(999)
    expect(transport.position()).toBe(40)
    expect(() => transport.seek(Number.NaN)).toThrow(RangeError)
  })

  it('al final de la canción sin loop se detiene y avisa', () => {
    const { clock, transport, events } = setup()
    transport.seek(38)
    transport.play()
    clock.advance(5)
    expect(transport.position()).toBe(40)
    expect(transport.state().playing).toBe(false)
    expect(events.filter((e) => e.type === 'end')).toHaveLength(1)
  })

  it('play al final vuelve a empezar desde 0', () => {
    const { clock, transport } = setup()
    transport.seek(40)
    transport.play()
    clock.advance(1)
    expect(transport.position()).toBeCloseTo(1)
  })

  it('la duración sale de la última sección o de la opción', () => {
    const clock = new FakeClock()
    expect(createSongTransport(clock, makeChart()).state().duration).toBe(40)
    const t = createSongTransport(clock, makeChart(), { duration: 200 })
    expect(t.state().duration).toBe(200)
  })
})

describe('loop A-B', () => {
  it('vuelve a A exacto en B y emite un evento de vuelta', () => {
    const { clock, transport, events } = setup()
    transport.setLoop(10, 14)
    transport.seek(10)
    transport.play()
    clock.advance(4)
    expect(transport.position()).toBeCloseTo(10)
    expect(events.filter((e) => e.type === 'loop')).toEqual([
      { type: 'loop', from: 14, to: 10 },
    ])
    clock.advance(1)
    expect(transport.position()).toBeCloseTo(11)
  })

  it('un reloj atrasado que salta varias vueltas emite un solo loop y conserva el excedente', () => {
    let time = 0
    const clock = {
      now: () => time,
      every: () => () => {},
      onFrame: () => () => {},
    }
    const transport = createSongTransport(clock, makeChart())
    const events: TransportEvent[] = []
    transport.subscribe((e) => events.push(e))
    transport.setLoop(10, 12)
    transport.seek(10)
    transport.play()
    time = 5 // dos vueltas y media de golpe
    expect(transport.position()).toBeCloseTo(11)
    expect(events.filter((e) => e.type === 'loop')).toEqual([
      { type: 'loop', from: 12, to: 10 },
    ])
  })

  it('clearLoop asienta la posición antes de sacar el loop', () => {
    const { clock, transport, events } = setup()
    transport.setLoop(10, 12)
    transport.seek(11)
    transport.play()
    clock.advance(1.5) // sin que el timer lo haya notado: ya pasó B
    transport.clearLoop()
    expect(events.filter((e) => e.type === 'loop')).toHaveLength(1)
    expect(transport.position()).toBeCloseTo(10.5)
    clock.advance(1)
    expect(transport.position()).toBeCloseTo(11.5)
  })

  it('con velocidad 0,5 el loop mide el doble en tiempo de reloj', () => {
    const { clock, transport, events } = setup()
    transport.setSpeed(0.5)
    transport.setLoop(10, 12)
    transport.seek(10)
    transport.play()
    clock.advance(3.9)
    expect(events.filter((e) => e.type === 'loop')).toHaveLength(0)
    clock.advance(0.2)
    expect(events.filter((e) => e.type === 'loop')).toHaveLength(1)
  })

  it('un loop en la posición exacta de B no deja pasar de B', () => {
    const { clock, transport } = setup()
    transport.setLoop(10, 14)
    transport.seek(13.99)
    transport.play()
    clock.advance(0.01)
    expect(transport.position()).toBeCloseTo(10, 5)
  })

  it('loopSection fija el loop a la sección', () => {
    const { transport } = setup()
    transport.loopSection('verso')
    expect(transport.state().loop).toEqual({ a: 10, b: 30 })
    expect(() => transport.loopSection('nope')).toThrow(RangeError)
  })

  it('clearLoop saca el loop y la reproducción sigue de largo', () => {
    const { clock, transport } = setup()
    transport.setLoop(10, 12)
    transport.clearLoop()
    transport.seek(11)
    transport.play()
    clock.advance(3)
    expect(transport.position()).toBeCloseTo(14)
    expect(transport.state().loop).toBeNull()
  })

  it('rechaza loops inválidos y acota al rango de la canción', () => {
    const { transport } = setup()
    expect(() => transport.setLoop(5, 5)).toThrow(RangeError)
    expect(() => transport.setLoop(8, 2)).toThrow(RangeError)
    transport.setLoop(-3, 100)
    expect(transport.state().loop).toEqual({ a: 0, b: 40 })
  })

  it('si la posición queda después de B al fijar el loop, salta a A', () => {
    const { transport } = setup()
    transport.seek(20)
    transport.setLoop(5, 10)
    expect(transport.position()).toBe(5)
  })

  it('el loop sobre toda la canción da la vuelta en lugar de terminar', () => {
    const { clock, transport, events } = setup()
    transport.setLoop(0, 40)
    transport.seek(39)
    transport.play()
    clock.advance(2)
    expect(transport.state().playing).toBe(true)
    expect(transport.position()).toBeCloseTo(1)
    expect(events.filter((e) => e.type === 'end')).toHaveLength(0)
  })
})

describe('chart sin secciones', () => {
  it('usa la grilla como duración y, sin nada, 0 sin reproducir', () => {
    const clock = new FakeClock()
    const sinSecciones = {
      sections: [],
    } as unknown as Partial<SongChartContent>
    const conGrid = createSongTransport(clock, makeChart(sinSecciones))
    expect(conGrid.state().duration).toBe(4.5)
    const vacio = createSongTransport(
      clock,
      makeChart({ ...sinSecciones, beat_grid: null }),
    )
    const events: TransportEvent[] = []
    vacio.subscribe((e) => events.push(e))
    expect(vacio.state().duration).toBe(0)
    vacio.play()
    clock.advance(1)
    expect(vacio.state().playing).toBe(false)
    expect(vacio.position()).toBe(0)
    expect(events).toEqual([])
  })
})

describe('suscripción', () => {
  it('permite darse de baja y limpiar el reloj al destruir', () => {
    const clock = new FakeClock()
    const transport = createSongTransport(clock, makeChart())
    const seen: TransportEvent[] = []
    const off = transport.subscribe((e) => seen.push(e))
    transport.play()
    expect(clock.activeTimers).toBe(1)
    off()
    transport.pause()
    expect(seen.map((e) => e.type)).toEqual(['play'])
    transport.play()
    transport.dispose()
    expect(clock.activeTimers).toBe(0)
  })
})

describe('qué suena ahora', () => {
  it('sección actual por tiempo, con bordes y huecos', () => {
    const { transport } = setup()
    expect(transport.sectionIndexAt(0)).toBe(0)
    expect(transport.sectionIndexAt(9.999)).toBe(0)
    expect(transport.sectionIndexAt(10)).toBe(1)
    expect(transport.sectionIndexAt(40)).toBe(2)
    expect(transport.sectionIndexAt(41)).toBeNull()
    expect(transport.sectionIndexAt(-1)).toBeNull()
  })

  it('devuelve null entre secciones con hueco', () => {
    const chart = makeChart({
      sections: [section('a', 0, 5, 10), section('b', 1, 12, 20)],
    })
    const t = createSongTransport(new FakeClock(), chart)
    expect(t.sectionIndexAt(2)).toBeNull()
    expect(t.sectionIndexAt(11)).toBeNull()
    expect(t.sectionIndexAt(12)).toBe(1)
  })

  it('acorde actual: último con t_s <= t dentro de la sección', () => {
    const { transport } = setup()
    expect(transport.chordAt(0)).toMatchObject({
      sectionIndex: 0,
      chordIndex: 0,
    })
    expect(transport.chordAt(4.99)?.chord.name).toBe('C')
    expect(transport.chordAt(5)?.chord.name).toBe('G')
    expect(transport.chordAt(11)).toBeNull() // verso: aún antes de su primer acorde
    expect(transport.chordAt(12)).toMatchObject({
      sectionIndex: 1,
      chordIndex: 0,
    })
    expect(transport.chordAt(35)).toBeNull() // coro sin acordes
  })

  it('beat actual con beat_grid: índice y downbeat', () => {
    const { transport } = setup()
    expect(transport.beatAt(0.5)).toBeNull() // antes del primer beat
    expect(transport.beatAt(1)).toEqual({ index: 0, isDownbeat: true })
    expect(transport.beatAt(1.49)).toEqual({ index: 0, isDownbeat: true })
    expect(transport.beatAt(1.5)).toEqual({ index: 1, isDownbeat: false })
    expect(transport.beatAt(3.2)).toEqual({ index: 4, isDownbeat: true })
    expect(transport.beatAt(4.9)).toEqual({ index: 7, isDownbeat: false })
    expect(transport.beatAt(5.1)).toBeNull() // pasó el último beat + un intervalo
    expect(transport.beatAt(100)).toBeNull()
  })

  it('beat sin downbeats_s: nunca es downbeat', () => {
    const chart = makeChart({ beat_grid: { beats_s: [0, 1, 2] } })
    const t = createSongTransport(new FakeClock(), chart)
    expect(t.beatAt(1.5)).toEqual({ index: 1, isDownbeat: false })
  })

  it('sin beat_grid deriva el beat del bpm y el compás', () => {
    const chart = makeChart({
      beat_grid: null,
      bpm: 120,
      time_signature: '3/4',
    })
    const t = createSongTransport(new FakeClock(), chart)
    expect(t.beatAt(0)).toEqual({ index: 0, isDownbeat: true })
    expect(t.beatAt(0.6)).toEqual({ index: 1, isDownbeat: false })
    expect(t.beatAt(1.5)).toEqual({ index: 3, isDownbeat: true })
    expect(t.beatAt(-1)).toBeNull()
  })

  it('sin beat_grid ni bpm el beat es null', () => {
    const chart = makeChart({ beat_grid: null, bpm: 0 })
    const t = createSongTransport(new FakeClock(), chart)
    expect(t.beatAt(3)).toBeNull()
  })

  it('current() usa la posición del transporte', () => {
    const { clock, transport } = setup()
    transport.seek(11)
    transport.play()
    clock.advance(1.5)
    const now = transport.current()
    expect(now.sectionIndex).toBe(1)
    expect(now.chord?.chord.name).toBe('Am')
    expect(now.beat).toBeNull() // 12,5 s: pasó el final de la grilla
  })
})
