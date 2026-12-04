import type { Clock } from './clock'
import type { SongTransport, TransportEvent } from './songTransport'
import type { Stretcher } from './stretcher'

/** Deriva máxima tolerada entre el motor y el transporte (ADR 0013: jitter < 1 ms). */
export const DRIFT_TOLERANCE_S = 0.03
const DRIFT_CHECK_MS = 100

export type AudioSourceState =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'ready' }
  | { status: 'error'; error: string }

export interface AudioSource {
  /** Descarga, decodifica y carga el audio. Idempotente; tras un error reintenta. */
  load(): Promise<void>
  state(): AudioSourceState
  subscribe(listener: (state: AudioSourceState) => void): () => void
  dispose(): void
}

export interface AudioSourceOptions {
  transport: SongTransport
  clock: Clock
  stretcher: Stretcher
  /**
   * Baja y decodifica el audio (fetch con Bearer + decodeAudioData en producción).
   * Recibe una señal que se aborta en `dispose`.
   */
  load: (signal: AbortSignal) => Promise<AudioBuffer>
}

/** Diferencia más corta entre dos posiciones, dando la vuelta si hay loop. */
function signedDelta(delta: number, loop: { a: number; b: number } | null) {
  if (!loop) return delta
  const length = loop.b - loop.a
  return ((((delta + length / 2) % length) + length) % length) - length / 2
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

/**
 * Fuente de audio atada al transporte, que es el reloj maestro: el motor
 * arranca donde está el transporte, se re-programa ante play, pausa, seek,
 * velocidad y cambio de loop, y se corrige si se desvía más de 30 ms.
 */
export function createAudioSource({
  transport,
  clock,
  stretcher,
  load,
}: AudioSourceOptions): AudioSource {
  const listeners = new Set<(state: AudioSourceState) => void>()
  let current: AudioSourceState = { status: 'idle' }
  let loading: Promise<void> | null = null
  let stopDriftCheck: (() => void) | null = null
  let disposed = false
  const abort = new AbortController()

  const setState = (next: AudioSourceState) => {
    current = next
    ;[...listeners].forEach((l) => l(next))
  }

  const endDriftCheck = () => {
    stopDriftCheck?.()
    stopDriftCheck = null
  }

  /** Pone el motor a sonar (o a callar) como dice el transporte ahora. */
  function sync(): void {
    if (disposed || current.status !== 'ready') return
    // Primero la posición: puede asentar un fin de canción y cambiar `playing`.
    const position_s = transport.position()
    const { playing, speed, loop } = transport.state()
    if (!playing) {
      endDriftCheck()
      stretcher.stop()
      return
    }
    stretcher.schedule({ position_s, speed, loop })
    stopDriftCheck ??= clock.every(checkDrift, DRIFT_CHECK_MS)
  }

  function checkDrift(): void {
    if (disposed || current.status !== 'ready') return
    const target = transport.position()
    const { playing, loop } = transport.state()
    if (!playing) return
    const delta = signedDelta(stretcher.position_s() - target, loop)
    if (Math.abs(delta) > DRIFT_TOLERANCE_S) sync()
  }

  function onTransportEvent(event: TransportEvent): void {
    switch (event.type) {
      case 'loop':
        // El motor suele haber dado la vuelta solo: solo se corrige si no.
        checkDrift()
        return
      case 'end':
      case 'pause':
        endDriftCheck()
        if (current.status === 'ready') stretcher.stop()
        return
      default:
        sync()
    }
  }

  const unsubscribe = transport.subscribe(onTransportEvent)

  async function doLoad(): Promise<void> {
    setState({ status: 'loading' })
    try {
      const buffer = await load(abort.signal)
      if (disposed) return
      await stretcher.load(buffer)
    } catch (error) {
      loading = null
      if (!disposed) setState({ status: 'error', error: errorMessage(error) })
      return
    }
    loading = null
    if (disposed) return
    setState({ status: 'ready' })
    sync()
  }

  return {
    load() {
      if (current.status === 'ready') return Promise.resolve()
      loading ??= doLoad()
      return loading
    },
    state: () => current,
    subscribe(listener) {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    dispose() {
      if (disposed) return
      disposed = true
      abort.abort()
      endDriftCheck()
      unsubscribe()
      listeners.clear()
      stretcher.dispose()
    },
  }
}
