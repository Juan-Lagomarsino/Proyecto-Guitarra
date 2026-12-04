import { describe, expect, it } from 'vitest'
import type { SongChartContent } from '../songs/types'
import { createAudioSource, DRIFT_TOLERANCE_S } from './audioSource'
import { FakeClock } from './fakeClock'
import { FakeStretcher } from './fakeStretcher'
import { createSongTransport } from './songTransport'

const chart: SongChartContent = {
  instrument: 'electric',
  bpm: 120,
  time_signature: '4/4',
  sections: [
    {
      id: 'verso',
      name: 'verso',
      start_s: 10,
      end_s: 20,
      order: 0,
      chord_source: 'detected',
      chords: [],
    },
    {
      id: 'coro',
      name: 'coro',
      start_s: 20,
      end_s: 40,
      order: 1,
      chord_source: 'detected',
      chords: [],
    },
  ],
}

const BUFFER = { duration: 40 } as AudioBuffer

function setup(load?: (signal: AbortSignal) => Promise<AudioBuffer>) {
  const clock = new FakeClock()
  const transport = createSongTransport(clock, chart)
  const stretcher = new FakeStretcher(clock)
  const source = createAudioSource({
    transport,
    clock,
    stretcher,
    load: load ?? (async () => BUFFER),
  })
  return { clock, transport, stretcher, source }
}

async function ready() {
  const ctx = setup()
  await ctx.source.load()
  return ctx
}

describe('createAudioSource: carga', () => {
  it('pasa de idle a loading a ready y le entrega el buffer al stretcher', async () => {
    const { source, stretcher } = setup()
    const seen: string[] = []
    source.subscribe((s) => seen.push(s.status))
    expect(source.state().status).toBe('idle')
    await source.load()
    expect(seen).toEqual(['loading', 'ready'])
    expect(stretcher.loaded).toEqual([BUFFER])
  })

  it('si la descarga falla queda en error con el motivo', async () => {
    const { source } = setup(async () => {
      throw new Error('404 sin audio')
    })
    await source.load()
    expect(source.state()).toEqual({ status: 'error', error: '404 sin audio' })
  })

  it('si el motor no puede cargar el buffer también queda en error', async () => {
    const { source, stretcher } = setup()
    stretcher.failLoad = new Error('decodificación')
    await source.load()
    expect(source.state().status).toBe('error')
  })

  it('cargar dos veces no descarga dos veces', async () => {
    let calls = 0
    const { source } = setup(async () => {
      calls++
      return BUFFER
    })
    await Promise.all([source.load(), source.load()])
    await source.load()
    expect(calls).toBe(1)
  })

  it('tras un error se puede reintentar', async () => {
    let fail = true
    const { source } = setup(async () => {
      if (fail) throw new Error('red')
      return BUFFER
    })
    await source.load()
    fail = false
    await source.load()
    expect(source.state().status).toBe('ready')
  })
})

describe('createAudioSource: sigue al transporte', () => {
  it('arranca en la posición del transporte con su velocidad', async () => {
    const { transport, stretcher } = await ready()
    transport.seek(12)
    transport.setSpeed(0.5)
    transport.play()
    expect(stretcher.schedules.at(-1)).toEqual({
      position_s: 12,
      speed: 0.5,
      loop: null,
    })
  })

  it('si se apretó play antes de que cargue, arranca al estar listo donde está el transporte', async () => {
    const { transport, stretcher, clock, source } = setup()
    transport.play()
    clock.advance(2)
    expect(stretcher.schedules).toHaveLength(0)
    await source.load()
    expect(stretcher.schedules.at(-1)?.position_s).toBeCloseTo(2, 6)
  })

  it('al pausar silencia y al reanudar vuelve desde donde quedó', async () => {
    const { transport, stretcher, clock } = await ready()
    transport.play()
    clock.advance(3)
    transport.pause()
    expect(stretcher.playing).toBe(false)
    clock.advance(10)
    transport.play()
    expect(stretcher.schedules.at(-1)?.position_s).toBeCloseTo(3, 6)
  })

  it('el seek mientras suena re-programa; en pausa no suena nada', async () => {
    const { transport, stretcher } = await ready()
    transport.seek(5)
    expect(stretcher.schedules).toHaveLength(0)
    transport.play()
    transport.seek(30)
    expect(stretcher.schedules.at(-1)?.position_s).toBe(30)
    expect(stretcher.schedules).toHaveLength(2)
  })

  it('el cambio de velocidad re-programa desde la posición actual', async () => {
    const { transport, stretcher, clock } = await ready()
    transport.play()
    clock.advance(4)
    transport.setSpeed(0.75)
    const last = stretcher.schedules.at(-1)
    expect(last?.speed).toBe(0.75)
    expect(last?.position_s).toBeCloseTo(4, 6)
  })

  it('al cambiar el loop re-programa con el nuevo loop y al limpiarlo sin loop', async () => {
    const { transport, stretcher } = await ready()
    transport.play()
    transport.setLoop(10, 20)
    expect(stretcher.schedules.at(-1)?.loop).toEqual({ a: 10, b: 20 })
    transport.clearLoop()
    expect(stretcher.schedules.at(-1)?.loop).toBeNull()
  })

  it('con loop, el motor da la vuelta solo y la fuente no lo corta', async () => {
    const { transport, stretcher, clock } = await ready()
    transport.loopSection('verso')
    transport.seek(18)
    transport.play()
    const before = stretcher.schedules.length
    clock.advance(5) // cruza B (20) y vuelve a A (10)
    expect(transport.position()).toBeCloseTo(13, 6)
    expect(stretcher.position_s()).toBeCloseTo(13, 6)
    expect(stretcher.schedules).toHaveLength(before)
  })

  it('si el motor no dio la vuelta cuando la dio el transporte, re-sincroniza', async () => {
    const { transport, stretcher, clock } = await ready()
    transport.loopSection('verso')
    transport.seek(18)
    transport.play()
    const before = stretcher.schedules.length
    stretcher.drift = 3
    clock.advance(2.1)
    expect(stretcher.schedules.length).toBeGreaterThan(before)
    expect(stretcher.schedules.at(-1)?.position_s).toBeCloseTo(18.1, 3) // se detecta en el primer chequeo
  })

  it('al terminar la canción silencia', async () => {
    const { transport, stretcher, clock } = await ready()
    transport.seek(39)
    transport.play()
    clock.advance(2)
    expect(stretcher.playing).toBe(false)
  })
})

describe('createAudioSource: deriva', () => {
  it('una deriva mayor a 30 ms re-sincroniza', async () => {
    const { transport, stretcher, clock } = await ready()
    transport.play()
    clock.advance(1)
    const before = stretcher.schedules.length
    stretcher.drift = DRIFT_TOLERANCE_S + 0.01
    clock.advance(0.2)
    expect(stretcher.schedules.length).toBe(before + 1)
    const last = stretcher.schedules.at(-1)
    expect(last?.position_s).toBeCloseTo(1.1, 3) // posición del chequeo que lo detectó
  })

  it('una deriva de hasta 30 ms se deja pasar', async () => {
    const { transport, stretcher, clock } = await ready()
    transport.play()
    clock.advance(1)
    const before = stretcher.schedules.length
    stretcher.drift = DRIFT_TOLERANCE_S - 0.005
    clock.advance(1)
    expect(stretcher.schedules).toHaveLength(before)
  })

  it('la deriva también se controla a 50 % de velocidad', async () => {
    const { transport, stretcher, clock } = await ready()
    transport.setSpeed(0.5)
    transport.play()
    clock.advance(2)
    const before = stretcher.schedules.length
    clock.advance(2)
    expect(stretcher.schedules).toHaveLength(before)
    stretcher.drift = -0.08
    clock.advance(0.2)
    expect(stretcher.schedules.length).toBe(before + 1)
  })

  it('en pausa no controla la deriva', async () => {
    const { stretcher, clock } = await ready()
    stretcher.drift = 1
    clock.advance(1)
    expect(stretcher.schedules).toHaveLength(0)
    expect(clock.activeTimers).toBe(0)
  })
})

describe('createAudioSource: offset del motor y loop circular', () => {
  it('un motor que compensa su offset no dispara re-sincronizaciones', async () => {
    const { transport, stretcher, clock } = await ready()
    transport.play()
    clock.advance(10)
    expect(stretcher.schedules).toHaveLength(1)
  })

  it('un motor sin compensar su offset se detecta como deriva', async () => {
    const { transport, stretcher, clock } = await ready()
    stretcher.compensates = false
    transport.play()
    clock.advance(0.2)
    expect(stretcher.schedules.length).toBeGreaterThan(1)
  })

  it('motor a pocos ms de B y transporte ya en A: delta chico, no re-sincroniza', async () => {
    const { transport, stretcher, clock } = await ready()
    transport.loopSection('verso')
    transport.seek(10)
    transport.play()
    const before = stretcher.schedules.length
    stretcher.drift = 9.996 // motor en B - 4 ms cuando el transporte está en A
    clock.advance(0.1)
    expect(stretcher.position_s()).toBeGreaterThan(19.9)
    expect(transport.position()).toBeLessThan(10.2)
    expect(stretcher.schedules).toHaveLength(before)
  })
})

describe('createAudioSource: dispose', () => {
  it('aborta la descarga en curso y no le entrega el buffer al motor', async () => {
    let signal: AbortSignal | undefined
    let resolve: (b: AudioBuffer) => void = () => {}
    const { source, stretcher } = setup((s) => {
      signal = s
      return new Promise<AudioBuffer>((r) => (resolve = r))
    })
    const loading = source.load()
    source.dispose()
    expect(signal?.aborted).toBe(true)
    resolve(BUFFER)
    await loading
    expect(stretcher.loaded).toHaveLength(0)
  })

  it('silencia, libera el motor, deja de escuchar y no deja timers propios', async () => {
    const { transport, stretcher, clock, source } = await ready()
    transport.play()
    source.dispose()
    expect(stretcher.disposed).toBe(1)
    expect(clock.activeTimers).toBe(1) // solo el del transporte
    const before = stretcher.schedules.length
    transport.seek(5)
    expect(stretcher.schedules).toHaveLength(before)
  })
})
