// SPDX-License-Identifier: Apache-2.0
/** Keep focus in a dialog: Tab at its last control goes to its first, and back from the first to the last. */
export function keepFocus(dialog: HTMLElement, event: KeyboardEvent): void {
  if (event.key !== 'Tab') return
  const stops = [...dialog.querySelectorAll<HTMLElement>('button, input, textarea, a[href]')]
    .filter((one) => one.tabIndex >= 0 && !(one as HTMLButtonElement).disabled && !one.closest('[hidden], [inert]'))
  const end = event.shiftKey ? stops[0] : stops[stops.length - 1]
  if (event.target !== end) return
  event.preventDefault()
  ;(event.shiftKey ? stops[stops.length - 1] : stops[0]).focus()
}
