// SPDX-License-Identifier: Apache-2.0
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { CLOCK } from '../test-support/viewer-harness'
import { lucideSvg } from './icons'
import { createToast } from './toast'

beforeEach(() => {
  vi.useFakeTimers(CLOCK)
})
afterEach(() => {
  document.body.innerHTML = ''
  vi.useRealTimers()
})

describe('a few words that something is done', () => {
  it('stand for a while and go by themselves, read out as they come', () => {
    const toast = createToast(document.body, lucideSvg)
    const el = document.querySelector<HTMLElement>('.smv-toast')!
    expect([el.hidden, el.getAttribute('role')]).toEqual([true, 'status'])
    toast.tell({ title: '<b>Copied</b>' })
    expect([el.hidden, el.textContent, el.dataset.tone, el.querySelector('button')]).toEqual([false, '<b>Copied</b>', '', null])
    vi.advanceTimersByTime(5000)
    // The next takes its place, for as long as it is good for.
    toast.tell({ title: 'It is gone already', icon: 'failed', tone: 'bad', forMs: 10_000 })
    vi.advanceTimersByTime(9999)
    expect([el.hidden, el.textContent, el.dataset.tone]).toEqual([false, 'It is gone already', 'bad'])
    vi.advanceTimersByTime(1)
    expect([el.hidden, el.textContent]).toEqual([true, ''])
    toast.destroy()
    expect(document.querySelector('.smv-toast')).toBeNull()
  })

  it('have one way on, which is taken once', () => {
    const toast = createToast(document.body, lucideSvg)
    const el = document.querySelector<HTMLElement>('.smv-toast')!
    const press = vi.fn(() => toast.tell({ title: 'It is back' }))
    toast.tell({ title: 'Deleted', way: { label: 'Undo', press } })
    el.querySelector('span')!.click()
    expect(press).not.toHaveBeenCalled()
    el.querySelector('button')!.click()
    expect(press).toHaveBeenCalledOnce()
    // What the press said stands: it is not put away with what was pressed.
    expect([el.hidden, el.textContent]).toEqual([false, 'It is back'])
    toast.hide()
    expect(el.hidden).toBe(true)
  })
})
