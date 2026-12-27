// SPDX-License-Identifier: Apache-2.0
import { afterEach, describe, expect, it } from 'vitest'

import { NOTE } from '../test-support/viewer-harness'
import { createNote } from './note'
import { createPutAway } from './put-away'
import { said } from './reasons'
import { VIEWER_CSS } from './styles'

/** The declarations of the stylesheet's rule for exactly this selector, as one string. */
function rule(selector: string): string {
  const at = VIEWER_CSS.indexOf(`\n${selector} {`)
  expect(at, `${selector} has a rule`).toBeGreaterThanOrEqual(0)
  return VIEWER_CSS.slice(at, VIEWER_CSS.indexOf('}', at))
}

const OFFERED = { settings: false, pick: true, beside: true, terminal: false, mac: false }

describe('the note over the screen', () => {
  afterEach(() => document.body.replaceChildren())

  function made() {
    const el = document.createElement('div')
    el.hidden = true
    document.body.appendChild(el)
    return { el, note: createNote(el, NOTE) }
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
    expect(el.querySelector('p')!.textContent).toBe('<b>not markup</b>')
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

  it('says what is so all the while under what happened, and leaves it once it is put away', () => {
    const el = document.createElement('div')
    document.body.append(el)
    const standing: boolean[] = []
    const putAway = createPutAway()
    const note = createNote(el, { ...NOTE, putAway, onStanding: (shown) => standing.push(shown) })
    const close = () => el.querySelector<HTMLElement>('[data-smv-note-close]')!.click()
    const words = () => [el.hidden, el.querySelector('strong')?.textContent, el.dataset.tone]
    note.stand('A1:looks', said.viewOnly('No helper.', 'connectors', { ...OFFERED, settings: true }))
    expect(words()).toEqual([false, 'You can only look at this one', 'need'])
    const [kept] = el.children
    note.stand('A1:looks', said.viewOnly('No helper.', 'connectors', { ...OFFERED, settings: true }))
    // Said again as it was, it is not drawn again: a button in it may have focus.
    expect(el.children[0]).toBe(kept)
    note.sayText('Kept.')
    expect(words()).toEqual([false, 'Kept.', ''])
    close()
    expect(words()[1]).toBe('You can only look at this one')
    note.stand('browser:h264', said.singlePictures())
    close()
    expect([el.hidden, standing.at(-1), putAway.has('browser:h264')]).toEqual([true, false, true])
    note.stand('browser:h264', said.singlePictures())
    expect(el.hidden).toBe(true)
    // The next page of this browser does not say it again.
    expect(createPutAway().has('browser:h264')).toBe(true)
    note.stand('A1:slow', said.viewOnly('Slow.', 'android', OFFERED))
    expect(el.hidden).toBe(false)
    note.stand('', null)
    expect([el.hidden, standing.at(-1)]).toEqual([true, false])
    // A press on the note itself is no press on its cross.
    note.sayText('Again.')
    el.click()
    expect(el.hidden).toBe(false)
    localStorage.clear()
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
