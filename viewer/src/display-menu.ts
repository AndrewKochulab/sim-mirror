// SPDX-License-Identifier: Apache-2.0
/**
 * The Display menu: how the device looks for a demo -- a demo status bar, its text size, increased contrast and, on a
 * device but a simulator, reduced motion -- changed as an agent's `sim_device` changes them, and put back the same way when the
 * device is let go. A row is offered only when the device's connector can make its change.
 *
 * The device is not asked how it looks, so the menu starts from how a device comes -- its own status bar, Large text,
 * standard contrast -- and follows what it is asked to change here. What the device did, or why not, is said in the
 * note over the screen.
 */
import type { IconRenderer } from './icons'
import { headMarkup, rowMarkup, type Row } from './menu'
import type { Note } from './note'
import { createPopover, type Layers } from './popover'
import type { Capability } from './protocol.generated'
import type { DeviceChange } from './transport'

/** The text sizes a person steps through, smallest first, as `sim_device` names them. */
export const TEXT_SIZES = [
  'extra-small', 'small', 'medium', 'large', 'extra-large', 'extra-extra-large', 'extra-extra-extra-large',
] as const
const DEFAULT_SIZE = TEXT_SIZES.indexOf('large')

export interface DisplayMenuOptions {
  root: HTMLElement
  toggle: HTMLButtonElement
  panel: HTMLElement
  layers: Layers
  note: Note
  icon: IconRenderer
  changeDevice(change: DeviceChange): Promise<string>
}

export interface DisplayMenu {
  /** What the device's connector can change, and whether it can reduce motion -- any device but a simulator: the
   * rows follow. */
  offer(capabilities: readonly Capability[], motion: boolean): void
  readonly offered: boolean
  /** Open it at its button, or at another that leads here; or close it. */
  open(from?: HTMLElement): void
  destroy(): void
}

interface Choice extends Pick<Row, 'label' | 'detail' | 'checked' | 'icon' | 'off'> {
  id: string
  change(): DeviceChange
  /** What changes here once the device has made the change. */
  done(): void
}

export function createDisplayMenu(options: DisplayMenuOptions): DisplayMenu {
  const { toggle, panel, note, icon } = options
  let offered: { statusBar: boolean, accessibility: boolean, motion: boolean } = {
    statusBar: false, accessibility: false, motion: false,
  }
  let demo = false
  let size = DEFAULT_SIZE
  let contrast = false
  let reduced = false

  const menu = createPopover({ root: options.root, toggle, panel, layers: options.layers })

  function choices(): Choice[] {
    const found: Choice[] = []
    if (offered.statusBar) {
      found.push({
        id: 'status', label: 'Demo status bar', icon: 'clock', checked: demo,
        change: () => ({ action: 'status_bar', preset: demo ? 'clear' : 'demo' }), done: () => { demo = !demo },
      })
    }
    if (offered.accessibility) {
      const step = (by: 1 | -1): Choice => ({
        id: by > 0 ? 'larger' : 'smaller', label: `${by > 0 ? 'Larger' : 'Smaller'} text`, icon: 'text_size',
        detail: by > 0 ? `Now ${TEXT_SIZES[size].replaceAll('-', ' ')}` : undefined,
        off: TEXT_SIZES[size + by] === undefined,
        change: () => ({ action: 'text_size', size: TEXT_SIZES[size + by] }), done: () => { size += by },
      })
      found.push(step(1), step(-1), {
        id: 'contrast', label: 'More contrast', icon: 'contrast', checked: contrast,
        change: () => ({ action: 'contrast', on: !contrast }), done: () => { contrast = !contrast },
      })
    }
    if (offered.motion) {
      found.push({
        id: 'motion', label: 'Less motion', icon: 'route', checked: reduced,
        change: () => ({ action: 'reduce_motion', on: !reduced }), done: () => { reduced = !reduced },
      })
    }
    return found
  }

  function paint(): void {
    panel.innerHTML = headMarkup('How it looks') + choices().map(({ id, label, detail, checked, icon: name, off }) =>
      rowMarkup({ label, detail, checked, icon: name, off, toggle: true, data: { smvDisplay: id } }, icon)).join('')
    menu.place()
  }

  async function choose(id: string): Promise<void> {
    const row = choices().find((candidate) => candidate.id === id)
    if (!row || row.off) return
    try {
      note.sayText(await options.changeDevice(row.change()))
      row.done()
    } catch (error) {
      note.sayText((error as Error).message || 'The device did not change.')
    }
    if (menu.isOpen) {
      paint()
      panel.querySelector<HTMLElement>(`[data-smv-display="${id}"]`)?.focus()
    }
  }

  function open(from?: HTMLElement): void {
    if (menu.isOpen) return menu.close('toggle')
    menu.open(from)
    paint()
    menu.focusItem('first')
  }
  const onPanel = (event: Event) => {
    const target = (event.target as HTMLElement).closest<HTMLElement>('[data-smv-display]')
    if (target) void choose(target.dataset.smvDisplay!)
  }
  panel.addEventListener('click', onPanel)

  return {
    offer(capabilities, motion) {
      offered = {
        statusBar: capabilities.includes('status_bar'),
        accessibility: capabilities.includes('accessibility'),
        motion: motion && capabilities.includes('accessibility'),
      }
      toggle.hidden = !(offered.statusBar || offered.accessibility)
      if (toggle.hidden) menu.close('api')
      else if (menu.isOpen) paint()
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
