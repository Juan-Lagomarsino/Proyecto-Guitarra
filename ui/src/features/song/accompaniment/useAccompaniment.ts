import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  useSyncExternalStore,
} from 'react'
import type { SeparationStatus, SongAudioKind } from '../../../api/songs'
import type { ChartSection, SongChartContent } from '../../../songs/types'
import {
  createAccompanimentController,
  type AccompanimentController,
  type AccompanimentRuntime,
  type AccompanimentState,
} from './controller'
import { createWebRuntime } from './webRuntime'

export interface UseAccompanimentInput {
  songId: number
  chart: SongChartContent
  audio?: SongAudioKind[]
  separation?: SeparationStatus | null
  /** Solo para tests: runtime inyectado en lugar de Web Audio. */
  createRuntime?: () => AccompanimentRuntime
}

/**
 * Un controlador por vista de canción. No toca el audio hasta el primer gesto;
 * al desmontar cierra el AudioContext.
 */
export function useAccompaniment({
  songId,
  chart,
  audio,
  separation,
  createRuntime,
}: UseAccompanimentInput): AccompanimentController {
  const controller = useMemo(
    () =>
      createAccompanimentController({
        chart,
        availability: { audio, separation },
        createRuntime: createRuntime ?? (() => createWebRuntime(songId)),
      }),
    // El chart y la disponibilidad se actualizan con sus propios efectos.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [songId, createRuntime],
  )
  useEffect(() => () => controller.dispose(), [controller])
  useEffect(() => controller.setChart(chart), [controller, chart])
  useEffect(
    () => controller.setAvailability({ audio, separation }),
    [controller, audio, separation],
  )
  return controller
}

export function useAccompanimentState(
  controller: AccompanimentController,
): AccompanimentState {
  return useSyncExternalStore(controller.subscribe, controller.state)
}

/** Posición que se oye (segundos), actualizada cuadro a cuadro mientras suena. */
export function usePosition(controller: AccompanimentController): number {
  const [position, setPosition] = useState(() => controller.heardPosition())
  useEffect(() => {
    return controller.subscribePosition(setPosition)
  }, [controller])
  return position
}

/**
 * Fracción (0-1) de la sección donde está la posición, o null si suena fuera.
 * Solo vuelve a renderizar al entrar, salir o moverse dentro de la sección.
 */
export function useSectionCursor(
  controller: AccompanimentController,
  section: Pick<ChartSection, 'start_s' | 'end_s'>,
): number | null {
  const { start_s, end_s } = section
  const fractionAt = useCallback(
    (position: number) =>
      position >= start_s && position < end_s
        ? (position - start_s) / (end_s - start_s)
        : null,
    [start_s, end_s],
  )
  const [fraction, setFraction] = useState(() =>
    fractionAt(controller.heardPosition()),
  )
  useEffect(() => {
    const update = (position: number) => setFraction(fractionAt(position))
    return controller.subscribePosition(update)
  }, [controller, fractionAt])
  return fraction
}

/**
 * Valor derivado de la posición que se oye (sección, acorde, golpe de la tab...).
 * Corre cuadro a cuadro pero solo vuelve a renderizar cuando el valor cambia
 * según `equals`, así no se repinta toda la vista por cuadro.
 */
export function useHeard<T>(
  controller: AccompanimentController,
  select: (position: number) => T,
  equals: (a: T, b: T) => boolean = Object.is,
): T {
  const [value, setValue] = useState(() => select(controller.heardPosition()))
  useEffect(() => {
    const update = (position: number) => {
      const next = select(position)
      setValue((previous) => (equals(previous, next) ? previous : next))
    }
    update(controller.heardPosition())
    return controller.subscribePosition(update)
  }, [controller, select, equals])
  return value
}
