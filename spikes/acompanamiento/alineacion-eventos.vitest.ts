// F3-T11b, paso 6: los eventos del metrónomo/batería (beatClick.ts) y del backing generado (generate.ts),
// calculados sobre el chart real que devuelve la API, caen sobre los beats del chart (error < 5 ms).
// El chequeo usa los beats crudos de `beat_grid` (no la BeatTimeline del generador) para no ser circular.
// Uso (desde la raíz; la API levantada y GUITAR_API_TOKEN en .env o en el entorno):
//   $env:SONG_IDS = "2,5"; npx --prefix ui vitest run --root ui --config ../spikes/acompanamiento/alineacion-eventos.vitest.config.ts
// Script manual, no corre en CI.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { generateBacking } from '../../ui/src/backing/generate'
import { generateBeatEvents } from '../../ui/src/playback/beatClick'
import type { SongChartContent } from '../../ui/src/songs/types'

const TOLERANCIA_MS = 5
const raiz = resolve(__dirname, '..', '..')

function entorno(clave: string): string {
  if (process.env[clave]) return process.env[clave] as string
  const linea = readFileSync(resolve(raiz, '.env'), 'utf8')
    .split(/\r?\n/)
    .find((l) => l.startsWith(`${clave}=`))
  return linea?.slice(clave.length + 1) ?? ''
}

async function chartDe(id: number): Promise<SongChartContent> {
  const base = entorno('GUITAR_API_URL') || 'http://localhost:8000'
  const respuesta = await fetch(`${base}/api/v1/songs/${id}/chart?instrument=electric`, {
    headers: { Authorization: `Bearer ${entorno('GUITAR_API_TOKEN')}` },
  })
  if (!respuesta.ok) throw new Error(`chart ${id}: ${respuesta.status}`)
  return ((await respuesta.json()) as { content: SongChartContent }).content
}

/** Distancia (ms) al beat crudo más cercano. */
function aBeat(t: number, beats: readonly number[]): number {
  let lo = 0
  let hi = beats.length - 1
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1
    if (beats[mid] <= t) lo = mid
    else hi = mid
  }
  return Math.min(Math.abs(t - beats[lo]), Math.abs(t - beats[hi])) * 1000
}

/** Distancia (ms) a la subdivisión (1/12 de beat: medios, tercios, cuartos y sextos) más cercana. */
function aSubdivision(t: number, beats: readonly number[]): number {
  let lo = 0
  let hi = beats.length - 1
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1
    if (beats[mid] <= t) lo = mid
    else hi = mid
  }
  const paso = beats[hi] - beats[lo]
  const k = Math.round(((t - beats[lo]) / paso) * 12)
  return Math.abs(t - (beats[lo] + (k / 12) * paso)) * 1000
}

const max = (v: number[]) => (v.length ? Math.max(...v) : 0)
const ids = (process.env.SONG_IDS ?? '2,5').split(',').map(Number)

describe.each(ids)('cancion %i', (id) => {
  it('metronomo, bateria y backing caen sobre los beats', async () => {
    const chart = await chartDe(id)
    const beats = chart.beat_grid?.beats_s ?? []
    const downbeats = chart.beat_grid?.downbeats_s ?? []
    expect(beats.length).toBeGreaterThan(8)

    const clic = generateBeatEvents(chart, 'click')
    const clicErr = clic.map((e) => aBeat(e.t_s, beats))
    const acentos = clic.filter((e) => e.accent)
    const acentoErr = acentos.map((e) => aBeat(e.t_s, beats))
    // Cada downbeat de la grilla tiene su acento; los acentos de más son la cuenta de compases que
    // sigue por fuera de los downbeats detectados (extremos de la grilla).
    const sinAcento = downbeats.filter((d) => aBeat(d, acentos.map((e) => e.t_s)) >= TOLERANCIA_MS)
    const acentosExtra = acentos.filter((e) => aBeat(e.t_s, downbeats) >= TOLERANCIA_MS)
    const bateria = generateBeatEvents(chart, 'drums')
    const bateriaErr = bateria.map((e) => aBeat(e.t_s, beats))

    const backing = generateBacking(chart)
    // Fuera de [primer beat, último beat] el generador extrapola con el intervalo del borde (intro y
    // final de la canción): no hay beat crudo contra el que medir, se informa la cantidad aparte.
    const dentro = (t: number) => t >= beats[0] - 1e-6 && t <= beats[beats.length - 1] + 1e-6
    const enGrilla = backing.filter((e) => dentro(e.t_s))
    const duros = enGrilla.filter((e) => e.instrument === 'kick' || e.instrument === 'bass')
    const duroErr = duros.map((e) => aBeat(e.t_s, beats))
    const subErr = enGrilla.map((e) => aSubdivision(e.t_s, beats))
    const enBeat = enGrilla.filter((e) => aBeat(e.t_s, beats) < TOLERANCIA_MS).length
    const porInstr = Object.fromEntries(
      ['kick', 'snare', 'hat', 'bass', 'chord'].map((i) => [
        i,
        backing.filter((e) => e.instrument === i).length,
      ]),
    )
    console.log(
      JSON.stringify({
        cancion: id,
        bpm: chart.bpm,
        compas: chart.time_signature,
        beats: beats.length,
        downbeats: downbeats.length,
        clic: { eventos: clic.length, errMaxMs: +max(clicErr).toFixed(3) },
        acentos: {
          eventos: acentos.length,
          errMaxMs: +max(acentoErr).toFixed(3),
          downbeatsSinAcento: sinAcento.length,
          acentosFueraDeDownbeat: acentosExtra.length,
        },
        bateria: { eventos: bateria.length, errMaxMs: +max(bateriaErr).toFixed(3) },
        backing: {
          eventos: backing.length,
          fueraDeLaGrilla: backing.length - enGrilla.length,
          porInstrumento: porInstr,
          bomboYBajoErrMaxMs: +max(duroErr).toFixed(3),
          todosEnSubdivisionErrMaxMs: +max(subErr).toFixed(3),
          enBeatPct: +((100 * enBeat) / Math.max(1, enGrilla.length)).toFixed(1),
        },
      }),
    )
    expect(clic.length).toBe(beats.length)
    expect(max(clicErr)).toBeLessThan(TOLERANCIA_MS)
    expect(max(acentoErr)).toBeLessThan(TOLERANCIA_MS)
    expect(sinAcento).toHaveLength(0)
    expect(max(bateriaErr)).toBeLessThan(TOLERANCIA_MS)
    expect(max(duroErr)).toBeLessThan(TOLERANCIA_MS)
    expect(max(subErr)).toBeLessThan(TOLERANCIA_MS)
  })
})
