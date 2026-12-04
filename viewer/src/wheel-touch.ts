// SPDX-License-Identifier: Apache-2.0
/**
 * Two fingers on a trackpad, as one finger on a touch screen -- the way a Mac mirrors an iPhone.
 *
 * A scroll over the device's screen puts a finger down where the pointer is and moves it with the content: the
 * finger travels the way the fingers on the trackpad do, as far as the content moved on the page, in both axes. The
 * trackpad's own momentum keeps moving it, and once the wheel has been still for `WHEEL_LIFT_MS` the finger lifts
 * where it stopped -- still, so the device adds no fling of its own to the one the Mac already played. A finger that
 * reaches the screen's edge lifts and is put down again where it started, on the next movement.
 *
 * Nothing goes down until the wheel has moved `WHEEL_START_PT` of the device's points, so a brush of the trackpad is
 * never a tap; that first movement also says which way the finger goes. A swipe to the right that starts within
 * `EDGE_ZONE` of the screen's left edge goes down on the edge itself -- iOS's swipe back -- and lifts for good at the
 * other side. Elsewhere the finger goes down at least `INSET` in from every edge, clear of the swipes the system keeps
 * for itself there.
 */
import type { ClientInput, Size } from './protocol.generated'
import type { Rect } from './screen-canvas'

/** How long the wheel is still before the finger lifts. */
export const WHEEL_LIFT_MS = 120
/** How far, in the device's points, the wheel moves before a finger goes down. */
export const WHEEL_START_PT = 12
/** The share of the screen's width, from its left edge, where a swipe to the right goes back. */
export const EDGE_ZONE = 0.1
/** Where a swipe back goes down: on the left edge. */
export const EDGE_X = 0.004
/** How far from every edge, as a share of the screen, any other finger goes down. */
export const INSET = 0.06
/** How near the edge, as a share of the screen, a moving finger may go before it lifts. */
export const TRAVEL_MARGIN = 0.02
/** A line of a wheel that scrolls by lines, in CSS pixels. */
export const LINE_PX = 16

type Point = { x: number; y: number }

export interface WheelTouchOptions {
  /** Where the device's screen is drawn, in CSS pixels of the page. */
  area(): Rect
  /** The device's screen in its own points. */
  points(): Size
  /** Send a finger's message; false when it went nowhere. */
  send(message: ClientInput): boolean
  /** The least time between two moves sent. */
  moveMs: number
  /** A finger going down went nowhere: the screen is not connected. */
  onUnsent?(): void
}

export interface WheelTouch {
  /** Take a wheel's movement at a share of the screen (`nx`, `ny`); false when it is not one to take -- a finger that
   * is not down yet, from a pointer off the screen. */
  wheel(event: WheelEvent, at: { nx: number; ny: number; inside: boolean }): boolean
  /** Whether a finger is down, or about to be, for a wheel. */
  readonly active: boolean
  /** Lift a finger that is down, now: a press on the screen, or a menu over it, comes first. */
  lift(): void
  /** Forget a finger without lifting it: the connection ended. */
  release(): void
  destroy(): void
}

const share = (value: number): number => Math.round(value * 10000) / 10000
const clamp = (value: number, low: number, high: number): number => Math.min(high, Math.max(low, value))

type State =
  | { kind: 'idle' }
  /** Gathering movement before a finger goes down: from `from`, the pointer's place, or again at `start`. */
  | { kind: 'gathering'; from: Point; start: Point | null; edge: boolean; moved: Point }
  | { kind: 'down'; at: Point; start: Point; edge: boolean }
  /** A swipe back that reached the other side: nothing more until the wheel is still. */
  | { kind: 'spent' }

export function createWheelTouch(options: WheelTouchOptions): WheelTouch {
  let state: State = { kind: 'idle' }
  let quiet: number | null = null
  let pending: number | null = null
  let moved = false
  let sentAt = Number.NEGATIVE_INFINITY

  const point = (at: Point) => ({ nx: share(at.x), ny: share(at.y) })

  function flush(): void {
    if (pending !== null) window.clearTimeout(pending)
    pending = null
    if (state.kind !== 'down' || !moved) return
    moved = false
    sentAt = performance.now()
    options.send({ type: 'touch', phase: 'move', ...point(state.at) })
  }

  function schedule(): void {
    moved = true
    const wait = sentAt + options.moveMs - performance.now()
    if (wait <= 0) flush()
    else pending ??= window.setTimeout(flush, wait)
  }

  /** Lift a finger that is down where it is, after the move still waiting. */
  function up(): void {
    if (state.kind !== 'down') return
    flush()
    options.send({ type: 'touch', phase: 'up', ...point(state.at) })
  }

  function stop(): void {
    if (quiet !== null) window.clearTimeout(quiet)
    if (pending !== null) window.clearTimeout(pending)
    quiet = pending = null
    moved = false
  }

  function still(): void {
    quiet = null
    up()
    stop()
    state = { kind: 'idle' }
  }

  /** Where a finger goes down, once the first movement says which way it goes. */
  function startOf(from: Point, by: Point, size: Size): { start: Point; edge: boolean } {
    const across = by.x * size.w
    if (from.x <= EDGE_ZONE && across > 0 && across > Math.abs(by.y * size.h)) {
      return { start: { x: EDGE_X, y: clamp(from.y, INSET, 1 - INSET) }, edge: true }
    }
    return { start: { x: clamp(from.x, INSET, 1 - INSET), y: clamp(from.y, INSET, 1 - INSET) }, edge: false }
  }

  function gather(current: Extract<State, { kind: 'gathering' }>, by: Point): void {
    const sum = { x: current.moved.x + by.x, y: current.moved.y + by.y }
    const size = options.points()
    if (Math.hypot(sum.x * size.w, sum.y * size.h) < WHEEL_START_PT) {
      state = { ...current, moved: sum }
      return
    }
    const chosen = current.start ? { start: current.start, edge: current.edge } : startOf(current.from, sum, size)
    state = { kind: 'down', at: chosen.start, start: chosen.start, edge: chosen.edge }
    sentAt = Number.NEGATIVE_INFINITY
    if (!options.send({ type: 'touch', phase: 'down', ...point(chosen.start) })) options.onUnsent?.()
    travel(sum)
  }

  function travel(by: Point): void {
    if (state.kind !== 'down') return
    const next = { x: state.at.x + by.x, y: state.at.y + by.y }
    const low = TRAVEL_MARGIN
    const high = 1 - TRAVEL_MARGIN
    const inside = next.x >= low && next.x <= high && next.y >= low && next.y <= high
    state.at = { x: clamp(next.x, low, high), y: clamp(next.y, low, high) }
    schedule()
    if (inside) return
    // At the edge: lift here. A swipe back is done; anything else goes down again where it began, when it moves on.
    const { start, edge } = state
    up()
    state = edge ? { kind: 'spent' } : { kind: 'gathering', from: start, start, edge, moved: { x: 0, y: 0 } }
  }

  return {
    wheel(event, at) {
      if (state.kind === 'idle' && !at.inside) return false
      const area = options.area()
      if (area.w <= 0 || area.h <= 0) return false
      const unit = event.deltaMode === 1 ? LINE_PX : event.deltaMode === 2 ? area.h : 1
      // The content moves with the wheel, so the finger moves against what it scrolls.
      const by = { x: (-event.deltaX * unit) / area.w, y: (-event.deltaY * unit) / area.h }
      if (quiet !== null) window.clearTimeout(quiet)
      quiet = window.setTimeout(still, WHEEL_LIFT_MS)
      if (state.kind === 'idle') {
        state = { kind: 'gathering', from: { x: at.nx, y: at.ny }, start: null, edge: false, moved: { x: 0, y: 0 } }
      }
      if (state.kind === 'gathering') gather(state, by)
      else travel(by)
      return true
    },
    get active() {
      return state.kind !== 'idle'
    },
    lift() {
      up()
      stop()
      state = { kind: 'idle' }
    },
    release() {
      stop()
      state = { kind: 'idle' }
    },
    destroy() {
      stop()
    },
  }
}
