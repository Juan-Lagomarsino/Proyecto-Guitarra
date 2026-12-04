import type { SongAudioKind } from '../../../api/songs'
import { generateBacking } from '../../../backing/generate'
import type { BackingSink } from '../../../backing/sink'
import type { BackingEvent } from '../../../backing/types'
import { createAudioSource } from '../../../playback/audioSource'
import type { AudioSourceState } from '../../../playback/audioSource'
import {
  generateBeatEvents,
  type BeatClickEvent,
  type BeatMode,
} from '../../../playback/beatClick'
import type { Clock } from '../../../playback/clock'
import {
  createSongScheduler,
  type EventSink,
  type SongEvent,
} from '../../../playback/songScheduler'
import {
  createSongTransport,
  type LoopRange,
  type SongTransport,
  type TransportEvent,
} from '../../../playback/songTransport'
import type { Stretcher } from '../../../playback/stretcher'
import type { SongChartContent } from '../../../songs/types'
import { sourceOptions, type Availability, type SourceId } from './options'

export type { BeatMode, SourceId }

/** Todo lo que necesita Web Audio, detrás de una interfaz para poder probar con falsos. */
export interface AccompanimentRuntime {
  clock: Clock
  createStretcher(): Promise<Stretcher>
  createLoader(
    kind: SongAudioKind,
  ): (signal: AbortSignal) => Promise<AudioBuffer>
  createBeatSink(): { sink: EventSink<BeatClickEvent>; cancel: () => void }
  createBackingSink(): BackingSink
  /** Segundos que tarda el sonido en salir a los auriculares (0 si no se sabe). */
  outputLatency(): number
  /** Cierra el AudioContext. */
  close(): void
}

export interface AccompanimentOptions {
  chart: SongChartContent
  availability?: Availability
  /** Se llama en el primer gesto del usuario (política de autoplay), una sola vez por arranque. */
  createRuntime: () => AccompanimentRuntime
}

export interface LoopMarks {
  a: number | null
  b: number | null
}

export type AudioLoadState = AudioSourceState

export interface AccompanimentState {
  /** Ya hay AudioContext y transporte. */
  started: boolean
  playing: boolean
  speed: number
  duration: number
  loop: LoopRange | null
  /** Extremos marcados a mano; puede haber solo uno hasta completar el par. */
  marks: LoopMarks
  source: SourceId
  beatMode: BeatMode
  /** Estado de la descarga del audio (solo para original / sin guitarra). */
  audio: AudioLoadState
  availability: Availability
}

export interface AccompanimentController {
  state(): AccompanimentState
  subscribe(listener: () => void): () => void
  /** Posición del transporte en segundos de canción (0 antes del primer gesto). */
  position(): number
  /**
   * Posición que se OYE: la del transporte menos la latencia de salida cuando suena por
   * el planificador (metrónomo, batería, backing). El original y "sin guitarra" ya salen
   * adelantados por el motor de time-stretch, así que su posición del transporte es la que se oye.
   */
  heardPosition(): number
  /** Avisa la posición que se oye, cuadro a cuadro mientras suena y en cada seek / pausa. */
  subscribePosition(listener: (position: number) => void): () => void
  /** Transporte (null antes del primer gesto): lo leen el resaltado del mástil y la tab. */
  transport(): SongTransport | null
  play(): void
  pause(): void
  toggle(): void
  seek(seconds: number): void
  setSpeed(speed: number): void
  setSource(source: SourceId): void
  setBeatMode(mode: BeatMode): void
  loopSection(sectionId: string): void
  markA(): void
  markB(): void
  clearLoop(): void
  /** Reintenta la descarga del audio tras un error. */
  retryAudio(): void
  setChart(chart: SongChartContent): void
  setAvailability(availability: Availability): void
  /** Libera audio y transporte. El controlador puede volver a arrancar con un nuevo gesto. */
  dispose(): void
}

interface ActiveSource {
  dispose(): void
}

const IDLE: AudioLoadState = { status: 'idle' }

const chartDuration = (chart: SongChartContent) =>
  Math.max(0, ...chart.sections.map((s) => s.end_s))

const errorMessage = (error: unknown) =>
  error instanceof Error ? error.message : String(error)

export function createAccompanimentController(
  options: AccompanimentOptions,
): AccompanimentController {
  let chart = options.chart
  let availability: Availability = options.availability ?? {}
  let runtime: AccompanimentRuntime | null = null
  let transport: SongTransport | null = null
  let unsubscribeTransport: (() => void) | null = null
  let active: ActiveSource | null = null
  let stopFrames: (() => void) | null = null
  let activation = 0
  let source: SourceId = 'metronome'
  let beatMode: BeatMode = 'click'
  let audio: AudioLoadState = IDLE
  let marks: LoopMarks = { a: null, b: null }
  const buffers = new Map<SongAudioKind, AudioBuffer>()
  const listeners = new Set<() => void>()
  const positionListeners = new Set<(position: number) => void>()
  let snapshot = computeState()

  function computeState(): AccompanimentState {
    const t = transport?.state()
    return {
      started: t !== undefined,
      playing: t?.playing ?? false,
      speed: t?.speed ?? 1,
      duration: t?.duration ?? chartDuration(chart),
      loop: t?.loop ?? null,
      marks,
      source,
      beatMode,
      audio,
      availability,
    }
  }

  const position = () => transport?.position() ?? 0

  const isScheduled = () => source === 'metronome' || source === 'backing'

  function heardPosition(): number {
    if (!transport) return 0
    const at = transport.position()
    const { playing, speed, loop } = transport.state()
    if (!playing || !isScheduled()) return at
    let heard = at - runtime!.outputLatency() * speed
    // Recién dio la vuelta el loop: lo que se oye todavía es el final.
    if (loop && heard < loop.a && at >= loop.a) heard += loop.b - loop.a
    return Math.max(0, heard)
  }

  function emitPosition(): void {
    const now = heardPosition()
    ;[...positionListeners].forEach((l) => l(now))
  }

  /** Mientras suena, avisa la posición en cada cuadro del reloj. */
  function syncFrames(): void {
    const playing = snapshot.playing
    if (playing && !stopFrames && runtime) {
      stopFrames = runtime.clock.onFrame(emitPosition)
    } else if (!playing && stopFrames) {
      stopFrames()
      stopFrames = null
    }
    emitPosition()
  }

  function refresh(): void {
    snapshot = computeState()
    ;[...listeners].forEach((l) => l())
    syncFrames()
  }

  function onTransportEvent(event: TransportEvent): void {
    if (event.type === 'loopchange' && event.loop) {
      marks = { a: event.loop.a, b: event.loop.b }
    }
    refresh()
  }

  // --- fuentes de sonido -------------------------------------------------

  function scheduled<E extends SongEvent>(
    events: (chart: SongChartContent) => readonly E[],
    sinkOf: { sink: EventSink<E>; cancel: () => void },
    release: () => void = () => undefined,
  ): ActiveSource {
    const scheduler = createSongScheduler({
      transport: transport!,
      clock: runtime!.clock,
      events: events(chart),
      sink: sinkOf.sink,
      cancel: sinkOf.cancel,
    })
    return {
      dispose() {
        scheduler.dispose()
        release()
      },
    }
  }

  function loaderFor(kind: SongAudioKind) {
    const download = runtime!.createLoader(kind)
    return async (signal: AbortSignal) => {
      const cached = buffers.get(kind)
      if (cached) return cached
      const buffer = await download(signal)
      buffers.set(kind, buffer)
      return buffer
    }
  }

  async function activateAudio(kind: SongAudioKind, token: number) {
    const setAudio = (next: AudioLoadState) => {
      if (token !== activation) return
      audio = next
      refresh()
    }
    setAudio({ status: 'loading' })
    let stretcher: Stretcher
    try {
      stretcher = await runtime!.createStretcher()
    } catch (error) {
      setAudio({ status: 'error', error: errorMessage(error) })
      return
    }
    if (token !== activation) {
      stretcher.dispose()
      return
    }
    const audioSource = createAudioSource({
      transport: transport!,
      clock: runtime!.clock,
      stretcher,
      load: loaderFor(kind),
    })
    active = { dispose: () => audioSource.dispose() }
    audioSource.subscribe(setAudio)
    void audioSource.load()
  }

  function activate(): void {
    const token = ++activation
    active?.dispose()
    active = null
    audio = IDLE
    if (source === 'metronome') {
      active = scheduled(
        (c) => generateBeatEvents(c, beatMode),
        runtime!.createBeatSink(),
      )
    } else if (source === 'backing') {
      const backing = runtime!.createBackingSink()
      active = scheduled<BackingEvent>(generateBacking, backing, () =>
        backing.dispose(),
      )
    } else {
      void activateAudio(source as SongAudioKind, token)
    }
    refresh()
  }

  // --- arranque ----------------------------------------------------------

  function build(): SongTransport {
    transport = createSongTransport(runtime!.clock, chart)
    unsubscribeTransport = transport.subscribe(onTransportEvent)
    activate()
    return transport
  }

  /** Todas las acciones del usuario pasan por acá: el primer gesto crea el audio. */
  function ensure(): SongTransport | null {
    if (transport) return transport
    try {
      runtime = options.createRuntime()
    } catch (error) {
      runtime = null
      audio = { status: 'error', error: errorMessage(error) }
      refresh()
      return null
    }
    return build()
  }

  function teardownTransport(): void {
    activation++
    active?.dispose()
    active = null
    unsubscribeTransport?.()
    unsubscribeTransport = null
    transport?.dispose()
    transport = null
  }

  function rebuildKeepingState(): void {
    const previous = transport!.state()
    teardownTransport()
    const next = build()
    next.seek(previous.position)
    next.setSpeed(previous.speed)
    if (previous.loop) next.setLoop(previous.loop.a, previous.loop.b)
    if (previous.playing) next.play()
  }

  // --- marcas A-B --------------------------------------------------------

  function mark(which: keyof LoopMarks): void {
    const t = ensure()
    if (!t) return
    marks = { ...marks, [which]: t.position() }
    const { a, b } = marks
    if (a === null || b === null) return refresh()
    if (a < b) {
      t.setLoop(a, b)
    } else {
      // Par inválido: queda solo el extremo recién marcado.
      marks = which === 'a' ? { a, b: null } : { a: null, b }
      t.clearLoop()
    }
    refresh()
  }

  return {
    state: () => snapshot,
    position,
    heardPosition,
    transport: () => transport,
    subscribe(listener) {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    subscribePosition(listener) {
      positionListeners.add(listener)
      return () => positionListeners.delete(listener)
    },
    play: () => ensure()?.play(),
    pause: () => ensure()?.pause(),
    toggle() {
      const t = ensure()
      if (!t) return
      if (t.state().playing) t.pause()
      else t.play()
    },
    seek: (seconds) => ensure()?.seek(seconds),
    setSpeed: (speed) => ensure()?.setSpeed(speed),
    setSource(next) {
      const option = sourceOptions(availability).find((o) => o.id === next)
      if (!option || option.disabledReason) return
      source = next
      if (transport) activate()
      else ensure()
      refresh()
    },
    setBeatMode(mode) {
      beatMode = mode
      if (source === 'metronome' && transport) activate()
      else refresh()
    },
    loopSection(sectionId) {
      const t = ensure()
      if (!t) return
      t.loopSection(sectionId)
      const loop = t.state().loop
      if (!loop) return
      marks = { a: loop.a, b: loop.b }
      const here = t.position()
      if (here < loop.a || here >= loop.b) t.seek(loop.a)
      refresh()
    },
    markA: () => mark('a'),
    markB: () => mark('b'),
    clearLoop() {
      marks = { a: null, b: null }
      transport?.clearLoop()
      refresh()
    },
    retryAudio() {
      if (audio.status !== 'error') return
      if (transport) activate()
      else ensure()
    },
    setChart(next) {
      if (next === chart) return
      chart = next
      if (transport) rebuildKeepingState()
      else refresh()
    },
    setAvailability(next) {
      availability = next
      refresh()
    },
    dispose() {
      stopFrames?.()
      stopFrames = null
      teardownTransport()
      runtime?.close()
      runtime = null
      buffers.clear()
      audio = IDLE
      marks = { a: null, b: null }
      snapshot = computeState()
      ;[...listeners].forEach((l) => l())
    },
  }
}
