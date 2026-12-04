import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { songAudioLoader } from './songAudioLoader'

const fetchMock = vi.fn()
const BUFFER = { duration: 3 } as AudioBuffer
const decode = vi.fn()

beforeEach(() => {
  fetchMock.mockReset()
  decode.mockReset().mockResolvedValue(BUFFER)
  vi.stubGlobal('fetch', fetchMock)
  vi.stubEnv('VITE_GUITAR_API_TOKEN', 'secreto')
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
})

describe('songAudioLoader', () => {
  it('baja con Bearer y decodifica los bytes', async () => {
    const bytes = new Uint8Array([1, 2, 3]).buffer
    fetchMock.mockResolvedValue(new Response(bytes))

    const buffer = await songAudioLoader(7, 'no_guitar', decode)()

    expect(buffer).toBe(BUFFER)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/v1/songs/7/audio/no_guitar')
    expect(new Headers(init.headers).get('Authorization')).toBe(
      'Bearer secreto',
    )
    expect(decode).toHaveBeenCalledOnce()
    expect(new Uint8Array(decode.mock.calls[0][0])).toEqual(
      new Uint8Array([1, 2, 3]),
    )
  })

  it('si la API no tiene la pista, falla con un mensaje claro', async () => {
    fetchMock.mockResolvedValue(new Response('', { status: 404 }))
    await expect(songAudioLoader(7, 'original', decode)()).rejects.toThrow(
      /no disponible/i,
    )
    expect(decode).not.toHaveBeenCalled()
  })

  it('pasa la señal de aborto al fetch', async () => {
    fetchMock.mockResolvedValue(new Response(new ArrayBuffer(4)))
    const controller = new AbortController()
    await songAudioLoader(7, 'original', decode)(controller.signal)
    expect(fetchMock.mock.calls[0][1].signal).toBe(controller.signal)
  })

  it('otros errores HTTP informan el código', async () => {
    fetchMock.mockResolvedValue(new Response('', { status: 500 }))
    await expect(songAudioLoader(7, 'original', decode)()).rejects.toThrow(
      /500/,
    )
  })

  it('si no se puede decodificar, el error lo dice', async () => {
    fetchMock.mockResolvedValue(new Response(new ArrayBuffer(4)))
    decode.mockRejectedValue(new DOMException('bad', 'EncodingError'))
    await expect(songAudioLoader(7, 'original', decode)()).rejects.toThrow(
      /decodificar/i,
    )
  })
})
