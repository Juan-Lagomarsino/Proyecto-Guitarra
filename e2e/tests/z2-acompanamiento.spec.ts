import {
  expect,
  test,
  type APIRequestContext,
  type Locator,
  type Page,
} from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'

// Acompañamiento (Fase 3): va después de z-canciones.spec.ts (orden alfabético) sobre la misma base,
// con la canción ya analizada. El worker se simula subiendo el audio de prueba generado con
// scripts/generar-audio-e2e.ps1 (clics a 96 bpm, 60 s, la duración del resultado grabado).
test.describe.configure({ mode: 'serial' })
test.use({ timezoneId: 'America/Montevideo' })

const CAPTURAS = path.resolve(
  import.meta.dirname,
  '../../docs/fases/fase-3/capturas',
)
const AUDIO = fs.readFileSync(
  path.resolve(import.meta.dirname, '../fixtures/audio-prueba.ogg'),
)
const RESULTADO = JSON.parse(
  fs.readFileSync(
    path.resolve(import.meta.dirname, '../fixtures/resultado-grabado.json'),
    'utf-8',
  ),
)
const TITULO = RESULTADO.metadata.title as string
const TOKEN_UI = process.env.E2E_API_TOKEN ?? 'e2e-token-de-prueba'
const TOKEN_WORKER =
  process.env.E2E_WORKER_TOKEN ?? 'e2e-worker-token-de-prueba'

/** Una página se captura entera (con scroll); un elemento, recortado. */
function capturar(target: Page | Locator, nombre: string) {
  const file = path.join(CAPTURAS, `${nombre}.png`)
  return 'goto' in target
    ? target.screenshot({ path: file, fullPage: true })
    : target.screenshot({ path: file })
}

test.beforeAll(() => {
  fs.mkdirSync(CAPTURAS, { recursive: true })
})

async function subirAudio(
  request: APIRequestContext,
  kind: 'original' | 'no_guitar',
) {
  const lista = await request.get('/api/v1/songs', {
    headers: { Authorization: `Bearer ${TOKEN_UI}` },
  })
  const [cancion] = (await lista.json()) as { id: string }[]
  const subida = await request.put(
    `/api/v1/songs/${cancion.id}/audio/${kind}`,
    {
      data: AUDIO,
      headers: {
        Authorization: `Bearer ${TOKEN_WORKER}`,
        'Content-Type': 'audio/ogg',
      },
    },
  )
  expect(subida.status(), await subida.text()).toBeLessThan(300)
}

async function abrirCancion(page: Page) {
  await page.goto('/explorar')
  await page.getByRole('link', { name: TITULO }).click()
  await expect(
    page.getByRole('heading', { name: TITULO, exact: true }),
  ).toBeVisible()
  await expect(
    page.getByRole('region', { name: 'Acompañamiento' }),
  ).toBeVisible()
}

const panel = (page: Page) =>
  page.getByRole('region', { name: 'Acompañamiento' })
const fuente = (page: Page, nombre: RegExp) =>
  panel(page).getByRole('radio', { name: nombre })

/** Posición mostrada ("m:ss / m:ss"), en segundos. */
async function posicion(page: Page): Promise<number> {
  const texto =
    (await panel(page).locator('.accompaniment__time').textContent()) ?? ''
  const partes = /^(\d+):(\d{2})/.exec(texto.trim())
  if (!partes) throw new Error(`Posición ilegible: "${texto}"`)
  return Number(partes[1]) * 60 + Number(partes[2])
}

const segundos = (texto: string) => {
  const [m, s] = texto.split(':').map(Number)
  return m * 60 + s
}

async function reproducirOriginal(page: Page) {
  await fuente(page, /Original/).check()
  await panel(page).getByRole('button', { name: 'Reproducir' }).click()
  await expect(
    panel(page).getByRole('button', { name: 'Pausar' }),
  ).toBeVisible()
}

test('1. el worker (simulado) sube el audio original', async ({ request }) => {
  await subirAudio(request, 'original')
})

test('2. el selector muestra las 4 opciones; "sin guitarra" deshabilitada con motivo', async ({
  page,
}) => {
  await abrirCancion(page)
  const grupo = panel(page).getByRole('radiogroup', {
    name: 'Fuente de acompañamiento',
  })
  await expect(grupo.getByRole('radio')).toHaveCount(4)
  await expect(fuente(page, /Metrónomo/)).toBeEnabled()
  await expect(fuente(page, /Original/)).toBeEnabled()
  await expect(fuente(page, /Backing/)).toBeEnabled()

  const sinGuitarra = fuente(page, /Sin guitarra/)
  await expect(sinGuitarra).toBeDisabled()
  await expect(grupo.getByText('separando…')).toBeVisible()
  await capturar(grupo, 'selector-sin-guitarra-deshabilitada')
  await capturar(page, 'cancion-panel-escritorio')
})

test('3. play con "Original": la posición avanza y a 50 % avanza más lento', async ({
  page,
}) => {
  test.setTimeout(60_000)
  await abrirCancion(page)
  await reproducirOriginal(page)

  // A 100 %: dos lecturas con 4 s de reloj entre ellas.
  await expect
    .poll(() => posicion(page), { timeout: 10_000 })
    .toBeGreaterThan(0)
  const a0 = await posicion(page)
  await page.waitForTimeout(4000)
  const rapido = (await posicion(page)) - a0
  expect(rapido, 'avance a 100 % en 4 s').toBeGreaterThanOrEqual(3)
  expect(rapido).toBeLessThanOrEqual(5)

  // A 50 %: el control lo refleja y el avance es la mitad.
  await panel(page).getByRole('slider', { name: 'Velocidad' }).fill('50')
  await expect(
    panel(page).locator('output').filter({ hasText: '50 %' }),
  ).toBeVisible()
  const b0 = await posicion(page)
  await page.waitForTimeout(4000)
  const lento = (await posicion(page)) - b0
  expect(lento, 'avance a 50 % en 4 s').toBeGreaterThanOrEqual(1)
  expect(lento).toBeLessThanOrEqual(3)
  expect(lento).toBeLessThan(rapido)

  await panel(page).getByRole('button', { name: 'Pausar' }).click()
  const parada = await posicion(page)
  await page.waitForTimeout(1500)
  expect(await posicion(page), 'en pausa no avanza').toBe(parada)
})

test('4. loop: la posición vuelve al inicio y el resaltado sigue al audio', async ({
  page,
}) => {
  test.setTimeout(60_000)
  await abrirCancion(page)
  await reproducirOriginal(page)

  const timeline = page.getByRole('list', { name: 'Secciones de la canción' })
  const item = (nombre: string) =>
    timeline.getByRole('listitem').filter({ hasText: nombre })
  const vivo = (nombre: string) => item(nombre).getByTestId('timeline-live')

  // Arranca en la intro: la sección y el acorde activos son los de la intro.
  await expect(vivo('Intro')).toHaveCount(1)
  await expect(vivo('Estribillo')).toHaveCount(0)
  await expect(item('Intro').getByTestId('timeline-chord')).toBeVisible({
    timeout: 10_000,
  })

  // Loop de una sección: salta al inicio del Estribillo y el resaltado se muda.
  await timeline.getByRole('button', { name: /Estribillo/ }).click()
  await page.getByRole('button', { name: 'Loopear esta sección' }).click()
  await expect(
    page.getByRole('button', { name: 'Loopear esta sección' }),
  ).toHaveAttribute('aria-pressed', 'true')
  await expect(vivo('Estribillo')).toHaveCount(1)
  await expect(vivo('Intro')).toHaveCount(0)
  expect(await posicion(page)).toBeGreaterThanOrEqual(40)
  const acorde = item('Estribillo').getByTestId('timeline-chord')
  await expect(acorde).toHaveText('F', { timeout: 5000 })
  await capturar(page, 'loop-activo-con-cursor')

  // El acorde cambia con el audio (F a los 41 s, C a los 48 s).
  await expect(acorde).toHaveText('C', { timeout: 15_000 })

  // Loop A-B corto: la posición no se va más allá de B y vuelve a A.
  await panel(page).getByRole('button', { name: 'Quitar loop' }).click()
  await panel(page).getByRole('slider', { name: 'Velocidad' }).fill('100')
  await panel(page).getByRole('button', { name: 'Marcar A' }).click()
  await page.waitForTimeout(3000)
  await panel(page).getByRole('button', { name: 'Marcar B' }).click()
  // A y B salen de lo marcado ("A 0:48 – B 0:51"): leer la posición justo ahí compite con la vuelta.
  const marcado =
    (await panel(page).getByRole('status', { name: 'Loop' }).textContent()) ??
    ''
  const [, a, b] = /A (\d+:\d{2}).*B (\d+:\d{2})/
    .exec(marcado)!
    .map((t, i) => (i === 0 ? 0 : segundos(t)))
  expect(b).toBeGreaterThan(a)
  let vueltas = 0
  let previa = await posicion(page)
  for (let i = 0; i < 14; i++) {
    await page.waitForTimeout(500)
    const actual = await posicion(page)
    expect(actual).toBeLessThanOrEqual(b + 1)
    expect(actual).toBeGreaterThanOrEqual(a - 1)
    if (actual < previa) vueltas++
    previa = actual
  }
  expect(
    vueltas,
    'la posición vuelve a A al llegar a B',
  ).toBeGreaterThanOrEqual(1)
})

test('5. con audio sin guitarra, la opción se habilita y es experimental', async ({
  page,
  request,
}) => {
  test.setTimeout(60_000)
  await subirAudio(request, 'no_guitar')
  await abrirCancion(page)

  const sinGuitarra = fuente(page, /Sin guitarra/)
  await expect(sinGuitarra).toBeEnabled()
  await expect(
    panel(page).locator('label').filter({ hasText: 'Sin guitarra' }),
  ).toContainText('experimental')
  await capturar(
    panel(page).getByRole('radiogroup', { name: 'Fuente de acompañamiento' }),
    'selector-sin-guitarra-habilitada',
  )

  await sinGuitarra.check()
  await panel(page).getByRole('button', { name: 'Reproducir' }).click()
  await expect
    .poll(() => posicion(page), { timeout: 10_000 })
    .toBeGreaterThan(0)
})

test('6. la vista de canción con el panel no tiene scroll horizontal a 375 px', async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 800 })
  await abrirCancion(page)
  await expect(
    panel(page).getByRole('radio', { name: /Original/ }),
  ).toBeVisible()
  const ancho = await page.evaluate(() => document.documentElement.scrollWidth)
  expect(ancho, 'scrollWidth en la canción con panel').toBeLessThanOrEqual(375)
  await capturar(page, 'cancion-panel-375px')
})
