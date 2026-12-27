// SPDX-License-Identifier: Apache-2.0
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { FakeSocket } from '../test-support/fake-socket'
import { settingsView, section } from '../test-support/settings'
import { DEVICE, FULL, HELLO, behind, flush, loaded, heads, live, noted, said, socket } from '../test-support/viewer-harness'
import { DEFAULT_BUTTONS, buttonsOf, connectionLabel, deviceNoun, isReal } from './device-kind'
import { whatItIs } from './foot'
import { lucideSvg } from './icons'
import type { Capability, Device, DeviceChoice, TouchSetup } from './protocol.generated'

const EMULATOR: Device = {
  ...DEVICE, udid: 'avd-Pixel-9-fa39dd', name: 'Pixel 9', runtime: 'Android 16 (API 36)', kind: 'android',
  connection: null, created: false, booted_by_us: true, buttons: ['back', 'home', 'app_switch', 'lock', 'volume_up',
    'volume_down'],
}
const PHONE: Device = {
  ...EMULATOR, udid: 'adb-R58M12ABC-9b1e04', name: 'Pixel 8', runtime: 'Android 15 (API 35)', connection: 'usb',
  booted_by_us: false,
}
/** What adb alone gives: everything but a live stream. */
const ADB_ONLY: Capability[] = FULL.filter((capability) => capability !== 'stream_h264')
const BAR = ['back', 'home', 'app_switch', 'lock', 'volume_down', 'volume_up']

beforeEach(() => {
  FakeSocket.reset()
  vi.stubGlobal('WebSocket', FakeSocket)
  vi.stubGlobal('createImageBitmap', vi.fn(async () => ({ width: 1080, height: 2424, close: vi.fn() })))
  HTMLCanvasElement.prototype.getContext = vi.fn(() => ({ drawImage: vi.fn() })) as never
})

afterEach(() => {
  document.body.innerHTML = ''
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('what a device is', () => {
  it('is a simulator, an emulator or a real device, with how it is connected', () => {
    expect([DEVICE, EMULATOR, PHONE, { ...PHONE, kind: 'physical' as const }].map(deviceNoun))
      .toEqual(['simulator', 'emulator', 'device', 'device'])
    expect([null, DEVICE, EMULATOR, PHONE].map(isReal)).toEqual([false, false, false, true])
    expect(deviceNoun(null)).toBe('simulator')
    expect([DEVICE, EMULATOR, PHONE, { ...PHONE, connection: 'network' as const }].map(whatItIs))
      .toEqual(['simulator', 'emulator', 'phone on USB', 'phone on Wi-Fi'])
    expect([connectionLabel('usb'), connectionLabel('network'), connectionLabel(null)])
      .toEqual(['USB', 'Wi-Fi', 'Not connected'])
    // An older server sends no buttons: Home and Lock, as the bar always had.
    expect(buttonsOf({ ...DEVICE, buttons: undefined } as unknown as Device)).toBe(DEFAULT_BUTTONS)
    expect(buttonsOf(null)).toBe(DEFAULT_BUTTONS)
  })

  it('draws the Android buttons with icons of their own', () => {
    for (const name of ['back', 'app_switch', 'volume_up', 'volume_down'] as const) {
      expect(lucideSvg(name)).toContain(`data-icon="${name}"`)
    }
  })
})

describe('an Android device in the bar', () => {
  const visible = (find: <T extends Element>(selector: string) => T) =>
    BAR.filter((name) => !find<HTMLButtonElement>(`[data-smv="${name}"]`).hidden)

  it('offers the buttons the device has, and presses each', async () => {
    const { $ } = await live({ placement: 'page' })
    expect(visible($)).toEqual(['home', 'lock'])
    socket().message({ type: 'status', ...EMULATOR })
    expect(visible($)).toEqual(BAR)
    socket().sent = []
    for (const name of BAR) $<HTMLButtonElement>(`[data-smv="${name}"]`).click()
    expect(socket().sent).toEqual(BAR.map((name) => ({ type: 'button', name })))
    expect($<HTMLButtonElement>('[data-smv="back"]').title).toBe('Back')
    socket().message({ type: 'status', ...EMULATOR, buttons: [] })
    expect(visible($)).toEqual([])
    socket().message({ type: 'status', ...DEVICE })
    expect(visible($)).toEqual(['home', 'lock'])
  })

  it('offers none while its connector presses nothing', async () => {
    const { $ } = await live({}, { ...HELLO, capabilities: FULL.filter((capability) => capability !== 'input_button') })
    socket().message({ type: 'status', ...EMULATOR })
    expect(visible($)).toEqual([])
  })

  it('is named an Android emulator or phone, started or shown, and let go as it is', async () => {
    const { $, view, transport } = await live()
    socket().message({ type: 'status', ...EMULATOR, state: 'stopped' })
    expect($<HTMLElement>('[data-smv-what]').textContent).toBe(`${EMULATOR.runtime}, emulator`)
    expect(said(view)).toBe('It is not running | Starting takes about 10 seconds. | Start it')
    expect(behind(view, 'stop')!.textContent).toBe('Let it goIt keeps running for next time')
    socket().message({ type: 'status', ...EMULATOR })
    behind(view, 'stop')!.click()
    expect(said(view)).toBe('Let go | It keeps running for next time. | Show it')
    expect(transport.stop).toHaveBeenLastCalledWith(false)
    document.body.innerHTML = ''
    const phone = await live()
    socket().message({ type: 'status', ...PHONE, state: 'stopped' })
    expect(phone.$<HTMLElement>('[data-smv-what]').textContent).toBe(`${PHONE.runtime}, phone on USB`)
    expect(said(phone.view)).toBe('It is not running | Unlock it, and leave the cable in. | Show it')
    expect(behind(phone.view, 'stop')!.textContent).toBe('Let it goIt is put back as it was')
  })

  it('says the emulator, not the simulator, when its screen closes', async () => {
    const { view } = await live()
    socket().message({ type: 'status', ...EMULATOR })
    socket().end(1014, 'it went away')
    expect(said(view)).toContain("The emulator's screen closed: it went away. | Connecting again")
  })
})

describe('an Android device without scrcpy', () => {
  const OFFER: TouchSetup = { state: 'offer', message: 'scrcpy shows it live', team: null, team_from: null, last_error: null }

  it('says that it is slow, and offers to set it up from the note, or from the foot once that is put away', async () => {
    const touch = vi.fn(async () => OFFER)
    const { $, view } = await live({ transport: { touch, setUpTouch: vi.fn() } }, { ...HELLO, capabilities: ADB_ONLY })
    const mode = $<HTMLButtonElement>('[data-smv="mode"]')
    socket().message({ type: 'status', ...EMULATOR })
    await flush()
    expect(noted(view)).toBe('It shows a few pictures a second | With scrcpy it is live, and quick to touch. | Set it up')
    expect(mode.hidden).toBe(true)
    $<HTMLButtonElement>('[data-smv-note-close]').click()
    expect([noted(view), mode.hidden, mode.textContent]).toEqual(['', false, 'Set up touch'])
    mode.click()
    await loaded()
    expect($<HTMLElement>('.smv-dialog h2').textContent).toBe('See it live')
    view.destroy()
    const live264 = await live({ transport: { touch, setUpTouch: vi.fn() } })
    socket().message({ type: 'status', ...EMULATOR })
    expect(live264.$<HTMLButtonElement>('[data-smv="mode"]').hidden).toBe(true)
  })

  it("opens the Android settings from the setup's note, and from the badge where no setup is offered", async () => {
    const touch = vi.fn(async (): Promise<TouchSetup> => ({ ...OFFER, state: 'off', message: 'scrcpy is off' }))
    const settings = vi.fn(async () => settingsView({
      sections: [section('', 'General'), section('android', 'Android')],
    }))
    const { $, view } = await live(
      { transport: { touch, setUpTouch: vi.fn(), settings, changeSettings: vi.fn() } }, { ...HELLO, capabilities: ADB_ONLY },
    )
    socket().message({ type: 'status', ...EMULATOR })
    await flush()
    expect(noted(view)).toContain('Its live picture is off')
    $<HTMLButtonElement>('[data-smv="settings-at"]').click()
    await loaded()
    expect($<HTMLElement>('[data-smv-settings] [aria-selected="true"]').textContent).toBe('Android')
    document.body.innerHTML = ''
    const bare = await live({ transport: { settings, changeSettings: vi.fn() } }, { ...HELLO, capabilities: ADB_ONLY })
    socket().message({ type: 'status', ...EMULATOR })
    bare.$<HTMLButtonElement>('[data-smv="mode"]').click()
    await loaded()
    expect(bare.$<HTMLElement>('[data-smv-settings] [aria-selected="true"]').textContent).toBe('Android')
  })
})

describe('the picker with Android devices', () => {
  const choice = (device: Device, extra: Partial<DeviceChoice> = {}): DeviceChoice => ({
    udid: device.udid, name: device.name, runtime: device.runtime, state: 'Booted', created: false, kind: device.kind,
    connection: device.connection, detail: null, usable: true, agents: [], ...extra,
  })
  const choices = [
    choice(DEVICE), choice(EMULATOR), choice(PHONE, { state: 'Connected' }),
    choice({ ...PHONE, udid: 'adb-R58OFF-000000', name: 'Locked phone' }, { detail: 'Allow USB debugging', usable: false }),
  ]

  it('groups them after the simulators, says how each is reached, and will not pick one still to be allowed', async () => {
    const { $, transport } = await live({ transport: { devices: vi.fn(async () => choices) } })
    $<HTMLButtonElement>('[data-smv="devices"]').click()
    await flush()
    const picker = $<HTMLElement>('[data-smv-picker]')
    expect(heads(picker)).toEqual(['Devices on this Mac', 'Simulators', 'Android'])
    const rows = [...picker.querySelectorAll<HTMLButtonElement>('[data-smv-udid]')]
    expect(rows.map((row) => row.querySelector('span')!.textContent)).toEqual([
      'iOS 26.5', 'Android 16 (API 36), emulator', 'Android 15 (API 35), USB',
      'Android 15 (API 35), USB, Allow USB debugging',
    ])
    rows[3].click()
    await flush()
    expect(transport.choose).not.toHaveBeenCalled()
  })

  it('never offers to shut down an Android phone, only an emulator', async () => {
    const { $, view } = await live()
    socket().message({ type: 'status', ...PHONE })
    expect(behind(view, 'shutdown')).toBeNull()
    $<HTMLButtonElement>('[data-smv="more"]').click()
    socket().message({ type: 'status', ...EMULATOR })
    expect(behind(view, 'shutdown')!.textContent).toBe('Shut it down')
  })
})

describe('the Display menu on an Android device', () => {
  it('offers reduce motion, as on any device but a simulator', async () => {
    const { $ } = await live({ transport: { changeDevice: vi.fn(async () => 'done') } })
    socket().message({ type: 'status', ...EMULATOR })
    $<HTMLButtonElement>('[data-smv="display"]').click()
    expect($<HTMLElement>('[data-smv-display]').querySelector('[data-smv-display="motion"]')).not.toBeNull()
  })
})
