import type { KeyboardEvent } from 'react'
import { MAX_SPEED, MIN_SPEED } from '../../../playback/songTransport'
import { formatTime } from '../chartView'
import type { AccompanimentController, BeatMode } from './controller'
import { sourceOptions, type SourceOption } from './options'
import { useAccompanimentState, usePosition } from './useAccompaniment'
import './accompaniment.css'

const SPEED_STEP_PERCENT = 5
const BEAT_MODES: { value: BeatMode; label: string }[] = [
  { value: 'click', label: 'Clic' },
  { value: 'drums', label: 'Batería' },
]
/** Elementos donde la barra espaciadora ya hace algo propio (o no debe pausar). */
const OWN_SPACE =
  'button, input[type="radio"], input[type="checkbox"], input[type="range"], a'

interface PanelProps {
  controller: AccompanimentController
}

function SourceChoice({
  option,
  checked,
  onSelect,
}: {
  option: SourceOption
  checked: boolean
  onSelect: () => void
}) {
  const reasonId = `accompaniment-reason-${option.id}`
  return (
    <label
      className="accompaniment__choice"
      data-disabled={option.disabledReason ? 'true' : undefined}
    >
      <input
        type="radio"
        name="accompaniment-source"
        checked={checked}
        disabled={option.disabledReason !== null}
        aria-describedby={option.disabledReason ? reasonId : undefined}
        onChange={onSelect}
      />
      <span>{option.label}</span>
      {option.experimental && (
        <span className="accompaniment__tag">experimental</span>
      )}
      {option.disabledReason && (
        <span id={reasonId} className="accompaniment__reason">
          {option.disabledReason}
        </span>
      )}
    </label>
  )
}

function BeatModeSelector({
  value,
  onChange,
}: {
  value: BeatMode
  onChange: (mode: BeatMode) => void
}) {
  return (
    <div
      className="accompaniment__sub"
      role="radiogroup"
      aria-label="Sonido del metrónomo"
    >
      {BEAT_MODES.map(({ value: mode, label }) => (
        <label key={mode} className="accompaniment__choice">
          <input
            type="radio"
            name="accompaniment-beat-mode"
            checked={mode === value}
            onChange={() => onChange(mode)}
          />
          <span>{label}</span>
        </label>
      ))}
    </div>
  )
}

function AudioStatus({
  controller,
  audio,
}: {
  controller: AccompanimentController
  audio: ReturnType<AccompanimentController['state']>['audio']
}) {
  if (audio.status === 'loading')
    return (
      <p className="accompaniment__status" role="status">
        Cargando audio…
      </p>
    )
  if (audio.status !== 'error') return null
  return (
    <p
      className="accompaniment__status accompaniment__status--error"
      role="alert"
    >
      {audio.error}
      <button
        type="button"
        className="explore-retry"
        onClick={() => controller.retryAudio()}
      >
        Reintentar descarga
      </button>
    </p>
  )
}

function PositionReadout({
  controller,
  duration,
}: {
  controller: AccompanimentController
  duration: number
}) {
  const position = usePosition(controller)
  return (
    <span className="accompaniment__time">
      {formatTime(position)} / {formatTime(duration)}
    </span>
  )
}

function loopLabel(marks: {
  a: number | null
  b: number | null
}): string | null {
  const parts = [
    marks.a !== null ? `A ${formatTime(marks.a)}` : null,
    marks.b !== null ? `B ${formatTime(marks.b)}` : null,
  ].filter((part) => part !== null)
  return parts.length > 0 ? parts.join(' – ') : null
}

/** Panel de acompañamiento: fuente, transporte, velocidad y loop. Sin lógica de audio. */
export function AccompanimentPanel({ controller }: PanelProps) {
  const state = useAccompanimentState(controller)
  const options = sourceOptions(state.availability)
  const marked = loopLabel(state.marks)
  const speedPercent = Math.round(state.speed * 100)

  function onKeyDown(event: KeyboardEvent<HTMLElement>) {
    if (event.key !== ' ' || (event.target as Element).closest(OWN_SPACE))
      return
    event.preventDefault()
    controller.toggle()
  }

  return (
    <section
      className="accompaniment"
      aria-label="Acompañamiento"
      tabIndex={-1}
      onKeyDown={onKeyDown}
    >
      <h3 className="progress-subtitle">Acompañamiento</h3>
      <div
        className="accompaniment__sources"
        role="radiogroup"
        aria-label="Fuente de acompañamiento"
      >
        {options.map((option) => (
          <SourceChoice
            key={option.id}
            option={option}
            checked={option.id === state.source}
            onSelect={() => controller.setSource(option.id)}
          />
        ))}
      </div>
      {state.source === 'metronome' && (
        <BeatModeSelector
          value={state.beatMode}
          onChange={(mode) => controller.setBeatMode(mode)}
        />
      )}
      <AudioStatus controller={controller} audio={state.audio} />

      <div className="accompaniment__transport">
        <button
          type="button"
          className="explore-submit"
          onClick={() => controller.toggle()}
        >
          {state.playing ? 'Pausar' : 'Reproducir'}
        </button>
        <PositionReadout controller={controller} duration={state.duration} />
      </div>

      <label className="accompaniment__speed">
        <span>Velocidad</span>
        <input
          type="range"
          min={MIN_SPEED * 100}
          max={MAX_SPEED * 100}
          step={SPEED_STEP_PERCENT}
          value={speedPercent}
          aria-label="Velocidad"
          onChange={(event) =>
            controller.setSpeed(Number(event.target.value) / 100)
          }
        />
        <output>{speedPercent} %</output>
      </label>

      <div className="accompaniment__loop" role="group" aria-label="Loop A-B">
        <button
          type="button"
          className="explore-mode"
          onClick={() => controller.markA()}
        >
          Marcar A
        </button>
        <button
          type="button"
          className="explore-mode"
          onClick={() => controller.markB()}
        >
          Marcar B
        </button>
        <button
          type="button"
          className="explore-mode"
          disabled={!state.loop && !marked}
          onClick={() => controller.clearLoop()}
        >
          Quitar loop
        </button>
        {marked && <output aria-label="Loop">{marked}</output>}
      </div>
    </section>
  )
}
