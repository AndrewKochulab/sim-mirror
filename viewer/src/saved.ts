// SPDX-License-Identifier: Apache-2.0
/**
 * The films and pictures kept, as the viewer has them: a place beside the device, and a look at one. Both are loaded the
 * first time one of them is opened (`load-places.ts`).
 */
import type { IconRenderer } from './icons'
import { loadPlaces, type Places } from './load-places'
import type { KeptItem } from './places/kept-item'
import type { Offer } from './places/kept-files'
import type { Side } from './places/side'
import type { Layers } from './popover'
import type { Recording, RecordingList } from './protocol.generated'
import type { Toast } from './toast'
import type { KeptCalls } from './transport'

export interface SavedOptions {
  root: HTMLElement
  /** The row the device stands in. */
  row: HTMLElement
  /** What opens and closes it. */
  toggle: HTMLElement
  icon: IconRenderer
  layers: Layers
  toast: Toast
  calls?: KeptCalls
  /** The recordings kept, of a transport without the calls. */
  recordings?(): Promise<RecordingList>
  file(name: string): Promise<Blob>
  tell(message: string): void
  onChange(): void
}

export interface Saved {
  /** Whether there is a list to open. */
  readonly offered: boolean
  toggle(): void
  /** Look at one: a film that was just kept, or one by its id. */
  look(which: Recording | string, from: HTMLElement): void
  /** Show one in the Finder. */
  show(id: string): void
  /** Something was kept, or is being made. */
  changed(): void
  destroy(): void
}

const CANNOT = 'The list could not be loaded. Load the page again.'

export function createSaved(options: SavedOptions): Saved {
  const { root, row, toggle, icon, layers, toast, calls, recordings, file, tell, onChange } = options
  const list = calls ? () => calls.list() : recordings
  let side: Side | null = null
  let item: KeptItem | null = null
  let files: ReturnType<Places['createKeptFiles']> | null = null
  let offers: readonly Offer[] = []
  let coming = false
  let destroyed = false
  const now = () => Date.now()

  function make({ createKeptFiles, createKeptItem, createSide, savedPlace }: Places): void {
    files = createKeptFiles({ calls, file, toast, onChange: () => side?.refresh() })
    item = createKeptItem({ root, icon, layers, files, offers: () => offers, now })
    if (!list) return
    side = createSide({
      root, row, icon,
      places: [savedPlace({ root, icon, layers, list, files, item, now, onOffers: (next) => { offers = next } })],
      onChange(open) {
        toggle.setAttribute('aria-pressed', String(open))
        if (!open) toggle.focus()
        onChange()
      },
    })
  }

  /** Do it once everything is there. */
  async function ready(then: () => void): Promise<void> {
    if (!item) {
      if (coming) return
      coming = true
      try {
        const places = await loadPlaces(root)
        if (destroyed) return
        make(places)
      } catch {
        return tell(CANNOT)
      } finally {
        coming = false
      }
    }
    then()
  }

  /** What the server can do with it is known once the list was read. */
  async function found(which: Recording | string): Promise<Recording | null> {
    const answer = await list?.().catch(() => null)
    offers = (answer?.offers ?? offers) as readonly Offer[]
    const id = typeof which === 'string' ? which : which.id
    return answer?.recordings.find((one) => one.id === id) ?? (typeof which === 'string' ? null : which)
  }

  return {
    offered: list !== undefined,
    toggle: () => void ready(() => (side!.isOpen ? side!.close() : side!.open())),
    look: (which, from) => void ready(() => void found(which).then((one) => {
      if (destroyed) return
      if (one) item!.open(one, from)
      else toast.tell({ title: 'It is gone already', icon: 'failed', tone: 'bad' })
    })),
    show: (id) => void ready(() => void files!.show({ id } as Recording)),
    changed: () => side?.refresh(),
    destroy() {
      destroyed = true
      side?.destroy()
      item?.destroy()
    },
  }
}
