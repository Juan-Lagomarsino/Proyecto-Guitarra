import { describe, expect, it } from 'vitest'
import { sourceOptions, type Availability } from './options'

const reason = (
  id: string,
  availability: Parameters<typeof sourceOptions>[0],
) => sourceOptions(availability).find((o) => o.id === id)?.disabledReason

describe('sourceOptions', () => {
  it('ofrece las cuatro opciones en orden y marca sin guitarra como experimental', () => {
    const options = sourceOptions({
      audio: ['original', 'no_guitar'],
      separation: 'done',
    })
    expect(options.map((o) => o.id)).toEqual([
      'metronome',
      'original',
      'no_guitar',
      'backing',
    ])
    expect(options.every((o) => o.disabledReason === null)).toBe(true)
    expect(options.find((o) => o.id === 'no_guitar')?.experimental).toBe(true)
  })

  it('metrónomo y backing siempre están disponibles', () => {
    const none: Availability = { audio: [], separation: null }
    expect(reason('metronome', none)).toBeNull()
    expect(reason('backing', none)).toBeNull()
  })

  it('original se deshabilita con motivo si no hay audio subido', () => {
    expect(reason('original', { audio: [], separation: null })).toMatch(
      /no hay audio/i,
    )
    expect(reason('original', {})).toMatch(/no hay audio/i)
  })

  it.each([
    ['pending', 'separando…'],
    ['running', 'separando…'],
    ['failed', 'no disponible'],
    [null, 'no disponible'],
    ['done', 'no disponible'],
  ] as const)(
    'sin guitarra con separation %s dice "%s"',
    (separation, text) => {
      expect(reason('no_guitar', { audio: ['original'], separation })).toBe(
        text,
      )
    },
  )

  it('sin guitarra queda habilitada si el audio está, aunque separation sea null', () => {
    expect(
      reason('no_guitar', { audio: ['no_guitar'], separation: null }),
    ).toBeNull()
  })
})
