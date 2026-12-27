// SPDX-License-Identifier: Apache-2.0
import { afterEach, describe, expect, it, vi } from 'vitest'

import { lucideSvg } from '../icons'
import { createSide, type Place } from './side'

function made(room = 'wide') {
  document.body.innerHTML = `<div class="smv" data-room="${room}"><div data-row></div></div>`
  const root = document.querySelector<HTMLElement>('.smv')!
  const row = root.querySelector<HTMLElement>('[data-row]')!
  const drawn = { refresh: vi.fn(), destroy: vi.fn() }
  const place = (id: string, label: string, more: object = drawn): Place => ({
    id, label, icon: 'video', draw(into) {
      into.textContent = `All of ${label}`
      return { destroy: vi.fn(), ...more }
    },
  })
  const onChange = vi.fn()
  const side = createSide({ root, row, icon: lucideSvg, places: [place('saved', 'Saved'), place('apps', 'Apps', {})], onChange })
  const el = () => row.querySelector<HTMLElement>('.smv-side')
  const key = (name: string) => document.activeElement!.dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true }))
  return { side, el, key, drawn, onChange, page: () => el()?.querySelector('[role="tabpanel"]')?.textContent, tab: (id: string) => el()!.querySelector<HTMLElement>(`[data-smv-place="${id}"]`)! }
}

afterEach(() => {
  document.body.innerHTML = ''
})

describe('beside the device', () => {
  it('stands one place, drawn when it opens and taken away when it closes', () => {
    const { side, el, page, tab, drawn, onChange } = made()
    expect([side.isOpen, el()]).toEqual([false, null])
    side.refresh()
    side.close()
    side.open()
    side.open('saved')
    expect([side.isOpen, page(), onChange.mock.calls]).toEqual([true, 'All of Saved', [[true]]])
    expect(tab('saved').getAttribute('aria-selected')).toBe('true')
    side.refresh()
    expect(drawn.refresh).toHaveBeenCalledOnce()
    el()!.querySelector<HTMLElement>('[data-smv-side-close]')!.click()
    expect([side.isOpen, el(), onChange.mock.lastCall, drawn.destroy.mock.calls.length]).toEqual([false, null, [false], 1])
    side.open('nothing of that name')
    expect(page()).toBe('All of Saved')
    side.destroy()
    expect(el()).toBeNull()
  })

  it('goes to another with a press or an arrow, and closes with Escape', () => {
    const { side, el, page, tab, key, onChange } = made()
    side.open()
    el()!.click()
    tab('apps').click()
    expect([page(), document.activeElement]).toEqual(['All of Apps', tab('apps')])
    side.refresh()
    for (const [name, to] of [['ArrowRight', 'Saved'], ['ArrowLeft', 'Apps'], ['Home', 'Saved'], ['End', 'Apps'], ['x', 'Apps']]) {
      key(name)
      expect(page(), name).toBe(`All of ${to}`)
    }
    el()!.querySelector<HTMLElement>('[data-smv-side-close]')!.focus()
    key('ArrowRight')
    expect(page()).toBe('All of Apps')
    expect(onChange).toHaveBeenCalledTimes(1)
    key('Escape')
    expect(side.isOpen).toBe(false)
  })
})
