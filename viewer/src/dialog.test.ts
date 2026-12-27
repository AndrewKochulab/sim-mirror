// SPDX-License-Identifier: Apache-2.0
/** A dialog over the view: how it is opened, drawn again and closed, and where focus goes meanwhile. */
import { afterEach, describe, expect, it, vi } from 'vitest'

import { createDialog, type DialogContent } from './dialog'
import { lucideSvg } from './icons'
import { createLayers } from './popover'
import { said } from './reasons'
import { waysMarkup } from './words-markup'

afterEach(() => document.body.replaceChildren())

function made() {
  const root = document.createElement('div')
  const from = document.createElement('button')
  root.append(from)
  document.body.append(root)
  const onClose = vi.fn()
  const layers = createLayers()
  const dialog = createDialog({ root, icon: lucideSvg, layers, onClose })
  const panel = root.querySelector<HTMLElement>('.smv-dialog')!
  return { root, from, onClose, layers, dialog, panel, focus: () => document.activeElement }
}

const ASKED: DialogContent = { title: 'Do it?', help: 'It is <quick>.', buttons: [{ label: 'Not now' }, { label: 'Do it', main: true, press: vi.fn() }] }

describe('a dialog', () => {
  it('is named, holds focus and the screen’s keys, and gives focus back to what opened it', () => {
    const { from, layers, dialog, panel, onClose, focus } = made()
    dialog.draw(ASKED)
    expect([dialog.isOpen, panel.innerHTML]).toEqual([false, ''])
    dialog.open(from, ASKED)
    expect([dialog.isOpen, layers.open, panel.hidden]).toEqual([true, true, false])
    expect(document.getElementById(panel.getAttribute('aria-labelledby')!)!.textContent).toBe('Do it?')
    expect(panel.querySelector('p')!.textContent).toBe('It is <quick>.')
    expect(focus()!.textContent).toBe('Do it')
    focus()!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true }))
    expect(focus()!.getAttribute('aria-label')).toBe('Close')
    focus()!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', shiftKey: true, bubbles: true, cancelable: true }))
    expect(focus()!.textContent).toBe('Do it')
    // In between, the browser walks by itself; another key is no walk.
    for (const [key, at] of [['Tab', 'Not now'], ['a', 'Do it']]) {
      const button = [...panel.querySelectorAll('button')].find((one) => one.textContent === at)!
      const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true })
      button.dispatchEvent(event)
      expect(event.defaultPrevented).toBe(false)
    }
    focus()!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }))
    expect([dialog.isOpen, focus(), onClose.mock.calls.length]).toEqual([false, from, 1])
  })

  it('closes with its cross, a press beside it, and a button that does nothing else', () => {
    const { from, dialog, panel } = made()
    const press = ASKED.buttons[1].press as ReturnType<typeof vi.fn>
    for (const close of [
      () => panel.querySelector<HTMLElement>('[data-smv-dialog-close]')!.click(), () => panel.click(),
      () => panel.querySelector<HTMLElement>('[data-smv-way="0"]')!.click(), () => dialog.close(),
    ]) {
      dialog.open(from, ASKED)
      panel.querySelector('h2')!.click()
      panel.querySelector<HTMLElement>('[data-smv-way="1"]')!.click()
      expect(dialog.isOpen).toBe(true)
      close()
      expect(dialog.isOpen).toBe(false)
    }
    expect(press).toHaveBeenCalledTimes(4)
    dialog.destroy()
    expect(panel.isConnected).toBe(false)
  })

  it('is drawn again only when it says something else, and keeps focus inside', () => {
    const { from, dialog, panel, focus } = made()
    dialog.open(from, ASKED)
    const heading = panel.querySelector('h2')
    dialog.draw({ ...ASKED })
    expect(panel.querySelector('h2')).toBe(heading)
    dialog.draw({ title: 'Doing it', buttons: [{ label: 'One moment', main: true, off: true }, { label: 'Close' }] })
    expect(focus()!.textContent).toBe('Close')
    dialog.draw({ title: 'Doing it', buttons: [{ label: 'One moment', off: true }] })
    expect(focus()!.getAttribute('aria-label')).toBe('Close')
  })
})

describe('a way on', () => {
  it('opens a page beside this one, and System Settings over it', () => {
    const markup = waysMarkup({ ...said.hidden(), ways: [
      { label: 'Get Xcode', href: 'https://apps.apple.com/app/xcode/id497799835' }, { label: 'Open System Settings', main: true, href: 'x-apple.systempreferences:a?b&c' },
    ] })
    const el = document.createElement('div')
    el.innerHTML = markup
    const [page, settings] = el.querySelectorAll('a')
    expect([page.target, page.rel, settings.target]).toEqual(['_blank', 'noopener', ''])
    expect(settings.getAttribute('href')).toBe('x-apple.systempreferences:a?b&c')
    expect(settings.dataset.look).toBe('main')
  })
})
