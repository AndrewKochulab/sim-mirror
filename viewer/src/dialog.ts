// SPDX-License-Identifier: Apache-2.0
/**
 * A dialog over the view: what it is about, what helps to decide, its own content, and at most two ways on. It is closed
 * with Escape, its cross or a press beside it (`popover.ts`), keeps focus inside, and on a phone comes up from the foot.
 */
import { escapeHTML } from './escape'
import type { IconRenderer } from './icons'
import { keepFocus } from './keep-focus'
import { createPopover, type Layers } from './popover'

export interface DialogButton {
  label: string
  main?: boolean
  /** It takes something away. */
  bad?: boolean
  /** It is under way: it cannot be pressed again. */
  off?: boolean
  /** What it does; it closes the dialog when absent. */
  press?(): void
}

export interface DialogContent {
  title: string
  help?: string
  /** Markup the caller made safe. */
  body?: string
  buttons: readonly DialogButton[]
  /** It has something to look at, which needs the room. */
  wide?: boolean
}

export interface DialogOptions {
  root: HTMLElement
  icon: IconRenderer
  layers: Layers
  onClose?(): void
}

export interface Dialog {
  readonly isOpen: boolean
  /** What it is drawn in, for whoever listens to its content. */
  readonly panel: HTMLElement
  /** Open it from a button, which gets focus back. */
  open(from: HTMLElement, content: DialogContent): void
  /** Say something else in it; nothing while it is closed. */
  draw(content: DialogContent): void
  close(): void
  destroy(): void
}

let count = 0

export function createDialog({ root, icon, layers, onClose }: DialogOptions): Dialog {
  const panel = document.createElement('div')
  const id = `smv-dialog-${++count}`
  panel.className = 'smv-dialog'
  panel.hidden = true
  panel.setAttribute('role', 'dialog')
  panel.setAttribute('aria-modal', 'true')
  panel.setAttribute('aria-labelledby', id)
  root.append(panel)
  let buttons: readonly DialogButton[] = []
  let drawn = ''
  const popover = createPopover({ root, toggle: panel, panel, layers, menu: false, outside: false, onClose })

  function draw({ title, help, body = '', buttons: next, wide }: DialogContent): void {
    if (!popover.isOpen) return
    buttons = next
    const markup = `<div class="smv-dialog-box smv-sheet"${wide ? ' data-wide' : ''}><h2 id="${id}">${escapeHTML(title)}</h2>`
      + `<button type="button" class="smv-icon smv-dialog-cross" data-smv-dialog-close title="Close" aria-label="Close">${icon('close')}</button>`
      + `${help ? `<p>${escapeHTML(help)}</p>` : ''}${body}<div class="smv-dialog-ways">`
      + next.map(({ label, main, bad, off }, at) =>
        `<button type="button" class="smv-btn"${main ? ' data-look="main"' : bad ? ' data-look="bad"' : ''}${off ? ' disabled' : ''} data-smv-way="${at}">${escapeHTML(label)}</button>`)
        .join('') + '</div></div>'
    if (markup === drawn) return
    panel.innerHTML = drawn = markup
    // What had focus was drawn again: keep it here, or Escape is heard nowhere.
    ;(panel.querySelector<HTMLElement>('[data-look="main"]:enabled') ?? panel.querySelector<HTMLElement>('[data-smv-way]:enabled')
      ?? panel.querySelector<HTMLElement>('[data-smv-dialog-close]')!).focus()
  }

  panel.addEventListener('keydown', (event) => keepFocus(panel, event))
  panel.addEventListener('click', (event) => {
    const target = event.target as HTMLElement
    if (target === panel || target.closest('[data-smv-dialog-close]')) return popover.close('chosen')
    const way = target.closest<HTMLElement>('[data-smv-way]')
    if (!way) return
    const { press } = buttons[Number(way.dataset.smvWay)]
    if (press) press()
    else popover.close('chosen')
  })

  return {
    panel,
    get isOpen() {
      return popover.isOpen
    },
    open(from, content) {
      popover.open(from)
      drawn = ''
      draw(content)
    },
    draw,
    close: () => popover.close('chosen'),
    destroy() {
      popover.destroy()
      panel.remove()
    },
  }
}
