// SPDX-License-Identifier: Apache-2.0
/**
 * What stands beside the device: a column where there is room, and else a sheet over the lower part of the view, on a
 * phone one that is drawn down to close it (`sheet.ts`). It has a tab for each place in it. The device goes on beside it,
 * and takes a person's hand as before.
 */
import type { IconName, IconRenderer } from '../icons'
import { createSheet } from '../sheet'

/** One place in it, drawn when its tab is chosen and taken away with it. */
export interface Place {
  id: string
  label: string
  icon: IconName
  draw(into: HTMLElement): Drawn
}

export interface Drawn {
  /** What it shows may have changed. */
  refresh?(): void
  destroy(): void
}

export interface SideOptions {
  root: HTMLElement
  /** The row the device stands in. */
  row: HTMLElement
  icon: IconRenderer
  places: readonly Place[]
  onChange(open: boolean): void
}

export interface Side {
  readonly isOpen: boolean
  open(id?: string): void
  close(): void
  refresh(): void
  destroy(): void
}

export function createSide({ root, row, icon, places, onChange }: SideOptions): Side {
  const el = document.createElement('aside')
  el.className = 'smv-side smv-sheet'
  el.setAttribute('aria-label', 'Beside the device')
  let shown: { place: Place; drawn: Drawn } | null = null

  const tab = ({ id, label, icon: name }: Place, on: boolean) =>
    `<button type="button" role="tab" id="smv-side-${id}" aria-controls="smv-side-page" aria-selected="${on}" tabindex="${on ? 0 : -1}"`
    + ` aria-label="${label}" title="${label}" data-smv-place="${id}">${icon(name)}${on ? `<span>${label}</span>` : ''}</button>`

  function close(): void {
    if (!shown) return
    shown.drawn.destroy()
    shown = null
    el.remove()
    onChange(false)
  }

  function open(id = places[0].id): void {
    if (shown?.place.id === id) return
    const place = places.find((one) => one.id === id) ?? places[0]
    const was = shown !== null
    shown?.drawn.destroy()
    el.innerHTML = `<div class="smv-side-tabs"><div role="tablist" aria-label="Beside the device">${places.map((one) => tab(one, one === place)).join('')}</div>`
      + `<button type="button" class="smv-icon" data-smv-side-close title="Close" aria-label="Close">${icon('close')}</button></div>`
      + `<div class="smv-side-page" id="smv-side-page" role="tabpanel" aria-labelledby="smv-side-${place.id}"></div>`
    if (!was) row.append(el)
    shown = { place, drawn: place.draw(el.querySelector<HTMLElement>('.smv-side-page')!) }
    if (!was) onChange(true)
  }

  const chosen = () => el.querySelector<HTMLElement>('[aria-selected="true"]')!
  el.addEventListener('click', (event) => {
    const target = event.target as HTMLElement
    if (target.closest('[data-smv-side-close]')) return close()
    const to = target.closest<HTMLElement>('[data-smv-place]')
    if (!to) return
    open(to.dataset.smvPlace)
    chosen().focus()
  })
  el.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      event.stopPropagation()
      return close()
    }
    const at = places.findIndex(({ id }) => id === (event.target as HTMLElement).dataset.smvPlace)
    const to = at < 0 ? undefined : { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: places.length - 1 }[event.key]
    if (to === undefined) return
    event.preventDefault()
    open(places[(to + places.length) % places.length].id)
    chosen().focus()
  })
  const sheet = createSheet({ root, panel: el, close })

  return {
    get isOpen() {
      return shown !== null
    },
    open,
    close,
    refresh: () => shown?.drawn.refresh?.(),
    destroy() {
      close()
      sheet.destroy()
    },
  }
}
