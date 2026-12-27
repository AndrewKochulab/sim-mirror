// SPDX-License-Identifier: Apache-2.0
/**
 * A note over the device, while its picture is there: what a person's action did or why not, what an agent wants, or
 * what the device cannot do yet.
 *
 * Something that happened (`say`, `show`) stays until it is put away, or replaced by the next. Under it stands what is so
 * all the while (`stand`): it is there until the server says otherwise, and comes back when what happened is put away --
 * unless a person put it away too, which counts for that key. The note is read out as it changes.
 */
import { escapeHTML } from './escape'
import type { IconRenderer } from './icons'
import { said, type Words } from './reasons'
import { titleMarkup, waysMarkup } from './words-markup'

/** What a person put away, by the key it stood under. */
export interface PutAway {
  has(key: string): boolean
  add(key: string): void
}

export interface Note {
  /** Show markup the caller made safe, with a cross. */
  show(markup: string): void
  say(words: Words): void
  /** The same for a sentence. */
  sayText(text: string): void
  /** What is so all the while; null when nothing is. */
  stand(key: string, words: Words | null): void
  hide(): void
  destroy(): void
}

export interface NoteOptions {
  icon: IconRenderer
  putAway: PutAway
  /** Told when what stands all the while is put away, or is there again. */
  onStanding?(shown: boolean): void
}

export function createNote(el: HTMLElement, { icon, putAway, onStanding }: NoteOptions): Note {
  let passing: { markup: string; tone: string } | null = null
  let standing: { key: string; markup: string; tone: string } | null = null
  let drawn = ''
  el.setAttribute('role', 'status')

  const cross = `<button type="button" class="smv-icon smv-note-close" data-smv-note-close title="Close" aria-label="Close">${icon('close')}</button>`

  const drawingOf = (words: Words) => ({
    tone: words.tone ?? '',
    markup: `${icon(words.icon)}<p>${titleMarkup(words)}${words.more ? `<span>${escapeHTML(words.more)}</span>` : ''}</p>`
      + `${waysMarkup(words)}${words.closes ? cross : ''}`,
  })

  function paint(): void {
    const stands = standing && !putAway.has(standing.key) ? standing : null
    const shown = passing ?? stands
    const markup = shown?.markup ?? ''
    el.hidden = shown === null
    el.dataset.tone = shown?.tone ?? ''
    // Drawn again only when it says something else: a button in it may have focus.
    if (markup !== drawn) el.innerHTML = drawn = markup
    onStanding?.(stands !== null)
  }

  function pass(next: typeof passing): void {
    passing = next
    // The same words said again are read out again.
    drawn = ''
    paint()
  }

  const say = (words: Words) => pass(drawingOf(words))

  const onClick = (event: Event) => {
    if (!(event.target as HTMLElement).closest('[data-smv-note-close]')) return
    if (passing) return pass(null)
    putAway.add(standing!.key)
    paint()
  }
  el.addEventListener('click', onClick)

  return {
    show: (markup) => pass({ markup: `<div class="smv-note-body">${markup}</div>${cross}`, tone: '' }),
    say,
    sayText: (text) => say(said.plainly(text)),
    stand(key, words) {
      standing = words && { key, ...drawingOf(words) }
      paint()
    },
    hide: () => pass(null),
    destroy: () => el.removeEventListener('click', onClick),
  }
}
