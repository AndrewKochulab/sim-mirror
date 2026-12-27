// SPDX-License-Identifier: Apache-2.0
import { afterEach, describe, expect, it, vi } from 'vitest'

import { entry, older, settingsView } from '../test-support/settings'
import { lucideSvg } from './icons'
import type { SettingEntry, SettingValue } from './protocol.generated'
import { renderField, stepOf, type Choices, type FieldOptions } from './settings-fields'

function drawn(of: SettingEntry, more: Partial<FieldOptions> = {}) {
  const heard: SettingValue[] = []
  const choose = vi.fn<(button: HTMLElement, choices: Choices) => void>()
  const onReset = vi.fn()
  const field = renderField(of, {
    editable: true, value: of.value, icon: lucideSvg, onInput: (value) => heard.push(value), onReset, choose, ...more,
  })
  document.body.replaceChildren(field.el)
  const $ = <T extends HTMLElement>(selector: string) => field.el.querySelector<T>(selector)!
  const input = <T extends HTMLElement = HTMLInputElement>() => $<T>('[id][aria-describedby]')
  const type = (text: string) => {
    const control = input<HTMLInputElement>()
    control.value = text
    control.dispatchEvent(new Event('input', { bubbles: true }))
  }
  return { field, heard, choose, onReset, $, input, type, el: field.el }
}

const text = (more: object = {}) =>
  ({ kind: 'text', format: 'name', max_length: 100, required: false, example: 'iPhone 17 Pro', suggestions: null, ...more }) as SettingEntry['rule']

afterEach(() => document.body.replaceChildren())

describe('a setting', () => {
  it('says what it is in plain words, what helps, and its name in the file, and names its control by them', () => {
    const { el, $, input } = drawn(entry('agent.observe', { said: 'Only look, never change', hint: 'Refuses Delete' }))
    expect([$('strong').textContent, $('i').textContent, $('code').textContent]).toEqual([
      'Only look, never change', 'Refuses Delete', 'agent.observe'])
    expect($('code').title).toBe('What agent.observe does.')
    expect(document.getElementById(input().getAttribute('aria-labelledby')!)!.textContent).toBe('Only look, never change')
    expect(document.getElementById(input().getAttribute('aria-describedby')!)!.textContent).toBe('Refuses Delete')
    expect($<HTMLLabelElement>('label').htmlFor).toBe(input().id)
    expect([el.dataset.smvSetting, el.hasAttribute('data-changed'), $('i').hidden]).toEqual(['agent.observe', false, false])
    expect(drawn(entry('agent.observe')).$('i').hidden).toBe(true)
  })

  it('goes by its name, with what it does under it, from an older server', () => {
    const [, fps] = older(settingsView()).settings
    const { $, input, el } = drawn(fps)
    expect([$('strong').textContent, $('i').textContent, $('code')]).toEqual(['stream.fps', 'What stream.fps does.', null])
    expect([input().value, $('.smv-link').getAttribute('aria-label')]).toEqual(['30', 'Reset stream.fps'])
    const choice = drawn(older(settingsView()).settings[2])
    expect(choice.input().textContent).toBe('auto')
    expect(el.hasAttribute('data-changed')).toBe(true)
  })

  it('is a switch for true or false', () => {
    const { input, heard, el } = drawn(entry('agent.cursor'))
    expect([input().getAttribute('role'), input().getAttribute('aria-checked')]).toEqual(['switch', 'true'])
    input().click()
    expect([input().getAttribute('aria-checked'), el.hasAttribute('data-changed')]).toEqual(['false', true])
    input().click()
    expect([heard, el.hasAttribute('data-changed')]).toEqual([[false, true], false])
  })

  it('walks a number within its bounds, says what it counts, and takes one typed', () => {
    const { input, heard, $, el, type } = drawn(entry('stream.fps', {
      rule: { kind: 'whole', low: 5, high: 60 }, value: 59, unit: 'pictures a second', said: 'Pictures',
    }))
    const [less, more] = el.querySelectorAll<HTMLButtonElement>('.smv-number button')
    expect([input().value, less.getAttribute('aria-label'), more.getAttribute('aria-label')]).toEqual([
      '59 pictures/s', 'Less: Pictures', 'More: Pictures'])
    more.click()
    expect([input().value, more.disabled, less.disabled]).toEqual(['60 pictures/s', true, false])
    less.click()
    input().focus()
    expect([input().value, $('.smv-number-value').dataset.said]).toEqual(['59', '59'])
    const key = (name: string) => {
      const event = new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true })
      input().dispatchEvent(event)
      return event.defaultPrevented
    }
    expect([key('ArrowUp'), key('ArrowDown'), key('ArrowDown'), key('5')]).toEqual([true, true, true, false])
    type('5')
    // What is no number is sent as it is: the server says what is wrong with it.
    type(' fast ')
    less.click()
    input().blur()
    expect(heard).toEqual([60, 59, 60, 59, 58, 5, 'fast', 58])
    expect(input().value).toBe('58 pictures/s')
    input().focus()
    type('-3')
    input().blur()
    expect([input().value, less.disabled]).toEqual(['-3 pictures/s', true])
    input().focus()
    type('many')
    input().blur()
    expect(input().value).toBe('many')
  })

  it('goes further with each press the larger the range is', () => {
    expect([stepOf(5, 60), stepOf(3, 120), stepOf(320, 1600), stepOf(500, 30000)]).toEqual([1, 5, 50, 500])
  })

  it('offers a choice by what its values are called', () => {
    const { input, choose, heard } = drawn(settingsView().settings[2])
    expect([input().textContent, input().getAttribute('aria-label')]).toEqual(['By itself', 'The encoding: By itself'])
    input().click()
    const [button, { title, rows }] = choose.mock.calls[0]
    expect([button, title]).toEqual([input(), 'The encoding'])
    expect(rows.map(({ label, checked }) => [label, checked])).toEqual([['By itself', true], ['Single pictures', false], ['h264', false]])
    rows[1].pick()
    expect([heard, input().textContent, input().getAttribute('aria-label')]).toEqual([
      ['jpeg'], 'Single pictures', 'The encoding: Single pictures'])
  })

  it('offers what is there to pick from, and any other to type', () => {
    const { choose, input, heard, type, el } = drawn(entry('connectors.preferred', {
      rule: text({ required: true, suggestions: ['auto', 'native'] }), value: 'mine', names: [{ value: 'auto', said: 'By itself' }],
    }))
    input().click()
    const { rows } = choose.mock.calls[0][1]
    expect(rows.map(({ label }) => label)).toEqual(['By itself', 'native', 'mine', 'Another one'])
    rows[3].pick()
    expect([input().tagName, document.activeElement, el.hasAttribute('data-wide'), heard]).toEqual(['INPUT', input(), true, []])
    type(' my-android ')
    expect(heard).toEqual(['my-android'])
    expect(drawn(entry('x', { rule: text({ suggestions: [] }), value: '' })).input().tagName).toBe('INPUT')
  })

  it('takes one line of text, and websites one on each line', () => {
    const line = drawn(entry('device.type', { rule: text(), value: '' }))
    expect([line.input().placeholder, line.input().maxLength, line.el.hasAttribute('data-wide')]).toEqual(['Empty', 100, true])
    line.type('  iPhone Air ')
    expect(line.heard).toEqual(['iPhone Air'])
    const sites = drawn(entry('security.allowed_origins', { rule: { kind: 'origins', max_items: 20 }, value: ['http://a.test'] }))
    const area = sites.input<HTMLTextAreaElement>()
    expect([area.value, area.rows]).toEqual(['http://a.test', 1])
    sites.type('http://a.test\n\n http://b.test, http://c.test ')
    expect([sites.heard, area.rows]).toEqual([[['http://a.test', 'http://b.test', 'http://c.test']], 3])
    expect(drawn(entry('x', { rule: { kind: 'origins', max_items: 1 }, value: 'odd' })).input().value).toBe('')
  })

  it('says when a change begins to count, once there is one', () => {
    const later = { said: 'New', hint: 'Empty takes the newest', effect: 'next_device' as const }
    const { $, input } = drawn(entry('device.x', later))
    expect($('i').textContent).toBe('Empty takes the newest')
    input().click()
    expect($('i').textContent).toBe('Empty takes the newest. On the next device')
    const others = (['live', 'next_connection', 'restart'] as const).map((effect) =>
      drawn(entry('x', { effect }), { value: false }).$('i').textContent)
    expect(others).toEqual(['', 'After it connects again', 'After a restart'])
    expect(drawn(entry('x', { sensitive: true })).$('u').textContent).toBe('needs you at the terminal')
  })

  it('puts back what the file holds, and nothing else', () => {
    const inFile = entry('stream.fps', { origin: { layer: 'file', detail: 'config.toml' } })
    const { $, onReset, el, input } = drawn(inFile)
    expect([$('.smv-link').hidden, el.hasAttribute('data-changed')]).toEqual([false, true])
    $('.smv-link').click()
    expect(onReset).toHaveBeenCalledOnce()
    input().click()
    expect($('.smv-link').hidden).toBe(true)
    expect(drawn(entry('x')).$('.smv-link').hidden).toBe(true)
    expect(drawn(inFile, { editable: false }).$('.smv-link').hidden).toBe(true)
  })

  it('shows its value alone where it cannot be changed', () => {
    const fixed = (of: SettingEntry) => drawn(of, { editable: false }).$('.smv-setting-fixed').textContent
    expect([
      fixed(entry('a')), fixed(entry('a', { value: false })), fixed(entry('a', { value: 15, unit: 'min' })), fixed(entry('a', { value: 3 })),
      fixed(entry('a', { value: '' })), fixed(entry('a', { value: [] })), fixed(entry('a', { value: ['http://a.test', 'http://b.test'] })),
      fixed(settingsView().settings[2]),
    ]).toEqual(['On', 'Off', '15 min', '3', 'Empty', 'Empty', 'http://a.test, http://b.test', 'By itself'])
    const { field, input } = drawn(entry('a'), { editable: false })
    field.focus()
    expect(input()).toBeNull()
  })

  it('says what else sets it, and where to change that', () => {
    const { $ } = drawn(settingsView().settings[3])
    expect([$('i').textContent, $('.smv-setting-fixed').textContent]).toEqual([
      'Set by SIM_MIRROR_STREAM_QUALITY. Change it there', '60'])
    const line = drawn(entry('x', { origin: { layer: 'command_line', detail: null }, locked: 'Set by the command line: change it there.' }))
    expect(line.$('i').textContent).toBe('Set by the command line: change it there.')
  })

  it('shows the server’s problem in place of its help until it is changed, never as markup', () => {
    const { field, $, el, input } = drawn(entry('stream.fps', { hint: 'Help' }))
    field.setError('stream.fps must be a <b>whole</b> number')
    expect([$('em').textContent, $('em').hidden, $('em b'), $('i').hidden]).toEqual(['Must be a <b>whole</b> number', false, null, true])
    expect([el.hasAttribute('data-invalid'), input().getAttribute('aria-invalid')]).toEqual([true, 'true'])
    field.focus()
    expect(document.activeElement).toBe(input())
    input().click()
    expect([$('em').hidden, $('i').hidden, el.hasAttribute('data-invalid')]).toEqual([true, false, false])
    field.setError('no such folder')
    expect($('em').textContent).toBe('No such folder')
    field.setError(null)
    expect($('em').hidden).toBe(true)
  })
})
