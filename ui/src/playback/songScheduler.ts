import type { Clock } from './clock'
import type { SongTransport } from './songTransport'

const TICK_MS = 25
const DEFAULT_LOOKAHEAD_S = 0.1
const EPSILON = 1e-9

/** Evento con su instante en segundos de canción (la fuente no conoce la velocidad). */
export interface SongEvent {
  t_s: number
}

/**
 * Salida de una fuente de sonido. `when` está en segundos del reloj (AudioContext)
 * y ya incluye la velocidad; `speed` va por si el sonido necesita escalarse
 * (por ejemplo, el largo de una nota).
 */
export type EventSink<E extends SongEvent> = (
  event: E,
  when: number,
  speed: number,
) => void

export interface SongSchedulerOptions<E extends SongEvent> {
  transport: SongTransport
  clock: Clock
  events: readonly E[]
  sink: EventSink<E>
  /** Cuánto se agenda por adelantado, en segundos de reloj. Por defecto 0,1. */
  lookahead_s?: number
  /**
   * Descarta lo ya agendado en el sink que todavía no sonó. Es OBLIGATORIO si
   * el sink agenda por adelantado (Web Audio): sin `cancel`, re-planificar
   * duplica eventos. Se llama antes de re-planificar (seek, velocidad, cambio de loop, pausa, `setEvents`) y en `dispose`.
   */
  cancel?: () => void
}

export interface SongScheduler<E extends SongEvent> {
  setEvents(events: readonly E[]): void
  dispose(): void
}

const byTime = <E extends SongEvent>(events: readonly E[]): E[] =>
  [...events].sort((x, y) => x.t_s - y.t_s)

/** Índice del primer evento con `t_s >= t` (búsqueda binaria). */
function firstIndexFrom(events: readonly SongEvent[], t: number): number {
  let lo = 0
  let hi = events.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (events[mid].t_s < t - EPSILON) lo = mid + 1
    else hi = mid
  }
  return lo
}

/**
 * Planificador genérico con lookahead sobre el transporte de canción. Lleva un
 * "frente" (tiempo de canción + su instante de reloj) que avanza por segmentos
 * lineales; al llegar a B del loop salta a A sin perder el hilo, así los eventos
 * de la vuelta quedan agendados antes de que el transporte la dé.
 */
export function createSongScheduler<E extends SongEvent>(
  opts: SongSchedulerOptions<E>,
): SongScheduler<E> {
  const { transport, clock, sink, cancel } = opts
  const lookahead = opts.lookahead_s ?? DEFAULT_LOOKAHEAD_S
  let events = byTime(opts.events)
  let frontSong = 0
  let frontWhen = 0
  let active = false

  const emitRange = (from: number, to: number, speed: number) => {
    for (let i = firstIndexFrom(events, from); i < events.length; i++) {
      const event = events[i]
      if (event.t_s >= to - EPSILON) break
      sink(event, frontWhen + (event.t_s - frontSong) / speed, speed)
    }
  }

  function advance(): void {
    const { speed, loop, duration } = transport.state()
    const now = clock.now()
    // Tick tardío (pestaña en segundo plano): el frente quedó en el pasado.
    // Se re-ancla a la posición real y se saltean los eventos ya vencidos.
    if (frontWhen < now - EPSILON) {
      frontSong = transport.position()
      frontWhen = now
    }
    const horizon = now + lookahead
    while (frontWhen < horizon - EPSILON) {
      const limit = loop ? loop.b : duration
      if (frontSong >= limit - EPSILON) {
        if (!loop) return
        frontSong = loop.a
        continue
      }
      const reach = frontSong + (horizon - frontWhen) * speed
      const to = Math.min(reach, limit)
      emitRange(frontSong, to, speed)
      frontWhen += (to - frontSong) / speed
      frontSong = to
    }
  }

  function anchor(): void {
    cancel?.()
    frontSong = transport.position()
    frontWhen = clock.now()
    active = transport.state().playing
    if (active) advance()
  }

  const tick = () => {
    if (active) advance()
  }

  const stopTicking = clock.every(tick, TICK_MS)
  const unsubscribe = transport.subscribe((event) => {
    // 'loop' y 'end' no re-planifican: el frente ya cruzó B por su cuenta.
    if (event.type === 'loop' || event.type === 'end') return
    anchor()
  })
  if (transport.state().playing) anchor()

  return {
    setEvents(next) {
      events = byTime(next)
      anchor()
    },
    dispose() {
      stopTicking()
      unsubscribe()
      cancel?.()
      active = false
    },
  }
}
