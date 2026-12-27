// SPDX-License-Identifier: Apache-2.0
import { afterEach, describe, expect, it } from 'vitest'

import { lucideSvg } from './icons'
import { createNote } from './note'
import { VIEWER_CSS } from './styles'

/** The declarations of the stylesheet's rule for exactly this selector, as one string. */
function rule(selector: string): string {
  const at = VIEWER_CSS.indexOf(`\n${selector} {`)
  expect(at, `${selector} has a rule`).toBeGreaterThanOrEqual(0)
  return VIEWER_CSS.slice(at, VIEWER_CSS.indexOf('}', at))
}

describe('the note over the screen', () => {
  afterEach(() => document.body.replaceChildren())

  function made() {
    const el = document.createElement('div')
    el.hidden = true
    document.body.appendChild(el)
    return { el, note: createNote(el, lucideSvg) }
  }

  it('puts what it says in a body beside its close button, never around it', () => {
    const { el, note } = made()
    note.show('<p>Recorded 0:12.</p><button type="button" class="smv-btn">Save</button>')
    const [body, close] = Array.from(el.children)
    expect(body.className).toBe('smv-note-body')
    expect(body.innerHTML).toBe('<p>Recorded 0:12.</p><button type="button" class="smv-btn">Save</button>')
    expect(close.matches('[data-smv-note-close]')).toBe(true)
    expect(close.getAttribute('aria-label')).toBe('Close')
    expect(el.hidden).toBe(false)
    expect(el.getAttribute('role')).toBe('status')
  })

  it('says plain text as text, and closes with its own button until shown again', () => {
    const { el, note } = made()
    note.sayText('<b>not markup</b>')
    expect(el.querySelector('.smv-note-body p')!.textContent).toBe('<b>not markup</b>')
    el.querySelector<HTMLButtonElement>('[data-smv-note-close]')!.click()
    expect(el.hidden).toBe(true)
    note.sayText('Again.')
    el.querySelector('p')!.click()
    expect(el.hidden).toBe(false)
    note.hide()
    expect(el.hidden).toBe(true)
    note.destroy()
    note.sayText('After.')
    el.querySelector<HTMLButtonElement>('[data-smv-note-close]')!.click()
    expect(el.hidden).toBe(false)
  })

  // The layout itself is checked in a browser (the pull request's screenshots); these pin what makes it hold. The
  // close button used to be placed absolutely over a body as wide as the note: a one-line note left it hanging out of
  // the note's bottom edge, words ran under it, and a path with no break ran out of the note and was cut off.
  it('keeps the close button in the note’s own row, and wraps long words inside the body', () => {
    const close = rule('.smv-note .smv-note-close')
    expect(close).not.toMatch(/position:\s*absolute/)
    expect(rule('.smv-note')).toMatch(/display:\s*flex/)
    const body = rule('.smv-note-body')
    expect(body).toMatch(/min-width:\s*0/)
    expect(body).toMatch(/overflow-wrap:\s*anywhere/)
    expect(body).toMatch(/flex:\s*1 1 auto/)
  })

  it('stays inside the stage however much it says, scrolling its body', () => {
    const note = rule('.smv-note')
    expect(note).toMatch(/max-height:\s*50%/)
    // It stands above the device and takes its room there, so what it says covers nothing.
    expect(note).toMatch(/position:\s*relative/)
    expect(rule('.smv-note-body')).toMatch(/overflow-y:\s*auto/)
  })
})
