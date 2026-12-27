// SPDX-License-Identifier: Apache-2.0
/**
 * On a phone what opens over the device is a sheet at the foot of the view (`styles/narrow.css`): a menu, a dialog, the
 * settings. A finger that takes it at its top edge and draws it down closes it, as a phone's own sheets do; let go before
 * it has come far enough, it goes back. What is pressed in it, and what scrolls in it, are not that edge.
 */

/** How far down from its top edge a sheet can be taken. */
const EDGE_PX = 44
/** How much of its own height a sheet is drawn down before it closes ... */
const FAR = 0.3
/** ... unless it was let go this fast, in pixels a millisecond, after at least `FLUNG_PX`. */
const FAST = 0.5
const FLUNG_PX = 24

export interface SheetOptions {
  /** The viewer's root, which says how it is laid out. */
  root: HTMLElement
  /** What opens: the sheet itself (`.smv-sheet`), or what it stands in. */
  panel: HTMLElement
  close(): void
}

export interface Sheet {
  destroy(): void
}

export function createSheet({ root, panel, close }: SheetOptions): Sheet {
  let held: { sheet: HTMLElement; id: number; from: number; at: number; since: number } | null = null

  const letGo = () => {
    held?.sheet.style.removeProperty('transform')
    held?.sheet.removeAttribute('data-held')
    held = null
  }

  function onDown(event: PointerEvent): void {
    const target = event.target as HTMLElement
    const sheet = target.closest<HTMLElement>('.smv-sheet')
    if (held || !sheet || event.button !== 0 || root.dataset.room !== 'phone') return
    if (target.closest('button, a, input, textarea, [role^="menuitem"]')) return
    if (event.clientY - sheet.getBoundingClientRect().top > EDGE_PX) return
    held = { sheet, id: event.pointerId, from: event.clientY, at: event.clientY, since: event.timeStamp }
    sheet.setAttribute('data-held', '')
  }

  function onMove(event: PointerEvent): void {
    if (!held || event.pointerId !== held.id) return
    held.at = event.clientY
    held.sheet.style.transform = `translateY(${Math.max(0, held.at - held.from)}px)`
  }

  function onUp(event: PointerEvent): void {
    if (!held || event.pointerId !== held.id) return
    const { sheet, from, at, since } = held
    const down = at - from
    const speed = down / Math.max(1, event.timeStamp - since)
    const closes = event.type === 'pointerup' && (down > Math.max(FLUNG_PX, sheet.offsetHeight * FAR) || (down > FLUNG_PX && speed > FAST))
    letGo()
    if (closes) close()
  }

  /** The browser would scroll the sheet under the finger that draws it, and take the finger away. */
  const onTouch = (event: Event) => {
    if (held) event.preventDefault()
  }

  const view = root.ownerDocument
  panel.addEventListener('pointerdown', onDown)
  panel.addEventListener('touchmove', onTouch, { passive: false })
  view.addEventListener('pointermove', onMove)
  view.addEventListener('pointerup', onUp)
  view.addEventListener('pointercancel', onUp)
  return {
    destroy() {
      letGo()
      panel.removeEventListener('pointerdown', onDown)
      panel.removeEventListener('touchmove', onTouch)
      view.removeEventListener('pointermove', onMove)
      view.removeEventListener('pointerup', onUp)
      view.removeEventListener('pointercancel', onUp)
    },
  }
}
