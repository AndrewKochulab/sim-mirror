// SPDX-License-Identifier: Apache-2.0
/**
 * *Saved*: the films and pictures kept, newest first, each with a small picture of it, and what can be done with one
 * behind its dots. A press on one opens a look at it (`kept-item.ts`).
 *
 * The list is read when it opens, after everything done here, when a recording ends, and every few seconds while it is
 * looked at -- another page, or an agent, may keep or delete one meanwhile. Read again, it stays as it is until
 * something in it changed.
 */
import { escapeHTML } from '../escape'
import type { HostAction } from '../host'
import type { IconRenderer } from '../icons'
import { elapsed } from '../kept'
import { groupsMarkup, type Row } from '../menu'
import { createPopover, type Layers, type Popover } from '../popover'
import type { Recording, RecordingList } from '../protocol.generated'
import type { KeptFiles, Offer } from './kept-files'
import type { KeptItem } from './kept-item'
import { isPicture, kindOf, makerOf, measuresOf, titleOf, whenOf } from './kept-words'
import type { Drawn, Place } from './side'

const AGAIN_MS = 10_000
/** While a film is being made it is looked for more often. */
const SOON_MS = 2000

const FILTERS = [
  ['all', 'All', 'Nothing is kept yet'], ['film', 'Recordings', 'No recordings yet'], ['picture', 'Pictures', 'No pictures yet'],
] as const
type Filter = (typeof FILTERS)[number][0]

export interface SavedOptions {
  root: HTMLElement
  icon: IconRenderer
  layers: Layers
  list(): Promise<RecordingList>
  files: KeptFiles
  item: KeptItem
  now(): number
  /** What the page around the view can do with one. */
  actions?: readonly HostAction[]
  /** Told what the server can do with what is kept. */
  onOffers(offers: readonly Offer[]): void
}

export function savedPlace(options: SavedOptions): Place {
  return { id: 'saved', label: 'Saved', icon: 'video', draw: (into) => drawSaved(into, options) }
}

function drawSaved(into: HTMLElement, { root, icon, layers, list, files, item, now, actions = [], onOffers }: SavedOptions): Drawn {
  let kept: readonly Recording[] | null = null
  let offers: readonly Offer[] = []
  let making = false
  let failed = false
  let filter: Filter = 'all'
  let drawn = ''
  let gone = false
  let timer = 0
  let reading = 0
  /** The small pictures read so far, by their files' names: an address, or '' for one that could not be read. */
  const small = new Map<string, string>()
  let menu: Popover | null = null

  into.innerHTML = `<div class="smv-seg" role="group" aria-label="Show">${FILTERS.map(([id, label]) =>
    `<button type="button" data-smv-show="${id}">${label}</button>`).join('')}</div>`
    + '<div class="smv-kept-list" data-smv-kept></div>'
  const place = into.querySelector<HTMLElement>('[data-smv-kept]')!
  const panel = document.createElement('div')
  panel.className = 'smv-picker smv-sheet'
  panel.setAttribute('role', 'menu')
  panel.hidden = true
  root.append(panel)

  function rowMarkup(one: Recording): string {
    const title = escapeHTML(titleOf(one))
    const maker = makerOf(one)
    const address = one.small ? small.get(one.small) : ''
    return `<li class="smv-kept"><button type="button" class="smv-thumb" data-smv-look="${escapeHTML(one.id)}" aria-label="Look at ${title}">`
      + (address ? `<img src="${address}" alt="">` : icon(isPicture(one) ? 'eye' : 'video'))
      + `${isPicture(one) ? '' : `<em>${elapsed(one.duration_ms)}</em>`}</button>`
      + `<p><strong title="${title}">${title}</strong><span>${escapeHTML(whenOf(one, now()) + (maker ? `, by ${maker}` : ''))}</span></p>`
      + `<button type="button" class="smv-icon" data-smv-more="${escapeHTML(one.id)}" title="More" aria-label="More for ${title}"`
      + ` aria-haspopup="menu" aria-expanded="false">${icon('more')}</button></li>`
  }

  function contentMarkup(): string {
    const line = making ? '<p class="smv-making" role="status"><i class="smv-spin"></i>Making the film. It stands here in a moment.</p>' : ''
    if (failed && !kept) return `${line}<div class="smv-none"><strong>The list could not be read</strong><p>What is kept is still there.</p><button type="button" class="smv-btn" data-smv-again>Try again</button></div>`
    if (!kept) return `<ul class="smv-keeps" data-reading aria-hidden="true">${'<li class="smv-kept"><i class="smv-thumb"></i><p><strong>&nbsp;</strong><span>&nbsp;</span></p></li>'.repeat(3)}</ul>`
    const shown = kept.filter((one) => filter === 'all' || (filter === 'picture') === isPicture(one))
    if (shown.length) return `${line}<ul class="smv-keeps">${shown.map(rowMarkup).join('')}</ul>`
    const [, , none] = FILTERS.find(([id]) => id === filter)!
    return making ? line : `<div class="smv-none"><strong>${none}</strong><p>Record the screen, or take a picture.</p></div>`
  }

  function paint(): void {
    for (const button of into.querySelectorAll<HTMLElement>('[data-smv-show]')) {
      button.setAttribute('aria-pressed', String(button.dataset.smvShow === filter))
    }
    const markup = contentMarkup()
    if (markup === drawn) return
    const active = (root.getRootNode() as Document | ShadowRoot).activeElement as HTMLElement | null
    const inside = active !== null && place.contains(active)
    const { smvLook, smvMore } = inside ? active.dataset : {}
    place.innerHTML = drawn = markup
    // Who stood on a button of a row stands on it again.
    if (inside) place.querySelector<HTMLElement>(smvLook ? `[data-smv-look="${smvLook}"]` : `[data-smv-more="${smvMore}"]`)?.focus()
    watchThumbs()
  }

  // -- The small pictures, each read once it comes into view.
  const seen = typeof IntersectionObserver === 'function'
    ? new IntersectionObserver((entries) => {
      for (const entry of entries) if (entry.isIntersecting) void readThumb((entry.target as HTMLElement).dataset.smvLook!)
    }, { root: null }) : null

  function watchThumbs(): void {
    seen?.disconnect()
    for (const thumb of place.querySelectorAll<HTMLElement>('[data-smv-look]:not(:has(img))')) {
      if (seen) seen.observe(thumb)
      else void readThumb(thumb.dataset.smvLook!)
    }
  }

  async function readThumb(id: string): Promise<void> {
    const name = kept?.find((one) => one.id === id)?.small
    if (!name || small.has(name)) return
    small.set(name, '')
    const picture = await files.file(name).catch(() => null)
    if (!picture || gone) return
    small.set(name, URL.createObjectURL(picture))
    paint()
  }

  // -- The list.
  async function refresh(): Promise<void> {
    window.clearTimeout(timer)
    const mine = ++reading
    try {
      const answer = await list()
      if (gone || mine !== reading) return
      kept = answer.recordings
      offers = (answer.offers ?? []) as readonly Offer[]
      making = (answer.finishing ?? []).length > 0
      failed = false
      onOffers(offers)
    } catch {
      if (gone || mine !== reading) return
      failed = true
    }
    paint()
    timer = window.setTimeout(() => void refresh(), making ? SOON_MS : AGAIN_MS)
  }

  // -- What can be done with one.
  const rowsOf = (one: Recording): Row[][] => [[
    ...one.files.map((file, at) => ({
      label: `Save the ${kindOf(one, file)}`, detail: measuresOf(file), icon: 'save' as const, data: { smvDo: 'save', smvAt: String(at) },
    })),
    ...(isPicture(one) ? [{ label: 'Copy', icon: 'copy' as const, data: { smvDo: 'copy' } }] : []),
    ...(offers.includes('show') ? [{ label: 'Show it in Finder', icon: 'folder' as const, data: { smvDo: 'show' } }] : []),
    ...(offers.includes('delete') ? [{ label: 'Delete it', icon: 'trash' as const, bad: true, data: { smvDo: 'delete' } }] : []),
  ], one.files.length ? actions.map(({ label, icon }, at) => ({ label, icon, data: { smvDo: 'host', smvAt: String(at) } })) : []]

  function more(one: Recording, from: HTMLElement): void {
    const open = menu?.isOpen
    menu?.destroy()
    if (open) menu!.close('toggle')
    panel.setAttribute('aria-label', titleOf(one))
    panel.innerHTML = groupsMarkup(rowsOf(one), icon)
    menu = createPopover({ root, toggle: from, panel, layers })
    menu.open()
    menu.focusItem('first')
    panel.onclick = (event) => {
      const row = (event.target as HTMLElement).closest<HTMLElement>('[data-smv-do]')
      if (!row) return
      menu!.close('chosen')
      const { smvDo: what, smvAt: at } = row.dataset
      void ({
        save: () => files.save(one.files[Number(at)]), copy: () => files.copyPicture(one), show: () => files.show(one),
        delete: () => files.delete(one),
        host: async () => actions[Number(at)].run({ recording: one, file: one.files[0], read: () => files.file(one.files[0].name) }),
      } as Record<string, () => Promise<void>>)[what!]()
    }
  }

  const onClick = (event: Event) => {
    const target = (event.target as HTMLElement).closest<HTMLElement>('[data-smv-show], [data-smv-look], [data-smv-more], [data-smv-again]')
    if (!target) return
    const { smvShow, smvLook, smvMore } = target.dataset
    if (smvShow) {
      filter = smvShow as Filter
      return paint()
    }
    const one = kept?.find(({ id }) => id === (smvLook ?? smvMore))
    if (!one) return void refresh()
    if (smvLook) item.open(one, target)
    else more(one, target)
  }
  into.addEventListener('click', onClick)
  paint()
  void refresh()

  return {
    refresh: () => void refresh(),
    destroy() {
      gone = true
      window.clearTimeout(timer)
      seen?.disconnect()
      menu?.destroy()
      panel.remove()
      into.removeEventListener('click', onClick)
      for (const address of small.values()) if (address) URL.revokeObjectURL(address)
    },
  }
}
