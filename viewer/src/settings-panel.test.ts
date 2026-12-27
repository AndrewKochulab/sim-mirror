// SPDX-License-Identifier: Apache-2.0
import { afterEach, describe, expect, it, vi } from 'vitest'

import { entry, older, section, settingsView } from '../test-support/settings'
import { TransportError } from './http-transport'
import { lucideSvg } from './icons'
import { createLayers } from './popover'
import type { SettingEntry, SettingsChange, SettingsRefusal, SettingsView } from './protocol.generated'
import { createSettingsPanel, type SettingsTransport } from './settings-panel'

const flush = async () => { for (let i = 0; i < 20; i++) await Promise.resolve() }

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: unknown) => void
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no })
  return { promise, resolve, reject }
}

/** A server that keeps what it is given. */
function keeping(view: SettingsView = settingsView()) {
  return vi.fn(async (change: SettingsChange): Promise<SettingsView> => {
    const settings = view.settings.map((one) => {
      const set = change.set.find(({ path }) => path === one.path)
      const layer = change.target === 'all' ? 'file' as const : 'scope' as const
      if (set) return { ...one, value: set.value, origin: { layer, detail: null } }
      return change.unset.includes(one.path) ? { ...one, value: one.default, origin: { layer: 'default' as const, detail: null } } : one
    })
    view = { ...view, settings }
    return view
  })
}

function setup(transport: Partial<SettingsTransport> = {}) {
  const root = document.createElement('div')
  root.innerHTML = '<button type="button" data-toggle aria-expanded="false">Settings</button><div data-panel hidden></div>'
  document.body.appendChild(root)
  const toggle = root.querySelector<HTMLElement>('[data-toggle]')!
  const panel = root.querySelector<HTMLElement>('[data-panel]')!
  const calls = { settings: vi.fn(async (): Promise<SettingsView> => settingsView()), changeSettings: keeping(), ...transport }
  const layers = createLayers()
  const tell = vi.fn()
  const settings = createSettingsPanel({ root, toggle, panel, transport: calls as SettingsTransport, layers, icon: lucideSvg, tell })
  const $ = <T extends HTMLElement>(selector: string) => panel.querySelector<T>(selector)!
  const $$ = <T extends HTMLElement>(selector: string) => [...panel.querySelectorAll<T>(selector)]
  const tabs = () => $$<HTMLButtonElement>('[role="tab"]')
  const selected = () => tabs().find((tab) => tab.getAttribute('aria-selected') === 'true')?.querySelector('span')!.textContent
  const go = (name: string) => tabs().find((tab) => tab.querySelector('span')!.textContent === name)!.click()
  const field = (path: string) => $(`[data-smv-setting="${path}"]`)
  const control = <T extends HTMLElement = HTMLInputElement>(path: string) => field(path).querySelector<T>('[aria-describedby]')!
  const paths = () => $$('[data-smv-setting]').map((one) => one.dataset.smvSetting)
  const status = () => $('.smv-settings-status').textContent
  const button = (name: string) => $$<HTMLButtonElement>('button').find((one) => one.textContent === name && !one.closest('[hidden]'))
  const pick = (name: string) => $$('[data-pick]').find((one) => one.querySelector('strong')!.textContent === name)!.click()
  const type = (input: HTMLInputElement, value: string) => {
    input.value = value
    input.dispatchEvent(new Event('input', { bubbles: true }))
  }
  const find = (words: string) => type($<HTMLInputElement>('.smv-settings-find input'), words)
  const key = (target: Element, name: string, more: KeyboardEventInit = {}) => {
    const event = new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true, ...more })
    target.dispatchEvent(event)
    return event
  }
  return { root, toggle, panel, calls, layers, settings, tell, $, $$, tabs, selected, go, field, control, paths, status, button, pick, type, find, key }
}

async function opened(transport: Partial<SettingsTransport> = {}) {
  const rig = setup(transport)
  await rig.settings.toggle()
  await flush()
  return rig
}

const refused = (status: number, detail: string, more: Partial<SettingsRefusal> = {}) =>
  new TransportError(detail, status, { detail, errors: [], confirmation: null, ...more })

const coded = (left: number | null, summary = 'demo: server.port = 7481') => refused(428, 'Changing server.port needs a person.', {
  confirmation: { id: 'c1', summary, command: 'sim-mirror settings confirm', expires_in_s: 300, tries_left: left },
})

afterEach(() => {
  document.body.innerHTML = ''
  vi.unstubAllGlobals()
})

describe('the settings', () => {
  it('open over the view with those most people change, and a page for each section', async () => {
    const { settings, panel, toggle, layers, tabs, selected, paths, $, status } = await opened()
    expect([settings.isOpen, panel.hidden, toggle.getAttribute('aria-expanded'), layers.open]).toEqual([true, false, 'true', true])
    expect(tabs().map((tab) => tab.textContent)).toEqual(['Most used', 'General', 'Picture', 'Server'])
    expect([selected(), document.activeElement, paths(), $('h2').textContent]).toEqual(['Most used', tabs()[0], ['stream.fps'], 'Most used'])
    expect([panel.getAttribute('aria-modal'), document.getElementById(panel.getAttribute('aria-labelledby')!)!.textContent]).toEqual(['true', 'Settings'])
    expect(tabs()[1].getAttribute('aria-controls')).toBe($('[role="tabpanel"]').id)
    expect([status(), $<HTMLButtonElement>('.smv-btn[data-look="main"]').disabled]).toEqual(['No changes', true])
  })

  it('show an older server’s sections by their titles and its settings by their names', async () => {
    const view = older(settingsView())
    const { tabs, go, $$, find } = await opened({ settings: vi.fn(async () => view) })
    expect(tabs().map((tab) => tab.textContent)).toEqual(['General', 'Stream', 'Server'])
    go('Stream')
    expect($$('strong > label').map((one) => one.textContent)).toEqual(['stream.fps', 'stream.encoding', 'stream.quality'])
    find('What stream.q')
    expect($$('strong > label').map((one) => one.textContent)).toEqual(['stream.quality'])
  })

  it('show a small section’s settings on the page it stands under, and one of its own where that page is not there', async () => {
    const view = settingsView({
      sections: [section('build', 'Build', { said: 'Build and test' }), section('test', 'Test', { under: 'build' }), section('odd', 'Odd', { under: 'gone' })],
      settings: [entry('build.tools'), entry('test.lock_file'), entry('odd.one')],
    })
    const { tabs, paths, selected, settings } = await opened({ settings: vi.fn(async () => view) })
    expect(tabs().map((tab) => tab.textContent)).toEqual(['Build and test', 'Odd'])
    expect(paths()).toEqual(['build.tools', 'test.lock_file'])
    await settings.show('odd')
    expect(selected()).toBe('Odd')
    await settings.show('test')
    expect(selected()).toBe('Build and test')
    await settings.show('nothing')
    expect(selected()).toBe('Build and test')
  })

  it('go from page to page by pressing and with the arrows, Home and End', async () => {
    const { go, selected, tabs, key, $ } = await opened()
    go('Picture')
    expect([selected(), document.activeElement]).toEqual(['Picture', tabs()[2]])
    const list = $('[role="tablist"]')
    expect(key(list, 'ArrowDown').defaultPrevented).toBe(true)
    expect([selected(), document.activeElement]).toEqual(['Server', tabs()[3]])
    for (const [name, page] of [['ArrowRight', 'Most used'], ['ArrowUp', 'Server'], ['ArrowLeft', 'Picture'], ['Home', 'Most used'], ['End', 'Server']]) {
      key(list, name)
      expect(selected()).toBe(page)
    }
    expect(key(list, 'a').defaultPrevented).toBe(false)
    expect(tabs().map((tab) => tab.tabIndex)).toEqual([-1, -1, -1, 0])
    list.click()
    expect(selected()).toBe('Server')
  })

  it('are found by what they are called, by what helps and by their name in the file', async () => {
    const { find, paths, $, selected, button, tabs, go } = await opened()
    find('PICTURES a')
    expect([paths(), $('h2').textContent, selected()]).toEqual([['stream.fps'], '1 setting found', undefined])
    expect(tabs()[0].tabIndex).toBe(0)
    find('stream.')
    expect($('h2').textContent).toBe('3 settings found')
    find('h.264')
    expect(paths()).toEqual(['stream.encoding'])
    find('coupon')
    expect([paths(), $('h2').textContent, $('.smv-settings-none strong').textContent]).toEqual([[], '0 settings found', 'Nothing is called like this'])
    button('Clear')!.click()
    expect([selected(), $<HTMLInputElement>('.smv-settings-find input').value, document.activeElement]).toEqual([
      'Most used', '', $('.smv-settings-find input')])
    find('port')
    go('General')
    expect([selected(), $<HTMLInputElement>('.smv-settings-find input').value]).toEqual(['General', ''])
  })

  it('gather changes over the pages, count them, and save them together for this project', async () => {
    const { calls, go, control, type, status, button, tabs, selected, field } = await opened()
    go('Picture')
    type(control('stream.fps'), '12')
    go('General')
    control('enabled').click()
    expect([status(), tabs().map((tab) => tab.querySelector('b')?.textContent)]).toEqual(['2 changes', [undefined, '1', '1', undefined]])
    go('Picture')
    expect([control('stream.fps').value, field('stream.fps').hasAttribute('data-changed')]).toEqual(['12 pictures/s', true])
    button('Save')!.click()
    expect([status(), button('Save')!.disabled]).toEqual(['Saving…', true])
    await flush()
    expect(calls.changeSettings).toHaveBeenCalledExactlyOnceWith({
      target: 'scope', set: [{ path: 'stream.fps', value: 12 }, { path: 'enabled', value: false }], unset: [], confirmation: null,
    })
    expect([control('stream.fps').value, status(), selected(), button('Save')!.disabled]).toEqual([
      '12 pictures/s', '2 changes saved, for this project', 'Picture', true])
    expect(document.activeElement).toBe(tabs()[2])
  })

  it('save for every project when asked, and always what only the whole daemon has', async () => {
    const { calls, go, control, type, button, pick, $, $$, status, key } = await opened()
    const where = () => $<HTMLButtonElement>('footer .smv-choice')
    go('Picture')
    where().click()
    expect($$('[data-pick]').map((row) => [row.textContent, row.getAttribute('aria-checked')])).toEqual([
      ['This projectdemo', 'true'], ['Every projectOn this Mac', 'false']])
    pick('Every project')
    expect([where().getAttribute('aria-label'), document.activeElement]).toEqual(['Save for: Every project', where()])
    control('stream.encoding').click()
    pick('Single pictures')
    button('Save')!.click()
    await flush()
    expect(status()).toBe('1 change saved, for every project')
    where().click()
    pick('This project')
    go('Server')
    expect([where().disabled, where().textContent, $('header p').textContent]).toEqual([true, 'Every project', 'For every project on this Mac.'])
    type(control('server.port'), '7481')
    go('General')
    control('enabled').click()
    expect(where().textContent).toBe('This project')
    // Each target is a change of its own, since a change is written whole or not at all.
    go('Server')
    key(control('server.port'), 'Enter')
    await flush()
    expect(vi.mocked(calls.changeSettings).mock.calls.map(([change]) => [change.target, change.set])).toEqual([
      ['all', [{ path: 'stream.encoding', value: 'jpeg' }]],
      ['scope', [{ path: 'enabled', value: false }]],
      ['all', [{ path: 'server.port', value: 7481 }]],
    ])
    expect(status()).toBe('2 changes saved')
    key(control('server.port'), 'Enter')
    key(control('server.port'), 'a')
    expect(calls.changeSettings).toHaveBeenCalledTimes(3)
  })

  it('keep what was changed again while it was being saved', async () => {
    const { control, type, status, button } = await opened()
    type(control('stream.fps'), '12')
    button('Save')!.click()
    type(control('stream.fps'), '13')
    await flush()
    expect([control('stream.fps').value, button('Save')!.disabled, status()]).toEqual(['13 pictures/s', false, '1 change saved, for this project'])
  })

  it('open their page while they are open, read what is there most often first, and offer another value than those there', async () => {
    const rule = { kind: 'text', format: 'name', max_length: 64, required: false, example: 'native', suggestions: ['', 'native'] } satisfies SettingEntry['rule']
    const view = settingsView({ settings: [entry('stream.fps', { common: 2 }), entry('server.port', { common: 1 }), entry('stream.way', { rule, value: '' })] })
    const { paths, settings, selected, find, control, button, $$, $ } = await opened({ settings: vi.fn(async () => view) })
    expect(paths()).toEqual(['server.port', 'stream.fps'])
    await settings.show('stream')
    expect(selected()).toBe('Picture')
    control<HTMLElement>('stream.way').click()
    $$('[data-pick]').at(-1)!.click()
    expect(document.activeElement).toBe(control('stream.way'))
    expect(button('Undo')).toBeUndefined()
    find('port')
    await settings.toggle()
    const again = settings.toggle()
    find('port')
    await again
    expect(document.activeElement).not.toBe($('[role="tab"]'))
  })

  it('take changes back before they are saved', async () => {
    const { control, status, button, calls, tabs } = await opened()
    expect(button('Undo')).toBeUndefined()
    control('stream.fps').parentElement!.previousElementSibling!.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    expect([control('stream.fps').value, status()]).toEqual(['29 pictures/s', '1 change'])
    button('Undo')!.click()
    expect([control('stream.fps').value, status(), document.activeElement]).toEqual(['30 pictures/s', 'No changes', tabs()[0]])
    expect(calls.changeSettings).not.toHaveBeenCalled()
  })

  it('put a value back where it came from: this project’s table, or the whole file', async () => {
    const { calls, go, field, status, tabs } = await opened()
    go('Picture')
    field('stream.fps').querySelector<HTMLElement>('.smv-link')!.click()
    await flush()
    expect([status(), document.activeElement]).toEqual(['Pictures a second: as it comes', tabs()[2]])
    field('stream.encoding').querySelector<HTMLElement>('.smv-link')!.click()
    await flush()
    expect(vi.mocked(calls.changeSettings).mock.calls.map(([change]) => [change.target, change.unset])).toEqual([
      ['scope', ['stream.fps']], ['all', ['stream.encoding']],
    ])
  })

  it('show each problem at the setting it names, on its page, and any other in the foot', async () => {
    const message = 'stream.fps must be a whole number between 5 and 60'
    const changeSettings = vi.fn()
      .mockRejectedValueOnce(refused(422, message, { errors: [{ path: 'stream.fps', message }, { path: 'colour', message: 'colour is no setting' }] }))
      .mockRejectedValueOnce(refused(422, message, { errors: [{ path: 'stream.fps', message }] }))
      .mockRejectedValueOnce(refused(422, 'colour is no setting', { errors: [{ path: 'colour', message: 'colour is no setting' }] }))
      .mockRejectedValueOnce(new Error('network down'))
      .mockRejectedValueOnce(new Error(''))
    const { go, control, field, type, button, status, selected, find, $ } = await opened({ changeSettings })
    go('Picture')
    type(control('stream.fps'), '999')
    find('port')
    button('Save')!.click()
    await flush()
    expect([selected(), field('stream.fps').querySelector('em')!.textContent, document.activeElement]).toEqual([
      'Picture', 'Must be a whole number between 5 and 60', control('stream.fps')])
    expect([status(), button('Save')!.disabled]).toEqual(['1 change', false])
    button('Save')!.click()
    await flush()
    expect([selected(), field('stream.fps').querySelector('em')!.hidden]).toEqual(['Picture', false])
    button('Save')!.click()
    await flush()
    expect([field('stream.fps').querySelector('em')!.hidden, status(), $('.smv-settings-status').hasAttribute('data-bad')]).toEqual([
      true, 'colour is no setting', true])
    button('Save')!.click()
    await flush()
    expect(status()).toBe('network down')
    button('Save')!.click()
    await flush()
    expect(status()).toBe('The settings could not be saved.')
    type(control('stream.fps'), '12')
    expect([status(), $('.smv-settings-status').hasAttribute('data-bad')]).toEqual(['1 change', false])
  })

  it('ask for the terminal’s code for what a page may not decide alone, and send the same change again with it', async () => {
    const changeSettings = vi.fn()
      .mockRejectedValueOnce(coded(5))
      .mockRejectedValueOnce(coded(4))
      .mockRejectedValueOnce(coded(1))
      .mockRejectedValueOnce(coded(5))
      .mockImplementation(keeping())
    const { go, control, type, button, $, status, key } = await opened({ changeSettings })
    go('Server')
    type(control('server.port'), '7481')
    button('Save')!.click()
    await flush()
    const box = $('.smv-settings-code')
    const code = () => box.querySelector('input')!
    expect([box.hidden, box.querySelector('strong')!.textContent, document.activeElement]).toEqual([
      false, 'This one needs you at the terminal', code()])
    expect(box.querySelector('code')!.textContent).toBe('sim-mirror settings confirm')
    expect([button('Confirm')!.disabled, button('Save')!.disabled, box.querySelector('em')]).toEqual([true, true, null])
    key(code(), 'Enter')
    type(code(), ' wrong ')
    key(code(), 'g')
    expect(changeSettings).toHaveBeenCalledTimes(1)
    button('Confirm')!.click()
    await flush()
    expect([box.querySelector('em')!.textContent, code().value, code().getAttribute('aria-invalid')]).toEqual([
      'That is not the code. 4 more tries, then it needs a new one', 'wrong', 'true'])
    key(code(), 'Enter')
    await flush()
    expect(box.querySelector('em')!.textContent).toBe('That is not the code. 1 more try, then it needs a new one')
    button('Confirm')!.click()
    await flush()
    expect(box.querySelector('em')!.textContent).toBe('That code is no longer good. Run the command again for a new one')
    type(code(), 'ABCD-EFGH')
    button('Confirm')!.click()
    await flush()
    const change = { target: 'all', set: [{ path: 'server.port', value: 7481 }], unset: [] }
    expect(changeSettings.mock.calls.map(([sent]) => sent)).toEqual(
      [null, 'wrong', 'wrong', 'wrong', 'ABCD-EFGH'].map((confirmation) => ({ ...change, confirmation })))
    expect([box.hidden, status()]).toEqual([true, '1 change saved, for every project'])
  })

  it('ask again when what waits for its code is changed, and say when there are several', async () => {
    const view = settingsView({ settings: [entry('server.port', { sensitive: true }), entry('server.host', { sensitive: true })] })
    const changeSettings = vi.fn().mockRejectedValueOnce(coded(null)).mockRejectedValueOnce(coded(null))
    const { go, control, button, $, type } = await opened({ settings: vi.fn(async () => view), changeSettings })
    go('Server')
    control('server.port').click()
    control('server.host').click()
    button('Save')!.click()
    await flush()
    const box = $('.smv-settings-code')
    expect(box.querySelector('strong')!.textContent).toBe('These need you at the terminal')
    type(box.querySelector('input')!, 'no')
    button('Confirm')!.click()
    await flush()
    expect(box.querySelector('em')!.textContent).toBe('That is not the code')
    control('server.host').click()
    expect([box.hidden, button('Save')!.disabled]).toEqual([true, false])
  })

  it('copy the terminal’s command, or say that they could not', async () => {
    const writeText = vi.fn().mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error('no'))
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    const { go, control, type, button, $, status } = await opened({ changeSettings: vi.fn().mockRejectedValue(coded(5)) })
    go('Server')
    type(control('server.port'), '7481')
    button('Save')!.click()
    await flush()
    $('.smv-settings-command').click()
    await flush()
    expect([writeText.mock.calls, status()]).toEqual([[['sim-mirror settings confirm']], 'Copied'])
    $('.smv-settings-command').click()
    await flush()
    expect(status()).toBe('It could not be copied. Select it, or type it.')
  })

  it('can only be read where a page may not change them, and say how to open ones it may', async () => {
    const view = settingsView({ access: 'read', notice: 'You can read them.' })
    const { $, $$, go } = await opened({ settings: vi.fn(async () => view) })
    go('Picture')
    expect([$('header p').textContent, $('footer').hidden, $$('.smv-setting-fixed').map((one) => one.textContent)]).toEqual([
      'You can read them.', true, ['30 pictures/s', 'By itself', '60']])
    const silent = await opened({ settings: vi.fn(async () => ({ ...view, notice: null })) })
    expect(silent.$('header p').hidden).toBe(true)
  })

  it('stand as shapes while they are read, and keep the pages when they are read again', async () => {
    const slow = deferred<SettingsView>()
    const settings = vi.fn().mockReturnValueOnce(slow.promise).mockReturnValueOnce(new Promise(() => undefined))
    const rig = setup({ settings })
    void rig.settings.toggle()
    const body = rig.$('.smv-settings-body')
    expect([body.getAttribute('aria-busy'), rig.$$('.smv-setting').length, rig.$('footer').hidden, rig.$$('.smv-settings-pages i').length]).toEqual([
      'true', 8, true, 8])
    expect([rig.$('h2').textContent, document.activeElement]).toEqual(['Settings', rig.$('.smv-settings-find input')])
    rig.key(rig.$('[role="tablist"]'), 'End')
    slow.resolve(settingsView())
    await flush()
    expect([body.getAttribute('aria-busy'), rig.selected(), rig.$('footer').hidden]).toEqual(['false', 'Most used', false])
    rig.$<HTMLElement>('header .smv-icon').click()
    expect([rig.settings.isOpen, document.activeElement]).toEqual([false, rig.toggle])
    void rig.settings.toggle()
    expect([rig.tabs().length, rig.paths(), body.getAttribute('aria-busy')]).toEqual([4, ['stream.fps'], 'true'])
  })

  it('say when they could not be read, and try again', async () => {
    const settings = vi.fn()
      .mockRejectedValueOnce(new Error('Failed to fetch'))
      .mockRejectedValueOnce(new TransportError('Off for this project.', 403))
      .mockResolvedValueOnce(settingsView())
    const { $, button, selected } = await opened({ settings })
    expect($('.smv-settings-none p').textContent).toBe('SimMirror did not answer. Your settings are as they were.')
    expect([$('.smv-settings-none strong').textContent, $('footer').hidden, document.activeElement]).toEqual([
      'They could not be read', true, button('Try again')])
    button('Try again')!.click()
    await flush()
    expect($('.smv-settings-none p').textContent).toBe('Off for this project.')
    button('Try again')!.click()
    await flush()
    expect(selected()).toBe('Most used')
  })

  it('draw nothing of an answer that comes after they were closed', async () => {
    const slow = deferred<SettingsView>()
    const closing = setup({ settings: vi.fn(() => slow.promise) })
    const loading = closing.settings.toggle()
    await closing.settings.toggle()
    slow.resolve(settingsView())
    await loading
    expect([closing.settings.isOpen, closing.panel.children.length]).toEqual([false, 0])
    const saved = deferred<SettingsView>()
    const failed = deferred<SettingsView>()
    const rig = await opened({ changeSettings: vi.fn().mockReturnValueOnce(saved.promise).mockReturnValueOnce(failed.promise) })
    rig.type(rig.control('stream.fps'), '12')
    rig.button('Save')!.click()
    rig.settings.close()
    saved.resolve(await keeping()({ target: 'scope', set: [{ path: 'stream.fps', value: 12 }], unset: [], confirmation: null }))
    await flush()
    expect(rig.panel.children.length).toBe(0)
    await rig.settings.toggle()
    await flush()
    rig.type(rig.control('stream.fps'), '13')
    rig.button('Save')!.click()
    rig.settings.close()
    failed.reject(new Error('refused'))
    await flush()
    expect(rig.panel.children.length).toBe(0)
    // It was being saved: that it was not would be a guess.
    expect(rig.tell).not.toHaveBeenCalled()
  })

  it('keep what was changed when they are closed, say that nothing was saved, and forget what the server has by then', async () => {
    let value = 30
    const settings = vi.fn(async () => {
      const view = settingsView()
      view.settings[1].value = value
      return { ...view, settings: value === 12 ? view.settings : view.settings.slice(0, 4) }
    })
    const { control, type, status, tell, settings: panel, find } = await opened({ settings })
    type(control('stream.fps'), '12')
    find('fps')
    panel.close()
    expect(tell).toHaveBeenCalledExactlyOnceWith('Closed. Nothing was saved.')
    await panel.toggle()
    expect([control('stream.fps').value, status()]).toEqual(['12 pictures/s', '1 change'])
    panel.close()
    value = 12
    await panel.toggle()
    expect(status()).toBe('No changes')
    panel.close()
    expect(tell).toHaveBeenCalledTimes(2)
  })

  it('close on Escape, which closes an open menu first, and by a press beside them', async () => {
    const rig = await opened()
    rig.$<HTMLElement>('footer .smv-choice').click()
    expect(rig.$('[role="menu"]').hidden).toBe(false)
    rig.key(document.activeElement!, 'Escape')
    expect([rig.$('[role="menu"]').hidden, rig.settings.isOpen, document.activeElement]).toEqual([true, true, rig.$('footer .smv-choice')])
    rig.key(document.activeElement!, 'Escape')
    expect([rig.settings.isOpen, document.activeElement, rig.layers.open]).toEqual([false, rig.toggle, false])
    await rig.settings.toggle()
    rig.$('.smv-settings-box').click()
    rig.$('[role="menu"]').click()
    expect(rig.settings.isOpen).toBe(true)
    rig.panel.click()
    expect(rig.settings.isOpen).toBe(false)
    await rig.settings.toggle()
    rig.$<HTMLElement>('footer .smv-choice').click()
    rig.settings.destroy()
    expect(rig.layers.open).toBe(false)
  })

  it('keep the keyboard in them', async () => {
    const { $, key, tabs, type, control } = await opened()
    type(control('stream.fps'), '12')
    const first = $('.smv-settings-find input')
    const last = $<HTMLElement>('footer .smv-btn[data-look="main"]')
    last.focus()
    expect([key(last, 'Tab').defaultPrevented, document.activeElement]).toEqual([true, first])
    expect([key(first, 'Tab', { shiftKey: true }).defaultPrevented, document.activeElement]).toEqual([true, last])
    expect(key(tabs()[0], 'Tab').defaultPrevented).toBe(false)
    expect(key(tabs()[0], 'x').defaultPrevented).toBe(false)
  })

  it('are an empty page, not a failure, for a server with no sections', async () => {
    const { tabs, $, find } = await opened({ settings: vi.fn(async () => settingsView({ sections: [], settings: [] })) })
    expect([tabs(), $('h2').textContent]).toEqual([[], 'Settings'])
    find('x')
    expect($('h2').textContent).toBe('0 settings found')
  })
})
