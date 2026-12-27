// SPDX-License-Identifier: Apache-2.0
import { afterEach, describe, expect, it, vi } from 'vitest'

import { settingsView } from '../test-support/settings'
import { lucideSvg } from './icons'
import { loadPlaces } from './load-places'
import { createLayers } from './popover'
import { createSettings } from './settings'

vi.mock('./load-places', { spy: true })

function setup() {
  const root = document.createElement('div')
  root.innerHTML = '<button type="button">Settings</button><div hidden></div>'
  document.body.append(root)
  const [toggle, panel] = [...root.children] as HTMLElement[]
  const transport = { settings: vi.fn(async () => settingsView()), changeSettings: vi.fn(async () => settingsView()) }
  const tell = vi.fn()
  const layers = createLayers()
  const settings = createSettings({ root, toggle, panel, transport, layers, icon: lucideSvg, tell })
  const page = () => panel.querySelector('[aria-selected="true"] span')?.textContent
  return { settings, panel, layers, transport, tell, page }
}

afterEach(() => {
  document.body.innerHTML = ''
  document.head.innerHTML = ''
  vi.mocked(loadPlaces).mockClear()
})

describe('the settings of a view', () => {
  it('are loaded, with their styles, when they are first opened, and once', async () => {
    const { settings, panel, layers, page } = setup()
    expect([settings.isOpen, vi.mocked(loadPlaces).mock.calls.length]).toEqual([false, 0])
    settings.close()
    await settings.toggle()
    expect([settings.isOpen, panel.hidden, page()]).toEqual([true, false, 'Most used'])
    expect(document.head.textContent).toContain('.smv-settings-box')
    await settings.toggle()
    expect(settings.isOpen).toBe(false)
    await settings.show('stream')
    expect(page()).toBe('Picture')
    settings.close()
    expect(settings.isOpen).toBe(false)
    expect(loadPlaces).toHaveBeenCalledOnce()
    await settings.toggle()
    settings.destroy()
    expect(layers.open).toBe(false)
  })

  it('open at a page the first time too', async () => {
    const { settings, page } = setup()
    await settings.show('server')
    expect(page()).toBe('Server')
  })

  it('stay closed when they were closed, pressed again or destroyed while they were loaded', async () => {
    const { settings, transport, panel } = setup()
    for (const back of [() => settings.close(), () => void settings.toggle(), () => settings.destroy()]) {
      const loading = settings.toggle()
      back()
      await loading
      expect([settings.isOpen, panel.hidden]).toEqual([false, true])
    }
    expect(transport.settings).not.toHaveBeenCalled()
    // Asked for again while the first is still on its way: they open once.
    const first = settings.toggle()
    void settings.toggle()
    await Promise.all([first, settings.toggle()])
    expect(transport.settings).toHaveBeenCalledOnce()
  })

  it('say when they could not be loaded, and are loaded again when asked again', async () => {
    const { settings, tell } = setup()
    vi.mocked(loadPlaces).mockRejectedValueOnce(new Error('gone')).mockRejectedValueOnce(new Error('gone'))
    await settings.toggle()
    expect([settings.isOpen, tell.mock.calls]).toEqual([false, [['The settings could not be loaded. Load the page again.']]])
    const loading = settings.toggle()
    settings.close()
    await loading
    expect(tell).toHaveBeenCalledOnce()
    await settings.toggle()
    expect(settings.isOpen).toBe(true)
  })
})
