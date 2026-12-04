import { describe, expect, it } from 'vitest'
import type { SongChartContent } from '../songs/types'
import { createBeatClickSink, generateBeatEvents } from './beatClick'
import { FakeClock } from './fakeClock'
import { createSongScheduler } from './songScheduler'
import { createSongTransport } from './songTransport'

function makeChart(
  overrides: Partial<SongChartContent> = {},
): SongChartContent {
  return {
    instrument: 'electric',
    bpm: 120,
    time_signature: '4/4',
    sections: [
      {
        id: 's',
        name: 's',
        start_s: 0,
        end_s: 4,
        order: 0,
        chord_source: 'detected',
        chords: [],
      },
    ],
    ...overrides,
  }
}

describe('generateBeatEvents (clic)', () => {
  it('sin beat_grid cae al BPM del chart, con acento en cada 1 (4/4)', () => {
    const events = generateBeatEvents(makeChart(), 'click')
    expect(events.map((e) => e.t_s)).toEqual([0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5])
    expect(events.map((e) => e.accent)).toEqual([
      true,
      false,
      false,
      false,
      true,
      false,
      false,
      false,
    ])
    expect(events.every((e) => e.kind === 'click')).toBe(true)
  })

  it('en 3/4 acentúa cada tres beats', () => {
    const events = generateBeatEvents(
      makeChart({ time_signature: '3/4' }),
      'click',
    )
    expect(events.map((e) => e.accent)).toEqual([
      true,
      false,
      false,
      true,
      false,
      false,
      true,
      false,
    ])
  })

  it('con beat_grid sigue los beats reales y acentúa los downbeats', () => {
    const chart = makeChart({
      beat_grid: {
        beats_s: [1, 1.4, 1.9, 2.5, 3.0],
        downbeats_s: [1, 2.5],
      },
    })
    const events = generateBeatEvents(chart, 'click')
    expect(events.map((e) => e.t_s)).toEqual([1, 1.4, 1.9, 2.5, 3.0])
    expect(events.map((e) => e.accent)).toEqual([
      true,
      false,
      false,
      true,
      false,
    ])
  })

  it('con beat_grid sin downbeats cuenta por compás desde el primer beat', () => {
    const chart = makeChart({
      time_signature: '3/4',
      beat_grid: { beats_s: [0, 1, 2, 3], downbeats_s: [] },
    })
    expect(generateBeatEvents(chart, 'click').map((e) => e.accent)).toEqual([
      true,
      false,
      false,
      true,
    ])
  })

  it('sin BPM ni grilla no genera eventos', () => {
    expect(generateBeatEvents(makeChart({ bpm: 0 }), 'click')).toEqual([])
  })
})

describe('generateBeatEvents (batería)', () => {
  const kinds = (chart: SongChartContent) =>
    generateBeatEvents(chart, 'drums').map((e) => e.kind)

  it('4/4: bombo en 1 y 3, redoblante en 2 y 4, hi-hat en todos', () => {
    const events = generateBeatEvents(
      makeChart({ sections: [{ ...makeChart().sections[0], end_s: 2 }] }),
      'drums',
    )
    const at = (t: number) =>
      events.filter((e) => e.t_s === t).map((e) => e.kind)
    expect(at(0)).toEqual(['kick', 'hat'])
    expect(at(0.5)).toEqual(['snare', 'hat'])
    expect(at(1)).toEqual(['kick', 'hat'])
    expect(at(1.5)).toEqual(['snare', 'hat'])
  })

  it('3/4: bombo en 1, hi-hat en 2 y redoblante en 3', () => {
    const chart = makeChart({
      time_signature: '3/4',
      beat_grid: { beats_s: [0, 1, 2, 3], downbeats_s: [0, 3] },
    })
    expect(kinds(chart)).toEqual([
      'kick',
      'hat',
      'hat',
      'snare',
      'hat',
      'kick',
      'hat',
    ])
  })

  it('el bombo del downbeat lleva acento', () => {
    const events = generateBeatEvents(makeChart(), 'drums')
    expect(events.find((e) => e.kind === 'kick' && e.t_s === 0)?.accent).toBe(
      true,
    )
    expect(events.find((e) => e.kind === 'kick' && e.t_s === 1)?.accent).toBe(
      false,
    )
  })

  it('un compás irregular no se sale del patrón: reinicia en el downbeat', () => {
    const chart = makeChart({
      beat_grid: { beats_s: [0, 1, 2, 3, 4, 5], downbeats_s: [0, 5] },
    })
    const kicksAndSnares = generateBeatEvents(chart, 'drums')
      .filter((e) => e.kind !== 'hat')
      .map((e) => e.kind)
    expect(kicksAndSnares).toEqual([
      'kick',
      'snare',
      'kick',
      'snare',
      'kick',
      'kick',
    ])
  })
})

describe('compás detectado más largo que el nominal', () => {
  it('el patrón sigue el compás real: 5 beats entre downbeats en 4/4', () => {
    const chart = makeChart({
      beat_grid: { beats_s: [0, 1, 2, 3, 4, 5], downbeats_s: [0, 5] },
    })
    const events = generateBeatEvents(chart, 'click')
    // El beat 5 del compás (posición 4) se envuelve a 0: acento extra, nunca se pierde el downbeat.
    expect(events.map((e) => e.accent)).toEqual([
      true,
      false,
      false,
      false,
      true,
      true,
    ])
  })
})

describe('createBeatClickSink', () => {
  it('manda los clics al ClickSink con el acento', () => {
    const clicks: [number, boolean][] = []
    let cancelled = 0
    const { sink, cancel } = createBeatClickSink({
      click: (t, a) => clicks.push([t, a]),
      cancel: () => cancelled++,
    })
    sink({ t_s: 0, kind: 'click', accent: true }, 1.5, 1)
    sink({ t_s: 1, kind: 'click', accent: false }, 2, 1)
    cancel()
    expect(clicks).toEqual([
      [1.5, true],
      [2, false],
    ])
    expect(cancelled).toBe(1)
  })

  it('usa drum() si el sink lo ofrece y, si no, cae al clic', () => {
    const drums: [number, string, boolean][] = []
    const clicks: [number, boolean][] = []
    const withDrums = createBeatClickSink({
      click: () => undefined,
      cancel: () => undefined,
      drum: (t, k, a) => drums.push([t, k, a]),
    })
    withDrums.sink({ t_s: 0, kind: 'snare', accent: false }, 1, 1)
    expect(drums).toEqual([[1, 'snare', false]])

    const plain = createBeatClickSink({
      click: (t, a) => clicks.push([t, a]),
      cancel: () => undefined,
    })
    plain.sink({ t_s: 0, kind: 'hat', accent: false }, 1, 1)
    plain.sink({ t_s: 0, kind: 'kick', accent: true }, 1, 1)
    expect(clicks).toEqual([[1, true]])
  })
})

describe('integración con el planificador', () => {
  it('a 50 % los clics salen al doble de distancia y respetan el loop', () => {
    const clock = new FakeClock()
    const chart = makeChart()
    const transport = createSongTransport(clock, chart)
    const clicks: [number, boolean][] = []
    const { sink, cancel } = createBeatClickSink({
      click: (t, a) => clicks.push([t, a]),
      cancel: () => undefined,
    })
    createSongScheduler({
      transport,
      clock,
      events: generateBeatEvents(chart, 'click'),
      sink,
      cancel,
    })
    transport.setSpeed(0.5)
    transport.setLoop(0, 1)
    transport.play()
    clock.advance(3.9)
    expect(clicks.slice(0, 4).map(([t]) => t)).toEqual([
      expect.closeTo(0),
      expect.closeTo(1),
      expect.closeTo(2),
      expect.closeTo(3),
    ])
    expect(clicks.slice(0, 4).map(([, a]) => a)).toEqual([
      true,
      false,
      true,
      false,
    ])
  })

  it('en modo drums sin DrumSink solo suena el bombo, como clic', () => {
    const clicks: [number, boolean][] = []
    const { sink } = createBeatClickSink({
      click: (t, a) => clicks.push([t, a]),
      cancel: () => undefined,
    })
    const chart = makeChart({
      beat_grid: { beats_s: [0, 1, 2, 3], downbeats_s: [0] },
    })
    generateBeatEvents(chart, 'drums').forEach((e) => sink(e, e.t_s, 1))
    expect(clicks).toEqual([
      [0, true],
      [2, false],
    ])
  })
})
