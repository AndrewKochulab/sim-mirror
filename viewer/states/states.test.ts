// SPDX-License-Identifier: Apache-2.0
/** Every state opens in a page of its own and nothing in it throws; the list finds each of them by its address. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { paint, pressed, SCENE } from './groceries'
import { mount, type Mounted } from './mount'
import { addressOf, asked, open } from './page'
import { StandInSocket } from './stand-in'
import { FORMS, GROUPS, LOOKS, STATES, stateOf, type Form } from './state'

let host: HTMLElement
let drawn: Mounted | null = null
const errors: unknown[] = []
const failed = (event: ErrorEvent | PromiseRejectionEvent) => {
  errors.push('reason' in event ? event.reason : event.error)
}

beforeEach(() => {
  // jsdom draws nothing: a canvas that answers null, as one does in a page that cannot.
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
  vi.stubGlobal('WebSocket', StandInSocket)
  window.addEventListener('error', failed)
  host = document.createElement('div')
  document.body.append(host)
})

afterEach(() => {
  drawn?.destroy()
  drawn = null
  host.remove()
  window.removeEventListener('error', failed)
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  expect(errors.splice(0)).toEqual([])
})

const forms = (only?: readonly Form[]) => FORMS.filter((form) => !only || only.includes(form))

describe.each(LOOKS)('in %s', (look) => {
  it.each(STATES.flatMap((state) => forms(state.only).map((form) => [state.id, form] as const)))(
    '%s opens, %s, and nothing throws', async (id, form) => {
      const state = stateOf(id)!
      drawn = mount(host, state, { look, form })
      await drawn.stands
      expect(drawn.view.el.querySelectorAll('[data-smv-note] .smv-btn').length).toBeLessThanOrEqual(2)
      if (!state.refused) expect(drawn.view.device?.name).toBe(state.device?.name ?? 'iPhone 17 Pro')
      expect(drawn.view.el.dataset.look).toBe(look)
      expect(drawn.view.el.querySelector('[part="stage"]')).not.toBeNull()
    },
  )
})

describe('the states', () => {
  it('have an address each, and the twelve of the device', () => {
    expect(new Set(STATES.map((state) => state.id)).size).toBe(STATES.length)
    expect(GROUPS[0].title).toBe('The device')
    expect(GROUPS[0].states).toHaveLength(12)
    for (const state of STATES) expect(asked(addressOf(state, 'light', 'touch'))).toEqual({ state, look: 'light', form: 'touch' })
  })

  it('names the device on a phone, or says that there is none', async () => {
    const width = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(390)
    const names: string[] = []
    for (const id of ['first', 'nodev', 'usedlink', 'locked', 'failed']) {
      drawn = mount(host, stateOf(id)!, { look: 'dark', form: 'touch' })
      await drawn.stands
      const one = drawn.view.el.querySelector<HTMLElement>('.smv-one')!
      expect(one.hidden).toBe(false)
      names.push(one.querySelector('strong')!.textContent!)
      drawn.destroy()
    }
    drawn = null
    width.mockRestore()
    expect(names).toEqual(['No device', 'No device', 'No device', 'iPhone 17 Pro', 'iPhone Air'])
  })

  it('offers to show a phone live that shows a few pictures a second', async () => {
    drawn = mount(host, stateOf('slow')!, { look: 'dark', form: 'wide' })
    await drawn.stands
    expect(drawn.view.el.querySelector('[data-smv-note] strong')!.textContent).toBe('It shows a few pictures a second')
  })

  it.each([['real', true], ['hand', true], ['offer', true], ['only', true], ['oldh', true], ['ready', false]])(
    '%s: what cannot be turned from here has no button for it: %s', async (id, hidden) => {
      drawn = mount(host, stateOf(id)!, { look: 'dark', form: 'wide' })
      await drawn.stands
      expect(drawn.view.el.querySelector<HTMLElement>('[data-smv="turn"]')!.hidden).toBe(hidden)
    },
  )

  it('fall back to what is there for an address that says something else', () => {
    expect(asked('?state=nope&look=pink&form=round')).toEqual({ state: undefined, look: 'dark', form: 'wide' })
  })

  it('draw one alone by its address, and say when it stands', async () => {
    open(host, '?state=ondark&look=light')
    await vi.waitFor(() => expect(host.dataset.stands).toBe('yes'))
    expect(document.title).toBe('Dark, light, wide')
    expect(host.querySelector('.smv')).not.toBeNull()
  })

  it('say what is missing when a state presses what is not there', async () => {
    vi.useFakeTimers()
    const rig = mount(host, { id: 'x', title: 'x', press: ['Fly'] }, { look: 'dark', form: 'wide' })
    drawn = rig
    const broken = expect(rig.stands).rejects.toThrow('nothing here is called “Fly”')
    await vi.advanceTimersByTimeAsync(3000)
    await broken
    vi.useRealTimers()
  })

  it.each(['recdone', 'stutter', 'limit', 'recno'])('%s stands after the recording, not in it', async (id) => {
    drawn = mount(host, stateOf(id)!, { look: 'dark', form: 'wide' })
    await drawn.stands
    const record = drawn.view.el.querySelector<HTMLButtonElement>('[data-smv="record"]')!
    await vi.waitFor(() => expect(record.disabled).toBe(false))
    expect([record.getAttribute('aria-pressed'), record.getAttribute('aria-label')]).toEqual(['false', 'Record'])
    expect(drawn.view.el.querySelector<HTMLButtonElement>('[data-smv="record-size"]')!.disabled).toBe(false)
  })

  it('are listed, and a press shows one at the size and look chosen', () => {
    open(host, '')
    const row = (name: string) => [...host.querySelectorAll('a')].find((each) => each.textContent === name)!
    const button = (name: string) => [...host.querySelectorAll('button')].find((each) => each.textContent === name)!
    expect(host.querySelectorAll('nav a')).toHaveLength(STATES.filter((state) => forms(state.only).includes('wide')).length)
    row('Locked').click()
    button('Touch').click()
    button('Light').click()
    const frame = host.querySelector('iframe')!
    expect(frame.getAttribute('src')).toBe('?state=locked&look=light&form=touch')
    expect(frame.width).toBe('390')
    expect(row('Locked').hasAttribute('aria-current')).toBe(true)
    expect(button('Touch').getAttribute('aria-pressed')).toBe('true')
  })
})

describe('the stand-in', () => {
  it('turns, and keeps a picture', async () => {
    drawn = mount(host, stateOf('ready')!, { look: 'dark', form: 'wide' })
    await drawn.stands
    await drawn.server.transport.turn!()
    expect(drawn.view.device?.screen?.points).toEqual({ w: 874, h: 402 })
    expect(await drawn.server.transport.keepPicture!()).toBe('s2.png')
  })

  it('answers a press as a device does', async () => {
    drawn = mount(host, stateOf('ready')!, { look: 'dark', form: 'wide' })
    await drawn.stands
    drawn.view.el.querySelector<HTMLButtonElement>('[data-smv="appearance"]')!.click()
    expect(drawn.server.heard).toEqual([{ type: 'appearance', mode: 'dark' }])
    expect(drawn.view.device?.appearance).toBe('dark')
  })

  it('refuses a start with its state\'s words', async () => {
    drawn = mount(host, { id: 'x', title: 'x', refused: 'Off here.' }, { look: 'dark', form: 'wide' })
    await drawn.stands
    expect(drawn.view.el.textContent).toContain('Off here.')
  })
})

describe('the drawn app', () => {
  const ctx = new Proxy({} as Record<string, unknown>, {
    get: (known, name: string) => known[name] ?? (() => ({ addColorStop: () => undefined })),
    set: (known, name: string, value) => { known[name] = value; return true },
  }) as unknown as CanvasRenderingContext2D

  it.each(['lists', 'list', 'home', 'lock', 'recents', 'shops'] as const)('paints %s on every device', (page) => {
    for (const shell of ['iphone', 'ipad', 'android', 'mac'] as const) {
      for (const over of ['ask', 'menu', 'keyboard', 'paste', null] as const) {
        for (const [w, h] of [[402, 874], [874, 402]]) {
          paint(ctx, { ...SCENE, shell, page, over, dark: shell === 'mac', demo: true, volume: 0.4 }, w, h)
        }
      }
    }
  })

  it('goes where a button of the device leads', () => {
    const list = { ...SCENE, page: 'list' as const }
    expect(pressed(list, 'home').page).toBe('home')
    expect(pressed(list, 'back').page).toBe('lists')
    expect(pressed(SCENE, 'back').page).toBe('home')
    expect(pressed(pressed(list, 'lock'), 'lock').page).toBe('lists')
    expect(pressed(pressed(list, 'app_switch'), 'app_switch').page).toBe('lists')
    expect(pressed(list, 'volume_up').volume).toBeCloseTo(0.7)
    expect(pressed({ ...list, volume: 0 }, 'volume_down').volume).toBe(0)
    expect(pressed(list, 'siri')).toBe(list)
  })
})
