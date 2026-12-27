// SPDX-License-Identifier: Apache-2.0
/** What the viewer says (`reasons.ts`), as markup: the same words and the same buttons, wherever they stand. */
import { escapeHTML } from './escape'
import { dataMarkup } from './menu'
import type { Way, Words } from './reasons'

function wayMarkup({ label, main, data = {}, href }: Way): string {
  const look = `class="smv-btn"${main ? ' data-look="main"' : ''}${dataMarkup(data)}`
  return href === undefined ? `<button type="button" ${look}>${escapeHTML(label)}</button>`
    // A page opens beside this one; System Settings opens over it.
    : `<a ${look} href="${escapeHTML(href)}"${href.startsWith('https:') ? ' target="_blank" rel="noopener"' : ''}>${escapeHTML(label)}</a>`
}

export const waysMarkup = (words: Words): string =>
  words.ways.length ? `<div class="smv-ways">${words.ways.map(wayMarkup).join('')}</div>` : ''

/** The sentence, with the server's own to be read behind it. */
export const titleMarkup = ({ title, full }: Words): string =>
  `<strong${full ? ` title="${escapeHTML(full)}"` : ''}>${escapeHTML(title)}</strong>`
