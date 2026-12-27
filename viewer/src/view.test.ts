// SPDX-License-Identifier: Apache-2.0
/** The view as a person uses it: which buttons are there and where, the menus, the tabs, and all of it by the keyboard. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { FakeSocket } from '../test-support/fake-socket'
import { film, picture } from '../test-support/kept'
import { settingsView } from '../test-support/settings'
import { DEVICE, FULL, HELLO, behind, flush, loaded, live, noted, setup, socket, type SetupOptions } from '../test-support/viewer-harness'
import { loadPlaces } from './load-places'
import { PLACES } from './place-menu'
import { TEXT_MAX_CHARS, type Capability, type Device } from './protocol.generated'

vi.mock('./load-places', { spy: true })

const PIXEL: Device = {
  ...DEVICE, udid: 'C1', name: 'Pixel 10', runtime: 'Android 16', kind: 'android',
  buttons: ['back', 'home', 'app_switch', 'lock', 'volume_down', 'volume_up'],
}
const LIST = [
  { udid: 'U1', name: 'iPhone 17 Pro', runtime: 'iOS 26.5', state: 'Booted', created: true, kind: 'simulator' },
  { udid: 'U2', name: 'iPad mini', runtime: 'iOS 26.5', state: 'Shutdown', created: false, kind: 'simulator' },
  { udid: 'U3', name: 'iPhone Air', runtime: 'iOS 27.0', state: 'Shutdown', created: false, kind: 'simulator' },
  { udid: 'D1', name: 'Notes', runtime: 'macOS 26', state: 'Booted', created: false, kind: 'mac' },
]

/** A transport with every call the view has a button for. */
const everything = () => ({
  use: vi.fn(), devices: vi.fn(async () => LIST), changeDevice: vi.fn(async (_change: object) => 'done'),
  turn: vi.fn(async (): Promise<unknown> => undefined), keepPicture: vi.fn(async () => 'p1'),
  startRecording: vi.fn(async () => ({ id: 'r1', since_ms: 0, by: 'You', max_ms: 60_000 })), stopRecording: vi.fn(),
  recordingFile: vi.fn(async () => new Blob()),
  settings: vi.fn(async () => settingsView()), changeSettings: vi.fn(async () => settingsView()),
})

/** The page as it is with room for everything. */
const page = (more: SetupOptions = {}, hello = HELLO) => live({ placement: 'page', transport: everything(), ...more }, hello)

const shown = (within: Element) => [...within.querySelectorAll<HTMLElement>('button')]
  .filter((one) => !one.closest('[hidden]')).map((one) => one.dataset.smv)
const focused = () => document.activeElement as HTMLElement
const key = (name: string) => focused().dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true }))
const words = (menu: Element) => [...menu.querySelectorAll('[role^="menuitem"] strong')].map((one) => one.textContent)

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
})

describe('the bar', () => {
  const without = (...gone: Capability[]) => ({ ...HELLO, capabilities: FULL.filter((one) => !gone.includes(one)) })
  const ALL = ['home', 'lock', 'turn', 'picture', 'record', 'record-size', 'appearance', 'display', 'where', 'more']

  it('has everything the device can do and the transport has a call for', async () => {
    const { $ } = await page()
    expect(shown($('[data-smv-bar]'))).toEqual(ALL)
  })

  it.each<[Capability, string[]]>([
    ['input_button', ['home', 'lock']], ['rotate', ['turn']], ['screenshot', ['picture']], ['record', ['record', 'record-size']],
    ['appearance', ['appearance']], ['location', ['where']],
  ])('has no button for what the device cannot do: %s', async (capability, gone) => {
    const { $ } = await page({}, without(capability))
    expect(shown($('[data-smv-bar]'))).toEqual(ALL.filter((one) => !gone.includes(one)))
  })

  it('has only what changes how it looks that the device can change', async () => {
    const { $ } = await page({}, without('status_bar', 'accessibility'))
    expect(shown($('[data-smv-bar]'))).toEqual(ALL.filter((one) => one !== 'display'))
  })

  it('has no button a transport has no call for, and with an older server what that always had', async () => {
    const { $ } = await live({ placement: 'page' })
    expect(shown($('[data-smv-bar]'))).toEqual(['home', 'lock', 'appearance', 'more'])
    // An older server's hello says less than this viewer knows, and its device nothing of its buttons.
    socket().message({ ...HELLO, capabilities: ['lifecycle', 'device_list', 'stream_jpeg', 'input_touch', 'input_button'] })
    const { buttons: _, kind: __, ...old } = DEVICE
    socket().message({ type: 'status', ...old })
    expect(shown($('[data-smv-bar]'))).toEqual(['home', 'lock', 'more'])
  })

  it('has only the dots while the device is not there', async () => {
    const { $ } = await page()
    socket().message({ type: 'status', ...DEVICE, state: 'stopped' })
    expect(shown($('[data-smv-bar]'))).toEqual(['more'])
  })

  it('keeps what matters most where there is no room, and has the rest behind the dots', async () => {
    const { $, view } = await page({ placement: 'dock' })
    expect(shown($('[data-smv-bar]'))).toEqual(['home', 'lock', 'turn', 'picture', 'record', 'record-size', 'more'])
    socket().message({ type: 'status', ...PIXEL })
    expect(shown($('[data-smv-bar]'))).toEqual(['back', 'home', 'app_switch', 'picture', 'record', 'record-size', 'more'])
    for (const action of ['appearance', 'display', 'where', 'lock', 'volume_down', 'volume_up', 'turn', 'settings']) {
      expect(behind(view, action), action).not.toBeNull()
    }
    socket().sent = []
    behind(view, 'volume_up')!.click()
    behind(view, 'appearance')!.click()
    expect(socket().sent).toEqual([{ type: 'button', name: 'volume_up' }, { type: 'appearance', mode: 'dark' }])
    expect(behind(view, 'appearance')!.textContent).toBe('Make it light')
  })

  it('opens the menus it has no room for at the dots, which get focus back', async () => {
    const { $, view } = await page({ placement: 'dock' })
    const dots = $<HTMLElement>('[data-smv="more"]')
    for (const [action, menu] of [['display', '[data-smv-display]'], ['where', '[data-smv-where]'], ['settings', '[data-smv-settings]']]) {
      behind(view, action)!.click()
      await loaded()
      expect($<HTMLElement>(menu).hidden, action).toBe(false)
      expect($<HTMLElement>('[data-smv-more]').hidden).toBe(true)
      view.el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
      expect([$<HTMLElement>(menu).hidden, focused()], action).toEqual([true, dots])
    }
  })

  it('turns the device and keeps a picture of it, once at a time, and says what came of it', async () => {
    const calls = everything()
    let turned: (value?: unknown) => void = () => undefined
    calls.turn.mockImplementationOnce(() => new Promise((done) => { turned = done }))
    calls.keepPicture.mockRejectedValueOnce(new Error('The disk is full.')).mockRejectedValueOnce(new Error(''))
    const { $ } = await page({ transport: calls })
    const turn = $<HTMLButtonElement>('[data-smv="turn"]')
    turn.click()
    turn.click()
    expect([calls.turn.mock.calls.length, turn.disabled]).toEqual([1, true])
    turned()
    await flush()
    expect([turn.disabled, $<HTMLElement>('[data-smv-note]').hidden]).toEqual([false, true])
    for (const said of ['The disk is full.', 'The device did not do that.']) {
      $<HTMLButtonElement>('[data-smv="picture"]').click()
      await flush()
      expect($('[data-smv-note]').textContent).toContain(said)
    }
    $<HTMLButtonElement>('[data-smv="picture"]').click()
    await flush()
    // A transport that lists nothing has nothing to look at it with.
    expect($('.smv-toast').textContent).toBe('Picture taken')
  })
})

describe('beside the device', () => {
  it('stands what was kept, and a picture just taken is looked at from its toast', async () => {
    const list = vi.fn(async () => ({ recordings: [picture()], recording: null, finishing: [], offers: ['delete'] }))
    const { $, view } = await page({ transport: { ...everything(), kept: { list, show: vi.fn(async () => undefined) } } })
    const beside = $<HTMLButtonElement>('[data-smv="beside"]')
    expect([beside.hidden, beside.getAttribute('aria-pressed')]).toEqual([false, 'false'])
    beside.click()
    await loaded()
    expect([$('.smv-side .smv-kept strong').textContent, beside.getAttribute('aria-pressed')]).toEqual(['Weekend', 'true'])
    const reads = list.mock.calls.length
    $<HTMLButtonElement>('[data-smv="picture"]').click()
    await flush()
    expect([$('.smv-toast').textContent, list.mock.calls.length]).toEqual(['Picture takenLook at it', reads + 1])
    $<HTMLButtonElement>('.smv-toast button').click()
    await loaded()
    expect($('[role="dialog"]:not([hidden]) h2').textContent).toBe('Weekend')
    view.destroy()
  })

  it('says in the view that its script could not be loaded', async () => {
    vi.mocked(loadPlaces).mockRejectedValueOnce(new Error('no such script'))
    const { $, view } = await page({ transport: { ...everything(), recordings: vi.fn(async () => ({ recordings: [], recording: null })) } })
    $<HTMLButtonElement>('[data-smv="beside"]').click()
    await loaded()
    expect(noted(view)).toBe('The list could not be loaded. Load the page again.')
  })

  it('has no button in a view that lists nothing', async () => {
    const { $ } = await page()
    expect($<HTMLButtonElement>('[data-smv="beside"]').hidden).toBe(true)
  })

  it('leads from a note about a film to the film, and to where what was recorded is', async () => {
    vi.stubGlobal('navigator', Object.create(navigator, { platform: { value: 'MacIntel' }, maxTouchPoints: { value: 0 } }))
    const show = vi.fn(async () => undefined)
    const calls = everything()
    calls.stopRecording.mockResolvedValueOnce({ ...film(), capture: { fps: 60, pictures: 90, busiest_fps: 3, longest_gap_ms: 900, stutters: true } }).mockRejectedValueOnce(new Error('no; the raw recording is kept at /r/r7.raw'))
    const { $ } = await page({ transport: { ...calls, kept: { list: vi.fn(async () => ({ recordings: [], recording: null })), show } } })
    const record = async () => {
      for (let time = 0; time < 2; time++) {
        $<HTMLButtonElement>('[data-smv="record"]').click()
        await flush()
      }
    }
    await record()
    $<HTMLButtonElement>('[data-smv-note] [data-look="main"]').click()
    await loaded()
    expect($('[role="dialog"]:not([hidden]) h2').textContent).toBe('Share a list')
    $<HTMLButtonElement>('[role="dialog"] [data-smv-dialog-close]').click()
    await record()
    $<HTMLButtonElement>('[data-smv-note] [data-look="main"]').click()
    await loaded()
    expect(show).toHaveBeenCalledExactlyOnceWith('r7')
  })
})

describe('where it is', () => {
  it('sets a place, a way or none, marks the one chosen, and says why the device stayed', async () => {
    const calls = everything()
    const { $, view } = await page({ transport: calls })
    const button = $<HTMLButtonElement>('[data-smv="where"]')
    const menu = $<HTMLElement>('[data-smv-where]')
    const row = (id: string) => menu.querySelector<HTMLElement>(`[data-smv-where="${id}"]`)!
    const choose = async (id: string) => {
      button.click()
      await loaded()
      row(id).click()
      await flush()
    }
    vi.mocked(loadPlaces).mockRejectedValueOnce(new Error('no such script'))
    button.click()
    await loaded()
    expect($('[data-smv-note]').textContent).toContain('The places could not be loaded.')
    button.click()
    await loaded()
    expect(words(menu)).toEqual(['Not set', ...PLACES.map(([name]) => name), 'Move along a way'])
    expect(focused()).toBe(row('none'))
    button.click()
    await loaded()
    expect(menu.hidden).toBe(true)
    await choose('Berlin')
    expect(calls.changeDevice).toHaveBeenLastCalledWith({ action: 'location', latitude: 52.52, longitude: 13.405 })
    expect([button.hasAttribute('data-on'), row('Berlin').getAttribute('aria-checked'), focused()]).toEqual([true, 'true', button])
    await choose('walk')
    expect(calls.changeDevice).toHaveBeenLastCalledWith(expect.objectContaining({ action: 'location', speed: 1.4 }))
    calls.changeDevice.mockRejectedValueOnce(new Error('It is locked.')).mockRejectedValueOnce(new Error(''))
    for (const said of ['It is locked.', 'The device stayed where it was.']) {
      await choose('none')
      expect($('[data-smv-note]').textContent).toContain(said)
      expect(row('walk').getAttribute('aria-checked')).toBe('true')
    }
    await choose('none')
    expect(calls.changeDevice).toHaveBeenLastCalledWith({ action: 'clear_location' })
    expect(button.hasAttribute('data-on')).toBe(false)
    button.click()
    await loaded()
    const asked = calls.changeDevice.mock.calls.length
    menu.querySelector<HTMLElement>('.smv-menu-head')!.click()
    expect(calls.changeDevice).toHaveBeenCalledTimes(asked)
    // It goes with what the device can do.
    socket().message({ ...HELLO, capabilities: [] })
    await flush()
    expect([menu.hidden, button.hidden]).toEqual([true, true])
    view.destroy()
    menu.querySelector<HTMLElement>('[data-smv-where="Berlin"]')!.click()
    expect(calls.changeDevice).toHaveBeenCalledTimes(asked)
  })
})

describe('everything else', () => {
  it('puts what was copied here into the device, in pieces it takes, or says why not', async () => {
    const readText = vi.fn(async () => 'x'.repeat(TEXT_MAX_CHARS + 1))
    vi.stubGlobal('navigator', { clipboard: { readText }, platform: '' })
    const { $, view } = await page()
    const paste = async () => {
      behind(view, 'paste')!.click()
      await flush()
      return $('[data-smv-note]').textContent
    }
    await paste()
    expect(socket().sent).toEqual([{ type: 'text', text: 'x'.repeat(TEXT_MAX_CHARS) }, { type: 'text', text: 'x' }])
    readText.mockResolvedValueOnce('')
    expect(await paste()).toContain('Nothing is copied.')
    readText.mockRejectedValueOnce(new Error('denied'))
    expect(await paste()).toContain('may not read what you copied')
    behind(view, 'paste')!.click()
    view.setActive(false)
    await flush()
    expect($('[data-smv-note]').textContent).toContain('its screen is not connected')
  })

  it('connects again, and offers a real device and an app no more than they can do', async () => {
    const { view, transport } = await page()
    behind(view, 'start')!.click()
    await flush()
    expect(transport.start).toHaveBeenCalledTimes(2)
    socket().open()
    socket().message(HELLO)
    socket().message({ type: 'status', ...DEVICE, kind: 'mac', buttons: [] })
    expect(behind(view, 'stop')!.textContent).toBe('Let it goThe app stays open')
    expect(behind(view, 'shutdown')).toBeNull()
  })

  it('looks for devices again without closing the list', async () => {
    const calls = everything()
    const { $ } = await page({ transport: calls })
    $<HTMLButtonElement>('[data-smv="devices"]').click()
    await flush()
    expect($('[data-smv-udid="D1"] [data-icon="window"]')).not.toBeNull()
    $<HTMLButtonElement>('[data-smv="look-again"]').click()
    await flush()
    expect([calls.devices.mock.calls.length, $<HTMLElement>('[data-smv-picker]').hidden]).toEqual([2, false])
  })
})

describe('the open devices', () => {
  const tabs = ($: <T extends Element>(selector: string) => T) => [...$('[data-smv-tabs]').querySelectorAll<HTMLElement>('[role="tab"]')]
  const names = ($: Parameters<typeof tabs>[0]) => tabs($).map((tab) => `${tab.textContent}${tab.getAttribute('aria-selected') === 'true' ? ' *' : ''}`)

  async function three() {
    const rig = await page()
    for (const [udid, name] of [['U2', 'iPad mini'], ['U3', 'iPhone Air']]) {
      rig.$<HTMLButtonElement>('[data-smv="devices"]').click()
      await flush()
      rig.$<HTMLButtonElement>(`[data-smv-udid="${udid}"]`).click()
      await flush()
      socket().open()
      socket().message(HELLO)
      socket().message({
        type: 'status', ...DEVICE, udid, name,
        screen: udid === 'U2' ? { points: { w: 744, h: 1133 }, pixels: { w: 1488, h: 2266 }, scale: 2 } : null,
      })
    }
    return rig
  }

  it('have a tab each, with what it is and how it stands, and one shows', async () => {
    const { $ } = await three()
    expect(names($)).toEqual(['iPhone 17 Pro', 'iPad mini', 'iPhone Air *'])
    expect(tabs($)[1].querySelector('[data-icon="tablet"]')).not.toBeNull()
    const dot = () => tabs($)[2].querySelector<HTMLElement>('.smv-dot')!.dataset.dot
    const seen = (['ready', 'booting', 'stalled', 'failed', 'stopped'] as const).map((state) => {
      socket().message({ type: 'status', ...DEVICE, udid: 'U3', name: 'iPhone Air', state })
      return dot()
    })
    expect(seen).toEqual(['on', 'going', 'going', 'bad', 'off'])
    socket().message({
      type: 'status', ...DEVICE, udid: 'U3', name: 'iPhone Air', recording: { id: 'r1', since_ms: 0, by: 'You', max_ms: 1 },
    })
    expect(dot()).toBe('recorded')
  })

  it('are walked by the keyboard, shown by a press, and closed without letting anything go', async () => {
    const { $, transport, options } = await three()
    const use = (options.transport as unknown as ReturnType<typeof everything>).use
    tabs($)[0].click()
    await flush()
    expect([names($), use.mock.lastCall]).toEqual([['iPhone 17 Pro *', 'iPad mini', 'iPhone Air'], [null]])
    tabs($)[0].focus()
    key('ArrowLeft')
    expect([names($)[2], focused()]).toEqual(['iPhone Air *', tabs($)[2]])
    key('Home')
    key('ArrowRight')
    expect(use).toHaveBeenLastCalledWith('U2')
    key('a')
    key('Delete')
    await flush()
    expect([names($), focused()]).toEqual([['iPhone 17 Pro', 'iPhone Air *'], tabs($)[1]])
    // One that is not shown goes without a word to the server.
    const asked = use.mock.calls.length
    $<HTMLButtonElement>('[data-smv-untab=""]').click()
    expect([names($), use.mock.calls.length]).toEqual([['iPhone Air *'], asked])
    expect($('[data-smv-untab]')).toBeNull()
    key('Delete')
    $('[data-smv-tabs]').dispatchEvent(new KeyboardEvent('keydown', { key: 'Home' }))
    $('[data-smv-tabs]').dispatchEvent(new MouseEvent('click', { bubbles: true }))
    expect(names($)).toEqual(['iPhone Air *'])
    expect(transport.stop).not.toHaveBeenCalled()
  })

  it('go back to the tab a device already has, and say its name where there is no room for tabs', async () => {
    const { $, view } = await three()
    $<HTMLButtonElement>('[data-smv="devices"]').click()
    await flush()
    $<HTMLButtonElement>('[data-smv-udid="U2"]').click()
    await flush()
    expect(names($)).toEqual(['iPhone 17 Pro', 'iPad mini *', 'iPhone Air'])
    view.setPlacement('dock')
    const which = $<HTMLButtonElement>('[data-smv="which"]')
    expect([which.hidden, which.querySelector('strong')!.textContent, tabs($)]).toEqual([false, 'iPad mini', []])
    which.click()
    await flush()
    expect(focused().dataset.smvUdid).toBe('U1')
    key('Escape')
    expect(focused()).toBe(which)
  })

  it('cannot be chosen where the server lists none', async () => {
    const { $ } = await page({}, { ...HELLO, capabilities: ['lifecycle'] })
    expect([$<HTMLButtonElement>('[data-smv="devices"]').hidden, $<HTMLButtonElement>('[data-smv="which"]').disabled]).toEqual([true, true])
  })
})

describe('the keyboard alone', () => {
  it('walks the bar, and each menu from its button and back to it', async () => {
    const { $ } = await page()
    const bar = $<HTMLElement>('[data-smv-bar]')
    bar.dispatchEvent(new KeyboardEvent('keydown', { key: 'End' }))
    $<HTMLButtonElement>('[data-smv="home"]').focus()
    const walked: Array<string | undefined> = []
    for (let step = 0; step < 10; step++) {
      walked.push(focused().dataset.smv)
      key('ArrowRight')
    }
    expect(walked).toEqual(shown(bar))
    expect(focused().dataset.smv).toBe('home')
    key('ArrowLeft')
    expect(focused().dataset.smv).toBe('more')
    key('Home')
    key('x')
    expect(focused().dataset.smv).toBe('home')
    key('End')
    for (const [action, menu] of [
      ['record-size', '[data-smv-record-size]'], ['display', '[data-smv-display]'], ['where', '[data-smv-where]'],
      ['more', '[data-smv-more]'], ['devices', '[data-smv-picker]'],
    ]) {
      const button = $<HTMLButtonElement>(`[data-smv="${action}"]`)
      button.focus()
      button.click()
      await loaded()
      const rows = [...$(menu).querySelectorAll<HTMLElement>('[role^="menuitem"]')]
      expect([rows.includes(focused()), button.getAttribute('aria-expanded')], action).toEqual([true, 'true'])
      key('Home')
      for (const row of rows) {
        expect(focused(), action).toBe(row)
        key('ArrowDown')
      }
      expect(focused(), action).toBe(rows[0])
      key('Escape')
      expect([$<HTMLElement>(menu).hidden, focused(), button.getAttribute('aria-expanded')], action).toEqual([true, button, 'false'])
    }
  })

  it('jumps to the next row that begins with a letter, and leaves a letter no row begins with', async () => {
    const { $ } = await page()
    $<HTMLButtonElement>('[data-smv="where"]').click()
    await loaded()
    key('b')
    expect(focused().dataset.smvWhere).toBe('Berlin')
    key('N')
    expect(focused().dataset.smvWhere).toBe('New York')
    key('n')
    expect(focused().dataset.smvWhere).toBe('none')
    key('z')
    expect(focused().dataset.smvWhere).toBe('none')
  })
})

describe('the room it has', () => {
  it('is laid out again when it has more or less of it, and a page on a phone for a hand', () => {
    let resized = () => undefined as void
    vi.stubGlobal('ResizeObserver', class {
      constructor(then: () => void) { resized = then }
      observe() {}
      disconnect() {}
    })
    const width = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(1200)
    const { view, $ } = setup({ placement: 'page' })
    expect(view.el.dataset.room).toBe('wide')
    resized()
    width.mockReturnValue(390)
    resized()
    expect([view.el.dataset.room, $<HTMLElement>('[data-smv-zoom]')]).toEqual(['phone', null])
    const menu = $<HTMLElement>('[data-smv-more]')
    behind(view, 'stop')
    // A sheet at the foot of the view, wherever its button is.
    expect(menu.hasAttribute('style')).toBe(false)
    view.setPlacement('window')
    expect(view.el.dataset.room).toBe('narrow')
    view.destroy()
  })

  it('draws the device larger than the room, and fits it in again', async () => {
    const { $ } = await page()
    const zoom = $<HTMLButtonElement>('[data-smv="zoom"]')
    expect([zoom.hidden, zoom.title, zoom.textContent]).toEqual([false, 'Make it bigger', '100%'])
    zoom.click()
    expect([zoom.title, zoom.textContent]).toEqual(['Fit it in', '100%'])
  })

  it('stands a menu at its button, inside the view, above it in the lower half', async () => {
    const { view, $ } = await page()
    const box = (el: Element, left: number, top: number, width: number, height: number) => {
      el.getBoundingClientRect = () => ({ left, top, width, height, right: left + width, bottom: top + height }) as DOMRect
    }
    const menu = $<HTMLElement>('[data-smv-where]')
    const button = $<HTMLButtonElement>('[data-smv="where"]')
    Object.defineProperty(menu, 'offsetWidth', { value: 270 })
    box(view.el, 0, 0, 1000, 800)
    box(button, 300, 700, 36, 36)
    button.click()
    await loaded()
    expect([menu.style.left, menu.style.bottom, menu.style.top, menu.style.maxHeight, menu.hasAttribute('data-up')])
      .toEqual(['300px', '106px', 'auto', '686px', true])
    box(button, 900, 10, 36, 36)
    window.dispatchEvent(new Event('resize'))
    expect([menu.style.left, menu.style.top, menu.style.bottom, menu.hasAttribute('data-up')]).toEqual(['722px', '52px', 'auto', false])
  })
})
