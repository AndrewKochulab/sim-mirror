// SPDX-License-Identifier: Apache-2.0
import { afterEach, expect, it, vi } from 'vitest'
import { DEVICE } from '../test-support/viewer-harness'
import { createStage, pointsOf, scaleOf, shapeOf, type Room } from './stage'

const PHONE = { w: 402, h: 874 }

afterEach(() => vi.unstubAllGlobals())

it('knows a device’s shape from its screen, whichever way it lies', () => {
  const of = (w: number, h: number, kind: 'simulator' | 'android' | 'mac' = 'simulator') => shapeOf({ kind }, { w, h })
  expect([of(402, 874), of(874, 402), of(375, 667), of(744, 1133), of(1133, 744)])
    .toEqual(['phone', 'phone', 'square-phone', 'tablet', 'tablet'])
  expect([of(412, 915, 'android'), of(800, 1280, 'android'), of(300, 200, 'mac')]).toEqual(['android', 'tablet', 'mac'])
  expect(shapeOf(null, PHONE)).toBe('phone')
})

it('stands one that has not said how large its screen is as the newest of its kind', () => {
  const of = (kind: 'simulator' | 'android' | 'mac' | null, name = '') => shapeOf({ kind }, pointsOf({ kind, name }))
  expect([of('simulator'), of('android'), of('mac'), of('simulator', 'iPad Air'), shapeOf(null, pointsOf(null))])
    .toEqual(['phone', 'android', 'mac', 'tablet', 'phone'])
})

it('draws a device as large as the room lets it be, never larger than it is unless asked, and never as a dot', () => {
  const whole = { w: 424, h: 896 }
  const at = (w: number, h: number, room: Room = 'wide', bigger = false) => scaleOf({ w, h }, whole, room, bigger)
  expect(at(4000, 4000)).toBe(1)
  expect(at(4000, 582)).toBeCloseTo((582 - 134) / 896)
  expect(at(282, 4000)).toBeCloseTo((282 - 70) / 424)
  expect(at(4000, 582, 'narrow')).toBeGreaterThan(at(4000, 582))
  expect(at(4000, 582, 'phone')).toBeLessThan(at(4000, 582))
  expect(at(4000, 582, 'wide', true)).toBeCloseTo(at(4000, 582) * 1.35)
  expect(at(80, 80)).toBe(0.2)
  // Before anything has a size.
  expect([at(0, 0), scaleOf({ w: 800, h: 600 }, { w: 0, h: 0 }, 'wide', false)]).toEqual([1, 1])
})

it('fits the device again when the room or the note changes, and says how large it is only when that changed', () => {
  let changed = () => undefined as void
  const seen: Element[] = []
  const left = vi.fn()
  vi.stubGlobal('ResizeObserver', class {
    constructor(then: () => void) { changed = then }
    observe(el: Element) { seen.push(el) }
    disconnect = left
  })
  const [stage, frame, note] = [0, 1, 2].map(() => document.createElement('div'))
  note.hidden = true
  const size = { w: 1000, h: 582 }
  Object.defineProperties(stage, { clientWidth: { get: () => size.w }, clientHeight: { get: () => size.h } })
  Object.defineProperty(note, 'offsetHeight', { value: 50 })
  const onScale = vi.fn()
  const made = createStage({ stage, frame, note, room: () => 'wide', onScale })
  expect(seen).toEqual([stage, note])
  made.show(DEVICE, PHONE)
  expect([frame.dataset.shape, frame.style.getPropertyValue('--smv-scale'), frame.style.width, frame.style.height])
    .toEqual(['phone', '0.5000', '212px', '448px'])
  changed()
  expect(onScale).toHaveBeenCalledOnce()
  note.hidden = false
  changed()
  expect(onScale).toHaveBeenLastCalledWith((582 - 61 - 134) / 896)
  note.hidden = true
  made.setBigger(true)
  expect([made.bigger, frame.style.height]).toEqual([true, `${896 * 0.5 * 1.35}px`])
  made.show({ ...DEVICE, kind: 'mac' }, { w: 400, h: 300 })
  expect([frame.dataset.shape, frame.style.width]).toEqual(['mac', '540px'])
  made.destroy()
  expect(left).toHaveBeenCalledOnce()
})
