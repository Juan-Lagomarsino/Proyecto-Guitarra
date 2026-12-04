import type { LoopRange } from './songTransport'

/** Qué debe sonar a partir de ahora, todo en tiempo de canción. */
export interface StretchPlan {
  /** Posición que debe oírse en este instante (segundos de canción). */
  position_s: number
  /** Velocidad 0,5-1 (sin cambio de tono). */
  speed: number
  /** Lazo A-B que hace el propio motor; `null` si no hay. */
  loop: LoopRange | null
}

/**
 * Motor de time-stretch (ADR 0013). Se puede cambiar de motor sin tocar el
 * transporte ni la fuente de audio.
 */
export interface Stretcher {
  /** Carga el audio decodificado; hasta que resuelve no se puede programar. */
  load(buffer: AudioBuffer): Promise<void>
  /** Arranca (o continúa) desde `plan.position_s` con la velocidad y el loop dados. */
  schedule(plan: StretchPlan): void
  /**
   * Posición que se oye ahora, en tiempo de canción: ya compensada por el
   * offset propio del motor y por `outputLatency`. Si hay loop, da la vuelta.
   */
  position_s(): number
  /** Silencia (pausa); `schedule` retoma. */
  stop(): void
  dispose(): void
}
