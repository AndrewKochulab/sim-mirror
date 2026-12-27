// SPDX-License-Identifier: Apache-2.0
/** All there is of the films and pictures kept: the place beside the device, the look at one, and what is done with them. */
import type { HostAction } from '../host'
import type { IconRenderer } from '../icons'
import type { Layers } from '../popover'
import type { Recording, RecordingList } from '../protocol.generated'
import type { Toast } from '../toast'
import type { KeptCalls } from '../transport'
import { createKeptFiles, type Offer } from './kept-files'
import { createKeptItem } from './kept-item'
import { savedPlace } from './saved'
import { createSide, type Side } from './side'

export interface ShelfOptions {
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
  onChange(): void
  /** What the page around the view can do with one. */
  actions?: readonly HostAction[]
}

export interface Shelf {
  toggle(): void
  /** Look at one: a film that was just kept, or one by its id. */
  look(which: Recording | string, from: HTMLElement): void
  /** Show one in the Finder. */
  show(id: string): void
  /** Something was kept, or is being made. */
  changed(): void
  destroy(): void
}

export function createShelf({ root, row, toggle, icon, layers, toast, calls, recordings, file, actions, onChange }: ShelfOptions): Shelf {
  const list = calls ? () => calls.list() : recordings
  let side: Side | null = null
  let offers: readonly Offer[] = []
  let destroyed = false
  const now = () => Date.now()
  const files = createKeptFiles({ calls, file, toast, onChange: () => side?.refresh() })
  const item = createKeptItem({ root, icon, layers, files, offers: () => offers, now })
  if (list) {
    side = createSide({
      root, row, icon,
      places: [savedPlace({ root, icon, layers, list, files, item, now, actions, onOffers: (next) => { offers = next } })],
      onChange(open) {
        toggle.setAttribute('aria-pressed', String(open))
        if (!open) toggle.focus()
        onChange()
      },
    })
  }

  /** What the server can do with it is known once the list was read. */
  async function found(which: Recording | string): Promise<Recording | null> {
    const answer = await list?.().catch(() => null)
    offers = (answer?.offers ?? offers) as readonly Offer[]
    const id = typeof which === 'string' ? which : which.id
    return answer?.recordings.find((one) => one.id === id) ?? (typeof which === 'string' ? null : which)
  }

  return {
    toggle: () => (side!.isOpen ? side!.close() : side!.open()),
    look: (which, from) => void found(which).then((one) => {
      if (destroyed) return
      if (one) item.open(one, from)
      else toast.tell({ title: 'It is gone already', icon: 'failed', tone: 'bad' })
    }),
    show: (id) => void files.show({ id } as Recording),
    changed: () => side?.refresh(),
    destroy() {
      destroyed = true
      side?.destroy()
      item.destroy()
    },
  }
}
