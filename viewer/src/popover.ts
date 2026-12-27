// SPDX-License-Identifier: Apache-2.0
/**
 * A menu or panel that opens over the screen: shown and hidden with its toggle's `aria-expanded`, and closed by Escape
 * or -- unless told otherwise -- by a press anywhere outside it. A menu is also closed by Tab and walked with the arrow
 * keys, Home, End and the first letter of a row; a dialog (`menu: false`) leaves those keys to its own fields.
 *
 * A menu stands at the button that opened it: under it, or above it from the lower half of the view, with the left edges
 * equal -- the right ones where it would otherwise leave the view, which it never does. On a phone it is a sheet at the
 * foot of the view, as a dialog is there, and is drawn down to close it (`sheet.ts`).
 *
 * While any one is open its `Layers` say so, and the screen's input holds back (`viewer-input.ts`): a key typed into an
 * open menu, or the press that closes it, is the person talking to the menu, not to the device. Escape is heard in the
 * capture phase on the viewer's root, before the screen's own handler, which keeps every key it sees from the page.
 */

import { createSheet } from './sheet'

/** Why an open popover closed. Escape, and a row chosen, give focus back to the button that opened it; the others leave it
 * where the person put it. */
export type DismissReason = 'escape' | 'chosen' | 'outside' | 'tab' | 'toggle' | 'api'

/** What is open over the screen right now. */
export interface Layers {
  readonly open: boolean
  /** The one opened last, over the others: what Escape closes first. */
  readonly top: object | null
  add(layer: object): void
  remove(layer: object): void
}

export function createLayers(): Layers {
  const layers = new Set<object>()
  return {
    get open() {
      return layers.size > 0
    },
    get top() {
      return [...layers].pop() ?? null
    },
    add: (layer) => void layers.add(layer),
    remove: (layer) => void layers.delete(layer),
  }
}

/** Between a menu and its button, and between a menu and the edge of the view. */
const GAP = 6
const EDGE = 8

/** Stand a menu at its button, inside the view. */
export function placeAt(root: HTMLElement, button: HTMLElement, panel: HTMLElement): void {
  // On a phone a menu is a sheet at the foot of the view, wherever its button is.
  if (root.dataset.room === 'phone') return panel.removeAttribute('style')
  const room = root.getBoundingClientRect()
  const by = button.getBoundingClientRect()
  const up = by.top - room.top > room.height * 0.52
  const left = by.left - room.left
  const width = panel.offsetWidth
  const inside = Math.max(EDGE, Math.min(left, room.width - width - EDGE))
  const free = up ? by.top - room.top : room.bottom - by.bottom
  panel.style.left = `${Math.round(inside)}px`
  panel.style.top = up ? 'auto' : `${Math.round(by.bottom - room.top + GAP)}px`
  panel.style.bottom = up ? `${Math.round(room.bottom - by.top + GAP)}px` : 'auto'
  panel.style.maxHeight = `${Math.max(0, Math.round(free - GAP - EDGE))}px`
  panel.toggleAttribute('data-up', up)
}

export interface PopoverOptions {
  /** The viewer's root: keys anywhere inside it reach an open popover first. */
  root: HTMLElement
  toggle: HTMLElement
  panel: HTMLElement
  layers: Layers
  /** Which of the panel's elements the arrow keys walk. */
  items?: string
  /** A menu, whose rows the arrow keys walk and which Tab closes; true when absent. */
  menu?: boolean
  /** Closed by a press outside it; true when absent. A dialog holding a half-made change is not. */
  outside?: boolean
  onClose?(reason: DismissReason): void
}

export interface Popover {
  readonly isOpen: boolean
  /** Open it, at its toggle -- or at `from`, another button that leads here, which then gets focus back. */
  open(from?: HTMLElement): void
  /** Stand it where it belongs again, after its rows changed. */
  place(): void
  close(reason?: DismissReason): void
  /** Focus an item: the checked one, else the first, or the first or last. Nothing when there is none. */
  focusItem(which: 'checked' | 'first' | 'last'): void
  destroy(): void
}

const MENU_ITEMS = '[role^="menuitem"]'

export function createPopover(
  { root, toggle, panel, layers, items = MENU_ITEMS, menu = true, outside = true, onClose }: PopoverOptions,
): Popover {
  const doc = root.ownerDocument
  let isOpen = false
  let from = toggle

  const itemsIn = () => [...panel.querySelectorAll<HTMLElement>(items)].filter((item) => !item.hidden)

  /** The element that has focus, looking into the shadow root the viewer may live in. */
  function focused(): Element | null {
    const node = root.getRootNode() as Document | ShadowRoot
    return node.activeElement
  }

  function focusItem(which: 'checked' | 'first' | 'last'): void {
    const found = itemsIn()
    const item = which === 'last'
      ? found[found.length - 1]
      : (which === 'checked' && found.find((candidate) => candidate.getAttribute('aria-checked') === 'true')) || found[0]
    item?.focus()
  }

  function step(by: 1 | -1): void {
    const found = itemsIn()
    if (!found.length) return
    const at = found.indexOf(focused() as HTMLElement)
    const next = at < 0 ? (by > 0 ? 0 : found.length - 1) : (at + by + found.length) % found.length
    found[next].focus()
  }

  /** Walk to the next row that begins with this letter. */
  function jump(letter: string): boolean {
    const found = itemsIn()
    const at = found.indexOf(focused() as HTMLElement)
    const next = [...found.slice(at + 1), ...found.slice(0, at + 1)]
      .find((item) => item.textContent!.trim().toLowerCase().startsWith(letter.toLowerCase()))
    next?.focus()
    return next !== undefined
  }

  const place = () => {
    if (isOpen && menu) placeAt(root, from, panel)
  }

  function open(button: HTMLElement = toggle): void {
    if (isOpen) return
    isOpen = true
    from = button
    panel.hidden = false
    from.setAttribute('aria-expanded', 'true')
    layers.add(popover)
    place()
  }

  function close(reason: DismissReason = 'api'): void {
    if (!isOpen) return
    isOpen = false
    panel.hidden = true
    from.setAttribute('aria-expanded', 'false')
    layers.remove(popover)
    if (reason === 'escape' || reason === 'chosen') from.focus()
    onClose?.(reason)
  }

  function onKey(event: KeyboardEvent): void {
    // A menu opened from a dialog has the keys to itself, and Escape closes it alone.
    if (!isOpen || layers.top !== popover) return
    const moves: Record<string, () => void> = {
      ArrowDown: () => step(1), ArrowUp: () => step(-1), Home: () => focusItem('first'), End: () => focusItem('last'),
    }
    if (event.key === 'Escape') {
      event.preventDefault()
      event.stopImmediatePropagation()
      close('escape')
    } else if (!menu) {
      return
    } else if (event.key === 'Tab') {
      // Only when moving on from the menu itself: closed from the screen, the screen would hear the Tab once it had.
      const target = event.target as Node
      if (panel.contains(target) || from.contains(target)) close('tab')
    } else if (moves[event.key]) {
      event.preventDefault()
      event.stopPropagation()
      moves[event.key]()
    } else if (event.key.length === 1 && event.key !== ' ' && !event.metaKey && !event.ctrlKey && !event.altKey
        && panel.contains(event.target as Node) && jump(event.key)) {
      event.preventDefault()
      event.stopPropagation()
    }
  }

  /** In the bubble phase, so the screen hears the press first -- and, holding back while a popover is open, ignores it. */
  function onPress(event: Event): void {
    if (!isOpen || !outside) return
    const path = event.composedPath()
    if (!path.includes(panel) && !path.includes(toggle) && !path.includes(from)) close('outside')
  }

  const sheet = createSheet({ root, panel, close: () => close('escape') })
  root.addEventListener('keydown', onKey, true)
  doc.addEventListener('pointerdown', onPress)
  doc.defaultView?.addEventListener('resize', place)

  const popover: Popover = {
    get isOpen() {
      return isOpen
    },
    open,
    place,
    close,
    focusItem,
    destroy() {
      sheet.destroy()
      root.removeEventListener('keydown', onKey, true)
      doc.removeEventListener('pointerdown', onPress)
      doc.defaultView?.removeEventListener('resize', place)
      layers.remove(popover)
    },
  }
  return popover
}
