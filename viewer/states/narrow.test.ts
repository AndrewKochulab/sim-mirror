// SPDX-License-Identifier: Apache-2.0
/**
 * Every state on a phone and on an iPad held upright: each button has 44 px to press, and nothing is wider than the page.
 * Nothing is laid out here, so it is the rules that are looked at: what they come to for each element drawn.
 */
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

import { rulesOf, valueOf, weightOf } from '../test-support/cascade'
import { mount, type Mounted } from './mount'
import { StandInSocket } from './stand-in'
import { STATES } from './state'

const PAGES = [['a phone', 375, 'phone'], ['an iPad', 834, 'wide']] as const
const FINGER = 44
/** What the stage and a sheet keep free at each side. */
const BESIDE = 8

let host: HTMLElement
let drawn: Mounted | null = null
let width = 0

beforeAll(() => {
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(() => width)
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
})
beforeEach(() => {
  vi.stubGlobal('WebSocket', StandInSocket)
  host = document.createElement('div')
  document.body.append(host)
})
afterEach(() => {
  drawn?.destroy()
  drawn = null
  host.remove()
  vi.unstubAllGlobals()
})
afterAll(() => {
  vi.restoreAllMocks()
})

const px = (value: string) => (/^\d+(\.\d+)?px$/.test(value) ? parseFloat(value) : 0)
const nameOf = (one: Element) => `${one.tagName.toLowerCase()}.${one.className} “${one.getAttribute('aria-label') ?? one.textContent!.trim()}”`

/** Why a finger has less than 44 px of it; nothing when it has them. */
function short(button: Element, root: Element): string | null {
  const high = Math.max(px(valueOf(button, 'height')), px(valueOf(button, 'min-height')))
  if (high >= FINGER && Math.max(px(valueOf(button, 'width')), px(valueOf(button, 'min-width'))) >= FINGER) return null
  if (button.matches('[role^="menuitem"]')) return high >= FINGER ? null : `is ${high} px high`
  const inset = valueOf(button, 'inset', '::after')
  // As much as is missing on each side, or -- in the foot -- as much on both together.
  const around = /^min\(0px,.*100% - 44px/.test(inset)
  const [, above, below] = /^-(\d+)px min\(0px,.*100% - 44px.*\) -(\d+)px$/.exec(inset) ?? []
  if (!around && high + Number(above ?? 0) + Number(below ?? 0) < FINGER) return `has only “${inset}” round its ${high} px`
  if (valueOf(button, 'position', '::after') !== 'absolute' || valueOf(button, 'content', '::after') === '') return 'has nothing round it'
  if (!['relative', 'absolute'].includes(valueOf(button, 'position'))) return 'is not what stands round it is placed by'
  if (/hidden|clip|auto/.test(valueOf(button, 'overflow'))) return 'hides what stands round it'
  // Nor does a row it stands in hide it.
  for (let row = button.parentElement!; row !== root; row = row.parentElement!) {
    const room = px(valueOf(row, 'height'))
    if (room > 0 && room < FINGER && /hidden|clip|auto/.test(valueOf(row, 'overflow'))) return `is cut by ${nameOf(row)}, ${room} px high`
  }
  return null
}

const WIDE = rulesOf(['width', 'min-width']).filter(({ pseudo }) => pseudo === '')

describe.each(PAGES)('on %s, %i px wide,', (_, page, room) => {
  it.each(STATES.filter((state) => !state.only || state.only.includes('touch')).map((state) => [state.id, state] as const))(
    '%s has 44 px for each button, and nothing wider than the page', async (_id, state) => {
      width = page
      drawn = mount(host, state, { look: 'dark', form: 'touch' })
      await drawn.stands
      const { el } = drawn.view
      expect(el.dataset.room).toBe(room)
      const there = [...el.querySelectorAll('button, a[href]')].filter((one) => !one.closest('[hidden]'))
      expect(there.length).toBeGreaterThan(0)
      expect(there.flatMap((one) => {
        const why = short(one, el)
        return why === null ? [] : [`${nameOf(one)} ${why}`]
      })).toEqual([])
      const large = WIDE.filter(({ style }) => ['width', 'min-width'].some((name) => px(style.getPropertyValue(name)) > page - 2 * BESIDE))
        .flatMap(({ selector }) => [...el.querySelectorAll(selector)])
        .filter((one) => ['width', 'min-width'].some((name) => px(valueOf(one, name)) > page - 2 * BESIDE) && !valueOf(one, 'max-width'))
      expect(large.map(nameOf)).toEqual([])
      // A phone looks and presses: building, installing and testing are done where there is a keyboard.
      const offered = there.filter((one) => !one.matches('[role="tab"]')).map((one) => one.textContent!.trim())
      if (room === 'phone') expect(offered.filter((words) => /^(build|install|run|test)\b/i.test(words))).toEqual([])
    },
  )
})

describe('the rules', () => {
  it('never let two fingers make the page larger: the view only scrolls, and the screen takes them all', () => {
    const view = document.createElement('div')
    view.innerHTML = '<div class="smv" data-touch><canvas class="smv-canvas"></canvas></div>'
    expect(valueOf(view.firstElementChild!, 'touch-action')).toBe('pan-x pan-y')
    expect(valueOf(view.querySelector('canvas')!, 'touch-action')).toBe('none')
    view.firstElementChild!.removeAttribute('data-touch')
    expect(valueOf(view.firstElementChild!, 'touch-action')).toBe('')
  })

  it('write a field 16 px large, or as large as the page around it says', () => {
    const view = document.createElement('div')
    view.innerHTML = '<div class="smv" data-touch><div class="smv-settings"><input><textarea></textarea></div></div>'
    for (const field of view.querySelectorAll('input, textarea')) {
      expect(valueOf(field, 'font-size')).toBe('var(--sim-mirror-font-size, 16px)')
    }
  })

  it('keep as much room for a number as its field takes: both have letters of one size', () => {
    const view = document.createElement('div')
    view.innerHTML = '<div class="smv" data-touch><div class="smv-settings"><span class="smv-number-value"><input></span></div></div>'
    const [box, input] = ['.smv-number-value', 'input'].map((one) => valueOf(view.querySelector(one)!, 'font-size'))
    expect(box).toBe(input)
  })

  it('stand a note’s cross behind its buttons, in their row under the words', () => {
    const view = document.createElement('div')
    view.innerHTML = '<div class="smv" data-room="phone"><div class="smv-note"><p></p><span class="smv-ways"></span>'
      + '<button class="smv-note-close"></button></div></div>'
    const [words, ways, cross] = ['p', '.smv-ways', '.smv-note-close'].map((one) => view.querySelector(one)!)
    expect(valueOf(words, 'flex-basis')).toBe('calc(100% - 40px)')
    expect(['order', 'flex-grow', 'flex-shrink'].map((name) => valueOf(ways, name))).toEqual(['', '0', '1'])
    expect(valueOf(cross, 'align-self')).toBe('center')
    // Without buttons it stands beside the words.
    ways.remove()
    expect(valueOf(words, 'flex-basis')).toBe('0%')
  })

  it('leave only the dots in the bar while the screen shows words', () => {
    const view = document.createElement('div')
    view.innerHTML = '<div class="smv-stage"><div class="smv-say"></div><div class="smv-bar"><div class="smv-group"><i></i></div>'
      + '<div class="smv-group"><i></i></div></div></div>'
    const shown = () => [...view.querySelectorAll('.smv-group')].map((one) => valueOf(one, 'display') !== 'none')
    expect(shown()).toEqual([false, true])
    view.querySelector<HTMLElement>('.smv-say')!.hidden = true
    expect(shown()).toEqual([true, true])
  })

  it('draw a word that is read as a bar as high as its letters, and no words of a field with it', () => {
    const view = document.createElement('div')
    view.innerHTML = '<div class="smv"><div class="smv-settings"><div data-reading><div class="smv-setting"><label></label>'
      + '<input class="smv-text"><span class="smv-number"><b></b></span></div></div></div></div>'
    const [word, field, number, inside] = ['label', '.smv-text', '.smv-number', 'b'].map((one) => view.querySelector(one)!)
    expect(valueOf(word, 'clip-path')).toContain('0.36em')
    expect([field, number].map((one) => valueOf(one, 'clip-path'))).toEqual(['', ''])
    expect(valueOf(field, 'color', '::placeholder')).toBe('transparent')
    expect(valueOf(inside, 'visibility')).toBe('hidden')
  })

  it('draw a phone’s words larger than an app’s own, and a Mac’s as they are', () => {
    const view = document.createElement('div')
    view.innerHTML = '<div data-shape="phone"><div class="smv-say"></div></div><div data-shape="mac"><div class="smv-say"></div></div>'
    expect([...view.querySelectorAll('.smv-say')].map((one) => valueOf(one, '--s').replaceAll(' ', '')))
      .toEqual(['calc(1.26*var(--smv-scale,1))', 'var(--smv-scale,1)'])
  })

  it('are ordered as a browser orders them', () => {
    const order = ['*', 'a', ':where(.b c)', 'a::after', '.b', '.b a', '.b .c', '.b:not(.c, a) d', '.b[c="d"]:is(e, .f:hover)']
    expect(order.map(weightOf)).toEqual([0, 1, 0, 2, 1000, 1001, 2000, 2001, 4000])
  })
})
