import { describe, expect, it } from 'vitest'
import { parseChordName } from './chordName'

describe('parseChordName', () => {
  it('lee fundamental, bajo del slash y quinta', () => {
    expect(parseChordName('A/C#')).toEqual({ root: 9, bass: 1, fifth: 7 })
    expect(parseChordName('Bdim')?.fifth).toBe(6)
    expect(parseChordName('Caug')?.fifth).toBe(8)
  })

  it('tolera la barra final sin bajo', () => {
    expect(parseChordName('C/')).toEqual({ root: 0, bass: 0, fifth: 7 })
  })

  it('acepta ° y º como disminuido', () => {
    expect(parseChordName('B°')?.fifth).toBe(6)
    expect(parseChordName('Bº')?.fifth).toBe(6)
  })

  it('C6/9 no es un slash chord', () => {
    expect(parseChordName('C6/9')).toEqual({ root: 0, bass: 0, fifth: 7 })
  })

  it('devuelve null para lo irreconocible', () => {
    expect(parseChordName('N.C.')).toBeNull()
  })
})
