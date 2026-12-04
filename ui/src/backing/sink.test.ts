import { describe, expect, it } from 'vitest'
import { createBackingSink } from './sink'
import type { BackingEvent } from './types'

interface FakeNode {
  kind: string
  starts: number[]
  stops: number[]
  frequency: { value: number; setValueAtTime: () => void }
  connect: (target: unknown) => unknown
  disconnect: () => void
  disconnects: number
  ramps: number[]
  onended?: () => void
  [key: string]: unknown
}

/** AudioContext mínimo: registra qué nodos se crearon y cuándo arrancan/paran. */
function fakeContext(currentTime = 0) {
  const nodes: FakeNode[] = []
  const ramps: number[] = []
  const param = () => ({
    value: 0,
    setValueAtTime() {},
    linearRampToValueAtTime(value: number) {
      ramps.push(value)
    },
    exponentialRampToValueAtTime() {},
    cancelScheduledValues() {},
  })
  const make = (kind: string) => {
    const node: FakeNode = {
      kind,
      starts: [],
      stops: [],
      frequency: param(),
      gain: param(),
      Q: param(),
      type: '',
      buffer: null,
      loop: false,
      connect: (target: unknown) => target,
      disconnects: 0,
      ramps,
      disconnect() {
        node.disconnects++
      },
      start: (t = 0) => node.starts.push(t),
      stop: (t = 0) => node.stops.push(t),
    } as FakeNode
    nodes.push(node)
    return node
  }
  const ctx = {
    currentTime,
    sampleRate: 8000,
    destination: { kind: 'destination' },
    createOscillator: () => make('osc'),
    createGain: () => make('gain'),
    createBiquadFilter: () => make('filter'),
    createBufferSource: () => make('noise'),
    createBuffer: (_c: number, length: number) => ({
      length,
      getChannelData: () => new Float32Array(length),
    }),
  }
  return { ctx: ctx as unknown as AudioContext, nodes }
}

const event = (over: Partial<BackingEvent>): BackingEvent => ({
  t_s: 0,
  instrument: 'bass',
  notes: [40],
  velocity: 0.8,
  dur_s: 1,
  ...over,
})

const oscStarts = (nodes: FakeNode[]) =>
  nodes.filter((n) => n.kind === 'osc').flatMap((n) => n.starts)

describe('createBackingSink', () => {
  it('hace sonar el bajo en el instante pedido', () => {
    const { ctx, nodes } = fakeContext()
    createBackingSink(ctx).sink(event({}), 2, 1)
    expect(oscStarts(nodes)).toEqual([2])
  })

  it('la duración se escala por 1/velocidad', () => {
    const full = fakeContext()
    createBackingSink(full.ctx).sink(event({ dur_s: 1 }), 0, 1)
    const half = fakeContext()
    createBackingSink(half.ctx).sink(event({ dur_s: 1 }), 0, 0.5)
    const stopOf = (nodes: FakeNode[]) =>
      nodes.find((n) => n.kind === 'osc')!.stops[0]
    expect(stopOf(half.nodes) - 0).toBeGreaterThan(stopOf(full.nodes))
    // dur 1 s a la mitad de velocidad dura el doble (más la cola de release).
    expect(stopOf(half.nodes) - stopOf(full.nodes)).toBeCloseTo(1, 1)
  })

  it('un rasgueo reparte las cuerdas en el tiempo, de grave a aguda', () => {
    const { ctx, nodes } = fakeContext()
    createBackingSink(ctx).sink(
      event({ instrument: 'chord', notes: [48, 52, 55] }),
      1,
      1,
    )
    const starts = oscStarts(nodes)
    expect(starts).toHaveLength(3)
    expect(starts[0]).toBe(1)
    expect(starts[1]).toBeGreaterThan(starts[0])
    expect(starts[2]).toBeGreaterThan(starts[1])
  })

  it('la batería suena sin notas', () => {
    const { ctx, nodes } = fakeContext()
    const { sink } = createBackingSink(ctx)
    sink(event({ instrument: 'kick', notes: [] }), 0.5, 1)
    sink(event({ instrument: 'snare', notes: [] }), 0.5, 1)
    sink(event({ instrument: 'hat', notes: [] }), 0.5, 1)
    expect(nodes.some((n) => n.starts.includes(0.5))).toBe(true)
    expect(
      nodes.filter((n) => n.starts.length > 0).length,
    ).toBeGreaterThanOrEqual(3)
  })

  it('si el instante ya pasó, suena de inmediato en lugar de fallar', () => {
    const { ctx, nodes } = fakeContext(5)
    createBackingSink(ctx).sink(event({}), 4, 1)
    expect(oscStarts(nodes)).toEqual([5])
  })

  it('ignora un evento de bajo sin notas', () => {
    const { ctx, nodes } = fakeContext()
    createBackingSink(ctx).sink(event({ notes: [] }), 0, 1)
    expect(oscStarts(nodes)).toEqual([])
  })

  it('cancel corta las voces pendientes y tolera llamarse sin nada', () => {
    const { ctx, nodes } = fakeContext()
    const { sink, cancel } = createBackingSink(ctx)
    expect(() => cancel()).not.toThrow()
    sink(event({}), 3, 1)
    cancel()
    const osc = nodes.find((n) => n.kind === 'osc')!
    expect(osc.stops.at(-1)).toBeLessThan(1)
  })

  it('cancel hace un fade a cero de las voces activas', () => {
    const { ctx, nodes } = fakeContext()
    const { sink, cancel } = createBackingSink(ctx)
    sink(event({}), 0, 1)
    nodes[0].ramps.length = 0
    cancel()
    expect(nodes[0].ramps).toContain(0)
  })

  it('al terminar la voz (onended) se desconectan sus nodos', () => {
    const { ctx, nodes } = fakeContext()
    createBackingSink(ctx).sink(event({}), 0, 1)
    const osc = nodes.find((n) => n.kind === 'osc')!
    const gain = nodes.filter((n) => n.kind === 'gain').at(-1)!
    osc.onended?.()
    expect(osc.disconnects).toBe(1)
    expect(gain.disconnects).toBe(1)
  })

  it('dispose corta las voces y desconecta la salida', () => {
    const { ctx, nodes } = fakeContext()
    const { sink, dispose } = createBackingSink(ctx)
    sink(event({}), 0, 1)
    dispose()
    const master = nodes.find((n) => n.kind === 'gain')!
    expect(master.disconnects).toBe(1)
    expect(nodes.find((n) => n.kind === 'osc')!.stops.at(-1)).toBeLessThan(1)
  })
})
