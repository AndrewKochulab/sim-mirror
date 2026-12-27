// SPDX-License-Identifier: Apache-2.0
/**
 * *Where it is*: where the device believes it is -- a few places to choose from, a walk through one of them, or wherever
 * it is by itself -- set as an agent's `sim_device` sets it, and put back when the device is let go.
 */
import type { IconRenderer } from './icons'
import { headMarkup, rowMarkup, type Row } from './menu'
import type { Note } from './note'
import { createPopover, type Layers } from './popover'
import type { DeviceChange } from './transport'

type Point = readonly [latitude: number, longitude: number]

export const PLACES: ReadonlyArray<[name: string, point: Point]> = [
  ['Warsaw', [52.2297, 21.0122]], ['Berlin', [52.52, 13.405]], ['New York', [40.7128, -74.006]],
]
/** Through the old town of Warsaw, at walking speed. */
const WALK: readonly Point[] = [
  [52.2297, 21.0122], [52.2322, 21.0165], [52.2362, 21.0171], [52.2405, 21.0165], [52.2446, 21.0144], [52.2494, 21.0122],
]
const WALKING_MS = 1.4

export interface PlaceMenuOptions {
  root: HTMLElement
  toggle: HTMLButtonElement
  panel: HTMLElement
  layers: Layers
  note: Note
  icon: IconRenderer
  changeDevice(change: DeviceChange): Promise<string>
}

export interface PlaceMenu {
  /** Whether the device's place can be set. */
  offer(on: boolean): void
  readonly offered: boolean
  open(from?: HTMLElement): void
  destroy(): void
}

/** What each choice asks of the device. A way is more than a transport's own type of change says: its points are a list. */
function changeOf(id: string): DeviceChange {
  if (id === 'none') return { action: 'clear_location' }
  if (id === 'walk') return { action: 'location', waypoints: WALK, speed: WALKING_MS } as unknown as DeviceChange
  const [latitude, longitude] = PLACES.find(([name]) => name === id)![1]
  return { action: 'location', latitude, longitude }
}

export function createPlaceMenu(options: PlaceMenuOptions): PlaceMenu {
  const { toggle, panel, note, icon } = options
  /** What was chosen here. The device is not asked where it is. */
  let chosen = 'none'
  const menu = createPopover({ root: options.root, toggle, panel, layers: options.layers })

  function paint(): void {
    const row = (id: string, label: string, name: Row['icon']): Row =>
      ({ label, icon: name, checked: chosen === id, data: { smvWhere: id } })
    panel.innerHTML = headMarkup('Where it is') + [
      row('none', 'Not set', 'off'), ...PLACES.map(([name]) => row(name, name, 'place')),
      row('walk', 'Move along a way', 'route'),
    ].map((each) => rowMarkup(each, icon)).join('')
    toggle.toggleAttribute('data-on', chosen !== 'none')
  }

  async function choose(id: string): Promise<void> {
    menu.close('chosen')
    try {
      note.sayText(await options.changeDevice(changeOf(id)))
      chosen = id
      paint()
    } catch (error) {
      note.sayText((error as Error).message || 'The device stayed where it was.')
    }
  }

  function open(from?: HTMLElement): void {
    if (menu.isOpen) return menu.close('toggle')
    paint()
    menu.open(from)
    menu.focusItem('checked')
  }
  const onPanel = (event: Event) => {
    // Beside every row it is the menu itself, which names no place.
    const id = (event.target as HTMLElement).closest<HTMLElement>('[data-smv-where]')!.dataset.smvWhere
    if (id) void choose(id)
  }
  panel.addEventListener('click', onPanel)

  return {
    offer(on) {
      toggle.hidden = !on
      if (!on) menu.close('api')
    },
    get offered() {
      return !toggle.hidden
    },
    open,
    destroy() {
      panel.removeEventListener('click', onPanel)
      menu.destroy()
    },
  }
}
