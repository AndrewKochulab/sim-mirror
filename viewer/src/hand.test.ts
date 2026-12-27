// SPDX-License-Identifier: Apache-2.0
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { createHand, type Hand } from './hand'
import type { ClientInput } from './protocol.generated'

let over: HTMLElement
let hand: Hand

beforeEach(() => {
  vi.useFakeTimers()
  over = document.createElement('div')
  hand = createHand(over)
})

afterEach(() => {
  hand.destroy()
  vi.useRealTimers()
})

const touch = (phase: 'down' | 'move' | 'up' | 'cancel', nx: number, ny: number) => hand.sent({ type: 'touch', phase, nx, ny } as ClientInput)
const two = (phase: 'down' | 'move' | 'up' | 'cancel', left: number, right: number) => hand.sent({
  type: 'multi_touch', phase, fingers: [{ nx: left, ny: 0.5 }, { nx: right, ny: 0.5 }],
} as ClientInput)
const marks = () => [...over.children].map((mark) => mark.className.replace('smv-hand smv-hand-', ''))
const first = () => (over.firstElementChild as HTMLElement).style

it('draws a ring where a finger pressed, and takes it away', () => {
  touch('down', 0.25, 0.5)
  expect(marks()).toEqual([])
  touch('move', 0.26, 0.5)
  touch('up', 0.26, 0.5)
  expect(marks()).toEqual(['ring'])
  expect([first().left, first().top]).toEqual(['26%', '50%'])
  vi.runAllTimers()
  expect(marks()).toEqual([])
})

it('draws a trail as long as a sweep up or down, faded where it began', () => {
  touch('down', 0.5, 0.8)
  touch('up', 0.5, 0.3)
  expect([marks(), first().top, first().height, first().getPropertyValue('--smv-hand-turn')]).toEqual([['trail'], '30%', '50%', '0deg'])
  vi.runAllTimers()
  touch('down', 0.5, 0.3)
  touch('up', 0.5, 0.8)
  expect([first().top, first().getPropertyValue('--smv-hand-turn')]).toEqual(['30%', '180deg'])
})

it('draws nothing for a sweep to the side, one that was called off, or an end without a beginning', () => {
  touch('down', 0.1, 0.5)
  touch('up', 0.9, 0.5)
  touch('down', 0.5, 0.5)
  touch('cancel', 0.5, 0.5)
  touch('up', 0.5, 0.5)
  two('move', 0.4, 0.6)
  two('up', 0.4, 0.6)
  two('down', 0.4, 0.6)
  two('cancel', 0.4, 0.6)
  hand.sent({ type: 'button', name: 'home' })
  // The one press left over from the third: its own down was called off, so it is no press.
  expect(marks()).toEqual([])
})

it('draws two rings where two fingers parted or came together, each from where it came', () => {
  const from = () => [...over.children].map((mark) => (mark as HTMLElement).style.getPropertyValue('--smv-hand-from'))
  two('down', 0.45, 0.55)
  two('move', 0.3, 0.7)
  two('up', 0.3, 0.7)
  expect([marks(), from()]).toEqual([['finger', 'finger'], ['34px', '-34px']])
  vi.runAllTimers()
  two('down', 0.2, 0.8)
  two('up', 0.4, 0.6)
  expect(from()).toEqual(['-34px', '34px'])
})

it('goes with its own movement where the page animates it', () => {
  const animated = vi.fn(() => [{}])
  HTMLElement.prototype.getAnimations = animated as never
  touch('down', 0.5, 0.5)
  touch('up', 0.5, 0.5)
  vi.runAllTimers()
  expect(marks()).toEqual(['ring'])
  over.firstElementChild!.dispatchEvent(new Event('animationend'))
  expect(marks()).toEqual([])
  delete (HTMLElement.prototype as Partial<HTMLElement>).getAnimations
})
