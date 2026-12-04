import { describe, expect, it } from 'vitest'
import type { SongChartContent } from '../songs/types'
import type { Clock } from './clock'
import { FakeClock } from './fakeClock'
import {
  createSongScheduler,
  type EventSink,
  type SongEvent,
} from './songScheduler'
import { createSongTransport } from './songTransport'

const chart: SongChartContent = {
  instrument: 'electric',
  bpm: 120,
  time_signature: '4/4',
  sections: [
    {
      id: 's',
      name: 's',
      start_s: 0,
      end_s: 20,
      order: 0,
      chord_source: 'detected',
      chords: [],
    },
  ],
}

const every = (step: number, until: number): SongEvent[] =>
  Array.from({ length: Math.floor(until / step) }, (_, i) => ({
    t_s: i * step,
  }))

function setup(events: SongEvent[], lookahead_s = 0.1) {
  const clock = new FakeClock()
  const transport = createSongTransport(clock, chart)
  const played: { t_s: number; when: number; speed: number }[] = []
  let cancels = 0
  const sink: EventSink<SongEvent> = (e, when, speed) =>
    played.push({ t_s: e.t_s, when, speed })
  const scheduler = createSongScheduler({
    transport,
    clock,
    events,
    sink,
    lookahead_s,
    cancel: () => {
      cancels++
    },
  })
  return { clock, transport, played, scheduler, cancels: () => cancels }
}

describe('createSongScheduler', () => {
  it('no agenda nada mientras el transporte está en pausa', () => {
    const { clock, played } = setup(every(0.5, 10))
    clock.advance(2)
    expect(played).toEqual([])
  })

  it('agenda cada evento una sola vez, con su instante de reloj', () => {
    const { clock, transport, played } = setup(every(0.5, 10))
    transport.play()
    clock.advance(2)
    expect(played.map((p) => p.t_s)).toEqual([0, 0.5, 1, 1.5, 2])
    expect(played[1].when).toBeCloseTo(0.5)
    expect(played[0].speed).toBe(1)
  })

  it('a 50 % los eventos quedan al doble de distancia en el reloj', () => {
    const { clock, transport, played } = setup(every(0.5, 10))
    transport.setSpeed(0.5)
    transport.play()
    clock.advance(2)
    expect(played.find((p) => p.t_s === 0.5)?.when).toBeCloseTo(1)
    expect(played.find((p) => p.t_s === 1)?.when).toBeCloseTo(2)
    expect(played.every((p) => p.speed === 0.5)).toBe(true)
  })

  it('el seek cancela lo agendado y sigue desde la nueva posición', () => {
    const { clock, transport, played, cancels } = setup(every(0.5, 10), 1)
    transport.play()
    clock.advance(0.1)
    const before = cancels()
    played.length = 0
    transport.seek(5)
    expect(cancels()).toBeGreaterThan(before)
    clock.advance(0.5)
    expect(played[0].t_s).toBe(5)
    expect(played.every((p) => p.t_s >= 5)).toBe(true)
  })

  it('un cambio de velocidad re-planifica con la velocidad nueva', () => {
    const { clock, transport, played, cancels } = setup(every(0.5, 10), 1)
    transport.play()
    clock.advance(0.2)
    const before = cancels()
    played.length = 0
    transport.setSpeed(0.5)
    expect(cancels()).toBeGreaterThan(before)
    clock.advance(0.5)
    expect(played.length).toBeGreaterThan(0)
    expect(played.every((p) => p.speed === 0.5)).toBe(true)
    expect(played[0].t_s).toBeCloseTo(0.5)
    expect(played[0].when).toBeCloseTo(0.2 + 0.3 / 0.5)
  })

  it('la pausa cancela y no agenda más hasta volver a tocar', () => {
    const { clock, transport, played, cancels } = setup(every(0.5, 10), 1)
    transport.play()
    clock.advance(0.2)
    transport.pause()
    expect(cancels()).toBeGreaterThan(0)
    played.length = 0
    clock.advance(3)
    expect(played).toEqual([])
    transport.play()
    clock.advance(0.1)
    expect(played[0].t_s).toBe(0.5)
  })

  it('respeta la ventana del loop: nada más allá de B, y después de la vuelta, desde A', () => {
    const { clock, transport, played } = setup(every(0.5, 10), 0.1)
    transport.setLoop(2, 3)
    transport.seek(2)
    transport.play()
    clock.advance(2.4)
    expect(played.map((p) => p.t_s)).toEqual([2, 2.5, 2, 2.5, 2])
    expect(played.map((p) => p.when)).toEqual([
      expect.closeTo(0),
      expect.closeTo(0.5),
      expect.closeTo(1),
      expect.closeTo(1.5),
      expect.closeTo(2),
    ])
  })

  it('agenda a través de la vuelta cuando la ventana cruza B', () => {
    const { clock, transport, played } = setup(every(0.5, 10), 1)
    transport.setLoop(2, 3)
    transport.seek(2.8)
    transport.play()
    clock.advance(0.05)
    // Faltan 0,2 s para B: ya está agendado el 2 de la próxima vuelta.
    expect(played.find((p) => p.when > 0.15)?.t_s).toBe(2)
  })

  it('la vuelta del loop no duplica eventos ya agendados', () => {
    const { clock, transport, played } = setup(every(0.5, 10), 1)
    transport.setLoop(2, 3)
    transport.seek(2)
    transport.play()
    clock.advance(4)
    const whens = played.map((p) => p.when.toFixed(6))
    expect(new Set(whens).size).toBe(whens.length)
  })

  it('setEvents reemplaza los eventos y cancela lo pendiente', () => {
    const { clock, transport, played, scheduler, cancels } = setup(
      every(0.5, 10),
      1,
    )
    transport.play()
    clock.advance(0.1)
    const before = cancels()
    played.length = 0
    scheduler.setEvents([{ t_s: 0.7 }])
    expect(cancels()).toBeGreaterThan(before)
    clock.advance(1)
    expect(played.map((p) => p.t_s)).toEqual([0.7])
  })

  it('no agenda eventos de después del final de la canción', () => {
    const { clock, transport, played } = setup([{ t_s: 19.5 }, { t_s: 25 }], 1)
    transport.seek(19)
    transport.play()
    clock.advance(2)
    expect(played.map((p) => p.t_s)).toEqual([19.5])
  })

  it('dispose deja de agendar y libera el reloj', () => {
    const { clock, transport, played, scheduler } = setup(every(0.5, 10))
    transport.play()
    scheduler.dispose()
    played.length = 0
    clock.advance(2)
    expect(played).toEqual([])
    transport.dispose()
    expect(clock.activeTimers).toBe(0)
  })

  it('un tick tardío no agenda eventos con `when` en el pasado', () => {
    let time = 0
    const ticks: (() => void)[] = []
    const clock: Clock = {
      now: () => time,
      every: (fn) => {
        ticks.push(fn)
        return () => undefined
      },
      onFrame: () => () => undefined,
    }
    const transport = createSongTransport(clock, chart)
    const played: { t_s: number; when: number }[] = []
    createSongScheduler({
      transport,
      clock,
      events: every(0.5, 10),
      sink: (e, when) => played.push({ t_s: e.t_s, when }),
      cancel: () => undefined,
    })
    transport.play()
    time = 5 // pestaña dormida: un solo salto grande
    played.length = 0
    ticks.forEach((tick) => tick())
    expect(played.length).toBeGreaterThan(0)
    expect(played.every((p) => p.when >= 5 - 1e-9)).toBe(true)
    expect(played[0].t_s).toBeCloseTo(5)
  })
})
