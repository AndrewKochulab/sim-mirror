// SPDX-License-Identifier: Apache-2.0
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { INPUT_CLOCK } from '../test-support/viewer-harness'
import { NEAREST_PT, WHEEL_ZOOM, createPinchTouch } from './pinch-touch'
import type { ClientInput } from './protocol.generated'
import { LINE_PX, WHEEL_LIFT_MS } from './wheel-touch'

const MOVE_MS = 16
/** The screen drawn 400 by 800 CSS pixels, for a device 400 by 800 points. */
const AREA = { x: 0, y: 0, w: 400, h: 800 }

function made({ sends = true, can = true } = {}) {
  const sent: ClientInput[] = []
  const onUnsent = vi.fn()
  const onRefused = vi.fn()
  let area = AREA
  const pinch = createPinchTouch({
    area: () => area,
    points: () => ({ w: 400, h: 800 }),
    send: (message) => {
      sent.push(message)
      return sends
    },
    can: () => can,
    moveMs: MOVE_MS,
    onUnsent,
    onRefused,
  })
  /** A ctrl+wheel this far, the pointer at this share of the screen. */
  const zoom = (deltaY: number, nx = 0.5, ny = 0.5, init: WheelEventInit = {}) =>
    pinch.wheel(new WheelEvent('wheel', { deltaY, ctrlKey: true, ...init }), { nx, ny, inside: nx >= 0 && nx <= 1 })
  return { pinch, sent, zoom, onUnsent, onRefused, setArea: (next: typeof AREA) => { area = next } }
}

/** Two fingers either side of `x` at `y`, `apart` points apart on the 400-point screen. */
const fingers = (phase: string, x: number, y: number, apart: number) => ({
  type: 'multi_touch', phase,
  fingers: [{ nx: Math.round((x - apart / 800) * 10000) / 10000, ny: y }, { nx: Math.round((x + apart / 800) * 10000) / 10000, ny: y }],
})

describe('a trackpad pinch as two fingers on the screen', () => {
  beforeEach(() => {
    vi.useFakeTimers(INPUT_CLOCK)
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('puts two fingers down either side of the pointer, spreads them with Safari’s scale and lifts them at its end', () => {
    const { pinch, sent } = made()
    pinch.start({ nx: 0.5, ny: 0.5 })
    expect(pinch.active).toBe(true)
    // A quarter of the narrower side apart: 100 points.
    expect(sent).toEqual([fingers('down', 0.5, 0.5, 100)])
    pinch.scale(1.5)
    pinch.scale(2)
    // Moves within MOVE_MS wait for it, and go as one.
    expect(sent).toHaveLength(1)
    vi.advanceTimersByTime(MOVE_MS)
    expect(sent[1]).toEqual(fingers('move', 0.5, 0.5, 200))
    // A move long enough after the last goes at once.
    vi.advanceTimersByTime(MOVE_MS)
    pinch.scale(1)
    expect(sent[2]).toEqual(fingers('move', 0.5, 0.5, 100))
    pinch.scale(0.5)
    pinch.end()
    // The move still waiting goes before the fingers lift.
    expect(sent.slice(3)).toEqual([fingers('move', 0.5, 0.5, 50), fingers('up', 0.5, 0.5, 50)])
    expect(pinch.active).toBe(false)
    pinch.scale(3)
    pinch.end()
    vi.advanceTimersByTime(MOVE_MS)
    expect(sent).toHaveLength(5)
  })

  it('keeps the fingers on the screen and apart however far it pinches', () => {
    const { pinch, sent } = made()
    // The pointer at the screen's corner is taken in from its edges, and the fingers stop short of its sides.
    pinch.start({ nx: 0.01, ny: 1 })
    expect(sent[0]).toEqual(fingers('down', 0.06, 0.94, NEAREST_PT))
    pinch.end()
    pinch.start({ nx: 0.5, ny: 0.5 })
    pinch.scale(10)
    pinch.scale(Number.NaN)
    pinch.scale(-1)
    vi.advanceTimersByTime(MOVE_MS)
    expect(sent.at(-1)).toEqual(fingers('move', 0.5, 0.5, 368))
    pinch.scale(0.01)
    vi.advanceTimersByTime(MOVE_MS)
    expect(sent.at(-1)).toEqual(fingers('move', 0.5, 0.5, NEAREST_PT))
    // A new gesture lifts the one under way first.
    pinch.start({ nx: 0.5, ny: 0.5 })
    expect(sent.slice(-2)).toEqual([fingers('up', 0.5, 0.5, NEAREST_PT), fingers('down', 0.5, 0.5, 100)])
  })

  it('zooms by each step of a ctrl+wheel and lifts once the wheel is still', () => {
    const { pinch, sent, zoom } = made()
    expect(zoom(-WHEEL_ZOOM * Math.log(2))).toBe(true)
    expect(sent).toEqual([fingers('down', 0.5, 0.5, 100)])
    vi.advanceTimersByTime(MOVE_MS)
    expect(sent[1]).toEqual(fingers('move', 0.5, 0.5, 200))
    // A wheel by lines, and one by pages, zoom as far as the lines and the page go.
    zoom(WHEEL_ZOOM * Math.log(2) / LINE_PX, 0.5, 0.5, { deltaMode: 1 })
    vi.advanceTimersByTime(MOVE_MS)
    expect(sent[2]).toEqual(fingers('move', 0.5, 0.5, 100))
    zoom(WHEEL_ZOOM * Math.log(2) / 800, 2, 0.5, { deltaMode: 2 })
    vi.advanceTimersByTime(WHEEL_LIFT_MS - 1)
    expect(sent.at(-1)).toEqual(fingers('move', 0.5, 0.5, 50))
    vi.advanceTimersByTime(1)
    expect(sent.at(-1)).toEqual(fingers('up', 0.5, 0.5, 50))
    expect(pinch.active).toBe(false)
  })

  it('takes no wheel off the screen or over a screen not drawn yet', () => {
    const { pinch, sent, zoom, setArea } = made()
    expect(zoom(-10, 1.5)).toBe(false)
    setArea({ x: 0, y: 0, w: 0, h: 0 })
    expect(zoom(-10)).toBe(false)
    expect(sent).toEqual([])
    expect(pinch.active).toBe(false)
  })

  it('says once that a device taking one finger cannot pinch, and sends nothing', () => {
    const { pinch, sent, zoom, onRefused } = made({ can: false })
    zoom(-10)
    zoom(-10)
    pinch.scale(2)
    expect(pinch.active).toBe(true)
    vi.advanceTimersByTime(WHEEL_LIFT_MS)
    expect(pinch.active).toBe(false)
    pinch.start({ nx: 0.5, ny: 0.5 })
    pinch.end()
    expect(onRefused).toHaveBeenCalledTimes(2)
    expect(sent).toEqual([])
  })

  it('says when the fingers went nowhere, lifts for a press and forgets them when the connection ends', () => {
    const { pinch, sent, onUnsent } = made({ sends: false })
    pinch.start({ nx: 0.5, ny: 0.5 })
    expect(onUnsent).toHaveBeenCalledTimes(1)
    pinch.lift()
    expect(sent.at(-1)).toEqual(fingers('up', 0.5, 0.5, 100))
    pinch.start({ nx: 0.5, ny: 0.5 })
    pinch.scale(2)
    pinch.release()
    vi.advanceTimersByTime(WHEEL_LIFT_MS)
    expect(sent).toHaveLength(3)
    expect(pinch.active).toBe(false)
    pinch.destroy()
  })

  it('moves the two fingers of a touch screen where they are, each at its own place', () => {
    const { pinch, sent, onUnsent } = made()
    const two = (phase: string, a: number[], b: number[]) =>
      ({ type: 'multi_touch', phase, fingers: [{ nx: a[0], ny: a[1] }, { nx: b[0], ny: b[1] }] })
    const at = (a: number[], b: number[]) => [{ nx: a[0], ny: a[1] }, { nx: b[0], ny: b[1] }] as const
    // There is nothing to spread before two went down.
    pinch.spread(at([0, 0], [1, 1]))
    pinch.put(at([0.4, 0.5], [0.6, 0.52]))
    pinch.scale(3)
    pinch.spread(at([0.3, 0.4], [0.7, 0.6]))
    vi.advanceTimersByTime(MOVE_MS)
    // One that slides off the screen stays at its edge.
    pinch.spread(at([-0.2, 0.31234], [0.8, 1.4]))
    pinch.end()
    expect(sent).toEqual([
      two('down', [0.4, 0.5], [0.6, 0.52]), two('move', [0.3, 0.4], [0.7, 0.6]), two('move', [0, 0.3123], [0.8, 1]),
      two('up', [0, 0.3123], [0.8, 1]),
    ])
    expect(pinch.active).toBe(false)
    expect(onUnsent).not.toHaveBeenCalled()
  })
})
