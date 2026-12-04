// SPDX-License-Identifier: Apache-2.0
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { INPUT_CLOCK } from '../test-support/viewer-harness'
import type { ClientInput } from './protocol.generated'
import {
  EDGE_X, INSET, LINE_PX, TRAVEL_MARGIN, WHEEL_LIFT_MS, WHEEL_START_PT, createWheelTouch,
} from './wheel-touch'

const MOVE_MS = 16
/** The screen drawn 400 by 800 CSS pixels, for a device 400 by 800 points: a pixel of wheel is a point of finger. */
const AREA = { x: 0, y: 0, w: 400, h: 800 }

function made(sends = true) {
  const sent: ClientInput[] = []
  const onUnsent = vi.fn()
  let area = AREA
  const wheel = createWheelTouch({
    area: () => area,
    points: () => ({ w: 400, h: 800 }),
    send: (message) => {
      sent.push(message)
      return sends
    },
    moveMs: MOVE_MS,
    onUnsent,
  })
  /** The wheel moved this far, the pointer at this share of the screen. */
  const roll = (deltaX: number, deltaY: number, nx = 0.5, ny = 0.5, init: WheelEventInit = {}) =>
    wheel.wheel(new WheelEvent('wheel', { deltaX, deltaY, ...init }), { nx, ny, inside: nx >= 0 && nx <= 1 })
  return { wheel, sent, roll, onUnsent, setArea: (next: typeof AREA) => { area = next } }
}

const touch = (phase: string, nx: number, ny: number) => ({ type: 'touch', phase, nx, ny })

describe('a trackpad scroll as a finger on the screen', () => {
  beforeEach(() => {
    vi.useFakeTimers(INPUT_CLOCK)
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('goes down only once the wheel has moved far enough, then follows it and lifts where it stopped', () => {
    const { wheel, sent, roll } = made()
    expect(roll(0, 5)).toBe(true)
    expect(wheel.active).toBe(true)
    expect(sent).toEqual([])
    // 5 + 10 points: past WHEEL_START_PT. The content scrolls down, so the finger goes up.
    roll(0, 10)
    expect(sent).toEqual([touch('down', 0.5, 0.5), touch('move', 0.5, 0.4813)])
    // Moves within MOVE_MS wait for it, and go as one.
    roll(0, 40)
    roll(0, 40)
    expect(sent).toHaveLength(2)
    vi.advanceTimersByTime(MOVE_MS)
    expect(sent[2]).toEqual(touch('move', 0.5, 0.3813))
    roll(-20, 0)
    vi.advanceTimersByTime(WHEEL_LIFT_MS - 1)
    expect(sent.at(-1)).toEqual(touch('move', 0.55, 0.3813))
    vi.advanceTimersByTime(1)
    expect(sent.at(-1)).toEqual(touch('up', 0.55, 0.3813))
    expect(wheel.active).toBe(false)
    expect(WHEEL_START_PT).toBeGreaterThan(5)
  })

  it('lifts a finger whose last move is still waiting at the place it moved to', () => {
    const { sent, roll } = made()
    roll(0, 20)
    roll(0, 20)
    vi.advanceTimersByTime(WHEEL_LIFT_MS)
    expect(sent).toEqual([touch('down', 0.5, 0.5), touch('move', 0.5, 0.475), touch('move', 0.5, 0.45), touch('up', 0.5, 0.45)])
  })

  it('never taps: a brush of the trackpad too short to scroll sends nothing', () => {
    const { wheel, sent, roll } = made()
    roll(3, 4)
    vi.advanceTimersByTime(WHEEL_LIFT_MS)
    expect(sent).toEqual([])
    expect(wheel.active).toBe(false)
  })

  it('counts a wheel that scrolls by lines or pages in pixels', () => {
    const lines = made()
    lines.roll(0, 1, 0.5, 0.5, { deltaMode: 1 })
    expect(lines.sent.at(-1)).toEqual(touch('move', 0.5, 0.5 - LINE_PX / 800))
    const pages = made()
    pages.roll(0, 0.25, 0.5, 0.5, { deltaMode: 2 })
    expect(pages.sent.at(-1)).toEqual(touch('move', 0.5, 0.25))
  })

  it('puts a finger down clear of the edges the system keeps for itself', () => {
    const { sent, roll } = made()
    roll(0, -20, 0.99, 0.995)
    expect(sent[0]).toEqual(touch('down', 1 - INSET, 1 - INSET))
  })

  it('goes back from the left edge: a swipe to the right that starts near it goes down on the edge itself', () => {
    const { wheel, sent, roll } = made()
    // Natural scrolling: the fingers move right, so the content scrolls left.
    expect(roll(-30, 2, 0.05, 0.4)).toBe(true)
    expect(sent.slice(0, 2)).toEqual([touch('down', EDGE_X, 0.4), touch('move', 0.079, 0.3975)])
    // Across the whole screen: it lifts at the other side, and goes down no more until the wheel is still.
    roll(-500, 0, 0.05, 0.4)
    expect(sent.at(-1)).toEqual(touch('up', 1 - TRAVEL_MARGIN, 0.3975))
    const sentBefore = sent.length
    roll(-60, 0, 0.05, 0.4)
    vi.advanceTimersByTime(MOVE_MS)
    expect(sent).toHaveLength(sentBefore)
    expect(wheel.active).toBe(true)
    vi.advanceTimersByTime(WHEEL_LIFT_MS)
    expect(wheel.active).toBe(false)
    expect(sent).toHaveLength(sentBefore)
  })

  it('scrolls across rather than going back when the swipe goes left, or starts away from the edge', () => {
    const left = made()
    left.roll(30, 0, 0.05, 0.4)
    expect(left.sent[0]).toEqual(touch('down', INSET, 0.4))
    const away = made()
    away.roll(-30, 0, 0.3, 0.4)
    expect(away.sent[0]).toEqual(touch('down', 0.3, 0.4))
    const down = made()
    down.roll(-5, -30, 0.05, 0.4)
    expect(down.sent[0]).toEqual(touch('down', INSET, 0.4))
  })

  it('lifts at the edge and goes down again where it began when the scroll goes on, with nothing between', () => {
    const { sent, roll } = made()
    roll(0, 200, 0.5, 0.3)
    // From 0.3 up by a quarter: past the top, so it lifts at the margin.
    expect(sent).toEqual([touch('down', 0.5, 0.3), touch('move', 0.5, 0.05)])
    roll(0, 100, 0.5, 0.3)
    expect(sent.slice(2)).toEqual([touch('move', 0.5, TRAVEL_MARGIN), touch('up', 0.5, TRAVEL_MARGIN)])
    // The momentum's tail, too short to scroll, puts nothing down.
    roll(0, 4, 0.5, 0.3)
    expect(sent).toHaveLength(4)
    roll(0, 20, 0.5, 0.3)
    expect(sent.slice(4)).toEqual([touch('down', 0.5, 0.3), touch('move', 0.5, 0.27)])
  })

  it('takes a wheel only over the screen until a finger is down, and then wherever the pointer is', () => {
    const { wheel, sent, roll } = made()
    expect(roll(0, 30, -1, 0.5)).toBe(false)
    expect(wheel.active).toBe(false)
    roll(0, 30)
    expect(roll(0, 10, -1, 0.5)).toBe(true)
    vi.advanceTimersByTime(MOVE_MS)
    expect(sent.at(-1)).toEqual(touch('move', 0.5, 0.45))
  })

  it('takes nothing before the screen is laid out', () => {
    const { roll, setArea, sent } = made()
    setArea({ x: 0, y: 0, w: 0, h: 0 })
    expect(roll(0, 30)).toBe(false)
    expect(sent).toEqual([])
  })

  it('lifts at once for a press on the screen, and forgets the finger when the connection ends', () => {
    const { wheel, sent, roll } = made()
    wheel.lift()
    expect(sent).toEqual([])
    roll(0, 30)
    wheel.lift()
    expect(sent.at(-1)).toEqual(touch('up', 0.5, 0.4625))
    expect(wheel.active).toBe(false)
    roll(0, 30)
    const count = sent.length
    wheel.release()
    vi.advanceTimersByTime(WHEEL_LIFT_MS)
    expect(sent).toHaveLength(count)
    roll(0, 30)
    roll(0, 30)
    wheel.destroy()
    vi.advanceTimersByTime(WHEEL_LIFT_MS)
    expect(sent).toHaveLength(count + 2)
  })

  it('says when a finger going down went nowhere', () => {
    const { roll, onUnsent } = made(false)
    roll(0, 30)
    expect(onUnsent).toHaveBeenCalledTimes(1)
  })
})
