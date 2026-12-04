import { describe, expect, it } from 'vitest'
import type {
  ChartChord,
  ChartSection,
  SongChartContent,
} from '../../songs/types'
import {
  beatPosition,
  buildSectionTab,
  chordIndexAt,
  chordNotation,
  sectionAt,
  tabCursor,
} from './songFollow'

const C: ChartChord = {
  t_s: 1,
  name: 'C',
  shape: ['x', 3, 2, 0, 1, 0],
  confidence: 1,
}
// Beat 8 de la sección (segundo 5).
const G: ChartChord = {
  t_s: 5,
  name: 'G',
  shape: [3, 2, 0, 0, 0, 3],
  confidence: 1,
}

function makeSection(overrides: Partial<ChartSection> = {}): ChartSection {
  return {
    id: 'verso',
    name: 'Verso',
    start_s: 1,
    end_s: 9,
    order: 0,
    chord_source: 'detected',
    chords: [C, G],
    strum: {
      pattern: 'D-DU-UDU',
      beats_per_cycle: 4,
      pattern_id: 'p',
      confidence: 1,
    },
    ...overrides,
  }
}

/** 120 bpm: un beat cada 0,5 s desde el segundo 1. */
function makeChart(section = makeSection()): SongChartContent {
  return {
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
    sections: [section],
  }
}

/** Segundo de canción del beat `b` de la sección (origen en el segundo 1). */
const at = (b: number) => 1 + b * 0.5

const uniqueBeats = (events: { t: number }[]) => [
  ...new Set(events.map((e) => e.t)),
]

describe('beatPosition', () => {
  it('interpola con la grilla y extrapola con los bordes', () => {
    const chart = makeChart()
    expect(beatPosition(chart, 1)).toBeCloseTo(0)
    expect(beatPosition(chart, 1.75)).toBeCloseTo(1.5)
    expect(beatPosition(chart, 0.5)).toBeCloseTo(-1)
  })

  it('sin grilla usa el bpm', () => {
    const chart = { ...makeChart(), beat_grid: null }
    expect(beatPosition(chart, 3)).toBeCloseTo(6)
  })
})

describe('sección y acorde actuales', () => {
  it('sectionAt devuelve la sección o null fuera de todas', () => {
    const chart = makeChart()
    expect(sectionAt(chart, 0.5)).toBeNull()
    expect(sectionAt(chart, 1)?.id).toBe('verso')
    expect(sectionAt(chart, 9)).toBeNull()
  })

  it('chordIndexAt cambia exactamente en t_s del acorde', () => {
    const section = makeSection()
    expect(chordIndexAt(section, 0.9)).toBeNull()
    expect(chordIndexAt(section, 1)).toBe(0)
    expect(chordIndexAt(section, 4.999)).toBe(0)
    expect(chordIndexAt(section, 5)).toBe(1)
    expect(chordIndexAt(section, 8.5)).toBe(1)
    expect(chordIndexAt(section, 9)).toBeNull()
  })
})

describe('tab de la sección', () => {
  it('arma un evento por cuerda que suena en cada golpe del patrón', () => {
    const tab = buildSectionTab(makeChart(), makeSection())!
    const events = tab.pages[0].notation.events!
    // D-DU-UDU: golpes en las celdas 0, 2, 3, 5, 6, 7 (media negra cada una).
    expect(uniqueBeats(events.filter((e) => e.t < 4))).toEqual([
      0, 1, 1.5, 2.5, 3, 3.5,
    ])
    // C: la cuerda 6 está silenciada ('x'): 5 cuerdas, de la 5 a la 1.
    expect(
      events.filter((e) => e.t === 0).map((e) => [e.string, e.fret]),
    ).toEqual([
      [5, 3],
      [4, 2],
      [3, 0],
      [2, 1],
      [1, 0],
    ])
  })

  it('sin rasgueo hay un golpe por cambio de acorde', () => {
    const section = makeSection({ strum: null })
    const tab = buildSectionTab(makeChart(section), section)!
    expect(uniqueBeats(tab.pages[0].notation.events!)).toEqual([0, 8])
  })

  it('devuelve null si la sección no tiene acordes', () => {
    const section = makeSection({ chords: [] })
    expect(buildSectionTab(makeChart(section), section)).toBeNull()
  })

  it('una sección larga se reparte en páginas de ciclos completos', () => {
    const section = makeSection({ end_s: at(40) })
    const tab = buildSectionTab(makeChart(section), section)!
    // 40 beats, páginas de 16 beats (4 ciclos de 4): 3 páginas.
    expect(tab.pages).toHaveLength(3)
    expect(tab.pages[1].notation.events![0].t).toBe(0)
  })

  it('el índice activo cambia en el t_s exacto de cada golpe', () => {
    const chart = makeChart()
    const section = makeSection()
    const tab = buildSectionTab(chart, section)!
    const events = tab.pages[0].notation.events!
    const beatOf = (t_s: number) => {
      const { index } = tabCursor(tab, chart, section, t_s)
      return index === null ? null : events[index].t
    }
    expect(beatOf(at(0) - 0.01)).toBeNull()
    expect(beatOf(at(0))).toBe(0)
    expect(beatOf(at(1) - 0.001)).toBe(0)
    expect(beatOf(at(1))).toBe(1)
    expect(beatOf(at(1.5))).toBe(1.5)
    // el golpe se sostiene en los huecos hasta que arranca el siguiente
    expect(beatOf(at(2.2))).toBe(1.5)
    // el segundo ciclo repite el patrón
    expect(beatOf(at(4))).toBe(4)
  })

  it('pasa de página al terminar el ciclo de la anterior', () => {
    const section = makeSection({ end_s: at(40), chords: [C] })
    const chart = makeChart(section)
    const tab = buildSectionTab(chart, section)!
    expect(tabCursor(tab, chart, section, at(15.9)).page).toBe(0)
    const next = tabCursor(tab, chart, section, at(16))
    expect(next.page).toBe(1)
    expect(tab.pages[1].notation.events![next.index!].t).toBe(0)
  })

  it('fuera de la sección no hay índice activo', () => {
    const chart = makeChart()
    const section = makeSection()
    const tab = buildSectionTab(chart, section)!
    expect(tabCursor(tab, chart, section, 9).index).toBeNull()
    expect(tabCursor(tab, chart, section, 0).index).toBeNull()
  })

  it('el acorde de cada golpe es el vigente en ese beat', () => {
    const tab = buildSectionTab(makeChart(), makeSection())!
    const atBeat8 = tab.pages[0].notation.events!.filter((e) => e.t === 8)
    // G: [3,2,0,0,0,3] -> cuerda 6 traste 3
    expect(atBeat8[0]).toMatchObject({ string: 6, fret: 3 })
  })
})

describe('notación del mástil', () => {
  it('muestra la forma del acorde con su tónica', () => {
    const notation = chordNotation(C, 0)
    expect(notation.tonic).toBe('C')
    expect(notation.events!.map((e) => [e.string, e.fret])).toEqual([
      [5, 3],
      [4, 2],
      [3, 0],
      [2, 1],
      [1, 0],
    ])
  })

  it('con capo no declara tónica (la forma se lee desde el capo)', () => {
    expect(chordNotation(C, 2).tonic).toBeNull()
  })
})
