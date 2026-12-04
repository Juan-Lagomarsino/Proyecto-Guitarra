import { describe, expect, it } from 'vitest'
import {
  engineInputPosition,
  signalsmithOffsetSeconds,
  wrapIntoLoop,
} from './signalsmithStretcher'

describe('signalsmithOffsetSeconds (ADR 0013: 59,5 + 58·velocidad ms)', () => {
  it.each([
    [0.5, 0.0885],
    [0.6, 0.0943],
    [0.75, 0.103],
    [1, 0.1175],
  ])('a velocidad %s da %s s', (speed, expected) => {
    expect(signalsmithOffsetSeconds(speed)).toBeCloseTo(expected, 2)
  })
})

describe('wrapIntoLoop', () => {
  const loop = { a: 10, b: 20 }
  it('deja igual lo que está antes de B o sin loop', () => {
    expect(wrapIntoLoop(5, loop)).toBe(5)
    expect(wrapIntoLoop(19.9, loop)).toBe(19.9)
    expect(wrapIntoLoop(25, null)).toBe(25)
  })
  it('da la vuelta lo que pasa de B', () => {
    expect(wrapIntoLoop(20, loop)).toBe(10)
    expect(wrapIntoLoop(23, loop)).toBe(13)
    expect(wrapIntoLoop(43, loop)).toBe(13)
  })
})

describe('engineInputPosition', () => {
  it('adelanta lo que tarda en oírse: latencia de salida más margen de programación', () => {
    const input = engineInputPosition(
      { position_s: 12, speed: 0.5, loop: null },
      0.04,
      0.1,
    )
    expect(input).toBeCloseTo(12 + 0.14 * 0.5, 9)
  })
  it('si cae pasado B con loop, da la vuelta', () => {
    const input = engineInputPosition(
      { position_s: 19.95, speed: 1, loop: { a: 10, b: 20 } },
      0.04,
      0.1,
    )
    expect(input).toBeCloseTo(10.09, 9)
  })
})
