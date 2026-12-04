import { BASE_URL, bearerHeaders } from '../api/client'

import type { SongAudioKind } from '../api/songs'

export type { SongAudioKind }

export type DecodeAudio = (bytes: ArrayBuffer) => Promise<AudioBuffer>

/**
 * Función `load` para `createAudioSource`: baja el audio de la canción por la
 * API (Bearer, ADR 0015) y lo decodifica con el `decode` dado
 * (`ctx.decodeAudioData` en producción; hace falta el buffer para el stretch).
 */
export function songAudioLoader(
  songId: number,
  kind: SongAudioKind,
  decode: DecodeAudio,
): (signal?: AbortSignal) => Promise<AudioBuffer> {
  return async (signal) => {
    const response = await fetch(`${BASE_URL}/songs/${songId}/audio/${kind}`, {
      headers: bearerHeaders(),
      signal,
    })
    if (response.status === 404) throw new Error('Audio no disponible')
    if (!response.ok)
      throw new Error(`No se pudo bajar el audio (error ${response.status})`)
    const bytes = await response.arrayBuffer()
    try {
      return await decode(bytes)
    } catch {
      throw new Error('No se pudo decodificar el audio')
    }
  }
}
