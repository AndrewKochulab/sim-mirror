// SPDX-License-Identifier: Apache-2.0
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { FakeSocket } from '../test-support/fake-socket'
import { settingsView, section } from '../test-support/settings'
import {
  DEVICE, HELLO, VIEW_ONLY, behind, flush, loaded, heads, live, noted, said, setup, socket, NOTE,
} from '../test-support/viewer-harness'
import { TEXT_SIZES, createDisplayMenu } from './display-menu'
import { createNote } from './note'
import { createLayers } from './popover'
import type { Capability, Device } from './protocol.generated'
import { lucideSvg } from './icons'

const PHONE: Device = {
  ...DEVICE, udid: '00008120-0011223344556677', name: 'Test iPhone', runtime: 'iOS 26.3 · iPhone 14 Pro',
  kind: 'physical', connection: 'usb', created: false, booted_by_us: false,
}

beforeEach(() => {
  FakeSocket.reset()
  vi.stubGlobal('WebSocket', FakeSocket)
  vi.stubGlobal('createImageBitmap', vi.fn(async () => ({ width: 1206, height: 2622, close: vi.fn() })))
  HTMLCanvasElement.prototype.getContext = vi.fn(() => ({ drawImage: vi.fn() })) as never
})

afterEach(() => {
  document.body.innerHTML = ''
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe('the picker', () => {
  const choices = [
    { udid: 'U1', name: 'iPhone 17 Pro', runtime: 'iOS 26.5', state: 'Booted', created: true, kind: 'simulator',
      connection: null, detail: null, usable: true },
    { udid: PHONE.udid, name: 'Test iPhone', runtime: 'iOS 26.3 · iPhone 14 Pro', state: 'Connected', created: false,
      kind: 'physical', connection: 'usb', detail: null, usable: true },
    { udid: 'P2', name: 'Second iPhone', runtime: 'iOS 27.0', state: 'Connected', created: false, kind: 'physical',
      connection: 'network', detail: 'Locked', usable: true },
    { udid: 'P3', name: 'Old iPad', runtime: 'iPadOS 18', state: 'Disconnected', created: false, kind: 'physical',
      connection: null, detail: 'Not connected', usable: false },
  ]

  it('groups simulators and real devices, says how each is connected, and will not pick one it cannot use', async () => {
    const { $, transport } = await live({ transport: { devices: vi.fn(async () => choices) } })
    $<HTMLButtonElement>('[data-smv="devices"]').click()
    await flush()
    const picker = $<HTMLElement>('[data-smv-picker]')
    expect(heads(picker)).toEqual(['Devices on this Mac', 'Simulators', 'iPhone and iPad'])
    const rows = [...picker.querySelectorAll<HTMLButtonElement>('[data-smv-udid]')]
    expect(rows.map((row) => row.querySelector('span')!.textContent)).toEqual([
      'iOS 26.5', 'iOS 26.3 · iPhone 14 Pro, USB', 'iOS 27.0, Wi-Fi, Locked', 'iPadOS 18, Not connected',
    ])
    expect(rows[3].getAttribute('aria-disabled')).toBe('true')
    rows[3].click()
    await flush()
    expect(transport.choose).not.toHaveBeenCalled()
    expect(picker.hidden).toBe(false)
  })

  it('lists only the kinds there are, and a real device is let go -- never shut down', async () => {
    const phones = choices.filter((choice) => choice.kind === 'physical')
    const { $, view, transport } = await live({ transport: { devices: vi.fn(async () => phones) } })
    socket().message({ type: 'status', ...PHONE })
    $<HTMLButtonElement>('[data-smv="devices"]').click()
    await flush()
    expect(heads($<HTMLElement>('[data-smv-picker]'))).toEqual(['Devices on this Mac', 'iPhone and iPad'])
    expect(behind(view, 'shutdown')).toBeNull()
    behind(view, 'stop')!.click()
    expect(transport.stop).toHaveBeenCalledWith(false)
  })

  it('says a real device is let go as it was', async () => {
    const { view } = await live()
    socket().message({ type: 'status', ...PHONE })
    behind(view, 'stop')!.click()
    expect(said(view)).toBe('Let go | It is as it was before. | Show it')
  })
})

describe('a real device in the bar', () => {
  it('is named a real device, with how it is connected, and a stopped one is a device', async () => {
    const { $, view } = await live()
    const what = $<HTMLElement>('[data-smv-what]')
    expect(what.textContent).toBe(`${DEVICE.runtime}, simulator`)
    socket().message({ type: 'status', ...PHONE })
    expect(what.textContent).toBe(`${PHONE.runtime}, on USB`)
    socket().message({ type: 'status', ...PHONE, connection: 'network' })
    expect(what.textContent).toBe(`${PHONE.runtime}, on Wi-Fi`)
    socket().message({ type: 'status', ...PHONE, connection: null })
    expect(what.textContent).toBe(`${PHONE.runtime}, not connected`)
    socket().message({ type: 'status', ...PHONE, state: 'failed', reason: null })
    expect(said(view)).toBe('It could not start | The device ended while it started. | Try again')
    socket().message({ type: 'status', ...PHONE, state: 'stalled', reason: null })
    expect(said(view)).toBe('It stopped answering. | Connecting again')
    socket().message({ type: 'status', ...PHONE, state: 'stopped' })
    expect(said(view)).toBe('It is not running | Unlock it, and leave the cable in. | Show it')
    socket().message({ type: 'status', ...DEVICE, state: 'stopped' })
    expect(said(view)).toBe('It is not running | Starting takes about 10 seconds. | Start it')
  })

  it('opens the settings where what would let it be touched is set, from the note over it', async () => {
    const settings = vi.fn(async () => settingsView({
      sections: [
        section('', 'General'),
        section('connectors', 'Connectors'),
        section('real_devices', 'Real devices'),
      ],
    }))
    const { $, view } = await live({ transport: { settings, changeSettings: vi.fn() } }, {
      ...HELLO, connector: 'iphone', capabilities: VIEW_ONLY,
      fallback_reason: 'Touching and reading it needs WebDriverAgent: `sim-mirror wda setup`.',
    })
    socket().message({ type: 'status', ...PHONE })
    expect(noted(view)).toContain('Touching and reading it needs WebDriverAgent')
    // The foot does not offer what the note does.
    expect($<HTMLButtonElement>('[data-smv="mode"]').hidden).toBe(true)
    const toSettings = () => $<HTMLButtonElement>('[data-smv="settings-at"]').click()
    toSettings()
    await loaded()
    const selected = () => $<HTMLElement>('[data-smv-settings] [aria-selected="true"]').textContent
    expect(selected()).toBe('Real devices')
    socket().message({ type: 'status', ...DEVICE })
    toSettings()
    await loaded()
    expect(selected()).toBe('Connectors')
    toSettings()
    await loaded()
    expect(settings).toHaveBeenCalledTimes(1)
  })

  it('goes nowhere it cannot while the settings are still loading, or to a section there is none of', async () => {
    let answer: (view: ReturnType<typeof settingsView>) => void = () => undefined
    const settings = vi.fn(() => new Promise<ReturnType<typeof settingsView>>((resolve) => { answer = resolve }))
    const { $ } = await live({ transport: { settings, changeSettings: vi.fn() } }, { ...HELLO, capabilities: VIEW_ONLY })
    socket().message({ type: 'status', ...PHONE })
    const mode = $<HTMLButtonElement>('[data-smv="mode"]')
    mode.click()
    await loaded()
    mode.click()
    answer(settingsView())
    await loaded()
    mode.click()
    await loaded()
    expect($<HTMLElement>('[data-smv-settings] [aria-selected="true"]').textContent).toBe('Most used')
  })
})

describe('the Display menu', () => {
  const display = (said = 'done') => ({ changeDevice: vi.fn(async () => said) })
  const DISPLAY: Capability[] = [...VIEW_ONLY, 'status_bar', 'accessibility', 'input_touch']

  async function opened(calls = display(), device: Device = PHONE) {
    const rig = await live({ transport: calls }, { ...HELLO, capabilities: DISPLAY })
    socket().message({ type: 'status', ...device })
    const toggle = rig.$<HTMLButtonElement>('[data-smv="display"]')
    toggle.click()
    const panel = rig.$<HTMLElement>('[data-smv-display]')
    const row = (id: string) => panel.querySelector<HTMLButtonElement>(`[data-smv-display="${id}"]`)
    return { ...rig, calls, toggle, panel, row }
  }

  it('offers only the changes the device can make, and none without a transport that asks', async () => {
    const plain = await live({}, { ...HELLO, capabilities: DISPLAY })
    expect(plain.$<HTMLButtonElement>('[data-smv="display"]').hidden).toBe(true)
    document.body.innerHTML = ''
    const bare = await live({ transport: display() }, { ...HELLO, capabilities: VIEW_ONLY })
    expect(bare.$<HTMLButtonElement>('[data-smv="display"]').hidden).toBe(true)
    document.body.innerHTML = ''
    const simulator = await opened(display(), DEVICE)
    expect(simulator.toggle.hidden).toBe(false)
    expect(simulator.row('motion')).toBeNull()
    expect([...simulator.panel.querySelectorAll('[data-smv-display]')].map((row) => row.textContent))
      .toEqual(['Demo status bar', 'Larger textNow large', 'Smaller text', 'More contrast'])
    simulator.toggle.click()
    expect(simulator.panel.hidden).toBe(true)
  })

  it('changes the device as sim_device would, follows what it did, and says so', async () => {
    const { calls, row, panel, $ } = await opened(display('text size extra-large'))
    row('status')!.click()
    await flush()
    expect(calls.changeDevice).toHaveBeenLastCalledWith({ action: 'status_bar', preset: 'demo' })
    expect(row('status')!.getAttribute('aria-checked')).toBe('true')
    row('status')!.click()
    await flush()
    expect(calls.changeDevice).toHaveBeenLastCalledWith({ action: 'status_bar', preset: 'clear' })
    for (let step = 0; step < TEXT_SIZES.length; step++) {
      row('larger')!.click()
      await flush()
    }
    // The largest there is: the row stays, for whoever walks there, and says why it does nothing.
    expect(row('larger')!.getAttribute('aria-disabled')).toBe('true')
    expect(panel.textContent).toContain('Now extra extra extra large')
    expect(calls.changeDevice).toHaveBeenCalledTimes(2 + TEXT_SIZES.length - 1 - TEXT_SIZES.indexOf('large'))
    for (let step = 0; step < TEXT_SIZES.length; step++) {
      row('smaller')!.click()
      await flush()
    }
    expect(row('smaller')!.getAttribute('aria-disabled')).toBe('true')
    expect(calls.changeDevice).toHaveBeenLastCalledWith({ action: 'text_size', size: 'extra-small' })
    row('contrast')!.click()
    await flush()
    expect(calls.changeDevice).toHaveBeenLastCalledWith({ action: 'contrast', on: true })
    row('motion')!.click()
    await flush()
    expect(calls.changeDevice).toHaveBeenLastCalledWith({ action: 'reduce_motion', on: true })
    expect($<HTMLElement>('[data-smv-note]').textContent).toContain('text size extra-large')
  })

  it('says why a change was refused, and changes nothing it did not make', async () => {
    const calls = display()
    calls.changeDevice.mockRejectedValueOnce(new Error('the device is locked')).mockRejectedValueOnce(new Error(''))
    const { row, $ } = await opened(calls)
    row('contrast')!.click()
    await flush()
    expect($<HTMLElement>('[data-smv-note]').textContent).toContain('the device is locked')
    expect(row('contrast')!.getAttribute('aria-checked')).toBe('false')
    row('contrast')!.click()
    await flush()
    expect($<HTMLElement>('[data-smv-note]').textContent).toContain('The device did not change.')
  })

  it('finishes a change after the menu closed, and is closed when the device can make none', async () => {
    let finish: (said: string) => void = () => undefined
    const calls = { changeDevice: vi.fn(() => new Promise<string>((resolve) => { finish = resolve })) }
    const { row, toggle, panel } = await opened(calls)
    row('status')!.click()
    toggle.click()
    finish('demo status bar')
    await flush()
    expect(panel.hidden).toBe(true)
    toggle.click()
    socket().message({ ...HELLO, capabilities: VIEW_ONLY })
    expect(toggle.hidden).toBe(true)
    expect(panel.hidden).toBe(true)
    panel.dispatchEvent(new MouseEvent('click', { bubbles: true }))
  })
})

describe('the Display menu, on its own', () => {
  function menu() {
    const root = document.createElement('div')
    const toggle = document.createElement('button')
    const panel = document.createElement('div')
    const noteEl = document.createElement('div')
    root.append(toggle, panel, noteEl)
    document.body.append(root)
    const changeDevice = vi.fn(async () => 'done')
    const made = createDisplayMenu({
      root, toggle, panel, layers: createLayers(), note: createNote(noteEl, NOTE), icon: lucideSvg,
      changeDevice,
    })
    toggle.addEventListener('click', () => made.open())
    return { made, toggle, panel, changeDevice }
  }

  it('repaints when what the device can do changes while it is open, and ignores what is not a row', async () => {
    const { made, toggle, panel, changeDevice } = menu()
    made.offer(['status_bar'], false)
    toggle.click()
    expect(panel.querySelectorAll('[data-smv-display]')).toHaveLength(1)
    const stale = panel.querySelector<HTMLButtonElement>('[data-smv-display="status"]')!
    made.offer(['accessibility'], true)
    expect([...panel.querySelectorAll('[data-smv-display]')].map((row) => row.getAttribute('data-smv-display')))
      .toEqual(['larger', 'smaller', 'contrast', 'motion'])
    panel.append(stale)
    stale.click()
    panel.querySelector<HTMLElement>('.smv-menu-head')!.click()
    await flush()
    expect(changeDevice).not.toHaveBeenCalled()
    made.destroy()
  })
})

describe('the note', () => {
  it('shows text as text, closes, and hides when asked', () => {
    const el = document.createElement('div')
    const note = createNote(el, NOTE)
    note.sayText('<b>not bold</b>')
    expect(el.hidden).toBe(false)
    expect(el.querySelector('b')).toBeNull()
    expect(el.getAttribute('role')).toBe('status')
    el.querySelector('p')!.click()
    expect(el.hidden).toBe(false)
    el.querySelector<HTMLButtonElement>('[data-smv-note-close]')!.click()
    expect(el.hidden).toBe(true)
    note.sayText('again')
    note.hide()
    expect(el.hidden).toBe(true)
    note.destroy()
  })
})

describe('an old server', () => {
  it('is read as a simulator with a usable picker row', async () => {
    const { $ } = setup({ transport: { devices: vi.fn(async () => [
      { udid: 'U9', name: 'Old', runtime: 'iOS 18', state: 'Booted', created: false },
    ]) } })
    $<HTMLButtonElement>('[data-smv="devices"]').click()
    await flush()
    const row = $<HTMLButtonElement>('[data-smv-udid="U9"]')
    expect(row.getAttribute('aria-disabled')).toBeNull()
    expect(row.querySelector('span')!.textContent).toBe('iOS 18')
  })
})
