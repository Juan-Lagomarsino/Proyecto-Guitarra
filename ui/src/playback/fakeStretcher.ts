import type { Clock } from './clock'
import type { StretchPlan, Stretcher } from './stretcher'

/**
 * Stretcher falso para tests: reproduce "en tiempo de canción" siguiendo un
 * reloj falso, da la vuelta del loop solo y registra cada llamada.
 * `drift` simula un motor que se desvía del transporte (segundos).
 */
export class FakeStretcher implements Stretcher {
  loaded: AudioBuffer[] = []
  schedules: StretchPlan[] = []
  stops = 0
  disposed = 0
  drift = 0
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

  position_s(): number {
    if (!this.plan) return 0
    const { position_s, speed, loop } = this.plan
    let p = position_s + (this.clock.now() - this.anchorClock) * speed
    if (loop && p >= loop.b) p = loop.a + ((p - loop.a) % (loop.b - loop.a))
    return p + this.drift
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
