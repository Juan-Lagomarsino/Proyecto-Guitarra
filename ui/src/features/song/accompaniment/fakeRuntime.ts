import type { SongAudioKind } from '../../../api/songs'
import type { BackingEvent } from '../../../backing/types'
import type { BeatClickEvent } from '../../../playback/beatClick'
import { FakeClock } from '../../../playback/fakeClock'
import { FakeStretcher } from '../../../playback/fakeStretcher'
import type { AccompanimentRuntime } from './controller'

/** Runtime falso para tests: reloj manual, stretcher falso y sinks que registran. */
export function createFakeRuntime() {
  const clock = new FakeClock()
  const stretchers: FakeStretcher[] = []
  const beat = { events: [] as BeatClickEvent[], cancels: 0 }
  const backing = { events: [] as BackingEvent[], disposed: 0 }
  const loads: SongAudioKind[] = []
  const fail = { audio: null as Error | null, runtime: null as Error | null }
  /** Latencia de salida (s) que informa el runtime. */
  const latency = { s: 0 }
  /** Si se asigna una promesa, la descarga espera a que resuelva. */
  const hold = { audio: null as Promise<void> | null }
  const created = { runtimes: 0, closed: 0 }
  const runtime: AccompanimentRuntime = {
    clock,
    createStretcher: async () => {
      const stretcher = new FakeStretcher(clock)
      stretchers.push(stretcher)
      return stretcher
    },
    createLoader: (kind) => async () => {
      loads.push(kind)
      await hold.audio
      if (fail.audio) throw fail.audio
      return {} as AudioBuffer
    },
    createBeatSink: () => ({
      sink: (event) => void beat.events.push(event),
      cancel: () => void beat.cancels++,
    }),
    createBackingSink: () => ({
      sink: (event) => void backing.events.push(event),
      cancel: () => undefined,
      dispose: () => void backing.disposed++,
    }),
    outputLatency: () => latency.s,
    close: () => void created.closed++,
  }
  const createRuntime = () => {
    if (fail.runtime) throw fail.runtime
    created.runtimes++
    return runtime
  }
  return {
    clock,
    stretchers,
    beat,
    backing,
    loads,
    fail,
    latency,
    hold,
    created,
    createRuntime,
  }
}
