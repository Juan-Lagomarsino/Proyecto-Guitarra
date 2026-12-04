import type { Clock } from './clock'
import type { StretchPlan, Stretcher } from './stretcher'

/**
 * Stretcher falso para tests: reproduce "en tiempo de canción" siguiendo un
 * reloj falso, da la vuelta del loop solo y registra cada llamada.
 * `drift` simula un motor que se desvía del transporte (segundos). Como el
 * motor real, informa su posición `engineOffset` por delante de lo que suena
 * (heard = engine - offset); `position_s` lo compensa salvo que `compensates`
 * sea false (para probar que la fuente detecta un motor mal compensado).
 */
export class FakeStretcher implements Stretcher {
  loaded: AudioBuffer[] = []
  schedules: StretchPlan[] = []
  stops = 0
  disposed = 0
  drift = 0
  engineOffset = 0.0885
  compensates = true
  failLoad: Error | null = null
  private plan: StretchPlan | null = null
  private anchorClock = 0

  constructor(private readonly clock: Clock) {}

  async load(buffer: AudioBuffer): Promise<void> {
    if (this.failLoad) throw this.failLoad
    this.loaded.push(buffer)
  }

  schedule(plan: StretchPlan): void {
    this.schedules.push(plan)
    this.plan = plan
    this.drift = 0 // re-programar corrige la deriva
    this.anchorClock = this.clock.now()
  }

  /** Posición que informa el motor: adelantada `engineOffset` respecto de lo que suena. */
  enginePosition(): number {
    if (!this.plan) return 0
    const { position_s, speed, loop } = this.plan
    let heard = position_s + (this.clock.now() - this.anchorClock) * speed
    if (loop && heard >= loop.b)
      heard = loop.a + ((heard - loop.a) % (loop.b - loop.a))
    return heard + this.drift + this.engineOffset
  }

  position_s(): number {
    if (!this.plan) return 0
    return this.enginePosition() - (this.compensates ? this.engineOffset : 0)
  }

  stop(): void {
    this.stops++
    this.plan = null
  }

  dispose(): void {
    this.disposed++
    this.plan = null
  }

  get playing(): boolean {
    return this.plan !== null
  }
}
