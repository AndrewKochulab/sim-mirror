// SPDX-License-Identifier: Apache-2.0
/**
 * A pinch, as two fingers pinching the device's screen: of a trackpad, or of two fingers on a phone or an iPad.
 *
 * Safari says a pinch with gesture events, whose scale is how far the fingers have spread since it began; Chromium and
 * Firefox send it as a wheel with ctrl held, each step zooming by `exp(-deltaY / 100)`. Either way two fingers go down
 * either side of the pointer, side by side and `PINCH_SPREAD` of the screen's narrower side apart, and move apart or
 * together as the scale changes -- one `multi_touch` message a move, at most one every `moveMs`. They lift where they
 * are when Safari's gesture ends, or once the wheel has been still for `WHEEL_LIFT_MS`.
 *
 * Two fingers on a touch screen go where they are: each has its place, and they are moved as they move.
 *
 * A trackpad's fingers stay on the screen: the pointer's place is kept `INSET` from every edge, and the fingers `EDGE` from its
 * sides and never nearer each other than `NEAREST_PT`. Two fingers go only to a device that takes them
 * (`input_multitouch`); on any other, the pinch is refused once -- `onRefused` -- and sends nothing.
 */
import type { ClientInput, Finger, Size } from './protocol.generated'
import type { Rect } from './screen-canvas'
import { INSET, LINE_PX, WHEEL_LIFT_MS } from './wheel-touch'

/** How far apart the fingers go down, as a share of the screen's narrower side. */
export const PINCH_SPREAD = 0.25
/** How near the fingers come to the screen's sides, as a share of its width. */
export const EDGE = 0.04
/** The nearest the fingers come to each other, in the device's points. */
export const NEAREST_PT = 20
/** How far a wheel's step zooms: by `exp(-deltaY / WHEEL_ZOOM)`, as browsers zoom a page by it. */
export const WHEEL_ZOOM = 100

export interface PinchTouchOptions {
  /** Where the device's screen is drawn, in CSS pixels of the page. */
  area(): Rect
  /** The device's screen in its own points. */
  points(): Size
  /** Send the fingers' message; false when it went nowhere. */
  send(message: ClientInput): boolean
  /** Whether the device takes two fingers at once. */
  can(): boolean
  /** The least time between two moves sent. */
  moveMs: number
  /** The fingers going down went nowhere: the screen is not connected. */
  onUnsent?(): void
  /** A pinch the device cannot take: said once a pinch. */
  onRefused?(): void
}

export type At = { nx: number; ny: number }
type Point = { x: number; y: number }
/** Where two fingers are, as shares of the screen. */
export type Two = readonly [At, At]

export interface PinchTouch {
  /** Safari's gesture began at a share of the screen. */
  start(at: At): void
  /** Two fingers of a touch screen went down here. */
  put(at: Two): void
  /** The two are here now. */
  spread(at: Two): void
  /** Safari's gesture is at `scale` times the spread it began with. */
  scale(scale: number): void
  /** Safari's gesture ended, or a finger of a touch screen lifted. */
  end(): void
  /** Take a ctrl+wheel at a share of the screen; false when it is not one to take: off the screen, with no pinch under way. */
  wheel(event: WheelEvent, at: At & { inside: boolean }): boolean
  /** Whether a pinch is under way, or refused until it ends. */
  readonly active: boolean
  /** Lift the fingers now: a press on the screen, or a menu over it, comes first. */
  lift(): void
  /** Forget the fingers without lifting them: the connection ended. */
  release(): void
  destroy(): void
}

const share = (value: number): number => Math.round(value * 10000) / 10000
const clamp = (value: number, low: number, high: number): number => Math.min(high, Math.max(low, value))

type State =
  | { kind: 'idle' }
  /** A pinch the device cannot take: nothing goes until it ends. */
  | { kind: 'refused' }
  /** Two fingers down around `center`, `base` points apart at scale 1, now `scale`. */
  | { kind: 'down'; center: Point; base: number; scale: number }
  /** Two real ones, where they are. */
  | { kind: 'put'; at: Two }

export function createPinchTouch(options: PinchTouchOptions): PinchTouch {
  let state: State = { kind: 'idle' }
  let quiet: number | null = null
  let pending: number | null = null
  let moved = false
  let sentAt = Number.NEGATIVE_INFINITY

  /** The fingers, either side of the centre, `scale` times the spread they began with -- kept on the screen. */
  function fingers(down: Extract<State, { kind: 'down' | 'put' }>): Finger[] {
    if (down.kind === 'put') return down.at.map(({ nx, ny }) => ({ nx: share(clamp(nx, 0, 1)), ny: share(clamp(ny, 0, 1)) }))
    const size = options.points()
    const x = down.center.x * size.w
    const room = Math.max(NEAREST_PT, 2 * Math.min(x - EDGE * size.w, size.w * (1 - EDGE) - x))
    const half = clamp(down.base * down.scale, NEAREST_PT, room) / 2 / size.w
    return [
      { nx: share(down.center.x - half), ny: share(down.center.y) },
      { nx: share(down.center.x + half), ny: share(down.center.y) },
    ]
  }

  function flush(): void {
    if (pending !== null) window.clearTimeout(pending)
    pending = null
    if ((state.kind !== 'down' && state.kind !== 'put') || !moved) return
    moved = false
    sentAt = performance.now()
    options.send({ type: 'multi_touch', phase: 'move', fingers: fingers(state) })
  }

  function schedule(): void {
    moved = true
    const wait = sentAt + options.moveMs - performance.now()
    if (wait <= 0) flush()
    else pending ??= window.setTimeout(flush, wait)
  }

  function begin(at: At): void {
    if (!options.can()) {
      state = { kind: 'refused' }
      options.onRefused?.()
      return
    }
    const size = options.points()
    const center = { x: clamp(at.nx, INSET, 1 - INSET), y: clamp(at.ny, INSET, 1 - INSET) }
    const down = { kind: 'down' as const, center, base: PINCH_SPREAD * Math.min(size.w, size.h), scale: 1 }
    goDown(down)
  }

  function goDown(down: Extract<State, { kind: 'down' | 'put' }>): void {
    state = down
    sentAt = performance.now()
    if (!options.send({ type: 'multi_touch', phase: 'down', fingers: fingers(down) })) options.onUnsent?.()
  }

  function to(scale: number): void {
    if (state.kind !== 'down' || !Number.isFinite(scale) || scale <= 0 || scale === state.scale) return
    state.scale = scale
    schedule()
  }

  /** Lift the fingers where they are, after the move still waiting, and forget the pinch. */
  function finish(): void {
    if (state.kind === 'down' || state.kind === 'put') {
      flush()
      options.send({ type: 'multi_touch', phase: 'up', fingers: fingers(state) })
    }
    stop()
    state = { kind: 'idle' }
  }

  function stop(): void {
    if (quiet !== null) window.clearTimeout(quiet)
    if (pending !== null) window.clearTimeout(pending)
    quiet = pending = null
    moved = false
  }

  return {
    start(at) {
      finish()
      begin(at)
    },
    put(at) {
      finish()
      goDown({ kind: 'put', at })
    },
    spread(at) {
      if (state.kind !== 'put') return
      state = { kind: 'put', at }
      schedule()
    },
    scale: to,
    end: finish,
    wheel(event, at) {
      if (state.kind === 'idle' && !at.inside) return false
      const area = options.area()
      if (area.w <= 0 || area.h <= 0) return false
      if (quiet !== null) window.clearTimeout(quiet)
      quiet = window.setTimeout(finish, WHEEL_LIFT_MS)
      if (state.kind === 'idle') begin(at)
      if (state.kind === 'down') {
        const unit = event.deltaMode === 1 ? LINE_PX : event.deltaMode === 2 ? area.h : 1
        to(state.scale * Math.exp((-event.deltaY * unit) / WHEEL_ZOOM))
      }
      return true
    },
    get active() {
      return state.kind !== 'idle'
    },
    lift: finish,
    release() {
      stop()
      state = { kind: 'idle' }
    },
    destroy() {
      stop()
    },
  }
}
