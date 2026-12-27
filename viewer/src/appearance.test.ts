// SPDX-License-Identifier: Apache-2.0
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { FakeSocket } from '../test-support/fake-socket'
import { entry, settingsView, section } from '../test-support/settings'
import { flush, loaded, setup, started } from '../test-support/viewer-harness'
import { APPEARANCE_PATH, createAppearance } from './appearance'

/** The system's own choice, which can change while a page is open. */
function system(light: boolean) {
  const heard = new Set<() => void>()
  const query = {
    matches: light,
    addEventListener: (_: string, listener: () => void) => void heard.add(listener),
    removeEventListener: (_: string, listener: () => void) => void heard.delete(listener),
  }
  vi.stubGlobal('matchMedia', vi.fn(() => query))
  return {
    heard,
    turn(next: boolean) {
      query.matches = next
      heard.forEach((listener) => listener())
    },
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('createAppearance', () => {
  it('is as the system is until something is chosen, and changes with it', () => {
    const mac = system(true)
    const el = document.createElement('div')
    const look = createAppearance(el)
    expect(el.dataset.look).toBe('light')
    mac.turn(false)
    expect(el.dataset.look).toBe('dark')
    look.choose('light')
    expect(el.dataset.look).toBe('light')
    look.choose('auto')
    expect(el.dataset.look).toBe('dark')
    look.destroy()
    expect(mac.heard.size).toBe(0)
  })

  it('keeps its look when an older server says nothing, and is dark where nobody can ask the system', () => {
    const el = document.createElement('div')
    const look = createAppearance(el)
    expect(el.dataset.look).toBe('dark')
    look.choose('light')
    look.choose(undefined)
    look.choose('sepia')
    expect(el.dataset.look).toBe('light')
    look.destroy()
  })
})

describe('a viewer’s look', () => {
  beforeEach(() => {
    vi.stubGlobal('WebSocket', FakeSocket)
  })
  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('is what its server says when it starts', async () => {
    const { view } = setup({ transport: { start: vi.fn(async () => ({ ...started(), viewer: { appearance: 'light' } })) } })
    expect(view.el.dataset.look).toBe('dark')
    view.setActive(true)
    await flush()
    expect(view.el.dataset.look).toBe('light')
    view.destroy()
  })

  it('stays when an older server does not say', async () => {
    const { viewer: _viewer, ...older } = started()
    const { view } = setup({ transport: { start: vi.fn(async () => older) } })
    view.setActive(true)
    await flush()
    expect(view.el.dataset.look).toBe('dark')
    view.destroy()
  })

  it('changes with the settings panel, read or saved, without a new connection', async () => {
    const shown = (value: string) => settingsView({
      sections: [section('viewer', 'Viewer')],
      settings: [entry(APPEARANCE_PATH, { rule: { kind: 'choice', options: ['auto', 'dark', 'light'] }, value, default: 'auto' })],
    })
    const changeSettings = vi.fn(async () => shown('dark'))
    const { view, $ } = setup({ transport: { settings: vi.fn(async () => shown('light')), changeSettings } })
    $<HTMLButtonElement>('[data-smv="settings"]').click()
    await loaded()
    expect(view.el.dataset.look).toBe('light')
    $<HTMLButtonElement>('[data-smv-settings] [data-smv-setting] .smv-choice').click()
    ;[...view.el.querySelectorAll<HTMLElement>('[data-smv-settings] [data-pick]')].find((row) => row.textContent === 'dark')!.click()
    $<HTMLButtonElement>('[data-smv-settings] footer .smv-btn[data-look="main"]').click()
    await flush()
    expect(changeSettings).toHaveBeenCalledOnce()
    expect(view.el.dataset.look).toBe('dark')
    view.destroy()
  })
})
