// SPDX-License-Identifier: Apache-2.0
/** What the viewer says while it runs, and what each button of it does: over the device, on its screen, on the stage. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { FakeSocket } from '../test-support/fake-socket'
import { settingsView, section } from '../test-support/settings'
import {
  CLOCK, DEVICE, HELLO, behind, flush, hear, live, loaded, noted, said, setup, socket, started, type Calls,
} from '../test-support/viewer-harness'
import { TransportError } from './http-transport'
import { CLOSE_FORBIDDEN, CLOSE_STOPPED, type Device } from './protocol.generated'

const PHONE: Device = { ...DEVICE, udid: 'B1', name: 'Robin’s iPhone', kind: 'physical', connection: 'usb' }
const refusal = (code: string | null, about: object | null = null, status = 409) =>
  new TransportError('as it says', status, { detail: 'as it says', code, about })

beforeEach(() => {
  FakeSocket.reset()
  vi.stubGlobal('WebSocket', FakeSocket)
  vi.stubGlobal('createImageBitmap', vi.fn(async () => ({ width: 1206, height: 2622, close: vi.fn() })))
  HTMLCanvasElement.prototype.getContext = vi.fn(() => ({ drawImage: vi.fn() })) as never
})

afterEach(() => {
  document.body.innerHTML = ''
  localStorage.clear()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

/** A view whose start is refused. */
async function refused(error: Error, transport: Calls = {}) {
  const start = vi.fn().mockRejectedValue(error)
  const rig = setup({ transport: { start, ...transport } })
  rig.view.setActive(true)
  await flush()
  return { ...rig, start }
}

describe('a start that is refused', () => {
  it('says why on the device’s own screen, with the foot saying the same in a word', async () => {
    const { view, $ } = await refused(refusal('locked'))
    expect(said(view)).toBe('The phone is locked | Unlock it. SimMirror never types a passcode. | Look again')
    expect($('[data-smv-state]').textContent).toBe('Locked')
    // It waits for a person, which is no failure, and the phone is there and on.
    expect($<HTMLElement>('[data-smv-state]').dataset.state).toBe('ready')
    expect($('[data-smv-say] strong').getAttribute('title')).toBe('as it says')
    expect($('[data-smv-stage]').hasAttribute('data-blank')).toBe(false)
    // There is no screen yet, and the device stands there as one of its kind.
    expect($<HTMLElement>('[data-smv-device]').dataset.shape).toBe('phone')
  })

  it.each([
    ['locked', 'on'], ['untrusted', 'on'], ['developer_mode_off', 'on'], ['allow_debugging', 'on'], ['incomplete_system', 'on'],
    ['in_use', 'on'], ['switched_off', 'on'], ['no_desktop', 'on'], ['too_many', 'off'], ['unplugged', 'off'],
  ])('%s: marks the device as %s, in the foot and beside its name', async (code, mark) => {
    const { $ } = await refused(refusal(code))
    expect($<HTMLElement>('[data-smv-state]').dataset.state).toBe(mark === 'on' ? 'ready' : 'stopped')
    expect($<HTMLElement>('[data-smv-dot]').dataset.dot).toBe(mark)
  })

  it('says it on the empty stage where there is no device to draw', async () => {
    const { view, $ } = await refused(refusal('unchosen'))
    expect(said(view)).toBe('No device is open | Choose one, and it stands here. | Choose a device')
    expect($('[data-smv-stage]').hasAttribute('data-blank')).toBe(true)
    $<HTMLButtonElement>('.smv-blank [data-smv="which"]').click()
    expect($<HTMLElement>('[data-smv-picker]').hidden).toBe(false)
  })

  it('says that there is no device at all where the list is empty, and its own words where it is not', async () => {
    const none = await refused(new Error('No simulator.'), { devices: vi.fn(async () => []) })
    expect(said(none.view)).toBe('No device on this Mac yet | Make a simulator, or put an iPhone on a cable. | Look again')
    none.view.destroy()
    const some = await refused(new Error('No simulator.'))
    expect(said(some.view)).toBe('It could not start | No simulator. | Try again')
    expect(some.$<HTMLElement>('[data-smv-state]').dataset.state).toBe('failed')
    some.view.destroy()
    const silent = await refused(new Error(''), { devices: vi.fn().mockRejectedValue(new Error('gone')) })
    expect(said(silent.view)).toBe('It could not start | The simulator could not start. | Try again')
  })

  it('says nothing about a start that another one took the place of', async () => {
    let list: (devices: unknown[]) => void = () => undefined
    const start = vi.fn().mockRejectedValueOnce(new Error('No simulator.')).mockResolvedValue(started())
    const { view, $ } = setup({ transport: { start, devices: vi.fn(() => new Promise((done) => { list = done })) } })
    view.setActive(true)
    await flush()
    $<HTMLButtonElement>('[data-smv="start"]').click()
    list([])
    await flush()
    expect(said(view)).toContain('Starting')
  })
})

describe('a way on', () => {
  const settings = () => settingsView({ sections: [section('', 'General'), section('device', 'Simulators')] })

  it('changes the one setting in the way, and starts again', async () => {
    const changeSettings = vi.fn(async () => settings())
    const { view, $, start } = await refused(refusal('too_many', { count: 2 }), { settings: vi.fn(async () => settings()), changeSettings })
    expect(said(view)).toContain('Two devices run already')
    start.mockResolvedValue(started())
    $<HTMLButtonElement>('[data-smv="change"]').click()
    await flush()
    expect(changeSettings).toHaveBeenCalledWith({
      target: 'scope', set: [{ path: 'device.max_booted', value: 3 }], unset: [], confirmation: null,
    })
    expect(said(view)).toContain('Starting iPhone 17 Pro')
  })

  it('opens the page of a setting that takes more than a press', async () => {
    const calls = { settings: vi.fn(async () => settings()), changeSettings: vi.fn().mockRejectedValue(new Error('confirm it')) }
    const many = await refused(refusal('too_many', { count: 2 }), calls)
    many.$<HTMLButtonElement>('[data-smv="change"]').click()
    await loaded()
    expect(many.$('[data-smv-settings] [aria-selected="true"]').textContent).toBe('Simulators')
    many.view.destroy()
    const off = await refused(refusal('switched_off'), calls)
    off.$<HTMLButtonElement>('[data-smv="change"]').click()
    await loaded()
    expect(off.$('[data-smv-settings] h2').textContent).toBe('Most used')
  })

  it('copies what helps at a terminal, or says it to be typed', async () => {
    vi.useFakeTimers(CLOCK)
    const writeText = vi.fn(async () => undefined)
    vi.stubGlobal('navigator', { clipboard: { writeText }, platform: '' })
    const { view, $ } = await live({}, { ...HELLO, fallback_reason: 'Build it with `sim-mirror helper build`.', fallback_code: 'helper_version' })
    const button = $<HTMLButtonElement>('[data-smv="copy"]')
    button.click()
    await flush()
    expect([writeText.mock.calls, button.textContent]).toEqual([[['sim-mirror helper build']], 'Copied'])
    vi.advanceTimersByTime(2000)
    expect(button.textContent).toBe('Copy the command')
    writeText.mockRejectedValueOnce(new Error('denied'))
    button.click()
    await flush()
    expect(noted(view)).toBe('This page may not copy. Type it: sim-mirror helper build')
  })

  it('opens System Settings only on the Mac the devices are on', async () => {
    const hello = { ...HELLO, fallback_reason: 'x', fallback_code: 'camera_denied' as const }
    const way = async (platform: string, maxTouchPoints: number) => {
      vi.stubGlobal('navigator', { clipboard: {}, platform, maxTouchPoints })
      const { view, $ } = await live({}, hello)
      socket().message({ type: 'status', ...PHONE })
      const { textContent } = $('[data-smv-note] .smv-btn')
      view.destroy()
      return textContent
    }
    expect(await way('MacIntel', 0)).toBe('Open System Settings')
    // An iPad calls itself a Mac.
    expect(await way('MacIntel', 5)).toBe('Look again')
    expect(await way('Win32', 0)).toBe('Look again')
  })

  it('shuts a simulator down and starts it again when presses do not arrive', async () => {
    const { view, $, transport } = await live()
    socket().message({ type: 'input_refused', reason: 'lost', code: 'presses_lost', about: null })
    expect(noted(view)).toBe('Presses do not arrive | Another program reached this simulator first. A restart repairs it. | Leave it | Restart it')
    transport.stop.mockRejectedValueOnce(new Error('gone'))
    $<HTMLButtonElement>('[data-smv="restart"]').click()
    expect(said(view)).toContain('Starting iPhone 17 Pro')
    await flush()
    expect(transport.stop).toHaveBeenCalledWith(true)
    expect([transport.start.mock.calls.length, noted(view)]).toEqual([2, ''])
  })

  it('takes a device back that was let go, from the words that say so', async () => {
    const start = vi.fn(async () => started())
    const { view, $ } = await live({ transport: { start } })
    behind(view, 'stop')!.click()
    const toast = $('.smv-toast')
    expect(toast.textContent).toBe('Let go. It keeps running for next timeShow it again')
    toast.querySelector('button')!.click()
    await flush()
    expect(start).toHaveBeenCalledTimes(2)
    // One shut down is not let go.
    await flush()
    behind(view, 'shutdown')?.click()
    expect(toast.textContent).toBe('')
  })

  it('shows the device again after nobody looked', async () => {
    const { view, $, transport } = await live()
    view.setActive(false)
    expect([said(view), $('[data-smv-state]').textContent])
      .toEqual(['Paused while you looked elsewhere | The device goes on. Only its picture waits. | Show it', 'Not shown'])
    $<HTMLButtonElement>('[data-smv="show"]').click()
    await flush()
    expect(transport.start).toHaveBeenCalledTimes(2)
    hear()
    expect(said(view)).toBe('')
  })
})

describe('what is said over the device while its picture is there', () => {
  it('is a notice in the viewer’s words, or the server’s where it has none', async () => {
    const { view, $, transport } = await live({ transport: { use: vi.fn() } })
    const about = { app: null, agent: 'Codex', other: 'Claude', device: 'iPhone <Air>', udid: 'U2', count: null }
    socket().message({ type: 'notice', reason: 'x', code: 'agent_waits', about })
    expect(noted(view)).toBe('Claude wants this one too | Codex works on it. One agent at a time drives a device. | Let Codex finish')
    socket().message({ type: 'notice', reason: 'Something newer.', code: 'made_later', about: null })
    expect(noted(view)).toBe('Something newer.')
    socket().message({ type: 'notice', code: 'agent_waits' })
    expect(noted(view)).toBe('Something newer.')
    socket().message({ type: 'notice', reason: 'x', code: 'agent_moved', about })
    $<HTMLButtonElement>('[data-smv-note] [data-smv-udid="U2"]').click()
    await flush()
    expect(noted(view)).toBe('')
    expect((transport as unknown as { use: ReturnType<typeof vi.fn> }).use).toHaveBeenLastCalledWith('U2')
  })

  it('asks once who holds a real phone an agent works on', async () => {
    const { view, $ } = await live()
    const tap = {
      type: 'agent', id: 'a1', phase: 'intent', agent: { key: 'k', title: 'Codex' }, label: '', caption: '', lead_ms: 250, pointer: true,
      gesture: { kind: 'tap', duration_ms: 80, points: [[0.5, 0.5]] },
    }
    socket().message(tap)
    expect(noted(view)).toBe('')
    socket().message({ type: 'status', ...PHONE })
    socket().message({ ...tap, id: 'a2' })
    expect(noted(view)).toContain('Do you hold the phone?')
    $<HTMLButtonElement>('[data-smv-note-close]').click()
    socket().message({ ...tap, id: 'a3' })
    expect(noted(view)).toBe('')
  })

  it('is, once in a browser, that it shows single pictures where the server has a film', async () => {
    const film = { ...HELLO, encodings: ['h264', 'jpeg'] as Array<'h264' | 'jpeg'> }
    const first = await live({}, film)
    expect(noted(first.view)).toBe('Single pictures, not a film | This browser cannot show H.264, so it moves less smoothly. | All right')
    first.$<HTMLButtonElement>('[data-smv-note-close]').click()
    first.view.destroy()
    expect(noted((await live({}, film)).view)).toBe('')
  })
})

describe('a screen that ends', () => {
  it('is let go while nothing is known of the device yet, and asks for nothing while nobody looks', async () => {
    const { view, transport } = setup({ transport: { start: vi.fn(async () => started(null)) } })
    view.setActive(true)
    await flush()
    behind(view, 'stop')!.click()
    expect(said(view)).toBe('Let go | It keeps running for next time. | Show it')
    view.setActive(false)
    view.el.querySelector<HTMLButtonElement>('[data-smv="show"]')!.dataset.smv = 'start'
    view.el.querySelector<HTMLButtonElement>('[data-smv="start"]')!.click()
    await flush()
    expect(transport.start).toHaveBeenCalledTimes(1)
  })

  it('names the reason of a device that failed or was shut down, and waits for a cable', async () => {
    const { view } = await live()
    const tell = (more: object) => socket().message({ type: 'status', ...DEVICE, ...more })
    tell({ state: 'failed', reason: 'x', code: 'no_desktop' })
    expect(said(view)).toContain('Nobody is signed in on this Mac')
    tell({ ...PHONE, state: 'stalled', reason: 'x', code: 'unplugged' })
    expect(said(view)).toBe('The cable came out. | Connecting again')
    tell({ ...PHONE, state: 'stalled', reason: 'x', code: 'locked' })
    expect(said(view)).toBe('The phone is locked | Connecting again')
    tell({ state: 'stopped', reason: 'x', code: 'shut_down_elsewhere' })
    const words = 'It was shut down somewhere else | In Simulator, or in a terminal. | Start it'
    expect(said(view)).toBe(words)
    // The socket closes after it, and says less.
    socket().end(CLOSE_STOPPED, 'the simulator stopped')
    expect(said(view)).toBe(words)
  })

  it('asks which reason it is when the server let nobody stay without saying', async () => {
    const status = vi.fn(async () => ({ ...started(null), enabled: false, reason: 'Off.', code: 'switched_off' }))
    const { view } = await live({ transport: { status } })
    socket().end(CLOSE_FORBIDDEN, 'Off.')
    expect(said(view)).toBe('It could not start | Off. | Try again')
    await flush()
    expect(said(view)).toContain('Devices are switched off here')
    view.destroy()
    for (const answer of [vi.fn(async () => started(null)), vi.fn().mockRejectedValue(new Error('gone'))]) {
      const plain = await live({ transport: { status: answer } })
      socket().end(CLOSE_FORBIDDEN, 'Off.')
      await flush()
      expect(said(plain.view)).toBe('It could not start | Off. | Try again')
      plain.view.destroy()
    }
  })
})
