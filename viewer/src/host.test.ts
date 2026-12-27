// SPDX-License-Identifier: Apache-2.0
/** A page around the view that says itself who uses the device, and brings actions of its own. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { FakeSocket } from '../test-support/fake-socket'
import { film, picture } from '../test-support/kept'
import { DEVICE, live, loaded, flush, socket, type SetupOptions } from '../test-support/viewer-harness'
import type { HostAction } from './host'

const KEPT = { recordings: [film(), picture()], recording: null, finishing: [], offers: ['delete'] }
const calls = () => ({
  startRecording: vi.fn(async () => ({ id: 'r1', since_ms: 0, by: 'person', max_ms: 60_000 })), stopRecording: vi.fn(async () => film()),
  recordingFile: vi.fn(async (name: string) => new Blob([name])), keepPicture: vi.fn(async () => 'p1.png'),
  recordings: vi.fn(async () => KEPT),
})
async function page(more: SetupOptions) {
  const { view } = await live({ placement: 'page', transport: calls(), ...more })
  return { view, $: (selector: string) => view.el.querySelector<HTMLElement>(selector)! }
}
const attach = () => ({ id: 'attach', label: 'Attach to the <note>', icon: 'link', run: vi.fn() }) satisfies HostAction
const words = (menu: Element) => [...menu.querySelectorAll('[role^="menuitem"] strong')].map((one) => one.textContent)
const row = (menu: Element, name: string) =>
  [...menu.querySelectorAll<HTMLElement>('[role^="menuitem"]')].find((one) => one.querySelector('strong')!.textContent === name)!
const works = () => socket().message({
  type: 'agent', id: 'a1', phase: 'intent', agent: { key: 'k', title: 'Claude' },
  gesture: { kind: 'tap', duration_ms: 80, points: [[0.5, 0.5]] }, label: '', caption: '', lead_ms: 250, pointer: true,
})

beforeEach(() => {
  FakeSocket.reset()
  vi.stubGlobal('WebSocket', FakeSocket)
  HTMLCanvasElement.prototype.getContext = vi.fn(() => ({ drawImage: vi.fn() })) as never
})
afterEach(() => {
  document.body.innerHTML = ''
  vi.unstubAllGlobals()
})

describe('who uses the device', () => {
  it('is said by the view, and only by the page around it when it says so', async () => {
    const own = await page({})
    works()
    expect(own.$('[data-smv-badge]').textContent).toContain('Claude')
    own.view.destroy()
    const host = await page({ usage: 'host' })
    works()
    const badge = host.$('[data-smv-badge]')
    expect([badge.hidden, badge.textContent]).toEqual([true, ''])
    expect(host.$('[data-ac-pointer]').hidden, 'where the agent presses is still seen').toBe(false)
    socket().message({ type: 'status', ...DEVICE, busy: 'running tests' })
    expect(badge.textContent, 'what the device is busy with is no one who uses it').toBe('Busy: running tests')
  })
})

describe('what the page brings', () => {
  it('is not there without it', async () => {
    const { $ } = await page({})
    $('[data-smv="more"]').click()
    expect(words($('[data-smv-more]'))).toEqual(['Connect it again', 'Let it go', 'Shut it down'])
  })

  it('stands behind the dots, and is told of no file there', async () => {
    const action = attach()
    const { $ } = await page({ actions: [action, { id: 'plain', label: 'Plain', run: vi.fn() }] })
    $('[data-smv="more"]').click()
    const menu = $('[data-smv-more]')
    expect(words(menu)).toEqual(['Connect it again', 'Attach to the <note>', 'Plain', 'Let it go', 'Shut it down'])
    row(menu, action.label).click()
    expect(action.run).toHaveBeenCalledExactlyOnceWith(null)
    expect(menu.hidden).toBe(true)
  })

  it('stands behind the dots of what was kept, and gets the file it was pressed on', async () => {
    const action = attach()
    const { $, view } = await page({ actions: [action] })
    $('[data-smv="beside"]').click()
    await loaded()
    $('.smv-side [data-smv-more="p1"]').click()
    const menu = view.el.querySelector('.smv-picker[aria-label="Weekend"]')!
    expect(words(menu).slice(-2)).toEqual(['Delete it', action.label])
    row(menu, action.label).click()
    const [pressed] = action.run.mock.calls[0]
    expect([pressed.recording, pressed.file]).toEqual([picture(), picture().files[0]])
    expect(await (await pressed.read()).text()).toBe(picture().files[0].name)
    view.destroy()
  })
})

describe('what is made here', () => {
  it('is told to the page once it is kept: a picture, and a film with its file', async () => {
    const onSaved = vi.fn()
    const { $ } = await page({ onSaved })
    $('[data-smv="picture"]').click()
    await flush()
    expect(onSaved).toHaveBeenCalledExactlyOnceWith({ id: 'p1.png', kind: 'picture', file: 'p1.png' })
    $('[data-smv="record"]').click()
    await flush()
    $('[data-smv="record"]').click()
    await flush()
    expect(onSaved).toHaveBeenLastCalledWith({ id: film().id, kind: 'film', file: film().files[0].name })
  })
})
