import type { SignalsmithStretchNode } from 'signalsmith-stretch'
import type { LoopRange } from './songTransport'
import type { StretchPlan, Stretcher } from './stretcher'

/** Margen para que el motor llegue al cambio con tiempo (README de signalsmith). */
const SCHEDULE_LEAD_S = 0.1
const UPDATE_INTERVAL_S = 0.02

/**
 * Cuánto adelanta signalsmith la posición que informa respecto de lo que suena
 * (segundos). Medido en ADR 0013 con bloque de 120 ms (el de fábrica):
 * `59,5 + 58·velocidad` ms. Si se cambia `blockMs` hay que volver a medirlo.
 */
export function signalsmithOffsetSeconds(speed: number): number {
  return (59.5 + 58 * speed) / 1000
}

/** Si `t` pasó de B, lo devuelve dentro del loop. */
export function wrapIntoLoop(t: number, loop: LoopRange | null): number {
  if (!loop || t < loop.b) return t
  return loop.a + ((t - loop.a) % (loop.b - loop.a))
}

/**
 * Posición de entrada a pedirle al motor para que, `latency + lead` segundos
 * después de programar, se oiga lo que el transporte marca hoy.
 */
export function engineInputPosition(
  plan: StretchPlan,
  outputLatencyS: number,
  leadS: number,
): number {
  const ahead = (outputLatencyS + leadS) * plan.speed
  return wrapIntoLoop(plan.position_s + ahead, plan.loop)
}

const channelsOf = (buffer: AudioBuffer): Float32Array[] =>
  Array.from({ length: buffer.numberOfChannels }, (_, i) =>
    buffer.getChannelData(i).slice(),
  )

/** Lo que el contexto tarda en sacar el sonido a los auriculares. */
function outputLatencyOf(ctx: AudioContext): number {
  return ctx.outputLatency || ctx.baseLatency || 0
}

/**
 * Stretcher de producción sobre signalsmith-stretch 1.3.2 (ADR 0013). El
 * módulo (con el WASM embebido) entra al bundle por el import de npm, en un
 * chunk aparte que se baja recién al crear el motor.
 */
export async function createSignalsmithStretcher(
  ctx: AudioContext,
  destination: AudioNode = ctx.destination,
): Promise<Stretcher> {
  const { default: SignalsmithStretch } = await import('signalsmith-stretch')
  const node: SignalsmithStretchNode = await SignalsmithStretch(ctx)
  node.connect(destination)

  // Última referencia conocida: `t` es lo que suena (sin el offset del motor) en `at`.
  let anchor = { t: 0, at: 0 }
  let speed = 1
  let loop: LoopRange | null = null
  let playing = false

  node.setUpdateInterval(UPDATE_INTERVAL_S, (inputTime) => {
    anchor = {
      t: inputTime - signalsmithOffsetSeconds(speed),
      at: ctx.currentTime,
    }
  })

  return {
    async load(buffer) {
      await node.addBuffers(channelsOf(buffer))
    },
    schedule(plan) {
      if (ctx.state === 'suspended') void ctx.resume()
      const input = engineInputPosition(
        plan,
        outputLatencyOf(ctx),
        SCHEDULE_LEAD_S,
      )
      const output = ctx.currentTime + SCHEDULE_LEAD_S
      speed = plan.speed
      loop = plan.loop
      playing = true
      anchor = { t: input, at: output }
      node.schedule({
        output,
        active: true,
        input,
        rate: plan.speed,
        loopStart: plan.loop?.a ?? 0,
        loopEnd: plan.loop?.b ?? 0,
      })
    },
    position_s() {
      const sounding = anchor.t + (ctx.currentTime - anchor.at) * speed
      const heard = sounding - outputLatencyOf(ctx) * speed
      return playing ? wrapIntoLoop(heard, loop) : heard
    },
    stop() {
      playing = false
      node.stop()
    },
    dispose() {
      playing = false
      node.stop()
      void node.dropBuffers()
      node.disconnect()
    },
  }
}
