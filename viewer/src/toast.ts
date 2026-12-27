// SPDX-License-Identifier: Apache-2.0
/**
 * A few words over the foot of the view that something is done, with at most one way on -- to look at it, or to take it
 * back. It goes by itself, and the next takes its place; one that takes something back `stays` for as long as that can be
 * done, whatever is said meanwhile, and several stand over each other. What has to be read, or stays so, is a note
 * (`note.ts`).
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
  /** It stands its whole time, and another beside it. */
  stays?: boolean
}

export interface Toast {
  tell(what: Told): void
  /** Put away what was said last. What stays, stays. */
  hide(): void
  destroy(): void
}

interface Pill {
  show(what: Told): void
  hide(): void
}

export function createToast(root: HTMLElement, icon: IconRenderer): Toast {
  const all = document.createElement('div')
  all.className = 'smv-toasts'
  all.setAttribute('role', 'status')
  root.append(all)
  const staying = new Set<Pill>()

  function pill(onHidden?: () => void): Pill {
    const el = document.createElement('div')
    el.className = 'smv-toast'
    el.hidden = true
    all.append(el)
    let way: Told['way']
    let timer = 0

    function hide(): void {
      window.clearTimeout(timer)
      way = undefined
      el.hidden = true
      el.innerHTML = ''
      if (!onHidden) return
      el.remove()
      onHidden()
    }

    el.addEventListener('click', (event) => {
      if (!(event.target as HTMLElement).closest('button')) return
      const press = way?.press
      hide()
      press?.()
    })

    return {
      show({ title, icon: name = 'done', tone, way: next, forMs = STANDS_MS }) {
        way = next
        el.dataset.tone = tone ?? ''
        el.innerHTML = `${icon(name)}<span>${escapeHTML(title)}</span>${next ? `<button type="button">${escapeHTML(next.label)}</button>` : ''}`
        el.hidden = false
        timer = window.setTimeout(hide, forMs)
      },
      hide,
    }
  }

  const passing = pill()

  return {
    tell(what) {
      passing.hide()
      if (!what.stays) return passing.show(what)
      const stays = pill(() => staying.delete(stays))
      staying.add(stays)
      stays.show(what)
    },
    hide: passing.hide,
    destroy() {
      passing.hide()
      for (const each of staying) each.hide()
      all.remove()
    },
  }
}
