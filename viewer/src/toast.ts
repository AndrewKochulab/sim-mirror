// SPDX-License-Identifier: Apache-2.0
/**
 * A few words over the foot of the view that something is done, with at most one way on -- to look at it, or to take it
 * back. It goes by itself; what has to be read, or stays so, is a note (`note.ts`).
 */
import { escapeHTML } from './escape'
import type { IconName, IconRenderer } from './icons'

/** How long it stands. One with a way on that ends stands as long as that. */
const STANDS_MS = 6000

export interface Told {
  title: string
  icon?: IconName
  tone?: 'bad'
  way?: { label: string; press(): void }
  /** How long it stands, when not as long as others. */
  forMs?: number
}

export interface Toast {
  tell(what: Told): void
  hide(): void
  destroy(): void
}

export function createToast(root: HTMLElement, icon: IconRenderer): Toast {
  const el = document.createElement('div')
  el.className = 'smv-toast'
  el.setAttribute('role', 'status')
  el.hidden = true
  root.append(el)
  let way: Told['way']
  let timer = 0

  function hide(): void {
    window.clearTimeout(timer)
    way = undefined
    el.hidden = true
    el.innerHTML = ''
  }

  el.addEventListener('click', (event) => {
    if (!(event.target as HTMLElement).closest('button')) return
    const press = way?.press
    hide()
    press?.()
  })

  return {
    tell({ title, icon: name = 'done', tone, way: next, forMs = STANDS_MS }) {
      hide()
      way = next
      el.dataset.tone = tone ?? ''
      el.innerHTML = `${icon(name)}<span>${escapeHTML(title)}</span>${next ? `<button type="button">${escapeHTML(next.label)}</button>` : ''}`
      el.hidden = false
      timer = window.setTimeout(hide, forMs)
    },
    hide,
    destroy() {
      hide()
      el.remove()
    },
  }
}
