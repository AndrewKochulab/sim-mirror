// SPDX-License-Identifier: Apache-2.0
/**
 * The films and pictures kept, as the viewer has them. All there is of them (`places/shelf.ts`) is loaded the first time
 * one of them is looked at (`load-places.ts`).
 */
import { loadPlaces, NOT_LOADED } from './load-places'
import type { Shelf, ShelfOptions } from './places/shelf'

export interface SavedOptions extends ShelfOptions {
  tell(message: string): void
}

export interface Saved extends Shelf {
  /** Whether there is a list to open. */
  readonly offered: boolean
}

export function createSaved(options: SavedOptions): Saved {
  let shelf: Shelf | null = null
  let coming = false
  let destroyed = false

  /** Do it once everything is there. */
  async function ready(then: (shelf: Shelf) => void): Promise<void> {
    if (!shelf) {
      if (coming) return
      coming = true
      try {
        const places = await loadPlaces(options.root)
        if (destroyed) return
        shelf = places.createShelf(options)
      } catch {
        return options.tell(NOT_LOADED)
      } finally {
        coming = false
      }
    }
    then(shelf)
  }

  return {
    offered: Boolean(options.calls ?? options.recordings),
    toggle: () => void ready((all) => all.toggle()),
    look: (which, from) => void ready((all) => all.look(which, from)),
    show: (id) => void ready((all) => all.show(id)),
    changed: () => shelf?.changed(),
    destroy() {
      destroyed = true
      shelf?.destroy()
    },
  }
}
