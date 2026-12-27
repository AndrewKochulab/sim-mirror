// SPDX-License-Identifier: Apache-2.0
/** Setting touch up: what the note says of it, the dialog that does it, and how long it is asked about. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { FakeSocket } from '../test-support/fake-socket'
import { settingsView, section } from '../test-support/settings'
import { CLOCK, DEVICE, FULL, HELLO, VIEW_ONLY, flush, loaded, live, noted, said, socket } from '../test-support/viewer-harness'
import { lucideSvg } from './icons'
import type { Device, ServerHello, TouchSetup } from './protocol.generated'
import { touchDialog } from './touch-dialog'

const PHONE: Device = {
  ...DEVICE, udid: '00008120-0011223344556677', name: 'Test iPhone', runtime: 'iOS 26.3',
  kind: 'physical', connection: 'usb', created: false, booted_by_us: false,
}
const LOOKS: ServerHello = { ...HELLO, encodings: ['jpeg'], capabilities: VIEW_ONLY }
const OFFER: TouchSetup = {
  state: 'offer', message: 'Touching and reading it needs WebDriverAgent, set up once.', team: 'TESTTEAM01',
  team_from: 'project', last_error: null,
}
const BUILDING: TouchSetup = { ...OFFER, state: 'building', message: 'WebDriverAgent is being built for team TESTTEAM01.' }
const READY: TouchSetup = { state: 'ready', message: '', team: null, team_from: null, last_error: null }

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

describe('the dialog', () => {
  const setUp = vi.fn()
  const shown = (setup: Partial<TouchSetup>, more: { kind?: Device['kind']; asked?: boolean } = {}) => {
    const content = touchDialog({
      setup: { ...OFFER, ...setup }, device: { name: 'Test iPhone', kind: more.kind ?? 'physical' }, asked: more.asked ?? false,
      icon: lucideSvg, setUp,
    })
    const el = document.createElement('div')
    el.innerHTML = content.body ?? ''
    return { content, el, buttons: content.buttons.map(({ label, main, off }) => [label, main ?? false, off ?? false]) }
  }

  it('says what is made, who signs it and what went wrong last time, as words and never as markup', () => {
    const offer = shown({})
    expect([offer.content.title, offer.el.textContent]).toEqual(['Set up touch', 'Signed byThe team of your projectTESTTEAM01'])
    expect(offer.buttons).toEqual([['Not now', false, false], ['Set it up', true, false]])
    offer.content.buttons[1].press!()
    expect(setUp).toHaveBeenCalledOnce()
    expect(shown({ team_from: 'mac' }).el.textContent).toContain('The only team on this Mac')
    expect(shown({ team_from: 'setting' }).el.textContent).toContain('The team in the settings')
    expect(shown({}, { asked: true }).buttons[1]).toEqual(['One moment', true, true])
    const failed = shown({ state: 'failed', message: '<b>locked</b>', team: '<i>' })
    expect(failed.el.querySelector('b, i')).toBeNull()
    expect(failed.el.textContent).toContain('It did not start last time<b>locked</b>')
    expect(failed.buttons[1][0]).toBe('Try again')
    expect(shown({ team: null }).el.textContent).toBe('')
  })

  it('says how far it is, and what there is to do where nothing can be pressed', () => {
    const steps = (setup: Partial<TouchSetup>, more = {}) =>
      [...shown(setup, more).el.querySelectorAll<HTMLElement>('li')].map((li) => [li.dataset.how, li.textContent])
    expect(steps({ state: 'building' })).toEqual([
      ['done', 'Get WebDriverAgent'], ['now', 'Build it for your phoneSigned by team TESTTEAM01'], ['later', 'Put it on the phone'],
      ['later', 'Start it'],
    ])
    expect(steps({ state: 'starting', team: null }).at(-1)).toEqual(['now', 'Start it'])
    expect(steps({ state: 'building' }, { kind: 'android' })[0]).toEqual(['now', 'Get scrcpy'])
    expect(shown({ state: 'building' }, { kind: 'android' }).content.help).toContain('You can close this')
    expect(shown({}, { kind: 'android' }).content.title).toBe('See it live')
    expect(shown({ state: 'needs_team', message: 'no team' }).content).toMatchObject({ title: 'Which team signs for it?', help: 'no team' })
    expect(shown({ state: 'off', message: 'off' }).content.title).toBe('It is switched off')
    expect(shown({ state: 'not_needed' }).buttons).toEqual([['Done', true, false]])
  })
})

describe('setting touch up', () => {
  const dialog = () => document.querySelector<HTMLElement>('.smv-dialog')
  const press = (label: string) => [...dialog()!.querySelectorAll('button')].find((one) => one.textContent === label)!.click()

  async function shows(answers: TouchSetup[], more: { setUpTouch?: () => Promise<TouchSetup> } = {}) {
    const touch = vi.fn(async () => (answers.length > 1 ? answers.shift()! : answers[0]))
    const setUpTouch = vi.fn(more.setUpTouch ?? (async () => BUILDING))
    const rig = await live({ transport: { touch, setUpTouch } }, LOOKS)
    // The harness's simulator is there first, and is not asked about.
    expect(touch).not.toHaveBeenCalled()
    socket().message({ type: 'status', ...PHONE })
    await flush()
    const open = async () => {
      rig.$<HTMLButtonElement>('[data-smv-note] [data-smv="mode"]').click()
      await loaded()
    }
    return { ...rig, touch, setUpTouch, open }
  }

  it('says that it is not set up, sets it up in a dialog, and follows it until the device can be touched', async () => {
    vi.useFakeTimers(CLOCK)
    const { view, open, setUpTouch, touch } = await shows([OFFER, OFFER, BUILDING, { ...BUILDING, state: 'starting' }, READY])
    expect(noted(view)).toBe('Set it up once, and you can touch it | SimMirror builds a small helper for it, signed by your own team. | Set up touch')
    await open()
    expect([dialog()!.hidden, dialog()!.querySelector('h2')!.textContent]).toEqual([false, 'Set up touch'])
    expect(document.activeElement!.textContent).toBe('Set it up')
    press('Set it up')
    await flush()
    expect(setUpTouch).toHaveBeenCalledOnce()
    expect(dialog()!.querySelector('h2')!.textContent).toBe('Getting Test iPhone ready')
    press('Close')
    expect(dialog()!.hidden).toBe(true)
    expect(noted(view)).toBe('Getting the helper ready | About 2 minutes the first time. | See how far')
    await vi.advanceTimersByTimeAsync(3000)
    await vi.advanceTimersByTimeAsync(3000)
    expect(noted(view)).toBe('Starting the helper | Leave the phone unlocked. | See how far')
    await vi.advanceTimersByTimeAsync(3000)
    const asked = touch.mock.calls.length
    await vi.advanceTimersByTimeAsync(9000)
    expect(touch).toHaveBeenCalledTimes(asked)
    view.destroy()
    expect(dialog()).toBeNull()
  })

  it('asks once however often it is pressed, and says why it could not be set up', async () => {
    let fail: (error: Error) => void = () => undefined
    const { view, open, setUpTouch } = await shows([OFFER], { setUpTouch: () => new Promise((_, no) => { fail = no }) })
    await open()
    press('Set it up')
    expect(dialog()!.querySelector<HTMLButtonElement>('[data-look="main"]')!.disabled).toBe(true)
    // It cannot be pressed again, and Try again in the note only waits for the same answer.
    fail(new Error(''))
    await flush()
    expect(setUpTouch).toHaveBeenCalledOnce()
    expect(noted(view)).toBe('Touch could not be set up.')
    dialog()!.querySelector<HTMLElement>('[data-smv-dialog-close]')!.click()
    expect(dialog()!.hidden).toBe(true)
  })

  it('says what it knows without asking when the server cannot say, and nothing while it is asked', async () => {
    const touch = vi.fn().mockRejectedValue(new Error('gone'))
    const { view, $ } = await live({ transport: { touch, setUpTouch: vi.fn() } }, { ...LOOKS, fallback_reason: 'No helper.' })
    socket().message({ type: 'status', ...PHONE })
    expect(noted(view)).toBe('')
    await flush()
    expect(noted(view)).toBe('You can only look at this one | No helper.')
    // Pressed in the foot, once the note is put away, it says why it cannot be set up.
    $<HTMLButtonElement>('[data-smv-note-close]').click()
    $<HTMLButtonElement>('[data-smv-mode]').click()
    await loaded()
    expect(noted(view)).toBe('gone')
    touch.mockRejectedValue(new Error(''))
    $<HTMLButtonElement>('[data-smv-note-close]').click()
    $<HTMLButtonElement>('[data-smv-mode]').click()
    await loaded()
    expect(noted(view)).toBe('Touch could not be set up.')
  })

  it('hears nothing about a device that is no longer shown', async () => {
    const answers: Array<(setup: TouchSetup) => void> = []
    const touch = vi.fn(() => new Promise<TouchSetup>((done) => { answers.push(done) }))
    const { view } = await live({ transport: { touch, setUpTouch: vi.fn() } }, LOOKS)
    socket().message({ type: 'status', ...PHONE })
    socket().message({ type: 'status', ...PHONE, udid: 'other', name: 'Another iPhone' })
    answers[0]({ ...OFFER, state: 'off' })
    await flush()
    expect(noted(view)).toBe('')
    answers[1](OFFER)
    await flush()
    expect(noted(view)).toContain('Set it up once')
    socket().message({ type: 'status', ...PHONE, udid: 'third' })
    socket().message({ type: 'status', ...PHONE, udid: 'fourth' })
    view.setActive(false)
    expect([noted(view), said(view)]).toEqual(['', 'Paused while you looked elsewhere | The device goes on. Only its picture waits. | Show it'])
  })

  it('tries again from the note what a person has put right on the phone', async () => {
    const setUpTouch = vi.fn(async () => BUILDING)
    const hello: ServerHello = { ...LOOKS, fallback_reason: 'UI Automation is off', fallback_code: 'ui_automation_off' }
    const { view, $ } = await live({ transport: { touch: vi.fn(async () => OFFER), setUpTouch } }, hello)
    socket().message({ type: 'status', ...PHONE })
    await flush()
    expect(noted(view)).toBe('The phone does not allow it yet | On the phone: Settings, Developer, Enable UI Automation. | Try again')
    $<HTMLButtonElement>('[data-smv="set-up-touch"]').click()
    $<HTMLButtonElement>('[data-smv="set-up-touch"]').click()
    await flush()
    expect(setUpTouch).toHaveBeenCalledOnce()
    view.destroy()
    // A transport that cannot set it up starts again instead.
    const bare = await live({}, hello)
    socket().message({ type: 'status', ...PHONE })
    bare.$<HTMLButtonElement>('[data-smv="set-up-touch"]').click()
    await flush()
    expect(bare.transport.start).toHaveBeenCalledTimes(2)
  })

  it('opens the settings where its team is chosen', async () => {
    const touch = vi.fn(async (): Promise<TouchSetup> => ({ ...OFFER, state: 'needs_team', message: 'no team', team: null, team_from: null }))
    const settings = vi.fn(async () => settingsView({ sections: [section('', 'General'), section('real_devices', 'Real devices')] }))
    const { view, $ } = await live({ transport: { touch, setUpTouch: vi.fn(), settings, changeSettings: vi.fn() } }, LOOKS)
    socket().message({ type: 'status', ...PHONE })
    await flush()
    expect(noted(view)).toBe('Which team signs for it? | The helper needs an Apple development team. | Choose a team')
    $<HTMLButtonElement>('[data-smv="settings-at"]').click()
    await loaded()
    expect($<HTMLElement>('[data-smv-settings] [aria-selected="true"]').textContent).toBe('Real devices')
  })

  it('has nothing to say of one that can be touched, nor of an emulator shown live', async () => {
    const touch = vi.fn(async () => OFFER)
    const { view } = await live({ transport: { touch, setUpTouch: vi.fn() } }, { ...HELLO, capabilities: FULL })
    socket().message({ type: 'status', ...PHONE })
    socket().message({ type: 'status', ...DEVICE, kind: 'android' })
    await flush()
    expect(touch).not.toHaveBeenCalled()
    expect(view.el.querySelector<HTMLElement>('[data-smv-mode]')!.hidden).toBe(true)
  })
})
