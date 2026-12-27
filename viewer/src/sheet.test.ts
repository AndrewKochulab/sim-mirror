// SPDX-License-Identifier: Apache-2.0
import { afterEach, describe, expect, it, vi } from 'vitest'

import { createSheet } from './sheet'

/** A sheet 400 px high whose top edge is at 300, on a view laid out for this room. */
function made(room = 'phone') {
  const root = document.createElement('div')
  root.dataset.room = room
  root.innerHTML = '<div data-panel><div class="smv-sheet"><h2>Title</h2><button type="button">Close</button></div></div>'
  document.body.append(root)
  const panel = root.querySelector<HTMLElement>('[data-panel]')!
  const sheet = root.querySelector<HTMLElement>('.smv-sheet')!
  sheet.getBoundingClientRect = () => ({ top: 300 }) as DOMRect
  Object.defineProperty(sheet, 'offsetHeight', { value: 400 })
  const close = vi.fn()
  const handle = createSheet({ root, panel, close })
  const finger = (type: string, clientY: number, { on = root.querySelector('h2')!, id = 1, at = 1000, button = 0 }: {
    on?: Element; id?: number; at?: number; button?: number } = {}) => {
    const event = new MouseEvent(type, { bubbles: true, cancelable: true, composed: true, clientY, button })
    Object.defineProperties(event, { pointerId: { value: id }, timeStamp: { value: at } })
    on.dispatchEvent(event)
  }
  /** Whether the browser may scroll under the finger. */
  const scrolls = () => sheet.dispatchEvent(new Event('touchmove', { bubbles: true, cancelable: true }))
  return { root, sheet, close, handle, finger, scrolls }
}

afterEach(() => {
  document.body.innerHTML = ''
})

describe('a sheet at the foot of a phone', () => {
  it('follows the finger that takes its top edge, down and not up, and closes once it has come far enough', () => {
    const { sheet, close, finger, scrolls } = made()
    expect(scrolls()).toBe(true)
    finger('pointerdown', 310)
    expect(scrolls()).toBe(false)
    finger('pointermove', 380)
    expect([sheet.style.transform, sheet.hasAttribute('data-held')]).toEqual(['translateY(70px)', true])
    finger('pointermove', 250)
    expect(sheet.style.transform).toBe('translateY(0px)')
    // Another finger moves nothing.
    finger('pointermove', 700, { id: 2 })
    finger('pointerup', 700, { id: 2 })
    finger('pointermove', 431)
    expect(close).not.toHaveBeenCalled()
    finger('pointerup', 431, { at: 9000 })
    expect(close).toHaveBeenCalledTimes(1)
    expect([sheet.style.transform, sheet.hasAttribute('data-held')]).toEqual(['', false])
  })

  it('goes back when it is let go sooner, unless it was thrown', () => {
    const { sheet, close, finger } = made()
    const draw = (to: number, ms: number, end = 'pointerup') => {
      finger('pointerdown', 310)
      finger('pointermove', to)
      finger(end, to, { at: 1000 + ms })
    }
    draw(400, 900)
    draw(330, 1)
    draw(700, 50, 'pointercancel')
    expect(close).not.toHaveBeenCalled()
    expect(sheet.style.transform).toBe('')
    draw(400, 100)
    expect(close).toHaveBeenCalledTimes(1)
  })

  it('leaves alone what is pressed in it, what scrolls in it, and a view with room', () => {
    const { root, close, finger } = made()
    const drawn = (y: number, more: Parameters<typeof finger>[2] = {}) => {
      finger('pointerdown', y, more)
      finger('pointermove', y + 300)
      finger('pointerup', y + 300, { at: 9000 })
    }
    drawn(310, { on: root.querySelector('button')! })
    drawn(360)
    drawn(310, { button: 2 })
    drawn(310, { on: root.querySelector('[data-panel]')! })
    root.dataset.room = 'narrow'
    drawn(310)
    expect(close).not.toHaveBeenCalled()
  })

  it('lets go when it is taken away', () => {
    const { sheet, close, handle, finger } = made()
    finger('pointerdown', 310)
    finger('pointermove', 600)
    handle.destroy()
    expect(sheet.style.transform).toBe('')
    finger('pointerup', 600)
    finger('pointerdown', 310)
    finger('pointermove', 600)
    expect(sheet.style.transform).toBe('')
    expect(close).not.toHaveBeenCalled()
  })
})
