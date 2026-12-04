import { describe, expect, it } from 'vitest'
import type { ChartChord, ChartSection, SongChartContent } from '../songs/types'
import type { BackingEvent } from './types'
import { generateBacking } from './generate'

const SHAPES: Record<string, ChartChord['shape']> = {
  C: ['x', 3, 2, 0, 1, 0],
  G: [3, 2, 0, 0, 0, 3],
  A: ['x', 0, 2, 2, 2, 0],
  Am: ['x', 0, 2, 2, 1, 0],
}

const chord = (name: string, t_s: number, shapeOf = name): ChartChord => ({
  t_s,
  name,
  shape: SHAPES[shapeOf],
  confidence: 0.9,
})

const section = (over: Partial<ChartSection> = {}): ChartSection => ({
  id: 's1',
  name: 'Verso',
  start_s: 0,
  end_s: 4,
  order: 0,
  chord_source: 'detected',
  chords: [],
  ...over,
})

/** 120 bpm: un beat cada 0,5 s. */
const chart = (over: Partial<SongChartContent> = {}): SongChartContent => ({
  instrument: 'electric',
  bpm: 120,
  sections: [section()],
  ...over,
})

const of = (events: BackingEvent[], instrument: BackingEvent['instrument']) =>
  events.filter((e) => e.instrument === instrument)

const times = (events: BackingEvent[]) =>
  events.map((e) => Number(e.t_s.toFixed(4)))

describe('generateBacking', () => {
  it('devuelve los eventos ordenados por tiempo', () => {
    const events = generateBacking(
      chart({
        sections: [
          section({
            chords: [chord('C', 0), chord('G', 2)],
            strum: { pattern: 'D-DU', pattern_id: 'x', confidence: 1 },
          }),
        ],
      }),
    )
    const sorted = [...events].sort((a, b) => a.t_s - b.t_s)
    expect(events).toEqual(sorted)
    expect(events.length).toBeGreaterThan(0)
  })

  it('sección sin acordes: solo batería', () => {
    const events = generateBacking(chart())
    expect(new Set(events.map((e) => e.instrument))).toEqual(
      new Set(['kick', 'snare', 'hat']),
    )
  })

  it('batería 4/4: bombo en 1 y 3, caja en 2 y 4', () => {
    const events = generateBacking(chart({ sections: [section({ end_s: 2 })] }))
    expect(times(of(events, 'kick'))).toEqual([0, 1])
    expect(times(of(events, 'snare'))).toEqual([0.5, 1.5])
  })

  it('compás 3/4: bombo en 1 y caja en 3, con el compás de 3 beats', () => {
    const events = generateBacking(
      chart({ time_signature: '3/4', sections: [section({ end_s: 3 })] }),
    )
    expect(times(of(events, 'kick'))).toEqual([0, 1.5])
    expect(times(of(events, 'snare'))).toEqual([1, 2.5])
  })

  it('el hi-hat va a corcheas si el rasgueo es denso y a negras si no', () => {
    const base = section({ end_s: 1 })
    const dense = generateBacking(
      chart({
        sections: [
          {
            ...base,
            strum: { pattern: 'D-DU-UDU', pattern_id: 'x', confidence: 1 },
          },
        ],
      }),
    )
    const sparse = generateBacking(chart({ sections: [base] }))
    expect(times(of(dense, 'hat'))).toEqual([0, 0.25, 0.5, 0.75])
    expect(times(of(sparse, 'hat'))).toEqual([0, 0.5])
  })

  it('sigue la grilla real de beats, no el bpm fijo', () => {
    const events = generateBacking(
      chart({
        bpm: 120,
        beat_grid: { beats_s: [0, 0.5, 1.2, 1.7, 2.2, 2.7, 3.2, 3.7, 4.2] },
        sections: [section({ end_s: 4 })],
      }),
    )
    // Beat 2 (compás 1, beat 3) cae en 1,2 y no en 1,0.
    expect(times(of(events, 'kick')).slice(0, 2)).toEqual([0, 1.2])
  })

  it('usa los downbeats del grid cuando el primer compás es incompleto', () => {
    const events = generateBacking(
      chart({
        beat_grid: {
          beats_s: [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4],
          downbeats_s: [1, 3],
        },
        sections: [section({ end_s: 4 })],
      }),
    )
    // Compás desde 1,0: bombo en 1,0 y 2,0; y el anacrusa (0 y 0,5) cuenta hacia atrás.
    expect(times(of(events, 'kick'))).toContain(1)
    expect(times(of(events, 'kick'))).toContain(2)
    expect(times(of(events, 'kick'))).toContain(3)
    expect(times(of(events, 'snare'))).toContain(1.5)
  })

  describe('bajo', () => {
    it('toca la fundamental en el 1 y la quinta en el 3', () => {
      const events = generateBacking(
        chart({
          sections: [section({ end_s: 2, chords: [chord('C', 0)] })],
        }),
      )
      const bass = of(events, 'bass')
      expect(times(bass)).toEqual([0, 1])
      // C2 = 36, G2 = 43
      expect(bass.map((e) => e.notes)).toEqual([[36], [43]])
    })

    it('cambio de acorde a mitad de compás: el bajo cambia en ese beat con la fundamental nueva', () => {
      const events = generateBacking(
        chart({
          sections: [
            section({
              end_s: 2,
              chords: [chord('C', 0), chord('G', 1)],
            }),
          ],
        }),
      )
      const bass = of(events, 'bass')
      expect(times(bass)).toEqual([0, 1])
      // beat 3 ya es G: toca su fundamental (G1 = 31), no la quinta de C
      expect(bass.map((e) => e.notes[0])).toEqual([36, 31])
    })

    it('cambio de acorde en un beat débil: suena la fundamental nueva ahí', () => {
      const events = generateBacking(
        chart({
          sections: [
            section({
              end_s: 2,
              chords: [chord('C', 0), chord('G', 1.5)],
            }),
          ],
        }),
      )
      const bass = of(events, 'bass')
      expect(times(bass)).toEqual([0, 1, 1.5])
      expect(bass.map((e) => e.notes[0])).toEqual([36, 43, 31])
    })

    it('acorde con bajo A/C#: el bajo toca C# y la quinta es la del acorde (E)', () => {
      const events = generateBacking(
        chart({
          sections: [
            section({
              end_s: 2,
              chords: [chord('A/C#', 0, 'A')],
            }),
          ],
        }),
      )
      const bass = of(events, 'bass')
      // C#2 = 37 ; E2 = 40
      expect(bass.map((e) => e.notes[0])).toEqual([37, 40])
    })

    it('acorde disminuido: quinta bemol', () => {
      const events = generateBacking(
        chart({
          sections: [section({ end_s: 2, chords: [chord('Bdim', 0, 'Am')] })],
        }),
      )
      // B1 = 35 ; F2 = 41
      expect(of(events, 'bass').map((e) => e.notes[0])).toEqual([35, 41])
    })

    it('un nombre irreconocible no genera bajo pero sí los acordes', () => {
      const events = generateBacking(
        chart({
          sections: [section({ end_s: 1, chords: [chord('N.C.', 0, 'C')] })],
        }),
      )
      expect(of(events, 'bass')).toEqual([])
      expect(of(events, 'chord').length).toBeGreaterThan(0)
    })

    it('antes del primer acorde no hay bajo', () => {
      const events = generateBacking(
        chart({ sections: [section({ end_s: 2, chords: [chord('C', 1)] })] }),
      )
      expect(times(of(events, 'bass'))).toEqual([1])
    })
  })

  describe('acordes', () => {
    it('rasgueo: abajo de grave a agudo, arriba con las cuerdas agudas en sentido inverso', () => {
      const events = generateBacking(
        chart({
          sections: [
            section({
              end_s: 1,
              chords: [chord('C', 0)],
              strum: { pattern: 'DU--', pattern_id: 'x', confidence: 1 },
            }),
          ],
        }),
      )
      const strums = of(events, 'chord')
      expect(times(strums)).toEqual([0, 0.5])
      // C: x32010 => 48, 52, 55, 60, 64
      expect(strums[0].notes).toEqual([48, 52, 55, 60, 64])
      expect(strums[1].notes).toEqual([64, 60, 55])
      expect(strums[0].velocity).toBeGreaterThan(strums[1].velocity)
    })

    it('el acento sube la velocidad', () => {
      const events = generateBacking(
        chart({
          sections: [
            section({
              end_s: 2,
              chords: [chord('C', 0)],
              strum: {
                pattern: 'DD',
                accent: [1],
                pattern_id: 'x',
                confidence: 1,
              },
            }),
          ],
        }),
      )
      const [first, second] = of(events, 'chord')
      expect(second.velocity).toBeGreaterThan(first.velocity)
    })

    it('el patrón sigue el compás: la cadencia se repite cada compás', () => {
      const events = generateBacking(
        chart({
          sections: [
            section({
              end_s: 4,
              chords: [chord('C', 0)],
              strum: { pattern: 'D-D-', pattern_id: 'x', confidence: 1 },
            }),
          ],
        }),
      )
      expect(times(of(events, 'chord'))).toEqual([0, 1, 2, 3])
    })

    it('respeta beats_per_cycle', () => {
      const events = generateBacking(
        chart({
          sections: [
            section({
              end_s: 2,
              chords: [chord('C', 0)],
              strum: {
                pattern: 'DU',
                beats_per_cycle: 1,
                pattern_id: 'x',
                confidence: 1,
              },
            }),
          ],
        }),
      )
      expect(times(of(events, 'chord'))).toEqual([
        0, 0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75,
      ])
    })

    it('en el cambio a mitad de compás el patrón sigue con el acorde nuevo', () => {
      const events = generateBacking(
        chart({
          sections: [
            section({
              end_s: 2,
              chords: [chord('C', 0), chord('G', 1)],
              strum: { pattern: 'D-D-', pattern_id: 'x', confidence: 1 },
            }),
          ],
        }),
      )
      const strums = of(events, 'chord')
      expect(times(strums)).toEqual([0, 1])
      expect(strums[0].notes[0]).toBe(48) // C
      expect(strums[1].notes[0]).toBe(43) // G: 3 en la 6a = G2
    })

    it('sin patrón: un rasgueo hacia abajo por beat', () => {
      const events = generateBacking(
        chart({ sections: [section({ end_s: 2, chords: [chord('C', 0)] })] }),
      )
      expect(times(of(events, 'chord'))).toEqual([0, 0.5, 1, 1.5])
    })

    it('guitarra clásica con arpegio: p-i-m-a repartido en el compás', () => {
      const events = generateBacking(
        chart({
          instrument: 'classical',
          sections: [
            section({
              end_s: 2,
              chords: [chord('C', 0)],
              arpeggio: { pattern: 'p-i-m-a', pattern_id: 'x', confidence: 1 },
              strum: { pattern: 'D-D-', pattern_id: 'x', confidence: 1 },
            }),
          ],
        }),
      )
      const arpeggio = of(events, 'chord')
      expect(times(arpeggio)).toEqual([0, 0.5, 1, 1.5])
      // p: cuerda más grave tocada (A, traste 3 = 48); i: cuerda 3 (G, 0 = 55); m: cuerda 2 (B, 1 = 60); a: cuerda 1 (64)
      expect(arpeggio.map((e) => e.notes)).toEqual([[48], [55], [60], [64]])
    })

    it('la guitarra eléctrica ignora el arpegio', () => {
      const events = generateBacking(
        chart({
          sections: [
            section({
              end_s: 1,
              chords: [chord('C', 0)],
              arpeggio: { pattern: 'p-i-m-a', pattern_id: 'x', confidence: 1 },
              strum: { pattern: 'D---', pattern_id: 'x', confidence: 1 },
            }),
          ],
        }),
      )
      expect(of(events, 'chord')[0].notes.length).toBe(5)
    })

    it('acorde con todas las cuerdas apagadas no suena', () => {
      const muted = {
        ...chord('C', 0),
        shape: ['x', 'x', 'x', 'x', 'x', 'x'] as ChartChord['shape'],
      }
      const events = generateBacking(
        chart({ sections: [section({ end_s: 1, chords: [muted] })] }),
      )
      expect(of(events, 'chord')).toEqual([])
    })

    it('la cejilla sube las cuerdas que cubre', () => {
      const barre = {
        ...chord('Bm', 0, 'Am'),
        shape: ['x', 2, 4, 4, 3, 2] as ChartChord['shape'],
        barre: { fret: 2, from_string: 5, to_string: 1 },
      }
      const events = generateBacking(
        chart({
          sections: [
            section({
              end_s: 1,
              chords: [barre],
              strum: { pattern: 'D---', pattern_id: 'x', confidence: 1 },
            }),
          ],
        }),
      )
      expect(of(events, 'chord')[0].notes).toEqual([47, 54, 59, 62, 66])
    })
  })

  describe('capo', () => {
    it('con capo 2 los acordes y el arpegio suenan 2 semitonos arriba de la forma', () => {
      const withCapo = (instrument: SongChartContent['instrument']) =>
        generateBacking(
          chart({
            instrument,
            capo: 2,
            sections: [
              section({
                end_s: 2,
                chords: [chord('D', 0, 'C')],
                arpeggio: {
                  pattern: 'p-i-m-a',
                  pattern_id: 'x',
                  confidence: 1,
                },
                strum: { pattern: 'D---', pattern_id: 'x', confidence: 1 },
              }),
            ],
          }),
        )
      // forma C (x32010) + capo 2 = D; el bajo sale del nombre: D2 = 38
      const strum = of(withCapo('electric'), 'chord')[0].notes
      expect(strum).toEqual([50, 54, 57, 62, 66])
      expect(of(withCapo('electric'), 'bass')[0].notes).toEqual([38])
      const arpeggio = of(withCapo('classical'), 'chord').map((e) => e.notes[0])
      expect(arpeggio).toEqual([50, 57, 62, 66])
    })
  })

  describe('duración y límites', () => {
    it('dur_s va en segundos de canción y no pasa del siguiente acorde', () => {
      const events = generateBacking(
        chart({
          sections: [
            section({
              end_s: 2,
              chords: [chord('C', 0), chord('G', 0.5)],
              strum: { pattern: 'D---', pattern_id: 'x', confidence: 1 },
            }),
          ],
        }),
      )
      const [first] = of(events, 'chord')
      expect(first.dur_s).toBeCloseTo(0.5)
    })

    it('no genera nada fuera de las secciones', () => {
      const events = generateBacking(
        chart({
          sections: [
            section({ start_s: 1, end_s: 2, chords: [chord('C', 1)] }),
          ],
        }),
      )
      expect(Math.min(...events.map((e) => e.t_s))).toBeGreaterThanOrEqual(1)
      expect(Math.max(...events.map((e) => e.t_s))).toBeLessThan(2)
    })

    it('las secciones se recorren por tiempo aunque vengan desordenadas', () => {
      const events = generateBacking(
        chart({
          sections: [
            section({ id: 'b', start_s: 2, end_s: 4, order: 0 }),
            section({ id: 'a', start_s: 0, end_s: 2, order: 1 }),
          ],
        }),
      )
      expect(times(events)).toEqual([...times(events)].sort((a, b) => a - b))
      expect(times(of(events, 'kick'))).toEqual([0, 1, 2, 3])
    })

    it('permite apagar instrumentos', () => {
      const events = generateBacking(
        chart({ sections: [section({ end_s: 2, chords: [chord('C', 0)] })] }),
        { drums: false, chords: false },
      )
      expect(new Set(events.map((e) => e.instrument))).toEqual(
        new Set(['bass']),
      )
    })
  })
})
