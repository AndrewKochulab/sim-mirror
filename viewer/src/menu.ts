// SPDX-License-Identifier: Apache-2.0
/**
 * A menu's rows, as every menu of the viewer writes them: an icon, what the row does, and under it what that means.
 * How a menu opens, where it stands and how the keyboard walks it is `popover.ts`.
 */
import { escapeHTML } from './escape'
import type { IconName, IconRenderer } from './icons'

export interface Row {
  label: string
  /** What it means, small under the label. */
  detail?: string
  icon?: IconName
  /** For one of several, or a switch: whether it is the one, or on. */
  checked?: boolean
  /** A switch rather than one of several. */
  toggle?: boolean
  /** It cannot be chosen now; it is still walked and read, with its detail saying why. */
  off?: boolean
  /** It takes something away. */
  bad?: boolean
  /** A page it opens beside this one, in place of anything the viewer hears. */
  href?: string
  /** What the viewer hears of it: `{ smv: 'shutdown' }` is `data-smv="shutdown"`. */
  data: Readonly<Record<string, string>>
}

const kebab = (name: string) => name.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`)

/** What the viewer hears of a button, as its attributes. */
export const dataMarkup = (data: Readonly<Record<string, string>>): string =>
  Object.entries(data).map(([name, value]) => ` data-${kebab(name)}="${escapeHTML(value)}"`).join('')

export function rowMarkup(row: Row, icon: IconRenderer): string {
  const role = row.checked === undefined ? 'menuitem' : row.toggle ? 'menuitemcheckbox' : 'menuitemradio'
  const tag = row.href === undefined
    ? 'button type="button"' : `a href="${escapeHTML(row.href)}" target="_blank" rel="noopener"`
  return `<${tag} role="${role}"${row.checked === undefined ? '' : ` aria-checked="${row.checked}"`}`
    + `${row.off ? ' aria-disabled="true"' : ''}${row.bad ? ' data-tone="bad"' : ''}${dataMarkup(row.data)}>`
    + `${row.icon ? icon(row.icon) : ''}<strong>${escapeHTML(row.label)}</strong>`
    + `${row.detail ? `<span>${escapeHTML(row.detail)}</span>` : ''}</${row.href === undefined ? 'button' : 'a'}>`
}

/** What the rows under it are. */
export const headMarkup = (text: string): string =>
  `<p class="smv-menu-head" role="presentation">${escapeHTML(text)}</p>`

export const LINE = '<hr class="smv-menu-line">'

/** Groups of rows with a line between them; a group with none is not there. */
export function groupsMarkup(groups: ReadonlyArray<readonly Row[]>, icon: IconRenderer): string {
  return groups.filter((rows) => rows.length)
    .map((rows) => rows.map((row) => rowMarkup(row, icon)).join('')).join(LINE)
}
