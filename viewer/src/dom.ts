// SPDX-License-Identifier: Apache-2.0
/** Elements made with their class and text in one call, for the parts of the viewer that hold a server's own words: text
 * put into an element is never read as markup. */
export function element<K extends keyof HTMLElementTagNameMap>(tag: K, className = '', text?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag)
  if (className) node.className = className
  if (text !== undefined) node.textContent = text
  return node
}

/** A button that does something and submits nothing. */
export function pressable(className: string, text?: string): HTMLButtonElement {
  const node = element('button', className, text)
  node.type = 'button'
  return node
}

/** "1 change", "3 changes". */
export const counted = (n: number, one: string, many = `${one}s`): string => `${n} ${n === 1 ? one : many}`

/** The one a key leads to from the one at `at`, along a row that goes round: the arrows, Home and End. */
export function along<T>(event: KeyboardEvent, all: readonly T[], at: number): T | undefined {
  const to = at < 0 ? undefined : { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: -1 }[event.key]
  if (to === undefined) return undefined
  event.preventDefault()
  return all.at(to % all.length)
}
