import type { ClickSink } from './clock'
import type { BeatKind, DrumSink } from './beatClick'

type DrumKind = Exclude<BeatKind, 'click'>

const NOISE_SECONDS = 0.5
const VOICES: Record<
  DrumKind,
  { seconds: number; gain: number; hz?: number; noiseHz?: number }
> = {
  kick: { seconds: 0.15, gain: 0.9, hz: 120 },
  snare: { seconds: 0.12, gain: 0.5, noiseHz: 1800 },
  hat: { seconds: 0.04, gain: 0.25, noiseHz: 7000 },
}
const ACCENT_BOOST = 1.3

function noiseBuffer(ctx: AudioContext): AudioBuffer {
  const buffer = ctx.createBuffer(
    1,
    Math.ceil(ctx.sampleRate * NOISE_SECONDS),
    ctx.sampleRate,
  )
  const data = buffer.getChannelData(0)
  for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1
  return buffer
}

/**
 * Batería sintetizada (bombo: seno que cae; redoblante y hi-hat: ruido filtrado)
 * encima de un `ClickSink` existente. `cancel` corta lo que todavía no sonó.
 */
export function createWebAudioDrumSink(
  ctx: AudioContext,
  clicks: ClickSink,
): DrumSink {
  const noise = noiseBuffer(ctx)
  const pending = new Set<{ start: number; node: AudioScheduledSourceNode }>()

  function play(time: number, kind: DrumKind, accent: boolean) {
    const voice = VOICES[kind]
    const start = Math.max(time, ctx.currentTime)
    const gain = ctx.createGain()
    const peak = voice.gain * (accent ? ACCENT_BOOST : 1)
    gain.gain.setValueAtTime(peak, start)
    gain.gain.exponentialRampToValueAtTime(0.001, start + voice.seconds)
    let node: AudioScheduledSourceNode
    if (voice.hz) {
      const osc = ctx.createOscillator()
      osc.frequency.setValueAtTime(voice.hz, start)
      osc.frequency.exponentialRampToValueAtTime(40, start + voice.seconds)
      node = osc
      osc.connect(gain)
    } else {
      const source = ctx.createBufferSource()
      const filter = ctx.createBiquadFilter()
      filter.type = 'highpass'
      filter.frequency.value = voice.noiseHz ?? 0
      source.buffer = noise
      node = source
      source.connect(filter).connect(gain)
    }
    gain.connect(ctx.destination)
    const entry = { start, node }
    pending.add(entry)
    node.onended = () => {
      pending.delete(entry)
      node.disconnect()
      gain.disconnect()
    }
    node.start(start)
    node.stop(start + voice.seconds)
  }

  return {
    click: (time, accent) => clicks.click(time, accent),
    drum: play,
    cancel() {
      clicks.cancel()
      const now = ctx.currentTime
      for (const entry of pending) {
        if (entry.start <= now) continue
        pending.delete(entry)
        entry.node.stop()
        entry.node.disconnect()
      }
    },
  }
}
