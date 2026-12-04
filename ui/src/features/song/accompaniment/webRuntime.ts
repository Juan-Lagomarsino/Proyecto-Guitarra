import { createBackingSink } from '../../../backing/sink'
import { createBeatClickSink } from '../../../playback/beatClick'
import { createWebAudioDrumSink } from '../../../playback/drumSink'
import { createSignalsmithStretcher } from '../../../playback/signalsmithStretcher'
import { songAudioLoader } from '../../../playback/songAudioLoader'
import {
  AudioContextClock,
  OscillatorClickSink,
} from '../../../playback/webAudio'
import type { AccompanimentRuntime } from './controller'

/**
 * Runtime de producción: UN AudioContext compartido por el reloj, el stretcher,
 * la batería y el backing. Llamar desde un gesto del usuario (autoplay).
 */
export function createWebRuntime(songId: number): AccompanimentRuntime {
  const ctx = new AudioContext()
  void ctx.resume()
  return {
    clock: new AudioContextClock(ctx),
    createStretcher: () => createSignalsmithStretcher(ctx),
    createLoader: (kind) =>
      songAudioLoader(songId, kind, (bytes) => ctx.decodeAudioData(bytes)),
    createBeatSink: () =>
      createBeatClickSink(
        createWebAudioDrumSink(ctx, new OscillatorClickSink(ctx)),
      ),
    createBackingSink: () => createBackingSink(ctx),
    outputLatency: () => ctx.outputLatency || ctx.baseLatency || 0,
    close: () => void ctx.close(),
  }
}
